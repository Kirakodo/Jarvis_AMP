"""Cyber-Protokoll Teil 2 „Netz“ (Sven, 14.12.): Netz-Radar, Gerät sperren, Decoy-Netz, Signal-Scanner, Bedrohungs-Feed,
Datenleck-Check. Mit nachgebautem PC, Home Assistant (FRITZ!Box-Schalter), ESP-Liste und Leck-Diensten.
Aufruf: python tests/cyber_netz_test.py
"""
import asyncio
import os
import shutil
import socket
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="cybernetz-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_HUD_PASSWORD": "x", "JARVIS_EVENT_LOG": str(tmp / "events.log"), "JARVIS_DATA_DIR": str(tmp / "data"),
                   "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


CALLS, PCS, PUSH = [], [], []
NETZ = [
    {"ip": "192.168.178.1", "mac": "3C:A6:2F:00:00:01", "name": "fritz", "hersteller": "AVM (FRITZ!Box)", "ports": [53, 80, 443], "router": True, "ich": False},
    {"ip": "192.168.178.20", "mac": "AA:BB:CC:00:00:20", "name": "pc-buero", "hersteller": "", "ports": [445], "router": False, "ich": True},
    {"ip": "192.168.178.30", "mac": "24:0A:C4:00:00:30", "name": "esp-licht", "hersteller": "Espressif (ESP32)", "ports": [80, 6053], "router": False, "ich": False},
]
STATES = [
    {"entity_id": "update.home_assistant_core_update", "state": "on", "attributes": {"title": "Home Assistant Core", "installed_version": "2026.11.1",
                                                                                   "latest_version": "2026.12.0", "friendly_name": "Core-Update"}},
    {"entity_id": "update.hacs", "state": "off", "attributes": {"title": "HACS"}},
    {"entity_id": "device_tracker.handy_fremd", "state": "home", "attributes": {"mac": "de:ad:be:ef:00:40", "ip": "192.168.178.40"}},
]
REG = [{"entity_id": "device_tracker.handy_fremd", "device_id": "d40"},
       {"entity_id": "switch.handy_fremd_internet_access", "device_id": "d40", "unique_id": "DE:AD:BE:EF:00:40_internet_access"}]
KOEDER_TR = []


async def fake_req(method, path, body=None, timeout=15.0):
    CALLS.append((method, path, body))
    return []


async def fake_states(force=False):
    return STATES


async def fake_ws(msg):
    return REG


async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
    PCS.append((action, args))
    if action == "cy_netscan":
        return {"geraete": [dict(g) for g in NETZ], "netze": ["192.168.178.0/24"], "gateway": "192.168.178.1", "ms": 900}
    if action == "cy_signale":
        return {"wlan": [{"ssid": "FRITZ!Box 7590", "bssid": "3C:A6:2F:00:00:01", "signal": 90, "kanal": 6, "auth": "WPA2-Personal"},
                         {"ssid": "Cafe-Gast", "bssid": "11:22:33:44:55:66", "signal": 30, "kanal": 1, "auth": "Offen"}],
                "bluetooth": [{"adresse": "C0:FF:EE:00:00:01", "name": "", "rssi": -60, "tracker": "Apple „Wo ist?“-Tracker (AirTag o. ä.)"},
                              {"adresse": "AA:00:00:00:00:02", "name": "Kopfhörer", "rssi": -70, "tracker": ""}], "fehler": []}
    if action == "cy_koeder":
        tr = list(KOEDER_TR)
        KOEDER_TR.clear()
        return {"laeuft": sorted(args.get("ports") or []) if args.get("an") else [], "treffer": tr, "fehler": []}
    if action == "cy_winupdate":
        return {"updates": [{"titel": "2026-12 Sicherheitsupdate für Windows 11 (KB5050001)", "kb": "KB5050001", "schwere": "Critical"}]}
    if action == "cy_winupdate_start":
        return {"ok": True}
    if action == "cy_fritz":
        return {"ok": True}
    return {"ok": True}


def fake_push(text, title="Jarvis", level="info", url="", kind="sonstiges", quiet=False, actions=None):
    PUSH.append((text, title, kind, actions))
    return True, ""


