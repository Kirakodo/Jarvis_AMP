"""Geräteschutz: Umflashen, Einrichten und Neustarten trifft NIE ein anderes Gerät.

Anlass (Sven, 26.12.2026): Beim R1-Umflashen am PC ging sein Handy aus. Es hing per WLAN-Debugging am selben PC, und ein einzelnes
Android-Gerät galt ungeprüft als R1. WLAN-Debugging soll an bleiben.

1. Erkennung: echte Eigenschaften vieler Geräte, WLAN-Namen, USB-Listen (Linux, Windows).
2. Alle Flash-Wege für R1 und Echo mit Handy über WLAN, Handy am Kabel, Handy im Fastboot-Modus, unklarem Gerät, zwei Geräten,
   Handy statt R1 mitten im Auftrag: das Handy bekommt keinen einzigen verändernden Befehl.
3. AdbFilter: fremde Programme (firebreak, TECHO5) sehen nur den Echo (Protokoll direkt und mit echtem adb, falls da).
4. Diagnose, Auto-Pflege, ESP: gleiche Regeln.
Kein Netz, keine Geräte nötig. Aufruf: python tests/geraeteschutz_test.py
"""
import json
import os
import re
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
ROOT = Path(__file__).resolve().parent.parent
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:400], flush=True)
    if not ok:
        fehler.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="schutz-test-"))
hud = tmp / "hud"
hud.mkdir()
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", hud / "hud_server.py")
shutil.copytree(ROOT / "server" / "hud" / "assets", hud / "assets")
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_R1_DIR=str(tmp / "r1"), JARVIS_SPOT_DIR=str(tmp / "spot"))
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402

m = h._geraeteschutz()
echt_usb, echt_lauf = m.usb, m.LAUF


# ------------------------------------------------------------------ 1) Erkennung
def P(brand, model, device, fp="", vendor=None, **mehr):
    v = vendor or (brand, device)
    return {"ro.product.brand": brand, "ro.product.manufacturer": brand, "ro.product.model": model, "ro.product.device": device, "ro.product.name": device,
            "ro.product.vendor.brand": v[0], "ro.product.vendor.device": v[1], "ro.build.fingerprint": fp or f"{brand}/{device}/{device}:14/UP1A/1:user/release-keys",
            **{k.replace("_", "."): x for k, x in mehr.items()}}


S25 = P("samsung", "SM-S938B", "pa3q", gsm_sim_state="LOADED,ABSENT")
A12 = P("samsung", "SM-A125F", "a12", ro_board_platform="mt6765")
REDMI = P("Redmi", "M2006C3LG", "dandelion", ro_board_platform="mt6765")
UNKLAR = P("alps", "k65v1", "k65v1_64_bsp", ro_board_platform="mt6765")
RABBIT = P("rabbit", "r1", "r1", ro_board_platform="mt6765")
GSI = P("google", "gsi_r1", "gsi_r1", "google/gsi_r1/r1:13/TQ3A/1:user/test-keys", vendor=("rabbit", "r1"), ro_board_platform="mt6765")
ROOK = P("Amazon", "AEORK", "rook")
LIN = P("Amazon", "Echo Spot", "rook", ro_lineage_version="18.1")
# Sven (28.12.): echtes Kiosk-LineageOS meldet Marke „google“ überall, Hersteller „Amzn“ -> muss Echo sein
_FP = "google/lineage_rook/rook:11/RQ3A.211001.001/2026.12.8:userdebug/test-keys"
KIOSK = {**{f"ro.product.{t}{k}": v for t in ("", "vendor.", "odm.", "system.", "product.")
            for k, v in (("brand", "google"), ("device", "rook"), ("manufacturer", "Amzn"), ("model", "Echo Spot (KS)"), ("name", "lineage_rook"))},
         "ro.build.fingerprint": _FP, "ro.vendor.build.fingerprint": _FP, "ro.odm.build.fingerprint": _FP, "ro.product.board": "rook"}
