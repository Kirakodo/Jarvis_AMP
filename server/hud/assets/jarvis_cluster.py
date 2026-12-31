"""Jarvis-Cluster: der Rechenhelfer auf PC und Raspberry Pi (Knoten).

Läuft im HUD-Dienst des Geräts mit und holt sich Rechenaufträge vom Jarvis-Server ab (das Gerät ruft den Server an, nie umgekehrt).
Regel Nr. 1: Deine Programme gehen vor. Jarvis nimmt nur den Rest:
  * eigene Rechenarbeit läuft mit niedrigster Priorität und nur auf einem Teil der Kerne (Anteil, Standard 50 %, Pi 75 %)
  * brauchen andere Programme viel Leistung, läuft ein Spiel/Vollbild, ist der Akku dran, wird es zu heiß oder der Speicher knapp,
    hört Jarvis nach spätestens 3 Sekunden auf und gibt die Arbeit zurück (der Server macht sie dann selbst)
Regel Nr. 2: Die Hardware wird geschont (Klasse Schutz, gilt auch am Server): Temperatur-Grenzen weit unter denen der Hersteller, Reserve
in Arbeits- und Grafikspeicher. Lässt sich eine Temperatur nicht lesen, macht Jarvis Pausen und nimmt höchstens die halbe CPU.
Regel Nr. 3: Speicher wird immer freigegeben: übrig gebliebene KI-Prozesse und ständig wachsender Verbrauch werden erkannt und behoben.
Feste Auftragsarten (nichts anderes wird ausgeführt): ki (eine Frage an das Sprach-/Bildmodell in Ollama auf diesem Gerät),
abschrift (Ton mit Whisper abschreiben), ocr (Text aus einem Bild mit tesseract).
Grafikkarte: Ollama nutzt NVIDIA (CUDA), AMD (ROCm oder Vulkan) und Intel (Vulkan) von selbst, ohne passende Karte rechnet die CPU.
Qwen 4 35B läuft nicht in Ollama, sondern in llama.cpp (Klasse Turbo): Das Modell ist größer als die meisten Grafikkarten, --moe-cache-fit
hält die gerade gebrauchten Teile auf der Karte und den Rest im Arbeitsspeicher (docs/moe-cache.md in ggml-org/llama.cpp).

Aufruf als eigener Prozess: --arbeiter <Modell-Ordner> <Threads> (Whisper, wird bei Bedarf hart beendet) | --ollama <Programm> | --kind <Programm> <Argumente …> (enden mit dem HUD).
"""
import hashlib
import json
import os
import platform
import re
import secrets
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
TURBO_PORT = 11445
QWEN4 = "qwen4:35b-a3b"                               # gleicher Name wie in der Ollama-Bibliothek: Server und PC meinen dasselbe Modell
QWEN4_FREI = "huihui_ai/Qwen4-abliterated:latest"     # dasselbe Modell ohne Ablehnungen (abliteriert)
# Kleines Modell, das ganz auf eine kleine Karte passt. GTX 980 Ti (30.12.): schreibt 38 Token/s, Qwen 4 dort 15. Einfache Fragen gehen hierhin,
# schwierige an Qwen 4 (das entscheidet der Server, _clu_leicht). Beide zugleich passen nicht: gewechselt wird in 4 bis 15 Sekunden.
SCHNELL = "qwen3.5:4b"
LL_VER = "b13699"
_LL_BASIS = "https://github.com/ggml-org/llama.cpp/releases/download/"
_LL = f"{_LL_BASIS}{LL_VER}/"
# Mit Jarvis geprüfter Stand mit fester Prüfsumme. Eine neuere Version holt der Server auf Knopfdruck (Fenster Updates) und schickt sie samt
# Prüfsummen an alle Geräte. Jedes Gerät probiert sie erst aus und behält sonst die bisherige. (System, Rechenweg) -> [(Datei, SHA-256)]
_LL_DATEIEN = {
    ("win", "cuda13"): [("llama-b13699-bin-win-cuda-13.5-x64.zip", "436b8f7469f054e68a1c7d106723d5e8a4e03349214b6cf555314b7d11351e95"),
                        ("cudart-llama-bin-win-cuda-13.5-x64.zip", "c2bf4cc202bfbaaa7a0b75f5082457c3811326947bb216059b72839d844e9cba")],
    ("win", "cuda12"): [("llama-b13699-bin-win-cuda-12.4-x64.zip", "f2d779686330e72756c5209232a20695708064d4e5f462de33113bff3e15f7b1"),
                        ("cudart-llama-bin-win-cuda-12.4-x64.zip", "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6")],
    ("win", "vulkan"): [("llama-b13699-bin-win-vulkan-x64.zip", "6414c2b8dcf2ec77f0b80e6694c16eeb69dafec75b7abc4ea9c7589bdd69d5e8")],
    ("linux", "cuda13"): [("llama-b13699-bin-ubuntu-cuda-13.5-x64.tar.gz", "d5f32d2687b4bccd8aa5ff3060c18412cfb3618ec27835d78fcee993009cf7f6"),
                          ("cudart-llama-b13699-bin-ubuntu-cuda-13.5-x64.tar.gz", "94d1311f01adbc05fbd0931681d951afa7b7fb780d9320958b9b8c6888e37731")],
    ("linux", "cuda12"): [("llama-b13699-bin-ubuntu-cuda-12.8-x64.tar.gz", "75d8fa34ba6af6f4ca723e4e170746dfb48fc08c7f1608a7c3aa14040f6401e4"),
                          ("cudart-llama-b13699-bin-ubuntu-cuda-12.8-x64.tar.gz", "d003bc892b2238958dc0622c0c13ea53bc500a4e21313fb2312bd7c435706712")],
    ("linux", "vulkan"): [("llama-b13699-bin-ubuntu-vulkan-x64.tar.gz", "3dcbb616e87cbca4d4c49e7e5879c3b483b7327d0c5214b9c188491157e81ba8")],
}
# Diese Schalter gibt Jarvis llama-server mit. Kennt eine neue Version einen davon nicht, wird sie nicht benutzt.
_LL_SCHALTER = ("--mmproj", "--no-mmproj-offload", "--alias", "--host", "--port", "--kv-unified", "--moe-cache-fit", "--fit-target", "--moe-cache-cpu-share", "--no-ui",
                "--sleep-idle-seconds", "--cache-ram", "--ctx-checkpoints", "--ubatch-size", "--gpu-layers")
_LL_MUSTER = {("win", "cuda13"): (r"llama-{v}-bin-win-cuda-(13\.\d+)-x64\.zip", "cudart-llama-bin-win-cuda-{c}-x64.zip"),
              ("win", "cuda12"): (r"llama-{v}-bin-win-cuda-(12\.\d+)-x64\.zip", "cudart-llama-bin-win-cuda-{c}-x64.zip"),
              ("win", "vulkan"): (r"llama-{v}-bin-win-vulkan-x64()\.zip", ""),
              ("linux", "cuda13"): (r"llama-{v}-bin-ubuntu-cuda-(13\.\d+)-x64\.tar\.gz", "cudart-llama-{v}-bin-ubuntu-cuda-{c}-x64.tar.gz"),
              ("linux", "cuda12"): (r"llama-{v}-bin-ubuntu-cuda-(12\.\d+)-x64\.tar\.gz", "cudart-llama-{v}-bin-ubuntu-cuda-{c}-x64.tar.gz"),
              ("linux", "vulkan"): (r"llama-{v}-bin-ubuntu-vulkan-x64()\.tar\.gz", "")}


def llama_dateien(ver: str, assets: list) -> tuple:
    """Dateien und Prüfsummen einer Version aus der GitHub-Liste: ({"win/cuda13": [[Datei, SHA-256], …]}, was fehlt)."""
    da = {str(a.get("name")): str(a.get("digest") or "")[7:] for a in assets if re.fullmatch(r"sha256:[0-9a-f]{64}", str(a.get("digest") or ""))}
    out, fehlt = {}, []
    for (sys_n, weg), (muster, dazu) in _LL_MUSTER.items():
        rx = re.compile(muster.replace("{v}", re.escape(ver)))
        treffer = max((m for n in da if (m := rx.fullmatch(n))), key=lambda m: [int(x) for x in m[1].split(".") if x], default=None)
        namen = [treffer[0], *([dazu.format(v=ver, c=treffer[1])] if dazu else [])] if treffer else []
        if namen and all(n in da for n in namen):
            out[f"{sys_n}/{weg}"] = [[n, da[n]] for n in namen]
        else:
            fehlt.append(f"{sys_n} {weg}")
    return out, fehlt


def llama_gueltig(x) -> dict:
    """Angaben des Servers zu einer neueren llama.cpp-Version. Nur echte Versionsnummern, Dateinamen und Prüfsummen, sonst {} (= mitgelieferte Version)."""
    try:
        ver, d = x["version"], x["dateien"]
        if not re.fullmatch(r"b\d{4,7}", ver) or int(ver[1:]) <= int(LL_VER[1:]):
            return {}
        for k in _LL_MUSTER:
            for n, summe in d[f"{k[0]}/{k[1]}"]:
                if not re.fullmatch(r"(cudart-)?llama-[\w.-]+\.(zip|tar\.gz)", n) or not re.fullmatch(r"[0-9a-f]{64}", summe):
                    return {}
        return {"version": ver, "dateien": d, "t": int(x.get("t") or 0)}
    except (KeyError, TypeError, ValueError):
        return {}


def _verschieben(von: Path, nach: Path) -> None:
    """Ordner umbenennen. Windows gibt Dateien eines gerade beendeten Programms manchmal erst nach ein paar Sekunden frei."""
    for versuch in range(20):
        try:
            os.replace(von, nach)
            return
        except OSError:
            if versuch == 19:
                raise
            time.sleep(0.5)


def llama_probe(exe: Path, ver: str) -> str:
    """Startet diese Version und kennt sie alle Schalter? Lädt kein Modell. "" = passt."""
    if not re.search(rf"\b{ver[1:]}\b", _run([str(exe), "--version"], 60, stderr=subprocess.STDOUT)):
        return f"llama.cpp {ver} startet hier nicht."
    hilfe = _run([str(exe), "--help"], 60, stderr=subprocess.STDOUT)
    fehlt = [x for x in _LL_SCHALTER if not re.search(rf"(?<![\w-]){x}(?![\w-])", hilfe)]
    return f"llama.cpp {ver} kennt {', '.join(fehlt)} nicht mehr." if fehlt else ""


