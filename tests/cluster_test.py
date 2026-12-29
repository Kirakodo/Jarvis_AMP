"""Cluster: PC und Raspberry Pi rechnen für den Server mit.

Echter HUD-Server (in diesem Prozess, über HTTP erreichbar) + echter Rechenhelfer (assets/jarvis_cluster.py) + zwei Ollama-Attrappen
(Server langsam, PC schnell). Prüft: Anmelden, Tempo messen, Bilder/Chat/Lernen auf dem Helfer, Ausfall mitten in der Antwort,
Platz machen für andere Programme, an/aus auf beiden Seiten, Summe für die Kachel, Abschrift in Stücken, Texterkennung, Sprache,
HUD am PC (/local/cluster).
Aufruf: python tests/cluster_test.py
"""
import asyncio
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-cluster-"))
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


class Ollama:
    """Attrappe: schreibt mit fester Geschwindigkeit, zählt die Anfragen."""

    def __init__(self, name, tps, modelle):
        self.name, self.tps, self.modelle, self.n, self.gleich, self.max, self.bodies, self.stirb = name, tps, modelle, {}, 0, 0, [], False
        self.abgebrochen = 0
        o = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _json(self, d, code=200):
                b = json.dumps(d).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path == "/api/tags":
                    return self._json({"models": [{"name": m, "digest": d, "size": 3_000_000_000} for m, d in o.modelle.items()]})
                self._json({"models": [{"name": m, "size": 100, "size_vram": 100} for m in o.modelle]})

            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                o.n[self.path] = o.n.get(self.path, 0) + 1
                o.bodies.append(b)
                if self.path == "/api/embed":
                    return self._json({"embeddings": [[1.0, 0.0, 0.5]] * len(b["input"])})
                if self.path != "/api/chat":
                    return self._json({})
                o.gleich += 1
                o.max = max(o.max, o.gleich)
                try:
                    woerter = min(20, (b.get("options") or {}).get("num_predict") or 20)
                    teile = [{"message": {"content": f"{o.name}{i} "}} for i in range(woerter)]
                    ende = {"done": True, "message": {"content": ""}, "eval_count": woerter, "eval_duration": int(woerter / o.tps * 1e9)}
                    if not b.get("stream"):
                        time.sleep(woerter / o.tps)
                        return self._json({**ende, "message": {"content": "".join(t["message"]["content"] for t in teile)}})
                    self.send_response(200)
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    for t in [*teile, ende]:
                        if o.stirb and t is teile[woerter // 2]:
                            t = {"error": "Grafikkarte weg"}
                        z = json.dumps(t).encode() + b"\n"
                        self.wfile.write(f"{len(z):x}\r\n".encode() + z + b"\r\n")
                        self.wfile.flush()
                        time.sleep(1 / o.tps)
                    self.wfile.write(b"0\r\n\r\n")
                except OSError:
                    o.abgebrochen += 1
                finally:
                    o.gleich -= 1
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


M = "qwen3.5:4b"
o_srv = Ollama("S", 10, {M: "aaa", "nomic-embed-text:latest": "eee"})
o_pc = Ollama("P", 100, {M: "aaa", "nomic-embed-text:latest": "eee"})
P = port()
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_OLLAMA=o_srv.url, JARVIS_CLUSTER_OLLAMA=o_pc.url, JARVIS_MODEL=M, JARVIS_HUD_PORT=str(P), JARVIS_VISION_MODEL=M)
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import numpy as np  # noqa: E402
import uvicorn  # noqa: E402


async def _kein_lernen():
    """Das echte Lernen startet 45 s nach dem Server von selbst. Auf langsamen Rechnern lief es mitten in die Zählung unten („eine Anfrage gleichzeitig“)."""
    return {}
h.learn_once = _kein_lernen

