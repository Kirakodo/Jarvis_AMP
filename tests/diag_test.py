"""Gerätediagnose: Scan muss auf Windows und Linux laufen und sauber aufgebaute Punkte liefern.

Prüft ausserdem den Papierkorb-Weg (Datei landet im Papierkorb, nicht endgültig gelöscht).
Aufruf: python tests/diag_test.py
"""
import json
import os
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("JARVIS_DIAG_DIR", tempfile.mkdtemp(prefix="diag-state-"))
sys.path.insert(0, str(ROOT / "server" / "hud" / "assets"))
import jarvis_diag as d  # noqa: E402

fehler = []
r = d.scan(False)
punkte = r.get("punkte") or []
print(f"{r.get('titel')} | {r.get('os')} | Admin: {r.get('admin')} | {len(punkte)} Punkte")
for p in punkte:
    print(f"  [{p.get('status'):6}] {p.get('id'):22} {p.get('titel')} -> {p.get('wert')}")
    for k in ("id", "bereich", "titel", "status", "fixes"):
        if k not in p:
            fehler.append(f"{p.get('id')}: Feld {k} fehlt")
    if p.get("status") not in ("ok", "info", "warn", "fehler"):
        fehler.append(f"{p.get('id')}: Status {p.get('status')}")
    for f in p.get("fixes") or []:
        for k in ("id", "name", "gefahr", "risiko"):
            if not f.get(k):
                fehler.append(f"{p.get('id')}/{f.get('id')}: {k} fehlt (Risiko-Hinweis Pflicht)")
        if f.get("gefahr") not in ("gering", "mittel", "hoch"):
            fehler.append(f"{p.get('id')}/{f.get('id')}: Gefahr {f.get('gefahr')}")
if len(punkte) < 6:
    fehler.append(f"nur {len(punkte)} Punkte")
ids = {p.get("id") for p in punkte}
for muss in ("ram", "space", "junk", "upd", "os") + (("bios", "disk:", "drv", "sfc", "start", "shell") if os.name == "nt" else ()):
    if muss.endswith(":"):
        if not any(i.startswith(muss) for i in ids):
            fehler.append(f"Punkt {muss}* fehlt")
        continue
    if muss not in ids:
        fehler.append(f"Punkt {muss} fehlt")
json.dumps(r, ensure_ascii=False)

# Hohes Risiko ohne Bestätigung muss abgelehnt werden
hoch = next(((p["id"], f["id"]) for p in punkte for f in p.get("fixes") or [] if f.get("gefahr") == "hoch"), None)
if hoch:
    res = d.fix(hoch[0], hoch[1], {})
    print("Hohes Risiko ohne Häkchen:", res)
    if res.get("ok"):
        fehler.append("hohes Risiko lief ohne Bestätigung")

# Papierkorb
tmp = Path(tempfile.mkdtemp(prefix="diag-papierkorb-")) / "jarvis-diag-test.txt"
tmp.write_text("Jarvis Diagnose Test\n", encoding="utf-8")
res = d.recycle([str(tmp)], False)
print("Papierkorb:", res)
if res.get("frage_endgueltig"):
    print("  (Papierkorb hier zu klein/aus, Rückfrage kam wie gewollt)")
elif not res.get("ok") or tmp.exists():
    fehler.append(f"Papierkorb: {res}")

# Lange Aufträge: zweiter Start hängt sich an den laufenden an, "letzte" zeigt ihn, Fertiges bleibt abrufbar, Abbrechen greift
import threading  # noqa: E402
import time  # noqa: E402

gate = threading.Event()


def _lang():
    d._prog("Schritt A", 10)
    gate.wait(10)
    d._prog("Schritt B", 60)
    return {"ok": True, "meldung": "fertig"}


a1 = d._bg(_lang, 0.2, "scan", "Prüfung")
a2 = d.handle({"aktion": "scan", "warten": 0.2})
lauf = d.handle({"aktion": "letzte"}).get("auftraege") or []
print("Auftrag:", a1, "| zweiter Start:", a2, "| laufend:", lauf)
if not a1.get("laeuft") or a2.get("job") != a1.get("job") or not a2.get("schon"):
    fehler.append(f"zweite Prüfung startete neu statt anzuhängen: {a1} / {a2}")
