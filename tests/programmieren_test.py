"""Programmier-KI: Projekte, Kontext, Suchen/Lesen/Ändern, Befehle + Sperren, Tests, Diff/Rückgängig, Auftrag-Agent,
Review, Sprache, Werkzeug-Rückfragen, MCP.

Mit Attrappen-KI (ai_chat) und einem echten kleinen Git-Projekt in einem Temp-Ordner.
Aufruf: python tests/programmieren_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-code-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


PY = sys.executable
# Drehbuch der Attrappen-KI für den Auftrag
DREH = [
    {"gedanke": "erst planen", "werkzeug": "plan", "args": {"schritte": ["Funktion finden", "Fehler beheben", "Testen"]}},
    {"werkzeug": "suchen", "args": {"muster": "def addiere"}},
    {"werkzeug": "lesen", "args": {"pfad": "rechner.py"}},
    {"werkzeug": "aendern", "args": {"pfad": "rechner.py", "alt": "return a - b", "neu": "return (a + b)"}},
    {"werkzeug": "befehl", "args": {"befehl": "pip install requests"}},  # nicht erlaubt im Auftrag, wird abgewiesen
    {"werkzeug": "befehl", "args": {"befehl": f"{PY} -I tests/rechner_test.py"}},
    {"werkzeug": "fertig", "args": {"zusammenfassung": "addiere rechnet jetzt plus statt minus."}},
]
ki_calls = []


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    sysm = messages[0]["content"]
    ki_calls.append({"external": external, "sys": sysm[:40]})
    if "Programmier-Agent" in sysm:
        d = DREH.pop(0) if DREH else {"werkzeug": "fertig", "args": {"zusammenfassung": "fertig"}}
        return {"text": "Hier: " + json.dumps(d), "source": "test"}
    if "Sicherheitslücken" in sysm:
        return {"text": "Keine Sicherheitslücken gefunden.", "source": "test"}
    if "Code-Review" in sysm:
        return {"text": "rechner.py:2 – sieht gut aus.", "source": "test"}
    return {"text": "", "source": ""}

h.ai_chat = fake_ai
pushes = []
h.push_app = lambda text, **kw: pushes.append((text, kw)) or (True, "")


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._p3_init()
    h._thoughts_init()
    h._agk_init()
    h.CODE_DIR = tmp / "code"
    h.code_cfg_set(ki="auto")  # hier geht es um die KI-Reihenfolge; sparsam prüft ruflo_test.py

    # ---- Projekt anlegen (eigener Ordner) + Kontext ----
    r = await h.code_projekt_neu("Mein Rechner")
    root = Path(h._code_projekte()["mein-rechner"]["pfad"])
    check(r["ok"] and (root / ".git").exists(), "neues Projekt mit Git angelegt")
    (root / "rechner.py").write_text("def addiere(a, b):\n    return a - b\n", "utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "rechner_test.py").write_text(
        "import sys\nsys.path.insert(0, '.')\nfrom rechner import addiere\nassert addiere(2, 3) == 5, 'falsch'\nprint('ok')\n", "utf-8")
    (root / ".env").write_text("TOKEN=attrappe\n", "utf-8")
    (root / "CLAUDE.md").write_text("# Regeln\n- Deutsch kommentieren\n", "utf-8")
    for args in (("add", "-A"), ("commit", "-q", "-m", "start")):
        await h._code_git(root, *args)
    res = await h.TOOLS["code_projekt"]["fn"]({"aktion": "kontext"}, {"dev": "t"})
    k = h._code_projekte()["mein-rechner"]["kontext"]
    check("Python" in k["sprachen"] and k["tests"], f"Kontext: Sprachen + Tests erkannt {k['sprachen']} {k['tests']}")
    check("Deutsch kommentieren" in res["meldung"], "Projekt-Regeln (CLAUDE.md) im Kontext")
    fakt = h._q("SELECT text FROM facts WHERE ref='code:projekt:mein-rechner'", one=True)
    check(fakt and "Python" in fakt["text"], "Projektkontext steht im Gehirn")

    # ---- Lesen / Suchen / Sperren ----
    check("rechner.py" in h.code_dateien() and ".env" not in h.code_dateien(), "Dateiliste ohne Geheimnis-Datei")
    check("rechner.py:1" in h.code_suchen("", "def addiere"), "Suchen liefert Datei:Zeile")
    check("return a - b" in h.code_lesen("", "rechner.py"), "Lesen mit Zeilennummern")
    for bad, was in ((".env", "Geheimnis-Datei"), ("../../etc/hostname", "außerhalb"), (".git/config", ".git")):
        try:
            h.code_lesen("", bad)
            check(False, f"{was} gesperrt")
        except RuntimeError:
            check(True, f"{was} gesperrt")
    try:
        h.code_aendern("", "rechner.py", "gibt es nicht", "x")
        check(False, "Ändern: fehlender Text erkannt")
    except RuntimeError as exc:
        check("kommt in der Datei nicht vor" in str(exc), "Ändern: fehlender Text erkannt")
    # Nur das Muster prüfen (nichts davon wird ausgeführt)
    for cmd in ("git push origin main", "git remote set-url origin https://example.invalid/x.git", "git -c a=b push"):
        check(bool(h._CODE_VERBOTEN.search(cmd)) and not h._code_befehl_sicher(cmd), f"gesperrt: {cmd}")
    check(h._code_befehl_sicher("pytest -q") and h._code_befehl_sicher("npm test") and h._code_befehl_sicher("python tests/a_test.py"),
          "Testbefehle gelten als sicher")
    check(not h._code_befehl_sicher("pytest; echo x") and not h._code_befehl_sicher("python -c 'print(1)'") and not h._code_befehl_sicher("pip install x"),
          "Verkettung/Beliebiges nicht sicher")
    lw = h.TOOLS["code_befehl"]["lesen_wenn"]
    check(lw({"befehl": "pytest -q"}) and not lw({"befehl": "pip install x"}), "code_befehl: Tests ohne Rückfrage, Rest fragt")
    check(h.TOOLS["code_pr"]["risk"] == "kritisch", "Pull Request nur mit Rückfrage")

    # ---- Tests (rot), Auftrag-Agent behebt den Fehler ----
    t = await h.code_tests("", f"{PY} -I tests/rechner_test.py")
    check(t["rc"] != 0 and "falsch" in t["ausgabe"], "Test schlägt vorher fehl")
    p = h._code_projekte()
    p["mein-rechner"]["kontext"]["tests"] = [f"{PY} -I tests/rechner_test.py"]
    h._code_save_projekte(p)
    r = await h.TOOLS["code_auftrag"]["fn"]({"aktion": "start", "ziel": "Behebe den Rechenfehler in addiere"}, {"dev": "t"})
    check(r.get("ok") and "melde mich" in r["meldung"], f"Auftrag gestartet: {r}")
    for _ in range(400):
        await asyncio.sleep(0.1)
        x_ = h._code_auftrag_get()
        if x_["status"] != "laeuft" and x_["id"] not in h._code_runs:
            break
    a = h._code_auftrag_get()
    check(a["status"] == "fertig", f"Auftrag fertig ({a['status']} {a.get('fehler', '')})")
    check(a["plan"] == ["Funktion finden", "Fehler beheben", "Testen"], "Plan gespeichert")
    check("return (a + b)" in (root / "rechner.py").read_text("utf-8"), "Datei vom Agenten geändert")
    check(any(not s["ok"] and "pip install" in s["kurz"] for s in a["schritte"]), "nicht erlaubter Befehl im Auftrag abgewiesen")
    check(a.get("tests", {}).get("ok") is True, f"Tests danach grün: {a.get('tests')}")
    check("rechner.py" in a.get("diffstat", ""), "Diff-Statistik im Ergebnis")
    check(a.get("pruefung", "").startswith("Keine Sicherheitslücken"), "Sicherheits-Blick nach dem Auftrag")
    check(pushes and "fertig" in pushes[-1][0] and pushes[-1][1].get("kind") == "code", "Push mit Ergebnis")
    check(h._q("SELECT id FROM facts WHERE ref=?", (f"code:auftrag:{a['id']}",), one=True), "Auftrag im Gehirn")
    check(all(c["external"] for c in ki_calls), "auto = KI-Reihenfolge (extern erlaubt)")

    # ---- Review, Datenschutz lokal ----
    ki_calls.clear()
    h.code_cfg_set(ki="lokal")
    rv = await h.TOOLS["code_pruefen"]["fn"]({"art": "review"}, {"dev": "t"})
    check(rv.get("ergebnis", "").startswith("rechner.py:2"), "Review der offenen Änderungen")
    check(ki_calls and not any(c["external"] for c in ki_calls), "nur lokal: keine externe KI")
    h.code_cfg_set(ki="auto")
    check(h._code_art("finde sicherheitslücken") == "sicherheit" and h._code_art("erklär mir das") == "erklaeren", "Prüf-Art erkannt")

    # ---- Sprache ----
    s = await h.phase2_intent("zeig mir die Änderungen", "handy")
    check(s and s.get("handled") and "rechner.py" in s["display"], "Sprache: Änderungen zeigen")
    s = await h.phase2_intent("Wie weit ist der Programmier-Auftrag?", "handy")
    check(s and s.get("handled") and "fertig" in s["say"], "Sprache: Stand des Auftrags")
    s = await h.phase2_intent("Öffne Programmieren", "handy")
    check(s and (s.get("show") or {}).get("url") == "/j/code/fenster", "Sprache: Fenster öffnen")

    # ---- Rückgängig + zurückholen ----
    m = await h.code_rueckgaengig()
    check("nicht weg" in m and "return a - b" in (root / "rechner.py").read_text("utf-8"), f"Rückgängig (stash): {m}")
    m = await h.code_rueckgaengig(wiederherstellen=True)
    check("return (a + b)" in (root / "rechner.py").read_text("utf-8"), "Zurückgeholt")

    # ---- Pull Request: ohne Repo verweigert ----
    try:
        await h.code_pr("", "Test")
        check(False, "PR ohne GitHub-Repo verweigert")
    except RuntimeError as exc:
        check("kein GitHub-Repository" in str(exc), "PR ohne GitHub-Repo verweigert")
    try:
        h._code_repo_ok("fremder/repo")
        check(False, "fremdes Repo gesperrt")
    except RuntimeError:
        check(True, "fremdes Repo gesperrt")
    check(h._code_repo_ok("WeatherNow") == h.REPO.split("/")[0] + "/WeatherNow", "eigenes Repo ohne Besitzer")

    # ---- Prompt + Bereich ----
    check("PROGRAMMIEREN" in h._agent2_system("Basis", "t", "behebe den bug in meinem repo"), "Programmier-Regeln im Prompt")
    check(any(b[0] == "code" for b in h.TOOL_BEREICHE), "Werkzeug-Bereich Programmieren")

    # ---- HTTP + MCP ----
    from fastapi.testclient import TestClient
    c = TestClient(h.app)
    j = c.get("/j/code/stand").json()
    check(j["aktiv"] == "mein-rechner" and "rechner.py" in j["diff"]["stat"], "Fenster-Daten")
    check("Programmieren" in c.get("/j/code/fenster").text, "Fenster-Seite")
    init = c.post("/j/code/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}).json()
    check(init["result"]["serverInfo"]["name"] == "jarvis-programmieren", "MCP initialize")
    check(c.post("/j/code/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202, "MCP Benachrichtigung")
    tl = c.post("/j/code/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()["result"]["tools"]
    names = {t["name"] for t in tl}
    check({"code_lesen", "code_aendern", "code_tests"} <= names and "code_pr" not in names and "code_befehl" not in names,
          f"MCP-Werkzeuge ohne PR/Befehl: {sorted(names)}")
    cr = c.post("/j/code/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                     "params": {"name": "code_lesen", "arguments": {"was": "suchen", "muster": "addiere"}}}).json()
    check("rechner.py:1" in cr["result"]["content"][0]["text"] and not cr["result"]["isError"], "MCP tools/call")
    cr = c.post("/j/code/mcp", json={"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                     "params": {"name": "code_lesen", "arguments": {"was": "lesen", "pfad": ".env"}}}).json()
    check(cr["result"]["isError"], "MCP: Geheimnis-Datei gesperrt")


asyncio.run(main())
shutil.rmtree(tmp, ignore_errors=True)
print("\nFEHLER:" if fehler else "\nAlles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
