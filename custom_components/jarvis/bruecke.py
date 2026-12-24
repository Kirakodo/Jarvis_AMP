"""Home Assistant als Brücke von Jarvis zu ESP- und ThinkKira-Geräten.

Der Jarvis-Server steht im Rechenzentrum und sieht das Heimnetz nicht. Home Assistant läuft zu Hause, immer an,
oft mit Bluetooth (auch über ESPHome-Bluetooth-Proxys) und mit USB-Anschlüssen. Diese Brücke holt sich Aufträge
vom Server (/j/poll, Ereignis "pc-call" mit target = diese Brücke) und schickt die Ergebnisse zurück (/j/pc/result).

Nur einfache Bausteine, die Logik (Protobuf, Auswertung) bleibt am Server:
- lan_nets, lan_knock, lan_http, lan_radio, lan_upload: wie die Jarvis-App am Handy (Heimnetz)
- tk_raw: Meshtastic-Rahmen per Bluetooth oder USB (Konfigurator, Designer, Befehle, Einstellungen)
- ble_list: Meshtastic/ThinkKira-Geräte, die Home Assistant per Bluetooth sieht (z. B. ThinkKira GAT)
- usb_list: USB-Anschlüsse am Home-Assistant-Rechner
- tk_bruecke: ThinkKira-Brücke (thinkkira.py): angesteckte GAT, Code zum Koppeln, Firmware per USB
- yt_cookies: YouTube-Cookies aus /config/youtube_cookies.txt an Jarvis (für die Discord-Musik-Bots)
- yt_ton: Heimweg für die Musik-Bots. YouTube sperrt Rechenzentrums-IPs, nicht die Heim-IP: HA holt den Ton
  und lädt ihn Stück für Stück zu Jarvis hoch (/j/heim/daten/<auftrag>), der Bot spielt ihn von dort.
"""

from __future__ import annotations

import asyncio
import base64
import collections
import contextlib
import hashlib
import json
import ipaddress
import logging
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from homeassistant.core import HomeAssistant

from . import systemwerte

_LOGGER = logging.getLogger(__name__)

# Meshtastic-Bluetooth (auch ThinkKira M5/SX/GAT)
MESH_SERVICE = "6ba1b218-15a8-461f-9fa8-5dcae273eafd"
TORADIO = "f75c76d2-129e-4dad-a1dd-7866124401e7"
FROMRADIO = "2c55e69e-4993-11ed-b878-0242ac120002"
FROMNUM = "ed9da18c-a800-4f66-a670-aa7547e34453"

MAX_BODY = 2_000_000
IDLE_CLOSE = 45  # offene Bluetooth-/USB-Verbindung nach so vielen Sekunden ohne Auftrag schließen
MDNS_TYPES = ["_meshtastic._tcp.local.", "_http._tcp.local.", "_esphomelib._tcp.local.", "_wled._tcp.local.", "_arduino._tcp.local."]


class BridgeError(Exception):
    """Fehler, der als Meldung an Jarvis zurückgeht."""


YT_COOKIES_DATEI = "youtube_cookies.txt"
YT_STUECK = 4 * 1024 * 1024
# Clients ohne JavaScript-Laufzeit zuerst (Home Assistant OS hat kein Deno/Node)
YT_CLIENTS = (("android_vr",), None, ("tv_simply",), ("mweb",), ("tv",), ("web_safari",))  # android_vr: ohne PO-Token/JS


def yt_info(quelle: str) -> dict:
    """Stream-Adresse über die Heim-IP holen (läuft im Executor)."""
    import yt_dlp  # noqa: PLC0415

    fehler = ""
    for cl in YT_CLIENTS:
        opts = {"format": "bestaudio/18/best", "quiet": True, "no_warnings": True, "noprogress": True, "socket_timeout": 20,
                "noplaylist": True, "default_search": "ytsearch", "cachedir": False}
        if cl:
            opts["extractor_args"] = {"youtube": {"player_client": list(cl)}}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(quelle, download=False) or {}
        except Exception as err:  # noqa: BLE001
            fehler = str(err)[:200]
            continue
        if info.get("entries"):
            info = next((e for e in info["entries"] if e), None) or {}
        if info.get("url"):
            return {"stream": info["url"], "headers": info.get("http_headers") or {}, "titel": info.get("title") or "",
                    "dauer": info.get("duration") or 0, "url": info.get("webpage_url") or quelle,
                    "bild": info.get("thumbnail") or "", "live": bool(info.get("is_live"))}
    raise BridgeError(f"YouTube über Home Assistant: {fehler or 'nichts gefunden'}")


