"""ThinkKira-Update per WLAN aus Jarvis: starten, bis zur neuen Version verfolgen, mehrere Geräte gleichzeitig.

Nachgebaute Geräte mit echtem HTTP, wie M5 und SX: Das M5 antwortet „u|start“, startet kurz darauf neu und ist dann weg, bis die neue
Firmware läuft. Das SX lädt im laufenden Betrieb. Aufruf: python tests/tk_wlan_update_test.py
"""
import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-tk-wupd-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h._db_init()
h._esp_pip("meshtastic.protobuf.mesh_pb2", "meshtastic")
from meshtastic.protobuf import mesh_pb2  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg, flush=True)
    if not ok:
        fehler.append(msg)


NEU, ALT = "0.9.19", "0.9.18"


class Geraet:
    """suche: Sekunden, die das Gerät im Internet nachsieht (0 = Update schon gefunden)"""
    def __init__(self, name, modell="m5", suche=0.0, err="", scheitert=False, ladefehler="", bericht=True, version=ALT, weg=2.5):
        self.name, self.modell, self.suche, self.err, self.scheitert, self.ladefehler = name, modell, suche, err, scheitert, ladefehler
        self.mit_bericht, self.version, self.weg = bericht, version, weg
        self.zustand = "none" if version == NEU else "available" if not suche else "idle"
        self.q, self.lock, self.boot, self.aus_ab, self.an_ab, self.gos = deque(), threading.Lock(), time.time() - 5000, 0.0, 0.0, []
        dev = self

        class Web(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _raus(self, st, b):
                self.send_response(st)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def _tot(self):
                if dev.aus_ab and dev.aus_ab <= time.time() < dev.an_ab:
                    self.close_connection = True  # Gerät startet gerade neu: keine Antwort
                    return True
                return False

            def do_GET(self):
                if self._tot():
                    return
                if self.path.startswith("/json/report"):
                    tk = {"thinkkira": {"name": dev.name, "kurz": "X", "modell": dev.modell, "version": dev.version}} if dev.mit_bericht else {}
                    return self._raus(200, json.dumps({"data": {"airtime": {"seconds_since_boot": int(time.time() - dev.boot)}, **tk}}).encode())
                if "fromradio" in self.path:
                    with dev.lock:
                        return self._raus(200, dev.q.popleft() if dev.q else b"")
                self._raus(404, b"")

            def do_PUT(self):
                b = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self._tot():
                    return
                dev.hin(b)
                self._raus(200, b)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Web)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.host = f"127.0.0.1:{self.srv.server_port}"

    def sag(self, text):
        f = mesh_pb2.FromRadio()
        f.packet.decoded.portnum, f.packet.decoded.payload = h.TK_PORT, text.encode()
        with self.lock:
            self.q.append(f.SerializeToString())

    def u(self, zustand, err=""):
        self.sag(f"u|{zustand}|{self.version}|{NEU if zustand not in ('idle', 'checking') else ''}|{err}")

    def hin(self, roh):
        t = mesh_pb2.ToRadio()
        t.ParseFromString(roh)
        if t.want_config_id:
            a, b = mesh_pb2.FromRadio(), mesh_pb2.FromRadio()
            a.my_info.my_node_num, b.config_complete_id = 7, t.want_config_id
            with self.lock:
                self.q = deque([a.SerializeToString(), b.SerializeToString()])
            return
        c = t.packet.decoded.payload.decode()
        if c == "info":
            self.sag(f"i|{self.version}|x")
        elif c == "upd":
            self.u(self.zustand, self.ladefehler if self.zustand == "error" else "")
        elif c == "upd|go":
            self.gos.append(time.time())
            if self.zustand == "available":
                return self.los()
            self.zustand = "checking"
            self.u("checking")
            threading.Timer(self.suche or 0.3, self.gefunden).start()

    def gefunden(self):
        self.zustand = "none" if self.version == NEU else "available"
        self.u("none") if self.zustand == "none" else self.los()

    def los(self):
        if self.err:
            return self.u("err", self.err)
        self.u("start")
        jetzt = time.time()
        if self.modell == "m5":  # Neustart in den Updater, der lädt aus GitHub
            self.aus_ab, self.an_ab = jetzt + 1, jetzt + 1 + self.weg
        elif self.ladefehler:
            threading.Timer(1, lambda: setattr(self, "zustand", "error")).start()
            return
        else:  # SX lädt im laufenden Betrieb
            self.aus_ab, self.an_ab = jetzt + 3, jetzt + 4

        def neu():
            self.boot = time.time()
            if not self.scheitert:
                self.version, self.zustand = NEU, "none"
        threading.Timer(self.an_ab - jetzt - 0.05, neu).start()


