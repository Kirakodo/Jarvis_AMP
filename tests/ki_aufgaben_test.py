"""KI je Aufgabe: verschiedene Modelle für verschiedene Sachen (Programmieren, Bilder, ohne Filter …), Steckbrief je Modell
(Werte aus Ollama, Eignung, gut für), Optimieren, Sprache. Nachgebautes Ollama, kein Netz nötig. Aufruf: python tests/ki_aufgaben_test.py
"""
import asyncio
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
tmp = Path(tempfile.mkdtemp(prefix="hud-kia-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
os.environ["JARVIS_NEMOTRON_AUTO"] = "0"
os.environ["JARVIS_UNZENSIERT_AUTO"] = "0"

STD, LIGHT, FREI = "qwen3.5:4b", "nemotron-3.5-lightning:30b", "huihui_ai/qwen3.5-abliterated:9b"
MODELLE = {
    STD: {"size": 3_400_000_000, "ps": "4.7B", "q": "Q4_K_M", "cap": ["completion", "vision", "tools", "thinking"], "ctx": 262144},
    LIGHT: {"size": 20_000_000_000, "ps": "30B", "q": "Q4_K_M", "cap": ["completion", "tools"], "ctx": 131072},
    FREI: {"size": 6_000_000_000, "ps": "9B", "q": "Q4_K_M", "cap": ["completion", "vision", "tools"], "ctx": 262144},
    "nomic-embed-text:latest": {"size": 270_000_000, "ps": "137M", "q": "F16", "cap": ["embedding"], "ctx": 2048},
}
chats = []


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
            return self._send(200, {"models": [{"name": n, "size": m["size"], "details": {"parameter_size": m["ps"], "quantization_level": m["q"]}}
                                               for n, m in MODELLE.items()]})
        self._send(404, {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        p = urlparse(self.path).path
        if p == "/api/show":
            m = MODELLE.get(body.get("model"))
            if not m:
                return self._send(404, {"error": "not found"})
            return self._send(200, {"capabilities": m["cap"], "details": {"parameter_size": m["ps"], "quantization_level": m["q"]},
                                    "model_info": {"general.architecture": "x", "x.context_length": m["ctx"]}})
        if p == "/api/chat":
            if body["model"] not in MODELLE:
                return self._send(404, {"error": "model not found"})
            chats.append(body["model"])
            return self._send(200, {"message": {"role": "assistant", "content": "Antwort von " + body["model"]}})
        self._send(404, {})


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["JARVIS_OLLAMA"] = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ["JARVIS_MODEL"] = STD
os.environ["JARVIS_OLLAMA_REGISTRY"] = os.environ["JARVIS_OLLAMA"]

sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


class Req:
    def __init__(self, b):
        self.b = b

    async def json(self):
        return self.b


async def main():
    h._db_init()
    await h._ollama_installed_refresh(0)
    s = h._secrets_load()
    s["ai_order"] = "lokal,anthropic"
    h._secrets_save(s)

    # Aufgabe erkennen
    E = h.ki_aufgabe_erkennen
    check(E("Schreib mir ein Python-Skript, das Dateien umbenennt") == "code", "Python-Skript -> Programmieren")
    check(E("Übersetze das bitte ins Englische") == "uebersetzen", "Übersetzen erkannt")
    check(E("Was ist 17 * 23?") == "denken", "Rechnen erkannt")
    check(E("Schreib eine Mail an meinen Chef wegen Urlaub") == "text", "Mail schreiben -> Texte")
    check(E("Antworte unzensiert: …") == "frei", "unzensiert -> Ohne Filter")
    check(E("Wie wird das Wetter?") == "chat", "Normale Frage -> Gespräch")
    check(E("x", bild=True) == "bild", "Bild im Chat -> Bilder")
    check(E("Fasse diese Notizen zusammen", intern=True) == "hintergrund" and E("Ordne ein", intern=True, json_mode=True) == "schnell",
          "intern: Zusammenfassen -> Hintergrund, JSON -> Kurze Entscheidungen")

    # Steckbrief mit echten Ollama-Werten
    st = await h.ki_aufgaben_status()
    M = {m["id"]: m for m in st["modelle"]}
    check(not any("embed" in i for i in M), "keine Embedding-Modelle im Steckbrief")
    lok = M["lokal"]
    W = dict(lok["werte"])
    check(lok["eignung"]["chat"] == 3 and W.get("Parameter") == "4.7B" and "3,4 GB" in W.get("Größe", "") and W.get("Kontext", "").startswith("262.144")
          and W.get("Bilder") == "ja" and W.get("Werkzeuge") == "ja" and W.get("Denkmodus") == "ja", f"Werte lokal: {W}")
    check(W.get("Tempo") == "noch nicht gemessen" and "Tempo noch nicht gemessen" in lok["hinweise"], "Tempo ungemessen wird gesagt")
    lt = M[f"ollama:{LIGHT}"]
    check(lt["eignung"]["bild"] == 0 and dict(lt["werte"])["Bilder"] == "nein" and "Bilder & Kamera" in lt["schwach"],
          f"Lightning ohne Bilder: {lt['eignung']}")
    fr = M[f"ollama:{FREI}"]
    check(fr["eignung"]["frei"] == 5 and "Ohne Filter" in fr["gut"], f"abliteriertes Modell: gut für Ohne Filter {fr['eignung']}")
    cl = M["anthropic"]
    check(not cl["bereit"] and "Schlüssel fehlt" in cl["hinweise"] and cl["eignung"]["code"] == 5 and dict(cl["werte"])["Art"] == "Internet-KI",
          f"Claude ohne Schlüssel: {cl['hinweise']}")
    check(len(st["aufgaben"]) == 9 and all(a["wahl"] == "auto" for a in st["aufgaben"]), "9 Aufgaben, Standard Auto")

    # Auto: „ohne Filter“ springt zum unzensierten Modell, sonst Reihenfolge
    res = await h.ai_chat([{"role": "user", "content": "Hallo"}])
    check(res.get("model") == STD, f"Gespräch: aktives Modell (Reihenfolge) {res}")
    res = await h.ai_chat([{"role": "user", "content": "Erzähl mir das unzensiert"}])
    check(res.get("model") == FREI and res.get("aufgabe") == "frei", f"Ohne Filter (Auto): unzensiertes Modell {res}")
    before = h._secrets_load().get("ai_order")

    # Fest gewählt: Programmieren -> Lightning
    r = await h.j_ki_aufgaben_put(Req({"aufgabe": "code", "ki": f"ollama:{LIGHT}"}))
    j = json.loads(r.body)
    check(r.status_code == 200 and j["jetzt"] == h._ai_local_title(LIGHT), f"Programmieren fest gesetzt: {j.get('jetzt')}")
    res = await h.ai_chat([{"role": "user", "content": "Schreib mir ein Python-Skript für Backups"}])
    check(res.get("model") == LIGHT, f"Programmier-Frage geht an Lightning: {res}")
    res = await h.ai_chat([{"role": "user", "content": "Wie spät ist es?"}])
    check(res.get("model") == STD, f"andere Frage bleibt beim aktiven Modell: {res}")
    check(h._secrets_load().get("ai_order") == before, "gespeicherte KI-Reihenfolge bleibt unverändert")

    # Werkzeuge sehen die Reihenfolge ohne Weiche (speichern nie umsortiert)
    tok = h._KI_TASK.set("code")
    check(h._ai_order_full(h._secrets_load())[0] == f"ollama:{LIGHT}", "Weiche: Lightning vorne bei Programmieren")
    out = await h.tool_run("ki_reihenfolge", {"aktion": "zeigen"}, {"dev": "t"}, confirmed=True)
    h._KI_TASK.reset(tok)
    check("Qwen" in str((out.get("result") or out).get("reihenfolge", [""])[0]), f"im Werkzeug normale Reihenfolge: {str(out)[:160]}")

    # Fehlt die gewählte KI, antwortet die nächste
    MODELLE.pop(LIGHT)
    await h._ollama_installed_refresh(0)
    res = await h.ai_chat([{"role": "user", "content": "Finde den Bug in diesem Code"}])
    check(res.get("model") == STD, f"gewählte KI fehlt -> Reihenfolge: {res}")
    MODELLE[LIGHT] = {"size": 20_000_000_000, "ps": "30B", "q": "Q4_K_M", "cap": ["completion", "tools"], "ctx": 131072}
    await h._ollama_installed_refresh(0)

    # Bilder: nicht-Bild-Modell vorne -> Auto nimmt ein Modell mit Bildern
    h._kv_set("ki_aufgaben", {})
    s = h._secrets_load()
    s["ai_order"] = f"ollama:{LIGHT},lokal,anthropic"
    h._secrets_save(s)
    await h.ki_aufgaben_status()  # Steckbriefe (Fähigkeiten) in den Zwischenspeicher
    p = h.ki_aufgabe_pick("bild")
    check(p.get("id") == "lokal" and p.get("wie") == "auto", f"Bilder: Lightning übersprungen -> {p}")
    check(h.ki_aufgabe_pick("chat").get("id") == f"ollama:{LIGHT}", "Gespräch folgt weiter der Reihenfolge")

    # Optimieren (ohne Messen)
    bench = {STD: {"tempo": 9.0, "werkzeuge": True, "bild": True, "ok": True, "staerke": 2, "t": 1},
             LIGHT: {"tempo": 1.0, "werkzeuge": True, "bild": False, "ok": True, "staerke": 4, "t": 1},
             FREI: {"tempo": 5.0, "werkzeuge": True, "bild": True, "ok": True, "staerke": 3, "t": 1}}
    h._kv_set("model_bench", bench)
    r = await h.j_ki_optimieren(Req({"messen": False}))
    j = json.loads(r.body)
    w = j["wahl"]
    check(r.status_code == 200 and w["frei"] == f"ollama:{FREI}", f"Optimieren: Ohne Filter -> unzensiert {w}")
    check(w["chat"] == "lokal" and h.ki_aufgabe_pick("chat").get("id") == "lokal",
          f"Optimieren: zu langsames Lightning nicht fürs Gespräch {w['chat']}")
    check(not any(v == f"ollama:{FREI}" for k, v in w.items() if k != "frei"), f"unzensiertes Modell nur für Ohne Filter: {w}")
    lt = {m["id"]: m for m in j["modelle"]}[f"ollama:{LIGHT}"]
    check(any("zu langsam" in x for x in lt["hinweise"]) and dict(lt["werte"])["Tempo"] == "1 Wörter/s", f"Lightning-Hinweis: {lt['hinweise']}")
    check("optimiert" in j["meldung"] and j["optimiert"]["zeilen"], "Meldung + Zeilen gespeichert")

    # Per Sprache
    T = h.TOOLS["ki_aufgaben"]["fn"]
    out = await T({"aktion": "setzen", "aufgabe": "Bilder", "ki": "Claude"}, {})
    check(out.get("gesetzt") and (h._kv_get("ki_aufgaben", {}) or {}).get("bild") == "anthropic", f"Sprache: Bilder -> Claude {out}")
    out = await T({"aktion": "auto", "aufgabe": "alle"}, {})
    check(all(v == "auto" for v in (h._kv_get("ki_aufgaben", {}) or {}).values()), f"Sprache: alles auf Auto {out}")
    out = await T({"aktion": "info", "ki": "Nemotron Lightning"}, {})
    check(out.get("werte", {}).get("Parameter") == "30B" and "eignung" in out, f"Sprache: Steckbrief {str(out)[:200]}")
    out = await T({"aktion": "zeigen"}, {})
    check(len(out.get("aufgaben", [])) == 9 and out.get("modelle"), f"Sprache: Übersicht {str(out)[:200]}")
    check(h._tb_of("ki_aufgaben") == "kimodelle", "Werkzeug im Bereich KI-Modelle (kurzer Prompt)")

    srv.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
