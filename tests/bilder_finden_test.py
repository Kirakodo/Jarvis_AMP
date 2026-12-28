"""Früher geschickte Bilder wiederfinden (Sven, 27.12.: "Ich hatte dir mal ein Bild von … geschickt" -> "nicht gefunden", obwohl Jarvis
es am selben Bild schon benannt hatte). Nachgestellt mit Gartenhandschuhen: Auf der Packung und in der alten Antwort steht das Wort
getrennt ("Garten Handschuhe"), danach kamen tausende Nachrichten und Fotos mit "Bild" und "geschickt".
Nachgebautes Ollama, kein Netz nötig. Aufruf: python tests/bilder_finden_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-bilder-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
os.environ["JARVIS_NEMOTRON_AUTO"] = "0"
STD = "qwen3.5:4b"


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
        self._send(200, {"models": [{"name": STD}]}) if urlparse(self.path).path == "/api/tags" else self._send(404, {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        self._send(200, {"message": {"role": "assistant", "content": json.dumps({"begriffe": []})}}) if urlparse(self.path).path == "/api/chat" else self._send(404, {})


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


FRAGE = "Ich hatte dir mal ein Bild von Gartenhandschuhen geschickt kannst du mir das Bild geben oder sagen was das genau für welche waren"
LEER = "Ein Bild von Gartenhandschuhen habe ich in meinem Gedächtnis leider nicht gefunden, Sir. Möchten Sie, dass ich in OneDrive suche?"
JETZT = time.time()


def bild(name, tage, text="", origin="aufgabe", status="fertig"):
    p = h.FILES_DIR / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"bild")
    ts = JETZT - tage * 86400
    fid = h._q("INSERT INTO files(ts, name, mime, size, sha, path, status, origin, learned, summary, chars) VALUES(?, ?, 'image/jpeg', 4, ?, ?, ?, ?, 1, ?, ?)",
               (ts, name, name, str(p), status, origin, text[:300], len(text)))
    if text:
        Path(str(p) + ".txt").write_text(text, encoding="utf-8")
        h.docx_index_file({"id": fid, "path": str(p)}, text)
    return fid, ts


def nachricht(ts, rolle, text, dev="handy"):
    h._q("INSERT INTO messages(ts, device, role, content) VALUES(?, ?, ?, ?)", (ts, dev, rolle, text))


async def antwort(frage, text):
    """Was am Ende im Chat steht, wenn die KI `text` sagt."""
    async def ki(convo, ctx, stream=True):
        yield {"t": "delta", "text": text}
        yield {"t": "done", "text": text, "client": {}, "via": "Test", "tools": []}
    alt, h._bild_prev_agent_events = h._bild_prev_agent_events, ki
    try:
        return [e async for e in h.agent_events([{"role": "user", "content": frage}], {"dev": "handy", "text": frage, "origin": "gespräch"})][-1]
    finally:
        h._bild_prev_agent_events = alt


async def main(client):
    with h._db_lock, h._db() as con:  # tausende neuere Nachrichten mit den Füllwörtern der Frage
        con.executemany("INSERT INTO messages(ts, device, role, content) VALUES(?, 'handy', 'user', ?)",
                        [(JETZT - 3600 - i, f"Kannst du mir das Bild {i} geben und sagen, was die Leute geschickt haben, die da waren") for i in range(3000)])

    # 1) Wörter
    woerter = [t["w"] for t in h._memx_terms(FRAGE)]
    check(woerter == ["gartenhandschuhen"], f"nur das Wort, um das es geht, wird gesucht: {woerter}")
    t = h._memx_terms("Gartenhandschuhe")
    check(h._memx_cover("ACME Garten Handschuhe Größe 9", t)[0] == 1.0, "getrennt geschrieben wird gefunden")
    check(h._memx_cover("ACME GARTEN-HANDSCHUHE", t)[0] == 1.0, "mit Bindestrich und groß geschrieben wird gefunden")
    check(0 < h._memx_cover("Handschuhe für den Garten", t)[0] < 0.9, "umschrieben zählt schwächer")
    check(h._memx_cover("Der Garten ist schön.", t)[0] == 0 and h._memx_cover("Winterhandschuhe", t)[0] == 0, "nur ein Teil zählt nicht")
    check(h._memx_terms("Welche Bilder habe ich") != [], "nur Füllwörter: die bleiben, statt leer zu suchen")

    # 2) Bild ohne lesbaren Inhalt, nur im Gespräch benannt (Aufgabe mit Datei)
    f1, t1 = bild("IMG_1.jpg", 14, "", status="kein Text")
    h._q("INSERT INTO tasks(ts, device, text, files, status, result) VALUES(?, 'handy', 'Was ist das?', ?, 'fertig', ?)",
         (t1 + 5, json.dumps([{"id": f1, "name": "IMG_1.jpg"}]), "Das sind ACME Garten Handschuhe in Größe 9, Sir."))
    nachricht(t1 + 5, "user", "Was ist das?")
    nachricht(t1 + 40, "assistant", "Das sind ACME Garten Handschuhe in Größe 9, Sir.")
    nachricht(JETZT - 60, "assistant", LEER)
    bild("Urlaub.jpg", 3, "Ein Strand. Das Bild wurde am Meer aufgenommen und geschickt.")
    r = await h.bilder_suchen(FRAGE)
    check([b["fid"] for b in r["bilder"]] == [f1] and r["bilder"][0]["grund"] == "gespräch", f"Bild über das Gespräch gefunden: {r['bilder']}")
    ms = h.msg_search(FRAGE, 3)
    check(ms and "ACME" in ms[0]["text"], "alte Antwort steht vor der neueren „nicht gefunden“-Antwort")
    res = await h.TOOLS["gedaechtnis"]["fn"]({"frage": FRAGE}, {"dev": "handy"})
    check("ACME" in res.get("wissen", "") and "ACME" in str(res.get("bilder")), "Werkzeug gedaechtnis liefert Antwort und Bild")
    res = await h.tool_run("bilder_finden", {"suche": FRAGE}, {"dev": "handy"})
    check(res["_client"]["show"]["items"][0]["src"] == f"/j/files/{f1}/raw", "Werkzeug bilder_finden zeigt das Bild")
    check(client.get(f"/j/files/{f1}/raw").status_code == 200, "das Bild lässt sich laden")
    system = await h._chat_context([{"role": "user", "content": FRAGE}], FRAGE, "handy")
    check("früher geschickt" in system and "ACME" in system, "die KI bekommt den Fund schon vor der Antwort")

    # 3) KI sagt trotzdem "nicht gefunden"
    ev = await antwort(FRAGE, LEER)
    check("ACME" in ev["text"] and ev.get("replace") and "nicht gefunden" not in ev["text"], f"falsches „nicht gefunden“ wird ersetzt: {ev['text'][:120]}")
    check(ev["client"]["show"]["items"][0]["src"] == f"/j/files/{f1}/raw", "und das Bild gezeigt")
    gut = "Das waren ACME Garten Handschuhe, Sir."
    ev = await antwort(FRAGE, gut)
    check(ev["text"] == gut and ev["client"].get("show"), "richtige Antwort bleibt, Bild kommt dazu")

    # 4) Ehrlich bleiben, wenn es wirklich nichts gibt; andere Fragen nicht anfassen
    nix = "Ich hatte dir mal ein Bild von einem Rasenmäher geschickt, zeig mir das"
    ev = await antwort(nix, "Das habe ich nicht gefunden, Sir.")
    check(ev["text"] == "Das habe ich nicht gefunden, Sir." and not ev["client"].get("show"), "ohne Treffer bleibt „nicht gefunden“ stehen")
    for q in ("Hast du die Mail an Tom geschickt?", "Ich habe dir gerade ein Bild geschickt, was ist das?", "Wie wird das Wetter?"):
        check(not h._bild_frage(q), f"löst nichts aus: {q}")

    # 5) Antwort ohne gespeicherte Zuordnung: Bild kurz davor gilt nur als vermutlich
    f2, t2 = bild("IMG_2.jpg", 20)
    nachricht(t2 + 120, "assistant", "Das ist eine Heckenschere der Marke Beispiel, Sir.")
    q2 = "Ich hatte dir mal eine Heckenschere gezeigt, welche war das?"
    r = await h.bilder_suchen(q2)
    check([(b["fid"], b["grund"]) for b in r["bilder"]] == [(f2, "zeitlich")] and r["gesagt"], "Bild kurz vor der Antwort als vermutlich")
    ev = await antwort(q2, "Dazu habe ich nichts gefunden.")
    check("Marke Beispiel" in ev["text"], f"alte Antwort wird genannt: {ev['text'][:120]}")

    # 6) Neue Nachrichten merken sich ihre Bilder (POST /j/history), Unterhaltungen tun es schon
    f3, _ = bild("IMG_3.jpg", 40)
    j = client.post("/j/history", json={"items": [{"role": "user", "content": "Schau mal", "ts": JETZT - 500, "files": [f3]},
                                                   {"role": "assistant", "content": "Eine Blumenvase aus Glas, Sir.", "ts": JETZT - 480}]}).json()
    check(j.get("added") == 2, "Verlauf gespeichert")
    f4, _ = bild("IMG_4.jpg", 50)
    h._kv_set(h._HUD_CONVS_KEY, {"convs": [{"id": 1, "ts": 1, "msgs": [{"role": "user", "content": "Und das?", "files": [{"id": f4, "name": "IMG_4.jpg"}], "ts": JETZT - 50 * 86400},
                                                                        {"role": "assistant", "content": "Ein Vogelhaus aus Holz."}]}]})
    for was, fid in (("Blumenvase", f3), ("Vogelhaus", f4)):
        r = await h.bilder_suchen(f"Ich hatte dir mal ein Foto von einer {was} geschickt")
        check([(b["fid"], b["grund"]) for b in r["bilder"]] == [(fid, "gespräch")], f"{was} über die gespeicherte Zuordnung")

    # 7) Text auf dem Bild, "Zeig mir …", Zeitraum
    f5, _ = bild("IMG_5.jpg", 1, "Eine Dose. Text: Lack Farbe Seidenmatt")
    show = await h.show_make("Zeig mir das Bild von der Lackfarbe, das ich dir geschickt habe", "handy")
    check(show and [i["src"] for i in show["items"]] == [f"/j/files/{f5}/raw"], "„Zeig mir das Bild …“ zeigt das eigene Bild")
    r = await h.bilder_suchen("Das Bild, das ich dir gestern geschickt habe")
    check([b["fid"] for b in r["bilder"]] == [f5], f"nur Zeitraum genannt: Bild von gestern {[b['name'] for b in r['bilder']]}")

    # 8) Tempo mit viel Inhalt
    with h._db_lock, h._db() as con:
        con.executemany("INSERT INTO facts(ts, kind, text, source, ref, status, updated) VALUES(?, 'fakt', ?, 'Gespräch', '', 'ok', ?)",
                        [(JETZT - i, f"Notiz {i} über den Garten, die Schuhe und das Wetter " * 5, JETZT) for i in range(60000)])
    t0 = time.time()
    await h.mem_find(FRAGE, ai_terms=False)
    await h.bilder_suchen(FRAGE)
    dt = time.time() - t0
    check(dt < 12, f"Suche mit 60000 Einträgen: {dt:.1f} s")


from fastapi.testclient import TestClient  # noqa: E402

auth = {"Authorization": "Basic " + __import__("base64").b64encode(b"jarvis:geheimes-passwort-123").decode()}
with TestClient(h.app, headers=auth) as c:
    asyncio.new_event_loop().run_until_complete(main(c))
srv.shutdown()
print()
print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
