"""Werte von Home Assistant ohne HUD: Server holt sie über die HA-API (Attrappe), Integration meldet sie selbst,
Geräte-Fenster zeigt Art "Home Assistant", Namen "null" verschwinden, Sprache ("Auslastung von Home Assistant").

Aufruf: python tests/ha_werte_test.py
"""
import asyncio
import os
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-ha-werte-"))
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


HA = "homeassistant-jshvzgpw"
STATES = [
    {"entity_id": "sensor.system_monitor_prozessornutzung", "state": "12.5"},
    {"entity_id": "sensor.system_monitor_speichernutzung", "state": "41.2"},
    {"entity_id": "sensor.system_monitor_massenspeichernutzung", "state": "63.0"},
    {"entity_id": "sensor.system_monitor_massenspeichernutzung_media", "state": "99.0"},
    {"entity_id": "sensor.system_monitor_letzter_systemstart", "state": "2026-12-12T10:00:00+00:00"},
    {"entity_id": "light.wohnzimmer", "state": "unavailable"},
    {"entity_id": "update.home_assistant_core_update", "state": "on"},
]
REG = [
    {"entity_id": "sensor.system_monitor_prozessornutzung", "platform": "systemmonitor", "translation_key": "processor_use"},
    {"entity_id": "sensor.system_monitor_speichernutzung", "platform": "systemmonitor", "translation_key": "memory_use_percent"},
    {"entity_id": "sensor.system_monitor_massenspeichernutzung", "platform": "systemmonitor", "translation_key": "disk_use_percent"},
    {"entity_id": "sensor.system_monitor_massenspeichernutzung_media", "platform": "systemmonitor", "translation_key": "disk_use_percent"},
    {"entity_id": "sensor.system_monitor_letzter_systemstart", "platform": "systemmonitor", "translation_key": "last_boot"},
    {"entity_id": "light.wohnzimmer", "platform": "hue"},
]
ha_calls: list[str] = []


async def fake_ha_req(method, path, body=None, timeout=15.0):
    ha_calls.append(path)
    if path == "config":
        return {"version": "2026.12.2", "location_name": "Zuhause", "state": "RUNNING", "components": ["hue", "hue.light", "mqtt"]}
    if path == "states":
        return STATES
    raise RuntimeError("unerwartet " + path)


async def fake_ha_ws(msg, timeout=20.0):
    if msg["type"] == "config/entity_registry/list":
        return REG
    if msg["type"] == "supervisor/api":
        return {"/host/info": {"hostname": "homeassistant", "operating_system": "Home Assistant OS 16.3", "disk_total": 116.0, "disk_used": 29.0},
                "/core/stats": {"cpu_percent": 3.4, "memory_percent": 9.1, "memory_usage": 734003200},
                "/os/info": {"version": "16.3", "board": "generic-x86-64", "update_available": True, "version_latest": "16.4"},
                "/info": {"supervisor": "2026.12.1", "hassos": "16.3", "arch": "amd64"}}[msg["endpoint"]]
    raise RuntimeError("unerwartet")


h.ha_req, h.ha_ws = fake_ha_req, fake_ha_ws
h._secrets_load = lambda: {"ha_url": "http://ha.local:8123", "ha_token": "x"}

# ---- Server holt die Werte selbst ----
st = asyncio.run(h._ha_sys_stats(force=True))
check(st.get("app") == "ha" and st.get("ha_version") == "2026.12.2", f"HA-Version aus /api/config ({st.get('ha_version')})")
check(st.get("cpu") == 12.5 and st.get("ram_percent") == 41.2, "CPU/RAM aus den Systemmonitor-Sensoren")
check(st.get("disk_percent") == 63.0, f"Speicher von der Hauptplatte, nicht von /media ({st.get('disk_percent')})")
check(st.get("uptime_s", 0) > 86400, "Laufzeit aus letztem Systemstart")
check(st.get("entitaeten") == 7 and st.get("nicht_verfuegbar") == 1 and st.get("updates") == 1, "Entitäten, nicht verfügbar, offene Updates")
check(st.get("host") == "homeassistant" and st.get("installation") == "Home Assistant OS" and st.get("os_update") == "16.4", "Supervisor: Host, Installation, OS-Update")
check(st.get("ha_cpu") == 3.4 and st.get("ha_ram_mb") == 700, f"HA-Kern CPU/RAM ({st.get('ha_cpu')}, {st.get('ha_ram_mb')})")
check(st.get("integrationen") == 2, "Integrationen gezählt (ohne Plattformen)")

# Ohne Systemmonitor: Supervisor-Werte reichen
h._HA_SYS["sm"], h._HA_SYS["reg_t"] = {}, time.time()
st2 = asyncio.run(h._ha_sys_stats(force=True))
check(st2.get("cpu") == 3.4 and st2.get("disk_percent") == 25.0, f"ohne Systemmonitor: CPU vom Kern, Platte vom Host ({st2.get('cpu')}, {st2.get('disk_percent')})")
h._HA_SYS["reg_t"] = 0

# Zwischenspeicher: zweiter Aufruf fragt HA nicht neu
n = len(ha_calls)
asyncio.run(h._ha_sys_stats())
check(len(ha_calls) == n, "30 s Zwischenspeicher (keine HA-Abfrage je Fenster-Aktualisierung)")

from fastapi.testclient import TestClient  # noqa: E402

