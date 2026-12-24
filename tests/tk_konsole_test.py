"""Gerätekonsole der ThinkKira-Geräte: help/info/status/update über „c|<Befehl>“, roh mit „|“, ältere Firmware.

Gerät ist eine Attrappe. Aufruf: python tests/tk_konsole_test.py
"""
import asyncio
import os
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-tk-konsole-"))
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


GESENDET, ANTWORT = [], {}


async def fake_pc(dev, action, args, timeout=30.0):
    GESENDET.append((args["befehle"], args["warten"]))
    return {"antworten": list(ANTWORT.get(args["befehle"][0], ANTWORT.get("*", [])))}
h._esp_pc = fake_pc


async def fake_latest(x):
    return {"version": "0.9.19"}
h.esp_latest = fake_latest

m5 = {"id": "1", "typ": "thinkkira", "modell": "m5", "name": "Kira M5", "adresse": "10.0.0.5", "verbindung": "wlan"}
gat = {"id": "2", "typ": "thinkkira", "modell": "gat", "name": "Kira GAT", "port": "COM5", "verbindung": "usb"}
los = lambda x, b: asyncio.run(h.esp_control("pc", x, b))  # noqa: E731

ANTWORT["c|status"] = ["i|fremd", "c|Akku\t87 %\nFunk\tEU_868", "c|Live\taus", "c|end"]
r = los(m5, "status")
check(r["antworten"] == ["Akku\t87 %", "Funk\tEU_868", "Live\taus"], f"mehrere Pakete werden eine Liste ({r['antworten']})")
check(r["meldung"] == "Kira M5: Akku: 87 %; Funk: EU_868; Live: aus", f"zum Vorlesen ohne Tabs ({r['meldung']})")
check(GESENDET[-1][0] == ["c|status"], "geht als Konsolenbefehl ans Gerät")

ANTWORT["c|update"] = ["c|Installiert\t0.9.18", "c|end"]
check(los(gat, "update")["antworten"][-1] == "Neueste\t0.9.19", "GAT: neueste Version kommt von Jarvis")
check(GESENDET[-1][1] >= 15, "update wartet länger, das Gerät fragt erst im Internet nach")

ANTWORT["led|1"] = ["LD|1"]
check(los(m5, "led|1")["antworten"] == ["LD|1"] and GESENDET[-1][0] == ["led|1"], "Befehl mit | geht unverändert ans Gerät")
ANTWORT["get"] = ["m|kira|0.9.16"]
check(los(m5, "get")["antworten"] == ["m|kira|0.9.16"], "get bleibt roh")

ANTWORT.clear()
ANTWORT.update({"*": ["err|unbekannter Befehl"], "info": ["i|M5|0.9.15"]})
check(los(m5, "info")["antworten"] == ["i|M5|0.9.15"], "ältere Firmware: info kommt wie bisher")
check("Update" in los(m5, "help")["meldung"], "ältere Firmware: help sagt, dass ein Update hilft")
ANTWORT["*"] = []
check("Keine Antwort" in los(m5, "help")["meldung"], "Gerät antwortet gar nicht")
try:
    los(m5, "  ")
    check(False, "leerer Befehl wird abgelehnt")
except ValueError:
    check(True, "leerer Befehl wird abgelehnt")

print(f"\n{'ALLES OK' if not fehler else str(len(fehler)) + ' FEHLER'}")
sys.exit(1 if fehler else 0)
