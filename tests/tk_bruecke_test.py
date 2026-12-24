"""ThinkKira-Brücke am Jarvis-Knoten: Suchen, Koppeln, Schlüssel, zwei Programme am selben GAT, Sperre bei Aufträgen, Update.

Das GAT ist eine Attrappe. Aufruf: python tests/tk_bruecke_test.py
"""
import asyncio
import base64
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
tmp = Path(tempfile.mkdtemp(prefix="hud-tk-br-"))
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


import json  # noqa: E402
import threading  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

try:
    from meshtastic.protobuf import mesh_pb2
except ImportError:
    print("(meshtastic nicht installiert: Test übersprungen)")
    sys.stdout.flush()
    os._exit(0)
b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
CHIP = "00112233445566778899aabbccddeeff"
h._TKB_DATEI = tmp / "bruecke.json"
ports = [{"port": "/dev/ttyACM0", "vid": "239A", "pid": "8029", "seriennr": "S1"}, {"port": "/dev/ttyUSB0", "vid": "10C4", "pid": "EA60", "seriennr": "Z"}]
h._esp_usb_ports = lambda: [dict(p) for p in ports]
gefragt = []


def fake_cmd(a):
    gefragt.append(a["port"])
    return {"antworten": ["m|gat|0.9.18"], "geraet": {"name": "GAT", "kurz": "GAT", "chip_id": CHIP, "hw": "RAK4631"}}
h._tk_cmd = fake_cmd


class Funk:
    """USB-Verbindung zum GAT: schickt jeden Rahmen an alle Kunden, wie die echte Klasse Raw."""
    offen = 0

    def __init__(self, kunden):
        self.kunden, self.gesendet, self._jv_dead = kunden, [], False
        Funk.offen += 1

    def _sendToRadioImpl(self, tr):
        self.gesendet.append(tr.SerializeToString())
        self.rein(b"AW:" + tr.SerializeToString())

    def rein(self, b):
        for k in list(self.kunden.values()):
            k["q"].append(b)
            k["ev"].set()

    def close(self):
        self._jv_dead = True
        Funk.offen -= 1


def fake_open(a):
    if h._tk_belegt.get(a["port"]):
        raise RuntimeError("beschäftigt")
    kunden = {}
    h._tk_raw_nr[0] += 1
    return {"iface": Funk(kunden), "kunden": kunden, "nr": h._tk_raw_nr[0], "mx": threading.Lock(), "t": 0, "port": a["port"]}
h._tk_raw_open = fake_open

h._tkb_suchen()
h._tkb_suchen()
check(gefragt == ["/dev/ttyACM0"] and list(h._tkb_geraete) == [CHIP], f"GAT einmal erkannt, Zigbee-Stick nie angefasst ({gefragt})")

srv = h._tkb_server(0, "127.0.0.1")
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{srv.server_address[1]}"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ruf(m, p, d=None, token=""):
    r = urllib.request.Request(B + p, method=m, data=json.dumps(d).encode() if d is not None else None, headers={"Authorization": "Bearer " + token} if token else {})
    try:
        with opener.open(r, timeout=15) as a:
            return a.status, json.loads(a.read() or b"{}"), dict(a.headers)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), dict(e.headers)


st, d, hd = ruf("GET", "/tk/info")
check(st == 200 and d["modelle"] == ["gat"] and "GAT" not in json.dumps(d) and hd["Access-Control-Allow-Origin"] == "*", f"Info ohne Kopplung verrät nur den Typ ({d})")
check(ruf("GET", "/tk/geraete")[0] == 401 and ruf("POST", f"/tk/g/{CHIP}/update", {})[0] == 401, "ohne Schlüssel gesperrt")
check(ruf("POST", "/tk/koppeln", {"code": "", "name": "x"})[0] == 403, "ohne gezeigten Code keine Kopplung")
code = h._pc_do("knoten_thinkkira", {"aktion": "code"})["code"] if os.name != "nt" else h._tkb_verwalten({"aktion": "code"})["code"]
falsch = "000000" if code != "000000" else "111111"
for _ in range(5):
    st, d, _h = ruf("POST", "/tk/koppeln", {"code": falsch, "name": "x"})
check(st == 403 and "Zu oft" in d["fehler"] and ruf("POST", "/tk/koppeln", {"code": code})[0] == 403, "fünf falsche Versuche: Code ungültig")
tokens = []
for n in ("PC", "Handy"):
    code = h._tkb_verwalten({"aktion": "code"})["code"]
    st, d, _h = ruf("POST", "/tk/koppeln", {"code": code, "name": n})
    tokens.append(d.get("token", ""))
