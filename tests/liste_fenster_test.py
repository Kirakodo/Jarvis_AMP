"""Lange Listen gehören ins Fenster, nicht als Textblock in den Chat (Sven, 27.12.: „zeig deine Verbesserungen“ -> 26 Einträge).

Prüft /j/intent wie das HUD (mit tz) und wie Geräte ohne Fenster (SMS, Telefon, Discord, Home Assistant: ohne tz).
Aufruf: python tests/liste_fenster_test.py
"""
import asyncio
import os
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
tmp = Path(tempfile.mkdtemp(prefix="hud-liste-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


for f in ("_db_init", "_notes_init", "_listen_init", "_p3_init", "_as_init", "_thoughts_init", "_agk_init", "_geist_init"):
    getattr(h, f)()
c = TestClient(h.app)


def hud(text):
    return c.post("/j/intent", json={"text": text, "tz": "Europe/Berlin"}, headers={"X-Jarvis-Device": "pc-1"}).json()


def ohne(text, dev="sms"):
    return c.post("/j/intent", json={"text": text}, headers={"X-Jarvis-Device": dev}).json()


# 1. Genau Svens Fall
r = hud("zeig deine Verbesserungen")
check(r["handled"] and not r.get("show"), "keine Vorschläge: kein leeres Fenster")
lang = "Gibt ‚einstellung‘ den Fehler ‚Nicht eindeutig‘ zurück, zeige Sven die Kandidaten und frage, welche Einstellung er wirklich gemeint hat, bevor etwas geändert wird."
for i in range(26):
    h._q("INSERT INTO geist_vorschlag(ts, titel, art, text, grund) VALUES(?, ?, 'regel', ?, '')", (time.time(), f"Vorschlag Nr {i + 1}", lang))
for satz in ("zeig deine Verbesserungen", "Welche Verbesserungen hast du?"):
    r = hud(satz)
    check((r.get("show") or {}).get("url") == "/j/geist/fenster#vorschlaege", f"„{satz}“ öffnet das Fenster: {r.get('show')}")
    check(len(r["display"]) < 200 and "26" in r["display"] and r["say"] == r["display"] and "kurz" not in r, f"Chat nur kurz: {r['display']}")
r = ohne("zeig deine Verbesserungen")
check("26. Vorschlag Nr 26" in r["say"] and "kurz" not in r, "SMS/Telefon/Discord bekommen weiter die ganze Liste")
check("bevor etwas." not in r["say"] and " …" in r["say"], "gekürzt an der Wortgrenze mit …, nicht mitten im Satz")
j = c.get("/j/geist").json()
check(len(j["offen"]) == 26 and j["offen"][0]["titel"] == "Vorschlag Nr 1" and j["offen"][0]["text"] == lang, "Fenster: alle offenen, ganzer Text, Reihenfolge wie per Sprache")
r = hud("Vorschlag 99 annehmen")
check(len(r["say"]) < 200 and "26" in r["say"], f"falsche Nummer: keine Textwand: {r['say']}")
r = asyncio.run(h._t_geist_verbessern({"aktion": "liste"}, {"dev": "pc-1"}))
check(r["_client"]["show"]["url"].endswith("#vorschlaege"), "auch über die KI (Werkzeug) öffnet sich das Fenster")

# 2. Ähnliche Befehle, echt über die Kette
for t in ("Bei Lampen zuerst den Raum in Home Assistant suchen und nicht raten", "Repository immer als besitzer/name angeben, sonst scheitert der Auftrag",
          "Dateinamen vor dem Öffnen mit der Dokumentsuche prüfen", "Mail-Konten nur einmal je Gespräch abfragen und das Ergebnis behalten",
          "Google-Listen erst auflisten, danach gezielt eine davon öffnen", "Fehlt der Empfänger, vor dem Schreiben der Nachricht nachfragen",
          "Beim Drucken zuerst die Temperatur des Druckbetts kontrollieren"):
    h._q("INSERT INTO agent_erfahrung(ts, text, aktiv) VALUES(?, ?, 1)", (time.time(), t))
satz = next((s for s in ("Was hast du gelernt?", "Zeig deine Erfahrungen", "Was hast du aus Fehlern gelernt?") if hud(s).get("handled")), "")
r = hud(satz) if satz else {}
check((r.get("show") or {}).get("type") == "text" and len(r.get("display", "")) < 200, f"„{satz}“ -> Fenster: {str(r)[:200]}")

# 3. Regel für jeden Befehl
F = h.liste_ins_fenster
nummern = "Das sind sie: " + " ".join(f"{i}. Eintrag {i} mit etwas mehr Text, damit es wirklich lang wird und stört." for i in range(1, 9)) + " Sag „Eintrag 1 öffnen“."
r = F({"handled": True, "say": nummern, "display": nummern}, "Was gibt es?")
check(r["display"] == "Das sind sie. Die ganze Liste steht im Fenster." and r["say"] == r["display"], f"nummeriert im Fließtext: {r['display']}")
check(r["show"]["text"].count("\n") >= 9 and "\n8. Eintrag 8" in r["show"]["text"] and r["show"]["text"].endswith("\n\nSag „Eintrag 1 öffnen“."), "im Fenster eine Zeile je Eintrag, Schluss getrennt")
zeilen = "Aufgaben:\n" + "\n".join(f"- Aufgabe {i} erledigen und danach dem Team Bescheid geben, dass sie fertig ist" for i in range(8))
check(F({"handled": True, "say": zeilen}, "Welche Aufgaben habe ich?").get("show"), "Liste mit Strichen")
blank = "Stand der Server:\n" + "\n".join(f"Server {i}: läuft seit {i} Tagen, Prozessor ruhig, Speicher zur Hälfte belegt, keine Fehler" for i in range(8))
check(F({"handled": True, "say": blank}, "Wie geht es den Servern?")["show"]["text"].count("\n") >= 8, "Zeilen ohne Striche")
semi = "Diese Geräte kenne ich: " + "; ".join(f"Gerät {i} im Raum {i}, zuletzt heute Morgen gesehen und erreichbar" for i in range(9))
check(F({"handled": True, "say": semi}, "Welche Geräte kennst du?").get("show"), "Aufzählung mit Semikolon")
r = F({"handled": True, "say": zeilen}, "Lies mir meine Aufgaben vor")
check(r["say"] == zeilen and len(r["display"]) < 200, "„Lies … vor“ liest weiter alles vor")
r = F({"handled": True, "say": zeilen, "show": {"type": "text", "title": "x", "text": zeilen}}, "Zeig meine Aufgaben")
check(len(r["display"]) < 200, "stand schon im Fenster: nicht noch einmal komplett im Chat")

# 4. Bleibt, wie es war
for was, r0, t in (
        ("kurze Liste", {"handled": True, "say": "Einkauf: 1. Milch 2. Brot 3. Käse 4. Eier 5. Salz"}, "Was steht auf der Einkaufsliste?"),
        ("langer Text ohne Liste", {"handled": True, "say": "Am 3. Mai war es schön. " * 30}, "Wie war es?"),
        ("Rückfrage", {"handled": True, "say": nummern, "confirm": {"id": 1}}, "Zeig alles"),
        ("eigenes Fenster", {"handled": True, "say": nummern, "amp": {"tab": "x"}}, "Zeig AMP"),
        ("eigene Webseite", {"handled": True, "say": nummern, "show": {"type": "web", "url": "/j/x"}}, "Zeig x"),
        ("nicht zuständig", {"handled": False}, "Zeig x")):
    check(F(dict(r0), t) == r0, f"unverändert: {was}")


# 5. Gespräch mit der KI: „Zeig mir eine Liste …“
async def ki():
    async def fake(convo, ctx, stream=True):
        yield {"t": "done", "text": zeilen, "client": {}}
    h._liste_prev_agent_events = fake
    return [[e async for e in h.agent_events([], {"dev": "pc-1", "origin": "gespräch", "text": t})][-1] for t in ("Zeig mir alle Aufgaben", "Was meinst du dazu?")]

a, b = asyncio.run(ki())
check(a["client"]["show"]["text"] == zeilen and a["text"] == zeilen, "KI-Antwort auf „Zeig …“: Liste auch als Fenster")
check(not b["client"], "normale KI-Antwort: kein Fenster")

print("\nFEHLER:" if fehler else "\nAlles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
