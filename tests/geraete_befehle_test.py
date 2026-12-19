"""Geräte-Fenster: Befehle je Gerät (Neustart, Update, beides, Herunterfahren …).

Prüft: welche Knöpfe welche Geräteart bekommt (PC, Knoten, Handy-App mit/ohne Root, Browser, Home Assistant, offline),
die Ausführung am PC (Windows-Befehle als Attrappe), Update folgt dem Server-Stand, HA-Updates/Neustart über die HA-API
(Attrappe, Sicherung wo möglich, Core zuletzt), Sprache ("Starte X neu", "Aktualisiere Home Assistant") und Werkzeuge.

Aufruf: python tests/geraete_befehle_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-geraete-befehle-"))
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


SHA_SRV = "a" * 40
h.VERSION_FILE.parent.mkdir(parents=True, exist_ok=True)
h.VERSION_FILE.write_text(SHA_SRV, encoding="ascii")

# ---- Attrappen: HA, Befehle am PC, Update, Neustart von Jarvis ----
ha_calls: list[tuple[str, dict]] = []
STATES = [
    {"entity_id": "update.home_assistant_core_update", "state": "on", "attributes": {"friendly_name": "Home Assistant Core", "supported_features": 15}},
    {"entity_id": "update.hacs_update", "state": "on", "attributes": {"friendly_name": "HACS", "supported_features": 1}},
    {"entity_id": "update.esphome_update", "state": "off", "attributes": {"friendly_name": "ESPHome"}},
]


async def fake_ha_req(method, path, body=None, timeout=15.0):
    ha_calls.append((path, body or {}))
    if path == "states":
        return STATES
    if path == "config":
        return {"version": "2026.12.2", "state": "RUNNING"}
    return []


async def fake_ha_ws(msg, timeout=20.0):
    ha_calls.append(("ws:" + str(msg.get("endpoint") or msg.get("type")), msg))
    return {}


h.ha_req, h.ha_ws = fake_ha_req, fake_ha_ws
h._secrets_load = lambda: {"ha_url": "http://ha.local:8123", "ha_token": "x"}

cmds: list[list[str]] = []
h._devb_run = lambda cmd, wait=True: (cmds.append(list(cmd)) or (0, ""))
updates: list[str] = []
h._apply_update = lambda sha, why: updates.append(sha) or 3
restarts: list[int] = []
h._restart_self = lambda: restarts.append(1)


class Now:  # threading.Timer sofort ausführen (kein Warten im Test)
    def __init__(self, _t, fn, *a, **k):
        self.fn = fn

    def start(self):
        self.fn()


h.threading.Timer = Now
h.os.name = "nt"  # Windows-Weg des PCs prüfen (die Befehle sind Attrappen)

# pc_call: Auftrag landet direkt im _pc_do des Ziels (so wie das HUD ihn über /local/pc weitergibt)
pc_calls: list[tuple[str, dict]] = []


async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
    pc_calls.append((target, dict(args)))
    if target.startswith("handy"):
        return {"ok": True, "meldung": "App-Antwort " + args["befehl"]}
    # Am Gerät gilt dessen eigener Stand (älter als der Server), nicht die VERSION-Datei des Servers
    srv_cur, h._current_version = h._current_version, lambda: "c" * 40
    try:
        return await asyncio.to_thread(h._pc_do, action, args)
    finally:
        h._current_version = srv_cur


h.pc_call = fake_pc_call

PC, KN, APP, APP_OLD, WEB, HA, OFF = "pc-buero1", "knoten-abc123", "handy-root1", "handy-alt22", "browser-x1", "homeassistant", "pc-weg99"
from fastapi.testclient import TestClient  # noqa: E402

with TestClient(h.app) as cl:
    def poll(dev, **p):
        cl.get("/j/poll", params={"since": 0, **p}, headers={"X-Jarvis-Device": dev})

    poll(PC, mode="pc", name="Büro-PC")
    cl.post("/j/device-stats", json={"app": "pc", "os": "Windows 11 Pro"}, headers={"X-Jarvis-Device": PC})
    poll(KN, mode="pc", art="knoten", name="Pi Wohnzimmer")
    poll(APP, name="Echo Spot")
    cl.post("/j/device-stats", json={"app": "android", "app_api": 20, "root": True}, headers={"X-Jarvis-Device": APP})
    poll(APP_OLD, name="Altes Handy")
    cl.post("/j/device-stats", json={"app": "android", "app_version": "2.0.1"}, headers={"X-Jarvis-Device": APP_OLD})
    poll(WEB, name="Tablet")
    poll(HA, mode="ha", art="ha", name="Home Assistant")
    poll(OFF, mode="pc", name="Laptop")
    h._devices[OFF]["seen"] = time.time() - 600
    h._HA_SYS.update(t=time.time(), stats={"app": "ha", "installation": "Home Assistant OS"}, error="")

    ds = {d["id"]: d for d in cl.get("/j/devices").json()["devices"]}
    ids = lambda dev: [b["id"] for b in ds[dev].get("befehle", [])]  # noqa: E731
    check(ids(PC)[:4] == ["update", "neustart", "update_neustart", "jarvis_neustart"] and "windows_update" in ids(PC) and "sperren" in ids(PC),
          f"PC (Windows): Update, Neustart, beides, Jarvis neu, Windows-Update, Sperren ({ids(PC)})")
    check("herunterfahren" in ids(KN) and "windows_update" not in ids(KN) and "energiesparen" not in ids(KN), f"Knoten: ohne Windows-Knöpfe ({ids(KN)})")
    check(ids(APP) == ["app_update", "app_neustart", "neustart", "neu_laden"], f"App mit Root: App-Update, App neu, Gerät neu, neu laden ({ids(APP)})")
    check(ids(APP_OLD) == ["app_update", "neu_laden"], f"alte App: nur was sie kann ({ids(APP_OLD)})")
    check(ids(WEB) == ["neu_laden"], f"Browser: nur neu laden ({ids(WEB)})")
    check(ids(OFF) == [], "offline: keine Befehle")
    check(ids(HA) == ["ha_update", "update_neustart", "neustart", "ha_neu_laden", "host_neustart"], f"Home Assistant (OS): Updates, Neustart, YAML, Host ({ids(HA)})")
    check(all(b["kritisch"] for b in ds[PC]["befehle"] if b["id"] in ("neustart", "herunterfahren", "update_neustart", "energiesparen"))
          and not any(b["kritisch"] for b in ds[PC]["befehle"] if b["id"] in ("update", "jarvis_neustart", "abbrechen")),
          "Neustart/Herunterfahren fragen vorher, Update nicht")

    # ---- Ausführen am PC ----
    def run(dev, bef):
        return cl.post("/j/geraet-befehl", json={"geraet": dev, "befehl": bef}, headers={"X-Jarvis-Device": APP}).json()

    r = run(PC, "neustart")
    check(r.get("ok") and cmds[-1][:4] == ["shutdown", "/r", "/t", "60"], f"PC neu starten: shutdown /r /t 60 ({cmds[-1] if cmds else '-'}) – {r.get('meldung')}")
    r = run(PC, "abbrechen")
    check(r.get("ok") and cmds[-1] == ["shutdown", "/a"], "Abbrechen: shutdown /a")
    r = run(PC, "herunterfahren")
    check(cmds[-1][:2] == ["shutdown", "/s"], "Herunterfahren: shutdown /s")
    r = run(PC, "update")
    check(updates == [SHA_SRV] and pc_calls[-1][1].get("sha") == SHA_SRV, f"Update folgt dem Server-Stand ({updates}) – {r.get('meldung')}")
    updates.clear()
    r = run(PC, "update_neustart")
    check(cmds[-1][:4] == ["shutdown", "/r", "/t", "120"] and updates == [SHA_SRV], f"Aktualisieren + Neustart: erst Update, Neustart in 2 Min ({r.get('meldung')})")
    r = run(PC, "jarvis_neustart")
    check(restarts == [1], "Jarvis neu starten startet nur Jarvis neu")
    r = run(PC, "windows_update")
    check(any("windowsupdate" in " ".join(c) for c in cmds), "Windows-Update öffnet die Suche")
    r = run(KN, "windows_update")
    check("geht bei" in (r.get("fehler") or ""), f"Knoten: Windows-Update abgelehnt ({r.get('fehler')})")
    r = run(OFF, "neustart")
    check("offline" in (r.get("fehler") or ""), f"offline: klare Meldung ({r.get('fehler')})")
    r = run(APP_OLD, "neustart")
    check("geht bei" in (r.get("fehler") or ""), "alte App: Geräte-Neustart abgelehnt")
    r = run(APP, "update")
    check(pc_calls[-1] == (APP, {"befehl": "app_update", "name": "Echo Spot"}) and r.get("ok"), f"Handy: Update = App-Update ({pc_calls[-1]})")

    # ---- Home Assistant ----
    ha_calls.clear()
    r = run(HA, "update")

    async def warten():
        for _ in range(50):
            await asyncio.sleep(0.02)
    asyncio.run(warten())  # TestClient-Schleife: Aufgabe läuft dort, hier nur kurz warten
    time.sleep(0.5)
    inst = [b for p, b in ha_calls if p == "services/update/install"]
    check(r.get("laeuft") and "2 Update" in r.get("meldung", ""), f"HA: 2 offene Updates erkannt ({r.get('meldung')})")
    check([b.get("entity_id") for b in inst] == ["update.hacs_update", "update.home_assistant_core_update"],
          f"HA: Core zuletzt, ausgeschaltete nicht ({[b.get('entity_id') for b in inst]})")
    check(inst and inst[-1].get("backup") is True and "backup" not in inst[0], "HA: Sicherung nur wo HA sie kann (Core ja, HACS nein)")
    ha_calls.clear()
    r = run(HA, "neustart")
    check(("services/homeassistant/restart", {}) in ha_calls and r.get("ok"), "HA neu starten: homeassistant.restart")
    r = run(HA, "host_neustart")
    check(any(p == "ws:/host/reboot" for p, _ in ha_calls), "HA-Host neu starten über den Supervisor")
    r = run(HA, "neu_laden")
    check(any(p == "services/homeassistant/reload_all" for p, _ in ha_calls), "YAML neu laden: homeassistant.reload_all")

    # ---- Sprache ----
    pc_calls.clear()
    r = asyncio.run(h.phase2_intent("Starte den Büro-PC neu", APP))
    check(r and r.get("handled") and (r.get("confirm") or "Sicher" in str(r) or "?" in str(r.get("say"))) and not pc_calls,
          f"„Starte den Büro-PC neu“ fragt erst nach ({str(r)[:120]})")
    r = asyncio.run(h.phase2_intent("Aktualisiere den Pi Wohnzimmer", APP))
    check(r and r.get("handled") and pc_calls and pc_calls[-1][0] == KN and pc_calls[-1][1]["befehl"] == "update",
          f"„Aktualisiere den Pi Wohnzimmer“ = Jarvis-Update am Knoten ({r and r.get('say')})")
    ha_calls.clear()
    r = asyncio.run(h.phase2_intent("Aktualisiere Home Assistant", APP))
    check(r and r.get("handled") and "Update" in (r.get("say") or ""), f"„Aktualisiere Home Assistant“ = HA-Updates ({r and r.get('say')})")
    check(h._DEVB_NICHT.match("alles") and h._DEVB_NICHT.match("jarvis"), "„Aktualisiere alles“/„Starte Jarvis neu“ bleiben bei den alten Befehlen")
    for q, want in [("neu starten", "neustart"), ("aktualisieren und neu starten", "update_neustart"), ("herunterfahren", "herunterfahren"),
                    ("windows updates", "windows_update"), ("app aktualisieren", "app_update"), ("abbrechen", "abbrechen")]:
        check(h._devb_ids(q) == want, f"Befehl erkannt: „{q}“ -> {h._devb_ids(q)}")

    # ---- Werkzeuge ----
    check(h.TOOLS["geraet_neustart"]["risk"] == "kritisch" and h.TOOLS["geraet_befehl"]["risk"] == "normal", "Werkzeuge: Neustart kritisch, Update normal")
    r = asyncio.run(h.TOOLS["geraet_befehl"]["fn"]({"geraet": "Büro-PC", "befehl": "neustart"}, {"dev": APP}))
    check(r.get("_intern") and "geraet_neustart" in r.get("fehler", ""), "geraet_befehl startet nichts neu (dafür geraet_neustart mit Rückfrage)")
    bereich = next(b for b in h.TOOL_BEREICHE if b[0] == "jgeraete")
    check("geraet_befehl" in bereich[2] and "geraet_neustart" in bereich[2], "Werkzeuge stehen im Bereich Jarvis-Geräte")

html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
check('data-act="devd-cmd"' in html and "DEVCMD" in html and "/j/geraet-befehl" in html, "HUD: Knöpfe im Geräte-Fenster + Ausführung am Handy/Browser")
java = (ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis")
check("public String reboot()" in (java / "MainActivity.java").read_text(encoding="utf-8")
      and '"app_api", 20' in (java / "DeviceInfo.java").read_text(encoding="utf-8"), "App: api 20 mit Neustart (Root) und App neu starten")
print("FERTIG" if not fehler else f"{len(fehler)} FEHLER")
sys.exit(1 if fehler else 0)
