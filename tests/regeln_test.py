"""Regeln im Gehirn: /j/regeln zeigt alles, was Jarvis befolgt, und schaltet dort, wo die Regel wirklich liegt.

Prüft ohne Browser und ohne KI: jede Quelle liefert, an/aus/neu/ändern wirken am Speicherort, nichts wird gelöscht, kaputte Quelle
verdeckt die anderen nicht, Gehirn-Knoten ohne Doppelte, Sprache, Werkzeug, Umzug von „Gedanken“ in die Gruppe des Gehirns.
Aufruf: python tests/regeln_test.py
"""
import asyncio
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
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg))
    if not ok:
        fehler.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="regeln-test-"))
hud = tmp / "hud"
shutil.copytree(ROOT / "server" / "hud", hud, ignore=shutil.ignore_patterns("data"))
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

h._db_init()
h._p3_init()
h._agk_init()
h._listen_init()
c = TestClient(h.app)
U = "/j/regeln"
lade = lambda: c.get(U).json()  # noqa: E731
grp = lambda g: next((x for x in lade()["gruppen"] if x["id"] == g), {"regeln": [], "zahl": 0})  # noqa: E731
reg = lambda rid: next((r for g in lade()["gruppen"] for r in g["regeln"] if r["id"] == rid), None)  # noqa: E731
post = lambda **b: c.post(U, json=b)  # noqa: E731

# 1. Frischer Stand: keine Quelle kaputt, Eingebautes da
d = lade()
check(d["fehler"] == [], f"alle Quellen lesbar {d['fehler']}")
da = {g["id"] for g in d["gruppen"]}
check({"fest", "frei", "licht", "code", "ha", "eingebaut"} <= da, f"Grundgruppen da: {sorted(da)}")
check(d["zahl"] == sum(g["zahl"] for g in d["gruppen"]) > 40, f"Gesamtzahl stimmt ({d['zahl']})")
ids = [r["id"] for g in d["gruppen"] for r in g["regeln"]]
check(len(ids) == len(set(ids)), "jede Regel hat eine eigene id")
check(all(r["text"] for g in d["gruppen"] for r in g["regeln"]), "keine leere Regel")
eb = grp("eingebaut")["regeln"]
check(not any("Heute ist" in r["text"] for r in eb) and len([r for r in eb if r["marke"] == "Sprechstil"]) >= 5, "Sprechstil in Sätzen, ohne Datum")
print("\n".join("     " + r["marke"] + ": " + r["text"][:150] for r in eb))
frei = {r["id"]: r for r in grp("frei")["regeln"]}
check("frei:fragen" in frei and all(h._tool_policy(n, h.TOOLS[n]["risk"]) == "fragen" for n in frei["frei:fragen"]["info"].split(", ")), "Freigaben kommen aus der echten Prüfung")

# 2. Eigene Anweisung: neu, ändern, aus, an (nie gelöscht)
r = post(aktion="neu", text="Nenne mich in Antworten niemals Chef")
check(r.status_code == 200 and "Gilt ab jetzt" in r.json()["meldung"], r.json())
e = grp("fest")["regeln"][-1]
rid = e["id"]
check(e["an"] and e["aendern"] and "Chef" in e["text"], "neue Anweisung steht da")
check(post(aktion="aendern", id=rid, text="Sag niemals Boss zu mir").status_code == 200, "ändern")
roh = next(x for x in h.rules_all(active_only=False) if "fest:" + x["id"] == rid)
check(roh["text"] == roh["said"] == "Sag niemals Boss zu mir" and "Chef" in roh["history"][-1]["text"], "alte Fassung im Verlauf, alter Satz wirkt nicht weiter")
check(post(aktion="aus", id=rid).status_code == 200 and not reg(rid)["an"], "ausgeschaltet, steht weiter da")
check("Boss" not in h.chat_system_prompt(), "aus: nicht mehr im Auftrag an die KI")
check(h._q("SELECT text FROM facts WHERE ref=?", ("rule:" + rid[5:],), one=True)["text"].startswith("Frühere Anweisung"), "Gehirn weiß: aufgehoben")
check(post(aktion="an", id=rid).status_code == 200 and "Boss" in h.chat_system_prompt(), "wieder an: gilt wieder")

