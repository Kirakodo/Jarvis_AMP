"""CLI-Anything für Jarvis: Programme wie LibreOffice, GIMP oder Blender per Befehl steuern (läuft auf Server und PC).

Katalog und Steuerungen kommen von CLI-Anything (HKUDS, Apache-2.0, https://github.com/HKUDS/CLI-Anything, Seite clianything.cc).
Jarvis nutzt den Katalog direkt und installiert selbst, statt über das Paket cli-anything-hub:
  - jede Steuerung in eine eigene Umgebung (Entfernen = Ordner weg, nichts vermischt sich mit Jarvis),
  - nur pip-/npm-Pakete mit geprüftem Namen, nie Installations-Skripte aus dem Netz („curl … | bash“),
  - keine Nutzungsstatistik an den Anbieter,
  - die Steuerungen sehen weder Jarvis' Zugangsdaten noch Jarvis' Ordner.

Nur Standardbibliothek. Der HUD-Dienst lädt diese Datei; Rückfragen, KI und Oberfläche liegen in hud_server.py.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from pathlib import Path

NT = os.name == "nt"
QUELLEN = ("https://raw.githubusercontent.com/HKUDS/CLI-Anything/main/", "https://hkuds.github.io/CLI-Anything/")
KATALOG_ALTER = 24 * 3600
MAX_AUSGABE = 60_000
MAX_DATEI = 8 * 1024 * 1024
_NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,60}$")
_PIP = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}(?:\[[A-Za-z0-9_,.-]+\])?(?:==[A-Za-z0-9_.+-]+)?$")
_GIT = re.compile(r"^git\+https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:@([\w./-]+))?(?:#subdirectory=([\w./-]+))?$")
_NPM = re.compile(r"^(?:@[a-z0-9][\w.-]*/)?[a-z0-9][\w.-]*(?:@[\w.^~-]+)?$")
_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{2,60}$")
_ENV_NIE = re.compile(r"^(?:PATH|HOME|SHELL|IFS|ENV|LD_.*|DYLD_.*|PYTHON.*|NODE_.*|NPM_.*|UV_.*|PIP_.*|GIT_.*|BASH.*|JARVIS_.*|OPENJARVIS_.*|SYSTEMROOT|COMSPEC|PATHEXT)$")
_ENV_DURCH = ("PATH", "LANG", "LC_ALL", "TZ", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "PROGRAMFILES",
              "PROGRAMFILES(X86)", "PROGRAMDATA", "COMMONPROGRAMFILES", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "DISPLAY", "XAUTHORITY",
              "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
              "https_proxy", "http_proxy", "no_proxy")
_ENV_PC = ("USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME", "APPDATA", "LOCALAPPDATA", "USERNAME", "USER", "XDG_CONFIG_HOME", "XDG_DATA_HOME")

# Welches echte Programm braucht die Steuerung? befehle: im Suchpfad, win: übliche Orte unter Windows, apt/winget: Paketnamen
PROGRAMME: dict[str, dict] = {
    "libreoffice": {"n": "LibreOffice", "befehle": ["libreoffice", "soffice"], "win": ["LibreOffice/program/soffice.exe"], "apt": "libreoffice", "winget": "TheDocumentFoundation.LibreOffice"},
    "gimp": {"n": "GIMP", "befehle": ["gimp", "gimp-console"], "win": ["GIMP */bin/gimp-console*.exe", "GIMP */bin/gimp-*.exe"], "apt": "gimp", "winget": "GIMP.GIMP.3"},
    "blender": {"n": "Blender", "befehle": ["blender"], "win": ["Blender Foundation/Blender */blender.exe"], "apt": "blender", "winget": "BlenderFoundation.Blender"},
    "inkscape": {"n": "Inkscape", "befehle": ["inkscape"], "win": ["Inkscape/bin/inkscape.exe"], "apt": "inkscape", "winget": "Inkscape.Inkscape"},
    "sox": {"n": "SoX", "befehle": ["sox"], "win": ["sox-*/sox.exe"], "apt": "sox libsox-fmt-all", "winget": "ChrisBagwell.SoX"},
    "melt": {"n": "MLT (melt)", "befehle": ["melt", "melt-7"], "win": ["Shotcut/melt.exe", "kdenlive/bin/melt.exe"], "apt": "melt", "winget": "Meltytech.Shotcut"},
    "ffmpeg": {"n": "FFmpeg", "befehle": ["ffmpeg"], "win": [], "apt": "ffmpeg", "winget": "Gyan.FFmpeg"},
    "krita": {"n": "Krita", "befehle": ["krita"], "win": ["Krita (x64)/bin/krita.exe"], "apt": "krita", "winget": "KDE.Krita"},
    "calibre": {"n": "Calibre", "befehle": ["calibredb"], "win": ["Calibre2/calibredb.exe"], "apt": "calibre", "winget": "calibre.calibre"},
    "freecad": {"n": "FreeCAD", "befehle": ["freecadcmd", "FreeCADCmd", "freecad"], "win": ["FreeCAD */bin/FreeCADCmd.exe"], "apt": "freecad", "winget": "FreeCAD.FreeCAD"},
    "musescore": {"n": "MuseScore", "befehle": ["mscore", "musescore", "MuseScore4"], "win": ["MuseScore 4/bin/MuseScore4.exe"], "apt": "musescore3", "winget": "Musescore.Musescore"},
    "qgis": {"n": "QGIS", "befehle": ["qgis_process"], "win": ["QGIS */bin/qgis_process*.bat"], "apt": "qgis", "winget": "OSGeo.QGIS"},
    "godot": {"n": "Godot", "befehle": ["godot", "godot4"], "win": [], "apt": "", "winget": "GodotEngine.GodotEngine"},
    "drawio": {"n": "draw.io", "befehle": ["drawio", "draw.io"], "win": ["draw.io/draw.io.exe"], "apt": "", "winget": "JGraph.Draw"},
    "obs": {"n": "OBS Studio", "befehle": ["obs"], "win": ["obs-studio/bin/64bit/obs64.exe"], "apt": "obs-studio", "winget": "OBSProject.OBSStudio"},
    "cloudcompare": {"n": "CloudCompare", "befehle": ["CloudCompare", "cloudcompare"], "win": ["CloudCompare/CloudCompare.exe"], "apt": "cloudcompare", "winget": "CloudCompare.CloudCompare"},
    "obsidian": {"n": "Obsidian", "befehle": ["obsidian"], "win": ["Obsidian/Obsidian.exe"], "apt": "", "winget": "Obsidian.Obsidian"},
    "zotero": {"n": "Zotero", "befehle": ["zotero"], "win": ["Zotero/zotero.exe"], "apt": "", "winget": "DigitalScholar.Zotero"},
    "ollama": {"n": "Ollama", "befehle": ["ollama"], "win": ["Programs/Ollama/ollama.exe"], "apt": "", "winget": "Ollama.Ollama"},
    "renderdoc": {"n": "RenderDoc", "befehle": ["renderdoccmd"], "win": ["RenderDoc/renderdoccmd.exe"], "apt": "renderdoc", "winget": "BaldurKarlsson.RenderDoc"},
    "node": {"n": "Node.js", "befehle": ["node"], "win": ["nodejs/node.exe"], "apt": "nodejs npm", "winget": "OpenJS.NodeJS.LTS"},
}
BRAUCHT = {"libreoffice": ["libreoffice"], "gimp": ["gimp"], "blender": ["blender"], "inkscape": ["inkscape"], "audacity": ["sox"], "kdenlive": ["melt"],
           "shotcut": ["melt", "ffmpeg"], "openscreen": ["ffmpeg"], "videocaptioner": ["ffmpeg"], "krita": ["krita"], "calibre": ["calibre"],
           "freecad": ["freecad"], "musescore": ["musescore"], "qgis": ["qgis"], "godot": ["godot"], "drawio": ["drawio"], "obs-studio": ["obs"],
           "cloudcompare": ["cloudcompare"], "obsidian": ["obsidian"], "obsidian-agent-cli": ["obsidian"], "zotero": ["zotero"], "ollama": ["ollama"],
           "renderdoc": ["renderdoc"], "inkstitch": ["inkscape"], "browser": ["node"], "intelwatch": ["node"], "magnific": ["node"]}
NUR_MAC = {"nslogger", "iterm2", "safari", "quietshrink", "palmier"}
NUR_WIN = {"wavetone", "unrealinsights", "ueatelier", "arcgis-pro", "smithue-cli", "sbox", "nsight-graphics", "slay_the_spire_ii"}
# Programme mit Fenster, die offen sein müssen: gehören auf den PC, nicht auf den Server
NUR_PC = {"obs-studio", "zotero", "obsidian", "obsidian-cli", "obsidian-agent-cli", "mubu", "browser", "browser-cdp", "pieces", "cc-switch", "drawio",
          "godot", "live2d", "renderdoc", "web-yu-pri", "seaclip"} | NUR_WIN
# Arbeiten an Dateien im Arbeitsordner: „remove“ meint dort ein Element im Entwurf, das braucht keine Rückfrage
DATEI_ARTEN = {"office", "image", "audio", "video", "3d", "diagrams", "graphics", "music", "design", "science", "scientific", "data-science"}
_W_CODE = re.compile(r"^(?:exec|execute|eval|shell|bash|cmd|powershell|python|script|scripts|run-?script|run-?python|run-?code|script-?fu|macro|repl|console|attach|inject)$")
_W_WEG = re.compile(r"^(?:delete|del|remove|rm|purge|drop|destroy|wipe|erase|reset|clear|truncate|uninstall|kill|stop|shutdown|restart|revoke|disable|ban|"
                    r"send|post|publish|tweet|reply|share|upload|deploy|pay|transfer|buy|order|checkout|invite|start-?stream\w*|start-?record\w*|start|execute-?workflow|trigger)$")


def _http(url: str, timeout: float = 25, limit: int = 6_000_000) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "cli-katalog/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - nur https-Adressen aus QUELLEN/_skill_url
        d = r.read(limit + 1)
    if len(d) > limit:
        raise RuntimeError("Antwort ist zu groß")
    return d


def paket(c: dict) -> dict:
    """Installationsangabe aus dem Katalog in ein geprüftes Paket übersetzen: {"art": pip|npm|dabei|hand, "pakete": [...], "grund"}.
    Alles, was kein schlichtes pip-/npm-Paket ist (Skripte, brew, cargo, go …), wird nie ausgeführt."""
    if c.get("lokal"):
        return {"art": "pip", "pakete": [str(c["lokal"])], "quelle": "eigen"}
    cmd = str(c.get("install_cmd") or "").strip()
    if (c.get("package_manager") or c.get("install_strategy")) == "bundled":
        return {"art": "dabei", "pakete": [], "quelle": "fremd", "grund": "Kommt mit dem Programm selbst mit."}
    hand = {"art": "hand", "pakete": [], "quelle": "fremd", "grund": "Lässt sich nur von Hand installieren: " + (cmd[:160] or "keine Angabe")}
    m = re.match(r"^npm install -g (.+)$", cmd)
    if m:
        ps = m.group(1).split()
        return {"art": "npm", "pakete": ps, "quelle": "fremd"} if ps and all(_NPM.match(p) for p in ps) else hand
    m = re.match(r"^(?:python3? -m )?pip install (\S+)$", cmd) or re.match(r"^uv tool install (\S+)$", cmd)
    if not m:
        return hand
    p = m.group(1)
    g = _GIT.match(p)
    if g:
        wer, repo, stand, ordner = g.groups()
        if ".." in (stand or "") or ".." in (ordner or ""):
            return hand
        # Archiv statt git: git fehlt auf vielen PCs
        url = f"https://github.com/{wer}/{repo}/archive/{stand or 'HEAD'}.zip" + (f"#subdirectory={ordner}" if ordner else "")
        return {"art": "pip", "pakete": [url], "quelle": "offiziell" if wer.lower() == "hkuds" else "fremd", "von": f"{wer}/{repo}"}
    if _PIP.match(p):
        return {"art": "pip", "pakete": [p], "quelle": "fremd", "von": "PyPI: " + p}
    return hand


def passt(c: dict, pc: bool) -> str:
    """Leer = kann hier laufen, sonst der Grund."""
    n = c["name"]
    if n in NUR_MAC:
        return "gibt es nur für den Mac"
    if n in NUR_WIN and not NT:
        return "läuft nur unter Windows"
    if n in NUR_PC and not pc:
        return "braucht ein offenes Programm am PC"
    return ""


def schluessel_namen(c: dict) -> list[str]:
    """Umgebungsvariablen, die die Steuerung laut Katalog braucht (Schlüssel, Token, Pfade)."""
    t = f"{c.get('requires') or ''} {c.get('description') or ''}"
    return [x for x in dict.fromkeys(re.findall(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b", t)) if env_ok(x)][:6]


def env_ok(name: str) -> bool:
    return bool(_ENV_NAME.match(name or "")) and not _ENV_NIE.match(name)


def heikel(c: dict, args: list[str]) -> str:
    """Grund für eine Rückfrage: führt fremden Code aus, oder löscht/versendet etwas in einem Dienst."""
    worte = [str(a).lower() for a in args]
    flags = [w.lstrip("-").split("=")[0] for w in worte if w.startswith("-")]
    haupt = [w for w in worte if not w.startswith("-") and re.fullmatch(r"[a-z][a-z0-9_-]{1,30}", w)]
    teile = haupt[:4]
    if any(_W_CODE.match(w) for w in teile + flags):
        return "führt ein Skript oder einen Befehl aus"
    if str(c.get("category") or "").lower() not in DATEI_ARTEN:
        for w in teile:
            if _W_WEG.match(w) or any(_W_WEG.match(x) for x in re.split(r"[-_]", w)):
                return f"„{w}“ verändert oder verschickt etwas"
    return ""


def _da(p: Path) -> bool:
    """Gibt es den Pfad? Ohne Leserecht (z. B. /root) zählt er als vorhanden, also als gesperrt."""
    try:
        return p.exists()
    except OSError:
        return True


class CliAnything:
    def __init__(self, ordner: Path, *, pc: bool, uv: str = "", node: str = "", log=print, gesperrt: list | None = None):
        self.dir = Path(ordner)
        self.pc, self.uv, self.node, self.log = pc, uv, node, log
        self.gesperrt = [Path(p) for p in (gesperrt or [])]
        self.lk = threading.RLock()
        self.inst_lk = threading.Lock()
        self.jobs: dict[str, dict] = {}

    # ---------------- Katalog ----------------
    def _holen(self, pfad: str, timeout: float = 25) -> bytes:
        letzter = None
        for q in QUELLEN:
            try:
                return _http(q + pfad, timeout)
            except Exception as exc:  # noqa: BLE001
                letzter = exc
        raise RuntimeError(f"Katalog nicht erreichbar: {letzter}")

    def katalog(self, frisch: bool = False) -> dict:
        """{"t", "clis": [...], "ablaeufe": [...], "alt": bool}. Ohne Netz gilt der letzte Stand."""
        f = self.dir / "katalog.json"
        alt = None
        try:
            alt = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if alt and not frisch and time.time() - alt.get("t", 0) < KATALOG_ALTER:
            return alt
        try:
            clis, gesehen = [], set()
            for datei, quelle in (("registry.json", "harness"), ("public_registry.json", "public")):
                for c in json.loads(self._holen(datei)).get("clis") or []:
                    n = str(c.get("name") or "").lower()
                    if not _NAME.match(n) or n in gesehen or not re.fullmatch(r"[\w.-]{1,80}", str(c.get("entry_point") or "")):
                        continue
                    gesehen.add(n)
                    clis.append({**{k: str(c.get(k) or "")[:600] for k in ("display_name", "version", "description", "requires", "homepage", "install_cmd",
                                                                          "entry_point", "skill_md", "category", "package_manager", "install_strategy")},
                                 "name": n, "quelle": quelle})
            if not clis:
                raise RuntimeError("Katalog ist leer")
            abl = []
            for m in json.loads(self._holen("matrix_registry.json")).get("matrices") or []:
                if _NAME.match(str(m.get("name") or "")):
                    abl.append({"name": m["name"], "titel": str(m.get("display_name") or m["name"])[:100], "text": str(m.get("description") or "")[:600],
                                "clis": [str(x) for x in m.get("clis") or []][:40], "skill_md": str(m.get("skill_md") or "")[:200]})
            neu = {"t": time.time(), "clis": clis, "ablaeufe": abl}
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f".katalog-{uuid.uuid4().hex[:6]}")
            tmp.write_text(json.dumps(neu, ensure_ascii=False), encoding="utf-8")
            tmp.replace(f)
            return neu
        except Exception as exc:  # noqa: BLE001
            if alt:
                return {**alt, "alt": True, "fehler": str(exc)[:200]}
            raise

    def _skill_url(self, c: dict) -> str:
        s = str(c.get("skill_md") or "")
        m = re.match(r"^https://github\.com/([\w.-]+/[\w.-]+)/blob/([\w./-]+)$", s)
        if m:
            s = f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}"
        if re.match(r"^https://raw\.githubusercontent\.com/[\w./-]+$", s) and ".." not in s:
            return s
        return QUELLEN[0] + s if re.fullmatch(r"[\w./-]+\.md", s) and ".." not in s else ""

    def ablauf(self, name: str) -> str:
        a = next((x for x in self.katalog()["ablaeufe"] if x["name"] == name), None)
        if not a or not re.fullmatch(r"[\w./-]+\.md", a["skill_md"]) or ".." in a["skill_md"]:
            raise RuntimeError("Diesen Arbeitsablauf kenne ich nicht.")
        return self._holen(a["skill_md"]).decode("utf-8", "replace")

    # ---------------- Installiert ----------------
    def _ort(self, name: str) -> Path:
        if not _NAME.match(name or ""):
            raise RuntimeError("Ungültiger Name")
        return self.dir / "cli" / name

    def installiert(self) -> dict[str, dict]:
        out = {}
        for f in sorted((self.dir / "cli").glob("*/jarvis.json")) if (self.dir / "cli").is_dir() else []:
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                if d.get("start") and Path(d["start"][-1]).exists():
                    out[f.parent.name] = d
            except (OSError, ValueError, TypeError):
                continue
        return out

    def programm(self, pid: str) -> str:
        """Pfad des echten Programms oder leer."""
        p = PROGRAMME.get(pid)
        if not p:
            return ""
        for b in p["befehle"]:
            w = shutil.which(b)
            if w:
                return w
        if pid == "node" and self.node and Path(self.node).exists():
            return self.node
        if NT:
            wurzeln = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
            la = os.environ.get("LOCALAPPDATA")
            if la:
                wurzeln.append(str(Path(la) / "Programs"))
                for b in p["befehle"]:
                    e = Path(la) / "Microsoft" / "WinGet" / "Links" / f"{b}.exe"
                    if e.exists():
                        return str(e)
            for w in [Path(x) for x in wurzeln if x]:
                for muster in p["win"]:
                    treffer = sorted(w.glob(muster))
                    if treffer:
                        return str(treffer[-1])
        return ""

    def fehlend(self, name: str) -> list[str]:
        return [p for p in BRAUCHT.get(name, []) if not self.programm(p)]

    def stand(self) -> dict:
        ja = self.installiert()
        return {"pc": self.pc, "windows": NT, "clis": {n: {k: d.get(k) for k in ("version", "t", "anzeige", "category", "description")} for n, d in ja.items()},
                "programme": {k: bool(self.programm(k)) for k in PROGRAMME}, "winget": bool(NT and shutil.which("winget"))}

    # ---------------- Installieren ----------------
    def _lauf(self, cmd: list[str], timeout: float, env: dict | None = None, cwd: Path | None = None) -> tuple[int, str]:
        kw = {"creationflags": 0x08000000} if NT else {"start_new_session": True}
        with tempfile.TemporaryFile() as out:
            try:
                p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env, cwd=str(cwd) if cwd else None, **kw)
            except OSError as exc:
                return 127, str(exc)
            try:
                p.wait(timeout)
                code = p.returncode
            except subprocess.TimeoutExpired:
                self._beenden(p)
                code = -9
            out.seek(0, 2)
            out.seek(max(0, out.tell() - 40_000))
            return code, out.read().decode("utf-8", "replace") + ("\nZeit abgelaufen" if code == -9 else "")

    @staticmethod
    def _beenden(p: subprocess.Popen) -> None:
        """Mitsamt Unterprozessen beenden (LibreOffice, Blender … laufen sonst weiter)."""
        try:
            if NT:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=0x08000000, timeout=20)
            else:
                os.killpg(p.pid, signal.SIGKILL)
        except (OSError, subprocess.SubprocessError):
            p.kill()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            pass

    def _env(self, name: str, extra: dict | None = None, c: dict | None = None) -> dict:
        """Umgebung ohne Jarvis' Zugangsdaten: nur Bekanntes durchlassen."""
        e = {k: os.environ[k] for k in _ENV_DURCH + (_ENV_PC if self.pc else ()) if k in os.environ}
        if not self.pc:  # Server: eigenes Zuhause je Steuerung
            h = self.dir / "home" / name
            h.mkdir(parents=True, exist_ok=True)
            e["HOME"] = str(h)
            if not e.get("DISPLAY"):
                e.setdefault("QT_QPA_PLATFORM", "offscreen")
        wege = [str(Path(w).parent) for p in BRAUCHT.get(name, []) if (w := self.programm(p))]
        if self.node:
            wege.append(str(Path(self.node).parent))
        e["PATH"] = os.pathsep.join([e.get("PATH", ""), *dict.fromkeys(wege)]).strip(os.pathsep)
        e.update({"NO_COLOR": "1", "CLI_ANYTHING_NO_COLOR": "1", "CLI_HUB_NO_ANALYTICS": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "TERM": "dumb"})
        for k in schluessel_namen(c or {}):  # am PC selbst gesetzte Schlüssel dieser Steuerung
            if self.pc and k in os.environ:
                e[k] = os.environ[k]
        for k, v in (extra or {}).items():
            if env_ok(k):
                e[k] = str(v)
        return e

    def installieren(self, c: dict, melden=lambda t: None) -> dict:
        n = str(c.get("name") or "")
        ziel = self._ort(n)
        grund = passt(c, self.pc)
        if grund:
            raise RuntimeError(f"{c.get('display_name') or n} {grund}.")
        p = paket(c)
        if p["art"] in ("hand", "dabei"):
            raise RuntimeError(p["grund"])
        entry = str(c.get("entry_point") or "")
        if not re.fullmatch(r"[\w.-]{1,80}", entry):
            raise RuntimeError("Der Katalog-Eintrag ist unvollständig.")
        with self.inst_lk:
            neu = not (ziel / "jarvis.json").exists()
            ziel.mkdir(parents=True, exist_ok=True)
            env = self._env(n)
            try:
                start = self._pip(ziel, p["pakete"], entry, env, melden) if p["art"] == "pip" else self._npm(ziel, p["pakete"], entry, env, melden)
                skill = self._skill(c, ziel)
                info = {"name": n, "anzeige": c.get("display_name") or n, "version": c.get("version") or "", "t": time.time(), "start": start, "quelle": p["quelle"],
                        **{k: c.get(k) or "" for k in ("category", "description", "requires", "entry_point")}}
                melden("Probiere sie aus …")
                code, out = self._lauf([*start, "--help"], 90, self._env(n, None, c), self.arbeit("frei"))
                if code and ("Traceback" in out or "Cannot find module" in out or "Error:" in out):
                    raise RuntimeError("Die Steuerung startet nicht, das Paket ist beim Anbieter fehlerhaft: " + (out.strip().splitlines() or ["?"])[-1][:240])
                (ziel / "SKILL.md").write_text(skill, encoding="utf-8")
                (ziel / "jarvis.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception:
                if neu:
                    shutil.rmtree(ziel, ignore_errors=True)
                raise
        return info

    def _pip(self, ziel: Path, pakete: list[str], entry: str, env: dict, melden) -> list[str]:
        venv = ziel / "venv"
        bin_ = venv / ("Scripts" if NT else "bin")
        py = bin_ / ("python.exe" if NT else "python")
        if not py.exists():
            melden("Lege eine eigene Umgebung an …")
            code, out = self._lauf([self.uv, "venv", "--quiet", "--python", sys.executable, str(venv)] if self.uv else [sys.executable, "-m", "venv", str(venv)], 300, env)
            if code or not py.exists():
                raise RuntimeError("Umgebung ließ sich nicht anlegen: " + out.strip()[-300:])
        melden("Lade die Steuerung …")
        # Ohne Zwischenspeicher: Alle Steuerungen stecken im selben Archiv, uv verwechselt sie sonst; Aktualisieren holt so auch immer neu
        cmd = [self.uv, "pip", "install", "--quiet", "--python", str(py), "--reinstall", "--no-cache", *pakete] if self.uv else \
              [str(py), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--upgrade", "--force-reinstall", *pakete]
        code, out = self._lauf(cmd, 1500, env)
        if code:
            raise RuntimeError("Installation ging nicht: " + out.strip()[-500:])
        exe = bin_ / (entry + (".exe" if NT else ""))
        if not exe.exists():
            raise RuntimeError(f"Installiert, aber der Befehl „{entry}“ fehlt im Paket.")
        return [str(exe)]

    def _npm(self, ziel: Path, pakete: list[str], entry: str, env: dict, melden) -> list[str]:
        node = self.programm("node")
        if not node:
            raise RuntimeError("Node.js fehlt.")
        cli = next((x for x in (Path(node).parent / "node_modules/npm/bin/npm-cli.js", Path(node).resolve().parent.parent / "lib/node_modules/npm/bin/npm-cli.js")
                    if x.exists()), None)
        npm = [node, str(cli)] if cli else [shutil.which("npm") or "npm"]
        melden("Lade die Steuerung …")
        with tempfile.TemporaryDirectory(prefix="jarvis-npm-", ignore_cleanup_errors=True) as lager:  # sonst bleiben hunderte MB liegen
            code, out = self._lauf([*npm, "install", "--prefix", str(ziel), "--cache", lager, "--no-audit", "--no-fund", "--loglevel=error", *pakete], 1500, env, ziel)
        if code:
            raise RuntimeError("Installation ging nicht: " + out.strip()[-500:])
        # Direkt die JS-Datei starten statt der .cmd-Hülle: cmd.exe würde Sonderzeichen in den Argumenten ausführen
        for p in pakete:
            nm = p[:p.rindex("@")] if "@" in p[1:] else p
            wurzel = ziel / "node_modules" / nm
            try:
                b = json.loads((wurzel / "package.json").read_text(encoding="utf-8")).get("bin") or {}
            except (OSError, ValueError):
                continue
            if isinstance(b, str):
                b = {nm.split("/")[-1]: b}
            js = b.get(entry)
            if js and (wurzel / js).exists():
                return [node, str((wurzel / js).resolve())]
        raise RuntimeError(f"Installiert, aber der Befehl „{entry}“ fehlt im Paket.")

    def _skill(self, c: dict, ziel: Path) -> str:
        """Bedienungsanleitung für die KI: liegt meist im Paket, sonst aus dem Katalog."""
        for f in sorted(ziel.glob("venv/**/cli_anything/*/skills/SKILL.md"))[:1]:
            return f.read_text(encoding="utf-8", errors="replace")[:60_000]
        url = self._skill_url(c)
        if url:
            try:
                return _http(url, 20, 400_000).decode("utf-8", "replace")[:60_000]
            except Exception:  # noqa: BLE001 - dann hilft --help
                pass
        return ""

    def entfernen(self, name: str) -> bool:
        z = self._ort(name)
        with self.inst_lk:
            da = z.is_dir()
            shutil.rmtree(z, ignore_errors=True)
            if z.exists():
                raise RuntimeError("Ging nicht ganz weg, vermutlich läuft sie gerade noch.")
        return da

    def programm_installieren(self, pid: str) -> dict:
        """Am Windows-PC das echte Programm über winget holen (am Server macht das hud_server über den Root-Zugang)."""
        p = PROGRAMME.get(pid)
        if not p:
            raise RuntimeError("Dieses Programm kenne ich nicht.")
        if self.programm(pid):
            return {"meldung": f"{p['n']} ist schon da."}
        if not NT or not shutil.which("winget") or not p["winget"]:
            raise RuntimeError(f"{p['n']} kann ich hier nicht selbst installieren.")
        code, out = self._lauf(["winget", "install", "--id", p["winget"], "-e", "--silent", "--accept-source-agreements", "--accept-package-agreements",
                                "--disable-interactivity"], 1800)
        if not self.programm(pid) and code:
            raise RuntimeError(f"winget konnte {p['n']} nicht installieren: " + " ".join(out.split())[-300:])
        return {"meldung": f"{p['n']} ist installiert."}

    # ---------------- Ausführen ----------------
    def arbeit(self, auftrag: str) -> Path:
        d = self.dir / "arbeit" / (re.sub(r"[^a-zA-Z0-9_-]", "", auftrag)[:40] or "frei")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _pfad_pruefen(self, wert: str, cwd: Path, streng: bool = False) -> None:
        """Dateipfade in Argumenten: am Server nur der Arbeitsordner, am PC alles außer Windows-, Programm- und Geheim-Ordnern."""
        for teil in {wert, wert.split("=", 1)[-1], wert.removeprefix("file://"), wert.split("=", 1)[-1].removeprefix("file://"), wert.lstrip("@")}:
            if not teil or len(teil) > 1000 or "\n" in teil or re.match(r"^[a-z][a-z0-9+.-]+://", teil, re.I):
                continue
            absolut = teil.startswith(("/", "\\", "~")) or re.match(r"^[A-Za-z]:", teil)
            if not absolut and ".." not in re.split(r"[\\/]", teil):
                try:  # Verknüpfungen im Arbeitsordner dürfen auch nicht hinausführen
                    if not (cwd / teil).is_symlink():
                        continue
                except (OSError, ValueError):
                    continue
            try:
                p = Path(os.path.expanduser(teil))
                p = (p if p.is_absolute() else cwd / p).resolve()
            except (OSError, ValueError, RuntimeError):
                raise RuntimeError(f"Ungültiger Pfad: {teil[:80]}") from None
            if p == cwd.resolve() or cwd.resolve() in p.parents:
                continue
            if self.pc and not streng:
                tabu = [*self.gesperrt, Path.home() / ".ssh", Path.home() / ".openjarvis", Path.home() / ".aws", Path.home() / ".gnupg"]
                tabu += [Path(os.environ[k]) for k in ("WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "APPDATA", "LOCALAPPDATA") if os.environ.get(k)]
                if not NT:
                    tabu += [Path(x) for x in ("/etc", "/bin", "/usr", "/boot", "/root", "/proc", "/sys", "/dev")]
                if not any(p == t.resolve() or t.resolve() in p.parents for t in tabu):
                    continue
            elif not re.match(r"^(?:[A-Za-z]:|~|\\\\)", teil) and not _da(p) and (str(p.parent) == p.anchor or not _da(p.parent)):
                continue  # kein Dateipfad auf diesem Rechner, z. B. „/api/v1/…“
            raise RuntimeError(f"Auf „{teil[:120]}“ darf die Steuerung nicht zugreifen. Dateien liegen im Arbeitsordner, nur den Dateinamen angeben.")

    def ausfuehren(self, name: str, args: list, auftrag: str = "frei", env: dict | None = None, zeit: float = 180) -> dict:
        """Ein Aufruf, ohne Shell. {"code", "ausgabe", "fehler", "dateien": [neu oder geändert]}"""
        d = self.installiert().get(name)
        if not d:
            raise RuntimeError(f"Die Steuerung „{name}“ ist hier nicht installiert.")
        args = [str(a).replace("\x00", "") for a in (args or [])][:200]
        if not args:  # ohne Argumente startet der Dialogmodus und wartet auf Eingaben
            args = ["--help"]
        if sum(map(len, args)) > 100_000 or (NT and sum(map(len, args)) > 30_000):
            raise RuntimeError("Der Befehl ist zu lang. Langen Text als Datei anlegen.")
        cwd = self.arbeit(auftrag)
        for a in args:
            self._pfad_pruefen(a, cwd, auftrag != "frei")  # was die KI allein entscheidet, bleibt immer im Arbeitsordner
        vorher = self._sichten(cwd)
        kw = {"creationflags": 0x08000000} if NT else {"start_new_session": True}
        t0 = time.time()
        with tempfile.TemporaryFile() as o, tempfile.TemporaryFile() as f:
            p = subprocess.Popen([*d["start"], *args], stdin=subprocess.DEVNULL, stdout=o, stderr=f, cwd=str(cwd), env=self._env(name, env, d), **kw)
            try:
                p.wait(max(5, min(3600, zeit)))
                code = p.returncode
            except subprocess.TimeoutExpired:
                self._beenden(p)
                code = -9
            aus, feh = self._lesen(o), self._lesen(f, 12_000)
        for w in (env or {}).values():  # Schlüssel nie in Ausgaben oder an die KI
            if len(str(w)) >= 6:
                aus, feh = aus.replace(str(w), "•••"), feh.replace(str(w), "•••")
        if code == -9:
            feh = (feh + f"\nNach {int(time.time() - t0)} Sekunden abgebrochen.").strip()
        nachher = self._sichten(cwd)
        return {"code": code, "ausgabe": aus, "fehler": feh, "sek": round(time.time() - t0, 1),
                "dateien": [{"name": k, "groesse": v[1]} for k, v in nachher.items() if vorher.get(k) != v][:60]}

    @staticmethod
    def _lesen(fh, n: int = MAX_AUSGABE) -> str:
        fh.seek(0, 2)
        ges = fh.tell()
        fh.seek(0)
        t = fh.read(n).decode("utf-8", "replace")
        return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", t) + (f"\n… ({ges - n} weitere Zeichen)" if ges > n else "")

    @staticmethod
    def _sichten(d: Path) -> dict[str, tuple]:
        out = {}
        for wurzel, ordner, dateien in os.walk(d):
            ordner[:] = [o for o in ordner if not o.startswith(".")][:200]
            for n in dateien:
                f = Path(wurzel) / n
                try:
                    if not f.is_symlink() and not n.startswith("."):
                        s = f.stat()
                        out[f.relative_to(d).as_posix()] = (s.st_mtime_ns, s.st_size)
                except OSError:
                    pass
                if len(out) >= 3000:
                    return out
        return out

    def anleitung(self, name: str) -> str:
        try:
            return (self._ort(name) / "SKILL.md").read_text(encoding="utf-8")
        except OSError:
            return ""

    def datei_pfad(self, auftrag: str, name: str) -> Path | None:
        w = self.arbeit(auftrag).resolve()
        try:
            f = (w / name).resolve()
            return f if w in f.parents and f.is_file() else None
        except (OSError, ValueError):
            return None

    # ---------------- Lange Arbeit (PC: der Server fragt nach) ----------------
    def job(self, fn) -> str:
        jid = uuid.uuid4().hex[:12]
        with self.lk:
            for k in [k for k, v in self.jobs.items() if v.get("fertig") and time.time() - v["t"] > 900]:
                self.jobs.pop(k, None)
            self.jobs[jid] = {"t": time.time(), "text": "", "fertig": False}
        j = self.jobs[jid]

        def lauf():
            try:
                j["ergebnis"] = fn(lambda t: j.__setitem__("text", t))
            except Exception as exc:  # noqa: BLE001
                j["fehler"] = str(exc)[:600] or type(exc).__name__
            j["t"] = time.time()
            j["fertig"] = True
        threading.Thread(target=lauf, daemon=True, name=f"cli-{jid}").start()
        return jid

    def aktion(self, a: dict, finden=None) -> dict:
        """Auftrag vom Server an diesen PC. Der PC prüft Pakete und Pfade selbst noch einmal."""
        op, n = str(a.get("op") or ""), str(a.get("name") or "")
        if op == "stand":
            return self.stand()
        if op == "job":
            j = self.jobs.get(str(a.get("id") or ""))
            return {k: v for k, v in j.items() if k != "t"} if j else {"fertig": True, "fehler": "Der PC hat Jarvis neu gestartet, der Auftrag ist weg."}
        if op == "installieren":
            c = {k: str(v) for k, v in (a.get("cli") or {}).items() if k != "lokal"}
            return {"job": self.job(lambda m: self.installieren(c, m))}
        if op == "programm":
            return {"job": self.job(lambda m: self.programm_installieren(n))}
        if op == "entfernen":
            return {"ok": self.entfernen(n)}
        if op == "anleitung":
            return {"text": self.anleitung(n)}
        if op == "ausfuehren":
            return {"job": self.job(lambda m: self.ausfuehren(n, a.get("args") or [], str(a.get("auftrag") or "frei"), None, float(a.get("zeit") or 180)))}
        if op == "schreiben":
            return self.schreiben(str(a.get("auftrag") or "frei"), n, base64.b64decode(str(a.get("daten") or "")))
        if op == "holen":  # Datei des Nutzers in den Arbeitsordner kopieren, das Original bleibt unberührt
            q = finden(n) if finden else None
            if not q or not Path(q).is_file():
                return {"fehler": f"„{n}“ habe ich am PC nicht gefunden."}
            self._pfad_pruefen(str(q), self.arbeit(str(a.get("auftrag") or "frei")))
            z = self.arbeit(str(a.get("auftrag") or "frei")) / Path(q).name
            shutil.copy2(q, z)
            return {"name": z.name, "pfad": str(q)}
        if op == "ablegen":  # fertige Dateien dorthin, wo man sie findet
            ziel, out = Path.home() / "Downloads" / "Jarvis", []
            ziel.mkdir(parents=True, exist_ok=True)
            for x in [str(x) for x in a.get("dateien") or []][:20]:
                f = self.datei_pfad(str(a.get("auftrag") or ""), x)
                if f:
                    z, i = ziel / f.name, 2
                    while z.exists():
                        z, i = ziel / f"{f.stem} ({i}){f.suffix}", i + 1
                    shutil.copy2(f, z)
                    out.append(str(z))
            return {"pfade": out}
        if op == "datei":
            f = self.datei_pfad(str(a.get("auftrag") or ""), n)
            if not f:
                return {"fehler": "Datei nicht gefunden"}
            if f.stat().st_size > MAX_DATEI:
                return {"fehler": f"Die Datei ist zu groß zum Übertragen. Sie liegt am PC unter {f}", "pfad": str(f)}
            return {"name": f.name, "mime": mimetypes.guess_type(f.name)[0] or "application/octet-stream", "daten": base64.b64encode(f.read_bytes()).decode()}
        return {"fehler": "Unbekannte Aktion"}

    def schreiben(self, auftrag: str, name: str, daten: bytes) -> dict:
        f = self.arbeit(auftrag) / (re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(name).name).lstrip(".")[:120] or "datei")
        f.write_bytes(daten)
        return {"name": f.name}
