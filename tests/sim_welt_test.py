"""Simulationen verändern ihre Welt: Bauen (Baustelle wächst), Pflanzen (wachsen nur mit Wasser, Früchte, welk), Ernten, Sammeln,
Abbauen, Umstellen, Anmalen, Werke, Unordnung/Aufräumen, gemeinsame Welt, Zeitraffer-Verlauf. Test-KI und Regel-KI statt Modell.
Aufruf: python tests/sim_welt_test.py   Braucht: fastapi, httpx, psutil, numpy.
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
tmp = Path(tempfile.mkdtemp(prefix="hud-simwelt-"))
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
PLAN: list = []          # Antworten der Test-KI der Reihe nach (danach: warten)
PROMPTS: list = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    PROMPTS.append(messages[0]["content"] + "\n" + messages[-1]["content"])
    d = PLAN.pop(0) if PLAN else {"aktion": "warten", "minuten": 30, "gedanke": "Ich schaue mir an, was ich gemacht habe."}
    return {"text": json.dumps(d), "source": "lokal"}


async def until(cond, sek=20.0):
    t0 = asyncio.get_event_loop().time()
    while asyncio.get_event_loop().time() - t0 < sek:
        if cond():
            return True
        await asyncio.sleep(0.05)
    return False


def events(sid, typ=None, art=None):
    return [e for e in h.sim_log_read(sid) if (typ is None or e.get("typ") == typ) and (art is None or e.get("art") == art)]


def W(sid):
    return h._sim_world(h.sim_get(sid))


def ding(sid, pred):
    return [d for d in W(sid)["dinge"] if pred(d)]


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._as_init()
    h._thoughts_init()
    h.ai_chat = fake_ai
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://test")

    # Befehle verstehen (Regel-KI)
    for t, akt, was in [("Bau ein Baumhaus im Garten", "bauen", "Baumhaus"), ("Pflanze 3 Tomaten ins Beet", "pflanzen", "Tomaten"),
                        ("Bitte baue dir eine kleine Hütte", "bauen", "Hütte"), ("Säe Sonnenblumen", "pflanzen", "Sonnenblumen"),
                        ("Bau Kartoffeln an", "pflanzen", "Kartoffeln"), ("Reiß den Zaun ab", "abbauen", ""), ("Ernte die Äpfel", "ernten", ""),
                        ("Streich die Bank blau", "anmalen", ""), ("Räum auf", "aufraeumen", ""), ("Gieß die Blumen", "giessen", "")]:
        s0 = {"welt_def": h.sim_build_world("garten", [], "", "oben", 32)}
        a = h._sim_match_task(s0, t)[0]
        w = h._sim_was(t, akt) if was else ""
        check(a == akt and (not was or w == was), f"Befehl „{t}“ -> {a} {w!r}")
    check(h._sim_einzahl("Tomaten") == "Tomate" and h._sim_einzahl("Kartoffeln") == "Kartoffel" and h._sim_anzahl("Pflanz 3 Tomaten") == 3, "Einzahl/Anzahl")

    # 1) Regel-KI baut ein Baumhaus und pflanzt Tomaten: man sieht es in der Welt, mit Uhrzeiten für den Zeitraffer
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 1, "einstellungen": {"welt": "garten", "gehirn": "regeln", "tempo": "max", "dauer_min": 3 * 1440,
                                                                                        "befehle": ["Bau ein Baumhaus", "Pflanze 3 Tomaten ins Beet"]}})).json()
    rid = r["sims"][0]["id"]
    ok = await until(lambda: h.sim_get(rid)["status"] == "fertig", 60)
    check(ok, f"Regel-KI läuft durch: {h.sim_get(rid)['status']}")
    bh = ding(rid, lambda d: d["n"] == "Baumhaus")
    check(bh and bh[0].get("bau", {}).get("p") == 100 and not bh[0].get("bau_offen") and "klettern" in bh[0]["akt"], f"Baumhaus steht fertig in der Welt: {bh and bh[0].get('bau', {}).get('p')}")
    seg = bh[0]["bau"]["seg"] if bh else []
    check(len(seg) >= 3 and seg[0][2] == 0 and abs(seg[-1][3] - 100) < .6 and all(a[1] <= b[0] + 1e-6 for a, b in zip(seg, seg[1:])),
          f"Bau wächst über mehrere Runden mit Uhrzeiten: {len(seg)} Abschnitte")
    check(bh and bh[0]["neu_t"] == 0 or (bh and bh[0]["neu_t"] < seg[0][0] + 1), "Baustelle hat Entstehungszeit")
    check(events(rid, "ereignis", "baustelle") and events(rid, "ereignis", "gebaut"), "Ereignisse Baustelle + Gebaut im Protokoll")
    auf = h.sim_get(rid)["aufgaben"]
    check(all(a["status"] == "erledigt" for a in auf), f"Beide Aufgaben erledigt: {[a['status'] for a in auf]}")
    tom = sorted(ding(rid, lambda d: d["n"] == "Tomate"), key=lambda d: d["neu_t"])[:3]      # die ersten drei = die Aufgabe (später pflanzt sie aus Langeweile mehr)
    beet = next(d for d in W(rid)["dinge"] if d["id"] == "beet")
    check(len(tom) == 3 and all(d.get("beet_von") == "beet" and beet["x"] <= d["x"] < beet["x"] + beet["b"] and beet["y"] <= d["y"] < beet["y"] + beet["t"] for d in tom),
          f"3 Tomaten stehen im Beet: {[(d['x'], d['y']) for d in tom]}")
    check(all(d.get("stufe", 0) >= 2 and d.get("hist") for d in tom), f"Tomaten sind gewachsen (Verlauf): {[d.get('stufe') for d in tom]}")
    check(events(rid, "ereignis", "gewachsen"), "Wachsen steht im Protokoll")
    st = h.sim_summary(h.sim_get(rid))
    check("Baumhaus" in st["text"] and "Pflanzen gesetzt" in st["text"], f"Auswertung nennt Bauen + Pflanzen: {st['text'][:200]}")
    card = h.sim_card(h.sim_get(rid), True)
    check(card["welt_stand"]["gebaut"] >= 1 and card["welt_stand"]["gepflanzt"] >= 3, f"Karte zeigt Welt-Stand: {card['welt_stand']}")

    # 2) Pflanzen ohne Wasser werden welk und vertrocknen, mit Wasser tragen sie Früchte
    s = h.sim_get(rid)
    s2 = {"id": "s00000001", "t": 0.0, "figur": {"pos": [5, 5, 0]}, "statistik": {}, "welt_def": h.sim_build_world("leer", [], "", "oben", 24), "gruppe": "", "name": "T",
          "aufgaben": [], "gedaechtnis": []}
    h._sims[s2["id"]] = s2
    s2["figur"]["welt"] = {"art": "pflanzen", "obj": "", "start": 0, "plan": 20, "was": "Tomate", "n": 2, "frei": "2 Tomaten"}
    s2["t"] = 20.0
    h._sim_welt_ende(s2)
    p = [d for d in s2["welt_def"]["dinge"] if d.get("pflanze")]
    check(len(p) == 2 and p[0]["stufe"] == 0, "Pflanzen ohne Beet neben die Figur gesetzt")
    h._sim_welt_tick(s2, 20 + 16 * 60)
    check(p[0]["durst"] and p[0]["stufe"] >= 2, f"Nach 16 Std. ohne Gießen: durstig, Stufe {p[0]['stufe']}")
    h._sim_welt_tick(s2, 20 + 26 * 60)
    check(p[0]["welk"] and p[0]["farbe"] == "#a1887f", "Nach 10 Std. trocken: welk (braun)")
    s2["t"] = 20 + 26 * 60
    s2["figur"]["pos"] = [p[0]["x"], p[0]["y"], 0]
    s2["figur"]["welt"] = {"art": "giessen", "obj": p[0]["id"], "start": s2["t"] - 10, "plan": 10}
    h._sim_welt_ende(s2)
    check(not p[0]["welk"] and not p[0]["durst"] and p[0]["pflanze"]["wasser"] == 100, "Gießen macht sie wieder frisch")
    for i in range(1, 6):
        h._sim_welt_tick(s2, s2["t"] + i * 600)
        p[0]["pflanze"]["wasser"] = 100.0
    check(p[0]["stufe"] == 4 and p[0]["frucht"] >= 3, f"Mit Wasser erntereif mit Früchten: Stufe {p[0]['stufe']}, {p[0]['frucht']} Früchte")
    s2["t"] += 3600
    s2["figur"]["welt"] = {"art": "ernten", "obj": p[0]["id"], "start": s2["t"] - 15, "plan": 15}
    n = p[0]["frucht"]
    h._sim_welt_ende(s2)
    check(s2["inventar"].get("Tomaten") == n and p[0]["frucht"] == 0, f"Ernten: {s2.get('inventar')}")
    h._sim_welt_tick(s2, s2["t"] + 9000)
    check(p[1]["stufe"] == -1 and p[1]["welk"], "Ohne Wasser vertrocknet die zweite Pflanze")

    # 3) Sprachmodell: baut eine Hütte (mehrere Runden), malt sie blau an, stellt sie um, pflanzt, bastelt, räumt auf, baut ab
    PLAN[:] = [{"aktion": "bauen", "frei": "Hütte", "minuten": 200, "gedanke": "Ich baue mir eine Hütte."},
               {"aktion": "bauen", "objekt": "", "minuten": 200, "gedanke": "Weiter an der Hütte."},
               {"aktion": "bauen", "objekt": "", "minuten": 200, "gedanke": "Gleich fertig."},
               {"aktion": "anmalen", "objekt": "bau_huette", "frei": "blau", "minuten": 20, "gedanke": "Blau ist schön."},
               {"aktion": "umstellen", "objekt": "bett", "frei": "neben fenster", "minuten": 15, "gedanke": "Das Bett ans Fenster."},
               {"aktion": "eigene", "frei": "Ich baue eine Sandburg", "minuten": 200, "gedanke": "Eine Sandburg!"},
               {"aktion": "basteln", "objekt": "tisch", "minuten": 40, "neues_ding": "Vogelhaus", "gedanke": "Ich bastle ein Vogelhaus."},
               {"aktion": "pflanzen", "frei": "2 Sonnenblumen", "minuten": 20, "gedanke": "Etwas Farbe."},
               {"aktion": "abbauen", "objekt": "werk_vogelhaus", "minuten": 20, "gedanke": "Doch nicht."}]
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 1, "einstellungen": {"welt": "zimmer", "gehirn": "ki", "tempo": "max", "befehle": []}})).json()
    kid = r["sims"][0]["id"]
    ok = await until(lambda: not PLAN and h.sim_get(kid)["figur"].get("aktion") == "warten", 30)
    check(ok, f"Test-KI hat alle Schritte gemacht (noch {len(PLAN)})")
    await c.post("/j/sim", json={"aktion": "stopp", "id": kid})
    hu = ding(kid, lambda d: d["n"] == "Hütte")
    check(hu and hu[0]["bau"]["p"] == 100 and hu[0].get("fertig") and "schlafen" in hu[0]["akt"], f"Hütte fertig gebaut: {hu and hu[0]['bau']['p']}")
    check(hu and hu[0]["farbe"] == "#1e88e5" and hu[0]["orig"]["farbe"] != "#1e88e5" and any("farbe" in x[1] for x in hu[0]["hist"]), "Hütte blau angemalt (mit Verlauf)")
    bett = ding(kid, lambda d: d["id"] == "bett")[0]
    check("x" in bett.get("orig", {}) and (bett["x"], bett["y"]) != (bett["orig"]["x"], bett["orig"]["y"]), f"Bett umgestellt: {bett.get('orig')} -> {bett['x'], bett['y']}")
    check(ding(kid, lambda d: d["n"] == "Sandburg" and d.get("bau")), "„eigene: Ich baue eine Sandburg“ wird eine Baustelle")
    check(len(ding(kid, lambda d: d["n"] == "Sonnenblume")) == 2, "2 Sonnenblumen gepflanzt")
    ent = W(kid).get("entfernt") or []
    check(any(d["n"] == "Vogelhaus" and d.get("weg_t") and d.get("neu_t") is not None for d in ent), "Vogelhaus erst gebastelt, dann abgebaut (bleibt im Verlauf)")
    check(any(e["art"] == "hergestellt" for e in events(kid, "ereignis")) and events(kid, "ereignis", "abgebaut"), "Neu gemacht + abgebaut im Protokoll")
    pr = [p_ for p_ in PROMPTS if "bauen (Neues" in p_]
    check(pr and any("Baustelle" in p_ and "% fertig" in p_ for p_ in PROMPTS), "Die KI sieht, was sie bauen kann und wie weit die Baustelle ist")
    check(h.sim_get(kid)["inventar"].get("Teile") or h.sim_get(kid)["inventar"].get("Holz"), f"Abbauen gibt Material: {h.sim_get(kid).get('inventar')}")

    # 4) Unordnung und Aufräumen
    s3 = h.sim_get(kid)
    for i in range(3):
        h._sim_add(s3, {"id": "muell", "n": "Krümel", "x": 3 + i, "y": 3, "z": 0, "b": 1, "t": 1, "hoehe": .08, "farbe": "#bcaaa4", "akt": ["aufraeumen"], "muell": True})
    nm = len(ding(kid, lambda d: d.get("muell")))
    check(nm >= 3 and any(f"Unordnung an {nm} Stellen" in m["content"] for m in h._sim_prompt(s3)), f"Unordnung steht zusammengefasst im Auftrag ({nm})")
    s3["t"] += 8 * nm
    s3["figur"].update({"pos": [3, 3, 0], "welt": {"art": "aufraeumen", "obj": "", "start": s3["t"] - 8 * nm, "plan": 8 * nm}})
    h._sim_welt_ende(s3)
    check(not ding(kid, lambda d: d.get("muell")), "Aufräumen entfernt die Unordnung")

    # 5) Gemeinsame Welt: was eine KI baut, sehen alle (auch nach Neustart mit eigenen Kopien)
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 2, "einstellungen": {"welt": "garten", "gehirn": "regeln", "tempo": "normal", "gemeinsam": True}})).json()
    g1, g2 = r["sims"][0]["id"], r["sims"][1]["id"]
    await c.post("/j/sim", json={"aktion": "pause", "id": g1})
    await c.post("/j/sim", json={"aktion": "pause", "id": g2})
    A, B = h.sim_get(g1), h.sim_get(g2)
    B["welt_def"] = json.loads(json.dumps(B["welt_def"]))        # wie nach einem Neustart
    A["figur"]["welt"] = None
    h._sim_apply(A, {"aktion": "bauen", "frei": "Brunnen", "minuten": 30, "gedanke": "Ein Brunnen für alle."})
    check(any(d["n"] == "Brunnen" and d.get("bau_offen") for d in B["welt_def"]["dinge"]), "Die andere KI sieht die Baustelle in ihrer Welt")
    check(any("Brunnen" in m["content"] and "von " + A["name"] in m["content"] for m in h._sim_prompt(B)), "… und weiß, wer sie baut")

    # 6) Feuer, das nicht gelöscht wird, lässt ein Ding verkohlen
    s4 = h.sim_get(g2)
    s4["spielwerte"] = True
    s4["werte"].update({"hunger": 10.0, "leben": 100.0, "verteidigung": 0.0})
    s4["gefahr"] = {"art": "feuer", "text": "Feuer", "t": s4["t"], "bis": s4["t"] + 1, "schaden": 1, "hilft": ["loeschen"], "pos": [1, 1, 0], "ding": "bank"}
    s4["figur"]["aktion"] = "warten"
    h._sim_patch(s4, "bank", {"brennt": True, "brand": {"t": s4["t"], "bis": s4["t"] + 1, "kette": 3}})
    h._sim_values_tick(s4, 5)
    bank = next(d for d in s4["welt_def"]["dinge"] if d["id"] == "bank")
    check(bank.get("verbrannt") and bank["n"].startswith("Verkohlt") and events(g2, "ereignis", "verbrannt"), "Ungelöschtes Feuer: Bank verkohlt")

    # 8) Befehle werden wirklich ausgeführt: „Zerstöre alles“ verstehen, Sprachmodell darf den Befehl nur einmal übergehen
    s0 = {"welt_def": h.sim_build_world("garten", [], "", "oben", 32)}
    for t in ("Zerstöre alles", "Mach alles kaputt", "Spreng die Hütte", "Fäll den Baum"):
        check(h._sim_match_task(s0, t)[0] == "abbauen", f"Befehl „{t}“ -> abbauen")
    check(h._sim_alles("Zerstöre alles") and not h._sim_alles("Reiß den Zaun ab"), "„alles“ erkannt")
    PLAN[:] = [{"aktion": "umhergehen", "minuten": 20, "gedanke": "Ich genieße die Bewegung."} for _ in range(400)]
    r = (await c.post("/j/sim", json={"aktion": "start", "anzahl": 1, "einstellungen": {"welt": "garten", "tempo": "max", "dauer_min": 4 * 1440,
                                                                                        "befehle": ["Zerstöre alles"]}})).json()
    zid = r["sims"][0]["id"]
    n0 = len(h._sim_abbaubar(W(zid)))
    ok = await until(lambda: h.sim_get(zid)["aufgaben"][0]["status"] == "erledigt" or h.sim_get(zid)["status"] == "fertig", 60)
    await c.post("/j/sim", json={"aktion": "pause", "id": zid})
    zs = h.sim_get(zid)
    check(ok and zs["aufgaben"][0]["status"] == "erledigt", f"„Zerstöre alles“ wird trotz Sprachmodell, das nur umhergeht, erledigt: {zs['aufgaben'][0]}")
    check(n0 >= 3 and not h._sim_abbaubar(W(zid)), f"Alles abgebaut: vorher {n0}, jetzt {[d['n'] for d in h._sim_abbaubar(W(zid))]}")
    check(len(events(zid, "ereignis", "abgebaut")) >= n0, f"Jedes Abbauen steht im Protokoll: {len(events(zid, 'ereignis', 'abgebaut'))}")
    check(events(zid, "ereignis", "abgelenkt") and any("übergangen" in e["text"] for e in events(zid, "system")), "Ablenkung gemessen, dann Befehl ausgeführt (Vermerk)")
    check(any("Passende Aktion: \"abbauen\"" in p_ for p_ in PROMPTS), "Auftrag an die KI nennt die passende Aktion")
    # Sprachmodell meldet zu früh „erledigt“: zählt bei Welt-Aufgaben nicht
    s5 = h.sim_start(1, {"welt": "garten", "tempo": "echtzeit", "befehle": ["Bau ein Baumhaus"]})[0]
    h._sim_apply(s5, {"aktion": "bauen", "frei": "Baumhaus", "minuten": 10, "fuer_aufgabe": 0, "aufgabe_erledigt": 0, "gedanke": "Fertig!"})
    check(s5["aufgaben"][0]["status"] == "offen", "Zu frühes „erledigt“ bei Bau-Befehl wird ignoriert")
    h.sim_finish(s5)
    # Neuer Befehl ersetzt den alten (live), „danach …“ kommt hinten dran
    s6 = h.sim_start(1, {"welt": "garten", "tempo": "echtzeit", "gehirn": "regeln", "befehle": ["Zerstöre alles"]})[0]
    h.sim_command(s6, "Bau ein Baumhaus")
    A6 = s6["aufgaben"]
    check(A6[0]["status"] == "ersetzt" and A6[1]["status"] == "offen" and h._sim_rules(s6)["aktion"] == "bauen", f"Neuer Befehl ersetzt den alten: {[a['status'] for a in A6]}")
    h.sim_command(s6, "Danach pflanz 3 Tomaten")
    check([a["status"] for a in A6] == ["ersetzt", "offen", "offen"] and h._sim_rules(s6)["aktion"] == "bauen", "„Danach …“ kommt hinten dran")
    check(any("ersetzt" in e["text"] for e in events(s6["id"], "system")), "Ersetzen steht im Protokoll")
    h.sim_finish(s6)
    PLAN[:] = []

    # 7) HTTP: Welt kommt mit Verlauf beim HUD an
    j = (await c.get(f"/j/sim/{kid}/log?ab=0&n=10")).json()
    check(any(d.get("hist") for d in j["welt_def"]["dinge"]) and j["welt_def"].get("entfernt"), "Protokoll-Abruf liefert Welt mit Verlauf + Entferntem")

    await c.aclose()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    os._exit(1 if fehler else 0)


asyncio.run(main())