AUFTRAEGE = [0, 0]  # gerade offen, höchstens


async def pc_only(dev, action, args, timeout, target=""):
    AUFTRAEGE[0] += 1
    AUFTRAEGE[1] = max(AUFTRAEGE)
    try:
        r = await asyncio.wait_for(asyncio.to_thread(h._esp_pc_do, action, args), timeout)
    except Exception as exc:  # noqa: BLE001 - wie /local/pc
        r = {"fehler": str(exc)[:300]}
    finally:
        AUFTRAEGE[0] -= 1
    if r.get("fehler"):
        raise ValueError(r["fehler"])
    return r


async def tag(model, force=False):
    return "v" + NEU


ANSAGEN = []
h._esp_pc_only, h._pc_target, h._esp_ha_list, h.tk_latest_tag = pc_only, lambda dev: "pc", lambda: [], tag
h._esp_port_open = lambda *a, **k: False
h.announce = lambda text, *a, **k: ANSAGEN.append(text)
h._esp_ver_cache.update({m: (time.time() + 9e6, {"version": NEU}) for m in ("m5", "sx", "gat")})
h._TKU_TAKT, h._TKU_FRAGE, h._TKU_WEG, h._ESP_WATCH_TAKT = 0.4, 2.0, 12.0, 0.2


def eintrag(*gs):
    h._esp_store([])
    return [h.esp_upsert({"typ": "thinkkira", "modell": g.modell, "name": g.name, "adresse": g.host, "verbindung": "wlan", "version": g.version}) for g in gs]


def liste(x):
    return next(y for y in h._esp_list() if y["id"] == x["id"])


async def ende(jid, s=25):
    t = time.time()
    while time.time() - t < s:
        j = await h._esp_pc("hud", "esp_job", {"job": jid}, 5)
        if j["fertig"]:
            return j
        await asyncio.sleep(0.1)
    return {"ok": None, "meldung": "hängt", "prozent": -1}


async def einzeln(g, was, ok, text, start=True):
    x = eintrag(g)[0]
    t = time.time()
    try:
        r = await h.esp_update("hud", x)
    except ValueError as exc:
        r = {"fehler": str(exc)}
    if not start:
        check(not r.get("job") and text in str(r.get("fehler") or r.get("meldung")), f"{was}: sofortige Antwort ({r})")
        return
    check(bool(r.get("job")), f"{was}: läuft an ({r}, {time.time() - t:.1f} s)")
    if r.get("job"):
        j = await ende(r["job"])
        check(j["ok"] is ok and text in j["meldung"], f"{was}: {j['meldung']}")
        check(liste(x)["version"] == g.version, f"{was}: Version in der Liste stimmt ({liste(x)['version']})")
        check(len(g.gos) == 1, f"{was}: Befehl ging genau einmal hinaus")


