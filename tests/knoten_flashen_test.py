"""Geräte am Jarvis-Knoten vom Handy aus umflashen und einrichten, ohne PC.

1. Am Knoten: WLAN-Passwort lesen (sudo, Name der Verbindung ≠ WLAN), adb/fastboot selbst installieren, ModemManager pausieren,
   Echo nicht für einen R1 halten, kein Update/Neustart während ein Gerät beschrieben wird.
2. Server: Übersicht „Geräte flashen“ (was steckt wo, bester Weg), laufende Aufträge nach einem Neustart wieder aufnehmen.
3. Ganzer Weg mit echten Diensten: Handy -> Server (HTTPS) -> Knoten -> nachgebauter Echo am USB, kein PC verbunden.
Kein Pi, kein Echo und kein Netz nötig, nur Linux. Aufruf: python tests/knoten_flashen_test.py
"""
import asyncio
import base64
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg, flush=True)
    if not ok:
        fehler.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="knoten-flash-"))
fake = tmp / "bin"
fake.mkdir()
ST, LOG = tmp / "zustand.json", tmp / "befehle.log"


def zustand(**kw):
    s = json.loads(ST.read_text()) if ST.exists() else {}
    s.update(kw)
    ST.write_text(json.dumps(s))
    return s


def befehle():
    return LOG.read_text() if LOG.exists() else ""


KOPF = f"""#!{sys.executable}
import json, sys
from pathlib import Path
ST, LOG, BIN = Path({str(ST)!r}), Path({str(LOG)!r}), Path({str(fake)!r})
def put(**k):
    s = json.loads(ST.read_text()); s.update(k); ST.write_text(json.dumps(s))
s = json.loads(ST.read_text()); a = sys.argv[1:]
with open(LOG, "a") as f: f.write(Path(sys.argv[0]).name + " " + " ".join(a) + "\\n")
"""


def programm(name, text):
    (fake / name).write_text(KOPF + text)
    (fake / name).chmod(0o755)


ADB = """
if a[:1] == ["-s"]: a = a[2:]
if a[:1] == ["devices"]:
    print("List of devices attached")
    print("192.168.1.50:41234\\tdevice")  # Handy mit WLAN-Debugging
    if s.get("geraet"): print("SER1\\tdevice")
    sys.exit(0)
if not s.get("geraet"): print("error: no devices"); sys.exit(1)
if a[:1] == ["install"]: print("Success")
if a[:1] == ["shell"]:
    c = a[1]
    if c.strip() == "getprop": print("\\n".join(f"[{k}]: [{v}]" for k, v in zip(("ro.product.device", "ro.product.model"), s["geraet"].split("\\n"))))
    elif "ro.product.device" in c: print(s["geraet"])
    elif "sys.boot_completed" in c: print("1")
    elif "ro.lineage.version" in c: print("18.1")
    elif c.strip() == "id -u": print("0")
    elif c.startswith("stat -c %u"): print("10123")
    elif "set-device-owner" in c: print("Success: Device owner set")
    elif "shared_prefs" in c: print("OK")
"""
programm("sudo", """
import os
a = a[1:] if a[:1] == ["-n"] else a
os.environ["FAKE_ROOT"] = "1"
os.execvp(a[0], a)
""")
programm("nmcli", """
import os
if "--active" in a: print("u-1:802-3-ethernet\\nu-2:802-11-wireless")
elif "uuid" in a: print("\\n".join(["Heim:Netz", "infrastructure", "wpa-psk", s.get("psk", "geheim-123") if os.environ.get("FAKE_ROOT") or os.geteuid() == 0 else ""]))
elif "ACTIVE,CHAN" in a: print("no:1\\nyes:11")
""")
programm("systemctl", """
if a[0] == "is-active": sys.exit(0 if s.get("modem") else 3)
if a[0] in ("stop", "start") and a[-1] == "ModemManager": put(modem=a[0] == "start")
""")
programm("udevadm", "")
programm("apt-get", """
if "install" in a:
    for n in ("adb", "fastboot"): (BIN / (n + ".neu")).rename(BIN / n)
""")
programm("adb.neu", ADB)
programm("fastboot.neu", "")
zustand(geraet="", modem=True)

