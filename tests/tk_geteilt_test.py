"""ThinkKira per WLAN, während die ThinkKira-App mit demselben Gerät verbunden ist.

M5 und SX haben für alle Programme im WLAN nur eine Warteschlange (/api/v1/fromradio): Wer zuerst fragt, bekommt die Antwort.
Hier läuft ein nachgebautes Gerät mit echtem HTTP, dazu die App, die alle 0,4 s alles abholt. Aufruf: python tests/tk_geteilt_test.py
"""
import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-tk-geteilt-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h._db_init()
h._esp_pip("meshtastic.protobuf.mesh_pb2", "meshtastic")
from meshtastic.protobuf import mesh_pb2  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


NUM = 0x1234


class Geraet:
    """Eine Warteschlange für alle, wie webAPI in der Firmware."""
    def __init__(self):
        self.q, self.lock, self.bericht, self.name, self.modell = deque(), threading.Lock(), True, "ThinkKira SXNr2", "sx"
        self.anfragen, self.pakete, self.diebstahl = [], [], 0  # diebstahl: so viele Anmeldungen holt die App komplett weg

    def anmelden(self, nonce):
        def fr():
            f = mesh_pb2.FromRadio()
            out.append(f)
            return f
        out = []
        f = fr()
        f.my_info.my_node_num, f.my_info.device_id = NUM, bytes(range(16))
        f = fr()
        f.node_info.num, f.node_info.user.long_name = NUM, self.name
        f.node_info.user.short_name, f.node_info.user.hw_model = "S2", 110
        fr().metadata.firmware_version = "2.8.3"
        f = fr()
        f.config.lora.region, f.config.lora.hop_limit = 3, 6
        fr().moduleConfig.telemetry.device_update_interval = 900
        f = fr()
        f.channel.index, f.channel.role = 0, 1
        fr().config_complete_id = nonce
        self.q = deque(x.SerializeToString() for x in out)
        if self.diebstahl > 0:
            self.diebstahl -= 1
            self.q.clear()

    def hin(self, roh):
        t = mesh_pb2.ToRadio()
        t.ParseFromString(roh)
        with self.lock:
            if t.want_config_id:
                self.anmelden(t.want_config_id)
            elif t.HasField("packet"):
                self.pakete.append(t.packet)
                if t.packet.decoded.portnum == h.TK_PORT:
                    f = mesh_pb2.FromRadio()
                    f.packet.decoded.portnum, f.packet.decoded.payload = h.TK_PORT, b"i|0.8.15|x"
                    self.q.append(f.SerializeToString())

    def her(self):
        with self.lock:
            return self.q.popleft() if self.q else b""


g = Geraet()


class Web(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _raus(self, st, b):
        time.sleep(0.03)
        self.send_response(st)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        g.anfragen.append(self.path)
        if self.path.startswith("/json/report") and g.bericht:
            return self._raus(200, json.dumps({"data": {
                "airtime": {"seconds_since_boot": 60}, "power": {"battery_percent": 57}, "wifi": {"rssi": -54},
                "thinkkira": {"name": g.name, "kurz": "S2", "modell": g.modell, "version": "0.8.15"}}}).encode())
        self._raus(200, g.her()) if "fromradio" in self.path else self._raus(404, b"")

    def do_PUT(self):
        b = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        g.hin(b)
        self._raus(200, b)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Web)
threading.Thread(target=srv.serve_forever, daemon=True).start()
HOST = f"127.0.0.1:{srv.server_port}"
app_an = threading.Event()


def app():  # live.js: alle 0,4 s holen, bis nichts mehr da ist
    while True:
        app_an.wait()
        while h._esp_req(f"http://{HOST}/api/v1/fromradio?all=false", timeout=5)[1]:
            pass
        time.sleep(0.4)


threading.Thread(target=app, daemon=True).start()


async def handy(phone, action, args, timeout=40):
    """lan_radio und lan_http wie Lan.java"""
    def radio():
        for b in args.get("put_b64") or []:
            try:
                h._esp_req(args["base"] + "/toradio", "PUT", base64.b64decode(b), timeout=5)
            except OSError as exc:
                raise ValueError(f"Gerät antwortet nicht ({exc})") from None
            time.sleep(0.15)
        until, frames, leer = time.time() + min(args["drain_s"], 2), [], 0
        while time.time() < until:
            b = h._esp_req(args["base"] + "/fromradio?all=false", timeout=5)[1]
            if b:
                frames.append(base64.b64encode(b).decode())
                leer = 0
                continue
            leer += 1
            if args.get("stop_leer") and frames and leer >= 3:
                break
            time.sleep(0.25)
        return {"frames": frames}

    def http():
        out = []
        for q in args["anfragen"]:
            try:
                st, b, hd = h._esp_req(q["url"], q.get("methode") or "GET", timeout=5)
            except OSError as exc:
                out.append({"status": 0, "fehler": str(exc)})
                continue
            out.append({"status": st, "body_b64": base64.b64encode(b).decode(), "headers": dict(hd or {})})
        return {"antworten": out}
    return await asyncio.to_thread(radio if action == "lan_radio" else http)


