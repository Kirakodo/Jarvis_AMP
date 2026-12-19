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
