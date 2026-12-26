"""Gedanken mit Fortschritt und Restzeit, OneDrive-Gesamtstand, und: der Server bleibt beim Lernen großer Dokumente bedienbar
(vorher las jeder neue Eintrag das ganze Gedächtnis, das Fenster „Gedanken“ blieb bei „Lade…“ stehen).
OneDrive ist nachgestellt. Aufruf: python tests/gedanken_fortschritt_test.py   Braucht: fastapi, httpx, psutil.
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-fort-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_DATA_DIR"] = str(tmp / "data")
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def liste():
    return json.loads((await h.tasks_list(60)).body)


def restzeit():
    f = h._Fort()
    jetzt = [1000.0]
    echt = h.time.monotonic
    h.time.monotonic = lambda: jetzt[0]
    try:
        f = h._Fort()
        f.set(0, 10, "Dateien")
        check(f.rest() is None, "Ohne Messung keine erfundene Restzeit")
        for i in range(1, 5):
            jetzt[0] += 30
            f.set(i, 10, "Dateien")
        check(abs(f.rest() - 180) < 1, f"4 von 10 in je 30 s: noch 180 s ({f.rest()})")
        jetzt[0] += 20
        check(abs(f.rest() - 160) < 1, f"Restzeit läuft zwischen zwei Meldungen herunter ({f.rest()})")
        jetzt[0] += 600
        check(f.rest() > 180, f"Hängt eine Datei, steigt die Restzeit statt auf 0 zu laufen ({f.rest():.0f})")
        f.set(5, 10, "Dateien")
        vor = f.rest()
        f.pause(True)
        jetzt[0] += 5000
        f.pause(False)
        check(abs(f.rest() - vor) < 1, "Pause zählt nicht mit")
        f.set(1, 10, "Dateien")
        check(f.rest() is None, "Neuer Abschnitt: Tempo wird neu gemessen")
    finally:
        h.time.monotonic = echt
    check(h._fort_key("„Rechnung 12.pdf“ einlesen") == h._fort_key("„Vertrag.PDF“ einlesen") != h._fort_key("„a.docx“ einlesen"), "Gleiche Dateiart = gleiche Erfahrung")
    check([h._fort_sagen(x) for x in (None, 12, 60, 725, 7500, 200000)] == ["", "noch etwa 10 Sekunden", "noch etwa 1 Minute", "noch etwa 12 Minuten",
          "noch etwa 2 Stunden 5 Minuten", "noch etwa 2 Tage"], "Restzeit in Worten")


async def bedienbar():
    con = h._db()
    con.executemany("INSERT INTO facts(ts, kind, text, source, ref, status) VALUES(?, 'datei', ?, 'd', ?, 'ok')",
                    [(i, f"„Dok {i}“, Teil: " + "Lorem ipsum dolor sit amet " * 20, f"file:{i}#0") for i in range(20000)])
    con.commit()
    plan = " ".join(str(tuple(r)) for r in con.execute("EXPLAIN QUERY PLAN SELECT id FROM facts WHERE substr(lower(text), 1, 80)=substr(lower(?), 1, 80) AND lower(text)=lower(?)", ("a", "a")))
    check("facts_anfang" in plan, f"Suche nach Doppelten nutzt den Index: {plan}")
    a = h.fact_add("Der Nutzer trinkt morgens Espresso.")
    check(a and h.fact_add("der nutzer trinkt morgens ESPRESSO.") == a, "Doppelte werden weiter erkannt")
    check(h.fact_add("x" * 100 + "1") != h.fact_add("x" * 100 + "2"), "Gleicher Anfang, anderer Text: zwei Einträge")
    h._q("INSERT INTO files(id, ts, name, path, status) VALUES(9999, 1, 'gross.txt', '/x/gross.txt', 'verarbeite')")
    f = h._q("SELECT * FROM files WHERE id=9999", one=True)
    text = "\n\n".join(f"Absatz {i} " + "wort text inhalt " * 60 for i in range(1500))
    lang, fertig, dran = 0.0, False, 0

    async def horchen():
        nonlocal lang, dran
        while not fertig:
            t = time.perf_counter()
            await asyncio.sleep(0.005)
            lang, dran = max(lang, time.perf_counter() - t), dran + 1
    w = asyncio.create_task(horchen())
    await asyncio.sleep(0.02)
    t0 = time.perf_counter()
    n = await h._file_learn(f, text, "kurz")
    dauer = time.perf_counter() - t0
    fertig = True
    await w
    check(n > 300 and dran > 10 and lang < max(1.0, dauer / 3), f"{n} Abschnitte gelernt in {dauer:.1f} s, längste Pause für andere {lang:.2f} s")


async def onedrive():
    s = h._secrets_load()
    s.update(od_client_id="x", od_refresh_token="y", od_per_run=3)
    h._secrets_save(s)
    check(h.od_stand() is None, "Nichts offen: keine OneDrive-Karte")
    tor, weiter = asyncio.Event(), asyncio.Event()

    async def get(url, params=None):
        await asyncio.wait_for(tor.wait(), 20)
        return {"value": [{"id": f"i{i}", "name": f"Brief {i}.txt", "size": 100, "file": {}, "cTag": "c", "parentReference": {"id": "r"},
                           "lastModifiedDateTime": f"2026-01-{i + 1:02d}", "webUrl": ""} for i in range(8)], "@odata.deltaLink": "https://x/d"}

    async def laden(iid):
        return f"Inhalt von {iid}".encode()

    async def warten(fid, limit=0):
        await asyncio.wait_for(weiter.wait(), 20)
        await asyncio.sleep(0.05)
    h._od_get, h._od_download, h._od_wait_file = get, laden, warten
    h.BG_SHOW_AFTER = 0.1
    lauf = asyncio.create_task(h.od_sync(force=True))
    await asyncio.sleep(0.5)
    o = (await liste())["onedrive"]
    check(o and o["phase"] == "prüfen" and o["rest"] is None, f"Beim Suchen: keine geratene Zeit: {o}")
    check("Wie lange" in h.od_stand_sagen(o), h.od_stand_sagen(o))
    tor.set()
    await asyncio.sleep(0.5)
    j = await liste()
    o, t = j["onedrive"], next(x for x in j["tasks"] if x["text"].startswith("OneDrive"))
    check(o["laeuft"] and o["gesamt"] == 8 and o["datei"].startswith("Brief"), f"Gesamtstand beim Lernen: {o}")
    check(t["fort"]["pct"] == 0 and "von 3 Dateien" in t["fort"]["text"], f"Gedanke zeigt den Lauf: {t['fort']}")
    h.task_pause(t["id"], True)
    check(h.od_stand()["pausiert"], "Pause wird angezeigt")
    h.task_pause(t["id"], False)
    weiter.set()
    r = await asyncio.wait_for(lauf, 20)
    check(r["gelernt"] == 3, f"Ein Lauf lernt 3 Dateien: {r}")
    h._od_state["next"] = time.time() + 600
    o = h.od_stand()
    check((o["gelernt"], o["offen"], o["pct"], o["laeuft"]) == (3, 5, 37, False), f"In der Pause bleibt der Stand sichtbar: {o}")
    check(1200 <= o["rest"] <= 1220, f"Restzeit samt Pausen (600 s bis zum Lauf, 600 s dazwischen): {o['rest']}")
    for satz in ("wie weit bist du mit onedrive?", "wie lange dauert das einlesen noch?"):
        a = await h._th_talk(satz)
        check(a and "3 von 8 Dateien gelernt (37 %)" in a["say"] and "noch etwa 20 Minuten" in a["say"], f"„{satz}“ -> {a and a['say']}")
    check("3 von 8" in (await h.nf_onedrive("stand"))["text"] and "3 von 8" in h.nf_thoughts("liste")["onedrive"], "Auch als Werkzeug für die KI")
    check(await h._th_talk("wie lange gibt es onedrive schon?") is None, "Andere Fragen zu OneDrive bleiben beim Gespräch")


async def gedanken():
    for _ in range(3):
        h._fort_merken("„Alt 1.pdf“ einlesen", 40)
    tor = asyncio.Event()

    async def arbeit():
        h.bg_fort(0, 4, "Teilen")
        await tor.wait()
    for titel, fac in (("Teile bauen", arbeit), ("„Neu 7.pdf“ einlesen", tor.wait), ("Etwas ganz Neues", tor.wait)):
        h._bg_spawn(titel, fac)
    await asyncio.sleep(0.3)
    f = {t["text"]: t["fort"] for t in (await liste())["tasks"] if t["status"] == "denkt"}
    check(f["Teile bauen"]["art"] == "gemessen" and f["Teile bauen"]["text"] == "0 von 4 Teilen", f"Gemeldet: {f['Teile bauen']}")
    e = f["„Neu 7.pdf“ einlesen"]
    check(e["art"] == "erfahrung" and 35 < e["rest"] <= 40, f"Aus Erfahrung geschätzt: {e}")
    check(h._fort_erfahrung("„x.docx“ einlesen") == h._fort_erfahrung("„y.pdf“ einlesen") and not h._fort_erfahrung("Etwas"), "Andere Dateiart: Erfahrung mit Dateien zählt")
    check([h._fort_erwartet([10, 20, 60], x) for x in (0, 5, 30, 70)] == [20, 15, 30, None], "Dauert es länger als üblich, zählen die langen Läufe")
    check(f["Etwas ganz Neues"]["pct"] is None and f["Etwas ganz Neues"]["rest"] is None, "Unbekanntes: ehrlich keine Zahl")
    a = await h._th_talk("wie weit bist du mit den gedanken?")
    check(a and "„Teile bauen“: 0 %" in a["say"] and "Restzeit noch unbekannt" in a["say"], a and a["say"])
    tor.set()
    await asyncio.sleep(0.3)
    tid = h._q("INSERT INTO tasks(ts, device, text, files, status) VALUES(?, 'd', 'Vergleich', '[]', 'denkt')", (time.time() - 60,))
    for i, st in enumerate(("fertig", "fertig", "denkt", "wartet")):
        h._q("INSERT INTO thoughts(task, n, kind, title, deps, status) VALUES(?, ?, 'schritt', 's', '[]', ?)", (tid, i, st))
    v = h._task_view(tid)["fort"]
    check(v["pct"] == 50 and 55 < v["rest"] < 65, f"Eigene Aufgabe, 2 von 4 Schritten in 60 s: {v}")


async def weiterlesen():
    """Neustart mitten im Einlesen: früher blieben Dateien für immer auf „wird eingelesen“ und hielten das Selbst-Update auf."""
    h._q("DELETE FROM files")
    h._q("DELETE FROM tasks")
    h._kv_set("fort_dauer", {})
    h._fort_dauer["d"] = None
    h._bg_files.clear()
    check(h.lese_warten() == [], "Nichts wartet")
    for i in (1, 2, 3):
        p = h.DATA_DIR / f"d{i}.txt"
        p.write_text(f"Inhalt Nummer {i}", encoding="utf-8")
        h._q("INSERT INTO files(id, ts, name, mime, size, path, status, origin, learned) VALUES(?, ?, ?, 'text/plain', 9, ?, 'verarbeite', 'upload', 1)", (i, time.time() - 9999, f"d{i}.txt", str(p)))
    check(h._srv_busy() != "Dateien werden noch gelesen", f"Liegengebliebene Dateien halten das Update nicht auf: {h._srv_busy()!r}")
    w = (await liste())["reading"]
    check([(x["platz"], x["rest"]) for x in w] == [(1, None), (2, None), (3, None)], f"Ohne Erfahrung keine erfundene Zeit: {w}")
    h._fort_merken("„a.txt“ einlesen", 30)
    check([x["rest"] for x in h.lese_warten()] == [30, 60, 90], "Zeit je Datei zählt sich auf")
    h._kv_set("lese_versuche", {"2": h.LESE_VERSUCHE})

    async def ki(*a, **k):
        return {"text": ""}
    h.ai_chat = ki
    h._q("INSERT INTO files(id, ts, name, mime, size, path, status, origin, learned) VALUES(50, 1, 'neu.txt', 'text/plain', 9, '/x', 'verarbeite', 'upload', 1)")
    n = await asyncio.wait_for(h.lese_nachholen([1, 2, 3]), 30)
    st = {x["id"]: (x["status"], x["how"]) for x in h._q("SELECT id, status, how FROM files")}
    check(n == 2 and st[1][0] == st[3][0] == "fertig", f"Nach dem Neustart fertig gelesen: {st}")
    check(st[2][0] == "Fehler" and "3-mal unterbrochen" in st[2][1], f"Datei, die den Server mitreißt, wird nicht endlos versucht: {st[2]}")
    check(st[50][0] == "verarbeite" and not h._kv_get("lese_versuche", {}), "Neue Uploads bleiben beim Upload, Zähler aufgeräumt")
    j = await liste()
    check(sorted(t["datei"] for t in j["tasks"] if t.get("datei")) == [1, 3], "Gedanke kennt seine Datei")

    class R:
        def __init__(self, d):
            self.d = d

        async def json(self):
            return self.d
    a = json.loads((await h.files_lesen(50, R({"stopp": True}))).body)
    check(a["ok"] and h._q("SELECT status FROM files WHERE id=50", one=True)["status"] == "Fehler", f"Nicht einlesen: {a}")
    a = json.loads((await h.files_lesen(2, R({}))).body)
    for _ in range(100):
        if h._q("SELECT status FROM files WHERE id=2", one=True)["status"] != "verarbeite":
            break
        await asyncio.sleep(0.1)
    check(a["ok"] and h._q("SELECT status FROM files WHERE id=2", one=True)["status"] == "fertig", f"Jetzt einlesen: {a}")
    check((await h.files_lesen(999, R({}))).status_code == 404, "Unbekannte Datei: 404")


async def main():
    h._db_init()
    h._p3_init()
    h._thoughts_init()
    h._od_init()
    restzeit()
    await bedienbar()
    await onedrive()
    await gedanken()
    await weiterlesen()

asyncio.run(main())
print(f"{len(fehler)} Fehler" if fehler else "Alles gut")
sys.stdout.flush()
os._exit(1 if fehler else 0)