def host_ok(host: str) -> bool:
    """Nur private IPv4-Adressen im lokalen Netz, ohne Namensauflösung."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.version == 4 and (ip.is_private or ip.is_link_local) and not ip.is_loopback


def check_url(url: str) -> str:
    m = re.match(r"^http://([0-9.]+)(:\d{1,5})?(/.*)?$", url or "")
    if not m or not host_ok(m.group(1)):
        raise BridgeError("Nur http:// an private Adressen im Heimnetz")
    return m.group(1)


def hosts_of(cidr: str) -> list[str]:
    try:
        net = ipaddress.ip_network(cidr, strict=False)
    except ValueError:
        return []
    if net.version != 4 or not net.is_private:
        return []
    if net.prefixlen < 22:  # größere Netze nicht komplett abklopfen
        net = ipaddress.ip_network(f"{net.network_address}/22", strict=False)
    return [str(h) for h in net.hosts()]


def frames_from(buf: bytearray) -> list[bytes]:
    """Meshtastic-Stream-Rahmen (0x94 0xC3 Länge Daten) aus dem USB-Datenstrom schneiden, Rest bleibt im Puffer."""
    out = []
    while buf:
        i = buf.find(b"\x94\xc3")
        if i < 0:
            del buf[:len(buf) - (1 if buf[-1:] == b"\x94" else 0)]
            break
        if i:
            del buf[:i]
        if len(buf) < 4:
            break
        n = (buf[2] << 8) | buf[3]
        if n > 512:
            del buf[:2]
            continue
        if len(buf) < 4 + n:
            break
        out.append(bytes(buf[4:4 + n]))
        del buf[:4 + n]
    return out


def frame(b: bytes) -> bytes:
    return bytes([0x94, 0xC3, len(b) >> 8, len(b) & 0xFF]) + b


# ---------------------------------------------------------------- Bluetooth / USB-Verbindungen
class _Link:
    """Eine offene Verbindung zu einem Gerät (Bluetooth oder USB). Jeder, der mitliest (Jarvis, ThinkKira-Programme),
    hat seine eigene Schlange und bekommt alle FromRadio-Pakete."""

    def __init__(self) -> None:
        self.kunden: dict[str, dict] = {}
        self.t = time.monotonic()
        self.dead = False

    def kunde(self, name: str) -> dict:
        k = self.kunden.setdefault(name, {"q": collections.deque(maxlen=5000), "t": 0.0, "ev": asyncio.Event()})
        self.t = k["t"] = time.monotonic()
        return k

    def rein(self, b: bytes) -> None:
        for k in self.kunden.values():
            k["q"].append(b)
            k["ev"].set()

    def aufraeumen(self) -> None:
        for n in [n for n, k in self.kunden.items() if time.monotonic() - k["t"] > IDLE_CLOSE]:
            self.kunden.pop(n)

    async def send(self, pkt: bytes) -> None:
        raise NotImplementedError

    async def pull(self) -> None:
        """Ausstehende Pakete abholen (Bluetooth: FROMRADIO lesen, bis es leer ist)."""

    async def close(self) -> None:
        self.dead = True


class _BleLink(_Link):
    def __init__(self, hass: HomeAssistant, address: str) -> None:
        super().__init__()
        self.hass, self.address, self.client = hass, address, None
        self._lock = asyncio.Lock()
        self._note = asyncio.Event()

    async def open(self) -> None:
        try:
            from bleak_retry_connector import BleakClientWithServiceCache, establish_connection  # noqa: PLC0415
            from homeassistant.components import bluetooth  # noqa: PLC0415
        except ImportError as err:
            raise BridgeError("Bluetooth ist in Home Assistant nicht eingerichtet.") from err
        dev = None
        for addr in (self.address, self.address.upper()):
            with contextlib.suppress(Exception):
                dev = bluetooth.async_ble_device_from_address(self.hass, addr, connectable=True)
            if dev:
                break
        if not dev:
            raise BridgeError(f"Home Assistant sieht das Gerät {self.address} gerade nicht per Bluetooth "
                              "(zu weit weg, Bluetooth am Gerät aus oder schon mit einem Handy verbunden?).")
        try:
            self.client = await establish_connection(BleakClientWithServiceCache, dev, dev.name or self.address,
                                                     disconnected_callback=lambda _c: self._gone(), max_attempts=3)
        except Exception as err:  # noqa: BLE001
            raise BridgeError(f"Bluetooth-Verbindung zu {self.address} klappt nicht ({str(err)[:160]}).") from err
        try:
            await self.client.start_notify(FROMNUM, lambda _h, _d: self._note.set())
        except Exception as err:  # noqa: BLE001
            if _needs_pin(err):
                await self._pair_or_fail(err)
                await self.client.start_notify(FROMNUM, lambda _h, _d: self._note.set())
            else:
                _LOGGER.debug("FROMNUM-Benachrichtigung nicht möglich: %s", err)

    def _gone(self) -> None:
        self.dead = True
        self._note.set()

    async def _pair_or_fail(self, err: Exception) -> None:
        with contextlib.suppress(Exception):
            if await self.client.pair():
                return
        raise BridgeError("Das Gerät verlangt eine Bluetooth-PIN. Home Assistant kann keine PIN eingeben: Bitte am Gerät "
                          "Bluetooth auf „ohne PIN“ stellen (Jarvis: „Stelle bei <Gerät> bluetooth.mode auf NO_PIN“ "
                          "einmal per USB am PC, oder im Konfigurator).") from err

    async def send(self, pkt: bytes) -> None:
        self.t = time.monotonic()
        try:
            await self.client.write_gatt_char(TORADIO, pkt, response=True)
        except Exception as err:  # noqa: BLE001
            if _needs_pin(err):
                await self._pair_or_fail(err)
                await self.client.write_gatt_char(TORADIO, pkt, response=True)
            else:
                raise

    async def pull(self) -> None:
        async with self._lock:
            for _ in range(400):
                try:
                    b = await self.client.read_gatt_char(FROMRADIO)
                except Exception as err:  # noqa: BLE001
                    if _needs_pin(err):
                        await self._pair_or_fail(err)
                        continue
                    raise
                if not b:
                    break
                self.rein(bytes(b))

    async def wait_note(self, sec: float) -> bool:
        try:
            await asyncio.wait_for(self._note.wait(), sec)
        except TimeoutError:
            return False
        self._note.clear()
        return True

    async def close(self) -> None:
        await super().close()
        if self.client:
            with contextlib.suppress(Exception):
                await self.client.disconnect()


def _needs_pin(err: Exception) -> bool:
    return bool(re.search(r"authenticat|encrypt|insufficient|not permitted|0x05|0x0f", str(err), re.I))


class _UsbLink(_Link):
    def __init__(self, hass: HomeAssistant, port: str) -> None:
        super().__init__()
        self.hass, self.port, self.ser, self.buf = hass, port, None, bytearray()
        self._task: asyncio.Task | None = None
        self._schreiben = asyncio.Lock()

    async def open(self) -> None:
        try:
            import serial  # noqa: PLC0415
        except ImportError as err:
            raise BridgeError("pyserial fehlt in Home Assistant (USB geht nicht).") from err
        if not re.match(r"^/dev/(tty[A-Za-z0-9]+|serial/by-id/[A-Za-z0-9._:+-]+)$", self.port):
            raise BridgeError("Unbekannter USB-Anschluss")
        try:
            self.ser = await self.hass.async_add_executor_job(
                lambda: serial.Serial(self.port, 115200, timeout=0.2, write_timeout=5, exclusive=True))
        except Exception as err:  # noqa: BLE001
            if re.search(r"busy|lock|temporarily", str(err), re.I):
                raise BridgeError("Der USB-Anschluss ist gerade von einer anderen Integration oder einem Add-on in Home Assistant "
                                  "belegt.") from err
            raise BridgeError(f"USB-Anschluss {self.port} ließ sich nicht öffnen ({str(err)[:160]}).") from err
        # Gerät wecken wie die Meshtastic-Bibliothek: 32 × START2
        await self.hass.async_add_executor_job(self.ser.write, b"\xc3" * 32)
        await asyncio.sleep(0.1)
        self._task = self.hass.async_create_background_task(self._reader(), "jarvis_usb_reader")

    async def _reader(self) -> None:
        try:
            while not self.dead:
                data = await self.hass.async_add_executor_job(self.ser.read, 4096)
                if data:
                    self.buf += data
                    for f in frames_from(self.buf):
                        self.rein(f)
        except Exception:  # noqa: BLE001
            self.dead = True
        for k in list(self.kunden.values()):
            k["ev"].set()

    async def send(self, pkt: bytes) -> None:
        self.t = time.monotonic()
        async with self._schreiben:  # mehrere Programme gleichzeitig: Rahmen nie vermischen
            await self.hass.async_add_executor_job(self.ser.write, frame(pkt))

    async def close(self) -> None:
        await super().close()
        if self.ser:
            with contextlib.suppress(Exception):
                await self.hass.async_add_executor_job(self.ser.close)


# ---------------------------------------------------------------- die Brücke
class JarvisBridge:
    """Holt Aufträge von Jarvis ab und führt sie im Heimnetz, per Bluetooth oder USB aus."""

    def __init__(self, hass: HomeAssistant, client, bridge_id: str) -> None:
        self.hass, self.client, self.id = hass, client, bridge_id
        self._since = 0
        self._started = False
        self._task: asyncio.Task | None = None
        self._links: dict[str, _Link] = {}
        self._auf: dict[str, asyncio.Lock] = {}  # je Anschluss nur einmal öffnen
        self.belegt: set[str] = set()  # hier läuft gerade ein Firmware-Update
        self.thinkkira = None  # ThinkKira-Brücke: die eigene (thinkkira.py) oder die der ThinkKira-Integration
        self.thinkkira_neu = None  # baut die eigene ThinkKira-Brücke
        self._tk_wechsel = asyncio.Lock()
        self._tk_seit = 0.0
        self._busy = 0.0
        self._last_nets = 0.0
        self._last_stats = 0.0
        self._version = ""
        self._lan: aiohttp.ClientSession | None = None
        self.online = False
        self.last_error = ""

    # ----- Lebenszyklus
    def start(self) -> None:
        self._task = self.hass.async_create_background_task(self._loop(), "jarvis_bridge")

    async def stop(self) -> None:
        if self.thinkkira and not self.thinkkira_fremd:
            await self.thinkkira.stop()
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
        for k in list(self._links):
            await self._drop(k)
        if self._lan:
            await self._lan.close()

    # ----- ThinkKira-Integration: Ist sie da, ist sie für M5, SX und GAT zuständig und reicht sie an Jarvis weiter
    @property
    def thinkkira_fremd(self) -> bool:
        return hasattr(self.thinkkira, "tk_raw")

    async def thinkkira_abgeben(self, b) -> None:
        """Port 8287, mDNS und USB-Leitungen freigeben, ab jetzt über die ThinkKira-Integration (b) gehen."""
        async with self._tk_wechsel:
            if self.thinkkira is b:
                return
            if self.belegt or (self.thinkkira and not self.thinkkira_fremd and self.thinkkira.update_laeuft()):
                raise BridgeError("Gerade läuft ein Firmware-Update.")
            alt, fremd = self.thinkkira, self.thinkkira_fremd
            self._tk_seit = time.monotonic()
            self.thinkkira = b  # zuerst umstellen: Ein Auftrag dazwischen öffnet den Anschluss sonst wieder
            if alt and not fremd:
                await alt.stop()
            for k in [k for k in self._links if k.startswith("usb:")]:
                await self._drop(k)

    async def thinkkira_uebernehmen(self) -> None:
        """Die ThinkKira-Integration ist weg: wieder selbst zuständig."""
        async with self._tk_wechsel:
            if self.thinkkira_fremd or not self.thinkkira:
                self.thinkkira = self.thinkkira_neu() if self.thinkkira_neu else None
                if self.thinkkira:
                    self.thinkkira.start()

    def _tk_zustaendig(self, ziel: dict):
        b = self.thinkkira if self.thinkkira_fremd else None
        return b if b and all(ziel.values()) and b.kennt(ziel) else None

    @staticmethod
    async def _tk_fragen(auftrag):
        try:
            return await auftrag
        except BridgeError:
            raise
        except Exception as err:  # noqa: BLE001
            raise BridgeError(str(err)[:300] or type(err).__name__) from err

    async def _loop(self) -> None:
        fails = 0
        while True:
            try:
                if time.monotonic() - self._last_nets > 30:
                    self._last_nets = time.monotonic()
                    await self.client.post_json("/j/esp", {"aktion": "bruecke", "netze": self._nets(), "art": "ha"}, device=self.id)
                if time.monotonic() - self._last_stats > 20:  # Werte von HA selbst (HA hat kein HUD, das sie meldet)
                    self._last_stats = time.monotonic()
                    await self._send_stats()
                q = {"since": self._since, "mode": "ha", "art": "ha", "name": "Home Assistant"}
                if self._started:
                    q["ab"] = 1  # ab dem ersten Abruf auch bei since=0 alle neuen Ereignisse (sonst nur die letzte Nummer)
                d = await self.client.get_json("/j/poll", q, device=self.id)
                self._since, self._started = int(d.get("last") or self._since), True
                for e in d.get("events") or []:
                    data = e.get("data") or {}
                    if e.get("type") == "pc-call" and data.get("target") == self.id:
                        self._busy = time.monotonic()
                        self.hass.async_create_background_task(self._handle(data), "jarvis_bridge_call")
                self.online, self.last_error, fails = True, "", 0
                await self._sweep()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                fails += 1
                self.online, self.last_error = False, str(err)[:200]
                if fails in (1, 10):
                    _LOGGER.warning("Jarvis-Brücke: Server nicht erreichbar (%s)", err)
                await asyncio.sleep(min(30, 2 * fails))
                continue
            # Während Aufträge laufen schnell nachfragen (Konfigurator im Fenster), sonst ruhiger
            await asyncio.sleep(0.3 if time.monotonic() - self._busy < 60 else 2.0)

    async def _send_stats(self) -> None:
        try:
            if not self._version:
                from homeassistant.loader import async_get_integration  # noqa: PLC0415

                self._version = str((await async_get_integration(self.hass, "jarvis")).version or "")
            st = await systemwerte.collect(self.hass, self._version)
            await self.client.post_json("/j/device-stats", st, device=self.id, timeout=15)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Jarvis-Brücke: Werte nicht gesendet (%s)", err)

    async def _handle(self, d: dict) -> None:
        action, args = str(d.get("action") or ""), d.get("args") or {}
        try:
            fn = getattr(self, "_a_" + action, None) if re.match(r"^(lan|tk|ble|usb|yt)_[a-z_]+$", action) else None
            result = await fn(args) if fn else {"fehler": f"Home Assistant kennt den Auftrag {action} nicht (Integration aktualisieren?)."}
        except BridgeError as err:
            result = {"fehler": str(err)}
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Auftrag %s fehlgeschlagen", action, exc_info=True)
            result = {"fehler": f"Home Assistant: {str(err)[:300] or type(err).__name__}"}
        try:
            await self.client.post_json("/j/pc/result", {"id": d.get("id"), "result": result}, device=self.id)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Ergebnis nicht übermittelt: %s", err)

    # ----- YouTube für die Discord-Musik-Bots
    async def _a_yt_cookies(self, a: dict) -> dict:
        pfad = self.hass.config.path(YT_COOKIES_DATEI)

        def lesen() -> str | None:
            if not os.path.isfile(pfad):
                return None
            with open(pfad, encoding="utf-8", errors="replace") as f:
                return f.read(1_000_000)

        text = await self.hass.async_add_executor_job(lesen)
        if text is None:
            return {"da": False}
        h = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        return {"da": True, "hash": h} if str(a.get("hash") or "") == h else {"da": True, "hash": h, "text": text}

    async def _a_yt_ton(self, a: dict) -> dict:
        quelle = str(a.get("quelle") or "").strip()[:500]
        job = re.sub(r"[^0-9a-f]", "", str(a.get("job") or ""))[:64]
        if not quelle or len(job) < 16:
            raise BridgeError("Quelle oder Auftrag fehlt")
        if not (quelle.startswith(("ytsearch1:", "https://www.youtube.com/", "https://youtube.com/", "https://youtu.be/",
                                    "https://music.youtube.com/", "https://m.youtube.com/"))):
            raise BridgeError("Nur YouTube")
        try:
            import yt_dlp  # noqa: F401, PLC0415
        except ImportError:
            from homeassistant.requirements import async_process_requirements  # noqa: PLC0415
            try:
                await async_process_requirements(self.hass, "jarvis_yt", ["yt-dlp"])
            except Exception as err:  # noqa: BLE001
                raise BridgeError(f"yt-dlp ließ sich in Home Assistant nicht installieren ({err})") from err
        info = await self.hass.async_add_executor_job(yt_info, quelle)
        self.hass.async_create_background_task(
            self._yt_hochladen(job, info["stream"], info.get("headers") or {}, seite=info.get("url") or ""), "jarvis_yt_ton")
        return {k: info.get(k) for k in ("titel", "dauer", "bild", "url", "live")}

    async def _yt_hochladen(self, job: str, url: str, headers: dict, seite: str = "") -> None:
        """Ton in Stücken (Range) laden, wie yt-dlp, sonst bremst YouTube, und an Jarvis weiterreichen."""
        hd = {k: v for k, v in headers.items() if k.lower() in ("user-agent", "accept", "accept-language", "origin", "referer")}

        async def stuecke():
            pos, gesamt = 0, None
            async with aiohttp.ClientSession(trust_env=False) as sess:
                while gesamt is None or pos < gesamt:
                    ende = pos + YT_STUECK - 1
                    async with sess.get(url, headers={**hd, "Range": f"bytes={pos}-{ende}"},
                                        timeout=aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=60)) as r:
                        if r.status >= 400:
                            raise BridgeError(f"YouTube HTTP {r.status}")
                        m = re.search(r"/(\d+)$", r.headers.get("Content-Range", ""))
                        if m:
                            gesamt = int(m.group(1))
                        n = 0
                        async for chunk in r.content.iter_chunked(65536):
                            n += len(chunk)
                            yield chunk
                        pos += n
                        if r.status == 200 or n == 0:  # Server kann kein Range: alles kam in einem Stück
                            return

        async def datei():
            """Ersatzweg: yt-dlp lädt selbst (Formate, Drosselung, Clients), dann die Datei weiterreichen."""
            tmp = Path(tempfile.gettempdir()) / f"jarvis_yt_{job}.audio"
            erg: dict = {}

            def laden() -> None:
                import yt_dlp  # noqa: PLC0415
                for cl in YT_CLIENTS:
                    opts = {"format": "bestaudio[ext=m4a]/bestaudio/18/best", "outtmpl": str(tmp), "nopart": True, "overwrites": True,
                            "quiet": True, "no_warnings": True, "noprogress": True, "cachedir": False, "socket_timeout": 20,
                            "noplaylist": True}
                    if cl:
                        opts["extractor_args"] = {"youtube": {"player_client": list(cl)}}
                    try:
                        with yt_dlp.YoutubeDL(opts) as ydl:
                            ydl.download([seite])
                        if tmp.exists() and tmp.stat().st_size:
                            return
                    except Exception as err:  # noqa: BLE001
                        erg["fehler"] = str(err)[:200]
                raise BridgeError(f"Download zuhause: {erg.get('fehler') or 'keine Datei'}")

            try:
                await self.hass.async_add_executor_job(laden)
                with tmp.open("rb") as f:
                    while True:
                        c = f.read(65536)
                        if not c:
                            break
                        yield c
            finally:
                tmp.unlink(missing_ok=True)

        fehler: list = []

        async def sicher():
            n = 0
            try:
                async for c in stuecke():
                    n += len(c)
                    yield c
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - Grund an Jarvis melden (sonst sieht man nur „kein Ton“)
                if n or not seite:
                    fehler.append(str(err)[:200] or type(err).__name__)
                    return
                _LOGGER.info("Jarvis-Brücke: YouTube direkt ging nicht (%s), lade mit yt-dlp", err)
                try:
                    async for c in datei():
                        yield c
                except asyncio.CancelledError:
                    raise
                except Exception as err2:  # noqa: BLE001
                    fehler.append(f"{str(err)[:90]}; {str(err2)[:110]}")

        try:
            await self.client.post_stream(f"/j/heim/daten/{job}", sicher(), device=self.id)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            fehler.append(f"Hochladen zu Jarvis: {str(err)[:150]}")
        if fehler:
            _LOGGER.warning("Jarvis-Brücke: YouTube-Ton nicht weitergereicht (%s)", fehler[0])
            try:
                await self.client.post_stream(f"/j/heim/fehler/{job}", json.dumps({"fehler": fehler[0]}).encode(), device=self.id)
            except Exception:  # noqa: BLE001
                pass

    # ----- Netze und HTTP ins Heimnetz
    def _nets(self) -> list[dict]:
        out = []
        try:
            from homeassistant.components import network  # noqa: PLC0415
            adapters = network.async_get_loaded_adapters(self.hass) if hasattr(network, "async_get_loaded_adapters") else []
        except Exception:  # noqa: BLE001
            adapters = []
        for ad in adapters or []:
            for ip in ad.get("ipv4") or []:
                addr, pre = ip.get("address"), int(ip.get("network_prefix") or 24)
                if addr and host_ok(addr):
                    net = ipaddress.ip_network(f"{addr}/{max(22, min(30, pre))}", strict=False)
                    out.append({"name": str(ad.get("name") or "")[:20], "ip": addr, "netz": str(net), "hotspot": False})
        return out

    def _session(self) -> aiohttp.ClientSession:
        if not self._lan or self._lan.closed:
            self._lan = aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True, limit=48), trust_env=False)
        return self._lan

    async def _http(self, url: str, method: str = "GET", headers: dict | None = None, body: bytes | None = None,
                    timeout: float = 6) -> dict:
        check_url(url)
        hd = {k: str(v).replace("\r", "").replace("\n", "") for k, v in (headers or {}).items() if re.match(r"^[A-Za-z0-9-]{1,40}$", str(k))}
        try:
            async with self._session().request(method, url, headers={"User-Agent": "Jarvis", **hd}, data=body,
                                               timeout=aiohttp.ClientTimeout(total=timeout, connect=min(timeout, 4)),
                                               allow_redirects=False) as r:
                raw = await r.content.read(MAX_BODY)
                return {"status": r.status, "headers": {k: v for k, v in r.headers.items()}, "body_b64": base64.b64encode(raw).decode()}
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            return {"status": 0, "fehler": str(err) or type(err).__name__}

    async def _a_lan_nets(self, _a: dict) -> dict:
        return {"netze": self._nets()}

    async def _a_lan_http(self, a: dict) -> dict:
        rq = a.get("anfragen") if isinstance(a.get("anfragen"), list) else [a]
        sem = asyncio.Semaphore(24)

        async def one(q: dict) -> dict:
            async with sem:
                b64 = q.get("body_b64") or ""
                body = base64.b64decode(b64) if b64 else None
                m = str(q.get("methode") or ("POST" if body is not None else "GET")).upper()
                try:
                    return await self._http(str(q.get("url") or ""), m, q.get("headers"), body, max(0.5, min(240, float(q.get("timeout") or 6))))
                except BridgeError as err:
                    return {"status": 0, "fehler": str(err)}
        return {"antworten": list(await asyncio.gather(*[one(q) for q in rq[:400]]))}

    async def _a_lan_knock(self, a: dict) -> dict:
        nets = [str(n) for n in a.get("netze") or []] or [n["netz"] for n in self._nets()]
        hosts: list[str] = [h for h in (a.get("hosts") or []) if host_ok(str(h))]
        for n in nets:
            hosts += [h for h in hosts_of(n) if h not in hosts]
        hosts = hosts[:2048]
        ports = [int(p) for p in (a.get("ports") or [80])][:8]
        to = max(0.1, min(3.0, float(a.get("timeout_ms") or 350) / 1000))
        arp = self._arp(nets)
        mdns_task = self.hass.async_create_background_task(self._mdns(), "jarvis_mdns") if a.get("mdns") else None
        sem = asyncio.Semaphore(128)
        offen: dict[str, list[int]] = {}
        alive: set[str] = set()

        async def try_port(h: str, p: int, tmo: float) -> int:
            try:
                _r, w = await asyncio.wait_for(asyncio.open_connection(h, p), tmo)
                w.close()
                with contextlib.suppress(Exception):
                    await w.wait_closed()
                return 1
            except ConnectionRefusedError:
                return 0
            except (OSError, TimeoutError):
                return -1

        async def probe(h: str, tmo: float) -> None:
            async with sem:
                op = []
                for k, p in enumerate(ports):
                    r = await try_port(h, p, tmo)
                    if r == 1:
                        op.append(p)
                    if r >= 0:
                        alive.add(h)
                    if k == 0 and r < 0 and h not in arp:
                        break
                if op:
                    offen[h] = op
        todo = hosts
        for rnd in range(2 if a.get("zweiter_lauf") else 1):
            tmo = to if rnd == 0 else min(3.0, max(to * 2, 1.2))
            await asyncio.gather(*[probe(h, tmo) for h in todo])
            todo = [h for h in todo if h not in offen]
            if not todo:
                break
        md: dict = {}
        if mdns_task:
            with contextlib.suppress(Exception):
                md = await asyncio.wait_for(mdns_task, 8)
        return {"offen": offen, "lebt": [h for h in alive if h not in offen], "arp": arp, "mdns": md,
                "quellen": {"arp": len(arp), "mdns": len(md)}, "geprueft": len(hosts), "netze": self._nets()}

    @staticmethod
    def _arp(nets: list[str]) -> dict:
        out = {}
        nn = []
        for n in nets:
            with contextlib.suppress(ValueError):
                nn.append(ipaddress.ip_network(n, strict=False))
        with contextlib.suppress(OSError), open("/proc/net/arp", encoding="ascii", errors="ignore") as f:
            for line in f.read().splitlines()[1:]:
                p = line.split()
                if len(p) >= 4 and host_ok(p[0]) and p[3] != "00:00:00:00:00:00" and (not nn or any(ipaddress.ip_address(p[0]) in n for n in nn)):
                    out[p[0]] = p[3]
        return out

    async def _mdns(self) -> dict:
        """mDNS über das Zeroconf von Home Assistant: {ip: [dienste]}"""
        out: dict[str, list[str]] = {}
        try:
            from homeassistant.components import zeroconf  # noqa: PLC0415
            from zeroconf import ServiceStateChange  # noqa: PLC0415
            from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo  # noqa: PLC0415
            aiozc = await zeroconf.async_get_async_instance(self.hass)
        except Exception:  # noqa: BLE001
            return out
        found: list[tuple[str, str]] = []

        def cb(zeroconf, service_type, name, state_change):  # noqa: ARG001
            if state_change is not ServiceStateChange.Removed:
                found.append((service_type, name))
        br = AsyncServiceBrowser(aiozc.zeroconf, MDNS_TYPES, handlers=[cb])
        await asyncio.sleep(3)
        await br.async_cancel()
        for st, name in found[:100]:
            info = AsyncServiceInfo(st, name)
            with contextlib.suppress(Exception):
                await info.async_request(aiozc.zeroconf, 1500)
            for ip in info.parsed_addresses() if info else []:
                if host_ok(ip) and st not in out.setdefault(ip, []):
                    out[ip].append(st)
        return out

    async def _a_lan_radio(self, a: dict) -> dict:
        """Meshtastic-HTTP-API: Pakete schicken, dann fromradio leeren (wie die Jarvis-App am Handy)."""
        base = str(a.get("base") or "")
        check_url(base)
        ziel = {"adresse": urlsplit(base).hostname or ""}
        if b := self._tk_zustaendig(ziel):
            r = await self._tk_fragen(b.tk_raw({**ziel, "senden_b64": list(a.get("put_b64") or []), "drain_s": a.get("drain_s") or 4,
                                                "stop_leer": bool(a.get("stop_leer")), "kunde": "jarvis"}))
            return {"frames": r["frames_b64"]}
        for b64 in a.get("put_b64") or []:
            r = None
            for t in range(3):  # ESP im Stromsparmodus antwortet manchmal zu spät: nochmal
                r = await self._http(base + "/toradio", "PUT", {"Content-Type": "application/x-protobuf"}, base64.b64decode(b64), 8 + 4 * t)
                if r.get("status"):
                    break
                await asyncio.sleep(0.4)
            if not r or not r.get("status"):
                raise BridgeError(f"Gerät antwortet nicht ({(r or {}).get('fehler', '?')})")
            if r["status"] >= 400:
                raise BridgeError(f"Gerät lehnt ab (HTTP {r['status']})")
            await asyncio.sleep(0.15)
        until = time.monotonic() + max(1.0, min(30.0, float(a.get("drain_s") or 4)))
        stop = bool(a.get("stop_leer"))
        frames, empty, slow = [], 0, 0
        while time.monotonic() < until:
            r = await self._http(base + "/fromradio?all=false", "GET", {"Accept": "application/x-protobuf"}, None, 8)
            if not r.get("status"):
                slow += 1
                if slow >= 4 and not frames:
                    raise BridgeError(f"Gerät antwortet nicht ({r.get('fehler')})")
                if slow >= 8:
                    break
                until = max(until, time.monotonic() + 2)
                continue
            if r["status"] == 200 and r.get("body_b64"):
                frames.append(r["body_b64"])
                empty = 0
                if len(frames) > 600:
                    break
            else:
                empty += 1
                if stop and frames and empty >= 3:
                    break
                await asyncio.sleep(0.25)
        return {"frames": frames}

    async def _tk_update(self, src: str, adresse: str) -> dict | None:
        """Update eines M5/SX macht die ThinkKira-Integration, wenn sie das Gerät kennt."""
        m = re.match(r"^https://github\.com/Kirakodo/ThinkKira(?:M5|SX)/releases/download/(v[0-9][0-9A-Za-z.-]*)/", src)
        b = self._tk_zustaendig({"adresse": adresse}) if m else None
        g = next((g for g in b.geraete() if g.get("adresse") == adresse), None) if b else None
        if not g:
            return None
        j = (await self._tk_fragen(b.auftrag({"aktion": "update", "id": g["id"], "tag": m.group(1)})))["job"]
        ende = time.monotonic() + 280
        while time.monotonic() < ende:
            await asyncio.sleep(1)
            d = await self._tk_fragen(b.auftrag({"aktion": "job", "job": j}))
            if d.get("fertig"):
                if not d.get("ok"):
                    raise BridgeError(d.get("meldung") or "Update fehlgeschlagen")
                return {"status": 200, "groesse": 0, "text": "OK"}
        raise BridgeError("Das Update dauert zu lange. Bitte den Stand in Home Assistant bei ThinkKira ansehen.")

    async def _a_lan_upload(self, a: dict) -> dict:
        """Firmware von einer https-Adresse holen und ans Gerät hochladen (ESP-OTA)."""
        src, ziel = str(a.get("quelle") or ""), str(a.get("ziel") or "")
        if not src.startswith("https://"):
            raise BridgeError("Firmware nur von https-Adressen")
        check_url(ziel)
        if r := await self._tk_update(src, urlsplit(ziel).hostname or ""):
            return r
        from homeassistant.helpers.aiohttp_client import async_get_clientsession  # noqa: PLC0415
        async with async_get_clientsession(self.hass).get(src, timeout=aiohttp.ClientTimeout(total=120)) as r:
            if r.status >= 400:
                raise BridgeError(f"Firmware-Download HTTP {r.status}")
            fw = await r.content.read(16_000_001)
        if len(fw) > 16_000_000:
            raise BridgeError("Firmware zu groß")
        hd = a.get("headers") or {}
        for u in a.get("vorher") or []:
            with contextlib.suppress(BridgeError):
                await self._http(str(u), "GET", hd, None, 8)
        form = aiohttp.FormData()
        form.add_field(str(a.get("feld") or "update"), fw, filename=re.sub(r'["\r\n]', "", str(a.get("dateiname") or "firmware.bin")),
                       content_type="application/octet-stream")
        try:
            async with self._session().post(ziel, data=form, headers=hd, timeout=aiohttp.ClientTimeout(total=240)) as r:
                txt = (await r.content.read(4000)).decode("utf-8", "replace")
                return {"status": r.status, "groesse": len(fw), "text": txt}
        except (aiohttp.ClientError, TimeoutError) as err:
            raise BridgeError(f"Upload ans Gerät fehlgeschlagen ({err})") from err

    # ----- Bluetooth und USB
    async def _a_ble_list(self, _a: dict) -> dict:
        try:
            from homeassistant.components import bluetooth  # noqa: PLC0415
            infos = bluetooth.async_discovered_service_info(self.hass, connectable=True)
        except Exception:  # noqa: BLE001
            return {"geraete": [], "hinweis": "Bluetooth ist in Home Assistant nicht eingerichtet."}
        out = []
        for i in infos:
            if MESH_SERVICE in [u.lower() for u in (i.service_uuids or [])]:
                out.append({"name": i.name or "", "adresse": i.address, "rssi": i.rssi, "quelle": getattr(i, "source", "")})
        return {"geraete": sorted(out, key=lambda x: -(x["rssi"] or -999))}

    async def _a_usb_list(self, _a: dict) -> dict:
        def ports():
            try:
                from serial.tools import list_ports  # noqa: PLC0415
            except ImportError:
                return []
            out = []
            for p in list_ports.comports():
                if not p.vid:
                    continue
                by_id = ""
                with contextlib.suppress(OSError):
                    for n in os.listdir("/dev/serial/by-id"):
                        if os.path.realpath("/dev/serial/by-id/" + n) == p.device:
                            by_id = "/dev/serial/by-id/" + n
                out.append({"port": by_id or p.device, "beschreibung": p.description or "", "hersteller": p.manufacturer or "",
                            "vid": f"{p.vid:04x}", "pid": f"{p.pid or 0:04x}", "seriennr": p.serial_number or ""})
            return out
        return {"ports": await self.hass.async_add_executor_job(ports)}

    async def _link(self, a: dict) -> tuple[str, _Link]:
        v = str(a.get("verbindung") or "")
        if v == "ble":
            addr = str(a.get("ble") or a.get("adresse") or "")
            if not re.match(r"^[0-9A-Fa-f:-]{12,40}$", addr):
                raise BridgeError("Bluetooth-Adresse fehlt")
            key = "ble:" + addr.upper()
        elif v == "usb":
            addr = str(a.get("port") or "")
            key = self.usb_key(addr)
        else:
            raise BridgeError("verbindung muss ble oder usb sein")
        async with self._auf.setdefault(key, asyncio.Lock()):
            if key in self.belegt:
                raise BridgeError("Auf dieses Gerät wird gerade eine Firmware aufgespielt.")
            ln = self._links.get(key)
            if ln and ln.dead:
                await self._drop(key)
                ln = None
            if not ln:
                ln = _BleLink(self.hass, addr) if v == "ble" else _UsbLink(self.hass, addr)
                try:
                    await ln.open()
                except BaseException:
                    await ln.close()
                    raise
                self._links[key] = ln
            ln.t = time.monotonic()
        return key, ln

    @staticmethod
    def usb_key(port: str) -> str:
        """/dev/serial/by-id/… und /dev/ttyACM0 sind derselbe Anschluss."""
        return "usb:" + os.path.realpath(port)

    async def usb_sperren(self, port: str) -> str:
        """Anschluss für ein Firmware-Update allein haben (belegt), offene Verbindungen schließen."""
        key = self.usb_key(port)
        async with self._auf.setdefault(key, asyncio.Lock()):
            if key in self.belegt:
                raise BridgeError("Auf dieses Gerät wird gerade eine Firmware aufgespielt.")
            self.belegt.add(key)
            await self._drop(key)
        return key

    async def _drop(self, key: str) -> None:
        ln = self._links.pop(key, None)
        if ln:
            await ln.close()

    async def _sweep(self) -> None:
        for k, ln in list(self._links.items()):
            ln.aufraeumen()
            if ln.dead or time.monotonic() - ln.t > IDLE_CLOSE:
                await self._drop(k)

    async def _ist_gat(self, port: str) -> bool:
        key = self.usb_key(port)
        return any(self.usb_key(p["port"]) == key and p["vid"] == "239a" for p in (await self._a_usb_list({}))["ports"])

    async def _a_tk_raw(self, a: dict) -> dict:
        """ToRadio-Pakete per Bluetooth/USB schicken, FromRadio abholen.
        {verbindung, ble|port, senden_b64, warten_ms} oder mit drain_s/stop_leer wie lan_radio; zu = schließen;
        kunde: wer fragt (mehrere gleichzeitig am selben Gerät)."""
        v = str(a.get("verbindung") or "")
        ziel = {"usb": {"port": str(a.get("port") or "")}, "wlan": {"adresse": str(a.get("adresse") or "")}}.get(v)
        if ziel and (b := self._tk_zustaendig(ziel)):
            mehr = {k: a[k] for k in ("warten_ms", "drain_s", "stop_leer", "zu") if a.get(k) is not None}
            return await self._tk_fragen(b.tk_raw({**ziel, **mehr, "senden_b64": list(a.get("senden_b64") or a.get("put_b64") or []),
                                                   "kunde": str(a.get("kunde") or "jarvis")[:80]}))
        # Kurz nach der Übergabe fragt die ThinkKira-Integration die Anschlüsse noch ab. Was sie danach nicht kennt, ist ein anderes Gerät.
        if v == "usb" and self.thinkkira_fremd and not a.get("zu") and time.monotonic() - self._tk_seit < 60 and await self._ist_gat(ziel["port"]):
            raise BridgeError("Die ThinkKira-Integration erkennt das Gerät gerade noch. Bitte gleich nochmal versuchen.")
        if v == "wlan":
            r = await self._a_lan_radio({"base": f"http://{a.get('adresse')}/api/v1", "put_b64": a.get("senden_b64") or [],
                                         "drain_s": max(1.0, float(a.get("warten_ms") or 1000) / 1000), "stop_leer": True})
            return {"frames_b64": r["frames"]}
        name = str(a.get("kunde") or "jarvis")[:80]
        if a.get("zu"):
            key = ("ble:" + str(a.get("ble") or a.get("adresse") or "").upper()) if v == "ble" else self.usb_key(str(a.get("port") or ""))
            if ln := self._links.get(key):
                ln.kunden.pop(name, None)
                if not ln.kunden:
                    await self._drop(key)
            return {"frames_b64": []}
        key, ln = await self._link(a)
        ich = ln.kunde(name)
        try:
            for b64 in (a.get("senden_b64") or a.get("put_b64") or [])[:300]:
                await ln.send(base64.b64decode(b64))
            drain = a.get("drain_s")
            wait = max(1.0, min(30.0, float(drain))) if drain is not None else max(0.0, min(5.0, float(a.get("warten_ms") or 1000) / 1000))
            stop = bool(a.get("stop_leer")) if drain is not None else True
            out: list[bytes] = []
            end, quiet = time.monotonic() + wait, 0
            while len(out) < 600:
                await ln.pull()
                got = 0
                while ich["q"]:
                    out.append(ich["q"].popleft())
                    got += 1
                if ln.dead and not out:
                    raise BridgeError("Verbindung zum Gerät verloren (Kabel gezogen, Neustart oder außer Reichweite?)")
                quiet = 0 if got else quiet + 1
                if stop and out and quiet >= (3 if drain is not None else 1):
                    break
                rem = end - time.monotonic()
                if rem <= 0:
                    break
                if isinstance(ln, _BleLink):
                    await ln.wait_note(min(rem, 0.4))
                else:
                    await asyncio.sleep(min(rem, 0.15))
            ln.t = ich["t"] = time.monotonic()
            return {"frames_b64": [base64.b64encode(b).decode() for b in out]}
        except BridgeError:
            await self._drop(key)
            raise
        except Exception as err:  # noqa: BLE001
            await self._drop(key)
            raise BridgeError(f"Gerät: {str(err)[:200] or type(err).__name__}") from err

    async def _a_tk_bruecke(self, a: dict) -> dict:
        if not self.thinkkira:
            raise BridgeError("Die ThinkKira-Brücke läuft in Home Assistant nicht.")
        return await self._tk_fragen(self.thinkkira.auftrag(a))
