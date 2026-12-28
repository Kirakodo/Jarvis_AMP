"""Puppenhaus der Simulationen: Zeichen erkennen und deuten, Pappmodelle als Wünsche, Auswahl-Tablett (Vorlieben), Putzen mit Markierungen,
Licht, Fernseher + Knopfpult, Raum vergrößern, Ball, zusammen essen, Einrichten nach dem kleinen Modell, „Jarvis pflegt selbst“, Sprache, HTTP.
Regel-KI statt Modell. Aufruf: python tests/sim_haus_test.py   Braucht: fastapi, httpx, psutil, numpy.
"""
import asyncio
import json
import os
import random
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-simhaus-"))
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
PLAN: list = []
PROMPTS: list = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    PROMPTS.append(messages[0]["content"])
    return {"text": json.dumps(PLAN.pop(0) if PLAN else {"aktion": "warten", "minuten": 30, "gedanke": "Hm."}), "source": "lokal"}


def neu(welt="puppenhaus", **x):
    return h.sim_start(1, {"welt": welt, "tempo": "echtzeit", "gehirn": "regeln", **x})[0]


def lauf(s, minuten=600, bis=None):
    """Sim-Zeit in Minutenschritten weiterdrehen (die echte Uhr steht), höchstens so lange, bis die Bedingung stimmt."""
    s["tempo"] = "normal"
    for _ in range(int(minuten)):
        if bis and bis():
            break
        h._sim_group_step([s], 1.0)
    s["tempo"] = "echtzeit"
    return bool(bis and bis())


def ev(s, art):
    return [e for e in h.sim_log_read(s["id"]) if e.get("art") == art]


def dinge(s):
    return h._sim_world(s)["dinge"]


def hat(s, n):
    return next((d for d in dinge(s) if d["n"] == n and not d.get("modell")), None)


def offen(s, art):
    return next((z for z in s["pflege"]["zeichen"] if z["art"] == art and z["status"] == "offen"), None)


def zeige(s, k):
    """Ein bestimmtes Zeichen jetzt zeigen lassen (sonst dauert es im Ablauf unterschiedlich lange)."""
    s["pflege"]["reaktion"].insert(0, h._ph_zeigen(s, k))
    s["figur"]["bis"] = s["t"]
    return lauf(s, 60, lambda: offen(s, k))


def frei_von_ueberlappung(s):
    M = [d for d in h._ph_moebel(h._sim_world(s))]
    return [(a["n"], b["n"]) for i, a in enumerate(M) for b in M[i + 1:] if a["x"] < b["x"] + b["b"] and b["x"] < a["x"] + a["b"] and a["y"] < b["y"] + b["t"] and b["y"] < a["y"] + a["t"]]


