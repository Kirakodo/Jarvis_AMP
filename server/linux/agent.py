#!/usr/bin/env python3
# Jarvis-Agent für simulierte Linux-PCs (eingerichtet von cloud-init, liegt unter /opt/jarvis/agent.py).
# Läuft als Benutzer "jarvis" in dessen Desktop-Sitzung (systemd-Dienst jarvis-agent, DISPLAY=:0) und nimmt Aufträge von Jarvis an:
#   GET  /ping                         -> {"ok":true,"version":...}
#   GET  /info                         -> System, Speicher, Platte, Bildschirm
#   GET  /apps                         -> Programme im Anwendungsmenü (.desktop)
#   GET  /ui                           -> Texte, Knöpfe und Felder im aktiven Fenster (Barrierefreiheit, AT-SPI)
#   POST /sh      {script, timeout}    -> Bash-Skript ausführen, {"rc","out","err"} (sudo geht ohne Passwort)
#   POST /upload?name=...              -> Datei nach ~/Dateien speichern, {"pfad"}
#   POST /update                       -> neuen Agenten speichern und neu starten (systemd startet ihn wieder)
# Nur mit dem Schlüssel aus /opt/jarvis/token (Kopfzeile X-Jarvis-Token). Port 8770 ist nur über den Server erreichbar.
import configparser
import glob
import hmac
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

AGENT_VERSION = "1"
DIR = "/opt/jarvis"
PORT = 8770
HOME = os.path.expanduser("~")
FILES = os.path.join(HOME, "Dateien")
os.makedirs(FILES, exist_ok=True)
ENV = dict(os.environ, DISPLAY=os.environ.get("DISPLAY") or ":0", XAUTHORITY=os.environ.get("XAUTHORITY") or os.path.join(HOME, ".Xauthority"),
           LANG=os.environ.get("LANG") or "de_DE.UTF-8")


