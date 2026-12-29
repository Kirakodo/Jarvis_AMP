"""KI-Modell je Chat: fest gewählt heißt nur dieses Modell (Server oder ein bestimmtes Cloud-Modell), ehrliche Absage statt Ersatz,
Automatisch wie bisher, Unterhaltungen merken sich die Wahl, Orte ohne Eingabefeld, Sprache, Eigenheiten neuer Modelle. Attrappen."""
import asyncio
import base64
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
tmp = Path(tempfile.mkdtemp(prefix="hud-mw-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
PW = "geheimes-passwort-123"
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_HUD_PASSWORD=PW, JARVIS_NEMOTRON_AUTO="0", JARVIS_UNZENSIERT_AUTO="0", JARVIS_CODEMODELL_AUTO="0",
                  JARVIS_KI_MESSEN_AUTO="0", JARVIS_QWEN4_AUTO="0", JARVIS_TURBO_AUTO="0")
HAUPT, ZWEIT = "qwen3.5:9b", "gemma4:12b"
MODELLE = [HAUPT, ZWEIT]
CLOUD = ["claude-opus-5-6", "claude-opus-4-6", "claude-sonnet-5-6", "claude-haiku-4-5-20251001"]
CLOUD_AN = [200]
lokal, netz = [], []
wie = {"lokal": 200, "netz": 200}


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
            return self._send(200, {"models": [{"name": n, "size": 9_000_000_000, "details": {"parameter_size": "9B"}} for n in MODELLE]})
        if p == "/api/ps":
            return self._send(200, {"models": [{"name": n} for n in MODELLE]})
        if p == "/v1/models":
            return self._send(CLOUD_AN[0], {"data": [{"id": i} for i in CLOUD]})
        self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        p = urlparse(self.path).path
        if p == "/api/show":
            return self._send(200, {"capabilities": ["completion", "tools"], "details": {}, "model_info": {"x.context_length": 131072}})
        if p == "/api/chat":
            lokal.append(body["model"])
            if wie["lokal"] != 200:
                return self._send(wie["lokal"], {"error": "kaputt"})
            return self._send(200, {"message": {"content": f"Hier {body['model']}."}, "done": True})
        if p == "/v1/chat/completions":
            netz.append(body)
            if wie["netz"] != 200:
                return self._send(wie["netz"], {"error": {"message": "Your credit balance is too low"}})
            if "temperature" in body and body["model"] == "neu-1":
                return self._send(400, {"error": {"message": "temperature is not supported with this model"}})
            t = f"Hier {body['model']}."
            if body.get("stream"):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": t}}]}).encode() + b"\n\ndata: [DONE]\n\n")
                return
            return self._send(200, {"choices": [{"message": {"content": t}}]})
        self._send(404, {})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ.update(JARVIS_OLLAMA=BASE, JARVIS_MODEL=HAUPT, JARVIS_OLLAMA_REGISTRY=BASE)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
h.ZIEL_CHAT = h.ZIEL_ORT = h.ZIEL_GEDANKE = 0   # Ausfälle hier sind von Dauer: gleich das Ende prüfen (Warten: zum_ziel_test.py)

for x in h.AI_PRESETS.values():
    x["url"] = BASE + "/v1"
fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


def neu():
    lokal.clear()
    netz.clear()
    wie.update(lokal=200, netz=200)
    h._ai_last_error.clear()


async def main():
    h._db_init()
    h._listen_init()
    await h._ollama_installed_refresh(0)
    s = h._secrets_load()
    s.update(ai_order="lokal,anthropic", ai_anthropic_key="k", ai_anthropic_model="claude-sonnet-5-6", ai_gemini_key="k", ai_gemini_model="gemini-3-flash")
    h._secrets_save(s)
    h._kv_set("ki_modus", "sparsam")
    h._kv_set("model_bench", {m: {"tempo": 12.0, "werkzeuge": True, "ok": True, "staerke": 4, "t": 1} for m in MODELLE})
    tr = h.httpx.ASGITransport(app=h.app, client=("127.0.0.1", 0))
    kopf = {"Authorization": "Basic " + base64.b64encode(f"jarvis:{PW}".encode()).decode(), "X-Jarvis-Device": "test"}
    c = h.httpx.AsyncClient(transport=tr, base_url="http://j", headers=kopf, timeout=60)

    async def chat(modell="", text="Erzähl mir bitte etwas Nettes"):
        r = await c.post("/j/chat/stream", json={"messages": [{"role": "user", "content": text}]}, headers={"X-Jarvis-Modell": modell} if modell else {})
        if r.headers["content-type"].startswith("application/json"):
            return r.json()
        ev = [json.loads(z[6:]) for z in r.text.splitlines() if z.startswith("data: ")]
        return next((e for e in ev if e["t"] in ("done", "local", "error")), {})

    neu()
    d = await chat()
    check(HAUPT in d["text"] and not netz, f"Automatisch: wie bisher der Server zuerst ({d.get('via')})")
    neu()
    d = await chat("ollama:" + ZWEIT)
    check(ZWEIT in d["text"] and set(lokal) == {ZWEIT} and not netz and "Gemma" in d["via"], f"fest Gemma: nur dieses Modell ({lokal}, {d['via']})")
    neu()
    d = await chat("anthropic:claude-opus-5-6")
    check("claude-opus-5-6" in d["text"] and {b["model"] for b in netz} == {"claude-opus-5-6"} and not lokal and d["via"].startswith("Opus 5.6"),
          f"fest ein bestimmtes Claude-Modell, obwohl Sonnet eingestellt ist ({d['via']})")
    check(all("temperature" not in b and b["max_tokens"] > 4000 for b in netz), "neue Claude-Modelle bekommen keine temperature und Platz zum Nachdenken")
    neu()
    d = await chat("anthropic", "Schreib mir ein Python-Skript")
    check({b["model"] for b in netz} == {"claude-sonnet-5-6"} and not lokal, "Anbieter ohne Modell nimmt das eingestellte, auch beim Programmieren")
    neu()
    d = await chat("anthropic:claude-opus-5-6", "Frag Gemini, wie es geht")
    check({b["model"] for b in netz} == {"gemini-3-flash"}, "„Frag Gemini“ gilt nur für diese eine Frage")

    # Fest heißt fest: kein Ersatz, ehrliche Absage
    neu()
    wie["lokal"] = 500
    d = await chat("ollama:" + ZWEIT)
    check("antwortet gerade nicht" in d["text"] and not netz and set(lokal) == {ZWEIT}, f"Server-Modell kaputt: kein Ersatz ({d['text'][:90]})")
    neu()
    wie["netz"] = 400
    d = await chat("anthropic:claude-opus-5-6")
    check("Guthaben" in d["text"] and not lokal and {b["model"] for b in netz} == {"claude-opus-5-6"}, f"Claude ohne Guthaben: Grund genannt ({d['text'][:90]})")
    r = (await c.post("/j/chat", json={"messages": [{"role": "user", "content": "Hallo du"}]}, headers={"X-Jarvis-Modell": "anthropic:claude-opus-5-6"})).json()
    check("Guthaben" in r.get("text", "") and not lokal, f"auch der Ersatzweg /j/chat bleibt beim gewählten Modell ({str(r)[:120]}, {lokal})")
    neu()
    d = await chat("ollama:gibtsnicht:1b")
    check("nicht auf dem Server geladen" in d["text"] and not lokal and not netz, "nicht geladenes Modell: klare Meldung")

    # Sperren gelten weiter
    neu()
    h._kv_set("ki_modus", "lokal")
    d = await chat("anthropic:claude-opus-5-6")
    check("Nur lokal" in d["text"] and not netz, "„Nur lokal“ sperrt auch eine fest gewählte Internet-KI")
    a = (await c.get("/j/ki/auswahl")).json()
    check(not any(g["name"] == "Claude" for g in a["gruppen"]) and any(x["name"] == "Claude" and "Nur lokal" in x["grund"] for x in a["nicht"]), "Auswahl lässt sie dann weg und nennt den Grund")
    h._kv_set("ki_modus", "sparsam")
    h._kv_set("ki_netz", {"chat": False})
    neu()
    d = await chat("anthropic:claude-opus-5-6")
    check("claude-opus-5-6" in d["text"], "„kein Einspringen beim Gespräch“ sperrt deine ausdrückliche Wahl nicht")
    h._kv_set("ki_netz", {})

    # Werkzeuge der lokalen KI aus: trotzdem das gewählte Modell
    neu()
    h._kv_set("assist_settings", {**h._as_settings(), "local_tools": False})
    d = await chat("ollama:" + ZWEIT)
    check(ZWEIT in d["text"] and set(lokal) == {ZWEIT} and not netz, "ohne Werkzeuge antwortet auch nur das gewählte Modell")
    h._kv_set("assist_settings", {**h._as_settings(), "local_tools": True})

    # Interne Aufrufe im gewählten Chat
    neu()
    tok = h._kc_setzen("anthropic:claude-opus-5-6")
    await h.ai_chat([{"role": "user", "content": "Fasse das Gedächtnis zusammen"}])
    check(not netz and lokal, "Hintergrund-Arbeit bleibt automatisch und kostet nichts extra")
    neu()
    await h.ai_chat([{"role": "user", "content": "Hallo"}], external=False)
    check(not netz and lokal, "was nicht ins Internet darf, geht auch jetzt nicht hin")
    st = await h.ki_aufgaben_status()
    check(all(x["jetzt"].get("wie") != "chat" for x in st["aufgaben"]), "Einstellungen zeigen weiter die allgemeine Wahl")
    h._KI_CHAT.reset(tok)
    tok = h._kc_setzen("ollama:" + ZWEIT)
    neu()
    await h.ai_chat([{"role": "user", "content": "Hallo"}], external=False)
    check(set(lokal) == {ZWEIT}, "interner Aufruf ohne Internet nimmt das gewählte Server-Modell")
    h._KI_CHAT.reset(tok)
    check(h._secrets_load()["ai_order"] == "lokal,anthropic", "gespeicherte Reihenfolge unverändert")
    check(h._kc_id() == "" and h._kc_wahl() == ("", ""), "nach der Anfrage gilt wieder Automatisch")
    tok = h._KI_CHAT.set(("anthropic", h.time.time() - 4 * 3600))
    check(h._kc_id() == "", "geerbte Wahl läuft ab")
    h._KI_CHAT.reset(tok)
    check(not h.kc_gueltig("böse\nzeile") and not h.kc_gueltig("lokal; x") and h.kc_gueltig("ollama:huihui_ai/Qwen4-abliterated:latest"), "nur bekannte Formen gelten")

    # Unbekannte Eigenheit wird aus der Fehlermeldung gelernt
    neu()
    conf = {"provider": "custom", "url": BASE + "/v1", "key": "k", "model": "neu-1"}
    t = await h._ai_call(conf, [{"role": "user", "content": "x"}], 50, 0.5, 10)
    t2 = "".join([p async for p in h._ai_stream(dict(conf, provider="openrouter"), [{"role": "user", "content": "x"}], 50, 0.5, 10)])
    check(t == t2 == "Hier neu-1." and len(netz) == 4, "lehnt ein Modell temperature ab, fragt Jarvis gleich passend neu")

    # Auswahl
    h._kc_weg.clear()  # vorhin abgestürzt (Attrappe)
    a = (await c.get("/j/ki/auswahl")).json()
    g = {x["name"]: [e["name"] for e in x["eintraege"]] for x in a["gruppen"]}
    check(g["Claude"][0] == "Sonnet 5.6" and {"Opus 5.6", "Opus 4.6", "Haiku 4.5"} <= set(g["Claude"]), f"alle Claude-Modelle mit lesbarem Namen {g['Claude']}")
    check(len(g["Dein Server"]) == 2 and a["gruppen"][0]["eintraege"][0]["id"] == "ollama:" + HAUPT, f"Server-Modelle {g['Dein Server']}")
    check("ChatGPT" not in g and {"name": "ChatGPT", "grund": "Schlüssel fehlt"} in a["nicht"], "ChatGPT ohne Schlüssel steht nicht in der Liste")

    # Nur was wirklich geht
    async def namen():
        x = (await c.get("/j/ki/auswahl")).json()
        return {e["name"] for g in x["gruppen"] for e in g["eintraege"]}, {e["name"]: e["grund"] for e in x["nicht"]}
    neu()
    wie["netz"] = 400
    await chat("anthropic:claude-opus-5-6")
    da, nicht = await namen()
    check("Opus 5.6" not in da and nicht.get("Claude") == "Guthaben aufgebraucht", f"Claude ohne Guthaben verschwindet ({nicht})")
    neu()
    await chat("anthropic:claude-opus-5-6")
    check("Opus 5.6" in (await namen())[0], "Claude antwortet wieder: steht wieder da")
    wie["lokal"] = 500
    await chat("ollama:" + ZWEIT)
    da, nicht = await namen()
    check("Gemma 4 (12B)" not in da and "Qwen 3.5 (9B)" in da and nicht.get("Gemma 4 (12B)") == "zuletzt abgestürzt", f"abgestürztes Server-Modell verschwindet ({nicht})")
    h._kc_weg.clear()
    neu()
    h._kv_set("model_bench", {ZWEIT: {"ok": False, "tempo": 0.0}})
    check("Gemma 4 (12B)" not in (await namen())[0], "Server-Modell, das den Test nicht bestanden hat, fehlt")
    h._kv_set("model_bench", {})
    inst = h._ollama_inst["names"]
    MODELLE.remove(HAUPT)
    h._ollama_inst["t"] = 0
    da, _n = await namen()
    check("Qwen 3.5 (9B)" not in da, f"nicht geladenes Hauptmodell fehlt ({da})")
    MODELLE.insert(0, HAUPT)
    h._ollama_inst["t"] = 0
    await namen()
    check(h._ollama_inst["names"] == inst or HAUPT in h._ollama_inst["names"], "wieder geladen: wieder da")
    h._kc_cache.clear()
    CLOUD_AN[0] = 401
    da, nicht = await namen()
    check("Opus 5.6" not in da and nicht.get("Claude") == "Schlüssel wird nicht angenommen", f"falscher Schlüssel: Claude fehlt ({nicht})")
    CLOUD_AN[0] = 200
    h._kc_cache.clear()
    check("Opus 5.6" in (await namen())[0], "richtiger Schlüssel: Claude ist da")

    # Unterhaltungen
    await c.put("/j/convs", json={"convs": [{"id": 5, "title": "A", "ts": 5, "msgs": [], "modell": "anthropic:claude-opus-5-6", "mname": "Opus 5.6"},
                                            {"id": 6, "title": "B", "ts": 6, "msgs": [], "modell": "<script>"}]})
    v = {x["id"]: x for x in (await c.get("/j/convs")).json()["convs"]}
    check(v[5].get("modell") == "anthropic:claude-opus-5-6" and v[5]["mname"] == "Opus 5.6" and "modell" not in v[6], "Unterhaltung merkt sich ihr Modell auf allen Geräten")

    # Sprache
    async def sag(t, modell="", dev="test"):
        return (await c.post("/j/intent", json={"text": t}, headers={"X-Jarvis-Device": dev, **({"X-Jarvis-Modell": modell} if modell else {})})).json()
    for t, soll in (("Nimm für diesen Chat Opus", "anthropic:claude-opus-5-6"), ("Nimm Opus 4.6 für diesen Chat", "anthropic:claude-opus-4-6"),
                    ("Jarvis, benutze in diesem Chat nur noch Claude", "anthropic:claude-sonnet-5-6"), ("Stell den Chat auf Gemma", "ollama:" + ZWEIT),
                    ("Antworte in diesem Chat nur mit lokal", "ollama:" + HAUPT), ("Chat wieder automatisch", "auto"), ("Stell den Chat auf automatisch", "auto")):
        r = await sag(t)
        check((r.get("chatmodell") or {}).get("id") == soll, f"„{t}“ -> {(r.get('chatmodell') or {}).get('id')} ({r.get('say')})")
    r = await sag("Welches Modell nutzt dieser Chat?", "anthropic:claude-opus-5-6")
    check("Opus 5.6" in r.get("say", ""), f"Frage nach dem Modell: {r.get('say')}")
    r = await sag("Nimm für diesen Chat ChatGPT")
    check(r.get("handled") and "Schlüssel fehlt" in r["say"] and "chatmodell" not in r, f"nicht verfügbar: {r.get('say')}")
    r = await h.phase2_intent("Nimm Claude fürs Programmieren", "test")
    check("chatmodell" not in (r or {}), "„fürs Programmieren“ bleibt die allgemeine Einstellung")
    check("chat_modell" in next(b for b in h.TOOL_BEREICHE if b[0] == "kimodelle")[2], "Werkzeug für freie Formulierungen ist da")

    # Orte ohne Eingabefeld
    r = await c.put("/j/ki/orte", json={"ort": "ha", "modell": "ollama:" + ZWEIT})
    neu()
    x = await h._ha_assist_run("Erzähl etwas", [{"role": "user", "content": "Erzähl etwas"}])
    check(r.status_code == 200 and ZWEIT in x["text"] and set(lokal) == {ZWEIT}, f"Home Assistant nimmt sein Modell ({x['text']})")
    neu()
    x = await h._ha_assist_run("Erzähl etwas", [{"role": "user", "content": "Erzähl etwas"}], dev=h.SMS_DEV)
    check(HAUPT in x["text"], "SMS bleibt automatisch")
    r = await h.phase2_intent("Nimm für diesen Chat Opus", h.TEL_DEV)
    check(h.kc_orte().get("telefon") == "anthropic:claude-opus-5-6" and "Telefon" in r["say"], f"am Telefon gesagt: {r['say']}")
    check((await c.put("/j/ki/orte", json={"ort": "mond", "modell": "auto"})).status_code == 400, "unbekannter Ort wird abgelehnt")
    await c.aclose()


asyncio.run(main())
srv.shutdown()
print(f"\n{len(fehler)} Fehler" if fehler else "\nAlles gut")
sys.stdout.flush()
os._exit(1 if fehler else 0)
