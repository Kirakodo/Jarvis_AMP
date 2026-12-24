"""ThinkKira-Brücke in Home Assistant (custom_components/jarvis/thinkkira.py): GAT am USB erkennen, koppeln, zwei Programme und
Jarvis gleichzeitig am selben Anschluss, Kabel ab, Firmware per Kabel, abgebrochenes Update nachholen.

Das GAT ist eine Attrappe an einem echten seriellen Anschluss (Pseudo-Terminal, nur Linux wie Home Assistant): mit 1200 Baud
geht sie in den Update-Modus und prüft dort jedes Paket. Aufruf: python tests/ha_thinkkira_test.py
"""
import asyncio
import base64
import io
import json
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
import types
import zipfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
if os.name == "nt":
    print("ALLES OK (Home Assistant läuft nur unter Linux)")
    raise SystemExit
import pty  # noqa: E402
import termios  # noqa: E402
import tty  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="ha-tk-"))
(tmp / "jv").mkdir()
shutil.copytree(ROOT / "custom_components" / "jarvis", tmp / "jv" / "jarvis")
(tmp / "jv" / "jarvis" / "__init__.py").write_text("", encoding="utf-8")  # nur die Brücke, nicht die ganze Integration
(tmp / "jv" / "jarvis" / "systemwerte.py").write_text("", encoding="utf-8")
sys.path.insert(0, str(tmp / "jv"))

import aiohttp  # noqa: E402

gespeichert: dict = {}
firmware = {"zip": b"", "url": ""}


class Store:
    def __init__(self, _hass, _v, key, **_k):
        self.key = key

    async def async_load(self):
        return json.loads(gespeichert[self.key]) if self.key in gespeichert else None

    async def async_save(self, d):
        gespeichert[self.key] = json.dumps(d)

    def async_delay_save(self, f, _s):
        gespeichert[self.key] = json.dumps(f())


class Antwort:
    status = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    async def read(self):
        return firmware["zip"]


class Netz:
    def get(self, url, **_k):
        firmware["url"] = url
        return Antwort()


for n in ("homeassistant", "homeassistant.core", "homeassistant.helpers", "homeassistant.helpers.storage", "homeassistant.helpers.aiohttp_client"):
    sys.modules[n] = types.ModuleType(n)
sys.modules["homeassistant.core"].HomeAssistant = object
sys.modules["homeassistant.helpers.storage"].Store = Store
sys.modules["homeassistant.helpers.aiohttp_client"].async_get_clientsession = lambda _h: Netz()

from jarvis import bruecke, nrf_dfu, thinkkira  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg, flush=True)
    if not ok:
        fehler.append(msg)


class Hass:
    def async_add_executor_job(self, f, *a):
        return asyncio.get_running_loop().run_in_executor(None, f, *a)

    def async_create_background_task(self, c, _name):
        return asyncio.get_running_loop().create_task(c)


def feld(n, w):
    if isinstance(w, int):
        return thinkkira._varint(n << 3) + thinkkira._varint(w)
    return thinkkira._varint(n << 3 | 2) + thinkkira._varint(len(w)) + w


CHIP, NUM = bytes(range(16)), 0x1234ABCD


