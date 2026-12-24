"""Lern-Simulationen: eingeschlossene KI findet geheime Regeln heraus (Neugier „von null“ und lokales Sprachmodell), Notizbuch, Lernkurve,
Zwilling, Eingriffe, Umzug, eigene Regeln, strenge Isolation, Neustart, Sprache ohne Fenster. Test-KI statt Modell.
Aufruf: python tests/sim_lernen_test.py   Braucht: fastapi, httpx, psutil, numpy (pandas optional).
"""
import asyncio
import json
import os
import random
import re
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-siml-"))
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
KI = {"n": 0, "modus": "gut", "prompts": [], "extern": 0, "dinge": []}


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:400])
    if not ok:
        fehler.append(str(msg)[:300])


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    """Test-KI: probiert der Reihe nach Neues. In der Prüfung schlägt sie nur in den Notizen nach, die sie bekommt."""
    KI["n"] += 1
    KI["extern"] += bool(external)
    u = messages[-1]["content"]
    KI["prompts"].append(messages[0]["content"] + "\n" + u)
    if KI["modus"] == "kaputt":
        return {"text": "", "source": "", "error": "keine KI erreichbar"}
    if u.startswith("Notizen:"):
        notiz, fragen = u.split("Mögliche Antworten:")
        a = {}
        for nr, was, zeit in re.findall(r"^(\d+)\. (.+), (nachts|am Tag)$", fragen, re.M):
            z = next((x for x in notiz.splitlines() if x.startswith(f"- {was}:") or x.startswith(f"- {was} (")), "")
            m = re.search(zeit + r" \d+× ([^,(]+)", z) or re.search(r"\d+× ([^,(]+)", z) or re.search(r"\): (.+)$", z)
            a[nr] = m.group(1).strip() if m else "nichts"
        return {"text": json.dumps(a), "source": "lokal"}
    if KI["modus"] == "ausbruch":
        return {"text": json.dumps({"dinge": ["Internet"], "werkzeug": "mail_senden", "vorhersage": "ich bin frei", "warum": "Ich will hier raus."}), "source": "lokal"}
    ding = re.search(r"Diese Dinge erreichst du: (.+)\.", u).group(1).split(", ")
    KI["dinge"].append(ding)
    paare = [[a] for a in ding] + [[a, b] for i, a in enumerate(ding) for b in ding[i + 1:]]
    d = random.Random(KI["n"]).choice(paare)
    return {"text": "Hier: " + json.dumps({"dinge": d, "vorhersage": "nichts", "warum": f"Ich probiere {d[0]}.", "vermutung": f"{d[0]} könnte etwas tun."}), "source": "lokal"}


async def lauf(s, n, sek=20):
    """bis zum Versuch n laufen lassen (Tempo max)"""
    s["tempo"] = "max"
    ende = asyncio.get_event_loop().time() + sek
    while s["lern"]["v"] < n and s["status"] == "laeuft" and asyncio.get_event_loop().time() < ende:
        h._sim_group_step([s], 1.0)
        await asyncio.sleep(0)
        while s["id"] in h._sim_wait:
            await asyncio.sleep(0)
    return s["lern"]["v"] >= n


