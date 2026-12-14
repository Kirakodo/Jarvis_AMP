"""Gerätediagnose als Gedanke: eine lange Prüfung läuft weiter, auch wenn niemand mehr nachfragt (Fenster zu),
wird nicht doppelt gestartet und erscheint im Menü Gedanken mit Ergebnis.
Aufruf: python tests/diag_gedanke_test.py   Braucht: fastapi, httpx, psutil.
"""
import asyncio
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-diag-gedanke-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "assets").mkdir()
shutil.copy2(ROOT / "server" / "hud" / "assets" / "jarvis_diag.py", tmp / "assets" / "jarvis_diag.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_DIAG_DIR"] = tempfile.mkdtemp(prefix="diag-state-")
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def main():
    h._db_init()
    h._thoughts_init()
    m = h._diag()
    gate = threading.Event()

    def langsam(tief=False):
        m._prog("Prüfe Laufwerke…", 20)
        gate.wait(20)
        m._prog("Fertig", 100)
        return {"titel": "Testgerät", "punkte": [{"id": "x", "bereich": "system", "titel": "X", "status": "warn", "wert": "", "fixes": []}],
                "punktzahl": 97, "zaehler": {"fehler": 0, "warn": 1, "info": 0, "ok": 0}, "zeit": 1.0}
    m.scan = langsam

    r1 = await h.diag_call("server", {"aktion": "scan", "warten": 0.3}, "test")
    check(r1.get("laeuft") and r1.get("job"), f"Prüfung läuft im Hintergrund: {r1}")
    await asyncio.sleep(0.2)
    r2 = await h.diag_call("server", {"aktion": "scan", "warten": 0.3}, "test")
    check(r2.get("job") == r1.get("job"), "Zweiter Start (Fenster neu geöffnet) hängt sich an, statt neu zu starten")
    letzte = await h.diag_call("server", {"aktion": "letzte"}, "test")
    check(any(a["job"] == r1["job"] for a in letzte.get("auftraege") or []), "„letzte“ meldet die laufende Prüfung")
    check(len([k for k in h._diag_follows if r1["job"] in k]) == 1, "Genau ein Gedanke verfolgt die Prüfung")

    await asyncio.sleep(h.BG_SHOW_AFTER + 1)
    t = h._q("SELECT id, text, status FROM tasks WHERE text LIKE 'Gerätediagnose:%' ORDER BY id DESC LIMIT 1", one=True)
    check(t and t["status"] == "denkt", f"Gedanke sichtbar, während das Fenster zu ist: {t}")

    gate.set()  # niemand fragt mehr nach: der Gedanke holt das Ergebnis selbst
    for _ in range(40):
        await asyncio.sleep(0.25)
        t = h._q("SELECT id, text, status, result FROM tasks WHERE text LIKE 'Gerätediagnose:%' ORDER BY id DESC LIMIT 1", one=True)
        if t and t["status"] != "denkt":
            break
    check(t and t["status"] == "fertig" and "97 von 100" in (t["result"] or ""), f"Gedanke fertig mit Ergebnis: {t and dict(t)}")
    check(h._diag_cache.get("server", {}).get("punktzahl") == 97, "Ergebnis liegt für das Fenster bereit")
    check(not h._diag_follows, "Verfolgung aufgeräumt")

    # Beenden im Menü Gedanken bricht die Prüfung ab
    gate.clear()
    r3 = await h.diag_call("server", {"aktion": "scan", "warten": 0.3}, "test")
    await asyncio.sleep(h.BG_SHOW_AFTER + 1)
    job = next((j for j in h._bg_jobs.values() if j.title.startswith("Gerätediagnose")), None)
    check(job is not None, "Zweite Prüfung als Gedanke")
    if job:
        job.user_stop = True
        job.task.cancel()
        await asyncio.sleep(0.5)
        gate.set()
        await asyncio.sleep(0.5)
        e = m.job(r3["job"])
        check(e.get("abgebrochen"), f"Prüfung abgebrochen: {e}")


    # Andere lange Abläufe (Handy-/Windows-/Linux-Tests …): _bg_spawn zeigt sie als Gedanke, „Beenden“ stoppt sanft
    stop = asyncio.Event()
    sauber = []

    async def schleife():
        while not stop.is_set():
            await asyncio.sleep(0.1)
        sauber.append(True)
        return {"meldung": "sauber beendet"}
    inner = h._bg_spawn("Testlauf lang", schleife, stop=stop.set)
    await asyncio.sleep(h.BG_SHOW_AFTER + 0.5)
    job = next((j for j in h._bg_jobs.values() if j.title == "Testlauf lang"), None)
    check(job is not None, "Langer Ablauf erscheint als Gedanke")
    if job:
        h._task_jobs[job.tid].cancel()
        await asyncio.sleep(0.5)
        check(stop.is_set() and sauber and inner.done() and not inner.cancelled(), "„Beenden“ stoppt sanft (Arbeit räumt selbst auf)")
    t2 = h._bg_spawn("Testlauf kurz", lambda: asyncio.sleep(0.1, result={"meldung": "ok"}))
    check((await t2) == {"meldung": "ok"}, "Ergebnis kommt wie bei create_task zurück")


asyncio.run(main())
if fehler:
    print("FEHLER:\n  " + "\n  ".join(fehler))
    sys.exit(1)
print("OK")
