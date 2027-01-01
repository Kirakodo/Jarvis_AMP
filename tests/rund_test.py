"""Rundes AMOLED-Display (Waveshare ESP32-S3, 1,75 Zoll) als Jarvis-Gerät: kompletter Ablauf ohne echtes Display.

1. Am PC: Display am USB finden, Chip prüfen (falsches Gerät -> nichts geschrieben), sichern, Firmware laden (Prüfsumme),
   aufspielen, WLAN/Server/Schlüssel eintragen, Verbindung prüfen, Fehlertexte, zurück auf Original/Sicherung.
   esptool und der serielle Anschluss sind kleine Nachbauten mit gemeinsamem Zustand (der Flash ist eine Datei).
2. Am Server: eigener Schlüssel je Display (ohne: 401), Takt mit Seiten und Aufträgen, Bilder, Tippen, Sprachrunde, Ton, Update, Entfernen.
3. Aussehen (geraet=rund), Vorschau, Werkzeuge per Sprache, Werkzeug-Bereich, und: Firmware und Server passen zusammen.
Kein Netz nötig. Aufruf: python tests/rund_test.py
"""
import asyncio
import faulthandler
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import types
import zlib
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="rund-test-"))
hud = tmp / "hud"
shutil.copytree(ROOT / "server" / "hud", hud, ignore=shutil.ignore_patterns("data"))
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update(HF_HUB_OFFLINE="1", CI="1", JARVIS_HUD_PASSWORD="geheim-test", JARVIS_RUND_DIR=str(tmp / "rund"), JARVIS_RUND_WARTE="3")
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402

h._db_init()
h._p3_init()
MAC = "3c842711aabb"
ZUST = tmp / "chip.json"
FLASH = tmp / "flash.bin"


def chip(**kw):
    d = json.loads(ZUST.read_text()) if ZUST.exists() else {}
    if kw:
        d.update(kw)
        ZUST.write_text(json.dumps(d))
    return d


chip(psram=8, flash="16MB", chip="ESP32-S3 (QFN56) (revision v0.2)", wlan_ok=True, server_ok=True, jarvis=False, geschrieben=0)
FLASH.write_bytes(b"\x11" * 0x1000000)

# ---- Nachbauten: esptool (eigener Prozess) und serieller Anschluss ----
(tmp / "esptool_nachbau.py").write_text(f'''
import json, sys
from pathlib import Path
Z, F = Path({str(ZUST)!r}), Path({str(FLASH)!r})
z, a = json.loads(Z.read_text()), sys.argv[1:]
print("esptool.py v4.8")
if "flash_id" in a:
    print("Chip is " + z["chip"]); print(f"Features: WiFi, BLE" + (f", Embedded PSRAM {{z['psram']}}MB (AP_3v3)" if z["psram"] else ""))
    print("MAC: 3c:84:27:11:aa:bb"); print("Detected flash size: " + z["flash"])
elif "read_flash" in a:
    for p in range(0, 101, 5): print(f"{{p * 167772}} ({{p}} %)", end="\\b" * 12)
    Path(a[-1]).write_bytes(F.read_bytes())
elif "write_flash" in a:
    i = a.index("--flash_size") + 2
    b = bytearray(F.read_bytes())
    for ad, d in zip(a[i::2], a[i + 1::2]):
        t = Path(d).read_bytes(); b[int(ad, 16):int(ad, 16) + len(t)] = t
        for p in range(0, 101, 10): print(f"Writing at 0x{{p:08x}}... ({{p}} %)")
    F.write_bytes(bytes(b)); z["jarvis"] = b"JARVISRUND" in bytes(b[0x10000:0x10100]); z["geschrieben"] += 1; z["adressen"] = a[i::2]
    Z.write_text(json.dumps(z))
''', encoding="utf-8")


class Seriell:
    def __init__(self, port, baud, **kw):
        self.aus = b"boot...\n"

    def write(self, b):
        z = chip()
        if not z["jarvis"]:
            return
        d = json.loads(b.decode("utf-8").split("JARVIS ", 1)[1])
        if d["was"] == "setzen":
            chip(gesetzt=d)
        s = z.get("gesetzt") or {}
        an = bool(s) and z["wlan_ok"]
        self.aus += ("\nJARVIS " + json.dumps({"zu": d["was"], "geraet": "jarvis-rund", "version": '"2.0.1"', "id": MAC, "name": s.get("name", ""), "ssid": s.get("ssid", ""), "wlan": an,
                     "wlan_status": 3 if an else 4, **({} if an or not z.get("grund") else {"wlan_grund": z["grund"]}), "ip": "192.168.1.77" if an else "", "server": an and z["server_ok"], "abgemeldet": False, "flash_mb": 16, "psram_mb": 8,
                     "teile": {"touch": True, "lautsprecher": True, "mikrofon": True, "wachwort": True}, "netze": z.get("netze", [])}) + "\r\n").encode()

    def read(self, n):
        a, self.aus = self.aus[:n], self.aus[n:]
        if not a:
            time.sleep(0.01)
        return a

    def close(self):
        pass


APP = b"\xe9" + b"JARVISRUND-APP" * 200
KOMPLETT = bytearray(b"\xff" * 0x12000)
KOMPLETT[0] = 0xE9
KOMPLETT[0x10000:0x1000A] = b"JARVISRUND"
KOMPLETT = bytes(KOMPLETT)
sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
REL = {"version": "2.0.2", "app": {"datei": "jarvis-rund.bin", "sha256": sha(APP), "laenge": len(APP)},
       "komplett": {"datei": "jarvis-rund.factory.bin", "sha256": sha(KOMPLETT), "laenge": len(KOMPLETT)}}
ORIGINAL = b"\xe9ORIGINAL" + b"\x22" * 5000
h.RUND_ORIGINAL = (h.RUND_ORIGINAL[0], sha(ORIGINAL))
netz = {"kaputt": False, "geholt": []}


class Antwort:
    def __init__(self, b):
        self.b = b

    def read(self, n=-1):
        return self.b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def urlopen(req, **kw):
    u = req.full_url
    netz["geholt"].append(u)
    b = json.dumps(REL).encode() if u.endswith("rund.json") else APP if u.endswith("jarvis-rund.bin") else KOMPLETT if u.endswith("factory.bin") else ORIGINAL
    return Antwort(b[:-1] + b"X" if netz["kaputt"] and not u.endswith(".json") else b)


h._urlreq = types.SimpleNamespace(Request=h._urlreq.Request, urlopen=urlopen)
_pip = h._esp_pip
h._esp_pip = lambda mod, pkg: types.SimpleNamespace(Serial=Seriell) if mod == "serial" else _pip(mod, pkg)
h._esp_esptool_cmd = lambda port="": [sys.executable, str(tmp / "esptool_nachbau.py")]
PORTS = [{"port": "COM7", "vid": "303A", "pid": "1001", "seriennr": "3C:84:27:11:AA:BB"}, {"port": "COM3", "vid": "1A86", "pid": "55D4", "seriennr": ""}]
h._esp_usb_ports = lambda: PORTS
h._rv_wlan_pc = lambda: {"ssid": "WLAN-vom-PC", "passwort": "pcpw", "kanal": 6}
_sleep = time.sleep
_frage, _hallo = h._rund_frage, h._rund_hallo   # der Nachbau antwortet sofort: kurze Wartezeiten reichen
h._rund_frage = lambda port, was, warten=5.0, **k: _frage(port, was, min(warten, 0.3), **k)
h._rund_hallo = lambda mac, port, warten=60: _hallo(mac, port, min(warten, 2))


def auftrag(action, **a):
    r = h._pc_do(action, a)
    if r.get("fehler"):
        return r
    for _ in range(1200):
        j = h._pc_do("rund_job", {})
        if j["fertig"]:
            return j
        _sleep(0.05)
    return {"fehler": "hängt"}


print("== 1. PC")
r = h._pc_do("rund_check", {})
check([d["port"] for d in r["displays"]] == ["COM7"] and r["displays"][0]["mac"] == MAC and not r["displays"][0]["jarvis"] and r["zustand"] == "da", "Display am USB gefunden, andere Anschlüsse nicht")
check(not (tmp / "rund").exists(), "Nachsehen legt keinen Ordner an")
r = h._pc_do("rund_flash", {"port": "COM7"})
check("ja=true" in r.get("fehler", ""), "Ohne ausdrückliches Ja wird nicht geflasht")
chip(psram=2)
j = auftrag("rund_flash", port="COM7", ja=True)
check(j["ok"] is False and "anderes Gerät" in j["meldung"] and chip()["geschrieben"] == 0, "ESP32-S3 mit 2 MB PSRAM (z. B. ThinkKira SX): abgelehnt, nichts geschrieben")
chip(psram=8)
j = auftrag("rund_flash", port="COM7", ja=True, mac="aabbccddeeff")
check(j["ok"] is False and "anderes Gerät als vorhin" in j["meldung"] and chip()["geschrieben"] == 0, "Anderes Gerät als bestätigt: nichts geschrieben")
netz["kaputt"] = True
j = auftrag("rund_flash", port="COM7", ja=True, mac=MAC)
check(j["ok"] is False and "beschädigt" in j["meldung"] and chip()["geschrieben"] == 0, "Falsche Prüfsumme: nichts geschrieben")
netz["kaputt"] = False
basis = dict(port="COM7", ja=True, mac=MAC, url="https://jarvis.test:8443/", fp="ab" * 32, token="tok-1", name="Schreibtisch")
j = auftrag("rund_flash", sicherung=True, **basis)
g = chip().get("gesetzt") or {}
check(j["ok"] is True and "Schreibtisch" in j["meldung"] and "192.168.1.77" in j["meldung"], "Sichern, Flashen, Einrichten läuft durch: " + str(j.get("meldung")))
check(g.get("ssid") == "WLAN-vom-PC" and g.get("pw") == "pcpw" and g.get("url") == "https://jarvis.test:8443" and g.get("token") == "tok-1" and g.get("fp") == "ab" * 32,
      "WLAN vom PC, Server, Schlüssel und Fingerabdruck eingetragen")