check(all(tokens) and tokens[0] != tokens[1] and ruf("POST", "/tk/koppeln", {"code": code})[0] == 403, "PC und Handy gekoppelt, Code gilt nur einmal")
check(tokens[0] not in h._TKB_DATEI.read_text(), "Schlüssel nur als Prüfsumme gespeichert")
pc, handy = tokens
st, d, _h = ruf("GET", "/tk/geraete", token=pc)
check(d["geraete"] == [{"id": CHIP, "modell": "gat", "name": "GAT", "kurz": "GAT", "version": "0.9.18"}], f"Geräteliste ({d})")

G = f"/tk/g/{CHIP}"
hb = mesh_pb2.ToRadio()
hb.want_config_id = 7
rahmen = b64(hb.SerializeToString())
ruf("POST", G + "/lesen", {"sitzung": "a1"}, pc)
ruf("POST", G + "/lesen", {"sitzung": "b1"}, handy)
check(ruf("POST", G + "/senden", {"sitzung": "a1", "rahmen": [rahmen]}, pc)[0] == 200, "senden")
a, b = ruf("POST", G + "/lesen", {"sitzung": "a1"}, pc)[1], ruf("POST", G + "/lesen", {"sitzung": "b1"}, handy)[1]
check(a == b and a["rahmen"] == [b64(b"AW:" + hb.SerializeToString())] and Funk.offen == 1, f"beide bekommen alles, nur eine USB-Verbindung ({a})")
ruf("POST", G + "/zu", {"sitzung": "b1"}, handy)
check(Funk.offen == 1 and ruf("POST", G + "/lesen", {"sitzung": "a1"}, pc)[0] == 200, "Handy trennt, PC bleibt verbunden")

# Auftrag (Update, Abfrage von Jarvis) braucht den Anschluss allein
with h._tk_sperre("/dev/ttyACM0"):
    check(Funk.offen == 0, "Auftrag: Verbindung zu")
    check(ruf("POST", G + "/lesen", {"sitzung": "a1"}, pc)[0] == 410, "Programm erfährt, dass es neu verbinden muss")
    check(ruf("POST", G + "/lesen", {"sitzung": "a2"}, pc)[0] == 503 and Funk.offen == 0, "während des Auftrags öffnet niemand den Anschluss")
    n = len(gefragt)
    h._tkb_ports.clear()
    h._tkb_suchen()
    check(len(gefragt) == n, "Suche wartet während des Auftrags")
check(ruf("POST", G + "/lesen", {"sitzung": "a3"}, pc)[0] == 200 and Funk.offen == 1, "danach wieder verbunden")

# Update: ein Auftrag für alle
flash = []


def fake_flash(a):
    flash.append(a)
    h._esp_pc_jobs["j1"] = {"id": "j1", "t": time.time(), "fertig": False, "ok": None, "prozent": 40, "log": "eins\nKopiere …\n", "meldung": ""}
    return {"job": "j1"}
h._esp_usb_flash = fake_flash
r1, r2 = ruf("POST", G + "/update", {}, pc)[1], ruf("POST", G + "/update", {}, handy)[1]
check(r1 == r2 == {"job": "j1"} and len(flash) == 1 and flash[0]["chip_id"] == CHIP and flash[0]["url"].endswith("/latest/download/thinkkira-gat.uf2"), f"Update nur einmal gestartet ({flash})")
check(ruf("GET", "/tk/job/j1", token=pc)[1] == {"fertig": False, "ok": None, "prozent": 40, "meldung": "", "schritt": "Kopiere …"}, "Fortschritt")
h._esp_pc_jobs["fremd"] = dict(h._esp_pc_jobs["j1"])
check(ruf("GET", "/tk/job/fremd", token=pc)[0] == 404, "andere Aufträge des Knotens bleiben verborgen")

h._esp_pc_jobs["j1"]["fertig"] = h._esp_pc_jobs["fremd"]["fertig"] = True
n = len(gefragt)
h._tkb_suchen()
h._tkb_suchen()
check(len(gefragt) == n + 1, "nach dem Update einmal neu gefragt (neue Version)")

kid = next(k["id"] for k in h._tkb_kunden() if k["name"] == "Handy")
h._tkb_verwalten({"aktion": "loesen", "kunde": kid})
check(ruf("GET", "/tk/geraete", token=handy)[0] == 401 and ruf("GET", "/tk/geraete", token=pc)[0] == 200, "entferntes Handy ist gesperrt, PC nicht")
h._tkb_ports.clear()
h._tkb_suchen()
ports.pop(0)
h._tkb_suchen()
check(not h._tkb_geraete and ruf("POST", G + "/lesen", {"sitzung": "a9"}, pc)[0] == 404, "Kabel gezogen: Gerät weg")

print("\nALLES OK" if not fehler else f"\n{len(fehler)} FEHLER")
sys.stdout.flush()
os._exit(1 if fehler else 0)
