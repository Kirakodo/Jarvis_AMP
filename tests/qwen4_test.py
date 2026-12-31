"""Qwen 4 (35B): am PC mit llama.cpp (Klasse Turbo in assets/jarvis_cluster.py), am Server als neues Hauptmodell.

Echter HUD-Server + echter Rechenhelfer + Attrappen für Ollama, llama-server und die Download-Seite. Prüft: Übersetzung Ollama <-> llama.cpp,
passende Fassung je Grafikkarte/RAM, Laden mit Abbruch und Prüfsumme, Selbst-Einrichtung, Antworten vom PC, „ohne Filter“ wechselt das Modell,
Bilder bleiben beim alten Weg, Ausfall, Platz machen bei Spiel und vollem Speicher, Sprache, Umstellen des Servers.
Aufruf: python tests/qwen4_test.py
"""
import asyncio
import hashlib
import importlib.util
import io
import json
import os
import shutil
import socket
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-qwen4-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_", "OLLAMA_")) or k.lower() in ("http_proxy", "https_proxy", "all_proxy")]:
    os.environ.pop(k)
fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was, flush=True)
    if not ok:
        fehler.append(was)


def port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Basis(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, d, code=200):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _stueck(self, z: bytes):
        self.wfile.write(f"{len(z):x}\r\n".encode() + z + b"\r\n")
        self.wfile.flush()


def start(handler) -> str:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_port}"


# ---- Attrappe 1: Ollama am Server (langsam) ----
M = "qwen3.5:4b"
bilder = []


class Ollama(Basis):
    def do_GET(self):
        self._json({"models": [{"name": M, "digest": "aaa", "size": 3_000_000_000}]})

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/api/chat":
            return self._json({})
        if any(m.get("images") for m in b["messages"]):
            bilder.append(b)
        n = min(8, (b.get("options") or {}).get("num_predict") or 8)
        ende = {"done": True, "message": {"content": ""}, "eval_count": n, "eval_duration": int(n / 3 * 1e9)}
        if not b.get("stream"):
            return self._json({**ende, "message": {"content": "S0 S1"}})
        self.send_response(200)
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for t in [{"message": {"content": f"S{i} "}} for i in range(n)] + [ende]:
            self._stueck(json.dumps(t).encode() + b"\n")
        self.wfile.write(b"0\r\n\r\n")


# ---- Attrappe 2: Download-Seite, bricht einmal mittendrin ab ----
dateien, abrufe = {}, []


class Seite(Basis):
    def do_GET(self):
        d = dateien[self.path]
        von = int((self.headers.get("Range") or "bytes=0-")[6:].rstrip("-"))
        abrufe.append((self.path, von))
        if von >= len(d):
            return self._json({}, 416)
        self.send_response(206 if von else 200)
        self.send_header("Content-Length", str(len(d) - von))
        self.end_headers()
        if self.path == "/q-2.gguf" and not von:
            self.wfile.write(d[:3_000_000])
            self.wfile.flush()
            self.connection.shutdown(2)
            self.close_connection = True
            return
        self.wfile.write(d[von:])


# ---- Attrappe 3: llama-server (eigenes Programm, wie in echt) ----
LLAMA = tmp / "llama_attrappe.py"
LLAMA.write_text(r'''
import json, os, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
a = sys.argv[1:]
w = lambda k: a[a.index(k) + 1]
anteil = w("--moe-cache-cpu-share") if "--moe-cache-cpu-share" in a else "0"
name, ab, merk = w("--alias"), time.time() + 0.8, os.environ["TEST_MERK"]
if os.path.exists(merk + ".kaputt"):
    print("ggml_cuda_init: failed to initialize CUDA"); sys.exit(3)
if os.path.exists(merk + ".blind") and "--mmproj" in a:
    print("clip: out of memory"); sys.exit(3)
with open(merk, "a") as f:
    f.write(json.dumps(a) + "\n")
with open(merk + ".env", "w") as f:
    json.dump([k for k in os.environ if k.startswith("LLAMA_")], f)
if os.path.exists(merk + ".eng") and int(w("--fit-target")) > int(open(merk + ".eng").read()):
    print("moe-cache-fit: the model does not fit in the device memory without its experts either, nothing is changed", flush=True)
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *x): pass
    def js(self, d, c=200):
        b = json.dumps(d).encode(); self.send_response(c); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        self.js({"status": "ok"}, 200 if time.time() > ab else 503)
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]:
            return self.js({"error": {"message": "Invalid API Key"}}, 401)
        with open(merk + ".fragen", "a", encoding="utf-8") as f:
            f.write(json.dumps(b) + "\n")
        self.send_response(200); self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
        def s(d):
            z = b"data: " + (d if isinstance(d, bytes) else json.dumps(d).encode()) + b"\n\n"
            self.wfile.write(f"{len(z):x}\r\n".encode() + z + b"\r\n"); self.wfile.flush()
        t = "F" if "abliter" in name else "Q"
        n = min(12, b.get("max_tokens") or 12)
        lang = "LANGSAM" in str(b["messages"])
        for i in range(n):
            s({"choices": [{"index": 0, "delta": {"content": f"{t}{i} "}, "finish_reason": None}]}); time.sleep(0.5 if lang else 0.01)
        s({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "timings": {"predicted_n": n, "predicted_ms": n * 25 / {"0.5": 1.4, "0.8": 1.2}.get(anteil, 1), "prompt_n": 5, "prompt_ms": 9}})
        s(b"[DONE]"); self.wfile.write(b"0\r\n\r\n")
srv = ThreadingHTTPServer(("127.0.0.1", int(w("--port"))), H); srv.daemon_threads = True; srv.serve_forever()
''', encoding="utf-8")
MERK = tmp / "llama_starts"
os.environ["TEST_MERK"] = str(MERK)

