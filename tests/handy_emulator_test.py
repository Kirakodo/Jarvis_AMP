"""Alte Handys: Jarvis richtet ein frisch gelöschtes Android wirklich ein (Android-Emulator, echte Helfer-App, echtes adb).

Der Emulator steht für ein Handy nach dem Löschen oder Umflashen. Ablauf wie am Kabel: jarvis_handy.einrichten() mit fester Konsole, danach
muss die App Geräte-Besitzer sein, das Handy auf die Konsole gesperrt, mit dem (nachgebauten) Jarvis-Server verbunden, und das auch nach einem Neustart.
Nur der Geräteschutz ist hier ersetzt: Er lässt Emulatoren absichtlich nie durch.
Aufruf: python tests/handy_emulator_test.py <helfer.apk> [Ordner für Bilder]      (genau ein laufender Emulator, adb im PATH)
"""
import hashlib
import http.server
import importlib.util
import json
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APK, BILDER = Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None
SERIE = "emulator-5554"
spec = importlib.util.spec_from_file_location("jarvis_handy", ROOT / "server/hud/assets/jarvis_handy.py")
jh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jh)
fehler, tmp = [], Path(tempfile.mkdtemp(prefix="handy-emu-"))


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg), flush=True)
    if not ok:
        fehler.append(msg)


def lauf(cmd, timeout=60):
    try:
        r = subprocess.run([str(x) for x in cmd], capture_output=True, text=True, errors="replace", timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return 124, "Zeit abgelaufen"


# ---- nachgebauter Jarvis-Server ----
anfragen = []


class Server(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):  # noqa: N802
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        anfragen.append((time.time(), self.path, dict(self.headers), d))
        time.sleep(1)
        b = b'{"jobs": []}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650", "-subj", "/CN=jarvis", "-keyout", tmp / "k.pem", "-out", tmp / "c.pem"], check=True, capture_output=True)
fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert((tmp / "c.pem").read_text())).hexdigest()
srv = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Server)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(tmp / "c.pem", tmp / "k.pem")
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"https://10.0.2.2:{srv.server_address[1]}"   # so heißt dieser Rechner im Emulator


class Emulator(jh.Handy):
    def am_kabel(self, serie):
        return serie == SERIE

    def liste(self):
        return re.findall(r"^(emulator-5554)\s+(\w+)$", lauf(["adb", "devices"])[1], re.M)

    def pruefen_eigen(self, serie):
        self.pruefen(serie)
        return {**self.info(serie), "abi": "arm64-v8a"}


def step(job, log, name, pct, hinweis=""):
    print(f"-- {name}", flush=True)


h = Emulator(types.SimpleNamespace(run=lauf, adb=lambda: "adb", step=step, tools=lambda *a: None, fremd=lambda i: False, Stop=RuntimeError, ordner=tmp / "d", sudo=False,
                                   download=lambda job, log, url, ziel, *a: (ziel.parent.mkdir(parents=True, exist_ok=True), shutil.copy(APK, ziel))))


def sh(cmd, timeout=60):
    return h.sh(SERIE, cmd, timeout)


def vorne():
    return "\n".join(x for x in sh("dumpsys activity activities").splitlines() if "ResumedActivity" in x)


def bis(f, dauer):
    t0 = time.time()
    while time.time() - t0 < dauer:
        if r := f():
            return r
        time.sleep(2)
    return f()


def bild(name):
    if BILDER:
        BILDER.mkdir(parents=True, exist_ok=True)
        with open(BILDER / f"android{sdk}-{name}.png", "wb") as f:
            subprocess.run(["adb", "-s", SERIE, "exec-out", "screencap", "-p"], stdout=f, timeout=60)


def richte_ein(token, **a):
    job = {}
    text = h.einrichten(job, lambda s, p=None: print("   ", s, flush=True), {"serie": SERIE, "ja": modell, "id": "hd-0123456789", "token": token, "url": URL, "fp": fp, "apk": "x", "konsole": True, **a})
    print("  =>", text, flush=True)
    return text, job