if not any(x["job"] == a1.get("job") and x["schritt"] == "Schritt A" for x in lauf):
    fehler.append(f"letzte zeigt laufende Prüfung nicht: {lauf}")
gate.set()
time.sleep(0.3)
e1, e2 = d.job(a1["job"]), d.job(a1["job"])
if e1.get("meldung") != "fertig" or e2.get("meldung") != "fertig":
    fehler.append(f"fertiger Auftrag nicht zweimal abrufbar: {e1} / {e2}")
gate.clear()
b = d._bg(_lang, 0.2, "beheben", "x")
d.handle({"aktion": "abbrechen", "id": b["job"]})
gate.set()
time.sleep(0.3)
eb = d.job(b["job"])
print("Abgebrochen:", eb)
if not eb.get("abgebrochen"):
    fehler.append(f"Abbrechen griff nicht: {eb}")

# Jeder Problem-Punkt mit Aktionen: Speicherplatz bietet Aufräumen an, „Größte Ordner“ liefert Aktionen je Ordner
sp = next((p for p in punkte if p["id"] == "space"), None)
if not sp or not any(f["id"] == "temp" for f in sp.get("fixes") or []):
    fehler.append(f"Speicherplatz ohne Aufräum-Aktion: {sp and [f['id'] for f in sp['fixes']]}")
ram = next((p for p in punkte if p["id"] == "ram"), None)
if not ram or not any(f["id"] == "top" for f in ram.get("fixes") or []):
    fehler.append("Arbeitsspeicher ohne „Programme zeigen“")
fake = Path(tempfile.mkdtemp(prefix="diag-home-"))
(fake / ".cache" / "x").mkdir(parents=True)
(fake / ".cache" / "x" / "gross.bin").write_bytes(b"0" * (60 * 1024 * 1024))
(fake / "Downloads").mkdir()
alt = fake / "Downloads" / "alt.bin"
alt.write_bytes(b"0" * (60 * 1024 * 1024))
os.utime(alt, (time.time() - 40 * 86400, time.time() - 40 * 86400))
(fake / "Downloads" / "neu.txt").write_text("neu", encoding="utf-8")
d.HOME = fake
rb = d.fix("space", "big", {"bestaetigt": True})
ids = [f["id"] for f in (rb.get("punkt") or {}).get("fixes") or []]
print("Größte Ordner:", rb.get("meldung"), ids)
if "clean:.cache" not in ids or "old:Downloads" not in ids:
    fehler.append(f"Größte Ordner ohne Aktionen je Ordner: {ids}")
rc = d.fix("space", "clean:.cache", {"bestaetigt": True})
print("Cache leeren:", rc.get("meldung"))
if (fake / ".cache" / "x").exists() and not rc.get("frage_endgueltig"):
    fehler.append(f"Cache nicht geleert: {rc}")
ro = d.fix("space", "old:Downloads", {"bestaetigt": True})
print("Downloads alt:", ro.get("meldung"))
if not ro.get("frage_endgueltig") and (alt.exists() or not (fake / "Downloads" / "neu.txt").exists()):
    fehler.append(f"Downloads-Aufräumen falsch: {ro}")
rt = d.fix("ram", "top", {"bestaetigt": True})
print("Programme:", rt.get("details"))
if not any(f["id"].startswith("kill:") for f in (rt.get("punkt") or {}).get("fixes") or []):
    fehler.append(f"Programme ohne Beenden-Aktion: {rt}")
import subprocess as _sp  # noqa: E402
schlaf = _sp.Popen(["sleep", "300"]) if os.name != "nt" else _sp.Popen(["ping", "-n", "300", "127.0.0.1"], stdout=_sp.DEVNULL)
time.sleep(0.5)
name = "sleep" if os.name != "nt" else "PING.EXE"
d._set_dyn("ram", [d.F(f"kill:{schlaf.pid}", "test", "mittel", "x", "x", "", pid=schlaf.pid, prog=name)])
rk = d.fix("ram", f"kill:{schlaf.pid}", {"bestaetigt": True})
time.sleep(0.5)
print("Beenden:", rk)
if schlaf.poll() is None:
    schlaf.kill()
    fehler.append(f"Programm wurde nicht beendet: {rk}")