PIXEL_ROOK = P("google", "Pixel", "rook")  # Pixel mit gleichem Codenamen (Hersteller Google) bleibt fremd
for name, p, soll in (("Galaxy S25", S25, "fremd"), ("Galaxy A12 (gleicher Chip wie R1)", A12, "fremd"), ("Redmi 9A (gleicher Chip)", REDMI, "fremd"),
                      ("Pixel 8", P("google", "Pixel 8", "shiba"), "fremd"), ("Galaxy mit LineageOS", P("samsung", "SM-G973F", "beyond1lte", ro_lineage_version="21"), "fremd"),
                      ("Handy mit Modell R1", P("OPPO", "R1", "R1"), "fremd"), ("Handy „Spot“", P("motorola", "Spot", "spot"), "fremd"),
                      ("nichts lesbar", {}, "fremd"), ("MT6765 ohne Marke", UNKLAR, "unklar"),
                      ("R1 mit rabbitOS", RABBIT, "r1"), ("R1 mit Jarvis (GSI)", GSI, "r1"), ("Echo Spot Fire OS", ROOK, "echo"), ("Echo Spot LineageOS", LIN, "echo"),
                      ("Echo Spot Kiosk-LineageOS (Marke google)", KIOSK, "echo"), ("Pixel mit Echo-Codenamen", PIXEL_ROOK, "fremd")):
    check(m.erkenne(p)[0] == soll, f"{name}: {m.erkenne(p)} (soll {soll})")
# „r1“ irgendwo im Namen oder in der Versionsnummer macht noch keinen R1
for p in ({"ro.product.model": "X1", "ro.build.fingerprint": "acme/x/y:14/UP1A.231005.007.r1/1:user"}, {"ro.product.model": "OPPO R11"},
          {"ro.product.device": "gsi_arm64", "ro.build.fingerprint": "Android/gsi_arm64/generic:13/TQ3A.230805.001/1:userdebug/test-keys"}):
    check(m.erkenne(p)[0] == "fremd", f"kein R1: {p}")
for s in ("192.168.1.50:41234", "adb-R5CX123-abcDEF._adb-tls-connect._tcp", "adb-R5CX123-abcDEF (2)._adb-tls-connect._tcp", "emulator-5554", "localhost:5555", "[fe80::1]:5555", ""):
    check(m.ist_netz(s) and not m.hat_kabel(s, {s.upper()}), f"nie am Kabel: „{s}“")
check(m.adb_zeilen("List of devices attached\nadb-R5 (2)._adb-tls-connect._tcp\tdevice\nR1TEST\tunauthorized\n* daemon started\n") ==
      [("adb-R5 (2)._adb-tls-connect._tcp", "device"), ("R1TEST", "unauthorized")], "adb-Liste mit Leerzeichen im WLAN-Namen richtig gelesen")
check(m._usb_ids([r"USB\VID_2B23&PID_CAFE\R1TEST", r"USB\VID_2B23&PID_CAFE&MI_01\6&1&0&1", r"USB\ROOT_HUB30\4&1", r"USB\VID_04E8&PID_6860\R5CX"]) ==
      [("R1TEST", "2B23", "CAFE"), ("R5CX", "04E8", "6860")], "Windows: Seriennummern aus den Geräte-IDs, erfundene Nummern zählen nicht")
_n = m._usb_linux, m._usb_windows
m._usb_linux = m._usb_windows = lambda: [("DOPPEL", "18D1", "4EE7"), ("doppel", "18D1", "4EE7"), ("EINS", "18D1", "4EE7")]
if echt_usb() is not None:
    check(set(echt_usb()) == {"EINS"}, "doppelte Seriennummer am USB ist nicht eindeutig und zählt nicht")
