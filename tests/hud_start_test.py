"""Starttest fuer den HUD-Server (PC-Betrieb und Server-Betrieb).

Kopiert hud_server.py in ein leeres Temp-Verzeichnis, startet es und prueft:
* /stats antwortet innerhalb von 60 s mit 200
* err.log enthaelt kein "Traceback" und kein "startup failed"

Aufruf:  python tests/hud_start_test.py [pc|server|beide] [Pfad zu hud_server.py]
PC-Betrieb = JARVIS_BACKEND zeigt absichtlich auf eine nicht erreichbare Adresse (so wie ein PC ohne Server).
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

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("JARVIS_TEST_PORT", "8799"))
TIMEOUT = 60
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 127.0.0.1 nie ueber einen Proxy


def run(mode: str, src: Path) -> bool:
    tmp = Path(tempfile.mkdtemp(prefix=f"hud-{mode}-"))
    try:
        hud = tmp / "hud"
        hud.mkdir()
        shutil.copy2(src, hud / "hud_server.py")
        (hud / "autoupdate.flag").write_text("0", encoding="ascii")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("JARVIS_", "OPENJARVIS_"))}
        env.update(JARVIS_HUD_PORT=str(PORT), PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
                   HF_HUB_OFFLINE="1")  # Sprachmodell nicht herunterladen (der Start muss auch offline klappen)
        if mode == "pc":
            env["JARVIS_BACKEND"] = "https://127.0.0.1:9/api"  # absichtlich nicht erreichbar
        out, err = hud / "out.log", hud / "err.log"
        with open(out, "wb") as fo, open(err, "wb") as fe:
            proc = subprocess.Popen([sys.executable, "-I", str(hud / "hud_server.py")], cwd=str(hud), env=env,
                                    stdout=fo, stderr=fe, stdin=subprocess.DEVNULL)
        ok, why, t0 = False, "", time.time()
        try:
            while time.time() - t0 < TIMEOUT:
                if proc.poll() is not None:
                    why = f"Prozess beendet (Code {proc.returncode})"
                    break
                try:
                    with OPENER.open(f"http://127.0.0.1:{PORT}/stats", timeout=3) as r:
                        if r.status == 200:
                            ok = True
                            break
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(1)
            else:
                why = f"/stats nach {TIMEOUT} s nicht erreichbar"
            if ok:
                time.sleep(25)  # Hintergrund-Schleifen, die kurz nach dem Start loslegen (z. B. Abgleich nach 20 s), mitpruefen
        finally:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
        log = err.read_text(encoding="utf-8", errors="replace")
        bad = [w for w in ("Traceback", "startup failed") if w in log]
        if ok and bad:
            ok, why = False, "err.log enthaelt " + " und ".join(bad)
        print(f"[{mode}] {'OK' if ok else 'FEHLER'} nach {time.time() - t0:.0f} s {why}".rstrip(), flush=True)
        if not ok or bad:
            print(f"----- err.log ({mode}), letzte Zeilen -----")
            print("\n".join(log.splitlines()[-40:]))
            print(f"----- out.log ({mode}), letzte Zeilen -----")
            print("\n".join(out.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]))
        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "beide"
    src = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "server" / "hud" / "hud_server.py"
    modes = ["pc", "server"] if mode == "beide" else [mode]
    results = [run(m, src) for m in modes]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