check(chip()["adressen"] == ["0x0"], "Erstes Mal: ganzes Abbild ab 0x0")
check("pcpw" not in j["log"] and "tok-1" not in j["log"], "Passwort und Schlüssel stehen nicht im Protokoll")
sich = h._rund_sicherungen()
check(len(sich) == 1 and MAC in sich[0]["name"] and not list((tmp / "rund").glob("*.tmp")), "Eine Sicherung, keine Reste")
r = h._pc_do("rund_check", {})
check(r["displays"][0]["jarvis"] and r["displays"][0]["wlan"] and r["zustand"] == "jarvis", "Danach als Jarvis-Display erkannt")
j = auftrag("rund_flash", sicherung=True, **basis)
check(j["ok"] and chip()["adressen"] == ["0x0", "0xe000"] and len(h._rund_sicherungen()) == 1, "Nochmal flashen: Einstellungen im Gerät bleiben, keine zweite Sicherung")
chip(wlan_ok=False)
j = auftrag("rund_einrichten", **{**basis, "ssid": "Falsch", "passwort": "x"})
check(j["ok"] is False and "Passwort falsch" in j["meldung"] and "2,4 GHz" not in j["meldung"], "Falsches WLAN-Passwort: klare Meldung")
chip(grund=15, netze=[{"ssid": "Falsch", "rssi": -50}])
j = auftrag("rund_einrichten", **{**basis, "ssid": "Falsch", "passwort": "x"})
check("Passwort falsch" in j["meldung"], "Grund 15 vom Chip: Passwort")
r = h._pc_do("rund_check", {})["displays"][0]
check("Passwort falsch" in r.get("wlan_warum", ""), "Karte am USB-Kabel nennt den Grund")
chip(grund=201, netze=[{"ssid": "Zuhause", "rssi": -50}])
j = auftrag("rund_einrichten", **{**basis, "ssid": "Nur5GHz", "passwort": "x"})
check("nicht" in j["meldung"] and "2,4 GHz" in j["meldung"] and "„Zuhause“" in j["meldung"], "WLAN nicht zu sehen: nennt die sichtbaren Netze")
j = auftrag("rund_einrichten", **{**basis, "ssid": "zuhause", "passwort": "x"})
check("heißt „Zuhause“" in j["meldung"], "Falsch geschrieben: nennt den richtigen Namen")
chip(wlan_ok=True, server_ok=False)
j = auftrag("rund_einrichten", **basis)
check(j["ok"] is False and "https://jarvis.test:8443" in j["meldung"] and "Port prüfen" in j["meldung"], "Server nicht erreichbar: klare Meldung")
chip(server_ok=True)
check(h._pc_do("rund_wlan_suche", {"port": "COM7"}).get("netze"), "WLAN-Suche über das Display")
j = auftrag("rund_zurueck", port="COM7", ja=True, mac=MAC, sicherung=sich[0]["name"])
check(j["ok"] and FLASH.read_bytes() == b"\x11" * 0x1000000, "Sicherung zurückgespielt, Byte für Byte gleich")
j = auftrag("rund_einrichten", **basis)
check(j["ok"] is False and "Jarvis aufspielen" in j["meldung"], "Nur einrichten ohne Jarvis-Firmware: sagt, was zu tun ist")
j = auftrag("rund_zurueck", port="COM7", ja=True, mac=MAC, sicherung="sicherung-000000000000-1.bin.gz")
check(j["ok"] is False, "Fehlende Sicherung: Abbruch")
j = auftrag("rund_zurueck", port="COM7", ja=True, mac=MAC)
check(j["ok"] and FLASH.read_bytes().startswith(ORIGINAL), "Original vom Hersteller aufgespielt")

print("== 2. Server")
from fastapi.testclient import TestClient  # noqa: E402

gesagt, fragen = [], []


async def stimme(text):
    gesagt.append(text)
    return b"\x01\x00" * 800


async def assist(text, hist, dev="", ua="", wer=""):
    fragen.append((text, dev, len(hist)))
    return {"text": "**Es** ist sonnig 🌞", "say": "", "confirm": None}


async def wetter(loc=None):
    return {"temp": 3, "feel": -1, "desc": "Regen", "icon": "🌦", "max": 5, "min": -2, "rain": 70, "wind": 18, "hum": 88, "place": "Test"}


async def termine(tage=7):
    t = h._dt.datetime.now(h._tz()) + h._dt.timedelta(hours=2)
    return [{"title": "Zahnarzt", "start": t.isoformat(), "end": (t + h._dt.timedelta(hours=1)).isoformat()}], []


geschaltet = []


async def ha_req(m, p, body=None, timeout=15.0):
    geschaltet.append((p, body))
    return {}


async def ha_states(force=False):
    return []


h._rund_stimme, h._ha_assist_run, h._widget_weather, h.calendar_events, h.ha_req, h.ha_states = stimme, assist, wetter, termine, ha_req, ha_states
h._ha_state_of = lambda eid: {"entity_id": eid, "state": "on", "attributes": {"friendly_name": "Licht"}}
h._stt_run = lambda raw, hot="Jarvis": {"text": "Wie wird das Wetter?" if len(raw) > 1000 else ""}
events = []
_emit = h.emit
h.emit = lambda t, d: (events.append((t, d)), _emit(t, d))[1]
fakten = []
_fact = h.fact_add
h.fact_add = lambda *a, **k: (fakten.append(a[0]), _fact(*a, **k))[1]


async def pc_only(dev, action, args, timeout, target=""):
    r = await asyncio.to_thread(h._pc_do, action, args)
    if r.get("fehler"):
        raise ValueError(r["fehler"])
    return r


h._esp_pc_only = pc_only
h._r1_targets = lambda dev: [("pc-1", "Büro-PC")]
AUTH = ("jarvis", "geheim-test")


def takt_bis(c, kopf, ok, pfad="/j/rund/takt?n=0&a=0"):
    """Neu gemalt wird im Hintergrund: Takt holen, bis die Änderung da ist (wie das Gerät)."""
    for _ in range(60):
        t = c.get(pfad, headers=kopf).json()
        if ok(t):
            break
        _sleep(0.1)
    return t


async def _warte(co):
    return await co


def ereignisse_abwarten(c):
    """Der Server antwortet aufs Tippen sofort und erledigt es nebenbei. Die Tests sehen erst hin, wenn alles fertig ist."""
    post = c.post

    def neu(url, *a, **k):
        r = post(url, *a, **k)
        if url == "/j/rund/ereignis" and r.status_code == 200:
            async def ruhig():
                for g in h._rund().GERAETE.values():
                    while l := [t for t in (*g.reihe.values(), g.malt) if t and not t.done()]:
                        await asyncio.wait(l)
            faulthandler.dump_traceback_later(3)  # dauert es so lange, zeigt das Protokoll, woran es hängt
            try:
                c.portal.call(ruhig)
            finally:
                faulthandler.cancel_dump_traceback_later()
        return r
    c.post = neu
    return post


async def _kein_lernen():
    """Das echte Lernen startet 45 s nach dem Server von selbst und lief auf langsamen Windows-Runnern mitten in den Test (Licht schalten, Meldungen)."""
    return {}
