"""Versionsnummern (Sven 18.12.): Jarvis X.Y.N statt Commit-Kürzel. Prüft: Tags vX.Y.N -> Nummer je Stand (auch
gekürzter SHA, Platte als Zwischenspeicher), ohne Tag bleibt das Kürzel, /update/status liefert current/latest weiter
als Kürzel (für ältere HUDs) plus *_name, Changelog hängt Nummern an Versionen und Einträge, version.sh zählt richtig.
Ohne Netz (Attrappen). Aufruf: python tests/versionen_test.py
"""
import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-ver-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "JARVIS_HUD_PASSWORD": "x", "JARVIS_EVENT_LOG": str(tmp / "events.log")})
os.chdir(tmp)
sys.path.insert(0, str(tmp))

import hud_server as h  # noqa: E402
import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

L = asyncio.new_event_loop()
fehler = []


def run(coro):
    return L.run_until_complete(coro)


def check(ok, msg):
    print(("OK   " if ok else "FEHLER ") + msg)
    if not ok:
        fehler.append(msg)


def sha(i):
    return f"{i:02x}" * 20


# 1) Tags von GitHub (Attrappe): v2.0.0 .. v2.0.2, dazu fremde Tags, die nicht zählen
refs = [{"ref": f"refs/tags/v2.0.{i}", "object": {"sha": sha(10 + i), "type": "commit"}} for i in range(3)]
refs += [{"ref": "refs/tags/ha-v1.3.0", "object": {"sha": sha(50)}}, {"ref": "refs/tags/v2.0", "object": {"sha": sha(51)}}]
calls = []


class FakeClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, **k):
        calls.append(url)
        if "matching-refs/tags/v" in url:
            return httpx.Response(200, json=refs, request=httpx.Request("GET", url))
        if url.endswith("/commits/main"):
            return httpx.Response(200, text=sha(12), request=httpx.Request("GET", url))
        return httpx.Response(404, request=httpx.Request("GET", url))


h.httpx.AsyncClient = FakeClient
run(h._vtags_refresh())
check(h._vname(sha(11)) == "2.0.1", f"Stand -> Nummer: {h._vname(sha(11))}")
check(h._vname(sha(11)[:7]) == "2.0.1", "auch mit gekürztem Stand")
check(h._vname(sha(50)) == sha(50)[:7] and h._vname(sha(51)) == sha(51)[:7], "ha-v1.3.0 / v2.0 zählen nicht, Kürzel bleibt")
check(h._vname("") == "" and h._vlabel(sha(12)) == "Version 2.0.2" and h._vlabel(sha(99)) == f"Stand {sha(99)[:7]}", "Texte: Version …/Stand …")
check((tmp / "data" / "version_tags.json").is_file(), "Tags auf der Platte gemerkt")
n = len(calls)
run(h._vtags_refresh())
check(len(calls) == n, "nicht öfter als alle 5 Min bei GitHub fragen")
h._vtags.update(map=None, t=0.0)
h._vtags["t"] = h.time.time()  # „offline“: nur die Platte
check(h._vname(sha(10)) == "2.0.0", "nach Neustart ohne Netz von der Platte")

# 1b) neuer Stand auf main ohne Nummer: sofort nachfragen (nicht erst nach 5 Min), dann höchstens alle 2 Min
refs.append({"ref": "refs/tags/v2.0.3", "object": {"sha": sha(13), "type": "commit"}})
h._vtags["t"] = h.time.time()
run(h._vtags_refresh(sha(13)))
check(h._vname(sha(13)) == "2.0.3", f"neuer Stand sofort mit Nummer: {h._vname(sha(13))}")
n = len(calls)
run(h._vtags_refresh(sha(14)))
run(h._vtags_refresh(sha(14)))
check(len(calls) == n + 1, "ohne Tag: nur einmal sofort, dann Pause")

# 2) /update/status: Kürzel bleiben (UPDALL in älteren HUDs vergleicht sie), Nummern zusätzlich
vf = tmp / "VERSION"
vf.write_text(sha(11), encoding="ascii")
h.VERSION_FILE = vf
h._latest.update(sha=sha(12), t=h.time.time())
with TestClient(h.app) as cl:
    j = cl.get("/update/status", auth=("jarvis", "x")).json()
    check(j["current"] == sha(11)[:7] and j["latest"] == sha(12)[:7], "current/latest weiter als Kürzel")
    check(j.get("current_name") == "2.0.1" and j.get("latest_name") == "2.0.2" and j["available"], f"Nummern dabei: {j.get('current_name')} -> {j.get('latest_name')}")
    j = cl.get("/j/status", auth=("jarvis", "x")).json()
    check(j.get("version") == "2.0.1", f"/j/status zeigt Nummer: {j.get('version')}")
    j = cl.get("/j/ha/assist", auth=("jarvis", "x")).json()
    check(j.get("version") == "2.0.1", "HA-Verbindungstest zeigt Nummer")

