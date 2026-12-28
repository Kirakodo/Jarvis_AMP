"""WLAN-Sensor (RuView): Verbindung, Raumbild, Sprache ohne Fenster, Werkzeuge, Sturz-Erkennung, Umschalter-Aufträge.

Ein kleiner Nachbau des RuView-Sensing-Servers (Antworten wie vom echten Container ruvnet/wifi-densepose 0.3.5,
mit Token- und Host-Prüfung) läuft lokal. Kein Netz, kein Docker nötig. Aufruf: python tests/ruview_test.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-ruview-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

TOKEN = "testtoken123"
ZUSTAND = {"quelle": "simulated", "praesenz": True, "personen": 1, "haltung": "", "vital": False}
FIX = {
    "/api/v1/info": lambda: {"backend": "rust", "source": ZUSTAND["quelle"], "version": "0.3.5"},
    "/api/v1/status": lambda: {"source": ZUSTAND["quelle"], "status": "ready", "last_frame_age_ms": 38,
                               "source_state": "synthetic" if ZUSTAND["quelle"] == "simulated" else "live_unverified"},
    "/api/v1/sensing/latest": lambda: {
        "type": "sensing_update", "source": ZUSTAND["quelle"], "age_ms": 51.0, "tick": 121, "timestamp": 1797157387.0,
        "classification": {"confidence": 0.44, "motion_level": "present_moving" if ZUSTAND["praesenz"] else "absent", "presence": ZUSTAND["praesenz"]},
        "estimated_persons": ZUSTAND["personen"], "features": {"mean_rssi": -36.0, "motion_band_power": 12.2},
        "nodes": [{"node_id": 1, "rssi_dbm": -36.0, "position": [2.0, 0.0, 1.5], "amplitude": [1.0], "subcarrier_count": 56}],
        "persons": [{"id": 1, "confidence": 0.9, "position": [-2.4, 0.0, -1.0], "keypoints": [], "zone": "tracked"}] * 5,
        **({"posture": ZUSTAND["haltung"]} if ZUSTAND["haltung"] else {})},
    "/api/v1/vital-signs": lambda: (
        {"authority": "measured", "vital_signs": {"breathing_rate_bpm": 15.6, "heart_rate_bpm": 71.2}} if ZUSTAND["vital"] else
        {"abstention_reason": "fresh explicit calibration with exactly one occupant and qualified evidence required", "authority": "abstained",
         "vital_signs": {"breathing_rate_bpm": None, "heart_rate_bpm": None}}),
    "/api/v1/edge-vitals": lambda: {"status": "abstained", "edge_vitals": None},
    "/api/v1/nodes": lambda: {"nodes": [], "total": 0},
    "/api/v1/recording/list": lambda: {"recordings": []},
}
gesehen = []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _handle(self):
        # Gesendetes immer abholen: Bleibt es ungelesen, bricht Windows die Verbindung beim Schließen ab (ReadError beim Client)
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        gesehen.append((self.command, self.path, self.headers.get("Host")))
        if self.headers.get("Host", "").split(":")[0] not in ("localhost", "127.0.0.1"):
            return self._send(421, {"error": "misdirected"})
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self._send(401, {"error": "unauthorized"})
        if self.command == "POST" and self.path == "/api/v1/recording/start":
            return self._send(200, {"recording_id": "rec_1", "success": True})
        f = FIX.get(self.path)
        return self._send(200, f()) if f else self._send(404, {"error": "not found"})

    do_GET = do_POST = _handle


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    dev = "testgeraet"

    # Nicht eingerichtet
    r = await h.rv_test()
    check(not r["ok"] and "eintragen" in r["msg"], f"ohne Einrichtung: {r['msg']}")
    check(await h.rv_nl("Ist jemand zuhause?", dev) is None, "ohne Einrichtung: Frage geht an andere Befehle weiter")

    # Eigener Server, falsches Token
    s = h._secrets_load()
    s.update(rv_url=URL + "/ui/index.html", rv_token="falsch")
    h._secrets_save(s)
    r = await h.rv_test()
    check(not r["ok"] and "401" in r["msg"], f"falsches Token: {r['msg']}")
    check(all(x[2] == "localhost" for x in gesehen), "Host-Kopf ist immer localhost")

    s["rv_token"] = TOKEN
    h._secrets_save(s)
    r = await h.rv_test()
    check(r["ok"] and "Demo" in r["msg"], f"Test: {r['msg']}")
    snap = await h.rv_snapshot(max_age=0)
    check(snap["personen"] == 1 and snap["anwesend"] and snap["demo"], "Personen aus estimated_persons (nicht 5 aus persons)")
    check(snap["atmung"] is None and snap["vital_grund"], "Vitalwerte zurückgehalten, solange RuView sie nicht freigibt")
    facts = h._q("SELECT text FROM facts WHERE ref='rv:sensor'")
    check(bool(facts) and "WLAN-Raumsensor" in facts[0]["text"], "Sensor steht im Gehirn")

    # Sprache ohne Fenster
    for q in ["Ist jemand zuhause?", "Wie viele Leute sind im Raum?", "Jarvis, ist gerade jemand im Wohnzimmer?"]:
        r = await h.phase2_intent(q, dev)
        check(bool(r and r.get("handled") and "Person" in r["say"]), f"„{q}“ -> {r and r.get('say')}")
    r = await h.phase2_intent("Wie ist mein Puls laut WLAN-Sensor?", dev)
    check("Kalibrierung" in (r or {}).get("say", ""), f"Puls ohne Freigabe -> {(r or {}).get('say')}")
    r = await h.phase2_intent("Öffne den WLAN-Sensor", dev)
    check((r or {}).get("ruview") == {"tab": ""}, f"Fenster öffnen -> {r}")
    check(await h.rv_nl("Wie ist mein Puls?", dev) is None, "„Wie ist mein Puls?“ bleibt bei Home Assistant")

    # Echte Knoten, Vitalwerte freigegeben, niemand da, Sturz
    ZUSTAND.update(quelle="esp32", vital=True)
    snap = await h.rv_snapshot(max_age=0)
    check(not snap["demo"] and snap["puls"] == 71 and snap["atmung"] == 16, f"Vitalwerte: {snap['puls']}/{snap['atmung']}")
    r = await h.rv_nl("Wie ist meine Atmung laut WLAN-Sensor?", dev)
    check("Puls etwa 71" in r and "Demo" not in r, r)
    h._rv_hist_add(snap)
    ZUSTAND.update(praesenz=False, personen=0)
    h._rv_state["snap"] = None  # Zwischenspeicher (3 s) leeren
    r = await h.rv_nl("Ist jemand zuhause?", dev)
    check("niemand" in r, r)
    r = await h.rv_nl("Wann war zuletzt jemand da?", dev)
    check("gerade eben" in r, r)
    ZUSTAND.update(praesenz=True, personen=1, haltung="fallen")
    snap = await h.rv_snapshot(max_age=0)
    check(snap["sturz"], "Sturz aus Haltung erkannt")
    t = await h.TOOLS["raum_status"]["fn"]({}, {"dev": dev})
    check(t["sturz"] and not t["demo_daten"], f"Werkzeug raum_status: {t}")
    t = await h.TOOLS["raum_aufnahme"]["fn"]({"aktion": "start"}, {"dev": dev})
    check(t.get("success"), f"Aufnahme: {t}")

    # Umschalter auf dem Server: Aufträge im Ordner
    s.update(rv_url="", rv_token="")
    h._secrets_save(s)
    check(h._rv_conf() is None, "ohne Skript und ohne Adresse: nicht eingerichtet")
    check("Einrichtungs-Skript" in h.rv_ctl("start").get("fehler", ""), "Start ohne Skript -> Hinweis aufs Skript")
    h.RV_CTL_DIR.mkdir(parents=True, exist_ok=True)
    (h.RV_CTL_DIR / "host").write_text("cpus=4\n")
    (h.RV_CTL_DIR / "token").write_text(TOKEN)
    (h.RV_CTL_DIR / "status").write_text("state=running\nmsg=Laeuft (Demo-Modus)\nlaeuft=ja\nmodus=demo\ngw=172.17.0.1\n")
    c = h._rv_conf()
    check(c and c["art"] == "server" and c["token"] == TOKEN and "http://127.0.0.1:47300" in c["urls"], f"Server-Weg: {c}")
    check(h.rv_server_info()["meldung"] == "Läuft (Demo-Modus)", "Status mit Umlauten")
    check("fehler" in h.rv_ctl("start", modus="esp32", erlaubt="1.2.3.4; rm -rf /"), "erlaubte Adresse wird geprüft")
    r = h.rv_ctl("start", modus="esp32", erlaubt="203.0.113.5")
    reqs = list(h.RV_CTL_DIR.glob("req-*"))
    txt = reqs[0].read_text() if reqs else ""
    check("meldung" in r and "action=start" in txt and "modus=esp32" in txt and "erlaubt=203.0.113.5" in txt, f"Auftrag: {txt!r}")
    r = await h.phase2_intent("Stoppe den WLAN-Sensor", dev)
    check("gestoppt" in (r or {}).get("say", ""), f"Stoppen per Sprache -> {(r or {}).get('say')}")

    await auto(dev)
    await boards(dev)
    srv.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


async def auto(dev):
    """Ohne SSH: Jarvis richtet RuView über seinen eigenen Server-Zugang ein."""
    print("-- Einrichten ohne SSH --")
    host = h.RV_CTL_DIR / "host"
    host.rename(h.RV_CTL_DIR / "host.weg")

    async def _pub():
        return "198.51.100.7"
    h._rv_public_ip = _pub
    r = await h.rv_auto_einrichten(dev)
    check(r.get("brauche_zugang") and r.get("host") == "198.51.100.7" and "Passwort" in r["meldung"], f"ohne Zugang: Passwort-Frage {r}")
    r = await h.phase2_intent("Richte den WLAN-Sensor ein", dev)
    check("Passwort" in (r or {}).get("say", ""), f"per Sprache -> {(r or {}).get('say')}")
    gesehen_rs = {}

    async def _inst(rid, pw):
        gesehen_rs["key"] = (rid, pw)
        return {"meldung": "ok"}

    async def _script(x, text, titel):
        gesehen_rs["script"] = (x["host"], text)
        return {"job": "j1"}

    async def _job(jid):
        host.parent.joinpath("host.weg").rename(host)  # das Skript hat eingerichtet
        return {"fertig": True, "code": 0, "log": "Fertig."}
    h.rs_install_key, h.rs_script, h.rs_job = _inst, _script, _job
    r = await h.rv_auto_einrichten(dev, passwort="pw123", host="198.51.100.7")
    check("richte RuView" in r.get("meldung", "") and gesehen_rs.get("key", ("", ""))[1] == "pw123", f"mit Passwort: {r}")
    check("ruview-setup.sh | bash" in gesehen_rs.get("script", ("", ""))[1] and gesehen_rs["script"][0] == "198.51.100.7", f"Skript: {gesehen_rs.get('script')}")
    check(not any(x.get("password") for x in h._rs_list()), "Passwort nicht gespeichert")
    for _ in range(15):
        await asyncio.sleep(1)
        if (h._rv_state.get("setup") or {}).get("fertig"):
            break
    check((h._rv_state.get("setup") or {}).get("ok") and h.rv_installed(), f"eingerichtet: {h._rv_state.get('setup')}")
    r = await h.rv_auto_einrichten(dev)
    check("schon eingerichtet" in r["meldung"], r["meldung"])
    h._rv_ipv4 = lambda host: "198.51.100.7" if host else ""
    check((await h._rv_this_rs() or {}).get("host") == "198.51.100.7", "Server-Eintrag wird wiedererkannt")


def _parttable(entries):
    import struct
    b = b""
    for label, typ, sub, off, size in entries:
        b += b"\xaa\x50" + bytes([typ, sub]) + struct.pack("<II", off, size) + label.encode().ljust(16, b"\0") + b"\0\0\0\0"
    return b + b"\xff" * (0xC00 - len(b))


def _tar(files: dict, bad: str = "") -> bytes:
    import io
    import tarfile
    bio = io.BytesIO()
    with tarfile.open(fileobj=bio, mode="w:gz") as tf:
        for n, data in files.items():
            ti = tarfile.TarInfo(n)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
        if bad:
            ti = tarfile.TarInfo(bad)
            ti.size = 1
            tf.addfile(ti, io.BytesIO(b"x"))
    return bio.getvalue()


async def boards(dev):
    """Board per USB zum WLAN-Sensor machen: Erkennen, Paket wählen, Firmware prüfen, NVS bauen, esptool, Server umstellen."""
    import hashlib
    print("-- Boards --")
    check(h.rv_fw_variant("ESP32-S3 (QFN56) (revision v0.2)", "8MB") == ("s3", ""), "S3 mit 8 MB -> 4-MB-Paket")
    check(h.rv_fw_variant("ESP32-C6 (QFN40) (revision v0.0)", "4MB")[0] == "c6", "C6 -> C6-Paket")
    check(h.rv_fw_variant("ESP32-C3 (QFN32)", "4MB")[0] == "" and "ESP32-S3" in h.rv_fw_variant("ESP32-C3", "4MB")[1], "C3 wird abgelehnt")
    check(h.rv_fw_variant("ESP32-S3", "2MB")[0] == "", "2 MB zu klein")
    check(h.rv_fw_variant("ESP32-D0WD-V3 (revision v3.0)", "4MB")[0] == "", "klassischer ESP32 wird abgelehnt")

    os.environ["HOME"] = os.environ["USERPROFILE"] = str(tmp / "home")
    pt = _parttable([("nvs", 1, 2, 0x9000, 0x6000), ("otadata", 1, 0, 0xF000, 0x2000), ("phy_init", 1, 1, 0x11000, 0x1000),
                     ("ota_0", 0, 0x10, 0x20000, 0x1D0000), ("ota_1", 0, 0x11, 0x1F0000, 0x1D0000)])
    (tmp / "pt.bin").write_bytes(pt)
    check(h._rv_parts(tmp / "pt.bin")["nvs"] == (0x9000, 0x6000) and h._rv_parts(tmp / "pt.bin")["ota_0"][0] == 0x20000, "Partitionstabelle gelesen")
    fw = {"bootloader.bin": b"\xe9boot", "partition-table-4mb.bin": pt, "ota_data_initial.bin": b"\xff" * 32, "esp32-csi-node-4mb.bin": b"\xe9app" * 100}
    sums = "".join(f"{hashlib.sha256(v).hexdigest()}  {k}\n" for k, v in fw.items())
    good = _tar({f"esp32-csi-node-firmware-4mb/{k}": v for k, v in {**fw, "SHA256SUMS.txt": sums.encode()}.items()})
    URLS = {
        h.RV_FW_API: json.dumps([
            {"tag_name": "v0.9.0-esp32", "prerelease": True, "assets": [{"name": "esp32-csi-node-firmware-4mb.tar.gz", "browser_download_url": "https://x/pre.tgz"}]},
            {"tag_name": "v0.8.8-esp32", "prerelease": False, "assets": [
                {"name": "esp32-csi-node-firmware-4mb.tar.gz", "browser_download_url": "https://x/stable.tgz"},
                {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/SUMS"}]}]).encode(),
        "https://x/stable.tgz": good,
        "https://x/SUMS": f"{hashlib.sha256(good).hexdigest()}  esp32-csi-node-firmware-4mb.tar.gz\n".encode(),
        "https://api.ipify.org": b"203.0.113.9",
    }
    h._rv_get = lambda url, timeout=0: URLS[url]
    check(h._rv_fw_pick("s3")["tag"] == "v0.8.8-esp32", "stabile Firmware wird bevorzugt")
    # kaputte Pakete
    (tmp / "bad.tgz").write_bytes(_tar({"a.bin": b"1"}, bad="../evil.bin"))
    try:
        h._rv_safe_extract(tmp / "bad.tgz", tmp / "out")
        check(False, "Pfad mit .. wird abgelehnt")
    except RuntimeError:
        check(not (tmp / "evil.bin").exists(), "Pfad mit .. wird abgelehnt")
    try:
        h._rv_sums_check("0" * 64 + "  pt.bin\n", {"pt.bin": tmp / "pt.bin"}, lambda *a: None)
        check(False, "falsche Prüfsumme fällt auf")
    except RuntimeError:
        check(True, "falsche Prüfsumme fällt auf")

    # Nachbauten: NVS-Generator und esptool als Module im Arbeitsordner, USB, WLAN, PC-Verbindung
    (tmp / "esp_idf_nvs_partition_gen").mkdir(exist_ok=True)
    (tmp / "esp_idf_nvs_partition_gen" / "__init__.py").write_text("")
    (tmp / "esp_idf_nvs_partition_gen" / "__main__.py").write_text(
        "import sys, shutil\nassert sys.argv[1] == 'generate' and sys.argv[4] == '0x6000'\nshutil.copy(sys.argv[2], sys.argv[3])\n")
    (tmp / "fake_esptool.py").write_text(
        "import sys, json, shutil\nargs = sys.argv[1:]\njson.dump(args, open('esptool-args.json', 'w'))\n"
        "i = args.index('0x9000')\nshutil.copy(args[i + 1], 'nvs-geschrieben.csv')\n"
        "for p in (0, 50, 100):\n    print(f'Writing at 0x00020000... ({p} %)', flush=True)\n")
    h._esp_esptool_cmd = lambda port="": [sys.executable, "-m", "fake_esptool"]
    h._esp_usb_ports = lambda: [{"port": "COM7", "beschreibung": "USB JTAG/serial debug unit", "esp": True}, {"port": "COM3", "esp": False}]
    CHIP = {"chip": "ESP32-S3 (QFN56) (revision v0.2)", "flash": "8MB", "mac": "aa:bb:cc:00:11:22"}
    h._esp_usb_info = lambda a: dict(CHIP)
    h._rv_wlan_pc = lambda: {"ssid": "Heimnetz", "passwort": "geheim123", "kanal": 6}
    h._rv_watch_serial = lambda port, log, secs=0: "ok:192.168.178.44"

    async def _pub():
        return "198.51.100.7"
    h._rv_public_ip = _pub
    h._pc_target = lambda d: "pc1"

    async def _pc_call(d, action, args, timeout=30):
        return await asyncio.to_thread(h._pc_do, action, args)
    h.pc_call = _pc_call

    b = await h.rv_knoten_pruefen(dev)
    check(b["port"] == "COM7" and b["paket"] == "s3" and b["passt"] and b["nr"] == 1, f"Board erkannt: {b.get('port')} {b.get('paket')} nr={b.get('nr')}")
    check(b["ssid"] == "Heimnetz" and b["passwort_da"] and "passwort" not in b, "WLAN vom PC, Passwort bleibt am PC")

    r = await h.phase2_intent("Mach das Board zum WLAN-Sensor im Wohnzimmer", dev)
    check(bool(r and r.get("handled")) and not h._rv_state.get("job"), f"per Sprache: erst Rückfrage (überschreibt das Board) -> {(r or {}).get('say')}")
    check(h._RV_KNOTEN.search("Richte einen neuen WLAN-Sensor-Knoten ein") and not h._RV_KNOTEN.search("Ist jemand zuhause?"), "Sprachmuster Board")

    for f in h.RV_CTL_DIR.glob("req-*"):
        f.unlink()
    r = await h.TOOLS["raum_knoten_einrichten"]["fn"]({"name": "Wohnzimmer"}, {"dev": dev})
    check("Wohnzimmer" in r.get("meldung", "") and r.get("ziel") == "198.51.100.7", f"Einrichten gestartet: {r}")
    req = "".join(f.read_text() for f in h.RV_CTL_DIR.glob("req-*"))
    check("modus=esp32" in req and "erlaubt=203.0.113.9" in req, f"Server auf echte Knoten, Heim-IP frei: {req!r}")
    for _ in range(40):
        await asyncio.sleep(1)
        if (h._rv_state.get("job") or {}).get("fertig"):
            break
    j = h._rv_state.get("job") or {}
    check(j.get("ok") and "im WLAN" in (j.get("meldung") or ""), f"Auftrag fertig: {j.get('meldung')} | {j.get('log', '')[-300:]}")
    args = json.loads((tmp / "esptool-args.json").read_text()) if (tmp / "esptool-args.json").exists() else []
    check(args[:2] == ["--chip", "esp32s3"] and "write_flash" in args and all(x in args for x in ("0x0", "0x8000", "0xf000", "0x20000", "0x9000")),
          f"esptool: {' '.join(a if not a.endswith('.bin') else Path(a).name for a in args)}")
    app = args[args.index("0x20000") + 1] if "0x20000" in args else ""
    check(app.endswith("esp32-csi-node-4mb.bin"), "4-MB-App an 0x20000")
    nvs = (tmp / "nvs-geschrieben.csv").read_text() if (tmp / "nvs-geschrieben.csv").exists() else ""
    check("csi_cfg,namespace" in nvs and "ssid,data,string,Heimnetz" in nvs and "password,data,string,geheim123" in nvs
          and "target_ip,data,string,198.51.100.7" in nvs and "target_port,data,u16,5005" in nvs and "node_id,data,u8,1" in nvs, f"NVS: {nvs!r}")
    check(not list((tmp / "home").rglob("nvs.csv")), "WLAN-Passwort bleibt nicht liegen")
    kn = h._kv_get("ruview_knoten", {})
    check(kn.get("aa:bb:cc:00:11:22", {}).get("fertig") and kn["aa:bb:cc:00:11:22"]["name"] == "Wohnzimmer", f"Knoten gemerkt: {kn}")
    check(h._rv_knoten_nr("aa:bb:cc:00:11:22") == 1 and h._rv_knoten_nr("ff:ff:ff:00:00:01") == 2, "Knoten-Nummern")
    check((tmp / "home" / ".openjarvis" / "ruview-fw" / "v0.8.8-esp32" / "s3" / ".ok").exists(), "Firmware zwischengespeichert")
    t = await h.TOOLS["raum_knoten_liste"]["fn"]({}, {"dev": dev})
    check(t["knoten"] and t["knoten"][0]["name"] == "Wohnzimmer", f"Werkzeug Knotenliste: {t}")

    CHIP.update(chip="ESP32-C3 (QFN32) (revision v0.4)", mac="aa:bb:cc:00:11:33")
    h._rv_state["job"] = None
    try:
        await h.rv_knoten_einrichten(dev)
        check(False, "C3 wird beim Einrichten abgelehnt")
    except RuntimeError as exc:
        check("ESP32-S3" in str(exc), f"C3 abgelehnt: {exc}")
    h._rv_wlan_pc = lambda: {"ssid": "Heimnetz", "passwort": "", "kanal": 36}
    CHIP.update(chip="ESP32-S3", mac="aa:bb:cc:00:11:44")
    try:
        await h.rv_knoten_einrichten(dev)
        check(False, "ohne Passwort: Hinweis")
    except RuntimeError as exc:
        check("Passwort" in str(exc), f"ohne Passwort: {exc}")


asyncio.run(main())
