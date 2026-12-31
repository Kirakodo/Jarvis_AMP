"""Bezahlte KI: ein Schalter je Stelle, Abgleich mit devsven.de, eigene Schlüssel (/api/ki/v1). Alles nachgebaut, kein Netz nötig.
Aufruf: python tests/ki_schalter_test.py
"""
import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-kis-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_HUD_PASSWORD="geheimes-passwort-123", JARVIS_NEMOTRON_AUTO="0", JARVIS_UNZENSIERT_AUTO="0", JARVIS_KI_MESSEN_AUTO="0")
STD = "qwen3.5:4b"
ollama, netz = [], []


class Attrappe(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._send({"models": [{"name": STD, "size": 3_400_000_000, "details": {}}]} if self.path == "/api/tags" else {"data": [{"id": "gemini-test"}]})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path == "/api/show":
            return self._send({"capabilities": ["completion", "vision", "tools"], "details": {}, "model_info": {}})
        if self.path == "/api/chat":
            ollama.append(d)
            return self._send({"message": {"content": "<think>x</think>" + ('{"ok": true}' if d.get("format") else "lokal")}, "done": True, "done_reason": "stop", "prompt_eval_count": 7, "eval_count": 3})
        netz.append(self.path)
        if "kaputt" in (self.headers.get("Authorization") or ""):
            return self._send({"error": {"message": "weg"}}, 500)
        self._send({"choices": [{"message": {"content": "aus dem Netz, lang genug"}}]})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Attrappe)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASIS = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ.update(JARVIS_OLLAMA=BASIS, JARVIS_MODEL=STD)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = 0


def check(ok, name):
    global fehler
    print(("OK    " if ok else "FEHLT ") + name)
    fehler += 0 if ok else 1


