"""Google Play für die simulierten Android-Handys (Option je Handy, Standard aus).

Nachgestellt: Sven fragt „Kann ich mit simulierten Handys Google-Play-Apps testen?“ und will es als Option.
Der Umschalter auf dem Server (root) wird durch einen Auftragsordner im Temp-Ordner ersetzt: geprüft wird, was Jarvis
dort als Auftrag ablegt und wie es den Status (gplay, gsf) anzeigt. Aufruf: python tests/android_gplay_test.py
"""
import asyncio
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
tmp = Path(tempfile.mkdtemp(prefix="hud-gplay-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
CTL = tmp / "ctl-android"
CTL.mkdir()
os.environ["JARVIS_ANDROID_CTL"] = str(CTL)
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


def status(n, **kw):
    st = {"state": "running", "msg": "Android 13.0.0 laeuft", "handy": n, "multi": 1, "follow": 1, "manual": 0, "version": "13.0.0",
          "width": 720, "height": 1280, "dpi": 320, "gp_ok": 1, "gplay": 0, "gsf": "", "t": 1}
    st.update(kw)
    (CTL / ("status" if n == 1 else f"status-{n}")).write_text("".join(f"{k}={v}\n" for k, v in st.items()), encoding="utf-8")


def auftrag(n):
    f = CTL / ("request" if n == 1 else f"request-{n}")
    if not f.exists():
        return {}
    d = dict(ln.split("=", 1) for ln in f.read_text(encoding="utf-8").splitlines() if "=" in ln)
    f.unlink()
    return d


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._p3_init()
    c = TestClient(h.app)

    # Altes Skript (ohne gp_ok): Option gesperrt, klare Meldung
    status(1, gp_ok="")
    sy = c.get("/j/android/system").json()
    check(sy["gplay_geht"] is False, "altes Skript: Google Play nicht wählbar")
    r = c.post("/j/android/gplay", json={"an": True, "handy": 1}).json()
    check("Einrichtungs-Skript" in r.get("fehler", ""), f"altes Skript: Hinweis auf Skript ({r})")
    check(not auftrag(1), "altes Skript: kein Auftrag")

    # Neues Skript: Standard aus
    status(1)
    status(2, version="15.0.0")
    sy = c.get("/j/android/system").json()
    check(sy["gplay_geht"] and "16.0.0" not in sy["gplay_versionen"] and "13.0.0" in sy["gplay_versionen"], "Versionen 12–15")
    hs = {x["n"]: x for x in c.get("/j/android/handys").json()["handys"]}
    check(hs[1]["google_play"] is False and hs[2]["google_play"] is False, "Standard: Google Play aus")

    # Einschalten über das Fenster (Umstellen mit Haken)
    r = c.post("/j/android/system", json={"version": "13.0.0", "gplay": True}).json()
    a = auftrag(1)
    check(r.get("ok") and a.get("gplay") == "1" and a.get("version") == "13.0.0", f"Fenster: Auftrag mit gplay=1 ({a})")
    # Umstellen ohne gplay-Angabe behält den Stand
    status(1, gplay=1)
    c.post("/j/android/system", json={"version": "14.0.0"})
    check(auftrag(1).get("gplay") == "1", "Version wechseln behält Google Play")
    # Android 16 geht nicht mit Google Play
    r = c.post("/j/android/system", json={"version": "16.0.0", "gplay": True}).json()
    check("12 bis 15" in r.get("fehler", "") and not auftrag(1), "Android 16 + Google Play abgelehnt")

    # Android-ID: noch nicht da -> Auftrag zum Auslesen
    r = c.post("/j/android/gplay", json={"id": True, "handy": 1}).json()
    check(r.get("ok") and not r.get("android_id") and auftrag(1).get("action") == "gsf", "ID fehlt: Umschalter liest sie aus")
    status(1, gplay=1, gsf="3912345678901234567")
    r = c.post("/j/android/gplay", json={"id": True, "handy": 1}).json()
    check(r.get("android_id") == "3912345678901234567" and "uncertified" in r.get("registrieren", ""), "ID + Registrier-Link")

    # Per Sprache (ohne Fenster)
    h._and_save(aktiv=1)
    r = await h.phase2_intent("Welche Android-ID hat das Android-Handy für Google Play?", "pc")
    check(r and "3912345678901234567" in r["say"], f"Sprache: ID ({r and r['say']})")
    r = await h.phase2_intent("Schalte Google Play auf Handy 2 ein", "pc")
    a = auftrag(2)
    check(r and a.get("gplay") == "1" and a.get("version") == "15.0.0", f"Sprache: Handy 2 einschalten ({a}, {r and r['say']})")
    check(r and "registrier" in r["say"], "Sprache: Hinweis auf Registrierung")
    status(2, version="15.0.0", gplay=1)
    r = await h.phase2_intent("Mach den Play Store auf dem Android-Handy 2 aus", "pc")
    check(auftrag(2).get("gplay") == "0", f"Sprache: ausschalten ({r and r['say']})")
    g = await h._and_gp_voice("Öffne Google Play auf dem Android-Handy")
    check(g is None and not auftrag(1), "„Öffne Google Play“ schaltet nichts um (öffnet nur die App)")
    r = await h.phase2_intent("Schalte Google Play auf dem Android-Handy ein", "pc")
    check(r and "schon an" in r["say"] and not auftrag(1), f"schon an: kein Neustart ({r and r['say']})")

    # Neues Handy mit Google Play (Sprache)
    r = await h.phase2_intent("Erstelle ein neues Android-Handy mit Google Play", "pc")
    a = auftrag(3)
    check(a.get("gplay") == "1" and a.get("version") == "13.0.0", f"Sprache: neues Handy mit Google Play ({a}, {r and r['say']})")
    status(3, gplay=1)
    r = await h.phase2_intent("Erstelle ein neues Android-Handy mit Android 9", "pc")
    check(auftrag(4).get("gplay") == "0", "neues Handy ohne Google Play: Standard aus")

    # Werkzeug für den Agenten
    r = await h.TOOLS["android_google_play"]["fn"]({"aktion": "status", "handy": 3}, {})
    check(r.get("google_play") is True and r.get("handy") == 3, f"Werkzeug: Stand ({r})")
    r = await h.TOOLS["android_handys"]["fn"]({"aktion": "neu", "version": "11", "google_play": "ja"}, {})
    check("12 bis 15" in r.get("fehler", ""), "Werkzeug: Android 11 + Google Play abgelehnt")
    check("Google Play" in h.and_handy_say(), "Liste nennt Google Play")

    print("\nAlles gut." if not fehler else f"\n{len(fehler)} Fehler.")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
