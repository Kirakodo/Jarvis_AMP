"""Gratis-KIs (APInex, OpenRouter): nur kostenlose Modelle, Sperre für Privates, Messen, Limits, Ausfall, Sprache. Alles nachgebaut, kein Netz nötig.
Aufruf: python tests/gratis_ki_test.py
"""
import asyncio
import json
import os
import re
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
tmp = Path(tempfile.mkdtemp(prefix="hud-gratis-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_HUD_PASSWORD="geheimes-passwort-123", JARVIS_NEMOTRON_AUTO="0", JARVIS_UNZENSIERT_AUTO="0", JARVIS_KI_MESSEN_AUTO="0",
                  JARVIS_GRATIS_AUTO="0", JARVIS_GRATIS_ABSTAND="0")
STD = "qwen3.5:4b"
netz, ollama = [], []      # (Pfad, Anfrage) an die Gratis-Anbieter / Anfragen ans Server-Modell
lage = {"status": {}, "text": {}, "abbruch": False}
LISTE_A = [{"id": "free/glm-5.3-flash", "context_length": 1000000}, {"id": "free/qwen-coder-80b"}, {"id": "free/dumm-7b"}, {"id": "free/flux-image"},
           {"id": "claude-opus-5"}, {"id": "free/teuer-70b", "pricing": {"prompt": "0.001"}}]
LISTE_O = [{"id": "deepseek/deepseek-chat:free", "pricing": {"prompt": "0", "completion": "0"}}, {"id": "openai/gpt-5", "pricing": {"prompt": "0.01"}}]


def antwort(modell, frage):
    if modell in lage["text"]:
        return lage["text"][modell]
    if "dumm" in modell:
        return "Keine Ahnung."
    if "Python-Programm" in frage:
        return '```json\n{"ausgabe": 75}\n```'
    if "Ein Zug" in frage:
        return "<think>rechne</think>2,5 Stunden mal 84. 210"
    if "Himmel" in frage:
        return "Der Himmel ist blau, weil die Luft das blaue Licht stärker streut."
    return "Antwort aus dem Netz."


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
        if self.path == "/api/tags":
            return self._send({"models": [{"name": STD, "size": 3_400_000_000, "details": {}}]})
        if self.path.endswith("/models"):
            if "falsch" in (self.headers.get("Authorization") or ""):
                return self._send({"error": {"message": "invalid key"}}, 401)
            return self._send({"data": LISTE_O if self.path.startswith("/or/") else LISTE_A})
        self._send({})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path == "/api/show":
            return self._send({"capabilities": ["completion", "tools"], "details": {}, "model_info": {}})
        if self.path == "/api/chat":
            ollama.append(d)
            b = json.dumps({"message": {"content": "Antwort vom Server."}, "done": True, "done_reason": "stop", "prompt_eval_count": 7, "eval_count": 3}) + "\n"
            self.send_response(200)
            self.end_headers()
            return self.wfile.write(b.encode())
        netz.append((self.path, d))
        m = d.get("model", "")
        st = lage["status"].get(m)
        if st:
            return self._send({"error": {"message": st[1]}}, st[0])
        t = antwort(m, d["messages"][-1]["content"])
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for s in re.findall(r"[\s\S]{1,12}", t):
            self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": s}}]}).encode() + b"\n\n")
            if lage["abbruch"]:
                self.wfile.write(b'data: {"error": {"code": 502, "message": "upstream"}}\n\n')
                return
        self.wfile.write(b'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}\n\ndata: [DONE]\n\n')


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


async def frage(text, davor=(), **ctx):
    convo = [{"role": "system", "content": "GEHEIMES GEDÄCHTNIS: Sven mag Pizza"}, *davor, {"role": "user", "content": text}]
    return [e async for e in h.agent_events(convo, {"dev": "handy", "origin": "gespräch", "text": text, "person": "", "base_system": "", **ctx}, True)]


def ende(evs):
    return next((e for e in evs if e.get("t") in ("done", "local")), {})


def frei():
    h._gk_stand_setzen(pause={})
    lage.update(status={}, text={}, abbruch=False)
    netz.clear()
    ollama.clear()


async def main():
    h._db_init()
    h._listen_init()
    h._thoughts_init()
    h._as_init()
    h.GK_QUELLEN["openrouter"]["url"] = BASIS + "/or/v1"
    h._kv_set("people", {"Leonie": {}})
    h._kv_set("ki_modus", "sparsam")
    h.kis_alles_aus()   # so steht es bei Sven: jede bezahlte KI ist aus
    warum = "Warum ist der Himmel blau?"

    check(not (await frage(warum) and netz), "ohne Schlüssel geht nichts hinaus")
    r = await h.gk_test("apinex")
    check(not r["ok"] and "Kein Schlüssel" in r["msg"], f"Test ohne Schlüssel: {r['msg']}")
    s = h._secrets_load()
    s.update(ai_apinex_key="sk-apx-1234567890", ai_apinex_url="http://fremd.example/v1", chat_external=True)
    h._secrets_save(s)
    check(h._gk_conf("apinex") is None, "Adresse ohne https wird nicht benutzt")
    s.update(ai_apinex_url=BASIS + "/v1", ai_apinex_key="falsch-1234567890")
    h._secrets_save(s)
    r = await h.gk_test("apinex")
    check(not r["ok"] and "ungültig" in r["msg"], f"falscher Schlüssel: {r['msg']}")
    s.update(ai_apinex_key="sk-apx-1234567890", ai_openrouter_key="sk-or-abcdefghijklmnop")
    h._secrets_save(s)

    # Liste und Messen
    r = await h.gk_test("apinex")
    check(r["ok"], f"Test: {r['msg']}")
    await h._gk_lauf["task"]
    ids = {m["id"] for m in h._gk_modelle()}
    check(ids == {"apinex:free/glm-5.3-flash", "apinex:free/qwen-coder-80b", "apinex:free/dumm-7b", "openrouter:deepseek/deepseek-chat:free"}, f"nur kostenlose Chat-Modelle: {sorted(ids)}")
    check(all(h._gk_frei("openrouter" if p.startswith("/or/") else "apinex", d["model"]) for p, d in netz), "nie ein bezahltes Modell gefragt")
    w = h._gk_stand()["werte"]
    check(w["apinex:free/qwen-coder-80b"]["note"] == {"code": 5, "denken": 5, "chat": 5} and max(w["apinex:free/dumm-7b"]["note"].values()) < 4, f"gemessen: {w}")
    check(h._gk_kette("code")[0] == "apinex:free/qwen-coder-80b" and "apinex:free/dumm-7b" not in h._gk_kette("chat"), f"Auswahl: {h._gk_kette('code')}")
    check(h._gk_kette("text") == [] and h._gk_kette("hintergrund") == [], "andere Aufgaben nie")

    # Gespräch
    frei()
    evs = await frage(warum)
    d = ende(evs)
    check("streut" in d.get("text", "") and "gratis" in d.get("via", "") and not ollama, f"Wissensfrage gratis: {d}")
    check("".join(e["text"] for e in evs if e["t"] == "delta") == d["text"], "Antwort kommt Stück für Stück")
    check(len(netz) == 1 and "Pizza" not in json.dumps(netz, ensure_ascii=False) and "Sven" not in json.dumps(netz, ensure_ascii=False), "nur die Frage geht hinaus, kein Gedächtnis")
    netz.clear()
    v = [{"role": "user", "content": warum}, {"role": "assistant", "content": d["text"]}]
    await frage("Und warum ist er abends rot?", v)
    check(len(netz) == 1 and len(netz[0][1]["messages"]) == 4, "Nachfrage zu einer Gratis-Antwort nimmt den Verlauf mit")
    netz.clear()
    await frage("Und warum ist er abends rot?", [v[0], {"role": "assistant", "content": "Laut deinem Arztbrief …"}])
    check(not netz and ollama, "Nachfrage zu einem Gespräch auf dem Server bleibt dort")

    # Sperre
    privat = ["Was bedeutet mein Blutdruck von 150?", "Welche Symptome hat Diabetes?", "Wie werde ich Fußpilz los?", "Fasse meine Mails zusammen", "Was steht heute im Kalender?",
              "Wie ist mein WLAN-Passwort?", "Weißt du noch, was ich gestern gesagt habe?", "Was mag Leonie gern?", "Wer ist Peter Müller?", "Wie alt ist Frau Schmidt?",
              "Warum ist max@web.de gesperrt?", "Was bedeutet DE89 3704 0044 0532 0130 00?", "Wie funktioniert https://192.168.1.4/admin?", "Warum meldet 0171 2345678 sich nicht?",
              "Erkläre den Schlüssel sk-ant-abcdefghijklmnopqrstuvwxyz123", "Was heißt geheimes-passwort-123?", "Warum ist das Licht im Flur an?", "Was macht Jarvis im Weltblick?",
              "Wie wird das Wetter morgen?", "Was ist in der Datei Vertrag.pdf?", "Wie viel verdient unser Nachbar?", "Welche Tabletten helfen gegen Kopfschmerzen?",
              "Was ist am 12.03.1988 passiert?", "Hallo", "Danke dir", "Wo liegt die Hauptstraße 12?", "Erkläre den Fehler in unserem Repo", "Wie hoch ist meine Miete?", "Warum hat Thomas Becker gekündigt?", "Warum hat Sabine das Haus verkauft?", "Wie behandelt man Migräne?",
              "Schreib mir ein Skript für Home Assistant", "Wie funktioniert die Heizung im Bad?"]
    netz.clear()
    durch = [p for p in privat if (await frage(p)) and netz and (netz.clear() or True)]
    check(not durch, f"Privates und Aktuelles bleibt auf dem Server: {durch}")
    offen = ["Was ist die Hauptstadt von Australien?", "Erkläre mir Photosynthese", "Wie funktioniert ein Dieselmotor?", "Berechne 17 * 23", "Schreib mir ein Python-Skript, das Primzahlen ausgibt",
             "Kannst du mir erklären, wie ein Transistor funktioniert?", "Wer hat das Telefon erfunden?", "Warum haben Zebras Streifen?", "Wie sortiere ich in JavaScript ein Array?"]
    zu = {p: g for p in offen if (g := h.gk_chat_weg(p, [{"role": "user", "content": p}], {"dev": "handy", "origin": "gespräch"})[2])}
    check(not zu, f"allgemeine Fragen dürfen hinaus: {zu}")
    for name, kw in (("Hintergrund", {"origin": "gedanke"}), ("Discord", {"dev": "discord"}), ("SMS", {"dev": h.SMS_DEV})):
        netz.clear()
        await frage(warum, **kw)
        check(not netz, f"{name} nie")
    try:
        await h._gk_frage("apinex:free/glm-5.3-flash", [{"role": "user", "content": "x geheimes-passwort-123"}], 10, 0, 5, 5)
        check(False, "letzte Prüfung vor dem Absenden")
    except h._GkFehler as exc:
        check(exc.status == -2 and not netz, f"letzte Prüfung vor dem Absenden: {exc}")
    for mid in ("apinex:claude-opus-5", "openrouter:openai/gpt-5", "anthropic:claude"):
        try:
            await h._gk_frage(mid, [{"role": "user", "content": "x"}], 10, 0, 5, 5)
            check(False, f"{mid} wird nie gefragt")
        except h._GkFehler:
            check(not netz, f"{mid} wird nie gefragt")

    # Schalter
    for name, an, zurueck in (("Nur lokal", lambda: h.ki_modus_setzen("lokal"), lambda: h.ki_modus_setzen("sparsam")),
                              ("Hauptschalter", lambda: h.gk_setzen({"an": False}), lambda: h.gk_setzen({"an": True})),
                              ("Aufgabe aus", lambda: h.gk_setzen({"aufgabe": "chat", "ki": "aus"}), lambda: h.gk_setzen({"aufgabe": "chat", "ki": "auto"}))):
        frei()
        an()
        r = ende(await frage(warum))
        check(not netz and "Server" in r.get("text", ""), f"{name}: der Server antwortet")
        zurueck()
    alt = h._regeln_zwang
    h._regeln_zwang = lambda: [({"text": "x"}, z) for z in h._regel_zwang_text("Nimm nie APInex als KI")]
    frei()
    await frage(warum)
    check(netz and all(p.startswith("/or/") for p, _d in netz), "Anweisung „nie APInex“ gilt")
    h._regeln_zwang = lambda: [({"text": "x"}, z) for z in h._regel_zwang_text("Benutze nur lokale KI")]
    frei()
    await frage(warum)
    check(not netz, "Anweisung „nur lokale KI“ gilt")
    h._regeln_zwang = alt
    frei()
    h.gk_setzen({"modell": "apinex:free/qwen-coder-80b", "modell_an": False})
    check("apinex:free/qwen-coder-80b" not in h._gk_kette("code"), "einzelnes Modell aus")
    h.gk_setzen({"modell": "apinex:free/qwen-coder-80b", "modell_an": True})
    h.gk_setzen({"aufgabe": "chat", "ki": "openrouter:deepseek/deepseek-chat:free"})
    check("OpenRouter" in ende(await frage(warum)).get("via", ""), "fest gewähltes Gratis-Modell")
    check(h.gk_setzen({"aufgabe": "text", "ki": "auto"}) and h.gk_setzen({"modell": "openai/gpt-5"}), "falsche Eingaben werden abgelehnt")
    h.gk_setzen({"aufgabe": "chat", "ki": "auto"})

    # Limit und Ausfall
    frei()
    lage["status"] = {m: (429, "rate limit") for m in ("free/glm-5.3-flash", "free/qwen-coder-80b", "deepseek/deepseek-chat:free")}
    r = ende(await frage(warum))
    check(r.get("text") == "Antwort vom Server." and len(netz) == 2, f"Limit: höchstens zwei Versuche, dann der Server: {r.get('text')}")
    frei()
    lage["status"] = {"deepseek/deepseek-chat:free": (429, "free-models-per-day")}
    h._gk_fehler("openrouter:deepseek/deepseek-chat:free", h._GkFehler(429, "Rate limit exceeded: free-models-per-day"))
    check("Tageslimit" in h._gk_pausiert("openrouter") and all(x.startswith("apinex") for x in h._gk_kette("chat")), "Tageslimit pausiert den Anbieter")
    h._gk_fehler("apinex:free/glm-5.3-flash", h._GkFehler(401, "bad key"))
    check(not h._gk_kette("chat") and next(q for q in h.gk_status()["quellen"] if q["id"] == "apinex")["knopf"] == "zugang", "ungültiger Schlüssel: Pause mit Knopf zum Eintragen")
    h._gk_schluessel_neu()
    s = h._secrets_load()
    s["ai_apinex_key"] = "sk-apx-neu-1234567890"
    h._secrets_save(s)
    h._gk_schluessel_neu()
    check(h._gk_kette("chat") != [], "neuer Schlüssel beendet die Pause")
    frei()
    lage["abbruch"] = True
    evs = await frage(warum)
    d = ende(evs)
    check(d.get("text") == "Antwort vom Server." and d.get("replace") is True, f"Abbruch mitten drin: Server-Antwort ersetzt den Anfang: {d}")
    frei()
    h.gk_setzen({"reihe": "ersatz"})
    await frage(warum)
    check(not netz and ollama, "„Nur als Ersatz“: der Server antwortet zuerst")
    h.gk_setzen({"reihe": "zuerst"})

    # Programmier-Aufträge
    msgs = [{"role": "system", "content": "Du programmierst.\nFrüher gelernt: Sven will Tabs"}, {"role": "user", "content": "Auftrag: Baue eine Uhr"}]
    lage["text"] = {"free/qwen-coder-80b": '{"werkzeug": "plan"}'}
    netz.clear()
    r = await h._code_ki(msgs, json_mode=True)
    check(not netz and r.get("source") == "lokal", "eigene Projekte gehen ohne Freigabe nicht hinaus")
    h.gk_setzen({"projekte": True})
    r = await h._code_ki(msgs, json_mode=True)
    check(r.get("source") == "gratis" and netz and "Tabs" not in json.dumps(netz), f"mit Freigabe: Gratis-Modell, ohne Gelerntes: {r}")
    for name, t in (("Schlüssel im Code", 'api_key = "abcdefgh12345678"'), ("Betriebsdaten", "Werte Betriebsdaten einer App aus: Log"), ("Mail", "Von: Peter\nBetreff: Hallo"),
                    ("Gesundheit", "Auftrag: Blutdruck-Tabelle auswerten"), ("Datenbank", "INSERT INTO users VALUES (1)"), ("config.php", "Auftrag: ändere config.php")):
        netz.clear()
        r = await h._code_ki([msgs[0], {"role": "user", "content": t}])
        check(not netz and r.get("source") == "lokal", f"{name} bleibt auf dem Server")
    lage["text"] = {"free/qwen-coder-80b": "kein json", "free/glm-5.3-flash": "auch nicht", "deepseek/deepseek-chat:free": "nein"}
    r = await h._code_ki(msgs, json_mode=True)
    check(r.get("source") == "lokal", "falsches Format: Server übernimmt")
    frei()
    h.code_cfg_set(ki="lokal")
    r = await h._code_ki(msgs)
    check(not netz, "Programmier-KI „nur lokal“ gilt weiter")
    h.code_cfg_set(ki="sparsam")

    # Sprache
    for satz, was in (("Schalte APInex aus", "APInex gratis ist aus"), ("Schalte APInex wieder an", "APInex gratis ist an"), ("Mach die Gratis-KIs aus", "aus"), ("Schalte die Gratis-KIs an", "an"),
                      ("Welche Gratis-KIs laufen gerade?", "Im Einsatz"), ("Schalte OpenRouter gratis aus", "OpenRouter gratis ist aus")):
        r = await h.phase2_intent(satz, "handy")
        check(was.lower() in str((r or {}).get("say")).lower(), f"„{satz}“: {(r or {}).get('say')}")
    h.gk_setzen({"quelle": "openrouter", "quelle_an": True})
    r = await h.tool_run("gratis_ki", {"aktion": "setzen", "was": "glm", "aufgabe": "Programmieren"}, {"dev": "handy"})
    check(h._gk_kette("code")[0] == "apinex:free/glm-5.3-flash", f"„Nimm GLM gratis fürs Programmieren“: {r.get('meldung')}")
    h.gk_setzen({"aufgabe": "code", "ki": "auto"})
    d = h.gk_status()
    check(d["aufgaben"][0]["jetzt"] and "sk-" not in json.dumps(d), "Stand fürs Fenster, ohne Schlüssel")
    check(any(n == "APInex" for n, _f, _a in h._zgp_tests().get("ki", [])), "tägliche Prüfung kennt APInex")
    check(h._gk_geheim("harmlos") == "" and "apinex" not in h.AI_PRESETS, "keine andere Stelle in Jarvis kennt APInex")

    # 403 als Webseite (Schutz vor dem Anbieter) ist kein falscher Schlüssel
    h._gk_fehler("apinex:free/x", h._GkFehler(403, "<!DOCTYPE html><title>Attention Required!</title>"))
    p = json.dumps(h._gk_stand()["pause"], ensure_ascii=False)
    check("weist deinen Server ab" in p and "nimmt den Schlüssel nicht an" not in p, f"403-Webseite: ehrlicher Grund: {p[:160]}")
    check(all(h._GK_KEIN_CHAT.search(x) for x in ("free/jev-1.13", "scaledown/toolcall:free")) and not h._GK_KEIN_CHAT.search("free/kimi-k3"), "Spezialmodelle werden nicht gemessen")

    st = [x for x in await h.kik_stand() if x["anbieter"] == "apinex"]
    check(len(st) == 1 and st[0]["ok"] and "sk-" not in json.dumps(st), f"Stand des APInex-Schlüssels für devsven.de: {st}")

    # IONOS: bezahlte KI, bleibt nach dem Eintragen aus
    class Anfrage:
        def __init__(self, d):
            self.d = d

        async def json(self):
            return self.d
    await h.secrets_put(Anfrage({"ai_ionos_key": "eyJ-ionos-1234567890", "ai_ionos_model": "openai/gpt-oss-120b"}))
    s = h._secrets_load()
    check("ionos" in h._ai_off_gespeichert(s) and h._ai_one(s, "ionos") is None, "IONOS ist nach dem Eintragen aus")
    tok = h._KIS_TEST.set(True)
    check(h._kis_prev_sx_llm({"ai_ionos_key": "k", "ai_ionos_model": "openai/gpt-oss-120b"})["env"].get("LLM_API_BASE") == h.AI_PRESETS["ionos"]["url"], "Sicherheitstest: Token geht nur an IONOS")
    h._KIS_TEST.reset(tok)
    await h.tool_run("ki_reihenfolge", {"aktion": "an", "ki": "IONOS"}, {"dev": "handy"})
    check("ionos" not in h._ai_off_gespeichert(h._secrets_load()), "per Sprache einschalten")
    check("ionos" in h._ki_gesperrt(), "auch eingeschaltet gelten die Schalter „Wo bezahlte KI helfen darf“ (Anfang: alles aus)")
    await h.secrets_put(Anfrage({"ai_ionos_key": "eyJ-ionos-neu-1234567890"}))
    check("ionos" not in h._ai_off_gespeichert(h._secrets_load()), "neuer Token ändert den Schalter nicht")
    s = h._secrets_load()
    s.pop("ai_ionos_key")
    h._secrets_save(s)
    h._kik_uebernehmen({"ionos": {"key": "eyJ" + "e" * 60, "t": time.time()}})
    check("ionos" in h._ai_off_gespeichert(h._secrets_load()), "auch ein Token von devsven.de lässt IONOS erst aus")
    h.kis_wahl_setzen("text", ["ionos"])
    check("ionos" not in h._ai_off_gespeichert(h._secrets_load()), "für eine Stelle ausgewählt heißt eingeschaltet")
    pfade = [getattr(r, "path", "") for r in h.app.router.routes]
    check(pfade.index("/j/ki/gratis") < pfade.index("/{path:path}"), "Endpunkte erreichbar")


asyncio.run(main())
srv.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print("ALLES OK" if not fehler else f"{fehler} FEHLER")
os._exit(1 if fehler else 0)
