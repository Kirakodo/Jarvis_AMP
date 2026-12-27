"""OneDrive-Fotos (Sven 27.12.: nicht über Claude, das kostet pro Foto): liest nur die KI auf dem Server, nie heimlich eine Internet-KI,
auch nicht beim Fakten-Lernen und bei späteren Nachläufen. Umstellbar (Knopf, Sprache). Klappt ein Foto nicht: später noch einmal.
OneDrive, Ollama und Internet-KI sind nachgestellt. Aufruf: python tests/onedrive_fotos_test.py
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
    wie.update(warte=0.0, text="Ein Hund liegt im Garten neben einem roten Ball.", fehler=0, stueck=1, pause=0.0)


PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000100ffff03000006000557bfabd40000000049454e44ae426082")
liste: list[dict] = []


def lege(*namen):
    """Neue Dateien in OneDrive, die neueste zuerst genannt."""
    liste.clear()
    for i, n in enumerate(namen):
        liste.append({"id": f"id-{n}", "name": n, "size": 100, "file": {}, "cTag": "c", "parentReference": {"id": "r"},
                      "lastModifiedDateTime": f"2026-01-{28 - i:02d}", "webUrl": ""})
    h._q("DELETE FROM kv WHERE k LIKE 'od_delta:%'")


async def get(url, params=None):
    return {"value": list(liste), "@odata.deltaLink": "https://x/d"}


async def laden(iid):
    return PNG + iid.encode() if iid.endswith((".png", ".jpg")) else f"Inhalt von {iid}, ein kurzer Brief.".encode()


def zustand():
    return {r["name"]: (r["state"], r["tries"]) for r in h._q("SELECT name, state, tries FROM od_items WHERE folder=0")}


def leer():
    for t in ("od_items", "files", "facts"):
        h._q(f"DELETE FROM {t}")
    h._vision_memo.clear()
    neu()


async def main():
    h._db_init()
    h._p3_init()
    h._thoughts_init()
    h._brain_init()
    h._learn2_init()
    h._od_init()
    h._od_get, h._od_download = get, laden
    s = h._secrets_load()
    s.update(od_client_id="x", od_refresh_token="y", od_photos=True, ai_anthropic_key="k", ai_anthropic_model="claude-x")
    h._secrets_save(s)
    h.ki_modus_setzen("beste")  # schlimmster Fall: sonst darf Claude überall zuerst antworten
    await h._ollama_installed_refresh()

    neu()
    txt, how = await h.vision_describe(PNG + b"probe", "image/png")
    check(how == "anthropic" and netz and not lokal, f"Gegenprobe: ein normales Bild geht bei „Beste Antwort“ an Claude ({how})")

    leer()
    lege("a.png", "b.png", "brief.txt")
    tok = h._KI_CHAT.set(("anthropic", time.time()))  # Abgleich aus einem Chat gestartet, der auf Claude steht
    r = await asyncio.wait_for(h.od_sync(force=True), 60)
    h._KI_CHAT.reset(tok)
    hows = {f["name"]: f["how"] for f in h._q("SELECT name, how FROM files")}
    check(r["gelernt"] == 3 and all(hows[n].startswith("Bild (lokal:") for n in ("a.png", "b.png")), f"Standard: deine KI liest die Fotos: {hows}")
    bild_netz = [x for x in netz if "image_url" in str(x) or ".png" in str(x)]
    check(not bild_netz, f"Kein Foto und kein Foto-Text an eine Internet-KI ({len(bild_netz)})")
    check(any("a.png" in str(x) for x in lokal), "Auch die Fakten aus dem Foto lernt deine KI")
    neu()
    h._kv_set("docfacts_done", [])
    await h.learn_once()
    check(not [x for x in netz if ".png" in str(x)], "Auch der spätere Lernlauf gibt nichts vom Foto ins Internet")
    check(float(h._kv_get("od_tempo_foto", 0)) > 0 and float(h._kv_get("od_tempo", 0)) > 0, "Tempo für Fotos und Dokumente getrennt gemessen")

    leer()
    lege("c.png", "d.png", "e.png", "brief2.txt")
    wie["fehler"] = 500
    r = await asyncio.wait_for(h.od_sync(force=True), 60)
    z = zustand()
    check(not [x for x in netz if "image_url" in str(x)], "Deine KI scheitert: trotzdem kein Foto ins Internet")
    check(z["c.png"] == z["d.png"] == ("neu", 1) and z["e.png"] == ("neu", 0) and z["brief2.txt"][0] == "ok" and r["gelernt"] == 1,
          f"Fotos bleiben offen, nach zweimal ist Pause, Dokumente laufen weiter: {z}")
    check(not h._q("SELECT id FROM files WHERE name LIKE '%.png'"), "Kein leer gelerntes Foto")
    o = h.od_stand()
    check(o["fotos"] == 3 and o["foto_halt"] and o["rest"] is None and "3 Fotos warten" in h.od_stand_sagen(o), f"Stand sagt, warum: {h.od_stand_sagen(o)}")
    for _ in range(4):
        await asyncio.wait_for(h.od_sync(force=True), 60)
    check([zustand()[n][0] for n in ("c.png", "d.png", "e.png")] == ["fehler"] * 3, f"Nach drei Versuchen Schluss: {zustand()}")

    neu()
    a = json.loads((await h.onedrive_fotos_ki(Req({"ki": "netz"}))).body)
    check(a["ok"] and "Geld" in a["msg"] and zustand()["c.png"] == ("neu", 0), f"Umstellen: {a['msg']}, gescheiterte Fotos kommen noch einmal dran")
    await asyncio.wait_for(h.od_sync(force=True), 60)
    how = h._q("SELECT how FROM files WHERE name='c.png'", one=True)["how"]
    check("anthropic" in how, f"Mit Erlaubnis liest wieder Claude: {how}")
    check((await h.onedrive_fotos_ki(Req({"ki": "quatsch"}))).status_code == 400, "Unsinn wird abgelehnt")

    for satz, ki in (("lies die onedrive-fotos lokal ein", "lokal"), ("lies onedrive bilder mit claude", "netz"), ("nimm für onedrive fotos nicht mehr claude", "lokal"),
                     ("nimm für onedrive fotos eine internet-ki", "netz")):
        x = await h._th_talk(satz)
        check(bool(x) and h.od_foto_ki() == ki, f"„{satz}“ -> {x and x['say']}")
    for satz in ("welche ki liest die onedrive fotos, claude?", "lies das bild mit claude", "was kostet das lesen der onedrive fotos mit claude?"):
        check(await h._th_talk(satz) is None and h.od_foto_ki() == "netz", f"„{satz}“ stellt nichts um")
    check("kostet nichts" in (await h.nf_onedrive("fotos lokal"))["text"] and h.od_foto_ki() == "lokal", "Auch als Werkzeug für die KI")

    leer()
    lege("f.png", "brief3.txt")

    gefragt = []

    async def keins():
        gefragt.append(1)
        return ""
    h._vision_model = keins
    lege("nur-text.txt")
    await asyncio.wait_for(h.od_sync(force=True), 60)
    check(not gefragt and zustand()["nur-text.txt"][0] == "ok", "Ohne wartende Fotos wird nicht nach dem Bild-Modell gefragt (bremste den Start des Laufs)")
    lege("f.png", "brief3.txt")
    await asyncio.wait_for(h.od_sync(force=True), 60)
    z = zustand()
    check(z["f.png"] == ("neu", 0) and z["brief3.txt"][0] == "ok" and "kein Modell" in h.od_stand()["foto_halt"], f"Kein Bild-Modell auf dem Server: Foto wartet: {z}")
    print("\n" + (f"{len(fehler)} FEHLER" if fehler else "ALLES OK"))
    os._exit(1 if fehler else 0)


asyncio.run(main())
