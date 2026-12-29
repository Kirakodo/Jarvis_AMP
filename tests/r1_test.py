"""Rabbit R1 zum Jarvis-Gerät machen: kompletter Ablauf am PC/Knoten mit nachgebautem R1, Server-Steuerung, Anmeldung.

1. Am Gerät (r1_flash): Werkzeuge, Basis-Image laden + Prüfsumme + entpacken, komplette Sicherung (mtkclient-Skript),
   Entsperren, Fastboot, vbmeta/system flashen, erster Start, Jarvis-Schicht per adb (App, Startbildschirm, Assistent,
   WLAN, Server-Adresse, Einmal-Anmeldung). adb, fastboot und mtkclient sind kleine Nachbauten mit Zustandsdatei.
2. Sicherheit: unvollständige Sicherung -> Abbruch VOR dem Entsperren; Abbrechen während der Sicherung geht,
   während des Schreibens nicht; falsche Prüfsumme des Basis-Images -> Abbruch.
3. Wiederherstellen: prüft Prüfsummen, schreibt Startkette + super zurück, seccfg (wieder sperren) zuletzt.
4. Server: Ziel-Wahl (R1 steckt am Knoten -> Knoten), ARM-Windows wird abgelehnt, Werkzeuge kritisch mit Warnung,
   Einmal-Anmeldung /login?einmal=… gilt genau einmal.
Kein Netz, kein R1 nötig. Aufruf: python tests/r1_test.py
"""
import asyncio
import hashlib
import json
import lzma
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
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


tmp = Path(tempfile.mkdtemp(prefix="r1-test-"))
fake = tmp / "fake"
(fake / "bin").mkdir(parents=True)
(fake / "py" / "mtkclient").mkdir(parents=True)
(fake / "py" / "serial" / "tools").mkdir(parents=True)
(fake / "py" / "usb").mkdir(parents=True)
STATE = tmp / "r1-state.json"
LOG = tmp / "r1-log.txt"


def state(**kw):
    s = json.loads(STATE.read_text()) if STATE.exists() else {}
    if kw:
        s.update(kw)
        STATE.write_text(json.dumps(s))
    return s


# --- nachgebauter R1: adb, fastboot, mtkclient (teilen sich eine Zustandsdatei) ---
COMMON = f"""import json, sys, time
from pathlib import Path
ST = Path({str(STATE)!r}); LOG = Path({str(LOG)!r})
def st():
    return json.loads(ST.read_text()) if ST.exists() else {{}}
def put(**kw):
    s = st(); s.update(kw); ST.write_text(json.dumps(s))
def log(x):
    with open(LOG, "a", encoding="utf-8") as f: f.write(x + "\\n")
"""
(fake / "bin" / "adb").write_text("#!" + sys.executable + "\n" + COMMON + """
a = sys.argv[1:]
serie = a[1] if a[:1] == ["-s"] else ""
if serie: a = a[2:]
log("adb " + " ".join(a))
with open(ST.with_name("ziele.txt"), "a", encoding="utf-8") as f: f.write("adb|" + serie + "|" + " ".join(a) + "\\n")
if serie == "192.168.1.50:41234": print("Samsung"); sys.exit(0)
s = st()
if a[:1] == ["devices"]:
    print("List of devices attached")
    print("192.168.1.50:41234\\tdevice")  # Svens Handy: WLAN-Debugging bleibt an und darf nie einen Befehl bekommen
    if s.get("mode") == "adb":
        print("R1TEST\\t" + ("unauthorized" if s.get("unauth") else "device"))
    sys.exit(0)
if s.get("mode") != "adb":
    print("error: no devices/emulators found"); sys.exit(1)
if a[:1] == ["root"]:
    put(root=True); print("restarting adbd as root"); sys.exit(0)
if a[:1] == ["install"]:
    print("Performing Streamed Install\\nSuccess"); sys.exit(0)
if a[:2] == ["reboot", "-p"]:
    put(mode="aus"); sys.exit(0)
if a[:2] == ["reboot", "bootloader"]:
    put(mode="fastboot"); sys.exit(0)
if a[:1] == ["shell"]:
    c = a[1]
    if c.strip() == "getprop":
        print("[ro.product.model]: [gsi_r1]\\n[ro.product.vendor.device]: [r1]\\n[ro.product.vendor.brand]: [rabbit]\\n[ro.build.fingerprint]: [rabbit/gsi_r1/r1:13/TQ3A/1:user/test-keys]")
    elif "sys.boot_completed" in c: print("1")
    elif c.strip() == "id -u": print("0" if s.get("root") else "2000")
    elif c.startswith("stat -c %u"): print("10123")
    elif "shared_prefs" in c: print("OK")
    elif "ro.product.device" in c: print("gsi_r1\\nrabbit/gsi_r1/r1:13")
    sys.exit(0)
""", encoding="utf-8")
(fake / "bin" / "fastboot").write_text("#!" + sys.executable + "\n" + COMMON + """
a = sys.argv[1:]
serie = a[1] if a[:1] == ["-s"] else ""
if serie: a = a[2:]
log("fastboot " + " ".join(a))
with open(ST.with_name("ziele.txt"), "a", encoding="utf-8") as f: f.write("fastboot|" + serie + "|" + " ".join(a) + "\\n")
if serie == "192.168.1.50:41234": print("Samsung"); sys.exit(0)
s = st()
fb = s.get("mode") in ("fastboot", "fastbootd")
if a[:1] == ["devices"]:
    if fb: print("R1TEST\\tfastboot")
    sys.exit(0)
if not fb:
    print("< waiting for any device >"); sys.exit(1)
if a[:2] == ["getvar", "product"]:
    print("product: " + s.get("produkt", "k65v1_64_bsp"), file=sys.stderr); sys.exit(0)
if a[:2] == ["getvar", "is-userspace"]:
    print("is-userspace: " + ("yes" if s["mode"] == "fastbootd" else "no"), file=sys.stderr); sys.exit(0)
if a[:2] == ["getvar", "unlocked"]:
    print("unlocked: " + ("yes" if s.get("unlocked") else "no"), file=sys.stderr); sys.exit(0)
if a[:2] == ["flashing", "unlock"] and not s.get("unlocked") and not s.get("nounlock"):
    put(unlocked=True); print("OKAY", file=sys.stderr); sys.exit(0)
if a[:1] == ["reboot-bootloader"]:
    put(mode="fastboot"); print("OKAY"); sys.exit(0)
if a[:2] == ["flashing", "unlock"]:
    print("FAILED (remote: 'not allowed')" if s.get("unlocked") else "OKAY", file=sys.stderr); sys.exit(1 if s.get("unlocked") else 0)
if a[:1] == ["reboot-fastboot"]:
    put(mode="fastbootd"); print("Rebooting into fastboot OKAY"); sys.exit(0)
if a[:1] == ["reboot"]:
    put(mode="adb", root=False); print("Rebooting OKAY"); sys.exit(0)
if "flash" in a:
    i = a.index("flash"); part = a[i + 1]
    if part == "system" and s["mode"] != "fastbootd":
        print("FAILED (remote: 'partition not found')", file=sys.stderr); sys.exit(1)
    if part == "vbmeta" and s["mode"] != "fastboot":
        print("FAILED (remote: 'not allowed in fastbootd')", file=sys.stderr); sys.exit(1)
    for n in range(1, 4):
        print(f"Sending sparse '{part}_a' {n}/3 (1000 KB) OKAY", file=sys.stderr); sys.stderr.flush()
    put(**{"flashed_" + part: True}); sys.exit(0)
print("OKAY", file=sys.stderr); sys.exit(0)
""", encoding="utf-8")
for f in ("adb", "fastboot"):
    (fake / "bin" / f).chmod(0o755)
