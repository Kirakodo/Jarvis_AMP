"""ThinkKira per USB über Jarvis/Jarvis-Knoten: richtiges Gerät prüfen, Werte behalten, GAT am Pi, Wetter mit Ort.

Geräte und esptool sind Attrappen. Aufruf: python tests/tk_usb_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-tk-usb-"))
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


ID = "00112233445566778899aabbccddeeff"
AND = "ff112233445566778899aabbccddee01"
ports = [{"port": "P1", "vid": "1A86"}]
h._esp_usb_ports = lambda: ports
h._esp_esptool_cmd = lambda port="": ["esptool"]
h._tk_raw_close = lambda **k: None
h.time.sleep = lambda s: None
chip = {"id": ID, "rc": 0}
laeufe = []


class R:
    def __init__(self, rc):
        self.returncode, self.stdout, self.stderr = rc, b"", b""


def fake_run(cmd, **k):
    laeufe.append(cmd)
    if "dump_mem" in cmd and not chip["rc"]:
        Path(cmd[-1]).write_bytes(bytes.fromhex(chip["id"]))
    return R(chip["rc"] if "dump_mem" in cmd else 0)


class FakePopen:
    def __init__(self, cmd, **k):
        laeufe.append(cmd)
        self.stdout = open(os.devnull, "rb")

    def wait(self, timeout=None):
        return 0


echt_run = h._subprocess.run
h._subprocess.run, h._subprocess.Popen = fake_run, FakePopen
sync = lambda titel, fn: {"meldung": fn(lambda *a: None)}  # noqa: E731
h._esp_job = sync

leer = tmp / "voll.bin"  # Abbild wie im Release: gemerkte Werte nur 0xFF, Partitionstabelle bei 0x8000
b = bytearray(b"\xe9" + b"\x01" * 0x1FFFF)
b[0x8000:0x8002] = b"\xaa\x50"
b[0x9000:0xE000] = b"\xff" * 0x5000
leer.write_bytes(b)
b[0x9000:0x9004] = b"WERT"
sicherung = tmp / "sicherung.bin"
sicherung.write_bytes(b)
h._esp_fw_file = lambda a: Path(a["datei"])


def flash(**k):
    laeufe.clear()
    a = {"port": "P1", "datei": str(leer), "chip": "esp32s3", "modell": "m5", "chip_id": ID, "name": "Kira", **k}
    try:
        h._esp_usb_flash(a)
        err = ""
    except RuntimeError as exc:
        err = str(exc)
    return err, next((c for c in laeufe if "write_flash" in c), None)


err, w = flash()
check(not err and w[w.index("write_flash") + 1::2] == ["0x0", "0xe000"], f"richtiges Gerät: gemerkte Werte ausgelassen ({err} {w})")
t1, t2 = Path(w[-3]).read_bytes(), Path(w[-1]).read_bytes()
check(t1 == leer.read_bytes()[:0x9000] and t2 == leer.read_bytes()[0xE000:], "beide Teile haben den richtigen Inhalt")
err, w = flash(datei=str(sicherung))
check(not err and w[-2:] == ["0x0", str(sicherung)], "Sicherung wird ganz zurückgespielt")
err, w = flash(loeschen=True)
check(not err and "--erase-all" in w and w[-1] == str(leer), "mit Löschen: ganzes Abbild")
chip["id"] = AND
err, w = flash()
check("anderes Gerät" in err and w is None and any("watchdog_reset" in c for c in laeufe), f"falsche Chip-Nummer: nichts geschrieben, Gerät startet wieder ({err})")
chip["id"] = "".join(reversed([ID[i:i + 2] for i in range(0, 32, 2)]))
check(not flash()[0], "Reihenfolge der Bytes egal")
chip["rc"] = 1
err, w = flash()
check("nicht lesen" in err and w is None, "Chip-Nummer nicht lesbar: nichts geschrieben")
err, w = flash(modell="sx", chip_id="")
check("ThinkKira M5" in err and w is None, f"SX-Firmware auf M5-Anschluss: abgelehnt ({err})")
ports[0]["vid"] = "303A"
h._tk_cmd = lambda a: {"geraet": {"hw": "HELTEC_V4", "chip_id": AND}}
check(not flash(modell="sx", chip_id="")[0], "SX ohne bekannte Chip-Nummer: Typ passt")
h._tk_cmd = lambda a: {"geraet": {"hw": "107"}}
check(flash(modell="sx", chip_id="")[1] is None, "Gerät meldet anderen Typ: abgelehnt")


def stumm(a):
    raise RuntimeError("keine Antwort")
h._tk_cmd = stumm
check(flash(modell="sx", chip_id="")[1] is not None, "leeres Gerät ohne Antwort: aufspielen geht")
h._tk_cmd = lambda a: {"geraet": {"hw": "107"}}
check(flash(modell="", chip_id="")[1] is not None, "andere ESP-Geräte wie bisher")

# ---- GAT am Pi: Laufwerk selbst einhängen ----
ports[:] = [{"port": "G1", "vid": "239A"}]
lauf, kn = tmp / "uf2", []
uf2 = tmp / "gat.uf2"
uf2.write_bytes(b"UF2" * 1000)
platte = {"name": "nix-da", "fstype": "vfat", "tran": "usb", "size": 33554432, "mountpoint": None}
stick = {"name": "stick", "fstype": "vfat", "tran": "usb", "size": 64 * 10**9, "mountpoint": None}
inhalt = {}


def fake_kn(cmd, timeout=20.0, sudo=False):
    kn.append(cmd)
    if cmd[0] == "lsblk":
        return 0, h._json.dumps({"blockdevices": [stick, platte]})
    if cmd[0] == "mount":
        (Path(cmd[-1]) / "INFO_UF2.TXT").write_text("UF2")
    if cmd[0] == "umount":
        d = Path(cmd[-1])
        if (d / "firmware.uf2").is_file():
            inhalt["fw"] = (d / "firmware.uf2").read_bytes()
        for x in d.iterdir():
            x.unlink()
    return 0, ""
if os.name != "nt":
    h._kn_run, h._esp_uf2_drive, h._shutil.which = fake_kn, lambda: None, lambda n: "/bin/" + n
    r = h._esp_usb_flash({"port": "G1", "datei": str(uf2), "modell": "gat", "chip_id": ID, "name": "GAT"})
    check(inhalt.get("fw") == uf2.read_bytes() and "neu gestartet" in r["meldung"], f"GAT am Pi: kopiert und ausgehängt ({r})")
    check(not any(c[0] == "mount" and "/dev/stick" in c for c in kn), "großer USB-Stick bleibt unberührt")
    h._esp_uf2_einhaengen = lambda: (None, "")
    h._tk_cmd = lambda a: {"geraet": {"hw": "PRIVATE_HW", "chip_id": AND}}
    try:
        h._esp_usb_flash({"port": "G1", "datei": str(uf2), "modell": "gat", "chip_id": ID, "name": "GAT"})
        check(False, "fremdes GAT muss abgelehnt werden")
    except RuntimeError as exc:
        check("anderes Gerät" in str(exc), "fremdes GAT: abgelehnt")

# ---- Status: Chip-Nummer merken, anderes Gerät am Anschluss melden ----
h._esp_store([])
x = h.esp_upsert({"modell": "m5", "name": "Kira M5", "port": "COM5", "verbindung": "usb"})
da = {"id": ID}


async def fake_pc(dev, action, args, timeout=30.0):
    return {"antworten": ["i|0.9.14"], "geraet": {"name": "Wer", "hw": "107", "chip_id": da["id"]}}


async def fake_latest(x):
    return {}
h._esp_pc, h.esp_latest = fake_pc, fake_latest
asyncio.run(h.esp_status("d", x))
check(h._esp_list()[0].get("chip_id") == ID, "Chip-Nummer gemerkt")
da["id"] = AND
st = asyncio.run(h.esp_status("d", h._esp_list()[0]))
check(not st["online"] and "anderes Gerät" in st.get("fehler", "") and h._esp_list()[0]["chip_id"] == ID, f"umgesteckt: gemeldet, nicht übernommen ({st})")

# ---- Wetter mit Ortsname ----
from fastapi.testclient import TestClient  # noqa: E402
gefragt = []


class FakeClient:
    def __init__(self, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, params=None, headers=None):
        gefragt.append(params)
        return h.httpx.Response(404 if params.get("ort") == "Nirgends" else 200, text="W1|ok")
echt = h.httpx.AsyncClient
with TestClient(h.app) as cl:
    h.httpx.AsyncClient = FakeClient
    wet = lambda **k: cl.post("/j/tk/gat/fw?weather=1", json={"server": "https://w.example", "token": "abcdefgh1", **k})  # noqa: E731
    r = wet(ort="Potsdam")
    check(r.text == "W1|ok" and gefragt[-1] == {"format": "kira", "ort": "Potsdam"}, "Wetter mit Ortsname")
    check(wet(ort="Nirgends").text == "Ort nicht gefunden", "unbekannter Ort: klare Meldung")
    check(wet(lat=52.4, lon=13.1).status_code == 200 and "lat" in gefragt[-1], "Wetter mit Position wie bisher")
    check(wet().status_code == 400, "ohne Ort und Position: Fehler")
    h.httpx.AsyncClient = echt

print("\nALLES OK" if not fehler else f"\n{len(fehler)} FEHLER")
sys.stdout.flush()
os._exit(1 if fehler else 0)
