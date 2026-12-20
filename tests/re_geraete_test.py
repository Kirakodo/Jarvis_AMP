"""RE-Labor: Geräte anschließen und zerlegen. Suche über PC + Jarvis-Knoten (nachgebaute Brücken), automatische Erkennung
(VID:PID, UF2-Laufwerk, adb, HID-Klasse), Auswahl bei unbekannten Geräten (gemerkt je Modell), Rückfrage „eigenes Gerät“,
Zerlegen im Hintergrund: Bericht (HID, USB-Beschreibung), Abzug (UF2 -> Cortex-M mit Disassembler), Mitschnitt (UART mit
ESP-Bootmeldungen + Feldkarte), Übertragung in Stücken, Untersuchung nach der Methode, Sprache, PC-Seite (Pfade gesperrt).
Aufruf: python tests/re_geraete_test.py (kein Netz, keine echte Hardware nötig).
"""
import asyncio
import base64
import json
import os
import shutil
import struct
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-reg-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

try:
    import capstone  # noqa: F401
    CAP = True
except ImportError:
    CAP = False
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


# ---------- Testdaten ----------
MAUS_HID = bytes.fromhex("05010902a1010901a10005091901290315002501950375018102950175058103"
                         "050109300931158125 7f750895028106c0c0".replace(" ", ""))
USB_DESC = bytes.fromhex("1201000200000040c41060ea000101020301"
                         + "090220000101008032" + "09040000020a000002" + "07058102400000" + "07050102400000")


def pico_firmware() -> bytes:
    """RP2040-artig: 256 Byte boot2, Vektortabelle bei 0x100, Reset -> 0x10000200 (movs r0,#1; bx lr)."""
    img = bytearray(b"\x00" * 0x400)
    struct.pack_into("<II", img, 0x100, 0x20042000, 0x10000201)
    img[0x200:0x204] = bytes([0x01, 0x20, 0x70, 0x47])
    img[0x300:0x320] = b"Hallo von Pico, Version 1.2.3\x00\x00\x00"
    return bytes(img)


def to_uf2(data: bytes, base: int, fam: int) -> bytes:
    out, n = bytearray(), (len(data) + 255) // 256
    for i in range(n):
        chunk = data[i * 256:(i + 1) * 256]
        blk = struct.pack("<8I", 0x0A324655, 0x9E5D5157, 0x2000, base + i * 256, 256, i, n, fam) + chunk.ljust(476, b"\x00") + struct.pack("<I", 0x0AB16F30)
        out += blk
    return bytes(out)


