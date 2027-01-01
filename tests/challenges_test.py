# -*- coding: utf-8 -*-
"""Challenges: Rechnen (steigend, fest, Summe, Haken, höchstens), Joker, Pausen, Nachtragen, Sprache, Werkzeuge, Erinnern, Widget."""
import asyncio
import datetime as dt
import os
import pathlib
import shutil
import sys
import tempfile

HIER = pathlib.Path(__file__).resolve().parent
TMP = pathlib.Path(tempfile.mkdtemp(prefix="jarvis_ch_"))
os.environ.update(HOME=str(TMP), USERPROFILE=str(TMP), HF_HUB_OFFLINE="1")
for k in list(os.environ):
    if k.startswith("JARVIS_"):
        os.environ.pop(k)
(TMP / ".openjarvis").mkdir()
(TMP / "hud").mkdir()
(TMP / "hud" / "autoupdate.flag").write_text("0")
shutil.copy(HIER.parent / "server" / "hud" / "hud_server.py", TMP / "hud")
sys.path.insert(0, str(TMP / "hud"))
import hud_server as h  # noqa: E402

for f in (h._db_init, h._p3_init, h._notes_init, h._listen_init, h._meet_init, h._thoughts_init, h._as_init):
    f()
D = dt.date
n_ok = 0


def ok(was, x, mehr=""):
    global n_ok
    if not x:
        print("FEHLER:", was, mehr)
        sys.exit(1)
    n_ok += 1


def gleich(was, a, b):
    ok(was, a == b, f"\n  ist:  {a!r}\n  soll: {b!r}")


HEUTE = [D(2027, 1, 1)]
h._ch_heute = lambda: HEUTE[0]
gesendet, ansagen = [], []


async def _push(text, title="", **k):
    gesendet.append((title, text, k))
h.push = _push
_emit = h.emit
h.emit = lambda t, d=None, **k: ansagen.append((t, d))


def neu(**k):
    return h.ch_pruefen({"name": "X", "start": "2027-01-01", **k})


def st(c, m, tag):
    return h.ch_rechnen(c, m, tag)


# --- Svens Challenge ist von selbst da: jeden Tag einer mehr
l = h.ch_liste()
gleich("Svens Challenge", [(x["name"], x["ziel"], x["text"], x["naechst"]) for x in l], [("Liegestütze", 1, "0 von 1 Liegestütz", "Morgen: 2 Liegestütze")])
LS = l[0]["id"]
r = st(h._ch_hol(LS), {}, D(2027, 12, 31))
gleich("Silvester 365", r["jetzt"]["ziel"], 365)
gleich("Tag 365", (r["tag"], r["tage"]), (365, 365))

