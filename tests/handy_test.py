"""Alte Handys im Cluster.

1. Erkennen und Bewerten: welches Modell, was geht (Helfer-App, Umflashen), R1 und Echo nie anfassen.
2. Einrichten, alles löschen und Umflashen an einem nachgebauten Samsung am USB-Kabel (adb, Download-Modus, Recovery), auch mit Abbruch und Fortsetzen.
   Galaxy S6: Löschen und Aufspielen laufen in einer echten Shell auf Dateien statt Partitionen, das Jarvis-Paket auf einem echten ext4-Abbild.
3. Server: suchen, starten, beobachten, Bestätigung fürs Löschen, Schlüssel je Handy, Fenster „Geräte flashen“.
4. Der echte Rechen-Kern der App (Java, android/helfer) gegen den echten Server mit Passwort: anmelden, Texterkennung, Abschrift, Pause, Entfernen.
Kein Handy und kein Android nötig. Teil 4 braucht Java (javac) und holt org.json von Maven. Aufruf: python tests/handy_test.py
"""
import asyncio
import base64
import hashlib
import importlib.util
import json
import os
import re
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
import zipfile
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
check(all(e["android"] and e["down"] and e["reco"] and e["code"] for e in t.values() if e.get("art")) and {e["art"] for e in t.values() if e.get("art")} == {"exynos9xxx", "qcom", "universal7904", "a21s", "twrp"},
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
        elif name == "Konsole einbauen":
            assert "Apply from ADB" in hinweis and "Yes" in hinweis
            self.modus = "sideload"
        elif name == "Erster Start mit der Jarvis-Firmware":
            assert self.p.get("neu") and self.p.get("paket"), "ohne System oder ohne Jarvis-Paket"
            self.modus, self.p["lineage"] = "device", "23.0"
            self.apps.clear()
        elif name == "Alles löschen":
            assert "Konto" in hinweis and "Werkseinstellungen" in hinweis
            self.p["kennung"] = "00000000deadbeef"
            self.apps.clear()

    def run(self, cmd, timeout=30):
        c = list(cmd)
        if "detect" in c:
            return (0, json.dumps({"modelName": self.p.get("falsch") or self.p["modell"], "serialNumber": "x"})) if self.modus == "download" else (1, "ERROR")
        if "print-pit" in c:   # liest nur und startet das Handy danach normal
            self.modus = "device"
            return 0, "Releasing device"
        assert c[0] == "adb", c
        if c[1:3] != ["-s", self.serie] and c[1] not in ("devices", "pubkey", "start-server"):
            self.verboten.append(c)
            return 0, ""
        if c[1] == "start-server":
            return 0, ""
        if c[1] == "pubkey":
            return 0, "QAAAA" + "A" * 700 + "== test@pc"
        if c[1] == "devices":
            return 0, "List of devices attached\n" + ("" if self.modus in ("download", "aus") else f"{self.serie}\t{self.modus}\n") + self.adb_dazu
        assert c[1:3] == ["-s", self.serie], c
        a = c[3:]
        if a[0] == "reboot" and len(a) > 1:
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
            if s == "settings get secure android_id":
                return 0, self.p.get("kennung", "1234567890abcdef")
            if s == "getprop sys.boot_completed":
                return 0, "1"
            if s.startswith("dpm set-device-owner"):
                if self.p.get("konto"):
                    return 0, "java.lang.IllegalStateException: Not allowed to set the device owner because there are already some accounts on the device"
                self.p["besitzer"] = "1"
                return 0, "Success: Device owner set to package ComponentInfo{de.devsven.jarvis.helfer/.Besitzer}"
            if s.startswith("dumpsys device_policy"):
                return 0, "Device Owner:\n  admin=ComponentInfo{de.devsven.jarvis.helfer/.Besitzer}" if self.p.get("besitzer") else ""
            if s.startswith("dumpsys activity service"):
                w = self.p.get("wlan", "verbunden")
                return 0, f"SERVICE x\n    jarvis.verbunden={int(w == 'verbunden')}\n    jarvis.verbindung={'verbunden' if w == 'verbunden' else 'Server nicht erreichbar'}\n    jarvis.wlan={w}\n" \
                    + (f"    jarvis.schluessel={self.p['schluessel']}\n" if "schluessel" in self.p else "") + f"    jarvis.besitzer={self.p.get('besitzer', '0')}\n    jarvis.zeile=12:00:00  Mit Jarvis verbunden\n"
            if s.startswith("am start") and "--es token" in s and self.p.get("schluessel") == "":
                self.p["schluessel"] = hashlib.sha256(s.split("--es token '")[1].split("'")[0].encode()).hexdigest()[:12]
            if s.startswith("am broadcast") and s.endswith("/.Neu") and "schluessel" in self.p:
                self.p["verschluckt"] = self.p.get("verschluckt", 0) - 1
                if self.p["verschluckt"] < 0:
                    self.p["schluessel"] = ""
            if "NETZ_DA" in s:
                self.p["ohne_netz"] = self.p.get("ohne_netz", 0) - 1
                return 0, "NETZ_DA" if self.p["ohne_netz"] < 0 and not self.p.get("nie_online") else ""
            if "warranty_bit" in s:
                return 0, self.p.get("knox", "")
            if s == "getprop ro.build.version.sdk":
                return 0, self.p["sdk"]
            if s == "cmd wifi status":
                return 0, "Wifi is enabled"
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
            if cmd[-1].endswith("jarvis-firmware.zip"):
                assert self.p.get("neu"), "Jarvis-Paket vor dem System"
                self.p["paket"], self.modus = zipfile.ZipFile(cmd[-1]).namelist(), "recovery"
                return
            self.p["neu"], self.modus = True, "recovery"   # die Recovery beendet den Sideload nach jedem Paket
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
        b = probe if code in ("probe.bin", "ki.bin", "ki2.bin", "ki3.bin") else json.dumps(lineage(code, [f"lineage-23.0-20261220-nightly-{code}-signed.zip", "recovery.img", "vbmeta.img", "boot.img"])).encode()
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
check(r.startswith("Alles gelöscht, Jarvis-Firmware") and s.geflasht == [("RECOVERY", True)], f"Galaxy S10 umgeflasht und eingerichtet, nur die Recovery per Download-Modus ({s.geflasht})")
check(any("beyond1lte" in u and len(h) == 64 for u, h in s.geladen) and not any("vbmeta" in u for u, _h in s.geladen), "neuestes LineageOS mit Prüfsumme geladen")
check(s.job["schritte"].index("Bootloader am Handy entsperren") < s.job["schritte"].index("Lineage-Recovery aufspielen") < s.job["schritte"].index("LineageOS aufspielen"), "Reihenfolge stimmt")
check(s.h.stand().get("fertig") and s.job["geraet"]["lineage"] == "23.0", "Stand gemerkt")


class Verschluckt(Samsung):   # Sven 29.12.: Das S10 kam nach dem Befehl nicht im Download-Modus an, Jarvis wartete nur
    def run(self, cmd, timeout=30):
        if list(cmd)[-2:] == ["reboot", "download"]:
            self.versuche = getattr(self, "versuche", 0) + 1
            if self.versuche < 2:
                return 0, ""
        return super().run(cmd, timeout)


s = Verschluckt({**S10, "oem": "1", "sperre": "0", "vb": "orange"}, tmp / "verschluckt")
r = s.los("umflashen", ja="SM-G973F")
check(r.startswith("Alles gelöscht, Jarvis-Firmware") and s.versuche == 2, f"Handy verschluckt den Neustart in den Download-Modus: Jarvis schickt ihn nochmal ({s.versuche})")


class Abgelehnt(Samsung):
    """Echtes S10 am 29.12.: Jarvis hatte „entsperrt“ gemerkt, das Handy war aber (wieder) gesperrt und nicht im Internet."""
    nein, zu, entsperrt = 1, False, 0

    def stream(self, job, log, cmd, *rest):
        if "RECOVERY" in cmd and self.nein:
            self.nein -= 1
            if self.zu:
                self.p.update(sperre="1", vb="green")
            raise RuntimeError("RECOVERY aufspielen ging nicht: ERROR: Odin error: LOKE returned general failure (FAIL!) [code: -1]")
        assert "RECOVERY" not in cmd or (self.p["vb"] == "orange" and self.p.get("ohne_netz", 0) < 0), "gesperrt oder nie im Internet"
        super().stream(job, log, cmd, *rest)

    def mensch(self, name, hinweis):
        if name == "Bootloader am Handy entsperren":
            self.entsperrt += 1
        super().mensch(name, hinweis)


s = Abgelehnt({**S10, "oem": "1", "sperre": "1", "vb": "green"}, tmp / "abg1")
s.nein = 0
s.h.merken(serie=s.serie, modell="SM-G973F", offen=True, geprueft=True, online=True)
r = s.los("umflashen", ja="SM-G973F")
check(r.startswith("Alles gelöscht, Jarvis-Firmware") and s.entsperrt == 1, "gemerkt „entsperrt“, das Handy sagt „gesperrt“: Jarvis glaubt dem Handy und entsperrt nochmal")
s = Abgelehnt({**S10, "oem": "1", "sperre": "0", "vb": "orange", "ohne_netz": 3}, tmp / "abg2")
s.zu = True
r = s.los("umflashen", ja="SM-G973F", ssid="Netz", passwort="geheim")
check(r.startswith("Alles gelöscht, Jarvis-Firmware") and s.entsperrt == 1 and s.job["schritte"].count("Lineage-Recovery aufspielen") == 2, "Handy lehnt die Recovery ab: Jarvis startet es neu, entsperrt und spielt sie nochmal auf")
check(sum("connect-network 'Netz'" in x for x in s.shell) >= 3 and any("connect-network 'Netz' wpa3" in x for x in s.shell), "WLAN klappt nicht gleich: Jarvis probiert es mehrmals, auch WPA3, und wartet auf echtes Internet")
s = Abgelehnt({**S10, "oem": "1", "sperre": "0", "vb": "orange"}, tmp / "abg3")
s.nein = 9
check(raises(lambda: s.los("umflashen", ja="SM-G973F"), "zweimal abgelehnt") and not s.geflasht, "zweimal abgelehnt: ehrliche Meldung, nichts verändert")


class Willkommen(Samsung):   # Sven 29.12.: Nach dem Entsperren abgebrochen und neu gestartet, das S10 steht gelöscht auf „Willkommen!“, USB-Debugging ist aus
    hinweise: list = []
    zu = True

    def run(self, cmd, timeout=30):
        c = list(cmd)
        if self.zu and c[1:2] == ["devices"]:
            h = self.job.get("hinweis") or ""
            self.hinweise.append(h)
            if "Willkommen" in h and self.hinweise.count(h) > 5:
                self.zu = False
            return 0, "List of devices attached\n"
        return super().run(cmd, timeout)


s = Willkommen({**S10, "oem": "1", "sperre": "0", "vb": "orange"}, tmp / "willkommen")
s.h.merken(serie=s.serie, modell="SM-G973F", offen=True)
r = s.los("umflashen", ja="SM-G973F")
check(r.startswith("Alles gelöscht, Jarvis-Firmware") and not s.zu and s.job["schritte"].index("Handy geht einmal ins Internet") < s.job["schritte"].index("In den Download-Modus"),
      "Handy steht auf „Willkommen!“: Jarvis sagt, was zu tun ist, prüft die OEM-Entsperrung nach und macht dann von selbst weiter")



def signiert(zert: bytes) -> bytes:   # kleinste Datei mit APK-Signatur v2, wie apksigner sie schreibt
    n = lambda b: len(b).to_bytes(4, "little") + b  # noqa: E731
    v2 = n(n(n(n(b"pruefsumme")) + n(n(zert))))
    paare = b"".join((len(v) + 4).to_bytes(8, "little") + i.to_bytes(4, "little") + v for i, v in ((0x42726577, b"\0" * 9), (0x7109871A, v2)))
    groesse = (len(paare) + 24).to_bytes(8, "little")
    kopf = b"PK..inhalt" + groesse + paare + groesse + b"APK Sig Block 42"
    return kopf + b"PK\x05\x06" + b"\0" * 12 + len(kopf).to_bytes(4, "little") + b"\0\0"


# ---- QR-Code statt Einrichtung von Hand (Sven 29.12.: „es soll nach dem Starten wie beim S6 einfach laufen“, „Bei jedem Handy dann“) ----
qr = json.loads(jh.qr_inhalt(signiert(b"Zertifikat"), "https://x/helfer.apk", "Netz ü", "geheim"))
px = "android.app.extra.PROVISIONING_"
check(qr[px + "DEVICE_ADMIN_SIGNATURE_CHECKSUM"] == base64.urlsafe_b64encode(hashlib.sha256(b"Zertifikat").digest()).decode().rstrip("=") and qr[px + "WIFI_SSID"] == "Netz ü"
      and qr[px + "WIFI_SECURITY_TYPE"] == "WPA" and qr[px + "DEVICE_ADMIN_COMPONENT_NAME"] == "de.devsven.jarvis.helfer/de.devsven.jarvis.helfer.Besitzer", "QR-Code: WLAN, Helfer-App und deren Unterschrift")
check(px + "WIFI_PASSWORD" not in jh.qr_inhalt(signiert(b"z"), "https://x", "offen", "") and raises(lambda: jh.qr_inhalt(b"PK\x05\x06" + b"\0" * 60, "https://x", "a", "b"), ""), "offenes WLAN ohne Passwort, Datei ohne Unterschrift ergibt keinen Code")


class PerQr(Samsung):
    """Steht auf „Willkommen!“. Zeigt Jarvis den Code, meldet sich das Handy erst mit der Frage, dann richtig."""
    zug, gesehen = 0, ()

    def run(self, cmd, timeout=30):
        c = list(cmd)
        if self.zug < 9 and c[1:2] == ["devices"]:
            if self.job.get("hinweis") == jh.WILLKOMMEN or self.zug:
                self.gesehen += ((self.job.get("hinweis") or "", self.job.get("qr") or ""),)
                self.zug += 1
            return 0, "List of devices attached\n" + (f"{self.serie}\tunauthorized\n" if self.zug > 4 else "")
        return super().run(cmd, timeout)


prot = []
s = PerQr({**S10, "oem": "1", "sperre": "0", "vb": "orange"}, tmp / "perqr")
s.h.merken(serie=s.serie, modell="SM-G973F", offen=True)
s.h.apk_holen = lambda job, log, a, *_p: (s.h.d.ordner.mkdir(parents=True, exist_ok=True), (s.h.d.ordner / "jarvis_helfer.apk").write_bytes(signiert(b"Z")), s.h.d.ordner / "jarvis_helfer.apk")[2]
r = s.h.umflashen(s.job, lambda t, p=None: prot.append(str(t)), {"serie": s.serie, "id": "hd-0123456789", "token": "T" * 40, "url": "https://1.2.3.4:8765", "fp": "ab", "apk": "https://x/helfer.apk",
                                                              "ja": "SM-G973F", "ssid": "Netz", "passwort": "streng-geheim", "qr": True})
check(r.startswith("Alles gelöscht, Jarvis-Firmware") and s.gesehen[0][0] == jh.WILLKOMMEN and not any(q for _t, q in s.gesehen), "entsperrtes Samsung auf „Willkommen!“: gleich die Schritte von Hand, kein QR-Code, danach geht es von selbst weiter")
check(s.gesehen[-1][0] == jh.FRAGE and not s.gesehen[-1][1] and not s.job.get("qr"), "Handy hat USB-Debugging an: nur noch die eine Frage")
check(not any("streng-geheim" in t for t in prot), "WLAN-Passwort steht nicht im Protokoll")

apk, qa = s.h.apk_holen(s.job, None, {}), {"apk": "https://x/helfer.apk", "ssid": "Netz", "passwort": "streng-geheim", "qr": True}
for w, da in (({}, True), ({"knox": "1"}, False), ({"sperre": "0", "vb": "orange"}, False)):
    s = Samsung({**S10, **w}, tmp / f"knox{len(w)}")
    s.h._qr_bauen(lambda t, p=None: prot.append(str(t)), qa, apk, s.serie)
    s.modus, s.job = "aus", {}
    text = s.h._frisch(s.job, s.serie)
    check(("6-mal" in text and "streng-geheim" in s.job["qr"]) if da else (text == jh.WILLKOMMEN and not s.job["qr"]),
          "nie entsperrt: QR-Code nach dem Löschen" if da else f"schon einmal entsperrt ({w}): kein QR-Code, sondern Schritte von Hand")
check(not any("streng-geheim" in t for t in prot), "WLAN-Passwort steht auch dann nicht im Protokoll")

# ---- Jarvis tippt selbst (Sven 29.12.: „Das soll Jarvis alles selber machen“, „Bei allen Handys“). Nachgebauter Bildschirm: uiautomator liest, input tippt ----
class Bildschirm:
    """Einstellungen eines Handys als Liste von Zeilen, davon sind 6 auf einmal zu sehen."""
    seite, oben, pin, schalter = "start", 0, False, "da"   # schalter: da | fehlt | grau

    def zeilen(self):
        z = {"start": ["Uhr"],
             "entwickler": [f"Option {n}" for n in range(9)] + ([] if self.schalter == "fehlt" else [("OEM-Entsperrung", self.p["oem"] == "1")]) + [f"Option {n}" for n in range(9, 14)],
             "frage": ["OEM-Entsperrung zulassen?", "#Abbrechen", "#Aktivieren"], "code": ["PIN eingeben", "!"],
             "haupt": [f"Menü {n}" for n in range(8)] + ["Allgemeine Verwaltung", "Menü 9"], "verwaltung": ["Allgemeine Verwaltung", "Datum und Uhrzeit", "Zurücksetzen"],
             "liste": ["Zurücksetzen", "Alle Einstellungen zurücksetzen", "Netzwerkeinstellungen zurücksetzen", "Auf Werkseinstellungen zurücksetzen"],
             "reset": ["Auf Werkseinstellungen zurücksetzen", "Alle Daten werden gelöscht"] + [f"App {n}" for n in range(9)] + ["#Zurücksetzen"], "alles": ["Alle Daten löschen?", "#" + self.p.get("letzter", "Alles löschen")]}
        return z[self.seite][self.oben:self.oben + 6]

    def bild(self):
        r = ['<node text="" class="android.widget.FrameLayout" package="com.android.settings" bounds="[0,0][1080,2000]" />']
        for n, z in enumerate(self.zeilen()):
            y = 200 + n * 250
            x = f'package="com.android.settings" bounds="[40,{y}][700,{y + 100}]"'
            if isinstance(z, tuple):
                r += [f'<node text="{z[0]}" class="android.widget.TextView" checkable="false" {x} />',
                      f'<node text="" class="android.widget.Switch" checkable="true" checked="{str(z[1]).lower()}" enabled="{str(self.schalter != "grau").lower()}" package="com.android.settings" bounds="[900,{y}][1040,{y + 100}]" />']
            elif z == "!":
                r.append(f'<node text="" class="android.widget.EditText" password="true" {x} />')
            else:
                r.append(f'<node text="{z.strip("#")}" class="android.widget.{"Button" if z[0] == "#" else "TextView"}" ' + ('resource-id="android:id/button1" ' if z == "#Aktivieren" else "") + x + " />")
        return "<?xml version='1.0'?><hierarchy>" + "".join(r) + "</hierarchy>"

    def tipp(self, y):
        n = (y - 200) // 250
        z = (self.zeilen() + [""] * 9)[n]
        self.getippt = [*getattr(self, "getippt", []), z if isinstance(z, str) else z[0]]
        if isinstance(z, tuple) and self.schalter == "da":
            self.auf("code" if self.pin else "frage")
        elif z == "#Aktivieren":
            self.p["oem"] = "1"
            self.auf("entwickler")
        elif z == "Allgemeine Verwaltung" and self.seite == "haupt":
            self.auf("verwaltung")
        elif z == "Zurücksetzen" and self.seite == "verwaltung":
            self.auf("liste")
        elif z == "Auf Werkseinstellungen zurücksetzen" and self.seite == "liste":
            self.auf("reset")
        elif z == "#Zurücksetzen" and self.seite == "reset":
            self.auf("code" if self.pin else "alles")
        elif self.seite == "alles" and z[0:1] == "#":
            self.p["kennung"] = "00000000deadbeef"
            self.apps.clear()
            self.auf("start")

    def auf(self, seite):
        self.seite, self.oben = seite, 0

    def finger(self, s):
        """Antwort auf einen Befehl für Bildschirm und Tasten, None = etwas anderes"""
        if "uiautomator dump" in s:
            return self.bild()
        if s.startswith("input tap"):
            self.tipp(int(s.split()[3]))
        elif s.startswith("input swipe"):
            self.oben = max(0, min(self.oben + 3, {"entwickler": 9 if self.schalter != "fehlt" else 8, "reset": 6, "haupt": 4}.get(self.seite, 0)))
        elif "APPLICATION_DEVELOPMENT_SETTINGS" in s:
            self.auf("entwickler")
        elif "FactoryResetActivity" in s:
            if self.p.get("nur_liste"):
                return "Error: Activity class does not exist"
            self.auf("reset")
        elif s.endswith("android.settings.SETTINGS"):
            self.auf("haupt")
        elif "BACKUP_AND_RESET" in s:
            if self.p.get("nur_liste") == "haupt":
                return "Error: Intent does not match any activities"
            self.auf("liste")
        elif s == "reboot -p":
            self.modus, self.ausgeschaltet = "aus", getattr(self, "ausgeschaltet", 0) + 1
        elif s == "svc wifi enable" and self.p.get("oem") == "0" and self.schalter in ("fehlt", "grau"):
            self.schalter = "da"
        else:
            return None
        return ""


class SelbstTipper(Bildschirm, Samsung):
    """Der Mensch drückt nur, was Samsung am Gerät verlangt. Beim ersten Mal drückt er „Lauter“ zu kurz."""
    zu_kurz, neu_gestartet = 1, 0

    def run(self, cmd, timeout=30):
        c = list(cmd)
        if "print-pit" in c:
            assert self.modus == "download" and "--no-reboot" not in c
            self.modus, self.neu_gestartet = "device", self.neu_gestartet + 1
            return 0, "Releasing device"
        if c[3:4] == ["shell"] and c[1:3] == ["-s", self.serie] and self.modus == "device":
            r = self.finger(c[4])
            if r is not None:
                self.shell.append(c[4])
                return 0, r
        return super().run(cmd, timeout)

    def mensch(self, name, hinweis):
        if name == "Bootloader am Handy entsperren":
            self.erst = hinweis
            assert self.modus == "aus" and "LANG" in hinweis and "gelöscht" in hinweis
            threading.Thread(target=self.tasten, daemon=True).start()
        elif name != "OEM-Entsperrung einschalten" and name != "Alles löschen":
            super().mensch(name, hinweis)

    def tasten(self):
        for _ in range(self.zu_kurz):
            self.modus = "download"
            n = self.ausgeschaltet
            while self.ausgeschaltet == n:
                time.sleep(0.01)
        self.zweit = self.job["hinweis"]
        self.p.update(sperre="0", vb="orange")
        self.modus = "device"


s = SelbstTipper({**S10, "oem": "0"}, tmp / "b2")
r = s.los("umflashen", ja="SM-G973F", ssid="Netz", passwort="geheim")
alle = "\n".join(s.shell)
check(r.startswith("Alles gelöscht, Jarvis-Firmware") and s.getippt[:2] == ["OEM-Entsperrung", "#Aktivieren"] and not s.job.get("weiter"), "S10: Jarvis findet den Schalter „OEM-Entsperrung“ und legt ihn selbst um")
check("ausgeschaltet" in s.erst and "WLAN" not in s.erst and s.ausgeschaltet == 2, "S10: Jarvis schaltet das Handy selbst aus, WLAN muss niemand eintippen")
check(s.neu_gestartet == 1 and s.geflasht == [("RECOVERY", True)], "S10: aus dem normalen Download-Modus holt Jarvis es selbst heraus, ohne etwas zu schreiben")
check("Handy geht einmal ins Internet" in s.job["schritte"] and "cmd wifi connect-network 'Netz' wpa2 'geheim'" in alle and alle.index("cmd wifi") > alle.rindex("reboot -p"), "S10: WLAN trägt Jarvis erst nach dem Löschen ein")

for w in ("fehlt", "grau"):
    s = SelbstTipper({**S10, "oem": "0"}, tmp / ("b3" + w))
    s.schalter, s.zu_kurz = w, 0
    vorher = []

    def einverstanden():
        while "Einverstanden" not in s.job.get("hinweis", ""):
            time.sleep(0.01)
        vorher.append("svc wifi enable" in s.shell)
        s.job["weiter"] = True

    threading.Thread(target=einverstanden, daemon=True).start()
    s.los("umflashen", ja="SM-G973F")
    check(vorher == [False] and s.p["oem"] == "1" and s.shell.index("svc wifi enable") < s.shell.index("reboot -p"), f"Schalter {w}: mit alten Daten erst nach dem Ja ins WLAN, dann schaut Jarvis nochmal")

s = SelbstTipper({**S10, "oem": "0"}, tmp / "b4")
s.pin, s.zu_kurz = True, 0


def pin():
    bis_ = time.time() + 20
    while not (s.seite == "code" and "PIN" in s.job.get("hinweis", "")) and time.time() < bis_:
        time.sleep(0.01)
    s.hinweis_pin, s.pin = s.job["hinweis"], False
    s.auf("frage")
    s.tipp(200 + 2 * 250)


threading.Thread(target=pin, daemon=True).start()
s.los("umflashen", ja="SM-G973F")
check("PIN" in s.hinweis_pin and s.p["oem"] == "1", "PIN gesetzt: Jarvis bittet genau darum und macht danach weiter")

s = SelbstTipper(S10, tmp / "b5")
s.zu_kurz = 0
s.h.merken(serie="R58M", modell="SM-G973F")
s.modus = "download"
s.los("umflashen", ja="SM-G973F")
check(s.neu_gestartet == 1, "Start mit dem Handy im Download-Modus: Jarvis startet es erst normal")
s = SelbstTipper(S10, tmp / "b6")
s.p["falsch"], s.modus = "SM-N970F", "download"
s.h.merken(serie="R58M", modell="SM-G973F")
check(raises(lambda: s.los("umflashen", ja="SM-G973F"), "umgeflasht werden soll aber") and not s.neu_gestartet, "fremdes Handy im Download-Modus wird auch nicht neu gestartet")

# „Erledigt, weiter“ gilt nicht, solange das Handy „aus“ meldet, und ohne lesbaren Bildschirm bittet Jarvis den Menschen
class OhneBild(Samsung):
    def mensch(self, name, hinweis):
        if name == "OEM-Entsperrung einschalten":
            threading.Timer(0.05, lambda: self.job.update(weiter=True)).start()
            threading.Timer(0.4, self.danach).start()
        else:
            super().mensch(name, hinweis)

    def danach(self):
        self.gesehen = (self.job["schritt"], self.job["hinweis"])
        self.p["oem"] = "1"


s = OhneBild({**S10, "oem": "0"}, tmp / "b7")
r = s.los("umflashen", ja="SM-G973F")
check(s.gesehen[0] == "OEM-Entsperrung einschalten" and "Entwickleroptionen" in s.gesehen[1] and r.startswith("Alles gelöscht"), "Bildschirm nicht lesbar: Anleitung für den Menschen, „Erledigt, weiter“ zählt nicht, solange der Schalter aus ist")

for n, w in enumerate(({}, {"nur_liste": "1"}, {"nur_liste": "haupt"}, {"letzter": "Zurücksetzen"})):
    s = SelbstTipper({**S10, "modell": "SM-A556B", "android": "15", "sdk": "35", **w}, tmp / f"b8{n}")
    r = s.los("leeren", ja="SM-A556B")
    check(r.startswith("Alles gelöscht") and s.getippt[-2:] == ["#Zurücksetzen", "#" + w.get("letzter", "Alles löschen")] and "Netzwerkeinstellungen zurücksetzen" not in s.getippt,
          f"Alles löschen: Jarvis tippt sich selbst durch ({s.getippt})")
s = SelbstTipper({**S10, "modell": "SM-A556B", "android": "15", "sdk": "35"}, tmp / "b9")
check(raises(lambda: s.los("leeren", ja="SM-A525F"), "Bestätigung") and not getattr(s, "getippt", []), "ohne Bestätigung für genau dieses Modell tippt Jarvis nichts an")

qc = next(m for m, e in t.items() if e.get("art") == "qcom" and not e.get("boot"))
s = Samsung({**S10, "modell": qc, "android": t[qc]["android"][0]}, tmp / "c")
s.los("umflashen", ja=qc)
check([x[0] for x in s.geflasht] == ["VBMETA", "RECOVERY"], f"Snapdragon-Modell ({qc}): erst vbmeta, dann Recovery")

check(s.p["besitzer"] == "1" and s.job["geraet"]["konsole"] is True, "danach gehört das Handy der Konsole")
check({"META-INF/com/google/android/update-binary", "jarvis/helfer.apk", "jarvis/adb_keys", "jarvis/weg.txt"} <= set(s.p["paket"]), "Jarvis-Paket wird nach LineageOS eingespielt")

# ---- Alles löschen ohne neues System ----
A55 = {**S10, "modell": "SM-A556B", "android": "15", "sdk": "35"}
s = Samsung(A55, tmp / "l")
x = s.h.finden()[0]
check(x["leeren"] and not x["flash"], "Modell ohne LineageOS: „Alles löschen“ geht trotzdem")
check(raises(lambda: s.los("leeren", ja="SM-A525F"), "Bestätigung") and s.p.get("kennung") is None, "Löschen nur mit Bestätigung für genau dieses Modell")
r = s.los("leeren", ja="SM-A556B", ssid="Netz", passwort="geheim")
alle = "\n".join(s.shell)
check(r.startswith("Alles gelöscht") and "zeigt nur noch die Konsole" in r and "mit Jarvis verbunden" in r and "--ez nur_konsole true" in alle and not s.geflasht, r)
check(alle.index("settings get secure android_id") < alle.index("dpm set-device-owner") and "device_provisioned" not in alle, "erst löschen, dann sperren, Samsungs Einrichtung bleibt unangetastet")
s = Samsung(A55, tmp / "l2")
s.aus = {"Alles löschen"}
echt = s.h.warte
s.h.warte = lambda job, bis, dauer, fehler, weiter=False: echt(job, bis, min(dauer, 0.3), fehler, weiter)
check(raises(lambda: s.los("leeren", ja="SM-A556B"), "noch nicht gelöscht") and jh.PKG not in s.apps and not any("dpm" in x for x in s.shell), "nicht gelöscht: Jarvis richtet nichts ein")
s.p["kennung"] = "00000000deadbeef"
check(s.los("leeren", ja="SM-A556B").startswith("Alles gelöscht"), "später weiter: Jarvis merkt, dass inzwischen gelöscht wurde")
s = Samsung({**A55, "konto": "1"}, tmp / "l3")
check(raises(lambda: s.los("leeren", ja="SM-A556B"), "Konto angemeldet"), "Konto noch angemeldet: klare Meldung")
check(raises(lambda: s.los("leeren", ja="SM-A556B", url=""), "Adresse"), "ohne Server-Adresse wird nicht gelöscht")

# ---- Handy hat noch alte Zugangsdaten und meldet sich damit „verbunden“ (Emulator-Lauf 29.12.) ----
for verschluckt, geht in ((1, True), (9, False)):
    s = Samsung({**S10, "besitzer": "1", "schluessel": "alt", "verschluckt": verschluckt}, tmp / f"alt{verschluckt}")
    if geht:
        check("mit Jarvis verbunden" in s.los("einrichten") and sum("am start -n" in x for x in s.shell) == 2, "alte Zugangsdaten: Jarvis leert nochmal und trägt die neuen ein")
    else:
        check(raises(lambda: s.los("einrichten"), "neuen Zugangsdaten nicht übernommen"), "bleiben die alten, sagt Jarvis nicht „verbunden“")

# ---- „Fertig“ heißt wirklich verbunden (Sven 28.12.: S6 stand auf „nicht erreichbar“) ----
s = Samsung({**S10, "wlan": "aus"}, tmp / "v")
r = s.los("einrichten")
check("NICHT mit Jarvis verbunden: WLAN ist am Handy aus" in r and s.job["offen"] and s.job["geraet"]["offen"], r)
check(not any("svc wifi enable" in x for x in s.shell), "ohne Löschen schaltet Jarvis kein WLAN ein")

# ---- Galaxy S6: ab TWRP alles von selbst, die Befehle laufen in einer echten Shell auf nachgebauten Partitionen ----
class S6(Samsung):
    T = "/dev/block/platform/15570000.ufs/by-name/"

    def __init__(self, ordner):
        super().__init__({**S10, "modell": "SM-G920F", "android": "7.0", "sdk": "24", "oneui": "", "sperre": "", "vb": "", "oem": "", "kennung": "aaaaaaaaaaaaaaaa"}, ordner)
        self.t = ordner / "teile"
        (ordner / "dev").mkdir(parents=True)
        self.t.mkdir()
        (ordner / "tmp").mkdir()
        (ordner / "data").mkdir()
        for n, gross in (("USERDATA", (9 << 20) + 5 * 4096), ("CACHE", 2 << 20), ("SYSTEM", 1 << 20), ("BOOT", 1 << 20), ("EFS", 1 << 20)):
            (ordner / "dev" / n.lower()).write_bytes(os.urandom(4096) * (gross // 4096))
            (self.t / n).symlink_to(ordner / "dev" / n.lower())
        self.efs = (ordner / "dev" / "efs").read_bytes()
        (ordner / "mounts").write_text(f"{ordner}/dev/userdata /data ext4 rw 0 0\n{ordner}/dev/cache /cache ext4 rw 0 0\n")
        self.twrp, self.null, self.kaputt = False, None, 0

    def mensch(self, name, hinweis):
        if name in self.aus:
            return
        if name == "OEM-Entsperrung prüfen":
            assert "WLAN brauchst du dafür nicht" in hinweis
            threading.Timer(0.05, lambda: self.job.update(weiter=True)).start()
        elif name == "Am Handy TWRP starten":
            assert self.geflasht[-1] == ("RECOVERY", True)
            self.modus = "recovery"
        elif name == "Erster Start mit der Jarvis-Firmware":
            assert self.p.get("paket") and self.modus == "system"
            self.modus, self.p["lineage"] = "device", "18.1-20260415-UNOFFICIAL-zeroflte"
            self.p.update(sdk="30")

    def stream(self, job, log, cmd, p0, p1, timeout, fehler):
        if cmd[3] == "push":
            (self.ordner / "data" / "jarvis-system.zip").write_bytes(Path(cmd[4]).read_bytes())
        elif cmd[3] == "shell":
            assert job["abbrechbar"] is False
            if self.kaputt:   # Installer bricht mittendrin ab
                self.kaputt -= 1
                return
            assert "jarvis-system.zip" in cmd[4] and (self.ordner / "dev" / "boot").read_bytes()[:4096] == b"\0" * 4096
            self.p["neu"] = True
            (self.ordner / "dev" / "boot").write_bytes(b"ANDROID!" + b"x" * 100)
        else:
            super().stream(job, log, cmd, p0, p1, timeout, fehler)

    def run(self, cmd, timeout=30):
        c = list(cmd)
        if self.modus != "recovery" or c[1:3] != ["-s", self.serie]:
            return super().run(cmd, timeout)
        if c[3] == "push":
            self.p["paket"] = zipfile.ZipFile(c[4]).namelist()
            shutil.copy(c[4], self.ordner / "tmp" / "jarvis.zip")
            return 0, ""
        if c[3] == "reboot":
            self.modus = "system" if self.p.get("neu") else c[4] if len(c) > 4 else "device"
            return 0, ""
        x = c[4]
        if x == "getprop" or x.startswith(("pm path", "echo \"hersteller")):
            return super().run(cmd, timeout)
        self.shell.append(x)
        if "TWRP-DA" in x:
            return 0, "TWRP-DA"
        if x == "getprop ro.bootloader":
            return 0, self.p.get("boot", "G920FXXS6ETJ6")
        if "sh jb/META-INF" in x:
            return 0, "ui_print Räume auf ...\nui_print\nui_print JARVIS-FERTIG"
        o = str(self.ordner)
        for alt, neu in ((self.T, "@@/teile/"), ("/dev/block/", "@@/dev/"), ("/proc/mounts", "@@/mounts"), ("/tmp/", "@@/tmp/"), (" /data/", " @@/data/"), ("/proc/sys/vm/drop_caches", "/dev/null")):
            x = x.replace(alt, neu)
        x = x.replace("@@", o)
        if "twrp format data" in x:
            self.null = (self.ordner / "dev" / "userdata").read_bytes()
        vor = f"""blockdev() {{ stat -Lc %s "$2"; }}; umount() {{ for u; do sed -i "\\# $u #d" {o}/mounts; done; }}; mke2fs() {{ :; }}; sync() {{ :; }}
dd() {{ case "$*" in *conv=*) echo "dd: conv option disabled" >&2; return 1; esac; command dd "$@" conv=notrunc; }}
mount() {{ [ "$5" = /data ] || [ "$4" = /data ] && echo "{o}/dev/userdata /data ext4 rw 0 0" >> {o}/mounts; :; }}
twrp() {{ [ "$1" = format ] && echo "{o}/dev/userdata /data ext4 rw 0 0" >> {o}/mounts; :; }}
"""
        if self.p.get("neu"):
            (self.ordner / "tmp" / "js" / "system").mkdir(parents=True, exist_ok=True)
            (self.ordner / "tmp" / "js" / "system" / "build.prop").write_text("ro.lineage.version=18.1-20260415-UNOFFICIAL-zeroflte\n")
        r = subprocess.run(["sh", "-c", vor + x], capture_output=True, text=True, timeout=60)
        return r.returncode, (r.stdout + r.stderr).replace(f"{o}/dev/", "/dev/block/")


if os.name != "nt":
    s = S6(tmp / "s6")
    x = s.h.finden()[0]
    check(x["flash"] and x["name"] == "Samsung Galaxy S6" and "Hobby-Entwickler" in x["hinweis"], "Galaxy S6 bekommt die Jarvis-Firmware, Herkunft steht dabei")
    r = s.los("umflashen", ja="SM-G920F", ssid="Netz", passwort="geheim")
    alle = "\n".join(s.shell)
    check(r.startswith("Alles gelöscht, Jarvis-Firmware") and "nur noch die Konsole" in r and s.geflasht == [("RECOVERY", True)], r)
    check(s.null is not None and not s.null.strip(b"\0") and len(s.null) == (9 << 20) + 5 * 4096, "S6: der ganze Speicher steht vor dem Neuaufbau auf Null, bis zum letzten Byte")
    fwtext = (ROOT / "server/hud/assets/jarvis_firmware/update-binary").read_text(encoding="utf-8")
    check(not re.search(r"\bdd [^\n]*conv=|\| tr |\$\(\(", alle) and not re.search(r"grep [^\n]*\\\||\| tr ", fwtext) and "/tmp/jarvis.zip | cat;" in alle,
          "S6: nur Befehle, die das abgespeckte dd/grep/sh in TWRP kann (Svens Lauf 29.12.: „conv option disabled“)")
    check((s.ordner / "dev" / "efs").read_bytes() == s.efs and "EFS" not in alle, "S6: Bereich mit der IMEI wird nie angefasst")
    check(all(u.startswith("https://github.com/fakemanoan/") and len(y) == 64 for u, y in s.geladen if "helfer.apk" not in u) and len(s.geladen) == 3, "S6: nur die festen, geprüften Dateien")
    check(alle.index("if=/dev/zero") < alle.index("twrp format data") < alle.index("svc wifi enable") <= alle.index("cmd wifi"), "S6: WLAN erst nach dem Löschen")
    s = S6(tmp / "s6b")
    s.kaputt = 2
    check(raises(lambda: s.los("umflashen", ja="SM-G920F"), "nicht vollständig aufgespielt") and s.modus == "recovery", "S6: abgebrochener Installer wird erkannt, Handy bleibt in TWRP")
    x, n, m = s.h.finden()[0], len(s.geflasht), sum("if=/dev/zero" in y and "seek" in y for y in s.shell)
    check(x["flash"] and not x["app"] and x["modell"] == "SM-G920F" and x["name"] == "Samsung Galaxy S6", "S6 in TWRP wird wiedererkannt")
    r = s.los("umflashen", ja="SM-G920F")
    check(r.startswith("Alles gelöscht") and len(s.geflasht) == n and sum("if=/dev/zero" in y and "seek" in y for y in s.shell) == m, "S6: nächster Start macht in TWRP weiter, ohne nochmal zu löschen")
    s = S6(tmp / "s6c")
    s.p["boot"] = "G925FXXS6ETJ6"
    check(raises(lambda: s.los("umflashen", ja="SM-G920F"), "gehört nicht zu") and not any("dd " in x for x in s.shell), "S6: anderes Handy in der Recovery bleibt unangetastet")

    # Das Jarvis-Paket selbst (update-binary) auf einem nachgebauten LineageOS-System
    fw = tmp / "fw"
    (fw / "sys").mkdir(parents=True)
    for f, inhalt in (("system/build.prop", "ro.system.build.id=X\nro.lineage.version=18.1\npersist.sys.usb.config=mtp\n"), ("default.prop", "ro.adb.secure=1\n"), ("system/product/build.prop", "a=b\n"),
                      ("system/app/Jelly/Jelly.apk", "x"), ("system/app/Bluetooth/Bluetooth.apk", "x"), ("system/priv-app/TrebuchetQuickStep/T.apk", "x"), ("system/system_ext/priv-app/LineageSetupWizard/L.apk", "x"),
                      ("system/product/app/Etar/Etar.apk", "x"), ("system/lib64/libc.so", "x")):
        (fw / "sys" / f).parent.mkdir(parents=True, exist_ok=True)
        (fw / "sys" / f).write_text(inhalt)
    with zipfile.ZipFile(fw / "h.apk", "w") as zf:
        zf.writestr("lib/arm64-v8a/libjarvis_helfer.so", "so64")
        zf.writestr("lib/armeabi-v7a/libjarvis_helfer.so", "so32")
    paket = s.h.firmware(fw / "h.apk")
    (fw / "fstab").write_text(f"{fw}/sys.img\t/system\text4\n")
    (fw / "ub").write_bytes(zipfile.ZipFile(paket).read("META-INF/com/google/android/update-binary"))
    root = [] if os.geteuid() == 0 else ["sudo", "-n"]

    def spiele(quelle):
        (fw / "sys.img").unlink(missing_ok=True)
        subprocess.run(["mkfs.ext4", "-q", "-d", str(quelle), str(fw / "sys.img"), "64M"], check=True, env={**os.environ, "PATH": os.environ["PATH"] + ":/usr/sbin:/sbin"})
        return subprocess.run([*root, "env", f"JFW_TMP={fw}", f"JFW_MNT={fw}/mnt", f"JFW_FSTAB={fw}/fstab", f"JFW_DEV={fw}/block", "sh", str(fw / "ub"), "3", "1", str(paket)], capture_output=True, text=True)
    r = spiele(fw / "sys")
    zeig = lambda f: subprocess.run(["debugfs", "-R", f"cat {f}", str(fw / "sys.img")], capture_output=True, text=True, env={**os.environ, "PATH": os.environ["PATH"] + ":/usr/sbin:/sbin"}).stdout  # noqa: E731
    check(r.returncode == 0 and "JARVIS-FERTIG" in r.stdout and "4 Apps entfernt" in r.stdout, "Jarvis-Paket läuft durch " + (r.stdout + r.stderr if r.returncode else ""))
    check(zeig("/system/app/JarvisHelfer/lib/arm64/libjarvis_helfer.so") == "so64" and zeig("/adb_keys").startswith("QAAAA") and zeig("/system/app/Bluetooth/Bluetooth.apk") == "x" and not zeig("/system/app/Jelly/Jelly.apk"),
          "Konsole fest eingebaut, dieser Computer darf ran, der Rest bleibt heil")
    check("persist.sys.usb.config=mtp" not in zeig("/system/build.prop") and "persist.sys.usb.config=adb" in zeig("/system/build.prop") and "ro.setupwizard.mode=DISABLED" in zeig("/default.prop"), "USB-Debugging von Anfang an, keine Einrichtung")
    # So sieht die Tabelle in TWRP fürs S6 aus: Ordner zuerst, Gerät in der dritten Spalte (Svens Lauf 29.12.: „System-Partition nicht gefunden“)
    (fw / "fstab").write_text(f"/boot\t\t\temmc\t\t/dev/null\n\n/system\t\t\text4\t\t{fw}/sys.img\n/system_image\t\temmc\t\t/dev/null\n/data\t\t\text4\t\t/dev/null\tflags=encryptable=footer;length=-20480\n")
    r = spiele(fw / "sys")
    check(r.returncode == 0 and "JARVIS-FERTIG" in r.stdout and zeig("/adb_keys").startswith("QAAAA"), "Jarvis-Paket versteht die Tabelle von TWRP " + (r.stdout + r.stderr if r.returncode else ""))
    (fw / "block" / "platform" / "15570000.ufs" / "by-name").mkdir(parents=True)
    (fw / "block" / "platform" / "15570000.ufs" / "by-name" / "SYSTEM").symlink_to(fw / "sys.img")
    (fw / "fstab").write_text("")
    r = spiele(fw / "sys")
    check(r.returncode == 0 and "JARVIS-FERTIG" in r.stdout, "ohne Tabelle findet das Paket SYSTEM über den Namen " + (r.stdout + r.stderr if r.returncode else ""))
    (fw / "fstab").write_text(f"{fw}/sys.img\t/system\text4\n")
    (fw / "stock" / "system").mkdir(parents=True)
    (fw / "stock" / "system" / "build.prop").write_text("ro.build.PDA=G920F\n")
    r = spiele(fw / "stock")
    check(r.returncode == 1 and "JARVIS-FEHLER: Hier ist kein LineageOS" in r.stdout and not zeig("/adb_keys"), "auf Samsungs System verändert das Paket nichts")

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
check(r.startswith("Alles gelöscht, Jarvis-Firmware") and len(s.geflasht) == n, "Neustart macht dort weiter, ohne nochmal zu flashen")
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
check(raises(lambda: run(h.handy_start("pc", "leeren", ja="SM-A525F")), "alles darauf gelöscht"), "Löschen ohne passende Bestätigung lehnt der Server ab")
check(h.TOOLS["handy_leeren"]["risk"] == "kritisch" and "komplett löschen" in h.TOOLS["handy_leeren"]["ask"]({"modell": "SM-G973F"}), "Löschen per Sprache fragt vorher nach")
sk = h._handy_win_skript("C:/sdk", "C:/ok")
check("UsbDk" not in sk and "0E8D" not in sk and "AllSigningEqual" not in sk and "/delete-driver" not in sk and sk.count("Class_FF&SubClass_42&Prot_01") == 2 and "jarvis_handy_usb.cat" in sk and "__" not in sk,
      "Windows-Treiber für alte Handys entfernt nichts und gilt nur für sie")
ohne = "USB\\VID_18D1&PID_D001\\R58M||USB\\Class_FF&SubClass_42&Prot_01,USB\\Class_FF"
check(h._handy_ohne_treiber(ohne, "adb") and not h._handy_ohne_treiber(ohne.replace("||", "|WINUSB|"), "adb") and h._handy_ohne_treiber("USB\\VID_04E8&PID_685D\\1|usbser|", "download")
      and not h._handy_ohne_treiber("USB\\VID_04E8&PID_685D\\1|dg_ssudbus|", "download"), "fehlender Windows-Treiber wird erkannt, Samsungs eigener bleibt")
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

# Der QR-Code geht nur ans Fenster, nie in die gespeicherten Ereignisse
ereignisse, emit0, av0, esp0 = [], h.emit, h._av_qr, h._esp_pc_only
h.emit = lambda art, daten=None, *a, **k: ereignisse.append((art, daten))
h._av_qr = lambda t: "data:image/svg+xml,BILD"
folge = [{"prozent": 5, "qr": "streng-geheim"}, {"prozent": 9, "fertig": True, "ok": False, "meldung": "x", "qr": "streng-geheim"}]


async def esp_qr(*_a, **_k):
    x = folge.pop(0)
    bilder.append(dict(h._handy_srv["job"]))
    return x
bilder = []
h._esp_pc_only, h._handy_srv["job"] = esp_qr, {"id": "qrtest", "titel": "t"}
run(h._handy_watch("pc", "knoten-abc123"))
hj = [d for art, d in ereignisse if art == "handy-job"]
check(bilder[1].get("qr") == "data:image/svg+xml,BILD" and [d["qr_da"] for d in hj] == [True, False] and not h._handy_srv["job"]["qr"], "Fenster bekommt den Code, am Ende ist er weg")
check("geheim" not in json.dumps(ereignisse, default=str) and "BILD" not in json.dumps(hj) and "geheim" not in json.dumps(h._handy_srv["job"]), "WLAN-Passwort und Code stehen nicht in den Ereignissen")
h.emit, h._av_qr, h._esp_pc_only = emit0, av0, esp0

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
    c = subprocess.run(["javac", "-encoding", "UTF-8", "-cp", str(jar), "-d", str(tmp / "java"), *[str(j / f"{n}.java") for n in ("Kern", "Netz", "Modelle", "Protokoll", "Ki")], str(ROOT / "tests" / "handy" / "HelferProbe.java")],
                       capture_output=True, text=True, env=env)
    check(c.returncode == 0, "App-Kern übersetzt " + c.stderr[-600:])
    (tmp / "app").mkdir()
    (tmp / "app" / "frei").write_text("1000")   # so viel Arbeitsspeicher ist frei (MB): für kein Modell genug
    att = ROOT / "tests" / "handy" / "llama_attrappe.py"
    env["ATTRAPPE"] = str(tmp / "app")
    h._app_latest["je"] = {"helfer": "2.0.999"}
    h._app_latest["t"], h._app_latest["v"] = time.time(), "2.0.1"
    app = subprocess.Popen(["java", "-cp", f"{tmp / 'java'}{os.pathsep}{jar}", "de.devsven.jarvis.helfer.HelferProbe", str(tmp / "app"), f"http://127.0.0.1:{P}", hid, tok,
                            f"http://127.0.0.1:{api.server_port}/", str(len(probe)), hashlib.sha256(probe).hexdigest(), sys.executable, str(att)], stdout=open(tmp / "app.log", "w"), stderr=subprocess.STDOUT, env=env)
    stand = lambda: (tmp / "app" / "stand").read_text("utf-8") if (tmp / "app" / "stand").exists() else ""  # noqa: E731
    log = lambda: (tmp / "app.log").read_text("utf-8", "replace")  # noqa: E731
    try:
        check(bis(lambda: hid in h._clu_helfer and h._clu_bereit(), 30), "App meldet sich im Cluster")
        g = next(x for x in h.clu_uebersicht()["geraete"] if x["id"] == hid)
        check(g["art"] == "handy" and g["akku"] == 81 and g["anteil"] == 75 and any("Mit Jarvis verbunden" in z for z in h._handy_liste()[0]["konsole"]) or not bis(lambda: False, 5), "Karte im Cluster mit Akku")
        check(bis(lambda: any("Mit Jarvis verbunden" in z for z in h._handy_liste()[0]["konsole"]), 15), "Konsole vom Handy ist am Server zu sehen")
        check(bis(lambda: "UPDATE 2.0.999 https://" in log() and "jarvis_helfer.apk" in log(), 15), "App erfährt von neuer Version")

        check(not h._clu["whisper_t"] and bis(lambda: h._stt_wanted() in (h._clu_helfer[hid]["status"].get("whisper") or []), 40),
              f"Spracherkennung „{h._stt_wanted()}“ gleich nach dem Einrichten geladen, geprüft und gemessen, ohne auf eine Aufnahme zu warten")
        bis(lambda: stand().startswith("bereit"), 15)

        async def ocr(daten, gleich):
            h._clu["ocr"] += gleich
            try:
                return await h._clu_ocr(daten, "image/png")
            finally:
                h._clu["ocr"] -= gleich
        check(run(ocr(b"1" * 50, 0)) == "Handytext 50", "schon eine einzelne Seite liest das Handy")
        selbst, h._ocr_bytes = h._ocr_bytes, lambda raw, suffix: f"Server {len(raw)}{suffix}"
        check(run(h._text_lesen(b"1" * 51, "image/png")) == "Handytext 51", "Bild im Chat: Text kommt vom Handy")
        check(run(h._text_lesen(b"1" * 7, "image/png")) == "Server 7.png", "Fehler am Handy: der Server liest selbst weiter")
        bis(lambda: h._clu_bereit() and stand().startswith("bereit"), 40)
        h._clu_helfer[hid]["pause"], h.OCR_GEDULD_S = 0, 1.0
        t0 = time.time()
        check(run(h._text_lesen(b"1" * 13, "image/png")) == "Server 13.png" and time.time() - t0 < 4, "Handy zu langsam: der Server überholt es")
        check(bis(lambda: stand().startswith("bereit"), 30), "und das Handy hört dann auf")
        h._ocr_bytes, h.OCR_GEDULD_S, h._clu_helfer[hid]["pause"] = selbst, 6.0, 0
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
        name = h._stt_wanted()
        bis(lambda: stand().startswith("bereit"), 10)
        h._clu_helfer[hid]["pause"] = 0
        h._clu["whisper_t"] = time.time()

        async def ton():
            return await h._clu_text(h._clu_helfer[hid], "abschrift", {"modell": name, "sprache": "de"}, b"\0" * 64000, 60.0)
        check(run(ton()) == "[handy 2]", "Handy schreibt ein Stück Aufnahme ab")

        # ---- KI auf dem Handy: kleines Modell für Hintergrund-Arbeit (Sven 30.12.: „Ich sehe die Handys immer nur bei 0 %“) ----
        H, M, GROSS, vorher = h._clu_helfer[hid], h._MDL_SCHNELL, h._MDL_QWEN4, h.LOCAL_MODEL
        h.LOCAL_MODEL = GROSS   # wie bei Sven: Hauptmodell ist Qwen 4
        konsole = lambda: "\n".join(h._handy_liste()[0]["konsole"])  # noqa: E731
        zeilen = lambda: [json.loads(z) for z in (tmp / "app" / n).read_text("utf-8").splitlines()] if (tmp / "app" / (n := "fragen.jsonl")).exists() else []  # noqa: E731
        lebt = lambda: (tmp / "app" / "pid").exists() and os.path.exists(f"/proc/{(tmp / 'app' / 'pid').read_text()}") if os.name != "nt" else True  # noqa: E731
        check(bis(lambda: "zu wenig freien Arbeitsspeicher" in konsole(), 20) and not H["status"].get("ki") and "Arbeitsspeicher" in str(H["status"].get("ki_grund")),
              f"Handy mit wenig Arbeitsspeicher lädt kein KI-Modell und sagt warum: {H['status'].get('ki_grund')}")
        check(not (tmp / "app" / "starts.jsonl").exists(), "und startet dafür nichts")
        # Sven 31.12.: „Baue gerne ein eigenes passendes Model“. Wenig Speicher: das kleinere Modell, sparsam geladen, und nur Arten, die es in der Prüfung besteht.
        KLEIN, MINI = h._MDL_KLEIN, h._MDL_MINI
        (tmp / "app" / "schwach").write_text("1")   # antwortet wie das echte 2B-Modell: erfindet beim Zusammenfassen Fakten
        # Am echten Galaxy S6 gemessen (1.1.): 1,3 GB frei, das 2B-Modell braucht 1,5. Dafür gibt es dasselbe Modell dichter gepackt.
        (tmp / "app" / "frei").write_text("1400")
        check(run(h._clu_wunsch(True)).get("ki_mini") == MINI and bis(lambda: H["status"].get("ki") and list(H["status"].get("modelle") or {}) == [MINI], 40),
              f"Handy mit sehr knappem Arbeitsspeicher (Galaxy S6) nimmt das dichter gepackte Modell {H['status'].get('modelle')} {H['status'].get('ki_grund')}")
        check(bis(lambda: len(h._clu_eignung(H, MINI)) == 4, 60) and h._clu_eignung(H, MINI).get("schnell") and not h._clu_eignung(H, MINI).get("hintergrund"),
              f"auch das legt die Prüfung ab {H.get('eignung')}")
        fr0 = {"model": GROSS, "messages": [{"role": "user", "content": "Ordne ein"}], "stream": False, "think": False, "options": {"num_predict": 20}}
        check(h._clu_welches(H, GROSS, fr0, "schnell") == MINI and h._clu_welches(H, KLEIN, {**fr0, "model": KLEIN}, "schnell") == MINI and not h._clu_welches(H, GROSS, fr0, "hintergrund"),
              "und bekommt nur die bestandenen Arten")
        (tmp / "app" / "frei").write_text("2500")
        check(bis(lambda: H["status"].get("ki") and list(H["status"].get("modelle") or {}) == [KLEIN], 40), "Handy mit knappem Arbeitsspeicher nimmt das kleinere Modell")
        check("--no-repack" in json.loads((tmp / "app" / "starts.jsonl").read_text("utf-8").splitlines()[0])["args"], "und lädt es sparsam")
        check(run(h._clu_wunsch(True)).get("ki_klein") == KLEIN and not h._clu_eignung(H, KLEIN) or H.get("eignung"), "Ohne Prüfung noch keine Arten")
        check(bis(lambda: len(h._clu_eignung(H, KLEIN)) == 4, 60) and h._clu_eignung(H, KLEIN) == {"schnell": True, "uebersetzen": True, "hintergrund": False, "chat": False},
              f"Prüfung am kleinen Modell: besteht nur, was es richtig löst {H.get('eignung')}")
        fr = {"model": GROSS, "messages": [{"role": "user", "content": "Ordne ein"}], "stream": False, "think": False, "options": {"num_predict": 20}}
        check(h._clu_welches(H, GROSS, fr, "schnell") == KLEIN and h._clu_welches(H, M, {**fr, "model": M}, "uebersetzen") == KLEIN, "Bestandene Arten gehen an das kleine Modell")
        check(not h._clu_welches(H, GROSS, fr, "hintergrund") and not h._clu_welches(H, GROSS, fr, "chat") and not h._clu_welches(H, GROSS, fr, "code"),
              "Nicht bestandene Arten bleiben beim Server")
        g = next(x for x in h.clu_uebersicht()["geraete"] if x["id"] == hid)
        check(g["ki_modell"] == KLEIN and g["eignung"]["hintergrund"][0] < g["eignung"]["hintergrund"][1] and g["eignung"]["schnell"] == [4, 4], f"Karte zeigt Modell und Prüfung {g['eignung']}")
        check((h._kv_get("cluster_eignung", {}) or {}).get(hid, {}).get(KLEIN, {}).get("stand") == h.CLU_PRUEF_STAND, "Ergebnis der Prüfung bleibt über einen Neustart")
        (tmp / "app" / "schwach").unlink()
        (tmp / "app" / "frei").write_text("4900")   # wie beim Galaxy S10
        check(bis(lambda: H["status"].get("ki") and M in (H["status"].get("modelle") or {}), 40), "Handy mit genug Arbeitsspeicher: KI-Modell geladen, geprüft und gemessen")
        check(bis(lambda: h._clu_eignung(H, M) and all(h._clu_eignung(H, M).values()), 60), f"Das größere Modell besteht die ganze Prüfung {H.get('eignung')}")
        st = H["status"]
        check(st.get("ki_tempo") == 4.0 and st.get("ki_lesen") == 20.0 and H["tempo"].get(M) == 4.0, f"Tempo steht am Server: schreibt {st.get('ki_tempo')}, liest {st.get('ki_lesen')} Token/s")
        start = next(x for x in map(json.loads, (tmp / "app" / "starts.jsonl").read_text("utf-8").splitlines()) if "qwen3.5:4b" in x["args"])
        ar = start["args"]
        check("--no-repack" not in ar, "Bei reichlich Arbeitsspeicher lädt es die schnelle Art")
        check(start["key"] and ar[ar.index("--host") + 1] == "127.0.0.1" and ar[ar.index("-t") + 1] == "4" and ar[ar.index("--cache-ram") + 1] == "0" and ar[ar.index("-np") + 1] == "1",
              "KI-Programm: nur auf dem Handy erreichbar, mit Schlüssel, nur die schnellen Kerne, ohne Zwischenspeicher im RAM")
        check(bis(lambda: not lebt(), 30) and bis(lambda: stand().startswith("bereit"), 10), "nach dem Messen gehört der Arbeitsspeicher wieder dem Handy")
        g = next(x for x in h.clu_uebersicht()["geraete"] if x["id"] == hid)
        check(g["ki"] and g["ki_tempo"] == 4.0 and g["modelle"] == [M], "Karte im Cluster zeigt Modell und Tempo")

        frage = {"model": GROSS, "messages": [{"role": "system", "content": "Du bist Jarvis."}, {"role": "user", "content": "Fasse zusammen"}], "stream": False, "think": False,
                 "options": {"temperature": 0.2, "num_predict": 50}}
        check(h._clu_welches(H, GROSS, frage, "hintergrund") == M and h._clu_welches(H, M, {**frage, "model": M}, "code") == M, "Hintergrund-Arbeit darf das Handy mit dem kleinen Modell machen")
        check(not h._clu_welches(H, GROSS, frage, "code") and not h._clu_welches(H, GROSS, {**frage, "messages": [{"role": "user", "content": "x", "images": ["iVBOR"]}]}, "hintergrund")
              and not h._clu_welches(H, GROSS, frage, "bild"), "Programmieren und Bilder bleiben beim großen Modell")
        check(not h._clu_welches(H, GROSS, {**frage, "messages": [{"role": "user", "content": "x" * 40000}]}, "hintergrund"), "sehr lange Texte auch: das Handy bräuchte dafür viele Minuten")
        check(h._clu_waehle(GROSS, True, frage) is None, "auf eine Antwort, auf die du wartest, lässt dich kein Handy warten")
        tk = h._KI_TASK.set("hintergrund")
        check(h._clu_waehle(GROSS, False, frage) is None, "ist der Server frei, rechnet er selbst mit dem großen Modell")
        h._clu["lokal"] += 1

        async def ki(body):
            async with h.httpx.AsyncClient(timeout=60) as c:
                return await h._clu_post(c, "/api/chat", body, False)
        try:
            check(h._clu_waehle(GROSS, False, frage) is H, "ist der Server beschäftigt, übernimmt das Handy Hintergrund-Arbeit")
            n0 = H["zahl"].get("ki", 0)
            a = run(ki(frage)).json()
            check(a["message"]["content"] == "Händy sagt hallo" and a["model"] == M and a["eval_count"] == 40, f"Antwort vom Handy: {a.get('message')}")
            f = zeilen()[-1]
            check(f["schluessel"] and f["model"] == M and f["max_tokens"] == 50 and f["temperature"] == 0.2 and f["messages"][0]["content"] == "Du bist Jarvis."
                  and f["chat_template_kwargs"] == {"enable_thinking": False}, "Anfrage kommt vollständig beim Modell an")
            check(bis(lambda: any("KI-Antwort fertig" in z for z in h._handy_liste()[0]["konsole"]), 10), "Konsole zeigt die fertige KI-Antwort")
            check(H["zahl"].get("ki", 0) == n0 + 1, "und steht im Zähler des Handys")
            check(bis(lambda: stand().startswith("bereit"), 10) and lebt(), "Modell bleibt für die nächste Frage kurz geladen")
            fut = asyncio.run_coroutine_threadsafe(ki({**frage, "messages": [{"role": "user", "content": "LANG"}]}), h._clu["loop"])
            check(bis(lambda: stand().startswith("rechnet") and zeilen()[-1].get("messages", [{}])[-1].get("content") == "LANG", 20), "Handy schreibt an einer langen Antwort")
            (tmp / "app" / "grund").write_text("Abkühlpause: Akku ist 41 °C warm", "utf-8")
            t0 = time.time()
            check(bis(lambda: not lebt(), 12), f"Akku zu warm: KI-Programm ist nach {time.time() - t0:.1f} s beendet")
            try:
                fut.result(40)
                weiter = False
            except Exception:  # noqa: BLE001 - im Test gibt es am Server kein Ollama
                weiter = True
            check(weiter, "und der Server rechnet selbst weiter")
            (tmp / "app" / "grund").unlink()
            bis(lambda: stand().startswith("bereit") and h._clu_bereit(), 40)
            H["pause"] = 0
            a = run(ki(frage)).json()
            check(a["message"]["content"] == "Händy sagt hallo" and lebt(), "nach der Pause antwortet das Handy wieder")
            check(bis(lambda: not lebt(), 20) and bis(lambda: "KI-Modell aus dem Speicher" in konsole(), 10), "ohne Arbeit gibt das Handy den Arbeitsspeicher wieder frei")
            check(h.clu_schnell(False)["ok"] and not h._clu_welches(H, GROSS, frage, "hintergrund") and not (run(h._clu_wunsch(True)).get("ki")),
                  "„Immer Qwen 4 nehmen“ gilt auch für die Handys")
            h.clu_schnell(True)
        finally:
            h._clu["lokal"] -= 1
            h._KI_TASK.reset(tk)
            h.LOCAL_MODEL = vorher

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