os.environ.update(PATH=str(fake) + os.pathsep + os.environ["PATH"], HOME=str(tmp / "home"), JARVIS_HEADLESS="1", HF_HUB_OFFLINE="1",
                  JARVIS_HUD_DATA=str(tmp / "daten"), JARVIS_SPOT_DIR=str(tmp / "spot"), JARVIS_R1_DIR=str(tmp / "r1"))
(tmp / "home").mkdir()
hud = tmp / "hud"
hud.mkdir()
for f in ("hud_server.py", "index.html"):
    shutil.copy2(ROOT / "server" / "hud" / f, hud / f)
shutil.copytree(ROOT / "server" / "hud" / "assets", hud / "assets")
# Welche Geräte am Kabel hängen, sagt sonst das Betriebssystem. Hier die Kopie im Testordner auf den Nachbau umstellen (gilt auch für den zweiten Prozess)
with open(hud / "assets" / "jarvis_geraeteschutz.py", "a", encoding="utf-8") as f:
    f.write(f"""

def usb():
    return {{"SER1": ("1949", "0001")}} if json.loads(Path({str(ST)!r}).read_text()).get("geraet") else {{}}
""")
sys.path.insert(0, str(hud))
os.chdir(hud)
import hud_server as h  # noqa: E402

# ------------------------------------------------------------------ 1) am Knoten
h._spot_udev = lambda log: None  # schreibt nach /etc
check(h.HEADLESS, "läuft als Knoten (JARVIS_HEADLESS)")
w = h._rv_wlan_pc()
check(w == {"ssid": "Heim:Netz", "passwort": "geheim-123", "kanal": 11, "gesichert": True}, f"WLAN des Knotens mit Passwort gelesen: {w}")
zustand(psk="ab" * 32)
w = h._rv_wlan_pc()
check(w["passwort"] == "" and w["gesichert"], "nur ein fertiger Schlüssel gespeichert: gilt als nicht lesbar, nicht als offenes WLAN")
zustand(psk="geheim-123")

if not (shutil.which("adb") or shutil.which("fastboot")):
    zeilen = []
    h._r1_tools({}, lambda s, p=None: zeilen.append(str(s)), 0, 10, mtk=False)
    check(h._r1_tool("adb") and h._r1_tool("fastboot") and "apt-get install" in befehle(), f"adb und fastboot installiert sich der Knoten selbst: {zeilen}")
else:
    for n in ("adb", "fastboot"):
        (fake / (n + ".neu")).rename(fake / n)

zustand(geraet="rook\nAEORK")
c = h._pc_do("r1_check", {})
check(c.get("zustand") == "keins", f"ein Echo am Kabel gilt nicht als R1: {c.get('zustand')}")
c = h._pc_do("spot_check", {})
check(c.get("zustand") == "adb" and c.get("modell") == "rook" and c.get("knoten"), f"Echo erkannt: {c.get('zustand')} {c.get('modell')}")
try:
    h._r1_dev_fastboot({}, lambda *x: None, wait=5)
    check(False, "Entwicklermodus-Weg fasst den Echo nicht an")
except RuntimeError as exc:
    check("Echo" in str(exc) and "reboot" not in befehle(), f"Entwicklermodus-Weg fasst den Echo nicht an, nennt ihn aber: {exc}")
zustand(geraet="gsi_r1\nr1")
check(h._pc_do("r1_check", {}).get("zustand") == "adb", "ein echter R1 wird weiter erkannt")
zustand(geraet="")
h._t5_usb_da = lambda: True
check(h._pc_do("spot_check", {}).get("zustand") == "techo5", "Echo mit TECHO5 am Kabel erkannt")

weiter = threading.Event()
gesehen = {}


def arbeit(job, log):
    gesehen["modem"] = zustand().get("modem")
    weiter.wait(20)
    return "gut"


