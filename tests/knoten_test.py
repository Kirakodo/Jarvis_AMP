"""Jarvis-Knoten (Raspberry Pi ohne Bildschirm): Brücke, Routing, Aktionen am Gerät, Werkzeuge, Einrichtung.

1. knoten.py gegen einen kleinen Nachbau des lokalen HUD-Dienstes: meldet sich mit mode=pc/art=knoten, holt einen
   Auftrag ("pc-call") ab, führt ihn über /local/pc aus und gibt das Ergebnis ab.
2. Server: echter PC geht vor dem Knoten, USB-Anschlüsse am Knoten ("knoten-…:/dev/ttyUSB0") gehen genau an ihn,
   USB-Liste von PC + Knoten zusammen, Werkzeuge knoten_*.
3. Am Gerät (Linux): knoten_info, knoten_usb, knoten_befehl, GPIO-Prüfung.
4. knoten_setup.py: jarvis.txt lesen, Passwörter danach löschen.
Kein Netz, kein Pi nötig. Aufruf: python tests/knoten_test.py
"""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


# ------------------------------------------------------------------ 1) Brücke knoten.py
class FakeHud(BaseHTTPRequestHandler):
    polls, claims, jobs, results, devs = [], [], [], [], set()

    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        dev = self.headers.get("X-Jarvis-Device", "")
        if self.path == "/stats":
            return self._send({"ok": True})
        if self.path.startswith("/j/poll"):
            FakeHud.polls.append(self.path)
            FakeHud.devs.add(dev)
            n = len(FakeHud.polls)
            ev = [{"id": 6, "type": "pc-call", "data": {"id": "c1", "target": dev, "action": "knoten_info", "args": {"x": 1}}},
                  {"id": 7, "type": "pc-call", "data": {"id": "c2", "target": "anderes-geraet", "action": "knoten_info", "args": {}}}] if n == 2 else []
            return self._send({"last": 5 + (2 if n >= 2 else 0), "events": ev})
        self._send({}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path == "/j/pc/claim":
            FakeHud.claims.append(body.get("id"))
            return self._send({"ok": True})
        if self.path == "/local/pc":
            FakeHud.jobs.append(body)
            return self._send({"modell": "Testgerät", "echo": body.get("args")})
        if self.path == "/j/pc/result":
            FakeHud.results.append(body)
            return self._send({"ok": True})
        self._send({}, 404)


def test_bridge():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeHud)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    home = Path(tempfile.mkdtemp(prefix="knoten-home-"))
    cfg = home / ".openjarvis"
    cfg.mkdir()
    (cfg / "hud").mkdir()
    (cfg / "hud" / "hud_server.py").write_text("")  # HUD-Dienst installiert = volle Version
    (cfg / "remote.json").write_text(json.dumps({"url": "https://x", "password": "p", "name": "Werkstatt-Pi"}))
    env = {**os.environ, "HOME": str(home), "JARVIS_HUD_PORT": str(srv.server_address[1])}
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "client" / "knoten.py")], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        end = time.time() + 20
        while time.time() < end and not FakeHud.results:
            time.sleep(0.2)
    finally:
        p.kill()
        srv.shutdown()
    kid = (cfg / "knoten-id").read_text().strip()
    check(kid.startswith("knoten-") and kid in FakeHud.devs, f"Knoten-ID {kid} im Kopf X-Jarvis-Device")
    q = FakeHud.polls[0] if FakeHud.polls else ""
    check("mode=pc" in q and "art=knoten" in q and "ab=0" in q and "name=Werkstatt-Pi" in q, f"Meldung am Server: {q}")
    check(FakeHud.claims == ["c1"], f"nur der eigene Auftrag wird übernommen: {FakeHud.claims}")
    check(FakeHud.jobs and FakeHud.jobs[0] == {"action": "knoten_info", "args": {"x": 1}}, f"über /local/pc ausgeführt: {FakeHud.jobs}")
    check(FakeHud.results and FakeHud.results[0]["id"] == "c1" and FakeHud.results[0]["result"]["modell"] == "Testgerät",
          f"Ergebnis abgegeben: {FakeHud.results}")
    (cfg / "remote.json").unlink()


