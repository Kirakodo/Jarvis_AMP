"""ThinkKira-Werkzeuge über Jarvis: virtueller USB-Anschluss -> /j/tk/link -> Brücke (PC/Handy) -> Gerät.

Brücken sind Attrappen. Aufruf: python tests/tk_link_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-tk-link-"))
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


fr = lambda b: bytes([0x94, 0xC3, len(b) >> 8, len(b) & 0xFF]) + b  # noqa: E731

# ---- Rahmen aus dem Datenstrom schneiden ----
buf = bytearray(b"xx" + fr(b"abc") + fr(b"defg")[:5])
out = h._tk_frames(buf)
check(out == [b"abc"] and bytes(buf) == fr(b"defg")[:5], f"Rahmen schneiden, Rest bleibt ({out}, {bytes(buf)!r})")
buf += fr(b"defg")[5:]
check(h._tk_frames(buf) == [b"defg"] and not buf, "Rest wird beim nächsten Stück vollständig")

# ---- Ablauf über die Endpunkte (Brücke = Attrappe) ----
h._esp_store([])
x = h.esp_upsert({"typ": "thinkkira", "modell": "sx", "name": "Kira SX", "adresse": "10.139.141.20", "verbindung": "wlan"})
calls = []


async def fake_pc(dev, action, args, timeout=30.0):
    calls.append((action, args))
    if action != "tk_raw":
        raise ValueError("unerwartet " + action)
    sent = [base64.b64decode(f) for f in args.get("senden_b64") or []]
    if sent:
        return {"frames_b64": [base64.b64encode(b"ANTWORT:" + s).decode() for s in sent]}
    await asyncio.sleep(0.05)
    return {"frames_b64": []}
h._esp_pc = fake_pc
from fastapi.testclient import TestClient  # noqa: E402

with TestClient(h.app) as cl:
    j = cl.post(f"/j/tk/link/{x['id']}/auf").json()
    check(j.get("ok") and "WLAN" in j.get("weg", ""), f"Verbindung auf: {j}")
    cl.post(f"/j/tk/link/{x['id']}/senden", content=fr(b"want")[:3])
    cl.post(f"/j/tk/link/{x['id']}/senden", content=fr(b"want")[3:] + fr(b"cmd2"))
    got = b""
    for _ in range(10):
        r = cl.get(f"/j/tk/link/{x['id']}/lesen")
        got += r.content
        if got.count(b"ANTWORT") >= 2:
            break
    check(got == fr(b"ANTWORT:want") + fr(b"ANTWORT:cmd2"), f"Antworten kommen als Rahmen zurück ({got!r})")
    check(any(a == "tk_raw" and a2.get("adresse") == "10.139.141.20" for a, a2 in calls), "Brücke bekommt Adresse und Verbindung des Geräts")
    cl.post(f"/j/tk/link/{x['id']}/zu")
    time.sleep(0.4)
    r = cl.get(f"/j/tk/link/{x['id']}/lesen")
    check(r.status_code == 410, f"nach Schließen: 410 ({r.status_code})")
    j = cl.post("/j/tk/link/gibtsnicht/auf").json()
    check(bool(j.get("fehler")), "unbekanntes Gerät: Fehler statt Absturz")

    # ---- Seite: mit Gerät kommt der virtuelle Anschluss mit, der Loader nicht ----
    async def tag(model):
        return "v0.8.0"
    h.tk_latest_tag = tag
    p = cl.get(f"/j/tk/sx/konfigurator?geraet={x['id']}").text
    check("navigator,\"serial\"" in p and x["id"] in p and "Über Jarvis verbinden" in p, "Konfigurator mit Gerät: virtueller USB-Anschluss über Jarvis")
    p = cl.get(f"/j/tk/sx/loader?geraet={x['id']}").text
    check("/j/tk/link/" not in p, "Loader-Seite bleibt ohne virtuellen Anschluss (esptool braucht echtes USB)")
    p = cl.get("/j/tk/sx/designer").text
    check("/j/tk/link/" not in p, "ohne Gerät wie bisher")

# ---- Handy: Rahmen über die Meshtastic-HTTP-API ----
ph = []


async def fake_ph(phone, action, args, timeout=40):
    ph.append((action, args))
    return {"frames": ["QUJD"]}
h._ph = fake_ph
r = asyncio.run(h._esp_phone_do("handy-1", "tk_raw", {"verbindung": "wlan", "adresse": "10.139.141.20", "senden_b64": ["eA=="], "warten_ms": 300}))
check(r == {"frames_b64": ["QUJD"]} and ph[0][0] == "lan_radio" and ph[0][1]["base"] == "http://10.139.141.20/api/v1" and ph[0][1]["put_b64"] == ["eA=="],
      f"Handy: tk_raw -> lan_radio ({ph})")
try:
    asyncio.run(h._esp_phone_do("handy-1", "tk_raw", {"verbindung": "usb", "port": "COM3"}))
    check(False, "USB übers Handy muss abgelehnt werden")
except ValueError as exc:
    check("PC" in str(exc), "USB übers Handy: klare Meldung")

# ---- PC: WLAN ohne Sitzung (HTTP-API) ----
reqs, queue = [], [b"f1", b"f2"]


def fake_req(url, method="GET", data=None, headers=None, timeout=4.0):
    reqs.append((method, url, data))
    if url.endswith("/toradio"):
        return 200, b"", {}
    return (200, queue.pop(0), {}) if queue else (200, b"", {})
h._esp_req = fake_req
r = h._tk_raw({"verbindung": "wlan", "adresse": "192.168.1.5", "senden_b64": [base64.b64encode(b"T").decode()], "warten_ms": 300})
check([base64.b64decode(f) for f in r["frames_b64"]] == [b"f1", b"f2"] and reqs[0] == ("PUT", "http://192.168.1.5/api/v1/toradio", b"T"),
      f"PC/WLAN: PUT toradio, dann fromradio leeren ({r})")

# ---- PC: USB-Sitzung bleibt offen, wird vor esptool/Befehlen geschlossen ----
import threading  # noqa: E402
opened, closed = [], []


class FakeIface:
    def __init__(self, sess):
        self.sess = sess

    def _sendToRadioImpl(self, tr):
        for k in self.sess["kunden"].values():
            k["q"].append(b"R:" + tr.SerializeToString())
            k["ev"].set()

    def close(self):
        closed.append(1)


def fake_open(a):
    s = {"kunden": {}, "nr": len(opened) + 1, "mx": threading.Lock(), "t": time.time(), "port": a.get("port")}
    s["iface"] = FakeIface(s)
    opened.append(a.get("port"))
    return s
h._tk_raw_open = fake_open
try:
    from meshtastic.protobuf import mesh_pb2  # noqa: E402
    tr = mesh_pb2.ToRadio()
    tr.want_config_id = 42
    tb = tr.SerializeToString()
    r1 = h._tk_raw({"verbindung": "usb", "port": "COM7", "senden_b64": [base64.b64encode(tb).decode()], "warten_ms": 300})
    r2 = h._tk_raw({"verbindung": "usb", "port": "COM7", "senden_b64": [], "warten_ms": 100})
    check(opened == ["COM7"] and base64.b64decode(r1["frames_b64"][0]) == b"R:" + tb and r2["frames_b64"] == [],
          f"USB: eine Sitzung für mehrere Abrufe ({opened})")
    h._tk_raw_close(port="COM7")
    check(closed == [1] and not h._tk_raw_s, "Anschluss wird freigegeben (z. B. vor esptool)")
except ImportError:
    print("(meshtastic nicht installiert: USB-Sitzung übersprungen)")

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
