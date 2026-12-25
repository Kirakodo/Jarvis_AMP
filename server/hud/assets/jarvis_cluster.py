"""Jarvis-Cluster: der Rechenhelfer auf PC und Raspberry Pi (Knoten).

Läuft im HUD-Dienst des Geräts mit und holt sich Rechenaufträge vom Jarvis-Server ab (das Gerät ruft den Server an, nie umgekehrt).
Regel Nr. 1: Deine Programme gehen vor. Jarvis nimmt nur den Rest:
  * eigene Rechenarbeit läuft mit niedrigster Priorität und nur auf einem Teil der Kerne (Anteil, Standard 50 %, Pi 75 %)
  * brauchen andere Programme viel Leistung, läuft ein Spiel/Vollbild, ist der Akku dran, wird es zu heiß oder der Speicher knapp,
    hört Jarvis nach spätestens 3 Sekunden auf und gibt die Arbeit zurück (der Server macht sie dann selbst)
Feste Auftragsarten (nichts anderes wird ausgeführt): ki (eine Frage an das Sprach-/Bildmodell in Ollama auf diesem Gerät),
abschrift (Ton mit Whisper abschreiben), ocr (Text aus einem Bild mit tesseract).
Grafikkarte: Ollama nutzt NVIDIA (CUDA), AMD (ROCm oder Vulkan) und Intel (Vulkan) von selbst, ohne passende Karte rechnet die CPU.

Aufruf als eigener Prozess: --arbeiter <Modell-Ordner> <Threads> (Whisper, wird bei Bedarf hart beendet) | --ollama <Programm> (endet mit dem HUD).
"""
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

WIN = os.name == "nt"
OLLAMA_PORT = 11444
OLLAMA_RELEASE = "https://github.com/ollama/ollama/releases"
BUSY_AN, BUSY_AUS, BUSY_RUHE = 50.0, 30.0, 10.0   # fremde CPU-Last in %: ab hier Platz machen / wieder frei nach x Sekunden Ruhe
_NOWIN = 0x08000000 if WIN else 0


def _run(cmd: list, timeout: float = 8.0, **kw) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=_NOWIN, **kw).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def modell_name(n: str) -> str:
    n = str(n or "").strip()
    return n if not n or ":" in n.rsplit("/", 1)[-1] else n + ":latest"


# ---------------- Grafikkarte (alle Hersteller) ----------------
def _hersteller(name: str) -> str:
    n = name.lower()
    if "nvidia" in n or "geforce" in n or "quadro" in n or re.search(r"\b[rg]tx\b", n):
        return "NVIDIA"
    if "amd" in n or "radeon" in n:
        return "AMD"
    return "Intel" if "intel" in n else ""


def _gpus_windows() -> list:
    import winreg  # noqa: PLC0415
    out, basis = [], r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, basis) as k:
        for i in range(64):
            try:
                sub = winreg.EnumKey(k, i)
            except OSError:
                break
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(k, sub) as s:
                    name = str(winreg.QueryValueEx(s, "DriverDesc")[0])
                    vram = 0
                    for feld in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
                        try:
                            v = winreg.QueryValueEx(s, feld)[0]
                            vram = int.from_bytes(v, "little") if isinstance(v, bytes) else int(v)
                            break
                        except (OSError, ValueError):
                            continue
            except OSError:
                continue
            h = _hersteller(name)
            if h and not any(g["name"] == name for g in out):  # "Microsoft Basic Display", Fernsteuer-Treiber usw. fallen weg
                out.append({"name": name, "hersteller": h, "vram_gb": round(vram / 1024**3, 1)})
    return out


def _gpus_linux() -> list:
    out = []
    for d in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        if "-" in d.name:
            continue
        try:
            vid = (d / "device" / "vendor").read_text().strip()
        except OSError:
            continue
        h = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel"}.get(vid)
        if not h:
            continue
        try:
            vram = int((d / "device" / "mem_info_vram_total").read_text())
        except (OSError, ValueError):
            vram = 0
        out.append({"name": f"{h}-Grafik", "hersteller": h, "vram_gb": round(vram / 1024**3, 1)})
    return out


def grafikkarten() -> list:
    out = []
    smi = shutil.which("nvidia-smi")
    if smi:
        for z in _run([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]).splitlines():
            t = [x.strip() for x in z.split(",")]
            if len(t) == 2 and t[1].replace(".", "").isdigit():
                n = t[0] if "nvidia" in t[0].lower() else "NVIDIA " + t[0]
                out.append({"name": n, "hersteller": "NVIDIA", "vram_gb": round(float(t[1]) / 1024, 1)})
    try:
        rest = _gpus_windows() if WIN else _gpus_linux()
    except Exception:  # noqa: BLE001
        rest = []
    return out + [g for g in rest if not (out and g["hersteller"] == "NVIDIA")]


class _Pdh:
    """Windows-Leistungszähler: Auslastung der Grafikkarte je Prozess, für jeden Hersteller gleich (wie im Task-Manager)."""

    def __init__(self):
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes as w  # noqa: PLC0415
        self.c, self.dll = ctypes, ctypes.WinDLL("pdh")

        class Wert(ctypes.Structure):
            _fields_ = [("status", w.DWORD), ("wert", ctypes.c_double)]

        class Eintrag(ctypes.Structure):
            _fields_ = [("name", ctypes.c_wchar_p), ("w", Wert)]
        self.Eintrag = Eintrag
        self.q = ctypes.c_void_p()
        self.dll.PdhAddEnglishCounterW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_size_t, ctypes.c_void_p]
        self.dll.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
        self.dll.PdhGetFormattedCounterArrayW.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        if self.dll.PdhOpenQueryW(None, 0, ctypes.byref(self.q)):
            raise OSError("PDH")
        self.last = self._neu(r"\GPU Engine(*)\Utilization Percentage")
        self.vram = self._neu(r"\GPU Adapter Memory(*)\Dedicated Usage")
        self.dll.PdhCollectQueryData(self.q)

    def _neu(self, pfad):
        h = self.c.c_void_p()
        return h if self.dll.PdhAddEnglishCounterW(self.q, pfad, 0, self.c.byref(h)) == 0 else None

    def _werte(self, h) -> list:
        if not h:
            return []
        c, n, anz = self.c, self.c.c_ulong(0), self.c.c_ulong(0)
        self.dll.PdhGetFormattedCounterArrayW(h, 0x200 | 0x8000, c.byref(n), c.byref(anz), None)
        if not n.value:
            return []
        buf = c.create_string_buffer(n.value)
        if self.dll.PdhGetFormattedCounterArrayW(h, 0x200 | 0x8000, c.byref(n), c.byref(anz), buf):
            return []
        arr = c.cast(buf, c.POINTER(self.Eintrag))
        return [(arr[i].name or "", arr[i].w.wert) for i in range(anz.value) if arr[i].w.status in (0, 1)]

    def lesen(self, eigene: set) -> tuple:
        """(gesamt %, davon Jarvis %, belegter Grafikspeicher in GB)"""
        if self.dll.PdhCollectQueryData(self.q):
            return 0.0, 0.0, 0.0
        alle, ich = {}, {}
        for name, v in self._werte(self.last):
            m = re.match(r"pid_(\d+)_(luid_\w+?_eng_\d+)", name)
            if m:
                alle[m[2]] = alle.get(m[2], 0.0) + v
                if int(m[1]) in eigene:
                    ich[m[2]] = ich.get(m[2], 0.0) + v
        return (min(100.0, max(alle.values(), default=0.0)), min(100.0, max(ich.values(), default=0.0)),
                max((v for _n, v in self._werte(self.vram)), default=0.0) / 1024**3)


