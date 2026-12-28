"""Gerätediagnose: hängende Admin-Reparaturen werden erkannt (Sven 28.12.: „Uhrzeit jetzt abgleichen“ stand 10 Minuten bei 98 %).
Aufruf: python tests/diag_haenger_test.py
"""
import json
import os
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
os.environ["JARVIS_DIAG_DIR"] = tempfile.mkdtemp(prefix="diag-haenger-")
sys.path.insert(0, str(ROOT / "server" / "hud" / "assets"))
import jarvis_diag as d  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + str(text)[:300], flush=True)
    if not ok:
        fehler.append(str(text)[:300])


# --- Befehl mit Kindprozess, der die Ausgabe offen hält (wie net.exe -> net1.exe): _run kommt trotzdem zurück
KIND = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(40)']); time.sleep(40)"
t0 = time.time()
code, out = d._run([sys.executable, "-c", KIND], 2)
check(code == 124 and time.time() - t0 < 25, f"Zeitüberschreitung trotz Kindprozess: {code} nach {time.time() - t0:.1f} s")
t0 = time.time()
code, out = d._run_pct([sys.executable, "-c", KIND], 2, lambda v: None)
check(code == 124 and time.time() - t0 < 25, f"Auch ohne jede Ausgabe (DISM/sfc): {code} nach {time.time() - t0:.1f} s")
check(d._run([sys.executable, "-c", "print('hallo')"], 20) == (0, "hallo"), "Normaler Befehl unverändert")
check(d._run([sys.executable, "-c", "print(input())"], 20, inp="ja\n") == (0, "ja"), "Eingabe unverändert")

if os.name == "nt" and d._is_admin():  # echter Abgleich auf dem Windows-Runner: Ergebnis egal, aber er muss zurückkommen
    t0 = time.time()
    r = d._adm_zeit({})
    check((r.get("ok") or r.get("fehler")) and time.time() - t0 < 130, f"Echter Uhrzeit-Abgleich nach {time.time() - t0:.0f} s: {r}")

# --- Admin-Helfer nachgestellt
_run_echt, _exec_echt = d._run, d._admin_exec
d.IS_WIN, d._is_admin = True, lambda: False
d.ADMIN_DIR = Path(tempfile.mkdtemp(prefix="helfer-"))
ordner = d.ADMIN_DIR / "auftraege"
ordner.mkdir()
d.admin_status = lambda: {"admin": False, "helfer": True, "aktuell": True, "version": d.VERSION}
d.ADMIN_TAKT, d.ADMIN_START_S, d.ADMIN_STILL_S = 0.1, 3, 4
rufe = []
beim_start = {"fn": lambda: None}


def schtasks(cmd, timeout=30, **k):
    rufe.append(cmd[1])
    if cmd[1] == "/run":
        beim_start["fn"]()
    return 0, ""


d._run = schtasks
d._save(d.LAST_FILE, {"punkte": [{"id": "start", "status": "warn", "fixes": [d.F("zeit", "Uhrzeit jetzt abgleichen", "gering", "x", "Keins.", "", admin=True, dauer="10–60 Sekunden")]}],
                      "version": d.VERSION})


def beheben(warten=30):
    rufe.clear()
    t = time.time()
    return d.handle({"aktion": "beheben", "punkt": "start", "fix": "zeit", "warten": warten}), time.time() - t


# 1. Helfer fängt nie an
r, s = beheben()
check("nicht angefangen" in r.get("fehler", "") and s < 20, f"Helfer startet nicht -> Meldung nach {s:.1f} s: {r}")
check(rufe == ["/run", "/end", "/run"], f"Vorher einmal beendet und neu gestartet: {rufe}")
check(not list(ordner.iterdir()), "Alter Auftrag zurückgezogen (läuft später nicht nach)")


# 2. Helfer hängt noch an altem Lauf, nach dem Beenden klappt es
def erst_nach_ende():
    if "/end" in rufe:
        threading.Thread(target=d._run_job_dir, args=(ordner,), daemon=True).start()


d._admin_exec = lambda a, g: {"ok": True, "meldung": "Uhrzeit abgeglichen."}
beim_start["fn"] = erst_nach_ende
r, s = beheben()
check(r.get("ok") and r.get("meldung") == "Uhrzeit abgeglichen.", f"Hängender alter Helfer wird abgelöst: {r}")
check(not list(ordner.iterdir()), "Auftragsordner danach leer")


