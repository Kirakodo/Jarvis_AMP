#!/usr/bin/env python3
"""Raspberry-Pi-Image auf eine SD-Karte schreiben (nur Standardbibliothek, Windows + Linux).

Zwei Rollen in einer Datei:
* Bibliothek im HUD-Dienst (PC oder Jarvis-Knoten): karten(), start(), stand(), abbrechen().
* Schreiber mit Admin-Rechten: jarvis_sd.py --schreiben <auftrag.json> (Windows fragt vorher, Linux: root/sudo/pkexec).

Sicherheit: Es werden nur Wechsel-Speicher angeboten (SD-Leser, USB-Kartenleser). Alles, wovon der Rechner startet, feste und
externe Festplatten und Speicher mit dem System darauf sind ausgeschlossen. Der Schreiber sieht selbst noch einmal nach und
bricht ab, wenn die gewählte Karte nicht mehr genau dieselbe ist (Nummer, Kennung, Größe).

Ablauf: Image laden und prüfen (SHA-256) -> Karte leeren -> schreiben, der Anfang (Partitionstabelle) bleibt zurück -> alles
zurücklesen und vergleichen -> jarvis.txt mit WLAN und Jarvis-Zugang füllen -> Anfang schreiben -> auswerfen. Bricht es
mittendrin ab, ist die Karte leer statt halb startfähig.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import lzma
import os
import queue
import re
import secrets
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

IS_WIN = os.name == "nt"
MIB = 1024 * 1024
BLOCK = 4 * MIB
KOPF = MIB                       # so viel vom Anfang kommt zuletzt auf die Karte
MIN_GROESSE = 3_600_000_000      # ab 4 GB
MAX_GROESSE = 1_100_000_000_000  # größer = eher Festplatte als Karte
NOWIN = 0x08000000 if IS_WIN else 0
KEYS = ("NAME", "WLAN_NAME", "WLAN_PASSWORT", "WLAN_LAND", "JARVIS_ADRESSE", "JARVIS_PASSWORT", "FINGERABDRUCK")


class Abbruch(Exception):
    pass


# ================================================================ Karten finden
_PS = r"""
$ErrorActionPreference='SilentlyContinue'
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding $false
$w=@{}; Get-CimInstance Win32_DiskDrive | ForEach-Object { $w[[int]$_.Index]=$_ }
$o=@(Get-Disk | ForEach-Object { $d=$_; $x=$w[[int]$d.Number]
  $v=@(Get-Partition -DiskNumber $d.Number | Where-Object { [string]$_.DriveLetter -match '[A-Za-z]' } | ForEach-Object {
    $l=[string]$_.DriveLetter; $n=[string](Get-Volume -DriveLetter $l).FileSystemLabel; @{b=$l;n=$n} })
  @{nr=[int]$d.Number;name=[string]$d.FriendlyName;groesse=[int64]$d.Size;bus=[string]$d.BusType;boot=[bool]$d.IsBoot;
    system=[bool]$d.IsSystem;ro=[bool]$d.IsReadOnly;medium=[string]$x.MediaType;faehig=@($x.Capabilities | ForEach-Object {[int]$_});
    pnp=[string]$x.PNPDeviceID;lw=$v} })
