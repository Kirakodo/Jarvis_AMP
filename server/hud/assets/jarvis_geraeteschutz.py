# -*- coding: utf-8 -*-
"""Geräteschutz: Umflashen, Einrichten und Neustarten trifft nur das eine richtige Gerät am USB-Kabel.

Anlass (Sven, 26.12.2026): Beim R1-Umflashen am PC ging sein Handy aus. Es hing per WLAN-Debugging am selben PC, und ein einzelnes
Android-Gerät galt ungeprüft als R1. Regeln, die hier an einer Stelle stehen:

1. Nur Geräte am USB-Kabel dieses Rechners. Das sagt das Betriebssystem (Seriennummer am USB), nicht adb. Alles über WLAN
   (`IP:Port`, `adb-…_adb-tls-connect._tcp`) und Emulatoren sind immer tabu, auch wenn WLAN-Debugging an bleibt.
2. Nur positiv erkannte Geräte (R1, Echo). „Es ist nur eins da“ zählt nicht. Unklare Geräte: nur nach Ja zu genau dieser Seriennummer.
3. Jeder Befehl geht an eine feste Seriennummer. Fremde Programme (firebreak, TECHO5) sehen über AdbFilter nur das erlaubte Gerät.
4. Lässt sich etwas nicht prüfen, ist es verboten.

Nur Standardbibliothek. hud_server lädt die Datei über _geraeteschutz() und setzt ADB, FASTBOOT, LAUF, ECHO und MERK.
"""
from __future__ import annotations

import json
import os
import re
import select
import socket
import socketserver
import threading
import time
from pathlib import Path

ADB = lambda: ""            # noqa: E731 - Pfad zu adb
FASTBOOT = lambda: ""       # noqa: E731 - Pfad zu fastboot
LAUF = lambda cmd, t: (127, "")   # noqa: E731 - Programm starten: (Code, Ausgabe)
ECHO = lambda text: ""      # noqa: E731 - Echo-Codename aus einem Produktnamen
MERK: Path | None = None    # Datei mit schon einmal erkannten eigenen Geräten {Seriennummer: art}

JARVIS_APP = "de.devsven.jarvis"
# Hersteller, die nie ein R1 oder Echo sind. „google“ steht bei Android-Basis-Images auch im Systemteil und zählt nur im Herstellerteil.
HANDY_MARKEN = frozenset("""samsung google xiaomi redmi poco blackshark huawei honor oneplus oppo realme vivo iqoo motorola moto sony nokia hmd
lge lg asus lenovo zte nubia nothing cmf fairphone tecno infinix itel htc blackview doogee ulefone oukitel cubot umidigi wiko alcatel tcl
gigaset volla shift cat crosscall meizu sharp kyocera essential razer teclast blu agm hotwav""".split())
_KENN = ("device", "model", "name")
_VID_R1, _VID_ECHO, _VID_ANDROID = {"2B23"}, {"1949"}, {"0E8D", "18D1"}


class Gesperrt(RuntimeError):
    """Der Schutz lässt diesen Schritt nicht zu. Am Gerät wurde dafür nichts gesendet."""


# ------------------------------------------------------------------ USB laut Betriebssystem
def _usb_linux() -> list[tuple[str, str, str]]:
    out = []
    lies = lambda p: p.read_text(encoding="utf-8", errors="replace").strip()  # noqa: E731
    for d in Path("/sys/bus/usb/devices").iterdir():
        try:
            out.append((lies(d / "serial"), lies(d / "idVendor").upper(), lies(d / "idProduct").upper()))
        except OSError:  # Schnittstelle, Gerät ohne Seriennummer oder gerade abgezogen
            continue
    return out


def _usb_ids(ids: list[str]) -> list[tuple[str, str, str]]:
    out = []
    for i in ids:
        m = re.fullmatch(r"USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})\\([^\\&]+)", i, re.I)  # mit „&“ hat Windows die Nummer erfunden
        if m:
            out.append((m.group(3), m.group(1).upper(), m.group(2).upper()))
    return out


