"""KI-Reihenfolge mit ALLEN KIs: jedes lokale Modell (z. B. Nemotron) als eigener Eintrag, frei verschiebbar,
einzeln aus-/einschaltbar, per Sprache. Nachgebautes Ollama, kein Netz nötig. Aufruf: python tests/ki_reihenfolge_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-kio-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
os.environ["JARVIS_NEMOTRON_AUTO"] = "0"

BOLT, LIGHT, STD = "nemotron-3.5-bolt:e4b", "nemotron-3.5-lightning:30b", "qwen3.5:4b"
installiert = {STD, BOLT, "nomic-embed-text:latest", "qwen3.5:4b-jarvis-vorher"}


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
            return self._send(200, {"models": [{"name": n} for n in sorted(installiert)]})
        if urlparse(self.path).path == "/v2/library/nemotron-3.5-lightning/manifests/30b":  # Ollama-Bibliothek (klein, passt)
            return self._send(200, {"config": {"size": 10}, "layers": [{"size": 1000}]})
        self._send(404, {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if urlparse(self.path).path == "/api/chat":
            if body["model"] not in installiert:
                return self._send(404, {"error": "model not found"})
            return self._send(200, {"message": {"role": "assistant", "content": "Hier ist " + body["model"]}})
        if urlparse(self.path).path == "/api/pull":
            installiert.add(body["model"])
            return self._send(200, {"status": "success"})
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


async def secrets():
    return json.loads((await h.secrets_get()).body)


async def main():
    h._db_init()
    await h._ollama_installed_refresh(0)
    s = h._secrets_load()
    s["ai_order"] = "anthropic,lokal"  # so wie bisher gespeichert
    h._secrets_save(s)

    # Alle KIs stehen drin, Nemotron als eigener Eintrag (auch Lightning, nicht installiert)
    full = h._ai_order_full(h._secrets_load())
    check(full[:2] == ["anthropic", "lokal"], f"alte Reihenfolge bleibt: {full}")
    check(f"ollama:{BOLT}" in full and f"ollama:{LIGHT}" in full, f"Nemotron Bolt + Lightning drin: {full}")
    check(f"ollama:{STD}" not in full and not any("embed" in p for p in full), "aktives Modell nur als „lokal“, keine Embedding-Modelle")
    d = await secrets()
    L = {x["id"]: x for x in d["ai_list"]}
    check(L[f"ollama:{BOLT}"]["bereit"] and "Nemotron" in L[f"ollama:{BOLT}"]["name"], f"Bolt bereit mit Namen: {L[f'ollama:{BOLT}']}")
    check(not L[f"ollama:{LIGHT}"]["bereit"] and L[f"ollama:{LIGHT}"]["zustand"] in ("laden", "passt_nicht"), f"Lightning: nicht geladen {L[f'ollama:{LIGHT}']}")
    check(L["lokal"]["name"] == "Qwen 3.5 (4B)" and L["lokal"]["aktiv"] and L["lokal"]["art"] == "lokal" and STD in L["lokal"]["info"],
          f"lokaler Agent (qwen) drin, lesbarer Name: {L['lokal']}")
    check(L["anthropic"]["zustand"] == "schluessel" and L["anthropic"]["art"] == "extern", f"Claude ohne Schlüssel: {L['anthropic']}")
    check([x["id"] for x in d["ai_list"] if x["erste"]] == ["lokal"], f"ohne Schlüssel antwortet lokal zuerst: {[x['id'] for x in d['ai_list'] if x['erste']]}")
    check(h._ai_find("lokaler Agent") == "lokal", "„lokaler Agent“ -> lokal")
    check(d["ai_order"].split(",") == [x["id"] for x in d["ai_list"]], "ai_order und ai_list gleich sortiert")

    # Per Sprache: Nemotron ganz nach vorne
    out = await h.TOOLS["ki_reihenfolge"]["fn"]({"aktion": "setzen", "reihenfolge": "Nemotron, Claude, lokal"}, {})
    full = h._ai_order_full(h._secrets_load())
    check(full[:3] == [f"ollama:{BOLT}", "anthropic", "lokal"], f"Sprache setzt Nemotron zuerst: {full[:3]}")
    check("Nemotron" in out["reihenfolge"][0] and "[lokal]" in out["reihenfolge"][0] and "zuerst" in out["reihenfolge"][0], f"Antwort nennt Nemotron zuerst: {out['reihenfolge'][:2]}")

    # Speichern übers HUD (PUT) wie die Knöpfe
    class Req:
        def __init__(self, b):
            self.b = b

        async def json(self):
            return self.b
    order = [p for p in full if p != f"ollama:{BOLT}"] + [f"ollama:{BOLT}"]
    await h.secrets_put(Req({"ai_order": ",".join(order)}))
    check(h._ai_order_full(h._secrets_load())[-1] == f"ollama:{BOLT}", "HUD: Nemotron ganz nach hinten geschoben")
    await h.secrets_put(Req({"ai_order": ",".join([f"ollama:{BOLT}"] + order[:-1])}))

    # Chat folgt der Reihenfolge: ohne Schlüssel antwortet Nemotron (steht vor lokal)
    res = await h.ai_chat([{"role": "user", "content": "Hallo"}])
    check(res.get("model") == BOLT and BOLT in res.get("text", ""), f"Chat: Nemotron antwortet: {res}")

    # Aus-/Einschalten
    out = await h.TOOLS["ki_reihenfolge"]["fn"]({"aktion": "aus", "ki": "Nemotron"}, {})
    check(f"ollama:{BOLT}" in h._ai_off(h._secrets_load()) and "(aus)" in out["reihenfolge"][0], f"Nemotron aus: {out['reihenfolge'][:1]}")
    res = await h.ai_chat([{"role": "user", "content": "Hallo"}])
    check(res.get("model") == STD, f"Nemotron aus -> aktives Modell antwortet: {res}")
    await h.secrets_put(Req({"ai_off": "lokal," + f"ollama:{BOLT}"}))
    res = await h.ai_chat([{"role": "user", "content": "Hallo"}])
    check(not res.get("text"), f"alles aus -> keine Antwort: {res}")
    await h.TOOLS["ki_reihenfolge"]["fn"]({"aktion": "an", "ki": "Nemotron"}, {})
    res = await h.ai_chat([{"role": "user", "content": "Hallo"}])
    check(res.get("model") == BOLT, f"Nemotron wieder an: {res}")
    await h.secrets_put(Req({"ai_off": ""}))
    await h.secrets_put(Req({"ai_off": "gemini"}))
    check("gemini" not in h._ai_order(h._secrets_load()) and "gemini" in h._ai_order_full(h._secrets_load()),
          "Gemini aus: wird übersprungen, bleibt aber in der Liste")
    await h.secrets_put(Req({"ai_off": ""}))

    # Nicht installiertes Modell wird übersprungen
    await h.secrets_put(Req({"ai_order": f"ollama:{LIGHT},lokal"}))
    res = await h.ai_chat([{"role": "user", "content": "Hallo"}])
    check(res.get("model") == STD, f"Lightning fehlt -> nächste KI: {res}")

    # Umstieg aufs Nemotron als aktives Modell: Eintrag wird „lokal“, Qwen bekommt einen eigenen Eintrag
    await h.secrets_put(Req({"ai_order": f"ollama:{BOLT},anthropic,lokal"}))
    h.LOCAL_MODEL = BOLT
    full = h._ai_order_full(h._secrets_load())
    check(full[0] == "lokal" and f"ollama:{BOLT}" not in full and f"ollama:{STD}" in full, f"nach Umstieg: {full}")
    check(h._ai_find("qwen") == f"ollama:{STD}" and h._ai_find("nemotron") == "lokal", "Namen: qwen / nemotron richtig zugeordnet")
    h.LOCAL_MODEL = STD

    # Sicherungs-Kopie vom Modell-Update ist keine eigene KI
    check(not any("jarvis-vorher" in p for p in h._ai_order_full(h._secrets_load())), "Sicherungs-Kopie nicht in der Reihenfolge")

    # Weiteres Modell per Sprache laden (das aktive bleibt)
    out = await h.TOOLS["ki_reihenfolge"]["fn"]({"aktion": "laden", "ki": "Nemotron Lightning"}, {})
    check(out.get("gestartet") == LIGHT, f"Laden gestartet: {out}")
    for _ in range(50):
        await asyncio.sleep(0.1)
        if not h._mdl_lock.locked():
            break
    L = {x["id"]: x for x in (await secrets())["ai_list"]}
    check(LIGHT in installiert and L[f"ollama:{LIGHT}"]["zustand"] == "bereit" and h.LOCAL_MODEL == STD,
          f"Lightning geladen, aktives Modell bleibt: {L[f'ollama:{LIGHT}']}")
    out = await h.TOOLS["ki_reihenfolge"]["fn"]({"aktion": "laden", "ki": "lokal"}, {})
    check("fehler" in out, "aktives Modell laden -> Hinweis statt Unsinn")

    srv.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
