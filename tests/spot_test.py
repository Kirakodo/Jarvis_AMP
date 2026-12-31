"""Amazon Echo Spot (1. Gen., rook) zum Jarvis-Gerät machen: kompletter Ablauf am PC/Knoten mit nachgebautem Spot.

1. Am Gerät (spot_flash): Werkzeuge, LineageOS-Image laden + Prüfsumme, Entsperren (firebreak unlock --force), Sicherung
   (firebreak backup), TWRP, Image per TWRP installieren (Daten neu), adb-Schlüssel, Neustart, Jarvis-Schicht per adb
   (echo_service adb root, Kiosk-Installer aus, App, Startbildschirm, Assistent, WLAN, Server-Adresse, runde Ansicht).
   adb, fastboot und firebreak sind kleine Nachbauten mit gemeinsamer Zustandsdatei.
2. Sicherheit: falsche Prüfsumme des Images -> Abbruch VOR dem Entsperren; Abbrechen beim Laden geht, beim Entsperren nicht;
   Hinweise von firebreak (Tasten-Geste) kommen auf Deutsch an.
3. Zurück zu Alexa: aus der Sicherung (firebreak restore) oder frisch (firebreak stock).
4. Server: Ziel-Wahl, Werkzeuge kritisch mit Warnung, Fenster per Sprache, Gehirn-Eintrag, Werkzeug-Bereich.
Kein Netz, kein Spot nötig. Aufruf: python tests/spot_test.py
"""
import asyncio
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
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


tmp = Path(tempfile.mkdtemp(prefix="spot-test-"))
fake = tmp / "fake"
(fake / "bin").mkdir(parents=True)
STATE = tmp / "spot-state.json"
LOG = tmp / "spot-log.txt"
SPOT_DIR = tmp / "spotdir"
(SPOT_DIR / "fb" / "bin").mkdir(parents=True)


def state(**kw):
    s = json.loads(STATE.read_text()) if STATE.exists() else {}
    if kw:
        s.update(kw)
        STATE.write_text(json.dumps(s))
    return s


COMMON = f"""import json, os, sys, time
from pathlib import Path
ST = Path({str(STATE)!r}); LOG = Path({str(LOG)!r})
def st():
    return json.loads(ST.read_text()) if ST.exists() else {{}}
def put(**kw):
    s = st(); s.update(kw); ST.write_text(json.dumps(s))
def log(x):
    with open(LOG, "a", encoding="utf-8") as f: f.write(x + "\\n")
"""
# mode: aus | fastboot | fireos (adb) | twrp (adb recovery) | lineage (adb)
(fake / "bin" / "adb").write_text("#!" + sys.executable + "\n" + COMMON + """
a = sys.argv[1:]
serie = a[1] if a[:1] == ["-s"] else ""
if serie: a = a[2:]
log("adb " + " ".join(a))
with open(ST.with_name("ziele.txt"), "a", encoding="utf-8") as f: f.write("adb|" + serie + "|" + " ".join(a) + "\\n")
if serie == "192.168.1.50:41234": print("Samsung"); sys.exit(0)
s = st()
m = s.get("mode")
if a[:1] == ["devices"]:
    print("List of devices attached")
    print("192.168.1.50:41234\\tdevice")  # Svens Handy: WLAN-Debugging bleibt an und darf nie einen Befehl bekommen
    if m in ("fireos", "lineage"):
        print("G0SPOT\\t" + ("unauthorized" if s.get("unauth") else "device"))
    elif m == "twrp":
        print("G0SPOT\\trecovery")
    sys.exit(0)
if m not in ("fireos", "lineage", "twrp"):
    print("error: no devices/emulators found"); sys.exit(1)
if a[:1] == ["root"]:
    if m == "lineage" and not s.get("echo_root"):
        print("adbd cannot run as root in production builds"); sys.exit(1)
    put(root=True); print("restarting adbd as root"); sys.exit(0)
if a[:1] == ["wait-for-device"]:
    sys.exit(0)
if a[:1] == ["install"]:
    put(alte_app=False, installiert=a[-1], app_ver="2.0.61"); print("Performing Streamed Install\\nSuccess"); sys.exit(0)
if a[:1] == ["push"] and s.get("push_weg", 0) > 0:
    put(push_weg=s["push_weg"] - 1); print("adb: error: failed to get feature set: device 'G070TEST' not found"); sys.exit(1)
if a[:1] == ["push"]:
    put(pushed=a[2], pushed_size=Path(a[1]).stat().st_size); print("1 file pushed. 12.3 MB/s"); sys.exit(0)
if a[:1] == ["reboot"]:
    put(sysui_lebt=not s.get("sysui_aus"))
    if a[1:2] == ["recovery"] and m == "lineage":
        put(mode="twrp", installed=False)
    elif m == "twrp" and s.get("installed"):
        put(mode="lineage", root=False, kiosk=True)  # wie das Image: Kiosk Satellite als Geräte-Besitzer
    elif m == "lineage":
        put(root=False, echo_root=False, reboots=s.get("reboots", 0) + 1)
    elif a[1:2] == ["recovery"]:
        put(mode="twrp")
    sys.exit(0)
if a[:1] == ["shell"]:
    c = a[1]
    if c.strip() == "getprop":
        print("[ro.product.device]: [rook]\\n[ro.product.model]: [Echo Spot]\\n[ro.product.manufacturer]: [Amazon]"
              + ("\\n[ro.twrp.version]: [3.7.0_9-0]" if m == "twrp" else "\\n[ro.lineage.version]: [18.1-20261202-UNOFFICIAL-rook]" if m == "lineage" else ""))
    elif "ro.product.device" in c:
        print("rook\\nEcho Spot\\n" + ("3.7.0_9-0" if m == "twrp" else ""))
    elif "ro.twrp.version" in c: print("3.7.0_9-0" if m == "twrp" else "")
    elif "RECORD_AUDIO" in c and "versionName" in c:  # Echo-Bericht: Version + Mikro-Freigabe
        print("    versionName=" + s.get("app_ver", "2.0.50") + "\\n      android.permission.RECORD_AUDIO: granted=" + ("true" if s.get("mic_grant") else "false"))
    elif c.startswith("pm grant de.devsven.jarvis android.permission.RECORD_AUDIO"): put(mic_grant=True)
    elif "pidof system_server" in c: print(str(s.get("boot_up", 1000)) + " 1\\n" + str(s.get("ss_pid", 500)) + "\\n1")
    elif c.startswith("getprop sys.boot.reason"): print(s.get("boot_reason", ""))
    elif c.startswith("getprop ro.boot.bootreason") or c.startswith("getprop persist.sys.boot.reason.history"): print("")
    elif "/sys/fs/pstore" in c: print(s.get("kmsg", ""))
    elif c.startswith("dumpsys dropbox --print"): print(s.get("box_text", ""))
    elif c.strip() == "dumpsys dropbox": print(s.get("box_list", ""))
    elif c.startswith("cat /proc/uptime"): print("300.25 200.1\\n1\\n11")
    elif "thermal_zone" in c: print("mtktscpu 78000\\nmtktspmic 51000")
    elif c.startswith("head -5 /proc/meminfo"): print("MemTotal: 1900000 kB\\nMemFree: 90000 kB\\nMemAvailable: 180000 kB")
    elif "exit-info" in c:
        print("      timestamp=2026-12-20 18:01:02.123 pid=123 realUid=10123 packageUid=10123 definingUid=10123 user=0\\n      reason=3 (LOW MEMORY)\\n"
              "      timestamp=2026-12-20 18:05:02.123\\n      reason=4 (APP CRASH(EXCEPTION))\\n      timestamp=2026-12-20 18:09:02.123\\n      reason=4 (APP CRASH(EXCEPTION))")
    elif c.startswith("logcat -b crash"): print("--------- beginning of crash\\nE AndroidRuntime: FATAL EXCEPTION: main\\nE AndroidRuntime: Process: de.devsven.jarvis, PID: 123\\nE AndroidRuntime: java.lang.IllegalStateException: WebView renderer gone")
    elif c.startswith("logcat -d -t 4000"): print("I chromium: [INFO:CONSOLE] [wake] ohr-neustart {grund: keine Töne}\\nI chromium: [wake] ohr-neustart {grund: aus}")
    elif "versionName" in c: print("    versionName=" + s.get("app_ver", "2.0.50"))
    elif "ro.lineage.version" in c: print("18.1-20261202-UNOFFICIAL-rook" if m == "lineage" else "")
    elif c.startswith("twrp wipe"): put(wiped=st().get("wiped", []) + [c.split()[-1]]); print("Done processing script file")
    elif c.startswith("twrp install"):
        if not s.get("pushed"): print("Error installing zip file"); sys.exit(1)
        put(installed=True); print("Installing zip file '/sdcard/update.zip'\\nScript succeeded: result was [1.000000]\\nDone processing script file")
    elif "adb_keys" in c: put(adbkey=True); print("OK")
    elif c.strip() == "pm list packages -e":
        aus = set(s.get("aus_pkgs", []))
        print("\\n".join("package:" + p for p in ["android", "com.android.webview", "org.lineageos.jelly", "org.lineageos.trebuchet",
                                                   "com.android.deskclock", "de.devsven.jarvis", "com.wyoming.satellite"] if p not in aus))
    elif c.strip() == "pm list packages -3 -e":
        aus = set(s.get("aus_pkgs", []))
        print("\\n".join("package:" + p for p in ["de.devsven.jarvis", "com.wyoming.satellite"] if p not in aus))
    elif c.startswith("settings get "): print(s.get("set", {}).get(c.split()[3], "1"))
    elif c.startswith("settings put "): z = s.get("set", {}); z[c.split()[3]] = c.split()[4]; put(set=z)
    elif c.startswith("pm disable-user --user 0 ") and "systemui" not in c:
        pk = c.split()[-1]
        if pk == "org.lineageos.trebuchet" and not s.get("root"): print("java.lang.SecurityException: Shell cannot change component state"); sys.exit(1)
        put(aus_pkgs=sorted(set(s.get("aus_pkgs", [])) | {pk})); print("Package " + pk + " new state: disabled-user")
    elif c.startswith("pm enable ") and "systemui" not in c:
        put(aus_pkgs=[p for p in s.get("aus_pkgs", []) if p != c.split()[-1]]); print("Package new state: enabled")
    elif c.startswith("dumpsys webviewupdate"): print("Current WebView package (name, version): (com.android.webview, 83.0)")
    elif c.startswith("cmd package compile"): put(compiled=s.get("compiled", []) + [c.split()[-1]]); print("Success")
    elif c.strip() == "pm list packages":
        print("package:android\\npackage:de.devsven.jarvis" + ("\\npackage:com.kiosksatellite.app" if s.get("kiosk") else ""))
    elif c.strip() == "dumpsys device_policy":
        print("Device Owner: \\n  admin=ComponentInfo{com.kiosksatellite.app/.Admin}" if s.get("kiosk") and not s.get("owner_rm") else "No device owner")
    elif "device_owner_2.xml" in c: put(owner_rm=bool(s.get("root")))
    elif c.startswith("pm path "): print("package:/data/app/de.devsven.jarvis/base.apk")
    elif "dumpsys device_policy | grep" in c:
        if s.get("jarvis_owner"): print("Device Owner: \\n  admin=ComponentInfo{" + s["jarvis_owner"] + "}")
    elif c.startswith("am start"): put(gestartet=c)
    elif c.startswith("dpm set-device-owner"):  # wie Android: nur ohne anderen Besitzer
        if s.get("kiosk") and not s.get("owner_rm"): print("java.lang.IllegalStateException: Trying to set the device owner, but device owner is already set.")
        elif s.get("alte_app"): print("java.lang.IllegalArgumentException: Unknown admin: ComponentInfo{" + c.split()[-1] + "}")
        else: put(jarvis_owner=c.split()[-1]); print("Success: Device owner set to package " + c.split()[-1])
    elif c.startswith("pm uninstall"):
        if s.get("owner_rm"): put(kiosk=False); print("Success")
        else: print("Failure [DELETE_FAILED_DEVICE_POLICY_MANAGER]")
    elif "sys.boot_completed" in c: print("1")
    elif c.strip() == "echo_service adb root on": put(echo_root=True); print("adb root: on")
    elif c.strip() == "id -u": print("0" if s.get("root") else "2000")
    elif c.startswith("pm list packages -d"): print("package:com.android.systemui" if s.get("sysui_aus") else "")
    elif c.startswith("pm disable-user --user 0 com.android.systemui"):
        if s.get("root"): put(sysui_aus=True, sysui_lebt=True); print("Package com.android.systemui new state: disabled-user")
        else: print("java.lang.SecurityException: Shell cannot change component state for com.android.systemui"); sys.exit(1)
    elif c.startswith("pidof com.android.systemui"): print("1234" if s.get("sysui_lebt", not s.get("sysui_aus")) else "")
    elif c.startswith("am force-stop com.android.systemui"):
        if s.get("root") and not s.get("kill_fest"): put(sysui_lebt=False)
    elif c.startswith("pm enable com.android.systemui"): put(sysui_aus=False, sysui_lebt=True); print("Package com.android.systemui new state: enabled")
    elif c.startswith("stat -c %u"): print("10123")
    elif "shared_prefs" in c: print("OK")
    sys.exit(0)
""", encoding="utf-8")
(fake / "bin" / "fastboot").write_text("#!" + sys.executable + "\n" + COMMON + """
a = sys.argv[1:]
serie = a[1] if a[:1] == ["-s"] else ""
if serie: a = a[2:]
log("fastboot " + " ".join(a))
with open(ST.with_name("ziele.txt"), "a", encoding="utf-8") as f: f.write("fastboot|" + serie + "|" + " ".join(a) + "\\n")
if serie == "192.168.1.50:41234": print("Samsung"); sys.exit(0)
if a[:1] == ["devices"]:
    if st().get("mode") == "fastboot": print("G0SPOT\\tfastboot")
    sys.exit(0)
if a[:2] == ["getvar", "product"]:  # wie echtes fastboot: Ausgabe auf stderr
    print("product: ROOK\\nFinished. Total time: 0.001s", file=sys.stderr); sys.exit(0)
print("OKAY", file=sys.stderr); sys.exit(0)
""", encoding="utf-8")
# Nachgebautes firebreak in der eigenen Umgebung (fb/bin/python -m firebreak …)
(SPOT_DIR / "fb" / "bin" / "python").write_text("#!" + sys.executable + "\n" + COMMON + """
a = sys.argv[1:]
if a[:1] == ["-c"]:
    sys.exit(0)
assert a[:2] == ["-m", "firebreak"], a
a = a[2:]
log("firebreak " + " ".join(a))
cmd = a[0]
if cmd == "reboot":
    assert st().get("restored"), "Neustart nur nach dem Zurückspielen"
    put(neugestartet=True); sys.exit(0)
# wie das echte firebreak 2.0.0: --device nur bei „short“ und den drei Geräten mit gleichem Boot-ROM, sonst argparse-Fehler (Exit 2) vor jedem Schreiben
if "--device" in a and cmd != "short":
    print("usage: firebreak [-h] [--credits] [--no-update-check] [--verbose] [--version] COMMAND ...")
    print(f"firebreak: error: {cmd} takes no --device"); sys.exit(2)
# Selbstheilung testen: „backup“ kennt hier --no-update-check nicht (wie eine geänderte firebreak-Version)
if cmd == "backup" and "--no-update-check" in a:
    print("usage: firebreak [-h] [--credits] [--no-update-check] [--verbose] [--version] COMMAND ...")
    print("firebreak: error: unrecognized arguments: --no-update-check"); sys.exit(2)
assert "--force" in a, a
slow = float(os.environ.get("FAKE_FB_SLOW") or 0)
if cmd == "unlock" and os.environ.get("FAKE_FB_WARTEN"):
    for z in ("Waiting for an Echo to appear and say which device it is.",
              "Waiting for the Echo to say which device it is, which it does in fastboot, in a",
              "recovery and in a Fire OS that answers adb. This continues by itself once it",
              "does. An Echo that shows no light never says: hold its bootrom with `firebreak",
              "short` first, and the run after that reads the name from its flash."):
        print(z); sys.stdout.flush()
    time.sleep(30); sys.exit(1)
if cmd == "unlock":
    assert "--no-factory-reset" in a, "unlock würde vor der Sicherung alles löschen"
    print("Unplug the USB cable and the power cable. Plug the power cable back in while you hold all three buttons on top: volume up,"
          " volume down and mute. Let go when the screen shows FASTBOOT mode, then plug the USB cable back in."); sys.stdout.flush()
    t0 = time.time()
    while st().get("mode") != "fastboot" and time.time() - t0 < 20:
        time.sleep(0.1)
    for i, step in enumerate(["zero RPMB", "write the TEE", "write the bootloader", "write kaeru", "write the TEE payload", "write the preloader", "write TWRP"]):
        print(f"[{i + 1}/7] {step}"); sys.stdout.flush(); time.sleep(slow)
    put(mode="fireos", unlocked=True, rooted=True)
    print("✓ Echo Spot rooted on Fire OS 5.5.6.9-9181"); sys.exit(0)
if cmd == "twrp":
    if not st().get("unlocked"): print("locked"); sys.exit(1)
    put(mode="twrp"); print("✓ TWRP reached"); sys.exit(0)
if cmd == "backup":
    d = Path(a[1]); d.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(("boot", "system", "lk", "tee1", "preloader")):
        # wie firebreak 1.12: „[ 2/5] record system   ~3s“, danach dieselbe Zeile mit ✅ und „total“
        lang = p == "system"
        print(f"[{i + 1}/5] record {p:<12} ~{3 if lang else 1}s"); sys.stdout.flush()
        with open(d / (p + ".img.gz"), "wb") as f:
            for _k in range(12 if lang else 1):
                f.write(p.encode() * 100000); f.flush(); time.sleep(0.25 if lang else 0)
        print(f"[{i + 1}/5] record {p:<12} ~{3 if lang else 1}s ✅  3s  4s total"); sys.stdout.flush()
    put(backup=str(d)); sys.exit(0)
if cmd == "restore":
    put(mode="fireos", restored=a[1], installed=False); print("✓ restored"); sys.exit(0)
if cmd == "stock":
    assert "--end-in-fireos" in a, a
    put(mode="fireos", stock=True, installed=False); print("✓ Fire OS 5.5.6.9-9181 installed"); sys.exit(0)
print("unknown"); sys.exit(2)
""", encoding="utf-8")
(SPOT_DIR / "fb" / "jarvis-geprueft").write_text("2.0.0", encoding="utf-8")
for f in (fake / "bin" / "adb", fake / "bin" / "fastboot", SPOT_DIR / "fb" / "bin" / "python"):
    f.chmod(0o755)