async def fake_kev():
    return [{"cveID": "CVE-2026-9999", "vendorProject": "Microsoft", "product": "Windows", "vulnerabilityName": "Test-Lücke",
             "dateAdded": "2026-12-10", "requiredAction": "Update einspielen"}]


LECKS = {"sven@example.org": [{"name": "Adobe", "domain": "adobe.com", "datum": "2013-10-04", "daten": ["Passwörter"]}]}


async def fake_leck_mail(mail):
    mail = mail.strip().lower()
    if "@" not in mail:
        raise ValueError("Keine gültige E-Mail-Adresse")
    return {"mail": mail, "lecks": list(LECKS.get(mail, [])), "quelle": "Attrappe"}


h.ha_req, h.ha_states, h.ha_ws, h.pc_call, h.push_app = fake_req, fake_states, fake_ws, fake_pc_call, fake_push
h._ha_ready = lambda s=None: True
h._cy_kev, h.cy_leck_mail = fake_kev, fake_leck_mail
h._esp_list = lambda: [{"id": "e1", "name": "Licht Flur", "version": "1.0"}]
h._esp_public = lambda x: {"update": True, "neueste": "1.2"}
h.asyncio.sleep = (lambda real: (lambda s, *a: real(0)))(h.asyncio.sleep)
L = asyncio.new_event_loop()


def run(coro):
    return L.run_until_complete(coro)


async def say(text, dev="pc1"):
    return await h.phase2_intent(text, dev)