check(h._flash_laeuft() == "" and h._srv_busy.__name__ == "_srv_busy", "nichts läuft")
h._r1_job_start("Echo umflashen", arbeit, h._spot_pc, "Spot")
for _ in range(50):
    if "modem" in gesehen:
        break
    time.sleep(0.1)
check(gesehen.get("modem") is False, "ModemManager ist während des Auftrags aus")
check(h._flash_laeuft() == "Echo umflashen", "laufender Auftrag sperrt Updates")
r = h._pc_do("knoten_strom", {"aktion": "neustart"})
check("läuft gerade" in str(r.get("fehler")), f"kein Neustart mitten im Flashen: {r}")
weiter.set()
for _ in range(50):
    if not h._flash_laeuft():
        break
    time.sleep(0.1)
check(h._flash_laeuft() == "" and zustand().get("modem") is True, "danach frei, ModemManager läuft wieder")
src = (hud / "hud_server.py").read_text(encoding="utf-8")
check("and not _knoten_update_pause() and not _flash_laeuft()" in src, "automatisches Update wartet auf das Flashen")


# ------------------------------------------------------------------ 2) Server: was steckt wo
async def server():
    h._db_init()
    h._p3_init()
    jetzt = time.time()
    KN, KL = "knoten-a1b2c3d4e5f6", "knoten-bbbbbbbbbbbb"
    h._devices.clear()
    h._devices.update({KN: {"seen": jetzt, "mode": "pc", "name": "Keller-Pi", "art": "knoten"},
                       KL: {"seen": jetzt, "mode": "pc", "name": "Alter-Pi", "art": "knoten", "leicht": True},
                       "handy1": {"seen": jetzt, "mode": "app", "name": "Handy"}})
    lage = {"spot": "adb", "r1": "adb", "job": None}

    async def pc_call(dev, action, args, timeout=25.0, target=""):
        assert target == KN, f"Auftrag ging an {target or 'niemanden'}"
        if action == "spot_check":
            return {"knoten": True, "zustand": lage["spot"], "modell": "rook" if lage["spot"] != "keins" else "", "hinderung": "", "job": lage["job"]}
        if action == "r1_check":
            return {"knoten": True, "zustand": lage["r1"], "hinderung": "", "job": None}
        if action == "rund_check":
            return {"knoten": True, "displays": [{"port": "/dev/ttyACM0", "jarvis": True, "name": "Schreibtisch"}], "job": None}
        if action == "esp_usb_list":
            return {"ports": [{"port": "/dev/ttyACM0", "vid": "303A", "esp": True, "chip": "Espressif"}, {"port": "/dev/ttyUSB0", "vid": "10C4", "esp": True, "chip": "CP210x"}]}
        if action == "sd_karten":
            return {"karten": [{"id": "sdb", "text": "32 GB", "laufwerke": []}], "wlan": "", "os": "linux"}
        if action == "spot_job":
            return {"id": "j9", "prozent": 100, "fertig": True, "ok": True, "meldung": "fertig"}
        return {}
    rufe = []

    async def zaehl(dev, action, args, timeout=25.0, target=""):
        rufe.append(action)
        return await pc_call(dev, action, args, timeout, target)
    # Fenster geht nur auf: keine Suche am USB, nur die Computer (Sven 29.12.)
    h.pc_call = zaehl
    d = await h.geraete_wege("handy1", suchen=False)
    check(not rufe and d["gesucht"] is False and [o["name"] for o in d["orte"]] == ["Keller-Pi"], f"Fenster auf: nichts gesucht, Computer genannt: {rufe} {d}")
    # Server neu gestartet, am Knoten läuft noch etwas: der Server fragt nur nach dem Auftrag und übernimmt ihn, ohne zu suchen
    from types import SimpleNamespace as NS

    async def laeuft(dev, action, args, timeout=25.0, target=""):
        rufe.append(action)
        return {"id": "j7", "titel": "Echo Spot umflashen", "prozent": 30, "fertig": False, "art": "spot_flash"} if action == "spot_job" else {"fehler": "Kein Auftrag"}
    h.pc_call, wid, wacht = laeuft, h._device_id, h._spot_watch
    beob = []

    async def beobachte(dev, target):
        beob.append(target)
    h._device_id = lambda r: "handy1"
    for srv, a in ((h._spot_srv, "spot_job"), (h._r1_srv, "r1_job")):
        srv.update(job=None, watch=False, ziel="")
        h._flash_nachsehen(NS(), srv, beobachte, a)
    await asyncio.sleep(0.2)
    h._flash_nachsehen(NS(), h._r1_srv, beobachte, "r1_job")
    await asyncio.sleep(0.1)
    check((h._spot_srv["job"] or {}).get("prozent") == 30 and beob == [KN] and not h._r1_srv["job"] and sorted(rufe) == ["r1_job", "spot_job"], f"laufender Auftrag nach Neustart übernommen, sonst nur einmal gefragt: {rufe} {beob}")
    h._device_id = wid
    h._spot_srv.update(job=None, watch=False, ziel="")
    # kein PC, kein Pi: Hinweis fürs Fenster, kein Fehler. Ein Auftrag meldet weiter einen echten Fehler
    weg = dict(h._devices)
    h._devices.clear()
    for f in (h.pi_suchen, h.r1_suchen, h.spot_suchen, h.rund_suchen, h.handy_suchen):
        x = await h._usb_suche(f("handy1"))
        check(x["ziele"] == [] and "PC mit offenem Jarvis" in x["leer"] and "fehler" not in x, f"{f.__name__} ohne Computer: ruhiger Hinweis")
    try:
        await h.spot_start("handy1")
        check(False, "Auftrag ohne Computer muss scheitern")
    except RuntimeError as exc:
        check("PC mit offenem Jarvis" in str(exc), "Auftrag ohne Computer: klarer Fehler")
    h._devices.update(weg)
    h.pc_call = pc_call
    d = await h.geraete_wege("handy1")
    arten = [(g["art"], g["ort"], g["weg"]) for g in d["geraete"]]
    check(arten == [("echo", "Keller-Pi", "knoten"), ("rund", "Keller-Pi", "knoten"), ("esp", "Keller-Pi", "knoten"), ("sd", "Keller-Pi", "knoten")],
          f"alles am Knoten gefunden, nichts doppelt, Echo nicht auch als R1: {arten}")
    check(any("Alter-Pi" in x and "zu klein" in x for x in d["hinweise"]), f"leichter Knoten: klarer Hinweis {d['hinweise']}")
    lage.update(spot="keins", r1="preloader")
    d = await h.geraete_wege("handy1")
    check(d["geraete"][0]["art"] == "r1" and d["geraete"][0]["mach"][0]["fenster"] == "r1", "R1 am Knoten: Umflashen angeboten")
    r = await h.TOOLS["geraete_wege"]["fn"]({"oeffnen": "ja"}, {"dev": "handy1"})
    check("Rabbit R1 (an Keller-Pi" in r["meldung"] and r["_client"]["wege"]["open"] and "wege" in h._CLIENT_KEYS, f"per Sprache: {r['meldung'][:90]}")
    # Echo mit TECHO5 schon im Heimnetz: Einrichten ohne Kabel ist der beste Weg, Umflashen über den Knoten
    lage.update(spot="techo5", r1="keins")
    alt = h._t5_ha_echos, h._ha_ready, h._t5_bruecken

    async def echos():
        return [{"geraet": "g1", "name": "Echo Küche", "ip": "192.168.1.5", "port": 8181}]
    h._t5_ha_echos, h._ha_ready, h._t5_bruecken = echos, lambda s: True, lambda ip="": ["ha"]
    d = await h.geraete_wege("handy1")
    e = [g for g in d["geraete"] if g["art"] == "echo"]
    check(len(e) == 1 and e[0]["weg"] == "netz" and [m["n"] for m in e[0]["mach"]] == ["Ohne PC einrichten", "Umflashen"], f"Echo im Netz und am Kabel: ein Eintrag, Netz zuerst: {e}")
    h._t5_ha_echos, h._ha_ready, h._t5_bruecken = alt
    # Server kennt den laufenden Auftrag nicht mehr: beim nächsten Suchen übernehmen
    h._spot_srv.update(job=None, watch=False, ziel="")
    lage["job"] = {"id": "j9", "titel": "Echo Spot umflashen", "fertig": False, "prozent": 40, "art": "spot_flash"}
    await h.spot_suchen("handy1")
    j = h._spot_srv["job"] or {}
    check(j.get("id") == "j9" and j.get("ziel_name") == "Keller-Pi" and h._spot_srv["ziel"] == KN, f"laufender Auftrag wieder aufgenommen: {j}")
    h._srv_use["t"] = 0
    check("läuft noch" in h._srv_busy(), "Server wartet mit dem eigenen Update")
    check((await h.geraete_wege("handy1"))["laeuft"][0]["prozent"] == 40, "läuft gerade: mit Prozent")
    for _ in range(40):
        await asyncio.sleep(0.2)
        if (h._spot_srv["job"] or {}).get("fertig"):
            break
    check(h._spot_srv["job"].get("ok") is True, "bis zum Ende beobachtet")
    h._devices.pop(KN)
    d = await h.geraete_wege("handy1")
    check(not d["orte"] and any("kein Raspberry Pi" in x for x in d["hinweise"]), "ohne Knoten und PC: klarer Hinweis statt Fehler")

