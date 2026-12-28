"""Echo Spot mit TECHO5 ohne Handarbeit einrichten (Sven 24.12.: „WLAN bitte auch bei TECHO5 automatisch eintragen so wie
alles andere bitte auch“), ohne Echo und ohne Home Assistant:

- nachgebautes Home Assistant (REST: ESPHome-Anmeldung mit Schlüssel, Template, Zustände, Dienste)
- nachgebaute TECHO5-Setup-Seite (Einlass nur über „Let in from Home Assistant“, Formulare wie in echod/internal/feature/setup,
  Token-Prüfung, Add-on des Eigentümers: Eintrag ansehen -> Haken -> installieren -> Einstellungen)

Geprüft wird der ganze Ablauf von _t5_einrichten: HA-Anmeldung, Einlass, Add-on, Einstellungen, Uhr/Hintergrund/Sprache auf Jarvis.

Aufruf: python tests/techo5_einrichten_test.py
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
fehler: list[str] = []


def ok(b, msg):
    print(("OK   " if b else "FEHL ") + msg)
    if not b:
        fehler.append(msg)


KEY = "A" * 43 + "="
EINTRAG = "https://github.com/Kirakodo/Jarvis_AMP/releases/download/techo5-addon/eintrag.json"
SPOT = {"in": False, "waiting": "", "seen": "", "installed": False, "settings": {}, "done": False, "tokenfehler": 0}
HA = {"flow": [], "dienste": [], "angemeldet": False, "optionen": {}}


class Spot(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _tok(self):
        c = self.headers.get("Cookie") or ""
        return next((x.split("=", 1)[1] for x in c.split("; ") if x.startswith("techo5_setup=")), "")

    def _form(self):
        n = int(self.headers.get("Content-Length") or 0)
        return {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()}

    def _html(self, body, code=200):
        b = ("<!doctype html><html><body>" + body + "</body></html>").encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _drin(self):
        return SPOT["in"] and self._tok() == "tok123"

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == "/setup/state":
            b = json.dumps({"in": self._drin(), "waiting": bool(SPOT["waiting"])}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b)
            return
        if u.path != "/setup":
            return self._html("nein", 404)
        if not self._drin():
            return self._html('<form method="post" action="/setup/wait"><button>Ask to be let in</button></form>')
        t = self._tok()
        top = f'<form method="post" action="/setup/done"><input type="hidden" name="token" value="{t}"><button>Done</button></form>'
        teile = [top]
        if SPOT["installed"] and q.get("addon") == ["jarvis"]:
            s = SPOT["settings"]
            teile.append(f'<details><summary>Its settings</summary><form method="post" action="/setup/save">'
                         f'<input type="hidden" name="token" value="{t}"><input type="hidden" name="what" value="addon-settings">'
                         f'<input type="hidden" name="id" value="jarvis">'
                         f'<p><label>Jarvis-Adresse <input type="text" name="set_server" value="{s.get("server", "")}"></label></p>'
                         f'<p><label>Passwort <input type="password" name="secret_passwort" value="" placeholder="Not set"></label></p>'
                         f'<p><label>Fingerabdruck <input type="text" name="set_fingerabdruck" value=""></label></p>'
                         f'<p><label>Name <input type="text" name="set_name" value=""></label></p>'
                         f'<p><button type="submit">Save</button> <button type="submit" name="test" value="yes">Test</button></p></form></details>')
        elif not SPOT["installed"] and SPOT["seen"]:
            teile.append(f'<form method="post" action="/setup/save"><input type="hidden" name="token" value="{t}">'
                         f'<input type="hidden" name="what" value="addon-own-install"><input type="hidden" name="shown" value="abc123">'
                         f'<label><input type="checkbox" name="understood" value="yes" required> I understand</label>'
                         f'<button type="submit">Install</button></form>'
                         f'<form method="post" action="/setup/save"><input type="hidden" name="token" value="{t}">'
                         f'<input type="hidden" name="what" value="addon-own-forget"><button>Forget</button></form>')
        elif not SPOT["installed"]:
            teile.append(f'<form method="post" action="/setup/save"><input type="hidden" name="token" value="{t}">'
                         f'<input type="hidden" name="what" value="addon-own-look">'
                         f'<input type="url" name="url" value="" placeholder="https://…/entry.json"><button>Look at it</button></form>')
        # anderes Formular davor, mit Auswahl: darf nicht verwechselt werden
        teile.insert(1, f'<form method="post" action="/setup/save"><input type="hidden" name="token" value="{t}">'
                        f'<input type="hidden" name="what" value="screen"><select name="clockstyle"><option value="0">Classic</option>'
                        f'<option value="1" selected>Big</option></select></form>')
        return self._html("".join(teile))

    def do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        f = self._form()
        if u.path == "/setup/wait":
            SPOT["waiting"] = "tok123"
            self.send_response(303)
            self.send_header("Set-Cookie", "techo5_setup=tok123; Path=/; HttpOnly; SameSite=Strict")
            self.send_header("Location", "/setup")
            self.end_headers()
            return
        if not self._drin():
            return self._html("not let in", 403)
        if f.get("token") != self._tok():
            SPOT["tokenfehler"] += 1
            return self._html("form not ours", 403)
        if u.path == "/setup/done":
            SPOT.update(done=True, **{"in": False})
            self.send_response(303)
            self.send_header("Location", "/setup")
            self.end_headers()
            return
        w = f.get("what")
        if w == "addon-own-look" and f.get("url") == EINTRAG:
            SPOT["seen"] = "abc123"
        elif w == "addon-own-install" and f.get("understood") == "yes" and f.get("shown") == "abc123":
            SPOT["installed"] = True
        elif w == "addon-settings" and f.get("id") == "jarvis" and not f.get("test"):
            SPOT["settings"] = {k.split("_", 1)[1]: v for k, v in f.items() if k.startswith(("set_", "secret_"))}
            SPOT["settings_raw"] = f
        self.send_response(303)
        self.send_header("Location", "/setup?saved=1")
        self.end_headers()


spot = ThreadingHTTPServer(("127.0.0.1", 0), Spot)
threading.Thread(target=spot.serve_forever, daemon=True).start()
SPOT_PORT = spot.server_address[1]
NODE = "echo"
# (Entität, Anzeigename in HA, Art). Wie TECHO5 sie meldet (ObjectID), dazu eine Falle: die Nacht-Uhr hat auch „Jarvis“.
ENTS_ID = [(f"switch.{NODE}_setup_page", "Echo Setup page", "setup_page"), (f"button.{NODE}_setup_let_in", "Echo Let in from Home Assistant", "let_in"),
           (f"select.{NODE}_screen_clock_style", "Echo Clock style", "clock_style"),
           (f"select.{NODE}_screen_night_clock_style", "Echo Night clock style", "nacht"),
           (f"select.{NODE}_screen_skin", "Echo Screen skin", "screen_skin"), (f"select.{NODE}_screen_turn_style", "Echo Turn screen", "turn_screen"),
           (f"select.{NODE}_assistant", "Echo Assistant", "assistant"), (f"sensor.{NODE}_wifi", "Echo Wi-Fi", "wifi")]
# Neuere HA bilden die Entitäts-ID aus dem Namen (und auf Deutsch): nur der Anzeigename passt dann
ENTS_NAME = [(f"switch.{NODE}_setup_page_2", "Echo Setup page", "setup_page"),
             (f"button.{NODE}_let_in_from_home_assistant", "Echo Let in from Home Assistant", "let_in"),
             (f"select.{NODE}_clock_style_2", "Echo Clock style", "clock_style"), (f"select.{NODE}_night_clock_style", "Echo Night clock style", "nacht"),
             (f"select.{NODE}_screen_skin_2", "Echo Screen skin", "screen_skin"), (f"select.{NODE}_turn_screen_2", "Echo Turn screen", "turn_screen"),
             (f"select.{NODE}_assistent", "Echo Assistent", "assistant")]
ENTS = list(ENTS_ID)
ART = {e: k for e, _n, k in ENTS_ID + ENTS_NAME}
OPTS = {"clock_style": ["Classic", "Big", "Jarvis (Add-on)"], "nacht": ["Dim", "Jarvis (Add-on)"], "screen_skin": ["Default", "Jarvis (Jarvis)"],
        "turn_screen": ["Full", "Jarvis"], "assistant": ["Home Assistant", "Jarvis"]}


class Ha(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, o, code=200):
        b = json.dumps(o).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if self.path == "/api/states":
            st = []
            for e, fn, k in ENTS:
                attrs = {"friendly_name": fn}
                if e.startswith("select."):
                    opts = OPTS[k]
                    attrs["options"] = opts
                    st.append({"entity_id": e, "state": HA["optionen"].get(e, opts[0]), "attributes": attrs})
                else:
                    st.append({"entity_id": e, "state": "on", "attributes": attrs})
            return self._json(st)
        if self.path == "/api/config/config_entries/flow":
            return self._json([])
        self._json({}, 404)

    def do_POST(self):
        if self.headers.get("Authorization") != "Bearer ha-test-token":
            return self._json({"message": "401"}, 401)
        b = self._body()
        p = self.path
        if p == "/api/config/config_entries/flow":
            HA["flow"].append(("start", b.get("handler")))
            return self._json({"type": "form", "flow_id": "f1", "step_id": "user"})
        if p == "/api/config/config_entries/flow/f1":
            HA["flow"].append(("schritt", b))
            if "host" in b:
                return self._json({"type": "form", "flow_id": "f1", "step_id": "encryption_key"})
            if b.get("noise_psk") == KEY:
                HA["angemeldet"] = True
                return self._json({"type": "create_entry", "flow_id": "f1", "title": "Echo"})
            return self._json({"type": "form", "flow_id": "f1", "step_id": "encryption_key", "errors": {"base": "invalid_psk"}})
        if p == "/api/template":
            rows = [[e, "Echo", f"http://127.0.0.1:{SPOT_PORT}", "dev1", fn] for e, fn, _k in ENTS] if HA["angemeldet"] else []
            rows.append(["switch.anderer_setup_page", "Küche", "http://10.0.0.9:8181", "dev2", "Küche Setup page"])
            return self._json(rows) if False else self._raw(json.dumps(rows))
        if p.startswith("/api/services/"):
            HA["dienste"].append((p[len("/api/services/"):], b))
            if p.endswith("button/press") and ART.get(b.get("entity_id")) == "let_in" and SPOT["waiting"]:
                SPOT["in"] = True
            if p.endswith("select/select_option"):
                HA["optionen"][b["entity_id"]] = b["option"]
            return self._json([])
        self._json({}, 404)

    def _raw(self, txt):
        b = txt.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


ha = ThreadingHTTPServer(("127.0.0.1", 0), Ha)
threading.Thread(target=ha.serve_forever, daemon=True).start()

# --- Jarvis laden ---
tmp = Path(tempfile.mkdtemp(prefix="t5-einrichten-"))
hud = tmp / "hud"
hud.mkdir()
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", hud / "hud_server.py")
shutil.copytree(ROOT / "server" / "hud" / "assets", hud / "assets")
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_SPOT_DIR"] = str(tmp / "spotdir")
os.environ["JARVIS_DATA_DIR"] = str(tmp / "data")
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402

s = h._secrets_load()
s.update(ha_url=f"http://127.0.0.1:{ha.server_address[1]}", ha_token="ha-test-token")
h._secrets_save(s)
ok(h._ha_ready(h._secrets_load()), "Test-HA eingetragen")
ser = "G070RQ139107005B"
kd = h._spot_dir() / "techo5-sicherung" / ser
kd.mkdir(parents=True, exist_ok=True)
(kd / "home-assistant.key").write_text(KEY + "\n", encoding="utf-8")
h.BACKEND_PASSWORD = "jarvis-pw"

# Formular-Leser: genau das richtige Formular, Werte wie ein Browser
f = h._t5_form('<form action="/setup/save"><input type="hidden" name="what" value="screen"><select name="x"><option value="a">A'
               '<option value="b" selected>B</select><input type="checkbox" name="c" value="yes" checked>'
               '<input type="checkbox" name="d" value="yes"><input type="submit" name="s" value="S"></form>', "screen")
ok(f and f["felder"] == {"what": "screen", "x": "b", "c": "yes"}, "Formular-Leser: Auswahl, Haken, kein Absenden-Knopf")
ok(h._t5_form("<form><input type=hidden name=what value=a></form>", "b") is None, "Formular-Leser: anderes Formular -> None")

job: dict = {}
logs: list[str] = []
a = {"name": "Echo", "url": "https://jarvis.example:8765", "fp": "ab" * 32, "_port": SPOT_PORT, "_warte": 0.01}
offen = h._t5_einrichten(job, lambda m, *x: logs.append(str(m)), a, "127.0.0.1", ser, 30, 99)
print("\n".join("   | " + x for x in logs))
ok(HA["angemeldet"] and ("schritt", {"host": "127.0.0.1", "port": 6053}) in HA["flow"], "HA: Echo als ESPHome-Gerät mit Adresse angemeldet")
ok(("schritt", {"noise_psk": KEY}) in HA["flow"], "HA: Schlüssel aus dem Umbau eingetragen")
ok(any(d[0] == "switch/turn_on" and d[1]["entity_id"] == f"switch.{NODE}_setup_page" for d in HA["dienste"]), "Setup-Seite über HA eingeschaltet")
ok(any(d[0] == "button/press" for d in HA["dienste"]), "Über HA hereingelassen („Let in from Home Assistant“)")
ok(not any("anderer" in str(d) for d in HA["dienste"]), "Nur der richtige Echo (nicht der in der Küche)")
ok(SPOT["installed"], "Jarvis-Add-on installiert (Eintrag angesehen, Haken, Install)")
st = SPOT["settings"]
ok(st.get("server") == a["url"] and st.get("passwort") == "jarvis-pw" and st.get("fingerabdruck") == a["fp"] and st.get("name") == "Echo",
   "Add-on eingestellt: Adresse, Passwort, Fingerabdruck, Name")
ok("test" not in SPOT.get("settings_raw", {}), "Einstellungen gespeichert, nicht nur getestet")
ok(SPOT["tokenfehler"] == 0, "Jedes Formular mit dem Token der Seite")
ok(SPOT["done"], "Setup-Seite danach mit Done verlassen")
ok(HA["optionen"] == {f"select.{NODE}_screen_clock_style": "Jarvis (Add-on)", f"select.{NODE}_screen_skin": "Jarvis (Jarvis)",
                      f"select.{NODE}_screen_turn_style": "Jarvis", f"select.{NODE}_assistant": "Jarvis"},
   "Uhr-Stil, Hintergrund, Sprech-Ansicht und Sprach-Assistent auf Jarvis")
ok(offen == [], f"Nichts mehr von Hand zu tun ({offen})")

# zweiter Lauf: alles schon da -> keine zweite Installation, Einstellungen bleiben
SPOT.update(done=False)
n_flow = len(HA["flow"])
offen2 = h._t5_einrichten({}, lambda m, *x: None, a, "127.0.0.1", ser, 30, 99)
ok(offen2 == [] and SPOT["done"], "Zweiter Lauf: läuft durch, nichts doppelt")

# Sven (25.12.): HA mit Entitäts-IDs aus dem Namen (Deutsch) und schon angemeldet (already_configured_updates)
ENTS[:] = ENTS_NAME
HA["optionen"].clear()
HA["dienste"].clear()
SPOT.update(done=False)
offen4 = h._t5_einrichten({}, lambda m, *x: None, a, "127.0.0.1", ser, 30, 99)
ok(offen4 == [] and SPOT["done"], f"IDs aus dem Namen: Echo gefunden, hereingelassen, eingerichtet ({offen4})")
ok(HA["optionen"] == {f"select.{NODE}_clock_style_2": "Jarvis (Add-on)", f"select.{NODE}_screen_skin_2": "Jarvis (Jarvis)",
                      f"select.{NODE}_turn_screen_2": "Jarvis", f"select.{NODE}_assistent": "Jarvis"},
   "IDs aus dem Namen: Uhr, Hintergrund, Sprech-Ansicht, Assistent auf Jarvis, Nacht-Uhr bleibt")
ENTS[:] = ENTS_ID

# Sven (25.12.): „Echo vom Handy aus einrichten, weil mein PC aus ist“, „separaten Button“: der Server macht es übers Heimnetz.
# Nachgebaute Brücke (Home Assistant, lan_http wie in bruecke.py: keine Weiterleitung, Köpfe, Body als base64).
import asyncio
import base64
import http.client
import time

BRUECKE = {"rufe": [], "tot": 0}


def _bruecke(q):
    u = urllib.parse.urlsplit(q["url"])
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    try:
        c.request(q["methode"], u.path + ("?" + u.query if u.query else ""), base64.b64decode(q["body_b64"]) if q.get("body_b64") else None, q["headers"])
        r = c.getresponse()
        return {"status": r.status, "headers": dict(r.getheaders()), "body_b64": base64.b64encode(r.read()).decode()}
    finally:
        c.close()


async def _pc_call(dev, action, args, timeout=25.0, target=""):
    BRUECKE["rufe"].append((target, action))
    if action != "lan_http":
        return {"fehler": "unerwartet " + action}
    if BRUECKE["tot"]:  # Setup-Seite noch nicht oben
        BRUECKE["tot"] -= 1
        return {"antworten": [{"status": 0, "fehler": "Connection refused"}]}
    return {"antworten": [await asyncio.to_thread(_bruecke, q) for q in args["anfragen"]]}


async def _ohne_pc(melden=True, **k):
    h._spot_srv["job"] = None  # der Beobachter endet hier mit der Schleife des vorigen Laufs
    r = await h.t5_ohne_pc("handy1", **k)
    if "job" not in r:
        return r, {}
    j = h._spot_ohne["job"]
    for _ in range(600):
        if melden and SPOT["settings"].get("name"):
            h._t5().geraet(SPOT["settings"]["name"]).gesehen = time.time()
        if j["fertig"]:
            break
        await asyncio.sleep(0.05)
    return r, j


def frisch():
    HA["optionen"].clear()
    HA["dienste"].clear()
    SPOT.update({"in": False}, waiting="", seen="", installed=False, settings={}, done=False, tokenfehler=0)
    BRUECKE["rufe"].clear()


_alt = (h.pc_call, h._t5_ohne_lauf, h.BACKEND_PASSWORD, h.PASSWORD)
_lauf = h._t5_ohne_lauf
h.pc_call = _pc_call
h._t5_ohne_lauf = lambda job, log, a, e, w: _lauf(job, log, {**a, "_warte": 0.01}, e, w)
h.BACKEND_PASSWORD, h.PASSWORD = "", "server-pw"
try:
    try:
        asyncio.run(h.t5_ohne_pc("handy1", url="https://jarvis.example:8765"))
        ok(False, "Ohne PC, ohne Brücke: Fehler erwartet")
    except RuntimeError as e:
        ok("Heimnetz" in str(e), "Ohne PC, ohne Brücke ins Heimnetz: klare Meldung")
    h._devices["homeassistant-1"] = {"mode": "ha", "seen": time.time() + 600}
    frisch()
    BRUECKE["tot"] = 2
    r, j = asyncio.run(_ohne_pc(url="https://jarvis.example:8765"))
    print("   | " + j.get("log", "").replace("\n", "\n   | "))
    ok(j.get("ok") is True and "verbunden" in j["meldung"] and "Noch offen" not in j["meldung"], f"Ohne PC: Echo eingerichtet ({j.get('meldung')})")
    ok(SPOT["installed"] and SPOT["done"] and SPOT["tokenfehler"] == 0, "Ohne PC: Add-on über die Brücke installiert, Seite verlassen")
    ok(SPOT["settings"].get("server") == "https://jarvis.example:8765" and SPOT["settings"].get("passwort") == "server-pw",
       "Ohne PC: Server-Adresse und Passwort vom Server")
    ok(BRUECKE["rufe"] and all(x == ("homeassistant-1", "lan_http") for x in BRUECKE["rufe"]), "Ohne PC: alles über Home Assistant, kein PC gefragt")
    ok(len(HA["optionen"]) == 4, "Ohne PC: Uhr, Hintergrund, Sprech-Ansicht, Assistent auf Jarvis")
    # Echo meldet sich nicht: nicht „fertig“ behaupten
    frisch()
    h._t5().GERAETE.clear()
    r, j = asyncio.run(_ohne_pc(melden=False, url="https://jarvis.example:8765"))
    ok(j.get("ok") is False and "noch nicht bei Jarvis gemeldet" in j["meldung"], "Ohne PC: ohne Meldung des Echos kein „fertig“")
    r, j = asyncio.run(_ohne_pc(name="Küche"))
    ok(r.get("auswahl") and r["auswahl"][0]["ip"] == "127.0.0.1", "Ohne PC: unbekannter Name -> Auswahl der Echos")
finally:
    h.pc_call, h._t5_ohne_lauf, h.BACKEND_PASSWORD, h.PASSWORD = _alt
    h._devices.pop("homeassistant-1", None)

# ohne HA in Jarvis: klare Meldung statt Absturz
s = h._secrets_load()
s.pop("ha_token", None)
h._secrets_save(s)
offen3 = h._t5_einrichten({}, lambda m, *x: None, a, "127.0.0.1", ser, 30, 99)
ok(offen3 and "Home Assistant ist in Jarvis nicht eingerichtet" in offen3[0], "Ohne HA: klare Meldung, was zu tun ist")

# Sven (25.12.): „Auf TECHO5 umbauen“ gedrückt, obwohl TECHO5 schon läuft -> fertig einrichten statt „muss mit LineageOS laufen“
_alt = (h._r1_tools, h._spot_win_drivers, h._spot_state, h._t5_konsole_da, h._spot_t5_einrichten)
h._r1_tools = lambda *x, **k: None
h._spot_win_drivers = lambda *x, **k: None
h._spot_state = lambda: {"zustand": "keins"}
h._t5_konsole_da = lambda log, a: True
h._spot_t5_einrichten = lambda job, log, a: "EINGERICHTET"
try:
    r = h._spot_techo5({}, lambda m, *x: None, {})
    ok(r == "EINGERICHTET", "Umbau bei schon laufendem TECHO5: richtet fertig ein statt abzubrechen")
    h._t5_konsole_da = lambda log, a: False
    try:
        h._spot_techo5({}, lambda m, *x: None, {})
        ok(False, "Ohne Echo am USB: Fehler erwartet")
    except RuntimeError as e:
        ok("weder mit Android" in str(e) and "LineageOS laufen" not in str(e), "Ohne Echo am USB: klare Meldung (Android oder TECHO5)")
finally:
    h._r1_tools, h._spot_win_drivers, h._spot_state, h._t5_konsole_da, h._spot_t5_einrichten = _alt

# Sven (27.12.): „Umflashen“ am Spot mit TECHO5 hing bei „firebreak unlock“ -> gleich der Weg „Zurück zu Android“
_alt = (h._spot_tools, h._spot_state, h._t5_konsole_da, h._spot_android)
h._spot_tools = lambda *x, **k: None
h._spot_state = lambda: {"zustand": "keins"}
h._t5_konsole_da = lambda log, a: True
h._spot_android = lambda job, log, a: "ANDROID"
try:
    ok(h._spot_flash({}, lambda m, *x: None, {}) == "ANDROID", "Umflashen bei laufendem TECHO5: kein Entsperren, Weg zurück zu Android")
finally:
    h._spot_tools, h._spot_state, h._t5_konsole_da, h._spot_android = _alt

# Sven (28.12.): Umflashen startete, während der Spot gerade neu startete; danach lief schon das passende LineageOS
_alt = (h._spot_tools, h._spot_state, h._t5_konsole_da, h._spot_image, h._r1_sh, h._r1_einrichten, h._spot_fb, h._ziel_binden, h.time.sleep, h._r1_free_gb,
        h._spot_bekannt_am_kabel)
h._spot_bekannt_am_kabel = lambda: True
_zst = iter([{"zustand": "keins"}, {"zustand": "keins"}, {"zustand": "keins"}])
h._spot_tools = lambda *x, **k: None
h._spot_state = lambda: next(_zst, {"zustand": "adb", "geraet": "G070", "modell": "rook"})
h._t5_konsole_da = lambda log, a: False
h._spot_image = lambda job, *x: (job.__setitem__("image_tag", "rook-2026.12.8"), "img")[1]
h._r1_sh = lambda c, t=0: {"getprop ro.lineage.version": "18.1-20261226-UNOFFICIAL-rook",
                            "getprop ro.build.display.id": "Kiosk Satellite Edition 2026.12.8"}.get(c, "")
h._r1_einrichten = lambda job, log, a, p0, p1, art="": "NUR-JARVIS"
h._spot_fb = lambda *x, **k: (_ for _ in ()).throw(AssertionError("firebreak darf nicht laufen"))
h._ziel_binden = lambda art, st: st
h.time.sleep = lambda s: None
h._r1_free_gb = lambda d: 100
try:
    ok(h._spot_flash({}, lambda m, *x: None, {}) == "NUR-JARVIS",
       "Umflashen: wartet, bis sich der Spot meldet; passendes LineageOS läuft -> nur Jarvis einrichten, kein Entsperren")
    ok(h._spot_flash({}, lambda m, *x: None, {"sicherung": True}) == "NUR-JARVIS",
       "Umflashen mit „Komplette Sicherung“: passendes LineageOS läuft -> keine Sicherung, nur Jarvis einrichten")
finally:
    (h._spot_tools, h._spot_state, h._t5_konsole_da, h._spot_image, h._r1_sh, h._r1_einrichten, h._spot_fb, h._ziel_binden,
     h.time.sleep, h._r1_free_gb, h._spot_bekannt_am_kabel) = _alt

# Sven (25.12.): „insmod: can't insert amzn-bcmdhd.ko: invalid module format“ -> nicht „Passwort falsch“, sondern Kernel tauschen
_alt = (h._t5_wlan_lauf, h._t5_kernel_heilen)
_ruf = []
def _wl(job, log, a, p0, p1, nur_pruefen=False):
    _ruf.append(("pruefen" if nur_pruefen else "schreiben"))
    if not any(r == "heilen" for r in _ruf):
        raise h._T5Treiber("wifi: insmod failed: invalid module format")
    return "192.168.1.50"
h._t5_wlan_lauf = _wl
h._t5_kernel_heilen = lambda job, log, a, p0, p1: _ruf.append("heilen")
try:
    ip = h._t5_wlan_sicher({}, lambda m, *x: None, {"serial": "G070TEST"}, 6, 25)
    ok(ip == "192.168.1.50" and _ruf == ["pruefen", "heilen", "pruefen"], f"Treiber-Fehler: Kernel getauscht, dann im WLAN ({_ruf})")
finally:
    h._t5_wlan_lauf, h._t5_kernel_heilen = _alt
try:
    h._t5_kernel_heilen({}, lambda m, *x: None, {"serial": "GIBTSNICHT"}, 0, 10)
    ok(False, "Ohne Sicherung: Fehler erwartet")
except RuntimeError as e:
    ok("boot-lineage-18.1.img" in str(e), "Ohne Sicherung des LineageOS-Starts: klare Meldung")
_q = h.__dict__["_t5_wlan_lauf"]
import inspect as _insp
_src = _insp.getsource(_q)
ok("_T5Treiber" in _src and _src.index("invalid module format") < _src.index("Meist ist das Passwort falsch"),
   "Treiber-Fehler wird vor „Passwort falsch“ erkannt")
_um = _insp.getsource(h._spot_techo5)
ok('"--no-bluetooth"' in _um and "T5_BT_KERN" in _um, "Umbau: ohne Bluetooth-Kernel, wenn LineageOS nicht der passende Kernel ist")

# Start-Abbild schreiben: Konsole -> Fastboot -> flash boot -> Neustart -> Konsole wieder da (simuliert)
import tempfile as _tf, subprocess as _sp, os as _os
_t5tools = Path("/tmp/claude-0/ext/techo5-spot/tools")
if _t5tools.is_dir():
    with _tf.TemporaryDirectory() as _d:
        _d = Path(_d)
        st = _d / "zustand"
        st.write_text("techo5")
        (_d / "sim.py").write_text(f"""import sys