def _usb_windows() -> list[tuple[str, str, str]]:
    import ctypes
    cm = ctypes.WinDLL("cfgmgr32")
    flags = 0x00000001 | 0x00000100  # nach Enumerator filtern, nur gerade vorhandene Geräte
    for _ in range(5):
        n = ctypes.c_ulong(0)
        if cm.CM_Get_Device_ID_List_SizeW(ctypes.byref(n), "USB", flags) != 0:
            raise OSError("CM_Get_Device_ID_List_Size")
        buf = ctypes.create_unicode_buffer(n.value + 1)
        rc = cm.CM_Get_Device_ID_ListW("USB", buf, n.value, flags)
        if rc == 0:
            return _usb_ids([x for x in buf[:n.value].split("\0") if x])
        if rc != 0x1A:  # CR_BUFFER_SMALL: gerade kam ein Gerät dazu
            break
    raise OSError("CM_Get_Device_ID_List")


def usb() -> dict[str, tuple[str, str]] | None:
    """{SERIENNUMMER (groß): (VID, PID)} aller USB-Geräte an diesem Rechner. None = nicht lesbar (dann ist alles gesperrt).
    Kommt eine Seriennummer doppelt vor, ist sie nicht eindeutig und fehlt hier."""
    try:
        if os.name == "nt":
            roh = _usb_windows()
        elif Path("/sys/bus/usb/devices").is_dir():
            roh = _usb_linux()
        else:
            return None
    except Exception:  # noqa: BLE001
        return None
    out: dict[str, tuple[str, str]] = {}
    doppelt = set()
    for ser, vid, pid in roh:
        k = ser.strip().upper()
        if k in out:
            doppelt.add(k)
        if k:
            out[k] = (vid, pid)
    return {k: v for k, v in out.items() if k not in doppelt}


def am_kabel() -> set[str] | None:
    u = usb()
    return None if u is None else set(u)


def ist_netz(serie: str) -> bool:
    """WLAN-Debugging, Netzwerk oder Emulator (nie ein Gerät am Kabel)."""
    s = str(serie or "")
    return not s or bool(re.search(r"[:\s]|_adb|\._tcp|^emulator-|^localhost|^\d+\.\d+\.\d+\.\d+", s, re.I))


def hat_kabel(serie: str, u: set[str] | dict | None = None) -> bool:
    if ist_netz(serie):
        return False
    u = am_kabel() if u is None else u
    return bool(u) and serie.upper() in u


# ------------------------------------------------------------------ Was ist es?
def adb_zeilen(text: str) -> list[tuple[str, str]]:
    """Ausgabe von `adb devices` -> [(Seriennummer, Zustand)]. WLAN-Namen dürfen Leerzeichen enthalten."""
    out = []
    for ln in str(text or "").splitlines():
        m = re.match(r"^(\S.*?)(?:\t| {2,}| )\s*(device|unauthorized|recovery|sideload|offline|bootloader|authorizing|no permissions)\b", ln)
        if m and not ln.startswith(("List of", "*")):
            out.append((m.group(1).strip(), m.group(2)))
    return out


def eigenschaften(serie: str) -> dict[str, str]:
    rc, txt = LAUF([ADB(), "-s", serie, "shell", "getprop"], 12)
    return dict(re.findall(r"^\[([^\]]+)\]: \[(.*?)\]\s*$", txt, re.M)) if rc == 0 else {}