class Gat:
    """Nachgebautes GAT: Meshtastic am seriellen Anschluss, Update-Modus nach 1200 Baud."""

    def __init__(self):
        self.version, self.boot, self.da, self.ablehnen, self.stumm_ab = "0.9.17", False, True, False, 0
        self.empfangen, self.befehle, self.link = b"", [], tmp / "ttyX"
        self.neu()

    def neu(self):
        self.m, s = pty.openpty()
        tty.setraw(self.m)
        tty.setraw(s)
        self.name = os.ttyname(s)
        self.s = s  # offen halten, sonst liest der Master EIO, solange niemand verbunden ist
        a = termios.tcgetattr(s)
        a[4] = a[5] = termios.B9600
        termios.tcsetattr(s, termios.TCSANOW, a)
        threading.Thread(target=self.boot_lauf if self.boot else self.mesh_lauf, args=(self.m, s), daemon=True).start()

    def neustart(self, boot):
        self.da = False
        alt = self.m, self.s
        time.sleep(0.4)
        self.boot = boot
        self.neu()
        self.da = True
        for f in alt:
            os.close(f)

    def ports(self):
        return [{"port": self.name, "beschreibung": "GAT", "hersteller": "", "vid": "239a", "pid": "0029" if self.boot else "8029", "seriennr": "ABC123"}] if self.da else []

    def raus(self, b):
        os.write(self.m, bruecke.frame(b))

    def mesh_lauf(self, m, s):
        buf = bytearray()
        threading.Thread(target=self.tippen, args=(s,), daemon=True).start()
        while True:
            try:
                buf += os.read(m, 4096)
            except OSError:
                return
            for f in bruecke.frames_from(buf):
                x = thinkkira.felder(f)
                if 3 in x:
                    self.raus(feld(3, feld(1, NUM) + feld(12, CHIP)))
                    self.raus(feld(4, feld(1, 77) + feld(2, feld(2, b"Fremder") + feld(3, b"FRM"))))
                    self.raus(feld(4, feld(1, NUM) + feld(2, feld(2, "GAT Küche".encode()) + feld(3, b"GAT"))))
                    self.raus(feld(7, x[3][0]))
                elif 1 in x:
                    p = thinkkira.felder(x[1][0])
                    d = thinkkira.felder(p[4][0])
                    t = d[2][0].decode()
                    self.befehle.append((p.get(2), d[1][0], t))
                    a = f"m|gat|{self.version}|x" if t == "get" else "antwort " + t
                    self.raus(feld(2, feld(4, feld(1, 287) + feld(2, a.encode()))))

    def tippen(self, s):
        while True:
            try:
                if termios.tcgetattr(s)[4] == termios.B1200:
                    time.sleep(0.25)
                    return self.neustart(True)
            except (termios.error, OSError):
                return
            time.sleep(0.02)

    def boot_lauf(self, m, _s):
        buf, erwartet, bild, groesse, n = bytearray(), 1, b"", 0, 0
        while True:
            try:
                buf += os.read(m, 4096)
            except OSError:
                return
            while (a := buf.find(b"\xc0")) >= 0 and (e := buf.find(b"\xc0", a + 1)) >= 0:
                if e == a + 1:
                    del buf[:e]
                    continue
                p = bytes(buf[a + 1:e]).replace(b"\xdb\xdc", b"\xc0").replace(b"\xdb\xdd", b"\xdb")
                del buf[:e + 1]
                if nrf_dfu.crc16(p[:-2]) != int.from_bytes(p[-2:], "little") or sum(p[:4]) & 255:
                    self.befehle.append("CRC falsch")
                    continue
                n += 1
                if self.stumm_ab and n > self.stumm_ab:
                    continue
                seq, art, d = p[0] & 7, int.from_bytes(p[4:8], "little"), p[8:-2]
                neu = seq == erwartet
                if neu:
                    erwartet = (erwartet + 1) % 8
                    if art == 3:
                        groesse = int.from_bytes(d[12:16], "little")
                    elif art == 4:
                        bild += d
                if n != 6:  # eine Bestätigung geht verloren: gleiche Nummer kommt nochmal, darf nicht doppelt zählen
                    k = bytes([erwartet << 3, 0, 0])
                    os.write(m, b"\xc0" + (k + bytes([(~sum(k) + 1) & 255])).replace(b"\xdb", b"\xdb\xdd").replace(b"\xc0", b"\xdb\xdc") + b"\xc0")
                if neu and art == 5:
                    self.empfangen = bild if len(bild) == groesse else b""
                    if not self.ablehnen:
                        self.version = "0.9.18"
                    threading.Thread(target=self.neustart, args=(self.ablehnen,), daemon=True).start()
                    return


def paket(prog):
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("manifest.json", json.dumps({"manifest": {"application": {"bin_file": "a.bin", "dat_file": "a.dat", "init_packet_data": {"firmware_crc16": nrf_dfu.crc16(prog)}}}}))
        f.writestr("a.bin", prog)
        f.writestr("a.dat", b"\x52\0\xff\xff\xc0\xdb")
    return z.getvalue()


async def warten(f, sek=20):
    ende = time.monotonic() + sek
    while time.monotonic() < ende:
        if (w := f()):
            return w
        await asyncio.sleep(0.05)
    return None


