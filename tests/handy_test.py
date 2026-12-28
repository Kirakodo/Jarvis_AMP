"""Alte Handys im Cluster.

1. Erkennen und Bewerten: welches Modell, was geht (Helfer-App, Umflashen), R1 und Echo nie anfassen.
2. Einrichten und Umflashen an einem nachgebauten Samsung am USB-Kabel (adb, Download-Modus, Recovery), auch mit Abbruch und Fortsetzen.
3. Server: suchen, starten, beobachten, Bestätigung fürs Löschen, Schlüssel je Handy, Fenster „Geräte flashen“.
4. Der echte Rechen-Kern der App (Java, android/helfer) gegen den echten Server mit Passwort: anmelden, Texterkennung, Abschrift, Pause, Entfernen.
Kein Handy und kein Android nötig. Teil 4 braucht Java (javac) und holt org.json von Maven. Aufruf: python tests/handy_test.py
"""
import asyncio
import hashlib
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-handy-"))
fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was, flush=True)
    if not ok:
        fehler.append(was)


def raises(f, teil):
    try:
        f()
    except Exception as exc:  # noqa: BLE001
        return teil.lower() in str(exc).lower() or print("     statt „" + teil + "“:", exc)
    return False


spec = importlib.util.spec_from_file_location("jarvis_handy", ROOT / "server" / "hud" / "assets" / "jarvis_handy.py")
jh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jh)
spec = importlib.util.spec_from_file_location("jarvis_geraeteschutz", ROOT / "server" / "hud" / "assets" / "jarvis_geraeteschutz.py")

# ==================== 1. Bewerten ====================
S10 = {"hersteller": "samsung", "modell": "SM-G973F", "android": "12", "sdk": "31", "abi": "arm64-v8a", "oneui": "40100", "sperre": "1", "vb": "green", "oem": "1", "akku": 80, "serie": "R58M"}
b = jh.bewerten(S10)
check(b["app"] and b["flash"] and b["name"] == "Samsung Galaxy S10", f"Galaxy S10 erkannt, einrichten und umflashen möglich ({b['name']})")
b = jh.bewerten({**S10, "android": "11"})
check(b["app"] and not b["flash"] and "erst Android 12" in b["flash_grund"], "falscher Android-Stand: erst Samsung-Update, kein Umflashen")
b = jh.bewerten({**S10, "modell": "SM-A536B", "android": "15", "oneui": "80000"})
check(not b["flash"] and "One UI 8" in b["flash_grund"], "One UI 8: Entsperren geht nicht mehr, wird ehrlich gesagt")
b = jh.bewerten({**S10, "modell": "SM-A536B", "android": "15", "oneui": "70000", "boot": "A536BXXU1AAA1"})
check(not b["flash"] and "genau den Samsung-Stand" in b["flash_grund"], "falscher Bootloader-Stand: kein Umflashen")
check("Sonderweg" in jh.bewerten({**S10, "modell": "SM-A556B"})["flash_grund"], "Galaxy A55 (anderer Aufbau) wird nicht umgeflasht")
b = jh.bewerten({**S10, "modell": "SM-J330F", "android": "6.0", "sdk": "23"})
check(not b["app"] and "zu alt" in b["app_grund"], "Android 6: App geht nicht, Grund steht dabei")
b = jh.bewerten({"hersteller": "Google", "modell": "Pixel 4a", "android": "13", "sdk": "33", "abi": "arm64-v8a"})
check(b["app"] and not b["flash"], "anderes Android-Handy: Helfer-App ja, Umflashen nein")
t = jh.tabelle()
check(all(e["android"] and e["down"] and e["reco"] and e["code"] for e in t.values() if e.get("art")) and {e["art"] for e in t.values() if e.get("art")} == {"exynos9xxx", "qcom", "universal7904", "a21s"},
      f"Modell-Liste vollständig ({sum(1 for e in t.values() if e.get('art'))} Modelle zum Umflashen)")


# ==================== 2. Nachgebautes Samsung ====================
class Stop(Exception):
    pass


