"""Test: Auto-Update am PC mit Rollback.

Echter Ablauf aus hud_server.py (_apply_update -> Sicherung -> Waechter aus der Sicherung), nur das Herunterladen
ist ersetzt: statt GitHub schreibt der Test selbst die "neue Version".

Fall 1 "kaputt": neue Version stuerzt beim Start ab -> Waechter spielt die Sicherung zurueck, VERSION alt,
          SHA in update-bad.txt, alte Version laeuft wieder (/stats 200).
Fall 2 "gut":    neue Version startet -> bleibt, update-ok enthaelt die neue SHA, keine update-bad.txt.

Aufruf: python tests/update_rollback_test.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
HUD_SRC = ROOT / "server" / "hud" / "hud_server.py"
GUARD_SRC = ROOT / "server" / "hud" / "assets" / "update_guard.py"
PORT = int(os.environ.get("JARVIS_TEST_PORT", "8798"))
OLD, NEW = "a" * 40, "b" * 40

# Wird als eigener Prozess gestartet: laedt hud_server.py als Modul (PC-Betrieb) und fuehrt das Update aus.
DRIVER = r'''
import importlib.util, sys, time
from pathlib import Path
hud = Path(sys.argv[1]); new_src = Path(sys.argv[2]); sha = sys.argv[3]
spec = importlib.util.spec_from_file_location("hud_server", hud / "hud_server.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
def fake_install(s):  # statt GitHub-Download: neue Version hinlegen (wie _install_update)
    (hud / "hud_server.py").write_bytes(new_src.read_bytes())
    (hud / "index.html").write_text("neu", encoding="utf-8")
    m.VERSION_FILE.write_text(s, encoding="ascii")
    return 2
m._install_update = fake_install
m._apply_update(sha, "Test")
time.sleep(5)  # _start_guard beendet diesen Prozess nach 0,5 s
print("FEHLER: Prozess lief weiter", flush=True)
'''


def env_pc() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("JARVIS_", "OPENJARVIS_"))}
    env.update(JARVIS_BACKEND="https://127.0.0.1:9/api", JARVIS_HUD_PORT=str(PORT), PYTHONIOENCODING="utf-8",
               JARVIS_UPDATE_CONFIRM_SECONDS="60", HF_HUB_OFFLINE="1")
    return env


def stats_ok() -> bool:
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{PORT}/stats", timeout=3) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def kill_port() -> None:
    for c in psutil.net_connections(kind="tcp"):
        if c.laddr and c.laddr.port == PORT and c.status == psutil.CONN_LISTEN and c.pid:
            try:
                for ch in psutil.Process(c.pid).children(recursive=True):
                    ch.kill()
                psutil.Process(c.pid).kill()
            except psutil.Error:
                pass
    for p in psutil.process_iter(["cmdline"]):
        cmd = " ".join(p.info.get("cmdline") or [])
        if "hud-rb-" in cmd and ("hud_server.py" in cmd or "update_guard.py" in cmd):
            try:
                p.kill()
            except psutil.Error:
                pass


def setup(tmp: Path, new_src: Path) -> Path:
    hud = tmp / "hud"
    (hud / "assets").mkdir(parents=True)
    (tmp / "launcher").mkdir()
    shutil.copy2(HUD_SRC, hud / "hud_server.py")
    shutil.copy2(GUARD_SRC, hud / "assets" / "update_guard.py")
    (hud / "index.html").write_text("alt", encoding="utf-8")
    (hud / "VERSION").write_text(OLD, encoding="ascii")
    (hud / "autoupdate.flag").write_text("0", encoding="ascii")
    drv = tmp / "driver.py"
    drv.write_text(DRIVER, encoding="utf-8")
    # Ohne -I: Das Laden als Modul nutzt so die gemerkte Übersetzung (ci_schnell), auf Windows sonst rund 2 Min. je Fall.
    # Wächter und HUD selbst startet Jarvis danach weiter echt mit -I.
    subprocess.run([sys.executable, str(drv), str(hud), str(new_src), NEW], cwd=str(hud), env=env_pc(), timeout=300,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return hud


def wait_guard(hud: Path, secs: int = 150) -> None:
    t0 = time.time()
    time.sleep(2)
    while time.time() - t0 < secs and (hud / "update.running").exists():
        time.sleep(1)
    # Danach kurz warten, bis die (alte oder neue) Version die Marke geschrieben hat
    for _ in range(60):
        if (hud / "update-ok").exists() and stats_ok():
            return
        time.sleep(1)


def check(name: str, cond: bool, fails: list) -> None:
    print(f"  {'OK    ' if cond else 'FEHLER'} {name}", flush=True)
    if not cond:
        fails.append(name)


def case_broken(fails: list) -> None:
    print("[kaputtes Update]")
    tmp = Path(tempfile.mkdtemp(prefix="hud-rb-"))
    try:
        bad = tmp / "kaputt.py"
        bad.write_text(HUD_SRC.read_text(encoding="utf-8").replace(
            '\nif __name__ == "__main__":', '\nraise RuntimeError("absichtlich kaputt")\nif __name__ == "__main__":', 1), encoding="utf-8")
        hud = setup(tmp, bad)
        wait_guard(hud)
        log = (tmp / "launcher" / "launcher.log").read_text(encoding="utf-8", errors="replace")
        check("hud_server.py zurueckgespielt", "absichtlich kaputt" not in (hud / "hud_server.py").read_text(encoding="utf-8"), fails)
        check("index.html zurueckgespielt", (hud / "index.html").read_text(encoding="utf-8") == "alt", fails)
        check("VERSION zurueckgesetzt", (hud / "VERSION").read_text(encoding="ascii").strip() == OLD, fails)
        check("SHA in update-bad.txt", NEW in (hud / "update-bad.txt").read_text(encoding="ascii"), fails)
        check("alte Version laeuft wieder (/stats 200)", stats_ok(), fails)
        check("update-ok mit alter SHA", (hud / "update-ok").read_text(encoding="ascii").split()[0] == OLD, fails)
        check("Launcher-Log beschreibt Rollback", "Sicherung zurueckgespielt" in log, fails)
        check("kein Passwort im Log", "password" not in log.lower(), fails)
        if fails:
            print(log)
    finally:
        kill_port()
        time.sleep(1)
        shutil.rmtree(tmp, ignore_errors=True)


def case_good(fails: list) -> None:
    print("[gutes Update]")
    tmp = Path(tempfile.mkdtemp(prefix="hud-rb-"))
    try:
        good = tmp / "gut.py"
        good.write_text(HUD_SRC.read_text(encoding="utf-8") + "\n# neue Version\n", encoding="utf-8")
        hud = setup(tmp, good)
        wait_guard(hud)
        log = (tmp / "launcher" / "launcher.log").read_text(encoding="utf-8", errors="replace")
        check("neue Version bleibt", (hud / "hud_server.py").read_text(encoding="utf-8").endswith("# neue Version\n"), fails)
        check("VERSION neu", (hud / "VERSION").read_text(encoding="ascii").strip() == NEW, fails)
        check("update-ok mit neuer SHA", (hud / "update-ok").read_text(encoding="ascii").split()[0] == NEW, fails)
        check("keine update-bad.txt", not (hud / "update-bad.txt").exists(), fails)
        check("Sicherung angelegt", any((hud / ".backup").glob("*/manifest.json")), fails)
        check("/stats 200", stats_ok(), fails)
        if fails:
            print(log)
    finally:
        kill_port()
        time.sleep(1)
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    fails: list = []
    case_broken(fails)
    case_good(fails)
    print("ALLES OK" if not fails else f"{len(fails)} Pruefung(en) fehlgeschlagen")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
