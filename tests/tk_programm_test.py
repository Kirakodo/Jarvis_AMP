"""ThinkKira-Programm in Jarvis (/j/tk/app): Oberfläche ausliefern, Geräteliste mit GAT am Knoten, mehrere Fenster, Update, Live-Adresse.

Brücken und GitHub sind Attrappen. Aufruf: python tests/tk_programm_test.py
"""
import asyncio
import base64
import io
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-tk-app-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h._db_init()
fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


KN, CHIP = "knoten-abcdef123456", "ab" * 16
packen = io.BytesIO()
with zipfile.ZipFile(packen, "w") as z:
    z.writestr("index.html", "<title>ThinkKira</title>")
    z.writestr("assets/index-1.js", "export default 1")
roh = [(b"nicht da", 502)]


async def fetch(model, release, asset, key, ttl, transform=None, url=""):
    return roh[0]


calls, da, job = [], [True], {"fertig": False}


async def pc(dev, action, args, timeout=30.0, target=""):
    calls.append((action, target, args))
    if action == "knoten_thinkkira":
        return {"geraete": [{"id": CHIP, "modell": "gat", "name": "Kira GAT", "version": "0.9.18", "port": "/dev/ttyACM0"}]}
    if action == "tk_raw":
        await asyncio.sleep(0.02)
        if not da[0]:
            raise ValueError("Kabel ab")
        return {"frames_b64": [base64.b64encode(b"R:" + base64.b64decode(f)).decode() for f in args.get("senden_b64") or []]}
    if action == "esp_usb_flash":
        return {"job": "j77"}
    if action == "esp_job":
        return {**job, "ok": job["fertig"], "prozent": 50, "meldung": "", "log": "eins\nKopiere …"}
    raise ValueError("unerwartet " + action)


async def tag(model, force=False):
    return "v0.9.19"
h._tk_fetch, h._esp_pc_only, h.tk_latest_tag = fetch, pc, tag
h._pc_target = lambda d="": "pc"
h._knoten_ids = lambda online=True, voll=False: [KN]
h._esp_store([])
h.esp_upsert({"typ": "thinkkira", "modell": "sx", "name": "Kira SX", "adresse": "10.0.0.5", "verbindung": "wlan"})
h.esp_upsert({"typ": "tasmota", "name": "Steckdose", "adresse": "10.0.0.6", "verbindung": "wlan"})
from fastapi.testclient import TestClient  # noqa: E402

A = "/j/tk/app/api/"
with TestClient(h.app) as cl:
    check(cl.get("/j/tk/app/").status_code == 502, "GitHub weg und nichts gemerkt: klare Meldung statt leerer Seite")
    roh[0] = (packen.getvalue(), 200)
    r = cl.get("/j/tk/app/")
    check(r.status_code == 200 and "ThinkKira" in r.text and r.headers["content-type"].startswith("text/html"), "Startseite kommt aus dem Release")
    r = cl.get("/j/tk/app/assets/index-1.js")
    check(r.headers["content-type"].startswith("text/javascript") and "immutable" in r.headers["cache-control"], "Skripte mit richtigem Typ")
    check(cl.get("/j/tk/app/index.html").status_code == 200 and cl.get("/j/tk/app/fehlt.js").status_code == 404, "einzelne Dateien, fehlende sind 404")
    roh[0] = (b"kaputt", 200)
    check(cl.get("/j/tk/app/").status_code == 200, "kaputte neue Datei: alter Stand bleibt")

    g = cl.get(A + "geraete").json()["geraete"]
    gat, sx = next((x for x in g if x["modell"] == "gat"), {}), next((x for x in g if x["modell"] == "sx"), {})
    check(len(g) == 2 and gat.get("weg") == "usb" and gat.get("ueber") == "USB am Jarvis-Knoten", f"GAT am Knoten von selbst dabei, Steckdose nicht ({g})")
    x = next(y for y in h._esp_list() if y["id"] == gat["id"])
    check(x["port"] == KN + ":/dev/ttyACM0" and x["chip_id"] == CHIP, "Anschluss und Chip-Nummer eingetragen")
    h._tka_knoten_t[0] = 0
    check(len(cl.get(A + "geraete").json()["geraete"]) == 2, "zweite Abfrage legt kein doppeltes GAT an")

    G = A + "g/" + gat["id"] + "/"
    check(cl.post(G + "senden", json={"sitzung": "s1", "rahmen": []}).status_code == 410, "senden ohne Verbindung: 410")
    check(cl.post(G + "auf", json={"sitzung": "s1"}).status_code == 200 and cl.post(G + "auf", json={"sitzung": "s2"}).status_code == 200, "zwei Fenster am selben Gerät")
    cl.post(G + "senden", json={"sitzung": "s1", "rahmen": [base64.b64encode(b"hallo").decode()]})
    r = cl.post(A + "lesen", json={"sitzungen": ["s1", "s2", "fremd"]}).json()
    check("fremd" in r["zu"], "unbekannte Sitzung gilt als zu")
    alle = {"s1": [], "s2": []}
    for _ in range(20):
        r = cl.post(A + "lesen", json={"sitzungen": ["s1", "s2"]}).json()
        for s, l in r["rahmen"].items():
            alle[s] += [base64.b64decode(b) for b in l]
        if alle["s1"] and alle["s2"]:
            break
    check(alle == {"s1": [b"R:hallo"], "s2": [b"R:hallo"]}, f"beide Fenster bekommen die Antwort ({alle})")
    check(any(a == "tk_raw" and t == KN and d["port"] == "/dev/ttyACM0" for a, t, d in calls), "Auftrag geht an den richtigen Knoten")
    check(cl.post(G + "senden", json={"sitzung": "s1", "rahmen": ["%%%"]}).status_code == 503, "kaputter Rahmen wird abgelehnt")

    da[0] = False
    t = time.time()
    r = {}
    while not r.get("zu") and time.time() - t < 15:
        r = cl.post(A + "lesen", json={"sitzungen": ["s1"]}).json()
    check(r.get("zu") == ["s1"], "Kabel ab: Verbindung gilt als zu")
    r = cl.post(G + "auf", json={"sitzung": "s3"})
    check(r.status_code == 503 and "Kabel ab" in r.json()["fehler"], f"Verbinden sagt, warum es nicht geht ({r.text})")
    da[0] = True

    cl.post(G + "auf", json={"sitzung": "s4"})
    r = cl.post(G + "update", json={}).json()
    check(r.get("job") == "j77" and gat["id"] not in h._tka, "Update startet, Anschluss vorher frei")
    f = next(d for a, t, d in calls if a == "esp_usb_flash")
    check(f["format"] == "uf2" and f["chip_id"] == CHIP and f["modell"] == "gat", "UF2 für genau dieses GAT")
    r = cl.get(A + "job/j77").json()
    check(r["prozent"] == 50 and r["schritt"] == "Kopiere …" and calls[-1][1] == KN, f"Fortschritt vom Knoten, nicht vom PC ({r}, {calls[-1][:2]})")
    job["fertig"] = True

    check(cl.post(A + "g/gibtsnicht/auf", json={"sitzung": "s"}).status_code == 404, "unbekanntes Gerät: 404")
    for u in ("http://devsven.de/x", "https://127.0.0.1/x", "https://192.168.1.1/x", "file:///etc/passwd"):
        check(cl.post(A + "live", json={"url": u, "daten": {}}).status_code == 503, f"Live-Adresse abgelehnt: {u}")

shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{'ALLES OK' if not fehler else str(len(fehler)) + ' FEHLER'}")
os._exit(1 if fehler else 0)