sdk = int(sh("getprop ro.build.version.sdk"))
modell = jh.bewerten({**h.info(SERIE), "abi": "arm64-v8a"})["modell"]
print(f"Android {sh('getprop ro.build.version.release')} (SDK {sdk}), {modell}", flush=True)
netz = {"ssid": "AndroidWifi", "passwort": ""} if sdk >= 30 else {}   # so heißt das WLAN im Emulator, ältere haben keins

check(re.fullmatch(r"[0-9a-f]{8,16}", sh("settings get secure android_id")), "Kennung lesbar, daran merkt Jarvis, dass gelöscht wurde")
# ---- Jarvis liest den echten Bildschirm und tippt selbst (vor dem Sperren auf die Konsole) ----
sh("settings put global development_settings_enabled 1; settings put global stay_on_while_plugged_in 0")
sh_echt = h.sh


def sh_zeigen(serie, cmd, timeout=30):   # jeder Griff ans Handy steht im Protokoll
    out = sh_echt(serie, cmd, timeout)
    if "uiautomator" in cmd:
        print("    Bildschirm:", sorted(set(re.findall(r'package="([^"]*)"', out))), [t for t in re.findall(r' text="([^"]+)"', out)][:14], "" if "<node" in out else out[-200:], flush=True)
    else:
        print("    >", cmd[-150:], "|", out[-200:].replace("\n", " "), flush=True)
    return out


h.sh = sh_zeigen
if sdk < 26:   # wie der Mensch: 7-mal auf die Build-Nummer. Ohne das schaltet Android 7 die Entwickleroptionen gleich wieder ab
    h._seite({}, SERIE, "-a android.settings.DEVICE_INFO_SETTINGS")
    for _ in range(12):
        k = h._schirm(SERIE)
        if n := next((n for n in k if n.get("text") == "Build number"), None):
            x, y = (n["b"][0] + n["b"][2]) // 2, (n["b"][1] + n["b"][3]) // 2
            sh("; ".join([f"input tap {x} {y}"] * 8))
            break
        h._weiter_unten(SERIE, k)
else:
    sh("su 0 pm enable 'com.android.settings/.Settings$DevelopmentSettingsDashboardActivity'")
r = h._oem_schalter({}, SERIE)
bild("entwickler")
check(r in ("an", "grau", "fehlt"), f"Entwickleroptionen bis unten gelesen, OEM-Entsperrung: {r!r}, {[n.get('text') for n in h._schirm(SERIE) if n.get('text')][:12]}")
r = h._oem_schalter({}, SERIE, "^Stay awake$")
check(r == "an" and sh("settings get global stay_on_while_plugged_in") not in ("0", "null", ""), f"Schalter im echten Android selbst umgelegt ({r!r})")
r = h._alles_loeschen({}, SERIE, druecken=False)   # letzter Knopf: erkennen, aber noch nicht drücken, sonst ist der Emulator leer
bild("zuruecksetzen")
check(r == "bereit", f"Zurücksetzen bis zum letzten Knopf durchgetippt ({r!r}, {[n.get('text') for n in h._schirm(SERIE) if n.get('text')]})")
if sdk == 30:   # dieser Emulator hat keine Recovery: Android bekommt den Auftrag, löscht aber nicht wirklich. Android 14 prüft vorher einen Speicherbereich, den der Emulator nicht hat
    lauf(["adb", "-s", SERIE, "logcat", "-c"])
    r = h._alles_loeschen({}, SERIE)
    time.sleep(3)
    log = "\n".join(x for x in lauf(["adb", "-s", SERIE, "logcat", "-d"])[1].splitlines() if re.search("MasterClear|FACTORY.RESET|RecoverySystem", x))
    check(r == "los" and re.search("MasterClear|FACTORY.RESET|RecoverySystem", log), f"letzter Knopf gedrückt, Android hat den Auftrag zum Löschen bekommen ({r!r}, {log[-600:]})")
