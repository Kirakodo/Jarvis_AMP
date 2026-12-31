"""Programmier-KI Teil 3: Code-Index (Symbole, Importe, PageRank), Systemkarte, passende Dateien, Repo-Fragen mit Quellen,
Ehrlichkeits-Prüfungen (Tests vorher/nachher, kein Test-Abschwächen, Syntax/erfundene Importe, offen/unsicher), Entscheidungen,
veraltete Notizen, Lernen aus Korrekturen, Secrets, Paket-Prüfung, Risiko je Befehl, neue Prüf-Arten, Vervollständigung,
App beobachten, Abhängigkeiten, Wissens-Datenbank, Repos verwalten (GitHub, Branches, Issues, Archiv), neue Oberfläche, MCP.

Mit Attrappen-KI, Attrappen-GitHub/PyPI (httpx MockTransport) und einem echten kleinen Git-Projekt.
Aufruf: python tests/programmieren3_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-code3-"))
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


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


PY = sys.executable
DREH: list = []
AGENT_MSGS: list = []
SONST: list = []


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    sysm = messages[0]["content"]
    if "Arbeitsverlauf" in sysm:
        return {"text": "Zusammenfassung.", "source": "test"}
    if "Programmier-Agent" in sysm:
        AGENT_MSGS.append([dict(m) for m in messages])
        d = DREH.pop(0) if DREH else {"werkzeug": "fertig", "args": {"zusammenfassung": "fertig"}}
        return {"text": json.dumps(d), "source": "test"}
    SONST.append(messages)
    if "Code-Vervollständigung" in sysm:
        return {"text": "```python\n    return x * 2\n```", "source": "test"}
    if "Fragen zu einem Software-Projekt" in sysm:
        return {"text": "helper verdoppelt den Wert (pkg/b.py:1). Sicherheit: hoch", "source": "test"}
    if "Betriebsdaten" in sysm:
        return {"text": "Hauptproblem: HTTP 500 durch ZeroDivisionError in pkg/b.py.", "source": "test"}
    return {"text": "Antwort der Attrappe.", "source": "test"}


h.ai_chat = fake_ai
pushes = []
h.push_app = lambda text, **kw: pushes.append((text, kw)) or (True, "")
OWNER = h.REPO.split("/")[0]


def mock(req: httpx.Request) -> httpx.Response:
    u, host = req.url.path, req.url.host
    if host == "pypi.org":
        if u == "/pypi/requests/json":
            return httpx.Response(200, json={"info": {"version": "2.32.3"}, "releases": {"2.0.0": [{"upload_time": "2013-09-24T00:00:00"}], "2.31.0": [{"upload_time": "2023-05-22T00:00:00"}],
                                                                                         "2.32.3": [{"upload_time": "2024-05-29T00:00:00"}]}})
        return httpx.Response(404, json={})
    if host == "registry.npmjs.org":
        return httpx.Response(404, json={})
    if host == "app.test":
        return httpx.Response(500, text="Internal Server Error")
    if u == "/user/repos":
        return httpx.Response(200, json=[{"full_name": f"{OWNER}/Rechner", "private": True, "description": "Test", "language": "Python",
                                          "default_branch": "main", "pushed_at": "2026-12-20T10:00:00Z", "html_url": "https://github.com/x/Rechner"},
                                         {"full_name": f"{OWNER}/Anderes", "private": False, "description": "", "language": "PHP",
                                          "default_branch": "main", "pushed_at": "2026-12-01T10:00:00Z", "html_url": "https://github.com/x/Anderes"}])
    if u.endswith("/issues/3"):
        return httpx.Response(200, json={"number": 3, "title": "helper rechnet falsch", "body": "Bei 0 kommt Mist.", "html_url": "u", "state": "open"})
    if u.endswith("/issues"):
        return httpx.Response(200, json=[{"number": 3, "title": "helper rechnet falsch", "user": {"login": "sven"}, "html_url": "u", "labels": [{"name": "bug"}]},
                                         {"number": 4, "title": "PR", "pull_request": {}, "html_url": "u"}])
    return httpx.Response(404, json={})


_Real = httpx.AsyncClient


class MockClient(_Real):
    def __init__(self, *a, **kw):
        kw["transport"] = httpx.MockTransport(mock)
        super().__init__(*a, **kw)


async def warte(aid, t=60.0):
    for _ in range(int(t * 10)):
        await asyncio.sleep(0.1)
        x = h._code_auftrag_get(aid)
        if x and x["status"] != "laeuft" and aid not in h._code_runs:
            return x
    return h._code_auftrag_get(aid)


def gesehen(text: str) -> bool:
    return any(text in str(m["content"]) for msgs in AGENT_MSGS for m in msgs)


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._p3_init()
    h._thoughts_init()
    h._agk_init()
    h.CODE_DIR = tmp / "code"
    h.code_cfg_set(ki="auto")  # hier geht es um die KI-Reihenfolge; sparsam prüft ruflo_test.py
    h.code_cfg_set(pruefen=False)
    h.httpx.AsyncClient = MockClient
    h._secrets_load = lambda: {"github_token": "attrappe"}

    await h.code_projekt_neu("rechner")
    root = Path(h._code_projekte()["rechner"]["pfad"])
    (root / "pkg").mkdir()
    (root / "pkg" / "__init__.py").write_text("", "utf-8")
    (root / "pkg" / "b.py").write_text("def helper(x):\n    return x * 2\n\n\nGRENZE = 10\n", "utf-8")
    (root / "pkg" / "a.py").write_text("from pkg.b import helper, GRENZE\n\n\ndef rechne(x):\n    return helper(x) + GRENZE\n", "utf-8")
    (root / "main.py").write_text("from pkg.a import rechne\n\nprint(rechne(1))\n", "utf-8")
    (root / "web").mkdir()
    (root / "web" / "util.js").write_text("export function formatiere(x) { return String(x); }\n", "utf-8")
    (root / "web" / "app.js").write_text("import { formatiere } from './util.js';\nconsole.log(formatiere(1));\n", "utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "b_test.py").write_text("import sys\nsys.path.insert(0, '.')\nfrom pkg.b import helper\nassert helper(2) == 4, 'falsch'\nprint('ok')\n", "utf-8")
    (root / "requirements.txt").write_text("requests==2.0.0\n", "utf-8")
    (root / "app.log").write_text("INFO start\nERROR ZeroDivisionError in helper\nINFO ok\n", "utf-8")
    for args in (("add", "-A"), ("commit", "-q", "-m", "start")):
        await h._code_git(root, *args)
    await h.TOOLS["code_projekt"]["fn"]({"aktion": "kontext"}, {"dev": "t"})

    # ---- Index, Symbole, Abhängigkeiten, PageRank, Karte ----
    idx = h._code_index(root, neu=True)
    check({"pkg/a.py", "pkg/b.py", "main.py", "web/app.js"} <= set(idx["dateien"]), "Index enthält Python + JS")
    check(["helper", 1, "funktion"] in idx["dateien"]["pkg/b.py"]["defs"] and "GRENZE" in idx["dateien"]["pkg/b.py"]["namen"], "Python-Definitionen (ast)")
    check(any(d[0] == "formatiere" for d in idx["dateien"]["web/util.js"]["defs"]), "JS-Definitionen")
    fwd, rev = h._code_graph(idx)
    check("pkg/b.py" in fwd.get("pkg/a.py", set()) and "web/util.js" in fwd.get("web/app.js", set()) and "pkg/a.py" in fwd.get("main.py", set()),
          "Import-Graph (Python absolut + JS relativ)")
    pr = h._code_pagerank(idx)
    check(pr["pkg/b.py"] > pr["main.py"], "PageRank: viel benutzte Datei wichtiger")
    s = h.code_symbol("", "helper")
    check("pkg/b.py:1" in s and "pkg/a.py" in s, "Symbol: Definition + Vorkommen")
    check("nicht erfinden" in h.code_symbol("", "gibtsnicht").lower(), "Symbol, das es nicht gibt: ehrlich")
    nz = h.code_nutzer("", "pkg/b.py")
    check("pkg/a.py" in nz.split("Wird benutzt von")[1], "Wer benutzt eine Datei")
    k = h.code_karte("")
    check("Systemkarte" in k and "Zentrale Module" in k and "pkg/b.py" in k, "Systemkarte mit zentralen Modulen")
    check(h._q("SELECT id FROM facts WHERE ref='code:karte:rechner'", one=True), "Karte im Gehirn")
    rel = h._code_relevant("", "helper soll negative Zahlen abfangen", 5)
    check(rel and rel[0][0] == "pkg/b.py", f"Passende Dateien zur Aufgabe: {rel[:3]}")
    check("requests==2.0.0" in h._code_versionen(root), "Bibliotheksversionen erkannt")

    # ---- Repo-Frage mit Quellen ----
    r = await h.code_frage("", "Was macht helper?")
    check("pkg/b.py" in r["text"] and any(q.startswith("pkg/b.py") for q in r["quellen"]), "Frage ans Repo mit Quellen")
    check(any("pkg/b.py" in m["content"] for msgs in SONST for m in msgs), "Code-Stellen gehen an die KI")

    # ---- Prüfungen ----
    (root / "pkg" / "kaputt.py").write_text("def x(:\n", "utf-8")
    check("Syntaxfehler" in await h._code_syntax("", "pkg/kaputt.py"), "Syntax-Prüfung Python")
    (root / "pkg" / "kaputt.py").write_text("from pkg.b import erfunden\n", "utf-8")
    check("erfunden" in await h._code_syntax("", "pkg/kaputt.py"), "Erfundener Import-Name erkannt")
    (root / "pkg" / "kaputt.py").unlink()
    js = root / "doppelt.js"
    js.write_text("const knopf = document.getElementById('a');\nlet punkte = 0;\nfunction los() {\n    const knopf = 1;\n    return knopf;\n}\nconst knopf = document.getElementById('a');\nconst punkte = 5;\n", "utf-8")
    s = h._code_js_aufraeumen(root, "doppelt.js")
    t = js.read_text("utf-8")
    check("knopf" in s and t.count("const knopf = document") == 1 and "    const knopf = 1;" in t and "const punkte = 5;" in t, f"Eine wortgleiche zweite Zeile fällt weg, der Rest bleibt: {t}")
    if h.shutil.which("node"):
        s = await h._code_syntax("", "doppelt.js")
        check("punkte steht schon in Zeile 2 und noch einmal in Zeile 7" in s, f"Doppelte Namen werden mit Zeilen genannt: {s}")
    js.write_text("const a = 1;\nconst b = `x\nconst a = 1;\n`;\n", "utf-8")
    check(not h._code_js_aufraeumen(root, "doppelt.js"), "In mehrzeiligen Texten wird nichts entfernt")
    js.unlink()
    diff = ("diff --git a/tests/x_test.py b/tests/x_test.py\n--- a/tests/x_test.py\n+++ b/tests/x_test.py\n@@ -1,2 +1,2 @@\n"
            "-    assert f(1) == 2\n+    pass\n+@pytest.mark.skip\ndiff --git a/conftest.py b/conftest.py\n--- a/conftest.py\n+++ b/conftest.py\n"
            "+def pytest_collection_modifyitems(items):\n")
    w = h.code_test_warnungen(diff)
    check(any("gelöscht" in x for x in w) and any("übersprungen" in x for x in w) and any("conftest.py" in x for x in w), f"Test-Abschwächung erkannt: {w}")
    sec = h.code_secrets_im_diff("+++ b/x.py\n+TOKEN = 'ghp_" + "a1B2c3D4e5" * 4 + "'\n")
    check(sec and "ghp_" in sec[0] and "a1B2c3D4e5a1B2" not in sec[0], f"Geheimnis erkannt und gekürzt: {sec}")
    check(h._code_risiko("rm -rf build")[0] == "hoch" and h._code_risiko("pip install x")[0] == "mittel" and h._code_risiko("pytest -q")[0] == "niedrig",
          "Risiko je Befehl")
    check("Risiko hoch" in h.TOOLS["code_befehl"]["ask"]({"befehl": "kubectl apply -f x.yml"}), "Rückfrage nennt Risiko")
    check(h._code_install_pakete("pip install reqeusts==1.0 -U") == ("pip", ["reqeusts"]) and h._code_install_pakete("npm i left-pad@1.0")[1] == ["left-pad"],
          "Installationsbefehl erkannt")
    p1 = await h.code_paket_pruefen("pip", "reqeusts")
    check(not p1["ok"] and any("requests" in x for x in p1["warnungen"]) and any("nicht" in x for x in p1["warnungen"]), f"Paket-Prüfung: {p1['warnungen']}")
    p2 = await h.code_paket_pruefen("pip", "requests")
    check(p2["ok"], f"Echtes Paket ok: {p2['warnungen']}")
    try:
        await h.code_befehl("", "pip install reqeusts")
        check(False, "Verdächtiges Paket nicht installiert")
    except RuntimeError as exc:
        check("Paket-Prüfung" in str(exc), "Verdächtiges Paket nicht installiert")
    check((await h._code_do("rechner", "befehl", {"befehl": "rm -rf pkg"}, agent=True)).startswith("Nicht erlaubt im Auftrag: Risiko hoch"),
          "Agent: riskanter Befehl gesperrt")
    for a_, e_ in (("tests", "tests"), ("schreib docstrings", "doku"), ("übersetze nach Rust", "uebersetzen"), ("Architektur", "architektur"),
                   ("race condition", "nebenlaeufig"), ("finde sicherheitslücken", "sicherheit")):
        check(h._code_art(a_) == e_, f"Prüf-Art {a_} -> {e_}")
    SONST.clear()
    await h.code_pruefen("", "architektur", "pkg/a.py")
    check(any("Systemkarte" in m["content"] for msgs in SONST for m in msgs), "Architektur-Prüfung bekommt Systemkarte")
    t = await h.code_vervollstaendigen("", "pkg/c.py", "def doppelt(x):\n", "")
    check(t == "    return x * 2", f"Vervollständigung ohne Codeblock: {t!r}")
    b = await h.code_beobachten("", "http://app.test/", "app.log")
    check("HTTP 500" in b["text"] and b["log_fehler"] == 1 and "ZeroDivisionError" in b["text"], "App beobachten (URL + Log)")
    ab = await h.code_abhaengigkeiten("")
    check(ab["veraltet"] and ab["veraltet"][0]["paket"] == "requests" and ab["veraltet"][0]["neu"] == "2.32.3", f"Veraltete Abhängigkeit: {ab}")

    # ---- Agent: Ausgangslage, kaputt gemacht -> zurückgewiesen, Syntaxfehler, Entscheidung, offen/unsicher ----
    p = h._code_projekte()
    p["rechner"]["kontext"]["tests"] = [f"{PY} -I tests/b_test.py"]
    h._code_save_projekte(p)
    h.code_merken("rechner", "helper liefert immer das Doppelte", ["pkg/b.py"])
    DREH[:] = [
        {"werkzeug": "plan", "args": {"schritte": ["verstehen", "ändern", "testen"]}},
        {"werkzeug": "karte", "args": {}},
        {"werkzeug": "symbol", "args": {"name": "helper"}},
        {"werkzeug": "entscheidung", "args": {"text": "helper bleibt rein funktional"}},
        {"werkzeug": "aendern", "args": {"pfad": "pkg/b.py", "alt": "return x * 2", "neu": "return x * 3"}},
        {"werkzeug": "fertig", "args": {"zusammenfassung": "fertig"}},
        {"werkzeug": "aendern", "args": {"pfad": "pkg/b.py", "alt": "return x * 3", "neu": "return x * 2"}},
        {"werkzeug": "aendern", "args": {"pfad": "pkg/b.py", "alt": "def helper(x):", "neu": "def helper(x)"}},
        {"werkzeug": "aendern", "args": {"pfad": "pkg/b.py", "alt": "def helper(x)\n", "neu": "# verdoppelt\ndef helper(x):\n"}},
        {"werkzeug": "schnipsel", "args": {"titel": "helper.py", "code": "def helper(x):\n    return x * 2", "sprache": "Python"}},
        {"werkzeug": "fertig", "args": {"zusammenfassung": "Kommentar ergänzt.", "offen": ["Negative Zahlen noch nicht behandelt"],
                                        "unsicher": [{"pfad": "pkg/b.py", "grund": "Grenzfälle ungetestet"}], "absicht": "kleinste Änderung"}},
    ]
    r = await h.code_auftrag_start_async("Ergänze einen Kommentar an helper", "rechner")
    a = await warte(r["id"])
    check(a["status"] == "fertig", f"Auftrag fertig ({a['status']} {a.get('fehler', '')})")
    check(a.get("basis", {}).get("ok") is True and a.get("tests", {}).get("ok") is True, "Tests vorher und nachher grün")
    check(gesehen("liefen VOR deinen Änderungen"), "Kaputt gemacht -> nicht als fertig akzeptiert")
    check(gesehen("PRÜFUNG: Syntaxfehler"), "Syntaxfehler sofort gemeldet")
    check(any(not s_["ok"] and s_["w"] == "aendern" for s_ in a["schritte"]), "Schritt mit Syntaxfehler als nicht ok markiert")
    check(gesehen("Wahrscheinlich relevante Dateien") and gesehen("pkg/b.py (definiert helper"), "Passende Dateien automatisch im Auftrag")
    check(gesehen("Bibliotheksversionen") and gesehen("requests==2.0.0"), "Versionen im Prompt")
    check(gesehen("evtl. veraltet") is False, "Notiz noch aktuell (beim Start)")
    check(a.get("entscheidungen") == ["helper bleibt rein funktional"], "Entscheidung festgehalten")
    check(a.get("offen") == ["Negative Zahlen noch nicht behandelt"] and a["unsicher"][0]["pfad"] == "pkg/b.py" and a.get("absicht"), "offen/unsicher/Absicht")
    txt = h._code_auftrag_text(a)
    check("Nicht erledigt" in txt and "Unsicher bei" in txt, "Ergebnis nennt Offenes ehrlich")
    md = h.code_auftrag_export(a["id"])
    check("## Nicht erledigt" in md and "## Entscheidungen" in md and "## Tests vorher" in md, "Export mit Belegen")
    bel = h._code_pr_belege("rechner", (await h.code_diff("rechner"))["diff"])
    check("vorher: ✅" in bel and "nachher: ✅" in bel and "Bitte genau prüfen" in bel, "PR-Belege für schnelleres Prüfen")
    check("evtl. veraltet" in h._code_kontext_prompt("rechner", h._code_projekte()["rechner"]), "Notiz nach Dateiänderung als veraltet markiert")
    ws = h.code_wissen_suchen("", "auftrag", "rechner", mit_gehirn=False)
    check(ws and "```diff" in h.code_wissen_get(ws[0]["id"])["inhalt"], "Auftrag mit Diff in der Wissens-Datenbank")
    check(h.code_wissen_suchen("funktional", "entscheidung", mit_gehirn=False), "Entscheidung in der Wissens-Datenbank")
    check(h.code_wissen_suchen("helper", "schnipsel", mit_gehirn=False), "Schnipsel vom Agenten gespeichert")
    await h._code_git(root, "add", "-A")
    await h._code_git(root, "commit", "-q", "-m", "kommentar")

    # ---- Agent: Test abgeschwächt -> zweimal zurückgewiesen, dann Warnung; Rewind lernt ----
    AGENT_MSGS.clear()
    DREH[:] = [{"werkzeug": "aendern", "args": {"pfad": "tests/b_test.py", "alt": "assert helper(2) == 4, 'falsch'", "neu": "print('egal')"}},
               {"werkzeug": "fertig", "args": {"zusammenfassung": "grün"}}, {"werkzeug": "fertig", "args": {"zusammenfassung": "grün"}},
               {"werkzeug": "fertig", "args": {"zusammenfassung": "grün"}}]
    r = await h.code_auftrag_start_async("Mach die Tests grün", "rechner")
    a = await warte(r["id"])
    check(gesehen("abgeschwächt"), "Test-Abschwächung dem Agenten vorgehalten")
    check(any("Test abgeschwächt" in x for x in a.get("warnungen") or []), f"Warnung bleibt im Ergebnis: {a.get('warnungen')}")
    n_ = next(i + 1 for i, x in enumerate(a["schritte"]) if x["w"] == "aendern")
    h.code_rewind(a["id"], n_)
    check("assert helper(2) == 4" in (root / "tests" / "b_test.py").read_text("utf-8"), "Rewind stellt Test wieder her")
    check(any("zurückgedreht" in e["text"] for e in h.agk_erfahrungen("Mach die Tests grün", n=10)) or
          h._q("SELECT id FROM code_wissen WHERE art='erfahrung' AND inhalt LIKE '%zurückgedreht%'", one=True), "Aus der Korrektur gelernt")
    h.code_auftrag_fortsetzen(a["id"], "Tests nie abschwächen!")
    await warte(a["id"])
    check(h._q("SELECT id FROM code_wissen WHERE art='erfahrung' AND inhalt LIKE '%nie abschwächen%'", one=True), "Korrektur-Text gelernt")

    # ---- Wissens-Datenbank ----
    wid = h.code_wissen_add("schnipsel", "debounce.js", "function debounce(f, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => f(...a), ms); }; }",
                            tags="ui timer")
    x = h.code_wissen_get(wid)
    check(x["sprache"] == "JavaScript" and x["aufrufe"] == 0, "Schnipsel gespeichert, Sprache erkannt")
    check(h.code_wissen_suchen("debounce timer", mit_gehirn=False)[0]["id"] == wid, "Suche über Titel/Inhalt/Stichwörter")
    h.code_wissen_aendern(wid, inhalt="function debounce() {}")
    check(h._q("SELECT id FROM code_wissen WHERE status='verlauf' AND titel='debounce.js'", one=True), "Ändern behält alte Fassung")
    h.code_wissen_aendern(wid, status="archiv")
    check(not h.code_wissen_suchen("debounce", mit_gehirn=False) and h.code_wissen_suchen("debounce", status="archiv", mit_gehirn=False), "Archiv statt Löschen")
    st = h.code_wissen_stats()
    check(st["arten"].get("karte") and st["arten"].get("notiz") and "rechner" in st["projekte"], f"Statistik: {st['arten']}")
    check(any(x["art"] == "gehirn" for x in h.code_wissen_suchen("Systemkarte")), "Auch Gehirn-Einträge (Programmieren) sichtbar")

    # ---- Repos verwalten ----
    p = h._code_projekte()
    p["rechner"]["repo"] = f"{OWNER}/Rechner"
    h._code_save_projekte(p)
    rr = await h.code_github_repos()
    check(len(rr["repos"]) == 2 and next(x for x in rr["repos"] if x["repo"].endswith("/Rechner"))["projekt"] == "rechner", "GitHub-Repos mit Verbunden-Status")
    gi = await h.code_git_info("")
    check(gi["git"] and gi["commits"] and gi["commits"][0]["text"] and gi["branch"], "Git-Stand (Branch, Commits)")
    m = await h.code_branch("", "neu", "feature/test")
    check("feature/test" in m and (await h.code_git_info(""))["branch"] == "feature/test", "Branch angelegt")
    (root / "neu.txt").write_text("x", "utf-8")
    try:
        await h.code_branch("", "wechseln", gi["branch"])
        check(False, "Branch-Wechsel mit offenen Änderungen verweigert")
    except RuntimeError:
        check(True, "Branch-Wechsel mit offenen Änderungen verweigert")
    (root / "neu.txt").unlink()
    await h.code_branch("", "wechseln", gi["branch"])
    il = await h.code_github_liste("", "issues")
    check([x["nummer"] for x in il["liste"]] == [3] and il["liste"][0]["labels"] == ["bug"], "Issues (ohne PRs)")
    DREH[:] = [{"werkzeug": "fertig", "args": {"zusammenfassung": "Issue erledigt."}}]
    r = await h.TOOLS["code_repos"]["fn"]({"aktion": "issue_bearbeiten", "nummer": 3}, {"dev": "t"})
    x = h._code_auftrag_get()
    check(r.get("ok") and "Issue #3" in x["ziel"] and "Bei 0 kommt Mist" in x["ziel"], "Issue als Programmier-Auftrag")
    await warte(x["id"])
    await h.code_projekt_neu("zweites")
    h._kv_set("code_aktiv", "zweites")
    h.code_projekt_archiv("zweites", True)
    check(h._code_projekte()["zweites"]["archiviert"] and h._code_aktiv_name() == "rechner" and (h.CODE_DIR / "zweites").exists(),
          "Archivieren blendet aus, Ordner bleibt")
    h.code_projekt_archiv("zweites", False)
    check(not h._code_projekte()["zweites"]["archiviert"], "Archiviertes Projekt zurückgeholt")
    h._kv_set("code_aktiv", "rechner")

    # ---- Werkzeuge, HTTP, Oberfläche, MCP ----
    r = await h.TOOLS["code_verstehen"]["fn"]({"aktion": "nutzer", "pfad": "pkg/b.py"}, {"dev": "t"})
    check(r.get("ok") and "pkg/a.py" in r["ergebnis"], "Werkzeug code_verstehen")
    r = await h.TOOLS["code_wissen"]["fn"]({"aktion": "speichern", "titel": "x.py", "inhalt": "print(1)"}, {"dev": "t"})
    check(r.get("ok"), "Werkzeug code_wissen speichern")
    check(any(b[0] == "code" for b in h.TOOL_BEREICHE) and h._tb_match("zeig mir meine Code-Schnipsel") >= {"code"}, "Bereich erkennt Schnipsel")
    async with _Real(transport=httpx.ASGITransport(app=h.app), base_url="http://t") as c:
        j = (await c.post("/j/code/aktion", json={"aktion": "baum", "projekt": "rechner", "pfad": ""})).json()
        check("pkg" in [o["name"] for o in j["ordner"]] and ".git" not in [o["name"] for o in j["ordner"]], "Datei-Browser")
        j = (await c.post("/j/code/aktion", json={"aktion": "datei", "projekt": "rechner", "pfad": "pkg/b.py"})).json()
        check("def helper" in j["text"], "Datei anzeigen")
        j = (await c.post("/j/code/aktion", json={"aktion": "datei", "projekt": "rechner", "pfad": ".env"}))
        check(j.status_code == 400, "Geheimnis-Datei im Browser gesperrt")
        j = (await c.post("/j/code/aktion", json={"aktion": "projekt_einst", "projekt": "rechner", "tests": "pytest -q", "url": "http://app.test/"})).json()
        check(j.get("ok") and h._code_projekte()["rechner"]["kontext"]["tests"][0] == "pytest -q", "Projekt-Einstellungen speichern")
        j = (await c.get("/j/code/wissen", params={"text": "x.py"})).json()
        check(j["liste"] and "stats" in j, "Wissen per HTTP suchen")
        j = (await c.post("/j/code/wissen", json={"aktion": "neu", "titel": "t.sql", "inhalt": "SELECT 1"})).json()
        check(j.get("ok") and (await c.get("/j/code/wissen", params={"id": j["id"]})).json()["inhalt"] == "SELECT 1", "Wissen per HTTP anlegen + lesen")
        j = (await c.post("/j/code/vervollstaendigen", json={"vor": "def f(x):\n", "pfad": "a.py"})).json()
        check(j.get("text") == "    return x * 2", "Vervollständigung per HTTP")
        st = (await c.get("/j/code/stand")).json()
        check(st["git"]["git"] and "wissen" in st, "Fenster-Daten mit Git + Wissen")
        html = (await c.get("/j/code/fenster")).text
        check(all(x in html for x in ("Wissens-Datenbank", "GitHub-Repos", "Systemkarte", "Frage ans Repo", "Projekt-Einstellungen", "Plan freigeben", "c-sb")),
              "Neue Oberfläche")
        tl = (await c.post("/j/code/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})).json()["result"]["tools"]
        check({"code_verstehen", "code_wissen", "code_vervollstaendigen"} <= {t_["name"] for t_ in tl}, "MCP: neue Werkzeuge")
    h.httpx.AsyncClient = _Real


asyncio.run(main())
shutil.rmtree(tmp, ignore_errors=True)
print("\nFEHLER:" if fehler else "\nAlles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
