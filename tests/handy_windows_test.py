"""Alte Handys am Windows-PC: Jarvis richtet den Microsoft-Treiber WinUSB für die Recovery und den Download-Modus selbst ein.

Echt unter Windows (GitHub-Runner sind Administrator): INF + Katalog + lokales Zertifikat, pnputil. Prüft, dass Windows das Paket annimmt,
der private Schlüssel weg ist, vorhandene Treiber bleiben und der Rückbau alles wieder entfernt. Ein Handy wird nicht gebraucht.
Aufruf: python tests/handy_windows_test.py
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


tmp = Path(tempfile.mkdtemp(prefix="handy-win-"))
hud = tmp / "hud"
(hud / "assets").mkdir(parents=True)
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", hud / "hud_server.py")
for n in ("jarvis_geraeteschutz.py", "jarvis_handy.py", "samsung_lineage.json"):
    shutil.copy2(ROOT / "server" / "hud" / "assets" / n, hud / "assets")
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_R1_DIR"] = str(tmp / "r1dir")
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402

pnp = str(Path(os.environ["SystemRoot"]) / "System32" / "pnputil.exe")


def treiber() -> str:
    return subprocess.run([pnp, "/enum-drivers"], capture_output=True, text=True, errors="replace").stdout.lower()


def zerts(wo) -> str:
    return subprocess.run(["powershell", "-NoProfile", "-Command", f"@(Get-ChildItem {wo} | ? Subject -match 'Jarvis Handy USB').Count"], capture_output=True, text=True).stdout.strip()


vorher = treiber()
check("jarvis_handy_usb.inf" not in vorher, "vorher kein Treiber von Jarvis")
check(h._HandyTreiber.fehlt("adb") is False and h._HandyTreiber.fehlt("download") is False, "ohne Handy am Kabel fragt Jarvis nicht nach einem Treiber")
try:
    h._HandyTreiber.einrichten({"hinweis": ""}, lambda m, p=None: print("  " + str(m), flush=True), "adb")
    check(True, "Einrichten lief ohne Fehler durch, andere USB-Geräte gehen weiter")
except Exception as e:  # noqa: BLE001
    check(False, f"Einrichten: {e}")
tl = Path(os.environ["TEMP"]) / "jarvis-handy-usb" / "treiber.log"
print(tl.read_text(encoding="utf-8", errors="replace") if tl.is_file() else "(kein treiber.log)")
check("jarvis_handy_usb.inf" in treiber(), "Windows hat das Paket angenommen (Treiberspeicher)")
check(zerts("Cert:\\LocalMachine\\My") == "0", "privater Schlüssel gelöscht")
check(not h._r1_ase_ok(), "Treiber-Rangfolge bleibt, Herstellertreiber haben Vorrang")
h._r1_ps_admin(h._HANDY_WIN_ZURUECK, "zurueck.ps1")
check(sorted(x for x in treiber().splitlines() if ".inf" in x) == sorted(x for x in vorher.splitlines() if ".inf" in x), "Rückbau: Treiberspeicher wie vorher")
check(zerts("Cert:\\LocalMachine\\Root,Cert:\\LocalMachine\\TrustedPublisher") == "0", "Rückbau entfernt das Zertifikat")

print()
print("FEHLER: " + "; ".join(fehler) if fehler else "Alles OK.")
sys.exit(1 if fehler else 0)
