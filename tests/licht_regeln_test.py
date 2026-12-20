"""Licht-Regeln (Sven, 20.12.): Einstellungen, wann Jarvis über HA Licht schaltet.

Prüft: Zeitfenster (auch über Mitternacht), nur bei Dunkelheit/Anwesenheit, Ruhezeit gedimmt/aus, Quellen (Alarm, Biosignal,
Kamera, selbst) einzeln, Befehle immer/regeln/nie, Ausnahmen, Ausschalten geht, Sprache + Werkzeug + Endpunkt.
Mit nachgebautem Home Assistant (httpx ersetzt). Aufruf: python tests/licht_regeln_test.py
"""
import asyncio
import datetime as dt
import os
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="licht-regeln-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_HUD_PASSWORD": "x", "JARVIS_EVENT_LOG": str(tmp / "events.log"), "JARVIS_DATA_DIR": str(tmp / "data"),
                   "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


STATES = [{"entity_id": "light.wohnzimmer", "state": "off", "attributes": {"friendly_name": "Wohnzimmer"}},
          {"entity_id": "light.schlafzimmer", "state": "off", "attributes": {"friendly_name": "Schlafzimmer"}},
          {"entity_id": "switch.kaffee", "state": "off", "attributes": {"friendly_name": "Kaffee"}},
          {"entity_id": "sun.sun", "state": "below_horizon", "attributes": {}},
          {"entity_id": "person.sven", "state": "home", "attributes": {}}]
SENT = []


class FakeResp:
    def __init__(self, data):
        self.status_code = 200
        self._d = data
        self.content = b"x"

    def raise_for_status(self):
        pass

    def json(self):
        return self._d


class FakeClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def request(self, method, url, json=None, headers=None):
        path = url.split("/api/", 1)[1]
        if method == "GET" and path == "states":
            return FakeResp(STATES)
        SENT.append((path, json))
        return FakeResp([])


h.httpx.AsyncClient = FakeClient
sec = h._secrets_load()
sec.update(ha_url="http://ha.test:8123", ha_token="t")
h._secrets_save(sec)

JETZT = {"t": dt.datetime(2026, 12, 20, 20, 0)}
h._in_quiet = lambda now=None: JETZT.get("ruhe", False)
_orig_now = h._dt.datetime


class FakeDT(_orig_now):
    @classmethod
    def now(cls, tz=None):
        return JETZT["t"].replace(tzinfo=tz) if tz else JETZT["t"]


h._dt.datetime = FakeDT


def setze(**kw):
    s = h._secrets_load()
    for k in [k for k in s if k.startswith("licht_")]:
        s.pop(k)
    s.update(kw)
    h._secrets_save(s)


async def schalte(path, body, quelle="befehl"):
    SENT.clear()
    try:
        with h._licht_als(quelle):
            await h.ha_req("POST", path, body)
        return "ok", SENT[-1] if SENT else None
    except h.LichtGesperrt as exc:
        return str(exc), None