def erkenne(p: dict[str, str]) -> tuple[str, str, str]:
    """(art, modell, Name) aus getprop. art: r1 | echo | unklar (könnte ein R1 sein, nur nach Nachfrage) | fremd."""
    teile = ("", "vendor.", "odm.", "system.", "product.", "system_ext.")
    werte = {(t, k): p.get(f"ro.product.{t}{k}", "").strip() for t in teile for k in (*_KENN, "brand", "manufacturer")}
    kenn = {v.lower() for (t, k), v in werte.items() if k in _KENN and v}
    marke = lambda v: re.split(r"[\s/_-]", v.lower())[0] if v else ""  # noqa: E731
    fps = [p.get(k, "") for k in ("ro.build.fingerprint", "ro.vendor.build.fingerprint", "ro.odm.build.fingerprint")]
    fremd = {marke(v) for (t, k), v in werte.items() if k in ("brand", "manufacturer") and not (t not in ("vendor.", "odm.") and marke(v) == "google")}
    fremd |= {marke(f.split("/")[0]) for f in fps[1:]} | ({marke(fps[0].split("/")[0])} - {"google"})
    name = " ".join(x for x in (werte[("", "manufacturer")] or werte[("", "brand")], werte[("", "model")] or werte[("", "device")]) if x) or "Android-Gerät"
    echo = ""
    for (t, k), v in werte.items():
        if k in _KENN and (m := ECHO(v)):
            if re.fullmatch(rf"(?:lineage_|omni_|twrp_|full_|aosp_)?{m}(?:_puffin)?|aeo[a-z]{{2}}", v, re.I):
                echo = m
                break
    # Sven (28.12.): Das Echo-LineageOS meldet als Marke „google“ (auch vendor/odm), Hersteller aber „Amzn“. Der Echo galt deshalb
    # als fremdes Handy und Jarvis wartete ewig. Echo-Codename + Amazon als Hersteller ist eindeutig ein Echo; ein Pixel bleibt fremd.
    herst = {marke(v) for (t, k), v in werte.items() if k == "manufacturer" and v}
    if echo and herst and herst <= {"amzn", "amazon"}:
        return "echo", echo, name
    if fremd & HANDY_MARKEN:
        return "fremd", "", name
    if echo:
        return "echo", echo, name
    chip = " ".join(p.get(k, "") for k in ("ro.board.platform", "ro.vendor.mediatek.platform", "ro.hardware", "ro.boot.hardware")).lower()
    gsi = any("gsi_r1" in x.lower() for x in (*kenn, *fps))
    rabbit = "rabbit" in fremd or any("rabbit" in x.lower() for x in (*kenn, *fps, *werte.values()))
    if gsi or ("r1" in kenn and (rabbit or "mt6765" in chip)):
        return "r1", "r1", name
    if "r1" in kenn or rabbit or "mt6765" in chip:
        return "unklar", "", name
    return "fremd", "", name


def eigenes(serie: str) -> str:
    """Grund, warum das ein Handy in Benutzung ist (SIM bereit, Jarvis-App drauf), sonst leer. Nicht prüfbar zählt als Grund.
    Für R1/Echo nicht fragen: die haben die Jarvis-App absichtlich (und der R1 kann eine SIM haben)."""
    p = eigenschaften(serie)
    if not p:
        return "das Gerät antwortet nicht auf die Prüfung"
    sim = [x.strip().upper() for x in p.get("gsm.sim.state", "").split(",")]
    if any(x in ("READY", "LOADED", "PIN_REQUIRED", "PUK_REQUIRED", "NETWORK_LOCKED") for x in sim):
        return "es hat eine SIM-Karte und ist ein Handy in Benutzung"
    rc, txt = LAUF([ADB(), "-s", serie, "shell", f"pm path {JARVIS_APP}; echo FERTIG"], 20)
    if rc != 0 or "FERTIG" not in txt:
        return "das Gerät antwortet nicht auf die Prüfung"
    return "darauf ist die Jarvis-App, es ist also ein Gerät in Benutzung" if "package:" in txt else ""


def _merk() -> dict[str, str]:
    try:
        d = json.loads(MERK.read_text(encoding="utf-8")) if MERK else {}
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def gemerkt(serie: str) -> str:
    return str(_merk().get(serie.upper()) or "")


def gemerkte(art: str) -> list[str]:
    return [k for k, v in _merk().items() if v == art]