P = port()
o_url = start(Ollama)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_OLLAMA=o_url, JARVIS_CLUSTER_OLLAMA="http://127.0.0.1:9", JARVIS_MODEL=M, JARVIS_HUD_PORT=str(P), JARVIS_VISION_MODEL=M)
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402
import uvicorn  # noqa: E402

spec = importlib.util.spec_from_file_location("jarvis_cluster", ROOT / "server" / "hud" / "assets" / "jarvis_cluster.py")
jc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jc)
check(jc.QWEN4 == h._MDL_QWEN4 and jc.QWEN4_FREI == h._MDL_UNZENSIERT, "PC und Server meinen dieselben Modelle")

# ---- Übersetzung ----
a = jc.llama_anfrage({"model": "x", "think": False, "format": "json", "options": {"num_predict": 50, "temperature": 0.1}, "tools": [{"type": "function"}], "messages": [
    {"role": "user", "content": "Licht an"}, {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "licht", "arguments": {"an": True}}}, {"function": {"name": "uhr", "arguments": {}}}]},
    {"role": "tool", "content": "ok"}, {"role": "tool", "content": "12:00"}]})
rufe = a["messages"][1]["tool_calls"]
check([m.get("tool_call_id") for m in a["messages"][2:]] == [x["id"] for x in rufe] and json.loads(rufe[0]["function"]["arguments"]) == {"an": True},
      "Werkzeug-Ergebnisse gehören zum richtigen Aufruf")
check(a["max_tokens"] == 50 and a["temperature"] == 0.1 and a["response_format"] == {"type": "json_object"} and a["chat_template_kwargs"] == {"enable_thinking": False},
      "Länge, Temperatur, JSON und „nicht nachdenken“ kommen an")
z = [json.loads(x) for x in jc.llama_zeilen(["data: " + json.dumps(d) for d in (
    {"choices": [{"delta": {"reasoning_content": "hm"}}]}, {"choices": [{"delta": {"content": "Hal"}}]}, {"choices": [{"delta": {"content": "lo"}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "licht", "arguments": "{\"an\":"}}]}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "true}"}}]}}]},
    {"choices": [{"delta": {}, "finish_reason": "tool_calls"}], "timings": {"predicted_n": 20, "predicted_ms": 500, "prompt_n": 3, "prompt_ms": 1}})] + ["", "data: [DONE]"], "x")]
check(z[0]["message"]["thinking"] == "hm" and "".join(x["message"]["content"] for x in z) == "Hallo", "Text kommt Stück für Stück, Nachdenken getrennt")
check(z[-2]["message"]["tool_calls"] == [{"function": {"name": "licht", "arguments": {"an": True}}}] and z[-1]["done"] and z[-1]["eval_count"] / z[-1]["eval_duration"] * 1e9 == 40,
      "Werkzeug-Aufruf zusammengesetzt, Tempo stimmt (40 Wörter/s)")
for zeilen, was in ((["data: " + json.dumps({"choices": [{"delta": {"content": "Hal"}}]})], "Abbruch mitten in der Antwort"), (['data: {"error":{"message":"out of memory"}}'], "Fehler von llama.cpp")):
    try:
        list(jc.llama_zeilen(zeilen, "x"))
        check(False, was)
    except RuntimeError as x:
        check(True, f"{was} fällt auf: {x}")

# ---- Welche Fassung passt? ----
speicher = {"total": 64.0, "available": 50.0}
karte = {"name": "NVIDIA GeForce RTX 4070", "hersteller": "NVIDIA", "vram_gb": 12.0}
last = {"cpu": 5.0, "gpu": 1.0}
jc.vollbild = lambda: spiel[0]
spiel = [False]
jc.grafikkarten = lambda: [dict(karte)]


class Test(jc.Helfer):
    def messen(self):
        self.mess.update(cpu=last["cpu"], ich=0.0, gpu=last["gpu"], gpu_ich=0.0, gpu_fremd=last["gpu"], vram=2.0)


hp = Test(f"http://127.0.0.1:{P}", dict, lambda: True, tmp / "pc", art="pc", start_warten=0.1)
hp.ps = type("Ps", (), {"__getattr__": lambda s, n: getattr(h.psutil, n), "sensors_battery": lambda s: None,
                        "disk_usage": lambda s, p: type("D", (), {"total": 1e12, "used": 1e11, "free": 9e11})(),
                        "virtual_memory": lambda s: type("V", (), {k: int(v * 1024**3) for k, v in speicher.items()})()})()
tu = hp.turbo
jc.platform.machine = lambda: "AMD64"
for ram, name, vram, soll in ((64, "RTX 4070", 12, "Q4"), (32, "RTX 3060", 12, "Q2"), (32, "RTX 4090", 24, "Q4"), (16, "RTX 4060", 8, ""), (64, "GT 1030", 2, "")):
    speicher["total"] = ram
    hp.gpus = [{**karte, "name": name, "vram_gb": vram}]
    check(tu.stufe()[0] == soll and (soll or tu.stufe()[1]), f"{name} mit {vram} GB, {ram} GB RAM: {soll or tu.stufe()[1]}")