(fake / "py" / "mtkclient" / "__init__.py").write_text("", encoding="utf-8")
# wie mtkclient f591dcf: die zwei Stellen, an denen der Geräteschutz der Start-Hülle hängt
for d in ("config", "Library/DA"):
    (fake / "py" / "mtkclient" / d).mkdir(parents=True)
(fake / "py" / "mtkclient" / "config" / "mtk_config.py").write_text("""class MtkConfig:
    meid = bytes(range(16))
    def init_hwcode(self, hwcode): self.hwcode = hwcode
""", encoding="utf-8")
(fake / "py" / "mtkclient" / "Library" / "DA" / "mtk_da_handler.py").write_text("""class DaHandler:
    teile = {}
    def da_read_partition(self, name, parttype="user", display=True): return self.teile.get(name, b"")
    def handle_da_cmds(self, mtk, cmd, args): return args()
""", encoding="utf-8")
(fake / "py" / "mtkclient" / "mtk.py").write_text(COMMON + """
import os
from types import SimpleNamespace as NS
from mtkclient.config.mtk_config import MtkConfig
from mtkclient.Library.DA.mtk_da_handler import DaHandler
a = sys.argv[1:]
assert a[0] == "script", a
lines = Path(a[1]).read_text(encoding="utf-8").splitlines()
log("mtk " + " | ".join(lines))
print("Preloader - Status: Waiting for PreLoader VCOM, please connect mobile")
if os.environ.get("FAKE_MTK_COM"):
    for _ in range(20):
        print("DeviceClass - Detected 0xe8d:0x2000 device at: COM17")
        print("Port - [LIB]: USB enumeration error: could not open port 'COM17': FileNotFoundError(2, 'nicht gefunden', None, 2) - retrying..."); sys.stdout.flush()
        time.sleep(0.02)
    time.sleep(30)
if os.environ.get("FAKE_MTK_CFG"):
    for _ in range(20):
        print("Port - [LIB]: USB enumeration error: Operation not supported or unimplemented on this platform - retrying...")
        print("DeviceClass - Trying fallback backend")
        print("DeviceClass - [LIB]: Couldn't get device configuration."); sys.stdout.flush()
        time.sleep(0.02)
    time.sleep(30)
if os.environ.get("FAKE_MTK_HS"):
    print("[Jarvis] Start-Hülle aktiv: schnelle Suche + Handshake-Diagnose")
    for _ in range(int(os.environ.get("FAKE_MTK_HS_N") or 8)):
        print("[Jarvis] Handshake ohne Antwort nach 1 ms (PID 20ff, Schnittstelle 0): NotImplementedError: Operation not supported or unimplemented on this platform")
        print("Preloader - [LIB]: Status: Handshake failed, retrying..."); sys.stdout.flush()
        time.sleep(0.02)
    time.sleep(30)
if os.environ.get("FAKE_MTK_ENUM"):
    for _ in range(40):
        print("Port - [LIB]: \x1b[33mUSB enumeration error: [Errno None] Other error - retrying...\x1b[0m"); sys.stdout.flush()
        time.sleep(0.02)
    time.sleep(30)
time.sleep(0.6)
while st().get("mode") not in ("aus", "preloader"):
    time.sleep(0.1)
slow = float(os.environ.get("FAKE_MTK_SLOW") or 0)
konf = MtkConfig(); konf.init_hwcode(int(os.environ.get("FAKE_MTK_CHIP") or "0x766", 16))
da = DaHandler()
marke = os.environ.get("FAKE_MTK_MARKE", "rabbit/r1/r1:13/TP1A/7:user/release-keys").encode()
da.teile = {t: b"AVB0..fingerprint" + bytes(1) + marke + bytes(9) for t in os.environ.get("FAKE_MTK_TEILE", "boot_a init_boot_a vendor_boot_a vbmeta_a seccfg super").split()}
gt = NS(config=konf, daloader=NS(get_partition_data=lambda parttype=None: [NS(name=t) for t in da.teile], shutdown=lambda bootmode=0: log("mtk-neustart")))
def befehl(ln):
    p = ln.split(" ")
    if p[0] == "r":
        parts, files = p[1].split(","), p[2].split(",")
        skip = os.environ.get("FAKE_MTK_SKIP", "")
        for i, (pa, fi) in enumerate(zip(parts, files)):
            if pa == skip:
                continue
            Path(fi).write_bytes((pa + "-original").encode() * 4)
            print(f"Progress: |#####| {100 * (i + 1) / len(parts):.1f}% Read")
            sys.stdout.flush()
            time.sleep(slow)
    elif p[0] == "w":
        for pa, fi in zip(p[1].split(","), p[2].split(",")):
            assert Path(fi).read_bytes().startswith(pa.encode()), (pa, fi)
        put(written=st().get("written", []) + p[1].split(","))
        print("Wrote " + p[1])
    elif ln == "da seccfg unlock":
        put(unlocked=True); print("Successfully wrote seccfg.")
    elif p[0] == "w" or p[0] in ("e", "es"):
        put(erased=st().get("erased", []) + [p[1]])
    elif ln == "reset":
        put(mode="fastboot" if st().get("unlocked") and not st().get("written") else "aus")
        print("Reset command was sent. Disconnect usb cable to power off.")
for ln in lines:
    da.handle_da_cmds(gt, ln.split(" ")[0], lambda: befehl(ln))
""", encoding="utf-8")
(fake / "py" / "serial" / "__init__.py").write_text("class Serial:\n    def __init__(self, *a, **k): raise OSError('kein Gerät')\n", encoding="utf-8")
(fake / "py" / "serial" / "tools" / "__init__.py").write_text("", encoding="utf-8")
(fake / "py" / "serial" / "tools" / "list_ports.py").write_text("def comports():\n    return []\n", encoding="utf-8")
(fake / "py" / "usb" / "__init__.py").write_text("", encoding="utf-8")
os.environ["PATH"] = str(fake / "bin") + os.pathsep + os.environ.get("PATH", "")
os.environ["PYTHONPATH"] = str(fake / "py")
sys.path.insert(0, str(fake / "py"))

# --- Basis-Image, vbmeta und App über einen kleinen Webserver ---
web = tmp / "web"
web.mkdir()
raw = b"\0" * 1024 + b"EXT4-TEST" * 200000
(web / "system.img.xz").write_bytes(lzma.compress(raw, format=lzma.FORMAT_XZ))
(web / "vbmeta.img").write_bytes(b"AVB0" + b"\0" * 4092)
(web / "jarvis_r1.apk").write_bytes(b"PK-apk")


class Q(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(web), **k)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Q)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"

