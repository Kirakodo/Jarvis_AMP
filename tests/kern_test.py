"""Jarvis-Kreis-Stil je Gerät (Klassisch, Jarvis-Auge, Glut-Kugel, HUD-Gyroskop).

Prüft ohne Browser: Einstellung speichern (Standard + je Gerät, zurück auf Standard), Prüfung falscher Werte,
Ereignis "kern" an alle Geräte, Werkzeug kreis_stil per Sprache (dieses Gerät, alle, Gerätename), Werkzeug-Bereich,
Gehirn-Eintrag und dass das HUD die Teile enthält (Modul KERN3D, Designer, alte Kreise ruhen). Aufruf: python tests/kern_test.py
"""
import asyncio
import json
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
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="kern-test-"))
hud = tmp / "hud"
shutil.copytree(ROOT / "server" / "hud", hud, ignore=shutil.ignore_patterns("data"))
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

events = []
_emit = h.emit
h.emit = lambda t, d: (events.append((t, d)), _emit(t, d))[1]
h._db_init()
h._p3_init()
c = TestClient(h.app)

# 1. Abfrage ohne Einstellung
r = c.get("/j/kern").json()
check(r["kern"]["std"] == "klassisch" and r["kern"]["geraete"] == {} and set(r["stile"]) == {"klassisch", "auge", "glut", "gyro"}, "Standard klassisch, 4 Stile")

# 2. Standard für alle + je Gerät
r = c.post("/j/kern", json={"stil": "glut"}).json()
check(r.get("ok") and r["kern"]["std"] == "glut", "Standard für alle: Glut-Kugel")
check(any(t == "kern" and d["std"] == "glut" for t, d in events), "Ereignis kern an alle Geräte")
r = c.post("/j/kern", json={"geraet": "handy-1", "stil": "auge"}).json()
check(r["kern"]["geraete"] == {"handy-1": "auge"} and r["kern"]["std"] == "glut", "Handy eigener Stil: Auge")
r = c.post("/j/kern", json={"geraet": "handy-1", "stil": "HUD-Gyroskop"}).json()
check(r["kern"]["geraete"]["handy-1"] == "gyro", "deutscher Name wird erkannt")
r = c.post("/j/kern", json={"geraet": "handy-1", "stil": ""}).json()
check("handy-1" not in r["kern"]["geraete"], "Gerät folgt wieder dem Standard")
r = c.post("/j/kern", json={"glut": False}).json()
check(r.get("ok") and r["kern"]["glut"] is False and r["kern"]["std"] == "glut", "Glutfarben aus, Stil bleibt")
c.post("/j/kern", json={"glut": True})

# 3. falsche Werte
check(c.post("/j/kern", json={"stil": "pizza"}).status_code == 400, "unbekannter Stil abgelehnt")
check(c.post("/j/kern", json={"geraet": "../x", "stil": "auge"}).status_code == 400, "ungültige Geräte-ID abgelehnt")
check(c.post("/j/kern", content=b"kein json", headers={"content-type": "application/json"}).status_code == 400, "kein JSON abgelehnt")
check(c.post("/j/kern", json={}).status_code == 400, "leere Anfrage abgelehnt")
h._kv_set("kern", {"std": "quatsch", "geraete": {"a": "auge", "b": "falsch"}})
k = h.kern_get()
check(k["std"] == "klassisch" and k["geraete"] == {"a": "auge"}, "kaputte Werte werden bereinigt")
h._kv_set("kern", {})

# 4. per Sprache
t = h.TOOLS["kreis_stil"]
run = lambda a, ctx=None: asyncio.run(t["fn"](a, ctx or {}))  # noqa: E731
m = run({"stil": "Glut-Kugel", "geraet": "dieses"}, {"dev": "pc-1"})
check(h.kern_get()["geraete"].get("pc-1") == "glut" and "Glut-Kugel" in m["meldung"], "„Kreis auf Glut-Kugel“ für dieses Gerät")
m = run({"stil": "gyroskop", "geraet": "alle"})
check(h.kern_get()["std"] == "gyro", "„alle Geräte Gyroskop“ setzt Standard")
h._kv_set("device_names", {"spot-9": "Echo Spot Küche"})
m = run({"stil": "auge", "geraet": "Küche"})
check(h.kern_get()["geraete"].get("spot-9") == "auge", "Gerät über Namen gefunden")
m = run({"geraet": "Küche", "zuruecksetzen": "ja"})
check("spot-9" not in h.kern_get()["geraete"] and "Standard" in m["meldung"], "Gerät per Sprache zurück auf Standard")
m = run({})
check("HUD-Gyroskop" in m["meldung"], "ohne Angaben: sagt Einstellung")
check("fehler" in run({"stil": "pizza"}), "falscher Stil per Sprache: Fehler")
check("fehler" in run({"stil": "auge", "geraet": "Toaster"}), "unbekanntes Gerät: Fehler")
check(h._tb_of("kreis_stil") == "visi" and "visi" in h._tb_match("Jarvis, stell den Kreis auf Glut-Kugel"), "Werkzeug-Bereich Visi & Kreis")

# 5. Gehirn
rows = h._q("SELECT text FROM facts WHERE ref=?", ("kern:stil",))
check(bool(rows) and "Jarvis-Kreises" in rows[-1]["text"], "Einstellung im Gehirn")

# 6. HUD enthält alles
html = (hud / "index.html").read_text(encoding="utf-8")
for teil, name in [("const KERN3D = (() =>", "Modul KERN3D"), ('id="ds-k3d-ger"', "Designer: Gerät"), ('id="ds-k3d-stil"', "Designer: Stil"),
                   ('id="ds-k3d-pv"', "Designer: Vorschau"), ('ev.type === "kern"', "Ereignis kern im HUD"), ("mic: () => micAn", "Mikrofon für den Kreis"),
                   ('if (document.body.classList.contains("k3d")) return false;', "alter Punkte-Kern ruht"), ('body.k3d .core > svg > :not(defs)', "alte Ringe aus, Schrift bleibt"),
                   ("auge(q, r)", "Stil Auge"), ("glut(q, r)", "Stil Glut-Kugel"), ("gyro(q, r)", "Stil Gyroskop"), ('el.hasAttribute("data-noset")', "Designer-Auswahl nicht doppelt per Sprache")]:
    check(teil in html, name)

shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
