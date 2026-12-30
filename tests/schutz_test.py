"""Schutz für Hardware und Speicher: Temperatur-Grenzen, Reserve in RAM und Grafikspeicher, Spiele im Fenster, kleine Grafikkarten,
übrig gebliebene KI-Prozesse, wachsender Verbrauch, Schutzpause am Server.
Anlass (Sven, 26.12.): PC ruckelte, während Qwen 4 auf einer GTX 980 Ti (6 GB) neben Minecraft rechnete.
Aufruf: python tests/schutz_test.py
"""
import asyncio
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-schutz-"))
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_", "OLLAMA_"))]:
    os.environ.pop(k)
(tmp / "assets").mkdir()
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
shutil.copy2(ROOT / "server" / "hud" / "assets" / "jarvis_cluster.py", tmp / "assets" / "jarvis_cluster.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was, flush=True)
    if not ok:
        fehler.append(was)


spec = importlib.util.spec_from_file_location("jarvis_cluster", ROOT / "server" / "hud" / "assets" / "jarvis_cluster.py")
jc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jc)
import psutil  # noqa: E402

# ---- Temperatur ----
T = type("T", (), {})


def fuehler(**kw):
    x = T()
    x.current, x.critical, x.high, x.label = kw.get("grad"), kw.get("kritisch"), None, ""
    return x


class Ps:
    Error = psutil.Error
    grad, kritisch, frei, gesamt = 50.0, 100.0, 40.0, 64.0
    name = "coretemp"

    def __getattr__(self, n):
        return getattr(psutil, n)

    def sensors_temperatures(self):
        return {self.name: [fuehler(grad=self.grad, kritisch=self.kritisch)]} if self.grad else {}

    def sensors_battery(self):
        return None

    def virtual_memory(self):
        v = T()
        v.total, v.available = int(self.gesamt * 1024**3), int(self.frei * 1024**3)
        return v


ps = Ps()
s = jc.Schutz(ps)
s.cpu_messen()
check(s.grund() == "" and s.grenze["cpu"] == 85, "50 °C: alles gut, Grenze 85 °C")
ps.grad = 86.0
s.cpu_messen()
check("86 °C" in s.grund(), f"86 °C: {s.grund()}")
ps.grad = 78.0
s.cpu_messen()
check(s.grund() != "", "78 °C: kühlt noch weiter ab, kein Hin und Her")
ps.grad = 74.0
s.cpu_messen()
check(s.grund() == "", "74 °C: weiter geht's")
ps.kritisch = 90.0
s.cpu_messen()
check(s.grenze["cpu"] == 80, "verträgt die CPU weniger, liegt die Grenze tiefer")
ps.kritisch, ps.grad, ps.name = None, 82.0, "cpu_thermal"
pi = jc.Schutz(ps, "pi")
pi.cpu_messen()
check(pi.grund() != "", "Raspberry Pi: Pause schon ab 80 °C")
s.setzen("gpu", 81.0, 92.0)
check("Grafikkarte" in s.grund(), f"Grafikkarte: {s.grund()}")
s.setzen("gpu", None)
check(s.grund(True) == "", "Grafikkarte nicht lesbar: rechnet erst mal")
s.seit -= jc.DAUER_MAX + 1
check("Pause" in s.grund(True) and "Pause" in s.grund(False), "aber höchstens 10 Minuten am Stück, dann Pause")
s.pause = 0
check(s.grund(False) == "", "danach geht es weiter")
check(jc.ram_grenzen(64)[0] >= 1.5 and jc.ram_grenzen(64)[1] > jc.ram_grenzen(64)[0] and jc.ram_grenzen(8)[0] == 1.5, "Arbeitsspeicher: Reserve wächst mit dem Speicher")

# ---- Windows-Zähler richtig zusammenzählen (Werte vom echten PC) ----
p = jc._Pdh.__new__(jc._Pdh)
p.dll = type("D", (), {"PdhCollectQueryData": staticmethod(lambda q: 0)})
p.q, p.last, p.vram, p.pvram, p.grad = 0, "last", "vram", "pvram", "grad"
L = "luid_0x00000000_0x0000C5D4_phys_0"
werte = {"last": [(f"pid_10_{L}_eng_1_engtype_Compute_0", 43.0), (f"pid_10_{L}_eng_3_engtype_Copy", 29.0), (f"pid_20_{L}_eng_0_engtype_3D", 7.0),
                  (f"pid_30_{L}_eng_0_engtype_3D", 17.0), (f"pid_40_{L}_eng_0_engtype_3D", 10.0)],
         "vram": [(L, 5.3 * 1024**3)], "pvram": [(f"pid_20_{L}", 408 * 1024**2), (f"pid_40_{L}", 401 * 1024**2)], "grad": [("x", 301.0)]}