with TestClient(h.app) as cl:
    cl.get("/j/poll", params={"since": 0, "mode": "ha", "art": "ha", "name": "Home Assistant"}, headers={"X-Jarvis-Device": HA})
    cl.get("/j/poll", params={"since": 0, "name": "null"}, headers={"X-Jarvis-Device": "pc-abc123"})
    h._HA_SYS["t"] = 0
    ds = {d["id"]: d for d in cl.get("/j/devices").json()["devices"]}
    d = ds[HA]
    check(d["is_ha"] and d["stats"].get("app") == "ha", "Geräte-Liste: HA ist als Home Assistant markiert")
    check(d["stats_ago"] is not None and d["stats"].get("cpu") == 12.5, "Geräte-Liste: HA hat Werte, obwohl kein HUD sie meldet")
    check(ds["pc-abc123"]["name"] == "pc-abc123" and ds["pc-abc123"]["own_name"] == "", f"Name \"null\" wird nicht gezeigt ({ds['pc-abc123']['name']})")
    check(all(x["name"].lower() != "null" for x in h._devices_list()), "auch nicht in der Liste „online“")

    # Integration meldet selbst: dann keine HA-Abfrage
    r = cl.post("/j/device-stats", json={"app": "ha", "quelle": "Jarvis-Integration", "ha_version": "2026.12.2", "cpu": 7.0,
                                         "integration_version": "1.3.0"}, headers={"X-Jarvis-Device": HA})
    check(r.status_code == 200, "Integration meldet Werte an /j/device-stats")
    n = len(ha_calls)
    h._HA_SYS["t"] = 0
    d = {x["id"]: x for x in cl.get("/j/devices").json()["devices"]}[HA]
    check(d["stats"].get("cpu") == 7.0 and d["stats"].get("quelle") == "Jarvis-Integration" and len(ha_calls) == n,
          "frische Integrations-Werte gehen vor, keine extra HA-Abfrage")

    # ---- Sprache ----
    h._devices[HA]["stats_ts"] = time.time() - 300  # Integration alt -> HA-API
    r = asyncio.run(h.TOOLS["geraet_werte"]["fn"]({"geraet": "Home Assistant"}, {"dev": "handy-1"}))
    check("CPU 12 %" in r.get("text", "") or "CPU 13 %" in r.get("text", ""), f"Werkzeug geraet_werte: {r.get('text', r)[:120]}")
    check("2026.12.2" in r["text"] and "Speicher 63 %" in r["text"], "Satz nennt Version und Speicher")
    for q in ["Wie ist die Auslastung von Home Assistant?", "Welche Version hat HA?", "Werte von Home Assistant"]:
        check(bool(h._NF_HA_SYS.search(q.lower())), f"Sprache erkannt: „{q}“")
    for q in ["Zeig mir die Werte vom Puls in Home Assistant", "Trag in HA meine Werte ein", "Schalte das Licht an"]:
        check(not h._NF_HA_SYS.search(q.lower()), f"nicht verwechselt: „{q}“")

    # HA nicht eingerichtet: verständliche Meldung
    h._secrets_load = lambda: {}
    h._devices[HA]["stats"], h._devices[HA]["stats_ts"] = {}, 0
    k = h._kv_get("devices_known", {})
    k[HA]["stats_ts"] = time.time() - 600  # letzte gesicherte Werte sind alt
    h._kv_set("devices_known", k)
    r = asyncio.run(h.TOOLS["geraet_werte"]["fn"]({"geraet": "HA"}, {"dev": "handy-1"}))
    msg = r.get("fehler") or r.get("text") or ""
    check("nicht eingerichtet" in msg and "Werte sind von" in msg, f"ohne HA-Zugang: alte Werte mit Hinweis ({msg[-90:]})")
    k = h._kv_get("devices_known", {})
    k[HA].pop("stats", None)
    h._kv_set("devices_known", k)
    r = asyncio.run(h.TOOLS["geraet_werte"]["fn"]({"geraet": "HA"}, {"dev": "handy-1"}))
    check("nicht eingerichtet" in (r.get("fehler") or ""), f"ohne HA-Zugang und ohne alte Werte klare Meldung ({r.get('fehler')})")

# ---- Integration: Auswertung von /proc ohne Zusatzpakete ----
for m in ("homeassistant", "homeassistant.const", "homeassistant.core"):
    sys.modules.setdefault(m, types.ModuleType(m))
sys.modules["homeassistant.const"].__version__ = "2026.12.2"
sys.modules["homeassistant.core"].HomeAssistant = object
sys.path.insert(0, str(ROOT / "custom_components" / "jarvis"))
import systemwerte as sw  # noqa: E402

check(sw.cpu_percent((100, 1000), (150, 1100)) == 50.0, "CPU-Auslastung aus zwei /proc/stat-Messungen")
mi = sw.parse_meminfo("MemTotal:       8000000 kB\nMemFree:  100 kB\nMemAvailable:   2000000 kB\n")
check(mi == {"ram_percent": 75.0, "ram_total_gb": 7.6, "ram_used_gb": 5.7}, f"RAM aus /proc/meminfo ({mi})")
rs = sw.read_system(str(tmp))
check("disk_percent" in rs and ("uptime_s" in rs or not Path("/proc/uptime").exists()), f"read_system liefert Speicher + Laufzeit ({sorted(rs)})")
print("FERTIG" if not fehler else f"{len(fehler)} FEHLER")
sys.exit(1 if fehler else 0)
