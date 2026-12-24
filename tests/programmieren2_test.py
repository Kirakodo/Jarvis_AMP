"""Programmier-KI Teil 2: Plan-Modus + Freigabe, Checkpoints/Rewind, Regeln je Pfad, Skills, Slash-Befehle, @Dateien,
Projekt-Gedächtnis, Recherche-Helfer, Hooks, Notebooks, Compaction, Verzweigen (Worktree), Export, Berechtigungsregeln,
Zeitpläne, API-Auslöser mit Warten, PR-Review mit REVIEW.md + Schweregraden, PR-Wächter, Fenster-Aktionen, MCP-Sperre.

Mit Attrappen-KI (ai_chat), Attrappen-GitHub (httpx MockTransport) und einem echten kleinen Git-Projekt in einem Temp-Ordner.
Aufruf: python tests/programmieren2_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-code2-"))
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


DREH: list = []      # Drehbuch des Agenten
AGENT_MSGS: list = []  # was der Agent jeweils gesehen hat
SONST: list = []


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    sysm = messages[0]["content"]
    if "Arbeitsverlauf" in sysm:
        return {"text": "Zusammenfassung: rechner.py gelesen und geändert.", "source": "test"}
    if "Programmier-Agent" in sysm:
        AGENT_MSGS.append([dict(m) for m in messages])
        d = DREH.pop(0) if DREH else {"werkzeug": "fertig", "args": {"zusammenfassung": "fertig"}}
        return {"text": json.dumps(d), "source": "test"}
    if "Recherche-Helfer" in sysm:
        return {"text": json.dumps({"werkzeug": "fertig", "args": {"zusammenfassung": "addiere steht in rechner.py:1"}}), "source": "test"}
    SONST.append(messages)
    if "Schweregrad" in sysm:
        return {"text": "🔴 wichtig: rechner.py:2 rechnet falsch.", "source": "test"}
    if "Sicherheitslücken" in sysm or "Review" in sysm:
        return {"text": "Keine Sicherheitslücken gefunden.", "source": "test"}
    return {"text": "", "source": ""}


h.ai_chat = fake_ai
pushes = []
h.push_app = lambda text, **kw: pushes.append((text, kw)) or (True, "")

# ---- Attrappe GitHub ----
GH = {"reviews": [], "calls": []}


def gh_handler(req: httpx.Request) -> httpx.Response:
    u = req.url.path
    GH["calls"].append((req.method, u))
    acc = req.headers.get("accept", "")
    if u.endswith("/pulls/5") and "diff" in acc:
        return httpx.Response(200, text="diff --git a/rechner.py b/rechner.py\n-    return a + b\n+    return a - b\n")
    if u.endswith("/pulls/5"):
        return httpx.Response(200, json={"title": "Rechner", "body": "Kleiner Fix", "base": {"ref": "main"}, "html_url": "https://github.com/x/pull/5"})
    if u.endswith("/contents/REVIEW.md"):
        return httpx.Response(200, text="Immer nach fehlenden Tests fragen.")
    if u.endswith("/pulls/5/reviews") and req.method == "POST":
        GH["reviews"].append(json.loads(req.content))
        return httpx.Response(200, json={"id": 1})
    if u.endswith("/pulls/7"):
        return httpx.Response(200, json={"state": "open", "merged_at": None, "head": {"sha": "abc123"}})
    if u.endswith("/commits/abc123/check-runs"):
        return httpx.Response(200, json={"check_runs": [
            {"id": 11, "name": "Tests", "status": "completed", "conclusion": "failure", "output": {"title": "1 Test rot", "summary": "assert 5 == -1"}},
            {"id": 12, "name": "Lint", "status": "completed", "conclusion": "success", "output": {}}]})
    if u.endswith("/check-runs/11/annotations"):
        return httpx.Response(200, json=[{"path": "rechner.py", "start_line": 2, "message": "falsches Vorzeichen"}])
    return httpx.Response(404, json={})


_RealClient = httpx.AsyncClient


class MockClient(_RealClient):
    def __init__(self, *a, **kw):
        kw["transport"] = httpx.MockTransport(gh_handler)
        super().__init__(*a, **kw)


async def warte(aid, t=15.0):
    for _ in range(int(t * 10)):
        await asyncio.sleep(0.1)
        x = h._code_auftrag_get(aid)
        if x and x["status"] != "laeuft" and aid not in h._code_runs:
            return x
    return h._code_auftrag_get(aid)


def gesehen(nach_text: str) -> bool:
    return any(nach_text in str(m["content"]) for msgs in AGENT_MSGS for m in msgs)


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

    # ---- Projekt mit Regeln, Skill, Slash-Befehl, Notebook ----
    await h.code_projekt_neu("proj")
    root = Path(h._code_projekte()["proj"]["pfad"])
    (root / "rechner.py").write_text("def addiere(a, b):\n    return a - b\n", "utf-8")
    (root / ".claude" / "rules").mkdir(parents=True)
    (root / ".claude" / "rules" / "allgemein.md").write_text("Immer deutsch kommentieren.\n", "utf-8")
    (root / ".claude" / "rules" / "python.md").write_text("---\npaths:\n  - \"**/*.py\"\n---\nTypen-Hinweise nutzen.\n", "utf-8")
    (root / ".claude" / "skills" / "release").mkdir(parents=True)
    (root / ".claude" / "skills" / "release" / "SKILL.md").write_text("---\nname: release\ndescription: Release bauen\n---\nSKILL-INHALT-XYZ\n", "utf-8")
    (root / ".claude" / "commands").mkdir(parents=True)
    (root / ".claude" / "commands" / "fix.md").write_text("Behebe den Fehler in $ARGUMENTS und teste.\n", "utf-8")
    nb = {"cells": [{"cell_type": "code", "metadata": {}, "source": ["print(1)"], "outputs": [{"output_type": "stream", "text": ["1\n"]}],
                     "execution_count": 1}], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
    (root / "nb.ipynb").write_text(json.dumps(nb), "utf-8")
    for args in (("add", "-A"), ("commit", "-q", "-m", "start")):
        await h._code_git(root, *args)
    await h.TOOLS["code_projekt"]["fn"]({"aktion": "kontext"}, {"dev": "t"})

    # ---- Plan-Modus: nichts ändern, Plan wartet auf Freigabe ----
    DREH[:] = [
        {"werkzeug": "plan", "args": {"schritte": ["addiere finden", "Vorzeichen ändern", "testen"]}},
        {"werkzeug": "aendern", "args": {"pfad": "rechner.py", "alt": "return a - b", "neu": "return a + b"}},
        {"werkzeug": "lesen", "args": {"pfad": "rechner.py"}},
        {"werkzeug": "skill", "args": {"name": "release"}},
        {"werkzeug": "merken", "args": {"text": "Tests liegen im Ordner tests"}},
        {"werkzeug": "unteragent", "args": {"aufgaben": ["Wo steht addiere?"]}},
        {"werkzeug": "befehl", "args": {"befehl": "git status"}},
        {"werkzeug": "fertig", "args": {"zusammenfassung": "Plan: in rechner.py minus durch plus ersetzen."}},
    ]
    r = await h.TOOLS["code_auftrag"]["fn"]({"aktion": "start", "ziel": "/fix rechner.py @rechner.py", "modus": "plan"}, {"dev": "t"})
    check(r.get("ok") and "Plan zur Freigabe" in r["meldung"], f"Auftrag im Plan-Modus gestartet: {r}")
    aid = h._code_auftrag_get()["id"]
    a = await warte(aid)
    check(a["status"] == "plan_wartet", f"Plan wartet auf Freigabe ({a['status']} {a.get('fehler', '')})")
    check("return a - b" in (root / "rechner.py").read_text("utf-8"), "Plan-Modus: Datei unverändert")
    check(any(not s["ok"] and s["w"] == "aendern" for s in a["schritte"]), "Plan-Modus: Ändern abgewiesen")
    check(any(s["ok"] and s["w"] == "befehl" for s in a["schritte"]), "Plan-Modus: Lese-Befehl (git status) erlaubt")
    erst = AGENT_MSGS[0][1]["content"]
    check("Behebe den Fehler in rechner.py" in a["ziel"], "Slash-Befehl /fix mit $ARGUMENTS")
    check("Mitgegebene Dateien" in erst and "return a - b" in erst, "@Datei wird mitgegeben")
    sysm = AGENT_MSGS[0][0]["content"]
    check("Immer deutsch kommentieren" in sysm and "Typen-Hinweise" not in sysm, "Regel ohne Pfad im Prompt, Pfad-Regel noch nicht")
    check("release: Release bauen" in sysm and "PLAN-MODUS" in sysm, "Skills + Plan-Modus im Prompt")
    check(gesehen("Regeln für diesen Pfad") and gesehen("Typen-Hinweise"), "Pfad-Regel beim Lesen von rechner.py")
    check(gesehen("SKILL-INHALT-XYZ"), "Skill geladen")
    check(gesehen("addiere steht in rechner.py:1"), "Recherche-Helfer liefert Ergebnis")
    check(any("Tests liegen im Ordner tests" in x["text"] for x in h._code_notizen("proj")), "merken: Projekt-Gedächtnis")
    check(h._q("SELECT id FROM facts WHERE text LIKE ?", ("%Tests liegen im Ordner tests%",), one=True), "merken: auch im Gehirn")
    check(pushes and pushes[-1][1].get("level") == "warn", "Push: Plan wartet")

    # ---- Hook setzen (nur mit Rückfrage) ----
    lw = h.TOOLS["code_projekt"]["lesen_wenn"]
    check(not lw({"aktion": "hook", "befehl": "ls {datei}"}) and not lw({"aktion": "einstellungen", "erlaubt": "make*"}),
          "Hook/erlaubte Befehle setzen nur mit Rückfrage")
    check(lw({"aktion": "einstellungen", "aufwand": "hoch"}) and lw({"aktion": "liste"}) and lw({"aktion": "hook", "befehl": ""}),
          "Harmloses ohne Rückfrage")
    r = await h.TOOLS["code_projekt"]["fn"]({"aktion": "hook", "art": "aenderung", "befehl": "ls {datei}"}, {"dev": "t"})
    check(r.get("ok"), f"Hook gesetzt: {r}")

    # ---- Freigabe per Sprache, Umsetzung, Hook, Checkpoints ----
    AGENT_MSGS.clear()
    DREH[:] = [
        {"werkzeug": "aendern", "args": {"pfad": "rechner.py", "alt": "return a - b", "neu": "return a + b"}},
        {"werkzeug": "aendern", "args": {"pfad": "rechner.py", "alt": "def addiere", "neu": "# Summe\ndef addiere"}},
        {"werkzeug": "fertig", "args": {"zusammenfassung": "Vorzeichen korrigiert."}},
    ]
    s = await h.phase2_intent("Gib den Plan frei", "handy")
    check(s and s.get("handled") and "freigegeben" in s["say"], "Sprache: Plan freigeben")
    a = await warte(aid)
    check(a["status"] == "fertig", f"Plan umgesetzt ({a['status']} {a.get('fehler', '')})")
    txt = (root / "rechner.py").read_text("utf-8")
    check("return a + b" in txt and "# Summe" in txt, "Datei nach Freigabe geändert")
    check("Plan ist freigegeben" in AGENT_MSGS[0][1]["content"] and "Bisheriger Plan" in AGENT_MSGS[0][1]["content"], "Fortsetzung kennt Plan")
    check(gesehen("Hook (aenderung)"), "Hook lief nach der Änderung")
    n1 = next(i + 1 for i, x in enumerate(a["schritte"]) if x["w"] == "aendern" and x["ok"])
    m = h.code_rewind(aid, n1)
    check("return a - b" in (root / "rechner.py").read_text("utf-8") and "# Summe" not in (root / "rechner.py").read_text("utf-8"),
          f"Rewind auf vor Schritt {n1}: {m}")
    neu = int(m.rsplit("Schritt ", 1)[1].split("“")[0])
    s = await h.phase2_intent(f"Geh zurück zu Schritt {neu}", "handy")
    check(s and s.get("handled") and "# Summe" in (root / "rechner.py").read_text("utf-8"), "Rewind ist umkehrbar (per Sprache)")

    # ---- Export ----
    md = h.code_auftrag_export(aid)
    check("## Plan" in md and "## Schritte" in md and "Vorzeichen korrigiert" in md, "Export als Markdown")

    # ---- Verzweigen: eigener Worktree, Hauptordner bleibt ----
    await h._code_git(root, "add", "-A")
    await h._code_git(root, "commit", "-q", "-m", "fix")
    DREH[:] = [{"werkzeug": "schreiben", "args": {"pfad": "zweig.py", "inhalt": "X = 1\n"}},
               {"werkzeug": "fertig", "args": {"zusammenfassung": "Zweig fertig."}}]
    r = await h.code_auftrag_verzweigen(aid, "anderer Weg")
    b = await warte(r["id"])
    wt = Path(h._code_projekte()[r["projekt"]]["pfad"])
    check(b["status"] == "fertig" and "~" in r["projekt"] and b.get("von") == aid, f"Verzweigt in Worktree {r['projekt']}")
    check((wt / "zweig.py").exists() and not (root / "zweig.py").exists(), "Worktree getrennt vom Hauptordner")

    # ---- Notebook ----
    t = h.code_lesen("proj", "nb.ipynb")
    check("Zelle 1 [code]" in t and "(Ausgabe) 1" in t, "Notebook lesen (Zellen + Ausgabe)")
    h.code_zelle("proj", "nb.ipynb", 1, "print(2)")
    nb2 = json.loads((root / "nb.ipynb").read_text("utf-8"))
    check(nb2["cells"][0]["source"] == ["print(2)"] and nb2["cells"][0]["outputs"] == [], "Notebook-Zelle ersetzt")

    # ---- Compaction ----
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "Ziel: x"}] + \
           [{"role": "assistant" if i % 2 else "user", "content": f"m{i}"} for i in range(30)]
    aa = {"schritte": [], "plan": ["eins"]}
    out = await h._code_compact(msgs, aa)
    check(len(out) == 14 and "Zusammenfassung:" in out[1]["content"] and "Plan: eins" in out[1]["content"], "Compaction fasst zusammen")

    # ---- Berechtigungsregeln ----
    h.code_cfg_set(verboten="ls*", erlaubt="echo hallo")
    check(h._code_befehl_sicher("echo hallo") and not h._code_befehl_sicher("ls -la"), "erlaubt/verboten wirken")
    try:
        await h.code_befehl("proj", "ls")
        check(False, "verbotener Befehl gesperrt")
    except RuntimeError as exc:
        check("Berechtigungsregeln" in str(exc), "verbotener Befehl gesperrt")
    h.code_cfg_set(verboten=[], erlaubt=[], aufwand="quatsch")
    check(h.code_cfg()["aufwand"] == "mittel", "Aufwand wird geprüft")
    h.code_cfg_set(sandbox=True)
    rr = await h.code_befehl("proj", "git status")
    check(rr["rc"] == 0 or "Sandbox" in rr["ausgabe"], f"Sandbox-Befehl läuft ({rr['rc']})")
    h.code_cfg_set(sandbox=False)

    # ---- Zeitplan ----
    r = await h.TOOLS["code_zeitplan"]["fn"]({"aktion": "neu", "ziel": "Prüf die Tests", "alle_minuten": 10, "projekt": "proj"}, {"dev": "t"})
    check(r.get("ok") and "alle 10 Minuten" in r["meldung"], f"Zeitplan angelegt: {r}")
    pl = h._code_plaene()
    pl[0]["naechste"] = 0
    h._kv_set("code_plaene", pl)
    DREH[:] = [{"werkzeug": "fertig", "args": {"zusammenfassung": "Tests geprüft."}}]
    await h._code_plaene_once()
    x = h._code_auftrag_get()
    check(x["name"].startswith("Geplant:"), "Zeitplan startet Auftrag")
    await warte(x["id"])
    check(h._code_plaene()[0]["naechste"] > 0, "nächster Termin gesetzt")
    r = await h.TOOLS["code_zeitplan"]["fn"]({"aktion": "aus", "plan": "1"}, {"dev": "t"})
    check(r.get("ok") and not h._code_plaene()[0]["aktiv"], "Zeitplan aus")

    # ---- HTTP: API-Auslöser mit Warten, Export, Fenster-Aktionen ----
    tr = httpx.ASGITransport(app=h.app)
    async with _RealClient(transport=tr, base_url="http://t") as c:
        DREH[:] = [{"werkzeug": "fertig", "args": {"zusammenfassung": "Nichts zu tun."}}]
        j = (await c.post("/j/code/ausfuehren", json={"ziel": "Sag einfach fertig", "projekt": "proj", "warten": True, "zeit": 30})).json()
        check(j.get("status") == "fertig" and "# Programmier-Auftrag" in j.get("bericht", ""), f"API mit Warten: {j.get('status')}")
        e = await c.get(f"/j/code/auftrag/{aid}/export")
        check(e.status_code == 200 and "markdown" in e.headers["content-type"], "Export per HTTP")
        j = (await c.post("/j/code/aktion", json={"aktion": "zeitplan", "unter": "liste"})).json()
        check("Prüf die Tests" in j.get("meldung", ""), "Fenster: Zeitpläne")
        html = (await c.get("/j/code/fenster")).text
        check("Plan freigeben" in html and "Zeitpläne" in html and "c-sb" in html, "Fenster hat neue Knöpfe")
        st = (await c.get("/j/code/stand")).json()
        check("plaene" in st and "prs" in st, "Fenster-Daten mit Plänen + PRs")
        cr = (await c.post("/j/code/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                "params": {"name": "code_projekt", "arguments": {"aktion": "hook", "befehl": "ls"}}})).json()
        check(cr["result"]["isError"], "MCP: Hook setzen gesperrt")

    # ---- PR-Review (REVIEW.md, Schweregrade, Kommentar) ----
    h.httpx.AsyncClient = MockClient
    h._secrets_load = lambda: {"github_token": "attrappe"}
    owner = h.REPO.split("/")[0]
    SONST.clear()
    r = await h.code_pr_review("Jarvis_AMP", 5, kommentieren=True)
    check("🔴" in r["text"] and r["kommentiert"], "PR-Review mit Schweregrad + Kommentar")
    check(any("Immer nach fehlenden Tests fragen" in m["content"] for msgs in SONST for m in msgs), "REVIEW.md fließt ein")
    check(GH["reviews"] and "Review von Jarvis" in GH["reviews"][0]["body"] and GH["reviews"][0]["event"] == "COMMENT", "Kommentar nur als COMMENT")
    lw = h.TOOLS["code_pr_review"]["lesen_wenn"]
    check(lw({"nummer": 5}) and not lw({"nummer": 5, "kommentieren": True}), "Review lesen frei, Kommentieren mit Rückfrage")

    # ---- PR-Wächter ----
    h._kv_set("code_prs", [{"repo": f"{owner}/Jarvis_AMP", "nummer": 7, "branch": "jarvis/x", "projekt": "proj", "titel": "T",
                            "url": "https://github.com/x/pull/7", "status": "offen", "t": 0}])
    pushes.clear()
    m = await h._code_pr_check_once()
    prs = h._kv_get("code_prs", [])
    check(m and "PR #7" in m[0] and "Tests" in m[0] and "repariere den PR 7" in m[0], f"PR-Wächter meldet rote Checks: {m}")
    check(prs[0]["checks"] == "rot" and "falsches Vorzeichen" in prs[0].get("fehler_details", ""), "Fehlerdetails mit Annotation")
    check(pushes and pushes[-1][1].get("kind") == "code", "Push bei roten Checks")
    m = await h._code_pr_check_once()
    check(not m, "gleicher roter Stand nur einmal gemeldet")
    r = await h.TOOLS["code_prs"]["fn"]({"aktion": "liste"}, {"dev": "t"})
    check("#7" in r["meldung"] and "rot" in r["meldung"], "PR-Liste")
    check(not h.TOOLS["code_prs"]["lesen_wenn"]({"aktion": "reparieren"}), "Reparieren nur mit Rückfrage")
    h.httpx.AsyncClient = _RealClient


asyncio.run(main())
shutil.rmtree(tmp, ignore_errors=True)
print("\nFEHLER:" if fehler else "\nAlles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