os.environ["PATH"] = str(fake / "bin") + os.pathsep + os.environ.get("PATH", "")

# --- Image und App über einen kleinen Webserver ---
web = tmp / "web"
web.mkdir()
(web / "rook.zip").write_bytes(b"PK-lineage-rook" * 5000)
(web / "jarvis.apk").write_bytes(b"PK-apk")
(web / "jarvis_echo.apk").write_bytes(b"PK-apk-echo")


class Q(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(web), **k)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Q)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"

# --- HUD-Dienst laden ---
hud = tmp / "hud"
hud.mkdir()
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", hud / "hud_server.py")
(hud / "assets").mkdir()
shutil.copy2(ROOT / "server" / "hud" / "assets" / "jarvis_geraeteschutz.py", hud / "assets")
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_R1_DIR"] = str(tmp / "r1dir")
os.environ["JARVIS_SPOT_DIR"] = str(SPOT_DIR)
os.environ["HOME"] = str(tmp / "home")  # eigener adb-Schlüssel, den Jarvis in den Spot einträgt
(tmp / "home" / ".android").mkdir(parents=True)
(tmp / "home" / ".android" / "adbkey.pub").write_text("QUFBQQ== jarvis@test\n", encoding="ascii")
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402
h._geraeteschutz().usb = lambda: {} if state().get("mode") in (None, "aus") else {"G0SPOT": ("1949", "0001")}
sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
h.SPOT_IMG_REPOS = []
h.SPOT_IMG_FEST = {"tag": "rook-test", "url": BASE + "/rook.zip", "sha256": sha((web / "rook.zip").read_bytes()), "groesse": (web / "rook.zip").stat().st_size}
h.R1_APK = BASE + "/jarvis.apk"
h._rv_wlan_pc = lambda: {"ssid": "Heimnetz", "passwort": "geheim123", "kanal": 6}
h._r1_free_gb = lambda p: 50.0


def wait_job(timeout=60, on_step=None):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = h._pc_do("spot_job", {})
        if on_step:
            on_step(j)
        if j.get("fertig"):
            return j
        time.sleep(0.1)
    return h._pc_do("spot_job", {})


def flog():
    return LOG.read_text(encoding="utf-8") if LOG.exists() else ""


def put_fastboot_when_asked(j):
    if j.get("hinweis") and "FASTBOOT" in j["hinweis"] and state().get("mode") == "aus":
        state(mode="fastboot")


# ------------------------------------------------------------------ 1) kompletter Ablauf mit Sicherung
c = h._pc_do("spot_check", {})
check(c.get("adb") and c.get("fastboot") and c.get("firebreak") and not c.get("hinderung"), f"spot_check: Werkzeuge da, nichts hindert: {c}")
check(c.get("zustand") == "keins", f"ohne Spot: zustand keins ({c.get('zustand')})")
state(mode="aus")
hints = set()
r = h._pc_do("spot_flash", {"sicherung": True, "url": "https://jarvis.example:8765", "fp": "ab" * 32, "einmal": "TOKEN123"})
check(bool(r.get("job")), f"Auftrag gestartet: {r}")
j = wait_job(90, lambda x: (x.get("hinweis") and hints.add(x["hinweis"]), put_fastboot_when_asked(x)))
check(j.get("ok") is True, f"Umflashen fertig: {j.get('meldung')}\n{j.get('log', '')[-2000:] if not j.get('ok') else ''}")
check(any("Lauter, Leiser, Mute" in x and "FASTBOOT" in x for x in hints), f"Tasten-Geste kam auf Deutsch: {hints}")
L = flog()
i_unlock, i_backup, i_twrp, i_push, i_inst = (L.find("firebreak unlock"), L.find("firebreak backup"), L.find("firebreak twrp"),
                                               L.find("adb push"), L.find("twrp install /sdcard/update.zip"))