asyncio.run(server())

# ------------------------------------------------------------------ 3) Handy -> Server -> Knoten -> Echo
web = tmp / "web"
web.mkdir()
(web / "jarvis_r1.apk").write_bytes(b"PK-apk")


class Q(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(web), **k)

    def log_message(self, *a):
        pass


ws = ThreadingHTTPServer(("127.0.0.1", 0), Q)
threading.Thread(target=ws.serve_forever, daemon=True).start()
SRV, PI, PW = 8841, 8842, "testpasswort-123"
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(tmp / "key.pem"), "-out", str(tmp / "cert.pem"),
                "-days", "2", "-subj", "/CN=jarvis"], check=True, capture_output=True)
fp = subprocess.run(["openssl", "x509", "-in", str(tmp / "cert.pem"), "-noout", "-fingerprint", "-sha256"], check=True, capture_output=True,
                    text=True).stdout.strip().split("=", 1)[1]


def kopie(ziel):
    ziel.mkdir(parents=True)
    t = src.replace("https://github.com/Kirakodo/Jarvis_AMP/releases/download/android-app/jarvis_r1.apk", f"http://127.0.0.1:{ws.server_port}/jarvis_r1.apk")
    assert t != src
    t = t.replace('"/etc/udev/rules.d/51-jarvis-spot.rules', f'"{tmp}/udev.rules').replace("cat > /etc/udev/rules.d/51-jarvis-spot.rules", f"cat > {tmp}/udev.rules")
    (ziel / "hud_server.py").write_text(t, encoding="utf-8")
    shutil.copy2(ROOT / "server" / "hud" / "index.html", ziel / "index.html")
    shutil.copytree(hud / "assets", ziel / "assets")  # mit nachgebauter USB-Liste
    (ziel / "autoupdate.flag").write_text("0", encoding="ascii")