def merke(serie: str, art: str) -> None:
    if not MERK or ist_netz(serie) or gemerkt(serie) == art:
        return
    d = _merk()
    d[serie.upper()] = art
    try:
        MERK.parent.mkdir(parents=True, exist_ok=True)
        MERK.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def geraete() -> list[dict]:
    """Alles, was adb sieht: serie, zustand, kabel, art (r1 | echo | unklar | fremd), modell, name. An Geräte im WLAN geht dabei
    kein einziger Befehl, auch kein lesender."""
    if not ADB():
        return []
    rc, txt = LAUF([ADB(), "devices"], 15)
    u = usb() or {}
    out = []
    for serie, zustand in adb_zeilen(txt):
        kabel = hat_kabel(serie, u)
        g = {"serie": serie, "zustand": zustand, "kabel": kabel, "art": "fremd", "modell": "", "name": "", "lineage": "", "twrp": ""}
        if kabel and zustand in ("device", "recovery"):
            p = eigenschaften(serie)
            g["art"], g["modell"], g["name"] = erkenne(p)
            if g["art"] == "unklar" and gemerkt(serie) == "r1":  # schon einmal als R1 bestätigt oder beschrieben
                g["art"], g["modell"] = "r1", "r1"
            g["lineage"], g["twrp"] = p.get("ro.lineage.version", ""), p.get("ro.twrp.version", "")
        elif kabel and zustand in ("unauthorized", "authorizing"):  # noch nichts lesbar, nur für den Hinweis „am Gerät zulassen“
            vid = u[serie.upper()][0]
            g["art"] = gemerkt(serie) or ("r1" if vid in _VID_R1 else "echo" if vid in _VID_ECHO else "unklar" if vid in _VID_ANDROID else "fremd")
        g["name"] = g["name"] or (f"Gerät {serie[:40]}" if ist_netz(serie) else "Android-Gerät")
        out.append(g)
    return out


def fastboot_geraete() -> list[dict]:
    """Geräte im Fastboot-Modus am Kabel: serie, produkt, art (r1 | echo | unklar), modell. Fragt jedes nur nach seinem Namen."""
    fb = FASTBOOT()
    if not fb:
        return []
    rc, txt = LAUF([fb, "devices"], 10)
    out, u = [], usb() or {}
    for ln in txt.splitlines() if rc == 0 else []:
        t = ln.split()
        if len(t) < 2 or not t[-1].startswith("fastboot") or not hat_kabel(t[0], u):
            continue
        _rc, o = LAUF([fb, "-s", t[0], "getvar", "product"], 10)
        m = re.search(r"product:\s*(\S+)", o)
        pr = m.group(1) if m else ""
        echo = ECHO(pr)
        r1 = pr.lower() in ("r1", "rabbit_r1", "gsi_r1") or gemerkt(t[0]) == "r1"
        out.append({"serie": t[0], "produkt": pr, "art": "echo" if echo else "r1" if r1 else "unklar", "modell": echo})
    return out


def pruefe(serie: str, art: str = "", modell: str = "", ok: set | frozenset = frozenset()) -> dict:
    """Direkt vor einem schreibenden Schritt: Kabel, Identität. ok = Seriennummern, die der Nutzer in diesem Auftrag bestätigt hat."""
    if ist_netz(serie):
        raise Gesperrt(f"Schutz: „{serie}“ hängt nicht am USB-Kabel (WLAN-Debugging). Jarvis fasst es nicht an.")
    u = am_kabel()
    if u is None:
        raise Gesperrt("Schutz: Jarvis kann hier nicht prüfen, welche Geräte am USB-Kabel hängen. Es wurde nichts gesendet.")
    if serie.upper() not in u:
        raise Gesperrt(f"Schutz: Das Gerät {serie} ist nicht (mehr) am USB-Kabel. Es wurde nichts gesendet.")
    g = next((x for x in geraete() if x["serie"] == serie), None)
    if not g or g["zustand"] not in ("device", "recovery"):
        raise Gesperrt(f"Schutz: Das Gerät {serie} antwortet nicht. Es wurde nichts gesendet.")
    if serie in ok and g["art"] in ("unklar", art):
        return g
    if art and g["art"] != art or modell and g["modell"] != modell:
        raise Gesperrt(f"Schutz: Am Kabel hängt „{g['name']}“ ({serie}), das ist kein {'Rabbit R1' if art == 'r1' else 'passender Echo'}. "
                       "Es wurde nichts gesendet.")
    if not art and (grund := eigenes(serie)):
        raise Gesperrt(f"Schutz: „{g['name']}“ ({serie}) wird nicht angefasst, {grund}.")
    return g