def uart_mitschnitt() -> bytes:
    msgs = [[0, "ba", 0.01, base64.b64encode(b"ets Jun  8 2016 00:22:57\r\n").decode()],
            [0, "ba", 0.02, base64.b64encode(b"rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)\r\n").decode()],
            [0, "ba", 0.05, base64.b64encode(b"I (29) boot: ESP-IDF v5.1.2 2nd stage bootloader\r\n").decode()]]
    for i in range(12):  # Binärrahmen: AA, Länge, Zähler, Typ, Wert, Summe
        body = bytes([0xAA, 6, i, 2 if i % 2 else 1, i * 3 & 0xFF])
        msgs.append([0, "ba", 1 + i * 0.1, base64.b64encode(body + bytes([sum(body) & 0xFF])).decode()])
    return json.dumps({"jarvis_mitschnitt": 1, "art": "seriell", "quelle": "UART COM7, 115200 Baud", "geraet": "Lampe",
                       "kanaele": [{"name": "UART", "a": "PC", "b": "Lampe"}], "nachrichten": msgs}).encode()


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    return {"text": "Auswertung mit Beleg (Test).", "source": "test"}


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._as_init()
    h._thoughts_init()
    h.ai_chat = fake_ai
    tr = httpx.ASGITransport(app=h.app)
    c = httpx.AsyncClient(transport=tr, base_url="http://test")
    now = time.time()
    h._devices.clear()
    h._devices.update({"pc-sven": {"seen": now, "mode": "pc", "name": "Surface", "art": ""},
                       "knoten-a1b2c3d4e5f6": {"seen": now, "mode": "pc", "name": "Keller-Pi", "art": "knoten"}})

    # ---- Erkennen (rein) ----
    e = h.reg_erkennen({"vid": "303A", "pid": "1001"})
    check(e["typ"] == "esp32" and e["sicher"] == "sicher", f"Espressif direkt: {e}")
    e = h.reg_erkennen({"vid": "1A86", "pid": "7523", "name": "USB-SERIAL CH340"})
    check(e["typ"] == "seriell" and e["sicher"] == "vermutet", f"CH340 nur vermutet: {e}")
    e = h.reg_erkennen({"vid": "10C4", "pid": "EA60", "name": "Heltec WiFi LoRa 32 (CP2102)"})
    check(e["typ"] == "esp32", f"CP2102 mit Heltec im Namen = ESP32: {e}")
    e = h.reg_erkennen({"vid": "DEAD", "pid": "BEEF", "klassen": ["FF"]})
    check(e["typ"] == "usb" and e["sicher"] == "unbekannt", f"Unbekanntes Gerät: {e}")
    e = h.reg_erkennen({"vid": "1234", "pid": "0001", "klassen": ["03"]})
    check(e["typ"] == "hid", f"HID an der Klasse: {e}")
    e = h.reg_erkennen({"weg": "speicher", "uf2": "UF2 Bootloader v3.0\nModel: Raspberry Pi RP2"})
    check(e["typ"] == "rp2040" and e["sicher"] == "sicher", f"RP2 UF2-Laufwerk: {e}")
    e = h.reg_erkennen({"weg": "adb", "adb": "R58N", "adb_zustand": "unauthorized"})
    check(e["typ"] == "android" and "Zulassen" in e["grund"], f"adb unautorisiert: {e}")

    # ---- Suchen über PC + Knoten ----
    calls = []
    pc_scan = {"os": "windows", "usb": [
        {"vid": "1A86", "pid": "7523", "name": "USB-SERIAL CH340", "seriennr": "", "bus": "1A86:7523", "klassen": ["02"], "ports": ["COM7"], "block": []},
        {"vid": "DEAD", "pid": "BEEF", "name": "Geheimnisbox", "bus": "DEAD:BEEF", "klassen": ["FF"], "ports": [], "block": []},
        {"vid": "04E8", "pid": "6860", "name": "Galaxy", "seriennr": "R58N", "bus": "04E8:6860", "klassen": ["FF", "06"], "ports": [], "block": []}],
        "seriell": [], "laufwerke": [{"pfad": "E:\\", "name": "RPI-RP2", "uf2": "UF2 Bootloader v3.0\nModel: Raspberry Pi RP2\n", "groesse": 134217728}],
        "adb": [{"seriennr": "R58N", "zustand": "device", "modell": "Galaxy S21"}], "fastboot": [], "werkzeuge": {"adb": True}}
    kn_scan = {"os": "linux", "usb": [{"vid": "046D", "pid": "C077", "name": "USB Optical Mouse", "hersteller": "Logitech", "bus": "1-1.2",
                                       "klassen": ["03"], "ports": [], "block": [], "deskriptor": True}], "seriell": [], "laufwerke": [], "adb": []}
    files = {"pico.uf2": to_uf2(pico_firmware(), 0x10000000, 0xE48BFF56), "lampe.jmit": uart_mitschnitt()}
    jobs = {}

    async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
        calls.append((target, action, dict(args)))
        if action == "reg_scan":
            return kn_scan if target.startswith("knoten-") else pc_scan
        if action == "reg_lesen":
            a = args["aktion"]
            if a == "hid_beschreibung":
                return {"bericht": {"hid": [{"schnittstelle": "1-1.2:1.0", "roh": MAUS_HID.hex()}]}}
            if a == "usb_deskriptor":
                return {"bericht": {"roh": USB_DESC.hex(), "sysfs": {"product": "Geheimnisbox"}, "treiber": ["usbfs"]}}
            if a == "uf2_lesen":
                jobs["j1"] = "pico.uf2"
                return {"job": "j1"}
            if a == "seriell_mitschnitt":
                jobs["j2"] = "lampe.jmit"
                return {"job": "j2"}
            return {"fehler": "nicht nachgebaut"}
        if action == "esp_job":
            return {"fertig": True, "ok": True, "prozent": 100, "log": "fertig\n", "datei": jobs.get(args["job"], "")}
        if action == "reg_datei":
            raw = files[args["datei"]]
            o, n = int(args["offset"]), int(args["n"])
            return {"name": args["datei"], "groesse": len(raw), "offset": o, "b64": base64.b64encode(raw[o:o + n]).decode()}
        return {"fehler": "?"}
    h.pc_call = fake_pc_call
    h._REG_CHUNK = 700  # mehrere Stücke übertragen

    r = (await c.get("/j/re-geraete?suchen=1")).json()
    gs = {g["name"]: g for g in r["geraete"]}
    check({q["name"] for q in r["quellen"]} >= {"Keller-Pi"} and len(r["quellen"]) == 2, f"PC + Knoten gefragt: {r['quellen']}")
    check(gs["USB-SERIAL CH340"]["typ"] == "seriell" and "esp32" in gs["USB-SERIAL CH340"]["vorschlaege"], f"CH340 mit Vorschlägen: {gs['USB-SERIAL CH340'].get('vorschlaege')}")
    check(gs["USB-SERIAL CH340"]["port"] == "COM7", "COM-Port zugeordnet")
    check(gs["Galaxy S21"]["typ"] == "android" and gs["Galaxy S21"].get("adb") == "R58N", "Android: USB + adb zusammengeführt")
    check(gs["Geheimnisbox"]["sicher"] == "unbekannt", "Unbekannt -> Auswahl nötig")
    rp = next(g for g in r["geraete"] if g.get("laufwerk"))
    check(rp["typ"] == "rp2040" and rp["aktionen"][0]["id"] == "uf2_lesen", f"RP2-Laufwerk -> UF2 lesen: {rp['typ']}")
    maus = gs["USB Optical Mouse"]
    check(maus["typ"] == "hid" and maus["quelle"] == "knoten-a1b2c3d4e5f6" and maus["quelle_name"] == "Keller-Pi", f"Maus am Knoten: {maus['typ']} {maus['quelle_name']}")
    ids1 = {g["id"] for g in r["geraete"]}
    r = (await c.get("/j/re-geraete?suchen=1")).json()
    check({g["id"] for g in r["geraete"]} == ids1 and not r["neu"], "Ids bleiben gleich, nichts neu")
    kn_scan["usb"].append({"vid": "303A", "pid": "1001", "name": "ESP32-S3", "bus": "1-1.3", "klassen": ["02"], "ports": ["/dev/ttyACM0"], "block": []})
    r = (await c.get("/j/re-geraete?suchen=1")).json()
    neu = [g for g in r["geraete"] if g.get("neu")]
    check(len(neu) == 1 and neu[0]["typ"] == "esp32" and neu[0]["aktionen"][0]["id"] == "esp_flash", f"Neu eingestecktes Gerät erkannt: {[g['name'] for g in neu]}")

    # ---- Auswahl: Typ von Hand, gemerkt je Modell + im Gehirn ----
    g = gs["USB-SERIAL CH340"]
    r = (await c.post("/j/re-geraete", json={"aktion": "typ", "id": g["id"], "typ": "esp32"})).json()
    check(r.get("ok") and r["geraet"]["typ"] == "esp32" and r["geraet"]["sicher"] == "gewählt", f"Typ gewählt: {r.get('meldung')}")
    r = (await c.get("/j/re-geraete?suchen=1")).json()
    check(next(x for x in r["geraete"] if x["id"] == g["id"])["typ"] == "esp32", "Wahl bleibt nach neuer Suche")
    check(bool(h._q("SELECT id FROM facts WHERE ref=?", ("reg:typ:1A86:7523",))), "Wahl im Gehirn")
    r = (await c.post("/j/re-geraete", json={"aktion": "typ", "id": g["id"], "typ": "toaster"})).json()
    check("Typ unbekannt" in r.get("fehler", ""), "Falscher Typ abgelehnt")

    # ---- Zerlegen: Rückfrage eigenes Gerät, dann Bericht ----
    r = (await c.post("/j/re-geraete", json={"aktion": "zerlegen", "id": maus["id"]})).json()
    check("eigenes Gerät" in r.get("fehler", ""), f"Rückfrage eigenes Gerät: {r.get('fehler', '')[:80]}")
    r = (await c.post("/j/re-geraete", json={"aktion": "zerlegen", "id": maus["id"], "schritt": "esp_flash", "erlaubt": True})).json()
    check("passt nicht" in r.get("fehler", ""), "Schritt muss zum Typ passen")
    r = (await c.post("/j/re-geraete", json={"aktion": "zerlegen", "id": maus["id"], "erlaubt": True, "params": {"ziel": "Crack für Anti-Cheat"}})).json()
    check("helfe ich nicht" in r.get("fehler", ""), "Verbotenes Ziel abgelehnt")

    async def warte(aid, t=30):
        t0 = time.time()
        while time.time() - t0 < t:
            j = next((x for x in (await c.get("/j/re-geraete")).json()["auftraege"] if x["id"] == aid), {})
            if j.get("status") and j["status"] != "läuft":
                return j
            await asyncio.sleep(0.2)
        return {}

    r = (await c.post("/j/re-geraete", json={"aktion": "zerlegen", "id": maus["id"], "erlaubt": True})).json()
    check(r.get("ok") and r.get("auftrag"), f"Zerlegen gestartet: {r.get('meldung') or r}")
    j = await warte(r["auftrag"])
    check(j.get("status") == "fertig" and j.get("re_id"), f"HID fertig: {j.get('status')} {j.get('meldung')}")
    check("Auswertung" in (j.get("antwort") or ""), "danach nach der Methode untersucht")
    b = (await c.get(f"/j/re/{j['re_id']}")).json()
    check(b["art"] == "geraet" and b["bereich"] == "geraet", f"Geräte-Bericht: {b['art']}")
    check(any("Input-Report" in x and "3 Byte" in x and "X" in x for x in b["befunde"]), f"HID: Maus-Report 3 Byte mit X/Y: {b['befunde']}")
    check(any("Usage Page (Generic Desktop)" in z[0] for t in b["tabellen"] for z in t["zeilen"]), "HID-Zeilen lesbar")
    check(b["meta"].get("geraet", {}).get("aktion") == "hid_beschreibung", "Datei kennt ihr Gerät")
    r = (await c.post("/j/re-geraete", json={"aktion": "zerlegen", "id": maus["id"], "schritt": "usb_deskriptor", "untersuchen": False})).json()
    check(r.get("ok"), "Erlaubnis gemerkt (keine zweite Rückfrage)")
    await warte(r["auftrag"])

    box = gs["Geheimnisbox"]
    r = (await c.post("/j/re-geraete", json={"aktion": "zerlegen", "id": box["id"], "erlaubt": True, "untersuchen": False})).json()
    j = await warte(r["auftrag"])
    b = (await c.get(f"/j/re/{j['re_id']}")).json()
    itf = next(t for t in b["tabellen"] if t["id"] == "schnittstellen")
    check(itf["zeilen"] and "CDC-Daten" in itf["zeilen"][0][2] and "Bulk" in itf["zeilen"][0][4], f"USB-Beschreibung zerlegt: {itf['zeilen']}")
    check(any("Version" in k or "USB-Version" == k for k, _v in b["fakten"]), "USB-Version im Steckbrief")

    # ---- Abzug: UF2 vom Laufwerk -> entpackt -> Cortex-M + Disassembler, Übertragung in Stücken ----
    calls.clear()
    r = (await c.post("/j/re-geraete", json={"aktion": "zerlegen", "id": rp["id"], "erlaubt": True})).json()
    j = await warte(r["auftrag"])
    check(j.get("status") == "fertig", f"UF2 fertig: {j.get('meldung')}")
    n_st = sum(1 for x in calls if x[1] == "reg_datei")
    check(n_st >= 2 and all(x[0] == "pc-sven" for x in calls if x[1] in ("reg_lesen", "reg_datei")), f"in {n_st} Stücken vom PC geholt")
    b = (await c.get(f"/j/re/{j['re_id']}")).json()
    check(b["art"] == "cortexm" and b["meta"]["datei"].endswith(".bin") and "RP2040" in b["meta"]["quelle"], f"UF2 entpackt, Cortex-M: {b['art']} {b['meta']['quelle'][-60:]}")
    check(any(k == "Reset-Vektor (Einstieg)" and v == "0x10000200" for k, v in b["fakten"]), "Einstieg aus der Vektortabelle")
    check(any("Hallo von Pico" in s["t"] for s in b["strings"]), "Strings aus der Firmware")
    if CAP:
        r = (await c.post("/j/re", json={"aktion": "code", "id": j["re_id"], "ziel": "einstieg"})).json()
        txt = " ".join(f"{z.get('m', '')} {z.get('o', '')}" for z in r.get("zeilen", []))
        check("movs" in txt and "bx" in txt, f"Thumb-Code am Reset: {txt[:80]}")

    # ---- Mitschnitt: UART mit Bootmeldungen + Binärprotokoll ----
    esp = next(x for x in (await c.get("/j/re-geraete")).json()["geraete"] if x["id"] == g["id"])
    r = (await c.post("/j/re-geraete", json={"aktion": "zerlegen", "id": esp["id"], "schritt": "seriell_mitschnitt", "erlaubt": True,
                                              "params": {"baud": "115200", "sekunden": "5", "neustart": "ja"}})).json()
    j = await warte(r["auftrag"])
    lesen = next(x for x in calls if x[1] == "reg_lesen" and x[2]["aktion"] == "seriell_mitschnitt")
    check(lesen[2]["port"] == "COM7" and lesen[2]["baud"] == "115200" and lesen[2]["neustart"] == "ja", f"Port + Parameter an den PC: {lesen[2]}")
    b = (await c.get(f"/j/re/{j['re_id']}")).json()
    check(b["art"] == "mitschnitt" and b["bereich"] == "netzwerk" and b["netz"], f"Mitschnitt: {b['art']}")
    check(any("ESP32-Bootmeldungen" in x for x in b["befunde"]) and any("ESP-IDF v5.1.2" in x for x in b["befunde"]), f"Bootmeldungen erkannt: {b['befunde']}")
    r = (await c.post("/j/re", json={"aktion": "protokoll", "id": j["re_id"], "nr": 1, "richtung": "ba"})).json()
    arten = {f["off"]: f["art"] for f in r.get("felder", [])}
    check(arten.get(0) == "konstant" and arten.get(2) == "zähler", f"Feldkarte aus dem UART-Mitschnitt: {arten}")

    # ---- Netz/Bluetooth von Hand ----
    r = (await c.post("/j/re-geraete", json={"aktion": "netz", "adresse": "8.8.8.8"})).json()
    check("Heimnetz" in r.get("fehler", ""), "Fremde Adresse abgelehnt")
    r = (await c.post("/j/re-geraete", json={"aktion": "netz", "adresse": "192.168.1.77", "name": "Steckdose"})).json()
    check(r.get("ok") and r["geraet"]["typ"] == "netz" and r["geraet"]["aktionen"][0]["id"] == "netz_scan", "WLAN-Gerät dazu")
    doc = h.reg_bericht(r["geraet"], "netz_scan", {"adresse": "192.168.1.77", "mac": "AA:BB:CC:00:11:22", "offen": [{"port": 80, "banner": ""}, {"port": 23, "banner": "login:"}],
                                                   "web": [{"port": 80, "status": 200, "server": "Tasmota", "titel": "Steckdose"}], "firmware": {"typ": "tasmota", "name": "Steckdose"}})
    check(any("Telnet" in x for x in doc["befunde"]) and any(t["id"] == "web" for t in doc["tabellen"]), "Netz-Bericht: Telnet-Hinweis + Web-Tabelle")
    r = (await c.post("/j/re-geraete", json={"aktion": "bt", "adresse": "AA:BB:CC:DD:EE:FF", "name": "Pulsuhr"})).json()
    check(r.get("ok") and r["geraet"]["aktionen"][0]["id"] == "bt_gatt", "Bluetooth-Gerät dazu")
    doc = h.reg_bericht(r["geraet"], "bt_gatt", {"adresse": "AA:BB:CC:DD:EE:FF", "gatt": [
        {"dienst": "0000180a-0000-1000-8000-00805f9b34fb", "dienst_name": "Device Information", "merkmal": "00002a29-0000-1000-8000-00805f9b34fb", "name": "", "eigenschaften": ["read"], "wert": b"Acme".hex()},
        {"dienst": "6e400001-b5a3-f393-e0a9-e50e24dcca9e", "dienst_name": "", "merkmal": "6e400002-b5a3-f393-e0a9-e50e24dcca9e", "name": "", "eigenschaften": ["write"], "wert": ""}]})
    check(["Hersteller", "Acme"] in doc["fakten"] and any("Beschreibbare" in x for x in doc["befunde"]), f"GATT-Bericht: {doc['fakten'][-2:]}")

    # ---- Werkzeuge + Sprache ----
    ctx = {"dev": "handy1", "origin": "test"}
    for k in ("pc-sven", "knoten-a1b2c3d4e5f6"):  # PC gilt nur 20 s als online; langsame Windows-Läufe brauchen bis hier länger
        h._devices[k]["seen"] = time.time()
    res = await h.tool_run("re_geraete", {}, ctx)
    check("Geheimnisbox" in res.get("meldung", "") and "Typ wählen" in res.get("meldung", ""), f"Werkzeug re_geraete: {res.get('meldung') or res.get('fehler') or res}"[:300])
    res = await h.tool_run("re_geraet_zerlegen", {"geraet": "ESP32-S3"}, ctx)
    check("eigenes Gerät" in res.get("fehler", ""), "Werkzeug fragt nach eigenem Gerät")
    res = await h.tool_run("re_geraet_status", {}, ctx)
    check("USB Optical Mouse" in res.get("meldung", ""), f"Werkzeug Status: {res.get('meldung', '')[:120]}")
    r = await h.re_nl("Welche Geräte sind gerade angeschlossen?", "handy1")
    check(r and r["tool"][0] == "re_geraete", f"Sprache: Liste {r}")
    r = await h.re_nl("Zerlege das angeschlossene Gerät", "handy1")
    check(r and r["tool"][0] == "re_geraet_zerlegen" and r["tool"][1]["geraet"] == "", f"Sprache: zerlegen {r}")
    r = await h.re_nl("Ja, ist meins", "handy1")
    check(r and r["tool"][1].get("eigenes_geraet") == "ja", f"Sprache: Bestätigung {r}")
    r = await h.re_nl("Zerlege das ESP32-S3: welche Firmware läuft da", "handy1")
    check(r and r["tool"][1]["geraet"] == "ESP32-S3" and r["tool"][1]["ziel"].startswith("welche Firmware"), f"Sprache: mit Ziel {r}")
    r = await h.re_nl("Wie geht Reverse Engineering bei Firmware?", "handy1")
    check(r and r["tool"][0] == "re_methode", "Alte RE-Sprache geht weiter")
    check("geraet" in h.RE_METHODE and len(h.RE_METHODE["geraet"]) >= 5, "Methode für Geräte")

    # ---- Upload einer UF2 direkt ----
    r = (await c.post("/j/re/upload", files={"file": ("pico.uf2", files["pico.uf2"], "application/octet-stream")})).json()
    check(r.get("ok") and r["datei"]["art"] == "cortexm", f"UF2-Upload direkt: {r.get('datei', {}).get('art')}")

    # ---- PC-Seite echt (ohne Hardware) ----
    s = h._pc_do("reg_scan", {})
    check(isinstance(s.get("usb"), list) and "werkzeuge" in s, f"reg_scan läuft hier: {list(s)[:6]}")
    check("nicht gefunden" in h._pc_do("reg_datei", {"datei": "../../../etc/passwd"}).get("fehler", ""), "reg_datei: kein Pfad nach draußen")
    lw = tmp / "stick"
    (lw / "fw").mkdir(parents=True)
    (lw / "fw" / "update.bin").write_bytes(b"\xe9\x03" + b"\x00" * 64)
    x = h._pc_do("reg_lesen", {"aktion": "speicher_liste", "laufwerk": str(lw)})
    check(x.get("bericht", {}).get("dateien", [{}])[0].get("pfad", "").endswith("update.bin"), f"Laufwerk auflisten: {x}")
    x = h._pc_do("reg_lesen", {"aktion": "speicher_datei", "laufwerk": str(lw), "pfad": "../../etc/passwd"})
    check("gibt es auf dem Laufwerk nicht" in x.get("fehler", ""), "Laufwerk: kein Pfad nach draußen")
    x = h._pc_do("reg_lesen", {"aktion": "netz_scan", "adresse": "1.1.1.1"})
    check("Heimnetz" in x.get("fehler", ""), "Netz-Scan nur im Heimnetz")
    x = h._pc_do("reg_lesen", {"aktion": "seriell_mitschnitt"})
    check("seriellen Anschluss" in x.get("fehler", ""), "Mitschnitt ohne Port: klare Meldung")

    # ---- Fenster-Code ----
    html = (ROOT / "server" / "hud" / "index.html").read_text("utf-8")
    check('["geraete", "Geräte"]' in html and "/j/re-geraete" in html and "re-g-warten" in html, "RE-Labor-Fenster hat den Reiter Geräte")

    print("\nFEHLER:" if fehler else "\nAlles OK")
    for f in fehler:
        print(" -", f)
    return 1 if fehler else 0


sys.exit(asyncio.run(main()))