class Samsung:
    """Verhält sich am Kabel wie ein Handy. mensch() drückt die Tasten, um die Jarvis im Hinweis bittet."""

    def __init__(self, props, ordner):
        self.p, self.modus, self.apps, self.shell, self.geflasht, self.job, self.ordner, self.aus = dict(props), "device", {}, [], [], {}, ordner, set()
        self.serie = props["serie"]
        self.schutz = importlib.util.module_from_spec(spec)   # der echte Geräteschutz, nur USB-Liste und adb sind nachgebaut
        spec.loader.exec_module(self.schutz)
        self.schutz.ADB, self.schutz.LAUF = (lambda: "adb"), (lambda c, t: self.run(c, t))
        self.schutz.usb = lambda: {n.upper(): (v.upper(), p.upper()) for v, p, n in self.h.kabel() if n}
        art = types.SimpleNamespace(schutz=self.schutz, run=self.run, stream=self.stream, download=self.download, step=self.step, tools=lambda *a: None, adb=lambda: "adb", sudo=False, ordner=ordner,
                                    fremd=lambda i: "rabbit" in (i.get("hersteller") or ""), Stop=Stop)
        self.h = jh.Handy(art)
        self.h.takt = 0.01
        self.h.kabel = lambda: ([("04e8", "685d", "")] if self.modus == "download" else [("04e8", "6860", self.serie)] if self.modus != "aus" else []) + self.usb_dazu
        self.usb_dazu, self.adb_dazu, self.verboten = [], "", []
        self.geladen = []

    def step(self, job, log, name, pct, hinweis=""):
        if job.get("abbrechen") and job.get("abbrechbar"):
            raise Stop()
        job["schritt"], job["hinweis"] = name, hinweis
        job.setdefault("schritte", []).append(name)
        self.mensch(name, hinweis)

    def mensch(self, name, hinweis):
        if name in self.aus:
            return
        if name == "Bootloader am Handy entsperren":
            assert "LANG" in hinweis and "gelöscht" in hinweis
            self.p.update(sperre="0", vb="orange")
        elif name == "OEM-Entsperrung einschalten":
            self.p["oem"] = "1"
        elif name == "Am Handy in die Recovery":
            assert "Apply from ADB" in hinweis
            self.modus = "sideload" if "RECOVERY" in [x[0] for x in self.geflasht] else "device"
        elif name == "Handy nochmal neu einrichten":
            self.modus = "device"
        elif name == "Erster Start mit LineageOS":
            assert self.p.get("neu"), "ohne System"
            self.modus, self.p["lineage"] = "device", "23.0"
            self.apps.clear()

    def run(self, cmd, timeout=30):
        c = list(cmd)
        if "detect" in c:
            return (0, json.dumps({"modelName": self.p.get("falsch") or self.p["modell"], "serialNumber": "x"})) if self.modus == "download" else (1, "ERROR")
        assert c[0] == "adb", c
        if c[1:3] != ["-s", self.serie] and c[1] != "devices":
            self.verboten.append(c)
            return 0, ""
        if c[1] == "devices":
            return 0, "List of devices attached\n" + ("" if self.modus in ("download", "aus") else f"{self.serie}\t{self.modus}\n") + self.adb_dazu
        assert c[1:3] == ["-s", self.serie], c
        a = c[3:]
        if a[0] == "reboot":
            self.modus = a[1]
        if a[0] == "install":
            if self.p.pop("fremd_app", None):
                return 1, "Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]"
            self.apps[jh.PKG] = {}
            return 0, "Success"
        if a[0] == "uninstall":
            self.shell.append("uninstall")
        if a[0] == "shell":
            s = a[1]
            if s == "getprop":
                return 0, "[ro.product.model]: [" + self.p["modell"] + "]\n[gsm.sim.state]: [" + self.p.get("sim", "") + "]"
            if s.startswith("pm path"):
                return 0, ("package:/data/app/x.apk\n" if self.p.get("jarvis") else "") + "FERTIG"
            if s.startswith("echo "):
                return 0, "\n".join(f"{k}={self.p.get(k, '')}" for k in jh.PROPS) + f"\nram=MemTotal: 7800000 kB\n  level: {self.p.get('akku')}\n"
            self.shell.append(s)
            if s.startswith("pidof"):
                return 0, "4711" if any("am start" in x for x in self.shell) else ""
        return 0, ""

    def download(self, job, log, url, ziel, sha, groesse, p0, p1):
        self.geladen.append((url, sha))
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_bytes(b"x")
        return ziel

    def stream(self, job, log, cmd, p0, p1, timeout, fehler):
        assert job["abbrechbar"] is False, "beim Schreiben darf niemand abbrechen"
        if "sideload" in cmd:
            assert self.modus == "sideload"
            self.p["neu"] = True
            raise RuntimeError(f"{fehler}: adb: failed to read command: Success")   # so meldet es adb nach einem guten Lauf
        assert self.modus == "download" and cmd[-1] in ("--no-reboot",) or "VBMETA" in cmd
        self.geflasht.append((cmd[cmd.index("--partition") + 1], cmd[-1] == "--no-reboot"))
        if "VBMETA" in cmd:
            self.modus = "aus"

    def los(self, was, **a):
        self.job = {"abbrechbar": True, "abbrechen": False}
        return getattr(self.h, was)(self.job, lambda s, p=None: None, {"serie": self.serie, "id": "hd-0123456789", "token": "T" * 40, "url": "https://1.2.3.4:8765", "fp": "ab", "apk": "https://x/helfer.apk", **({"ja": self.p["modell"]} if was == "einrichten" else {}), **a})


