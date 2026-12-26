"""Echo Spot am Windows-PC: Werkzeuge und USB-Treiber wirklich einrichten (echtes Windows, echtes Internet).

Prüft genau den Schritt, den Jarvis am PC vor dem Umflashen macht (_spot_tools):
adb/fastboot von Google, USB-Treiber UsbDk, Fastboot- und MediaTek-Treiber (Administrator), libusb-1.0.dll und eine
eigene firebreak-Umgebung (Python 3.12 über uv). Danach: firebreak startet und findet libusb (pyusb-Backend).
Der Spot selbst wird nicht gebraucht. Läuft nur unter Windows x64 (GitHub-Runner sind Administrator).
Aufruf: python tests/spot_windows_test.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

if os.name != "nt":
    print("nur Windows")
    sys.exit(0)

ROOT = Path(__file__).resolve().parent.parent
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg, flush=True)
    if not ok:
        fehler.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="spot-win-"))
hud = tmp / "hud"
hud.mkdir()
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", hud / "hud_server.py")
(hud / "assets").mkdir(exist_ok=True)
shutil.copy2(ROOT / "server" / "hud" / "assets" / "jarvis_geraeteschutz.py", hud / "assets")  # ohne ihn flasht Jarvis nicht
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_R1_DIR"] = str(tmp / "r1dir")
os.environ["JARVIS_SPOT_DIR"] = str(tmp / "spot")
# Git für Windows legt GNU-tar/curl gern vor System32 in den PATH: Jarvis darf das nicht stören
git_bin = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "usr" / "bin"
if git_bin.is_dir():
    os.environ["PATH"] = str(git_bin) + os.pathsep + os.environ.get("PATH", "")
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402

logs = []
job = {"hinweis": ""}


def log(msg, p=None):
    logs.append(msg)
    print(f"  [{p if p is not None else '-'}] {msg}", flush=True)


try:
    h._spot_tools(job, log, 0, 100)
    check(True, "_spot_tools lief ohne Fehler durch")
except Exception as e:  # noqa: BLE001
    check(False, f"_spot_tools: {e}")

check(bool(h._r1_tool("adb")) and bool(h._r1_tool("fastboot")), "adb.exe und fastboot.exe von Google da")
code, out = h._r1_run([h._r1_tool("fastboot") or "fastboot", "--version"], 30)
check(code == 0, f"fastboot startet ({out.splitlines()[0] if out else code})")
check(not h._r1_usbdk(), "Echo Spot installiert den USB-Treiber UsbDk nicht (braucht ihn nicht, nur nach Zustimmung beim R1)")
dll = Path(os.environ["JARVIS_SPOT_DIR"]) / "libusb" / "VS2022" / "MS64" / "dll" / "libusb-1.0.dll"
check(dll.is_file(), "libusb-1.0.dll entpackt")
check((Path(os.environ["JARVIS_SPOT_DIR"]) / "treiber.ok").is_file(), "Fastboot-/MediaTek-Treiber-Schritt fertig (treiber.ok)")
tl = Path(os.environ["TEMP"]) / "jarvis-spot-treiber" / "treiber.log"
print(tl.read_text(encoding="utf-8", errors="replace") if tl.is_file() else "(kein treiber.log)")
drv = subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32" / "pnputil.exe"), "/enum-drivers"],
                     capture_output=True, text=True, errors="replace").stdout.lower()
check("tplink_winusb.inf" in drv, "Fastboot-Treiber (WinUSB) im Treiberspeicher")
check("cdc-acm.inf" in drv, "MediaTek-Treiber (CDC) im Treiberspeicher")
print("\n".join(l for l in drv.splitlines() if "original" in l)[-2000:])
check(h._spot_fb_ok(), "firebreak-Umgebung importiert firebreak")
env = h._spot_env()
r = subprocess.run([str(h._spot_fb_py()), "-m", "firebreak", "--help"], capture_output=True, text=True, errors="replace", env=env, timeout=120)
check(r.returncode == 0 and "unlock" in (r.stdout + r.stderr), "firebreak --help zeigt unlock")
r = subprocess.run([str(h._spot_fb_py()), "-c", "import usb.backend.libusb1 as b; import sys; sys.exit(0 if b.get_backend() else 1)"],
                   capture_output=True, text=True, errors="replace", env=env, timeout=60)
check(r.returncode == 0, "firebreak findet libusb (pyusb-Backend) " + (r.stdout + r.stderr)[-200:])

print()
print("FEHLER: " + "; ".join(fehler) if fehler else "Alles OK.")
sys.exit(1 if fehler else 0)
