"""Telefon: mit Jarvis telefonieren und Jarvis ruft an. Attrappe, nachgebaute Twilio-API (Anrufe, Nummer, Serverless-Brücke),
Gespräch über die Brücke und direkt (Signatur), Mailbox, Wiederholen, SMS-Ersatz, Ruhezeit, Arten, geplante Anrufe,
Sprache ohne Fenster, Jarvis-Stimme, und die Brücken-Function selbst in Node (Zertifikat pinnen).

Kein Netz und keine echte Nummer nötig. Aufruf: python tests/telefon_test.py
"""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-tel-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_HUD_PASSWORD="geheimes-passwort-123", JARVIS_TEL_INLINE_WAIT="0.3",
                  JARVIS_TEL_POLL="0.05", JARVIS_TEL_RETRY="0.05", JARVIS_TEL_BUILD_POLL="0.01")

SID = "AC" + "1" * 32
TOKEN = "f" * 32
JARVIS_NR = "+4930000000001"
MEIN_NR = "+4917000000002"
FREMD_NR = "+4916000000003"
anrufe, sms, nummer_upd, sl = [], [], [], {"services": [], "envs": [], "fns": [], "vers": [], "vars": {}, "builds": [], "deps": []}
call_status: dict = {}   # CallSid -> Liste von (status, answered_by, duration), wird nacheinander abgegeben
wav = b"RIFF" + b"\0" * 40


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj, ctype="application/json"):
        b = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _form(self, raw):
        return {k: (v if len(v) > 1 else v[0]) for k, v in parse_qs(raw.decode(), keep_blank_values=True).items()}

    def _handle(self):
        u = urlparse(self.path)
        if u.path == "/synthesize":  # Piper
            self._body()
            return self._send(200, wav, "audio/wav")
        ok = self.headers.get("Authorization") == "Basic " + base64.b64encode(f"{SID}:{TOKEN}".encode()).decode()
        if not ok:
            return self._send(401, {"code": 20003, "message": "Authenticate", "status": 401})
        raw = self._body()
        base = f"/2010-04-01/Accounts/{SID}"
        if u.path == base + ".json":
            return self._send(200, {"sid": SID, "status": "active"})
        if u.path == base + "/IncomingPhoneNumbers.json":
            hit = parse_qs(u.query).get("PhoneNumber", [""])[0] == JARVIS_NR
            return self._send(200, {"incoming_phone_numbers": [{"sid": "PN1", "phone_number": JARVIS_NR,
                                                                 "capabilities": {"voice": True, "sms": True}}] if hit else []})
        if u.path == base + "/IncomingPhoneNumbers/PN1.json":
            nummer_upd.append(self._form(raw))
            return self._send(200, {"sid": "PN1"})
        if u.path == base + "/Calls.json" and self.command == "POST":
            d = self._form(raw)
            d["sid"] = f"CA{len(anrufe):032d}"
            anrufe.append(d)
            return self._send(201, {"sid": d["sid"], "status": "queued"})
        if u.path.startswith(base + "/Calls/"):
            cs = u.path.rsplit("/", 1)[1][:-5]
            q = call_status.get(cs) or [("completed", "human", 30)]
            st = q.pop(0) if len(q) > 1 else q[0]
            return self._send(200, {"sid": cs, "status": st[0], "answered_by": st[1], "duration": str(st[2])})
        if u.path == base + "/Messages.json" and self.command == "POST":
            sms.append(self._form(raw))
            return self._send(201, {"sid": f"SM{len(sms):032d}", "status": "queued"})
        # --- Serverless ---
        p = u.path
        if p == "/v1/Services":
            if self.command == "GET":
                return self._send(200, {"services": sl["services"]})
            d = self._form(raw)
            s = {"sid": f"ZS{len(sl['services']):032d}", "unique_name": d["UniqueName"]}
            sl["services"].append(s)
            return self._send(201, s)
        parts = p.strip("/").split("/")
        if len(parts) >= 4 and parts[:2] == ["v1", "Services"]:
            rest = parts[3:]
            if rest == ["Environments"]:
                if self.command == "GET":
                    return self._send(200, {"environments": sl["envs"]})
                e = {"sid": "ZE" + "0" * 32, "domain_name": "jarvis-telefon-1234-jarvis.twil.io"}
                sl["envs"].append(e)
                return self._send(201, e)
            if rest == ["Functions"]:
                if self.command == "GET":
                    return self._send(200, {"functions": sl["fns"]})
                f = {"sid": f"ZH{len(sl['fns']):032d}", "friendly_name": self._form(raw)["FriendlyName"]}
                sl["fns"].append(f)
                return self._send(201, f)
            if len(rest) == 3 and rest[0] == "Functions" and rest[2] == "Versions":
                ctype = self.headers.get("Content-Type", "")
                bd = ctype.split("boundary=")[1].encode()
                felder = {}
                for teil in raw.split(b"--" + bd):
                    if b"\r\n\r\n" not in teil:
                        continue
                    kopf, inhalt = teil.split(b"\r\n\r\n", 1)
                    name = kopf.decode().split('name="')[1].split('"')[0]
                    felder[name] = inhalt.rstrip(b"\r\n").decode()
                v = {"sid": f"ZN{len(sl['vers']):032d}", **felder}
                sl["vers"].append(v)
                return self._send(201, v)
            if rest[:1] == ["Environments"] and rest[2:] == ["Variables"]:
                if self.command == "GET":
                    return self._send(200, {"variables": [{"sid": f"ZV{k}", "key": k} for k in sl["vars"]]})
                d = self._form(raw)
                sl["vars"][d["Key"]] = d["Value"]
                return self._send(201, {"sid": f"ZV{d['Key']}"})
            if rest[:1] == ["Environments"] and len(rest) == 4 and rest[2] == "Variables":
                sl["vars"][rest[3][2:]] = self._form(raw)["Value"]
                return self._send(200, {})
            if rest == ["Builds"]:
                d = self._form(raw)
                b = {"sid": f"ZB{len(sl['builds']):032d}", "status": "building", **d}
                sl["builds"].append(b)
                return self._send(201, b)
            if rest[:1] == ["Builds"] and rest[2:] == ["Status"]:
                return self._send(200, {"status": "completed"})
            if rest[:1] == ["Environments"] and rest[2:] == ["Deployments"]:
                sl["deps"].append(self._form(raw))
                return self._send(201, {"sid": "ZD1"})
            if rest[:1] == ["Environments"] and len(rest) == 2:
                return self._send(200, sl["envs"][0])
        return self._send(404, {"message": "not found " + p})

    do_GET = do_POST = _handle


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
FAKE = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ.update(JARVIS_TWILIO_API=FAKE, JARVIS_TWILIO_SERVERLESS=FAKE, JARVIS_TWILIO_UPLOAD=FAKE, JARVIS_TTS=FAKE,
                  JARVIS_PUBLIC_HOST="jarvis.example")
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
    if "langsam" in text:
        await asyncio.sleep(1.0)
        return {"text": "Langsame Antwort ist da."}
    if "lang" in text:
        return {"text": "**Ausführlich:** " + "Das ist ein sehr langer Satz über das Wetter. " * 40 + " https://example.com/x"}
    if "licht" in text.lower():
        return {"text": "Soll ich das Licht im Wohnzimmer ausschalten?", "confirm": {"id": 1}}
    return {"text": f"Antwort auf: {text} 😀"}