# --- steigend: weiter, wiederholen, neu, Grenze, alle n
M = {"2027-01-01": 1, "2027-01-02": 2, "2027-01-04": 4}
ziele = lambda c, m, t: [p["ziel"] for p in st(c, m, t)["per"]]   # noqa: E731
gleich("weiter", ziele(neu(art="steigend", einheit="L"), M, D(2027, 1, 5)), [1, 2, 3, 4, 5])
gleich("wiederholen", ziele(neu(art="steigend", einheit="L", verpasst="wiederholen"), M, D(2027, 1, 5)), [1, 2, 3, 3, 4])
gleich("neu", ziele(neu(art="steigend", einheit="L", verpasst="neu"), M, D(2027, 1, 5)), [1, 2, 3, 1, 2])
gleich("alle 2 Tage +5 bis 12", ziele(neu(art="steigend", ziel=5, schritt=5, alle=2, grenze=12), {}, D(2027, 1, 7)), [5, 5, 10, 10, 12, 12, 12])
gleich("weniger werden", ziele(neu(art="steigend", richtung="hoechst", ziel=3, schritt=-1), {}, D(2027, 1, 5)), [3, 2, 1, 0, 0])
r = st(neu(art="steigend"), M, D(2027, 1, 5))
gleich("Serie offen heute", (r["serie"], r["beste"], r["geschafft"], r["verpasst"]), (1, 2, 3, 1))
# --- Joker hält die Serie, ohne Serie wird keiner verbraucht
r = st(neu(art="steigend", joker=1), M, D(2027, 1, 5))
gleich("Joker", ([p["st"] for p in r["per"]], r["serie"], r["joker"]), (["ok", "ok", "joker", "ok", "offen"], 3, 0))
# --- Wochentage und Pause
r = st(neu(art="haken", tage=[0, 1, 2, 3, 4]), {"2027-01-01": 1, "2027-01-04": 1}, D(2027, 1, 4))   # 1.1.27 = Freitag
gleich("Wochenende frei", ([p["st"] for p in r["per"]], r["serie"]), (["ok", "frei", "frei", "ok"], 2))
c = neu(art="haken")
c["pausen"] = [["2027-01-02", "2027-01-03"]]
r = st(c, {"2027-01-01": 1, "2027-01-04": 1}, D(2027, 1, 4))
gleich("Pause hält Serie", ([p["st"] for p in r["per"]], r["serie"]), (["ok", "pause", "pause", "ok"], 2))
# --- höchstens
r = st(neu(art="fest", richtung="hoechst", ziel=2), {"2027-01-01": 2, "2027-01-02": 3}, D(2027, 1, 4))
gleich("höchstens", [p["st"] for p in r["per"]], ["ok", "nein", "ok", "offen"])
# --- Woche: erste angebrochene (Fr-So) braucht weniger, dann voll
r = st(neu(art="fest", ziel=3, zeitraum="woche"), {"2027-01-02": 1, "2027-01-05": 1, "2027-01-08": 2}, D(2027, 1, 12))
gleich("Wochen", [(p["ziel"], p["st"]) for p in r["per"]], [(2, "nein"), (3, "ok"), (3, "offen")])
r = st(neu(art="fest", ziel=10, zeitraum="monat"), {"2027-01-20": 10}, D(2027, 2, 2))
gleich("Monate", [(p["von"].day, p["bis"].day, p["st"]) for p in r["per"]], [(1, 31, "ok"), (1, 28, "offen")])
# --- Summe: Rest verteilt sich, Ziel erreicht = fertig
c = neu(art="summe", ziel=10, ende="2027-01-10")
gleich("Summe Soll", st(c, {"2027-01-01": 1}, D(2027, 1, 3))["jetzt"]["ziel"], 2)
gleich("Summe im Plan", st(c, {"2027-01-01": 5}, D(2027, 1, 3))["jetzt"]["ziel"], 0)
gleich("Summe letzter Tag", st(c, {"2027-01-01": 5}, D(2027, 1, 10))["jetzt"]["ziel"], 5)
gleich("Summe fertig", st(c, {"2027-01-01": 10}, D(2027, 1, 3))["zustand"], "fertig")
gleich("Zukunft", st(neu(start="2027-02-01"), {}, D(2027, 1, 3))["zustand"], "kommt")
gleich("vorbei", st(neu(ende="2027-01-02"), {}, D(2027, 1, 3))["zustand"], "fertig")

# --- Falsche Eingaben
for falsch in ({"name": " "}, {"art": "quatsch"}, {"ende": "2026-01-01"}, {"art": "fest", "ziel": "abc"}, {"art": "fest", "ziel": float("nan")}, {"art": "steigend", "schritt": 0}, {"art": "summe", "ziel": 5},
               {"tage": []}, {"zeiten": ["25:00"]}, {"start": "morgen"}):
    try:
        neu(**falsch)
        ok(f"muss scheitern: {falsch}", False)
    except h.ChFehler:
        n_ok += 1

# --- Eintragen, nachtragen, zurücknehmen
HEUTE[0] = D(2027, 1, 3)
r = h.ch_eintragen(LS, fertig=True)
ok("fertig trägt 3 ein", r["geschafft"] and "3 Liegestütze" in r["msg"], r["msg"])
gleich("nochmal fertig", h.ch_eintragen(LS, fertig=True)["log_id"], 0)
h.ch_eintragen(LS, 1, "2027-01-01")
r = h.ch_eintragen(LS, 2, "2027-01-02")
gleich("nachgetragen", r["kurz"]["serie"], 3)
ok("nachgetragen Text", "02.01." in r["msg"], r["msg"])
r = h.ch_eintragen(LS, 1, setzen=True)
gleich("gesetzt", (r["kurz"]["menge"], r["kurz"]["serie"]), (1, 2))
h.ch_zurueck(LS)
gleich("zurück", h.ch_detail(LS)["kurz"]["menge"], 0)
for a in ((LS, 1, "2027-01-04"), (LS, 1, "2026-12-31"), ("gibtsnicht", 1, "")):
    try:
        h.ch_eintragen(*a)
        ok(f"muss scheitern {a}", False)
    except h.ChFehler:
        n_ok += 1
