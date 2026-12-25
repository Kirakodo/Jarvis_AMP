#!/usr/bin/env python3
"""Jarvis-Knoten: macht einen Rechner ohne Bildschirm (Raspberry Pi & Co.) zur festen Brücke des Jarvis-Servers.

Läuft als Dienst (jarvis-knoten.service) und braucht nur die Python-Standardbibliothek:
* hält den HUD-Dienst im PC-Betrieb am Laufen (launcher/start-jarvis.sh mit JARVIS_HEADLESS=1: kein Fenster,
  keine Stimme; Updates + Rollback macht der HUD-Dienst selbst)
* meldet sich wie ein offenes HUD-Fenster am Server (/j/poll, mode=pc, art=knoten) und führt Aufträge des Servers
  ("pc-call": Heimnetz, USB, Bluetooth, ESP/ThinkKira, knoten_* …) über /local/pc aus, genau wie das HUD am PC.

Alles geht über den lokalen HUD-Dienst (127.0.0.1), der die Anmeldung und das festgepinnte Zertifikat hält.
Kleine/alte Raspberry Pis (unter 800 MB Speicher): ohne HUD-Dienst, siehe knoten_leicht.py.
Protokolle liegen im Arbeitsspeicher, damit die SD-Karte lange hält.
"""
from __future__ import annotations

import importlib.util
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CFG = Path.home() / ".openjarvis"
LAUNCH = CFG / "launcher"
HUD = CFG / "hud"
REMOTE = CFG / "remote.json"
IDF = CFG / "knoten-id"
LOG = LAUNCH / "knoten.log"
PORT = int(os.environ.get("JARVIS_HUD_PORT", "8765"))
BASE = f"http://127.0.0.1:{PORT}"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
POLL_EVERY = 2.5
RAM_LOGS = Path("/dev/shm/jarvis-logs")
_leicht = None  # Modul knoten_leicht, wenn dieser Pi zu klein für den HUD-Dienst ist


def logs_ins_ram() -> None:
    """Protokolle auf eine RAM-Disk verweisen: der größte Dauer-Schreiber auf der SD-Karte."""
    if os.environ.get("JARVIS_LOGS_AUF_KARTE") == "1" or not os.access("/dev/shm", os.W_OK):
        return
    try:
        RAM_LOGS.mkdir(mode=0o700, exist_ok=True)
        if RAM_LOGS.is_symlink() or RAM_LOGS.stat().st_uid != os.getuid():
            return
        for d, namen in ((LAUNCH, ("knoten.log", "launcher.log")), (HUD, ("hud-out.log", "hud-err.log", "hud-update.log"))):
            for n in namen if d.is_dir() else ():
                p, ziel = d / n, RAM_LOGS / n
                if p.is_symlink() and os.readlink(p) == str(ziel):
                    continue
                if p.exists() and not p.is_symlink() and p.stat().st_size < 1_000_000:
                    ziel.write_bytes(p.read_bytes())
                p.unlink(missing_ok=True)
                p.symlink_to(ziel)
    except OSError as exc:
        print(f"Protokolle bleiben auf der Karte: {exc}", flush=True)


def leicht_laden() -> None:
    global _leicht
    p = Path(__file__).resolve().parent / "knoten_leicht.py"
    if not p.exists():
        return
    sp = importlib.util.spec_from_file_location("knoten_leicht", p)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    _leicht = m if m.leicht() else None


def log(msg: str) -> None:
    try:
        LAUNCH.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 1_000_000:
            LOG.resolve().replace(LOG.resolve().with_suffix(".log.1"))
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')}  [knoten] {msg}\n")
    except OSError:
        pass
    print(msg, flush=True)


def device_id() -> str:
    try:
        v = IDF.read_text(encoding="ascii").strip()
        if v.startswith("knoten-") and 10 <= len(v) <= 64 and v.replace("-", "").isalnum():
            return v
    except OSError:
        pass
    v = "knoten-" + secrets.token_hex(6)
    CFG.mkdir(parents=True, exist_ok=True)
    IDF.write_text(v, encoding="ascii")
    return v


def node_name() -> str:
    try:
        n = str(json.loads(REMOTE.read_text(encoding="utf-8")).get("name") or "").strip()
        if n:
            return n[:40]
    except (OSError, ValueError):
        pass
    try:
        m = Path("/proc/device-tree/model").read_bytes().replace(b"\0", b"").decode(errors="replace").strip()
    except OSError:
        m = ""
    return (m or os.uname().nodename)[:40]


def req(method: str, path: str, dev: str, body: dict | None = None, timeout: float = 30.0):
    if _leicht:
        return _leicht.req(method, path, dev, body, timeout)
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
                               headers={"X-Jarvis-Device": dev, "Content-Type": "application/json", "User-Agent": "jarvis-knoten/1"})
    with OPENER.open(r, timeout=timeout) as resp:
        return json.loads(resp.read() or b"{}")