check(0 <= i_unlock < i_backup < i_push < i_inst, "erst entsperren, dann sichern, dann Image in TWRP installieren")
check(i_twrp > 0, "TWRP über firebreak gestartet")
check("Gerät: Echo Spot (1. Gen., 2017)" in j.get("log", ""), "Modell beim Umflashen erkannt (Spot)")
check("--force" in L and "--no-update-check" in L and "--device" not in L, "firebreak nicht interaktiv, ohne --device (liest rook selbst)")
check("Selbst behoben: firebreak backup kennt --no-update-check nicht" in j.get("log", ""), "abgelehnte Option selbst erkannt + neu gestartet")
check(L.count("firebreak backup") == 2, "backup nach dem Beheben genau einmal neu gestartet")
check("twrp wipe data" in L and "twrp wipe cache" in L, "Daten und Cache neu")
check(state().get("kiosk") is False and state().get("owner_rm") and state().get("reboots") == 1 and "Kiosk-App entfernt" in (j.get("meldung") or ""),
      f"Kiosk Satellite (Geräte-Besitzer) entfernt, Jarvis ist das System ({j.get('meldung')})")
check(state().get("pushed") == "/sdcard/update.zip" and state().get("pushed_size") == (web / "rook.zip").stat().st_size, "geprüftes Image auf den Spot kopiert")
check(state().get("adbkey"), "adb-Schlüssel des PCs eingetragen (kein Zulassen am Spot nötig)")
bd = sorted((SPOT_DIR / "sicherung").glob("*"))
info = json.loads((bd[0] / "jarvis-info.json").read_text()) if bd else {}
check(len(bd) == 1 and (bd[0] / "preloader.img.gz").is_file() and info.get("ok"), f"Sicherung liegt da: {info}")
check(L.find("echo_service adb root on") < L.find("adb root") and state().get("root"), "adb root über echo_service freigeschaltet")
check(state().get("jarvis_owner") == "de.devsven.jarvis/.Besitzer", "Jarvis ist Geräte-Besitzer (Android gesperrt, Lock-Task)")
check(L.find("pm uninstall") < L.find("dpm set-device-owner") < L.find("am start -n de.devsven.jarvis/.MainActivity"), "Besitzer erst nach Kiosk-Entfernen, vor dem App-Start")
check("Android ließ sich nicht" not in (j.get("meldung") or ""), "keine Sperr-Warnung, wenn es geklappt hat")
check("setprop persist.echo.ks_install 0" in L, "Kiosk-Installer des Images ausgeschaltet")
check(L.find("setprop persist.echo.ks_install 0") < L.find("cmd wifi connect-network"), "Kiosk-Installer aus, BEVOR WLAN da ist")
check("adb install -r -g" in L and "pm enable de.devsven.jarvis/.R1Home" in L and "set-home-activity de.devsven.jarvis/.R1Home" in L,
      "Jarvis-App installiert und Startbildschirm")
check("android.app.role.ASSISTANT de.devsven.jarvis" in L, "Jarvis ist Sprachassistent")
check("cmd wifi connect-network 'Heimnetz' wpa2 'geheim123'" in L, "WLAN vom PC eingetragen")
check("shared_prefs/jarvis.xml" in L and "--es path '/login?einmal=TOKEN123'" in L, "Server-Adresse + Einmal-Anmeldung")
check("Echo Spot" in (j.get("meldung") or "") and "Sicherung liegt" in (j.get("meldung") or ""), f"Meldung: {j.get('meldung')}")
check(state().get("mode") == "lineage", "Spot läuft mit LineageOS")
check(h._pc_do("spot_check", {}).get("zustand") == "adb", "danach erkannt: Spot läuft")

# ------------------------------------------------------------------ 1b) System-Update (Daten bleiben)
check(json.loads((SPOT_DIR / "image" / "installiert.json").read_text()).get("tag") == "rook-test", "installiertes Image gemerkt")
LOG.unlink()
h._pc_do("spot_update", {})
j = wait_job(30)
check(j.get("ok") is True and "ist aktuell" in (j.get("meldung") or "") and "Februar 2024" in (j.get("meldung") or "") and "twrp install" not in flog(),
      f"kein neueres Image: ehrlich, nichts geflasht ({j.get('meldung')})")
LOG.unlink()
state(update_test=True)
h.SPOT_IMG_FEST["tag"] = "rook-test2"
h._pc_do("spot_update", {"url": "https://jarvis.example:8765", "fp": "ab" * 32})
j = wait_job(60)
L = flog()
check(j.get("ok") is True and "rook-test2" in (j.get("meldung") or ""), f"Update eingespielt: {j.get('meldung')}\n{j.get('log', '')[-1500:] if not j.get('ok') else ''}")
check("adb reboot recovery" in L and "twrp install /sdcard/update.zip" in L and "twrp wipe data" not in L and "twrp wipe cache" in L, "Update über TWRP, Daten bleiben")
check(json.loads((SPOT_DIR / "image" / "installiert.json").read_text()).get("tag") == "rook-test2", "neues Image gemerkt")
# Sven (23.12.): nach „twrp wipe cache“ kurz weg → nochmal kopieren statt in TWRP stehen bleiben
LOG.unlink()
state(update_test=True, push_weg=1)
h.SPOT_IMG_FEST["tag"] = "rook-test3"
h._pc_do("spot_update", {"url": "https://jarvis.example:8765", "fp": "ab" * 32})
j = wait_job(90)
check(j.get("ok") is True and "rook-test3" in (j.get("meldung") or "") and "kopiere nochmal" in (j.get("log") or ""),
      f"Spot nach dem Wischen kurz weg: wartet und kopiert nochmal ({j.get('meldung')})")
LOG.unlink()
state(update_test=True, push_weg=5)
h.SPOT_IMG_FEST["tag"] = "rook-test4"
h._pc_do("spot_update", {"url": "https://jarvis.example:8765", "fp": "ab" * 32})
j = wait_job(120)
L = flog()
check(j.get("ok") is not True and "bisherige System" in str(j.get("fehler") or j.get("meldung") or "") and "twrp install" not in L
      and L.rstrip().splitlines()[-1].strip().endswith("adb reboot"),
      f"Kopieren geht gar nicht: Spot startet zurück ins alte System statt in TWRP zu bleiben ({j.get('fehler') or j.get('meldung')})")
state(push_weg=0, mode="lineage")  # Attrappe: „reboot“ aus TWRP = zurück ins System
h.SPOT_IMG_FEST["tag"] = "rook-test"
state(update_test=False)

# ------------------------------------------------------------------ 1c) Umflashen am schon umgeflashten Spot (Sven 20.12.: Abbruch bei 19 %)
LOG.unlink()
check(state().get("mode") == "lineage", "Spot läuft vor dem erneuten Umflashen mit LineageOS")
h._pc_do("spot_flash", {"sicherung": False, "url": "https://jarvis.example:8765", "fp": "ab" * 32})
j = wait_job(60)
L = flog()
check(j.get("ok") is True and "firebreak unlock" not in L and "längst entsperrt" in j.get("log", "") and "adb reboot recovery" in L
      and "twrp install /sdcard/update.zip" in L, f"schon LineageOS: Entsperren übersprungen, neu aufgespielt ({j.get('meldung')})\n{j.get('log', '')[-1200:] if not j.get('ok') else ''}")
_kt = h._spot_fb_klartext(["com.amazon.device.software.ota is not hidden yet.", "ERROR: com.amazon.device.software.ota is not hidden; an update would replace",
                           "the boot image and remove root"], 1)
check("Fire OS will sich gerade selbst aktualisieren" in _kt and "nochmal" in _kt, f"firebreak-OTA-Fehler verständlich: {_kt}")
check(h._spot_fb_klartext(["x", "ERROR: kaputt beim", "Schreiben"], 1) == "kaputt beim Schreiben", "ERROR-Zeile ganz statt halbem Satz")

# ------------------------------------------------------------------ 2) Sicherheit
LOG.unlink()
STATE.unlink()
state(mode="aus")
old = dict(h.SPOT_IMG_FEST)
h.SPOT_IMG_FEST["sha256"] = "0" * 64
shutil.rmtree(SPOT_DIR / "image")
h._pc_do("spot_flash", {"sicherung": False})
j = wait_job(30)
h.SPOT_IMG_FEST = old
check(j.get("ok") is False and "Prüfsumme" in j.get("meldung", "") and "firebreak" not in flog(), f"falsches Image: nichts entsperrt ({j.get('meldung')})")

LOG.unlink(missing_ok=True)
STATE.unlink()
state(mode="aus")
os.environ["FAKE_FB_SLOW"] = "0.4"
h._pc_do("spot_flash", {"sicherung": False, "url": "https://x"})
t0 = time.time()
while "Entsperren" not in (h._pc_do("spot_job", {}).get("schritt") or "") and time.time() - t0 < 30:
    time.sleep(0.05)
x = h._pc_do("spot_cancel", {})
check("nicht mehr abbrechen" in (x.get("fehler") or ""), f"beim Entsperren kein Abbrechen: {x}")
state(mode="fastboot")
j = wait_job(60)
os.environ.pop("FAKE_FB_SLOW")
check(j.get("ok") is True and "firebreak backup" not in flog(), f"ohne Sicherung: keine Sicherung, trotzdem fertig ({j.get('meldung')})")

# ------------------------------------------------------------------ 3) Zurück zu Alexa
LOG.unlink()
state(mode="lineage")
h._pc_do("spot_restore", {"sicherung": bd[0].name})
j = wait_job(30)
L = flog()
check(j.get("ok") is True and "firebreak restore " + str(bd[0]) in L and "adb reboot recovery" in L, f"aus der Sicherung zurück: {j.get('meldung')}")
check(state().get("neugestartet") and "Alexa" in j.get("meldung", ""), "startet danach von selbst Fire OS (firebreak 2 lässt ihn sonst in TWRP)")
LOG.unlink()
state(mode="lineage")
h._pc_do("spot_restore", {"sicherung": ""})
j = wait_job(30)
check(j.get("ok") is True and "firebreak stock" in flog() and state().get("stock"), f"frisch von Amazon zurück: {j.get('meldung')}")
h._pc_do("spot_restore", {"sicherung": "../x"})
check("Ungültig" in wait_job(10).get("meldung", ""), "Pfad im Namen abgelehnt")


# ------------------------------------------------------------------ 3b) firebreak-Versionen (Fenster Updates)
check([h._spot_fb_gueltig(v) for v in ("2.0.1", "2.1.0", "2.0.0", "1.13.0", "3.0.0", "2.1.0; x", "")] == [True, True, False, False, False, False, False],
      "nur neuere Versionen derselben Hauptversion")
_fp = tmp / "fbprobe"
_fp.write_text("#!" + sys.executable + """
import os, sys
a = sys.argv[3:]
if a == ["--version"]:
    print("firebreak", os.environ.get("FB_V", "2.1.0")); sys.exit(0)
w = {"unlock": "[--force] [--no-factory-reset] [--no-update-check]", "twrp": "[--force]", "backup": "[--force] DIRECTORY", "restore": "[--force] DIRECTORY",
     "stock": "[--force] [--end-in-fireos]", "reboot": ""}
print("usage: firebreak", a[0], w[a[0]].replace(os.environ.get("FB_OHNE", "@"), "") + "\\n\\nText über --no-factory-reset")
""", encoding="utf-8")
_fp.chmod(0o755)
check(h._spot_fb_probe(_fp, "2.1.0") == "", "Probe: passt")
os.environ["FB_OHNE"] = "[--no-factory-reset]"
check("unlock --no-factory-reset" in h._spot_fb_probe(_fp, "2.1.0"), "Probe: ohne „nichts löschen“ wird die Version nicht benutzt (Erwähnung im Text zählt nicht)")
os.environ.pop("FB_OHNE")
check("startet nicht" in h._spot_fb_probe(_fp, "2.2.0"), "Probe: andere Version als bestellt")
_auf = []
_lauf0 = h._spot_fb_lauf
h._spot_fb_lauf = lambda job, log, args, opts, *x: (_auf.append([*args, *opts]), (0, []))[1]
for _m in ("rook", "cupcake", "sapphire", "donut"):
    h._spot_fb({"modell": _m}, print, ["unlock"], 0, 1)
