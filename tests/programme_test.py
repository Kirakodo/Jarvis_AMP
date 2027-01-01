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
        self.nur_vorn, self.nach, self.nach_klick, self.schirm, self.klick_ja, self.escs = False, [], {}, [], "", 0
        self.kz, self.kz_belegt, self.druck, self.spiel, self.voll = "", False, 0, False, False

    def _f(self, h_):
        return {"h": h_, "titel": self.apps[h_]["titel"], "exe": self.apps[h_]["exe"], "pid": h_}

    def vordergrund(self):
        return self._f(self.vorn)

    def fenster(self):
        return [self._f(x) for x in self.apps]

    def nach_vorn(self, h_):
        self.vorn = h_
        self.nach.append(h_)
        return True

    zurueck = nach_vorn

    def besitzer(self, h_):
        return [self.apps[h_]["von"]] if self.apps[h_].get("von") else []

    def aufwecken(self, h_):
        pass

    def ganzer_schirm(self, h_):
        return self.voll

    def foto(self, h_):
        return {"jpg": "/9j/AAAA", "x": 100, "y": 200, "b": 500, "h": 400}

    def ort(self, i):
        return 10 * i, 20

    def zeig(self, x, y, text, ms):
        self.schirm.append(("zeig", x, y, text))

    def zeig_weg(self):
        self.schirm.append(("weg",))

    def frage(self, text):
        self.schirm.append(("frage", text))

    def frage_weg(self):
        self.schirm.append(("frage_weg",))

    def antwort(self):
        r_, self.klick_ja = self.klick_ja, ""
        return r_

    def mauszeiger(self):
        return 5, 5

    def kuerzel_an(self, k):
        self.kz = "" if self.kz_belegt else k
        return not self.kz_belegt

    def kuerzel_aus(self):
        self.kz = ""

    def kuerzel_gedrueckt(self):
        self.druck, d = max(0, self.druck - 1), self.druck
        return d > 0

    def spiel_laeuft(self):
        return self.spiel

    def esc(self):
        self.escs, e = max(0, self.escs - 1), self.escs
        return e > 0

    def loslassen(self):
        pass

    def scroll(self, h_, n):
        self.log.append(("scroll", h_, n))

    def klick_punkt(self, h_, x, y, hg):
        self.log.append(("punkt", x, y))

    def zeichen_hg(self, h_, text):
        self.log.append(("zeichen", text, ""))

    def taste_hg(self, h_, k):
        if self.nur_vorn:
            raise RuntimeError("HG: geht nicht")
        self.log.append(("taste", k, "hg"))

    def tippen(self, text):
        self.log.append(("tippen", text, ""))

    def letzte_eingabe(self):
        return self.ruhe

    def lesen(self, h_, n=400):
        return {"pw": self.pw, "elemente": [{"i": i, "t": t, "n": n_, "id": d, "an": True, "pw": False, "w": self.werte.get(n_, "")} for i, (t, n_, d) in enumerate(self.apps[h_]["el"])]}

    def tun(self, i, was, name, text="", hg=False, h=0):
        if hg and self.nur_vorn:
            raise RuntimeError("HG: geht nicht")
        assert self.apps[h if hg else self.vorn]["el"][i][1] == name
        self.log.append((was, name, text))
        self.nach_klick.pop(name, lambda: None)()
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


async def auftrag(ctx, ziel, prog, *schritte):
    ANTW[:] = list(schritte)
    W.log.clear()
    W.schirm.clear()
    r = await h.tool_run("prog_auftrag", {"ziel": ziel, "programm": prog}, ctx)
    return await warten(r["auftrag"])