# ---------------- Windows: Spiel oder Vollbild? ----------------
def vollbild() -> bool:
    if not WIN:
        return False
    try:
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes as w  # noqa: PLC0415
        u = ctypes.windll.user32
        u.GetForegroundWindow.restype = w.HWND
        u.MonitorFromWindow.restype = ctypes.c_void_p
        h = u.GetForegroundWindow()
        if not h:
            return False
        h = w.HWND(h)
        titel, klasse = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(100)
        u.GetWindowTextW(h, titel, 200)
        u.GetClassNameW(h, klasse, 100)
        if klasse.value in ("Progman", "WorkerW", "Shell_TrayWnd") or re.search(r"j\.?a\.?r\.?v\.?i\.?s", titel.value, re.I):
            return False  # Desktop oder Jarvis selbst
        zustand = ctypes.c_int(0)
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(zustand)) == 0 and zustand.value in (3, 4):
            return True  # Spiel im exklusiven Vollbild oder Präsentation

        class Info(ctypes.Structure):
            _fields_ = [("groesse", w.DWORD), ("mon", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
        r, mi = w.RECT(), Info()
        mi.groesse = ctypes.sizeof(Info)
        if not u.GetWindowRect(h, ctypes.byref(r)) or not u.GetMonitorInfoW(ctypes.c_void_p(u.MonitorFromWindow(h, 2)), ctypes.byref(mi)):
            return False
        m = mi.mon
        # Ein maximiertes Fenster ragt ein paar Pixel über den Rand, hat aber eine Titelleiste (WS_CAPTION): kein Vollbild
        titelleiste = (u.GetWindowLongW(h, -16) & 0x00C00000) == 0x00C00000
        return not titelleiste and r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    except Exception:  # noqa: BLE001
        return False


_win_job = None


def _start(cmd: list, sanft: bool = False, **kw) -> subprocess.Popen:
    """Prozess mit niedriger Priorität starten. Unter Windows hängt er am HUD: endet das HUD, endet er mit."""
    global _win_job
    if WIN:
        kw["creationflags"] = _NOWIN | (0x4000 if sanft else 0x40)   # BELOW_NORMAL | IDLE
    p = subprocess.Popen(cmd, **kw)
    if WIN:
        try:
            import ctypes  # noqa: PLC0415
            k = ctypes.WinDLL("kernel32")
            k.CreateJobObjectW.restype = ctypes.c_void_p
            k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
            k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            if _win_job is None:
                _win_job = k.CreateJobObjectW(None, None)
                info = (ctypes.c_byte * (144 if sys.maxsize > 2**32 else 112))()   # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
                ctypes.memmove(ctypes.byref(info, 16), (0x2000).to_bytes(4, "little"), 4)   # KILL_ON_JOB_CLOSE
                k.SetInformationJobObject(_win_job, 9, info, len(info))
            k.AssignProcessToJobObject(_win_job, int(p._handle))
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            os.setpriority(os.PRIO_PROCESS, p.pid, 10 if sanft else 19)
        except OSError:
            pass
    return p


class Abbruch(Exception):
    """Auftrag geht an den Server zurück (deine Programme gehen vor, ausgeschaltet …)."""


class Arbeiter:
    """Whisper in einem eigenen Prozess: lässt sich jederzeit hart beenden, dann ist die CPU sofort wieder frei."""

    def __init__(self, ordner: Path, threads: int):
        self.threads, self.lock = threads, threading.Lock()
        self.p = _start([sys.executable, "-I", os.path.abspath(__file__), "--arbeiter", str(ordner), str(threads)],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def auftrag(self, kopf: dict, daten: bytes = b"") -> dict:
        with self.lock:
            try:
                self.p.stdin.write(json.dumps({**kopf, "n": len(daten)}).encode() + b"\n" + daten)
                self.p.stdin.flush()
                z = self.p.stdout.readline()
            except (OSError, ValueError):
                z = b""
        if not z:
            raise Abbruch("Arbeiter beendet")
        return json.loads(z)

    def lebt(self) -> bool:
        return self.p.poll() is None

    def ende(self) -> None:
        try:
            self.p.kill()
            self.p.wait(5)
        except (OSError, subprocess.SubprocessError):
            pass


def _arbeiter_main(ordner: str, threads: int) -> None:
    import numpy as np  # noqa: PLC0415
    rein, raus = sys.stdin.buffer, os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)   # Ausgaben von Bibliotheken nicht zwischen die Antworten
    modelle: dict = {}
    while True:
        z = rein.readline()
        if not z:
            return
        k = json.loads(z)
        daten = rein.read(k.get("n") or 0)
        try:
            name = k["modell"]
            if name not in modelle:
                from faster_whisper import WhisperModel  # noqa: PLC0415
                modelle.clear()
                modelle[name] = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=threads, download_root=ordner,
                                             local_files_only=not k.get("laden"))
            if k["art"] == "laden":
                r = {"ok": True}
            else:
                x = np.frombuffer(daten, dtype="<i2").astype(np.float32) / 32768.0
                segs, _ = modelle[name].transcribe(x, beam_size=1, vad_filter=True, condition_on_previous_text=False,
                                                   language=k.get("sprache") or None)
                r = {"ok": True, "text": " ".join(s.text.strip() for s in segs).strip()}
        except Exception as exc:  # noqa: BLE001
            r = {"ok": False, "fehler": f"{type(exc).__name__}: {str(exc)[:200]}"}
        raus.write(json.dumps(r).encode() + b"\n")
        raus.flush()


def _ollama_main(exe: str) -> None:
    """Ollama als Kind dieses Prozesses: Schließt das HUD die Leitung (auch bei Absturz), endet Ollama."""
    p = subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NOWIN)
    try:
        while sys.stdin.buffer.read(1):
            pass
    finally:
        try:
            import psutil  # noqa: PLC0415
            for c in psutil.Process(p.pid).children(recursive=True):
                c.kill()
        except Exception:  # noqa: BLE001
            pass
        p.kill()


