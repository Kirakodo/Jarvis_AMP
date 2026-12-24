"""Wer programmiert? Jarvis-Code-KI statt Claude (Attrappen-KI, nachgebautes GitHub mit echtem lokalem Git).

Nachgestellt ist Svens Gespräch vom 23.12.: Code-Wünsche gingen immer an Claude, obwohl er „immer die Jarvis-Code-KI“ gesagt hatte,
Aufträge bestanden nur aus einem Titel, „läuft“ stimmte nicht, fertige Änderungen blieben ohne Pull Request liegen.
Aufruf: python tests/code_wer_test.py
"""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-wer-"))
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


def git(*a, cwd=None):
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@localhost", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout


DREH: list = []


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    if "Programmier-Agent" in messages[0]["content"]:
        await asyncio.sleep(0.01)
        return {"text": json.dumps(DREH.pop(0) if DREH else {"werkzeug": "fertig", "args": {"zusammenfassung": "fertig"}}), "source": "test"}
    return {"text": "", "source": ""}

h.ai_chat = fake_ai
pushes = []
h.push_app = lambda text, **kw: pushes.append(text) or (True, "")
claude = []


async def fake_claude(auftrag, repo="", titel="", dev=""):
    claude.append({"auftrag": auftrag, "repo": repo})
    return {"titel": titel or auftrag[:40], "budget": 5.0, "id": "s1"}

h.claude_job_start = fake_claude
_kein_token: dict = {}
h._secrets_load = lambda: {"github_token": "attrappe", **_kein_token}

GH = {"prs": {}, "checks": "success", "status": "completed", "merge": [], "merge_code": 200, "mergeable": True, "diff": "+++ b/a.py\n+x = 1\n"}
BARE = tmp / "bare.git"


def gh(req: httpx.Request) -> httpx.Response:
    u = req.url.path
    if u.endswith("/pulls") and req.method == "POST":
        b = json.loads(req.content)
        nr = 500 + len(GH["prs"])
        GH["prs"][nr] = b
        return httpx.Response(201, json={"number": nr, "html_url": f"https://github.com/x/pull/{nr}", "state": "open"})
    if u.endswith("/pulls"):
        return httpx.Response(200, json=[])
    if u.endswith("/merge"):
        GH["merge"].append(json.loads(req.content))
        return httpx.Response(GH["merge_code"], json={"merged": GH["merge_code"] == 200, "message": "Pflicht-Prüfung fehlt"})
    if "/check-runs" in u and "/commits/" in u:
        return httpx.Response(200, json={"check_runs": [{"id": 1, "name": "CI", "status": GH["status"], "conclusion": GH["checks"], "output": {}}]})
    if "/pulls/" in u:
        if "diff" in req.headers.get("accept", ""):
            return httpx.Response(200, text=GH["diff"])
        br = GH["prs"][int(u.rsplit("/", 1)[1])]["head"]
        sha = git("rev-parse", br, cwd=BARE).strip() if subprocess.run(["git", "rev-parse", "--verify", "-q", br], cwd=BARE, capture_output=True).returncode == 0 else "0"
        return httpx.Response(200, json={"state": "open", "merged_at": None, "mergeable": GH["mergeable"], "head": {"sha": sha, "ref": br}})
    return httpx.Response(404, json={})


_Real = httpx.AsyncClient


class Mock(_Real):
    def __init__(self, *a, **kw):
        kw["transport"] = httpx.MockTransport(gh)
        super().__init__(*a, **kw)


async def warte(aid, t=20.0):
    for _ in range(int(t * 20)):
        await asyncio.sleep(0.05)
        x = h._code_auftrag_get(aid)
        if x and x["status"] != "laeuft" and aid not in h._code_runs:
            break
    return next(x for x in h._code_auftraege() if x["id"] == aid)


def ctx(text):
    return {"dev": "handy", "person": "", "origin": "gespräch", "text": text}


WUNSCH = "Am Handy sendet die Enter-Taste die Nachricht, sie soll stattdessen eine neue Zeile machen."


def aendern(alt, neu):
    return [{"werkzeug": "plan", "args": {"schritte": ["ändern"]}}, {"werkzeug": "aendern", "args": {"pfad": "app.py", "alt": alt, "neu": neu}},
            {"werkzeug": "fertig", "args": {"zusammenfassung": "Enter macht jetzt eine neue Zeile."}}]


