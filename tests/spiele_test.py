"""Spiele + Blender in Jarvis: bauen per Sprache, selbst ausprobieren und nachbessern, Vorlage als Rückfall, Versionen, Archiv, Modelle aus
Blender, 3D-Designer, Freigabe vor dem Installieren, abgeschotteter Rahmen, Bibliotheken ohne Anmeldung, Fenster, Programmier-KI-Hinweis.

Mit Attrappen (KI, Browser-Test, Blender). Mit SPIELE_ECHT=<Jarvis-Ordner mit spiele/ und blender/> laufen echter Chrome und echtes Blender mit.
Aufruf: python tests/spiele_test.py
"""
import asyncio
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
ECHT = os.environ.get("SPIELE_ECHT", "")
tmp = Path(tempfile.mkdtemp(prefix="hud-spiele-"))
hud = tmp / "app" / "hud"
hud.mkdir(parents=True)
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", hud / "hud_server.py")
shutil.copytree(ROOT / "server" / "hud" / "assets" / "spiele", hud / "assets" / "spiele")
for f in ("jarvis_blender_host.py", "jarvis_blender_bild.py"):
    shutil.copy2(ROOT / "server" / "hud" / "assets" / f, hud / "assets" / f)
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
browser = os.environ.get("JARVIS_BROWSER")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
if ECHT:
    os.environ.update(JARVIS_SPIELE_DIR=f"{ECHT}/spiele", JARVIS_BLENDER_DIR=f"{ECHT}/blender", **({"JARVIS_BROWSER": browser} if browser else {}))
else:
    os.environ.update(JARVIS_SPIELE_DIR=str(tmp / "spiele"), JARVIS_BLENDER_DIR=str(tmp / "blender"))
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["GEHEIM_TEST_KEY"] = "streng-geheim"
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402
from PIL import Image  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was, flush=True)
    if not ok:
        fehler.append(was)


LOG = tmp / "blender.jsonl"
SPIEL = '''import { starten, THREE } from "jarvis-spiel";
// MODELL fuchs: Fuchs, sitzt, einfache Form
const s = await starten({ himmel: { uhrzeit: 12 } });
s.boden({ groesse: 60 });
const k = s.kiste({ groesse: [1, 1, 1], ort: [0, 3, 0], farbe: "#ff8800" });
await s.modell("fuchs", { groesse: 2, ort: [2, 0, 0] });
s.kamera.position.set(6, 5, 9); s.kamera.lookAt(0, 1, 0);
s.los();'''
KAPUTT = SPIEL.replace("s.los();", "gibtEsNicht();\ns.los();")
BPY = '''import bpy
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
o = bpy.context.object
m = bpy.data.materials.new("rot"); m.use_nodes = True
m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.8, 0.1, 0.05, 1)
o.data.materials.append(m)
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.4, location=(0, 0, 1.3))'''
ANTWORT, FRAGEN, BILDER, PROBEN, pushes, fakten = [], [], [], [], [], []


async def fake_ki(msgs, max_tokens=0, **kw):
    FRAGEN.append(msgs)
    a = ANTWORT.pop(0) if ANTWORT else None
    if a is None:
        a = f"```python\n{BPY}\n```" if "Blender" in msgs[0]["content"][:60] else f"```js\n{SPIEL}\n```"
    return {"text": a, "source": "test"} if a else {"text": "", "error": "keine KI"}


async def fake_bild(raw, mime, prompt, n, local_only=False):
    BILDER.append(prompt)
    return "OK", "test"


h._code_ki, h.vision_describe = fake_ki, fake_bild
h.push_app = lambda text, **kw: pushes.append((text, kw)) or (True, "")
_fa = h.fact_add


def fact_add(*a, **kw):
    fakten.append(a[0])
    try:
        return _fa(*a, **kw)
    except Exception:  # noqa: BLE001
        return None


h.fact_add = fact_add
b = io.BytesIO()
Image.linear_gradient("L").resize((80, 45)).save(b, "PNG")
PNG = b.getvalue()


