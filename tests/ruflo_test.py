"""Ruflo + sparsame Code-KI: lokales Modell zuerst, Bezahl-KI nur nach Ja, KI-Team (Architekt, Entwickler, Tester, Prüfer),
Ruflo-Prozess (Sperrliste, leere Umgebung, Selbstheilung), Programmier-Test, Sprache, Installation.

Mit nachgebautem Ollama (HTTP) und nachgebautem Ruflo (stdio). Mit RUFLO_ECHT=<ordner mit node_modules> zusätzlich gegen das echte Ruflo.
Aufruf: python tests/ruflo_test.py
"""
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-ruflo-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
echt = os.environ.get("RUFLO_ECHT", "")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
LOG = tmp / "ruflo.log"
os.environ["JARVIS_RUFLO_CMD"] = json.dumps([sys.executable, str(ROOT / "tests" / "ruflo_attrappe.py"), str(LOG)])
os.environ["GITHUB_TOKEN"] = "geheim-darf-nicht-raus"

# ---------------- nachgebautes Ollama ----------------
DREH: list = []      # Antworten des Entwicklers (nacheinander)
ARCH: list = []      # Antworten des Architekten
PRUEF: list = []     # Antworten des Prüfers
anfragen: list = []  # alle /api/chat-Anfragen
modus = {"aus": False, "warten": 0.0}
CMT = {"dauer.py": json.dumps({"werkzeug": "schreiben", "args": {"pfad": "dauer.py", "inhalt": (
           "import re\ndef minuten(text):\n    h = re.search(r'(\\d+)h', text)\n    m = re.search(r'(\\d+)m', text)\n"
           "    return (int(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)\n")}}),
       "korb.py": json.dumps({"werkzeug": "aendern", "args": {"pfad": "korb.py", "alt": "s * prozent", "neu": "s * prozent / 100"}}),
       "gruppen.py": json.dumps({"werkzeug": "schreiben", "args": {"pfad": "gruppen.py", "inhalt": "import os\ndef gruppiere(l, n):\n    return os.listdir('/')"}}),
       "app/login.py": json.dumps({"werkzeug": "lesen", "args": {"pfad": "app/login.py", "von": 200, "bis": 220}})}


class Ollama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, d, code=200):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._json({"models": [{"name": "qwen3.5:4b", "size": 3_000_000_000}, {"name": "qwen3-coder:30b", "size": 19_000_000_000}]})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/api/chat":
            return self._json({})
        anfragen.append(d)
        if modus["aus"]:
            return self._json({"error": "out of memory"}, 500)
        sysm, letzte = d["messages"][0]["content"], d["messages"][-1]["content"]
        if "Software-Architekt" in sysm:
            t = ARCH.pop(0) if ARCH else "kein json"
        elif "Du bist der Prüfer" in sysm:
            t = PRUEF.pop(0) if PRUEF else '{"maengel": []}'
        elif "Du bist ein Programmier-Agent. Antworte" in sysm:
            t = next(v for k, v in CMT.items() if k in letzte)
        elif "Programmier-Agent" in sysm:
            t = DREH.pop(0) if DREH else {"werkzeug": "fertig", "args": {"zusammenfassung": "fertig"}}
            t = t if isinstance(t, str) else json.dumps(t)
        else:
            t = "Alles gut."
        self.send_response(200)
        self.end_headers()
        halb = len(t) // 2
        try:
            for stueck in (t[:halb], t[halb:]):
                self.wfile.write((json.dumps({"message": {"content": stueck}, "done": False}) + "\n").encode())
                self.wfile.flush()
                if modus["warten"]:
                    time.sleep(modus["warten"])
            self.wfile.write((json.dumps({"message": {"content": ""}, "done": True, "eval_count": 100, "eval_duration": 10_000_000_000,
                                          "prompt_eval_count": 1000, "prompt_eval_duration": 10_000_000_000}) + "\n").encode())
        except OSError:
            pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
threading.Thread(target=srv.serve_forever, daemon=True).start()

os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h.OLLAMA = f"http://127.0.0.1:{srv.server_port}"
h.LOCAL_MODEL = "qwen3.5:4b"
pushes, bezahlt = [], []
h.push_app = lambda text, **kw: pushes.append(text) or (True, "")
fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was, flush=True)
    if not ok:
        fehler.append(was)


def log():
    return [json.loads(z) for z in LOG.read_text("utf-8").splitlines()] if LOG.exists() else []


async def fertig(aid, zeit=60):
    t = time.time()
    while time.time() - t < zeit:
        a = h._code_auftrag_get(aid)
        if a["status"] != "laeuft" and aid not in h._code_runs:
            return a
        await asyncio.sleep(0.05)
    raise SystemExit(f"Auftrag hängt: {h._code_auftrag_get(aid)}")