async def handy(phone, action, args, timeout=40):
    """Lan.java: Ist das Gerät weg, wartet jeder Abruf bis zu 8 s. Dann kommt die Antwort nicht mehr rechtzeitig."""
    if action != "lan_radio":
        out = []
        for q in args["anfragen"]:
            try:
                st, b, _ = await asyncio.to_thread(h._esp_req, q["url"], timeout=5)
                out.append({"status": st, "body_b64": base64.b64encode(b).decode(), "headers": {}})
            except OSError as exc:
                out.append({"status": 0, "fehler": str(exc)})
        return {"antworten": out}

    def radio():
        frames, bis = [], time.time() + args["drain_s"] / 4  # das Gerät im Test startet auch 4-mal so schnell neu
        for b in args.get("put_b64") or []:
            h._esp_req(args["base"] + "/toradio", "PUT", base64.b64decode(b), timeout=5)
        while time.time() < bis:
            b = h._esp_req(args["base"] + "/fromradio?all=false", timeout=5)[1]
            frames += [base64.b64encode(b).decode()] if b else []
            if not b:
                if args["stop_leer"] and frames:
                    break
                time.sleep(0.05)
        return {"frames": frames}
    try:
        return await asyncio.to_thread(radio)
    except OSError:
        raise ValueError("Handy: keine Antwort") from None