_HF_Q = "https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF/resolve/3491e7cd686ae33d406931faf76db98fc6cb9c06/"
_HF_H = "https://huggingface.co/huihui-ai/Huihui-Qwen4-35B-A3B-abliterated-GGUF/resolve/cd4a6a66a2fa23be677e1fca1a415361aa894ecb/unsloth/"
# (Modell, Stufe) -> [(Adresse, Bytes, SHA-256)]. Rund 11 GB davon sind eine Nachschlage-Tabelle, die llama.cpp von der Platte liest (kein RAM).
_GGUF = {
    (QWEN4, "Q4"): [(_HF_Q + "Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf", 10948032, "3541f3a49fa532033534566924d059f408365636fb0bb7e43743e3a1868e972c"),
                    (_HF_Q + "Qwen4-35B-A3B-Q4_K_M-00002-of-00003.gguf", 27989660224, "5adee87dac6970b651dae0221d822f8ffbe99f3dbd49b9f654c750ae091a0634"),
                    (_HF_Q + "Qwen4-35B-A3B-Q4_K_M-00003-of-00003.gguf", 4897230240, "70d8ede707bb6c36bdd91c3d728b76378e61a991177cdcc7b65bee70dde5f5e7")],
    (QWEN4, "Q2"): [(_HF_Q + "Qwen4-35B-A3B-Q2_K-00001-of-00003.gguf", 10948256, "6461af7b5ba3b888925e85cfbd15834705e30e69234c528963170b1ee051efd1"),
                    (_HF_Q + "Qwen4-35B-A3B-Q2_K-00002-of-00003.gguf", 23459811904, "71b83f6501e5356adffa7ae5c4dbb485018e2c47b9c1784b44d903cc31af174f"),
                    (_HF_Q + "Qwen4-35B-A3B-Q2_K-00003-of-00003.gguf", 4393913760, "92caba995e51efe9f9ccca4752f14d4cf753d893e7ed57d5d171483f66a86f8f")],
    (QWEN4_FREI, "Q4"): [(_HF_H + "UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf", 23664328800, "b565fa2e0fab71d01e987948ac17048089072b2dbbf97dfa4d137088141997e0"),
                         (_HF_H + "UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf", 11520258240, "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4")],
    (QWEN4_FREI, "Q2"): [(_HF_H + "UD-Q2_K_XL/Qwen4-35B-A3B-UD-Q2_K_XL-00001-of-00002.gguf", 16161538144, "2dd6293b2a0976c67f0d4d2051ff144248985bc0e1c81eae67f023b052c70c08"),
                         (_HF_H + "UD-Q2_K_XL/Qwen4-35B-A3B-UD-Q2_K_XL-00002-of-00002.gguf", 11520258240, "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4")],
}
_GGUF[(SCHNELL, "Q4")] = _GGUF[(SCHNELL, "Q2")] = [
    ("https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/Qwen3.5-4B-Q4_K_M.gguf", 2740937888,
     "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4")]
# Augen für Qwen 4 (Bilder ansehen), für beide Fassungen dieselbe Datei
_BILD = (_HF_Q + "mmproj-Qwen4-35B-A3B-Q8_0.gguf", 614194208, "a9a7a9f782a7865bf7df063814d0c7914d4c726979c397f9bcad7bd8a79cc491")
_TURBO_RAM = {"Q4": 24.0, "Q2": 17.0}                 # GB, die wirklich in Arbeits- oder Grafikspeicher liegen müssen
BUSY_AN, BUSY_AUS, BUSY_RUHE = 50.0, 30.0, 10.0   # fremde CPU-Last in %: ab hier Platz machen / wieder frei nach x Sekunden Ruhe
TEMP_AUS, TEMP_AN = {"cpu": 85.0, "gpu": 80.0, "pi": 80.0}, 10.0   # ab hier Pause / weiter, wenn es um so viel Grad kühler ist
DAUER_MAX, DAUER_PAUSE = 600.0, 120.0      # ohne lesbare Temperatur der Grafikkarte: höchstens so lange am Stück rechnen, dann so lange Pause
# MB, die auf einer kleinen Karte frei bleiben. GTX 980 Ti (30.12., 250 Token Antwort): mit 1400 greift --moe-cache-fit und Qwen 4 schreibt 15,1
# statt 10,3 Token/s und liest 204 statt 146. 1200 ist fast so schnell. Mit 2048 „does not fit … nothing is changed“, das ist nur der Notnagel.
_KLEIN_FREI = (1400, 1200, 2048)
# Fehlen beim Schreiben Modellteile auf der Karte, lädt llama.cpp sie nach (0) oder der Prozessor rechnet einen Teil davon mit. Was schneller ist,
# hängt vom PC ab, llama.cpp wählt es nicht selbst. Jarvis misst es einmal, wenn niemand am PC ist, und nimmt mehr als 0 nur ab 5 % Gewinn.
_ANTEILE, _ANTEIL_GEWINN = ("0", "0.5", "0.8"), 1.05
MESS_RUHE_S, MESS_PAUSE_S = 600.0, 1800.0  # so lange keine Maus/Tastatur vor dem Messen / so lange warten nach einem abgebrochenen Versuch
KARTE_KLEIN = 8.0                          # GB: darunter teilen sich Windows, Browser und Jarvis eine schon volle Karte
UNTAETIG_S = 180.0                         # so lange keine Maus/Tastatur: Jarvis darf auch auf kleinen Karten Hintergrund-Arbeit rechnen
SPIEL_WEG_S = 60.0                         # so lange muss ein Spiel im Hintergrund liegen, bevor Jarvis wieder mitrechnet (kurz umschalten zählt nicht)
SPIEL_VRAM, SPIEL_3D = 250.0, 2.0          # MB Grafikspeicher und % 3D-Last: ab hier ist ein Programm ein Spiel oder 3D-Programm
_NOWIN = 0x08000000 if WIN else 0
# Zeichnen über die Grafikkarte, sind aber keine Spiele
_ALLTAG = re.compile(r"^(dwm|explorer|csrss|winlogon|system|idle|search\w*|startmenu\w*|shellexperience\w*|shellhost|textinputhost|applicationframehost|widgets?|"
                     r"msedge\w*|chrome|firefox|brave|opera|vivaldi|zen|librewolf|claude|code|cursor|discord|slack|teams|ms-teams|whatsapp\w*|telegram|signal|spotify|"
                     r"steam|steamwebhelper|epicgameslauncher|epicwebhelper|battle\.net|eadesktop|labymod ?launcher|minecraft ?launcher|obs\d*|vlc|snippingtool|"
                     r"screenclippinghost|photos|onedrive|outlook|olk|winword|excel|powerpnt|onenote|acrobat|notepad|windowsterminal|taskmgr|systemsettings|"
                     r"wallpaper\w*|nvidia\w*|nvcontainer|radeonsoftware|python\w*|llama-server|ollama\w*|rustdesk|anydesk|teamviewer\w*|parsecd?)$", re.I)


def _run(cmd: list, timeout: float = 8.0, **kw) -> str:
    try:
        kw = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, **kw}
        return subprocess.run(cmd, timeout=timeout, creationflags=_NOWIN, **kw).stdout.decode("utf-8", "replace")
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
        self.pvram = self._neu(r"\GPU Process Memory(*)\Dedicated Usage")
        self.grad = self._neu(r"\Thermal Zone Information(*)\Temperature")   # Kelvin, je nach Mainboard ungenau: zählt nur als Warnung nach oben
        self.je_pid: dict = {}   # PID -> [3D-Last in %, Grafikspeicher in MB]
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
        self.fremd = 0.0   # % des Chips, die andere Programme brauchen (Kopieren und Video-Dekoder bremsen niemanden)
        if self.dll.PdhCollectQueryData(self.q):
            return 0.0, 0.0, 0.0
        alle, ich, je = {}, {}, {}
        for name, v in self._werte(self.last):
            m = re.match(r"pid_(\d+)_(luid_\w+?)_eng_(\d+)(?:_engtype_(.*))?", name)
            if not m:
                continue
            pid, typ = int(m[1]), (m[4] or "").lower()
            # 3D und Rechnen teilen sich denselben Chip: zusammenzählen. Einzeln betrachtet sah eine zu 75 % volle Karte nach 25 % aus (Sven, 26.12.)
            k = (m[2], "chip" if typ.startswith(("3d", "compute", "cuda")) else m[3])
            alle[k] = alle.get(k, 0.0) + v
            if pid in eigene:
                ich[k] = ich.get(k, 0.0) + v
            if typ.startswith("3d"):
                je.setdefault(pid, [0.0, 0.0])[0] += v
        for name, v in self._werte(self.pvram):
            m = re.match(r"pid_(\d+)_", name)
            if m:
                je.setdefault(int(m[1]), [0.0, 0.0])[1] += v / 1024**2
        self.je_pid = je
        self.fremd = min(100.0, max((v - ich.get(k, 0.0) for k, v in alle.items() if k[1] == "chip"), default=0.0))
        return (min(100.0, max(alle.values(), default=0.0)), min(100.0, max(ich.values(), default=0.0)),
                max((v for _n, v in self._werte(self.vram)), default=0.0) / 1024**3)

    def cpu_grad(self) -> float | None:
        w = [v - 273.15 for _n, v in self._werte(self.grad) if 293 < v < 403]
        return max(w) if w else None


# ---------------- Schutz für CPU, Grafikkarte und Speicher (PC, Pi und Server) ----------------
class _Nvml:
    """Temperatur, Last und Speicher der NVIDIA-Karte direkt vom Treiber (ohne jedes Mal nvidia-smi zu starten)."""

    def __init__(self):
        import ctypes  # noqa: PLC0415
        self.c = ctypes
        self.dll = ctypes.CDLL("nvml.dll" if WIN else "libnvidia-ml.so.1")
        if self.dll.nvmlInit_v2():
            raise OSError("NVML")
        n = ctypes.c_uint()
        self.dll.nvmlDeviceGetCount_v2(ctypes.byref(n))
        self.karten = []
        for i in range(n.value):
            h = ctypes.c_void_p()
            if self.dll.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) == 0:
                self.karten.append(h)
        if not self.karten:
            raise OSError("NVML ohne Karte")

    def lesen(self) -> dict:
        c, grad, last, vram, grenze = self.c, [], [], [], []
        for h in self.karten:
            x, u, m = c.c_uint(), (c.c_uint * 2)(), (c.c_ulonglong * 3)()
            if self.dll.nvmlDeviceGetTemperature(h, 0, c.byref(x)) == 0:
                grad.append(float(x.value))
            if self.dll.nvmlDeviceGetTemperatureThreshold(h, 1, c.byref(x)) == 0 and 60 < x.value < 130:   # ab hier bremst der Treiber selbst
                grenze.append(float(x.value))
            if self.dll.nvmlDeviceGetUtilizationRates(h, c.byref(u)) == 0:
                last.append(float(u[0]))
            if self.dll.nvmlDeviceGetMemoryInfo(h, c.byref(m)) == 0:
                vram.append(m[2] / 1024**3)
        return {"grad": max(grad, default=None), "last": max(last, default=None), "vram": max(vram, default=None), "grenze": min(grenze, default=None)}

    def bremse(self) -> list:
        """Warum taktet die Karte gerade herunter? Leer = gar nicht oder nur im Leerlauf."""
        g, x = set(), self.c.c_ulonglong()
        for h in self.karten:
            if self.dll.nvmlDeviceGetCurrentClocksThrottleReasons(h, self.c.byref(x)) == 0:
                g |= {t for b, t in ((0x20, "zu warm"), (0x40, "zu warm"), (0x04, "Stromgrenze erreicht"), (0x80, "Netzteil liefert zu wenig")) if x.value & b}
        return sorted(g)


