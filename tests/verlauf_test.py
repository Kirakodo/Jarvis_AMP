"""Fragen zum Verlauf ("Ich habe dich gestern was zu Tabletten gefragt, welche waren das?"): passende Nachrichten
gezielt suchen, kurzer Kontext fürs lokale Modell, abgeschnittene Antworten ("13.12. 16:") nie zeigen.
Nachgebautes Ollama, kein Netz nötig. Aufruf: python tests/verlauf_test.py
"""
import asyncio
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-verlauf-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
os.environ["JARVIS_NEMOTRON_AUTO"] = "0"
STD = "qwen3.5:4b"
antwort = {"text": "13.12. 16:"}   # so kam es bei Sven an
prompts: list = []


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if urlparse(self.path).path == "/api/tags":
            return self._send(200, {"models": [{"name": STD}]})
        self._send(404, {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if urlparse(self.path).path == "/api/chat":
            prompts.append(body["messages"])
            return self._send(200, {"message": {"role": "assistant", "content": antwort["text"]}})
        self._send(404, {})


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["JARVIS_OLLAMA"] = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ["JARVIS_MODEL"] = STD

sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


def hist_prompt():
    p = [m[-1]["content"] for m in prompts if "--- Verlauf" in m[-1]["content"]]
    return p[-1] if p else ""


async def main():
    await h._ollama_installed_refresh(0)
    now = dt.datetime.now(h._tz())
    gestern = now.replace(hour=0, minute=0, second=0, microsecond=0) - dt.timedelta(days=1)
    # Ein voller Tag Verlauf (viel Gerede), mittendrin die Tabletten-Frage um 16:00
    for i in range(300):
        ts = (gestern + dt.timedelta(minutes=2 * i + 1)).timestamp()
        h._q("INSERT INTO messages (ts, device, role, content) VALUES (?,?,?,?)",
             (ts, "x", "user" if i % 2 == 0 else "assistant", f"Nachricht {i} über das Wetter, Musik und den Server " * 3))
    t16 = (gestern + dt.timedelta(hours=16)).timestamp()
    h._q("INSERT INTO messages (ts, device, role, content) VALUES (?,?,?,?)",
         (t16, "x", "user", "Welche Blutdrucktabletten nehme ich morgens, Ramipril oder Amlodipin?"))
    h._q("INSERT INTO messages (ts, device, role, content) VALUES (?,?,?,?)",
         (t16 + 5, "x", "assistant", "Morgens nehmen Sie Ramipril 5 mg, abends Amlodipin 5 mg, Sir."))

    frage = "Ich habe dich gestern was zu Tabletten gefragt welche waren das nochmal?"
    check(h._hist_terms(frage) == ["tablett"], f"Stichwort aus der Frage: {h._hist_terms(frage)}")
    check(h._hist_ai_local_first(), "ohne Claude-Schlüssel antwortet das lokale Modell zuerst")

    # 1) Modell liefert Bruchstück wie bei Sven -> Antwort direkt aus dem Verlauf
    r = await h.phase2_intent(frage, "x")
    say = (r or {}).get("say", "")
    print("     Antwort:", say)
    check(r and r.get("handled"), "Frage zum Verlauf wird erkannt")
    check("13.12. 16:" != say.strip() and "Ramipril" in say and "16:00" in say, "kein Bruchstück, Tabletten mit Uhrzeit genannt")
    ctx = hist_prompt()
    check(len(ctx) < 4500, f"kurzer Kontext fürs lokale Modell: {len(ctx)} Zeichen")
    check("Ramipril" in ctx and "Nachricht 7 " not in ctx, "nur die passenden Nachrichten im Kontext")
    check("Nutzer:" not in ctx, "kein Verlaufsformat, das die KI nachahmt")

    # 2) Gute Antwort des Modells wird übernommen
    antwort["text"] = "Sie fragten gestern um 16 Uhr nach Ihren Blutdrucktabletten: morgens Ramipril, abends Amlodipin, Sir."
    r = await h.phase2_intent(frage, "x")
    check((r or {}).get("say") == antwort["text"], f"gute KI-Antwort bleibt: {(r or {}).get('say')}")

    # 3) Bruchstück-Erkennung
    for bad in ("13.12. 16:", "13.12. 16:00 Jarvis: Morgens", "[16:00] Sie:", "", "Sir:"):
        check(h._hist_bad(bad), f"unbrauchbar erkannt: {bad!r}")
    check(not h._hist_bad(antwort["text"]), "ganze Antwort ist brauchbar")

    # 4) Ohne Stichwort (Rückblick) bleibt der Kontext fürs lokale Modell kurz
    antwort["text"] = "Gestern ging es vor allem um Wetter, Musik und den Server, Sir."
    r = await h.phase2_intent("Worüber haben wir gestern gesprochen?", "x")
    ctx = hist_prompt()
    check(len(ctx) < 4500 and (r or {}).get("say") == antwort["text"], f"Rückblick: {len(ctx)} Zeichen, Antwort {(r or {}).get('say')}")

    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")


from fastapi.testclient import TestClient  # noqa: E402

with TestClient(h.app):
    asyncio.new_event_loop().run_until_complete(main())
srv.shutdown()
sys.exit(1 if fehler else 0)
