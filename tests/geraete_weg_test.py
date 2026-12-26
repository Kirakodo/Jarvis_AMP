"""Geräte, die es nicht (mehr) gibt, tauchen in keiner Liste auf; echte Geräte, die nur offline sind, bleiben.

Aufruf: python tests/geraete_weg_test.py
"""
import asyncio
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
tmp = Path(tempfile.mkdtemp(prefix="hud-geraete-weg-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

h._db_init()
fehler = []
T, jetzt = 86400, time.time()


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


def g(name, first, seen, host, app="android", **x):
    return {"name": name, "first": jetzt - first * T, "seen": jetzt - seen * T, "stats": {"app": app, "host": host, "ram_percent": 20}, "stats_ts": jetzt - seen * T, **x}


# Wie auf Svens Bild: drei Anmeldungen desselben Echo Spot, dazu echte Geräte
KNOWN = {
    "handy-echo1": g("Echo Spot", 7, 6, "Amazon Echo Spot"),
    "null": g("", 5, 4, "Amazon Echo Spot"),
    "handy-echo2": g("Amazon Echo", 5, 2.5, "Amazon Echo Spot"),
    "handy-alt": g("Altes Handy-Jarvis", 40, 20, "samsung SM-S928B"),
    "handy-neu": g("Svens Handy", 19, 3, "samsung SM-S928B"),
    "handy-a": g("Tablet A", 40, 9, "samsung SM-X200"),
    "handy-b": g("Tablet B", 30, 1, "samsung SM-X200"),
    "pc-buero": g("Büro", 30, 12, "BUERO", "pc"),
    "handy-web": g("Browser", 30, 12, "", "browser"),
    "knoten-pi1": g("Pi Keller", 30, 12, "pi", "knoten"),
}
WEG0 = {"null", "handy-alt", "handy-echo1"}
cl = TestClient(h.app)


def listen() -> dict[str, set]:
    return {"Fenster Geräte": {d["id"] for d in cl.get("/j/devices").json()["devices"]},
            "Sprache/KI": {d["id"] for d in h.nf_devices()},
            "Kreis-Design": {d["id"] for d in cl.get("/j/kern").json()["geraete"]},
            "Übersetzer": {d["id"] for d in cl.get("/j/ue/ziele").json()["geraete"]},
            "Standort": {d["id"] for d in h._gs_known_devs()}}


def pruefe(weg, wo):
    for n, ids in listen().items():
        check(ids & set(KNOWN) == set(KNOWN) - weg, f"{wo}: {n} zeigt genau die vorhandenen Geräte (falsch: {(ids & set(KNOWN)) ^ (set(KNOWN) - weg)})")


h._kv_set("devices_known", KNOWN)
h._kv_set("device_names", {"handy-echo1": "Echo Spot"})
pruefe(WEG0, "Neu angemeldet")

h._kv_set("r1_geraete", {"spot": {"name": "Echo Spot", "jarvis": True, "t": jetzt - 1 * T}})  # alter Eintrag ohne "frisch"
pruefe(WEG0 | {"handy-echo2"}, "Echo neu aufgespielt")

check(h._dev_umbau({"t": 5}, "spot_update") == 5 and h._dev_umbau({"t": 5, "frisch": 3}, "spot_einrichten") == 3, "App-Update am Echo gilt nicht als neu aufgespielt")
check(h._dev_umbau({"t": 5}, "spot_t5_einrichten") > jetzt - 5 and h._dev_umbau(None, "r1_flash") > jetzt - 5, "Umbau gilt als neu aufgespielt")

# Alte App schickt "null" als Kennung: kein Gerät
cl.get("/j/poll", headers={"x-jarvis-device": "null"})
cl.post("/j/device-stats", json={"app": "android", "host": "Amazon Echo Spot"}, headers={"x-jarvis-device": "null"})
j = cl.get("/j/poll", headers={"x-jarvis-device": "pc-ich"}).json()
check([d["id"] for d in j["devices"]] == ["pc-ich"], f"„null“ ist nicht unter Geräte online: {j['devices']}")
check(not {"?", "null"} & {d["id"] for d in cl.get("/j/devices").json()["devices"]}, "Kein „Unbekanntes Gerät“ in der Liste")

# Von Hand entfernen: überall weg, nichts gelöscht, beim nächsten Melden zurück
check(cl.delete("/j/devices/pc-buero").json().get("ok"), "Entfernen klappt")
r = asyncio.run(h._t_geraet_ausblenden({"geraet": "Pi Keller"}, {"dev": "pc-ich"}))
check(r.get("ok"), f"Entfernen per Sprache: {r}")
pruefe(WEG0 | {"handy-echo2", "pc-buero", "knoten-pi1"}, "Von Hand entfernt")
check("knoten-pi1" not in {k["id"] for k in h.knoten_list()}, "Entfernter Pi fehlt auch im Fenster Raspberry Pi")
check(h._kv_get("devices_known", {})["pc-buero"]["name"] == "Büro", "Gespeichertes bleibt erhalten")
for d in ("pc-buero", "handy-echo1"):
    cl.get("/j/poll?name=", headers={"x-jarvis-device": d})
pruefe(WEG0 - {"handy-echo1"} | {"handy-echo2", "knoten-pi1"}, "Wieder gemeldet")
check(asyncio.run(h._t_geraet_ausblenden({"geraet": "Büro"}, {"dev": "pc-ich"})).get("fehler"), "Verbundenes Gerät lässt sich nicht per Sprache entfernen")

# Gesperrte bleiben sichtbar, sonst könnte man sie nicht entsperren
h._mod()["banned"]["handy-alt"] = {"ts": jetzt}
check("handy-alt" in {d["id"] for d in cl.get("/j/devices").json()["devices"]}, "Gesperrtes Gerät bleibt zum Entsperren da")

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.stdout.flush()
os._exit(1 if fehler else 0)
