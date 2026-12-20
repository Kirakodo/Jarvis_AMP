"""Gerätediagnose: Bluescreens erklären und nach einem Bluescreen sicher weitermachen
(Sven 19.12.: „Speichertest beim nächsten Neustart“ führte in einen Bluescreen, Jarvis machte danach nicht weiter).
Aufruf: python tests/diag_bsod_test.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
os.environ["JARVIS_DIAG_DIR"] = tempfile.mkdtemp(prefix="diag-bsod-")
sys.path.insert(0, str(ROOT / "server" / "hud" / "assets"))
import jarvis_diag as d  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


# --- Stop-Codes lesen
check(d._stop_code("0x0000001a") == 0x1A, "Stop-Code aus Ereignis-Wert")
check(d._stop_code("Der Computer wurde nach einem schwerwiegenden Fehler neu gestartet. Der Fehlercode war: 0x00000124 (0x0, …)") == 0x124, "Stop-Code aus Meldungstext")

# --- Punkt: RAM-Bluescreens nach dem Speichertest, ohne Ergebnis
mt = time.mktime(time.strptime("2026-12-19T18:00:00", "%Y-%m-%dT%H:%M:%S"))
bs = [{"t": "2026-12-19T18:05:00", "a": ["0x0000001a", "0x41792"], "m": ""}, {"t": "2026-12-12T09:00:00", "a": ["0x00000050"], "m": ""}]
kp = [{"t": "2026-12-19T18:05:10", "bc": 26}, {"t": "2026-12-01T10:00:00", "bc": 0}]
p = d.bsod_punkt(bs, kp, [{"n": "121926-1234-01.dmp", "t": "2026-12-19T18:05:20", "kb": 900}], [], "Gigabyte Technology Co., Ltd. Z390 AORUS PRO-CF", mt)
ids = [f["id"] for f in p["fixes"]]
check(p["id"] == "bsod" and p["status"] == "fehler", "Punkt bsod mit Status Fehler")
check("2 Bluescreen" in p["wert"], f"Anzahl ohne Doppelzählung von Kernel-Power 41: {p['wert']}")
check("MEMORY_MANAGEMENT" in " ".join(p["details"]), "Stop-Code mit Namen in den Details")
check("Absturzdatei" in " ".join(p["details"]), "Absturzdatei aufgeführt")
check("Speichertest" in p["text"] and "RAM oder XMP" in p["text"], "Erklärt: Bluescreen nach dem Speichertest spricht für RAM/XMP")
check({"xmp", "riegel", "memtest"} <= set(ids), f"Behebungen XMP, Riegel, erneuter Test: {ids}")
xmp = next(f for f in p["fixes"] if f["id"] == "xmp")
check(xmp.get("selbst") and "Tweaker" in " ".join(xmp["schritte"]), "XMP als „Du musst selbst“ mit Gigabyte-Weg")
check(any(f["id"].startswith("such:") for f in p["fixes"]), "Lösung suchen zum Stop-Code")

# --- Speichertest-Ergebnis Fehler
p2 = d.bsod_punkt([], [], [], [{"id": 1202, "t": "2026-12-19T18:10:00", "m": "Fehler erkannt"}], "", 0)
check(p2["status"] == "fehler" and "Fehler" in p2["wert"], "Speichertest 1202 = Fehler")
p3 = d.bsod_punkt([], [], [], [{"id": 1201, "t": "2026-12-19T18:10:00", "m": "ok"}], "", 0)
check(p3["status"] == "ok" and "ok" in p3["wert"], "Speichertest 1201 = ok, keine Bluescreens")

# --- Ergebnis-Text nach dem Neustart
tx = d.memtest_text([], [{"t": "2026-12-19T18:05:00", "a": ["0x0000001a"]}], mt)
check("kein Ergebnis" in tx and "0x1a" in tx and "RAM oder XMP" in tx, f"Text nach Bluescreen ohne Ergebnis: {tx}")
check("Keine Speicherfehler" in d.memtest_text([{"id": 1101, "t": "2026-12-19T18:20:00"}], [], mt), "1101 = keine Fehler")
check("FEHLER" in d.memtest_text([{"id": 1102, "t": "2026-12-19T18:20:00"}], [], mt), "1102 = Fehler")
check("kein Ergebnis" in d.memtest_text([{"id": 1201, "t": "2026-12-01T18:20:00"}], [], mt), "altes Ergebnis zählt nicht")

# --- Fortsetzen: Plan-Datei durch Bluescreen leer -> Zweitkopie
plan = {"schritte": [{"punkt": "ram", "fix": "memtest", "name": "Speichertest", "status": "laeuft", "neustart": True, "boot": 1.0, "t": mt}], "wartet": ""}
d._plan_save(plan)
d.PLAN_FILE.write_text("", encoding="utf-8")   # wie nach einem Bluescreen direkt nach dem Schreiben
check(d.plan_get() and d.plan_get()["schritte"][0]["fix"] == "memtest", "Plan aus der Zweitkopie gelesen")
d._boot_time = lambda: time.time()   # seither neu gestartet
check(d._resume_faellig(), "Fortsetzen ist fällig")
r = d.resume_after_boot()
pl = d.plan_get()
check(r is not None and pl["schritte"][0]["status"] == "fertig", "Schritt nach dem Neustart abgeschlossen")
check(pl.get("fertig") or not d._resume_faellig(), "danach nicht noch einmal fällig")
check("abgeschlossen" in d.RESUME_LOG.read_text(encoding="utf-8"), "Protokoll fortsetzen.log geschrieben")

# --- Auswertung scheitert -> trotzdem weiter
d.plan_stop()
d._plan_save({"schritte": [{"punkt": "ram", "fix": "memtest", "name": "Speichertest", "status": "laeuft", "neustart": True, "boot": 1.0, "t": mt}], "wartet": ""})
alt = d._after_boot_result
d._after_boot_result = lambda s: (_ for _ in ()).throw(RuntimeError("PowerShell hängt"))
d.resume_after_boot()
d._after_boot_result = alt
check(d.plan_get()["schritte"][0]["status"] == "fertig", "Fehler beim Auswerten blockiert das Fortsetzen nicht")

# --- Speichertest ohne Plan (Plan ganz weg)
d.plan_stop()
d._save(d.MEMTEST_FILE, {"t": time.time() - 600, "boot": 1.0, "fertig": False})
check(d._resume_faellig(), "Speichertest ohne Plan ist fällig")
r = d.resume_after_boot()
check(r and "Speichertest" in r["meldung"] and (d._load(d.MEMTEST_FILE) or {}).get("fertig"), "Speichertest ohne Plan ausgewertet und gemerkt")

# --- Weiterleitung der Behebungen
check(d._do_bsod("bsod.such", p, {"suche": "x"}, {}, {}).get("suche") == "x", "bsod.such liefert Suche")
check(d._do_bsod("ram.memtest", p, {}, {}, {}) is None, "fremde Schlüssel bleiben unberührt")

# --- 0x9F: Absturzdatei auswerten + Energiesparen (Sven 19.12.: DRIVER_POWER_STATE_FAILURE)
bs9 = [{"t": "2026-12-19T19:00:00", "a": ["0x0000009f"], "m": ""}]
dm = [{"n": "121926-8687-01.dmp", "t": "2026-12-19T19:00:05", "kb": 2951}]
p9 = d.bsod_punkt(bs9, [], dm, [], "Gigabyte Z390 AORUS PRO-CF", 0)
ids9 = [f["id"] for f in p9["fixes"]]
check("dump:121926-8687-01.dmp" in ids9, f"Absturzdatei auswerten angeboten: {ids9}")
check({"energie:pcie", "energie:usb", "treiber"} <= set(ids9), "PCIe-/USB-Energiesparen aus + Treiber-Updates bei 0x9F")
out = """BUGCHECK_CODE:  9f
DRVPOWERSTATE_SUBCODE:  3
IMAGE_NAME:  nvlddmkm.sys
MODULE_NAME: nvlddmkm
FAILURE_BUCKET_ID:  0x9F_3_POWER_DOWN_nvlddmkm!unknown_function
"""
t = d.dump_text(out)
check(t["treiber"] == "NVIDIA-Grafiktreiber" and t["bild"] == "nvlddmkm.sys" and "nvidia.com" in t["text"], f"cdb-Ausgabe verstanden: {t['text']}")
check(d.dump_text("IMAGE_NAME:  pci.sys\n")["treiber"].startswith("PCI"), "pci.sys erkannt")
check(d.dump_text("IMAGE_NAME:  foo123.sys\n")["treiber"] == "Treiber foo123.sys", "unbekannter Treiber mit Dateiname")
p9b = d.bsod_punkt(bs9, [], dm, [], "", 0, {"121926-8687-01.dmp": t})
check("NVIDIA" in p9b["text"] and not any(f["id"].startswith("dump:") for f in p9b["fixes"]), "Ergebnis steht im Punkt, Auswerten nicht doppelt")
check(d._adm_dump_analyse({"n": "../../x.dmp"})["ok"] is False, "Dateiname wird geprüft")
check(d._adm_energie({"key": "x"})["ok"] is False and d._adm_energie({"key": "pcie", "ac": "9"})["ok"] is False, "Energie-Werte werden geprüft")
check("dump_analyse" in d.ADMIN_OK and "energie" in d.ADMIN_OK, "Admin-Aktionen eingetragen")
sb = d._do_bsod("bsod.such", p, {"suche": "x"}, {}, {})
check(sb.get("suche_art") == "fehler", "Lösungssuche als Fehler-Suche, nicht BIOS")
hs_ = (ROOT / "server" / "hud" / "hud_server.py").read_text(encoding="utf-8")
check('if art != "bios":' in hs_ and "Keine inoffiziellen BIOS-Versionen" in hs_, "Server sucht Fehler-Lösungen ohne BIOS-Mods")
check('art: bios ? "bios"' in (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8"), "Fenster schickt die Such-Art")

# --- Jarvis startet nach dem Neustart von selbst (Sven 20.12.: ohne Autostart war Jarvis nach dem Speichertest nicht offen)
d.HOME = Path(tempfile.mkdtemp(prefix="diag-home-"))
lp = d.HOME / ".openjarvis" / "launcher"
lp.mkdir(parents=True)
check(d._jarvis_start_cmd() == "", "ohne Starter kein Befehl")
(lp / "start-jarvis-remote.ps1").write_text("x", encoding="utf-8")
check("start-jarvis-remote.ps1" in d._jarvis_start_cmd() and "--headless" in d._jarvis_start_cmd(), "Starter ohne Fenster")
(lp / "jarvis.exe").write_text("x", encoding="utf-8")
check(d._jarvis_start_cmd().endswith('jarvis.exe"'), "jarvis.exe bevorzugt")
gerufen = []
d.nach_neustart_starten = lambda: gerufen.append(1) or True
d.admin_call = lambda *a, **k: {"ok": True, "meldung": "geplant", "neustart": True}
d._memtest_planen()
check(gerufen, "Speichertest planen trägt Jarvis für den Start nach dem Neustart ein")
src = (ROOT / "server" / "hud" / "assets" / "jarvis_diag.py").read_text(encoding="utf-8")
check('s["boot"] = _boot_time()\n                nach_neustart_starten()' in src, "jeder Neustart-Schritt im Plan trägt Jarvis ein")
check("RunOnce" in src, "über RunOnce (einmalig, kein dauerhafter Autostart)")

# --- HUD: Bild für RAM-Riegel
html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
check("RAM-Riegel mit Halteclips" in html, "HUD hat Bild „ram“")
hs = (ROOT / "server" / "hud" / "hud_server.py").read_text(encoding="utf-8")
check("for warte in (25, 65, 210, 600)" in hs, "Server versucht das Fortsetzen mehrfach")

print("\n" + ("Alles gut." if not fehler else f"{len(fehler)} Fehler"))
sys.exit(1 if fehler else 0)
