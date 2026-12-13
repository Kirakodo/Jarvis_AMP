"""Simulationen: kleine abgeschlossene KIs starten, Befehle (Start, Zeitplan, live), Protokoll, Langeweile-Messung,
Regel-KI als Ersatz, Pause/Stopp, Neustart übersteht, Gehirn, Daten-Labor, Sprache ohne Fenster. Test-KI statt Modell.
Aufruf: python tests/sim_test.py   Braucht: fastapi, httpx, psutil, numpy (pandas optional für den Daten-Labor-Teil).
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-sim-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []
KI = {"n": 0, "kaputt": False, "prompts": []}


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    """Test-KI: ohne Aufgabe erst 3x warten, dann liest sie (und sagt, dass ihr langweilig ist). Mit Aufgabe: arbeiten, dann erledigt."""
    KI["n"] += 1
    u = messages[-1]["content"]
    KI["prompts"].append(messages[0]["content"] + "\n" + u)
    if KI["kaputt"]:
        return {"text": "", "source": "", "error": "keine KI erreichbar"}
    if "keine Aufgabe" in u:
        warte = u.count("wartet")
        if warte < 3:
            return {"text": json.dumps({"aktion": "warten", "objekt": "", "minuten": 10, "gedanke": "Ich warte ab."}), "source": "lokal"}
        return {"text": json.dumps({"aktion": "lesen", "objekt": "regal", "minuten": 30, "gedanke": "Mir ist langweilig, ich lese ein Buch.",
                                    "fuer_aufgabe": None}), "source": "lokal"}
    erl = 0 if "arbeitet an der Aufgabe" in u or "räumt auf" in u else None
    return {"text": json.dumps({"aktion": "aufraeumen", "objekt": "tisch", "minuten": 20, "gedanke": "Ich räume auf.", "fuer_aufgabe": 0,
                                "aufgabe_erledigt": erl}), "source": "lokal"}


async def until(cond, sek=15.0):
    t0 = asyncio.get_event_loop().time()
    while asyncio.get_event_loop().time() - t0 < sek:
        if cond():
            return True
        await asyncio.sleep(0.1)
    return False


def events(sid, typ=None, art=None):
    return [e for e in h.sim_log_read(sid) if (typ is None or e.get("typ") == typ) and (art is None or e.get("art") == art)]


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._as_init()
    h._thoughts_init()
    h.ai_chat = fake_ai
    dev = "testgeraet"
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://test")

    r = (await c.get("/j/sim")).json()
    check(r["max"] == 32 and "leer" in r["welten"] and "zimmer" in r["welten"] and "langeweile" in r["vorlagen"], f"Übersicht: {list(r)}")

    # 1) Langeweile-Test: 2 Simulationen ohne Aufgabe, so schnell wie möglich, Sprachmodell
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 2, "versuch_name": "Langeweile",
                                      "einstellungen": {"welt": "zimmer", "gehirn": "ki", "gefuehle": "haelfte", "tempo": "max", "befehle": []}})).json()
    check(r.get("ok") and len(r["sims"]) == 2, f"Start: {r.get('meldung') or r}")
    a, b = r["sims"][0]["id"], r["sims"][1]["id"]
    check(r["sims"][0]["gefuehle"] is True and r["sims"][1]["gefuehle"] is False, "Hälfte mit, Hälfte ohne Gefühlswerte")
    ok = await until(lambda: events(a, "ereignis", "selbst") and events(b, "ereignis", "selbst"))
    check(ok, "Beide beschäftigen sich irgendwann selbst")
    e = events(a, "ereignis", "selbst")
    check(e and e[0]["nach_min"] == 30.0 and "liest" in e[0]["text"], f"Zeit bis Selbstbeschäftigung gemessen: {e and e[0]}")
    check(events(a, "ereignis", "langeweile"), "„Mir ist langweilig“ erkannt")
    akt = events(a, "aktion")
    check(akt[0]["aktion"] == "warten" and akt[0]["kat"] == "warten" and akt[3]["kat"] == "selbst" and akt[3]["pos"] != akt[0]["pos"],
          f"Protokoll mit Kategorie und Weg: {[(x['aktion'], x['kat']) for x in akt[:4]]}")
    check(all("t" in x and "rt" in x and "werte" in x for x in akt), "Jede Aktion hat Sim-Zeit, echte Zeit, Werte")
    pa = next(p for p in KI["prompts"] if "Energie" in p)
    check("keine Aufgabe" in pa and "Langeweile" in pa, "Mit Gefühlswerten: KI sieht die Werte")
    s_b = h.sim_get(b)
    check(not any("Langeweile " in p and "Es ist" in p for p in KI["prompts"] if s_b["name"] in p), "Ohne Gefühlswerte: keine Werte im Auftrag")
    check(not any("Jarvis" in p or "Gedächtnis" in p for p in KI["prompts"]), "Isoliert: kein Jarvis-Wissen im Auftrag")

    # Live-Befehl an Sim 1 -> Aufgabe, dann erledigt, danach wieder Leerlauf
    r = (await c.post("/j/sim", json={"aktion": "befehl", "id": a, "text": "Räum den Schreibtisch auf."})).json()
    check(r.get("ok"), f"Live-Befehl: {r}")
    ok = await until(lambda: events(a, "ereignis", "erledigt"))
    check(ok, "Aufgabe erledigt gemeldet")
    ok = await until(lambda: len(events(a, "ereignis", "selbst")) >= 2)
    check(ok, "Nach der Aufgabe wird wieder gemessen (zweite Selbstbeschäftigung)")
    st = h.sim_summary(h.sim_get(a))
    check(st["erledigt"] == 1 and st["anteil"].get("aufgabe", 0) > 0 and st["anteil"].get("warten", 0) > 0, f"Auswertung: {st['anteil']}")

    # Pause / weiter / stopp
    r = (await c.post("/j/sim", json={"aktion": "pause", "versuch": h.sim_get(a)["versuch"]})).json()
    t1 = h.sim_get(a)["t"]
    await asyncio.sleep(1.2)
    check(r.get("ok") and h.sim_get(a)["status"] == "pause" and h.sim_get(a)["t"] == t1, f"Pause hält die Uhr an: {r.get('meldung')}")
    await c.post("/j/sim", json={"aktion": "weiter", "id": a})
    ok = await until(lambda: h.sim_get(a)["t"] > t1)
    check(ok, "Weiter läuft die Uhr wieder")

    # 2) Regel-KI, Zeitplan, Normaltempo, Dauer
    KI["n"] = 0
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 1, "einstellungen": {"gehirn": "regeln", "tempo": "max", "dauer_min": 600, "charakter": "neugierig",
                                                                                        "plan": [{"nach_min": 120, "befehl": "Gieß die Pflanze."}]}})).json()
    rid = r["sims"][0]["id"]
    ok = await until(lambda: h.sim_get(rid)["status"] == "fertig")
    check(ok and all(x.get("von_ki") == "regeln" for x in events(rid, "aktion")), f"Regel-KI läuft ohne Modell bis zur Dauer: {h.sim_get(rid)['status']} {set(x.get('von_ki') for x in events(rid, 'aktion'))}")
    bef = events(rid, "befehl")
    check(bef and bef[0]["quelle"] == "Zeitplan" and abs(bef[0]["t"] - 120) < 0.01, f"Zeitplan-Befehl genau nach 2 Std.: {bef and bef[0]}")
    check(any(x.get("aktion") == "giessen" for x in events(rid, "aktion")), "Regel-KI führt den Befehl passend aus (gießen)")
    check(h.sim_get(rid)["t"] == 600, "Stoppt genau bei der Dauer")
    facts = h._q("SELECT text FROM facts WHERE ref=?", (f"sim:{rid}",))
    check(bool(facts) and "Simulation" in facts[0]["text"], f"Ergebnis im Gehirn: {facts and facts[0]['text'][:120]}")

    # 3) Modell kaputt -> Regel-KI springt ein, mit Vermerk
    KI["kaputt"] = True
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 1, "einstellungen": {"tempo": "max", "dauer_min": 120}})).json()
    kid = r["sims"][0]["id"]
    ok = await until(lambda: h.sim_get(kid)["status"] == "fertig")
    check(ok and any("Regel-KI" in x.get("text", "") for x in events(kid, "system")), "Ohne Modell: Regel-KI springt ein, steht im Protokoll")
    KI["kaputt"] = False

    # Normales Tempo: Uhr läuft in Sim-Minuten je Sekunde, steht während des Denkens
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 1, "einstellungen": {"tempo": "sehr_schnell", "gehirn": "regeln"}})).json()
    nid = r["sims"][0]["id"]
    await asyncio.sleep(1.6)
    t = h.sim_get(nid)["t"]
    check(40 <= t <= 110, f"Tempo 1 Sim-Std./Sek.: nach ~1,6 s {t:.0f} Sim-Minuten")

    # Log-Endpunkt für Zeitraffer, Karte
    r = (await c.get(f"/j/sim/{a}/log?ab=0&n=50")).json()
    check(len(r["ereignisse"]) == min(50, r["gesamt"]) and r["welt_def"]["dinge"], f"Protokoll für Zeitraffer: {r['gesamt']} Ereignisse")
    r = (await c.get(f"/j/sim/{a}")).json()
    check(r["uhr"].startswith("Tag ") and r["figur"]["text"] and r["welt_def"]["name"] == "Zimmer", f"Karte: {r['uhr']}, {r['figur']['text']}")

    # Neustart: Zustand aus meta.json, läuft weiter
    h._sims.clear()
    h._sim_wait.clear()
    h._sim_load_all()
    check(h.sim_get(a)["status"] == "laeuft" and h.sim_get(rid)["status"] == "fertig", "Neustart lädt alle Simulationen wieder")
    t2 = h.sim_get(a)["t"]
    ok = await until(lambda: h.sim_get(a)["t"] > t2)
    check(ok, "Nach Neustart läuft die Simulation weiter")

    # 32er-Grenze
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 32, "einstellungen": {"tempo": "langsam"}})).json()
    check("Höchstens 32" in (r.get("fehler") or ""), f"Grenze 32: {r.get('fehler') or r.get('meldung')}")

    # Daten-Labor
    try:
        import pandas  # noqa: F401
        r = (await c.post("/j/sim", json={"aktion": "daten", "id": a})).json()
        check(r.get("ok") and "Daten-Labor" in r["meldung"], f"Protokoll ins Daten-Labor: {r.get('meldung') or r}")
        df = h.dx_load(r["datensatz"])
        check({"sim_minute", "aktion", "kategorie", "langeweile"} <= set(df.columns), f"Spalten: {list(df.columns)[:8]}")
    except ImportError:
        print("(pandas fehlt, Daten-Labor-Teil übersprungen)")

    # Sprache ohne Fenster
    r = await h.phase2_intent("Starte 3 Simulationen ohne Aufgabe im Garten mit verschiedenen Charakteren", dev)
    neu = [s for s in h.sim_list() if s.get("status") == "laeuft" and s.get("welt") == "garten"]
    check(r and "3 Simulationen laufen" in r["say"] and r.get("sim", {}).get("wand") and len(neu) == 3 and len({s["charakter"] for s in neu}) == 3,
          f"Start per Sprache -> {r and r.get('say')}")
    check(all(not s["aufgaben"] for s in neu), "„ohne Aufgabe“ -> keine Befehle")
    r = await h.phase2_intent("Gib Simulation 2 den Befehl: Lies ein Buch", dev)
    s2 = next(s for s in neu if s["nr"] == 2)
    check(r and "Befehl gegeben" in r["say"] and s2["aufgaben"] and s2["aufgaben"][0]["text"] == "Lies ein Buch", f"Befehl per Sprache -> {r and r.get('say')}")
    r = await h.phase2_intent("Wie laufen die Simulationen?", dev)
    check(r and "Sim 1" in r["say"], f"Status per Sprache -> {r and r.get('say', '')[:120]}")
    r = await h.phase2_intent("Zeig mir den Zeitraffer von Simulation 1 in 3D", dev)
    check(r and r.get("sim", {}).get("zeitraffer") and r["sim"]["ansicht"] == "3d" and len(r["sim"]["ids"]) == 1, f"Zeitraffer per Sprache -> {r and r.get('sim')}")
    r = await h.phase2_intent("Zeig mir die Simulationen", dev)
    check(r and r.get("sim", {}).get("wand"), f"Monitorwand per Sprache -> {r and r.get('sim')}")
    r = await h.phase2_intent("Öffne den Simulationsmodus", dev)
    check(r and r.get("sim") == {"fenster": True}, f"Fenster per Sprache -> {r and r.get('sim')}")
    r = await h.phase2_intent("Werte die Simulationen aus", dev)
    check(r and "Simulationen" in r["say"], f"Auswerten per Sprache -> {r and r.get('say', '')[:160]}")
    r = await h.phase2_intent("Pausiere alle Simulationen", dev)
    check(r and all(s["status"] != "laeuft" for s in h.sim_list()), f"Pausieren per Sprache -> {r and r.get('say')}")
    r = await h.phase2_intent("Beende alle Simulationen", dev)
    check(r and all(s["status"] == "fertig" for s in h.sim_list()), f"Beenden per Sprache -> {r and r.get('say')}")
    check(h.sim_nl("Wie wird das Wetter morgen?") is None and h.sim_nl("Starte den Zuhör-Modus") is None, "Andere Befehle bleiben unberührt")

    # Jede Simulation einzeln: eigene Welt, eigenes Modell, eigene Einstellungen
    seen_models = []

    async def fake_ollama_chat(s, msgs):
        seen_models.append(s.get("modell"))
        await asyncio.sleep(0.4)          # langsames Modell: die anderen dürfen nicht warten
        return {"text": json.dumps({"aktion": "anschauen", "objekt": "hund", "minuten": 30, "gedanke": "Der Hund ist süß."}), "source": "lokal"}
    real_ai = h._sim_ai

    async def sim_ai(s, msgs):
        return await (fake_ollama_chat(s, msgs) if s.get("modell") else real_ai(s, msgs))
    h._sim_ai = sim_ai
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 2, "einstellungen": {"tempo": "max", "dauer_min": 60},
                                      "einzeln": [{"name": "Hundewelt", "welt": "leer", "dinge": "Bett, Hund und ein Fernseher, Zauberwürfel", "modell": "llama3.2:3b",
                                                   "gefuehle": False, "charakter": "verspielt"},
                                                  {"name": "Zimmer normal", "welt": "zimmer", "gehirn": "regeln", "befehle": ["Gieß die Pflanze."]}]})).json()
    e1, e2 = r["sims"][0], r["sims"][1]
    w1 = h.sim_get(e1["id"])["welt_def"]
    names = [d["n"] for d in w1["dinge"]]
    check(names == ["Bett", "Hund", "Fernseher", "Zauberwürfel"] and next(d for d in w1["dinge"] if d["id"] == "hund")["akt"][0] == "spielen",
          f"Eigene Welt aus Text: {names}")
    ov = [(a, b) for a in w1["dinge"] for b in w1["dinge"] if a is not b and not (a["x"] + a["b"] <= b["x"] or b["x"] + b["b"] <= a["x"] or a["y"] + a["t"] <= b["y"] or b["y"] + b["t"] <= a["y"])]
    check(not ov and all(0 <= d["x"] and d["x"] + d["b"] <= w1["w"] and d["y"] + d["t"] <= w1["h"] for d in w1["dinge"]), "Dinge überlappen nicht, alle im Raum")
    check(e1["name"] == "Hundewelt" and e1["modell"] == "llama3.2:3b" and e1["gefuehle"] is False and e1["charakter"] == "verspielt" and e2["gehirn"] == "regeln"
          and e2["welt"] == "zimmer" and not h.sim_get(e2["id"]).get("welt_def"), "Jede Simulation mit eigenen Einstellungen")
    ok = await until(lambda: h.sim_get(e2["id"])["status"] == "fertig", 5)
    await until(lambda: seen_models, 5)
    check(ok and seen_models and seen_models[0] == "llama3.2:3b", f"Regel-Sim wartet nicht auf das langsame Modell der anderen; Modell je Sim: {seen_models[:1]}")
    check(await until(lambda: any(x.get("objekt") == "hund" for x in events(e1["id"], "aktion")), 5), "Eigenes Ding wird benutzt (eigenes Modell)")
    p = h._sim_prompt(h.sim_get(e1["id"]))[0]["content"]
    check("hund (Hund)" in p and "Fernseher" in p, "Eigene Dinge stehen im Auftrag an die KI")
    h._sim_ai = real_ai
    for x in (e1, e2):
        h.sim_finish(h.sim_get(x["id"]))
    a_nl = h.sim_nl("Starte 2 Simulationen in einer Welt mit Sofa, Katze und Gitarre mit Modell llama3.2:3b")
    check(a_nl and a_nl[1].get("dinge") == "Sofa, Katze und Gitarre" and a_nl[1].get("welt") == "leer" and a_nl[1].get("modell") == "llama3.2:3b",
          f"Eigene Welt + Modell per Sprache: {a_nl}")

    # Abgelenkt: Aufgabe offen, KI macht etwas anderes
    s_x = h.sim_start(1, {"tempo": "echtzeit", "befehle": ["Räum auf."]})[0]
    h._sim_apply(s_x, {"aktion": "spielen", "objekt": "ball", "minuten": 20, "gedanke": "Erst mal spielen."})
    ab = events(s_x["id"], "ereignis", "abgelenkt")
    check(ab and "Räum auf" in ab[0]["text"] and h.sim_summary(s_x)["abgelenkt"] == 1, f"Abgelenkt erkannt: {ab and ab[0]['text']}")
    h.sim_finish(s_x)

    # Löschen
    r = (await c.post("/j/sim", json={"aktion": "loeschen", "id": rid})).json()
    check(r.get("ok") and not (h.SIM_DIR / rid).exists() and h._q("SELECT 1 FROM facts WHERE ref=?", (f"sim:{rid}",)), "Löschen (Gehirn behält es)")
    await c.aclose()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    os._exit(1 if fehler else 0)


asyncio.run(main())
