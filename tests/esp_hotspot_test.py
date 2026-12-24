"""ESP-Suche im Handy-Hotspot: Server wertet offene Ports, schlafende Geräte (lebt), ARP und mDNS der App aus.

Die App ist eine Attrappe: _ph liefert feste Antworten wie Lan.java. Aufruf: python tests/esp_hotspot_test.py
"""
import asyncio
import base64
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-esp-hs-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h._db_init()

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


PH = "handy-1"
NET = [{"name": "wlan2", "ip": "10.139.141.82", "netz": "10.139.141.0/24", "hotspot": True}]
h._esp_phones[PH] = {"seen": time.time(), "netze": NET}
h._devices[PH] = {"seen": time.time(), "name": "Handy"}

calls = []


def fake(neu: bool):
    async def _ph(phone, action, args, timeout=40):
        calls.append((action, args))
        if action == "lan_knock":
            if not neu:  # alte App: nur offene Ports, nichts gefunden
                return {"offen": {}, "geprueft": 254}
            return {"offen": {"10.139.141.20": [80, 4403]}, "lebt": ["10.139.141.21", "10.139.141.82"],
                    "arp": {"10.139.141.22": "aa:bb"}, "mdns": {"10.139.141.23": ["_meshtastic._tcp.local."]},
                    "quellen": {"arp": 1, "mdns": 1}, "geprueft": 254, "netze": NET}
        if action == "lan_http":
            out = []
            for q in args["anfragen"]:
                if q["url"].startswith("http://10.139.141.20/json/report"):
                    out.append({"status": 200, "body_b64": base64.b64encode(b'{"data":{"airtime":{"seconds_since_boot":5}}}').decode()})
                else:
                    out.append({"status": 0, "fehler": "ECONNREFUSED"})
            return {"antworten": out}
        if action == "lan_radio":
            return {"frames": []}
        return {}
    return _ph


orig_ph, h._ph = h._ph, fake(True)
r = asyncio.run(h._ph_scan(PH, {}))
k = next(a for c, a in calls if c == "lan_knock")
check(k.get("zweiter_lauf") and k.get("mdns") and k["timeout_ms"] >= 900, "Suche fragt zweiten Durchlauf + mDNS mit längerer Wartezeit an")
adr = sorted(g["adresse"] for g in r["geraete"])
check(adr == ["10.139.141.20", "10.139.141.23"], f"findet Gerät mit offenem Port und Gerät nur per mDNS (gefunden: {adr})")
check(all(g["typ"] == "meshtastic" for g in r["geraete"]), "beide als Meshtastic/ThinkKira erkannt")
http = next(a for c, a in calls if c == "lan_http")
probed = {q["url"].split("/")[2] for q in http["anfragen"]}
check({"10.139.141.21", "10.139.141.22"} <= probed and "10.139.141.82" not in probed, "prüft schlafende/ARP-Adressen, nicht das Handy selbst")
check(r["netze_info"] == ["wlan2: 10.139.141.0/24"] and r["antworten"] == 4, "Ergebnis nennt durchsuchte Netze mit Schnittstelle")

m = h._esp_merge_scans([r])
check(m["netze_info"] == ["wlan2: 10.139.141.0/24"] and m["handy_neu"], "Zusammenführen behält Netz-Infos")

# alte App: Hinweis auf App-Update
calls.clear()
h._ph = fake(False)
r2 = asyncio.run(h._ph_scan(PH, {}))
check(r2["geraete"] == [], "alte App: nichts gefunden, kein Absturz")


async def _pc(dev, action, args, timeout=30.0):
    return h._esp_merge_scans([r2])
h._esp_pc = _pc
h._esp_learn = lambda: None
msg = asyncio.run(h.esp_scan("hud"))["meldung"]
check("wlan2" in msg and "aktualisieren" in msg, f"Meldung nennt Netz + App-Update-Tipp: {msg}")

# ---- Einstellungen übers Handy (HTTP-API), Server baut Protobuf ----
from meshtastic.protobuf import admin_pb2, mesh_pb2  # noqa: E402