speicher["total"] = 64.0
echt_which, echt_run, treiber = jc.shutil.which, jc._run, ["591.44"]
jc.shutil.which = lambda n, *k: "/x" if n == "nvidia-smi" else echt_which(n, *k)
jc._run = lambda c, *k, **w: treiber[0] if c[0] == "nvidia-smi" else echt_run(c, *k, **w)
for name, her, t, soll in (("NVIDIA GeForce RTX 4070", "NVIDIA", "591.44", "cuda13"), ("NVIDIA GeForce RTX 4070", "NVIDIA", "560.10", "cuda12"),
                           ("NVIDIA GeForce GTX 1080 Ti", "NVIDIA", "591.44", "cuda12"), ("NVIDIA GeForce GTX 1660", "NVIDIA", "591.44", "cuda13"), ("AMD Radeon RX 7800", "AMD", "", "vulkan")):
    treiber[0], hp.gpus = t, [{"name": name, "hersteller": her, "vram_gb": 12.0}]
    check(tu.weg() == soll, f"{name}, Treiber {t or '-'}: {soll}")
jc.shutil.which, jc._run = echt_which, echt_run
hp.gpus = []

# ---- Kleine Attrappen-Dateien statt 70 GB ----
s_url, sys_n = start(Seite), "win" if os.name == "nt" else "linux"
exe_n = "llama-server.exe" if os.name == "nt" else "llama-server"
b = io.BytesIO()
if os.name == "nt":
    with zipfile.ZipFile(b, "w") as zf:
        zf.writestr(exe_n, "x")
    arch = "llama.zip"
else:
    with tarfile.open(fileobj=b, mode="w:gz") as tf:
        for n, inhalt in (("llama-b1/llama-server", b"x"), ("llama-b1/libggml.so.0", b"y")):
            ti = tarfile.TarInfo(n)
            ti.size, ti.mode = len(inhalt), 0o755
            tf.addfile(ti, io.BytesIO(inhalt))
        ti = tarfile.TarInfo("llama-b1/libggml.so")
        ti.type, ti.linkname = tarfile.SYMTYPE, "libggml.so.0"
        tf.addfile(ti)
    arch = "llama.tar.gz"
dateien["/" + arch] = b.getvalue()
for n, gr in (("q-1.gguf", 1000), ("q-2.gguf", 9_000_000), ("f-1.gguf", 5000)):
    dateien["/" + n] = os.urandom(gr)
summe = lambda n: hashlib.sha256(dateien["/" + n]).hexdigest()  # noqa: E731
jc._LL = s_url + "/"
jc._LL_DATEIEN = {(sys_n, w): [(arch, summe(arch))] for w in ("cuda13", "cuda12", "vulkan")}
echt_gguf = jc._GGUF
check(all(len(x[2]) == 64 and "/resolve/" in x[0] and len(x[0].split("/resolve/")[1].split("/")[0]) == 40 for v in echt_gguf.values() for x in v),
      "echte Modell-Dateien: fester Stand und Prüfsumme je Datei")
jc._GGUF = {**{(jc.QWEN4, q): [(f"{s_url}/{n}", len(dateien["/" + n]), summe(n)) for n in ("q-1.gguf", "q-2.gguf")] for q in ("Q4", "Q2")},
            **{(jc.QWEN4_FREI, q): [(f"{s_url}/f-1.gguf", 5000, "0" * 64)] for q in ("Q4", "Q2")}}   # erst mit falscher Prüfsumme
dateien["/auge.gguf"] = os.urandom(3000)
check(len(jc._BILD[2]) == 64 and "/resolve/3491e7cd" in jc._BILD[0], "Bild-Datei: fester Stand und Prüfsumme")
jc._BILD = (f"{s_url}/auge.gguf", 3000, summe("auge.gguf"))
jc.TURBO_PORT = port()
tu.url = f"http://127.0.0.1:{jc.TURBO_PORT}"
echt_start = jc._start


def ersatz_start(cmd, **kw):
    i = cmd.index("--kind") + 1
    return echt_start(cmd[:i] + [sys.executable, str(LLAMA)] + cmd[i + 1:], **kw)


jc._start = ersatz_start

