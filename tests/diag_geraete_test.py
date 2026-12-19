"""Gerätediagnose: angeschlossene Geräte jeder Art untersuchen (Sven 19.12.).

Prüft Auswertung, Gerätesuche per Name, Aktionen mit Risiko-Hinweis und den Sprachweg im Server (Regex),
mit nachgebauten Daten. Unter Windows zusätzlich echte Geräteliste + ein echtes Gerät (nur lesen).
Aufruf: python tests/diag_geraete_test.py
"""
import datetime as dt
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
os.environ["JARVIS_DIAG_DIR"] = tempfile.mkdtemp(prefix="diag-geraete-")
sys.path.insert(0, str(ROOT / "server" / "hud" / "assets"))
import jarvis_diag as d  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


jetzt = dt.datetime.now()
iso = lambda x: x.strftime("%Y-%m-%dT%H:%M:%S")  # noqa: E731

liste = [
    {"id": "SWD\\PRINTENUM\\{ABC}", "name": "HP OfficeJet Pro 9010", "klasse": "Printer", "art": "Drucker", "status": "OK", "problem": 0},
    {"id": "USB\\VID_046D&PID_C52B&MI_00\\7&1", "name": "Logitech USB Receiver", "klasse": "HIDClass", "art": "Eingabegerät", "status": "OK", "problem": 0},
    {"id": "HID\\VID_046D&PID_C077\\7&2", "name": "HID-konforme Maus", "klasse": "Mouse", "art": "Maus", "status": "OK", "problem": 0},
    {"id": "BTHENUM\\{0000110B}_VID&0002&PID_0001\\9&3", "name": "Sony WH-1000XM4", "klasse": "Bluetooth", "art": "Bluetooth", "status": "OK", "problem": 0},
    {"id": "USB\\VID_10C4&PID_EA60\\0001", "name": "Silicon Labs CP210x USB to UART Bridge (COM5)", "klasse": "Ports", "art": "COM-Port", "status": "Error", "problem": 28},
    {"id": "USB\\VID_046D&PID_085E\\ABC", "name": "Logitech BRIO", "klasse": "Camera", "art": "Kamera", "status": "OK", "problem": 0},
]

# --- Punkt mit Liste
p = d._geraete_point(liste)
check(p["id"] == "geraete" and p["status"] == "warn", f"Punkt geraete warn (Gerät mit Problem) ({p['status']})")
check("CP210x" in p["wert"], "Gerät mit Problem im Wert")
check(sum(1 for f in p["fixes"] if f["id"].startswith("pruef:")) == len(liste), "je Gerät „untersuchen“")
check(all(f.get("manuell") for f in p["fixes"]), "untersuchen nicht in „Sichere Punkte beheben“")
check(any("kein Treiber" in x for x in p["details"]), "Problemcode 28 erklärt")

# --- Gerät per Name finden
f = lambda n: (d._geraet_finden(n, liste) or {}).get("name")  # noqa: E731
check(f("Drucker") == "HP OfficeJet Pro 9010", f"„Drucker“ -> HP ({f('Drucker')})")
check(f("meine Kamera") == "Logitech BRIO", f"„Kamera“ -> BRIO ({f('meine Kamera')})")
check(f("Kopfhörer") is None or f("Sony Kopfhörer") == "Sony WH-1000XM4", "„Sony Kopfhörer“ -> Sony")
check(f("ESP") == "Silicon Labs CP210x USB to UART Bridge (COM5)", f"„ESP“ -> CP210x ({f('ESP')})")
check(f("Logitech BRIO") == "Logitech BRIO", "voller Name")
check(f("Kaffeemaschine") is None, "unbekanntes Gerät -> nichts")

# --- Befund: USB-Gerät trennt sich oft, Energiesparen an, Problemcode, Fehler
g = liste[4]
data = {"dev": {"name": g["name"], "klasse": "Ports", "status": "Error", "problem": 28, "present": True},
        "prop": {"DriverVersion": "", "LocationInfo": "Port_#0003.Hub_#0001", "HardwareIds": ["USB\\VID_10C4&PID_EA60&REV_0100"],
                 "LastArrivalDate": iso(jetzt), "LastRemovalDate": iso(jetzt - dt.timedelta(minutes=5))},
        "parent": {"name": "Generischer USB-Hub", "status": "OK"},
        "ev": [{"id": 410, "t": iso(jetzt), "m": "Gerät gestartet"}] * 7 + [{"id": 411, "lv": 2, "t": iso(jetzt), "m": "Gerät hatte ein Problem beim Starten"}],
        "sys": [{"p": "Microsoft-Windows-Kernel-PnP", "id": 219, "t": iso(jetzt), "m": "Treiber konnte nicht geladen werden"}],
        "strom": [True]}
zustand, befund, det, fx = d._geraet_befund(g, data)
txt = " ".join(befund)
print(txt)
ids = [x["id"] for x in fx]
check(zustand == "fehler", f"Zustand fehler ({zustand})")
check("kein Treiber" in txt, "Code 28 im Befund")
check("8× neu angemeldet" in txt or "7× neu angemeldet" in txt, "häufiges Neu-Anmelden erkannt")
check("Stromsparen" in txt, "Energiesparen als Ursache")
check("Systemprotokoll" in txt, "Systemprotokoll-Fehler gezählt")
for k in ("neustart", "strom", "neu", "wu", "suche"):
    check(k in ids, f"Aktion {k}")
