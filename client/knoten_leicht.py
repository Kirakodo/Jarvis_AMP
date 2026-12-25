#!/usr/bin/env python3
"""Leichter Jarvis-Knoten für kleine und alte Raspberry Pis (Pi 1, 2, Zero, Zero W, Zero 2 W, 3A+; unter 800 MB Speicher).

Der volle HUD-Dienst braucht rund 600 MB Arbeitsspeicher. Hier spricht knoten.py stattdessen direkt mit dem Jarvis-Server
(Anmeldung + festgepinntes Zertifikat aus remote.json) und führt die knoten_*-Aktionen selbst aus: Zustand, USB, WLAN,
Bluetooth, GPIO, Befehle, Neustart. Die Aktionen stehen nur einmal im Projekt (hud_server.py, zwischen den Marken
„knoten-aktionen“) und werden von dort übernommen.
Nicht dabei: ESP/ThinkKira/R1/Echo flashen, Heimnetz-Suche, Cluster, SD-Karten beschreiben.

Updates: höchstens einmal am Tag, nur geänderte Dateien, vorher ein Probelauf mit dem neuen Stand.
Aufruf: knoten_leicht.py --aktionen <hud_server.py> <Ziel>   (Bau: Aktionen herausziehen)
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HIER = Path(__file__).resolve().parent
CFG = Path.home() / ".openjarvis"
REMOTE = CFG / "remote.json"
STAND = HIER / "knoten-stand"          # Commit dieses Standes
REPO = "Kirakodo/Jarvis_AMP"
RAM_VOLL_MB = 800
UPDATE_ALLE = 86400
_verb: dict = {}
_akt: dict = {}

KOPF = '''"""Aktionen am Jarvis-Knoten. Automatisch aus server/hud/hud_server.py gezogen, nicht von Hand ändern."""
import json as _json, os, re as _re, socket as _socket, subprocess as _subprocess, time
from pathlib import Path
import psutil
HERE = Path(__file__).resolve().parent


def _esp_usb_ports():
    from serial.tools import list_ports
    return [{"port": p.device, "beschreibung": p.description or "", "vid": f"{p.vid:04X}", "pid": f"{p.pid or 0:04X}", "chip": "",
             "seriennr": p.serial_number or "", "esp": False, "nrf": False} for p in list_ports.comports() if p.vid is not None]


'''


def leicht() -> bool:
    """Leichter Betrieb: kein HUD-Dienst installiert oder zu wenig Arbeitsspeicher dafür."""
    if os.environ.get("JARVIS_KNOTEN_LEICHT"):
        return os.environ["JARVIS_KNOTEN_LEICHT"] == "1"
    if not (CFG / "hud" / "hud_server.py").exists():
        return True
    try:
        mb = int(re.search(r"MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) / 1024
    except (OSError, TypeError):
        return False
    return mb < RAM_VOLL_MB


def aktionen_text(hud: str) -> str:
    m = re.search(r"^# <knoten-aktionen>.*?\n(.*?)^# </knoten-aktionen>", hud, re.S | re.M)
    if not m:
        raise RuntimeError("Knoten-Aktionen nicht gefunden")
    return KOPF + m.group(1)


def aktionen():
    """Modul mit _kn_do(action, args)."""
    p = HIER / "knoten_aktionen.py"
    q = p if p.exists() else CFG / "hud" / "hud_server.py"
    mt = q.stat().st_mtime
    if _akt.get("mt") != mt:
        txt = q.read_text(encoding="utf-8")
        m = types.ModuleType("knoten_aktionen")
        m.__file__ = str(p)
        exec(compile(txt if q == p else aktionen_text(txt), str(p), "exec"), m.__dict__)  # noqa: S102 - eigener Code aus dem Projekt
        _akt.update(mt=mt, m=m)
    return _akt["m"]


# ---------------------------------------------------------------- Verbindung zum Server
def _verbinden() -> dict:
    c = json.loads(REMOTE.read_text(encoding="utf-8"))
    url = str(c.get("url") or "").rstrip("/")
    schluessel = (url, c.get("password"), c.get("fingerprint"))
    if _verb.get("k") == schluessel:
        return _verb
    ctx = ssl.create_default_context()
    fp = str(c.get("fingerprint") or "").replace(":", "").replace(" ", "").upper()
    if fp and url.startswith("https"):
        u = urllib.parse.urlsplit(url)
        pem = ssl.get_server_certificate((u.hostname, u.port or 443), timeout=15)
        if hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper() != fp:
            raise RuntimeError("Server-Zertifikat passt nicht zum Fingerabdruck. Neu einrichten: sudo jarvis-knoten-setup")
        ctx = ssl.create_default_context(cadata=pem)
        ctx.check_hostname = False
    _verb.update(k=schluessel, url=url, auth="Basic " + base64.b64encode(f"jarvis:{c.get('password') or ''}".encode()).decode(),
                 op=urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx)))
    return _verb


def req(method: str, path: str, dev: str, body: dict | None = None, timeout: float = 30.0):
    """Wie knoten.req, aber direkt zum Server. /local/pc führt der Knoten selbst aus."""
    if path == "/local/pc":
        return ausfuehren(str((body or {}).get("action") or ""), (body or {}).get("args") or {})
    v = _verbinden()
    r = urllib.request.Request(v["url"] + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                               headers={"X-Jarvis-Device": dev, "Content-Type": "application/json", "User-Agent": "jarvis-knoten/1",
                                        "Authorization": v["auth"]})
    try:
        with v["op"].open(r, timeout=timeout) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError:
        raise
    except OSError:
        _verb.clear()                  # neues Zertifikat? beim nächsten Mal frisch prüfen
        raise


# ---------------------------------------------------------------- Aufträge
def ausfuehren(action: str, args: dict) -> dict:
    m = aktionen()
    if action == "geraet_befehl":
        return _befehl(m, args)
    if action == "esp_usb_list":
        return {"ports": m._esp_usb_ports()}
    try:
        r = m._kn_do(action, args)
    except Exception as exc:  # noqa: BLE001
        return {"fehler": str(exc)[:400]}
    if r is None:
        return {"fehler": "Das geht auf diesem kleinen Raspberry Pi nicht (leichte Version). Dafür einen Pi 3, 4 oder 5 mit mindestens 1 GB nehmen."}
    if action == "knoten_info":
        r.update(leicht=True, jarvis=_stand()[:7])
    return r


def _befehl(m, a: dict) -> dict:
    b = str(a.get("befehl") or "")
    if b in ("neustart", "herunterfahren"):
        return m._kn_power({"aktion": b})
    if b == "jarvis_neustart":
        _spaeter()
        return {"ok": True, "meldung": "Jarvis startet auf dem Knoten neu."}
    if b in ("update", "update_neustart"):
        sha = str(a.get("sha") or "")
        if b == "update" and (not sha or sha == _stand()):
            return {"ok": True, "meldung": "Ist schon aktuell."}

        def lauf() -> None:            # dauert auf alten Pis ein paar Minuten
            try:
                n = update(sha) if sha and sha != _stand() else 0
            except Exception as exc:  # noqa: BLE001
                print(f"Update fehlgeschlagen: {exc}", flush=True)
                n = 0
            if b == "update_neustart":
                m._kn_power({"aktion": "neustart"})
            elif n:
                os._exit(0)            # systemd startet den neuen Stand
        threading.Thread(target=lauf, daemon=True).start()
        return {"ok": True, "laeuft": True, "meldung": "Das Update läuft (auf kleinen Pis ein paar Minuten)."
                + (" Danach startet der Pi neu." if b == "update_neustart" else "")}
    if b == "abbrechen":
        return {"ok": True, "meldung": "Es ist nichts geplant."}
    return {"fehler": "Das geht auf dem Jarvis-Knoten nicht."}


def _spaeter() -> None:
    """Dienst nach der Antwort neu starten (systemd startet knoten.py wieder)."""
    threading.Timer(4, lambda: os._exit(0)).start()


# ---------------------------------------------------------------- Update
def _stand() -> str:
    for p in (STAND, CFG / "hud" / "VERSION"):
        try:
            return p.read_text(encoding="ascii").strip()
        except OSError:
            continue
    return ""


def _holen(sha: str, pfad: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(f"https://raw.githubusercontent.com/{REPO}/{sha}/{pfad}",
                                                       headers={"User-Agent": "jarvis-knoten"}), timeout=120) as r:
        return r.read()


def update(sha: str, holen=_holen) -> int:
    """Stand sha übernehmen. Erst alles in den Arbeitsspeicher, Probelauf, dann nur geänderte Dateien ersetzen."""
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise RuntimeError("Unbekannter Stand")
    ram = "/dev/shm" if os.access("/dev/shm", os.W_OK) else None
    with tempfile.TemporaryDirectory(dir=ram) as tmp:
        t = Path(tmp)
        neu = {f: holen(sha, f"client/{f}") for f in ("knoten.py", "knoten_setup.py", "knoten_leicht.py")}
        hud = holen(sha, "server/hud/hud_server.py").decode("utf-8")
        for f, b in neu.items():
            (t / f).write_bytes(b)
        r = subprocess.run([sys.executable, "-I", str(t / "knoten_leicht.py"), "--aktionen", "-", str(t / "knoten_aktionen.py")],
                           input=hud.encode("utf-8"), capture_output=True, timeout=300)
        del hud
        if r.returncode == 0:
            r = subprocess.run([sys.executable, "-I", str(t / "knoten.py"), "--pruefen"], capture_output=True, timeout=300,
                               env={**os.environ, "JARVIS_KNOTEN_LEICHT": "1"}, stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            raise RuntimeError("Der neue Stand läuft auf diesem Pi nicht, der alte bleibt: " + (r.stderr or r.stdout).decode("utf-8", "replace")[-200:])
        neu["knoten_aktionen.py"] = (t / "knoten_aktionen.py").read_bytes()
    n = 0
    for f, b in neu.items():
        p = HIER / f
        if p.exists() and p.read_bytes() == b:
            continue
        x = p.with_name(f + ".neu")
        x.write_bytes(b)
        x.replace(p)
        n += 1
    STAND.write_text(sha, encoding="ascii")
    os.sync()
    return n


def update_taeglich(dev: str, log) -> None:
    """Einmal am Tag dem Stand des Servers folgen."""
    try:
        if time.time() - STAND.stat().st_mtime < UPDATE_ALLE:
            return
    except OSError:
        pass
    try:
        s = req("GET", "/update/status", dev, None, 60)
        sha = str(s.get("latest_sha") or "")
        if not sha or not s.get("current") or not sha.startswith(s["current"]):
            return                     # Server ist selbst noch nicht so weit
        if sha == _stand():
            os.utime(STAND)
            return
        n = update(sha)
        log(f"Aktualisiert auf {sha[:7]} ({n} Dateien)")
        if n:
            os._exit(0)
    except Exception as exc:  # noqa: BLE001
        log(f"Update später nochmal: {exc}")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--aktionen":
        quelle = sys.stdin.buffer.read().decode("utf-8") if sys.argv[2] == "-" else Path(sys.argv[2]).read_text(encoding="utf-8")
        t_ = aktionen_text(quelle)
        compile(t_, "knoten_aktionen.py", "exec")
        Path(sys.argv[3]).write_text(t_, encoding="utf-8")
    else:
        sys.exit(__doc__)
