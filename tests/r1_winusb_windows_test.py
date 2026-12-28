"""Rabbit R1 am Windows-PC: Jarvis richtet den Microsoft-Treiber WinUSB für den Preloader (0E8D:2000) selbst ein (wie Zadig).

Echt unter Windows (GitHub-Runner sind Administrator): Windows-SDK-Werkzeuge aus dem Microsoft-NuGet-Paket, INF + Katalog,
lokales Zertifikat, pnputil. Prüft, dass Windows das Paket annimmt (Treiberspeicher), Jarvis es erkennt (_r1_winusb_ok),
der private Schlüssel weg ist und der Rückbau alles wieder entfernt. Der R1 selbst wird nicht gebraucht.
Aufruf: python tests/r1_winusb_windows_test.py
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


tmp = Path(tempfile.mkdtemp(prefix="r1-winusb-"))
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
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402

job = {"hinweis": ""}


def log(msg, p=None):
    print(f"  [{p if p is not None else '-'}] {msg}", flush=True)


check(not h._r1_winusb_ok(), "vorher kein WinUSB-Treiber für 0E8D:2000")
try:
    h._r1_winusb_einrichten(job, log, 0, 100)
    check(True, "_r1_winusb_einrichten lief ohne Fehler durch")
except Exception as e:  # noqa: BLE001
    check(False, f"_r1_winusb_einrichten: {e}")
tl = Path(os.environ["TEMP"]) / "jarvis-r1-winusb" / "treiber.log"
print(tl.read_text(encoding="utf-8", errors="replace") if tl.is_file() else "(kein treiber.log)")
pnp = str(Path(os.environ["SystemRoot"]) / "System32" / "pnputil.exe")
drv = subprocess.run([pnp, "/enum-drivers"], capture_output=True, text=True, errors="replace").stdout.lower()
check("jarvis_r1_winusb.inf" in drv, "Windows hat das WinUSB-Paket angenommen (Treiberspeicher)")
check(h._r1_winusb_ok(), "Jarvis erkennt den WinUSB-Treiber (_r1_winusb_ok)")
check(h._r1_check()["treiber"] is True, "Fenster: Treiber vorhanden, keine Abfrage mehr")
check(h._r1_ase_ok(), "Treiber-Rangfolge AllSigningEqual = 1 gesetzt (WinUSB schlägt usbser)")
r = subprocess.run(["powershell", "-NoProfile", "-Command",
                    "@(Get-ChildItem Cert:\\LocalMachine\\My | ? Subject -match 'Jarvis R1 USB').Count"], capture_output=True, text=True)
check(r.stdout.strip() == "0", f"privater Schlüssel gelöscht (My: {r.stdout.strip()})")
h._r1_ps_admin(h.R1_WIN_WINUSB_ZURUECK, "zurueck.ps1")
drv = subprocess.run([pnp, "/enum-drivers"], capture_output=True, text=True, errors="replace").stdout.lower()
check("jarvis_r1_winusb.inf" not in drv and not h._r1_winusb_ok(), "Rückbau entfernt das Paket wieder")
r = subprocess.run(["powershell", "-NoProfile", "-Command",
                    "@(Get-ChildItem Cert:\\LocalMachine\\Root,Cert:\\LocalMachine\\TrustedPublisher | ? Subject -match 'Jarvis R1 USB').Count"],
                   capture_output=True, text=True)
check(r.stdout.strip() == "0", f"Rückbau entfernt das Zertifikat ({r.stdout.strip()})")
check(not h._r1_ase_ok(), "Rückbau stellt die Treiber-Rangfolge wieder her")

# Entwicklermodus-Weg: dasselbe Paket ohne 20FF (Start-Modus bleibt beim Windows-eigenen usbser, nur Fastboot bekommt WinUSB)
try:
    h._r1_winusb_einrichten(job, log, 0, 100, ohne_20ff=True)
    check(True, "_r1_winusb_einrichten(ohne_20ff) lief ohne Fehler durch")
except Exception as e:  # noqa: BLE001
    check(False, f"_r1_winusb_einrichten(ohne_20ff): {e}")
print(tl.read_text(encoding="utf-8", errors="replace") if tl.is_file() else "(kein treiber.log)")
check(h._r1_winusb_ok(True) and not h._r1_winusb_ok(), "Paket ohne 20FF erkannt (und nicht mit dem mtk-Paket verwechselt)")
h._r1_ps_admin(h.R1_WIN_WINUSB_ZURUECK, "zurueck.ps1")
check(not h._r1_winusb_ok(True), "Rückbau entfernt auch das Paket ohne 20FF")

print()
print("FEHLER: " + "; ".join(fehler) if fehler else "Alles OK.")
sys.exit(1 if fehler else 0)