h.learn_once = _kein_lernen
with TestClient(h.app) as c:
    post_sofort = ereignisse_abwarten(c)
    check(c.get("/j/rund").status_code == 401, "Verwaltung nur mit HUD-Passwort")
    for p in ("takt", "bild?v=x", "antwort?id=x", "ton?id=x", "firmware"):
        check(c.get("/j/rund/" + p).status_code == 401, f"/j/rund/{p}: ohne Schlüssel gesperrt")
    check(c.post("/j/rund/ereignis", json={}).status_code == 401 and c.post("/j/rund/sprich", content=b"x").status_code == 401, "Ereignis und Sprache: ohne Schlüssel gesperrt")
    d = c.get("/j/rund", auth=AUTH).json()
    check(d["geraete"] == [] and d["firmware"] == "2.0.2" and d["schritte"][0] == "Display prüfen", "Stand ohne Display")
    r = c.post("/j/rund", json={"aktion": "suchen"}, auth=AUTH).json()
    check(r["ziele"][0]["displays"][0]["port"] == "COM7", "Suchen über den PC")
    r = c.post("/j/rund", json={"aktion": "flash", "ziel": "pc-1", "port": "COM7"}, auth=AUTH).json()
    check("Ja" in r.get("fehler", ""), "Flashen ohne Ja: abgelehnt")
    r = c.post("/j/rund", json={"aktion": "flash", "ja": True, "ziel": "pc-1", "port": "COM7", "server": "http://unsicher"}, auth=AUTH).json()
    check("https://" in r.get("fehler", ""), "Server-Adresse nur mit https")
    r = c.post("/j/rund", json={"aktion": "flash", "ja": True, "ziel": "pc-1", "port": "COM7", "server": "https://10.0.0.5:8443", "ssid": "Heim", "passwort": "pw123456",
                                "name": "Küche", "sicherung": False}, auth=AUTH).json()
    check("Kabel stecken lassen" in r.get("meldung", ""), "Flashen gestartet: " + str(r))
    for _ in range(200):
        d = c.get("/j/rund", auth=AUTH).json()
        if d["job"] and d["job"]["fertig"]:
            break
        _sleep(0.1)
    check(d["job"]["ok"] and any("Küche" in f for f in fakten), "Auftrag fertig, steht im Gehirn: " + str(d["job"].get("meldung")))
    tok = chip()["gesetzt"]["token"]
    check(tok not in json.dumps(h._kv_get("rund_geraete", {})) and tok not in json.dumps(d), "Server merkt sich nur die Prüfsumme des Schlüssels")
    K = {"X-Jarvis-Rund": tok, "X-Jarvis-Device": "rund-" + MAC}
    check(c.get("/j/rund/takt", headers={**K, "X-Jarvis-Device": "rund-000000000000"}).status_code == 401, "Schlüssel gilt nur für sein Display")
    check(c.get("/", headers=K).status_code == 401 and c.get("/j/rund", headers=K).status_code == 401, "Schlüssel öffnet sonst nichts")
    t = c.get("/j/rund/takt?n=0&a=0&fw=%222.0.1%22&rssi=-55&ip=192.168.1.77&sr=1&mikro=1&codec=1", headers=K)
    t0 = t.json()
    check(t.status_code == 200 and "content-length" in t.headers and [s["id"] for s in t0["seiten"]] == ["uhr", "wetter", "heute", "menue"], "Erster Takt: alle Seiten")
    v = t0["vor"]
    check(v["ring"]["ruhe"] == 0 and len(v["ring"]["hoert"]) == 7 and v["tippen"] == "sprechen" and v["doppelt"] == "seite:wetter" and v["lang"] == "seite:menue", "Vorgaben fürs Gerät")
    u = t0["seiten"][0]
    for k in (u["v"], u["v2"]):
        b = c.get("/j/rund/bild?v=" + k, headers=K)
        check(b.status_code == 200 and len(zlib.decompress(b.content)) == 466 * 466 * 2, "Bild geladen, richtige Größe")
    check(abs(u["ab2"] - time.time()) <= 61 and u["ab2"] % 60 == 0, "Nächste Minute liegt schon bereit")
    check(c.get("/j/rund/bild?v=gibtsnicht", headers=K).status_code == 404, "Unbekanntes Bild: 404")
    d = c.get("/j/rund", auth=AUTH).json()["geraete"][0]
    check(d["online"] and d["name"] == "Küche" and d["ip"] == "192.168.1.77", "Display ist verbunden")

    # Bedienung am Gerät
    n = t0["n"]
    c.post("/j/rund/ereignis", headers=K, json={"ev": "laut", "id": "", "wert": 35})
    t1 = c.get(f"/j/rund/takt?n={n}&a=0", headers=K).json()
    check(t1["vor"]["laut"] == 35 and t1["n"] > n, "Lautstärke am Gerät geändert, Server weiß es")
    c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "ansicht": {"ha": ["light.kueche", "sensor.x"], "farbe": "#ff0000", "visi_platz": "gross", "tippen": "menue"}})
    t2 = takt_bis(c, K, lambda t: any(f[4] == "ha:light.kueche" for s in t["seiten"] for f in s["f"]))
    z = next(s for s in t2["seiten"] if s["id"] == "zuhause")
    check(any(f[4] == "ha:light.kueche" for f in z["f"]) and not any("sensor.x" in f[4] for f in z["f"]) and t2["vor"]["tippen"] == "seite:menue" and t2["vor"]["ring"]["hoert"] == "#ff0000",
          "Aussehen geändert: Seite Zuhause da, nur Schaltbares tippbar, Farbe und Tippen übernommen")
    c.post("/j/rund/ereignis", headers=K, json={"ev": "tippen", "id": "ha:light.kueche"})
    c.post("/j/rund/ereignis", headers=K, json={"ev": "tippen", "id": "ha:light.fremd"})
    check([b["entity_id"] for _p, b in geschaltet] == ["light.kueche"], "Tippen schaltet nur, was auf dem Display steht")
    check(c.post("/j/rund/ereignis", headers=K, content=b"kein json").status_code == 400, "Kaputtes Ereignis: 400")

    # Sprache
    i = c.post("/j/rund/sprich", headers={**K, "Content-Type": "audio/l16"}, content=b"\x05\x00" * 16000).json()["id"]
    a = c.get("/j/rund/antwort?id=" + i, headers=K).json()
    check(a["fertig"] and a["seite"].startswith("antwort") and fragen[-1][1] == "rund-" + MAC and gesagt[-1] == "Es ist sonnig", "Sprachrunde: Frage, Antwort-Seite, Stimme ohne Sonderzeichen")
    check(len(c.get("/j/rund/ton?id=" + a["ton"], headers=K).content) == 1600, "Ton zur Antwort")
    check(any(s["id"] == a["seite"] for s in c.get("/j/rund/takt?n=0&a=0", headers=K).json()["seiten"]), "Antwort-Seite ist im Takt")
    i = c.post("/j/rund/sprich", headers=K, content=b"\x00" * 100).json()["id"]
    a = c.get("/j/rund/antwort?id=" + i, headers=K).json()
    check(a["fertig"] and not a["seite"] and not a["ton"], "Nichts verstanden: bleibt still")
    check(c.post("/j/rund/sprich", headers=K, content=b"\x00" * 1400000).status_code == 413, "Zu lange Aufnahme: abgelehnt")
    check(c.get("/j/rund/antwort?id=weg", headers=K).json() == {"fertig": True}, "Alte Runde nach Server-Neustart: Gerät wartet nicht ewig")

    # Aufträge
    t3 = c.get("/j/rund/takt?n=0&a=0", headers=K).json()
    nr = max([t3["auftrag_ab"], 1] + [x["nr"] for x in t3["auftraege"]])
    r = c.post("/j/rund", auth=AUTH, json={"aktion": "sagen", "text": "Essen ist fertig"}).json()
    au = c.get(f"/j/rund/takt?n=0&a={nr}", headers=K).json()["auftraege"]
    check("sagt es" in r["meldung"] and [x["was"] for x in au] == ["zeige", "ton"], "Ansage: Text zeigen, dann Ton")
    nr = max(x["nr"] for x in au)
    antw = []
    th = threading.Thread(target=lambda: antw.append(c.get(f"/j/rund/takt?n={c.get('/j/rund/takt?n=0&a=0', headers=K).json()['n']}&a={nr}", headers=K).json()))
    th.start()
    _sleep(0.6)
    t = time.time()
    c.post("/j/rund", auth=AUTH, json={"aktion": "finden"})
    th.join(10)
    check(antw and any(x["was"] == "finden" for x in antw[0]["auftraege"]) and time.time() - t < 2, "Auftrag weckt das wartende Display sofort")
    r = c.post("/j/rund", auth=AUTH, json={"aktion": "update"}).json()
    au = c.get(f"/j/rund/takt?n=0&a={nr}", headers=K).json()["auftraege"]
    up = next((x for x in au if x["was"] == "update"), {})
    f = c.get("/j/rund/firmware", headers=K).content
    check("2.0.2" in r["meldung"] and up.get("sha") == sha(f) and up.get("laenge") == len(f) and f == APP, "Update über WLAN: Prüfsumme und Länge passen zur Datei")
    c.post("/j/rund", auth=AUTH, json={"aktion": "setzen", "drehung": 90, "name": "Flur", "laut": 500, "wachwort": False})
    v = c.get("/j/rund/takt?n=0&a=0", headers=K).json()["vor"]
    check(v["drehung"] == 90 and v["laut"] == 100 and v["wachwort"] is False and h._kv_get("device_names", {}).get("rund-" + MAC) == "Flur", "Einstellungen vom PC, Grenzen eingehalten")

    # Neuer Schlüssel: alter gilt, bis der neue benutzt wurde
    neu = h._rund().anmelden(MAC)
    check(c.get("/j/rund/takt?n=0", headers=K).status_code == 200, "Abgebrochenes Einrichten sperrt das Display nicht aus")
    K2 = {**K, "X-Jarvis-Rund": neu}
    check(c.get("/j/rund/takt?n=0", headers=K2).status_code == 200 and c.get("/j/rund/takt?n=0", headers=K).status_code == 401, "Neuer Schlüssel benutzt: alter ist weg")

    print("== 3. Aussehen, Vorschau, Sprache")
    s = c.get("/j/spot/ansicht?geraet=rund", auth=AUTH).json()
    check(s["geraet"] == "rund" and "visi_platz" not in s["schema"] and "echo_dnd" not in s["schema"] and "menue" in s["schema"]["tippen"]["opts"] and s["tasten_namen"] == {}, "Nur Einstellungen, die das Display kann")
    check(set(s["schema"]) == set(s["ansicht"]) == set(s["std"]["ansicht"]), "Schema, Werte und Standard passen zusammen")
    sp = c.get("/j/spot/ansicht", auth=AUTH).json()
    check(sp["ansicht"]["farbe"] == "" and "visi_platz" in sp["schema"], "Echo Spot bleibt unberührt")
    quelle = "".join((hud / "assets" / n).read_text(encoding="utf-8") for n in ("jarvis_rund.py", "jarvis_rund_apps.py", "jarvis_rund_start.py")) + (hud / "hud_server.py").read_text(encoding="utf-8").split("async def _rund_daten()")[1].split("# ----- Werkzeuge: alles auch per Sprache")[0]
    bau = h.SPOT_BAUSTEINE
    tot = [k for k in h.RUND_SCHEMA if f'"{k}"' not in quelle and f"'{k}'" not in quelle and not (k.rsplit("_", 1)[0] in bau and k.endswith(("_farbe", "_groesse")))]
    check(not tot, f"Jede angebotene Einstellung wirkt auch {tot}")
    bilder = set()
    for q in ("seite=uhr", "seite=uhr&nacht=1", "seite=wetter", "seite=heute", "seite=zuhause", "seite=menue"):
        b = c.get("/j/rund/vorschau.png?" + q, auth=AUTH)
        check(b.status_code == 200 and b.content[:4] == b"\x89PNG", "Vorschau " + q)
        bilder.add(sha(b.content))
    check(len(bilder) == 6, "Alle Vorschauen verschieden")
    for v in h.RUND_VORLAGEN:
        r = c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "vorlage": v}).json()
        if not r.get("ok") or c.get("/j/rund/vorschau.png", auth=AUTH).status_code != 200:
            check(False, "Vorlage " + v)

    async def tool(name, **a):
        return await h.TOOLS[name]["fn"](a, {"dev": "pc-1"})
    lauf = lambda co: c.portal.call(_warte, co)  # noqa: E731 - in der Schleife des Servers

    # „Meldungen von oben“ aus (Sven 28.12.): kein Aufleuchten, kein Text auf der Uhr
    def leuchtet(text):
        g = h._rund().GERAETE[MAC]
        vor = len([x for x in g.auftraege if x["was"] == "meldung"])

        async def los():
            h.announce(text)
            await asyncio.sleep(0.05)
        lauf(los())
        return len([x for x in g.auftraege if x["was"] == "meldung"]) > vor
    c.get("/j/rund/takt?n=0", headers=K2)
    check(leuchtet("Post ist da"), "Meldung lässt das Display aufleuchten")
    r = lauf(tool("spot_ansicht", geraet="rund", einstellung="Benachrichtigungen", wert="aus"))
    check("popups ist jetzt aus" in r.get("meldung", "") and not leuchtet("Noch eine Meldung"), "Sprache: Benachrichtigungen aus, Display bleibt ruhig " + str(r)[:120])
    c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "vorlage": "familie"})
    check(h.spot_ansicht_get("rund")["ansicht"]["popups"] is False, "Neue Vorlage schaltet die Meldungen nicht wieder ein")
    h.spot_ansicht_set({"popups": True}, geraet="rund")
    check("Flur" in lauf(tool("rund_status"))["antwort"], "Sprache: Status")
    check("50 %" in lauf(tool("rund_einstellen", was="Lautstärke", wert="50"))["meldung"] and "65 %" in lauf(tool("rund_einstellen", was="lautstärke", wert="lauter"))["meldung"], "Sprache: Lautstärke und lauter")
    check("Mikrofon aus" in lauf(tool("rund_einstellen", was="mikrofon", wert="aus"))["meldung"] and h._rund().GERAETE[MAC].z["mikro_aus"] is True, "Sprache: Mikrofon aus")
    check("fehler" in lauf(tool("rund_einstellen", was="drehung", wert="45")), "Sprache: ungültige Drehung")
    check("Wetter" in lauf(tool("rund_machen", aktion="zeigen", seite="wetter"))["meldung"], "Sprache: Seite zeigen")
    check("analog" in lauf(tool("spot_ansicht", geraet="rund", einstellung="uhr", wert="analog"))["meldung"], "Sprache: Uhr analog")
    check("gibt es" in lauf(tool("spot_ansicht", geraet="rund", einstellung="visi_platz", wert="gross"))["fehler"], "Sprache: sagt, was das Display nicht kann")
    check(h.TOOLS["rund_flashen"]["risk"] == "kritisch" and h.TOOLS["rund_original"]["risk"] == "kritisch", "Flashen fragt immer nach")
    check(h._tb_of("rund_flashen") == "rund" and "rund" in h._tb_match("Flash das runde Display") and "spot" in h._tb_match("Mach die Uhr am runden Display rot"), "Werkzeug-Bereich")

    print("== 3b. Mehr Seiten, Belegung, Klingeln, Update von selbst (Sven 29.12.)")
    m, g = h._rund(), h._rund().GERAETE[MAC]
    T1, T2 = "/j/rund/takt?n=0&a=0&fw=2.0.1", "/j/rund/takt?n=0&a=0&fw=2.0.1&k=2&pl=14&akku=77&laedt=1&seite=uhr"
    an = {"light.flur": 128, "light.bad": 0}

    async def ha_licht(m_, p, body=None, timeout=15.0):
        geschaltet.append((p, body))
        for e in [body["entity_id"]] if isinstance(body.get("entity_id"), str) else body.get("entity_id") or []:
            if e in an:
                an[e] = 0 if p.endswith("turn_off") else round(body.get("brightness_pct", 100) * 2.55)
        return {}

    async def ha_da(force=False):
        h._ha_cache["states"] = [{"entity_id": e, "state": "on" if v else "off", "attributes": {"friendly_name": e[6:].title(), "brightness": v or None, "supported_color_modes": ["rgb", "color_temp"]}}
                                 for e, v in an.items()] + [{"entity_id": "scene.film", "state": "x", "attributes": {"friendly_name": "Film"}}]
        return h._ha_cache["states"]
    h.ha_req, h.ha_states, h._ha_ready = ha_licht, ha_da, lambda: True

    def tipp(was):
        check(c.post("/j/rund/ereignis", headers=K2, json={"ev": "tippen", "id": was}).status_code == 200, "Tippen: " + was)
        return c.get(T2, headers=K2).json()
    async def _stelle(a):
        h.spot_ansicht_set(a, geraet="rund")
    stelle = lambda a: lauf(_stelle(a))  # noqa: E731
    seite = lambda t, i: next((x for x in t["seiten"] if x["id"] == i), None)  # noqa: E731
    r = c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "zuruecksetzen": True}).json()
    c.post("/j/rund", auth=AUTH, json={"aktion": "setzen", "drehung": 0, "mikro_aus": False, "dnd": False})
    leer = []
    for q in m.SEITEN:
        b = c.get("/j/rund/vorschau.png?seite=" + q, auth=AUTH)
        if b.status_code != 200 or b.content[:4] != b"\x89PNG":
            leer.append(q)
    check(len(m.SEITEN) >= 27 and not leer, f"Jede Seite lässt sich malen ({len(m.SEITEN)}) {leer}")
    schlecht = []
    for k in ("uhr", "hintergrund", "uhr_stil", "analog_stil", "karten", "seiten_hintergrund"):
        for o in h.RUND_SCHEMA[k][2]:
            a = {**m.ansicht(), k: o, **({"uhr": "analog"} if k == "analog_stil" else {})}
            try:
                bl = m.malen("wetter" if k in ("karten", "seiten_hintergrund") else "uhr", a, {}, m.jetzt(), m.STD_ZUSTAND, {})[0]
                if bl.size != (466, 466):
                    schlecht.append((k, o))
            except Exception as exc:  # noqa: BLE001
                schlecht.append((k, o, repr(exc)))
    check(not schlecht, f"Jedes Zifferblatt und jeder Hintergrund geht {schlecht}")
    alles = {x for k, v in h._RUND_BEDIENUNG.items() if v[0] == "wahl" and v[2] is h._RUND_TIPP for x in v[2]}
    zu_lang = [x for x in alles if len(g.befehl(x)) > 15 or (x != "nichts" and not g.befehl(x))]
    check(not zu_lang, f"Jede wählbare Aktion hat einen Befehl, der auch in alte Firmware passt {zu_lang}")

    # Drehung (Sven 29.12.: „prüfe auch, dass alles dreht“): jede Seite, wie sie das Gerät bekommt, muss gedreht dasselbe Bild sein
    from PIL import Image

    def roh(v):
        return Image.frombytes("I;16", (466, 466), zlib.decompress(m.BILDER[v]))
    falsch, urls, t4 = [], {}, "/j/rund/takt?n=0&a=0&fw=2.0.1&k=4&pl=14&seite=uhr"
    fest_uhr, m.jetzt = m.jetzt, (lambda j=m.jetzt(): j)
    echt, gemerkt = g.seite_daten, {}

    async def einmal(s, arg=""):  # echte Daten, in jeder Drehung dieselben
        if s not in gemerkt:
            gemerkt[s] = {**m.APPS.beispiel(m.jetzt(), m.ansicht()), **await echt(s, arg)}
        return {**gemerkt[s]}
    g.seite_daten = einmal
    g.frei = lambda: False  # eine wartende Meldung käme sonst mitten im Durchlauf von selbst ins Bild (langsame Windows-Runner)
    fest_zeit, m.APPS.time = m.APPS.time, types.SimpleNamespace(**{**vars(time), "time": lambda jetzt_=time.time(): jetzt_})
    c.get(t4, headers=K2)
    for dreh in (0, 90, 180, 270):
        c.post("/j/rund", auth=AUTH, json={"aktion": "setzen", "drehung": dreh})
        for q in m.SEITEN:
            lauf(g.oeffnen(q))
            e = next((x for x in g.seiten if x["id"] == q), None)
            if not e or g.vorgaben()["drehung"] != dreh:
                falsch.append((q, dreh, "fehlt"))
                continue
            bild = roh(e["v"])
            if not dreh:
                urls[q] = (bild.tobytes(), e["f"])
            elif q != "geraet" and (bild.rotate(dreh).tobytes(), e["f"]) != urls[q]:  # „Gerät“ zeigt die Gradzahl selbst
                falsch.append((q, dreh))
    check(not falsch, f"Alle {len(m.SEITEN)} Seiten drehen sich in 90, 180 und 270 Grad mit {falsch}")
    m.jetzt, m.APPS.time = fest_uhr, fest_zeit
    del g.seite_daten
    gemischt = []
    g.wecken = lambda alt_=g.wecken: (gemischt.append(g.gemalt_dreh), alt_())
    c.post("/j/rund", auth=AUTH, json={"aktion": "setzen", "drehung": 90})
    del g.wecken
    check(gemischt and set(gemischt) == {90}, f"Neue Drehung geht erst zusammen mit den neuen Bildern ans Gerät {gemischt}")
    g.info["k"] = 3
    alt_live = g.live()
    g.info["k"] = 4
    check(not alt_live and g.live(), "Laufende Zeiten malt das gedrehte Gerät erst mit neuer Firmware selbst")
    c.post("/j/rund", auth=AUTH, json={"aktion": "setzen", "drehung": 0})
    g.offen, g.info["k"] = None, 1

    # alte Firmware: höchstens drei Seiten neben der Uhr, so viele Bilder und Flächen, wie sie halten kann
    stelle({"seiten": ["wetter", "heute", "licht", "musik", "timer", "kalender"], "wisch_links": "musik", "wisch_hoch": "timer"})
    c.get(T1, headers=K2)
    t = takt_bis(c, K2, lambda t: seite(t, "licht"))
    ids = [x["id"] for x in c.get(T1, headers=K2).json()["seiten"] if not x["id"].startswith("antwort")]
    check(ids == ["uhr", "wetter", "heute", "licht", "menue"], f"Alte Firmware: nicht mehr Seiten als Platz {ids}")
    check(g.stufe() == 1 and max(len(x["f"]) for x in t["seiten"]) <= 14, "Alte Firmware: höchstens 14 Flächen")
    del g.frei  # bis hierher: eine von selbst gezeigte Meldung wäre sonst eine Seite zu viel (Windows-Runner)
    c.get(T2, headers=K2)
    stelle({})
    t = takt_bis(c, K2, lambda t: seite(t, "timer") and seite(t, "musik") and seite(t, "uhr")["links"] == "musik", T2)  # die Uhr wird einzeln neu gemalt
    check(g.stufe() == 2 and seite(t, "timer") and seite(t, "musik"), "Neue Firmware: alle gewählten Seiten " + str([x["id"] for x in t["seiten"]]))
    check(seite(t, "uhr")["links"] == "musik" and seite(t, "uhr")["hoch"] == "timer", "Wischen in jede Richtung wie eingestellt")
    check(g.bericht()["akku"] == 77 and g.bericht()["laedt"] is True and "Akku 77 %" in h.rund_status_text(), "Akku steht im Fenster und per Sprache")

    # Nichts hält das Tippen auf (Sven 30.12.: „er laggt und reagiert verzögert“)
    bremse = {"s": 0.0, "wetter": 0.0}
    seiten_daten, alle_daten, stimme_alt = m.SEITE_DATEN, m.DATEN, m.STIMME

    async def langsam(s, g_, arg=""):
        if s == "musik":
            await asyncio.sleep(bremse["s"])
        return await seiten_daten(s, g_, arg)

    async def langsam_daten():
        await asyncio.sleep(bremse["wetter"])
        return await alle_daten()
    m.SEITE_DATEN, m.DATEN = langsam, langsam_daten
    bremse.update(s=1.5, wetter=1.5)

    async def bremsen():
        m.vergessen()
        asyncio.create_task(g.zeichnen())  # Minutenwechsel: holt Wetter und Musik, beides langsam
        await asyncio.sleep(0.05)
    lauf(bremsen())
    t0_ = time.time()
    r = post_sofort("/j/rund/ereignis", headers=K2, json={"ev": "tippen", "id": "auf:system"})
    dauer = time.time() - t0_
    t = takt_bis(c, K2, lambda t: seite(t, "system"), T2)
    check(r.status_code == 200 and dauer < 0.3 and seite(t, "system") and time.time() - t0_ < 1.2, f"Seite öffnet sich, obwohl Wetter und Musik noch laden ({dauer:.2f} s, {time.time() - t0_:.2f} s)")
    t0_ = time.time()
    lauf(g.antwort_zeigen("Test?", "Ja."))
    check(time.time() - t0_ < 1, f"Antwort steht sofort da ({time.time() - t0_:.2f} s)")
    t0_ = time.time()
    r = c.get(T2.replace("n=0", f"n={g.n}").replace("a=0", f"a={g.nr}") + "&w=0&ms=48,12,130", headers=K2).json()
    check(time.time() - t0_ < 1 and r["w"] == 1 and g.bericht()["ms"] == {"bild": 48, "teil": 12, "netz": 130}, "Kurzer Takt wartet nicht, Messwerte kommen an")
    bremse.update(s=0.0, wetter=0.0)

    async def schnell_langsam():  # langsam geholt und dann überholt: das Neuere bleibt stehen
        bremse["s"] = 0.6
        a_ = asyncio.create_task(g.zeichnen(nur="musik"))
        await asyncio.sleep(0.05)
        bremse["s"] = 0.0
        await g.zeichnen(nur="musik")
        nr = g.gemalt_nr["musik"]
        await a_
        return g.gemalt_nr["musik"] == nr
    check(lauf(schnell_langsam()), "Ältere Daten überschreiben keine neueren")
    m.SEITE_DATEN, m.DATEN = seiten_daten, alle_daten

    # Stimme Satz für Satz
    check(m.saetze("Ja. Morgen, am 3. Mai, wird es schön und warm. Abends regnet es. Nimm einen Schirm mit.") ==
          ["Ja. Morgen, am 3. Mai, wird es schön und warm.", "Abends regnet es. Nimm einen Schirm mit."] and m.saetze("  ") == [], "Text in Sätze teilen")
    gebaut = []

    async def stimme(s):
        gebaut.append(s)
        if "kaputt" in s:
            raise RuntimeError("weg")
        await asyncio.sleep(0.4 if len(gebaut) > 1 else 0)
        return s.encode()

    async def redet(s):
        return g.reden(s)
    m.STIMME = stimme
    k = lauf(redet("Der erste Satz ist sofort fertig. Der zweite Satz braucht etwas länger als der erste."))
    t0_ = time.time()
    teil = lambda n: c.get(f"/j/rund/ton?id={k}&teil={n}", headers=K2)  # noqa: E731
    erster = teil(0)
    dauer = time.time() - t0_
    check(erster.content.decode() == "Der erste Satz ist sofort fertig." and dauer < 0.3 and teil(1).content.decode().startswith("Der zweite") and teil(2).status_code == 404 and teil(-1).status_code == 404,
          f"Erster Satz kommt, bevor der zweite fertig ist ({dauer:.2f} s)")
    check(c.get(f"/j/rund/ton?id={k}", headers=K2).content.decode().count("Satz") == 2, "Ältere Firmware bekommt alles am Stück")
    k = lauf(redet("Dieser Satz ist leider kaputt gegangen. Dieser Satz geht aber trotzdem noch."))
    check(teil(0).status_code == 200 and teil(0).content == b"" and b"trotzdem" in teil(1).content, "Ein Satz ohne Stimme: es geht mit dem nächsten weiter")
    m.STIMME = stimme_alt
    lauf(g.oeffnen("uhr"))

    # Belegung per Sprache
    r = lauf(tool("spot_taste", geraet="rund", taste="boot", art="doppelt", aktion="musik"))
    check("fehler" not in r and h.spot_ansicht_get("rund")["ansicht"]["taste_doppelt"] == "musik", "Sprache: Taste doppelt belegt " + str(r))
    r = lauf(tool("spot_taste", geraet="rund", taste="wisch_runter", befehl="Mach das Licht im Flur an"))
    a = h.spot_ansicht_get("rund")["ansicht"]
    check(a["wisch_runter"] == "befehl_1" and a["befehl_1"] == "Mach das Licht im Flur an", "Sprache: eigener Satz auf einer Geste " + str(r))
    check("fehler" in lauf(tool("spot_taste", geraet="rund", taste="boot", aktion="gibtsnicht")), "Sprache: unbekannte Aktion abgelehnt")
    v = c.get(T2, headers=K2).json()["vor"]
    check(v["taste_doppelt"] in ("auf:musik", "seite:musik"), "Belegung kommt am Gerät an")
    n0 = len(fragen)
    tipp("befehl:1")
    check(len(fragen) == n0 + 1 and fragen[-1][0] == "Mach das Licht im Flur an", "Eigener Befehl geht wie gesprochen an Jarvis")
    c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "vorlage": "reaktor"})
    a = h.spot_ansicht_get("rund")["ansicht"]
    check(a["uhr"] == "hud" and a["wisch_runter"] == "befehl_1" and a["seiten"][0] == "wetter", "Neue Vorlage lässt Belegung und Seiten stehen")

    # Licht: nur echte Lampen, auch nur ausgewählte
    stelle({"seiten": ["wetter"]})
    t = tipp("auf:licht")
    check(seite(t, "licht") and any(f[4].startswith("x:licht:um:") for f in seite(t, "licht")["f"]), "Seite Licht geöffnet")
    geschaltet.clear()
    kf = m.APPS.kurz
    tipp("x:licht:um:" + kf("light.bad"))
    tipp("x:licht:um:" + kf("light.fremd"))
    check([b["entity_id"] for _p, b in geschaltet] == ["light.bad"] and an["light.bad"], "Licht: schaltet nur Lampen, die es gibt")
    stelle({"licht_nur": ["light.bad"]})
    geschaltet.clear()
    tipp("x:licht:um:" + kf("light.flur"))
    tipp("x:licht:aus")
    check([b["entity_id"] for _p, b in geschaltet] == [["light.bad"]], "Licht: nur die ausgewählten Lampen " + str(geschaltet))
    geschaltet.clear()
    tipp("x:szenen:los:" + kf("scene.film"))
    check(geschaltet and geschaltet[0][1] == {"entity_id": "scene.film"}, "Szene starten " + str(geschaltet))

    # Timer: stellen, Zeit läuft am Gerät, klingeln, später, stoppen
    tipp("auf:timer:neu")
    t = tipp("x:timer:neu:5")
    it = h._q("SELECT * FROM items WHERE kind='timer' AND state='active'", one=True)
    l = seite(t, "timer").get("l")
    check(it and 290 < it["due"] - time.time() <= 300 and it["device"] == "rund-" + MAC and l and l[0] == 1 and abs(l[2] - it["due"]) < 2, "Timer am Display gestellt, die Zeit malt das Gerät selbst " + str(l))

    async def ring():
        h._q("UPDATE items SET state='fired', fired=? WHERE id=?", (time.time(), it["id"]))
        h.emit("ring", {"id": it["id"], "kind": "timer", "text": "", "device": it["device"]})
        await asyncio.sleep(0.8)
    lauf(ring())
    t = c.get(T2, headers=K2).json()
    check(seite(t, "klingel") and any(f[4] == f"klingel:stopp:{it['id']}" for f in seite(t, "klingel")["f"]) and any(x["was"] == "ton" for x in g.auftraege) and t["vor"]["zurueck"] == 0, "Timer klingelt am Display mit Stopp-Knopf")
    t = tipp(f"klingel:spaeter:{it['id']}")
    x = h._q("SELECT * FROM items WHERE id=?", (it["id"],), one=True)
    check(not g.klingelt and x["state"] == "active" and 290 < x["due"] - time.time() <= 301, "Noch fünf Minuten")
    lauf(ring())
    tipp(f"klingel:stopp:{it['id']}")
    check(not g.klingelt and h._q("SELECT state FROM items WHERE id=?", (it["id"],), one=True)["state"] == "done" and not any(x["was"] == "ton" for x in g.auftraege), "Stopp: sofort still")
    stelle({"klingeln": "eigene"})

    async def fremd():
        h.emit("ring", {"id": 999999, "kind": "timer", "text": "", "device": "pc-1"})
        await asyncio.sleep(0.4)
    lauf(fremd())
    check(not g.klingelt, "Timer von anderen Geräten klingelt hier nicht")
    tipp("auf:stoppuhr")
    tipp("x:stoppuhr:los")
    check(g.app["stoppuhr"]["ab"], "Stoppuhr läuft")
    kaputt = [q for q in m.APPS.MALEN if q != "klingel" and not seite(tipp("auf:" + q), q)]
    check(not kaputt, f"Jede Seite öffnet am Gerät {kaputt}")
    viel = {x["id"]: len(x["f"]) for x in c.get(T2, headers=K2).json()["seiten"] if len(x["f"]) > 14}
    check(not viel, f"Nirgends mehr als 14 Flächen {viel}")
    check(c.post("/j/rund/ereignis", headers=K2, json={"ev": "tippen", "id": "x:aufgaben:ab:abc"}).status_code == 200, "Unsinn vom Gerät wirft nichts um")
    for _k in ("Zeig die Musik",):
        r = lauf(tool("rund_machen", aktion="zeigen", seite="musik"))
        check("fehler" not in r and g.offen and g.offen["id"] == "musik", "Sprache: öffnet auch die neuen Seiten " + str(r))

    # Benachrichtigungen: durchscrollen und mit passenden Aktionen erledigen (Sven 29.12.)
    T3 = T2.replace("k=2", "k=3")
    stelle({"seiten": ["wetter"]})
    h._push_load()
    h._push_state["q"] = []
    h._rund_meld["alle"] = []

    async def melden():
        h.push_app("Milch holen", "Jarvis Erinnerung", kind="erinnerung")
        h.push_app("Neue Mail von Oma", "Jarvis Mail", kind="mail")
        h.push_app("Neue Folge ist da " + "sehr langer Text " * 40, "Jarvis Video", url="https://example.org/x")
        h.announce("Neue Mail von Oma", source="Mail")
        await asyncio.sleep(0.3)
    lauf(melden())
    for i, x in enumerate(h._push_state["q"]):
        x["t"] = time.time() - 30 + i * 10

    def tipp3(was, ev="tippen", **k):
        check(c.post("/j/rund/ereignis", headers=K2, json={"ev": ev, "id": was, **k}).status_code == 200, "Ereignis: " + was)
        return c.get(T3, headers=K2).json()
    sagt = lambda: (g.antwort or {}).get("text") or ""  # noqa: E731
    c.get(T3, headers=K2)
    l = h._rund_meldungen()
    check(len(l) == 3 and l[0]["titel"] == "Video" and len({x["id"] for x in l}) == 3, "Meldungen: neueste zuerst, Ansage und Push nur einmal " + str([(x["id"], x["titel"]) for x in l]))
    akt = {x["art"]: [y["text"] for y in x["aktionen"]] for x in l}
    check("Antwort entwerfen" in akt["mail"] and "Erledigt" in akt["erinnerung"] and "Am Handy öffnen" in akt["sonstiges"] and "Dazu etwas schreiben" in akt["mail"], "Meldungen: Aktionen passen zur Art " + str(akt))
    check("Dazu etwas schreiben" not in str(h._rund_meldungen(2)), "Meldungen: ohne Tastatur kein Schreiben")
    t = tipp3("auf:meldungen")
    check([f[4] for f in seite(t, "meldungen")["f"] if f[4].startswith("auf:meldungen:")] == ["auf:meldungen:" + x["id"] for x in l], "Meldungen: jede lässt sich antippen")
    t = tipp3("auf:meldungen:" + l[0]["id"])
    e = seite(t, "meldungen")
    check(e["hoch"] == "x:v:meldungen" and e["rechts"] == "x:z:meldungen" and e["runter"] == "menue" and all(len(e[k]) <= 15 for k in ("hoch", "rechts")), "Meldungen: Wischen blättert durch " + str(e))
    check(any(f[4] == f"auf:meldungen:{l[0]['id']}:t1" for f in e["f"]) and len(e["f"]) <= 14, "Meldungen: langer Text lässt sich weiterlesen")
    tipp3("x:v:meldungen")
    check(g.offen["arg"] == l[1]["id"], "Hoch wischen: nächste Meldung")
    tipp3("x:r:meldungen")
    check(g.offen["arg"] == l[0]["id"] and not h._rund_meldungen()[0]["neu"], "Runter wischen: wieder die vorige, gelesen ist gemerkt")
    n = len(h._push_state["q"])
    tipp3(f"x:meldungen:k:{l[0]['id']}.0")
    check(h._push_state["q"][-1]["url"] == "https://example.org/x" and len(h._push_state["q"]) == n + 1 and "Handy" in sagt() and len(h._rund_meldungen()) == 3, "Link geht aufs Handy und steht hier nicht doppelt")
    n0 = len(fragen)
    tipp3(f"x:meldungen:k:{l[1]['id']}.1")
    check(len(fragen) == n0 + 1 and "Antwort auf die Mail" in fragen[-1][0], "Antwort entwerfen geht an Jarvis")
    tipp3("m-" + l[1]["id"], "eingabe", text="Wann war das?")
    check("Neue Mail von Oma" in fragen[-1][0] and fragen[-1][0].endswith("Wann war das?"), "Getippte Frage zur Meldung")
    tipp3(f"x:meldungen:spaeter:{l[1]['id']}")
    it = h._q("SELECT * FROM items WHERE kind='reminder' AND state='active' ORDER BY id DESC", one=True)
    check(it and it["text"] == "Neue Mail von Oma" and 590 < it["due"] - time.time() <= 600, "In 10 Minuten nochmal")
    tipp3(f"x:meldungen:aufgabe:{l[2]['id']}")
    check(h._q("SELECT id FROM notes WHERE kind='task' AND text='Milch holen'"), "Meldung als Aufgabe")
    tipp3("auf:meldungen:" + l[1]["id"])
    tipp3(f"x:meldungen:weg:{l[1]['id']}")
    check(len(h._rund_meldungen()) == 2 and g.offen["arg"] == l[2]["id"], "Ausblenden zeigt gleich die nächste")
    tipp3("x:meldungen:alle")
    t = tipp3("auf:meldungen")
    check(not h._rund_meldungen() and any(f[4] == "x:meldungen:holen" for f in seite(t, "meldungen")["f"]), "Alle weg, lassen sich zurückholen")
    tipp3("x:meldungen:holen")
    check(len(h._rund_meldungen()) >= 3 and len(h._push_state["q"]) >= 3, "Nichts ist gelöscht")
    tipp3("x:meldungen:k:p99999.0")
    check("nicht mehr da" in sagt(), "Unbekannte Meldung wird abgelehnt")

    # Neue Meldungen kommen von selbst ins Bild, auch die, die sonst nur ans Handy gehen (Sven 29.12.: „amoled bekommt keine Benachrichtigung“)
    unterwegs, einblenden = [], g.einblenden

    async def gezaehlt(*x, **k):
        unterwegs.append(1)
        try:
            await einblenden(*x, **k)
        finally:
            unterwegs.pop()
    g.einblenden = gezaehlt

    async def angekommen(warten=1.0):
        await asyncio.sleep(warten)
        for _ in range(100):  # langsame Windows-Runner malen die Meldung manchmal länger als eine Sekunde
            if not unterwegs:
                break
            await asyncio.sleep(0.1)

    async def kommt(*was, warten=1.0):
        for f in was:
            f()
        await angekommen(warten)

    def ruhig():
        g.beruehrt, g.antwort, g.meldung, g.wartet, g.offen, g.auftraege = 0.0, None, None, [], None, []
        g.kurz, g.vorher, g.info["seite"] = None, ("uhr", ""), "uhr"
        h._push_state["q"], h._rund_meld["alle"] = [], []
    gezeigt = lambda: [x["seite"] for x in g.auftraege if x["was"] == "zeige"]  # noqa: E731
    ringe = lambda: len([x for x in g.auftraege if x["was"] == "meldung"])  # noqa: E731
    ruhe_vorher, bereit = h._in_quiet, h._ha_ready
    h._ha_ready = lambda *x: True
    h._in_quiet = lambda now=None: False
    c.get(T3, headers=K2)
    ruhig()
    lauf(kommt(lambda: h.push_app("Paket ist da", "Jarvis Einkauf", kind="einkauf")))
    m = h._rund_meldungen()[0]
    check(gezeigt() == ["meldungen"] and ringe() == 1 and g.offen["arg"] == m["id"], "Push allein: Meldung kommt ins Bild und der Ring leuchtet " + str(g.auftraege))
    check(m["neu"] is True, "Von selbst gezeigt zählt noch nicht als gelesen")
    lauf(kommt(lambda: h.announce("Paket ist da", source="System")))
    check(gezeigt() == ["meldungen"] and ringe() == 1, "Dieselbe Meldung kommt nicht zweimal")
    g.meldung["bis"] = 0
    lauf(g.puls())
    check(gezeigt()[-1] == "uhr" and g.meldung is None, "Danach geht es zurück zur Uhr")
    ruhig()
    lauf(kommt(lambda: h.announce("Post von Oma", push_too=True, source="Mail")))
    check(gezeigt() == ["meldungen"] and ringe() == 1 and g.offen["arg"].startswith("p"), "Ansage mit Push: einmal, mit den Knöpfen vom Push " + str(g.offen))
    ruhig()
    lauf(g.oeffnen("stoppuhr"))
    g.info["seite"] = "stoppuhr"
    lauf(kommt(lambda: h.push_app("Tür offen", "Jarvis")))
    g.meldung["bis"] = 0
    lauf(g.puls())
    check(gezeigt()[-1] == "stoppuhr" and g.offen["id"] == "stoppuhr", "Vorher offene Seite kommt wieder")
    ruhig()
    g.beruehrt = time.time()
    lauf(kommt(lambda: h.push_app("Waschmaschine fertig", "Jarvis")))
    check(not gezeigt() and g.wartet and ringe() == 1, "Wird das Display gerade bedient, wartet die Meldung")
    g.beruehrt = 0.0

    async def frei_werden():  # langsame Windows-Runner malen noch an der Seite davor, so lange gilt das Display als benutzt
        for _ in range(100):
            if g.frei():
                break
            await asyncio.sleep(0.1)
    lauf(frei_werden())
    lauf(g.puls())
    check(gezeigt() == ["meldungen"] and not g.wartet, f"… und kommt danach {gezeigt()} wartet={len(g.wartet)} frei={g.frei()} arbeitet={g.arbeitet()} meldung={g.meldung}")
    tipp3("uhr")
    check(g.meldung is None, "Antippen: die Seite gehört dem Nutzer, nichts springt weg")
    for name, vor, nach in (("Nicht stören", lambda: g.z.update(dnd=True), lambda: g.z.update(dnd=False)),
                            ("Meldungen von oben aus", lambda: h.spot_ansicht_set({"popups": False}, geraet="rund"), lambda: h.spot_ansicht_set({"popups": True}, geraet="rund"))):
        ruhig()
        vor()
        lauf(kommt(lambda: h.push_app("Still " + name, "Jarvis")))
        check(not gezeigt() and not ringe() and len(h._rund_meldungen()) == 1, name + ": nur in der Liste")
        nach()
    ruhig()
    lauf(kommt(lambda: h.push_app("Nebenbei", "Jarvis", quiet=True)))
    check(not gezeigt() and not ringe(), "Leise Meldung: nur in der Liste")
    h._in_quiet = lambda now=None: True
    lauf(kommt(lambda: h.push_app("Nachts", "Jarvis", quiet=True)))
    check(gezeigt() == ["meldungen"] and not ringe(), "Ruhezeit: Meldung ohne Aufleuchten")
    h._in_quiet = lambda now=None: False
    ruhig()
    lauf(kommt(lambda: threading.Thread(target=h.push_app, args=("Aus einem Faden", "Jarvis")).start()))
    check(gezeigt() == ["meldungen"], "Auch aus einem Arbeits-Faden")
    ruhig()
    sek = h._secrets_load
    h._secrets_load = lambda *x, **k: {**sek(*x, **k), "push_channel": "ha"}

    async def nur_ha():
        ha, h.push_ha = h.push_ha, lambda *a, **k: asyncio.sleep(0, (True, "ok"))
        try:
            await h.push("Nur über Home Assistant", "Jarvis")
        finally:
            h.push_ha = ha
        await angekommen()
    lauf(nur_ha())
    h._secrets_load = sek
    check(gezeigt() == ["meldungen"] and h._rund_meldungen()[0]["text"] == "Nur über Home Assistant", "Push über Home Assistant: auch am Display")
    ruhig()
    lauf(kommt(lambda: h.emit("alarm", {"id": 1, "level": "orange", "source": "Test", "text": "Rauch im Keller"})))
    check(gezeigt() == ["meldungen"] and h._rund_meldungen()[0]["art"] == "alarm", "Alarm kommt auch ins Bild")
    ruhig()
    lauf(kommt(lambda: h.emit("ring", {"id": 77, "kind": "reminder", "text": "Tabletten", "device": "rund-" + g.id}), lambda: h.push_app("Tabletten", "Jarvis Erinnerung", kind="erinnerung")))
    check("meldungen" not in gezeigt() and g.klingelt, "Erinnerung klingelt schon: nicht noch einmal als Meldung " + str(gezeigt()))
    lauf(g.klingel_aus())
    lauf(g.puls())
    check("meldungen" not in gezeigt(), "… auch nicht nach dem Klingeln")
    # Meldungen kommen sicher an (Sven 30.12.: „Benachrichtigungen kommen dort nicht wirklich an“)
    def takt_mit(nr, seite_="uhr"):
        return c.get(T3.replace("a=0", f"a={nr}") + f"&seite={seite_}", headers=K2).json()

    def holt_bild():  # das Gerät lädt das Bild der Meldung
        v = next(e["v"] for e in g.seiten if e["id"] == "meldungen")
        return c.get("/j/rund/bild?v=" + v, headers=K2).status_code
    spur = lambda t: next((w for m in h._meld_liste() if m["text"] == t for w in m["wege"] if w["ziel"] == "rund"), {})  # noqa: E731
    ruhig()
    lauf(kommt(lambda: h.push_app("Langsames WLAN", "Jarvis")))
    g.meldung["seit"] -= 30  # das Gerät hat 30 Sekunden lang noch nichts abgeholt
    lauf(g.puls())
    check(g.meldung and gezeigt()[-1] == "meldungen" and spur("Langsames WLAN").get("stand") == "wartet", "Noch nicht angekommen: die Meldung bleibt und wird nicht weggeräumt")
    check(len(gezeigt()) == 2, "… und wird noch einmal geschickt " + str(gezeigt()))
    n = len(gezeigt())
    lauf(g.puls())
    check(len(gezeigt()) == n, "… aber nicht jede Sekunde")
    check(holt_bild() == 200 and g.meldung["da"] and g.meldung["bis"] - time.time() > 18, "Die Anzeigezeit läuft erst, wenn das Bild am Gerät ist")
    check(spur("Langsames WLAN").get("stand") == "gezeigt", "Zustellung: gezeigt " + str(spur("Langsames WLAN")))
    check(g.vorgaben()["zurueck"] == 0, "Solange die Meldung steht, springt das Gerät nicht von selbst zur Uhr")
    ruhig()
    g.gesehen = time.time() - 300
    lauf(kommt(lambda: h.push_app("Kam ohne WLAN", "Jarvis")))
    check(not gezeigt() and spur("Kam ohne WLAN").get("stand") == "wartet" and "verbunden" in spur("Kam ohne WLAN")["grund"], "Display weg: die Meldung wartet " + str(spur("Kam ohne WLAN")))
    c.get(T3, headers=K2)
    lauf(frei_werden())
    lauf(g.puls())
    check(gezeigt() == ["meldungen"], f"… und kommt, sobald es wieder da ist {gezeigt()} wartet={len(g.wartet)} frei={g.frei()} online={g.online()} meldung={g.meldung}")
    ruhig()
    lauf(kommt(lambda: h.push_app("Erste", "Jarvis"), lambda: h.push_app("Zweite", "Jarvis")))
    erste = g.offen["arg"]
    holt_bild()
    g.meldung["da"] -= 9
    lauf(g.puls())
    check(g.offen["arg"] != erste and gezeigt() == ["meldungen", "meldungen"], "Zwei kurz nacheinander: beide kommen, eine nach der anderen")
    ruhig()
    malt = []
    alle_z = h._rund().alle_zeichnen

    async def merkt(frisch=False):
        malt.append(frisch)
    h._rund().alle_zeichnen = merkt
    lauf(kommt(lambda: h.push_app("Ohne Umweg", "Jarvis")))
    h._rund().alle_zeichnen = alle_z
    check(True not in malt, "Eine Meldung wartet nicht auf Wetter, Kalender und Home Assistant")
    ruhig()
    h.meld_art("mail", "rund", False)
    lauf(kommt(lambda: h.push_app("Neue Mail", "Jarvis", kind="mail")))
    check(not gezeigt() and not ringe() and "Art" in spur("Neue Mail").get("grund", ""), "Art nur für das Display aus: steht in der Liste, mit Grund")
    h.meld_art("mail", "rund", True)
    ruhig()
    stelle({"meldung_dauer": 60, "meldung_ton": "sanft"})
    lauf(kommt(lambda: h.push_app("Mit Ton", "Jarvis")))
    holt_bild()
    check(55 < g.meldung["bis"] - time.time() < 62 and any(x["was"] == "ton" for x in g.auftraege), "Anzeigedauer und Ton einstellbar")
    stelle({"meldung_dauer": 20, "meldung_ton": "aus"})
    ruhig()
    g.z["dnd"] = True
    lauf(kommt(lambda: h.push_app("Psst", "Jarvis")))
    check("Nicht stören" in spur("Psst")["grund"], "Grund: Nicht stören")
    r = c.post("/j/meldungen", auth=AUTH, json={"aktion": "test", "ziel": "rund"}).json()
    lauf(asyncio.sleep(0.8))
    check("Nicht stören" in r.get("meldung", "") + r.get("fehler", ""), "Test sagt, warum nichts kommt " + str(r))
    g.z["dnd"] = False
    # Seite Benachrichtigungen
    meld = lambda **b: c.post("/j/meldungen", auth=AUTH, json=b).json()  # noqa: E731
    stand = lambda: c.get("/j/meldungen", auth=AUTH).json()  # noqa: E731
    ziel = lambda z: next(x for x in stand()["ziele"] if x["id"] == z)  # noqa: E731
    check(c.get("/j/meldungen").status_code in (401, 403), "Benachrichtigungen nur mit Anmeldung")
    ruhig()
    meld(aktion="setzen", ziel="rund", feld="dnd", wert=True)
    lauf(kommt(lambda: h.push_app("Fenster offen", "Jarvis")))
    m = next(m for m in stand()["liste"] if m["text"] == "Fenster offen")
    w = next(w for w in m["wege"] if w["ziel"] == "rund")
    check(w["stand"] == "liste" and w["beheben"]["l"] == "Nicht stören aus" and ziel("rund")["dnd"], "Verlauf nennt den Grund und bietet die Behebung an")
    meld(**w["beheben"]["tun"])
    check(not g.z["dnd"], "Behebung wirkt")
    meld(aktion="setzen", ziel="rund", feld="dauer", wert=45)
    check(h.spot_ansicht_get("rund")["ansicht"]["meldung_dauer"] == 45 and "fehler" in meld(aktion="setzen", ziel="rund", feld="ton", wert="quatsch"), "Einstellungen je Gerät, Unsinn abgelehnt")
    meld(aktion="setzen", ziel="rund", feld="dauer", wert=20)
    meld(aktion="art", art="mail", ziel="handy", an=False)
    n = h._push_state["seq"]
    h.push_app("Mail nur daheim", "Jarvis", kind="mail")
    h.push_app("Für alle", "Jarvis")
    j = c.get(f"/j/push/wait?since={n}&wait=0", auth=AUTH, headers={"X-Jarvis-Device": "handy1"}).json()
    check([x["text"] for x in j["items"]] == ["Für alle"], "Art für das Handy aus: das Handy bekommt sie nicht " + str(j["items"]))
    c.get(f"/j/push/wait?since={j['last']}&wait=0", auth=AUTH, headers={"X-Jarvis-Device": "handy1"})
    st = {m["text"]: {w["ziel"]: w["stand"] for w in m["wege"]} for m in stand()["liste"]}
    check(st["Für alle"]["handy"] == "gezeigt" and st["Mail nur daheim"]["handy"] == "liste", "Handy: angekommen oder nur in der Liste " + str(st))
    meld(aktion="art", art="mail", ziel="handy", an=True)
    meld(aktion="art_ueberall", art="mail", an=False)
    check(all("mail" in z["aus"] for z in stand()["ziele"]), "Art überall aus")
    meld(aktion="art_ueberall", art="mail", an=True)
    h._secrets_save({**h._secrets_load(), "push_k_kamera": False})
    lauf(h.push("Bewegung im Garten", "Jarvis Kamera", kind="kamera"))
    m = next(m for m in stand()["liste"] if m["text"] == "Bewegung im Garten")
    check(m["wege"][0]["beheben"]["tun"]["aktion"] == "art_ueberall", "Auch gar nicht erst Gemeldetes steht im Verlauf")
    meld(aktion="art", art="kamera", ziel="rund", an=True)
    check("kamera" not in ziel("rund")["aus"] and "kamera" in ziel("handy")["aus"] and next(a for a in stand()["arten"] if a["id"] == "kamera")["an"], "War sie überall aus, geht sie nur dort wieder an")
    meld(aktion="art_ueberall", art="kamera", an=True)
    check(meld(aktion="hier", geraet="spot").get("ok") and ziel("spot")["zeigen"], "Echo Spot meldet sich und steht auf der Seite")
    lauf(kommt(lambda: h.push_app("Auch am Echo", "Jarvis")))
    meld(aktion="hier", geraet="spot", text="Auch am Echo")
    check(next(w for m in stand()["liste"] if m["text"] == "Auch am Echo" for w in m["wege"] if w["ziel"] == "spot")["stand"] == "gezeigt", "Echo bestätigt die Anzeige")
    m = next(m for m in stand()["liste"] if m["text"] == "Auch am Echo")
    meld(aktion="weg", id=m["id"])
    check(next(x for x in stand()["liste"] if x["id"] == m["id"])["weg"] and m["id"] not in [x["id"] for x in h._rund_meldungen()], "Ausblenden gilt auch am Display")
    meld(aktion="holen")
    T = h.TOOLS["benachrichtigungen_einstellen"]["fn"]
    r = lauf(T({"was": "art", "art": "Mails", "geraet": "rund", "wert": "aus"}, {}))
    check("mail" in ziel("rund")["aus"], "Sprache: Mails nicht mehr am Display " + str(r))
    lauf(T({"was": "art", "art": "mail", "geraet": "rund", "wert": "an"}, {}))
    r = lauf(T({"was": "ruhezeit", "wert": "22:30 bis 6"}, {}))
    check(stand()["allgemein"]["quiet_from"] == "22:30" and stand()["allgemein"]["quiet_to"] == "6", "Sprache: Ruhezeit " + str(r))
    lauf(T({"was": "ruhezeit", "wert": "aus"}, {}))
    check(lauf(T({"was": "oeffnen"}, {}))["_client"]["meld"]["open"] and lauf(T({"was": "warum"}, {}))["letzte"], "Sprache: öffnen und warum")
    h._kv_set("meld_geraete", {})
    h._in_quiet, h._ha_ready = ruhe_vorher, bereit
    ruhig()

    # Sven (30.12.): „entferne das selbständige Seitenwechseln überall“. Kurzes darf groß kommen, danach ist die Seite von vorher wieder da
    check(g.vorgaben()["zurueck"] == 0 and not {"zurueck_sek", "karussell_sek", "seiten_bleiben"} & (set(h.RUND_SCHEMA) | set(h.SPOT_SCHEMA)), "Display geht nie von selbst zur Uhr, Einstellungen dafür sind weg")
    lauf(g.oeffnen("timer"))
    g.info["seite"], g.offen["seit"] = "timer", 0
    lauf(g.puls())
    check(g.offen and g.offen["id"] == "timer", "Offene Seite bleibt offen")
    ruhig()
    g.info["seite"] = "wetter"
    lauf(kommt(lambda: h.emit("ring", {"id": 78, "kind": "reminder", "text": "Tee", "device": "rund-" + g.id})))
    lauf(g.klingel_aus())
    check(gezeigt()[-1] == "wetter", "Nach dem Klingeln: Seite von vorher, auch eine feste " + str(gezeigt()))
    ruhig()

    # Startseite selbst gestalten (Sven 30.12.)
    st = c.get("/j/rund/start", auth=AUTH).json()
    check(len(st["arten"]) >= 20 and all(set(x) == {"name", "gruppe", "wert", "tippen"} for x in st["arten"].values()), "Startseite: Elemente für den Editor")
    alle = [{"art": k, "x": 60 + i * 37 % 350, "y": 40 + i * 53 % 380, "w": {"ha": "light.flur", "text": "Hallo", "zone": "Oma=Europe/Rome", "countdown": "24.12.2099 Fest"}.get(st["arten"][k]["wert"], "")} for i, k in enumerate(st["arten"])]
    for teil in (*(alle[i:i + 20] for i in range(0, len(alle), 20)), *(v["felder"] for v in st["vorlagen"].values())):
        for nacht in (False, True):
            e = c.post("/j/rund/start", auth=AUTH, json={"felder": teil, "nacht": nacht}).json()
            if not e.get("bild", "").startswith("data:image/png") or (not nacht and [k[0] for k in e["kisten"]] != list(range(len(teil)))):
                check(False, "Entwurf malen " + str(teil)[:200])
    # viele Vorlagen (Sven 30.12.): Vorschaubild, eigenes Aussehen, alles passt in die Grenzen
    vo = st["vorlagen"]
    check(len(vo) >= 50 and len({v["gruppe"] for v in vo.values()}) >= 8 and len({v["name"] for v in vo.values()}) == len(vo), f"Startseite: {len(vo)} Vorlagen in Gruppen")
    check(len({json.dumps([v["felder"], v["look"]], sort_keys=True) for v in vo.values()}) == len(vo), "Keine zwei gleichen Vorlagen")
    bilder = {k: c.get("/j/rund/start/vorlage.png?v=" + k, auth=AUTH) for k in vo}
    check(all(b.status_code == 200 and b.content[:4] == b"\x89PNG" for b in bilder.values()) and len({b.content for b in bilder.values()}) == len(vo), "Jede Vorlage hat ihr eigenes Vorschaubild")
    check(c.get("/j/rund/start/vorlage.png?v=quatsch", auth=AUTH).status_code == 404, "Unbekannte Vorlage")
    for k, v in vo.items():
        z = c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "ansicht": {"eigen_an": True, "eigen": v["felder"], "eigen_look": v["look"]}}).json()["ansicht"]
        if z["eigen"] != v["felder"] or z["eigen_look"] != v["look"]:
            check(False, f"Vorlage {k} kommt nicht unverändert an: {z['eigen_look']} {v['look']}")
        lauf(g.zeichnen(True))
        if len(seite(c.get(T3, headers=K2).json(), "uhr")["f"]) > 14:
            check(False, f"Vorlage {k}: zu viele Tippflächen")
    z = c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "ansicht": {"eigen_look": {"hintergrund": "sterne", "farbe": "rot", "boese": 1, "schrift": "../x"}}}).json()["ansicht"]
    check(z["eigen_look"] == {"hintergrund": "sterne"}, "Aussehen der Startseite: nur Gültiges " + str(z["eigen_look"]))
    war = z["hintergrund"]
    z = c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "ansicht": {"hintergrund": "nebel" if war != "nebel" else "waben"}}).json()["ansicht"]
    check("hintergrund" not in z["eigen_look"], "Hintergrund am Zifferblatt geändert: gilt auch für die Startseite")
    # Im Nachtmodus (22 bis 7 Uhr) zeigt das Display nur die Uhr ohne Tippflächen: für diese Prüfung aus, danach wie vorher
    nacht_war = h.spot_ansicht_get("rund")["ansicht"]["nacht"]
    c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "ansicht": {"nacht": False}})
    s = c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "ansicht": {"eigen_an": True, "eigen": [{"art": "boese"}, 5, {"art": "uhr", "x": 9999, "y": "x", "g": 1, "f": "rot", "t": "loeschen"},
        {"art": "ha", "x": 233, "y": 300, "w": "light.flur"}, {"art": "ha", "x": 100, "y": 300, "w": "../etc"}, {"art": "knopf", "x": 233, "y": 400, "t": "licht"}]}}).json()["ansicht"]["eigen"]
    check([e["art"] for e in s] == ["uhr", "ha", "ha", "knopf"] and s[0] == {"art": "uhr", "x": 456, "y": 233, "g": 25, "f": "", "w": "", "t": ""} and s[2]["w"] == "", "Startseite: nur Gültiges wird gespeichert " + str(s))
    lauf(g.zeichnen(True))
    u = seite(c.get(T3, headers=K2).json(), "uhr")
    check([f[4] for f in u["f"]].count("ha:light.flur") == 1 and "auf:licht" in str(u["f"]) + str([f[4] for f in u["f"]]).replace("seite:licht", "auf:licht"), "Startseite am Display: Lampe und Knopf antippbar " + str(u["f"]))
    c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "ansicht": {"nacht": nacht_war}})
    geschaltet.clear()
    tipp3("ha:light.flur")
    check(geschaltet, "Lampe auf der Startseite schaltet")
    c.post("/j/spot/ansicht", auth=AUTH, json={"geraet": "rund", "vorlage": next(iter(h.RUND_VORLAGEN))})
    a = h.spot_ansicht_get("rund")["ansicht"]
    check(not a["eigen_an"] and len(a["eigen"]) == 4, "Vorlage: normales Zifferblatt, die eigene Startseite bleibt gespeichert")
    sag = lambda **k: lauf(tool("rund_startseite", **k))  # noqa: E731
    r = sag(aktion="vorlage", wert="Mein Tag")
    check("Mein Tag" in r["meldung"] and h.spot_ansicht_get("rund")["ansicht"]["eigen_an"], "Sprache: Vorlage")
    r = sag(aktion="vorlage", wert="mondnacht")
    check("Mondnacht" in r["meldung"] and h.spot_ansicht_get("rund")["ansicht"]["eigen_look"], "Sprache: Vorlage mit eigenem Aussehen " + str(r))
    sag(aktion="vorlage", wert="Mein Tag")
    r = [sag(aktion="dazu", element="Regen", platz="unten rechts"), sag(aktion="aendern", element="uhr", groesse="größer", farbe="#ff0000"), sag(aktion="weg", element="termine"), sag(aktion="dazu", element="knopf", wert="licht aus")]
    e = {x["art"]: x for x in h.spot_ansicht_get("rund")["ansicht"]["eigen"]}
    check((e["regen"]["x"], e["regen"]["y"]) == (326, 354) and e["uhr"]["g"] == 100 and e["uhr"]["f"] == "#ff0000" and "termine" not in e and e["knopf"]["t"] == "licht_aus", "Sprache: dazu, ändern, weg " + str(r))
    check(all("fehler" in x for x in (sag(aktion="dazu", element="quatsch"), sag(aktion="dazu", element="text"), sag(aktion="weg", element="mond"), sag(aktion="dazu", element="ha", wert="gibt es nicht"))), "Sprache: klare Fehler")
    check(sag(aktion="designer")["_client"]["spot"]["tab"] == "startseite" and "Regen" in sag(aktion="zeigen")["meldung"] and not sag(aktion="aus").get("fehler"), "Sprache: öffnen, aufzählen, aus")
    check(not h.spot_ansicht_get("rund")["ansicht"]["eigen_an"], "Sprache: aus")
    ruhig()

    # Seite Cluster (Sven 30.12.): Übersicht wie Server, Geräte, Mitrechnen schalten
    h._clu_cfg_geraet("pc-test", name="Gaming-PC", art="pc", an=True, anteil=50)
    h._clu_helfer["pc-test"] = {"id": "pc-test", "name": "Gaming-PC", "t": time.time() + 3600, "tempo": {}, "zahl": {"n": 7}, "ev": asyncio.Event(), "annehmen": {}, "status": {
        "an": True, "zustand": "rechnet", "cpu": 61, "kerne": 16, "ram_gb": 32, "ram_belegt_gb": 14, "disk_gb": 900, "disk_belegt_gb": 300, "gpus": [{"name": "NVIDIA GeForce RTX 4080"}], "gpu": 88}}
    tipp3("auf:cluster")
    u = seite(c.get(T3, headers=K2).json(), "cluster")
    check(u and "x:cluster:alle" in str(u["f"]) and "auf:cluster:1" in str(u["f"]), "Cluster-Seite öffnet sich " + str(u and u["f"]))
    k = h._rund().APPS.kurz("pc-test")
    tipp3("auf:cluster:1")
    u = seite(c.get(T3, headers=K2).json(), "cluster")
    check(f"auf:cluster:{k}" in str(u["f"]), "Cluster: Gerät in der Liste " + str(u["f"]))
    tipp3(f"auf:cluster:{k}")
    tipp3(f"x:cluster:mehr:{k}")
    tipp3(f"x:cluster:um:{k}")
    e = h.clu_cfg()["geraete"]["pc-test"]
    check(e["anteil"] == 60 and e["an"] is False, "Cluster: Anteil und Mitrechnen am Display " + str(e))
    tipp3("x:cluster:alle")
    check(h.clu_cfg()["an"] is False, "Cluster aus")
    tipp3("x:cluster:alle")
    check(h.clu_cfg()["an"] is True, "Cluster wieder an")
    h.clu_vergessen("pc-test")
    h._clu_helfer.pop("pc-test")
    ruhig()

    # eine Liste, die fest neben der Uhr liegt, lässt sich auch blättern
    for i in range(12):
        h.note_add("task", f"Aufgabe {i}")
    g.offen = None
    stelle({"seiten": ["wetter", "aufgaben"]})
    lauf(g.zeichnen(True))
    e = seite(c.get(T3, headers=K2).json(), "aufgaben")
    t = tipp3(e["hoch"])
    check(e["hoch"] == "x:v:aufgaben" and seite(t, "aufgaben")["v"] != e["v"] and g.arg_von("aufgaben") == "1" and not g.offen, "Feste Seite blättert")

    # Ort: Nuthetal, außer die WLANs ringsum sagen etwas anderes. Der Ort vom Handy gilt hier nicht.
    h._kv_set("location", {"lat": 53.55, "lon": 9.99, "label": "Hamburg", "t": time.time()})
    netz = {"antwort": {"location": {"lat": 48.137, "lng": 11.575}, "accuracy": 40}, "gefragt": []}

    class Beacon:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def post(self, url, json=None):
            netz["gefragt"].append(json)
            return types.SimpleNamespace(status_code=200 if netz["antwort"] else 404, json=lambda: netz["antwort"])

    async def platz(lat, lon):
        return "München, Deutschland"

    async def wetter_da(loc=None):
        return {**await wetter(), "place": (loc or h._standort())["label"]}
    echt = h.httpx.AsyncClient, h._geo_place, h._widget_weather
    h.httpx.AsyncClient, h._geo_place, h._widget_weather = Beacon, platz, wetter_da

    def funk(ende, **antwort):
        netz["antwort"] = antwort
        lauf(g.ereignis("funk", "", 0, {"text": f"a0b1c2d3e4{ende},-50,6;a4b1c2d3e5{ende},-60,11;a2b1c2d3e6{ende},-40,1;kaputt"}))
        return g.hier(lauf(h._rund().daten(True)))["wetter"]["place"]
    beruehrt = g.beruehrt
    check(g.hier(lauf(h._rund().daten(True)))["wetter"]["place"] == "Nuthetal", "Wetter am Display: Nuthetal, nicht der Ort vom Handy")
    fern = {"location": {"lat": 48.137, "lng": 11.575}}
    check(funk("01", **fern, accuracy=40).startswith("München") and g.bericht()["ort"].startswith("München") and g.beruehrt == beruehrt, "Ort aus den WLANs ringsum")
    check(len(netz["gefragt"][0]["wifiAccessPoints"]) == 2 and netz["gefragt"][0]["fallbacks"]["ipf"] is False, "Gefragt wird nur mit festen Routern, nie nach der Internet-Adresse")
    check(funk("02", **fern, accuracy=30000) == "Nuthetal", "Zu ungenau: Nuthetal")
    funk("01", **fern, accuracy=40)
    check(funk("03", **fern, accuracy=40, fallback="ipf") == "Nuthetal", "Aus der Internet-Adresse geschätzt: Nuthetal")
    funk("01", **fern, accuracy=40)
    check(funk("04") == "Nuthetal" and not g.g["ort"], "WLANs unbekannt: wieder Nuthetal")
    check(funk("05", location={"lat": 52.36, "lng": 13.11}, accuracy=30) == "Nuthetal", "Zu Hause: Nuthetal")
    h.httpx.AsyncClient, h._geo_place, h._widget_weather = echt
    h._rund().vergessen()

    # Tastatur am Gerät
    check(any(f[4] == "tipp:aufgaben:Neue Aufgabe" for f in e["f"]), "Knopf + Neu")
    tipp3("aufgaben", "eingabe", text="  Reifen   wechseln ")
    check(h._q("SELECT id FROM notes WHERE kind='task' AND text='Reifen wechseln'"), "Getippte Aufgabe")
    tipp3("notizen", "eingabe", text="Code ist 12")
    check(h._q("SELECT id FROM notes WHERE kind='note' AND text='Code ist 12'"), "Getippte Notiz")
    tipp3("timer", "eingabe", text="7")
    it = h._q("SELECT * FROM items WHERE kind='timer' AND state='active' ORDER BY id DESC", one=True)
    check(it and 410 < it["due"] - time.time() <= 420, "Getippte Timer-Zeit")
    tipp3("zaehler", "eingabe", text="42")
    check(g.g["zaehler"] == 42, "Getippter Zählerstand")
    tipp3("zaehler", "eingabe", text="abc")
    check(g.g["zaehler"] == 42 and "nicht geklappt" in sagt(), "Unsinn beim Zähler ändert nichts")
    tipp3("frage", "eingabe", text="Wie spät ist es?")
    check(fragen[-1][0] == "Wie spät ist es?", "Getippte Frage an Jarvis")
    alt = g.name
    tipp3("name", "eingabe", text="Nachttisch")
    check(g.name == "Nachttisch", "Name am Gerät geändert")
    lauf(g.einstellen({"name": alt}))
    c.get(T2, headers=K2)
    tipp("tipp:frage")
    check("neue Firmware" in sagt(), "Alte Firmware: sagt, was fehlt")

    # WLANs: Liste kommt vom Gerät, Passwörter bleiben dort
    r = c.post("/j/rund", auth=AUTH, json={"aktion": "wlan_neu", "id": MAC, "ssid": "Garten", "passwort": "geheim-1234"}).json()
    check("Firmware" in r.get("fehler", ""), "WLAN: alte Firmware wird abgelehnt")
    tipp3("", "netze", netze=["Heim"], an="Heim")
    check(g.bericht()["netze"] == ["Heim"] and g.bericht()["wlan_an"] == "Heim", "WLANs stehen im Fenster")
    check("letzte WLAN" in c.post("/j/rund", auth=AUTH, json={"aktion": "wlan_weg", "id": MAC, "ssid": "Heim"}).json()["fehler"], "Das letzte WLAN bleibt")
    check("8 bis 63" in c.post("/j/rund", auth=AUTH, json={"aktion": "wlan_neu", "id": MAC, "ssid": "Garten", "passwort": "kurz"}).json()["fehler"], "Zu kurzes Passwort")
    r = c.post("/j/rund", auth=AUTH, json={"aktion": "wlan_neu", "id": MAC, "ssid": "Garten", "passwort": "geheim-1234"})
    x = g.auftraege[-1]
    check(x["was"] == "wlan_neu" and x["ssid"] == "Garten" and x["pw"] == "geheim-1234" and "geheim" not in r.text, "WLAN geht ans Display, das Passwort nicht zurück")
    check("geheim" not in json.dumps(h._kv_get("rund_geraete")) + json.dumps(g.bericht()), "Passwort steht nirgends auf dem Server")
    check("fehler" not in lauf(tool("rund_machen", aktion="zeigen", seite="wlan")) and g.auftraege[-1]["was"] == "wlan_zeigen", "Sprache: WLANs am Display zeigen")
    h._q("UPDATE items SET state='done' WHERE state='active'")
    g.offen = None

    # Firmware von selbst: nur nachts, nur unbenutzt, nur neuer, höchstens zweimal, abschaltbar
    def runde(stunde):
        g.update_ab, g.gesehen = 0, time.time()
        return lauf(h._rund_auto_runde(h._dt.datetime.now(h._tz()).replace(hour=stunde, minute=10)))
    g.app["stoppuhr"].update(ab=0)
    h._q("UPDATE items SET state='done' WHERE state='active'")
    g.info["fw"], g.beruehrt = "2.0.1", time.time() - 7200
    check(not runde(14), "Update von selbst: tagsüber nie")
    g.beruehrt = time.time() - 60
    check(not runde(3), "Update von selbst: nicht, wenn gerade benutzt")
    g.beruehrt = time.time() - 7200
    stelle({"firmware_auto": False})
    check(not runde(3), "Update von selbst: abschaltbar")
    stelle({"firmware_auto": True})
    g.info["fw"] = "2.0.2"
    check(not runde(3), "Update von selbst: nicht ohne neue Version")
    g.info["fw"] = "2.0.1"
    check(runde(3) and any(x["was"] == "update" for x in g.auftraege), "Update von selbst: nachts, wenn niemand das Display benutzt")
    runde(3)
    check(not runde(3), "Update von selbst: nach zwei Versuchen bleibt die alte Firmware")
    h.ha_req, h.ha_states = ha_req, ha_states
    r = c.post("/j/rund", auth=AUTH, json={"aktion": "entfernen", "id": MAC}).json()
    check("entfernt" in r["meldung"] and c.get("/j/rund/takt", headers=K2).status_code == 401, "Entfernt: Display kommt nicht mehr rein")

