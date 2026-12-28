"""Qwen 4 unzensiert (huihui_ai/Qwen4-abliterated): Namen per Sprache, Bibliothek klein geschrieben, einmalige
Selbst-Einrichtung als aktives Modell (Claude bleibt vorne), Rückfall bei Testfehler, KI-Reihenfolge.
Nachgebautes Ollama + Ollama-Bibliothek, kein Netz nötig. Aufruf: python tests/unzensiert_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-unz-"))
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
           "/v2/library/gemma4/manifests/26b": 9_000_000_000,
           "/v2/huihui_ai/qwen4-abliterated/manifests/latest": 8_000_000_000,
           "/v2/huihui_ai/qwen3.5-abliterated/manifests/9b": 6_600_000_000}  # Bibliothek klein geschrieben
UNZ = "huihui_ai/Qwen4-abliterated:latest"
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
            elif body.get("tools") and not zustand.get("ohne_werkzeug"):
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
    h._mdl_fit = lambda size, name="": ((True, "passt") if size < 10e9 else (False, "zu groß für den Arbeitsspeicher"))
    os.environ.pop("JARVIS_NEMOTRON_AUTO", None)

    for w in ("unzensiert", "Qwen unzensiert", "uncensored", "das abliterierte Modell", "qwen4 ohne Zensur"):
        check(h._mdl_alias(w) == UNZ, f"„{w}“ -> {UNZ}")
    for w, n in (("Qwen 3.5 unzensiert", "huihui_ai/qwen3.5-abliterated:9b"), ("unzensiert 3.6", "huihui_ai/Qwen3.6-abliterated:35b"),
                 ("qwen3.8 uncensored", "huihui_ai/Qwen3.8-abliterated:27b-q4_K_M"), ("Qwen 4 unzensiert", UNZ)):
        check(h._mdl_alias(w) == n, f"„{w}“ -> {n}")
    check(h._mdl_alias("Qwen 4") == h._mdl_alias("qwen4") == h._MDL_QWEN4, "„Qwen 4“ ist das normale Modell, „Qwen 4 unzensiert“ das ohne Filter")
    titel = {a["titel"] for a in h._MDL_ALTERNATIVEN}
    check({"Qwen 3.5 unzensiert", "Qwen 3.6 unzensiert", "Qwen 3.8 unzensiert", "Qwen 4 unzensiert"} <= titel, "alle unzensierten zur Auswahl")
    check(h._mdl_alias("Nemotron") == BOLT and h._mdl_alias("standard") == STD, "Nemotron/Standard unverändert")
    check(h._ai_local_title(UNZ) == "Qwen 4 unzensiert", "lesbarer Name")

    async with h.httpx.AsyncClient() as c:
        rem = await h._mdl_remote(c, UNZ)
    check(bool(rem) and not rem.get("fehler") and rem["size"] > 0, f"Bibliothek findet Groß-/Kleinschreibung: {rem}")

    r = await h.model_check()
    check(any(a["name"] == UNZ and a.get("passt") for a in r["alternativen"]), "Prüfung nennt Qwen 4 unzensiert")

    # Selbsttest fällt durch -> bleibt bei qwen3.5, neues bleibt als weiteres Modell
    s = h._secrets_load()
    s["ai_order"] = "anthropic,lokal"
    h._secrets_save(s)
    zustand["ohne_werkzeug"] = True
    out = await h.model_update(UNZ)
    check(not out["ok"] and h.LOCAL_MODEL == STD, f"Testfehler: bleibt bei qwen3.5 ({out.get('meldung')})")
    zustand["ohne_werkzeug"] = False

    # Einmalige Selbst-Einrichtung: aktiv, Claude bleibt zuerst
    await h._nemotron_auto()  # Nemotron zuerst (wie im echten Ablauf), dann unzensiert
    await h._unzensiert_auto()
    check(h.LOCAL_MODEL == UNZ, f"Auto: Qwen 4 unzensiert aktiv ({h.LOCAL_MODEL})")
    check(h._ai_order_full(h._secrets_load())[0] == "anthropic", f"Auto: Claude bleibt zuerst ({h._secrets_load().get('ai_order')})")
    check((h._kv_get("unzensiert_auto", None) or {}).get("ergebnis"), "Auto: Ergebnis gemerkt")
    check(f"JARVIS_MODEL={UNZ}" in (h.DATA_DIR / "settings.env").read_text(encoding="utf-8"), "settings.env gemerkt")
    await h.model_update(STD)
    await h._unzensiert_auto()
    check(h.LOCAL_MODEL == STD, "Auto läuft nur einmal")

    # Sprache: KI-Reihenfolge findet das Modell
    await h._ollama_installed_refresh()
    p = h._ai_find("unzensiert")
    check(p == f"ollama:{UNZ}", f"_ai_find(unzensiert) = {p}")
    out = await h.TOOLS["ki_reihenfolge"]["fn"]({"aktion": "setzen", "reihenfolge": "claude, unzensiert, lokal"}, {})
    check(any("Qwen 4 unzensiert" in x for x in out.get("reihenfolge", [])), f"Reihenfolge nennt es: {out}")
    p35 = h._ai_find("qwen 3.5 unzensiert")
    check(p35 == "ollama:huihui_ai/qwen3.5-abliterated:9b", f"_ai_find(qwen 3.5 unzensiert) = {p35}")
    check(not any("abliterated" in n and "3.5" in n for n in zustand["installiert"]), "3.5 unzensiert nicht von selbst geladen")
    out = await h.TOOLS["ki_reihenfolge"]["fn"]({"aktion": "laden", "ki": "qwen 3.5 unzensiert"}, {})
    check(out.get("gestartet") == "huihui_ai/qwen3.5-abliterated:9b", f"bei Bedarf laden: {out}")
    for _ in range(100):
        await asyncio.sleep(0.05)
        if not h._mdl_lock.locked():
            break
    check("huihui_ai/qwen3.5-abliterated:9b" in zustand["installiert"], "3.5 unzensiert geladen")
    check(h._ai_find("claude") == "anthropic" and h._ai_find("qwen") == "lokal", "claude/qwen unverändert")

    out = await h.TOOLS["modell_update"]["fn"]({"aktion": "aktualisieren", "ziel": "unzensiert"}, {})
    check(out.get("gestartet") == UNZ and not out.get("vor_claude"), f"Werkzeug: {out}")
    for _ in range(100):
        await asyncio.sleep(0.05)
        if not h._mdl_lock.locked():
            break
    check(h.LOCAL_MODEL == UNZ, "Werkzeug: Umstieg fertig")


asyncio.run(main())
srv.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print("\nFEHLER:" if fehler else "\nAlles OK", *fehler, sep="\n")
sys.exit(1 if fehler else 0)
