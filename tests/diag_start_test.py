"""Gerätediagnose: Punkte „Windows-Start (UEFI-Startmenü)“ und „Taskleiste und Desktop-Symbole“.

Sven (19.12.): PC landet manchmal im UEFI-Startmenü, Taskleiste und Desktop-Symbole verschieben sich.
Prüft die Auswertung mit nachgebauten Daten (bcdedit deutsch/englisch, Ereignisse, Bildschirme),
ohne am Rechner etwas zu ändern. Aufruf: python tests/diag_start_test.py
"""
import datetime as dt
import os
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
os.environ["JARVIS_DIAG_DIR"] = tempfile.mkdtemp(prefix="diag-start-")
sys.path.insert(0, str(ROOT / "server" / "hud" / "assets"))
import jarvis_diag as d  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


BCD_EN = """
Firmware Boot Manager
---------------------
identifier              {fwbootmgr}
displayorder            {6a1c2b3d-0000-11ee-9a00-806e6f6e6963}
                        {bootmgr}
                        {7b2c3d4e-0000-11ee-9a00-806e6f6e6963}
timeout                 1

Windows Boot Manager
--------------------
identifier              {bootmgr}
device                  partition=\\Device\\HarddiskVolume1
path                    \\EFI\\Microsoft\\Boot\\bootmgfw.efi
description             Windows Boot Manager

Firmware Application (101fffff)
-------------------------------
identifier              {6a1c2b3d-0000-11ee-9a00-806e6f6e6963}
description             UEFI: SanDisk USB 1.00

Firmware Application (101fffff)
-------------------------------
identifier              {7b2c3d4e-0000-11ee-9a00-806e6f6e6963}
description             Windows Boot Manager
"""

BCD_DE = """
Firmware-Start-Manager
----------------------
Bezeichner              {fwbootmgr}
Anzeigereihenfolge      {bootmgr}
                        {6a1c2b3d-0000-11ee-9a00-806e6f6e6963}
Timeout                 1

Windows-Start-Manager
---------------------
Bezeichner              {bootmgr}
device                  partition=\\Device\\HarddiskVolume1
Beschreibung            Windows Boot Manager

Firmwareanwendung (101fffff)
----------------------------
Bezeichner              {6a1c2b3d-0000-11ee-9a00-806e6f6e6963}
Beschreibung            UEFI: PXE IPv4 Realtek
"""

# --- bcdedit lesen (englisch + deutsch)
fw = d.bcd_firmware(BCD_EN)
check([x["name"] for x in fw] == ["UEFI: SanDisk USB 1.00", "Windows Boot Manager", "Windows Boot Manager"], f"englisch: Reihenfolge {[x['name'] for x in fw]}")
check([x["windows"] for x in fw] == [False, True, True], "englisch: Windows-Einträge erkannt")
fw = d.bcd_firmware(BCD_DE)
check([x["name"] for x in fw] == ["Windows Boot Manager", "UEFI: PXE IPv4 Realtek"], f"deutsch: Reihenfolge {[x['name'] for x in fw]}")
check(d.bcd_firmware("Zugriff verweigert") == [], "ohne Admin: leere Liste")
check(d._re_status("Windows RE status:         Disabled") == "aus", "WinRE aus (englisch)")
check(d._re_status("Windows RE-Status:         Enabled") == "an", "WinRE an (deutsch)")

jetzt = dt.datetime.now()
iso = lambda x: x.strftime("%Y-%m-%dT%H:%M:%S")  # noqa: E731