# 3. Helfer nimmt an und stirbt mittendrin
def stirbt():
    for f in ordner.glob("*.auftrag.json"):
        f.with_name(f.name.replace(".auftrag.json", ".lebt")).write_text("1")
        f.unlink()


beim_start["fn"] = stirbt
r, s = beheben()
check("mittendrin aufgehört" in r.get("fehler", "") and s < 20, f"Helfer stirbt -> Meldung nach {s:.1f} s: {r}")
for f in ordner.iterdir():
    f.unlink()

# 4. Lange, aber lebendige Reparatur wird nicht abgebrochen; eine zweite stellt sich an
frei = threading.Event()
d._admin_exec = lambda a, g: (frei.wait(30), {"ok": True, "meldung": "fertig"})[1]
sperre = threading.Lock()


def helfer():
    def lauf():
        with sperre:  # Windows: nur eine Instanz, weitere warten
            d._run_job_dir(ordner)
    threading.Thread(target=lauf, daemon=True).start()


beim_start["fn"] = helfer
r1, _ = beheben(0.5)
time.sleep(1)
r2, _ = beheben(0.5)
time.sleep(9)
j1, j2 = d.job(r1["job"]), d.job(r2["job"])
check(j1.get("laeuft"), f"Lebendige lange Reparatur läuft weiter: {j1}")
check(j2.get("laeuft") and "andere Reparatur" in j2.get("schritt", "") and "/end" not in rufe, f"Zweite wartet sichtbar, beendet die erste nicht: {j2}")

# 5. Abbrechen
d.handle({"aktion": "abbrechen", "id": r2["job"]})
time.sleep(1)
j2 = d.job(r2["job"])
check(j2.get("fehler", "").startswith("Abgebrochen"), f"Abbrechen wirkt sofort: {j2}")
check(not list(ordner.glob("*.auftrag.json")), "Abgebrochener Auftrag zurückgezogen")
frei.set()
for _ in range(60):
    if not d.job(r1["job"]).get("laeuft"):
        break
    time.sleep(0.2)
check(d.job(r1["job"]).get("ok"), "Erste Reparatur normal fertig")

# 6. Abbrechen im Plan: der nächste Schritt startet nicht
frei.clear()
n = []
d._admin_exec = lambda a, g: (n.append(a), frei.wait(30), {"ok": True, "meldung": "fertig"})[2]
d._save(d.LAST_FILE, {"punkte": [{"id": i, "titel": i, "status": "warn", "fixes": [d.F("zeit", "Uhrzeit", "gering", "x", "Keins.", "", admin=True)]} for i in ("start", "start:2")], "version": d.VERSION})
r = d.handle({"aktion": "plan", "warten": 1, "schritte": [{"punkt": "start", "fix": "zeit"}, {"punkt": "start:2", "fix": "zeit"}]})
d.handle({"aktion": "abbrechen", "id": r["job"]})
time.sleep(1.5)
j = d.job(r["job"])
check("abgebrochen" in j.get("fehler", "") and [x["status"] for x in j["plan"]["schritte"]] == ["fehler", "offen"] and len(n) == 1, f"Plan stoppt nach dem Abbrechen: {json.dumps(j, ensure_ascii=False)[:250]}")
frei.set()

# 7. Windows-Abfrage: anderer Fehler als „abgelehnt“ meldet sich sofort
d.admin_status = lambda: {"admin": False, "helfer": False}
d._uac_run = lambda *a, **k: 5
r, s = beheben()
check("Code 5" in r.get("fehler", "") and s < 3, f"Admin-Schritt nicht startbar -> sofort Meldung: {r}")

# 8. Abgleich selbst: Fehler kommen als Fehler an, nicht als grüner Haken
for start, w32, wort in (((2, "Systemfehler 1058 aufgetreten."), (1, ""), "ausgeschaltet"), ((0, ""), (124, "Zeitüberschreitung"), "nicht geantwortet"), ((0, ""), (1, "Fehler X"), "Fehler X")):
    d._run = lambda cmd, t=30, a=start, b=w32: a if cmd[0] == "net" else b
    r = d._adm_zeit({})
    check(wort in r.get("fehler", "") and not r.get("ok"), f"Abgleich-Fehler verständlich: {r}")

print()
print("FEHLER:" if fehler else "Alles gut.", *fehler, sep="\n  ")
sys.stdout.flush()
os._exit(1 if fehler else 0)
