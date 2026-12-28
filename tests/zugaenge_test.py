"""Alle Zugänge in Jarvis (28.12.): Kopie aus devsven.de und Dateien werden benutzbare Zugänge, Werte bleiben geheim, Lesen ändert nichts,
Schlüssel gehen nie an fremde Server. Alle Werte sind erfunden, kein Netz nötig. Aufruf: python tests/zugaenge_test.py
"""
import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-zg-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler = 0
anfragen = []


def check(ok, name):
    global fehler
    print(("OK    " if ok else "FEHLT ") + name)
    fehler += 0 if ok else 1


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _antwort(self):
        n = int(self.headers.get("Content-Length") or 0)
        anfragen.append((self.command, self.path, dict(self.headers), self.rfile.read(n)))
        code, b = 200, b'{"ok":true,"echo":"erfundener-token-1"}'
        if self.path.startswith("/api/") and self.headers.get("Authorization") != "Bearer erfundener-token-1":
            code = 401
        elif self.command == "PROPFIND":
            code, b = 207, (b'<d:multistatus xmlns:d="DAV:"><d:response><d:href>/dav/</d:href></d:response><d:response><d:href>/dav/Bilder/</d:href></d:response>'
                            b'<d:response><d:href>/dav/a%20b.txt</d:href></d:response></d:multistatus>')
        elif self.path.startswith("/eimer"):
            b = b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Contents><Key>v/1.mp4</Key></Contents></ListBucketResult>'
        elif self.path == "/api/weg":
            code = 302
        self.send_response(code)
        if code == 302:
            self.send_header("Location", "http://localhost:1/klau")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    do_GET = do_POST = do_PROPFIND = _antwort


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{srv.server_port}"

DEPLOY = {"winscpPath": "C:\\x", "siteUrl": "https://cm.example", "cronKey": "cron-erfunden-123456", "vapid": {"public": "oeffentlich", "private": "vapid-erfunden-1"},
          "db": {"host": "rdbms.strato.de", "port": 3306, "name": "cmdb", "user": "cmuser", "password": "db-erfunden-1"}}
PHP = """<?php
// 'db' => ['password' => 'nicht-das']
return ['db' => ['host' => 'db.example', 'port' => 3307, 'name' => 'rb', 'user' => 'rbu', 'password' => 'php\\'erfunden-1'],
  'cron_key' => 'cron-erfunden-654321', 'debug' => false];"""
DSV = [("ChallengeMe", "DEPLOY_CONFIG komplett", json.dumps(DEPLOY)), ("ChallengeMe", "SSH_HOST", "ssh.strato.de"), ("ChallengeMe", "SSH_USER", "cm.example"),
       ("ChallengeMe", "SSH_PASSWORD", "ssh-erfunden-1"), ("ChallengeMe", "Keystore (Base64)", base64.b64encode(b"\xfe\xed\xfe\xedabc").decode()),
       ("ChallengeMe", "Keystore-Passwort", "ks-erfunden-1"), ("ChallengeMe", "Key-Alias", "upload"), ("ChallengeMe", "Key-Passwort", "kp-erfunden-1"),
       ("ChallengeMe", "EXPO_TOKEN", "expo-erfunden-1"), ("ChallengeMe", "DB_PASSWORD", "einsam-erfunden"),
       ("WeatherNow", "WN_KEYSTORE_B64", "QUJD"), ("WeatherNow", "WN_KEYSTORE_PASSWORD", "wn-erfunden-1"),
       ("WeatherNow", "WN_GALAXY_KEYSTORE_B64", "REVG"), ("WeatherNow", "WN_GALAXY_KEYSTORE_PASSWORD", "gal-erfunden-1"),
       ("Bot", "Musik-Bot", "MTIzNDU2Nzg5MDEyMzQ1Njc4." + "AbCdEf." + "x" * 38)]