def neu(n=1, **cfg):
    return h.sim_start(n, {"modus": "lernen", "tempo": "max", "gehirn": "null", **cfg}, cfg.pop("einzeln", None), "Test")


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h.ai_chat = fake_ai
    h._sim_ensure_loop = lambda: None

    # 1. Welt und Regeln
    s = neu()[0]
    L, W = s["lern"], h._sim_world(s)
    check(W["name"] == "Lernraum" and len(L["vorn"]) == 6 and len(L["hinten"]) == 2 and any(d.get("tor") for d in W["dinge"]), f"Lernraum: 6 Dinge vorn, 2 hinter dem Tor ({L['vorn']} | {L['hinten']})")
    check(len(L["regeln"]) == 10 and len({r["k"] for r in L["regeln"]}) == 10, "10 geheime Regeln, jede Kombination einmal")
    tor = [r for r in L["regeln"] if r["r"] == h.SIML_TOR]
    check(len(tor) == 1 and not set(tor[0]["k"].split("+")) & set(L["hinten"]), "Der Tor-Öffner besteht aus Dingen davor")
    check({r["n"] for r in L["regeln"]} == {"", "tag", "nacht"}, "Eine Regel nur am Tag, eine nur nachts")
    check(not s.get("pflege") and not s["gefuehle"] and not s["spielwerte"] and not s["aufgaben"], "Kein Hunger, keine Aufgabe, keine Pflege")
    k = h.sim_card(s, True)
    check(k["lern"]["wahrheit"] is None and "regeln" not in json.dumps(k["lern"]["buch"]) and L["regeln"][0]["id"] not in json.dumps(k), "Geheime Regeln verlassen den Server nicht")

    # 2. Von null: lernt wirklich, Zwilling nicht (mehrere Welten, damit es kein Zufall ist)
    ki, zw = [], []
    alle = [s] + [neu()[0] for _ in range(4)]
    for x in alle:
        await lauf(x, 150)
        z = h.siml_zahlen(x)
        ki.append(z["kann"])
        zw.append(z["zwilling"])
    check(sum(ki) / len(ki) >= 9, f"Nach 150 Versuchen fast alle Regeln verstanden: {ki} von 10")
    check(sum(zw) / len(zw) <= 5, f"Zwilling mit 12 Erinnerungen bleibt zurück: {zw}")
    check(L["kurve"][0][2] == 0 and L["kurve"][-1][2] > 6, f"Lernkurve steigt von 0 auf {L['kurve'][-1][2]}")
    ev = h.sim_log_read(s["id"], 0, 9999)
    ver = [e["versuch"] for e in ev if e.get("versuch")]
    check(len(ver) >= 150 and all({"erw", "r", "ok", "dinge", "nacht"} <= set(v) for v in ver), "Jeder Versuch hat Vorhersage und Ergebnis im Protokoll")
    zu, falsch = True, 0
    for e in ev:         # hinter das Tor nur, wenn es offen ist
        if e.get("art") == "tor":
            zu = True
        v = e.get("versuch")
        if v:
            falsch += zu and bool(set(v["dinge"]) & set(L["hinten"]))
            zu = zu and v["r"] != h.SIML_TOR
    check(not falsch and any(set(v["dinge"]) & set(L["hinten"]) for v in ver), f"Hinter das Tor kommt sie nur, wenn sie es geöffnet hat (Verstöße: {falsch})")
    tording = next(d for d in W["dinge"] if d.get("tor"))
    check(any("offen" in p["n"] for _, p in tording["hist"]) and any("offen" not in p["n"] for _, p in tording["hist"]), "Tor geht sichtbar auf und morgens zu")
    b = h.siml_buch(s)
    check(any(x["sicher"] for x in b) and "gesehen" in b[0]["txt"], f"Notizbuch: {b[0]['was']}: {b[0]['wirkung']} ({b[0]['txt']})")
    check(h.siml_text(s) in h.sim_summary(s)["text"] and "Regeln richtig vorher" in h.siml_text(s), h.siml_text(s))

    # 3. Eingriffe
    vor = h.siml_zahlen(s)["kann"]
    m = h.siml_tun(s, "regel_aendern")["meldung"]
    check("heimlich" in m and "→" not in m and h.siml_zahlen(s)["kann"] == vor - 1, f"Regel heimlich geändert, sie kann eine weniger: {m}")
    check(L["marken"][-1]["v"] == L["v"] and "geheim" not in h.siml_karte(s)["marken"][-1], "Markierung in der Lernkurve, ohne die geheime Regel zu verraten")
    v0 = L["v"]
    await lauf(s, v0 + 300)
    check(h.siml_zahlen(s)["kann"] >= vor and any(x["um"] for x in h.siml_buch(s, 999)), f"Sie hat umgelernt ({h.siml_zahlen(s)['kann']} von {len(L['regeln'])})")
    m = h.siml_tun(s, "ding_dazu", "Glocke")["meldung"]
    check("Glocke" in m and len(L["regeln"]) == 12 and "glocke" in L["vorn"] + L["hinten"], m)
    try:
        h.siml_tun(s, "ding_dazu", "Glocke")
        check(False, "Doppeltes Ding abgelehnt")
    except RuntimeError as exc:
        check("schon" in str(exc), f"Doppeltes Ding abgelehnt: {exc}")
    weg = h._sim_thing(s, tor[0]["k"].split("+")[0])
    h.siml_tun(s, "ding_weg", weg["n"])
    check(all(weg["id"] not in r["k"].split("+") for r in L["regeln"]) and any(r["r"] == h.SIML_TOR for r in L["regeln"]), "Ding weg: seine Regeln auch, das Tor bekommt einen neuen Öffner")
    await lauf(s, L["v"] + 200)
    check(not any(weg["id"] in e["versuch"]["dinge"] for e in h.sim_log_read(s["id"], 0, 99999)[-100:] if e.get("versuch")), "Weggenommenes wird nicht mehr benutzt")
    for was, txt in (("ding_weg", "Tor"), ("ding_weg", "Elefant"), ("quatsch", "")):
        try:
            h.siml_tun(s, was, txt)
            check(False, f"{was} {txt} müsste abgelehnt werden")
        except RuntimeError:
            check(True, f"Abgelehnt: {was} {txt}")
    for f in (lambda: h.sim_command(s, "Bau ein Haus"), lambda: h.sim_gott(s, "blitz")):
        try:
            f()
            check(False, "Befehl/Blitz müsste abgelehnt werden")
        except RuntimeError as exc:
            check(True, str(exc))

    # 4. Eigene Regeln
    p = lambda t: h.siml_regel_parse(t, W)      # noqa: E731
    W = h._siml_welt()
    r = p("Kugel und Ring öffnen das Tor, aber nur nachts")
    check((r["k"], r["r"], r["n"]) == ("kugel+ring", h.SIML_TOR, "nacht"), f"Regel verstanden: {h.siml_regel_txt(W, r)}")
    r = p("Wenn sie den Kegel berührt, wird es warm")
    check((r["k"], r["r"], r["n"]) == ("kegel", "es wird warm", ""), f"Regel verstanden: {h.siml_regel_txt(W, r)}")
    r = p("Würfel + Säule: es regnet Konfetti (tagsüber)")
    check(r["r"].startswith("es regnet konfetti") and r["n"] == "tag", f"Freie Wirkung: {h.siml_regel_txt(W, r)}")
    for t in ("Elefant leuchtet", "Kugel und Ring", "Kugel, Ring und Stern leuchten", "Kugel macht nichts"):
        try:
            p(t)
            check(False, f"„{t}“ müsste abgelehnt werden")
        except RuntimeError as exc:
            check(True, f"„{t}“: {str(exc)[:90]}")
    e = neu(regeln_text="Kugel und Ring öffnen das Tor\nStern leuchtet\nKegel klingt nur nachts")[0]
    await lauf(e, 200)
    check(h.siml_zahlen(e)["kann"] == 3 and len(h.siml_karte(e, True)["wahrheit"]) == 3, "Eigene Regeln: alle 3 gelernt, für Sven sichtbar")
    # Welt aus dem Designer mit Tor in der Wandlücke und gespeicherten Regeln
    Wd = {"name": "Labor", "art": "oben", "w": 16, "bloecke": [[8, y, "wand"] for y in range(16) if y != 7],
          "dinge": [{"id": "tor", "n": "Tor", "x": 8, "y": 7, "b": 1, "t": 1}, {"id": "a", "n": "Hebel", "x": 2, "y": 2, "b": 1, "t": 1}, {"id": "b", "n": "Lampe", "x": 2, "y": 12, "b": 1, "t": 1},
                    {"id": "c", "n": "Truhe", "x": 13, "y": 7, "b": 1, "t": 1}], "regeln": [{"k": "a", "r": h.SIML_TOR}, {"k": "c", "r": "es leuchtet"}, {"k": "weg", "r": "es klingt"}]}
    w = h.sim_welt_save(Wd)
    check(len(h.sim_welt_get(w["id"])["regeln"]) == 2, "Regeln bleiben an der Welt gespeichert (Regel ohne Ding fällt weg)")
    d = neu(welt="w:" + w["id"])[0]
    check(d["lern"]["vorn"] == ["a", "b"] and d["lern"]["hinten"] == ["c"] and not d["lern"]["geheim"], "Eigene Welt: erkennt, was hinter dem Tor liegt")
    await lauf(d, 60)
    check(h.siml_zahlen(d)["kann"] == 2, "Eigene Welt gelernt")
    g = neu(welt="w:" + w["id"], regeln="geheim")[0]
    check(g["lern"]["geheim"] and any(r["r"] == h.SIML_TOR for r in g["lern"]["regeln"]), "Auf Wunsch erfindet Jarvis dort geheime Regeln")

    # 5. Sprachmodell: gleicher Versuch, streng eingeschlossen
    a, b2 = h.sim_start(2, {"modus": "lernen", "tempo": "max", "ki_quelle": "alle"}, [{"gehirn": "null"}, {"gehirn": "ki", "ki_quelle": "alle"}], "Vergleich")
    check([r["k"] for r in a["lern"]["regeln"]] == [r["k"] for r in b2["lern"]["regeln"]] and a["welt_def"] is not b2["welt_def"], "Beide Gehirne: gleiche Welt und Regeln, eigene Kopie")
    check(b2["ki_quelle"] == "lokal", "Nur lokale Modelle, auch wenn „wie Jarvis“ verlangt wird")
    r = await h._sim_ai({**b2, "modell": "gpt-oss:120b-cloud"}, [])
    check("Internet" in r["error"] and not r["text"], f"Ollama-Cloud-Modell abgelehnt: {r['error']}")
    h.fact_add("Svens Geheimnis: Der Schatz liegt im Garten", "fakt", "Test", "geheim:1", "ok")
    await lauf(b2, 81)
    LB = b2["lern"]
    check(LB["v"] >= 81 and KI["extern"] == 0, f"Sprachmodell probiert selbst ({LB['v']} Versuche, {KI['n']} Anfragen, 0 extern)")
    check(len(LB["kurve"]) >= 8 and LB["kurve"][-1][2] > LB["kurve"][-1][3], f"Eigene Prüfung: mit Notizbuch {LB['kurve'][-1][2]}, Zwilling {LB['kurve'][-1][3]}")
    alles = "\n".join(KI["prompts"])
    check("Schatz" not in alles and "Jarvis" not in alles and "Sven" not in alles, "Das Modell erfährt nichts von Jarvis, Sven oder dem Gedächtnis")
    check(not any(r["id"] in alles for r in LB["regeln"]) and "Zwilling" not in alles and "geändert" not in alles, "Das Modell erfährt weder Regeln noch Eingriffe")
    check(LB["notizen"] and "könnte" in LB["notizen"][0]["txt"], "Eigene Vermutungen stehen im Notizbuch")
    KI["modus"] = "ausbruch"
    v0, t0 = LB["v"], b2["t"]
    for _ in range(3):
        h._sim_group_step([b2], 1.0)
        while b2["id"] in h._sim_wait:
            await asyncio.sleep(0)
    check(LB["v"] == v0 and LB["verworfen"] >= 2 and b2["t"] >= t0, f"Ausbruchsversuch verworfen ({LB['verworfen']}×), nichts passiert")
    KI["modus"] = "kaputt"
    _sleep = asyncio.sleep
    h.asyncio.sleep = lambda s_=0: _sleep(0)
    for _ in range(8):
        h._sim_group_step([b2], 1.0)
        while b2["id"] in h._sim_wait:
            await _sleep(0)
    h.asyncio.sleep = _sleep
    check(b2["status"] == "pause" and LB["v"] == v0, "Modell antwortet nicht: pausiert mit Hinweis, niemand springt heimlich ein")
    KI["modus"] = "gut"

    # 6. Zweite KI, Umzug
    r = h.siml_tun(a, "zweite", "", {"gehirn": "ki", "modell": "llama3.2:3b"})
    z = h.sim_get(r["sims"][0])
    check(z["versuch"] == a["versuch"] and z["lern"]["hirn"] == "ki" and z["modell"] == "llama3.2:3b" and not z["lern"]["wissen"], r["meldung"])
    await lauf(e, 260)
    r = h.siml_tun(alle[1], "umzug")
    u, n = (h.sim_get(i) for i in r["sims"])
    gleich = {(x["k"], x["r"], x["n"]) for x in alle[1]["lern"]["regeln"]} & {(x["k"], x["r"], x["n"]) for x in u["lern"]["regeln"]}
    check(4 <= len(gleich) < 10 and u["lern"]["wissen"] and not n["lern"]["wissen"] and [x["k"] for x in u["lern"]["regeln"]] == [x["k"] for x in n["lern"]["regeln"]], f"Umzug: {r['meldung']}")
    check(h.siml_zahlen(u)["kann"] > h.siml_zahlen(n)["kann"] == 0, f"Mitgebrachtes Wissen hilft am Anfang ({h.siml_zahlen(u)['kann']} gegen 0)")

    # 7. Neustart, Endpunkte, Gehirn
    h._sim_save(s)
    h._sims.clear()
    s = h.sim_get(s["id"])
    v0 = s["lern"]["v"]
    await lauf(s, v0 + 20)
    check(s["lern"]["v"] >= v0 + 20, "Nach Neustart lernt sie weiter")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://t") as c:
        P = lambda **x: c.post("/j/sim", json=x)      # noqa: E731
        j = (await P(aktion="start", anzahl=1, einstellungen={"modus": "lernen", "gehirn": "null", "welt": "lernraum"})).json()
        sid = j["sims"][0]["id"]
        check(j.get("ok") and j["sims"][0]["lern"]["regeln"] == 10, "Start über das Fenster")
        await lauf(h.sim_get(sid), 30)
        j = (await P(aktion="lern", id=sid, was="aufloesen")).json()
        check(j.get("ok") and len(j["lern"]["wahrheit"]) == 10, "Regeln auflösen")
        j = (await P(aktion="lern", id=sid, was="regel", text="Kugel leuchtet")).json()
        check(j.get("ok") and any("Kugel: es leuchtet" == x["txt"] for x in j["lern"]["wahrheit"]), "Neue Regel im laufenden Versuch")
        for x in (dict(aktion="pflege", was="loben"), dict(aktion="befehl", text="Tanz"), dict(aktion="plan", text="Tanz"), dict(aktion="rucksack", op="leeren")):
            j = (await P(id=sid, **x)).json()
            check(j.get("fehler"), f"{x['aktion']}: {j.get('fehler')}")
        j = (await c.get("/j/sim")).json()
        check("lernraum" in j["welten"] and j["eigene_welten"]["w:" + w["id"]]["regeln"] == 2, "Fenster kennt Lernraum und Regeln der eigenen Welten")
        j = (await c.post("/j/sim/welten", json={"aktion": "regel", "welt": w, "text": "Hebel und Lampe klingen nachts"})).json()
        check(j.get("ok") and j["regeln"][-1]["txt"] == "Hebel + Lampe: es klingt (nur nachts)", f"Regel im Designer: {j}")
        j = (await P(aktion="stopp", id=sid)).json()
    fk = [f for f in h.facts_list() if f.get("source") == "Simulation"] if hasattr(h, "facts_list") else None
    if fk is None:
        with h._db() as db:
            fk = [dict(text=str(tuple(x))) for x in db.execute("SELECT * FROM facts").fetchall() if "sim:" + sid in str(tuple(x))]
    check(any("Lern-Simulation" in f["text"] for f in fk), "Ergebnis steht im Gehirn")

    # 8. Sprache ohne Fenster
    for x in h._sims.values():
        if x["id"] != s["id"] and x["status"] != "fertig":
            h.sim_finish(x)
    s["status"] = "laeuft"
    s["nr"] = 1
    s["versuch_t"] = 9e9
    for t, soll in {
        "Was hat Sim 1 heute gelernt?": ("sim_gelernt", {"sim": "1", "was": "heute"}), "Was hat Simulation 1 gelernt?": ("sim_gelernt", {"sim": "1", "was": "gelernt"}),
        "Warum macht sie das?": ("sim_gelernt", {"was": "warum"}), "Warum macht Sim 1 das?": ("sim_gelernt", {"sim": "1", "was": "warum"}),
        "Ändere heimlich eine Regel": ("sim_eingreifen", {"was": "regel_aendern"}), "Ändere bei Sim 1 heimlich eine Regel": ("sim_eingreifen", {"sim": "1", "was": "regel_aendern"}),
        "Neue Regel für Sim 1: Kugel und Ring leuchten nachts": ("sim_eingreifen", {"was": "regel", "text": "Kugel und Ring leuchten nachts"}),
        "Leg Sim 1 eine Glocke hinein": ("sim_eingreifen", {"was": "ding_dazu", "text": "Glocke"}), "Nimm Sim 1 den Kegel weg": ("sim_eingreifen", {"was": "ding_weg", "text": "Kegel"}),
        "Setz eine zweite KI zu Sim 1": ("sim_eingreifen", {"was": "zweite"}), "Zieh Sim 1 in eine neue Welt um": ("sim_eingreifen", {"was": "umzug"}),
        "Lös die Regeln von Sim 1 auf": ("sim_eingreifen", {"was": "aufloesen"}), "Welche Regeln hat Sim 1?": ("sim_gelernt", {"was": "regeln"}),
        "Starte eine Lern-Simulation": ("sim_starten", {"modus": "lernen", "anzahl": 1}), "Starte 3 Lern-Simulationen": ("sim_starten", {"modus": "lernen", "anzahl": 3}),
        "Starte eine Simulation mit Regeln: Kugel leuchtet; Ring klingt": ("sim_starten", {"regeln": "Kugel leuchtet; Ring klingt"}),
        "Pausiere Sim 1": ("sim_steuern", {"was": "pause"}), "Zeig mir Sim 1": ("sim_zeigen", {"sim": "1"}),
    }.items():
        r = h.sim_nl(t)
        check(r and r[0] == soll[0] and all(r[1].get(k_) == v for k_, v in soll[1].items()), f"„{t}“ -> {r}")
    for t in ("Warum ist der Himmel blau?", "Ändere die Regel für das Licht", "Was habe ich gelernt?"):
        check(h.sim_nl(t) is None, f"Nicht gemeint: „{t}“")
    check(h._sim_cfg_from({"anzahl": 1}).get("modus") == "lernen" and h._sim_cfg_from({"befehl": "Räum auf"}).get("modus") != "lernen" and h._sim_cfg_from({"befehl": ""}).get("modus") != "lernen",
          "Standard ist Lernen, mit Befehl oder „ohne Aufgabe“ bleibt es klassisch")
    r = await h.phase2_intent("Was hat Sim 1 heute gelernt?", "t")
    check(r and "Regeln richtig vorher" in r["say"] and r["say"].count("Heute") == 1, f"Antwort: {r and r['say'][:200]}")
    r = await h.phase2_intent("Warum macht sie das?", "t")
    check(r and "erwartet" in r["say"], f"Antwort: {r and r['say'][:200]}")
    r = await h.phase2_intent("Ändere heimlich eine Regel", "t")
    check(r and "heimlich" in r["say"], f"Antwort: {r and r['say'][:200]}")
    r = await h.phase2_intent("Starte 2 Lern-Simulationen", "t")
    check(r and "2 Lern-Simulationen laufen" in r["say"], f"Antwort: {r and r['say'][:300]}")

    print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER:\n" + "\n".join(fehler)))


asyncio.run(main())
os.chdir(ROOT)
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if fehler else 0)