def says(xml):
    import re
    return " ".join(re.findall(r"<Say[^>]*>(.*?)</Say>", xml, re.S))


def setz(**kw):
    s = h._secrets_load()
    s.update(kw)
    h._secrets_save(s)


async def warte_auf(fn, sek=5.0):
    for _ in range(int(sek * 50)):
        if fn():
            return True
        await asyncio.sleep(0.02)
    return False


async def bruecke(cl, params, key):
    return await cl.post("/j/tel/bruecke", json={"params": params}, headers={"X-Jarvis-Bruecke": key})


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    h._ha_assist_run = fake_run

    async def kurz(text):  # ohne KI: nur abschneiden
        t = h._tel_fit(text)
        return (h._tel_fit(t, h.TEL_SPRECH_MAX), True) if len(t) > h.TEL_SPRECH_MAX else (t, False)
    h._tel_sprechbar = kurz
    pushes = []
    alt_push = h._tel_prev_push_app

    def push_merken(text, title="Jarvis", level="info", url="", kind="sonstiges", quiet=False, actions=None):
        pushes.append((kind, text))
        return alt_push(text, title, level, url, kind, quiet, actions)
    h._tel_prev_push_app = push_merken
    dev = "testgeraet"

    # --- Standard: aus, Attrappe ---
    c = h._tel_conf()
    check(not c["an"] and c["anbieter"] == "attrappe" and c["weg"] == "bruecke", f"Standard: aus, Attrappe, Brücke ({c['an']}, {c['anbieter']})")
    check(c["arten"] == {"alarm", "raum"}, f"Standard-Arten: Alarm + Sturz ({c['arten']})")
    ok, msg = await h.tel_anrufen("x")
    check(not ok and "aus" in msg, f"Anrufen, solange aus: {msg}")
    r = await h.phase2_intent("Ist das Telefon eingerichtet?", dev)
    check(r and "aus" in r.get("say", ""), f"Status per Sprache: {r and r.get('say')}")

    # --- Einrichten per Sprache, Attrappe ---
    setz(sms_erlaubt=MEIN_NR)
    r = await h.phase2_intent("Schalte das Telefon an", dev)
    check(h._tel_conf()["an"], f"„Schalte das Telefon an“ -> {r and r.get('say')}")
    r = await h.phase2_intent("Ruf mich an", dev)
    box = h._kv_get("tel_attrappe", [])
    check(box and box[-1]["an"] == MEIN_NR and "Attrappe" in r.get("say", ""), f"„Ruf mich an“ -> Attrappe: {r.get('say')}")
    r = await h.phase2_intent("Kannst du mich mal anrufen?", dev)
    check(len(h._kv_get("tel_attrappe", [])) == len(box) + 1, f"„Kannst du mich mal anrufen?“ -> {r and r.get('say')}")
    n = len(h._kv_get("tel_attrappe", []))
    r = await h.phase2_intent("Ruf mich nicht an", dev)
    check(len(h._kv_get("tel_attrappe", [])) == n, "„Ruf mich nicht an“ ruft nicht an")
    r = await h.phase2_intent("Ruf mich um 7:30 an und sag mir, dass ich zum Arzt muss", dev)
    g = h._kv_get("tel_geplant", [])
    check(g and g[-1]["text"] == "Denken Sie daran, dass Sie zum Arzt müssen." and "7:30" in r.get("say", ""), f"geplant um 7:30: {r.get('say')} {g[-1:]}")
    r = await h.phase2_intent("Ruf mich in 20 Minuten an und erinnere mich an den Kuchen", dev)
    g = h._kv_get("tel_geplant", [])
    check(len(g) == 2 and any(x["text"] == "Ich soll Sie erinnern an den Kuchen." for x in g)
          and any(abs(x["t"] - (time.time() + 1200)) < 60 for x in g), f"in 20 Minuten: {r.get('say')} {g}")
    r = await h.phase2_intent("Weck mich morgen um 6 per Anruf", dev)
    check(len(h._kv_get("tel_geplant", [])) == 3 and "morgen" in r.get("say", ""), f"Wecken per Anruf: {r.get('say')}")
    r = await h.phase2_intent("Ruf mich bei Kamera-Meldungen an", dev)
    check("kamera" in h._tel_conf()["arten"], f"Regel Kamera an: {r.get('say')}")
    r = await h.phase2_intent("Ruf mich nicht mehr bei Kamera-Meldungen an", dev)
    check("kamera" not in h._tel_conf()["arten"], f"Regel Kamera aus: {r.get('say')}")
    r = await h.phase2_intent("Ruf mich an, wenn eine Mail kommt", dev)
    check("mail" in h._tel_conf()["arten"] and len(h._kv_get("tel_attrappe", [])) == n, f"„Ruf mich an, wenn …“ = Regel: {r.get('say')}")
    setz(tel_k_mail=False)
    r = await h.phase2_intent("Ruf mich nachts nicht an", dev)
    c = h._tel_conf()
    check(c["ruhe"] == "server" and c["ruhe_alarm"], f"nachts nicht (Alarme schon): {r.get('say')}")

    # --- Geplanter Anruf wird fällig ---
    setz(tel_k_erinnerung=False)
    g = h._kv_get("tel_geplant", [])
    g[0]["t"] = time.time() - 5
    h._kv_set("tel_geplant", g)
    n = len(h._kv_get("tel_attrappe", []))
    await h._tel_tick()
    box = h._kv_get("tel_attrappe", [])
    check(len(box) == n + 1 and len(h._kv_get("tel_geplant", [])) == 2, f"fälliger Anruf: {box[-1:]}")
    r = await h.phase2_intent("Welche geplanten Anrufe gibt es?", dev)
    check(r and "Attrappe" in r.get("say", ""), f"Status per Sprache: {r and r.get('say')}")
    r = await h.tool_run("tel_geplant", {"aktion": "loeschen"}, {"dev": dev, "origin": "test"})
    check(not h._kv_get("tel_geplant", []), f"geplante gelöscht: {r}")

    # --- Simulation: ganzes Gespräch als Text ---
    r = await h.phase2_intent("Simuliere einen Anruf: Wie wird das Wetter?", dev)
    check(r and "Antwort auf: Wie wird das Wetter?" in r.get("say", "") and "😀" not in r.get("say", ""), f"Simulation per Sprache: {r.get('say')}")
    check(fragen and fragen[-1][1] == "telefon", f"Antwort lief als Gerät „telefon“: {fragen[-1:]}")
    r = await h.tel_simulieren("Erklär es lang")
    check(r["ok"] and "ganze Antwort" in r["antwort"] and "https://" not in r["antwort"] and pushes and pushes[-1][0] == "antwort",
          f"lange Antwort gekürzt + in die App: {len(r['antwort'])} Zeichen")
    r = await h.tel_simulieren("Licht aus")
    check("Ja oder Nein" in r["antwort"], f"Rückfrage: {r['antwort']}")
    r = await h.tel_simulieren("Das dauert langsam")
    check(r["antwort"].endswith("Langsame Antwort ist da.") or "Langsame Antwort" in r["antwort"], f"langsame Antwort über Warteschleife: {r['antwort']}")

    # --- Meldungen -> Anruf (Arten, Ruhezeit, Abstand) ---
    n = len(h._kv_get("tel_attrappe", []))
    h.push_app("Neue Mail von Bob", "Jarvis Mail", "info", kind="mail")
    await asyncio.sleep(0.2)
    check(len(h._kv_get("tel_attrappe", [])) == n, "Mail-Meldung: kein Anruf (Art aus)")
    h.push_app("Möglicher Sturz im Wohnzimmer!", "Jarvis WLAN-Sensor", "warn", kind="raum")
    await asyncio.sleep(0.2)
    box = h._kv_get("tel_attrappe", [])
    check(len(box) == n + 1 and "Sturz" in box[-1]["text"] and box[-1]["text"].startswith("WLAN-Sensor:"), f"Sturz -> Anruf: {box[-1:]}")
    # Ruhezeit um "jetzt" herum (vorher fest 00:00-23:59: um 23:59 Ortszeit keine Ruhezeit -> Test rot)
    _jetzt = h._dt.datetime.now(h._tz())
    _hm = lambda d: d.strftime("%H:%M")
    setz(tel_ruhe="eigene", tel_ruhe_von=_hm(_jetzt - h._dt.timedelta(hours=2)), tel_ruhe_bis=_hm(_jetzt + h._dt.timedelta(hours=2)),
         tel_k_kamera=True, tel_abstand="0")
    h.push_app("Bewegung an der Haustür", "Jarvis Kamera", "info", kind="kamera")
    await asyncio.sleep(0.2)
    check(len(h._kv_get("tel_attrappe", [])) == n + 1, "Ruhezeit: Kamera ruft nicht an")
    h.push_app("Rauchmelder!", "Jarvis", "alarm", kind="alarm")
    await asyncio.sleep(0.2)
    check(len(h._kv_get("tel_attrappe", [])) == n + 2, "Ruhezeit: Alarm ruft trotzdem an")
    setz(tel_ruhe="aus", tel_abstand="10")
    h._tel_state["last_auto"] = time.time()
    h.push_app("Noch eine Bewegung", "Jarvis Kamera", "info", kind="kamera")
    await asyncio.sleep(0.2)
    check(len(h._kv_get("tel_attrappe", [])) == n + 2, "Abstand 10 Min: nicht gleich nochmal")
    setz(tel_limit="1")
    ok, msg = await h.tel_anrufen("x")
    check(not ok and "Grenze" in msg, f"Tagesgrenze: {msg}")
    setz(tel_limit="50", tel_k_kamera=False)
    facts = h._q("SELECT text FROM facts WHERE ref='tel:anbindung'")
    check(facts and "per Telefon erreichbar" in facts[0]["text"], "Telefon steht im Gehirn")

    # --- Twilio: Brücke einrichten ---
    setz(tel_anbieter="twilio", sms_sid=SID, sms_token=TOKEN, sms_nummer=JARVIS_NR)
    check(h._tel_veraltet if hasattr(h, "_tel_veraltet") else h._tel_bruecke_veraltet(h._tel_conf()), "Brücke fehlt anfangs")
    r = await h.tel_bruecke_einrichten()
    check(r["ok"] and "twil.io" in r["msg"], f"Brücke eingerichtet: {r['msg']}")
    pfade = {v.get("Path"): v for v in sl["vers"]}
    check(pfade.get("/tel", {}).get("Visibility") == "protected" and "X-Jarvis-Bruecke" in pfade["/tel"].get("Content", ""),
          "Function /tel hochgeladen (protected)")
    check(pfade.get("/ton", {}).get("Visibility") == "public", "Function /ton hochgeladen (public)")
    key = h._secrets_load().get("tel_key", "")
    check(len(key) > 30 and sl["vars"].get("JARVIS_KEY") == key and sl["vars"].get("JARVIS_URL", "").startswith("https://jarvis.example"),
          f"Variablen gesetzt: {sorted(sl['vars'])} {sl['vars'].get('JARVIS_URL')}")
    b = sl["builds"][-1]
    check(b.get("Runtime") == "node22" and isinstance(b.get("FunctionVersions"), list) and len(b["FunctionVersions"]) == 2
          and "runtime-handler" in b.get("Dependencies", ""), f"Build: {b}")
    check(sl["deps"] and nummer_upd and nummer_upd[-1]["VoiceUrl"] == "https://jarvis-telefon-1234-jarvis.twil.io/tel",
          f"Nummer zeigt auf Brücke: {nummer_upd[-1:]}")
    r = await h.tel_bruecke_einrichten()
    check(r["ok"] and len(sl["services"]) == 1 and len(sl["fns"]) == 2, "zweites Einrichten: nichts doppelt")
    check(not h._tel_bruecke_veraltet(h._tel_conf()), "Brücke aktuell")
    setz(tel_url="https://anders.example:9999")
    check(h._tel_bruecke_veraltet(h._tel_conf()), "andere Adresse -> Brücke veraltet (Selbstheilung)")
    setz(tel_url="")
    await h.tel_bruecke_einrichten()

    # --- Gespräch über die Brücke ---
    tr = httpx.ASGITransport(app=h.app, client=("203.0.113.9", 0))
    async with httpx.AsyncClient(transport=tr, base_url="http://jarvis.intern") as cl:
        p = {"AccountSid": SID, "CallSid": "CAein1", "From": MEIN_NR, "To": JARVIS_NR, "Direction": "inbound"}
        r = await bruecke(cl, p, "falsch")
        check(r.status_code == 403, f"falscher Brücken-Schlüssel -> 403 ({r.status_code})")
        r = await bruecke(cl, {**p, "AccountSid": "AC" + "2" * 32}, key)
        check(r.status_code == 200 and "<Hangup/>" in r.text, "fremdes Twilio-Konto -> auflegen")
        r = await bruecke(cl, {**p, "CallSid": "CAfremd", "From": FREMD_NR}, key)
        check("<Reject" in r.text, f"fremde Nummer abgewiesen: {r.text[:120]}")
        r = await bruecke(cl, p, key)
        check(r.status_code == 200 and "<Gather" in r.text and "Jarvis hier" in says(r.text) and 'language="de-DE"' in r.text
              and "jarvis-telefon-1234-jarvis.twil.io/tel" in r.text, f"Anruf angenommen: {says(r.text)}")
        r = await bruecke(cl, {**p, "SpeechResult": "Wie spät ist es?"}, key)
        check("Antwort auf: Wie spät ist es?" in says(r.text) and "<Gather" in r.text, f"Antwort im Gespräch: {says(r.text)}")
        r = await bruecke(cl, {**p, "SpeechResult": "Das dauert langsam"}, key)
        check("<Redirect" in r.text and "s=warte" in r.text and "Einen Moment" in says(r.text), "langsam: Warteschleife")
        for _ in range(20):
            r = await bruecke(cl, {**p, "s": "warte"}, key)
            if "<Redirect" not in r.text:
                break
        check("Langsame Antwort ist da." in says(r.text), f"Antwort nach Warten: {says(r.text)}")
        r = await bruecke(cl, {**p, "Digits": "1"}, key)
        check("Langsame Antwort ist da." in says(r.text), "Taste 1 wiederholt")
        r = await bruecke(cl, {**p, "SpeechResult": ""}, key)
        check("noch da" in says(r.text), "Stille: nachfragen")
        r = await bruecke(cl, {**p, "SpeechResult": "Danke, tschüss"}, key)
        check("<Hangup/>" in r.text and "Wiederhören" in says(r.text), f"„tschüss“ legt auf: {says(r.text)}")
        r = await cl.get("/j/tel")
        check(r.status_code == 401, f"/j/tel braucht Passwort ({r.status_code})")

        # --- Jarvis ruft an (Twilio, Brücke): erst nicht abgenommen, dann Gespräch ---
        n = len(anrufe)
        call_status[f"CA{n:032d}"] = [("ringing", "", 0), ("no-answer", "", 0)]
        call_status[f"CA{n + 1:032d}"] = [("in-progress", "human", 0), ("completed", "human", 40)]
        ok, msg = await h.tel_anrufen("Die Waschmaschine ist fertig.", "sonstiges", "manuell")
        check(ok and anrufe[n]["To"] == MEIN_NR and anrufe[n]["From"] == JARVIS_NR and "jid=" in anrufe[n]["Url"]
              and anrufe[n]["MachineDetection"] == "Enable", f"Anruf gestartet: {msg}")
        jid = parse_qs(urlparse(anrufe[n]["Url"]).query)["jid"][0]
        check(await warte_auf(lambda: len(anrufe) == n + 2), "nicht abgenommen -> zweiter Versuch")
        r = await bruecke(cl, {"AccountSid": SID, "CallSid": anrufe[n + 1]["sid"], "From": JARVIS_NR, "To": MEIN_NR,
                               "Direction": "outbound-api", "AnsweredBy": "human", "jid": jid}, key)
        check("Waschmaschine" in says(r.text) and "<Gather" in r.text, f"abgenommen: {says(r.text)}")
        r = await bruecke(cl, {"AccountSid": SID, "CallSid": anrufe[n + 1]["sid"], "SpeechResult": "Welches Programm lief?"}, key)
        check(fragen[-1][2] >= 2 and "Antwort auf" in says(r.text), f"Rückfrage im Anruf mit Vorgeschichte: {fragen[-1]}")
        check(await warte_auf(lambda: (h._tel_job(jid) or {}).get("status") == "erreicht"), f"Anruf erreicht: {h._tel_job(jid)}")

        # --- Mailbox und nie erreicht -> SMS-Ersatz ---
        setz(sms_use=True, sms_anbieter="twilio", tel_wiederholen="1")
        n, ns = len(anrufe), len(sms)
        call_status[f"CA{n:032d}"] = [("completed", "machine_start", 12)]
        call_status[f"CA{n + 1:032d}"] = [("busy", "", 0)]
        ok, msg = await h.tel_anrufen("Der Server ist ausgefallen.", "system", "manuell")
        jid = parse_qs(urlparse(anrufe[n]["Url"]).query)["jid"][0]
        r = await bruecke(cl, {"AccountSid": SID, "CallSid": anrufe[n]["sid"], "AnsweredBy": "machine_start", "jid": jid}, key)
        check("<Hangup/>" in r.text and "Server ist ausgefallen" in says(r.text), f"Mailbox: kurze Nachricht: {says(r.text)}")
        check(await warte_auf(lambda: len(sms) > ns), "nie erreicht -> SMS")
        check(len(anrufe) == n + 2 and sms and "versucht, Sie anzurufen" in sms[-1]["Body"] and "ausgefallen" in sms[-1]["Body"],
              f"SMS-Ersatz: {sms[-1:]}")
        # Push kommt nach der SMS (gleicher Ablauf, kurz danach) – darauf warten statt sofort prüfen (Windows-CI war zu schnell)
        check(await warte_auf(lambda: any(k == "system" and "versucht" in t for k, t in pushes)), "und Push")

        # --- Weg „nur Ansage“: TwiML direkt im Anruf, kein Webhook ---
        setz(tel_weg="nur_ansage")
        n = len(anrufe)
        call_status[f"CA{n:032d}"] = [("completed", "human", 20)]
        ok, msg = await h.tel_anrufen("Paket ist da.", "sonstiges", "manuell")
        check(ok and "Twiml" in anrufe[n] and "Url" not in anrufe[n] and "Paket ist da." in anrufe[n]["Twiml"], "nur Ansage: Twiml im Anruf")
        r = await bruecke(cl, p, key)
        check(r.status_code == 404, "nur Ansage: Brücke aus")

        # --- Weg „direkt“ mit Signatur und Jarvis' eigener Stimme ---
        setz(tel_weg="direkt", tel_url="https://jarvis.example:8765", tel_stimme="jarvis")
        url = "https://jarvis.example:8765/j/tel/eingang"
        pd = {"AccountSid": SID, "CallSid": "CAdirekt1", "From": MEIN_NR, "To": JARVIS_NR, "Direction": "inbound"}
        sig = base64.b64encode(hmac.new(TOKEN.encode(), (url + "".join(k + pd[k] for k in sorted(pd))).encode(), hashlib.sha1).digest()).decode()
        hdr = {"Content-Type": "application/x-www-form-urlencoded", "Host": "jarvis.example:8765", "X-Forwarded-Proto": "https"}
        r = await cl.post("/j/tel/eingang", content=urlencode(pd), headers={**hdr, "X-Twilio-Signature": "falsch"})
        check(r.status_code == 403, f"direkt: falsche Signatur -> 403 ({r.status_code})")
        r = await cl.post("/j/tel/eingang", content=urlencode(pd), headers={**hdr, "X-Twilio-Signature": sig})
        check(r.status_code == 200 and "<Play>" in r.text and "/j/tel/ton/" in r.text, f"direkt + Jarvis-Stimme: {r.text[:200]}")
        ton = r.text.split("<Play>")[1].split("</Play>")[0].split("/j/tel/ton/")[1]
        r = await cl.get(f"/j/tel/ton/{ton}")
        check(r.status_code == 200 and r.content == wav, f"Stimme ohne Passwort abrufbar ({r.status_code})")
        r = await cl.get("/j/tel/ton/gibtsnicht")
        check(r.status_code == 401, "unbekanntes Ton-Token: Anmeldung nötig")

    paket = next(j for j in h._tel_jobs() if j["text"] == "Paket ist da.")
    check(await warte_auf(lambda: (h._tel_job(paket["jid"]) or {}).get("status") == "erreicht"),
          f"Ansage-Anruf gilt als erreicht, auch wenn der Weg danach wechselt: {h._tel_job(paket['jid'])}")

    # --- Test-Knopf (Brücke + Testanruf) ---
    setz(tel_weg="bruecke", tel_url="", tel_stimme="Polly.Daniel-Neural")
    n = len(anrufe)
    r = await h.tel_test()
    neu = [h._tel_job(parse_qs(urlparse(a["Url"]).query)["jid"][0]) for a in anrufe[n:] if "Url" in a]
    check(r["ok"] and any(j and "Testanruf" in j["text"] for j in neu), f"Test: {r['msg']} ({len(anrufe) - n} neue Anrufe)")
    setz(sms_token="x" * 32)
    r = await h.tel_test()
    check(not r["ok"] and "Anmeldung" in r["msg"], f"falsches Token: {r['msg']}")
    setz(sms_token=TOKEN)

    # --- Ausschalten per Sprache ---
    r = await h.phase2_intent("Schalte das Telefon aus", dev)
    check(not h._tel_conf()["an"], f"„Telefon aus“ -> {r and r.get('say')}")

    # --- Die Brücken-Function selbst (Node): leitet weiter und pinnt das Zertifikat ---
    node = shutil.which("node")
    openssl = shutil.which("openssl")
    if not node or not openssl:
        print("(Node oder OpenSSL fehlt: Function-Test übersprungen)")
    else:
        d = tmp / "fn"
        d.mkdir()
        subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost", "-days", "1",
                        "-keyout", str(d / "k.pem"), "-out", str(d / "c.pem")], check=True, capture_output=True)
        fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert((d / "c.pem").read_text())).hexdigest()
        got = []

        class Echo(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                got.append((self.path, self.headers.get("X-Jarvis-Bruecke"), json.loads(self.rfile.read(n))))
                b = b'<?xml version="1.0"?><Response><Say>weitergereicht</Say></Response>'
                self.send_response(200)
                self.send_header("Content-Type", "text/xml")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(wav)))
                self.end_headers()
                self.wfile.write(wav)

        es = ThreadingHTTPServer(("127.0.0.1", 0), Echo)
        cx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cx.load_cert_chain(d / "c.pem", d / "k.pem")
        es.socket = cx.wrap_socket(es.socket, server_side=True)
        threading.Thread(target=es.serve_forever, daemon=True).start()
        (d / "tel.js").write_text(h.TEL_FN_TEL, encoding="utf-8")
        (d / "ton.js").write_text(h.TEL_FN_TON, encoding="utf-8")
        harness = r"""
const [,, file, url, fp, ev] = process.argv;
class VoiceResponse { constructor() { this.x = []; } say(o, t) { this.x.push(t); } toString() { return '<Response><Say>' + this.x.join('') + '</Say></Response>'; } }
class Resp { constructor() { this.h = {}; this.b = ''; this.c = 200; } appendHeader(k, v) { this.h[k] = v; } setBody(b) { this.b = b; } setStatusCode(c) { this.c = c; } }
global.Twilio = { twiml: { VoiceResponse }, Response: Resp };
require(file).handler({ JARVIS_URL: url, JARVIS_FP: fp, JARVIS_KEY: 'k123', VOICE: 'Polly.Daniel-Neural' }, JSON.parse(ev), (e, r) => {
  const out = r instanceof Resp ? { c: r.c, h: r.h, b: Buffer.isBuffer(r.b) ? 'BUF' + r.b.length : String(r.b) } : { b: String(r) };
  console.log(JSON.stringify(out)); process.exit(0);
});
"""
        (d / "h.js").write_text(harness, encoding="utf-8")
        eurl = f"https://127.0.0.1:{es.server_address[1]}"
        ev = json.dumps({"CallSid": "CA1", "SpeechResult": "Hallo", "request": {"headers": {"x": "y"}}})

        def run(file, f, e=ev):
            o = subprocess.run([node, str(d / "h.js"), str(d / file), eurl, f, e], capture_output=True, text=True, timeout=30)
            try:
                return json.loads(o.stdout.strip().splitlines()[-1])
            except Exception:  # noqa: BLE001
                return {"b": o.stdout + o.stderr}
        o = run("tel.js", fp)
        check("weitergereicht" in o.get("b", "") and got and got[-1][0] == "/j/tel/bruecke" and got[-1][1] == "k123"
              and got[-1][2]["params"] == {"CallSid": "CA1", "SpeechResult": "Hallo"}, f"Function reicht weiter (Fingerabdruck passt): {o} {got[-1:]}")
        n = len(got)
        o = run("tel.js", "ab" * 32)
        check("nicht erreichbar" in o.get("b", "") and len(got) == n, f"falscher Fingerabdruck: nichts gesendet, Ansage: {o}")
        o = run("tel.js", "")
        check("nicht erreichbar" in o.get("b", ""), "ohne Fingerabdruck: selbstsigniert abgelehnt")
        o = run("ton.js", fp, json.dumps({"t": "abc_DEF-1"}))
        check(o.get("b") == f"BUF{len(wav)}" and o.get("h", {}).get("Content-Type") == "audio/wav", f"/ton liefert Audio: {o}")
        es.shutdown()

    srv.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
