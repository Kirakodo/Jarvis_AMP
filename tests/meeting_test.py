"""Meeting-Modus: Start per Sprache, Themen erkennen -> Info-Karten, Frage im Meeting, Beenden mit Themen in der Notiz.

KI, Wikipedia und Websuche werden nachgebaut (kein Netz, kein Schlüssel nötig). Aufruf: python tests/meeting_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-meeting-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []
ki = []


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    sys_p, user = messages[0]["content"], messages[-1]["content"]
    ki.append(sys_p[:40])
    if "SACHTHEMA" in sys_p:
        if "FRAGE:" in user:
            return {"text": json.dumps({"themen": [{"thema": "Otto von Bismarck", "suche": "Otto von Bismarck", "art": "wissen"}]}), "source": "test"}
        if "Weltkrieg" in user and "Erster Weltkrieg" not in user.split("LETZTE SÄTZE")[0]:
            return {"text": json.dumps({"themen": [{"thema": "Erster Weltkrieg", "suche": "Erster Weltkrieg", "art": "wissen"}]}), "source": "test"}
        if "Weltmeister" in user:
            return {"text": json.dumps({"themen": [{"thema": "Fußball-Weltmeister", "suche": "Fußball-Weltmeisterschaft", "art": "liste"}]}), "source": "test"}
        return {"text": '{"themen": []}', "source": "test"}
    if "Info-Karte" in sys_p:
        if "art=liste" in user:
            return {"text": json.dumps({"titel": "Fußball-Weltmeister", "kurz": "Alle Weltmeister seit 1930.",
                                        "tabelle": {"spalten": ["Jahr", "Weltmeister"], "zeilen": [["2022", "Argentinien"], ["2018", "Frankreich"], ["2014", "Deutschland"]]}}), "source": "test"}
        thema = user.split("\n")[0].replace("Thema: ", "")
        return {"text": json.dumps({"titel": thema, "kurz": f"Kurz zu {thema}.", "punkte": ["Fakt 1", "Fakt 2"]}), "source": "test"}
    if "Mitschrift eines Gesprächs" in sys_p:
        return {"text": json.dumps({"art": "notizen", "titel": "Geschichtsrunde", "zusammenfassung": "Es ging um Geschichte und Fußball.",
                                    "notizen": ["Weltkrieg besprochen"], "aufgaben": []}), "source": "test"}
    return {"text": "", "source": "test"}


async def fake_wiki(term):
    return {"title": term, "extract": f"{term} ist ein Thema.", "image": "https://upload.wikimedia.org/x.jpg",
            "link": "https://de.wikipedia.org/wiki/" + term.replace(" ", "_")}

h.ai_chat = fake_ai
h._meet_wiki = fake_wiki


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    dev = "testgeraet"

    # Start per Sprache
    r = await h.phase2_intent("Jarvis, starte den Meeting-Modus", dev)
    print("Start:", r.get("say"))
    if not (r and r.get("listen") == "start" and r.get("meeting") and (r.get("show") or {}).get("type") == "meeting"):
        fehler.append(f"Start: {r}")
    row = h._listen_active(dev)
    if not h._meet_is(row):
        fehler.append("Meeting nicht aktiv")

    # Befehle werden im Meeting nur mitgeschrieben
    r = await h.phase2_intent("Mach das Licht im Wohnzimmer aus", dev)
    if not (r.get("listen") == "add" and r.get("silent")):
        fehler.append(f"Befehl im Meeting nicht nur mitgeschrieben: {r}")

    # Erstes Thema
    h._listen_add(dev, "Wir haben gestern im Unterricht über den Ersten Weltkrieg gesprochen und wie er 1914 angefangen hat, "
                       "mit dem Attentat in Sarajevo und den ganzen Bündnissen damals in Europa", "voice")
    for _ in range(50):
        await asyncio.sleep(0.05)
        if not h._meet_busy:
            break
    v = h._listen_view(h._listen_active(dev), full=True)
    titel = [c["titel"] for c in v.get("infos", [])]
    print("Karten nach Thema 1:", titel)
    if titel != ["Erster Weltkrieg"]:
        fehler.append(f"Thema 1: {titel}")
    elif not v["infos"][0].get("link", "").startswith("https://de.wikipedia.org"):
        fehler.append("Wikipedia-Link fehlt")

    # Zu wenig Neues -> keine neue Prüfung
    n = len(ki)
    h._listen_add(dev, "Ja genau.", "voice")
    await asyncio.sleep(0.1)
    if len(ki) != n:
        fehler.append("Prüfung trotz zu wenig neuer Wörter")

    # Zweites Thema (Liste), Wartezeit überspringen
    for k in list(h._meet_last):
        h._meet_last[k] = (0.0, h._meet_last[k][1])
    h._listen_add(dev, "Apropos, wer war eigentlich alles Fußball Weltmeister in den letzten Jahren, ich weiß das gar nicht mehr so genau, "
                       "Deutschland war doch 2014 Weltmeister oder", "voice")
    for _ in range(50):
        await asyncio.sleep(0.05)
        if not h._meet_busy:
            break
    v = h._listen_view(h._listen_active(dev), full=True)
    titel = [c["titel"] for c in v.get("infos", [])]
    print("Karten nach Thema 2:", titel)
    liste = next((c for c in v.get("infos", []) if c["art"] == "liste"), None)
    if not liste or not (liste.get("tabelle") or {}).get("zeilen"):
        fehler.append(f"Weltmeister-Liste fehlt: {titel}")

    # Frage im Meeting
    a = await h._meet_ask(dev, "Wer war Bismarck?")
    print("Frage:", a.get("text"))
    if not (a.get("info") and a["info"]["titel"] == "Otto von Bismarck"):
        fehler.append(f"Frage: {a}")

    # Beenden per Sprache
    r = await h.phase2_intent("Jarvis, Meeting beenden", dev)
    print("Ende:", r.get("say"))
    print(r.get("display"))
    if not (r.get("listen") == "stop" and r.get("meeting") and "Meeting beendet" in r.get("say", "")):
        fehler.append(f"Ende: {r.get('say')}")
    if "Besprochene Themen" not in (r.get("display") or ""):
        fehler.append("Themen fehlen in der Anzeige")
    nid = ((r.get("result") or {}).get("note_ids") or [None])[0]
    note = h._q("SELECT text FROM notes WHERE id=?", (nid,), one=True) if nid else None
    if not note or "Themen: " not in note["text"]:
        fehler.append(f"Themen nicht in der Notiz: {note}")
    if h._listen_active(dev):
        fehler.append("Meeting läuft nach Ende weiter")

    # Normaler Zuhör-Modus bleibt unverändert
    r = await h.phase2_intent("Hör nur zu", dev)
    row = h._listen_active(dev)
    if not row or h._meet_is(row):
        fehler.append("Zuhör-Modus startet nicht normal")
    r = await h.phase2_intent("Zuhören beenden", dev)
    if "Zuhör-Modus beendet" not in r.get("say", ""):
        fehler.append(f"Zuhören Ende: {r.get('say')}")

    # Endpunkte registriert (vor der Auffangseite)
    paths = [getattr(x, "path", "") for x in h.app.router.routes]
    fb = paths.index("/{path:path}") if "/{path:path}" in paths else len(paths)
    for p in ("/j/meeting", "/j/meeting/start", "/j/meeting/ask", "/j/meeting/refresh"):
        if p not in paths or paths.index(p) > fb:
            fehler.append(f"Route {p} fehlt oder hinter der Auffangseite")


asyncio.run(main())
if fehler:
    print("FEHLER:\n  " + "\n  ".join(fehler))
    sys.exit(1)
print("OK")