f = h._q("SELECT text FROM facts WHERE ref=?", (f"challenge:{LS}",))
ok("im Gedächtnis, genau einmal", len(f) == 1 and "Liegestütze" in f[0]["text"], f)

# --- Aus Sätzen
S = h.ch_aus_satz


def satz(t, **soll):
    d = S(t)
    c = h.ch_pruefen(d)
    gleich(t, {k: c[k] for k in soll}, soll)


satz("jeden Tag 2 Liter Wasser trinken", name="Wasser trinken", art="fest", ziel=2, einheit="Liter", zeitraum="tag", symbol="💧", ende="")
satz("jeden Tag einen Liegestütz mehr als am Vortag", name="Liegestütze", art="steigend", ziel=1, schritt=1, einheit="Liegestütze", symbol="💪")
satz("3 mal pro Woche Sport", name="Sport", art="fest", ziel=3, zeitraum="woche", einheit="mal")
satz("500 km laufen in diesem Jahr", name="Laufen", art="summe", ziel=500, einheit="km", ende="2027-12-31")
satz("30 Tage ohne Zucker", name="Ohne Zucker", art="haken", ende="2027-02-01")
satz("höchstens 2 Tassen Kaffee am Tag", name="Kaffee", art="fest", richtung="hoechst", ziel=2, einheit="Tassen")
satz("jeden Tag 20 Kniebeugen", name="Kniebeugen", ziel=20, einheit="Kniebeugen")
satz("Jeden Tag meditieren", name="Meditieren", art="haken")
satz("täglich 10.000 Schritte gehen", ziel=10000, einheit="Schritte")
satz("1,5 Stunden Gitarre üben pro Woche", name="Gitarre üben", ziel=1.5, einheit="Stunden", zeitraum="woche")
satz("Bett machen", name="Bett machen", art="haken")

# --- Sprache
HEUTE[0] = D(2027, 1, 4)
V = h.ch_sprache
r = V("Jarvis, neue Challenge: jeden Tag 2 Liter Wasser trinken")
ok("anlegen", r and "Wasser trinken läuft" in r["say"], r)
ok("doppelt", "gibt es schon" in V("Neue Challenge jeden Tag 2 Liter Wasser trinken")["say"])
ok("neu ohne Text öffnet", V("Neue Challenge")["challenges"] == {"neu": True})
ok("öffnen", V("Öffne die Challenges")["challenges"] == {} and V("Zeig mir meine Challenges")["challenges"] == {})
gleich("Frage", V("Wie viele Liegestütze muss ich heute noch machen?")["say"], "Heute sind es 4 Liegestütze.")
ok("gemacht", "Noch 1" in V("Ich habe 3 Liegestütze gemacht")["say"])
ok("geschafft", "Geschafft" in V("Liegestütze geschafft")["say"])
ok("Liter", "Noch 1,5" in V("Ich habe 0,5 Liter Wasser getrunken")["say"])
ok("zurück", "Zurückgenommen" in V("Lösche den letzten Eintrag bei Liegestütze")["say"])
ok("Übersicht", "Liegestütze" in V("Was sind meine Challenges?")["say"])
ok("gestern", "03.01." in V("Ich habe gestern 3 Liegestütze gemacht")["say"])
for t in ("Wie wird das Wetter?", "Öffne ChallengeMe", "Was macht die ChallengeMe App?", "Ich habe keine Liegestütze gemacht", "Ich habe ein Buch gelesen", "Licht an", "Ich habe im Urlaub viel gelernt",
          "Wie viele Liegestütze schafft der Weltmeister?", "Warum sind Liegestütze gesund?", "Ich habe diese Woche 50 Liegestütze gemacht", "Was muss ich heute noch machen?"):
    r = V(t)
    ok(f"nicht gemeint: {t}", r is None, r)
r = asyncio.run(h.phase2_intent("Wie läuft es bei den Liegestützen?", "pc"))
ok("über phase2", r and r["handled"], r)

