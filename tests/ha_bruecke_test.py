"""Home Assistant als Brücke zu ESP-/ThinkKira-Geräten: Server wählt HA (angeschlossen über HA, kein PC), Bluetooth (GAT),
USB am HA-Rechner ("ha:/dev/…"), Suche mit Bluetooth-Funden, Befehle und Einstellungen über HA.

Home Assistant ist eine Attrappe: pc_call antwortet wie die Jarvis-Integration (bruecke.py) mit einem nachgebauten
Meshtastic/ThinkKira-Gerät. Aufruf: python tests/ha_bruecke_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-ha-br-"))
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


h._esp_pip("meshtastic", "meshtastic")
from meshtastic.protobuf import admin_pb2, mesh_pb2  # noqa: E402

HA = "homeassistant-abcd1234"
GAT = "C0:FF:EE:00:12:34"
MY = 0x1234ABCD
calls: list[tuple[str, str, dict]] = []


def _fr(**kw) -> str:
    f = mesh_pb2.FromRadio()
    for k, v in kw.items():
        if k == "my_info":
            f.my_info.my_node_num = v
        elif k == "fw":
            f.metadata.firmware_version = v
        elif k == "user":
            f.node_info.num = MY
            f.node_info.user.long_name, f.node_info.user.short_name = v
        elif k == "lora":
            f.config.lora.region = v
        elif k == "bluetooth":
            f.config.bluetooth.enabled = v
        elif k == "antwort":
            f.packet.decoded.portnum = h.TK_PORT
            f.packet.decoded.payload = v.encode()
    return base64.b64encode(f.SerializeToString()).decode()


admin_seen: list = []


def fake_device(puts: list[str]) -> list[str]:
    """Nachgebautes ThinkKira GAT: want_config -> Info, Befehl auf Port 287 -> Antwort, Admin -> merken."""
    out = []
    for p in puts:
        tr = mesh_pb2.ToRadio()
        tr.ParseFromString(base64.b64decode(p))
        if tr.WhichOneof("payload_variant") == "want_config_id":
            out += [_fr(my_info=MY), _fr(fw="2.6.11.kira"), _fr(user=("ThinkKira GAT", "GAT")), _fr(lora=3), _fr(bluetooth=True)]
        elif tr.packet.decoded.portnum == h.TK_PORT:
            out.append(_fr(antwort="i|gat|0.9.6|" + tr.packet.decoded.payload.decode()))
        elif tr.packet.decoded.portnum == 6:
            am = admin_pb2.AdminMessage()
            am.ParseFromString(tr.packet.decoded.payload)
            admin_seen.append(am)
    return out


async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
    target = target or h._pc_target(dev)
    calls.append((target, action, args))
    if target == HA:
        if action == "ble_list":
            return {"geraete": [{"name": "ThinkKira GAT 1234", "adresse": GAT, "rssi": -61}]}
        if action == "usb_list":
            return {"ports": [{"port": "/dev/serial/by-id/usb-GAT", "beschreibung": "nRF52 USB", "vid": "239a", "pid": "8029"}]}
        if action == "tk_raw":
            return {"frames_b64": fake_device(args.get("senden_b64") or [])}
        if action == "lan_radio":
            return {"frames": fake_device(args.get("put_b64") or [])}
        if action == "lan_knock":
            return {"offen": {}, "lebt": [], "arp": {}, "mdns": {}, "geprueft": 254,
                    "netze": [{"name": "eth0", "ip": "192.168.1.5", "netz": "192.168.1.0/24", "hotspot": False}]}
        if action == "lan_http":
            return {"antworten": [{"status": 0, "fehler": "zu"} for _ in args["anfragen"]]}
        if action == "tk_bruecke":
            if args["aktion"] == "update":
                return {"job": "a1"}
            if args["aktion"] == "job":
                return {"id": "a1", "fertig": True, "ok": True, "prozent": 100, "meldung": "Fertig", "log": "x"}
            return {"geraete": [{"id": "ab12" * 8, "modell": "gat", "name": "GAT Küche", "kurz": "GAT", "version": "0.9.17",
                                 "port": "/dev/serial/by-id/usb-GAT", "dev": "/dev/ttyACM0"}], "code": "123456", "kunden": []}
        return {"fehler": "unbekannt " + action}
    if action == "esp_usb_list":
        return {"ports": [{"port": "COM5", "beschreibung": "CP210x"}]}
    if action == "tk_cmd":
        return {"antworten": ["i|pc"], "geraet": {}, "ueber": "PC"}
    return {"fehler": "PC: unerwartet " + action}


h.pc_call = fake_pc_call
from fastapi.testclient import TestClient  # noqa: E402

with TestClient(h.app) as cl:
    hd = {"X-Jarvis-Device": HA}
    r = cl.get("/j/poll", params={"since": 0, "mode": "ha", "art": "ha", "name": "Home Assistant"}, headers=hd)
    check(r.status_code == 200, "Home Assistant meldet sich wie ein HUD an (/j/poll mode=ha)")
    r = cl.post("/j/esp", json={"aktion": "bruecke", "netze": [{"name": "eth0", "ip": "192.168.1.5", "netz": "192.168.1.0/24"}]}, headers=hd)
    check(r.json().get("ok"), "Home Assistant meldet sein Heimnetz")
    check(h._esp_ha_list() == [HA], "Brücke erkannt")
    check(h._esp_phone_list() == [], "Home Assistant zählt nicht als Handy")
    check(h._esp_ha_for("192.168.1.77") == HA and h._esp_ha_for("10.0.0.2") == "", "Adresse im HA-Netz wird HA zugeordnet")
    j = cl.get("/j/esp").json()
    check(len(j.get("ha_bruecke") or []) == 1 and j["ha_bruecke"][0]["netze"][0]["netz"] == "192.168.1.0/24", "Fenster sieht die HA-Brücke")
    check(h._esp_pc_online(), "Brücke zählt als online (Nachprüfen im Hintergrund läuft)")

    # ---- in HA angeschlossen: GAT per Bluetooth taucht in Jarvis auf ----
    r = cl.post("/j/esp", json={"aktion": "speichern", "geraet": {"name": "GAT Sven", "verbindung": "ble", "ble": GAT, "mac": GAT,
                                                                   "bruecke": "ha", "quelle": "Home Assistant", "typ": "thinkkira", "modell": "gat"}}).json()
    check(r.get("ok") and r.get("id"), f"Gerät aus HA gespeichert: {r}")
    x = h._esp_find(r["id"])
    check(x.get("bruecke") == "ha" and x.get("verbindung") == "ble" and x.get("modell") == "gat", "Brücke + Bluetooth werden gemerkt")
    check(h._tk_args(x).get("bruecke") == "ha", "Werkzeug-Aufträge tragen die Brücke mit")
    check(h._tk_link_weg(x) == "Bluetooth über Home Assistant", f"Konfigurator nennt den Weg ({h._tk_link_weg(x)})")

    # ---- Befehle über HA per Bluetooth ----
    calls.clear()
    st = asyncio.run(h.esp_status("hud", x))
    check(st.get("online") and any(c[0] == HA and c[1] == "tk_raw" and c[2].get("ble") == GAT for c in calls),
          f"Status per Bluetooth über HA ({st.get('fehler', '')})")
    check(any(a.startswith("i|gat") for a in st.get("antworten") or []), "ThinkKira-Antwort kommt zurück")
    x = h._esp_find(x["id"])

    r = asyncio.run(h._esp_pc("hud", "tk_cfg", {**h._tk_args(x), "aktion": "lesen"}, 30))
    check(r.get("ueber") == "Home Assistant" and r.get("localConfig", {}).get("lora", {}).get("region") == "EU_868",
          f"Einstellungen lesen über HA ({r.get('localConfig')})")
    admin_seen.clear()
    r = asyncio.run(h._esp_pc("hud", "tk_cfg", {**h._tk_args(x), "aktion": "setzen", "feld": "bluetooth.mode", "wert": "NO_PIN"}, 30))
    check("über Home Assistant" in r.get("meldung", "") and admin_seen and admin_seen[-1].set_config.bluetooth.mode == 2 and admin_seen[-1].set_config.bluetooth.enabled,
          f"Einstellung setzen über HA: {r.get('meldung')}")

    # Werkzeug-Rahmen (Konfigurator im Fenster)
    tr = mesh_pb2.ToRadio()
    tr.want_config_id = 7
    r = asyncio.run(h._esp_pc("hud", "tk_raw", {**h._tk_args(x), "senden_b64": [base64.b64encode(tr.SerializeToString()).decode()]}, 30))
    check(len(r.get("frames_b64") or []) == 5, "Konfigurator-Rahmen gehen über HA durch")

    # ---- PC online: ohne Brücken-Wunsch geht der PC vor, mit "bruecke=ha" bleibt es bei HA ----
    h._devices["pc-1"] = {"seen": time.time(), "mode": "pc", "name": "PC"}
    calls.clear()
    asyncio.run(h._esp_pc("hud", "tk_cmd", {"verbindung": "ble", "ble": "AA:BB:CC:DD:EE:FF", "befehle": ["info"]}, 30))
    check(calls and calls[0][0] == "pc-1", "Bluetooth-Gerät ohne HA-Bindung: PC geht vor")
    calls.clear()
    asyncio.run(h._esp_pc("hud", "tk_cmd", {**h._tk_args(x), "befehle": ["info"]}, 30))
    check(calls and calls[0][0] == HA, "über HA angeschlossenes Gerät: HA bleibt die Brücke, auch mit PC")

    # ---- USB: Anschlüsse von PC und HA zusammen, "ha:" geht an HA ----
    r = asyncio.run(h._esp_pc("hud", "esp_usb_list", {}, 30))
    ports = [p["port"] for p in r.get("ports") or []]
    check("COM5" in ports and "ha:/dev/serial/by-id/usb-GAT" in ports, f"USB-Liste PC + HA ({ports})")
    calls.clear()
    asyncio.run(h._esp_pc("hud", "tk_cmd", {"verbindung": "usb", "port": "ha:/dev/serial/by-id/usb-GAT", "befehle": ["info"]}, 30))
    check(calls and calls[0][0] == HA and calls[-1][2].get("port") == "/dev/serial/by-id/usb-GAT", "USB am HA-Rechner: Auftrag an HA ohne Präfix")
    try:
        asyncio.run(h._esp_pc("hud", "esp_usb_flash", {"port": "ha:/dev/ttyACM0"}, 30))
        check(False, "Flashen an HA müsste abgelehnt werden")
    except ValueError as exc:
        check("Home-Assistant-Rechner" in str(exc), f"Flashen an HA: klare Meldung ({exc})")
    h._devices.pop("pc-1")

    # ---- Suche: Heimnetz + Bluetooth über HA ----
    h._esp_scan_state["laeuft"] = False
    r = asyncio.run(h.esp_scan("hud"))
    check("Bluetooth" in r.get("meldung", "") and r.get("gefunden"), f"Suche über HA: {r.get('meldung')}")
    gat = [y for y in h._esp_list() if (y.get("ble") or "").upper() == GAT]
    check(len(gat) == 1, f"Bluetooth-Fund landet beim schon angeschlossenen Gerät, kein Doppel ({len(gat)})")
    r = asyncio.run(h._esp_pc("hud", "tk_ble_scan", {}, 30))
    check(r.get("geraete") and r["geraete"][0].get("ueber") == "Home Assistant", "Bluetooth-Suche im Fenster zeigt HA-Funde")

    # ---- Brücke weg: verständliche Meldung ----
    h._devices[HA]["seen"] = time.time() - 120
    try:
        asyncio.run(h._esp_pc("hud", "tk_cmd", {**h._tk_args(x), "befehle": ["info"]}, 5))
        check(False, "ohne Brücke müsste es eine Meldung geben")
    except ValueError as exc:
        check("Home Assistant" in str(exc), f"Meldung nennt Home Assistant als Weg ({str(exc)[:80]}…)")

    # ---- GAT am USB von Home Assistant im ThinkKira-Programm von Jarvis ----
    cl.get("/j/poll", params={"since": 0, "mode": "ha", "art": "ha", "name": "Home Assistant"}, headers=hd)  # nach 20 s Stille gälte die Brücke als weg
    alt = cl.post("/j/esp", json={"aktion": "speichern", "geraet": {"name": "ThinkKira GAT562", "verbindung": "usb", "port": "ha:/dev/ttyACM0",
                                                                     "bruecke": "ha", "typ": "thinkkira"}}).json()["id"]
    h.esp_upsert({"name": "GAT am PC", "verbindung": "usb", "port": "COM5", "modell": "gat", "chip_id": "ab12" * 8})
    h._tka_knoten_t[0] = 0
    g = [x for x in cl.get("/j/tk/app/api/geraete").json()["geraete"] if x["weg"] == "usb"]
    check(len(g) == 1 and g[0]["id"] == alt and g[0]["version"] == "0.9.17", f"vorhandener Eintrag übernommen, nicht doppelt ({g})")
    x = h._esp_find(alt)
    check(x["port"] == "ha:/dev/serial/by-id/usb-GAT" and x["modell"] == "gat" and x["chip_id"] == "ab12" * 8, "Anschluss, Modell und Chip-Nummer eingetragen")

    async def neueste(*_a, **_k):
        return "v0.9.18"
    h.tk_latest_tag = neueste
    r = cl.post(f"/j/tk/app/api/g/{alt}/update", json={}).json()
    u = next((a for t, n, a in calls if n == "tk_bruecke" and a["aktion"] == "update"), {})
    check(r.get("job") == "a1" and u.get("tag") == "v0.9.18" and u.get("chip_id") == "ab12" * 8, f"Update über Home Assistant ({r}, {u})")
    r = cl.get("/j/tk/app/api/job/a1").json()
    check(r["fertig"] and r["ok"] and calls[-1][0] == HA, f"Fortschritt aus Home Assistant ({r})")
    try:
        asyncio.run(h._esp_ha_do(HA, "esp_usb_flash", {"verbindung": "usb", "port": "/dev/ttyACM0", "modell": "gat", "datei": "x.uf2"}))
        check(False, "eigene Datei")
    except ValueError as exc:
        check("an den PC" in str(exc), "eigene Datei geht über Home Assistant nicht, mit Hinweis")
    info = {"name": "GAT"}
    h._tk_apply_info(info, {"antworten": ["m|kira|0.9.18"], "geraet": {"hw": "RAK4631", "firmware": "2.8.3.2f2e934"}})
    check(info.get("version") == "0.9.18" and info.get("modell") == "gat", f"GAT zeigt die ThinkKira-Version, nicht die von Meshtastic ({info})")
    m = asyncio.run(h._t_knoten_tk_code({}, {}))["meldung"]
    check("1 2 3 4 5 6" in m and "Home Assistant" in m, "Code zum Koppeln per Sprache")

print("FERTIG" if not fehler else f"{len(fehler)} FEHLER")
sys.exit(1 if fehler else 0)