def frames():
    out = []
    fr = mesh_pb2.FromRadio(); fr.my_info.my_node_num = 0x1234; out.append(fr)
    fr = mesh_pb2.FromRadio(); fr.node_info.num = 0x1234; fr.node_info.user.long_name = "Kira"; fr.node_info.user.short_name = "KR"; out.append(fr)
    fr = mesh_pb2.FromRadio(); fr.metadata.firmware_version = "2.7.1"; out.append(fr)
    fr = mesh_pb2.FromRadio(); fr.config.lora.region = 3; fr.config.lora.hop_limit = 3; out.append(fr)
    fr = mesh_pb2.FromRadio(); fr.moduleConfig.telemetry.device_update_interval = 900; out.append(fr)
    fr = mesh_pb2.FromRadio(); fr.channel.index = 0; fr.channel.role = 1; out.append(fr)
    return [base64.b64encode(f.SerializeToString()).decode() for f in out]

sent = []


async def _ph_cfg(phone, action, args, timeout=40):
    if action == "lan_radio":
        if args["put_b64"]:
            t = mesh_pb2.ToRadio(); t.ParseFromString(base64.b64decode(args["put_b64"][0]))
            if t.WhichOneof("payload_variant") == "packet":
                sent.append(t.packet)
                return {"frames": []}
        return {"frames": frames()}
    return {}
h._ph = _ph_cfg
r = asyncio.run(h._esp_phone_do(PH, "tk_cfg", {"adresse": "10.139.141.1", "aktion": "lesen"}))
check(r["geraet"].get("name") == "Kira" and r["localConfig"]["lora"]["hopLimit"] == 3 and r["moduleConfig"]["telemetry"]["deviceUpdateInterval"] == 900,
      "Einstellungen lesen übers Handy liefert Gerät, Config und Module")
r = asyncio.run(h._esp_phone_do(PH, "tk_cfg", {"adresse": "10.139.141.1", "aktion": "setzen", "feld": "lora.hop_limit", "wert": "5"}))
am = admin_pb2.AdminMessage(); am.ParseFromString(sent[-1].decoded.payload)
check(sent[-1].decoded.portnum == 6 and getattr(sent[-1], "to") == 0x1234 and am.set_config.lora.hop_limit == 5 and am.set_config.lora.region == 3,
      "Setzen schickt set_config mit ganzem Abschnitt (alte Werte bleiben) an das eigene Gerät")
asyncio.run(h._esp_phone_do(PH, "tk_cfg", {"adresse": "10.139.141.1", "aktion": "name", "name": "Neu", "kurz": "NE"}))
am.ParseFromString(sent[-1].decoded.payload)
check(am.set_owner.long_name == "Neu" and am.set_owner.short_name == "NE", "Name setzen übers Handy")
asyncio.run(h._esp_phone_do(PH, "tk_cfg", {"adresse": "10.139.141.1", "aktion": "werkseinstellungen"}))
am.ParseFromString(sent[-1].decoded.payload)
check(am.factory_reset_config == 1, "Werkseinstellungen übers Handy")

# ---- ThinkKira erkennt sich selbst (/json/report "thinkkira", mDNS-TXT) ----
rep = b'{"data":{"airtime":{"seconds_since_boot":5},"power":{"battery_percent":80},"thinkkira":{"version":"0.9.3","modell":"m5","name":"Kira Rucksack","kurz":"KR"}},"status":"ok"}'
def g(path):
    return (200, rep, {}) if path == "/json/report" else (404, b"", {})
r = h._esp_probe("10.139.141.1", {}, get=g)
check(r and r["typ"] == "thinkkira" and r["modell"] == "m5" and r["version"] == "0.9.3" and r["name"] == "Kira Rucksack",
      f"/json/report mit thinkkira -> ThinkKira M5 mit Name ({r})")