# --- Werkzeuge
W = lambda n, a: asyncio.run(h.tool_run(n, a, {"dev": "pc", "origin": "test"}))   # noqa: E731
ok("Werkzeug anlegen", "läuft" in str(W("challenge_anlegen", {"beschreibung": "jeden Tag 20 Seiten lesen", "zeiten": ["20:30"]})))
L = h.ch_finden("Lesen")
gleich("Felder", (L["ziel"], L["einheit"], L["zeiten"]), (20, "Seiten", ["20:30"]))
ok("ändern", "30 Seiten" in str(W("challenge_aendern", {"challenge": "Lesen", "ziel": 30})))
ok("Pause", "pausiert" in str(W("challenge_aendern", {"challenge": "Lesen", "aktion": "pause"})))
gleich("pausiert", h.ch_detail(L["id"])["kurz"]["text"], "Pausiert")
W("challenge_aendern", {"challenge": "Lesen", "aktion": "weiter"})
gleich("läuft wieder", h.ch_detail(L["id"])["kurz"]["zustand"], "laeuft")
W("challenge_eintragen", {"name": "Lesen", "menge": 7})
W("challenge_aendern", {"challenge": "Lesen", "aktion": "loeschen"})
ok("weg", h.ch_finden("Lesen") is None)
W("challenge_aendern", {"challenge": "Lesen", "aktion": "wiederherstellen"})
gleich("wieder da, mit Einträgen", h.ch_detail(L["id"])["kurz"]["menge"], 7)
ok("unbekannt", "fehler" in str(W("challenge_eintragen", {"name": "Fallschirmspringen"})))
ok("zeigen", "Liegestütze" in str(W("challenges_zeigen", {})))

# --- Erinnern: einmal, nur wenn offen
tz = h._tz()
um = lambda s, m: dt.datetime(2027, 1, 4, s, m, tzinfo=tz)   # noqa: E731
gleich("zu früh", asyncio.run(h.ch_erinnern(um(18, 59))), [])
r = asyncio.run(h.ch_erinnern(um(19, 2)))
ok("19 Uhr", len(r) == 1 and "noch 1 Liegestütz." in r[0], r)
ok("Push mit Knopf", gesendet[-1][2]["actions"][0]["tool"] == "challenge_eintragen", gesendet[-1])
gleich("nicht doppelt", asyncio.run(h.ch_erinnern(um(19, 5))), [])
W("challenge_eintragen", gesendet[-1][2]["actions"][0]["args"])
gleich("Knopf zählt", h.ch_detail(LS)["kurz"]["fertig"], True)
h._kv_set("challenges_erinnert", {})
gleich("geschafft = Ruhe", asyncio.run(h.ch_erinnern(um(19, 2))), [])

# --- Widget, Briefing, Seite
out = {}
asyncio.run(h._widget_more(out))
ok("Widget", out["challenges"][0]["id"] == LS and "serie_text" in out["challenges"][0])
from starlette.testclient import TestClient  # noqa: E402
k = TestClient(h.app, client=("127.0.0.1", 5000))
r = k.get("/j/challenges")
ok("Liste", r.status_code == 200 and len(r.json()["liste"]) == 3, r.text[:200])
gleich("Detail fehlt", k.get("/j/challenges/quatsch").status_code, 404)
A = lambda **b: k.post("/j/challenges/aktion", json=b)   # noqa: E731
v = k.get("/j/challenges/vorlagen").json()
for x in v["vorlagen"]:
    r = A(aktion="vorschau", c={**v["leer"], **x})
    ok(f"Vorlage {x['name']}", r.status_code == 200 and r.json()["regel"], r.text)
r = A(aktion="anlegen", c={**v["leer"], "name": "Kalt duschen"})
ok("anlegen", r.status_code == 200, r.text)
cid = r.json()["id"]
ok("haken", A(aktion="eintragen", id=cid, fertig=True).json()["geschafft"])
gleich("haken weg", A(aktion="eintragen", id=cid, menge=0, setzen=True).json()["kurz"]["menge"], 0)
ok("archiv", A(aktion="archiv", id=cid).status_code == 200 and k.get("/j/challenges").json()["archiv"][0]["id"] == cid)
gleich("falsch", A(aktion="quatsch", id=cid).status_code, 400)
gleich("leer", A(aktion="eintragen", id=cid, menge="abc").status_code, 400)
A(aktion="ordnen", ids=[L["id"], LS])
gleich("geordnet", k.get("/j/challenges").json()["liste"][0]["id"], L["id"])
print(f"OK: {n_ok} Prüfungen")
shutil.rmtree(TMP, ignore_errors=True)
os._exit(0)
