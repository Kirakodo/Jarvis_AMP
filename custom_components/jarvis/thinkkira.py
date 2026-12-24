"""ThinkKira-Brücke: ein GAT am USB des Home-Assistant-Rechners im ThinkKira-Programm (PC) und in der App zeigen.

Eigener kleiner HTTP-Server im Heimnetz (Port 8287), gleiche Schnittstelle wie am Jarvis-Knoten (_tkb_* in hud_server.py).
Programm und App finden ihn per mDNS („_thinkkira._tcp“) und koppeln sich einmal mit einem Code. Der Code steht in
Home Assistant unter Jarvis → Konfigurieren, oder Jarvis sagt ihn. Den USB-Anschluss teilen sich alle über JarvisBridge._link:
Jarvis und mehrere Programme arbeiten gleichzeitig am selben Gerät.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import ipaddress
import json
import logging
import re
import secrets
import time

import aiohttp
from aiohttp import web

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from . import nrf_dfu
from .bruecke import BridgeError, JarvisBridge

_LOGGER = logging.getLogger(__name__)

PORT = 8287
TK_PORT = 287  # Meshtastic-Portnummer der ThinkKira-Befehle
# USB-Kennung (Adafruit nRF52840), mit 0x8000 läuft die Firmware, ohne steht das Gerät im Update-Modus. M5 und SX folgen.
VID, PIDS = "239a", {"8029": "gat", "802a": "gat", "0029": "gat", "002a": "gat"}
REPO = {"gat": "Kirakodo/ThinkKiraGAT"}
OTA = {"gat": "thinkkira-gat-ota.zip"}
NAME = {"gat": "ThinkKira GAT"}
KOPF = {
    # Zugriff schützt der Schlüssel, keine Cookies: die Oberfläche läuft unter file:// (PC) bzw. https://localhost (App)
    "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Authorization, Content-Type",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Private-Network": "true",
    "Access-Control-Max-Age": "600", "Cache-Control": "no-store",
}


# ---------------------------------------------------------------- Meshtastic lesen, ohne Protobuf-Bibliothek
def _varint(n: int) -> bytes:
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def felder(b: bytes) -> dict[int, list]:
    """Protobuf-Nachricht in {Feldnummer: [Werte]} zerlegen (Zahlen als int, alles mit Länge als bytes)."""
    out: dict[int, list] = {}
    i = 0

    def zahl() -> int:
        nonlocal i
        w = s = 0
        while True:
            c = b[i]
            i += 1
            w |= (c & 127) << s
            if c < 128:
                return w
            s += 7

    try:
        while i < len(b):
            kopf = zahl()
            art = kopf & 7
            if art == 0:
                w = zahl()
            elif art in (1, 5):
                n = 8 if art == 1 else 4
                w, i = int.from_bytes(b[i:i + n], "little"), i + n
            elif art == 2:
                n = zahl()
                w, i = b[i:i + n], i + n
            else:
                break
            out.setdefault(kopf >> 3, []).append(w)
    except IndexError:
        pass
    return out


def _bytes(f: dict, n: int) -> bytes:
    w = (f.get(n) or [b""])[-1]
    return w if isinstance(w, bytes) else b""


def _zahl(f: dict, n: int) -> int:
    w = (f.get(n) or [0])[-1]
    return w if isinstance(w, int) else 0


def _text(b: bytes) -> str:
    return b.decode("utf-8", "replace").strip()[:60]


def befehl(an: int, text: str) -> bytes:
    """ToRadio mit einem ThinkKira-Befehl ans Gerät selbst."""
    t = text.encode()
    data = b"\x08" + _varint(TK_PORT) + b"\x12" + _varint(len(t)) + t
    p = b"\x15" + an.to_bytes(4, "little") + b"\x22" + _varint(len(data)) + data + b"\x35" + (secrets.randbits(31) or 1).to_bytes(4, "little")
    return b"\x0a" + _varint(len(p)) + p


def chip_nummer(b: bytes) -> str:
    return b.hex() if len(b) == 16 and len(set(b)) > 1 else ""


def ble_adresse(chip: str) -> str:
    """Bluetooth-Adresse des nRF52: Sie steckt in der hinteren Hälfte der Chip-Nummer."""
    b = bytes.fromhex(chip)[8:14] if len(chip) == 32 else b""
    return ":".join(f"{x:02X}" for x in (b[5] | 0xC0, *b[4::-1])) if b else ""


def _adressen(netze: list[dict]) -> list[str]:
    """Eigene Adressen im Heimnetz, ohne die internen Netze von Home Assistant (hassio, docker)."""
    alle = [n for n in netze if not re.match(r"^(hassio|docker|veth|br-|lo)", n.get("name") or "")]
    return list(dict.fromkeys(n["ip"] for n in alle or netze))


class ThinkKiraBruecke:
    def ble_adressen(self) -> set[str]:
        return {ble_adresse(i) for i in self.geraete} - {""}

    def __init__(self, hass: HomeAssistant, bridge: JarvisBridge) -> None:
        self.hass, self.bridge = hass, bridge
        self.id = bridge.id
        self._store = Store(hass, 1, f"jarvis_thinkkira_{bridge.id}", private=True)
        self._geladen = False
        self._daten: dict = {"kunden": [], "usb": {}}  # usb: Seriennummer -> Gerät (auch im Update-Modus erkennbar)
        self._code = {"code": "", "bis": 0.0, "falsch": 0}
        self.erkannt = None  # wird mit jedem neu erkannten Gerät gerufen
        self.geraete: dict[str, dict] = {}  # Chip-Nummer -> {id, modell, name, kurz, version, port, seriennr, update_modus}
        self._ports: dict[tuple, dict] = {}
        self._sitz: dict[str, tuple] = {}  # Sitzung eines Programms -> (Verbindung, zuletzt)
        self.jobs: dict[str, dict] = {}
        self._runner: web.AppRunner | None = None
        self._info = None
        self._task: asyncio.Task | None = None

    # ----- Lebenszyklus
    def start(self) -> None:
        self._task = self.hass.async_create_background_task(self._lauf(), "jarvis_thinkkira")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
        if self._info:
            with contextlib.suppress(Exception):
                from homeassistant.components import zeroconf  # noqa: PLC0415
                await (await zeroconf.async_get_async_instance(self.hass)).async_unregister_service(self._info)
            self._info = None
        if self._runner:
            await self._runner.cleanup()
            self._runner = None
        if self._geladen:  # ausstehendes Speichern gleich erledigen: Die ThinkKira-Integration liest die Kopplungen danach
            await self._store.async_save(self._daten)

    def update_laeuft(self) -> bool:
        return any(not j["fertig"] for j in self.jobs.values())

    def liste(self) -> list[dict]:
        return list(self.geraete.values())

    async def _lauf(self) -> None:
        with contextlib.suppress(Exception):
            self._daten.update(await self._store.async_load() or {})
            self._geladen = True
        while not await self._server():
            await asyncio.sleep(15)  # nach dem Neuladen hält der alte Server den Port noch kurz
        n = 0
        while True:
            if n % 15 == 0:
                await self._mdns()
            n += 1
            try:
                await self._suchen()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("ThinkKira-Brücke, Suche: %s", err)
            await asyncio.sleep(4)

    async def _server(self) -> bool:
        app = web.Application(client_max_size=200_000)
        app.router.add_route("*", "/{pfad:.*}", self._anfrage)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
        try:
            await runner.setup()
            await web.TCPSite(runner, "0.0.0.0", PORT, reuse_address=True).start()
        except OSError as err:
            _LOGGER.warning("ThinkKira-Brücke: Port %s ist belegt (%s)", PORT, err)
            await runner.cleanup()
            return False
        self._runner = runner
        return True

    async def _mdns(self) -> None:
        """Im WLAN bekannt machen, über das Zeroconf von Home Assistant. Ändert sich die Adresse, neu melden."""
        ips = _adressen(self.bridge._nets())  # noqa: SLF001
        if not ips or (self._info and self._info.parsed_addresses() == ips):
            return
        try:
            from homeassistant.components import zeroconf  # noqa: PLC0415
            from zeroconf.asyncio import AsyncServiceInfo  # noqa: PLC0415

            az = await zeroconf.async_get_async_instance(self.hass)
            if self._info:
                await az.async_unregister_service(self._info)
                self._info = None
            kurz = self.id.rsplit("-", 1)[-1]
            info = AsyncServiceInfo("_thinkkira._tcp.local.", f"ThinkKira-Bruecke Home Assistant {kurz}._thinkkira._tcp.local.", port=PORT,
                                    properties={"bruecke": "1"}, server=f"thinkkira-bruecke-{kurz}.local.", parsed_addresses=ips)
            await az.async_register_service(info, allow_name_change=True)
            self._info = info
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("ThinkKira-Brücke: mDNS nicht möglich (%s)", err)

    def am_anschluss(self, port: str) -> dict | None:
        key = self.bridge.usb_key(port)
        return next((g for g in self.geraete.values() if self.bridge.usb_key(g["port"]) == key), None)

    # ----- Koppeln
    def neuer_code(self) -> str:
        self._code = {"code": f"{secrets.randbelow(10 ** 6):06d}", "bis": time.time() + 600, "falsch": 0}
        return self._code["code"]

    def code(self) -> str:
        return self._code["code"] if time.time() < self._code["bis"] else ""

    async def _koppeln(self, code: str, name: str) -> str:
        """Code prüfen, eigenen Schlüssel für dieses Programm ausgeben. Fünf falsche Versuche machen den Code ungültig."""
        c = self._code
        if not self.code():
            raise PermissionError("Der Code ist abgelaufen. In Home Assistant oder Jarvis einen neuen zeigen lassen.")
        if not secrets.compare_digest(c["code"].encode(), code.encode()):
            c["falsch"] += 1
            if c["falsch"] >= 5:
                c["code"] = ""
                raise PermissionError("Zu oft falsch. In Home Assistant oder Jarvis einen neuen Code zeigen lassen.")
            raise PermissionError("Der Code stimmt nicht.")
        c["code"] = ""  # gilt nur für ein Programm
        token = secrets.token_urlsafe(32)
        self._daten["kunden"] = [*self._daten["kunden"], {
            "id": secrets.token_hex(5), "name": (name.strip() or "ThinkKira")[:40],
            "hash": hashlib.sha256(token.encode()).hexdigest(), "t": time.time(), "zuletzt": time.time()}][-30:]
        await self._store.async_save(self._daten)
        return token

    def _kunde(self, token: str) -> dict | None:
        if not token:
            return None
        h = hashlib.sha256(token.encode()).hexdigest()
        k = next((k for k in self._daten["kunden"] if secrets.compare_digest(str(k.get("hash") or ""), h)), None)
        if k and time.time() - float(k.get("zuletzt") or 0) > 600:
            k["zuletzt"] = time.time()
            self._store.async_delay_save(lambda: self._daten, 30)
        return k

    def kunden(self) -> list[dict]:
        return [{x: k.get(x) for x in ("id", "name", "zuletzt")} for k in self._daten["kunden"]]

    async def loesen(self, ids: list[str]) -> None:
        self._daten["kunden"] = [k for k in self._daten["kunden"] if k.get("id") not in ids]
        await self._store.async_save(self._daten)

    # ----- Geräte am USB
    async def _suchen(self) -> None:
        """Angesteckte ThinkKira-Geräte erkennen. Jeden Anschluss nur einmal fragen, bis er neu angesteckt wird."""
        if self.bridge.belegt:
            return  # gerade läuft ein Update: Anschlüsse wechseln
        da = {}
        for p in (await self.bridge._a_usb_list({}))["ports"]:  # noqa: SLF001
            if p["vid"] == VID and p["pid"] in PIDS:
                da[(p["port"], p["pid"], p["seriennr"])] = PIDS[p["pid"]]
        for k in [k for k in self._ports if k not in da]:
            weg = self._ports.pop(k)
            if (self.geraete.get(weg["id"]) or {}).get("port") == k[0]:
                self.geraete.pop(weg["id"])
        for k, modell in da.items():
            st = self._ports.setdefault(k, {"id": "", "naechste": 0.0, "mal": 0})
            if st["id"] or time.monotonic() < st["naechste"]:
                continue
            st["mal"] += 1
            st["naechste"] = time.monotonic() + min(300, 10 * st["mal"])
            if not int(k[1], 16) & 0x8000:  # Update-Modus: nur zeigen, wenn wir das Gerät von vorher kennen
                g = self._daten["usb"].get(k[2]) if k[2] else None
                if g:
                    st["id"] = g["id"]
                    self.geraete[g["id"]] = {**g, "version": "", "port": k[0], "seriennr": k[2], "update_modus": True}
                continue
            try:
                g = await self._fragen(k[0])
            except Exception as err:  # noqa: BLE001 - startet gerade, belegt oder ein anderes nRF52-Gerät
                (_LOGGER.warning if st["mal"] == 3 else _LOGGER.debug)("ThinkKira-Brücke: %s antwortet nicht (%s)", k[0], err)
                continue
            if not g:
                continue
            st["id"] = g["id"]
            fest = {"id": g["id"], "modell": modell, "name": g["name"] or NAME[modell], "kurz": g["kurz"]}
            self.geraete[g["id"]] = {**fest, "version": g["version"], "port": k[0], "seriennr": k[2], "update_modus": False}
            if k[2] and self._daten["usb"].get(k[2]) != fest:
                self._daten["usb"][k[2]] = fest
                await self._store.async_save(self._daten)
            _LOGGER.info("ThinkKira-Brücke: %s an %s erkannt", fest["name"], k[0])
            if self.erkannt:
                self.erkannt(self.geraete[g["id"]])

    async def _fragen(self, port: str) -> dict | None:
        """Chip-Nummer, Name und ThinkKira-Version. None: antwortet, ist aber kein ThinkKira-Gerät."""
        v = {"verbindung": "usb", "port": port, "kunde": "suche"}
        ich, name, kurz, chip, version = 0, "", "", "", ""

        async def lesen(pakete: list[bytes], sek: float, fertig) -> None:
            nonlocal ich, name, kurz, chip, version
            ende = time.monotonic() + sek
            while time.monotonic() < ende:
                r = await self.bridge._a_tk_raw({**v, "senden_b64": [base64.b64encode(p).decode() for p in pakete], "warten_ms": 500})  # noqa: SLF001
                pakete = []
                for b64 in r["frames_b64"]:
                    f = felder(base64.b64decode(b64))
                    if 3 in f:
                        my = felder(_bytes(f, 3))
                        ich, chip = _zahl(my, 1), chip_nummer(_bytes(my, 12))
                    elif 4 in f:
                        n = felder(_bytes(f, 4))
                        if ich and _zahl(n, 1) == ich:
                            u = felder(_bytes(n, 2))
                            name, kurz = _text(_bytes(u, 2)), _text(_bytes(u, 3))
                    elif 2 in f:
                        d = felder(_bytes(felder(_bytes(f, 2)), 4))
                        teile = _text(_bytes(d, 2)).split("|") if _zahl(d, 1) == TK_PORT else []
                        if teile[:1] == ["m"] and len(teile) > 2:
                            version = teile[2]
                    if fertig(f):
                        return

        try:
            nr = secrets.randbits(30) | 1
            await lesen([b"\x18" + _varint(nr)], 10, lambda f: _zahl(f, 7) == nr)
            if not ich or not chip:
                raise BridgeError("keine Antwort")
            await lesen([befehl(ich, "get")], 5, lambda _f: bool(version))
        finally:
            with contextlib.suppress(Exception):
                await self.bridge._a_tk_raw({**v, "zu": True})  # noqa: SLF001
        return {"id": chip, "name": name, "kurz": kurz, "version": version} if version else None

    # ----- Firmware
    def update(self, g: dict, tag: str = "") -> dict:
        alt = next((j for j in self.jobs.values() if j["geraet"] == g["id"] and not j["fertig"]), None)
        if alt:
            return {"job": alt["id"]}  # läuft schon (PC und Handy gleichzeitig getippt)
        j = {"id": "a" + secrets.token_hex(8), "geraet": g["id"], "fertig": False, "ok": None, "prozent": 1, "schritt": "Lade Firmware …", "meldung": ""}
        self.jobs[j["id"]] = j
        for k in list(self.jobs)[:-20]:
            self.jobs.pop(k)
        self.hass.async_create_background_task(self._update_lauf(dict(g), j, tag), "jarvis_thinkkira_update")
        return {"job": j["id"]}

    async def _update_lauf(self, g: dict, j: dict, tag: str) -> None:
        ok, key = False, ""
        try:
            prog, dat = await self._laden(g["modell"], tag)
            key = await self.bridge.usb_sperren(g["port"])
            j.update(prozent=10, schritt="Schicke das Gerät in den Update-Modus …")
            port = await self._update_modus(g)
            self.bridge.belegt.add(key2 := self.bridge.usb_key(port))
            try:
                j.update(prozent=15, schritt="Spiele die Firmware auf, Kabel nicht abziehen …")
                loop = asyncio.get_running_loop()
                await self.hass.async_add_executor_job(
                    nrf_dfu.senden, port, prog, dat, lambda p: loop.call_soon_threadsafe(j.update, {"prozent": 15 + round(p * 0.75)}))
            finally:
                if key2 != key:
                    self.bridge.belegt.discard(key2)
            j.update(prozent=92, schritt="Warte, bis das Gerät neu gestartet ist …")
            self._ports.clear()
            self.geraete.pop(g["id"], None)
            self.bridge.belegt.discard(key)
            ende = time.monotonic() + 90
            while time.monotonic() < ende and not (ok := bool((self.geraete.get(g["id"]) or {}).get("version"))):
                await asyncio.sleep(1)
            if ok:
                j["meldung"] = f"{g['name']} hat jetzt Version {self.geraete[g['id']]['version']}."
            elif (self.geraete.get(g["id"]) or {}).get("update_modus"):
                j["meldung"] = "Das Gerät hat die neue Firmware nicht übernommen und steht noch im Update-Modus. Bitte das Update nochmal starten."
            else:
                j["meldung"] = "Die Firmware ist aufgespielt, das Gerät meldet sich aber noch nicht. Bitte kurz ab- und wieder anstecken."
        except asyncio.CancelledError:
            raise
        except (BridgeError, nrf_dfu.DfuFehler) as err:
            j["meldung"] = str(err)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("ThinkKira-Brücke: Update fehlgeschlagen", exc_info=True)
            j["meldung"] = f"Update fehlgeschlagen: {str(err)[:200] or type(err).__name__}"
        finally:
            if key:
                self.bridge.belegt.discard(key)
                self._ports.clear()  # neu fragen, sonst bliebe die alte Version stehen
                if not ok:
                    self.geraete.pop(g["id"], None)
            j.update(fertig=True, ok=ok, prozent=100 if ok else j["prozent"])

    async def _laden(self, modell: str, tag: str) -> tuple[bytes, bytes]:
        from homeassistant.helpers.aiohttp_client import async_get_clientsession  # noqa: PLC0415

        weg = f"download/{tag}" if re.match(r"^v[0-9][0-9A-Za-z.-]{0,30}$", tag) else "latest/download"
        try:
            async with async_get_clientsession(self.hass).get(f"https://github.com/{REPO[modell]}/releases/{weg}/{OTA[modell]}",
                                                              timeout=aiohttp.ClientTimeout(total=120)) as r:
                if r.status != 200:
                    raise BridgeError(f"Die Firmware ließ sich nicht laden (GitHub: HTTP {r.status}).")
                roh = await r.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise BridgeError("Die Firmware ließ sich nicht laden. Hat Home Assistant Internet?") from err
        return await self.hass.async_add_executor_job(nrf_dfu.paket_lesen, roh)

    async def _boot_ports(self) -> dict[str, str]:
        """Anschlüsse im Update-Modus: {Anschluss: Seriennummer}"""
        return {p["port"]: p["seriennr"] for p in (await self.bridge._a_usb_list({}))["ports"]  # noqa: SLF001
                if p["vid"] == VID and not int(p["pid"], 16) & 0x8000}

    async def _update_modus(self, g: dict) -> str:
        vorher = await self._boot_ports()
        if g.get("update_modus") and g["port"] in vorher:
            return g["port"]
        jetzt = next((p for p in (await self.bridge._a_usb_list({}))["ports"] if p["port"] == g["port"]), None)  # noqa: SLF001
        if not jetzt or jetzt["seriennr"] != g["seriennr"]:
            raise BridgeError("An diesem Anschluss steckt das Gerät nicht mehr.")
        await self.hass.async_add_executor_job(nrf_dfu.antippen, g["port"])
        ende = time.monotonic() + 20
        while time.monotonic() < ende:
            await asyncio.sleep(0.5)
            da = await self._boot_ports()
            # gleiche Seriennummer; sonst nur ein Anschluss, der gerade erst dazugekommen ist
            treffer = [p for p, s in da.items() if s and s == g["seriennr"]] or [p for p in da if p not in vorher]
            if len(treffer) == 1:
                await asyncio.sleep(1)  # Rechte und Namen des neuen Anschlusses sind erst kurz danach da
                return treffer[0]
        raise BridgeError("Das Gerät ist nicht in den Update-Modus gegangen. Bitte ab- und wieder anstecken, dann nochmal.")

    # ----- Aufträge von Jarvis
    async def auftrag(self, a: dict) -> dict:
        was = str(a.get("aktion") or "stand")
        if was == "code":
            self.neuer_code()
        elif was == "loesen":
            await self.loesen([str(a.get("kunde") or "")])
        elif was == "update":
            g = self.am_anschluss(str(a.get("port") or ""))
            if not g:
                raise BridgeError("An diesem USB-Anschluss von Home Assistant ist gerade kein ThinkKira GAT erkannt.")
            if a.get("chip_id") and a["chip_id"] != g["id"]:
                raise BridgeError(f"An diesem Anschluss steckt ein anderes Gerät ({g['name']}). Es wurde nichts geschrieben.")
            return self.update(g, str(a.get("tag") or ""))
        elif was == "job":
            j = self.jobs.get(str(a.get("job") or ""))
            if not j:
                raise BridgeError("Kein solcher Auftrag")
            return {**{k: j[k] for k in ("id", "fertig", "ok", "prozent", "meldung")}, "log": j["schritt"]}
        return {"geraete": [{**self.zeigen(g), "port": g["port"], "dev": self.bridge.usb_key(g["port"])[4:]} for g in self.geraete.values()], "code": self.code(), "kunden": self.kunden()}

    # ----- HTTP fürs Programm und die App
    @staticmethod
    def zeigen(g: dict) -> dict:
        return {k: g.get(k, "") for k in ("id", "modell", "name", "kurz", "version")}

    async def _anfrage(self, req: web.Request) -> web.Response:
        try:
            ip = ipaddress.ip_address((req.remote or "").split("%")[0])
        except ValueError:
            ip = None
        if not ip or not (ip.is_private or ip.is_link_local or ip.is_loopback):
            return web.json_response({"fehler": "Nur im Heimnetz"}, status=403, headers=KOPF)
        if req.method == "OPTIONS":
            return web.Response(status=204, headers=KOPF)
        try:
            body = json.loads(await req.read() or b"{}")
        except ValueError:
            body = {}
        h = req.headers.get("Authorization") or ""
        try:
            code, d = await self._antwort(req.method, req.path, h[7:] if h.startswith("Bearer ") else "", body if isinstance(body, dict) else {})
        except ConnectionResetError as err:
            code, d = 410, {"fehler": str(err)}
        except Exception as err:  # noqa: BLE001
            code, d = 503, {"fehler": str(err)[:200] or type(err).__name__}
        return web.json_response(d, status=code, headers=KOPF)

    async def _antwort(self, methode: str, pfad: str, token: str, body: dict) -> tuple[int, dict]:
        teile = [t for t in pfad.split("/") if t]
        was = teile[1] if teile[:1] == ["tk"] and len(teile) > 1 else ""
        if methode == "GET" and was == "info":
            return 200, {"art": "thinkkira-bruecke", "version": 1, "id": self.id, "name": "Home Assistant", "ort": "ha",
                         "modelle": sorted({g["modell"] for g in self.geraete.values()})}
        if methode == "POST" and was == "koppeln":
            try:
                return 200, {"token": await self._koppeln(str(body.get("code") or ""), str(body.get("name") or "")), "id": self.id}
            except PermissionError as err:
                return 403, {"fehler": str(err)}
        k = self._kunde(token)
        if not k:
            return 401, {"fehler": "Nicht gekoppelt"}
        if methode == "GET" and was == "geraete":
            return 200, {"geraete": [self.zeigen(g) for g in self.geraete.values()]}
        if methode == "GET" and was == "job" and len(teile) == 3:
            j = self.jobs.get(teile[2])
            return (200, {x: j[x] for x in ("fertig", "ok", "prozent", "meldung", "schritt")}) if j else (404, {"fehler": "Kein solcher Auftrag"})
        if methode != "POST" or was != "g" or len(teile) != 4:
            return 404, {"fehler": "Gibt es nicht"}
        g = self.geraete.get(teile[2])
        if not g:
            return 404, {"fehler": "Das Gerät steckt gerade nicht an der Brücke."}
        if teile[3] == "update":
            return 200, self.update(g)
        sitzung = re.sub(r"[^A-Za-z0-9]", "", str(body.get("sitzung") or ""))[:40]
        if teile[3] not in ("senden", "lesen", "zu") or not sitzung:
            return 404, {"fehler": "Gibt es nicht"}
        if g["update_modus"]:
            return 503, {"fehler": "Das Gerät steht im Update-Modus. Bitte die Firmware nochmal aufspielen."}
        return 200, await self._reden(g, f"{k['id']}:{g['id']}:{sitzung}", teile[3], body)

    async def _reden(self, g: dict, sid: str, was: str, body: dict) -> dict:
        """Rahmen durchreichen. Wurde die USB-Verbindung inzwischen neu aufgebaut (Update, Kabel), kennt das Gerät diese
        Sitzung nicht mehr: ConnectionResetError, das Programm verbindet sich dann neu."""
        a = {"verbindung": "usb", "port": g["port"], "kunde": sid}
        if was == "zu":
            self._sitz.pop(sid, None)
            await self.bridge._a_tk_raw({**a, "zu": True})  # noqa: SLF001
            return {"frames_b64": []}
        alt = self._sitz.get(sid)
        _key, ln = await self.bridge._link(a)  # noqa: SLF001
        if alt and (alt[0] is not ln or sid not in ln.kunden):
            self._sitz.pop(sid, None)
            raise ConnectionResetError("Verbindung neu aufbauen")
        ich = ln.kunde(sid)
        jetzt = time.monotonic()
        self._sitz[sid] = (ln, jetzt)
        for x in [x for x, v in self._sitz.items() if jetzt - v[1] > 120]:
            self._sitz.pop(x)
        if was == "senden":
            for b64 in [str(x) for x in (body.get("rahmen") or [])][:50]:
                b = base64.b64decode(b64)
                if len(b) <= 512:
                    await ln.send(b)
            return {"frames_b64": []}
        if not ich["q"]:
            ich["ev"].clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(ich["ev"].wait(), 2.5)
        out = []
        while len(out) < 400:
            while ich["q"] and len(out) < 400:
                out.append(ich["q"].popleft())
            if not out:
                break
            ich["ev"].clear()
            try:  # kurz sammeln, dann gehen viele Pakete in einer Antwort
                await asyncio.wait_for(ich["ev"].wait(), 0.12)
            except TimeoutError:
                break
        if ln.dead and not out:
            self._sitz.pop(sid, None)
            raise ConnectionResetError("Verbindung zum Gerät verloren")
        ln.t = ich["t"] = time.monotonic()
        return {"rahmen": [base64.b64encode(b).decode() for b in out]}