async def main():
    for f in (h._db_init, h._p3_init, h._thoughts_init, h._listen_init, h._as_init):
        f()
    s = h._secrets_load()
    s["dsv_zugaenge"] = {"ts": 9e12, "eintraege": [{"id": str(i), "projekt": p, "name": n, "wert": w, "hinweis": ""} for i, (p, n, w) in enumerate(DSV)],
                         "system": [{"name": "AMP-Zugang", "art": "amp", "felder": {"url": B, "benutzer": "u", "passwort": "amp-erfunden-1", "fremd": "x"}},
                                    {"name": "Unbekannt", "art": "gibtsnicht", "felder": {"a": "b"}}, "kaputt"],
                         "app_einstellungen": [{"id": "challengeme", "name": "ChallengeMe", "ok": True, "fehler": "", "werte": {"Werbung an": "ja", "Google-Login an": "nein", "AdMob-Banner": ""}},
                                               {"id": "x", "name": "Weg", "ok": False, "fehler": "nicht erreichbar", "werte": []}]}
    h._secrets_save(s)
    alle = h.zg_eintraege()
    hat = {(e["projekt"], e["art"], e["name"]): e for e in alle}
    db = hat.get(("ChallengeMe", "datenbank", "Datenbank (MySQL/MariaDB)"))
    check(db and db["felder"]["passwort"] == "db-erfunden-1" and db["felder"]["name"] == "cmdb", "Datenbank aus DEPLOY_CONFIG")
    ssh = hat.get(("ChallengeMe", "ssh", "SSH / SFTP"))
    check(ssh and ssh["felder"] == {"host": "ssh.strato.de", "benutzer": "cm.example", "passwort": "ssh-erfunden-1"}, "SSH aus drei Einzelwerten")
    sig = [e for e in alle if e["art"] == "signatur"]
    check(sorted((e["projekt"], e["felder"].get("passwort")) for e in sig) == [("ChallengeMe", "ks-erfunden-1"), ("WeatherNow", "gal-erfunden-1"), ("WeatherNow", "wn-erfunden-1")]
          and sig[0]["felder"]["alias"] == "upload" and sig[0]["felder"]["schluessel_passwort"] == "kp-erfunden-1", f"drei Keystores getrennt: {[(e['name'], sorted(e['felder'])) for e in sig]}")
    check(any(e["art"] == "api" and e["felder"]["anmeldung"] == "bot" for e in alle), "Discord-Token am Aussehen erkannt")
    check(any(e["art"] == "webpush" for e in alle) and any(e["name"] == "cronKey" for e in alle) and not any("winscp" in e["name"].lower() for e in alle), "VAPID und Cron-Schlüssel ja, Pfade nein")
    check({"EXPO_TOKEN", "DB_PASSWORD"} <= {e["name"] for e in alle}, "Unbekanntes und Unvollständiges bleibt erhalten")
    check([e["id"] for e in h.zg_eintraege()] == [e["id"] for e in alle] and len({e["id"] for e in alle}) == len(alle), "Kennungen fest und eindeutig")
    n = h.zg_erkennen(h._zg_paare(PHP), "Regalblick", "config.php")
    check([(e["art"], e["felder"].get("passwort"), e["felder"].get("port")) for e in n if e["art"] == "datenbank"] == [("datenbank", "php'erfunden-1", "3307")] and len(n) == 2, f"PHP-Datei: {[e['name'] for e in n]}")
    n = h.zg_erkennen(h._zg_paare('# Kommentar=1234567\nMQTT_HOST=mq.example\nexport MQTT_USER="u"\nMQTT_PASSWORD=mqtt-erfunden\nWLAN_SSID=Netz\nWLAN_PASSWORT=wlan-erfunden\nTHEMA=blau\n'), "KiraWT32", ".env")
    check(sorted(e["art"] for e in n) == ["mqtt", "wlan"], ".env: MQTT und WLAN")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://t", auth=("jarvis", "geheimes-passwort-123")) as c:
        roh = (await c.get("/j/zg")).text
        geheim = [w for _p, _n, w in DSV[3:4] + DSV[5:6] + DSV[8:10] + DSV[14:]] + ["db-erfunden-1", "vapid-erfunden-1", "cron-erfunden-123456"]
        check("ChallengeMe" in roh and not [w for w in geheim if w in roh], "Liste zeigt keine Werte")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=("203.0.113.9", 1)), base_url="http://t") as fremd:
            check((await fremd.get("/j/zg")).status_code in (401, 403, 303, 302), "ohne Anmeldung keine Liste")
        r = (await c.post("/j/zg/einlesen", json={"projekt": "Regalblick", "dateien": [{"name": "config.php", "b64": base64.b64encode(PHP.encode()).decode()}]})).json()
        check(r["ok"] and "2 Zugänge" in r["msg"] and "erfunden" not in json.dumps(r), f"Datei einlesen: {r['msg']}")
        r = (await c.post("/j/zg/einlesen", json={"projekt": "Regalblick", "dateien": [{"name": "config.php", "b64": base64.b64encode(PHP.encode()).decode()}]})).json()
        check(r["ok"] and r["neu"] == [] and "gab es schon" in r["msg"], "zweites Einlesen legt nichts doppelt an")
        r = (await c.post("/j/zg", json={"art": "api", "projekt": "Test", "name": "Dienst", "felder": {"url": B + "/api", "token": "erfundener-token-1", "pruefpfad": "ok"}})).json()
        check(r["ok"] and r["test"]["ok"] is True, f"API speichern und testen: {r['msg']}")
        zid = r["id"]
        r = (await c.post("/j/zg", json={"id": zid, "art": "api", "projekt": "Test", "name": "Dienst 2", "felder": {"url": B + "/api", "token": "", "pruefpfad": "ok"}})).json()
        check(r["ok"] and r["test"]["ok"] and h._zg_finden("Test Dienst 2")["felder"]["token"] == "erfundener-token-1", "leeres Passwortfeld behält den alten Wert")
        amp = [e for e in h.zg_eintraege() if e["projekt"] == "devsven.de"]
        check([(e["art"], sorted(e["felder"])) for e in amp] == [("amp", ["benutzer", "passwort", "url"])], f"übrige Karten von devsven.de übernommen: {[(e['name'], e['art']) for e in amp]}")
        sch = [e for e in (await c.get("/j/zg")).json()["eintraege"] if e["art"] == "appschalter"]
        check(len(sch) == 1 and sch[0]["projekt"] == "ChallengeMe" and sch[0]["fest"] and sch[0]["felder"] == {"Werbung an": "Werbung an: ja", "Google-Login an": "Google-Login an: nein"}, f"App-Schalter übernommen: {sch}")
        r = (await c.post("/j/zg", json={"id": sch[0]["id"], "art": "appschalter", "felder": {"Werbung an": "nein"}})).json()
        check(not r["ok"] and "devsven.de" in r["msg"], "App-Schalter nicht nur scheinbar änderbar")
        # Eingaben prüfen, ohne zu speichern
        n1 = len(h.zg_eintraege())
        r = (await c.post("/j/zg/test", json={"eintrag": {"art": "api", "projekt": "Test", "name": "Neu", "felder": {"url": B + "/api", "token": "erfundener-token-1", "pruefpfad": "ok"}}})).json()
        check(r["ok"] and len(h.zg_eintraege()) == n1, f"Eingaben geprüft, nichts gespeichert: {r}")
        r = (await c.post("/j/zg/test", json={"eintrag": {"art": "api", "felder": {}}})).json()
        check(r["ok"] is False and "Adresse" in r["msg"], f"Prüfen nennt fehlende Felder: {r}")
        # Von devsven.de übernommen: in Jarvis änderbar, Kopie bleibt, Zurücksetzen holt den alten Stand
        d = next(e for e in h.zg_eintraege() if e["art"] == "datenbank" and e["projekt"] == "ChallengeMe" and e["id"].startswith("d"))
        kopie = json.dumps(h._secrets_load()["dsv_zugaenge"])
        r = (await c.post("/j/zg", json={"id": d["id"], "art": "datenbank", "projekt": "ChallengeMe", "name": d["name"],
                                         "felder": {**d["felder"], "host": "127.0.0.1", "port": "1", "passwort": ""}})).json()
        da = [e for e in h.zg_eintraege() if e["art"] == "datenbank" and e["projekt"] == "ChallengeMe"]
        check(r["ok"] and len(da) == 1 and da[0]["felder"]["host"] == "127.0.0.1" and da[0]["felder"]["passwort"] == "db-erfunden-1", "devsven-Zugang in Jarvis geändert, Passwort behalten, nicht doppelt")
        check(json.dumps(h._secrets_load()["dsv_zugaenge"]) == kopie, "Kopie von devsven.de unverändert")
        r = (await c.post("/j/zg", json={"id": r["id"], "art": "datenbank", "projekt": "ChallengeMe", "name": "Umbenannt", "felder": {**da[0]["felder"]}})).json()
        check(r["ok"] and len([e for e in h.zg_eintraege() if e["art"] == "datenbank" and e["projekt"] == "ChallengeMe"]) == 1, "zweimal ändern geht")
        r = (await c.post("/j/zg/del", json={"id": r["id"]})).json()
        check(r["ok"] and any(e["id"] == d["id"] and e["felder"] == d["felder"] for e in h.zg_eintraege()), "zurückgesetzt")
        r = (await c.post("/j/zg/del", json={"id": alle[0]["id"]})).json()
        check(not r["ok"], "und nicht löschbar")

    ctx = {"dev": "t"}
    r = await h.tool_run("zugang_lesen", {"zugang": "Test Dienst 2", "was": "ok"}, ctx)
    check(r.get("status") == 200 and "erfundener" not in json.dumps(r) and "•••" in r["antwort"], "Schlüssel wird aus der Antwort entfernt")
    n0 = len(anfragen)
    for boese in ("https://boese.example/x", B.replace("127.0.0.1", "localhost") + "/api/x", B.replace("//", "//a:b@") + "/api/x"):
        r = await h.tool_run("zugang_lesen", {"zugang": "Test Dienst 2", "was": boese}, ctx)
        check("gilt nur für" in str(r.get("fehler")), "Schlüssel nie an fremde Adresse: " + boese.split("/")[2][:24])
    check(len(anfragen) == n0, "dabei ging keine Anfrage raus")
    r = await h.tool_run("zugang_lesen", {"zugang": "Test Dienst 2", "was": "weg"}, ctx)
    check(r.get("status") == 302, "Weiterleitungen werden nicht verfolgt")
    r = await h.tool_run("zugang_aendern", {"zugang": "Test Dienst 2", "was": "x", "daten": {"a": 1}}, ctx)
    check(r == {"_needs_ok": True}, "Ändern fragt vorher")
    h._zg_speichern([{"id": "", "art": "webdav", "name": "HiDrive", "projekt": "Test", "felder": {"url": B + "/dav", "benutzer": "u", "passwort": "dav-erfunden"}},
                     {"id": "", "art": "s3", "name": "Eimer", "projekt": "Test", "felder": {"url": B, "bucket": "eimer", "schluessel_id": "AK", "geheim": "s3-erfunden", "region": "fsn1"}}])
    r = await h.tool_run("zugang_lesen", {"zugang": "Test HiDrive"}, ctx)
    check(r.get("inhalt") == ["Bilder/", "a b.txt"], f"WebDAV-Ordner: {r}")
    r = await h.tool_run("zugang_lesen", {"zugang": "Test Eimer"}, ctx)
    check(r.get("inhalt") == ["v/1.mp4"] and "Credential=AK/" in anfragen[-1][2]["Authorization"], f"S3-Ordner: {r}")

    rufe = []

    async def rs(x, cmd, timeout=0, stdin=None, as_root=False):
        rufe.append((x, cmd, stdin))
        return {"code": 0, "ausgabe": "name\tvalue\nads_google_client_secret\tGOCSPX-streng\nads_enabled\t1\n", "fehler": ""}
    h.rs_run = rs
    r = await h.tool_run("zugang_lesen", {"zugang": "ChallengeMe Datenbank", "was": "SELECT name, value FROM app_state;"}, ctx)
    check(r.get("zeilen") == [{"name": "ads_google_client_secret", "value": "•••"}, {"name": "ads_enabled", "value": "1"}], f"Strato-Datenbank über SSH, Geheimes verdeckt: {r}")
    check(rufe and rufe[0][0]["host"] == "ssh.strato.de" and "db-erfunden-1" not in rufe[0][1] and rufe[0][2] == "db-erfunden-1\n" and "READ ONLY" in rufe[0][1], "Passwort nicht im Befehl, nur lesend")
    n0 = len(rufe)
    for sql in ("DELETE FROM users", "SELECT 1; DROP TABLE users", "SELECT 1 INTO OUTFILE '/tmp/x'", "/*!50000 DROP TABLE x */", ""):
        try:
            h._zg_sql_pruefen(sql, True)
            check(False, "abgelehnt: " + sql)
        except h.ZgError:
            check(True, "abgelehnt: " + (sql or "leer"))
    try:
        h._zg_sql_pruefen("DELETE FROM users", False)
        check(False, "DELETE ohne WHERE")
    except h.ZgError:
        check(True, "DELETE ohne WHERE abgelehnt, auch beim Ändern")
    check(h._zg_sql_pruefen("SELECT * FROM t WHERE a='x;y'", True) != "" and len(rufe) == n0, "Strichpunkt im Text ist erlaubt")
    for p in ("api/config.php", "../x/.env", "a/_config/zugaenge.json", ".ssh/id_ed25519", "deploy.local.json"):
        try:
            h._zg_datei_ok(p)
            check(False, "Datei mit Geheimem: " + p)
        except h.ZgError:
            check(True, "liest nicht: " + p)
    r = await h.phase2_intent("Welche Zugänge hast du?", "t")
    check(r and "Projekte" in r["say"] and "erfunden" not in json.dumps(r), "Sprache: " + str((r or {}).get("say")))
    fakten = [x["text"] for x in h._q("SELECT text FROM facts WHERE source='zugaenge'")]
    check(any("ChallengeMe" in f for f in fakten) and not any("erfunden" in f for f in fakten), "im Gehirn nur Namen")


asyncio.run(main())
srv.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print("Alles ok." if not fehler else f"{fehler} Fehler")
sys.exit(1 if fehler else 0)