p._werte = lambda h: werte[h]
g, ich, v = p.lesen({10})
check((g, ich) == (77.0, 43.0) and round(v, 1) == 5.3, f"3D und Rechnen zusammengezählt: {g} % gesamt, {ich} % Jarvis (vorher: 43 %)")
check(p.je_pid[20] == [7.0, 408.0], "Last und Grafikspeicher je Programm")
check(p.fremd == 34.0, f"andere Programme brauchen {p.fremd} % (Kopieren von Qwen 4 zählt nicht als fremd)")

# ---- Helfer: Spiel im Fenster, kleine Karte ----
jc.vollbild = lambda: False
namen = {20: "javaw.exe", 40: "chrome.exe", 10: "llama-server.exe", 30: "msedge.exe"}


class PsH(Ps):
    def Process(self, pid=None):  # noqa: N802
        if pid in namen:
            x = T()
            x.name = lambda: namen[pid]
            return x
        return psutil.Process(pid)


ps = PsH()
hp = jc.Helfer("http://127.0.0.1:9", dict, lambda: True, tmp / "pc", art="pc")
hp.ps = hp.schutz.ps = ps
hp.grund = ""
hp.gpus = [{"name": "NVIDIA GeForce GTX 980 Ti", "hersteller": "NVIDIA", "vram_gb": 6.0}]
hp._pdh = p
hp._spiel_suchen({10})
check(hp.spiel == "", "ein einzelner Messwert reicht nicht")
hp._spiel_suchen({10})
check(hp.spiel == "Minecraft/Java", f"Minecraft im Fenster erkannt, Chrome und Jarvis nicht: {hp.spiel}")
check(hp._sperre() == ("Minecraft/Java läuft (Spiel oder 3D-Programm)", True), "Jarvis hört sofort auf")
vorne = [20]
jc.vordergrund = lambda: vorne[0]
check(hp._sperre()[1], "Spiel vorne: Pause")
vorne[0] = 40
check(hp._sperre()[1], "kurz zum Browser gewechselt: noch Pause")
hp.spiel_vorne -= jc.SPIEL_WEG_S + 1
check(hp._sperre()[0] == "" and hp.spiel != "", "Spiel liegt länger im Hintergrund: Jarvis rechnet mit")
hp._spiel_suchen({10})
check(hp._sperre()[0] == "", "auch wenn es weiter erkannt wird")
vorne[0] = 20
check(hp._sperre()[1], "zurück im Spiel: sofort Pause")
vorne[0] = None
hp.spiel_vorne = 0
check(hp._sperre()[1], "nicht feststellbar: gilt als gespielt")
p.je_pid = {}
for _ in range(4):
    hp._spiel_suchen({10})
check(hp.spiel == "" and hp._sperre()[0] == "", "Spiel zu: weiter geht's")

# ---- Wache: Qwen 4 nicht wegen eigener Last oder einer kurzen Spitze beenden (Sven 26.12.: startete alle 2 Minuten neu) ----
def wache(folge, ich=42.0, treiber=80.0):
    """Je Messwert 3 Durchläufe wie echt (messen alle 3 s, Wache jede Sekunde). Wie oft wurde Qwen 4 beendet?"""
    n, schritt = [0], [0]

    def messen():
        i = schritt[0] // 3
        schritt[0] += 1
        if i >= len(folge):
            hp.halt.set()
            return
        hp.schutz.t = 1000.0 + i
        hp.mess.update(cpu=20.0, ich=10.0, gpu=treiber, gpu_ich=ich, gpu_fremd=folge[i], vram=4.0)
    alt = hp.messen, hp.turbo.stopp, hp.halt
    hp.messen, hp.turbo.stopp, hp.halt = messen, lambda: n.__setitem__(0, n[0] + 1), type("H", (threading.Event,), {"wait": lambda self, t=None: self.is_set()})()
    hp._wache()
    hp.messen, hp.turbo.stopp, hp.halt = alt
    hp.gpu_grund, hp.schutz.t = "", 0.0
    return n[0]