# ---------------- Der Helfer ----------------
class Helfer:
    def __init__(self, server: str, kopf, pruefung, daten: Path, log=print, art: str = "", start_warten: float = 20.0):
        import psutil  # noqa: PLC0415
        self.ps = psutil
        self.server, self.kopf, self.pruefung, self.log = server.rstrip("/"), kopf, pruefung, log
        self.daten = Path(daten)
        self.datei, self.ordner = self.daten / "cluster.json", self.daten / "cluster"
        self.art = art or ("pi" if self._ist_pi() else "pc")
        self.host = platform.node() or "PC"
        self.id = self.art + "-" + hashlib.sha1(f"{self.host}|{self._maschine()}".encode()).hexdigest()[:10]
        self.kerne = psutil.cpu_count() or 1
        self.einst = {"an": True, "anteil": 75 if self.art == "pi" else 50, "ts": 0}
        try:
            e = json.loads(self.datei.read_text(encoding="utf-8"))
            self.einst.update({k: e[k] for k in self.einst if k in e})
        except (OSError, ValueError, TypeError):
            pass
        self.start_warten = start_warten
        self.wunsch: dict = {}
        self.jobs: dict = {}
        self.jl = threading.RLock()
        self.arbeiter: Arbeiter | None = None
        self.ocr_p: set = set()
        self.ollama_p = None
        self.ollama_pids: set = set()
        self.ollama_t = 0.0
        self.modelle: dict = {}
        self.ki_url = ""
        self.ki_gpu = 0.0          # Anteil des Modells, der auf der Grafikkarte liegt (0 bis 1, von Ollama gemessen)
        self.whisper: list = []
        self.setup = {"laeuft": False, "schritt": "", "p": 0, "fehler": "", "fertig": False}
        self.gpus: list = []
        self.mess = {"cpu": 0.0, "ich": 0.0, "gpu": None, "gpu_ich": 0.0, "vram": 0.0}
        self.grund, self.gpu_grund = "Startet gerade", ""
        self.frei_seit = 0.0
        self.verbunden = 0.0
        self.fehler = ""
        self.erledigt = 0
        self.halt = threading.Event()
        self.weck = threading.Event()
        self._cpu_alt = None
        self._cpu_kinder: dict = {}
        self._pdh = None

    @staticmethod
    def _ist_pi() -> bool:
        try:
            return "raspberry" in Path("/proc/device-tree/model").read_text(errors="replace").lower()
        except OSError:
            return os.environ.get("JARVIS_HEADLESS") == "1"

    @staticmethod
    def _maschine() -> str:
        try:
            if WIN:
                import winreg  # noqa: PLC0415
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | 0x0100) as k:
                    return str(winreg.QueryValueEx(k, "MachineGuid")[0])
            return Path("/etc/machine-id").read_text().strip()
        except OSError:
            return ""

    # ---- Einstellungen ----
    def setzen(self, an=None, anteil=None, ts: int = 0) -> None:
        if an is not None:
            self.einst["an"] = bool(an)
        if anteil is not None:
            self.einst["anteil"] = max(10, min(100, int(anteil)))
        self.einst["ts"] = int(ts or max(time.time(), self.einst["ts"] + 1))
        try:
            self.daten.mkdir(parents=True, exist_ok=True)
            tmp = self.datei.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.einst), encoding="utf-8")
            os.replace(tmp, self.datei)
        except OSError as exc:
            self.log(f"Cluster-Einstellung nicht gespeichert: {exc}")
        if not self.einst["an"]:
            self.grund = "Ausgeschaltet"
            self._abbrechen("ausgeschaltet", alle=True)
        elif self.grund == "Ausgeschaltet":
            self.grund = ""
        self.weck.set()

    @property
    def threads(self) -> int:
        return max(1, int(self.kerne * self.einst["anteil"] / 100))

    # ---- Messen und Platz machen ----
    def _eigene_pids(self) -> set:
        p = set()
        if self.arbeiter and self.arbeiter.lebt():
            p.add(self.arbeiter.p.pid)
        p |= {x.pid for x in list(self.ocr_p)}
        if self.ki_url and time.time() - self.ollama_t > 10:
            self.ollama_t = time.time()
            try:
                if self.ollama_p and self.ollama_p.poll() is None:
                    self.ollama_pids = {c.pid for c in self.ps.Process(self.ollama_p.pid).children(recursive=True)}
                else:  # Ollama, das schon auf dem Gerät war
                    self.ollama_pids = {q.pid for q in self.ps.process_iter(["name"])
                                        if (q.info["name"] or "").lower().startswith(("ollama", "llama-server"))}
            except self.ps.Error:
                pass
        if self.ollama_p or any(j["art"] == "ki" for j in list(self.jobs.values())):
            p |= self.ollama_pids
        return p

    def messen(self) -> None:
        jetzt, t = time.time(), self.ps.cpu_times()
        gesamt = sum(t[:8]) if len(t) >= 8 else sum(t)
        ruhe = t.idle + getattr(t, "iowait", 0.0)
        ich_s, neu = 0.0, {}
        pids = self._eigene_pids()
        for pid in pids:
            try:
                c = self.ps.Process(pid).cpu_times()
                neu[pid] = c.user + c.system
                ich_s += max(0.0, neu[pid] - self._cpu_kinder.get(pid, neu[pid]))
            except self.ps.Error:
                continue
        alt, self._cpu_alt, self._cpu_kinder = self._cpu_alt, (jetzt, gesamt, ruhe), neu
        if alt and gesamt - alt[1] > 0:
            cpu = 100.0 * (1 - (ruhe - alt[2]) / (gesamt - alt[1]))
            ich = 100.0 * ich_s / max(0.2, (jetzt - alt[0]) * self.kerne)
            m = self.mess
            m["cpu"] = max(0.0, min(100.0, m["cpu"] * 0.5 + cpu * 0.5))
            m["ich"] = max(0.0, min(m["cpu"], m["ich"] * 0.5 + ich * 0.5))
        if self.gpus and int(jetzt) % 3 == 0:
            self._gpu_messen(pids)

    def _gpu_messen(self, pids: set) -> None:
        m = self.mess
        try:
            if WIN:
                if self._pdh is None:
                    self._pdh = _Pdh()
                m["gpu"], m["gpu_ich"], m["vram"] = self._pdh.lesen(pids)
                return
        except Exception as exc:  # noqa: BLE001
            self._pdh = False
            if not getattr(self, "_pdh_gemeldet", False):
                self._pdh_gemeldet = True
                self.log(f"Cluster: Auslastung der Grafikkarte nicht lesbar ({type(exc).__name__})")
        g = v = None
        if self.gpus[0]["hersteller"] == "NVIDIA" and shutil.which("nvidia-smi"):
            z = _run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"], 4).split("\n")[0].split(",")
            if len(z) == 2 and z[0].strip().isdigit():
                g, v = float(z[0]), float(z[1]) / 1024
        elif not WIN:
            for d in Path("/sys/class/drm").glob("card[0-9]*/device/gpu_busy_percent"):
                try:
                    g = max(g or 0.0, float(d.read_text()))
                    v = int((d.parent / "mem_info_vram_used").read_text()) / 1024**3
                except (OSError, ValueError):
                    continue
        if g is not None:   # ohne Zähler je Prozess: solange Jarvis eine KI-Aufgabe rechnet, zählt die Last als seine
            m["gpu"], m["vram"] = g, v or 0.0
            m["gpu_ich"] = g if any(j["art"] == "ki" for j in list(self.jobs.values())) else 0.0

    def _sperre(self) -> tuple:
        """(Grund oder "", sofort aufhören?)"""
        if not self.einst["an"]:
            return "Ausgeschaltet", True
        try:
            b = self.ps.sensors_battery()
            if b is not None and not b.power_plugged:
                return "Läuft auf Akku", True
        except Exception:  # noqa: BLE001
            pass
        if vollbild():
            return "Spiel oder Vollbild läuft", True
        if not WIN:
            try:
                if int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) > 80000 and self.art == "pi":
                    return "Zu warm (über 80 °C)", True
            except (OSError, ValueError):
                pass
        frei = self.ps.virtual_memory().available / 1024**3
        if frei < (0.4 if self.art == "pi" else 1.5):
            return "Arbeitsspeicher ist knapp", True
        fremd = self.mess["cpu"] - self.mess["ich"]
        if fremd > (BUSY_AUS if self.grund.startswith("Deine Programme") else BUSY_AN):
            return "Deine Programme brauchen den Rechner", False
        return "", False

    def _wache(self) -> None:
        belegt = gpu_belegt = 0
        while not self.halt.is_set():
            try:
                self.messen()
                g, sofort = self._sperre()
                if g:
                    belegt += 1
                    self.frei_seit = 0.0
                    if sofort or belegt >= 2:
                        if not self.grund:
                            self.weck.set()
                        self.grund = g
                    if sofort or belegt >= 3:
                        self._abbrechen(g, alle=sofort)
                        self._modell_raus()
                elif self.grund:
                    self.frei_seit = self.frei_seit or time.time()
                    if time.time() - self.frei_seit >= (BUSY_RUHE if belegt else 1.0):
                        self.grund, belegt = "", 0
                        self.weck.set()
                else:
                    belegt = 0
                m = self.mess
                gpu_belegt = gpu_belegt + 1 if m["gpu"] is not None and m["gpu"] - m["gpu_ich"] > 50 else 0
                self.gpu_grund = "Grafikkarte wird gerade gebraucht" if gpu_belegt >= 3 else ""
                if gpu_belegt == 3:
                    self._abbrechen(self.gpu_grund, nur="ki")
                    self._modell_raus()
            except Exception as exc:  # noqa: BLE001
                self.log(f"Cluster-Wache: {type(exc).__name__}: {exc}")
            self.halt.wait(1.0)

    def _abbrechen(self, grund: str, alle: bool = False, nur: str = "") -> None:
        """Laufendes zurückgeben. Eine Antwort, auf die du gerade wartest, darf fertig werden (außer bei „sofort“)."""
        with self.jl:
            for j in self.jobs.values():
                if (not nur or j["art"] == nur) and (alle or not j.get("live")):
                    j["abbruch"] = grund
            if nur != "ki" and self.arbeiter and any(j["art"] == "abschrift" and j.get("abbruch") for j in self.jobs.values()):
                self.arbeiter.ende()
                self.arbeiter = None
            if nur != "ki":
                for p in list(self.ocr_p):
                    try:
                        p.kill()
                    except OSError:
                        pass

    _raus_t = 0.0

    def _modell_raus(self) -> None:
        """Speicher freigeben, solange deine Programme arbeiten."""
        if not self.ki_url or time.time() - self._raus_t < 60 or any(j["art"] == "ki" for j in self.jobs.values()):
            return
        self._raus_t = time.time()

        def tun():
            try:
                import httpx  # noqa: PLC0415
                with httpx.Client(timeout=5, trust_env=False) as c:
                    for m in c.get(self.ki_url + "/api/ps").json().get("models") or []:
                        if modell_name(m.get("name")) in self.modelle:
                            c.post(self.ki_url + "/api/generate", json={"model": m["name"], "keep_alive": 0})
            except Exception:  # noqa: BLE001
                pass
        if self.ollama_p:   # nur das eigene Ollama anfassen, nicht das, was du selbst benutzt
            threading.Thread(target=tun, daemon=True).start()

    # ---- Ollama auf diesem Gerät ----
    @property
    def ollama_exe(self) -> Path:
        return self.daten / "ollama" / ("ollama.exe" if WIN else "bin/ollama")

    def _ollama_da(self, url: str) -> bool:
        import httpx  # noqa: PLC0415
        try:
            with httpx.Client(timeout=2, trust_env=False) as c:
                r = c.get(url + "/api/tags")
            self.modelle = {modell_name(m["name"]): str(m.get("digest") or "")[:12] for m in r.json().get("models") or [] if m.get("name")}
            return r.status_code == 200
        except Exception:  # noqa: BLE001
            return False

    def ollama_suchen(self) -> None:
        """Eigenes Ollama (von Jarvis eingerichtet) starten, sonst das nehmen, das schon auf dem Gerät läuft."""
        eigen, fremd = f"http://127.0.0.1:{OLLAMA_PORT}", os.environ.get("JARVIS_CLUSTER_OLLAMA", "http://127.0.0.1:11434")
        if self.ollama_exe.exists():
            if not self.einst["an"]:
                self._ollama_stopp()
                self.ki_url, self.modelle = "", {}
                return
            if self._ollama_da(eigen):
                self.ki_url = eigen
                return
            if not (self.ollama_p and self.ollama_p.poll() is None):
                env = {**os.environ, "OLLAMA_HOST": f"127.0.0.1:{OLLAMA_PORT}", "OLLAMA_MODELS": str(self.daten / "ollama" / "modelle"),
                       "OLLAMA_KEEP_ALIVE": "5m", "OLLAMA_NUM_PARALLEL": "2", "OLLAMA_MAX_LOADED_MODELS": "2"}
                if not any(g["hersteller"] == "NVIDIA" for g in self.gpus):   # AMD und Intel rechnen über Vulkan (AMD auch ROCm)
                    env["OLLAMA_VULKAN"] = "1" if self.gpus else "0"
                self.ollama_p = _start([sys.executable, "-I", os.path.abspath(__file__), "--ollama", str(self.ollama_exe)], sanft=True,
                                       stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
            for _ in range(40):
                if self._ollama_da(eigen):
                    self.ki_url, self.ollama_t = eigen, 0.0
                    return
                if self.halt.wait(0.5):
                    return
        self.ki_url = fremd if self._ollama_da(fremd) else ""
        if not self.ki_url:
            self.modelle = {}

    def _ollama_stopp(self) -> None:
        p, self.ollama_p = self.ollama_p, None
        if p:
            try:
                p.stdin.close()
                p.wait(5)
            except (OSError, subprocess.SubprocessError):
                p.kill()

    # ---- Einrichten (nur auf Knopfdruck oder per Sprache) ----
    def einrichten(self) -> str:
        if self.setup["laeuft"]:
            return "Die Einrichtung läuft schon."
        self.setup = {"laeuft": True, "schritt": "Wird vorbereitet", "p": 0, "fehler": "", "fertig": False}
        threading.Thread(target=self._einrichten, daemon=True).start()
        return "Die Einrichtung läuft im Hintergrund."

    def _schritt(self, text: str, p: float = 0) -> None:
        self.setup.update(schritt=text, p=round(p))
        self.weck.set()

    def _einrichten(self) -> None:
        try:
            if self.art == "pi" or platform.machine().lower() in ("aarch64", "arm64", "armv7l"):
                self._schritt("Texterkennung (tesseract) wird installiert")
                if not shutil.which("tesseract"):
                    _run(["sudo", "-n", "apt-get", "install", "-y", "tesseract-ocr", "tesseract-ocr-deu"], 900)
                if not shutil.which("tesseract"):
                    raise RuntimeError("Texterkennung ließ sich nicht installieren (sudo apt install tesseract-ocr tesseract-ocr-deu)")
            else:
                self._einrichten_ki()
            self.setup.update(laeuft=False, fertig=True, schritt="Fertig eingerichtet", p=100)
        except Exception as exc:  # noqa: BLE001
            self.setup.update(laeuft=False, fehler=str(exc)[:300] or type(exc).__name__, schritt="Einrichtung nicht fertig")
            self.log(f"Cluster-Einrichtung: {exc}")
        self.weck.set()

    def _einrichten_ki(self) -> None:
        import httpx  # noqa: PLC0415
        self.ollama_suchen()
        frei = self.ps.disk_usage(str(self.daten)).free / 1e9
        ram = self.ps.virtual_memory().total / 1024**3 + max([g["vram_gb"] for g in self.gpus if g["hersteller"] != "Intel"] or [0])
        plan, passt_nicht = [], []
        for m in self.wunsch.get("modelle") or []:
            gb = float(m.get("gb") or 0)
            if modell_name(m["name"]) in self.modelle:
                continue
            (plan if gb * 1.3 < ram * 0.7 else passt_nicht).append(m)
        if not self.wunsch.get("modelle"):
            raise RuntimeError("Der Jarvis-Server ist gerade nicht erreichbar.")
        brauch = sum(float(m.get("gb") or 3) for m in plan) + (0 if self.ki_url else 6) + 5
        if frei < brauch:
            raise RuntimeError(f"Zu wenig Platz auf der Festplatte: {brauch:.0f} GB nötig, {frei:.0f} GB frei.")
        if not self.ki_url:
            self._ollama_laden(httpx)
            self._schritt("KI-Programm startet", 0)
            self.ollama_suchen()
            if not self.ki_url:
                raise RuntimeError("Das KI-Programm (Ollama) startet auf diesem Gerät nicht.")
        for i, m in enumerate(plan, 1):
            t = 0.0
            with httpx.Client(timeout=httpx.Timeout(30, read=600), trust_env=False) as c, \
                    c.stream("POST", self.ki_url + "/api/pull", json={"name": m["name"]}) as r:
                for z in r.iter_lines():
                    d = json.loads(z) if z.strip() else {}
                    if d.get("error"):
                        raise RuntimeError(f"Modell {m['name']}: {d['error']}")
                    if time.time() - t > 1 and d.get("total"):
                        t = time.time()
                        self._schritt(f"Modell {i} von {len(plan)}: {m['name']}", 100 * (d.get("completed") or 0) / d["total"])
        self.ollama_suchen()
        if passt_nicht and not any(modell_name(m["name"]) in self.modelle for m in self.wunsch["modelle"]):
            raise RuntimeError("Die Modelle des Servers sind für dieses Gerät zu groß.")

    @staticmethod
    def _ollama_tag(c) -> str:
        return str(c.head(OLLAMA_RELEASE + "/latest").url).rstrip("/").rsplit("/", 1)[-1]

    def _ollama_laden(self, httpx) -> None:
        ziel, nv = self.daten / "ollama", any(g["hersteller"] == "NVIDIA" for g in self.gpus)
        ziel.mkdir(parents=True, exist_ok=True)
        if WIN:
            namen = ["ollama-windows-amd64.zip"] + (["ollama-windows-amd64-rocm.zip"] if any(g["hersteller"] == "AMD" for g in self.gpus) else [])
        else:
            namen = ["ollama-linux-amd64.tar.zst"]
            if not shutil.which("zstd"):
                raise RuntimeError("Es fehlt das Programm zstd (sudo apt install zstd), danach nochmal einrichten.")
        with httpx.Client(timeout=httpx.Timeout(30, read=120), follow_redirects=True) as c:
            tag = self._ollama_tag(c)
            if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
                raise RuntimeError("Ollama-Version nicht gefunden (GitHub nicht erreichbar?)")
            basis = f"{OLLAMA_RELEASE}/download/{tag}/"
            r = c.get(basis + "sha256sum.txt")
            r.raise_for_status()
            summen = {z.split()[1].lstrip("*").removeprefix("./"): z.split()[0].lower() for z in r.text.splitlines() if len(z.split()) == 2}
            for n in namen:
                if n not in summen:
                    raise RuntimeError(f"Keine Prüfsumme für {n}")
                teil = ziel / f"{tag}-{n}.teil"
                for versuch in range(5):  # bricht die Leitung ab, geht es an der gleichen Stelle weiter
                    da = teil.stat().st_size if teil.exists() else 0
                    try:
                        with c.stream("GET", basis + n, headers={"Range": f"bytes={da}-"} if da else {}) as r:
                            if r.status_code == 416:
                                break
                            r.raise_for_status()
                            if r.status_code != 206:
                                da = 0
                            alles = da + int(r.headers.get("content-length") or 0)
                            t = 0.0
                            with open(teil, "ab" if da else "wb") as f:
                                for b in r.iter_bytes(1 << 20):
                                    f.write(b)
                                    da += len(b)
                                    if time.time() - t > 1:
                                        t = time.time()
                                        self._schritt(f"KI-Programm wird geladen ({da / 1e9:.1f} von {alles / 1e9:.1f} GB)", 100 * da / max(1, alles))
                        break
                    except httpx.TransportError:
                        if versuch == 4:
                            raise RuntimeError("Download abgebrochen. Nochmal einrichten, dann geht es dort weiter.") from None
                        time.sleep(3)
                self._schritt("KI-Programm wird geprüft und entpackt", 100)
                h = hashlib.sha256()
                with open(teil, "rb") as f:
                    while b := f.read(1 << 20):
                        h.update(b)
                if h.hexdigest() != summen[n]:
                    teil.unlink(missing_ok=True)
                    raise RuntimeError("Der Download war beschädigt (Prüfsumme falsch). Bitte nochmal einrichten.")
                if n.endswith(".zip"):
                    import zipfile  # noqa: PLC0415
                    with zipfile.ZipFile(teil) as zf:
                        zf.extractall(ziel, [x for x in zf.namelist() if nv or "/cuda_" not in x])  # NVIDIA-Teile (2 GB) nur bei NVIDIA
                else:
                    subprocess.run(["tar", "--zstd", "-xf", str(teil), "-C", str(ziel)] + ([] if nv else ["--exclude=*cuda_*"]), check=True, timeout=900)
                teil.unlink(missing_ok=True)

    def entfernen(self) -> str:
        """Alles, was die Einrichtung geladen hat, wieder löschen (KI-Programm, Modelle, Whisper)."""
        if self.setup["laeuft"]:
            return "Die Einrichtung läuft noch."
        self._abbrechen("entfernt", alle=True)
        self._ollama_stopp()
        if self.arbeiter:
            self.arbeiter.ende()
            self.arbeiter = None
        for o in (self.daten / "ollama", self.ordner):
            shutil.rmtree(o, ignore_errors=True)
        self.whisper, self.setup["fertig"] = [], False
        self.ollama_suchen()
        return "Die KI ist von diesem Gerät entfernt."

    # ---- Aufträge ----
    def annehmen(self) -> dict:
        if self.grund or not self.einst["an"]:
            return {"ki": 0, "cpu": 0}
        with self.jl:
            ki = sum(j["art"] == "ki" for j in self.jobs.values())
            cpu = sum(j["art"] != "ki" for j in self.jobs.values())
        gpu = bool(self.gpus) and (self.ki_gpu > 0.5 or self.gpus[0]["hersteller"] != "Intel")
        return {"ki": max(0, (3 if gpu else 1) - ki) if self.ki_url and not self.gpu_grund else 0, "cpu": max(0, max(1, self.threads // 2) - cpu)}

    def status(self) -> dict:
        m, vm = self.mess, self.ps.virtual_memory()
        try:
            du = self.ps.disk_usage(os.environ.get("SystemDrive", "C:") + "\\" if WIN else "/")
        except OSError:
            du = None
        zustand = "aus" if not self.einst["an"] else "platz" if self.grund else "rechnet" if self.jobs else "bereit"
        return {"id": self.id, "name": self.host, "art": self.art, "os": f"{platform.system()} {platform.release()}", "zustand": zustand,
                "grund": self.grund or (self.gpu_grund if self.ki_url else ""), "an": self.einst["an"], "anteil": self.einst["anteil"], "ts": self.einst["ts"],
                "cpu": round(m["cpu"], 1), "cpu_jarvis": round(m["ich"], 1), "kerne": self.kerne, "threads": self.threads,
                "ram_gb": round(vm.total / 1024**3, 1), "ram_belegt_gb": round((vm.total - vm.available) / 1024**3, 1),
                "disk_gb": round(du.total / 1024**3) if du else 0, "disk_belegt_gb": round(du.used / 1024**3) if du else 0,
                "gpus": self.gpus, "gpu": None if m["gpu"] is None else round(m["gpu"], 1), "gpu_jarvis": round(m["gpu_ich"], 1),
                "vram_gb": round(sum(g["vram_gb"] for g in self.gpus), 1), "vram_belegt_gb": round(m["vram"], 1),
                "ki": bool(self.ki_url), "ki_eigen": self.ollama_exe.exists(), "ki_gpu": round(self.ki_gpu, 2), "modelle": self.modelle,
                "ocr": bool(shutil.which("tesseract")), "whisper": self.whisper, "setup": self.setup,
                "jobs": [j["art"] for j in list(self.jobs.values())], "erledigt": self.erledigt}

    def _client(self):
        import httpx  # noqa: PLC0415
        return httpx.Client(base_url=self.server, headers={**self.kopf(), "User-Agent": "Jarvis-Cluster"}, verify=self.pruefung(),
                            timeout=httpx.Timeout(20, read=60))

    def _holen(self) -> None:
        """Hauptschleife: Zustand melden, Auftrag abholen (die Anfrage wartet am Server, bis es etwas gibt)."""
        if self.halt.wait(self.start_warten):
            return
        self.gpus = grafikkarten()
        self.grund = "Startet gerade"
        threading.Thread(target=self._wache, daemon=True, name="cluster-wache").start()
        c, geprueft, pause = None, 0.0, 5.0
        while not self.halt.is_set():
            try:
                if time.time() - geprueft > 60 and not self.setup["laeuft"]:
                    geprueft = time.time()
                    self.ollama_suchen()
                    self._whisper_pruefen()
                c = c or self._client()
                self.weck.clear()
                an = self.annehmen()
                r = c.post("/j/cluster/holen", json={"status": self.status(), "annehmen": an, "warten": 8 if any(an.values()) else 4})
                if r.status_code in (401, 403, 404):   # Server ohne Cluster-Funktion oder Passwort falsch: nicht nerven (sonst Sperre)
                    self.verbunden, self.fehler = 0.0, "Der Server kennt die Cluster-Funktion noch nicht" if r.status_code == 404 else "Am Server nicht angemeldet"
                    c.close()
                    c = None
                    self.halt.wait(300)
                    continue
                r.raise_for_status()
                d = r.json()
                self.verbunden, self.fehler, pause = time.time(), "", 5.0
                self.wunsch = d.get("wunsch") or {}
                e = d.get("einst") or {}
                if int(e.get("ts") or 0) > self.einst["ts"]:
                    self.setzen(e.get("an"), e.get("anteil"), int(e["ts"]))
                if d.get("befehl") == "einrichten":
                    self.einrichten()
                elif d.get("befehl") == "entfernen":
                    threading.Thread(target=self.entfernen, daemon=True).start()
                for j in d.get("jobs") or []:
                    self._starten(j)
                if not any(an.values()) and not d.get("jobs"):
                    self.weck.wait(1.0)
            except Exception as exc:  # noqa: BLE001
                self.fehler = f"Server nicht erreichbar ({type(exc).__name__})"
                if c:
                    c.close()
                    c = None
                self.halt.wait(pause)
                pause = min(60.0, pause * 1.7)

    def _whisper_pruefen(self) -> None:
        def ganz(n):
            return any(self.ordner.glob(f"models--*whisper-{n}/snapshots/*/model.bin"))
        self.whisper = [n for n in ("base", "small", "medium", "large-v3-turbo") if ganz(n)]
        w = self.wunsch.get("whisper")   # der Server hat gerade lange Aufnahmen: Modell einmal holen
        if w and w not in self.whisper and self.einst["an"] and not self.grund and self.ps.disk_usage(str(self.daten)).free > 6e9 \
                and not getattr(self, "_wl", None):
            def laden():
                try:
                    a = Arbeiter(self.ordner, 1)
                    r = a.auftrag({"art": "laden", "modell": w, "laden": True})
                    a.ende()
                    if r.get("ok") and ganz(w):
                        self.whisper.append(w)
                    else:
                        self.log(f"Cluster: Whisper {w} nicht geladen: {r.get('fehler', '')}")
                except Exception as exc:  # noqa: BLE001
                    self.log(f"Cluster: Whisper {w} nicht geladen: {exc}")
                self._wl_t = time.time()
            if time.time() - getattr(self, "_wl_t", 0) > 1800:
                self.ordner.mkdir(parents=True, exist_ok=True)
                self._wl = threading.Thread(target=laden, daemon=True)
                self._wl.start()
        elif getattr(self, "_wl", None) and not self._wl.is_alive():
            self._wl = None

    def _starten(self, j: dict) -> None:
        if j.get("art") not in ("ki", "abschrift", "ocr") or not re.fullmatch(r"[0-9a-f]{8,32}", str(j.get("id") or "")):
            return
        with self.jl:
            self.jobs[j["id"]] = j
        threading.Thread(target=self._job, args=(j,), daemon=True).start()

    def _job(self, j: dict) -> None:
        t0, c = time.time(), None
        try:
            c = self._client()

            def melden(**kw) -> None:
                r = c.post("/j/cluster/ergebnis", json={"job": j["id"], "helfer": self.id, **kw})
                r.raise_for_status()
                if r.json().get("stop") and not j.get("abbruch"):
                    j["abbruch"] = "nicht mehr gebraucht"
            if self.grund and not j.get("live"):
                raise Abbruch(self.grund)
            erg = {"ki": self._ki, "abschrift": self._abschrift, "ocr": self._ocr}[j["art"]](j, c, melden)
            melden(fertig=True, sek=round(time.time() - t0, 2), **erg)
            self.erledigt += 1
        except Abbruch as exc:
            try:
                melden(zurueck=str(exc) or "abgebrochen")
            except Exception:  # noqa: BLE001
                pass
        except Exception as exc:  # noqa: BLE001
            grund = j.get("abbruch")
            try:
                c.post("/j/cluster/ergebnis", json={"job": j["id"], "helfer": self.id, **({"zurueck": grund} if grund else {"fehler": f"{type(exc).__name__}: {str(exc)[:200]}"})})
            except Exception:  # noqa: BLE001
                pass
        finally:
            with self.jl:
                self.jobs.pop(j["id"], None)
            self.weck.set()
            if c:
                c.close()

    def _nebenher(self, j: dict, melden, tun) -> dict:
        """Arbeit im Hintergrund, dabei alle 2 s Lebenszeichen an den Server (der sagt auch Bescheid, wenn es niemand mehr braucht)."""
        erg: dict = {}

        def lauf():
            try:
                erg["r"] = tun()
            except Exception as exc:  # noqa: BLE001
                erg["f"] = exc
        t = threading.Thread(target=lauf, daemon=True)
        t.start()
        while t.is_alive():
            t.join(0.3 if time.time() - j["t0"] < 3 else 1.0)
            if t.is_alive() and time.time() - j.get("puls", 0) > 2:
                j["puls"] = time.time()
                melden()
            if j.get("abbruch"):
                self._abbrechen_job(j)
                raise Abbruch(j["abbruch"])
        if "f" in erg:
            raise erg["f"]
        return erg["r"]

    def _abbrechen_job(self, j: dict) -> None:
        with self.jl:
            if j["art"] == "abschrift" and self.arbeiter:
                self.arbeiter.ende()
                self.arbeiter = None
        if j.get("proz"):
            try:
                j["proz"].kill()
            except OSError:
                pass

    def _daten(self, j: dict, c) -> bytes:
        r = c.get("/j/cluster/daten", params={"job": j["id"], "helfer": self.id})
        r.raise_for_status()
        return r.content

    def _ki(self, j: dict, c, melden) -> dict:
        import httpx  # noqa: PLC0415
        pfad, body = j.get("pfad"), dict(j.get("body") or {})
        if pfad not in ("/api/chat", "/api/embed") or modell_name(body.get("model")) not in self.modelle or not self.ki_url:
            raise Abbruch("Modell fehlt hier")
        body["keep_alive"] = "5m"
        if not self.gpus:   # nur CPU: höchstens der eingestellte Anteil der Kerne
            body["options"] = {**(body.get("options") or {}), "num_thread": self.threads}
        teile: list = []
        letzte = time.time()
        # Ollama streamt: die Verbindung beim Abbrechen zu schließen beendet die Rechnung sofort
        ende = threading.Event()
        zu: dict = {}

        def lauf():
            try:
                with httpx.Client(timeout=httpx.Timeout(10, read=600), trust_env=False) as o:
                    zu["c"] = o
                    if pfad == "/api/embed":
                        r = o.post(self.ki_url + pfad, json=body)
                        r.raise_for_status()
                        zu["antwort"] = r.json()
                        return
                    with o.stream("POST", self.ki_url + pfad, json={**body, "stream": True}) as r:
                        zu["r"] = r
                        if r.status_code != 200:
                            raise RuntimeError(f"HTTP {r.status_code}: {r.read().decode('utf-8', 'replace')[:200]}")
                        for z in r.iter_lines():
                            if j.get("abbruch"):
                                return
                            if z.strip():
                                teile.append(z)
            except Exception as exc:  # noqa: BLE001
                zu["f"] = exc
            finally:
                ende.set()
        threading.Thread(target=lauf, daemon=True).start()
        while not ende.wait(0.12 if j.get("live") else 0.5) or teile:
            if j.get("abbruch"):
                break
            n = len(teile)
            if n or time.time() - letzte > 2:
                letzte = time.time()
                melden(teile=teile[:n])
                del teile[:n]
        if j.get("abbruch"):
            try:   # Leitung hart schließen, auch wenn Ollama gerade noch den Text liest
                zu["r"].extensions["network_stream"].get_extra_info("socket").shutdown(2)
            except Exception:  # noqa: BLE001
                pass
            raise Abbruch(j["abbruch"])
        if "f" in zu:
            raise zu["f"]
        self._gpu_anteil()
        return {"antwort": zu.get("antwort")} if zu.get("antwort") else {}

    def _gpu_anteil(self) -> None:
        import httpx  # noqa: PLC0415
        try:
            with httpx.Client(timeout=2, trust_env=False) as o:
                ps = o.get(self.ki_url + "/api/ps").json().get("models") or []
            g = sum(int(m.get("size") or 0) for m in ps)
            if g:
                self.ki_gpu = sum(int(m.get("size_vram") or 0) for m in ps) / g
        except Exception:  # noqa: BLE001
            pass

    def _abschrift(self, j: dict, c, melden) -> dict:
        if j.get("modell") not in self.whisper:
            raise Abbruch("Modell fehlt hier")
        pcm = self._daten(j, c)
        j["t0"] = time.time()
        with self.jl:
            if not self.arbeiter or not self.arbeiter.lebt() or self.arbeiter.threads != self.threads:
                if self.arbeiter:
                    self.arbeiter.ende()
                self.arbeiter = Arbeiter(self.ordner, self.threads)
            a = self.arbeiter
        r = self._nebenher(j, melden, lambda: a.auftrag({"art": "abschrift", "modell": j["modell"], "sprache": j.get("sprache")}, pcm))
        if not r.get("ok"):
            raise RuntimeError(r.get("fehler") or "Abschrift fehlgeschlagen")
        return {"text": r["text"]}

    def _ocr(self, j: dict, c, melden) -> dict:
        if not shutil.which("tesseract"):
            raise Abbruch("tesseract fehlt hier")
        bild = self._daten(j, c)
        j["t0"] = time.time()

        def tun() -> str:
            fd, pfad = tempfile.mkstemp(suffix=".png" if j.get("mime") == "image/png" else ".jpg")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(bild)
                for sprache in (["-l", "deu+eng"], []):
                    p = j["proz"] = _start(["tesseract", pfad, "stdout", *sprache], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                           env={**os.environ, "OMP_THREAD_LIMIT": "1"})
                    self.ocr_p.add(p)
                    try:
                        out = p.communicate(timeout=120)[0]
                    finally:
                        self.ocr_p.discard(p)
                    if p.returncode == 0:
                        return out.decode("utf-8", "replace").strip()
                    if j.get("abbruch"):
                        break
                return ""
            finally:
                Path(pfad).unlink(missing_ok=True)
        return {"text": self._nebenher(j, melden, tun)}

    # ---- Start/Ende ----
    def start(self) -> None:
        threading.Thread(target=self._holen, daemon=True, name="cluster").start()

    def ende(self) -> None:
        self.halt.set()
        self.weck.set()
        self._abbrechen("Jarvis wird beendet", alle=True)
        if self.arbeiter:
            self.arbeiter.ende()
        self._ollama_stopp()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--arbeiter"]:
        _arbeiter_main(sys.argv[2], int(sys.argv[3]))
    elif sys.argv[1:2] == ["--ollama"]:
        _ollama_main(sys.argv[2])
