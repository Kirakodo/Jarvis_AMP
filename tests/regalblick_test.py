"""Regalblick-Anbindung: nachgebaute Regalblick-API (/api/v1), Einrichtung per Chat, „Wo gibt es …?“, Einkaufsliste per Sprache,
Werkzeuge für den Agenten. Kein Netz nötig. Aufruf: python tests/regalblick_test.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-rb-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"

TOKEN = "rbk_" + "a" * 48
liste = ["Grillkohle"]
anfragen = []


class FakeRegalblick(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _handle(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        anfragen.append((self.command, u.path, q))
        if self.headers.get("Authorization") != "Bearer " + TOKEN:
            return self._send(401, {"error": {"code": "token_invalid", "message": "API-Token ungültig oder gelöscht."}})
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        p = u.path
        if p == "/api/v1":
            return self._send(200, {"service": "regalblick", "user": "Sven"})
        if p == "/api/v1/liste" and self.command == "GET":
            return self._send(200, {"liste": liste})
        if p == "/api/v1/liste" and self.command == "POST":
            name = {"batterie": "Batterien", "batterien": "Batterien"}.get(body.get("produkt", "").lower())
            if not name:
                return self._send(404, {"error": {"code": "unknown_product", "message": "Dieses Produkt kennt Regalblick noch nicht."}})
            if name not in liste:
                liste.append(name)
            return self._send(200, {"produkt": name, "liste": liste})
        if p.startswith("/api/v1/liste/") and self.command == "DELETE":
            name = unquote(p.rsplit("/", 1)[1]).lower()
            liste[:] = [x for x in liste if x.lower() != name]
            return self._send(200, {"liste": liste})
        if p == "/api/v1/suche":
            return self._send(200, {"produkt": "Shishakohle", "ladenarten": ["Baumarkt", "Tankstelle"], "laeden": [
                {"id": "node/1", "name": "Aral", "category": "Tankstelle", "distanceM": 400, "meldungen": None},
                {"id": "node/2", "name": "OBI", "category": "Baumarkt", "distanceM": 1500,
                 "meldungen": {"yes": 2, "no": 0, "last": 1, "price": 4.99}},
            ]})
        if p == "/api/v1/funde":
            return self._send(200, {"funde": [{"product": "grillkohle", "shopName": "OBI", "distanceM": 900, "price": 3.5}], "now": 1})
        return self._send(404, {"error": {"message": "not found"}})

    do_GET = do_POST = do_PUT = do_DELETE = _handle


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeRegalblick)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["JARVIS_REGALBLICK_URL"] = f"http://127.0.0.1:{srv.server_address[1]}"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg))
    if not ok:
        fehler.append(str(msg))


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    dev = "testgeraet"
    check(h._rb_conf() is None, "ohne Token nicht eingerichtet")
    r = await h.phase2_intent("Wo gibt es Shishakohle?", dev)
    check(not (r and "Aral" in str(r.get("say"))), "ohne Einrichtung keine Regalblick-Antwort")

    # Einrichtung per Chat
    r = await h.phase2_intent("Regalblick Token " + TOKEN, dev)
    check(r and r.get("handled") and "eingerichtet" in r["say"] and "Sven" in r["say"], f"Einrichtung per Chat: {r and r.get('say')}")
    check(h._secrets_load().get("rb_token") == TOKEN, "Token gespeichert")

    # Suche ohne gemeldeten Standort: rund um den Standard-Ort
    anfragen.clear()
    r = await h.phase2_intent("Wo gibt es Shishakohle?", dev)
    check("52.35" in str(anfragen[-1][2].get("lat")), "ohne Standort: Standard-Ort Nuthetal")
    h._kv_set("location", {"lat": 52.52, "lon": 13.405, "label": "Berlin", "t": h.time.time()})
    r = await h.phase2_intent("Wo bekomme ich hier Shishakohle", dev)
    say = (r or {}).get("say", "")
    check("OBI" in say and "2 Leute" in say and "4,99" in say, f"bestätigter Laden zuerst: {say}")
    check(anfragen[-1][2].get("lat") == "52.5200", f"Standort mitgeschickt: {anfragen[-1][2]}")

    # Einkaufsliste per Sprache
    r = await h.phase2_intent("Was steht auf meiner Einkaufsliste?", dev)
    check("Grillkohle" in r["say"], f"Liste vorlesen: {r['say']}")
    r = await h.phase2_intent("Setz Batterie auf die Einkaufsliste", dev)
    check("Batterien steht jetzt" in r["say"] and liste == ["Grillkohle", "Batterien"], f"hinzufügen: {r['say']}")
    r = await h.phase2_intent("Setz Raumschiff auf die Einkaufsliste", dev)
    check("kennt Regalblick noch nicht" in r["say"], f"unbekannt: {r['say']}")
    r = await h.phase2_intent("Streich Grillkohle von der Einkaufsliste", dev)
    check(liste == ["Batterien"], f"entfernen: {r['say']}")

    # Werkzeuge für den Agenten
    out = await h.TOOLS["regalblick_suche"]["fn"]({"produkt": "Shishakohle"}, {})
    check(out.get("produkt") == "Shishakohle" and len(out.get("laeden")) == 2, f"Werkzeug Suche: {out}")
    out = await h.TOOLS["regalblick_liste"]["fn"]({"aktion": "zeigen"}, {})
    check(out.get("liste") == ["Batterien"], f"Werkzeug Liste: {out}")
    out = await h.TOOLS["regalblick_funde"]["fn"]({}, {})
    check(out.get("funde") and out["funde"][0]["shopName"] == "OBI", f"Werkzeug Funde: {out}")

    # Falsches Token: verständlicher Fehler
    s = h._secrets_load()
    s["rb_token"] = "rbk_" + "b" * 48
    h._secrets_save(s)
    r = await h.rb_test()
    check(not r["ok"] and "ungültig" in r["msg"], f"falsches Token: {r['msg']}")

    srv.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
