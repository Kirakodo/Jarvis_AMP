"""KI: „Nur lokal“, „Lokal zuerst“, „Beste Antwort“ (Sven 24.12.: nicht immer alles an externe KIs). Prüft mit nachgebautem Ollama und
nachgebauter Internet-KI: Umstellung nach dem Update, wer antwortet, Einspringen bei Fehler/zu langsam, Sperre bei „Nur lokal“
(auch Gemini-Dateien, Gedächtnis, Werkstatt), Internet je Aufgabe verbieten, einmalig „Frag Claude“, Zahlen, Knöpfe, Sprache.
Aufruf: python tests/ki_lokal_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-kil-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_HUD_PASSWORD="geheimes-passwort-123", JARVIS_NEMOTRON_AUTO="0", JARVIS_UNZENSIERT_AUTO="0",
                  JARVIS_CODEMODELL_AUTO="0", JARVIS_KI_MESSEN_AUTO="0")

FREI = "huihui_ai/Qwen4-abliterated:latest"  # so steht es auf dem Server: das unzensierte Modell ist das Hauptmodell
MODELLE = {FREI: {"size": 23_000_000_000, "ps": "35B", "cap": ["completion", "vision", "tools"]}}
lokal, netz = [], []
wie = {"warte": 0.0, "text": "", "fehler": 0, "stueck": 1, "pause": 0.0}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/api/tags":
            return self._send(200, {"models": [{"name": n, "size": m["size"], "details": {"parameter_size": m["ps"]}} for n, m in MODELLE.items()]})
        if p == "/api/ps":
            return self._send(200, {"models": [{"name": n} for n in MODELLE]})
        self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        p = urlparse(self.path).path
        if p == "/api/show":
            return self._send(200, {"capabilities": MODELLE[body["model"]]["cap"], "details": {}, "model_info": {"x.context_length": 131072}})
        if p == "/api/chat":
            lokal.append(body)
            if wie["fehler"]:
                return self._send(wie["fehler"], {"error": "kaputt"})
            time.sleep(wie["warte"])
            try:
                self.send_response(200)
                self.end_headers()
                for i in range(wie["stueck"]):
                    self.wfile.write(json.dumps({"message": {"content": wie["text"] or "Lokal hier. "}, "done": i == wie["stueck"] - 1}).encode() + b"\n")
                    self.wfile.flush()
                    time.sleep(wie["pause"])
            except OSError:
                pass
            return
        if p == "/v1/chat/completions":
            netz.append(body)
            if body.get("stream"):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'data: {"choices":[{"delta":{"content":"Internet hier."}}]}\n\ndata: [DONE]\n\n')
                return
            return self._send(200, {"choices": [{"message": {"content": '{"a": 1}' if "JSON" in str(body) else "Internet hier."}}]})
        netz.append({"pfad": p})
        self._send(404, {})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ.update(JARVIS_OLLAMA=BASE, JARVIS_MODEL=FREI, JARVIS_OLLAMA_REGISTRY=BASE)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

for x in h.AI_PRESETS.values():  # keine echte Internet-KI erreichbar
    x["url"] = BASE + "/v1"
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


def neu():
    lokal.clear()
    netz.clear()
    wie.update(warte=0.0, text="", fehler=0, stueck=1, pause=0.0)


async def frag(text, **kw):
    return await h.ai_chat([{"role": "user", "content": text}], **kw)


async def put(b):
    r = await h.j_ki_aufgaben_put(Req(b))
    return r.status_code, json.loads(r.body)


async def main():
    h._db_init()
    await h._ollama_installed_refresh(0)
    s = h._secrets_load()  # wie bei Sven: Claude vorne, alles eingerichtet
    s.update(ai_order="anthropic,gemini,lokal", ai_anthropic_key="k", ai_anthropic_model="claude", ai_gemini_key="k", ai_gemini_model="gemini",
             ai_openai_key="k", ai_openai_model="gpt")
    h._secrets_save(s)
    h._kv_set("model_bench", {FREI: {"tempo": 9.0, "werkzeuge": True, "bild": True, "ok": True, "staerke": 4, "t": 1}})

    # Umstellung nach dem Update, genau einmal
    h._kv_set("ki_aufgaben", {"code": "anthropic", "text": "lokal"})
    check("Server antwortet" in h._ki_umstellung() and h._ki_modus() == "sparsam", "nach dem Update gilt Lokal zuerst")
    check(h._kia_wahl()["code"] == "auto" and h._kia_wahl()["text"] == "lokal" and h._kv_get("ki_aufgaben_alt", {})["code"] == "anthropic",
          "feste Internet-Wahl wird Automatisch, lokale bleibt, alte Wahl gemerkt")
    check(h._ki_umstellung() == "", "Umstellung nur einmal")

    # Lokal zuerst: das (unzensierte) Hauptmodell macht alles, obwohl Claude in der Reihenfolge vorne steht
    await h.ki_aufgaben_status()
    for k in h._KIA_IDS:
        p = h.ki_aufgabe_pick(k)
        check(p["lokal"] and not p["ersatz"].get("lokal", True), f"{k}: {p['name']} ({p['grund']}), Ersatz {p['ersatz'].get('name')}")
    neu()
    for t in ("Hallo", "Fasse diese Notizen zusammen", "Ein Text ohne klare Aufgabe"):
        await frag(t)
    check(len(lokal) == 3 and not netz, "interne Fragen bleiben auf dem Server")
    check(h._secrets_load()["ai_order"] == "anthropic,gemini,lokal", "gespeicherte Reihenfolge unverändert")
    check(h._hist_ai_local_first(), "Verlauf-Suche fragt auch lokal zuerst")

    # Einspringen: Fehler, kaputtes JSON, zu langsam
    neu()
    wie["fehler"] = 500
    r = await frag("Hallo")
    check(r.get("provider") == "anthropic", f"lokal kaputt -> Claude springt ein {r}")
    neu()
    wie["text"] = "kein json"
    r = await frag("Ordne ein, antworte als JSON", json_mode=True)
    check(len(lokal) == 1 and r.get("provider") == "anthropic", "unbrauchbares JSON -> Internet-KI")
    wie["text"] = '{"ok": true}'
    r = await frag("Ordne ein, antworte als JSON", json_mode=True)
    check(r.get("source") == "lokal", "brauchbares JSON bleibt lokal")
    neu()
    alt = h._ki_warte
    h._ki_warte = lambda: 0.4
    wie["warte"] = 1.2
    r = await frag("Hallo")
    check(r.get("provider") == "anthropic" and not h._ki_oft_zu_lang(FREI), "zu langsam -> Claude springt ein, einmal ist keinmal")
    await frag("Hallo")
    await frag("Hallo")
    p = h.ki_aufgabe_pick("chat")
    check(h._ki_oft_zu_lang(FREI) and not p["lokal"] and "zu langsam" in p["grund"], f"dreimal zu langsam -> Gespräche bis morgen woanders: {p['grund']}")
    check(h.ki_aufgabe_pick("hintergrund")["lokal"], "Hintergrund-Arbeit bleibt trotzdem lokal")
    h._ki_warte = alt
    h._kv_set("ki_zu_lang", {})

    # Hintergrund macht Platz, wenn jemand wartet
    neu()
    wie.update(stueck=8, pause=0.05)
    bg = asyncio.create_task(frag("Fasse diese Notizen zusammen"))
    await asyncio.sleep(0.15)
    h._ki_live["n"] += 1
    await asyncio.sleep(0.6)
    fertig = bg.done()
    h._ki_live["n"] -= 1
    r = await bg
    check(not fertig and r.get("source") == "lokal" and len(lokal) == 2 and not netz, "Hintergrund-Arbeit wartet auf Gespräche und läuft danach neu")
    check(h._ki_live["n"] == 0, "Zähler der wartenden Gespräche geht auf")

    # Internet je Aufgabe verbieten
    code, j = await put({"aufgabe": "text", "netz": False})
    a = {x["id"]: x for x in j["aufgaben"]}
    check(code == 200 and a["text"]["netz"] is False and not a["text"]["jetzt"]["ersatz"] and a["chat"]["netz"], "Texte: kein Internet-Ersatz")
    neu()
    wie["fehler"] = 500
    r = await frag("Schreib eine Mail an meinen Chef wegen Urlaub")
    check(not r.get("text") and not netz, "Texte bleiben auf dem Server, auch wenn er scheitert")
    code, j = await put({"aufgabe": "text", "ki": "anthropic"})
    check(code == 200 and h._ki_netz_ok("text") and h.ki_aufgabe_pick("text")["id"] == "anthropic", "Internet-KI fest wählen erlaubt sie wieder")
    await put({"aufgabe": "text", "ki": "auto"})

    # Einmalig per Satz
    E = h._ki_einmal_erkennen
    check(E("Frag Claude, wie das geht") == "anthropic" and E("Jarvis, frag mal Gemini nach dem Wetter") == "gemini"
          and E("Antworte lokal: Wer bin ich?") == "lokal" and E("Frag die Internet-KI, was neu ist") == "netz", "Frag Claude / antworte lokal erkannt")
    check(not E("Nimm Claude fürs Programmieren") and not E("Frag Anna, ob sie kommt") and not E("Was macht Claude?"), "andere Sätze nicht")
    for satz, soll in (("Wie geht es dir?", "lokal"), ("Frag Claude, wie es ihm geht", "netz")):
        neu()
        async for _ in h.agent_events([{"role": "user", "content": satz}], {"dev": "t", "text": satz, "system": "Du bist Jarvis."}, True):
            pass
        check((len(netz) > 0) == (soll == "netz") and (len(lokal) > 0) == (soll == "lokal"), f"Gespräch „{satz}“ -> {soll} (lokal {len(lokal)}, netz {len(netz)})")

    # Nur lokal: nichts geht raus, nirgends
    code, j = await put({"modus": "lokal"})
    M = {m["id"]: m for m in j["modelle"]}
    check(code == 200 and j["modus"] == "lokal" and M["anthropic"]["gesperrt"] and not M["anthropic"]["selbst_aus"], "Nur lokal: Internet-KIs gesperrt")
    neu()
    wie["fehler"] = 500
    await frag("Hallo")
    check(not h._ai_confs() and h._emb_chain(h._secrets_load()) in ([], ["lokal"]), f"keine Internet-KI, Gedächtnis lokal {h._emb_chain(h._secrets_load())}")
    check(await h._gemini_file_text(b"x", "application/pdf", "Text") == "" and not await h.web_search("Wetter"), "Dateien und Websuche gehen nicht raus")
    check("Nur lokal" in (await h.TOOLS["websuche"]["fn"]({"frage": "x"}, {}))["fehler"], "Websuche sagt, warum sie nicht geht")
    check(not netz, f"kein einziger Aufruf ins Internet {netz}")
    check(h._emb_ziel(h._secrets_load()).startswith("ollama:"), "Gedächtnis wird lokal neu eingelesen")
    code, j = await put({"aufgabe": "code", "ki": "anthropic"})
    check(code == 400 and "Nur lokal" in j["detail"], "Internet-KI wählen: klare Meldung")

    # Beste Antwort
    await put({"modus": "beste"})
    check(h.ki_aufgabe_pick("chat")["id"] == "anthropic" and h.ki_aufgabe_pick("hintergrund")["lokal"], "Beste Antwort: Claude im Gespräch, Hintergrund lokal")
    code, _ = await put({"modus": "quatsch"})
    check(code == 400 and (await put({"warte": 7}))[0] == 400 and (await put({"warte": 180}))[0] == 200 and h._ki_warte() == 180, "falsche Werte abgelehnt")

    # Passende KI je Aufgabe: ein geladenes, getestetes Programmier-Modell übernimmt nur das Programmieren
    await put({"modus": "sparsam"})
    a = {x["id"]: x for x in (await h.ki_aufgaben_status())["aufgaben"]}
    check(a["code"]["tipp"] and "coder" in a["code"]["empfohlen"]["id"], f"Tipp fürs Programmieren: {a['code']['empfohlen']}")
    MODELLE["qwen3.5:4b"] = {"size": 3_400_000_000, "ps": "4.7B", "cap": ["completion", "vision", "tools"]}
    await h._ollama_installed_refresh(0)
    b = h._kv_get("model_bench", {})
    h._kv_set("model_bench", {**b, "qwen3.5:4b": {"tempo": 14.0, "werkzeuge": True, "bild": True, "ok": True, "staerke": 2, "t": 1}})
    check(all(h.ki_aufgabe_pick(k)["id"] == "lokal" for k in ("code", "denken", "text", "chat")), "kleines schnelles Modell verdrängt das starke nicht")
    MODELLE.pop("qwen3.5:4b")
    CODER = "qwen3-coder:30b"
    MODELLE[CODER] = {"size": 19_000_000_000, "ps": "30B", "cap": ["completion", "tools"]}
    await h._ollama_installed_refresh(0)
    check(h.ki_aufgabe_pick("code")["id"] == "lokal", "ungetestetes Modell verdrängt das Hauptmodell nicht")
    b = h._kv_get("model_bench", {})
    h._kv_set("model_bench", {**b, CODER: {"tempo": 9.0, "werkzeuge": True, "bild": False, "ok": True, "staerke": 4, "t": 1}})
    await h.ki_aufgaben_status()
    check(h.ki_aufgabe_pick("code")["id"] == f"ollama:{CODER}" and h.ki_aufgabe_pick("chat")["id"] == "lokal"
          and h.ki_aufgabe_pick("text")["id"] == "lokal", "getestet: Programmieren macht der Spezialist, Rest das Hauptmodell")
    code, _ = await put({"aufgabe": "code", "ki": "lokal"})
    check(code == 200 and h.ki_aufgabe_pick("code")["id"] == "lokal" and h.ki_aufgabe_pick("code")["wie"] == "fest", "feste Wahl gilt immer")
    await put({"aufgabe": "code", "ki": "auto"})
    MODELLE.pop(CODER)
    h._kv_set("model_bench", b)
    await h._ollama_installed_refresh(0)

    # Kein lokales Modell -> Warnung mit Knopf; Knöpfe wirken
    await put({"modus": "sparsam"})
    s = h._secrets_load()
    s["ai_off"] = "lokal"
    h._secrets_save(s)
    h._kv_set("assist_settings", {"local_tools": False})
    w = {x["aktion"] for x in (await h.ki_aufgaben_status())["warnungen"]}
    check("lokal_an" in w, f"ausgeschaltete lokale KI wird gemeldet {w}")
    r = await h.j_ki_beheben(Req({"aktion": "lokal_an"}))
    w = {x["aktion"] for x in json.loads(r.body)["warnungen"]}
    check("lokal_an" not in w and "werkzeuge_an" in w, "Einschalten wirkt, Werkzeuge als nächstes")
    r = await h.j_ki_beheben(Req({"aktion": "werkzeuge_an"}))
    check(not json.loads(r.body)["warnungen"] and h._as_settings()["local_tools"], f"Werkzeuge an, alles gut {json.loads(r.body)['warnungen']}")

    # Zahlen und Sprache
    z = h.ki_statistik()
    check(z["lokal"] > 0 and z["netz"] > 0 and z["gesamt"] == z["lokal"] + z["netz"], f"Zahlen: {z['lokal']} Server, {z['netz']} Internet")
    T = h.TOOLS["ki_aufgaben"]["fn"]
    check("Server" in (await T({"aktion": "statistik"}, {}))["meldung"], "Sprache: Statistik")
    await T({"aktion": "modus", "ki": "nur lokal"}, {})
    check(h._ki_modus() == "lokal", "Sprache: nur lokal")
    await T({"aktion": "modus", "ki": "lokal zuerst"}, {})
    check(h._ki_modus() == "sparsam", "Sprache: lokal zuerst")
    await T({"aktion": "internet_aus", "aufgabe": "Bilder"}, {})
    check(not h._ki_netz_ok("bild"), "Sprache: Bilder nie ins Internet")
    await T({"aktion": "internet_an", "aufgabe": "Bilder"}, {})
    check(h._ki_netz_ok("bild"), "Sprache: Bilder wieder erlaubt")
    await h.TOOLS["ki_reihenfolge"]["fn"]({"aktion": "setzen", "reihenfolge": "Claude, lokal"}, {})
    check(h._ki_modus() == "beste", "Sprache: Claude nach vorne = Beste Antwort")


asyncio.run(main())
srv.shutdown()
print()
if fehler:
    print("FEHLER:\n  " + "\n  ".join(fehler))
    sys.exit(1)
print("Alles OK")