rep2 = b'{"data":{"airtime":{"seconds_since_boot":5}}}'
r = h._esp_probe("10.139.141.2", {"thinkkira": "0.9.3", "tk_model": "sx", "name": "Kira2"}, get=lambda p: (200, rep2, {}) if p == "/json/report" else (404, b"", {}))
check(r and r["typ"] == "thinkkira" and r["modell"] == "sx", "mDNS-TXT thinkkira -> ThinkKira SX")
r = h._esp_probe("10.139.141.3", {}, get=lambda p: (200, rep2, {}) if p == "/json/report" else (404, b"", {}))
check(r and r["typ"] == "meshtastic", "ohne Kennung bleibt es Meshtastic (dann klärt der Befehl info)")
h._esp_store([])
a = h.esp_upsert({"typ": "meshtastic", "name": "Meshtastic 10.139.141.1", "adresse": "10.139.141.1", "verbindung": "wlan"}, from_scan=True)
b = h.esp_upsert({"typ": "thinkkira", "modell": "m5", "name": "Kira Rucksack", "adresse": "10.139.141.1", "verbindung": "wlan"}, from_scan=True)
check(b["id"] == a["id"] and b["typ"] == "thinkkira" and b["name"] == "Kira Rucksack", "erneute Suche macht aus Meshtastic-Eintrag ThinkKira mit echtem Namen")
c = h.esp_upsert({"id": a["id"], "name": "Mein Kira"})
d = h.esp_upsert({"typ": "thinkkira", "name": "Kira Rucksack", "adresse": "10.139.141.1", "verbindung": "wlan"}, from_scan=True)
check(d["name"] == "Mein Kira", "selbst vergebener Name bleibt")

# ---- ältere ThinkKira-Firmware: Kennung am Header von OPTIONS /api/v1/toradio ----
def g_old(path, mark=True):
    if path == "/json/report":
        return 200, rep2, {}
    if path == "OPTIONS /api/v1/toradio":
        return 204, b"", ({"Access-Control-Allow-Private-Network": "true"} if mark else {"Access-Control-Allow-Origin": "*"})
    return 404, b"", {}
r = h._esp_probe("10.139.141.5", {}, get=g_old)
check(r and r["typ"] == "thinkkira", f"alte ThinkKira-Firmware am Header erkannt ({r and r['typ']})")
r = h._esp_probe("10.139.141.6", {}, get=lambda p: g_old(p, False))
check(r and r["typ"] == "meshtastic", "Original-Meshtastic ohne Header bleibt Meshtastic")
check("OPTIONS /api/v1/toradio" in h._ESP_PROBE_PATHS, "Handy-Suche fragt den Header mit ab")

# ---- Übersicht: mehrere entfernen ----
from fastapi.testclient import TestClient  # noqa: E402
h._esp_store([])
a1 = h.esp_upsert({"typ": "thinkkira", "name": "A", "adresse": "10.0.0.11", "verbindung": "wlan"})
a2 = h.esp_upsert({"typ": "thinkkira", "name": "B", "adresse": "10.0.0.12", "verbindung": "wlan"})
a3 = h.esp_upsert({"typ": "wled", "name": "C", "adresse": "10.0.0.13", "verbindung": "wlan"})
cl = TestClient(h.app)
j = cl.post("/j/esp", json={"aktion": "loeschen_viele", "ids": [a1["id"], a3["id"]]}, headers={"x-jarvis-device": "hud"}).json()
left = [x["name"] for x in h._esp_list()]
check(j.get("ok") and left == ["B"], f"mehrere entfernen: {j.get('meldung')} -> übrig {left}")
j = cl.post("/j/esp", json={"aktion": "loeschen_viele", "ids": []}, headers={"x-jarvis-device": "hud"}).json()
check("Keine Geräte" in (j.get("fehler") or ""), "ohne Auswahl: verständlicher Fehler")

# ---- Paket nachinstallieren: Server-venv ohne pip -> uv ----
import subprocess as sp  # noqa: E402
runs = []


class R:
    def __init__(self, rc, err=b""):
        self.returncode, self.stderr, self.stdout = rc, err, b""


def fake_run(cmd, **kw):
    runs.append(cmd)
    if cmd[1:3] == ["-m", "pip"]:
        return R(1, b"/AMP/jarvis/openjarvis/.venv/bin/python: No module named pip")
    if "pip" in cmd and cmd[0].endswith("uv"):
        return R(0)
    return R(0)