async def main():
    await asyncio.gather()
    # ---- Ein Gerät ----
    await einzeln(Geraet("M5 schnell"), "M5 startet 1 s nach der Antwort neu", True, NEU)
    await einzeln(Geraet("M5 sucht", suche=17), "M5 sucht länger, als Jarvis auf die Antwort wartet", True, NEU)
    await einzeln(Geraet("SX", "sx"), "SX lädt im laufenden Betrieb", True, NEU)
    await einzeln(Geraet("M5 alt", scheitert=True), "M5 kommt mit der alten Version zurück", False, ALT)
    await einzeln(Geraet("SX Fehler", "sx", ladefehler="HTTP 404"), "SX kann nicht laden", False, "HTTP 404")
    await einzeln(Geraet("M5 weg", weg=60), "M5 kommt nicht wieder", False, "meldet sich")
    await einzeln(Geraet("M5 ohne Bericht", bericht=False), "ältere Firmware ohne Bericht", True, NEU)
    await einzeln(Geraet("M5 leer", err="Akku unter 30 %"), "Akku leer", False, "Akku unter 30 %", start=False)
    await einzeln(Geraet("M5 aktuell", version=NEU), "schon aktuell", True, "schon die neueste", start=False)

    # ---- Zweimal gedrückt: derselbe Auftrag, kein zweiter Befehl ----
    g = Geraet("M5 doppelt")
    x = eintrag(g)[0]
    r1 = await h.esp_update("hud", x)
    r2 = await h.esp_update("hud", x)
    check(r1.get("job") and r1.get("job") == r2.get("job") and len(g.gos) == 1, f"zweiter Klick: gleicher Auftrag ({r2})")
    await ende(r1["job"])

    # ---- Übers Handy ----
    ph, pf = h._ph, h._esp_phone_for
    h._ph, h._esp_phone_for = handy, lambda a: "handy-1"
    await einzeln(Geraet("M5 Handy"), "M5 übers Handy", True, NEU)
    h._ph, h._esp_phone_for = ph, pf

    # ---- Mehrere gleichzeitig ----
    gs = [Geraet("ThinkKira M5Nr1", weg=5), Geraet("ThinkKira M5Nr2", weg=5), Geraet("ThinkKira SXNr1", "sx"), Geraet("ThinkKira SXNr2", "sx"),
          Geraet("ThinkKira M5Nr3", err="Akku unter 30 %"), Geraet("ThinkKira M5Nr4", version=NEU)]
    xs = eintrag(*gs)
    ANSAGEN.clear()
    AUFTRAEGE[1] = 0
    t = time.time()
    r = await h.esp_update_viele("hud", alle="alle thinkkira")
    check(len(r["jobs"]) == 4 and "Akku unter 30 %" in r["meldung"] and "M5Nr4" not in r["meldung"], f"Alle: 4 laufen, 1 Hinweis, das aktuelle bleibt aus ({r['meldung']})")
    js = await asyncio.gather(*(ende(j["job"]) for j in r["jobs"]))
    dauer = time.time() - t
    check(all(j["ok"] for j in js) and all(liste(x)["version"] == NEU for x in xs[:4]), f"Alle vier haben die neue Version ({[j['meldung'] for j in js]})")
    starts = [g.gos[0] for g in gs[:4]]
    check(max(starts) - min(starts) < 4 and dauer < 16, f"wirklich gleichzeitig: Starts in {max(starts) - min(starts):.1f} s, fertig nach {dauer:.1f} s")
    check(AUFTRAEGE[1] <= 4, f"höchstens 4 Aufträge auf einmal am PC ({AUFTRAEGE[1]}), sonst hängt das HUD")
    await asyncio.sleep(0.6)
    check(len(ANSAGEN) == 4, f"je Gerät eine Meldung am Ende ({ANSAGEN})")
    r = await h.esp_update_viele("hud", ids=[xs[0]["id"], xs[5]["id"]])
    check(not r["jobs"] and "schon die neueste" in r["meldung"], f"Auswahl, beide schon aktuell ({r['meldung']})")
    h.esp_upsert({"id": xs[4]["id"], "version": NEU})
    r = await h.esp_update_viele("hud", alle="alle")
    check(not r["jobs"] and "aktuell" in r["meldung"], f"nichts zu tun ({r['meldung']})")

    # ---- Sprache ----
    for satz, soll in (("Aktualisiere alle ThinkKira", "alle thinkkira"), ("Update alle ThinkKira-Geräte", "alle thinkkira"), ("Alle ThinkKira aktualisieren", "alle thinkkira"),
                       ("Mach ein Update für alle M5", "alle m5"), ("Update ThinkKira M5Nr1 und ThinkKira SXNr2", "ThinkKira M5Nr1, ThinkKira SXNr2"),
                       ("Update ThinkKira M5Nr1", "ThinkKira M5Nr1")):
        r = await h.esp_nl(satz, "hud")
        ist = r["tool"][1]["geraet"] if isinstance(r, dict) and r.get("tool") else r
        check(str(ist).lower() == soll.lower(), f"„{satz}“ -> {ist}")
    check(await h.esp_nl("Aktualisiere alle Kalender", "hud") is None, "„alle Kalender“ ist kein Geräte-Update")
    frage = h.TOOLS["geraet_update"]["ask"]
    check(frage({"geraet": "alle thinkkira"}) == "die Firmware aller ThinkKira-Geräte updaten", "Rückfrage nennt alle: " + frage({"geraet": "alle thinkkira"}))
    for g in gs:
        g.version, g.zustand = ALT, "available"
    xs = eintrag(*gs[:3])
    r = await h.TOOLS["geraet_update"]["fn"]({"geraet": "alle thinkkira"}, {"dev": "hud"})
    check("3 Geräte" in r["meldung"], f"Werkzeug: {r['meldung']}")
    await asyncio.gather(*(ende(j["job"]) for j in r.get("jobs") or []))


try:
    asyncio.run(main())
except Exception as exc:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    check(False, f"Abbruch: {exc!r}")

# ---- Zwei Dateien in derselben Sekunde laden: jede bekommt ihren eigenen Namen ----
class Antwort:
    def __init__(self):
        self.n = 3

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def read(self, n):
        time.sleep(0.05)
        self.n -= 1
        return b"x" * 10 if self.n >= 0 else b""


echt, h._urlreq.urlopen = h._urlreq.urlopen, lambda *a, **k: Antwort()
pfade = []
ts = [threading.Thread(target=lambda: pfade.append(h._esp_download("https://example.org/fw.uf2"))) for _ in range(3)]
[t.start() for t in ts]
[t.join() for t in ts]
h._urlreq.urlopen = echt
check(len(set(pfade)) == 3 and all(p.stat().st_size == 30 for p in pfade), "gleichzeitige Downloads überschreiben sich nicht")

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.stdout.flush()
os._exit(1 if fehler else 0)