env = {k: v for k, v in os.environ.items() if not k.startswith(("JARVIS_", "OPENJARVIS_")) and k.lower() not in ("https_proxy", "http_proxy", "all_proxy")}
env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
procs = []
kopie(tmp / "srv")
heim = tmp / "pi"
cfg = heim / ".openjarvis"
kopie(cfg / "hud")
(cfg / "launcher").mkdir()
for f in ("knoten.py", "knoten_setup.py", "knoten_leicht.py", "start-jarvis.sh"):
    shutil.copy2(ROOT / "client" / f, cfg / "launcher" / f)
(cfg / "remote.json").write_text(json.dumps({"url": f"https://127.0.0.1:{SRV}", "password": PW, "fingerprint": fp, "name": "Keller-Pi"}))
zustand(geraet="rook\nAEORK", modem=True)
LOG.write_text("")


def start(cmd, cwd, name, **e):
    procs.append(subprocess.Popen([sys.executable, "-I", *cmd], cwd=cwd, stdout=open(tmp / f"{name}.log", "wb"), stderr=subprocess.STDOUT, env={**env, **e}))


start(["hud_server.py"], tmp / "srv", "srv", HOME=str(tmp / "home"), JARVIS_HUD_PORT=str(SRV), JARVIS_HUD_CERT=str(tmp / "cert.pem"), JARVIS_HUD_KEY=str(tmp / "key.pem"),
      JARVIS_HUD_PASSWORD=PW)