st = open({str(st)!r}).read()
cmd = sys.argv[2]
if st != "techo5":
    sys.exit(1)
if "rebootto bootloader" in cmd:
    open({str(st)!r}, "w").write("fastboot")
print("UNIT-OK" if "UNIT-OK" in cmd else "")
""")
        (_d / "fb.py").write_text(f"""import sys
st = open({str(st)!r}).read()
a = sys.argv[1:]
if a[:1] == ["devices"]:
    print("G070TEST\\tfastboot" if st == "fastboot" else ""); sys.exit(0)
a = a[2:]
if a[:2] == ["flash", "boot"]:
    open({str(_d / "geschrieben")!r}, "w").write(open(a[2], "rb").read().decode()); print("OKAY"); sys.exit(0)
if a[:1] == ["reboot"]:
    open({str(st)!r}, "w").write("techo5"); sys.exit(0)
sys.exit(0)
""")
        (_d / "boot.img").write_text("NEUES-ABBILD")
        (_d / "boot-skript.py").write_text(h._T5_BOOT)
        r = _sp.run([sys.executable, str(_d / "boot-skript.py"), str(_t5tools), "G070TEST", str(_d / "fb.py"), str(_d / "boot.img")],
                    capture_output=True, text=True, timeout=200, env={**_os.environ, "TECHO5_CONSOLE_SIM": str(_d / "sim.py")})
        ok(r.returncode == 0 and "ECHO-OK" in r.stdout and (_d / "geschrieben").read_text() == "NEUES-ABBILD",
           "Start-Abbild: Fastboot über die Konsole, boot geschrieben, Echo wieder da" + ("" if r.returncode == 0 else " " + r.stdout[-300:]))
else:
    print("--   Start-Abbild-Probe übersprungen (techo5-spot fehlt)")

# Umbau ohne laufendes Android: je Zustand eine eigene Meldung
ok("USB-Debugging zulassen" in h._t5_kein_android("adb_gesperrt"), "USB nicht freigegeben: eigene Meldung")
ok("TWRP" in h._t5_kein_android("twrp") and "Fastboot" in h._t5_kein_android("fastboot"), "TWRP/Fastboot: eigene Meldung")
ok("findet den Echo nicht am USB-Kabel" in h._t5_kein_android("keins"), "Nichts am Kabel: sagt, was zu prüfen ist")

print("\nAlles gut." if not fehler else f"\n{len(fehler)} Fehler.")
sys.exit(1 if fehler else 0)
