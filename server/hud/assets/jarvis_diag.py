"""Jarvis Gerätediagnose: prüft das Gerät, auf dem Jarvis läuft, bis hinunter zu BIOS/Firmware und behebt Punkt für Punkt.

Läuft eigenständig (nur Standardbibliothek, psutil wenn da) auf:
  * Windows-PC (PC-Client)   * Linux (AMP-Server, Linux-PC)   * Raspberry Pi (über server/fern/fern_host.py)
Das Android-Handy prüft die App selbst (DeviceInfo/Diagnose.java), das Fenster sieht dasselbe Format.

Regeln (Sven, 12.12.2026):
  * Jede Reparatur nennt vorher: was passiert, Gefahren/Risiken, Sicherung, Rechte, Neustart. Ausgeführt wird erst nach Klick.
  * Gelöscht wird in den Papierkorb. Passt etwas nicht hinein (zu groß), wird vorher gefragt, ob endgültig gelöscht wird.
  * Registry/Einstellungen werden vor jeder Änderung gesichert (Reiter Sicherungen, rückgängig machen).
  * Admin-Rechte: einmal "Admin-Helfer" einrichten (geplante Aufgabe mit höchsten Rechten), danach ohne Nachfrage.
    Der Helfer führt nur die festen Reparaturen dieses Moduls aus (Liste ADMIN_OK), keine beliebigen Befehle.
  * BIOS/UEFI-Updates nur über offizielle Wege (Windows Update, Dell/HP-Werkzeuge, fwupd/LVFS, rpi-eeprom).
  * Reparaturen mit Neustart laufen über einen Plan, der nach dem Neustart an derselben Stelle weitermacht.

Aufruf von außen: scan(tief), fix(punkt, fix, opts), plan_*(), backups(), restore(id), job(id), resume_after_boot().
Kommandozeile: python jarvis_diag.py scan [--tief] | fix <punkt> <fix> | --admin-job <ordner>
"""
from __future__ import annotations

import base64
import datetime as _dt
import glob
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

VERSION = 13
IS_WIN = os.name == "nt"
HOME = Path.home()
BASE = Path(os.environ.get("JARVIS_DIAG_DIR") or (HOME / ".openjarvis" / "diagnose"))
PLAN_FILE = BASE / "plan.json"
LAST_FILE = BASE / "letzte.json"
BACKUP_DIR = BASE / "sicherungen"
NOWIN = 0x08000000 if IS_WIN else 0
ADMIN_TASK = "Jarvis Diagnose Admin"
ADMIN_DIR = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "JarvisDiagnose" if IS_WIN else Path("/var/lib/jarvis-diagnose")

try:
    import psutil  # type: ignore
except Exception:  # noqa: BLE001
    psutil = None

_lock = threading.RLock()
_jobs: dict[str, dict] = {}
PROGRESS = None  # optional: Funktion(schritt: str, prozent: int)
_tl = threading.local()  # Auftrag des laufenden Threads (Fortschritt, Abbrechen)


class Abgebrochen(Exception):
    pass


# ====================================================================== Hilfen
def _prog(text: str, p: int) -> None:
    j = getattr(_tl, "job", None)
    if j is not None:
        j["schritt"], j["p"] = text, p
        if j.get("stopp"):
            raise Abgebrochen("Abgebrochen.")
    if PROGRESS:
        try:
            PROGRESS(text, p)
        except Exception:  # noqa: BLE001
            pass


def _kill_baum(pr) -> None:
    """Prozess samt Kindern beenden: „net start“ startet z. B. net1.exe, das sonst weiterläuft und die Ausgabe offen hält."""
    if IS_WIN:
        try:
            subprocess.run(["taskkill", "/PID", str(pr.pid), "/T", "/F"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,  # noqa: S603,S607
                           stderr=subprocess.DEVNULL, timeout=15, creationflags=NOWIN)
        except Exception:  # noqa: BLE001
            pass
    elif psutil:
        try:
            for k in psutil.Process(pr.pid).children(recursive=True):
                k.kill()
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            subprocess.run(["pkill", "-KILL", "-P", str(pr.pid)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)  # noqa: S603,S607
        except Exception:  # noqa: BLE001
            pass
    try:
        pr.kill()
    except OSError:
        pass


def _run(cmd, timeout: float = 30, shell: bool = False, inp: str | None = None) -> tuple[int, str]:
    try:
        r = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.PIPE if inp else None,  # noqa: S603
                             shell=shell, creationflags=NOWIN)
        try:
            o, e = r.communicate(inp.encode() if inp else None, timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_baum(r)
            try:  # nie unbegrenzt auf die Ausgabe warten (subprocess.run tut das unter Windows)
                r.communicate(timeout=5)
            except Exception:  # noqa: BLE001
                pass
            return 124, "Zeitüberschreitung"
        out = (o or b"") + (b"\n" + e if e else b"")
        for enc in ("utf-8", "cp850", "cp1252"):
            try:
                return r.returncode, out.decode(enc).strip()
            except UnicodeDecodeError:
                continue
        return r.returncode, out.decode("utf-8", "replace").strip()
    except FileNotFoundError:
        return 127, "nicht installiert"
    except Exception as exc:  # noqa: BLE001
        return 1, str(exc)


def _ps(script: str, timeout: float = 60) -> tuple[int, str]:
    """PowerShell-Skript ausführen (UTF-8-Ausgabe)."""
    pre = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ProgressPreference='SilentlyContinue';$ErrorActionPreference='SilentlyContinue';"
    enc = base64.b64encode((pre + script).encode("utf-16-le")).decode()
    return _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc], timeout)


def _psj(script: str, timeout: float = 60):
    code, out = _ps(script, timeout)
    m = re.search(r"[\[{].*[\]}]", out, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def _which(name: str) -> str:
    return shutil.which(name) or ""


def _is_admin() -> bool:
    if IS_WIN:
        try:
            import ctypes  # noqa: PLC0415
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:  # noqa: BLE001
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _sudo(cmd: list[str], timeout: float = 600) -> tuple[int, str]:
    """Linux: als root ausführen (direkt, sonst sudo ohne Passwort)."""
    if _is_admin():
        return _run(cmd, timeout)
    if _which("sudo"):
        code, out = _run(["sudo", "-n", *cmd], timeout)
        if code == 1 and "password" in out.lower():
            return 126, "Braucht root-Rechte (sudo ohne Passwort ist hier nicht eingerichtet)."
        return code, out
    return 126, "Braucht root-Rechte."


def _gb(n: float) -> str:
    n = float(n or 0)
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB".replace(".", ",")
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.0f} MB"
    return f"{n / 1024:.0f} KB"


def _date(s) -> _dt.datetime | None:
    if not s:
        return None
    s = str(s)
    m = re.search(r"/Date\((\d+)", s)
    if m:
        return _dt.datetime.fromtimestamp(int(m.group(1)) / 1000)
    for f in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%m/%d/%Y", "%d.%m.%Y", "%Y%m%d"):
        try:
            return _dt.datetime.strptime(s[:len(_dt.datetime.now().strftime(f))], f)
        except ValueError:
            continue
    return None


def _de(d: _dt.datetime | None) -> str:
    return d.strftime("%d.%m.%Y") if d else "?"


def _lst(x) -> list:
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def _dir_size(paths, limit_s: float = 6.0, older_days: float = 0) -> tuple[int, int]:
    """Größe und Anzahl Dateien (bricht nach limit_s Sekunden ab)."""
    total = cnt = 0
    t0 = time.time()
    cut = time.time() - older_days * 86400
    for p in paths:
        p = Path(p)
        if not p.exists():
            continue
        if p.is_file():
            try:
                st = p.stat()
                if not older_days or st.st_mtime < cut:
                    total += st.st_size
                    cnt += 1
            except OSError:
                pass
            continue
        for root, dirs, files in os.walk(p, onerror=lambda e: None):
            for f in files:
                try:
                    st = os.lstat(os.path.join(root, f))
                    if not older_days or st.st_mtime < cut:
                        total += st.st_size
                        cnt += 1
                except OSError:
                    pass
            if time.time() - t0 > limit_s:
                return total, cnt
    return total, cnt


def F(fid: str, name: str, gefahr: str, was: str, risiko: str, sicherung: str = "", **kw) -> dict:
    """Eine Reparatur. gefahr: gering | mittel | hoch. kw: admin, neustart, dauer, endgueltig."""
    return {"id": fid, "name": name, "gefahr": gefahr, "was": was, "risiko": risiko, "sicherung": sicherung, **kw}


def selbst(fid: str, name: str, bild: str, schritte: list[str], ort: str = "", url: str = "") -> dict:
    """Etwas, das Sven selbst tun muss (Hardware, BIOS …): wird im Fenster deutlich als „Du musst selbst“ mit Schritten, Ort und Bild gezeigt.
    bild: cmos | strom | bios | kabel | usb (Grafiken im HUD)."""
    return F(fid, name, "gering", " ".join(schritte[:1]), "Nur Handgriffe, Jarvis ändert dabei nichts.", "", selbst=True, manuell=True, bild=bild,
             schritte=schritte, ort=ort, **({"url": url} if url else {}))


def P(pid: str, bereich: str, titel: str, status: str, wert: str = "", text: str = "", details=None, fixes=None, rat: str = "") -> dict:
    """Ein Prüfpunkt. bereich: hardware | firmware | software | system. status: ok | info | warn | fehler."""
    return {"id": pid, "bereich": bereich, "titel": titel, "status": status, "wert": wert, "text": text,
            "details": [str(d) for d in (details or []) if d][:40], "fixes": fixes or [], "rat": rat}


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:   # bis auf die Platte schreiben: ein Bluescreen danach darf die Datei nicht leer lassen
        f.write(json.dumps(data, ensure_ascii=False, indent=1))
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    os.replace(tmp, path)


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def _boot_time() -> float:
    if psutil:
        try:
            return float(psutil.boot_time())
        except Exception:  # noqa: BLE001
            pass
    try:
        with open("/proc/uptime", encoding="ascii") as f:
            return time.time() - float(f.read().split()[0])
    except OSError:
        return 0.0


# ====================================================================== Papierkorb
def _trash_capacity_win(drive: str) -> tuple[int, int, bool]:
    """(Platz im Papierkorb gesamt, schon belegt, löscht sofort?) für ein Laufwerk, in Bytes."""
    used = 0
    try:
        used = _dir_size([Path(drive + "\\$Recycle.Bin")], 4)[0]
    except Exception:  # noqa: BLE001
        pass
    total = shutil.disk_usage(drive + "\\").total
    cap, nuke = int(total * 0.05), False
    try:
        import winreg  # noqa: PLC0415
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume")
        caps = []
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(k, i)
            except OSError:
                break
            i += 1
            try:
                s = winreg.OpenKey(k, sub)
                try:
                    caps.append(int(winreg.QueryValueEx(s, "MaxCapacity")[0]) * 1024 * 1024)
                except OSError:
                    pass
                try:
                    nuke = nuke or bool(winreg.QueryValueEx(s, "NukeOnDelete")[0])
                except OSError:
                    pass
            except OSError:
                pass
        if caps:
            cap = min(caps)  # vorsichtig: kleinster Papierkorb zählt
    except Exception:  # noqa: BLE001
        pass
    return cap, used, nuke


def trash_check(paths: list[str]) -> dict:
    """Passt das in den Papierkorb? {passt, groesse, platz, grund}"""
    size = _dir_size(paths, 8)[0]
    if IS_WIN:
        drives = {os.path.splitdrive(os.path.abspath(p))[0].upper() for p in paths} or {"C:"}
        for d in drives:
            cap, used, nuke = _trash_capacity_win(d)
            if nuke:
                return {"passt": False, "groesse": size, "platz": 0, "grund": f"Der Papierkorb von {d} ist so eingestellt, dass er sofort löscht."}
            free = max(0, cap - used)
            if size > free:
                return {"passt": False, "groesse": size, "platz": free,
                        "grund": f"{_gb(size)} passen nicht in den Papierkorb von {d} (frei darin: {_gb(free)}). Windows würde sonst endgültig löschen."}
        return {"passt": True, "groesse": size, "platz": None, "grund": ""}
    try:
        st = shutil.disk_usage(paths[0] if paths else str(HOME))
        if size > st.total * 0.10:
            return {"passt": False, "groesse": size, "platz": int(st.total * 0.10),
                    "grund": f"{_gb(size)} sind mehr als 10 % des Laufwerks. Im Papierkorb wird dabei kein Platz frei."}
    except OSError:
        pass
    return {"passt": True, "groesse": size, "platz": None, "grund": ""}


def _win_recycle(paths: list[str]) -> tuple[int, list[str]]:
    """In den Windows-Papierkorb (SHFileOperation mit FOF_ALLOWUNDO). Rückgabe: (Anzahl, Fehler)."""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]
    flags = 0x0040 | 0x0010 | 0x0004 | 0x0400  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    done, errs = 0, []

    def one(batch):
        op = SHFILEOPSTRUCTW(None, 3, "\0".join(batch) + "\0\0", None, flags, False, None, None)
        return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    for i in range(0, len(paths), 150):
        batch = [os.path.abspath(p) for p in paths[i:i + 150] if os.path.exists(p)]
        if not batch:
            continue
        if one(batch) == 0:
            done += len(batch)
            continue
        for p in batch:  # einzeln, damit gesperrte Dateien den Rest nicht aufhalten
            if not os.path.exists(p):
                done += 1
            elif one([p]) == 0:
                done += 1
            else:
                errs.append(p)
    return done, errs


def _lx_trash_dir(path: str) -> Path:
    home_trash = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local" / "share") / "Trash"
    try:
        if os.stat(path).st_dev == os.stat(HOME).st_dev:
            return home_trash
    except OSError:
        return home_trash
    top = path
    while os.path.dirname(top) != top and os.stat(os.path.dirname(top)).st_dev == os.stat(path).st_dev:
        top = os.path.dirname(top)
    return Path(top) / f".Trash-{os.getuid()}"


def _lx_recycle(paths: list[str]) -> tuple[int, list[str]]:
    """Freedesktop-Papierkorb (wie Dateimanager): files/ + info/*.trashinfo, zurückholbar."""
    from urllib.parse import quote  # noqa: PLC0415
    done, errs = 0, []
    for p in paths:
        try:
            if not os.path.lexists(p):
                done += 1
                continue
            t = _lx_trash_dir(p)
            (t / "files").mkdir(parents=True, exist_ok=True)
            (t / "info").mkdir(parents=True, exist_ok=True)
            base = os.path.basename(p.rstrip("/")) or "datei"
            name, n = base, 1
            while (t / "files" / name).exists() or (t / "info" / (name + ".trashinfo")).exists():
                n += 1
                name = f"{base}.{n}"
            (t / "info" / (name + ".trashinfo")).write_text(
                f"[Trash Info]\nPath={quote(os.path.abspath(p))}\nDeletionDate={_dt.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\n", encoding="utf-8")
            shutil.move(p, t / "files" / name)
            done += 1
        except Exception:  # noqa: BLE001
            errs.append(p)
    return done, errs


def recycle(paths: list[str], endgueltig: bool = False) -> dict:
    """Löschen: Papierkorb. Passt es nicht hinein, nur mit endgueltig=True (vorher gefragt)."""
    paths = [p for p in paths if p and os.path.lexists(p)]
    if not paths:
        return {"ok": True, "anzahl": 0, "groesse": 0}
    chk = trash_check(paths)
    if not chk["passt"] and not endgueltig:
        return {"frage_endgueltig": True, "groesse": chk["groesse"], "grund": chk["grund"]}
    sizes = {p: _dir_size([p], 1)[0] for p in paths} if len(paths) < 5000 else {}
    if chk["passt"]:
        done, errs = _win_recycle(paths) if IS_WIN else _lx_recycle(paths)
    else:
        done, errs = 0, []
        for p in paths:
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
                done += 1
            except OSError:
                errs.append(p)
    size = sum(v for k, v in sizes.items() if k not in errs) if sizes else chk["groesse"]
    return {"ok": True, "anzahl": done, "fehler_dateien": errs[:20], "groesse": size, "papierkorb": chk["passt"]}


# ====================================================================== Sicherungen (Registry, Einstellungen)
def _backup_new(name: str, art: str, daten: dict) -> str:
    bid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    d = BACKUP_DIR / bid
    d.mkdir(parents=True, exist_ok=True)
    _save(d / "info.json", {"id": bid, "name": name, "art": art, "t": time.time(), "daten": daten, "zurueck": False})
    return bid


def _reg_export(key: str, bid_dir: Path, nr: int) -> str:
    f = bid_dir / f"reg{nr}.reg"
    code, out = _run(["reg", "export", key, str(f), "/y"], 30)
    return str(f) if code == 0 and f.exists() else ""


def backups() -> list[dict]:
    out = []
    if BACKUP_DIR.is_dir():
        for d in sorted(BACKUP_DIR.iterdir(), reverse=True):
            i = _load(d / "info.json")
            if not i:
                continue
            size = _dir_size([d], 2)[0]
            out.append({"id": i["id"], "name": i["name"], "art": i["art"], "wann": i["t"],
                        "wann_text": _dt.datetime.fromtimestamp(i["t"]).strftime("%d.%m. %H:%M"), "groesse": _gb(size), "zurueck": i.get("zurueck", False)})
    return out[:100]


def restore(bid: str) -> dict:
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", bid or ""):
        return {"fehler": "Unbekannte Sicherung"}
    d = BACKUP_DIR / bid
    i = _load(d / "info.json")
    if not i:
        return {"fehler": "Sicherung nicht gefunden"}
    art, dat = i["art"], i.get("daten") or {}
    if art == "registry":
        bad = []
        for f in sorted(d.glob("reg*.reg")):
            hk = f.read_text(encoding="utf-16", errors="ignore")
            if "HKEY_LOCAL_MACHINE" in hk and not _is_admin():
                r = admin_call("reg_import", {"datei": str(f)})
                if r.get("fehler"):
                    bad.append(r["fehler"])
                continue
            code, out = _run(["reg", "import", str(f)], 30)
            if code:
                bad.append(out[:200])
        if bad:
            return {"fehler": "Zurückholen teilweise fehlgeschlagen: " + "; ".join(bad)[:300]}
    elif art == "desktop":
        r = _shell_restore(bid)
        if r.get("fehler"):
            return r
    elif art == "bcd":
        r = admin_call("bcd_import", {"datei": str(d / "start.bcd")}, 120)
        if not r.get("ok"):
            return {"fehler": r.get("fehler") or r.get("meldung") or "Startkonfiguration ließ sich nicht zurückholen."}
    elif art == "energie" and dat.get("key"):
        r = admin_call("energie", {"key": dat["key"], "ac": dat.get("ac", "1"), "dc": dat.get("dc", "1")}, 60)
        if not r.get("ok"):
            return {"fehler": r.get("fehler") or r.get("meldung") or "Ließ sich nicht zurückholen."}
    elif art == "kuehl":
        r = admin_call("cool", {"wert": dat.get("wert", "0")}, 60)
        if not r.get("ok"):
            return {"fehler": r.get("fehler") or r.get("meldung") or "Ließ sich nicht zurückholen."}
    elif art == "svc" and dat.get("name") and dat.get("mode"):
        r = admin_call("svc_cfg", {"name": dat["name"], "mode": dat["mode"], "zurueck": True}, 120)
        if not r.get("ok"):
            return {"fehler": r.get("fehler") or r.get("meldung") or "Starteinstellung ließ sich nicht zurückholen."}
    elif art == "powerplan" and dat.get("guid"):
        code, out = _run(["powercfg", "/setactive", dat["guid"]], 20)
        if code:
            return {"fehler": out[:200]}
    elif art == "datei" and dat.get("ziel"):
        src = d / "datei"
        if src.exists():
            shutil.copy2(src, dat["ziel"])
    else:
        return {"fehler": "Diese Sicherung lässt sich nicht automatisch zurückholen."}
    i["zurueck"] = True
    _save(d / "info.json", i)
    return {"ok": True, "meldung": f"Zurückgeholt: {i['name']}"}


# ====================================================================== Admin-Rechte (Windows): einmal einrichten, dann ohne Nachfrage
# Feste Admin-Aktionen. Nur diese führt der Helper mit höchsten Rechten aus (Argumente werden geprüft).
_NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,80}$")


def _arg_drive(a) -> str:
    lw = str(a.get("lw", "C")).strip(":\\ ").upper()[:1]
    if not re.fullmatch(r"[A-Z]", lw):
        raise ValueError("Ungültiges Laufwerk")
    return lw


def _adm_svc_start(a):
    out = []
    for n in _lst(a.get("namen"))[:10]:
        if not _NAME_RE.match(str(n)):
            continue
        code, o = _run(["sc.exe", "start", str(n)], 60)
        out.append(f"{n}: {'gestartet' if code == 0 or 'RUNNING' in o or 'START_PENDING' in o or code == 1056 else o[-160:]}")
    return {"ok": True, "meldung": "; ".join(out)}


def _adm_chkdsk_scan(a):
    lw = _arg_drive(a)
    code, out = _run(["chkdsk", f"{lw}:", "/scan"], 3 * 3600)
    ok = code == 0
    return {"ok": ok, "meldung": ("Keine Fehler gefunden." if ok else "chkdsk meldet Probleme (Code %d)." % code), "ausgabe": out[-1500:]}


def _adm_chkdsk_fix(a):
    lw = _arg_drive(a)
    # Antwort "J"/"Y" auf "beim nächsten Neustart prüfen?"
    code, out = _run(f"echo J| chkdsk {lw}: /f /r /x", 120, shell=True)
    if "Y/N" in out or "(Y" in out:
        code, out = _run(f"echo Y| chkdsk {lw}: /f /r /x", 120, shell=True)
    return {"ok": True, "meldung": "Die Prüfung läuft beim nächsten Neustart vor Windows.", "ausgabe": out[-800:]}


def _run_pct(cmd, timeout: float, on_pct) -> tuple[int, str]:
    """Wie _run, liest aber laufend mit und meldet die letzte Prozentzahl (DISM, sfc, chkdsk)."""
    try:
        pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NOWIN)  # noqa: S603
    except FileNotFoundError:
        return 127, "nicht installiert"
    buf = bytearray()
    last = -1.0
    zu_lang = threading.Event()
    uhr = threading.Timer(timeout, lambda: (zu_lang.set(), _kill_baum(pr)))  # greift auch, wenn gar keine Ausgabe mehr kommt
    uhr.daemon = True
    uhr.start()
    try:
        while True:
            ch = pr.stdout.read1(4096) if hasattr(pr.stdout, "read1") else pr.stdout.read(4096)
            if not ch:
                break
            buf += ch
            tail = bytes(buf[-400:]).replace(b"\x00", b"").decode("utf-8", "ignore")
            m = re.findall(r"(\d{1,3}(?:[.,]\d)?)\s*%", tail)
            if m:
                v = min(100.0, float(m[-1].replace(",", ".")))
                if v != last:
                    last = v
                    on_pct(v)
        pr.wait(30)
    except Exception as exc:  # noqa: BLE001
        return 1, str(exc)
    finally:
        uhr.cancel()
    if zu_lang.is_set():
        return 124, "Zeitüberschreitung"
    for enc in ("utf-8", "cp850", "cp1252"):
        try:
            return pr.returncode or 0, bytes(buf).decode(enc).strip()
        except UnicodeDecodeError:
            continue
    return pr.returncode or 0, bytes(buf).decode("utf-8", "replace").strip()


def _adm_sfc(a):
    _prog("DISM: Windows-Abbild prüfen und reparieren", 1)
    c1, o1 = _run_pct(["DISM.exe", "/Online", "/Cleanup-Image", "/RestoreHealth"], 3600,
                      lambda v: _prog(f"DISM: Windows-Abbild prüfen ({v:.0f} %)", int(v * 0.5)))
    _prog("sfc: Systemdateien prüfen", 50)
    c2, o2 = _run_pct(["sfc.exe", "/scannow"], 3600, lambda v: _prog(f"sfc: Systemdateien prüfen ({v:.0f} %)", 50 + int(v * 0.5)))
    o2 = o2.replace("\x00", "")
    if re.search(r"keine Integrit|did not find any integrity", o2, re.I):
        msg = "Systemdateien sind in Ordnung."
    elif re.search(r"erfolgreich repariert|successfully repaired", o2, re.I):
        msg = "Beschädigte Systemdateien wurden repariert."
    elif re.search(r"konnte.*nicht|unable to fix", o2, re.I):
        msg = "Einige Dateien ließen sich nicht reparieren (Details in C:\\Windows\\Logs\\CBS\\CBS.log)."
    else:
        msg = f"Fertig (DISM {c1}, SFC {c2})."
    return {"ok": c2 == 0, "meldung": msg, "ausgabe": (o1[-500:] + "\n" + o2[-800:])}


def _adm_pnp(a):
    dev = str(a.get("id", ""))
    if not re.fullmatch(r"[A-Za-z0-9\\&_.\-{}#]{3,250}", dev):
        raise ValueError("Ungültige Geräte-ID")
    c1, o1 = _run(["pnputil", "/restart-device", dev], 90)
    if c1:
        _run(["pnputil", "/disable-device", dev], 60)
        c1, o1 = _run(["pnputil", "/enable-device", dev], 60)
    _run(["pnputil", "/scan-devices"], 90)
    return {"ok": c1 == 0, "meldung": "Gerät neu gestartet." if c1 == 0 else o1[-200:]}


_WU_PS = r"""
$o=@{n=0}
try{
 $kb=@(%KBS%)
 $s=New-Object -ComObject Microsoft.Update.Session;$s.ClientApplicationID='Jarvis Diagnose'
 $q=$s.CreateUpdateSearcher();$q.Online=$true
 $crit= if($kb.Count){"IsInstalled=0 and IsHidden=0"}else{"IsInstalled=0 and IsHidden=0 and Type='%TYPE%'"}
 $r=$q.Search($crit);$o.gefunden=$r.Updates.Count
 $c=New-Object -ComObject Microsoft.Update.UpdateColl
 foreach($u in $r.Updates){
  $hit= if($kb.Count){ @(@($u.KBArticleIDs) | ?{ $kb -contains "$_" }).Count -gt 0 }else{ %FILTER% }
  if($hit){ if(-not $u.EulaAccepted){$u.AcceptEula()}; [void]$c.Add($u)} }
 if($c.Count -gt 0){
  $d=$s.CreateUpdateDownloader();$d.Updates=$c;[void]$d.Download()
  $i=$s.CreateUpdateInstaller();$i.Updates=$c;$res=$i.Install()
  $o.n=$c.Count;$o.code=[int]$res.ResultCode;$o.reboot=[bool]$res.RebootRequired;$o.titel=@($c|%{$_.Title})
  $o.einzeln=@(for($k=0;$k -lt $c.Count;$k++){ $ur=$res.GetUpdateResult($k); @{t=$c.Item($k).Title;code=[int]$ur.ResultCode;hr=('0x{0:X8}' -f $ur.HResult)} })
 }
}catch{ $o.err="$($_.Exception.Message)".Trim();$o.hr=('0x{0:X8}' -f $_.Exception.HResult) }
$o|ConvertTo-Json -Depth 4 -Compress
"""

_WU_PENDING = r"""
$o=@{kb=@()}
try{ $kb=@(%KBS%);$q=(New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher();$q.Online=$true
 $r=$q.Search("IsInstalled=0 and IsHidden=0")
 foreach($u in $r.Updates){ foreach($id in @($u.KBArticleIDs)){ if($kb -contains "$id"){ $o.kb+="$id" } } } }catch{ $o.err="$($_.Exception.Message)".Trim() }
$o|ConvertTo-Json -Compress
"""


def _kbs(a: dict) -> list[str]:
    """KB-Nummern aus den Argumenten (nur Ziffern, höchstens 30)."""
    return [k for k in (re.sub(r"\D", "", str(x)) for x in (a.get("kbs") or []) if x) if k][:30]


def _kb_ps(kbs: list[str]) -> str:
    return ",".join(f"'{k}'" for k in kbs)


def _wu_pending(kbs: list[str]) -> list[str] | None:
    """Welche dieser KBs Windows noch als „nicht installiert“ anbietet (None = Suche ging nicht)."""
    j = _psj(_WU_PENDING.replace("%KBS%", _kb_ps(kbs)), 600) or {}
    return None if j.get("err") or "kb" not in j else sorted(set(_lst(j.get("kb"))))


def _wu_uso(kbs: list[str], wait: float = 25 * 60) -> dict:
    """Ausweichweg: Windows Update selbst suchen, laden und installieren lassen (UsoClient), dann nachsehen."""
    uso = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "UsoClient.exe"
    if not uso.exists():
        return {"ok": False, "meldung": "Windows Update lässt sich hier nicht direkt anstoßen (UsoClient fehlt)."}
    for step in ("StartScan", "StartDownload", "StartInstall"):
        _run([str(uso), step], 120)
        time.sleep(5)
    if not kbs:
        return {"ok": True, "meldung": "Windows Update installiert jetzt im Hintergrund. Fortschritt unter Einstellungen › Windows Update."}
    t0 = time.time()
    left = kbs
    while time.time() - t0 < wait:
        time.sleep(60)
        left = _wu_pending(kbs)
        if left == []:
            return {"ok": True, "meldung": "Windows Update hat das Update installiert.", "weg": "windows_update"}
    return {"ok": False, "meldung": "Windows Update ist noch dabei (" + ", ".join(f"KB{k}" for k in (left or kbs)) + " noch offen). "
            "Fortschritt unter Einstellungen › Windows Update, später neu prüfen."}


def _adm_wu_install(a):
    art = a.get("art", "software")
    kbs = _kbs(a) if art == "software" else []
    if art == "firmware":
        ps = _WU_PS.replace("%TYPE%", "Driver").replace("%FILTER%", "$u.DriverClass -match 'Firmware' -or $u.Title -match 'BIOS|UEFI|Firmware'")
    elif art == "treiber":
        ps = _WU_PS.replace("%TYPE%", "Driver").replace("%FILTER%", "$true")
    else:
        ps = _WU_PS.replace("%TYPE%", "Software").replace("%FILTER%", "$true")
    ps = ps.replace("%KBS%", _kb_ps(kbs))
    j = _psj(ps, 3 * 3600)
    if j is None:
        j = {"err": "Keine Antwort von der Windows-Update-Schnittstelle."}
    n = int(j.get("n") or 0)
    if j.get("err") or not n:
        why = (f"Windows Update meldet einen Fehler: {j['err'][:160]} ({j.get('hr')})" if j.get("err")
               else "Die Windows-Update-Schnittstelle hat das Update nicht gefunden.")
        if kbs:
            r = _wu_uso(kbs)
            r["meldung"] = (why + " Darum über Windows Update selbst: " if not r.get("ok") else "") + r["meldung"]
            return r
        if j.get("err"):
            return {"ok": False, "meldung": why}
        return {"ok": True, "meldung": "Keine passenden Updates gefunden."}
    ok = int(j.get("code") or 0) in (2, 3)
    bad = [e for e in _lst(j.get("einzeln")) if int(e.get("code") or 0) not in (2, 3)]
    return {"ok": ok, "neustart_noetig": bool(j.get("reboot")),
            "meldung": (f"{n} Update(s) installiert" if ok else f"Installation mit Fehlern (Code {j.get('code')})") + (", Neustart nötig." if j.get("reboot") else ".")
            + ("".join(f" {e.get('t')}: Fehler {e.get('hr')}." for e in bad[:3]) if bad else ""),
            "details": _lst(j.get("titel"))}


def _adm_wu_uso(a):
    return _wu_uso(_kbs(a))


def _adm_restore_point(a):
    name = re.sub(r"[^\w .\-äöüÄÖÜß]", "", str(a.get("name", "Jarvis Diagnose")))[:60] or "Jarvis Diagnose"
    code, out = _ps(f"Enable-ComputerRestore -Drive 'C:\\';Checkpoint-Computer -Description '{name}' -RestorePointType MODIFY_SETTINGS", 300)
    return {"ok": code == 0, "meldung": "Wiederherstellungspunkt angelegt." if code == 0 else "Wiederherstellungspunkt ging nicht: " + out[-200:]}


def _adm_win_temp(a):
    paths = [str(p) for p in Path(os.environ.get("SystemRoot", r"C:\Windows"), "Temp").glob("*")]
    return recycle(paths, bool(a.get("endgueltig")))


def _adm_wu_cache(a):
    _run(["net", "stop", "wuauserv"], 60)
    _run(["net", "stop", "bits"], 60)
    try:
        paths = [str(p) for p in Path(os.environ.get("SystemRoot", r"C:\Windows"), "SoftwareDistribution", "Download").glob("*")]
        r = recycle(paths, bool(a.get("endgueltig")))
    finally:
        _run(["net", "start", "bits"], 60)
        _run(["net", "start", "wuauserv"], 60)
    return r


def _adm_cleanmgr(a):
    # Komponentenspeicher aufräumen (alte Update-Stände). Endgültig: wurde vorher gefragt.
    code, out = _run(["DISM.exe", "/Online", "/Cleanup-Image", "/StartComponentCleanup"], 3600)
    return {"ok": code == 0, "meldung": "Alte Update-Stände aufgeräumt." if code == 0 else out[-200:]}


def _adm_memtest(a):
    code, out = _run(["bcdedit", "/bootsequence", "{memdiag}"], 30)
    if code:
        return {"ok": False, "meldung": "Speichertest ließ sich nicht planen: " + out[-200:]}
    return {"ok": True, "meldung": "Speichertest ist für den nächsten Start geplant.", "neustart": True}


def _adm_uefi(a):
    return {"ok": True, "neustart": True, "meldung": "Neustart ins BIOS-Setup.", "_reboot": ["shutdown", "/r", "/fw", "/t", "20", "/c", "Jarvis: Neustart ins BIOS-Setup"]}


def _adm_defender(a):
    code, out = _ps("Update-MpSignature", 600)
    return {"ok": code == 0, "meldung": "Virensignaturen aktualisiert." if code == 0 else out[-200:]}


def _adm_reg_import(a):
    f = Path(str(a.get("datei", ""))).resolve()
    if BACKUP_DIR.resolve() not in f.parents or f.suffix != ".reg":
        raise ValueError("Nur Jarvis-Sicherungen")
    code, out = _run(["reg", "import", str(f)], 30)
    return {"ok": code == 0, "meldung": out[-200:]}


def _adm_reg_delete(a):
    key, val = str(a.get("key", "")), str(a.get("value", ""))
    if not re.fullmatch(r"HKLM\\SOFTWARE\\(WOW6432Node\\)?Microsoft\\Windows\\CurrentVersion\\Run(Once)?", key, re.I):
        raise ValueError("Nur Autostart-Schlüssel")
    code, out = _run(["reg", "delete", key, "/v", val, "/f"], 30)
    return {"ok": code == 0, "meldung": out[-200:]}


def _adm_startup_off(a):
    key, val = str(a.get("key", "")), str(a.get("value", ""))
    if not re.fullmatch(r"HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved\\(Run|Run32|StartupFolder)", key, re.I):
        raise ValueError("Nur StartupApproved")
    data = "03000000000000000000000000" if not a.get("an") else "02000000000000000000000000"
    code, out = _run(["reg", "add", key, "/v", val, "/t", "REG_BINARY", "/d", data, "/f"], 30)
    return {"ok": code == 0, "meldung": out[-200:]}


def _adm_bitlocker(a):
    code, out = _ps("Suspend-BitLocker -MountPoint 'C:' -RebootCount 1 | Out-Null; (Get-BitLockerVolume -MountPoint 'C:').ProtectionStatus", 120)
    return {"ok": code == 0, "meldung": "BitLocker für einen Neustart pausiert." if code == 0 else out[-200:]}


def _vendor_tool() -> tuple[str, str]:
    """Offizielles Hersteller-Werkzeug für BIOS-Updates: (art, pfad)."""
    pf = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
    for b in pf:
        for rel in (r"Dell\CommandUpdate\dcu-cli.exe",):
            p = Path(b) / rel
            if p.exists():
                return "dell", str(p)
        for p in glob.glob(os.path.join(b, "HP", "HPIA*", "HPImageAssistant.exe")) + glob.glob(r"C:\SWSetup\HPIA*\HPImageAssistant.exe"):
            return "hp", p
        for p in glob.glob(os.path.join(b, "Lenovo", "ThinInstaller", "ThinInstaller.exe")):
            return "lenovo", p
    return "", ""


def _adm_bios_vendor(a):
    art, exe = _vendor_tool()
    if art == "dell":
        code, out = _run([exe, "/applyUpdates", "-updateType=bios", "-autoSuspendBitLocker=enable", "-reboot=disable", "-silent"], 3600)
        ok = code in (0, 1, 5)  # 1/5 = Neustart nötig
        return {"ok": ok, "neustart_noetig": code in (1, 5), "meldung": "BIOS-Update vorbereitet, es wird beim Neustart eingespielt." if ok else f"Dell Command Update meldet Code {code}.", "ausgabe": out[-800:]}
    if art == "hp":
        rep = Path(tempfile.gettempdir()) / "jarvis-hpia"
        code, out = _run([exe, "/Operation:Analyze", "/Category:BIOS", "/Selection:All", "/Action:Install", "/Silent", f"/ReportFolder:{rep}", f"/SoftpaqDownloadFolder:{rep}"], 3600)
        ok = code in (0, 256, 3010)
        return {"ok": ok, "neustart_noetig": True, "meldung": "HP-BIOS-Update vorbereitet, es wird beim Neustart eingespielt." if ok else f"HP Image Assistant meldet Code {code}.", "ausgabe": out[-800:]}
    if art == "lenovo":
        code, out = _run([exe, "/CM", "-search", "A", "-action", "INSTALL", "-includerebootpackages", "1,3,4", "-noicon", "-noreboot"], 3600)
        return {"ok": code == 0, "neustart_noetig": True, "meldung": "Lenovo-BIOS-Update vorbereitet." if code == 0 else f"Thin Installer meldet Code {code}.", "ausgabe": out[-800:]}
    return {"ok": False, "meldung": "Kein offizielles Hersteller-Werkzeug installiert."}


def _adm_reboot(a):
    return {"ok": True, "neustart": True, "meldung": "Neustart in 20 Sekunden.", "_reboot": ["shutdown", "/r", "/t", "20", "/c", "Jarvis: Neustart für die Diagnose"]}


ADMIN_OK = {
    "svc_start": _adm_svc_start, "chkdsk_scan": _adm_chkdsk_scan, "chkdsk_fix": _adm_chkdsk_fix, "sfc": _adm_sfc, "pnp": _adm_pnp,
    "wu_install": _adm_wu_install, "restore_point": _adm_restore_point, "win_temp": _adm_win_temp, "wu_cache": _adm_wu_cache,
    "cleanmgr": _adm_cleanmgr, "memtest": _adm_memtest, "uefi": _adm_uefi, "defender": _adm_defender, "reg_import": _adm_reg_import,
    "reg_delete": _adm_reg_delete, "startup_off": _adm_startup_off, "bitlocker": _adm_bitlocker, "bios_vendor": _adm_bios_vendor,
    "reboot": _adm_reboot, "boot_info": lambda a: _adm_boot_info(a), "bcd_export": lambda a: _adm_bcd_export(a),
    "bcd_import": lambda a: _adm_bcd_import(a), "boot_first": lambda a: _adm_boot_first(a), "bcdboot": lambda a: _adm_bcdboot(a),
    "fast_off": lambda a: _adm_fast_off(a), "re_on": lambda a: _adm_re_on(a), "zeit": lambda a: _adm_zeit(a),
    "dev_reinstall": lambda a: _adm_dev_reinstall(a), "dev_power": lambda a: _adm_dev_power(a), "dev_scan": lambda a: _adm_dev_scan(a),
    "svc_restart": lambda a: _adm_svc_restart(a),
}


def _admin_exec(action: str, args: dict) -> dict:
    fn = ADMIN_OK.get(action)
    if not fn:
        return {"fehler": f"Unbekannte Admin-Aktion {action}"}
    try:
        r = fn(args or {})
    except Exception as exc:  # noqa: BLE001
        return {"fehler": str(exc)[:300]}
    if r.get("_reboot"):
        _run(r.pop("_reboot"), 30)
    return r


def admin_status() -> dict:
    if not IS_WIN:
        return {"admin": _is_admin(), "helfer": False, "sudo": bool(_which("sudo")), "noetig": not _is_admin()}
    have = (ADMIN_DIR / "jarvis_diag.py").exists()
    ver = 0
    if have:
        m = re.search(r"^VERSION = (\d+)", (ADMIN_DIR / "jarvis_diag.py").read_text(encoding="utf-8", errors="ignore"), re.M)
        ver = int(m.group(1)) if m else 0
    code, _ = _run(["schtasks", "/query", "/tn", ADMIN_TASK], 20) if have else (1, "")
    py = (_load(ADMIN_DIR / "helfer.json") or {}).get("python") if have else None
    py_ok = not py or Path(py).exists()
    return {"admin": _is_admin(), "helfer": have and code == 0, "aktuell": ver == VERSION and py_ok, "version": ver}


def _status_merken(st: dict) -> None:
    """Admin-Helfer-Stand auch in der gespeicherten letzten Prüfung nachziehen (sonst zeigt das Fenster alten Stand)."""
    with _lock:
        d = _load(LAST_FILE)
        if d:
            d["adminhelfer"] = st
            _save(LAST_FILE, d)


def _uac_run(argv: list[str], wait: bool = True, timeout: float = 600) -> int:
    """Einmalig mit Windows-Abfrage als Administrator starten. Rückgabe: Exitcode (1223 = abgelehnt)."""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                    ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
                    ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
    params = subprocess.list2cmdline(argv[1:])
    sei = SEI(ctypes.sizeof(SEI), 0x40, None, "runas", argv[0], params, None, 0, None, None, None, None, 0, None, None)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        return ctypes.GetLastError() or 1223
    if not wait:
        return 0
    ctypes.windll.kernel32.WaitForSingleObject(sei.hProcess, int(timeout * 1000))
    code = wintypes.DWORD()
    ctypes.windll.kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(sei.hProcess)
    return int(code.value)


def _py_exe() -> str:
    exe = sys.executable
    if IS_WIN and exe.lower().endswith("python.exe") and Path(exe[:-10] + "pythonw.exe").exists():
        exe = exe[:-10] + "pythonw.exe"
    return exe


def admin_setup(entfernen: bool = False) -> dict:
    """Admin-Helfer einrichten (eine Windows-Abfrage). Danach laufen Admin-Reparaturen ohne Nachfrage."""
    if not IS_WIN:
        return {"fehler": "Unter Linux nutzt Jarvis root oder sudo. Für ohne Nachfrage: Jarvis als root laufen lassen oder sudo ohne Passwort für den Jarvis-Benutzer."}
    if not _is_admin():
        rc = _uac_run([_py_exe(), os.path.abspath(__file__), "--setup-admin" if not entfernen else "--remove-admin", os.environ.get("USERNAME", "")], True, 120)
        if rc == 1223:
            return {"fehler": "Die Windows-Abfrage wurde abgelehnt."}
        st = admin_status()
        _status_merken(st)
        if entfernen:
            return {"ok": True, "meldung": "Admin-Helfer entfernt. Admin-Reparaturen fragen wieder jedes Mal nach."} if not st["helfer"] else {"fehler": "Entfernen ging nicht."}
        return {"ok": True, "meldung": "Admin-Helfer eingerichtet. Ab jetzt reicht ein Klick."} if st["helfer"] else {"fehler": "Einrichten ging nicht (Code %d)." % rc}
    r = _setup_admin_elevated(os.environ.get("USERNAME", ""), entfernen)
    _status_merken(admin_status())
    return r


def _setup_admin_elevated(user: str, entfernen: bool = False) -> dict:
    if entfernen:
        _run(["schtasks", "/delete", "/tn", ADMIN_TASK, "/f"], 30)
        shutil.rmtree(ADMIN_DIR, ignore_errors=True)
        return {"ok": True}
    jobs = ADMIN_DIR / "auftraege"
    jobs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(os.path.abspath(__file__), ADMIN_DIR / "jarvis_diag.py")
    # Code nur für Administratoren änderbar, Auftragsordner für den Benutzer beschreibbar
    _run(["icacls", str(ADMIN_DIR), "/inheritance:r", "/grant:r", "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-545:(OI)(CI)RX"], 30)
    if user and _NAME_RE.match(user):
        _run(["icacls", str(jobs), "/grant", f"{user}:(OI)(CI)M"], 30)
    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Jarvis Gerätediagnose: führt die festen Reparaturen mit Administrator-Rechten aus, ohne jedes Mal zu fragen.</Description></RegistrationInfo>
  <Principals><Principal id="Author"><UserId>{os.environ.get('USERDOMAIN', '')}\\{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>Queue</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowStartOnDemand>true</AllowStartOnDemand><ExecutionTimeLimit>PT4H</ExecutionTimeLimit><Hidden>true</Hidden></Settings>
  <Actions Context="Author"><Exec><Command>{_py_exe()}</Command><Arguments>"{ADMIN_DIR / 'jarvis_diag.py'}" --admin-job "{jobs}"</Arguments></Exec></Actions>
</Task>"""
    xf = Path(tempfile.gettempdir()) / "jarvis-diag-task.xml"
    xf.write_text(xml, encoding="utf-16")
    _run(["schtasks", "/end", "/tn", ADMIN_TASK], 30)  # hängenden alten Helfer beenden, sonst blockiert er alle neuen Aufträge
    code, out = _run(["schtasks", "/create", "/tn", ADMIN_TASK, "/xml", str(xf), "/f"], 30)
    xf.unlink(missing_ok=True)
    try:
        (ADMIN_DIR / "helfer.json").write_text(json.dumps({"python": _py_exe(), "version": VERSION, "zeit": time.time()}), encoding="utf-8")
    except OSError:
        pass
    return {"ok": code == 0, "meldung": out[-200:]}


def _run_job_dir(folder: Path) -> None:
    """Im Admin-Kontext: alle Aufträge im Ordner abarbeiten (nur ADMIN_OK)."""
    global PROGRESS
    for alt in folder.glob("*.lebt"):  # Reste eines abgestürzten Helfers (es läuft immer nur einer)
        try:
            if time.time() - alt.stat().st_mtime > 120:
                alt.unlink()
        except OSError:
            pass
    for f in sorted(folder.glob("*.auftrag.json")):
        try:
            job = json.loads(f.read_text(encoding="utf-8"))
            f.unlink()
        except Exception:  # noqa: BLE001
            continue
        jid = re.sub(r"[^a-f0-9]", "", str(job.get("id", "")))[:32] or uuid.uuid4().hex
        pf = folder / f"{jid}.fortschritt.json"

        def _fw(text, pr, pf=pf):  # Fortschritt für das Fenster (Jarvis liest die Datei mit)
            try:
                pf.write_text(json.dumps({"schritt": str(text)[:120], "p": int(pr)}), encoding="utf-8")
            except OSError:
                pass
        PROGRESS = _fw
        lebt, ende = folder / f"{jid}.lebt", threading.Event()

        def _puls(lebt=lebt, ende=ende):  # Lebenszeichen: bleibt es aus, wartet Jarvis nicht weiter
            n = 0
            while not ende.is_set():
                n += 1
                try:
                    lebt.write_text(str(n), encoding="utf-8")
                except OSError:
                    pass
                ende.wait(2)
        th = threading.Thread(target=_puls, daemon=True)
        th.start()
        try:
            try:
                res = _admin_exec(str(job.get("aktion", "")), job.get("args") if isinstance(job.get("args"), dict) else {})
            finally:
                PROGRESS = None
                pf.unlink(missing_ok=True)
            (folder / f"{jid}.ergebnis.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        finally:
            ende.set()
            th.join(5)
            lebt.unlink(missing_ok=True)


ADMIN_TAKT = 1.0     # Sekunden zwischen zwei Blicken in den Auftragsordner
ADMIN_START_S = 45   # so lange darf der Helfer brauchen, bis er einen Auftrag annimmt
ADMIN_UAC_S = 150    # nach der Windows-Abfrage (richtet den Helfer evtl. erst neu ein)
ADMIN_STILL_S = 60   # so lange darf das Lebenszeichen ausbleiben


def _schritt(text: str) -> None:
    j = getattr(_tl, "job", None)
    if j is not None:
        j["schritt"] = text


def _admin_warten(folder: Path, jid: str, timeout: float, start_s: float, neustart=None) -> dict:
    """Auf das Ergebnis des Admin-Helfers warten. Merkt, wenn er nicht anfängt oder mittendrin verschwindet, statt stundenlang zu warten.
    Gezählt wird in Takten, nicht nach der Uhr: Standby und Uhr-Sprünge (Uhrzeit-Abgleich!) lösen so keinen Fehlalarm aus."""
    auf_f, res_f, prog_f = (folder / f"{jid}.{x}.json" for x in ("auftrag", "ergebnis", "fortschritt"))
    j = getattr(_tl, "job", None)
    name = (j or {}).get("schritt") or ""
    puls: dict[str, tuple[str, float]] = {}   # Datei -> (letzter Stand, wann zuletzt geändert)
    t, start_t, angenommen = 0.0, 0.0, False

    def zurueckziehen():  # sonst führt der Helfer den alten Auftrag später noch aus
        try:
            auf_f.unlink()
        except OSError:
            pass
    while t < timeout:
        if j is not None and j.get("stopp"):
            zurueckziehen()
            raise Abgebrochen("Abgebrochen. Ein schon begonnener Schritt läuft am Gerät evtl. noch zu Ende.")
        try:
            pr = json.loads(prog_f.read_text(encoding="utf-8")) if prog_f.exists() else None
            if pr:
                _prog(str(pr.get("schritt") or ""), int(pr.get("p") or 0))
        except (OSError, ValueError):
            pass
        if res_f.exists():
            time.sleep(0.2)
            try:
                r = json.loads(res_f.read_text(encoding="utf-8"))
                res_f.unlink()
                return r
            except Exception:  # noqa: BLE001
                pass
        for f in folder.glob("*.lebt"):
            try:
                stand = f.read_text(encoding="utf-8")
            except OSError:
                continue
            if stand and stand != (puls.get(f.name) or ("",))[0]:
                puls[f.name] = (stand, t)
        if not angenommen and (f"{jid}.lebt" in puls or not auf_f.exists()):
            angenommen, start_t = True, t
            _schritt(name)
        if angenommen:
            if t - max(start_t, puls.get(f"{jid}.lebt", ("", 0.0))[1]) > ADMIN_STILL_S:
                return {"fehler": "Der Admin-Helfer hat mittendrin aufgehört und kein Ergebnis geliefert. Bitte noch einmal versuchen. Klappt es wieder nicht: PC neu starten."}
        elif any(t - w <= ADMIN_STILL_S and w > 0 for _, w in puls.values()):
            start_t = t   # Helfer arbeitet noch an einer anderen Reparatur: anstellen
            _schritt("Wartet, bis eine andere Reparatur fertig ist")
        elif t - start_t > start_s:
            if neustart is None or not neustart():
                zurueckziehen()
                return {"fehler": "Der Admin-Helfer hat nicht angefangen, es wurde nichts geändert. Bitte den PC neu starten und noch einmal versuchen."}
            neustart, start_t = None, t
        time.sleep(ADMIN_TAKT)
        t += ADMIN_TAKT
    zurueckziehen()
    return {"fehler": "Die Admin-Aktion hat nicht rechtzeitig geantwortet."}


def admin_call(action: str, args: dict, timeout: float = 4 * 3600) -> dict:
    """Admin-Aktion ausführen: direkt (schon Admin/root), über den Helfer (ohne Nachfrage) oder einmalig mit Windows-Abfrage."""
    if action not in ADMIN_OK:
        return {"fehler": "Unbekannte Admin-Aktion"}
    if _is_admin():
        return _admin_exec(action, args)
    if not IS_WIN:
        return {"fehler": "Braucht root-Rechte. Jarvis läuft hier als normaler Benutzer."}
    jid = uuid.uuid4().hex
    st = admin_status()
    if st["helfer"] and st["aktuell"]:
        folder = ADMIN_DIR / "auftraege"
        (folder / f"{jid}.auftrag.json").write_text(json.dumps({"id": jid, "aktion": action, "args": args}), encoding="utf-8")
        code, out = _run(["schtasks", "/run", "/tn", ADMIN_TASK], 30)
        if code:
            (folder / f"{jid}.auftrag.json").unlink(missing_ok=True)
            return {"fehler": "Admin-Helfer ließ sich nicht starten: " + out[-200:]}
        start_s = ADMIN_START_S

        def neustart() -> bool:  # hängt noch ein alter Helfer, stellt Windows neue Starts nur an: alten beenden, neu starten
            _run(["schtasks", "/end", "/tn", ADMIN_TASK], 30)
            return _run(["schtasks", "/run", "/tn", ADMIN_TASK], 30)[0] == 0
    else:
        folder = Path(tempfile.mkdtemp(prefix="jarvis-diag-"))
        (folder / f"{jid}.auftrag.json").write_text(json.dumps({"id": jid, "aktion": action, "args": args}), encoding="utf-8")
        # Helfer war schon eingerichtet, ist aber veraltet: dieselbe eine Windows-Abfrage erneuert ihn gleich mit,
        # danach fragt Windows wieder nicht mehr.
        pre = ["--setup-admin", os.environ.get("USERNAME", "")] if st["helfer"] else []
        name = (getattr(_tl, "job", None) or {}).get("schritt") or ""
        _schritt("Am PC die Windows-Abfrage mit „Ja“ bestätigen")
        rc = _uac_run([_py_exe(), os.path.abspath(__file__), *pre, "--admin-job", str(folder)], False)
        _schritt(name)
        start_s, neustart = ADMIN_UAC_S, None
        if rc and rc != 1223:
            return {"fehler": f"Windows konnte den Admin-Schritt nicht starten (Code {rc})."}
        if rc == 1223:
            return {"fehler": "Die Windows-Abfrage wurde abgelehnt. Tipp: einmal „Admin-Helfer einrichten“, dann fragt Windows nicht mehr."}
    return _admin_warten(folder, jid, timeout, start_s, neustart)


# ====================================================================== Windows: Daten sammeln
_WIN_PS = r"""
$o=@{}
function D($x){ if($x){ try{ return ([datetime]$x).ToString('yyyy-MM-ddTHH:mm:ss') }catch{ return "$x" } } }
$os=Get-CimInstance Win32_OperatingSystem
$o.os=@{cap=$os.Caption;ver=$os.Version;build=$os.BuildNumber;boot=(D $os.LastBootUpTime);ram=$os.TotalVisibleMemorySize;free=$os.FreePhysicalMemory;arch=$os.OSArchitecture}
$o.ubr=(Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion').UBR
$o.disp=(Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion').DisplayVersion
$o.cpu=@(Get-CimInstance Win32_Processor | %{@{name=$_.Name.Trim();cores=$_.NumberOfCores;threads=$_.NumberOfLogicalProcessors;load=$_.LoadPercentage;virt=$_.VirtualizationFirmwareEnabled}})
$cs=Get-CimInstance Win32_ComputerSystem
$o.cs=@{herst=$cs.Manufacturer;modell=$cs.Model;typ=$cs.PCSystemType;hyper=$cs.HypervisorPresent}
$b=Get-CimInstance Win32_BIOS
$o.bios=@{herst=$b.Manufacturer;ver=$b.SMBIOSBIOSVersion;datum=(D $b.ReleaseDate);name=$b.Name}
$bb=Get-CimInstance Win32_BaseBoard
$o.board=@{herst=$bb.Manufacturer;prod=$bb.Product}
$o.ramsticks=@(Get-CimInstance Win32_PhysicalMemory | %{@{cap=$_.Capacity;speed=$_.ConfiguredClockSpeed;herst=$_.Manufacturer;teil="$($_.PartNumber)".Trim()}})
$o.disks=@(Get-PhysicalDisk | %{@{id=$_.DeviceId;name=$_.FriendlyName;media="$($_.MediaType)";bus="$($_.BusType)";health="$($_.HealthStatus)";op="$($_.OperationalStatus)";size=$_.Size}})
$o.rel=@(Get-PhysicalDisk | %{ $r=$_ | Get-StorageReliabilityCounter; if($r){@{id=$_.DeviceId;temp=$r.Temperature;tmax=$r.TemperatureMax;wear=$r.Wear;rerr=$r.ReadErrorsUncorrected;rtot=$r.ReadErrorsTotal;werr=$r.WriteErrorsUncorrected;hours=$r.PowerOnHours}} })
$o.smart=@(Get-CimInstance -Namespace root\wmi MSStorageDriver_FailurePredictStatus | %{@{inst=$_.InstanceName;fail=$_.PredictFailure;grund=$_.Reason}})
$o.vols=@(Get-Volume | ?{$_.DriveLetter} | %{@{lw="$($_.DriveLetter)";label=$_.FileSystemLabel;fs=$_.FileSystem;size=$_.Size;frei=$_.SizeRemaining;health="$($_.HealthStatus)";typ="$($_.DriveType)"}})
$o.dirty=@(Get-Volume | ?{$_.DriveLetter -and $_.FileSystem -eq 'NTFS'} | %{ $q=(fsutil dirty query "$($_.DriveLetter):" 2>$null) -join ' '; @{lw="$($_.DriveLetter)";d=$q} })
$o.pnp=@(Get-CimInstance Win32_PnPEntity | ?{ $_.ConfigManagerErrorCode -ne 0 -and $_.ConfigManagerErrorCode -ne 22 } | %{@{name=$_.Name;id=$_.PNPDeviceID;code=$_.ConfigManagerErrorCode;klasse=$_.PNPClass}})
$o.drv=@(Get-CimInstance Win32_PnPSignedDriver | ?{$_.DeviceName -and $_.DriverDate} | Sort-Object DriverDate | Select-Object -First 400 | %{@{name=$_.DeviceName;ver=$_.DriverVersion;datum=(D $_.DriverDate);herst=$_.DriverProviderName;klasse=$_.DeviceClass}})
$o.bat=@(Get-CimInstance Win32_Battery | %{@{name=$_.Name;proz=$_.EstimatedChargeRemaining;st=$_.BatteryStatus}})
$o.batfull=@(Get-CimInstance -Namespace root\wmi BatteryFullChargedCapacity | %{$_.FullChargedCapacity})
$o.batdesign=@(Get-CimInstance -Namespace root\wmi BatteryStaticData | %{$_.DesignedCapacity})
$o.batcycle=@(Get-CimInstance -Namespace root\wmi BatteryCycleCount | %{$_.CycleCount})
$o.ac=@(Get-CimInstance -Namespace root\wmi BatteryStatus | %{$_.PowerOnline})
$o.lhm=@(foreach($ns in 'root\LibreHardwareMonitor','root\OpenHardwareMonitor'){ Get-CimInstance -Namespace $ns -ClassName Sensor -EA 0 | ?{ $_.SensorType -in 'Voltage','Fan','Temperature' } | %{@{t="$($_.SensorType)";n="$($_.Name)";v=[double]$_.Value;mn=[double]$_.Min;mx=[double]$_.Max;hw="$($_.Parent)"}} })
$o.lhmexe=(Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\LibreHardwareMonitor*\LibreHardwareMonitor.exe","$env:ProgramFiles\LibreHardwareMonitor\LibreHardwareMonitor.exe" -EA 0 | select -First 1).FullName
$o.kuehl="$(powercfg /qh scheme_current sub_processor SYSCOOLPOL)"
$o.temp=@(Get-CimInstance -Namespace root\wmi MSAcpi_ThermalZoneTemperature | %{@{name=$_.InstanceName;c=[math]::Round($_.CurrentTemperature/10-273.15,1)}})
$o.fw=$env:firmware_type
try{ $o.sb = Confirm-SecureBootUEFI }catch{ $o.sb = "$($_.Exception.Message)" }
$t=Get-CimInstance -Namespace root\cimv2\security\microsofttpm -ClassName Win32_Tpm
if($t){ $o.tpm=@{an=$t.IsEnabled_InitialValue;aktiv=$t.IsActivated_InitialValue;ver=$t.SpecVersion} }
$o.bl=@(Get-CimInstance -Namespace root\cimv2\Security\MicrosoftVolumeEncryption Win32_EncryptableVolume | %{@{lw=$_.DriveLetter;schutz=$_.ProtectionStatus}})
$imp='Spooler','WSearch','Winmgmt','EventLog','Dnscache','Dhcp','Audiosrv','AudioEndpointBuilder','WinDefend','mpssvc','BFE','Schedule','LanmanWorkstation','nsi','CryptSvc','wscsvc','Themes','ProfSvc','SamSs','PlugPlay','RpcSs','Power','UserManager','Wcmsvc','WlanSvc','SecurityHealthService'
$o.svc=@(Get-CimInstance Win32_Service -Filter "StartMode='Auto' AND State<>'Running'" | %{ $tr=Test-Path "HKLM:\SYSTEM\CurrentControlSet\Services\$($_.Name)\TriggerInfo"; @{name=$_.Name;anz=$_.DisplayName;exit=$_.ExitCode;trig=$tr;wichtig=($imp -contains $_.Name)} })
$o.startup=@(Get-CimInstance Win32_StartupCommand | %{@{name=$_.Name;cmd=$_.Command;ort=$_.Location;user=$_.User}})
$appr=@{}
foreach($k in 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run','HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run','HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder','HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run32'){ $p=Get-ItemProperty $k; if($p){ $p.PSObject.Properties | ?{$_.Name -notlike 'PS*'} | %{ $appr[$_.Name]=[int]($_.Value[0]) } } }
$o.appr=$appr
$st=(Get-Date).AddDays(-7)
$o.ev=@(Get-WinEvent -FilterHashtable @{LogName='System','Application';Level=1,2;StartTime=$st} -MaxEvents 600 | %{@{p=$_.ProviderName;id=$_.Id;lv=$_.Level;t=(D $_.TimeCreated);log=$_.LogName;m=("$($_.Message)" -split "`n")[0].Trim();a=@($_.Properties | select -First 4 | %{ "$($_.Value)".Substring(0,[math]::Min(120,"$($_.Value)".Length)) })}})
$o.svcall=@(Get-CimInstance Win32_Service | %{ $x="$($_.PathName)"; $e=if($x -match '^"([^"]+)"'){$matches[1]}elseif($x -match '^(.+?\.exe)'){$matches[1]}else{$x}; @{n=$_.Name;d=$_.DisplayName;s=$_.StartMode;st=$_.State;p=$x.Substring(0,[math]::Min(200,$x.Length));ex=[bool]($e -and (Test-Path -LiteralPath ([Environment]::ExpandEnvironmentVariables($e)) -EA 0))} })
$o.corprof=@{}; foreach($sc in 'Machine','User'){ foreach($v in 'COR_ENABLE_PROFILING','COR_PROFILER','COR_PROFILER_PATH','COR_PROFILER_PATH_32','COR_PROFILER_PATH_64'){ $w=[Environment]::GetEnvironmentVariable($v,$sc); if($w){ $o.corprof["$sc|$v"]=$w } } }
$o.whea=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-WHEA-Logger';StartTime=(Get-Date).AddDays(-30)} -MaxEvents 50 | %{@{id=$_.Id;lv=$_.Level;t=(D $_.TimeCreated);m=("$($_.Message)" -split "`n")[0].Trim()}})
$o.memres=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-MemoryDiagnostics-Results'} -MaxEvents 4 | %{@{id=$_.Id;t=(D $_.TimeCreated);m=("$($_.Message)" -split "`n")[0].Trim()}})
$o.bsod=@(Get-WinEvent -FilterHashtable @{LogName='System';Id=1001;StartTime=(Get-Date).AddDays(-30)} -MaxEvents 20 -EA 0 | ?{$_.ProviderName -match 'WER-SystemErrorReporting|BugCheck'} | %{@{t=(D $_.TimeCreated);m=("$($_.Message)" -split "`n")[0].Trim();a=@($_.Properties | select -First 2 | %{"$($_.Value)"})}})
$o.dumps=@(Get-ChildItem "$env:SystemRoot\Minidump\*.dmp" -EA 0 | sort LastWriteTime -Desc | select -First 6 | %{@{n=$_.Name;t=(D $_.LastWriteTime);kb=[int]($_.Length/1KB)}})
$o.chk=@(Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Wininit','Chkdsk'} -MaxEvents 1 | %{@{id=$_.Id;t=(D $_.TimeCreated);m="$($_.Message)".Substring(0,[math]::Min(900,"$($_.Message)".Length))}})
$rb=@()
if(Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'){ $rb+='Windows-Komponenten' }
if(Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'){ $rb+='Windows Update' }
if((Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager').PendingFileRenameOperations){ $rb+='Dateien warten auf Neustart' }
$o.reboot=$rb
$m=Get-MpComputerStatus
if($m){ $o.def=@{an=$m.AntivirusEnabled;rt=$m.RealTimeProtectionEnabled;alt=$m.AntivirusSignatureAge;scan=$m.QuickScanAge;dienst=$m.AMServiceEnabled} }
$o.av=@(Get-CimInstance -Namespace root\SecurityCenter2 AntiVirusProduct | %{@{name=$_.displayName;st=$_.productState}})
$o.fwp=@(Get-NetFirewallProfile | %{@{name="$($_.Name)";an="$($_.Enabled)"}})
$o.power=(powercfg /getactivescheme) -join ' '
$o.sr=@(Get-CimInstance -Namespace root\default SystemRestore | Sort-Object SequenceNumber -Descending | Select-Object -First 3 | %{@{n=$_.Description;t=$_.CreationTime}})
$o.admin=([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$o.act=@(Get-CimInstance SoftwareLicensingProduct -Filter "PartialProductKey IS NOT NULL AND Name LIKE 'Windows%'" | %{$_.LicenseStatus})
$o | ConvertTo-Json -Depth 5 -Compress
"""

_WU_SEARCH = r"""
$s=New-Object -ComObject Microsoft.Update.Session;$q=$s.CreateUpdateSearcher();$out=@()
foreach($typ in 'Software','Driver'){ try{ $r=$q.Search("IsInstalled=0 and IsHidden=0 and Type='$typ'")
 foreach($u in $r.Updates){ $sec=@($u.Categories | ?{ $_.Name -match 'Security|Sicherheit|Critical|Kritisch' }).Count -gt 0
  $out+=@{t=$u.Title;typ=$typ;sec=$sec;kb=@($u.KBArticleIDs|%{"$_"});fw=("$($u.DriverClass)" -match 'Firmware' -or $u.Title -match 'BIOS|UEFI|Firmware');mb=[math]::Round($u.MaxDownloadSize/1MB);neu=$u.RebootRequired} } }catch{} }
$h=$q.QueryHistory(0,1)|%{ ([datetime]$_.Date).ToString('yyyy-MM-ddTHH:mm:ss') }
@{u=$out;last=$h}|ConvertTo-Json -Depth 4 -Compress
"""


def _win_junk_sets() -> dict:
    """Datenmüll-Orte unter Windows: {schluessel: (name, [pfade], admin, nur_aelter_als_tage)}"""
    la = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local"))
    sr = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    tmp = Path(os.environ.get("TEMP", la / "Temp"))
    br = []
    for b in ("Google/Chrome", "Microsoft/Edge", "BraveSoftware/Brave-Browser", "Vivaldi", "Opera Software/Opera Stable"):
        for prof in glob.glob(str(la / b / "User Data" / "*")) + [str(la / b)]:
            for c in ("Cache", "Code Cache", "GPUCache", "Service Worker/CacheStorage"):
                p = Path(prof) / c
                if p.is_dir():
                    br.append(p)
    br += [Path(p) for p in glob.glob(str(la / "Mozilla" / "Firefox" / "Profiles" / "*" / "cache2"))]
    return {
        "temp": ("Temporäre Dateien (Benutzer)", [tmp], False, 2),
        "browser": ("Browser-Cache", br, False, 0),
        "crash": ("Absturzberichte und Speicherabbilder", [la / "CrashDumps", Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows/WER/ReportArchive",
                                                         Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows/WER/ReportQueue", sr / "Minidump"], False, 0),
        "thumbs": ("Miniaturansichten-Cache", [Path(p) for p in glob.glob(str(la / "Microsoft/Windows/Explorer/thumbcache_*.db"))], False, 0),
        "shader": ("Grafik-Shader-Cache", [la / "D3DSCache", la / "NVIDIA/DXCache", la / "AMD/DxCache"], False, 0),
        "wintemp": ("Temporäre Dateien (Windows)", [sr / "Temp"], True, 2),
        "wucache": ("Windows-Update-Downloads", [sr / "SoftwareDistribution/Download"], True, 0),
    }


def _junk_entries(paths, older_days: float) -> list[str]:
    """Einträge eines Müll-Ordners (Ordnerinhalt, nicht der Ordner selbst)."""
    out = []
    cut = time.time() - older_days * 86400
    for p in paths:
        p = Path(p)
        if p.is_file():
            out.append(str(p))
            continue
        if not p.is_dir():
            continue
        try:
            for e in p.iterdir():
                try:
                    if older_days and e.stat().st_mtime > cut:
                        continue
                except OSError:
                    continue
                out.append(str(e))
        except OSError:
            pass
    return out


def _recycle_bin_size() -> int:
    if IS_WIN:
        tot = 0
        for v in "CDEFGH":
            if os.path.exists(f"{v}:\\$Recycle.Bin"):
                tot += _dir_size([f"{v}:\\$Recycle.Bin"], 3)[0]
        return tot
    return _dir_size([Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "Trash"], 3)[0]


def _win_vendor_url(herst: str, board: str, modell: str) -> str:
    h = (herst or "").lower()
    q = f"{board or modell} BIOS".strip()
    if "asus" in h:
        return f"https://www.asus.com/de/supportonly/{board}/helpdesk_bios/" if board else "https://www.asus.com/de/support/"
    if "micro-star" in h or "msi" in h:
        return f"https://de.msi.com/search/{board}"
    if "gigabyte" in h:
        return f"https://www.gigabyte.com/de/Search?kw={board}"
    if "asrock" in h:
        return "https://www.asrock.com/support/index.de.asp"
    if "dell" in h:
        return "https://www.dell.com/support/home/de-de"
    if "hp" in h or "hewlett" in h:
        return "https://support.hp.com/de-de/drivers"
    if "lenovo" in h:
        return "https://pcsupport.lenovo.com/de/de/"
    if "acer" in h:
        return "https://www.acer.com/de-de/support"
    if "microsoft" in h:
        return "https://support.microsoft.com/de-de/surface/download-drivers-and-firmware-for-surface"
    from urllib.parse import quote_plus  # noqa: PLC0415
    return "https://www.google.com/search?q=" + quote_plus(f"{herst} {q} download")


# ====================================================================== Windows: Prüfpunkte
_PNP_CODES = {1: "nicht richtig eingerichtet", 3: "Treiber beschädigt oder zu wenig Speicher", 10: "Gerät kann nicht starten", 12: "keine freien Ressourcen",
              18: "Treiber muss neu installiert werden", 19: "Registry-Eintrag beschädigt", 21: "wird entfernt", 24: "nicht vorhanden oder nicht erkannt",
              28: "kein Treiber installiert", 31: "Treiber lässt sich nicht laden", 32: "Treiberdienst deaktiviert", 37: "Treiber meldet Fehler",
              39: "Treiber beschädigt oder fehlt", 41: "Treiber geladen, Gerät nicht gefunden", 43: "Windows hat das Gerät angehalten (meldet Probleme)",
              45: "Gerät nicht angeschlossen", 48: "Treiber gesperrt (Kompatibilität)", 52: "Treiber-Signatur ungültig"}
_EV_NAMES = {("Microsoft-Windows-Kernel-Power", 41): "PC war plötzlich aus (Strom, Netzteil oder Absturz)",
             ("EventLog", 6008): "Unerwartet heruntergefahren", ("Microsoft-Windows-WER-SystemErrorReporting", 1001): "Bluescreen (Absturz)",
             ("BugCheck", 1001): "Bluescreen (Absturz)", ("disk", 7): "Defekter Block auf einer Festplatte", ("disk", 51): "Fehler beim Schreiben auf Festplatte",
             ("disk", 11): "Controller-Fehler an einer Festplatte", ("Ntfs", 55): "Dateisystem beschädigt", ("Ntfs", 98): "Dateisystem muss geprüft werden",
             ("Microsoft-Windows-Ntfs", 55): "Dateisystem beschädigt", ("Microsoft-Windows-Ntfs", 98): "Dateisystem muss geprüft werden",
             ("volmgr", 161): "Speicherabbild konnte nicht geschrieben werden", ("Display", 4101): "Grafiktreiber reagierte nicht mehr und wurde neu gestartet",
             ("nvlddmkm", 13): "NVIDIA-Grafiktreiber-Fehler", ("Microsoft-Windows-WHEA-Logger", 18): "Schwerer Hardware-Fehler (CPU/RAM)",
             ("Microsoft-Windows-WHEA-Logger", 17): "Korrigierter Hardware-Fehler (PCIe)", ("Microsoft-Windows-WHEA-Logger", 19): "Korrigierter Hardware-Fehler",
             ("Application Error", 1000): "Programm abgestürzt", ("Application Hang", 1002): "Programm reagierte nicht mehr",
             ("Service Control Manager", 7031): "Dienst unerwartet beendet", ("Service Control Manager", 7000): "Dienst startete nicht",
             ("Service Control Manager", 7023): "Dienst mit Fehler beendet", ("Service Control Manager", 7034): "Dienst unerwartet beendet",
             ("Microsoft-Windows-DistributedCOM", 10016): None, ("Microsoft-Windows-DistributedCOM", 10010): None}


def _win_collect(tief: bool) -> tuple[dict, dict, dict]:
    res: dict = {}

    def wu():
        res["wu"] = _psj(_WU_SEARCH, 150 if tief else 75) or {}

    def sb():
        res["sb"] = _psj(_SB_PS, 120) or {}

    t = threading.Thread(target=wu, daemon=True)
    t.start()
    t2 = threading.Thread(target=sb, daemon=True)
    t2.start()
    _prog("Lese Hardware, BIOS, Treiber und Ereignisse…", 10)
    d = _psj(_WIN_PS, 150) or {}
    _prog("Lese Startreihenfolge, Bildschirme und Taskleiste…", 50)
    t2.join(130)
    d["_sb"] = res.get("sb") or {}
    d["_boot"] = _boot_admin_info(bool(d.get("admin")))
    _prog("Messe Datenmüll…", 55)
    junk = {}
    for k, (name, paths, adm, older) in _win_junk_sets().items():
        junk[k] = _dir_size(paths, 4, older)
    junk["bin"] = (_recycle_bin_size(), 0)
    _prog("Suche Windows-Updates…", 75)
    t.join(160 if tief else 80)
    return d, res.get("wu") or {"fehlt": True}, junk


def _orphans(startup: list) -> list[dict]:
    out = []
    for s in startup:
        cmd = str(s.get("cmd") or "")
        m = re.match(r'^\s*"([^"]+)"', cmd) or re.match(r"^\s*(\S+\.(?:exe|bat|cmd|lnk|vbs))", cmd, re.I)
        if not m:
            continue
        exe = os.path.expandvars(m.group(1))
        if not re.match(r"^[A-Za-z]:\\", exe) or os.path.exists(exe):
            continue
        out.append({"name": s.get("name"), "cmd": cmd, "ort": s.get("ort"), "exe": exe})
    return out


def _win_scan(tief: bool) -> dict:
    d, wu, junk = _win_collect(tief)
    _prog("Werte aus…", 90)
    pts: list[dict] = []
    admin = bool(d.get("admin"))
    os_ = d.get("os") or {}
    cs, bios, board = d.get("cs") or {}, d.get("bios") or {}, d.get("board") or {}
    cpu = (_lst(d.get("cpu")) or [{}])[0]
    ram_gb = round(float(os_.get("ram") or 0) / 1024 / 1024)
    is_lap = cs.get("typ") == 2 or bool(_lst(d.get("bat")))

    # --- Laufwerke
    rel = {str(r.get("id")): r for r in _lst(d.get("rel"))}
    smart_fail = any(s.get("fail") for s in _lst(d.get("smart")))
    for dk in _lst(d.get("disks")):
        r = rel.get(str(dk.get("id"))) or {}
        size = _gb(dk.get("size") or 0)
        kind = "SSD" if "SSD" in str(dk.get("media")) or "NVMe" in str(dk.get("bus")) else "Festplatte" if "HDD" in str(dk.get("media")) else str(dk.get("bus") or "Laufwerk")
        bad = str(dk.get("health")) not in ("Healthy", "0", "") or (smart_fail and len(_lst(d.get("disks"))) == 1)
        warn = str(dk.get("health")) == "Warning" or (r.get("wear") or 0) >= 80 or (r.get("rerr") or 0) > 0 or (r.get("werr") or 0) > 0
        vals = [f"Zustand: {'gut' if not bad and not warn else dk.get('health')}"]
        if r.get("wear") is not None:
            vals.append(f"Verschleiß {r['wear']} %")
        if r.get("temp"):
            vals.append(f"{r['temp']} °C")
        if r.get("rerr") or r.get("werr"):
            vals.append(f"{(r.get('rerr') or 0) + (r.get('werr') or 0)} nicht behebbare Fehler")
        det = [f"Bus: {dk.get('bus')} · Typ: {kind} · Größe: {size}", f"Betriebszustand: {dk.get('op')}"]
        if r.get("hours"):
            det.append(f"Betriebsstunden: {r['hours']:,} h (≈ {r['hours'] / 8760:.1f} Jahre)".replace(",", "."))
        if r.get("tmax"):
            det.append(f"Höchsttemperatur bisher: {r['tmax']} °C")
        if not r and not admin:
            det.append("SMART-Details (Fehler, Verschleiß, Temperatur) gibt Windows nur mit Administrator-Rechten heraus.")
        pts.append(P(f"disk:{dk.get('id')}", "hardware", f"Laufwerk: {dk.get('name')} ({kind}, {size})", "fehler" if bad else "warn" if warn else "ok", " · ".join(vals),
                     "Das Laufwerk meldet Probleme. Daten darauf können verloren gehen: wichtige Dateien jetzt sichern." if bad or warn else "",
                     det, [], "Daten sichern und das Laufwerk bald ersetzen." if bad else ""))
    for v in _lst(d.get("dirty")):
        q = str(v.get("d") or "")
        if re.search(r"dirty|fehlerhaft", q, re.I) and not re.search(r"\bnot\b|nicht", q, re.I):
            pts.append(P(f"dirty:{v['lw']}", "hardware", f"Dateisystem {v['lw']}: als fehlerhaft markiert", "fehler", "Windows will das Laufwerk prüfen",
                         "Windows hat Fehler im Dateisystem bemerkt.", [], [
                             F("scan", "Laufwerk prüfen (nur lesen)", "gering", f"Startet „chkdsk {v['lw']}: /scan“: prüft das Dateisystem, ohne etwas zu ändern.",
                               "Kein Datenrisiko. Das Laufwerk ist während der Prüfung stark beschäftigt.", "", admin=True, dauer="5–40 Minuten"),
                             F("fix", "Dateisystem reparieren", "hoch", f"Plant „chkdsk {v['lw']}: /f /r“ für den nächsten Neustart: repariert das Dateisystem und sucht defekte Sektoren.",
                               "Bei einem beschädigten Laufwerk kann die Reparatur Dateien verschieben (Ordner found.000) oder unlesbar machen. Bricht der Strom ab, kann das Laufwerk unbrauchbar werden. Vorher wichtige Daten sichern!",
                               "Windows legt vorher einen Wiederherstellungspunkt an. Eine Kopie der Daten macht Jarvis nicht.", admin=True, neustart=True, dauer="30 Minuten bis 3 Stunden")]))
    # chkdsk für jedes feste Laufwerk anbieten (an den Laufwerk-Punkten)
    fixed = [v for v in _lst(d.get("vols")) if str(v.get("typ")) == "Fixed" and v.get("fs") in ("NTFS", "ReFS")]
    if fixed:
        lws = ", ".join(f"{v['lw']}:" for v in fixed)
        for p in [p for p in pts if p["id"].startswith("disk:")][:1]:
            p["fixes"] = [F(f"scan-{v['lw']}", f"Laufwerk {v['lw']}: prüfen (nur lesen)", "gering", f"Startet „chkdsk {v['lw']}: /scan“: prüft das Dateisystem online, ohne etwas zu ändern.",
                            "Kein Datenrisiko. Das Laufwerk ist während der Prüfung stark beschäftigt, der PC kann langsamer sein.", "", admin=True, dauer="5–40 Minuten") for v in fixed[:4]]
            p["details"].append(f"Feste Laufwerke: {lws}")

    # --- RAM
    sticks = _lst(d.get("ramsticks"))
    whea = _lst(d.get("whea"))
    whea_bad = [w for w in whea if int(w.get("lv") or 4) <= 2]
    memres = (_lst(d.get("memres")) or [None])[0]
    free_gb = float(os_.get("free") or 0) / 1024 / 1024
    used = 100 - round(100 * float(os_.get("free") or 0) / max(1.0, float(os_.get("ram") or 1)))
    mt_bad = bool(memres) and int(memres.get("id") or 0) in (1102, 1202)
    st = "fehler" if whea_bad or mt_bad else "warn" if used >= 90 else "ok"
    det = [f"{len(sticks)} Riegel: " + ", ".join(f"{round(int(s.get('cap') or 0) / 1024 ** 3)} GB {s.get('speed') or '?'} MHz {s.get('teil') or ''}".strip() for s in sticks)] if sticks else []
    if memres:
        det.append(f"Letzter Speichertest {_de(_date(memres.get('t')))}: {memres.get('m')}")
    det += [f"Hardware-Fehler {_de(_date(w.get('t')))}: {w.get('m')}" for w in whea_bad[:5]]
    pts.append(P("ram", "hardware", f"Arbeitsspeicher {ram_gb} GB", st, f"{used} % belegt · {free_gb:.1f} GB frei · {'%d schwere Hardware-Fehler' % len(whea_bad) if whea_bad else 'keine Speicherfehler'} in 30 Tagen",
                 "Der letzte Speichertest hat Fehler im Arbeitsspeicher gefunden." if mt_bad else
                 "Windows hat schwere Hardware-Fehler gemeldet. Das kann am RAM, am Prozessor oder an Übertaktung (XMP/EXPO) liegen." if whea_bad else "",
                 det, [F("memtest", "Speichertest beim nächsten Neustart", "mittel", "Plant die Windows-Speicherdiagnose und startet den PC neu. Der Test läuft vor Windows, etwa 15–30 Minuten. Danach zeigt Jarvis das Ergebnis.",
                         "Offene Programme werden geschlossen, Ungespeichertes geht verloren. Während des Tests ist der PC nicht nutzbar.", "", admin=True, neustart=True, dauer="15–30 Minuten")],
                 "Bei Fehlern: Übertaktung (XMP/EXPO) im BIOS testweise ausschalten, Riegel einzeln testen."))

    # --- Temperaturen
    temps = [t for t in _lst(d.get("temp")) if -20 < float(t.get("c") or -99) < 130]
    if temps:
        mx = max(float(t["c"]) for t in temps)
        pts.append(P("temp", "hardware", "Temperaturen", "fehler" if mx >= 95 else "warn" if mx >= 85 else "ok", " · ".join(f"Zone {i + 1}: {t['c']:.0f} °C" for i, t in enumerate(temps[:4])),
                     "Das Gerät wird sehr warm. Häufige Ursache: Staub in Kühler und Lüftern oder alte Wärmeleitpaste." if mx >= 85 else "",
                     [f"{t['name']}: {t['c']} °C" for t in temps], [], "Lüfter und Kühler entstauben, Luftstrom prüfen." if mx >= 85 else ""))
    else:
        pts.append(P("temp", "hardware", "Temperaturen", "info", "Windows gibt hier keine Temperaturen heraus" + ("" if admin else " (ohne Administrator-Rechte)"),
                     "Viele Mainboards melden Temperaturen nur an Hersteller-Programme (z. B. Armoury Crate, MSI Center) oder an HWiNFO.", []))

    # --- Akku
    if _lst(d.get("bat")):
        full = sum(int(x or 0) for x in _lst(d.get("batfull")))
        des = sum(int(x or 0) for x in _lst(d.get("batdesign")))
        health = round(100 * full / des) if full and des else None
        cyc = (_lst(d.get("batcycle")) or [None])[0]
        b0 = _lst(d.get("bat"))[0]
        pts.append(P("bat", "hardware", f"Akku {b0.get('name') or ''}".strip(), "fehler" if health is not None and health < 50 else "warn" if health is not None and health < 75 else "ok",
                     f"{b0.get('proz')} % geladen" + (f" · Gesundheit {health} %" if health is not None else "") + (f" · {cyc} Ladezyklen" if cyc else ""),
                     "Der Akku hat deutlich an Kapazität verloren." if health is not None and health < 75 else "",
                     [f"Volle Ladung heute: {full} mWh · neu: {des} mWh"] if full and des else [], [], "Akku tauschen lassen, wenn die Laufzeit nicht mehr reicht." if health is not None and health < 60 else ""))
    else:
        pts.append(P("bat", "hardware", "Akku", "ok", "Kein Akku (Desktop-PC)"))

    # --- Treiber
    pnp = _lst(d.get("pnp"))
    drv = _lst(d.get("drv"))
    old = [x for x in drv if (_date(x.get("datum")) or _dt.datetime.now()) < _dt.datetime.now() - _dt.timedelta(days=365 * 6)
           and str(x.get("klasse") or "").upper() in ("DISPLAY", "NET", "MEDIA", "BLUETOOTH", "HDC", "SCSIADAPTER", "USB")]
    fx = []
    for x in pnp[:6]:
        fx.append(F(f"pnp:{x.get('id')}", f"„{(x.get('name') or 'Gerät')[:40]}“ neu starten", "gering", "Startet das Gerät neu (deaktivieren und wieder aktivieren) und sucht nach Hardware-Änderungen.",
                    "Verbindungen über dieses Gerät (z. B. Bluetooth-Maus, Netzwerk) brechen kurz ab.", "", admin=True))
    if pnp or old:
        fx.append(F("wu", "Neuere Treiber über Windows Update installieren", "mittel", "Sucht über Windows Update nach neueren Treibern und installiert sie.",
                    "Ein neuer Treiber kann sich anders verhalten oder in seltenen Fällen Probleme machen (z. B. Grafik, Netzwerk).",
                    "Jarvis legt vorher einen Wiederherstellungspunkt an. Im Geräte-Manager lässt sich jeder Treiber zurücksetzen.", admin=True, dauer="5–20 Minuten"))
    pts.append(P("drv", "hardware", "Treiber und Geräte", "fehler" if pnp else "info" if old else "ok",
                 (f"{len(pnp)} Gerät(e) mit Problem: " + ", ".join(f"{x.get('name')} (Code {x.get('code')})" for x in pnp[:2])) if pnp else
                 (f"{len(old)} wichtige Treiber älter als 6 Jahre" if old else f"Alle {len(drv)} Treiber laufen"),
                 "", [f"{x.get('name')} – Code {x.get('code')}: {_PNP_CODES.get(int(x.get('code') or 0), 'Fehler')}" for x in pnp]
                 + [f"Alt: {x.get('name')} – {x.get('ver')} vom {_de(_date(x.get('datum')))}" for x in old[:8]], fx))

    # --- BIOS / Firmware
    bd = _date(bios.get("datum"))
    age = (_dt.datetime.now() - bd).days / 365 if bd else 0
    fw_upd = [u for u in _lst(wu.get("u")) if u.get("fw")]
    vend, _ = _vendor_tool()
    herst = board.get("herst") or cs.get("herst") or bios.get("herst") or ""
    url = _win_vendor_url(herst, board.get("prod") or "", cs.get("modell") or "")
    fx = []
    if fw_upd or vend:
        fx.append(F("update", "BIOS/UEFI aktualisieren", "hoch",
                    ("Installiert das offizielle Firmware-Update über Windows Update: " + ", ".join(u["t"] for u in fw_upd[:2]) if fw_upd else
                     f"Installiert das neueste BIOS mit dem offiziellen Hersteller-Werkzeug ({ {'dell': 'Dell Command Update', 'hp': 'HP Image Assistant', 'lenovo': 'Lenovo Thin Installer'}[vend] })")
                    + ". Vorher pausiert Jarvis BitLocker für einen Neustart, danach startet der PC neu und spielt das Update ein.",
                    "Fällt während des Updates der Strom aus oder wird der PC ausgeschaltet, kann das Mainboard unbrauchbar werden (startet nicht mehr). "
                    "Nur am Netzteil, Laptop-Akku über 50 %. BIOS-Einstellungen (z. B. XMP, Lüfterkurven, Boot-Reihenfolge) können auf Standard zurückgesetzt werden. "
                    "Ein Zurück auf die alte Version ist oft nicht möglich.",
                    "Windows-Wiederherstellungspunkt und BitLocker-Pause. Die alte Firmware selbst lässt sich nicht sichern.", admin=True, neustart=True, dauer="5–15 Minuten, nicht ausschalten"))
    fx.append(F("site", "Herstellerseite öffnen", "gering", f"Öffnet die Support-Seite für {board.get('prod') or cs.get('modell') or 'das Gerät'} im Browser.", "Keins.", "", url=url))
    if age >= 4:
        fx.append(F("inoffiziell", "Inoffizielle BIOS-Versionen suchen", "gering",
                    "Sucht im Netz nach inoffiziellen/Community-BIOS-Versionen für dieses Mainboard und zeigt sie mit Quelle. Jarvis spielt davon nichts ein.",
                    "Nur die Suche ist ungefährlich. Inoffizielle BIOS-Versionen sind NICHT vom Hersteller geprüft: Das Gerät kann unbrauchbar werden, "
                    "Schadsoftware kann im BIOS landen (überlebt jede Neuinstallation), Garantie erlischt. Nur aus bekannten Quellen und mit Prüfsumme.", "",
                    suche=f"{herst} {board.get('prod') or cs.get('modell')} modded BIOS unofficial {bios.get('ver')}"))
    fx.append(F("uefi", "Neustart ins BIOS-Setup", "mittel", "Startet den PC direkt in das UEFI/BIOS-Setup neu.",
                "Offene Programme werden geschlossen, Ungespeichertes geht verloren. Falsch gesetzte BIOS-Werte können den Start verhindern.", "", admin=True, neustart=True))
    pts.append(P("bios", "firmware", f"BIOS/UEFI: {herst} {board.get('prod') or cs.get('modell') or ''}".strip(),
                 "warn" if fw_upd or age >= 5 else "info" if age >= 3 else "ok",
                 f"Version {bios.get('ver')} vom {_de(bd)}" + (f" · über {int(age)} Jahre alt" if age >= 3 else "") + (f" · {len(fw_upd)} Firmware-Update bereit" if fw_upd else ""),
                 ("Für dein Gerät liegt ein offizielles Firmware-Update bereit." if fw_upd else
                  "Das BIOS ist alt. Neuere Versionen bringen meist Sicherheits- und Stabilitätskorrekturen." if age >= 3 else ""),
                 [f"Hersteller-Werkzeug: {vend or 'keins gefunden'}", f"Firmware-Modus: {d.get('fw') or '?'}"]
                 + ([] if fw_upd or vend else ["Automatisches BIOS-Update geht nur mit Windows-Update-Firmware oder Dell/HP/Lenovo-Werkzeug. "
                                               "Bei ASUS/MSI/Gigabyte/ASRock-Boards: BIOS-Datei von der Herstellerseite auf einen USB-Stick, dann im BIOS mit EZ Flash/M-Flash/Q-Flash einspielen."]),
                 fx))
    sb = d.get("sb")
    tpm = d.get("tpm") or {}
    virt = cpu.get("virt")
    sb_txt = "an" if sb is True else "aus" if sb is False else "unbekannt (braucht Admin)" if "verweigert" in str(sb).lower() or "denied" in str(sb).lower() else "nicht unterstützt (Legacy-BIOS)"
    pts.append(P("sb", "firmware", "Sicherheit der Firmware (Secure Boot, TPM)", "warn" if sb is False or (tpm and not tpm.get("an")) else "ok",
                 f"Secure Boot {sb_txt} · TPM {('%s aktiv' % str(tpm.get('ver') or '').split(',')[0]) if tpm.get('an') else 'unbekannt' if not tpm else 'aus'} · Virtualisierung {'an' if virt else 'aus' if virt is False else '?'}",
                 "Secure Boot schützt vor Schadsoftware, die sich vor Windows lädt. Einschalten geht nur im BIOS-Setup." if sb is False else "",
                 [f"Firmware-Modus: {d.get('fw')}"] + (["Achtung: Windows startet im Legacy-Modus. Secure Boot einschalten würde den Start verhindern."] if str(d.get("fw")).lower() == "legacy" else []),
                 [F("uefi", "Neustart ins BIOS-Setup", "mittel", "Startet den PC ins UEFI-Setup, dort lässt sich Secure Boot einschalten.",
                    "Offene Programme werden geschlossen. Ist Windows im Legacy-Modus installiert, startet es mit Secure Boot nicht mehr.", "", admin=True, neustart=True)] if sb is False else []))

    # --- Windows-Updates
    upd = [u for u in _lst(wu.get("u")) if not u.get("fw")]
    sw = [u for u in upd if u.get("typ") == "Software"]
    sec = [u for u in sw if u.get("sec")]
    last = _date(wu.get("last"))
    if wu.get("fehlt"):
        pts.append(P("upd", "software", "Windows-Updates", "info", "Suche dauerte zu lange", "Beim Tiefenscan sucht Jarvis länger.", []))
    else:
        pts.append(P("upd", "software", "Windows-Updates", "fehler" if sec else "warn" if sw else "ok",
                     (f"{len(sw)} ausstehend" + (f", davon {len(sec)} Sicherheitsupdate(s)" if sec else "")) if sw else "Alles aktuell" + (f" · zuletzt {_de(last)}" if last else ""),
                     "", [f"{u['t']} ({u.get('mb') or '?'} MB)" for u in sw[:12]] + [f"Treiber: {u['t']}" for u in upd if u.get("typ") == "Driver"][:6],
                     [F("install", f"Updates installieren ({len(sw)})", "mittel", "Lädt die Updates und installiert sie. Braucht ein Update einen Neustart, startet der PC neu und Jarvis macht danach weiter.",
                        "Ein Update kann selten Probleme machen (Treiber, Programme). Während der Installation den PC nicht ausschalten.",
                        "Jarvis legt vorher einen Wiederherstellungspunkt an. Updates lassen sich in den Einstellungen wieder deinstallieren.", admin=True, neustart=True, dauer="10–40 Minuten")] if sw else []))
    rb = _lst(d.get("reboot"))
    boot = _date(os_.get("boot"))
    up_days = (_dt.datetime.now() - boot).days if boot else 0

    # --- Autostart
    sts = _lst(d.get("startup"))
    appr = d.get("appr") or {}
    orph = _orphans(sts)
    active = [s for s in sts if appr.get(s.get("name"), 2) % 2 == 0]
    fx = []
    if orph:
        fx.append(F("orphans", f"Verwaiste Einträge entfernen ({len(orph)})", "gering", "Entfernt die Autostart-Einträge, deren Programm es nicht mehr gibt.",
                    "Sehr gering: die Programme existieren nicht mehr.", "Die Registry-Schlüssel werden vorher als .reg-Datei gesichert (Reiter Sicherungen, rückgängig machen).",
                    admin=any("HKLM" in str(o.get("ort")) for o in orph)))
    for s in active[:14]:
        if "jarvis" in str(s.get("name")).lower() or "securityhealth" in str(s.get("name")).lower():
            continue
        fx.append(F(f"off:{s.get('name')}", f"„{str(s.get('name'))[:30]}“ nicht mehr mit Windows starten", "mittel" if re.search(r"onedrive|defender|audio|realtek|nvidia|amd|intel|synaptics|logi", str(s.get("name")), re.I) else "gering",
                    "Schaltet den Autostart ab, so wie im Task-Manager. Das Programm bleibt installiert und lässt sich weiter von Hand starten.",
                    "Das Programm läuft dann erst, wenn du es selbst startest (z. B. kein automatischer Cloud-Abgleich, keine Treiber-Hilfe im Hintergrund).",
                    "Der Autostart-Schalter wird vorher gesichert und lässt sich zurückholen.", admin="HKLM" in str(s.get("ort")) or "Common" in str(s.get("ort"))))
    pts.append(P("auto", "software", "Autostart", "warn" if orph or len(active) > 15 else "info" if len(active) > 8 else "ok",
                 f"{len(active)} Programme starten mit Windows" + (f" · {len(orph)} Einträge verwaist" if orph else ""),
                 "Viele Autostart-Programme machen den Start langsamer und kosten Arbeitsspeicher." if len(active) > 8 else "",
                 [f"Verwaist: „{o['name']}“ → {o['exe']} (gibt es nicht mehr)" for o in orph] + [f"{s.get('name')} ({s.get('ort')})" for s in active[:20]], fx))

    # --- Speicherplatz
    vols = [v for v in _lst(d.get("vols")) if str(v.get("typ")) == "Fixed" and v.get("size")]
    low = [v for v in vols if float(v.get("frei") or 0) / float(v["size"]) < 0.10]
    crit = [v for v in vols if float(v.get("frei") or 0) / float(v["size"]) < 0.05 or float(v.get("frei") or 0) < 5 * 1024 ** 3]
    pts.append(P("space", "software", "Speicherplatz", "fehler" if crit else "warn" if low else "ok",
                 " · ".join(f"{v['lw']}: {_gb(v.get('frei'))} frei von {_gb(v['size'])} ({round(100 * float(v.get('frei') or 0) / float(v['size']))} %)" for v in vols[:4]),
                 "Unter 10 % freiem Platz wird Windows langsamer und Updates können scheitern." if low else "",
                 [f"{v['lw']}: {v.get('label') or ''} {v.get('fs')} · Zustand {v.get('health')}" for v in vols],
                 [F("big", "Größte Ordner zeigen", "gering", "Listet die größten Ordner in deinem Benutzerordner (nur lesen).", "Keins.", "")], "Datenmüll aufräumen, große Dateien verschieben." if low else ""))

    # --- Datenmüll
    sets = _win_junk_sets()
    total = sum(v[0] for k, v in junk.items() if k != "bin")
    det = [f"{sets[k][0]}: {_gb(v[0])}" for k, v in junk.items() if k in sets and v[0] > 1024 * 1024]
    fx = []
    user_keys = [k for k in ("temp", "browser", "crash", "thumbs", "shader") if junk.get(k, (0,))[0] > 5 * 1024 * 1024]
    if user_keys:
        sz = sum(junk[k][0] for k in user_keys)
        fx.append(F("user", f"Temp, Caches und Absturzberichte aufräumen ({_gb(sz)})", "gering",
                    "Verschiebt temporäre Dateien (älter als 2 Tage), Browser-Caches, Absturzberichte und Grafik-Caches in den Papierkorb. Dateien, die gerade benutzt werden, bleiben liegen.",
                    "Browser laden Seiten beim ersten Besuch etwas langsamer. Offene Browser-Tabs sind nicht betroffen. Platz wird erst frei, wenn der Papierkorb geleert wird.",
                    "Alles landet im Papierkorb und lässt sich dort wiederherstellen. Passt es nicht hinein, fragt Jarvis vorher, ob endgültig gelöscht werden soll.", keys=user_keys))
    for k in ("wintemp", "wucache"):
        if junk.get(k, (0,))[0] > 20 * 1024 * 1024:
            fx.append(F(k, f"{sets[k][0]} aufräumen ({_gb(junk[k][0])})", "gering" if k == "wintemp" else "mittel",
                        "Verschiebt " + ("Windows-Temp-Dateien (älter als 2 Tage)" if k == "wintemp" else "bereits installierte Update-Downloads (Windows Update wird dafür kurz angehalten)") + " in den Papierkorb.",
                        "Gering: Windows legt diese Dateien bei Bedarf neu an." if k == "wintemp" else "Ein gerade laufendes Update muss neu heruntergeladen werden.",
                        "Landet im Papierkorb. Passt es nicht hinein, fragt Jarvis vorher.", admin=True))
    if tief or total > 2 * 1024 ** 3:
        fx.append(F("component", "Alte Windows-Update-Stände entfernen", "mittel", "Startet die Windows-Bereinigung des Komponentenspeichers (DISM /StartComponentCleanup).",
                    "Endgültig: Danach lassen sich bereits installierte Updates nicht mehr deinstallieren. Geht nicht über den Papierkorb.",
                    "Jarvis legt vorher einen Wiederherstellungspunkt an.", admin=True, endgueltig=True, dauer="5–20 Minuten"))
    pts.append(P("junk", "software", "Datenmüll", "warn" if total > 2 * 1024 ** 3 else "info" if total > 300 * 1024 ** 2 else "ok",
                 f"{_gb(total)} lassen sich aufräumen", "", det, fx))
    binsz = junk.get("bin", (0,))[0]
    pts.append(P("bin", "software", "Papierkorb", "info" if binsz > 1024 ** 3 else "ok", f"{_gb(binsz)} im Papierkorb", "Dateien im Papierkorb belegen weiter Platz.", [],
                 [F("empty", f"Papierkorb leeren ({_gb(binsz)})", "hoch", "Leert den Papierkorb auf allen Laufwerken.",
                    "Endgültig: Alles im Papierkorb ist danach weg und lässt sich nicht zurückholen. Schau vorher hinein, ob noch etwas Wichtiges drin ist.", "Keine Sicherung möglich.", endgueltig=True)] if binsz > 0 else []))

    # --- Fehlerprotokolle (je Fehlerart passende Reparaturen, Sven 19.12.)
    ev = _lst(d.get("ev"))
    pts.append(ev_punkt(ev, _lst(d.get("svcall")), d.get("corprof") or {}, _load(EV_FIXED) or {}))

    # --- Dienste
    svc = [s for s in _lst(d.get("svc")) if s.get("wichtig") or (not s.get("trig") and int(s.get("exit") or 0) not in (0, 1077))]
    imp = [s for s in svc if s.get("wichtig")]
    pts.append(P("svc", "system", "Dienste", "warn" if imp else "info" if svc else "ok",
                 (f"{len(svc)} automatische Dienste laufen nicht: " + ", ".join(s.get("anz") or s.get("name") for s in svc[:3])) if svc else "Alle wichtigen Dienste laufen",
                 "", [f"{s.get('anz')} ({s.get('name')}) – Code {s.get('exit')}" for s in svc[:15]],
                 [F("start", f"Dienste starten ({len(svc[:10])})", "gering", "Startet: " + ", ".join(s.get("anz") or s.get("name") for s in svc[:10]) + ".",
                    "Gering: ein Dienst, der absichtlich aus war, läuft dann wieder (bis zum nächsten Neustart oder bis er sich selbst beendet).", "", admin=True, namen=[s["name"] for s in svc[:10]])] if svc else []))

    # --- Systemdateien
    pts.append(P("sfc", "system", "Systemdateien", "info", "Prüfung auf Wunsch (dauert 10–25 Minuten)",
                 "Beschädigte Windows-Dateien können Abstürze und seltsame Fehler machen.", [],
                 [F("sfc", "Systemdateien prüfen und reparieren", "mittel", "Startet „DISM /RestoreHealth“ und danach „sfc /scannow“: findet und ersetzt beschädigte Windows-Dateien.",
                    "Selten werden absichtlich angepasste Systemdateien zurückgesetzt. Der PC ist in der Zeit langsamer.", "Jarvis legt vorher einen Wiederherstellungspunkt an.", admin=True, dauer="10–25 Minuten")]))

    # --- Virenschutz / Firewall
    df = d.get("def") or {}
    fwp = _lst(d.get("fwp"))
    fw_off = [f["name"] for f in fwp if str(f.get("an")).lower() not in ("true", "1")]
    others = [a.get("name") for a in _lst(d.get("av")) if "defender" not in str(a.get("name")).lower()]
    av_ok = df.get("an") or others
    sig_old = (df.get("alt") or 0) > 3
    pts.append(P("av", "system", "Virenschutz und Firewall", "fehler" if not av_ok or fw_off else "warn" if sig_old and not others else "ok",
                 (f"Defender {'aktiv' if df.get('an') else 'aus'}" if df else "Defender ?") + (f" · {', '.join(others)}" if others else "")
                 + (f" · Signaturen {df.get('alt')} Tage alt" if df.get("alt") is not None else "") + f" · Firewall {'aus: ' + ', '.join(fw_off) if fw_off else 'an'}",
                 "", [f"Echtzeitschutz: {'an' if df.get('rt') else 'aus'}", f"Letzter Schnellscan vor {df.get('scan')} Tagen"] if df else [],
                 ([F("sig", "Signaturen aktualisieren", "gering", "Lädt die neuesten Virensignaturen für Microsoft Defender.", "Keins.", "", admin=True)] if df.get("an") else [])))

    # --- Laufzeit / Neustart
    pts.append(P("up", "system", "Laufzeit und Neustart", "warn" if rb else "info" if up_days > 14 else "ok",
                 f"{up_days} Tage ohne Neustart" + (f" · Neustart ausstehend ({', '.join(rb)})" if rb else ""),
                 "Ein ausstehender Neustart blockiert oft weitere Updates." if rb else "", [],
                 [F("reboot", "PC neu starten", "mittel", "Startet den PC in 20 Sekunden neu. Jarvis startet danach von selbst wieder.",
                    "Offene Programme werden geschlossen, Ungespeichertes geht verloren.", "", neustart=True)] if rb or up_days > 7 else []))

    # --- Windows selbst
    act = _lst(d.get("act"))
    sr = _lst(d.get("sr"))
    pts.append(P("os", "system", f"{os_.get('cap', 'Windows')} {d.get('disp') or ''} (Build {os_.get('build')}.{d.get('ubr') or 0})".replace("  ", " "),
                 "warn" if act and 1 not in act else "ok", ("Aktiviert" if 1 in act else "Nicht aktiviert" if act else "Aktivierung ?") + f" · {os_.get('arch')}"
                 + (f" · letzter Wiederherstellungspunkt: {sr[0].get('n')}" if sr else " · keine Wiederherstellungspunkte gefunden"),
                 "", [f"Prozessor: {cpu.get('name')} ({cpu.get('cores')} Kerne / {cpu.get('threads')} Threads)", f"Gerät: {cs.get('herst')} {cs.get('modell')}"]))
    # --- Start (UEFI-Startmenü) und Taskleiste/Desktop (Sven 19.12.)
    sbd = {**(d.get("_sb") or {}), "board": f"{board.get('herst') or ''} {board.get('prod') or ''}".strip(), "lap": is_lap}
    kq = re.findall(r"(?:Index|index)[^:]*:\s*0x0*([0-9a-f]+)", str(d.get("kuehl") or ""), re.I)
    pts.append(komponenten_punkt(_lst(d.get("lhm")), str(d.get("lhmexe") or ""), _lst(d.get("rel")), len(whea_bad), sbd["board"], is_lap,
                                 ({"1": "aktiv", "0": "passiv"}.get(kq[0], "") if kq else "")))
    try:
        pts.append(bsod_punkt(_lst(d.get("bsod")), _lst(sbd.get("kp41")), _lst(d.get("dumps")), _lst(d.get("memres")), sbd["board"],
                              float((_load(MEMTEST_FILE) or {}).get("t") or 0), _load(DUMP_FILE) or {}))
    except Exception as exc:  # noqa: BLE001
        print(f"[diag] Bluescreens: {exc}", flush=True)
    for fn in (lambda: _start_point(sbd, d.get("_boot")), lambda: _shell_point(sbd)):
        try:
            pts.append(fn())
        except Exception as exc:  # noqa: BLE001 - ein Zusatzpunkt darf die Prüfung nie kaputt machen
            print(f"[diag] Start/Taskleiste: {exc}", flush=True)
    return {"titel": socket.gethostname(), "os": f"{os_.get('cap', 'Windows')} · {cpu.get('name', '')} · {ram_gb} GB".replace("Microsoft ", ""),
            "admin": admin, "punkte": pts, "laptop": is_lap, "_raw": {"pnp": pnp, "orph": orph, "startup": sts, "fixed": [v["lw"] for v in fixed], "svc": [s["name"] for s in svc[:10]],
                                                                         "url": url, "fw_upd": bool(fw_upd), "vend": vend, "bios": f"{herst} {board.get('prod') or cs.get('modell')} {bios.get('ver')}",
                                                                         "ac": _lst(d.get("ac")), "bat": [b.get("proz") for b in _lst(d.get("bat"))],
                                                                         "fw_off": fw_off, "def": bool(df), "def_an": bool(df.get("an")), "def_rt": bool(df.get("rt")), "av_other": others,
                                                                         "act": 1 in act if act else None, "sr": len(sr), "tpm_off": bool(tpm) and not tpm.get("an"),
                                                                         "upd_fehlt": bool(wu.get("fehlt")), "sb": sbd, "upd_kb": sorted({str(k) for u in sw for k in _lst(u.get("kb"))}), "vols": [{"lw": v["lw"], "frei": float(v.get("frei") or 0), "size": float(v["size"])} for v in vols]}}


# ====================================================================== Linux (Server, Linux-PC, Raspberry Pi): Prüfpunkte
def _rd(path: str, default: str = "") -> str:
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.read().strip().strip("\x00")
    except OSError:
        return default


def _is_pi() -> bool:
    return "raspberry pi" in _rd("/proc/device-tree/model").lower()


def _in_container() -> bool:
    return os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv") or "docker" in _rd("/proc/1/cgroup") or "kubepods" in _rd("/proc/1/cgroup")


def _os_release() -> dict:
    out = {}
    for line in _rd("/etc/os-release").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v.strip('"')
    return out


def _journal(args: list[str], timeout: float = 20) -> list[dict]:
    if not _which("journalctl"):
        return []
    code, out = _run(["journalctl", "--no-pager", "-o", "json", *args], timeout)
    res = []
    for line in out.splitlines()[-2000:]:
        try:
            res.append(json.loads(line))
        except ValueError:
            continue
    return res


def _pkg_mgr() -> str:
    for m in ("apt-get", "dnf", "pacman", "zypper", "apk"):
        if _which(m):
            return m
    return ""


def _lx_scan(tief: bool) -> dict:
    pts: list[dict] = []
    pi = _is_pi()
    cont = _in_container()
    osr = _os_release()
    root = _is_admin()
    pm = _pkg_mgr()
    raw: dict = {}
    _prog("Lese Laufwerke…", 10)

    # --- Laufwerke + SMART
    code, out = _run(["lsblk", "-J", "-b", "-d", "-o", "NAME,SIZE,TYPE,ROTA,MODEL,TRAN"], 15)
    try:
        disks = [b for b in json.loads(out).get("blockdevices", []) if b.get("type") == "disk" and not str(b.get("name")).startswith(("loop", "zram", "ram"))]
    except ValueError:
        disks = []
    smart_ok = bool(_which("smartctl"))
    for b in [b for b in disks if int(b.get("size") or 0) >= 2 * 1024 ** 3][:8]:
        name = b["name"]
        kind = "SD-Karte" if name.startswith("mmcblk") else "SSD" if not b.get("rota") else "Festplatte"
        st, vals, det = "ok", [], [f"/dev/{name} · {b.get('tran') or '?'} · {_gb(b.get('size') or 0)}"]
        if smart_ok and not name.startswith("mmcblk"):
            c, o = (_run(["smartctl", "-j", "-a", f"/dev/{name}"], 30) if root else _sudo(["smartctl", "-j", "-a", f"/dev/{name}"], 30))
            try:
                sj = json.loads(o[o.index("{"):])
            except ValueError:
                sj = {}
            if sj.get("smart_status"):
                passed = sj["smart_status"].get("passed")
                if passed is False:
                    st = "fehler"
                vals.append("SMART " + ("gut" if passed else "FEHLER"))
            elif c == 126:
                det.append("SMART braucht root-Rechte.")
            attrs = {a.get("name"): a.get("raw", {}).get("value") for a in (sj.get("ata_smart_attributes") or {}).get("table", [])}
            nv = sj.get("nvme_smart_health_information_log") or {}
            realloc = attrs.get("Reallocated_Sector_Ct") or 0
            pend = attrs.get("Current_Pending_Sector") or 0
            unc = attrs.get("Offline_Uncorrectable") or 0
            if realloc or pend or unc or nv.get("media_errors"):
                st = "fehler" if (pend or unc or (realloc or 0) > 50 or nv.get("media_errors")) else "warn" if st == "ok" else st
                vals.append(f"{realloc} umgelagerte · {pend} wartende Sektoren" if attrs else f"{nv.get('media_errors')} Medienfehler")
            if nv.get("percentage_used") is not None:
                vals.append(f"Verschleiß {nv['percentage_used']} %")
                if nv["percentage_used"] >= 90:
                    st = "warn" if st == "ok" else st
            t = (sj.get("temperature") or {}).get("current")
            if t:
                vals.append(f"{t} °C")
            hrs = (sj.get("power_on_time") or {}).get("hours")
            if hrs:
                det.append(f"Betriebsstunden: {hrs} h (≈ {hrs / 8760:.1f} Jahre)")
            if sj.get("model_name"):
                b["model"] = sj["model_name"]
        elif name.startswith("mmcblk"):
            vals.append("SD-Karten haben kein SMART")
            det.append("SD-Karten nutzen sich durch viele Schreibzugriffe ab. Fehler zeigen sich als Lese-/Schreibfehler im Kernel-Protokoll.")
        fx = []
        if not smart_ok and pm and not name.startswith("mmcblk"):
            fx.append(F("smartmontools", "SMART-Werkzeug installieren", "gering", f"Installiert das Paket smartmontools ({pm}), damit Jarvis den Zustand der Laufwerke lesen kann.",
                        "Gering: ein kleines Standard-Paket wird installiert.", "Lässt sich mit dem Paketmanager wieder entfernen.", admin=True))
        if st == "ok" and not vals:
            st = "info"
        pts.append(P(f"disk:{name}", "hardware", f"Laufwerk: {(b.get('model') or name).strip()} ({kind}, {_gb(b.get('size') or 0)})", st,
                     " · ".join(vals) or ("SMART-Werkzeug fehlt" if not smart_ok else "keine Werte"),
                     "Das Laufwerk meldet Probleme: Daten sichern!" if st in ("fehler", "warn") else "", det, fx, "Daten sichern und das Laufwerk ersetzen." if st == "fehler" else ""))
    kerr = _journal(["-k", "-p", "3", "--since", "-7d"], 25) if not cont else []
    io_err = [e for e in kerr if re.search(r"I/O error|blk_update_request|medium error|UNC|ata\d+.*(failed|error)|mmc\d+.*(error|timeout)", str(e.get("MESSAGE")), re.I)]
    if io_err:
        pts.append(P("ioerr", "hardware", "Lese-/Schreibfehler im Kernel", "fehler", f"{len(io_err)} Fehler in 7 Tagen",
                     "Der Kernel meldet Fehler beim Zugriff auf ein Laufwerk. Das ist oft ein früher Hinweis auf einen Defekt (oder ein loses Kabel/schlechte SD-Karte).",
                     [str(e.get("MESSAGE"))[:160] for e in io_err[:8]], [], "Daten sichern, Kabel/Karte prüfen."))

    # --- RAM
    _prog("Prüfe Speicher und Temperaturen…", 30)
    mi = {}
    for line in _rd("/proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        try:
            mi[k] = int(v.split()[0]) * 1024
        except (ValueError, IndexError):
            pass
    tot, av = mi.get("MemTotal", 0), mi.get("MemAvailable", 0)
    sw_t, sw_f = mi.get("SwapTotal", 0), mi.get("SwapFree", 0)
    used = round(100 * (tot - av) / tot) if tot else 0
    oom = [e for e in kerr if re.search(r"out of memory|oom-kill|Killed process", str(e.get("MESSAGE")), re.I)]
    edac_ue = sum(int(_rd(f, "0") or 0) for f in glob.glob("/sys/devices/system/edac/mc/mc*/ue_count"))
    edac_ce = sum(int(_rd(f, "0") or 0) for f in glob.glob("/sys/devices/system/edac/mc/mc*/ce_count"))
    st = "fehler" if edac_ue else "warn" if oom or used >= 92 or edac_ce > 100 else "ok"
    pts.append(P("ram", "hardware", f"Arbeitsspeicher {_gb(tot)}", st,
                 f"{used} % belegt · {_gb(av)} frei · Swap {_gb(sw_t - sw_f)} von {_gb(sw_t)}" + (f" · {len(oom)}× Speicher voll (Prozess beendet)" if oom else ""),
                 "Der Speicher lief voll und der Kernel hat Programme beendet." if oom else "", [str(e.get("MESSAGE"))[:160] for e in oom[:5]]
                 + ([f"ECC: {edac_ce} korrigierte, {edac_ue} nicht korrigierbare Fehler"] if edac_ce or edac_ue else []), []))

    # --- Temperaturen + Pi-Spannung
    temps = []
    if psutil and hasattr(psutil, "sensors_temperatures"):
        try:
            for k, arr in (psutil.sensors_temperatures() or {}).items():
                for t in arr[:4]:
                    if t.current and 0 < t.current < 130:
                        temps.append((f"{k} {t.label}".strip(), float(t.current)))
        except Exception:  # noqa: BLE001
            pass
    if not temps:
        for z in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
            v = _rd(z)
            if v.lstrip("-").isdigit() and 0 < int(v) / 1000 < 130:
                temps.append((_rd(os.path.join(os.path.dirname(z), "type")) or "Zone", int(v) / 1000))
    thr = ""
    if pi and _which("vcgencmd"):
        c, o = _run(["vcgencmd", "get_throttled"], 10)
        m = re.search(r"0x([0-9a-f]+)", o)
        if m:
            v = int(m.group(1), 16)
            bits = {0: "Unterspannung JETZT", 1: "Takt gedrosselt JETZT", 2: "gebremst JETZT", 3: "Temperaturgrenze JETZT",
                    16: "Unterspannung seit dem Start", 17: "Takt gedrosselt seit dem Start", 18: "gebremst seit dem Start", 19: "Temperaturgrenze seit dem Start"}
            thr = ", ".join(t for b_, t in bits.items() if v & (1 << b_))
    if temps or thr:
        mx = max((t for _, t in temps), default=0)
        st = "fehler" if mx >= 90 or "JETZT" in thr else "warn" if mx >= 80 or thr else "ok"
        pts.append(P("temp", "hardware", "Temperaturen" + (" und Stromversorgung" if pi else ""), st,
                     " · ".join(f"{n}: {t:.0f} °C" for n, t in temps[:3]) + (f" · {thr}" if thr else ""),
                     ("Der Pi bekommt zu wenig Strom (Unterspannung). Das macht ihn langsam und kann SD-Karten beschädigen." if "Unterspannung" in thr else
                      "Das Gerät wird sehr warm." if mx >= 80 else ""), [f"{n}: {t:.1f} °C" for n, t in temps[:10]], [],
                     "Offizielles Netzteil (Pi 5: 5 V/5 A) und kurzes, dickes Kabel nutzen." if "Unterspannung" in thr else "Kühlung prüfen." if mx >= 80 else ""))
    elif not cont:
        pts.append(P("temp", "hardware", "Temperaturen", "info", "Keine Sensoren lesbar", "Tipp: Paket lm-sensors installieren und „sensors-detect“ ausführen."))

    # --- Akku
    for bat in glob.glob("/sys/class/power_supply/BAT*")[:2]:
        full = int(_rd(bat + "/energy_full", "0") or _rd(bat + "/charge_full", "0") or 0)
        des = int(_rd(bat + "/energy_full_design", "0") or _rd(bat + "/charge_full_design", "0") or 0)
        h = round(100 * full / des) if full and des else None
        cyc = _rd(bat + "/cycle_count")
        pts.append(P(f"bat:{os.path.basename(bat)}", "hardware", "Akku", "fehler" if h and h < 50 else "warn" if h and h < 75 else "ok",
                     f"{_rd(bat + '/capacity')} % geladen" + (f" · Gesundheit {h} %" if h else "") + (f" · {cyc} Ladezyklen" if cyc and cyc != "0" else ""), "", [], []))

    # --- Treiber / Firmware-Dateien
    fwfail = [e for e in kerr if re.search(r"firmware.*(failed|error)|Direct firmware load.*failed", str(e.get("MESSAGE")), re.I)]
    if not cont:
        pts.append(P("drv", "hardware", "Treiber und Geräte-Firmware", "warn" if fwfail else "ok",
                     f"{len(fwfail)} Geräte-Firmware ließ sich nicht laden" if fwfail else "Keine Treiberfehler im Kernel-Protokoll",
                     "Manchen Geräten fehlt eine Firmware-Datei (oft WLAN, Bluetooth, Grafik)." if fwfail else "", [str(e.get("MESSAGE"))[:160] for e in fwfail[:8]],
                     [F("firmware_pkg", "Firmware-Pakete installieren", "gering", "Installiert die Firmware-Pakete der Distribution (linux-firmware bzw. firmware-misc-nonfree).",
                        "Gering. Wirkt nach einem Neustart.", "", admin=True)] if fwfail and pm == "apt-get" else []))

    # --- BIOS / Firmware
    _prog("Prüfe BIOS und Firmware…", 45)
    if pi:
        model = _rd("/proc/device-tree/model")
        bl = ""
        if _which("vcgencmd"):
            bl = _run(["vcgencmd", "bootloader_version"], 10)[1].splitlines()[0:1]
            bl = bl[0] if bl else ""
        upd = ""
        if _which("rpi-eeprom-update"):
            c, upd = _sudo(["rpi-eeprom-update"], 60)
        avail = "UPDATE AVAILABLE" in upd.upper()
        raw["pi_eeprom"] = avail
        pts.append(P("bios", "firmware", f"Bootloader/Firmware: {model}", "warn" if avail else "ok", (bl or "Bootloader") + (" · Update verfügbar" if avail else " · aktuell" if upd else ""),
                     "Für den Bootloader (EEPROM) gibt es ein offizielles Update der Raspberry Pi Foundation." if avail else "", upd.splitlines()[:6],
                     [F("update", "Bootloader aktualisieren", "hoch", "Spielt das offizielle Bootloader-Update ein (rpi-eeprom-update -a) und startet den Pi neu.",
                        "Strom während des Neustarts nicht trennen, sonst startet der Pi evtl. nicht mehr (Rettung: Recovery-Image auf SD-Karte). Einstellungen im EEPROM bleiben erhalten.",
                        "rpi-eeprom legt das alte Image selbst ab; zurück geht es mit „rpi-eeprom-update -r“.", admin=True, neustart=True, dauer="2–5 Minuten")] if avail else []))
    else:
        dmi = {k: _rd(f"/sys/class/dmi/id/{k}") for k in ("bios_vendor", "bios_version", "bios_date", "board_vendor", "board_name", "sys_vendor", "product_name")}
        if any(dmi.values()):
            bd = _date(dmi.get("bios_date"))
            age = (_dt.datetime.now() - bd).days / 365 if bd else 0
            fwu = []
            if _which("fwupdmgr") and not cont:
                c, o = _run(["fwupdmgr", "get-updates", "--json"], 60)
                try:
                    for dv in json.loads(o[o.index("{"):]).get("Devices", []):
                        for r in dv.get("Releases", [])[:1]:
                            fwu.append(f"{dv.get('Name')}: {dv.get('Version')} → {r.get('Version')}")
                except ValueError:
                    pass
            raw["fwupd"] = fwu
            herst = dmi.get("board_vendor") or dmi.get("sys_vendor")
            board = dmi.get("board_name") or dmi.get("product_name")
            raw["url"] = _win_vendor_url(herst, board, dmi.get("product_name"))
            fx = []
            if fwu:
                fx.append(F("update", "Firmware/BIOS aktualisieren (fwupd)", "hoch", "Spielt die offiziellen Firmware-Updates aus dem LVFS ein (fwupdmgr update). Das BIOS-Update wird beim Neustart eingespielt.",
                            "Fällt während des Updates der Strom aus, kann das Gerät unbrauchbar werden. Nur am Netzteil, Laptop-Akku über 50 %. BIOS-Einstellungen können zurückgesetzt werden.",
                            "fwupd prüft Signatur und Prüfsumme. Die alte Firmware lässt sich nicht sichern.", admin=True, neustart=True, dauer="5–15 Minuten, nicht ausschalten"))
            fx.append(F("site", "Herstellerseite öffnen", "gering", "Öffnet die Support-Seite des Herstellers.", "Keins.", "", url=raw["url"]))
            if age >= 4:
                fx.append(F("inoffiziell", "Inoffizielle BIOS-Versionen suchen", "gering", "Sucht im Netz nach inoffiziellen/Community-BIOS-Versionen und zeigt sie mit Quelle. Jarvis spielt davon nichts ein.",
                            "Inoffizielle BIOS-Versionen sind nicht vom Hersteller geprüft: Gerät kann unbrauchbar werden, Schadsoftware im BIOS möglich, Garantie erlischt.", "",
                            suche=f"{herst} {board} modded BIOS unofficial {dmi.get('bios_version')}"))
            pts.append(P("bios", "firmware", f"BIOS/UEFI: {herst} {board}".strip(), "warn" if fwu or age >= 5 else "info" if age >= 3 else "ok",
                         f"Version {dmi.get('bios_version')} vom {_de(bd)}" + (f" · über {int(age)} Jahre alt" if age >= 3 else "") + (f" · {len(fwu)} Update(s) bereit" if fwu else ""),
                         "", fwu + ([] if _which("fwupdmgr") else ["fwupd ist nicht installiert (automatische Firmware-Updates)."]), fx))
        efi = os.path.isdir("/sys/firmware/efi")
        sb = ""
        if efi and _which("mokutil"):
            sb = _run(["mokutil", "--sb-state"], 10)[1]
        if not cont and (efi or dmi.get("bios_vendor")):
            pts.append(P("sb", "firmware", "Sicherheit der Firmware (Secure Boot)", "info" if "disabled" in sb.lower() else "ok",
                         ("UEFI" if efi else "Legacy-BIOS") + (f" · {sb.strip()}" if sb else ""), "", []))

    # --- Updates
    _prog("Suche Updates…", 60)
    ups, secu = [], []
    if pm == "apt-get":
        c, o = _run(["apt", "list", "--upgradable"], 60)
        ups = [ln.split("/")[0] for ln in o.splitlines() if "/" in ln and ("upgradable" in ln.lower() or "aktualisierbar" in ln.lower())]
        secu = [ln.split("/")[0] for ln in o.splitlines() if "-security" in ln]
        lists_age = 0
        try:
            lists_age = (time.time() - max(os.path.getmtime(f) for f in glob.glob("/var/lib/apt/lists/*_Packages*") or ["/var/lib/apt/lists"])) / 86400
        except (OSError, ValueError):
            pass
    elif pm == "dnf":
        c, o = _run(["dnf", "-q", "check-update"], 120)
        ups = [ln.split()[0] for ln in o.splitlines() if ln and not ln.startswith(" ") and len(ln.split()) >= 3]
        lists_age = 0
    else:
        lists_age = 0
    rb = os.path.exists("/var/run/reboot-required")
    if pm:
        pts.append(P("upd", "software", "System-Updates", "fehler" if secu else "warn" if ups else "info" if lists_age > 7 else "ok",
                     (f"{len(ups)} Pakete aktualisierbar" + (f", davon {len(secu)} Sicherheitsupdates" if secu else "")) if ups else "Alles aktuell"
                     + (f" (Paketlisten {int(lists_age)} Tage alt)" if lists_age > 2 else ""),
                     "", ups[:20], [F("install", f"Updates installieren{f' ({len(ups)})' if ups else ''}", "mittel",
                                      f"Aktualisiert die Paketlisten und installiert alle Updates ({pm} upgrade). Dienste werden dabei ggf. neu gestartet.",
                                      "Ein Update kann selten Konfigurationen ändern oder Dienste kurz unterbrechen" + (" (z. B. Docker → die simulierten PCs/Handys starten neu)" if _which("docker") else "") + ".",
                                      "Geänderte Konfigurationsdateien behält der Paketmanager (neue Version als .dpkg-dist).", admin=True, dauer="2–20 Minuten")] if ups or lists_age > 2 else []))

    # --- Speicher
    _prog("Messe Speicher und Datenmüll…", 72)
    parts = []
    seen = set()
    if psutil:
        try:
            for pp in psutil.disk_partitions(all=False):
                if "ro" in (pp.opts or "").split(",") or pp.mountpoint in seen or pp.fstype in ("squashfs", "tmpfs", "devtmpfs", "overlay") or pp.mountpoint.startswith(("/snap", "/boot/efi")):
                    continue
                seen.add(pp.mountpoint)
                u = psutil.disk_usage(pp.mountpoint)
                if u.total < 2 * 1024 ** 3:
                    continue
                parts.append((pp.mountpoint, u.total, u.free))
        except Exception:  # noqa: BLE001
            pass
    if not parts:
        for mp in ("/", str(HOME)):
            try:
                u = shutil.disk_usage(mp)
                if (u.total, u.free) not in [(a[1], a[2]) for a in parts]:
                    parts.append((mp, u.total, u.free))
            except OSError:
                pass
    low = [p for p in parts if p[2] / max(1, p[1]) < 0.10]
    crit = [p for p in parts if p[2] / max(1, p[1]) < 0.05 or p[2] < 3 * 1024 ** 3]
    inode = []
    for mp, _, _ in parts:
        try:
            s = os.statvfs(mp)
            if s.f_files and s.f_ffree / s.f_files < 0.05:
                inode.append(mp)
        except OSError:
            pass
    pts.append(P("space", "software", "Speicherplatz", "fehler" if crit or inode else "warn" if low else "ok",
                 " · ".join(f"{mp}: {_gb(fr)} frei von {_gb(t)} ({round(100 * fr / max(1, t))} %)" for mp, t, fr in parts[:4]),
                 "Unter 10 % freiem Platz können Updates, Datenbanken und Docker scheitern." if low else "", [f"Kaum freie Inodes auf {m}" for m in inode],
                 [F("big", "Größte Ordner zeigen", "gering", "Listet die größten Ordner (nur lesen).", "Keins.", "")]))

    # --- Datenmüll
    cache = HOME / ".cache"
    j_user = _dir_size([cache], 4, 14)
    j_tmp = _dir_size([Path(tempfile.gettempdir())], 3, 7)
    j_apt = _dir_size(glob.glob("/var/cache/apt/archives/*.deb"), 3)
    jd = 0
    if _which("journalctl"):
        m = re.search(r"([\d.]+)([KMGT])", _run(["journalctl", "--disk-usage"], 15)[1])
        if m:
            jd = int(float(m.group(1)) * 1024 ** "KMGT".index(m.group(2)) * 1024)
    dk = 0
    if _which("docker"):
        c, o = _run(["docker", "system", "df", "--format", "{{.Type}}\t{{.Reclaimable}}"], 30)
        for ln in o.splitlines():
            m = re.search(r"([\d.]+)\s*([kMGT]?B)", ln)
            if m and ln.startswith(("Images", "Build")):
                dk += int(float(m.group(1)) * {"B": 1, "kB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}[m.group(2)])
    total = j_user[0] + j_tmp[0] + j_apt[0]
    fx = []
    if j_user[0] + j_tmp[0] > 5 * 1024 ** 2:
        fx.append(F("user", f"Alte Cache- und Temp-Dateien aufräumen ({_gb(j_user[0] + j_tmp[0])})", "gering",
                    "Verschiebt Dateien aus ~/.cache (älter als 14 Tage) und dem Temp-Ordner (älter als 7 Tage) in den Papierkorb.",
                    "Programme legen ihren Cache bei Bedarf neu an (erster Start etwas langsamer). Im Papierkorb wird erst Platz frei, wenn er geleert wird.",
                    "Alles landet im Papierkorb (~/.local/share/Trash) und lässt sich zurückholen. Passt es nicht hinein, fragt Jarvis vorher."))
    if j_apt[0] > 50 * 1024 ** 2:
        fx.append(F("apt", f"Paket-Downloads aufräumen ({_gb(j_apt[0])})", "gering", "Verschiebt alte Paket-Downloads (/var/cache/apt/archives) in den Papierkorb.",
                    "Keins: Pakete werden bei Bedarf neu geladen.", "Landet im Papierkorb von root.", admin=True))
    if jd > 1024 ** 3:
        fx.append(F("journal", f"System-Protokoll auf 500 MB kürzen (jetzt {_gb(jd)})", "hoch", "Löscht die ältesten Einträge des System-Protokolls (journalctl --vacuum-size=500M).",
                    "Endgültig: alte Protokolle sind danach weg, Fehlersuche in der Vergangenheit geht nicht mehr. Geht nicht über den Papierkorb.", "Keine Sicherung (zu groß).", admin=True, endgueltig=True))
    if dk > 1024 ** 3:
        fx.append(F("docker", f"Ungenutzte Docker-Images entfernen ({_gb(dk)})", "hoch", "Entfernt Docker-Images und Build-Reste, die kein Container benutzt (docker image prune -a, builder prune).",
                    "Endgültig: Images werden beim nächsten Start eines Containers neu geladen (z. B. simulierte Windows/Linux-PCs, Android) – das kann lange dauern und viel Datenvolumen kosten.",
                    "Keine Sicherung (Images lassen sich neu laden).", endgueltig=True))
    pts.append(P("junk", "software", "Datenmüll", "warn" if total + max(0, jd - 1024 ** 3) + dk > 3 * 1024 ** 3 else "info" if total > 300 * 1024 ** 2 else "ok",
                 f"{_gb(total + dk + max(0, jd - 500 * 1024 ** 2))} lassen sich aufräumen", "",
                 [f"Cache (~/.cache, älter als 14 Tage): {_gb(j_user[0])}", f"Temp (älter als 7 Tage): {_gb(j_tmp[0])}", f"Paket-Downloads: {_gb(j_apt[0])}",
                  f"System-Protokoll: {_gb(jd)}" if jd else "", f"Docker (ungenutzt): {_gb(dk)}" if dk else ""], fx))
    tsz = _recycle_bin_size()
    if tsz:
        pts.append(P("bin", "software", "Papierkorb", "info" if tsz > 1024 ** 3 else "ok", f"{_gb(tsz)} im Papierkorb", "", [],
                     [F("empty", f"Papierkorb leeren ({_gb(tsz)})", "hoch", "Leert den Papierkorb dieses Benutzers.", "Endgültig: Alles darin ist danach weg.", "Keine Sicherung möglich.", endgueltig=True)]))

    # --- Fehlerprotokolle
    _prog("Lese Fehlerprotokolle…", 82)
    errs = _journal(["-p", "3", "--since", "-7d"], 30)
    groups: dict = {}
    for e in errs:
        k = e.get("_SYSTEMD_UNIT") or e.get("SYSLOG_IDENTIFIER") or "kernel"
        groups.setdefault(k, []).append(e)
    crit_n = len(io_err) + len(oom)
    pts.append(P("ev", "system", "Fehlerprotokolle (7 Tage)", "fehler" if crit_n else "warn" if len(errs) > 100 else "info" if errs else "ok",
                 f"{len(errs)} Fehler-Einträge in {len(groups)} Quellen" if errs else ("Kein System-Protokoll lesbar" if not _which("journalctl") else "Keine Fehler"), "",
                 [f"{len(v)}× {k}: {str(v[-1].get('MESSAGE'))[:120]}" for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:12]], []))

    # --- Dienste
    failed = []
    if _which("systemctl") and not cont:
        c, o = _run(["systemctl", "--failed", "--no-legend", "--plain"], 15)
        failed = [ln.split()[0] for ln in o.splitlines() if ln.strip() and ".service" in ln]
    raw["failed"] = failed
    if _which("systemctl") and not cont:
        pts.append(P("svc", "system", "Dienste", "warn" if failed else "ok", (f"{len(failed)} Dienst(e) fehlgeschlagen: " + ", ".join(failed[:3])) if failed else "Kein Dienst fehlgeschlagen", "",
                     failed[:15], [F("start", f"Dienste neu starten ({len(failed)})", "gering", "Startet die fehlgeschlagenen Dienste neu: " + ", ".join(failed[:8]) + ".",
                                     "Gering: der Dienst kann sofort wieder abbrechen, wenn die Ursache (z. B. Konfiguration) bleibt.", "", admin=True)] if failed else []))
    else:
        pts.append(P("svc", "system", "Dienste", "info", "Jarvis läuft in einem Container: Dienste des Servers sind von hier nicht sichtbar." if cont else "systemd nicht vorhanden"))

    # --- Laufzeit / Neustart / System
    up = (time.time() - _boot_time()) / 86400 if _boot_time() else 0
    pts.append(P("up", "system", "Laufzeit und Neustart", "warn" if rb else "info" if up > 60 else "ok", f"{int(up)} Tage ohne Neustart" + (" · Neustart nötig (neuer Kernel/Bibliotheken)" if rb else ""),
                 "", _rd("/var/run/reboot-required.pkgs").splitlines()[:10],
                 [F("reboot", "Neu starten", "mittel", "Startet das Gerät neu. Jarvis startet danach von selbst wieder.",
                    "Alles auf dem Gerät ist kurz nicht erreichbar" + (" (AMP-Instanzen, Spieleserver, simulierte Geräte)" if _which("docker") or os.path.isdir("/AMP") else "") + ".", "", admin=True, neustart=True)]
                 if (rb or up > 60) and not cont else []))
    kern = platform.release()
    pts.append(P("os", "system", f"{osr.get('PRETTY_NAME') or platform.system()}", "info" if cont else "ok",
                 f"Kernel {kern} · {platform.machine()}" + (" · läuft in einem Container" if cont else ""),
                 "Jarvis läuft hier in einem Container (z. B. AMP). Hardware, Dienste und Updates des eigentlichen Servers sieht Jarvis nur teilweise." if cont else "",
                 [f"Prozessor: {_rd('/proc/cpuinfo').split('model name')[-1].split(chr(10))[0].strip(': ') if 'model name' in _rd('/proc/cpuinfo') else platform.processor() or '?'}",
                  f"Rechte: {'root' if root else 'normaler Benutzer' + (' (sudo vorhanden)' if _which('sudo') else '')}"]))
    model = _rd("/proc/device-tree/model") if pi else (_rd("/sys/class/dmi/id/sys_vendor") + " " + _rd("/sys/class/dmi/id/product_name")).strip()
    return {"titel": socket.gethostname(), "os": f"{osr.get('PRETTY_NAME') or 'Linux'} · {model or platform.machine()} · {_gb(tot)}", "admin": root,
            "punkte": pts, "container": cont, "pi": pi, "_raw": raw}


# ====================================================================== Reparaturen
class Frage(Exception):
    """Vor dem Weitermachen muss der Nutzer etwas bestätigen (z. B. endgültig löschen)."""

    def __init__(self, grund: str, groesse: int = 0):
        super().__init__(grund)
        self.grund, self.groesse = grund, groesse


def _open_local(target: str) -> None:
    try:
        if IS_WIN:
            os.startfile(target)  # type: ignore[attr-defined]  # noqa: S606
        elif _which("xdg-open") and os.environ.get("DISPLAY"):
            subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603
    except OSError:
        pass


def _need(r: dict) -> dict:
    """Ergebnis einer Unteraktion prüfen: Frage weiterreichen, Fehler als Ausnahme."""
    if r.get("frage_endgueltig"):
        raise Frage(r.get("grund") or "Passt nicht in den Papierkorb.", int(r.get("groesse") or 0))
    if r.get("fehler"):
        raise RuntimeError(r["fehler"])
    return r


def _restore_point(name: str) -> str:
    if not IS_WIN:
        return ""
    r = admin_call("restore_point", {"name": f"Jarvis: {name}"}, 600)
    return "" if r.get("ok") else " (Hinweis: Wiederherstellungspunkt ging nicht, Windows erlaubt nur einen pro Tag.)"


def _recycled_msg(r: dict) -> str:
    n = r.get("anzahl", 0)
    where = "in den Papierkorb verschoben" if r.get("papierkorb", True) else "endgültig gelöscht"
    rest = f" {len(r['fehler_dateien'])} Dateien waren in Benutzung und blieben liegen." if r.get("fehler_dateien") else ""
    return f"{_gb(r.get('groesse') or 0)} ({n} Einträge) {where}.{rest}"


def _recycle_any(paths: list[str], endgueltig: bool, as_root: bool = False) -> dict:
    if as_root and not IS_WIN and not _is_admin():
        code, out = _sudo([sys.executable, os.path.abspath(__file__), "recycle", *(["--endgueltig"] if endgueltig else []), "--", *paths], 600)
        try:
            return json.loads(out[out.index("{"):])
        except ValueError:
            return {"fehler": out[-200:] or "Ging nicht"}
    return recycle(paths, endgueltig)


def _largest(base: Path, n: int = 20) -> list[str]:
    sizes = []
    t0 = time.time()
    try:
        for d1 in base.iterdir():
            if time.time() - t0 > 40:
                break
            if d1.is_symlink():
                continue
            if d1.is_dir():
                sizes.append((d1, _dir_size([d1], 6)[0]))
            else:
                try:
                    sizes.append((d1, d1.stat().st_size))
                except OSError:
                    pass
    except OSError:
        pass
    sizes.sort(key=lambda x: -x[1])
    return [f"{_gb(s)}  {p}" for p, s in sizes[:n]]


def _power_ok(raw: dict) -> str:
    """Leerer Text = Strom in Ordnung für ein Firmware-Update, sonst Grund."""
    if IS_WIN:
        bats = [b for b in raw.get("bat") or [] if b is not None]
        ac = raw.get("ac") or []
        if bats and ac and not any(ac):
            return "Der Laptop läuft auf Akku. Für ein BIOS-Update bitte das Netzteil anschließen."
        if bats and min(int(b) for b in bats) < 50:
            return f"Der Akku hat nur {min(int(b) for b in bats)} %. Für ein BIOS-Update mindestens 50 % und Netzteil."
        return ""
    on = [_rd(p) for p in glob.glob("/sys/class/power_supply/*/online")]
    caps = [int(_rd(p) or 100) for p in glob.glob("/sys/class/power_supply/BAT*/capacity")]
    if caps and on and "1" not in on:
        return "Das Gerät läuft auf Akku. Bitte Netzteil anschließen."
    if caps and min(caps) < 50:
        return f"Der Akku hat nur {min(caps)} %. Mindestens 50 % und Netzteil."
    return ""


def _jarvis_start_cmd() -> str:
    """Befehl, der Jarvis am PC startet (wie die Verknüpfung „Jarvis HUD“)."""
    ld = HOME / ".openjarvis" / "launcher"
    if (ld / "jarvis.exe").exists():
        return f'"{ld / "jarvis.exe"}"'
    st = ld / "start-jarvis-remote.ps1"
    if st.exists():
        sr = os.environ.get("SystemRoot", r"C:\Windows")
        return (f'"{sr}\\System32\\conhost.exe" --headless "{sr}\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" '
                f'-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{st}"')
    return ""


def nach_neustart_starten() -> bool:
    """Jarvis nach dem nächsten Anmelden einmal starten (RunOnce), damit es weitermachen kann,
    auch ohne Autostart (Sven 20.12.: nach dem Speichertest war Jarvis nicht offen)."""
    if not IS_WIN:
        return False
    cmd = _jarvis_start_cmd()
    if not cmd:
        return False
    try:
        import winreg  # noqa: PLC0415
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\RunOnce") as k:
            winreg.SetValueEx(k, "JarvisDiagnoseWeiter", 0, winreg.REG_SZ, cmd)
        return True
    except OSError as exc:
        print(f"[diag] RunOnce: {exc}", flush=True)
        return False


def _reboot_soon(delay: float = 4.0) -> None:
    def go():
        if IS_WIN:
            _run(["shutdown", "/r", "/t", "15", "/c", "Jarvis: Neustart für die Diagnose. Jarvis macht danach weiter."], 20)
        elif _is_admin() or _which("sudo"):
            _sudo(["systemctl", "reboot"], 30) if _which("systemctl") else _sudo(["shutdown", "-r", "now"], 30)
    threading.Timer(delay, go).start()


def _do_fix(pt: dict, fx: dict, opts: dict, raw: dict) -> dict:
    """Führt eine Reparatur aus. Rückgabe {ok, meldung, details?, url?, suche?, neustart?}."""
    base = pt["id"].split(":", 1)[0]
    fid = fx["id"]
    fb = fid.split(":", 1)[0].split("-", 1)[0]
    end = bool(opts.get("endgueltig"))
    key = f"{base}.{fb}"
    if fx.get("selbst"):   # Handgriffe, die Sven selbst machen muss: Anleitung zurückgeben, nichts ausführen
        return {"ok": True, "manuell": True, "meldung": "Das musst du selbst machen: " + " ".join(f"{i + 1}. {t}" for i, t in enumerate(fx.get("schritte") or []))
                + (f" Wo: {fx['ort']}." if fx.get("ort") else "")}
    # --- überall gleich
    if key in ("bios.site",):
        if opts.get("lokal_oeffnen", True):
            _open_local(fx.get("url") or raw.get("url") or "")
        return {"ok": True, "meldung": "Herstellerseite geöffnet.", "url": fx.get("url") or raw.get("url")}
    if key == "bios.inoffiziell":
        return {"ok": True, "suche": fx.get("suche") or raw.get("bios", ""), "meldung": "Suche inoffizielle BIOS-Versionen…"}
    if key == "space.big":
        return _space_big(pt, raw)
    more = _do_more(key, pt, fx, opts, raw, end)
    if more is not None:
        return more
    more = _do_geraete(key, pt, fx, opts, raw)
    if more is not None:
        return more
    more = _do_komp(key, pt, fx, opts, raw)
    if more is not None:
        return more
    more = _do_ev(key, pt, fx, opts, raw)
    if more is not None:
        return more
    more = _do_bremsen(key, pt, fx)
    if more is not None:
        return more
    more = _do_bsod(key, pt, fx, opts, raw)
    if more is not None:
        return more
    if IS_WIN:
        more = _do_start_shell(key, pt, fx, opts, raw)
        if more is not None:
            return more
    if key == "bin.empty":
        if not end:
            raise Frage("Papierkorb leeren löscht endgültig.")
        if IS_WIN:
            import ctypes  # noqa: PLC0415
            ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x1 | 0x2 | 0x4)
        else:
            t = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "Trash"
            for sub in ("files", "info"):
                shutil.rmtree(t / sub, ignore_errors=True)
                (t / sub).mkdir(parents=True, exist_ok=True)
        return {"ok": True, "meldung": "Papierkorb geleert."}
    if IS_WIN:
        return _do_fix_win(key, pt, fx, opts, raw, end)
    return _do_fix_lx(key, pt, fx, opts, raw, end)


def _do_fix_win(key: str, pt: dict, fx: dict, opts: dict, raw: dict, end: bool) -> dict:
    fid = fx["id"]
    if key in ("disk.scan", "dirty.scan"):
        lw = fid.split("-", 1)[1] if "-" in fid else pt["id"].split(":", 1)[1]
        return _need(admin_call("chkdsk_scan", {"lw": lw}))
    if key == "dirty.fix":
        rp = _restore_point("Dateisystem reparieren")
        r = _need(admin_call("chkdsk_fix", {"lw": pt["id"].split(":", 1)[1]}))
        return {**r, "neustart": True, "meldung": r.get("meldung", "") + rp}
    if key == "ram.memtest":
        return {**_memtest_planen(), "neustart": True}
    if key == "drv.pnp":
        dev = fid.split(":", 1)[1]
        if dev not in [p.get("id") for p in raw.get("pnp") or []]:
            raise RuntimeError("Das Gerät ist nicht mehr in der Problemliste. Bitte neu prüfen.")
        return _need(admin_call("pnp", {"id": dev}))
    if key == "drv.wu":
        rp = _restore_point("Treiber-Updates")
        r = _need(admin_call("wu_install", {"art": "treiber"}))
        return {**r, "meldung": r.get("meldung", "") + rp}
    if key == "bios.update":
        why = _power_ok(raw)
        if why:
            raise RuntimeError(why)
        rp = _restore_point("BIOS-Update")
        _need(admin_call("bitlocker", {}))
        r = _need(admin_call("wu_install", {"art": "firmware"}) if raw.get("fw_upd") else admin_call("bios_vendor", {}))
        if not r.get("ok"):
            raise RuntimeError(r.get("meldung") or "BIOS-Update ging nicht.")
        return {**r, "neustart": True, "alt": raw.get("bios"), "meldung": r.get("meldung", "") + rp}
    if key in ("bios.uefi", "sb.uefi"):
        r = _need(admin_call("uefi", {}))
        return {**r, "neustart": True, "_rebooting": True}
    if key == "upd.install":
        rp = _restore_point("Windows-Updates")
        r = _need(admin_call("wu_install", {"art": "software", "kbs": raw.get("upd_kb") or []}))
        if not r.get("ok"):
            raise RuntimeError((r.get("meldung") or "Updates ließen sich nicht installieren.")
                               + " Weitere Wege am Punkt: „Update-Cache leeren und neu versuchen“ oder „Windows Update öffnen“.")
        return {**r, "neustart": bool(r.get("neustart_noetig")), "meldung": r.get("meldung", "") + rp}
    if key == "auto.orphans":
        orph = _orphans(raw.get("startup") or [])
        if not orph:
            return {"ok": True, "meldung": "Keine verwaisten Einträge mehr."}
        bid = _backup_new(f"Autostart: {len(orph)} verwaiste Einträge (.reg)", "registry", {"eintraege": orph})
        bdir = BACKUP_DIR / bid
        n, nr = 0, 0
        for o in orph:
            ort = str(o.get("ort") or "")
            if ort.startswith(("HKU", "HKCU", "HKLM")):
                k = ort.replace("HKU\\" + ort.split("\\")[1], "HKCU") if ort.startswith("HKU\\") else ort
                k = k.replace("HKEY_LOCAL_MACHINE", "HKLM").replace("HKEY_CURRENT_USER", "HKCU")
                nr += 1
                _reg_export(k, bdir, nr)
                if k.upper().startswith("HKLM"):
                    r = admin_call("reg_delete", {"key": k, "value": o["name"]}, 120)
                    n += 1 if r.get("ok") else 0
                else:
                    code, _ = _run(["reg", "delete", k, "/v", o["name"], "/f"], 20)
                    n += 1 if code == 0 else 0
            elif "Startup" in ort:
                for folder in (Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup",
                               Path(os.environ.get("ProgramData", "")) / "Microsoft/Windows/Start Menu/Programs/StartUp"):
                    for f in folder.glob(f"{o['name']}*"):
                        if recycle([str(f)]).get("ok"):
                            n += 1
        return {"ok": n > 0, "meldung": f"{n} von {len(orph)} verwaisten Einträgen entfernt. Sicherung liegt unter „Sicherungen“."}
    if key == "auto.off":
        name = fid.split(":", 1)[1]
        s = next((x for x in raw.get("startup") or [] if x.get("name") == name), None)
        if not s:
            raise RuntimeError("Den Eintrag gibt es nicht mehr. Bitte neu prüfen.")
        ort = str(s.get("ort") or "")
        hive = "HKLM" if ort.startswith("HKLM") or "Common" in ort else "HKCU"
        sub = "StartupFolder" if "Startup" in ort else ("Run32" if "WOW6432" in ort else "Run")
        k = f"{hive}\\{'SOFTWARE' if hive == 'HKLM' else 'Software'}\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved\\{sub}"
        val = name + (".lnk" if sub == "StartupFolder" and not name.lower().endswith(".lnk") else "")
        bid = _backup_new(f"Autostart „{name}“ abgeschaltet", "registry", {"key": k, "value": val})
        if not _reg_export(k, BACKUP_DIR / bid, 1):
            # Schlüssel gab es noch nicht: Rückweg = Wert wieder auf "an" setzen
            (BACKUP_DIR / bid / "reg1.reg").write_text(
                f"Windows Registry Editor Version 5.00\r\n\r\n[{k.replace('HKLM', 'HKEY_LOCAL_MACHINE').replace('HKCU', 'HKEY_CURRENT_USER')}]\r\n"
                f"\"{val}\"=hex:02,00,00,00,00,00,00,00,00,00,00,00\r\n", encoding="utf-16")
        if hive == "HKLM":
            _need(admin_call("startup_off", {"key": k, "value": val}, 120))
        else:
            code, out = _run(["reg", "add", k, "/v", val, "/t", "REG_BINARY", "/d", "030000000000000000000000", "/f"], 20)
            if code:
                raise RuntimeError(out[-200:])
        return {"ok": True, "meldung": f"„{name}“ startet nicht mehr mit Windows. Rückgängig unter „Sicherungen“."}
    if key == "junk.user":
        sets = _win_junk_sets()
        paths = []
        for k in fx.get("keys") or ["temp", "browser"]:
            if k in sets and not sets[k][2]:
                paths += _junk_entries(sets[k][1], sets[k][3])
        r = _need(recycle(paths, end))
        return {"ok": True, "meldung": _recycled_msg(r)}
    if key == "junk.wintemp":
        return {"ok": True, "meldung": _recycled_msg(_need(admin_call("win_temp", {"endgueltig": end})))}
    if key == "junk.wucache":
        return {"ok": True, "meldung": _recycled_msg(_need(admin_call("wu_cache", {"endgueltig": end})))}
    if key == "junk.component":
        if not end:
            raise Frage("Alte Update-Stände lassen sich nicht in den Papierkorb legen, sie werden endgültig entfernt.")
        rp = _restore_point("Update-Reste aufräumen")
        r = _need(admin_call("cleanmgr", {}))
        return {**r, "meldung": r.get("meldung", "") + rp}
    if key == "ev.viewer":
        _open_local("eventvwr.msc")
        return {"ok": True, "meldung": "Ereignisanzeige geöffnet (am PC)."}
    if key == "svc.start":
        return _need(admin_call("svc_start", {"namen": fx.get("namen") or raw.get("svc") or []}))
    if key == "sfc.sfc":
        rp = _restore_point("Systemdateien reparieren")
        r = _need(admin_call("sfc", {}))
        return {**r, "meldung": r.get("meldung", "") + rp}
    if key == "av.sig":
        return _need(admin_call("defender", {}))
    if key == "up.reboot":
        return {"ok": True, "neustart": True, "meldung": "Der PC startet neu. Jarvis macht danach weiter."}
    raise RuntimeError(f"Für „{fx.get('name')}“ gibt es auf diesem Gerät keine Reparatur.")


def _do_fix_lx(key: str, pt: dict, fx: dict, opts: dict, raw: dict, end: bool) -> dict:
    pm = _pkg_mgr()
    env_apt = ["env", "DEBIAN_FRONTEND=noninteractive"]

    def inst(*pkgs):
        if pm == "apt-get":
            _sudo([*env_apt, "apt-get", "update"], 600)
            code, out = _sudo([*env_apt, "apt-get", "install", "-y", *pkgs], 900)
        elif pm == "dnf":
            code, out = _sudo(["dnf", "install", "-y", *pkgs], 900)
        elif pm == "pacman":
            code, out = _sudo(["pacman", "-S", "--noconfirm", *pkgs], 900)
        else:
            return 1, "Kein bekannter Paketmanager"
        return code, out
    if key == "disk.smartmontools":
        code, out = inst("smartmontools")
        if code:
            raise RuntimeError(out[-300:])
        return {"ok": True, "meldung": "smartmontools installiert. Beim nächsten Prüfen sieht Jarvis die SMART-Werte."}
    if key == "drv.firmware_pkg":
        code, out = inst("linux-firmware") if "ubuntu" in _rd("/etc/os-release").lower() else inst("firmware-linux-nonfree", "firmware-misc-nonfree")
        if code:
            raise RuntimeError(out[-300:])
        return {"ok": True, "meldung": "Firmware-Pakete installiert. Wirkt nach einem Neustart."}
    if key == "bios.update":
        why = _power_ok(raw)
        if why:
            raise RuntimeError(why)
        if raw.get("pi_eeprom") or _is_pi():
            code, out = _sudo(["rpi-eeprom-update", "-a"], 300)
        else:
            code, out = _sudo(["fwupdmgr", "update", "-y", "--no-reboot-check"], 1800)
        if code:
            raise RuntimeError(out[-300:])
        return {"ok": True, "neustart": True, "alt": raw.get("bios"), "meldung": "Firmware-Update vorbereitet, es wird beim Neustart eingespielt.", "ausgabe": out[-600:]}
    if key == "upd.install":
        if pm == "apt-get":
            c1, o1 = _sudo([*env_apt, "apt-get", "update"], 600)
            code, out = _sudo([*env_apt, "apt-get", "-y", "-o", "Dpkg::Options::=--force-confold", "-o", "Dpkg::Options::=--force-confdef", "upgrade"], 3600)
        elif pm == "dnf":
            code, out = _sudo(["dnf", "-y", "upgrade"], 3600)
        elif pm == "pacman":
            code, out = _sudo(["pacman", "-Syu", "--noconfirm"], 3600)
        else:
            raise RuntimeError("Kein bekannter Paketmanager")
        if code:
            raise RuntimeError(out[-300:])
        m = re.search(r"(\d+) (?:aktualisiert|upgraded)", out)
        return {"ok": True, "meldung": f"{m.group(1) if m else 'Alle'} Pakete aktualisiert." + (" Ein Neustart ist nötig." if os.path.exists("/var/run/reboot-required") else "")}
    if key == "junk.user":
        paths = _junk_entries([HOME / ".cache"], 14) + [p for p in _junk_entries([Path(tempfile.gettempdir())], 7)
                                                       if os.path.exists(p) and os.lstat(p).st_uid == os.getuid() and "jarvis" not in p.lower()]
        r = _need(recycle(paths, end))
        return {"ok": True, "meldung": _recycled_msg(r)}
    if key == "junk.apt":
        r = _need(_recycle_any(glob.glob("/var/cache/apt/archives/*.deb"), end, as_root=True))
        return {"ok": True, "meldung": _recycled_msg(r)}
    if key == "junk.journal":
        if not end:
            raise Frage("Alte Protokolle werden endgültig gelöscht (zu groß für den Papierkorb).")
        code, out = _sudo(["journalctl", "--vacuum-size=500M"], 300)
        if code:
            raise RuntimeError(out[-300:])
        return {"ok": True, "meldung": out.splitlines()[-1] if out else "Protokoll gekürzt."}
    if key == "junk.docker":
        if not end:
            raise Frage("Docker-Images werden endgültig entfernt (kein Papierkorb möglich).")
        c1, o1 = _run(["docker", "image", "prune", "-af"], 900)
        c2, o2 = _run(["docker", "builder", "prune", "-af"], 900)
        if c1:
            raise RuntimeError(o1[-300:])
        m = re.search(r"Total reclaimed space:\s*(\S+)", o1)
        return {"ok": True, "meldung": f"Ungenutzte Docker-Images entfernt ({m.group(1) if m else '?'} frei)."}
    if key == "svc.start":
        res = []
        for n in raw.get("failed") or []:
            if re.fullmatch(r"[\w@.\-]+\.service", n):
                code, out = _sudo(["systemctl", "restart", n], 120)
                res.append(f"{n}: {'läuft' if code == 0 else out[-120:]}")
        return {"ok": True, "meldung": "; ".join(res) or "Nichts zu tun."}
    if key == "up.reboot":
        if not _is_admin() and _sudo(["true"], 10)[0]:
            raise RuntimeError("Neustart braucht root-Rechte.")
        return {"ok": True, "neustart": True, "meldung": "Das Gerät startet neu. Jarvis macht danach weiter."}
    raise RuntimeError(f"Für „{fx.get('name')}“ gibt es auf diesem Gerät keine Reparatur.")


# ====================================================================== Mehr Aktionen: zu jedem Problem etwas, das Jarvis selbst tun kann
_MULTI = ("gpu", "leck", "bremse", "kireste", "space", "ev", "bsod", "sfc", "ram", "temp", "bat", "av", "os", "upd", "sb", "start", "shell", "geraete")
_CACHE_DIRS = {".cache", ".npm", ".nuget", ".gradle", ".m2", ".yarn", ".pnpm-store", ".cargo", ".rustup", ".conda", ".p2", ".vscode-server",
               "npm-cache", "pip", "cache", "caches", "temp", "tmp", "crashdumps", "code cache", "gpucache"}
# Bekannte Windows-Ordner, die sich sauber auf ein anderes Laufwerk umziehen lassen (Wert in „User Shell Folders“)
_KNOWN = {"downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "documents": "Personal", "dokumente": "Personal", "pictures": "My Pictures",
          "bilder": "My Pictures", "videos": "My Video", "music": "My Music", "musik": "My Music", "desktop": "Desktop"}
_USF = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
_SSENSE = r"HKCU\Software\Microsoft\Windows\CurrentVersion\StorageSense\Parameters\StoragePolicy"


def _fx_add(pt: dict, *fixes) -> None:
    have = {f["id"] for f in pt.get("fixes") or []}
    pt.setdefault("fixes", [])
    pt["fixes"] += [f for f in fixes if f and f["id"] not in have]


def _more_fixes(pts: list[dict], raw: dict) -> None:
    """Ergänzt die Prüfpunkte um Aktionen zum Beheben (jeweils mit Risiko-Hinweis)."""
    by = {}
    for p in pts:
        by.setdefault(p["id"].split(":", 1)[0], []).append(p)
    junk_user = next((f for p in by.get("junk", []) for f in p.get("fixes") or [] if f["id"] == "user"), None)
    for p in by.get("space", []):
        if junk_user:
            _fx_add(p, {**junk_user, "id": "temp", "name": junk_user["name"].replace("aufräumen", "in den Papierkorb")})
        else:
            _fx_add(p, F("temp", "Temp und Caches aufräumen", "gering",
                         "Verschiebt alte temporäre Dateien und Caches in den Papierkorb (Dateien in Benutzung bleiben liegen).",
                         "Programme legen Caches bei Bedarf neu an (erster Start etwas langsamer). Platz wird erst frei, wenn der Papierkorb geleert wird.",
                         "Alles landet im Papierkorb. Passt es nicht hinein, fragt Jarvis vorher, ob endgültig gelöscht werden soll."))
        if IS_WIN:
            _fx_add(p, F("cleanmgr", "Windows-Datenträgerbereinigung öffnen", "gering",
                         "Öffnet die Datenträgerbereinigung von Windows am PC: dort wählst du selbst, was weg soll.",
                         "Was du dort ankreuzt, löscht Windows endgültig (nicht über den Papierkorb).", ""),
                    F("storagesense", "Speicheroptimierung einschalten", "gering",
                      "Schaltet die Windows-Speicheroptimierung ein: Windows räumt Temp-Dateien und alte Papierkorb-Inhalte künftig selbst auf.",
                      "Windows leert dann Dateien, die länger als 30 Tage im Papierkorb liegen.", "Die Einstellung wird vorher gesichert (Reiter Sicherungen, rückgängig).", manuell=True))
            hib = 0
            try:
                hib = os.stat(os.path.join(os.environ.get("SystemDrive", "C:") + os.sep, "hiberfil.sys")).st_size
            except OSError:
                pass
            if hib > 1024 ** 3:
                _fx_add(p, F("hiber", f"Ruhezustand abschalten ({_gb(hib)} frei)", "mittel",
                             "Schaltet den Ruhezustand aus (powercfg /h off). Die Datei hiberfil.sys verschwindet und der Platz wird frei.",
                             "Kein Ruhezustand mehr (Energiesparen geht weiter). Windows-Schnellstart ist dann ebenfalls aus, der PC startet etwas langsamer.",
                             "Rückgängig jederzeit mit „powercfg /h on“ (als Administrator).", admin=True))
        if not any(f["id"] == "big" for f in p["fixes"]):
            _fx_add(p, F("big", "Größte Ordner zeigen", "gering", "Listet die größten Ordner (nur lesen).", "Keins.", ""))
        for f in p["fixes"]:
            if f["id"] == "big":
                f["name"], f["was"] = "Größte Ordner zeigen und aufräumen", f["was"].rstrip(".") + ". Danach bietet Jarvis zu jedem großen Ordner passende Aktionen an (leeren, aufräumen, verschieben, öffnen)."
    for key, what in (("ram", "Arbeitsspeicher"), ("temp", "Prozessor-Last")):
        for p in by.get(key, []):
            if p["status"] in ("warn", "fehler") or key == "ram":
                _fx_add(p, F("top", f"Programme mit viel {what} zeigen", "gering",
                             f"Listet die Programme, die gerade am meisten {what} brauchen. Danach lässt sich jedes einzeln beenden.", "Keins (nur lesen).", ""))
    for p in by.get("bat", []):
        if IS_WIN and "Kein Akku" not in str(p.get("wert")):
            _fx_add(p, F("report", "Akku-Bericht erstellen", "gering", "Erstellt den Windows-Akkubericht (powercfg /batteryreport) mit Kapazitätsverlauf und öffnet ihn am PC.",
                         "Keins.", "", manuell=True))
    for p in by.get("av", []):
        if IS_WIN and raw.get("fw_off"):
            _fx_add(p, F("fw", "Firewall einschalten", "gering", "Schaltet die Windows-Firewall für alle Netzwerkprofile ein: " + ", ".join(raw["fw_off"]) + ".",
                         "Selten blockiert die Firewall dann Programme, die eingehende Verbindungen brauchen (z. B. Spieleserver). Windows fragt dann nach.", "", admin=True))
        if IS_WIN and raw.get("def") and not raw.get("av_other") and (not raw.get("def_an") or not raw.get("def_rt")):
            _fx_add(p, F("rt", "Echtzeitschutz einschalten", "gering", "Schaltet den Echtzeitschutz von Microsoft Defender ein.",
                         "Keins. Ist der Manipulationsschutz an oder regelt eine Firma das Gerät, kann Windows das ablehnen.", "", admin=True))
        if IS_WIN and raw.get("def_an"):
            _fx_add(p, F("quick", "Schnellscan starten", "gering", "Startet einen Schnellscan mit Microsoft Defender und meldet Funde.",
                         "Keins. Der PC ist einige Minuten etwas langsamer.", "", admin=True, dauer="5–15 Minuten", manuell=True))
    for p in by.get("os", []):
        if IS_WIN and raw.get("act") is False:
            _fx_add(p, F("act", "Aktivierung öffnen", "gering", "Öffnet am PC Einstellungen > Aktivierung, dort Produktschlüssel eingeben oder Problembehandlung starten.", "Keins.", ""))
        if IS_WIN:
            _fx_add(p, F("rp", "Wiederherstellungspunkt anlegen", "gering", "Legt jetzt einen Windows-Wiederherstellungspunkt an (Systemschutz für C: wird dafür eingeschaltet).",
                         "Belegt etwas Platz auf C:. Windows erlaubt nur einen Punkt pro Tag.", "", admin=True))
    for p in by.get("upd", []):
        if raw.get("upd_fehlt") and not p.get("fixes"):
            _fx_add(p, F("install", "Updates suchen und installieren", "mittel", "Sucht jetzt in Ruhe nach Windows-Updates und installiert sie. Braucht ein Update einen Neustart, macht Jarvis danach weiter.",
                         "Ein Update kann selten Probleme machen (Treiber, Programme). Während der Installation den PC nicht ausschalten.",
                         "Jarvis legt vorher einen Wiederherstellungspunkt an.", admin=True, neustart=True, dauer="10–40 Minuten"))
        if IS_WIN and p.get("status") in ("warn", "fehler"):
            _fx_add(p, F("uso", "Von Windows Update selbst installieren lassen", "mittel",
                         "Stößt Windows Update an (suchen, laden, installieren), wie in den Einstellungen. Jarvis wartet bis 25 Minuten und meldet das Ergebnis.",
                         "Wie bei jedem Update: selten Probleme mit Treibern oder Programmen. Den PC währenddessen nicht ausschalten.",
                         "Updates lassen sich in den Einstellungen wieder deinstallieren.", admin=True, dauer="5–30 Minuten", manuell=True))
            _fx_add(p, F("cache", "Update-Cache leeren und neu versuchen", "mittel",
                         "Leert den Download-Ordner von Windows Update (kaputte Downloads) und installiert die Updates danach neu.",
                         "Windows lädt die Updates neu herunter. Der Update-Dienst wird kurz angehalten.",
                         "Alte Downloads landen im Papierkorb.", admin=True, dauer="10–40 Minuten", manuell=True))
            _fx_add(p, F("open", "Windows Update öffnen", "gering", "Öffnet am PC Einstellungen › Windows Update, dort lässt sich alles von Hand anstoßen.", "Keins.", "", manuell=True))
    for p in by.get("sb", []):
        if IS_WIN and raw.get("tpm_off"):
            _fx_add(p, F("uefi", "Neustart ins BIOS-Setup", "mittel", "Startet den PC ins UEFI-Setup, dort lässt sich das TPM (fTPM/PTT) einschalten.",
                         "Offene Programme werden geschlossen. Falsch gesetzte BIOS-Werte können den Start verhindern.", "", admin=True, neustart=True))


def _set_dyn(punkt: str, fixes: list[dict], details=None) -> dict | None:
    """Neue Aktionen aus einem Ergebnis (z. B. größte Ordner) dauerhaft an den Punkt hängen, alte ersetzen."""
    with _lock:
        d = _load(LAST_FILE) or {}
        for p in d.get("punkte", []):
            if p["id"] == punkt:
                p["fixes"] = [f for f in p.get("fixes") or [] if not f.get("dyn")] + [{**f, "dyn": True} for f in fixes]
                if details is not None:
                    p["details"] = [str(x) for x in details][:40]
                _save(LAST_FILE, d)
                return p
    return None


def _drop_dyn(punkt: str, fid: str) -> dict | None:
    with _lock:
        d = _load(LAST_FILE) or {}
        for p in d.get("punkte", []):
            if p["id"] == punkt:
                p["fixes"] = [f for f in p.get("fixes") or [] if f["id"] != fid]
                _save(LAST_FILE, d)
                return p
    return None


def _sizes(base: Path, limit: float = 40) -> list[tuple[Path, int]]:
    out = []
    t0 = time.time()
    try:
        for d1 in base.iterdir():
            if time.time() - t0 > limit:
                break
            if d1.is_symlink():
                continue
            try:
                out.append((d1, _dir_size([d1], 6)[0] if d1.is_dir() else d1.stat().st_size))
            except OSError:
                pass
    except OSError:
        pass
    out.sort(key=lambda x: -x[1])
    return out


def _other_drive(need: int, raw: dict) -> str:
    """Laufwerk (nicht das System-Laufwerk) mit genug Platz zum Auslagern, sonst ''."""
    sysd = (os.environ.get("SystemDrive") or "C:")[0].upper()
    best, free = "", 0
    for v in raw.get("vols") or [{"lw": x} for x in raw.get("fixed") or []]:
        lw = str(v.get("lw") or "")[:1].upper()
        if not lw or lw == sysd:
            continue
        try:
            f = shutil.disk_usage(f"{lw}:\\").free
        except OSError:
            continue
        if f > need * 1.2 + 2 * 1024 ** 3 and f > free:
            best, free = lw, f
    return best


def _space_big(pt: dict, raw: dict) -> dict:
    """Größte Ordner zeigen und zu jedem passende Aktionen anbieten."""
    found = _sizes(HOME)
    det = [f"{_gb(s)}  {p}" for p, s in found[:20]]
    fx: list[dict] = []
    la = HOME / "AppData" / "Local"
    extra = []
    if IS_WIN and la.is_dir():  # AppData ist groß, aber nur bestimmte Caches darin sind sicher
        for sub in ("Temp", "npm-cache", "pip/Cache", "CrashDumps", "D3DSCache", "NVIDIA/DXCache", "Microsoft/Windows/INetCache", "Package Cache", "Yarn/Cache", "electron/Cache", "ms-playwright"):
            q = la / sub
            if q.is_dir():
                extra.append((q, _dir_size([q], 4)[0]))
    for p, s in found[:12] + extra:
        if s < 50 * 1024 ** 2:
            continue
        nm = p.name
        low = nm.lower().lstrip(".")
        rel = str(p.relative_to(HOME)) if HOME in p.parents else str(p)
        if p.is_dir() and (nm.lower() in _CACHE_DIRS or low in _CACHE_DIRS or p in [q for q, _ in extra]):
            fx.append(F(f"clean:{rel}", f"„{rel}“ leeren ({_gb(s)})", "mittel" if nm.lower() in (".nuget", ".gradle", ".m2", ".cargo", ".rustup", ".conda", ".p2", "ms-playwright") else "gering",
                        f"Verschiebt den Inhalt von {p} in den Papierkorb. Der Ordner selbst bleibt.",
                        "Das ist ein Zwischenspeicher: Programme laden die Dateien bei Bedarf neu (dauert beim nächsten Mal länger, kostet Datenvolumen)."
                        + (" Bei Paket-Ordnern (z. B. .nuget, .gradle, .m2, .p2, Playwright) müssen Entwicklungsprojekte ihre Pakete neu laden." if nm.lower() not in ("temp", ".cache", "cache") else ""),
                        "Alles landet im Papierkorb. Passt es nicht hinein, fragt Jarvis vorher.", pfad=str(p)))
            continue
        if p.is_dir() and low in ("downloads",):
            old = _dir_size([p], 6, 30)[0]
            if old > 20 * 1024 ** 2:
                fx.append(F(f"old:{rel}", f"„{rel}“: Dateien älter als 30 Tage in den Papierkorb ({_gb(old)})", "mittel",
                            f"Verschiebt alles in {p}, das seit über 30 Tagen nicht geändert wurde, in den Papierkorb.",
                            "Darunter können Installationsdateien oder Dokumente sein, die du noch brauchst. Vorher kurz hineinschauen.",
                            "Alles landet im Papierkorb und lässt sich zurückholen.", pfad=str(p)))
        if IS_WIN and p.is_dir() and low in _KNOWN:
            lw = _other_drive(s, raw)
            if lw:
                ziel = f"{lw}:\\Ausgelagert\\{nm}"
                fx.append(F(f"move:{rel}", f"„{nm}“ nach {lw}: verschieben ({_gb(s)})", "mittel",
                            f"Verschiebt den Ordner nach {ziel} und stellt Windows so um, dass „{nm}“ künftig dort liegt (wie Eigenschaften > Pfad > Verschieben).",
                            "Programme, die den alten Pfad fest gespeichert haben, finden Dateien evtl. nicht mehr. Dateien in Benutzung bleiben am alten Ort. "
                            "Bis zum nächsten Abmelden zeigt der Explorer evtl. noch den alten Ort.",
                            "Die alte Ort-Einstellung wird gesichert (Reiter Sicherungen). Rückgängig stellt den Ort zurück, die Dateien verschiebst du dann mit derselben Aktion zurück.",
                            pfad=str(p), ziel=ziel, wert=_KNOWN[low]))
        if p.is_dir() and IS_WIN:
            fx.append(F(f"open:{rel}", f"„{rel}“ im Explorer öffnen", "gering", f"Öffnet {p} am PC, damit du selbst schauen kannst, was weg kann.", "Keins.", "", pfad=str(p)))
    fx = fx[:24]
    np = _set_dyn(pt["id"], fx)
    return {"ok": True, "meldung": "Die größten Ordner" + (f": {len(fx)} Aktionen zum Aufräumen stehen jetzt beim Punkt." if fx else " (nichts, das Jarvis gefahrlos aufräumen kann):"),
            "details": det, **({"punkt": np} if np else {})}


def _top_procs(by: str) -> list[dict]:
    me = os.getpid()
    out = []
    if psutil:
        procs = list(psutil.process_iter(["pid", "name", "memory_info", "username"]))
        if by == "cpu":
            for pr in procs:
                try:
                    pr.cpu_percent(None)
                except psutil.Error:
                    pass
            time.sleep(1.0)
        for pr in procs:
            try:
                v = pr.cpu_percent(None) if by == "cpu" else (pr.info.get("memory_info").rss if pr.info.get("memory_info") else 0)
                out.append({"pid": pr.pid, "name": pr.info.get("name") or "?", "v": v})
            except psutil.Error:
                pass
    elif IS_WIN:
        code, o = _run(["tasklist", "/fo", "csv", "/nh"], 30)
        for ln in o.splitlines():
            c = [x.strip('"') for x in ln.split('","')]
            if len(c) >= 5:
                try:
                    out.append({"pid": int(c[1]), "name": c[0], "v": int(re.sub(r"\D", "", c[4]) or 0) * 1024})
                except ValueError:
                    pass
    else:
        code, o = _run(["ps", "-eo", "pid,comm,rss,pcpu", "--no-headers"], 20)
        for ln in o.splitlines():
            c = ln.split()
            if len(c) >= 4:
                try:
                    out.append({"pid": int(c[0]), "name": c[1], "v": float(c[3]) if by == "cpu" else int(c[2]) * 1024})
                except ValueError:
                    pass
    skip = {"system", "idle", "system idle process", "registry", "memory compression", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
            "lsass.exe", "smss.exe", "svchost.exe", "dwm.exe", "explorer.exe", "systemd", "init", "kthreadd", "sshd", "dockerd", "containerd"}
    out = [x for x in out if x["pid"] not in (0, 1, 4, me, os.getppid()) and x["name"].lower() not in skip and "jarvis" not in x["name"].lower()
           and "python" not in x["name"].lower()]
    out.sort(key=lambda x: -x["v"])
    return out[:8]


def _do_more(key: str, pt: dict, fx: dict, opts: dict, raw: dict, end: bool) -> dict | None:
    """Die zusätzlichen Aktionen. None = nicht zuständig."""
    fid = fx["id"]

    def under_home(p: str) -> Path:
        q = Path(p).resolve()
        if HOME.resolve() not in q.parents:
            raise RuntimeError("Nur Ordner im Benutzerordner.")
        return q
    if key == "space.temp":
        if IS_WIN:
            sets = _win_junk_sets()
            paths = []
            for k in fx.get("keys") or ["temp", "browser", "crash", "thumbs", "shader"]:
                if k in sets and not sets[k][2]:
                    paths += _junk_entries(sets[k][1], sets[k][3])
        else:
            paths = _junk_entries([HOME / ".cache"], 14) + [p for p in _junk_entries([Path(tempfile.gettempdir())], 7)
                                                           if os.path.exists(p) and os.lstat(p).st_uid == os.getuid() and "jarvis" not in p.lower()]
        return {"ok": True, "meldung": _recycled_msg(_need(recycle(paths, end)))}
    if key == "space.clean":
        q = under_home(fx.get("pfad") or "")
        r = _need(recycle([str(x) for x in q.iterdir()] if q.is_dir() else [], end))
        return {"ok": True, "meldung": f"{q.name}: " + _recycled_msg(r), "punkt": _drop_dyn(pt["id"], fid)}
    if key == "space.old":
        q = under_home(fx.get("pfad") or "")
        lim = time.time() - 30 * 86400
        paths = []
        for x in q.iterdir():
            try:
                if x.lstat().st_mtime < lim:
                    paths.append(str(x))
            except OSError:
                pass
        r = _need(recycle(paths, end))
        return {"ok": True, "meldung": f"{q.name}: " + _recycled_msg(r), "punkt": _drop_dyn(pt["id"], fid)}
    if key == "space.open":
        _open_local(str(under_home(fx.get("pfad") or "")))
        return {"ok": True, "meldung": "Ordner am PC geöffnet."}
    if key == "space.move" and IS_WIN:
        q, ziel, wert = under_home(fx.get("pfad") or ""), Path(fx.get("ziel") or ""), str(fx.get("wert") or "")
        if wert not in _KNOWN.values() or not re.fullmatch(r"[D-Zd-z]:\\Ausgelagert\\[^\\/:*?\"<>|]{1,80}", str(ziel)):
            raise RuntimeError("Ungültiges Ziel. Bitte neu prüfen.")
        bid = _backup_new(f"Ordner „{q.name}“ nach {ziel} verlegt (Ort-Einstellung)", "registry", {"key": _USF, "value": wert, "alt": str(q), "neu": str(ziel)})
        _reg_export(_USF, BACKUP_DIR / bid, 1)
        ziel.mkdir(parents=True, exist_ok=True)
        moved, errs = 0, []
        for x in list(q.iterdir()):
            try:
                if x.name.lower() == "desktop.ini":
                    continue
                shutil.move(str(x), str(ziel / x.name))
                moved += 1
            except (OSError, shutil.Error):
                errs.append(x.name)
        code, out = _run(["reg", "add", _USF, "/v", wert, "/t", "REG_EXPAND_SZ", "/d", str(ziel), "/f"], 20)
        if code:
            raise RuntimeError(f"{moved} Einträge verschoben, aber Windows-Ort ließ sich nicht umstellen: {out[-200:]}")
        return {"ok": True, "punkt": _drop_dyn(pt["id"], fid),
                "meldung": f"„{q.name}“ liegt jetzt unter {ziel} ({moved} Einträge verschoben)."
                           + (f" {len(errs)} waren in Benutzung und blieben am alten Ort." if errs else "") + " Einmal ab- und wieder anmelden, dann nutzt Windows überall den neuen Ort."}
    if key == "space.cleanmgr" and IS_WIN:
        try:
            subprocess.Popen(["cleanmgr.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603,S607
        except OSError as exc:
            raise RuntimeError(f"Datenträgerbereinigung ließ sich nicht öffnen: {exc}") from None
        return {"ok": True, "meldung": "Datenträgerbereinigung am PC geöffnet."}
    if key == "space.storagesense" and IS_WIN:
        bid = _backup_new("Speicheroptimierung eingeschaltet", "registry", {"key": _SSENSE, "value": "01"})
        if not _reg_export(_SSENSE, BACKUP_DIR / bid, 1):
            (BACKUP_DIR / bid / "reg1.reg").write_text(
                "Windows Registry Editor Version 5.00\r\n\r\n[" + _SSENSE.replace("HKCU", "HKEY_CURRENT_USER") + "]\r\n\"01\"=dword:00000000\r\n", encoding="utf-16")
        code, out = _run(["reg", "add", _SSENSE, "/v", "01", "/t", "REG_DWORD", "/d", "1", "/f"], 20)
        if code:
            raise RuntimeError(out[-200:])
        return {"ok": True, "meldung": "Speicheroptimierung ist an. Rückgängig unter „Sicherungen“."}
    if key == "space.hiber" and IS_WIN:
        return _need(admin_call("hiber_off", {}))
    if key in ("ram.top", "temp.top"):
        by = "cpu" if key == "temp.top" else "mem"
        procs = _top_procs(by)
        fixes = [F(f"kill:{x['pid']}", f"„{x['name'][:40]}“ beenden", "mittel",
                   f"Beendet das Programm {x['name']} (PID {x['pid']}).",
                   "Ungespeicherte Arbeit in diesem Programm geht verloren. Gehört es zu Windows oder einem Dienst, startet es evtl. von selbst neu.", "",
                   pid=x["pid"], prog=x["name"]) for x in procs]
        det = [f"{x['name']} (PID {x['pid']}): " + (f"{x['v']:.0f} % CPU" if by == "cpu" else _gb(x["v"])) for x in procs]
        return {"ok": True, "meldung": "Diese Programme brauchen gerade am meisten:", "details": det, "punkt": _set_dyn(pt["id"], fixes)}
    if key in ("ram.kill", "temp.kill", "gpu.kill", "leck.kill", "bremse.kill"):
        pid, name = int(fx.get("pid") or 0), str(fx.get("prog") or "")
        cur = ""
        if psutil:
            try:
                cur = psutil.Process(pid).name()
            except psutil.Error:
                cur = ""
        elif IS_WIN:
            cur = _run(["tasklist", "/fi", f"PID eq {pid}", "/fo", "csv", "/nh"], 15)[1].split(",")[0].strip('"')
        else:
            cur = _rd(f"/proc/{pid}/comm")
        if not pid or cur.lower() != name.lower():
            return {"ok": True, "meldung": f"„{name}“ läuft nicht mehr.", "punkt": _drop_dyn(pt["id"], fid)}
        if IS_WIN:
            code, out = _run(["taskkill", "/pid", str(pid), "/t", "/f"], 20)
        else:
            code, out = _run(["kill", str(pid)], 10)
            if code and (_is_admin() or _which("sudo")):
                code, out = _sudo(["kill", str(pid)], 20)
        if code:
            raise RuntimeError(f"„{name}“ ließ sich nicht beenden: {out[-200:]}")
        return {"ok": True, "meldung": f"„{name}“ beendet.", "punkt": _drop_dyn(pt["id"], fid)}
    if key == "bat.report" and IS_WIN:
        f = Path(tempfile.gettempdir()) / "jarvis-akkubericht.html"
        code, out = _run(["powercfg", "/batteryreport", "/output", str(f)], 60)
        if code or not f.exists():
            raise RuntimeError(out[-200:] or "Akku-Bericht ging nicht.")
        _open_local(str(f))
        return {"ok": True, "meldung": f"Akku-Bericht erstellt und am PC geöffnet ({f})."}
    if key == "av.fw":
        return _need(admin_call("fw_on", {}))
    if key == "av.rt":
        return _need(admin_call("defender_rt", {}))
    if key == "av.quick":
        return _need(admin_call("defender_scan", {}))
    if key == "upd.open":
        _open_local("ms-settings:windowsupdate")
        return {"ok": True, "meldung": "Windows Update am PC geöffnet."}
    if key == "upd.uso":
        r = _need(admin_call("wu_uso", {"kbs": raw.get("upd_kb") or []}, 40 * 60))
        if not r.get("ok"):
            raise RuntimeError(r.get("meldung") or "Windows Update hat nicht geantwortet.")
        return r
    if key == "upd.cache":
        c = _need(admin_call("wu_cache", {"endgueltig": end}))
        rp = _restore_point("Windows-Updates")
        r = _need(admin_call("wu_install", {"art": "software", "kbs": raw.get("upd_kb") or []}))
        if not r.get("ok"):
            raise RuntimeError("Cache geleert (" + _recycled_msg(c) + "), aber: " + (r.get("meldung") or "Installation ging nicht."))
        return {**r, "neustart": bool(r.get("neustart_noetig")), "meldung": "Cache geleert. " + r.get("meldung", "") + rp}
    if key == "os.act":
        _open_local("ms-settings:activation")
        return {"ok": True, "meldung": "Aktivierung am PC geöffnet."}
    if key == "os.rp":
        r = admin_call("restore_point", {"name": "Jarvis: von Hand"}, 600)
        if not r.get("ok"):
            raise RuntimeError(r.get("meldung") or r.get("fehler") or "Ging nicht.")
        return r
    return None


def _adm_hiber_off(a):
    code, out = _run(["powercfg", "/h", "off"], 60)
    return {"ok": code == 0, "meldung": "Ruhezustand ist aus, hiberfil.sys wurde entfernt." if code == 0 else out[-200:]}


def _adm_fw_on(a):
    code, out = _ps("Set-NetFirewallProfile -Profile Domain,Public,Private -Enabled True", 60)
    return {"ok": code == 0, "meldung": "Firewall ist für alle Profile an." if code == 0 else out[-200:]}


def _adm_defender_rt(a):
    code, out = _ps("Set-MpPreference -DisableRealtimeMonitoring $false; (Get-MpComputerStatus).RealTimeProtectionEnabled", 120)
    ok = code == 0 and "True" in out
    return {"ok": ok, "meldung": "Echtzeitschutz ist an." if ok else "Windows hat abgelehnt (Manipulationsschutz oder Firmen-Richtlinie?): " + out[-160:]}


def _adm_defender_scan(a):
    code, out = _ps("Start-MpScan -ScanType QuickScan; $t=Get-MpThreatDetection | Where-Object { $_.InitialDetectionTime -gt (Get-Date).AddHours(-1) }; @($t).Count", 3600)
    n = re.findall(r"\d+", out)
    return {"ok": code == 0, "meldung": (f"Schnellscan fertig: {n[-1]} Fund(e)." if n and n[-1] != "0" else "Schnellscan fertig: nichts gefunden.") if code == 0 else out[-200:]}


ADMIN_OK.update({"wu_uso": _adm_wu_uso})
ADMIN_OK.update({"hiber_off": _adm_hiber_off, "fw_on": _adm_fw_on, "defender_rt": _adm_defender_rt, "defender_scan": _adm_defender_scan})


# ====================================================================== Diagnose, Plan, Aufträge
# ====================================================================== Start (Boot) und Taskleiste/Desktop (Windows)
# Sven (19.12.): PC bleibt manchmal im UEFI-Startmenü hängen (Start von Hand auswählen), Taskleiste und
# Desktop-Symbole verschieben sich immer wieder. Beides hier gezielt prüfen und beheben.
_SB_PS = r"""
$o=@{}
function D($x){ if($x){ try{ return ([datetime]$x).ToString('yyyy-MM-ddTHH:mm:ss') }catch{ return "$x" } } }
$s=(Get-Date).AddDays(-30)
$o.fast=(Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power').HiberbootEnabled
$o.esp=@(Get-Partition | ?{ "$($_.GptType)" -eq '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}' } | %{@{disk=$_.DiskNumber;nr=$_.PartitionNumber;size=$_.Size}})
$o.dsk=@(Get-Disk | %{@{nr=$_.Number;name="$($_.FriendlyName)".Trim();boot=$_.IsBoot;sys=$_.IsSystem;bus="$($_.BusType)";stil="$($_.PartitionStyle)"}})
$o.kp41=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-Power';Id=41;StartTime=$s} -MaxEvents 40 | %{@{t=(D $_.TimeCreated);bc=$_.Properties[0].Value;pb=$_.Properties[2].Value}})
$o.e6008=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='EventLog';Id=6008;StartTime=$s} -MaxEvents 40 | %{@{t=(D $_.TimeCreated)}})
$o.bt=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-Boot';Id=27;StartTime=$s} -MaxEvents 80 | %{@{t=(D $_.TimeCreated);typ=$_.Properties[0].Value}})
$o.uhr=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-General';Id=1;StartTime=$s} -MaxEvents 300 | %{@{t=(D $_.TimeCreated);neu=(D $_.Properties[0].Value);alt=(D $_.Properties[1].Value)}})
$o.bp=@(Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Diagnostics-Performance/Operational';Id=100;StartTime=$s} -MaxEvents 10 | %{@{t=(D $_.TimeCreated);ms=$_.Properties[5].Value}})
$o.mon=@(Get-CimInstance -Namespace root\wmi WmiMonitorID | %{@{name=(($_.UserFriendlyName | ?{$_ -ne 0} | %{[char]$_}) -join '');inst="$($_.InstanceName)";aktiv=$_.Active}})
$o.conn=@(Get-CimInstance -Namespace root\wmi WmiMonitorConnectionParams | %{@{inst="$($_.InstanceName)";tech=[int64]$_.VideoOutputTechnology}})
try{ Add-Type -AssemblyName System.Windows.Forms; $o.scr=@([System.Windows.Forms.Screen]::AllScreens | %{@{name=$_.DeviceName;prim=$_.Primary;x=$_.Bounds.X;y=$_.Bounds.Y;w=$_.Bounds.Width;h=$_.Bounds.Height}}) }catch{}
$o.gpu=@(Get-CimInstance Win32_VideoController | %{@{name=$_.Name;ver=$_.DriverVersion;datum=(D $_.DriverDate)}})
$o.tdr=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Display';Id=4101;StartTime=$s} -MaxEvents 40 | %{@{t=(D $_.TimeCreated)}})
$o.gpuerr=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='nvlddmkm','amdkmdag','amdkmdap','igfx','igfxn';Level=1,2;StartTime=$s} -MaxEvents 40 | %{@{t=(D $_.TimeCreated);p=$_.ProviderName;id=$_.Id}})
$o.exp=@(Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Application Error','Application Hang';Id=1000,1002;StartTime=$s} -MaxEvents 300 | ?{ "$($_.Properties[0].Value)" -ieq 'explorer.exe' } | %{@{t=(D $_.TimeCreated);id=$_.Id;mod="$($_.Properties[3].Value)"}})
$dk=Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\Shell\Bags\1\Desktop'
$o.ffl=$dk.FFlags
$o.mm=(Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced').MMTaskbarEnabled
$o.dpi=@(Get-ChildItem 'HKCU:\Control Panel\Desktop\PerMonitorSettings' | %{ (Get-ItemProperty $_.PSPath).DpiValue })
$apps=@()
foreach($k in 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*','HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*','HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'){ $apps+=@(Get-ItemProperty $k | ?{ $_.DisplayName -match 'ExplorerPatcher|StartAllBack|StartIsBack|Start11|Fences|DisplayFusion|Windhawk|WindowBlinds|Open-Shell|Classic Shell|TranslucentTB|RoundedTB|Actual Window|Dual Monitor|MultiMonitor|Rainmeter|Seelen|Nexus|ObjectDock|TaskbarX|Taskbar ?Tweaker|Stardock' } | %{ $_.DisplayName }) }
$o.tools=@($apps | Select-Object -Unique)
$o | ConvertTo-Json -Depth 4 -Compress
"""

_FW_GUID = re.compile(r"\{[0-9A-Za-z\-]+\}")
_ANSCHLUSS = {-2: "unbekannt", -1: "anderer", 0: "VGA", 4: "DVI", 5: "HDMI", 10: "DisplayPort", 11: "DisplayPort (eingebaut)", 13: "eingebaut (Laptop)",
             14: "UDI", 15: "eingebaut", 16: "USB-C/Thunderbolt", 2147483648: "eingebaut (Laptop)"}


def _bcd_blocks(txt: str) -> list[dict]:
    """bcdedit-Ausgabe (deutsch oder englisch) in Blöcke {kopf, feld: [werte]}."""
    out = []
    for b in re.split(r"\r?\n[ \t]*\r?\n", str(txt or "")):
        lines = [ln.rstrip() for ln in b.splitlines() if ln.strip() and not re.fullmatch(r"\s*-{3,}\s*", ln)]
        if not lines:
            continue
        e: dict = {"kopf": lines[0].strip()}
        cur = ""
        for ln in lines[1:]:
            m = re.match(r"^(\S+)\s+(\S.*)$", ln)
            if m and not ln.startswith((" ", "\t")):
                cur = m.group(1).lower()
                e.setdefault(cur, []).append(m.group(2).strip())
            elif cur:
                e[cur].append(ln.strip())
        out.append(e)
    return out


def _bcd_get(e: dict, *keys) -> list:
    for k in keys:
        if k in e:
            return e[k]
    return []


def bcd_firmware(txt: str) -> list[dict]:
    """Startreihenfolge des UEFI aus „bcdedit /enum firmware“: [{id, name, windows}] in Reihenfolge."""
    bl = _bcd_blocks(txt)
    ident = ("identifier", "bezeichner", "kennung")
    desc = {}
    for e in bl:
        ids = _bcd_get(e, *ident)
        if ids:
            desc[ids[0].split()[0]] = (_bcd_get(e, "description", "beschreibung") or ["?"])[0]
    mgr = next((e for e in bl if "{fwbootmgr}" in " ".join(_bcd_get(e, *ident))), None)
    order = []
    for v in _bcd_get(mgr or {}, "displayorder", "anzeigereihenfolge"):
        order += _FW_GUID.findall(v)
    res = []
    for g in order:
        n = desc.get(g, "?")
        res.append({"id": g, "name": n, "windows": g == "{bootmgr}" or "windows boot manager" in n.lower()})
    return res


def _re_status(txt: str) -> str:
    """WinRE-Zustand aus „reagentc /info“: an/aus/?"""
    m = re.search(r"RE[\s-]*(?:status|Status)[^:\r\n]*:\s*(\S+)", str(txt or ""), re.I)
    if not m:
        return "?"
    v = m.group(1).lower()
    return "an" if v.startswith(("enabled", "aktiv")) else "aus" if v.startswith(("disabled", "deaktiv")) else "?"


def _uhr_sprung(uhr: list) -> list[dict]:
    """Zeit beim Start um mehr als 1 Tag falsch -> BIOS-Uhr (CMOS-Batterie) verliert Stand."""
    out = []
    for u in _lst(uhr):
        a, n = _date(u.get("alt")), _date(u.get("neu"))
        if a and n and abs((n - a).total_seconds()) > 86400:
            out.append({"t": u.get("t"), "alt": a, "neu": n})
    return out


def _start_point(b: dict, adm: dict | None) -> dict:
    """Prüfpunkt „Windows-Start“: warum der PC im UEFI-Startmenü landet."""
    fw = bcd_firmware((adm or {}).get("fw", "")) if adm and adm.get("fw") else []
    re_st = _re_status((adm or {}).get("re", "")) if adm else "?"
    kp = _lst(b.get("kp41"))
    e6008 = _lst(b.get("e6008"))
    uhr = _uhr_sprung(b.get("uhr"))
    esp = _lst(b.get("esp"))
    dsk = _lst(b.get("dsk"))
    esp_disks = sorted({int(e.get("disk") or 0) for e in esp})
    usb = [x for x in dsk if str(x.get("bus")).upper() in ("USB", "SD", "MMC") and not x.get("boot")]
    fast = int(b.get("fast") or 0) == 1
    bt = _lst(b.get("bt"))
    hybrid = sum(1 for x in bt if int(x.get("typ") or 0) == 1)
    bp = [int(x.get("ms") or 0) for x in _lst(b.get("bp")) if x.get("ms")]
    win_fw = [x for x in fw if x["windows"]]
    first_ok = bool(fw) and fw[0]["windows"]
    gruende, det = [], []
    if fw:
        det.append("Startreihenfolge im UEFI: " + " → ".join(f"{i + 1}. {x['name']}" for i, x in enumerate(fw[:8])))
        if not first_ok:
            gruende.append(f"„Windows Boot Manager“ steht nicht an erster Stelle (zuerst kommt „{fw[0]['name']}“). Dann bleibt der PC im Startmenü oder versucht andere Geräte.")
        if len(win_fw) > 1:
            gruende.append(f"Es gibt {len(win_fw)} Einträge „Windows Boot Manager“ (z. B. von einer alten Platte). Das UEFI nimmt manchmal den falschen.")
        if not win_fw:
            gruende.append("Im UEFI fehlt der Eintrag „Windows Boot Manager“. Windows startet dann nur, wenn du es von Hand auswählst.")
    else:
        det.append("UEFI-Startreihenfolge: braucht Administrator-Rechte (Admin-Helfer einrichten, dann neu prüfen).")
    if uhr:
        u = uhr[0]
        gruende.append(f"Die PC-Uhr stand beim Start {len(uhr)}× falsch (z. B. {u['alt'].strftime('%d.%m.%Y %H:%M')} statt {u['neu'].strftime('%d.%m.%Y %H:%M')}). "
                       "Das ist das typische Zeichen für eine leere BIOS-Batterie (CR2032): Das BIOS vergisst dann auch die Startreihenfolge.")
    if len(esp_disks) > 1:
        names = {int(x.get("nr") or 0): x.get("name") for x in dsk}
        gruende.append("Mehrere Laufwerke haben eine eigene EFI-Startpartition (" + ", ".join(f"Laufwerk {n}: {names.get(n) or '?'}" for n in esp_disks)
                       + "). Das UEFI kann von der falschen starten.")
    if usb:
        gruende.append("Beim Start stecken USB-/Speicherkarten-Laufwerke (" + ", ".join(str(x.get("name")) for x in usb[:3]) + "). Manche BIOS bleiben daran hängen.")
    if len(kp) + len(e6008):
        gruende.append(f"{len(kp)}× „PC war plötzlich aus“ und {len(e6008)}× „unerwartet heruntergefahren“ in 30 Tagen. "
                       "Nach so einem Aus geht der PC oft ins Start-/Reparaturmenü.")
        det += [f"Plötzlich aus: {_de(_date(x.get('t')))}" + (f" (Bluescreen-Code {int(x['bc']):#x})" if int(x.get("bc") or 0) else " (kein Bluescreen: Strom/Netzteil/Ausschalten)")
                for x in kp[:6]]
    if re_st == "aus":
        gruende.append("Die Windows-Wiederherstellung (WinRE) ist aus. Bei einem Startproblem kann Windows sich dann nicht selbst reparieren.")
    if fast:
        det.append("Windows-Schnellstart ist an" + (f" ({hybrid} von {len(bt)} Starts in 30 Tagen waren Schnellstarts)" if bt else "")
                   + ". Er lässt das System halb im Ruhezustand: das verträgt sich oft schlecht mit BIOS-Änderungen, Dual-Boot und USB-Geräten.")
    if bp:
        det.append(f"Startdauer zuletzt: {bp[0] / 1000:.0f} s" + (f" (Schnitt {sum(bp) / len(bp) / 1000:.0f} s)" if len(bp) > 1 else ""))
    det.append(f"EFI-Startpartitionen: {len(esp)} auf {len(esp_disks)} Laufwerk(en)")
    if re_st != "?":
        det.append(f"Windows-Wiederherstellung (WinRE): {re_st}")
    schwer = bool(uhr) or (fw and (not first_ok or not win_fw)) or len(kp) >= 3
    st = "fehler" if schwer else "warn" if gruende else "info" if not fw or fast else "ok"
    fx = []
    if fw and (not first_ok or len(win_fw) > 1):
        fx.append(F("first", "Windows Boot Manager an die erste Stelle", "mittel",
                    "Setzt im UEFI den Windows Boot Manager auf Platz 1 der Startreihenfolge (bcdedit /set {fwbootmgr} displayorder {bootmgr} /addfirst).",
                    "Andere Starteinträge (USB, Linux, Netzwerk) rutschen nach hinten. Manche BIOS setzen die Reihenfolge beim nächsten Start selbst zurück, dann hilft nur die Einstellung im BIOS-Setup.",
                    "Die Startkonfiguration wird vorher komplett gesichert (Reiter Sicherungen, zurückholen).", admin=True))
    if fw and not win_fw or uhr or kp or re_st == "aus":
        fx.append(F("bcdboot", "Windows-Startdateien neu schreiben", "mittel",
                    "Schreibt die Startdateien von Windows neu in die EFI-Startpartition und trägt den Windows Boot Manager wieder ins UEFI ein (bcdboot).",
                    "Eigene Einträge im Windows-Startmenü (z. B. ein zweites Windows) können verschwinden. Bricht der Vorgang ab, startet Windows evtl. erst nach einer Starthilfe vom USB-Stick.",
                    "Die Startkonfiguration wird vorher komplett gesichert (Reiter Sicherungen, zurückholen).", admin=True, manuell=True))
    if fast:
        fx.append(F("fast", "Schnellstart ausschalten", "gering",
                    "Schaltet den Windows-Schnellstart aus: Beim Herunterfahren wird Windows dann ganz beendet und startet jedes Mal frisch.",
                    "Der Start dauert ein paar Sekunden länger. Ruhezustand und Energiesparen funktionieren weiter.",
                    "Die Einstellung wird vorher gesichert (Reiter Sicherungen, rückgängig).", admin=True))
    if re_st == "aus":
        fx.append(F("reon", "Windows-Wiederherstellung einschalten", "gering", "Schaltet die Windows-Wiederherstellungsumgebung wieder ein (reagentc /enable).",
                    "Keins. Klappt es nicht, fehlt die Datei Winre.wim: dann hilft ein Windows-Update oder ein Installations-USB-Stick.", "", admin=True))
    if uhr:
        fx.append(F("zeit", "Uhrzeit jetzt abgleichen", "gering", "Gleicht die PC-Uhr sofort mit dem Internet ab. Das behebt nicht die Ursache (Batterie), sondern nur die falsche Zeit.",
                    "Keins.", "", admin=True, dauer="10–60 Sekunden"))
    if kp:
        fx.append(F("memtest", "Speichertest beim nächsten Neustart", "mittel", "Plant die Windows-Speicherdiagnose: defekter RAM ist eine häufige Ursache für plötzliches Aus.",
                    "Offene Programme werden geschlossen, Ungespeichertes geht verloren. Der Test dauert 15–30 Minuten.", "", admin=True, neustart=True, dauer="15–30 Minuten"))
    if not fw:
        fx.append(F("lesen", "UEFI-Startreihenfolge auslesen", "gering", "Liest die Starteinträge des UEFI aus (bcdedit /enum firmware, nur lesen).",
                    "Keins (nur lesen). Windows fragt evtl. einmal nach Administrator-Rechten.", "", admin=True))
    fx.append(F("uefi", "Neustart ins BIOS-Setup", "mittel", "Startet den PC direkt ins UEFI/BIOS-Setup. Dort unter „Boot“ den Windows Boot Manager auf Platz 1 setzen und speichern (F10).",
                "Offene Programme werden geschlossen, Ungespeichertes geht verloren. Falsch gesetzte BIOS-Werte können den Start verhindern.", "", admin=True, neustart=True))
    # Was Sven selbst tun muss: deutlich als „Du musst selbst …“ mit Schritten, Ort und Bild (Sven 19.12.)
    brd = str(b.get("board") or "").strip()
    if uhr:
        fx.append(_selbst_batterie(brd, bool(b.get("lap"))))
    if kp and not any(int(x.get("bc") or 0) for x in kp):
        fx.append(_selbst_strom())
    rat = []
    if uhr:
        rat.append("BIOS-Batterie (CR2032 auf dem Mainboard) tauschen, danach im BIOS Uhrzeit und Startreihenfolge neu setzen. Anleitung unten bei „Du musst selbst“.")
    if usb:
        rat.append("USB-Sticks und Speicherkarten vor dem Start abziehen.")
    if kp and not any(int(x.get("bc") or 0) for x in kp):
        rat.append("Plötzliches Aus ohne Bluescreen: Netzteil, Steckdosenleiste und Stromkabel prüfen.")
    if len(esp_disks) > 1:
        rat.append("Alte Platte mit eigener Startpartition testweise abklemmen oder im BIOS ganz nach hinten setzen.")
    return P("start", "firmware", "Windows-Start (UEFI-Startmenü)", st,
             (f"{len(gruende)} mögliche Ursache(n) gefunden" if gruende else "Keine Ursache gefunden") + (" · Startreihenfolge ok" if first_ok and len(win_fw) == 1 else ""),
             " ".join(gruende) if gruende else ("Bleibt der PC trotzdem im Startmenü hängen: im BIOS-Setup den Windows Boot Manager auf Platz 1 setzen und Schnellstart ausschalten."
                                                if fw else "Für die volle Prüfung braucht Jarvis die UEFI-Startreihenfolge (Administrator-Rechte)."),
             det, fx, " ".join(rat))


def _shell_point(b: dict) -> dict:
    """Prüfpunkt „Taskleiste und Desktop-Symbole“: warum sie sich verschieben."""
    mons = [m for m in _lst(b.get("mon")) if m.get("aktiv") is not False]
    conn = {str(c.get("inst")): int(c.get("tech") or -2) for c in _lst(b.get("conn"))}
    scr = _lst(b.get("scr"))
    gpu = _lst(b.get("gpu"))
    tdr = _lst(b.get("tdr"))
    gerr = _lst(b.get("gpuerr"))
    exp = _lst(b.get("exp"))
    tools = [str(t) for t in _lst(b.get("tools")) if t]
    ffl = int(b.get("ffl") or 0)
    auto = bool(ffl & 0x1)
    dpis = {int(x) for x in _lst(b.get("dpi")) if x is not None}
    dp = [m for m in mons if conn.get(str(m.get("inst"))) in (10, 11, 16)]
    n = max(len(mons), len(scr))
    alt_gpu = [g for g in gpu if (_date(g.get("datum")) or _dt.datetime.now()) < _dt.datetime.now() - _dt.timedelta(days=365 * 2)]
    gruende, det = [], []
    if n > 1:
        gruende.append(f"{n} Bildschirme angeschlossen" + (f", davon {len(dp)} über DisplayPort/USB-C" if dp else "") + ". "
                       "Schaltet sich ein Bildschirm ab (Energiesparen, Umschalten, langsames Aufwachen), meldet Windows ihn kurz ab und schiebt Symbole und Taskleiste auf den anderen. Das ist die häufigste Ursache.")
    if tdr or gerr:
        gruende.append(f"Der Grafiktreiber ist in 30 Tagen {len(tdr) + len(gerr)}× abgestürzt oder hat sich neu gestartet. Dabei ordnet Windows den Desktop neu an.")
    if exp:
        mods = sorted({x.get("mod") for x in exp if x.get("mod")})
        gruende.append(f"Der Windows-Explorer (Taskleiste + Desktop) ist in 30 Tagen {len(exp)}× abgestürzt oder hing" + (f" (Auslöser: {', '.join(mods[:3])})" if mods else "")
                       + ". Nach einem Neustart des Explorers liegen die Symbole oft anders.")
    if tools:
        gruende.append("Diese Programme verändern Taskleiste/Desktop: " + ", ".join(tools[:5]) + ". Nach Windows-Updates passen sie oft nicht mehr zusammen.")
    if auto:
        gruende.append("„Symbole automatisch anordnen“ ist an: Windows sortiert die Desktop-Symbole dann selbst um.")
    if len(dpis) > 1:
        gruende.append("Die Bildschirme haben unterschiedliche Skalierung. Wechselt der Hauptbildschirm, springen die Symbole.")
    for i, s in enumerate(scr[:4]):
        det.append(f"Bildschirm {i + 1}: {s.get('w')}×{s.get('h')} bei ({s.get('x')}, {s.get('y')})" + (" · Hauptbildschirm" if s.get("prim") else ""))
    for m in mons[:4]:
        det.append(f"Monitor {m.get('name') or '?'}: Anschluss {_ANSCHLUSS.get(conn.get(str(m.get('inst')), -2), 'anderer')}")
    for g in gpu[:2]:
        det.append(f"Grafik: {g.get('name')} · Treiber {g.get('ver')} vom {_de(_date(g.get('datum')))}" + (" (älter als 2 Jahre)" if g in alt_gpu else ""))
    det += [f"Grafiktreiber-Neustart: {_de(_date(x.get('t')))}" for x in tdr[:4]]
    det += [f"Explorer {'abgestürzt' if int(x.get('id') or 0) == 1000 else 'hing'}: {_de(_date(x.get('t')))}" + (f" ({x.get('mod')})" if x.get("mod") else "") for x in exp[:4]]
    det.append(f"Taskleiste auf allen Bildschirmen: {'an' if int(b.get('mm') or 0) else 'aus'} · Automatisch anordnen: {'an' if auto else 'aus'}")
    sich = [x for x in backups() if x.get("art") == "desktop"]
    if sich:
        det.append(f"Letzte gesicherte Anordnung: {sich[0]['wann_text']}")
    st = "warn" if tdr or gerr or exp or (n > 1 and auto) else "info" if gruende else "ok"
    fx = [F("save", "Anordnung jetzt sichern", "gering",
            "Merkt sich die aktuelle Lage der Desktop-Symbole und der Taskleiste (Position, angeheftete Programme). Danach lässt sie sich mit einem Klick zurückholen.",
            "Die Taskleiste verschwindet dafür 1–2 Sekunden (Explorer wird sauber neu gestartet). Offene Explorer-Ordnerfenster schließen sich.", "", manuell=True)]
    if sich:
        fx.append(F("load", f"Gesicherte Anordnung zurückholen ({sich[0]['wann_text']})", "gering",
                    "Stellt Desktop-Symbole und Taskleiste so wieder her, wie sie beim Sichern waren.",
                    "Die Taskleiste verschwindet kurz, offene Explorer-Ordnerfenster schließen sich. Symbole, die es beim Sichern noch nicht gab, landen am Rand.",
                    "Die Anordnung von jetzt wird vorher ebenfalls gesichert.", bid=sich[0]["id"], manuell=True))
    if auto:
        fx.append(F("auto", "„Automatisch anordnen“ ausschalten", "gering", "Schaltet das automatische Anordnen der Desktop-Symbole aus, sie bleiben dann, wo du sie hinlegst.",
                    "Die Taskleiste verschwindet kurz (Explorer-Neustart).", "Die Anordnung wird vorher gesichert (rückgängig unter „Sicherungen“).", manuell=True))
    fx.append(F("explorer", "Explorer neu starten", "gering", "Startet Taskleiste und Desktop neu (hilft, wenn die Taskleiste hängt oder falsch sitzt).",
                "Offene Explorer-Ordnerfenster schließen sich. Programme laufen weiter.", "", manuell=True))
    if tdr or gerr or alt_gpu:
        fx.append(F("gpu", "Grafiktreiber über Windows Update aktualisieren", "mittel", "Sucht über Windows Update nach neueren Treibern (auch Grafik) und installiert sie.",
                    "Ein neuer Treiber kann sich anders verhalten, der Bildschirm wird beim Einspielen kurz schwarz.",
                    "Jarvis legt vorher einen Wiederherstellungspunkt an. Im Geräte-Manager lässt sich der Treiber zurücksetzen.", admin=True, dauer="5–20 Minuten"))
    if exp:
        fx.append(F("sfc", "Systemdateien prüfen und reparieren", "mittel", "Startet DISM und sfc: ersetzt beschädigte Windows-Dateien, die Explorer-Abstürze machen können.",
                    "Selten werden absichtlich angepasste Systemdateien zurückgesetzt.", "Jarvis legt vorher einen Wiederherstellungspunkt an.", admin=True, dauer="10–25 Minuten"))
    fx.append(F("display", "Anzeige-Einstellungen öffnen", "gering", "Öffnet am PC Einstellungen › Anzeige (Hauptbildschirm, Anordnung, Skalierung).", "Keins.", "", manuell=True))
    rat = []
    if n > 1:
        rat.append("Im Menü des Monitors „DP Deep Sleep“/„Auto-Standby“/„Energiesparen“ ausschalten oder testweise HDMI statt DisplayPort nehmen.")
    if tools:
        rat.append(f"{tools[0]} testweise beenden oder aktualisieren.")
    rat.append("Wenn alles richtig liegt: „Anordnung jetzt sichern“, dann lässt sie sich nach dem nächsten Verschieben zurückholen.")
    return P("shell", "system", "Taskleiste und Desktop-Symbole", st,
             (f"{len(gruende)} mögliche Ursache(n)" if gruende else "Keine Ursache gefunden") + f" · {n} Bildschirm(e)" + (f" · {len(exp)}× Explorer-Absturz" if exp else ""),
             " ".join(gruende), det, fx, " ".join(rat))


_SHELL_KEYS = [r"HKCU\Software\Microsoft\Windows\Shell\Bags\1\Desktop", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Taskband",
               r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StuckRects3", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\MMStuckRects3"]


def _explorer_running() -> bool:
    code, out = _run(["tasklist", "/fi", "imagename eq explorer.exe", "/nh"], 15)
    return "explorer.exe" in out.lower()


def _explorer_stop(sauber: bool) -> None:
    """Explorer beenden. sauber=True: wie „Explorer beenden“ im Taskleisten-Menü, dann speichert er die Symbol-Lage vorher."""
    if sauber:
        try:
            import ctypes  # noqa: PLC0415
            u = ctypes.windll.user32
            h = u.FindWindowW("Shell_TrayWnd", None)
            if h:
                u.PostMessageW(h, 0x5B4, 0, 0)
            for _ in range(40):
                time.sleep(0.2)
                if not _explorer_running():
                    break
        except Exception:  # noqa: BLE001
            pass
    if _explorer_running():
        _run(["taskkill", "/f", "/im", "explorer.exe"], 20)
        time.sleep(0.5)


def _explorer_start() -> None:
    if not _explorer_running():
        subprocess.Popen([os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")])  # noqa: S603
        time.sleep(1.5)


def _shell_save(name: str = "Anordnung Desktop-Symbole + Taskleiste") -> str:
    bid = _backup_new(name, "desktop", {"keys": _SHELL_KEYS})
    _explorer_stop(True)
    try:
        n = sum(1 for i, k in enumerate(_SHELL_KEYS, 1) if _reg_export(k, BACKUP_DIR / bid, i))
    finally:
        _explorer_start()
    if not n:
        shutil.rmtree(BACKUP_DIR / bid, ignore_errors=True)
        raise RuntimeError("Die Anordnung ließ sich nicht sichern (Registry-Export ging nicht).")
    return bid


def _shell_restore(bid: str) -> dict:
    d = BACKUP_DIR / bid
    files = sorted(d.glob("reg*.reg"))
    if not files:
        return {"fehler": "In der Sicherung ist keine Anordnung."}
    _explorer_stop(False)  # nicht sauber: sonst schreibt der Explorer die falsche Lage über die Sicherung
    bad = []
    try:
        for f in files:
            code, out = _run(["reg", "import", str(f)], 30)
            if code:
                bad.append(out[:160])
    finally:
        _explorer_start()
    return {"fehler": "Teilweise nicht zurückgeholt: " + "; ".join(bad)} if bad else {"ok": True}


def _bcd_backup(name: str) -> str:
    bid = _backup_new(name, "bcd", {})
    r = _need(admin_call("bcd_export", {"datei": str(BACKUP_DIR / bid / "start.bcd")}, 120))
    if not r.get("ok"):
        shutil.rmtree(BACKUP_DIR / bid, ignore_errors=True)
        raise RuntimeError("Startkonfiguration ließ sich nicht sichern, darum ändert Jarvis nichts: " + str(r.get("meldung") or ""))
    return bid


def _arg_backup_file(a, suffix: str) -> Path:
    f = Path(str(a.get("datei", ""))).resolve()
    if BACKUP_DIR.resolve() not in f.parents or f.suffix != suffix:
        raise ValueError("Nur Jarvis-Sicherungen")
    return f


def _adm_boot_info(a):
    _, fw = _run(["bcdedit", "/enum", "firmware"], 30)
    _, re_ = _run(["reagentc", "/info"], 60)
    return {"ok": True, "fw": fw[-15000:], "re": re_[-3000:]}


def _adm_bcd_export(a):
    f = _arg_backup_file(a, ".bcd")
    f.parent.mkdir(parents=True, exist_ok=True)
    code, out = _run(["bcdedit", "/export", str(f)], 60)
    return {"ok": code == 0 and f.exists(), "meldung": out[-200:]}


def _adm_bcd_import(a):
    f = _arg_backup_file(a, ".bcd")
    code, out = _run(["bcdedit", "/import", str(f)], 60)
    return {"ok": code == 0, "meldung": "Startkonfiguration zurückgeholt." if code == 0 else out[-200:]}


def _adm_boot_first(a):
    code, out = _run(["bcdedit", "/set", "{fwbootmgr}", "displayorder", "{bootmgr}", "/addfirst"], 60)
    return {"ok": code == 0, "meldung": "Windows Boot Manager steht jetzt an erster Stelle." if code == 0 else "Ging nicht: " + out[-200:]}


_BCDBOOT_OK = re.compile(r"erfolgreich|successfully", re.I)


def _bcdboot_cmds(win: str, letter: str) -> list[list[str]]:
    """Richtige bcdboot-Aufrufe (Sven 19.12.: „/f UEFI“ ohne „/s“ ist ungültig, bcdboot zeigte nur seine Hilfe).
    1. ohne Angaben: Windows nimmt die aktive EFI-Startpartition selbst. 2. EFI-Partition kurz als Laufwerk einbinden und gezielt schreiben."""
    return [["bcdboot", win], ["bcdboot", win, "/s", f"{letter}:", "/f", "UEFI"]]


def _adm_bcdboot(a):
    win = os.environ.get("SystemRoot", r"C:\Windows")
    letter = next((c for c in "SRQPOTUVWXYZ" if not Path(f"{c}:\\").exists()), "S")
    c1, a1 = _bcdboot_cmds(win, letter)
    code, out = _run(c1, 300)
    if code == 0 or _BCDBOOT_OK.search(out):
        return {"ok": True, "meldung": "Windows-Startdateien sind neu geschrieben. Beim nächsten Start sollte direkt Windows kommen."}
    first = out
    mc, mo = _run(["mountvol", f"{letter}:", "/s"], 60)
    try:
        code, out = _run(a1, 300) if mc == 0 else (1, mo)
    finally:
        if mc == 0:
            _run(["mountvol", f"{letter}:", "/d"], 60)
    if code == 0 or _BCDBOOT_OK.search(out):
        return {"ok": True, "meldung": "Windows-Startdateien sind neu in die EFI-Startpartition geschrieben. Beim nächsten Start sollte direkt Windows kommen."}
    msg = next((ln.strip() for ln in (out + "\n" + first).splitlines() if re.search(r"fehler|failure|failed|zugriff|denied|nicht", ln, re.I)), "") or out.strip()[:160]
    return {"ok": False, "meldung": "Startdateien ließen sich nicht schreiben: " + msg}


def _adm_fast_off(a):
    code, out = _run(["reg", "add", r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power", "/v", "HiberbootEnabled", "/t", "REG_DWORD", "/d", "0", "/f"], 30)
    return {"ok": code == 0, "meldung": "Schnellstart ist aus." if code == 0 else out[-200:]}


def _adm_re_on(a):
    code, out = _run(["reagentc", "/enable"], 300)
    return {"ok": code == 0, "meldung": "Windows-Wiederherstellung ist an." if code == 0 else "reagentc meldet: " + out[-200:]}


def _adm_zeit(a):
    _, start = _run(["net", "start", "w32time"], 30)
    if "1058" in start:
        return {"fehler": "Der Windows-Zeitdienst ist ausgeschaltet. Bitte in den Windows-Einstellungen unter „Datum und Uhrzeit“ die Uhrzeit automatisch festlegen lassen und „Jetzt synchronisieren“ klicken."}
    code, out = _run(["w32tm", "/resync", "/force"], 60)
    if code == 124:
        return {"fehler": "Der Zeitserver hat nicht geantwortet. Bitte die Internet-Verbindung prüfen und noch einmal versuchen."}
    return {"ok": True, "meldung": "Uhrzeit abgeglichen."} if code == 0 else {"fehler": "Abgleich ging nicht: " + out[-200:]}


def _boot_admin_info(admin: bool) -> dict | None:
    """UEFI-Startreihenfolge nur lesen, wenn das ohne Windows-Abfrage geht (Admin oder fertiger Admin-Helfer)."""
    try:
        if admin:
            return _adm_boot_info({})
        st = admin_status()
        if st.get("helfer") and st.get("aktuell"):
            r = admin_call("boot_info", {}, 90)
            return r if r.get("ok") else None
    except Exception:  # noqa: BLE001
        return None
    return None


def _do_start_shell(key: str, pt: dict, fx: dict, opts: dict, raw: dict) -> dict | None:
    """Aktionen der Punkte „start“ und „shell“. None = nicht zuständig."""
    if key == "start.lesen":
        r = _need(admin_call("boot_info", {}, 120))
        p = _start_point(raw.get("sb") or {}, r)
        return {"ok": True, "meldung": "UEFI-Startreihenfolge gelesen.", "punkt": p, "details": p.get("details")}
    if key == "start.first":
        bid = _bcd_backup("Startkonfiguration vor „Windows Boot Manager zuerst“")
        r = _need(admin_call("boot_first", {}))
        return {**r, "meldung": r.get("meldung", "") + f" Sicherung: „Sicherungen“ ({bid})."}
    if key == "start.bcdboot":
        bid = _bcd_backup("Startkonfiguration vor „Startdateien neu schreiben“")
        rp = _restore_point("Startdateien neu schreiben")
        r = _need(admin_call("bcdboot", {}))
        return {**r, "meldung": r.get("meldung", "") + rp + f" Sicherung: „Sicherungen“ ({bid})."}
    if key == "start.fast":
        k = r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power"
        bid = _backup_new("Schnellstart ausgeschaltet", "registry", {"key": k})
        _reg_export(k, BACKUP_DIR / bid, 1)
        return _need(admin_call("fast_off", {}))
    if key == "start.reon":
        return _need(admin_call("re_on", {}))
    if key == "start.zeit":
        return _need(admin_call("zeit", {}, 300))
    if key == "start.memtest":
        return {**_memtest_planen(), "neustart": True}
    if key == "start.uefi":
        return {**_need(admin_call("uefi", {})), "neustart": True, "_rebooting": True}
    if key == "shell.save":
        _shell_save()
        return {"ok": True, "meldung": "Anordnung gesichert. Verschiebt sich etwas, holt „Gesicherte Anordnung zurückholen“ sie zurück (auch per Sprache)."}
    if key == "shell.load":
        bid = str(fx.get("bid") or "")
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", bid):
            raise RuntimeError("Keine gesicherte Anordnung. Bitte neu prüfen.")
        _shell_save("Anordnung vor dem Zurückholen")
        r = _shell_restore(bid)
        if r.get("fehler"):
            raise RuntimeError(r["fehler"])
        return {"ok": True, "meldung": "Desktop-Symbole und Taskleiste sind zurückgeholt."}
    if key == "shell.auto":
        _shell_save("Anordnung vor „Automatisch anordnen aus“")
        _explorer_stop(True)
        try:
            code, out = _ps(r"$k='HKCU:\Software\Microsoft\Windows\Shell\Bags\1\Desktop';$f=[int](Get-ItemProperty $k).FFlags;"
                            r"Set-ItemProperty $k -Name FFlags -Value ($f -band (-bnot 1)) -Type DWord -ErrorAction Stop", 30)
        finally:
            _explorer_start()
        if code:
            raise RuntimeError("Die Einstellung ließ sich nicht ändern.")
        return {"ok": True, "meldung": "„Automatisch anordnen“ ist aus. Die Symbole bleiben jetzt, wo du sie hinlegst."}
    if key == "shell.explorer":
        _explorer_stop(True)
        _explorer_start()
        return {"ok": True, "meldung": "Explorer neu gestartet."}
    if key == "shell.gpu":
        rp = _restore_point("Grafiktreiber-Update")
        r = _need(admin_call("wu_install", {"art": "treiber"}))
        return {**r, "meldung": r.get("meldung", "") + rp}
    if key == "shell.sfc":
        rp = _restore_point("Systemdateien reparieren")
        r = _need(admin_call("sfc", {}))
        return {**r, "meldung": r.get("meldung", "") + rp}
    if key == "shell.display":
        _open_local("ms-settings:display")
        return {"ok": True, "meldung": "Anzeige-Einstellungen am PC geöffnet."}
    return None


# ====================================================================== Angeschlossene Geräte (Sven 19.12.)
# „Angeschlossene Geräte jeglicher Art diagnostizieren, was los ist“: USB, Bluetooth, Drucker, Audio, Kamera, Monitor,
# Tastatur/Maus, Controller, Sticks/Platten, Handys, COM-Ports (ESP) … Liste im Punkt „geraete“, je Gerät „untersuchen“
# (nur lesen) und danach passende Aktionen. Per Sprache: „Was ist mit meinem Drucker los?“ (handle aktion=geraet).
_DEV_KLASSEN = ("Bluetooth", "Printer", "Camera", "Image", "Monitor", "AudioEndpoint", "Media", "Keyboard", "Mouse", "DiskDrive", "WPD",
                "Ports", "Net", "XnaComposite", "XboxComposite", "Biometric", "SmartCardReader", "USBDevice", "HIDClass", "USB", "SoftwareDevice",
                "Sensor", "Modem", "Volume", "CDROM", "Battery", "Extension")
_DEV_ART = {"Bluetooth": "Bluetooth", "Printer": "Drucker", "Camera": "Kamera", "Image": "Kamera/Scanner", "Monitor": "Bildschirm",
            "AudioEndpoint": "Audio", "Media": "Audio", "Keyboard": "Tastatur", "Mouse": "Maus", "DiskDrive": "Laufwerk", "WPD": "Handy/Speicher",
            "Ports": "COM-Port", "Net": "Netzwerk", "XnaComposite": "Controller", "XboxComposite": "Controller", "Biometric": "Fingerabdruck",
            "SmartCardReader": "Kartenleser", "USBDevice": "USB-Gerät", "HIDClass": "Eingabegerät", "USB": "USB-Gerät", "Sensor": "Sensor",
            "Modem": "Modem", "CDROM": "Laufwerk"}
# Innere/abstrakte Einträge, die kein „angeschlossenes Gerät“ sind
_DEV_SKIP = re.compile(r"root ?hub|stammhub|host ?controller|hostcontroller|generic (usb )?hub|usb-hub \(generisch\)|^usb-verbundgerät$|composite device|"
                       r"enumerator|enumerat|microsoft bluetooth (le )?enumerator|bluetooth device \(rfcomm|bluetooth device \(personal|"
                       r"wan miniport|wi-?fi direct|microsoft kernel debug|teredo|isatap|6to4|virtual|virtuell|hyper-v|loopback|"
                       r"hid-konforme[s]? (system|consumer|herstellerdefiniert|vendor)|hid-compliant (system|consumer|vendor)|"
                       r"^hid-konformes gerät$|^hid-compliant device$|^usb-eingabegerät$|^usb input device$|"
                       r"volume manager|volumemanager|generic volume|^volume$|microsoft streaming|ms_|remote desktop|rdp|"
                       r"intel\(r\) (management|serial io)|amd (psp|smbus)|acpi|pci-|pci express|smbus|lpc controller", re.I)

_DEV_PS = r"""
$o=@()
$k=@(%KLASSEN%)
Get-PnpDevice -PresentOnly | ?{ ($k -contains "$($_.Class)") -or ($_.Status -eq 'Error') -or ("$($_.InstanceId)" -match '^(USB|USBSTOR|BTHENUM|BTHLE|BTHLEDEVICE|SWD\\PRINTENUM|DISPLAY|HID)\\') } | %{
 $o+=@{id="$($_.InstanceId)";name="$($_.FriendlyName)";klasse="$($_.Class)";status="$($_.Status)";problem=[int]$_.Problem;herst="$($_.Manufacturer)"} }
@($o) | ConvertTo-Json -Depth 3 -Compress
"""

_DEV1_PS = r"""
$id='%ID%'
$o=@{}
function D($x){ if($x){ try{ return ([datetime]$x).ToString('yyyy-MM-ddTHH:mm:ss') }catch{ return "$x" } } }
$d=Get-PnpDevice -InstanceId $id
if($d){ $o.dev=@{name="$($d.FriendlyName)";klasse="$($d.Class)";status="$($d.Status)";problem=[int]$d.Problem;present=$d.Present} }
$p=@{}
Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_DriverVersion,DEVPKEY_Device_DriverDate,DEVPKEY_Device_DriverProvider,DEVPKEY_Device_LastArrivalDate,DEVPKEY_Device_LastRemovalDate,DEVPKEY_Device_Parent,DEVPKEY_Device_BusReportedDeviceDesc,DEVPKEY_Device_LocationInfo,DEVPKEY_Device_Manufacturer,DEVPKEY_Device_DriverInfPath,DEVPKEY_Device_HardwareIds,DEVPKEY_Device_InstallDate,DEVPKEY_Device_ProblemStatus | %{
 $n=$_.KeyName -replace '^DEVPKEY_Device_',''; if($_.Data -is [datetime]){ $p[$n]=(D $_.Data) }elseif($_.Data -is [array]){ $p[$n]=@($_.Data | %{"$_"}) }else{ $p[$n]="$($_.Data)" } }
$o.prop=$p
if($p.Parent){ $pa=Get-PnpDevice -InstanceId $p.Parent; if($pa){ $o.parent=@{name="$($pa.FriendlyName)";id="$($pa.InstanceId)";status="$($pa.Status)"} } }
$s=(Get-Date).AddDays(-30)
$o.ev=@(Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Kernel-PnP/Configuration';StartTime=$s} -MaxEvents 1500 | ?{ "$($_.Message)".Contains($id) } | Select-Object -First 80 | %{@{t=(D $_.TimeCreated);id=$_.Id;lv=$_.Level;m=("$($_.Message)" -split "`n")[0].Trim()}})
$o.sys=@(Get-WinEvent -FilterHashtable @{LogName='System';Level=1,2,3;StartTime=$s} -MaxEvents 1500 | ?{ "$($_.Message)".Contains($id) } | Select-Object -First 20 | %{@{t=(D $_.TimeCreated);p=$_.ProviderName;id=$_.Id;m=("$($_.Message)" -split "`n")[0].Trim()}})
$o.strom=@(Get-CimInstance -Namespace root\wmi MSPower_DeviceEnable | ?{ "$($_.InstanceName)".ToUpper().StartsWith($id.ToUpper()) } | %{ [bool]$_.Enable })
if("$($o.dev.klasse)" -in 'Camera','Image'){ $o.kam=(Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam').Value }
if("$($o.dev.klasse)" -in 'AudioEndpoint','Media'){ $o.mik=(Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone').Value }
if("$($o.dev.klasse)" -eq 'Printer'){ $o.spool=(Get-Service Spooler).Status.ToString(); $o.jobs=@(Get-Printer | ?{ $_.Name -eq $o.dev.name } | %{ @(Get-PrintJob -PrinterName $_.Name | %{@{n=$_.DocumentName;st="$($_.JobStatus)"}}) }); $o.prn=@(Get-Printer | ?{ $_.Name -eq $o.dev.name } | %{@{st="$($_.PrinterStatus)";port=$_.PortName;offline=$_.WorkOffline}}) }
if("$($o.dev.klasse)" -eq 'Bluetooth' -or $id -match '^BTH'){ $o.bt=(Get-Service bthserv).Status.ToString() }
$o | ConvertTo-Json -Depth 5 -Compress
"""


def _dev_id_ok(dev: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9\\&_.\-{}#]{3,250}", dev or ""))


def geraete_liste() -> list[dict]:
    """Angeschlossene Geräte: [{id, name, art, klasse, status, problem}] (Windows: PnP, Linux: USB/Bluetooth aus /sys)."""
    out = []
    if IS_WIN:
        raw = _psj(_DEV_PS.replace("%KLASSEN%", ",".join(f"'{k}'" for k in _DEV_KLASSEN)), 60)
        seen = set()
        for x in _lst(raw):
            name = str(x.get("name") or "").strip()
            iid = str(x.get("id") or "")
            if not name or not _dev_id_ok(iid):
                continue
            prob = int(x.get("problem") or 0)
            if _DEV_SKIP.search(name) and not prob:
                continue
            if str(x.get("klasse")) == "Net" and not iid.upper().startswith(("PCI\\", "USB\\")):
                continue
            key = (name.lower(), x.get("klasse"))
            if key in seen and not prob:
                continue
            seen.add(key)
            out.append({"id": iid, "name": name, "klasse": str(x.get("klasse") or ""), "art": _DEV_ART.get(str(x.get("klasse")), "Gerät"),
                        "status": str(x.get("status") or ""), "problem": prob, "herst": str(x.get("herst") or "")})
    else:
        for p in sorted(Path("/sys/bus/usb/devices").glob("*")) if Path("/sys/bus/usb/devices").is_dir() else []:
            prod = _rd(str(p / "product"))
            if not prod or ":" in p.name or re.search(r"host controller|hub", prod, re.I):
                continue
            out.append({"id": p.name, "name": (_rd(str(p / "manufacturer")) + " " + prod).strip(), "klasse": "USB", "art": "USB-Gerät",
                        "status": "OK", "problem": 0, "vid": _rd(str(p / "idVendor")), "pid": _rd(str(p / "idProduct"))})
    out.sort(key=lambda g: (not g["problem"], g["art"], g["name"].lower()))
    return out[:80]


def _geraete_point(liste: list[dict]) -> dict:
    prob = [g for g in liste if g["problem"] or g["status"] not in ("OK", "")]
    arten: dict = {}
    for g in liste:
        arten[g["art"]] = arten.get(g["art"], 0) + 1
    fx = [F(f"pruef:{i}", f"„{g['name'][:38]}“ untersuchen", "gering",
            f"Untersucht {g['art']} „{g['name']}“: Zustand, Treiber, wie oft es sich getrennt hat, Fehler der letzten 30 Tage, Energiesparen. Danach zeigt Jarvis passende Aktionen.",
            "Keins (nur lesen).", "", manuell=True, dev=g["id"]) for i, g in enumerate(liste[:25])]
    if IS_WIN:
        fx.append(F("scan", "Nach neuen Geräten suchen", "gering", "Lässt Windows alle Anschlüsse neu abfragen (wie „Nach geänderter Hardware suchen“ im Geräte-Manager).",
                    "Keins. Geräte melden sich dabei evtl. kurz neu an.", "", admin=True, manuell=True))
        fx.append(F("devmgmt", "Geräte-Manager öffnen", "gering", "Öffnet den Geräte-Manager am PC.", "Keins.", "", manuell=True))
    return P("geraete", "hardware", "Angeschlossene Geräte", "warn" if prob else "ok" if liste else "info",
             (f"{len(liste)} Geräte" + (f" · {len(prob)} mit Problem: " + ", ".join(g["name"] for g in prob[:2]) if prob else "")) if liste else "Keine Geräte gefunden",
             "Tippe bei einem Gerät auf „untersuchen“ oder frag: „Was ist mit meinem Drucker los?“" if liste else "",
             [", ".join(f"{n}× {a}" for a, n in sorted(arten.items(), key=lambda x: -x[1]))]
             + [f"{g['art']}: {g['name']}" + (f" · Problem: {_PNP_CODES.get(g['problem'], 'Code %d' % g['problem'])}" if g["problem"] else "") for g in liste[:40]], fx)


def _geraet_befund(g: dict, d: dict) -> tuple[str, list[str], list[str], list[dict]]:
    """Wertet die Daten eines Geräts aus: (zustand, befunde, details, aktionen). Reine Funktion (testbar)."""
    dev = d.get("dev") or {}
    pr = d.get("prop") or {}
    kl = str(dev.get("klasse") or g.get("klasse") or "")
    name = g.get("name") or dev.get("name") or "Gerät"
    prob = int(dev.get("problem") or g.get("problem") or 0)
    ev = _lst(d.get("ev"))
    sysev = _lst(d.get("sys"))
    starts = [e for e in ev if int(e.get("id") or 0) in (400, 410)]
    fails = [e for e in ev if int(e.get("id") or 0) in (411, 412) or int(e.get("lv") or 4) <= 2]
    strom = _lst(d.get("strom"))
    usb = str(g.get("id", "")).upper().startswith(("USB\\", "USBSTOR\\", "HID\\")) or "USB" in str(pr.get("LocationInfo") or "").upper()
    bt = str(g.get("id", "")).upper().startswith(("BTH", "BTHENUM", "BTHLE")) or kl == "Bluetooth"
    befund, det = [], []
    if prob:
        befund.append(f"Windows meldet ein Problem: {_PNP_CODES.get(prob, 'Fehlercode %d' % prob)} (Code {prob}).")
    if str(dev.get("status")) not in ("OK", "") and not prob:
        befund.append(f"Zustand laut Windows: {dev.get('status')}.")
    if dev and dev.get("present") is False:
        befund.append("Das Gerät ist gerade nicht verbunden.")
    if len(starts) >= 6:
        befund.append(f"Es hat sich in 30 Tagen {len(starts)}× neu angemeldet. Das deutet auf Wackelkontakt, Kabel, zu wenig Strom am Anschluss oder Energiesparen hin.")
    if fails:
        befund.append(f"{len(fails)} Fehler beim Starten des Geräts in 30 Tagen (zuletzt: {fails[0].get('m', '')[:120]}).")
    if sysev:
        befund.append(f"{len(sysev)} Warnungen/Fehler im Systemprotokoll zu diesem Gerät (z. B. {sysev[0].get('p')} {sysev[0].get('id')}).")
    if usb and any(strom) and (len(starts) >= 3 or prob or fails):
        befund.append("Windows darf das Gerät zum Stromsparen abschalten. Bei Geräten, die sich trennen, ist das oft die Ursache.")
    pa = d.get("parent") or {}
    if pa.get("status") and pa.get("status") != "OK":
        befund.append(f"Der Anschluss davor („{pa.get('name')}“) hat selbst ein Problem.")
    dd = _date(pr.get("DriverDate"))
    if dd and dd < _dt.datetime.now() - _dt.timedelta(days=365 * 5):
        befund.append(f"Der Treiber ist alt ({_de(dd)}).")
    if kl in ("Camera", "Image") and str(d.get("kam") or "").lower() == "deny":
        befund.append("Der Kamera-Zugriff für Apps ist in den Windows-Datenschutz-Einstellungen gesperrt.")
    if kl in ("AudioEndpoint", "Media") and str(d.get("mik") or "").lower() == "deny":
        befund.append("Der Mikrofon-Zugriff für Apps ist in den Windows-Datenschutz-Einstellungen gesperrt.")
    if kl == "Printer":
        if str(d.get("spool") or "Running") != "Running":
            befund.append("Der Druckdienst (Druckwarteschlange) läuft nicht.")
        jobs = _lst(d.get("jobs"))
        if jobs:
            befund.append(f"{len(jobs)} Druckauftrag/-aufträge hängen in der Warteschlange (z. B. „{jobs[0].get('n')}“).")
        for p_ in _lst(d.get("prn")):
            if p_.get("offline"):
                befund.append("Der Drucker steht auf „offline verwenden“.")
            elif str(p_.get("st") or "Normal") not in ("Normal", "0", "Idle", "Printing"):
                befund.append(f"Druckerstatus: {p_.get('st')}.")
    if bt and str(d.get("bt") or "Running") != "Running":
        befund.append("Der Bluetooth-Dienst läuft nicht.")
    det.append(f"Art: {g.get('art') or kl} · Klasse: {kl} · Zustand: {dev.get('status') or g.get('status') or '?'}")
    if pr.get("BusReportedDeviceDesc") and pr.get("BusReportedDeviceDesc") != name:
        det.append(f"Meldet sich als: {pr['BusReportedDeviceDesc']}")
    if pr.get("Manufacturer"):
        det.append(f"Hersteller: {pr['Manufacturer']}")
    if pr.get("DriverVersion"):
        det.append(f"Treiber: {pr.get('DriverProvider') or '?'} {pr['DriverVersion']} vom {_de(dd)} ({pr.get('DriverInfPath') or '?'})")
    if pr.get("LocationInfo"):
        det.append(f"Anschluss: {pr['LocationInfo']}" + (f" über „{pa.get('name')}“" if pa.get("name") else ""))
    if pr.get("LastArrivalDate"):
        det.append(f"Zuletzt angeschlossen: {_de(_date(pr['LastArrivalDate']))} {(_date(pr['LastArrivalDate']) or _dt.datetime.now()).strftime('%H:%M')}")
    if pr.get("LastRemovalDate"):
        det.append(f"Zuletzt getrennt: {_de(_date(pr['LastRemovalDate']))} {(_date(pr['LastRemovalDate']) or _dt.datetime.now()).strftime('%H:%M')}")
    det.append(f"Anmeldungen in 30 Tagen: {len(starts)}" + (f" · Energiesparen darf abschalten: {'ja' if any(strom) else 'nein'}" if strom else ""))
    hw = _lst(pr.get("HardwareIds"))
    if hw:
        det.append(f"Hardware-ID: {hw[0]}")
    det += [f"Fehler {_de(_date(e.get('t')))}: {e.get('m', '')[:140]}" for e in fails[:3]]
    det += [f"Protokoll {_de(_date(e.get('t')))}: {e.get('p')} {e.get('id')}: {e.get('m', '')[:120]}" for e in sysev[:3]]
    zustand = "fehler" if prob or fails else "warn" if befund else "ok"
    fx = []
    if True:  # noqa: SIM108 - Grundaktionen gibt es für jedes Gerät
        fx.append(F("neustart", f"„{name[:30]}“ neu starten", "gering", "Startet das Gerät neu (deaktivieren und wieder aktivieren) und sucht nach Hardware-Änderungen.",
                    "Das Gerät ist für ein paar Sekunden weg (z. B. Maus/Tastatur reagieren kurz nicht, Ton bricht ab).", "", admin=True))
        if usb and any(strom):
            fx.append(F("strom", "Energiesparen für das Gerät ausschalten", "gering",
                        "Verbietet Windows, das Gerät zum Stromsparen abzuschalten (wie im Geräte-Manager unter Energieverwaltung).",
                        "Bei Laptops etwas mehr Stromverbrauch.", "Rückgängig im Geräte-Manager › Gerät › Energieverwaltung.", admin=True))
        fx.append(F("neu", "Treiber neu installieren", "mittel",
                    "Entfernt das Gerät samt Treiberzuordnung und lässt Windows es sofort neu erkennen und den Treiber neu einrichten.",
                    "Findet Windows keinen passenden Treiber, bleibt das Gerät ohne Treiber, bis du ihn vom Hersteller installierst. Eigene Einstellungen des Geräts können verloren gehen.",
                    "Der Treiber selbst bleibt im Windows-Treiberspeicher, es wird nichts gelöscht.", admin=True))
        fx.append(F("wu", "Treiber über Windows Update suchen", "mittel", "Sucht über Windows Update nach neueren Treibern und installiert sie.",
                    "Ein neuer Treiber kann sich anders verhalten.", "Jarvis legt vorher einen Wiederherstellungspunkt an. Im Geräte-Manager lässt sich der Treiber zurücksetzen.",
                    admin=True, dauer="5–20 Minuten"))
        fx.append(F("suche", "Treiber und Hilfe im Netz suchen", "gering", "Sucht nach dem passenden Treiber und bekannten Problemen zu genau diesem Gerät.", "Keins (nur suchen).", "",
                    suche=f"{name} {hw[0] if hw else ''} Treiber Windows 11 Problem".strip()))
    if kl == "Printer":
        fx.append(F("spool", "Druckwarteschlange leeren und Druckdienst neu starten", "mittel",
                    "Hält den Druckdienst an, legt hängende Druckaufträge in den Papierkorb und startet den Dienst neu.",
                    "Alle wartenden Druckaufträge (auch von anderen Druckern) werden abgebrochen und müssen neu gedruckt werden.", "Die Auftragsdateien landen im Papierkorb.", admin=True))
    if bt:
        fx.append(F("bt", "Bluetooth-Dienst neu starten", "gering", "Startet den Bluetooth-Unterstützungsdienst neu.",
                    "Alle Bluetooth-Geräte trennen sich kurz und verbinden sich danach neu.", "", admin=True))
    if kl in ("AudioEndpoint", "Media"):
        fx.append(F("audio", "Audiodienst neu starten", "gering", "Startet den Windows-Audiodienst neu (hilft bei fehlendem Ton oder Mikrofon).",
                    "Ton bricht für ein paar Sekunden ab.", "", admin=True))
    if kl in ("Camera", "Image"):
        fx.append(F("kam", "Kamera-Datenschutz öffnen", "gering", "Öffnet Einstellungen › Datenschutz › Kamera am PC, dort den Zugriff erlauben.", "Keins.", ""))
    if kl in ("AudioEndpoint", "Media"):
        fx.append(F("mik", "Mikrofon-Datenschutz öffnen", "gering", "Öffnet Einstellungen › Datenschutz › Mikrofon am PC.", "Keins.", ""))
    if kl == "Monitor":
        fx.append(F("anzeige", "Anzeige-Einstellungen öffnen", "gering", "Öffnet Einstellungen › Anzeige am PC.", "Keins.", ""))
    if bt:
        fx.append(F("btset", "Bluetooth-Einstellungen öffnen", "gering", "Öffnet Einstellungen › Bluetooth am PC (Gerät entfernen und neu koppeln).", "Keins.", ""))
    rat = []
    if len(starts) >= 6 and usb:
        rat.append("Anderes Kabel oder einen anderen USB-Anschluss direkt am PC (hinten) testen, keinen passiven Hub.")
    if bt and len(starts) >= 6:
        rat.append("Bluetooth-Gerät näher an den PC, USB-3-Geräte/Funk-Dongles in der Nähe stören Bluetooth.")
    if not befund:
        befund.append("Windows meldet keine Probleme mit diesem Gerät.")
    return zustand, befund, det + ([f"Tipp: {' '.join(rat)}"] if rat else []), fx


def geraet_pruefen(g: dict) -> dict:
    """Ein Gerät untersuchen (nur lesen)."""
    if IS_WIN:
        if not _dev_id_ok(g.get("id", "")):
            raise RuntimeError("Ungültige Geräte-ID")
        d = _psj(_DEV1_PS.replace("%ID%", g["id"].replace("'", "''")), 90) or {}
    else:
        base = Path("/sys/bus/usb/devices") / g.get("id", "")
        drv = sorted({os.path.basename(os.path.realpath(p)) for p in glob.glob(str(base) + "/*:*/driver")})
        ev = []
        for e in _journal(["-k", "--since", "-30d"], 20):
            m = str(e.get("MESSAGE") or "")
            if f"usb {g.get('id')}:" in m or f"usb {g.get('id')} " in m:
                try:
                    t = _dt.datetime.fromtimestamp(int(e.get("__REALTIME_TIMESTAMP") or 0) / 1e6).strftime("%Y-%m-%dT%H:%M:%S")
                except (TypeError, ValueError, OSError):
                    t = ""
                ev.append({"t": t, "m": m})
        d = {"dev": {"name": g.get("name"), "klasse": "USB", "status": "OK"}, "prop": {"DriverProvider": ", ".join(drv) or "kein Treiber", "DriverVersion": "-"},
             "ev": [{"id": 410, "t": e.get("t"), "m": e.get("m")} for e in ev if "new" in str(e.get("m")).lower()][:80],
             "sys": [{"p": "kernel", "id": "", "t": e.get("t"), "m": e.get("m")} for e in ev if re.search(r"error|fail|disconnect|reset", str(e.get("m")), re.I)][:20]}
    zustand, befund, det, fx = _geraet_befund(g, d)
    if not IS_WIN:
        fx = [f for f in fx if f["id"] in ("suche",)]
    return {"zustand": zustand, "befund": befund, "details": det, "fixes": fx, "geraet": g}


def _geraet_finden(name: str, liste: list[dict]) -> dict | None:
    n = re.sub(r"[^a-z0-9äöüß ]", " ", (name or "").lower()).strip()
    if not n:
        return None
    syn = {"drucker": "Drucker", "kamera": "Kamera", "webcam": "Kamera", "monitor": "Bildschirm", "bildschirm": "Bildschirm", "maus": "Maus",
           "tastatur": "Tastatur", "controller": "Controller", "gamepad": "Controller", "handy": "Handy/Speicher", "stick": "Laufwerk", "festplatte": "Laufwerk",
           "lautsprecher": "Audio", "kopfhörer": "Audio", "headset": "Audio", "mikrofon": "Audio", "bluetooth": "Bluetooth", "esp": "COM-Port", "com": "COM-Port"}
    best, score = None, 0
    for g in liste:
        gn = g["name"].lower()
        s = 0
        if n in gn or gn in n:
            s = 10
        else:
            s = sum(3 for w in n.split() if len(w) > 2 and w in gn)
        for w, art in syn.items():
            if w in n and g["art"] == art:
                s += 5
        if "mikrofon" in n and ("mikro" in gn or "microphone" in gn):
            s += 3
        s += 1 if g["problem"] else 0
        if s > score:
            best, score = g, s
    return best if score >= 3 else None


def geraet_frage(name: str) -> dict:
    """Per Sprache: „Was ist mit meinem Drucker los?“ -> Gerät suchen, untersuchen, Antwort + Punkt mit Aktionen."""
    liste = geraete_liste()
    g = _geraet_finden(name, liste)
    if not g:
        return {"fehler": f"Ich finde kein angeschlossenes Gerät zu „{name}“. Angeschlossen sind: " + ", ".join(x["name"] for x in liste[:12]) + "."}
    r = geraet_pruefen(g)
    pt = _geraet_dyn(g, r)
    return {"ok": True, "meldung": f"{g['art']} „{g['name']}“: " + " ".join(r["befund"]), "details": r["details"], "punkt": pt, "zustand": r["zustand"],
            "aktionen": [f["name"] for f in r["fixes"]]}


def _geraet_dyn(g: dict, r: dict) -> dict | None:
    """Befund + Aktionen an den Punkt „geraete“ der letzten Prüfung hängen (Aktionen merken sich das Gerät)."""
    fx = [{**f, "id": f"g{f['id']}:1", "dev": g["id"], "devname": g["name"], "name": f["name"] if g["name"][:20] in f["name"] else f"{f['name']} ({g['name'][:28]})"} for f in r["fixes"]]
    return _set_dyn("geraete", fx, [f"Untersucht: {g['art']} „{g['name']}“ – " + ("Problem gefunden" if r["zustand"] != "ok" else "in Ordnung")] + r["befund"] + r["details"])


def _adm_dev_reinstall(a):
    dev = str(a.get("id", ""))
    if not _dev_id_ok(dev):
        raise ValueError("Ungültige Geräte-ID")
    c1, o1 = _run(["pnputil", "/remove-device", dev], 90)
    _run(["pnputil", "/scan-devices"], 120)
    return {"ok": c1 == 0, "meldung": "Gerät entfernt und neu erkannt, Windows richtet den Treiber neu ein." if c1 == 0 else "Ging nicht: " + o1[-200:]}


def _adm_dev_power(a):
    dev = str(a.get("id", ""))
    if not _dev_id_ok(dev):
        raise ValueError("Ungültige Geräte-ID")
    code, out = _ps("$id='" + dev.replace("'", "''") + "';$n=0;Get-CimInstance -Namespace root\\wmi MSPower_DeviceEnable | ?{ \"$($_.InstanceName)\".ToUpper().StartsWith($id.ToUpper()) } | %{ "
                    "Set-CimInstance -InputObject $_ -Property @{Enable=$false} -ErrorAction Stop; $n++ }; \"n=$n\"", 60)
    ok = code == 0 and "n=0" not in out
    return {"ok": ok, "meldung": "Windows schaltet das Gerät nicht mehr zum Stromsparen ab." if ok else "Ging nicht: " + out[-200:]}


def _adm_dev_scan(a):
    code, out = _run(["pnputil", "/scan-devices"], 120)
    return {"ok": code == 0, "meldung": "Windows hat nach neuen Geräten gesucht." if code == 0 else out[-200:]}


def _adm_svc_restart(a):
    erlaubt = {"bt": ["bthserv"], "audio": ["AudioEndpointBuilder", "Audiosrv"], "spool": ["Spooler"]}
    namen = erlaubt.get(str(a.get("art")))
    if not namen:
        raise ValueError("Unbekannter Dienst")
    for n in reversed(namen):
        _run(["net", "stop", n, "/y"], 90)
    moved = 0
    if a.get("art") == "spool":
        jobs = [str(p) for p in Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "spool", "PRINTERS").glob("*")]
        moved = len(jobs)
        if jobs:
            recycle(jobs)
    bad = []
    for n in namen:
        code, out = _run(["net", "start", n], 90)
        if code and "2182" not in out:
            bad.append(n)
    if bad:
        return {"ok": False, "meldung": "Dienst startete nicht wieder: " + ", ".join(bad)}
    return {"ok": True, "meldung": "Dienst neu gestartet." + (f" {moved} hängende Druckaufträge in den Papierkorb gelegt." if moved else "")}


def _do_geraete(key: str, pt: dict, fx: dict, opts: dict, raw: dict) -> dict | None:
    """Aktionen am Punkt „geraete“. None = nicht zuständig."""
    if not key.startswith("geraete."):
        return None
    fb = key.split(".", 1)[1]
    if fb == "pruef":
        g = next((x for x in raw.get("geraete") or [] if x["id"] == fx.get("dev")), None) or {"id": fx.get("dev"), "name": str(fx.get("dev")), "art": "Gerät", "klasse": "", "problem": 0}
        r = geraet_pruefen(g)
        pt2 = _geraet_dyn(g, r)
        return {"ok": True, "meldung": f"{g['art']} „{g['name']}“: " + " ".join(r["befund"]), "details": r["details"], "punkt": pt2}
    if fb == "scan":
        return _need(admin_call("dev_scan", {}))
    if fb == "devmgmt":
        _open_local("devmgmt.msc")
        return {"ok": True, "meldung": "Geräte-Manager am PC geöffnet."}
    dev = str(fx.get("dev") or "")
    if fb.startswith("g") and not _dev_id_ok(dev):
        raise RuntimeError("Gerät unbekannt. Bitte das Gerät neu untersuchen.")
    if fb == "gneustart":
        return _need(admin_call("pnp", {"id": dev}))
    if fb == "gstrom":
        return _need(admin_call("dev_power", {"id": dev}))
    if fb == "gneu":
        rp = _restore_point(f"Treiber neu: {fx.get('devname') or dev}"[:60])
        r = _need(admin_call("dev_reinstall", {"id": dev}))
        return {**r, "meldung": r.get("meldung", "") + rp}
    if fb == "gwu":
        rp = _restore_point("Treiber-Updates")
        r = _need(admin_call("wu_install", {"art": "treiber"}))
        return {**r, "meldung": r.get("meldung", "") + rp}
    if fb == "gsuche":
        return {"ok": True, "suche": fx.get("suche") or fx.get("devname") or dev, "meldung": "Suche Treiber und Hilfe…"}
    if fb in ("gspool", "gbt", "gaudio"):
        return _need(admin_call("svc_restart", {"art": fb[1:]}))
    if fb in ("gkam", "gmik", "ganzeige", "gbtset"):
        _open_local({"gkam": "ms-settings:privacy-webcam", "gmik": "ms-settings:privacy-microphone", "ganzeige": "ms-settings:display", "gbtset": "ms-settings:bluetooth"}[fb])
        return {"ok": True, "meldung": "Einstellungen am PC geöffnet."}
    return None


# ====================================================================== Android über USB (adb) vom PC aus (Sven 19.12.)
# Echo Spot, Rabbit R1 & Co. hängen per USB am PC: Jarvis prüft sie tief über adb (Display/Flackern, Grafiktreiber-Fehler im
# Kernel-Log, Abstürze, Temperatur, Strom, Speicher) und behebt per adb (Hardware-Overlays aus, Helligkeit, Bildwiederholrate,
# Neustart). Der PC meldet jedes adb-Gerät als eigenes Diagnose-Gerät beim Server an (hud_server: _adb_hosts_loop).
ADB_FINDER = None  # vom HUD gesetzt: Funktion -> Pfad zu adb


def adb_path() -> str:
    try:
        p = ADB_FINDER() if ADB_FINDER else ""
    except Exception:  # noqa: BLE001
        p = ""
    return p or os.environ.get("JARVIS_ADB") or _which("adb")


def _adb(serial: str, *args: str, timeout: float = 30) -> tuple[int, str]:
    adb = adb_path()
    if not adb:
        return 127, "adb fehlt"
    return _run([adb, "-s", serial, *args], timeout)


def _sh(serial: str, cmd: str, timeout: float = 30) -> str:
    return _adb(serial, "shell", cmd, timeout=timeout)[1]


def adb_liste() -> list[dict]:
    """[{serial, zustand, modell, device}] aus „adb devices -l“."""
    adb = adb_path()
    if not adb:
        return []
    _, out = _run([adb, "devices", "-l"], 20)
    res = []
    for ln in out.splitlines()[1:]:
        m = re.match(r"^(\S+)\s+(device|unauthorized|offline|recovery|sideload|bootloader)\b(.*)$", ln.strip())
        if not m or not re.fullmatch(r"[A-Za-z0-9_.:\-]{2,64}", m.group(1)):
            continue
        kv = dict(re.findall(r"(\w+):(\S+)", m.group(3)))
        res.append({"serial": m.group(1), "zustand": m.group(2), "modell": kv.get("model", "").replace("_", " "), "device": kv.get("device", "")})
    return res


_AUDIO_ERR = re.compile(r"\bpcm|i2s|\bafe\b|audio|\bsnd|asoc|xrun", re.I)
# Fehler-Katalog (Sven 19.12.: „Diagnose soll angezeigte Fehler gezielt beheben, egal ob offiziell oder inoffiziell“):
# Muster einer Fehlermeldung -> passende Reparatur. offiziell=False: Weg, den Android/Hersteller nicht vorsieht (Root, Treiberwerte).
_FEHLER_KAT = [
    (re.compile(r"pcm.*(underflow|underrun)|i2s.*(underflow|underrun)|xrun|afe.*(underflow|underrun)", re.I), "ton",
     "audiorestart", "Ton-Dienst neu starten", False),
    (re.compile(r"ovl.*(underflow|underrun|err|fail)|ddp.*(underflow|underrun|err|timeout)|disp.*(underflow|underrun)", re.I), "display",
     "overlay", "Hardware-Overlays abschalten", True),
    (re.compile(r"fence.*timeout|hwc.*(err|fail)|HWComposer.*(error|fail)|SurfaceFlinger.*(error|timeout)", re.I), "display",
     "sfrestart", "Bild-Dienst (SurfaceFlinger) neu starten", False),
    (re.compile(r"esd|te (timeout|miss)|vsync.*(timeout|miss)|dsi.*(err|fail|timeout)|lcm.*(err|fail)", re.I), "display",
     "dispinfo", "Display-Treiber auslesen (für Treiber-Fix)", False),
    (re.compile(r"gpu.*(fault|hang|reset)|mali.*(fault|hang)|pvr.*(fault|hang)", re.I), "display",
     "sfrestart", "Bild-Dienst (SurfaceFlinger) neu starten", False),
]


def _katalog(zeilen: list, punkt: str) -> list[tuple[str, str, bool]]:
    """[(fix_id, name, offiziell)] für die Zeilen eines Prüfpunkts, jede Reparatur einmal."""
    out, seen = [], set()
    for ln in zeilen:
        for rx, pk, fid, name, off in _FEHLER_KAT:
            if pk == punkt and rx.search(str(ln)) and fid not in seen:
                seen.add(fid)
                out.append((fid, name, off))
    return out


_DISP_ERR = re.compile(r"underrun|underflow|vsync.*(timeout|miss)|ovl.*(err|fail|timeout)|ddp.*(err|fail|timeout)|disp.*(err|fail|timeout)|mtkfb.*(err|fail)|"
                       r"esd|te (timeout|miss)|dsi.*(err|fail|timeout)|lcm.*(err|fail)|hwc.*(err|fail)|fence.*timeout|gpu.*(fault|hang|reset)", re.I)


# Flackern, das bleibt (Sven 19.12.: Echo Spot flackert schon im Amazon-Fastboot und weiter unter LineageOS): Die Beleuchtung wird
# per PWM gedimmt (schnelles An/Aus). Bei 100 % Tastgrad gibt es kein An/Aus mehr. Mit Root setzt Jarvis die Beleuchtung direkt im
# Kernel (sysfs) auf das Maximum und schaltet CABC (inhaltsabhängige Beleuchtung, „Adaptive Hintergrundbeleuchtung“) ab.
_BL_ROOTS = ("/sys/class/leds/lcd-backlight", "/sys/class/backlight/*")
_CABC = ("/sys/class/graphics/fb0/cabc", "/sys/class/lcd/panel/power_reduce", "/sys/devices/platform/mtk_disp_mgr.0/cabc",
         "/sys/class/leds/lcd-backlight/cabc", "/sys/class/backlight/*/cabc")


def _su(serial: str, cmd: str, timeout: float = 30) -> str:
    """Befehl als root (LineageOS: Entwickler-Optionen › Root für ADB → adb root; sonst su)."""
    q = cmd.replace("'", "'\\''")
    out = _sh(serial, f"if [ \"$(id -u)\" = 0 ]; then sh -c '{q}'; else su -c '{q}' 2>/dev/null || su 0 sh -c '{q}'; fi", timeout)
    return out


def _echo_oder_r1(serial: str) -> bool:
    k = _sh(serial, "getprop ro.product.vendor.manufacturer; getprop ro.product.manufacturer; getprop ro.product.vendor.brand; "
                    "getprop ro.product.brand; getprop ro.product.device; getprop ro.product.vendor.device", 15).lower().split()
    return bool({"amazon", "rabbit", "rook", "gsi_r1"} & set(k)) and "samsung" not in k


def _bl_daten(serial: str) -> dict:
    d = {"root": "uid=0" in _su(serial, "id")}
    if not d["root"] and _echo_oder_r1(serial):  # nie am Handy: das hier ändert Entwickler-Einstellungen und startet adb neu
        # Echo-LineageOS-Image: Root für ADB ist ab Werk aus und hat keine Entwickler-Optionen im Menü (Sven 19.12.).
        # echo_service gibt es frei; sonst Root-für-ADB per Einstellung (LineageOS: persist.sys.root_access 2 = nur ADB).
        _sh(serial, "echo_service adb root on 2>/dev/null; settings put global development_settings_enabled 1; "
                    "setprop persist.sys.root_access 2 2>/dev/null", 20)
        if _adb(serial, "root", timeout=20)[0] == 0:
            _adb(serial, "wait-for-device", timeout=20)
            time.sleep(2)
            d["root"] = "uid=0" in _su(serial, "id")
    out = _sh(serial, "for b in " + " ".join(_BL_ROOTS) + "; do [ -e $b/brightness ] && echo \"BL $b $(cat $b/brightness 2>/dev/null) $(cat $b/max_brightness 2>/dev/null)\"; done")
    d["bl"] = [{"pfad": m[0], "wert": int(m[1]), "max": int(m[2])} for m in re.findall(r"^BL (\S+) (\d+) (\d+)", out, re.M)]
    out = _sh(serial, "for c in " + " ".join(_CABC) + "; do [ -e $c ] && echo \"CABC $c $(cat $c 2>/dev/null)\"; done")
    d["cabc"] = [{"pfad": m[0], "wert": m[1].strip()} for m in re.findall(r"^CABC (\S+) ?(.*)$", out, re.M)]
    d.update(_waerme_daten(serial))
    return d


def _waerme_daten(serial: str) -> dict:
    """Wärme-Drossel der Beleuchtung + Temperaturen. Echo Spot (Sven 20.12.): der Kernel hat einen „lcd-backlight“-Kühler
    (virtual_sensor_cooler_backlight), der bei Wärme die Höchst-Helligkeit senkt (Stufen 200/165/90 von 255). Pendelt die Temperatur
    um eine Schwelle, springt die Beleuchtung hin und her. Im Netz: Spot-Flackern wird nach dem Aufwärmen besser oder schlechter."""
    out = _sh(serial, "for c in /sys/class/thermal/cooling_device*; do t=$(cat $c/type 2>/dev/null); case \"$t\" in *acklight*) "
                      "echo \"COOL $c $t $(cat $c/cur_state 2>/dev/null) $(cat $c/max_state 2>/dev/null)\"; "
                      "cat $c/levels 2>/dev/null | sed \"s|^|LVL $c |\";; esac; done; "
                      "for z in /sys/class/thermal/thermal_zone*; do echo \"TZ $(cat $z/type 2>/dev/null) $(cat $z/temp 2>/dev/null)\"; done", 20)
    cool = []
    for m in re.findall(r"^COOL (\S+) (\S+) (\d+) (\d+)", out, re.M):
        lv = [int(x) for x in re.findall(rf"^LVL {re.escape(m[0])} \d+ (\d+)", out, re.M)]
        cool.append({"pfad": m[0], "typ": m[1], "stufe": int(m[2]), "max_stufe": int(m[3]), "stufen": lv})
    temps = []
    for t, v in re.findall(r"^TZ (\S+) (-?\d+)", out, re.M):
        c = int(v) / 1000 if abs(int(v)) > 1000 else int(v)
        if -20 < c < 150:
            temps.append({"zone": t, "grad": round(c, 1)})
    return {"blcool": cool, "tzonen": temps}


def adb_daten(serial: str) -> dict:
    """Rohdaten eines Android-Geräts über adb (nur lesen)."""
    g = {}
    props = _sh(serial, "getprop", 30)
    for k, v in re.findall(r"^\[([^\]]+)\]: \[([^\]]*)\]", props, re.M):
        g[k] = v
    d = {"prop": {k: g.get(k, "") for k in ("ro.product.model", "ro.product.device", "ro.product.manufacturer", "ro.build.version.release",
                                             "ro.build.display.id", "ro.build.version.security_patch", "ro.boot.hardware", "ro.hardware", "ro.lineage.version")}}
    d["bmode"] = _sh(serial, "settings get system screen_brightness_mode").strip()
    d["bright"] = _sh(serial, "settings get system screen_brightness").strip()
    d["peak"] = _sh(serial, "settings get system peak_refresh_rate").strip()
    disp = _sh(serial, "dumpsys display", 40)
    d["rates"] = sorted({round(float(x), 1) for x in re.findall(r"(?:refreshRate|fps)=([0-9.]+)", disp)})[:8]
    m = re.search(r"mBaseDisplayInfo=DisplayInfo\{[^}]*?(\d+) x (\d+)", disp)
    d["res"] = f"{m.group(1)}×{m.group(2)}" if m else ""
    d.update(_bl_daten(serial))
    d["kjob"] = _load(_kjob_file(serial), {}) or {}
    d["kbak"] = _kbackup(serial).is_file()
    d["sf"] = "\n".join(ln for ln in _sh(serial, "dumpsys SurfaceFlinger", 40).splitlines() if re.search(r"overlay|HWC|hwcomposer|composition|refresh|vsync", ln, re.I))[:3000]
    kmsg = _sh(serial, "dmesg 2>/dev/null || su -c dmesg 2>/dev/null", 40)
    d["kmsg_ok"] = len(kmsg) > 200 and "Permission denied" not in kmsg[:200]
    d["kdisp"] = [ln.strip()[:200] for ln in kmsg.splitlines() if _DISP_ERR.search(ln) and not _AUDIO_ERR.search(ln)][-30:]
    d["kaudio"] = [ln.strip()[:200] for ln in kmsg.splitlines() if _AUDIO_ERR.search(ln) and re.search(r"underflow|underrun|xrun|err|fail|timeout", ln, re.I)][-30:]
    d["lcm"] = [ln.strip()[:160] for ln in kmsg.splitlines() if re.search(r"\blcm\b|lcm_|\[LCM\]|panel", ln, re.I)][:6]
    log = _sh(serial, "logcat -d -t 4000 *:E", 60)
    d["ldisp"] = [ln.strip()[:200] for ln in log.splitlines() if re.search(r"SurfaceFlinger|hwcomposer|HWComposer|display|Gralloc|mali|pvr|mtk.*disp", ln, re.I)][-30:]
    tags: dict = {}
    for ln in log.splitlines():
        m = re.search(r"\sE\s+([^:]{1,40}):", ln)
        if m:
            tags[m.group(1).strip()] = tags.get(m.group(1).strip(), 0) + 1
    d["etags"] = sorted(tags.items(), key=lambda x: -x[1])[:8]
    d["crash"] = [ln.strip()[:200] for ln in _sh(serial, "logcat -d -b crash -t 200", 30).splitlines() if re.search(r"FATAL|Process:|signal", ln)][-12:]
    d["temps"] = [t for t in (int(x) for x in re.findall(r"^(\d{4,6})$", _sh(serial, "cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null"), re.M)) if 0 < t < 150000]
    bat = _sh(serial, "dumpsys battery")
    d["ac"] = "AC powered: true" in bat or "USB powered: true" in bat
    m = re.search(r"voltage: (\d+)", bat)
    d["volt"] = int(m.group(1)) if m else 0
    m = re.search(r"level: (\d+)", bat)
    d["level"] = int(m.group(1)) if m else -1
    d["present"] = "present: true" in bat
    mi = _sh(serial, "cat /proc/meminfo")
    t, a = re.search(r"MemTotal:\s+(\d+)", mi), re.search(r"MemAvailable:\s+(\d+)", mi)
    d["mem"] = (int(t.group(1)), int(a.group(1))) if t and a else None
    df = _sh(serial, "df /data").splitlines()
    d["df"] = df[-1] if len(df) > 1 else ""
    up = _sh(serial, "cat /proc/uptime").split()
    d["up"] = float(up[0]) if up and re.fullmatch(r"[0-9.]+", up[0]) else 0
    # Sven (22.12.): „Der Echo startet immer wieder neu.“ Boot-Grund und Android-Neustarts (dropbox) mitlesen
    d["boot_grund"] = _sh(serial, "getprop sys.boot.reason").strip()[:80]
    d["boot_verlauf"] = [x for x in _sh(serial, "getprop persist.sys.boot.reason.history").replace("\\n", "\n").splitlines() if x.strip()][:6]
    box = _sh(serial, "dumpsys dropbox", 30)
    d["box"] = {t: len(re.findall(r"\b" + t + r"\b", box)) for t in ("SYSTEM_RESTART", "system_server_crash", "system_server_watchdog",
                                                                      "system_server_native_crash", "SYSTEM_TOMBSTONE", "SYSTEM_LAST_KMSG")}
    jv = re.search(r"versionName=(\S+)", _sh(serial, "dumpsys package de.devsven.jarvis | grep versionName"))
    d["jarvis"] = jv.group(1) if jv else ""
    d["acc"] = "de.devsven.jarvis" in _sh(serial, "settings get secure enabled_accessibility_services")
    w = _sh(serial, "cmd wifi status 2>/dev/null; dumpsys wifi | grep -m 3 -E 'mWifiInfo|Wi-Fi is'", 30)
    m = re.search(r'SSID: "?([^",]+)"?,', w) or re.search(r'connected to "([^"]+)"', w)
    d["wlan"] = m.group(1).strip() if m and "<unknown ssid>" not in m.group(1) else ""
    d["wlan_an"] = bool(re.search(r"Wifi is enabled|Wi-Fi is enabled", w))
    xml = _sh(serial, "su -c 'cat /data/data/de.devsven.jarvis/shared_prefs/jarvis.xml' 2>/dev/null", 20) if d["jarvis"] else ""
    m = re.search(r'<string name="url">([^<]*)</string>', xml)
    d["jurl"] = m.group(1) if m else (None if "<map" not in xml else "")
    m = re.search(r'<string name="device">([^<]*)</string>', xml)
    d["jdevice"] = m.group(1) if m else ""   # Geräte-ID der App: verbindet USB-Prüfung und App-Prüfung desselben Geräts
    return d


def adb_punkte(d: dict) -> list[dict]:
    """Prüfpunkte aus den adb-Rohdaten (reine Funktion, testbar)."""
    pr = d.get("prop") or {}
    pts = []
    bm, br = str(d.get("bmode")), int(d.get("bright") or 128) if str(d.get("bright") or "").isdigit() else 128
    brpc = round(100 * br / 255)
    kd, ld = _lst(d.get("kdisp")), _lst(d.get("ldisp"))
    rates = _lst(d.get("rates"))
    why = []
    if kd:
        why.append(f"Der Grafiktreiber meldet {len(kd)} Fehler im Kernel-Protokoll (z. B. „{kd[-1][:90]}“). Solche Fehler (Underrun, VSync, Overlay) sind die typische Ursache für Flackern.")
    if ld:
        why.append(f"{len(ld)} Anzeige-Fehler im Android-Protokoll (SurfaceFlinger/HWComposer).")
    if bm == "1":
        why.append("Automatische Helligkeit ist an: der Lichtsensor lässt die Helligkeit springen.")
    if brpc < 25:
        why.append(f"Die Helligkeit ist sehr niedrig ({brpc} %): viele Displays dimmen dann mit PWM und flackern sichtbar.")
    if any(str(c.get("wert", "")).strip() not in ("", "0", "off") for c in _lst(d.get("cabc"))):
        why.append("Die adaptive Hintergrundbeleuchtung (CABC) ist an: sie regelt die Beleuchtung je Bildinhalt nach und kann dabei flackern.")
    low = [r for r in rates if 0 < float(r) < 55]
    if low and len(rates) == 1:
        why.append(f"Das Display läuft nur mit {low[0]:g} Hz. Viele LCD-Displays flackern bei so niedriger Rate sichtbar mit der halben Frequenz "
                   f"(hier etwa {float(low[0]) / 2:.0f} Hz). Normal sind 60 Hz.")
    if len(rates) > 1:
        why.append(f"Das Display kann zwischen {', '.join(str(r) for r in rates)} Hz wechseln.")
    if not d.get("present") and d.get("volt") and int(d["volt"]) < 4800 and d.get("ac"):
        why.append(f"Die Versorgungsspannung ist niedrig ({d['volt']} mV): schwaches Netzteil oder Kabel kann Flackern machen.")
    fx = [F("overlay", "Hardware-Overlays abschalten", "gering",
            "Lässt die Grafik das Bild selbst zusammensetzen statt über die Overlay-Hardware (Entwickler-Option „HW-Overlays deaktivieren“). Behebt Flackern bei vielen Custom-ROMs.",
            "Etwas mehr Last auf der Grafik, minimal mehr Stromverbrauch. Gilt bis zum nächsten Neustart des Geräts.", "Ein Neustart des Geräts setzt es zurück.")]
    if bm == "1":
        fx.append(F("autobright", "Automatische Helligkeit ausschalten", "gering", "Stellt die Helligkeit auf fest.", "Das Display passt sich nicht mehr an das Raumlicht an.", "Rückgängig in den Anzeige-Einstellungen."))
    if brpc < 25:
        fx.append(F("bright", "Helligkeit auf 50 % stellen", "gering", "Setzt die Helligkeit auf 50 %.", "Etwas mehr Stromverbrauch.", "Rückgängig mit dem Helligkeitsregler."))
    if len(rates) > 1:
        fx.append(F("rate", f"Bildwiederholrate fest auf {max(rates):g} Hz", "gering", "Verhindert den Wechsel der Bildwiederholrate (peak/min_refresh_rate).",
                    "Minimal mehr Stromverbrauch.", "Rückgängig: Anzeige-Einstellungen › Bildwiederholrate."))
    if low and len(rates) == 1:
        fx.append(F("hz60", "Bildwiederholrate auf 60 Hz erzwingen (inoffiziell)", "mittel",
                    "Versucht 60 Hz: erst über Android (Anzeigemodus), dann mit Root über den Display-Treiber. Danach misst Jarvis neu und sagt ehrlich, ob es geklappt hat.",
                    "Kann das Bild kurz schwarz machen. Verträgt das Display 60 Hz nicht, bleibt es schwarz bis zum Neustart (dann ist alles wie vorher).",
                    "Neustart des Geräts."))
    spot50 = pr.get("ro.product.device") == "rook" and (not rates or (low and len(rates) == 1))   # Rate nicht lesbar: trotzdem anbieten
    if spot50 and not low:
        why.append("Die Bildwiederholrate ließ sich nicht lesen. Der Echo Spot (INX-Panel) läuft ab Werk mit 50 Hz, das flackert sichtbar.")
    if spot50:
        fx.append(F("kernel60", "Kernel mit 60 Hz einspielen (inoffiziell)", "hoch",
                    "Amazon stellt dein Panel (INX) im Treiber fest auf 50 Hz. Jarvis spielt denselben Kernel wie dein Spot-System ein, "
                    "nur mit 60 Hz (Release spot-kernel). Vorher wird der alte Kernel auf diesem PC gesichert, danach startet der Spot neu und Jarvis misst.",
                    "Mag das Panel 60 Hz nicht, bleibt das Bild schwarz oder gestört. Dann Strom ab, Spot in TWRP starten (Vol+ halten, Strom an) "
                    "und „Alten Kernel zurückspielen“. Der Spot ist dabei 2–4 Minuten weg.",
                    "Alter Kernel wird vorher auf dem PC gesichert."))
    if d.get("kbak"):
        fx.append(F("kernelalt", "Alten Kernel zurückspielen", "mittel", "Schreibt den gesicherten Original-Kernel zurück und startet neu.",
                    "Der Spot ist 2–4 Minuten weg, danach wieder 50 Hz.", "Die Sicherung bleibt auf dem PC."))
    bc = _lst(d.get("blcool"))
    gedrosselt = [c for c in bc if int(c.get("stufe") or 0) > 0]
    tief = sorted({x for c in bc for x in (c.get("stufen") or []) if 0 < x < 255})
    if gedrosselt:
        why.append(f"Die Wärme-Drossel der Beleuchtung ist gerade aktiv (Stufe {gedrosselt[0]['stufe']}): der Kernel senkt bei Wärme die Höchst-Helligkeit. "
                   "Pendelt die Temperatur um die Schwelle, springt die Beleuchtung hin und her.")
    elif tief:
        why.append(f"Bei Wärme senkt der Kernel die Beleuchtung stufenweise (auf {', '.join(map(str, tief))} von 255). Pendelt die Temperatur, pumpt das Bild.")
    heiss = max([t["grad"] for t in _lst(d.get("tzonen"))] + [t / 1000 if t > 1000 else t for t in _lst(d.get("temps")) if isinstance(t, (int, float))], default=0)
    if heiss >= 55:
        why.append(f"Das Gerät ist warm (bis {heiss:g} °C). Wärme verstärkt Display-Fehler und lässt die Wärme-Drossel eingreifen.")
    if bc:
        fx.append(F("blcool", "Wärme-Drossel der Beleuchtung aus (Root)", "mittel",
                    "Stellt alle Stufen des Beleuchtungs-Kühlers auf volle Helligkeit (255) und setzt ihn auf Stufe 0. Damit springt die Beleuchtung "
                    "bei Wärme nicht mehr hin und her.",
                    "Die Beleuchtung wird bei Hitze nicht mehr gedimmt. Der Spot hat noch die normale Überhitzungs-Abschaltung. Gilt bis zum Neustart."
                    + ("" if d.get("root") else " Root schaltet Jarvis über USB selbst ein."), "Neustart setzt es zurück."))
    if pr.get("ro.product.device") == "rook":
        # Was andere mit flackernden Echo Spots berichten (iFixit, XDA LineageOS-18.1-Thread, Amazon-Forum, Dez. 2026). Kann Jarvis nicht selbst.
        fx.append(selbst("spotkalt", "Kalt-Test: Spot länger vom Strom", "strom", [
            "Stecker vom Spot ziehen und mindestens 2 Stunden, besser über Nacht, vom Strom lassen.",
            "Wieder einstecken und beobachten: Flackert es direkt nach dem Start, wird es nach 1–2 Minuten besser oder schlechter?",
            "Hilft das für Tage oder Wochen, ist es fast sicher die Hardware (Kondensatoren/Spannung der Beleuchtung). Viele Spot-Besitzer "
            "lassen ihn deshalb über eine Zeitschaltuhr oder smarte Steckdose nachts ein paar Stunden aus.",
            "Sag Jarvis, was du gesehen hast."], "Stecker am Spot / Steckdose"))
        fx.append(selbst("spotnetz", "Netzteil-Test: Original oder Echo-Show-Netzteil", "strom", [
            "Nur das Original-Netzteil vom Echo Spot nutzen, keine USB-Ladegeräte, keine Verlängerung oder Mehrfachdose mit anderen Geräten.",
            "Hast du ein Netzteil von einem Echo Show mit gleichem Stecker und gleicher Spannung, damit testen: bei einigen Spots war das Flackern danach weg.",
            "Andere Steckdose (anderer Stromkreis) probieren."], "Netzteil-Buchse hinten am Spot"))
        fx.append(selbst("spotwarm", "Wärme-Test zur Eingrenzung (vorsichtig)", "kabel", [
            "Nur zur Eingrenzung: Föhn auf lauwarm, 20–30 cm Abstand, etwa 5 Minuten rundum über den Rand des Displays.",
            "Nie heiß und nie nah: das Glas und der Kunststoff können Schaden nehmen.",
            "Wird das Flackern dadurch deutlich besser, sitzt der Fehler im Display-Anschluss oder an der Beleuchtung im Gerät: "
            "dann hilft nur Ersatz-Display oder ein Spot als Teilespender. Wird es schlechter, sag Jarvis Bescheid (dann Wärme-Drossel aus probieren)."],
            "Rand des runden Displays"))
    kj = d.get("kjob") or {}
    if kj.get("status"):
        why.append({"laeuft": f"Kernel-Tausch läuft: {kj.get('schritt', '')} ({kj.get('prozent', 0)} %).",
                    "fertig": str(kj.get("meldung", "")), "fehler": "Kernel-Tausch: " + str(kj.get("meldung", ""))}.get(kj["status"], ""))
    for fid, name, off in _katalog(kd + ld, "display"):
        if fid not in [f["id"] for f in fx]:
            fx.append(F(fid, name + ("" if off else " (inoffiziell)"), "gering" if fid != "sfrestart" else "mittel",
                        {"sfrestart": "Startet den Android-Dienst neu, der das Bild zusammensetzt. Behebt hängende Bildpuffer (Fence-Timeouts) und Grafik-Hänger.",
                         "dispinfo": "Liest mit Root Treiber, Panel und Taktung aus und legt einen Bericht an. Damit kann ein passender Treiber-Fix (anderer Kernel) gebaut werden."
                         }.get(fid, "Gezielte Reparatur für die angezeigte Fehlermeldung."),
                        {"sfrestart": "Bildschirm ist 2–3 Sekunden schwarz, offene Apps laden neu.", "dispinfo": "Nur lesen, ändert nichts."}.get(fid, "Gering."),
                        "Neustart des Geräts."))
    fx.append(F("maxbright", "Helligkeit 100 % (ohne Dimmen)", "gering",
                "Stellt die Helligkeit fest auf das Maximum. Gedimmt wird per schnellem An/Aus (PWM), bei 100 % gibt es kein An/Aus mehr.",
                "Das Display ist immer voll hell, etwas mehr Stromverbrauch.", "Rückgängig mit dem Helligkeitsregler."))
    bl, cabc, root = _lst(d.get("bl")), _lst(d.get("cabc")), bool(d.get("root"))
    if bl:
        fx.append(F("blmax", "Beleuchtung direkt im Treiber auf Maximum (Root)", "gering",
                    f"Schreibt den Höchstwert ({bl[0]['max']}) direkt in die Hintergrundbeleuchtung ({bl[0]['pfad']}). Umgeht die Dimmung von Android ganz.",
                    "Voll hell. Gilt bis zum nächsten Neustart oder bis die Helligkeit verstellt wird." + ("" if root else " Root schaltet Jarvis über USB selbst ein (geht das nicht, fehlt es im Image)."),
                    "Neustart oder Helligkeitsregler."))
    if cabc:
        fx.append(F("cabc", "Adaptive Hintergrundbeleuchtung (CABC) aus (Root)", "gering",
                    "Schaltet die inhaltsabhängige Beleuchtung im Display ab. Sie regelt die Helligkeit je Bildinhalt nach und kann dabei pumpen und flackern.",
                    "Dunkle Bilder brauchen minimal mehr Strom." + ("" if root else " Root schaltet Jarvis über USB selbst ein (geht das nicht, fehlt es im Image)."),
                    "Neustart setzt es zurück."))
    fx.append(F("alle", "Alles gegen Flackern auf einmal", "gering",
                "Overlays aus, automatische Helligkeit aus, Helligkeit 100 %, Bildwiederholrate fest" + (", Beleuchtung direkt auf Maximum" if bl else "")
                + (", CABC aus" if cabc else "") + ". Danach sagt Jarvis, was gegriffen hat.",
                "Display immer voll hell. Overlays/CABC/Treiberwert gelten bis zum Neustart.", "Neustart und Helligkeitsregler."))
    fx.append(F("reboot", "Gerät neu starten", "mittel", "Startet das Android-Gerät neu (adb reboot).", "Das Gerät ist etwa 1 Minute weg. Hardware-Overlays sind danach wieder an.", "", manuell=True))
    hw = ("Hilft nichts davon (und flackerte es schon vor Jarvis, z. B. im Amazon-Fastboot-Bild), ist es die Display-Beleuchtung bzw. die "
          "Spannungsversorgung im Gerät selbst. Das ist ein bekannter Hardware-Fehler beim Echo Spot und geht nur mit einem Ersatz-Display "
          "oder einem zweiten Spot als Teilespender.")
    pts.append(P("display", "hardware", "Bildschirm / Flackern", "fehler" if kd or spot50 else "warn" if why else "ok",
                 f"{d.get('res') or '?'} · {brpc} % Helligkeit" + (" (automatisch)" if bm == "1" else "") + (f" · {len(kd)} Treiber-Fehler" if kd else ""),
                 " ".join(why) or "Keine typische Flacker-Ursache gefunden. Flackert es trotzdem: „Alles gegen Flackern auf einmal“ probieren. " + hw,
                 [f"Kernel: {x}" for x in kd[-6:]] + [f"Android: {x}" for x in ld[-4:]]
                 + [f"Panel: {x}" for x in _lst(d.get("lcm"))[:3]]
                 + ([] if d.get("kmsg_ok") else ["Kernel-Protokoll (dmesg) nicht lesbar: braucht Root (LineageOS: Entwickler-Optionen › Root für ADB)."])
                 + ([f"Bildwiederholraten: {rates}"] if rates else [])
                 + [f"Beleuchtung: {b['pfad']} = {b['wert']} von {b['max']}" for b in bl[:2]]
                 + [f"CABC: {c['pfad']} = {c['wert'] or '?'}" for c in cabc[:2]]
                 + [f"Wärme-Drossel: {c['typ']} Stufe {c['stufe']}/{c['max_stufe']}" + (f", Stufen {c['stufen'][:6]}" if c.get("stufen") else "") for c in bc[:2]]
                 + ([f"Temperatur max.: {heiss:g} °C"] if heiss else [])
                 + [f"Root: {'ja' if root else 'nein (LineageOS › Entwickler-Optionen › Root für ADB)'}"], fx, rat=hw))
    ka = _lst(d.get("kaudio"))
    if ka:
        afx = [F(fid, name + ("" if off else " (inoffiziell)"), "gering",
                 "Startet den Ton-Dienst neu. Ein Pufferunterlauf (underflow) heißt: der Ton-Treiber bekam kurz keine Daten, das knackt oder setzt aus.",
                 "Laufender Ton bricht kurz ab.", "Nicht nötig.") for fid, name, off in _katalog(ka, "ton")]
        pts.append(P("ton", "hardware", "Ton-Treiber", "warn", f"{len(ka)} Fehler im Kernel-Protokoll",
                     "Der Ton-Treiber meldet Pufferunterläufe. Das hat nichts mit dem Bild oder dem Flackern zu tun, kann aber Knacken oder Aussetzer machen.",
                     [f"Kernel: {x}" for x in ka[-6:]], afx))
    if "box" in d or d.get("boot_grund"):
        bx = d.get("box") or {}
        soft = sum(int(bx.get(k) or 0) for k in ("SYSTEM_RESTART", "system_server_crash", "system_server_watchdog", "system_server_native_crash"))
        hart = int(bx.get("SYSTEM_LAST_KMSG") or 0)
        upm = int(float(d.get("up") or 0) // 60)
        kurz = 0 < upm < 30
        pts.append(P("neustarts", "system", "Neustarts", "fehler" if soft or hart else "warn" if kurz else "ok",
                     f"läuft seit {upm // 60} h {upm % 60} min · Grund des letzten Starts: {d.get('boot_grund') or '?'}"
                     + (f" · {soft}× Android neu gestartet" if soft else "") + (f" · {hart}× Absturz im Kernel" if hart else ""),
                     ("Das Gerät ist neu gestartet. Jarvis am PC merkt jeden Neustart über USB, holt den Grund und behebt, was Jarvis selbst "
                      "verursacht haben kann. Mehr im Fenster Echo Spot › Zustand › „Abstürze prüfen“ oder per Sprache: „Warum startet der Echo neu?“")
                     if soft or hart or kurz else "Keine Neustarts gefunden.",
                     [f"Boot-Verlauf: {x}" for x in _lst(d.get("boot_verlauf"))] + [f"{k}: {v}×" for k, v in bx.items() if v],
                     [_ADB_FX["bericht"]]))
    temps = [t / 1000 if t > 1000 else t for t in _lst(d.get("temps"))]
    if temps:
        mx = max(temps)
        pts.append(P("temp", "hardware", "Temperaturen", "fehler" if mx >= 85 else "warn" if mx >= 70 else "ok", " · ".join(f"{t:.0f} °C" for t in temps[:5]),
                     "Das Gerät wird sehr warm: Luft lassen, nicht in die Sonne stellen." if mx >= 70 else "", [],
                     [_ADB_FX["killall"], _ADB_FX["dimmen"], _ADB_FX["reboot"]] if mx >= 70 else []))
    schwach = bool(d.get("volt") and int(d["volt"]) < 4800 and not d.get("present"))
    pts.append(P("strom", "hardware", "Stromversorgung", "warn" if schwach else "ok",
                 ("Akku " + str(d.get("level")) + " %" if d.get("present") else "Netzteil") + (f" · {d['volt']} mV" if d.get("volt") else ""),
                 "Die Spannung ist niedrig: ein schwaches Netzteil lässt Display und WLAN aussetzen und flackern." if schwach else "", [],
                 [selbst("netzteil", "Original-Netzteil verwenden", "strom", [
                     "Das Original-Netzteil des Geräts nehmen (Echo Spot: 15 W rund, R1: USB-C mit mindestens 2 A).",
                     "Direkt in die Wandsteckdose stecken, nicht in eine USB-Buchse am PC oder eine Mehrfachleiste mit vielen Geräten.",
                     "Hier „Erledigt, neu prüfen“ antippen."], "Netzteil und Steckdose")] if schwach else []))
    mem = d.get("mem")
    if mem:
        used = 100 - round(100 * mem[1] / max(1, mem[0]))
        pts.append(P("ram", "hardware", f"Arbeitsspeicher {mem[0] / 1024 / 1024:.1f} GB", "warn" if used >= 90 else "ok", f"{used} % belegt",
                     "Der Speicher ist fast voll: Android beendet dann Jarvis im Hintergrund." if used >= 90 else "", [],
                     [_ADB_FX["killall"], _ADB_FX["trim"], _ADB_FX["reboot"]] if used >= 90 else []))
    crash = _lst(d.get("crash"))
    et = _lst(d.get("etags"))
    pts.append(P("logs", "system", "Abstürze und Fehler (Android-Protokoll)", "warn" if crash else "info" if et else "ok",
                 (f"{len([c for c in crash if 'FATAL' in c])} Abstürze" if crash else "Keine Abstürze") + (" · häufigste Fehler: " + ", ".join(f"{t} ({n}×)" for t, n in et[:3]) if et else ""),
                 "Stürzt Jarvis selbst ab, hilft meist ein Neustart der App oder die Akku-Ausnahme. Danach das Protokoll leeren: was dann neu kommt, ist der echte Fehler." if crash else "",
                 crash[-8:], [_ADB_FX["bericht"], _ADB_FX["jarvisneu"], _ADB_FX["doze"], _ADB_FX["logclear"]] if crash or et else [_ADB_FX["bericht"]]))
    pts.append(P("app", "software", "Jarvis-App", "ok" if d.get("jarvis") else "warn", f"Version {d['jarvis']}" if d.get("jarvis") else "nicht installiert",
                 "" if d.get("jarvis") else "Ohne Jarvis-App ist das Gerät nur über USB erreichbar.",
                 [f"Bedienungshilfe (Fernsteuerung ohne USB): {'an' if d.get('acc') else 'aus'}"],
                 [_ADB_FX["jarvisneu"], _ADB_FX["doze"]] if d.get("jarvis") else []))
    # Einrichtung vom PC aus (Sven 19.12.): WLAN und Server-Adresse immer per USB vom PC setzen können
    jurl = d.get("jurl")
    ew = [] if d.get("wlan") else ["Das Gerät ist mit keinem WLAN verbunden."]
    if not d.get("jarvis"):
        ew.append("Die Jarvis-App fehlt.")
    elif jurl == "":
        ew.append("In der Jarvis-App ist noch kein Server eingetragen.")
    efx = [F("wlan", "WLAN vom PC übernehmen", "gering",
             "Verbindet das Gerät mit dem WLAN, in dem dieser PC gerade ist (Name und Passwort vom PC, nur über das USB-Kabel).",
             "Das Passwort wird an das Gerät übergeben (bleibt dort gespeichert wie bei Eingabe von Hand). Ein bestehendes WLAN wird ersetzt.",
             "Rückgängig in den WLAN-Einstellungen des Geräts."),
           F("jarvis", "Jarvis-App einrichten (Server-Adresse + Port)", "gering",
             "Installiert die Jarvis-App, falls sie fehlt, und trägt Server-Adresse, Port und Zertifikat-Fingerabdruck dieses Jarvis ein.",
             "Ist schon ein anderer Server eingetragen, ändert Jarvis ihn nur mit Root (sonst bitte in der App „Verbindung ändern“).",
             "In der App unter Einstellungen › Verbindung ändern.")]
    pts.append(P("einrichten", "system", "Einrichtung vom PC (WLAN, Server)", "warn" if ew else "ok",
                 (f"WLAN „{d['wlan']}“" if d.get("wlan") else "kein WLAN") + " · " + (("Server " + jurl) if jurl else "Jarvis-App " + ("da" if d.get("jarvis") else "fehlt")),
                 " ".join(ew) or "WLAN und Jarvis lassen sich hier jederzeit vom PC aus neu setzen.", [], efx))
    pts.append(P("os", "system", f"{pr.get('ro.product.manufacturer', '')} {pr.get('ro.product.model', '')} ({pr.get('ro.product.device', '')})".strip(), "ok",
                 f"Android {pr.get('ro.build.version.release', '?')}" + (f" · LineageOS {pr['ro.lineage.version']}" if pr.get("ro.lineage.version") else "")
                 + f" · {(d.get('up') or 0) / 86400:.1f} Tage an", "", [f"Build: {pr.get('ro.build.display.id', '')}", f"Sicherheitspatch: {pr.get('ro.build.version.security_patch', '')}",
                                                                     f"Speicher /data: {d.get('df', '')}"]))
    # Sven (22.12.): „Alles muss in der Diagnose klickbar sein.“ Jeder Punkt ohne eigene Behebung bekommt die genaue Prüfung über USB
    for p in pts:
        if not p.get("fixes"):
            p["fixes"] = [dict(_ADB_FX["bericht"], name="Genau prüfen (Abstürze, Neustarts, Wärme, Speicher)")]
    return pts


def adb_scan(serial: str) -> dict:
    d = adb_daten(serial)
    pts = adb_punkte(d)
    pr = d.get("prop") or {}
    c = {k: sum(1 for p in pts if p["status"] == k) for k in ("fehler", "warn", "info", "ok")}
    r = {"titel": f"{pr.get('ro.product.model') or serial} (USB)", "os": f"Android {pr.get('ro.build.version.release', '?')} · über USB", "admin": False,
         "plattform": "android-usb", "punkte": pts, "zeit": time.time(), "version": VERSION, "punktzahl": max(5, 100 - c["fehler"] * 8 - c["warn"] * 3 - c["info"]), "zaehler": c,
         "jdevice": d.get("jdevice") or "", "modell": pr.get("ro.product.model") or "", "geraet_art": pr.get("ro.product.device") or ""}
    _save(BASE / f"adb-{re.sub(r'[^A-Za-z0-9]', '_', serial)}.json", r)
    return r


EINRICHTEN = None  # vom HUD am PC gesetzt: Funktion (serial, "wlan"|"jarvis") -> {"ok", "meldung"} (WLAN/Server kennt nur der PC)


def _rate(serial: str) -> float:
    r = re.findall(r"(?:refreshRate|fps)=([0-9.]+)", _sh(serial, "dumpsys display | grep -m 3 -E 'mActiveSfDisplayMode|mBaseDisplayInfo|refreshRate'", 30))
    return float(r[0]) if r else 0.0



# ---- Echo Spot: eigener Kernel mit 60 Hz (Sven 20.12.). Amazon stellt das INX-Panel im Treiber absichtlich auf 50 Hz, das
# flackert. spot-kernel/ + Workflow spot-kernel.yml bauen denselben Kernel wie das Spot-Image mit 60 Hz (Release spot-kernel).
# Einspielen: Boot-Partition sichern (bleibt am PC), Kernel im Boot-Image tauschen (Header v0), schreiben, prüfen, neu starten,
# Hz messen. Läuft im Hintergrund (Neustart dauert), Stand in spot-kernel-<serial>.json. Zurück: Sicherung zurückschreiben.
SPOT_KERNEL_URL = "https://github.com/Kirakodo/Jarvis_AMP/releases/download/spot-kernel/"
HOLEN = None  # vom HUD gesetzt: Funktion (url) -> bytes (mit Zertifikats-Selbstheilung); sonst urllib


def _holen(url: str) -> bytes:
    if HOLEN:
        return HOLEN(url)
    import urllib.request  # noqa: PLC0415
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Jarvis"}), timeout=120) as r:  # noqa: S310
        return r.read()


def bootimg_kernel_tauschen(alt: bytes, kernel: bytes) -> bytes:
    """Android-Boot-Image (Header v0/v1/v2) mit neuem Kernel; Ramdisk, second, Befehlszeile bleiben. Hat der alte Kernel einen
    MediaTek-Kopf (0x58881688), bekommt der neue denselben mit neuer Größe. Reine Funktion (testbar)."""
    import hashlib  # noqa: PLC0415
    import struct  # noqa: PLC0415
    if alt[:8] != b"ANDROID!":
        raise ValueError("Kein Android-Boot-Image (ANDROID! fehlt).")
    ksz, kaddr, rsz, raddr, ssz, saddr, taddr, page, hver = struct.unpack_from("<9I", alt, 8)
    if page not in (2048, 4096, 16384) or hver > 2:
        raise ValueError(f"Unbekanntes Boot-Image (Seite {page}, Version {hver}).")
    def rnd(n):
        return (n + page - 1) // page * page
    off_k = page
    off_r = off_k + rnd(ksz)
    off_s = off_r + rnd(rsz)
    k_alt, ramdisk, second = alt[off_k:off_k + ksz], alt[off_r:off_r + rsz], alt[off_s:off_s + ssz]
    if len(ramdisk) != rsz:
        raise ValueError("Boot-Image ist abgeschnitten.")
    if hver > 0:
        raise ValueError("Boot-Image Version 1/2 (mit DTBO/DTB) wird hier nicht umgebaut.")
    if k_alt[:4] == struct.pack("<I", 0x58881688):
        kernel = k_alt[:4] + struct.pack("<I", len(kernel)) + k_alt[8:512] + kernel
    hdr = bytearray(alt[:page])
    struct.pack_into("<I", hdr, 8, len(kernel))
    sha = hashlib.sha1()
    for blob in (kernel, ramdisk, second):
        sha.update(blob)
        sha.update(struct.pack("<I", len(blob)))
    hdr[576:608] = sha.digest().ljust(32, b"\0")          # id (nach magic, 10×u32, name[16], cmdline[512])
    out = bytes(hdr) + kernel.ljust(rnd(len(kernel)), b"\0") + ramdisk.ljust(rnd(rsz), b"\0")
    if ssz:
        out += second.ljust(rnd(ssz), b"\0")
    return out


def _kjob_file(serial: str) -> Path:
    return BASE / f"spot-kernel-{re.sub(r'[^A-Za-z0-9]', '_', serial)}.json"


def _kbackup(serial: str) -> Path:
    return BASE / f"spot-boot-sicherung-{re.sub(r'[^A-Za-z0-9]', '_', serial)}.img"


def _kstand(serial: str, **kw) -> None:
    st = _load(_kjob_file(serial), {}) or {}
    st.update(kw, zeit=time.time())
    _save(_kjob_file(serial), st)


def _boot_part(serial: str) -> str:
    out = _su(serial, "ls /dev/block/by-name/boot /dev/block/platform/*/by-name/boot /dev/block/platform/*/*/by-name/boot 2>/dev/null")
    return next((ln.strip() for ln in out.splitlines() if ln.strip().endswith("/boot")), "")


def _hochfahren(serial: str, sek: int = 180) -> bool:
    end = time.time() + sek
    time.sleep(10)
    while time.time() < end:
        if _sh(serial, "getprop sys.boot_completed", 10).strip() == "1":
            time.sleep(5)
            return True
        time.sleep(5)
    return False


def _kernel_lauf(serial: str, zurueck: bool) -> None:
    try:
        part = _boot_part(serial)
        if not part:
            raise RuntimeError("Boot-Partition nicht gefunden.")
        bak = _kbackup(serial)
        if zurueck:
            if not bak.is_file():
                raise RuntimeError("Am PC gibt es keine Sicherung des alten Kernels.")
            neu = bak.read_bytes()
        else:
            _kstand(serial, status="laeuft", schritt="Kernel mit 60 Hz laden", prozent=10)
            ver = _holen(SPOT_KERNEL_URL + "kernel-version.txt").decode().strip()
            uname = _sh(serial, "uname -r").strip()
            if ver != uname:
                raise RuntimeError(f"Der neue Kernel ({ver}) passt nicht zum Spot-System ({uname}). Abgebrochen, nichts geändert.")
            kern = _holen(SPOT_KERNEL_URL + "Image.gz-dtb")
            import hashlib  # noqa: PLC0415
            soll = _holen(SPOT_KERNEL_URL + "Image.gz-dtb.sha256").decode().split()[0]
            if hashlib.sha256(kern).hexdigest() != soll:
                raise RuntimeError("Prüfsumme des Kernels stimmt nicht. Abgebrochen, nichts geändert.")
            _kstand(serial, schritt="Alten Kernel sichern", prozent=30)
            _su(serial, f"dd if={part} of=/sdcard/jarvis-boot-alt.img bs=1048576 2>/dev/null; chmod 644 /sdcard/jarvis-boot-alt.img", 120)
            tmp = BASE / f"boot-{re.sub(r'[^A-Za-z0-9]', '_', serial)}.tmp"
            code, out = _adb(serial, "pull", "/sdcard/jarvis-boot-alt.img", str(tmp), timeout=180)
            if code != 0 or not tmp.is_file():
                raise RuntimeError("Sicherung ließ sich nicht auf den PC holen: " + out[-160:])
            alt = tmp.read_bytes()
            if not bak.is_file():          # die erste Sicherung (Original) bleibt immer erhalten
                os.replace(tmp, bak)
            else:
                tmp.unlink()
            neu = bootimg_kernel_tauschen(alt, kern)
            psize = int((_su(serial, f"blockdev --getsize64 {part}").strip() or "0").split()[0] or 0)
            if psize and len(neu) > psize:
                raise RuntimeError("Neues Boot-Image ist größer als die Boot-Partition. Abgebrochen, nichts geändert.")
        _kstand(serial, schritt="Kernel schreiben", prozent=55)
        img = BASE / f"boot-neu-{re.sub(r'[^A-Za-z0-9]', '_', serial)}.img"
        img.write_bytes(neu)
        code, out = _adb(serial, "push", str(img), "/sdcard/jarvis-boot-neu.img", timeout=180)
        if code != 0:
            raise RuntimeError("Übertragen fehlgeschlagen: " + out[-160:])
        import hashlib  # noqa: PLC0415
        h = hashlib.sha256(neu).hexdigest()
        _su(serial, f"dd if=/sdcard/jarvis-boot-neu.img of={part} bs=1048576 conv=fsync 2>/dev/null; sync", 120)
        zur = _su(serial, f"head -c {len(neu)} {part} | sha256sum", 120).split()
        if not zur or zur[0] != h:
            raise RuntimeError("Nach dem Schreiben stimmt die Boot-Partition nicht. Bitte NICHT neu starten, Jarvis spielt sofort "
                               "„Alten Kernel zurückspielen“ ein.")
        _kstand(serial, schritt="Neu starten und Hz messen", prozent=75)
        _adb(serial, "reboot", timeout=30)
        _adb(serial, "wait-for-device", timeout=240)
        ok = _hochfahren(serial)
        if ok:
            _adb(serial, "root", timeout=20)
            _adb(serial, "wait-for-device", timeout=60)
        hz = _rate(serial) if ok else 0.0
        if zurueck:
            _kstand(serial, status="fertig", prozent=100, hz=hz, schritt="", meldung=f"Alter Kernel ist wieder drin ({hz:g} Hz).")
        elif ok:
            _kstand(serial, status="fertig", prozent=100, hz=hz, schritt="",
                    meldung=(f"Kernel mit 60 Hz läuft: Display jetzt {hz:g} Hz. Flackert es noch?" if hz >= 58 else
                             f"Neuer Kernel läuft, aber das Display meldet {hz:g} Hz."))
        else:
            _kstand(serial, status="fehler", prozent=100, schritt="",
                    meldung="Der Spot meldet sich nach dem Neustart nicht. Bleibt das Bild schwarz: Strom ab, Spot in TWRP starten "
                            "(Vol+ halten, Strom an), dann hier „Alten Kernel zurückspielen“ (geht auch in TWRP über USB).")
    except Exception as e:  # noqa: BLE001
        _kstand(serial, status="fehler", prozent=100, schritt="", meldung=str(e)[:400])


def _kernel_start(serial: str, zurueck: bool) -> dict:
    st = _load(_kjob_file(serial), {}) or {}
    if st.get("status") == "laeuft" and time.time() - st.get("zeit", 0) < 900:
        return {"fehler": "Läuft schon: " + str(st.get("schritt", ""))}
    if not ("uid=0" in _su(serial, "id")):
        return {"fehler": "Braucht Root über USB. Bitte zuerst „Beleuchtung direkt im Treiber auf Maximum“ drücken (schaltet Root ein), dann nochmal."}
    if _sh(serial, "getprop ro.product.device").strip().lower() not in ("rook", "lineage_rook", "twrp_rook", "omni_rook"):
        return {"fehler": "Dieser Kernel ist nur für den Echo Spot (1. Gen., rook)."}
    if not SCHUTZ:
        return {"fehler": "Das geht nur am Jarvis-PC, an dem der Echo Spot per USB hängt (Geräteschutz fehlt)."}
    try:
        SCHUTZ(serial)
    except Exception as e:  # noqa: BLE001 - ohne bestandene Prüfung wird nichts geschrieben
        return {"fehler": str(e)[:300]}
    _kstand(serial, status="laeuft", schritt="Startet", prozent=1, meldung="")
    threading.Thread(target=_kernel_lauf, args=(serial, zurueck), daemon=True).start()
    return {"ok": True, "meldung": ("Alter Kernel wird zurückgespielt" if zurueck else "Kernel mit 60 Hz wird eingespielt")
            + ". Das dauert 2–4 Minuten, der Spot startet dabei neu. Danach „Neu prüfen“ drücken."}

_ADB_FX = {
    "killall": F("killall", "Hintergrund-Apps beenden", "gering", "Beendet alle Apps im Hintergrund (am kill-all). Jarvis bleibt offen.",
                 "Andere Apps starten beim nächsten Öffnen neu.", "Nicht nötig."),
    "trim": F("trim", "Zwischenspeicher aller Apps leeren", "gering", "Lässt Android die Caches aller Apps leeren (pm trim-caches). Keine Daten, keine Einstellungen.",
              "Bilder und Vorschauen laden beim nächsten Öffnen neu.", "Nicht nötig (nur Zwischenspeicher)."),
    "dimmen": F("dimmen", "Helligkeit auf 40 % (weniger Wärme)", "gering", "Stellt die Helligkeit fest auf 40 %. Das Display ist die größte Wärmequelle.",
                "Das Bild ist dunkler.", "Rückgängig mit dem Helligkeitsregler."),
    "jarvisneu": F("jarvisneu", "Jarvis-App neu starten", "gering", "Beendet die Jarvis-App und startet sie sofort wieder.", "Jarvis ist etwa 5 Sekunden weg.", "Nicht nötig."),
    "doze": F("doze", "Jarvis von Akku-Optimierung ausnehmen", "gering",
              "Trägt Jarvis in die Ausnahme-Liste ein (dumpsys deviceidle whitelist), damit Android Jarvis im Ruhezustand nicht anhält.",
              "Etwas mehr Stromverbrauch.", "Rückgängig: dumpsys deviceidle whitelist -de.devsven.jarvis."),
    "logclear": F("logclear", "Protokolle leeren und neu beobachten", "gering",
                  "Leert die Android-Protokolle. Was bei der nächsten Prüfung wieder drinsteht, ist ein echter, aktueller Fehler.",
                  "Alte Einträge sind danach weg (sie werden vorher am PC gesichert).", "Kopie in den Diagnose-Ordner am PC."),
    "bericht": F("bericht", "Abstürze prüfen", "gering",
                 "Holt Neustart-Gründe, Abstürze, Temperatur, Speicher und Mikrofon-Stand über USB, deutet sie und behebt, was Jarvis selbst verursacht haben kann.",
                 "Nur lesen (behebt höchstens Jarvis' eigene Änderungen).", "Nicht nötig."),
    "reboot": F("reboot", "Gerät neu starten", "mittel", "Startet das Android-Gerät neu (adb reboot).",
                "Das Gerät ist etwa 1 Minute weg. Hardware-Overlays sind danach wieder an.", "", manuell=True),
}


SCHUTZ = None         # setzt hud_server: wirft einen Fehler, wenn das Gerät nicht der Echo Spot am USB-Kabel ist
ECHO_BERICHT = None   # setzt der Jarvis-PC (hud_server): Absturz-/Neustart-Bericht für Echo/R1 per USB


def adb_fix(serial: str, fid: str) -> dict:
    if fid == "bericht":
        if not ECHO_BERICHT:
            return {"ok": False, "meldung": "Abstürze prüfen geht nur am Jarvis-PC, an dem das Gerät per USB hängt."}
        r = ECHO_BERICHT(serial)
        bf = [x for x in r.get("befunde") or [] if x.get("stufe") in ("bad", "warn")]
        return {"ok": True, "meldung": ("; ".join(x["text"] + (f" → {x['rat']}" if x.get("rat") else "") for x in bf[:5]) or "Nichts Auffälliges.")
                + f" (Rohdaten: {r.get('datei', '')})"}
    if fid == "killall":
        _sh(serial, "am kill-all")
        return {"ok": True, "meldung": "Hintergrund-Apps beendet."}
    if fid == "trim":
        _sh(serial, "pm trim-caches 999G", 120)
        return {"ok": True, "meldung": "Zwischenspeicher aller Apps geleert."}
    if fid == "dimmen":
        _sh(serial, "settings put system screen_brightness_mode 0; settings put system screen_brightness 102")
        return {"ok": True, "meldung": "Helligkeit steht auf 40 %."}
    if fid == "jarvisneu":
        _sh(serial, "am force-stop de.devsven.jarvis; sleep 1; monkey -p de.devsven.jarvis -c android.intent.category.LAUNCHER 1", 40)
        return {"ok": True, "meldung": "Jarvis-App neu gestartet."}
    if fid == "doze":
        out = _sh(serial, "dumpsys deviceidle whitelist +de.devsven.jarvis")
        ok = "Added" in out or "added" in out or not out.strip()
        return {"ok": ok, "meldung": "Jarvis ist von der Akku-Optimierung ausgenommen." if ok else "Ging nicht: " + out[-160:]}
    if fid == "logclear":
        f = BASE / f"adb-protokoll-{re.sub(r'[^A-Za-z0-9]', '_', serial)}-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(_sh(serial, "logcat -d -t 20000", 90) + "\n---- crash ----\n" + _sh(serial, "logcat -d -b crash", 40), encoding="utf-8")
        except OSError:
            pass
        _sh(serial, "logcat -c; logcat -b crash -c")
        return {"ok": True, "meldung": f"Protokolle geleert. Kopie: {f.name}. Bei der nächsten Prüfung siehst du nur noch neue Fehler."}
    if fid in ("wlan", "jarvis"):
        if not EINRICHTEN:
            return {"fehler": "Das geht nur, wenn das Gerät am PC mit Jarvis steckt."}
        return EINRICHTEN(serial, fid)
    if fid == "overlay":
        out = _sh(serial, "service call SurfaceFlinger 1008 i32 1")
        ok = "Parcel" in out and "Error" not in out
        return {"ok": ok, "meldung": "Hardware-Overlays sind aus (bis zum nächsten Neustart). Flackert es noch?" if ok else "Ging nicht: " + out[-160:]}
    if fid == "autobright":
        _sh(serial, "settings put system screen_brightness_mode 0")
        return {"ok": True, "meldung": "Automatische Helligkeit ist aus."}
    if fid == "bright":
        _sh(serial, "settings put system screen_brightness_mode 0; settings put system screen_brightness 128")
        return {"ok": True, "meldung": "Helligkeit steht auf 50 %."}
    if fid == "rate":
        r = max([float(x) for x in re.findall(r"(?:refreshRate|fps)=([0-9.]+)", _sh(serial, "dumpsys display", 40))] or [60.0])
        _sh(serial, f"settings put system peak_refresh_rate {r:g}; settings put system min_refresh_rate {r:g}")
        return {"ok": True, "meldung": f"Bildwiederholrate steht fest auf {r:g} Hz."}
    if fid == "audiorestart":
        _su(serial, "setprop ctl.restart audioserver 2>/dev/null || killall audioserver")
        return {"ok": True, "meldung": "Ton-Dienst neu gestartet. Kommt der Fehler wieder, ist es meist harmlos (nur bei Aussetzern wichtig)."}
    if fid == "sfrestart":
        _su(serial, "setprop ctl.restart surfaceflinger 2>/dev/null || (stop surfaceflinger; start surfaceflinger)")
        time.sleep(4)
        return {"ok": True, "meldung": "Bild-Dienst neu gestartet. Flackert es noch?"}
    if fid == "dispinfo":
        rep = _su(serial, "cat /proc/cmdline; echo ---; ls /sys/kernel/debug 2>/dev/null | grep -iE 'mtkfb|disp|ddp|dri|lcm|dsi'; echo ---; "
                          "ls /sys/class/graphics/fb0 2>/dev/null; echo ---; cat /sys/class/graphics/fb0/modes 2>/dev/null; echo ---; "
                          "dmesg | grep -iE 'lcm|lcd|dsi|panel|fps|vfp|hfp' | head -60", 60)
        f = BASE / f"adb-display-{re.sub(r'[^A-Za-z0-9]', '_', serial)}.txt"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(rep, encoding="utf-8")
        kurz = [ln for ln in rep.splitlines() if re.search(r"lcm|panel|fps", ln, re.I)][:3]
        return {"ok": bool(rep.strip()), "meldung": f"Display-Treiber ausgelesen, Bericht: {f}" + ("\n" + "\n".join(kurz) if kurz else "")}
    if fid == "hz60":
        vorher = _rate(serial)
        disp = _sh(serial, "dumpsys display", 40)
        modes = re.findall(r"\{id=(\d+), width=\d+, height=\d+, fps=([0-9.]+)", disp)
        schritte = []
        m60 = [i for i, f_ in modes if abs(float(f_) - 60) < 2]
        if m60:
            _sh(serial, f"settings put system min_refresh_rate 60; settings put system peak_refresh_rate 60; service call SurfaceFlinger 1035 i32 {m60[0]}")
            schritte.append("Android-Anzeigemodus 60 Hz gesetzt")
        else:
            schritte.append(f"Android kennt nur {', '.join(f_ for _, f_ in modes) or '?'} Hz, keinen 60-Hz-Modus")
        # MediaTek-Treiber (inoffiziell): dynamische Bildrate, falls der Kernel sie anbietet
        for node, val in (("/sys/kernel/debug/mtkfb", "dynfps:60"), ("/sys/kernel/debug/mtkfb", "fps:60"),
                          ("/sys/class/graphics/fb0/dynamic_fps", "60"), ("/sys/devices/platform/mtkfb/fps", "60")):
            if _su(serial, f"[ -w {node} ] && echo {val} > {node} && echo OK").strip().endswith("OK"):
                schritte.append(f"Treiber: {val} → {node}")
        time.sleep(2)
        nachher = _rate(serial)
        ok = nachher >= 58
        return {"ok": ok, "meldung": (f"Bildwiederholrate jetzt {nachher:g} Hz (vorher {vorher:g} Hz). Flackert es noch?" if ok else
                                      f"60 Hz ließ sich ohne anderen Kernel nicht einstellen (weiter {nachher:g} Hz). " + "; ".join(schritte)
                                      + ". Nächster Schritt: „Display-Treiber auslesen“, damit ein Kernel mit 60 Hz gebaut werden kann.")}
    if fid in ("kernel60", "kernelalt"):
        return _kernel_start(serial, fid == "kernelalt")
    if fid == "maxbright":
        _sh(serial, "settings put system screen_brightness_mode 0; settings put system screen_brightness 255; cmd display set-brightness 1.0 2>/dev/null")
        return {"ok": True, "meldung": "Helligkeit steht fest auf 100 % (ohne Dimmen). Flackert es noch?"}
    if fid == "blmax":
        bl = _bl_daten(serial)
        if not bl["bl"]:
            return {"fehler": "Keine Hintergrundbeleuchtung im Kernel gefunden."}
        if not bl["root"]:
            return {"fehler": "Root ließ sich über USB nicht einschalten. Bitte Spot neu starten und nochmal; hilft das nicht, kann dieses Image kein Root."}
        b = bl["bl"][0]
        _su(serial, f"echo {b['max']} > {b['pfad']}/brightness")
        neu = _su(serial, f"cat {b['pfad']}/brightness").strip()
        ok = neu == str(b["max"])
        return {"ok": ok, "meldung": f"Beleuchtung steht direkt im Treiber auf {neu} von {b['max']}. Flackert es noch?" if ok else f"Der Treiber nimmt den Wert nicht an (steht auf {neu})."}
    if fid == "cabc":
        bl = _bl_daten(serial)
        if not bl["cabc"]:
            return {"fehler": "Dieses Display hat keinen CABC-Schalter im Kernel."}
        if not bl["root"]:
            return {"fehler": "Root ließ sich über USB nicht einschalten. Bitte Spot neu starten und nochmal; hilft das nicht, kann dieses Image kein Root."}
        for c in bl["cabc"]:
            _su(serial, f"echo 0 > {c['pfad']}")
        neu = [_su(serial, f"cat {c['pfad']}").strip() for c in bl["cabc"]]
        ok = all(x in ("0", "off", "") for x in neu)
        return {"ok": ok, "meldung": "CABC ist aus. Flackert es noch?" if ok else f"CABC ließ sich nicht abschalten ({', '.join(neu)})."}
    if fid == "blcool":
        bl = _bl_daten(serial)
        if not bl.get("blcool"):
            return {"fehler": "Dieses Gerät hat keine Wärme-Drossel für die Beleuchtung."}
        if not bl["root"]:
            return {"fehler": "Root ließ sich über USB nicht einschalten. Bitte Gerät neu starten und nochmal; hilft das nicht, kann dieses Image kein Root."}
        for c in bl["blcool"]:
            # levels: „Index Helligkeit“, Index 0–11 (THERMAL_MAX_TRIPS, der Treiber prüft die Grenze)
            _su(serial, "; ".join(f"echo \"{i} 255\" > {c['pfad']}/levels" for i in range(12)) + f"; echo 0 > {c['pfad']}/cur_state")
        neu = _waerme_daten(serial)["blcool"]
        rest = sorted({x for c in neu for x in (c.get("stufen") or []) if x < 255})
        ok = not rest
        return {"ok": ok, "meldung": "Wärme-Drossel der Beleuchtung ist aus (alle Stufen 255). Flackert es noch?" if ok
                else f"Der Kernel nimmt nicht alle Stufen an (noch {rest})."}
    if fid == "alle":
        teile = []
        for f_ in ("overlay", "autobright", "maxbright", "rate", "blmax", "cabc"):
            try:
                r = adb_fix(serial, f_)
            except Exception as e:  # noqa: BLE001
                r = {"fehler": str(e)}
            teile.append(("✓ " if r.get("ok") else "– ") + (r.get("meldung") or r.get("fehler") or f_).replace(" Flackert es noch?", ""))
        return {"ok": True, "meldung": "\n".join(teile) + "\nFlackert es noch? Wenn ja, ist es sehr wahrscheinlich die Hardware (Beleuchtung im Display)."}
    if fid == "reboot":
        code, out = _adb(serial, "reboot", timeout=30)
        return {"ok": code == 0, "meldung": "Das Gerät startet neu." if code == 0 else out[-160:]}
    return {"fehler": "Diese Reparatur gibt es hier nicht."}


def adb_handle(serial: str, a: dict) -> dict:
    """Wie handle(), aber für ein Android-Gerät am USB (Diagnose-Fenster: letzte | scan | beheben)."""
    if not re.fullmatch(r"[A-Za-z0-9_.:\-]{2,64}", serial or ""):
        return {"fehler": "Ungültiges Gerät"}
    akt = str(a.get("aktion") or "letzte")
    f = BASE / f"adb-{re.sub(r'[^A-Za-z0-9]', '_', serial)}.json"
    if akt == "letzte":
        # Sven 20.12.: „Diagnose gibt mir keine Fehlerbehebung“: das Fenster zeigte die alte Prüfung von vor dem Update, ohne die
        # neuen Behebungen (z. B. Kernel mit 60 Hz). Ältere Prüfung -> neu prüfen (wie am PC, PR #354).
        alt = _load(f)
        return alt if alt and int(alt.get("version") or 0) >= VERSION else adb_scan(serial)
    if akt == "scan":
        return adb_scan(serial)
    if akt == "beheben":
        r = adb_fix(serial, str(a.get("fix") or ""))
        if r.get("ok") and str(a.get("fix")) != "reboot":
            try:
                last_ = adb_scan(serial)
                r["punkt"] = next((p for p in last_["punkte"] if p["id"] == a.get("punkt")), None)
            except Exception:  # noqa: BLE001
                pass
        return r
    if akt == "plan":   # „Sichere Punkte beheben“: nacheinander, dann neu prüfen
        done = []
        for st in (a.get("schritte") or [])[:20]:
            fx = str((st or {}).get("fix") or "")
            if fx == "reboot":
                continue
            r = adb_fix(serial, fx)
            done.append({"punkt": st.get("punkt"), "fix": fx, "name": fx, "titel": str(st.get("punkt") or ""), "ok": bool(r.get("ok")),
                         "status": "fertig" if r.get("ok") else "fehler", "ergebnis": r.get("meldung") or r.get("fehler", "")})
        res = adb_scan(serial)
        res["plan"] = {"fertig": True, "schritte": done}
        res["meldung"] = f"{sum(1 for x in done if x['ok'])} von {len(done)} Reparaturen erledigt."
        return res
    if akt in ("sicherungen",):
        return {"sicherungen": []}
    if akt == "admin":
        return {"admin": False, "helfer": False}
    return {"fehler": f"Diese Aktion gibt es über USB nicht: {akt}"}


# ---- Fehlerprotokolle: je Fehlerart eine echte Behebung statt nur „Ereignisanzeige öffnen“ (Sven 19.12.)
EV_FIXED = BASE / "ev-behoben.json"   # {"Provider|Id": Zeitpunkt der Behebung}: ältere Einträge zählen danach nicht mehr
_EV_HARMLOS = {("Service Control Manager", 7043): "Ein Dienst brauchte beim Herunterfahren zu lange. Einzeln harmlos, Windows beendet ihn dann selbst.",
               ("OVRServiceLauncher", 0): "Meldung des Oculus/Meta-Quest-Dienstes. Stört nur, wenn du die Brille nutzt."}
_SVC_IDS = {7000, 7001, 7009, 7011, 7022, 7023, 7024, 7031, 7034, 7038, 7043}


def _ev_key(e: dict) -> str:
    return f"{e.get('p')}|{int(e.get('id') or 0)}"


def _ev_svc(e: dict, svcmap: dict) -> dict | None:
    """Welcher Dienst ist gemeint? Aus den Event-Parametern oder dem Text, abgeglichen mit der Dienstliste."""
    cands = [str(x) for x in _lst(e.get("a"))]
    cands += re.findall(r'["„“]([^"„“”]{2,80})["”“]', str(e.get("m") or "")) + re.findall(r"\(([A-Za-z0-9_.\-]{2,60})\)", str(e.get("m") or ""))
    for c in cands:
        x = svcmap.get(c.strip().lower())
        if x:
            return x
    return None


def _svc_win(x: dict) -> bool:
    """Gehört der Dienst zu Windows selbst? Die werden nie abgeschaltet."""
    pth = str(x.get("p") or "").lower()
    return not pth or "\\windows\\" in pth or "svchost" in pth or pth.startswith("system32") or pth.startswith("\\systemroot")


def ev_punkt(ev: list, svcall: list, corprof: dict, behoben: dict) -> dict:
    """Punkt „Fehlerprotokolle“ mit passenden Reparaturen je Fehlerart (reine Funktion, testbar)."""
    svcmap: dict = {}
    for x in svcall or []:
        svcmap[str(x.get("n") or "").lower()] = x
        svcmap[str(x.get("d") or "").lower()] = x
    seit = {k: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(float(v))) for k, v in (behoben or {}).items() if isinstance(v, (int, float))}
    ev = [e for e in ev or [] if not (_ev_key(e) in seit and str(e.get("t") or "") <= seit[_ev_key(e)])]
    groups: dict = {}
    for e in ev:
        key = (e.get("p"), int(e.get("id") or 0))
        if key in _EV_NAMES and _EV_NAMES[key] is None:
            continue
        groups.setdefault(key, []).append(e)
    crit_keys = {k for k in groups if k in _EV_NAMES and _EV_NAMES[k] and k[0] in ("Microsoft-Windows-Kernel-Power", "EventLog", "BugCheck", "disk", "Ntfs", "Microsoft-Windows-Ntfs",
                                                                                     "Microsoft-Windows-WHEA-Logger", "Microsoft-Windows-WER-SystemErrorReporting")}
    ordered = sorted(groups.items(), key=lambda kv: (kv[0] not in crit_keys, -len(kv[1])))
    det = [f"{len(v)}× {_EV_NAMES.get(k) or k[0]} ({k[0]} {k[1]})" + (f": {v[0].get('m')[:140]}" if not _EV_NAMES.get(k) and v[0].get("m") else "") for k, v in ordered[:14]]
    fx: list = []
    why: list = []
    ids: set = set()

    def add(f):
        if f["id"] not in ids and len(fx) < 18:
            ids.add(f["id"])
            fx.append(f)
    svcs: dict = {}   # Dienstname -> (Dienst, Event-Ids, Zahl, Keys)
    for (prov, eid), lst in ordered:
        key = f"{prov}|{eid}"
        if (prov, eid) in _EV_HARMLOS:
            why.append(f"{prov} {eid}: {_EV_HARMLOS[(prov, eid)]}")
        if (prov == "Service Control Manager" and eid in _SVC_IDS and eid != 7043) or (prov == "Microsoft-Windows-DistributedCOM" and eid == 10005):
            for e in lst:
                x = _ev_svc(e, svcmap)
                if prov == "Microsoft-Windows-DistributedCOM" and len(_lst(e.get("a"))) > 1:
                    nm = str(_lst(e.get("a"))[1])
                    if nm.lower() == "gamingservices" or "gaming" in str(e.get("m") or "").lower():
                        add(F("gaming", "Xbox Gaming Services neu installieren", "mittel",
                              "Installiert die Microsoft-App „Gaming Services“ frisch aus dem Microsoft Store (winget). Behebt DCOM-Fehler 10005 mit „GamingServices“, "
                              "wenn der Dienst kaputt oder nur halb deinstalliert ist.",
                              "Spiele aus dem Game Pass/Xbox-App starten während der Installation nicht. Dauert 1–3 Minuten, braucht Internet.",
                              "Rückgängig: Einstellungen › Apps › Gaming Services deinstallieren.", evkey=key, dauer="1–3 Minuten"))
                        why.append("DCOM 10005 (GamingServices): Windows wollte den Xbox-Dienst „Gaming Services“ starten, der kaputt oder nicht (mehr) installiert ist.")
                if x:
                    v = svcs.setdefault(x["n"], [x, set(), 0, set()])
                    v[1].add(eid)
                    v[2] += 1
                    v[3].add(key)
        if prov == ".NET Runtime" and eid == 1022:
            if corprof:
                add(F("netprof", "Verwaiste .NET-Profiler-Einträge entfernen", "mittel",
                      "Löscht die Umgebungsvariablen COR_ENABLE_PROFILING/COR_PROFILER… (" + ", ".join(sorted(k.split("|")[1] for k in corprof)) + "). "
                      "Sie gehören zu einem Mess-/Überwachungsprogramm, dessen Profiler-DLL fehlt, und lassen .NET-Programme Fehler 1022 melden.",
                      "Nutzt du ein Programm, das .NET-Programme überwacht (z. B. Dynatrace, New Relic, AppDynamics), misst es danach nicht mehr.",
                      "Die Umgebungsvariablen werden vorher gesichert (Reiter Sicherungen, zurückholbar).", admin=any(k.startswith("Machine|") for k in corprof), evkey=key))
                why.append(".NET 1022: Ein Profiler (Umgebungsvariable COR_PROFILER) ist eingetragen, lässt sich aber nicht laden.")
            else:
                why.append(".NET 1022: Ein Programm hat einen .NET-Profiler angefordert, der fehlt. Kommt das selten, ist es harmlos.")
        if prov == "Microsoft-Windows-TPM-WMI" and eid in (1801, 1796, 1795):
            add(F("sbcert", "Secure-Boot-Zertifikate aktualisieren (Microsoft-Weg)", "hoch",
                  "Startet die offizielle Windows-Aktualisierung der Secure-Boot-Zertifikate (Microsoft 2023 CA, AvailableUpdates = 0x5944, Aufgabe "
                  "„Secure-Boot-Update“). Die alten Zertifikate laufen 2026 ab, danach bekommt der Start keine Sicherheits-Updates mehr.",
                  "Schreibt in die Secure-Boot-Datenbank der Firmware. Danach zweimal neu starten. Ist BitLocker an, kann einmal der Wiederherstellungsschlüssel "
                  "gefragt werden: vorher bereitlegen (aka.ms/myrecoverykey). Sehr alte Firmware kann das Schreiben ablehnen (dann BIOS-Update).",
                  "Lässt sich nicht zurücknehmen (Firmware). Windows legt den Stand im Ereignisprotokoll ab (Ereignis 1808 = fertig).",
                  admin=True, neustart=True, evkey=key))
            why.append("TPM-WMI 1801: Die Secure-Boot-Zertifikate in der Firmware sind noch nicht auf dem neuen Stand (Microsoft 2023 CA).")
        if prov == "IntelHaxm" or (prov or "").lower().startswith("intelhaxm"):
            add(F("haxm", "Intel HAXM abschalten", "gering",
                  "Schaltet den Treiber-Dienst „IntelHaxm“ ab. HAXM ist veraltet (Intel hat es 2023 eingestellt) und meldet bei jedem Start Fehler, "
                  "weil die Virtualisierung (VT-x) fehlt oder Hyper-V sie belegt. Android-Emulatoren nutzen heute die Windows-Hypervisor-Plattform.",
                  "Ein sehr alter Android-Emulator, der nur HAXM kann, startet danach nicht mehr.",
                  "Rückgängig: Dienst „IntelHaxm“ wieder auf „System“ stellen (Sicherung im Reiter Sicherungen).", admin=True, svc="IntelHaxm", evkey=key))
            add(selbst("vtbios", "Virtualisierung (VT-x) im BIOS einschalten", "bios", [
                "Alles speichern. Dann in Jarvis unter „Windows-Start“ auf „Neustart ins BIOS-Setup“ (oder beim Start die Entf-Taste drücken).",
                "Im BIOS (Gigabyte: Reiter „Tweaker“ › „Advanced CPU Settings“, sonst „Advanced“ › „CPU Configuration“) den Punkt "
                "„Intel Virtualization Technology“ bzw. „VT-x“ auf „Enabled“ stellen.",
                "Mit F10 speichern und neu starten. Sonst im BIOS nichts ändern."], ort="Im BIOS-Setup, Bereich CPU"))
            why.append("IntelHaxm 3/6: HAXM kann ohne VT-x nicht arbeiten.")
    for n, (x, eids, cnt, keys) in sorted(svcs.items(), key=lambda kv: -kv[1][2])[:4]:
        kk = ",".join(sorted(keys))
        win = _svc_win(x)
        nm = x.get("d") or n
        if str(x.get("s")) != "Disabled" and str(x.get("st")) != "Running" and x.get("ex") is not False:
            add(F(f"svcstart:{n}", f"Dienst „{nm}“ jetzt starten", "gering", f"Startet den Dienst {n} sofort.", "Keins.", "", admin=True, svc=n, evkey=kk))
        if eids & {7009, 7011, 7000, 7022}:
            add(F(f"svcdelay:{n}", f"„{nm}“ verzögert starten", "gering",
                  f"Stellt {n} auf „Automatisch (verzögerter Start)“. Hilft bei Zeitlimit-Fehlern (7009/7000/7022): der Dienst startet erst, wenn Windows fertig ist.",
                  "Der Dienst ist nach dem Anmelden 1–2 Minuten später da.", "Die alte Starteinstellung wird gesichert (Reiter Sicherungen).", admin=True, svc=n, evkey=kk))
        if str(x.get("s")) == "Disabled":
            add(F(f"svcman:{n}", f"„{nm}“ wieder erlauben (Manuell)", "gering",
                  f"Der Dienst {n} ist deaktiviert, wird aber gebraucht. Stellt ihn auf „Manuell“ (startet nur bei Bedarf).", "Keins.",
                  "Die alte Starteinstellung wird gesichert.", admin=True, svc=n, evkey=kk))
        elif not win and x.get("ex") is False:
            add(F(f"svcoff:{n}", f"Verwaisten Dienst „{nm}“ abschalten", "gering",
                  f"Das Programm des Dienstes fehlt ({str(x.get('p'))[:80]}). Er ist ein Rest eines deinstallierten Programms und schlägt bei jedem Start fehl.",
                  "Keins, das Programm ist schon weg.", "Die alte Starteinstellung wird gesichert.", admin=True, svc=n, evkey=kk))
        elif not win and str(x.get("s")) != "Manual" and not _svc_geschuetzt(n):
            add(F(f"svcman:{n}", f"„{nm}“ nur bei Bedarf starten", "mittel",
                  f"Stellt den Zusatz-Dienst {n} (nicht von Windows) auf „Manuell“. Er startet dann nur, wenn sein Programm ihn braucht.",
                  "Das zugehörige Programm braucht beim ersten Start etwas länger oder meldet sich, falls es den Dienst im Hintergrund braucht (z. B. Update-Dienste).",
                  "Die alte Starteinstellung wird gesichert (Reiter Sicherungen).", admin=True, svc=n, evkey=kk))
        why.append(f"{nm}: {cnt}× Dienst-Fehler ({', '.join(str(i) for i in sorted(eids))})"
                   + ("" if win else " · kein Windows-Dienst") + (" · Programm fehlt" if x.get("ex") is False else ""))
    covered = {"Service Control Manager", "Microsoft-Windows-DistributedCOM", ".NET Runtime", "Microsoft-Windows-TPM-WMI", "IntelHaxm"}
    n_s = 0
    for (prov, eid), lst in ordered:
        if prov in covered or (prov, eid) in _EV_HARMLOS or (prov, eid) in crit_keys or n_s >= 3:
            continue
        n_s += 1
        add(F(f"such:{n_s}", f"Lösung suchen: {prov} {eid}", "gering", f"Sucht im Netz nach bewährten Lösungen für „{prov}“ Ereignis {eid} und zeigt sie mit Quelle.",
              "Keins (nur lesen).", "", suche=f"Windows Ereignis {eid} {prov} {str(lst[0].get('m') or '')[:80]} Lösung", evkey=f"{prov}|{eid}"))
    if ev:
        add(F("gesehen", "Alte Einträge als erledigt markieren", "gering",
              "Blendet die jetzigen Einträge aus. Kommt ein Fehler danach wieder, erscheint er neu: so siehst du, ob eine Behebung gewirkt hat.",
              "Keins (das Windows-Protokoll bleibt unverändert).", "", evkey=",".join(sorted({_ev_key(e) for e in ev}))))
    add(F("viewer", "Ereignisanzeige öffnen", "gering", "Öffnet die Windows-Ereignisanzeige.", "Keins.", ""))
    st = "fehler" if crit_keys else "warn" if len(ev) > 50 else "info" if ev else "ok"
    return P("ev", "system", "Fehlerprotokolle (7 Tage)", st,
             (" · ".join(f"{len(groups[k])}× {_EV_NAMES[k]}" for k in list(crit_keys)[:2]) if crit_keys else f"{len(ev)} Fehler-Einträge" if ev else "Keine Fehler"),
             ("Diese Einträge deuten auf Hardware- oder Stromprobleme hin. " if crit_keys else "") + " ".join(why[:6]), det + [f"Bedeutung: {w}" for w in why[6:10]], fx)


def _ev_mark(keys: str) -> None:
    d = _load(EV_FIXED) or {}
    now = time.time()
    for k in str(keys or "").split(","):
        if k and len(d) < 2000:
            d[k] = now
    _save(EV_FIXED, d)


def _svc_mode(name: str) -> str:
    code, out = _run(["sc.exe", "qc", name], 30)
    m = re.search(r"START_TYPE\s*:\s*\d+\s+(\w+)", out)
    delayed = "DELAYED" in out.upper()
    return ("delayed-auto" if delayed else {"AUTO_START": "auto", "DEMAND_START": "demand", "DISABLED": "disabled", "BOOT_START": "boot",
                                            "SYSTEM_START": "system"}.get(m.group(1).upper(), "")) if m else ""


def _adm_svc_cfg(a):
    """Starteinstellung eines Dienstes ändern. Windows-Dienste werden nie abgeschaltet oder auf Manuell gesetzt (außer aus „Deaktiviert“ heraus)."""
    n, mode = str(a.get("name") or ""), str(a.get("mode") or "")
    if not _NAME_RE.match(n) or mode not in ("auto", "delayed-auto", "demand", "disabled", "system", "boot"):
        raise ValueError("Ungültiger Dienst oder Modus")
    if mode in ("system", "boot") and not (n.lower() == "intelhaxm" and a.get("zurueck")):
        raise ValueError("Nicht erlaubt")
    code, out = _run(["sc.exe", "qc", n], 30)
    if code:
        return {"ok": False, "meldung": f"Dienst {n} gibt es nicht."}
    m = re.search(r"BINARY_PATH_NAME\s*:\s*(.+)", out)
    win = _svc_win({"p": (m.group(1).strip() if m else "")})
    old = _svc_mode(n)
    if not a.get("zurueck") and (win and mode == "disabled" or (win and mode == "demand" and old != "disabled")):
        return {"ok": False, "meldung": f"{n} gehört zu Windows und wird nicht abgeschaltet."}
    code, out = _run(["sc.exe", "config", n, "start=", mode], 30)
    weg = ""
    if code and _verweigert(code, out):
        # Sven 20.12.: „Gaming Services nur bei Bedarf starten“ -> „[SC] OpenService FEHLER 5“. Manche Dienste (Gaming Services,
        # Store-/Xbox-Dienste, Defender) schützt Windows auch vor Administratoren. Weitere Wege der Reihe nach:
        # 1. Starteintrag direkt in der Registry, 2. einmalig als SYSTEM (geplante Aufgabe), sonst ehrlich sagen, was geht.
        code, out, weg = _svc_cfg_ausweich(n, mode)
    if mode == "disabled" and code == 0:
        _run(["sc.exe", "stop", n], 30)
    name = {'auto': 'Automatisch', 'delayed-auto': 'Automatisch (verzögert)', 'demand': 'Manuell', 'disabled': 'Deaktiviert'}.get(mode, mode)
    if code == 0:
        return {"ok": True, "alt": old, "meldung": f"Dienst {n}: Start jetzt „{name}“." + (f" (Weg: {weg}, weil Windows den Dienst schützt.)" if weg else "")}
    if _verweigert(code, out):
        _svc_schutz_merken(n)
        return {"ok": False, "geschuetzt": True, "alt": old, "meldung":
                f"Windows schützt den Dienst {n} auch vor Administratoren (Fehler 5: Zugriff verweigert). Ich habe drei Wege versucht "
                f"(Dienst-Verwaltung, Registry, als SYSTEM): keiner darf ihn ändern. Das ist kein Defekt. Was geht: "
                f"1. „Lösung suchen“ zeigt den Weg des Herstellers. 2. „Als erledigt markieren“ blendet die Meldung aus. "
                f"3. Das zugehörige Programm neu installieren oder deinstallieren, wenn du es nicht brauchst. Beim nächsten Prüfen biete ich das Umstellen für {n} nicht mehr an."}
    return {"ok": False, "alt": old, "meldung": out[-200:] or f"Umstellen ging nicht (Code {code})."}


def _verweigert(code: int, out: str) -> bool:
    return code == 5 or bool(re.search(r"FEHLER 5|ERROR 5|FAILED 5|Zugriff verweigert|Access is denied|Access denied", out or "", re.I))


SVC_SCHUTZ = BASE / "dienste-geschuetzt.json"   # Dienste, die Windows vor Änderungen schützt: nicht mehr zum Umstellen anbieten


def _svc_schutz_merken(n: str) -> None:
    d = _load(SVC_SCHUTZ, {}) or {}
    d[n.lower()] = time.time()
    try:
        _save(SVC_SCHUTZ, d)
    except OSError:
        pass


def _svc_geschuetzt(n: str) -> bool:
    return str(n).lower() in (_load(SVC_SCHUTZ, {}) or {})


def _svc_cfg_ausweich(n: str, mode: str) -> tuple[int, str, str]:
    """Starteinstellung ändern, wenn sc.exe mit Fehler 5 scheitert. Rückgabe (Code, Ausgabe, Weg)."""
    start = {"auto": 2, "delayed-auto": 2, "demand": 3, "disabled": 4}.get(mode)
    if start is None:
        return 5, "Zugriff verweigert", ""
    key = rf"HKLM\SYSTEM\CurrentControlSet\Services\{n}"
    c, o = _run(["reg", "add", key, "/v", "Start", "/t", "REG_DWORD", "/d", str(start), "/f"], 20)
    if c == 0:
        _run(["reg", "add", key, "/v", "DelayedAutostart", "/t", "REG_DWORD", "/d", "1" if mode == "delayed-auto" else "0", "/f"], 20)
        if _svc_mode(n) in (mode, "") or mode == "delayed-auto":
            return 0, "", "Registry"
    # Einmalige Aufgabe als SYSTEM: SYSTEM darf viele Dienste ändern, die Administratoren verwehrt sind
    tn = "JarvisDienstStart"
    cmd = f'sc.exe config {n} start= {mode}'
    _run(["schtasks", "/create", "/tn", tn, "/sc", "once", "/st", "23:59", "/sd", "01/01/2099", "/ru", "SYSTEM", "/rl", "HIGHEST", "/tr", cmd, "/f"], 30)
    c2, o2 = _run(["schtasks", "/run", "/tn", tn], 30)
    ok = False
    for _ in range(15):
        time.sleep(1)
        if _svc_mode(n) == mode:
            ok = True
            break
    _run(["schtasks", "/delete", "/tn", tn, "/f"], 30)
    if ok:
        return 0, "", "als SYSTEM"
    return 5, (o or o2 or "Zugriff verweigert"), ""


def _adm_net_prof(a):
    bad = []
    for v in ("COR_ENABLE_PROFILING", "COR_PROFILER", "COR_PROFILER_PATH", "COR_PROFILER_PATH_32", "COR_PROFILER_PATH_64"):
        c, o = _run(["reg", "delete", r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "/v", v, "/f"], 20)
        if c and "nicht" not in o.lower() and "unable" not in o.lower() and "not" not in o.lower():
            bad.append(v)
    return {"ok": not bad, "meldung": "Profiler-Einträge (System) entfernt." if not bad else "Nicht entfernt: " + ", ".join(bad)}


def _adm_sb_cert(a):
    c1, o1 = _run(["reg", "add", r"HKLM\SYSTEM\CurrentControlSet\Control\Secureboot", "/v", "AvailableUpdates", "/t", "REG_DWORD", "/d", "0x5944", "/f"], 20)
    if c1:
        return {"ok": False, "meldung": "Eintrag ging nicht: " + o1[-160:]}
    c2, o2 = _ps(r"Start-ScheduledTask -TaskPath '\Microsoft\Windows\PI\' -TaskName 'Secure-Boot-Update'; 'ok'", 60)
    ok = "ok" in o2
    return {"ok": True, "neustart": True, "meldung": "Secure-Boot-Update ist angestoßen" + ("" if ok else " (die Aufgabe läuft beim nächsten Start)")
            + ". Jetzt zweimal neu starten. Fertig ist es, wenn die Diagnose danach keinen TPM-WMI-1801-Fehler mehr zeigt (Windows meldet 1808)."}


ADMIN_OK.update({"svc_cfg": _adm_svc_cfg, "net_prof": _adm_net_prof, "sb_cert": _adm_sb_cert})


def _do_ev(key: str, pt: dict, fx: dict, opts: dict, raw: dict) -> dict | None:
    """Reparaturen am Punkt „ev“ (Fehlerprotokolle). None = nicht zuständig."""
    if not key.startswith("ev.") or key == "ev.viewer":
        return None
    fb = key.split(".", 1)[1]
    n = str(fx.get("svc") or "")
    mark = lambda r: (_ev_mark(fx.get("evkey", "")) if r.get("ok") else None) or r  # noqa: E731
    if fb == "gesehen":
        _ev_mark(fx.get("evkey", ""))
        return {"ok": True, "meldung": "Die jetzigen Einträge sind ausgeblendet. Was neu kommt, zeigt die nächste Prüfung."}
    if fb == "such":
        return {"ok": True, "suche": fx.get("suche"), "meldung": "Suche nach Lösungen…"}
    if fb in ("svcstart", "svcdelay", "svcman", "svcoff", "haxm"):
        if not _NAME_RE.match(n):
            raise RuntimeError("Dienst unbekannt. Bitte neu prüfen.")
        if fb == "svcstart":
            return mark(_need(admin_call("svc_start", {"namen": [n]})))
        mode = {"svcdelay": "delayed-auto", "svcman": "demand", "svcoff": "disabled", "haxm": "disabled"}[fb]
        old = _svc_mode(n) if IS_WIN else ""
        r = _need(admin_call("svc_cfg", {"name": n, "mode": mode}))
        if r.get("ok"):
            bid = _backup_new(f"Dienst {n}: Starteinstellung", "svc", {"name": n, "mode": r.get("alt") or old})
            r["meldung"] = r.get("meldung", "") + f" Alte Einstellung gesichert ({bid})."
        return mark(r)
    if fb == "netprof":
        bid = _backup_new(".NET-Profiler-Umgebungsvariablen", "registry", {})
        _reg_export(r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment", BACKUP_DIR / bid, 1)
        _reg_export(r"HKCU\Environment", BACKUP_DIR / bid, 2)
        for v in ("COR_ENABLE_PROFILING", "COR_PROFILER", "COR_PROFILER_PATH", "COR_PROFILER_PATH_32", "COR_PROFILER_PATH_64"):
            _run(["reg", "delete", r"HKCU\Environment", "/v", v, "/f"], 20)
        r = _need(admin_call("net_prof", {})) if fx.get("admin") else {"ok": True, "meldung": "Profiler-Einträge entfernt."}
        r["meldung"] = r.get("meldung", "") + " Programme, die schon laufen, merken es erst nach dem Neustart."
        return mark(r)
    if fb == "sbcert":
        r = _need(admin_call("sb_cert", {}))
        return mark(r)
    if fb == "gaming":
        code, out = _run(["winget", "install", "--id", "9MWPM2CQNLHN", "-s", "msstore", "--accept-package-agreements", "--accept-source-agreements",
                          "--force"], 600)
        ok = code == 0 or "installiert" in out.lower() or "installed" in out.lower()
        return mark({"ok": ok, "meldung": "Gaming Services sind frisch installiert." if ok else "Installation ging nicht: " + out[-200:]})
    if fb == "vtbios":
        return {"ok": True, "manuell": True, "meldung": "Beim nächsten Start ins BIOS: „Intel Virtualization Technology“ auf Enabled, mit F10 speichern. "
                                                         "Den Neustart ins BIOS kann Jarvis unter „Windows-Start“ auslösen."}
    return None


def _selbst_batterie(brd: str, lap: bool) -> dict:
    if lap:
        return selbst("batterie", "BIOS-Batterie tauschen lassen (Laptop)", "cmos", [
            "Bei Laptops sitzt die BIOS-Batterie innen, oft unter Tastatur oder Kühler, manchmal fest verlötet.",
            "Am besten vom Hersteller-Service oder einer Werkstatt tauschen lassen (dauert meist 15 Minuten).",
            "Danach im BIOS Uhrzeit und Startreihenfolge neu setzen (Jarvis: „Neustart ins BIOS-Setup“)."], ort="Im Laptop, Lage je nach Modell")
    return selbst("batterie", "BIOS-Batterie (CR2032) tauschen", "cmos", [
        "Neue Knopfzelle CR2032 besorgen (3 V, Drogerie/Baumarkt, ca. 2 €).",
        "PC herunterfahren, Schalter hinten am Netzteil auf 0 stellen, Stromkabel ziehen. 10 Sekunden den Einschaltknopf drücken (Reststrom).",
        "Seitenwand links abnehmen (meist 2 Schrauben hinten). Vorher ein Heizungsrohr anfassen (statische Ladung).",
        "Die runde silberne Batterie auf dem Mainboard suchen (Aufdruck BAT, meist unter oder zwischen den Grafikkarten-Steckplätzen). "
        "Liegt die Grafikkarte darüber, die Karte vorher ausbauen.",
        "Mit dem Fingernagel oder einem kleinen Plastikteil die Haltefeder zur Seite drücken, die Batterie springt heraus.",
        "Neue Batterie mit dem Plus (+, Schrift) nach oben einsetzen, bis sie einrastet.",
        "Seitenwand zu, Strom an, PC starten. Im BIOS (Entf-Taste beim Start) Uhrzeit, Datum und Startreihenfolge setzen (Windows Boot Manager auf 1), mit F10 speichern."],
        ort=(f"Mainboard {brd}: Bauteil „BAT“, genaue Stelle im Handbuch (Kapitel Board-Layout)" if brd else "Auf dem Mainboard, Bauteil „BAT“"),
        url=("https://www.google.com/search?q=" + re.sub(r"\s+", "+", f"{brd} manual board layout BAT battery")) if brd else "")


def _selbst_strom() -> dict:
    return selbst("strom", "Stromversorgung prüfen", "strom", [
        "Stromkabel des PCs direkt in eine Wandsteckdose stecken (ohne Mehrfachsteckdose/Verlängerung), zum Test ein paar Tage so lassen.",
        "Kabel am Netzteil hinten fest eindrücken, Schalter am Netzteil auf I.",
        "Geht der PC trotzdem plötzlich aus, vor allem bei Spielen/Last: Netzteil ist zu schwach oder alt (Fachhändler prüfen lassen).",
        "Hängt der PC an einer Steckdosenleiste mit Schalter/Überspannungsschutz: diese tauschen."], ort="Hinten am PC (Netzteil) und an der Steckdose")


def _selbst_luefterkurve(brd: str) -> dict:
    gb = "gigabyte" in brd.lower() or "aorus" in brd.lower()
    return selbst("kurve", "Lüfterkurve im BIOS anpassen", "luefter", [
        "Alles speichern. In Jarvis „Windows-Start“ › „Neustart ins BIOS-Setup“ (oder beim Start Entf drücken).",
        ("Gigabyte: F6 drücken (Smart Fan 6) bzw. Reiter „Smart Fan“." if gb else "Den Bereich „Smart Fan“, „Q-Fan“ oder „Hardware Monitor › Fan Control“ öffnen."),
        "CPU-Lüfter: Modus „PWM“ (4-Pin-Kabel) bzw. „Voltage“ (3-Pin). Kurve z. B. 30 % bis 40 °C, 50 % bei 60 °C, 80 % bei 75 °C, 100 % ab 85 °C.",
        "Gehäuselüfter (SYS_FAN): Quelle „CPU“ oder „Mainboard/PCH“, ähnliche Kurve, etwas leiser.",
        "„Fan Fail Warning“ für den CPU-Lüfter einschalten. Mit F10 speichern, danach in Jarvis neu prüfen."],
        ort="Im BIOS-Setup, Bereich Lüfter")


_RAILS = [("12 V", re.compile(r"(?<![\d.])\+?12\s*v|12v", re.I), 12.0), ("5 V", re.compile(r"(?<![\d.])\+?5\s*v(?!sb)", re.I), 5.0),
          ("3,3 V", re.compile(r"\+?3[.,]3\s*v(?!sb)", re.I), 3.3)]
_NICHT_MESSBAR = ("Nicht per Software messbar: Netzteil-Qualität bei kurzen Lastspitzen (Welligkeit), gealterte Kondensatoren, lockere Kabel/Stecker, "
                  "Lager der Lüfter (nur die Drehzahl), BIOS-Batterie auf Boards ohne VBAT-Sensor. Dafür braucht es ein Messgerät oder einen Tausch-Test.")


def komponenten_punkt(lhm: list, exe: str, rel: list, whea_bad: int, brd: str = "", lap: bool = False, kuehl: str = "") -> dict:
    """Tiefenscan „Bauteile“: BIOS-Batterie, Netzteil-Spannungen, Lüfter, Temperaturen, Laufwerke, RAM (reine Funktion, testbar).
    Spannungen/Lüfter liefert Windows nicht selbst: dafür liest Jarvis LibreHardwareMonitor (Open Source) über WMI, wenn es läuft.
    kuehl: Windows-Kühlrichtlinie (SYSCOOLPOL) „aktiv“/„passiv“/""."""
    sens = [x for x in lhm or [] if isinstance(x, dict)]
    det, bad, warn, fx = [], [], [], []
    volt = [x for x in sens if x.get("t") == "Voltage"]
    fans = [x for x in sens if x.get("t") == "Fan"]
    temps = [x for x in sens if x.get("t") == "Temperature"]
    for x in volt:
        n, v, mn = str(x.get("n")), float(x.get("v") or 0), float(x.get("mn") or 0)
        if re.search(r"vbat|cmos|battery|batterie", n, re.I) and v > 0:
            det.append(f"BIOS-Batterie: {v:.2f} V (neu ca. 3,0–3,3 V)")
            if v < 2.5:
                bad.append(f"BIOS-Batterie ist leer ({v:.2f} V)")
            elif v < 2.8:
                warn.append(f"BIOS-Batterie wird schwach ({v:.2f} V)")
            if v < 2.8:
                fx.append(_selbst_batterie(brd, lap))
            continue
        for nm, rx, soll in _RAILS:
            if rx.search(n) and v > soll * 0.5:
                low = min(v, mn) if mn > soll * 0.5 else v
                abw = max(abs(v - soll), abs(low - soll)) / soll
                det.append(f"Netzteil {nm}: {v:.2f} V" + (f" (tiefster Wert {low:.2f} V)" if low < v - 0.01 else "") + f" · Abweichung {abw * 100:.1f} % (erlaubt ±5 %)")
                if abw > 0.08:
                    bad.append(f"Netzteil-Spannung {nm} weicht {abw * 100:.0f} % ab")
                elif abw > 0.05:
                    warn.append(f"Netzteil-Spannung {nm} am Rand ({abw * 100:.0f} %)")
                break
    if any("Netzteil" in t for t in bad + warn):
        fx.append(_selbst_strom())
    fan_issue = False
    for x in fans:
        n, v = str(x.get("n")), float(x.get("v") or 0)
        det.append(f"Lüfter {n}: {v:.0f} U/min")
        if re.search(r"cpu", n, re.I) and v < 100 and float(x.get("mx") or 0) > 200:
            bad.append(f"CPU-Lüfter steht ({n})")
            fan_issue = True
            fx.append(selbst("luefter", "CPU-Lüfter prüfen", "luefter", [
                "PC aus, Stromkabel ziehen, Seitenwand ab.", "Steckt das Lüfterkabel im Anschluss „CPU_FAN“ am Mainboard? Fest eindrücken.",
                "Lüfter mit dem Finger drehen: läuft er schwer oder schleift, Staub entfernen oder Lüfter tauschen.",
                "Wieder einschalten und in der Diagnose neu prüfen."], ort="Auf dem Prozessor-Kühler, Kabel zum Anschluss CPU_FAN"))
    tmax: dict = {}
    for x in temps:
        n, v = str(x.get("n")), float(x.get("v") or 0)
        key = "CPU" if re.search(r"package|cpu|tctl|core max", n, re.I) else "Grafik" if re.search(r"gpu|hot ?spot", n, re.I) else ""
        if key and v > tmax.get(key, 0):
            tmax[key] = v
    for k, v in tmax.items():
        det.append(f"{k}-Temperatur: {v:.0f} °C")
        if v >= 100:
            bad.append(f"{k} wird zu heiß ({v:.0f} °C)")
            fan_issue = True
        elif v >= 88:
            warn.append(f"{k} sehr warm ({v:.0f} °C)")
            fan_issue = True
    # Lüftersteuerung optimieren, wenn etwas auffällt (Sven 19.12.)
    if kuehl:
        det.append(f"Windows-Kühlrichtlinie: {kuehl} (aktiv = erst Lüfter hochdrehen, dann Prozessor bremsen)")
    if fan_issue and kuehl != "aktiv":
        fx.append(F("cool", "Windows-Kühlung auf „aktiv“ stellen", "gering",
                    "Stellt im Energiesparplan die Systemkühlung auf „Aktiv“: Windows dreht bei Wärme zuerst die Lüfter hoch, statt den Prozessor zu bremsen.",
                    "Lüfter werden unter Last etwas lauter. Bei Laptops etwas mehr Stromverbrauch.", "Der Energiesparplan wird vorher gesichert (Reiter Sicherungen).",
                    admin=True))
    if fan_issue:
        fx.append(_selbst_luefterkurve(brd))
    for r_ in rel or []:
        if int(r_.get("rerr") or 0) or int(r_.get("werr") or 0):
            bad.append(f"Laufwerk {r_.get('id')}: {int(r_.get('rerr') or 0) + int(r_.get('werr') or 0)} nicht korrigierbare Lese-/Schreibfehler")
        if int(r_.get("wear") or 0) >= 90:
            warn.append(f"Laufwerk {r_.get('id')}: {r_.get('wear')} % verschlissen")
    if whea_bad:
        bad.append(f"{whea_bad} schwere Hardware-Fehler (WHEA: CPU/RAM/PCIe) in 30 Tagen")
    if not sens:
        det.insert(0, "Spannungen, Lüfter und BIOS-Batterie liefert Windows nicht selbst. Jarvis liest sie aus LibreHardwareMonitor, sobald es läuft.")
        fx.append(F("lhm", "LibreHardwareMonitor starten" if exe else "Sensor-Programm einrichten (LibreHardwareMonitor)", "mittel",
                    ("Startet LibreHardwareMonitor. " if exe else "Installiert LibreHardwareMonitor (Open Source, über winget) und startet es. ")
                    + "Damit sieht Jarvis BIOS-Batterie, Netzteil-Spannungen (12/5/3,3 V), Lüfter und Temperaturen.",
                    "Beim ersten Start fragt Windows nach Administrator-Rechten und das Programm richtet einen Treiber für die Sensoren ein. "
                    "Das Programm muss laufen, solange Jarvis misst (Symbol unten rechts).", "Deinstallieren: Einstellungen › Apps › LibreHardwareMonitor.",
                    exe=exe or "", dauer="1–2 Minuten"))
    st = "fehler" if bad else "warn" if warn else "ok" if sens else "info"
    wert = "; ".join((bad + warn)[:3]) or ("Alle gemessenen Bauteile in Ordnung" if sens else "Spannungen/Lüfter noch nicht messbar")
    return P("komp", "hardware", "Bauteile (Batterie, Netzteil, Lüfter, Laufwerke, RAM)", st, wert,
             " ".join(bad + warn) + (" " if bad or warn else "") + _NICHT_MESSBAR, det, fx)


def _adm_cool(a):
    w = "0" if str(a.get("wert", "1")) == "0" else "1"
    code, out = _run(["powercfg", "/setacvalueindex", "scheme_current", "sub_processor", "SYSCOOLPOL", w], 30)
    _run(["powercfg", "/setdcvalueindex", "scheme_current", "sub_processor", "SYSCOOLPOL", w], 30)
    _run(["powercfg", "/setactive", "scheme_current"], 30)
    txt = "Kühlung steht auf „aktiv“: bei Wärme drehen zuerst die Lüfter hoch." if w == "1" else "Kühlung steht wieder auf „passiv“."
    return {"ok": code == 0, "meldung": txt if code == 0 else out[-200:]}


def _do_komp(key: str, pt: dict, fx: dict, opts: dict, raw: dict) -> dict | None:
    if not key.startswith("komp."):
        return None
    fb = key.split(".", 1)[1]
    if fb == "cool":
        _, out = _run(["powercfg", "/qh", "scheme_current", "sub_processor", "SYSCOOLPOL"], 20)
        kq = re.findall(r"Index[^:]*:\s*0x0*([0-9a-f]+)", out, re.I)
        r = _need(admin_call("cool", {"wert": "1"}))
        if r.get("ok"):
            _backup_new("Windows-Kühlung vor „aktiv“", "kuehl", {"wert": kq[0] if kq else "0"})
        return r
    if fb == "lhm":
        exe = str(fx.get("exe") or "")
        if not exe or not Path(exe).exists():
            code, out = _run(["winget", "install", "--id", "LibreHardwareMonitor.LibreHardwareMonitor", "-e", "--accept-package-agreements",
                              "--accept-source-agreements"], 600)
            cands = sorted(Path(os.environ.get("LOCALAPPDATA", "")).glob("Microsoft/WinGet/Packages/LibreHardwareMonitor*/LibreHardwareMonitor.exe"))
            exe = str(cands[0]) if cands else ""
            if not exe:
                return {"ok": False, "meldung": "Installation ging nicht: " + out[-200:]}
        _open_local(exe)
        return {"ok": True, "meldung": "LibreHardwareMonitor startet. Windows fragt einmal nach Erlaubnis: mit Ja bestätigen. Danach in der Diagnose „Neu prüfen“."}
    return None


ADMIN_OK.update({"cool": _adm_cool})


# ---- Bluescreens: Ursache aus Stop-Code, Absturzdateien und Speichertest (Sven 19.12.: Bluescreen nach dem Speichertest)
_STOP = {  # Code: (Name, Erklärung, Art)  Art: ram | cpu | treiber | grafik | platte | system | strom
    0x1A: ("MEMORY_MANAGEMENT", "Fehler in der Speicherverwaltung", "ram"), 0x50: ("PAGE_FAULT_IN_NONPAGED_AREA", "Zugriff auf ungültigen Speicher", "ram"),
    0x4E: ("PFN_LIST_CORRUPT", "Speicherliste beschädigt", "ram"), 0x19: ("BAD_POOL_HEADER", "Speicherbereich beschädigt", "ram"),
    0x0A: ("IRQL_NOT_LESS_OR_EQUAL", "Ein Treiber griff zur falschen Zeit auf Speicher zu", "treiber"),
    0xD1: ("DRIVER_IRQL_NOT_LESS_OR_EQUAL", "Ein Treiber griff zur falschen Zeit auf Speicher zu", "treiber"),
    0x3B: ("SYSTEM_SERVICE_EXCEPTION", "Fehler in einem Treiber oder Systemdienst", "treiber"),
    0x7E: ("SYSTEM_THREAD_EXCEPTION_NOT_HANDLED", "Ein Treiber ist abgestürzt", "treiber"), 0x1E: ("KMODE_EXCEPTION_NOT_HANDLED", "Ein Treiber ist abgestürzt", "treiber"),
    0xC2: ("BAD_POOL_CALLER", "Ein Treiber hat Speicher falsch benutzt", "treiber"), 0x9F: ("DRIVER_POWER_STATE_FAILURE", "Ein Treiber hing beim Energiesparen/Aufwachen", "treiber"),
    0x133: ("DPC_WATCHDOG_VIOLATION", "Ein Treiber (oft SSD/Chipsatz) hat zu lange gebraucht", "treiber"),
    0x139: ("KERNEL_SECURITY_CHECK_FAILURE", "Beschädigte Daten im Kern (Treiber oder RAM)", "treiber"),
    0x124: ("WHEA_UNCORRECTABLE_ERROR", "Hardware-Fehler (Prozessor, RAM oder Übertaktung)", "cpu"), 0x101: ("CLOCK_WATCHDOG_TIMEOUT", "Ein Prozessorkern reagierte nicht", "cpu"),
    0x116: ("VIDEO_TDR_FAILURE", "Grafiktreiber reagierte nicht", "grafik"), 0x117: ("VIDEO_TDR_TIMEOUT_DETECTED", "Grafiktreiber reagierte nicht", "grafik"),
    0x10E: ("VIDEO_MEMORY_MANAGEMENT_INTERNAL", "Fehler im Grafiktreiber", "grafik"), 0x119: ("VIDEO_SCHEDULER_INTERNAL_ERROR", "Fehler im Grafiktreiber", "grafik"),
    0x7A: ("KERNEL_DATA_INPAGE_ERROR", "Daten konnten nicht von der Platte gelesen werden", "platte"), 0x77: ("KERNEL_STACK_INPAGE_ERROR", "Lesefehler der Platte", "platte"),
    0xF4: ("CRITICAL_OBJECT_TERMINATION", "Wichtiger Prozess beendet (oft Platte/SSD)", "platte"), 0x7B: ("INACCESSIBLE_BOOT_DEVICE", "Startlaufwerk nicht erreichbar", "platte"),
    0xEF: ("CRITICAL_PROCESS_DIED", "Ein wichtiger Windows-Prozess ist abgestürzt", "system"), 0x154: ("UNEXPECTED_STORE_EXCEPTION", "Fehler im Speicher-Cache (oft SSD)", "platte"),
}
_STOP_RAT = {
    "ram": "Typisch für Arbeitsspeicher: XMP/Speicher-Übertaktung im BIOS, ein defekter Riegel oder ein lockerer Riegel.",
    "cpu": "Typisch für Übertaktung, zu wenig Spannung oder Hitze am Prozessor.",
    "treiber": "Meist ein Treiber. Treiber-Updates helfen oft; seltener steckt RAM dahinter.",
    "grafik": "Grafiktreiber oder Grafikkarte (Treiber neu, Übertaktung der Karte aus, Strom der Karte prüfen).",
    "platte": "Laufwerk oder dessen Kabel/Treiber (SSD-Firmware, SATA-Kabel, Dateisystem).",
    "system": "Beschädigte Windows-Dateien oder ein Treiber.",
}


def _stop_code(x) -> int:
    m = re.search(r"0x0*([0-9a-f]{1,8})\b", str(x or ""), re.I)
    return int(m.group(1), 16) if m else 0


def _selbst_xmp(brd: str) -> dict:
    gb = "gigabyte" in brd.lower() or "aorus" in brd.lower()
    return selbst("xmp", "Speicher-Übertaktung (XMP) testweise ausschalten", "bios", [
        "Alles speichern. In Jarvis „Windows-Start“ › „Neustart ins BIOS-Setup“ (oder beim Start Entf drücken).",
        ("Gigabyte: Reiter „Tweaker“ › „Extreme Memory Profile (X.M.P.)“ auf „Disabled“." if gb else "Den Punkt „XMP“, „DOCP“ oder „EXPO“ (Bereich Speicher/Overclocking) auf „Disabled“/„Auto“."),
        "Mit F10 speichern. Der RAM läuft dann langsamer, aber mit sicheren Standardwerten.",
        "Ein paar Tage normal arbeiten. Kommen keine Bluescreens mehr, war XMP zu viel: im BIOS ein langsameres Profil oder etwas mehr RAM-Spannung probieren."],
        ort="Im BIOS-Setup, Bereich Speicher (Tweaker)")


def _selbst_riegel() -> dict:
    return selbst("riegel", "RAM-Riegel einzeln testen", "ram", [
        "PC aus, Stromkabel ziehen, Seitenwand ab, Heizungsrohr anfassen.",
        "Alle RAM-Riegel bis auf einen herausnehmen (Clips an den Enden aufdrücken).",
        "Den einen Riegel in den Steckplatz stecken, den das Handbuch für einen Riegel nennt (meist der zweite vom Prozessor aus), fest eindrücken bis beide Clips einrasten.",
        "PC starten, in Jarvis „Speichertest beim nächsten Neustart“. Dann mit dem nächsten Riegel wiederholen.",
        "Der Riegel, bei dem Fehler oder Bluescreens kommen, ist defekt: ersetzen (Garantie prüfen)."], ort="Neben dem Prozessor, die langen Steckplätze")


def bsod_punkt(bsods: list, kp41: list, dumps: list, memres: list, brd: str = "", memtest_t: float = 0, analysen: dict | None = None) -> dict:
    """Punkt „Bluescreens“ (reine Funktion, testbar): Stop-Codes erklären, Absturzdateien, Speichertest-Ergebnis, passende Behebungen."""
    ev = []
    for b in bsods or []:
        c = _stop_code((_lst(b.get("a")) or [""])[0]) or _stop_code(b.get("m"))
        ev.append({"t": str(b.get("t") or ""), "c": c})
    for k in kp41 or []:
        c = int(k.get("bc") or 0)
        if c and not any(e["c"] == c and e["t"][:16] == str(k.get("t") or "")[:16] for e in ev):
            ev.append({"t": str(k.get("t") or ""), "c": c})
    ev.sort(key=lambda e: e["t"], reverse=True)
    arten: dict = {}
    for e in ev:
        a = _STOP.get(e["c"], ("", "", "system"))[2]
        arten[a] = arten.get(a, 0) + 1
    det = [f"{_de(_date(e['t']))}: Stop-Code {e['c']:#x} {_STOP.get(e['c'], ('',))[0]}".rstrip() + (f" – {_STOP[e['c']][1]}" if e["c"] in _STOP and _STOP[e['c']][1] else "") for e in ev[:8]]
    det += [f"Absturzdatei: {x.get('n')} ({_de(_date(x.get('t')))}, {x.get('kb')} KB)" for x in (dumps or [])[:4]]
    mr = [m for m in memres or [] if m]
    mres = ""
    if mr:
        m0 = mr[0]
        ok = int(m0.get("id") or 0) in (1101, 1201)
        bad_ = int(m0.get("id") or 0) in (1102, 1202)
        mres = "ok" if ok else "fehler" if bad_ else ""
        det.insert(0, f"Speichertest {_de(_date(m0.get('t')))}: " + ("keine Fehler gefunden" if ok else "FEHLER im Arbeitsspeicher gefunden" if bad_ else str(m0.get("m") or "?")))
    nach_test = [e for e in ev if memtest_t and (_date(e["t"]) or _dt.datetime.min).timestamp() > memtest_t]
    why, fx = [], []
    if mres == "fehler":
        why.append("Der Speichertest hat Fehler im Arbeitsspeicher gefunden: ein RAM-Riegel ist sehr wahrscheinlich defekt (oder XMP zu hoch eingestellt).")
    if nach_test:
        why.append(f"Nach dem geplanten Speichertest gab es einen Bluescreen (Stop-Code {nach_test[0]['c']:#x}). "
                   + ("Der Test selbst lief, das Ergebnis steht oben." if mr else "Ein Ergebnis des Tests hat Windows nicht gespeichert: der Absturz kam vermutlich während oder direkt nach dem Test, das spricht für RAM oder XMP."))
    if ev:
        top = max(arten, key=arten.get)
        why.append(f"{len(ev)} Bluescreen(s) in 30 Tagen. {_STOP_RAT.get(top, '')}")
        if top in ("ram", "cpu") or mres == "fehler" or nach_test:
            fx.append(_selbst_xmp(brd))
            fx.append(_selbst_riegel())
            if not mres:
                fx.append(F("memtest", "Speichertest beim nächsten Neustart (erneut)", "mittel",
                            "Plant die Windows-Speicherdiagnose erneut. Jarvis wertet das Ergebnis und einen Bluescreen danach automatisch aus.",
                            "Offene Programme werden geschlossen. Gibt es wieder einen Bluescreen, startet der PC einfach neu.", "", admin=True, neustart=True, dauer="15–30 Minuten"))
        ana = (analysen or {})
        for x in (dumps or [])[:3]:
            a_ = ana.get(str(x.get("n")))
            if a_:
                det.insert(0, f"Absturzdatei {x.get('n')}: {a_.get('text')}")
                if a_.get("treiber"):
                    why.insert(0, f"Ausgelöst hat den Bluescreen: {a_['treiber']}" + (f" ({a_['bild']})" if a_.get("bild") else "") + ".")
        if dumps:
            n0 = str(dumps[0].get("n") or "")
            if n0 not in ana:
                fx.append(F(f"dump:{n0}", "Absturzdatei auswerten: welcher Treiber war es?", "gering",
                            f"Wertet {n0} mit dem Microsoft-Debugger (cdb, kostenlos) aus und zeigt den Treiber, der den Bluescreen ausgelöst hat. "
                            "Fehlt der Debugger, installiert Jarvis „WinDbg“ von Microsoft (winget).",
                            "Keins (nur lesen). Braucht Internet für die Symbol-Dateien, dauert 1–5 Minuten.", "", admin=True, dauer="1–5 Minuten"))
        if any(e["c"] == 0x9F for e in ev):
            fx.append(F("energie:pcie", "PCIe-Energiesparen ausschalten", "gering",
                        "Stellt „PCI Express › Verbindungszustand-Energieverwaltung“ im aktiven Energieplan auf „Aus“. Bei 0x9F hängt oft eine Karte (Grafik, SSD, WLAN) beim Aufwachen.",
                        "Der PC braucht im Leerlauf ein paar Watt mehr.", "Die alte Einstellung wird gesichert (Reiter Sicherungen).", admin=True))
            fx.append(F("energie:usb", "USB-Energiesparen ausschalten", "gering",
                        "Stellt „USB › Selektives Energiesparen“ auf „Deaktiviert“. Hilft, wenn ein USB-Gerät beim Schlafen/Aufwachen hängt.",
                        "Der PC braucht im Leerlauf etwas mehr Strom, Laptop-Akku hält etwas kürzer.", "Die alte Einstellung wird gesichert (Reiter Sicherungen).", admin=True))
        if top in ("treiber", "grafik") or "treiber" in arten:
            fx.append(F("treiber", "Treiber-Updates von Windows Update installieren", "mittel", "Sucht und installiert Treiber-Updates (Windows Update, Kategorie Treiber).",
                        "Ein neuer Treiber kann selten neue Probleme bringen. Jarvis legt vorher einen Wiederherstellungspunkt an.", "Wiederherstellungspunkt.", admin=True, dauer="5–20 Minuten"))
        if top in ("system", "platte"):
            fx.append(F("sfc", "Windows-Systemdateien prüfen und reparieren", "gering", "Startet sfc /scannow (und DISM bei Bedarf).", "Dauert 10–30 Minuten.", "Wiederherstellungspunkt.",
                        admin=True, dauer="10–30 Minuten"))
        if top == "platte":
            fx.append(F("chk", "Laufwerk C: prüfen (nur lesen)", "gering", "chkdsk C: /scan", "Kein Datenrisiko.", "", admin=True, dauer="5–40 Minuten"))
        fx.append(F(f"such:{ev[0]['c']:x}", f"Lösung suchen: Stop-Code {ev[0]['c']:#x}", "gering", "Sucht bewährte Lösungen für diesen Stop-Code (mit Mainboard).", "Keins.", "",
                    suche=f"Bluescreen {_STOP.get(ev[0]['c'], ('',))[0]} {ev[0]['c']:#x} {brd} Lösung"))
    elif mres == "fehler":
        fx += [_selbst_riegel(), _selbst_xmp(brd)]
    st = "fehler" if (len(ev) >= 2 or mres == "fehler" or nach_test) else "warn" if ev else "ok"
    wert = (f"{len(ev)} Bluescreen(s) in 30 Tagen" if ev else "Keine Bluescreens") + (" · Speichertest: Fehler" if mres == "fehler" else " · Speichertest ok" if mres == "ok" else "")
    return P("bsod", "hardware", "Bluescreens und Speichertest", st, wert, " ".join(why), det, fx)


def _do_bsod(key: str, pt: dict, fx: dict, opts: dict, raw: dict) -> dict | None:
    if not key.startswith("bsod."):
        return None
    fb = key.split(".", 1)[1]
    if fb == "memtest":
        return {**_memtest_planen(), "neustart": True}
    if fb == "treiber":
        rp = _restore_point("Treiber-Updates")
        r = _need(admin_call("wu_install", {"art": "treiber"}))
        return {**r, "meldung": r.get("meldung", "") + rp}
    if fb == "sfc":
        rp = _restore_point("Systemdateien reparieren")
        r = _need(admin_call("sfc", {}))
        return {**r, "meldung": r.get("meldung", "") + rp}
    if fb == "chk":
        return _need(admin_call("chkdsk_scan", {"lw": "C"}))
    if fb == "such":
        return {"ok": True, "suche": fx.get("suche"), "suche_art": "fehler", "meldung": "Suche nach Lösungen…"}
    if fb == "dump":
        n = fx["id"].split(":", 1)[1]
        r = _need(admin_call("dump_analyse", {"n": n}, 900))
        if r.get("ok") and r.get("analyse"):
            d_ = _load(DUMP_FILE) or {}
            d_[n] = r["analyse"]
            _save(DUMP_FILE, d_)
        return r
    if fb == "energie":
        k = fx["id"].split(":", 1)[1]
        if k not in _ENERGIE:
            raise RuntimeError("Unbekannte Einstellung.")
        alt = _energie_lesen(k)
        r = _need(admin_call("energie", {"key": k, "ac": "0", "dc": "0"}, 60))
        if r.get("ok"):
            _backup_new(f"Energieplan vor „{_ENERGIE[k][2]} aus“", "energie", {"key": k, **alt})
        return r
    return None


DUMP_FILE = BASE / "dumps.json"   # {Dateiname: {treiber, bild, code, text}}
_ENERGIE = {"pcie": ("sub_pciexpress", "ee12f906-d277-404b-b6da-e5fa1a576df5", "PCIe-Energiesparen"),
            "usb": ("2a737441-1930-4402-8d77-b2bebba308a3", "48e6b7a6-50f5-4782-a5d4-53bb8f07e226", "USB-Energiesparen")}
_DRV = [  # Treiber-Datei -> verständlicher Name + Rat
    (r"^nvlddmkm|^nvhda", "NVIDIA-Grafiktreiber", "Grafiktreiber von nvidia.com neu installieren (Option „Neuinstallation“)."),
    (r"^atikmdag|^amdkmdag|^amdkmpfd|^atikmpag", "AMD-Grafiktreiber", "Grafiktreiber von amd.com neu installieren."),
    (r"^igdkmd|^igfx", "Intel-Grafiktreiber", "Intel-Grafiktreiber vom Mainboard-Hersteller oder intel.de aktualisieren."),
    (r"^iastor|^iaVROC|^iaStorAC", "Intel-Speichertreiber (RST)", "Intel Rapid Storage vom Mainboard-Hersteller aktualisieren."),
    (r"^stornvme|^storport|^nvme|^samsung|^secnvme", "SSD-/NVMe-Treiber", "SSD-Firmware mit dem Hersteller-Programm (z. B. Samsung Magician) aktualisieren."),
    (r"^netwtw|^netwbw|^netwlv", "Intel-WLAN-Treiber", "Intel-WLAN-Treiber aktualisieren (Intel Driver & Support Assistant)."),
    (r"^e1[a-z]\d|^e1d|^e1r|^iansw", "Intel-Netzwerktreiber", "Intel-LAN-Treiber vom Mainboard-Hersteller aktualisieren."),
    (r"^rt\d+|^rtwlan|^rtkvhd|^rtux", "Realtek-Treiber (Netzwerk/Ton)", "Realtek-Treiber vom Mainboard-Hersteller aktualisieren."),
    (r"^bth|^ibtusb|^btfilter", "Bluetooth-Treiber", "Bluetooth-Treiber aktualisieren, testweise den Bluetooth-Stick abziehen."),
    (r"^usbxhci|^usbhub|^ucx01000|^usbport", "USB-Treiber", "Chipsatz-Treiber aktualisieren, USB-Geräte einzeln abziehen und testen."),
    (r"^pci\.sys$|^acpi\.sys$", "PCI/ACPI (ein Gerät hat beim Energiesparen nicht geantwortet)", "PCIe-Energiesparen aus, Chipsatz-Treiber und BIOS aktualisieren."),
    (r"^ntoskrnl|^hal\.dll", "Windows-Kern (kein einzelner Treiber erkennbar)", "Oft RAM, Netzteil oder BIOS: Speichertest, XMP aus, BIOS aktualisieren."),
]


def dump_text(out: str) -> dict:
    """Ausgabe von „cdb -z … -c !analyze -v“ verstehen (reine Funktion, testbar)."""
    g = lambda k: (re.search(rf"^\s*{k}:\s*(\S[^\r\n]*)", out, re.M) or [None, ""])[1].strip()  # noqa: E731
    bild = g("IMAGE_NAME") or g("MODULE_NAME")
    code = g("BUGCHECK_CODE") or g("BUGCHECK_STR")
    name, rat = "", ""
    for rx, nm, rt in _DRV:
        if bild and re.search(rx, bild, re.I):
            name, rat = nm, rt
            break
    if bild and not name:
        name, rat = f"Treiber {bild}", f"Hersteller von {bild} suchen und diesen Treiber aktualisieren oder das Gerät testweise abziehen/deinstallieren."
    eimer = g("FAILURE_BUCKET_ID")
    txt = (f"{name} ({bild}). {rat}" if bild else "Kein einzelner Treiber erkennbar.") + (f" Kennung: {eimer}." if eimer else "")
    return {"treiber": name, "bild": bild, "code": code, "eimer": eimer, "rat": rat, "text": txt}


def _cdb() -> str:
    pf = [os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramFiles", r"C:\Program Files")]
    for base in pf:
        c = Path(base) / "Windows Kits/10/Debuggers/x64/cdb.exe"
        if c.exists():
            return str(c)
    for c in sorted(Path(pf[1], "WindowsApps").glob("Microsoft.WinDbg_*_x64__*/amd64/cdb.exe"), reverse=True):
        return str(c)
    return ""


def _adm_dump_analyse(a):
    n = str(a.get("n") or "")
    if not re.fullmatch(r"[\w\-]{1,60}\.dmp", n):
        return {"ok": False, "meldung": "Ungültiger Dateiname."}
    f = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Minidump" / n
    if not f.exists():
        return {"ok": False, "meldung": f"{n} gibt es nicht mehr."}
    cdb = _cdb()
    if not cdb:
        _run(["winget", "install", "--id", "Microsoft.WinDbg", "-e", "--silent", "--accept-package-agreements", "--accept-source-agreements"], 900)
        cdb = _cdb()
    if not cdb:
        return {"ok": False, "meldung": "Der Microsoft-Debugger ließ sich nicht installieren. Von Hand: Microsoft Store › „WinDbg“, danach erneut auswerten."}
    sym = Path(os.environ.get("TEMP", r"C:\Windows\Temp")) / "jarvis-symbole"
    code, out = _run([cdb, "-z", str(f), "-y", f"srv*{sym}*https://msdl.microsoft.com/download/symbols", "-c", "!analyze -v; q"], 900)
    d = dump_text(out)
    if not d["bild"] and not d["code"]:
        return {"ok": False, "meldung": "Die Absturzdatei ließ sich nicht auswerten: " + out[-200:]}
    return {"ok": True, "analyse": d, "meldung": d["text"]}


def _energie_lesen(k: str) -> dict:
    sub, st, _ = _ENERGIE[k]
    _, out = _run(["powercfg", "/qh", "scheme_current", sub, st], 20)
    v = re.findall(r":\s*0x0*([0-9a-f]+)\s*$", out, re.I | re.M)
    return {"ac": str(int(v[-2], 16)) if len(v) >= 2 else "1", "dc": str(int(v[-1], 16)) if v else "1"}


def _adm_energie(a):
    k = str(a.get("key") or "")
    if k not in _ENERGIE:
        return {"ok": False, "meldung": "Unbekannte Einstellung."}
    ac, dc = str(a.get("ac", "0")), str(a.get("dc", "0"))
    if not (ac.isdigit() and dc.isdigit() and int(ac) <= 3 and int(dc) <= 3):
        return {"ok": False, "meldung": "Ungültiger Wert."}
    sub, st, nm = _ENERGIE[k]
    code, out = _run(["powercfg", "/setacvalueindex", "scheme_current", sub, st, ac], 30)
    _run(["powercfg", "/setdcvalueindex", "scheme_current", sub, st, dc], 30)
    _run(["powercfg", "/setactive", "scheme_current"], 30)
    return {"ok": code == 0, "meldung": (f"{nm} ist aus." if ac == "0" else f"{nm} wieder wie vorher.") if code == 0 else out[-200:]}


ADMIN_OK.update({"dump_analyse": _adm_dump_analyse, "energie": _adm_energie})


# ---- Speichertest merken und auswerten (auch wenn danach ein Bluescreen kam)
MEMTEST_FILE = BASE / "memtest.json"


def _memtest_planen() -> dict:
    r = _need(admin_call("memtest", {}))
    if r.get("ok", True):
        _save(MEMTEST_FILE, {"t": time.time(), "boot": _boot_time(), "fertig": False})
        nach_neustart_starten()
    return r


def _memtest_offen() -> float:
    """Zeitpunkt eines geplanten, noch nicht ausgewerteten Speichertests, sobald seither neu gestartet wurde (sonst 0)."""
    j = _load(MEMTEST_FILE) or {}
    if j.get("fertig") or not j.get("t"):
        return 0.0
    if _boot_time() > float(j.get("boot") or j["t"]) + 30 and time.time() - float(j["t"]) < 14 * 86400:
        return float(j["t"])
    return 0.0


def _memtest_fertig(msg: str) -> None:
    j = _load(MEMTEST_FILE) or {}
    if j:
        _save(MEMTEST_FILE, {**j, "fertig": True, "ergebnis": msg[:400]})


def memtest_text(memres: list, bsods: list, seit: float) -> str:
    """Ergebnis des Speichertests + Bluescreens seit dem Planen in Worten (reine Funktion, testbar)."""
    neu = [m for m in memres or [] if m and (not seit or (_date(m.get("t")) or _dt.datetime.max).timestamp() >= seit - 60)]
    teile = []
    if neu:
        i = int(neu[0].get("id") or 0)
        teile.append("Keine Speicherfehler gefunden." if i in (1101, 1201) else
                     "FEHLER im Arbeitsspeicher gefunden: ein RAM-Riegel ist wahrscheinlich defekt (oder XMP zu hoch)." if i in (1102, 1202) else
                     str(neu[0].get("m") or "Ergebnis unklar."))
    else:
        teile.append("Windows hat kein Ergebnis gespeichert.")
    bs = [b for b in bsods or [] if b and (not seit or (_date(b.get("t")) or _dt.datetime.min).timestamp() >= seit)]
    if bs:
        c = _stop_code((_lst(bs[0].get("a")) or [""])[0]) or _stop_code(bs[0].get("m")) or int(bs[0].get("bc") or 0)
        n = _STOP.get(c, ("", "", ""))
        teile.append(f"Danach gab es einen Bluescreen (Stop-Code {c:#x} {n[0]}{' – ' + n[1] if n[1] else ''})." if c else "Danach gab es einen Bluescreen.")
        if not neu:
            teile.append("Das spricht für RAM oder XMP. Details im Punkt „Bluescreens und Speichertest“.")
    return " ".join(teile)


def memtest_auswerten(seit: float) -> str:
    if not IS_WIN:
        return "Nach dem Neustart erledigt."
    ps = ("$o=@{};$s=[datetime]'" + _dt.datetime.fromtimestamp(max(0.0, seit - 120)).strftime("%Y-%m-%dT%H:%M:%S") + "';"
          "$o.mr=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-MemoryDiagnostics-Results'} -MaxEvents 4 -EA 0 | %{@{id=$_.Id;t=$_.TimeCreated.ToString('yyyy-MM-ddTHH:mm:ss');m=(\"$($_.Message)\" -split \"`n\")[0].Trim()}});"
          "$o.bs=@(Get-WinEvent -FilterHashtable @{LogName='System';Id=1001;StartTime=$s} -MaxEvents 5 -EA 0 | ?{$_.ProviderName -match 'WER-SystemErrorReporting|BugCheck'} | %{@{t=$_.TimeCreated.ToString('yyyy-MM-ddTHH:mm:ss');m=\"$($_.Message)\";a=@($_.Properties | select -First 2 | %{\"$($_.Value)\"})}});"
          "$o.kp=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-Power';Id=41;StartTime=$s} -MaxEvents 5 -EA 0 | ?{$_.Properties[0].Value -ne 0} | %{@{t=$_.TimeCreated.ToString('yyyy-MM-ddTHH:mm:ss');bc=$_.Properties[0].Value}});"
          "$o | ConvertTo-Json -Depth 4")
    j = _psj(ps, 90) or {}
    return memtest_text(_lst(j.get("mr")), _lst(j.get("bs")) + _lst(j.get("kp")), seit)


def _resume_faellig() -> bool:
    if _RESUME_LOCK.locked():
        return False
    p = plan_get()
    if p and not p.get("fertig") and any(s["status"] == "laeuft" and s.get("neustart") and s.get("boot") and _boot_time() > float(s["boot"]) + 30 for s in p["schritte"]):
        return True
    return bool(_memtest_offen())


def _safe(fn):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        print(f"[diag] {exc}", flush=True)
        return None


# ====================================================================== Was bremst das Gerät? (Sven, 26.12.: Lags, Speicherlecks, Schutz)
HELFER = None                          # vom HUD gesetzt: Rechenhelfer (Cluster) auf diesem Gerät
SPEICHER_FILE = BASE / "speicher.json"   # Speicherverbrauch je Programm bei den letzten Prüfungen (findet Speicherlecks)
_clu_c: list = [None]
_SYSTEM = {"system", "registry", "memory compression", "memcompression", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "smss.exe",
           "svchost.exe", "dwm.exe", "explorer.exe", "fontdrvhost.exe", "msmpeng.exe", "systemd", "init", "sshd", "dockerd", "containerd"}


def _clu():
    """jarvis_cluster.py (Messwerte der Grafikkarte, Schutz-Grenzen), liegt daneben. None = fehlt (z. B. auf einem Pi ohne HUD)."""
    if _clu_c[0] is None:
        import importlib.util as iu  # noqa: PLC0415
        try:
            sp = iu.spec_from_file_location("jarvis_cluster_diag", Path(__file__).with_name("jarvis_cluster.py"))
            m = iu.module_from_spec(sp)
            sp.loader.exec_module(m)
            _clu_c[0] = m
        except Exception:  # noqa: BLE001
            _clu_c[0] = False
    return _clu_c[0] or None


def _helfer():
    return HELFER() if HELFER else None


def _kill_fix(pid: int, name: str, was: str) -> dict:
    return F(f"kill:{pid}", f"„{name[:40]}“ beenden", "mittel", f"Beendet das Programm {name} (PID {pid}). {was}".strip(),
             "Ungespeicherte Arbeit in diesem Programm geht verloren. Gehört es zu einem Dienst, startet es evtl. von selbst neu.", "", pid=pid, prog=name)


def _fremd(pid: int, name: str) -> bool:
    """Programm, das der Nutzer beenden darf (nicht Windows, nicht Jarvis)."""
    n = name.lower()
    return pid not in (0, 1, 4, os.getpid(), os.getppid()) and n not in _SYSTEM and "jarvis" not in n and not n.startswith(("python", "llama-server", "ollama"))


def _gpu_werte() -> dict:
    """Messwerte der Grafikkarte: last, vram, gesamt (GB), grad, bremse, programme [(PID, Name, 3D-%, MB)], jarvis (%)."""
    c = _clu()
    karten = c.grafikkarten() if c else []
    if not karten:
        return {}
    k = max(karten, key=lambda g: g["vram_gb"])
    w = {"name": k["name"], "gesamt": k["vram_gb"], "last": None, "vram": None, "grad": None, "bremse": [], "programme": [], "jarvis": None}
    if IS_WIN:
        h = _helfer()
        eigene = h._eigene_pids() if h else set()
        p = c._Pdh()
        time.sleep(1.5)
        w["last"], w["jarvis"], w["vram"] = p.lesen(eigene)
        for pid, (last, mb) in sorted(p.je_pid.items(), key=lambda x: -x[1][1]):
            try:
                n = psutil.Process(pid).name() if psutil else ""
            except psutil.Error:
                continue
            if mb >= 50 or last >= 3:
                w["programme"].append((pid, n, last, mb))
    if k["hersteller"] == "NVIDIA":
        try:
            n = c._Nvml()
            d = n.lesen()
            w.update(grad=d["grad"], bremse=n.bremse(), vram=max(w["vram"] or 0, d["vram"] or 0), last=max(w["last"] or 0, d["last"] or 0))
        except Exception:  # noqa: BLE001 - kein Treiber
            pass
    return w


def _gpu_punkt(w: dict | None = None) -> dict | None:
    w = _gpu_werte() if w is None else w
    if not w:
        return None
    voll = w["vram"] / w["gesamt"] if w["vram"] and w["gesamt"] else 0
    text, st = [], "ok"
    if (w["grad"] or 0) >= 90 or "Netzteil liefert zu wenig" in w["bremse"]:
        st = "fehler"
    elif voll >= 0.9 or (w["last"] or 0) >= 85 or (w["grad"] or 0) >= 83 or "zu warm" in w["bremse"]:
        st = "warn"
    if voll >= 0.9:
        text.append("Der Grafikspeicher ist fast voll. Dann lagert das System in den Arbeitsspeicher aus, und Spiele und Fenster ruckeln.")
    if (w["last"] or 0) >= 85:
        text.append("Die Grafikkarte ist fast ausgelastet.")
    if (w["grad"] or 0) >= 83 or "zu warm" in w["bremse"]:
        text.append("Die Karte ist sehr warm und wird langsamer.")
    if "Netzteil liefert zu wenig" in w["bremse"]:
        text.append("Die Karte bekommt zu wenig Strom.")
    werte = [f"{w['last']:.0f} % Last" if w["last"] is not None else "", f"{w['vram']:.1f} von {w['gesamt']:.0f} GB belegt" if w["vram"] and w["gesamt"] else "",
             f"{w['grad']:.0f} °C" if w["grad"] is not None else "Temperatur nicht lesbar", "bremst: " + ", ".join(w["bremse"]) if w["bremse"] else ""]
    det = [f"{n} (PID {pid}): {mb:.0f} MB Grafikspeicher, {last:.0f} % 3D" for pid, n, last, mb in w["programme"][:10]]
    if w["jarvis"] is not None:
        det.insert(0, f"Davon rechnet Jarvis: {w['jarvis']:.0f} %")
    fx, h = [], _helfer()
    if h and h.einst.get("an") and (h.turbo.laeuft() or (w["jarvis"] or 0) >= 5):
        fx.append(F("jarvis", "Jarvis von der Grafikkarte nehmen", "gering", "Schaltet das Mitrechnen auf diesem Gerät aus. Grafik- und Arbeitsspeicher der KI werden sofort frei.",
                    "Antworten kommen dann vom Server und dauern evtl. länger.", "Jederzeit wieder an mit ⏻ in der Kopfzeile."))
    fx += [_kill_fix(pid, n, f"Es belegt {mb:.0f} MB Grafikspeicher.") for pid, n, last, mb in w["programme"] if _fremd(pid, n) and (mb >= 200 or last >= 20)][:5]
    if (w["grad"] or 0) >= 83 or "zu warm" in w["bremse"]:
        fx.append(selbst("staub", "Grafikkarte reinigen", "kabel", ["PC ausschalten und den Netzstecker ziehen.", "Seitenwand öffnen, Lüfter der Grafikkarte festhalten und mit Druckluft ausblasen.",
                                                                    "Prüfen, ob sich alle Lüfter drehen, dann wieder schließen."], "im PC-Gehäuse, die Karte im obersten langen Steckplatz"))
    if "Netzteil liefert zu wenig" in w["bremse"]:
        fx.append(selbst("strom", "Stromstecker der Grafikkarte prüfen", "strom", ["PC ausschalten und den Netzstecker ziehen.", "Alle Stromstecker an der Grafikkarte abziehen und fest wieder einstecken.",
                                                                                "Bleibt es so: Netzteil prüfen lassen oder ersetzen."], "an der Oberkante der Grafikkarte"))
    return P("gpu", "hardware", f"Grafikkarte: {w['name']}", st, " · ".join(x for x in werte if x), " ".join(text), det, fx)


def _speicher_liste() -> list[tuple]:
    """[(PID, Startzeit, Name, eigener Speicher in GB)]"""
    out = []
    for p in psutil.process_iter(["name", "create_time", "memory_info"]):
        m = p.info["memory_info"]
        if m and p.info["create_time"]:
            gb = (getattr(m, "private", None) or max(0, m.rss - getattr(m, "shared", 0))) / 1024 ** 3
            if gb >= 0.3:
                out.append((p.pid, int(p.info["create_time"]), p.info["name"] or "?", gb))
    return out


def _win_speicher() -> dict:
    """Zugesagter Speicher (RAM + Auslagerung) und Treiber-Speicher in GB. Wächst der Treiber-Speicher, hat ein Treiber ein Leck."""
    import ctypes  # noqa: PLC0415
    z = ctypes.c_size_t

    class Info(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint)] + [(n, z) for n in ("commit", "grenze", "spitze", "ram", "frei", "cache", "kern", "kern_seiten", "treiber", "seite")] \
            + [("griffe", ctypes.c_uint), ("prozesse", ctypes.c_uint), ("threads", ctypes.c_uint)]
    i = Info()
    i.cb = ctypes.sizeof(Info)
    if not ctypes.WinDLL("psapi").GetPerformanceInfo(ctypes.byref(i), i.cb):
        return {}
    f = i.seite / 1024 ** 3
    return {"commit": i.commit * f, "grenze": i.grenze * f, "treiber": i.treiber * f}


def _leck_punkt(jetzt: float | None = None, liste: list | None = None, win: dict | None = None) -> dict | None:
    """Speicherlecks: Programme, die seit einer früheren Prüfung (mindestens 10 Minuten alt) stark gewachsen sind."""
    if not psutil:
        return None
    jetzt, liste = jetzt or time.time(), _speicher_liste() if liste is None else liste
    win = (_win_speicher() if IS_WIN else {}) if win is None else win
    alt = _load(SPEICHER_FILE) or {}
    neu, lecks = {}, []
    for pid, start, name, gb in liste:
        k = f"{pid}-{start}"
        v = [x for x in alt.get(k) or [] if jetzt - x[0] < 7 * 86400]
        frueher = [x for x in v if jetzt - x[0] >= 600]
        if frueher:
            t0, g0 = min(frueher, key=lambda x: x[1])
            if gb - g0 >= 1.0 and gb >= g0 * 1.5:
                lecks.append((pid, name, g0, gb, (jetzt - t0) / 3600))
        neu[k] = [*v[-19:], [round(jetzt), round(gb, 2)]]
    BASE.mkdir(parents=True, exist_ok=True)
    _save(SPEICHER_FILE, neu)
    lecks.sort(key=lambda x: x[2] - x[3])
    vm = psutil.virtual_memory()
    frei = vm.available / 1024 ** 3
    commit = win["commit"] / win["grenze"] if win.get("grenze") else 0
    st, text = "ok", []
    if lecks:
        st = "warn"
        text.append("Diese Programme brauchen immer mehr Arbeitsspeicher. Beenden oder neu starten gibt ihn sofort und vollständig frei, der RAM nimmt keinen Schaden.")
    if win.get("treiber", 0) >= 4:
        st = "warn"
        text.append(f"Treiber belegen {win['treiber']:.1f} GB. Das ist ungewöhnlich viel und deutet auf ein Speicherleck in einem Treiber hin. Ein Neustart gibt es frei, danach Treiber aktualisieren.")
    if commit >= 0.9 or vm.percent >= 92:
        st = "fehler" if commit >= 0.95 else "warn"
        text.append("Der Speicher ist fast voll. Programme können abstürzen, und alles wird langsam.")
    groesste = sorted(liste, key=lambda x: -x[3])[:6]
    det = [f"{n} (PID {pid}): von {a:.1f} auf {b:.1f} GB in {f'{h:.0f} Stunden' if h >= 2 else f'{h * 60:.0f} Minuten'}" for pid, n, a, b, h in lecks[:6]]
    det += [f"{n} (PID {pid}): {gb:.1f} GB" for pid, _s, n, gb in groesste]
    if win.get("grenze"):
        det.append(f"Zugesagt: {win['commit']:.0f} von {win['grenze']:.0f} GB (RAM + Auslagerung) · Treiber {win['treiber']:.1f} GB")
    h = _helfer()
    det += [f"Von Jarvis selbst behoben {time.strftime('%d.%m. %H:%M', time.localtime(t))}: {x}" for t, x in (h.geheilt if h else [])]
    if not any(jetzt - x[0] >= 600 for v in alt.values() for x in v):
        det.append("Für Lecks vergleicht Jarvis mit früheren Prüfungen. Prüfe in 10 Minuten oder später noch einmal.")
    wen = [(pid, n, f"Es ist von {a:.1f} auf {b:.1f} GB gewachsen.") for pid, n, a, b, _h in lecks]
    if vm.percent >= 85 or commit >= 0.9:
        wen += [(pid, n, f"Es belegt {gb:.1f} GB.") for pid, _s, n, gb in groesste if gb >= 1]
    fx, da = [], set()
    for pid, n, was in wen:
        if _fremd(pid, n) and pid not in da:
            da.add(pid)
            fx.append(_kill_fix(pid, n, was))
    return P("leck", "system", "Speicherlecks", st, (f"{len(lecks)} {'Programm wächst' if len(lecks) == 1 else 'Programme wachsen'} ständig" if lecks else "Kein Programm wächst auffällig")
             + f" · {frei:.1f} GB frei", " ".join(text), det, fx[:6])


def _bremse_werte() -> dict:
    """CPU-Last, Takt-Grenze durch Wärme/Strom (100 = keine) und die Programme mit der meisten Last (in % der ganzen CPU)."""
    procs, kerne = [], psutil.cpu_count() or 1
    for p in psutil.process_iter(["name"]):
        try:
            p.cpu_percent(None)
            procs.append(p)
        except psutil.Error:
            continue
    grenze, c, z = 100.0, _clu(), None
    if IS_WIN and c:
        try:
            z = c._Pdh()
            z.takt = z._neu(r"\Processor Information(_Total)\% Performance Limit")
        except Exception:  # noqa: BLE001
            z = None
    psutil.cpu_percent(None)
    time.sleep(1.5)
    last, prog = psutil.cpu_percent(None), []
    for p in procs:
        try:
            v = p.cpu_percent(None) / kerne
            if v >= 3:
                prog.append((p.pid, p.info["name"] or "?", v))
        except psutil.Error:
            continue
    if z:
        z.dll.PdhCollectQueryData(z.q)
        grenze = min((v for _n, v in z._werte(z.takt) if v > 0), default=100.0)
    grad = c.cpu_temperatur(psutil)[0] if c else None
    return {"last": last, "takt": grenze, "grad": grad, "programme": sorted(prog, key=lambda x: -x[2])[:8]}


def _bremse_punkt(w: dict | None = None) -> dict | None:
    if w is None:
        if not psutil:
            return None
        w = _bremse_werte()
    st, text = "ok", []
    if w["last"] >= 85:
        st = "warn"
        text.append("Der Prozessor ist fast ausgelastet.")
    if w["takt"] < 80:
        st = "warn"
        text.append(f"Der Prozessor läuft gebremst (höchstens {w['takt']:.0f} % seiner Leistung). Ursache ist meist Wärme, der Energiesparplan oder der Akkubetrieb.")
    if (w["grad"] or 0) >= 85:
        st = "fehler" if w["grad"] >= 95 else "warn"
        text.append(f"Der Prozessor ist mit {w['grad']:.0f} °C sehr warm.")
    fx = [_kill_fix(pid, n, f"Es braucht gerade {v:.0f} % des Prozessors.") for pid, n, v in w["programme"] if _fremd(pid, n) and v >= 10][:5]
    if IS_WIN and w["takt"] < 80:
        fx.append(F("plan", "Energiesparplan „Ausbalanciert“ einschalten", "gering", "Stellt den Windows-Energiesparplan auf „Ausbalanciert“.", "Etwas mehr Stromverbrauch als im Energiesparmodus.",
                    "Der alte Plan steht danach in der Meldung und lässt sich in den Windows-Energieoptionen wieder wählen."))
    if (w["grad"] or 0) >= 85 or w["takt"] < 80:
        fx.append(selbst("staub", "Prozessor-Kühler reinigen", "kabel", ["Gerät ausschalten und den Netzstecker ziehen.", "Gehäuse öffnen und Kühler und Lüfter mit Druckluft ausblasen (Lüfter dabei festhalten).",
                                                                       "Prüfen, ob sich alle Lüfter drehen. Hilft das nicht: Wärmeleitpaste erneuern."], "Kühler auf der Hauptplatine"))
    return P("bremse", "system", "Prozessor-Last und Drosselung", st, f"{w['last']:.0f} % Last" + (f" · gebremst auf {w['takt']:.0f} %" if w["takt"] < 80 else " · nicht gebremst" if IS_WIN else "")
             + (f" · {w['grad']:.0f} °C" if w["grad"] else ""), " ".join(text), [f"{n} (PID {pid}): {v:.0f} %" for pid, n, v in w["programme"]], fx)


def _kireste_punkt() -> dict | None:
    h, c = _helfer(), _clu()
    if not h or not c:
        return None
    n = len(c.aufraeumen(psutil, h.daten, nur_zeigen=True))
    s = h.schutz.status()
    det = [f"{t}: {'nicht lesbar' if s[k]['grad'] is None else str(s[k]['grad']) + ' °C'}, Pause ab {s[k]['grenze']} °C" for k, t in (("cpu", "Prozessor"), ("gpu", "Grafikkarte"))]
    return P("kireste", "system", "Jarvis-KI auf diesem Gerät", "warn" if n else "ok", f"{n} übrig gebliebene KI-Prozesse" if n else f"Keine übrig gebliebenen KI-Prozesse · {h.grund or 'läuft normal'}",
             "Diese Prozesse gehören zu keinem laufenden Jarvis mehr und belegen nur Speicher." if n else "", det,
             [F("weg", "Übrig gebliebene KI-Prozesse beenden", "gering", "Beendet nur KI-Programme aus dem Jarvis-Ordner, die zu keinem laufenden Jarvis mehr gehören.", "Keins.", "")] if n else [])


def _do_bremsen(key: str, pt: dict, fx: dict) -> dict | None:
    if key == "gpu.jarvis":
        h = _helfer()
        if not h:
            raise RuntimeError("Auf diesem Gerät rechnet Jarvis nicht mit.")
        h.setzen(an=False)
        return {"ok": True, "meldung": "Jarvis rechnet auf diesem Gerät nicht mehr mit, die Grafikkarte ist frei. Wieder an mit ⏻ in der Kopfzeile.", "punkt": _drop_dyn(pt["id"], fx["id"])}
    if key == "kireste.weg":
        n = len(_clu().aufraeumen(psutil, _helfer().daten))
        return {"ok": True, "meldung": f"{n} KI-Prozesse beendet, der Speicher ist wieder frei.", "punkt": _mark_done(pt["id"], f"{n} beendet")}
    if key == "bremse.plan" and IS_WIN:
        alt = re.search(r"\((.+)\)", _run(["powercfg", "/getactivescheme"], 15)[1])
        code, out = _run(["powercfg", "/setactive", "SCHEME_BALANCED"], 15)
        if code:
            raise RuntimeError(f"Energiesparplan ließ sich nicht umstellen: {out[-200:]}")
        return {"ok": True, "meldung": "Energiesparplan steht auf „Ausbalanciert“." + (f" Vorher: {alt[1]}." if alt else ""), "punkt": _drop_dyn(pt["id"], fx["id"])}
    return None


def scan(tief: bool = False) -> dict:
    t0 = time.time()
    _prog("Starte Prüfung…", 3)
    d = _win_scan(tief) if IS_WIN else _lx_scan(tief)
    pts = d["punkte"]
    try:  # angeschlossene Geräte (Sven 19.12.)
        _prog("Lese angeschlossene Geräte…", 92)
        gl = geraete_liste()
        d.setdefault("_raw", {})["geraete"] = gl
        pts.append(_geraete_point(gl))
    except Exception as exc:  # noqa: BLE001
        print(f"[diag] Geräte: {exc}", flush=True)
    _prog("Suche, was das Gerät ausbremst…", 95)
    for f in (_gpu_punkt, _leck_punkt, _bremse_punkt, _kireste_punkt):
        try:
            if p := f():
                pts.append(p)
        except Abgebrochen:
            raise
        except Exception as exc:  # noqa: BLE001
            print(f"[diag] {f.__name__}: {exc}", flush=True)
    try:
        _more_fixes(pts, d.get("_raw") or {})
    except Exception as exc:  # noqa: BLE001 - Zusatz-Aktionen dürfen die Prüfung nie kaputt machen
        print(f"[diag] Zusatz-Aktionen: {exc}", flush=True)
    c = {k: sum(1 for p in pts if p["status"] == k) for k in ("fehler", "warn", "info", "ok")}
    d.update(zeit=time.time(), dauer=round(time.time() - t0), tief=tief, version=VERSION, plattform="windows" if IS_WIN else "linux",
             punktzahl=max(5, 100 - c["fehler"] * 8 - c["warn"] * 3 - c["info"]), zaehler=c, adminhelfer=admin_status())
    with _lock:
        _save(LAST_FILE, d)
    _prog("Fertig", 100)
    out = {k: v for k, v in d.items() if not k.startswith("_")}
    out["plan"] = plan_get()
    return out


def last() -> dict | None:
    d = _load(LAST_FILE)
    if not d:
        return None
    out = {k: v for k, v in d.items() if not k.startswith("_")}
    out["plan"] = plan_get()
    return out


def _find(punkt: str, fid: str) -> tuple[dict, dict, dict]:
    d = _load(LAST_FILE) or {}
    pt = next((p for p in d.get("punkte", []) if p["id"] == punkt), None)
    if not pt:
        raise RuntimeError("Diesen Punkt gibt es nicht (mehr). Bitte neu prüfen.")
    fx = next((f for f in pt.get("fixes", []) if f["id"] == fid), None)
    if not fx:
        raise RuntimeError("Diese Reparatur gibt es für den Punkt nicht (mehr). Bitte neu prüfen.")
    return pt, fx, d.get("_raw") or {}


def _mark_done(punkt: str, meldung: str, details=None) -> dict | None:
    with _lock:
        d = _load(LAST_FILE) or {}
        for p in d.get("punkte", []):
            if p["id"] == punkt:
                p["status"], p["wert"], p["fixes"] = "ok", "Behoben: " + meldung[:200], []
                if details:
                    p["details"] = [str(x) for x in details][:40]
                _save(LAST_FILE, d)
                return p
    return None


def fix(punkt: str, fid: str, opts: dict | None = None) -> dict:
    """Eine Reparatur ausführen (der Nutzer hat bestätigt). Neustart-Reparaturen laufen als Plan weiter."""
    opts = opts or {}
    try:
        pt, fx, raw = _find(punkt, fid)
    except RuntimeError as exc:
        return {"fehler": str(exc)}
    if fx.get("gefahr") == "hoch" and not opts.get("bestaetigt"):
        return {"fehler": "Hohes Risiko: bitte im Fenster bestätigen."}
    if fx.get("neustart") and not opts.get("_im_plan"):
        plan_set([{"punkt": punkt, "fix": fid}])
        return plan_run(opts)
    j = getattr(_tl, "job", None)
    if j is not None:  # für Prozent + Restzeit im Fenster (bei Plänen je Schritt neu)
        j.update(t_schritt=time.time(), dauer_s=_dauer_s(fx.get("dauer") or "") or 20, p=0, schritt=fx.get("name") or "")
    try:
        r = _do_fix(pt, fx, opts, raw)
    except Frage as q:
        return {"frage_endgueltig": True, "grund": q.grund, "groesse": q.groesse,
                "meldung": q.grund.rstrip(".") + ". Endgültig löschen?"}
    except Exception as exc:  # noqa: BLE001
        return {"fehler": str(exc)[:400]}
    if r.get("ok") and not r.get("neustart") and not r.get("suche") and not r.get("url") and punkt.split(":")[0] not in _MULTI and not fx.get("dyn") and not r.get("punkt"):
        r["punkt"] = _mark_done(punkt, r.get("meldung") or "erledigt", r.get("details"))
    elif r.get("ok") and punkt.split(":")[0] == "sfc" and not r.get("punkt"):
        r["punkt"] = _mark_done(punkt, r.get("meldung") or "geprüft")
    return r


def fix_async(punkt: str, fid: str, opts: dict | None = None, wait: float = 20) -> dict:
    """Wie fix(), aber lange Reparaturen laufen im Hintergrund weiter (Rückgabe {laeuft, job})."""
    return _bg(lambda: fix(punkt, fid, opts), wait, "beheben", f"{punkt}/{fid}")


def _dauer_s(txt: str) -> float:
    """„10–25 Minuten“, „30 Minuten bis 3 Stunden“, „5–15 Minuten, nicht ausschalten“ -> geschätzte Sekunden (Mitte)."""
    t = str(txt or "").lower()
    vals, pend = [], []
    for num, unit in re.findall(r"(\d+(?:[.,]\d+)?)\s*(sekunde\w*|minute\w*|min\b|stunde\w*|std\b)?", t):
        pend.append(float(num.replace(",", ".")))
        if unit:
            f = 1 if unit.startswith("sek") else 3600 if unit.startswith(("stu", "std")) else 60
            vals += [x * f for x in pend]
            pend = []
    vals += [x * 60 for x in pend]
    return sum(vals) / len(vals) if vals else 0.0


def _job_view(j: dict, now: float | None = None) -> dict:
    """Fortschritt in Prozent + ungefähre Restzeit. Echte Prozente (DISM, sfc, Prüfung), sonst aus der geschätzten Dauer."""
    now = now or time.time()
    t0 = j.get("t_schritt") or j["start"]
    el = max(0.0, now - t0)
    p = float(j.get("p") or 0)
    exp = float(j.get("dauer_s") or 0)
    rest, geschaetzt = None, False
    if 3 <= p < 100:
        rest = el * (100 - p) / p
    elif exp > 0:
        geschaetzt = True
        if el < exp:
            p = max(p, el / exp * 90)
            rest = exp - el
        else:  # dauert länger als geschätzt: langsam gegen 99 %
            p = max(p, min(99.0, 90 + 9 * (1 - exp / el)))
    return {"p": int(p), "rest": int(rest) if rest is not None else None, "geschaetzt": geschaetzt,
            "ueberzogen": bool(exp and el > exp and p < 100 and rest is None)}


def job(jid: str) -> dict:
    """Stand eines Auftrags. Fertige bleiben 15 Minuten abrufbar (Fenster und Gedanke fragen beide nach)."""
    _jobs_prune()
    j = _jobs.get(jid)
    if not j:
        return {"fehler": "Unbekannter Auftrag"}
    if j["fertig"]:
        return j["ergebnis"] or {"ok": True}
    return {"laeuft": True, "job": jid, "art": j.get("art", ""), "sekunden": round(time.time() - j["start"]),
            "schritt": j.get("schritt", ""), **_job_view(j)}


def _jobs_prune() -> None:
    now = time.time()
    for k, j in list(_jobs.items()):
        if j["fertig"] and now - j.get("ende", now) > 900:
            _jobs.pop(k, None)


def running() -> list[dict]:
    """Laufende Aufträge (Prüfung, Reparatur, Plan): ein neu geöffnetes Fenster hängt sich daran, statt neu zu starten."""
    now = time.time()
    return [{"job": j["id"], "art": j.get("art", ""), "was": j.get("was", ""), "tief": j.get("tief", False),
             "sekunden": round(now - j["start"]), "schritt": j.get("schritt", ""), **_job_view(j, now)}
            for j in list(_jobs.values()) if not j["fertig"]]


def stop_job(jid: str) -> dict:
    j = _jobs.get(jid)
    if not j or j["fertig"]:
        return {"ok": True}
    j["stopp"] = True
    return {"ok": True, "meldung": "Wird beim nächsten Schritt abgebrochen."}


# ---- Plan: mehrere Reparaturen nacheinander, übersteht Neustarts
PLAN_BAK = BASE / "plan-kopie.json"   # Zweitkopie: überlebt auch einen Absturz mitten im Schreiben


def plan_get() -> dict | None:
    for f in (PLAN_FILE, PLAN_BAK):
        p = _load(f)
        if p and p.get("schritte"):
            return p
    return None


def plan_set(schritte: list[dict]) -> dict:
    d = _load(LAST_FILE) or {}
    out = []
    for s in schritte[:30]:
        pt = next((p for p in d.get("punkte", []) if p["id"] == s.get("punkt")), None)
        fx = next((f for f in (pt or {}).get("fixes", []) if f["id"] == s.get("fix")), None)
        if pt and fx:
            out.append({"punkt": pt["id"], "fix": fx["id"], "name": fx["name"], "titel": pt["titel"], "neustart": bool(fx.get("neustart")),
                        "gefahr": fx.get("gefahr"), "status": "offen", "ergebnis": ""})
    # Neustart-Schritte ans Ende, damit möglichst viel vorher erledigt ist
    out.sort(key=lambda s: s["neustart"])
    plan = {"id": uuid.uuid4().hex[:8], "t": time.time(), "schritte": out, "wartet": ""}
    _save(PLAN_FILE, plan)
    _save(PLAN_BAK, plan)
    return plan


def plan_stop() -> None:
    for f in (PLAN_FILE, PLAN_BAK):
        try:
            f.unlink()
        except OSError:
            pass


PLAN_EVENT = None  # optional: Funktion(plan) bei jeder Änderung


def _plan_save(plan: dict) -> None:
    _save(PLAN_FILE, plan)
    _save(PLAN_BAK, plan)
    if PLAN_EVENT:
        try:
            PLAN_EVENT(plan)
        except Exception:  # noqa: BLE001
            pass


def plan_run(opts: dict | None = None, auto: bool = False) -> dict:
    """Nächste offene Schritte ausführen. Bei einem Neustart-Schritt: Plan merken, Neustart auslösen, Ende.
    auto=True (nach dem Neustart von selbst): hält vor dem nächsten Neustart-Schritt an und wartet auf den Nutzer."""
    opts = dict(opts or {})
    with _lock:
        plan = plan_get()
        if not plan:
            return {"plan": None, "meldung": "Kein Plan offen."}
        msgs = []
        for s in plan["schritte"]:
            if s["status"] in ("fertig", "fehler", "uebersprungen"):
                continue
            if s["status"] == "frage":
                if opts.get("ueberspringen"):
                    s["status"], s["ergebnis"] = "uebersprungen", "Übersprungen"
                    opts.pop("ueberspringen", None)
                    continue
                if not opts.get("endgueltig"):
                    plan["wartet"] = s["ergebnis"]
                    _plan_save(plan)
                    return {"plan": plan, "frage_endgueltig": True, "grund": s["ergebnis"]}
            if s["neustart"] and auto:
                plan["wartet"] = f"Nächster Schritt „{s['name']}“ braucht einen Neustart. Tippe auf „Jetzt fortsetzen“, wenn es passt."
                _plan_save(plan)
                return {"plan": plan}
            s["status"], s["t"] = "laeuft", time.time()
            plan["wartet"] = ""
            _plan_save(plan)
            r = fix(s["punkt"], s["fix"], {**opts, "_im_plan": True, "bestaetigt": True})
            opts.pop("endgueltig", None)
            if r.get("frage_endgueltig"):
                s["status"], s["ergebnis"] = "frage", r.get("grund", "")
                plan["wartet"] = r.get("grund", "")
                _plan_save(plan)
                return {"plan": plan, "frage_endgueltig": True, "grund": r.get("grund")}
            if r.get("fehler") or not r.get("ok", True):
                s["status"], s["ergebnis"] = "fehler", (r.get("fehler") or r.get("meldung") or "Fehler")[:300]
                _plan_save(plan)
                msgs.append(f"{s['name']}: {s['ergebnis']}")
                if (getattr(_tl, "job", None) or {}).get("stopp"):  # „Abbrechen“ gilt für den ganzen Plan, der Rest bleibt offen
                    return {"plan": plan, "fehler": "Plan abgebrochen. Offene Schritte kannst du später fortsetzen."}
                continue
            if r.get("neustart"):
                s["boot"] = _boot_time()
                nach_neustart_starten()
                s["alt"] = r.get("alt", "")
                s["ergebnis"] = (r.get("meldung") or "")[:300]
                plan["wartet"] = f"Neustart für „{s['name']}“. Jarvis macht danach an dieser Stelle weiter."
                _plan_save(plan)
                if not r.get("_rebooting"):
                    _reboot_soon()
                return {"plan": plan, "neustart": True, "meldung": plan["wartet"]}
            s["status"], s["ergebnis"] = "fertig", (r.get("meldung") or "Erledigt")[:300]
            _plan_save(plan)
            msgs.append(f"{s['name']}: {s['ergebnis']}")
        plan["wartet"] = ""
        plan["fertig"] = True
        _plan_save(plan)
        return {"plan": plan, "meldung": "Plan abgeschlossen. " + " · ".join(msgs)[:600]}


def _after_boot_result(s: dict) -> str:
    base = s["punkt"].split(":")[0] + "." + s["fix"].split(":")[0].split("-")[0]
    if base.endswith(".memtest"):
        return memtest_auswerten(float(s.get("t") or 0))
    if IS_WIN and base == "dirty.fix":
        j = _psj("Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Wininit'} -MaxEvents 1 | %{@{m=\"$($_.Message)\"}} | ConvertTo-Json", 60) or {}
        m = str(j.get("m") or "")
        return "Dateisystem geprüft: keine Probleme." if re.search(r"keine Probleme|no problems", m, re.I) else ("Dateisystem geprüft und repariert." if m else "Prüfung lief beim Start.")
    if base == "bios.update":
        new = (_psj("(Get-CimInstance Win32_BIOS) | %{@{v=$_.SMBIOSBIOSVersion}} | ConvertTo-Json", 30) or {}).get("v") if IS_WIN else \
            (_run(["vcgencmd", "bootloader_version"], 10)[1].splitlines() or [""])[0] if _is_pi() else _rd("/sys/class/dmi/id/bios_version")
        return f"Firmware jetzt: {new}" if new else "Neustart erledigt."
    return "Nach dem Neustart erledigt."


_RESUME_LOCK = threading.Lock()
RESUME_LOG = BASE / "fortsetzen.log"


def _resume_log(text: str) -> None:
    try:
        BASE.mkdir(parents=True, exist_ok=True)
        with open(RESUME_LOG, "a", encoding="utf-8") as f:
            f.write(f"{_dt.datetime.now():%d.%m. %H:%M:%S} {text}\n")
    except OSError:
        pass


def resume_after_boot() -> dict | None:
    """Beim Start von Jarvis aufrufen (mehrfach erlaubt, z. B. nach 25 s, 90 s, 5 min und beim Öffnen des Fensters):
    einen über den Neustart gelaufenen Schritt abschließen und den Plan fortsetzen. Auch nach einem Bluescreen."""
    if not _RESUME_LOCK.acquire(blocking=False):
        return None
    try:
        return _resume_after_boot()
    except Exception as exc:  # noqa: BLE001
        _resume_log(f"Fehler: {exc}")
        raise
    finally:
        _RESUME_LOCK.release()


def _resume_after_boot() -> dict | None:
    plan = plan_get()
    if not plan or plan.get("fertig"):
        mt = _memtest_offen()   # Speichertest ohne Plan (z. B. Plan-Datei durch Bluescreen verloren)
        if mt:
            msg = memtest_auswerten(mt)
            _memtest_fertig(msg)
            _resume_log("Speichertest ausgewertet (ohne Plan): " + msg)
            return {"plan": plan, "meldung": "Speichertest: " + msg}
        return None
    changed = False
    for s in plan["schritte"]:
        if s["status"] == "laeuft" and s.get("neustart") and s.get("boot") and _boot_time() > float(s["boot"]) + 30:
            try:
                s["ergebnis"] = _after_boot_result(s)
            except Exception as exc:  # noqa: BLE001 - ein Fehler beim Auswerten darf das Fortsetzen nie verhindern
                s["ergebnis"] = f"Neustart erledigt (Auswertung ging nicht: {str(exc)[:120]})"
            s["status"] = "fertig"
            if s["fix"].split(":")[0].split("-")[0] == "memtest":
                _memtest_fertig(s["ergebnis"])
            _resume_log(f"Schritt „{s.get('name')}“ nach Neustart abgeschlossen: {s['ergebnis']}")
            changed = True
        elif s["status"] == "laeuft" and not s.get("neustart"):
            s["status"], s["ergebnis"] = "offen", "Wurde unterbrochen, läuft erneut"  # z. B. Jarvis wurde beendet
            changed = True
    if not changed:
        return None
    plan["wartet"] = ""
    _plan_save(plan)
    return plan_run(auto=True)


# ====================================================================== Eine Schnittstelle für Server, PC-Client, Pi und Kommandozeile
def _bg(fn, wait: float = 20.0, art: str = "", was: str = "", **extra) -> dict:
    """Funktion im Hintergrund starten, bis zu wait Sekunden auf das Ergebnis warten, sonst {laeuft, job}.
    Läuft schon eine Prüfung bzw. ein Plan, wird kein zweiter gestartet: die Antwort zeigt auf den laufenden."""
    _jobs_prune()
    if art in ("scan", "plan"):
        cur = next((j for j in list(_jobs.values()) if not j["fertig"] and j.get("art") == art), None)
        if cur is not None:
            return {"laeuft": True, "job": cur["id"], "art": art, "schon": True, "plan": plan_get(),
                    "schritt": cur.get("schritt", ""), "p": cur.get("p", 0)}
    jid = uuid.uuid4().hex[:12]
    j = {"id": jid, "start": time.time(), "fertig": False, "ergebnis": None, "art": art, "was": was, **extra}
    _jobs[jid] = j

    def run():
        _tl.job = j
        try:
            j["ergebnis"] = fn()
        except Abgebrochen as exc:
            j["ergebnis"] = {"fehler": str(exc) or "Abgebrochen.", "abgebrochen": True}
        except Exception as exc:  # noqa: BLE001
            j["ergebnis"] = {"fehler": str(exc)[:300]}
        j["fertig"], j["ende"] = True, time.time()
        _tl.job = None
    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(wait)
    if j["fertig"]:
        _jobs.pop(jid, None)
        return j["ergebnis"]
    return {"laeuft": True, "job": jid, "art": art, "plan": plan_get(), "schritt": j.get("schritt", ""), **_job_view(j)}


def handle(a: dict) -> dict:
    """aktion: letzte | scan | beheben | geraete | geraet | job | plan | weiter | plan_stop | sicherungen | zurueck | admin | admin_setup"""
    akt = str(a.get("aktion") or "letzte")
    opts = {"bestaetigt": bool(a.get("bestaetigt")), "endgueltig": bool(a.get("endgueltig")), "ueberspringen": bool(a.get("ueberspringen")),
            "lokal_oeffnen": a.get("lokal_oeffnen", True)}
    if akt == "letzte":
        r = last() or {"leer": True, "plan": plan_get(), "plattform": "windows" if IS_WIN else "linux"}
        if r.get("punkte") and int(r.get("version") or 0) < VERSION:
            r["veraltet"] = True   # Prüfung stammt von einer älteren Jarvis-Version: ihre Behebungen fehlen -> Fenster prüft neu (Sven 19.12.)
        if IS_WIN:
            try:  # immer den echten Stand zeigen, nicht den von der letzten Prüfung
                r["adminhelfer"] = admin_status()
            except Exception:  # noqa: BLE001
                pass
        r["auftraege"] = running()
        if _resume_faellig():
            threading.Thread(target=lambda: _safe(resume_after_boot), daemon=True).start()
            r["fortsetzen"] = True
        return r
    if akt == "laufend":
        return {"auftraege": running()}
    if akt == "scan":
        tief = bool(a.get("tief"))
        return _bg(lambda: scan(tief), float(a.get("warten") or 170), "scan", "Tiefenscan" if tief else "Prüfung", tief=tief)
    if akt == "beheben":
        return _bg(lambda: fix(str(a.get("punkt", "")), str(a.get("fix", "")), opts), float(a.get("warten") or 20),
                   "beheben", f"{a.get('punkt', '')}/{a.get('fix', '')}")
    if akt == "job":
        return job(str(a.get("id", "")))
    if akt == "abbrechen":
        return stop_job(str(a.get("id", "")))
    if akt == "plan":
        cur = next((j for j in list(_jobs.values()) if not j["fertig"] and j.get("art") == "plan"), None)
        if cur is None:
            plan_set([s for s in a.get("schritte") or [] if isinstance(s, dict)])
        return _bg(lambda: plan_run(opts), float(a.get("warten") or 20), "plan", "Reparatur-Plan")
    if akt == "weiter":
        return _bg(lambda: plan_run(opts), float(a.get("warten") or 20), "plan", "Reparatur-Plan")
    if akt == "plan_stop":
        plan_stop()
        return {"ok": True, "plan": None}
    if akt == "sicherungen":
        return {"sicherungen": backups(), "hinweis": "Gelöschte Dateien liegen im Papierkorb des Geräts."}
    if akt == "zurueck":
        return restore(str(a.get("id", "")))
    if akt == "geraete":
        return {"geraete": geraete_liste()}
    if akt == "geraet":
        name = str(a.get("name") or "")
        return _bg(lambda: geraet_frage(name), float(a.get("warten") or 60), "geraet", f"Gerät „{name}“ untersuchen")
    if akt == "admin":
        return admin_status()
    if akt == "admin_setup":
        return admin_setup(bool(a.get("entfernen")))
    return {"fehler": f"Unbekannte Aktion {akt}"}



# ====================================================================== Kommandozeile
def _main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 0
    if argv[0] == "--admin-job" and len(argv) > 1:
        _run_job_dir(Path(argv[1]))
        return 0
    if argv[0] in ("--setup-admin", "--remove-admin"):
        user = argv[1] if len(argv) > 1 and not argv[1].startswith("--") else os.environ.get("USERNAME", "")
        r = _setup_admin_elevated(user, argv[0] == "--remove-admin")
        if "--admin-job" in argv and argv.index("--admin-job") + 1 < len(argv):
            _run_job_dir(Path(argv[argv.index("--admin-job") + 1]))
        return 0 if r.get("ok") else 1
    if argv[0] == "scan":
        print(json.dumps(scan("--tief" in argv), ensure_ascii=False, indent=1))
        return 0
    if argv[0] == "fix" and len(argv) >= 3:
        print(json.dumps(fix(argv[1], argv[2], {"bestaetigt": True, "endgueltig": "--endgueltig" in argv}), ensure_ascii=False, indent=1))
        return 0
    if argv[0] == "recycle":
        paths = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]
        print(json.dumps(recycle([p for p in paths if p != "--endgueltig"], "--endgueltig" in argv), ensure_ascii=False))
        return 0
    if argv[0] == "resume":
        print(json.dumps(resume_after_boot(), ensure_ascii=False))
        return 0
    print("Unbekannter Befehl")
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
