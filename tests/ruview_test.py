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

    srv.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