@{sys=[string]$env:SystemDrive;disks=$o} | ConvertTo-Json -Depth 5 -Compress
"""


def _liste(x) -> list:
    return x if isinstance(x, list) else [] if x is None else [x]


def _gb(n: int) -> str:
    g = n / 1e9
    for nenn in (4, 8, 16, 32, 64, 128, 256, 512, 1000):  # Aufdruck auf der Karte statt krummer Zahl
        if nenn * 0.88 <= g <= nenn * 1.03:
            return f"{nenn} GB" if nenn < 1000 else "1 TB"
    return f"{g:.1f} GB".replace(".", ",")


def _karte(kid: str, name: str, groesse: int, bus: str, laufwerke: list[str], ro: bool) -> dict:
    name = re.sub(r"\s+", " ", re.sub(r"\bUSB Device\b", "", name or "")).strip() or "SD-Karte"
    sicher = bus.upper() in ("SD", "MMC") or bool(re.search(r"\b(sd|sdhc|sdxc|mmc|card|reader|kartenleser)\b|card\s*reader|sd[/ ]?mmc|micro\s?sd", name, re.I))
    return {"id": kid, "name": name, "groesse": groesse, "gb": _gb(groesse), "bus": bus, "laufwerke": laufwerke, "sd": sicher,
            "gesperrt": "Der Schreibschutz ist an (kleiner Schieber an der Karte oder am Adapter)." if ro else "",
            "text": f"{name}, {_gb(groesse)}" + (f" ({', '.join(laufwerke)})" if laufwerke else "")}


def filter_windows(d: dict) -> list[dict]:
    """Aus der Windows-Liste nur Speicher, die wirklich eine Karte sein können. Im Zweifel: nicht anbieten."""
    sysd = str(d.get("sys") or "C:")[:1].upper()
    out = []
    for x in _liste(d.get("disks")):
        if not isinstance(x, dict):
            continue
        lw = [v for v in _liste(x.get("lw")) if isinstance(v, dict)]
        bus, medium = str(x.get("bus") or "").upper(), str(x.get("medium") or "").lower()
        faehig, g = _liste(x.get("faehig")), int(x.get("groesse") or 0)
        if x.get("boot") or x.get("system") or x.get("boot") is None or x.get("system") is None:
            continue
        if bus not in ("USB", "SD", "MMC") or 7 not in faehig:   # 7 = Wechselmedium
            continue
        if "fixed" in medium or "external" in medium or "fest" in medium or "extern" in medium:
            continue
        if any(str(v.get("b") or "").upper() == sysd for v in lw) or not x.get("pnp"):
            continue
        if not MIN_GROESSE <= g <= MAX_GROESSE:   # auch leere Fächer im Kartenleser (Größe 0)
            continue
        out.append(_karte(f"win|{int(x['nr'])}|{x['pnp']}|{g}", str(x.get("name") or ""), g, bus,
                          [f"{v['b']}:" + (f" {v['n']}" if v.get("n") else "") for v in lw if v.get("b")], bool(x.get("ro"))))
    return out


def filter_linux(d: dict, root: set[str], typ=lambda n: "") -> list[dict]:
    """Aus der lsblk-Liste nur Wechsel-Speicher ohne System darauf. root = Laufwerke, die der Rechner selbst braucht."""
    out = []
    for x in _liste(d.get("blockdevices")):
        n = str(x.get("name") or "")
        if x.get("type") != "disk" or n in root or not re.fullmatch(r"sd[a-z]+|mmcblk\d+", n):
            continue
        teile, stapel = [], [x]
        while stapel:
            t = stapel.pop()
            teile.append(t)
            stapel += _liste(t.get("children"))
        orte = [m for t in teile for m in (_liste(t.get("mountpoints")) or _liste(t.get("mountpoint"))) if m]
        if any(not re.match(r"^/(run/)?(media|mnt)(/|$)", m) or m.startswith("/media/root-ro") for m in orte):
            continue   # eingehängt als /, /boot, /home, [SWAP] …: gehört dem Rechner
        if any(t.get("type") in ("crypt", "lvm") or str(t.get("type") or "").startswith("raid") for t in teile[1:]):
            continue
        rm = x.get("rm") in (True, "1", 1)
        if n.startswith("mmcblk"):
            if typ(n) != "SD":   # eMMC ist fest verbaut
                continue
            bus = "SD"
        elif x.get("tran") == "usb" and rm:
            bus = "USB"
        else:
            continue
        g = int(x.get("size") or 0)
        if not MIN_GROESSE <= g <= MAX_GROESSE:
            continue
        name = " ".join(str(x.get(k) or "").strip() for k in ("vendor", "model")).strip() or ("SD-Karte" if bus == "SD" else "USB-Kartenleser")
        labels = [str(t.get("label")) for t in teile[1:] if t.get("label")]
        out.append(_karte(f"lin|{n}|{x.get('serial') or ''}|{g}", name, g, bus, [f"/dev/{n}" + (f" {', '.join(labels)}" if labels else "")],
                          x.get("ro") in (True, "1", 1)))
    return out


def _lies(p: str) -> str:
    try:
        return Path(p).read_text(errors="replace").strip()
    except OSError:
        return ""


def _linux_root() -> set[str]:
    """Laufwerke, von denen der Rechner läuft (auch hinter LVM/Overlay)."""
    quellen = set()
    for ln in _lies("/proc/mounts").splitlines():
        p = ln.split()
        if len(p) > 1 and p[0].startswith("/dev/") and (not re.match(r"^/(run/)?(media|mnt)(/|$)", p[1]) or p[1] == "/media/root-ro"):
            quellen.add(p[0])
    quellen |= {ln.split()[0] for ln in _lies("/proc/swaps").splitlines()[1:] if ln.startswith("/dev/")}
    m = re.search(r"\broot=(\S+)", _lies("/proc/cmdline"))
    if m:
        r = m.group(1)
        for pre, ort in (("PARTUUID=", "by-partuuid"), ("UUID=", "by-uuid"), ("LABEL=", "by-label")):
            if r.startswith(pre):
                r = f"/dev/disk/{ort}/{r[len(pre):]}"
        quellen.add(r)
    out = set()

    def hoch(n: str) -> None:
        sl = Path("/sys/class/block") / n / "slaves"
        kinder = [p.name for p in sl.iterdir()] if sl.is_dir() else []
        for k in kinder:
            hoch(k)
        with contextlib.suppress(OSError):
            q = (Path("/sys/class/block") / n).resolve()
            out.add(q.parent.name if (q / "partition").exists() else n)
    for q in quellen:
        with contextlib.suppress(OSError):
            hoch(Path(os.path.realpath(q)).name)
    return out


def karten() -> list[dict]:
    if IS_WIN:
        import base64  # noqa: PLC0415
        enc = base64.b64encode(_PS.encode("utf-16-le")).decode()
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                           capture_output=True, timeout=60, stdin=subprocess.DEVNULL, creationflags=NOWIN)
        txt = r.stdout.decode("utf-8", "replace").strip().lstrip("\ufeff")
        if not txt.startswith("{"):
            raise RuntimeError("Windows zeigt die Laufwerke nicht an. PC neu starten und nochmal versuchen.")
        return filter_windows(json.loads(txt))
    if sys.platform == "darwin":
        raise RuntimeError("Karten beschreiben geht am Windows-PC, Linux-PC oder Jarvis-Knoten, nicht am Mac.")
    if not shutil.which("lsblk"):
        raise RuntimeError("lsblk fehlt auf diesem Gerät.")
    r = subprocess.run(["lsblk", "-J", "-b", "-o", "NAME,SIZE,TYPE,TRAN,RM,RO,MOUNTPOINT,LABEL,MODEL,VENDOR,SERIAL"],
                       capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    return filter_linux(json.loads(r.stdout or b"{}"), _linux_root(), lambda n: _lies(f"/sys/block/{n}/device/type"))


# ================================================================ xz: entpackte Größe aus dem Verzeichnis am Dateiende
def xz_groesse(ende: bytes) -> int:
    """Entpackte Größe aus dem Ende einer .xz-Datei (Index + Fuß). 0 = nicht lesbar."""
    ende = ende.rstrip(b"\0") if len(ende) % 4 == 0 and ende.endswith(b"\0\0\0\0") else ende
    if len(ende) < 24 or ende[-2:] != b"YZ":
        return 0
    back = (struct.unpack("<I", ende[-8:-4])[0] + 1) * 4
    idx = ende[-12 - back:-12] if len(ende) >= back + 12 else b""
    if not idx or idx[0] != 0:
        return 0
    pos = 1

    def zahl() -> int:
        nonlocal pos
        v = s = 0
        while True:
            b = idx[pos]
            pos += 1
            v |= (b & 0x7F) << s
            if not b & 0x80:
                return v
            s += 7
    try:
        return sum((zahl(), zahl())[1] for _ in range(zahl()))
    except IndexError:
        return 0


# ================================================================ Image holen
def _oeffnen(url: str, ab: int = 0, bis: str = ""):
    h = {"User-Agent": "jarvis-hud"}
    if ab or bis:
        h["Range"] = f"bytes={ab}-{bis}"
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60)


def netz_stuecke(url: str, groesse: int, stop=lambda: False, versuche: int = 12):
    """Datei in Stücken aus dem Netz, nach Abbrüchen an derselben Stelle weiter."""
    pos, fehl = 0, 0
    while pos < groesse:
        try:
            with _oeffnen(url, pos) as r:
                if pos and r.status != 206:
                    raise OSError("Server kann nicht fortsetzen")
                while True:
                    if stop():
                        raise Abbruch("abgebrochen")
                    b = r.read(MIB)
                    if not b:
                        break
                    pos += len(b)
                    fehl = 0
                    yield b
            if pos < groesse:
                raise OSError("Verbindung endete zu früh")
        except (OSError, urllib.error.URLError) as exc:
            fehl += 1
            if fehl > versuche:
                raise RuntimeError(f"Das Image lässt sich nicht laden ({exc}). Internet prüfen.") from None
            for _ in range(min(30, 3 * fehl)):
                if stop():
                    raise Abbruch("abgebrochen") from None
                time.sleep(1)


def datei_stuecke(p: Path, stop=lambda: False):
    with open(p, "rb") as f:
        while b := f.read(MIB):
            if stop():
                raise Abbruch("abgebrochen")
            yield b


def netz_xz_groesse(url: str, groesse: int) -> int:
    try:
        with _oeffnen(url, max(0, groesse - 65536), str(groesse - 1)) as r:
            return xz_groesse(r.read()) if r.status == 206 else 0
    except (OSError, urllib.error.URLError):
        return 0


def _sha(p: Path, stop=lambda: False) -> str:
    h = hashlib.sha256()
    for b in datei_stuecke(p, stop):
        h.update(b)
    return h.hexdigest()


# ================================================================ jarvis.txt im FAT der Boot-Partition ersetzen
class Fat:
    """Kleiner FAT16/FAT32-Zugriff: ersetzt den Inhalt einer vorhandenen Datei im Hauptverzeichnis, ohne neue Cluster."""

    def __init__(self, lesen, schreiben, start: int):
        self.lesen, self.schreiben, self.start = lesen, schreiben, start
        b = lesen(start, 512)
        if b[510:512] != b"\x55\xaa":
            raise RuntimeError("Boot-Partition nicht lesbar")
        self.sek, self.spc, res, self.nfat = struct.unpack("<HBHB", b[11:17])
        self.rootn = struct.unpack("<H", b[17:19])[0]
        f16 = struct.unpack("<H", b[22:24])[0]
        self.fat32 = f16 == 0
        fatsz = struct.unpack("<I", b[36:40])[0] if self.fat32 else f16
        if self.sek not in (512, 1024, 2048, 4096) or not self.spc:
            raise RuntimeError("Boot-Partition ist kein FAT")
        self.fat = start + res * self.sek
        self.rootdir = self.fat + self.nfat * fatsz * self.sek
        self.daten = self.rootdir + self.rootn * 32
        self.wurzel = struct.unpack("<I", b[44:48])[0] if self.fat32 else 0
        self.cl = self.spc * self.sek

    def kette(self, c: int) -> list[int]:
        out = []
        while c >= 2 and len(out) < 4096:
            out.append(c)
            if self.fat32:
                c = struct.unpack("<I", self.lesen(self.fat + c * 4, 4))[0] & 0x0FFFFFFF
                if c >= 0x0FFFFFF8:
                    break
            else:
                c = struct.unpack("<H", self.lesen(self.fat + c * 2, 2))[0]
                if c >= 0xFFF8:
                    break
        return out

    def ort(self, c: int) -> int:
        return self.daten + (c - 2) * self.cl

    def eintrag(self, name83: bytes) -> tuple[int, bytes]:
        teile = [(self.ort(c), self.cl) for c in self.kette(self.wurzel)] if self.fat32 else [(self.rootdir, self.rootn * 32)]
        for off, n in teile:
            d = self.lesen(off, n)
            for i in range(0, n, 32):
                if d[i] == 0:
                    raise FileNotFoundError(name83.decode())
                if d[i:i + 11] == name83 and not d[i + 11] & 0x18:
                    return off + i, d[i:i + 32]
        raise FileNotFoundError(name83.decode())

    def ersetzen(self, name83: bytes, inhalt: bytes) -> None:
        off, e = self.eintrag(name83)
        cl = self.kette(struct.unpack("<H", e[26:28])[0] | (struct.unpack("<H", e[20:22])[0] << 16 if self.fat32 else 0))
        if len(inhalt) > len(cl) * self.cl:
            raise RuntimeError("Die Einstellungen passen nicht in jarvis.txt (zu lange Werte).")
        # kürzer als vorher: mit Leerzeilen auffüllen, sonst hat die Datei mehr Cluster als ihre Größe (Dateisystemfehler)
        inhalt = inhalt.ljust((len(cl) - 1) * self.cl + 1, b"\n")
        voll = inhalt + b"\0" * (len(cl) * self.cl - len(inhalt))
        for i, c in enumerate(cl):
            self.schreiben(self.ort(c), voll[i * self.cl:(i + 1) * self.cl])
        self.schreiben(off + 28, struct.pack("<I", len(inhalt)))

    def inhalt(self, name83: bytes) -> bytes:
        _off, e = self.eintrag(name83)
        cl = self.kette(struct.unpack("<H", e[26:28])[0] | (struct.unpack("<H", e[20:22])[0] << 16 if self.fat32 else 0))
        return b"".join(self.lesen(self.ort(c), self.cl) for c in cl)[:struct.unpack("<I", e[28:32])[0]]


JARVIS_TXT = b"JARVIS  TXT"


def boot_start(kopf: bytes) -> int:
    """Anfang der Boot-Partition (FAT) aus der Partitionstabelle (MBR)."""
    if kopf[510:512] == b"\x55\xaa":
        for i in range(4):
            e = kopf[446 + 16 * i:462 + 16 * i]
            if e[4] in (0x0B, 0x0C, 0x0E, 0x06, 0x04):
                return struct.unpack("<I", e[8:12])[0] * 512
    raise RuntimeError("Im Image fehlt die Boot-Partition.")


def konfig_text(c: dict) -> bytes:
    """Inhalt von jarvis.txt. Werte in Anführungszeichen, damit Leerzeichen und # am Rand erhalten bleiben."""
    zeilen = ["# Von Jarvis beim Beschreiben eingetragen. Der Pi übernimmt es beim ersten Start und löscht dann die Passwörter."]
    for k in KEYS:
        v = str(c.get(k) or "")
        if re.search(r"[\r\n\0]", v):
            raise RuntimeError(f"{k}: Zeilenumbruch ist nicht erlaubt.")
        zeilen.append(f'{k}="{v}"' if v else f"{k}=")
    return ("\r\n".join([*zeilen, "SSH=nein", "PI_PASSWORT="]) + "\r\n").encode("utf-8")


