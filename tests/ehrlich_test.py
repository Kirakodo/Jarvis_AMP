"""Ehrlich programmieren und antworten: Stand ohne KI, Liefertermine, Aussetzer des lokalen Modells, Vorschau, nachgereichte Antworten.

Alle Sätze sind erfunden. Aufruf: python tests/ehrlich_test.py
"""
import asyncio
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-ehrlich-"))
QUELLE = Path(os.environ.get("HUD_QUELLE") or ROOT / "server" / "hud" / "hud_server.py")
shutil.copy2(QUELLE, tmp / "hud_server.py")
shutil.copytree(ROOT / "server" / "hud" / "plugins", tmp / "plugins")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HOME"] = os.environ["USERPROFILE"] = str(tmp / "home")
(tmp / "home").mkdir()

DREH: list = []
anfragen: list = []
modus = {"kaputt": 0, "grund": "HTTP"}


class Ollama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, d, code=200):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._json({"models": [{"name": "qwen3.5:4b", "size": 3_000_000_000}]})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/api/chat":
            return self._json({})
        anfragen.append(d)
        if modus["kaputt"] > 0:
            modus["kaputt"] -= 1
            self.close_connection = True
            return self.connection.close()   # Verbindung reißt ab, wie bei einem Neustart des Modells
        t = DREH.pop(0) if DREH else {"werkzeug": "fertig", "args": {"zusammenfassung": "alles erledigt"}}
        self.send_response(200)
        self.end_headers()
        self.wfile.write((json.dumps({"message": {"content": t if isinstance(t, str) else json.dumps(t)}, "done": True, "eval_count": 10, "eval_duration": 10 ** 9}) + "\n").encode())


srv = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h.OLLAMA = f"http://127.0.0.1:{srv.server_port}"
h.LOCAL_MODEL = "qwen3.5:4b"
pushes, fehler = [], []
h.push_app = lambda text, **kw: pushes.append(text) or (True, "")
W = lambda w, **a: {"werkzeug": w, "args": a}  # noqa: E731
DEV = "handy-test"


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was, flush=True)
    if not ok:
        fehler.append(was)


def auftrag(aid, name, status, **kw):
    a = {"id": aid, "projekt": "demo", "ziel": name, "name": name, "status": status, "start": time.time() - 7200, "schritte": [], "plan": [], "modus": "direkt", **kw}
    if status != "laeuft":
        a.setdefault("ende", time.time() - 600)
    h._code_auftrag_save(a)
    return a


async def sag(text, dev=DEV):
    return await h.phase2_intent(text, dev) or {}


async def fertig(aid, zeit=30):
    t = time.time()
    while time.time() - t < zeit:
        a = h._code_auftrag_get(aid)
        if a["status"] != "laeuft" and aid not in h._code_runs:
            await asyncio.sleep(0.1)
            return h._code_auftrag_get(aid)
        await asyncio.sleep(0.05)
    raise SystemExit(f"Auftrag hängt: {h._code_auftrag_get(aid)}")


def spaet(dev=DEV):
    lst = h._kv_get("chat_late:" + dev, []) or []
    h._kv_set("chat_late:" + dev, [])
    return lst


ECHTE_PROBE = h._eg_probe_sync   # die Attrappen-Seiten der Aufträge sind absichtlich leer: dort kein echter Browser, nur im eigenen Abschnitt
h._eg_probe_sync = lambda *a, **k: None