uvdir = tmp / "tools" / "bin"; uvdir.mkdir(parents=True); (uvdir / "uv").write_text("")
orig_run, orig_uv = h._subprocess.run, h._esp_uv
h._subprocess.run, h._esp_uv = fake_run, lambda: str(uvdir / "uv")
try:
    h._esp_pip("json", "gibtsnicht-xyz")  # Modul vorhanden -> nichts zu tun
    check(runs == [], "vorhandenes Modul: keine Installation")
    try:
        h._esp_pip("gibtsnicht_xyz_mod", "gibtsnicht-xyz")
    except ImportError:
        pass
    check(runs and runs[0][0].endswith("uv") and runs[0][1:3] == ["pip", "install"], "fehlt Modul: Installation zuerst mit uv (Server-venv hat kein pip)")
    h._esp_uv = lambda: ""
    runs.clear()
    try:
        h._esp_pip("gibtsnicht_xyz_mod", "gibtsnicht-xyz")
        check(False, "ohne uv und pip muss es einen Fehler geben")
    except RuntimeError as exc:
        check("ensurepip" in " ".join(" ".join(c) for c in runs) and "Jarvis-Server" in str(exc) and "nachinstallieren" in str(exc),
              f"ohne uv: ensurepip versucht, Meldung sagt Server + Abhilfe: {exc}")
finally:
    h._subprocess.run, h._esp_uv = orig_run, orig_uv

# ---- Bericht kam nicht (Gerät schlief), nur Startseite/4403: Header klärt ThinkKira ----
def g_slow(path):
    if path == "/":
        return 200, b"<html><title>Meshtastic Web</title>meshtastic</html>", {}
    if path == "OPTIONS /api/v1/toradio":
        return 204, b"", {"Access-Control-Allow-Private-Network": "true"}
    raise OSError("timed out")
r = h._esp_probe("10.139.141.1", {"service": "_meshtastic._tcp.local."}, get=g_slow)
check(r and r["typ"] == "thinkkira", f"ohne /json/report: Header -> ThinkKira ({r and r['typ']})")

# ---- bestehender Meshtastic-Eintrag wird beim Prüfen umgestellt, auch wenn Port-287-Befehle scheitern ----
h._esp_store([])
e = h.esp_upsert({"typ": "meshtastic", "name": "Meshtastic 10.139.141.1", "adresse": "10.139.141.1", "verbindung": "wlan"}, from_scan=True)
orig_pc = h._esp_pc
async def pc_fail(dev, action, args, timeout=30.0):
    if action == "tk_cmd":
        raise ValueError("Handy: Read timed out")
    if action == "esp_probe":
        return {"geraet": {"typ": "thinkkira", "adresse": args["adresse"], "modell": "sx", "name": "ThinkKira 10.139.141.1"}}
    raise ValueError("nicht erwartet")
h._esp_pc = pc_fail
async def no_latest(x):
    return {}
orig_lat, h.esp_latest = h.esp_latest, no_latest
try:
    st = asyncio.run(h.esp_status("hud", e))
    y = next(x for x in h._esp_list() if x["id"] == e["id"])
    check(st["online"] and y["typ"] == "thinkkira" and y.get("modell") == "sx" and y["name"] == "ThinkKira SX 1",
          f"Prüfen stellt um: {y['typ']} {y.get('modell')} {y['name']} (online {st['online']})")
    # automatisch beim Öffnen der Liste
    h._esp_store([])
    e2 = h.esp_upsert({"typ": "meshtastic", "name": "Meshtastic 10.139.141.7", "adresse": "10.139.141.7", "verbindung": "wlan"}, from_scan=True)
    async def go():
        h._esp_recheck_auto()
        for _ in range(50):
            await asyncio.sleep(0.05)
            if next(x for x in h._esp_list() if x["id"] == e2["id"])["typ"] == "thinkkira":
                break
        h._esp_recheck_auto()  # zweites Öffnen gleich danach: nicht nochmal
    asyncio.run(go())
    y2 = next(x for x in h._esp_list() if x["id"] == e2["id"])
    check(y2["typ"] == "thinkkira", f"Öffnen der Liste stellt alte Einträge von selbst um ({y2['typ']})")
finally:
    h._esp_pc, h.esp_latest = orig_pc, orig_lat