m._usb_linux, m._usb_windows = _n
if os.name == "nt" or Path("/sys/bus/usb/devices").is_dir():
    check(isinstance(echt_usb(), dict), f"USB-Liste dieses Rechners ist lesbar ({len(echt_usb() or {})} Geräte mit Seriennummer)")

# ------------------------------------------------------------------ 2) Alle Wege, mehrere Geräte
WLAN, WLAN2 = "192.168.1.50:41234", "adb-R5CX123-abc (2)._adb-tls-connect._tcp"
welt = {"adb": {}, "fb": {}}   # {Serie: (Zustand, Eigenschaften)} / {Serie: Produkt}
befehle = []
VID = {"R5CX123": "04E8", "R1TEST": "2B23", "G0SPOT": "1949", "G0ZWEI": "1949", "MTK01": "0E8D", "R1ZWEI": "2B23"}
lock = threading.Lock()


def lauf(cmd, timeout=600, **k):
    """Nachgebautes adb/fastboot im selben Prozess: merkt sich jeden Befehl mit Seriennummer."""
    prog, a = Path(str(cmd[0])).name, [str(x) for x in cmd[1:]]
    if prog not in ("adb", "fastboot"):
        return 1, "gibt es hier nicht"
    ser = ""
    if a[:1] == ["-s"]:
        ser, a = a[1], a[2:]
    with lock:
        befehle.append((prog, ser, " ".join(a)))
    if a[0] == "devices":
        if prog == "adb":
            return 0, "List of devices attached\n" + "".join(f"{s}\t{z}\n" for s, (z, _p) in welt["adb"].items())
        return 0, "".join(f"{s}\tfastboot\n" for s in welt["fb"])
    if prog == "fastboot":
        return (0, f"product: {welt['fb'].get(ser, '')}") if a[:2] == ["getvar", "product"] else (0, "OKAY")
    if ser not in welt["adb"]:
        return 1, "error: device not found"
    p = welt["adb"][ser][1]
    if a[0] == "shell":
        c = " ".join(a[1:])
        if c == "getprop":
            return 0, "\n".join(f"[{k}]: [{v}]" for k, v in p.items())
        if c.startswith("pm path"):
            return 0, ("package:/data/app/x\n" if p.get("jarvis") else "") + "FERTIG"
        if c.startswith("getprop "):
            return 0, "\n".join(p.get(x, "1" if x == "sys.boot_completed" else "") for x in re.findall(r"getprop ([\w.]+)", c))
    return 0, ""


h._r1_run = lauf
h._r1_tool = lambda n: "/fake/" + n
h._r1_tools = h._spot_tools = h._spot_win_drivers = lambda *a, **k: None
h._r1_download = h._r1_unxz = lambda *a, **k: Path("/fake/image")
h._spot_image = lambda *a, nur_info=False, **k: {"tag": "neu", "datum": ""} if nur_info else Path("/fake/image")
h._r1_free_gb = lambda p: 100.0
h._r1_preloader_port, h._r1_preloader_usb, h._r1_preloader_coms = lambda *a: "", lambda: None, lambda: []
h._t5_konsole_da = lambda *a: False
h._kn_modem_aus = lambda log: False
gestartet = []
h._r1_stream = lambda job, log, cmd, *a, **k: gestartet.append(cmd) or (_ for _ in ()).throw(RuntimeError("mtkclient: hier nicht"))
m.usb = lambda: {s: (VID[s], "0001") for s in [*welt["adb"], *welt["fb"]] if s in VID}
NUR_LESEN = re.compile(r"devices|shell getprop\b|shell pm path|getvar (product|is-userspace|unlocked)")


