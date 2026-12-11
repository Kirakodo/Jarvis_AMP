"""Update-Waechter fuer den HUD-Server am PC (nur Standardbibliothek).

Ablauf (vom alten HUD-Prozess gestartet, laeuft als eigener Prozess aus der SICHERUNG des alten Stands,
also nie mit dem Code der neuen Version):

1. warten, bis der alte HUD-Prozess den Port freigegeben hat
2. neue Version starten (Ausgabe nach hud/hud-update.log)
3. bis zu TIMEOUT Sekunden auf die Marke hud/update-ok mit der neuen SHA warten
4. fehlt die Marke oder stirbt der neue Prozess: neuen Prozess beenden, Sicherung zurueckspielen,
   VERSION zuruecksetzen, SHA in hud/update-bad.txt merken (nie wieder automatisch installieren)
   und die alte Version wieder starten

Aufruf: python -I update_guard.py <job.json>
job.json: {"hud": ..., "backup": ..., "python": ..., "old": ..., "new": ..., "port": 8765, "timeout": 60}
Es wird nichts aus der Umgebung oder aus remote.json geloggt.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: nie ein Konsolenfenster


def _log_file(hud: Path) -> Path:
    launcher = hud.parent / "launcher"
    return launcher / "launcher.log" if launcher.is_dir() else hud / "update.log"


def log(hud: Path, msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')}  [update] {msg}"
    print(line, flush=True)
    try:
        with open(_log_file(hud), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def port_busy(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def wait_port_free(port: int, secs: float) -> bool:
    end = time.time() + secs
    while time.time() < end:
        if not port_busy(port):
            return True
        time.sleep(0.5)
    return not port_busy(port)


def start_hud(hud: Path, python: str, logname: str, mode: str = "wb") -> subprocess.Popen:
    env = dict(os.environ)
    env.pop("JARVIS_HUD_START_DELAY", None)
    out = open(hud / logname, mode)  # noqa: SIM115 - Handle geht an den Kindprozess
    return subprocess.Popen([python, "-I", str(hud / "hud_server.py")], cwd=str(hud), env=env, stdout=out,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)


def kill_tree(p: subprocess.Popen) -> None:
    if p.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
    else:
        p.kill()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        pass


def wait_ok(hud: Path, p: subprocess.Popen, sha: str, secs: float) -> str:
    """Leer = Start bestaetigt, sonst der Grund."""
    marker = hud / "update-ok"
    end = time.time() + secs
    while time.time() < end:
        try:
            if marker.read_text(encoding="ascii").split()[0] == sha:
                return ""
        except (OSError, IndexError, UnicodeDecodeError):
            pass
        code = p.poll()
        if code is not None:
            return f"neuer HUD-Prozess beendet (Code {code})"
        time.sleep(1)
    return f"keine Startbestaetigung nach {int(secs)} s"


def restore(backup: Path) -> int:
    man = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    n = 0
    for item in man.get("files", []):
        src, dest = backup / item["src"], Path(item["dest"])
        if not src.is_file():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".zurueck")
        shutil.copy2(src, tmp)
        os.replace(tmp, dest)
        n += 1
    return n


def mark_bad(hud: Path, sha: str) -> None:
    f = hud / "update-bad.txt"
    try:
        have = f.read_text(encoding="ascii").split()
    except OSError:
        have = []
    if sha and sha not in have:
        with open(f, "a", encoding="ascii") as fh:
            fh.write(sha + "\n")


def tail(path: Path, n: int = 30) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""


def main(job_path: str) -> int:
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    hud, backup = Path(job["hud"]), Path(job["backup"])
    python, old, new = job["python"], job.get("old", ""), job["new"]
    port, timeout = int(job.get("port", 8765)), float(job.get("timeout", 60))
    running = hud / "update.running"
    running.write_text(new, encoding="ascii")
    try:
        if not wait_port_free(port, 20):
            log(hud, "alter HUD-Prozess gibt den Port nicht frei, starte trotzdem")
        (hud / "update-ok").unlink(missing_ok=True)
        log(hud, f"starte neue Version {new[:7]} und warte bis {int(timeout)} s auf die Startbestaetigung")
        p = start_hud(hud, python, "hud-update.log")
        why = wait_ok(hud, p, new, timeout)
        if not why:
            log(hud, f"Update auf {new[:7]} laeuft")
            return 0
        log(hud, f"Update auf {new[:7]} fehlgeschlagen: {why}. Spiele Sicherung {old[:7] or '?'} zurueck")
        kill_tree(p)
        wait_port_free(port, 15)
        try:
            n = restore(backup)
            log(hud, f"Sicherung zurueckgespielt ({n} Dateien)")
        except (OSError, ValueError, KeyError) as exc:
            log(hud, f"Sicherung konnte nicht zurueckgespielt werden: {exc}")
        if old:
            (hud / "VERSION").write_text(old, encoding="ascii")
        mark_bad(hud, new)
        err = tail(hud / "hud-update.log")
        (hud / "update-rollback.json").write_text(json.dumps(
            {"bad": new, "back_to": old, "why": why, "t": time.time(), "log": err[-4000:]}, ensure_ascii=False), encoding="utf-8")
        log(hud, f"{new[:7]} wird nicht mehr automatisch installiert (hud/update-bad.txt). Starte alte Version neu")
        p2 = start_hud(hud, python, "hud-out.log", "ab")
        why2 = wait_ok(hud, p2, old, timeout) if old else ""
        log(hud, "alte Version laeuft wieder" if not why2 else f"alte Version startet auch nicht: {why2}")
        return 1
    finally:
        running.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