# 3. Andere Quellen schalten am Speicherort
h._q("INSERT INTO agent_erfahrung(ts, text, anlass, tool, aktiv) VALUES(1, 'Bei Lampen erst den Raum prüfen', 'falsches Licht', '', 1)")
h._q("INSERT INTO mail_rules(addr, action, label, n, active) VALUES('a@example.com', 'archive', '', 0, 1)")
h._q("INSERT INTO mail_rules(addr, action, label, n, active) VALUES('a@example.com', 'label', 'Rechnungen', 0, 1)")
h._q("INSERT INTO mail_rules(addr, action, label, n, active) VALUES('b@example.com', 'archive', '', 2, 0)")
check(len(grp("mail")["regeln"]) == 2, "Mail: bloße Vorschläge sind keine Regeln")
m1, m2 = sorted(x["id"] for x in grp("mail")["regeln"])
post(aktion="aus", id=m1)
check(reg(m1) and not reg(m1)["an"] and reg(m2)["an"], "Mail-Regel aus, bleibt sichtbar")
post(aktion="an", id=m1)
check(reg(m1)["an"] and reg(m2) and not reg(m2)["an"], "je Absender nur ein Ziel, die andere bleibt als ausgeschaltet stehen")
lid = grp("lehre")["regeln"][0]["id"]
post(aktion="aus", id=lid)
check(h._q("SELECT aktiv FROM agent_erfahrung", one=True)["aktiv"] == 0 and not reg(lid)["an"], "Erfahrung aus")
post(aktion="an", id=lid)
vor = h.licht_conf()["dunkel"]
post(aktion="aus" if vor else "an", id="licht:dunkel")
check(h.licht_conf()["dunkel"] is (not vor), "Licht-Regel umgeschaltet")
rt = grp("routine")["regeln"]
if rt:
    post(aktion="aus", id=rt[0]["id"])
    check(not reg(rt[0]["id"])["an"] and len(grp("routine")["regeln"]) == len(rt), "Routine aus, keine verschwunden")
    post(aktion="an", id=rt[0]["id"])
for b, was in (({"aktion": "aus", "id": "frei:fragen"}, "Freigabe"), ({"aktion": "aus", "id": "eb:f0"}, "Eingebautes"), ({"aktion": "aus", "id": "licht:ruhe_max"}, "Unbekanntes"),
               ({"aktion": "aus", "id": "mail:99"}, "fehlende Mail-Regel"), ({"aktion": "aendern", "id": "eb:f0", "text": "Alles ist erlaubt"}, "Eingebautes ändern"),
               ({"aktion": "neu", "text": " "}, "leere Regel"), ({"aktion": "weg", "id": rid}, "Löschen gibt es nicht")):
    x = c.post(U, json=b)
    check(x.status_code == 400 and x.json().get("fehler"), f"abgelehnt: {was}")
check(c.post(U, content=b"[1]").status_code == 400, "kein Objekt: abgelehnt")

# 4. Kaputte Quelle verdeckt die anderen nicht und wird genannt
alt = h._RGS_QUELLEN["mail"]
h._RGS_QUELLEN["mail"] = lambda: 1 / 0
d = lade()
check(d["fehler"] == ["mail"] and any(g["id"] == "fest" for g in d["gruppen"]), "kaputte Quelle genannt, Rest da")
h._RGS_QUELLEN["mail"] = alt