# ------------------------------------------------------------------ Festes Ziel eines Auftrags
class Ziel:
    """Das eine Gerät, das ein Auftrag anfassen darf. serie = adb, fb = Fastboot, ok = in diesem Auftrag bestätigt."""

    def __init__(self, art: str):
        self.art, self.serie, self.fb = art, "", ""
        self.ok: set[str] = set()
        self.fb_vorher: set[str] = set()
        self._filter: AdbFilter | None = None

    def binde(self, serie: str) -> None:
        if ist_netz(serie):
            raise Gesperrt(f"Schutz: „{serie}“ ist kein Gerät am USB-Kabel.")
        self.serie = serie
        self.ok.add(serie)
        merke(serie, self.art)

    def binde_fb(self, serie: str) -> None:
        if ist_netz(serie):
            raise Gesperrt(f"Schutz: „{serie}“ ist kein Gerät am USB-Kabel.")
        self.fb = serie
        self.ok.add(serie)

    def erlaubt(self) -> set[str]:
        """Was fremde Programme über adb sehen dürfen."""
        if self.serie and hat_kabel(self.serie):
            return {self.serie}
        return {g["serie"] for g in geraete() if g["kabel"] and g["art"] == self.art}

    def port(self) -> int:
        if self._filter is None:
            self._filter = AdbFilter(self.erlaubt)
        return self._filter.port

    def ende(self) -> None:
        if self._filter is not None:
            self._filter.stop()
            self._filter = None


# ------------------------------------------------------------------ Filter vor dem adb-Server für fremde Programme
def _lies(s: socket.socket, n: int) -> bytes:
    b = b""
    while len(b) < n:
        x = s.recv(n - len(b))
        if not x:
            raise ConnectionError("zu")
        b += x
    return b


def _paket(b: bytes) -> bytes:
    return b"%04x" % len(b) + b