# --- HUD-Dienst laden ---
hud = tmp / "hud"
hud.mkdir()
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", hud / "hud_server.py")
(hud / "assets").mkdir()
shutil.copy2(ROOT / "server" / "hud" / "assets" / "jarvis_geraeteschutz.py", hud / "assets")
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_R1_DIR"] = str(tmp / "r1dir")
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402
h._geraeteschutz().usb = lambda: {} if state().get("mode") in (None, "aus") else {"R1TEST": ("2B23", "CAFE")}
sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
h.R1_BASE = {"system": {"url": BASE + "/system.img.xz", "sha256": sha((web / "system.img.xz").read_bytes()),
                        "groesse": (web / "system.img.xz").stat().st_size, "entpackt": len(raw)},
             "vbmeta": {"url": BASE + "/vbmeta.img", "sha256": sha((web / "vbmeta.img").read_bytes()), "groesse": 4096}}
h.R1_APK = BASE + "/jarvis_r1.apk"
h._rv_wlan_pc = lambda: {"ssid": "Heimnetz", "passwort": "geheim123", "kanal": 6}
h._r1_free_gb = lambda p: 50.0


def wait_job(timeout=60, on_step=None):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = h._pc_do("r1_job", {})
        if on_step:
            on_step(j)
        if j.get("fertig"):
            return j
        time.sleep(0.1)
    return h._pc_do("r1_job", {})


def flog():
    return LOG.read_text(encoding="utf-8") if LOG.exists() else ""


# ------------------------------------------------------------------ 1) kompletter Ablauf mit Sicherung
c = h._pc_do("r1_check", {})
check(c.get("mtk") and c.get("adb") and c.get("fastboot") and not c.get("hinderung"), f"r1_check: Werkzeuge da, nichts hindert: {c}")
check(c.get("zustand") == "keins", f"ohne R1: zustand keins ({c.get('zustand')})")
state(mode="aus")
seen_hints = set()
r = h._pc_do("r1_flash", {"sicherung": True, "url": "https://jarvis.example:8765", "fp": "ab" * 32, "einmal": "TOKEN123"})
check(bool(r.get("job")), f"Auftrag gestartet: {r}")
j = wait_job(90, lambda x: x.get("hinweis") and seen_hints.add(x["hinweis"]))
check(j.get("ok") is True, f"Umflashen fertig: {j.get('meldung')}\n{j.get('log', '')[-1500:] if not j.get('ok') else ''}")
check(any("ausschalten" in x for x in seen_hints), f"Hinweis zum Ausschalten/Anstecken kam: {seen_hints}")
L = flog()
bd = sorted((tmp / "r1dir" / "sicherung").glob("*"))
check(len(bd) == 1 and (bd[0] / "super.img").is_file() and (bd[0] / "seccfg.img").is_file(), "Sicherung mit super + seccfg liegt da")
info = json.loads((bd[0] / "info.json").read_text()) if bd else {}
sums = (bd[0] / "SHA256SUMS.txt").read_text() if bd else ""
check(info.get("ok") and info.get("teile") == len(h.R1_PARTS) and "super.img" in sums, f"info.json + Prüfsummen: {info}")
i_backup, i_unlock = L.find("mtk r boot_para"), L.find("da seccfg unlock")
check(0 <= i_backup < i_unlock, "erst sichern, dann entsperren (getrennte Sitzungen)")
i_vb, i_rf, i_sys = L.find("flash vbmeta"), L.find("fastboot reboot-fastboot"), L.find("flash system")
check(0 <= i_vb < i_rf < i_sys, "vbmeta im Bootloader, dann fastbootd, dann system")
check("--disable-verity --disable-verification flash vbmeta" in L, "vbmeta ohne Prüfung")
check("format:ext4 userdata" in L and "format:ext4 metadata" in L, "userdata + metadata neu angelegt")
check((tmp / "r1dir" / "base" / "system.img").read_bytes() == raw, "Basis-Image geprüft und richtig entpackt")
check("adb install -r -g" in L and "jarvis_r1.apk" in L, "R1-App (jarvis_r1.apk, nicht die vom Handy) installiert (mit Rechten)")
check("pm enable de.devsven.jarvis/.R1Home" in L and "set-home-activity de.devsven.jarvis/.R1Home" in L, "Jarvis ist Startbildschirm")
check("android.app.role.ASSISTANT de.devsven.jarvis" in L and "power_button_long_press 5" in L, "Seitentaste lang = Jarvis (Assistent)")
check("cmd wifi connect-network 'Heimnetz' wpa2 'geheim123'" in L, "WLAN vom PC eingetragen")
check("device_provisioned 1" in L and "system_locales de-DE" in L, "Einrichtungs-Assistent übersprungen, Deutsch")
check("shared_prefs/jarvis.xml" in L and "chown -R 10123:10123" in L, "Server-Adresse in die App geschrieben (richtiger Besitzer)")
check("--es path '/login?einmal=TOKEN123'" in L, "App startet mit Einmal-Anmeldung")
xml = h._r1_prefs_xml("https://jarvis.example:8765", "ab" * 32)
check('<string name="url">https://jarvis.example:8765</string>' in xml and '<string name="pin">' + "ab" * 32 in xml, "Prefs-XML wie Pin.java")
check("Sicherung liegt" in (j.get("meldung") or ""), f"Meldung nennt den Ort der Sicherung: {j.get('meldung')}")
check(state().get("unlocked") and state().get("flashed_system"), "R1 entsperrt und system geschrieben")

# ------------------------------------------------------------------ 1b) Entwicklermodus-Weg (rabbitOS mit adb, kein Start-Modus)
LOG.unlink()
STATE.unlink()
state(mode="adb")
r = h._pc_do("r1_flash", {"sicherung": True, "url": "https://jarvis.example:8765", "fp": "ab" * 32, "einmal": "T2"})
j = wait_job(90)
L = flog()
check(j.get("ok") is True, f"Entwicklermodus-Weg fertig: {j.get('meldung')}\n{j.get('log', '')[-1200:] if not j.get('ok') else ''}")
check("mtk " not in L and "adb reboot bootloader" in L, "kein mtkclient, R1 per adb in den Bootloader")
check(L.find("fastboot flashing unlock") < L.find("fastboot -w") and state().get("flashed_system"), "erst entsperren, dann löschen + system")
check("keine Komplett-Sicherung" in (j.get("log") or ""), "Protokoll sagt: keine Sicherung auf diesem Weg")

LOG.unlink()
STATE.unlink()
state(mode="fastboot", nounlock=True)
h._pc_do("r1_flash", {"sicherung": False, "weg": "entwickler", "url": "https://x"})
j = wait_job(90)
check(j.get("ok") is False and "Device modification" in (j.get("meldung") or "") and "fastboot -w" not in flog(),
      f"nicht entsperrbar -> klare Meldung, nichts gelöscht: {j.get('meldung')}")

# ------------------------------------------------------------------ 1c) Entwicklermodus: Jarvis fängt den R1 im Start-Modus ab (ohne Flash Tool)
class _PLDev:
    def __init__(self, pid):
        self.idProduct = pid


ECHO_USB = "USB\\VID_0BB4&PID_0C01\\G0K0ECHO"
PL2000, PL20FF = "USB\\VID_0E8D&PID_2000\\5&2536F4B5&0&1", "USB\\VID_0E8D&PID_20FF\\919129A67160012003D7"
_usb = {"seq": [], "jetzt": set()}


def _fake_inst():
    if len(_usb["seq"]) > 1:
        _usb["jetzt"] = _usb["seq"].pop(0)
    elif _usb["seq"]:
        _usb["jetzt"] = _usb["seq"][0]
    return set(_usb["jetzt"])


