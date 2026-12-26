"""Kein fremdes Gerät als R1 oder Echo (26.12.2026: der R1-Auftrag schickte Svens Handy immer wieder in den Bootloader).
Echte Funktionen aus hud_server.py, adb/fastboot sind nachgebaut. Start: python3 tests/r1_handy_test.py"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
tmp = Path(tempfile.mkdtemp())
os.environ.update(JARVIS_HUD_DATA=str(tmp / "d"), JARVIS_R1_DIR=str(tmp / "r1"), JARVIS_SPOT_DIR=str(tmp / "spot"), HOME=str(tmp), HF_HUB_OFFLINE="1")
os.environ.pop("ANDROID_SERIAL", None)
sys.path.insert(0, str(ROOT / "server" / "hud"))
os.chdir(ROOT / "server" / "hud")
import hud_server as h  # noqa: E402

fehler = 0


def check(ok, text):
    global fehler
    print(("ok   " if ok else "FEHLER ") + text)
    fehler += not ok


HANDY = {"ro.product.device": "m3q", "ro.build.fingerprint": "samsung/m3qxeea/m3q:17/CP2A.260605.016/S948BXXS7BZL3:user/release-keys",
         "ro.product.model": "SM-S948B", "ro.product.manufacturer": "samsung"}
R1 = {"ro.product.device": "r1", "ro.build.fingerprint": "rabbit/r1/r1:13/TP1A.220624.014/1:user/release-keys", "ro.product.model": "r1"}
GSI = {"ro.product.device": "gsi_arm64", "ro.build.fingerprint": "Android/gsi_arm64/generic:13/TQ3A.230805.001/1:userdebug/test-keys"}
SPOT = {"ro.product.device": "rook", "ro.product.model": "AEORK", "ro.product.manufacturer": "Amazon"}
geraete, befehle, fb = {}, [], []


def run(cmd, timeout=30.0, cwd=None, env=None):
    a = list(cmd[1:])
    befehle.append(" ".join([cmd[0], *a]))
    if cmd[0] == "fastboot":
        return 0, "".join(f"{x}\tfastboot\n" for x in fb) if a == ["devices"] else ""
    if a == ["devices"]:
        return 0, "List of devices attached\n" + "".join(f"{s}\t{p.get('_z', 'device')}\n" for s, p in geraete.items())
    s = a[1] if a[0] == "-s" else os.environ.get("ANDROID_SERIAL", "")
    if "shell" in a:
        return 0, "\n".join(geraete[s].get(t.strip().removeprefix("getprop "), "") for t in a[-1].split(";")) + "\n"
    return 0, ""


h._r1_run, h._r1_tool = run, lambda n: n
h._r1_preloader_port, h._r1_preloader_usb = lambda: "", lambda: None
zeit = [1000.0]


class Uhr:  # lässt die 30 Minuten des Auftrags sofort vergehen
    def __getattr__(self, n):
        return getattr(__import__("time"), n)

    time = staticmethod(lambda: zeit[0])

    @staticmethod
    def sleep(s):
        zeit[0] += s


h.time = Uhr()


def stecken(**kw):
    geraete.clear()
    geraete.update(kw.pop("roh", {}), **kw)
    befehle.clear()
    os.environ.pop("ANDROID_SERIAL", None)


def neustarts():
    return [b for b in befehle if "reboot" in b]


def fastboot_weg(wait):
    try:
        h._r1_dev_fastboot({"abbrechbar": True}, lambda *x: None, wait=wait)
    except RuntimeError as exc:
        return str(exc)
    return ""


for name, ser in (("über WLAN", "192.168.178.50:41235"), ("über WLAN (gekoppelt)", "adb-R5C-ab12._adb-tls-connect._tcp"), ("am Kabel", "R5CX")):
    stecken(roh={ser: HANDY})
    check(h._r1_state()["zustand"] == "keins" and h._r1_state(quick=True)["zustand"] == "keins", f"Handy {name} ist kein R1")
    check(h._spot_state()["zustand"] == "keins", f"Handy {name} ist kein Echo")
    fastboot_weg(1800)
    check(len([b for b in befehle if b == "adb devices"]) > 100 and not neustarts(), f"Handy {name}: 30 Minuten Auftrag, kein Neustart-Befehl {neustarts()[:2]}")

stecken(R1A=R1)
check(h._r1_state().get("geraet") == "R1A", "echter R1 am Kabel wird erkannt")
fastboot_weg(10)
check(neustarts() == ["adb -s R1A reboot bootloader"], f"echter R1 geht in den Bootloader: {neustarts()}")
stecken(R5CX=HANDY, R1A=R1)
fastboot_weg(10)
check(neustarts() == ["adb -s R1A reboot bootloader"], f"Handy und R1 am Kabel: nur der R1 bekommt den Befehl: {neustarts()}")
stecken(roh={"192.168.178.60:5555": R1})
fastboot_weg(100)
check(not neustarts(), "auch ein R1 über WLAN bekommt keinen Befehl")

stecken()
h._r1_bekannt.clear()
fb.append("PIXEL1")
check("nicht eindeutig" in fastboot_weg(10) and not neustarts(), "fremdes Gerät im Fastboot-Modus wird abgelehnt")
fb.clear()

stecken(G1=GSI)
check(h._r1_state()["zustand"] == "keins", "Android ohne R1-Namen gilt nicht als R1")
h._r1_bekannt.add("G1")
check(h._r1_state().get("geraet") == "G1", "dasselbe Gerät nach dem Umflashen durch Jarvis wird wiedergefunden")
h._r1_bekannt.clear()

stecken(S1=SPOT)
check(h._r1_state()["zustand"] == "keins" and h._r1_state(echo=True).get("geraet") == "S1", "Echo: kein R1, aber für die Spot-Einrichtung erkannt")
check(h._spot_state().get("modell") == "rook", "Echo wird als Spot erkannt")
check("Echo" in fastboot_weg(10) and not neustarts(), "Echo am Kabel: Umflashen als R1 wird abgelehnt")

for t, soll in (("OnePlus/x/y:14/UP1A.231005.007.r1/1:user", False), ("OPPO R11", False), ("rabbit/r1/r1:13/x", True), ("gsi_r1", True), ("", False)):
    check(h._ist_r1(t) is soll, f"Name {t!r}: R1 = {soll}")

stecken(R5CX=HANDY)
check(h._r1_adb("reboot", "recovery")[0] == 1 and not befehle, "Neustart ohne festgelegtes Gerät wird nicht gesendet")
sys.exit(1 if fehler else 0)
