"""Gesprächs-Zusammenhang + Fragebogen (Svens Fall 17.12.):
* "Dann bitte erstelle mir jetzt den Fragebogen …" landete im Weltblick ("jetzt" passte auf jet\\w*) -> "Dazu habe ich keine klare Antwort".
* Bild ohne Text angehängt -> "Lies die Dateien und fasse jede kurz zusammen" ohne Bezug zum Gespräch.
* Fragebogen-Blöcke dürfen vom Code-Filter nicht entfernt werden, die Fragebogen-Regel steht im Chat-Prompt.
Nachgebautes Ollama, kein Netz nötig. Aufruf: python tests/chat_zusammenhang_test.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-zush-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
os.environ["JARVIS_NEMOTRON_AUTO"] = "0"
STD = "qwen3.5:4b"
seen: list = []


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
        if urlparse(self.path).path != "/api/chat":
            return self._send(404, {})
        msgs = body.get("messages") or [{}]
        seen.append(msgs)
        sysm = str(msgs[0].get("content", ""))
        out = "Zusammengeführt im Gesprächszusammenhang." if "Bisheriges Gespräch" in sysm else "Inhalt der Karte: Haushalt, Mobilität, Schlaf."
        self._send(200, {"message": {"role": "assistant", "content": out}})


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


SATZ = "Dann bitte erstelle mir jetzt den Fragebogen passend zu dem was du über mein Krankheitsbild weißt und zu der Stellungnahme passt"

# 1) Weltblick-Stichwörter
check(not h._WB_LIKELY.search(SATZ), "„jetzt“ öffnet nicht mehr den Weltblick")
for t in ("Iss was", "Ich staune", "blitzschnell fertig", "Der Staubsauger"):
    check(not h._WB_LIKELY.search(t), f"kein Weltblick bei „{t}“")
for t in ("Wo ist die ISS gerade", "Welche Flugzeuge fliegen über mir", "Gibt es Stau auf der A1", "Wo blitzt es", "Privatjet von Musk"):
    check(bool(h._WB_LIKELY.search(t)), f"Weltblick bei „{t}“")

# 2) Code-Filter lässt den Fragebogen stehen
fb = 'Gern.\n```fragebogen\n{"titel": "T", "fragen": [{"frage": "A?"}]}\n```'
check(h._no_code(fb) == fb, "Fragebogen-Block bleibt im Chat")
check(h._no_code('X\n```python\nprint(1)\n```\n' + fb).count("```fragebogen") == 1 and "print" not in h._no_code('X\n```python\nprint(1)\n```\n' + fb),
      "anderer Code geht weiter raus, Fragebogen bleibt")


def run(c):
    h.WB_URL = "http://127.0.0.1:9"  # Weltblick "eingerichtet": darf trotzdem nicht anspringen
    j = c.post("/j/intent", json={"text": SATZ}).json()
    check(not j.get("handled"), f"Fragebogen-Satz geht an die KI, nicht an einen festen Befehl: {j}")

    sysm = asyncio.new_event_loop().run_until_complete(h._chat_context([{"role": "user", "content": SATZ}], SATZ, "x"))
    check("FRAGEBOGEN-REGEL" in sysm and "```fragebogen" in sysm, "Fragebogen-Regel im Chat-Prompt")
    check("JETZT: Der Nutzer will einen Fragebogen" in sysm, "ausdrücklicher Wunsch wird erkannt")
    for t in ("Stell mir ein paar Fragen dazu", "Frag mich vorher was du wissen musst", "mach mir eine Checkliste zum Ankreuzen", "Umfrage für die Familie"):
        check(bool(h._FB_ASK.search(t)), f"Fragebogen-Wunsch: „{t}“")

    # 3) Bild ohne Text in laufendem Gespräch: Aufgabe bezieht sich auf das Gespräch, Ergebnis wird zusammengeführt
    r = c.post("/j/files", files={"file": ("karte.txt", "Persönliche Stellungnahme: Haushalt, Mobilität, Schlaf".encode(), "text/plain")},
               data={"learn": "0", "origin": "aufgabe"}).json()
    fid = r["id"]
    msgs = [{"role": "user", "content": "Hilf mir, einen Text zu meinem Krankheitsbild zu schreiben"},
            {"role": "assistant", "content": "Gern. Schick mir die Punkte."},
            {"role": "user", "content": "Lies die Dateien und fasse jede kurz zusammen.\n\n[Angehängt: „karte.txt“.]"}]
    t = c.post("/j/tasks", json={"text": "Lies die Dateien und fasse jede kurz zusammen.", "files": [fid], "messages": msgs}).json()
    check("laufende Gespräch" in t.get("text", "") and "Krankheitsbild" in t.get("text", ""), f"Aufgabe mit Bezug: {t.get('text')}")
    check(any(x["kind"] == "zusammenführen" for x in t.get("thoughts", [])), "auch bei einer Datei wird im Zusammenhang zusammengeführt")
    for _ in range(100):
        v = c.get(f"/j/tasks/{t['id']}").json()
        if v.get("status") != "denkt":
            break
        time.sleep(0.2)
    check(v.get("result") == "Zusammengeführt im Gesprächszusammenhang.", f"Antwort kennt das Gespräch: {v.get('status')} {v.get('result')}")
    proc = [m for m in seen if "einzelner Gedanke" in str(m[0].get("content", ""))]
    check(proc and "Krankheitsbild" in proc[-1][0]["content"], "auch das Lesen der Datei kennt das Gespräch")

    # 4) Spätere Frage "Analysiere erstmal das Bild": der Chat bekommt den Inhalt des früher angehängten Bildes
    hist = [{"role": "user", "content": "Hilf mir … das beigefügte Bild", "files": [fid]}, {"role": "assistant", "content": "Gern."},
            {"role": "user", "content": "Analysiere erstmal das Bild"}]
    ctx = asyncio.new_event_loop().run_until_complete(h._conv_files_ctx(hist, "Analysiere erstmal das Bild"))
    check("karte.txt" in ctx and "Haushalt" in ctx and "nie, es sei kein Bild" in ctx, f"Bild aus dem Gespräch im Chat-Kontext: {ctx[:120]!r}")
    check(asyncio.new_event_loop().run_until_complete(h._conv_files_ctx([{"role": "user", "content": "Hallo"}], "Hallo")) == "", "ohne Anhang nichts")

    # ohne Gespräch bleibt alles wie bisher
    t2 = c.post("/j/tasks", json={"text": "", "files": [fid], "messages": []}).json()
    check(t2.get("text", "").startswith("Lies die Dateien") and not any(x["kind"] == "zusammenführen" for x in t2.get("thoughts", [])),
          "ohne Gespräch: wie bisher")

    # 5) Svens Video (17.12.): neuer Chat, Bild + "Erstelle gerne vorher einen Fragebogen" -> bisher nur Bildbeschreibung
    q = ("Nachdem du schon soviel über mich weißt hilf mir einen Text zu schreiben, das beigefügte Bild sind Punkte. "
         "Erstelle gerne vorher einen Fragebogen für mich")
    t3 = c.post("/j/tasks", json={"text": q, "files": [fid], "messages": [{"role": "user", "content": q}]}).json()
    check(any(x["kind"] == "zusammenführen" for x in t3.get("thoughts", [])), "Fragebogen-Wunsch mit einem Bild: wird zusammengeführt")
    for _ in range(100):
        v = c.get(f"/j/tasks/{t3['id']}").json()
        if v.get("status") != "denkt":
            break
        time.sleep(0.2)
    merge = [m for m in seen if "zu EINER Antwort" in str(m[0].get("content", ""))]
    check(merge and "FRAGEBOGEN-REGEL" in merge[-1][0]["content"] and "will zuerst einen Fragebogen" in merge[-1][0]["content"],
          "Zusammenführen kennt die Fragebogen-Regel und den Wunsch")


from fastapi.testclient import TestClient  # noqa: E402

auth = {"Authorization": "Basic " + __import__("base64").b64encode(b"jarvis:geheimes-passwort-123").decode()}
with TestClient(h.app, headers=auth) as c:
    run(c)
srv.shutdown()
print()
print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