async def main():
    h._db_init(), h._notes_init(), h._listen_init(), h._p3_init(), h._thoughts_init(), h._agk_init()
    h.CODE_DIR = tmp / "code"
    leer = lambda *a, **k: asyncio.sleep(0)  # noqa: E731
    h.learn_once = leer
    h._ai_confs = lambda: []
    h.code_cfg_set(ki="lokal", pruefen=False, team=False)
    h.EG_PAUSEN = (0.05, 0.05, 0.05)
    await h._ollama_installed_refresh(0)
    ki = []

    async def keine_ki(*a, **k):
        ki.append(a)
        return {"text": "erfunden: 73 % fertig", "source": "lokal"}

    # ---- Zeitangaben ----
    jetzt = dt.datetime(2026, 12, 30, 21, 15).astimezone()
    p = lambda t: (h._parse_when(t, jetzt) or jetzt).strftime("%d.%m.%Y %H:%M")  # noqa: E731
    check([p("in 1h"), p("in 2 h"), p("am 1.1. 13:00 Uhr"), p("1.1.27 um 13 Uhr"), p("morgen 9:30 Uhr"), p("am Freitag um 8")]
          == ["30.12.2026 22:15", "30.12.2026 23:15", "01.01.2027 13:00", "01.01.2027 13:00", "31.12.2026 09:30", "01.01.2027 08:00"], "Zeitangaben: 1h, 13:00 Uhr ohne „um“, Datum ohne „am“")

    # ---- Stand ohne KI ----
    orig, h.ai_chat = h.ai_chat, keine_ki
    r = await sag("Status")
    check(r.get("handled") and "läuft nichts" in r["say"], "„Status“ ohne laufende Arbeit: ehrlich nichts")
    pk = [{"titel": t, "status": s} for t, s in (("Karte zeichnen", "fertig"), ("Kampf", "fertig"), ("Inventar", "laeuft"), ("Speichern", "offen"))]
    auftrag("c1", "Weltraum-Abenteuer bauen", "laeuft", team={"pakete": pk}, schritte=[{"t": time.time() - 60, "w": "lesen", "kurz": "lesen index.html", "ok": True}])
    for satz in ("Status", "status bitte", "Wie ist der Stand?", "Was machst du gerade?", "Woran arbeitest du gerade?", "Wie weit bist du?", "Arbeitest du überhaupt daran?", "Bist du schon fertig?", "Jarvis, gib mir den aktuellen Stand"):
        r = await sag(satz)
        check("50 %" in r.get("say", "") and "Weltraum" in r["say"] and "Inventar" in r["say"], f"„{satz}“ nennt den echten Stand")
    check(not ki, "Der Stand kommt ohne KI")
    for satz in ("Status der Waschmaschine", "Wie ist der Stand der Aktien?", "Bist du ein Mensch?", "Wie weit ist es bis Bremen?"):
        r = await h._eg_sprache(satz, DEV)
        check(r is None, f"„{satz}“ ist keine Frage nach Jarvis' Arbeit")

    # ---- Weiterbauen mit Lieferwunsch ----
    h._kv_set("code_auftraege", [])
    await h.code_projekt_neu("demo")
    auftrag("c2", "Weltraum-Abenteuer bauen", "fehler", fehler="Das lokale Modell antwortet nicht (ReadTimeout)", nur_lokal=True)
    gestartet = []
    echt = h._code_agent

    async def nichts(aid):
        gestartet.append(aid)
        return {"ok": True, "text": ""}
    h._code_agent = nichts
    r = await sag("Baue lokal weiter und liefer mir in 2h einen Test")
    a = h._code_auftrag_get("c2")
    await asyncio.sleep(0.1)
    check(gestartet == ["c2"] and a["nur_lokal"] and abs(a.get("termin", {}).get("ts", 0) - time.time() - 7200) < 90 and "Termin gemerkt" in r.get("say", ""), "„Baue lokal weiter und liefer mir in 2h einen Test“ baut weiter und merkt den Termin")
    a["termin"]["satz"] = "zeig mir morgen um 13 Uhr einen Test"
    h._code_auftrag_save(a)
    r = await sag("Warum erst morgen?")
    check("Weil du" in r.get("say", "") and "zeig mir morgen" in r["say"], "„Warum erst morgen?“ zitiert, was gesagt wurde, statt etwas zu erfinden")
    ziel = dt.datetime.now(h._tz()) + dt.timedelta(days=3)
    r = await sag(f"Nein, am {ziel.day}.{ziel.month}. um 13 Uhr")
    x = dt.datetime.fromtimestamp(h._code_auftrag_get("c2")["termin"]["ts"], h._tz())
    check((x.day, x.hour, x.minute) == (ziel.day, 13, 0), "Termin berichtigen mit einem Satz")
    r = await sag("Wann lieferst du?")
    check("13:00 Uhr" in r.get("say", ""), "„Wann lieferst du?“ nennt den Termin")
    for satz in ("Erinnere mich morgen um 9 an den Zahnarzt", "Zeig mir morgen um 8 den Stand der Aktien", "Stell einen Timer in 10 Minuten", "Morgen um 7 Uhr das Licht an", "Gib mir morgen um 6 Bescheid wegen der Pakete"):
        check(await h._eg_sprache(satz, "anderes") is None, f"„{satz}“ bleibt, was es ist")
    for satz in ("Wie lange noch?", "Ist das schon fertig?", "Hast du das schon erledigt?"):
        r = await sag(satz)
        check("Weltraum" in r.get("say", ""), f"„{satz}“ meint den Auftrag, über den gerade gesprochen wird: {r.get('say')}")
        check(await h._eg_sprache(satz, "anderes") is None, f"„{satz}“ von einem anderen Gerät ist etwas anderes")
    r = await sag("Lösch den Liefertermin")
    check(not h._code_auftrag_get("c2").get("termin"), "Termin löschen")

    # ---- Termin im Auftrag selbst ----
    r = await h.code_auftrag_start_async("Bau ein kleines Autorennen als Webseite. Zeig mir in 3 Stunden eine spielbare Version", "demo", name="Autorennen")
    a = h._code_auftrag_get(r["id"])
    check(a.get("termin") and "Version" in a["termin"]["was"], "Lieferzeit aus dem Auftrag selbst")
    r = await h.code_auftrag_start_async("Bau einen Countdown, der am 1.1. um 0 Uhr ein Feuerwerk startet", "demo", name="Countdown")
    check(not h._code_auftrag_get(r["id"]).get("termin"), "Eine Zeit in der Aufgabe ist kein Liefertermin")
    h._code_agent = echt

    # ---- Aussetzer des lokalen Modells ----
    h._kv_set("code_auftraege", [])
    p_ = tmp / "code" / "demo"
    if not (p_ / ".git").exists():
        await h._code_git(p_, "init", "-q")
    (p_ / "alt.txt").write_text("alt\n", "utf-8")
    await h._code_git(p_, "add", "-A")
    await h._code_git(p_, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "Start")
    spiel = "<!doctype html><html><head><title>Rennen</title><link rel=stylesheet href=stil.css></head><body><canvas></canvas><script>localStorage.setItem('a','1')</script></body></html>"
    DREH[:] = [W("schreiben", pfad="rennen/index.html", inhalt=spiel), W("schreiben", pfad="rennen/stil.css", inhalt="canvas{width:100%}"), W("fertig", zusammenfassung="Rennen ist spielbar.")]
    modus["kaputt"] = 2
    pushes.clear(), spaet()
    tok = h._EG_DEV.set(DEV)
    r = await h.code_auftrag_start_async("Bau ein kleines Autorennen als Webseite", "demo", name="Autorennen")
    h._EG_DEV.reset(tok)
    a = await fertig(r["id"])
    check(a["status"] == "fertig" and (p_ / "rennen" / "index.html").is_file(), f"Zwei Aussetzer hintereinander beenden den Auftrag nicht: {a['status']} {a.get('fehler', '')}")
    late = spaet()
    check(len(late) == 1 and "fertig" in late[0]["text"] and len(pushes) == 1, "Das Ergebnis kommt in den Chat des Geräts und einmal aufs Handy")

    # ---- Antwort an der Längengrenze: Geschriebenes bleibt, der Rest wird angefügt ----
    zeilen = ["<!doctype html>", "<html><body>"] + [f'<p id="z{i}">Zeile "{i}" für Bärbel</p>' for i in range(60)] + ["</body></html>"]
    voll = json.dumps(W("schreiben", pfad="lang/index.html", inhalt="\n".join(zeilen)), ensure_ascii=False)
    schnitt = voll[:voll.index("Zeile \\\"40") + 7]
    DREH[:] = [schnitt, W("anhaengen", pfad="lang/index.html", inhalt="\n".join(zeilen[41:])), W("fertig", zusammenfassung="Lange Seite steht.")]
    anfragen.clear()
    r = await h.code_auftrag_start_async("Bau eine lange Seite", "demo", name="Lange Seite")
    a = await fertig(r["id"])
    text = (p_ / "lang" / "index.html").read_text("utf-8").strip().split("\n")
    bitte = [m["content"] for x in anfragen for m in x["messages"] if "abgeschnitten" in str(m["content"])]
    check(a["status"] == "fertig" and text == zeilen, f"Abgeschnittene Datei wird fortgesetzt, ohne Lücke und ohne doppelte Zeilen: {a['status']} {len(text)} von {len(zeilen)}")
    check(bitte and "ist aber noch NICHT fertig" in bitte[0] and "vollständig gespeichert" not in bitte[0] and anfragen[0]["options"]["num_predict"] >= 4000, "Das Modell erfährt, wo es weitergeht, und hat Platz für eine ganze Seite")
    check(h._code_halbe_antwort('{"werkzeug": "lesen", "args": {"pfad": "a') == {} and h._code_halbe_antwort(json.dumps(W("fertig"))) == {}, "Nur halbe Dateien werden gerettet")
    # Ein leerer Inhalt oder der Platzhalter aus dem Verlauf darf keine fertige Datei überschreiben
    for boese in ("", "  \n", "<html>\n[… 812 Zeichen hier im Verlauf ausgelassen, in der Datei sind sie vollständig …]\n</html>"):
        try:
            await h._code_do("demo", "schreiben", {"pfad": "lang/index.html", "inhalt": boese}, agent=True)
            gut = False
        except RuntimeError as exc:
            gut = "bleibt unverändert" in str(exc)
        check(gut and (p_ / "lang" / "index.html").read_text("utf-8").strip().split("\n") == zeilen, f"Schreiben ohne echten Inhalt ({boese[:12]!r}) lässt die Datei, wie sie ist")
    s = await h._code_do("demo", "schreiben", {"pfad": "lang/index.html", "inhalt": "<html>\n<p>kurz</p>\n</html>"}, agent=True)
    check("ACHTUNG" in s and "64 Zeilen" in s.replace("63", "64").replace("65", "64"), f"Schrumpft eine Datei stark, erfährt es das Modell: {s}")
    check("Neue Datei" in await h._code_do("demo", "schreiben", {"pfad": "pkg/__init__.py", "inhalt": ""}, agent=True), "Eine leere __init__.py ist erlaubt")
    # Kontextgröße bleibt gleich, sonst lädt Ollama das Modell bei jedem Wechsel neu
    h._kt_ctx.clear()
    ctx = lambda n=0: (h._kt_body({"model": "m", "options": {"num_ctx": n} if n else {}}).get("options") or {}).get("num_ctx")  # noqa: E731
    check([ctx(), ctx(32768), ctx(), ctx(16384), ctx(32768)] == [None, 32768, 32768, 32768, 32768], "Während eines Auftrags rechnet auch der Chat mit demselben Kontext")
    h._kt_ctx["m"] = (32768, time.time() - 1300)
    check(ctx() is None, "Danach gilt wieder die kleine Größe")

    modus["kaputt"] = 99
    pushes.clear()
    r = await h.code_auftrag_start_async("Bau eine Bestenliste dazu", "demo", name="Bestenliste")
    a = await fertig(r["id"])
    check(a["status"] == "fehler" and "Error" not in a["fehler"] and a.get("weiter_um", 0) > time.time() and len(pushes) == 1 and "von selbst weiter" in pushes[0], f"Bleibt das Modell weg: verständlicher Grund und Zeit des nächsten Versuchs: {pushes}")
    a["ende"] = time.time() - 3600
    h._code_auftrag_save(a)
    check(await h.eg_wache() == ["weiter:" + a["id"]], "Die Wache setzt den Auftrag von selbst fort")
    a = await fertig(a["id"])
    check(len(pushes) == 1, "Weitere Fehlversuche klingeln nicht noch einmal")
    modus["kaputt"] = 0
    a["ende"] = time.time() - 90000
    h._code_auftrag_save(a)
    await h.eg_wache()
    a = await fertig(a["id"])
    check(a["status"] == "fertig" and len(pushes) == 2 and "fertig" in pushes[1], "Ist das Modell wieder da, wird der Auftrag fertig")
    auftrag("alt", "Uraltes Vorhaben", "fehler", fehler="ReadTimeout", ende=time.time() - 9 * 86400)
    auftrag("stopp", "Von Hand gestoppt", "gestoppt")
    auftrag("rot", "Echter Fehler", "fehler", fehler="Projekt nicht gefunden")
    check(await h.eg_wache() == [], "Altes, von Hand Gestopptes und echte Fehler fasst er nicht von selbst an")
    auftrag("bez", "Wartet auf Geld-Frage", "frage", frage="Bezahl-KI?", bezahl_frage=True, ende=time.time() - 3 * 3600)
    check(await h.eg_wache() == ["weiter:bez"] and h._code_auftrag_get("bez").get("nur_lokal"), "Unbeantwortete Frage nach der Bezahl-KI: nach zwei Stunden kostenlos lokal weiter")
    await fertig("bez")

    # ---- Vorschau ----
    from fastapi.testclient import TestClient
    h.PASSWORD = "geheim"
    c = TestClient(h.app, client=("198.51.100.7", 5000))
    r = await sag("Zeig mir das Autorennen")
    url = (r.get("show") or {}).get("url", "")
    check(url.startswith("/j/code/vorschau/"), f"„Zeig mir das Autorennen“ öffnet das Ergebnis: {r.get('say')}")
    x = c.get(url)
    check(x.status_code == 200 and "<canvas>" in x.text and "viewport" in x.text and "sandbox" in x.headers["content-security-policy"] and "allow-same-origin" not in x.headers["content-security-policy"], "Vorschau ist abgeschottet und fürs Handy eingestellt")
    basis = url.rsplit("/", 1)[0]
    check(c.get(basis + "/stil.css").status_code == 200, "Dateien daneben laden mit")
    (p_ / "rennen" / "config.php").write_text("<?php $p='x';", "utf-8")
    (p_ / "rennen" / ".env").write_text("A=1", "utf-8")
    vor = url.split("/rennen/")[0]
    check([c.get(vor + u).status_code for u in ("/rennen/config.php", "/rennen/.env", "/alt.txt", "/.git/config", "/%2e%2e/%2e%2e/hud_server.py", "/rennen/..%2f..%2f..%2fhud_server.py")] == [404] * 6, "Geheimnisse, fremde Dateien und Ordner darüber bleiben zu")
    check(c.get(url.replace("vorschau/", "vorschau/x")).status_code == 401 and c.get("/j/code/stand").status_code == 401, "Ohne gültigen Schlüssel keine Vorschau, alles andere braucht die Anmeldung")
    (p_ / "karte.php").write_text("<?php require 'geheim.php'; $db='pw123'; ?><div class=card><h1>Hallo</h1><?= $db ?><script>1</script></div>", "utf-8")
    v = await h.eg_vorschau({"id": "php", "projekt": "demo", "name": "Karte"})
    t = c.get(vor.rsplit("/", 1)[0] + "/" + v["url"].split("/")[4] + "/karte.php").text if v.get("datei") == "karte.php" else h._eg_seite((p_ / "karte.php").read_text("utf-8"))
    check("Hallo" in t and "pw123" not in t and "<?" not in t, "PHP-Teile werden nie ausgeliefert")

    # ---- Termin liefern ----
    a = next(x for x in h._code_auftraege() if x["name"] == "Autorennen")
    a.update(status="laeuft", ende=0, termin={"ts": time.time() - 5, "was": "Test", "satz": "", "gesagt": time.time() - 3600, "dev": DEV})
    h._code_auftrag_save(a)
    pushes.clear(), spaet()
    g = await h.eg_wache()
    late = spaet()
    check(g == ["termin:" + a["id"]] and len(late) == 1 and "noch nicht fertig" in late[0]["text"] and late[0]["client"]["show"]["url"].startswith("/j/code/vorschau/") and len(pushes) == 1, "Zum Termin kommt der ehrliche Stand mit Vorschau, in den Chat und aufs Handy")
    check(await h.eg_wache() == [] and not spaet(), "Der Termin wird nur einmal geliefert")

    # ---- Nachgereichte Antworten gehen nicht verloren ----
    h.PASSWORD = ""
    kopf = {"X-Jarvis-Device": DEV}
    h._chat_late_add(DEV, {"ts": 1, "q": "x", "text": "Antwort A", "ok": True})
    i1 = c.get("/j/chat/late?ack=1", headers=kopf).json()["items"]
    i2 = c.get("/j/chat/late?ack=1", headers=kopf).json()["items"]
    h._chat_late_add(DEV, {"ts": 2, "q": "y", "text": "Antwort B", "ok": True})
    c.post("/j/chat/late", json={"ids": [i1[0]["id"]]}, headers=kopf)
    i3 = c.get("/j/chat/late", headers=kopf).json()["items"]
    check(i1 == i2 and [x["text"] for x in i3] == ["Antwort B"] and not c.get("/j/chat/late", headers=kopf).json()["items"], "Antworten bleiben liegen, bis das Gerät sie bestätigt; alte Oberflächen gehen weiter")

    h.CHAT_STILL = -1

    async def haengt():
        yield b'data: {"t": "status", "text": "denkt"}\n\n'
        await asyncio.sleep(60)
    run = h._ChatRun(DEV, "Erfundene Frage")
    run.start(haengt())
    await asyncio.sleep(0.05)
    run._detach("getrennt")
    run._wache()
    await asyncio.sleep(0.2)
    late = spaet()
    check(run.task.done() and len(late) == 1 and "abgebrochen" in late[0]["text"] and not late[0].get("cancelled"), "Eine Antwort ohne Lebenszeichen endet mit einer ehrlichen Meldung")
    h.CHAT_STILL = 1800
    n = []

    async def nachholen(k, x, fin=None):
        n.append(k)
        await asyncio.sleep(60 if k == "a" else 0)
        h.ziel_chat_fertig(k)
    alt_nach, h.ziel_chat_nachholen, h.ZIEL_PAUSEN, h.ZIEL_NACHHOLEN = h.ziel_chat_nachholen, nachholen, (0,), 0.5
    h._kv_set("ziel_chat", {k: {"dev": DEV, "text": f"Frage {k}", "hist": [], "modell": "", "t": time.time(), "n": 0, "tat": []} for k in "ab"})
    t0 = time.time()
    await h.ziel_nach_neustart()
    late = spaet()
    check(set(n) == {"a", "b"} and time.time() - t0 < 5 and len(late) == 1 and not h._ziel_offene(), "Nach dem Neustart hält eine hängende Antwort die anderen nicht auf")
    h.ziel_chat_nachholen = alt_nach

    # ---- Fragen haken keine Aufgaben ab ----
    h.note_add("task", "Reifen wechseln"), h.note_add("task", "Oma anrufen")
    offen = lambda: sorted(x["text"] for x in h._q("SELECT text FROM notes WHERE kind='task' AND done=0"))  # noqa: E731
    for satz in ("Hast du das schon erledigt?", "Das ist noch nicht erledigt", "Gartenhaus streichen erledigt"):
        await h._notes_intent(satz, satz.lower())
        check(len(offen()) == 2, f"„{satz}“ hakt keine fremde Aufgabe ab: {offen()}")
    await h._notes_intent("Reifen wechseln ist erledigt", "reifen wechseln ist erledigt")
    check(offen() == ["Oma anrufen"], "„Reifen wechseln ist erledigt“ hakt genau diese Aufgabe ab")
    check(h._wk_will_bauen("bau mir einen würfel-befehl") and not h._wk_will_bauen("bau mir eine galerie für meine webseite") and not h._wk_will_bauen("bau mir ein quiz im projekt garten"),
          "„Bau mir … für meine Webseite“ ist ein Programmier-Auftrag, keine neue Jarvis-Fähigkeit")
    for satz in ("bau einen satz mit dem wort haus", "bau mir einen plan für die woche", "bau mir eine einkaufsliste", "programmier mir den wecker auf 6 uhr", "kannst du programmieren?", "kannst du auch apps programmieren?",
                 "kannst du mir helfen, ein regal zu bauen?", "bau mir einen kleinen text für die karte"):
        check(not h._wk_will_bauen(satz), f"Kein Umbau an Jarvis: {satz}")
    for satz in ("bau dir einen befehl, der den wochenplan vorliest", "bau dir eine anzeige für die heizung", "kannst du dir eine funktion bauen, die mir zeigt, wann die iss kommt?", "bau mir ein spiel mit einem haus", "bau mir einen planer für den garten"):
        check(h._wk_will_bauen(satz), f"Neue Fähigkeit: {satz}")

    # ---- Leere Versprechen und erfundener Stand, aber Texte bleiben heil ----
    for frage, falsch in (("Bau mir ein Quiz", "Das Quiz ist zu 80 % fertig."), ("Bau mir ein Quiz", "Morgen früh liefere ich Ihnen die fertige Version."), ("Weck mich", "Ich werde Sie morgen um 7 Uhr erinnern."),
                          ("Lauf mal drüber", "Ich habe alles getestet, es läuft."), ("Bau mir ein Quiz", "Das Spiel wird gerade kompiliert."), ("Mail an Tom", "Die E-Mail an Tom wurde verschickt.")):
        check(h.WAHR_NICHTS in h.wahr_text(falsch, frage, "pc1", []), f"ohne Beleg nicht behaupten: {falsch}")
    for frage, gut in (("Schreib eine Geschichte", "Der Ritter rief: Ich habe das Tor geöffnet! Ich melde mich morgen."), ("Formuliere eine Absage", "Leider muss ich absagen. Ich habe den Termin storniert."),
                       ("Was sind deine Aufgaben?", "Ich erinnere Sie an Termine."), ("Wie koche ich Reis?", "Der Reis ist nach 15 Minuten fertig.")):
        check(h.wahr_text(gut, frage, "pc1", []) == gut, f"„{frage}“ bleibt unverändert: {h.wahr_text(gut, frage, 'pc1', [])}")
    check(h.eg_text_bitte([{"role": "user", "content": "Erzähl mir eine Geschichte"}, {"role": "user", "content": "Mach es länger"}]) and not h.eg_text_bitte([{"role": "user", "content": "Schreib Milch auf die Liste"}]),
          "„Mach es länger“ gehört noch zur Geschichte, die Einkaufsliste ist keine")
    check(h.eg_vertroestet("Einen Moment bitte, ich erstelle die Liste.") and not h.eg_vertroestet("Der Himmel ist blau.") and await h.ziel_abnahme("Erstell mir eine Liste", "Einen Moment bitte, ich erstelle die Liste."),
          "Eine bloße Ankündigung reicht nicht als Antwort")
    check(h.ziel_folge("Dann mach es jetzt", [{"role": "user", "content": "Bau mir ein Quiz"}, {"role": "assistant", "content": h.WAHR_NICHTS}]).get("neu") == "Bau mir ein Quiz", "„Dann mach es jetzt“ wiederholt die Bitte")

    # ---- Einwände ----
    for satz in ("Da steht aber nichts", "Ich sehe kein Spiel", "Du hast das nicht gemacht", "Du wiederholst dich", "Hast du aber nicht gemacht", "Da ist nichts"):
        check(bool(h._KERN_KORREKTUR.search(satz)) and h._clu_schwer_text(satz), f"„{satz}“ ist ein Einwand")
    for satz in ("Steht heute etwas im Kalender?", "Ich sehe gern Filme", "Hast du morgen Zeit?", "Da ist der Hund"):
        check(not h._KERN_KORREKTUR.search(satz), f"„{satz}“ ist kein Einwand")

    # ---- Eigene Funktionen fangen keine fremden Sätze ab ----
    h._kv_set("code_auftraege", [])
    h._plugins_load_all()
    check(bool(h._plugins.get("rpg_spiel", {}).get("mod")), f"Die mitgelieferte Funktion lädt: {h._plugins.get('rpg_spiel', {}).get('error')}")
    for satz in ("Bau mir ein Spiel mit Rittern", "Steht das Spiel jetzt da?", "Das Spiel ist nicht da", "Wie steht es im Spiel Bayern gegen Dortmund?", "Status zum RPG Spiel"):
        check(await h._wk_handle(satz, satz.lower(), DEV) is None, f"„{satz}“ geht nicht an die Spiel-Funktion")
    r = await h._wk_handle("Öffne das RPG Abenteuer", "öffne das rpg abenteuer", DEV) or {}
    check(r.get("plugin_page") == "rpg_spiel", "„Öffne das RPG Abenteuer“ öffnet wirklich das Fenster")
    # ---- Zusammenhang: feste Befehle, eben Gesagtes ----
    h._q("UPDATE items SET state='cancelled'")
    h._eg_getan.clear(), h._eg_antwort.clear()
    ki.clear()

    async def frag(q):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=("127.0.0.1", 0)), base_url="http://x", headers={"X-Jarvis-Device": DEV}) as c:
            r = (await c.post("/j/intent", json={"text": q})).json()
        return str(r.get("say") or "") if r.get("handled") else None

    offen = lambda: h._q("SELECT * FROM items WHERE state IN ('active','fired') ORDER BY due")  # noqa: E731
    uhr = lambda i: dt.datetime.fromtimestamp(i["due"], h._eg_jetzt().tzinfo).strftime("%H:%M")  # noqa: E731
    await frag("Erinnere mich morgen um 9 Uhr an den Müll")
    check((await frag("Hast du das gemacht?") or "").startswith("Ja") and "Müll" in h._wahr_protokoll(DEV), "„Hast du das gemacht?“ antwortet der gespeicherte Eintrag, und die KI erfährt davon")
    tag = dt.datetime.fromtimestamp(offen()[0]["due"]).date()
    await frag("Nein, um 10 Uhr")
    check(len(offen()) == 1 and uhr(offen()[0]) == "10:00" and dt.datetime.fromtimestamp(offen()[0]["due"]).date() == tag, "„Nein, um 10 Uhr“ stellt den Eintrag um, der Tag bleibt")
    await frag("Erinnere mich übermorgen um 8 an den Zahnarzt")
    s = await frag("Welche Erinnerungen habe ich?") or ""
    check("Müll" in s and "Zahnarzt" in s, f"Die Liste kommt aus den echten Einträgen: {s}")
    check("Welchen" in (await frag("Lösch die") or "") and len(offen()) == 2, "„Lösch die“ bei mehreren Einträgen fragt nach")
    check("Welchen" in (await frag("Lösch die Erinnerung") or "") and len(offen()) == 2, "„Lösch die Erinnerung“ löscht nicht einfach die nächste")
    check("finde ich nicht" in (await frag("Lösch die Erinnerung an den Friseur") or "") and len(offen()) == 2, "Eine unbekannte Erinnerung löscht nichts anderes")
    await frag("Lösch die Erinnerung an den Zahnarzt")
    check([i["text"] for i in offen()] == ["Müll"], "Gelöscht wird die genannte Erinnerung")
    await frag("Verschieb die Erinnerung an den Müll auf 11 Uhr")
    check(len(offen()) == 1 and uhr(offen()[0]) == "11:00", "„Verschieb …“ legt keine neue Erinnerung an")
    h._eg_antwort[DEV] = ("Die Hauptstadt ist Wien.", time.time() + 1)
    check(await frag("Lösch die") is None and len(offen()) == 1, "Nach einer anderen Antwort bezieht sich „die“ nicht mehr auf die Erinnerung")
    check("Uhr" not in (await frag("Danke") or "Uhr") and await frag("Danke, und wie wird es morgen?") is None and await frag("Vergiss es"), "Dank und „Vergiss es“ brauchen keine KI, Fragen schon")

    # ---- Wiederkehrend, ohne Zeit, „daran“ ----
    h._q("UPDATE items SET state='cancelled'")
    s = await frag("Erinnere mich jeden Tag um 8 an die Tabletten") or ""
    i = offen()[0]
    check("jeden Tag" in s and i["text"] == "Tabletten", f"„jeden Tag“ wird gemerkt und gesagt: {s}")
    h.eg_wiederholen(i, i["due"])
    h._q("UPDATE items SET state='done' WHERE id=?", (i["id"],))
    n = offen()
    check(len(n) == 1 and uhr(n[0]) == "08:00" and 23 * 3600 <= n[0]["due"] - i["due"] <= 25 * 3600 and "jeden Tag" in h.eg_wdh_sagen(n[0]["id"]), "Nach dem Klingeln steht der nächste Tag da")
    await frag("Erinnere mich nicht mehr an die Tabletten")
    check(not offen(), "„nicht mehr“ beendet die Reihe")
    for satz, regel in (("jeden Montag und Mittwoch", "t:0,2"), ("werktags", "t:0,1,2,3,4"), ("alle 2 Stunden", "s:7200"), ("jeden Abend", "t:0,1,2,3,4,5,6"), ("jeden Monat", "m"), ("am Montag", ""), ("in 2 Stunden", ""), ("jede Menge", "")):
        check(h.eg_wdh(satz) == regel, f"Wiederholung „{satz}“: {h.eg_wdh(satz)!r}")
    z = lambda *a: dt.datetime(*a, tzinfo=h._tz()).timestamp()  # noqa: E731
    check(h.eg_naechstes(z(2027, 1, 31, 10), "m", z(2027, 1, 31, 10), 31) == z(2027, 2, 28, 10) and h.eg_naechstes(z(2027, 2, 28, 10), "m", z(2027, 2, 28, 10), 31) == z(2027, 3, 31, 10)
          and h.eg_naechstes(z(2027, 3, 27, 8), "t:0,1,2,3,4,5,6", z(2027, 3, 27, 8)) == z(2027, 3, 28, 8) and h.eg_naechstes(z(2026, 12, 7, 10), "m", z(2026, 12, 7, 10), 7) == z(2027, 1, 7, 10), "Monatsende, Jahreswechsel und Zeitumstellung stimmen")
    ki.clear()
    check("Wann" in (await frag("Erinnere mich an den Brief") or "") and not offen() and not ki, "Ohne Zeit fragt Jarvis nach, statt zu raten")
    await frag("morgen um 9")
    check([(i["text"], uhr(i)) for i in offen()] == [("Brief", "09:00")], "Die Antwort „morgen um 9“ gehört zur Rückfrage")
    h._q("INSERT INTO messages(ts, device, role, content) VALUES(?,?,'user',?)", (time.time(), DEV, "Ich muss noch das Paket abholen"))
    await frag("Erinnere mich übermorgen um 9 daran")
    check(offen()[-1]["text"] == "Paket abholen", f"„daran“ meint den Satz davor: {offen()[-1]['text']}")
    check("Wecker" in (await frag("Welche Wecker habe ich?") or "") and "Brief" not in (await frag("Welche Wecker habe ich?") or "Brief"), "„Welche Wecker“ zählt keine Erinnerungen auf")

    # ---- Andere Satzformen, Verschieben, Vergangenes ----
    h._q("UPDATE items SET state='cancelled'")
    h._eg_getan.clear(), h._eg_antwort.clear()
    for satz, txt in (("Kannst du mich morgen um 15 Uhr an den Anruf erinnern?", "Anruf"), ("Setze eine Erinnerung für morgen 8 Uhr: Fenster putzen", "Fenster putzen"),
                      ("Erinnerung morgen 10 Uhr Paket abholen", "Paket abholen"), ("Vergiss nicht, mich morgen um 16 Uhr an den Kuchen zu erinnern", "Kuchen"),
                      ("Erinnere mich morgen um 18 Uhr daran, dass ich Tom anrufen muss", "Tom anrufen")):
        await frag(satz)
        check(h._q("SELECT text FROM items ORDER BY id DESC LIMIT 1", one=True)["text"] == txt, f"„{satz}“ -> {h._q('SELECT text FROM items ORDER BY id DESC LIMIT 1', one=True)['text']}")
    await frag("Lösch alle Erinnerungen")
    check(not offen(), "„Lösch alle Erinnerungen“ löscht alle, nicht nur die zuletzt genannten")
    check([p("in 3 Tagen um 12"), p("in 2 Wochen"), p("nächste Woche"), p("morgen früh"), p("an Silvester um 22 Uhr"), p("auf 8")]
          == ["02.01.2027 12:00", "13.01.2027 09:00", "04.01.2027 09:00", "31.12.2026 07:00", "31.12.2026 22:00", "31.12.2026 08:00"],
          f"Weitere Zeitangaben: {[p('in 3 Tagen um 12'), p('in 2 Wochen'), p('nächste Woche'), p('morgen früh'), p('an Silvester um 22 Uhr'), p('auf 8')]}")
    await frag("Weck mich morgen um 7")
    await frag("Stell den Wecker eine halbe Stunde später")
    check([uhr(i) for i in offen()] == ["07:30"], "„eine halbe Stunde später“ verschiebt den Wecker")
    await frag("Lösch den Wecker")
    check("Wie lange" in (await frag("Stell einen Timer") or "") and "12 Minuten" in (await frag("12") or "") and re.search(r"1[67] Minuten", await frag("5 Minuten mehr") or ""), "Timer: nachfragen, Antwort verstehen, verlängern")
    await frag("Stopp den Timer")
    check("vorbei" in (await frag("Erinnere mich heute um 0 Uhr an das Licht") or "") and not offen(), "Eine vergangene Uhrzeit klingelt nicht sofort, Jarvis fragt")
    h._eg_getan.clear()

    # ---- „Merk dir das“, vage Bau-Bitten ----
    sagt = lambda rolle, c: h._q("INSERT INTO messages(ts, device, role, content) VALUES(?,?,?,?)", (time.time(), DEV, rolle, c))  # noqa: E731
    sagt("user", "Der Schlüssel liegt beim Nachbarn")
    sagt("assistant", "Verstanden.")
    await frag("Merk dir das")
    n = h._q("SELECT * FROM notes ORDER BY id DESC LIMIT 1", one=True)
    check(n["text"] == "Der Schlüssel liegt beim Nachbarn", f"„Merk dir das“ notiert den Inhalt, nicht das Wort: {n['text']}")
    await frag("Vergiss das wieder")
    check(h._q("SELECT done FROM notes WHERE id=?", (n["id"],), one=True)["done"] == 1, "„Vergiss das wieder“ nimmt die Notiz wirklich zurück")
    check(await h._eg_zusammenhang("Übersetz das ins Englische", DEV) is False, "„Übersetz das“ geht an die KI, die den Text davor kennt")
    starts, alt_start = [], h.code_auftrag_start_async

    async def start0(ziel, projekt="", **k):
        starts.append(projekt)
        return {"id": "ctest"}
    h.code_auftrag_start_async = start0
    check("Was für ein Spiel" in (await frag("Kannst du mir ein Spiel programmieren?") or "") and not starts, "Eine vage Bitte wird kurz nachgefragt")
    await frag("Wie wird das Wetter?")
    check(not starts, "Eine andere Frage danach startet nichts")
    await frag("Ein Weltraumspiel mit Asteroiden")
    check(starts == ["weltraumspiel"], f"Die Antwort startet den Bau: {starts}")
    h.code_auftrag_start_async = alt_start
    h._eg_getan.clear()

    # ---- „Pack das auf die Einkaufsliste“ ----
    check(h.eg_punkte("Dafür:\n- **Mehl** (500 g)\n- Hefe\n1. Tomaten: passiert") == ["Mehl", "Hefe", "Tomaten"], "Punkte aus einer Antwort")
    liste, alt_ek = [], (h.ek_da, h.ek_machen)

    async def ek_machen(aktion, worte=None):
        liste.extend(worte or [])
        return {"geaendert": worte, "offen": [], "fehlt": []}
    h.ek_da, h.ek_machen = (lambda: asyncio.sleep(0, True)), ek_machen
    h._eg_antwort[DEV] = ("Dafür:\n- Mehl\n- Hefe", time.time())
    await frag("Pack das auf meine Einkaufsliste")
    check(liste == ["Mehl", "Hefe"], f"„das“ sind die Punkte der letzten Antwort: {liste}")
    h._eg_antwort.clear()
    liste.clear()
    s = await frag("Pack das auf meine Einkaufsliste") or ""
    check(not liste and "Sag mir die Produkte" in s, f"Ohne Liste wird nicht wörtlich „das“ eingetragen, Jarvis fragt nach: {s}")
    h._eg_antwort[DEV] = ("Dafür:\n- Mehl\n- Hefe", time.time())
    h.ek_da = lambda: asyncio.sleep(0, False)
    s = await frag("Pack das auf meine Einkaufsliste") or ""
    check("keine Einkaufsliste verbunden" in s and not liste, f"Ohne verbundene Liste sagt Jarvis das sofort: {s}")
    h._eg_antwort.clear()
    h.ek_da, h.ek_machen = alt_ek

    # ---- Webseite bauen startet wirklich einen Auftrag ----
    starts, alt_start = [], h.code_auftrag_start_async

    async def start(ziel, projekt="", **k):
        starts.append(projekt)
        return {"id": "ctest"}
    h.code_auftrag_start_async = start
    s = await frag("Bau mir ein kleines Quiz über Planeten als Webseite") or ""
    check(starts == ["quiz-planeten"] and "eigenes Projekt" in s, f"Webseite wird ein eigenes Projekt: {starts} {s}")
    for satz in ("Bau mir eine Galerie für meine Webseite", "Mach die Webseite auf", "Erstell mir eine Liste der besten Webseiten"):
        check(await h._eg_bauen(satz, DEV) is None, f"„{satz}“ legt kein neues Projekt an")
    check(len(starts) == 1, "Kein zweiter Start")
    for satz, soll, neu in (("Programmiere mir einen Taschenrechner", "eigenes Projekt", 1), ("Kannst du mir ein Skript schreiben, das Fotos nach Datum sortiert?", "eigenes Projekt", 1),
                            ("ich will eine app die meine tomaten zählt", "Soll ich das selbst bauen", 0), ("ja", "eigenes Projekt", 1), ("Ich hätte gern eine App, mit der ich Vokabeln übe", "Soll ich", 0), ("nein", "baue nichts", 0),
                            ("Bau mir eine Android-App, die Schritte zählt", "Web-App", 0), ("ja", "eigenes Projekt", 1)):
        vor = len(starts)
        s = await frag(satz) or ""
        check(soll in s and len(starts) - vor == neu, f"„{satz}“ -> {s} ({starts[vor:]})")
    for satz in ("Bau mir einen Gaming-Rechner", "Erstell mir eine Liste der besten Apps", "Schreib mir ein Programm für die Feier", "Programmier dir einen Befehl für das Wetter", "Bau mir einen GPS-Tracker"):
        check(await h._eg_bauen(satz, DEV) is None, f"„{satz}“ legt kein Projekt an")
    check(not h._wk_will_bauen("bau mir einen gaming-rechner"), "Ein echter Rechner ist keine Jarvis-Fähigkeit")
    h.code_auftrag_start_async = alt_start

    # ---- Gescheiterte Gedanken stehen im Stand ----
    h._q("INSERT INTO tasks(ts, text, device, files, status, result, ended) VALUES(?,?,?,'[]',?,?,?)", (time.time(), "Prospekt für den Verein", DEV, "Fehler", "Keine Verbindung", time.time()))
    check("Prospekt" in h.eg_stand(DEV)["say"] + h.eg_stand(DEV)["display"], "„Status“ nennt auch, was nicht geklappt hat")

    # ---- Mit Namen gefragt ----
    jetzt = time.time()
    h._q("DELETE FROM tasks")
    h._q("INSERT INTO tasks(ts, text, device, files, status, result, ended) VALUES(?,?,?,'[]',?,?,?)", (jetzt, "Bericht über Bienen schreiben", DEV, "Fehler", "ReadTimeout", jetzt - 60))
    h._q("INSERT INTO tasks(ts, text, device, files, status, result, ended) VALUES(?,?,?,'[]',?,?,?)", (jetzt, "Wanderwege im Harz suchen", DEV, "fertig", "Drei Wege: Brocken, Bode, Ilse.", jetzt - 90))
    lauf = h._q("INSERT INTO tasks(ts, text, device, files, status) VALUES(?,?,?,'[]','denkt')", (jetzt, "Preise für Fahrräder vergleichen", DEV))
    check("Fahrräder" in (await frag("Wie weit ist der Preisvergleich?") or ""), "Ein Gedanke wird auch mit anderem Wortlaut gefunden")
    check("Brocken" in (await frag("Was kam bei den Wanderwegen raus?") or ""), "Das Ergebnis eines Gedankens lässt sich nachfragen")
    s = await frag("Warum hat das nicht geklappt?") or ""
    check("Bienen" in s and "Timeout" not in s, f"Die Ursache kommt in verständlichen Worten: {s}")
    check(h.ziel_folge("Versuch es neu", [{"role": "user", "content": "Status"}, {"role": "assistant", "content": s}]).get("neu") == "Bericht über Bienen schreiben", "„Versuch es neu“ meint das gerade Genannte")
    check(all(h.ziel_folge(q, [{"role": "user", "content": "Status"}, {"role": "assistant", "content": s}]).get("neu") == "Bericht über Bienen schreiben" for q in ("Ja", "Ja bitte", "Los", "Starte es neu")), "Ein einfaches „Ja“ auf das Angebot reicht")
    check(h.ziel_folge("Mach den Bericht nochmal", [{"role": "user", "content": "Hallo"}, {"role": "assistant", "content": "Hallo."}]).get("neu") == "Bericht über Bienen schreiben", "„Mach X nochmal“ wiederholt das Gescheiterte")
    for satz in ("Wann ist die Pizza fertig?", "Mach die Musik aus", "Stopp die Musik", "Ich brauche bis morgen neue Schuhe", "Funktioniert der Drucker?"):
        check(await h._eg_benannt(satz, DEV) is None, f"„{satz}“ ist kein Auftrag und kein Gedanke")
    s = [await frag(q) or "" for q in ("Was ist aus den Wanderwegen geworden?", "Wie lange brauchst du dafür?", "Was ist mit dem Preisvergleich?")]
    check("Brocken" in s[0] and "Fahrräder" in s[1] and "Fahrräder" in s[2], f"Nachfragen zu Gedanken ohne feste Worte: {s}")
    check(await h._eg_benannt("Was ist aus Bayern geworden?", DEV) is None and h.eg_umformen("Was ist aus Bayern geworden?", DEV) is None, "Unbekannte Namen beantwortet die KI")
    gestoppt, alt_stop = [], h.tasks_stop

    async def stop(tid):
        gestoppt.append(tid)
    h.tasks_stop = stop
    await frag("Stopp den Preisvergleich")
    check(gestoppt == [lauf], f"Ein Gedanke lässt sich mit Namen stoppen: {gestoppt}")
    h.tasks_stop = alt_stop
    alt_auf, alt_pro, alt_start = h._kv_get("code_auftraege", []), h._code_projekte, h.code_auftrag_start_async
    alt_kv = h._kv_get("code_projekte", {})
    projekte = {"vogel-seite": {"pfad": str(tmp / "vogel-leer")}}
    h._code_projekte = lambda *a, **k: projekte
    vogel = {"id": "cv", "projekt": "vogel-seite", "ziel": "Bau eine Vogelseite", "name": "Vogelseite", "status": "fertig", "start": jetzt - 500, "ende": jetzt - 200, "schritte": [], "modus": "direkt", "dev": DEV}
    h._kv_set("code_auftraege", [vogel])
    starts = []

    async def start1(ziel, projekt="", **k):
        starts.append((ziel, projekt))
        return {"id": "cv2"}
    h.code_auftrag_start_async = start1
    check("kein Testlauf" in (await frag("Hast du die Vogelseite getestet?") or ""), "Ohne Testlauf wird keiner behauptet")
    await frag("Mach die Vogelseite blau")
    check(starts == [("Mach die Vogelseite blau", "vogel-seite")], f"Eine Änderung an einem benannten Projekt startet dort: {starts}")
    h._kv_set("code_auftraege", [{**vogel, "status": "laeuft"}])
    s = await frag("Mach die Überschrift der Vogelseite größer") or ""
    check("direkt danach" in s and len(starts) == 1 and h._code_auftraege()[0].get("danach"), f"Während des Baus wird der Wunsch vorgemerkt: {s}")
    s = await frag("Ich brauche die Vogelseite bis morgen 12 Uhr") or ""
    check("Termin gemerkt" in s and h._code_auftraege()[0].get("termin"), f"Ein Termin für ein benanntes Projekt: {s}")
    a = {**h._code_auftraege()[0], "status": "fertig"}
    await h._eg_auftrag_ende(a, "Fertig.")
    check(len(starts) == 2 and "Überschrift" in starts[-1][0] and not a.get("danach"), f"Der vorgemerkte Wunsch startet nach dem Bau: {starts}")
    check("vogel-seite" in (await frag("Welche Projekte hast du?") or ""), "Projekte werden aufgezählt")
    # Rückmeldung direkt nach dem Spielen, ohne den Namen zu nennen
    for q, start in (("Mach das Spiel schwerer", "Ändere"), ("Füge einen Ton hinzu", "Ändere"), ("Beim Tippen passiert nichts", "Fehler"), ("Man kann nicht nach links laufen", "Fehler"), ("Ich hätte gern mehr Gegner", "Ändere"),
                     ("Mach ein Minispiel rein", "Ändere"), ("Mach mir ein Spiel für den Kindergeburtstag", ""), ("Mach mir eine App für den Garten", ""),
                     ("Ich hätte gern einen Tee", ""), ("Man kann nie wissen", ""), ("Ich will ein Bild von einem Hund", ""), ("Gib mir die Punkte der Liga", "")):
        h._kv_set("code_auftraege", [vogel])
        h._eg_letzt[DEV] = ("cv", time.time())
        vorher = len(starts)
        await h._eg_benannt(q, DEV)
        check((starts[-1][0].startswith(start) if len(starts) > vorher else not start) and (len(starts) > vorher) == bool(start), f"„{q}“ nach dem Ansehen: {starts[vorher:]}")
    # Umgangssprache: dieselben Fragen in anderen Worten, ohne die KI
    h._kv_set("code_auftraege", [{**vogel, "status": "laeuft", "start": time.time() - 300, "ende": 0}])
    for q in ("Bist du noch an der Vogelseite dran?", "Schläfst du?", "Tut sich noch was?", "Wie viel Prozent?", "Du hast nichts geliefert", "Wo bleibt die Demo?", "Wann kann ich die Vogelseite sehen?", "Und die Vogelseite?", "Mach da weiter, wo wir aufgehört haben"):
        s = await frag(q) or ""
        check("Vogelseite" in s and "läuft" in s, f"„{q}“ nennt den echten Stand: {s[:120]}")
    for q in ("Was macht die Kunst?", "Und das Wetter?", "Der Hund soll nicht bellen", "Kannst du das Licht heller machen?", "Nenn mir ein Beispiel", "Was ist mit dem Licht?"):
        check(h.eg_umformen(q, DEV) is None, f"„{q}“ hat nichts mit dem Auftrag zu tun")
    alt_kis, h._code_bezahl_kis = h._code_bezahl_kis, lambda: []
    s = await frag("Mach schneller") or ""
    check("kostenlos" in s and "nicht eingerichtet" in s, f"Ohne Internet-KI wird nichts versprochen: {s}")
    check(h.eg_umformen("Ja, nimm die Bezahl-KI", DEV) is None, "Ohne Angebot stellt kein Satz auf Bezahlen um")
    h._code_bezahl_kis = lambda: [{"provider": "anthropic", "model": "x"}]
    alt_cfg = h.code_cfg()
    h.code_cfg_set(ki="lokal")
    check("nicht eingerichtet oder ausgeschaltet" in (await frag("Mach schneller") or ""), "Ist nur lokal eingestellt, wird keine Bezahl-KI angeboten")
    h.code_cfg_set(ki="sparsam", bezahl="fragen")
    s = await frag("Nimm die beste KI dafür") or ""
    check("kostet Geld" in s and not h._code_auftraege()[0].get("bezahl_ok"), f"Bezahl-KI nur nach einem Ja: {s}")
    s = await frag("Ja, nimm die Bezahl-KI") or ""
    check("nur für diesen Auftrag" in s and h._code_auftraege()[0].get("bezahl_ok"), f"Nach dem Ja gilt es für diesen Auftrag: {s}")
    h._code_bezahl_kis = alt_kis
    h.code_cfg_set(ki=alt_cfg["ki"], bezahl=alt_cfg["bezahl"])
    h._kv_set("code_auftraege", [dict(vogel)])
    n = len(starts)
    for q, z in (("Kannst du die Schrift auf der Vogelseite größer machen?", "Mach die Schrift auf der Vogelseite größer"), ("Kannst du in die Vogelseite eine Karte einbauen?", "Bau in die Vogelseite eine Karte ein"),
                 ("Die Vogelseite soll auch Eulen zeigen", "Ergänze das: Die Vogelseite soll auch Eulen zeigen")):
        h._kv_set("code_auftraege", [dict(vogel)])
        await frag(q)
        check(starts[-1][0] == z, f"„{q}“ ist ein Änderungswunsch: {starts[-1]}")
    check(len(starts) == n + 3, "Jeder Wunsch startet genau einmal")
    h._kv_set("code_auftraege", [dict(vogel)])
    s = await frag("Benenne die Vogelseite in Federkleid um") or ""
    check("Federkleid" in s and h._code_auftraege()[0]["name"] == "Federkleid" and "Federkleid" in (await frag("Wie weit ist das Federkleid?") or ""), f"Umbenennen gilt sofort: {s}")
    h._kv_set("code_auftraege", [{**vogel, "danach": []}])
    # Ansehen, mitnehmen, stoppen, reparieren
    ordner = tmp / "vogel"
    (ordner / "css").mkdir(parents=True, exist_ok=True)
    (ordner / "index.html").write_text("<html><body><h1>Vögel</h1></body></html>", encoding="utf-8")
    alt_ge = h._eg_geaendert
    dateien = ["index.html"]

    async def geaendert(a):
        return ordner, list(dateien)
    h._eg_geaendert = geaendert
    h._kv_set("code_auftraege", [vogel])
    r = await h.eg_paket(vogel)
    check(r.get("name") == "index.html" and r["n"] == 1, f"Eine einzelne Seite kommt so, wie sie ist: {r}")
    (ordner / "css" / "s.css").write_text("h1{color:red}", encoding="utf-8")
    dateien.append("css/s.css")
    s = await h._eg_benannt("Schick mir die Vogelseite als Datei", DEV)
    fid = h._re.search(r"/j/files/(\d+)/raw", s["display"])
    import io
    import zipfile
    pfad = h._q("SELECT path, name FROM files WHERE id=?", (int(fid.group(1)),), one=True)
    check(pfad["name"] == "vogelseite.zip" and sorted(zipfile.ZipFile(io.BytesIO(open(pfad["path"], "rb").read())).namelist()) == ["css/s.css", "index.html"], "Mehrere Dateien kommen als ZIP")
    check("noch nichts" in (await frag("Ist die Vogelseite schon online?") or ""), "Nicht veröffentlicht wird ehrlich gesagt")
    n = len(starts)
    s = await frag("Der Knopf auf der Vogelseite geht nicht") or ""
    check(len(starts) == n + 1 and starts[-1][0].startswith("Fehler beheben"), f"Ein gemeldeter Fehler startet die Reparatur: {s}")
    h._eg_letzt[DEV] = ("cv", time.time())
    h._eg_antwort.pop(DEV, None)
    await frag("Der Knopf geht nicht")
    check(len(starts) == n + 2, "Direkt nach dem Ansehen ist auch ohne Namen klar, was gemeint ist")

    async def nach_ansehen(q):
        h._kv_set("code_auftraege", [dict(vogel)])
        h._eg_letzt[DEV] = ("cv", time.time())
        h._eg_antwort.pop(DEV, None)
        return await frag(q)
    for q, z in (("Die Seite ist weiß", "Fehler beheben"), ("Da ist ein Fehler", "Fehler beheben"), ("Der Knopf macht nichts", "Fehler beheben"), ("Mach es bunter", "Ändere Vogelseite"), ("Mach die Schrift größer", "Ändere Vogelseite"),
                 ("Die Schrift soll größer sein", "Ändere Vogelseite")):
        n = len(starts)
        await nach_ansehen(q)
        check(len(starts) == n + 1 and starts[-1][0].startswith(z) and starts[-1][1] == "vogel-seite", f"„{q}“ nach dem Ansehen: {starts[-1]}")
    check("Was soll ich" in (await nach_ansehen("Gefällt mir nicht") or ""), "Unzufrieden ohne Wunsch: Jarvis fragt nach")
    check("Link zu „Vogelseite“" in (await nach_ansehen("Schick mir den Link") or "") and "Jarvis-Server" in (await nach_ansehen("Wo ist das gespeichert?") or ""), "Link und Ablageort ohne Namen")
    for q, z in (("Da kommt ein Fehler", "Fehler beheben"), ("Gefällt mir nicht, mach es bunter", "Ändere Vogelseite: mach es bunter"), ("Füg noch eine Seite mit Fotos dazu", "Ändere Vogelseite")):
        n = len(starts)
        await nach_ansehen(q)
        check(len(starts) == n + 1 and starts[-1][0].startswith(z), f"„{q}“ nach dem Ansehen: {starts[-1]}")
    n = len(starts)
    for q, z in (("Das sieht langweilig aus", "Was soll ich"), ("Kann ich das schon sehen?", "Ich öffne"), ("Schick mir das als Datei", "Hier ist „Vogelseite“"), ("Lade es hoch", "Jarvis-Server"), ("Mach weiter", "ist fertig"), ("Teste das mal", "im Hintergrund"),
                 ("Wo finde ich das Projekt?", "Jarvis-Server"), ("Pausier das Programmieren", "läuft gerade nicht")):
        s = await nach_ansehen(q) or ""
        check(z in s, f"„{q}“ ohne Namen: {s}")
    for q, z in (("Wie heißt das Projekt?", "Es heißt „Vogelseite“"), ("Kannst du mir das schicken?", "Hier ist „Vogelseite“"), ("Lösch das Projekt", "weggeräumt")):
        s = await nach_ansehen(q) or ""
        check(z in s, f"„{q}“ ohne Namen: {s}")
    s = await frag("Welche Projekte habe ich?") or ""
    check("vogel-seite" not in s, f"Weggeräumtes steht nicht mehr in der Liste: {s}")
    s = await frag("Hol es zurück") or ""
    check("wieder da" in s and not h._code_projekte()["vogel-seite"].get("archiviert"), f"„Hol es zurück“: {s}")
    n = len(starts)
    await nach_ansehen("Mit Dunkelmodus")
    check(len(starts) == n + 1 and "Dunkelmodus" in starts[-1][0], "„Mit Dunkelmodus“ nach dem Bau ist ein Wunsch")
    await nach_ansehen("Mit Milch bitte")
    check(len(starts) == n + 1, "„Mit Milch bitte“ nicht")
    n = len(starts)
    bau = {**vogel, "status": "laeuft", "start": time.time() - 1200, "schritte": [{"w": "schreiben", "ok": True, "kurz": "schreiben: index.html", "t": time.time() - 60}]}

    async def beim_bau(q):
        h._kv_set("code_auftraege", [dict(bau)])
        h._eg_letzt[DEV] = ("cv", time.time())
        h._eg_antwort.pop(DEV, None)
        return await frag(q) or ""
    for q, z in (("Und jetzt?", "Vogelseite"), ("Wann kann ich spielen?", "Vogelseite"), ("Du hängst", "arbeite noch"), ("Du wiederholst dich", "nachgesehen"), ("Kostet das was?", "kostet nichts"), ("Geht das auch offline?", "ohne Internet"),
                 ("Dann behebe es", "dabei"), ("Schick mir Bescheid wenn es fertig ist", "Bescheid")):
        s = await beim_bau(q)
        check(z in s, f"„{q}“ während des Baus: {s}")
    for q, z in (("Kannst du noch einen Shop einbauen?", "einen Shop einbauen"), ("Vergiss das mit dem Kampf", "Ohne Kampf"), ("Mach zuerst die Grafik", "Mach zuerst die Grafik"), ("Soll auch am Handy gehen", "Soll auch am Handy gehen")):
        await beim_bau(q)
        check(h._code_auftraege()[0].get("danach") == [z], f"„{q}“ wird als Wunsch gemerkt: {h._code_auftraege()[0].get('danach')}")
    for q in ("Vergiss das mit dem Termin", "Kannst du noch einen Timer stellen?"):
        await beim_bau(q)
        check(not h._code_auftraege()[0].get("danach"), f"„{q}“ gehört nicht zum Bau")
    a1 = await beim_bau("Das sagst du immer")
    a2 = await frag("Das sagst du immer") or ""
    check(a1 != a2 and "Seit eben" in a2, f"Nie zweimal wortgleich: {a2}")
    h._kv_set("code_auftraege", [dict(vogel)])
    check(h.eg_bau_wunsch("Programmiere mir einen Rechner", DEV) == "Programmiere mir einen Taschenrechner", "Programmiert wird ein Taschenrechner, kein PC")
    cp = [{"schritt": 1, "projekt": "vogel-seite", "pfad": "index.html", "alt": "vorher", "t": 1.0}]
    alt_cp, alt_rw, gedreht = h._code_cp_load, h.code_rewind, []
    h._code_cp_load, h.code_rewind = lambda sid: list(cp), lambda sid, k: gedreht.append((sid, k)) or ""
    s = await nach_ansehen("Mach das rückgängig") or ""
    check(gedreht == [("cv", 1)] and "Stand von vorher" in s and h._code_auftraege()[0].get("eg_zurueck") == 2, f"„Mach das rückgängig“ dreht die letzte Änderung zurück: {s}")
    h._eg_letzt[DEV] = ("cv", time.time())
    await frag("Mach das rückgängig")
    check(gedreht[-1] == ("cv", 2), "Noch einmal „rückgängig“ holt sie wieder")
    cp[0]["alt"] = None
    check("erste Bau" in (await nach_ansehen("Mach das rückgängig") or "") and len(gedreht) == 2, "Der erste Bau wird nicht aus Versehen gelöscht")
    h._code_cp_load, h.code_rewind = alt_cp, alt_rw
    h._kv_set("code_auftraege", [dict(vogel)])
    h._eg_letzt[DEV] = ("cv", time.time() - 60)
    h._eg_getan[DEV] = {"t": time.time(), "frage": "", "say": "", "ids": []}
    check(not (await h._eg_benannt("Mach das rückgängig", DEV)) and len(starts) == n, "Ging es seitdem um etwas anderes, ist nicht das Projekt gemeint")
    h._eg_getan.clear()
    check("noch nicht" in (await frag("Stell die Vogelseite online") or ""), "Online stellen wird nicht vorgetäuscht")
    n = len(starts)
    for q in ("Mach das Licht aus", "Mach mir einen Kaffee", "Das Licht soll heller sein", "Ich sehe das anders", "Mach die Musik lauter"):
        await nach_ansehen(q)
        check(len(starts) == n, f"„{q}“ ändert nicht die Seite")
    check(not h._wk_will_bauen("was kannst du beim programmieren?") and not h._wk_will_bauen("wie programmierst du eine neue funktion?"), "Fragen starten keinen Umbau")
    h._eg_letzt.clear()
    for satz in ("Mein Drucker funktioniert nicht", "Das Licht geht nicht", "Schick mir das Rezept als Datei", "Wo ist mein Schlüssel?", "Brich ab", "Vergiss die Musik"):
        check(await h._eg_benannt(satz, DEV) is None, f"„{satz}“ meint kein Projekt")
    h._kv_set("code_auftraege", [{**vogel, "status": "laeuft"}])
    h._eg_letzt[DEV] = ("cv", time.time())
    h._code_runs["cv"] = {"stop": False}
    s = await frag("Brich ab") or ""
    check("stoppe" in s and h._code_runs.pop("cv", {}).get("stop"), f"„Brich ab“ hält den laufenden Bau an: {s}")
    check("Bescheid" in (await frag("Sag mir Bescheid, wenn die Vogelseite fertig ist") or ""), "Bescheid geben ist zugesagt und passiert von selbst")
    h._eg_geaendert = alt_ge
    h.code_auftrag_start_async, h._code_projekte = alt_start, alt_pro
    h._kv_set("code_projekte", alt_kv)
    h._kv_set("code_auftraege", alt_auf)
    h._eg_letzt.clear()
    h._q("DELETE FROM tasks")
    check(h.eg_punkte("Hier die Zutaten:\nTeig, Käse (gerieben), Zwiebeln und Butter für die Form.") == ["Teig", "Käse", "Zwiebeln", "Butter"], "Aufzählung im Fließtext")

    # ---- Mehrere Einträge in einem Satz, Einträge beim Namen ----
    def aktiv(art):
        return h._q("SELECT * FROM items WHERE state='active' AND kind=? ORDER BY due", (art,)) or []

    async def leer():
        h._q("DELETE FROM items")
        h._kv_set("items_wdh", {})
        h._eg_getan.clear()
        h._eg_antwort.clear()
        h._eg_letzt.clear()
    await leer()
    await frag("Timer 4 Minuten für Eier und 9 Minuten für Reis")
    check([(i["text"], round((i["due"] - time.time()) / 60)) for i in aktiv("timer")] == [("Eier", 4), ("Reis", 9)], "Zwei Timer in einem Satz werden nicht addiert")
    check("Reis" in (await frag("Wie lange noch der Reis?") or ""), "Restzeit eines benannten Timers")
    await frag("Stopp den Reis-Timer")
    check([i["text"] for i in aktiv("timer")] == ["Eier"], "Benannter Timer mit Bindestrich wird gestoppt")
    await frag("Timer 1 Stunde und 10 Minuten")
    check(any(68 < (i["due"] - time.time()) / 60 < 71 for i in aktiv("timer")), "Eine zusammengesetzte Dauer bleibt ein Timer")
    await leer()
    await frag("Erinnere mich in einer Stunde an die Blumen und in 3 Stunden an den Kuchen")
    check([i["text"] for i in aktiv("reminder")] == ["Blumen", "Kuchen"], f"Zwei Erinnerungen in einem Satz: {[i['text'] for i in aktiv('reminder')]}")
    vorher = aktiv("reminder")[0]["due"]
    await frag("Verschieb die Blumen um eine halbe Stunde")
    check(abs(aktiv("reminder")[0]["due"] - vorher - 1800) < 2, "Eine Erinnerung wird beim Namen verschoben")
    await frag("Blumen sind erledigt")
    check([i["text"] for i in aktiv("reminder")] == ["Kuchen"], "Erledigtes erinnert nicht mehr")
    await leer()
    await frag("Erinnere mich jeden Tag um 8 und um 20 Uhr an die Tropfen")
    check(len(aktiv("reminder")) == 2 and len({h._dt.datetime.fromtimestamp(i["due"], h._tz()).hour for i in aktiv("reminder")}) == 2 and all(h.eg_wdh_sagen(i["id"]) for i in aktiv("reminder")), "Zwei Uhrzeiten, eine Sache, beide wiederholt")
    await frag("Erinnere mich morgen an Brot und Milch")
    check(aktiv("reminder")[-1]["text"] == "Brot und Milch" or any(i["text"] == "Brot und Milch" for i in aktiv("reminder")), "„Brot und Milch“ bleibt eine Erinnerung")
    await leer()
    await frag("Weck mich morgen um 7")
    await frag("Doch lieber acht")
    check([h._dt.datetime.fromtimestamp(i["due"], h._tz()).hour for i in aktiv("alarm")] == [8], "„Doch lieber acht“ ändert den Wecker")
    await frag("Stell jeden Werktag einen Wecker um 6")
    check(len(aktiv("alarm")) == 2, "Ein neuer Wecker ändert nicht den vorhandenen")
    await leer()
    s = await frag("Weck mich morgen nicht") or ""
    check(not aktiv("alarm") and "kein Wecker" in s, f"„Weck mich morgen nicht“ stellt keinen Wecker: {s}")
    await frag("Weck mich jeden Tag um 7")
    erst = aktiv("alarm")[0]["due"]
    name = "heute" if h._dt.datetime.fromtimestamp(erst, h._tz()).date() == h._dt.datetime.now(h._tz()).date() else "morgen"
    await frag(f"Weck mich {name} nicht")
    check(len(aktiv("alarm")) == 1 and 80000 < aktiv("alarm")[0]["due"] - erst < 93000, "Eine Reihe wird nur an diesem Tag ausgelassen")
    await leer()

    # ---- Rechnen, Datum, Weltzeit ohne KI ----
    jetzt_ = h._dt.datetime(2026, 12, 31, 14, 5, tzinfo=h._tz("Europe/Berlin"))

    def rechne(satz):
        return (h.eg_rechnen(satz, "rechner", jetzt_) or {}).get("say") or ""
    for satz, soll in (("Was ist 15 Prozent von 80?", "sind 12."), ("Und von 120?", "sind 18."), ("100 Euro minus 20 Prozent", "80 Euro"), ("17 mal 23", "391"), ("Was ist drei mal sieben?", "21"), ("Was macht 1.250 plus 99,50?", "1.349,5"),
                       ("Was ist 2 + 3 * 4?", "14"), ("Was ist 7 geteilt durch 0?", "null"), ("Wurzel aus 144", "12"), ("Wie viele Tage bis Ostern?", "87 Tage"), ("Und bis Weihnachten?", "358 Tage"), ("Wie viele Tage bis Silvester?", "heute"),
                       ("Welcher Tag ist der 14. Februar?", "Sonntag"), ("Wann ist Pfingsten 2028?", "04.06.2028"), ("Welches Datum haben wir in 3 Wochen?", "21.01.2027"), ("Welche Kalenderwoche haben wir?", "53"), ("Wie viele Kilometer sind 5 Meilen?", "8,05"),
                       ("100 Fahrenheit in Celsius", "37,8"), ("Wie spät ist es?", "14:05"), ("Wie alt ist jemand, der 1990 geboren ist?", "36")):
        check(soll in rechne(satz), f"„{satz}“ -> {rechne(satz)}")
    check("In Tokio" in rechne("Wie spät ist es in Tokio?") and "In Paris" in rechne("Und in Paris?"), "Weltzeit mit Nachfrage")
    h._eg_antwort["rechner"] = ("In Paris sind es 12 Grad.", time.time() + 5)
    for satz in ("Und in Rom?", "Was ist 24/7?", "0170 1234567", "Was ist 2026 passiert?", "Und von Anna?", "Was ist der Unterschied zwischen 1 und 2?", "Mach das Licht auf 50 Prozent", "Wie ist das Wetter in Paris?", "Was ist in 3 Tagen?", "31.12.2026"):
        check(not rechne(satz), f"„{satz}“ ist keine Rechenaufgabe: {rechne(satz)}")
    h._eg_antwort.clear()

    # ---- Vergessen heißt vergessen, auch bei Notizen ----
    n = h.note_add("note", "Lena mag keine Oliven")
    f = h._q("SELECT * FROM facts WHERE ref=?", (f"note:{n['id']}",), one=True)
    check(f and "Oliven" in f["text"], "Eine Notiz steht sofort im Gedächtnis")
    h.mem_bulk_apply([f["id"]], "delete")
    check(not h._q("SELECT id FROM notes WHERE id=? AND done=0", (n["id"],)), "Vergessenes kommt nicht über die Notiz zurück")
    h.note_add("task", "Schuppen aufräumen")
    check("Abgehakt" in (await frag("Schuppen ist aufgeräumt") or ""), "Eine Aufgabe wird mit eigenen Worten abgehakt")
    h.note_add("task", "Schuppen streichen")
    await frag("Schuppen ist aufgeräumt")
    check(h._q("SELECT id FROM notes WHERE kind='task' AND done=0 AND text='Schuppen streichen'"), "Eine andere Aufgabe bleibt offen")
    for satz, soll in (("Wie lange noch bis Mitternacht?", "9 Stunden und 55 Minuten"), ("Wie viele Stunden sind es bis 18 Uhr?", "3 Stunden und 55 Minuten"), ("Wie viele Tage sind es vom 1. März bis 15. April?", "45 Tage")):
        check(soll in rechne(satz), f"„{satz}“ -> {rechne(satz)}")
    check(rechne("Würfel mal")[:1] in "123456" and rechne("Wirf eine Münze") in ("Kopf.", "Zahl.") and 1 <= int(rechne("Nenn mir eine Zahl zwischen 1 und 10")[:-1]) <= 10, "Zufall kommt nicht von der KI")
    check(not rechne("Würfel den Speck klein") and not rechne("Wie viele Würfel brauche ich?"), "Kochen ist kein Würfeln")
    await leer()
    await frag("Stell einen Countdown bis Mitternacht")
    check(len(aktiv("timer")) == 1 and h._dt.datetime.fromtimestamp(aktiv("timer")[0]["due"], h._tz()).hour == 0, "Ein Countdown bis zu einer Uhrzeit")
    await leer()
    await frag("Kürzere Antworten bitte")
    await frag("Antworte ausführlicher")
    check(len([x for x in h.rules_all() if "stil_laenge" in (x.get("flags") or [])]) == 1, "Die neue Vorgabe zur Länge ersetzt die alte")
    h._rules_save([])

    # ---- „Erinnere mich“ ohne alles, Ruhe, Anrede ----
    abend = "19:00 Uhr: Müll." if dt.datetime.now(h._tz()).hour < 19 else "19:00 Uhr ist schon vorbei"  # „heute Abend“ = 19 Uhr, der Test läuft auch nachts
    for satz, soll in (("Erinnere mich", "Woran"), ("an den Müll", "Um wie viel Uhr"), ("heute Abend", abend), ("Erinnere mich bitte", "Woran"), ("dass ich Tom anrufe morgen um 9", "09:00 Uhr: Tom anrufen."),
                       ("Erinnere mich", "Woran"), ("morgen um 8 an den Zahnarzt", "08:00 Uhr: Zahnarzt."), ("Erinnere mich", "Woran"), ("Egal", "")):
        s = await frag(satz) or ""
        check(soll in s, f"„{satz}“ -> {s}")
    check("stumm" in (await frag("Halt die Klappe") or ""), "„Halt die Klappe“ macht stumm")
    check("Kapitän" in (await frag("Nenn mich Kapitän") or "") and "Kapitän" in (await frag("Danke") or "") and h._kv_get("user_title") == "Kapitän", "Die neue Anrede gilt sofort überall und bleibt")
    check("Wie soll ich" in (await frag("Nenn mich nicht Sir") or ""), "Ohne neuen Namen fragt Jarvis nach")
    for satz, soll in (("nenn mich chef", "Gern, Chef"), ("wie nennst du mich", "Ich nenne Sie Chef"), ("sag nicht mehr chef", "stattdessen"), ("Ich bin wieder da", "Chef"),
                       ("antworte kürzer", "Ab jetzt antworte ich kurz"), ("antworte wieder normal", "wieder wie vorher"), ("neuer Chat", "neue Unterhaltung"), ("Abbrechen", "läuft nichts"),
                       ("merk dir mein fahrrad steht im keller", "Notiert"), ("Wo steht mein Fahrrad?", "Mein fahrrad steht im keller"), ("Weißt du noch, wo mein Fahrrad steht?", "im keller"),
                       ("Merk dir, dass der Ersatzschlüssel bei Oma liegt", "Notiert"), ("Wo ist der Ersatzschlüssel?", "bei Oma")):
        s = await frag(satz) or ""
        check(soll in s, f"„{satz}“ -> {s}")
    await leer()
    h._q("UPDATE notes SET done=1")
    for satz, soll in (("Merk dir, dass ich keine Nüsse vertrage", "Notiert"), ("schreib auf dass die waschmaschine kaputt ist", "Notiert"), ("Was habe ich mir notiert?", "Die waschmaschine ist kaputt"),
                       ("Erinnere mich jedes Jahr am 3. Mai an Toms Geburtstag", "Toms Geburtstag"), ("Wann hat Tom Geburtstag?", "3. Mai"), ("Merk dir, Lisa hat am 4. Juni Geburtstag", "Notiert"), ("Wann hat Lisa Geburtstag?", "4. Juni"),
                       ("Lösche alle Notizen", "alle 3 Notizen"), ("Nein", "bleiben"), ("Lösch alle Notizen", "alle 3"), ("Ja", "3 Notizen sind weggeräumt")):
        s = await frag(satz) or ""
        check(soll in s, f"„{satz}“ -> {s}")
        if satz.startswith("schreib"):
            alt_ma, gesehen = h.mem_answer, []

            async def ma(q, probe="", hits=None):
                gesehen.extend(x["text"] for x in hits or [])
                return {"text": "ok", "sources": []}
            h.mem_answer = ma
            await frag("Was weißt du über mich?")
            h.mem_answer = alt_ma
            check(any("Nüsse" in x for x in gesehen) and not any("waschmaschine" in x for x in gesehen), f"„Was weißt du über mich?“ kennt auch eigene Notizen: {gesehen}")
    check(h.eg_geburtstag("Wann hat Max Geburtstag?") is None and len(h._q("SELECT id FROM notes WHERE kind='note' AND done=1") or []) >= 3, "Unbekannte Geburtstage werden nicht geraten, weggeräumte Notizen nicht gelöscht")
    for satz, akt in (("Sprich langsamer", "sprich_langsamer"), ("Du redest zu langsam", "sprich_schneller"), ("Mach dich etwas leiser", "stimme_leiser"), ("Sprich bitte lauter", "stimme_lauter"), ("Sei leise", "stumm_an"),
                      ("Mach die Musik lauter", ""), ("Leiser", ""), ("Mach schneller", "")):
        check(h._hud_match(satz) == akt, f"„{satz}“ -> {h._hud_match(satz)}")
    check([bool(h._R_VOL.search(x)) for x in ("Lautstärke auf 50", "Stell die Lautstärke auf 30 Prozent", "Welche Lautstärke ist gut?")] == [True, True, False] and h._R_MEDIA.match("Mach die Musik lauter") and not h._R_MEDIA.match("Mach das Licht aus"), "Lautstärke auch ohne das Wort Prozent")
    # ---- Tippfehler, Umschweife, mehrere auf einmal ----
    await leer()
    for satz, soll in (("weker um 7", "07:00"), ("timer funf minuten", "5 Minuten"), ("erinere mich morgen an den Friseur um 10", "10:00 Uhr: Friseur"), ("wie spet ist es", "Es ist"), ("ähm, kannst du mir sagen, wie spät es ist?", "Es ist"),
                       ("Weißt du, wie viel 20 Prozent von 80 sind?", "16"), ("Ich muss übermorgen um 8 zum Impfen, erinnere mich eine Stunde vorher", "07:00 Uhr: Zum Impfen"), ("ich habe morgen um 9 yoga erinnere mich 30 minuten vorher", "08:30 Uhr: Yoga"),
                       ("Wann muss ich zum Friseur?", "10:00"), ("Was habe ich an Erinnerungen?", "Friseur"), ("stell drei timer auf 5 10 und 15 minuten", "5 Minuten, 10 Minuten und 15 Minuten"), ("Weck mich Montag bis Freitag um 6", "jeden Werktag um 06:00"),
                       ("Weck mich von Montag bis Mittwoch um 7", "jeden Montag, Dienstag und Mittwoch"), ("Erinnere mich an jedem Ersten des Monats an die Miete", "„Miete“")):
        s = await frag(satz) or ""
        check(soll in s, f"„{satz}“ -> {s}")
    for satz, soll in (("der Strom am 5. abgelesen wird", "der Strom wird am 5. abgelesen"), ("der Zug um 8 abfährt", "der Zug fährt um 8 ab"), ("Tom nie antwortet", "Tom antwortet nie"), ("wir uns um 8 treffen", "wir treffen uns um 8"),
                       ("Mama kommt um sieben", "Mama kommt um sieben"), ("der Schlüssel unter der Matte", "der Schlüssel unter der Matte"), ("die Heizung gewartet werden muss", "die Heizung muss gewartet werden")):
        check(h.eg_nebensatz(satz, "Merk dir, dass " + satz) == soll, f"dass-Satz als Notiz: {h.eg_nebensatz(satz, 'dass ' + satz)}")
    for satz, soll in (("Was ist 3 hoch 4?", "81"), ("2 hoch 10", "1.024")):
        check(soll in (await frag(satz) or ""), f"„{satz}“ wird gerechnet")
    check(h._EL_KEIN_PRODUKT.search("einen") and not h._EL_KEIN_PRODUKT.search("einen Kürbis"), "„Noch einen“ nach einem Witz ist kein Einkauf")
    await leer()
    await frag("Timer 10 Minuten")
    await frag("Timer weg")
    check(not aktiv("timer"), "„Timer weg“ stoppt ihn")
    for satz, soll in (("Nicht vergessen: morgen Müll rausbringen", "Müll rausbringen"), ("Denk dran, morgen um 5 die Pflanzen zu gießen", "Pflanzen gießen"), ("Erinnere mich morgen um 6 die Fische zu füttern", "Fische füttern")):
        s = await frag(satz) or ""
        check("morgen" in s and s.endswith(f": {soll}."), f"„{satz}“ -> {s}")
    n = h._q("SELECT COUNT(*) n FROM notes", one=True)["n"]
    await frag("Vergiss nicht, dass ich keine Nüsse mag")
    check(h._q("SELECT COUNT(*) n FROM notes", one=True)["n"] == n + 1 and len(aktiv("reminder")) == 3, "„Vergiss nicht, dass …“ wird notiert")
    s = await frag("Habe ich morgen was vor?") or ""
    check("Müll rausbringen" in s and "Pflanzen gießen" in s, f"„Habe ich morgen was vor“ nennt auch Erinnerungen, ohne Kalender: {s}")
    # ---- Wecker und Termine absagen, mehrere Tage ----
    for satz in ("Mach den Samstagswecker weg", "Den Wecker am Samstag brauch ich nicht", "lösch den samstag wecker", "Kannst du den Wecker am Samstag ausmachen?"):
        await leer()
        await frag("Weck mich am Samstag um 9")
        vor, s = len(aktiv("alarm")), await frag(satz)
        check(vor == 1 and not aktiv("alarm"), f"„{satz}“ löscht und stellt keinen neuen Wecker -> {s}")
    await leer()
    await frag("Weck mich morgen um 6")
    check("klingelt" in (await frag("Wie lange noch bis zum Wecker?") or ""), "„Wie lange noch bis zum Wecker“ nennt die Dauer")
    await frag("Und am Mittwoch auf halb 10")
    check(sorted(f"{h._dt.datetime.fromtimestamp(i['due'], h._tz()):%H:%M}" for i in aktiv("alarm")) == ["06:00", "09:30"], "„Und am Mittwoch auf halb 10“ stellt einen zweiten Wecker")
    s = await frag("Mach den Wecker aus")
    check("„mach“" not in (s or ""), f"„Mach den Wecker aus“ sucht keinen Eintrag namens „mach“: {s}")
    await leer()
    await frag("Erinnere mich am 13., 15. und 17. März um 8 an das Training")
    l = aktiv("reminder")
    check(len(l) == 3 and {i["text"] for i in l} == {"Training"} and {f"{h._dt.datetime.fromtimestamp(i['due'], h._tz()):%d.%m. %H}" for i in l} == {"13.03. 08", "15.03. 08", "17.03. 08"}, f"Mehrere Tage in einem Monat: alle mit Uhrzeit und Text: {[(i['text'], i['due']) for i in l]}")
    check("Training" in (await frag("Was sind meine Erinnerungen?") or ""), "„Was sind meine Erinnerungen“ nennt sie")
    check(h.eg_zeitsprache("Sag den Zahnarzttermin ab", h._eg_jetzt()) == "Lösche den Termin Zahnarzt" and h.eg_zeitsprache("Der Zahnarzttermin war lang", h._eg_jetzt()) == "Der Zahnarzttermin war lang", "„Zahnarzttermin absagen“ meint den Termin Zahnarzt")
    await leer()
    await frag("Weck mich am Wochenende um 9")
    check(sorted({h._dt.datetime.fromtimestamp(i["due"], h._tz()).weekday() for i in aktiv("alarm")}) in ([5, 6], [6]), "„Am Wochenende“ weckt am Samstag und Sonntag, nicht heute")
    await leer()
    check("löschen" not in (await frag("Kannst du mir sagen, wann mein nächster Termin ist?") or ""), "„Sagen“ ist nicht „absagen“")
    h._q("DELETE FROM messages")
    for rolle, satz in (("user", "Ich muss noch die Zelte lüften"), ("assistant", "Am besten bei Sonne."), ("user", "Erklär das einfacher"), ("user", "Mach daraus eine Tabelle")):
        h._q("INSERT INTO messages(ts,device,role,content) VALUES(?,?,?,?)", (time.time(), DEV, rolle, satz))
    check(h.eg_gemeint("Merk dir das", DEV) == "Ich muss noch die Zelte lüften" and h.eg_daran("Erinnere mich morgen daran", DEV) == "Zelte lüften", f"„das“ meint nie einen Satz, der selbst nur „das“ bearbeitet: {h.eg_gemeint('Merk dir das', DEV)} | {h.eg_daran('Erinnere mich morgen daran', DEV)}")
    h._q("DELETE FROM messages")
    for satz in ("Was sind die drei größten Städte?", "Erzähl mir eine Geschichte", "Mach das Licht an", "Ich will nach Hause", "Sag mal"):
        check(not h.eg_klar(satz) or satz == "Sag mal", f"„{satz}“ bleibt, wie es ist: {h.eg_klar(satz)}")
    check([h.eg_tippfehler(x) for x in ("Erinnerung an den Wecker", "Erinnern", "spat im Garten arbeiten")][:2] == ["Erinnerung an den Wecker", "Erinnern"], "Richtig Geschriebenes bleibt")
    for satz, soll in (("Wie viel Gramm hat ein Pfund?", "500 Gramm"), ("Wie viel ml sind 3 Esslöffel?", "45 ml"), ("Ist 2028 ein Schaltjahr?", "Ja, 2028"), ("Ist 2100 ein Schaltjahr?", "Nein, 2100"), ("Welches Jahr haben wir?", "Wir haben 20"),
                       ("Wie buchstabiert man Rhythmus?", "R, H, Y, T, H, M, U, S"), ("Wo bin ich?", "noch kein Standort"), ("Was läuft gerade?", "läuft")):
        s = await frag(satz) or ""
        check(soll in s, f"„{satz}“ -> {s}")
    check([h.eg_feiertag(h._dt.date(2027, *x)) for x in ((1, 1), (3, 26), (12, 26), (11, 1), (7, 14))] == [("Neujahr", True), ("Karfreitag", True), ("2. Weihnachtstag", True), ("Allerheiligen", False), ("", False)], "Feiertage kommen aus dem Kalender, nicht von der KI")
    check(not [x for x in h.rules_all() if "stil_laenge" in (x.get("flags") or [])], "„Wieder normal“ hebt die Vorgabe zur Länge auf")
    check(h.eg_aus_notiz("Wo ist der Bahnhof?") is None and h.eg_aus_notiz("Wo steht mein Roller?") is None, "Ohne passende Notiz wird nichts behauptet")
    h._q("UPDATE notes SET done=1")
    h.eg_anrede("Sir")
    for satz, soll in (("Timer 3 Minuten Tee", "Timer für Tee"), ("Pausiere den Timer", "Tee angehalten bei 2 Minuten"), ("Timer weiter", "Tee läuft weiter"), ("Halt den Tee-Timer an", "angehalten"),
                       ("Stopp den Timer", "angehaltene Timer ist gelöscht"), ("Timer weiter", "kein Timer angehalten"), ("Timer 5 Minuten bitte", "Timer über 5"),
                       ("In 10 Minuten Pizza rausholen", "Pizza rausholen."), ("Morgen um 9 Reifen wechseln", "morgen um 09:00 Uhr: Reifen wechseln.")):
        s = await frag(satz) or ""
        check(soll in s, f"„{satz}“ -> {s}")
    for satz in ("In 10 Minuten das Licht ausschalten", "Um 8 Uhr Rolladen öffnen", "In drei Jahren will ich reich werden", "In 10 Minuten kann man nicht viel machen"):
        check(not await frag(satz), f"Kein fester Befehl: {satz}")
    n = len(offen())
    s = await frag("Welches Modell benutzt du?") or ""
    check("Einstellungen → KI" in s and len(offen()) == n, f"Das Modell wird genannt, nichts gestellt: {s}")
    h._kv_set("user_title", "")
    h._rules_save([])
    await leer()

    # ---- Folgesätze: Wecker ausfallen lassen, halbieren, weiterrechnen, Tage im Kalender ----
    async def folge(*paare):
        await leer()
        for q, z in paare:
            s = await frag(q) or ""
            check(z in s if z else not s, f"„{q}“ -> {s}")
    await folge(("Stell einen Timer auf 10 Minuten", "10 Minuten"), ("Halbier den Timer", "noch 4 Minuten"), ("Verdoppel ihn", "noch 9 Minuten"), ("Doch nicht", "noch 4 Minuten"), ("Lösch den Timer", "gestoppt"))
    await folge(("Teil 87,50 durch 3", "29,1667"), ("Runde das", "ergibt 29."), ("Mal 2", "58"), ("Plus Trinkgeld 10 Prozent", "63,8"))
    await folge(("Welcher Tag ist in 100 Tagen", "In 100 Tagen ist"), ("Was für ein Datum war vor drei Wochen", "Vor drei Wochen war"), ("Wann ist der nächste Feiertag?", "Der nächste Feiertag ist"))
    await folge(("Erinnere mich jeden Tag um 23:58 an die Tropfen", "jeden Tag"), ("Heute hab ich sie schon genommen", "wieder"), ("Welche Erinnerungen habe ich", "jeden Tag"), ("Ich hab heute schon gegessen", ""))
    await folge(("Erinnere mich heute um 23:59 an die Blumen", "Blumen"), ("Ich hab die Blumen schon gegossen", "erledigt"))
    check(not offen(), "Erledigtes steht nicht mehr an")
    await folge(("Erinnere mich jeden zweiten Montag an die Papiertonne", "alle 2 Wochen"), ("Erinnere mich jeden zweiten Montag im Monat um 9 an den Filter", "im Monat"))
    await folge(("Kannst du mir helfen, eine Mail zu schreiben", ""), ("Habe ich neue Mails", "E-Mail-Konto"))
    await folge(("Hallo?", "Was kann ich tun"), ("Gut gemacht, Jarvis", "freut mich"), ("Tschüss", "Bis bald"), ("Hallo, wie geht es dir", ""))
    await folge(("Weck mich an Werktagen um 6", "jeden Werktag"), ("Am Wochenende um 9", "jedes Wochenende"))
    check(len(offen()) == 2 and all(h._eg_wdh_alle().get(str(i["id"])) for i in offen()), "Werktage und Wochenende sind zwei Reihen")
    for q in ("Lass den Wecker morgen ausfallen", "Ich hab morgen frei, mach den Wecker aus", "Morgen soll der Wecker nicht klingeln"):
        await folge(("Weck mich jeden Tag um 6", "jeden Tag"), ("Weck mich morgen um 7", "morgen um 07:00"), (q, "morgen klingelt kein Wecker"), ("Hab ich morgen einen Wecker?", "Nein"))
        check(len(offen()) == 1, f"„{q}“: die Reihe bleibt, stellt nichts Neues")
    await folge(("Erinnere mich alle zwei Stunden ans Trinken", "alle 2 Stunden"), ("Hör auf damit", "Gelöscht"))
    check(not offen(), "„Hör auf damit“ beendet die Reihe")
    await folge(("Erinnere mich in 3 Stunden an den Ofen", "Ofen"), ("Schieb das um 10 Minuten nach hinten", "Geändert"), ("Und jetzt 10 Minuten nach vorne", "Geändert"))
    await folge(("Erinnere mich nächsten Freitag um 9 an den Müll", "Müll"), ("Eigentlich doch Donnerstag", "Geändert"))
    check(dt.datetime.fromtimestamp(offen()[0]["due"], h._eg_jetzt().tzinfo).weekday() == 3, "„Eigentlich doch Donnerstag“ ändert den Tag")
    n = len(offen())
    await folge(("Erinnere mich übermorgen um 9 an die Post", "Post"), ("Was steht morgen an?", "Kalender"), ("Und übermorgen?", "Post"))
    check(len(offen()) == n, "„Und übermorgen?“ fragt nach dem Kalender und stellt keine Erinnerung")
    await folge(("Erinnere mich morgen um 9 an die Post", "Post"), ("Erinnere mich morgen um 11 an die Bank", "Bank"), ("Erinnere mich übermorgen um 9 ans Lüften", "Lüften"), ("Lösch alle Erinnerungen für morgen", "Bank"))
    check(len(offen()) == 1, "Nur die von morgen sind weg")
    await folge(("Stell einen Nudeltimer auf 8 Minuten", "Nudel"), ("Pizzatimer 12 Minuten", "Pizza"), ("Welcher ist zuerst fertig?", "Nudel"), ("Sind die Nudeln fertig?", "Noch nicht"), ("Wie lange läuft der Pizzatimer noch?", "Pizza"), ("Stopp den Nudeltimer", "Gelöscht: Timer Nudel"),
                ("Küchentimer 5 Minuten", "Timer über 5 Minuten"))
    check(len(offen()) == 2, "Nur der genannte Timer stoppt")
    await folge(("Wie viel sind 15 % von 80", "12"), ("Und davon die Hälfte", "ergibt 6."), ("Mal drei", "ergibt 18."), ("plus 50 Prozent", "ergibt 27."), ("Wie viel sind 20 Prozent Rabatt auf 60 Euro", "bleiben 48"), ("Und auf 80 Euro?", "bleiben 64"),
                ("Was kosten 3 Stück à 4,50 Euro", "13,50 Euro"), ("Sag das nochmal", "13,50 Euro"))
    check(h._EL_KEIN_PRODUKT.search("davon die Hälfte") and h._EL_KEIN_PRODUKT.search("mal drei"), "Rechnen landet nicht auf der Einkaufsliste")
    await folge(("Notiz: Garagentor ölen", "Notiert"), ("Mach daraus eine Aufgabe", "Aufgabenliste"), ("Garagentor ist geölt", "Abgehakt"), ("Hab ich noch was offen?", "leer"), ("Notiz: Paket zur Post", "Notiert"), ("Mach daraus eine Erinnerung für morgen um 10", "10:00 Uhr: Paket zur Post"),
                ("Welche Notizen hab ich?", "Paket"), ("Lösch die letzte", "ist weg"), ("Mein Nachbar hat am 3. Mai Geburtstag", ""), ("Notiz: Mein Nachbar hat am 3. Mai Geburtstag", "Notiert"), ("Erinnere mich jedes Jahr daran", "am 03.05."))
    # Zwei Einträge in einem Satz, Reihen ohne „erinnere mich“, Datum mit Worten
    await folge(("Weck mich morgen um 7 und erinner mich um 8 an die Tabletten", "morgen um 07:00"), ("Welche Wecker und Erinnerungen hab ich?", "Tabletten"))
    check([(i["kind"], uhr(i)) for i in offen()] == [("alarm", "07:00"), ("reminder", "08:00")], "Wecker und Erinnerung sind zwei Einträge am selben Tag")
    await folge(("Stell einen Timer auf 5 Minuten und weck mich morgen um 6", "morgen um 06:00"))
    check(len(offen()) == 2, "Timer und Wecker in einem Satz")
    await folge(("Erinnere mich übermorgen an Mama anrufen", "Mama"), ("Mama hab ich schon angerufen", "abgehakt"))
    check(not offen(), "Erledigtes verschwindet auch bei Erinnerungen")
    await folge(("Jeden Montag um 18 Uhr Mülltonne raus", "jeden Montag um 18:00"), ("Wann muss die Mülltonne raus?", "18:00"), ("Jeden Abend um 22 Uhr Licht aus", ""))
    check(len(offen()) == 1, "Geräte schalten ist keine Erinnerung")
    await folge(("Erinnere mich am ersten Februar an die Steuer", "01.02. um 09:00"), ("Was hab ich morgen alles?", "Kalender"))
    # Zeiten und Punkte aus der letzten Antwort
    async def nach_antwort(a, *paare):
        await leer()
        h._eg_antwort[DEV] = (a, time.time())
        for q, z in paare:
            s = await frag(q) or ""
            check(z in s if z else not s, f"nach einer Antwort, „{q}“ -> {s}")
        h._eg_antwort.pop(DEV, None)
    await nach_antwort("250 g Mehl und 3 Eier verrühren, 20 Minuten ruhen lassen.", ("Stell einen Timer dafür", "über 20 Minuten"))
    await nach_antwort("Nudeln 8 bis 10 Minuten kochen, die Soße 25 Minuten.", ("Stell mir dafür einen Timer", "10 Minuten oder 25 Minuten"), ("25 Minuten", "über 25 Minuten"))
    await nach_antwort("Der Film startet morgen um 20:15 Uhr im Kino.", ("Erinnere mich eine Stunde vorher", "morgen um 19:15 Uhr"), ("Weck mich eine halbe Stunde vorher", "morgen um 18:45"))
    await nach_antwort("Drei Ideen: 1. Zoo 2. Museum 3. Schwimmbad.", ("Notier das zweite", "Notiert"), ("Welche Notizen hab ich?", "Museum"))
    await nach_antwort("Ein Tipp ohne Zeiten.", ("Stell einen Timer dafür", "Wie lange"))
    h._q("INSERT INTO messages(ts,device,role,content) VALUES(?,?,'user','Ich muss morgen um halb acht los')", (time.time(), DEV))
    await folge(("Weck mich eine Stunde vorher", "morgen um 06:30"), ("Uhrzeit", "Es ist"), ("Welches Datum haben wir?", "Heute ist"))
    h._q("DELETE FROM messages")
    check(not await frag("Setz das Handy auf lautlos"), "„Lautlos“ ist kein Ort für die Standort-Simulation")
    h._q("UPDATE notes SET done=1")
    await leer()

    # ---- Der Programmier-Agent vergisst nichts und merkt, was fehlt ----
    h._kv_set("code_auftraege", [{"id": "live1", "projekt": "demo", "name": "Vogelspiel", "ziel": "Vogelspiel", "status": "laeuft", "schritte": []}])

    async def arbeit(a):
        x = h._code_auftrag_get("live1")                      # jemand merkt während der Arbeit etwas vor …
        x.setdefault("danach", []).append("Mach den Vogel rot")
        h._code_auftrag_save(x)
        a["schritte"].append({"t": time.time(), "w": "schreiben", "kurz": "schreiben: index.html", "ok": True})
        h._code_auftrag_save(a)                               # … und der Agent speichert danach seinen Stand
        return {}
    alt_lauf, h._code_agent_lauf = h._code_agent_lauf, arbeit
    await h._code_agent("live1")
    h._code_agent_lauf = alt_lauf
    a = h._code_auftrag_get("live1")
    check(a.get("danach") == ["Mach den Vogel rot"] and a["schritte"] and not h._code_live, "Vorgemerkte Wünsche überleben den nächsten Schritt des Agenten")
    a["team"] = {"pakete": [{"titel": "Gerüst", "status": "laeuft"}, {"titel": "Logik", "status": "offen"}]}
    z = h.eg_auftrag_zeile(a)
    check("0 %" not in z and "Paket 1 von 2" in z and "index.html" in z, f"Vor dem ersten fertigen Paket steht da, was es schon gibt: {z}")
    lang = {"werkzeug": "schreiben", "args": {"pfad": "spiel.js", "inhalt": "let punkte = 0;\n" * 900 + "// ENDE"}}
    kurz = json.loads(h._code_verlauf_schritt(lang))
    check(kurz["args"]["pfad"] == "spiel.js" and "ENDE" in kurz["args"]["inhalt"] and "vollständig" in kurz["args"]["inhalt"] and len(json.dumps(kurz)) < 4500, "Lange Dateien bleiben im Verlauf erkennbar vollständig")
    check(json.loads(h._code_verlauf_schritt({"werkzeug": "lesen", "args": {"pfad": "a"}})) == {"werkzeug": "lesen", "args": {"pfad": "a"}}, "Kurze Schritte bleiben unverändert")
    with tempfile.TemporaryDirectory() as web:
        w = h.Path(web)
        (w / "index.html").write_text('<link rel="stylesheet" href="stil.css">\n<script src="spiel.js"></script>\n<script src="https://example.org/x.js"></script>\n<div id="feld"></div>')
        (w / "spiel.js").write_text("document.getElementById('feld'); document.querySelector('#punkte')")
        diff = "".join(f"+++ b/{f.name}\n" + "".join(f"+{z}\n" for z in f.read_text().splitlines()) for f in sorted(w.iterdir()))
        m = h._code_web_pruefen(w, diff)
        check(len(m) == 2 and "stil.css" in m[0] and "punkte" in m[1], f"Fehlende Dateien und Elemente fallen vor dem Abschluss auf: {m}")
        check(len(h._code_web_pruefen(w, diff, ["stil.css"])) == 1, "Was ein späteres Paket anlegt, fehlt noch nicht")
        (w / "karten.js").write_text("const karten = [1, 2];")
        d2 = "+++ b/karten.js\n+const karten = [1, 2];\n"
        m = h._code_web_pruefen(w, d2)
        check(len(m) == 1 and "karten.js wird von keiner Seite geladen" in m[0], f"Ein Skript, das keine Seite lädt, fällt vor dem Abschluss auf: {m}")
        (w / "index.html").write_text((w / "index.html").read_text() + '<script src="karten.js"></script>')
        check(not h._code_web_pruefen(w, d2), "Eingebundenes Skript: kein Mangel")
        (w / ".env").write_text("GEHEIM=1")
        st = h._team_stand(w, ["spiel.js"])
        check("--- spiel.js (aktueller" in st and st.index("--- spiel.js") < st.index("--- karten.js") and "GEHEIM" not in st, "Der Entwickler bekommt den Inhalt kleiner Projekte gleich mit, ohne Geheimnisse")
        (w / "gross.js").write_text("x" * 9000)
        st = h._team_stand(w, [])
        check("gross.js (9000 Zeichen)" in st and "--- gross.js" not in st and len(st) < 9000, "Große Dateien stehen nur mit Namen da")
    with tempfile.TemporaryDirectory() as leer:
        check("noch leer" in h._team_stand(h.Path(leer), []), "Leerer Ordner: gleich anfangen statt suchen")

    async def ki(*a, **k):
        return {"text": json.dumps({"pakete": [{"titel": t, "auftrag": t, "dateien": [d]} for t, d in (("Seite", "index.html"), ("Karten", "spiel.js"), ("Zeit", "spiel.js"))]})}
    alt_ki, h._code_ki = h._code_ki, ki
    pk = await h._team_planen("demo", {"ziel": "Spiel"}, "Ziel: Spiel")
    h._code_ki = alt_ki
    check([x["titel"] for x in pk] == ["Seite", "Karten + Zeit"], f"Pakete an derselben Datei werden eines: {[x['titel'] for x in pk]}")
    gestartet, alt_start = [], h.code_auftrag_start_async

    async def start9(ziel, projekt="", **k):
        gestartet.append(ziel)
        neu = {"id": f"neu{len(gestartet)}", "projekt": projekt, "name": "Vogelspiel", "ziel": ziel, "status": "fertig", "schritte": []}
        h._code_auftrag_save(neu)
        return neu
    h.code_auftrag_start_async = start9
    a.update(status="fertig")
    h._code_auftrag_save(a)
    wie = [await h.eg_seitenfehler("live1", f"x{i} is not defined (spiel.js, Zeile 3)") for i in (1, 1, 2, 3)]
    h.code_auftrag_start_async = alt_start
    check(wie == ["behebt", "behebt", "genug", "genug"] and len(gestartet) == 2, f"Fehler im Browser behebt Jarvis selbst, aber nicht endlos: {wie}")
    h._kv_set("code_seitenfehler", {})
    pr = h._code_projekte()
    h._kv_set("code_projekte", {**pr, "demo": {**pr["demo"], "repo": "wer/etwas"}})
    check(await h.eg_seitenfehler("live1", "$ is not defined") == "gemerkt", "Seiten aus einem Repo werden nicht ungefragt umgebaut")
    h._kv_set("code_projekte", pr)
    check(await h.eg_seitenfehler("live1", "PROBE OK") == "geprobt", "Ein sauberer Proberun wird vermerkt")
    # Vor „fertig“ spielt Jarvis selbst: Fehler, die erst beim Herumlaufen kommen, gehen zurück an den Auftrag
    sp = tmp / "selbstspiel"
    sp.mkdir()
    spiel = ("<!doctype html><html><head><title>Kisten</title></head><body><p id=f></p><script src=spiel.js></script></body></html>",
             "let x=1,kisten=[{x:3},{x:5}];function malen(){document.getElementById('f').textContent=x+' '+kisten.map(k=>k.x)+(FALSCH?kisten[1].x:'')}"
             "addEventListener('keydown',e=>{if(e.key==='ArrowRight')x++;if(e.key==='ArrowLeft'&&x>0)x--;kisten=kisten.filter(k=>k.x!==x);malen()});malen();")
    (sp / "index.html").write_text(spiel[0], encoding="utf-8")
    browser = next((b for b in (h._br_pfad(), "/opt/pw-browsers/chromium", *(h._shutil.which(x) for x in ("google-chrome", "chromium", "chrome"))) if b and Path(b).is_file()), "")
    if browser:
        alt_pfad, h._br_pfad = h._br_pfad, lambda: browser
        (sp / "spiel.js").write_text(spiel[1].replace("FALSCH", "true"), encoding="utf-8")
        kaputt = await asyncio.to_thread(ECHTE_PROBE, sp, "index.html", 60.0)
        (sp / "spiel.js").write_text(spiel[1].replace("FALSCH", "false"), encoding="utf-8")
        ganz = await asyncio.to_thread(ECHTE_PROBE, sp, "index.html", 60.0)
        (sp / "leer.html").write_text("<!doctype html><body><canvas id=c width=300 height=300></canvas></body>", encoding="utf-8")
        (sp / "flach.html").write_text("<!doctype html><body><div id=feld></div><script>for(let i=0;i<81;i++)feld.append(document.createElement('div'));alert('Los')</script></body>", encoding="utf-8")
        (sp / "malt.html").write_text("<!doctype html><body><canvas id=c width=300 height=300></canvas><script>c.getContext('2d').fillRect(5,5,20,20)</script></body>", encoding="utf-8")
        zu_sehen = await asyncio.gather(*(asyncio.to_thread(ECHTE_PROBE, sp, f, 60.0) for f in ("leer.html", "flach.html", "malt.html")))
        check("bleibt leer" in str(zu_sehen[0]) and "#feld ist nicht zu sehen" in str(zu_sehen[1]) and zu_sehen[2] == [], f"Auch ohne Fehlermeldung fällt auf, wenn nichts zu sehen ist: {zu_sehen}")
        h._br_pfad = alt_pfad
        check(kaputt and "undefined" in kaputt[0] and "spiel.js" in kaputt[0] and ganz == [], f"Der Proberun läuft herum und findet den Fehler nach dem Einsammeln: {kaputt} / {ganz}")
    else:
        print("---- Kein Browser: echter Proberun übersprungen")
    alt_v, alt_ps, alt_vf, gespielt = h.eg_vorschau, h._eg_probe_sync, h._ep_vor_fertig, []

    async def vorschau_da(a):
        return {"url": "/x", "datei": "index.html", "php": False}

    async def nichts(*a):
        return ""
    h.eg_vorschau, h._ep_vor_fertig = vorschau_da, nichts
    h._eg_probe_sync = lambda root, datei, dauer=25.0: gespielt.append(datei) or ["kisten[1] is undefined (spiel.js, Zeile 1)"]
    fa = {**a, "team": None}
    m1 = await h._code_vor_fertig("demo", fa, "")
    m2 = await h._code_vor_fertig("demo", {**fa, "team": {"pakete": [{"status": "offen"}]}}, "")
    h._kv_set("code_projekte", {**pr, "demo": {**pr["demo"], "repo": "wer/etwas"}})
    m3 = await h._code_vor_fertig("demo", fa, "")
    h._kv_set("code_projekte", pr)
    h._eg_probe_sync = lambda root, datei, dauer=25.0: None
    m4 = await h._code_vor_fertig("demo", fa, "")
    h.eg_vorschau, h._eg_probe_sync, h._ep_vor_fertig = alt_v, alt_ps, alt_vf
    check("spiel.js" in m1 and not (m2 or m3 or m4) and len(gespielt) == 1, f"Fehler halten „fertig“ auf, aber nicht mitten im Bau, nicht bei fremden Repos und nicht ohne Browser: {m1[:80]!r} {m2!r} {m3!r} {m4!r}")
    check(await h.eg_seitenfehler("gibtsnicht", "Fehler") == "", "Ohne Auftrag passiert nichts")
    h._kv_set("code_auftraege", [])

    # ---- Kleine Modelle kopieren ungenau: die Änderung sitzt trotzdem, und Anhängen an eine fertige Seite landet auf der Seite ----
    aw = tmp / "genau"
    aw.mkdir()
    alt_pr = h._code_projekte()
    h._kv_set("code_projekte", {**alt_pr, "genau": {"pfad": str(aw), "ort": str(aw), "t": time.time()}})
    (aw / "a.js").write_text("function lauf() {\n    if (x) {\n        gehe(1);\n    }\n}\nfunction ruh() {\n    gehe(2);\n}\n", encoding="utf-8")
    h.code_aendern("genau", "a.js", "if (x) {\n    gehe(1);\n}", "if (x) {\n    gehe(7);\n    male();\n}")
    s = (aw / "a.js").read_text(encoding="utf-8")
    check("    if (x) {\n        gehe(7);\n        male();\n    }\n" in s, f"Andere Einrückung: Änderung sitzt und ist richtig eingerückt: {s!r}")
    h.code_aendern("genau", "a.js", "    7  function ruh() {\n    8      gehe(2);", "    7  function ruh() {\n    8      gehe(3);")
    s = (aw / "a.js").read_text(encoding="utf-8")
    check("function ruh() {\n    gehe(3);\n}" in s and "8  " not in s, f"Mitkopierte Zeilennummern stören nicht: {s!r}")
    fehl = []
    for x, y in (("function ruh() {\n    gehe(99);\n}", "z"), ("etwas ganz anderes, das nirgends vorkommt", "z"), ("gibt es nicht mehr", "function ruh() {\n    gehe(3);")):
        try:
            h.code_aendern("genau", "a.js", x, y)
            fehl.append("")
        except RuntimeError as exc:
            fehl.append(str(exc))
    check("gehe(3);" in fehl[0] and "Am ähnlichsten" not in fehl[1] and "kommt in der Datei nicht vor" in fehl[1] and "schon in der Datei" in fehl[2], f"Sonst steht die gemeinte Stelle gleich dabei: {fehl}")
    check("Zeilennummern" in fehl[1] and '"von"' in fehl[1], "Nach einem Fehlschlag steht der einfache Weg über Zeilennummern dabei")
    (aw / "f.js").write_text("let a = 1;\nfunction eins() {\n    if (a) { log('}'); }\n}\n\nfunction zwei() {\n    eins(); // } Ende\n    log(`${a}`);\n}\nzwei();\n", encoding="utf-8")
    h.code_aendern("genau", "f.js", "function zwei() {\n    falsch_erinnert();\n    noch_was();\n}", "function zwei() {\n    eins();\n    male();\n}")
    s = (aw / "f.js").read_text(encoding="utf-8")
    check(s.endswith("}\n\nfunction zwei() {\n    eins();\n    male();\n}\nzwei();\n") and "log('}')" in s, f"Falsch erinnerter alter Text, aber klar dieselbe Funktion: sie wird ersetzt: {s!r}")
    s0, fehl = s, []
    for x, y in (("function zwei() {\n    falsch();\n}\nstart();", "function zwei() {\n    male();\n}"), ("function drei() {\n    a();\n}", "function drei() {\n    b();\n}"), ("function zwei() {\n    falsch();\n}", "function zwei() {\n    male();\n")):
        try:
            h.code_aendern("genau", "f.js", x, y)
            fehl.append("geändert")
        except RuntimeError:
            fehl.append("")
    check(not any(fehl) and (aw / "f.js").read_text(encoding="utf-8") == s0, f"Ist es nicht eindeutig, bleibt die Datei, wie sie ist: {fehl}")
    s = await h._code_do("genau", "aendern", {"pfad": "f.js", "von": 3, "bis": "3", "neu": "    3      log(a);"})
    check((aw / "f.js").read_text(encoding="utf-8").startswith("let a = 1;\nfunction eins() {\n    log(a);\n}\n") and "3      log(a);" in s, f"Ändern mit Zeilennummern: {s}")
    try:
        s = await h._code_do("genau", "aendern", {"pfad": "f.js", "von": 3, "bis": 99, "neu": "x"})
    except RuntimeError as exc:
        s = str(exc)
    check("gibt es nicht" in s, f"Zeilen außerhalb der Datei: {s}")
    (aw / "b.js").write_text("  a();\n  b();\nx();\n    a();\n    b();\n", encoding="utf-8")
    try:
        h.code_aendern("genau", "b.js", "a();\n b();", "c();")
        s = "geändert"
    except RuntimeError as exc:
        s = str(exc)
    check("nicht vor" in s, f"Zwei mögliche Stellen: lieber nachfragen als raten: {s}")
    (aw / "i.html").write_text("<!doctype html>\n<html><body>\n<div id=feld></div>\n<script src=\"a.js\"></script>\n</body>\n</html>\n", encoding="utf-8")
    h.code_anhaengen("genau", "i.html", "<div id=kampf></div>\n</body>\n</html>")
    s = (aw / "i.html").read_text(encoding="utf-8")
    check(s.index("id=feld") < s.index("id=kampf") < s.index("<script") < s.index("</body>") and s.count("</html>") == 1, f"Angehängtes kommt vor das Skript: {s!r}")
    h.code_anhaengen("genau", "i.html", "<script>los()</script>")
    s = (aw / "i.html").read_text(encoding="utf-8")
    check(s.index("a.js") < s.index("los()") < s.index("</body>"), f"Ein weiteres Skript kommt danach: {s!r}")
    h._kv_set("code_projekte", alt_pr)

    # ---- Rund um den Baustart: abbrechen, ändern, Bedienung, was schon gebaut ist ----
    bd = tmp / "bediene"
    bd.mkdir()
    subprocess.run("git init -q .", shell=True, cwd=bd, check=True)
    (bd / "index.html").write_text("<button id=l>Los</button><script>addEventListener('keydown',e=>{if(e.key==='ArrowUp')1});l.onclick=()=>{}</script>", encoding="utf-8")
    alt_pr = h._code_projekte()
    h._kv_set("code_projekte", {**alt_pr, "bediene": {"pfad": str(bd), "ort": str(bd), "t": time.time()}})
    ba = {"id": "bed1", "projekt": "bediene", "name": "Ballonfahrt", "ziel": "Ballonfahrt", "status": "fertig", "start": time.time() - 60, "ende": time.time(), "schritte": []}

    async def dazu(q, status):
        ba["status"] = status
        ba.pop("danach", None)
        h._code_auftrag_save(ba)
        h._eg_letzt["bd"] = ("bed1", time.time())
        return str(((await h._eg_benannt(q, "bd")) or {}).get("say") or "")
    s = await dazu("Wie spiele ich das?", "fertig")
    check("Pfeiltasten" in s and "Los" in s, f"Die Bedienung kommt aus dem Code: {s}")
    s = await dazu("Wie lange dauert das?", "laeuft")
    check("Ballonfahrt" in s, f"„Wie lange dauert das?“ meint den Bau: {s}")
    ba["geprobt"] = time.time()
    s = await dazu("Hast du Ballonfahrt getestet?", "fertig")
    check(s.startswith("Ja") and "Browser" in s, f"Der eigene Proberun zählt als Test: {s}")
    s = await dazu("Nenn es lieber Wolkenreise", "fertig")
    check("heißt jetzt „Wolkenreise“" in s and h._eg_name(h._code_auftrag_get("bed1")) == "Wolkenreise", f"Umbenennen: {s}")
    ba["name"] = "Ballonfahrt"
    s = await dazu("Was hast du schon alles gebaut?", "fertig")
    check("Ballonfahrt" in s, f"Gebautes wird aufgezählt: {s}")
    s = await dazu("Und mach sie rot", "laeuft")
    check("Notiert" in s and "Ballonfahrt" in s, f"„Mach sie rot“ meint das Projekt: {s}")
    check(not await dazu("Mach sie an", "laeuft"), "„Mach sie an“ meint nicht das Projekt")
    s = await dazu("Kannst du noch einen Kalender einbauen?", "laeuft")
    check("Notiert" in s and "Kalender" in s, f"Eingebaut wird ins Projekt: {s}")
    neu, alt_st = [], h.code_auftrag_start_async

    async def merke(ziel, projekt="", *x, **k):
        neu.append((ziel, projekt))
        return dict(ba)
    h.code_auftrag_start_async = merke
    s = await dazu("Kannst du noch Töne einbauen?", "fertig")
    h.code_auftrag_start_async = alt_st
    check(neu and neu[0][1] == "bediene" and "Töne einbauen" in neu[0][0], f"Nach dem Bau startet der Wunsch eine Änderung: {s} {neu}")
    for q, z in (("Nimm die Wolken wieder raus", "Entferne die Wolken"), ("Nimm lieber eine andere Farbe", "Nimm eine andere Farbe"), ("Nimm blau statt rot", "Nimm blau statt rot"),
                 ("Mach eine App daraus", "App fürs Handy"), ("Kannst du daraus eine App fürs Handy machen?", "manifest.webmanifest")):
        neu.clear()
        h.code_auftrag_start_async = merke
        s = await dazu(q, "fertig")
        h.code_auftrag_start_async = alt_st
        check(len(neu) == 1 and neu[0][1] == "bediene" and z in neu[0][0], f"„{q}“ meint das Projekt von eben: {s} {neu}")
    s = await dazu("Nimm die Wolken wieder raus", "laeuft")
    check("Notiert" in s and "„Entferne die Wolken“" in s, f"Während des Baus kurz bestätigt: {s}")
    s = [await dazu(q, "fertig") for q in ("Bist du sicher, dass es funktioniert?", "Zeig mir den Code", "Wo finde ich die Dateien?")]
    check("Ballonfahrt" in s[0] and "Programmier-Fenster" in s[1] and "Jarvis-Server" in s[2], f"Sicher? Code? Dateien? ohne Namen: {s}")
    check(not await dazu("Nimm das weg", "fertig"), "„Nimm das weg“ sagt nicht, was: das klärt die KI")
    s = await dazu("Wie starte ich das?", "fertig")
    check("Browser" in s and "Doppelklick" in s, f"Starten: eine Seite läuft im Browser: {s}")
    ps = tmp / "skripte"
    ps.mkdir()
    (ps / "kleiner.py").write_text("print(1)\n", encoding="utf-8")
    (ps / "README.md").write_text("# Kleiner\n\n```\npython kleiner.py bilder\n```\n", encoding="utf-8")
    h._kv_set("code_projekte", {**h._code_projekte(), "skripte": {"pfad": str(ps), "ort": str(ps), "t": time.time()}})
    s = h._eg_starten({"projekt": "skripte", "name": "Kleiner"})
    check("python kleiner.py bilder" in s and "Windows" in s and "1." in s, f"Starten: Schritte für ein Skript, Befehl aus der README: {s}")
    for q, z in (("Kommentiere den Code", "Kommentare"), ("Ballonfahrt rechnet falsch", "Fehler beheben")):
        neu.clear()
        h.code_auftrag_start_async = merke
        s = await dazu(q, "fertig")
        h.code_auftrag_start_async = alt_st
        check(len(neu) == 1 and z in neu[0][0], f"„{q}“: {s} {neu}")
    for q, z in (("Schreib Tests dafür", "Tests"), ("Übersetz die Seite auf Englisch", "auf Englisch"), ("Mach es für Kinder einfacher", "für Kinder einfacher")):
        neu.clear()
        h.code_auftrag_start_async = merke
        s = await dazu(q, "fertig")
        h.code_auftrag_start_async = alt_st
        check(len(neu) == 1 and neu[0][1] == "bediene" and z in neu[0][0], f"„{q}“ ändert das Projekt: {s} {neu}")
    for q, z in (("Wie viele Zeilen Code sind das?", "Code in"), ("Welches Modell benutzt du dafür?", "lokale Modell"), ("Mach ein Backup davon", "als ZIP"), ("Kann ich das online stellen?", "Webspace"), ("Hör auf zu programmieren", "programmiere ich nichts")):
        s = await dazu(q, "fertig")
        check(z in s, f"„{q}“: {s}")
    for q, ja in (("Programmier mir eine Zitateseite", True), ("Bau mir eine bunte Vereinsseite", True), ("Bau mir eine Rückseite für das Regal", False), ("Schreib mir eine Titelseite für das Referat", False), ("Welche Buchseite war das?", False)):
        check(bool(h._EG_BAU_WEB.search(q)) == ja, f"„{q}“: {'eigene Seite' if ja else 'keine Webseite'}")
    s = await dazu("Das war nicht das, was ich wollte", "fertig")
    check("anders machen" in s, f"Nicht das Gewünschte: {s}")
    alt_zi = h._code_auftraege()
    for i, z in enumerate(("Bau mir eine Ballonfahrt mit Wind", "Ändere Ballonfahrt: Mach die Wolken rosa", "Fehler beheben: Es ruckelt")):
        h._code_auftrag_save({**ba, "id": f"zi{i}", "projekt": "skripte", "ziel": z, "start": time.time() - 50 + i})
    s = h._eg_ganzes_ziel({"projekt": "skripte", "ziel": "Fehler beheben: Es ruckelt"})
    check(s.startswith("Bau mir eine Ballonfahrt mit Wind") and "- Mach die Wolken rosa" in s and "ruckelt" not in s, f"„Von vorne“ baut das Ganze mit allen Wünschen, nicht nur die letzte Änderung: {s!r}")
    h._kv_set("code_auftraege", alt_zi)
    s = await dazu("Kann ich das auf dem Handy spielen?", "fertig")
    check("Handy" in s, f"Am Handy: {s}")
    alt_stopp = dict(h._code_runs)
    h._code_runs["bed1"] = {"stop": False}
    s = await dazu("Doch nicht", "laeuft")
    check("stoppe" in s.lower() and h._code_runs["bed1"]["stop"], f"„Doch nicht“ nach dem Baustart stoppt ihn: {s}")
    h._code_runs.clear()
    h._code_runs.update(alt_stopp)
    ba.update(status="fertig", start=1.0, ende=1.0)
    h._code_auftrag_save(ba)
    h._kv_set("code_projekte", alt_pr)
    for q, ja in (("eine Uhr mit Sekundenzeiger", True), ("einen Würfel", True), ("ein Glücksrad", True), ("einen Wecker", False), ("eine Erinnerung für morgen", False), ("eine Uhrzeit-Ansage", False)):
        check(bool(h._EG_BAU_KLEIN.match(q)) == ja, f"„{q}“: {'eigene Seite' if ja else 'keine eigene Seite'}")
    check("Tierquiz als Webseite" in h.sp_wunsch("Bau mir ein Tierquiz") and not h.sp_wunsch("Schreib mir ein Tierquiz"), "Ein Tierquiz wird gebaut, ein geschriebenes bleibt Text")

    # ---- Geliefert ist geliefert: keine zweite Runde wegen einer Nachfrage am Ende ----
    wunsch, geliefert = "Ich brauche eine Packliste für den Urlaub", "Ich habe dir eine Packliste zusammengestellt.\n\n- Pass\n- Ladekabel\n- Zahnbürste\n\n"
    check(not await h.ziel_abnahme(wunsch, geliefert + "Soll ich sie auf deine Einkaufsliste eintragen?"), "Eine fertige Liste mit Nachfrage gilt als geliefert")
    check(await h.ziel_abnahme(wunsch, "Das hängt vom Reiseziel ab. Soll ich dir eine Liste erstellen?") != "", "Nur nachfragen gilt nicht als geliefert")
    check(h._wahr_art("Ich habe dir eine Packliste zusammengestellt.", wunsch) == "", "Die Liste in der Antwort braucht keinen Beleg")
    check(h._wahr_art("Ich habe die Punkte auf deine Einkaufsliste gesetzt.", "Setz Milch auf die Einkaufsliste") == "tat", "Eintragen braucht weiter einen Beleg")
    check(h._wahr_art("Ich habe die Liste in deiner Notiz-App erstellt.", "Mach mir eine Liste") == "tat", "Ablegen braucht weiter einen Beleg")

    # ---- Termine: der gefragte Zeitraum zählt, und ohne Kalender wird nichts behauptet ----
    tz, fehlt = h._tz(), []
    do = dt.datetime(2026, 12, 31, 4, 0, tzinfo=tz)

    def termin(wann, titel):
        s = dt.datetime.fromisoformat(wann).replace(tzinfo=tz)
        return {"title": titel, "location": "", "allday": False, "start": s.isoformat(), "end": (s + dt.timedelta(hours=1)).isoformat(), "cal": "x"}
    alle = [termin("2026-12-31T18:00", "Feier"), termin("2027-01-01T12:00", "Essen"), termin("2027-01-02T09:00", "Umzug"), termin("2027-01-05T14:30", "Zahnarzt"), termin("2027-01-10T10:00", "Lauf"), termin("2027-02-03T08:00", "Werkstatt")]

    async def bereich(a, b, limit=200):
        return [e for e in alle if a <= dt.datetime.fromisoformat(e["start"]) < b], fehlt
    alt_ber, h.calendar_range = h.calendar_range, bereich
    alt_cals, h._hacal_cache["cals"] = h._hacal_cache.get("cals"), [1]
    for q, da in (("Habe ich nächste Woche Termine?", {"Zahnarzt", "Lauf"}), ("Was habe ich morgen vor?", {"Essen"}), ("Was habe ich übermorgen vor?", {"Umzug"}), ("Was steht am Dienstag an?", {"Zahnarzt"}), ("Was steht nächstes Wochenende an?", {"Lauf"}),
                  ("Habe ich am Wochenende was vor?", {"Umzug"}), ("Welche Termine habe ich im Februar?", {"Werkstatt"}), ("Habe ich morgen Abend Zeit?", set()), ("Wann muss ich zum Zahnarzt?", {"Zahnarzt"}), ("Wann ist mein nächster Termin?", {"Feier"})):
        s = (await h.eg_termine(q, do) or {}).get("say", "")
        check(bool(s) and {e["title"] for e in alle if e["title"] in s} == da, f"„{q}“: {s[:140]}")
    for q in ("Was steht morgen auf dem Speiseplan?", "Habe ich heute was vergessen?", "Wann ist das Spiel fertig?", "Was steht heute an?", "Wann habe ich Feierabend?"):
        check(await h.eg_termine(q, do) is None, f"„{q}“ ist keine Terminfrage")
    alle.clear()
    fehlt.append("Google: ConnectError")
    check("komme gerade nicht" in (await h.eg_termine("Was habe ich morgen vor?", do))["say"], "Kalender nicht erreichbar heißt nicht „keine Termine“")
    fehlt.clear()
    h._hacal_cache["cals"] = []
    check("noch kein Kalender verbunden" in (await h.eg_termine("Was habe ich morgen vor?", do))["say"], "Ohne Kalender sagt Jarvis das")
    h.calendar_range, h._hacal_cache["cals"] = alt_ber, alt_cals or []
    for q, z in (("Was ist heute für ein Tag?", "Donnerstag"), ("In welcher Woche sind wir?", "53"), ("Was ist morgen für ein Tag?", "Freitag")):
        s = (h.eg_rechnen(q, DEV, do) or {}).get("say", "")
        check(z in s, f"„{q}“: {s}")

    # ---- Über Wecker und Timer reden ist kein Auftrag, einen Timer berichtigen schon ----
    for q in ("Mein Wecker ist kaputt", "Wie funktioniert ein Wecker?", "Kannst du mir sagen, wie man einen Timer in Python baut?", "Warum hat der Wecker nicht geklingelt?"):
        check(await frag(q) is None, f"„{q}“ beantwortet die KI")
    h._q("UPDATE items SET state='cancelled'")
    await frag("Stell einen Timer auf 5 Minuten")
    for q, minuten in (("Nein, 10 Minuten", 10), ("Doch lieber 8", 8), ("Mach 12 draus", 12)):
        s = await frag(q) or ""
        check("Geändert" in s and len(offen()) == 1 and abs(offen()[0]["due"] - time.time() - 60 * minuten) < 5, f"„{q}“ ändert den laufenden Timer: {s}")
    check("noch" in (await frag("Was macht der Timer?") or ""), "„Was macht der Timer?“ nennt die Restzeit")
    h._q("UPDATE items SET state='cancelled'")
    for q, z in (("Erinnere mich in 1 Stunde daran, den Kuchen zu backen", "Kuchen backen"), ("Erinnere mich morgen um 9 daran, Tom anzurufen", "Tom anrufen"), ("Erinnere mich morgen um 8, die Heizung auszumachen", "Heizung ausmachen")):
        s = await frag(q) or ""
        check(s.endswith(f": {z}."), f"Sauberer Erinnerungstext: {s}")
    h._q("UPDATE items SET state='cancelled'")

    # ---- Datum mit Monatsnamen, zwei Wünsche in einem Satz, Ausnahmetage, Stoppuhr ----
    h._q("UPDATE items SET state='cancelled'")
    fest = dt.datetime(2026, 12, 31, 4, 0, tzinfo=tz)
    for q, z in (("am 5. Januar um 10", (2027, 1, 5, 10)), ("am fünften Januar um 8", (2027, 1, 5, 8)), ("am 3. März 2028 um 9", (2028, 3, 3, 9)), ("am 12. um 10 uhr", (2027, 1, 12, 10)), ("am einundzwanzigsten Februar", (2027, 2, 21, 9)), ("morgen um 9 an den Brief vom 5. Januar", (2027, 1, 1, 9))):
        w = h._parse_when(q, fest)
        check((w.year, w.month, w.day, w.hour) == z, f"„{q}“ -> {w}")
    s = await frag("Erinnere mich in zwei Tagen") or ""
    check("Woran" in s and not offen(), f"Ohne Inhalt fragt Jarvis nach: {s}")
    s = await frag("Blumen gießen") or ""
    check("übermorgen" in s and "Blumen gießen" in s and len(offen()) == 1, f"Die Antwort ergänzt die Erinnerung, der Tag bleibt: {s}")
    h._q("UPDATE items SET state='cancelled'")
    await frag("Weck mich um 7")
    n = len(offen())
    s = await frag("Setz den Wecker auf 6 Uhr und mach den Chat leer") or ""
    check("06:00" in s and "Unterhaltung" in s and len(offen()) == n + 1, f"Beide Wünsche werden erfüllt: {s}")
    n = len(offen())
    check(await frag("Weck mich um 9 und mach das Zimmer gemütlich") is None and len(offen()) == n, "Kann ein Teil nur die KI, bekommt sie den ganzen Satz und nichts passiert doppelt")
    h._q("UPDATE items SET state='cancelled'")
    await frag("Weck mich jeden Tag um 6")
    i = offen()[0]
    tag = (dt.datetime.fromtimestamp(i["due"], tz) + dt.timedelta(days=2)).date()
    s = h.eg_nicht_wecken(f"Weck mich am {tag:%d.%m.%Y} nicht", DEV, h._eg_jetzt())["say"]
    check("klingelt kein Wecker" in s and "06:00" in s, f"Einzelner Tag einer Reihe: {s}")
    tage = []
    for _i in range(3):
        i = offen()[0]
        tage.append(dt.datetime.fromtimestamp(i["due"], tz).date())
        h._q("UPDATE items SET state='done' WHERE id=?", (i["id"],))
        h.eg_wiederholen(i, i["due"] + 1)
    check(tag not in tage and tage[2] - tage[0] == dt.timedelta(days=3), f"Der Tag wird übersprungen, danach geht es weiter: {tage}")
    h._q("UPDATE items SET state='cancelled'")
    await frag("Stell einen Timer auf 5 Minuten")
    s = [await frag(q) or "" for q in ("Stoppuhr starten", "Wie lange läuft die Stoppuhr?", "Stoppuhr stoppen", "Stoppuhr stoppen")]
    check("läuft" in s[0] and "seit" in s[1] and "Gestoppt bei" in s[2] and "keine Stoppuhr" in s[3] and len(offen()) == 1, f"Die Stoppuhr lässt den Timer in Ruhe: {s}")
    h._q("UPDATE items SET state='cancelled'")
    for q, z in (("Wie viele Stunden sind 200 Minuten?", "3 Stunden und 20 Minuten"), ("Wie viele Gramm sind ein halbes Kilo?", "500 Gramm"), ("Was ist die Hälfte von 37?", "18,5"), ("Teile 100 durch 8", "12,5"), ("19 Prozent Mehrwertsteuer auf 50 Euro", "zusammen 59,50 Euro"),
                 ("20 Prozent Rabatt auf 80 Euro", "bleiben 64 Euro"), ("Wie viel Uhr ist es in 3 Stunden?", "07:00"), ("Welches Datum war vor 100 Tagen?", "22.09.2026"), ("Was ist 12 mal 12?", "144"), ("Und plus 6?", "150")):
        s = (h.eg_rechnen(q, DEV, fest) or {}).get("say", "")
        check(z in s, f"„{q}“: {s}")
    for q in ("Es ist halb 8", "Die Hälfte von uns ist krank", "Viertel nach 8 ist zu früh"):
        check(h.eg_rechnen(q, DEV, fest) is None, f"„{q}“ ist keine Rechenaufgabe")

    # ---- Doppeltes und Beichten ----
    s = h.eg_entdoppeln("Gewiss, Sir. Wien hat zwei Millionen Einwohner.\n\nWien hat zwei Millionen Einwohner. Es wurden keine Werkzeuge ausgeführt. Soll ich Ihnen noch weitere Informationen geben?")
    check(s.count("Millionen") == 1 and "Werkzeuge" not in s and "Soll ich" not in s, f"Doppelte Sätze, Beichten und Floskeln fallen weg: {s}")
    check(h.eg_entdoppeln("Soll ich den Termin am Freitag eintragen?") == "Soll ich den Termin am Freitag eintragen?" and h.eg_entdoppeln("- Milch\n- Milch\n") == "- Milch\n- Milch", "Konkrete Angebote und Listen bleiben")

    # ---- Folgesätze zu Einträgen, Reihen im Monat, offene Ja/Nein-Frage ----
    h._eg_antwort.clear()
    h._q("UPDATE items SET state='cancelled'")
    await frag("Weck mich morgen um 8")
    s = await frag("um 7") or ""
    check("07:00" in s and len(offen()) == 1, f"„um 7“ berichtigt den Wecker: {s}")
    s = await frag("Und übermorgen auch") or ""
    check("übermorgen um 07:00" in s and len(offen()) == 2, f"Noch ein Tag: {s}")
    h._q("UPDATE items SET state='cancelled'")
    await frag("Stell einen Wecker für werktags um 6:30")
    s = await frag("Am Wochenende um 9") or ""
    check("jedes Wochenende" in s and len(offen()) == 2, f"Zweite Reihe: {s}")
    s = await frag("Mach den Wecker am Mittwoch aus") or ""
    check("klingelt kein Wecker" in s and len(offen()) == 2, f"Nur dieser Tag fällt aus, die Reihe bleibt: {s}")
    h._q("UPDATE items SET state='cancelled'")
    await frag("Erinnere mich alle 3 Stunden ans Lüften")
    s = await frag("Hör auf mich ans Lüften zu erinnern") or ""
    check("Gelöscht" in s and not offen(), f"„Hör auf, mich … zu erinnern“: {s}")
    s = [await frag(q) or "" for q in ("Timer für Tee", "4 Minuten")]
    check("Wie lange" in s[0] and "für Tee über 4 Minuten" in s[1], f"Timer mit Zweck fragt nach der Dauer: {s}")
    h._q("UPDATE items SET state='cancelled'")
    await frag("Zwei Timer: 5 und 10 Minuten")
    s = [await frag(q) or "" for q in ("Lösch den kürzeren", "Noch 3 Minuten länger", "Wie lange noch?")]
    check("4 Minuten" in s[0] and "12 Minuten" in s[1] and "12 Minuten" in s[2] and len(offen()) == 1, f"Der längere bleibt und lässt sich verlängern: {s}")
    h._q("UPDATE items SET state='cancelled'")
    for q, z in (("Erinnere mich jeden ersten im Monat um 8 an die Miete", ("m", 1, 0)), ("Erinnere mich jeden letzten Freitag im Monat ans Backup", ("o:0:4", 0, 4)), ("Erinnere mich jeden zweiten Dienstag im Monat um 19 Uhr an den Verein", ("o:2:1", 0, 1))):
        s = await frag(q) or ""
        i = offen()[-1]
        x, w = h._eg_wdh_alle()[str(i["id"])], dt.datetime.fromtimestamp(i["due"], tz)
        n = dt.datetime.fromtimestamp(h.eg_naechstes(i["due"], x["r"], i["due"], x.get("tag") or 0), tz)
        ok = w.day == n.day == 1 if z[1] else w.weekday() == n.weekday() == z[2] and (n.year * 12 + n.month) - (w.year * 12 + w.month) == 1 and (w.day > 21 if z[0] == "o:0:4" else 8 <= w.day <= 14 and 8 <= n.day <= 14)
        check(x["r"] == z[0] and ok and w.hour == n.hour, f"„{q}“: {s} danach {n:%d.%m.%Y %H:%M}")
        h._q("UPDATE items SET state='cancelled'")
    await frag("Erinner mich morgen um 9 an den Müll")
    s = await frag("Und übermorgen auch") or ""
    z = sorted(i["due"] for i in offen())
    check("Müll" in s and len(z) == 2 and dt.datetime.fromtimestamp(z[1], tz).hour == 9 and (dt.datetime.fromtimestamp(z[1], tz).date() - dt.datetime.fromtimestamp(z[0], tz).date()).days == 1, f"„Und übermorgen auch“ stellt dasselbe noch einmal: {s}")
    s = await frag("Und morgen auch") or ""
    check("schon gestellt" in s and len(offen()) == 2, f"Nichts wird doppelt gestellt: {s}")
    s = await frag("Was ist alles gestellt?") or ""
    check(s.count("Müll") == 2, f"„Was ist alles gestellt?“ zählt alles auf: {s}")
    check(await frag("Morgen wird es auch kalt") != s and len(offen()) == 2, "Ein Erzählsatz stellt nichts")
    h._q("UPDATE items SET state='cancelled'")
    h._ask(DEV, "mem_forget", {"ids": []}, "Soll ich das vergessen?")
    await frag("Weck mich morgen um 8")
    s = await frag("um 7") or ""
    check("07:00" in s, f"Eine offene Ja/Nein-Frage hält klare Sätze nicht auf: {s}")
    check(DEV not in h._pending, "Nach einem erledigten neuen Auftrag ist die alte Frage vorbei")
    h._ask(DEV, "mem_forget", {"ids": []}, "Soll ich das vergessen?")
    h._pending[DEV]["ts"] -= 600
    s = await frag("Bist du da?") or ""
    check(s.startswith("Ja") and not h.eg_frage_offen(DEV), f"Eine alte Frage zählt nicht mehr: {s}")
    h._pending.pop(DEV, None)
    h._q("UPDATE items SET state='cancelled'")
    check(h.eg_nebensatz("mein Roller grün ist", "Merk dir, dass mein Roller grün ist") == "mein Roller ist grün" and h.eg_nebensatz("Milch kaufen", "Notiere: Milch kaufen") == "Milch kaufen", "Notizen stehen in richtiger Wortstellung da")
    await frag("Notiere: Zündkerzen bestellen")
    s = [await frag(q) or "" for q in ("Was steht in meinen Notizen?", "Lösch die Notiz mit den Zündkerzen", "Lösch die Notiz mit den Zündkerzen")]
    check("Zündkerzen" in s[0] and "ist weg" in s[1] and "finde ich nicht" in s[2], f"Notizen zeigen und beim Namen löschen: {s}")
    h._q("INSERT INTO messages(ts,device,role,content) VALUES(?,?,'user','Wie hoch ist der Turm?')", (time.time(), DEV))
    h._q("INSERT INTO messages(ts,device,role,content) VALUES(?,?,'assistant','Der Turm ist 100 Meter hoch.')", (time.time(), DEV))
    s = [await frag(q) or "" for q in ("Sag das nochmal", "Was habe ich dich zuletzt gefragt?", "Wie viele Tage hat der Februar 2028?")]
    check("100 Meter" in s[0] and "Turm?" in s[1] and "29 Tage" in s[2], f"Noch einmal, letzte Frage, Monatslänge: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Weck mich in 20 Minuten", "Doch erst in 30")]
    check("Geändert" in s[1] and len(offen()) == 1 and abs(offen()[0]["due"] - time.time() - 1800) < 90, f"„Doch erst in 30“ meint Minuten: {s}")
    heute = dt.datetime.fromtimestamp(offen()[0]["due"], tz).date() == dt.datetime.now(tz).date()
    s = await frag("Kein Wecker heute" if heute else "Kein Wecker morgen") or ""
    check("klingelt kein Wecker" in s and not offen(), f"„Kein Wecker heute“ stellt keinen, sondern lässt ihn weg: {s}")
    s = [await frag(q) or "" for q in ("Erinnere mich in einer Stunde an den Kuchen", "Mach zwei Stunden draus", "Nein, an die Torte")]
    check("Geändert" in s[1] and "„Torte“" in s[2] and abs(offen()[0]["due"] - time.time() - 7200) < 90, f"Dauer und Inhalt berichtigen: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Erinnere mich jeden Montag um 8 an die Tonne", "Nein, dienstags", "Und auch donnerstags", "Welche Erinnerungen habe ich?", "Die zweite löschen")]
    check("jeden Dienstag" in s[1] and "Donnerstag" in s[2] and "Montag" not in s[3] and "Gelöscht" in s[4] and len(offen()) == 1, f"Anderer Wochentag für eine Reihe: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Stell einen Timer für die Pizza auf 12 Minuten", "Und einen für den Salat auf 3 Minuten", "Nenn den Salat-Timer Nachtisch", "Nenn den Timer Suppe")]
    check("Timer Nachtisch" in s[2] and s[3].startswith("Welchen") and len(offen()) == 2, f"Timer umbenennen: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Erinnere mich übermorgen um 14 Uhr an die Friseurin", "Eine Stunde vorher auch")]
    check("auch" in s[1] and "13:00" in s[1] and len(offen()) == 2, f"„Eine Stunde vorher auch“: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Erinnere mich morgen um 14 Uhr an die Friseurin", "Verschieb das auf übermorgen", "Verschieb es auf morgen um 9")]
    check("14:00" in s[1] and "09:00" in s[2] and len(offen()) == 1, f"Nur der Tag verschoben, die Uhrzeit bleibt: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Weck mich morgen um 7", "Weck mich 10 Minuten früher")]
    check("06:50" in s[1] and len(offen()) == 1, f"„10 Minuten früher“ ändert den Wecker, statt einen zweiten zu stellen: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Rechne 12 mal 14 plus 3", "Teil das durch 9", "Nimm das mal 2", "Zieh 8 ab", "Rechne 10 dazu")]
    check(all(z in x for z, x in zip(("171", "19", "38", "30", "40"), s)), f"Weiterrechnen mit „das“: {s}")
    tag = h._WDN[(dt.datetime.now(tz) + dt.timedelta(days=3)).weekday()]
    s = await frag(f"Wie lange ist es noch bis {tag} 18 Uhr?") or ""
    std = int(re.search(r"(\d+) Stunden", s).group(1)) if "Stunden" in s else 0
    check(48 < std < 91, f"„bis {tag} 18 Uhr“ ist nicht heute 18 Uhr: {s}")
    s = [await frag(q) or "" for q in ("Merk dir, dass ich keinen Rosenkohl mag", "Was mag ich nicht?", "Schreib eine Aufgabe auf: Winterreifen holen", "Was muss ich noch erledigen?", "Winterreifen holen ist erledigt", "Was muss ich heute noch machen?")]
    check("Rosenkohl" in s[1] and "Winterreifen" in s[3] and "Abgehakt" in s[4] and "Winterreifen" not in s[5], f"Vorlieben und Aufgaben: {s}")
    s = [await frag(q) or "" for q in ("Erinnere mich jeden Abend um 21 Uhr an die Vitamine", "Pausiere die Erinnerung bis Montag", "Stell die Vitamine auf 22 Uhr")]
    w = dt.datetime.fromtimestamp(offen()[0]["due"], tz)
    check("Montag" in s[1] or w.weekday() == 0, f"Reihe pausieren: {s}")
    check(len(offen()) == 1 and w.weekday() == 0 and w.hour == 22, f"… ohne eine neue Erinnerung, danach andere Uhrzeit: {s} {w}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Weck mich in 5 Stunden", "Nein warte, doch nicht")]
    check(not offen(), f"„Nein warte, doch nicht“: {s}")
    s = await frag("Wann muss ich los, wenn ich um 9 da sein muss und 40 Minuten fahre?") or ""
    check("08:20" in s, f"Losfahren ausrechnen: {s}")
    s = [await frag(q) or "" for q in ("Timer 7 Minuten", "Pausier ihn", "Lass ihn weiterlaufen", "Halt ihn kurz an", "Weiter")]
    check("angehalten" in s[1] and "läuft weiter" in s[2] and "angehalten" in s[3] and "läuft weiter" in s[4] and len(offen()) == 1, f"Timer mit „ihn“ anhalten: {s}")
    h._q("UPDATE items SET state='cancelled'")
    h._eg_getan.pop(DEV, None)
    s = [await frag(q) or "" for q in ("Pausier ihn", "Weiter", "Jeden Tag", "Hab ich erledigt")]
    check(not any("Timer" in x or "Geändert" in x or "Sehr gut" in x for x in s), f"Ohne Eintrag davor ist damit etwas anderes gemeint: {s}")
    s = [await frag(q) or "" for q in ("Weck mich morgen um halb sieben", "Nur an Werktagen", "Nein, jeden Tag", "Nicht am Wochenende", "Nur einmal")]
    check("jeden Werktag" in s[1] and "jeden Tag" in s[2] and "jeden Werktag" in s[3] and "(" not in s[4] and "Geändert" in s[4] and len(offen()) == 1, f"Aus einem Wecker eine Reihe machen und zurück: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Erinnere mich in zwei Stunden an die Bügelwäsche", "Hab ich erledigt")]
    check("erinnere nicht mehr" in s[1] and not offen(), f"„Hab ich erledigt“ nach der Erinnerung: {s}")
    s = [await frag(q) or "" for q in ("Erinnere mich jeden Montag um 9 an die Biotonne", "Die Biotonne ist erledigt")]
    check("nächste Mal" in s[1] and len(offen()) == 1 and offen()[0]["due"] - time.time() > 6 * 86400, f"Bei einer Reihe ist nur dieses Mal erledigt: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Notier dir, dass der Kellerschlüssel im Flur liegt", "Der Kellerschlüssel liegt jetzt in der Küche", "Wo ist der Kellerschlüssel?")]
    check("Küche" in s[2] and "Dir" not in s[2] and "Flur" not in s[2], f"Neuer Platz gilt ab jetzt: {s}")
    check(not await frag("Der Hund liegt jetzt auf dem Sofa"), "Erzähltes ohne Notiz dazu wird nicht notiert")
    s = [await frag(q) or "" for q in ("Timer 5 Minuten", "Wie viel Zeit ist noch drauf?", "Wie viel Fahrenheit sind 20 Grad?", "68 Grad in Celsius")]
    check("4 Minuten" in s[1] and "68" in s[2] and "20 °C" in s[3], f"Restzeit und Temperaturen: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Merk dir, dass Tom am 3. Mai Geburtstag hat", "Erinnere mich eine Woche vorher")]
    w = dt.datetime.fromtimestamp(offen()[-1]["due"], tz) if offen() else None
    check("Tom" in s[1] and w and (w.day, w.month, w.hour) == (26, 4, 9), f"Eine Woche vor dem notierten Tag: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Erinnere mich an die Post", "Ruf mich in 10 Minuten an")]
    check("Post" in s[0] and "Post" not in s[1] and not [i for i in offen() if "Post" in i["text"]], f"Ein neuer Wunsch ist keine Antwort auf „Wann?“: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Zähl von 3 bis 6", "Und rückwärts?", "Bist du online?")]
    check(s[1] == "6, 5, 4, 3." and s[2].startswith("Ja"), f"Rückwärts zählen statt RE-Labor: {s}")
    check(not h._RE_OPEN.search("Zeig mir das Video rückwärts") and h._RE_OPEN.search("Öffne das RE-Labor"), "„rückwärts“ allein öffnet nicht das RE-Labor")
    # ---- Es klingelt ----
    for q, z in (("Stopp", "done"), ("Ich bin wach", "done"), ("Noch 10 Minuten", "active"), ("Erinner mich in 20 Minuten nochmal", "active"), ("Später", "active")):
        h._q("UPDATE items SET state='cancelled'")
        i = h._item_new("reminder", time.time() - 2, "Blumen", DEV)
        h._q("UPDATE items SET state='fired', fired=? WHERE id=?", (time.time(), i["id"]))
        s = await frag(q) or ""
        x = h._q("SELECT * FROM items WHERE id=?", (i["id"],), one=True)
        rest = x["due"] - time.time()
        check(bool(s) and x["state"] == z and (z == "done" or abs(rest - (600 if "10" in q else 1200 if "20" in q else 300)) < 5) and len(offen()) == (z == "active"), f"Es klingelt, „{q}“: {s}")
    h._q("UPDATE items SET state='cancelled'")
    check(await frag("Noch 10 Minuten") is None, "Klingelt nichts, bedeutet der Satz etwas anderes")
    s = await frag("Was machst du gerade?") or ""
    check("bereit" in s, f"Läuft nichts, sagt Jarvis das sofort: {s}")

    # ---- Gesprochene Uhrzeiten und Umgangssprache ----
    jetzt = dt.datetime(2027, 3, 10, 13, 0, tzinfo=tz)   # ein Mittwoch
    for q, z in (("Weck mich um zehn vor sieben", "11.03. 06:50"), ("Weck mich fünf nach halb acht", "11.03. 07:35"), ("Wecker sieben uhr dreißig", "11.03. 07:30"), ("Wecker 0615", "11.03. 06:15"), ("Weck mich in ner Stunde", "10.03. 14:00"),
                 ("Stell den Wecker auf dreiviertel sieben", "11.03. 06:45"), ("Erinnere mich in einer halben Stunde ans Lüften", "10.03. 13:30"), ("Erinnere mich in einer dreiviertelstunde ans Lüften", "10.03. 13:45"), ("Erinner mich am Wochenende an die Wäsche", "13.03. 09:00"),
                 ("Erinner mich Ende des Monats an die Miete", "31.03. 09:00"), ("Erinner mich in einem Monat an den Reifen", "10.04. 09:00"), ("Erinnere mich nächsten Monat an den Beitrag", "01.04. 09:00"), ("Erinnere mich 2 Tage vor Ostern an die Eier", "26.03. 09:00"),
                 ("Erinnere mich in zwei Wochen Freitag um 10 an die Prüfung", "26.03. 10:00"), ("Erinnere mich um 3 an den Kaffee", "10.03. 15:00"), ("Erinnere mich um 3 Uhr an den Kaffee", "11.03. 03:00"), ("Weck mich um 6", "11.03. 06:00")):
        low = h.eg_zeitsprache(q, jetzt).lower()
        w = h.eg_naechste_uhr(h._parse_when(low, jetzt), low, jetzt, "erinner" in low)
        check(bool(w) and f"{w:%d.%m. %H:%M}" == z, f"„{q}“: {w} soll {z}")
    check(h._parse_duration(h.eg_zeitsprache("Timer 1 Stunde 30", jetzt)) == 5400 and h._parse_duration(h.eg_zeitsprache("Timer auf ne Viertelstunde", jetzt)) == 900, "„1 Stunde 30“ und „ne Viertelstunde“ als Dauer")
    for q, z in (("Weck mich um 25 Uhr", "gibt es nicht"), ("Weck mich um 7 oder 8", "Um 7 oder um 8"), ("Erinnere mich am 30.2. an die Steuer", "gibt es nicht"), ("Weck mich wenn es regnet", "nur auf eine Zeit"), ("Erinnere mich gestern an den Müll", "schon vorbei")):
        s = await frag(q) or ""
        check(z in s and not offen(), f"„{q}“ fragt nach statt zu raten: {s}")
    s = [await frag(q) or "" for q in ("Weck mich um 7 oder 8", "um 8 Uhr")]
    check("08:00" in s[1] and len(offen()) == 1, f"Die Antwort darauf zählt: {s}")
    s = await frag("Was hab ich für Wecker") or ""
    check("08:00" in s, f"„Was hab ich für Wecker“: {s}")
    s = await frag("Mach den Wecker weg") or ""
    check(not offen(), f"„Mach den Wecker weg“: {s}")
    s = [await frag(q) or "" for q in ("Sag mir in 20 Minuten Bescheid", "Noch 5 Minuten drauf", "Wie viel ist noch übrig?", "Mach alle Timer weg")]
    check("20 Minuten" in s[0] and ("25 Minuten" in s[1] or "24 Minuten" in s[1]) and "24 Minuten" in s[2] and not offen(), f"Bescheid sagen, verlängern, Rest, weg: {s}")
    s = [await frag(q) or "" for q in ("Timer für die Pizza 12 Minuten", "Wie lange braucht die Pizza noch?", "Und noch einen Timer", "8 Minuten")]
    check("Pizza" in s[1] and "11 Minuten" in s[1] and "Wie lange" in s[2] and "8 Minuten" in s[3] and len(offen()) == 2, f"Pizza und noch ein Timer: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = await frag("Kannst du mich dran erinnern den Herd auszumachen in 10 Minuten") or ""
    check("Herd ausmachen" in s and len(offen()) == 1, f"Umgestellter Satz: {s}")
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Erinnere mich täglich um 8 Uhr an die Tabletten", "Ab übermorgen", "Lass das mit den Tabletten")]
    check("übermorgen um 08:00" in s[1] and "Gelöscht" in s[2] and not offen(), f"Reihe später beginnen und beenden: {s}")
    s = [await frag(q) or "" for q in ("Erinnere mich morgen um 9 an den Müll", "Und auch an die Katze", "Was hast du gerade gestellt?")]
    check("Katze" in s[1] and "09:00" in s[1] and "Katze" in s[2] and len(offen()) == 2, f"„Und auch an …“ zur gleichen Zeit: {s}")
    h._q("UPDATE items SET state='cancelled'")

    # ---- Nie schweigen: Nachrichten ohne Internet, Protokoll in Worten ----
    alt_n, alt_parse = dict(h._news), h.DEFAULT_FEEDS
    h.DEFAULT_FEEDS = ["http://127.0.0.1:1/feed"]
    h._news.update(t=0.0, items=[], errors=[], summary="", sum_t=0.0)
    s = await frag("Lies mir die Nachrichten vor") or ""
    check("nicht" in s and "Nachrichtenseiten" in s, f"Ohne Internet eine ehrliche Antwort statt Stille: {s!r}")
    h._news.update(t=0.0, items=[{"title": "Brücke eröffnet", "summary": "", "ts": 1}], summary="", sum_t=0.0)
    s = await frag("Lies mir die Nachrichten vor") or ""
    check("Brücke eröffnet" in s, f"Meldungen von vorhin bleiben erhalten, auch ohne KI: {s!r}")
    h.DEFAULT_FEEDS = alt_parse
    h._news.update(alt_n)
    check(h.eg_tat_wort("routine:Abend", "ok") == "Routine „Abend“" and "geklappt" in h.eg_tat_wort("code_lesen", "fehler") and "code_lesen" not in h.eg_tat_wort("code_lesen", "ok"), f"Protokoll in Worten: {h.eg_tat_wort('code_lesen', 'fehler')}")

    # ---- Zurücknehmen: „Doch nicht“ und „Mach das rückgängig“ nach jedem festen Befehl ----
    h._q("UPDATE items SET state='cancelled' WHERE state='active'")
    aktiv = lambda: [(i["kind"], h._dt.datetime.fromtimestamp(i["due"], h._eg_jetzt().tzinfo).hour) for i in h._q("SELECT * FROM items WHERE state='active' ORDER BY id") or []]  # noqa: E731
    await frag("Weck mich jeden Tag um 6")
    await frag("Lösch den Wecker")
    s, n1 = await frag("Doch nicht") or "", aktiv()
    check(n1 == [("alarm", 6)] and "jeden Tag" in s, f"Gelöschter Wecker kommt mit seiner Wiederholung zurück: {s} {n1}")
    await frag("Verschieb den Wecker auf 9")
    n1, s, n2 = aktiv(), await frag("Mach das rückgängig") or "", aktiv()
    check(n1 == [("alarm", 9)] and n2 == [("alarm", 6)], f"Verschoben und zurück: {s} {n1} {n2}")
    await frag("Lösch den Wecker")
    await frag("Notiz: Reifen wechseln")
    s = await frag("Doch nicht") or ""
    check("Reifen" in s and not aktiv(), f"Zurückgenommen wird nur der letzte Befehl: {s}")
    check(await frag("Mach das rückgängig") is None, "Zweimal zurück gibt es nicht")
    await frag("Erinner mich in 30 Minuten an die Pizza")
    s = await frag("Wie lange noch?") or ""
    check("Pizza" in s and ("30 Min" in s or "29 Min" in s), f"Wie lange noch, auch bei Erinnerungen: {s}")
    h._q("UPDATE items SET state='cancelled' WHERE state='active'")
    for q in ("Stell einen Timer auf 5 Minuten für Eier", "Und einen auf 10 Minuten für Nudeln", "Welche Timer laufen?"):
        await frag(q)
    n1 = len(aktiv())
    s, n2 = await frag("Stopp alle") or "", len(aktiv())
    await frag("Ups")
    s2, n3 = await frag("Doch nicht") or "", len(aktiv())
    check((n1, n2, n3) == (2, 0, 2) and "Eier" in s and "Nudeln" in s2, f"„Stopp alle“ nach der Liste, und wieder zurück: {s} / {s2}")
    h._q("UPDATE items SET state='cancelled' WHERE state='active'")
    h._pending[DEV] = {"id": "x", "kind": "gibtsnicht", "data": {}, "ts": time.time(), "question": "Soll ich das löschen?"}
    await frag("Wie spät ist es?")
    n1 = DEV in h._pending
    await frag("Notiz: Blumen gießen")
    check(n1 and DEV not in h._pending, "Eine Zwischenfrage lässt die Ja/Nein-Frage offen, ein neuer Auftrag beendet sie: „Ja“ löscht dann nichts mehr")

    # ---- Einkaufsliste, Notizen und Aufgaben in Alltagsworten ----
    check(await frag("Lass das mit der Musik") is None, "Ohne Erinnerung dazu ist „Lass das mit …“ etwas anderes")
    n0 = len(h._q("SELECT id FROM notes") or [])
    s = await frag("Schreib auf die Einkaufsliste Milch und Brot") or ""
    check("keine Einkaufsliste verbunden" in s and len(h._q("SELECT id FROM notes") or []) == n0, f"Ohne Liste ehrlich, nicht als Notiz: {s}")
    zettel, alt_ek = [], (h.ek_da, h.ek_machen)

    async def ek_da():
        return True

    async def ek_machen(aktion, was=None):
        namen = [h._ek_name(x) for x in was or []]
        weg = [x for x in zettel if h._ek_name(x) in namen]
        if aktion == "hinzufuegen":
            zettel.extend(was)
        elif aktion in ("abhaken", "entfernen"):
            zettel[:] = [x for x in zettel if x not in weg]
        return {"offen": list(zettel), "geaendert": was or [], "fehlt": []}
    h.ek_da, h.ek_machen = ek_da, ek_machen
    for q, soll in (("Schreib auf die Einkaufsliste milch und brot", ["Milch", "Brot"]), ("Setz Butter dazu", ["Milch", "Brot", "Butter"]), ("Und noch fünf äpfel", ["Milch", "Brot", "Butter", "5 Äpfel"]), ("Streich die Milch", ["Brot", "Butter", "5 Äpfel"]),
                    ("Ich hab Brot gekauft", ["Butter", "5 Äpfel"]), ("Butter brauchen wir doch nicht", ["5 Äpfel"]), ("Und mach das Licht aus", ["5 Äpfel"]), ("Leer die Einkaufsliste", []), ("Schreib auf die Einkaufsliste Reis", ["Reis"]), ("Der Einkauf ist schon geplant", ["Reis"]), ("Einkauf erledigt", [])):
        s = await frag(q)
        check(zettel == soll, f"„{q}“: {s} {zettel}")
    await frag("Einkaufsliste Nudeln")
    s = [await frag(q) or "" for q in ("Sind Nudeln auf der Liste?", "Ist Käse auf der Liste?", "Und was steht jetzt drauf?")]
    check(s[0].startswith("Ja") and s[1].startswith("Nein") and "Nudeln" in s[2], f"Fragen zur Liste: {s}")
    zettel.clear()
    for q, soll in (("Setz Mehl auf die Einkaufsliste", ["Mehl"]), ("Kannst du noch Hefe dazu tun?", ["Mehl", "Hefe"]), ("Und zwei Gläser Senf", ["Mehl", "Hefe", "2 Gläser Senf"]), ("Eigentlich brauche ich drei", ["Mehl", "Hefe", "3 Gläser Senf"]),
                    ("Ersetze Hefe durch Backpulver", ["Mehl", "3 Gläser Senf", "Backpulver"]), ("Kannst du das Licht wieder ausmachen?", ["Mehl", "3 Gläser Senf", "Backpulver"]), ("Ich habe alles außer Senf gekauft", ["3 Gläser Senf"]), ("Alles außer Sekt gekauft", ["3 Gläser Senf"])):
        s = await frag(q)
        check(zettel == soll, f"Liste, „{q}“: {s} {zettel}")
    h.ek_da, h.ek_machen = alt_ek
    h._eg_einkauf_t.clear()
    s = [await frag(q) or "" for q in ("Mach mir eine Notiz Reifen wechseln", "Zeig meine Notizen", "Aufgabe Dachboden aufräumen", "Was muss ich noch machen?")]
    check("Notiert" in s[0] and "Reifen wechseln" in s[1] and "Aufgabe notiert" in s[2] and "Dachboden" in s[3], f"Notiz und Aufgabe ohne Doppelpunkt: {s}")

    # ---- Datum, Wurzel, Notiz mit halbem Wort ----
    h._eg_tagesfrage.clear()
    s = [await frag(q) or "" for q in ("Welcher Tag ist heute?", "Und morgen?", "Welcher Tag ist heute?", "Und gestern?", "Was ist 30 mal 30?", "Und die Wurzel daraus?")]
    mo, ge = ((h._eg_jetzt() + dt.timedelta(days=n)).strftime("%d.%m.%Y") for n in (1, -1))
    check(mo in s[1] and ge in s[3] and "30" in s[5], f"„Und morgen?“, „Und gestern?“, „Und die Wurzel daraus?“: {s}")
    await frag("Notiz: Der Fahrradschlüssel hängt im Flur")
    s = await frag("Lösch die Notiz mit dem Schlüssel") or ""
    check("Fahrradschlüssel" in s, f"„Schlüssel“ findet auch „Fahrradschlüssel“: {s}")

    # ---- Höflich gefragt und kurz nachgelegt ----
    h._q("UPDATE items SET state='cancelled'")
    s = [await frag(q) or "" for q in ("Erinner mich morgen um 9 an den Optiker", "Schieb das auf 10", "Kannst du das auf 11 Uhr schieben?", "Wann war das nochmal?")]
    check(len(offen()) == 1 and uhr(offen()[0]) == "11:00" and "11:00" in s[3], f"„Schieb das auf 10“, „Kannst du das auf 11 Uhr schieben?“: {s}")
    check(await frag("Noch eine Frage zum Optiker morgen") is None and len(offen()) == 1, "„Noch eine Frage …“ ist keine Erinnerung")
    s = [await frag(q) or "" for q in ("Und noch eine für die Sperrmüllabfuhr übermorgen um 7", "Noch eine: Fenster zu um 23:30 Uhr", "Lösch die letzte", "Lösch die zweite")]
    check(sorted(x["text"] for x in offen()) == ["Optiker", "Sperrmüllabfuhr"] and "Fenster" in s[2], f"„Noch eine …“ legt an, „Lösch die letzte“ nimmt die eben: {s} {[x['text'] for x in offen()]}")
    h._q("UPDATE items SET state='cancelled'")

    # ---- Einträge beim Namen ----
    for q in ("Erinnere mich morgen um 9 an den Braten", "Erinnere mich morgen um 14 Uhr an den Anruf", "Erinnere mich alle zwei Wochen montags an den Papiermüll"):
        await frag(q)
    i = next(x for x in offen() if x["text"] == "Papiermüll")
    w = dt.datetime.fromtimestamp(i["due"], tz)
    n = dt.datetime.fromtimestamp(h.eg_naechstes(i["due"], "s:1209600", i["due"]), tz)
    check(w.weekday() == 0 and w.hour == 9 and (n.date() - w.date()).days == 14 and n.hour == 9, f"Alle zwei Wochen montags: {w} dann {n}")
    sommer = dt.datetime(2027, 3, 22, 9, 0, tzinfo=tz).timestamp()
    check(dt.datetime.fromtimestamp(h.eg_naechstes(sommer, "s:1209600", sommer), tz).hour == 9, "Zeitumstellung verschiebt die Reihe nicht")
    s = [await frag(q) or "" for q in ("Lösch die vom Braten", "Den Papiermüll brauch ich nicht mehr", "Schieb den Anruf um 10 Minuten nach hinten", "Schieb den Anruf eine Stunde nach vorne", "Benenn den Anruf in Werkstatt anrufen um", "Wann erinnerst du mich an die Werkstatt?")]
    check("Braten" in s[0] and "Papiermüll" in s[1] and "14:10" in s[2] and "13:10" in s[3] and "Werkstatt anrufen" in s[4] and "13:10" in s[5] and len(offen()) == 1, f"Löschen, schieben, umbenennen, nachfragen: {s}")
    check(await frag("Den Schrank brauch ich nicht mehr") is None, "Ohne passenden Eintrag geht der Satz an die KI")
    await frag("Weck mich in 8 Stunden")
    s = await frag("Wie lange kann ich noch schlafen?") or ""
    check("7 Stunden und 59 Minuten" in s or "8 Stunden" in s, f"Restschlaf: {s}")
    h._q("UPDATE items SET state='cancelled'")
    h._eg_letzt.pop(DEV, None)
    s = await frag("Mach eine App daraus") or ""
    check("Woraus" in s, f"Ohne Projekt davor wird gefragt, statt „App daraus“ zu bauen: {s}")
    s = await frag("Mach das Quiz blau")
    check(not s or "eigenes Projekt" not in s, f"„Mach das Quiz blau“ legt kein neues Projekt an: {s}")

    # ---- Welcher Wecker? Auswählen, ändern, löschen ----
    def geplant() -> list[str]:
        return [f"{int(i['due'])} {i['text']}".strip() for i in h._q("SELECT * FROM items WHERE state='active' ORDER BY due")]

    async def ablauf(*saetze):
        h._q("UPDATE items SET state='cancelled'")
        r = None
        for q in saetze:
            r = await frag(q)
        return r or ""
    s = await ablauf("Weck mich morgen um 6", "Weck mich morgen um 7", "Lösch den Wecker", "Den um 7")
    check("07:00" in s and len(geplant()) == 1, f"„Den um 7“ löscht den genannten: {s} · {geplant()}")
    s = await ablauf("Weck mich morgen um 6", "Weck mich morgen um 7", "Verschieb den Wecker auf 9 Uhr", "den ersten")
    check("09:00" in s and len(geplant()) == 2, f"„den ersten“ verschiebt den genannten: {s}")
    s = await ablauf("Weck mich morgen um 6", "Weck mich morgen um 7", "Lösch den Wecker", "Wie geht es dir?", "Das um 7 war schön")
    check(len(geplant()) == 2, f"Später gesagt löscht „das um 7“ nichts: {s}")
    s = await ablauf("Weck mich morgen um 6", "Weck mich morgen um 7", "Verschieb den Wecker von 7 Uhr auf 8 Uhr")
    check("08:00" in s and len(geplant()) == 2, f"„von 7 auf 8“: {s}")
    s = await ablauf("Lösch den Wecker morgen um 08:00 Uhr")
    check("kein Wecker" in s and not geplant(), f"Löschen stellt nie einen neuen Wecker: {s}")
    s = await ablauf("Lösch die Erinnerung morgen um 11:00 Uhr")
    check("keine Erinnerung" in s and not geplant(), f"Löschen legt nie eine Erinnerung an: {s}")
    s = await ablauf("Weck mich morgen um 6", "Weck mich morgen um 7", "Weck mich morgen um 9", "Lösch beide Wecker")
    check("Welchen" in s and len(geplant()) == 3, f"„beide“ bei drei Weckern fragt nach: {s}")
    s = await frag("Alle") or ""
    check("Gelöscht" in s and not geplant(), f"„Alle“ danach: {s}")
    s = await ablauf("Weck mich morgen um 7", "Der Wecker um 7 ist zu früh")
    check("Welche" in s or "Auf welche" in s and len(geplant()) == 1, f"„zu früh“ stellt keinen zweiten: {s}")
    s = await frag("Lieber um 8") or ""
    check("08:00" in s and len(geplant()) == 1, f"… und die Antwort ändert ihn: {s}")
    s = await ablauf("Weck mich morgen um 7", "Stell ihn auf 6:30")
    check("06:30" in s and len(geplant()) == 1, f"„Stell ihn auf 6:30“: {s}")
    s = await ablauf("Stell einen Timer auf 10 Minuten", "Stell ihn auf 5 Minuten")
    check("4 Minuten" in s or "5 Minuten" in s, f"Timer umstellen: {s}")
    s = await ablauf("Erinnere mich morgen um 9 an Oma", "Erinnere mich morgen um 9 an Opa", "Verschieb die Erinnerung auf 10", "die an Opa")
    check("Opa" in s and "10:00" in s, f"Auswahl nach Namen: {s}")
    s = await ablauf("Erinnere mich morgen um 9 an die Post", "Erinnere mich morgen um 11 an die Bank", "Erinnere mich morgen um 12 an den Zahnarzt", "Lösch alle Erinnerungen außer der Bank")
    check([x.split()[-1] for x in geplant()] == ["Bank"], f"„alle außer …“ lässt genau die stehen: {s}")
    s = await ablauf("Weck mich morgen um 6", "Weck mich morgen um 7", "Weck mich morgen um 8", "Lösch alle Wecker bis auf den um 7")
    check(len(geplant()) == 1 and "07:00" not in s, f"„bis auf den um 7“: {s}")
    s = await ablauf("Weck mich morgen um 6", "Lösch alle Wecker außer dem um 23")
    check("Welchen" in s and len(geplant()) == 1, f"Unklare Ausnahme: nichts gelöscht, nichts gestellt: {s}")
    s = await ablauf("Weck mich morgen um 6", "Lösch den Wecker um 6 und stell einen um 8")
    check("06:00" in s and "08:00" in s and len(geplant()) == 1, f"Löschen und neu stellen in einem Satz: {s}")
    s = await ablauf("Weck mich morgen um 9", "Weck mich morgen um 7 und lösch den Wecker um 9")
    check("09:00" in s and "07:00" in s and len(geplant()) == 1, f"… auch andersherum: {s}")
    s = await ablauf("Weck mich morgen um 6", "Weck mich morgen um 7", "Weck mich morgen um 8", "Lösch die Wecker um 6 und um 7")
    check("Gelöscht" in s and len(geplant()) == 1, f"Zwei auf einmal löschen: {s}")
    s = await ablauf("Stell mir keinen Wecker")
    check("keinen Wecker" in s, f"„Stell mir keinen Wecker“ fragt nicht nach der Zeit: {s}")
    s = await ablauf("Erinnere mich heute Abend an die Tabletten", "Und morgen früh auch")
    check("morgen um 07:00" in s, f"„Und morgen früh auch“ meint nicht 19 Uhr: {s}")
    s = await ablauf("Timer 10 Minuten", "Stopp ihn")
    check(not geplant(), f"„Stopp ihn“ meint den Timer: {s}")
    h._q("UPDATE items SET state='cancelled'")

    # ---- Kleine Alltagsfragen mit Folgesatz ----
    async def reihe(*paare):
        for q, soll in paare:
            x = await frag(q) or ""
            check(soll in x, f"„{q}“ -> {x}")
    utc = h._dt.timezone.utc
    d = h._er_mond(h._dt.datetime(2027, 1, 1, tzinfo=utc), True)
    check(abs((d - h._dt.datetime(2027, 1, 22, 12, 17, tzinfo=utc)).total_seconds()) < 600, f"Vollmond Januar 2027: {d}")
    d = h._er_mond(h._dt.datetime(2024, 4, 1, tzinfo=utc), False)
    check(abs((d - h._dt.datetime(2024, 4, 8, 18, 21, tzinfo=utc)).total_seconds()) < 600, f"Neumond zur Sonnenfinsternis 2024: {d}")
    await reihe(("Wann ist Vollmond?", "Vollmond ist"), ("Was ist 15 Prozent von 80?", "12"), ("Rechne das mal zwei", "24"), ("Wie viel sind 5 Meilen in Kilometern?", "8,05"), ("Und 10?", "16,09"), ("Zähl von 1 bis 5", "1, 2, 3, 4, 5"))
    heute = h._dt.date.today()
    await reihe(("Welcher Tag ist heute?", f"{heute:%d.%m.%Y}"), ("Und in zwei Wochen?", f"{heute + h._dt.timedelta(days=14):%d.%m.%Y}"))
    check(not (await frag("Sag Hallo zu mir")), "„Sag Hallo zu mir“ ist kein Name")
    await reihe(("Was kannst du eigentlich alles?", "wecken"), ("Hilfe", "wecken"), ("Sag Chef zu mir", "Chef"), ("Nenn mich Sir", "Sir"))
    h._eu_letzt[DEV] = ("Wie wird das Wetter?", h.time.time(), "", 0.0)
    check(h.eg_gleiche_sache("Und am Wochenende?", DEV) == "Wie wird das Wetter am Wochenende?", "Nach dem Wetter fragt „Und am Wochenende?“ nicht nach Terminen")
    h._eu_letzt.pop(DEV, None)
    await frag("Wirf eine Münze")
    check((await frag("Nochmal")) in ("Kopf.", "Zahl."), "„Nochmal“ nach der Münze")
    await reihe(("Schreib auf, dass Tante Klara am 5. Januar kommt", "Notiert"), ("Ändere die Notiz: Tante Klara kommt am 6. Januar", "Geändert"))
    l = [n["text"] for n in h._q("SELECT * FROM notes WHERE done=0 AND text LIKE '%Klara%'")]
    check(l == ["Tante Klara kommt am 6. Januar"], f"Notiz geändert, Satzbau stimmt: {l}")

    # ---- Das Modell dreht sich im Kreis ----
    block = "".join(f"- 1 Päckchen {x}\n" for x in ("Salz", "Pfeffer", "Zucker", "Curry", "Senf", "Honig", "Öl", "Butter"))
    t = "- 400 g Mehl\n" + block * 6 + "- 1 P"
    n = h.ki_schleife(t)
    check(0 < n < len("- 400 g Mehl\n" + block * 3) and h.eg_liste_sauber(t).count("Senf") == 1, f"Wiederholte Liste endet früh ({n} von {len(t)} Zeichen)")
    check(h.ki_schleife("Das ist gut. " * 30) < 200 and h.ki_schleife("Das ist gut. " * 30) > 0, "Derselbe Satz immer wieder")
    normal = "Zutaten:\n- 250 g Mehl\n- 4 Eier\n\nSo geht es:\n1. Mehl und Eier verrühren.\n2. Backen.\n"
    check(not h.ki_schleife(normal) and not h.ki_schleife("<ul>\n" + "  <li class='karte'></li>\n" * 12 + "</ul>\n", True), "Normale Listen und Code bleiben unangetastet")

    class Strom:
        status_code = 200

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def aiter_lines(self):
            for _i in range(400):
                self.n = _i
                yield __import__("json").dumps({"message": {"content": block}})
            yield __import__("json").dumps({"done": True, "done_reason": "length"})
    strom, alt_strom = Strom(), h._ollama_strom
    h._ollama_strom = lambda *a, **k: strom
    r = await h._ai_local_once([{"role": "user", "content": "x"}], 900, 0.5, model="test")
    check(strom.n < 10 and r["text"].count("Senf") <= 2, f"Das Schreiben hört auf, statt bis zur Grenze weiterzulaufen: nach {strom.n + 1} Stücken")
    r = await h._code_lokal([{"role": "user", "content": "x"}], 900, 0.5, modell="test")
    check(strom.n < 40 and bool(r["text"]), f"Auch beim Programmieren: nach {strom.n + 1} Stücken")
    h._ollama_strom = alt_strom

    # ---- Inhalt verlangt: liefern statt ankündigen ----
    check(not h._wahr_art("Ich habe dir eine Checkliste zusammengestellt.", "Mach mir eine Checkliste"), "Eine Liste in der Antwort braucht kein Werkzeug als Beleg")
    check(h._wahr_art("Ich habe die Milch auf die Einkaufsliste gesetzt und die Liste erstellt.", "Setz Milch auf meine Einkaufsliste") == "tat", "Eintragen braucht weiter einen Beleg")
    for q in ("Ich brauche eine Einkaufsliste für Pfannkuchen", "Gib mir bitte ein Rezept für Apfelkuchen", "Mach mir eine Packliste für eine Woche Zelten", "Was brauche ich für Kartoffelsalat?", "Kannst du mir die Zutaten für Tiramisu nennen?"):
        check(h.eg_inhalt_bitte(q), f"„{q}“ will den Inhalt")
    for q in ("Setz Milch auf die Einkaufsliste", "Was steht auf der Einkaufsliste?", "Schreib mir die Zutaten für Pizza auf die Einkaufsliste", "Ich brauche eine App mit Einkaufsliste für Familien", "Mach mir ein Rezept als PDF für Kuchen", "Was brauche ich noch?"):
        check(not h.eg_inhalt_bitte(q), f"„{q}“ braucht Werkzeuge oder ist etwas anderes")
    rufe, leer = [], "Verzeihung, ich habe den falschen Befehl gewählt. Ich werde Ihnen nun eine Liste erstellen.\n\nSoll ich diese Liste anzeigen?"
    async def liste_ki(messages, *a, **k):
        rufe.append(messages)
        return {"text": "- 250 g Mehl\n- 3 Eier\n- 500 ml Milch", "provider": "ollama", "model": "test", "source": "lokal"}
    async def nur_worte(convo, ctx, stream=True):
        rufe.append("werkzeuge")
        yield {"t": "done", "text": leer, "client": {}, "tools": []}
    alt_ev, h.ai_chat, h._eg_prev_agent_events = h._eg_prev_agent_events, liste_ki, nur_worte
    async def letzte(q):
        rufe.clear()
        return [ev async for ev in h.agent_events([{"role": "system", "content": "x"}, {"role": "user", "content": q}], {"dev": DEV, "origin": "gespräch", "text": q})][-1]["text"]
    s = await letzte("Ich brauche eine Einkaufsliste für Pfannkuchen")
    check("250 g Mehl" in s and "werkzeuge" not in rufe and len(rufe) == 1, f"Zutaten kommen direkt, in einem Zug: {s}")
    s = await letzte("Gib mir eine Liste mit fünf Spielen für Regentage")
    check("Eier" in s and "Befehl" not in s and rufe[0] == "werkzeuge", f"Bleibt es bei Worten, wird das Ergebnis nachgeliefert: {s}")
    h.ai_chat = keine_ki
    s = await letzte("Ich brauche eine Einkaufsliste für Pfannkuchen")
    check(bool(s) and "falschen Befehl" not in s, f"Ohne KI geht es den normalen Weg, ohne Beichte: {s}")
    h._eg_prev_agent_events = alt_ev
    h.ai_chat = orig
    (tmp / "home").exists()


asyncio.run(main())
print(f"\n{'FEHLER: ' + str(len(fehler)) if fehler else 'Alles in Ordnung'}", flush=True)
os._exit(1 if fehler else 0)
