"""HUD-Fenster am PC wie zuletzt öffnen (assets/jarvis_fenster.py, Sven 28.12.).

Überall: Merken und Auswählen mit einem nachgebauten Windows (zwei Bildschirme, abgesteckt, Vollbild, Mini-Modus, Update).
Unter Windows zusätzlich echt: Edge als App-Fenster öffnen, verschieben, schließen, neu öffnen, dazu jarvis-mini.ps1 -Place.
Aufruf: python tests/fenster_platz_test.py
"""
import importlib.util
import json
import os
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
spec = importlib.util.spec_from_file_location("jarvis_fenster", ROOT / "server/hud/assets/jarvis_fenster.py")
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg, flush=True)
    if not ok:
        fehler.append(msg)


LINKS, RECHTS = (0, 0, 1920, 1080), (1920, 0, 4480, 1440)


class Attrappe:
    """Ein Fenster und Bildschirme, wie Windows sie meldet."""
    def __init__(self):
        self.h, self.mon, self.p, self.gesetzt = 0, [LINKS, RECHTS], None, 0

    def lebt(self, h): return h == self.h
    def finde(self): return self.h
    def pid(self, h): return 1000 + h
    def schirme(self): return self.mon
    def lesen(self, h): return dict(self.p) if self.p else None

    def setzen(self, h, p):
        self.p, self.gesetzt = {**p, "voll": self.p["voll"]}, self.gesetzt + 1


def platz(x, y, w, h, mx=False, voll=False):
    return {"x": x, "y": y, "w": w, "h": h, "max": mx, "voll": voll}


tmp = Path(tempfile.mkdtemp(prefix="fenster-"))
uhr = [0.0]
a = Attrappe()
START = platz(0, 0, 1280, 720, True)


def lauf(m, sek=8):
    for _ in range(sek):
        m.schritt()
        uhr[0] += 1


def neu_oeffnen(h, p=START):
    a.h, a.p, a.gesetzt = h, dict(p), 0


def datei(): return json.loads((tmp / "fenster.json").read_text(encoding="utf-8"))


for kiosk in ("0", "1"):  # noch nie etwas gemerkt, Edge öffnet trotz --start-maximized klein
    neu = Path(tempfile.mkdtemp(prefix="fenster-neu-"))
    (neu / "kiosk.flag").write_text(kiosk, encoding="ascii")
    m0 = F.Merker(neu, a, lambda: uhr[0])
    a.h = 0
    m0.schritt()
    neu_oeffnen(9, platz(0, 0, 900, 600))
    lauf(m0)
    check(a.p["max"] is (kiosk == "0"), "allererster Start: " + ("maximiert, auch wenn Edge klein öffnet" if kiosk == "0" else "Vollbild-Einstellung bleibt unberührt"))
    shutil.rmtree(neu, ignore_errors=True)
m = F.Merker(tmp, a, lambda: uhr[0])
neu_oeffnen(1)
lauf(m, 3)
check(a.gesetzt == 0 and not (tmp / "fenster.json").exists(), "HUD-Dienst startet zum ersten Mal neben offenem Fenster: nichts verschoben, noch nichts gemerkt")
a.p = platz(2000, 100, 900, 700)
lauf(m)
check(datei()["voll"] is False and datei()["max"] is False, "Platz gemerkt")
neu_oeffnen(2)
m.schritt()
check(a.p == platz(2000, 100, 900, 700), "neu geöffnet: gleicher Platz auf dem zweiten Bildschirm")
a.p = dict(START)  # Edge stellt beim Laden noch einmal um
lauf(m)
check(a.p == platz(2000, 100, 900, 700), "Edge verstellt es beim Laden: wird nachgezogen")
m2 = F.Merker(tmp, a, lambda: uhr[0])
a.p, a.gesetzt = platz(50, 60, 800, 600), 0
lauf(m2)
check(a.gesetzt == 0 and a.p["x"] == 50, "HUD-Dienst startet nach einem Update neu: offenes Fenster bleibt, wo es ist")
a.p = platz(2000, 100, 900, 700, True)
lauf(m2)
a.p = None
lauf(m2)
check(datei()["max"] is True and datei()["plaetze"][datei()["zuletzt"]]["x"] == 2000, "Mini-Modus oder Taskleiste ändert den gemerkten Platz nicht")
a.p = platz(2176, 144, 2048, 1152, True, True)
lauf(m2)
check(datei()["voll"] is True and datei()["plaetze"][datei()["zuletzt"]]["w"] == 900, "Vollbild gemerkt, normale Größe bleibt erhalten")
(tmp / "kiosk.flag").write_text("1", encoding="ascii")
lauf(m2)
check(datei()["voll"] is False, "Vollbild aus der Einstellung zählt nicht als von Hand")
(tmp / "kiosk.flag").write_text("0", encoding="ascii")
zwei = datei()["zuletzt"]
a.mon = [LINKS]
neu_oeffnen(3)
lauf(m2, 2)
check(a.gesetzt == 0, "zweiter Bildschirm abgesteckt: Fenster bleibt auf dem vorhandenen")
a.p = platz(10, 20, 700, 500)
lauf(m2)
a.mon = [RECHTS, LINKS]
neu_oeffnen(4)
m2.schritt()
check(a.p["x"] == 2000 and a.p["max"] and zwei in datei()["plaetze"], "Bildschirm wieder da: alter Platz dort")
(tmp / "fenster.json").write_text('{"plaetze": [1], "zuletzt": 5}', encoding="utf-8")
neu_oeffnen(5)
lauf(m2)
check(datei()["max"] is True, "kaputte Datei stört nicht und wird neu geschrieben")
shutil.rmtree(tmp, ignore_errors=True)