async def main():
    echt = bruecke._UsbLink.open

    async def auf(self):  # Pseudo-Terminals heißen /dev/pts/N
        if not self.port.startswith("/dev/pts/"):
            return await echt(self)
        import re
        alt = re.match
        bruecke.re.match = lambda m, s, *a: True if s == self.port else alt(m, s, *a)
        try:
            return await echt(self)
        finally:
            bruecke.re.match = alt
    bruecke._UsbLink.open = auf

    gat = Gat()
    br = bruecke.JarvisBridge(Hass(), None, "homeassistant-test1234")

    async def liste(_a):
        return {"ports": gat.ports()}
    br._a_usb_list = liste
    br._nets = lambda: []
    thinkkira.PORT = int(os.environ.get("TK_PORT") or 18287)
    tk = br.thinkkira = thinkkira.ThinkKiraBruecke(br.hass, br)
    gemeldet = []
    tk.erkannt = lambda x: gemeldet.append(x["name"])
    tk.start()
    try:
        g = await warten(lambda: tk.geraete.get(CHIP.hex()))
        check(g and g["name"] == "GAT Küche" and g["version"] == "0.9.17" and g["modell"] == "gat", f"GAT erkannt: {g and g['name']} {g and g['version']}")
        check(not br._links and gemeldet == ["GAT Küche"], "Anschluss nach dem Erkennen wieder frei")
        check(all(b[0] == [NUM] and b[1] == 287 for b in gat.befehle), "Befehl geht ans Gerät selbst")

        async with aiohttp.ClientSession() as ses:
            async def ruf(pfad, daten=None, token=""):
                async with ses.request("GET" if daten is None else "POST", f"http://127.0.0.1:{thinkkira.PORT}/tk/{pfad}", json=daten,
                                       headers={"Authorization": f"Bearer {token}"} if token else {}) as r:
                    return r.status, await r.json()
            s, d = await ruf("info")
            check(s == 200 and d["art"] == "thinkkira-bruecke" and d["ort"] == "ha" and d["modelle"] == ["gat"], "Brücke antwortet")
            check((await ruf("geraete"))[0] == 401 and (await ruf("koppeln", {"code": "", "name": "x"}))[0] == 403, "ohne Kopplung kein Zugriff")
            tk.neuer_code()
            for _ in range(5):
                s, d = await ruf("koppeln", {"code": "falsch", "name": "x"})
            check(s == 403 and not tk.code(), "nach 5 falschen Codes gesperrt")
            tok = []
            for name in ("ThinkKira PC", "ThinkKira Android"):
                c = (await br._a_tk_bruecke({"aktion": "code"}))["code"]
                tok.append((await ruf("koppeln", {"code": c, "name": name}))[1]["token"])
                check((await ruf("koppeln", {"code": c, "name": "x"}))[0] == 403, f"{name} gekoppelt, Code nur einmal gültig")
            check(all(t not in json.dumps(gespeichert) for t in tok), "Schlüssel nicht im Klartext gespeichert")

            chip = CHIP.hex()

            async def lesen(i, s="s1", zeit=4):
                out, ende = b"", time.monotonic() + zeit
                while time.monotonic() < ende:
                    st, d = await ruf(f"g/{chip}/lesen", {"sitzung": s}, tok[i])
                    if st != 200:
                        return st, out
                    for r in d["rahmen"]:
                        out += base64.b64decode(r)
                    if out:
                        break
                return 200, out

            async def senden(i, text, s="s1"):
                return (await ruf(f"g/{chip}/senden", {"sitzung": s, "rahmen": [base64.b64encode(thinkkira.befehl(NUM, text)).decode()]}, tok[i]))[0]
            l1, l2 = asyncio.create_task(lesen(0)), asyncio.create_task(lesen(1))
            await asyncio.sleep(0.5)
            check(await senden(0, "hallo") == 200, "Senden")
            r1, r2 = await l1, await l2
            check(b"antwort hallo" in r1[1] and b"antwort hallo" in r2[1], "PC und Handy lesen gleichzeitig mit")
            j = await br._a_tk_raw({"verbindung": "usb", "port": gat.name, "senden_b64": [base64.b64encode(thinkkira.befehl(NUM, "jarvis")).decode()], "warten_ms": 2000})
            check(any(b"antwort jarvis" in base64.b64decode(f) for f in j["frames_b64"]) and len(br._links) == 1, "Jarvis gleichzeitig, eine gemeinsame USB-Verbindung")
            await br._a_tk_raw({"verbindung": "usb", "port": gat.name, "zu": True})
            check(b"antwort jarvis" in (await lesen(0))[1] and len(br._links) == 1, "Jarvis fertig, Programme bleiben verbunden")
            check((await ruf(f"g/{'0' * 32}/lesen", {"sitzung": "a"}, tok[0]))[0] == 404, "unbekanntes Gerät")

            # Kabel ab und wieder an
            await asyncio.to_thread(gat.neustart, False)
            st = 200
            for _ in range(10):
                if st == 200:
                    st, _x = await lesen(0, zeit=1)
            check(st in (404, 410), f"Kabel ab: Programm soll neu verbinden ({st})")
            await warten(lambda: (tk.geraete.get(chip) or {}).get("port") == gat.name)
            check(await senden(0, "wieder da", "s2") == 200, "nach dem Anstecken wieder da")

            # Update
            firmware["zip"] = paket(secrets.token_bytes(30_000) + b"\xc0\xdb" * 40)
            soll = nrf_dfu.paket_lesen(firmware["zip"])[0]

            async def job(i, d):
                a = []
                for _ in range(600):
                    x = (await ruf(f"job/{d['job']}", None, tok[i]))[1]
                    a.append(x)
                    if x["fertig"]:
                        break
                    await asyncio.sleep(0.1)
                return a
            s, d = await ruf(f"g/{chip}/update", {}, tok[0])
            d2 = (await ruf(f"g/{chip}/update", {}, tok[1]))[1]
            check(s == 200 and d["job"] == d2["job"], "Update nur einmal, auch wenn PC und Handy tippen")
            await asyncio.sleep(0.5)
            try:
                await br._a_tk_raw({"verbindung": "usb", "port": gat.name})
                check(False, "Anschluss beim Update gesperrt")
            except bruecke.BridgeError as err:
                check(True, f"Anschluss beim Update gesperrt ({err})")
            v = await job(0, d)
            check(v[-1]["ok"] and gat.empfangen == soll, f"Firmware vollständig angekommen: {v[-1]['meldung']}")
            check(firmware["url"].endswith("/latest/download/thinkkira-gat-ota.zip"), "neueste Version von GitHub")
            pr = [x["prozent"] for x in v]
            check(pr == sorted(pr) and len(set(pr)) > 5 and "CRC falsch" not in gat.befehle, "Fortschritt läuft, alle Prüfsummen richtig")
            check((await ruf("geraete", None, tok[0]))[1]["geraete"][0]["version"] == "0.9.18" and not br.belegt, "neue Version, Anschluss frei")

            # beschädigter Download fasst das Gerät nicht an
            gut = firmware["zip"]
            firmware["zip"] = gut[:5000] + b"xxxx" + gut[5004:]
            v = await job(0, await br._a_tk_bruecke({"aktion": "update", "port": gat.name, "chip_id": chip, "tag": "v0.9.18"}))
            check(not v[-1]["ok"] and "beschädigt" in v[-1]["meldung"] and not gat.boot and "/download/v0.9.18/" in firmware["url"], "beschädigte Datei: nichts geschrieben")
            try:
                await br._a_tk_bruecke({"aktion": "update", "port": gat.name, "chip_id": "ff" * 16})
                check(False, "falsches Gerät")
            except bruecke.BridgeError as err:
                check("nichts geschrieben" in str(err), "anderes Gerät am Anschluss: nichts geschrieben")

            # Abbruch mitten drin, danach nochmal
            firmware["zip"], gat.stumm_ab, gat.version = gut, 20, "0.9.17"
            v = await job(0, (await ruf(f"g/{chip}/update", {}, tok[0]))[1])
            check(not v[-1]["ok"] and gat.boot and "bestätigt" in v[-1]["meldung"], f"Abbruch gemeldet: {v[-1]['meldung']}")
            g = await warten(lambda: (tk.geraete.get(chip) or {}).get("update_modus") and tk.geraete[chip])
            check(bool(g) and g["name"] == "GAT Küche", "Gerät im Update-Modus bleibt sichtbar")
            check((await ruf(f"g/{chip}/lesen", {"sitzung": "s3"}, tok[0]))[0] == 503, "im Update-Modus keine Einstellungen")
            gat.stumm_ab = 0
            await asyncio.to_thread(gat.neustart, True)  # nach dem Abbruch fängt der Bootloader neu an
            await warten(lambda: (tk.geraete.get(chip) or {}).get("port") == gat.name)
            v = await job(0, (await ruf(f"g/{chip}/update", {}, tok[0]))[1])
            check(v[-1]["ok"] and gat.version == "0.9.18" and not gat.boot, "nochmal gestartet: klappt")

            await tk.loesen([tk.kunden()[1]["id"]])
            check((await ruf("geraete", None, tok[1]))[0] == 401 and (await ruf("geraete", None, tok[0]))[0] == 200, "Programm entfernen")
    finally:
        await br.stop()
    check(not br._links, "sauber beendet")
    tk2 = thinkkira.ThinkKiraBruecke(br.hass, br)
    tk2._daten.update(await tk2._store.async_load())
    check(len(tk2.kunden()) == 1, "Kopplung bleibt nach Neustart")
    await uebergabe(br.hass)