a = h.esp_upsert({"typ": "thinkkira", "name": "ThinkKira 10.139.141.7", "adresse": "10.139.141.7", "verbindung": "wlan"}, from_scan=True)
h._esp_store([])
a = h.esp_upsert({"typ": "meshtastic", "name": "Meshtastic 10.139.141.9", "adresse": "10.139.141.9", "verbindung": "wlan"}, from_scan=True)
b = h.esp_upsert({"typ": "thinkkira", "name": "ThinkKira 10.139.141.9", "adresse": "10.139.141.9", "verbindung": "wlan"}, from_scan=True)
check(b["name"] == "ThinkKira 10.139.141.9", "Suche ersetzt Auto-Namen Meshtastic … durch ThinkKira …")

# ---- Einträge ohne eigenen Namen bekommen einen: vom Gerät, sonst aus Home Assistant; doppelte werden nur markiert ----
h._esp_store([])
u = h.esp_upsert({"typ": "esp", "name": "ESP 10.139.141.29", "adresse": "10.139.141.29", "verbindung": "wlan"}, from_scan=True)
m = h.esp_upsert({"typ": "meshtastic", "name": "Meshtastic 10.139.141.57", "adresse": "10.139.141.57", "verbindung": "wlan"}, from_scan=True)
antwort = {}
async def pc_namen(dev, action, args, timeout=30.0):
    g = antwort.get((action, args.get("adresse")))
    if not g:
        raise ValueError("Gerät antwortet nicht")
    return {"geraet": g}
async def ha_da(force=False):
    return [{"entity_id": "sensor.x", "attributes": {"ip": "10.139.141.29", "friendly_name": "falsch"}},
            {"entity_id": "device_tracker.steckdose", "attributes": {"ip": "10.139.141.29", "friendly_name": "Steckdose Flur"}},
            {"entity_id": "device_tracker.y", "attributes": {"ip": "10.139.141.57", "friendly_name": "10.139.141.57", "host_name": "AA:BB:CC:DD:EE:FF"}}]
orig = h._esp_pc, h.esp_latest, h.ha_states, h._ha_ready
h._esp_pc, h.esp_latest, h.ha_states, h._ha_ready = pc_namen, no_latest, ha_da, lambda s=None: True
def eintrag(x):
    return next(y for y in h._esp_list() if y["id"] == x["id"])
try:
    asyncio.run(h.esp_status("hud", eintrag(u)))
    asyncio.run(h.esp_status("hud", eintrag(m)))
    check(eintrag(u)["name"] == "Steckdose Flur" and eintrag(m)["name"] == "Meshtastic 10.139.141.57", f"Name aus Home Assistant: {eintrag(u)['name']} / {eintrag(m)['name']}")
    antwort[("esp_probe", "10.139.141.29")] = {"typ": "thinkkira", "name": "ThinkKira SXNr2", "modell": "sx", "adresse": "10.139.141.29"}
    antwort[("tk_cmd", "10.139.141.57")] = {"name": "ThinkKira M5Nr1", "chip_id": "ab" * 16, "hw": "THINKNODE_M5"}
    asyncio.run(h.esp_status("hud", eintrag(u)))
    asyncio.run(h.esp_status("hud", eintrag(m)))
    check((eintrag(u)["name"], eintrag(u)["typ"], eintrag(u)["modell"]) == ("ThinkKira SXNr2", "thinkkira", "sx"), f"Gerät nennt sich selbst: ersetzt den Behelf ({eintrag(u)['name']})")
    check(eintrag(m)["name"] == "ThinkKira M5Nr1", f"Meshtastic-Eintrag mit echtem Namen ({eintrag(m)['name']})")
    z = h.esp_upsert({"typ": "thinkkira", "modell": "m5", "name": "ThinkKira M5Nr1", "adresse": "10.139.141.60", "verbindung": "wlan", "chip_id": "ab" * 16})
    h._esp_store([{**y, "online": y["id"] == z["id"]} for y in h._esp_list()])
    check(h._esp_doppelte(h._esp_list()) == {m["id"]: "ThinkKira M5Nr1"} and len(h._esp_list()) == 3, "doppelter Eintrag nur markiert, nichts gelöscht")
    h.esp_upsert({"id": u["id"], "name": "Balkon"})
    antwort[("tk_cmd", "10.139.141.29")] = {"name": "ThinkKira SXNr2"}
    asyncio.run(h.esp_status("hud", eintrag(u)))
    check(eintrag(u)["name"] == "Balkon", "selbst vergebener Name bleibt")
