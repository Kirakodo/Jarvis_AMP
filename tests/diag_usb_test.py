"""Diagnose auf jedem Jarvis-Gerät (Sven 19.12.): Android-Geräte am USB des PCs (Echo Spot, Rabbit R1, Handy) per adb prüfen,
Flackern beheben, fernsteuern und WLAN/Server vom PC aus einrichten. Mit nachgebauten adb-Daten, ohne echtes Gerät.
Aufruf: python tests/diag_usb_test.py
"""
import ast
import os
import re
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
os.environ["JARVIS_DIAG_DIR"] = tempfile.mkdtemp(prefix="diag-usb-")
sys.path.insert(0, str(ROOT / "server" / "hud" / "assets"))
import jarvis_diag as d  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


# ---- Echo Spot mit flackerndem Display (Treiber-Fehler, automatische Helligkeit, kein WLAN, App ohne Server)
spot = {"prop": {"ro.product.model": "Echo Spot", "ro.product.device": "rook", "ro.product.manufacturer": "Amazon", "ro.build.version.release": "11",
                 "ro.lineage.version": "18.1"},
        "bmode": "1", "bright": "40", "rates": [60.0], "res": "480×480", "kmsg_ok": True,
        "kdisp": ["[  12.3] DISP/OVL ovl0 underflow", "[  15.1] mtkfb: esd check fail"], "ldisp": ["E SurfaceFlinger: HWComposer error"],
        "etags": [("SurfaceFlinger", 4)], "crash": [], "temps": [45000, 52000], "ac": True, "volt": 4700, "level": -1, "present": False,
        "mem": (2000000, 900000), "df": "/data 12G 2G 10G 17%", "up": 86400, "jarvis": "3.1.200", "acc": False,
        "wlan": "", "wlan_an": True, "jurl": ""}
pts = {p["id"]: p for p in d.adb_punkte(spot)}
disp = pts.get("display")
check(disp and disp["status"] == "fehler", "Flackern: Treiber-Fehler im Kernel -> Punkt Bildschirm rot")
fx = {f["id"]: f for f in (disp or {}).get("fixes", [])}
check({"overlay", "autobright", "bright", "reboot"} <= set(fx), f"Flacker-Reparaturen angeboten ({', '.join(fx)})")
check(all(f.get("gefahr") and f.get("risiko") for f in fx.values()), "jede Reparatur nennt Gefahr + Risiko")
check("Netzteil" in disp["text"] or "Spannung" in disp["text"], "niedrige Spannung als Ursache genannt")
check(pts.get("temp") and pts["temp"]["status"] == "ok", "Temperaturen ausgewertet")
e = pts.get("einrichten")
check(e and e["status"] == "warn" and "kein WLAN" in e["wert"], "Einrichtung: fehlendes WLAN erkannt")
check(e and {f["id"] for f in e["fixes"]} == {"wlan", "jarvis"}, "Einrichtung vom PC: WLAN + Jarvis-Server als Aktionen")
check("LineageOS 18.1" in pts["os"]["wert"], "LineageOS-Version angezeigt")

ok_dev = dict(spot, kdisp=[], ldisp=[], bmode="0", bright="200", volt=5100, wlan="Zuhause", jurl="https://1.2.3.4:8765")
p2 = {p["id"]: p for p in d.adb_punkte(ok_dev)}
check(p2["display"]["status"] == "ok", "ohne Ursachen: Bildschirm grün")
check(p2["einrichten"]["status"] == "ok" and "Zuhause" in p2["einrichten"]["wert"], "Einrichtung grün mit WLAN + Server")

# ---- Aktionen
check("fehler" in d.adb_handle("bad serial;rm", {"aktion": "scan"}), "ungültige Seriennummer abgelehnt")
d.EINRICHTEN = None
check("fehler" in d.adb_fix("ABC123", "wlan"), "WLAN-Einrichtung ohne PC-Jarvis: klare Meldung")
calls = []
d.EINRICHTEN = lambda s, f: calls.append((s, f)) or {"ok": True, "meldung": "ok"}
check(d.adb_fix("ABC123", "jarvis").get("ok") and calls == [("ABC123", "jarvis")], "Einrichtung geht an den PC (Server-Adresse kennt nur er)")
check("fehler" in d.adb_fix("ABC123", "gibtsnicht"), "unbekannte Reparatur abgelehnt")