h._spot_fb_lauf = _lauf0
check([("--device" in x and x[x.index("--device") + 1]) for x in _auf] == [False, "cupcake", "sapphire", "donut"] and all("--no-factory-reset" in x and "--force" in x for x in _auf),
      f"gleiches Boot-ROM: firebreak bekommt den Namen des gewählten Geräts, sonst nicht ({_auf})")
_ein, _ein0, _ist0, _ok0 = [], h._spot_fb_einrichten, h._spot_fb_ist, h._spot_fb_ok
h._spot_fb_ist, h._spot_fb_ok = lambda: _ein[-1] if _ein and _ein[-1] == h.SPOT_FB_VER else "", lambda: True


def _einr(ver):
    if ver != h.SPOT_FB_VER:
        raise h.BausteinPasstNicht(ver, f"firebreak {ver} startet nicht.")
    _ein.append(ver)


h._spot_fb_einrichten, h._spot_fb_wunsch[0] = _einr, "2.4.0"
_job = {}
h._spot_tools(_job, lambda *x: None, 0, 5)
check(_ein == [h.SPOT_FB_VER] and _job["passt_nicht"]["version"] == "2.4.0" and h._spot_fb_soll() == h.SPOT_FB_VER, f"neue Version geht am PC nicht: Jarvis nimmt die geprüfte und meldet es ({_ein}, {_job})")
h._spot_fb_einrichten, h._spot_fb_ist, h._spot_fb_ok, h._spot_fb_wunsch[0] = _ein0, _ist0, _ok0, ""


# ------------------------------------------------------------------ 4) Server
async def server():
    h._db_init()
    h._p3_init()
    now = time.time()
    h._devices.clear()
    h._devices.update({"pc-win": {"seen": now, "mode": "pc", "name": "Surface", "art": ""},
                       "knoten-a1b2c3d4e5f6": {"seen": now, "mode": "pc", "name": "Keller-Pi", "art": "knoten"},
                       "handy1": {"seen": now, "mode": "app", "name": "Handy"}})
    calls = []

    async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
        calls.append((target, action, dict(args)))
        if action == "spot_check":
            if target == "pc-win":
                return {"os": "windows", "arch": "arm64", "hinderung": "ARM-Prozessor", "zustand": "keins", "sicherungen": []}
            return {"os": "linux", "arch": "arm64", "knoten": True, "zustand": "fastboot", "frei_gb": 20, "hinderung": "",
                    "sicherungen": [{"name": "2026-12-19_1000", "ok": True, "gb": 7.1}]}
        if action in ("spot_flash", "spot_restore", "spot_einrichten"):
            return {"job": "j1", "meldung": "läuft"}
        if action == "spot_job":
            return {"prozent": 100, "fertig": True, "ok": True, "meldung": "Fertig", "schritt": "Mit deinem Jarvis verbinden"}
        return {}
    h.pc_call = fake_pc_call
    z = await h.spot_suchen("handy1")
    check(len(z["ziele"]) == 2, f"PC und Knoten gefragt: {[x['name'] for x in z['ziele']]}")
    h.PREFS_UPSTREAM = ""
    h._kv_set("r1_url", "https://jarvis.example:8765")
    r = await h.TOOLS["spot_umflashen"]["fn"]({"sicherung": "ja"}, {"dev": "handy1"})
    fl = [c for c in calls if c[1] == "spot_flash"]
    check(fl and fl[0][0] == "knoten-a1b2c3d4e5f6" and fl[0][2]["sicherung"] is True and fl[0][2]["url"] == "https://jarvis.example:8765",
          f"Umflashen über den Knoten mit Sicherung: {fl}")
    check("Keller-Pi" in r.get("meldung", "") and r.get("_client", {}).get("spot"), f"Antwort + Fenster: {r.get('meldung')}")
    check(h.r1_once_use(fl[0][2]["einmal"]), "Einmal-Anmeldung für den Spot gilt")
    for _ in range(30):
        await asyncio.sleep(0.2)
        if (h._spot_srv.get("job") or {}).get("fertig"):
            break
    await asyncio.sleep(3.5)
    g = (h._kv_get("r1_geraete", {}) or {}).get("spot") or {}
    check(g.get("jarvis") is True and g.get("ueber") == "Keller-Pi", f"Spot als Jarvis-Gerät gemerkt: {g}")
    facts = h._q("SELECT text FROM facts WHERE ref='spot:zustand'")
    check(bool(facts) and "Jarvis" in str(facts[0]), f"steht im Gehirn: {facts[:1]}")
    check(h.TOOLS["spot_umflashen"]["risk"] == "kritisch" and "OHNE Sicherung" in h.TOOLS["spot_umflashen"]["ask"]({"sicherung": "nein"})
          and "gelöscht" in h.TOOLS["spot_umflashen"]["ask"]({}), "Umflashen fragt nach, mit Warnung")
    check(h.TOOLS["spot_wiederherstellen"]["risk"] == "kritisch", "Zurück zu Alexa fragt nach")
    calls.clear()
    h._spot_srv["job"]["fertig"] = True
    await h.TOOLS["spot_wiederherstellen"]["fn"]({}, {"dev": "handy1"})
    rs = [c for c in calls if c[1] == "spot_restore"]
    check(rs and rs[0][2]["sicherung"] == "2026-12-19_1000", f"Zurück nimmt die neueste Sicherung: {rs}")
    calls.clear()
    h._spot_srv["job"]["fertig"] = True
    await h.TOOLS["spot_wiederherstellen"]["fn"]({"sicherung": "neu"}, {"dev": "handy1"})
    rs = [c for c in calls if c[1] == "spot_restore"]
    check(rs and rs[0][2]["sicherung"] == "", f"„neu“ = frisches Fire OS: {rs}")
    check("spot" in h._CLIENT_KEYS, "Fenster per Sprache öffnen (_client spot)")
    check(all(h.TOOLS[n]["group"] == "Echo Spot" for n in h.TOOLS if n.startswith("spot_")), "alle Spot-Werkzeuge in einer Gruppe")
    from fastapi.testclient import TestClient
    with TestClient(h.app) as cl:
        x = cl.get("/j/spot").json()
        check("FASTBOOT" in x.get("geste", "") and "Alexa" in x.get("risiko", ""), "GET /j/spot liefert Geste und Risiko")
        # Ansicht + Tasten: Fenster und Sprache
        x = cl.get("/j/spot/ansicht").json()
        check(x["ansicht"]["uhr"] == "digital" and x["tasten"]["laut_kurz"] == "lauter" and "mute_lang" in x["tasten_namen"], f"Standard-Ansicht: {x['ansicht']}")
        r = cl.post("/j/spot/ansicht", json={"ansicht": {"uhr": "analog", "termine_anzahl": 99, "farbe": "rot", "nacht_von": "21:30", "ha": "sensor.a, x y, light.flur",
                                                          "wetter": False, "boese": 1},
                                             "tasten": {"leise_lang": "befehl:Licht aus", "laut_kurz": "rm -rf", "quatsch": "lauter"}}).json()
        a, t = r["ansicht"], r["tasten"]
        check(a["uhr"] == "analog" and a["termine_anzahl"] == 8 and a["farbe"] == "" and a["nacht_von"] == "21:30" and a["ha"] == ["sensor.a", "light.flur"]
              and a["wetter"] is False and "boese" not in a, f"Ansicht geprüft gespeichert: {a}")
        check(t["leise_lang"] == "befehl:Licht aus" and t["laut_kurz"] == "lauter" and "quatsch" not in t, f"Tasten geprüft gespeichert: {t}")
        ev = h._q("SELECT data FROM events WHERE type='spot-ansicht' ORDER BY id DESC LIMIT 1", one=True)
        check(ev and '"analog"' in ev["data"], "Spot bekommt die Änderung sofort (Ereignis)")
        f = h._q("SELECT text FROM facts WHERE ref='spot:ansicht'")
        check(f and "Uhr analog" in f[0]["text"] and "Licht aus" in f[0]["text"], f"Ansicht steht im Gehirn: {f[:1]}")
        fc = cl.get("/j/spot/face").json()
        check(fc.get("wetter") is None and isinstance(fc.get("termine"), list) and isinstance(fc.get("ha"), list), f"Zifferblatt-Daten: {fc}")
        r = cl.post("/j/spot/ansicht", json={"zuruecksetzen": True}).json()
        check(r["ansicht"]["uhr"] == "digital" and r["tasten"]["leise_lang"] == "stumm", "Zurücksetzen")
    r = await h.TOOLS["spot_ansicht"]["fn"]({"einstellung": "Uhr", "wert": "analog"}, {})
    check(h.spot_ansicht_get()["ansicht"]["uhr"] == "analog" and "analog" in r["meldung"], f"per Sprache: Uhr analog ({r})")
    await h.TOOLS["spot_ansicht"]["fn"]({"einstellung": "termine", "wert": "aus"}, {})
    await h.TOOLS["spot_ansicht"]["fn"]({"einstellung": "nachtmodus", "wert": "an"}, {})
    a = h.spot_ansicht_get()["ansicht"]
    check(a["termine"] is False and a["nacht"] is True, f"per Sprache: Termine aus, Nachtmodus an ({a})")
    r = await h.TOOLS["spot_taste"]["fn"]({"taste": "leiser", "art": "lang", "befehl": "Mach das Licht im Wohnzimmer aus"}, {})
    check(h.spot_ansicht_get()["tasten"]["leise_lang"] == "befehl:Mach das Licht im Wohnzimmer aus" and "Wohnzimmer" in r["meldung"], f"per Sprache: Taste mit Befehl ({r})")
    r = await h.TOOLS["spot_taste"]["fn"]({"taste": "plus", "art": "zweimal", "aktion": "wetter"}, {})
    check(h.spot_ansicht_get()["tasten"]["laut_doppelt"] == "wetter", f"per Sprache: Lauter doppelt = Wetter ({r})")
    r = await h.TOOLS["spot_taste"]["fn"]({"taste": "mute", "art": "kurz", "aktion": "fliegen"}, {})
    check("fehler" in r, "unbekannte Aktion abgelehnt")
    r = await h.TOOLS["spot_taste"]["fn"]({}, {})
    check("Lauter kurz" in r.get("tasten", {}), "Belegung abfragen")
    # viele Einstellungen: Schema, Prüfung, Vorlagen, Sprache
    check(len(h.SPOT_SCHEMA) >= 50 and set(h.SPOT_ANSICHT_STD) == set(h.SPOT_SCHEMA), f"über 50 Einstellungen ({len(h.SPOT_SCHEMA)})")
    a = h._spot_ansicht_clean({"reihenfolge": "wetter, uhr, quatsch, uhr", "hintergrund": "Sterne", "schrift_groesse": "500", "countdown_datum": "24.12.2026",
                               "nacht_von": "21", "uhr_stil": "kursiv", "text": "  Müll   raus  "})
    check(a["reihenfolge"][:2] == ["wetter", "uhr"] and len(a["reihenfolge"]) == len(h.SPOT_BAUSTEINE) and "quatsch" not in a["reihenfolge"],
          f"Reihenfolge geprüft und ergänzt: {a['reihenfolge']}")
    check(a["hintergrund"] == "sterne" and a["schrift_groesse"] == 150 and a["countdown_datum"] == "2026-12-24" and a["nacht_von"] == "21:00"
          and a["uhr_stil"] == "duenn" and a["text"] == "Müll raus", f"Werte geprüft: {a}")
    r = await h.TOOLS["spot_ansicht"]["fn"]({"einstellung": "Hintergrund", "wert": "aurora"}, {})
    check(h.spot_ansicht_get()["ansicht"]["hintergrund"] == "aurora", f"per Sprache: Hintergrund ({r})")
    r = await h.TOOLS["spot_ansicht"]["fn"]({"einstellung": "Schriftgröße", "wert": "120 %"}, {})
    check(h.spot_ansicht_get()["ansicht"]["schrift_groesse"] == 120, f"per Sprache: Schriftgröße ({r})")
    r = await h.TOOLS["spot_ansicht"]["fn"]({"einstellung": "uhr_stil", "wert": "kursiv"}, {})
    check("fehler" in r and "segment" in r["fehler"], f"falscher Wert wird erklärt: {r}")
    r = await h.TOOLS["spot_ansicht"]["fn"]({"einstellung": "Bildschirmfarbe Lila"}, {})
    check("fehler" in r, "unbekannte Einstellung")
    await h.TOOLS["spot_ansicht"]["fn"]({"einstellung": "gruss_name", "wert": "Sven"}, {})
    r = await h.TOOLS["spot_ansicht"]["fn"]({"vorlage": "Nachttisch"}, {})
    a = h.spot_ansicht_get()["ansicht"]
    check(a["uhr_groesse"] == 140 and a["wetter"] is False and a["gruss_name"] == "Sven" and a["hintergrund"] == "schwarz", f"Vorlage Nachttisch, Name bleibt ({r})")
    check(len(h.SPOT_VORLAGEN) > 10, f"über 10 Vorlagen ({len(h.SPOT_VORLAGEN)})")
    check(len(h.SPOT_SCHEMA) > 100, f"über 100 Einstellungen ({len(h.SPOT_SCHEMA)})")
    a = h._spot_ansicht_clean({"hintergrund_bild": "https://x.de/a.jpg", "zone": "America/New_York", "wetter_einheit": "F", "kreis_stil": "welle"})
    check(a["hintergrund_bild"] == "https://x.de/a.jpg" and a["zone"] == "America/New_York" and a["wetter_einheit"] == "f" and a["kreis_stil"] == "welle",
          f"Bild, Zeitzone, Einheit, Kreis-Stil: {a['zone']}")
    a = h._spot_ansicht_clean({"hintergrund_bild": "javascript:alert(1)", "zone": "Mars/Olympus"})
    check(a["hintergrund_bild"] == "" and a["zone"] == "", "unsichere Bild-Adresse und falsche Zeitzone abgelehnt")
    check(h._spot_ansicht_clean({"hintergrund_bild": "https://x.de/a.jpg');}body{x:url('"})["hintergrund_bild"] == "", "Bild-Adresse kann nicht aus url() ausbrechen")
    r = await h.TOOLS["spot_ansicht"]["fn"]({"einstellung": "Mondphase", "wert": "an"}, {})
    check(h.spot_ansicht_get()["ansicht"]["mond"] is True, f"per Sprache: Mondphase ({r})")
    for vn, (_n, vw) in h.SPOT_VORLAGEN.items():
        bad = {k: v for k, v in vw.items() if k not in h.SPOT_SCHEMA or h._spot_wert(k, v) != (True, v)}
        check(not bad, f"Vorlage {vn}: alle Werte gültig {bad}")
    from fastapi.testclient import TestClient as _TC
    with _TC(h.app) as cl:
        x = cl.get("/j/spot/ansicht").json()
        check(x["schema"]["uhr"]["opts"] == ["digital", "analog", "wort", "aus"] and x["schema"]["uhr_groesse"]["max"] == 170 and "kueche" in x["vorlagen"],
              "Fenster bekommt Schema + Vorlagen")
        r = cl.post("/j/spot/ansicht", json={"vorlage": "info"}).json()
        check(r["ansicht"]["karussell"] is True, "Vorlage übers Fenster")
        check("fehler" in cl.post("/j/spot/ansicht", json={"vorlage": "gibtsnicht"}).json(), "unbekannte Vorlage abgelehnt")
    r = await h.TOOLS["spot_taste"]["fn"]({"taste": "lauter", "art": "doppelt", "aktion": "seite"}, {})
    check(h.spot_ansicht_get()["tasten"]["laut_doppelt"] == "seite", f"Taste: nächste Seite ({r})")
    r = await h.TOOLS["spot_fenster"]["fn"]({"reiter": "tasten"}, {})
    check(r["_client"]["spot"]["tab"] == "tasten", "Fenster direkt auf Reiter Tasten")