async def main():
    for f in (h._db_init, h._notes_init, h._listen_init, h._p3_init, h._thoughts_init, h._agk_init):
        f()
    h.CODE_DIR = tmp / "code"
    h.code_cfg_set(ki="auto")  # hier geht es um die KI-Reihenfolge; sparsam prüft ruflo_test.py
    h.code_cfg_set(pruefen=False)
    h.httpx.AsyncClient = Mock

    # ---- Wer ist gemeint? ----
    for satz, wer in [("Enter vom handy sendet die Nachricht immernoch das solltest du umbauen", "jarvis"),
                      ("Bitte lass das/dies Änderung oder ähnliches immer von der jarvis Code ki Zukünftig machen", "jarvis"),
                      ("Warum antwortet claude wenn jarvis arbeitet?", "jarvis"), ("Mach das selbst, nicht mit Claude", "jarvis"),
                      ("Gib Claude den Auftrag, Enter umzubauen", "claude"), ("Lass das bitte Claude machen", "claude"),
                      ("Das soll Claude programmieren", "claude"), ("Nur wenn claude wirklich arbeitet soll er sichtbar sein", "jarvis")]:
        check(h.code_wer_fuer(satz) == wer, f"{wer}: {satz}")
    check(h._code_repo_name("devsven").lower() == h.REPO.split("/")[0].lower() + "/devsven", "Repo ohne Besitzer ergänzt")

    # ---- Rückfrage nennt den Richtigen, bleibt aber bestehen ----
    a = {"aktion": "neu", "art": "code", "wert": WUNSCH}
    r = await h.tool_run("jarvis_anpassen", a, ctx("bau das um"))
    q = h._tool_ask_text(h.TOOLS["jarvis_anpassen"], a)
    check(r.get("_needs_ok") and "Jarvis-Code-KI" in q and "Claude" not in q, f"Rückfrage: {q}")
    a = {"aktion": "neu", "art": "code", "wert": WUNSCH, "_wer": "claude"}
    await h.tool_run("jarvis_anpassen", a, ctx("bau das um"))
    check(a["_wer"] == "jarvis", "KI kann den Ausführenden nicht selbst setzen")
    a = {"auftrag": WUNSCH, "repo": "devsven"}
    r = await h.tool_run("claude_auftrag", a, ctx("bau das um"))
    q = h._tool_ask_text(h.TOOLS["claude_auftrag"], a)
    check(r.get("_needs_ok") and "Jarvis-Code-KI" in q and "/devsven" in q.lower(), f"claude_auftrag mit Repo -> Code-KI: {q}")
    a = {"auftrag": WUNSCH, "repo": h.REPO}
    await h.tool_run("claude_auftrag", a, ctx("Lass das Claude machen"))
    check("Claude einen Auftrag" in h._tool_ask_text(h.TOOLS["claude_auftrag"], a), "ausdrücklich Claude -> Claude")
    r = await h.tool_run("claude_auftrag", {"auftrag": "jarvis-ui-bereinigung", "repo": h.REPO}, ctx("mach mal"))
    check("nur eine Überschrift" in r.get("fehler", "") and not claude, "Nur ein Titel -> wird abgewiesen, nichts gestartet")
    r = await h.tool_run("claude_auftrag", {"auftrag": "Recherchiere Mini-PCs"}, ctx("such mal"), confirmed=True)
    check("Claude arbeitet" in r.get("ergebnis", "") and len(claude) == 1, "Recherche ohne Code geht wie bisher")
    claude.clear()

    # ---- Dauer-Einstellung per Sprache ----
    h.code_cfg_set(wer="claude")
    r = await h.phase2_intent("Bitte lass das/dies Änderung oder ähnliches immer von der jarvis Code ki Zukünftig machen", "handy")
    check(r and "Jarvis-Code-KI" in r["say"] and h.code_cfg()["wer"] == "jarvis", f"Satz stellt um: {r and r['say']}")
    check(any("Jarvis-Code-KI" in x["text"] for x in h.rules_all()), "als feste Anweisung gemerkt")
    r = await h.phase2_intent("wer arbeitet gerade?", "handy")
    check(r and "niemand" in r["say"], "ehrlich: niemand arbeitet")
    check("Es läuft gerade nichts" in h.chat_system_prompt(), "KI bekommt den echten Stand")

    # ---- Echter Ablauf mit Git: Auftrag -> Worktree -> PR -> grün -> Merge ----
    src = tmp / "src"
    src.mkdir()
    git("init", "-q", "-b", h.REPO_BRANCH, cwd=src)
    (src / "app.py").write_text('ENTER = "senden"\nLISTE = "je Gerät"\n', "utf-8")
    (src / "tests").mkdir()
    (src / "tests" / "ci_tests.py").write_text("import sys\nsys.exit(1)\n", "utf-8")  # ganze Testreihe: darf hier NICHT laufen
    git("add", "-A", cwd=src)
    git("commit", "-q", "-m", "a", cwd=src)
    git("clone", "-q", "--bare", str(src), str(BARE))
    echt = h._code_git

    async def fake_git(root, *args, timeout=120, token=False):  # origin heißt wie GitHub, zeigt aber auf das lokale Bare-Repo
        rc, out = await echt(root, *args, timeout=timeout)
        return rc, out.replace(str(BARE), f"https://github.com/{h.REPO}.git")
    h._code_git = fake_git
    name = h._code_slug(h.REPO.split("/")[1])
    h.CODE_DIR.mkdir(parents=True, exist_ok=True)
    git("clone", "-q", str(BARE), str(h.CODE_DIR / name))
    h._code_save_projekte({name: {"repo": h.REPO, "pfad": str(h.CODE_DIR / name), "branch": h.REPO_BRANCH, "ts": 1,
                                  "kontext": {"tests": ["python tests/ci_tests.py"]}}})
    h._kv_set("code_aktiv", name)

    DREH[:] = aendern('ENTER = "senden"', 'ENTER = "zeile"')
    r = await h.tool_run("jarvis_anpassen", {"aktion": "neu", "art": "code", "wert": WUNSCH}, ctx("bau das um"), confirmed=True)
    check("Jarvis-Code-KI arbeitet jetzt" in r.get("ergebnis", "") and not claude, f"Start: {r}")
    lauf = h._code_auftraege()[-1]
    check("Jarvis-Code-KI" in h.code_stand_text(), "Stand zeigt den laufenden Auftrag")
    r2 = await h.tool_run("jarvis_anpassen", {"aktion": "neu", "art": "code", "wert": WUNSCH}, ctx("bau das um"), confirmed=True)
    check("nicht doppelt" in r2.get("ergebnis", "") and len(h._code_auftraege()) == 1, "Gleicher Auftrag läuft nicht zweimal")
    r = await h.phase2_intent("Freigabe jetzt schon erteilt", "handy")
    check(r and "Freigabe gemerkt" in r["say"], f"Freigabe im Voraus zählt: {r and r['say']}")
    x = await warte(lauf["id"])
    check(x["status"] == "fertig" and (x.get("pr") or {}).get("merge"), f"Fertig mit Pull Request: {x.get('pr')} {x.get('pr_fehler')} {x.get('fehler')}")
    check("tests" not in x and "basis" not in x, "Ganze Testreihe läuft nicht auf dem Server (das macht GitHub)")
    pr = next(iter(GH["prs"].values()))
    check(pr["base"] == h.REPO_BRANCH and 'ENTER = "zeile"' in git("show", f"{pr['head']}:app.py", cwd=BARE), "Änderung liegt im PR-Branch")
    check('ENTER = "senden"' in git("show", f"{h.REPO_BRANCH}:app.py", cwd=BARE), "main bleibt bis zum Merge unberührt")
    check("sobald alle grün sind" in pushes[-1], f"Meldung ehrlich: {pushes[-1][-160:]}")

    prs = h._kv_get("code_prs", [])
    prs[0]["t"] = time.time() - 600
    h._kv_set("code_prs", prs)
    GH["status"] = "in_progress"
    await h._code_pr_check_once()
    check(not GH["merge"], "Solange Prüfungen laufen: kein Merge")
    GH["status"], GH["checks"] = "completed", "cancelled"
    await h._code_pr_check_once()
    check(not GH["merge"], "Abgebrochene Prüfung: kein Merge")
    GH["checks"], GH["merge_code"] = "success", 405
    m = await h._code_pr_check_once()
    check(GH["merge"] and not m and h._kv_get("code_prs", [])[0]["status"] == "offen", "GitHub lehnt noch ab: später nochmal, keine falsche Meldung")
    GH["merge_code"] = 200
    m = await h._code_pr_check_once()
    sha = git("rev-parse", pr["head"], cwd=BARE).strip()
    check(GH["merge"][-1] == {"merge_method": "squash", "sha": sha} and "gemergt" in m[0], f"Grün -> gemergt, genau der geprüfte Stand: {m}")
    check(h._kv_get("code_prs", [])[0]["status"] == "gemergt", "Liste zeigt gemergt")
    check(not any("~" in k for k in h._code_projekte()), "Arbeitsordner nach dem Merge aufgeräumt")
    check("gemergt" in h._code_auftrag_text(h._code_auftrag_get(lauf["id"])), "Auftrag bleibt in der Liste und zeigt gemergt")

    # ---- Rot -> selbst reparieren, auch zweimal; Korrektur landet im PR-Branch ----
    DREH[:] = aendern('LISTE = "je Gerät"', 'LISTE = "Server"')
    r = await h.code_selbst_start("Die Unterhaltungsliste soll auf allen Geräten gleich sein und vom Server kommen.")
    x = await warte(r["id"])
    br = x["pr"]["branch"]
    alt = "Server"
    for runde in (1, 2):
        GH["checks"] = "failure"
        DREH[:] = aendern(f'LISTE = "{alt}"', f'LISTE = "Fix {runde}"')
        await h._code_pr_check_once()
        fx = await warte(h._code_auftraege()[-1]["id"])
        alt = f"Fix {runde}"
        check(alt in git("show", f"{br}:app.py", cwd=BARE), f"Reparatur {runde} hochgeladen: {fx.get('push')} {fx.get('fehler')}")
    n = len(h._code_auftraege())
    m = await h._code_pr_check_once()
    check(len(h._code_auftraege()) == n and m and "Checks rot" in m[0], "Nach zwei Versuchen: melden statt endlos reparieren")

    # ---- Fragliches wird nie von allein gemergt ----
    DREH[:] = [{"werkzeug": "schreiben", "args": {"pfad": "neu.py", "inhalt": "def f():\n    pass\n"}},
               {"werkzeug": "fertig", "args": {"zusammenfassung": "halb", "offen": ["Tablet fehlt noch"]}}]
    r = await h.code_selbst_start("Baue bitte eine ganz andere Sache ein, nämlich einen Export für Notizen.")
    x = await warte(r["id"])
    check(x["pr"]["merge"] is False and "nicht gemergt" in pushes[-1] and "Tablet" in pushes[-1], f"Unfertiges wartet auf Sven: {pushes[-1][-200:]}")

    # ---- Plan-Modus: Freigabe im Voraus setzt den Plan direkt um ----
    DREH[:] = [{"werkzeug": "plan", "args": {"schritte": ["a"]}}, {"werkzeug": "fertig", "args": {"zusammenfassung": "Plan"}},
               {"werkzeug": "fertig", "args": {"zusammenfassung": "umgesetzt"}}]
    r = await h.code_auftrag_start_async("Bitte plane den Umbau der Liste ordentlich", name, modus="plan")
    await h.phase2_intent("Freigabe ist schon erteilt", "handy")
    x = await warte(r["id"])
    check(x["status"] == "fertig" and x.get("zusammenfassung") == "umgesetzt", f"Plan ohne zweite Rückfrage umgesetzt: {x['status']}")

    # ---- Claude-Auftrag: Jarvis öffnet den Pull Request, Geheimnis im Diff -> kein Merge ----
    p = await h._code_pr_fuer_branch(h.REPO, "jarvis/selbst-abc", "Jarvis ändern: X", "Fertig.")
    check(p["merge"], "Claude-Branch bekommt einen Pull Request")
    GH["diff"] = "--- a/tests/x_test.py\n+++ b/tests/x_test.py\n-    assert a == 1\n"
    p = await h._code_pr_fuer_branch(h.REPO, "jarvis/selbst-def", "Jarvis ändern: Y", "Fertig.")
    check(not p["merge"] and p["gruende"], f"Abgeschwächte Tests: kein Merge von allein: {p['gruende']}")

    # ---- Kein Token: nichts behaupten ----
    _kein_token["github_token"] = ""
    r = await h.tool_run("jarvis_anpassen", {"aktion": "neu", "art": "code", "wert": "Etwas völlig Neues mit vielen Worten soll bitte passieren."},
                         ctx("bau das"), confirmed=True)
    check("NICHTS" in r.get("hinweis", "") and "GitHub-Token" in r.get("fehler", ""), "Ohne Token: klare Meldung statt „läuft“")
    h.httpx.AsyncClient = _Real

    # ---- Jarvis' eigener Code ist für die Code-KI sichtbar (große Dateien) ----
    t0 = time.time()
    g = h._code_idx_gross
    d = g(ROOT / "server" / "hud" / "hud_server.py", "py")
    check(any(x[0] == "code_selbst_start" for x in d["defs"]) and "TOOLS" in d["namen"], f"hud_server.py im Index: {len(d['defs'])} Stellen, {time.time() - t0:.1f} s")
    d = g(ROOT / "server" / "hud" / "index.html", "js")
    check(any(x[0] == "msgEl" for x in d["defs"]), f"index.html im Index: {len(d['defs'])} Stellen")
    gross = h.CODE_DIR / name / "gross.py"
    gross.write_text("x = 1\n" * 700_000 + "def ganz_hinten():\n    pass\n", "utf-8")
    check("gross.py:700001" in h.code_suchen(name, "ganz_hinten"), "Suche findet Stellen in Dateien über 3 MB")
    gross.write_text("x = 1\n" * 700_000 + "def kaputt(:\n", "utf-8")
    check("Zeile 700001" in await h._code_syntax(name, "gross.py"), "Syntaxfehler in großer Datei wird gemeldet")


asyncio.run(main())
shutil.rmtree(tmp, ignore_errors=True)
print("\nFEHLER:" if fehler else "\nAlles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