orig_fix, orig_scan = d.adb_fix, d.adb_scan
ran = []
d.adb_fix = lambda s, f: ran.append(f) or {"ok": f != "rate", "meldung": f}
d.adb_scan = lambda s: {"punkte": [], "zeit": 1}
r = d.adb_handle("ABC123", {"aktion": "plan", "schritte": [{"punkt": "display", "fix": "overlay"}, {"punkt": "display", "fix": "reboot"},
                                                          {"punkt": "display", "fix": "rate"}]})
d.adb_fix, d.adb_scan = orig_fix, orig_scan
check(ran == ["overlay", "rate"], "„Sichere Punkte beheben“ über USB: nacheinander, ohne Neustart")
check(r.get("plan", {}).get("fertig") and [s["status"] for s in r["plan"]["schritte"]] == ["fertig", "fehler"], "Plan-Ergebnis je Schritt")

# ---- Flackern, das bleibt (Sven 19.12.): Beleuchtung direkt im Treiber + CABC aus (Root), Helligkeit 100 %, alles auf einmal
fl = dict(ok_dev, bl=[{"pfad": "/sys/class/leds/lcd-backlight", "wert": 120, "max": 255}],
          cabc=[{"pfad": "/sys/class/graphics/fb0/cabc", "wert": "1"}], root=True)
pf = {p["id"]: p for p in d.adb_punkte(fl)}["display"]
fids = [f["id"] for f in pf["fixes"]]
check({"maxbright", "blmax", "cabc", "alle"} <= set(fids), f"Flacker-Reparaturen mit Root angeboten ({', '.join(fids)})")
check("CABC" in pf["text"] and pf["status"] == "warn", "CABC an als Ursache genannt")
check("Ersatz-Display" in pf["rat"], "ehrlicher Hinweis auf Hardware/Ersatzteil")
check("blmax" not in [f["id"] for f in d.adb_punkte(dict(ok_dev))[0]["fixes"]], "ohne Beleuchtungs-Knoten kein Treiber-Fix")
sh_calls, state = [], {"/sys/class/leds/lcd-backlight/brightness": "120", "/sys/class/graphics/fb0/cabc": "1"}


def fake_sh(serial, cmd, timeout=30):
    sh_calls.append(cmd)
    if "echo \"BL " in cmd:
        return f"BL /sys/class/leds/lcd-backlight {state['/sys/class/leds/lcd-backlight/brightness']} 255\n"
    if "echo \"CABC " in cmd:
        return f"CABC /sys/class/graphics/fb0/cabc {state['/sys/class/graphics/fb0/cabc']}\n"
    m = re.search(r"echo (\S+) > (\S+?)'", cmd)
    if m and m.group(2) in state:
        state[m.group(2)] = m.group(1)
        return ""
    m = re.search(r"cat (\S+?)'", cmd)
    if m:
        return state.get(m.group(1), "")
    if "id -u" in cmd and "sh -c 'id'" in cmd:
        return "uid=0(root)"
    return "Parcel(00000000)" if "SurfaceFlinger 1008" in cmd else ""


orig_sh = d._sh
d._sh = fake_sh
r = d.adb_fix("ABC123", "blmax")
check(r.get("ok") and state["/sys/class/leds/lcd-backlight/brightness"] == "255", "Beleuchtung im Treiber auf Maximum gesetzt")
r = d.adb_fix("ABC123", "cabc")
check(r.get("ok") and state["/sys/class/graphics/fb0/cabc"] == "0", "CABC abgeschaltet")
r = d.adb_fix("ABC123", "maxbright")
check(r.get("ok") and any("screen_brightness 255" in c for c in sh_calls), "Helligkeit 100 % gesetzt")
r = d.adb_fix("ABC123", "alle")
check(r.get("ok") and r["meldung"].count("✓") >= 4, "Alles auf einmal: meldet jeden Schritt")
d._sh = orig_sh

# ---- Wärme-Drossel der Beleuchtung (Sven 20.12.: Flackern weiter angehen, Netz-Berichte: besser/schlechter nach Aufwärmen)
cool = {"stufe": 2, "levels": {i: (200 if i == 0 else 165 if i == 1 else 255) for i in range(12)}}
CD = "/sys/class/thermal/cooling_device3"


def fake_sh2(serial, cmd, timeout=30):
    if "echo \"COOL " in cmd:
        return (f"COOL {CD} lcd-backlight0 {cool['stufe']} 12\n" + "".join(f"LVL {CD} {i + 1} {v}\n" for i, v in cool["levels"].items())
                + "TZ mtktscpu 61000\nTZ battery 30\n")
    for i, v in re.findall(r'echo "(\d+) (\d+)" > ' + re.escape(CD) + "/levels", cmd):
        cool["levels"][int(i)] = int(v)
    if f"echo 0 > {CD}/cur_state" in cmd:
        cool["stufe"] = 0
    if "sh -c 'id'" in cmd:
        return "uid=0(root)"
    return ""