async def main():
    h._db_init()
    for p in h.AI_PRESETS:
        h.AI_PRESETS[p]["url"] = BASIS + "/v1"
    s = h._secrets_load()
    s.update(ai_gemini_key="AIza" + "a" * 35, ai_gemini_model="gemini-test", elevenlabs_key="el-key", chat_external=True)
    h._secrets_save(s)
    h._kv_set("ki_modus", "beste")
    frage = [{"role": "user", "content": "Wie geht es dir?"}]
    echt_dsv = h._dsv_call

    check(all(h.kis_an(x) for x in h._KIS_NAME), "ohne Umstellung bleibt alles wie bisher")
    check((await h.ai_chat(frage)).get("provider") == "gemini" and netz, "vorher antwortet die bezahlte KI")

    h.kis_alles_aus()
    netz.clear()
    check(not any(h.kis_an(x) for x in h._KIS_NAME), "Alles aus")
    r = await h.ai_chat(frage)
    check(r.get("text") == "lokal" and not netz, f"Gespräch bleibt auf dem Server: {r}")
    check(not h._ai_confs(), "ohne Aufgabe gibt es keine Zugangsdaten")
    check(await h.web_search("Wetter") is None and not netz, "Websuche aus")
    check(await h._ai_call({"provider": "gemini", "url": BASIS + "/v1", "model": "x", "key": "k"}, frage, 10, 0, 5) is None and not netz, "auch mit alten Zugangsdaten geht nichts hinaus")
    check(h._emb_chain(h._secrets_load()) == ["lokal"], "Suche im Gedächtnis rechnet auf dem Server")
    try:
        await h._irisch_el("Hallo", 1.0)
        check(False, "ElevenLabs aus")
    except LookupError:
        check(True, "ElevenLabs aus, nächste Stimme übernimmt")
    for name, f in (("Avatar", lambda: h.av_make_image("ich", "am Strand")), ("Claude-Auftrag", lambda: h._ma("POST", "sessions", {}, key="x"))):
        try:
            await f()
            check(False, name + " aus")
        except RuntimeError as exc:
            check("ausgeschaltet" in str(exc), f"{name} aus: {exc}")
    check(not h._sx_llm()["ok"], "Sicherheitstest aus")

    # eine Stelle an: nur sie
    h.kis_setzen("mails", True)
    gesehen = {}

    async def spion(m, acc=None):
        gesehen["mail"] = bool(h._ai_confs())
        return {}
    alt = h._mail_classify
    h._mail_classify = spion
    h._kis_tor("_mail_classify", "mails")
    await h._mail_classify({})
    check(gesehen["mail"] and not h._ai_confs(), "Mails an: nur dort hilft die bezahlte KI")
    h.kis_setzen("mails", False)
    h.kis_setzen("hintergrund", True)
    await h._mail_classify({})
    check(not gesehen["mail"], "Mails aus gilt, auch wenn Hintergrund-Arbeit an ist")
    h._mail_classify = alt
    h.kis_alles_aus()
    h.kis_setzen("chat", True)
    netz.clear()
    check((await h.ai_chat(frage)).get("provider") == "gemini" and netz, "Gespräch wieder an")
    h.kis_setzen("chat", False)
    netz.clear()
    check((await h.ki_key_test("gemini"))["ok"] and netz, "Schlüssel testen geht auch bei Alles aus")

    # Abgleich
    post, antwort = [], {}

    async def dsv(x, aktion, timeout=0, pfad="", **kw):
        post.append((pfad, kw))
        return {"ok": True, "schalter": antwort}
    h._dsv_call = dsv
    s = h._secrets_load()
    s["systems"] = [{"id": "d1", "type": "devsven", "url": "https://devsven.example", "name": "devsven", "password": "x" * 40}]
    h._secrets_save(s)
    h._kv_set("ki_schalter_aus", 0)
    h.kis_setzen("mails", True)
    check(await h.kis_abgleich() and not h.kis_an("mails") and h._kv_get("ki_schalter_aus"), "erster Abgleich stellt einmalig alles aus")
    pfad, kw = post[-1]
    check(pfad.endswith("/ki_schalter.php") and kw["wer"] == "jarvis" and len(kw["liste"]) == len(h.KIS_STELLEN), "Liste geht an devsven.de")
    ok = all(len(e["name"]) <= 60 and len(e["text"]) <= 200 and len(e["gruppe"]) <= 40 and len(e["ki"]) <= 80 and isinstance(e["an"], bool) for e in kw["liste"])
    check(ok and "AIza" not in json.dumps(kw), "Texte passen, keine Schlüssel dabei")
    antwort.update(mails={"an": True, "t": int(time.time()) + 5}, chat={"an": True, "t": int(time.time()) + 5}, tagebuch={"an": True, "t": 5}, quatsch={"an": True, "t": 9e9})
    await h.kis_abgleich()
    check(h.kis_an("mails") and h.kis_an("chat") and not h.kis_an("tagebuch"), "neuere Schalter von devsven.de gelten, ältere nicht")
    h.ki_netz_setzen("denken", True)
    e = next(x for x in h.kis_liste() if x["id"] == "denken")
    check(e["an"] and e["t"] >= time.time() - 5, "Umstellen bei „KI je Aufgabe“ zählt mit neuer Zeit")

    async def weg(*a, **k):
        raise h.DsvError("nicht erreichbar")
    h._dsv_call = weg
    check(await h.kis_abgleich() is False and h.kis_an("mails"), "devsven.de weg: Schalter bleiben")
    h._dsv_call = echt_dsv

    # Haupt-KI und Ausfall-KIs je Stelle (Sven 31.12.)
    check("ionos" in h.AI_PRESETS and "apinex" not in h.AI_PRESETS and list(h.AI_PRESETS)[-1] == "custom", "IONOS ist wählbar, APInex nur über die Gratis-KIs mit Sperre für Privates")
    s = h._secrets_load()
    s.update(ai_openrouter_key="sk-or-" + "b" * 30, ai_openrouter_model="or-test", ai_ionos_key="eyJ" + "c" * 60, ai_ionos_model="ionos-test")
    h._secrets_save(s)
    h.kis_alles_aus()
    h.kis_setzen("chat", True)
    check([k["id"] for k in h.kis_kis()] == ["gemini", "openrouter", "ionos"], f"Auswahl zeigt nur eingerichtete KIs: {h.kis_kis()}")
    e = {x["id"]: x for x in h.kis_liste()}
    check(e["chat"]["wahl"] == [] and "wahl" not in e["stimme"] and "wahl" not in e["websuche"], "Wahl nur, wo jede KI antworten kann")
    check(h.kis_wahl_setzen("chat", ["ionos", "openrouter", "ionos"]) and h.kis_wahl("chat") == ["ionos", "openrouter"], "Wahl gespeichert, doppelte fallen weg")
    check(not h.kis_wahl_setzen("mails", ["apinex"]), "APInex ist für keine Stelle wählbar, Mails & Co. gehen nie dorthin")
    check(not h.kis_wahl_setzen("chat", ["quatsch"]) and not h.kis_wahl_setzen("stimme", ["gemini"]), "unbekannte KI oder Stelle abgelehnt")
    check(h.kis_an("chat"), "Wählen lässt den Schalter, wie er ist")
    r = await h.ai_chat(frage)
    check(r.get("provider") == "ionos", f"Haupt-KI antwortet: {r.get('provider')}")
    p = h.ki_aufgabe_pick("chat")
    check(p.get("id") == "ionos" and p.get("ersatz", {}).get("id") == "openrouter" and p.get("wie") == "fest", f"Anzeige nennt Wahl und Ersatz: {p}")
    s = h._secrets_load()
    s["ai_ionos_key"] = "kaputt" + "c" * 60
    h._secrets_save(s)
    r = await h.ai_chat(frage)
    check(r.get("provider") == "openrouter", f"Haupt-KI fällt aus, Ausfall-KI antwortet: {r.get('provider')}")
    s = h._secrets_load()
    s["ai_openrouter_key"] = "kaputt" + "b" * 30
    h._secrets_save(s)
    netz.clear()
    r = await h.ai_chat(frage)
    check(r.get("text") == "lokal" and len(netz) == 2, f"alle gewählten aus: der Server antwortet, Gemini wird nicht gefragt: {r.get('provider')} {netz}")
    s = h._secrets_load()
    s.update(ai_ionos_key="eyJ" + "c" * 60, ai_openrouter_key="sk-or-" + "b" * 30)
    h._secrets_save(s)
    h.kis_wahl_setzen("mails", ["openrouter"])
    h.kis_setzen("mails", True)
    gesehen = {}

    async def spion2(m, acc=None):
        gesehen["mail"] = [c["provider"] for c in h._ai_confs()]
        return {}
    alt = h._mail_classify
    h._mail_classify = spion2
    h._kis_tor("_mail_classify", "mails")
    await h._mail_classify({})
    h._mail_classify = alt
    check(gesehen["mail"] == ["openrouter"], f"Automatik nimmt nur die gewählte KI: {gesehen}")
    h.kis_setzen("chat", False)
    check((await h.ai_chat(frage)).get("text") == "lokal", "Schalter aus gilt weiter, auch mit Wahl")
    h.kis_alles_aus()
    check(h.kis_wahl("chat") == ["ionos", "openrouter"] and not h.kis_an("chat"), "Alles aus behält die Auswahl")
    h.kis_setzen("chat", True)
    check(h.kis_wahl("chat") == ["ionos", "openrouter"], "Schalten behält die Auswahl")
    post.clear()
    antwort.clear()
    antwort.update(chat={"an": True, "t": int(time.time()) + 9, "wahl": ["gemini", "quatsch", "ionos"]}, text={"an": False, "t": 3, "wahl": ["gemini"]})
    h._dsv_call = dsv
    await h.kis_abgleich()
    h._dsv_call = echt_dsv
    kw = post[-1][1]
    check([k["id"] for k in kw["kis"]] == ["gemini", "openrouter", "ionos"] and next(x for x in kw["liste"] if x["id"] == "chat")["wahl"] == ["ionos", "openrouter"], "Abgleich meldet KIs und Wahl")
    check(h.kis_wahl("chat") == ["gemini", "ionos"] and h.kis_wahl("text") == [], f"neuere Wahl von devsven.de gilt, ältere nicht: {h.kis_wahl('chat')}")
    h.kis_wahl_setzen("chat", [])
    check((await h.ai_chat(frage)).get("provider") == "gemini", "ohne Wahl entscheidet Jarvis wie bisher")
    n = h._kik_uebernehmen({"apinex": {"key": "sk-apx-" + "d" * 30, "t": 9.0}, "ionos": {"key": "eyJ" + "e" * 900, "t": 9.0}, "openai": {"key": "sk-" + "f" * 30, "t": 9.0}})
    s = h._secrets_load()
    check(sorted(n) == ["apinex", "ionos"] and s["ai_apinex_key"].startswith("sk-apx-") and len(s["ai_ionos_key"]) == 903 and not s.get("ai_openai_key"), f"neue Anbieter bekommen ihren Schlüssel von devsven.de: {n}")
    s.pop("ai_apinex_key")
    h._secrets_save(s)
    h.kis_alles_aus()

    # HTTP + Schlüssel
    tr = h.httpx.ASGITransport(app=h.app)
    async with h.httpx.AsyncClient(transport=tr, base_url="http://127.0.0.1", auth=("jarvis", "geheimes-passwort-123")) as c, h.httpx.AsyncClient(transport=tr, base_url="http://127.0.0.1") as fremd:
        j = (await c.put("/j/ki/schalter", json={"alle": False})).json()
        check(not any(x["an"] for x in j["stellen"]), "Alles aus über HTTP")
        j = (await c.put("/j/ki/schalter", json={"id": "bild", "an": True})).json()
        check([x["id"] for x in j["stellen"] if x["an"]] == ["bild"], "ein Schalter über HTTP")
        check((await c.put("/j/ki/schalter", json={"id": "gibtsnicht", "an": True})).status_code == 400, "unbekannter Schalter abgelehnt")
        j = (await c.put("/j/ki/schalter", json={"id": "bild", "wahl": ["ionos", "gemini"]})).json()
        check(next(x for x in j["stellen"] if x["id"] == "bild")["wahl"] == ["ionos", "gemini"] and j["kis"], "Wahl über HTTP")
        check((await c.put("/j/ki/schalter", json={"id": "bild", "wahl": ["nix"]})).status_code == 400, "unbekannte KI über HTTP abgelehnt")
        check((await fremd.get("/j/ki/schalter")).status_code == 401 and (await fremd.get("/j/ki/keys")).status_code == 401, "Einstellungen nur mit HUD-Passwort")
        h.kis_alles_aus()
        check((await c.get("/j/status")).json()["ai"]["configured"], "Stand zeigt weiter, was eingerichtet ist")
        r = (await c.post("/j/ki/keys", json={"aktion": "neu", "name": "devsven Galerie"})).json()
        key = r["key"]
        check(h._re.fullmatch(r"jarvis-[A-Za-z0-9_-]{40}", key) and key not in json.dumps(h._kv_get("ki_api_keys")), "Schlüssel im richtigen Format, gespeichert nur als Fingerabdruck")
        check(not (await c.post("/j/ki/keys", json={"aktion": "neu", "name": "Devsven galerie"})).json()["ok"], "gleicher Name abgelehnt")
        check(key not in (await c.get("/j/ki/keys")).text, "Liste zeigt den Schlüssel nicht")
        # später erneut kopieren (Sven 31.12.2026)
        kk = (await c.get("/j/ki/keys")).json()["keys"][0]
        r2 = (await c.post("/j/ki/keys", json={"aktion": "kopie", "id": kk["id"]})).json()
        check(kk["kopie"] and r2["ok"] and r2["key"] == key, "bestehenden Schlüssel erneut kopieren")
        check((await fremd.post("/j/ki/keys", json={"aktion": "kopie", "id": kk["id"]})).status_code == 401, "Kopieren nur angemeldet")
        s0 = h._secrets_load(); h._secrets_save({**s0, "ki_api_klar": {}})
        r3 = (await c.post("/j/ki/keys", json={"aktion": "kopie", "id": kk["id"]})).json()
        check(not r3["ok"] and "key" not in r3 and not (await c.get("/j/ki/keys")).json()["keys"][0]["kopie"], "älterer Schlüssel ohne Klartext: klare Absage")
        # ein älterer Schlüssel gilt weiter und wird kopierbar, sobald er benutzt wird
        h._kiapi_klar_da.clear()
        check((await fremd.get("/api/ki/v1/models", headers={"Authorization": "Bearer " + key})).status_code == 200, "älterer Schlüssel gilt weiter")
        r4 = (await c.post("/j/ki/keys", json={"aktion": "kopie", "id": kk["id"]})).json()
        check(r4["ok"] and r4["key"] == key and (await c.get("/j/ki/keys")).json()["keys"][0]["kopie"], "nach der Benutzung lässt er sich kopieren")
        check((await fremd.get("/api/ki/v1/models", headers={"Authorization": "Bearer " + key[:-1] + "x"})).status_code == 401 and h._secrets_load()["ki_api_klar"] == {kk["id"]: key}, "ein falscher Schlüssel wird nie gemerkt")
        hd = {"Authorization": "Bearer " + key}
        check((await fremd.get("/api/ki/v1/models", headers=hd)).json()["data"][0]["id"] == "jarvis", "Modell-Liste mit Schlüssel")
        check((await fremd.get("/api/ki/v1/models")).status_code == 401 and (await fremd.get("/j/status", headers=hd)).status_code == 401, "ohne Schlüssel nichts, Schlüssel öffnet sonst nichts")
        # Adresse ohne /api/ki/v1 in einem anderen Programm: mit Jarvis-Schlüssel kommt die Anfrage trotzdem bei „Jarvis als KI“ an
        for pf in ("/models", "/v1/models", "/api/ki/models", "/api/ki/v1/models/"):
            r = await fremd.get(pf, headers=hd)
            check(r.status_code == 200 and r.json()["data"][0]["id"] == "jarvis", f"Modell-Liste auch unter {pf}")
        r = await fremd.get("/models", headers={"Authorization": "Bearer jarvis-" + "x" * 40})
        check(r.status_code == 401 and r.json()["error"]["type"] == "authentication_error", "falscher Jarvis-Schlüssel ohne Pfad: klare Absage als JSON")
        ab = (await c.get("/j/ki/keys")).json()["abgelehnt"]
        check(ab and ab["ende"] == "xxxx" and ab["wie"] == "", "abgelehnter Versuch steht in der Liste")
        check((await fremd.get("/models")).status_code == 401 and (await fremd.get("/models", headers={"Authorization": "Bearer sk-fremd"})).status_code in (401, 404, 502), "ohne Jarvis-Schlüssel bleibt alles wie bisher")
        r = (await fremd.post("/chat/completions", headers=hd, json={"model": "jarvis", "messages": [{"role": "user", "content": "Hallo"}]}))
        check(r.status_code == 200 and "choices" in r.json(), "Anfrage auch unter /chat/completions")
        netz.clear()
        r = (await fremd.post("/api/ki/v1/chat/completions", headers=hd, json={"model": "jarvis", "max_tokens": 50, "messages": [{"role": "system", "content": "Kurz."}, {"role": "user", "content": "Hallo"}]})).json()
        check(r["choices"][0]["message"]["content"] == "lokal" and r["usage"]["total_tokens"] == 10 and r["choices"][0]["finish_reason"] == "stop", "Text-Antwort wie bei OpenAI")
        from io import BytesIO
        from PIL import Image
        b = BytesIO()
        Image.new("RGB", (40, 30), "red").save(b, "PNG")
        schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}}
        r = (await fremd.post("/api/ki/v1/chat/completions", headers=hd, json={"messages": [{"role": "user", "content": [
            {"type": "text", "text": "Was ist das?"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()}}]}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "x", "schema": schema}}})).json()
        check(json.loads(r["choices"][0]["message"]["content"])["ok"] and ollama[-1]["format"] == schema and ollama[-1]["messages"][0]["images"], "Bild und festes JSON-Format")
        check(not netz, "nichts davon ging an eine bezahlte KI")
        r = await fremd.post("/api/ki/v1/chat/completions", headers=hd, json={"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "http://127.0.0.1/x.png"}}]}]})
        check(r.status_code == 400, "fremde Bild-Adressen abgelehnt")
        for schlecht in ({}, {"messages": []}, {"messages": [{"role": "user", "content": "x"}], "max_tokens": "viel"}, {"messages": [{"role": "tool", "content": "x"}]}, []):
            check((await fremd.post("/api/ki/v1/chat/completions", headers=hd, json=schlecht)).status_code == 400, f"ungültig: {str(schlecht)[:50]}")
        t = (await fremd.post("/api/ki/v1/chat/completions", headers=hd, json={"stream": True, "messages": [{"role": "user", "content": "Hallo"}]})).text
        check(t.startswith("data: ") and t.rstrip().endswith("[DONE]"), "Stream")
        k = (await c.get("/j/ki/keys")).json()["keys"][0]
        check(k["zahl"] == 4 and k["zuletzt"] > 0 and k["ende"] == key[-4:], "Nutzung wird gezählt")
        check((await c.post("/j/ki/keys", json={"aktion": "weg", "id": k["id"]})).json()["ok"] and (await fremd.get("/api/ki/v1/models", headers=hd)).status_code == 401, "widerrufen gilt sofort")
        codes = [(await fremd.get("/api/ki/v1/models", headers={"Authorization": "Bearer falsch"})).status_code for _ in range(22)]
        check(codes[-1] == 429 and (await c.get("/j/status")).status_code == 200, "Raten wird gebremst, die HUD-Anmeldung bleibt offen")

    h.IS_PC = True
    check(h.kis_an("mails"), "am PC gelten die Schalter des Servers, nicht eigene")
    h.IS_PC = False

    # Meldung bei HTTP 429 nennt den gefragten Anbieter (Sven 31.12.2026: bei OpenAI stand „Google meldet“)
    lim, leer = h.ki_limit_text("openai", "HTTP 429: Rate limit reached"), h.ki_limit_text("openai", "HTTP 429: You exceeded your current quota, please check your plan and billing details.")
    check("OpenAI meldet" in lim and "Google" not in lim and "Limit" in lim, "Limit-Meldung bei OpenAI nennt OpenAI")
    check("Google meldet" in h.ki_limit_text("gemini") and "AI Studio" in h.ki_limit_text("gemini"), "Limit-Meldung bei Gemini bleibt bei Google")
    check(all("Google" not in h.ki_limit_text(p) for p in h.AI_PRESETS if p != "gemini"), "kein anderer Anbieter nennt Google")
    check("kein Guthaben" in leer and "platform.openai.com" in leer and leer.startswith("Schlüssel gilt"), "leeres Guthaben wird als solches gemeldet")
    check(all(len(h.ki_limit_text(p, x)) <= 200 for p in list(h.AI_PRESETS) + ["?"] for x in ("", "insufficient_quota")), "Limit-Meldungen passen in 200 Zeichen")

    # Testen geht auch ohne Guthaben (Sven 31.12.2026): der Anbieter erkennt den Schlüssel, der Test besteht mit Hinweis
    alt_m, alt_c, alt_s = h._ai_models, h._kis_prev_call, h._secrets_load()
    h._secrets_save({**alt_s, "ai_openai_key": "sk-" + "t" * 40, "ai_openai_model": "gpt-test"})

    async def _m(conf):
        return ["gpt-test"]

    def _aufruf(fehler):
        async def _c(conf, messages, max_tokens, temperature, timeout):
            h._ai_last_error[conf["provider"]] = fehler
            return None
        return _c
    h._ai_models = _m
    h._kis_prev_call = _aufruf("HTTP 429: You exceeded your current quota, please check your plan and billing details.")
    r = await h.ki_key_test("openai")
    check(r["ok"] and r.get("hinweis") and "kein Guthaben" in r["msg"], "Test besteht ohne Guthaben, mit Hinweis")
    st = [x for x in await h.kik_stand() if x["anbieter"] == "openai"]
    check(st and st[0]["ok"] and "kein Guthaben" in st[0]["text"], "devsven.de bekommt „gilt, kein Guthaben“ statt eines Fehlers")
    h._kis_prev_call = _aufruf("HTTP 401: Incorrect API key provided")
    r = await h.ki_key_test("openai")
    check(not r["ok"], "ein falscher Schlüssel fällt weiter durch")
    h._ai_models, h._kis_prev_call = alt_m, alt_c
    h._secrets_save(alt_s)


asyncio.run(main())
srv.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print("Alles ok." if not fehler else f"{fehler} Fehler")
sys.exit(1 if fehler else 0)