check(wache([20, 25, 20, 30, 25], ich=10.0) == 0, "Treiber meldet 80 %, Jarvis rechnet gerade wenig: Qwen 4 bleibt")
check(wache([20, 63, 30, 55, 20]) == 0, "kurze Spitzen anderer Programme: Qwen 4 bleibt")
check(wache([20, 70, 70, 70, 70]) == 1, "andere Programme brauchen die Karte länger: Qwen 4 geht")
tu = hp.turbo
tu.dateien = lambda n: [Path("m.gguf")]
tu.bild_da = lambda: True
a = tu.argumente(jc.QWEN4)
tu.eng = 2
a = tu.argumente(jc.QWEN4)
check("--ubatch-size" in a and a[a.index("--ubatch-size") + 1] == "1024" and "--ubatch-size" in jc._LL_SCHALTER, "kein Platz für mehr auf der Karte: liest lange Anfragen in größeren Stücken (am PC gemessen 40 % schneller)")
tu.eng = 0
a = tu.argumente(jc.QWEN4)
check("--no-mmproj-offload" in a and a[a.index("-c") + 1] == "24576" and a[a.index("--fit-target") + 1] == "1400" and a[a.index("--cache-ram") + 1] == "2048",
      "kleine Karte: Bilder rechnet die CPU, 1,4 GB bleiben frei")