_CPU_FUEHLER = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal", "soc_thermal", "x86_pkg_temp")


def cpu_temperatur(ps) -> tuple:
    """(wärmster CPU-Fühler in °C oder None, Grenze des Herstellers oder None)"""
    grad, grenze = [], []
    try:
        for k, arr in (ps.sensors_temperatures() or {}).items():
            if k in _CPU_FUEHLER:
                for t in arr:
                    if t.current and 0 < t.current < 130:
                        grad.append(float(t.current))
                    if t.critical and 70 <= t.critical < 130:
                        grenze.append(float(t.critical))
    except Exception:  # noqa: BLE001 - gibt es unter Windows nicht
        pass
    if not grad and not WIN:
        for z in Path("/sys/class/thermal").glob("thermal_zone*"):
            try:
                v = int((z / "temp").read_text()) / 1000
                if 0 < v < 130 and re.search(r"cpu|x86_pkg|soc", (z / "type").read_text(), re.I):
                    grad.append(v)
            except (OSError, ValueError):
                continue
    return max(grad, default=None), min(grenze, default=None)


def ram_grenzen(gesamt_gb: float, art: str = "pc") -> tuple:
    """(so viel GB bleiben immer frei, darunter wird das große Modell beendet)"""
    if art == "pi":
        return 0.4, 0.4
    return min(4.0, max(1.5, gesamt_gb * 0.03)), min(6.0, max(3.0, gesamt_gb * 0.05))


class Schutz:
    """Feste Grenzen, gilt für alles, was Jarvis rechnet. Die Hersteller-Grenzen liegen bei etwa 90 bis 105 °C, Jarvis hört früher auf."""

    def __init__(self, ps, art: str = "pc"):
        self.ps, self.art = ps, art
        self.grad: dict = {"cpu": None, "gpu": None}
        self.grenze: dict = {"cpu": TEMP_AUS["pi" if art == "pi" else "cpu"], "gpu": TEMP_AUS["gpu"]}
        self.heiss: set = set()
        self.seit = self.pause = self.t = 0.0
        self.gemessen = False

    def setzen(self, teil: str, grad, hersteller=None) -> None:
        self.grad[teil] = grad
        if hersteller:
            self.grenze[teil] = min(TEMP_AUS["pi" if teil == "cpu" and self.art == "pi" else teil], hersteller - 10)
        if grad is not None and grad >= self.grenze[teil]:
            self.heiss.add(teil)
        elif grad is None or grad <= self.grenze[teil] - TEMP_AN:
            self.heiss.discard(teil)

    def cpu_messen(self, ersatz=None) -> None:
        g, h = cpu_temperatur(self.ps)
        self.setzen("cpu", g if g is not None else ersatz, h)
        self.gemessen = True

    def grund(self, gpu_arbeit: bool = False) -> str:
        """Warum Jarvis gerade nicht rechnen darf, "" = alles gut."""
        for teil, name in (("cpu", "CPU"), ("gpu", "Grafikkarte")):
            if teil in self.heiss:
                return f"Abkühlpause: {name} ist {round(self.grad[teil])} °C warm (Grenze {round(self.grenze[teil])} °C)"
        jetzt = time.time()
        if jetzt < self.pause:
            return "Kurze Pause zum Abkühlen (Temperatur der Grafikkarte nicht lesbar)"
        if gpu_arbeit and self.grad["gpu"] is None:
            self.seit = self.seit or jetzt
            if jetzt - self.seit > DAUER_MAX:
                self.seit, self.pause = 0.0, jetzt + DAUER_PAUSE
                return "Kurze Pause zum Abkühlen (Temperatur der Grafikkarte nicht lesbar)"
        else:
            self.seit = 0.0
        return ""

    def status(self) -> dict:
        return {k: {"grad": None if self.grad[k] is None else round(self.grad[k]), "grenze": round(self.grenze[k])} for k in ("cpu", "gpu")}


def eigener_speicher(ps, pid: int) -> float:
    """GB, die nur diesem Prozess gehören (ohne eingeblendete Modell-Dateien)."""
    m = ps.Process(pid).memory_info()
    return (getattr(m, "private", None) or max(0, m.rss - getattr(m, "shared", 0))) / 1024**3


class Wuchs:
    """Merkt, wenn ein Programm immer mehr Speicher nimmt und nichts zurückgibt (Speicherleck). Einmal je Minute füttern."""

    def __init__(self, gb: float, anlauf: int = 15, dauer: int = 10):
        self.gb, self.anlauf, self.dauer = gb, anlauf, dauer
        self.neu()

    def neu(self, wer=None) -> None:
        self.wer, self.n, self.basis, self.hoch, self.jetzt = wer, 0, 0.0, 0, 0.0

    def messen(self, wer, gb: float) -> bool:
        """True = seit `dauer` Minuten um mehr als die Grenze gewachsen."""
        if wer != self.wer:
            self.neu(wer)
        self.n, self.jetzt = self.n + 1, gb
        if self.n <= self.anlauf:   # Modelle laden, Speicher füllt sich: normal
            self.basis = max(self.basis, gb)
            return False
        self.hoch = self.hoch + 1 if gb > self.basis + max(self.gb, self.basis * 0.5) else 0
        return self.hoch >= self.dauer


def aufraeumen(ps, ordner: Path, nur_zeigen: bool = False) -> list:
    """Übrig gebliebene KI-Prozesse von Jarvis beenden (nach Absturz oder hartem Ende des HUD). Nur Programme aus dem Jarvis-Ordner,
    die nicht mehr zu diesem Jarvis gehören. Ollama und andere Programme, die du selbst installiert hast, bleiben unberührt."""
    ich, weg = os.getpid(), []
    ordner, datei = os.path.normcase(os.path.realpath(ordner)) + os.sep, os.path.normcase(os.path.abspath(__file__))
    for p in ps.process_iter(["name"]):
        n = (p.info["name"] or "").lower()
        if p.pid == ich or not n.startswith(("llama-server", "ollama", "python")):
            continue
        try:
            if n.startswith("python"):
                arg = p.cmdline()
                if not (any(a in ("--arbeiter", "--ollama", "--kind") for a in arg) and any(os.path.normcase(a) == datei for a in arg)):
                    continue
            elif not os.path.normcase(os.path.realpath(p.exe())).startswith(ordner):
                continue
            if any(e.pid == ich for e in p.parents()) or time.time() - p.create_time() < 30:
                continue
            if not nur_zeigen:
                p.kill()
            weg.append(p.info["name"])
        except (ps.Error, OSError):
            continue
    return weg


def untaetig() -> float | None:
    """Sekunden seit der letzten Maus-/Tastatur-Eingabe, None = nicht feststellbar."""
    if not WIN:
        return None
    try:
        import ctypes  # noqa: PLC0415

        class Info(ctypes.Structure):
            _fields_ = [("groesse", ctypes.c_uint), ("t", ctypes.c_uint)]
        i = Info()
        i.groesse = ctypes.sizeof(Info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i)):
            return None
        return ((ctypes.windll.kernel32.GetTickCount() - i.t) & 0xFFFFFFFF) / 1000
    except Exception:  # noqa: BLE001
        return None


# ---------------- Windows: Spiel oder Vollbild? ----------------
def vordergrund() -> int | None:
    """Prozess des Fensters, das gerade vorne ist (0 = keins), None = nicht feststellbar."""
    if not WIN:
        return None
    try:
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes as w  # noqa: PLC0415
        u = ctypes.windll.user32
        u.GetForegroundWindow.restype = w.HWND
        pid = w.DWORD(0)
        if h := u.GetForegroundWindow():
            u.GetWindowThreadProcessId(w.HWND(h), ctypes.byref(pid))
        return pid.value
    except Exception:  # noqa: BLE001
        return None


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


def _llama_umgebung() -> dict:
    """Umgebung für llama.cpp und Ollama ohne fremde Vorgaben. In Windows eingetragene Tipps wie LLAMA_ARG_N_CPU_MOE=99 und
    LLAMA_ARG_MOE_CACHE_MIB=3600 (gedacht für 12 GB) hätten sonst Vorrang vor dem, was --moe-cache-fit für diese Karte ausrechnet."""
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("LLAMA_ARG_", "LLAMA_MOE_CACHE_"))}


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


def _beenden(ps, p) -> None:
    """Programm mit allen Kindern beenden: erst freundlich (Leitung zu), nach 5 s hart. Danach ist sein Speicher sicher frei."""
    try:
        kinder = ps.Process(p.pid).children(recursive=True)
    except (ps.Error, OSError):
        kinder = []
    try:
        p.stdin.close()
        p.wait(5)
    except (OSError, subprocess.SubprocessError):
        p.kill()
    for k in kinder:
        try:
            if k.is_running():   # prüft auch, ob die Nummer inzwischen jemand anderem gehört
                k.kill()
        except (ps.Error, OSError):
            pass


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


def _kind_main(cmd: list) -> None:
    """Programm als Kind dieses Prozesses: endet mit dem HUD, und stürzt es ab, endet auch dieser Prozess (dann merkt es der Helfer)."""
    log = os.environ.pop("JARVIS_KIND_LOG", "")
    raus = open(log, "wb") if log else subprocess.DEVNULL  # noqa: SIM115
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=raus, stderr=subprocess.STDOUT, creationflags=_NOWIN)
    threading.Thread(target=lambda: os._exit(p.wait() and 1), daemon=True).start()
    try:
        while sys.stdin.buffer.read(1):
            pass
    finally:
        p.kill()