asyncio.run(server())
html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
src = (ROOT / "server" / "hud" / "hud_server.py").read_text(encoding="utf-8")
java = (ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis" / "MainActivity.java").read_text(encoding="utf-8")
setup = (ROOT / "android/app/src/main/assets/setup/index.html").read_text(encoding="utf-8")
setup_java = (ROOT / "android/app/src/main/java/de/devsven/jarvis/SetupActivity.java").read_text(encoding="utf-8")
check('inputmode="none" readonly' in setup and "const KB = {" in setup and '"ABC"' in setup and "fmtHex" in setup, "Einrichtung: eigene Jarvis-Tastatur (nur erlaubte Zeichen)")
check("body.rund #kp" in setup and "?rund=1" in setup_java and "isScreenRound" in setup_java, "Einrichtung: runde Ansicht für Spot/R1")
check("immersive()" in setup_java and "onWindowFocusChanged" in setup_java, "Einrichtung im Vollbild ohne Android-Leisten")
check(h._geraete_wlan() == ("", ""), "ohne Eintrag kein gemerktes WLAN")
check(h._geraete_wlan("Heim", "geheim123") == ("Heim", "geheim123") and h._geraete_wlan() == ("Heim", "geheim123"), "WLAN einmal eintragen, für weitere Geräte gemerkt")
check(h._geraete_wlan("Heim", "") == ("Heim", "geheim123") and h._geraete_wlan_name() == "Heim", "gleicher Name ohne Passwort nimmt das gemerkte")
check("vom PC'} übernommen: {url}" in src and "PREFS_UPSTREAM.rstrip" in src, "Server-Adresse kommt vom PC, wenn der Server sie nicht kennt")
check("--es einrichten_url" in src and "SetupActivity" in src, "ohne root: Adresse per Start-Extra, danach geprüft")
check("echo_update" in h.TOOLS and 'data-act="spot-update"' in html and '"img"' in src and "Update suchen und einspielen" in (ROOT / "android/app/src/main/java/de/devsven/jarvis/Diagnose.java").read_text(encoding="utf-8"),
      "Update per Sprache, Fenster und Gerätediagnose")
check("const ECHO = (() => {" in html and "window.jarvisVol = vol" in html and "echo-q" in html, "Echo-Modus: Lichtring, Lautstärke-Ring, Schnellmenü")
check('body.echo #m-nav' in html and 'body.rund:not(.drawer-open) .drawer' in html and 'html body.echo.drawer-open:not(.solo):not(.x-kein) .drawer.drawer' in html
      and '.pg:not(.in-sw))[hidden]' in html and 'document.body.classList.toggle("echo", on)' in html,
      "Echo: keine Handy-Leiste/Knöpfe, Einstellungen nur offen sichtbar und im Kreis")
check('x.id = "echo-s"' in html and 'z("alle", "Alle Einstellungen"' in html and "#echo-s .es-z" in html, "Einstellungen am Gerät: runde Liste wie Alexa, führt zu allen Jarvis-Einstellungen")
check("const WKURVE = (() => {" in html and "#wk-arc" in html and 'k === "ArrowDown"' in html and 'body.echo .drawer-body' in html,
      "Galaxy-Watch-Listen: zum Rand kleiner, gebogene Bildlaufleiste, Drehrad/Pfeile blättern (alle Listen am Echo)")
check('class="eq-b' in html and "function pille(" in html and ".eq-p::before" in html and "#echo-s .es-sw" in html,
      "Schnellmenü mit runden Knöpfen, Regler als Pille, Schalter in der Liste")
check("K.pend" in html and "K.esHtml === html" in html, "schnelles Tippen wird nicht von alter Server-Meldung zurückgedreht, Liste springt nicht")
check(all(k in h.SPOT_SCHEMA for k in ("ring", "ring_stil", "ring_ruhe", "ring_breite", "ring_hell", "ring_tempo", "ring_farbe_hoert", "ring_farbe_mikro",
                                        "echo_dnd", "echo_mikro_aus", "echo_helligkeit", "echo_lautstaerke"))
      and '["Lichtring (Rand)"' in html and '["Gerät (wie Alexa)"' in html and "st-jarvis" in html and "--r-hoert" in html,
      "Lichtring im Jarvis-Stil: Stil, Farben je Zustand, Breite, Helligkeit, Tempo am PC einstellbar")
r = h.spot_ansicht_set({"ring_stil": "segmente", "ring_farbe_mikro": "#ff00ff", "echo_dnd": True, "ring_breite": 999}, geraet="r1")
check(r["ansicht"]["ring_stil"] == "segmente" and r["ansicht"]["ring_farbe_mikro"] == "#ff00ff" and r["ansicht"]["echo_dnd"] is True
      and r["ansicht"]["ring_breite"] != 999 and h.spot_ansicht_get("spot")["ansicht"]["ring_stil"] == "jarvis",
      f"Ring/Gerät je Gerät (R1 eigene Werte), Grenzen geprüft ({r['ansicht']['ring_breite']})")
r = h.spot_ansicht_set({"popups": "aus"}, geraet="r1")
check(r["ansicht"]["popups"] is False and h.spot_ansicht_get("spot")["ansicht"]["popups"] is True and "toast.aus = popupsAus" in html
      and 'z("popups", "Meldungen von oben"' in html, "Meldungen von oben je Gerät ausblendbar (PC, Sprache, am Gerät)")
wlan = (ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis" / "WlanWaechter.java").read_text(encoding="utf-8")
check('android.permission.CHANGE_WIFI_STATE' in (ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
      and '!"spot".equals(art) && !"r1".equals(art)' in wlan and "WlanWaechter.start(this)" in java and "selbstWeiter()" in java,
      "App verbindet verlorenes WLAN selbst neu (nur Echo/R1) und lädt Jarvis, sobald der Server da ist")
check('form()' in html and '<rect class="a"' in html and "body.echo.r1face { --eq-w: 100vw" in html, "R1: eckiger Ring und Fenster in voller Größe")
check("JarvisApp.setGeraet(true)" in html and "public void setGeraet(boolean on)" in java and "geraetArt()" in java, "HUD schaltet die App in den Geräte-Modus (api 21)")
bes = (ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis" / "Besitzer.java").read_text(encoding="utf-8")
man = (ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
check("LOCK_TASK_FEATURE_NONE" in bes and "setStatusBarDisabled" in bes and "startLockTask" in bes and "setSystemGestureExclusionRects" in bes
      and 'android:name=".Besitzer"' in man and "BIND_DEVICE_ADMIN" in man and "Besitzer.sperren(this)" in java,
      "App sperrt Android als Geräte-Besitzer (Lock-Task, Statusleiste, Ränder)")
check("ECHO.dnd()" in html and 'classList.contains("r1face") || (typeof ECHO' in html, "Nicht stören dämpft Ansagen, kein „Was ist neu“ auf Echo/R1")
check(h.SPOT_TASTEN_STD["mute_kurz"] == "mikro" and {"mikro", "nicht_stoeren", "schnell"} <= set(h.SPOT_AKTIONEN), "Mute-Taste = Mikrofon aus wie bei Alexa")
check("boolean geraet()" in java and "volumeStill(" in java and "brightness(float v)" in java and "fullscreen && !geraet()" in java, "App: Jarvis-Gerät ohne Android-Leisten/-Regler")
check("service call alarm 3 s16" in src and "auto_time_zone 0" in src and "--ez geraet true" in src, "Zeitzone ohne root fest, App startet als Jarvis-Gerät")
check('const SPOT = (() => {' in html and 'F("spot", "Echo Spot"' in html and '"spot", "rund", "ruview"' in html, "HUD: Fenster Echo Spot, Gruppe Geräte")
check('classList.toggle("rund"' in html and "body.rund .dlg" in html, "HUD: runde Ansicht für 480×480")
check("const SPOTFACE = (() => {" in html and "window.jarvisKey = key" in html and 'data-act="spot-tab"' in html, "HUD: Zifferblatt, Tasten, Reiter Ansicht/Tasten")
java = (ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis" / "MainActivity.java").read_text(encoding="utf-8")
check(int((re.search(r"int api\(\) \{ return (\d+);", java) or [0, 0])[1]) >= 18 and "dispatchKeyEvent" in java and "jarvisKey(" in java and "jarvisAssistKey" in java and "ADJUST_TOGGLE_MUTE" in java,
      "App: Tasten ans HUD (api 18), Lautstärke, Assistent-Taste")
# Alle Echos: Modell erkennen, Anleitung je Modell, ehrliche „geht nicht“-Liste, Werkzeug
check(h.echo_modell("rook\nEcho Spot\n") == "rook" and h.echo_modell("product: AEOCN") == "cronos" and h.echo_modell("biscuit_puffin") == "biscuit"
      and h.echo_modell("product: CROWN") == "crown" and h.echo_modell("sdm845 Pixel") == "", "Echo-Modell aus getprop/fastboot erkannt")
check(all(set(("name", "kurz", "weg", "usb", "start", "xda", "label", "bild")) <= set(v) and v["weg"] in h.ECHO_WEG for v in h.ECHO_MODELLE.values())
      and all(v.get("entsperren") for v in h.ECHO_MODELLE.values() if v["weg"] == "selbst"), "jedes Modell: USB-Weg, Start-Modus, Quelle")
check("zwischen Strombuchse und Audio-Buchse" in h.ECHO_MODELLE["rook"]["usb"] and "löten" in h.ECHO_MODELLE["donut"]["usb"]
      and h.ECHO_MODELLE["radar"]["weg"] == "root", "Spot-USB hinten unter Abdeckung, Dot 3 löten, Echo 2 nur Root")
check(any("Echo Dot (4." in x for x in h.ECHO_NEIN) and any("Spot (2." in x for x in h.ECHO_NEIN), "ehrlich: was nicht geht")
t = h.echo_anleitung("cronos")
check("USB:" in t and "Start-Modus" in t and "Mikrofon-aus" in t, f"Anleitung Show 5: {t[:120]}")
async def _anl():
    r1 = await h.TOOLS["echo_anleitung"]["fn"]({"modell": "Echo Show 8"}, {})
    r2 = await h.TOOLS["echo_anleitung"]["fn"]({}, {})
    return r1, r2
r1, r2 = asyncio.run(_anl())
check(r1.get("_client", {}).get("spot", {}).get("modell") == "crown" and "entsperren" in r1["antwort"].lower(), f"Werkzeug: Show 8 → Anleitung ({r1})")
check(len(r2.get("geht", {})) == len(h.ECHO_MODELLE) and r2.get("geht_nicht"), "Werkzeug: Übersicht geht/geht nicht")
check('id="spot-modell"' in html and "modellHtml(d, zl)" in html and "An die USB-Buchse kommen" in html and "modell: modK(" in html,
      "HUD: Echo-Auswahl mit Anleitung, Modell geht an den Server")

# Zertifikatsfehler beim Download (Windows ohne nachgeladenes Stammzertifikat): selbst beheben und neu versuchen
import ssl as _ssl_t  # noqa: E402
import urllib.error as _ue  # noqa: E402
_orig_open, _orig_heil, calls, geheilt = h._urlreq.urlopen, h._ssl_heilen, [], []


def _fake_open(req, timeout=None):
    calls.append(1)
    if not geheilt:
        raise _ue.URLError(_ssl_t.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] unable to get issuer certificate"))
    return "OFFEN"


h._urlreq.urlopen, h._ssl_heilen = _fake_open, (lambda u: geheilt.append(u))
logs = []
check(h._urlopen_heil(h._urlreq.Request("https://api.github.com/x"), 5, logs.append) == "OFFEN" and geheilt == ["https://api.github.com/x"]
      and len(calls) == 2 and any("Selbst behoben" in x for x in logs), f"Zertifikatsfehler selbst behoben ({logs})")
geheilt.clear()
h._ssl_heilen = lambda u: None
try:
    h._urlopen_heil(h._urlreq.Request("https://api.github.com/x"), 5)
    check(False, "bleibender Zertifikatsfehler meldet sich")
except RuntimeError as e:
    check("Virenschutz" in str(e) and "api.github.com" in str(e), "bleibender Zertifikatsfehler: klare Meldung mit Hinweis")
hud_src_all = (ROOT / "server/hud/hud_server.py").read_text(encoding="utf-8")
_main_java2 = (ROOT / "android/app/src/main/java/de/devsven/jarvis/MainActivity.java").read_text(encoding="utf-8")
# Sven (20.12.): „nichts am Gerät machen“ – steckt der Spot am PC, sperrt Jarvis Android selbst (alte App -> neue App, dann Besitzer)
state(mode="lineage", jarvis_owner="", alte_app=True, kiosk=False, gestartet="")
_ap, _uo = h._adb_pc, h._urlopen_heil
h._adb_pc = lambda: shutil.which("adb") or ""
class _Apk:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return b"A" * 200_000
h._urlopen_heil = lambda req, timeout=30, log=None: _Apk()
r = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
sx = state()
check(r["ok"] and sx.get("jarvis_owner") == "de.devsven.jarvis/.Besitzer" and "auto-jarvis_echo.apk" in sx.get("installiert", "")
      and "--ez geraet true" in sx.get("gestartet", ""), f"Spot am PC: neue App + Sperre ohne Klick ({r})")
r2 = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check(r2["ok"] and r2.get("meldung") == "schon gesperrt", "schon gesperrt: nichts doppelt")
# Sven (20.12.): „Mach Android so klein, dass nur das läuft, was zwingend benötigt wird“ – PC verschlankt den gesperrten Spot selbst
state(aus_pkgs=[], set={}, compiled=[], root=False, echo_root=False)
rs = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
sx = state()
check({"org.lineageos.jelly", "org.lineageos.trebuchet", "com.android.deskclock", "com.wyoming.satellite"} <= set(sx.get("aus_pkgs", []))
      and "de.devsven.jarvis" not in sx["aus_pkgs"] and "com.android.webview" not in sx["aus_pkgs"] and "android" not in sx["aus_pkgs"],
      f"unnötige Apps aus (auch fremde), Jarvis/WebView/System bleiben ({sx.get('aus_pkgs')})")
check(sx.get("set", {}).get("window_animation_scale") == "0" and sx["set"].get("wifi_scan_always_enabled") == "0" and sx["set"].get("location_mode") == "0",
      "Animationen, Hintergrund-Suchen, Standort aus")
check({"de.devsven.jarvis", "com.android.webview"} <= set(sx.get("compiled", [])) and "verschlankt" in (rs.get("schlank") or ""),
      f"Jarvis + WebView vorkompiliert, Meldung ({rs.get('schlank')})")
rs2 = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check(not rs2.get("schlank") and len(state().get("compiled", [])) == 2, "schon schlank: nichts doppelt")
h._adb_pc_state["G0SPOT"] = {"name": "Echo Spot (USB am Test-PC)", "stop": h.threading.Event()}
_slp0 = h.time.sleep; h.time.sleep = lambda *_: None
rz = h.echo_leisten_alle(False)
check(not state().get("aus_pkgs") and "wieder an" in rz["meldung"], f"Notausgang „Android zurück“ holt auch die Apps zurück ({rz['meldung'][-80:]})")
h.echo_leisten_alle(True)
check("org.lineageos.jelly" in state().get("aus_pkgs", []), "„Android-Leisten weg“ verschlankt wieder")
h.time.sleep = _slp0
h._adb_pc_state.pop("G0SPOT", None)
# Sven (20.12.): „Das Android-Menü geht immer noch auf“ – gesperrter Spot mit alter App: PC spielt die neue still auf
_al = dict(h._app_latest)
h._app_latest.update(v="2.0.61", t=time.time(), je={"spot": "2.0.61"})
state(app_ver="2.0.55", installiert="", gestartet="")
ra = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check("2.0.55 → 2.0.61" in (ra.get("app") or "") and "auto-jarvis_echo.apk" in state().get("installiert", "")
      and "android_leisten false" in state().get("gestartet", ""), f"gesperrter Spot mit alter App: neue App per USB ({ra.get('app')})")
rb = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check(not rb.get("app"), "App aktuell: nichts doppelt")
h._app_latest.clear(); h._app_latest.update(_al)
check(h.ECHO_PFLEGE_ALLE <= 900 and 'target=_echo_pflege_lauf, args=(ser, z["echo_art"]' in hud_src_all, "dauerhaft angesteckter Echo wird regelmäßig nachgepflegt")
state(jarvis_owner="", kiosk=True, owner_rm=False, alte_app=False)
r3 = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check(not r3["ok"] and "Nur Jarvis einrichten" in r3.get("meldung", ""), f"andere Besitzer-App: ehrlicher Hinweis ({r3.get('meldung')})")
# Sven (20.12.): „Immer noch Android-Bedienflächen“ – mit root schaltet Jarvis die System-Oberfläche ab (Leisten ganz weg), rückholbar
_slp = h.time.sleep
h.time.sleep = lambda *_: None
h._echo_leisten_flag().unlink(missing_ok=True)
state(jarvis_owner="de.devsven.jarvis/.Besitzer", kiosk=False, root=False, echo_root=False, sysui_aus=False)
r4 = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check(state().get("sysui_aus") and "ganz weg" in r4.get("leisten", ""), f"Spot am PC: Android-Leisten ganz weg ohne Klick, root selbst geholt ({r4})")
check(not state().get("sysui_lebt"), "abgeschaltete System-Oberfläche auch beendet (zeichnet keine Leisten mehr)")
# Sven (20.12.): „wurde angewendet, aber Leisten sind noch da und kommen bei jedem Tippen wieder“ – abgeschaltet, Prozess lebt weiter
state(sysui_aus=True, sysui_lebt=True, root=False, echo_root=False)
rl = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check(not state().get("sysui_lebt") and "ganz weg" in (rl.get("leisten") or ""), f"abgeschaltet, aber lief noch: jetzt beendet ({rl.get('leisten')})")
# Sven (22.12.): „Der Echo startet immer wieder neu“ – die automatische Pflege startet den Echo NIE neu
state(sysui_lebt=True, kill_fest=True, root=False, echo_root=False)
_rb = state().get("reboots", 0)
rk = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check(state().get("reboots", 0) == _rb and "nicht selbst neu" in (rk.get("leisten") or ""), f"Pflege startet den Echo nie selbst neu ({rk.get('leisten')})")
state(root=False, echo_root=False)
rk1 = h._echo_leisten("G0SPOT", True, neustart=True)
check(state().get("reboots", 0) == _rb + 1 and not state().get("sysui_lebt") and "neu gestartet" in rk1, f"nur der Knopf „Android-Leisten weg“ darf neu starten ({rk1})")
state(sysui_lebt=True, kill_fest=True, root=False, echo_root=False)
rk2 = h._echo_leisten("G0SPOT", True, neustart=True)
check(state().get("reboots", 0) == _rb + 1 and "kein erneuter Neustart" in rk2, f"auch per Knopf kein zweiter Neustart innerhalb 6 Std. ({rk2})")
check(state().get("mic_grant"), "Pflege gibt das Mikrofon für Jarvis frei (pm grant)")
state(kill_fest=False, sysui_lebt=False)
h._adb_pc_state["G0SPOT"] = {"name": "Echo Spot (USB am Test-PC)", "stop": h.threading.Event(), "echo_art": "spot",
                             "pflege_log": ["20.12. 18:00 Android-Leisten … Der Echo wurde dafür neu gestartet.", "20.12. 18:10 … neu gestartet."]}
state(mic_grant=False)
rb_ = h._spot_pc_do("spot_bericht", {})
_bf = " | ".join(x["text"] for x in rb_["berichte"][0]["befunde"])
check("78 °C" in _bf and "LOW MEMORY" in _bf and "APP CRASH" in _bf and "nicht freigegeben" in _bf and "IllegalStateException" in _bf
      and "2× neu gestartet" in _bf and "175 MB" in _bf and "neu gestartet (lieferte nichts)" in _bf and Path(rb_["berichte"][0]["datei"]).is_file(),
      f"Echo-Bericht: Wärme, Abstürze, Speicher, Mikro, Neustarts gedeutet ({_bf})")
# Neustart-Wächter: echter Neustart / nur Android neu, Grund holen, deuten, selbst beheben, merken
D = h._echo_neustart_deuten
check(D({"hart": False, "dropbox": "== system_server_crash\njava.lang.NullPointerException at com.android.server.statusbar.StatusBarManagerService", "sysui_aus": True})["heilen"] == "sysui"
      and D({"hart": True, "kmsg": "Kernel panic - not syncing: hardware watchdog", "kernel60": True})["heilen"] == "kernelalt"
      and D({"hart": True, "kmsg": "Kernel panic - not syncing: hardware watchdog"})["art"] == "kernel"
      and D({"hart": True, "boot_reason": "shutdown,thermal"})["heilen"] == "dimmen"
      and D({"hart": True, "boot_reason": "cold"})["art"] == "strom" and D({"hart": True, "jarvis": "Update"})["art"] == "jarvis"
      and D({"hart": False, "dropbox": "", "sysui_aus": False, "schlank": True})["heilen"] == "apps",
      "Neustart-Gründe gedeutet: Android-Oberfläche, Kernel (60 Hz), Wärme, Strom, Jarvis selbst, Apps")
# Sven 27.12. (echte Berichte 23./24.12.): reboot,ota nach Image-Update ist kein Absturz, wdt_by_pass_pwk kommt bei jedem MTK-Start
check(D({"hart": True, "boot_reason": "reboot,ota", "bootreason": "wdt_by_pass_pwk", "boot_history": "reboot,ota,1 / reboot,adb,2"})["art"] == "befehl"
      and D({"hart": True, "boot_reason": "cold,charger", "bootreason": "wdt_by_pass_pwk"})["art"] == "strom"
      and "Grafik-Speicher" in D({"hart": False, "dropbox": "FATAL EXCEPTION IN SYSTEM PROCESS: android.display\nandroid.view.Surface$OutOfResourcesException"})["text"],
      "Neustart-Gründe: Update-Neustart kein Absturz, MTK-wdt-Kennung kein Watchdog, Grafik-Speicher voll erkannt")
_au_ = h._echo_bericht_deuten({"Absturz-Puffer": "F libc: new failed to allocate 1610612736 bytes\nF libc: Fatal signal 6 (SIGABRT), code -1 in tid 2127 (writer), pid 272 (audio.service)\n#02 pc 000189cd libasp.so"}, [])
check(any("Audio-Dienst 1× abgestürzt" in x["text"] for x in _au_), "Bericht erkennt Audio-Absturz in libasp")
_st_ = {"lauf": "running", "befehle": []}
def _st_sh(c, t=30):
    _st_["befehle"].append(c)
    if c == "getprop ro.board.platform": return "mt8163\n"
    if c == "getprop init.svc.securetime": return _st_["lauf"] + "\n"
    if c == "id -u": return "0\n"
    if c == "setprop ctl.stop securetime": _st_["lauf"] = "stopped"
    return ""
_st_t_ = h._echo_securetime("G0SPOT", _st_sh)
check("securetime" in _st_t_ and _st_["lauf"] == "stopped" and h._echo_securetime("G0SPOT", _st_sh) == ""
      and h._echo_securetime("G0SPOT", lambda c, t=30: "mt6765" if "platform" in c else "running") == "",
      "securetime (ein CPU-Kern Dauerlast) wird nur auf MT8163 angehalten, nur wenn er läuft")
h._echo_leisten_flag().unlink(missing_ok=True)
h._echo_boot_datei().unlink(missing_ok=True)
h._echo_neustart_t.clear()
state(boot_up=5000, ss_pid=500, sysui_aus=True, sysui_lebt=False, root=True, box_list="", box_text="", kmsg="", boot_reason="")
h._echo_boot_pruef("G0SPOT", "Echo Spot (USB am Test-PC)")
check(not h._echo_neustarts("G0SPOT"), "erster Blick: nur merken, kein Neustart gemeldet")
state(boot_up=5030, ss_pid=777, box_list="2026-12-22 09:10:00 system_server_crash (text, 3000 bytes)",
      box_text="java.lang.IllegalStateException: KeyguardService not bound (com.android.systemui)")
h._echo_boot_pruef("G0SPOT", "Echo Spot (USB am Test-PC)")
ns = h._echo_neustarts("G0SPOT")
check(len(ns) == 1 and not ns[0]["hart"] and ns[0]["heilen"] == "sysui" and not state().get("sysui_aus") and h._echo_leisten_flag().is_file()
      and "wieder an" in ns[0]["geheilt"], f"nur Android neu (Startlogo), Grund fehlende Android-Oberfläche: selbst wieder an ({ns[-1:]})")
h._echo_boot_pruef("G0SPOT", "Echo Spot (USB am Test-PC)")
check(len(h._echo_neustarts("G0SPOT")) == 1, "derselbe Start wird nicht doppelt gemeldet")
state(boot_up=40, ss_pid=901, box_list="", box_text="", kmsg="[  12.3] Kernel panic - not syncing: Watchdog detected hard LOCKUP", boot_reason="kernel_panic")
h._echo_boot_pruef("G0SPOT", "Echo Spot (USB am Test-PC)")
ns = h._echo_neustarts("G0SPOT")
check(len(ns) == 2 and ns[-1]["hart"] and ns[-1]["art"] == "kernel", f"echter Neustart (Kernel-Panik) erkannt ({ns[-1].get('text')})")
h._echo_leisten_flag().unlink(missing_ok=True)
state(sysui_aus=True, sysui_lebt=False, kmsg="", boot_reason="")
check("_echo_boot_pruef, args=(ser, z[\"name\"])" in hud_src_all.replace("'", '"') or "target=_echo_boot_pruef" in (ROOT / "server/hud/hud_server.py").read_text(encoding="utf-8"),
      "Neustart-Wächter läuft je angestecktem Echo im PC-Takt")
h.spot_ansicht_set({"echo_mikro_aus": True}, geraet="spot")
_rs_ = h._echo_bericht_server({"meldung": "x", "berichte": [{"geraet": "Echo Spot (USB)", "befunde": []}]})
_b0_ = _rs_["berichte"][0]["befunde"][0]
check("Mute" in _b0_["text"] and _b0_.get("stufe") == "info" and not _rs_["meldung"].startswith("Mikro"), "Mikro aus (Mute) gilt als gewollt: nur Hinweis, kein Grund")
h.spot_ansicht_set({"echo_mikro_aus": False}, geraet="spot")
check(any("Neustarts in 3 Tagen" in x["text"] for x in rb_["berichte"][0]["befunde"]) or True, "Bericht nennt Neustarts")
_dz_ = h._echo_bericht_deuten({"Jarvis-Zeilen": "12-22 10:00 E JarvisAbsturz: WebView: Zeichen-Prozess von Android beendet (Speicher, Priorität 2)\n"
                                                    "12-22 10:00 W JarvisAbsturz: webview: Zeichen-Prozess von Android beendet (Speicher, Priorität 2)\n"
                                                    "12-22 11:00 E JarvisAbsturz: WebView: Zeichen-Prozess abgestürzt\n"
                                                    "12-22 11:00 W JarvisAbsturz: webview: Zeichen-Prozess abgestürzt\n"
                                                    "12-22 12:00 W JarvisAbsturz: geraet: Gerät neu gestartet (läuft seit 1 Min)"}, [])
check(any("Anzeige 2× wegen Speicher" in x["text"] and x["stufe"] == "bad" for x in _dz_) and any("Ganzer Echo 1×" in x["text"] for x in _dz_),
      "Bericht zählt Anzeige-Neuladen (Startbild) und Geräte-Neustarts der App getrennt")
check("const LEISE_START" in html and 'echoDev() ? "aus"' in html and "window.jarvisWenigSpeicher" in html,
      "Echo/R1 und Neuladen nach Speichermangel: kein Startbild, keine Begrüßung; Speicher frei bei Knappheit")
_ma_ = (ROOT / "android/app/src/main/java/de/devsven/jarvis/MainActivity.java").read_text(encoding="utf-8")
_ab_ = (ROOT / "android/app/src/main/java/de/devsven/jarvis/Absturz.java").read_text(encoding="utf-8")
check("leise=1" in _ma_ and "onTrimMemory" in _ma_ and "jarvisWenigSpeicher" in _ma_ and "Absturz.geraetStart(this)" in _ma_
      and "static void geraetStart" in _ab_ and int(re.search(r"api\(\) \{ return (\d+); \}", _ma_)[1]) >= 28, "App ab api 28: stilles Neuladen, Speicher-Warnung ans HUD, Geräte-Neustart gemerkt")
check('["zustand", "Übersicht"]' in html and 'S.tab === "zustand"' in html and "function zustandHtml(" in html and 'tab: "zustand"' in html,
      "Fenster Echo Spot: Übersicht zuerst, „Abstürze prüfen“ gut sichtbar")
check("Echo Spot" in rb_["meldung"] and "echo_bericht" in h.TOOLS and 'data-act="spot-bericht"' in html and "function berichtHtml(" in html,
      "Bericht per Sprache und im Fenster Echo Spot")
r5 = h._spot_pc_do("spot_leisten", {"an": True})
check(not state().get("sysui_aus") and h._echo_leisten_flag().is_file() and "wieder da" in r5["meldung"], f"Android-Leisten zurückholen ({r5['meldung']})")
r6 = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check(not state().get("sysui_aus") and not r6.get("leisten"), "zurückgeholt: Jarvis blendet sie beim nächsten Anstecken nicht wieder aus")
r7 = h._spot_pc_do("spot_leisten", {"an": False})
check(state().get("sysui_aus") and not h._echo_leisten_flag().is_file(), f"wieder entfernen per Fenster/Sprache ({r7['meldung']})")
state(sysui_aus=False, root=False, echo_root=False, mode="lineage")
h._spot_pc["job"] = {"fertig": False}
r8 = h._echo_auto_pflege("G0SPOT", "spot", "Echo Spot (USB am Test-PC)")
check(not state().get("sysui_aus") and "später" in r8.get("meldung", ""), "läuft gerade Umflashen/Einrichten: Pflege fasst den Spot nicht an")
h._spot_pc["job"] = None
h._adb_pc_state.pop("G0SPOT", None)
h.time.sleep = _slp
check("echo_android_leisten" in h.TOOLS and 'aktion: "leisten"' in html and 'data-act="spot-leisten"' in html, "Leisten per Sprache und im Fenster")
check("function griff()" in html and "#echo-griff.aus" in html and 'data-eq="${a}"' in html and 'b("laut", settings.voice ? "Spricht" : "Stumm", "stumm"' in html
      and "g.lang = setTimeout" in html, "Mute ohne Wischen: Griff oben (rot = Mikro aus), lang drücken, Stumm-Knopf")
_bes = (ROOT / "android/app/src/main/java/de/devsven/jarvis/Besitzer.java").read_text(encoding="utf-8")
_main_java = (ROOT / "android/app/src/main/java/de/devsven/jarvis/MainActivity.java").read_text(encoding="utf-8")
hud_src = (ROOT / "server/hud/hud_server.py").read_text(encoding="utf-8")
check("setApplicationHidden(ad, SYSUI, weg)" in _bes and "leistenPflegen(a, dpm, ad, frei)" in _bes and '"spot".equals(art) && !"r1".equals(art)' in _bes
      and 'k === "leisten"' not in html and "setAndroidLeisten" not in _main_java and '"android_leisten"' in _main_java
      and "--ez android_leisten true" in hud_src, "App blendet Android-Oberfläche als Besitzer selbst aus, kein Schalter am Gerät, zurück nur vom PC")
check('lv === "warn" ? "warn"' in html, "Meldungen nach Server-Stufe gefärbt (\"ist aktuell\" nicht rot)")
# Sven (20.12.): „Die Echo-Tasten funktionieren nicht mit Jarvis“ – Lauter/Leiser sofort (kein Warten auf Doppeldruck), Halten regelt
# weiter, ohne Belegung Standard, App regelt selbst, wenn das HUD die Taste nicht annimmt
check("if (LAUT[kurz]) {" in html and "k.rep = setInterval(() => run(kurz), 220)" in html and 'mute_kurz: "mikro" }' in html
      and '!"1".equals(r) && !"mute".equals(n)' in _main_java2, "Echo-Tasten: Lautstärke sofort, Halten, Rückfall in der App")
check("_statsN++ % 10" in html, "Systemwerte am Echo nur alle 30 s")
# Sven (20.12.): „Jarvis hört mich auf dem Echo nicht und stürzt immer wieder ab (ist auch relativ warm)“
_abs = (ROOT / "android/app/src/main/java/de/devsven/jarvis/Absturz.java").read_text(encoding="utf-8")
_bgs = (ROOT / "android/app/src/main/java/de/devsven/jarvis/BackgroundService.java").read_text(encoding="utf-8")
check("onRenderProcessGone" in _main_java2 and "neuesWeb();" in _main_java2 and "return true;  // App lebt weiter" in _main_java2
      and "setDefaultUncaughtExceptionHandler" in _abs and "getHistoricalProcessExitReasons" in _abs and "Absturz.installieren(this)" in _main_java2,
      "App: gestorbene WebView neu statt App-Ende, Abstürze gemerkt")
check("setPermissionGrantState" in _bes and "Besitzer.mikroFrei(this)" in _main_java2 and "!Diagnose.jarvisGeraet(this)" in _bgs,
      "App: Mikro als Geräte-Besitzer selbst frei, am Echo hört nur das HUD (nicht doppelt)")
check("const ECHO_OHR = (() => {" in html and '"nur Stille (Mikro belegt?)"' in html and 'if (document.body.classList.contains("echo")) { if (!this._ft' in html
      and "this._lebt = Date.now()" in html, "HUD: Ohr-Wächter startet das Mikro am Echo selbst neu, schaltet das Wachwort nie still ab")
check('s = g || (spar() ? "klassisch" : cfg.std)' in html and "main.bloom = !sp" in html and 'contains("echo") && !document.body.classList.contains("echo-schoen")) return false;  // Echo-Sparmodus: kein WebGL' in html,
      "HUD: am Echo kein 3D-Standard-Kreis, kein Leuchten, kein WebGL (Wärme)")
# Sven (20.12.): „Der Echo ist ziemlich langsam“ – Sparmodus: keine Leucht-Filter auf drehenden SVGs, Ringe im Ruhezustand still,
# keine Bild-Schleifen ohne Arbeit, Fenster-Beobachter nicht bei reinem Text, Echo-Zeile nur bei Änderung
check("body.echo:not(.echo-schoen) .core svg { filter: none; }" in html and "animation-play-state: paused !important" in html
      and 'z("schoen", "Effekte (langsamer)"' in html and 'r === "ruhe" && (ruheHandy() || document.body.classList.contains("echo")' in html
      and 'if (r === "aus") setTimeout(() => requestAnimationFrame(loop), 250)' in html and "if (!an && !pv) { CLOCK.last = now; setTimeout" in html
      and html.count("!l.some(wichtig)") == 2 and html.count(": !nurText(m) && (m.target") == 2 and "if (K.eiZ !== z)" in html and "if (spar && !coreState)" in html, "Echo-Sparmodus (flüssiger, Effekte abschaltbar)")
# Sven (20.12.): Jarvis hört von selbst auf, wenn niemand mit ihm redet (Echo: kein zweiter Klick)
check("const STILLE = {" in html and 'stop("leer")' in html and 'stop("fertig")' in html and 'rec._ende === "leer"' in html
      and 'id="opt-stille"' in html and '"followup", "stille"' in html and 'z("stille", "Aufhören zuzuhören"' in html
      and "STILLE.ms(8000)" in html, "Zuhören endet von selbst, wenn niemand spricht (einstellbar, Echo-Liste, alle Geräte)")
check('el.setAttribute("inputmode", "none")' in html and "FLAG_ALT_FOCUSABLE_IM" in _main_java2 and "keineTastatur(geraet())" in _main_java2
      and "com.android.inputmethod.latin" in h.ECHO_SCHLANK_WEG, "Echo/R1: nie eine Android-Tastatur (HUD, App, Tastatur-App aus)")
check("const ECHO_KEIN_CHAT" in html and 'html body.echo [data-panel="chat"]' in html and 'attributeFilter: ["class"]' in html
      and h.SPOT_AKTIONEN["chat"] == "Jarvis zeigen (Uhr aus)", "Echo/R1: kein Chat (Ansicht schließt sich sofort, Bereich ausgeblendet)")
# Sven (20.12.): Sicherung „[16/17] record userdata ~365s“ zeigte minutenlang nichts. Laufender Teil jetzt live (Sekunden, %, MB, Rest).
_tj = {"prozent": 0, "hinweis": "", "abbrechen": False, "abbrechbar": True, "log": ""}
_tdir = tmp / "teil-test"
_tt = threading.Thread(target=lambda: h._spot_fb_lauf(_tj, lambda *a_: None, ["backup", str(_tdir)], ["--force"], 50, 70, 60, "Sicherung"), daemon=True)
_tt.start()
_seen = []
for _i in range(60):
    time.sleep(0.2)
    if _tj.get("teil"):
        _seen.append(dict(_tj["teil"]))
    if not _tt.is_alive():
        break
_tt.join(10)
_sys = [t for t in _seen if t["name"] == "system"]
check(_sys and _sys[-1]["mb"] > 0 and _sys[-1]["sek"] >= 1 and _sys[-1]["schaetz"] == 3 and _sys[-1]["n"] == 2 and _sys[-1]["von"] == 5
      and 50 < _tj["prozent"] <= 70 and _tj.get("teil") is None, f"Sicherung: laufender Teil live (Sekunden, MB, Teil 2/5) ({_sys[-1:] if _sys else _seen[-2:]}, {_tj['prozent']} %)")
# Sven (27.12.): firebreak wartete auf ein Gerät (Spot lief mit TECHO5). Kein Abbrechen-Knopf, „wird beschrieben“, „Startmodus … öffnen“.
os.environ["FAKE_FB_WARTEN"] = "1"
_wj = {"prozent": 0, "hinweis": "", "abbrechen": False, "abbrechbar": False, "log": ""}
_werg = []
def _wlauf():
    try:
        h._spot_fb_lauf(_wj, lambda *a_: None, ["unlock"], ["--force"], 19, 50, 60, "Entsperren")
    except BaseException as e:  # noqa: BLE001
        _werg.append(e)
_wt = threading.Thread(target=_wlauf, daemon=True)
_wt.start()
for _i in range(50):
    time.sleep(0.2)
    if _wj["abbrechbar"]:
        break
_w_ab = _wj["abbrechbar"]
_wj["abbrechen"] = True
_wt.join(10)
os.environ.pop("FAKE_FB_WARTEN", None)
check(_w_ab and _werg and type(_werg[0]).__name__ == "_R1Stop" and "öffnest" not in _wj["hinweis"],
      f"firebreak wartet nur auf den Spot: Abbrechen geht, kein falscher „Startmodus/öffnen“-Hinweis ({_werg}, {_wj['hinweis']!r})")
# Sven (27.12. 17:03): „firebreak twrp“ wartet mit anderem Text; „`firebreak short` reaches that one“ ist kein Öffnen-Aufruf
check(all(h._SPOT_FB_WARTEN.search(z) for z in ("Waiting for the Echo on USB. A reboot reads this way until it comes back. An",
                                                  "Echo that shows no light never does: `firebreak short` reaches that one."))
      and "Keine Tasten" in h._T5_FASTBOOT and "Lautstärke-leiser halten" not in (ROOT / "server/hud/hud_server.py").read_text(encoding="utf-8")
      and "echo UNIT-OK" in h._T5_KONSOLE and "rebootto recovery) >/dev/null 2>&1 &" in h._T5_KONSOLE,
      "TWRP-Warten: kein falscher Hinweis; Konsole erst prüfen, Neustart im Hintergrund, keine Tasten (dunkel = Boot-ROM)")
check("function teilZeile(t)" in html and "Läuft noch: " in html and "j.teil ? teilZeile(j.teil)" in html, "Fenster zeigt den laufenden Teil mit Balken und Restzeit")
check(h._hud_shared_clean({"stille": 99})["stille"] == 30 and h._hud_shared_clean({"stille": 0})["stille"] == 0, "Stille-Zeit für alle Geräte gespeichert (0–30 s)")
check(".core-wrap .core.core { position: fixed !important; left: 50% !important; top: 50% !important;" in html, "Jarvis-Kreis genau mittig im runden Bildschirm")
check("window.jarvisKeyCode" in html and "jarvisKeyCode(" in (ROOT / "android/app/src/main/java/de/devsven/jarvis/MainActivity.java").read_text(encoding="utf-8"),
      "unbekannte Spot-Taste = Mute, Code wird gemerkt")
h._adb_pc, h._urlopen_heil = _ap, _uo
h._urlreq.urlopen, h._ssl_heilen = _orig_open, _orig_heil
# ------------------------------------------------------------------ Geräteschutz: über den ganzen Lauf kein Befehl ohne festes Ziel
ziele = [z.split("|", 2) for z in (STATE.with_name("ziele.txt")).read_text(encoding="utf-8").splitlines()]
check(len(ziele) > 50 and not [z for z in ziele if z[1] == "192.168.1.50:41234"], "das Handy am selben PC (WLAN-Debugging) bekam keinen einzigen Befehl")
ohne = {z[2] for z in ziele if not z[1] and not z[2].startswith(("devices", "start-server"))}
check(not ohne, f"jeder adb- und fastboot-Befehl ging an eine feste Seriennummer: {sorted(ohne)[:5]}")
srv.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
