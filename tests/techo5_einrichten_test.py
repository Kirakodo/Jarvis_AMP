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
ENTS = [f"switch.{NODE}_setup_page", f"button.{NODE}_setup_let_in", f"select.{NODE}_clock_style", f"select.{NODE}_screen_skin",
        f"select.{NODE}_turn_screen", f"select.{NODE}_assistant", f"sensor.{NODE}_wifi"]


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
            for e in ENTS:
                attrs = {"friendly_name": e}
                if e.startswith("select."):
                    k = e.split(f"{NODE}_", 1)[1]
                    opts = {"clock_style": ["Classic", "Big", "Jarvis (Add-on)"], "screen_skin": ["Default", "Jarvis (Jarvis)"],
                            "turn_screen": ["Full", "Jarvis"], "assistant": ["Home Assistant", "Jarvis"]}[k]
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
            rows = [[e, "Echo", f"http://127.0.0.1:{SPOT_PORT}", "dev1"] for e in ENTS] if HA["angemeldet"] else []
            rows.append(["switch.anderer_setup_page", "Küche", "http://10.0.0.9:8181", "dev2"])
            return self._json(rows) if False else self._raw(json.dumps(rows))
        if p.startswith("/api/services/"):
            HA["dienste"].append((p[len("/api/services/"):], b))
            if p.endswith("button/press") and b.get("entity_id") == f"button.{NODE}_setup_let_in" and SPOT["waiting"]:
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
ok(HA["optionen"] == {f"select.{NODE}_clock_style": "Jarvis (Add-on)", f"select.{NODE}_screen_skin": "Jarvis (Jarvis)",
                      f"select.{NODE}_turn_screen": "Jarvis", f"select.{NODE}_assistant": "Jarvis"},
   "Uhr-Stil, Hintergrund, Sprech-Ansicht und Sprach-Assistent auf Jarvis")
ok(offen == [], f"Nichts mehr von Hand zu tun ({offen})")

# zweiter Lauf: alles schon da -> keine zweite Installation, Einstellungen bleiben
SPOT.update(done=False)
n_flow = len(HA["flow"])
offen2 = h._t5_einrichten({}, lambda m, *x: None, a, "127.0.0.1", ser, 30, 99)
ok(offen2 == [] and SPOT["done"], "Zweiter Lauf: läuft durch, nichts doppelt")

# ohne HA in Jarvis: klare Meldung statt Absturz
s = h._secrets_load()
s.pop("ha_token", None)
h._secrets_save(s)
offen3 = h._t5_einrichten({}, lambda m, *x: None, a, "127.0.0.1", ser, 30, 99)
ok(offen3 and "Home Assistant ist in Jarvis nicht eingerichtet" in offen3[0], "Ohne HA: klare Meldung, was zu tun ist")

# Sven (25.12.): „Auf TECHO5 umbauen“ bei einem Spot, der schon TECHO5 hat, verlangte LineageOS
tl = tmp / "t5tools" / "tools"
tl.mkdir(parents=True, exist_ok=True)


def konsolen(liste):
    (tl / "techo5lib.py").write_text(f"CONSOLE_TECHO5 = 'x'\ndef list_consoles(k):\n    return {liste!r}\n", encoding="utf-8")


def umbau(zustand):
    logs.clear()
    h._spot_state = lambda: {"zustand": zustand}
    try:
        return h._spot_techo5({}, lambda m, *x: logs.append(str(m)), {"name": "Bad"})
    except RuntimeError as exc:
        return "FEHLER " + str(exc)


h._r1_tools = h._spot_win_drivers = lambda *x, **k: None
h._t5_werkzeuge = lambda log: tl.parent
gerufen: list[dict] = []
h._spot_t5_einrichten = lambda j, log, a: gerufen.append(a) or "Fertig."
konsolen([("COM7", ser)])
r = umbau("keins")
ok(r.startswith("TECHO5 war schon") and gerufen and gerufen[0]["serial"] == ser and gerufen[0]["name"] == "Bad",
   f"Spot hat schon TECHO5: fertig einrichten statt Fehler ({r})")
konsolen([("COM7", "")])
ok(umbau("keins").startswith("TECHO5 war schon") and gerufen[-1]["serial"] == "", "TECHO5 ohne USB-Seriennummer wird auch erkannt")
konsolen([])
n = len(gerufen)
r = umbau("keins")
ok("keinen Echo Spot" in r and len(gerufen) == n, "Nichts am Kabel: sagt, was zu prüfen ist")
ok("USB-Debugging zulassen" in umbau("adb_gesperrt"), "USB nicht freigegeben: eigene Meldung")
ok("TWRP" in umbau("twrp") and "Fastboot" in umbau("fastboot"), "TWRP/Fastboot: eigene Meldung")
(tl / "techo5lib.py").write_text("raise ImportError('kaputt')\n", encoding="utf-8")
ok("keinen Echo Spot" in umbau("keins") and any("Suche ging nicht" in x for x in logs), "TECHO5-Suche kaputt: steht im Protokoll")

print("\nAlles gut." if not fehler else f"\n{len(fehler)} Fehler.")
sys.exit(1 if fehler else 0)
