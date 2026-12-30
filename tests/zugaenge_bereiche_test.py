"""Zugangsdaten: Punkt je Bereich, gleiche Schlüssel („So gewollt“), alles prüfen, Meldung nur bei neuen Fehlern (30.12.).
Alle Werte sind erfunden, kein Netz nötig. Aufruf: python tests/zugaenge_bereiche_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-zgp-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = 0
KEY, PW = "AIza" + "a" * 35, "Gemeinsam-4711"


def check(ok, name):
    global fehler
    print(("OK    " if ok else "FEHLT ") + name)
    fehler += 0 if ok else 1


async def main():
    h._db_init()
    s = h._secrets_load()
    s.update(ai_gemini_key=KEY, ai_gemini_model="gemini-x", gm_key=KEY, github_token="ghp_" + "g" * 30, spotify_refresh_token="sp-refresh-1", whatsapp_key="1234567", whatsapp_phone="+49170",
             amp_url="https://amp.example:8080", amp_user="jarvis", amp_pass=PW,
             mail_accounts=[{"id": "m1", "address": "post@example.de", "password": "mail-passwort", "provider": "gmail"}],
             zugaenge=[{"id": "z1", "art": "datenbank", "name": "DB", "projekt": "Testapp", "felder": {"host": "db.example", "name": "x", "benutzer": "u", "passwort": PW}},
                       {"id": "z2", "art": "amp", "name": "Panel", "projekt": "Testapp", "felder": {"url": "https://amp.example:8080/", "benutzer": "jarvis", "passwort": PW}},
                       {"id": "z3", "art": "mail", "name": "Post", "projekt": "Testapp", "felder": {"host": "smtp.example", "benutzer": "post@example.de", "passwort": "mail-passwort"}}],
             dsv_zugaenge={"ts": 9e9, "eintraege": [{"projekt": "A", "name": "X_API_KEY", "wert": "nur-devsven-doppelt"}, {"projekt": "B", "name": "Y_API_KEY", "wert": "nur-devsven-doppelt"}]})
    h._secrets_save(s)

    # --- gleiche Schlüssel ---
    g = h.zgp_gleiche()
    check(len(g) == 2, f"zwei Gruppen: {[x['namen'] for x in g]}")
    ki = next(x for x in g if "ki" in x["bereiche"])
    pw = next(x for x in g if "amp" in x["bereiche"])
    check(ki["bereiche"] == ["ki", "maps"] and ki["namen"] == ["Google Gemini", "Google Maps"], "Gemini und Maps teilen einen Schlüssel")
    check("Testapp: DB" in pw["namen"] and "zg" in pw["bereiche"], "gleiches Passwort in AMP und Datenbank")
    check(not any("mail" in x["bereiche"] for x in g), "dasselbe Postfach an zwei Stellen ist nicht doppelt")
    check(not any("A: " in n for x in g for n in x["namen"]), "nur auf devsven.de doppelt: zeigt schon die Webseite")
    check(KEY not in json.dumps(h.zgp_stand()) and PW not in json.dumps(h.zgp_stand()), "nie ein Wert in der Anzeige")
    b = h.zgp_stand()["bereiche"]
    check(b["ki"]["farbe"] == "gelb" and b["github"]["farbe"] == "neutral" and b["ha"]["farbe"] == "leer" and b["wa"]["farbe"] == "neutral" and not b["wa"]["test"], "Farben vor der Prüfung")

    # --- prüfen (alles nachgebaut) ---
    kaputt, rufe, gemeldet = set(), [], []

    def nach(name, wert=None):
        async def f(*a, **kw):
            rufe.append((name, a))
            if name in kaputt:
                raise RuntimeError(f"{name} geht nicht, Schlüssel {KEY}")
            return wert
        return f

    async def http(name, url, kopf, gut="Schlüssel gilt."):
        rufe.append((name, url))
        return name, name not in kaputt, "Schlüssel ungültig oder gelöscht." if name in kaputt else gut

    async def zg(e):
        return {"ok": e["name"] not in kaputt, "msg": "Anmeldung klappt." if e["name"] not in kaputt else "Anmeldung abgelehnt."}
    h._ai_models, h._sp, h._zgp_http, h.zg_testen = nach("ki", ["gemini-x"]), nach("spotify", {}), http, zg
    h.amp_test, h.j_google_maps_test = nach("amp", {"ok": True, "msg": "Verbunden."}), nach("maps", h.JSONResponse({"ok": True, "msg": "Geht."}))
    h.mail_list = nach("mail", {"error": "", "accounts": [{"address": "post@example.de", "error": ""}]})
    h.announce = lambda text, *a, **kw: gemeldet.append(text)
    h.ZGP_PAUSE = 0
    verboten = []

    async def nie(*a, **kw):
        verboten.append(a)
        return None
    h._ai_call = h.push_whatsapp = h.sms_send = nie
    await h.zgp_taeglich()
    st = h.zgp_stand()
    b = st["bereiche"]
    check(not gemeldet and st["rot"] == 0 and b["github"]["farbe"] == "gruen" and b["spotify"]["farbe"] == "gruen", f"alles in Ordnung, keine Meldung {gemeldet}")
    check(b["ki"]["farbe"] == "gelb", "gleicher Schlüssel bleibt gelb, auch wenn er geht")
    check(not verboten, "keine KI-Anfrage, keine Nachricht verschickt")

    kaputt.update({"spotify", "DB"})
    await h.zgp_taeglich()
    b = h.zgp_stand()["bereiche"]
    check(len(gemeldet) == 1 and "2 Zugänge" in gemeldet[0] and "Spotify" in gemeldet[0] and "Testapp: DB" in gemeldet[0], f"eine Meldung für beide: {gemeldet}")
    check(KEY not in gemeldet[0] and KEY not in json.dumps(b), "Fehlertexte ohne Schlüssel")
    check(b["spotify"]["farbe"] == "rot" and b["zg"]["farbe"] == "rot", "Bereiche rot")
    check(sum(1 for r in rufe if r[0] == "spotify") == 3, "Fehler wird ein zweites Mal geprüft")
    await h.zgp_taeglich()
    check(len(gemeldet) == 1, "gleicher Fehler wird nicht noch einmal gemeldet")
    kaputt.discard("spotify")
    await h.zgp_taeglich()
    kaputt.add("spotify")
    await h.zgp_taeglich()
    check(len(gemeldet) == 2 and "Ein Zugang" in gemeldet[1], "nach Reparatur und neuem Ausfall wieder")
    r = await h.zgp_pruefen("github")
    check(list(r) == ["github"] and h.zgp_stand()["bereiche"]["spotify"]["farbe"] == "rot", "ein Bereich allein, die anderen bleiben")

    # --- „So gewollt“ ---
    h._kv_set("zgp_ok", {ki["fp"]: 1})
    check(h.zgp_stand()["bereiche"]["ki"]["farbe"] == "gruen", "So gewollt macht grün")
    s = h._secrets_load()
    s["ai_gemini_key"] = s["gm_key"] = "AIza" + "b" * 35
    h._secrets_save(s)
    check(h.zgp_stand()["bereiche"]["ki"]["farbe"] == "gelb", "neuer gemeinsamer Schlüssel: wieder fragen")
    s["gm_key"] = "AIza" + "c" * 35
    h._secrets_save(s)
    check(h.zgp_stand()["bereiche"]["ki"]["farbe"] == "gruen", "eigener Schlüssel: grün")

    # --- Ergebnis der Webseite ---
    gemeldet.clear()
    h.zgp_von_devsven({"t": 5, "n": 1, "fehler": [{"titel": "Blog", "text": "Schlüssel ungültig", "art": "fehler"}]})
    h.zgp_von_devsven({"t": 5, "n": 1, "fehler": [{"titel": "Blog", "text": "Schlüssel ungültig", "art": "fehler"}]})
    check(len(gemeldet) == 1 and "Blog" in gemeldet[0] and h.zgp_stand()["devsven"][0]["titel"] == "Blog", f"Fehler von devsven.de einmal gemeldet: {gemeldet}")
    h.zgp_von_devsven({"t": 6, "n": 0, "fehler": []})
    h.zgp_von_devsven(None)
    check(len(gemeldet) == 1 and not h.zgp_stand()["devsven"], "wieder in Ordnung: still")

    # --- über HTTP ---
    async with h.httpx.AsyncClient(transport=h.httpx.ASGITransport(app=h.app), base_url="http://127.0.0.1", auth=("jarvis", "geheimes-passwort-123")) as c:
        j = (await c.get("/j/zg/bereiche")).json()
        check(j["bereiche"]["amp"]["farbe"] == "gelb" and set(j) >= {"laeuft", "rot", "gelb", "t"}, "Stand über HTTP")
        fp = j["bereiche"]["amp"]["gleich"][0]["fp"]
        check((await c.post("/j/zg/gleich", json={"fp": fp, "an": True})).json()["ok"] and h.zgp_stand()["bereiche"]["amp"]["farbe"] == "gruen", "So gewollt über HTTP")
        check((await c.post("/j/zg/gleich", json={"fp": fp, "an": False})).json()["ok"] and h.zgp_stand()["bereiche"]["amp"]["farbe"] == "gelb", "Rückgängig")
        check(not (await c.post("/j/zg/gleich", json={"fp": "gibtsnicht", "an": True})).json()["ok"], "fremde Gruppe abgelehnt")
        j = (await c.post("/j/zg/pruefen", json={"bereich": "spotify"})).json()
        check(j["ok"] is False and KEY not in json.dumps(j), "ein Bereich über HTTP: " + j["msg"])
        check((await c.post("/j/zg/pruefen", json={"bereich": "ha"})).json()["msg"] == "Noch nicht eingerichtet.", "nicht eingerichtet")
        check((await c.post("/j/zg/pruefen", json={})).json()["laeuft"], "alles prüfen startet")
        for _ in range(200):
            await asyncio.sleep(0.02)
            if not h._zgp["laeuft"]:
                break
        check(not h._zgp["laeuft"] and h.zgp_stand()["bereiche"]["spotify"]["farbe"] == "rot", "und wird fertig")


asyncio.run(main())
shutil.rmtree(tmp, ignore_errors=True)
print("Alles ok." if not fehler else f"{fehler} Fehler")
sys.exit(1 if fehler else 0)