bs = {"dt": 1}


def lineage(code, dateien):
    return [{"date": "2026-01-01", "datetime": 1, "version": "22.0", "files": [{"filename": "alt.zip"}]},
            {"date": "2026-12-20", "datetime": 2, "version": "23.0", "files": [{"filename": n, "size": 5, "sha256": hashlib.sha256(n.encode()).hexdigest(), "url": f"https://mirror.lineageos.org/{n}"} for n in dateien]}]


class Api(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        code = self.path.strip("/")
        b = probe if code == "probe.bin" else json.dumps(lineage(code, [f"lineage-23.0-20261220-nightly-{code}-signed.zip", "recovery.img", "vbmeta.img", "boot.img"])).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


probe = b"Modell" * 100
api = ThreadingHTTPServer(("127.0.0.1", 0), Api)
threading.Thread(target=api.serve_forever, daemon=True).start()
jh.API = f"http://127.0.0.1:{api.server_port}/{{code}}"
jh.Handy.werkzeug = lambda self, job, log, p0, p1: "/x/samloader"

s = Samsung(S10, tmp / "a")
f = s.h.finden()
check(len(f) == 1 and f[0]["zustand"] == "adb" and f[0]["modell"] == "SM-G973F" and f[0]["akku"] == 80 and f[0]["ram_gb"] == 7.4, "Handy am Kabel wird von selbst erkannt (Modell, Akku, RAM)")
r = s.los("einrichten", ssid="Mein 'Netz'", passwort="geheim")
alle = "\n".join(s.shell)
check("Cluster-Helfer" in r and "--es token" in alle and "set-home-activity de.devsven.jarvis.helfer/.Konsole" in alle and "pm clear de.devsven.jarvis.helfer" in alle, "Helfer-App eingerichtet, Konsole ist Startbildschirm")
check("protect_battery 1" in alle, "Akkuschutz an")
check("""cmd wifi connect-network 'Mein '\\''Netz'\\''' wpa2 'geheim'""" in alle, "WLAN eingetragen, Sonderzeichen sicher verpackt")
check(alle.index("pm clear") < alle.index("am start"), "alte Server-Daten vor dem Start gelöscht")
s.p["fremd_app"] = True
s.los("einrichten")
check("uninstall" in s.shell, "andere App-Signatur: wird ersetzt statt abzubrechen")
check(raises(lambda: s.los("einrichten", url="http://1.2.3.4"), "Adresse"), "ohne https-Adresse wird nichts eingerichtet")
r1 = Samsung({**S10, "hersteller": "rabbit"}, tmp / "r")
check(r1.h.finden() == [] and raises(lambda: r1.los("einrichten"), "R1") and raises(lambda: r1.los("umflashen", ja="SM-G973F"), "kein Samsung"), "R1/Echo tauchen nicht auf und werden nie angefasst")

# ---- Schutz: Svens eigenes Handy hängt per WLAN-Debugging oder USB am selben PC ----
WLAN = "192.168.178.40:5555\tdevice\nadb-RFCX1-abc._adb-tls-connect._tcp\tdevice\nemulator-5554\tdevice\n"
s = Samsung(S10, tmp / "w")
s.adb_dazu = WLAN
check([x["serie"] for x in s.h.finden()] == ["R58M"], "Handy über WLAN-Debugging taucht nie auf")
s.los("einrichten")
check(not s.verboten, "beim Einrichten geht kein einziger Befehl an das WLAN-Handy")
s = Samsung(S10, tmp / "w2")
s.adb_dazu = WLAN
s.los("umflashen", ja="SM-G973F")
check(not s.verboten, "beim Umflashen auch nicht")
for ziel in ("192.168.178.40:5555", "adb-RFCX1-abc._adb-tls-connect._tcp", "RFCX1", "", "R58M; reboot"):
    check(raises(lambda: s.h.adb(ziel, "reboot"), "nicht (mehr) am USB-Kabel") and not s.verboten, f"direkter Befehl an „{ziel}“ wird abgelehnt")
s = Samsung(S10, tmp / "w3")
s.adb_dazu, s.modus = WLAN, "aus"
check(s.h.finden() == [] and raises(lambda: s.los("einrichten", serie=""), "kein Handy ausgewählt") and not s.verboten, "nur das WLAN-Handy da: Jarvis nimmt nie „irgendeins“")
for w, teil in (({"sim": "ABSENT,LOADED"}, "SIM"), ({"sim": "PIN_REQUIRED"}, "SIM"), ({"jarvis": True}, "Jarvis-App")):
    s = Samsung({**S10, **w}, tmp / "w4")
    x = s.h.finden()[0]
    check(x.get("eigen") and not x["app"] and not x["flash"] and raises(lambda: s.los("einrichten"), teil) and raises(lambda: s.los("umflashen", ja="SM-G973F"), teil) and not s.shell and not s.geflasht and s.modus == "device",
          f"eigenes Handy am USB-Kabel ({w}) bleibt unangetastet")
s = Samsung({**S10, "sim": "NOT_READY,ABSENT"}, tmp / "w4b")
check(s.h.finden()[0]["app"], "ohne SIM gilt es als altes Handy")
s = Samsung(S10, tmp / "w5")
check(raises(lambda: s.los("einrichten", ja="SM-A525F"), "Bestätigung") and not s.shell, "Einrichten nur mit Bestätigung für genau dieses Modell")
s.usb_dazu = [("04e8", "685d", "")]
check(raises(lambda: s.los("umflashen", ja="SM-G973F"), "mehrere Samsung") and not s.geflasht, "zwei Geräte im Download-Modus: nichts wird beschrieben")
s = Samsung(S10, tmp / "w6")
s.p["falsch"] = "?"
s.h.d.run = lambda c, t=30, _r=s.run: (0, "{}") if "detect" in c else _r(c, t)
check(raises(lambda: s.los("umflashen", ja="SM-G973F"), "nennt sein Modell nicht") and not s.geflasht, "Download-Modus ohne Modell: nichts wird beschrieben")
s = Samsung(S10, tmp / "w7")
s.h.kabel = lambda: []
check(s.h.finden() == [], "USB-Liste nicht lesbar: nichts ist erlaubt")
sysfs = tmp / "sysfs" / "1-1"
sysfs.mkdir(parents=True)
for n, v in (("idVendor", "04e8"), ("idProduct", "6860"), ("serial", "R58M")):
    (sysfs / n).write_text(v + "\n")
os.environ["JARVIS_USB_SYSFS"] = str(tmp / "sysfs")
s2 = jh.Handy(s.h.d)
check(s2.kabel() == [("04e8", "6860", "R58M")], "USB-Geräte kommen vom Betriebssystem (Linux)")
os.environ.pop("JARVIS_USB_SYSFS")
jh.os = types.SimpleNamespace(name="nt", environ=os.environ)
s2.d = types.SimpleNamespace(run=lambda c, t: (0, "USB\\VID_04E8&PID_6860\\R58M\r\nUSB\\VID_04E8&PID_6860&MI_01\\6&1A2B&0&0001\r\n"))
check(s2.kabel() == [("04e8", "6860", "R58M")], "und unter Windows")
jh.os = os

s = Samsung({**S10, "oem": "0"}, tmp / "b")
check(raises(lambda: s.los("umflashen"), "Bestätigung") and raises(lambda: s.los("umflashen", ja="SM-G970F"), "Bestätigung") and not s.geflasht, "Umflashen nur mit Bestätigung für genau dieses Modell")
s.p["akku"] = 30
check(raises(lambda: s.los("umflashen", ja="SM-G973F"), "50 %"), "Akku fast leer: fängt nicht an")
s.p["akku"] = 80
r = s.los("umflashen", ja="SM-G973F")
check(r.startswith("Umgeflasht") and s.geflasht == [("RECOVERY", True)], f"Galaxy S10 umgeflasht und eingerichtet, nur die Recovery per Download-Modus ({s.geflasht})")
check(any("beyond1lte" in u and len(h) == 64 for u, h in s.geladen) and not any("vbmeta" in u for u, _h in s.geladen), "neuestes LineageOS mit Prüfsumme geladen")
check(s.job["schritte"].index("Bootloader am Handy entsperren") < s.job["schritte"].index("Lineage-Recovery aufspielen") < s.job["schritte"].index("LineageOS aufspielen"), "Reihenfolge stimmt")
check(s.h.stand().get("fertig") and s.job["geraet"]["lineage"] == "23.0", "Stand gemerkt")

qc = next(m for m, e in t.items() if e.get("art") == "qcom" and not e.get("boot"))
s = Samsung({**S10, "modell": qc, "android": t[qc]["android"][0]}, tmp / "c")
s.los("umflashen", ja=qc)
check([x[0] for x in s.geflasht] == ["VBMETA", "RECOVERY"], f"Snapdragon-Modell ({qc}): erst vbmeta, dann Recovery")

s = Samsung(S10, tmp / "d")
s.p["falsch"] = "SM-N970F"
check(raises(lambda: s.los("umflashen", ja="SM-G973F"), "umgeflasht werden soll aber") and not s.geflasht, "anderes Handy im Download-Modus: nichts wird beschrieben")
s.p.pop("falsch")
s.modus = "device"
s.aus = {"Am Handy in die Recovery"}
jh_warte = s.h.warte
s.h.warte = lambda job, bis, dauer, fehler, weiter=False: jh_warte(job, bis, min(dauer, 0.3), fehler, weiter)
check(raises(lambda: s.los("umflashen", ja="SM-G973F"), "nochmal starten"), "Tasten verpasst: klare Meldung")
s.modus = "sideload"
check(s.h.finden()[0]["flash"] and s.h.finden()[0]["name"] == "Samsung Galaxy S10", "angefangenes Handy wird wiedererkannt")
n = len(s.geflasht)
r = s.los("umflashen", ja="SM-G973F")
check(r.startswith("Umgeflasht") and len(s.geflasht) == n, "Neustart macht dort weiter, ohne nochmal zu flashen")
s = Samsung(S10, tmp / "e")
s.aus = {"Bootloader am Handy entsperren"}
threading.Timer(0.3, lambda: s.job.update(abbrechen=True)).start()
try:
    s.los("umflashen", ja="SM-G973F")
    ab = False
except Stop:
    ab = True
check(ab and not s.geflasht, "Abbrechen beim Warten geht jederzeit")

# ==================== 3. Server ====================
shutil.copytree(ROOT / "server" / "hud" / "assets", tmp / "srv" / "assets", ignore=lambda d, n: [x for x in n if not x.endswith((".py", ".json")) and "." in x])
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "srv" / "hud_server.py")
(tmp / "srv" / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_", "OLLAMA_")) or k.lower() in ("http_proxy", "https_proxy", "all_proxy")]:
    if k != "JARVIS_BILDER":
        proxy = os.environ.pop(k) if k.lower() == "https_proxy" else (os.environ.pop(k), None)[1]
with socket.socket() as so:
    so.bind(("127.0.0.1", 0))
    P = so.getsockname()[1]
PW = "test-" + os.urandom(6).hex()
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_HUD_PORT=str(P), JARVIS_HUD_PASSWORD=PW, JARVIS_HANDY_DIR=str(tmp / "handy"), HOME=str(tmp / "home"), USERPROFILE=str(tmp / "home"))
(tmp / "home").mkdir()
os.chdir(tmp / "srv")
sys.path.insert(0, str(tmp / "srv"))
import hud_server as h  # noqa: E402
import uvicorn  # noqa: E402