finally:
    h._esp_pc, h.esp_latest, h.ha_states, h._ha_ready = orig

# ---- falsche Treffer: andere Geräte im Heimnetz sind weder ESP noch Meshtastic ----
def seite(html, server=""):
    return lambda p: (200, html, {"Server": server} if server else {}) if p == "/" else (404, b"", {})
MESH = {"service": "_meshtastic._tcp.local."}
drucker = seite(b"<html><title>HP OfficeJet</title></html>", "HP HTTP Server")
check(h._esp_probe("192.168.178.29", {}, get=drucker) is None, "Drucker wird nicht als ESP eingetragen")
check(h._esp_probe("192.168.178.57", dict(MESH), get=seite(b"<html>x</html>")) is None, "neues Gerät unter alter Meshtastic-Adresse: kein Meshtastic")
check(h._esp_probe("192.168.178.57", {}, get=seite(b"<html>Hilfe zu Meshtastic</html>")) is None, "Webseite, auf der Meshtastic nur vorkommt")
r = h._esp_probe("192.168.178.57", {**MESH, "p4403": True}, get=seite(b"<html>x</html>"))
check(r and r["typ"] == "meshtastic", "offener Meshtastic-Port zählt weiter")
r = h._esp_probe("192.168.178.29", {"zeigen": True}, get=drucker)
check(r and r["fremd"] and r["name"] == "HP OfficeJet", "eingetragenes fremdes Gerät nennt seinen Namen")

# Shelly Plus 2PM: Espressif-MAC, eigene Webseite, alles andere 404
SHELLY = b'{"name":null,"id":"shellyplus2pm-80646fdb7084","mac":"80646FDB7084","slot":0,"model":"SNSW-102P16EU","gen":2,"ver":"1.4.4","app":"Plus2PM","auth_en":false}'
def shelly(p):
    return (200, SHELLY, {"Server": "ShellyHTTP/1.0.0"}) if p == "/shelly" else (200, b"\x1f\x8b\x08gzip", {"Server": "ShellyHTTP/1.0.0"}) if p == "/" else (404, b"Not Found", {})
for hint in ({}, dict(MESH), {"esp": True, "mac": "80:64:6f:db:70:84"}):
    check(h._esp_probe("192.168.178.57", hint, get=shelly) is None, f"Shelly wird nicht eingetragen ({hint})")
r = h._esp_probe("192.168.178.57", {"zeigen": True}, get=shelly)
check(r and r["fremd"] and r["name"] == "shellyplus2pm-80646fdb7084" and r["info"]["titel"] == "Shelly Plus2PM", f"Shelly unter altem Eintrag beim Namen genannt ({r and r['name']})")
def stumm(p):
    raise OSError("refused")
check(h._esp_probe("192.168.178.29", {}, get=stumm) is None, "Smart Home Controller ohne Webseite wird nicht eingetragen")

async def _ph_fremd(phone, action, args, timeout=40):
    if action == "lan_knock":
        return {"offen": {"10.139.141.29": [80], "10.139.141.30": [80]}, "lebt": [], "arp": {"10.139.141.30": "24:0a:c4:11:22:33"},
                "mdns": {"10.139.141.29": ["_http._tcp.local."]}, "geprueft": 254, "netze": NET}
    if action == "lan_http":
        return {"antworten": [{"status": 200 if q["url"].endswith("/") else 404, "body_b64": base64.b64encode(b"<title>TV</title>").decode()} for q in args["anfragen"]]}
    return {}
h._ph = _ph_fremd
r = asyncio.run(h._ph_scan(PH, {}))["geraete"]
check([(g["adresse"], g["typ"]) for g in r] == [("10.139.141.30", "esp")], f"Suche: Fernseher nicht, ESP an der MAC-Adresse schon ({[g['adresse'] for g in r]})")
h._esp_store([])
alt = [h.esp_upsert({"typ": t, "name": f"{n} 10.139.141.{i}", "adresse": f"10.139.141.{i}", "verbindung": "wlan"}, from_scan=True)
       for t, n, i in (("esp", "ESP", 29), ("meshtastic", "Meshtastic", 57))]
