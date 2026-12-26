"""NVIDIA Nemotron 3.5 im lokalen Modell: Namen per Sprache, Prüfung (weitere Modelle), Umstieg mit Selbsttest,
lokal vor Claude (nur wenn schnell genug), einmalige Selbst-Einrichtung, zu altes Ollama.
Nachgebautes Ollama + Ollama-Bibliothek, kein Netz nötig. Aufruf: python tests/nemotron_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-nem-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"

BOLT, LIGHT, STD = "nemotron-3.5-bolt:e4b", "nemotron-3.5-lightning:30b", "qwen3.5:4b"
GROESSE = {"/v2/library/nemotron-3.5-bolt/manifests/e4b": 7_500_000_000,
           "/v2/library/nemotron-3.5-lightning/manifests/30b": 20_000_000_000,
           "/v2/library/qwen3.5/manifests/4b": 3_400_000_000,
           "/v2/library/gemma4/manifests/26b": 9_000_000_000}
GEMMA = "gemma4:26b"
zustand = {"installiert": {STD}, "tps": 12.0, "pull_fehler": "", "chats": []}
# Tor für /api/pull: offen (gesetzt) = normal. Kurz schließen, um den Bench deterministisch
# in der „läuft/bench“-Phase festzuhalten, statt auf das Timing des Testrechners zu hoffen.
pull_gate = threading.Event()
pull_gate.set()


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj, extra=None):
        b = (obj if isinstance(obj, bytes) else json.dumps(obj).encode())
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = urlparse(self.path).path
        if p in GROESSE:  # Ollama-Bibliothek
            return self._send(200, {"config": {"size": 1000}, "layers": [{"size": GROESSE[p]}]},
                              {"docker-content-digest": "sha256:" + str(GROESSE[p])})
        if p.startswith("/v2/"):
            return self._send(404, {"errors": [{"code": "MANIFEST_UNKNOWN"}]})
        if p == "/api/tags":
            return self._send(200, {"models": [{"name": n, "digest": "d", "details": {"family": "x"}} for n in sorted(zustand["installiert"])]})
        self._send(404, {})

    def do_POST(self):
        p = urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if p == "/api/pull":
            pull_gate.wait()
            if zustand["pull_fehler"]:
                return self._send(200, (json.dumps({"error": zustand["pull_fehler"]}) + "\n").encode())
            zustand["installiert"].add(body["model"])
            lines = [{"status": "pulling", "total": 100, "completed": 50}, {"status": "success"}]
            return self._send(200, "\n".join(json.dumps(x) for x in lines).encode())
        if p == "/api/chat":
            zustand["chats"].append(body["model"])
            m = body["messages"][-1]
            txt = m.get("content", "")
            msg = {"role": "assistant", "content": "OK"}
            if "17 plus 25" in txt:
                msg["content"] = "42"
            elif m.get("images"):
                msg["content"] = "Rot"
            elif body.get("tools"):
                msg = {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "uhrzeit", "arguments": {}}}]}
            elif "Hallo" in txt:
                msg["content"] = "Hallo, hier ist " + body["model"]
            cnt = int((body.get("options") or {}).get("num_predict") or 20)  # so viele Wörter, Dauer nach Tempo
            return self._send(200, {"message": msg, "eval_count": cnt, "eval_duration": int(cnt / zustand["tps"] * 1e9)})
        if p in ("/api/copy", "/api/generate"):
            return self._send(200, {})
        self._send(404, {})

    def do_DELETE(self):
        self._send(200, {})


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ["JARVIS_OLLAMA"] = url
os.environ["JARVIS_OLLAMA_REGISTRY"] = url

sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


async def main():
    h._db_init()
    # RAM-Prüfung fest: bis 10 GB passt (Lightning mit 20 GB nicht), unabhängig vom Testrechner
    h._mdl_fit = lambda size, name="": ((True, "passt") if size < 10e9 else (False, "zu groß für den Arbeitsspeicher"))

    # Namen, wie Sven sie sagt
    check(h._mdl_alias("Nemotron") == BOLT, "„Nemotron“ -> Bolt")
    check(h._mdl_alias("nemotron 3.5") == BOLT, "„nemotron 3.5“ -> Bolt")
    check(h._mdl_alias("Nemotron Lightning") == LIGHT, "„Nemotron Lightning“ -> Lightning")
    check(h._mdl_alias("zurück zum Standard") == STD, "„zurück zum Standard“ -> qwen3.5:4b")
    check(h._mdl_alias("qwen3.6:4b") == "qwen3.6:4b", "echter Name bleibt")
    check(h._mdl_is_vision(BOLT) and not h._mdl_is_vision(LIGHT), "Bolt versteht Bilder, Lightning nicht")

    # Prüfung zeigt Nemotron als weiteres Modell
    r = await h.model_check()
    alt = {a["name"]: a for a in r["alternativen"]}
    check(alt.get(BOLT, {}).get("passt") is True, f"Bolt passt: {alt.get(BOLT)}")
    check(alt.get(LIGHT, {}).get("passt") is False, f"Lightning zu groß: {alt.get(LIGHT)}")
    check(h._mdl_status()["standard"] == STD and h._mdl_status()["alternativen"], "Status nennt Standard und weitere Modelle")

    # Claude zuerst (Ausgangslage), dann Nemotron einrichten: schnell genug -> lokal vor Claude
    s = h._secrets_load()
    s["ai_order"] = "anthropic,lokal"
    h._secrets_save(s)
    out = await h.model_update("Nemotron", vorne=True)
    check(out["ok"] and h.LOCAL_MODEL == BOLT, f"Umstieg auf Bolt: {out.get('meldung')}")
    check(h._ai_order_full(h._secrets_load())[0] == "lokal", f"lokal vor Claude: {h._secrets_load().get('ai_order')}")
    check("vor Claude" in out["meldung"], "Meldung nennt „vor Claude“")
    check([t["test"] for t in out["test"]["tests"]][:4] == ["Antwort", "Rechnen", "Werkzeuge", "Bild"], "Selbsttest inkl. Bild")
    check(f"JARVIS_MODEL={BOLT}" in (h.DATA_DIR / "settings.env").read_text(encoding="utf-8"), "settings.env gemerkt")
    check(h._VISION_DEFAULT == BOLT, "Bolt ist auch Bild-Modell")

    # Chat: lokal steht vorne -> Nemotron antwortet
    zustand["chats"].clear()
    res = await h.ai_chat([{"role": "user", "content": "Hallo"}])
    check(res.get("source") == "lokal" and BOLT in res.get("text", ""), f"Antwort von Nemotron: {res}")

    # Zurück zum Standard per Werkzeug
    out = await h.model_update("standard")
    check(out["ok"] and h.LOCAL_MODEL == STD, f"zurück zu qwen: {out.get('meldung')}")
    check(h._ai_order_full(h._secrets_load())[0] != "lokal", f"zurück: Claude wieder zuerst ({h._secrets_load().get('ai_order')})")

    # Zu langsam: Modell wird genommen, aber Claude bleibt zuerst
    s = h._secrets_load()
    s["ai_order"] = "anthropic,lokal"
    h._secrets_save(s)
    zustand["tps"] = 2.5
    out = await h.model_update(BOLT, vorne=True)
    check(out["ok"] and h.LOCAL_MODEL == BOLT, "langsam: Modell trotzdem übernommen")
    check(h._ai_order_full(h._secrets_load())[0] == "anthropic", f"langsam: Claude bleibt zuerst ({h._secrets_load().get('ai_order')})")
    check("zu langsam" in out["meldung"], f"langsam: Meldung {out['meldung']}")
    zustand["tps"] = 12.0
    await h.model_update(STD)

    # Zu altes Ollama: verständliche Meldung, bleibt beim Alten
    zustand["installiert"].discard(BOLT)
    zustand["pull_fehler"] = "pull model manifest: 412: this model requires a newer version of Ollama"
    out = await h.model_update(BOLT, vorne=True)
    check(not out["ok"] and "zu alt" in out["meldung"] and h.LOCAL_MODEL == STD, f"Ollama zu alt: {out['meldung']}")
    zustand["pull_fehler"] = ""

    # Werkzeug (Sprache): „Richte Nemotron ein“ -> vor Claude
    out = await h.TOOLS["modell_update"]["fn"]({"aktion": "aktualisieren", "ziel": "Nemotron"}, {})
    check(out.get("gestartet") == BOLT and out.get("vor_claude") is True, f"Werkzeug: {out}")
    for _ in range(100):
        await asyncio.sleep(0.05)
        if not h._mdl_lock.locked():
            break
    check(h.LOCAL_MODEL == BOLT, "Werkzeug: Umstieg fertig")
    out = await h.TOOLS["modell_update"]["fn"]({"aktion": "pruefen"}, {})
    check(any("Nemotron" in x for x in out.get("weitere_modelle", [])), f"Werkzeug prüfen nennt Nemotron: {out.get('weitere_modelle')}")
    await h.model_update(STD)

    # Einmalige Selbst-Einrichtung
    s = h._secrets_load()
    s["ai_order"] = "anthropic,lokal"
    h._secrets_save(s)
    await h._nemotron_auto()
    check(h.LOCAL_MODEL == BOLT and h._ai_order_full(h._secrets_load())[0] == "lokal", "Auto: eingerichtet und vor Claude")
    await h.model_update(STD)
    await h._nemotron_auto()
    check(h.LOCAL_MODEL == STD, "Auto: läuft nur einmal")

    # Einstellungen → KI-Modell: Status für die Ansicht und Schalter „Zuerst fragen“
    class Req:
        def __init__(self, d):
            self.d = d

        async def json(self):
            return self.d
    s = h._secrets_load()
    s["ai_order"], s["ai_anthropic_key"], s["ai_anthropic_model"], s["ai_off"] = "anthropic,lokal", "sk-test", "claude-test", "lokal"
    h._secrets_save(s)
    st = json.loads((await h.j_model_zuerst(Req({"an": True}))).body)
    check(st["reihe"]["zuerst"] and st["reihe"]["rang"] == 1 and not st["reihe"]["aus"], f"Zuerst fragen an: {st['reihe']}")
    check("lokal" not in h._ai_off(h._secrets_load()), "Zuerst fragen schaltet lokal wieder an")
    st = json.loads((await h.j_model_zuerst(Req({"an": False}))).body)
    check(st["reihe"]["rang"] >= 2 and st["reihe"]["vor"][0] == "Claude", f"Zuerst fragen aus: Ersatz nach Claude {st['reihe']}")
    check(STD in st["installiert"] and st["titel"] and st["ram"] > 0, f"Status: installiert/titel/ram {st['installiert']}")
    check(not any("backup" in n for n in st["installiert"]), "Status ohne Sicherungs-Kopien")

    # Updates für ALLE geladenen Modelle (nicht nur das aktive)
    r = await h.model_check()
    M = {x["name"]: x for x in r.get("modelle", [])}
    check(M.get(h.LOCAL_MODEL, {}).get("aktiv") and BOLT in M and not any("vorher" in n for n in M),
          f"Prüfung zeigt jedes geladene Modell: {list(M)}")
    check(all(x["da"] for x in M.values()), "neue Version je Modell erkannt (Digest anders)")
    out = await h.model_update_alle()
    check(out.get("ok") and set(out["aktualisiert"]) == set(M), f"Alle aktualisieren gestartet: {out}")
    for _ in range(100):
        await asyncio.sleep(0.1)
        last = h._kv_get("model_update_last", None) or {}
        if "Modelle aktualisiert" in last.get("meldung", "") and not h._mdl_lock.locked():
            break
    check("Modelle aktualisiert" in last.get("meldung", "") and h.LOCAL_MODEL == STD, f"Alle aktualisiert, aktives bleibt: {last.get('meldung')}")
    t = await h.TOOLS["modell_update"]["fn"]({"aktion": "pruefen"}, {})
    check(len(t.get("geladene_modelle", [])) == len(M), f"Sprache „Prüfe alle Modelle“: {t.get('geladene_modelle')}")

    # „Bestes Modell finden“: alle geladenen Modelle testen, Empfehlung nach Tempo/Stärke/Werkzeugen
    zustand["tps"] = 12.0

    async def bench_warten():
        for _ in range(100):
            await asyncio.sleep(0.1)
            if not h._mdl_lock.locked():
                return

    # „Nur geladene messen“: nichts wird heruntergeladen
    out = await h.TOOLS["modell_update"]["fn"]({"aktion": "bestes", "ziel": "nur geladene"}, {})
    check(out.get("ok") and not out["neu_laden"] and GEMMA not in zustand["installiert"], f"Nur geladene: lädt nichts {out}")
    await bench_warten()
    # Gemma 4 lädt nicht (Ollama zu alt): Grund steht beim Modell, Rest wird trotzdem getestet
    zustand["pull_fehler"] = "pull model manifest: this model requires a newer version of Ollama"
    out = await h.model_bench()
    await bench_warten()
    g = h._kv_get("model_bench", {}).get(GEMMA, {})
    check(not g.get("ok") and "zu alt" in g.get("fehler", ""), f"Ladefehler je Modell gemerkt: {g}")
    zustand["pull_fehler"] = ""
    # Standard: passende neue Modelle werden automatisch mitgeladen und mitgetestet.
    # Tor zu: der Bench hängt beim Laden von Gemma, bis wir den Status geprüft haben
    # (sonst liefe er auf schnellen Rechnern schon durch -> „art“ wäre leer).
    pull_gate.clear()
    try:
        out = await h.model_bench()
        check(out.get("ok") and h.LOCAL_MODEL in out["modelle"], f"Bench gestartet: {out}")
        check(out["neu_laden"] == [GEMMA] and out["modelle"][0] == GEMMA, f"Gemma 4 wird automatisch mitgeladen (zuerst): {out}")
        check(LIGHT not in out["neu_laden"] and "qwen3.6:35b" not in out["modelle"], "zu groß / nicht in der Bibliothek: nicht laden")
        for _ in range(100):  # warten, bis der Bench das Tor erreicht (läuft, lädt Gemma)
            if h._mdl_status()["art"] == "bench":
                break
            await asyncio.sleep(0.02)
        check(h._mdl_status()["art"] == "bench", "Status sagt: Modelle werden getestet (nicht „umgestellt“)")
    finally:
        pull_gate.set()
    await bench_warten()
    check(GEMMA in zustand["installiert"] and h._kv_get("model_bench", {}).get(GEMMA, {}).get("ok"), "Gemma 4 geladen + Test bestanden")
    check(h._mdl_status()["art"] == "", "nach dem Test: art leer")
    b, e = h._kv_get("model_bench", {}), h._mdl_empfehlung()
    best = max((n for n in b if b[n]["ok"]), key=lambda n: b[n]["staerke"])
    check(e.get("schnell") and e["name"] == best and b[best]["tempo"] == 12.0, f"Empfehlung = stärkstes schnelles Modell: {e} / {best}")
    check(h._mdl_status()["empfehlung"]["name"] == best, "Status liefert Empfehlung")

    # „Auch neue Modelle testen“: passende neue werden wirklich geladen, die anderen mit Grund angezeigt (nicht still weg)
    zustand["installiert"].discard("gemma4:26b")
    out = await h.model_bench(neue=True)
    weg = {x["name"]: x["grund"] for x in out.get("nicht_geladen", [])}
    check("gemma4:26b" in out.get("neu_laden", []), f"Gemma 4 wird geladen: {out}")
    check("gibt es" in weg.get("qwen3.6:35b", ""), f"Qwen 3.6 fehlt in der Bibliothek -> Grund: {weg}")
    for _ in range(100):
        await asyncio.sleep(0.1)
        if not h._mdl_lock.locked() and "Nicht geladen" in (h._kv_get("model_bench_last", {}) or {}).get("meldung", ""):
            break
    st = h._mdl_status()
    check("gemma4:26b" in zustand["installiert"] and "gemma4:26b" in st["bench"], "Gemma 4 geladen und gemessen")
    check(st["bench_plan"] and "gemma4:26b" in st["bench_plan"]["laden"], f"Status zeigt Plan: {st['bench_plan']}")
    check("Qwen 3.6" in st["bench_last"]["meldung"], f"Meldung nennt Übersprungene: {st['bench_last']['meldung']}")

    # Tempo-Wächter: lokal zuerst, aber zu langsam -> nur Ersatz (Claude ist eingerichtet)
    zustand["tps"] = 0.3
    s = h._secrets_load()
    s["ai_order"], s["ai_off"] = "lokal,anthropic", ""
    h._secrets_save(s)
    msg = await h._tempo_waechter(messen=True)
    check("zu langsam" in msg and h._ai_order_full(h._secrets_load())[0] == "anthropic", f"Wächter stellt nach hinten: {msg}")
    r = await h.j_model_zuerst(Req({"an": True}))
    check(r.status_code == 409 and h._ai_order_full(h._secrets_load())[0] == "anthropic", "Zuerst fragen bei zu langsam abgelehnt")
    zustand["tps"] = 12.0
    check(await h._tempo_waechter(messen=True) == "", "Wächter tut nichts, wenn lokal nicht zuerst")

    srv.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
