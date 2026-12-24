"""Android-App: Strom im Standby (Sven 24.12.). Eine Push-Verbindung statt drei, Server weckt die App, Schlaf-Regeln.
Prüft: /j/push/wait mit spar=1 (Diagnose, Fernsteuerung, Wecken, Online-Anzeige), alte App unverändert, HUD-Modul SCHLAF (node),
PushTakt/Ruhezeit (javac, wenn vorhanden) und die wichtigsten Regeln im App-Code.
Aufruf: python tests/app_strom_test.py   Braucht: fastapi, httpx, psutil.
"""
import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-app-strom-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
shutil.copytree(ROOT / "server" / "hud" / "assets", tmp / "assets")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402

import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


APP, HOST = "handy-test1234", "and-test1234"


async def server():
    h._db_init()
    cl = httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://127.0.0.1", timeout=60,
                           headers={"X-Jarvis-Device": APP, "Origin": "http://127.0.0.1", "Host": "127.0.0.1"})

    async def warte(wait=8, hud=1, fern=1, spar=1, since=None):
        s = h._push_state["seq"] if since is None else since
        q = f"/j/push/wait?wait={wait}&since={s}" + (f"&spar=1&host={HOST}&name=Testhandy&os=Android&fern={fern}&hud={hud}" if spar else "")
        t0 = time.time()
        r = await cl.get(q)
        return r.json(), time.time() - t0

    async def waehrend(tun, **kw):
        t = asyncio.create_task(warte(**kw))
        await asyncio.sleep(0.4)
        r = tun()
        if asyncio.iscoroutine(r):
            await r
        return await t

    j, _ = await warte(wait=0, spar=0)
    check(set(j) == {"last", "items"}, f"Alte App: Antwort wie bisher {j}")
    check(not h._app_da(APP), "Alte App zählt nicht als weckbar")
    j, _ = await warte(wait=0, since=-1)
    check(j.get("buendel") == 1, "Neue App erfährt sofort, dass eine Verbindung reicht")

    j, d = await warte(wait=1)
    check(j["items"] == [] and "wecken" not in j and 0.9 < d < 3, f"Nichts los: Abfrage wartet die volle Zeit ({d:.1f} s)")
    check(h._app_da(APP) and h._diag_hosts[HOST]["name"] == "Testhandy" and h._fern_hosts[HOST]["dev"] == APP,
          "Handy bleibt für Geräte-Liste, Diagnose und Fernsteuerung online")
    check(h._speaker_device() in ("", APP), "Ansagen dürfen an die schlafende App gehen")

    j, d = await waehrend(lambda: h.emit("ring", {"id": 1}))
    check(j.get("wecken") == 1 and d < 2, f"Wecker weckt das schlafende HUD sofort ({d:.1f} s)")
    j, d = await waehrend(lambda: asyncio.to_thread(h.emit, "ring", {"id": 2}))
    check(j.get("wecken") == 1 and d < 2, f"auch aus einem Arbeits-Faden sofort ({d:.1f} s)")
    j, d = await waehrend(lambda: h.emit("announce", {"text": "x", "speaker": APP}))
    check(j.get("wecken") == 1 and d < 2, "Ansage auf diesem Handy weckt")
    j, d = await waehrend(lambda: (h.emit("announce", {"text": "x", "speaker": "anderes-geraet"}), h.emit("announce", {"text": "x", "speaker": APP, "quiet": True}),
                                   h.emit("stats", {})), wait=2)
    check("wecken" not in j and d > 1.8, "Ansage woanders, stille Ansage und Kleinkram wecken nicht")
    j, d = await waehrend(lambda: h.emit("ring", {"id": 3}), wait=2, hud=0)
    check("wecken" not in j, "Kein HUD geladen: nichts zu wecken")
    h._devices[APP] = {"seen": time.time() + 5, "name": "x"}
    j, d = await waehrend(lambda: h.emit("ring", {"id": 4}), wait=2)
    check("wecken" not in j, "HUD ist wach und fragt selbst: kein doppeltes Wecken")
    h._devices.pop(APP, None)

    # Diagnose-Auftrag über die Push-Verbindung
    t = asyncio.create_task(warte())
    await asyncio.sleep(0.4)
    auftrag = asyncio.create_task(h.diag_call("pi:" + HOST, {"aktion": "kurz"}, "pc", timeout=10))
    j, d = await t
    check(j.get("diag") == 1 and d < 2, f"Diagnose-Auftrag meldet sich sofort ({d:.1f} s)")
    p = (await cl.get(f"/j/diag/host/poll?id={HOST}&name=x&art=android&os=y&warten=1")).json()
    check(set(p) == {"jid", "args"}, f"App holt den Auftrag ab {p}")
    r = await cl.post("/j/diag/host/result", json={"jid": p["jid"], "result": {"ok": True, "titel": "T"}})
    e = await auftrag
    check(r.status_code == 200 and e.get("ok"), "Ergebnis kommt beim Fragenden an")
    try:
        await h.diag_call("pi:" + HOST, {"aktion": "kurz"}, "pc", timeout=0.2)
        check(False, "Zeitüberschreitung erwartet")
    except ValueError:
        check(not h._diag_hjobs.get(HOST), "Abgelaufener Auftrag wird nicht später noch ausgeführt")

    # Fernsteuerung über die Push-Verbindung
    j, d = await waehrend(lambda: h.fern_start(HOST, "pc") and None)
    check(j.get("fern") == 1 and d < 2, f"Fernsteuerung meldet sich sofort ({d:.1f} s)")
    j, d = await warte(wait=1)
    check(j.get("fern") == 1, "Noch nicht abgeholt: die nächste Abfrage sagt es noch einmal")

    # Kein Verbindungs-Zähler bleibt hängen, wenn die App weg ist
    t = asyncio.create_task(warte(fern=0, wait=30))
    await asyncio.sleep(0.4)
    t.cancel()
    await asyncio.sleep(0.3)
    check(h._app_offen[APP]["n"] == 0, "Abgebrochene Verbindung zählt nicht weiter als online")
    await cl.aclose()


