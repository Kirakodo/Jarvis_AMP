"""Puppenhaus Teil 2, „das Leben“: Nähe, Wörter, Loben, Gesundheit, Haustier, Besuch, Kleidung, Feste, Geschenke, Garten, Briefe, Spiele, Wetter,
Stromausfall, Träume, Tagebuch, Album, Erfolge, Überraschungen, Jarvis pflegt selbst, Zeitraffer-Daten, Sprache, HTTP. Regel-KI statt Modell.
Aufruf: python tests/sim_leben_test.py   Braucht: fastapi, httpx, psutil, numpy.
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
tmp = Path(tempfile.mkdtemp(prefix="hud-simleben-"))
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


def tu(s, was, name="", **x):
    return h.ph_tun(s, {"was": was, "name": name, **x})


def geht_nicht(s, was, name="", **x):
    try:
        return "" if tu(s, was, name, **x) else ""
    except RuntimeError as e:
        return str(e)


async def main():
    random.seed(11)
    for f in ("_db_init", "_p3_init", "_notes_init", "_listen_init", "_meet_init", "_as_init", "_thoughts_init"):
        getattr(h, f)()
    h.ai_chat = fake_ai
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://test")
    s = neu()
    P, W = h._pflege(s, True), h._sim_world(s)
    L = h._phl(s)
    lauf(s, 30)

    # --- Nähe, Loben, Wörter
    v = P["vertrauen"]
    tu(s, "streicheln")
    check(P["vertrauen"] > v and ev(s, "pflege")[-1]["hand"] == "streicheln", "Streicheln: Vertrauen steigt, Hand kommt")
    v = P["vertrauen"]
    tu(s, "streicheln")
    check(P["vertrauen"] - v < 1.5, "Dauer-Streicheln bringt nicht immer mehr Vertrauen")
    tu(s, "loben")
    check(any(x > 0 for x in L["regel"].values()), f"Lob merkt sich, was gut war: {L['regel']}")
    for _ in range(4):
        tu(s, "wort", "Apfel")
    check("Apfel" in [L["worte"][k]["wort"] for k in h._phl_kann(L)] and ev(s, "wort"), "Wort nach mehrmals Vorsprechen gelernt")
    check(lauf(s, 60, lambda: any(e.get("laut") for e in h.sim_log_read(s["id"]) if e["typ"] == "aktion")), "Gesprochenes Wort steht am Ablauf (Sprechblase)")

    # --- Gesundheit
    L["krank"] = {"t": s["t"]}
    check("gesund" in tu(s, "medizin") and not L["krank"], "Medizin macht gesund")
    check("gesund" in tu(s, "medizin"), "Gesunde brauchen keine Medizin")
    L["sauber"] = 5
    tu(s, "waschen")
    check(L["sauber"] == 100, "Baden macht sauber")

    # --- Haustier, Besuch, Kleidung
    check("Mimi" in tu(s, "tier", "eine Katze namens Mimi") and W["tier"] == {"art": "katze", "name": "Mimi"}, "Haustier mit eigenem Namen")
    check("wohnt schon" in geht_nicht(s, "tier", "Katze"), "Dasselbe Tier nicht doppelt")
    L["tier"]["hunger"] = 90
    tu(s, "futter")
    check(L["tier"]["hunger"] < 50, "Füttern hilft gegen Hunger")
    check("Momo" in tu(s, "gast", "Momo") and W["gast"]["name"] == "Momo", "Besuch ist da")
    check("schon zu Besuch" in geht_nicht(s, "gast", "Pip"), "Nur ein Besuch zur Zeit")
    check(lauf(s, 400, lambda: not W.get("gast")), "Besuch geht wieder")
    h._ph_mag, mag = (lambda s, n: 1), h._ph_mag
    tu(s, "kleid", "Zipfelmütze")
    check(W["kleid"][s["id"]]["kopf"] == "zipfel", f"Zipfelmütze ist nicht irgendeine Mütze: {W['kleid']}")
    tu(s, "kleid", "Schal")
    tu(s, "kleid", "Hemd in rot")
    check(W["kleid"][s["id"]]["hals"] == "schal" and W["kleid"][s["id"]].get("hemd"), "Schal und Hemd dazu")
    tu(s, "kleid", "ausziehen")
    check(not W["kleid"][s["id"]], "Ausziehen")
    h._ph_mag = mag

    # --- Fest, Geschenk, Zimmer, Garten
    tu(s, "fest", "Weihnachten")
    check(W["fest"] == "weihnachten" and any(d["id"].startswith("fest") for d in dinge(s)), "Fest mit Tannenbaum")
    tu(s, "fest", "vorbei")
    check(not W["fest"] and not any(d.get("festding") for d in dinge(s)), "Fest vorbei, Deko weg")
    tu(s, "geschenk", "Kuscheltier")
    check(any(d["n"] == "Geschenk" for d in dinge(s)) and lauf(s, 60, lambda: hat(s, "Kuscheltier")) and not any(d["n"] == "Geschenk" for d in dinge(s)), "Geschenk ausgepackt")
    tu(s, "wand", "grün")
    tu(s, "boden", "dunkel")
    check(W["wand"] == h.PHL_FARBE["grün"] and W["boden"] == h.PHL_BODEN["dunkel"], "Gestrichen und neuer Boden")
    check("Blumenkasten" in geht_nicht(s, "saeen", "Tomaten"), "Säen braucht einen Blumenkasten")
    tu(s, "geben", "Blumenkasten")
    tu(s, "saeen", "Tomaten")
    check(lauf(s, 90, lambda: any(d.get("pflanze") and "Tomate" in d["n"] for d in dinge(s))), "Tomaten gesät")
    check(h._sim_pflanz_vorlage("Zimmerpflanze")["frucht"] is False, "Zimmerpflanze trägt keine Früchte")

    # --- Briefe
    h._phl_brief_fertig(s)
    b = L["briefe"][-1]
    check(b["von"] == "sie" and b["zeichen"] and hat(s, "Brief für dich"), "Brief liegt im Zimmer")
    check(b["sinn"] in tu(s, "brief") and not hat(s, "Brief für dich"), "Brief gelesen, Umschlag weg")
    v = P["vertrauen"]
    L["mal"].pop("brief", None)
    tu(s, "brief", "Du bist toll, ich mag dich")
    check(P["vertrauen"] >= v and L["antworten"] == 1, "Lieber Brief kommt gut an")
    check(len({x["sinn"] for x in [(h._phl_brief_fertig(s), L["briefe"][-1])[1] for _ in range(3)]}) == 3, "Briefe wiederholen sich nicht sofort")

    # --- Spiele
    tu(s, "geben", "Sofa")
    tu(s, "spiel", "Verstecken")
    S = L["spiel"]
    k = h.ph_karte(s, True)["leben"]["spiel"]
    check(S["loes"] in S["auswahl"] and "loes" not in k, "Verstecken: die Lösung verrät die Karte nicht")
    check(lauf(s, 15, lambda: any(e.get("pose") == "versteckt" for e in h.sim_log_read(s["id"]))), "Figur ist gleich versteckt")
    f = next(a for a in S["auswahl"] if a != S["loes"])
    tu(s, "raten", f)
    check(f in L["spiel"]["raus"] and "Richtig" in tu(s, "raten", S["loes"]) and L["spiele"]["gefunden"] == 1 and not L["spiel"], "Erst falsch, dann gefunden")
    tu(s, "spiel", "Malen und Raten")
    check("Richtig" in tu(s, "raten", L["spiel"]["loes"]), "Zeichnung erraten")
    ssp = tu(s, "spiel", "ssp", wahl="Stein")
    check(any(w in ssp.lower() for w in ("gewinn", "unentschieden")), f"Schere, Stein, Papier: {ssp}")
    check("kein Ratespiel" in geht_nicht(neu(), "raten", "Bett"), "Raten ohne Spiel erklärt sich")

    # --- Wetter, Strom, Überraschungen, Foto
    for w in h.PHL_WETTER:
        tu(s, "wetter", w)
        check(W["wetter"] == w, f"Wetter {w}")
    h._ph_haus(s, strom=False)
    check(h._ph_licht(s) == "aus", "Ohne Strom ist es dunkel")
    h._ph_haus(s, strom=True)
    tu(s, "erzaehler", "aus")
    check(L["ereignis_t"] > 1e11, "Überraschungen abschaltbar")
    n = len(L["album"])
    tu(s, "foto", "Test")
    check(len(L["album"]) == n + 1 and L["album"][-1]["titel"] == "Test", "Foto im Album")

    # --- Zeichen des Lebens: jedes lässt sich richtig deuten
    for k in ("kalt", "krank", "zahn", "dreckig", "gewitter", "albtraum", "strom", "pfuetze", "tierfutter", "einsam", "tierwunsch", "verkleiden", "kochen", "garten", "musik", "freund"):
        x = neu()
        h._pflege(x, True)
        if k == "tierfutter":
            tu(x, "tier", "Hund")
        elif k == "krank":
            h._phl(x)["krank"] = {"t": x["t"]}
        elif k == "pfuetze":
            h._sim_add(x, {"id": "pfuetze", "n": "Pfütze", "x": 8, "y": 7, "z": 0, "b": 2, "t": 1, "hoehe": .05, "farbe": "#6fb6d6", "akt": [], "requisit": True, "flach": True})
        zeige(x, k)
        z = offen(x, k)
        check(z and h.PH_ZEICHEN[k]["loes"] in z["auswahl"], f"Zeichen {k}: {z and z['auswahl']}")
        if z:
            h.ph_deuten(x, z["id"], h.PH_ZEICHEN[k]["loes"])
            check(not offen(x, k), f"Zeichen {k}: richtig gedeutet")
        h.sim_finish(x)

    # --- Karton: erst das Zimmer
    x = neu("karton")
    check("Zimmer" in geht_nicht(x, "tier", "Hund"), "Im Karton noch kein Haustier")
    h.sim_finish(x)

    # --- Vergrößern: Möbel der rechten Wand wandern mit
    x = neu()
    h._pflege(x, True)
    for m in ("Klavier", "Kühlschrank", "Herd", "Kamin", "Ofen"):
        tu(x, "geben", m)
    an = [d["id"] for d in dinge(x) if d.get("rand") and d["y"] >= 1 and d["x"] + d["b"] == 14]
    tu(x, "raum")
    check(an and all(d["x"] + d["b"] == 20 for d in dinge(x) if d["id"] in an), f"Wandmöbel stehen nach dem Vergrößern wieder an der Wand: {an}")
    h._ph_mag, mag = (lambda s, n: -1), h._ph_mag       # mag nichts davon: schiebt alles an den Rand, aber nie ineinander
    for m in ("Aquarium", "Spiegel", "Waschbecken", "Werkbank"):
        tu(x, "geben", m)
    h._ph_mag = mag
    lauf(x, 90)
    M = h._ph_moebel(h._sim_world(x))
    inein = [(a["n"], b["n"]) for i, a in enumerate(M) for b in M[i + 1:] if a["x"] < b["x"] + b["b"] and b["x"] < a["x"] + a["b"] and a["y"] < b["y"] + b["t"] and b["y"] < a["y"] + a["t"]]
    check(not inein, f"Beiseitegeschobene Möbel stehen nicht ineinander: {inein}")
    h.sim_finish(x)

    # --- Fünf Tage mit Jarvis als Pfleger
    x = neu()
    h.ph_auto(x, True)
    lauf(x, 5 * 1440)
    X = h._phl(x)
    k = h.ph_karte(x, True)["leben"]
    check(x["status"] == "laeuft" and len(X["tagebuch"]) >= 3 and all(len(t["text"]) > 20 for t in X["tagebuch"]), f"Tagebuch: {X['tagebuch'][-1:]}")
    check(ev(x, "traum") and ev(x, "traum")[-1].get("traum"), "Träume mit Bild")
    check(len([e for e in k["erfolge"] if e["t"] is not None]) >= 5 and k["album"], "Erfolge und Album füllen sich")
    check(any(q["stufe"] >= 2 for q in k["koennen"]) and k["ziel"]["n"], "Können wächst")
    check({"wetter"} <= {q for _, p in h._sim_world(x)["haus_hist"] for q in p}, "Wetter steht für den Zeitraffer im Verlauf")
    json.dumps(k)
    check("koennen" not in (h.ph_karte(x) or {}).get("leben", {}), "Übersicht aller Simulationen bleibt klein")
    check(len(json.dumps(k)) < 60000, f"Karte bleibt handlich: {len(json.dumps(k))} Zeichen")
    # Speichern und Laden
    check(json.loads(json.dumps(x["pflege"]["leben"], default=str))["tagebuch"], "Zustand lässt sich speichern")

    # --- Pflegen geht in jeder Welt, nicht nur im Zimmer zum Pflegen
    for art, welt in (("oben", "garten"), ("raum", "zimmer"), ("seite", "zimmer"), ("seite", "leer")):
        y = neu(welt, art=art)
        check(not y.get("pflege"), f"{art}/{welt}: ohne Kümmern bleibt der Versuch ungestört")
        for was, name in (("streicheln", ""), ("tier", "Hund"), ("gast", "Momo"), ("kleid", "Schal"), ("wetter", "schnee"), ("geben", "Sofa"), ("geben", "Lampe"), ("geben", "Uhr"), ("geschenk", "Kissen"), ("spiel", "Malen und Raten"), ("putzen", "")):
            tu(y, was, name)
            lauf(y, 12)
        w = h._sim_world(y)
        check(h._phl_an(y) and w["tier"]["art"] == "hund" and w["wetter"] == "schnee" and {"Sofa", "Lampe"} <= {d["n"] for d in w["dinge"]}, f"{art}/{welt}: Tier, Wetter und Möbel sind da")
        h.ph_auto(y, True)
        lauf(y, 1440)
        check(y["pflege"]["verstanden"] >= 1, f"{art}/{welt}: Zeichen kommen und werden verstanden")
        if art == "seite":
            schwebt = [d["n"] for d in w["dinge"] if d.get("von_sim") and not d.get("wand") and not d.get("beet_von") and not any(abs((d.get("z") or 0) - e["z"]) < .02 for e in w["ebenen"])]
            check(not schwebt, f"{art}/{welt}: nichts schwebt {schwebt}")
        else:
            b0 = w["w"]
            check(tu(y, "raum") and w["w"] == b0 + 6, f"{art}/{welt}: Vergrößern")
        h.sim_finish(y)
    check(neu("zimmer", pflege=True).get("pflege") and h._sim_cfg_from({"pflege": "ja"})["pflege"], "Start mit „Pflegen: An“")

    # --- HTTP
    j = (await c.post("/j/sim", json={"aktion": "pflege", "id": s["id"], "was": "streicheln"})).json()
    check(j.get("meldung") and j["pflege"]["leben"]["koennen"], "HTTP: Aktion liefert die volle Karte")
    j = (await c.post("/j/sim", json={"aktion": "pflege", "id": s["id"], "was": "tier", "name": "Drache"})).json()
    check("Möglich" in j.get("fehler", ""), f"HTTP: Unbekanntes Tier erklärt sich: {j.get('fehler')}")

    # --- Sprache
    for y in list(h._sims.values()):
        if y["status"] != "fertig":
            h.sim_finish(y)
    neu()
    for t, was, name in [("Streichle Sim 1", "streicheln", None), ("Lobe Sim 1", "loben", None), ("Tröste Sim 1", "trost", None), ("Heb Sim 1 hoch", "hochheben", None), ("Bring Sim 1 das Wort Apfel bei", "wort", "Apfel"),
                         ("Gib Sim 1 Medizin", "medizin", None), ("Bade Sim 1", "waschen", None), ("Putz Sim 1 die Zähne", "zaehne", None), ("Schenk Sim 1 einen Hamster", "tier", None), ("Lade Momo zu Sim 1 ein", "gast", "Momo"),
                         ("Setz Sim 1 eine Mütze auf", "kleid", None), ("Feier mit Sim 1 Weihnachten", "fest", None), ("Mach Sim 1 ein Geschenk", "geschenk", None), ("Streich die Wand im Puppenhaus grün", "wand", None),
                         ("Pflanz im Puppenhaus Tomaten", "saeen", None), ("Lies den Brief von Sim 1", "brief", None), ("Spiel mit Sim 1 Verstecken", "spiel", None), ("Lass es im Puppenhaus schneien", "wetter", None),
                         ("Mach ein Foto von Sim 1", "foto", None), ("Lies mir das Tagebuch von Sim 1 vor", "tagebuch", None), ("Wie fühlt sich Sim 1?", "leben", None)]:
        r = h.sim_nl(t)
        check(r and r[0] in ("sim_pflege", "sim_heft") and (r[0] == "sim_heft" or r[1]["was"] == was) and (name is None or r[1].get("name") == name), f"„{t}“ -> {r}")
    for t in ["Streich das von der Liste", "Lobe mich", "Feier mit mir Geburtstag", "Lies mir den Brief vor", "Spiel Verstecken", "Mach ein Foto", "Lass es schneien"]:
        r = h.sim_nl(t)
        check(r is None, f"Nicht gemeint: „{t}“ -> {r}")
    for y in list(h._sims.values()):
        if y["status"] != "fertig":
            h.sim_finish(y)
    y = neu("garten")
    check((h.sim_nl("Schenk Sim 1 einen Hund") or ("",))[0] == "sim_pflege" and (h.sim_nl("Lass es in Sim 1 regnen") or ("",))[0] == "sim_gott", "Normale Welt: Eindeutiges ist Pflege, Regen bleibt beim Gott-Modus")
    check(h.sim_nl("Zeig mir Sim 1 realistisch")[1].get("ansicht") == "haus" and h.sim_nl("Starte eine Simulation zum Pflegen")[1].get("pflege") == "ja", "„realistisch“ und „zum Pflegen“")
    r = await h.phase2_intent("Streichle Sim 1", "test")
    check(r and r.get("say"), f"Ganzer Weg: {r and r.get('say')}")
    await c.aclose()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    os._exit(1 if fehler else 0)


asyncio.run(main())
