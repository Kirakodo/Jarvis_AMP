"""Sven (18.12.): AMP blieb bei „Stopping“ hängen, Kill half nicht – „Verhindere, dass so etwas nie wieder passiert“.
Prüft, dass Jarvis keine Hilfsprozesse übrig lässt und ein Kill von außen nicht durch den Neustart-Wächter überstimmt wird.
Der volle Start/Stop/Kill-Test mit echtem start.sh läuft im Bot-Server-Repo (tests/stop_test.sh)."""
import os
import re
import subprocess
import sys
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


sh = (ROOT / "server" / "start.sh").read_text(encoding="utf-8")
py = (ROOT / "server" / "hud" / "hud_server.py").read_text(encoding="utf-8")
stop = sh[sh.index("stop_services() {"):sh.index("console_holders() {")]
check('pkill -KILL -f "main.ts --port 4416"' in stop, "Stop beendet den Token-Helfer (Deno) auch verwaist")
check("kill_tree" in stop and "kill_console_holders" in stop, "Stop beendet Kind-Prozesse und Konsolen-Reste hart")
m = re.search(r"for _ in \$\(seq (\d+)\); do\s+local alive", stop)
check(bool(m) and int(m.group(1)) * 0.5 <= 10, f"Stop wartet höchstens 10 s auf sauberes Ende ({m and int(m.group(1)) * 0.5} s)")
hud = sh[sh.index("SCRIPT_PID=$$"):sh.index("hud_ok() {")]
# 19.12.: Kill von außen beendet das HUD nur bei echtem Stopp (hud.stop) endgültig, sonst (Speicher voll) Neustart.
check(re.search(r"\$rc == 137 \|\| \$rc == 143 \]\]; then.*?hud\.stop \]\] && break 2", hud, re.S) is not None,
      "HUD-Wächter: nach Kill/TERM von außen kein Neustart, wenn Jarvis gestoppt wird (hud.stop)")
check("tests/hud_waechter_test.sh" in (ROOT / "tests" / "ci_tests.py").read_text(encoding="utf-8"),
      "Neustart nach Kill (Speicher voll) wird in tests/hud_waechter_test.sh geprüft")
pot = py[py.index("def _dc_pot_lauf"):py.index("def _dc_grund")]
check("stdin=_subprocess.DEVNULL" in pot, "Token-Helfer hält die AMP-Konsole nicht fest (stdin)")
check('atexit").register' in pot, "Token-Helfer wird beim Beenden von Jarvis mit beendet")
if os.name != "nt":  # Windows-Runner: „bash“ kann WSL sein und kennt den Windows-Pfad nicht
    check(subprocess.run(["bash", "-n", str(ROOT / "server" / "start.sh")]).returncode == 0, "start.sh ist gültig")

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