asyncio.run(server())

# ---------- HUD: wann es schlafen darf ----------
html = (ROOT / "server/hud/index.html").read_text(encoding="utf-8")
a = html.index("const SCHLAF = ")
js = html[a:html.index("\n})();", a) + 6]
probe = """
let versteckt = true, polls = 0, klassen = new Set();
const window = globalThis, spur = { readyState: "live" };
class AudioContext { constructor() { this.state = "running"; } async suspend() { this.state = "suspended"; } async resume() { this.state = "running"; } }
window.AudioContext = AudioContext;
Object.defineProperty(globalThis, "navigator", { value: { mediaDevices: { getUserMedia: async () => ({ getTracks: () => [spur] }) } }, configurable: true });
class HTMLMediaElement { constructor() { this.paused = true; } play() { this.paused = false; return Promise.resolve(); } }
window.HTMLMediaElement = HTMLMediaElement;
const document = { get hidden() { return versteckt; }, body: { classList: { contains: k => klassen.has(k) } }, addEventListener() {}, querySelectorAll: () => [] };
globalThis.document = document;
let coreState = "", abortCtl = null, recorder = null; const isSpeaking = () => false;
const wake = { on: true, awaitUntil: 0, stream: null, stop() { this.on = false; } }, LISTEN = { on: false, state: { busy: false } }, RING = { item: null }, LANB = { wait: {} };
const poll = () => polls++, checkHealth = () => {};
""" + js + """
(async () => {
  const soll = (w, m) => { if (!w) { console.log("FEHL " + m + " (" + SCHLAF.S.grund + ")"); process.exitCode = 1; } else console.log("OK   " + m); };
  soll(jarvisSchlafen() === 0, "Browser ohne App schläft nie");
  window.JarvisApp = {};
  versteckt = false; soll(jarvisSchlafen() === 0, "sichtbar: wach"); versteckt = true;
  klassen.add("echo"); soll(jarvisSchlafen() === 0, "Echo/R1: wach"); klassen.clear();
  coreState = "think"; soll(jarvisSchlafen() === 0, "Antwort läuft: wach"); coreState = "";
  LISTEN.on = true; soll(jarvisSchlafen() === 0, "Zuhör-Modus: wach"); LISTEN.on = false;
  RING.item = {}; soll(jarvisSchlafen() === 0, "Wecker klingelt: wach"); RING.item = null;
  recorder = { state: "recording" }; soll(jarvisSchlafen() === 0, "Aufnahme: wach"); recorder = null;
  const m = new HTMLMediaElement(); await m.play(); soll(jarvisSchlafen() === 0, "Musik spielt: wach"); m.paused = true;
  await navigator.mediaDevices.getUserMedia({ audio: true }); soll(jarvisSchlafen() === 0, "Mikrofon/Kamera in Benutzung: wach"); spur.readyState = "ended";
  const c = new window.AudioContext(); soll(jarvisSchlafen() === 1 && c.state === "suspended" && !wake.on, "nichts los: schläft, Ton und Wachwort-Mikrofon aus");
  jarvisWach(); soll(polls === 1 && c.state === "running", "aufwachen: Ton wieder an, Server sofort gefragt");
  jarvisWach(); soll(polls === 1, "zweimal wecken fragt nur einmal");
})();
"""
(tmp / "schlaf.cjs").write_text(probe, encoding="utf-8")
r = subprocess.run(["node", str(tmp / "schlaf.cjs")], capture_output=True, text=True, encoding="utf-8", timeout=60)
print(r.stdout.strip())
check(r.returncode == 0 and "aufwachen" in r.stdout, "HUD-Modul SCHLAF " + r.stderr[-250:])