# ------------------------------------------------------------------ 2) + 3) Server und Gerät
tmp = Path(tempfile.mkdtemp(prefix="hud-knoten-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
test_bridge()
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402


async def main():
    h._db_init()
    h._p3_init()
    now = time.time()
    h._devices.clear()
    h._devices.update({
        "pc-browser": {"seen": now, "mode": "pc", "name": "Surface", "art": ""},
        "knoten-a1b2c3d4e5f6": {"seen": now, "mode": "pc", "name": "Keller-Pi", "art": "knoten"},
        "handy1": {"seen": now, "mode": "app", "name": "Handy", "art": ""},
    })
    h._kv_set("last_active_device", "handy1")
    check(h._pc_target("handy1") == "pc-browser", "echter PC mit offenem HUD geht vor dem Knoten")
    h._devices["pc-browser"]["seen"] = now - 100
    check(h._pc_target("handy1") == "knoten-a1b2c3d4e5f6", "ohne offenes HUD am PC macht es der Knoten")
    h._devices["pc-browser"]["seen"] = now

    calls = []

    async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
        calls.append((target or h._pc_target(dev), action, dict(args)))
        if action == "esp_usb_list":
            return {"ports": [{"port": "/dev/ttyUSB0" if (target or "").startswith("knoten-") else "COM5", "beschreibung": "CP2102", "esp": True}]}
        if action == "knoten_info":
            return {"modell": "Raspberry Pi 5 Model B Rev 1.0", "system": "Debian GNU/Linux 13", "laufzeit_h": 3.2, "temperatur_c": 48.1,
                    "cpu_prozent": 4.0, "ram_mb": [700, 8000], "speicher_gb": [6.1, 58.0], "ips": {"wlan0": "192.168.1.50"},
                    "wlan": {"ssid": "Heimnetz", "signal": 77}, "strom": "ok"}
        if action == "knoten_usb":
            return {"usb": [{"id": "10c4:ea60", "hersteller": "Silicon Labs", "name": "CP2102 USB to UART"}],
                    "seriell": [{"port": "/dev/ttyUSB0", "chip": "CP210x"}], "speicher": [{"geraet": "/dev/sda", "groesse": "29G"}]}
        if action == "knoten_befehl":
            return {"code": 0, "ausgabe": "hallo"}
        return {"ok": True}
    h.pc_call = fake_pc_call

    r = await h._esp_pc("handy1", "esp_usb_list", {}, 30)
    ports = [p["port"] for p in r["ports"]]
    check("COM5" in ports and "knoten-a1b2c3d4e5f6:/dev/ttyUSB0" in ports, f"USB-Liste von PC + Knoten: {ports}")
    check(any("Keller-Pi" in p["beschreibung"] for p in r["ports"]), "Anschluss am Knoten trägt dessen Namen")
    calls.clear()
    await h._esp_pc("handy1", "esp_usb_info", {"port": "knoten-a1b2c3d4e5f6:/dev/ttyUSB0"}, 30)
    check(calls and calls[0][0] == "knoten-a1b2c3d4e5f6" and calls[0][2]["port"] == "/dev/ttyUSB0",
          f"USB-Auftrag geht genau an den Knoten, Anschluss ohne Vorsilbe: {calls}")
    h._devices["knoten-a1b2c3d4e5f6"]["seen"] = now - 100
    try:
        await h._esp_pc("handy1", "esp_usb_info", {"port": "knoten-a1b2c3d4e5f6:/dev/ttyUSB0"}, 30)
        check(False, "Knoten offline: Fehler")
    except ValueError as exc:
        check("offline" in str(exc) and "Keller-Pi" in str(exc), f"Knoten offline: {exc}")
    h._devices["knoten-a1b2c3d4e5f6"]["seen"] = now

    ctx = {"dev": "handy1"}
    t = await h.TOOLS["knoten_liste"]["fn"]({}, ctx)
    check("Keller-Pi (online)" in t["meldung"], f"knoten_liste: {t['meldung']}")
    t = await h.TOOLS["knoten_info"]["fn"]({"knoten": "Keller"}, ctx)
    check("Raspberry Pi 5" in t["meldung"] and "Heimnetz" in t["meldung"] and "48.1" in t["meldung"], f"knoten_info: {t['meldung']}")
    t = await h.TOOLS["knoten_usb"]["fn"]({}, ctx)
    check("CP2102" in t["meldung"] and "/dev/sda" in t["meldung"], f"knoten_usb: {t['meldung']}")
    t = await h.TOOLS["knoten_befehl"]["fn"]({"befehl": "echo hallo"}, ctx)
    check("hallo" in t["meldung"], f"knoten_befehl: {t['meldung']}")
    check(h.TOOLS["knoten_befehl"]["risk"] == "kritisch", "Befehl ausführen fragt nach (kritisch)")
    try:
        await h.TOOLS["knoten_info"]["fn"]({"knoten": "Garage"}, ctx)
        check(True, "unbekannter Name, aber nur ein Knoten online: nimmt den")
    except ValueError as exc:
        check(False, f"unbekannter Name: {exc}")
    facts = h._q("SELECT text FROM facts WHERE ref LIKE 'knoten:%'") if hasattr(h, "_q") else []
    check(bool(facts), "Gelerntes steht im Gehirn")

    # Aktionen am Gerät selbst (dieser Linux-Rechner)
    if os.name != "nt":
        i = h._pc_do("knoten_info", {})
        check(not i.get("fehler") and i["ram_mb"][1] > 0 and "kernel" in i, f"knoten_info am Gerät: {i.get('modell')}, {i.get('system')}")
        u = h._pc_do("knoten_usb", {})
        check(not u.get("fehler") and isinstance(u.get("usb"), list), f"knoten_usb am Gerät: {len(u.get('usb') or [])} Geräte")
        b = h._pc_do("knoten_befehl", {"befehl": "echo jarvis-knoten && exit 3"})
        check(b.get("code") == 3 and "jarvis-knoten" in b.get("ausgabe", ""), f"knoten_befehl am Gerät: {b}")
        g = h._pc_do("knoten_gpio", {"pin": 99})
        check("0–27" in (g.get("fehler") or ""), f"GPIO-Pin geprüft: {g}")
        x = h._pc_do("knoten_unsinn", {})
        check("Unbekannte" in (x.get("fehler") or ""), "unbekannte Knoten-Aktion")
    check(h._PC_FILES.get("client/knoten.py") == "../launcher/knoten.py", "knoten.py kommt mit jedem Update mit")


asyncio.run(main())


# ------------------------------------------------------------------ 4) Einrichtung (jarvis.txt)
sys.path.insert(0, str(ROOT / "client"))
import knoten_setup as ks  # noqa: E402

bt = Path(tempfile.mkdtemp(prefix="knoten-boot-")) / "jarvis.txt"
shutil.copy2(ROOT / "pi" / "jarvis.txt", bt)
raw = bt.read_bytes()
check(b"\r\n" in raw, "jarvis.txt hat Windows-Zeilenenden (Editor am PC)")
for k, v in ((b"WLAN_NAME", b"Heimnetz"), (b"WLAN_PASSWORT", b"geheim1"), (b"JARVIS_ADRESSE", b"jarvis.example.de:8765"), (b"JARVIS_PASSWORT", b'"mein pw"')):
    raw = raw.replace(b"\n" + k + b"=\r\n", b"\n" + k + b"=" + v + b"\r\n")
bt.write_bytes(raw)
ks.BOOT_TXT = [bt]
c = ks.read_txt()
check(c.get("WLAN_NAME") == "Heimnetz" and c.get("JARVIS_PASSWORT") == "mein pw" and c.get("NAME") == "Jarvis-Knoten",
      f"jarvis.txt gelesen (Windows-Zeilenenden, Anführungszeichen): {c}")
check(ks.norm_url(c["JARVIS_ADRESSE"]) == "https://jarvis.example.de:8765", "Adresse ohne https:// ergänzt")
ks.scrub_txt()
after = ks.read_txt()
check(not after.get("WLAN_PASSWORT") and not after.get("JARVIS_PASSWORT") and after.get("WLAN_NAME") == "Heimnetz",
      f"Passwörter nach dem Übernehmen gelöscht, Rest bleibt: {after}")
check("Übernommen am" in bt.read_text(encoding="utf-8"), "Hinweis in jarvis.txt")

# Einrichtungsseite (ohne root: nur Anzeige und Formular-Annahme, Übernehmen wird nachgebaut)
import urllib.request  # noqa: E402
got = []
ks.configured = lambda: bool(got)
ks.hotspot_active = lambda: True
ks.apply = lambda c, w=0: got.append(c) or ""
srv = ThreadingHTTPServer(("127.0.0.1", 0), ks.Setup)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}/"
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
page = op.open(base, timeout=10).read().decode()
check("Jarvis-Knoten einrichten" in page and 'name="JARVIS_ADRESSE"' in page and "jarvis.example.de" in page, "Einrichtungsseite mit Werten aus jarvis.txt")
body = "NAME=Keller&WLAN_NAME=&WLAN_NAME2=Gast+WLAN&WLAN_PASSWORT=pw12345678&JARVIS_ADRESSE=https%3A%2F%2Fj.example.de&JARVIS_PASSWORT=x".encode()
page = op.open(urllib.request.Request(base, data=body), timeout=10).read().decode()
time.sleep(0.5)
check(got and got[0]["WLAN_NAME"] == "Gast WLAN" and got[0]["JARVIS_ADRESSE"] == "https://j.example.de" and "Hotspot geht dabei aus" in page,
      f"Formular übernommen: {got[:1]}")
page = op.open(base, timeout=10).read().decode()
check("ist eingerichtet" in page, "danach: Seite meldet eingerichtet")
srv.shutdown()

print()
if fehler:
    print(f"{len(fehler)} FEHLER")
    sys.exit(1)
print("Alles OK")
