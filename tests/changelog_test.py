"""Changelog „Was ist neu“ (Sven 17.12.): nach Updates einmal ein Fenster mit allen Änderungen, unter Updates
zwischen Versionen wechseln. Prüft: Commit-Text wird zu Titel/PR/Stichpunkten, installierte Stände werden beim Start
gemerkt, Versionen (noch nicht installiert, installiert, ältere je Tag), "neu seit" einem Stand, Werkzeug changelog
und feste Sätze („Was ist neu?“ ohne Fenster, „Zeig mir den Changelog“ mit Fenster). Ohne Netz (Attrappen).
Aufruf: python tests/changelog_test.py
"""
import asyncio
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
tmp = Path(tempfile.mkdtemp(prefix="hud-chl-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "JARVIS_HUD_PASSWORD": "x", "JARVIS_EVENT_LOG": str(tmp / "events.log")})
os.chdir(tmp)
sys.path.insert(0, str(tmp))

import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

L = asyncio.new_event_loop()


def run(coro):
    return L.run_until_complete(coro)


fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHLER ") + msg)
    if not ok:
        fehler.append(msg)


def sha(i):
    return f"{i:02x}" * 20


# 1) Commit-Text lesen
c = h._chl_parse({"sha": sha(1), "commit": {"committer": {"date": "2026-12-17T20:00:00Z"}, "message":
    "Discord-Musik: ganze Playlist (#296)\n\n- Playlists weiterblättern,\n  fremde melden den Grund\n- Knopf Zurück\n---------\n\n"
    "Claude-Session: https://claude.ai/code/session_x\n\nCo-authored-by: Claude <noreply@anthropic.com>"}})
check(c["title"] == "Discord-Musik: ganze Playlist" and c["pr"] == 296, "Titel ohne (#296), PR-Nummer erkannt")
check(c["points"] == ["Playlists weiterblättern, fremde melden den Grund", "Knopf Zurück"], f"Stichpunkte zusammengefügt, Session/Co-Autor weg: {c['points']}")

# 2) Fake-Liste: 10 Commits, neueste zuerst; 0-2 am 17.12., 3-5 am 16.12., 6-9 am 15.12.
days = ["2026-12-17T18:00:00Z"] * 3 + ["2026-12-16T12:00:00Z"] * 3 + ["2026-12-15T12:00:00Z"] * 4
commits = [{"sha": sha(100 - i), "title": f"Änderung {i}", "pr": 300 - i, "points": [], "date": days[i]} for i in range(10)]


async def fake_commits(force=False):
    return commits
h._chl_commits = fake_commits
h._latest["sha"] = sha(100)

# installierte Stände: erst Commit 7, dann Commit 4, jetzt Commit 2
vf = tmp / "VERSION"
h.VERSION_FILE = vf
for i in (7, 4, 2):
    vf.write_text(sha(100 - i), encoding="ascii")
    h._chl_note_install()
h._chl_note_install()  # gleicher Stand: nicht doppelt
check([x["sha"] for x in h._chl_hist()] == [sha(93), sha(96), sha(98)], "Installierte Stände beim Start gemerkt, nicht doppelt")

d = run(h.changelog_data())
v = d["versions"]
arts = [x["art"] for x in v]
check(arts[0] == "neu" and [c["title"] for c in v[0]["items"]] == ["Änderung 0", "Änderung 1"], "Noch nicht installiert = 0, 1")
check(v[1]["art"] == "installiert" and [c["title"] for c in v[1]["items"]] == ["Änderung 2", "Änderung 3"] and "jetzt" in v[1]["label"]
      and "#298" in v[1]["label"], f"Aktuelle Version = 2, 3 mit „jetzt“ und PR: {v[1]['label']}")
check([c["title"] for c in v[2]["items"]] == ["Änderung 4", "Änderung 5", "Änderung 6"], "Vorige Version = 4-6")
check([c["title"] for c in v[3]["items"]] == ["Änderung 7", "Änderung 8", "Änderung 9"], "Älteste installierte = Rest desselben Tages")
check(len(v) == 4, f"keine doppelten Tages-Gruppen ({len(v)} Versionen)")
allc = [c["sha"] for x in v for c in x["items"]]
check(len(allc) == len(set(allc)) == 10, "Jede Änderung genau einmal")

d = run(h.changelog_data(since=sha(93)[:7]))
check([c["title"] for c in d["new"]] == ["Änderung 2", "Änderung 3", "Änderung 4", "Änderung 5", "Änderung 6"], "„Neu seit“ einem alten Stand")
d = run(h.changelog_data(since=sha(98)))
check(d["new"] == [], "Neu seit dem aktuellen Stand = nichts")

# Mit Versionsnummern (Tags vX.Y.N, PR #310): „neu seit“ stürzte ab (KeyError label -> 500, leeres Fenster 18.12.)
h._vtags["map"] = {sha(98): "2.0.5", sha(96): "2.0.3", sha(93): "2.0.1"}
d = run(h.changelog_data(since=sha(93)[:7]))
check([c["title"] for c in d["new"]][:1] == ["Änderung 2"] and d["new"][0].get("version") == "2.0.5", "„Neu seit“ mit Versionsnummern")
check(any(x.get("version") == "2.0.5" and "2.0.5" in x["label"] for x in d["versions"]), "Versionen tragen die Nummer im Namen")
h._vtags["map"] = {}

# 3) ohne gemerkte Stände (erste Version mit dieser Funktion): ältere je Tag
h.CHL_HIST.unlink()
vf.write_text(sha(97), encoding="ascii")
v = run(h.changelog_data())["versions"]
check([x["art"] for x in v] == ["neu", "tag", "tag"] and [len(x["items"]) for x in v] == [3, 3, 4], f"Ohne Verlauf: je Tag ({[x['label'] for x in v]})")

with TestClient(h.app) as cl:
    # 4) Werkzeug + feste Sätze
    h._chl_note_install()
    r = run(h.tool_run("changelog", {}, {"dev": "t", "origin": "test"}))
    check("Änderung 3" in str(r.get("meldung")), f"Werkzeug liest aktuelle Version vor: {str(r.get('meldung'))[:80]}")
    r = run(h.tool_run("changelog", {"version": "neu"}, {"dev": "t", "origin": "test"}))
    check("Änderung 0" in str(r.get("meldung")), "Werkzeug: version neu")
    r = run(h.tool_run("changelog", {"aktion": "fenster"}, {"dev": "t", "origin": "test"}))
    check((r.get("_client") or {}).get("changelog"), "Werkzeug: Fenster öffnen über _client")
    for s in ("Was ist neu?", "Jarvis, was gibt es neu", "Was hat sich geändert?", "Was kam mit dem letzten Update?", "Lies mir den Changelog vor"):
        check(bool(h._R_CHL_SAY.match(s)), f"Satz ohne Fenster: {s}")
    for s in ("Zeig mir den Changelog", "Öffne das Änderungsprotokoll", "Zeig mir die Neuerungen", "Zeig was neu ist"):
        check(bool(h._R_CHL_WIN.match(s)), f"Satz mit Fenster: {s}")
    for s in ("Was ist neu in der Welt", "Zeig mir die Kamera"):
        check(not h._R_CHL_SAY.match(s) and not h._R_CHL_WIN.match(s), f"kein Changelog: {s}")
    j = run(h.phase2_intent("Zeig mir den Changelog", "t"))
    check(j and j.get("handled") and j.get("changelog"), "Fester Satz öffnet das Fenster (changelog im Ergebnis)")
    j = run(h.phase2_intent("Was ist neu?", "t"))
    check(j and j.get("handled") and "Änderung" in str(j.get("say")) and not j.get("changelog"), "„Was ist neu?“ antwortet ohne Fenster")
    check("changelog" in h._CLIENT_KEYS, "changelog darf ans Gerät")

    j = cl.get("/j/changelog", params={"since": sha(97)}, auth=("jarvis", "x")).json()
    check(j["ok"] and j["current"] == sha(97)[:7] and len(j["versions"]) >= 2 and j["new"] == [], f"GET /j/changelog ({len(j['versions'])} Versionen)")
    h._vtags["map"] = {sha(97): "2.0.4", sha(93): "2.0.1"}
    r = cl.get("/j/changelog", params={"since": sha(93)}, auth=("jarvis", "x"))
    check(r.status_code == 200 and r.json().get("new") and r.json()["new"][0].get("version") == "2.0.4", f"GET /j/changelog?since=… mit Nummern ({r.status_code})")
    _orig = h.changelog_data

    async def _kaputt(*a, **k):
        raise RuntimeError("Test")
    h.changelog_data = _kaputt
    r = cl.get("/j/changelog", params={"since": sha(93)}, auth=("jarvis", "x"))
    check(r.status_code == 200 and r.json().get("ok") is False, f"Fehler im Changelog -> kein 500 ({r.status_code})")
    h.changelog_data = _orig
    h._vtags["map"] = {}

shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