# ---------- App: reine Rechen-Klassen ----------
J = ROOT / "android/app/src/main/java/de/devsven/jarvis"
if shutil.which("javac") and shutil.which("java"):
    (tmp / "P.java").write_text("""package de.devsven.jarvis;
public class P { static void s(boolean w, String m) { System.out.println((w ? "OK   " : "FEHL ") + m); if (!w) System.exit(1); }
 public static void main(String[] a) {
  PushTakt t = new PushTakt(); s(t.sekunden(false) == 50, "alter Server: 50 s"); s(t.sekunden(true) == 110, "Start 110 s");
  for (int i = 0; i < 5; i++) t.gehalten(t.sekunden(true) * 1000L); s(t.sekunden(true) == 280, "wächst bis 280 s");
  t.gehalten(3000); s(t.sekunden(true) == 280, "Meldung kam früh: bleibt"); t.abgerissen(2000); s(t.sekunden(true) == 280, "Server kurz weg: bleibt");
  t.abgerissen(120000); s(t.sekunden(true) == 80, "Netz trennt nach 120 s: 80 s"); t.gehalten(80000); s(t.sekunden(true) == 80, "bleibt erst mal darunter");
  for (int i = 0; i < 25; i++) t.gehalten(t.sekunden(true) * 1000L); s(t.sekunden(true) > 80, "probiert später wieder länger");
  for (int i = 0; i < 9; i++) t.abgerissen(41000); s(t.sekunden(true) == 50, "nie unter 50 s");
  Ruhezeit r = new Ruhezeit("22:00", "07:00"); s(r.rest(23 * 60) == 480 && r.rest(6 * 60 + 30) == 30, "Ruhezeit über Mitternacht");
  s(r.rest(7 * 60) == 0 && r.rest(12 * 60) == 0, "danach keine Ruhezeit"); s(new Ruhezeit("", "").rest(0) == 0 && new Ruhezeit("13", "14:30").rest(13 * 60) == 90, "leer und kurze Schreibweise");
 } }""", encoding="utf-8")
    c = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(tmp / "k"), str(J / "PushTakt.java"), str(J / "Ruhezeit.java"), str(tmp / "P.java")], capture_output=True, text=True)
    r = subprocess.run(["java", "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-cp", str(tmp / "k"), "de.devsven.jarvis.P"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(r.stdout.strip())
    check(c.returncode == 0 and r.returncode == 0, "PushTakt und Ruhezeit " + (c.stderr + r.stderr)[-250:])
else:
    print("--   javac fehlt: Rechen-Klassen der App nicht geprüft")

# ---------- App: Regeln, die nicht wieder verloren gehen dürfen ----------
q = {n: (J / f"{n}.java").read_text(encoding="utf-8") for n in ("MainActivity", "Push", "DiagHost", "WakeListener", "BackgroundService", "Widgets")}
check("w.destroy()" in q["MainActivity"] and "pauseTimers()" in q["MainActivity"] and "resumeTimers()" in q["MainActivity"], "Fenster zu: HUD wird beendet, verdeckt: schläft")
check("&spar=1" in q["Push"] and "registerDefaultNetworkCallback" in q["Push"] and "unregisterNetworkCallback" in q["Push"], "Push: eine Verbindung, Netzwechsel erkannt")
check("Push.gebuendelt()" in q["DiagHost"] and "DiagHost.stop()" in q["BackgroundService"], "Diagnose-Dienst wartet auf Push und endet mit dem Hintergrund-Dienst")
check("if (n <= 0) return true" in q["WakeListener"] and "l.release()" in q["WakeListener"], "Wachwort: kein Leerlauf mit voller Last, Wachhalten endet immer")
xml = list((ROOT / "android/app/src/main/res/xml").glob("widget_*.xml"))
check(len(xml) >= 11 and all(re.search(r'updatePeriodMillis="0"', x.read_text(encoding="utf-8")) for x in xml), "Widgets wecken das Handy nicht einzeln")

shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("FEHLER: " + "; ".join(fehler) if fehler else "APP-STROM OK"))
sys.stdout.flush()
os._exit(1 if fehler else 0)
