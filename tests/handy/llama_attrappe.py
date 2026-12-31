"""Stellt sich wie llama-server (llama.cpp) auf dem Handy an, für tests/handy_test.py: gleiche Schalter, /health und /v1/chat/completions als Datenstrom.
Schreibt nach $ATTRAPPE/starts.jsonl (Schalter), fragen.jsonl (Anfragen) und pid. Modell-Datei mit „KAPUTT“ am Anfang = Start scheitert."""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

a = sys.argv[1:]
ordner, key = Path(os.environ["ATTRAPPE"]), os.environ.get("LLAMA_API_KEY", "")
if "--version" in a:
    print("version: attrappe")
    sys.exit(0)
modell = Path(a[a.index("-m") + 1])
with open(ordner / "starts.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps({"args": a, "key": bool(key)}) + "\n")
if modell.read_bytes()[:6] == b"KAPUTT":
    print("error: failed to load model")
    sys.exit(1)
(ordner / "pid").write_text(str(os.getpid()))


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_a):
        pass

    def do_GET(self):
        raus = b'{"status":"ok"}'
        self.send_response(200 if self.path == "/health" else 404)
        self.send_header("Content-Length", str(len(raus)))
        self.end_headers()
        self.wfile.write(raus)

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        ok = self.headers.get("Authorization") == f"Bearer {key}"
        with open(ordner / "fragen.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({**b, "schluessel": ok}, ensure_ascii=False) + "\n")
        if not ok:
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def raus(d):
            z = ("data: " + (d if isinstance(d, str) else json.dumps(d, ensure_ascii=False)) + "\n\n").encode()
            self.wfile.write(f"{len(z):x}\r\n".encode() + z + b"\r\n")
            self.wfile.flush()
        frage = str(b["messages"][-1].get("content"))
        # Die Prüfung des Servers (_CLU_PRUEFUNG): richtige Antworten. Mit der Datei „schwach“ wie ein zu kleines Modell, das Fakten erfindet.
        schwach = (ordner / "schwach").exists()
        antwort = next((w for k, w, schwer in (
            ("Licht im Flur", '{"art": "licht"}', 0), ("Regenschirm", '{"art": "wetter"}', 0), ("Zahnarzt", "Ja", 0), ("Eiffelturm", "Nein", 0),
            ("Bahnhof", "Where is the nearest train station?", 0), ("Thursday", "Das Treffen wurde auf Donnerstag um 15 Uhr verlegt.", 0),
            ("Schlüssel im Auto", "I forgot my keys in the car.", 0), ("Frage: Wann kommt der Elektriker", "Morgen um 10 Uhr wegen der Steckdose im Flur.", 1),
            ("Schwester Anna", '{"fakten": ["Svens Schwester Anna hat am 14. März Geburtstag.", "Sven mag keine Quellen am Ende von Antworten."]}', 1),
            ("Milch kaufen", '{"einkauf": ["Milch kaufen", "Brot"], "auto": ["Reifen wechseln", "Ölstand prüfen"], "papiere": ["Steuererklärung bis 31.7.", "Belege sortieren"]}', 1),
            ("Österreich", "Wien", 1), ("Tage hat eine Woche", "7", 1), ("14:40", "15:15", 1)) if k in frage and not (schwer and schwach)), "")
        try:
            raus({"choices": [{"delta": {"role": "assistant", "content": None}}]})
            for n in range(300 if "LANG" in frage else 0):
                raus({"choices": [{"delta": {"content": f"{n} "}}]})
                time.sleep(0.1)
            for w in ((antwort[:len(antwort) // 2], antwort[len(antwort) // 2:]) if antwort else ("Händy", " sagt", " hallo")):
                raus({"choices": [{"delta": {"content": w}}]})
                time.sleep(0.05)
            raus({"choices": [{"delta": {}, "finish_reason": "stop"}], "timings": {"prompt_n": 400, "prompt_ms": 20000.0, "predicted_n": 40, "predicted_ms": 10000.0}})
            raus("[DONE]")
            self.wfile.write(b"0\r\n\r\n")
        except OSError:
            with open(ordner / "fragen.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"abgebrochen": True}) + "\n")


ThreadingHTTPServer(("127.0.0.1", int(a[a.index("--port") + 1])), H).serve_forever()
