"""Visi: Jarvis als Gesicht statt Kreis (github.com/joshkim456/visi, fest eingebaut).

Prüft ohne Browser: eingebaute visi.js wird ausgeliefert (MIT-Lizenz dabei), Einstellungen (Prüfung, Grenzen, deutsche Namen),
Vorlagen, Gefühl an alle Geräte (Ereignis), Werkzeuge per Sprache, Werkzeug-Bereich, Echo-Spot-Kreisstil „visi“, Gehirn-Eintrag,
und dass das HUD die Teile enthält (Designer-Reiter, Kern, Zifferblatt). Aufruf: python tests/visi_test.py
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
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="visi-test-"))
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

events = []
_emit = h.emit
h.emit = lambda t, d: (events.append((t, d)), _emit(t, d))[1]
h._db_init()
c = TestClient(h.app)

# 1. eingebaute Datei
js = hud / "assets" / "visi" / "visi.js"
check(js.is_file() and js.stat().st_size > 50000 and "VisiCore" in js.read_text(encoding="utf-8"), "visi.js eingebaut (VisiCore)")
check("MIT License" in (hud / "assets" / "visi" / "LICENSE.txt").read_text(encoding="utf-8"), "MIT-Lizenz liegt bei")
txt = js.read_text(encoding="utf-8")
check("fetch(" not in txt and "XMLHttpRequest" not in txt, "visi.js lädt nichts aus dem Internet")
check(h.ASSET_TYPES.get(".js", "").startswith("text/javascript"), "Server liefert .js aus")

# 2. Einstellungen
std = h.visi_get()
check(std["an"] == "aus" and std["figur"] == "visitor" and std["selbst"] is True, "Standard: Kreis bleibt, Besucher, Gefühle selbst")
check(std["kopf"] == "big" and std["koerper"] == "shrug" and std["stacheln"] == 0 and std["toenung"] == "jarvis" and std["gefuehl_farbton"] == 20,
      "Standard: natürlich (großer Kopf, Schultern, glatt) in Jarvis-Farben")
a = h._visi_clean({"an": "überall", "figur": "Flamme", "kopf": "Kuppel", "koerper": "Langer Hals", "grundstimmung": "neugierig",
                   "stacheln": "250", "farbe_drehen": -999, "toenung": "eigene", "toenung_farbe": "#AABBCC", "geraete": ["pc-1", "pc-1", "handy-2"],
                   "gefuehl_farben": {"calm": ["#111111", "#222222", "#333333"], "wut": ["#ffffff", "#000000"], "angry": ["#fff"]}, "unbekannt": 1})
check(a["an"] == "alle" and a["figur"] == "flame" and a["kopf"] == "dome" and a["koerper"] == "longneck" and a["grundstimmung"] == "curious",
      "deutsche Namen werden übersetzt")
check(a["stacheln"] == 100 and a["farbe_drehen"] == -180 and a["toenung_farbe"] == "#aabbcc", "Grenzen und Farbe geprüft")
check(a["geraete"] == ["pc-1", "handy-2"] and list(a["gefuehl_farben"]) == ["calm"] and "unbekannt" not in a, "Geräte, Gefühlsfarben, Unbekanntes fällt weg")
check(h._visi_clean({"figur": "drache", "toenung_farbe": "rot"})["figur"] == "visitor", "falscher Wert bleibt Standard")

# 3. API
r = c.get("/j/visi").json()
check(r["visi"]["an"] == "aus" and len(r["vorlagen"]) >= 10 and r["namen"]["gefuehl"]["delighted"] == "begeistert", "GET /j/visi")
check(r["vorlagen_werte"]["natuerlich"]["toenung"] == "jarvis" and "mensch_ruhig" in r["vorlagen"], "Vorlagen Natürlich/Mensch mit Werten")
r = c.post("/j/visi", json={"visi": {"an": "alle", "figur": "sentinel"}}).json()
check(r["ok"] and h.visi_get()["an"] == "alle" and h.visi_get()["figur"] == "sentinel", "POST /j/visi speichert")
check(any(t == "visi" and d["figur"] == "sentinel" for t, d in events), "Ereignis visi an alle Geräte")
r = c.post("/j/visi", json={"vorlage": "flamme"}).json()
check(r["visi"]["figur"] == "flame" and r["visi"]["an"] == "alle", "Vorlage ändert Aussehen, nicht wo Visi erscheint")
check(c.post("/j/visi", json={"vorlage": "gibtsnicht"}).json().get("fehler"), "unbekannte Vorlage abgelehnt")
r = c.post("/j/visi", json={"zuruecksetzen": True}).json()
check(r["visi"]["an"] == "aus" and r["visi"]["figur"] == "visitor", "Zurücksetzen")

# 4. Gefühl an alle Geräte
events.clear()
r = c.post("/j/visi/gefuehl", json={"gefuehl": "begeistert", "halten": 5, "geste": "nicken"}, headers={"x-jarvis-device": "pc-1"}).json()
check(r["ok"] and r["gefuehl"] == "delighted" and r["geste"] == "soft-nod" and r["quelle"] == "pc-1", "Gefühl mit deutschem Namen + Geste")
check(any(t == "visi-gefuehl" and d["gefuehl"] == "delighted" for t, d in events), "Ereignis visi-gefuehl")
r = c.post("/j/visi/gefuehl", json={"pad": {"pleasure": 3, "arousal": -0.5, "dominance": "x"}}).json()
check(not r.get("ok") or r.get("pad") is None or r["pad"]["pleasure"] == 1.0, "Punkt wird begrenzt oder abgelehnt")
r = c.post("/j/visi/gefuehl", json={"pad": {"pleasure": 0.4, "arousal": -2, "dominance": 0}}).json()
check(r.get("ok") and r["pad"] == {"pleasure": 0.4, "arousal": -1.0, "dominance": 0.0}, "Gefühl als Punkt")
check(c.post("/j/visi/gefuehl", json={"gefuehl": "zurück"}).json()["gefuehl"] == "null", "zurück zur Grundstimmung")
check(c.post("/j/visi/gefuehl", json={}).json().get("fehler"), "ohne Gefühl: Fehler")

# 5. Werkzeuge per Sprache
tg, ta = h.TOOLS["visi_gefuehl"], h.TOOLS["visi_aussehen"]
run = lambda t, a: asyncio.run(t["fn"](a, {}))  # noqa: E731
check("neugierig" in run(tg, {"gefuehl": "neugierig"})["meldung"], "Werkzeug visi_gefuehl")
check(run(tg, {"gefuehl": "drachig"}).get("fehler"), "unbekanntes Gefühl -> Fehler mit Liste")
check("ist jetzt alle" in run(ta, {"einstellung": "kreis", "wert": "überall"})["meldung"] and h.visi_get()["an"] == "alle", "„Zeig dich überall als Visi“")
check(run(ta, {"einstellung": "figur", "wert": "Laterne"})["visi"]["figur"] == "lantern", "Figur per Sprache")
check(run(ta, {"einstellung": "stacheln", "wert": "70 %"})["visi"]["stacheln"] == 70, "Stacheln per Sprache")
check("Glut" in run(ta, {"vorlage": "glut"})["meldung"], "Vorlage per Sprache")
check(run(ta, {"einstellung": "figur", "wert": "Drache"}).get("fehler"), "falscher Wert per Sprache -> Fehler")
check("visi" in run(ta, {}), "ohne Angaben: aktuelles Aussehen")
check(h._tb_of("visi_gefuehl") == "visi" and "visi" in h._tb_match("Jarvis, werde zur Flamme und zeig dein Gesicht"), "Werkzeug-Bereich Visi")
check(not h._tb_match("Hallo, wie geht's?"), "Smalltalk klappt nichts aus")

# 6. Echo Spot: Kreis-Stil visi
a = h._spot_ansicht_clean({"kreis_stil": "visi"})
check(a["kreis_stil"] == "visi", "Echo-Spot-Zifferblatt: Kreis-Stil visi")

for k, w, soll in [("visi_platz", "groß", "gross"), ("visi_aussehen", "natürlich", "natuerlich"), ("visi_ausschnitt", "bust", "bust"),
                  ("visi_deckkraft", "5", 20), ("visi_gefuehle", "aus", False), ("visi_nacht", "an", True), ("visi_blick", "nein", False)]:
    check(h._spot_ansicht_clean({k: w})[k] == soll, f"Echo Spot: {k} = {w}")
check(h._spot_feld("Visi") == "visi_platz", "„Visi“ heißt Visi-Platz")

# 6b. Rabbit R1: eigene Ansicht + Tasten, alle Einstellungen wie beim Spot
h.spot_ansicht_set({"uhr": "analog"}, geraet="spot")
r = c.post("/j/spot/ansicht", json={"geraet": "r1", "ansicht": {"uhr": "wort", "kreis": True, "kreis_stil": "visi", "visi_platz": "ecke"}}).json()
check(r.get("ok") and h.spot_ansicht_get("r1")["ansicht"]["visi_platz"] == "ecke", "R1-Ansicht speichern")
check(h.spot_ansicht_get("spot")["ansicht"]["uhr"] == "analog" and h.spot_ansicht_get("r1")["ansicht"]["uhr"] == "wort", "R1 und Spot getrennt")
g = c.get("/j/spot/ansicht?geraet=r1").json()
check(g["geraet"] == "r1" and g["geraet_name"] == "Rabbit R1" and "Rad hoch" in g["tasten_namen"]["laut_kurz"], "GET R1 mit Tasten-Namen")
check(set(g["schema"]) == set(c.get("/j/spot/ansicht").json()["schema"]), "R1 hat alle Einstellungen des Spot")
ts, tt = h.TOOLS["spot_ansicht"], h.TOOLS["spot_taste"]
m = run(ts, {"geraet": "r1", "einstellung": "visi", "wert": "groß"})
check("Rabbit R1" in m.get("meldung", "") and h.spot_ansicht_get("r1")["ansicht"]["visi_platz"] == "gross", "„Zeig auf dem R1 Visi groß“")
m = run(tt, {"geraet": "r1", "taste": "rad hoch", "art": "lang", "aktion": "sprechen"})
check(h.spot_ansicht_get("r1")["tasten"]["laut_lang"] == "sprechen" and "Rad hoch" in m["meldung"], "R1-Taste per Sprache")

# 7. HUD enthält alles
html = (hud / "index.html").read_text(encoding="utf-8")
for teil, name in [('data-dstab="visi"', "Designer-Reiter Visi"), ('id="ds-visi"', "Designer-Bereich"), ("const VISI = (() =>", "Modul VISI"),
                   ('a.kreis_stil === "visi"', "Zifferblatt-Platzhalter"), ("VISI.antwort(", "Antwort -> Gefühl"), ("VISI.arbeit(true)", "Werkzeug läuft -> Kugel"),
                   ('{ id: "visi", n: "Visi (Gesicht)"', "Menüpunkt Visi"), ('"/assets/visi/visi.js', "lädt eingebaute Datei"),
                   ('classList.contains("visi-kern")) return false', "3D-Kern ruht bei Visi"), ("function jarvisFarben(", "Jarvis-Farben je Gefühl"),
                   ("function storeFuer(", "eigene Figur je Zifferblatt"), ('class="sf-visi-bg sf-vp-', "Visi groß/unten/Ecke"),
                   ('jarvis.r1face', "R1 erkennt sich"), ('data-act="r1-ansicht"', "R1-Fenster: Ansicht"), ('"/j/spot/ansicht?geraet=" + geraet()', "Zifferblatt lädt je Gerät")]:
    check(teil in html, name)

shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
