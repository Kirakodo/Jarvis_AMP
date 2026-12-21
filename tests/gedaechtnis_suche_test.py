"""Gedächtnis findet Gelerntes (Svens Fall 17.12.: "Von wann bis wann war ich im Krankenhaus?" -> "nichts gespeichert").
Nachgestellt ohne Einbettungen (wie bei Gemini 429): Arztbrief-Fakt ohne das Wort "Krankenhaus", hinter 25000 neueren
Einträgen; Entlassungsbericht als Datei aus dem Chat (learn=0); Antwort aus einer anderen Unterhaltung; feste Anweisung
"Durchsuche vorher immer …". Nachgebautes Ollama, kein Netz nötig. Aufruf: python tests/gedaechtnis_suche_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-gedsuche-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
os.environ["JARVIS_NEMOTRON_AUTO"] = "0"
STD = "qwen3.5:4b"
seen_sys: list = []
fake = {"learn": "kaputt"}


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
        sysm = str((body.get("messages") or [{}])[0].get("content", ""))
        seen_sys.append(sysm)
        if "DAUERHAFTE Anweisung" in sysm:
            out = json.dumps({"anweisung": True, "regel": "Durchsuche vor jeder Antwort zu eigenen Daten dein Gedächtnis und passende Dateien.",
                              "ausnahme": ""})
        elif "Suchwörter" in sysm:
            out = json.dumps({"begriffe": ["klinikum", "stationär", "entlassung"]})
        elif "Lies das Gespräch" in sysm:
            out = "kein json" if fake["learn"] == "kaputt" else json.dumps({"facts": [
                {"text": "Laut Entlassungsbericht wurde der Nutzer am 24.11.2026 aus dem Klinikum entlassen.", "kind": "fakt"}]})
        elif "Du liest ein Dokument" in sysm:
            u = str(body["messages"][-1]["content"])
            out = ("Operation am 10.07.2026: Laparotomie.\nOperation am 20.07.2026: Anlage Transversostoma." if "Brief A" in u else
                   "Operation am 20.07.2026: Anlage Transversostoma.\nOperation am 01.09.2026: Re-Laparotomie." if "Brief B" in u
                   else "NICHTS")
        elif "Führe die Auszüge" in sysm:
            out = "Sie hatten 3 Operationen: 10.07.2026 Laparotomie, 20.07.2026 Transversostoma, 01.09.2026 Re-Laparotomie."
        elif "Lies das Dokument" in sysm:
            out = json.dumps({"facts": []})
        else:
            out = "Kurze Zusammenfassung."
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


FRAGE = "Von wann bis wann war ich im Krankenhaus"
BRIEF = ("Universitätsklinikum Nord, Klinik für Innere Medizin\nEntlassungsbericht\n\nSehr geehrte Frau Kollegin,\n"
         "wir berichten über Ihren Patienten, der sich vom 17.11.2026 bis 24.11.2026 in unserer stationären Behandlung befand. "
         "Diagnosen: Gastritis. Medikation bei Entlassung: Pantoprazol 40 mg morgens. " + "Weitere Befunde unauffällig. " * 80)


async def main(client):
    old = time.time() - 30 * 86400
    # 1) Arztbrief-Fakt ohne das Wort "Krankenhaus", älter als 25000 andere Einträge
    target = h.fact_add("Laut Arztbrief war der Nutzer vom 23.06.2023 bis 30.06.2023 stationär im Klinikum Süd aufgenommen.",
                        "fakt", "arztbrief-2023.pdf", "file:999#f0", "ok", old)
    with h._db_lock, h._db() as con:
        con.executemany("INSERT INTO facts(ts, kind, text, source, ref, status, updated) VALUES(?, 'fakt', ?, 'Gespräch', '', 'ok', ?)",
                        [(time.time() - i, f"Notiz {i} über Musik, Wetter und den Server", time.time()) for i in range(25000)])
    check(h._terms(FRAGE) == ["krankenhaus"], f"Stichwort aus der Frage: {h._terms(FRAGE)}")
    hits = await h.mem_search(FRAGE, k=8)
    check(any(x["id"] == target for x in hits), "Fakt mit Klinikum/stationär wird über 'Krankenhaus' gefunden, auch hinter 25000 neueren")
    check("arztbrief" in h._memx_forms("arztbriefe"), "Arztbriefe findet Arztbrief (Wortstamm)")

    # 2) Datei aus dem Chat (Büroklammer, learn=0): wird trotzdem gelernt und ist im Volltext suchbar
    r = client.post("/j/files", files={"file": ("entlassung.txt", BRIEF.encode("utf-8"), "text/plain")},
                    data={"learn": "0", "origin": "aufgabe"}).json()
    fid = r.get("id")
    for _ in range(100):
        f = h._q("SELECT * FROM files WHERE id=?", (fid,), one=True)
        if f and f["status"] != "verarbeite":
            break
        await asyncio.sleep(0.1)
    check(f and f["status"] == "fertig", f"Datei eingelesen: {f and f['status']}")
    check(f and f["learned"] == 1, "Datei aus dem Chat kommt ins Gedächtnis (vorher learn=0 = nie)")
    for x in h.docx_pending(50):
        h.docx_index_file(x)
    check(h._docx["mode"] in ("trigram", "wort"), f"Suchindex läuft: {h._docx['mode']}")
    docs = h.doc_search(FRAGE)
    check(any(d["fid"] == fid and "17.11.2026" in d["text"] for d in docs), "Dokument-Text findet 'stationären Behandlung … 17.11.–24.11.'")

    # 3) Werkzeug gedaechtnis: Fakten + Dokument, mit Daten
    res = await h.TOOLS["gedaechtnis"]["fn"]({"frage": FRAGE}, {"dev": "x"})
    w = res.get("wissen", "")
    check("23.06.2023" in w and "30.06.2023" in w, "Werkzeug liefert den Aufenthalt 2023 aus dem Gedächtnis")
    check("17.11.2026" in w and "24.11.2026" in w, "Werkzeug liefert den Aufenthalt 2026 aus dem Dokument")
    check(len(w) > 1500, f"Werkzeug gibt genug Text zurück: {len(w)} Zeichen (vorher max. 6 x 500)")

    # 4) Andere Unterhaltung: Jarvis hatte die Daten dort schon genannt
    h._q("INSERT INTO messages(ts, device, role, content) VALUES(?, 'handy', 'assistant', ?)",
         (time.time() - 3600, "Laut den Arztbriefen wurden Sie am 05.03.2025 aufgenommen und am 12.03.2025 entlassen, Sir."))
    ms = h.msg_search(FRAGE)
    check(any("12.03.2025" in m["text"] for m in ms), "frühere Unterhaltung (anderer Chat) wird gefunden")
    res = await h.TOOLS["gedaechtnis"]["fn"]({"frage": FRAGE}, {"dev": "x"})
    check("12.03.2025" in res.get("wissen", ""), "Werkzeug nimmt frühere Unterhaltungen mit")

    # 4b) Derselbe Eintrag dreimal gespeichert (Sven 17.12.: Pankreatitis dreimal untereinander) -> nur einmal zurück
    doppelt = "Am 17.12.2026 wurde im Krankenhaus eine Pankreatitis festgestellt."
    with h._db_lock, h._db() as con:
        con.executemany("INSERT INTO facts(ts, kind, text, source, ref, status, updated) VALUES(?, 'fakt', ?, 'Gespräch', '', 'ok', ?)",
                        [(time.time() - i, t, time.time()) for i, t in enumerate([doppelt, doppelt + " ", doppelt.upper()])])
        con.executemany("INSERT INTO messages(ts, device, role, content) VALUES(?, ?, 'assistant', ?)",
                        [(time.time() - 60 - i, d, "Sie hatten am 17.12.2026 eine Pankreatitis, Sir.") for i, d in enumerate(("handy", "pc", "uhr"))])
    res = await h.TOOLS["gedaechtnis"]["fn"]({"frage": "Wann hatte ich die Pankreatitis im Krankenhaus"}, {"dev": "x"})
    w = res.get("wissen", "").lower()
    check(w.count("pankreatitis festgestellt") == 1, f"gleicher Eintrag nur einmal: {w.count('pankreatitis festgestellt')}x")
    check(w.count("sie hatten am 17.12.2026") == 1, f"gleiche Nachricht nur einmal: {w.count('sie hatten am 17.12.2026')}x")

    # 5) Gesprächs-Kontext enthält die Dokument-Stelle von selbst
    ctx, _ = await h.mem_context_hits(FRAGE)
    check("17.11.2026" in ctx or "23.06.2023" in ctx, "Gesprächs-Kontext enthält passende Daten")

    # 6) Feste Anweisung "Durchsuche vorher immer …" wird erkannt, gespeichert, und die Frage wird danach beantwortet
    satz = "Durchsuche vorher immer dein Gedächtnis und Dateien die evtl dazu passen du hast die Daten nämlich"
    check(bool(h._R_RULE_ALWAYS.search(satz.lower()) and h._R_RULE_ASK.search(satz.lower())), "Satz zählt als Dauer-Anweisung")
    r = await h.phase2_intent(satz, "x")
    check(r is None, "danach geht es ins Gespräch (Frage wird beantwortet statt nur 'Verstanden')")
    check(any("Gedächtnis" in x["text"] for x in h.rules_all()), "Anweisung ist gespeichert")
    system = await h._chat_context([{"role": "user", "content": satz}], satz, "x")
    check("letzte offene Frage" in system, "KI soll die Anweisung gleich auf die letzte Frage anwenden")
    check("IMMER zuerst gedaechtnis" in h._AGENT2_SYS, "Agent-Regel: eigene Daten immer erst suchen, nie zurückfragen")

    # 7) Nachlernen alter Chat-Dateien, ausdrücklich vergessene bleiben vergessen
    p = h.FILES_DIR / "alt.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    Path(str(p) + ".txt").write_text("Rechnung Werkstatt: Inspektion am 02.02.2026 für 340 Euro. " * 20, encoding="utf-8")
    a = h._q("INSERT INTO files(ts, name, mime, size, sha, path, status, origin, learned) VALUES(?, 'alt.txt', 'text/plain', 1, 'a1', ?, 'fertig', 'aufgabe', 0)",
             (time.time(), str(p)))
    b = h._q("INSERT INTO files(ts, name, mime, size, sha, path, status, origin, learned) VALUES(?, 'weg.txt', 'text/plain', 1, 'b1', ?, 'fertig', 'aufgabe', 1)",
             (time.time(), str(p)))
    h._file_forget(b)
    n = await h.files_backfill()
    la = h._q("SELECT learned FROM files WHERE id=?", (a,), one=True)["learned"]
    lb = h._q("SELECT learned FROM files WHERE id=?", (b,), one=True)["learned"]
    check(n >= 1 and la == 1, "alte Datei aus dem Chat wird nachgelernt")
    check(lb == 0, "ausdrücklich vergessene Datei bleibt vergessen")

    # 8) Lernen aus Gesprächen überspringt bei kaputter KI-Antwort nichts
    h._kv_set("learn_msg", 0)
    h._kv_set("learn_fail", 0)
    last = h._q("SELECT MAX(id) AS m FROM messages", one=True)["m"]
    h._q("INSERT INTO messages(ts, device, role, content) VALUES(?, 'x', 'user', ?)", (time.time() - 900, "Ich war im Klinikum. " + "x" * 3000))
    for _ in range(3):
        await h.learn_once()
    check(int(h._kv_get("learn_msg", 0) or 0) <= last, "nach 3 kaputten Antworten wird das Gespräch nicht übersprungen")
    fake["learn"] = "gut"
    await h.learn_once()
    check(int(h._kv_get("learn_msg", 0) or 0) > last, "mit funktionierender KI wird das Gespräch dann gelernt")
    lp = [s for s in seen_sys if "Lies das Gespräch" in s]
    check(lp and "Arztbriefen" in lp[-1], "Lern-Regel nimmt von Jarvis vorgelesene Dokument-Daten auf")

    # 10) Zählfrage: Dokumente ganz lesen (Sven: "Wie vi3le Operationen hatte ich bisher?")
    check(h._memx_fix_typo("vi3le") == "viele" and h._memx_fix_typo("arztbrief3") == "arztbrief", "Tippfehler mit Ziffern")
    for name, txt in (("brief-a.txt", "Brief A Klinik. Operationen: Laparotomie am 10.07.2026, Transversostoma am 20.07.2026. " * 15),
                      ("brief-b.txt", "Brief B Klinik. Operation: Transversostoma am 20.07.2026, Re-Laparotomie am 01.09.2026. " * 15)):
        j = client.post("/j/files", files={"file": (name, txt.encode(), "text/plain")}, data={"learn": "0", "origin": "aufgabe"}).json()
        for _ in range(100):
            if (h._q("SELECT status FROM files WHERE id=?", (j["id"],), one=True) or {}).get("status") != "verarbeite":
                break
            await asyncio.sleep(0.1)
    for x in h.docx_pending(50):
        h.docx_index_file(x)
    fz = "Wie vi3le Operationen hatte ich bisher ?"
    names = [f["name"] for f in h.deep_files(fz)]
    check("brief-a.txt" in names and "brief-b.txt" in names, f"beide Briefe werden zum Lesen gewählt: {names}")
    res = await h.TOOLS["gedaechtnis"]["fn"]({"frage": fz}, {"dev": "x"})
    check("3 Operationen" in res.get("wissen", "") and "01.09.2026" in res.get("wissen", ""), "Zählfrage liest die Briefe ganz und zählt")
    res = await h.TOOLS["dokumente_lesen"]["fn"]({"frage": fz}, {"dev": "x"})
    check("3 Operationen" in res.get("ergebnis", ""), "Werkzeug dokumente_lesen")
    check("Sag nie, du hättest keinen Zugriff" in h._AGENT2_SYS and "erst, wenn gedaechtnis" in h._AGENT2_SYS,
          "Agent-Regel: nie 'kein Zugriff', nachfragen erst wenn nirgends etwas gefunden")

    # 11) Antwort "kein Zugriff, bitte hochladen" wird durch Nachlesen ersetzt
    async def fake_agent(convo, ctx, stream=True):
        yield {"t": "done", "text": "Ich habe keinen Zugriff auf frühere Dateien, bitte lade die Datei erneut hoch, Sir."}
    h._memx_prev_agent_events = fake_agent
    evs = [ev async for ev in h.agent_events([{"role": "user", "content": "Wie viele Operationen hatte ich?"},
                                               {"role": "assistant", "content": "…"},
                                               {"role": "user", "content": "Arztbriefe meinte ich"}],
                                              {"dev": "x", "text": "Arztbriefe meinte ich"})]
    done = [e for e in evs if e.get("t") == "done"][-1]
    check("3 Operationen" in done["text"] and done.get("replace"), f"'kein Zugriff' ersetzt: {done['text'][:80]}")

    # 12) OneDrive-Suche findet auch die schon eingelesenen Dateien
    res = await h.TOOLS["onedrive_suchen"]["fn"]({"suche": "Operationen"}, {"dev": "x"})
    check(any(x["name"].startswith("brief-") for x in res.get("eingelesene_dateien", [])), "onedrive_suchen nennt eingelesene Dateien")

    # 9) Prüf-Adresse im Browser
    j = client.get("/j/mem/find", params={"q": FRAGE, "ki": 0}).json()
    check(j.get("n", 0) >= 3 and j["index"]["dateien"] >= 1, f"/j/mem/find: {j.get('n')} Treffer, Index {j.get('index')}")


from fastapi.testclient import TestClient  # noqa: E402

auth = {"Authorization": "Basic " + __import__("base64").b64encode(b"jarvis:geheimes-passwort-123").decode()}
with TestClient(h.app, headers=auth) as c:
    asyncio.new_event_loop().run_until_complete(main(c))
srv.shutdown()
print()
print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
