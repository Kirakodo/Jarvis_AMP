"""Nachrichten für den Nutzer schreiben: Rückmeldungen erkennen, seine Aussagen gelten, Verworfenes kommt nicht wieder, neuestes Bild zuerst.
Alle Beispiele sind erfunden, die KI ist nachgebaut, kein Netz. Aufruf: python tests/texte_test.py [andere hud_server.py]
"""
import asyncio
import json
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
tmp = Path(tempfile.mkdtemp(prefix="hud-texte-"))
shutil.copy2(sys.argv[1] if len(sys.argv) > 1 else ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["OPENJARVIS_HOME"] = str(tmp / "daten")
os.environ["HOME"] = os.environ["USERPROFILE"] = str(tmp)
sys.path.insert(0, str(tmp))
os.chdir(tmp)
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler: list[str] = []


def ok(c, m):
    print(("ok   " if c else "FEHLT ") + m, flush=True)
    if not c:
        fehler.append(m)


h._secrets_load = lambda: {"ai_openai_key": "attrappe", "ai_openai_model": "gpt-test"}
SCHREIB: list[str] = []      # Aufträge an den Schreiber
PRUEF: list[str] = []        # Aufträge an den Gegenleser
SONST: list[str] = []
TEXTE: list[str] = []        # was der Schreiber nacheinander liefert
MAENGEL: list[list] = []     # was der Gegenleser nacheinander findet
GUT = "Hallo Tom,\n\nden Rasenmäher habe ich mir nie ausgeliehen, weder letzte Woche noch sonst irgendwann.\n\nBeim Lärm am Sonntag gebe ich dir recht, das nervt mich genauso.\n\nViele Grüße"
AUS = {"ki": False}


async def fake_call(conf, messages, *a):
    if AUS["ki"]:
        h._ai_last_error[conf["provider"]] = "HTTP 401: invalid key"
        return None
    s, u = str(messages[0]["content"]), str(messages[-1]["content"])
    if s.startswith("Du schreibst einen Text"):
        SCHREIB.append(u)
        return TEXTE.pop(0) if TEXTE else GUT
    if s.startswith("Du liest einen Text gegen"):
        PRUEF.append(u)
        return json.dumps({"maengel": MAENGEL.pop(0) if MAENGEL else []})
    SONST.append(u)
    return "Normale Antwort."


async def fake_stream(conf, messages, *a):
    r = await fake_call(conf, messages)
    if r is None:
        raise RuntimeError("HTTP 401: invalid key")
    yield r


async def nichts(*a, **k):
    return []


async def leer(*a, **k):
    return "", []

h._kia_prev_ai_stream, h._kia_prev_ai_call = fake_stream, fake_call
h._ollama_installed_refresh, h.mem_context_hits, h.learn_once = nichts, leer, nichts
h._local_agent_conf = lambda: None
h._ai_off = lambda s: {"lokal"}
LERNEN = {"an": False}
h.agk_cfg = lambda _f=h.agk_cfg: {**_f(), "planen": False, "pruefen": False, "lernen": LERNEN["an"]}
h.ZIEL_PAUSEN = (0.05,)

U = lambda t, *f: {"role": "user", "content": t, **({"files": list(f)} if f else {})}  # noqa: E731
A = lambda t: {"role": "assistant", "content": t}  # noqa: E731
E = lambda t: A(f"Hier ist der Text, Sir:\n\n---\n\n{t}\n\n---")  # noqa: E731
BITTE = "Vormulier mir einen freundlichen Text für Tom mit diesen Punkten\n1. Ich habe seinen Rasenmäher nie ausgeliehen\n2. Beim Lärm am Sonntag stimme ich zu"
ALT = ("Hallo Tom,\n\nja, stimmt, den Rasenmäher hatte ich mir neulich einfach ohne zu fragen genommen.\n\n"
       "Der Lärm am Sonntag ist wirklich nicht schön, da bin ich ganz deiner Meinung.\n\nIch wünsche dir trotzdem noch einen angenehmen Abend im Garten.")


def datei(name, text, status="fertig"):
    p = h.FILES_DIR / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    if text:
        Path(str(p) + ".txt").write_text(text, encoding="utf-8")
    return h._q("INSERT INTO files(ts, name, mime, size, sha, path, status, origin, learned) VALUES(?, ?, 'image/jpeg', 1, ?, ?, ?, 'upload', 1)",
                (time.time(), name, name, str(p), status))


async def chat(c, msgs, dev="handy1"):
    for x in (SCHREIB, PRUEF, SONST):
        x.clear()
    r = await c.post("/j/chat/stream", json={"messages": msgs}, headers={"X-Jarvis-Device": dev})
    if "json" in r.headers["content-type"]:
        return [r.json()]
    return [json.loads(z[6:]) for z in r.text.splitlines() if z.startswith("data: ")]


async def main():
    for f in (h._db_init, h._notes_init, h._listen_init, h._p3_init, h._as_init, h._thoughts_init, h._agk_init):
        f()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=("127.0.0.1", 0)), base_url="http://t", timeout=60) as c:
        async def intent(t):
            return (await c.post("/j/intent", json={"text": t}, headers={"X-Jarvis-Device": "handy1"})).json()

        # 1. „Erinnerung“ im Satz ist kein Befehl, echte Befehle gehen weiter
        for s in ("Die Erinnerung im Text ist zu lang und der Schluss klingt garnicht gut\nAntworte mehr auf seine Nachrichten",
                  "Die Erinnerung an den Sommer klingt im Ganzen etwas kitschig", "Der Wecker im zweiten Satz passt nicht"):
            r = await intent(s)
            ok("Zeit habe ich nicht verstanden" not in str(r) and not r.get("handled"), f"kein Befehl: {s[:50]!r} {str(r)[:80]}")
        for s, w in (("Timer zehn Minuten", "Timer"), ("Erinnere mich in 20 Minuten an den Müll", "erinnere"), ("Welche Erinnerung habe ich", ""), ("Lösche die Erinnerung", "gestoppt"),
                     ("Stell den Wecker auf 7 Uhr", "Wecker"), ("Wecker aus", ""), ("Timer stoppen", "")):
            r = await intent(s)
            ok(r.get("handled") and w in str(r.get("say")), f"Befehl geht weiter: {s} -> {str(r.get('say'))[:60]}")
        geholt = []

        async def news():
            geholt.append(1)
            return "Schlagzeilen"
        h.news_summary = news
        for s, n in (("Antworte mehr auf seine Nachrichten", 0), ("Beachte auch die Nachrichten von Lena", 0), ("Das passt nicht zu den beiden Nachrichten", 0), ("Was gibt es für Nachrichten?", 1),
                     ("Nachrichten von heute", 1), ("Lies mir die Nachrichten der Woche vor", 1)):
            geholt.clear()
            await intent(s)
            ok(len(geholt) == n, f"{'Tagesnachrichten' if n else 'keine Tagesnachrichten'}: {s}")
        it = h._item_new("reminder", time.time() + 900, "Müll", "handy1")
        await intent("Nimm die Erinnerung aus dem Text raus")
        ok(h._q("SELECT state FROM items WHERE id=?", (it["id"],), one=True)["state"] == "active", "echte Erinnerung wird nicht versehentlich gelöscht")
        if len(sys.argv) > 1:
            return

        # 2. Was ist eine Bitte um einen Text, was eine Rückmeldung?
        for s in (BITTE, "Schreib eine Nachricht an meine Vermieterin wegen der Heizung", "Formuliere mir eine Antwort darauf", "Verfasse eine Absage für das Treffen am Freitag",
                  "Was soll ich ihm darauf antworten?", "Antworte bitte auf ihre Nachricht", "Kannst du mir eine Entschuldigung an Tom schreiben", "Ich brauche eine Nachricht an den Hausmeister"):
            ok(h.tx_lage([U(s)]).get("art") == "neu", f"neuer Text: {s[:60]!r}")
        for s in ("Schick eine Nachricht an Tom", "Schreib eine Mail an Tom", "Schreib mir eine Nachricht, wenn die Wäsche fertig ist", "Lies meine Nachrichten vor", "Was gibt es für Nachrichten?",
                  "Schreib ein Python Skript, das Text zählt", "Schreib einen Text", "Antworte mit einem Satz", "Mach das Licht an", "Schreib die Nachricht auf den Fernseher", "Erstelle mir eine Liste mit Rezepten",
                  "Wie wird das Wetter?", "Erstelle einen Fragebogen für die Antwort an Tom", "Schreib den Text in eine Datei"):
            ok(not h.tx_lage([U(s)]), f"kein Text für jemanden: {s!r}")
        v = [U(BITTE), E(ALT)]
        for s, art in (("Der letzte Absatz ist nichts", "aendern"), ("Fast fertig, nur der 2te Absatz ist falsch, den Mäher hatte ich nie", "aendern"),
                       ("Bitte etwas freundlicher", "aendern"), ("Das gefällt mir garnicht, geh auch auf Lena ein", "neufassen"), ("Bitte komplett überarbeiten", "neufassen"),
                       ("Kannst du das kürzer machen? Der Text ist zu lang", "aendern"), ("Schreib das nochmal komplett neu", "neufassen")):
            ok(h.tx_lage([*v, U(s)]).get("art") == art, f"Rückmeldung {art}: {s!r} -> {h.tx_lage([*v, U(s)]).get('art')}")
        for s in ("Danke, passt so", "Perfekt", "Wie wird das Wetter?", "Mach das Licht im Flur an", "Kann ich das so schicken, oder ist der Ton zu hart?", "Erinner mich morgen um 9 daran, die Nachricht zu schicken",
                  "Timer 10 Minuten", "Schick das an Tom"):
            ok(not h.tx_lage([*v, U(s)]), f"gehört nicht zum Text: {s!r}")
        lang = "Dieser Abschnitt erklärt die Sache in Ruhe und ausführlich."
        ok(h.tx_entwurf(E(ALT)["content"]) == ALT and h.tx_entwurf(E(ALT)["content"] + "\n\nEin Hinweis.") == ALT, "Entwurf erkannt")
        ok(not h.tx_entwurf(f"# Teil 1\n{lang}\n\n---\n\n{lang}\n\n---\n\n{lang}") and not h.tx_entwurf(f"Übersicht:\n---\n{lang}\n---\n{lang}\n---\n{lang}"), "Antwort mit Trennlinien ist kein Entwurf")
        ok(not h.tx_lage([U("Wie alt ist der Mond?"), A("Rund 4,5 Milliarden Jahre."), U("Das stimmt nicht")]), "ohne Entwurf kein Schreibweg")
        ok(h.tx_lage([*v, U("Schreib eine Einladung an Lena zum Grillen am Samstag")])["vorgaben"] == ["Schreib eine Einladung an Lena zum Grillen am Samstag"], "neues Thema: alte Vorgaben bleiben draußen")
        ok(len(h.tx_lage([*v, U("Formuliere jetzt eine Antwort dazu")])["vorgaben"]) == 2, "Fortsetzung: alte Vorgaben gelten weiter")
        r = (await c.post("/j/folge", json={"text": "Der letzte Absatz passt nicht", "messages": v})).json()
        ok(r == {"ki": True, "text": True}, f"HUD erfährt es: {r}")

        # 3. Alle Bilder kommen an, sortiert, das neueste ist markiert
        b = {n: datei(f"{n}.jpg", f"Tom (10:{n - 100}): Inhalt{n}") for n in (101, 102, 103, 104, 105, 106)}
        TEXTE[:] = [GUT]
        ev = await chat(c, [U(BITTE, b[104], b[105], b[102], b[101], b[103])])
        fertig = ev[-1]
        pos = [SCHREIB[0].find(f"Inhalt{n}") for n in range(101, 106)]
        ok(min(pos) >= 0 and pos == sorted(pos), f"alle fünf Bilder in der richtigen Reihenfolge: {pos}")
        ok(fertig["t"] == "done" and h.tx_entwurf(fertig["text"]) == GUT and not SONST, f"Entwurf sauber abgegrenzt: {fertig['text'][:80]!r}")
        ok("Soll ich" not in fertig["text"] and not any(e["t"] == "delta" for e in ev), "keine Rückfrage, nichts Halbfertiges wird vorgelesen")
        ok("NEUESTES" not in fertig["text"] and fertig["say"].count("---") == 0, "Vorlesen ohne Trennlinien")
        await chat(c, [U(BITTE, b[101], b[102]), E(GUT), U("Formuliere jetzt eine Antwort dazu", b[106])])
        neu = SCHREIB[0].index("NEUESTES MATERIAL")
        ok(SCHREIB[0].index("Inhalt106") > neu > SCHREIB[0].index("Inhalt101") and "nie ausgeliehen" in SCHREIB[0], "neuestes Bild klar getrennt, frühere Aussagen gelten weiter")
        weg = datei("107.jpg", "", "kein Text")
        h._q("UPDATE files SET path='/gibt/es/nicht' WHERE id=?", (weg,))
        ev = await chat(c, [U(BITTE, weg)])
        ok("nicht lesen: 107.jpg" in ev[-1]["text"], "unlesbares Bild wird gesagt statt geraten")
        spaet = datei("108.jpg", "", "verarbeite")

        async def fertig_lesen():
            await asyncio.sleep(1.5)
            Path(str(h.FILES_DIR / "108.jpg") + ".txt").write_text("Tom: Inhalt108", encoding="utf-8")
            h._q("UPDATE files SET status='fertig' WHERE id=?", (spaet,))
        t = asyncio.create_task(fertig_lesen())
        await chat(c, [U(BITTE, spaet)])
        await t
        ok("Inhalt108" in SCHREIB[0], "wartet, bis das Bild gelesen ist")

        # 4. Gegenlesen: falsches Zugeständnis, Kopie, Rückfrage im Text, Englisch
        TEXTE[:] = [ALT, GUT]
        MAENGEL[:] = [["„ja, stimmt“ gibt zu, was der Nutzer bestreitet"], []]
        ev = await chat(c, [U(BITTE)])
        ok(h.tx_entwurf(ev[-1]["text"]) == GUT and "gibt zu, was der Nutzer bestreitet" in SCHREIB[1] and "nie ausgeliehen" in PRUEF[0], "falsches Zugeständnis wird vor dem Zeigen behoben")
        TEXTE[:] = [ALT, GUT]
        ev = await chat(c, [*v, U("Bitte komplett überarbeiten")])
        ok(ALT[12:60] not in SCHREIB[0] and "früheren Entwurf" in SCHREIB[1] and h.tx_entwurf(ev[-1]["text"]) == GUT, "Verworfenes sieht die KI nicht mehr, Abgeschriebenes fliegt raus")
        TEXTE[:] = [ALT.replace("Abend", "Tag"), GUT]
        ev = await chat(c, [*v, U("Fast fertig, nur der 1. Absatz ist falsch, den Mäher hatte ich nie")])
        ok("DEIN LETZTER ENTWURF" in SCHREIB[0] and len(SCHREIB) == 2 and h.tx_entwurf(ev[-1]["text"]) == GUT, "bemängelter Absatz darf nicht stehen bleiben")
        lage = h.tx_lage([U(BITTE)])
        for t, w in (("Hallo Tom, ich meine nur die Leute, die so things tun, und nicht dich.", "Englisch"), (GUT + "\n\nSir, soll ich noch etwas anpassen?", "Bemerkung"),
                     ("Hallo [Name], den Rasenmäher habe ich nie ausgeliehen.", "Platzhalter"), ("Hallo Tom, das sehe ich anders, Sir, und zwar deutlich.", "Anrede")):
            ok(any(w in m for m in h.tx_maengel(t, lage)), f"erkannt ({w}): {h.tx_maengel(t, lage)}")
        ok(not h.tx_maengel(GUT, lage), f"guter Text ohne Beanstandung: {h.tx_maengel(GUT, lage)}")
        ok(not h.tx_maengel("Hi Tom, I never borrowed the lawnmower.", h.tx_lage([U("Formuliere eine Nachricht an Tom auf Englisch")])), "Englisch, wenn verlangt")
        frage = "Ich weiß gerade nicht mehr, auf welchen der beiden Punkte ich antworten soll, sag es mir."
        t, hin = h.tx_putzen(f"Gewiss, hier ist der Text:\n\n---\n\nHallo Tom,\n\n{frage}\n\n{frage}\n\nBis dann\n\n---\n\nSoll ich noch etwas anpassen?")
        ok(t.count("Punkte") == 1 and t.startswith("Hallo Tom") and t.endswith("Bis dann") and not hin, f"Doppeltes und Drumherum weg: {t!r}")
        ok(h.tx_putzen("Hallo Tom, bis morgen dann.\n\nHINWEIS: Uhrzeit fehlt.") == ("Hallo Tom, bis morgen dann.", "Uhrzeit fehlt."), "Hinweis steht außerhalb des Textes")
        TEXTE[:] = [ALT, ALT, ALT]
        MAENGEL[:] = [["Zugeständnis A"], ["Zugeständnis A"], ["Zugeständnis A"]]
        ev = await chat(c, [U(BITTE)])
        ok(len(SCHREIB) == 3 and "selbst noch einmal drüber" in ev[-1]["text"], "bleibt ein Zweifel, sagt Jarvis es offen und hört nach zwei Versuchen auf")
        MAENGEL.clear()

        # 4b. Zusammen schreiben: Fragen unter dem Text, Antworten, Streichen, Punkte, eine Stelle
        TEXTE[:] = [GUT + "\n\nFRAGEN:\n1. Warst du am Montag im Garten?\n2. Gehört der Eimer dir?"]
        ev = await chat(c, [U(BITTE)])
        mit = ev[-1]["text"]
        ok(h.tx_entwurf(mit) == GUT and h.tx_fragen(mit) == ["Warst du am Montag im Garten?", "Gehört der Eimer dir?"], f"Fragen stehen getrennt unter dem Text: {mit[-110:]!r}")
        g = [U(BITTE), A(mit), U("1. Ja\n2. Nein, der gehört nicht mir")]
        lage = h.tx_lage(g)
        ok(lage.get("art") == "aendern" and "Gehört der Eimer dir?" in lage["vorgaben"][-1] and "gehört nicht mir" in lage["vorgaben"][-1], f"Antworten gehören zu den Fragen: {lage.get('vorgaben')}")
        ok(h.tx_lage([U(BITTE), A(mit), U("Nein")]).get("art") == "aendern", "auch ein kurzes Nein ist eine Antwort")
        g += [E(GUT), U("Nimm die Uhrzeit raus, nicht wieder meine Schwester erwähnen\nLass das mit der Leiter")]
        lage = h.tx_lage(g)
        ok(lage.get("art") == "aendern" and len(lage["vorgaben"]) == 3, "Streichen erkannt")
        m = h.tx_maengel("Hallo Tom,\n\nmeine Schwester war um 18:30 Uhr da und hat die Leiter gesehen, das weißt du.", lage)
        ok(sum("streichen lassen" in x for x in m) == 3, f"Gestrichenes fällt auf: {m}")
        g += [E(GUT), U("Neu vormulieren bitte")]
        ok(h.tx_lage(g).get("art") == "neufassen", "„neu vormulieren“ heißt neu")
        g += [E(GUT), U("Mach es komplett neu\n1. Den Mäher hatte ich nie\n2. Der Lärm nervt")]
        lage = h.tx_lage(g)
        ok(lage.get("art") == "neufassen" and len(lage["vorgaben"]) == 5 and any("Schwester" in x for x in h.tx_maengel("Hallo Tom, frag doch einfach meine Schwester, die weiß es.", lage)), "Gestrichenes bleibt über alle Fassungen draußen")
        ok(h.tx_lage([*g, E(GUT), U("Bitte umformulieren mit dem Eimer und der Leiter")]).get("art") == "aendern", "eine Stelle umformulieren ändert nur diese")
        ok(h._tx_gestrichen(["Nimm die Leiter raus", "Doch, die Leiter wieder rein"]) == [] and h._tx_gestrichen(["Streich den letzten Absatz"]) == [], "wieder Verlangtes und ganze Absätze zählen nicht als gestrichenes Wort")
        ok(not h.tx_lage([*g, E(GUT), U("Super")]), "Lob beendet das Schreiben")

        # 5. Lernen ohne Inhalte, SMS/Home Assistant gehen denselben Weg, ohne KI übernimmt das normale Gespräch
        LERNEN["an"] = True
        alt, gelernt = h._agk_lehre, []

        async def lehre(p):
            gelernt.append(p)
            return "Vorwürfe klar zurückweisen, statt sie halb einzuräumen."
        h._agk_lehre = lehre
        await chat(c, [*v, U("Der erste Absatz ist falsch, das habe ich nie getan")])
        await asyncio.gather(*h._tx_jobs)
        ok(gelernt and "ohne Namen" in gelernt[0] and "Vorwürfe klar zurückweisen" in h._tx_stil(), "Schreibregel gemerkt und beim nächsten Text dabei")
        h._agk_lehre, LERNEN["an"] = alt, False
        r = await h._ha_assist_run("Die Erinnerung im ersten Absatz passt nicht", [*v, U("Die Erinnerung im ersten Absatz passt nicht")])
        ok(h.tx_entwurf(r["text"]) == GUT, f"Home Assistant/SMS/Telefon ebenso: {str(r)[:100]}")
        AUS["ki"] = True
        ev = await chat(c, [U(BITTE)])
        ok(ev[-1]["t"] in ("local", "done") and "---" not in str(ev[-1].get("text")), f"ohne KI kein leerer Entwurf: {str(ev[-1])[:80]}")
        AUS["ki"] = False
        ev = await chat(c, [U("Was ist auf dem Bild zu sehen?", b[101], b[102], b[103], b[104], b[105])])
        ok(ev[-1]["text"] == "Normale Antwort.", "normale Fragen bleiben im normalen Gespräch")
        k = await h._conv_files_ctx([U("alt", b[106]), A("ok"), U("Was steht auf den Bildern?", b[101], b[102], b[103], b[104], b[105])], "Was steht auf den Bildern?")
        ok(all(f"Inhalt{n}" in k for n in range(101, 107)) and k.count("NEUESTE") == 5 and k.count("FRÜHER") == 1, "auch dort alle Bilder, das neueste markiert")


asyncio.run(main())
print("ALLES OK" if not fehler else "FEHLER:\n- " + "\n- ".join(fehler))
os._exit(1 if fehler else 0)