async def hintergrund(ctx):
    """Sven arbeitet weiter: seine Maus und sein Fenster bleiben, Jarvis arbeitet dahinter."""
    W.apps[4] = {"exe": "WINWORD", "titel": "Brief - Word", "el": [("Document", "Brief", "")]}
    W.vorn, W.ruhe = 4, 0.0
    W.nach.clear()
    fertig = {"fertig": True, "antwort": "ok"}
    a = await auftrag(ctx, "Sichere die Kasse bitte einmal", "Kasse", {"feld": 0, "text": "Beck"}, {"klick": 1}, {"scroll": "runter"}, fertig)
    check(a["status"] == "fertig" and W.vorn == 4 and not W.nach and [x[0] for x in W.log] == ["text", "klick", "scroll"], f"im Hintergrund, während Sven in Word tippt ({a['status']}: {a.get('antwort')}, {W.log}, {W.nach})")
    check(any(x[0] == "zeig" and x[3] == "Speichern" for x in W.schirm), "Zeiger zeigt, wo Jarvis klickt")
    W.nur_vorn, W.ruhe = True, 9.0
    a = await auftrag(ctx, "Sichere die Kasse bitte einmal", "Kasse", {"klick": 1}, {"taste": "ctrl+s"}, fertig)
    check(a["status"] == "fertig" and W.nach[0] == 1 and W.vorn == 4, f"geht es nur vorn: kurz nach vorn, danach hat Sven sein Fenster zurück ({W.nach}, {a.get('antwort')})")
    W.nur_vorn = False

    # Ein Dialog des Programms gehört dazu, „Ja“ in „Wirklich löschen?“ fragt
    W.nach_klick["Speichern"] = lambda: W.apps.update({5: {"exe": "Kasse", "titel": "Hinweis", "von": 1, "el": [("Text", "Wirklich alle Kunden löschen?", ""), ("Button", "Ja", ""), ("Button", "Nein", "")]}})
    a = await auftrag(ctx, "Räum die Kasse auf und bestätige", "Kasse", {"klick": 1}, {"klick": 1})
    check(a["status"] == "frage" and "Ja" in a["frage"]["text"] and "lösch" in a["frage"]["text"].lower() and len(W.log) == 1, f"„Ja“ in „Wirklich löschen?“ fragt ({a.get('frage')}, {W.log})")
    h._pending.pop("handy", None)
    h._pb_antwort(a["id"], False)
    W.apps.pop(5)

    # wie Freefall 0.6: nach jedem Schritt nachsehen, ob er gewirkt hat
    fertig = {"fertig": True, "antwort": "ok"}
    W.werte.clear()
    W.nach_klick["Kunde"] = lambda: W.apps[1]["el"].append(("Text", "Kunde gesperrt", ""))
    echt_lesen = W.lesen
    W.lesen = lambda h_, n=400: {**(d_ := echt_lesen(h_, n)), "elemente": [{**e, "w": "gesperrt"} if e["n"] == "Kunde" else e for e in d_["elemente"]]}
    KI.clear()
    a = await auftrag(ctx, "Trag in der Kasse Beck ein", "Kasse", {"feld": 0, "text": "Beck"}, fertig, fertig)
    check(a["status"] == "fehler" and "nicht sicher" in a["antwort"] and "Kunde" in a["antwort"] and "nicht dein Text" in KI[1][0][-1]["content"], f"Text kam nicht an: nie „fertig“ behaupten ({a['status']}, {a['antwort']})")
    W.lesen = echt_lesen
    W.apps[1]["el"].pop()
    a = await auftrag(ctx, "Trag in der Kasse Beck ein", "Kasse", {"feld": 0, "text": "Beck"}, fertig)
    check(a["status"] == "fertig" and W.werte["Kunde"] == "Beck", "Text kam an: fertig")
    a = await auftrag(ctx, "Sichere die Kasse bitte einmal", "Kasse", {"klick": 1}, {"klick": 77}, fertig, {"klick": 1}, fertig)
    check(a["status"] == "fertig" and len(W.log) == 2, f"Nach einem Fehlschritt zählt „fertig“ erst, wenn es danach geklappt hat ({a['status']}, {W.log})")
    a = await auftrag(ctx, "Sichere die Kasse bitte einmal", "Kasse", *[{"klick": 1}] * 8)
    check(a["status"] == "fehler" and "tut sich nichts" in a["antwort"] and len(W.log) == 4, f"Viermal ohne Wirkung: ehrlich aufhören statt 45 Schritte ({a['antwort']}, {len(W.log)})")
    W.nach_klick["Speichern"] = lambda: W.apps[1]["el"].append(("Text", "Wird geladen", ""))
    asyncio.get_running_loop().call_later(4, lambda: W.apps[1]["el"].__setitem__(-1, ("Text", "Gespeichert", "")))
    a = await auftrag(ctx, "Sichere die Kasse bitte einmal", "Kasse", {"klick": 1}, {"warten_weg": "Wird geladen"}, {"warten_auf": "gespeichert"}, fertig)
    check(a["status"] == "fertig" and W.apps[1]["el"][-1][1] == "Gespeichert", f"wartet, bis das Laden vorbei ist ({a['status']}, {a['antwort']})")
    W.apps[1]["el"].pop()
    alt_w, h._PB_WARTEN_AUF = h._PB_WARTEN_AUF, 1
    KI.clear()
    a = await auftrag(ctx, "Sichere die Kasse bitte einmal", "Kasse", {"klick": 1}, {"warten_auf": "Kommt nie"}, fertig)
    h._PB_WARTEN_AUF = alt_w
    check("nicht erschienen" in KI[-1][0][-1]["content"], "kommt der Text nicht, erfährt es die KI")
    W.apps[9] = {"exe": "Fremd", "titel": "Fremd", "el": [("Button", "Удалить", ""), ("ListItem", "Иван", ""), ("Button", "Usuń", ""), ("Button", "OK", "")]}
    P.sehen("Fremd")
    check(P.bedienen({"i": 0}).get("heikel") and P.bedienen({"i": 2}).get("heikel") and P.bedienen({"i": 1}).get("ok") and P.bedienen({"i": 3}).get("ok"), "fremde Sprachen: unbekannte und heikle Knöpfe fragen, Listeneinträge nicht")
    check(P.bedienen({"i": 2, "ok": True}).get("ok"), "nach dem Ja geht auch der fremde Knopf")
    del W.apps[9]
    check(not any(M.heikel(x) for x in ("Backup", "Cancel", "Abbrechen", "Annuler", "Kopieren", "Skopiuj", "Silber", "Páginas", "Guardar", "Enregistrer")), "Alltägliches fragt weiter nicht")

    # wie Freefall 0.3.2: Aktionen am PC selbst und Freigaben nie ohne Ja, Alltägliches weiter ohne Nachfrage
    ja_noetig = ("Neustart", "Restart now", "Shut down", "Ruhezustand", "Task beenden", "Force quit", "Zulassen", "Zugriff erlauben", "Don't allow", "Allow", "Verweigern")
    ohne = ("Speichern", "Weiter", "Schnellzugriff", "Fernzugriff", "Suchen", "Öffnen", "Shallow copy", "Ansicht")
    check(all(M.heikel(x) for x in ja_noetig) and not any(M.heikel(x) for x in ohne), f"Neustart, Beenden und Freigaben fragen ({[x for x in ja_noetig if not M.heikel(x)]}, {[x for x in ohne if M.heikel(x)]})")

    # Nachricht abschicken, Kasse im Laden, Kartendaten
    W.apps[6] = {"exe": "WhatsApp", "titel": "WhatsApp", "el": [("Edit", "Nachricht", "")]}
    W.apps[7] = {"exe": "chrome", "titel": "Zur Kasse - Laden", "el": [("Edit", "Kartennummer", ""), ("Edit", "Straße", ""), ("Button", "Jetzt kaufen", ""), ("Button", "", "")]}
    P.sehen("WhatsApp")
    P.bedienen({"i": 0, "text": "Hallo\nOma"})
    check(P.bedienen({"taste": "enter"}).get("heikel") and W.log[-1][2] == "Hallo Oma", f"WhatsApp: Text ja, Abschicken nur mit Ja ({W.log[-1]})")
    P.sehen("Zur Kasse")
    check(P.bedienen({"i": 1, "text": "Weg 1"}).get("ok") and P.bedienen({"i": 2}).get("heikel") and P.bedienen({"i": 3}).get("heikel"), "Kasse im Laden: Adresse ja, Kaufen und Unbeschriftetes nur mit Ja")
    try:
        P.bedienen({"i": 0, "text": "4111", "ok": True})
        check(False, "Kartennummer müsste gesperrt sein")
    except RuntimeError as exc:
        check("selbst" in str(exc), f"Kartennummer nie, auch nicht mit Ja ({exc})")
    check(M.gesperrt("chrome", "Zur Kasse") and not M.gesperrt("chrome", "Zur Kasse", lernen=False) and M.gesperrt("chrome", "Volksbank", lernen=False), "gelernt wird dort weiter nie, Bank bleibt ganz gesperrt")
    del W.apps[6], W.apps[7]

    # Programm ohne lesbare Knöpfe: über das Bild
    bilder = []

    async def sehen_ki(raw, mime, prompt="", max_tokens=0, *a_, **kw):
        bilder.append(prompt)
        return json.dumps(BILD.pop(0)) if BILD else "nichts", "test"
    h.vision_describe = sehen_ki
    W.apps[8] = {"exe": "Maler", "titel": "Maler", "el": []}
    BILD = [{"punkt": [500, 500], "name": "Pinsel"}, {"punkt": [1000, 0], "name": "Alles löschen"}]
    a = await auftrag(ctx, "Nimm im Maler den Pinsel und leere das Blatt", "Maler")
    check(a["status"] == "frage" and W.log == [("punkt", 350, 400)], f"Knopf auf dem Bild getroffen, „Alles löschen“ fragt ({a['status']}, {a.get('antwort')}, {W.log})")
    BILD = [{"punkt": [900, 0], "name": "Alles senden"}]
    await h._run_pending(h._pending.pop("handy"))
    a = await warten(a["id"])
    check(a["status"] == "frage" and "senden" in a["frage"]["text"] and len(W.log) == 1, "das Ja gilt nur für genau diese Beschriftung")
    BILD = [{"punkt": [900, 0], "name": "Alles senden"}, {"fertig": True, "antwort": "Weg."}]
    await h._run_pending(h._pending.pop("handy"))
    a = await warten(a["id"])
    check(a["status"] == "fertig" and W.log[-1] == ("punkt", 550, 200) and all("Pinsel" in b for b in bilder), f"nach dem Ja geht es weiter ({a.get('antwort')}, {W.log})")
    W.voll = True
    a = await auftrag(ctx, "Nimm im Maler den Pinsel", "Maler")
    check(a["status"] == "fehler" and "Vollbild" in a["antwort"], f"Vollbild-Spiele nicht ({a['antwort']})")
    W.voll = False
    del W.apps[8]