print("== 4. Firmware passt zum Server")
fw = ROOT / "rund-firmware" / "jarvis-rund"
if fw.is_dir():
    cpp = "".join(f.read_text(encoding="utf-8") for f in fw.glob("*.*") if f.suffix in (".cpp", ".ino", ".h") and f.name != "schrift.h")
    for p in ("takt", "bild", "ereignis", "sprich", "antwort", "ton", "firmware"):
        check(f"/j/rund/{p}" in cpp and f"/j/rund/{p}" in h.PUBLIC_PATHS, f"Weg /j/rund/{p} auf beiden Seiten")
    m = h._rund()
    g = m.Geraet("x", {})
    v = g.vorgaben()
    fehlt = [k for k in (*v, *v["ring"]) if f'"{k}"' not in cpp]
    check(not fehlt, f"Firmware liest jede Vorgabe {fehlt}")
    par = (fw / "partitions.csv").read_text()
    check(re.search(r"app0,.*0x10000,\s*0x400000", par) and re.search(r"nvs,.*0x9000,\s*0x5000", par), "Aufteilung passt zu dem, was beim Neuflashen erhalten bleibt")
check(not h._teil_server("rund-firmware/jarvis-rund/netz.cpp") and h._teil_server("server/hud/assets/jarvis_rund.py"), "Firmware-Quellen lösen kein Server-Update aus")

print()
shutil.rmtree(tmp, ignore_errors=True)
print("FEHLER: " + "; ".join(fehler) if fehler else "Alles ok")
sys.stdout.flush()
os._exit(1 if fehler else 0)