# 3) Changelog: Nummern an Versionen und Einträgen
commits = [{"sha": sha(12 - i), "title": f"Änderung {i}", "pr": 0, "points": [], "date": "2026-12-18T10:00:00Z"} for i in range(4)]


async def fake_commits(force=False):
    return commits
h._chl_commits = fake_commits
d = run(h.changelog_data())
check(d.get("current_name") == "2.0.1" and d.get("latest_name") == "2.0.2", "Changelog: current_name/latest_name")
neu = d["versions"][0]
check(neu["art"] == "neu" and neu.get("version") == "2.0.2" and "Version 2.0.2" in neu["label"], f"„Noch nicht installiert“ mit Nummer: {neu['label']}")
check(neu["items"][0].get("version") == "2.0.2", "Eintrag trägt seine Nummer")
alt = [c for v in d["versions"] for c in v["items"] if c["sha"] == sha(9)]
check(alt and "version" not in alt[0], "Stand ohne Tag bleibt ohne Nummer")
check(all("version" not in c for c in commits), "Zwischenspeicher der Commits nicht verändert")

# 4) .github/scripts/version.sh in einem Wegwerf-Repo
g = tmp / "repo"
g.mkdir()
env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def git(*a):
    subprocess.run(["git", *a], cwd=g, check=True, env=env, capture_output=True)


git("init", "-q")
(g / "a").write_text("1")
git("add", "."); git("commit", "-qm", "alt")
(g / "version-basis.txt").write_text("2.0\n")
git("add", "."); git("commit", "-qm", "Version 2.0")
sh = str(ROOT / ".github" / "scripts" / "version.sh")
BASH = "bash"
if os.name == "nt":  # "bash" wäre dort WSL: Git-Bash neben git.exe nehmen (wie in GitHub Actions)
    gitexe = Path(shutil.which("git") or "")
    for cand in (gitexe.parent.parent / "bin" / "bash.exe", gitexe.parent / "bash.exe"):
        if cand.is_file():
            BASH = str(cand)
            break


def ver():
    return subprocess.run([BASH, sh], cwd=g, capture_output=True, text=True, env=env).stdout.strip()


check(ver() == "2.0.0", f"Merge mit neuer version-basis.txt = 2.0.0 ({ver()})")
for i in range(3):
    (g / "a").write_text(str(i + 5))
    git("commit", "-qam", f"m{i}")
check(ver() == "2.0.3", f"jeder weitere Merge +1 ({ver()})")
(g / "version-basis.txt").write_text("2.1\n")
git("commit", "-qam", "2.1")
check(ver() == "2.1.0", f"neue X.Y fängt bei 0 an ({ver()})")

# 5) Testzweige (Sven 19.12. "Versionsnummer verstellt"): Nummer für einen bestimmten Stand (Abzweig von main),
#    und nur main füllt das App-Release "android-app" (Testbauten in "android-app-test" mit "-test").
abzweig = subprocess.run(["git", "rev-parse", "HEAD"], cwd=g, capture_output=True, text=True, env=env).stdout.strip()
for i in range(4):
    (g / "a").write_text(f"zweig{i}")
    git("commit", "-qam", f"z{i}")
v_rev = subprocess.run([BASH, sh, abzweig], cwd=g, capture_output=True, text=True, env=env).stdout.strip()
check(v_rev == "2.1.0", f"version.sh <Stand> zählt nur bis zu diesem Stand ({v_rev}, HEAD wäre {ver()})")
wf = (ROOT / ".github" / "workflows" / "android-app.yml").read_text(encoding="utf-8")
check('if [ "$GITHUB_REF" = "refs/heads/main" ]' in wf and "REL=android-app-test" in wf and '-test"' in wf,
      "android-app.yml: Testzweige gehen ins Release android-app-test mit Nummer X.Y.N-test")
check('gh release upload android-app ' not in wf and '"$APP_RELEASE"' in wf, "android-app.yml: kein fester Upload nach android-app mehr")
check(h._ver_tuple("2.0.33-test") == (2, 0, 33) and h._ver_tuple("2.0.38") > h._ver_tuple("2.0.37-test"),
      "Testbau-Nummer zählt nie höher als die nächste echte App")

shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
