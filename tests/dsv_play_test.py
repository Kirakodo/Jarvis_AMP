"""Google Play in Jarvis (28.12.): neue Version, Prüfstand und Tester werden je einmal gemeldet, erster Lauf bleibt still,
Fragen per Sprache, Zeilen im Fenster App-Systeme. Kein Netz nötig. Aufruf: python tests/dsv_play_test.py
"""
import copy
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-play-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = 0
gesagt = []


def check(ok, name):
    global fehler
    print(("OK    " if ok else "FEHLT ") + name)
    fehler += 0 if ok else 1


def play(tester=8, versionen=(("1.0.5", 5, "PUBLISHED"),), zeit=1, **kw):
    p = {"paket": "de.x.app", "tester": tester, "soll": 12, "tester_stand": "2026-12-28", "tag": 0, "tage": 14, "frei": "", "voll": False,
         "google_zeit": zeit, "google_fehler": "",
         "spuren": [{"key": "alpha", "name": "Geschlossener Test", "versionen": [{"name": n, "code": c, "stand": s, "text": "Text " + s} for n, c, s in versionen]}] if versionen else []}
    return {**p, **kw}


def lauf(p):
    gesagt.clear()
    apps = [{"id": "app", "name": "ChallengeMe", "play": p}, {"id": "en", "name": "ChallengeMe (EN)", "play": copy.deepcopy(p)}, {"id": "ohne", "name": "Blog"}]
    h._dsv_store("d", {"apps": apps})
    h._dsv_play_melden("d")
    return list(gesagt)


h._db_init()
h._sys_init()
h.announce = lambda t, *a, **k: gesagt.append((t, k.get("source"), k.get("push_too")))
V5, V6 = ("1.0.5", 5, "PUBLISHED"), "1.0.6"
check(lauf(play()) == [], "erster Lauf merkt sich nur den Stand")
check(lauf(play()) == [], "gleicher Stand: nichts")
r = lauf(play(versionen=((V6, 6, "IN_REVIEW"), V5)))
check(r == [("ChallengeMe: Version 1.0.6 ist bei Google in Prüfung (Geschlossener Test).", "Google Play", True)], f"neue Version, nur einmal trotz EN-Eintrag: {r}")
check(lauf(play(versionen=((V6, 6, "IN_REVIEW"), V5))) == [], "danach Ruhe")
check(lauf(play(versionen=(), zeit=0, google_fehler="Google ist nicht erreichbar.")) == [], "Google weg: keine Meldung")
r = lauf(play(versionen=((V6, 6, "PUBLISHED"),)))
check(len(r) == 1 and "1.0.6 ist veröffentlicht" in r[0][0], f"veröffentlicht: {r}")
r = lauf(play(tester=9, versionen=((V6, 6, "PUBLISHED"),)))
check([x[0] for x in r] == ["ChallengeMe: 1 neuer Tester, jetzt 9 von 12."], f"ein Tester: {r}")
r = lauf(play(tester=12, versionen=((V6, 6, "PUBLISHED"),)))
check([x[0] for x in r] == ["ChallengeMe: 3 neue Tester, jetzt 12 von 12. Das sind genug."], f"genug: {r}")
r = lauf(play(tester=12, versionen=((V6, 6, "PUBLISHED"),), voll=True, tag=14))
check(len(r) == 1 and "14 Tage mit genug Testern geschafft" in r[0][0], f"14 Tage: {r}")
r = lauf(play(tester=11, versionen=((V6, 6, "PUBLISHED"),)))
check(len(r) == 1 and "ur noch 11 von 12" in r[0][0], f"wieder zu wenige: {r}")
r = lauf(play(tester=11, versionen=(("1.0.7", 7, "NOT_APPROVED"), (V6, 6, "PUBLISHED"))))
check(len(r) == 1 and "abgelehnt" in r[0][0], f"abgelehnt: {r}")

s = h._gplay_intent("wie viele tester hat challenge me?")
check(bool(s) and s.startswith("ChallengeMe: 11 von 12 Testern (Stand 28.12.2026)") and "(EN)" not in s, f"Frage: {s}")
for t in ("was macht google play?", "wie ist der stand bei google play?", "gibt es was neues im play store?", "sind genug tester angemeldet?", "ist challengeme im play store veröffentlicht?"):
    check(bool(h._gplay_intent(t)), f"versteht: {t}")
for t in ("öffne den play store", "schalte google play für handy 2 ein", "läuft challengeme?", "spiele musik", "installiere die neue version aus dem play store"):
    check(h._gplay_intent(t) is None, f"greift nicht: {t}")

item = h._dsv_item({"id": "d"}, h._dsv_cache["d"]["apps"][0])
check(["Tester", "11 von 12", "pending"] in item["play"] and any(z[2] == "bad" for z in item["play"]), f"Zeilen: {item['play']}")
check(h._dsv_item({"id": "d"}, h._dsv_cache["d"]["apps"][2])["play"] == [], "App ohne Play Store: keine Zeile")
prod = play(tester=None)
prod["spuren"][0].update(key="production", name="Produktion")
check(h._gplay_say("X", prod).startswith("X: Ist in Produktion veröffentlicht"), h._gplay_say("X", prod))
check("play" in h.PUSH_KINDS and "push_k_play" in h.PLAIN_FIELDS, "eigener Schalter für Benachrichtigungen")
print("FEHLER:" if fehler else "ALLES OK", fehler or "")
os._exit(1 if fehler else 0)
