"""Umzug von Jarvis auf einen anderen Server, Seite des ALTEN Servers. Nur Standardbibliothek.

Ablauf (die Gegenseite ist debian/umzug_holen.py, gestartet vom Installer debian/install-server.sh):
  1. HUD > Umzug (oder "Starte den Umzug") erzeugt einen Umzugscode, gilt 24 Stunden.
  2. Der neue Server holt damit alles Wichtige (Klasse Quelle), Jarvis läuft dabei normal weiter. Datenbanken fehlen noch.
  3. "schluss": start.sh stoppt alle Dienste und startet diese Datei als kleinen Ersatz-Server auf demselben Port. App und PC sehen
     "Jarvis zieht um", der neue Server holt den Rest (Datenbanken, was sich geändert hat).
  4. "fertig": Der alte Server prüft selbst, dass Jarvis auf dem neuen antwortet, und schreibt data/helfer.json (server/helfer.py).
     Kommt kein "fertig" (Abbruch, 20 Minuten Stille), startet hier das normale Jarvis wieder. Gelöscht wird nie etwas.

Aufruf durch start.sh: python -I jarvis_umzug.py schluss <port> <jarvis-ordner>   (Code 0 = umgezogen, sonst normal weiter)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import ssl
import stat
import sys
import threading
import time
from pathlib import Path

GILT = 24 * 3600
STILLE_MAX = 20 * 60          # Schlussphase: so lange ohne Anfrage vom neuen Server, dann normal weiter
PFAD = "/j/umzug/holen/"
KOPF = "x-jarvis-umzug"
STUECK = 1 << 20

# Was umzieht: (Name, Ordner oder Datei relativ zum Jarvis-Ordner). Programme (tools, openjarvis, Weltblick ...) holt der Installer neu.
TEILE = [("Sprachmodelle", "data/ollama"), ("Gedächtnis, Einstellungen und Dateien", "data"), ("Stimmen", "tts/voices"),
         ("Weltblick-Schlüssel", "weltblick/app/.env"), ("Weltblick-Zwischenspeicher", "weltblick/app/.gev-cache")]
# Bleibt hier: Protokolle, Merker des laufenden Servers, Zwischenspeicher. ctl = Aufträge an die simulierten PCs (debian/umzug-pcs.sh)
OHNE = {"data/logs", "data/ctl", "data/hud.pid", "data/hud.stop", "data/hud.pause", "data/hud.neustart", "data/hud.ausfall", "data/dienst.ausfall",
        "data/console.cmds", "data/console.work", "data/wartung.txt", "data/umzug.json", "data/umzug.req", "data/helfer.json", "data/helfer",
        "data/selfupdate.req", "data/selfupdate.done", "data/bausteine.json", "data/.cache/uv", "data/.cache/pip", "data/.npm/_cacache"}
_DB = re.compile(r"\.(?:db|sqlite3?)(?:-wal|-shm|-journal)?$", re.I)
# Einstellungen, die bisher in den AMP-Feldern standen (nicht in data/): wandern in /etc/jarvis/jarvis.env
ENV_NAMEN = ("JARVIS_HUD_PASSWORD", "JARVIS_PUBLIC_HOST", "JARVIS_MAX_FAILS", "JARVIS_LOCK_MINUTES", "JARVIS_MODEL", "JARVIS_AGENT",
             "OLLAMA_CONTEXT_LENGTH", "JARVIS_STT_MODEL", "JARVIS_NAME", "JARVIS_USER_TITLE", "JARVIS_LANGUAGE", "JARVIS_PERSONALITY",
             "JARVIS_SYSTEM_PROMPT", "JARVIS_VOICE", "JARVIS_SPEECH_SPEED", "OLLAMA_KEEP_ALIVE", "OLLAMA_NUM_PARALLEL", "JARVIS_SYNC_HISTORY",
             "JARVIS_LOG_LEVEL", "JARVIS_HUD_PORT")


def ist_db(p: str) -> bool:
    return bool(_DB.search(p))


def _schreiben(p: Path, d: dict) -> None:
    t = p.with_name(p.name + ".neu")
    fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(t, p)


def _lesen(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# ---------------- Umzugscode ----------------
def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def fingerabdruck(pem_datei: str) -> str:
    t = Path(pem_datei).read_text(encoding="ascii")
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(t[:t.index("-----END CERTIFICATE-----") + 25])).hexdigest()


def code_neu(data: Path, host: str, port: int, abdruecke: list[str], ziele: list[str] | None = None) -> str:
    """Neuer Umzugscode: Adresse, Fingerabdruck des Zertifikats und Einmal-Schlüssel in einem Text. Gespeichert wird nur der Hash.
    ziele: Dienste auf diesem Server ("127.0.0.1:8080" = AMP-Panel), die Jarvis auch nach dem Umzug braucht (Tunnel in server/helfer.py)."""
    k = secrets.token_urlsafe(32)
    _schreiben(data / "umzug.json", {"hash": _hash(k), "bis": time.time() + GILT, "seit": time.time(), "stand": "wartet", "ziele": ziele or []})
    roh = json.dumps({"h": host, "p": port, "k": k, "f": abdruecke}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(roh).decode().rstrip("=")


def code_ok(data: Path, k: str) -> bool:
    d = _lesen(data / "umzug.json")
    return bool(k and d.get("hash") and time.time() < float(d.get("bis") or 0) and hmac.compare_digest(d["hash"], _hash(k)))


def stand(data: Path) -> dict:
    d = _lesen(data / "umzug.json")
    d.pop("hash", None)
    if d and d.get("stand") != "fertig" and time.time() > float(d.get("bis") or 0):
        return {}
    return d


def merken(data: Path, **neu) -> None:
    p = data / "umzug.json"
    d = _lesen(p)
    if d:
        _schreiben(p, {**d, **neu})


def beenden(data: Path) -> None:
    (data / "umzug.json").unlink(missing_ok=True)
    (data / "umzug.req").unlink(missing_ok=True)


# ---------------- Dateien ----------------
class Quelle:
    def __init__(self, wurzel):
        self.R = Path(wurzel).resolve()
        self.unlesbar: list[str] = []

    def _gehen(self, rel: str):
        """(Pfad, stat) für alles unter rel, ohne Verweisen zu folgen."""
        if rel in OHNE:
            return
        p = self.R / rel
        try:
            st = os.lstat(p)
        except OSError:
            return
        yield rel, st
        if not stat.S_ISDIR(st.st_mode):
            return
        try:
            with os.scandir(p) as it:
                namen = sorted(e.name for e in it)
        except OSError:
            self.unlesbar.append(rel)
            return
        for n in namen:
            yield from self._gehen(f"{rel}/{n}")

    def liste(self):
        """Jede Datei als [Pfad, Art, Größe, mtime_ns, Rechte, Ziel]. Art: d Ordner, f Datei, l Verweis. Ziel nur bei Verweisen."""
        self.unlesbar = []
        gesehen: set[str] = set()
        for _, rel in TEILE:
            for p, st in self._gehen(rel):
                if p in gesehen:
                    continue
                gesehen.add(p)
                m = st.st_mode
                try:
                    p.encode("utf-8")
                except UnicodeEncodeError:   # kaputter Dateiname: nicht übertragbar
                    self.unlesbar.append(p.encode("utf-8", "replace").decode())
                    continue
                if stat.S_ISDIR(m):
                    yield [p, "d", 0, 0, stat.S_IMODE(m), ""]
                elif stat.S_ISLNK(m):
                    yield [p, "l", 0, 0, 0, os.readlink(self.R / p)]
                elif stat.S_ISREG(m):
                    if not os.access(self.R / p, os.R_OK):
                        self.unlesbar.append(p)
                        continue
                    yield [p, "f", st.st_size, st.st_mtime_ns, stat.S_IMODE(m), ""]

    def platz(self) -> dict:
        """Wie viel zieht um, was belegt am meisten, was wird neu installiert."""
        teile = {n: 0 for n, _ in TEILE}
        ordner: dict[str, int] = {}
        anzahl = 0
        for p, art, g, *_ in self.liste():
            if art != "f":
                continue
            anzahl += 1
            for n, rel in TEILE:
                if p == rel or p.startswith(rel + "/"):
                    teile[n] += g
                    break
            if p.startswith("data/") and not p.startswith("data/ollama/"):
                o = p.split("/")[1] if p.count("/") > 1 else "einzelne Dateien"
                ordner[o] = ordner.get(o, 0) + g
        neu = 0
        for o in ("tools", "openjarvis", "tts/.venv", "weltblick", "scan3d", "slicer", "crucible", "ruflo", "ecc", "spiele", "blender", "app"):
            for _, st in self._gehen(o):
                neu += st.st_size if stat.S_ISREG(st.st_mode) else 0
        gesamt = sum(teile.values())
        return {"teile": [{"name": n, "bytes": b} for n, b in teile.items() if b], "dateien": anzahl, "bytes": gesamt, "programme": neu,
                "ordner": [{"name": n, "bytes": b} for n, b in sorted(ordner.items(), key=lambda x: -x[1])[:8]],
                "bedarf": gesamt + neu, "unlesbar": self.unlesbar[:50], "t": time.time()}

    def pfad(self, rel: str) -> Path | None:
        """Nur Dateien, die auch in der Liste stehen dürfen. Kein .., keine Verweise nach draußen."""
        rel = str(rel or "")
        teile = rel.split("/")
        if not rel or "\0" in rel or any(t in ("", ".", "..") for t in teile):
            return None
        if not any(rel == r or rel.startswith(r + "/") for _, r in TEILE):
            return None
        if any("/".join(teile[:i]) in OHNE for i in range(1, len(teile) + 1)):
            return None
        p = self.R / rel
        try:
            if p.resolve() != p or not p.is_file():
                return None
        except OSError:
            return None
        return p

    def oeffnen(self, rel: str, groesse: int, mtime: int):
        """Offene Datei, wenn sie noch genau so ist wie in der Liste, sonst None."""
        p = self.pfad(rel)
        if not p:
            return None
        try:
            f = open(p, "rb")
        except OSError:
            return None
        st = os.fstat(f.fileno())
        if st.st_size != groesse or st.st_mtime_ns != mtime:
            f.close()
            return None
        return f

    def stuecke(self, f, ab: int, bis: int):
        with f:
            f.seek(ab)
            rest = bis - ab
            while rest > 0:
                b = f.read(min(STUECK, rest))
                if not b:   # inzwischen gekürzt: Der neue Server merkt die fehlenden Bytes und holt die Datei später noch einmal
                    return
                rest -= len(b)
                yield b

    def paket(self, wunsch: list):
        """Viele kleine Dateien am Stück: je Datei 1 Zeile JSON [Pfad, Größe oder -1], dann der Inhalt."""
        for w in wunsch[:2000]:
            rel, g, m = str(w[0]), int(w[1]), int(w[2])
            f = self.oeffnen(rel, g, m)
            daten = b""
            if f:
                with f:
                    daten = f.read(g)
            ok = bool(f) and len(daten) == g
            yield json.dumps([rel, g if ok else -1], ensure_ascii=False).encode() + b"\n" + (daten if ok else b"")


def zeitzone() -> str:
    z = os.environ.get("TZ", "").lstrip(":")
    if not z:
        try:
            z = os.path.realpath("/etc/localtime").partition("/zoneinfo/")[2] or Path("/etc/timezone").read_text().strip()
        except OSError:
            z = ""
    return z if re.fullmatch(r"[A-Za-z]+(?:/[A-Za-z0-9_+-]+)+", z) else ""


def info(R: Path, phase: str, version: str = "") -> dict:
    return {"jarvis_umzug": 1, "phase": phase, "version": version, "ordner": str(R), "zeitzone": zeitzone(), "ziele": stand(R / "data").get("ziele") or [],
            "env": {k: os.environ[k] for k in ENV_NAMEN if os.environ.get(k) and not os.environ[k].startswith("{{")}}


def jarvis_antwortet(host: str, port: int, abdruecke: list[str], sek: float = 10.0) -> str:
    """Leer = dort antwortet Jarvis mit einem unserer Zertifikate, sonst der Grund."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE   # geprüft wird der Fingerabdruck
    try:
        with socket.create_connection((host, port), sek) as s, ctx.wrap_socket(s) as t:
            fp = hashlib.sha256(t.getpeercert(True) or b"").hexdigest()
            if fp not in abdruecke:
                return "Dort antwortet ein anderes Zertifikat."
            t.sendall(f"GET /login HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
            kopf = t.recv(200)
    except OSError as exc:
        return f"{host}:{port} ist vom alten Server aus nicht erreichbar ({type(exc).__name__})."
    m = re.match(rb"HTTP/1\.\d (\d+)", kopf)
    if not m or int(m[1]) >= 500:
        return "Jarvis antwortet dort noch nicht richtig."
    return ""


def eigene_abdruecke() -> list[str]:
    out = []
    for k in ("JARVIS_HUD_FALLBACK_CERT", "JARVIS_HUD_CERT"):
        try:
            fp = fingerabdruck(os.environ.get(k) or "-")
        except (OSError, ValueError):
            continue
        if fp not in out:
            out.append(fp)
    return out


# ---------------- Schlussphase: kleiner Ersatz-Server ----------------
SEITE = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="15"><title>Jarvis zieht um</title>
<style>body{background:#05080d;color:#cfe8f5;font:16px system-ui,sans-serif;display:grid;place-items:center;height:100vh;margin:0}
div{text-align:center;max-width:30em;padding:1em}h1{color:#a78bfa;font-size:1.3em}</style></head>
<body><div><h1>Jarvis zieht um</h1><p>Jarvis zieht gerade auf den neuen Server und ist gleich wieder da.</p></div></body></html>"""


def schluss(port: int, R: Path, stille: float = STILLE_MAX) -> int:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    data, q = R / "data", Quelle(R)
    ende = threading.Event()
    z = {"code": 1, "puls": time.time(), "seit": time.time(), "offen": 0}

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 120

        def log_message(self, *a) -> None:
            pass

        def _raus(self, code: int, body: bytes, typ: str = "application/json", **kopf) -> None:
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in kopf.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, d: dict, code: int = 200) -> None:
            self._raus(code, json.dumps(d, ensure_ascii=False).encode())

        def _strom(self, stuecke, laenge: int | None = None, code: int = 200) -> None:
            """Mit Länge oder bis zum Ende der Verbindung."""
            self.send_response(code)
            self.send_header("Content-Type", "application/octet-stream")
            if laenge is not None:
                self.send_header("Content-Length", str(laenge))
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            for b in stuecke:
                self.wfile.write(b)
                z["puls"] = time.time()

        def _body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n) if 0 < n < 16_000_000 else b""

        def _alle(self) -> None:
            from urllib.parse import parse_qs, urlsplit
            u = urlsplit(self.path)
            if not u.path.startswith(PFAD) or not code_ok(data, self.headers.get(KOPF) or ""):
                if self.command in ("POST", "PUT"):
                    self.close_connection = True
                if u.path in ("/", "/login") and "json" not in (self.headers.get("Accept") or ""):
                    return self._raus(503, SEITE.encode(), "text/html; charset=utf-8", Retry_After="15", X_Jarvis_Wartung="umzug")
                return self._raus(503, json.dumps({"jarvis_wartung": True, "grund": "umzug", "seit": int(z["seit"]), "dauer": int(time.time() - z["seit"]),
                                                   "schritt": "", "text": "Jarvis zieht gerade auf den neuen Server um und ist gleich wieder da."},
                                                  ensure_ascii=False).encode(), Retry_After="15", X_Jarvis_Wartung="umzug")
            z["puls"] = time.time()
            was, p = u.path[len(PFAD):], {k: v[0] for k, v in parse_qs(u.query).items()}
            if was == "info":
                return self._json(info(R, "schluss"))
            if was == "platz":
                return self._json(q.platz())
            if was == "liste":
                return self._strom(json.dumps(e, ensure_ascii=False).encode() + b"\n" for e in _mit_ende(q))
            if was == "datei":
                f = q.oeffnen(p.get("p", ""), int(p.get("s", -1)), int(p.get("m", -1)))
                if not f:
                    return self._json({"fehler": "Datei hat sich geändert"}, 409)
                ab = max(0, int(p.get("ab", 0)))
                return self._strom(q.stuecke(f, ab, int(p["s"])), max(0, int(p["s"]) - ab))
            if was == "paket" and self.command == "POST":
                return self._strom(q.paket(json.loads(self._body())))
            if was == "schluss":
                return self._json({"ok": True, "phase": "schluss"})
            if was == "abbruch":
                self._json({"ok": True})
                z["code"] = 1
                return ende.set()
            if was == "fertig" and self.command == "POST":
                b = json.loads(self._body())
                host, zp, key = str(b.get("host") or ""), int(b.get("port") or 0), str(b.get("schluessel") or "")
                if not 0 < zp < 65536 or not re.fullmatch(r"[0-9A-Za-z.:-]{0,253}", host) or not re.fullmatch(r"[\w-]{20,100}", key):
                    return self._json({"fehler": "Angaben des neuen Servers fehlen."}, 400)
                grund = "Adresse fehlt."
                for host in dict.fromkeys(h for h in (host, self.client_address[0]) if h):   # sonst die Adresse, von der er anruft
                    if not (grund := jarvis_antwortet(host, zp, eigene_abdruecke())):
                        break
                if grund:
                    return self._json({"fehler": grund}, 409)
                _schreiben(data / "helfer.json", {"host": host, "port": zp, "schluessel": key, "ziele": stand(data).get("ziele") or [], "seit": time.time()})
                merken(data, stand="fertig", neu=f"{host}:{zp}", hash="", bis=0)
                self._json({"ok": True, "host": host})
                z["code"] = 0
                return ende.set()
            return self._json({"fehler": "Unbekannt"}, 404)

        def _sicher(self) -> None:
            z["offen"] += 1
            try:
                self._alle()
            except (ValueError, KeyError, TypeError, IndexError):
                self._json({"fehler": "Ungültige Anfrage"}, 400)
            except (OSError, ssl.SSLError):   # Verbindung weg
                self.close_connection = True
            finally:
                z["offen"] -= 1

        do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _sicher

    ThreadingHTTPServer.allow_reuse_address = True
    ThreadingHTTPServer.request_queue_size = 64
    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    srv.daemon_threads = True
    cert, key = os.environ.get("JARVIS_HUD_CERT", ""), os.environ.get("JARVIS_HUD_KEY", "")
    if cert and key:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        fb, fbk = os.environ.get("JARVIS_HUD_FALLBACK_CERT", ""), os.environ.get("JARVIS_HUD_FALLBACK_KEY", "")
        namen = {n.strip().lower() for n in os.environ.get("JARVIS_HUD_CERT_NAMES", "").split(",") if n.strip()}
        if fb and fbk and namen:
            alt = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            alt.load_cert_chain(fb, fbk)

            def wahl(sock, name, _c):
                if not name or name.lower() not in namen:
                    sock.context = alt
            ctx.sni_callback = wahl
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
    merken(data, stand="schluss")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    while not ende.wait(2):
        if time.time() - z["puls"] > stille:
            print("[Umzug] Der neue Server meldet sich nicht mehr. Jarvis startet hier wieder normal.", flush=True)
            break
    time.sleep(1)   # letzte Antwort noch rauslassen
    srv.shutdown()
    srv.server_close()
    if z["code"]:
        merken(data, stand="abgebrochen")
    return z["code"]


def _mit_ende(q: Quelle):
    """Liste und als letzte Zeile {"ende": Anzahl, "unlesbar": [...]}: so fällt eine abgerissene Verbindung auf."""
    n = 0
    for e in q.liste():
        n += 1
        yield e
    yield {"ende": n, "unlesbar": q.unlesbar[:200]}


if __name__ == "__main__":
    if sys.argv[1:2] == ["schluss"]:
        sys.exit(schluss(int(sys.argv[2]), Path(sys.argv[3]), float(os.environ.get("JARVIS_UMZUG_STILLE", STILLE_MAX))))
    sys.exit(2)