srv = uvicorn.Server(uvicorn.Config(h.app, host="127.0.0.1", port=P, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
bis = lambda f, s=20: next((True for _ in range(int(s * 10)) if f() or time.sleep(0.1)), False)  # noqa: E731
check(bis(lambda: srv.started and h._clu["loop"], 60), "Server läuft")
run = lambda co, t=60: asyncio.run_coroutine_threadsafe(co, h._clu["loop"]).result(t)  # noqa: E731
h._kv_set("model_bench", {M: {"tempo": 10.0, "ok": True, "t": int(time.time()), "werkzeuge": True, "bild": True}})

check(h._clu_bereit() == [] and h.clu_uebersicht()["summe"]["geraete"] == 1, "ohne Helfer: Server allein, Kachel zeigt trotzdem Werte")
r = run(h._ai_local_once([{"role": "user", "content": "Hallo"}], 10, 0.5))
check(r["text"].startswith("S0"), "ohne Helfer antwortet der Server wie bisher")

# ---- Helfer (PC) ----
spec = importlib.util.spec_from_file_location("jarvis_cluster", ROOT / "server" / "hud" / "assets" / "jarvis_cluster.py")
jc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jc)
check(isinstance(jc.grafikkarten(), list) and jc.vollbild() in (True, False), "Grafikkarten- und Vollbild-Erkennung laufen auf diesem System")
if os.name == "nt":
    check(all(isinstance(x, float) for x in jc._Pdh().lesen({os.getpid()})), "Windows-Zähler für die Grafikkarte lesbar")
jc.vollbild = lambda: False
jc.grafikkarten = lambda: [{"name": "Test-Radeon", "hersteller": "AMD", "vram_gb": 8.0}]
last = {"cpu": 5.0}


class Test(jc.Helfer):
    """Echte Schleifen, nur die Messwerte kommen aus dem Test (CI-Rechner sind immer belegt)."""

    def messen(self):
        self.mess.update(cpu=last["cpu"], ich=2.0 if self.jobs else 0.0, gpu=40.0 if self.jobs else 1.0, gpu_ich=40.0 if self.jobs else 0.0, vram=2.0)


hp = Test(f"http://127.0.0.1:{P}", dict, lambda: True, tmp / "pc", art="pc", start_warten=0.1)
hp.ps = type("Ps", (), {"__getattr__": lambda s, n: getattr(h.psutil, n), "sensors_battery": lambda s: None,
                        "virtual_memory": lambda s: type("V", (), {"total": 32 * 1024**3, "available": 20 * 1024**3})()})()
check(not (tmp / "pc").exists(), "Der Helfer legt beim Start keine Dateien an")
hp.start()
check(bis(lambda: h._clu_bereit()), "PC meldet sich am Server und ist bereit")
hid = hp.id
check(bis(lambda: h._clu_tempo(M) > 30), f"Tempo auf dem PC wird von selbst gemessen: {h._clu_tempo(M)} Wörter/s")
check(h._mdl_tempo_bekannt(M) == h._clu_tempo(M), "KI je Aufgabe kennt das bessere Tempo (Lokal zuerst springt seltener ins Internet)")

# ---- KI ----
o_srv.n.clear()
r = run(h._ai_local_once([{"role": "user", "content": "Hallo"}], 10, 0.5))
check(r["text"].startswith("P0") and r["text"].endswith("P9") and not o_srv.n.get("/api/chat"), f"Antwort kommt vom schnelleren PC: {r['text'][:20]}")
check(o_pc.bodies[-1]["options"].get("num_ctx") == h.KI_CTX, "gleiche Textlänge wie am Server")


async def stueck():
    return [x async for x in h._ollama_stream(M, [{"role": "user", "content": "Hallo"}], 20, 0.5, 30)]
s = run(stueck())
check(len(s) == 20 and s[0] == "P0 ", "Chat-Antwort fließt Stück für Stück vom PC")


async def viele(n):
    async def eins(i):
        return await h._vision_local(M, b"\x89PNG" + bytes([i]) * 40, "image/png", "Was ist das?", 20, False, 60.0)
    return await asyncio.gather(*(eins(i) for i in range(n)))
o_pc.max, t0 = 0, time.time()
s = run(viele(12))
check(all(x.startswith("P") for x in s) and o_pc.max >= 2, f"12 Bilder in {time.time() - t0:.1f} s, bis zu {o_pc.max} gleichzeitig auf der Grafikkarte (Server allein: 24 s)")
check(o_pc.bodies[-1]["messages"][0]["images"], "das Bild kommt am PC an")


async def lernen(n, frage):
    return await h._embed_with("lokal", ["Text"] * n, {}, frage)
v = o_pc.n.get("/api/embed", 0)
e, name = run(lernen(5, False))
check(len(e) == 5 and name == "ollama:nomic-embed-text" and o_pc.n.get("/api/embed", 0) == v + 1, "Lernen (viele Texte) rechnet der PC")
run(lernen(1, True))
check(o_pc.n["/api/embed"] == v + 1, "eine einzelne Suchfrage bleibt am Server")
o_pc.modelle["nomic-embed-text:latest"] = "neu"
hp._ollama_da(o_pc.url)
hp.weck.set()
bis(lambda: h._clu_helfer[hid]["status"]["modelle"]["nomic-embed-text:latest"] == "neu", 12)
run(lernen(5, False))
check(o_pc.n["/api/embed"] == v + 1, "anderer Modell-Stand auf dem PC: Vektoren rechnet nur der Server (sonst passen sie nicht zusammen)")

o_pc.stirb = True
r = run(h._ai_local_once([{"role": "user", "content": "Hallo"}], 10, 0.5))
check(r["text"].startswith("S0") and "P" not in r["text"], "PC fällt mitten in der Antwort aus: der Server antwortet vollständig")


async def chat():
    ctx = {"dev": "test", "text": "Hallo", "no_external": True, "base_system": "Du bist Jarvis."}
    return [e async for e in h.agent_events([{"role": "system", "content": "Du bist Jarvis."}, {"role": "user", "content": "Hallo"}], ctx)]
h._clu_helfer[hid]["pause"], o_pc.tps = 0, 10   # langsam genug, dass ein Teil schon im Chat steht
ev = run(chat())
o_pc.tps = 100
t = "".join(e.get("text", "") for e in ev if e["t"] == "delta")
check(t.startswith("P0 ") and "S0 " in t and "S19" in t and ev[-1]["t"] == "done" and "S19" in ev[-1]["text"],
      f"PC geht aus, während die Antwort schon im Chat steht: der Server schreibt sie fertig ({t[:40]}… {t[-12:]})")
o_pc.stirb = False
h._clu_helfer[hid]["pause"] = 0


async def ausgeschaltet():
    """Der PC meldet sich nicht mehr, gilt aber noch 25 s als da: nur die erste Frage wartet auf ihn."""
    g = {**h._clu_helfer[hid], "id": "pc-0000000000", "warte": [], "ev": asyncio.Event(), "t": time.time() - 10, "pause": 0}
    job = h._CluJob(g, "ki", {})
    try:
        async for _ in job.ereignisse():
            pass
    except h._CluWeg:
        pass
    finally:
        job.ende()
    return g["pause"] > time.time() + 10
check(run(ausgeschaltet()), "ausgeschalteter PC: die nächste Frage geht gleich an den Server")


async def nahtlos():
    """Zwei Geräte fallen nacheinander aus, die Fortsetzung wiederholt jeweils das Ende: nichts fehlt, nichts steht doppelt da."""
    teile = [["Der Zug nach Berlin ", "fährt um acht Uhr ab"], ["fährt um acht Uhr ab und ", "kommt gegen Mittag "], ["an."]]
    fragen = []

    async def stueck_alt(model, messages, *a):
        fragen.append(messages)
        n = len(fragen)
        for x in teile[n - 1]:
            yield x
        if n < 3:
            raise h._CluMitten("weg")
    alt, h._ollama_stueck = h._ollama_stueck, stueck_alt
    try:
        return "".join([x async for x in h._ollama_stream(M, [{"role": "user", "content": "Wann?"}], 20, 0.5, 30)]), fragen
    finally:
        h._ollama_stueck = alt
t, fr = run(nahtlos())
check(t == "Der Zug nach Berlin fährt um acht Uhr ab und kommt gegen Mittag an." and len(fr) == 3 and fr[2][1]["content"] == "Der Zug nach Berlin fährt um acht Uhr ab und kommt gegen Mittag ",
      f"zwei Ausfälle nacheinander: Antwort ganz und ohne Doppeltes ({t})")


async def lesen(kaputt, nur_handy):
    """Drei Handys; kaputt = wie viele beim Lesen ausfallen."""
    dran = []

    async def text(g, art, kopf, daten, grenze):
        dran.append(g["id"])
        if len(dran) <= kaputt:
            raise h._CluWeg("Akku leer")
        return "gelesen"
    hs = [{"id": f"hd-{i}", "status": {"art": "handy", "ocr": True}, "ocr_t": i} for i in range(3)]
    alt = h._clu_bereit, h._clu_platz, h._clu_text
    h._clu_bereit, h._clu_platz, h._clu_text = lambda: hs, lambda *a, **k: 1, text
    try:
        return await asyncio.wait_for(h._clu_ocr(b"x", "image/png", nur_handy=nur_handy), 5), dran
    finally:
        h._clu_bereit, h._clu_platz, h._clu_text = alt
check(run(lesen(2, True)) == ("gelesen", ["hd-0", "hd-1", "hd-2"]), "Handy fällt beim Lesen aus: das nächste liest die Seite")
check(run(lesen(3, True))[0] == "" and run(lesen(3, False))[0] == "", "alle Handys fallen aus: der Server ist dran, nichts hängt")

# ---- Deine Frage geht vor: Hintergrund-Arbeit auf dem PC hört auf und beginnt danach neu ----
async def neben(tun):
    tok = h._KI_NEBENBEI.set(True)
    try:
        return await tun
    finally:
        h._KI_NEBENBEI.reset(tok)


async def lern_schleife():
    """Lernen und Gedächtnis ordnen (alle 5 Minuten von selbst) zählt als Hintergrund, nicht als Frage von dir."""
    war, alt = asyncio.get_running_loop().create_future(), h.learn_once

    async def lernt():
        war.set_result(h._KI_NEBENBEI.get())
    h.learn_once = lernt
    t = asyncio.create_task(h._learn_loop(0))
    try:
        return await asyncio.wait_for(war, 5)
    finally:
        h.learn_once = alt
        t.cancel()
check(run(lern_schleife()) is True, "Gedächtnis ordnen läuft im Hintergrund und bremst deinen Chat nicht")


async def vorrang(hinten):
    a = asyncio.create_task(neben(hinten))
    ende = time.time() + 10
    while not o_pc.gleich and time.time() < ende:   # erst fragen, wenn der Hintergrund wirklich rechnet (auf langsamen Rechnern dauert schon der Start fast 1 s)
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.3)
    lief, t0 = o_pc.gleich, time.time()
    chat = [x async for x in h._ollama_stream(M, [{"role": "user", "content": "Hallo"}], 20, 0.5, 30)]
    t1, frueh = time.time() - t0, a.done()
    return lief, chat, t1, frueh, await a