# --- Start: USB vorne + doppelter Boot Manager + leere BIOS-Batterie + Stromausfälle + Schnellstart
b = {"fast": 1, "esp": [{"disk": 0}, {"disk": 1}], "dsk": [{"nr": 0, "name": "Samsung 980", "boot": True, "bus": "NVMe"}, {"nr": 1, "name": "WD Blue", "bus": "SATA"},
                                                             {"nr": 2, "name": "SanDisk Ultra", "bus": "USB"}],
     "kp41": [{"t": iso(jetzt), "bc": 0}, {"t": iso(jetzt), "bc": 0}, {"t": iso(jetzt), "bc": 0}], "e6008": [{"t": iso(jetzt)}],
     "bt": [{"typ": 1}, {"typ": 1}, {"typ": 0}],
     "uhr": [{"t": iso(jetzt), "alt": "2009-01-01T00:00:10", "neu": iso(jetzt)}, {"t": iso(jetzt), "alt": iso(jetzt), "neu": iso(jetzt + dt.timedelta(seconds=3))}],
     "bp": [{"ms": 42000}]}
p = d._start_point(b, {"fw": BCD_EN, "re": "Windows RE status: Disabled"})
fx = {f["id"]: f for f in p["fixes"]}
print(p["wert"], "|", p["text"][:300])
check(p["status"] == "fehler", f"Start: Status fehler ({p['status']})")
check("BIOS-Batterie" in p["text"] and "CR2032" in p["rat"], "Start: leere BIOS-Batterie erkannt (Uhr-Sprung 2009)")
check("nicht an erster Stelle" in p["text"], "Start: USB vor Windows erkannt")
check("2 Einträge „Windows Boot Manager“" in p["text"], "Start: doppelter Boot Manager erkannt")
check("Laufwerk 0" in p["text"] and "Laufwerk 1" in p["text"], "Start: zwei EFI-Partitionen erkannt")
check("SanDisk Ultra" in p["text"], "Start: USB-Laufwerk beim Start erkannt")
check("WinRE" in p["text"], "Start: WinRE aus erkannt")
for k in ("first", "bcdboot", "fast", "reon", "zeit", "memtest", "uefi"):
    check(k in fx, f"Start: Aktion {k} angeboten")
for f in p["fixes"]:
    check(f.get("risiko") and f.get("gefahr") in ("gering", "mittel", "hoch"), f"Start/{f['id']}: Risiko-Hinweis")
check(any("Schnellstart" in x and "2 von 3" in x for x in p["details"]), "Start: Schnellstart-Anteil in den Details")

# --- Start: alles gut (Admin-Daten da)
p = d._start_point({"fast": 0, "esp": [{"disk": 0}], "dsk": [{"nr": 0, "name": "SSD", "boot": True, "bus": "NVMe"}]}, {"fw": BCD_DE, "re": "Windows RE-Status: Enabled"})
check(p["status"] == "ok", f"Start: sauber -> ok ({p['status']}, {p['text']})")
check([f["id"] for f in p["fixes"]] == ["uefi"], f"Start: sauber -> nur BIOS-Setup ({[f['id'] for f in p['fixes']]})")

# --- Start: ohne Admin -> Hinweis + Auslesen anbieten
p = d._start_point({"fast": 0}, None)
check(p["status"] == "info" and any(f["id"] == "lesen" for f in p["fixes"]), "Start: ohne Admin -> Info + „auslesen“")

# --- Taskleiste/Desktop: zwei Monitore über DP, Treiber-Neustarts, Explorer-Abstürze, Fences, automatisch anordnen
s = {"mon": [{"name": "DELL U2720Q", "inst": "A", "aktiv": True}, {"name": "LG 27GL850", "inst": "B", "aktiv": True}],
     "conn": [{"inst": "A", "tech": 10}, {"inst": "B", "tech": 5}],
     "scr": [{"name": "\\\\.\\DISPLAY1", "prim": True, "x": 0, "y": 0, "w": 3840, "h": 2160}, {"name": "\\\\.\\DISPLAY2", "prim": False, "x": 3840, "y": 0, "w": 2560, "h": 1440}],
     "gpu": [{"name": "NVIDIA GeForce RTX 3070", "ver": "31.0.15.1694", "datum": "2022-06-01T00:00:00"}],
     "tdr": [{"t": iso(jetzt)}], "gpuerr": [{"t": iso(jetzt), "p": "nvlddmkm", "id": 153}],
     "exp": [{"t": iso(jetzt), "id": 1000, "mod": "Windows.UI.Xaml.dll"}, {"t": iso(jetzt), "id": 1002, "mod": ""}],
     "ffl": 0x40200225, "mm": 1, "dpi": [0, 2], "tools": ["Stardock Fences 5"]}