def echt() -> None:
    edge = next((p for p in (Path(os.environ.get(v, "")) / "Microsoft/Edge/Application/msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles")) if p.is_file()), None)
    if not edge:
        check(False, "Edge gefunden")
        return
    hud = Path(tempfile.mkdtemp(prefix="hud-edge-"))
    (hud / "assets").mkdir()
    mini = Path(shutil.copy2(ROOT / "server/hud/assets/jarvis-mini.ps1", hud / "assets"))
    seite = hud / "seite.html"
    seite.write_text("<!DOCTYPE html><title>J.A.R.V.I.S</title><h1>Test</h1>", encoding="utf-8")
    prof = hud / "edge-profile"
    F.starten(hud)
    api = F.Fenster(str(prof))
    api.dpi()
    print("     Bildschirme:", api.schirme(), flush=True)

    def bis(f, sek=30):
        t = time.time()
        while time.time() - t < sek:
            r = f()
            if r:
                return r
            time.sleep(0.25)
        return None

    def auf(*mode):
        subprocess.Popen([str(edge), "--app=" + seite.as_uri(), *mode, f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check"])
        h = bis(api.finde, 60)
        if not h:
            raise RuntimeError("Edge-Fenster nicht gefunden")
        print("     Edge öffnet von selbst so:", " ".join(mode), api.lesen(h), flush=True)
        return h

    def zu(h):
        api.u.PostMessageW(api.w.HWND(h), 0x0010, 0, 0)  # WM_CLOSE
        if not bis(lambda: not api.lebt(h)):
            raise RuntimeError("Edge-Fenster schließt nicht")
        time.sleep(1.5)

    def gemerkt(f): return bis(lambda: f(F.lies(hud / "fenster.json")), 20)
    try:
        h = auf("--window-position=0,0", "--start-maximized")
        check(gemerkt(lambda d: d.get("max") is True), f"Edge: allererster Start maximiert und gemerkt ({api.lesen(h)}, {F.lies(hud / 'fenster.json')})")
        api.u.ShowWindow(h, 9)
        api.u.SetWindowPos(h, None, 60, 50, 700, 520, 0x0014)
        soll = api.lesen(h)
        check(gemerkt(lambda d: d.get("max") is False and list(d["plaetze"].values())[-1] == soll), f"Edge: Platz gemerkt {soll}")
        zu(h)
        h = auf("--window-position=0,0", "--start-maximized")  # wie ein alter Starter: der Merker rückt es trotzdem zurecht
        check(bis(lambda: api.lesen(h) == soll, 10), f"Edge: neu geöffnet am selben Platz ({api.lesen(h)})")
        r = subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(mini), "-Place"], capture_output=True, text=True, timeout=120)
        check(r.returncode == 1 and api.lesen(h) == soll, f"Starter holt es nach vorne, ohne es zu verändern (Code {r.returncode}, {api.lesen(h)}) {r.stderr[-300:]}")
        api.u.ShowWindow(h, 3)
        check(gemerkt(lambda d: d.get("max") is True), "Edge: wieder maximiert gemerkt")
        zu(h)
        h = auf("--window-position=30,30", "--window-size=500,400")
        check(bis(lambda: (api.lesen(h) or {}).get("max"), 10), "Edge: maximiert wieder geöffnet")
        zu(h)
        h = auf("--start-fullscreen")
        check(gemerkt(lambda d: d.get("voll") is True), "Edge: Vollbild gemerkt")
        time.sleep(3)
        check((api.lesen(h) or {}).get("voll"), "Edge: Vollbild bleibt Vollbild")
        zu(h)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/IM", "msedge.exe"], capture_output=True) if os.environ.get("CI") else None


if os.name == "nt":
    try:
        echt()
    except Exception as exc:  # noqa: BLE001
        check(False, f"Echter Lauf abgebrochen: {exc!r}")
print("ALLES OK" if not fehler else f"{len(fehler)} falsch", flush=True)
os._exit(1 if fehler else 0)