# --- Admin-Helfer merkt sich die Einrichtung + Windows-Update installiert die angezeigten Updates wirklich
_echt = (d.IS_WIN, d.admin_status, d._psj, d._wu_uso, d._setup_admin_elevated, d._run_job_dir)
try:
    d.IS_WIN = True
    d.admin_status = lambda: {"admin": False, "helfer": True, "aktuell": True, "version": d.VERSION}
    lz = d.handle({"aktion": "letzte"})
    if not (lz.get("adminhelfer") or {}).get("helfer"):
        fehler.append(f"letzte zeigt alten Admin-Helfer-Stand: {lz.get('adminhelfer')}")
    d._status_merken(d.admin_status())
    if not (d._load(d.LAST_FILE) or {}).get("adminhelfer", {}).get("helfer"):
        fehler.append("Admin-Helfer-Stand wird nicht in letzte.json nachgezogen")
    if d._kbs({"kbs": ["890830", "KB5034441", "x; rm", ""]}) != ["890830", "5034441"]:
        fehler.append(f"KB-Filter: {d._kbs({'kbs': ['890830', 'KB5034441', 'x; rm', '']})}")
    gesehen = {}
    d._psj = lambda ps, t=60: (gesehen.setdefault("ps", ps), {"n": 0, "gefunden": 0})[1]
    d._wu_uso = lambda kbs, wait=0: (gesehen.setdefault("uso", kbs), {"ok": True, "meldung": "Windows Update hat das Update installiert."})[1]
    w = d._adm_wu_install({"art": "software", "kbs": ["890830"]})
    if "'890830'" not in gesehen.get("ps", "") or gesehen.get("uso") != ["890830"] or not w.get("ok"):
        fehler.append(f"Update nicht gezielt/kein Ausweichweg: {w} {gesehen.get('uso')}")
    d._psj = lambda ps, t=60: {"n": 0, "err": "Zugriff verweigert", "hr": "0x80070005"}
    w = d._adm_wu_install({"art": "software"})
    if w.get("ok") or "0x80070005" not in w.get("meldung", ""):
        fehler.append(f"Update-Fehler wird verschluckt: {w}")
    aufrufe = []
    d._setup_admin_elevated = lambda u, e=False: (aufrufe.append(("setup", u)), {"ok": True})[1]
    d._run_job_dir = lambda f: aufrufe.append(("job", str(f)))
    d._main(["--setup-admin", "sven", "--admin-job", "ordner"])
    if aufrufe != [("setup", "sven"), ("job", "ordner")]:
        fehler.append(f"Erneuern + Auftrag in einer Abfrage: {aufrufe}")
    print("Admin-Helfer/Updates: geprüft")
finally:
    d.IS_WIN, d.admin_status, d._psj, d._wu_uso, d._setup_admin_elevated, d._run_job_dir = _echt

# --- Fortschritt mit Prozent + Restzeit
if abs(d._dauer_s("10–25 Minuten") - 1050) > 1 or abs(d._dauer_s("30 Minuten bis 3 Stunden") - 6300) > 1:
    fehler.append(f"Dauer schätzen: {d._dauer_s('10–25 Minuten')} {d._dauer_s('30 Minuten bis 3 Stunden')}")
_jv = d._job_view({"start": time.time() - 600, "dauer_s": 1050, "p": 0})
if not (40 <= _jv["p"] <= 60 and 400 <= (_jv["rest"] or 0) <= 500):
    fehler.append(f"Schätzung Prozent/Restzeit: {_jv}")
_jv = d._job_view({"start": time.time() - 600, "dauer_s": 1050, "p": 40})
if _jv["p"] != 40 or not 850 <= (_jv["rest"] or 0) <= 950:
    fehler.append(f"Echter Fortschritt: {_jv}")
_pz = []
d._run_pct([sys.executable, "-c", "import sys,time\nfor v in (10,45.5,100):\n print(f'[== {v}% ==]', end='\\r', flush=True); time.sleep(0.1)"], 30, _pz.append)
if _pz[-1:] != [100.0]:
    fehler.append(f"Prozent mitlesen: {_pz}")

if fehler:
    print("FEHLER:\n  " + "\n  ".join(fehler))
    sys.exit(1)
print("OK")