async def main():
    random.seed(7)
    for f in ("_db_init", "_p3_init", "_notes_init", "_listen_init", "_meet_init", "_as_init", "_thoughts_init"):
        getattr(h, f)()
    h.ai_chat = fake_ai
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://test")

    # --- Vom Karton zum Zimmer
    s = neu("karton")
    W = h._sim_world(s)
    P = s["pflege"]
    check(W["haus"] and W["stufe"] == "karton" and hat(s, "Decke") and hat(s, "Schale") and not hat(s, "Bett"), "Karton: nur Decke und Schale")
    check(lauf(s, 200, lambda: offen(s, "zimmer")), "Zeichen: klopft gegen die Pappwand")
    z = offen(s, "zimmer")
    check(sorted(z["auswahl"]) == sorted(["Richtiges Zimmer", "Andere Schale", "Ball"]), f"Drei Deutungen: {z['auswahl']}")
    v0 = P["vertrauen"]
    m = h.ph_deuten(s, z["id"], "Ball")
    check("schüttelt den Kopf" in m and P["vertrauen"] < v0 and offen(s, "zimmer") and "Ball" in z["raus"], f"Falsch gedeutet: {m}")
    m = h.ph_deuten(s, z["id"], "Richtiges Zimmer")
    check(W["stufe"] == "zimmer" and hat(s, "Bett") and not hat(s, "Decke") and P["vertrauen"] > v0 and not offen(s, "zimmer"), f"Richtig gedeutet: {m}")
    check(W["haus0"]["stufe"] == "karton" and W["haus_hist"][-1][1]["stufe"] == "zimmer", "Umbau steht mit Uhrzeit für den Zeitraffer da")
    lauf(s, 3)
    check(s["figur"]["aktion"] == "freuen", f"Reaktion ist zu sehen: {s['figur']['aktion']}")

    # --- Vorlieben über das Tablett
    s = neu()
    P = s["pflege"]
    check("vorlieben" not in json.dumps(h.sim_card(s)["pflege"]), "Karte verrät keine verborgenen Vorlieben")
    L = sorted(h.PH_ESSEN, key=lambda n: h._ph_mag(s, n))
    schlecht, gut = L[0], L[-1]
    m = h.ph_angebot(s, [schlecht, gut, L[8]])
    check(gut in m and next(d for d in dinge(s) if d["id"].startswith("tablett"))["teile"], f"Tablett: {m}")
    check(not P["kennt"], "Vor der Reaktion weiß man noch nichts")
    check(lauf(s, 60, lambda: P["kennt"].get(gut)), "Sie isst vom Tablett")
    check(P["kennt"][gut]["mag"] == 1 and P["kennt"].get(schlecht, {}).get("mag") == -1, f"Gelernt: {P['kennt']}")
    check(not any(d["id"].startswith("tablett") for d in dinge(s)) and ev(s, "gegessen"), "Tablett wird wieder weggenommen")
    e = next(e for e in h.sim_log_read(s["id"]) if e.get("pose") == "essen")
    check(e.get("essen") == gut and schlecht in e.get("beiseite", []), f"Bild weiß, was gegessen und weggeschoben wird: {e.get('essen')}, {e.get('beiseite')}")

    # --- Zeichen: Vorrat verstecken -> Regal
    check(lauf(s, 900, lambda: offen(s, "vorrat")), "Zeichen: versteckt Essen unter dem Bett")
    check(any(d["id"].startswith("paeckchen") for d in dinge(s)), "Päckchen liegt unter dem Bett")
    n0 = len(dinge(s))
    m = h.ph_geben(s, "Eimer") if not offen(s, "eimer") else ""
    m = h.ph_geben(s, "Vorratsregal")
    check("Richtig gedeutet" in m and not any(d["id"].startswith("paeckchen") for d in dinge(s)) and hat(s, "Vorratsregal")["vorrat"] == 6, f"{m} ({n0} Dinge vorher)")
    P["hunger"] = 60
    s["figur"]["bis"] = s["t"]
    P["reaktion"].clear()
    check(lauf(s, 120, lambda: (hat(s, "Vorratsregal") or {}).get("vorrat") == 5), "Mit Vorrat isst sie selbst, ohne zu betteln")

    # --- Wunsch aus Pappe
    check(lauf(s, 1500, lambda: h._ph_wuensche(P)), "Sie baut von selbst ein Pappmodell")
    w = h._ph_wuensche(P)[0]
    d = h._sim_thing(s, w["id"])
    check(d and d["modell"] == w["was"] and "Papp" in d["n"], f"Modell steht im Zimmer: {d and d['n']}")
    m = h.ph_wunsch(s)
    check(w["status"] == "erfuellt" and not h._sim_thing(s, w["id"]) and "Verstanden" in m, f"Wunsch erfüllt: {m}")
    check(not frei_von_ueberlappung(s), f"Nichts steht ineinander: {frei_von_ueberlappung(s)}")

    # --- Putzen: ohne Markierung falsch, danach genau richtig
    s = neu()
    P, W = s["pflege"], h._sim_world(s)
    alt = {d["id"]: (d["x"], d["y"]) for d in h._ph_moebel(W)}
    m = h.ph_putzen(s)
    check(any((d["x"], d["y"]) != alt[d["id"]] for d in h._ph_moebel(W)), f"Nach dem ersten Putzen steht etwas falsch: {m}")
    check(lauf(s, 60, lambda: W.get("marken")), "Sie schiebt zurück und klebt Markierungen")
    check(all((d["x"], d["y"]) == alt[d["id"]] and d.get("marke") for d in h._ph_moebel(W)), "Alles wieder am alten Platz, jedes Möbel markiert")
    h.ph_putzen(s)
    check(all((d["x"], d["y"]) == alt[d["id"]] for d in h._ph_moebel(W)), "Ab jetzt steht nach dem Putzen alles auf den Markierungen")
    k = hat(s, "Kommode")
    h.ph_stellen(s, "Tisch", [7.5, 7])
    check((hat(s, "Tisch")["x"], hat(s, "Tisch")["y"]) != alt["tisch"], "Umstellen geht")
    lauf(s, 40, lambda: (hat(s, "Tisch")["x"], hat(s, "Tisch")["y"]) == alt["tisch"])
    check((hat(s, "Tisch")["x"], hat(s, "Tisch")["y"]) == alt["tisch"] and k, "Knapp neben der Markierung: sie rückt es zurecht")

    # --- Fernseher, Knopfpult
    try:
        h._ph_tv(s, True)
        check(False, "Fernseher ohne Fernseher müsste scheitern")
    except RuntimeError as exc:
        check("kein Fernseher" in str(exc), f"Klarer Hinweis: {exc}")
    h.ph_geben(s, "Fernseher")
    m = h.ph_tun(s, {"was": "tv", "name": "fußball"})
    tv = hat(s, "Fernseher")["tv"]
    check(tv["an"] and h.PH_KANAL[tv["kanal"]] == "Fußball", f"Fernseher: {m}")
    h.ph_tun(s, {"was": "tv", "name": "aus"})
    check(not hat(s, "Fernseher")["tv"]["an"], "Fernseher aus")
    check(zeige(s, "knopf"), "Zeichen: drückt vor dem Fernseher in die Luft")
    check("Richtig" in h.ph_geben(s, "Fernbedienung") and h._ph_hat(s, "knopf|fernbed"), "Knopfpult passt")

    # --- Licht und Nacht
    s["t"] = 15 * 60.0                 # 23 Uhr
    s["werte"]["energie"] = 40
    P["hunger"] = 0
    h.ph_licht(s, "tag")
    P["reaktion"].clear()
    s["figur"]["bis"] = s["t"]
    check(lauf(s, 60, lambda: offen(s, "licht")), "Zeichen: zu hell zum Schlafen")
    m = h.ph_licht(s, "aus")
    check(not offen(s, "licht") and h._ph_licht(s) == "aus", f"Licht aus gelöst: {m}")
    check(lauf(s, 200, lambda: s["figur"]["aktion"] == "schlafen"), "Dann schläft sie")

    # --- Tor, Ball, zusammen essen, Raum, Modell-Zimmer
    s = neu()
    P, W = s["pflege"], h._sim_world(s)
    h.ph_geben(s, "Ball"), h.ph_geben(s, "Eimer"), lauf(s, 20)
    check(zeige(s, "tor") and "Richtig" in h.ph_geben(s, "Tor"), "Zeichen: Ball in den Eimer -> Tor")
    m = h.ph_ball(s)
    check(lauf(s, 60, lambda: P["tore"] + P["gehalten"] == 5), f"Ball gespielt: {m} {P['tore']}:{P['gehalten']}")
    v0 = P["vertrauen"]
    check(zeige(s, "besuch") and any(d["id"].startswith("stuhl2") for d in dinge(s)), "Zeichen: Tisch für zwei gedeckt")
    h.ph_mitessen(s)
    check(lauf(s, 90, lambda: any("zusammen gegessen" in x["text"] for x in P["heft"])) and P["vertrauen"] > v0 + 10 and not any(d.get("requisit") for d in dinge(s)), "Zusammen gegessen, Vertrauen steigt")
    b0 = W["w"]
    m = h.ph_raum(s)
    check(W["w"] == b0 + 6 and W["haus_hist"][-1][1]["w"] == b0 + 6 and W["haus0"]["w"] == b0, f"Raum: {m}")
    check(zeige(s, "diorama"), "Zeichen: baut das Zimmer klein nach")
    plan = next(d for d in dinge(s) if d.get("plan"))["plan"]
    h.ph_einrichten(s)
    check(sum(1 for i, p in plan.items() if h._sim_thing(s, i) and [h._sim_thing(s, i)["x"], h._sim_thing(s, i)["y"]] == p) >= len(plan) - 1 and not frei_von_ueberlappung(s),
          f"Eingerichtet wie im Modell: {frei_von_ueberlappung(s)}")
    try:
        h.ph_raum(s), h.ph_raum(s), h.ph_raum(s)
        check(False, "Unbegrenzt vergrößern")
    except RuntimeError as exc:
        check("Größer geht es" in str(exc), str(exc))

    # --- Jarvis pflegt selbst: mehrere Tage ohne Zutun, versteht immer mehr
    s = neu("karton")
    P, W = s["pflege"], h._sim_world(s)
    h.ph_auto(s, True)
    lauf(s, 3 * 1440)
    check(W["stufe"] == "zimmer" and P["essen_n"] >= 4 and len(P["fertig"]) >= 5 and any(w["status"] == "erfuellt" for w in P["wuensche"]),
          f"Jarvis pflegt 3 Tage: verstanden {P['fertig']}, {P['essen_n']} Mahlzeiten, Vertrauen {P['vertrauen']}")
    check(P["vertrauen"] >= 40 and not frei_von_ueberlappung(s), f"Vertrauen gewachsen, nichts ineinander: {frei_von_ueberlappung(s)}")
    check(any("zum ersten Mal" in e.get("text", "") for e in h.sim_log_read(s["id"])) or h._kv_get("sim_ph_wissen", {}), "Jarvis erklärt, was er tut, und merkt sich Gelerntes")
    aktionen = [e for e in h.sim_log_read(s["id"]) if e.get("typ") == "aktion"]
    # Wirklich geschlafen: „dauer“ ist nur geplant. Weckt sie etwas, zählt die Zeit bis zur nächsten Aktion (sonst zählt derselbe Schlaf doppelt)
    danach = [e["t"] for e in aktionen[1:]] + [s["t"]]
    schlaf = sum(min(e["dauer"], n - e["t"]) for e, n in zip(aktionen, danach) if e["aktion"] == "schlafen")
    check(3 * 300 <= schlaf <= 3 * 720, f"Sie schläft nachts: {schlaf / 60 / 3:.1f} Std. je Tag")
    check(s["pflege"]["hunger"] < 95, f"Sie hungert nicht: {P['hunger']:.0f}")
    t = h.sim_summary(s)["text"]
    check("mag " in t and "Vertrauen" in t, f"Auswertung/Gehirn: {t[-200:]}")
    json.dumps(s, default=str)

    # --- Sprachmodell: Prompt und eigener Wunsch
    s = neu(gehirn="ki")
    p = h._sim_prompt(s)[0]["content"]
    check("dein Pfleger" in p and '"wunsch"' in p and "Du isst gern" in p, "Prompt kennt Pfleger, Vorlieben und Wunsch")
    check('"wunsch"' not in h._sim_prompt(neu("garten"))[0]["content"], "Andere Welten bleiben, wie sie waren")
    h._sim_apply(s, {"aktion": "nachdenken", "minuten": 10, "gedanke": "Ich will schaukeln.", "wunsch": "Schaukel"})
    check(s["figur"]["aktion"] == "modell", "Eigener Wunsch des Sprachmodells wird ein Pappmodell")
    s["gehirn"] = "regeln"
    check(lauf(s, 60, lambda: h._ph_wuensche(s["pflege"])) and "Schaukel" in h.ph_wunsch(s), "… und lässt sich erfüllen")

    # --- Befehl geht vor, Gott-Modus geht weiter
    h.sim_command(s, "Räum auf")
    lauf(s, 15)
    check(s["figur"].get("aufgabe") is not None or s["figur"]["aktion"] in ("aufraeumen", "freuen"), f"Befehl geht vor Zeichen: {s['figur']['aktion']}")
    h.sim_gott(s, "regen")

    # --- HTTP
    j = (await c.post("/j/sim", json={"aktion": "pflege", "id": s["id"], "was": "angebot", "name": "Apfel, Brot"})).json()
    check(j.get("ok") and j["pflege"]["heft"] is not None, f"HTTP Tablett: {j.get('meldung')}")
    j = (await c.post("/j/sim", json={"aktion": "pflege", "id": s["id"], "was": "quatsch"})).json()
    check("Möglich" in j.get("fehler", ""), "Unbekanntes wird erklärt")
    j = (await c.get(f"/j/sim/{s['id']}")).json()
    check(j["haus"] and j["pflege"]["essen"] and j["welt_def"]["haus"], "Karte mit Haus und Pflege")
    j = (await c.get("/j/sim")).json()
    check("puppenhaus" in j["welten"] and "puppenhaus" in j["vorlagen"], "Welt und Vorlage im Fenster „Neu“")

    # --- Sprache
    for x in list(h._sims.values()):
        if x["status"] != "fertig":
            h.sim_finish(x)
    r = h.sim_nl("Starte ein Puppenhaus")
    check(r == ("sim_starten", {"welt": "puppenhaus", "anzahl": 1}), f"Start: {r}")
    res = await h.tool_run(*r, {"dev": "t", "origin": "test"})
    check(res["_client"]["sim"].get("ansicht") == "3d", f"Öffnet als Hologramm: {res.get('meldung')}")
    s = next(x for x in h._sims.values() if x["status"] == "laeuft")
    for t, was, name in [("Biete Sim 1 Apfel, Gurke und Karotte an", "angebot", "Apfel, Gurke, Karotte"), ("Gib Sim 1 etwas zu essen", "angebot", None), ("Füttere Simulation 1", "angebot", None),
                         ("Gib Sim 1 einen Apfel", "angebot", "Apfel"), ("Stell Sim 1 ein Sofa hin", "geben", "Sofa"), ("Erfüll Sim 1 den Wunsch", "wunsch", None),
                         ("Mach bei Sim 1 das Licht aus", "licht", "aus"), ("Mach das Licht im Puppenhaus an", "licht", "tag"), ("Vergrößere den Raum von Sim 1", "raum", None),
                         ("Mach bei Sim 1 sauber", "putzen", None), ("Spiel mit Sim 1 Ball", "ball", None), ("Iss mit Sim 1", "mitessen", None), ("Kümmere dich selbst um Sim 1", "auto", "an"),
                         ("Kümmere dich nicht mehr um Sim 1", "auto", "aus"), ("Richte Sim 1 nach dem Modell ein", "einrichten", None), ("Schalte bei Sim 1 den Fernseher aus", "tv", "aus"),
                         ("Zeig Sim 1 im Fernsehen Fußball", None, None)]:
        r = h.sim_nl(t)
        if was:
            check(r and r[0] == "sim_pflege" and r[1]["was"] == was and (name is None or r[1].get("name") == name), f"„{t}“ -> {r}")
    for t, tool in [("Was mag Sim 1?", "sim_heft"), ("Was braucht Sim 1 gerade?", "sim_heft"), ("Zeig mir das Puppenhaus", "sim_zeigen"), ("Gib Simulation 1 fünf Holz", "sim_gott"),
                    ("Sag Sim 1: räum auf", "sim_befehl"), ("Wie läuft Sim 1?", "sim_status"), ("Was macht Sim 1?", "sim_status"), ("Beende Simulation 1", "sim_steuern")]:
        r = h.sim_nl(t)
        check(r and r[0] == tool, f"„{t}“ -> {r}")
    for t in ["Mach das Licht aus", "Spiel Musik", "Was mag ich?", "Vergrößere die Schrift", "Schalte den Fernseher aus"]:
        check(h.sim_nl(t) is None, f"Nicht gemeint: „{t}“ -> {h.sim_nl(t)}")
    for t, wort in [("Mach bei Sim 1 das Licht aus", "Licht bei"), ("Biete Sim 1 Apfel und Brot an", "Tablett"), ("Was mag Sim 1?", "Vertrauen"), ("Mach bei Sim 1 sauber", "Geputzt")]:
        r = await h.phase2_intent(t, "test")
        check(r and wort in str(r.get("say")), f"Ganzer Weg „{t}“: {r and r.get('say')}")

    # Puppenhaus-Namen dürfen nichts überschreiben (hud_server ist eine Datei: „_ph“ gehörte schon den Handys, die HA-Brücke fiel dadurch aus)
    import ast
    import collections
    D = collections.Counter(n.name for n in ast.parse(open(h.__file__, encoding="utf-8").read()).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    check(not [k for k, v in D.items() if v > 1 and k.startswith(("_ph", "ph_", "_pflege", "_sim", "sim_"))], "Kein Funktionsname doppelt vergeben")
    await c.aclose()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    os._exit(1 if fehler else 0)


asyncio.run(main())