async def bildschirm(ctx):
    """Ja/Nein auf dem Bildschirm, zweimal Esc, Tastenkürzel, „Zeig mir, wo“."""
    fertig = {"fertig": True, "antwort": "Weg."}
    W.vorn = 4
    a = await auftrag(ctx, "Entferne den Kunden in der Kasse", "Kasse", {"klick": 2}, fertig)
    t = time.time()
    while not any(x[0] == "frage" for x in W.schirm) and time.time() - t < 5:
        await asyncio.sleep(0.05)
    check(a["status"] == "frage" and "Löschen" in next((x[1] for x in W.schirm if x[0] == "frage"), ""), f"die Frage steht auch auf dem Bildschirm ({W.schirm})")
    W.klick_ja = "ja"
    t = time.time()
    while h._pb_get(a["id"])["status"] != "fertig" and time.time() - t < 10:
        await asyncio.sleep(0.05)
    check(h._pb_get(a["id"])["status"] == "fertig" and W.log == [("klick", "Löschen", "")] and not h._pending.get("handy"), f"Klick auf Ja genügt, die Frage im Chat ist weg ({W.log})")

    a = await auftrag(ctx, "Entferne den Kunden in der Kasse", "Kasse", {"klick": 2})
    await asyncio.sleep(0.5)
    h._pending.pop("handy", None)
    W.escs = 2
    t = time.time()
    while h._pb_get(a["id"])["status"] == "frage" and time.time() - t < 10:
        await asyncio.sleep(0.05)
    check(h._pb_get(a["id"])["status"] == "abgebrochen" and not W.log, "zweimal Esc bei der Frage heißt Nein")

    W.nach_klick["Speichern"] = lambda: (setattr(W, "escs", 2), time.sleep(0.2))
    a = await auftrag(ctx, "Sichere die Kasse bitte einmal", "Kasse", {"klick": 1}, {"klick": 1}, {"klick": 1}, fertig)
    check(a["status"] == "abgebrochen" and len(W.log) == 1, f"zweimal Esc stoppt mittendrin ({a['status']}, {W.log})")
    a = await auftrag(ctx, "Sichere die Kasse bitte einmal", "Kasse", {"klick": 1}, fertig)
    check(a["status"] == "fertig", "der nächste Auftrag läuft wieder")

    # Tastenkürzel
    rufe = []
    P.sprechen = lambda: rufe.append(1) or True
    P.kuerzel_start()
    await asyncio.sleep(0.3)
    check(W.kz == "ctrl+space", "Strg+Leertaste ist angemeldet")
    W.druck = 1
    await asyncio.sleep(0.3)
    check(len(rufe) == 1, "gedrückt: Jarvis hört zu")
    W.spiel = True
    await asyncio.sleep(1.3)
    check(W.kz == "", "im Vollbild-Spiel ist das Kürzel frei")
    W.spiel, W.kz_belegt = False, True
    await asyncio.sleep(1.3)
    check("anderes Programm" in P.stand()["kuerzel_fehler"], "belegtes Kürzel wird gemeldet")
    W.kz_belegt = False
    r = await h.tool_run("prog_optionen", {"kuerzel": "aus"}, ctx)
    await asyncio.sleep(0.2)
    check(r.get("kuerzel") == "" and not P.kz_faden.is_alive(), f"Kürzel aus ({r.get('meldung')})")
    P.sprechen = None
    h._taste.update(hud=0.0, liste=[])
    ohne = h._pb_sprechen()
    h._taste["hud"] = time.time()
    check(not ohne and h._pb_sprechen() and h._taste["liste"][-1]["act"] == "mic", "Kürzel drückt den Mikrofon-Knopf im offenen HUD")

    # „Zeig mir, wo“: zeigt, klickt nie
    W.log.clear()
    W.schirm.clear()
    W.vorn = 1
    ANTW[:] = [{"zeig": 1, "text": "Klick hier auf Speichern"}, {"fertig": True, "antwort": "Genau, gespeichert."}]
    r = await h.tool_run("prog_fuehren", {"ziel": "wo ich in der Kasse speichere", "programm": "Kasse"}, ctx)
    t = time.time()
    while not any(x[0] == "zeig" for x in W.schirm) and time.time() - t < 5:
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.4)
    vorher = h._pb_get(r["auftrag"])["status"]
    W.apps[1]["el"].append(("Text", "Gespeichert", ""))
    a = await warten(r["auftrag"])
    W.apps[1]["el"].pop()
    check(vorher == "laeuft" and a["status"] == "fertig" and not W.log and ("zeig", 10, 20, "Klick hier auf Speichern") in W.schirm, f"zeigt, wartet auf Svens Klick, klickt nie selbst ({a.get('antwort')}, {W.log}, {W.schirm})")