def _fake_pl_usb():
    for i in _usb["jetzt"]:
        if i.startswith("USB\\VID_0E8D&PID_"):
            return _PLDev(int(i[17:21], 16))
    return None


_gesendet, _com = [], []


def _fake_fb(dev, senden_ohne_ready=False):
    _gesendet.append(dev.idProduct)
    _usb["jetzt"] = {i for i in _usb["jetzt"] if "VID_0E8D" not in i}  # R1 verlässt den Start-Modus
    _usb["seq"] = [set(_usb["jetzt"])]
    state(mode="fastboot")
    return True


def _fake_com(port):
    _com.append(port)
    _usb["jetzt"] = {i for i in _usb["jetzt"] if "VID_0E8D" not in i}  # R1 verlässt den Start-Modus
    _usb["seq"] = [set(_usb["jetzt"])]
    state(mode="fastboot")
    return "READY"


_orig = {k: getattr(h, k) for k in ("_r1_usb_instanzen", "_r1_preloader_usb", "_r1_usb_fastboot", "_r1_echos", "_r1_preloader_coms", "_r1_com_fastboot")}


def dev_lauf(fang, seq, echos=(), coms=None, ok=True, bekannt=False):
    LOG.unlink(missing_ok=True)
    (tmp / "r1dir" / "echos.json").unlink(missing_ok=True)
    if bekannt:
        (tmp / "r1dir" / "echos.json").write_text('["G0K0ECHO"]')
    STATE.unlink(missing_ok=True)
    state(mode="aus")
    _gesendet.clear()
    _com.clear()
    _usb["seq"], _usb["jetzt"] = [set(x) for x in seq], set()
    h._r1_usb_instanzen, h._r1_preloader_usb, h._r1_usb_fastboot, h._r1_com_fastboot = _fake_inst, _fake_pl_usb, _fake_fb, _fake_com
    h._r1_echos = lambda: [{"modell": "rook", "serie": "G0K0ECHO", "name": "Echo Spot (1. Gen., 2017)"}] if echos else []
    h._r1_preloader_coms = (lambda: [(p, pid) for p, pid in coms if f"PID_{pid}" in " ".join(_usb["jetzt"])]) if coms else (lambda: [])
    try:
        h._pc_do("r1_flash", {"sicherung": False, "weg": "entwickler", "fang": fang, "url": "https://x"})
        return wait_job(90)
    finally:
        for k, v in _orig.items():
            setattr(h, k, v)


j = dev_lauf("usb", [[], [], [PL20FF]])
check(j.get("ok") is True and _gesendet == [0x20FF], f"USB direkt: FASTBOOT an den R1-Start-Modus (20FF): {_gesendet} {j.get('meldung')}")
check("FASTBOOT gesendet" in (j.get("log") or "") and "USB neu: 0E8D:20FF" in (j.get("log") or ""), "Jarvis schaltet selbst, Protokoll nennt das neue USB-Gerät")

# ------------------------------------------------------------------ 1d) Echo an der Dockingstation: kein Abbruch, er bleibt unberührt
# Echo verschwindet und eine 2000 taucht auf = könnte der Echo im Start-Modus sein -> nicht anfassen; erst der R1 (20FF) bekommt FASTBOOT
j = dev_lauf("auto", [[ECHO_USB], [ECHO_USB], [PL2000], [PL2000], [PL2000], [ECHO_USB], [ECHO_USB, PL20FF]], echos=True)
L = j.get("log") or ""
check(j.get("ok") is True and _gesendet == [0x20FF], f"Echo weg + 2000 neu: 2000 bleibt unberührt, nur der R1 (20FF): {_gesendet} {j.get('meldung')}")
check("0E8D:2000 nicht angefasst: Echo nicht normal laufend am USB (G0K0ECHO)" in L and "Am USB hängt auch: Echo Spot" in L and "G0K0ECHO" not in flog(),
      "Protokoll nennt den Grund, der Echo bekommt keinen Befehl")
check(json.loads((tmp / "r1dir" / "echos.json").read_text()) == ["G0K0ECHO"], "Jarvis merkt sich den Echo an diesem Computer (echos.json)")
# Echo war früher schon mal da, hängt beim Start nicht am PC und wird während des Wartens im Start-Modus angesteckt -> 2000 unberührt
j = dev_lauf("auto", [[], [], [PL2000], [PL2000], [PL2000], [], [PL20FF]], bekannt=True)
check(j.get("ok") is True and _gesendet == [0x20FF] and "0E8D:2000 nicht angefasst: Echo nicht normal laufend am USB (G0K0ECHO)" in (j.get("log") or ""),
      f"bekannter Echo fehlt beim Start + 2000 taucht auf: nicht angefasst, nur der R1 (20FF): {_gesendet}")
# Echo bleibt normal am USB, der R1 meldet sich als 2000 -> das ist nicht der Echo -> FASTBOOT
j = dev_lauf("auto", [[ECHO_USB], [ECHO_USB], [ECHO_USB, PL2000]], echos=True)
check(j.get("ok") is True and _gesendet == [0x2000], f"Echo bleibt am USB, R1 als 2000: FASTBOOT geht an die 2000: {_gesendet} {j.get('meldung')}")
# 2000 war schon vor dem Start da (unbekanntes Gerät) -> erst nach neuem Einstecken
j = dev_lauf("usb", [[PL2000], [PL2000], [PL2000], [], [PL2000]])
check(j.get("ok") is True and _gesendet == [0x2000] and "schon vor dem Start da" in (j.get("log") or ""),
      f"2000 schon vor dem Start da: erst nach neuem Einstecken: {_gesendet}")

# ------------------------------------------------------------------ 1e) Start-Modus als COM-Anschluss (usbser): READY -> FASTBOOT per COM
j = dev_lauf("com", [[], [], [PL2000]], coms=[("COM7", "2000")])
check(j.get("ok") is True and _com == ["COM7"] and not _gesendet, f"COM-Weg: FASTBOOT über COM7 (2000), kein USB direkt: {_com} {_gesendet} {j.get('meldung')}")
check("Start-Modus 0E8D:2000 an COM7: FASTBOOT gesendet" in (j.get("log") or ""), "Protokoll nennt den COM-Anschluss")
_w = h.R1_WIN_WINUSB
check("$art = '__ART__'" in _w and "notmatch 'USB_Install, USB\\\\VID_0E8D'" in _w and "0BB4" not in _w and "jarvis_r1_com.inf" in _w
      and "ServiceBinary  = %12%\\usbser.sys" in _w and "USB\\VID_0E8D&PID_2000" in _w.split("$com = @'")[1],
      "COM-Weg: WinUSB nur für Fastboot, Start-Modus mit Microsoft usbser, nie 0BB4:0C01 (traf den Echo)")

# ------------------------------------------------------------------ 1f) R1 schon im Fastboot / Rabbit Flash Tool im Browser
LOG.unlink(missing_ok=True)
STATE.unlink(missing_ok=True)
state(mode="fastboot")
h._pc_do("r1_flash", {"sicherung": False, "weg": "entwickler", "fang": "fastboot", "url": "https://x"})
j = wait_job(90)
check(j.get("ok") is True and "Weg in den Fastboot-Modus: R1 ist schon im Fastboot-Modus" in (j.get("log") or ""), f"Knopf „Schon im Fastboot“: {j.get('meldung')}")
import webbrowser as _wb  # noqa: E402