start(["hud_server.py"], cfg / "hud", "pi", HOME=str(heim), JARVIS_HEADLESS="1", JARVIS_HUD_PORT=str(PI), JARVIS_BACKEND=f"https://127.0.0.1:{SRV}/api", JARVIS_BACKEND_PASSWORD=PW,
      JARVIS_BACKEND_CERT=str(cfg / "jarvis-server.pem"), JARVIS_BACKEND_FINGERPRINT=fp)
ctx = ssl.create_default_context(cafile=str(tmp / "cert.pem"))
ctx.check_hostname = False
op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
AUTH = {"Authorization": "Basic " + base64.b64encode(f"jarvis:{PW}".encode()).decode(), "Content-Type": "application/json", "X-Jarvis-Device": "handy-1"}


def api(pfad, body=None, timeout=90):
    r = urllib.request.Request(f"https://127.0.0.1:{SRV}{pfad}", data=json.dumps(body).encode() if body is not None else None, headers=AUTH)
    with op.open(r, timeout=timeout) as x:
        return json.loads(x.read())


def warte(fn, sek):
    ende = time.time() + sek
    while time.time() < ende:
        try:
            if (x := fn()):
                return x
        except OSError:
            pass
        time.sleep(1)
    return None


try:
    check(warte(lambda: api("/stats", timeout=3), 90), "Server läuft")
    warte(lambda: urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{PI}/stats", timeout=3), 90)
    start([str(cfg / "launcher" / "knoten.py")], tmp, "knoten", HOME=str(heim), JARVIS_HUD_PORT=str(PI))
    check(warte(lambda: [k for k in api("/j/knoten").get("knoten") or [] if k["online"]], 40), "Knoten ist verbunden, kein PC")
    time.sleep(4)
    d = api("/j/wege", {})
    e = [g for g in d.get("geraete") or [] if g["art"] == "echo"]
    check(e and e[0]["weg"] == "knoten" and e[0]["ort"] == "Keller-Pi", f"Handy sieht den Echo am Knoten: {d}")
    r = api("/j/spot", {"aktion": "einrichten"})
    check(r.get("job") and "Keller-Pi" in r.get("meldung", ""), f"vom Handy gestartet: {r}")
    j = warte(lambda: (lambda x: x if x and x.get("fertig") else None)(api("/j/spot").get("job")), 150) or api("/j/spot").get("job") or {}
    check(j.get("ok") is True, f"Echo am Knoten fertig eingerichtet: {j.get('meldung')} {'' if j.get('ok') else j.get('log')}")
    b = befehle()
    check("connect-network" in b and "Heim:Netz" in b and "geheim-123" in b, "WLAN des Knotens eingetragen")
    check("install -r -g" in b and "set-home-activity" in b, "Jarvis-App installiert und als Startbildschirm gesetzt")
    check("vom Raspberry Pi übernommen" in str(j.get("log")), "Server-Adresse vom Knoten übernommen")
    check(zustand().get("modem") is True, "ModemManager läuft danach wieder")
finally:
    for p in procs:
        p.terminate()
    for p in procs:
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()

print()
if fehler:
    print(f"{len(fehler)} FEHLER")
    for n in ("srv", "pi", "knoten"):
        if (tmp / f"{n}.log").exists():
            print(f"--- {n}\n" + (tmp / f"{n}.log").read_text(errors="replace")[-1500:])
    os._exit(1)
print("Alles gut.")
os._exit(0)