async def pc_ueber_handy(dev, action, args, timeout=30.0):
    if action == "tk_cmd":
        raise ValueError("Gerät antwortet nicht")
    d = await h._esp_phone_do(PH, action, args)
    if d.get("fehler"):
        raise ValueError(d["fehler"])
    return d
orig = h._esp_pc, h.esp_latest
h._esp_pc, h.esp_latest = pc_ueber_handy, no_latest
try:
    for x in alt:
        asyncio.run(h.esp_status("hud", x))
    y = [h._esp_public(x) for x in h._esp_list()]
    check(len(y) == 2 and all(x["fremd"] and x["name"] == "TV" and x["typ_name"] == "unbekanntes Gerät" and "„TV“" in x["fremd_text"] for x in y),
          f"alte falsche Einträge werden erklärt, nicht gelöscht ({[(x['name'], x['typ_name']) for x in y]})")
finally:
    h._esp_pc, h.esp_latest = orig

async def _ziel404(*_a, **_k):
    raise RuntimeError("Handy: Gerät lehnt ab (HTTP 404)")
orig_call, h.pc_call = h.pc_call, _ziel404
h._ph = orig_ph
try:
    asyncio.run(h._ph(PH, "lan_radio", {}))
    check(False, "404 verständlich")
except ValueError as exc:
    check("kein Meshtastic oder ThinkKira" in str(exc), f"404 verständlich: {exc}")
h.pc_call = orig_call

# ---- Suche schlägt nur vor, Entferntes kommt nicht wieder, ein Gerät = ein Eintrag (Liste wuchs bei Sven von 7 auf 11) ----
CHIP = "00112233445566778899aabbccddeeff"
BLE = h._esp_ble_von_chip(CHIP)
funde = [{"typ": "thinkkira", "modell": "m5", "name": "M5Nr1", "adresse": "10.0.0.21"},
         {"typ": "thinkkira", "modell": "sx", "name": "SXNr1", "adresse": "10.0.0.99"},
         {"typ": "thinkkira", "modell": "sx", "name": "SXNeu", "adresse": "10.0.0.40"},
         {"typ": "wled", "name": "Regal", "adresse": "10.0.0.50", "mac": "aabbccddee01"},
         {"typ": "meshtastic", "name": "TKG1_8782", "verbindung": "ble", "ble": BLE, "mac": BLE, "bruecke": "ha"}]
async def _scan(dev, action, args, timeout=30.0):
    return {"geraete": [dict(f) for f in funde], "netze": ["10.0.0.0/24"], "ha": True}
orig, h._esp_pc = h._esp_pc, _scan
h._esp_store([]); h._kv_set("esp_entfernt", []); h._kv_set("esp_vorschlaege", [])
gat = h.esp_upsert({"typ": "thinkkira", "modell": "gat", "name": "GATNr1", "verbindung": "usb", "port": "ha:/dev/x", "chip_id": CHIP})
h.esp_upsert({"typ": "thinkkira", "modell": "m5", "name": "M5Nr1", "adresse": "10.0.0.21"})
sx = h.esp_upsert({"typ": "thinkkira", "modell": "sx", "name": "SXNr1", "adresse": "10.0.0.22"})
post = lambda **k: cl.post("/j/esp", json=k, headers={"x-jarvis-device": "hud"}).json()
def stand():
    d = cl.get("/j/esp").json()
    return sorted(x["name"] for x in d["geraete"]), sorted(x["name"] for x in d["vorschlaege"])
for _ in range(3):
    msg = post(aktion="suchen")
