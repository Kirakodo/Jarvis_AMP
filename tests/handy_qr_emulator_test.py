"""Alte Handys: Einrichtung per QR-Code in einem echten Android (Emulator). Der Inhalt des Codes geht so an Android, wie ihn der Einrichtungs-Assistent
nach dem Scannen weitergibt (6-mal auf „Willkommen!“ tippen). Danach muss die Helfer-App geladen, geprüft und Geräte-Besitzer sein und USB-Debugging einschalten.
Nicht dabei: die Kamera und Samsungs Assistent, die gibt es nur am echten Handy.
Aufruf: python tests/handy_qr_emulator_test.py <helfer.apk> [Ordner für Bilder]      (genau ein laufender Emulator mit adb root, adb im PATH)
"""
import functools
import http.server
import importlib.util
import json
import re
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APK, BILDER = Path(sys.argv[1]).resolve(), Path(sys.argv[2]) if len(sys.argv) > 2 else None
SERIE = "emulator-5554"
spec = importlib.util.spec_from_file_location("jarvis_handy", ROOT / "server/hud/assets/jarvis_handy.py")
jh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jh)
fehler, geholt = [], []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg), flush=True)
    if not ok:
        fehler.append(msg)


def adb(*a, timeout=60):
    try:
        r = subprocess.run(["adb", "-s", SERIE, *a], capture_output=True, text=True, errors="replace", timeout=timeout)
        return (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return "Zeit abgelaufen"


sh = functools.partial(adb, "shell")


def bild(name):
    if BILDER:
        BILDER.mkdir(parents=True, exist_ok=True)
        with open(BILDER / f"qr-android{sdk}-{name}.png", "wb") as f:
            subprocess.run(["adb", "-s", SERIE, "exec-out", "screencap", "-p"], stdout=f, timeout=60)


class Laden(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        geholt.append(self.path)


srv = http.server.ThreadingHTTPServer(("0.0.0.0", 0), functools.partial(Laden, directory=str(APK.parent)))
threading.Thread(target=srv.serve_forever, daemon=True).start()

adb("root")
time.sleep(3)
adb("wait-for-device", timeout=60)
sdk = int(sh("getprop ro.build.version.sdk"))
check(sh("id -u") == "0", "Emulator gibt Root, nur so lässt sich der Assistent nachstellen")
netz = ("AndroidWifi", "") if sdk >= 30 else ("", "")   # so heißt das WLAN im Emulator, ältere haben keins
code = json.loads(jh.qr_inhalt(APK.read_bytes(), f"http://10.0.2.2:{srv.server_address[1]}/{APK.name}", *netz))
if not netz[0]:
    code = {k: v for k, v in code.items() if "WIFI" not in k}
# Zurück auf „noch nie eingerichtet“. Android merkt sich das Ende der Einrichtung zusätzlich in device_policies.xml, das liest es nur beim Start.
sh("settings put global stay_on_while_plugged_in 3; settings put secure user_setup_complete 0; settings put global device_provisioned 0; sleep 4; sync; stop; sleep 2; "
   "rm -f /data/system/device_policies.xml; setprop sys.boot_completed 0; start")
t0 = time.time()
while time.time() - t0 < 150 and sh("getprop sys.boot_completed") != "1":
    time.sleep(2)
time.sleep(8)
check(sh("settings get secure user_setup_complete; settings get global device_provisioned").split() == ["0", "0"], "Handy steht wie nach dem Löschen da: noch nicht eingerichtet")
if netz[0]:   # der Assistent gibt den WLAN-Namen in Anführungszeichen weiter, so vergleicht Android ihn
    code["android.app.extra.PROVISIONING_WIFI_SSID"] = f'"{netz[0]}"'
sh("logcat -c")
extras = " ".join(("--ecn" if k.endswith("COMPONENT_NAME") else "--ez" if isinstance(v, bool) else "--es") + f" {k} {shlex.quote(str(v).lower() if isinstance(v, bool) else v)}" for k, v in code.items())
print(sh("am start -a android.app.action.PROVISION_MANAGED_DEVICE_FROM_TRUSTED_SOURCE " + extras + " --ei android.app.extra.PROVISIONING_TRIGGER 2"), flush=True)

besitzer = lambda: jh.PKG in sh("dumpsys device_policy | grep -A6 'Device Owner'")  # noqa: E731
JA = re.compile(r"accept|agree|next|continue|set up|^ok$|done|got it", re.I)
t0, zuletzt = time.time(), ""
while time.time() - t0 < 300 and not besitzer():
    x = sh("uiautomator dump /data/local/tmp/b.xml >/dev/null 2>&1; cat /data/local/tmp/b.xml")
    texte = [t for t in re.findall(r' text="([^"]+)"', x)][:12]
    if str(texte) != zuletzt:
        zuletzt = str(texte)
        print("    Bildschirm:", texte, flush=True)
        bild(str(int(time.time() - t0)))
    for n in re.findall(r"<node [^>]*>", x):
        t, b = re.search(r' text="([^"]*)"', n), re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', n)
        if t and b and JA.search(t[1]) and len(t[1]) < 25 and ('clickable="true"' in n or "CheckBox" in n) and 'checked="true"' not in n:
            x1, y1, x2, y2 = map(int, b.groups())
            print("    tippe:", t[1], flush=True)
            sh(f"input tap {(x1 + x2) // 2} {(y1 + y2) // 2}")
    time.sleep(2)
check(any(APK.name in str(p) for p in geholt), "Android hat die Helfer-App mit der Adresse aus dem Code geladen")
check(besitzer(), "Android hat die Unterschrift geprüft und die Helfer-App zum Geräte-Besitzer gemacht")
an = lambda: "USB-Debugging eingeschaltet" in adb("logcat", "-d", "-s", "Jarvis-Helfer")  # noqa: E731
t0, fertig = time.time(), False
while time.time() - t0 < 60 and not an():
    if time.time() - t0 > 10 and not fertig:   # so beendet der Assistent die Einrichtung
        fertig = True
        sh("settings put global device_provisioned 1; settings put secure user_setup_complete 1")
        print(sh("am start -a android.app.action.PROVISION_FINALIZATION"), flush=True)
    time.sleep(2)
check(an() and sh("settings get global adb_enabled") == "1", "Helfer-App schaltet USB-Debugging selbst ein")
if sdk >= 31:
    check("Einrichtung" in adb("logcat", "-d"), "Android 12 und neuer fragt die Helfer-App nach der Art der Einrichtung")
bild("ende")
if fehler:
    print("\n".join(x for x in adb("logcat", "-d").splitlines() if re.search("rovision|jarvis|AndroidRuntime|DevicePolicy|DownloadManager", x, re.I))[-12000:])
print("\nFEHLER:\n" + "\n".join(fehler) if fehler else "\nAlles gut")
sys.exit(1 if fehler else 0)
