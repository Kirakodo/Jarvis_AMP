"""Alarme der Apps von devsven.de (28.12., „warum melden meine Apps immer kritisch, dass sie offline sind“): jede Prüfung zählt
einmal, dieselbe Störung meldet sich nur einmal, mehrere Apps gleichzeitig = ein Alarm, Nebenprüfungen nur gelb, echte Ausfälle bleiben rot.
Kein Netz nötig. Aufruf: python tests/dsv_alarm_test.py
"""
import asyncio
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-dsval-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = 0
T = int(time.time())
push, ansagen = [], []


def check(ok, name):
    global fehler
    print(("OK    " if ok else "FEHLT ") + name)
    fehler += 0 if ok else 1


def stand(t, **apps):
    """name -> Fehlertext ('' = geht, 'ads:…' = Nebenprüfung)"""
    out = []
    for name, f in apps.items():
        neben = f.startswith("ads:")
        checks = [{"key": "online", "name": "Webseite", "bereich": "Erreichbarkeit", "status": "err" if f and not neben else "ok", "text": f or "200"},
                  {"key": "adstxt", "name": "ads.txt", "bereich": "Werbung", "status": "err" if neben else "ok", "text": f[4:] if neben else "ok"}]
        out.append({"id": name.lower(), "name": name, "letzte": {"zeit": T + t, "gesamt": "err" if f else "ok", "ms": 1, "checks": checks}})
    h._dsv_store("d", {"apps": out})
    h._dsv_alarms({"id": "d"})


def aktiv():
    return {a["key"]: a["level"] for a in h._q("SELECT * FROM alarms WHERE active=1")}


async def main():
    h._db_init()

    async def seiten(level, text):
        if level == "rot":
            push.append(text)
    h._alarm_side_effects = seiten
    h.announce = lambda t, *a, **k: ansagen.append(t)

    async def ruhe():
        await asyncio.sleep(0.01)

    # Ein Aussetzer, dreimal gelesen
    for _ in range(3):
        stand(0, Blog="keine Antwort (6002 ms)", Shop="")
    await ruhe()
    check(not aktiv() and not push, f"ein einzelner Aussetzer macht keinen Alarm: {aktiv()}")
    stand(300, Blog="", Shop="")
    check(not ansagen, "und keine Entwarnung")

    # Echter Ausfall einer App, Fehlertext wechselt
    for i in range(1, 5):
        stand(300 + i * 300, Blog=f"keine Antwort ({6000 + i} ms)", Shop="")
        await ruhe()
    check(aktiv() == {"sys:d:blog": "rot"} and len(push) == 1, f"echter Ausfall: genau eine Meldung: {push}")
    check("6004" in h._q("SELECT text FROM alarms WHERE key='sys:d:blog'", one=True)["text"], "Text bleibt trotzdem aktuell")
    stand(3000, Blog="", Shop="")
    check(not aktiv() and ansagen == ["Blog funktioniert wieder."], f"Entwarnung: {ansagen}")

    # Nebenprüfung
    push.clear()
    for i in range(3):
        stand(4000 + i, Blog="ads:ads.txt fehlt", Shop="")
    await ruhe()
    check(aktiv() == {"sys:d:blog": "gelb"} and not push, f"ads.txt nur gelb: {aktiv()}")
    stand(4100, Blog="", Shop="")
    check(not aktiv(), "gelb verschwindet")

    # Ganzer Webspace weg
    ansagen.clear()
    alle = {n: "keine Antwort" for n in ("Blog", "Shop", "Regalblick", "ChallengeMe")}
    for i in range(4):
        stand(5000 + i, **alle)
        await ruhe()
    check(aktiv() == {"sys:d:sammel": "rot"} and len(push) == 1, f"vier Apps weg = eine Meldung: {push}")
    stand(5100, **{**alle, "Blog": "", "Shop": ""})
    await ruhe()
    check(aktiv() == {"sys:d:sammel": "rot"} and len(push) == 1 and not ansagen, "Teilweise zurück: weiter ein Alarm, keine neue Meldung")
    stand(5200, **{n: "" for n in alle})
    check(not aktiv() and len(ansagen) == 1 and ansagen[0].startswith("Alle Apps funktionieren wieder"), f"eine Entwarnung für alle: {ansagen}")

    # Jarvis startet mitten in der Störung neu
    for i in range(2):
        stand(6000 + i, **alle)
    await ruhe()
    push.clear()
    for d in (h._dsv_fails, h._dsv_neben, h._dsv_gezaehlt, h._dsv_sammel):
        d.clear()
    for i in range(3):
        stand(6100 + i, **alle)
        await ruhe()
    check(not push and aktiv() == {"sys:d:sammel": "rot"}, f"nach Neustart keine zweite Meldung: {push}")


asyncio.run(main())
print("FEHLER:" if fehler else "ALLES OK", fehler or "")
os._exit(1 if fehler else 0)