check(stand() == (["GATNr1", "M5Nr1", "SXNr1"], ["Regal", "SXNeu"]), f"dreimal suchen: Liste wächst nicht, Neues nur als Vorschlag ({stand()})")
check("noch nicht eingetragen" in msg["meldung"] and "SXNeu" in msg["meldung"], f"Meldung: {msg['meldung']}")
check(h._esp_find(sx["id"])["adresse"] == "10.0.0.99", "neue Adresse vom Router landet beim alten Eintrag")
check(h._esp_find(gat["id"])["verbindung"] == "usb", "GAT per Bluetooth gefunden: bleibt der USB-Eintrag")
v = {x["name"]: x["id"] for x in cl.get("/j/esp").json()["vorschlaege"]}
j = post(aktion="uebernehmen", ids=[v["Regal"]])
check(j.get("ok") and stand() == (["GATNr1", "M5Nr1", "Regal", "SXNr1"], ["SXNeu"]), f"Auswahl eintragen ({j})")
rid = next(x["id"] for x in h._esp_list() if x["name"] == "Regal")
post(aktion="loeschen_viele", ids=[rid])
post(aktion="suchen")
d = cl.get("/j/esp").json()
check(stand()[0] == ["GATNr1", "M5Nr1", "SXNr1"] and [x["entfernt"] for x in d["vorschlaege"] if x["name"] == "Regal"] == [True], "Entferntes bleibt weg, Vorschlag ist gekennzeichnet")
h.esp_upsert({"id": rid, "version": "1"})
j = post(aktion="speichern", geraet={"id": rid, "name": "Regal", "adresse": "10.0.0.50"})
check(stand()[0] == ["GATNr1", "M5Nr1", "SXNr1"] and j["id"] == rid, f"laufende Prüfung und Home Assistant legen Entferntes nicht neu an ({j['meldung']})")
post(aktion="speichern", geraet={"name": "Regal", "adresse": "10.0.0.50", "typ": "wled"})
check("Regal" in stand()[0] and not h._esp_war_entfernt({"adresse": "10.0.0.50"}), "selbst wieder eintragen geht")
asyncio.run(h.esp_scan("hud", thinkkira=True))
check("SXNeu" in stand()[0], "Suche im ThinkKira-Programm trägt erkannte ThinkKira ein")
post(aktion="loeschen", id=next(x["id"] for x in h._esp_list() if x["name"] == "SXNeu"))
asyncio.run(h.esp_scan("hud", thinkkira=True))
check("SXNeu" not in stand()[0], "aber keine, die entfernt wurden")
h.esp_upsert({"typ": "meshtastic", "name": "TKG1_8782", "verbindung": "ble", "ble": BLE, "mac": BLE, "bruecke": "ha"})
h.esp_upsert({"typ": "esp", "fremd": True, "name": "Shelly Web Admin", "adresse": "10.0.0.61"})
g = {x["name"]: x for x in cl.get("/j/esp").json()["geraete"]}
check(g["TKG1_8782"].get("doppelt") == "GATNr1" and not g["GATNr1"].get("doppelt") and g["Shelly Web Admin"].get("fremd_text"), "Altlasten zum Aufräumen markiert")
# GAT an der Brücke entfernt: nur noch Vorschlag, sonst käme es alle 15 s wieder
post(aktion="loeschen_viele", ids=[gat["id"], g["TKG1_8782"]["id"]])
async def _gat(*_a, **_k):
    return {"geraete": [{"port": "/dev/x", "modell": "gat", "id": CHIP, "name": "GATNr1"}]}
o2, h._esp_pc_only, o3, h._esp_ha_list = h._esp_pc_only, _gat, h._esp_ha_list, lambda: ["ha-1"]
o4, h._esp_is_ha = h._esp_is_ha, lambda b: True
h._tka_knoten_t[0] = 0
asyncio.run(h._tka_knoten_geraete())
check("GATNr1" not in stand()[0] and "GATNr1" in stand()[1], f"entferntes GAT an der Brücke: nur Vorschlag ({stand()})")
post(aktion="uebernehmen", ids=[x["id"] for x in cl.get("/j/esp").json()["vorschlaege"] if x["name"] == "GATNr1"])
h._tka_knoten_t[0] = 0
asyncio.run(h._tka_knoten_geraete())
check(stand()[0].count("GATNr1") == 1, "wieder eingetragen: einmal da")
h._esp_pc_only, h._esp_ha_list, h._esp_is_ha, h._esp_pc = o2, o3, o4, orig

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