p = d._shell_point(s)
fx = {f["id"]: f for f in p["fixes"]}
print(p["wert"], "|", p["text"][:300])
check(p["status"] == "warn", f"Taskleiste: Status warn ({p['status']})")
check("2 Bildschirme" in p["text"] and "DisplayPort" in p["text"], "Taskleiste: Monitore + DisplayPort erkannt")
check("Grafiktreiber" in p["text"] and "2×" in p["text"], "Taskleiste: Grafiktreiber-Abstürze gezählt")
check("Explorer" in p["text"] and "Windows.UI.Xaml.dll" in p["text"], "Taskleiste: Explorer-Abstürze mit Auslöser")
check("Fences" in p["text"], "Taskleiste: Fences erkannt")
check("automatisch anordnen" in p["text"], "Taskleiste: automatisch anordnen erkannt")
check("Skalierung" in p["text"], "Taskleiste: unterschiedliche Skalierung erkannt")
for k in ("save", "auto", "explorer", "gpu", "sfc", "display"):
    check(k in fx, f"Taskleiste: Aktion {k} angeboten")
check("load" not in fx, "Taskleiste: ohne Sicherung kein „zurückholen“")
check(all(fx[k].get("manuell") for k in ("auto", "explorer", "display")), "Taskleiste: Explorer-Neustarts nicht in „Sichere Punkte beheben“")
check(any("Anschluss DisplayPort" in x for x in p["details"]) and any("älter als 2 Jahre" in x for x in p["details"]), "Taskleiste: Details (Anschluss, alter Treiber)")

# --- Sicherung vorhanden -> „zurückholen“ (manuell, nicht automatisch)
bid = d._backup_new("Anordnung Desktop-Symbole + Taskleiste", "desktop", {"keys": d._SHELL_KEYS})
(d.BACKUP_DIR / bid / "reg1.reg").write_text("Windows Registry Editor Version 5.00\r\n", encoding="utf-16")
p = d._shell_point({"mon": [{"inst": "A"}], "ffl": 0x40200224})
fx = {f["id"]: f for f in p["fixes"]}
check(p["status"] == "ok", f"Taskleiste: ein Monitor, nichts los -> ok ({p['status']})")
check("load" in fx and fx["load"].get("bid") == bid and fx["load"].get("manuell"), "Taskleiste: Sicherung -> „zurückholen“ (manuell)")

# --- Admin-Aktionen sind freigegeben, Sicherungsdateien nur aus dem Sicherungsordner
for a in ("boot_info", "bcd_export", "bcd_import", "boot_first", "bcdboot", "fast_off", "re_on", "zeit"):
    check(a in d.ADMIN_OK, f"Admin-Aktion {a} vorhanden")
try:
    d._arg_backup_file({"datei": str(Path(tempfile.gettempdir()) / "x.bcd")}, ".bcd")
    check(False, "bcd-Datei außerhalb der Sicherungen abgelehnt")
except ValueError:
    check(True, "bcd-Datei außerhalb der Sicherungen abgelehnt")
check(d.VERSION >= 4, "VERSION erhöht (Admin-Helfer erneuert sich)")

# --- Unter Windows: echte Daten lesen (nur lesen) und Punkte bauen
if os.name == "nt":
    raw = d._psj(d._SB_PS, 120) or {}
    print("Echte Daten:", {k: (len(v) if isinstance(v, list) else v) for k, v in raw.items()})
    check(isinstance(raw, dict) and "dsk" in raw, "Windows: Start-/Taskleisten-Daten gelesen")
    for fn in (d._start_point, d._shell_point):
        p = fn(raw, None) if fn is d._start_point else fn(raw)
        print(f"  [{p['status']}] {p['titel']} -> {p['wert']}")

print()
print("FEHLER:" if fehler else "Alles gut.", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