hp.gpus[0]["vram_gb"] = 12.0
a = tu.argumente(jc.QWEN4)
check("--no-mmproj-offload" not in a and a[a.index("-c") + 1] == "65536" and a[a.index("--fit-target") + 1] == "2560", "große Karte: wie bisher")
hp.gpus[0]["vram_gb"] = 6.0
hp.ki_url, ruhe = "x", [5.0]
jc.untaetig = lambda: ruhe[0]
check(hp.annehmen()["ki"] == 1 and hp.annehmen()["nur_live"], "kleine Karte, du sitzt am PC: nur eine Antwort zur Zeit, kein Hintergrund")
ruhe[0] = 999.0
check(hp.annehmen()["ki"] >= 1 and not hp.annehmen().get("nur_live"), "niemand am PC: auch Hintergrund-Arbeit")
ps.grad = 90.0
hp.schutz.cpu_messen()
check(hp._sperre()[1] and "CPU" in hp._sperre()[0], "zu heiß: sofort aufhören")
ps.grad = 0
hp.schutz.cpu_messen()
hp.einst["anteil"] = 100
check(hp.threads == max(1, hp.kerne // 2), "CPU-Temperatur nicht lesbar: höchstens die halbe CPU, auch bei Anteil 100 %")
ps.frei = 1.0
check(hp._sperre() == ("Arbeitsspeicher ist knapp", True), "Arbeitsspeicher knapp: sofort aufhören")
ps.frei = 40.0

# ---- Speicher: wachsender Verbrauch, übrig gebliebene Prozesse ----
w = jc.Wuchs(4.0)
check(not any(w.messen(1, 6.0) for _ in range(60)), "gleichbleibender Verbrauch ist kein Leck")
w.neu()
n = next(i for i in range(300) if w.messen(1, 6.0 + i * 0.1))
check(40 < n < 90, f"stetig wachsender Verbrauch fällt nach {n} Minuten auf")
check(not w.messen(2, 30.0), "neu gestartetes Programm beginnt von vorn")
check(jc.eigener_speicher(psutil, os.getpid()) > 0.005, "eigener Speicher messbar")

ordner = tmp / "pc"
(ordner / "llama" / "programm").mkdir(parents=True)
schlaf = "import time; time.sleep(120)"
if os.name != "nt":   # Ein fremdes und ein verwaistes „llama-server“: Eltern sind nicht mehr dieses Jarvis
    exe, fremd = ordner / "llama" / "programm" / "llama-server", tmp / "llama-server"
    # Kopie der bash, die selbst wartet. Nicht „sleep“: Bei neuem Ubuntu ist das ein Sammelprogramm, das unter fremdem Namen nicht läuft
    shutil.copy2(shutil.which("bash"), exe)
    shutil.copy2(shutil.which("bash"), fremd)
    os.mkfifo(tmp / "warten")
    warten = f"exec 3<>'{tmp / 'warten'}'; read -t 120 -u 3; :"
    ids = [int(x) for x in subprocess.run(["bash", "-c", '"$0" -c "$2" >/dev/null 2>&1 & echo $!; "$1" -c "$2" >/dev/null 2>&1 & echo $!', str(exe), str(fremd), warten],
                                          capture_output=True, text=True).stdout.split()]
    eigen = subprocess.Popen([str(exe), "-c", warten])
    time.sleep(0.5)
    check(jc.aufraeumen(psutil, ordner) == [], "gerade gestartete Prozesse bleiben")
    echt, jc.time = jc.time, type("Z", (), {"time": staticmethod(lambda: time.time() + 60), "sleep": time.sleep})
    weg = jc.aufraeumen(psutil, ordner)
    jc.time = echt
    time.sleep(0.5)
    lebt = lambda i: psutil.pid_exists(i) and psutil.Process(i).status() != "zombie"  # noqa: E731
    check(weg == ["llama-server"] and not lebt(ids[0]), f"übrig gebliebener KI-Prozess beendet: {weg}")
    check(lebt(ids[1]) and eigen.poll() is None, "fremde und eigene laufende Programme bleiben unberührt")
    os.kill(ids[1], 9)
    eigen.kill()
p1 = jc._start([sys.executable, "-I", os.path.abspath(jc.__file__), "--kind", sys.executable, "-c", schlaf], stdin=subprocess.PIPE)
for _ in range(100):
    kinder = psutil.Process(p1.pid).children(recursive=True)
    if kinder:
        break
    time.sleep(0.1)
jc._beenden(psutil, p1)
time.sleep(0.5)
check(kinder and p1.poll() is not None and not any(k.is_running() and k.status() != "zombie" for k in kinder), "Beenden nimmt alle Kind-Prozesse mit")
if os.name == "nt":
    x = jc._Pdh()
    x.lesen(set())
    check(x.cpu_grad() is None or 20 <= x.cpu_grad() < 130, f"Windows: Temperatur-Zähler {x.cpu_grad()}")
    check(jc.untaetig() is None or jc.untaetig() >= 0, "Windows: Zeit seit der letzten Eingabe")

# ---- Server ----
os.environ["OPENJARVIS_API_KEY"] = "test"
os.environ["JARVIS_HUD_PASSWORD"] = "test"
sys.path.insert(0, str(tmp))
os.chdir(tmp)
import hud_server as h  # noqa: E402

h._db_init()

h._schutz_messen()
check(h._schutz["s"] is not None and "schutz" in h.clu_uebersicht()["geraete"][0], "Server misst mit denselben Grenzen")
h._schutz["s"].ps = ps
ps.name, ps.kritisch, ps.grad = "coretemp", 100.0, 88.0
h._schutz_messen()
check(h._schutz["grund"] and not h._schutz["notfall"] and h.clu_uebersicht()["geraete"][0]["zustand"] == "platz", f"Server zu warm: {h._schutz['grund']}")


async def wartet(live, sek=1.2):
    try:
        await asyncio.wait_for(h._schutz_warten(live), sek)
        return False
    except asyncio.TimeoutError:
        return True


check(asyncio.run(wartet(False)) and not asyncio.run(wartet(True)), "Hintergrund wartet, deine Antwort läuft weiter")
ps.grad = 95.0
h._schutz_messen()
check(asyncio.run(wartet(True)), "im Notfall wartet auch deine Antwort")


class R:
    status_code = 200

    async def aiter_lines(self):
        for i in range(5):
            yield str(i)


async def strom(live):
    out = []
    try:
        async for z in h._SchutzStrom(R(), live).aiter_lines():
            out.append(z)
    except h.httpx.ReadTimeout:
        return len(out), "abgebrochen"
    return len(out), ""


check(asyncio.run(strom(True)) == (1, "abgebrochen"), "laufende Rechnung hört mitten im Text auf")
ps.grad = 60.0
h._schutz_messen()
check(not h._schutz["grund"] and asyncio.run(strom(False)) == (5, "") and not asyncio.run(wartet(False)), "abgekühlt: alles läuft wieder")
check("schutz(g)" in h._CLU_HTML and "SCHUTZ" in h._CLU_HTML, "Fenster Cluster zeigt Temperaturen und Grenzen")

print(f"\n{len(fehler)} Fehler" + (": " + "; ".join(fehler) if fehler else ""))
sys.stdout.flush()
os._exit(1 if fehler else 0)