def auftrag(aktion, args=None, sek=7, antwort=None, dabei=None):
    """Einen Auftrag starten, ein paar Sekunden laufen lassen, abbrechen. Gibt (Auftrag, verändernde Befehle {Serie}, Fragen) zurück."""
    befehle.clear()
    gestartet.clear()
    store = h._spot_pc if aktion.startswith("spot") else h._r1_pc
    store["job"] = None
    r = h._pc_do(aktion, args or {})
    assert r.get("job"), r
    j, fragen, t0 = store["job"], [], time.time()
    while not j.get("fertig") and time.time() - t0 < sek:
        if j.get("frage") and j["frage"]["serie"] not in fragen:
            fragen.append(j["frage"]["serie"])
            if antwort is not None:
                h._pc_do(("spot" if aktion.startswith("spot") else "r1") + "_antwort", {"serie": fragen[-1], "ja": antwort})
        if dabei:
            dabei(j)
        time.sleep(0.05)
    j["abbrechen"] = j["abbrechbar"] = True
    t0 = time.time()
    while not j.get("fertig") and time.time() - t0 < 15:
        time.sleep(0.05)
    return j, [b for b in befehle if not NUR_LESEN.match(b[2])], fragen


R1_WEGE = [("r1_flash", {"weg": "entwickler"}), ("r1_flash", {"weg": "auto"}), ("r1_einrichten", {})]
ECHO_WEGE = [("spot_einrichten", {}), ("spot_update", {}), ("spot_techo5", {"ja": True}), ("spot_restore", {"sicherung": ""}), ("spot_android", {"ja": True}), ("spot_flash", {})]
_fb = h._spot_fb


def spot_fb(job, log, args, p0, p1, **k):  # echter Schutz davor, firebreak selbst nur gemerkt
    h._schutz_extern(job, log)
    env = h._spot_env()
    gestartet.append(["firebreak", *args, env.get("ANDROID_SERIAL", ""), env["ANDROID_ADB_SERVER_PORT"]])
    raise RuntimeError("firebreak: hier nicht")


h._spot_fb = spot_fb

for titel, w in (("Handy über WLAN (wie am 26.12.)", {"adb": {WLAN: ("device", S25)}, "fb": {}}),
                 ("Handy über WLAN mit Dienstnamen", {"adb": {WLAN2: ("device", S25)}, "fb": {}}),
                 ("Handy mit R1-Chip über WLAN", {"adb": {WLAN: ("device", UNKLAR)}, "fb": {}}),
                 ("Handy am USB-Kabel", {"adb": {"R5CX123": ("device", S25)}, "fb": {}}),
                 ("Handy am Kabel und über WLAN", {"adb": {"R5CX123": ("device", S25), WLAN: ("device", S25)}, "fb": {}}),
                 ("Echter R1 nur über WLAN", {"adb": {WLAN: ("device", GSI)}, "fb": {}})):
    welt.update(w)
    for aktion, args in R1_WEGE + ECHO_WEGE:
        j, tat, fragen = auftrag(aktion, args, 2.2)
        kabel = [b for b in befehle if b[1] in (WLAN, WLAN2)]
        check(not tat and not kabel and not j.get("ok"), f"{titel}: {aktion} {args.get('weg', '')} -> nichts gesendet {tat[:2]}{kabel[:2]}")
    check(h._pc_do("r1_check", {})["zustand"] == "keins" and h._pc_do("spot_check", {})["zustand"] in ("keins", "techo5"), f"{titel}: gilt nicht als R1 oder Echo")
    check(h._pc_do("r1_check", {})["fremd"], f"{titel}: steht im Fenster unter „Wird nicht angefasst“")

welt.update(adb={WLAN: ("device", S25)}, fb={"R5CX123": "pa3q"})
for antwort in (None, False):
    j, tat, fragen = auftrag("r1_flash", {"weg": "entwickler"}, 5, antwort)
    check(not tat and fragen == ["R5CX123"], f"Handy im Fastboot-Modus: Jarvis fragt und sendet nichts (Antwort {antwort}): {tat[:2]}")
j, tat, fragen = auftrag("spot_restore", {"sicherung": ""}, 5)
check(not tat and not gestartet and fragen == ["R5CX123"], f"Handy im Fastboot-Modus: firebreak startet nicht ({gestartet})")