_wo, _offen = _wb.open, []
_wb.open = lambda u, *a, **k: (_offen.append(u), state(mode="fastboot"))[0] is None
LOG.unlink(missing_ok=True)
STATE.unlink(missing_ok=True)
state(mode="aus")
try:
    h._pc_do("r1_flash", {"sicherung": False, "weg": "entwickler", "fang": "browser", "url": "https://x"})
    j = wait_job(90)
finally:
    _wb.open = _wo
check(j.get("ok") is True and _offen == [h.R1_FLASH_TOOL_URL], f"Knopf „Rabbit Flash Tool“: Seite geöffnet, danach weiter: {_offen} {j.get('meldung')}")

LOG.unlink()
STATE.unlink()
state(mode="aus")
os.environ["FAKE_MTK_SKIP"] = "super"
x = h._pc_do("r1_flash", {"sicherung": True, "url": "https://x"})
check(bool(x.get("job")), f"zweiter Auftrag startet: {x}")
j = wait_job(60)
os.environ.pop("FAKE_MTK_SKIP")
check(j.get("ok") is False and "unvollständig" in j.get("meldung", "") and "NICHTS" in j.get("meldung", ""), f"unvollständige Sicherung: {j.get('meldung')}")
check("da seccfg unlock" not in flog() and not state().get("unlocked"), "nach kaputter Sicherung wird NICHT entsperrt")

LOG.unlink()
STATE.unlink()
state(mode="aus")
os.environ["FAKE_MTK_SLOW"] = "0.3"
h._pc_do("r1_flash", {"sicherung": True, "url": "https://x"})
t0 = time.time()
while "Sicherung" not in (h._pc_do("r1_job", {}).get("schritt") or "") and time.time() - t0 < 30:
    time.sleep(0.1)
time.sleep(0.5)
x = h._pc_do("r1_cancel", {})
j = wait_job(30)
os.environ.pop("FAKE_MTK_SLOW")
check("abgebrochen" in (x.get("meldung") or "").lower() or x.get("meldung") == "Wird abgebrochen …", f"Abbrechen angenommen: {x}")
check(j.get("ok") is False and "Abgebrochen" in j.get("meldung", "") and not state().get("unlocked"), f"Abbruch in der Sicherung: {j.get('meldung')}")
h._r1_pc["job"] = {"fertig": False, "abbrechbar": False, "titel": "x"}
check("nicht mehr abbrechen" in (h._pc_do("r1_cancel", {}).get("fehler") or ""), "während des Schreibens kein Abbrechen")
h._r1_pc["job"] = None

old = dict(h.R1_BASE["system"])
h.R1_BASE["system"]["sha256"] = "0" * 64
shutil.rmtree(tmp / "r1dir" / "base")
LOG.unlink(missing_ok=True)
h._pc_do("r1_flash", {"sicherung": False})
j = wait_job(30)
h.R1_BASE["system"] = old
check(j.get("ok") is False and "Prüfsumme" in j.get("meldung", "") and "mtk" not in flog(), f"falsches Basis-Image wird nicht benutzt: {j.get('meldung')}")

# ------------------------------------------------------------------ 2b) Geräteschutz im Start-Modus (den haben auch MediaTek-Handys)
def start_modus(antwort=None, **env):
    """Umflashen mit einem Gerät im Start-Modus. antwort: True/False auf die Nachfrage. Gibt (Auftrag, geschrieben?) zurück."""
    LOG.unlink(missing_ok=True)
    STATE.unlink(missing_ok=True)
    state(mode="aus")
    os.environ.update(env)
    h._pc_do("r1_flash", {"sicherung": False, "url": "https://x", "weg": "mtk"})

    def tipp(j):
        if j.get("frage") and antwort is not None:
            state(mode="aus")
            h._pc_do("r1_antwort", {"serie": j["frage"]["serie"], "ja": antwort})
    j = wait_job(60, tipp)
    for k in env:
        os.environ.pop(k)
    return j, bool(state().get("unlocked") or state().get("written") or state().get("erased") or "flash" in flog())


j, w = start_modus(FAKE_MTK_CHIP="0x717")
check(not j.get("ok") and not w and "Chip 0x717" in j.get("meldung", ""), f"anderer MediaTek-Chip: nichts geschrieben: {j.get('meldung')}")
j, w = start_modus(FAKE_MTK_TEILE="boot recovery system vendor userdata vbmeta seccfg")
check(not j.get("ok") and not w and "Aufteilung" in j.get("meldung", ""), f"andere Partitionen: nichts geschrieben: {j.get('meldung')}")
for marke in ("samsung/a12nsxx/a12:12/SP1A.210812.016/A125FXXU3CWA1:user/release-keys", "Redmi/dandelion/dandelion:11/RP1A.200720.011/V12.5:user/release-keys"):
    j, w = start_modus(FAKE_MTK_MARKE=marke)
    check(not j.get("ok") and not w and "ist ein Handy" in j.get("meldung", "") and "mtk-neustart" in flog(),
          f"Handy mit demselben Chip wie der R1: nichts geschrieben, normal neu gestartet: {j.get('meldung')}")
_m = h._geraeteschutz()
_m.MERK.unlink(missing_ok=True)
j, w = start_modus(antwort=False, FAKE_MTK_MARKE="alps/k65/k65:13/TP1A/7:user/release-keys")
check(not j.get("ok") and not w and "anderes Gerät" in j.get("meldung", ""), f"nicht sicher erkannt + Nein: nichts geschrieben: {j.get('meldung')}")
j, w = start_modus(antwort=True, FAKE_MTK_MARKE="alps/k65/k65:13/TP1A/7:user/release-keys")
check(j.get("ok") is True and w, f"nicht sicher erkannt + Ja zu dieser Nummer: geht weiter: {j.get('meldung')}")
_m.MERK.unlink(missing_ok=True)
da = fake / "py" / "mtkclient" / "Library" / "DA" / "mtk_da_handler.py"
_alt = da.read_text(encoding="utf-8")
da.write_text(_alt.replace("handle_da_cmds", "anders"), encoding="utf-8")
j, w = start_modus()
da.write_text(_alt, encoding="utf-8")
check(not j.get("ok") and not w and "Schutz passt nicht" in j.get("meldung", ""), f"geänderte mtkclient-Version: gesperrt statt ungeschützt: {j.get('meldung')}")

# ------------------------------------------------------------------ 3) Wiederherstellen
LOG.unlink(missing_ok=True)
STATE.unlink()
state(mode="adb", unlocked=True)
name = bd[0].name
h._pc_do("r1_restore", {"sicherung": name})
j = wait_job(60)
L = flog()
check(j.get("ok") is True, f"Wiederherstellen fertig: {j.get('meldung')}")
check("adb reboot -p" in L, "R1 in Jarvis wird zum Wiederherstellen ausgeschaltet")
ml = [x for x in L.splitlines() if x.startswith("mtk ")]
cmds = ml[-1][4:].split(" | ") if ml else []
check(cmds and cmds[0].startswith("w boot_a,") and "super" in cmds[0] and cmds[-2] == "w seccfg seccfg.img" and cmds[-1] == "reset",
      f"Startkette + super zurück, seccfg zuletzt: {cmds}")
