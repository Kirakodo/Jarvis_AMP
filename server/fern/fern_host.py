#!/usr/bin/env python3
"""Jarvis-Fernsteuerung: dieses Gerät (Raspberry Pi, Linux-PC) im Jarvis-Netz fernsteuerbar machen.

Läuft in der grafischen Sitzung (X11 oder Wayland), meldet sich beim eigenen Jarvis-Server und wartet. Sobald im
Jarvis-HUD (Handy oder PC) jemand "Fernsteuerung" für dieses Gerät öffnet, schickt es Bilder und führt Maus/Tastatur aus.
Kein Extra-Code pro Sitzung: Zugang nur über den Jarvis-Server mit dem HUD-Passwort.

Einstellungen in ~/.config/jarvis-fern.json (legt install-pi.sh an):
  {"url": "https://<server>:<port>", "passwort": "...", "fingerprint": "<SHA-256 aus der AMP-Konsole, leer bei echtem Zertifikat>",
   "name": "Raspberry Pi"}

Bild:    X11: Pillow (ImageGrab) | Wayland: grim
Eingabe: X11: xdotool            | Wayland: ydotool (Maus+Tasten) oder wtype (nur Tasten)
Nur Standardbibliothek + Pillow (optional).
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import platform
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CONF = Path(os.environ.get("JARVIS_FERN_CONF", Path.home() / ".config" / "jarvis-fern.json"))
PEM = CONF.with_suffix(".pem")


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def load_conf() -> dict:
    try:
        c = json.loads(CONF.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sys.exit(f"Einstellungen fehlen: {CONF} (install-pi.sh ausführen)")
    if not c.get("url") or not c.get("passwort"):
        sys.exit(f"In {CONF} fehlen url oder passwort")
    if not c.get("id"):
        c["id"] = ("pi-" if "raspberry" in model().lower() else "lx-") + secrets.token_hex(6)
        CONF.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")
    return c


def model() -> str:
    try:
        return Path("/proc/device-tree/model").read_text(errors="ignore").strip("\x00 \n")
    except OSError:
        return ""


def ssl_ctx(c: dict):
    fp = str(c.get("fingerprint") or "").replace(":", "").strip().lower()
    if not fp:
        return ssl.create_default_context()
    u = urllib.parse.urlsplit(c["url"])
    if not PEM.exists():
        got = ssl.get_server_certificate((u.hostname, u.port or 443), timeout=10)
        if hashlib.sha256(ssl.PEM_cert_to_DER_cert(got)).hexdigest() != fp:
            sys.exit("Server-Zertifikat passt nicht zum Fingerabdruck - Abbruch.")
        PEM.write_text(got, encoding="ascii")
    ctx = ssl.create_default_context(cafile=str(PEM))
    ctx.check_hostname = False
    return ctx


class Api:
    def __init__(self, c: dict):
        self.base = c["url"].rstrip("/")
        self.ctx = ssl_ctx(c)
        self.h = {"Authorization": "Basic " + base64.b64encode(f"jarvis:{c['passwort']}".encode()).decode(),
                  "User-Agent": "Jarvis-Fernsteuerung"}

    def call(self, method: str, path: str, params: dict | None = None, body: bytes | None = None, ctype: str = "application/json",
             timeout: float = 40) -> dict:
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, data=body, method=method, headers={**self.h, **({"Content-Type": ctype} if body is not None else {})})
        with urllib.request.urlopen(req, timeout=timeout, context=self.ctx) as r:
            return json.loads(r.read() or b"{}")

    def raw(self, path: str, timeout: float = 60) -> bytes:
        req = urllib.request.Request(self.base + path, headers=self.h)
        with urllib.request.urlopen(req, timeout=timeout, context=self.ctx) as r:
            return r.read()


# ---------- Bildschirm ----------
WAYLAND = bool(os.environ.get("WAYLAND_DISPLAY"))


def monitors() -> list[dict]:
    out = []
    if WAYLAND and shutil.which("wlr-randr"):
        try:
            for o in json.loads(subprocess.run(["wlr-randr", "--json"], capture_output=True, timeout=5).stdout or b"[]"):
                if not o.get("enabled", True):
                    continue
                mode = next((m for m in o.get("modes", []) if m.get("current")), {})
                pos = o.get("position") or {}
                out.append({"x": pos.get("x", 0), "y": pos.get("y", 0), "w": mode.get("width", 0), "h": mode.get("height", 0),
                            "name": o.get("name", ""), "primary": not out})
        except (OSError, ValueError, subprocess.SubprocessError):
            out = []
    elif not WAYLAND and shutil.which("xrandr"):
        try:
            txt = subprocess.run(["xrandr", "--listmonitors"], capture_output=True, timeout=5, text=True).stdout
            for m in re.finditer(r"^\s*\d+:\s+\+?(\*?)(\S+)\s+(\d+)/\d+x(\d+)/\d+\+(\d+)\+(\d+)", txt, re.M):
                out.append({"x": int(m.group(5)), "y": int(m.group(6)), "w": int(m.group(3)), "h": int(m.group(4)),
                            "name": m.group(2), "primary": bool(m.group(1))})
        except (OSError, subprocess.SubprocessError):
            out = []
    if not out:
        w, h = 1920, 1080
        try:
            from PIL import ImageGrab
            im = ImageGrab.grab()
            w, h = im.size
        except Exception:  # noqa: BLE001
            pass
        out = [{"x": 0, "y": 0, "w": w, "h": h, "name": "", "primary": True}]
    if not any(m["primary"] for m in out):
        out[0]["primary"] = True
    out.sort(key=lambda m: (not m["primary"], m["x"], m["y"]))
    for i, m in enumerate(out):
        m["i"] = i
    return out


def rect(mons: list[dict], mon: int):
    if mon < 0:
        x0, y0 = min(m["x"] for m in mons), min(m["y"] for m in mons)
        return x0, y0, max(m["x"] + m["w"] for m in mons) - x0, max(m["y"] + m["h"] for m in mons) - y0, ""
    m = next((m for m in mons if m["i"] == mon), mons[0])
    return m["x"], m["y"], m["w"], m["h"], m.get("name", "")


def pointer():
    if WAYLAND or not shutil.which("xdotool"):
        return None
    try:
        t = subprocess.run(["xdotool", "getmouselocation"], capture_output=True, timeout=2, text=True).stdout
        m = re.search(r"x:(\d+) y:(\d+)", t)
        return (int(m.group(1)), int(m.group(2))) if m else None
    except (OSError, subprocess.SubprocessError):
        return None


def grab(r, want_w: int, q: int, last: list) -> tuple[bytes, bool]:
    x, y, w, h, name = r
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if WAYLAND:
        cmd = ["grim", "-t", "jpeg", "-q", str(q)] + (["-o", name] if name else []) + ["-"]
        raw = subprocess.run(cmd, capture_output=True, timeout=10).stdout
        if not raw:
            raise RuntimeError("grim lieferte kein Bild")
        if Image is None:
            hsh = hashlib.md5(raw).digest()
            if last and last[0] == hsh:
                return b"", True
            last[:] = [hsh]
            return raw, False
        im = Image.open(io.BytesIO(raw)).convert("RGB")
    else:
        from PIL import ImageGrab
        im = ImageGrab.grab(bbox=(x, y, x + w, y + h)).convert("RGB")
    cur = pointer()
    if cur and x <= cur[0] < x + w and y <= cur[1] < y + h:   # Mauszeiger einzeichnen (fehlt sonst im Bild)
        from PIL import ImageDraw
        cx, cy, k = cur[0] - x, cur[1] - y, max(1, round(w / 1600))
        ImageDraw.Draw(im).polygon([(cx, cy), (cx, cy + 17 * k), (cx + 4 * k, cy + 13 * k), (cx + 7 * k, cy + 20 * k), (cx + 10 * k, cy + 19 * k),
                                    (cx + 7 * k, cy + 12 * k), (cx + 12 * k, cy + 12 * k)], fill=(255, 255, 255), outline=(0, 0, 0))
    if im.width > want_w:
        im = im.resize((want_w, max(1, round(im.height * want_w / im.width))), Image.BILINEAR)
    hsh = hashlib.md5(im.tobytes()).digest()
    if last and last[0] == hsh:
        return b"", True
    last[:] = [hsh]
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=q)
    return buf.getvalue(), False


# ---------- Eingaben ----------
XK = {"Enter": "Return", "Escape": "Escape", "Backspace": "BackSpace", "Delete": "Delete", "Tab": "Tab", "ArrowLeft": "Left",
      "ArrowRight": "Right", "ArrowUp": "Up", "ArrowDown": "Down", "Home": "Home", "End": "End", "PageUp": "Prior", "PageDown": "Next",
      "Meta": "super", " ": "space", "Insert": "Insert"}
NAMES = {"strg": "ctrl", "ctrl": "ctrl", "alt": "alt", "shift": "shift", "umschalt": "shift", "win": "super", "windows": "super",
         "entf": "Delete", "esc": "Escape", "tab": "Tab", "enter": "Return", "leer": "space", "links": "Left", "rechts": "Right",
         "hoch": "Up", "runter": "Down"}
# ydotool: Linux-Tastencodes (input-event-codes.h)
YK = {"ctrl": 29, "alt": 56, "shift": 42, "super": 125, "Return": 28, "Escape": 1, "BackSpace": 14, "Delete": 111, "Tab": 15, "Left": 105,
      "Right": 106, "Up": 103, "Down": 108, "Home": 102, "End": 107, "Prior": 104, "Next": 109, "space": 57, "Insert": 110}


class Input:
    def __init__(self):
        self.xdo, self.ydo, self.wtype = shutil.which("xdotool"), shutil.which("ydotool"), shutil.which("wtype")
        self.btn = 0

    def ok(self) -> str:
        if WAYLAND:
            return "" if self.ydo else ("nur Tastatur (ydotool fehlt)" if self.wtype else "ydotool fehlt (nur Bild)")
        return "" if self.xdo else "xdotool fehlt (nur Bild)"

    def run(self, *a):
        try:
            subprocess.run([str(x) for x in a], capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            log(f"Eingabe: {exc}")

    def move(self, x, y):
        if WAYLAND and self.ydo:
            self.run(self.ydo, "mousemove", "--absolute", "-x", int(x), "-y", int(y))
        elif self.xdo:
            self.run(self.xdo, "mousemove", int(x), int(y))

    def buttons(self, b):
        for bit, xn, yc in ((1, 1, 0x00), (2, 3, 0x01), (4, 2, 0x02)):
            if (b & bit) == (self.btn & bit):
                continue
            down = bool(b & bit)
            if WAYLAND and self.ydo:
                self.run(self.ydo, "click", hex((0x40 if down else 0x80) | yc))
            elif self.xdo:
                self.run(self.xdo, "mousedown" if down else "mouseup", xn)
        self.btn = b

    def wheel(self, v, horiz=False):
        if WAYLAND and self.ydo:
            self.run(self.ydo, "mousemove", "--wheel", "-x", int(v) if horiz else 0, "-y", 0 if horiz else int(v))
        elif self.xdo:
            n = (6 if v > 0 else 7) if horiz else (4 if v > 0 else 5)
            self.run(self.xdo, "click", "--repeat", min(10, abs(int(v)) or 1), n)

    def text(self, s):
        if WAYLAND:
            if self.wtype:
                self.run(self.wtype, "--", s)
            elif self.ydo:
                self.run(self.ydo, "type", "--", s)
        elif self.xdo:
            self.run(self.xdo, "type", "--delay", "8", "--", s)

    def keys(self, names: list[str]):
        if WAYLAND and self.ydo and all(n in YK or len(n) == 1 for n in names):
            codes = [YK.get(n) or YK.get(n.lower()) for n in names]
            if all(codes):
                self.run(self.ydo, "key", *[f"{c}:1" for c in codes], *[f"{c}:0" for c in reversed(codes)])
                return
        if WAYLAND and self.wtype:
            a = []
            for n in names[:-1]:
                a += ["-M", {"super": "logo"}.get(n, n)]
            last = names[-1]
            a += (["-k", last] if len(last) > 1 else [last])
            for n in reversed(names[:-1]):
                a += ["-m", {"super": "logo"}.get(n, n)]
            self.run(self.wtype, *a)
        elif self.xdo:
            self.run(self.xdo, "key", "+".join(names))

    def key(self, e: dict):
        key = str(e.get("key", ""))
        mods = [n for on, n in ((e.get("c"), "ctrl"), (e.get("a"), "alt"), (e.get("s"), "shift"), (e.get("m"), "super")) if on]
        if len(key) == 1 and not (set(mods) - {"shift"}):
            self.text(key)
            return
        xk = XK.get(key) or (key if re.fullmatch(r"F\d{1,2}", key) else key.lower() if len(key) == 1 else "")
        if xk and key not in ("Control", "Alt", "Shift"):
            self.keys([*mods, xk])

    def combo(self, txt: str):
        parts = [p for p in re.split(r"[\s+]+", txt.lower().replace("ü", "ue").replace("ö", "oe")) if p]
        self.keys([NAMES.get(p, p) for p in parts])


def session(api: Api, sid: str, mon: int, want_w: int, q: int) -> None:
    st = {"mon": mon, "w": want_w, "q": q, "stop": False, "kick": threading.Event()}
    mons = monitors()
    inp = Input()

    def do(e):
        t = e.get("t")
        if t == "mon":
            st["mon"] = int(e.get("mon", 0))
        else:
            x0, y0, *_ = rect(mons, st["mon"])
            if t in ("m", "w") and "x" in e:
                inp.move(x0 + int(e.get("x", 0)), y0 + int(e.get("y", 0)))
            if t == "m":
                inp.buttons(int(e.get("b", 0)))
            elif t == "w":
                if e.get("v"):
                    inp.wheel(int(e["v"]))
                if e.get("h"):
                    inp.wheel(int(e["h"]), True)
            elif t == "key":
                inp.key(e)
            elif t == "text":
                inp.text(str(e.get("s", "")))
            elif t == "combo":
                inp.combo(str(e.get("k", "")))
        st["kick"].set()

    def inputs():
        fails = 0
        while not st["stop"]:
            try:
                d = api.call("GET", "/j/fern/host/input", {"sid": sid}, timeout=30)
                fails = 0
            except Exception:  # noqa: BLE001
                fails += 1
                if fails > 5:
                    st["stop"] = True
                time.sleep(1)
                continue
            for e in d.get("ev") or []:
                try:
                    do(e)
                except Exception as exc:  # noqa: BLE001
                    log(f"Eingabe {e.get('t')}: {exc}")
            if d.get("stop"):
                st["stop"] = True
    threading.Thread(target=inputs, daemon=True).start()
    last, fails, sent = [], 0, ""
    try:
        while not st["stop"]:
            t0 = time.time()
            r = rect(mons, st["mon"])
            try:
                raw, same = grab(r, st["w"], st["q"], last)
            except Exception as exc:  # noqa: BLE001
                raw, same = b"", True
                log(f"Bild: {exc}")
                time.sleep(1)
            mj = json.dumps(mons)
            p = {"sid": sid, "w": r[2], "h": r[3], "mon": st["mon"], "same": int(same)}
            if mj != sent:
                p["mons"], sent = mj, mj
            try:
                d = api.call("POST", "/j/fern/host/frame", p, raw, "image/jpeg", timeout=30)
                fails = 0
            except Exception:  # noqa: BLE001
                fails += 1
                if fails > 5:
                    break
                time.sleep(1)
                continue
            if d.get("stop"):
                break
            if int(d.get("mon", st["mon"])) != st["mon"]:
                st["mon"] = int(d["mon"])
                last.clear()
            if d.get("w") and int(d["w"]) != st["w"]:
                st["w"] = int(d["w"])
                last.clear()
            st["q"] = int(d.get("q") or st["q"])
            if same:
                st["kick"].wait(0.3)
                st["kick"].clear()
            elif time.time() - t0 < 0.08:
                time.sleep(0.08 - (time.time() - t0))
    finally:
        st["stop"] = True


# ---------- Gerätediagnose: Jarvis prüft dieses Gerät (SMART, Temperatur/Unterspannung, Bootloader, Updates …) ----------
DIAG_DIR = CONF.parent / "jarvis-diag"
_diag = {"mod": None, "t": 0.0}


def diag_module(api: Api):
    """Prüf-Modul vom Jarvis-Server holen (stündlich neu) und laden."""
    f = DIAG_DIR / "jarvis_diag.py"
    if _diag["mod"] is None or time.time() - _diag["t"] > 3600:
        try:
            code = api.raw("/j/diag/engine")
            if code and b"def handle(" in code:
                DIAG_DIR.mkdir(parents=True, exist_ok=True)
                if not f.exists() or f.read_bytes() != code:
                    f.write_bytes(code)
                    _diag["mod"] = None
        except Exception as exc:  # noqa: BLE001
            log(f"Diagnose-Modul nicht geladen: {exc}")
        _diag["t"] = time.time()
    if _diag["mod"] is None and f.exists():
        import importlib.util  # noqa: PLC0415
        spec = importlib.util.spec_from_file_location("jarvis_diag", f)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _diag["mod"] = m
    return _diag["mod"]


def diag_loop(c: dict, name: str, art: str) -> None:
    """Holt Diagnose-Aufträge vom Server ab (Long-Poll) und schickt die Ergebnisse zurück."""
    api = Api(c)
    time.sleep(5)
    try:
        m = diag_module(api)
        if m:
            r = m.resume_after_boot()  # Reparatur-Plan nach einem Neustart fortsetzen
            if r:
                log(f"Diagnose nach Neustart fortgesetzt: {r.get('meldung') or ''}")
    except Exception as exc:  # noqa: BLE001
        log(f"Diagnose fortsetzen: {exc}")
    while True:
        try:
            job = api.call("GET", "/j/diag/host/poll", {"id": c["id"], "name": name, "art": art, "os": f"{platform.system()} {platform.release()}"}, timeout=40)
            if not job.get("jid"):
                continue
            m = diag_module(api)
            if not m:
                res = {"fehler": "Diagnose-Modul fehlt auf diesem Gerät"}
            else:
                args = dict(job.get("args") or {}, lokal_oeffnen=False)
                res = m.handle(args)
            api.call("POST", "/j/diag/host/result", body=json.dumps({"jid": job["jid"], "result": res}).encode(), timeout=60)
        except urllib.error.HTTPError as exc:
            time.sleep(300 if exc.code == 404 else 30)  # Server ohne Diagnose: selten fragen
        except Exception as exc:  # noqa: BLE001
            log(f"Diagnose: {exc}")
            time.sleep(15)


def main() -> None:
    c = load_conf()
    api = Api(c)
    pi = "raspberry" in model().lower()
    name = c.get("name") or (model() or socket.gethostname())
    threading.Thread(target=diag_loop, args=(c, name, "pi" if pi else "linux"), daemon=True).start()
    log(f"Jarvis-Fernsteuerung für {name} ({'Wayland' if WAYLAND else 'X11'}) an {api.base}")
    while True:
        try:
            inp = Input()
            hint = inp.ok() or ("grim fehlt" if WAYLAND and not shutil.which("grim") else "")
            d = api.call("POST", "/j/fern/host/hello", body=json.dumps({
                "id": c["id"], "name": name, "art": "pi" if pi else "linux", "os": f"{platform.system()} {platform.release()}",
                "mons": monitors(), "ver": "1", "hinweis": hint}).encode())
            if d.get("sid"):
                log(f"Fernsteuerung aktiv (von {d.get('von', '?')})")
                session(api, d["sid"], int(d.get("mon", 0)), int(d.get("w", 1600)), int(d.get("q", 60)))
                log("Fernsteuerung beendet")
        except urllib.error.HTTPError as exc:
            log(f"Server: HTTP {exc.code}" + (" (Passwort falsch?)" if exc.code == 401 else ""))
            time.sleep(60 if exc.code in (401, 404) else 10)
        except Exception as exc:  # noqa: BLE001
            log(f"Server nicht erreichbar: {exc}")
            time.sleep(10)


if __name__ == "__main__":
    main()