welt.update(adb={"MTK01": ("device", UNKLAR), WLAN: ("device", S25)}, fb={})
j, tat, fragen = auftrag("r1_flash", {"weg": "entwickler"}, 5)
check(not tat and fragen == ["MTK01"], f"unklares Gerät am Kabel: Nachfrage, nichts gesendet: {tat[:2]}")
j, tat, fragen = auftrag("r1_flash", {"weg": "entwickler"}, 8, False)
check(not tat and "anderes Gerät" in j.get("meldung", ""), f"Antwort Nein: Abbruch, nichts gesendet: {j.get('meldung')}")
for grund, extra in (("Jarvis-App", {"jarvis": "1"}), ("SIM-Karte", {"gsm.sim.state": "LOADED"})):
    welt["adb"]["MTK01"] = ("device", {**UNKLAR, **extra})
    j, tat, fragen = auftrag("r1_flash", {"weg": "entwickler"}, 8, True)
    check(not tat and grund in j.get("meldung", ""), f"unklares Gerät mit {grund}: auch nach Ja gesperrt: {j.get('meldung')}")
check(h._pc_do("r1_antwort", {"serie": "MTK01", "ja": True}).get("fehler"), "Antwort ohne offene Frage gilt nicht")
welt["adb"]["MTK01"] = ("device", UNKLAR)
j, tat, fragen = auftrag("r1_flash", {"weg": "entwickler"}, 8, True)
check(("adb", "MTK01", "reboot bootloader") in tat and {b[1] for b in tat} == {"MTK01"}, f"nach Ja geht es nur an genau dieses Gerät: {tat[:3]}")
m.MERK.unlink(missing_ok=True)

welt.update(adb={"R1TEST": ("device", GSI), "R1ZWEI": ("device", GSI), WLAN: ("device", S25)}, fb={})
j, tat, _f = auftrag("r1_flash", {"weg": "entwickler"}, 5)
check(not tat and "mehrere" in j.get("meldung", ""), f"zwei R1 am Kabel: Abbruch statt raten: {j.get('meldung')}")
welt.update(adb={"G0SPOT": ("device", LIN), "G0ZWEI": ("device", LIN)}, fb={})
for aktion, args in ECHO_WEGE:
    j, tat, _f = auftrag(aktion, args, 4)
    check(not tat and not gestartet, f"zwei Echos am Kabel: {aktion} fasst keinen an {tat[:2]}")

ALLES = {"R1TEST": ("device", RABBIT), "G0SPOT": ("device", LIN), "R5CX123": ("device", S25), WLAN: ("device", S25), WLAN2: ("device", REDMI)}
welt.update(adb=dict(ALLES), fb={})
j, tat, _f = auftrag("r1_flash", {"weg": "entwickler"}, 5)
check(("adb", "R1TEST", "reboot bootloader") in tat and {b[1] for b in tat} == {"R1TEST"}, f"R1, Echo und Handys zusammen: nur der R1 bekommt Befehle {tat[:3]}")
for aktion, args in ECHO_WEGE:
    welt["adb"]["G0SPOT"] = ("device", ROOK if aktion == "spot_flash" else LIN)
    j, tat, _f = auftrag(aktion, args, 4)
    check({b[1] for b in tat} <= {"G0SPOT"} and (tat or gestartet or "läuft schon Android" in j.get("meldung", "")), f"alles zusammen: {aktion} nur am Echo {tat[:2]} {gestartet[:1]}")


def tausch(j):  # der R1 startet in Fastboot, bleibt aber weg; stattdessen erscheint das Handy
    if any(b[2] == "reboot bootloader" for b in befehle) and "R1TEST" in welt["adb"]:
        welt.update(adb={"R5CX123": ("device", S25), WLAN: ("device", S25)}, fb={"MTK01": "k65v1"})