d._sh = fake_sh2
w = d._waerme_daten("ABC123")
check(w["blcool"] and w["blcool"][0]["stufe"] == 2 and 165 in w["blcool"][0]["stufen"], f"Wärme-Drossel erkannt: {w['blcool'][:1]}")
check({"zone": "mtktscpu", "grad": 61.0} in w["tzonen"] and {"zone": "battery", "grad": 30} in w["tzonen"], f"Temperaturen je Zone: {w['tzonen']}")
pw = {p["id"]: p for p in d.adb_punkte(dict(ok_dev, **w, root=True))}["display"]
check("Wärme-Drossel" in pw["text"] and "61 °C" in pw["text"] and pw["status"] != "ok", "Wärme-Drossel + Hitze als Flacker-Ursache genannt")
check("blcool" in [f["id"] for f in pw["fixes"]] and next(f for f in pw["fixes"] if f["id"] == "blcool")["gefahr"] == "mittel", "Wärme-Drossel aus: angeboten, Risiko mittel")
r = d.adb_fix("ABC123", "blcool")
check(r.get("ok") and cool["stufe"] == 0 and set(cool["levels"].values()) == {255}, f"Wärme-Drossel aus: alle Stufen 255 ({r})")
d._sh = orig_sh
sf = {f["id"]: f for f in {p["id"]: p for p in d.adb_punkte(dict(ok_dev, prop={"ro.product.device": "rook"}))}["display"]["fixes"]}
check({"spotkalt", "spotnetz", "spotwarm"} <= set(sf) and all(sf[k].get("selbst") and sf[k].get("schritte") for k in ("spotkalt", "spotnetz", "spotwarm")),
      "Echo Spot: Kalt-, Netzteil- und Wärme-Test als „Du musst selbst“ mit Schritten")
check(not any(f.get("selbst") for f in {p["id"]: p for p in d.adb_punkte(dict(ok_dev, prop={"ro.product.device": "andere"}))}["display"]["fixes"]),
      "andere Geräte: keine Spot-Handgriffe")

# ---- Fehler gezielt beheben (Sven 19.12.): Ton-Unterlauf ist kein Display-Fehler, 50 Hz als Flacker-Ursache, Katalog je Meldung
s50 = dict(ok_dev, rates=[50.2], kdisp=[], kaudio=["[ 4006.6] mtk_pcm_I2S0dl1_pointer underflow"] * 3, root=True,
           bl=[{"pfad": "/sys/class/leds/lcd-backlight", "wert": 255, "max": 255}])
p5 = {p["id"]: p for p in d.adb_punkte(s50)}
check(p5["display"]["status"] == "fehler" and "50.2 Hz" in p5["display"]["text"] and "25 Hz" in p5["display"]["text"], "50 Hz als Flacker-Ursache (halbe Frequenz) genannt")
check("hz60" in [f["id"] for f in p5["display"]["fixes"]], "Reparatur: 60 Hz erzwingen angeboten")
check(p5.get("ton") and [f["id"] for f in p5["ton"]["fixes"]] == ["audiorestart"], "Ton-Unterlauf: eigener Punkt mit Ton-Dienst-Neustart")
check(not d._DISP_ERR.search("x") and d._AUDIO_ERR.search("mtk_pcm_I2S0dl1_pointer underflow"), "pcm/I2S-Meldung wird als Ton erkannt")
kat = [x[0] for x in d._katalog(["DISP/OVL ovl0 underflow", "fence timeout on fd 12", "mtkfb esd check fail"], "display")]
check(kat == ["overlay", "sfrestart", "dispinfo"], f"Katalog: jede Meldung bekommt ihre Reparatur ({kat})")
pk = {p["id"]: p for p in d.adb_punkte(dict(s50, kdisp=["fence timeout on fd 12"]))}["display"]
check("sfrestart" in [f["id"] for f in pk["fixes"]], "Fence-Timeout -> Bild-Dienst neu starten angeboten")

# ---- Spot-Kernel mit 60 Hz (Sven 20.12.): Boot-Image umbauen, Angebot nur am rook mit 50 Hz
import hashlib, struct  # noqa: E401,E402