async def bild_hinten():
    async with h.httpx.AsyncClient(timeout=60) as c:
        return (await h._ollama_post(c, "/api/chat", {"model": M, "messages": [{"role": "user", "content": "x"}], "stream": False, "options": {"num_predict": 20}}, live=False)).json()["message"]["content"]
ganz = "".join(f"P{i} " for i in range(20))
for was, tun in (("gestreamt", lambda: h._ai_local_once([{"role": "user", "content": "Tagebuch"}], 20, 0.5)), ("am Stück", bild_hinten)):
    bis(lambda: not h._clu_jobs, 10)
    h._clu_helfer[hid]["tempo"][M], o_pc.tps, weg = 100.0, 10, o_pc.abgebrochen
    lief, chat, t1, frueh, r = run(vorrang(tun()))
    r = r["text"] + " " if isinstance(r, dict) else r
    check(lief == 1 and "".join(chat) == ganz and not frueh and bis(lambda: o_pc.abgebrochen > weg, 5), f"Hintergrund ({was}) macht der Chat-Antwort Platz ({t1:.1f} s)")
    check(r == ganz, f"und kommt danach vollständig und ohne doppelte Teile ({r[:30]!r})")
h._clu_helfer[hid]["tempo"][M], o_pc.tps = 100.0, 100
check(bis(lambda: not h._clu_jobs, 5), "kein Auftrag bleibt liegen")