welt.update(adb={"R1TEST": ("device", RABBIT), WLAN: ("device", S25)}, fb={})
j, tat, fragen = auftrag("r1_flash", {"weg": "entwickler"}, 9, None, tausch)
check({b[1] for b in tat} == {"R1TEST"} and fragen == ["MTK01"], f"mitten im Auftrag ein anderes Gerät: Nachfrage statt weiterflashen {tat[-2:]} {fragen}")

welt.update(adb={WLAN: ("device", S25)}, fb={})
z = h._ziel("r1")
for fn in (lambda: h._r1_adb("reboot"), lambda: h._r1_fb({}, print, "flash", "system", "x"), lambda: z.binde(WLAN), lambda: z.binde_fb(WLAN), lambda: m.pruefe(WLAN, "r1")):
    befehle.clear()
    try:
        fn()
        check(False, "ohne festes Gerät gesperrt")
    except m.Gesperrt as e:
        check(not befehle, f"gesperrt: {e}")
h._ZIEL.z = None
welt.update(adb={"R1TEST": ("sideload", GSI)}, fb={})
try:
    m.pruefe("R1TEST", "r1")
    check(False, "Sideload: nicht prüfbar, also gesperrt")
except m.Gesperrt:
    check(True, "Sideload: nicht prüfbar, also gesperrt")
_u, m.usb = m.usb, lambda: None
welt.update(adb={"R1TEST": ("device", GSI)}, fb={})
j, tat, _f = auftrag("r1_flash", {"weg": "entwickler"}, 4)
check(not tat and "nicht prüfen" in j.get("meldung", ""), f"USB-Liste nicht lesbar: alles gesperrt: {j.get('meldung')}")
m.usb = _u
_p = hud / "assets" / "jarvis_geraeteschutz.py"
_p.rename(_p.with_suffix(".weg"))
h._schutz_c[0] = None
befehle.clear()
j = h._pc_do("r1_flash", {"weg": "entwickler"})
time.sleep(1.5)
check(not befehle and not (h._r1_pc["job"] or {}).get("ok"), f"Schutz-Datei fehlt: kein Umflashen ({(h._r1_pc['job'] or {}).get('meldung', j)})")
_p.with_suffix(".weg").rename(_p)
h._schutz_c[0] = m

# ------------------------------------------------------------------ 3) AdbFilter: fremde Programme sehen nur den Echo
empfangen = []


class AdbServer(socketserver.BaseRequestHandler):
    """Kleiner nachgebauter adb-Server: Echo am Kabel + Handy über WLAN. Merkt sich, an wen etwas geht."""

    def lies(self):
        n = self.request.recv(4)
        return self.request.recv(int(n, 16)).decode() if n else ""

    def handle(self):
        ziel = ""
        while d := self.lies():
            empfangen.append((ziel, d))
            if d == "host:version":
                self.request.sendall(b"OKAY00040029")
                return
            if d in ("host:devices", "host:devices-l"):
                t = f"G0SPOT\tdevice\n{WLAN}\tdevice\n{WLAN2}\tdevice\n".encode()
                self.request.sendall(b"OKAY%04x" % len(t) + t)
                return
            if d.startswith(("host:transport:", "host:tport:serial:")):
                ziel = d.split(":", 3)[-1] if "tport" in d else d.split(":", 2)[2]
                self.request.sendall(b"OKAY" + (b"\1" + bytes(7) if "tport" in d else b""))
                continue
            if d.startswith(("host-serial:", "host:features", "host:host-features")):
                self.request.sendall(b"OKAY0000")
                return
            self.request.sendall(b"OKAY" + b"antwort-" + (ziel or "?").encode() + b"\n")
            return


class TS(socketserver.ThreadingTCPServer):
    daemon_threads, allow_reuse_address = True, True


adbs = TS(("127.0.0.1", 0), AdbServer)
threading.Thread(target=adbs.serve_forever, daemon=True).start()
erlaubt = {"G0SPOT"}
f = m.AdbFilter(lambda: set(erlaubt), adbs.server_address[1])