h.sh = sh_echt
sh("input keyevent KEYCODE_HOME; settings put global stay_on_while_plugged_in 0")

sh("settings put global device_provisioned 0; settings put secure user_setup_complete 0")   # wie direkt nach dem Umflashen, ohne Einrichtungs-Assistent
text, job = richte_ein("A" * 40, firmware=True, **netz)
check("mit Jarvis verbunden" in text and "nur noch die Konsole" in text and not job["offen"], "eingerichtet und wirklich verbunden")
check(any(p == "/j/cluster/holen" and "A" * 40 in json.dumps([k, d]) for _t, p, k, d in anfragen), "Server hat das Handy mit seinem Schlüssel gesehen")
# Das KI-Programm (llama.cpp) braucht Android 9. Darunter muss die App das merken und ohne weitermachen.
api_stufe, zeilen = int(sh("getprop ro.build.version.sdk") or 0), "\n".join(h.helfer_stand(SERIE)["zeilen"])
check(("KI-Programm ist da" in zeilen) if api_stufe >= 28 else ("KI-Programm startet auf diesem Handy nicht" in zeilen),
      f"KI-Programm unter Android-Stufe {api_stufe}: {[z for z in zeilen.splitlines() if 'KI-Programm' in z]}")
s = h.helfer_stand(SERIE)
check(s.get("besitzer") == "1" and bis(lambda: h.helfer_stand(SERIE).get("gesperrt") == "1", 30), f"App ist Geräte-Besitzer und sperrt den Bildschirm ({s})")
check(bis(lambda: any(re.search(r"[1-9]\d* andere Apps ausgeblendet", z) for z in h.helfer_stand(SERIE)["zeilen"]), 60), "andere Apps sind ausgeblendet")
for taste in ("KEYCODE_HOME", "KEYCODE_APP_SWITCH", "KEYCODE_BACK"):
    sh("input keyevent " + taste)
    time.sleep(3)
    check(".Konsole" in vorne(), f"{taste}: die Konsole bleibt vorne ({vorne().strip()[:120]})")
bild("konsole")
sh("am start -a android.settings.SETTINGS")
check(bis(lambda: "settings" in vorne().lower(), 20), "Knopf „Android“: die Einstellungen gehen trotzdem auf (WLAN, Zurücksetzen)")
sh("input keyevent KEYCODE_HOME")
check(bis(lambda: ".Konsole" in vorne(), 20), "Home führt aus den Einstellungen zurück zur Konsole")

# nochmal einrichten: neuer Schlüssel, obwohl sich die App als Besitzer nicht von außen leeren lässt
anfragen.clear()
text, job = richte_ein("B" * 40, **netz)
check("mit Jarvis verbunden" in text and any("B" * 40 in json.dumps([k, d]) for _t, _p, k, d in anfragen), "zweites Einrichten übernimmt den neuen Schlüssel")

# Neustart: alles muss von selbst wiederkommen
lauf(["adb", "-s", SERIE, "reboot"])
time.sleep(10)
lauf(["adb", "-s", SERIE, "wait-for-device"], 180)
check(bis(lambda: sh("getprop sys.boot_completed") == "1", 240), "Emulator ist neu gestartet")
t0 = time.time()
check(bis(lambda: h.helfer_stand(SERIE).get("verbunden") == "1" and any(t > t0 for t, *_ in anfragen), 150), "nach dem Neustart von selbst wieder verbunden")
check(bis(lambda: ".Konsole" in vorne() and h.helfer_stand(SERIE).get("gesperrt") == "1", 60), f"nach dem Neustart wieder nur die Konsole ({vorne().strip()[:120]})")
bild("neustart")
if fehler:
    print(sh("logcat -d | grep -iE 'jarvis|AndroidRuntime|DevicePolicy|LockTask' | tail -150"))
print("\nFEHLER:\n" + "\n".join(fehler) if fehler else "\nAlles gut")
sys.exit(1 if fehler else 0)