srv = uvicorn.Server(uvicorn.Config(h.app, host="127.0.0.1", port=P, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
bis = lambda f, s=20: next((True for _ in range(int(s * 10)) if f() or time.sleep(0.1)), False)  # noqa: E731
check(bis(lambda: srv.started and h._clu["loop"], 60), "Server läuft")
run = lambda co, t=90: asyncio.run_coroutine_threadsafe(co, h._clu["loop"]).result(t)  # noqa: E731
h._kv_set("model_bench", {M: {"tempo": 3.0, "ok": True, "t": int(time.time()), "werkzeuge": True, "bild": True}})
pushes = []


async def push(text, *a, **k):
    pushes.append(text)


h.push = push
starts = lambda: [json.loads(x) for x in MERK.read_text().splitlines()] if MERK.exists() else []  # noqa: E731
os.environ.update(LLAMA_ARG_N_CPU_MOE="99", LLAMA_ARG_MOE_CACHE_MIB="3600", LLAMA_MOE_CACHE_IN_GRAPH="0")   # Tipp aus einem Video, gilt für 12-GB-Karten
hp.start()
check(bis(lambda: h._clu_bereit()), "PC meldet sich am Server")
hid = hp.id
check(not (tmp / "pc" / "llama").exists() and h.clu_uebersicht()["geraete"][1]["turbo"]["passt"], "Server weiß: Qwen 4 passt auf diesen PC. Noch nichts geladen")

# ---- Einrichten: von selbst ----
run(h._clu_turbo_auto())
check(not h._kv_get("turbo_auto", None), "Selbst-Einrichtung wartet, bis der PC ein paar Minuten da ist")
h._clu_helfer[hid]["seit"] -= 999
run(h._clu_turbo_auto())
check((h._kv_get("turbo_auto", None) or {}).get("id") == hid and bis(lambda: hp.setup.get("fehler"), 60), f"richtet sich selbst ein, kaputte Datei fällt auf: {hp.setup.get('fehler')}")
check(("/q-2.gguf", 0) in abrufe and any(p == "/q-2.gguf" and v > 0 for p, v in abrufe), "abgebrochener Download geht an der gleichen Stelle weiter")
check(tu.da() == [jc.QWEN4], "Qwen 4 ist da, die beschädigte Fassung wird nicht benutzt")
if os.name != "nt":
    check((tu.exe.parent / "libggml.so").is_symlink() and os.access(tu.exe, os.X_OK), "Programm richtig entpackt (Unterordner weg, ausführbar)")
x = starts()[0]
check("--moe-cache-fit" in x and "--kv-unified" in x and x[x.index("--host") + 1] == "127.0.0.1" and x[x.index("-m") + 1].endswith("q-1.gguf"), "startet mit --moe-cache-fit, nur auf diesem PC erreichbar")
check(x[x.index("--mmproj") + 1].endswith("auge.gguf") and x[x.index("--fit-target") + 1] == "2560", "Bild-Datei ist dabei, dafür bleibt mehr Platz auf der Karte frei")
umg = json.loads(Path(str(MERK) + ".env").read_text())
check(umg == ["LLAMA_API_KEY"], f"feste Werte aus Windows (LLAMA_ARG_…) überstimmen die Automatik nicht: {umg}")
check(tu.key not in json.dumps(x), "Schlüssel steht nicht in der Befehlszeile")
check(bis(lambda: h._clu_helfer[hid]["tempo"].get(jc.QWEN4), 25), f"Tempo wird von selbst gemessen: {h._clu_helfer[hid]['tempo']}")
run(h._clu_turbo_auto())
check(len(pushes) == 1 and "40 Wörter/s" in pushes[0], f"Meldung: {pushes}")
jc._GGUF.update({(jc.QWEN4_FREI, q): [(f"{s_url}/f-1.gguf", 5000, summe("f-1.gguf"))] for q in ("Q4", "Q2")})
s = run(h.phase2_intent("Richte Qwen 4 auf meinem PC ein", "test"))
check(s["handled"] and "ohne Filter" in s["say"] and bis(lambda: len(tu.da()) == 2, 30), f"Sprache: {s['say']}")
check(bis(lambda: jc.QWEN4_FREI in h._clu_turbo(h._clu_helfer[hid]), 15) and len(starts()) == 1, "die Fassung ohne Filter kommt dazu, ohne das laufende Modell zu stören")


# ---- Antworten ----
def frag(aufgabe="", text="Hallo", n=10, **kw):
    async def f():
        h._KI_TASK.set(aufgabe)
        return await h._ai_local_once([{"role": "user", "content": text}], n, 0.5, **kw)
    return run(f())


r = frag()
check(r["text"].startswith("Q0") and r["model"] == h._MDL_QWEN4, f"Frage ans Hauptmodell beantwortet Qwen 4 am PC, ehrlich gemeldet: {r['model']}")
check(h._mdl_tempo_bekannt(M) == 40 and h._kia_note_schnell(h._secrets_load(), "lokal", "chat") >= 4, "KI je Aufgabe rechnet mit Qwen 4 am PC (seltener Internet-KI)")
r = frag(json_mode=True)
q = json.loads((tmp / "llama_starts.fragen").read_text(encoding="utf-8").splitlines()[-1])
check(q["response_format"] == {"type": "json_object"} and q["model"] == h._MDL_QWEN4, "JSON-Antworten auch")


async def bild():
    return await h._vision_local(M, b"\x89PNG" + b"1" * 40, "image/png", "Was ist das?", 20, False, 60.0)
check(bis(lambda: h._clu_helfer[hid]["status"]["turbo"].get("bild"), 10) and run(bild()).startswith("Q0") and not bilder, "Bilder sieht Qwen 4 am PC an")
q = json.loads((tmp / "llama_starts.fragen").read_text(encoding="utf-8").splitlines()[-1])["messages"][-1]["content"]
check(q[0]["image_url"]["url"].startswith("data:image/") and ";base64," in q[0]["image_url"]["url"] and q[-1]["text"], "Bild kommt im richtigen Format an")
tu.merken(bild_fehler=1)
check(bis(lambda: not h._clu_helfer[hid]["status"]["turbo"].get("bild"), 15) and run(bild()).startswith("S0") and bilder, "ohne Bild-Datei macht Bilder der Server")
tu.merken(bild_fehler=0)

# ---- Wann bekommt der PC die Frage? (Sven, 26.12.: PC 4,6 und Server 3,1 Wörter/s, der Server rechnete trotzdem allein) ----
H_, echt_lm = h._clu_helfer[hid], h.LOCAL_MODEL
echt_bench, echt_tempo = h._kv_get("model_bench", {}), dict(H_["tempo"])
h.LOCAL_MODEL = h._MDL_QWEN4
for srv_t, pc_t, soll in ((3.1, 4.6, True), (3.1, 3.5, True), (3.1, 2.0, False), (12.0, 4.6, True), (0, 2.0, True)):
    h._kv_set("model_bench", {h._MDL_QWEN4: {"tempo": srv_t, "ok": True, "t": 1}})
    H_["tempo"][jc.QWEN4] = pc_t
    check((h._clu_waehle(h._MDL_QWEN4, True) is H_) == soll, f"du wartest, Server {srv_t}, PC {pc_t} Wörter/s: {'PC' if soll else 'Server'}")
H_["tempo"][jc.QWEN4] = 2.0
check(next(g for g in h.clu_uebersicht()["geraete"] if g["id"] == hid)["nur_hintergrund"] is False and h._clu_waehle(h._MDL_QWEN4, False) is H_, "Hintergrund-Arbeit geht immer auch an den PC")
h.LOCAL_MODEL = echt_lm
check(hp.annehmen()["ki"] == 2, "mit Qwen 4 höchstens zwei Antworten gleichzeitig")
j1 = h._CluJob(H_, "ki", {})
H_["warte"].remove(j1)
check(h._clu_waehle(h._MDL_QWEN4, False) is None and h._clu_waehle(M, False) is None, "ein Platz bleibt für dich frei")
j2 = h._CluJob(H_, "ki", {})
H_["warte"].remove(j2)
H_["tempo"][jc.QWEN4] = 9.0
h._clu_merke_tempo(H_, jc.QWEN4, {"eval_count": 80, "eval_duration": 72e9})
check(H_["tempo"][jc.QWEN4] == 9.0, "zwei Antworten gleichzeitig machen die Messung nicht schlecht")
j1.ende()
h._clu_merke_tempo(H_, jc.QWEN4, {"eval_count": 80, "eval_duration": 8e9}, fest=True)
check(H_["tempo"][jc.QWEN4] == 10.0, "eigene Messung ersetzt den alten Wert")
j2.ende()
h._kv_set("model_bench", echt_bench)
H_["tempo"].clear()
H_["tempo"].update(echt_tempo)
H_["ev"].set()
a, b_ = h._cpu_prozent(), h.clu_uebersicht()["geraete"][0]["cpu"]
check(a == b_, f"Kachel Server und Cluster zeigen dieselbe CPU-Last ({a} %)")


async def genau():
    h._CLU_GENAU.set(True)
    return await h._ai_local_once([{"role": "user", "content": "x"}], 10, 0.5)
check(run(genau())["text"].startswith("S0"), "der Programmier-Test misst wirklich das gefragte Modell")
r = frag("frei")
check(r["text"].startswith("F0") and r["model"] == h._MDL_UNZENSIERT and len(starts()) == 2, "„ohne Filter“ wechselt am PC auf die unzensierte Fassung")
r = frag("hintergrund")
check(r["text"].startswith("S0") and tu.geladen == jc.QWEN4_FREI, "Hintergrund-Arbeit wechselt das Modell nicht hin und her")
tu.zuletzt -= 700
tu.pflege()
check(bis(lambda: tu.geladen == jc.QWEN4, 15), "nach 10 Minuten Ruhe wieder das normale Modell")
bis(lambda: h._clu_helfer[hid]["status"]["turbo"]["geladen"] == jc.QWEN4, 15)

# ---- Deine Programme gehen vor ----
def offen():
    with socket.socket() as x:
        x.settimeout(1)
        return x.connect_ex(("127.0.0.1", jc.TURBO_PORT)) == 0


f = asyncio.run_coroutine_threadsafe(h._ai_local_once([{"role": "user", "content": "LANGSAM"}], 12, 0.5), h._clu["loop"])
check(bis(lambda: hp.jobs, 10), "lange Antwort läuft am PC")
spiel[0], t0 = True, time.time()
check(offen() and bis(lambda: not offen(), 8), f"Spiel startet: llama.cpp nach {time.time() - t0:.1f} s beendet, Grafikkarte ganz frei")
check(f.result(40)["text"].startswith("S0"), "die Antwort macht der Server fertig")
check(bis(lambda: h._clu_helfer[hid]["status"]["zustand"] == "platz", 15) and frag()["text"].startswith("S0"), "solange antwortet der Server")
spiel[0] = False
check(bis(lambda: not hp.grund, 25), "Spiel zu: PC wieder frei")
tu.gestoppt -= 200
tu.pflege()
check(bis(lambda: tu.geladen == jc.QWEN4, 15), "Qwen 4 lädt von selbst wieder")
speicher["available"] = 2.5
check(bis(lambda: not tu.laeuft(), 8) and not hp.grund and tu.nutzbar() == [], "Arbeitsspeicher wird knapp: nur das große Modell geht raus")
speicher["available"] = 50.0
Path(str(MERK) + ".blind").write_text("1")
tu.gestoppt -= 200
tu.pflege()
check(bis(lambda: tu.geladen == jc.QWEN4, 20) and not tu.sieht and not tu.fehler, "Bild-Datei passt nicht auf die Karte: startet ohne sie weiter")
tu.stopp()
Path(str(MERK) + ".kaputt").write_text("1")
tu.gestoppt -= 200
tu.pflege()
check(bis(lambda: tu.fehler, 15) and "CUDA" in tu.fehler and tu.nutzbar() == [], f"startet llama.cpp nicht, steht der Grund da: {tu.fehler}")
bis(lambda: not h._clu_turbo(h._clu_helfer[hid]), 15)
check(frag()["text"].startswith("S0"), "und der Server antwortet")
Path(str(MERK) + ".kaputt").unlink()
tu.pause = 0

# ---- Kleine Karte (6 GB): Reserve so wählen, dass --moe-cache-fit greift (am PC gemessen: schreibt 15 statt 10 Wörter/s) ----
bis(lambda: not hp.setup["laeuft"] and not tu.aktiv and not tu.laedt, 30)
gpus, eng = [dict(g) for g in hp.gpus], Path(str(MERK) + ".eng")
hp.gpus = [{**g, "vram_gb": 6.0} for g in hp.gpus]
_pflege, tu.pflege = tu.pflege, lambda: None


def klein_start(grenze):
    eng.write_text(str(grenze))
    tu.stopp()
    tu.eng, vor = 0, len(starts())
    tu.sicher(jc.QWEN4)
    tu.fertig()
    return [(x[x.index("--fit-target") + 1], "--ubatch-size" in x) for x in starts()[vor:]]


check(klein_start(1500) == [("1400", False)], "kleine Karte: mit 1400 MB Reserve, Lesegröße wählt llama.cpp selbst")
r = klein_start(1300)
check(r == [("1400", False), ("1200", False)] and tu.laeuft(), f"greift es nicht, sofort mit etwas weniger Reserve: {r}")
r = klein_start(100)
check(r == [("1400", False), ("1200", False), ("2048", True)] and tu.laeuft(), f"zu wenig Platz: wie bisher mit viel Reserve: {r}")
tu.mehr_frei = 512
check("2560" in tu.argumente(jc.QWEN4), "war der Grafikspeicher einmal voll, bleibt mehr frei")
tu.mehr_frei, tu.eng, hp.gpus, tu.pflege = 0, 0, gpus, _pflege
eng.unlink()
tu.stopp()
tu.sicher(jc.QWEN4)
tu.fertig()

# ---- Prozessor hilft beim Schreiben: einmal messen, wenn niemand am PC ist, und das Schnellste nehmen ----
echt_u, ruhe = jc.untaetig, [5.0]
jc.untaetig = lambda: ruhe[0]
hp.gpus = [{**g, "vram_gb": 6.0} for g in hp.gpus]
tu.pflege, tu.mess_t, tu.mess_n = lambda: None, 0.0, 0
bis(lambda: not tu.aktiv and not tu.laedt and not hp.gpu_grund and not hp.grund, 30)
tu.zuletzt = tu.gestoppt = time.time() - 100
check(not tu._mess_faellig() and "--moe-cache-cpu-share" not in tu.argumente(jc.QWEN4), "jemand am PC: es wird nicht gemessen, nichts ist umgestellt")
ruhe[0] = 9999.0
check(tu._mess_faellig(), "niemand am PC: jetzt wird gemessen")
tu.anteil_messen()
t = tu.anteil_tempo()
check(set(t) == {"0", "0.5", "0.8"} and t["0.5"] > t["0.8"] > t["0"] and tu.anteil() == "0.5" and not tu.misst, f"schnellster Anteil gewählt: {t}")
x = tu.argumente(jc.QWEN4)
check(x[x.index("--moe-cache-cpu-share") + 1] == "0.5" and not tu._mess_faellig(), "Qwen 4 startet damit, gemessen wird nur einmal")
tu.eng = 2
check("--moe-cache-cpu-share" not in tu.argumente(jc.QWEN4), "ohne Zwischenspeicher auf der Karte bleibt er weg")
tu.eng = 0
vorher, tu.zuletzt = (tu.laeuft(), tu.mit_anteil), time.time() - 100
_pflege()
check(vorher == (True, "0.8") and not tu.laeuft(), "der letzte Probe-Wert bleibt nicht stehen")
tu.merken(anteil={"key": tu._mess_schluessel(), "tempo": {"0": 10.0, "0.5": 10.3, "0.8": 9.0}})
check(tu.anteil() == "0", "unter 5 % Gewinn bleibt alles wie bisher")
tu.merken(anteil={"key": "andere Karte", "tempo": {"0": 1.0, "0.5": 9.0, "0.8": 1.0}})
check(tu.anteil() == "0" and tu.anteil_tempo() == {}, "Werte einer anderen Karte zählen nicht")
echt_lauf, tu.mess_n = tu._mess_lauf, 0


def gestoert():
    tu.mess_halt = True
    return echt_lauf()


tu._mess_lauf = gestoert
tu.anteil_messen()
check(tu.anteil_tempo() == {} and not tu.misst and not tu.aktiv and tu.mess_n == 1, "fragt jemand etwas, bricht die Messung ab und merkt sich nichts Falsches")
del tu._mess_lauf
jc.untaetig, hp.gpus, tu.pflege, tu.mess_n = echt_u, gpus, _pflege, 0
tu.stopp()
tu.sicher(jc.QWEN4)
tu.fertig()

# ---- Kleine Karte: einfache Fragen an das kleine Modell, schwierige an Qwen 4 (am PC gemessen: 38 statt 15 Wörter/s) ----
dateien["/k-1.gguf"] = os.urandom(4000)
for q in ("Q4", "Q2"):
    jc._GGUF[(jc.SCHNELL, q)] = [(f"{s_url}/k-1.gguf", 4000, summe("k-1.gguf"))]
check(len(echt_gguf[(jc.SCHNELL, "Q4")][0][2]) == 64 and jc.SCHNELL == h._MDL_SCHNELL, "kleines Modell: feste Prüfsumme, Server und PC meinen dasselbe")
check(jc.SCHNELL not in tu.da() and tu.zuerst() == jc.QWEN4 and not tu.schnell_an(), "große Karte: Qwen 4 bleibt allein")
hp.gpus = [{**g, "vram_gb": 6.0} for g in hp.gpus]
tu.versuche, tu.versuch_t = 0, 0.0
tu.pflege()
check(bis(lambda: jc.SCHNELL in tu.da() and not hp.setup["laeuft"], 30), "kleine Karte: Jarvis lädt das kleine Modell von selbst nach")
tu.zuletzt -= 400
tu.pflege()
check(bis(lambda: tu.geladen == jc.SCHNELL, 15), "in Ruhe liegt das kleine Modell bereit")
x = starts()[-1]
check(x[x.index("--gpu-layers") + 1] == "all" and not {"--moe-cache-fit", "--moe-cache-cpu-share", "--mmproj"} & set(x), "es liegt ganz auf der Grafikkarte")
H2 = h._clu_helfer[hid]
bis(lambda: H2["status"]["turbo"].get("geladen") == jc.SCHNELL and jc.SCHNELL in h._clu_turbo(H2), 15)


def gelesen():
    return json.loads((tmp / "llama_starts.fragen").read_text(encoding="utf-8").splitlines()[-1])["model"]


def dann(name):
    return bis(lambda: H2["status"]["turbo"].get("geladen") == name, 15)


n = len(starts())
r = frag("chat")
check(gelesen() == jc.SCHNELL and r["model"] == jc.SCHNELL and len(starts()) == n, f"einfache Frage: kleines Modell, ohne Wechsel, ehrlich gemeldet: {r['model']}")
tu.merken(bild_fehler=0)
check(bis(lambda: H2["status"]["turbo"].get("bild"), 15), "Bilder kann der PC weiter ansehen (dafür lädt er Qwen 4)")
frag("hintergrund")
check(len(starts()) == n and gelesen() == jc.SCHNELL, "Hintergrund-Arbeit nimmt, was geladen ist")
frag("code")
check(gelesen() == jc.QWEN4 and tu.geladen == jc.QWEN4 and dann(jc.QWEN4), "Programmieren: Qwen 4")
frag("chat")
check(gelesen() == jc.QWEN4, "die nächste Frage kurz danach beantwortet Qwen 4 weiter, statt umzuladen")
H2["schwer_t"] = 0
frag("chat")
check(gelesen() == jc.SCHNELL and dann(jc.SCHNELL), "später wieder das kleine Modell")


async def schwer():
    h._KI_TASK.set("chat")
    h._CLU_SCHWER.set(True)
    return await h._ai_local_once([{"role": "user", "content": "x"}], 10, 0.5)
run(schwer())
check(gelesen() == jc.QWEN4 and dann(jc.QWEN4), "schwierige Chat-Frage: Qwen 4")
for t, z, sch, soll in (("Wie spät ist es in Tokio?", "", 0, False), ("Stell einen Timer auf 5 Minuten", "", 1, False), ("Vergleiche diese zwei Verträge", "", 0, True), ("x" * 700, "", 0, True),
                        ("Buch das", "PLAN für diesen Auftrag (Schritt für Schritt", 0, True), ("Das war falsch", "DER NUTZER SAGT, DASS ETWAS NICHT STIMMT", 0, True), ("Mach weiter", "", 3, True)):
    check(h._clu_schwer_text(t, z, sch) == soll, f"{t[:32]}: {'Qwen 4' if soll else 'klein'}")
H2["schwer_t"] = 0
check(h.clu_schnell(False)["ok"] and h.clu_cfg()["schnell"] is False and h._clu_welches(H2, M, None, "chat") == jc.QWEN4, "abschaltbar: Qwen 4 beantwortet alles")
check(bis(lambda: hp.wunsch.get("schnell") is False, 15) and tu.zuerst() == jc.QWEN4, "der PC weiß es und hält Qwen 4 bereit")
h.clu_setzen("", an=True)
check(h.clu_cfg()["schnell"] is False, "Cluster an/aus ändert die Wahl nicht")
h.clu_schnell(True)
bis(lambda: hp.wunsch.get("schnell"), 15)
tu.merken(schnell_fehler=int(time.time()))
check(jc.SCHNELL not in tu.da() and tu.zuerst() == jc.QWEN4, "startet das kleine Modell nicht, macht Qwen 4 wieder alles")
tu.merken(schnell_fehler=0)
hp.gpus = gpus
tu.sicher(jc.QWEN4)
tu.fertig()
bis(lambda: jc.SCHNELL not in h._clu_turbo(H2), 15)

# ---- Neuere llama.cpp-Version (Fenster Updates): erst probieren, dann tauschen, sonst zurück ----
NEU = "b99999"
endung = {"win": "zip", "linux": "tar.gz"}
namen = [f"llama-{NEU}-bin-{'win' if s == 'win' else 'ubuntu'}-{w}-x64.{e}" for s, e in endung.items() for w in ("cuda-13.9", "cuda-13.10", "cuda-12.8", "vulkan")]
namen += [f"cudart-llama-bin-win-cuda-{v}-x64.zip" for v in ("13.10", "12.8")] + [f"cudart-llama-{NEU}-bin-ubuntu-cuda-{v}-x64.tar.gz" for v in ("13.10", "12.8")]
assets = [{"name": n, "digest": "sha256:" + summe(arch)} for n in namen]
d, fehlt = jc.llama_dateien(NEU, assets)
check(not fehlt and len(d) == 6 and "13.10" in d["win/cuda13"][0][0] and len(d["linux/cuda12"]) == 2, "alle Fassungen einer neuen Version gefunden, höchstes CUDA zuerst")
check(jc.llama_dateien(NEU, [a for a in assets if "ubuntu-vulkan" not in a["name"]])[1] == ["linux vulkan"]
      and jc.llama_dateien(NEU, [{**a, "digest": None} for a in assets])[0] == {}, "fehlt eine Fassung oder Prüfsumme, fällt es auf")
gut = {"version": NEU, "dateien": d, "t": 5}
check(jc.llama_gueltig(gut) == gut and not any(jc.llama_gueltig(x) for x in (None, {}, {**gut, "version": "b1"}, {**gut, "version": "../b99999"}, {**gut, "dateien": {}},
      {**gut, "dateien": {**d, "win/vulkan": [["../../x.zip", "0" * 64]]}}, {**gut, "dateien": {**d, "win/vulkan": [["llama-x.zip", "kurz"]]}})), "nur echte, neuere Angaben vom Server zählen")
for _n in namen:
    dateien[f"/{NEU}/{_n}"] = dateien["/" + arch]
jc._LL_BASIS = s_url + "/"
tu.pflege = lambda: None   # Selbstpflege aus, hier geht es Schritt für Schritt
bis(lambda: not hp.setup["laeuft"] and not tu.aktiv, 30)
alt_ver = tu.programm()
echt_probe, probe = jc.llama_probe, {"grund": f"llama.cpp {NEU} kennt --fit-target nicht mehr."}
jc.llama_probe = lambda exe, ver: probe["grund"] if ver == NEU else ""
tu.neuer = jc.llama_gueltig(gut)
with httpx.Client(timeout=20, trust_env=False) as c:
    tu._programm_laden(c)
    check(tu.programm() == alt_ver == jc.LL_VER and tu.exe.exists() and "--fit-target" in tu.merken()["programm_fehler"]["text"] and tu.soll()["version"] == jc.LL_VER,
          "Probe schlägt fehl: die alte Version bleibt und die neue wird nicht nochmal geladen")
    probe["grund"] = ""
    tu.neuer = jc.llama_gueltig({**gut, "t": 6})
    tu._programm_laden(c)
    check(tu.programm() == NEU and tu.merken()["programm_alt"] == alt_ver and (tu.ordner / "programm.alt").exists(), "neuer Auftrag, Probe gut: getauscht, die alte bleibt vorerst")
jc._start = lambda cmd, **kw: echt_start([sys.executable, "-c", "import sys; sys.exit(3)"], **kw) if tu.programm() == NEU else ersatz_start(cmd, **kw)
tu.sicher(jc.QWEN4)
tu.fertig()
check(tu.programm() == alt_ver and tu.laeuft() and tu.merken()["programm_fehler"]["auftrag"] == 6 and not (tu.ordner / "programm.alt").exists(),
      "neue Version startet nicht: die alte läuft sofort weiter")
h._bst_eigen_set("llamacpp", {**gut, "t": 6})
del tu.pflege
hp.weck.set()
check(bis(lambda: not h._bst_eigen("llamacpp"), 30) and h._bst_passt("llamacpp")["version"] == NEU, "der Server erfährt es und nimmt überall die alte Version")
jc.llama_probe, jc._start = echt_probe, ersatz_start
_o = tmp / "probe"
_o.mkdir()
if os.name != "nt":
    def _llama(hilfe):
        (_o / "llama-server").write_text(f"#!/bin/sh\n[ \"$1\" = --version ] && echo 'version: 1.2.0 (build 99999, x)' >&2 || echo '{hilfe}'\n")
        (_o / "llama-server").chmod(0o755)
        return jc.llama_probe(_o / "llama-server", NEU)
    check(_llama(" ".join(jc._LL_SCHALTER)) == "" and "--kv-unified nicht" in _llama(" ".join(x for x in jc._LL_SCHALTER if x != "--kv-unified")), "Probe merkt, wenn ein Schalter fehlt")

# ---- Fenster, Entfernen ----
g = h.clu_uebersicht()["geraete"][1]
check(g["turbo"]["da"] and g["tempo_qwen4"] == 40 and "qwen(g)" in h._CLU_HTML, "Fenster Cluster zeigt Qwen 4")
hp.entfernen()
check(not (tmp / "pc" / "llama").exists() and not tu.da(), "„KI entfernen“ löscht auch Qwen 4")
run(h._clu_turbo_auto())
check(not h._clu_helfer[hid].get("befehl"), "entfernt bleibt entfernt")
hp.ende()

# ---- Server: Umstellen auf Qwen 4 ----
gb = lambda x: type("V", (), {"total": int(x * 1e9), "free": 9e11})()  # noqa: E731
echt_ps, h.psutil = h.psutil, type("P", (), {"virtual_memory": staticmethod(lambda: gb(ram[0])), "disk_usage": staticmethod(lambda p: gb(1000))})
ram = [64]
check(h._mdl_fit(36_000_000_000, h._MDL_QWEN4)[0], "Server mit 64 GB: passt")
ram[0] = 40
check(h._mdl_fit(36_000_000_000, h._MDL_QWEN4)[0] and not h._mdl_fit(36_000_000_000, "anderes")[0], "Server mit 40 GB: passt, weil die Tabelle auf der Platte bleibt")
ram[0] = 32
check(not h._mdl_fit(36_000_000_000, h._MDL_QWEN4)[0], "Server mit 32 GB: zu klein, wird nicht versucht")
h.psutil = echt_ps
rufe, antwort = [], [{"ok": False, "meldung": "Ollama ist zu alt für qwen4:35b-a3b."}]


async def remote(c, n):
    return {"digest": "x", "size": 36_000_000_000}


async def update(ziel, vorne=False):
    rufe.append((ziel, vorne))
    return antwort[0]


h._mdl_remote, h.model_update, h._mdl_fit = remote, update, lambda size, name="": (True, "passt")
run(h._qwen4_auto())
antwort[0] = {"ok": True, "meldung": "Jarvis nutzt jetzt qwen4:35b-a3b"}
run(h._qwen4_auto())
run(h._qwen4_auto())
check(rufe == [(h._MDL_QWEN4, True)] * 2 and h._kv_get("qwen4_auto", {})["ok"], "Server stellt einmal um, bei zu altem Ollama später nochmal")
check(not h._clu_ersetzbar(M), "wählst du danach selbst ein anderes Hauptmodell, gilt deine Wahl")

srv.should_exit = True
print(f"\n{len(fehler)} Fehler" if fehler else "\nAlles OK")
os._exit(1 if fehler else 0)