def session_env() -> dict:
    """Die Desktop-Sitzung startet evtl. erst nach dem Agenten: Sitzungs-Bus bei jedem Auftrag neu suchen."""
    bus = f"/run/user/{os.getuid()}/bus"
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS") and os.path.exists(bus):
        ENV["DBUS_SESSION_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return ENV


def token() -> str:
    try:
        with open(os.path.join(DIR, "token"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def run(script: str, timeout: int = 60) -> dict:
    try:
        p = subprocess.run(["bash", "-lc", script], capture_output=True, timeout=max(1, timeout), env=session_env(), cwd=HOME, start_new_session=True)
    except subprocess.TimeoutExpired as exc:
        return {"rc": 124, "out": (exc.stdout or b"").decode("utf-8", "replace"), "err": f"Zeitüberschreitung nach {timeout} s"}
    return {"rc": p.returncode, "out": p.stdout.decode("utf-8", "replace"), "err": p.stderr.decode("utf-8", "replace")}


def sh(cmd: str) -> str:
    return run(cmd, 15)["out"].strip()


def info() -> dict:
    osr = {}
    try:
        for ln in open("/etc/os-release", encoding="utf-8"):
            if "=" in ln:
                k, v = ln.rstrip("\n").split("=", 1)
                osr[k] = v.strip('"')
    except OSError:
        pass
    mem = {}
    for ln in open("/proc/meminfo", encoding="utf-8"):
        k, v = ln.split(":", 1)
        mem[k] = int(v.split()[0])
    du = shutil.disk_usage("/")
    up = float(open("/proc/uptime", encoding="utf-8").read().split()[0])
    w = h = 0
    res = sh("xrandr 2>/dev/null | grep -o 'current [0-9]* x [0-9]*'")
    if res:
        parts = res.split()
        w, h = int(parts[1]), int(parts[3])
    return {"name": osr.get("PRETTY_NAME", "Linux"), "version": osr.get("VERSION_ID", ""), "kernel": os.uname().release, "rechner": os.uname().nodename,
            "benutzer": os.environ.get("USER") or "jarvis", "laeuft_seit_min": int(up // 60), "ram_gb": round(mem.get("MemTotal", 0) / 1048576, 1),
            "ram_frei_gb": round(mem.get("MemAvailable", 0) / 1048576, 1), "platte_frei_gb": round(du.free / 2**30, 1), "breite": w, "hoehe": h,
            "apt": bool(shutil.which("apt-get")), "flatpak": bool(shutil.which("flatpak"))}


def apps() -> list:
    out, seen = [], set()
    dirs = ["/usr/share/applications", "/usr/local/share/applications", os.path.join(HOME, ".local/share/applications"), "/var/lib/flatpak/exports/share/applications"]
    lang = (ENV.get("LANG") or "de").split("_")[0]
    for d in dirs:
        for f in sorted(glob.glob(os.path.join(d, "*.desktop"))):
            cp = configparser.RawConfigParser(strict=False, interpolation=None)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError):
                continue
            if e.get("Type", "Application") != "Application" or e.get("NoDisplay", "").lower() == "true" or e.get("Hidden", "").lower() == "true":
                continue
            name = e.get(f"Name[{lang}]") or e.get("Name") or ""
            did = os.path.basename(f)[:-8]
            if not name or did in seen:
                continue
            seen.add(did)
            ex = " ".join(x for x in (e.get("Exec") or "").split() if not x.startswith("%"))
            out.append({"name": name, "id": did, "exec": ex, "kategorie": (e.get("Categories") or "").split(";")[0]})
    return sorted(out, key=lambda a: a["name"].lower())


def ui() -> dict:
    """Aktives Fenster über AT-SPI lesen (wie UI Automation bei Windows). Ohne AT-SPI nur der Fenstertitel."""
    title = sh("xdotool getactivewindow getwindowname 2>/dev/null")
    els = []
    session_env()
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
    except (ImportError, ValueError):
        return {"fenster": title, "elemente": els}
    t0 = time.time()
    desk = Atspi.get_desktop(0)
    win = None
    for i in range(desk.get_child_count()):
        a = desk.get_child_at_index(i)
        if not a:
            continue
        for j in range(a.get_child_count()):
            w = a.get_child_at_index(j)
            try:
                if w and w.get_state_set().contains(Atspi.StateType.ACTIVE):
                    win = w
                    break
            except Exception:  # noqa: BLE001
                continue
        if win:
            break
    if not win:
        return {"fenster": title, "elemente": els}

    def walk(node, depth=0):
        if len(els) >= 400 or time.time() - t0 > 8 or depth > 40:
            return
        try:
            st = node.get_state_set()
            if not st.contains(Atspi.StateType.SHOWING):
                return
            name = node.get_name() or ""
            role = node.get_role_name() or ""
            if name:
                ext = node.get_extents(Atspi.CoordType.SCREEN)
                if ext.width > 0 and ext.height > 0:
                    val = ""
                    try:
                        tx = node.get_text_iface()
                        if tx:
                            val = tx.get_text(0, min(500, tx.get_character_count()))
                    except Exception:  # noqa: BLE001
                        pass
                    els.append({"n": name, "t": role, "x": int(ext.x + ext.width / 2), "y": int(ext.y + ext.height / 2), "v": val,
                                "on": st.contains(Atspi.StateType.ENABLED)})
            for k in range(min(node.get_child_count(), 300)):
                walk(node.get_child_at_index(k), depth + 1)
        except Exception:  # noqa: BLE001
            return
    walk(win)
    return {"fenster": title or (win.get_name() or ""), "elemente": els}


class H(BaseHTTPRequestHandler):
    server_version = "JarvisAgent"

    def log_message(self, *a):
        pass

    def send(self, code: int, obj) -> None:
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n > 0 else b""

    def ok(self) -> bool:
        t = token()
        if not t or not hmac.compare_digest(self.headers.get("X-Jarvis-Token", ""), t):
            self.send(403, {"fehler": "Schlüssel falsch"})
            return False
        return True

    def do_GET(self):
        if not self.ok():
            return
        p = urlparse(self.path).path
        try:
            if p == "/ping":
                self.send(200, {"ok": True, "version": AGENT_VERSION, "rechner": os.uname().nodename, "benutzer": os.environ.get("USER", "")})
            elif p == "/info":
                self.send(200, info())
            elif p == "/apps":
                self.send(200, apps())
            elif p == "/ui":
                self.send(200, ui())
            else:
                self.send(404, {"fehler": "unbekannt"})
        except Exception as exc:  # noqa: BLE001
            self.send(500, {"fehler": str(exc)[:300]})

    def do_POST(self):
        if not self.ok():
            return
        u = urlparse(self.path)
        try:
            if u.path == "/sh":
                d = json.loads(self.body() or b"{}")
                self.send(200, run(str(d.get("script") or ""), int(d.get("timeout") or 60)))
            elif u.path == "/upload":
                name = os.path.basename((parse_qs(u.query).get("name") or ["datei.bin"])[0]) or "datei.bin"
                dest = os.path.join(FILES, name)
                with open(dest, "wb") as f:
                    f.write(self.body())
                self.send(200, {"ok": True, "pfad": dest})
            elif u.path == "/update":
                data = self.body()
                compile(data, "agent.py", "exec")   # nur gültiges Python übernehmen
                tmp = os.path.join(DIR, "agent.py.tmp")
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, os.path.join(DIR, "agent.py"))
                self.send(200, {"ok": True})
                threading.Timer(0.5, lambda: os._exit(0)).start()   # systemd startet den neuen Agenten
            else:
                self.send(404, {"fehler": "unbekannt"})
        except Exception as exc:  # noqa: BLE001
            self.send(500, {"fehler": str(exc)[:300]})


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1]) if len(sys.argv) > 1 else PORT), H)
    srv.daemon_threads = True
    srv.serve_forever()
