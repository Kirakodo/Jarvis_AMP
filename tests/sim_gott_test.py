"""Gott-Modus der Simulationen: von oben eingreifen (wegnehmen, anzünden, Blitz, Regen, Erdbeben, schenken …), Rucksack bearbeiten,
Feuer ohne Spielwerte, Unsinn-Namen („Leer“, „Ich beschließe“) verschwinden, Sprache. Regel-KI statt Modell.
Aufruf: python tests/sim_gott_test.py   Braucht: fastapi, httpx, psutil, numpy.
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
tmp = Path(tempfile.mkdtemp(prefix="hud-simgott-"))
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



def W(s):
    return h._sim_world(s)


def ding(s, name):
    return next((d for d in W(s)["dinge"] if d["n"] == name), None)


def ev(s, art):
    return [e for e in h.sim_log_read(s["id"]) if e.get("typ") == "ereignis" and e.get("art") == art]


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

    # Namen: „leer“, Sätze und Verben sind keine Dinge
    for n in ["leer", "Leer", "nichts", "Stück", "Ich beschließe", "Weiterbauen", "ich baue jetzt etwas Schönes für mich", "warten", "",
              "✨ Ich beschließe", "Abstraktes Parts-Arrangement", "Neues Objekt", "STÜCK"]:
        check(h._sim_name_ok(n) == "", f"Kein Ding: {n!r}")
    for n, w in [("Steinhaus", "Steinhaus"), ("runde Hütte", "Runde Hütte"), ("„Baumhaus“", "Baumhaus"), ("Baumhaus-Projekt", "Baumhaus"), ("Abstrakte Skulptur", "Abstrakte Skulptur")]:
        check(h._sim_name_ok(n) == w, f"Gutes Ding: {n!r} -> {h._sim_name_ok(n)!r}")
    Wx = {"dinge": [{"id": "werk_leer", "n": "Leer", "neu_t": 5.0, "x": 1, "y": 1}, {"id": "bau_x", "n": "Ich beschließe", "neu_t": 9.0, "x": 2, "y": 2},
                    {"id": "werk_ok", "n": "Steinhaus", "neu_t": 7.0, "x": 3, "y": 3}, {"id": "sofa", "n": "Leer", "x": 4, "y": 4},
                    {"id": "d7", "n": "✨ Ich beschließe", "neu_t": 3.0, "x": 5, "y": 5}, {"id": "x9", "n": "Stück", "von_sim": "s1", "x": 6, "y": 6}]}
    check(h._sim_welt_putzen(Wx) == 4 and [d["id"] for d in Wx["dinge"]] == ["werk_ok", "sofa"] and all(d["weg_t"] == d.get("neu_t", 0) for d in Wx["entfernt"]),
          "Alte Unsinn-Dinge verschwinden ganz (auch im Zeitraffer), echte bleiben")
    p = h._sim_prompt(h.sim_start(1, {"welt": "garten", "tempo": "echtzeit", "gehirn": "regeln"})[0])
    check("Name oder leer" not in p[0]["content"] + p[-1]["content"], "Prompt verlangt nicht mehr „Name oder leer“")

    s = h.sim_start(1, {"welt": "garten", "tempo": "echtzeit", "gehirn": "regeln"})[0]
    dinge0 = [d["n"] for d in W(s)["dinge"]]
    zuerst = next(d for d in W(s)["dinge"] if not any(d.get(k) for k in ("virtuell", "plattform", "treppe", "leiter")) and not d.get("muell"))

    # Anzünden ohne Spielwerte: Gefahr läuft, KI reagiert mit Löschen, Ding brennt sichtbar
    m = h.sim_gott(s, "anzuenden", ding=zuerst["n"])
    th = h._sim_thing(s, zuerst["id"])
    check(s.get("gefahr", {}).get("art") == "feuer" and th.get("brennt") and "Feuer" in m, f"Anzünden: {m}")
    check(ev(s, "gott") and ev(s, "gefahr"), "Protokoll: Eingriff von oben + Gefahr")
    check(any("Feuer" in g["txt"] or "brennt" in g["txt"] or zuerst["n"] in g["txt"] for g in s["gedaechtnis"]), "Die KI erlebt es (Gedächtnis)")
    check(h._sim_rules(s)["aktion"] == "loeschen", f"Regel-KI löscht: {h._sim_rules(s)['aktion']}")
    d = h._sim_pflicht(s, {"aktion": "warten"})
    check(d["aktion"] == "warten", "Bei Gefahr wird der Befehl nicht erzwungen")
    # nicht gelöscht -> verkohlt
    th = h._sim_thing(s, zuerst["id"])
    check(th.get("brand") and abs(th["brand"]["bis"] - th["brand"]["t"] - 60) < .1, f"Jedes brennende Ding hat seine Brenndauer: {th.get('brand')}")
    h._sim_patch(s, zuerst["id"], {"brand": {**th["brand"], "bis": s["t"], "kette": 3}})
    h._sim_values_tick(s, 1.0)
    th = h._sim_thing(s, zuerst["id"])
    check(s["gefahr"] is None or s["gefahr"].get("ding") != zuerst["id"], "Feuer ist aus")
    check(th.get("verbrannt") and th["n"].startswith("Verkohlt: ") and not th.get("brennt") and ev(s, "verbrannt"), f"Nicht gelöscht: verkohlt ({th['n']})")
    s["gefahr"] = None
    m = h.sim_gott(s, "reparieren", ding=th["n"])
    th = h._sim_thing(s, zuerst["id"])
    check(not th.get("verbrannt") and th["n"] == zuerst["n"], f"Heil machen stellt es wieder her: {m} / {th['n']}")

    # Mehrere Feuer gleichzeitig (auch alte ohne Brenndauer): jedes endet sicher, die KI kümmert sich um das nächste
    s["gefahr"] = None
    brennbar = [d for d in W(s)["dinge"] if not any(d.get(k) for k in ("virtuell", "plattform", "treppe", "leiter", "muell", "verbrannt"))
                and "teich" not in d["n"].lower() and d["id"] != zuerst["id"]][:3]
    h._sim_feuer_start(s, brennbar[0], "Feuer 1")
    h._sim_feuer_start(s, brennbar[1], "Feuer 2")            # überschreibt die Gefahr: Feuer 1 brennt trotzdem nur seine Zeit
    h._sim_patch(s, brennbar[2]["id"], {"brennt": True})       # altes Feuer ohne Brenndauer (aus früheren Versionen)
    t0 = s["t"]
    for i in range(1, 30):
        h._sim_values_tick(s, 5.0)
        s["t"] = t0 + i * 5
        s["figur"]["aktion"] = "warten"
    check(not any(d.get("brennt") for d in W(s)["dinge"]), f"Nach 2,5 Std. brennt nichts mehr: {[d['n'] for d in W(s)['dinge'] if d.get('brennt')]}")
    check(all(h._sim_thing(s, d["id"]).get("verbrannt") for d in brennbar), "Alle ungelöschten Feuer sind verkohlt")
    check(s.get("gefahr") is None or s["gefahr"].get("art") != "feuer", f"Gefahr ist vorbei: {s.get('gefahr')}")
    for d in brennbar:
        h.sim_gott(s, "reparieren", ding=h._sim_thing(s, d["id"])["n"])
    # Sprachmodell kennt das Feuer nicht (Blitz kam, während es dachte): Regel-KI löscht sofort
    s["gefahr"] = None
    h._sim_feuer_start(s, brennbar[0], "Blitz")
    d = h._sim_pflicht(s, {"aktion": "umhergehen", "minuten": 60, "gedanke": "Ich genieße den Sonnentag.", "_g0": None})
    check(d["aktion"] == "loeschen" and d.get("_von") == "gefahr", f"Alte Antwort ohne Feuer -> löschen: {d}")
    # Modell kennt das Feuer und übergeht es: einmal kurz, dann löscht sie
    g0 = s["gefahr"]["t"]
    d1 = h._sim_pflicht(s, {"aktion": "umhergehen", "minuten": 60, "_g0": g0})
    d2 = h._sim_pflicht(s, {"aktion": "lesen", "minuten": 60, "_g0": g0})
    check(d1["aktion"] == "umhergehen" and d1["minuten"] <= 10 and d2["aktion"] == "loeschen", f"Einmal übergehen (kurz), dann löschen: {d1['minuten']} / {d2['aktion']}")
    h._sim_apply(s, d2)
    s["figur"]["pos"] = list(s["gefahr"]["pos"])
    for i in range(4):
        h._sim_values_tick(s, 5.0)
        s["t"] += 5
    check(not h._sim_thing(s, brennbar[0]["id"]).get("brennt") and not s.get("gefahr"), "Löschen beendet das Feuer")
    check(ev(s, "gefahr_vorbei"), "Ende steht im Protokoll")

    # Gelöscht von oben
    h.sim_gott(s, "anzuenden", ding=zuerst["n"])
    m = h.sim_gott(s, "loeschen")
    check(not h._sim_thing(s, zuerst["id"]).get("brennt") and not s.get("gefahr"), f"Löschen von oben: {m}")

    # Wegnehmen: aus der Welt, mit Uhrzeit für den Zeitraffer
    m = h.sim_gott(s, "wegnehmen", ding=zuerst["n"])
    check(h._sim_thing(s, zuerst["id"]) is None and any(e["id"] == zuerst["id"] and e.get("weg_t") is not None for e in W(s).get("entfernt", [])), f"Wegnehmen: {m}")
    try:
        h.sim_gott(s, "wegnehmen", ding="Gibtsnicht")
        check(False, "Unbekanntes Ding sollte Fehler geben")
    except RuntimeError as e:
        check(True, f"Unbekanntes Ding: {e}")

    # Blitz trifft etwas und zündet es an
    s["gefahr"] = None
    m = h.sim_gott(s, "blitz")
    check(s.get("gefahr", {}).get("art") == "feuer" and "Blitz" in m, f"Blitz: {m}")
    h.sim_gott(s, "regen")
    check(not s.get("gefahr"), "Regen löscht das Feuer")

    # Hinstellen, Anmalen, Einpacken
    m = h.sim_gott(s, "hinstellen", name="Brunnen")
    b = ding(s, "Brunnen")
    check(b is not None, f"Hinstellen: {m}")
    try:
        h.sim_gott(s, "hinstellen", name="leer")
        check(False, "„leer“ hinstellen sollte Fehler geben")
    except RuntimeError:
        check(True, "„leer“ wird nicht hingestellt")
    m = h.sim_gott(s, "anmalen", ding="Brunnen", text="rot")
    check(ding(s, "Brunnen")["farbe"].lower() in ("#e53935", "#f44336", "#ff5252", "#d32f2f") or ding(s, "Brunnen")["farbe"] != b["farbe"], f"Anmalen: {m} {ding(s, 'Brunnen')['farbe']}")
    klein = h.sim_gott(s, "hinstellen", name="Apfel")
    m = h.sim_gott(s, "einpacken", ding="Apfel")
    check(ding(s, "Apfel") is None and s["inventar"].get("Apfel", 0) >= 1, f"Einpacken: {m}")

    # Schenken, Erdbeben, Tier, Unwetter, Sprechen, Versetzen, Werte
    m = h.sim_gott(s, "geben", name="Holz", n=5)
    check(s["inventar"].get("Holz") == 5, f"Schenken: {m}")
    n0 = len(W(s)["dinge"])
    m = h.sim_gott(s, "erdbeben")
    check(any(d.get("muell") for d in W(s)["dinge"]) and len(W(s)["dinge"]) >= n0, f"Erdbeben: {m}")
    for was in ("tier", "unwetter"):
        s["gefahr"] = None
        m = h.sim_gott(s, was)
        check(s.get("gefahr"), f"{was}: {m}")
    s["gefahr"] = None
    m = h.sim_gott(s, "sprechen", text="Du bist nicht allein")
    check("Du bist nicht allein" in s["gedaechtnis"][-1]["txt"], f"Stimme von oben: {m}")
    m = h.sim_gott(s, "versetzen", pos=[3, 3, 0])
    check([round(v) for v in s["figur"]["pos"][:2]] == [3, 3], f"Versetzen: {m} {s['figur']['pos']}")
    for was in ("heilen", "verletzen", "satt", "wachsen"):
        try:
            m = h.sim_gott(s, was)
            check(bool(m), f"{was}: {m}")
        except RuntimeError as e:
            check(True, f"{was}: {e}")
    check(s["statistik"].get("gott", 0) >= 10, f"Statistik zählt Eingriffe: {s['statistik'].get('gott')}")

    # Rucksack bearbeiten
    check(h.sim_rucksack(s, "plus", "Holz", 2) and s["inventar"]["Holz"] == 7, "Rucksack +2")
    h.sim_rucksack(s, "minus", "Holz", 3)
    check(s["inventar"]["Holz"] == 4, "Rucksack −3")
    h.sim_rucksack(s, "setzen", "Holz", 9)
    check(s["inventar"]["Holz"] == 9, "Rucksack Anzahl setzen")
    h.sim_rucksack(s, "umbenennen", "Holz", neu="Bretter")
    check(s["inventar"].get("Bretter") == 9 and "Holz" not in s["inventar"], "Rucksack umbenennen")
    m = h.sim_rucksack(s, "hinlegen", "Bretter")
    check("Bretter" not in s["inventar"] and any(d.get("aus_rucksack") for d in W(s)["dinge"]), f"Hinlegen: {m}")
    h.sim_rucksack(s, "plus", "Schlüssel", 1)
    h.sim_rucksack(s, "raus", "Schlüssel")
    check("Schlüssel" not in s["inventar"], "Rucksack herausnehmen")
    h.sim_rucksack(s, "plus", "Stein", 2)
    h.sim_rucksack(s, "leeren")
    check(s["inventar"] == {}, "Rucksack leeren")
    check(any(e.get("gott") == "rucksack" for e in ev(s, "gott")), "Rucksack-Änderung steht im Protokoll")

    # HTTP
    r = (await c.post("/j/sim", json={"aktion": "gott", "id": s["id"], "was": "geben", "name": "Apfel", "n": 3})).json()
    check(r.get("ok") and r["inventar"].get("Apfel") == 3, f"HTTP gott: {r}")
    r = (await c.post("/j/sim", json={"aktion": "rucksack", "id": s["id"], "op": "minus", "was": "Apfel", "n": 1})).json()
    check(r.get("ok") and r["inventar"].get("Apfel") == 2, f"HTTP rucksack: {r}")
    r = (await c.post("/j/sim", json={"aktion": "gott", "id": s["id"], "was": "quatsch"})).json()
    check(not r.get("ok"), "HTTP: unbekannter Eingriff gibt Fehler")
    j = (await c.get("/j/sim")).json()
    check("anzuenden" in j.get("gott", {}), "Liste der Eingriffe für das HUD")

    # Sprache
    for t, tool, was in [("Zünde in Simulation 1 das Baumhaus an", "sim_gott", "anzuenden"), ("Nimm Sim 1 die Gartenbank weg", "sim_gott", "wegnehmen"),
                         ("Lass es in Simulation 1 regnen", "sim_gott", "regen"), ("Schick einen Blitz in Sim 1", "sim_gott", "blitz"),
                         ("Lösch das Feuer in Simulation 1", "sim_gott", "loeschen"), ("Gib Simulation 1 fünf Holz", "sim_gott", "geben"),
                         ("Steck in Sim 1 die Hütte in Brand", "sim_gott", "anzuenden"), ("Erdbeben in Simulation 1", "sim_gott", "erdbeben"),
                         ("Lösche Simulation 3", "sim_loeschen", None), ("Sag Sim 1: lösch das Feuer", "sim_befehl", None)]:
        r = h.sim_nl(t)
        check(r and r[0] == tool and (was is None or r[1].get("was") == was), f"Sprache „{t}“ -> {r}")
    r = h.sim_nl("Gib Simulation 1 fünf Holz")
    check(r and str(r[1].get("menge")) == "5" and "holz" in str(r[1].get("name", "")).lower(), f"Menge + Name: {r}")
    r = h.sim_nl("Öffne den Rucksack von Simulation 1")
    check(r and r[0] == "sim_rucksack", f"Rucksack per Sprache: {r}")

    await c.aclose()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    os._exit(1 if fehler else 0)


asyncio.run(main())