# ---- Gescannte Seiten: Handy zuerst, Bild-KI nur, wo sie besser ist ----
BRIEF = """Sehr geehrte Damen und Herren, wir berichten über den Aufenthalt des Patienten in
unserer Klinik. Die Aufnahme erfolgte wegen starker Schmerzen im rechten Knie nach einem
Sturz auf der Treppe. Bei der Untersuchung zeigte sich eine leichte Schwellung, die in
den folgenden Tagen gut zurück ging. Der Patient wurde mit einer Schiene versorgt und
kann das Bein wieder voll belasten. Wir bitten um eine Kontrolle in der Praxis nach zwei
Wochen und danken für die gute Zusammenarbeit mit Ihnen."""
TABELLE = "\n".join(f"Leukozyten\n{i},4\n4,0 - 10,0\nG/l" for i in range(30))
check(h._scan_fliesstext(BRIEF) and not h._scan_fliesstext(TABELLE) and not h._scan_fliesstext("Rechnung 5") and not h._scan_fliesstext("lhr Wnsch qe rtz ulm Kfd oo nn eerr tt " * 12),
      "Brief gilt als sauber gelesen, Tabelle, Einzeiler und Wortsalat nicht")
alt3, bildki, handytext = (h._clu_handys, h._clu_ocr, h.vision_describe), [], [BRIEF]