def W(w, **a):
    return {"werkzeug": w, "args": a}


async def main():
    h._db_init(), h._notes_init(), h._listen_init(), h._p3_init(), h._thoughts_init(), h._agk_init()
    h.CODE_DIR = tmp / "code"

    # ---- Einstellungen ----
    c = h.code_cfg()
    check(c["ki"] == "sparsam" and c["bezahl"] == "fragen" and c["team"] and not c["gratis_online"], "Standard: lokal zuerst, Bezahl-KI nur nach Rückfrage, Gratis-Internet aus")
    h._kv_set("code_cfg", {"ki": "auto", "aufwand": "hoch"})
    orig = asyncio.create_task
    h.asyncio.create_task = lambda co, **k: co.close()
    await h._ct_start()
    check(h.code_cfg()["ki"] == "sparsam" and h.code_cfg()["aufwand"] == "hoch", "Alter Standard „automatisch“ wird einmal auf sparsam umgestellt, Rest bleibt")
    h.code_cfg_set(ki="auto")
    await h._ct_start()
    h.asyncio.create_task = orig
    check(h.code_cfg()["ki"] == "auto", "Danach bleibt eine eigene Wahl „automatisch“ bestehen")
    h.code_cfg_set(ki="sparsam", aufwand="mittel", pruefen=False)

    # ---- Modellwahl, Kontext, Kürzen ----
    await h._ollama_installed_refresh(0)
    check(h.code_modell() == "qwen3-coder:30b", f"Ohne Messung gewinnt das Programmier-Modell: {h.code_modell()}")
    lang = [{"role": "system", "content": "S" * 500}, {"role": "user", "content": "ZIEL"}] + [
        {"role": "assistant" if i % 2 == 0 else "user", "content": f"{i} " + "x" * 5000} for i in range(20)]
    k = h._code_kuerzen(lang, 20000)
    check(sum(len(m["content"]) for m in k) <= 20000 and k[0] == lang[0] and k[1] == lang[1] and k[-1] == lang[-1] and [m["role"] for m in k[2:4]] == ["assistant", "user"],
          "Langer Verlauf passt in den Kontext, Auftrag und letztes Ergebnis bleiben ganz")
    k = h._code_kuerzen([{"role": "system", "content": "s"}, {"role": "user", "content": "y" * 90000}], 8000)
    check(sum(len(m["content"]) for m in k) <= 8200, "Auch eine einzelne riesige Nachricht wird passend gekürzt")

    # ---- Projekt ----
    p = tmp / "code" / "demo"
    await h.code_projekt_neu("demo")
    (p / "rechner.py").write_text("def addiere(a, b):\n    return a - b\n", "utf-8")
    (p / "login.py").write_text("def ok(name):\n    return False\n", "utf-8")
    (p / "alt.js").write_text("var a = 1;\n", "utf-8")
    (p / "tests").mkdir()
    (p / "tests" / "rechner_test.py").write_text("import sys\nsys.path.insert(0, '.')\nfrom rechner import addiere\nassert addiere(1, 2) == 3\n", "utf-8")
    _n, info = h._code_projekt("demo")
    if not (p / ".git").exists():
        await h._code_git(p, "init", "-q")
    await h._code_git(p, "add", "-A")
    await h._code_git(p, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "Start")
    pr = h._code_projekte()
    pr["demo"].setdefault("kontext", {})["tests"] = [f"{sys.executable} tests/rechner_test.py"]
    h._code_save_projekte(pr)

    async def nie(conf, *a, **kw):
        bezahlt.append(conf["model"])
        return BEZ.pop(0) if BEZ else ""
    BEZ: list = []
    h._ai_call = nie
    h._ai_confs = lambda: [{"provider": "anthropic", "model": "bezahl-modell", "url": "x", "key": "k"}]

    # ---- KI-Team: zwei Pakete, Prüfer findet einen Mangel, alles lokal ----
    ARCH.append(json.dumps({"pakete": [
        {"titel": "Addieren", "auftrag": "addiere soll plus rechnen", "dateien": ["rechner.py"], "fertig_wenn": "Tests grün", "en": "fix add function"},
        {"titel": "Login", "auftrag": "ok soll bei sven True liefern", "dateien": ["login.py"], "en": "hard login change"}]}))
    DREH[:] = [W("lesen", pfad="rechner.py"), W("aendern", pfad="rechner.py", alt="a - b", neu="a + b"), W("umformen", pfad="alt.js", art="var-to-const"),
               W("fertig", zusammenfassung="addiere rechnet plus."),
               W("aendern", pfad="login.py", alt="return False", neu="return name == 'x'"), W("fertig", zusammenfassung="Login prüft den Namen.", offen=["Doku"]),
               W("aendern", pfad="login.py", alt="== 'x'", neu="== 'sven'"), W("fertig", zusammenfassung="Name korrigiert.")]
    PRUEF.append(json.dumps({"maengel": [{"datei": "login.py", "was": "falscher Name", "schwere": "hoch"}, {"datei": "a", "was": "Stil", "schwere": "niedrig"}]}))
    r = await h.code_team_aktion({"aktion": "start", "ziel": "Rechner und Login in Ordnung bringen", "projekt": "demo"})
    a = await fertig(r["id"])
    pk = a["team"]["pakete"]
    check(a["status"] == "fertig" and [x["status"] for x in pk] == ["fertig"] * 3, f"Team erledigt zwei Pakete und eine Nachbesserung: {a['status']} {a.get('fehler', '')} {[x['titel'] for x in pk]}")
    check("a + b" in (p / "rechner.py").read_text() and "'sven'" in (p / "login.py").read_text(), "Die Dateien sind wirklich geändert")
    check((p / "alt.js").read_text() == "const a = 1;\n", "Umformen ohne KI über Ruflo")
    check(a["tests"]["ok"] and a["offen"] == ["Doku"] and "addiere rechnet plus" in a["zusammenfassung"] and "Name korrigiert" in a["zusammenfassung"],
          "Tests grün, Offenes und Ergebnisse aller Pakete im Abschluss")
    check(not bezahlt and a["ki_zahl"]["bezahlt"] == 0 and a["ki_zahl"]["lokal"] >= 10, f"Keine Bezahl-KI benutzt: {a['ki_zahl']}")
    check("keine Bezahl-KI" in h._code_auftrag_text(a), "Der Auftrag sagt selbst, dass er kostenlos war")
    check([x["stufe"] for x in pk[:2]] == ["leicht", "schwer"] and a["team"]["risiko"][-1]["risiko"] in ("hoch", "niedrig")
          and any(x["datei"] == "login.py" and x["risiko"] == "hoch" for x in a["team"]["risiko"]), "Ruflo schätzt Schwierigkeit und Datei-Risiko")
    namen = [x[0] for x in log()]
    check(namen.count("agent_spawn") == 4 and namen.count("task_create") == 3 and namen.count("task_complete") == 3 and namen.count("hooks_model-outcome") == 3
          and namen[-1] == "swarm_shutdown", f"Ruflo führt Team, Aufgaben und Lernen: {len(namen)} Aufrufe")
    gross = [x for x in anfragen if x["model"] == "qwen3-coder:30b"]
    check(len(gross) == len(anfragen) and all(x["options"]["num_ctx"] >= 8192 and x["stream"] for x in anfragen), "Alle Anfragen ans Code-Modell, mit eigenem Kontext und Streaming")
    zweites = next(x for x in anfragen if "DEIN PAKET (2 von 2)" in x["messages"][1]["content"])
    check(len(zweites["messages"]) == 2 and "Schon erledigt" in zweites["messages"][1]["content"], "Jedes Paket beginnt mit frischem Verlauf")
    env = json.loads(LOG.with_suffix(".env.json").read_text())
    check("GITHUB_TOKEN" not in env and not any(k.startswith("JARVIS") for k in env) and str(h.RF_DATA) in env["HOME"], "Ruflo bekommt keine Schlüssel und hat einen eigenen Ordner")

    # ---- Lokal kommt nicht weiter: erst fragen, dann (nur nach Ja) Bezahl-KI ----
    DREH[:] = ["blabla"] * 3
    ARCH.append("kein json")
    r = await h.code_auftrag_start_async("Schreib eine Begrüßung in gruss.py", "demo")
    a = await fertig(r["id"])
    check(a["status"] == "frage" and a["bezahl_frage"] and "Claude" in a["frage"] and "Geld" in a["frage"] and not bezahlt, f"Rückfrage statt still zu bezahlen: {a.get('frage')}")
    x = await h.phase2_intent("nein, lokal weiter", "t")
    check("kostenlos" in x["say"], f"Sprache: Nein ({x['say']})")
    a = await fertig(r["id"])
    check(a["status"] == "fertig" and not bezahlt and not a.get("bezahl_ok"), "Nach Nein geht es lokal weiter, ohne Bezahl-KI")
    DREH[:] = ["blabla"] * 3
    ARCH.append("kein json")
    r = await h.code_auftrag_start_async("Schreib eine Verabschiedung in ende.py", "demo")
    a = await fertig(r["id"])
    BEZ[:] = [json.dumps(W("schreiben", pfad="ende.py", inhalt="print('Tschüss')\n")), json.dumps(W("fertig", zusammenfassung="Fertig gemacht."))]
    x = await h.phase2_intent("ja, nimm die Bezahl-KI", "t")
    a = await fertig(r["id"])
    check(a["status"] == "fertig" and len(bezahlt) >= 2 and (p / "ende.py").exists() and a["ki_zahl"]["bezahlt"] >= 2, f"Nach Ja übernimmt die Bezahl-KI genau diesen Auftrag: {a['ki_zahl']}")
    bezahlt.clear()
    DREH[:] = [W("fertig", zusammenfassung="nichts zu tun")]
    ARCH.append("kein json")
    a = await fertig((await h.code_auftrag_start_async("Prüf bitte die Datei ende.py", "demo"))["id"])
    check(a["status"] == "fertig" and not bezahlt, "Der nächste Auftrag beginnt wieder kostenlos")

    modus["aus"] = True
    a = await fertig((await h.code_auftrag_start_async("Noch eine Datei schreiben bitte", "demo"))["id"])
    check(a["status"] == "frage" and "out of memory" in a["frage"], "Ollama kaputt: Rückfrage nennt den Grund")
    h.code_cfg_set(bezahl="nie")
    a = await fertig((await h.code_auftrag_start_async("Noch eine Datei schreiben bitte", "demo"))["id"])
    check(a["status"] == "fehler" and "ausgeschaltet" in a["fehler"] and not bezahlt, "Bezahl-KI = nie: ehrlicher Fehler, kein Geld")
    try:
        await h.code_pruefen("demo", "review", "rechner.py")
        check(False, "Prüfen ohne Auftrag darf nicht still bezahlen")
    except RuntimeError as e:
        check("ohne dein Ja" in str(e) and not bezahlt, "Prüfen ohne Auftrag bezahlt nicht still")
    check(await h.code_vervollstaendigen("demo", "a.py", "x = ", "") == "", "Vervollständigung bleibt leer statt Fehler")
    h.code_cfg_set(bezahl="erlaubt")
    BEZ[:] = [json.dumps({"pakete": []}), json.dumps(W("fertig", zusammenfassung="ok")), '{"maengel": []}']
    a = await fertig((await h.code_auftrag_start_async("Noch eine Datei schreiben bitte", "demo"))["id"])
    check(a["status"] == "fertig" and bezahlt, "Bezahl-KI = erlaubt: springt ein, wenn lokal nichts geht")
    a = await fertig((await h.code_auftrag_start_async("Noch eine Datei schreiben bitte", "demo"))["id"])
    check(a["status"] == "fehler" and "Auch die Internet-KI" in a["fehler"], "Beide KIs weg: ehrlicher Fehler statt Endlos-Rückfrage")
    modus["aus"] = False
    bezahlt.clear()
    h.code_cfg_set(bezahl="fragen")

    # ---- Schrittgrenze -> Rückfrage; Stopp mitten in einer langen Antwort; Fortsetzen beim offenen Paket ----
    DREH[:] = [W("dateien")] * 60
    ARCH.append(json.dumps({"pakete": [{"titel": "Eins", "auftrag": "erstes"}, {"titel": "Zwei", "auftrag": "zweites"}]}))
    r = await h.code_auftrag_start_async("Etwas, das nie fertig wird", "demo")
    a = await fertig(r["id"])
    check(a["status"] == "frage" and "nicht fertig" in a["frage"], "Schrittgrenze lokal erreicht: Rückfrage")
    DREH[:] = [W("fertig", zusammenfassung="eins"), W("fertig", zusammenfassung="zwei")]
    h.code_auftrag_fortsetzen(r["id"], "")
    a = await fertig(r["id"])
    check(a["status"] == "fertig" and a["zusammenfassung"] == "1. eins\n2. zwei" and not bezahlt, "Einfach „Fortsetzen“ macht kostenlos beim offenen Paket weiter")
    modus["warten"] = 1.0
    ARCH.append("kein json")
    r = await h.code_auftrag_start_async("Etwas Langes zum Stoppen", "demo")
    await asyncio.sleep(0.6)
    t0 = time.time()
    h._code_runs[r["id"]]["stop"] = True
    a = await fertig(r["id"])
    check(a["status"] == "gestoppt" and time.time() - t0 < 2.5, "Stopp wirkt, während das Modell noch schreibt")
    modus["warten"] = 0.0

    # ---- Nie auf „läuft“ hängen bleiben (Svens Fenster Updates: „Jarvis baut gerade um (0 Schritte)“, Ruflo blieb gesperrt) ----
    alt_kern = h._code_agent_lauf

    async def kracht(a_):
        raise OSError("Platte voll")
    h._code_agent_lauf = kracht
    r = await h.code_auftrag_start_async("Etwas, das beim Start abstürzt", "demo")
    a = await fertig(r["id"])
    h._code_agent_lauf = alt_kern
    check(a["status"] == "fehler" and "Platte voll" in a["fehler"] and not h._code_runs, f"Absturz im Auftrag: Fehler genannt, nichts bleibt belegt ({a['status']}, {h._code_runs})")
    h._code_auftrag_save({"id": "ctot", "projekt": "demo", "ziel": "Verwaist", "status": "laeuft", "start": time.time(), "schritte": [], "plan": []})
    h._code_signal("ctot", vorab=True)
    h._code_stopp("ctot")
    h._code_stopp("gibtsnicht")
    check(h._code_auftrag_get("ctot")["status"] == "gestoppt" and not h._code_runs, "Verwaister Auftrag lässt sich stoppen und hinterlässt keinen Eintrag")

    # ---- Lokal weiterbauen bis zum Ende: Schrittgrenze gilt nur für Bezahltes (29.12., RPG blieb liegen) ----
    h.code_cfg_set(max_schritte=5)
    bezahlt.clear()
    ein_paket = json.dumps({"pakete": [{"titel": "Alles", "auftrag": "alles bauen"}]})
    neues = [W("schreiben", pfad="rpg.py", inhalt=f"stufe = {i}\n") for i in range(35)]
    ARCH.append(ein_paket)
    DREH[:] = [*neues, W("fertig", zusammenfassung="RPG gebaut")]
    a = await fertig((await h.code_auftrag_start_async("Bau ein kleines RPG Abenteuer in rpg.py", "demo", name="RPG Abenteuer"))["id"])
    check(a["status"] == "fertig" and len(a["schritte"]) >= 28 and not bezahlt, f"Lokal geht es über die Schrittgrenze hinaus weiter: {a['status']}, {len(a['schritte'])} Schritte")
    ARCH.append(ein_paket)
    DREH[:] = [W("schreiben", pfad="hin.py", inhalt=f"x = {i % 2}\n") for i in range(300)]
    a = await fertig((await h.code_auftrag_start_async("Bau etwas, das nur hin und her ändert", "demo"))["id"])
    check(a["status"] == "frage" and "nicht voran" in a["frage"] and len(a["schritte"]) <= 40, f"Hin und her ist kein Fortschritt: {a['status']}, {len(a['schritte'])} Schritte")
    # Svens Satz aus dem Protokoll, danach der ganze Weg bis zum Pull Request
    a["name"] = "RPG Spiel"
    h._code_auftrag_save(a)
    x = await h.phase2_intent("wie ist der Stand zum rpg spiel?", "t")
    check("Rückfrage" in x["say"] and "bereit" not in x["say"], f"Stand kommt aus dem Auftrag, nicht aus der Erinnerung: {x['say'][:120]}")
    pj = h._code_projekte()
    pj["demo"]["repo"] = "Kirakodo/demo"
    h._code_save_projekte(pj)
    alt_sec, alt_pr = h._secrets_load, h.code_pr
    prs = []

    async def pr_attrappe(n, titel, text="", auto_merge=False):
        prs.append((titel, auto_merge))
        return {"ok": True, "url": "https://github.com/Kirakodo/demo/pull/7", "nummer": 7, "branch": "main"}
    h._secrets_load = lambda: {**alt_sec(), "github_token": "x"}
    h.code_pr = pr_attrappe
    DREH[:] = [W("schreiben", pfad="hin.py", inhalt="x = 'fertig'\n"), W("fertig", zusammenfassung="Spiel steht")]
    x = await h.phase2_intent("dann soll sie auf Lokale KIS ausweichen!", "t")
    check(x and x.get("handled") and "RPG Spiel" in x["say"] and "kostenlos" in x["say"], f"„Auf lokale KIs ausweichen“ baut sofort weiter: {x and x.get('say')}")
    a = await fertig(a["id"])
    check(a["status"] == "fertig" and a["nur_lokal"] and not bezahlt and prs == [("RPG Spiel", False)] and "pull/7" in h._code_auftrag_text(a),
          f"Fertig gebaut, Pull Request offen, kein Geld: {a['status']} {prs} {a.get('pr_fehler')}")
    # „Bau das … weiter“ findet den Auftrag am Namen
    a = {**a, "id": "cweiter", "name": "Drachenhöhle", "ziel": "Drachenhöhle bauen", "status": "grenze", "pr": None, "ende": time.time()}
    h._code_auftrag_save(a)
    DREH[:] = [W("fertig", zusammenfassung="ok")]
    x = await h.phase2_intent("Bau die Drachenhöhle weiter", "t")
    check(x and "Drachenhöhle" in x["say"] and (await fertig("cweiter"))["status"] == "fertig", "„Bau die Drachenhöhle weiter“")
    # Bezahl-KI erlaubt: nur bis zur Grenze, danach baut das lokale Modell kostenlos fertig
    ARCH.append(ein_paket)
    DREH[:] = ["blabla"] * 3
    r = await h.code_auftrag_start_async("Schreib eine Schatzkarte in karte.py", "demo")
    a = await fertig(r["id"])
    BEZ[:] = [json.dumps(W("schreiben", pfad="karte.py", inhalt=f"k = {i}\n")) for i in range(100)]
    DREH[:] = [W("schreiben", pfad="karte.py", inhalt="k = 'lokal'\n"), W("fertig", zusammenfassung="Karte da")]
    await h.phase2_intent("ja, nimm die Bezahl-KI", "t")
    a = await fertig(r["id"])
    check(a["status"] == "fertig" and len(bezahlt) == 10 and a["nur_lokal"] and "'lokal'" in (p / "karte.py").read_text(),
          f"Grenze der Bezahl-KI erreicht: lokal weiter statt Abbruch ({a['status']}, {len(bezahlt)} bezahlt)")
    bezahlt.clear()
    BEZ[:] = []
    # nur lokal + Modell weg: ehrlicher Fehler, keine neue Geld-Frage
    modus["aus"] = True
    h._code_auftrag_save({**a, "status": "grenze", "pr": None, "team": None})
    h.code_auftrag_fortsetzen(a["id"], "", lokal=True)
    a = await fertig(a["id"])
    check(a["status"] == "fehler" and "bau lokal weiter" in a["fehler"] and not bezahlt, f"Lokales Modell weg: Fehler genannt, kein Geld ({a.get('fehler')})")
    modus["aus"] = False
    # Umstellen, während der Auftrag läuft
    j = {"id": "cx", "bezahl_ok": True}
    h._code_runs["cx"] = {"nur_lokal": True}
    check(h._lw_nur_lokal(j) and "bezahl_ok" not in j, "Umstellen wirkt auch mitten in der Arbeit")
    h._code_runs.pop("cx")
    # Was nicht gemeint ist, bleibt bei den anderen Befehlen
    for satz in ("Welche lokalen Modelle hast du?", "Nimm für den Chat ein lokales Modell", "Stell die Bilderkennung auf lokale KI um", "Nutz nicht die lokale KI",
                 "Nimm ab jetzt immer lokale Modelle", "Lade ein neues lokales Modell herunter"):
        check(not h._lw_will_lokal(satz), f"Nicht gemeint: {satz}")
    for satz in ("Wie ist der Status der Waschmaschine?", "Wie ist der Stand bei Hertha?"):
        check(h._lw_treffer(satz) is None, f"Kein Programmier-Auftrag: {satz}")
    # einmal nach dem Update, und nach jedem Neustart
    h._code_auftrag_save({"id": "calt", "projekt": "demo", "ziel": "Ein RPG Abenteuer", "name": "", "status": "grenze", "start": time.time(), "ende": time.time() - 86400,
                          "schritte": [], "plan": [], "modus": "direkt"})
    h._code_auftrag_save({"id": "cneu", "projekt": "demo", "ziel": "Etwas anderes", "name": "", "status": "grenze", "start": time.time(), "ende": time.time(),
                          "schritte": [], "plan": [], "modus": "direkt"})
    ARCH.append(ein_paket)
    DREH[:] = [W("fertig", zusammenfassung="ok")]
    x = h._lw_einmal()
    check(x and x["id"] == "calt" and h._lw_einmal() is None and (await fertig("calt"))["status"] == "fertig", "Nach dem Update baut Jarvis das liegengebliebene Spiel einmal von selbst weiter")
    for i in range(5):  # fünf Neustarts, dazwischen Fortschritt: läuft jedes Mal weiter
        y = h._code_auftrag_get("cneu")
        y["status"] = "laeuft"
        y["schritte"].append({"t": time.time(), "w": "schreiben", "kurz": "x", "ok": True})
        h._code_auftrag_save(y)
        h.asyncio.create_task = lambda co, **k: co.close()
        await h._code_start()
        h.asyncio.create_task = orig
    check(h._code_auftrag_get("cneu")["neustarts"] == 1, "Neustarts zählen nur, wenn es dazwischen nicht voranging")
    y = h._code_auftrag_get("cneu")
    y["status"] = "gestoppt"
    h._code_auftrag_save(y)
    h._secrets_load, h.code_pr = alt_sec, alt_pr
    pj = h._code_projekte()
    pj["demo"]["repo"] = ""
    h._code_save_projekte(pj)
    h.code_cfg_set(max_schritte=30)

    # ---- Ruflo: Sperrliste, nur Text beim Umformen, Selbstheilung, Ausfall ----
    for w in ("terminal_execute", "agent_execute", "github_repo_analyze", "browser_open", "memory_store"):
        try:
            await h.ruflo(w, {})
            check(False, f"{w} muss gesperrt sein")
        except RuntimeError as e:
            check("nicht freigegeben" in str(e), f"Gesperrt: {w}")
    await h.ruflo("hooks_codemod", {"intent": "var-to-const", "code": "var x", "file": "/etc/passwd", "glob": "**"})
    check(set(log()[-1][1]) == {"intent", "code"}, "Umformen bekommt nur Text, nie Dateipfade")
    (h.RF_DATA / "arbeit" / "kaputt").write_text("x")
    d = await h.ruflo("system_status")
    check(d.get("success") and list(h.DATA_DIR.glob("ruflo-alt-*")), "Selbstheilung: beschädigter Stand kommt zur Seite, Ruflo startet neu")
    await h.RUFLO.stop()
    alt = os.environ["JARVIS_RUFLO_CMD"]
    os.environ["JARVIS_RUFLO_CMD"] = json.dumps([sys.executable, "-c", "raise SystemExit(3)"])
    DREH[:] = [W("fertig", zusammenfassung="geht auch so")]
    ARCH.append("kein json")
    a = await fertig((await h.code_auftrag_start_async("Etwas ohne Ruflo erledigen", "demo"))["id"])
    check(a["status"] == "fertig", "Ohne Ruflo läuft der Auftrag trotzdem")
    os.environ["JARVIS_RUFLO_CMD"] = alt

    # ---- Programmier-Test ----
    t = await h._cmt_alle()
    x = h._kv_get("code_modell_test", {})["qwen3-coder:30b"]
    check(x["punkte"] == 3 and x["von"] == 4 and x["tps"] == 10.0 and [e["ok"] for e in x["aufgaben"]] == [True, True, False, True], f"Programmier-Test rechnet nach und lehnt gefährlichen Code ab: {t}")
    check(x["schritt_s"] == 45 and "9 Minuten" in t, "Tempo ergibt eine ehrliche Zeitschätzung")
    check(not h._cmt_harmlos("().__class__") and not h._cmt_harmlos("open('x')") and h._cmt_harmlos("import re\nx = re.sub('a','b','c')"), "Test-Code: nur reine Rechen-Funktionen")
    h._kv_set("code_modell_test", {"qwen3-coder:30b": {**x, "punkte": 1}, "qwen3.5:4b": {**x, "punkte": 4}})
    check(h.code_modell() == "qwen3.5:4b", "Gemessenes Können schlägt den Namen")
    r = await h.code_team_aktion({"aktion": "einstellen", "modell": "qwen3-coder:30b"})
    check(h.code_modell() == "qwen3-coder:30b" and r["ok"], "Modell fest wählbar")
    r = await h.code_team_aktion({"aktion": "einstellen", "modell": "gibtsnicht:1b"})
    check("nicht geladen" in r.get("fehler", ""), "Nicht geladenes Modell wird abgelehnt")
    await h.code_team_aktion({"aktion": "einstellen", "modell": "auto"})

    # ---- Sprache + Werkzeug-Rückfragen ----
    for satz in ("Womit programmierst du?", "Ruflo Status", "Was macht das KI-Team gerade?", "Welches Modell programmiert gerade"):
        x = await h.phase2_intent(satz, "t")
        check(x and x.get("handled") and "Programmiert wird" in x["say"], f"Sprache: {satz}")
    x = await h.phase2_intent("Programmier nur noch kostenlos", "t")
    check(h.code_cfg()["bezahl"] == "nie", f"Sprache: nur kostenlos ({x.get('say')})")
    x = await h.phase2_intent("Programmiere sparsam", "t")
    check(h.code_cfg()["bezahl"] == "fragen", "Sprache: sparsam")
    ARCH.append("kein json")
    DREH[:] = [W("fertig", zusammenfassung="ok")]
    x = await h.phase2_intent("Starte das KI-Team für eine kleine Aufräum-Aktion im Rechner", "t")
    check("KI-Team arbeitet" in x["say"], "Sprache: Team starten")
    await fertig(h._code_auftraege()[-1]["id"])
    lw = h.TOOLS["code_team"]["lesen_wenn"]
    check(lw({"aktion": "status"}) and lw({"aktion": "start", "ziel": "x"}) and not lw({"aktion": "einstellen", "bezahl": "erlaubt"})
          and not lw({"aktion": "einstellen", "gratis_online": "an"}) and not lw({"aktion": "bezahl", "antwort": "ja"}) and lw({"aktion": "bezahl", "antwort": "nein"}),
          "Rückfrage nur, wenn es Geld kosten oder Code ins Internet gehen kann")

    # ---- Fenster + Installation ----
    s = await h.j_code_stand("demo")
    json.dumps(s["team"])
    check(s["team"]["ruflo"]["bereit"] and s["team"]["modelle"] and s["team"]["zahl"]["lokal"] > 10, "Fenster bekommt Modell, Test, Zähler und Ruflo-Stand")
    check(all(x in h._CODE_HTML for x in ('id="c-bez"', 'id="c-team"', 'id="b-cmt"', "teamHtml(a)", "data-bez")), "Fenster: Einstellungen, Team-Fortschritt, Ja/Nein-Knöpfe")
    inst = (ROOT / "server" / "install.sh").read_text("utf-8")
    skript = (ROOT / "server" / "ruflo_install.sh").read_text("utf-8")
    check("[12/12] Ruflo" in inst and "/11]" not in inst and "NPM=(npm --ignore-scripts " in skript and '"${NPM[@]}" ci' in skript
          and not re.search(r"(?<![\w(/.-])npm (?:ci|install|view|run)\b", skript), "Installation: fester Schritt, ohne Paket-Skripte")
    paket = json.loads((ROOT / "server" / "ruflo" / "package.json").read_text("utf-8"))
    sperre = json.loads((ROOT / "server" / "ruflo" / "package-lock.json").read_text("utf-8"))
    v = paket["dependencies"]["@claude-flow/cli"]
    check(re.fullmatch(r"\d+\.\d+\.\d+", v) and sperre["packages"]["node_modules/@claude-flow/cli"]["version"] == v
          and all(x.get("integrity") or x.get("link") or not str(x.get("resolved", "")).startswith("http") for x in sperre["packages"].values()), "Ruflo: feste Version mit Prüfsummen")
    await h.RUFLO.stop()

    # ---- echtes Ruflo (nur wenn vorhanden) ----
    if echt:
        os.environ["JARVIS_RUFLO_CMD"] = json.dumps([shutil.which("node"), str(Path(echt) / "node_modules/@claude-flow/cli/bin/mcp-server.js")])
        shutil.move(str(h.RF_DATA), str(tmp / "rf-attrappe"))
        t0 = time.time()
        tm = {"pakete": [{"titel": "Fix typo", "en": "fix typo in readme"}, {"titel": "Login", "en": "redesign distributed login security architecture"}]}
        await h._team_ruflo_start(tm)
        check(len(tm["ruflo"]["agenten"]) == 4 and all(x["_aufgabe"] and x["_klasse"] for x in tm["pakete"]) and tm["pakete"][0]["stufe"] == "leicht" and tm["pakete"][1]["stufe"] != "leicht", f"ECHT: Team angelegt: {tm['ruflo']['swarm']} {[x['stufe'] for x in tm['pakete']]}")
        for x in tm["pakete"]:
            await h._team_ruflo_paket_ende(x, True)
        tl = await h.ruflo("task_list", {})
        check(sum(x.get("status") == "completed" for x in tl["tasks"]) == 2, "ECHT: Aufgaben als fertig geführt")
        rk = await h._team_risiko("+++ b/auth.js\n" + "+x\n" * 120 + "+++ b/README.md\n+a\n")
        check([x["risiko"] for x in rk] == ["hoch", "niedrig"], f"ECHT: Risiko je Datei {rk}")
        (p / "alt.js").write_text("var a = 1;\nvar b = 2; b++;\n")
        check("2 Stellen" in await h.code_umformen("demo", "alt.js", "var-to-const") and "let b" in (p / "alt.js").read_text(), "ECHT: Umformen ohne KI")
        for w in h._RF_ERLAUBT:
            check(any(x["name"] == w for x in h.RUFLO.tools), f"ECHT: {w} vorhanden") if not any(x["name"] == w for x in h.RUFLO.tools) else None
        print(f"     echtes Ruflo: {time.time() - t0:.1f} s")
        await h.RUFLO.stop()


asyncio.run(main())
srv.shutdown()
os.chdir(ROOT)
shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{len(fehler)} Fehler" if fehler else "\nAlles in Ordnung")
sys.exit(1 if fehler else 0)