# ---------------- Übersetzen: Ollama-Anfrage <-> llama.cpp (OpenAI-Format) ----------------
def llama_anfrage(body: dict) -> dict:
    """Aus einer Ollama-Anfrage (/api/chat) eine für llama.cpp machen (/v1/chat/completions)."""
    msgs, offen, n = [], [], 0
    for m in body.get("messages") or []:
        x = {"role": m.get("role") or "user", "content": m.get("content") or ""}
        if m.get("images"):   # Ollama schickt nur base64, llama.cpp will eine Daten-Adresse
            x["content"] = [{"type": "image_url", "image_url": {"url": f"data:image/{'png' if str(b).startswith('iVBOR') else 'jpeg'};base64,{b}"}}
                            for b in m["images"]] + [{"type": "text", "text": x["content"]}]
        if m.get("tool_calls"):
            x["tool_calls"], offen = [], []
            for t in m["tool_calls"]:
                f, n = t.get("function") or {}, n + 1
                a = f.get("arguments")
                offen.append(f"call_{n}")
                x["tool_calls"].append({"id": offen[-1], "type": "function", "function": {"name": f.get("name") or "",
                                        "arguments": a if isinstance(a, str) else json.dumps(a or {}, ensure_ascii=False)}})
        elif x["role"] == "tool":
            x["tool_call_id"] = m.get("tool_call_id") or (offen.pop(0) if offen else "call_0")
        msgs.append(x)
    o, denk = body.get("options") or {}, body.get("think")
    out = {"model": body.get("model"), "messages": msgs, "stream": True, "temperature": o.get("temperature", 0.7), "top_p": o.get("top_p", 0.8),
           "top_k": o.get("top_k", 20), "min_p": o.get("min_p", 0.0), "chat_template_kwargs": {"enable_thinking": bool(denk)}}
    if isinstance(denk, str):
        out["chat_template_kwargs"]["reasoning_effort"] = denk
    if int(o.get("num_predict") or 0) > 0:
        out["max_tokens"] = int(o["num_predict"])
    for k in ("stop", "seed", "presence_penalty", "repeat_penalty"):
        if o.get(k) is not None:
            out[k] = o[k]
    if body.get("tools"):
        out["tools"] = body["tools"]
    if body.get("format") == "json":
        out["response_format"] = {"type": "json_object"}
    elif isinstance(body.get("format"), dict):
        out["response_format"] = {"type": "json_schema", "json_schema": {"name": "antwort", "schema": body["format"]}}
    return out


def llama_zeilen(zeilen, modell: str):
    """Aus dem Datenstrom von llama.cpp die Zeilen machen, die Ollama schreiben würde."""
    rufe, ende = {}, None

    def z(msg: dict, **kw) -> str:
        return json.dumps({"model": modell, "message": {"role": "assistant", "content": "", **msg}, "done": False, **kw}, ensure_ascii=False)
    for zeile in zeilen:
        if not zeile.startswith("data:"):
            if zeile.startswith("error:"):
                raise RuntimeError(zeile[6:].strip()[:200])
            continue
        d = zeile[5:].strip()
        if d == "[DONE]":
            break
        d = json.loads(d)
        if d.get("error"):
            raise RuntimeError(str((d["error"] or {}).get("message") if isinstance(d["error"], dict) else d["error"])[:200])
        c = (d.get("choices") or [{}])[0]
        x = c.get("delta") or {}
        if x.get("reasoning_content"):
            yield z({"thinking": x["reasoning_content"]})
        if x.get("content"):
            yield z({"content": x["content"]})
        for t in x.get("tool_calls") or []:
            r = rufe.setdefault(t.get("index") or 0, {"name": "", "arguments": ""})
            f = t.get("function") or {}
            r["name"] += f.get("name") or ""
            r["arguments"] += f.get("arguments") or ""
        if c.get("finish_reason"):
            ende = {"grund": c["finish_reason"], "t": ende["t"] if ende else {}}
        if d.get("timings"):
            ende = {"grund": ende["grund"] if ende else "stop", "t": d["timings"]}
    if ende is None:
        raise RuntimeError("llama.cpp hat mitten in der Antwort aufgehört")
    if rufe:
        fertig = []
        for r in rufe.values():
            try:
                a = json.loads(r["arguments"] or "{}")
            except ValueError:
                a = {}
            fertig.append({"function": {"name": r["name"], "arguments": a}})
        yield z({"tool_calls": fertig})
    t = ende["t"]
    yield z({}, done=True, done_reason="length" if ende["grund"] == "length" else "stop", eval_count=int(t.get("predicted_n") or 0),
            eval_duration=int(float(t.get("predicted_ms") or 0) * 1e6), prompt_eval_count=int(t.get("prompt_n") or 0),
            prompt_eval_duration=int(float(t.get("prompt_ms") or 0) * 1e6))


