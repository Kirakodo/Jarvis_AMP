"""Kleiner Ersatz fuer das HUD, solange Jarvis sich selbst aktualisiert (start.sh, Selbst-Update).

Sonst ist der Port in der Zeit einfach zu, und App/PC zeigen nur "Keine Verbindung zum Jarvis-Server".
So sehen sie: Jarvis aktualisiert sich gerade (Schritt, seit wann) und kommt gleich wieder.
Antwortet auf alles mit HTTP 503 und JSON {"jarvis_wartung": true, ...}; "/" zeigt eine kleine Seite.
Gibt nichts Geheimes preis, daher ohne Passwort. Nur Standardbibliothek.

Aufruf: python wartung.py <port> <datenordner>   (Zertifikat aus JARVIS_HUD_CERT/KEY, sonst HTTP)
"""
from __future__ import annotations

import json
import os
import ssl
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
DATA = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("data")
GRUND = os.environ.get("JARVIS_WARTUNG_GRUND", "update")
SEIT = time.time()


def info() -> dict:
    try:
        schritt = (DATA / "wartung.txt").read_text(encoding="utf-8").strip()[:200]
    except OSError:
        schritt = ""
    return {"jarvis_wartung": True, "grund": GRUND, "seit": int(SEIT), "dauer": int(time.time() - SEIT), "schritt": schritt,
            "text": "Jarvis aktualisiert sich gerade und ist gleich wieder da." + (f" ({schritt})" if schritt else "")}


SEITE = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="15"><title>Jarvis aktualisiert sich</title>
<style>body{background:#05080d;color:#cfe8f5;font:16px system-ui,sans-serif;display:grid;place-items:center;height:100vh;margin:0}
div{text-align:center;max-width:30em;padding:1em}h1{color:#a78bfa;font-size:1.3em}small{color:#7d93a8}</style></head>
<body><div><h1>Jarvis aktualisiert sich</h1><p>%s</p><small>Seit %s. Diese Seite lädt alle 15 Sekunden neu.</small></div></body></html>"""


class H(BaseHTTPRequestHandler):
    def _send(self) -> None:
        i = info()
        if self.path.split("?")[0] in ("/", "/login") and "json" not in (self.headers.get("Accept") or ""):
            m, s = divmod(i["dauer"], 60)
            body = (SEITE % (i["text"], f"{m}:{s:02d} min")).encode()
            ctype = "text/html; charset=utf-8"
        else:
            body, ctype = json.dumps(i, ensure_ascii=False).encode(), "application/json"
        self.send_response(503)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Retry-After", "15")
        self.send_header("X-Jarvis-Wartung", GRUND)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _send

    def log_message(self, *a) -> None:  # noqa: D401 - keine Zugriffszeilen in der Konsole
        pass


def main() -> None:
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    srv.daemon_threads = True
    cert, key = os.environ.get("JARVIS_HUD_CERT", ""), os.environ.get("JARVIS_HUD_KEY", "")
    if cert and key and Path(cert).is_file() and Path(key).is_file():
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        fb_cert, fb_key = os.environ.get("JARVIS_HUD_FALLBACK_CERT", ""), os.environ.get("JARVIS_HUD_FALLBACK_KEY", "")
        names = {n.strip().lower() for n in os.environ.get("JARVIS_HUD_CERT_NAMES", "").split(",") if n.strip()}
        if fb_cert and fb_key and names and Path(fb_cert).is_file() and Path(fb_key).is_file():
            fb = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            fb.load_cert_chain(fb_cert, fb_key)

            def pick(sock, name, _c):  # wie im HUD: alte PC-Verbindungen (IP + Fingerabdruck) bekommen das eigene Zertifikat
                if not name or name.lower() not in names:
                    sock.context = fb
            ctx.sni_callback = pick
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
    srv.serve_forever()


if __name__ == "__main__":
    main()