# ================================================================ Karte öffnen
class DateiZiel:
    """Linux-Blockgerät (und in Tests eine normale Datei)."""

    def __init__(self, pfad: str, excl: bool = True):
        self.pfad = pfad
        self.fd = os.open(pfad, os.O_RDWR | (os.O_EXCL if excl else 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_CLOEXEC", 0))

    def lesen(self, off: int, n: int) -> bytes:
        os.lseek(self.fd, off, os.SEEK_SET)
        out = b""
        while len(out) < n:
            b = os.read(self.fd, n - len(out))
            if not b:
                break
            out += b
        return out

    def schreiben(self, off: int, b: bytes) -> None:
        os.lseek(self.fd, off, os.SEEK_SET)
        v = memoryview(b)
        while v:
            v = v[os.write(self.fd, v):]

    def sync(self, vergessen: bool = False) -> None:
        os.fsync(self.fd)
        if vergessen and hasattr(os, "posix_fadvise"):   # beim Prüfen wirklich von der Karte lesen, nicht aus dem Speicher
            os.posix_fadvise(self.fd, 0, 0, os.POSIX_FADV_DONTNEED)

    def zu(self) -> None:
        with contextlib.suppress(OSError):
            os.close(self.fd)


class WinZiel:
    """\\\\.\\PhysicalDriveN über die Windows-API. Lesen und Schreiben nur in ganzen 4-KiB-Schritten."""

    def __init__(self, nr: int):
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
        self.ct, self.wt = ctypes, wintypes
        k = self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k.ReadFile.argtypes = k.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        k.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_longlong, ctypes.c_void_p, wintypes.DWORD]
        k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                      ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        k.FlushFileBuffers.argtypes = k.CloseHandle.argtypes = [wintypes.HANDLE]
        self.vol: list = []
        self.h = self._auf(rf"\\.\PhysicalDrive{nr}")

    def _auf(self, pfad: str):
        for _ in range(10):
            h = self.k.CreateFileW(pfad, 0xC0000000, 3, None, 3, 0, None)   # lesen+schreiben, geteilt, vorhanden
            if h not in (None, self.wt.HANDLE(-1).value):
                return h
            time.sleep(0.5)
        raise self._fehler("öffnen")

    def _fehler(self, was: str) -> RuntimeError:
        c = self.ct.get_last_error()
        t = {5: "Windows verweigert den Zugriff. Offene Fenster mit der Karte schließen; ein Virenschutz mit Ordnerschutz kann das auch blockieren.",
             19: "Die Karte ist schreibgeschützt (Schieber am Adapter prüfen).", 21: "Die Karte ist nicht mehr da.", 1167: "Die Karte ist nicht mehr da.",
             23: "Die Karte meldet Lesefehler, sie ist wahrscheinlich defekt.", 1117: "Die Karte meldet Schreibfehler, sie ist wahrscheinlich defekt."}
        return RuntimeError(t.get(c, f"Karte lässt sich nicht {was} (Windows-Fehler {c})."))

    def ioctl(self, code: int, h=None) -> bool:
        n = self.wt.DWORD()
        return bool(self.k.DeviceIoControl(h or self.h, code, None, 0, None, 0, self.ct.byref(n), None))

    def sperren(self, buchstaben: list[str]) -> None:
        """Laufwerksbuchstaben der Karte sperren, damit Windows beim Schreiben nicht dazwischenfunkt."""
        for b in buchstaben:
            h = self.k.CreateFileW(rf"\\.\{b}:", 0xC0000000, 3, None, 3, 0, None)
            if h in (None, self.wt.HANDLE(-1).value):
                continue
            for _ in range(6):
                if self.ioctl(0x00090018, h):      # FSCTL_LOCK_VOLUME
                    break
                time.sleep(0.5)
            self.ioctl(0x00090020, h)              # FSCTL_DISMOUNT_VOLUME
            self.vol.append(h)

    def _hin(self, off: int) -> None:
        if not self.k.SetFilePointerEx(self.h, off, None, 0):
            raise self._fehler("ansteuern")

    def lesen(self, off: int, n: int) -> bytes:
        a, e = off // 4096 * 4096, -(-(off + n) // 4096) * 4096
        buf, got, out = self.ct.create_string_buffer(e - a), self.wt.DWORD(), b""
        self._hin(a)
        while len(out) < e - a:
            if not self.k.ReadFile(self.h, buf, e - a - len(out), self.ct.byref(got), None):
                raise self._fehler("lesen")
            if not got.value:
                break
            out += buf.raw[:got.value]
        return out[off - a:off - a + n]

    def schreiben(self, off: int, b: bytes) -> None:
        a, e = off // 4096 * 4096, -(-(off + len(b)) // 4096) * 4096
        if a != off or e != off + len(b):
            alt = self.lesen(a, e - a)
            b = alt[:off - a] + bytes(b) + alt[off - a + len(b):]
        self._hin(a)
        got = self.wt.DWORD()
        if not self.k.WriteFile(self.h, bytes(b), len(b), self.ct.byref(got), None) or got.value != len(b):
            raise self._fehler("beschreiben")

    def sync(self, vergessen: bool = False) -> None:
        self.k.FlushFileBuffers(self.h)

    def zu(self, auswerfen: bool = False) -> None:
        if auswerfen:
            self.ioctl(0x002D4808)                 # IOCTL_STORAGE_EJECT_MEDIA
        for h in self.vol:
            self.k.CloseHandle(h)
        self.k.CloseHandle(self.h)


# ================================================================ Schreiben
def aufspielen(ziel, stuecke, sha_xz: str, gesamt: int, konfig: bytes, melden=lambda s, p, a=False: None, stop=lambda: False,
               vor_dem_schreiben=lambda: None) -> dict:
    """xz-Stücke entpacken und auf das Ziel schreiben, zurücklesen, jarvis.txt füllen, Anfang zuletzt.
    gesamt = entpackte Größe (0 = unbekannt)."""
    q: queue.Queue = queue.Queue(maxsize=4)
    hx, ende = hashlib.sha256(), threading.Event()

    def packer() -> None:
        try:
            dec, puffer = lzma.LZMADecompressor(), bytearray()
            for b in stuecke:
                hx.update(b)
                while b:
                    puffer += dec.decompress(b)
                    b = dec.unused_data if dec.eof else b""
                    if dec.eof and b.strip(b"\0"):
                        dec = lzma.LZMADecompressor()
                    elif dec.eof:
                        b = b""
                    while len(puffer) >= BLOCK:
                        teil = bytes(puffer[:BLOCK])
                        del puffer[:BLOCK]
                        while not ende.is_set():
                            try:
                                q.put(teil, timeout=1)
                                break
                            except queue.Full:
                                continue
                        if ende.is_set():
                            return
            if not dec.eof:
                raise RuntimeError("Das Image ist unvollständig.")
            if puffer:
                q.put(bytes(puffer))
            q.put(None)
        except BaseException as exc:  # noqa: BLE001 - Fehler im Hauptteil melden
            if isinstance(exc, lzma.LZMAError):
                exc = RuntimeError("Das Image ist beschädigt angekommen. Bitte nochmal starten.")
            while not ende.is_set():
                with contextlib.suppress(queue.Full):
                    q.put(exc, timeout=1)
                    break
    th = threading.Thread(target=packer, daemon=True)
    th.start()
    try:
        kopf, pos, hb = b"", 0, hashlib.sha256()
        while True:
            if stop():
                raise Abbruch("abgebrochen")
            try:
                b = q.get(timeout=1)
            except queue.Empty:
                melden("Image laden und schreiben", 5 + (55 * pos / gesamt if gesamt else 0), True)
                continue
            if b is None:
                break
            if isinstance(b, BaseException):
                raise b
            if not pos:
                kopf = b[:KOPF]
                boot_start(kopf)                    # erst prüfen, dann löschen
                vor_dem_schreiben()
                ziel.schreiben(0, b"\0" * KOPF)
            hb.update(b)
            rest = len(b) % 4096
            voll = b + b"\0" * (4096 - rest) if rest else b
            if pos:
                ziel.schreiben(pos, voll)
            elif len(voll) > KOPF:
                ziel.schreiben(KOPF, voll[KOPF:])
            pos += len(b)
            melden("Karte beschreiben", 5 + min(55, 55 * pos / gesamt) if gesamt else 30, True)
        th.join(10)
        if sha_xz and hx.hexdigest() != sha_xz.lower():
            raise RuntimeError("Die Prüfsumme des Images stimmt nicht. Die Karte bleibt leer, bitte nochmal starten.")
        melden("Karte fertig schreiben", 61, True)
        ziel.sync(True)
        hr, off = hashlib.sha256(kopf), KOPF
        while off < pos:
            if stop():
                raise Abbruch("abgebrochen")
            b = ziel.lesen(off, min(BLOCK, pos - off))
            if not b:
                break
            hr.update(b)
            off += len(b)
            melden("Karte prüfen", 62 + 33 * off / pos, True)
        if hr.digest() != hb.digest():
            raise RuntimeError("Die Karte hat etwas anderes gespeichert als geschrieben wurde. Sie ist defekt oder gefälscht, bitte eine andere nehmen.")
        melden("WLAN und Jarvis-Zugang eintragen", 96)
        fat = Fat(ziel.lesen, ziel.schreiben, boot_start(kopf))
        fat.ersetzen(JARVIS_TXT, konfig)
        ziel.schreiben(0, kopf)
        ziel.sync(True)
        if fat.inhalt(JARVIS_TXT).rstrip() != konfig.rstrip() or ziel.lesen(0, 512) != kopf[:512]:
            raise RuntimeError("Die Einstellungen ließen sich nicht auf die Karte schreiben. Bitte eine andere Karte nehmen.")
        melden("Karte auswerfen", 99)
        return {"bytes": pos}
    finally:
        ende.set()


# ================================================================ Schreiber mit Admin-Rechten
def _json_schreiben(p: Path, d: dict) -> None:
    t = p.with_name(p.name + ".neu")
    for _ in range(5):
        try:
            t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(t, p)
            return
        except OSError:   # Windows: Leser hat die Datei gerade offen
            time.sleep(0.05)


def _win_leeren(nr: int) -> None:
    fd, s = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(f"select disk {nr}\r\nclean\r\nexit\r\n")
        for _ in range(3):
            r = subprocess.run(["diskpart", "/s", s], capture_output=True, timeout=120, stdin=subprocess.DEVNULL, creationflags=NOWIN)
            if r.returncode == 0:
                return
            time.sleep(2)
        raise RuntimeError("Windows konnte die Karte nicht leeren. Karte neu einstecken, offene Fenster mit der Karte schließen und nochmal versuchen.")
    finally:
        with contextlib.suppress(OSError):
            os.unlink(s)


def _linux_aushaengen(n: str) -> None:
    for ln in _lies("/proc/mounts").splitlines():
        p = ln.split()
        if len(p) > 1 and re.fullmatch(rf"/dev/{re.escape(n)}p?\d*", p[0]):
            ort = re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1), 8)), p[1])
            r = subprocess.run(["umount", ort], capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
            if r.returncode != 0:
                raise RuntimeError(f"Die Karte wird gerade benutzt ({ort}). Offene Fenster mit der Karte schließen und nochmal versuchen.")


def _schreiber(auftrag: str) -> int:
    pa = Path(auftrag)
    a = json.loads(pa.read_text(encoding="utf-8"))
    pa.unlink()                                      # enthält Passwörter: sofort weg
    ordner = pa.parent
    letzt = {"t": 0.0, "leer": False}

    def melden(s: str, p: float, abbrechbar: bool = False, **mehr) -> None:
        if not mehr and time.time() - letzt["t"] < 0.7 and p < 96:
            return
        letzt["t"] = time.time()
        _json_schreiben(ordner / "stand.json", {"schritt": s, "prozent": round(p, 1), "abbrechbar": abbrechbar, "t": time.time(), **mehr})

    def stop() -> bool:
        return (ordner / "abbrechen").exists()
    ziel = None
    try:
        melden("Karte prüfen", 4, True)
        k = next((x for x in karten() if x["id"] == a["karte"]), None)
        if not k:
            raise RuntimeError("Die gewählte Karte ist nicht mehr da oder wurde getauscht. Es wurde nichts gelöscht. Bitte neu auswählen.")
        if k["gesperrt"]:
            raise RuntimeError(k["gesperrt"])
        q = a["quelle"]
        if q.get("datei"):
            gesamt, stuecke = 0, datei_stuecke(Path(q["datei"]), stop)
            with open(q["datei"], "rb") as f:
                f.seek(max(0, q["groesse"] - 65536))
                gesamt = xz_groesse(f.read())
        else:
            if not str(q["url"]).startswith("https://github.com/Kirakodo/"):
                raise RuntimeError("Unbekannte Quelle für das Image.")
            gesamt, stuecke = netz_xz_groesse(q["url"], q["groesse"]), netz_stuecke(q["url"], q["groesse"], stop)
        if gesamt and gesamt > k["groesse"]:
            raise RuntimeError(f"Die Karte ist zu klein ({k['gb']}). Nötig sind mindestens {_gb(gesamt)}, empfohlen 32 GB.")
        nr = k["id"].split("|")[1]
        if IS_WIN:
            class Spaet:   # erst öffnen, wenn das Image geprüft ankommt
                z = None

                def __getattr__(self, n):
                    return getattr(self.z, n)
            ziel = Spaet()

            def vorher() -> None:
                letzt["leer"] = True
                melden("Karte leeren", 5, False, neu=1)
                _win_leeren(int(nr))
                ziel.z = WinZiel(int(nr))
                ziel.z.sperren([x[:1] for x in k["laufwerke"]])
        else:
            _linux_aushaengen(nr)
            ziel = DateiZiel(f"/dev/{nr}")

            def vorher() -> None:
                letzt["leer"] = True
                melden("Karte leeren", 5, False, neu=1)
        r = aufspielen(ziel, stuecke, q["sha256"], gesamt, konfig_text(a["konfig"]), melden, stop, vorher)
        if IS_WIN:
            ziel.z.ioctl(0x00070140)                 # IOCTL_DISK_UPDATE_PROPERTIES
            ziel.z.zu(auswerfen=True)
        else:
            ziel.zu()
            if shutil.which("eject"):
                subprocess.run(["eject", f"/dev/{nr}"], capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        melden("Fertig", 100, fertig=True, ok=True, bytes=r["bytes"], karte=k["text"])
        return 0
    except Abbruch:
        melden("Abgebrochen", 0, fertig=True, ok=False, abgebrochen=True, meldung="Abgebrochen. " + ("Die Karte ist jetzt leer und kann neu beschrieben werden."
                                                                                                if letzt["leer"] else "Auf der Karte wurde nichts geändert."))
    except Exception as exc:  # noqa: BLE001
        txt = str(exc)
        if isinstance(exc, OSError) and exc.errno in (5, 28, 30, 19, 6):
            txt = {5: "Die Karte meldet Schreib- oder Lesefehler. Sie ist wahrscheinlich defekt, bitte eine andere nehmen.",
                   30: "Die Karte ist schreibgeschützt (Schieber am Adapter prüfen).", 28: "Die Karte ist zu klein."}.get(exc.errno, "Die Karte wurde herausgezogen.")
        melden("Fehler", 0, fertig=True, ok=False, meldung=txt[:400] or type(exc).__name__)
    with contextlib.suppress(Exception):
        ziel.zu()
    return 1


# ================================================================ im HUD-Dienst
_job: dict = {}


def _diag_mod():
    import importlib.util as iu  # noqa: PLC0415
    spec = iu.spec_from_file_location("jarvis_diag_uac", Path(__file__).with_name("jarvis_diag.py"))
    m = iu.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _starten(auftrag: Path) -> None:
    """Schreiber mit Admin-Rechten starten (kehrt zurück, sobald er läuft)."""
    exe, ich = sys.executable, os.path.abspath(__file__)
    if IS_WIN:
        d = _diag_mod()
        rc = d._uac_run([d._py_exe(), "-I", ich, "--schreiben", str(auftrag)], False)
        if rc:
            raise RuntimeError("Die Windows-Abfrage wurde abgelehnt. Es wurde nichts gelöscht." if rc == 1223
                               else f"Windows startet das Schreiben nicht (Code {rc}).")
        return
    cmd = [exe, "-I", ich, "--schreiben", str(auftrag)]
    if os.geteuid() != 0:
        if shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"], capture_output=True, stdin=subprocess.DEVNULL).returncode == 0:
            cmd = ["sudo", "-n", *cmd]
        elif shutil.which("pkexec"):
            cmd = ["pkexec", *cmd]
        else:
            raise RuntimeError("Zum Schreiben auf die Karte braucht Jarvis hier Admin-Rechte (sudo oder pkexec).")
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    _job["proc"] = p


def _image_holen(j: dict, q: dict) -> dict:
    """Am PC: Image einmal laden, prüfen und für die nächste Karte aufheben. Am Knoten: direkt aus dem Netz auf die Karte
    (schont dessen eigene Karte)."""
    if j["direkt"]:
        return {"url": q["url"], "groesse": q["groesse"], "sha256": q["sha256"]}
    d = Path(tempfile.gettempdir()) / "jarvis-pi-image"
    d.mkdir(exist_ok=True)
    stop = lambda: j.get("abbrechen")  # noqa: E731
    p = d / f"{q['sha256'][:16]}.img.xz"
    for alt in d.iterdir():                          # alte Stände derselben Sorte nicht sammeln
        if alt.name != p.name and time.time() - alt.stat().st_mtime > 14 * 86400:
            alt.unlink(missing_ok=True)
    if not (p.exists() and p.stat().st_size == q["groesse"]):
        if shutil.disk_usage(d).free < q["groesse"] + 500 * MIB:
            for alt in d.iterdir():
                alt.unlink(missing_ok=True)
        if shutil.disk_usage(d).free < q["groesse"] + 200 * MIB:
            raise RuntimeError("Auf diesem PC ist zu wenig Platz für das Image (etwa 1,5 GB frei machen).")
        t, n = p.with_suffix(".teil"), 0
        with open(t, "wb") as f:
            for b in netz_stuecke(q["url"], q["groesse"], stop):
                f.write(b)
                n += len(b)
                j.update(schritt="Image laden", prozent=round(3.0 * n / q["groesse"], 1), hinweis=f"{n // MIB} von {q['groesse'] // MIB} MB")
        t.replace(p)
    j.update(schritt="Image prüfen", prozent=3.5, hinweis="")
    if _sha(p, stop) != q["sha256"]:
        p.unlink(missing_ok=True)
        raise RuntimeError("Das Image kam beschädigt an. Bitte nochmal starten.")
    os.utime(p)
    return {"datei": str(p), "groesse": q["groesse"], "sha256": q["sha256"]}


def start(karte: str, quelle: dict, konfig: dict, direkt: bool = False) -> dict:
    """Karte beschreiben. quelle = {url, groesse, sha256}; konfig = Werte für jarvis.txt; direkt = ohne Zwischenspeichern."""
    if _job.get("j") and not _job["j"].get("fertig"):
        raise RuntimeError("Hier wird schon eine Karte beschrieben.")
    k = next((x for x in karten() if x["id"] == karte), None)
    if not k:
        raise RuntimeError("Die Karte ist nicht mehr da. Bitte neu einstecken und auswählen.")
    if k["gesperrt"]:
        raise RuntimeError(k["gesperrt"])
    if not re.fullmatch(r"[0-9a-f]{64}", str(quelle.get("sha256") or "")) or not int(quelle.get("groesse") or 0):
        raise RuntimeError("Zum Image fehlt die Prüfsumme.")
    konfig_text(konfig)
    j = {"id": secrets.token_hex(6), "karte": k["text"], "schritt": "Startet", "prozent": 0, "hinweis": "", "fertig": False, "ok": None,
         "meldung": "", "abbrechbar": True, "direkt": direkt}
    _job.clear()
    _job["j"] = j
    threading.Thread(target=_lauf, args=(j, karte, quelle, konfig), daemon=True).start()
    return {"job": j["id"], "karte": k["text"]}


def _lauf(j: dict, karte: str, quelle: dict, konfig: dict) -> None:
    ordner = Path(tempfile.mkdtemp(prefix="jarvis-sd-"))
    j["ordner"] = str(ordner)
    try:
        q = _image_holen(j, quelle)
        if j.get("abbrechen"):
            raise Abbruch
        pa = ordner / "auftrag.json"
        fd = os.open(pa, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"karte": karte, "quelle": q, "konfig": konfig}, f)
        j.update(schritt="Freigabe am Gerät", hinweis="Am PC erscheint eine Windows-Abfrage. Bitte mit „Ja“ bestätigen." if IS_WIN else "")
        _starten(pa)
        j["hinweis"] = "Karte stecken lassen."
        t0 = time.time()
        while True:
            time.sleep(0.5)
            st = {}
            with contextlib.suppress(OSError, ValueError):
                st = json.loads((ordner / "stand.json").read_text(encoding="utf-8"))
            if st:
                j.update({x: st[x] for x in ("schritt", "prozent", "abbrechbar") if x in st})
                if st.get("fertig"):
                    j.update(ok=bool(st.get("ok")), meldung=st.get("meldung") or "", bytes=st.get("bytes"), abgebrochen=bool(st.get("abgebrochen")))
                    break
            p = _job.get("proc")
            tot = p is not None and p.poll() is not None
            if tot and not st.get("fertig"):
                time.sleep(1)
                if not (ordner / "stand.json").exists():
                    raise RuntimeError("Ohne Admin-Freigabe kann Jarvis die Karte nicht beschreiben. Es wurde nichts gelöscht.")
                tot = not json.loads((ordner / "stand.json").read_text(encoding="utf-8")).get("fertig")
                if tot:
                    raise RuntimeError("Das Schreiben ist abgebrochen. Karte neu einstecken und nochmal starten.")
            if time.time() - max(t0, float(st.get("t") or 0)) > 300:
                raise RuntimeError("Die Karte reagiert nicht mehr. Karte neu einstecken und nochmal starten.")
    except Abbruch:
        j.update(ok=False, abgebrochen=True, meldung="Abgebrochen. Auf der Karte wurde nichts geändert.")
    except Exception as exc:  # noqa: BLE001
        j.update(ok=False, meldung=str(exc)[:400] or type(exc).__name__)
    finally:
        shutil.rmtree(ordner, ignore_errors=True)
        j.update(fertig=True, abbrechbar=False, hinweis="", **({"prozent": 100, "schritt": "Fertig"} if j.get("ok") else {}))


def stand() -> dict:
    j = _job.get("j")
    return {k: v for k, v in j.items() if k not in ("ordner", "abbrechen")} if j else {"fehler": "Kein Auftrag"}


def abbrechen() -> dict:
    j = _job.get("j")
    if not j or j.get("fertig"):
        return {"meldung": "Es wird gerade keine Karte beschrieben."}
    if not j.get("abbrechbar"):
        return {"fehler": "Jetzt nicht mehr abbrechen, die Karte ist gleich fertig."}
    j["abbrechen"] = True
    with contextlib.suppress(OSError):
        (Path(j["ordner"]) / "abbrechen").write_text("1", encoding="ascii")
    return {"meldung": "Wird abgebrochen. Hat das Schreiben schon begonnen, ist die Karte danach leer und kann neu beschrieben werden."}


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--schreiben":
        sys.exit(_schreiber(sys.argv[2]))
    print(json.dumps(karten(), ensure_ascii=False, indent=1))