async def sprache():
    """Sofort-Befehle ohne KI, am PC direkt, vom Handy mit „am PC“."""
    h._devices["pc1"] = {"mode": "pc", "seen": time.time() + 999, "name": "PC"}
    h._devices["handy"] = {"mode": "phone", "seen": time.time()}
    W.vorn = 1
    KI.clear()

    async def sag(t, dev="pc1"):
        W.log.clear()
        r_ = await h._pb_sofort_sprache(t, dev)
        return (r_ or {}).get("say"), W.log[:]
    for t, soll in (("Scroll runter", ("scroll", 1, 7)), ("Jarvis, scroll mal ein Stück nach oben", ("scroll", 1, -3)), ("scroll ganz nach unten", ("scroll", 1, 60)), ("nächster Tab", ("taste", "ctrl+tab", "")),
                    ("Schließ den Tab", ("taste", "ctrl+w", "")), ("mach einen neuen Tab auf", ("taste", "ctrl+t", "")), ("Drück Strg + S", ("taste", "ctrl+s", "")), ("drücke bitte Enter", ("taste", "enter", "")),
                    ("Klick auf Speichern", ("klick", "Speichern", "")), ("Schreib hier rein: Hallo Welt", ("tippen", "Hallo Welt", "")), ("lade die Seite im Browser neu", ("taste", "f5", "")),
                    ("zoom am PC rein", ("taste", "ctrl++", ""))):
        s, log = await sag(t)
        check(log == [soll], f"„{t}“ -> {log} ({s})")
    s, log = await sag("Klick auf Löschen")
    check("wirklich" in (s or "") and not log and h._pending["pc1"]["kind"] == "prog_sofort", f"auch per Sprache fragt „Löschen“ ({s})")
    s = await h._run_pending(h._pending.pop("pc1"))
    check(W.log == [("klick", "Löschen", "")], f"nach Ja geklickt ({s})")
    for t in ("Weiter", "Nächstes Lied", "Zeig mir das Wetter", "Zeig mir, wo Oma ist", "Schreib Mama eine Nachricht", "Lade die Seite neu", "Mach das Licht rückgängig", "Drück mir die Daumen", "Wie spät ist es?", "Schreib hier rein",
              "zoom rein", "Setz Milch auf die Einkaufsliste", "speichern"):
        s, log = await sag(t)
        check(s is None and not log, f"kein PC-Handgriff: „{t}“ ({s}, {log})")
    s1, l1 = await sag("Scroll runter", "handy")
    s2, l2 = await sag("Scroll am PC runter", "handy")
    check(s1 is None and not l1 and l2 == [("scroll", 1, 7)], "vom Handy nur mit „am PC“")
    check(not KI, "alles ohne KI")
    gef = []
    org = h.tool_run

    async def tr(name, args, c):
        gef.append((name, args))
        return {"ok": True, "meldung": "Schau"}
    h.tool_run = tr
    await sag("Zeig mir, wie ich in Excel ein Diagramm einfüge")
    await sag("Zeig mir hier, wo ich die Schrift ändere")
    h.tool_run = org
    check([x[0] for x in gef] == ["prog_fuehren"] * 2 and gef[0][1]["programm"] == "excel" and "Diagramm" in gef[0][1]["ziel"], f"„Zeig mir, wo/wie …“ ({gef})")
    check("von selbst" in h._agent2_system("", "pc1", "Bestell mir das auf der Seite vom Laden") and "prog_fuehren" in h._agent2_system("", "pc1", "Mach das am PC"), "die KI nimmt es von selbst, wenn ein PC da ist")
    check(any(x["id"] == "freefall" and x["fest"] and x["installiert"]() for x in h.BAUSTEINE_EXTRA), "Eintrag für die Update-Übersicht")
    h._devices.pop("pc1")
    h._devices.pop("handy")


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
    h._PB_TAKT = 0.05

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

    await hintergrund(ctx)
    await bildschirm(ctx)
    await sprache()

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
        r = await c.post("/j/programme/aktion", json={"aktion": "optionen", "kuerzel": "Strg+Alt+J", "hg": False})
        j = (await c.get("/j/programme/stand")).json()["pc"]
        check(r.status_code == 200 and "Strg+Alt+J" in r.text and j["kuerzel"] == "ctrl+alt+j" and j["hg"] is False and j["zeiger"] is True, f"Einstellungen im Fenster ({r.text})")
        P.optionen(hg=True)
        r = await c.post("/j/programme/aktion", json={"aktion": "optionen", "kuerzel": "a"})
        check(r.status_code == 400 and P.cfg["kuerzel"] == "ctrl+alt+j", "ein einzelner Buchstabe wird kein Kürzel")
        check((await c.get("/local/programme")).status_code in (403, 404), "Kopfzeilen-Schalter gibt es nur am PC")
    html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
    check(bool(re.search(r'hub: \[[^\]]*"plern"', html)) and 'id="head-lernen" hidden' in html, "Menü-Eintrag und Schalter in der Kopfzeile")


erkennung()
beobachten()
asyncio.run(main())
print()
print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
