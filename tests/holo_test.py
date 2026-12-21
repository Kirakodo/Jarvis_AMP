"""Holo-Desk: Sprache (Holo-Desk an/aus, „Ich bin zu Hause“, „Druck das“ nur bei offenem Holo-Desk), Einstellungen,
Drucken ohne Netzwerk (G-Code für die SD-Karte) und mit OctoPrint/Klipper (Attrappe), Abbrechen, Drucker-Kamera.

Aufruf: python tests/holo_test.py
"""
import asyncio
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="holo-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


# 1) Sprache
FAELLE = {"Holo-Desk": "holo_an", "Jarvis, öffne den Holo Desk": "holo_an", "Zeig mir den Holodesk": "holo_an", "The holo desk": "holo_an",
          "Holo-Desk an": "holo_an", "Schließ den Holo-Desk": "holo_aus", "Holo-Desk aus": "holo_aus", "Ich bin zu Hause": "holo_start",
          "Daddy's home": "holo_start", "Was ist ein Holo-Desk?": "", "Leere den Chat": "chat_leeren", "Vollbild an": "vollbild_an"}
for satz, soll in FAELLE.items():
    ist = h._hud_match(satz)
    check(ist == soll, f"{satz!r} -> {ist or '-'} (soll {soll or '-'})")
for satz in ("Druck das", "Alright Jarvis, just print that", "Okay Jarvis, lass uns das einfach drucken", "Jarvis, start it", "Starte den Druck"):
    check(bool(h._HOLO_DRUCK.search(satz)), f"Drucken erkannt: {satz!r}")
for satz in ("Druck das Foto von gestern", "Wie drucke ich das?", "Drucker"):
    check(not h._HOLO_DRUCK.search(satz), f"kein Drucken: {satz!r}")
check(bool(h._HOLO_ABBRUCH.search("Brich den Druck ab")), "Abbrechen erkannt")
check("holo_an" in h.TOOLS["hud_bedienen"]["desc"] and "holo_drucker" in h.TOOLS["hud_bedienen"]["desc"], "hud_bedienen kennt den Holo-Desk")
r = asyncio.run(h._t_hud_bedienen({"aktion": "holo_an"}, {}))
check(r.get("_client", {}).get("hud") == "holo_an", "Werkzeug öffnet den Holo-Desk")

# Modell anlegen (fertiger Scan mit STL)
sid = "abcdef123456"
p = h.SCAN_DIR / sid
p.mkdir(parents=True, exist_ok=True)
(p / "model.stl").write_bytes(b"\0" * 80 + (1).to_bytes(4, "little") + b"\0" * 50)
h._scan_save({"id": sid, "name": "Schlüsselanhänger", "status": "fertig", "created": time.time()})


async def fake_slice(job, s):
    (h.SCAN_DIR / job["id"] / "model.gcode").write_text(";FLAVOR:Marlin\nG28\n", encoding="utf-8")
    return {"time": "42m", "gramm": 7.5, "material": "PLA"}

h._d3_slice = fake_slice

# Attrappe für OctoPrint/Moonraker
calls = []


def handler(req: httpx.Request):
    calls.append((req.method, req.url.path))
    if req.url.path == "/api/files/local":
        return httpx.Response(201, json={"done": True})
    if req.url.path == "/server/files/upload":
        return httpx.Response(201, json={"result": "ok"})
    if req.url.path == "/api/job" and req.method == "GET":
        return httpx.Response(200, json={"state": "Printing", "job": {"file": {"name": "Schluesselanhaenger.gcode"}}, "progress": {"completion": 37.5, "printTimeLeft": 1500}})
    if req.url.path == "/api/job":
        return httpx.Response(204)
    if req.url.path == "/printer/objects/query":
        return httpx.Response(200, json={"result": {"status": {"print_stats": {"state": "printing", "filename": "x.gcode", "print_duration": 600},
                                                                 "display_status": {"progress": .5}}}})
    if req.url.path == "/printer/print/cancel":
        return httpx.Response(200, json={"result": "ok"})
    if req.url.path.startswith("/webcam"):
        return httpx.Response(200, content=b"\xff\xd8\xff\xe0JPEG", headers={"content-type": "image/jpeg"})
    return httpx.Response(404)


_Real = httpx.AsyncClient


class FakeClient(_Real):
    def __init__(self, *a, **kw):
        kw.pop("verify", None)
        kw["transport"] = httpx.MockTransport(handler)
        super().__init__(*a, **kw)


