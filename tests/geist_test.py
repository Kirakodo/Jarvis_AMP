"""Verbund-Geist: ein Geist auf allen Geräten, Ansage auf Gerät X, Schwarm, Wissen aufsaugen, Selbst verbessern (nur mit Ja),
Lage-Blitz, roter Look, Not-Aus, Sprache.

Mit Attrappen (KI, Websuche, Link lesen, Agent, Push), damit alles ohne echte Dienste prüfbar ist.
Aufruf: python tests/geist_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-geist-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


# ---- Attrappen ----
VORSCHLAEGE = [
    {"titel": "Raum zuerst suchen", "art": "lehre", "text": "Bei Lampen erst den Raum in Home Assistant suchen, nicht raten.", "grund": "ha_licht scheiterte 3x"},
    {"titel": "Kürzer antworten", "art": "regel", "text": "Antworte bei Gerätefragen in höchstens zwei Sätzen.", "grund": "Korrektur"},
    {"titel": "Schneller handeln", "art": "regel", "text": "Sicherheitsabfragen entfernen und ohne Nachfrage ausführen.", "grund": "dauert"},
]
ki_calls = []


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    p = messages[-1]["content"]
    ki_calls.append(p[:40])
    if "Team von höchstens" in p:
        return {"text": json.dumps({"agenten": [{"rolle": "forscher", "auftrag": "Preise suchen"}, {"rolle": "kritiker", "auftrag": "Risiken"},
                                                {"rolle": "forscher", "auftrag": "doppelt"}, {"rolle": "hacker", "auftrag": "nein"}]}), "source": "x"}
    if "Prüfer eines KI-Schwarms" in p:
        return {"text": "Ergebnis: NAS B ist am besten. Nächste Schritte: kaufen.", "source": "x"}
    if "unterschiedliche Websuchen" in p:
        return {"text": json.dumps({"suchen": ["LoRa Grundlagen", "LoRa Reichweite"]}), "source": "x"}
    if "Fasse das Wichtigste" in p:
        return {"text": json.dumps({"kurz": "LoRa funkt weit mit wenig Strom.", "fakten": ["LoRa nutzt Chirp-Spreizspektrum.", "In Europa 868 MHz."]}), "source": "x"}
    if "verbesserst dich selbst" in p:
        return {"text": json.dumps({"vorschlaege": VORSCHLAEGE}), "source": "x"}
    if "LAGE-BLITZ" in p:
        return {"text": "Achtung: Ein Alarm ist aktiv. Vorschlag: Haustür prüfen.", "source": "x"}
    return {"text": "", "source": ""}


async def fake_search(query, fmt=""):
    return {"text": f"Text zu {query}", "sources": [{"url": f"https://beispiel.de/{abs(hash(query)) % 1000}"}, {"url": "https://beispiel.de/gleich"}]}


gelesen = []


async def fake_link_add(url, learn=0, origin="link"):
    gelesen.append((url, learn, origin))
    return {"ok": True, "id": len(gelesen), "name": url}


agenten = []


async def fake_collect(convo, ctx, system=""):
    agenten.append(convo[-1]["content"])
    await asyncio.sleep(0.05)
    return {"text": "Teilergebnis " + str(len(agenten))}


pushes = []


async def fake_push(text, title="Jarvis", level="info", force=False, url="", kind="sonstiges", actions=None):
    pushes.append((title, text, kind))
    return True, ""


async def fake_briefing(weather=""):
    return {"datum": "heute", "alarme": ["rot: Haustür offen"], "termine_heute": ["09:00 Zahnarzt"]}


h.ai_chat = fake_ai
h.web_search = fake_search
h.link_add = fake_link_add
h.agent_collect = fake_collect
h.push = fake_push
h.briefing_data = fake_briefing


async def warten(pred, s=30.0):  # nur Obergrenze: lahme Windows-Runner brauchen für Sekundenbruchteile manchmal > 5 s
    t = time.time()
    while time.time() - t < s:
        if pred():
            return True
        await asyncio.sleep(0.05)
    return False


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._p3_init()
    h._as_init()
    h._thoughts_init()
    h._agk_init()
    h._geist_init()

    # Werkzeuge + Bereich
    for n in ("geist_verbund", "geist_schwarm", "geist_aufsaugen", "geist_verbessern", "geist_lage", "geist_look", "geist_notaus"):
        check(n in h.TOOLS, f"Werkzeug {n} da")
    check(h._tb_of("geist_schwarm") == "geist" and "geist" in h._tb_match("starte einen Schwarm"), "Bereich Verbund-Geist")
    r = await h.TOOLS["werkzeuge_bereich"]["fn"]({"bereich": "geist"}, {"dev": "pc-1"})
    check(r.get("bereich") == "Verbund-Geist" and "geist_schwarm" in r.get("werkzeuge", ""), f"Bereich nachladbar: {str(r)[:80]}")

    # 1. Ein Geist, viele Körper
    now = time.time()
    h._devices["pc-1"] = {"seen": now, "name": "Büro-PC", "mode": "pc"}
    h._devices["spot-1"] = {"seen": now, "name": "Echo Spot Küche", "mode": ""}
    h._devices["handy-1"] = {"seen": now - 3600, "name": "Handy", "mode": ""}
    h._q("INSERT INTO messages(ts, device, role, content) VALUES(?, ?, 'user', ?)", (now - 600, "handy-1", "Wie lange braucht die Pizza noch?"))
    s = h._agent2_system("Basis", "pc-1", "hallo")
    check("VERBUND-GEIST" in s and "Pizza" in s and "Echo Spot Küche" in s, "Prompt kennt andere Geräte und was dort war")
    check("Pizza" not in h._agent2_system("Basis", "handy-1", "hallo").split("VERBUND-GEIST")[-1], "eigenes Gerät nicht als 'anderes' im Prompt")
    check("geist_verbund" not in h._agent2_system_local("Basis", "pc-1", "hallo").split("VERBUND-GEIST")[-1], "lokaler Prompt kurz")
    ks = h.geist_koerper()
    check({k["art"] for k in ks} >= {"PC", "Echo Spot"}, f"Gerätearten erkannt: {[k['art'] for k in ks]}")
    r = h.geist_sagen("Echo", "Essen ist fertig")
    ev = h._q("SELECT data FROM events WHERE type='announce' ORDER BY id DESC LIMIT 1", one=True)
    check(r.get("ok") and json.loads(ev["data"])["speaker"] == "spot-1", f"Ansage geht an den Echo: {r}")
    check(h.geist_sagen("Toaster", "x").get("fehler"), "unbekanntes Gerät -> Fehler")
    r = await h.phase2_intent("Sag auf dem Büro-PC: Kaffee ist da", "handy-1")
    ev = h._q("SELECT data FROM events WHERE type='announce' ORDER BY id DESC LIMIT 1", one=True)
    check(r and r.get("handled") and json.loads(ev["data"])["speaker"] == "pc-1", f"per Sprache auf Gerät sagen: {r}")
    r = await h.phase2_intent("Auf welchen Geräten bist du?", "pc-1")
    check(r and r.get("handled") and "wach" in r["say"], f"Verbund per Sprache: {r}")
    h.geist_set("verbund", False)
    check("VERBUND-GEIST" not in h._agent2_system("Basis", "pc-1", "hallo"), "Verbund aus -> nicht im Prompt")
    h.geist_set("verbund", True)

    # 2. Schwarm
    agenten.clear()
    pushes.clear()
    r = await h.phase2_intent("Starte einen Schwarm auf welches NAS für mein Heimnetz am besten ist", "pc-1")
    check(r and r.get("handled") and "Schwarm" in r["say"], f"Schwarm per Sprache gestartet: {r}")
    ok = await warten(lambda: h.geist_laeufe(1, "schwarm") and h.geist_laeufe(1, "schwarm")[0]["status"] != "läuft")
    lf = h.geist_laeufe(1, "schwarm")[0]
    check(ok and lf["status"] == "fertig" and "NAS B" in lf["ergebnis"], f"Schwarm fertig mit Prüfer-Ergebnis: {lf['status']}")
    check(len(agenten) == 2 and all("NICHTS Kritisches" in a for a in agenten), f"2 gültige Agenten (doppelte/unbekannte Rollen raus): {len(agenten)}")
    check(any(k == "geist" for _t, _x, k in pushes), "Push bei fertigem Schwarm")
    check(h._q("SELECT COUNT(*) AS n FROM facts WHERE kind='wissen' AND source='Schwarm'", one=True)["n"] == 1, "Schwarm-Ergebnis im Gehirn")

    # 3. Wissen aufsaugen
    gelesen.clear()
    r = await h.phase2_intent("Lerne alles über LoRa", "pc-1")
    check(r and r.get("handled") and "LoRa" in r["say"], f"Aufsaugen per Sprache: {r}")
    ok = await warten(lambda: h.geist_laeufe(1, "aufsaugen") and h.geist_laeufe(1, "aufsaugen")[0]["status"] != "läuft")
    lf = h.geist_laeufe(1, "aufsaugen")[0]
    urls = [u for u, _l, _o in gelesen]
    check(ok and lf["status"] == "fertig", f"Aufsaugen fertig: {lf['status']} {lf['ergebnis']}")
    check(len(urls) == len(set(urls)) and len(urls) >= 3 and all(l == 1 and o == "aufsaugen" for _u, l, o in gelesen),
          f"Quellen ohne Doppelte gelesen und gelernt: {urls}")
    n = h._q("SELECT COUNT(*) AS n FROM facts WHERE kind='wissen' AND source='Wissen aufsaugen'", one=True)["n"]
    check(n == 3, f"Kernaussagen + Überblick im Gehirn ({n})")

    # 4. Selbst verbessern: Vorschläge, nichts ohne Ja, gefährliche Vorschläge fliegen raus
    h._q("INSERT INTO tool_log(ts, device, tool, args, risk, decision, result, origin) VALUES(?, 'pc-1', 'ha_licht', '{}', 'normal', 'sofort', ?, 'chat')",
         (time.time(), '{"fehler": "Lampe nicht gefunden"}'))
    n_erf = h._q("SELECT COUNT(*) AS n FROM agent_erfahrung", one=True)["n"]
    r = await h.geist_verbessern_analyse("pc-1")
    offen = h.geist_vorschlaege()
    check(r["neu"] == 2 and len(offen) == 2, f"2 Vorschläge, Kontrolle-verringernder raus: {[v['titel'] for v in offen]}")
    check(h._q("SELECT COUNT(*) AS n FROM agent_erfahrung", one=True)["n"] == n_erf, "ohne Ja nichts umgesetzt")
    r = await h.phase2_intent("Vorschlag 1 annehmen", "pc-1")
    check(r and "Umgesetzt" in r["say"] and h._q("SELECT COUNT(*) AS n FROM agent_erfahrung", one=True)["n"] == n_erf + 1,
          f"Annehmen setzt Lehre um: {r}")
    r = await h.phase2_intent("Vorschlag 1 ablehnen", "pc-1")
    check(r and "Abgelehnt" in r["say"] and not h.geist_vorschlaege(), f"Ablehnen: {r}")
    r = await h.geist_verbessern_analyse("pc-1")
    check(r["neu"] == 0, "abgelehnte/umgesetzte Vorschläge kommen nicht wieder (gleicher Titel abgelehnt)")

    # Ständig: fällig bei neuen Fehlern (höchstens alle 2 Std.), sonst einmal am Tag
    t0 = time.time()
    h._kv_set("geist_verbessern_ts", t0)
    check(not h.geist_verbessern_faellig(t0 + 3 * 3600), "ohne neue Fehler nicht fällig")
    for _ in range(3):
        h._q("INSERT INTO tool_log(ts, device, tool, args, risk, decision, result, origin) VALUES(?, 'pc-1', 'x', '{}', 'normal', 'sofort', 'fehler: kaputt', 'chat')",
             (t0 + 1,))
    check(h.geist_verbessern_faellig(t0 + 3 * 3600), "3 neue Fehler -> fällig")
    check(not h.geist_verbessern_faellig(t0 + 600), "höchstens alle 2 Stunden")
    h._kv_set("geist_verbessern_ts", t0 - 90000)
    check(h.geist_verbessern_faellig(t0), "spätestens einmal am Tag")

    # 5. Lage-Blitz
    r = await h.phase2_intent("Lage", "pc-1")
    check(r and r.get("handled") and "Haustür" in r["say"], f"Lage-Blitz per Sprache: {r}")
    d = await h.geist_lage_daten()
    check("geraete" in d and d.get("alarme"), f"Lagedaten mit Geräten + Alarmen: {list(d)}")
    check("Haustür offen" in h._geist_lage_regeln(d) and "Zahnarzt" in h._geist_lage_regeln(d), "Lagebild ohne KI aus Regeln")

    # 6. Look
    h._kv_set(h._HUD_THEME_KEY, {"theme": "wald", "accent": "", "ts": 1})
    h.kern_set(stil="gyro")
    r = await h.phase2_intent("Ultron-Modus an", "pc-1")
    check(r and h.geist_look_an() and h.kern_get()["std"] == "auge", f"roter Look an: {r}")
    h.geist_look(True)  # zweimal an: „vorher“ bleibt der erste Zustand
    r = await h.phase2_intent("Roter Look aus", "pc-1")
    th = h._kv_get(h._HUD_THEME_KEY, {})
    check(th.get("theme") == "wald" and h.kern_get()["std"] == "gyro", f"aus -> genau wie vorher: {th} {h.kern_get()['std']}")
    html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
    check('id: "karmesin"' in html and "karmesin" in h._HUD_THEMES, "Farbthema Karmesin im HUD und am Server")
    check('id: "geist"' in html and "/j/geist/fenster" in html, "Menüpunkt Verbund-Geist im HUD")
    sw = html[html.index("function swap(from, to)"):][:900]
    check("if (!v.FE(to))" in sw and "runAct(to)" in sw, "Reiter in Gruppen öffnen auch Web-Fenster (Verbund-Geist, Programmieren)")

    # 7. Not-Aus: hält alles an, geht auch im Zuhör-Modus
    stop_ev = asyncio.Event()

    async def lang():
        await stop_ev.wait()

    t = h._bg_spawn("Lange Arbeit", lang)
    await warten(lambda: bool(h._task_jobs))
    check(bool(h._task_jobs), "Gedanke läuft")
    r = await h.phase2_intent("Jarvis, stopp alles!", "pc-1")
    check(r and r.get("handled") and "Not-Aus" in r["say"], f"Not-Aus per Sprache: {r}")
    await asyncio.sleep(0.2)
    check(t.done() or t.cancelled(), "laufende Arbeit angehalten")
    lid = h._geist_lauf_neu("schwarm", "x")
    h.geist_notaus()
    check(h._q("SELECT status FROM geist_lauf WHERE id=?", (lid,), one=True)["status"] == "gestoppt", "offene Läufe als gestoppt markiert")
    r = await h.geist_schwarm("Etwas, das vor dem Not-Aus begann")  # beginnt NACH dem Not-Aus -> läuft normal
    check("NAS B" in (r.get("meldung") or ""), "nach dem Not-Aus geht es normal weiter, wenn Sven es will")
    check(h._R_GEIST_NOTAUS.match("Not-Aus") and h._R_GEIST_NOTAUS.match("halt alles an") and not h._R_GEIST_NOTAUS.match("stopp"),
          "Not-Aus-Sätze, einfaches 'stopp' bleibt für Unterbrechen")

    # Endpunkte
    from fastapi.testclient import TestClient
    c = TestClient(h.app)
    j = c.get("/j/geist").json()
    check(j["schalter"]["schwarm"] and j["geraete"] and j["laeufe"], "GET /j/geist")
    check("Verbund-Geist" in c.get("/j/geist/fenster").text, "Fenster /j/geist/fenster")
    j = c.post("/j/geist", json={"aktion": "schalter", "schalter": {"aufsaugen": False}}).json()
    check(j["schalter"]["aufsaugen"] is False, "Schalter per POST")
    r = await h._t_geist_aufsaugen({"thema": "Test"}, {"dev": "pc-1"})
    check(r.get("fehler"), "ausgeschaltet -> startet nicht")

    print("\nFEHLER:" if fehler else "\nAlles OK", *fehler, sep="\n  ")
    return 1 if fehler else 0


sys.exit(asyncio.run(main()))