def hud_up() -> bool:
    try:
        with OPENER.open(BASE + "/stats", timeout=3) as r:
            return r.status == 200
    except (OSError, urllib.error.URLError):
        return False


def ensure_hud() -> bool:
    if hud_up():
        return True
    if (HUD / "update.running").exists():
        return False  # Update-Wächter arbeitet gerade
    starter = LAUNCH / "start-jarvis.sh"
    if not starter.exists():
        log("start-jarvis.sh fehlt - Jarvis neu installieren")
        return False
    log("HUD-Dienst läuft nicht - starte")
    try:
        subprocess.run([str(starter)], env={**os.environ, "JARVIS_HEADLESS": "1"}, timeout=480,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f"Start fehlgeschlagen: {exc}")
    return hud_up()


def run_job(d: dict, dev: str) -> None:
    cid = str(d.get("id") or "")
    try:
        if not req("POST", "/j/pc/claim", dev, {"id": cid}, 15).get("ok"):
            return
    except Exception:  # noqa: BLE001
        return
    action = str(d.get("action") or "")
    t0 = time.time()
    try:
        result = req("POST", "/local/pc", dev, {"action": action, "args": d.get("args") or {}}, 900)
    except Exception as exc:  # noqa: BLE001
        result = {"fehler": f"Knoten: {exc}"[:300]}
    try:
        req("POST", "/j/pc/result", dev, {"id": cid, "result": result}, 60)
    except Exception as exc:  # noqa: BLE001
        log(f"Ergebnis für {action} nicht abgegeben: {exc}")
    log(f"Auftrag {action} in {time.time() - t0:.1f} s{' (Fehler)' if isinstance(result, dict) and result.get('fehler') else ''}")


def poll(dev: str, last: int, synced: bool) -> dict:
    q = {"since": last, "wake": 0, "name": node_name(), "mode": "pc", "art": "knoten", "ab": int(synced)}
    if _leicht:
        q["leicht"] = 1
    return req("GET", "/j/poll?" + urllib.parse.urlencode(q), dev, None, 30)


def pruefen() -> int:
    """Probelauf vor einem Update (leichte Version): Aktionen laden und einmal beim Server melden."""
    leicht_laden()
    if not _leicht or not _leicht.ausfuehren("knoten_info", {}).get("system"):
        return 1
    if REMOTE.exists():
        poll(device_id(), 0, False)
    return 0


def main() -> None:
    logs_ins_ram()
    leicht_laden()
    dev = device_id()
    log(f"Jarvis-Knoten startet ({dev}{', leichte Version' if _leicht else ''})")
    naechstes_update = time.monotonic() + 600
    last, waiting, fails, synced = 0, False, 0, False
    next_hud = 0.0
    while True:
        if not REMOTE.exists():
            if not waiting:
                log("Noch nicht eingerichtet (remote.json fehlt) - warte auf die Einrichtung")
                waiting = True
            time.sleep(10)
            continue
        waiting = False
        if _leicht and time.monotonic() > naechstes_update:
            naechstes_update = time.monotonic() + 3600
            threading.Thread(target=_leicht.update_taeglich, args=(dev, log), daemon=True).start()
        if not _leicht and time.time() >= next_hud and not hud_up():
            ensure_hud()
            next_hud = time.time() + 30
            last, synced = 0, False
            continue
        try:
            d = poll(dev, last, synced)
            if fails:
                log("Server wieder erreichbar")
            fails = 0
            last = int(d.get("last") or last)
            if synced:
                for e in d.get("events") or []:
                    x = e.get("data") or {}
                    if e.get("type") == "pc-call" and isinstance(x, dict) and x.get("target") == dev:
                        threading.Thread(target=run_job, args=(x, dev), daemon=True).start()
            synced = True  # erste Antwort liefert nur den Stand, ab jetzt zählen die Aufträge
        except urllib.error.HTTPError as exc:
            fails += 1
            if fails in (1, 20) or fails % 200 == 0:
                log(f"Server antwortet mit {exc.code}" + (" - Passwort falsch? Neu einrichten: sudo jarvis-knoten-setup" if exc.code in (401, 403) else ""))
            time.sleep(min(60, 5 * fails))
            continue
        except Exception as exc:  # noqa: BLE001
            fails += 1
            if fails in (1, 20) or fails % 200 == 0:
                log(f"Server/HUD nicht erreichbar: {exc}")
            time.sleep(min(30, 2 * fails))
            continue
        time.sleep(POLL_EVERY)


if __name__ == "__main__":
    if "--pruefen" in sys.argv:
        sys.exit(pruefen())
    main()