async def f_ocr(img, mime, nur_handy=False):
    return handytext[0]


async def f_bild(*a, **kw):
    bildki.append(1)
    return "Bild-KI", "lokal:x"
h._clu_handys, h._clu_ocr, h.vision_describe = lambda: 3, f_ocr, f_bild
check(run(h._scan_page(b"x", "image/png")) == (BRIEF, "Texterkennung am Handy") and not bildki, "Brief: das Handy reicht, keine Bild-KI")
handytext[0] = TABELLE
check(run(h._scan_page(b"x", "image/png"))[0] == "Bild-KI" and bildki, "Tabelle: weiter die Bild-KI")
h._clu_handys = lambda: 0
handytext[0] = BRIEF
check(run(h._scan_page(b"x", "image/png"))[0] == "Bild-KI", "ohne Handy bleibt alles wie bisher")
h._clu_handys, h._clu_ocr, h.vision_describe = alt3

# ---- Deine Programme gehen vor ----
tok = {}


async def hinter():
    h._KI_TASK.set("hintergrund")
    return await h._ai_local_once([{"role": "user", "content": "lange"}], 20, 0.5)
o_pc.tps = 4
f = asyncio.run_coroutine_threadsafe(hinter(), h._clu["loop"])
check(bis(lambda: hp.jobs), "Hintergrund-Arbeit läuft auf dem PC")
last["cpu"], t0 = 95.0, time.time()
check(bis(lambda: hp.grund and not hp.jobs, 8), f"anderes Programm braucht den PC: nach {time.time() - t0:.1f} s frei ({hp.grund})")
r = f.result(40)
check(r["text"].startswith("S0") and r["text"].count("S") == 20, "die Arbeit geht nicht verloren, der Server macht sie fertig")
o_pc.tps = 100
check(bis(lambda: h._clu_helfer[hid]["status"]["zustand"] == "platz", 12) and not h._clu_bereit(), "Server sieht „macht Platz“ und schickt nichts mehr")
check("macht gerade Platz" in h.clu_text(), h.clu_text()[:110])
last["cpu"] = 5.0
check(not bis(lambda: not hp.grund, 5) and bis(lambda: not hp.grund, 15), "erst nach 10 Sekunden Ruhe wieder dabei")
check(bis(lambda: h._clu_bereit(), 12), "Server verteilt wieder")

