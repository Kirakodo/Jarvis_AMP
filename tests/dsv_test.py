"""App-Überwachung devsven.de in Jarvis: nachgebaute Schnittstelle apps_jarvis.php, Verbinden, Apps als eigene Zeilen
(in der Gruppe der App, zusammen mit AMP/HiDrive), Jarvis liest nur (prüft nicht selbst, 18.12.), Alarm nach 2 Fehlern, neue App per Sprache, Zugänge (Kopie, ändern,
Signatur-Schutz). Kein Netz nötig. Aufruf: python tests/dsv_test.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-dsv-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"

KEY = "k" * 48
anfragen = []


def app(aid, name, gesamt, checks, url=""):
    return {"id": aid, "name": name, "art": "webandroid", "art_name": "Web + Android", "url": url, "admin_url": "", "github": "Kirakodo/" + name,
            "store": "", "pruefungen": [c[0] for c in checks],
            "letzte": {"zeit": int(time.time()) - 60, "gesamt": gesamt, "ms": 120, "checks": [{"key": c[0], "name": c[1], "bereich": c[2], "status": c[3], "text": c[4]} for c in checks]},
            "online_30": 99.5, "h24": [["10:00", "ok"], ["10:30", gesamt]], "t30": []}


APPS = {}   # wird nach dem Start des Servers gefüllt (Adressen zeigen auf die Attrappe)
ERGEBNISSE = []
GETS = []    # Abrufe der App-Adressen (Jarvis darf seit 18.12. nicht mehr selbst prüfen)
ZG = [{"id": "a1", "projekt": "ChallengeMe", "name": "ANDROID_KEYSTORE_PASSWORD", "wert": "keystore-geheim", "hinweis": "", "am": "", "von": "",
       "gh_repo": "challengeme", "gh_secret": "ANDROID_KEYSTORE_PASSWORD", "signatur": True},
      {"id": "a2", "projekt": "WeatherNow", "name": "OpenWeather-Schlüssel", "wert": "owm-123456", "hinweis": "für die App", "am": "", "von": "",
       "gh_repo": "", "gh_secret": "", "signatur": False}]


class FakeDevsven(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        GETS.append(self.path)
        if self.path == "/ads.txt":
            b = b"google.com, pub-777, DIRECT, f08c47fec0942fa0\n"
        elif self.path == "/cm":
            b = b"<html>ChallengeMe</html>"
        else:
            self.send_response(500)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        d = json.loads(self.rfile.read(n) or b"{}")
        anfragen.append((self.path, d))
        if self.path != "/_scripts/php/interface/apps_jarvis.php":
            return self._send(404, {"ok": False, "fehler": "nicht da"})
        if self.headers.get("X-Jarvis-Token") != KEY:
            return self._send(403, {"ok": False, "fehler": "Schlüssel abgelehnt."})
        a = d.get("aktion")
        if a == "liste":
            return self._send(200, {"ok": True, "adsense_pub": "pub-777", "apps": list(APPS.values()), "pruefungen": [{"key": "online", "name": "Webseite", "text": "", "bereich": "Erreichbarkeit"}],
                                    "arten": {"web": "Web", "android": "Android"}, "standard": {"web": ["online"]}, "db_apps": {"challengeme": "ChallengeMe"}})
        if a == "ergebnisse":
            ERGEBNISSE.append(d["ergebnisse"])
            out = []
            for aid, e in d["ergebnisse"].items():
                old = APPS[aid]
                checks = [{"key": k, "name": {"online": "Webseite", "adstxt": "ads.txt"}.get(k, k), "bereich": "", "status": v[0], "text": v[1]} for k, v in e["checks"].items()]
                checks += [c for c in old["letzte"]["checks"] if c["key"] not in e["checks"]]   # db bleibt von devsven
                ges = max((c["status"] for c in checks), key=lambda s: {"aus": 0, "ok": 1, "warn": 2, "err": 3}[s])
                old["letzte"] = {"zeit": 2, "gesamt": ges, "ms": e["ms"], "checks": checks}
                out.append(old)
            return self._send(200, {"ok": True, "apps": out})
        if a == "pruefen":
            return self._send(200, {"ok": True, "apps": [v for k, v in APPS.items() if not d.get("id") or d["id"] == k]})
        if a == "app_speichern":
            x = d["app"]
            neu = app(x["name"].lower(), x["name"], "ok", [("online", "Webseite", "Erreichbarkeit", "ok", "200 · 80 ms"), ("ssl", "SSL", "Erreichbarkeit", "ok", "noch 80 Tage")], x.get("url", ""))
            APPS[neu["id"]] = neu
            return self._send(200, {"ok": True, "app": neu, "neu": True})
        if a == "app_entfernen":
            APPS.pop(d["id"], None)
            return self._send(200, {"ok": True})
        if a == "zugaenge":
            return self._send(200, {"ok": True, "eintraege": ZG, "app_einstellungen": [{"id": "challengeme", "name": "ChallengeMe", "ok": True, "fehler": "", "werte": {"Werbung an": "ja"}}]})
        if a == "zugang_speichern":
            e = d["eintrag"]
            alt = next((z for z in ZG if z["id"] == e.get("id")), None)
            if alt and alt["signatur"] and "wert" in e and e["wert"] != alt["wert"] and not d.get("signatur_ok"):
                return self._send(200, {"ok": False, "signatur": True, "fehler": "„x“ gehört zur App-Signatur. Nur mit Bestätigung."})
            if alt:
                alt.update(e)
                return self._send(200, {"ok": True, "id": alt["id"]})
            ZG.append({**e, "id": "n1", "signatur": False, "gh_repo": "", "gh_secret": "", "am": "", "von": "Jarvis"})
            return self._send(200, {"ok": True, "id": "n1"})
        if a == "zugang_loeschen":
            ZG[:] = [z for z in ZG if z["id"] != d["id"]]
            return self._send(200, {"ok": True})
        return self._send(400, {"ok": False, "fehler": "Unbekannte Aktion."})


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeDevsven)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"
# devsven-Stand (Cronjobs auf devsven.de): ChallengeMe ads.txt ok, Regalblick 500. Jarvis liest nur, prüft nicht selbst (Sven 18.12.)
APPS["challengeme"] = app("challengeme", "ChallengeMe", "ok", [("online", "Webseite", "Erreichbarkeit", "ok", "200 · 120 ms"), ("db", "Datenbank", "Erreichbarkeit", "ok", "verbunden"),
                                                              ("adstxt", "ads.txt", "Werbung", "ok", "pub-777 eingetragen")], URL + "/cm")
APPS["challengeme"]["adstxt_url"] = URL + "/ads.txt"
APPS["regalblick"] = app("regalblick", "Regalblick", "err", [("online", "Webseite", "Erreichbarkeit", "err", "Code 500"), ("db", "Datenbank", "Erreichbarkeit", "ok", "verbunden")],
                         URL + "/kaputt")
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg))
    if not ok:
        fehler.append(str(msg))


class Req:
    def __init__(self, d):
        self.d = d

    async def json(self):
        return self.d


def body(r):
    return json.loads(r.body)


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    h._sys_init()
    alarme = []
    h.alarm_raise = lambda key, lvl, src, msg: alarme.append((key, msg))
    h.alarm_clear = lambda key: None
    dev = "testgeraet"

    r = body(await h.dsv_conn_get())
    check(not r["connected"], "anfangs nicht verbunden")
    r = await h.phase2_intent("Überwache die neue App Kochbuch unter kochbuch.devsven.de", dev)
    check(not (r and "wird jetzt überwacht" in str(r.get("say"))), "ohne Verbindung keine App anlegen")

    # vorhandenes AMP-System der Gruppe ChallengeMe (soll mit der devsven-App in einer Gruppe stehen)
    s = h._secrets_load()
    s["systems"] = [{"id": "amp1", "type": "amp", "name": "AMP-Server", "group": "ChallengeMe", "url": "https://amp.example", "user": "", "password": "", "expect": "", "insecure": False, "off": True}]
    h._secrets_save(s)

    r = body(await h.dsv_conn_set(Req({"url": URL, "key": "falsch" * 8})))
    check(not r["ok"] and "abgelehnt" in r["msg"], f"falscher Schlüssel: {r.get('msg')}")
    r = body(await h.dsv_conn_set(Req({"url": URL, "key": KEY})))
    check(r["ok"] and "2 Apps" in r["msg"], f"verbinden: {r.get('msg')}")
    sy = [x for x in h._secrets_load()["systems"] if x["type"] == "devsven"]
    check(len(sy) == 1 and sy[0]["password"] == KEY, "devsven-System gespeichert")
    check(any(x["type"] == "amp" for x in h._secrets_load()["systems"]), "AMP-System bleibt")
    check(len((h._secrets_load().get("dsv_zugaenge") or {}).get("eintraege") or []) == 2, "Zugänge nach Jarvis kopiert")
    facts = h._q("SELECT text FROM facts WHERE source='devsven'")
    check(len(facts) == 2 and any("Regalblick" in f["text"] for f in facts), f"Apps im Gedächtnis: {[f['text'] for f in facts]}")
    pub = body(await h.dsv_conn_get())
    check(pub["connected"] and KEY not in json.dumps(pub), "Schlüssel nicht im Klartext ausgegeben")

    # Prüfen wie die Schleife: 2x Fehler -> Alarm für Regalblick, nicht für ChallengeMe
    x = h._dsv_sys()
    await h._sys_check(x)
    check(not alarme, "nach 1 Fehler noch kein Alarm")
    await h._sys_check(x)
    check(not alarme, f"derselbe Prüfstand zählt nur einmal: {alarme}")
    check(h._q("SELECT COUNT(*) AS n FROM system_checks WHERE sid='devsven:regalblick'", one=True)["n"] == 1, "gleiche devsven-Prüfung nur einmal im Verlauf")
    APPS["regalblick"]["letzte"]["zeit"] += 10
    await h._sys_check(x)
    check(any("Regalblick gestört" in m and "Code 500" in m for _, m in alarme), f"Alarm nach 2 Fehlern: {alarme}")
    check(not any("ChallengeMe" in m for _, m in alarme), "ChallengeMe (nur Warnung) ohne Alarm")
    check(not ERGEBNISSE, f"Jarvis schickt keine eigenen Ergebnisse mehr: {ERGEBNISSE}")
    check(not GETS, f"Jarvis ruft die Apps nicht selbst auf: {GETS}")
    APPS["regalblick"]["letzte"]["zeit"] += 10
    await h._sys_check(x)
    check(h._q("SELECT COUNT(*) AS n FROM system_checks WHERE sid='devsven:regalblick'", one=True)["n"] == 3, "neue devsven-Prüfung kommt in den Jarvis-Verlauf")

    ov = h._sys_overview()["groups"]
    g = {x["name"]: x for x in ov}
    check("ChallengeMe" in g and {i["type"] for i in g["ChallengeMe"]["items"]} == {"amp", "devsven_app"}, f"ChallengeMe-Gruppe mit AMP + devsven: {list(g)}")
    rb = next(i for i in g["Regalblick"]["items"] if i["type"] == "devsven_app")
    check(rb["ok"] is False and rb["err"] == "Webseite: Code 500" and len(rb["sub"]) == 2, f"Regalblick-Zeile im Detail: {rb['err']}")
    cm = next(i for i in g["ChallengeMe"]["items"] if i["type"] == "devsven_app")
    check(cm["ok"] and not cm["warn"], f"ChallengeMe ok laut devsven: {cm['sub']}")
    q = {x["name"]: x["quelle"] for x in cm["sub"]}
    check(set(q.values()) == {"devsven"}, f"alles stammt von devsven: {q}")
    # devsven-Stand mit Warnung (für Anzeige-Test)
    APPS["challengeme"]["letzte"]["checks"].append({"key": "werbung_app", "name": "Werbung App", "bereich": "Werbung", "status": "warn", "text": "keine AdMob-ID"})
    APPS["challengeme"]["pruefungen"].append("werbung_app")
    await h._sys_check(x)
    cm = next(i for g2 in h._sys_overview()["groups"] for i in g2["items"] if i.get("app_id") == "challengeme")
    check(cm["ok"] and cm["warn"] and "Werbung App" in cm["detail"], f"Warnung von devsven sichtbar: {cm['detail']}")
    check(g["Regalblick"]["bad"] == ["Regalblick"], "Gruppe Regalblick gestört")
    # Roter GitHub-Build: nur Warnung, kein Alarm. Fällt dazu die Webseite aus, kommt der Alarm (ohne den Build im Text)
    cml = APPS["challengeme"]["letzte"]
    vorher = json.loads(json.dumps(cml))
    cml["checks"].append({"key": "github", "name": "GitHub-Build", "bereich": "Technik", "status": "err", "text": "fehlgeschlagen · ha-v1.6.0 · vor 14 Min"})
    cml["gesamt"] = "err"
    alarme.clear()
    for _ in range(3):
        cml["zeit"] += 1
        await h._sys_check(x)
    cm = next(i for g2 in h._sys_overview()["groups"] for i in g2["items"] if i.get("app_id") == "challengeme")
    check(not any("ChallengeMe" in m for _, m in alarme), f"roter Build macht keinen Alarm: {alarme}")
    check(cm["ok"] and cm["warn"] and "GitHub-Build" in cm["detail"], f"roter Build bleibt als Warnung sichtbar: {cm['detail']}")
    cml["checks"].append({"key": "online", "name": "Webseite", "bereich": "Erreichbarkeit", "status": "err", "text": "Code 502"})
    for _ in range(2):
        cml["zeit"] += 1
        await h._sys_check(x)
    m = [m for _, m in alarme if "ChallengeMe" in m]
    check(m and "Code 502" in m[0] and "GitHub-Build" not in m[0], f"echter Ausfall alarmiert weiter: {m}")
    APPS["challengeme"]["letzte"] = vorher
    await h._sys_check(x)
    # devsven prüft nicht mehr (Cronjobs stehen): Jarvis meldet es an der Zeile devsven.de
    alt_zeit = APPS["regalblick"]["letzte"]["zeit"]
    APPS["regalblick"]["letzte"]["zeit"] = int(time.time()) - 3600
    st = await h._sys_check(x)
    check(st["ok"] is False and "Keine frische Prüfung" in st["err"] and "Regalblick" in st["err"], f"alter Stand gemeldet: {st.get('err')}")
    APPS["regalblick"]["letzte"]["zeit"] = alt_zeit
    check(not GETS, f"auch danach keine eigenen Abrufe: {GETS}")

    # Google Play (28.12.): Feld „play“ kommt über die Prüfrunde an, Meldung und Fragen laufen durch die ganze Kette
    APPS["challengeme"]["play"] = {"paket": "de.x", "tester": 8, "soll": 12, "tester_stand": "2026-12-28", "tag": 0, "tage": 14, "frei": "", "voll": False,
                                   "google_zeit": 1, "google_fehler": "", "spuren": []}
    push_alt, gepusht = h.push, []

    async def push_neu(text, title="Jarvis", *a, **k):
        gepusht.append((text, title, k.get("kind")))
        return True, ""
    h.push = push_neu
    await h._sys_check(x)
    await asyncio.sleep(0.05)
    check(not [p for p in gepusht if p[2] == "play"], "Google Play: erster Stand bleibt still")
    APPS["challengeme"]["play"]["tester"] = 9
    for _ in range(2):
        await h._sys_check(x)
    await asyncio.sleep(0.05)
    p = [p for p in gepusht if p[2] == "play"]
    check(p == [("ChallengeMe: 1 neuer Tester, jetzt 9 von 12.", "Jarvis Google Play", "play")], f"Google Play: neuer Tester, ein Push: {p}")
    h.push = push_alt
    for t in ("Wie viele Tester hat ChallengeMe?", "Was macht Google Play?", "Wie ist der Stand bei Google Play?"):
        r = await h.phase2_intent(t, dev)
        check(r and "9 von 12 Testern" in str(r.get("say")), f"{t} {r and r.get('say')}")

    # Sprache
    r = await h.phase2_intent("Läuft Regalblick?", dev)
    check(r and "gestört" in r["say"], f"Läuft Regalblick: {r and r['say']}")
    r = await h.phase2_intent("Überwache die neue App Kochbuch unter kochbuch.devsven.de", dev)
    check(r and "Kochbuch wird jetzt überwacht" in r["say"], f"neue App per Sprache: {r and r['say']}")
    last = [q for q in anfragen if q[1].get("aktion") == "app_speichern"][-1][1]["app"]
    check(last == {"name": "Kochbuch", "art": "web", "url": "https://kochbuch.devsven.de"}, f"gesendete App: {last}")
    r = await h.phase2_intent("Prüfe alle Apps", dev)
    check(r and "Alle 3 Apps geprüft" in r["say"] and "Regalblick" in r["say"], f"alle prüfen: {r and r['say']}")
    out = await h.TOOLS["app_ueberwachen"]["fn"]({"name": "Notizen", "adresse": "https://notizen.devsven.de", "art": "web"}, {"dev": dev})
    check("Notizen wird jetzt überwacht" in out["ergebnis"], f"Werkzeug: {out}")
    check(h._tb_of("app_ueberwachen") == "appsdsv", "Werkzeug in eigenem Bereich")

    # App per Formular, entfernen
    r = body(await h.dsv_app_save(Req({"app": {"name": "Shop", "art": "web", "url": "https://shop.devsven.de", "pruefungen": ["online"]}})))
    check(r["ok"] and "wird jetzt überwacht" in r["msg"], f"Formular: {r.get('msg')}")
    r = body(await h.dsv_app_del(Req({"id": "shop"})))
    check(r["ok"] and "shop" not in APPS, "entfernen")
    r = body(await h.dsv_apps())
    check(r["ok"] and r["arten"] and r["pruefungen"], "Formular-Daten (Arten, Prüfungen)")

    # Zugänge
    r = body(await h.dsv_zg_get())
    check(r["live"] and len(r["eintraege"]) == 2 and "keystore-geheim" not in json.dumps(r), "Zugänge maskiert")
    r = body(await h.dsv_zg_show(Req({"id": "a2"})))
    check(r["wert"] == "owm-123456", "Anzeigen gibt Klartext")
    r = body(await h.dsv_zg_save(Req({"eintrag": {"id": "a1", "name": "ANDROID_KEYSTORE_PASSWORD", "projekt": "ChallengeMe", "wert": "neu"}})))
    check(not r["ok"] and r.get("signatur"), "Signatur nur mit Bestätigung")
    r = body(await h.dsv_zg_save(Req({"eintrag": {"id": "a2", "name": "OpenWeather-Schlüssel", "projekt": "WeatherNow", "wert": "owm-neu", "hinweis": "x"}})))
    check(r["ok"] and ZG[1]["wert"] == "owm-neu", "Zugang ändern")
    r = body(await h.dsv_zg_save(Req({"eintrag": {"id": "a2", "name": "OpenWeather-Schlüssel", "projekt": "WeatherNow", "hinweis": "y"}})))
    check(r["ok"] and ZG[1]["wert"] == "owm-neu", "ohne Wert bleibt der alte")
    r = body(await h.dsv_zg_save(Req({"eintrag": {"projekt": "Kochbuch", "name": "DB-Passwort", "wert": "pw"}})))
    check(r["ok"] and any(z["name"] == "DB-Passwort" for z in h._secrets_load()["dsv_zugaenge"]["eintraege"]), "neuer Zugang, Kopie aktualisiert")
    r = body(await h.dsv_zg_del(Req({"id": "n1"})))
    check(r["ok"] and not any(z["id"] == "n1" for z in ZG), "Zugang löschen")

    # devsven weg: Kopie in Jarvis bleibt lesbar, Apps zeigen den letzten Stand
    srv.shutdown()
    srv.server_close()
    st = await h._sys_check(x)
    check(st["ok"] is False and "letzten Stand" in st["err"], f"devsven weg: {st.get('err')}")
    rb = next(i for g2 in h._sys_overview()["groups"] for i in g2["items"] if i.get("app_id") == "regalblick")
    check(rb["ok"] is False, f"Regalblick behält letzten Stand: {rb['sub']}")
    r = body(await h.dsv_zg_get())
    check(not r["live"] and len(r["eintraege"]) == 2 and "Kopie" in r.get("msg", ""), f"offline Kopie: {r.get('msg')}")
    r = body(await h.dsv_conn_set(Req({"remove": True})))
    check(r["ok"] and not h._dsv_sys(), "trennen")

    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