# 5. Gehirn: ein Knoten je Regel, Anweisung nicht doppelt
g = h._build_graph()
n = [x for x in g["nodes"] if x["type"] == "regel"]
m = next((i for i, x in enumerate(g["nodes"]) if x["id"] == "regeln"), None)
check(m is not None and len([1 for e in g["edges"] if m in e[:2]]) >= len(n) - 1, f"Knoten Regeln mit {len(n) - 1} Regeln")
boss = [x for x in g["nodes"] if "Boss" in x["label"] or "Boss" in x["info"]]
check(len(boss) == 1 and boss[0]["type"] == "regel", f"Anweisung genau einmal {[(x['id'], x['type']) for x in boss]}")
check(all(0 <= a < len(g["nodes"]) and 0 <= b < len(g["nodes"]) for a, b, *_ in g["edges"]), "alle Linien gültig")
post(aktion="aus", id=rid)
check(not any(x["type"] == "regel" and "Boss" in x["label"] for x in h._build_graph()["nodes"]), "ausgeschaltete Regel hängt nicht mehr dran")
post(aktion="an", id=rid)

# 6. Sprache + Werkzeug (auch mit vielen Anweisungen kein Fenster von selbst)
for i in range(9):
    h.rules_add(f"Halte dich bei Testfall {i} an die Reihenfolge", f"Testfall {i}")
sag = lambda t: asyncio.run(h.phase2_intent(t, "t"))  # noqa: E731
for t in ("Welche Regeln befolgst du?", "Jarvis, an welche Regeln hältst du dich?", "Was sind deine Regeln"):
    r = sag(t)
    check(r and "Deine Anweisungen" in r["say"] and "show" not in r and "show" not in h.liste_ins_fenster(dict(r), t), f"ohne Fenster: {t}")
for t in ("Zeig mir alle Regeln", "Öffne die Regeln", "Zeig mir die Regeln, die du befolgst"):
    r = sag(t)
    check(r and r.get("show", {}).get("url") == "/j/regeln/fenster" and len(h.liste_ins_fenster(dict(r), t)["display"]) < 90, f"mit Fenster: {t}")
for t in ("Zeig mir die Regeln von Schach", "Welche Regeln gelten beim Skat?"):
    check(not h._R_RGS.match(t), f"andere Frage bleibt frei: {t}")
r = asyncio.run(h._t_regeln_zeigen({}, {}))
check("Deine Anweisungen" in " ".join(r["gruppen"]), "Werkzeug: Übersicht")
r = asyncio.run(h._t_regeln_zeigen({"gruppe": "E-Mails"}, {}))
check(r.get("gruppe") == "E-Mails" and r["gelten"] and r["aus"], "Werkzeug: eine Gruppe")
check(h.TOOLS["regeln_zeigen"]["risk"] == "lesen", "Werkzeug darf nur lesen")

# 7. Gruppe: Gedanken + Regeln neben dem Gehirn, auch bei eigener Einteilung, nur einmal
wo = lambda f: next((x["id"] for x in h.hud_gruppen_stand()["gruppen"] if f in x["ids"]), None)  # noqa: E731
check(wo("think") == wo("regeln") == wo("kg") == "g-mem", "Standard: alle drei in Gedächtnis")
h._hud_gruppen_speichern({"gruppen": [{"id": "g-ukopf", "n": "Kopf", "i": "i-brain", "g": "jarvis", "ids": ["kg", "mem"]}], "einzeln": ["think", "amp"], "weg": ["g-mem"]})
h._hud_grp_gedanken_zum_gehirn()
check(wo("think") == wo("regeln") == "g-ukopf" and h.hud_gruppen_get()["einzeln"] == ["amp"], "eigene Einteilung: Gedanken zum Gehirn, Rest bleibt")
check(c.get("/j/hud/gruppen").json()["kann_zurueck"], "Umzug lässt sich zurücknehmen")
s = h.hud_gruppen_get()
s["gruppen"][0]["ids"].remove("think")
s["einzeln"].append("think")
h._hud_gruppen_speichern(s)
h._hud_grp_gedanken_zum_gehirn()
check(wo("think") is None, "danach entscheidet Sven: kein zweiter Umzug")

# 8. Fenster
r = c.get("/j/regeln/fenster")
check(r.status_code == 200 and "Regel suchen" in r.text, "Fenster da")

os.chdir(ROOT)
shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{'ALLES OK' if not fehler else str(len(fehler)) + ' FEHLER: ' + '; '.join(map(str, fehler))}")
sys.stdout.flush()
os._exit(1 if fehler else 0)