def mkboot(kernel, ramdisk, second=b"", page=2048):
    hdr = bytearray(page)
    hdr[:8] = b"ANDROID!"
    struct.pack_into("<10I", hdr, 8, len(kernel), 0x40080000, len(ramdisk), 0x69178000, len(second), 0x40f00000, 0x48000000, page, 0, 0)
    hdr[64:86] = b"bootopt=64S3,32N2,64N2"
    rnd = lambda b: b.ljust((len(b) + page - 1) // page * page, b"\0")  # noqa: E731
    sha = hashlib.sha1()
    for blob in (kernel, ramdisk, second):
        sha.update(blob)
        sha.update(struct.pack("<I", len(blob)))
    hdr[576:608] = sha.digest().ljust(32, b"\0")
    return bytes(hdr) + rnd(kernel) + rnd(ramdisk) + (rnd(second) if second else b"")


alt = mkboot(b"K" * 5000, b"R" * 3000)
neu = d.bootimg_kernel_tauschen(alt, b"N" * 9000)
check(neu == mkboot(b"N" * 9000, b"R" * 3000), "Boot-Image: Kernel getauscht, Ramdisk/Befehlszeile gleich, Prüf-ID wie mkbootimg")
mtk = struct.pack("<II", 0x58881688, 5000) + b"KERNEL".ljust(504, b"\xff")
neu2 = d.bootimg_kernel_tauschen(mkboot(mtk + b"K" * 5000, b"R" * 10), b"N" * 100)
check(struct.unpack_from("<I", neu2, 2048 + 4)[0] == 100 and neu2[2048 + 512:2048 + 612] == b"N" * 100, "MediaTek-Kopf bleibt, mit neuer Größe")
try:
    d.bootimg_kernel_tauschen(b"kaputt" * 100, b"x")
    check(False, "kaputtes Boot-Image abgelehnt")
except ValueError:
    check(True, "kaputtes Boot-Image abgelehnt")
rk = dict(s50, prop={"ro.product.device": "rook"}, kjob={}, kbak=True)
ids = [f["id"] for f in {p["id"]: p for p in d.adb_punkte(rk)}["display"]["fixes"]]
check("kernel60" in ids and "kernelalt" in ids, "Spot mit 50 Hz: Kernel 60 Hz + Zurückspielen angeboten")
k60 = next(f for f in {p["id"]: p for p in d.adb_punkte(rk)}["display"]["fixes"] if f["id"] == "kernel60")
check(k60["gefahr"] == "hoch" and "TWRP" in k60["risiko"], "Kernel-Tausch: Risiko hoch, Rückweg über TWRP genannt")
check("kernel60" not in [f["id"] for f in d.adb_punkte(dict(rk, prop={"ro.product.device": "andere"}))[0]["fixes"]], "anderes Gerät: kein Spot-Kernel")
# Sven 20.12.: „keine Fehlerbehebung“: Rate nicht lesbar -> Spot-Kernel trotzdem anbieten; alte Prüfung (vor dem Update) -> neu prüfen
pn = {p["id"]: p for p in d.adb_punkte(dict(rk, rates=[]))}["display"]
check("kernel60" in [f["id"] for f in pn["fixes"]] and pn["status"] == "fehler", "Spot ohne lesbare Rate: Kernel 60 Hz trotzdem angeboten, Punkt rot")
check("kernel60" not in [f["id"] for f in {p["id"]: p for p in d.adb_punkte(dict(rk, rates=[60.0]))}["display"]["fixes"]], "Spot mit 60 Hz: kein Kernel-Tausch mehr")
_alt_f = d.BASE / "adb-STALE1.json"
d._save(_alt_f, {"punkte": [], "zeit": 1, "version": d.VERSION - 1})
_o_scan, _n = d.adb_scan, []
d.adb_scan = lambda s: _n.append(s) or {"punkte": [], "zeit": 2, "version": d.VERSION}
check(d.adb_handle("STALE1", {"aktion": "letzte"})["zeit"] == 2 and _n == ["STALE1"], "alte USB-Prüfung von vor dem Update: Fenster prüft neu")
d._save(_alt_f, {"punkte": [], "zeit": 3, "version": d.VERSION})
check(d.adb_handle("STALE1", {"aktion": "letzte"})["zeit"] == 3 and _n == ["STALE1"], "aktuelle USB-Prüfung: wird gezeigt")
d.adb_scan = _o_scan
wf = (ROOT / ".github" / "workflows" / "spot-kernel.yml").read_text(encoding="utf-8")
check("3e46726afcbe2972733296cbcbee36a4c0adf60f" in wf and "-kiosksatellite-rook-2026.11.1" in wf, "Kernel-Bau: gleicher Stand + Version wie das Spot-Image")
check("GH_REPO: ${{ github.repository }}" in wf, "Release-Schritt kennt das Repo (gh läuft außerhalb des Checkouts)")
pt = (ROOT / "spot-kernel" / "0002-lcm-hx8379c-rook-INX-60Hz.patch").read_text(encoding="utf-8")
check("-\t\tparams->dsi.vertical_frontporch = 108;" in pt and "+\t\tparams->dsi.vertical_frontporch = 9;" in pt, "Patch ändert nur den Front-Porch (50 -> 60 Hz)")

d.ADB_FINDER = lambda: ""
check(d.adb_liste() == [], "ohne adb: leere Liste statt Fehler")

# ---- Server: Eingaben -> adb, Sprache, Geräte-Ziele
src = (ROOT / "server" / "hud" / "hud_server.py").read_text(encoding="utf-8")
tree = ast.parse(src)
want = {"_adb_input_events", "_adb_wlan_cmd"}
code = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want]
g = {"_re": re, "_ADB_NAV": {"back": "4", "home": "3", "recents": "187", "power": "26", "lock": "223"},
     "_ADB_KEYS": {"Backspace": "67", "Enter": "66", "Escape": "4"}}