def fake_probe(code, modelle=None, **kw):
    PROBEN.append((code, modelle))
    return {"ok": False, "fehler": ["ReferenceError: gibtEsNicht is not defined"], "bild": b""} if "gibtEsNicht" in code else {"ok": True, "fehler": [], "bild": PNG}


async def warten(ab, sid, bis=400):
    t = time.time()
    await asyncio.sleep(0.2)
    while not h._sp_runs.get(sid, {}).get("fertig") and time.time() - t < bis:
        await asyncio.sleep(0.1)
    return next(x for x in ab.alle() if x["id"] == sid)


def texte(s):
    return " | ".join(x["text"] for x in s["schritte"])


async def sag(t):
    return await h.phase2_intent(t, "pc") or {}


async def main():
    h._db_init()
    for f in ("_notes_init", "_listen_init", "_p3_init", "_as_init", "_thoughts_init", "_agk_init", "_wk_init"):
        if hasattr(h, f):
            getattr(h, f)()

    # --- Noch nichts installiert: ehrliche Antwort, nichts wird von selbst geladen ---
    if not ECHT:
        r = await sag("Bau mir ein Spiel, in dem ein Fuchs Kristalle sammelt")
        # ohne Baukasten ist das keine Sackgasse mehr: das Spiel entsteht als eigenes Projekt (Webseite)
        lauf = h._code_auftraege()
        check("eigenes Projekt" in r.get("say", "") and len(lauf) == 1 and "Fuchs" in lauf[0]["ziel"], f"ohne Baukasten: baut als eigenes Projekt ({r.get('say')})")
        h._code_runs.setdefault(lauf[0]["id"], {})["stop"] = True
        h._kv_set("code_auftraege", [])
        r = {}
        try:
            h.spiel_bauen("Ein Fuchs sammelt Kristalle")
        except RuntimeError as exc:
            r = {"say": str(exc)}
        check("Server-Update" in r.get("say", ""), f"und der Baukasten selbst sagt, wie er kommt ({r.get('say')})")
        lib = tmp / "spiele" / "lib" / "three" / "build"
        lib.mkdir(parents=True)
        (lib / "three.module.js").write_text("export const a=1;", encoding="utf-8")
        (tmp / "spiele" / "ready").write_text("ok")
        (tmp / "spiele" / "geheim.txt").write_text("nicht lesen")
        gestartet = []
        echt_spawn = h._bg_spawn
        h._bg_spawn = lambda titel, f, **kw: gestartet.append(titel)
        r = await sag("Modelliere mir einen Fuchs")
        check("Blender fehlt" in r.get("say", "") and not gestartet, f"ohne Blender: fragt, lädt nichts ungefragt ({r.get('say')})")
        check(h.TOOLS["blender_einrichten"]["risk"] == "kritisch" if isinstance(h.TOOLS.get("blender_einrichten"), dict) else True, "Blender installieren fragt vorher")
        r = await sag("Installiere Blender")
        check(gestartet == ["Blender einrichten"], f"„Installiere Blender“ startet das Laden ({r.get('say')})")
        h._bl_setup.update(laeuft=False, text="")
        h._bg_spawn = echt_spawn
        h._sp_probe_sync = fake_probe

    # --- Spiel per Sprache: erster Versuch kaputt, Jarvis merkt es und bessert nach; Modell kommt aus Blender ---
    if not ECHT:
        os.environ["JARVIS_BLENDER_CMD"] = json.dumps([sys.executable, str(ROOT / "tests" / "blender_mcp_attrappe.py"), str(LOG)])
    ANTWORT[:] = [f"```js\n{KAPUTT}\n```"]
    r = await sag("Jarvis, bau mir ein Spiel, in dem ein Fuchs auf einer Insel Kristalle sammelt")
    check(r.get("handled") and "baue" in r.get("say", ""), f"Sprache startet den Bau ({r.get('say')})")
    s = await warten(h.SPIELE, h.SPIELE.get()["id"])
    check(s["status"] == "fertig" and s["version"] == 1 and not s.get("vorlage"), f"Spiel fertig ({s['status']}, {s.get('fehler')}, {texte(s)[-300:]})")
    check("gibtEsNicht" in texte(s) and any("gibtEsNicht is not defined" in f[-1]["content"] for f in FRAGEN), "Fehler beim Selbst-Spielen gefunden und der KI genannt")
    check("fuchs" in (s.get("modelle") or {}) and (h.SP_DATA / s["id"] / "modelle" / "fuchs.glb").exists(), "Modell „fuchs“ kam von selbst aus Blender")
    check(any("fertiges Beispiel" in f[-1]["content"] and "starten" in f[-1]["content"] for f in FRAGEN), "KI bekommt eine passende Vorlage als Beispiel")
    check((h.SP_DATA / s["id"] / "bild.png").exists() and BILDER, "Bild vom Spiel gemacht und angesehen")
    check(any("Kristalle" in f for f in fakten) and any(k.get("kind") == "spiele" for _, k in pushes), "ins Gehirn geschrieben, Push geschickt")

    # --- Ändern, Fehlschlag behält alte Version, zurück auf Version 1, Archiv ---
    r = await sag("Ändere das Spiel: die Kiste soll blau sein")
    s = await warten(h.SPIELE, s["id"])
    check(s["version"] == 2 and "Das Spiel bisher" in FRAGEN[-1][-1]["content"], f"Änderung = neue Version ({r.get('say')})")
    ANTWORT[:] = ["Tut mir leid."] * 4
    await sag("Ändere das Spiel: mach alles kaputt")
    s = await warten(h.SPIELE, s["id"])
    check(s["version"] == 2 and s["status"] == "fertig" and "bisherige Version bleibt" in s["fehler"], "misslungene Änderung lässt das Spiel, wie es war")
    r = await h._t_spiel({"aktion": "version", "nr": 1}, {})
    s = h.SPIELE.get(s["id"])
    check(r.get("ok") and s["version"] == 3 and h.SPIELE.code(s) == h.SPIELE.code(s, 1), "zurück auf Version 1 (als neue Version, nichts gelöscht)")
    r = await sag("Starte das Spiel")
    check((r.get("show") or {}).get("url", "").endswith("#spiel=" + s["id"]), f"„Starte das Spiel“ öffnet es ({r.get('show')})")
    r = await sag("Zeig mir meine Spiele")
    check("Fuchs" in r.get("say", "") or "Kristalle" in r.get("say", ""), f"Liste per Sprache ({r.get('say')})")
    await h._t_spiel({"aktion": "archivieren"}, {})
    check(h.SPIELE.get() is None and (h.SP_DATA / s["id"] / "v1.js").exists(), "archiviert, Dateien bleiben")
    await h._t_spiel({"aktion": "zurueckholen"}, {})
    check(h.SPIELE.get()["id"] == s["id"], "zurückgeholt")

    # --- KI schafft es nicht: passende Vorlage und ehrliche Meldung ---
    ANTWORT[:] = ["nö"] * 4
    x = h.spiel_bauen("Ein Autorennen bei Nacht durch die Stadt")
    x = await warten(h.SPIELE, x["id"])
    check(x["status"] == "fertig" and x.get("vorlage") == "Nachtrennen" and "nicht hinbekommen" in pushes[-1][0], f"Rückfall auf Vorlage, ehrlich gesagt ({pushes[-1][0]})")
    # --- Rollenspiel: eigene Vorlage, Pflichtpunkte; abgeschnittene Antworten werden zu Ende geschrieben statt weggeworfen ---
    check(all(h._sp_vorlage(t) == "verlies" for t in ("Bau mir ein kleines RPG mit Schiffen", "Ein Rollenspiel im Wald", "Ein Abenteuer mit einem Ritter")) and
          h._sp_vorlage("Ein Autorennen") == "rennen" and h._sp_vorlage("Verteidige die Burg gegen Zombies") == "abwehr", "Rollenspiele bekommen die Rollenspiel-Vorlage, andere nicht")
    FRAGEN.clear()
    ganz = h._sp_lies(h.SP_ASSETS / "vorlagen" / "verlies.js")
    z = ganz.split("\n")
    ANTWORT[:] = ["```js\n" + "\n".join(z[:40]) + "\n" + z[40][:12], "```js\n" + "\n".join(z[38:]) + "\n```"]
    x = await warten(h.SPIELE, h.spiel_bauen("Ein kleines RPG mit Monstern und Schätzen")["id"])
    check(x["status"] == "fertig" and not x.get("vorlage") and h.SPIELE.code(x).strip() == ganz.strip(), f"abgeschnitten: Rest geholt und nahtlos angefügt ({x.get('fehler')})")
    check(len(FRAGEN) == 2 and "Mindestens drei Monster" in FRAGEN[0][-1]["content"] and "NUR den Rest" in FRAGEN[1][-1]["content"], "Pflichtpunkte stehen im Auftrag, danach wird nur der Rest verlangt")
    check(h._sp_kleben("a\nb", "```js\nimport x from 'jarvis-spiel';\n```").count("jarvis-spiel") == 1 and h._sp_halb("```js\nkurz") == "" and h._sp_halb("```js\n" + ganz + "\n```") == "",
          "von vorn angefangen: neue Antwort zählt; ganze oder winzige Antworten werden nicht geklebt")
    # --- Gespräch über das Spiel: Stand, öffnen, Wünsche während des Baus, Rückmeldung nach dem Spielen, zurück, weg ---
    if not ECHT:
        vorher = [x["id"] for x in h.SPIELE.alle() if x.get("status") != "archiv"]
        for i in vorher:
            h.SPIELE.archiv(i, True)
        r = await sag("Starte das Spiel")
        check("Es gibt noch kein Spiel" in r.get("say", ""), f"ohne Spiel: sagt, wie es losgeht ({r})")
        for satz, soll in (("Bau mir ein Snake", "Bau mir ein Snake als Webseite"), ("Programmier mir Tetris", "Bau mir ein Tetris als Webseite"), ("Kannst du mir ein RPG bauen?", "Bau mir ein RPG"),
                           ("Ich will ein Rollenspiel haben", "Bau mir ein Rollenspiel"), ("Mach ein Quiz mit mir", ""), ("Schreib mir ein Quiz über Tiere", ""), ("Ich will ein Spiel kaufen", ""),
                           ("Kannst du Schach spielen?", ""), ("Ich möchte ein neues Auto haben", ""), ("Bau mir ein Spiel", "")):
            check(h.sp_wunsch(satz) == soll, f"„{satz}“ -> „{h.sp_wunsch(satz)}“")
        n = len(h.SPIELE.alle())
        await sag("Mach ein Foto vom Spiel")
        check(len(h.SPIELE.alle()) == n, "„Mach ein Foto vom Spiel“ baut kein Spiel")
        tor, prev_ki, gefragt = asyncio.Event(), h._sp_ki, []

        async def langsam(system, user, max_tokens=9000):
            gefragt.append(user)
            await tor.wait()
            return "```js\n" + ganz + "\n```"
        h._sp_ki = langsam
        r = await sag("Bau mir ein kleines RPG")
        check("Ich baue das Spiel" in r.get("say", ""), f"„RPG“ ist ein Spiel, keine neue Jarvis-Funktion ({r.get('say')})")
        await asyncio.sleep(0.1)
        s2 = h.SPIELE.get()
        check(h.SPIELE.laeuft(s2) and h._ki_baut(), "gilt als in Arbeit, Lernen wartet solange")
        for satz in ("Wie weit bist du mit dem Spiel?", "Wie lange dauert es noch?", "Zeig mir das Spiel"):
            r = await sag(satz)
            check("noch in Arbeit" in r.get("say", ""), f"„{satz}“: ehrlicher Stand ({r.get('say')})")
        r = await sag("Der Held soll schneller laufen")
        check("Notiert" in r.get("say", "") and h._sp_danach(s2["id"]), f"Wunsch während des Baus wird gemerkt ({r.get('say')})")
        for satz, teil in (("Und jetzt?", "noch in Arbeit"), ("Du hängst", "arbeite noch daran"), ("Kannst du noch einen Endgegner einbauen?", "Notiert"), ("Vergiss das mit den Fallen", "Ohne Fallen"), ("Und mit mehr Gegnern", "Notiert"),
                            ("Zeig her", "noch in Arbeit"), ("Wie spiele ich das?", "noch nicht fest"), ("Nenn es Schattenburg", "heißt jetzt „Schattenburg“")):
            r = await sag(satz)
            check(teil in r.get("say", ""), f"„{satz}“ während des Baus ({r.get('say')})")
        for satz in ("Mach das Licht aus", "Vergiss das mit dem Termin", "Der Wecker soll um 7 klingeln", "Die Heizung soll wärmer sein", "Wie wird das Wetter?", "Die Einkaufsliste soll leer sein", "Bau mir ein Spiel", "Wann ist das Spiel Bayern gegen Dortmund?"):
            check(await h._sp_folge(satz, "pc") is None, f"„{satz}“ meint nicht das Spiel")
        tor.set()
        for _ in range(200):
            s2 = h.SPIELE.get(s2["id"])
            if s2["version"] == 2 and not h.SPIELE.laeuft(s2):
                break
            await asyncio.sleep(0.05)
        check(s2["version"] == 2 and "schneller laufen" in gefragt[-1] and not h._sp_danach(s2["id"]), f"und direkt nach dem Bau eingebaut (Version {s2['version']})")
        check(s2["titel"] == "Schattenburg", f"Der neue Name übersteht den laufenden Bau: {s2['titel']}")
        for satz, teil in (("Ist das Spiel fertig?", "ist fertig"), ("Wo finde ich das Spiel?", "Ich öffne"), ("Das Spiel ist langweilig", "anders machen"), ("Macht Spaß", "freut mich")):
            r = await sag(satz)
            check(teil in r.get("say", ""), f"„{satz}“ ({r.get('say')})")
        r = await sag("Wie spielt man das?")
        check("Steuerung: WASD" in r.get("say", "") and "Schätze" in r.get("say", ""), f"„Wie spielt man das?“ nennt Ziel und Tasten ({r.get('say')})")
        for satz, teil in (("Was kann man da alles machen?", "Steuerung: WASD"), ("Worum geht es da?", "Schätze"), ("Geht das auch in 3D?", "schon in 3D"), ("Kann man das zu zweit spielen?", "für eine Person"), ("Bau noch eins", "Was für ein Spiel")):
            r = await sag(satz)
            check(teil in r.get("say", ""), f"„{satz}“ ({r.get('say')})")
        h._eg_getan.pop("pc", None)
        h._sp_letzt["pc"] = (s2["id"], time.time())
        check(not h._SF_SCHWER.match("Ich schaffe das heute nicht"), "„Ich schaffe das heute nicht“ meint nicht das Spiel")
        r = await sag("Mach das rückgängig")
        check("wie in Version 1" in r.get("say", ""), f"zurück auf die Version davor ({r.get('say')})")
        for satz, teil in (("Es ruckelt", "Behebe"), ("Der Held läuft viel zu langsam", "zu langsam"), ("Mach mehr Monster rein", "mehr Monster"), ("Ich kann nicht springen", "Behebe"), ("Der Held läuft nicht", "Behebe"), ("Ich sterbe immer", "zu schwer"), ("Ich komme nicht über die Brücke", "zu schwer"), ("Ich schaffe die nächste Runde nicht", "zu schwer")):
            n = len(gefragt)
            r = await sag(satz)
            for _ in range(200):
                if len(gefragt) > n and not h.SPIELE.laeuft(h.SPIELE.get(s2["id"])):
                    break
                await asyncio.sleep(0.05)
            check(len(gefragt) == n + 1 and teil in gefragt[-1], f"„{satz}“ ändert das Spiel ({r.get('say')})")
        h._eg_antwort["pc"] = ("Goethe war ein Dichter.", time.time() + 30)
        check(await h._sp_folge("Es ist zu lang", "pc") is None, "nach einem anderen Thema meint „es“ nicht mehr das Spiel")
        h._eg_antwort.pop("pc", None)
        r = await sag("Lösch das Spiel")
        check("Archiv" in r.get("say", "") and h.SPIELE.alle()[-1]["status"] == "archiv", f"weggeräumt, nicht gelöscht ({r.get('say')})")
        r = await sag("Hol es zurück")
        check("wieder da" in r.get("say", "") and h.SPIELE.get(s2["id"])["status"] == "fertig", f"zurückgeholt ({r.get('say')})")
        tor.clear()
        r = await sag("Bau mir ein Autorennen mit Kurven")
        r = await sag("Doch nicht")
        check("Ich höre" in r.get("say", ""), f"„Doch nicht“ stoppt den eben gestarteten Bau ({r.get('say')})")
        tor.set()
        for _ in range(200):
            if not h.SPIELE.laeuft(h.SPIELE.alle()[-1]):
                break
            await asyncio.sleep(0.05)
        h._kv_set("spiele_liste", h.SPIELE.alle()[:-1])   # wie vorher: s2 ist das letzte, weggeräumt
        h.SPIELE.archiv(s2["id"], True)

        # Neustart mitten im Bau: es geht von selbst weiter
        lst = h.SPIELE.alle()
        lst[-1].update(status="baut", start_t=time.time(), auftrag="Mehr Schätze", neustarts=0)
        h._kv_set("spiele_liste", lst)
        prev_wieder, wieder = h._sp_wieder, []

        async def merk(*a):
            wieder.append(a)
        h._sp_wieder = merk
        await h._sp_start()
        await asyncio.sleep(0.05)
        check(wieder and wieder[0][1] == "Mehr Schätze", "nach einem Neustart wird die angefangene Änderung wieder aufgenommen")
        h._sp_wieder, n = prev_wieder, len(gefragt)
        await h._sp_wieder(*wieder[0], warten=0)
        for _ in range(200):
            if len(gefragt) > n and not h.SPIELE.laeuft(h.SPIELE.get(wieder[0][0])):
                break
            await asyncio.sleep(0.05)
        check(len(gefragt) == n + 1 and "Mehr Schätze" in gefragt[-1], "und wirklich zu Ende gebaut")

        # Lokales Modell kurz weg: warten statt aufgeben
        h._sp_ki, prev_code, prev_pausen, z = prev_ki, h._code_ki, h._SP_PAUSEN, [0]

        async def wackelt(*a, **k):
            z[0] += 1
            if z[0] < 3:
                raise RuntimeError("Das lokale Modell antwortet nicht (ReadTimeout)")
            return {"text": "da"}
        h._code_ki, h._SP_PAUSEN = wackelt, (0.01, 0.01, 0.01)
        check(await h._sp_ki("a", "b") == "da" and z[0] == 3, "Aussetzer des lokalen Modells beendet den Bau nicht")
        h._code_ki, h._SP_PAUSEN = prev_code, prev_pausen
        h.SPIELE.archiv(wieder[0][0], True)
        for i in vorher:
            h.SPIELE.archiv(i, False)
    for v in h._SP_VORLAGEN:
        code = h._sp_lies(h.SP_ASSETS / "vorlagen" / f"{v}.js")
        try:
            h._sp_code_aus(f"```js\n{code}\n```")
            check(True, f"Vorlage {v} ist gültig")
        except ValueError as exc:
            check(False, f"Vorlage {v}: {exc}")
    for schlecht, wort in (('import x from "https://boese.example/a.js"; import {starten} from "jarvis-spiel"; const s=await starten({}); s.los();', "Nicht erlaubt"),
                           ('import {starten} from "jarvis-spiel"; const s=await starten({});', "s.los()"), ("```js\nimport {starten} from \"jarvis-spiel\"", "abgeschnitten")):
        try:
            h._sp_code_aus(schlecht)
            check(False, f"müsste ablehnen: {wort}")
        except ValueError as exc:
            check(wort in str(exc), f"lehnt ab: {wort}")

    # --- Blender-Modell per Sprache, Safe Mode, an den 3D-Designer ---
    ANTWORT[:] = [f"```python\nimport os\n{BPY}\n```"]
    r = await sag("Modelliere mir einen kleinen roten Turm")
    m = await warten(h.MODELLE, h.MODELLE.get()["id"])
    d = h.BL_DATA / m["id"]
    check(m["status"] == "fertig" and all((d / f).exists() for f in ("modell.glb", "modell.blend", "bild.png", "v1.py")), f"Modell fertig ({r.get('say')}; {m['status']}; {texte(m)[-300:]})")
    check("import os" not in h.MODELLE.code(m) and "Versuch 1" in texte(m), "Skript mit os wurde vom Safe Mode abgelehnt und neu geschrieben")
    r = await h._t_blender({"aktion": "drucken", "groesse_mm": 80}, {})
    job = max(h._scan_jobs.values(), key=lambda j: j.get("created", 0)) if getattr(h, "_scan_jobs", None) else {}
    check(r.get("ok") and r.get("scan3d"), f"liegt im 3D-Designer ({r}, {job.get('title', job.get('name', ''))})")
    if not ECHT:
        zeilen = [json.loads(z) for z in LOG.read_text(encoding="utf-8").splitlines()]
        env = zeilen[0]["env"]
        check("GEHEIM_TEST_KEY" not in env and env.get("BLENDER_MCP_SAFE_MODE") == "1" and env.get("DISABLE_TELEMETRY") == "1" and env.get("HTTPS_PROXY", "").endswith(":9"),
              "Blender bekommt keine Schlüssel, kein Netz, Safe Mode an, Telemetrie aus")
    await h.BLENDER.stop()

    # --- Sprache: nichts wegschnappen ---
    check(h.SPIELE.get(s["id"])["titel"].startswith("Ein Fuchs") or "Fuchs" in s["titel"] and not s["titel"].startswith("In dem"), f"kurzer Titel ({s['titel']})")
    vorher = len(h.SPIELE.alle()) + len(h.MODELLE.alle())
    for t in ("Bau mir ein Minecraft Spiel mit Türmen", "Mach ein Beispiel für eine Excel-Formel", "Spiel Musik von Queen", "Starte den Minecraft-Server", "Wann ist das nächste Spiel von Bayern"):
        try:
            await asyncio.wait_for(h.phase2_intent(t, "pc"), 20)
        except Exception:  # noqa: BLE001
            pass
    check(len(h.SPIELE.alle()) + len(h.MODELLE.alle()) == vorher, "andere Sätze lösen keinen Bau aus")
    check("SPIELE + BLENDER" in h._agent2_system("", "pc", "bau mir ein game") and "SPIELE + BLENDER" not in h._agent2_system("", "pc", "wie wird das wetter"), "Jarvis kennt die Regeln nur, wenn es passt")

    # --- Programmier-KI nutzt dieselben Bibliotheken von selbst ---
    async def leer(n, info, a):
        return ""
    h._sp_prev_ecc_auftrag = leer
    check("three@0.187.0" in await h._ecc_auftrag("x", {}, {"ziel": "Baue eine 3D-Ansicht mit WebGL"}) and not await h._ecc_auftrag("x", {}, {"ziel": "Login-Seite reparieren"}),
          "Programmier-KI bekommt den Hinweis nur bei 3D/Spielen")

    # --- HTTP ---
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=("127.0.0.1", 5)), base_url="http://127.0.0.1", timeout=60) as c:
        st = (await c.get("/j/spiele/stand")).json()
        check(st["bereit"] and st["blender"]["bereit"] and len(st["spiele"]) == 4 and str(tmp) not in json.dumps(st), "Stand für das Fenster")
        sp = next(z for z in st["spiele"] if z["id"] == s["id"])
        r = await c.get(sp["dateien"]["code"])
        check(r.status_code == 200 and r.headers["content-type"].startswith("text/plain") and r.headers.get("x-content-type-options") == "nosniff", "Spiel-Code nur als Text (nie als Skript der Jarvis-Seite)")
        check((await c.get(f"/j/spiele/datei/spiel/{s['id']}/m-fuchs")).status_code == 200, "Modell für das Spiel abrufbar")
        r = await c.get(f"/j/spiele/lib/~{st['stand']}/three/build/three.module.js")
        check(r.status_code == 200 and r.headers.get("access-control-allow-origin") == "*" and "immutable" in r.headers.get("cache-control", ""), "Bibliothek mit CORS und dauerhaftem Speicher")
        check((await c.get("/j/spiele/lib/jarvis-spiel.js")).status_code == 200, "Baukasten abrufbar")
        for boese in ("../geheim.txt", "..%2Fgeheim.txt", "%2e%2e/ready", "~x/../../ready", "/etc/passwd"):
            check((await c.get("/j/spiele/lib/" + boese)).status_code in (400, 404), f"kein Ausbruch: {boese}")
        for boese in ("v1.js.bak", "..%2F..%2Fjarvis.db", "m-..%2Fx"):
            check((await c.get(f"/j/spiele/datei/spiel/{s['id']}/{boese}")).status_code in (400, 404), f"keine fremde Datei: {boese}")
        r = await c.post("/j/spiele/aktion", json={"art": "spiel", "id": s["id"], "aktion": "rekord", "punkte": 120})
        await c.post("/j/spiele/aktion", json={"art": "spiel", "id": s["id"], "aktion": "rekord", "punkte": 50})
        check(h.SPIELE.get(s["id"])["rekord"] == 120, "Rekord bleibt der höchste")
        check((await c.post("/j/spiele/aktion", json={"aktion": "bauen", "text": ""})).status_code == 400, "leerer Auftrag wird abgelehnt")
        f = (await c.get("/j/spiele/fenster")).text
        check('"sandbox", "allow-scripts allow-pointer-lock"' in f and "allow-same-origin" not in f and "innerHTML" not in f, "Fenster: Spiel läuft abgeschottet, kein innerHTML")
    # Von außen (nicht dieser Rechner), ohne Anmeldung: nur die offenen Bibliotheken
    if hasattr(h, "PUBLIC_PATHS"):
        src = (hud / "hud_server.py").read_text(encoding="utf-8")
        check(re.search(r'startswith\(\("/assets/fonts/", "/j/spiele/lib/"\)\)', src) is not None, "ohne Anmeldung sind nur Schriften und offene Bibliotheken frei")

    if ECHT:
        p = await asyncio.to_thread(h._sp_probe_sync, KAPUTT)
        check(not p["ok"] and "gibtEsNicht" in p["fehler"][0], f"echter Browser findet den Fehler ({p['fehler'][:1]})")
        p = await asyncio.to_thread(h._sp_probe_sync, 'import {starten} from "jarvis-spiel"; const s = await starten({}); s.los(); s.jedesBild(() => { for (;;) {} });', None, 40)
        check(not p["ok"] and ("hängt" in p["fehler"][0] or "bleibt stehen" in p["fehler"][0]), f"Endlosschleife erkannt ({p['fehler'][:1]})")
        p = await asyncio.to_thread(h._sp_probe_sync, 'import {starten} from "jarvis-spiel"; const s = await starten({}); s.los(); fetch("https://example.com/x");')
        check(not p["ok"], f"kein Internet im Spiel ({p['fehler'][:1]})")
        for v in h._SP_VORLAGEN:
            p = await asyncio.to_thread(h._sp_probe_sync, h._sp_lies(h.SP_ASSETS / "vorlagen" / f"{v}.js"))
            check(p["ok"] and not p.get("ohne") and len(p["bild"]) > 5000, f"Vorlage {v} läuft im echten Browser ({p['fehler'][:1]}, {p.get('ohne')})")
        aus = Path(os.environ.get("SPIELE_BILDER", str(tmp)))
        shutil.copy2(d / "bild.png", aus / "modell.png")
        shutil.copy2(h.SP_DATA / s["id"] / "bild.png", aus / "spiel.png")


asyncio.run(main())
print(f"\n{'ALLES OK' if not fehler else str(len(fehler)) + ' FEHLER: ' + '; '.join(fehler)}")
shutil.rmtree(tmp, ignore_errors=True)
os._exit(1 if fehler else 0)