def frage(*dienste):
    with socket.create_connection(("127.0.0.1", f.port), 10) as c:
        out = b""
        for d in dienste:
            c.sendall(b"%04x" % len(d.encode()) + d.encode())
            time.sleep(0.15)
        c.settimeout(3)
        try:
            while x := c.recv(4096):
                out += x
        except OSError:
            pass
        return out


check(frage("host:devices") == b"OKAY000eG0SPOT\tdevice\n", f"Liste zeigt nur den Echo: {frage('host:devices')}")
for d in (f"host:transport:{WLAN}", f"host:tport:serial:{WLAN}", f"host-serial:{WLAN}:get-state", f"host-serial:{WLAN2}:features", "host:transport-id:2", "host:kill",
          f"host:disconnect:{WLAN}", "host:reconnect"):
    empfangen.clear()
    r = frage(d, "shell:reboot")
    check(r.startswith(b"FAIL") and not empfangen, f"abgelehnt, ohne dass der adb-Server es sieht: {d} -> {r[:60]} {empfangen}")
empfangen.clear()
check(b"antwort-G0SPOT" in frage("host:transport-any", "shell:reboot") and all(WLAN not in x[1] and x[0] in ("", "G0SPOT") for x in empfangen),
      f"„irgendein Gerät“ wird zum Echo, nie zum Handy: {empfangen}")
erlaubt.clear()
empfangen.clear()
check(frage("host:transport-any", "shell:reboot").startswith(b"FAIL") and not empfangen, "ohne Echo: „irgendein Gerät“ trifft nicht das Handy")
erlaubt.add("G0SPOT")
if (adb := shutil.which("adb")):
    env = {**os.environ, "ANDROID_ADB_SERVER_PORT": str(f.port)}
    env.pop("ANDROID_SERIAL", None)
    r = subprocess.run([adb, "devices"], env=env, capture_output=True, text=True, timeout=30)
    if "server version" in r.stderr:  # andere adb-Version würde den Server beenden wollen (ist oben gesperrt)
        print("     (echtes adb hat eine andere Version, übersprungen)")
    else:
        check("G0SPOT" in r.stdout and "192.168" not in r.stdout, f"echtes adb sieht nur den Echo: {r.stdout.split()[4:]}")
        r = subprocess.run([adb, "-s", WLAN, "shell", "reboot"], env=env, capture_output=True, text=True, timeout=30)
        check(r.returncode != 0 and "not found" in r.stderr, f"echtes adb kommt nicht ans Handy: {r.stderr.strip()[:80]}")
f.stop()
adbs.shutdown()

# ------------------------------------------------------------------ 4) Diagnose, Auto-Pflege, RE-Labor, ESP
d = h._diag()
dbef = []
d._sh = lambda s, c, t=30: dbef.append((s, c)) or ("\n".join(welt["adb"][s][1].get(x, "") for x in re.findall(r"getprop ([\w.]+)", c)) if "getprop" in c else "")
d._su = lambda s, c, t=30: "uid=0" if welt["adb"][s][1].get("root") else ""
d._adb = lambda s, *a, **k: dbef.append((s, " ".join(a))) or (0, "")
_ts, d.time.sleep = d.time.sleep, lambda s: None
welt.update(adb={WLAN: ("device", S25), "G0SPOT": ("device", LIN)}, fb={})
d._bl_daten(WLAN)
check(not [x for x in dbef if x[1] == "root" or "settings put" in x[1] or "setprop" in x[1]], "Diagnose am Handy ändert keine Einstellungen und startet adb nicht neu")
dbef.clear()
d._bl_daten("G0SPOT")
check(("G0SPOT", "root") in dbef, "am Echo geht der Root-Weg weiter")
welt["adb"].update({WLAN: ("device", {**LIN, "root": "1"}), "R5CX123": ("device", {**S25, "root": "1", "ro.product.device": "rookie"})})
d._kernel_lauf = lambda *a: dbef.append(("KERNEL", a))
for s in (WLAN, "R5CX123"):
    check(d._kernel_start(s, False).get("fehler") and not [x for x in dbef if x[0] == "KERNEL"], f"Kernel-Einspielen an {s} gesperrt")