# ---------------- Qwen 4 35B in llama.cpp ----------------
class Turbo:
    """Ein llama.cpp-Server mit einem Modell zur Zeit (normal oder ohne Filter). Braucht jemand die Grafikkarte, ist es sofort weg."""

    def __init__(self, h: "Helfer"):
        self.h, self.ordner, self.datei = h, h.daten / "llama", h.daten / "llama" / "turbo.json"
        self.url, self.key = f"http://127.0.0.1:{TURBO_PORT}", secrets.token_hex(16)
        self.p, self.geladen, self.laedt, self.fehler = None, "", "", ""
        self.pids: set = set()
        self.lk = threading.RLock()
        self.aktiv, self.sieht = 0, False   # sieht = läuft gerade mit Bild-Datei
        self.zuletzt = self.gestoppt = self.pause = 0.0
        self.versuche, self.versuch_t = 0, 0.0
        self.neuer: dict = {}   # neuere llama.cpp-Version vom Server (Fenster Updates), geprüft mit llama_gueltig
        self.eng, self.eng_t = 0, 0.0   # Stelle in _KLEIN_FREI: so viel Reserve war auf der kleinen Karte zuletzt nötig, und seit wann
        self.misst, self.mess_halt, self.mess_t, self.mess_n = "", False, 0.0, 0   # Anteil, der gerade gemessen wird / jemand fragt etwas / letzter Versuch, vergebliche
        self.mit_anteil = "0"   # damit läuft Qwen 4 gerade
        self.mehr_frei = 0   # MB, die zusätzlich frei bleiben, nachdem der Grafikspeicher einmal voll war

    # ---- passt es auf dieses Gerät? ----
    def karte(self) -> dict:
        k = [g for g in self.h.gpus if g["hersteller"] in ("NVIDIA", "AMD")]
        return max(k, key=lambda g: g["vram_gb"]) if k else {}

    def stufe(self) -> tuple:
        """(Stufe Q4|Q2 oder "", Grund warum nicht)"""
        k, ram = self.karte(), self.h.ps.virtual_memory().total / 1024**3
        if self.h.art == "pi" or platform.machine().lower() not in ("amd64", "x86_64"):
            return "", "nur für PCs mit Grafikkarte"
        if not k or k["vram_gb"] < 5.5:
            return "", "keine NVIDIA- oder AMD-Grafikkarte mit mindestens 6 GB Speicher"
        for q, gb in _TURBO_RAM.items():
            if k["vram_gb"] >= gb + 2 or ram * 0.65 >= gb or (k["vram_gb"] >= gb - 2 and ram >= 30):
                return q, ""
        return "", f"zu wenig Arbeitsspeicher ({ram:.0f} GB, nötig sind etwa 32 GB)"

    def weg(self) -> str:
        """Welcher Rechenweg? CUDA 13 braucht einen Treiber ab 580 und eine Karte ab GTX 16/RTX 20, sonst CUDA 12."""
        k = self.karte()
        if k["hersteller"] != "NVIDIA":
            return "vulkan"
        t = re.match(r"\d+", _run(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"]).strip()) if shutil.which("nvidia-smi") else None
        alt = re.search(r"\b(?:GTX\s*(?:[789]\d\d|10\d\d)|GT\s*\d+|TITAN\s*(?:X|V)|QUADRO\s*[PMK]\d+)", k["name"], re.I)
        return "cuda13" if t and int(t[0]) >= 580 and not alt else "cuda12"

    # ---- Dateien ----
    def merken(self, **kw) -> dict:
        try:
            d = json.loads(self.datei.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if kw:
            d.update(kw)
            self.ordner.mkdir(parents=True, exist_ok=True)
            self.datei.write_text(json.dumps(d), encoding="utf-8")
        return d

    @property
    def exe(self) -> Path:
        return self.ordner / "programm" / ("llama-server.exe" if WIN else "llama-server")

    def soll(self) -> dict:
        """Welche llama.cpp-Version soll hier laufen? Hat die neuere vom Server hier schon versagt, bleibt es bei der mitgelieferten."""
        n = self.neuer
        f = self.merken().get("programm_fehler") or {}
        if n and (f.get("version"), f.get("auftrag")) != (n["version"], n["t"]):
            return {**n, "basis": f"{_LL_BASIS}{n['version']}/"}
        return {"version": LL_VER, "basis": _LL, "dateien": {f"{a}/{b}": v for (a, b), v in _LL_DATEIEN.items()}}

    def programm(self) -> str:
        """Eingerichtete llama.cpp-Version, "" = keine."""
        if not self.exe.exists():
            return ""
        v = self.merken().get("programm")
        if not v:   # vor dem 28.12. eingerichtet: einmal nachfragen
            m = re.search(r"build:? (\d{4,7})|version: (\d{4,7})", _run([str(self.exe), "--version"], 60, stderr=subprocess.STDOUT))
            v = f"b{m[1] or m[2]}" if m else LL_VER
            self.merken(programm=v)
        return v

    def _programm_laden(self, c) -> None:
        """Programm laden, eine neuere Version erst ausprobieren, dann tauschen. Die bisherige bleibt, bis die neue einmal gelaufen ist."""
        while True:
            x, prog, neu, alt = self.soll(), self.exe.parent, self.ordner / "programm.neu", self.ordner / "programm.alt"
            if self.programm() == x["version"]:
                return
            shutil.rmtree(neu, ignore_errors=True)
            neu.mkdir(parents=True)
            for n, summe in x["dateien"][f"{'win' if WIN else 'linux'}/{self.weg()}"]:
                teil = self.ordner / (n + ".teil")
                self.h._laden(c, x["basis"] + n, teil, summe, f"llama.cpp {x['version']} wird geladen")
                self._auspacken(teil, n, neu)
                teil.unlink(missing_ok=True)
            grund = llama_probe(neu / self.exe.name, x["version"]) if x["version"] != LL_VER else ""
            if not grund:
                break
            shutil.rmtree(neu, ignore_errors=True)
            self._programm_fehler(x["version"], grund)
            if self.exe.exists():
                return   # die bisherige läuft weiter
        t0 = time.time()
        while self.aktiv and time.time() - t0 < 600:   # laufende Antwort zu Ende schreiben lassen
            time.sleep(0.5)
        with self.lk:
            self.stopp()
            shutil.rmtree(alt, ignore_errors=True)
            vorher = self.merken().get("programm") if prog.exists() else ""
            if prog.exists():
                _verschieben(prog, alt)
            _verschieben(neu, prog)
            self.merken(programm=x["version"], programm_alt=vorher)

    def _programm_fehler(self, ver: str, text: str) -> None:
        self.merken(programm_fehler={"version": ver, "text": text[:300], "auftrag": self.neuer.get("t", 0)})
        self.h.log(text)

    def _programm_zurueck(self, grund: str) -> bool:
        """Die neue Version ist noch nie gelaufen und startet nicht: wieder die bisherige nehmen."""
        alt, ver, vorher = self.ordner / "programm.alt", self.merken().get("programm"), self.merken().get("programm_alt")
        if not vorher or not (alt / self.exe.name).exists():
            return False
        self._programm_fehler(ver, f"llama.cpp {ver} startet nicht: {grund}")
        kaputt = self.ordner / "programm.neu"
        shutil.rmtree(kaputt, ignore_errors=True)
        _verschieben(self.exe.parent, kaputt)
        _verschieben(alt, self.exe.parent)
        shutil.rmtree(kaputt, ignore_errors=True)
        self.merken(programm=vorher, programm_alt="")
        return True

    def dateien(self, name: str) -> list:
        q = self.merken().get("stufe") or ""
        return [self.ordner / "modelle" / u.rsplit("/", 1)[-1] for u, _n, _s in _GGUF.get((name, q)) or []]

    def da(self) -> list:
        if not self.exe.exists():
            return []
        return [n for n in (QWEN4, QWEN4_FREI, *([SCHNELL] if self.schnell_an() else [])) if (f := self.dateien(n)) and all(x.exists() for x in f)]

    def schnell_an(self) -> bool:
        """Kleines Modell für einfache Fragen: nur auf kleinen Karten (größere sind nicht gemessen) und nur, solange du es willst."""
        return self.klein() and self.h.wunsch.get("schnell", True) is not False and time.time() - self.merken().get("schnell_fehler", 0) > 86400

    def zuerst(self) -> str:
        """Dieses Modell liegt bereit, solange nichts anderes verlangt ist."""
        return SCHNELL if SCHNELL in self.da() else QWEN4

    @property
    def auge(self) -> Path:
        return self.ordner / "modelle" / _BILD[0].rsplit("/", 1)[-1]

    def bild_da(self) -> bool:
        return self.auge.exists() and not self.merken().get("bild_fehler")

    def einrichten(self) -> None:
        import httpx  # noqa: PLC0415
        q, grund = self.stufe()
        if not q:
            raise RuntimeError(f"Qwen 4 35B passt nicht auf dieses Gerät: {grund}.")
        self.versuche, self.versuch_t = self.versuche + 1, time.time()
        self.merken(soll=True, stufe=q)
        mod = self.ordner / "modelle"
        mod.mkdir(parents=True, exist_ok=True)

        def fehlt(name: str) -> float:
            return sum(max(0, n - (t.stat().st_size if (t := mod / (u.rsplit("/", 1)[-1] + ".teil")).exists() else 0))
                       for u, n, _s in _GGUF[(name, q)] if not (mod / u.rsplit("/", 1)[-1]).exists()) / 1e9
        frei = self.h.ps.disk_usage(str(self.ordner)).free / 1e9
        if (b := fehlt(QWEN4) + 15) > frei + 0.1 and fehlt(QWEN4):
            raise RuntimeError(f"Zu wenig Platz auf der Festplatte für Qwen 4 35B: {b:.0f} GB nötig, {frei:.0f} GB frei.")
        with httpx.Client(timeout=httpx.Timeout(30, read=120), follow_redirects=True) as c:
            self._programm_laden(c)
            for name, titel in ((QWEN4, "Qwen 4 35B"), *([(SCHNELL, "Qwen 3.5 4B")] if self.schnell_an() and (SCHNELL, q) in _GGUF else []),
                                (QWEN4_FREI, "Qwen 4 35B ohne Filter")):
                if name == QWEN4_FREI and fehlt(name) and fehlt(name) + 15 > self.h.ps.disk_usage(str(self.ordner)).free / 1e9:
                    self.merken(ohne_filter="zu wenig Platz auf der Festplatte")
                    self.h.log("Qwen 4 ohne Filter: zu wenig Platz auf der Festplatte, der Server übernimmt diese Fragen")
                    break
                viele = _GGUF[(name, q)] + ([_BILD] if name == QWEN4 else [])
                for i, (u, _n, summe) in enumerate(viele, 1):
                    ziel = mod / u.rsplit("/", 1)[-1]
                    if not ziel.exists():
                        teil = mod / (ziel.name + ".teil")
                        self.h._laden(c, u, teil, summe, f"{titel}, Teil {i} von {len(viele)}")
                        os.replace(teil, ziel)
                if name == QWEN4:   # sofort benutzbar, die zweite Fassung lädt danach weiter
                    if self.laeuft() and self.geladen != SCHNELL and not self.sieht and not self.aktiv and self.bild_da():
                        self.stopp()   # läuft noch ohne Bild-Datei: neu starten
                    self.h._schritt("Qwen 4 35B startet", 100)
                    if not self.h.grund and not self.h.gpu_grund and self.platz():
                        self.sicher(self.zuerst())
                        self.fertig()
        self.versuche = 0

    @staticmethod
    def _auspacken(teil: Path, name: str, ziel: Path) -> None:
        if name.endswith(".zip"):
            import zipfile  # noqa: PLC0415
            with zipfile.ZipFile(teil) as zf:
                zf.extractall(ziel)
            return
        import tarfile  # noqa: PLC0415
        with tarfile.open(teil) as tf:
            for m in tf.getmembers():   # Unterordner weglassen: Programm und CUDA-Teile gehören nebeneinander
                m.name = m.name.rsplit("/", 1)[-1]
                if (m.isfile() or m.issym()) and m.name and "/" not in (m.linkname or ""):
                    tf.extract(m, ziel, filter="data")

    # ---- Laufen ----
    def laeuft(self) -> bool:
        return bool(self.p) and self.p.poll() is None

    def platz(self) -> bool:
        """Genug freier Speicher, ohne deine Programme zu verdrängen?"""
        gb = _TURBO_RAM.get(self.merken().get("stufe") or "Q4", 24.0)
        vm = self.h.ps.virtual_memory()
        return self.karte().get("vram_gb", 0) >= gb + 2 or vm.available / 1024**3 >= gb + ram_grenzen(vm.total / 1024**3)[1]

    def klein(self) -> bool:
        return 0 < self.karte().get("vram_gb", 0) < KARTE_KLEIN

    @property
    def ctx(self) -> int:
        """So viel Text passt in alle Antworten zusammen. Auf kleinen Karten weniger, sonst ist für das Modell kaum noch Platz."""
        return 24576 if self.klein() else 65536

    def ctx_von(self, name: str) -> int:
        return 16384 if name == SCHNELL else self.ctx

    def nutzbar(self) -> list:
        h = self.h
        if not h.einst["an"] or h.grund or h.gpu_grund or time.time() < self.pause:
            return []
        gross = (self.laeuft() and self.geladen != SCHNELL) or self.platz()
        return [n for n in self.da() if gross or n == SCHNELL]

    # ---- Wie viel soll der Prozessor beim Schreiben mithelfen? ----
    def _mess_schluessel(self) -> str:
        k = self.karte()
        return "|".join(map(str, (self.merken().get("programm"), k.get("name"), k.get("vram_gb"), self.merken().get("stufe"), self.klein(), self.h.einst["anteil"])))

    def anteil_tempo(self) -> dict:
        """Gemessene Wörter/s je Anteil auf genau diesem PC mit genau dieser Version, sonst {}."""
        x = self.merken().get("anteil") or {}
        return x.get("tempo") or {} if x.get("key") == self._mess_schluessel() else {}

    def anteil(self) -> str:
        if self.misst:
            return self.misst
        t = self.anteil_tempo()
        if any(a not in t for a in _ANTEILE):
            return "0"
        best = max(_ANTEILE, key=lambda a: t[a])
        return best if t[best] >= t["0"] * _ANTEIL_GEWINN else "0"

    def _mess_faellig(self) -> bool:
        k = self.karte()
        return (QWEN4 in self.da() and not self.laedt and not self.aktiv and not self.mehr_frei and time.time() - max(self.zuletzt, self.gestoppt) > 60
                and time.time() - self.mess_t > min(86400, MESS_PAUSE_S * 2 ** self.mess_n) and k.get("vram_gb", 0) < _TURBO_RAM.get(self.merken().get("stufe") or "Q4", 24.0) + 2
                and (untaetig() or 0) >= MESS_RUHE_S and QWEN4 in self.nutzbar() and any(a not in self.anteil_tempo() for a in _ANTEILE))

    def _mess_lauf(self) -> float:
        """Ein Text von 256 Token, liefert Token/s. Bricht ab, sobald jemand etwas fragt."""
        import httpx  # noqa: PLC0415
        body = {"model": QWEN4, "stream": True, "temperature": 0, "max_tokens": 256, "ignore_eos": True, "chat_template_kwargs": {"enable_thinking": False},
                "messages": [{"role": "user", "content": "Erzähle eine lange Geschichte über einen Leuchtturmwärter, der jeden Tag ein Logbuch schreibt."}]}
        with httpx.Client(timeout=httpx.Timeout(10, read=120), trust_env=False, headers={"Authorization": f"Bearer {self.key}"}) as c, \
                c.stream("POST", self.url + "/v1/chat/completions", json=body) as r:
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            for z in r.iter_lines():
                if self.mess_halt or self.h.aktiv_da():
                    raise Abbruch("jemand braucht den PC")
                if z.startswith("data: {") and (t := json.loads(z[6:]).get("timings")):
                    return float(t.get("predicted_per_second") or 1000 * t["predicted_n"] / max(1.0, t["predicted_ms"]))
        raise RuntimeError("keine Zeiten bekommen")

    def anteil_messen(self) -> None:
        """Misst die noch fehlenden Anteile. Jeder fertige Wert ist gespeichert, nach einer Störung geht es später mit dem nächsten weiter."""
        self.mess_t, self.mess_halt, self.mess_n = time.time(), False, self.mess_n + 1
        try:
            for a in [a for a in _ANTEILE if a not in self.anteil_tempo()]:
                self.misst = a
                self.stopp()
                self.sicher(QWEN4, lambda: "jemand fragt etwas" if self.mess_halt else "")
                try:
                    if self._passt_nicht(self.ordner / "llama.log"):
                        return   # gerade zu wenig Platz auf der Karte, das ergäbe falsche Werte
                    self._mess_lauf()   # erst danach liegen die oft gebrauchten Teile auf der Karte
                    w = sorted(self._mess_lauf() for _ in range(2))
                finally:
                    self.fertig()
                if self.mess_halt or self.h.grund or self.h.gpu_grund:
                    return   # nebenbei lief etwas anderes: der Wert zählt nicht
                self.merken(anteil={"key": self._mess_schluessel(), "tempo": {**self.anteil_tempo(), a: round(sum(w) / 2, 1)}, "t": int(time.time())})
                self.mess_n = 0
            self.misst = ""
            self.h.log(f"Qwen 4 Tempo je Prozessor-Anteil: {self.anteil_tempo()}, benutzt wird {self.anteil()}")
        except Exception as e:  # noqa: BLE001 - nächster Versuch später
            self.h.log(f"Qwen 4 Messung unterbrochen: {str(e)[:120]}")
        finally:
            self.misst = ""   # läuft noch der Probe-Wert, startet pflege() neu

    def argumente(self, name: str) -> list:
        # Die Bild-Datei liegt mit auf der Grafikkarte: entsprechend mehr Platz frei lassen. Auf kleinen Karten rechnet die CPU die Bilder.
        if name == SCHNELL:
            return ["-m", str(self.dateien(name)[0]), "--alias", name, "--host", "127.0.0.1", "--port", str(TURBO_PORT), "-c", str(self.ctx_von(name)), "-np", "2",
                    "--kv-unified", "--gpu-layers", "all", "-t", str(max(2, self.h.threads)), "--no-ui", "--sleep-idle-seconds", "1800",
                    "--cache-ram", "2048", "--ctx-checkpoints", "8"]
        klein = self.klein()
        auge = ["--mmproj", str(self.auge), *(["--no-mmproj-offload"] if klein else [])] if self.bild_da() else []
        stelle = 2 if self.mehr_frei else self.eng   # war der Grafikspeicher einmal voll, geht Reserve vor Tempo
        frei = (_KLEIN_FREI[stelle] if klein else 2560 if auge else 1536) + self.mehr_frei
        # Greift --moe-cache-fit, wählt es die Lesegröße selbst. Sonst liest 1024 schneller als die Vorgabe 512 (212 statt 150 Token/s).
        # Größere Karten sind nicht gemessen und bleiben bei der Vorgabe.
        lesen = ["--ubatch-size", "1024"] if klein and stelle == 2 else []
        helfen = ["--moe-cache-cpu-share", a] if (a := self.anteil()) != "0" and not (klein and stelle == 2) else []
        return [*auge, *lesen, *helfen, "-m", str(self.dateien(name)[0]), "--alias", name, "--host", "127.0.0.1", "--port", str(TURBO_PORT), "-c", str(self.ctx), "-np", "2",
                "--kv-unified", "--moe-cache-fit", "--fit-target", str(frei), "-t", str(max(2, self.h.threads)), "--no-ui", "--sleep-idle-seconds", "1800",
                "--cache-ram", "2048", "--ctx-checkpoints", "8"]   # Merkspeicher für alte Gespräche: höchstens 2 GB (Vorgabe wären 8)

    @staticmethod
    def _passt_nicht(log: Path) -> bool:
        """Hat --moe-cache-fit aufgegeben? Dann rechnet Qwen 4 ein Drittel langsamer."""
        try:
            return "nothing is changed" in log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False

    def sicher(self, name: str, abbruch=lambda: "") -> None:
        """Sorgt dafür, dass dieses Modell läuft (startet oder wechselt, dauert dann bis zu ein paar Minuten)."""
        import httpx  # noqa: PLC0415
        t0 = time.time()
        while True:
            with self.lk:
                if self.laeuft() and self.geladen == name:
                    self.aktiv += 1
                    return
                if not self.laedt and not (self.laeuft() and self.aktiv):
                    self.laedt = name
                    break
            if abbruch() or time.time() - t0 > 300:
                raise Abbruch(abbruch() or "Modell ist belegt")
            time.sleep(0.3)
        try:
            self.stopp()
            if self.eng and time.time() - self.eng_t > 6 * 3600:   # vielleicht ist inzwischen mehr Platz auf der Karte
                self.eng = 0
            log, arg = self.ordner / "llama.log", self.argumente(name)
            probe = name != SCHNELL and self.klein() and not self.mehr_frei and self.eng < len(_KLEIN_FREI) - 1
            try:
                log.write_bytes(b"")   # sonst liest _passt_nicht noch die Meldung vom letzten Start
            except OSError:
                probe = False
            self.sieht = "--mmproj" in arg
            self.mit_anteil = self.anteil()
            self.p = _start([sys.executable, "-I", os.path.abspath(__file__), "--kind", str(self.exe), *arg], sanft=True,
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env={**_llama_umgebung(), "LLAMA_API_KEY": self.key, "JARVIS_KIND_LOG": str(log)})
            p, t0 = self.p, time.time()
            with httpx.Client(timeout=3, trust_env=False) as c:
                while True:
                    if p.poll() is not None:
                        if self.p is not p:   # wurde absichtlich beendet (Spiel gestartet …)
                            raise Abbruch(self.h.grund or "deine Programme gehen vor")
                        z = [x for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()][-3:] if log.exists() else []
                        if self._programm_zurueck(" | ".join(z)):
                            self.laedt = ""
                            return self.sicher(name, abbruch)
                        if name == SCHNELL:   # passt gerade nicht auf die Karte: einen Tag lang macht Qwen 4 wieder alles
                            self.merken(schnell_fehler=int(time.time()))
                            self.h.log("Das kleine Modell startet nicht: " + " | ".join(z)[:200])
                            raise Abbruch("das kleine Modell startet nicht")
                        if self.sieht:   # mit Bild-Datei geht es auf dieser Karte nicht: beim nächsten Mal ohne, Bilder macht dann der Server
                            self.merken(bild_fehler=int(time.time()))
                            self.h.log("Qwen 4 startet mit der Bild-Datei nicht, ab jetzt ohne")
                            self.laedt = ""
                            return self.sicher(name, abbruch)
                        self.pause = time.time() + 1800
                        self.fehler = ("llama.cpp startet nicht: " + " | ".join(z))[:300]
                        self.h.log(self.fehler)
                        raise RuntimeError(self.fehler)
                    try:
                        self.pids = {x.pid for x in self.h.ps.Process(p.pid).children(recursive=True)}
                    except self.h.ps.Error:
                        pass
                    if probe and self._passt_nicht(log):   # gleich mit der nächsten Reserve starten, nicht erst fertig laden
                        self.eng, self.eng_t, self.laedt = self.eng + 1, time.time(), ""
                        return self.sicher(name, abbruch)
                    try:
                        if c.get(self.url + "/health").status_code == 200 and not (probe and self._passt_nicht(log)):
                            break
                    except httpx.HTTPError:
                        pass
                    if time.time() - t0 > 420:
                        self.stopp()
                        self.pause, self.fehler = time.time() + 1800, "Qwen 4 lädt zu lange"
                        raise RuntimeError(self.fehler)
                    time.sleep(0.4)
            with self.lk:
                if self.p is not p:
                    raise Abbruch(self.h.grund or "deine Programme gehen vor")
                self.geladen, self.fehler, self.zuletzt = name, "", time.time()
                self.aktiv += 1
            if self.merken().get("programm_alt"):   # die neue Version läuft wirklich: alte weg
                self.merken(programm_alt="")
                shutil.rmtree(self.ordner / "programm.alt", ignore_errors=True)
            self.h.weck.set()
        finally:
            self.laedt = ""

    def fertig(self) -> None:
        with self.lk:
            self.aktiv, self.zuletzt = max(0, self.aktiv - 1), time.time()

    def stopp(self) -> None:
        with self.lk:
            p, self.p, self.geladen, self.pids = self.p, None, "", set()
        if not p:
            return
        self.gestoppt = time.time()
        _beenden(self.h.ps, p)

    def pflege(self) -> None:
        """Einmal je Minute: abgebrochene Einrichtung fortsetzen, Modell bereithalten, nach „ohne Filter“ zurückwechseln."""
        h = self.h
        if not h.einst["an"] or h.setup["laeuft"] or self.misst:
            return
        if self.merken().get("soll") and QWEN4 not in self.da() and self.versuche < 3 and time.time() - self.versuch_t > 1800:
            h.einrichten("turbo")
            return
        if QWEN4 in self.da() and not self.auge.exists() and not self.aktiv and self.versuche < 3 and time.time() - self.versuch_t > 1800 \
                and h.ps.disk_usage(str(self.ordner)).free > 6e9:   # vor dem 26.12. eingerichtet: die Bild-Datei fehlt noch (600 MB)
            h.einrichten("turbo")
            return
        if QWEN4 in self.da() and not self.aktiv and self.programm() != self.soll()["version"] and self.versuche < 3 and time.time() - self.versuch_t > 1800 \
                and h.ps.disk_usage(str(self.ordner)).free > 6e9:   # neuere llama.cpp-Version (mit Jarvis oder vom Fenster Updates)
            h.einrichten("turbo")
            return
        if self.schnell_an() and QWEN4 in self.da() and SCHNELL not in self.da() and (SCHNELL, self.merken().get("stufe")) in _GGUF and not self.aktiv and self.versuche < 3 \
                and time.time() - self.versuch_t > 1800 and h.ps.disk_usage(str(self.ordner)).free > 8e9:   # vor dem 30.12. eingerichtet: 2,7 GB nachladen
            h.einrichten("turbo")
            return
        if self._mess_faellig():
            self.misst = _ANTEILE[0]
            threading.Thread(target=self.anteil_messen, daemon=True, name="turbo-messen").start()
            return
        if self.laeuft() and not self.laedt and not self.aktiv and self.geladen != SCHNELL and self.mit_anteil != self.anteil() and time.time() - self.zuletzt > 60:
            self.stopp()   # wurde mit einem anderen Anteil gestartet
            return
        ziel = self.zuerst()
        zurueck = self.laeuft() and self.geladen != ziel and not self.aktiv and time.time() - self.zuletzt > (300 if ziel == SCHNELL else 600)
        neu = not self.laeuft() and time.time() - self.gestoppt > 120
        if (zurueck or neu) and not self.laedt and ziel in self.nutzbar():
            def tun():
                try:
                    self.sicher(ziel)
                    self.fertig()
                except Exception:  # noqa: BLE001 - steht in self.fehler
                    pass
            threading.Thread(target=tun, daemon=True).start()

    def frage(self, body: dict, j: dict, zu: dict):
        """Eine Chat-Frage, liefert Zeilen wie Ollama."""
        import httpx  # noqa: PLC0415
        name = body["model"]
        self.mess_halt = True   # eine Messung macht sofort Platz
        self.sicher(name, lambda: j.get("abbruch") or "")
        try:
            with httpx.Client(timeout=httpx.Timeout(10, read=600), trust_env=False, headers={"Authorization": f"Bearer {self.key}"}) as o, \
                    o.stream("POST", self.url + "/v1/chat/completions", json=llama_anfrage(body)) as r:
                zu["r"] = r
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.read().decode('utf-8', 'replace')[:200]}")
                yield from llama_zeilen(r.iter_lines(), name)
        finally:
            self.fertig()

    def status(self) -> dict:
        q, grund = self.stufe()
        da = self.da()
        return {"programm": self.merken().get("programm") or "", "programm_fehler": self.merken().get("programm_fehler") or {}, "passt": bool(q), "grund": grund, "stufe": self.merken().get("stufe") or q, "da": da, "modelle": self.nutzbar(), "geladen": self.geladen, "anteil": {"wert": self.anteil(), "tempo": self.anteil_tempo()},
                "laedt": self.laedt, "fehler": self.fehler, "bild": self.bild_da() and (self.sieht or not self.laeuft() or self.geladen == SCHNELL), "ohne_filter": self.merken().get("ohne_filter", "") if QWEN4_FREI not in da else ""}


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
        self.turbo = Turbo(self)
        self.schutz = Schutz(psutil, self.art)
        self.wuchs, self.hud_wuchs = Wuchs(4.0), Wuchs(3.0)
        self.neustart = None       # vom HUD gesetzt: startet das Jarvis-Programm auf diesem Gerät neu
        self.geheilt: list = []    # was Jarvis selbst behoben hat: [Zeit, Text]
        self.spiel, self._spiel_n = "", 0
        self.spiel_pid, self.spiel_vorne = 0, 0.0   # Prozess des Spiels, wann es zuletzt vorne war
        self.arbeiter_t = 0.0
        self._nvml = None
        self.mess = {"cpu": 0.0, "ich": 0.0, "gpu": None, "gpu_ich": 0.0, "gpu_fremd": 0.0, "vram": 0.0}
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
            self.turbo.stopp()
            if self.arbeiter:
                self.arbeiter.ende()
                self.arbeiter = None
        elif self.grund == "Ausgeschaltet":
            self.grund = ""
        self.weck.set()

    @property
    def threads(self) -> int:
        anteil = self.einst["anteil"]
        if self.schutz.gemessen and self.schutz.grad["cpu"] is None:   # Temperatur nicht lesbar: nie mehr als die halbe CPU
            anteil = min(50, anteil)
        return max(1, int(self.kerne * anteil / 100))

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
        return p | self.turbo.pids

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
        if jetzt - self.schutz.t >= 3:
            self.schutz.t = jetzt
            if self.gpus:
                self._gpu_messen(pids)
                self._spiel_suchen(pids)
            self._temperatur()

    def _temperatur(self) -> None:
        self.schutz.cpu_messen(self._pdh.cpu_grad() if self._pdh else None)
        if not self.gpus:
            return
        grad = grenze = None
        if self._nvml is None and any(g["hersteller"] == "NVIDIA" for g in self.gpus):
            try:
                self._nvml = _Nvml()
            except Exception:  # noqa: BLE001 - kein NVIDIA-Treiber
                self._nvml = False
        if self._nvml:
            d = self._nvml.lesen()
            grad, grenze, m = d["grad"], d["grenze"], self.mess
            if d["last"] is not None:   # der Treiber weiß es am genauesten
                m["gpu"] = max(m["gpu"] or 0.0, d["last"])
                m["vram"] = max(m["vram"], d["vram"] or 0.0)
        elif not WIN:
            for f in Path("/sys/class/drm").glob("card[0-9]*/device/hwmon/hwmon*/temp*_input"):
                try:
                    grad = max(grad or 0.0, int(f.read_text()) / 1000)
                except (OSError, ValueError):
                    continue
        self.schutz.setzen("gpu", grad, grenze)

    def _spiel_suchen(self, pids: set) -> None:
        """Spiel oder 3D-Programm, auch im Fenster (Minecraft, Blender): braucht Grafikspeicher und zeichnet in 3D."""
        name = ""
        for pid, (last, mb) in (self._pdh.je_pid if self._pdh else {}).items():
            # Rechnet Jarvis gerade, bekommt das Spiel weniger ab: Einmal erkannt, reicht schon wenig Last
            if pid in pids or mb < SPIEL_VRAM or last < (0.3 if self.spiel else SPIEL_3D):
                continue
            try:
                n = re.sub(r"\.exe$", "", self.ps.Process(pid).name(), flags=re.I)
            except self.ps.Error:
                continue
            if not _ALLTAG.match(n):
                name = "Minecraft/Java" if n.lower() == "javaw" else n
                if pid != self.spiel_pid:   # neu: gilt erst einmal als gespielt
                    self.spiel_pid, self.spiel_vorne = pid, time.time()
                break
        self._spiel_n = min(10, self._spiel_n + 1) if name else 0 if self._spiel_n < 2 else self._spiel_n - 3   # Ladebildschirm: nicht gleich wieder loslegen
        if self._spiel_n >= 2:
            self.spiel = name or self.spiel
        elif self._spiel_n <= 0:
            self.spiel, self.spiel_pid = "", 0

    def spielt(self) -> bool:
        """Wird das Spiel gerade gespielt? Liegt es länger im Hintergrund, darf Jarvis rechnen. Nicht feststellbar zählt als gespielt."""
        if not self.spiel:
            return False
        v = vordergrund()
        if v is None or v == self.spiel_pid:
            self.spiel_vorne = time.time()
        return time.time() - self.spiel_vorne < SPIEL_WEG_S

    def _gpu_messen(self, pids: set) -> None:
        m = self.mess
        try:
            if WIN:
                if self._pdh is None:
                    self._pdh = _Pdh()
                m["gpu"], m["gpu_ich"], m["vram"] = self._pdh.lesen(pids)
                # Aus derselben Quelle rechnen: Der Treiberwert unten zählt mehr mit (Kopieren), der Rest sähe sonst wie ein fremdes Programm aus
                m["gpu_fremd"] = self._pdh.fremd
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
            m["gpu_ich"] = g if self.turbo.laedt or any(j["art"] == "ki" for j in list(self.jobs.values())) else 0.0
            m["gpu_fremd"] = max(0.0, m["gpu"] - m["gpu_ich"])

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
        if self.spielt():
            return f"{self.spiel} läuft (Spiel oder 3D-Programm)", True
        if g := self.schutz.grund(self.turbo.laeuft() and self.turbo.aktiv > 0 or any(j["art"] == "ki" for j in list(self.jobs.values()))):
            return g, True
        vm = self.ps.virtual_memory()
        frei, (knapp, gross) = vm.available / 1024**3, ram_grenzen(vm.total / 1024**3, self.art)
        if self.turbo.laeuft() and frei < gross and not self.turbo.karte().get("vram_gb", 0) >= 26:   # erst das große Modell weg, dann reicht es meist wieder
            self.turbo.stopp()
        elif frei < knapp:
            return "Arbeitsspeicher ist knapp", True
        fremd = self.mess["cpu"] - self.mess["ich"]
        if fremd > (BUSY_AUS if self.grund.startswith("Deine Programme") else BUSY_AN):
            return "Deine Programme brauchen den Rechner", False
        return "", False

    def _wache(self) -> None:
        belegt = gpu_belegt = voll = 0
        voll_t = 0.0   # wann der Grafikspeicher zuletzt fast voll war
        gpu_t = 0.0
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
                        self._abbrechen(g, alle=sofort or belegt >= 20)   # auch eine Antwort, auf die du wartest, bremst dich höchstens 20 s
                        self._modell_raus()
                        if sofort and (self.turbo.laeuft() or self.turbo.laedt):   # Spiel, Akku, aus: Grafikspeicher sofort frei
                            self.turbo.stopp()
                elif self.grund:
                    self.frei_seit = self.frei_seit or time.time()
                    if time.time() - self.frei_seit >= (BUSY_RUHE if belegt else 1.0):
                        self.grund, belegt = "", 0
                        self.weck.set()
                else:
                    belegt = 0
                m = self.mess
                klein = self.turbo.klein()
                gpu_neu, gpu_t = self.schutz.t != gpu_t, self.schutz.t
                if gpu_neu:   # nur neue Messwerte zählen (alle 3 Sekunden): eine kurze Spitze im Browser beendet Qwen 4 nicht
                    gpu_belegt = gpu_belegt + 1 if m["gpu"] is not None and m["gpu_fremd"] > 50 else 0
                # Grafikspeicher fast voll: Windows lagert dann in den Arbeitsspeicher aus, und alles ruckelt
                k = self.turbo.karte().get("vram_gb", 0)
                voll = voll + 1 if self.turbo.laeuft() and not self.turbo.laedt and k and m["vram"] > k * 0.95 else 0
                if voll >= 10:
                    voll = 0
                    # Auf kleinen Karten füllt schon ein einzelnes Bild den Speicher: beim ersten Mal nur leeren, erst beim zweiten Mal langsamer rechnen
                    nur_leeren = klein and time.time() - voll_t > 6 * 3600
                    voll_t = time.time()
                    self.turbo.mehr_frei = self.turbo.mehr_frei if nur_leeren else min(2048, self.turbo.mehr_frei + 512)
                    self.turbo.pause = time.time() + (60 if nur_leeren else 600)
                    self._abbrechen("Grafikspeicher ist voll", alle=True, nur="ki")
                    self.turbo.stopp()
                    self._heilen("Grafikspeicher war fast voll: Qwen 4 beendet, startet in " + ("1 Minute neu" if nur_leeren else "10 Minuten mit mehr Reserve"))
                if klein and self.aktiv_da() and any(j["art"] == "ki" and not j.get("live") for j in list(self.jobs.values())):
                    self._abbrechen("du bist am PC", nur="ki")
                self.gpu_grund = "Grafikkarte wird gerade gebraucht" if gpu_belegt >= 3 else ""
                if gpu_belegt == 3 and gpu_neu:
                    self._abbrechen(self.gpu_grund, nur="ki")
                    self._modell_raus()
                    self.turbo.stopp()
            except Exception as exc:  # noqa: BLE001
                self.log(f"Cluster-Wache: {type(exc).__name__}: {exc}")
            self.halt.wait(1.0)

    def aktiv_da(self) -> bool:
        """Sitzt gerade jemand am Gerät? Nicht feststellbar zählt als ja."""
        u = untaetig()
        return u is None or u < UNTAETIG_S

    def _heilen(self, text: str) -> None:
        self.geheilt = [*self.geheilt[-9:], [int(time.time()), text]]
        self.log(f"Cluster: {text}")

    def _speicher_pflege(self) -> None:
        """Einmal je Minute: Übriggebliebenes beenden, Unbenutztes freigeben, wachsenden Verbrauch beheben."""
        if weg := aufraeumen(self.ps, self.daten):
            self._heilen(f"{len(weg)} übrig gebliebene KI-Prozesse beendet, Speicher ist wieder frei" if len(weg) > 1 else "Übrig gebliebenen KI-Prozess beendet, Speicher ist wieder frei")
        with self.jl:   # Whisper hält sein Modell im Speicher: nach 10 Minuten ohne Arbeit weg damit
            if self.arbeiter and time.time() - self.arbeiter_t > 600 and not any(j["art"] == "abschrift" for j in self.jobs.values()):
                self.arbeiter.ende()
                self.arbeiter = None
        tu = self.turbo
        if tu.laeuft() and tu.pids and not tu.laedt:
            try:
                if self.wuchs.messen(tu.p.pid, sum(eigener_speicher(self.ps, x) for x in tu.pids)) and not tu.aktiv:
                    tu.stopp()   # pflege() startet es nach 2 Minuten frisch
                    self._heilen(f"Qwen 4 brauchte immer mehr Speicher ({self.wuchs.jetzt:.0f} GB): neu gestartet")
            except (self.ps.Error, OSError):
                pass
        if self.hud_wuchs.messen("hud", eigener_speicher(self.ps, os.getpid())):
            import gc  # noqa: PLC0415
            gc.collect()
            if self.neustart and not self.jobs and not self.setup["laeuft"] and (self.art == "pi" or (untaetig() or 0) > 600):   # niemand am PC: unbemerkt neu starten
                self._heilen(f"Jarvis brauchte immer mehr Speicher ({self.hud_wuchs.jetzt:.0f} GB): startet neu")
                self.hud_wuchs.neu("hud")
                self.neustart()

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
                env = {**_llama_umgebung(), "OLLAMA_HOST": f"127.0.0.1:{OLLAMA_PORT}", "OLLAMA_MODELS": str(self.daten / "ollama" / "modelle"),
                       "OLLAMA_KEEP_ALIVE": "5m", "OLLAMA_NUM_PARALLEL": "2", "OLLAMA_MAX_LOADED_MODELS": "2",
                       "OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0"}   # halber Platzbedarf für den Gesprächstext auf der Grafikkarte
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
            _beenden(self.ps, p)

    # ---- Einrichten (nur auf Knopfdruck oder per Sprache) ----
    def einrichten(self, was: str = "alles") -> str:
        if self.setup["laeuft"]:
            return "Die Einrichtung läuft schon."
        self.setup = {"laeuft": True, "schritt": "Wird vorbereitet", "p": 0, "fehler": "", "fertig": False}
        threading.Thread(target=self._einrichten, args=(was,), daemon=True).start()
        return "Die Einrichtung läuft im Hintergrund."

    def _schritt(self, text: str, p: float = 0) -> None:
        self.setup.update(schritt=text, p=round(p))
        self.weck.set()

    def _einrichten(self, was: str = "alles") -> None:
        try:
            if was == "turbo":
                self.turbo.einrichten()
            elif self.art == "pi" or platform.machine().lower() in ("aarch64", "arm64", "armv7l"):
                self._schritt("Texterkennung (tesseract) wird installiert")
                if not shutil.which("tesseract"):
                    _run(["sudo", "-n", "apt-get", "install", "-y", "tesseract-ocr", "tesseract-ocr-deu"], 900)
                if not shutil.which("tesseract"):
                    raise RuntimeError("Texterkennung ließ sich nicht installieren (sudo apt install tesseract-ocr tesseract-ocr-deu)")
            else:
                self._einrichten_ki()
                if self.turbo.stufe()[0]:
                    self.turbo.einrichten()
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
        plan, passt_nicht, turbo = [], [], bool(self.turbo.stufe()[0])
        for m in self.wunsch.get("modelle") or []:
            if turbo and m["name"] in (QWEN4, QWEN4_FREI, *self.turbo.da()):   # läuft hier in llama.cpp, nicht doppelt laden
                continue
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

    def _laden(self, c, url: str, teil: Path, summe: str, text: str) -> None:
        """Große Datei laden (geht nach Abbruch an der gleichen Stelle weiter) und die Prüfsumme prüfen."""
        import httpx  # noqa: PLC0415
        for versuch in range(8):
            da = teil.stat().st_size if teil.exists() else 0
            try:
                with c.stream("GET", url, headers={"Range": f"bytes={da}-"} if da else {}) as r:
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
                            if self.halt.is_set():
                                raise RuntimeError("Jarvis wird beendet, der Download geht beim nächsten Start weiter.")
                            if time.time() - t > 1:
                                t = time.time()
                                self._schritt(f"{text} ({da / 1e9:.1f} von {alles / 1e9:.1f} GB)", 100 * da / max(1, alles))
                break
            except httpx.TransportError:
                if versuch == 7:
                    raise RuntimeError("Download abgebrochen. Nochmal einrichten, dann geht es dort weiter.") from None
                self.halt.wait(3 * (versuch + 1))
        self._schritt(f"{text}: wird geprüft", 100)
        h = hashlib.sha256()
        with open(teil, "rb") as f:
            while b := f.read(1 << 22):
                h.update(b)
        if h.hexdigest() != summe:
            teil.unlink(missing_ok=True)
            raise RuntimeError("Der Download war beschädigt (Prüfsumme falsch). Bitte nochmal einrichten.")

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
                self._laden(c, basis + n, teil, summen[n], "KI-Programm wird geladen")
                self._schritt("KI-Programm wird entpackt", 100)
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
        self.turbo.stopp()
        for o in (self.daten / "ollama", self.daten / "llama", self.ordner):
            for _ in range(10):   # Windows gibt Dateien eines gerade beendeten Programms erst kurz danach frei
                shutil.rmtree(o, ignore_errors=True)
                if not o.exists():
                    break
                time.sleep(0.5)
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
        if self.turbo.klein() and self.aktiv_da():   # kleine Karte und du bist am PC: nur Antworten, auf die du wartest, eine nach der anderen
            return {"ki": max(0, 1 - ki) if (self.ki_url or self.turbo.nutzbar()) and not self.gpu_grund else 0, "cpu": max(0, max(1, self.threads // 2) - cpu),
                    "nur_live": True}
        gpu = bool(self.gpus) and (self.ki_gpu > 0.5 or self.gpus[0]["hersteller"] != "Intel")
        # Qwen 4 liegt meist nur teilweise auf der Karte: höchstens 2 gleichzeitig, sonst wird jede Antwort zu langsam
        return {"ki": max(0, (2 if self.turbo.nutzbar() else 3 if gpu else 1) - ki) if (self.ki_url or self.turbo.nutzbar()) and not self.gpu_grund else 0, "cpu": max(0, max(1, self.threads // 2) - cpu)}

    def status(self) -> dict:
        m, vm = self.mess, self.ps.virtual_memory()
        try:
            du = self.ps.disk_usage(os.environ.get("SystemDrive", "C:") + "\\" if WIN else "/")
        except OSError:
            du = None
        tu = self.turbo.status()
        zustand = "aus" if not self.einst["an"] else "platz" if self.grund else "rechnet" if self.jobs else "bereit"
        return {"id": self.id, "name": self.host, "art": self.art, "os": f"{platform.system()} {platform.release()}", "zustand": zustand,
                "grund": self.grund or (self.gpu_grund if self.ki_url else ""), "an": self.einst["an"], "anteil": self.einst["anteil"], "ts": self.einst["ts"],
                "cpu": round(m["cpu"], 1), "cpu_jarvis": round(m["ich"], 1), "kerne": self.kerne, "threads": self.threads,
                "ram_gb": round(vm.total / 1024**3, 1), "ram_belegt_gb": round((vm.total - vm.available) / 1024**3, 1),
                "disk_gb": round(du.total / 1024**3) if du else 0, "disk_belegt_gb": round(du.used / 1024**3) if du else 0,
                "gpus": self.gpus, "gpu": None if m["gpu"] is None else round(m["gpu"], 1), "gpu_jarvis": round(m["gpu_ich"], 1),
                "vram_gb": round(sum(g["vram_gb"] for g in self.gpus), 1), "vram_belegt_gb": round(m["vram"], 1),
                "ki": bool(self.ki_url or tu["modelle"]), "ki_eigen": self.ollama_exe.exists() or bool(tu["da"]), "ki_gpu": round(self.ki_gpu, 2),
                "modelle": {**self.modelle, **{n: "llama.cpp" for n in tu["modelle"]}}, "turbo": tu,
                "ocr": bool(shutil.which("tesseract")), "whisper": self.whisper, "setup": self.setup, "schutz": self.schutz.status(), "geheilt": self.geheilt[-3:],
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
                    self.turbo.pflege()
                    self._speicher_pflege()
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
                if (n := llama_gueltig(d.get("llama"))) != self.turbo.neuer:
                    self.turbo.neuer, self.turbo.versuche, self.turbo.versuch_t = n, 0, 0.0
                e = d.get("einst") or {}
                if int(e.get("ts") or 0) > self.einst["ts"]:
                    self.setzen(e.get("an"), e.get("anteil"), int(e["ts"]))
                if d.get("befehl") in ("einrichten", "turbo"):
                    self.einrichten("turbo" if d["befehl"] == "turbo" else "alles")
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
        turbo = pfad == "/api/chat" and body.get("model") in self.turbo.nutzbar()
        if not turbo and (pfad not in ("/api/chat", "/api/embed") or modell_name(body.get("model")) not in self.modelle or not self.ki_url):
            raise Abbruch("Modell fehlt hier")
        if turbo and int((body.get("options") or {}).get("num_ctx") or 0) > self.turbo.ctx_von(body["model"]):
            raise Abbruch("zu lang für dieses Gerät")
        if turbo and not self.turbo.bild_da() and any(m.get("images") for m in body.get("messages") or []):
            raise Abbruch("Bilder macht hier ein anderes Modell")
        # Für Hintergrund-Arbeit nicht umladen, außer vom kleinen Modell auf Qwen 4, wenn länger niemand etwas gefragt hat
        if turbo and not j.get("live") and self.turbo.geladen not in ("", body["model"]) and not (
                {self.turbo.geladen, body["model"]} == {QWEN4, SCHNELL} and time.time() - self.turbo.zuletzt > 300):
            raise Abbruch("gerade ist die andere Fassung geladen")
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
                if turbo:
                    for z in self.turbo.frage(body, j, zu):
                        if j.get("abbruch"):
                            return
                        teile.append(z)
                    return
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
        if not turbo:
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
        j["t0"] = self.arbeiter_t = time.time()
        with self.jl:
            if not self.arbeiter or not self.arbeiter.lebt() or self.arbeiter.threads != self.threads:
                if self.arbeiter:
                    self.arbeiter.ende()
                self.arbeiter = Arbeiter(self.ordner, self.threads)
            a = self.arbeiter
        r = self._nebenher(j, melden, lambda: a.auftrag({"art": "abschrift", "modell": j["modell"], "sprache": j.get("sprache")}, pcm))
        self.arbeiter_t = time.time()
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
        self.turbo.stopp()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--arbeiter"]:
        _arbeiter_main(sys.argv[2], int(sys.argv[3]))
    elif sys.argv[1:2] == ["--ollama"]:
        _ollama_main(sys.argv[2])
    elif sys.argv[1:2] == ["--kind"]:
        _kind_main(sys.argv[2:])