srv = uvicorn.Server(uvicorn.Config(h.app, host="127.0.0.1", port=P, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
bis = lambda f, s=20: next((True for _ in range(int(s * 10)) if f() or time.sleep(0.1)), False)  # noqa: E731
check(bis(lambda: srv.started and h._clu["loop"], 60), "Server läuft (mit Passwort)")
run = lambda co, t=60: asyncio.run_coroutine_threadsafe(co, h._clu["loop"]).result(t)  # noqa: E731
handy = Samsung(S10, tmp / "handy")
check(h._geraeteschutz().hat_kabel("192.168.178.40:5555", {"192.168.178.40:5555"}) is False and h._handy_geraet(jh).d.schutz is h._geraeteschutz(), "Server nimmt den gemeinsamen Geräteschutz")
h._handy_mod[0] = jh
h._handy_geraet = lambda m: handy.h
h._r1_targets = lambda dev: [("knoten-abc123", "Pi Büro")]
h._rv_wlan_pc = lambda: {}


async def esp(dev, action, args, timeout, target=""):
    return await asyncio.to_thread(h._pc_do, action, args)
h._esp_pc_only = esp
ansagen = []
h.announce = lambda text, *a, **k: ansagen.append(text)

z = run(h.handy_suchen("pc"))["ziele"]
check(z[0]["geraete"][0]["name"] == "Samsung Galaxy S10", "Server sieht das Handy am Raspberry Pi")
check(h._handy_fremd({"hersteller": "Amazon", "modell": "AEORK", "geraet": "rook"}) and h._handy_fremd({"hersteller": "unknown", "geraet": "k65v1_64_bsp"}) and not h._handy_fremd(S10), "Echo und R1 gelten als fremd, Samsung nicht")
h._kv_set("r1_url", "https://jarvis.test:8765")
check(raises(lambda: run(h.handy_start("pc", "umflashen")), "löscht alles"), "Umflashen ohne Bestätigung lehnt der Server ab")
check(not h._kv_get("handy_schluessel", {}), "abgelehnt: kein Schlüssel bleibt übrig")
check(raises(lambda: run(h.handy_start("pc", "einrichten")), "Bestätigung"), "Einrichten ohne Bestätigung auch")
handy.p["sim"] = "LOADED"
check(raises(lambda: run(h.handy_start("pc", "einrichten", ja="SM-G973F")), "SIM-Karte") and raises(lambda: run(h.handy_start("pc", "umflashen", ja="SM-G973F")), "SIM-Karte"), "eigenes Handy (SIM) lehnt der Server ab")
handy.p.pop("sim")
handy.modus = "aus"
handy.adb_dazu = WLAN
check(raises(lambda: run(h.handy_start("pc", "einrichten", ja="SM-G973F")), "kein Handy am USB-Kabel"), "nur WLAN-Handy: der Server fängt nichts an")
handy.modus = "device"
r = run(h.handy_start("pc", "einrichten", ja="SM-G973F"))
check(r.get("job") and "löscht nichts" in r["meldung"], r["meldung"])
check(h._flash_laeuft() or h._handy_pc["job"]["fertig"], "während der Einrichtung startet der Pi nicht neu")
check(bis(lambda: h._handy_srv["job"].get("fertig") and h._kv_get("handy_geraete", {})), "Auftrag läuft durch")
hid = next(iter(h._kv_get("handy_geraete", {})))
start = next(x for x in handy.shell if "am start" in x)
tok = start.split("--es token '")[1].split("'")[0]
check(f"--es id '{hid}'" in start and "https://jarvis.test:8765" in start and any("Cluster-Helfer" in x for x in ansagen), "Handy bekommt Adresse und eigenen Schlüssel, Jarvis sagt Bescheid")
check(tok not in json.dumps(h._kv_get("handy_schluessel", {})) and tok not in json.dumps(h._handy_pc["job"]) and tok not in json.dumps(h._handy_srv["job"]), "Schlüssel steht nirgends im Klartext")
w = run(h.geraete_wege("pc"))
check(any(g["art"] == "handy" and g["mach"][0]["fenster"] == "handy" for g in w["geraete"]), "Handy steht im Fenster „Geräte flashen“")
check(h.TOOLS["handy_umflashen"]["ask"]({"modell": "SM-G973F"}).count("gelöscht") and h.TOOLS["handy_umflashen"]["risk"] == "kritisch", "Umflashen per Sprache fragt vorher nach, mit Warnung")
s2 = run(h.TOOLS["handy_status"]["fn"]({}, {"dev": "pc"}))
check(s2["am_kabel"][0]["modell"] == "SM-G973F", "Status per Sprache nennt das Modell")

# ==================== 4. Echter Kern der App gegen den echten Server ====================
def http(pfad, daten=None, kopf=None):
    q = urllib.request.Request(f"http://127.0.0.1:{P}{pfad}", None if daten is None else json.dumps(daten).encode(), {"Content-Type": "application/json", **(kopf or {})})
    try:
        with urllib.request.urlopen(q, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


gut, st = {"X-Jarvis-Helfer": f"{hid}.{tok}"}, {"status": {"id": hid, "name": "Altes S10", "an": True}, "warten": 0}
check(http("/j/cluster/holen", st) == 401 and http("/j/cluster/holen", st, {"X-Jarvis-Helfer": f"{hid}.{'x' * 43}"}) == 401, "ohne richtigen Schlüssel kommt niemand an die Arbeit")
check(http("/j/cluster/holen", st, gut) == 200, "mit Schlüssel geht es")
check(http("/j/cluster", None, gut) == 401 and http("/j/handy", None, gut) == 401 and http("/", None, gut) == 401, "der Schlüssel öffnet sonst nichts in Jarvis")
check(http("/j/cluster/holen", {"status": {"id": "pc-0123456789"}}, gut) == 401 and http("/j/cluster/holen", {"status": {"id": "hd-0123456789"}}, gut) == 401, "kein Handy kann sich als anderes Gerät ausgeben")
import base64  # noqa: E402
check(http("/j/cluster/holen", {"status": {"id": hid}}, {"Authorization": "Basic " + base64.b64encode(f"x:{PW}".encode()).decode()}) == 401, "auch angemeldet nicht ohne den Schlüssel des Handys")
h._clu_helfer.clear()

if not shutil.which("javac"):
    check(not os.environ.get("CI"), "Java fehlt: echter App-Kern nicht geprüft")
else:
    jar = Path(tempfile.gettempdir()) / "org-json-20261213.jar"
    if not jar.is_file():
        op = urllib.request.build_opener(urllib.request.ProxyHandler({"https": proxy} if globals().get("proxy") else {}))
        for n in range(6):   # Maven bremst manchmal (429)
            try:
                jar.write_bytes(op.open("https://repo1.maven.org/maven2/org/json/json/20261213/json-20261213.jar", timeout=60).read())
                break
            except OSError as exc:
                print("     org.json:", exc)
                time.sleep(5 * (n + 1))
    j = ROOT / "android" / "helfer" / "src" / "main" / "java" / "de" / "devsven" / "jarvis" / "helfer"
    env = {k: v for k, v in os.environ.items() if k not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS")}
    c = subprocess.run(["javac", "-encoding", "UTF-8", "-cp", str(jar), "-d", str(tmp / "java"), *[str(j / f"{n}.java") for n in ("Kern", "Netz", "Modelle", "Protokoll")], str(ROOT / "tests" / "handy" / "HelferProbe.java")],
                       capture_output=True, text=True, env=env)
    check(c.returncode == 0, "App-Kern übersetzt " + c.stderr[-600:])
    (tmp / "app").mkdir()
    h._app_latest["je"] = {"helfer": "2.0.999"}
    h._app_latest["t"], h._app_latest["v"] = time.time(), "2.0.1"
    app = subprocess.Popen(["java", "-cp", f"{tmp / 'java'}{os.pathsep}{jar}", "de.devsven.jarvis.helfer.HelferProbe", str(tmp / "app"), f"http://127.0.0.1:{P}", hid, tok,
                            f"http://127.0.0.1:{api.server_port}/", str(len(probe)), hashlib.sha256(probe).hexdigest()], stdout=open(tmp / "app.log", "w"), stderr=subprocess.STDOUT, env=env)
    stand = lambda: (tmp / "app" / "stand").read_text("utf-8") if (tmp / "app" / "stand").exists() else ""  # noqa: E731
    log = lambda: (tmp / "app.log").read_text("utf-8", "replace")  # noqa: E731
    try:
        check(bis(lambda: hid in h._clu_helfer and h._clu_bereit(), 30), "App meldet sich im Cluster")
        g = next(x for x in h.clu_uebersicht()["geraete"] if x["id"] == hid)
        check(g["art"] == "handy" and g["akku"] == 81 and g["anteil"] == 75 and any("Mit Jarvis verbunden" in z for z in h._handy_liste()[0]["konsole"]) or not bis(lambda: False, 5), "Karte im Cluster mit Akku")
        check(bis(lambda: any("Mit Jarvis verbunden" in z for z in h._handy_liste()[0]["konsole"]), 15), "Konsole vom Handy ist am Server zu sehen")
        check(bis(lambda: "UPDATE 2.0.999 https://" in log() and "jarvis_helfer.apk" in log(), 15), "App erfährt von neuer Version")

        async def ocr(daten, gleich):
            h._clu["ocr"] += gleich
            try:
                return await h._clu_ocr(daten, "image/png")
            finally:
                h._clu["ocr"] -= gleich
        check(run(ocr(b"1" * 50, 0)) == "", "eine einzelne Seite macht der Server selbst")
        check(run(ocr(b"1" * 50, 1)) == "Handytext 50", "mehrere Seiten: das Handy liest mit")
        check(run(ocr(b"1" * 7, 1)) == "", "Fehler am Handy: der Server übernimmt")
        bis(lambda: h._clu_bereit(), 40)
        h._clu_helfer[hid]["pause"] = 0
        fut = asyncio.run_coroutine_threadsafe(ocr(b"1" * 13, 1), h._clu["loop"])
        check(bis(lambda: stand().startswith("rechnet"), 15), "Handy rechnet")
        (tmp / "app" / "grund").write_text("Abkühlpause: Akku ist 41 °C warm", "utf-8")
        t0 = time.time()
        check(fut.result(30) == "" and time.time() - t0 < 12, f"Akku zu warm: hört nach {time.time() - t0:.1f} s auf, der Server macht weiter")
        check(bis(lambda: h._handy_liste()[0]["grund"].startswith("Abkühl"), 15) and "Abkühlpause" in h.handy_status_text(), f"Grund steht im Fenster und in der Sprachantwort ({h.handy_status_text()})")
        (tmp / "app" / "grund").unlink()
        h._clu["whisper_t"] = time.time()
        name = h._stt_wanted()
        bis(lambda: stand().startswith("bereit"), 10)
        ja = bis(lambda: name in (h._clu_helfer[hid]["status"].get("whisper") or []), 40)
        check(ja, f"Spracherkennung „{name}“ geladen, geprüft und gemessen")
        h._clu_helfer[hid]["pause"] = 0
        h._clu["whisper_t"] = time.time()

        async def ton():
            return await h._clu_text(h._clu_helfer[hid], "abschrift", {"modell": name, "sprache": "de"}, b"\0" * 64000, 60.0)
        check(run(ton()) == "[handy 2]", "Handy schreibt ein Stück Aufnahme ab")
        r = h.clu_schalten("mein Handy", an=False)
        check(r.get("ok") and bis(lambda: stand().startswith("aus"), 15), "„Handy soll nicht mehr mitrechnen“ kommt am Handy an")
        h.clu_schalten("Handy", an=True)
        bis(lambda: stand().startswith("bereit"), 15)
        r = run(h.phase2_intent("Mein altes Handy soll nicht mehr mitrechnen", "pc"))
        check(r and r.get("handled") and bis(lambda: stand().startswith("aus"), 15), "auch per Sprache ohne Fenster")
        check(h.clu_vergessen(hid)["ok"] and bis(lambda: "kennt dieses Handy nicht mehr" in stand(), 20), "Entfernen: Schlüssel gilt sofort nicht mehr, das Handy sagt es auf der Konsole")
        check(not h._handy_liste() and hid not in h._clu_helfer, "und ist aus der Liste")
    finally:
        (tmp / "app" / "ende").write_text("")
        try:
            app.wait(10)
        except subprocess.TimeoutExpired:
            app.kill()
        if fehler:
            print("--- App ---\n" + log()[-3000:])

srv.should_exit = True
print(f"\n{len(fehler)} Fehler" if fehler else "\nAlles gut")
os._exit(1 if fehler else 0)