# ---- an/aus ----
hp.setzen(an=False)
check(bis(lambda: h.clu_cfg()["geraete"][hid]["an"] is False and not h._clu_bereit(), 12), "am PC ausgeschaltet: Server weiß es sofort")
check(json.loads((tmp / "pc" / "cluster.json").read_text(encoding="utf-8"))["an"] is False, "bleibt nach Neustart aus")
s = run(h.phase2_intent("Mein PC soll wieder mitrechnen", "test"))
check(s and "rechnet wieder mit" in s["say"] and bis(lambda: hp.einst["an"], 12), f"per Sprache wieder an: {s and s['say']}")
s = run(h.phase2_intent("Nimm höchstens 30 Prozent vom PC", "test"))
check("höchstens 30 %" in s["say"] and bis(lambda: hp.einst["anteil"] == 30, 12), s["say"])
s = run(h.phase2_intent("Schalte den Cluster aus", "test"))
check(s["handled"] and not h.clu_cfg()["an"] and not h._clu_bereit(), s["say"])
run(h.phase2_intent("Cluster an", "test"))
s = run(h.phase2_intent("Welche Geräte rechnen gerade mit?", "test"))
check(bis(lambda: h._clu_bereit(), 15) and "Kerne" in s["say"], s["say"][:160])
for t, soll in (("Mein PC soll nicht mehr mitrechnen", True), ("Wie viel nutzt du gerade von meinem PC?", True), ("Schalte das Licht aus", False), ("Mach den PC aus", False)):
    treffer = bool(h._R_CLU_AUS.match(t) or h._R_CLU_STAND.match(t))
    check(treffer == soll, f"Sprache: „{t}“ {'gehört' if soll else 'gehört nicht'} zum Cluster")

# ---- Summe für die Kachel ----
u = h.clu_uebersicht()
S, g = u["summe"], u["geraete"]
check(S["geraete"] == 2 and S["kerne"] == sum(x["kerne"] for x in g) and abs(S["ram_gb"] - sum(x["ram_gb"] for x in g)) < 0.2 and S["vram_gb"] == 8.0,
      f"Summe: {S['geraete']} Geräte, {S['kerne']} Kerne, {S['ram_gb']} GB RAM, {S['vram_gb']} GB Grafikspeicher")
check(S["erledigt"] > 15 and S["gpu"] is not None, f"erledigte Aufgaben gezählt: {S['erledigt']}")
with urllib.request.urlopen(f"http://127.0.0.1:{P}/j/cluster/fenster") as x:
    check(b"CLUSTER" in x.read(), "Fenster lädt")
with urllib.request.urlopen(f"http://127.0.0.1:{P}/j/cluster/verlauf") as x:
    check("points" in json.loads(x.read()), "Verlauf lädt")

# ---- Texterkennung ----
if os.name != "nt":
    b = tmp / "bin"
    b.mkdir()
    (b / "tesseract").write_text("#!/bin/sh\necho Rechnung Nummer 5\n")
    (b / "tesseract").chmod(0o755)
    alt = os.environ["PATH"]
    os.environ["PATH"] = f"{b}:{alt}"
    hp.weck.set()
    check(bis(lambda: h._clu_helfer[hid]["status"]["ocr"], 12) and run(h._clu_ocr(b"bild", "image/png")) == "Rechnung Nummer 5", "Texterkennung einer Seite auf dem PC")
    os.environ["PATH"] = alt

# ---- Abschrift in Stücken ----
rate, wer = 16000, []
ton = (np.sin(np.arange(rate * 400) / 20) * 8000).astype("<i2")
for sek in (88, 181, 268):
    ton[rate * sek: rate * sek + 8000] = 0
st = h._clu_schnitte(ton.tobytes())
check(b"".join(st) == ton.tobytes() and [round(len(x) / 32000) for x in st[:3]] == [88, 93, 87], f"geschnitten wird in den Pausen: {[round(len(x) / 32000) for x in st]} s")


class Seg:
    def __init__(self, t):
        self.text = t


class Whisper:
    def detect_language(self, x):
        return "de", 0.9, []

    def transcribe(self, x, **kw):
        def g():
            wer.append("server")
            time.sleep(0.6)
            yield Seg(f"[{round(len(x) / 16000)}]")
        return g(), None


