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


h._ph = fake(True)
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

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
