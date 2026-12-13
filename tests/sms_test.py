"""SMS-Anbindung (Satelliten-SMS): Attrappe, nachgebaute Twilio-API (Senden, Abholen, Konto prüfen), Webhook mit Signatur,
nur erlaubte Nummern, Kürzen, Grenze pro Stunde, Sprache ohne Fenster, Push per SMS.

Kein Netz und keine echte Nummer nötig. Aufruf: python tests/sms_test.py
"""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-sms-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"

SID = "AC" + "1" * 32
TOKEN = "f" * 32
JARVIS_NR = "+4915100000001"
MEIN_NR = "+4917000000002"
FREMD_NR = "+4916000000003"
gesendet, eingang = [], []


class FakeTwilio(BaseHTTPRequestHandler):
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
        ok = self.headers.get("Authorization") == "Basic " + base64.b64encode(f"{SID}:{TOKEN}".encode()).decode()
        if not ok:
            return self._send(401, {"code": 20003, "message": "Authenticate", "status": 401})
        u = urlparse(self.path)
        base = f"/2010-04-01/Accounts/{SID}"
        if u.path == base + ".json":
            return self._send(200, {"sid": SID, "friendly_name": "Testkonto", "status": "active"})
        if u.path == base + "/IncomingPhoneNumbers.json":
            q = parse_qs(u.query)
            hit = q.get("PhoneNumber", [""])[0] == JARVIS_NR
            return self._send(200, {"incoming_phone_numbers": [{"phone_number": JARVIS_NR, "capabilities": {"sms": True}}] if hit else []})
        if u.path == base + "/Messages.json" and self.command == "POST":
            n = int(self.headers.get("Content-Length") or 0)
            d = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
            gesendet.append(d)
            return self._send(201, {"sid": f"SM{len(gesendet):032d}", "status": "queued"})
        if u.path == base + "/Messages.json":
            q = parse_qs(u.query)
            msgs = [m for m in reversed(eingang) if m["to"] == q.get("To", [""])[0]]
            return self._send(200, {"messages": msgs})
        return self._send(404, {"message": "not found"})

    do_GET = do_POST = _handle


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeTwilio)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["JARVIS_TWILIO_API"] = f"http://127.0.0.1:{srv.server_address[1]}"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg))
    if not ok:
        fehler.append(str(msg))


fragen = []


async def fake_run(text, hist, dev="homeassistant", ua=""):
    fragen.append((text, dev, len(hist)))
    if "lang" in text:
        return {"text": "**Ausführlich:** " + "Das ist ein sehr langer Satz über das Wetter. " * 30}
    if "licht" in text.lower():
        return {"text": "Soll ich das Licht im Wohnzimmer ausschalten?", "confirm": {"id": 1}}
    return {"text": f"Antwort auf: {text} 😀"}


async def sms_eingang(c, params, url="https://jarvis.example:8765/j/sms/eingang", token=TOKEN, sig=None):
    data = url + "".join(k + params[k] for k in sorted(params))
    s = sig or base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()
    return await c.post("/j/sms/eingang", content=urlencode(params), headers={
        "Content-Type": "application/x-www-form-urlencoded", "X-Twilio-Signature": s, "Host": "jarvis.example:8765",
        "X-Forwarded-Proto": "https"})