with TestClient(h.app) as cl:
    hd = {"X-Jarvis-Device": "pc1"}
    cl.auth = ("jarvis", "x")
    h._devices["pc1"] = {"seen": time.time(), "mode": "pc", "name": "PC Büro"}

    # 1) Netz-Radar: erster Scan = alles vertraut, Gehirn
    h._devices["pc1"]["seen"] = time.time()  # der PC gilt nur 20 s als da (Windows-CI ist langsam)
    r = run(say("Scanne mein Netz"))
    check(r and r.get("handled") and "3 Geräte online" in r["say"] and "Keine fremden" in r["say"], f"Erster Scan per Sprache ({(r or {}).get('say', '')[:90]})")
    check(not PUSH, "Erster Scan meldet nichts")
    check(h._q("SELECT id FROM facts WHERE ref='cyber:netz'"), "Heimnetz steht im Gehirn")
    # 2) Neues Gerät -> fremd + Push mit Sperren-Knopf
    h._devices["pc1"]["seen"] = time.time()  # der PC gilt nur 20 s als da (Windows-CI ist langsam)
    NETZ.append({"ip": "192.168.178.40", "mac": "DE:AD:BE:EF:00:40", "name": "", "hersteller": "", "ports": [23], "router": False, "ich": False})
    run(h.cy_radar_scan("pc1"))
    check(len(PUSH) == 1 and "fremde" in PUSH[0][0] and any("Sperre" in x["ask"] for x in PUSH[0][3]), "Neues fremdes Gerät -> Push mit Sperren")
    lst = h.cy_radar_liste()
    check([g["ip"] for g in lst if g["fremd"]] == ["192.168.178.40"], "Nur das neue Gerät ist fremd")
    check(lst[0]["router"], "Router steht oben")
    j = cl.get("/j/cyber/netz", headers=hd).json()
    check(len(j["radar"]) == 4 and j["pc"] and j["netz"]["gateway"] == "192.168.178.1", "GET /j/cyber/netz liefert Radar")
    r = run(say("Welche Geräte sind im Netz?"))
    check("Fremd:" in r["say"] and "192.168.178.40" in r["say"], "Sprache nennt das fremde Gerät")

    # 3) Sperren: kritisch -> Rückfrage, dann HA-Schalter der FRITZ!Box
    h._devices["pc1"]["seen"] = time.time()  # der PC gilt nur 20 s als da (Windows-CI ist langsam)
    r = run(say("Sperre das Gerät 192.168.178.40"))
    check(r and r.get("handled") and "?" in r.get("say", ""), f"Sperren fragt nach ({(r or {}).get('say', '')[:70]})")
    res = run(h.tool_run("cyber_sperren", {"geraet": "192.168.178.40"}, {"dev": "pc1", "person": "", "origin": "test"}, confirmed=True))
    check(any(c[1] == "services/switch/turn_off" and c[2]["entity_id"] == "switch.handy_fremd_internet_access" for c in CALLS),
          f"Sperren über HA-Schalter ({res.get('meldung') or res.get('fehler')})")
    check(h.cy_radar_find("192.168.178.40").get("gesperrt"), "Gerät als gesperrt gemerkt")
    res = run(h.tool_run("cyber_sperren", {"geraet": "fritz"}, {"dev": "pc1", "person": "", "origin": "test"}, confirmed=True))
    check("Router" in str(res.get("fehler")), "Router wird nie gesperrt")
    REG.clear()
    res = run(h.tool_run("cyber_sperren", {"geraet": "192.168.178.40", "sperren": "nein"}, {"dev": "pc1", "person": "", "origin": "test"}, confirmed=True))
    check("FRITZ" in str(res.get("fehler")), "Ohne HA-Schalter und Zugang: Hinweis auf FRITZ!Box")
    s = h._secrets_load()
    s.update({"cy_fritz_user": "jarvis", "cy_fritz_pass": "geheim"})
    # Windows sperrt die Datei kurz, wenn sie gerade gelesen wird: Speichern und Lesen versuchen es noch einmal
    P, gesperrt = type(h.SECRETS_FILE), {"replace": 2, "read_text": 0}
    echt = {n: getattr(P, n) for n in gesperrt}

    def zickig(n):
        def f(self, *a, **k):
            if gesperrt[n] > 0 and self.name.startswith("secrets."):
                gesperrt[n] -= 1
                raise PermissionError(13, "Access is denied")
            return echt[n](self, *a, **k)
        return f
    for n in gesperrt:
        setattr(P, n, zickig(n))
    try:
        h._secrets_save(s)
        gesperrt["read_text"] = 2
        check(h._secrets_load().get("cy_fritz_user") == "jarvis", "Zugangsdaten: kurz gesperrte Datei wird trotzdem gespeichert und gelesen")
    finally:
        for n in gesperrt:
            setattr(P, n, echt[n])
    res = run(h.tool_run("cyber_sperren", {"geraet": "192.168.178.40", "sperren": "nein"}, {"dev": "pc1", "person": "", "origin": "test"}, confirmed=True))
    fritz = [p[1] for p in PCS if p[0] == "cy_fritz"]      # dazwischen fragen Hintergrund-Schleifen den PC auch nach anderem
    check(bool(fritz) and fritz[-1]["sperren"] is False and "wieder" in str(res.get("meldung")), f"Freigeben über TR-064 am PC ({res})")
    j = cl.get("/j/cyber/netz", headers=hd).json()
    check(j["fritz"]["pass"] is True and "geheim" not in str(j), "FRITZ!Box-Passwort bleibt geheim")

    # 4) Vertrauen + Name
    h._devices["pc1"]["seen"] = time.time()  # der PC gilt nur 20 s als da (Windows-CI ist langsam)
    r = cl.post("/j/cyber/netz", json={"aktion": "name", "id": "DE:AD:BE:EF:00:40", "name": "Handy Gast"}, headers=hd).json()
    r = cl.post("/j/cyber/netz", json={"aktion": "vertraut", "id": "DE:AD:BE:EF:00:40", "an": True}, headers=hd).json()
    g = h.cy_radar_find("Handy Gast")
    check(g and not g["fremd"], "Gerät umbenannt und vertraut")

    # 5) Decoy-Netz
    h._devices["pc1"]["seen"] = time.time()  # der PC gilt nur 20 s als da (Windows-CI ist langsam)
    PUSH.clear()
    r = run(say("Köder an"))
    check(r and "Decoy-Netz läuft" in r.get("say", "") and h.cy_koeder_conf()["an"], f"„Köder an“ ({(r or {}).get('say', '')[:70]})")
    KOEDER_TR.append({"t": time.time(), "ip": "192.168.178.40", "port": 2323, "art": "telnet", "daten": "root"})
    h._devices["pc1"]["seen"] = time.time()  # „Köder an“ kann am Windows-CI über 20 s dauern
    run(h.cy_koeder_sync("pc1"))
    # Der Hintergrund-Abgleich (_cy2_start, alle 60 s im TestClient-Thread) kann den Treffer gleichzeitig abholen;
    # dann kommt der Push von dort, ggf. etwas später. Kurz warten statt Wettlauf (war auf CI zufällig rot).
    for _ in range(50):
        if any(p[1] == "Jarvis Decoy" and "Handy Gast" in p[0] for p in PUSH):
            break
        time.sleep(0.2)
    check(any(p[1] == "Jarvis Decoy" and "Handy Gast" in p[0] for p in PUSH), "Köder-Treffer -> Alarm-Push mit Gerätename")
    r = run(say("Hat jemand die Köder angefasst?"))
    check("1 Zugriff" in r.get("say", ""), "Sprache: Zugriffe")
    r = cl.post("/j/cyber/koeder/treffer", json={"treffer": [{"ip": "192.168.178.99", "port": 8081, "art": "web"}]}, headers=hd).json()
    check(r.get("neu") == 1 and len(h.cy_koeder_treffer()) == 2, "PC meldet Treffer im Hintergrund")
    # echte Köder am „PC“ (lokal): Port öffnen, verbinden, Passwort maskiert
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    out = h._cy_pc_koeder({"an": True, "ports": [port]})
    check(out["laeuft"] == [port], f"Köder lauscht lokal auf {port}")
    c = socket.create_connection(("127.0.0.1", port), 2)
    c.sendall(b"GET /?user=a&pass=hunter2 HTTP/1.0\r\n\r\n")
    data = c.recv(400)
    c.close()
    time.sleep(0.3)
    out = h._cy_pc_koeder({"an": True, "ports": [port]})
    check(b"Router Login" in data and out["treffer"] and "pass=***" in out["treffer"][0]["daten"] and "hunter2" not in str(out),
          "Falsche Login-Seite, Treffer mit maskiertem Passwort")
    out = h._cy_pc_koeder({"an": False})
    check(out["laeuft"] == [], "Köder aus")
    r = run(say("Köder aus"))
    check(not h.cy_koeder_conf()["an"], "„Köder aus“")

    # 6) Signal-Scanner
    h._devices["pc1"]["seen"] = time.time()  # der PC gilt nur 20 s als da (Windows-CI ist langsam)
    PUSH.clear()
    r = run(say("Scanne die Signale"))
    check("2 WLAN-Netze" in r["say"] and "Cafe-Gast" in r["say"] and "Tracker" in r["say"], f"Signale per Sprache ({r['say'][:90]})")
    cl.post("/j/cyber/netz", json={"aktion": "wlan_bekannt", "ssid": "FRITZ!Box 7590"}, headers=hd)
    run(h.cy_signale("pc1"))
    sg = h._kv_get("cyber_signale", {})
    check(next(w for w in sg["wlan"] if w["ssid"].startswith("FRITZ"))["bekannt"], "WLAN als bekannt merken")
    for _ in range(2):
        run(h.cy_signale("pc1"))
    tk = h._kv_get("cyber_tracker", {})
    tk["C0:FF:EE:00:00:01"]["erst"] -= 7200
    h._kv_set("cyber_tracker", tk)
    check("schon länger" in h.cy_signale_say(), "Tracker, der länger folgt, wird gemeldet")

    # 7) Bedrohungs-Feed + Beheben
    h._devices["pc1"]["seen"] = time.time()  # der PC gilt nur 20 s als da (Windows-CI ist langsam)
    r = run(say("Prüfe auf Sicherheitslücken"))
    f = h._kv_get("cyber_feed", {})["funde"]
    ids = {x["id"] for x in f}
    check({"update.home_assistant_core_update", "esp:e1", "kev:CVE-2026-9999"} <= ids and any(i.startswith("win:") for i in ids),
          f"Feed: HA, ESP, Windows, CISA ({len(f)} Punkte)")
    check(f[0]["schwere"] == "hoch", "Wichtiges zuerst")
    check("telnet:192.168.178.40" in ids, "Offenes Telnet im Netz wird gemeldet")
    CALLS.clear()
    called = []

    async def fake_tool_run(name, args, ctx, confirmed=False, _prev=h.tool_run):
        if name == "geraet_update":
            called.append(args)
            return {"meldung": "Update läuft."}
        return await _prev(name, args, ctx, confirmed=confirmed)
    h.tool_run = fake_tool_run
    r = run(say("Behebe alle Updates"))
    check(any(c[1] == "services/update/install" for c in CALLS), f"HA-Update installieren ({(r or {}).get('say', '')[:60]})")
    check(called and called[0]["name"] == "Licht Flur", "ESP-Firmware updaten")
    check(any(p[0] == "cy_winupdate_start" for p in PCS), "Windows Update am PC starten")
    j = cl.get("/j/cyber/netz", headers=hd).json()
    check(len(j["feed"]["funde"]) == len(f), "Feed im Fenster")

    # 8) Datenleck
    h._devices["pc1"]["seen"] = time.time()  # der PC gilt nur 20 s als da (Windows-CI ist langsam)
    cl.post("/j/cyber/netz", json={"aktion": "leck_mail", "mail": "Sven@Example.org"}, headers=hd)
    cl.post("/j/cyber/netz", json={"aktion": "leck_mail", "mail": "sauber@example.org"}, headers=hd)
    r = cl.post("/j/cyber/netz", json={"aktion": "leck_mail", "mail": "kaputt"}, headers=hd).json()
    check(r.get("fehler"), "Ungültige Adresse abgelehnt")
    r = run(say("Prüfe meine E-Mails auf Datenlecks"))
    check("sven@example.org: 1 Lecks (Adobe)" in r["say"] and "sauber@example.org: sauber" in r["say"], f"Leck-Check per Sprache ({r['say'][:90]})")
    check(h._q("SELECT id FROM facts WHERE ref='cyber:leck:sven@example.org'"), "Leck steht im Gehirn")
    LECKS["sven@example.org"].append({"name": "Neuseite", "domain": "neu.de", "datum": "2026-12-01", "daten": []})
    PUSH.clear()
    run(h.cy_leck_alle())
    check(PUSH and "Neuseite" in PUSH[0][0], "Neues Leck -> Push")
    r = run(h.tool_run("cyber_datenleck", {"aktion": "hilfe"}, {"dev": "pc1", "person": "", "origin": "test"}))
    check("2 Aufgaben" in str(r.get("meldung")), f"Aufgaben zum Passwort-Wechsel ({str(r.get('meldung'))[:70]})")

    async def fake_pw(pw):
        return 3861493 if pw == "123456" else 0
    h.cy_leck_passwort = fake_pw
    r = cl.post("/j/cyber/netz", json={"aktion": "leck_pw", "pw": "123456"}, headers=hd).json()
    check(r.get("anzahl") == 3861493 and "3.861.493" in r["meldung"], "Passwort-Prüfung")

    # 9) Terminal + Fenster per Sprache + Werkzeug-Bereich
    h._devices["pc1"]["seen"] = time.time()  # der PC gilt nur 20 s als da (Windows-CI ist langsam)
    out = run(h.cy_term("radar", "pc1"))
    check(any("192.168.178.40" in x for x in out), "Terminal: radar")
    out = run(h.cy_term("hilfe", "pc1"))
    check(any("feed" in x for x in out), "Terminal-Hilfe kennt die Netz-Befehle")
    r = run(say("Öffne das Netz-Radar"))
    check(r.get("cyber") == {"tab": "netz"}, "„Öffne das Netz-Radar“ öffnet den Reiter")
    check(h._tb_of("cyber_radar") == "cyber_netz" and h._tb_of("cyber_lockdown") == "cyber", "Werkzeug-Bereiche getrennt")
    r = run(h._t_werkzeuge_bereich({"bereich": "cyber_netz"}, {"dev": "pc1"}))
    check("cyber_radar" in r["werkzeuge"], "werkzeuge_bereich cyber_netz")
    # Ohne PC: verständliche Antwort statt Absturz
    h._devices.pop("pc1")

    async def no_pc(dev, action, args, timeout=25.0, target=""):
        raise RuntimeError("Kein PC verbunden.")
    h.pc_call = no_pc
    r = run(say("Scanne mein Netz", "handy"))
    check(r and "PC" in r.get("say", ""), f"Ohne PC: Hinweis ({(r or {}).get('say', '')[:80]})")

L.close()
print()
print("alles ok" if not fehler else f"{len(fehler)} FEHLER")
sys.exit(1 if fehler else 0)
