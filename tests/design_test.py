"""Designer neu: PC und Handy getrennt gestalten, Echo Spot / R1 im Designer.

Prüft ohne Browser: /j/hud/design (Standard, je Geräteart speichern, Prüfung falscher Werte, getrennt an/aus mit Farbthema),
Ereignis "hud-design", Werkzeug design_geraeteart per Sprache, Widgets nehmen das Handy-Farbthema, Werkzeug-Bereich,
und dass das HUD die Teile enthält (Modul DSZ, Gerätewahl, SPOT.mount, Suche, Schnell-Schalter). Aufruf: python tests/design_test.py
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


tmp = Path(tempfile.mkdtemp(prefix="design-test-"))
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
h._p3_init()
c = TestClient(h.app)

# 1. Standard
r = c.get("/j/hud/design").json()
check(r["getrennt"] is False and set(r["klassen"]) == {"pc", "handy"} and "maroon" in r["themen"], "Standard: gemeinsam, PC + Handy")

# 2. Handy-Design speichern (vom PC aus)
r = c.put("/j/hud/design", json={"klasse": "handy", "look": {"zoom": 115, "alpha": 60, "radius": 99, "glow": True, "theme": "maroon", "boese": 1},
                                 "leiste": ["mem", "../x", "listen"], "kacheln": {"mOrder": ["weather", "system", "weather"], "mHidden": ["camera"], "left": ["x"]}}).json()
hd = r["klassen"]["handy"]
check(r.get("ok") and hd["look"] == {"zoom": 115, "alpha": 60, "radius": 24, "glow": True}, "Look geprüft (Grenzen, Farbthema nur wenn getrennt, Fremdes weg)")
check(hd["leiste"] == ["mem", "listen"], "Menü-Favoriten geprüft")
check(hd["kacheln"] == {"mOrder": ["weather", "system"], "mHidden": ["camera"]}, "Handy-Kacheln: nur mOrder/mHidden, doppelt weg")
check(all(hd["ts"].get(p) for p in ("look", "leiste", "kacheln")), "Zeitstempel je Teil")
check(any(t == "hud-design" and d["klassen"]["handy"]["look"].get("zoom") == 115 for t, d in events), "Ereignis hud-design an alle Geräte")
r = c.put("/j/hud/design", json={"klasse": "pc", "kacheln": {"left": ["system"], "center": ["core"], "right": ["chat"], "hidden": [], "mOrder": ["x"]}}).json()
check(r["klassen"]["pc"]["kacheln"] == {"left": ["system"], "center": ["core"], "right": ["chat"], "hidden": []}, "PC-Kacheln: Spalten")
check(r["klassen"]["handy"]["look"]["zoom"] == 115, "PC ändern lässt Handy in Ruhe")
r = c.put("/j/hud/design", json={"klasse": "handy", "look": {"compact": True}}).json()
check(r["klassen"]["handy"]["look"]["zoom"] == 115 and r["klassen"]["handy"]["look"]["compact"] is True, "Look wird gemischt, nicht ersetzt")

# 3. falsche Werte
check(c.put("/j/hud/design", json={"klasse": "toaster", "look": {}}).status_code == 400, "unbekannte Geräteart abgelehnt")
check(c.put("/j/hud/design", json={"klasse": "pc", "leiste": "mem"}).status_code == 400, "Leiste muss Liste sein")
check(c.put("/j/hud/design", json={"klasse": "pc", "look": []}).status_code == 400, "Look muss Objekt sein")
check(c.put("/j/hud/design", json={}).status_code == 400, "leere Anfrage abgelehnt")
check(c.put("/j/hud/design", content=b"kein json", headers={"content-type": "application/json"}).status_code == 400, "kein JSON abgelehnt")

# 4. getrennt an: beide starten mit dem gemeinsamen Farbthema, dann eigenes Farbthema je Art
c.put("/j/hud/theme", json={"theme": "wald", "accent": "#4cc27a"})
r = c.put("/j/hud/design", json={"getrennt": True}).json()
check(r["getrennt"] and r["klassen"]["pc"]["look"]["theme"] == "wald" and r["klassen"]["handy"]["look"]["theme"] == "wald", "getrennt: beide starten mit Waldgrün")
r = c.put("/j/hud/design", json={"klasse": "handy", "look": {"theme": "maroon", "accent": "#E0566B"}}).json()
check(r["klassen"]["handy"]["look"]["theme"] == "maroon" and r["klassen"]["pc"]["look"]["theme"] == "wald", "Handy Maroon, PC bleibt Waldgrün")
check(r["klassen"]["handy"]["look"]["accent"] == "#e0566b", "Akzent klein geschrieben")
check(c.get("/j/widget").json()["theme"]["theme"] == "maroon", "Handy-Widgets nehmen das Handy-Farbthema")
alt = h._kv_get("hud_theme", {})["ts"]
r = c.put("/j/hud/design", json={"getrennt": False}).json()
check(not r["getrennt"] and "theme" not in r["klassen"]["handy"]["look"] and r["klassen"]["handy"]["look"]["zoom"] == 115, "wieder gemeinsam: Farbthema raus, Rest bleibt")
check(h._kv_get("hud_theme", {})["ts"] > alt and c.get("/j/widget").json()["theme"]["theme"] == "wald", "gemeinsames Farbthema neu an alle")
h._kv_set("hud_design", {"getrennt": "ja", "klassen": {"pc": {"look": {"zoom": "x", "theme": "lila"}, "leiste": [1, "mem"]}, "handy": "kaputt"}})
r = h.hud_design_get()
check(r["getrennt"] is False and r["klassen"]["pc"]["look"] == {} and r["klassen"]["pc"]["leiste"] == ["mem"] and r["klassen"]["handy"] == {"ts": {}}, "kaputte Werte bereinigt")
h._kv_set("hud_design", {})
h._kv_set("hud_theme", {})

# 5. per Sprache
t = h.TOOLS["design_geraeteart"]
run = lambda a, ctx=None: asyncio.run(t["fn"](a, ctx or {}))  # noqa: E731
m = run({"klasse": "Handy", "farbthema": "Maroon"}, {"dev": "pc-1"})
d = h.hud_design_get()
check(d["getrennt"] and d["klassen"]["handy"]["look"]["theme"] == "maroon" and d["klassen"]["pc"]["look"]["theme"] == "cyan", "„Am Handy Farbthema Maroon“: getrennt, PC bleibt Cyan")
check("Handy" in m["meldung"], "Antwort nennt das Handy")
m = run({"groesse": "110 %", "leuchten": "ja"}, {"dev": "pc-1"})
check(h.hud_design_get()["klassen"]["pc"]["look"]["zoom"] == 110 and h.hud_design_get()["klassen"]["pc"]["look"]["glow"] is True, "ohne Geräteart: dieses Gerät (PC)")
m = run({"klasse": "beide", "deckkraft": "70"})
d = h.hud_design_get()
check(d["klassen"]["pc"]["look"]["alpha"] == 70 and d["klassen"]["handy"]["look"]["alpha"] == 70, "beide auf einmal")
m = run({"getrennt": "nein", "farbthema": "petrol", "klasse": "beide"})
check(not h.hud_design_get()["getrennt"] and h._kv_get("hud_theme", {})["theme"] == "petrol", "gemeinsam: Farbthema für alle")
check("fehler" in run({"farbthema": "pizza"}), "falsches Farbthema: Fehler")
check("fehler" in run({"akzent": "kariert"}), "falsche Akzentfarbe: Fehler")
check("gleiche" in run({})["meldung"], "ohne Angaben: sagt Stand")
check(h._tb_of("design_geraeteart") == "visi" and "visi" in h._tb_match("Jarvis, stell am Handy das Farbthema auf Maroon"), "Werkzeug-Bereich Visi, Kreis & Design")

# 6. HUD enthält alles
html = (hud / "index.html").read_text(encoding="utf-8")
for teil, name in [("const DSZ = (() =>", "Modul DSZ"), ('id="ds-ziel"', "Gerätewahl"), ('id="ds-tabs-z"', "Reiter je Gerät"), ('id="ds-dev"', "Echo/R1 im Designer"),
                   ('id="ds-fremd"', "andere Geräteart bearbeiten"), ('id="ds-pv"', "Vorschau PC/Handy"), ("async function mount(el, geraet, teil)", "SPOT.mount"),
                   ("data-dsd-such", "Suche in den Echo-Optionen"), ('data-act="spot-chip"', "Bausteine als Schnell-Schalter"), ('ev.type === "hud-design"', "Ereignis im HUD"),
                   ('document.querySelector("#ds-tabs-hud")', "eigene Reiter weiter bedienbar"), ("if (st && st.getrennt) return;", "gemeinsames Farbthema ruht, wenn getrennt"),
                   (':is(#spot-dlg, #ds-dev) .spot-prev', "Vorschau-Stil auch im Designer")]:
    check(teil in html, name)

# 7. Aufgeräumt: alles zum Aussehen nur noch im Designer, jede Einstellung genau einmal
look = html.split('<section data-dspane="look" hidden>', 1)[1].split("</section>", 1)[0]
for oid in ["opt-core3d", "opt-mobile", "opt-boot", "opt-ticker"]:
    check(html.count(f'id="{oid}"') == 1 and f'id="{oid}"' in look, f"{oid} nur im Designer (Aussehen)")
drawer = html.split('aria-label="Einstellungen"', 1)[1].split("</aside>", 1)[0]
check(drawer.count('data-act="ds-open"') == 1 and "Oberfläche und Design" in drawer, "Einstellungen: eine Stelle führt zum Designer")
check("das Farbthema für alle Geräte" not in html, "kein veralteter Hinweis zum Farbthema")
check('id="ds-theme-hint"' in look, "Farbthema-Hinweis passt sich an (getrennt)")

shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