async def bruecke(dev, action, args, timeout=30.0):
    return await h._esp_phone_do("handy-1", action, args)


async def kein_release(x):
    return {}

h._ph, h._esp_pc, h.esp_latest = handy, bruecke, kein_release


def eintrag(**mehr):
    h._esp_store([])
    return h.esp_upsert({"typ": "thinkkira", "modell": "sx", "name": "ThinkKira SXNr2", "adresse": HOST, "verbindung": "wlan", **mehr})


def status(x):
    x = next(y for y in h._esp_list() if y["id"] == x["id"])
    return asyncio.run(h.esp_status("hud", x)), next(y for y in h._esp_list() if y["id"] == x["id"])


# ---- Status: allein und mit verbundener App ----
x = eintrag()
st, y = status(x)
check(st["online"] and y["chip_id"] and y["geraet_name"] == g.name and y["version"] == "0.8.15", "ohne App: online, Chip-Nummer gelernt")
app_an.set()
g.anfragen.clear()
st = [status(x)[0] for _ in range(10)]
check(all(s["online"] and s["akku"] == 57 and s["rssi"] == -54 for s in st), f"App verbunden: 10 von 10 Prüfungen online ({sum(s['online'] for s in st)})")
app_an.clear()
time.sleep(1)

# ---- Jarvis nimmt der App nichts weg ----
g.q = deque([b"\x40\x01"])
status(x)
check(len(g.q) == 1, "Prüfen lässt Nachrichten für die App liegen")
g.q.clear()

# ---- Schlimmster Fall: App holt jede Anmeldung weg, Chip-Nummer noch unbekannt ----
x = eintrag()
g.diebstahl = 99
st, y = status(x)
check(st["online"] and not y.get("chip_id"), f"online auch ohne Anmeldung ({st.get('fehler')})")

# ---- Befehle: Anmeldung wird wiederholt, der Befehl geht genau einmal hinaus ----
for weg, ruf in (("Handy", lambda: asyncio.run(h._ph_tk_cmd("handy-1", HOST, ["info"], 1))), ("PC", lambda: h._tk_http_cmd(HOST, ["info"], 1))):
    g.diebstahl, g.pakete = 1, []
    r = ruf()
    check(r["geraet"].get("chip_id") and r["antworten"] == ["i|0.8.15|x"] and len(g.pakete) == 1, f"{weg}: zweite Anmeldung klappt, Befehl nur einmal")
g.diebstahl = 99
try:
    asyncio.run(h._ph_tk_cmd("handy-1", HOST, ["info"], 1))
    check(False, "ohne Antwort muss ein Fehler kommen")
except ValueError as exc:
    check("ThinkKira-App" in str(exc), f"Fehler nennt den möglichen Grund: {exc}")
g.diebstahl = 0

# ---- Einstellungen: fehlt der Abschnitt, wird nichts geschrieben (sonst gingen die anderen Werte darin verloren) ----
g.pakete = []
asyncio.run(h._ph_tk_cfg("handy-1", {"adresse": HOST, "aktion": "setzen", "feld": "lora.hop_limit", "wert": "5"}))
check(len(g.pakete) == 1, "Setzen mit vollständigem Abschnitt schreibt")
try:
    asyncio.run(h._ph_tk_cfg("handy-1", {"adresse": HOST, "aktion": "setzen", "feld": "power.ls_secs", "wert": "5"}))
    check(False, "Setzen ohne Abschnitt muss abbrechen")
except ValueError as exc:
    check("Nichts geändert" in str(exc) and len(g.pakete) == 1, f"Setzen ohne Abschnitt schreibt nichts: {exc}")

# ---- Anderes Gerät unter der Adresse, altes Gerät ohne Bericht, Gerät weg ----
x = eintrag(modell="m5", name="ThinkKira M5Nr1")
g.diebstahl = 99
st, _ = status(x)
check(not st["online"] and "anderes Gerät" in st["fehler"], f"SX unter der Adresse des M5: {st.get('fehler')}")
g.diebstahl, g.bericht = 0, False
st, _ = status(eintrag())
check(st["online"], "ältere Firmware ohne Bericht: wie bisher über die Anmeldung")
srv.shutdown()
srv.server_close()
st, _ = status(eintrag())
check(not st["online"] and st.get("fehler"), f"Gerät aus: nicht erreichbar ({st.get('fehler')})")

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.stdout.flush()
os._exit(1 if fehler else 0)