async def warte(n_gesendet, sek=5.0):
    for _ in range(int(sek * 20)):
        if len(gesendet) >= n_gesendet:
            return True
        await asyncio.sleep(0.05)
    return False


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    h._ha_assist_run = fake_run

    async def kurz(text, n):  # ohne KI: nur abschneiden
        return h._sms_fit(text, n)
    h._sms_short = kurz
    dev = "testgeraet"

    # --- Standard: aus ---
    c = h._sms_conf()
    check(not c["an"] and c["anbieter"] == "attrappe", f"Standard: aus, Attrappe ({c['an']}, {c['anbieter']})")
    st = h.sms_status()
    check("aus" in st["antwort"] and "Handynummer" in st["fehlt"], f"Status: {st['antwort']}")
    ok, msg = await h.sms_send(MEIN_NR, "x")
    check(not ok and "aus" in msg, f"Senden, solange aus: {msg}")

    # --- Nummern ---
    check(h._sms_norm("0170 / 123 45-67") == "+491701234567", "0170 … -> +49170…")
    check(h._sms_norm("0049 170 1234567") == "+491701234567", "0049 -> +49")
    check(h._sms_norm("hallo") == "", "keine Nummer -> leer")

    # --- Einrichten per Sprache (Attrappe) ---
    r = await h.phase2_intent("Meine Nummer für SMS ist 0170 0000000 2", dev)
    check(r and r.get("handled") and MEIN_NR in r["say"], f"Nummer per Sprache: {r and r.get('say')}")
    s = h._secrets_load()
    s["sms_erlaubt"] = MEIN_NR
    h._secrets_save(s)
    r = await h.phase2_intent("Simuliere eine SMS: Wie wird das Wetter morgen?", dev)
    check(r and "Antwort auf: Wie wird das Wetter morgen?" in r.get("say", ""), f"Simulieren per Sprache: {r and r.get('say')}")
    check(fragen and fragen[-1][1] == "sms", f"Antwort lief als Gerät „sms“: {fragen[-1:]}")
    box = h._kv_get("sms_attrappe", [])
    check(box and box[-1]["an"] == MEIN_NR and "😀" not in box[-1]["text"], f"Attrappe hat die SMS (ohne Emoji): {box[-1:]}")
    r = await h.phase2_intent("Schalte SMS an", dev)
    check(h._sms_conf()["an"], f"„Schalte SMS an“ -> {r and r.get('say')}")
    r = await h.phase2_intent("Ist SMS eingerichtet?", dev)
    check("Attrappe" in (r or {}).get("say", ""), f"Status per Sprache: {(r or {}).get('say')}")

    # --- Fremde Nummer wird ignoriert ---
    n = len(h._kv_get("sms_attrappe", []))
    r = await h.sms_answer(FREMD_NR, "Hallo, wer bist du?")
    check(not r["ok"] and len(h._kv_get("sms_attrappe", [])) == n, "fremde Nummer: keine Antwort")
    ok, msg = await h.sms_send(FREMD_NR, "x")
    check(not ok and "eingetragenen" in msg, f"an fremde Nummer senden verboten: {msg}")

    # --- Kürzen, Rückfrage, Hilfe ---
    r = await h.sms_answer(MEIN_NR, "Erklär es lang")
    check(r["ok"] and len(r["antwort"]) <= 300 and "**" not in r["antwort"], f"lange Antwort gekürzt: {len(r['antwort'])} Zeichen")
    r = await h.sms_answer(MEIN_NR, "Licht aus")
    check("Ja oder Nein" in r["antwort"], f"Rückfrage: {r['antwort']}")
    r = await h.sms_answer(MEIN_NR, "Ja")
    check(fragen[-1][2] >= 3, f"Verlauf je Nummer bleibt (Ja kommt mit Vorgeschichte): {fragen[-1]}")
    r = await h.sms_answer(MEIN_NR, "Hilfe")
    check("Schreib einfach" in r["antwort"], "Hilfe-SMS")

    # --- Twilio ---
    s = h._secrets_load()
    s.update(sms_anbieter="twilio", sms_sid=SID, sms_token="falsch-falsch-falsch", sms_nummer=JARVIS_NR)
    h._secrets_save(s)
    r = await h.sms_test()
    check(not r["ok"] and "Anmeldung" in r["msg"], f"falsches Token: {r['msg']}")
    s["sms_token"] = TOKEN
    s["sms_nummer"] = "+4915199999999"
    h._secrets_save(s)
    r = await h.sms_test()
    check(not r["ok"] and "gehört nicht" in r["msg"], f"fremde Jarvis-Nummer: {r['msg']}")
    s["sms_nummer"] = JARVIS_NR
    h._secrets_save(s)
    r = await h.sms_test()
    check(r["ok"] and gesendet and gesendet[-1]["To"] == MEIN_NR and gesendet[-1]["From"] == JARVIS_NR, f"Test-SMS: {r['msg']}")
    facts = h._q("SELECT text FROM facts WHERE ref='sms:anbindung'")
    check(facts and "SMS erreichbar" in facts[0]["text"], "SMS-Anbindung steht im Gehirn")

    # Simulieren mit echtem Anbieter: nichts geht raus
    n = len(gesendet)
    r = await h.sms_simulate("Wie spät ist es?")
    check(r["ok"] and len(gesendet) == n, f"Simulation mit Twilio sendet nicht: {r['msg']}")

    # Abholen: alte SMS nicht beantworten, neue schon
    eingang.append({"sid": "SMalt", "from": MEIN_NR, "to": JARVIS_NR, "body": "alte SMS", "direction": "inbound"})
    check(await h.sms_poll_once() == 0, "erster Abruf: alte SMS bleiben unbeantwortet")
    eingang.append({"sid": "SMneu1", "from": MEIN_NR, "to": JARVIS_NR, "body": "Wetter heute?", "direction": "inbound"})
    eingang.append({"sid": "SMfremd", "from": FREMD_NR, "to": JARVIS_NR, "body": "Spam", "direction": "inbound"})
    eingang.append({"sid": "SMaus", "from": JARVIS_NR, "to": MEIN_NR, "body": "x", "direction": "outbound-api"})
    n = len(gesendet)
    check(await h.sms_poll_once() == 2, "zweiter Abruf: 2 neue eingehende")
    await warte(n + 1)
    await asyncio.sleep(0.3)
    check(len(gesendet) == n + 1 and "Wetter heute?" in gesendet[-1]["Body"], f"nur meine SMS beantwortet: {gesendet[n:]}")
    check(await h.sms_poll_once() == 0, "dritter Abruf: nichts doppelt")

    # Webhook
    tr = httpx.ASGITransport(app=h.app, client=("203.0.113.9", 0))
    async with httpx.AsyncClient(transport=tr, base_url="http://jarvis.intern") as cl:
        p = {"AccountSid": SID, "MessageSid": "SMweb1", "From": MEIN_NR, "To": JARVIS_NR, "Body": "Termine morgen?"}
        r = await sms_eingang(cl, p)
        check(r.status_code == 404, f"Webhook aus, solange Weg „abholen“: {r.status_code}")
        s = h._secrets_load()
        s["sms_weg"] = "webhook"
        h._secrets_save(s)
        r = await sms_eingang(cl, p, sig="falsch")
        check(r.status_code == 403, f"falsche Signatur -> 403 ({r.status_code})")
        r = await sms_eingang(cl, p, token="anderes-token-anderes-token-1234")
        check(r.status_code == 403, "Signatur mit falschem Token -> 403")
        n = len(gesendet)
        r = await sms_eingang(cl, p)
        check(r.status_code == 200 and "<Response>" in r.text, f"richtige Signatur ohne Passwort -> {r.status_code}")
        await warte(n + 1)
        check(len(gesendet) == n + 1 and "Termine morgen?" in gesendet[-1]["Body"], "Webhook-SMS beantwortet")
        r = await sms_eingang(cl, p)
        await asyncio.sleep(0.3)
        check(len(gesendet) == n + 1, "gleiche MessageSid nicht doppelt")
        r = await cl.get("/j/sms")
        check(r.status_code == 401, f"/j/sms braucht Passwort ({r.status_code})")

    # Grenze pro Stunde
    s = h._secrets_load()
    s["sms_limit"] = "3"
    h._secrets_save(s)
    h._sms_sent[:] = [h.time.time()] * 3
    ok, msg = await h.sms_send(MEIN_NR, "noch eine")
    check(not ok and "Grenze" in msg, f"Grenze: {msg}")
    h._sms_sent.clear()

    # Push per SMS
    s = h._secrets_load()
    s.update(sms_push="alarme", sms_limit="30")
    h._secrets_save(s)
    n = len(gesendet)
    h.push_app("Normale Info", "Jarvis", "info", kind="sonstiges")
    h.push_app("Möglicher Sturz im Wohnzimmer!", "Jarvis WLAN-Sensor", "warn", kind="raum")
    await warte(n + 1)
    await asyncio.sleep(0.3)
    check(len(gesendet) == n + 1 and "Sturz" in gesendet[-1]["Body"], f"Push per SMS nur bei Alarm: {gesendet[n:]}")

    # Ausschalten per Sprache
    r = await h.phase2_intent("Schalte die SMS-Anbindung aus", dev)
    check(not h._sms_conf()["an"], f"„SMS aus“ -> {r and r.get('say')}")

    srv.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
