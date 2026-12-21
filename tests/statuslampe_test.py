"""Status-Lampe (Sven, 21.12.): HA-Lampe je Auslöser frei einstellbar, auch für Anrufe.

Prüft: Einstellungen (Standard, Speichern, ungültige Werte), alte Alarm-Lampe wird übernommen, Muster (blinken, Anzahl,
nur an, pulsieren, Farbwechsel), Zustand danach wiederhergestellt, Zeitfenster, Ruhezeit (aus/gedimmt), Wichtigkeit,
Handy-Anrufe (klingelt -> Gespräch, klingelt -> verpasst, rausrufen), Jarvis-Telefon, Meldungen je Art, Alarm,
Licht-Regel „Status-Lampe aus“, Endpunkte, Werkzeug/Sprache. Mit nachgebautem Home Assistant (httpx ersetzt).
Aufruf: python tests/statuslampe_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="statuslampe-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_HUD_PASSWORD": "x", "JARVIS_EVENT_LOG": str(tmp / "events.log"), "JARVIS_DATA_DIR": str(tmp / "data"),
                   "HF_HUB_OFFLINE": "1", "JARVIS_SL_NO_LOOP": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


STATES = {"light.wohnzimmer": {"entity_id": "light.wohnzimmer", "state": "on",
                               "attributes": {"brightness": 128, "color_mode": "color_temp", "color_temp_kelvin": 2700}},
          "light.flur": {"entity_id": "light.flur", "state": "off", "attributes": {}},
          "sensor.s26_phone_state": {"entity_id": "sensor.s26_phone_state", "state": "idle", "attributes": {}},
          "sun.sun": {"entity_id": "sun.sun", "state": "below_horizon", "attributes": {}}}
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
            return FakeResp(list(STATES.values()))
        SENT.append((path, json))
        return FakeResp([])

    async def post(self, url, json=None, headers=None, **k):
        return await self.request("POST", url, json, headers)


h._db_init()
h.httpx.AsyncClient = FakeClient
sec = h._secrets_load()
sec.update(ha_url="http://ha.test:8123", ha_token="t", ha_alarm_light="light.wohnzimmer")
h._secrets_save(sec)
RUHE = {"an": False}
h._in_quiet = lambda now=None: RUHE["an"]
JETZT = {"t": dt.datetime(2026, 12, 21, 20, 0)}
_orig_now = h._dt.datetime


class FakeDT(_orig_now):
    @classmethod
    def now(cls, tz=None):
        return JETZT["t"].replace(tzinfo=tz) if tz else JETZT["t"]


h._dt.datetime = FakeDT
h.SL_TEMPO.update(normal=(20, 20), langsam=(30, 30), schnell=(10, 10), hektisch=(5, 5))
PUSH = []


async def fake_push(text, title="Jarvis", level="info", force=False, url="", kind="sonstiges", actions=None):
    PUSH.append(kind)
    return True, "ok"


h._sl_push_vorher = fake_push


def ons():
    return [b for p, b in SENT if p == "services/light/turn_on"]


def offs():
    return [b for p, b in SENT if p == "services/light/turn_off"]


async def fertig(t=8.0, ruhig=0.3):
    """Warten, bis kein Lauf mehr da ist UND die Lampe eine Weile nichts mehr bekommt.
    Nur auf den Lauf zu schauen reichte nicht: unter Windows (Takt ~15 ms) startete z. B. der Alarm aus
    _alarm_side_effects erst nach dem Blick, sein Blinken/Zurückstellen kam dann nach der Prüfung."""
    loop = asyncio.get_running_loop()
    end, n, still = loop.time() + t, len(SENT), loop.time()
    while loop.time() < end:
        await asyncio.sleep(0.02)
        if len(SENT) != n:
            n, still = len(SENT), loop.time()
        laeuft = h._sl_lauf["task"] and not h._sl_lauf["task"].done()
        if not laeuft and loop.time() - still >= ruhig:
            break
    await asyncio.sleep(0.05)


async def main():
    c = h.sl_conf()
    check(c["lampen"] == "light.wohnzimmer", "alte Alarm-Lampe wird Standard-Lampe")
    check(c["ausloeser"]["alarm_rot"]["an"] and c["ausloeser"]["handy_klingelt"]["an"], "Alarm + Handy klingelt standardmäßig an")
    check("push_mail" in c["ausloeser"] and "push_alarm" not in c["ausloeser"], "Meldungen je Art als Auslöser (ohne Alarm)")

    # ungültige Werte werden begrenzt
    c = h.sl_speichern({"ausloeser": {"push_mail": {"an": "an", "muster": "quatsch", "farbe": "grün", "hell": 500, "anzahl": -3, "von": "7", "bis": "x"}}})
    m = c["ausloeser"]["push_mail"]
    check(m["an"] is True and m["muster"] == "blinken" and m["farbe"] == "#00ff00" and m["hell"] == 100 and m["anzahl"] == 0,
          "Speichern: Werte geprüft (Farbname, Grenzen, falsches Muster)")
    check(m["von"] == "07:00" and m["bis"] == "", "Speichern: Uhrzeiten normalisiert")

    # Blinken 3x rot, danach wie vorher (Wohnzimmer an, 2700 K)
    h.sl_speichern({"ausloeser": {"handy_verpasst": {"muster": "blinken", "farbe": "#ff0000", "anzahl": 3, "hell": 80, "wdh_s": 0}}})
    SENT.clear()
    r = await h.sl_ausloesen("handy_verpasst")
    await fertig()
    check(r == "", "verpasst: ausgelöst")
    an = [b for b in ons() if b.get("rgb_color") == [255, 0, 0]]
    check(len(an) == 3 and an[0]["brightness_pct"] == 80, "Blinken: genau 3x rot mit 80 %")
    check(len(offs()) == 3, "Blinken: 3x aus")
    check(ons()[-1].get("color_temp_kelvin") == 2700 and ons()[-1].get("brightness") == 128, "danach: Zustand wie vorher")

    # Nur an für 0.2 s, danach aus
    h.sl_speichern({"ausloeser": {"jarvis_angerufen": {"an": True, "muster": "an", "farbe": "blau", "dauer_s": 1, "danach": "aus",
                                                       "lampen": "light.flur"}}})
    SENT.clear()
    h._sl_spielen.__defaults__  # noqa: B018
    t0 = asyncio.get_running_loop().time()
    await h.sl_ausloesen("jarvis_angerufen")
    await fertig()
    check(ons() and ons()[0]["entity_id"] == ["light.flur"] and ons()[0]["rgb_color"] == [0, 0, 255], "Nur an: eigene Lampe, blau")
    check(offs() and offs()[-1]["entity_id"] == ["light.flur"], "danach aus")
    check(asyncio.get_running_loop().time() - t0 >= 0.9, "Nur an: bleibt so lange an wie eingestellt")

    # Farbwechsel
    h.sl_speichern({"ausloeser": {"push_update": {"an": True, "muster": "wechsel", "farbe": "#ff0000", "farbe2": "#0000ff", "anzahl": 2}}})
    SENT.clear()
    await h.sl_ausloesen("push_update")
    await fertig()
    farben = [b.get("rgb_color") for b in ons()[:4]]
    check(farben == [[255, 0, 0], [0, 0, 255], [255, 0, 0], [0, 0, 255]], "Farbwechsel: rot/blau abwechselnd")

    # Pulsieren: Übergang statt hart
    h.sl_speichern({"ausloeser": {"push_kamera": {"an": True, "muster": "pulsieren", "anzahl": 1, "tempo": "eigen", "an_ms": 100, "aus_ms": 100}}})
    SENT.clear()
    await h.sl_ausloesen("push_kamera")
    await fertig()
    check(ons()[0]["transition"] == 0.1 and ons()[1]["brightness_pct"] < ons()[0]["brightness_pct"], "Pulsieren: sanfter Übergang, dunkler")

    # Zeitfenster + Ruhezeit
    h.sl_speichern({"ausloeser": {"push_mail": {"von": "08:00", "bis": "18:00"}}})
    check((await h.sl_ausloesen("push_mail")).startswith("nur 08:00"), "Zeitfenster: um 20 Uhr nicht")
    h.sl_speichern({"ausloeser": {"push_mail": {"von": "", "bis": "", "ruhe": "aus", "anzahl": 1}}})
    RUHE["an"] = True
    check(await h.sl_ausloesen("push_mail") == "Ruhezeit", "Ruhezeit aus: nichts")
    h.sl_speichern({"ausloeser": {"push_mail": {"ruhe": "gedimmt", "ruhe_hell": 10}}})
    SENT.clear()
    await h.sl_ausloesen("push_mail")
    await fertig()
    check(ons()[0]["brightness_pct"] <= 10, "Ruhezeit gedimmt: höchstens 10 %")
    RUHE["an"] = False

    # Handy klingelt -> abgenommen -> aufgelegt (kein verpasst)
    h.sl_speichern({"ausloeser": {"handy_gespraech": {"an": True, "muster": "an"}, "handy_verpasst": {"anzahl": 1}}})
    SENT.clear()
    h.sl_handy_zustand("sensor.s26_phone_state", "idle")
    h.sl_handy_zustand("sensor.s26_phone_state", "ringing")
    await asyncio.sleep(0.15)
    check(h._sl_lauf["key"] == "handy_klingelt", "Handy klingelt: Lampe blinkt")
    h.sl_handy_zustand("sensor.s26_phone_state", "offhook")
    await asyncio.sleep(0.2)
    check(h._sl_lauf["key"] == "handy_gespraech", "abgenommen: Gespräch-Lampe")
    h.sl_handy_zustand("sensor.s26_phone_state", "idle")
    await fertig()
    check(h._sl_lauf["key"] == "" and not h._sl_aktiv, "aufgelegt: Lampe aus, kein verpasst")
    check(ons()[-1].get("color_temp_kelvin") == 2700, "aufgelegt: Wohnzimmer wieder wie vorher")

    # klingelt -> aufgehört ohne Abnehmen = verpasst
    h.sl_handy_zustand("sensor.s26_phone_state", "ringing")
    await asyncio.sleep(0.1)
    SENT.clear()
    h.sl_handy_zustand("sensor.s26_phone_state", "idle")
    await asyncio.sleep(0.1)
    check(h._sl_lauf["key"] == "handy_verpasst" or any(b.get("rgb_color") == [255, 0, 0] for b in ons()), "Anruf verpasst erkannt")
    await fertig()

    # rausrufen
    h.sl_speichern({"ausloeser": {"handy_raus": {"an": True}}})
    h.sl_handy_zustand("sensor.s26_phone_state", "offhook")
    await asyncio.sleep(0.1)
    check(h._sl_lauf["key"] == "handy_raus", "vom Handy anrufen erkannt")
    h.sl_handy_zustand("sensor.s26_phone_state", "idle")
    await fertig()

    # Wichtigkeit: Gespräch (4) wird von Alarm (9) unterbrochen, umgekehrt nicht
    h.sl_handy_zustand("sensor.s26_phone_state", "ringing")
    await asyncio.sleep(0.05)
    h.sl_speichern({"ausloeser": {"push_github": {"an": True, "prio": 1}}})
    check(await h.sl_ausloesen("push_github") == "läuft gerade Wichtigeres", "Wichtigkeit: Unwichtiges unterbricht nicht")
    SENT.clear()
    h.sl_speichern({"ausloeser": {"alarm_rot": {"anzahl": 1}}})
    await h._alarm_side_effects("rot", "Test")
    await asyncio.sleep(0.05)
    check(h._sl_lauf["key"] == "alarm_rot" or any(b.get("rgb_color") == [255, 0, 0] for b in ons()), "Alarm unterbricht Anruf-Lampe")
    check("alarm" in PUSH, "Alarm: Push geht weiter raus")
    h.sl_handy_zustand("sensor.s26_phone_state", "idle")
    await fertig()
    check(ons()[-1].get("color_temp_kelvin") == 2700, "nach Unterbrechung: echter Vorher-Zustand zurück")

    # Jarvis-Telefon
    h._tel_log("aus", "+4917000000", "Test", True, "Anruf 1/2")
    await asyncio.sleep(0.05)
    check(h._sl_lauf["key"] == "jarvis_ruft_an", "Jarvis ruft an: Lampe")
    h._tel_log("aus", "+4917000000", "Test", True, "abgenommen, Jarvis spricht nach 1.0 s")
    await fertig()
    check(h._sl_lauf["key"] == "" and "jarvis_ruft_an" not in h._sl_aktiv, "abgenommen: Lampe hört auf")

    # Meldungen über push()
    h.sl_speichern({"ausloeser": {"push_erinnerung": {"an": True, "anzahl": 1}}})
    SENT.clear()
    await h.push("Timer ist um", kind="erinnerung")
    await fertig()
    check("erinnerung" in PUSH and ons(), "Meldung Timer: Push + Lampe")

    # Licht-Regel „Status-Lampe“ aus -> nichts schalten
    s = h._secrets_load()
    s["licht_q_status"] = "0"
    h._secrets_save(s)
    SENT.clear()
    await h.sl_ausloesen("push_erinnerung")
    await fertig()
    check(not ons(), "Licht-Regel Status-Lampe aus: kein Licht")
    s["licht_q_status"] = "1"
    h._secrets_save(s)

    # Werkzeug / Sprache
    r = await h._t_statuslampe({"ausloeser": "verpasste Anrufe", "muster": "doppelt", "farbe": "lila", "anzahl": "5"}, {})
    c = h.sl_conf()["ausloeser"]["handy_verpasst"]
    check(c["muster"] == "doppelt" and c["farbe"] == "#a020f0" and c["anzahl"] == 5 and "Gespeichert" in r["meldung"], "Werkzeug: Auslöser per Sprache ändern")
    r = await h._t_statuslampe({"lampen": "light.flur, light.wohnzimmer"}, {})
    check(h.sl_conf()["lampen"] == "light.flur, light.wohnzimmer", "Werkzeug: Standard-Lampen setzen")
    r = await h._t_statuslampe({"muster": "an"}, {})
    check("fehler" in r, "Werkzeug: ohne Auslöser fragt nach")
    check("statuslampe" in h.TOOLS and any(b[0] == "statuslampe" for b in h.TOOL_BEREICHE), "Werkzeug + Bereich registriert")
    check(h.sl_finde("Handy klingelt") == "handy_klingelt" and h.sl_finde("timer") == "push_erinnerung", "Auslöser aus Sprache finden")
    check(h.sl_quittieren() in ("Status-Lampe gestoppt.", "Die Status-Lampe zeigt gerade nichts."), "Stoppen")


asyncio.run(main())

# Endpunkte
cl = TestClient(h.app)
cl.cookies.set("jarvis_auth", "x")
r = cl.get("/j/statuslampe", auth=("jarvis", "x"))
d = r.json() if r.status_code == 200 else {}
check(r.status_code == 200 and len(d.get("liste", [])) >= 15 and "muster" in d, "GET /j/statuslampe")
r = cl.post("/j/statuslampe", json={"an": False}, auth=("jarvis", "x"))
check(r.status_code == 200 and r.json()["an"] is False, "POST /j/statuslampe")
check("Status-Lampe" in (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8"), "Einstellungen-Abschnitt vorhanden")

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if fehler else 0)
