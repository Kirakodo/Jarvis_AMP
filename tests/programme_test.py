"""Programme lernen: Abläufe erkennen (ein Programm, mehrere Programme, Zwischendurch-Wechsel), Datenschutz beim Zuschauen (nichts Getipptes, keine
Passwörter, keine Bank), Standard aus, Vormachen, Programme bedienen mit Rückfrage bei heiklen Schritten, Sprache, HTTP, Fenster, Menü.

Mit nachgebautem Windows (Programme als Listen) und Attrappen-KI. Das echte Windows prüft tests/programme_windows_test.py.
Aufruf: python tests/programme_test.py
"""
import asyncio
import json
import os
import random
import re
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
tmp = Path(tempfile.mkdtemp(prefix="hud-prog-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "assets").mkdir()
for f in ("jarvis_clianything.py", "jarvis_programme.py"):
    shutil.copy2(ROOT / "server" / "hud" / "assets" / f, tmp / "assets")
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


M = h._pb_mod()


# ---------------- 1. Abläufe erkennen ----------------
def ev(z, p, n="", k="", t="Button"):
    return {"z": z, "p": p, "a": "taste" if k else "klick", **({"k": k} if k else {"t": t, "n": n, "id": ""})}


RECHNUNG = [("EXCEL", "Kopieren", ""), ("EXCEL", "", "ctrl+c"), ("sevdesk", "Neue Rechnung", ""), ("sevdesk", "", "ctrl+v"), ("sevdesk", "Speichern", "")]
EXPORT = [("FreeCAD", "Datei", ""), ("FreeCAD", "Exportieren", ""), ("FreeCAD", "STL", ""), ("FreeCAD", "Fertig", "")]


def tag(z, *teile, stoer=0, rnd=None):
    out = []
    for ablauf in teile:
        for p, n, k in ablauf:
            z += 4
            out.append(ev(z, p, n, k))
            if rnd and rnd.random() < stoer:  # kurz etwas anderes
                z += 3
                out.append(ev(z, "Discord", f"Kanal {rnd.randint(1, 99)}"))
        z += 20
    return out


def erkennung():
    r = random.Random(4)
    log = [e for i in range(4) for e in tag(i * 5000, RECHNUNG)]
    a = M.ablaeufe(log)
    check(a and a[0]["programme"] == ["EXCEL", "sevdesk"] and len(a[0]["schritte"]) == 5, f"Ablauf über zwei Programme als EIN Ablauf ({[(x['programme'], len(x['schritte']), x['mal']) for x in a]})")
    log = [e for i in range(5) for e in tag(i * 5000, RECHNUNG, stoer=0.6, rnd=r)]
    a = M.ablaeufe(log)
    ok = [x for x in a if set(x["programme"]) == {"EXCEL", "sevdesk"} and len(x["schritte"]) == 5]
    check(ok and ok[0]["mal"] == 5, f"derselbe Ablauf trotz Zwischendurch-Wechseln zu Discord ({[(x['programme'], x['mal']) for x in a]})")
    check(not any("Discord" in x["programme"] for x in a), "das Zwischendurch gehört nicht zum Ablauf")
    log = [e for i in range(4) for e in tag(i * 5000, EXPORT, stoer=0.5, rnd=r)]
    a = M.ablaeufe(log)
    check(len(a) == 1 and a[0]["programme"] == ["FreeCAD"] and [s["n"] for s in a[0]["schritte"]] == ["Datei", "Exportieren", "STL", "Fertig"], "Gelerntes landet beim richtigen Programm")
    log = [e for i in range(4) for e in tag(i * 5000, EXPORT, RECHNUNG)]
    a = M.ablaeufe(log)
    check({tuple(x["programme"]) for x in a} >= {("FreeCAD",)} or any(set(x["programme"]) >= {"FreeCAD", "EXCEL", "sevdesk"} for x in a), "mehrere Abläufe hintereinander")
    check(not M.ablaeufe([e for i in range(2) for e in tag(i * 5000, EXPORT)]), "zweimal ist noch kein Ablauf")
    check(not M.ablaeufe([ev(i * 7, f"P{r.randint(1, 5)}", f"K{r.randint(1, 60)}") for i in range(3000)]), "zufälliges Klicken wird kein Ablauf")
    t = time.time()
    M.ablaeufe([ev(i * 7, f"P{r.randint(1, 6)}", f"K{r.randint(1, 25)}") for i in range(20000)])
    check(time.time() - t < 40, f"14 volle Tage in {time.time() - t:.1f} s ausgewertet")


# ---------------- 2. Nachgebautes Windows ----------------
class Win:
    def __init__(self):
        self.apps = {1: {"exe": "Kasse", "titel": "Kasse 3000", "el": [("Edit", "Kunde", "kunde"), ("Button", "Speichern", "ok"), ("Button", "Löschen", "del"), ("ListItem", "Mail von Oma", "")]},
                     2: {"exe": "chrome", "titel": "Sparkasse Online-Banking", "el": [("Button", "Überweisung", "")]},
                     3: {"exe": "WindowsTerminal", "titel": "Eingabe", "el": [("Edit", "x", "")]}}
        self.vorn, self.werte, self.log, self.q, self.unter, self.pw, self.ruhe = 1, {}, [], [], None, False, 9.0

    def _f(self, h_):
        return {"h": h_, "titel": self.apps[h_]["titel"], "exe": self.apps[h_]["exe"], "pid": h_}

    def vordergrund(self):
        return self._f(self.vorn)

    def fenster(self):
        return [self._f(x) for x in self.apps]

    def nach_vorn(self, h_):
        self.vorn = h_
        return True

    def letzte_eingabe(self):
        return self.ruhe

    def lesen(self, h_, n=400):
        return {"pw": self.pw, "elemente": [{"i": i, "t": t, "n": n_, "id": d, "an": True, "pw": False, "w": self.werte.get(n_, "")} for i, (t, n_, d) in enumerate(self.apps[h_]["el"])]}

    def tun(self, i, was, name, text=""):
        assert self.apps[self.vorn]["el"][i][1] == name
        self.log.append((was, name, text))
        if was == "text":
            self.werte[name] = text
        return {"ok": True}

    def taste(self, k):
        self.log.append(("taste", k, ""))

    def ereignisse(self):
        if not self.q:
            return []
        e = self.q.pop(0)
        if callable(e):
            e()
            return []
        if isinstance(e, tuple):
            self.gleich = dict(zip(("t", "n", "id"), e), pw=len(e) > 3)
            return ["klick"]
        return [e]

    def punkt(self):
        self.unter = self.gleich
        return self.unter

    def feldwert(self):
        return self.werte.get((self.unter or {}).get("n"), "")

    def fokus(self):
        return {"pw": False}


W = Win()
P = M.Programme(tmp / "pc", lambda: W)
h._pb_obj[1] = P


def zuschauen(*was, warte=3.0):
    W.q[:] = list(was)
    t = time.time()
    while W.q and time.time() - t < warte:
        time.sleep(0.02)
    time.sleep(0.08)


def datei():
    f = tmp / "pc" / "ereignisse.jsonl"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def beobachten():
    check(P.stand()["an"] is False and P.faden is None, "nach dem Update: Lernen ist AUS, nichts läuft")
    P.start()
    check(P.faden is None, "ohne Einschalten startet kein Zuschauen")
    P.schalten(True)
    time.sleep(0.2)
    W.vorn = 1
    zuschauen(("Button", "Speichern", "ok"), "ctrl+s", ("ListItem", "Mail von Oma", ""), ("Edit", "IBAN DE02120300000000202051", ""), ("Button", "Anruf 0171 1234567", ""))
    d = datei()
    check('"Speichern"' in d and "ctrl+s" in d, "Knöpfe und Kürzel gemerkt")
    check("Oma" not in d and "DE02" not in d and "0171" not in d and "Kasse 3000" not in d, "keine Listeninhalte, Kontonummern, Telefonnummern, Fenstertitel")
    n = d.count("\n")
    W.vorn = 2
    zuschauen(("Button", "Überweisung", ""), "enter")
    time.sleep(1.1)
    check(datei().count("\n") == n and P.stand()["zustand"] == "pausiert", "Bankseite: nichts gemerkt, Anzeige „pausiert“")
    W.vorn = 1
    zuschauen(("Edit", "Kennwort", "pw", True), "ctrl+v", "enter", ("Button", "Weiter", ""))
    check(datei().count("\n") == n, "rund um ein Passwortfeld: gar nichts")
    P.schalten(sperren=["Kasse"])
    zuschauen(("Button", "Speichern", "ok"))
    check(datei().count("\n") == n, "eigene Sperrliste gilt")
    P.schalten(False, [])
    time.sleep(0.1)
    zuschauen(("Button", "Speichern", "ok"), warte=0.3)
    W.q.clear()
    check(datei().count("\n") == n and P.stand()["zustand"] == "aus", "Ausschalten wirkt sofort")
    check(json.loads((tmp / "pc" / "schalter.json").read_text(encoding="utf-8"))["an"] is False, "Schalter bleibt nach Neustart so")
    for t, soll in (("Datenbank – Access", False), ("GitKraken", False), ("Volksbank Rhein", True), ("PayPal: Zahlung", True), ("Neuer InPrivate-Tab – Edge", True), ("KeePassXC", True)):
        check(M.gesperrt("x", t) is soll, f"Sperre „{t}“: {soll}")


# ---------------- 3. Server: bedienen, vormachen, lernen ----------------
ANTW, KI = [], []


async def fake_ai(messages, **kw):
    KI.append((messages, kw))
    if kw.get("external") is False:
        return {"text": "Artikel in der Kasse speichern"}
    return {"text": json.dumps(ANTW.pop(0)) if ANTW else '{"unmoeglich":"leer"}'}


async def pc_call(dev, action, args, timeout=25, target=""):
    r = await asyncio.to_thread(h._pc_do, action, json.loads(json.dumps(args)))
    if r.get("fehler"):
        raise RuntimeError(r["fehler"])
    return r


async def warten(aid):
    t = time.time()
    while h._pb_get(aid)["status"] == "laeuft" and time.time() - t < 30:
        await asyncio.sleep(0.05)
    return h._pb_get(aid)


async def main():
    h._db_init()
    for f in ("_notes_init", "_listen_init", "_p3_init", "_as_init", "_thoughts_init", "_agk_init"):
        if hasattr(h, f):
            getattr(h, f)()
    h.ai_chat, h.pc_call = fake_ai, pc_call
    h._pc_target_real = lambda dev="": "pc1"
    pushes = []
    h.push_app = lambda text, **kw: pushes.append(text) or (True, "")
    h.announce = lambda *a, **kw: None
    M.NT = True
    ctx = {"dev": "handy", "person": "", "origin": "test"}
    W.vorn = 1

    # Aufgabe: Feld füllen, speichern
    ANTW[:] = [{"fertig": True, "antwort": "schon"}, {"feld": 0, "text": "Müller", "warum": "Kunde"}, {"klick": 1, "warum": "sichern"}, {"fertig": True, "antwort": "Kunde Müller ist gespeichert."}]
    r = await h.tool_run("prog_auftrag", {"ziel": "Trag in der Kasse den Kunden Müller ein", "programm": "Kasse"}, ctx)
    a = await warten(r.get("auftrag") or "")
    check(a["status"] == "fertig" and W.log == [("text", "Kunde", "Müller"), ("klick", "Speichern", "")], f"Jarvis bedient das Programm ({a['status']}: {a.get('antwort')}, {W.log})")
    check(any("noch nichts getan" in str(m) for m, _ in KI), "„fertig“ ohne Schritt wird nicht geglaubt")
    x = next(iter(h._pb_ablaeufe().values()))
    check(x["quelle"] == "auftrag" and len(x["schritte"]) == 2, "der Weg ist als Ablauf gelernt")
    check(any("Kunden Müller" in f["text"] for f in h._q("SELECT text FROM facts WHERE kind='programme'")), "und steht im Gehirn")

    # Heikel: fragt, Ja macht genau diesen Schritt
    W.log.clear()
    ANTW[:] = [{"klick": 2, "warum": "weg"}]
    r = await h.tool_run("prog_auftrag", {"ziel": "Entferne den Kunden in der Kasse", "programm": "Kasse"}, ctx)
    a = await warten(r["auftrag"])
    check(a["status"] == "frage" and "Löschen" in a["frage"]["text"] and not W.log, f"„Löschen“ fragt vorher ({a['status']})")
    ANTW[:] = [{"fertig": True, "antwort": "Weg."}]
    await h._run_pending(h._pending.pop("handy"))
    a = await warten(a["id"])
    check(a["status"] == "fertig" and W.log == [("klick", "Löschen", "")], f"nach Ja genau dieser Schritt ({a.get('antwort')}, {W.log})")
    try:
        P.sehen("Kasse")
        check(P.bedienen({"i": 2}).get("heikel") and P.bedienen({"taste": "shift+entf"}).get("heikel"), "auch der PC selbst lässt heikle Schritte ohne Ja nicht zu")
        P.bedienen({"taste": "win+r"})
        check(False, "Windows-Taste müsste gesperrt sein")
    except RuntimeError:
        check(True, "Windows-Taste gesperrt")

    # Gesperrte Fenster, Passwortfeld, Nutzer arbeitet selbst
    for ziel, prog, wort in (("Überweise 5 Euro", "Sparkasse", "gesperrt"), ("Tippe dir ein", "WindowsTerminal", "bediene ich nicht")):
        r = await h.tool_run("prog_auftrag", {"ziel": ziel, "programm": prog}, ctx)
        a = await warten(r["auftrag"])
        check(a["status"] == "fehler" and wort in a["antwort"], f"{prog}: {a.get('antwort')}")
    W.pw, W.vorn = True, 1
    a = await warten((await h.tool_run("prog_auftrag", {"ziel": "Mach was in der Kasse", "programm": "Kasse"}, ctx))["auftrag"])
    check("Passwortfeld" in a["antwort"], "offenes Passwortfeld: Jarvis lässt die Finger davon")
    W.pw = False

    # Vormachen per Sprache
    r = await h.phase2_intent("Ich zeige dir, wie ich einen Kunden anlege", "handy")
    check("schaue zu" in (r or {}).get("say", ""), f"„Ich zeige dir, wie …“ ({(r or {}).get('say')})")
    check(P.stand()["zeigen"] and not P.stand()["an"], "Vormachen läuft, Hintergrund-Lernen bleibt aus")
    W.werte.clear()
    W.vorn = 1
    await asyncio.sleep(0.2)
    await asyncio.to_thread(zuschauen, ("Edit", "Kunde", "kunde"), lambda: W.werte.update(Kunde="Schulz"), ("Button", "Speichern", "ok"))
    r = await h.phase2_intent("Fertig gezeigt", "handy")
    x = next((x for x in h._pb_ablaeufe().values() if x["quelle"] == "gezeigt"), None)
    check(x and x["schritte"][0].get("wert") == "Schulz" and x["schritte"][1]["n"] == "Speichern", f"vorgemachter Ablauf mit Feldinhalt gelernt ({(r or {}).get('say')}, {x and x['schritte']})")
    KI.clear()
    ANTW[:] = [{"klick": 1}, {"fertig": True, "antwort": "ok"}]
    r = await h.tool_run("prog_auftrag", {"ziel": "Leg den Kunden Weber an"}, ctx)
    a = await warten(r["auftrag"])
    check("GELERNTE VORLAGE" in KI[0][0][0]["content"] and "Schulz" in KI[0][0][0]["content"], "beim nächsten Mal nimmt er das Vorgemachte als Vorlage, ohne Programm-Angabe")
    check("Kasse" in h._agent2_system("", "handy", "Leg den Kunden Weber an"), "die KI im Chat weiß von passenden Abläufen")

    # Hintergrund: erkannte Abläufe kommen auf den Server
    z = time.time() - 40000
    (tmp / "pc" / "ereignisse.jsonl").write_text("".join(json.dumps(e) + "\n" for i in range(4) for e in tag(z + i * 5000, RECHNUNG)), encoding="utf-8")
    P.zahl_neu += 1
    KI.clear()
    pushes.clear()
    n = await h._pb_ernten("pc1")
    x = [x for x in h._pb_ablaeufe().values() if x["quelle"] == "beobachtet"]
    check(n == 1 and x[0]["programme"] == ["EXCEL", "sevdesk"], f"Ablauf vom PC übernommen ({n})")
    check(len(KI) == 1 and KI[0][1].get("external") is False and x[0]["name"] == "Artikel in der Kasse speichern", "Name kommt nur von der lokalen KI")
    noch = await h._pb_ernten("pc1")
    # Nur diese Meldung zählen: Das Ergebnis des Auftrags davor kann auf langsamen Runnern erst jetzt eintreffen
    gelernt = [t for t in pushes if t.startswith("Ich habe beim Zuschauen gelernt")]
    check(noch == 0 and len(gelernt) == 1, f"kein zweites Mal melden ({noch}, {pushes})")
    r = await h.tool_run("prog_lernen", {"aktion": "an"}, ctx)
    check(r.get("_needs_ok") and not P.stand()["an"], "die KI kann das Lernen nicht ohne Ja einschalten")
    r = await h.phase2_intent("Schalte das Hintergrund-Lernen aus", "handy")
    check("aus" in (r or {}).get("say", ""), f"Ausschalten geht ohne Rückfrage ({(r or {}).get('say')})")

    # HTTP
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://t") as c:
        j = (await c.get("/j/programme/stand")).json()
        check(j["pc"]["an"] is False and len(j["ablaeufe"]) >= 3 and j["auftraege"], "Stand")
        r = await c.post("/j/programme/aktion", json={"aktion": "umbenennen", "ablauf": x[0]["id"], "name": "Rechnung schreiben"})
        check(r.status_code == 200 and h._pb_ablaeufe()[x[0]["id"]]["name"] == "Rechnung schreiben", "Umbenennen")
        r = await c.post("/j/programme/aktion", json={"aktion": "lernen", "was": "vergessen"})
        check("Gelöscht" in r.text and x[0]["id"] not in h._pb_ablaeufe() and datei() == "" and any(y["quelle"] == "gezeigt" for y in h._pb_ablaeufe().values()),
              "Vergessen löscht Beobachtetes wirklich, Vorgemachtes bleibt")
        r = await c.get("/j/programme/fenster")
        check(r.status_code == 200 and "Hintergrund-Lernen" in r.text and "<h1>Programme lernen" in r.text, "Fenster")
        check((await c.get("/local/programme")).status_code in (403, 404), "Kopfzeilen-Schalter gibt es nur am PC")
    html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
    check(bool(re.search(r'hub: \[[^\]]*"plern"', html)) and 'id="head-lernen" hidden' in html, "Menü-Eintrag und Schalter in der Kopfzeile")


erkennung()
beobachten()
asyncio.run(main())
print()
print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