async def fern(hh, art, kopf, daten, grenze):
    wer.append("pc")
    await asyncio.sleep(0.2)
    if wer.count("pc") == 2 and kaputt[0]:
        raise h._CluWeg("PC wird gebraucht")
    return f"[{round(len(daten) / 32000)}]"
kaputt = [False]
echt, h._clu_text, h._stt_get = h._clu_text, fern, lambda: Whisper()
h._clu_helfer[hid]["status"]["whisper"] = [h._stt_wanted()]
soll = " ".join(f"[{round(len(x) / 32000)}]" for x in st)
bis(lambda: h._clu_bereit())
for k in (False, True):
    kaputt[0] = k
    wer.clear()
    h._clu_helfer[hid]["status"]["whisper"] = [h._stt_wanted()]
    t = h._clu_abschrift(ton.tobytes())
    check(t == soll and {"server", "pc"} <= set(wer), f"lange Aufnahme auf Server + PC, Reihenfolge stimmt{', PC steigt mittendrin aus' if k else ''}: {t}")
check(h._clu_abschrift(ton.tobytes()[: 32000 * 60]) is None, "kurze Aufnahmen macht der Server allein")
h._clu_text = echt

# ---- Nur feste Auftragsarten, fremde Helfer-Ids abgelehnt ----
hp._starten({"id": "a" * 16, "art": "befehl", "body": "rm"})
check(not hp.jobs, "Der Helfer führt nur seine festen Auftragsarten aus")
try:
    urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{P}/j/cluster/holen", data=b'{"status":{"id":"../x"}}', headers={"Content-Type": "application/json"}))
    check(False, "ungültiger Helfer abgelehnt")
except urllib.error.HTTPError as x:
    check(x.code == 400, "ungültiger Helfer abgelehnt")

# ---- PC weg ----
hp.ende()
time.sleep(9)   # die letzte wartende Anfrage läuft noch aus
h._clu_helfer[hid]["t"] -= 60
r = run(h._ai_local_once([{"role": "user", "content": "Hallo"}], 10, 0.5))
check(r["text"].startswith("S0") and "nicht online" in h.clu_text(), "PC aus: der Server macht alles allein")

# ---- HUD am PC: Schalter in der Kopfzeile ----
if shutil.which("openssl"):
    pc = tmp / "hud-pc"
    pc.mkdir()
    shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", pc)
    shutil.copytree(ROOT / "server" / "hud" / "assets", pc / "assets")
    (pc / "index.html").write_text("x")
    P2 = port()
    p = subprocess.Popen([sys.executable, "-I", "hud_server.py"], cwd=pc, stdout=open(pc / "out.log", "wb"), stderr=subprocess.STDOUT,
                         env={**os.environ, "HOME": str(pc), "USERPROFILE": str(pc), "JARVIS_HUD_PORT": str(P2), "JARVIS_BACKEND": f"https://127.0.0.1:{port()}/api"})

    def lokal(body=None, kopf=True):
        r = urllib.request.Request(f"http://127.0.0.1:{P2}/local/cluster", data=json.dumps(body).encode() if body else None,
                                   headers={"Content-Type": "application/json", **({"X-Jarvis-Device": "pc-test"} if kopf else {})})
        try:
            with urllib.request.urlopen(r, timeout=5) as x:
                return json.loads(x.read())
        except urllib.error.HTTPError as x:
            return {"code": x.code}
        except OSError:
            return {}
    try:
        check(bis(lambda: "an" in lokal(), 90), f"Kopfzeile am PC bekommt Werte: {lokal()}")
        check(lokal(kopf=False).get("code") == 403, "fremde Webseiten können den Schalter nicht lesen oder drücken")
        check(lokal({"an": False})["zustand"] == "aus" and (pc / "data" / "cluster.json").exists(), "Schalter wirkt sofort, auch ohne Server")
    finally:
        p.terminate()
        p.wait(20)
    check("Traceback" not in (pc / "out.log").read_text(encoding="utf-8", errors="replace"), "keine Fehler im HUD-Dienst am PC")

print(f"\n{len(fehler)} Fehler" + (": " + "; ".join(fehler) if fehler else ""))
sys.stdout.flush()
os._exit(1 if fehler else 0)