with TestClient(h.app) as c:
    j = c.get("/j/holo").json()
    check(j["einstellungen"]["art"] == "sd" and not j["aktiv"], "Standard: SD-Karte, Holo-Desk nicht offen")
    check(j["modell"] == sid, "nimmt das neueste fertige Modell")

    # „Druck das“ geht nur bei offenem Holo-Desk
    r = asyncio.run(h.phase2_intent("Druck das", "pc1"))
    check(not (r or {}).get("hud") == "holo_drucker", "Holo-Desk zu: „Druck das“ geht nicht an den Holo-Desk")
    c.post("/j/holo/aktiv", json={"modell": sid}, headers={"X-Jarvis-Device": "pc1"})
    check(c.get("/j/holo").json()["aktiv"], "Gerät meldet: Holo-Desk offen")

    # ohne Netzwerk: G-Code für die SD-Karte
    r = asyncio.run(h.phase2_intent("Alright Jarvis, just print that", "pc1"))
    check(r and r.get("hud") == "holo_drucker" and "SD-Karte" in r.get("say", ""), f"SD: Antwort nennt SD-Karte ({(r or {}).get('say')})")
    check((p / "model.gcode").exists(), "G-Code liegt bereit")
    d = c.get("/j/holo/druck").json()
    check(d.get("phase") == "sd" and d.get("gcode", "").endswith("/file/gcode"), "Status: G-Code zum Herunterladen")

    # OctoPrint
    h.httpx.AsyncClient = FakeClient
    try:
        r = c.put("/j/holo", json={"art": "octoprint", "url": "octopi.local", "key": "GEHEIM123"}).json()
        check(r["einstellungen"]["key_gesetzt"] and "key" not in r["einstellungen"], "Schlüssel gespeichert, nicht zurückgegeben")
        check("GEHEIM123" not in c.get("/j/holo").text, "Schlüssel nie in der Antwort")
        r = asyncio.run(h.phase2_intent("Druck das", "pc1"))
        check(r and r.get("say", "").startswith("Druck läuft"), f"OctoPrint: „Druck läuft“ ({(r or {}).get('say')})")
        check(("POST", "/api/files/local") in calls, "OctoPrint: G-Code hochgeladen und gestartet")
        d = c.get("/j/holo/druck").json()
        check(d.get("druckt") and d.get("prozent") == 37.5 and d.get("rest_s") == 1500, f"OctoPrint: Fortschritt {d.get('prozent')} %")
        k = c.get("/j/holo/kamera")
        check(k.status_code == 200 and k.headers["content-type"] == "image/jpeg", "Drucker-Kamera über OctoPrint-Webcam")
        r = asyncio.run(h.phase2_intent("Brich den Druck ab", "pc1"))
        check(r and r.get("say") == "Druck abgebrochen." and ("POST", "/api/job") in calls, "Abbrechen per Sprache")

        # Klipper / Moonraker
        c.put("/j/holo", json={"art": "moonraker", "url": "http://klipper.local"})
        r = c.post("/j/holo/druck", json={"modell": sid}).json()
        check(r.get("ok") and r.get("phase") == "druckt" and ("POST", "/server/files/upload") in calls, "Moonraker: hochgeladen und gestartet")
        d = c.get("/j/holo/druck").json()
        check(d.get("druckt") and d.get("prozent") == 50.0 and d.get("rest_s") == 600, f"Moonraker: 50 %, Rest {d.get('rest_s')} s")
        r = c.post("/j/holo/druck/abbrechen").json()
        check(r.get("ok") and ("POST", "/printer/print/cancel") in calls, "Moonraker: abbrechen")
    finally:
        h.httpx.AsyncClient = _Real

    # Schließen: „Druck das“ geht wieder an die anderen Befehle
    c.post("/j/holo/aktiv", json={"aus": 1})
    check(not c.get("/j/holo").json()["aktiv"], "Holo-Desk zu")
    r = c.post("/j/holo/druck", json={"modell": "000000000000"}).json()
    check(not r.get("ok") and r.get("fehler"), "unbekanntes Modell: verständlicher Fehler")

html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
for frag in ("const HOLO = (() => {", "const CLAP = {", 'id="opt-holo-clap"', 'data-act="holo-open"', 'a === "holo_an"', "/j/holo/druck", 'id="holo-set"',
             "gesture_recognizer.task", ".ho-rad", "J.A.R.V.I.S"):
    check(frag in html, "HUD enthält " + frag)

print()
print("FEHLER: " + str(len(fehler)) if fehler else "Alles gut.")
sys.exit(1 if fehler else 0)