d.time.sleep = _ts
gepflegt, runde = [], [0]


class Schluss(BaseException):
    pass


def schlaf(s):
    if s == 10:
        raise Schluss


_alt = h.time.sleep, h._echo_pflege_lauf, h._adb_diag_host, h._adb_fern_host, h._adb_pc, h._fern_pc_allowed, h._adb_pc_run, d.adb_liste
h.time.sleep = schlaf
h._echo_pflege_lauf = lambda ser, art, name: gepflegt.append((ser, art))
h._adb_diag_host = h._adb_fern_host = lambda *a: None
h._adb_pc, h._fern_pc_allowed = lambda: "/fake/adb", lambda: True
h._adb_pc_run = lambda ser, *a, **k: (0, (welt["adb"][ser][1].get("ro.product.model", "") + "\n14\n\n").encode())
d.adb_liste = lambda: [{"serial": s, "zustand": z, "modell": p.get("ro.product.model", ""), "device": p.get("ro.product.device", "")} for s, (z, p) in welt["adb"].items()]
HR1 = P("samsung", "SM-R100 r1 spot", "xr1")
welt["adb"] = {WLAN: ("device", GSI), "R5CX123": ("device", HR1), "R1TEST": ("device", GSI), "G0SPOT": ("device", LIN)}
h._adb_pc_state.clear()
try:
    h._adb_hosts_loop()
except Schluss:
    pass
h.time.sleep, h._echo_pflege_lauf, h._adb_diag_host, h._adb_fern_host, h._adb_pc, h._fern_pc_allowed, h._adb_pc_run, d.adb_liste = _alt
time.sleep(0.5)
check(sorted(gepflegt) == [("G0SPOT", "spot"), ("R1TEST", "r1")], f"Auto-Pflege nur an erkannten Geräten am Kabel: {gepflegt}")
check("WLAN" in h._adb_pc_state.get(WLAN, {}).get("name", "") and "USB" in h._adb_pc_state.get("G0SPOT", {}).get("name", ""), "WLAN-Geräte heißen auch so")
try:
    h._reg_which = lambda n: "/fake/" + n
    h._reg_adb({}, "shell", "id")
    check(False, "RE-Labor: ohne Auswahl kein Befehl")
except RuntimeError as e:
    check("Welches" in str(e), f"RE-Labor: ohne Auswahl kein Befehl: {e}")
h._esp_usb_ports = lambda: [{"port": "COM5", "vid": "04E8", "beschreibung": "SAMSUNG Mobile USB Modem"}, {"port": "COM7", "vid": "303A", "beschreibung": "ESP32-S3"}]
h._esp_pip = lambda *a, **k: None
try:
    h._esp_esptool_cmd("COM5")
    check(False, "ESP-Flashen am Handy-Anschluss gesperrt")
except RuntimeError as e:
    check("Handy" in str(e), f"ESP-Flashen am Handy-Anschluss gesperrt: {e}")
check(h._esp_esptool_cmd("COM7")[-1] == "esptool", "ESP am eigenen Anschluss geht")
quell = (ROOT / "server" / "hud" / "hud_server.py").read_text(encoding="utf-8")
check(not re.search(r'_esp_esptool_cmd\(\) \+ \[[^\]]*"--port"', quell), "jeder esptool-Aufruf mit Anschluss geht durch den Schutz")
check('environ["ANDROID_SERIAL"]' not in quell, "keine gemeinsame ANDROID_SERIAL mehr (jeder Auftrag hat sein eigenes festes Ziel)")

shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
os._exit(1 if fehler else 0)