check(all(x.get("risiko") and x.get("gefahr") in ("gering", "mittel", "hoch") for x in fx), "alle Aktionen mit Risiko-Hinweis")
check(any("Kabel" in x for x in det), "Tipp: Kabel/Anschluss")

# --- Drucker: Spooler aus, Aufträge hängen, offline
g = liste[0]
zustand, befund, det, fx = d._geraet_befund(g, {"dev": {"name": g["name"], "klasse": "Printer", "status": "OK"}, "spool": "Stopped",
                                                "jobs": [{"n": "Rechnung.pdf", "st": "Error"}], "prn": [{"offline": True}]})
txt = " ".join(befund)
check("Druckdienst" in txt and "Rechnung.pdf" in txt and "offline" in txt, "Drucker: Dienst, Aufträge, offline")
check("spool" in [x["id"] for x in fx], "Drucker: Warteschlange leeren")

# --- Kamera gesperrt, Bluetooth-Dienst aus
z, b, _, fx = d._geraet_befund(liste[5], {"dev": {"klasse": "Camera", "status": "OK"}, "kam": "Deny"})
check("Kamera-Zugriff" in " ".join(b) and "kam" in [x["id"] for x in fx], "Kamera: Datenschutz-Sperre erkannt")
z, b, _, fx = d._geraet_befund(liste[3], {"dev": {"klasse": "Bluetooth", "status": "OK"}, "bt": "Stopped"})
check("Bluetooth-Dienst" in " ".join(b) and "bt" in [x["id"] for x in fx], "Bluetooth: Dienst aus erkannt")
z, b, _, _ = d._geraet_befund(liste[1], {"dev": {"klasse": "HIDClass", "status": "OK"}})
check(z == "ok" and "keine Probleme" in " ".join(b), "gesundes Gerät -> ok")

# --- Befund hängt Aktionen an den Punkt (mit Geräte-ID), Aktionen laufen über den Punkt
d._save(d.LAST_FILE, {"punkte": [p], "_raw": {"geraete": liste}})
r = {"zustand": "fehler", "befund": ["x"], "details": ["y"], "fixes": d._geraet_befund(liste[4], data)[3]}
pt = d._geraet_dyn(liste[4], r)
dyn = [x for x in pt["fixes"] if x.get("dyn")]
check(dyn and all(x["dev"] == liste[4]["id"] and x["id"].startswith("g") for x in dyn), "Aktionen hängen am Punkt (dyn, mit Gerät)")
check(any(x["id"].startswith("pruef:") for x in pt["fixes"]), "„untersuchen“ bleibt am Punkt")
fs = next(x for x in dyn if x["id"].startswith("gsuche"))
res = d._do_geraete("geraete.gsuche", pt, fs, {}, {"geraete": liste})
check(res.get("suche") and "CP210x" in res["suche"], "Suche nach Treiber liefert Suchtext")
try:
    d._do_geraete("geraete.gneustart", pt, {**fs, "dev": "x;del *"}, {}, {})
    check(False, "ungültige Geräte-ID abgelehnt")
except RuntimeError:
    check(True, "ungültige Geräte-ID abgelehnt")
for a in ("dev_reinstall", "dev_power", "dev_scan", "svc_restart"):
    check(a in d.ADMIN_OK, f"Admin-Aktion {a}")
try:
    d._adm_svc_restart({"art": "WinDefend"})
    check(False, "fremder Dienst abgelehnt")
except ValueError:
    check(True, "fremder Dienst abgelehnt")
check(d.VERSION >= 5, "VERSION erhöht")

# --- Sprachweg im Server: Regex (ohne den ganzen Server zu laden)
src = (ROOT / "server" / "hud" / "hud_server.py").read_text(encoding="utf-8")
m = re.search(r"_R_DIAG_DEV = _re\.compile\((.*?)\n\n", src, re.S)
check(bool(m), "Server: _R_DIAG_DEV vorhanden")
if m:
    rx = eval("re.compile(" + m.group(1).replace("_re.", "re."), {"re": re})  # noqa: S307 - eigener Quelltext
    for satz, erw in (("Was ist mit meinem Drucker los?", "Drucker"), ("Untersuche meine Logitech Maus", "Logitech Maus"),
                      ("Warum geht mein Headset nicht?", "Headset"), ("Prüf mal meinen ESP32", "ESP32"),
                      ("Diagnostiziere die angeschlossenen Geräte", "angeschlossenen Geräte")):
        mm = rx.search(satz)
        check(bool(mm) and mm.group(1).lower() == erw.lower(), f"Sprache: „{satz}“ -> {mm.group(1) if mm else None}")
check("@_tool(\"diagnose_geraet\"" in src, "Server: Werkzeug diagnose_geraet")

# --- Echt unter Windows/Linux: Liste + ein Gerät untersuchen (nur lesen)
gl = d.geraete_liste()
print(f"Echte Geräte: {len(gl)}", [x["name"] for x in gl[:10]])
if os.name == "nt":
    check(isinstance(gl, list), "Windows: Geräteliste gelesen")
    if gl:
        r = d.geraet_pruefen(gl[0])
        print("Echtes Gerät:", gl[0]["name"], r["zustand"], r["befund"][:2], r["details"][:3])
        check(r["zustand"] in ("ok", "warn", "fehler") and r["fixes"], "Windows: echtes Gerät untersucht")

print()
print("FEHLER:" if fehler else "Alles gut.", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
