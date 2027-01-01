"""Cyber-Protokoll Teil 1 (Sven, 14.12.): Lockdown, stiller Alarm, Tür-/Fenster-Wache, Ghost-Modus, Stimm-Schlüssel,
Dead-Man-Switch, Hacker-Terminal. Mit nachgebautem Home Assistant, PC, Kameras, Mail und SMS. Aufruf: python tests/cyber_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="cyber-"))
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
from fastapi.responses import Response  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


# ---- Attrappen: Home Assistant, PC, Kameras, Mail, SMS, Push ----
CALLS, PCS, MAILS, SMS, PUSH = [], [], [], [], []
STATES = [
    {"entity_id": "cover.wohnzimmer", "state": "open", "attributes": {"friendly_name": "Rollladen Wohnzimmer"}},
    {"entity_id": "cover.kueche", "state": "open", "attributes": {"friendly_name": "Rollladen Küche"}},
    {"entity_id": "lock.haustuer", "state": "unlocked", "attributes": {"friendly_name": "Haustür-Schloss"}},
    {"entity_id": "binary_sensor.fenster_bad", "state": "on", "attributes": {"friendly_name": "Fenster Bad", "device_class": "window"}},
    {"entity_id": "binary_sensor.haustuer", "state": "off", "attributes": {"friendly_name": "Haustür", "device_class": "door"}},
    {"entity_id": "binary_sensor.flur_bewegung", "state": "off", "attributes": {"friendly_name": "Flur", "device_class": "motion"}},
    {"entity_id": "light.kueche", "state": "off", "attributes": {"friendly_name": "Küche"}},
]


async def fake_req(method, path, body=None, timeout=15.0):
    CALLS.append((method, path, body))
    return []


async def fake_states(force=False):
    return STATES


async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
    PCS.append((action, target))
    return {"ok": True}


async def fake_cams(fresh=False):
    return [{"id": "cam1", "name": "Einfahrt", "kind": "http"}, {"id": "cam2", "name": "Garten", "kind": "http"}]


async def fake_snap(cid, fps=None, w=None):
    return Response(b"\xff\xd8" + b"x" * 500, media_type="image/jpeg")


def fake_mail(to, subject, body, *a, **kw):
    MAILS.append((to, subject, body))
    return {"ok": True}


async def fake_sms(nummer, text):
    SMS.append((nummer, text))
    return True, "Attrappe"


def fake_push(text, title="Jarvis", level="info", url="", kind="sonstiges", quiet=False, actions=None):
    PUSH.append((text, title, kind, actions))
    return True, ""


h.ha_req, h.ha_states, h.pc_call, h._cams_all = fake_req, fake_states, fake_pc_call, fake_cams
h._cy_prev_cam_snap = fake_snap
h._mail_send_sync, h._cy_sms_to, h.push_app = fake_mail, fake_sms, fake_push
h._ha_ready = lambda s=None: True
L = asyncio.new_event_loop()


def run(coro):
    r = L.run_until_complete(coro)
    L.run_until_complete(asyncio.sleep(0.05))  # nebenher gestartete Aufgaben (Vertrauensperson) fertig laufen lassen
    return r


async def say(text, dev="pc1"):
    return await h.phase2_intent(text, dev)


with TestClient(h.app) as cl:
    hd = {"X-Jarvis-Device": "pc1"}
    cl.auth = ("jarvis", "x")
    h._devices["pc1"] = {"seen": time.time(), "mode": "pc", "name": "PC Büro", "wake": True}
    h._devices["pc2"] = {"seen": time.time(), "mode": "pc", "name": "Laptop"}
    h._devices["kn"] = {"seen": time.time(), "mode": "pc", "art": "knoten", "name": "Pi"}

    # 1) Sprache: Lockdown auslösen
    r = run(say("Protokoll Lockdown"))
    check(r and r.get("handled") and "Lockdown aktiv" in r["say"], f"„Protokoll Lockdown“ löst aus ({(r or {}).get('say', '')[:80]})")
    check(sorted(t for a, t in PCS if a == "lock") == ["pc1", "pc2"], "Beide PCs gesperrt, Knoten nicht")
    check(any(c[1] == "services/cover/close_cover" and set(c[2]["entity_id"]) == {"cover.wohnzimmer", "cover.kueche"} for c in CALLS),
          "Alle Rollläden schließen")
    check(any(c[1] == "services/lock/lock" and c[2]["entity_id"] == ["lock.haustuer"] for c in CALLS), "Schloss abschließen")
    ld = h._cy_ld()
    check(ld.get("an") and len(ld.get("fotos") or []) == 2, f"Lockdown aktiv, 2 Kamerafotos ({len(ld.get('fotos') or [])})")
    check(any("Fenster Bad" in s["info"] for s in ld["schritte"] if s["name"] == "Türen/Fenster"), "Offenes Fenster wird gemeldet")
    check(any(p[2] == "alarm" and "Lockdown" in p[0] for p in PUSH), "Alarm-Push an App + Uhr")
    f = ld["fotos"][0]["datei"]
    check(cl.get(f"/j/cyber/foto/{ld['id']}/{f}", headers=hd).status_code == 200, "Foto über /j/cyber/foto abrufbar")
    check(cl.get(f"/j/cyber/foto/{ld['id']}/..%2Fsecrets.json", headers=hd).status_code in (400, 404), "Foto-Pfad bleibt im Ordner")
    check(h._q("SELECT id FROM facts WHERE source='Cyber-Protokoll' AND ref LIKE 'cyber:lockdown:%'"), "Lockdown steht im Gehirn")

    for _d in ("pc1", "pc2", "kn"):  # Geräte gelten nur 20 s als da (Windows-CI ist langsam)
        h._devices[_d]["seen"] = time.time()
    # 2) Tür-/Fenster-Wache im Lockdown: Änderungen -> Zeitleiste + Push
    PUSH.clear()
    STATES[4]["state"] = "on"
    STATES[5]["state"] = "on"
    run(h._cy_wache_tick())
    z = [x["text"] for x in h._cy_ld()["zeitleiste"]]
    check(any("Haustür" in x and "geöffnet" in x for x in z), "Haustür geöffnet in der Zeitleiste")
    check(any("Bewegung: Flur" in x for x in z), "Bewegung in der Zeitleiste")
    check(len([p for p in PUSH if p[2] == "alarm"]) == 2, f"Je Änderung ein Push ({len(PUSH)})")
    run(h._cy_wache_tick())
    check(len(PUSH) == 2, "Keine doppelten Meldungen ohne Änderung")
    r = run(say("Welche Fenster sind offen?"))
    check("Fenster Bad" in r["say"] and "Haustür" in r["say"], f"„Welche Fenster sind offen?“ ({r['say'][:90]})")
    r = run(say("Zeig mir die Lockdown-Zeitleiste"))
    check("Lockdown läuft seit" in r["say"], "Zeitleiste per Sprache")

    for _d in ("pc1", "pc2", "kn"):  # Geräte gelten nur 20 s als da (Windows-CI ist langsam)
        h._devices[_d]["seen"] = time.time()
    # 3) Stimm-Schlüssel: Code festlegen, Aufheben nur mit Code
    j = cl.post("/j/cyber", json={"aktion": "code", "neu": "vier sieben eins eins Falke"}, headers=hd).json()
    check("gespeichert" in j.get("meldung", ""), "Code gespeichert")
    check("4711" not in str(h._kv_get("cyber_key")) and "falke" not in str(h._kv_get("cyber_key")).lower(), "Code nicht im Klartext gespeichert")
    r = run(say("Lockdown aufheben"))
    check("Stimm-Schlüssel" in r["say"] and h._cy_ld().get("an"), "Aufheben ohne Code verlangt den Schlüssel")
    r = run(say("Code 1234"))
    check("stimmt nicht" in r["say"] and h._cy_ld().get("an"), "Falscher Code: bleibt im Lockdown")
    r = run(say("Wie wird das Wetter morgen in Berlin und an der Ostsee?"))
    check(not r or "Code" not in str(r.get("say", "")), "Normale Frage wird nicht als Code gewertet")
    r = run(say("Code 4711 Falke"))
    check("aufgehoben" in r["say"] and not h._cy_ld().get("an"), f"Richtiger Code (Zahlwörter = Ziffern) hebt auf ({r['say'][:60]})")
    # gesprochen mit fremder Stimme -> abgewiesen
    h._kv_set("people", {"Sven": {"vps": [[0] * 38] * 3}})
    run(say("Protokoll Lockdown"))
    run(say("Lockdown beenden"))
    h._cy_state["vp"]["pc1"] = {"t": time.time(), "name": "Gast"}
    PUSH.clear()
    r = run(say("Code 4711 Falke"))
    check("Stimme passt nicht" in r["say"] and h._cy_ld().get("an"), "Fremde Stimme: trotz Code gesperrt")
    check(any("Stimm-Schlüssel" in p[0] for p in PUSH), "Warnung aufs Handy bei fremder Stimme")
    h._cy_state["vp"]["pc1"] = {"t": time.time(), "name": "Sven"}
    run(say("Lockdown beenden"))
    r = run(say("Code 4711 falke"))
    check("aufgehoben" in r["say"], "Svens Stimme + Code hebt auf")
    h._cy_state["vp"].clear()
    # Fenster: Aufheben mit falschem Code
    run(say("Lockdown"))
    j = cl.post("/j/cyber", json={"aktion": "aufheben", "pin": "0000"}, headers=hd).json()
    check("stimmt nicht" in j.get("fehler", ""), "Fenster: falscher Code abgewiesen")
    j = cl.post("/j/cyber", json={"aktion": "aufheben", "pin": "4711 Falke", "oeffnen": True}, headers=hd).json()
    check("aufgehoben" in j.get("meldung", "") and any(c[1] == "services/cover/open_cover" for c in CALLS), "Fenster: Code + Rollläden öffnen")
    # kritisches Werkzeug braucht den Schlüssel
    h.TOOLS["test_loeschen"] = {"name": "test_loeschen", "desc": "x", "params": {}, "risk": "normal", "where": "server", "group": "x",
                                "fn": (lambda a, c: asyncio.sleep(0, {"meldung": "gelöscht"}))}
    r = run(h.tool_run("test_loeschen", {}, {"dev": "pc1"}))
    check(r.get("_key") and "Stimm-Schlüssel" in r.get("fehler", ""), "Löschen-Werkzeug verlangt den Schlüssel")
    r = run(say("Code 4711 Falke"))
    check(r["say"] == "gelöscht", "Nach dem Code läuft das Werkzeug")
    r = run(h.tool_run("cyber_status", {}, {"dev": "pc1"}))
    check("antwort" in r, "Nur-Lesen-Werkzeug ohne Schlüssel")

    for _d in ("pc1", "pc2", "kn"):  # Geräte gelten nur 20 s als da (Windows-CI ist langsam)
        h._devices[_d]["seen"] = time.time()
    # 4) Stiller Alarm: neutrale Antwort, Lockdown + Vertrauensperson
    cl.post("/j/cyber", json={"aktion": "conf", "conf": {"still_wort": "Ananas-Torte", "dms_name": "Mia", "dms_mail": "mia@example.org",
                                                          "dms_sms": "+49 176 1234567"}}, headers=hd)
    MAILS.clear()
    SMS.clear()
    PUSH.clear()
    r = run(say("Ich hätte gern noch ein Stück Ananastorte"))
    check(r.get("say") == "In Ordnung." and r.get("still"), f"Stiller Alarm: neutrale Antwort ({r.get('say')})")
    run(asyncio.sleep(0.3))
    check(h._cy_ld().get("an") and h._cy_ld().get("still"), "Stiller Alarm löst Lockdown aus")
    check(MAILS and MAILS[0][0] == ["mia@example.org"] and "STILLER ALARM" in MAILS[0][2], "Vertrauensperson bekommt Mail")
    check(SMS and SMS[0][0] == "+49 176 1234567", "Vertrauensperson bekommt SMS")
    check(any("Stiller Alarm" in p[0] for p in PUSH), "Push an App + Uhr")
    j = cl.post("/j/cyber", json={"aktion": "aufheben", "pin": "4711 Falke"}, headers=hd).json()

    for _d in ("pc1", "pc2", "kn"):  # Geräte gelten nur 20 s als da (Windows-CI ist langsam)
        h._devices[_d]["seen"] = time.time()
    # 5) Ghost-Modus: Kamera am Server aus, Standort wird nicht angenommen, „Wer hört mit?“
    cl.post("/j/cyber/puls", json={"mic": True, "cam": True, "geo": False}, headers=hd)
    r = run(say("Wer hört gerade mit?"))
    check("PC Büro" in r["say"] and "Mikrofon" in r["say"] and "Kamera" in r["say"], f"Wer hört mit ({r['say'][:90]})")
    r = run(say("Ghost-Modus an"))
    check("Ghost-Modus an" in r["say"] and h.cy_ghost().get("an"), "Ghost-Modus per Sprache an")
    check(cl.post("/j/cyber/puls", json={}, headers=hd).json().get("ghost") is True, "HUD erfährt Ghost über /j/cyber/puls")
    rr = run(h._cam_snap("cam1"))
    check(getattr(rr, "status_code", 0) == 423, "Server holt im Ghost-Modus keine Kamerabilder")
    loc0 = h._kv_get("location")
    cl.post("/j/location", json={"lat": 52.5, "lon": 13.4, "acc": 20}, headers=hd)
    check(h._kv_get("location") == loc0, "Standort wird im Ghost-Modus nicht angenommen")
    r = run(say("Ghost-Modus aus"))
    check(not h.cy_ghost().get("an"), "Ghost-Modus aus")

    for _d in ("pc1", "pc2", "kn"):  # Geräte gelten nur 20 s als da (Windows-CI ist langsam)
        h._devices[_d]["seen"] = time.time()
    # 6) Dead-Man-Switch: Vorwarnung, Auslösen, Entwarnung
    cl.post("/j/cyber", json={"aktion": "conf", "conf": {"dms_an": True, "dms_stunden": 48}}, headers=hd)
    check(h.cy_conf()["dms_stunden"] == 48, "Standard 48 Stunden")
    d = h._cy_dms()
    d.update(letzte=time.time() - 47 * 3600, warn=0)
    h._kv_set("cyber_dms", d)
    PUSH.clear()
    run(h._cy_dms_tick())
    check(any("Bitte melde dich" in p[0] and p[3] for p in PUSH), "Vorwarnung 2 h vorher mit Knopf „Mir geht's gut“")
    MAILS.clear()
    SMS.clear()
    d = h._cy_dms()
    d["letzte"] = time.time() - 49 * 3600
    h._kv_set("cyber_dms", d)
    run(h._cy_dms_tick())
    check(MAILS and "meldet sich nicht" in MAILS[0][1] and SMS, "Nach 48 h: Mail + SMS an Mia")
    run(h._cy_dms_tick())
    check(len(MAILS) == 1, "Nur einmal auslösen")
    r = run(say("Mir geht es gut"))
    run(asyncio.sleep(0.2))
    check(any("Entwarnung" in m[2] for m in MAILS), "Lebenszeichen danach: Entwarnung an Mia")
    r = run(say("Dead-Man-Switch pausieren für 3 Tage"))
    check("pausiert" in r["say"], f"Pause per Sprache ({r['say'][:60]})")
    r = run(say("Dead-Man-Switch aus"))
    check("Stimm-Schlüssel" in r["say"] and h.cy_conf()["dms_an"], "Ausschalten braucht den Schlüssel")
    run(say("Code 4711 Falke"))
    check(not h.cy_conf()["dms_an"], "Mit Code aus")
    j = cl.post("/j/cyber", json={"aktion": "conf", "conf": {"dms_mail": "kaputt"}}, headers=hd).json()
    check("E-Mail" in j.get("fehler", ""), "Falsche Mail-Adresse wird abgewiesen")

    for _d in ("pc1", "pc2", "kn"):  # Geräte gelten nur 20 s als da (Windows-CI ist langsam)
        h._devices[_d]["seen"] = time.time()
    # 7) Hacker-Terminal + Live-Protokoll
    j = cl.post("/j/cyber/term", json={"cmd": "hilfe"}, headers=hd).json()
    check(any("lockdown" in z for z in j["zeilen"]), "Terminal: hilfe")
    j0 = cl.get("/j/cyber/term/log?seit=0", headers=hd).json()
    j = cl.post("/j/cyber/term", json={"cmd": "ghost an"}, headers=hd).json()
    check("Ghost-Modus an" in j["zeilen"][0], "Terminal: ghost an")
    lg = cl.get(f"/j/cyber/term/log?seit={j0['letzte']}", headers=hd).json()
    check(any(z["tool"] == "cyber_ghost" for z in lg["zeilen"]), "Live-Protokoll zeigt das Werkzeug")
    j = cl.post("/j/cyber/term", json={"cmd": "aufheben 0000"}, headers=hd).json()
    check("VERWEIGERT" in j["zeilen"][0], "Terminal: falscher Code verweigert")
    cl.post("/j/cyber/term", json={"cmd": "ghost aus"}, headers=hd)
    j = cl.post("/j/cyber/term", json={"cmd": "status"}, headers=hd).json()
    check(j["zeilen"][0].startswith("Cyber-Protokoll:"), "Terminal: status")

    for _d in ("pc1", "pc2", "kn"):  # Geräte gelten nur 20 s als da (Windows-CI ist langsam)
        h._devices[_d]["seen"] = time.time()
    # 8) Fenster-Daten, Öffnen per Sprache, Werkzeug-Bereich
    j = cl.get("/j/cyber", headers=hd).json()
    check(all(k in j for k in ("lockdown", "ghost", "dms", "schluessel", "mithoerer", "conf")), "/j/cyber liefert alles fürs Fenster")
    check("hash" not in str(j["schluessel"]), "Code-Fingerabdruck geht nicht ans Fenster")
    r = run(say("Öffne das Hacker-Terminal"))
    check(r.get("cyber", {}).get("tab") == "terminal", "„Öffne das Hacker-Terminal“")
    r = run(say("Öffne das Cyber-Protokoll"))
    check(r.get("cyber") == {"tab": ""}, "„Öffne das Cyber-Protokoll“")
    r = run(say("Öffne Sicherheit"))
    check(r.get("cyber") == {"tab": ""}, "„Öffne Sicherheit“ (Ordner Cyber aufgelöst, 15.12.)")
    check(h._tb_of("cyber_lockdown") == "cyber", "Werkzeuge im Bereich cyber")
    r = run(say("Starte das Programm Editor"))
    check(not (r or {}).get("cyber"), "Andere Befehle bleiben unberührt")

print(f"\n{len(fehler)} Fehler" if fehler else "\nalles ok")
L.close()
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if fehler else 0)