class Fremd:
    """Übergabe der ThinkKira-Integration (hass.data["thinkkira_bruecke"])"""
    schnittstelle = 1

    def __init__(self):
        self.rufe = []

    def geraete(self):
        return [{"id": "ab" * 16, "modell": "sx", "name": "SX", "version": "0.8.14", "adresse": "192.168.1.9", "port": "", "weg": "wlan"}]

    def kennt(self, a):
        return a.get("adresse") == "192.168.1.9" or a.get("port") == "/dev/gat"

    async def tk_raw(self, a):
        self.rufe.append(a)
        return {"frames_b64": ["QUJD"]}

    async def auftrag(self, a):
        self.rufe.append(a)
        if a["aktion"] == "job":
            return {"fertig": True, "ok": False, "meldung": "Akku leer"}
        return {"job": "j1"} if a["aktion"] == "update" else {"geraete": []}


async def uebergabe(hass) -> None:
    """Die ThinkKira-Integration übernimmt M5, SX und GAT, Jarvis reicht nur noch weiter, alles andere bleibt direkt."""
    br = bruecke.JarvisBridge(hass, None, "ha-uebergabe")
    br.thinkkira_neu = lambda: thinkkira.ThinkKiraBruecke(hass, br)
    br.thinkkira, b = br.thinkkira_neu(), Fremd()
    br.belegt.add("usb:x")
    try:
        await br.thinkkira_abgeben(b)
        check(False, "während eines Updates keine Übergabe")
    except bruecke.BridgeError:
        check(not br.thinkkira_fremd, "während eines Updates keine Übergabe")
    br.belegt.clear()
    await br.thinkkira_abgeben(b)
    r = [await br._a_tk_raw({"verbindung": "usb", "port": "/dev/gat", "senden_b64": ["AA=="], "kunde": "x"}),
         await br._a_lan_radio({"base": "http://192.168.1.9/api/v1", "put_b64": ["AA=="], "drain_s": 3})]
    check(r == [{"frames_b64": ["QUJD"]}, {"frames": ["QUJD"]}] and b.rufe[0]["kunde"] == "x" and b.rufe[1]["adresse"] == "192.168.1.9",
          "GAT am USB und SX im WLAN laufen über die ThinkKira-Integration")
    try:
        await br._a_lan_upload({"quelle": "https://github.com/Kirakodo/ThinkKiraSX/releases/download/v0.8.15/thinkkira-sx.bin", "ziel": "http://192.168.1.9/update"})
        check(False, "Update über die ThinkKira-Integration")
    except bruecke.BridgeError as err:
        check(str(err) == "Akku leer" and any(a.get("tag") == "v0.8.15" for a in b.rufe), "Update über die ThinkKira-Integration, Fehler kommt an")
    n, direkt = len(b.rufe), []

    async def http(url, *_a, **_k):
        direkt.append(url)
        return {"status": 200, "body_b64": ""}
    br._http = http
    await br._a_lan_radio({"base": "http://192.168.1.50/api/v1", "put_b64": ["AA=="], "drain_s": 1})
    check(len(b.rufe) == n and direkt, "andere Geräte weiter direkt über Jarvis")
    await br.thinkkira_uebernehmen()
    eigen = br.thinkkira
    await br.thinkkira_uebernehmen()
    check(not br.thinkkira_fremd and br.thinkkira is eigen, "ThinkKira-Integration weg: Jarvis übernimmt wieder, nur einmal")
    await br.stop()


asyncio.run(asyncio.wait_for(main(), 200))
check(thinkkira.ble_adresse("001122334455667782874862bbdf0000") == "DF:BB:62:48:87:82" and not thinkkira.ble_adresse(""),
      "Bluetooth-Adresse aus der Chip-Nummer: ein GAT am USB steht nicht noch einmal unter Entdeckt")
print("ALLES OK" if not fehler else f"{len(fehler)} FEHLER: " + "; ".join(fehler))
sys.stdout.flush()
os._exit(1 if fehler else 0)