class AdbFilter:
    """Sitzt zwischen einem fremden Programm und dem adb-Server (ANDROID_ADB_SERVER_PORT). Zeigt nur erlaubte Geräte und lehnt
    jeden Befehl an andere ab. So bleibt ein Handy mit WLAN-Debugging am PC verbunden, ist für das Programm aber nicht da."""

    def __init__(self, erlaubt, ziel_port: int = 0):
        self.erlaubt = erlaubt
        self.ziel_port = ziel_port or int(os.environ.get("ANDROID_ADB_SERVER_PORT") or 5037)
        aussen = self

        class H(socketserver.BaseRequestHandler):
            def handle(self):
                try:
                    aussen._anfrage(self.request)
                except (OSError, ValueError):
                    pass

        class S(socketserver.ThreadingTCPServer):
            daemon_threads = True

        self._srv = S(("127.0.0.1", 0), H)
        self.port = self._srv.server_address[1]
        threading.Thread(target=self._srv.serve_forever, daemon=True, name="adb-filter").start()

    def stop(self) -> None:
        self._srv.shutdown()
        self._srv.server_close()

    def _server(self) -> socket.socket:
        try:
            return socket.create_connection(("127.0.0.1", self.ziel_port), 10)
        except OSError:
            LAUF([ADB(), "start-server"], 30)
            return socket.create_connection(("127.0.0.1", self.ziel_port), 10)

    @staticmethod
    def _nein(c: socket.socket, text: str) -> None:
        c.sendall(b"FAIL" + _paket(text.encode()))
        # Rest wegwerfen, bis das Programm auflegt: sonst verwirft Windows die Absage (Verbindungsabbruch wegen ungelesener Daten)
        try:
            c.shutdown(socket.SHUT_WR)
            c.settimeout(2)
            ende = time.monotonic() + 5
            while time.monotonic() < ende and c.recv(4096):
                pass
        except OSError:
            pass

    def _weiter(self, c: socket.socket, dienst: str) -> None:
        with self._server() as s:
            s.settimeout(None)
            s.sendall(_paket(dienst.encode()))
            seiten = {c: s, s: c}
            while seiten:
                for a in select.select(list(seiten), [], [])[0]:
                    x = a.recv(65536)
                    if x:
                        (s if a is c else c).sendall(x)
                        continue
                    if a is s:  # Server fertig: Verbindung zu
                        return
                    del seiten[a]
                    try:
                        s.shutdown(socket.SHUT_WR)
                    except OSError:
                        return

    def _sieb(self, text: bytes) -> bytes:
        ok = self.erlaubt()
        return b"".join(ln for ln in text.splitlines(True) if any(re.match(re.escape(x.encode()) + rb"\s", ln) for x in ok))

    def _liste(self, c: socket.socket, dienst: str, folge: bool) -> None:
        with self._server() as s:
            s.settimeout(None if folge else 30)
            s.sendall(_paket(dienst.encode()))
            kopf = _lies(s, 4)
            if kopf != b"OKAY":
                c.sendall(kopf + s.recv(4096))
                return
            c.sendall(kopf)
            while True:
                if folge and c in select.select([s, c], [], [])[0]:
                    return  # Programm hat aufgelegt
                c.sendall(_paket(self._sieb(_lies(s, int(_lies(s, 4), 16)))))
                if not folge:
                    return

    def _anfrage(self, c: socket.socket) -> None:
        c.settimeout(30)
        d = _lies(c, int(_lies(c, 4), 16)).decode("utf-8", "replace")
        c.settimeout(None)
        if d in ("host:version", "host:host-features", "host:server-status"):
            return self._weiter(c, d)
        if d in ("host:devices", "host:devices-l", "host:track-devices", "host:track-devices-l"):
            return self._liste(c, d, "track" in d)
        m = re.match(r"host:(?:transport|tport:serial):(.+)$", d)
        if m:
            return self._weiter(c, d) if m.group(1) in self.erlaubt() else self._nein(c, f"device '{m.group(1)}' not found (Jarvis-Schutz)")
        if d.startswith("host-serial:"):
            rest = d[12:]
            if any(rest.startswith(x + ":") for x in self.erlaubt()):
                return self._weiter(c, d)
            return self._nein(c, "device not found (Jarvis-Schutz)")
        ohne = re.match(r"host:(transport-(?:any|usb|local)|tport:(?:any|usb|local))$", d)
        frage = re.match(r"host(?:-usb|-local|-any)?:(get-state|get-serialno|get-devpath|features|wait-for-.+)$", d)
        if not ohne and not frage:
            return self._nein(c, "von Jarvis gesperrt: " + d[:60])
        while True:
            ok = sorted(self.erlaubt())
            if len(ok) == 1:
                neu = ("host:tport:serial:" if "tport" in d else "host:transport:") + ok[0] if ohne else f"host-serial:{ok[0]}:{frage.group(1)}"
                return self._weiter(c, neu)
            if ok:
                return self._nein(c, "more than one device/emulator")
            if ohne or not frage.group(1).startswith("wait-for"):
                return self._nein(c, "no devices/emulators found")
            if select.select([c], [], [], 1)[0]:
                return  # Programm hat aufgelegt