check("e metadata" in cmds and "es userdata 8192" in cmds, "Daten von Jarvis werden verworfen (frischer Start)")
check(set(state().get("written", [])) >= set(h.R1_RESTORE) | {"seccfg"}, "alle Teile geschrieben")
(bd[0] / "boot_a.img").write_bytes(b"kaputt")
LOG.unlink()
h._pc_do("r1_restore", {"sicherung": name})
j = wait_job(30)
check(j.get("ok") is False and "beschädigt" in j.get("meldung", "") and "mtk" not in flog(), f"kaputte Sicherung wird nicht geschrieben: {j.get('meldung')}")
check("Name fehlt" in (wait_job(5) and h._pc_do("r1_restore", {"sicherung": "../x"}) and wait_job(10).get("meldung", "")), "Pfad in Namen abgelehnt")


# ------------------------------------------------------------------ 4) Server
async def server():
    h._db_init()
    h._p3_init()
    now = time.time()
    h._devices.clear()
    h._devices.update({"pc-win": {"seen": now, "mode": "pc", "name": "Surface", "art": ""},
                       "knoten-a1b2c3d4e5f6": {"seen": now, "mode": "pc", "name": "Keller-Pi", "art": "knoten"},
                       "handy1": {"seen": now, "mode": "app", "name": "Handy"}})
    calls = []

    async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
        calls.append((target, action, dict(args)))
        if action == "r1_check":
            if target == "pc-win":
                return {"os": "windows", "arch": "arm64", "hinderung": "ARM-Prozessor", "zustand": "keins", "sicherungen": []}
            return {"os": "linux", "arch": "arm64", "knoten": True, "zustand": "preloader", "frei_gb": 20, "hinderung": "",
                    "sicherungen": [{"name": "2026-12-14_1100", "ok": True, "gb": 9.6}]}
        if action in ("r1_flash", "r1_restore", "r1_einrichten"):
            return {"job": "j1", "meldung": "läuft"}
        if action == "r1_job":
            return {"prozent": 100, "fertig": True, "ok": True, "meldung": "Fertig", "schritt": "Mit deinem Jarvis verbinden"}
        return {}
    h.pc_call = fake_pc_call
    z = await h.r1_suchen("handy1")
    check(len(z["ziele"]) == 2, f"PC und Knoten gefragt: {[x['name'] for x in z['ziele']]}")
    check(h._r1_pick(z["ziele"])["id"] == "knoten-a1b2c3d4e5f6", "R1 steckt am Knoten -> Knoten wird genommen")
    try:
        h._r1_pick([x for x in z["ziele"] if x["id"] == "pc-win"])
        check(False, "ARM-Windows abgelehnt")
    except RuntimeError as exc:
        check("ARM" in str(exc), f"ARM-Windows abgelehnt: {exc}")
    h.PREFS_UPSTREAM = ""
    h._kv_set("r1_url", "https://jarvis.example:8765")
    r = await h.TOOLS["r1_umflashen"]["fn"]({"sicherung": "ja"}, {"dev": "handy1"})
    fl = [c for c in calls if c[1] == "r1_flash"]
    check(fl and fl[0][0] == "knoten-a1b2c3d4e5f6" and fl[0][2]["sicherung"] is True and fl[0][2]["url"] == "https://jarvis.example:8765",
          f"Umflashen über den Knoten mit Sicherung: {fl}")
    check("Keller-Pi" in r.get("meldung", "") and r.get("_client", {}).get("r1"), f"Antwort + Fenster: {r.get('meldung')}")
    tok = fl[0][2]["einmal"]
    check(h.r1_once_use(tok) and not h.r1_once_use(tok), "Einmal-Anmeldung gilt genau einmal")
    check(not h.r1_once_use("falsch"), "falsches Einmal-Token gilt nicht")
    for _ in range(30):
        await asyncio.sleep(0.2)
        if (h._r1_srv.get("job") or {}).get("fertig"):
            break
    await asyncio.sleep(3.5)
    g = (h._kv_get("r1_geraete", {}) or {}).get("r1") or {}
    check(g.get("jarvis") is True and g.get("ueber") == "Keller-Pi", f"R1 als Jarvis-Gerät gemerkt: {g}")
    facts = h._q("SELECT text FROM facts WHERE ref='r1:zustand'")
    check(bool(facts) and "Jarvis" in str(facts[0]), f"steht im Gehirn: {facts[:1]}")
    check(h.TOOLS["r1_umflashen"]["risk"] == "kritisch" and "gelöscht" in h.TOOLS["r1_umflashen"]["ask"]({"sicherung": "nein"})
          and "OHNE Sicherung" in h.TOOLS["r1_umflashen"]["ask"]({"sicherung": "nein"}), "Umflashen fragt nach, mit Warnung")
    check(h.TOOLS["r1_wiederherstellen"]["risk"] == "kritisch", "Wiederherstellen fragt nach")
    calls.clear()
    h._r1_srv["job"]["fertig"] = True
    await h.TOOLS["r1_wiederherstellen"]["fn"]({}, {"dev": "handy1"})
    rs = [c for c in calls if c[1] == "r1_restore"]
    check(rs and rs[0][2]["sicherung"] == "2026-12-14_1100", f"Wiederherstellen nimmt die neueste Sicherung: {rs}")
    check("r1" in h._CLIENT_KEYS, "Fenster per Sprache öffnen (_client r1)")

    from fastapi.testclient import TestClient
    h.PASSWORD = "testpasswort-123"
    with TestClient(h.app) as cl:
        t = h.r1_once_new()
        x = cl.get(f"/login?einmal={t}", follow_redirects=False)
        check(x.status_code == 303 and "jarvis_session" in x.headers.get("set-cookie", ""), f"/login?einmal=… meldet an: {x.status_code}")
        cl.cookies.clear()
        x = cl.get(f"/login?einmal={t}", follow_redirects=False)
        check(x.status_code == 200 and "jarvis_session" not in x.headers.get("set-cookie", ""), "zweites Mal: nur Anmeldeseite")


# ------------------------------------------------------------------ Entpacken: falsche Größe / beschädigt / Platz voll
ux = tmp / "unxz"
ux.mkdir()
data = os.urandom(300_000)
(ux / "a.img.xz").write_bytes(lzma.compress(data))
ulog = []
lg = lambda m, p=None: ulog.append(m)  # noqa: E731
out = h._r1_unxz({}, lg, ux / "a.img.xz", ux / "a.img", len(data) - 4096, 0, 1)
check(out.read_bytes() == data, "Entpacken klappt auch, wenn die erwartete Größe nicht genau stimmt (xz-Prüfsummen gelten)")
check(h._r1_unxz({}, lg, ux / "a.img.xz", ux / "a.img", len(data) - 4096, 0, 1) == out and len([m for m in ulog if "Entpacke" in m]) == 1,
      "zweiter Lauf nimmt das schon entpackte Image (Merker .ok)")