exec(compile(ast.Module(body=code, type_ignores=[]), "hud_server.py", "exec"), g)  # noqa: S102
ev = g["_adb_input_events"]
check(ev({"t": "tap", "x": 240.4, "y": 100}, {}) == [["shell", "input", "tap", "240", "100"]], "Tippen -> input tap")
check(ev({"t": "swipe", "x": 10, "y": 20, "x2": 300, "y2": 20, "ms": 99999}, {})[0][-1] == "5000", "Wischen mit begrenzter Dauer")
check(ev({"t": "nav", "a": "back"}, {}) == [["shell", "input", "keyevent", "4"]], "Zurück-Taste")
t = ev({"t": "text", "s": "a b'; rm -rf /"}, {})[0][1]
check(t.startswith("input text '") and "a%sb" in t and t.count("'") >= 2, "Text sicher gequotet (kein Shell-Einschleusen)")
check(ev({"t": "key", "key": "Enter"}, {}) == [["shell", "input", "keyevent", "66"]], "Enter-Taste")
check(ev({"t": "gibtsnicht"}, {}) == [], "Unbekanntes wird ignoriert")
w = g["_adb_wlan_cmd"]("Mein WLAN", "geh'eim")
check("connect-network 'Mein WLAN' wpa2 'geh'\"'\"'eim'" in w[1], "WLAN-Befehl sicher gequotet")
check("def _adb_hosts_loop" in src and "_adb_hosts_start" in src, "PC meldet USB-Geräte von selbst an (Diagnose + Fernsteuerung)")
check('"art": "android"' in src and "/j/fern/host/hello" in src, "USB-Gerät erscheint in der Fernsteuerung als Android")
check("spot|echo|r1|rabbit" in src, "Sprache kennt Spot/Echo/R1")
rd = re.search(r'_R_DIAG = _re\.compile\((.+?)_re\.I\)', src, re.S)
rx = re.compile("".join(ast.literal_eval(x) for x in re.findall(r'r"(?:[^"\\]|\\.)*"', rd.group(1))), re.I)
for s_ in ("Warum flackert der Echo Spot?", "Prüf den Spot gründlich auf Fehler"):
    check(bool(rx.search(s_.lower())), f"Sprache: „{s_}“ startet die Diagnose")

# ---- App: Einrichtung per adb-Startbefehl nur ohne vorhandenen Server
ma = (ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis" / "MainActivity.java").read_text(encoding="utf-8")
check('getStringExtra("einrichten_url")' in ma and "base.isEmpty()" in ma, "App übernimmt Adresse vom PC nur, wenn noch keine eingetragen ist")
dh = (ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis" / "DiagHost.java").read_text(encoding="utf-8")
check("/j/diag/host/poll" in dh and "Diagnose.handle" in dh, "Jarvis-App meldet sich als Diagnose-Gerät")
html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
check('data-act="fern-look"' in html and "fern-side" in html, "Fernsteuerung: Ansicht live neben dem Bild")

print()
print("Alles gut." if not fehler else f"{len(fehler)} Fehler:\n- " + "\n- ".join(fehler))
sys.exit(1 if fehler else 0)