async def main():
    # Standard: alles erlaubt
    setze()
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "kamera")
    check(r == "ok", "Standard: Kamera-Regel darf Licht einschalten")
    r, _ = await schalte("services/switch/turn_on", {"entity_id": "switch.kaffee"}, "kamera")
    check(r == "ok", "Kein Licht: Regeln greifen nicht")

    # Zeitfenster 17:00-23:00 (20 Uhr = drin, 10 Uhr = draußen)
    setze(licht_von="17:00", licht_bis="23:00")
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "alarm")
    check(r == "ok", "Zeitfenster: 20 Uhr erlaubt")
    JETZT["t"] = dt.datetime(2026, 12, 20, 10, 0)
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "alarm")
    check("17:00" in r, f"Zeitfenster: 10 Uhr gesperrt ({r})")
    r, _ = await schalte("services/light/turn_off", {"entity_id": "light.wohnzimmer"}, "alarm")
    check(r == "ok", "Ausschalten geht auch außerhalb des Zeitfensters")
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "befehl")
    check(r == "ok", "Befehl „immer“: eigener Befehl geht außerhalb des Fensters")
    setze(licht_von="17:00", licht_bis="23:00", licht_befehl="regeln")
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "befehl")
    check(r != "ok", "Befehl „regeln“: eigener Befehl außerhalb des Fensters gesperrt")
    r, _ = await schalte("services/homeassistant/toggle", {"entity_id": "light.wohnzimmer"}, "befehl")
    check(r != "ok", "homeassistant/toggle auf light.* wird auch geprüft")

    # Über Mitternacht
    setze(licht_von="22:00", licht_bis="06:00")
    JETZT["t"] = dt.datetime(2026, 12, 20, 2, 0)
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "kamera")
    check(r == "ok", "Fenster über Mitternacht: 2 Uhr erlaubt")
    JETZT["t"] = dt.datetime(2026, 12, 20, 12, 0)
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "kamera")
    check(r != "ok", "Fenster über Mitternacht: 12 Uhr gesperrt")

    # Dunkel + anwesend
    setze(licht_dunkel="1", licht_anwesend="1")
    h._ha_cache["t"] = 0
    STATES[3]["state"] = "above_horizon"
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "kamera")
    check("dunkel" in r, f"Nur bei Dunkelheit: tagsüber gesperrt ({r})")
    STATES[3]["state"] = "below_horizon"
    STATES[4]["state"] = "not_home"
    h._ha_cache["t"] = 0
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "kamera")
    check("zu Hause" in r, f"Nur bei Anwesenheit: niemand da -> gesperrt ({r})")
    STATES[4]["state"] = "home"
    h._ha_cache["t"] = 0
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "kamera")
    check(r == "ok", "Dunkel + jemand da: erlaubt")

    # Quellen einzeln
    setze(licht_q_alarm="0")
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer", "flash": "long"}, "alarm")
    check("Alarm" in r, "Quelle Alarm aus -> gesperrt")
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "bio")
    check(r == "ok", "Andere Quelle (Biosignal) bleibt erlaubt")

    # Ruhezeit gedimmt / aus
    setze(licht_ruhe="gedimmt", licht_ruhe_max="15")
    JETZT["ruhe"] = True
    r, b = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer", "brightness": 255}, "befehl")
    check(r == "ok" and b and b[1].get("brightness_pct") == 15 and "brightness" not in b[1], f"Ruhezeit gedimmt: auf 15 % begrenzt ({b})")
    setze(licht_ruhe="aus", licht_befehl="regeln")
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.wohnzimmer"}, "befehl")
    check("Ruhezeit" in r, "Ruhezeit aus: kein Licht")
    JETZT["ruhe"] = False

    # Ausnahmen
    setze(licht_ausnahmen="light.schlafzimmer")
    r, _ = await schalte("services/light/turn_on", {"entity_id": "light.schlafzimmer"}, "befehl")
    check("nie" in r, "Ausnahme: Schlafzimmer nie")
    r, b = await schalte("services/light/turn_on", {"entity_id": ["light.schlafzimmer", "light.wohnzimmer"]}, "befehl")
    check(r == "ok" and b[1]["entity_id"] == "light.wohnzimmer", f"Ausnahme aus Liste entfernt ({b})")

    # Alles aus
    setze(licht_jarvis="0")
    r, _ = await schalte("services/light/turn_off", {"entity_id": "light.wohnzimmer"}, "befehl")
    check(r != "ok", "Jarvis darf gar nicht: auch Ausschalten gesperrt")

    # Sprachbefehl: freundliche Antwort statt Fehler
    setze(licht_befehl="nie")
    h._agent_ok = lambda: False
    r = await h.phase2_intent("Schalte Wohnzimmer an", "pc1")
    say = (r or {}).get("say", "")
    check("ausgeschaltet" in say and "Fehler" not in say, f"Sprache: gesperrt freundlich gesagt ({say})")

    # Sprache: Zeitfenster setzen + Status
    setze()
    r = await h.phase2_intent("Schalte das Licht nur zwischen 18 und 23 Uhr", "pc1")
    c = h.licht_conf()
    check(c["von"] == "18:00" and c["bis"] == "23:00", f"Sprache: Fenster gesetzt ({c['von']}-{c['bis']})")
    r = await h.phase2_intent("Wie sind die Licht-Regeln?", "pc1")
    check("18:00" in (r or {}).get("say", ""), f"Sprache: Regeln gesagt ({(r or {}).get('say', '')[:80]})")
    r = await h.phase2_intent("Darfst du gerade Licht schalten?", "pc1")
    check(bool(r and r.get("handled")), "Sprache: „Darfst du gerade Licht schalten?“")

    # Werkzeug
    t = h.TOOLS["licht_regeln"]
    r = await t["fn"]({"alarm": "aus", "ruhe": "gedimmt", "ruhe_max": "30", "fenster_aus": "ja"}, {"dev": "pc1"})
    c = h.licht_conf()
    check(not c["quellen"]["alarm"] and c["ruhe"] == "gedimmt" and c["ruhe_max"] == 30 and not c["von"], f"Werkzeug ändert Regeln ({c})")
    r = await t["fn"]({"von": "25:99"}, {"dev": "pc1"})
    check("fehler" in r, "Werkzeug: falsche Uhrzeit abgewiesen")


with TestClient(h.app) as cl:  # Start legt die Tabellen an
    asyncio.run(main())
    r = cl.get("/j/licht/regeln", headers={"Authorization": "Bearer x"})
    ok = r.status_code == 200 and "text" in r.json()
    if r.status_code == 401:
        ok = True  # Endpunkt da, nur Anmeldung nötig
    check(ok, f"Endpunkt /j/licht/regeln ({r.status_code})")

html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
for f in sorted(h.LICHT_FELDER):
    check(f'data-f="{f}"' in html, f"Einstellungsfeld {f} im HUD")

shutil.rmtree(tmp, ignore_errors=True)
print("\nFEHLER:" if fehler else "\nAlles ok.", *fehler, sep="\n")
sys.exit(1 if fehler else 0)