bad = bytearray(lzma.compress(data))
bad[len(bad) // 2] ^= 0xFF
(ux / "b.img.xz").write_bytes(bytes(bad))
try:
    h._r1_unxz({}, lg, ux / "b.img.xz", ux / "b.img", len(data), 0, 1)
    m = ""
except RuntimeError as e:
    m = str(e)
check("beschädigt" in m and not (ux / "b.img.xz").exists() and not (ux / "b.teil").exists(),
      f"beschädigte xz: klare Meldung, Datei gelöscht -> wird neu geladen ({m})")
import builtins as _bi  # noqa: E402
import errno as _er  # noqa: E402
_open = _bi.open


class _Voll:
    def __init__(self, f):
        self.f = f

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.f.close()

    def write(self, b):
        raise OSError(_er.ENOSPC, "No space left on device")


_bi.open = lambda f, mode="r", *a, **k: _Voll(_open(f, mode, *a, **k)) if str(f).endswith("c.teil") else _open(f, mode, *a, **k)
try:
    h._r1_unxz({}, lg, ux / "a.img.xz", ux / "c.img", len(data), 0, 1)
    m = ""
except RuntimeError as e:
    m = str(e)
finally:
    _bi.open = _open
check("Kein Platz" in m and "GB frei" in m, f"Platte wirklich voll: Meldung nennt freien Platz ({m})")


# ------------------------------------------------------------------ Preloader ohne COM-Port (usb2ser.sys von Windows blockiert)
check(h._r1_usb_backend() is None and h._r1_preloader_usb() is None, "ohne pyusb-Backend: kein Absturz, kein Preloader")
_pu, _uf, _st0 = h._r1_preloader_usb, h._r1_usb_fastboot, h._r1_state
sent = []
h._r1_preloader_usb = lambda: object()
check(h._r1_state(quick=True)["zustand"] == "preloader", "Preloader wird auch ohne COM-Port erkannt (direkt per USB)")
h._r1_usb_fastboot = lambda d: sent.append(d) or True
h._r1_state = lambda quick=False: {"zustand": "fastboot" if sent else "preloader"}
blog = []
h._r1_boot_fastboot({}, lambda m, p=None: blog.append(m), wait=10)
check(len(sent) == 1 and any("per USB" in m for m in blog), f"FASTBOOT geht per USB, wenn kein COM-Port da ist: {blog}")
h._r1_preloader_usb, h._r1_usb_fastboot, h._r1_state = _pu, _uf, _st0


# ------------------------------------------------------------------ mtkclient findet keine USB-Geräte (UsbDk läuft nicht)
os.environ["FAKE_MTK_ENUM"] = "1"
_d = tmp / "enum"
_d.mkdir()
_jl = []
try:
    h._r1_mtk({}, lambda m, p=None: _jl.append(m), ["reset"], _d, 0, 1, timeout=60)
    m = ""
except RuntimeError as e:
    m = str(e)
os.environ.pop("FAKE_MTK_ENUM")
check("enumeration" in m.lower() or "UsbDk" in m, f"Dauerschleife „USB enumeration error“ bricht ab, klare Meldung ({m[:120]})")
check(sum("enumeration" in x for x in _jl) == 1 and not any("\x1b" in x for x in _jl), "Fehlerzeile nur einmal im Protokoll, ohne Farbcodes")


# ------------------------------------------------------------------ Preloader per USB da, aber WinUSB hängt nicht dran
os.environ["FAKE_MTK_CFG"] = "1"
_d = tmp / "cfg"
_d.mkdir()
_sv = h._r1_com_treiber
h._r1_com_treiber = lambda: [{"id": "USB\\VID_0E8D&PID_2000\\1", "dienst": "usbser", "inf": "usbser.inf", "problem": ""}]
_jl = []
try:
    h._r1_mtk({}, lambda m, p=None: _jl.append(str(m)), ["reset"], _d, 0, 1, timeout=60)
    m = ""
except RuntimeError as e:
    m = str(e)
h._r1_com_treiber = _sv
os.environ.pop("FAKE_MTK_CFG")
check("usbser" in m and "nicht für Jarvis frei" in m, f"„Couldn't get device configuration“ -> klare Meldung mit Treiber ({m[:140]})")
check(any("Preloader-Treiber: usbser" in x for x in _jl) and sum("device configuration" in x for x in _jl) == 1
      and not any("fallback" in x.lower() for x in _jl), "Protokoll zeigt den Treiber am Preloader, Fehlerzeile nur einmal")
check(not h._r1_ase_ok(), "AllSigningEqual-Prüfung ist unter Linux aus")

# ------------------------------------------------------------------ R1-Preloader 20FF: Handshake ohne WinUSB (NotImplementedError)
os.environ["FAKE_MTK_HS"] = "1"
_d = tmp / "hs20ff"
_d.mkdir()
_sv = h._r1_com_treiber
h._r1_com_treiber = lambda: [{"id": "USB\\VID_0E8D&PID_20FF\\5&1", "dienst": "usbccgp", "inf": "usb.inf", "problem": ""}]
_jl = []
try:
    h._r1_mtk({}, lambda m, p=None: _jl.append(str(m)), ["reset"], _d, 0, 1, timeout=60)
    m = ""
except RuntimeError as e:
    m = str(e)
h._r1_com_treiber = _sv
os.environ.pop("FAKE_MTK_HS")
check("nicht für Jarvis frei" in m and "usbccgp" in m, f"Handshake mit NotImplementedError -> Abbruch mit Treiber-Info statt Endlosschleife ({m[:140]})")
check(sum("Handshake ohne Antwort" in x for x in _jl) == 1 and any("Preloader-Treiber: usbccgp" in x for x in _jl),
      "Protokoll: Handshake-Grund einmal + Treiber am Preloader")
_w = h.R1_WIN_WINUSB
check(all(f"USB\\VID_0E8D&PID_{x}" in _w for x in ("2000", "20FF", "2001", "0003")) and "PID_(0003|2000|2001|201D|20FF|3000)" in _w,
      "WinUSB-INF + Aufräumen kennen auch 20FF (R1-Preloader) und 2001 (DA)")
check(0x20FF in h.R1_MTK_PIDS, "USB-Suche kennt 20FF")

# ------------------------------------------------------------------ WinUSB hängt dran, startet aber nicht (erstes Einstecken)
os.environ["FAKE_MTK_HS"] = "1"; os.environ["FAKE_MTK_HS_N"] = "45"
_d = tmp / "hsfail"
_d.mkdir()
_sv = h._r1_com_treiber
h._r1_com_treiber = lambda: [{"id": "USB\\VID_0E8D&PID_20FF\\919129A67160012003D7", "dienst": "WINUSB", "inf": "oem141.inf", "problem": "CM_PROB_FAILED_START"}]
_jl, _job = [], {}
try:
    h._r1_mtk(_job, lambda m, p=None: _jl.append(str(m)), ["reset"], _d, 0, 1, timeout=60)
    m = ""
except RuntimeError as e:
    m = str(e)
h._r1_com_treiber = _sv
os.environ.pop("FAKE_MTK_HS"); os.environ.pop("FAKE_MTK_HS_N")
check("startet den WinUSB-Treiber am R1 nicht" in m, f"WinUSB dran, Start fehlgeschlagen -> erst nach vielen Versuchen klare Meldung ({m[:120]})")
check(any("im selben Anschluss wieder einstecken" in x for x in _jl) and "einstecken" in (_job.get("hinweis") or "")
      and not any("richtet den Treiber neu ein" in x for x in _jl), "Hinweis neu einstecken, kein Treiber-Neubau")


# ------------------------------------------------------------------ Start-Hülle: Konfiguration aus dem Deskriptor (Windows + WinUSB)
import types as _types
_fu = _types.ModuleType("usb"); _fc = _types.ModuleType("usb.core")


class _FUErr(Exception):
    pass


class _FDev:
    n = 0

    def get_active_configuration(self):
        _FDev.n += 1
        raise _FUErr("Configuration not set")

    def __getitem__(self, i):
        return "cfg%d" % i


_fc.USBError, _fc.Device = _FUErr, _FDev
_fu.core = _fc
_svm = {k: sys.modules.get(k) for k in ("usb", "usb.core")}
sys.modules["usb"], sys.modules["usb.core"] = _fu, _fc
_g = {}
exec(h._r1_mtk_start().replace("runpy.run_module(", "(lambda *a, **k: None)("), _g)
_r = _FDev().get_active_configuration()
for k, v in _svm.items():
    if v is None:
        sys.modules.pop(k, None)
    else:
        sys.modules[k] = v
# Handshake-Diagnose in der Start-Hülle
_fm = _types.ModuleType("mtkclient"); _fl = _types.ModuleType("mtkclient.Library"); _fp = _types.ModuleType("mtkclient.Library.Port")


class _FPort:
    def __init__(self):
        self.debug = lambda m: None
        self.cdc = _types.SimpleNamespace(pid=0x2000, interface=1)

    def run_handshake(self):
        self.debug("Handshake attempt 1 failed: [Errno 10060] Operation timed out")
        return False


_fp.Port = _FPort
_fl.Port = _fp
_fm.__path__, _fl.__path__ = [str(fake / "py" / "mtkclient")], [str(fake / "py" / "mtkclient" / "Library")]  # Schutz braucht config + DA
_fm.Library = _fl
_svm2 = {k: sys.modules.get(k) for k in ("mtkclient", "mtkclient.Library", "mtkclient.Library.Port", "usb", "usb.core")}
sys.modules.update({"mtkclient": _fm, "mtkclient.Library": _fl, "mtkclient.Library.Port": _fp, "usb": _fu, "usb.core": _fc})
import io as _io, contextlib as _cl
_buf = _io.StringIO()
with _cl.redirect_stdout(_buf):
    exec(h._r1_mtk_start().replace("runpy.run_module(", "(lambda *a, **k: None)("), {})
    _hp = _FPort()
    _hok = _hp.run_handshake()
for k, v in _svm2.items():
    if v is None:
        sys.modules.pop(k, None)
    else:
        sys.modules[k] = v
check(_hok is False and "Handshake ohne Antwort" in _buf.getvalue() and "timed out" in _buf.getvalue() and "PID 2000" in _buf.getvalue(),
      f"Start-Hülle zeigt, warum der Handshake scheitert ({_buf.getvalue().strip()[:140]})")
check(_r == "cfg0" and _FDev.n >= 3, f"Start-Hülle: ohne aktive Konfiguration nimmt mtkclient Konfiguration 1 aus dem Deskriptor ({_r}, {_FDev.n} Versuche)")


# ------------------------------------------------------------------ COM-Anschluss da, aber nicht zu öffnen (alter Treiber usb2ser)
os.environ["FAKE_MTK_COM"] = "1"
_d = tmp / "com"
_d.mkdir()
(h._r1_dir() / "treiber-r1.ok").write_text("ok", encoding="utf-8")
_sv = h._r1_com_treiber
h._r1_com_treiber = lambda: [{"id": "USB\\VID_0E8D&PID_2000\\1", "dienst": "usb2ser", "inf": "oem12.inf", "problem": ""}]
try:
    h._r1_mtk({}, lambda m, p=None: None, ["reset"], _d, 0, 1, timeout=60)
    m = ""
except RuntimeError as e:
    m = str(e)
h._r1_com_treiber = _sv
os.environ.pop("FAKE_MTK_COM")
check("COM17" in m and "usb2ser" in m and "Umflashen" in m and "UsbDk läuft" not in m,
      f"COM-Anschluss nicht zu öffnen -> klare Ursache statt UsbDk-Meldung ({m[:140]})")
check(not (h._r1_dir() / "treiber-r1.ok").is_file(), "Treiber-Marke gelöscht, damit Jarvis den Treiber beim nächsten Start austauscht")
h._r1_com_treiber = lambda: [{"id": "x", "dienst": "wdm_usb", "inf": "oem141.inf", "problem": ""}]
m2 = h._r1_com_ursache("COM8", True)
h._r1_com_treiber = _sv
check("Zadig" in m2 and "0E8D" in m2 and "WinUSB" in m2, f"Blockierte MediaTek-Treiber -> Anleitung WinUSB per Zadig ({m2[:100]})")
check(h._r1_winusb_ok() is False, "WinUSB-Erkennung nur unter Windows")


# ------------------------------------------------------------------ UsbDk: nur mit Zustimmung, stört er USB-Geräte -> sofort wieder weg
vor = {"USB\\A": {"status": "OK", "name": "Tastatur"}, "USB\\B": {"status": "OK", "name": "ESP32"}, "USB\\C": {"status": "Error", "name": "alt"}}
check(h._r1_usb_gestoert(vor, {"USB\\A": {"status": "OK"}, "USB\\B": {"status": "OK"}}) == [], "keine Störung erkannt, wenn alles OK bleibt")
check(h._r1_usb_gestoert(vor, {"USB\\A": {"status": "OK"}, "USB\\B": {"status": "Error"}}) == ["ESP32"], "gestörtes Gerät wird erkannt")
_save = {k: getattr(h, k) for k in ("_r1_usb_stand", "_r1_run", "_r1_usbdk", "_r1_usbdk_entfernen", "_r1_usbdk_msi")}
_t_sleep = h.time.sleep
inst = {"da": False, "weg": 0}
stand = iter([vor] + [{"USB\\A": {"status": "OK"}, "USB\\B": {"status": "Error"}}] * 10)
h._r1_usb_stand = lambda: next(stand)
h._r1_run = lambda cmd, *a, **k: (inst.__setitem__("da", True), (0, ""))[1]
h._r1_usbdk = lambda: inst["da"]
h._r1_usbdk_entfernen = lambda job=None, log=None: (inst.__setitem__("weg", inst["weg"] + 1), inst.__setitem__("da", False), {})[2]
h._r1_usbdk_msi = lambda *a, **k: tmp / "x.msi"
h.time.sleep = lambda s: None
try:
    h._r1_usbdk_installieren({}, lambda m, p=None: None, 0, 1)
    m = ""
except RuntimeError as e:
    m = str(e)
h.time.sleep = _t_sleep
for k, v in _save.items():
    setattr(h, k, v)
check(inst["weg"] == 1 and not inst["da"] and "gestört" in m and "ESP32" in m, f"UsbDk stört -> sofort entfernt, klare Meldung ({m[:90]})")
check(h._pc_do("r1_usbdk_entfernen", {}).get("meldung"), "Entfernen-Aktion antwortet (hier: kein Windows)")


asyncio.run(server())
# ------------------------------------------------------------------ Geräteschutz: über den ganzen Lauf kein Befehl ohne festes Ziel
ziele = [z.split("|", 2) for z in (STATE.with_name("ziele.txt")).read_text(encoding="utf-8").splitlines()]
check(len(ziele) > 50 and not [z for z in ziele if z[1] == "192.168.1.50:41234"], "das Handy am selben PC (WLAN-Debugging) bekam keinen einzigen Befehl")
ohne = {z[2] for z in ziele if not z[1] and not z[2].startswith(("devices", "start-server"))}
check(not ohne, f"jeder adb- und fastboot-Befehl ging an eine feste Seriennummer: {sorted(ohne)[:5]}")
srv.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
