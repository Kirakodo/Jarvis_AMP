"""Gerätediagnose: Was bremst das Gerät? Grafikkarte, Speicherlecks, Drosselung, übrig gebliebene KI-Prozesse (Sven, 26.12.).
Aufruf: python tests/diag_bremsen_test.py
"""
import os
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
os.environ["JARVIS_DIAG_DIR"] = tempfile.mkdtemp(prefix="diag-bremsen-")
sys.path.insert(0, str(ROOT / "server" / "hud" / "assets"))
import jarvis_diag as d  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text, flush=True)
    if not ok:
        fehler.append(text)


ids = lambda p: [f["id"] for f in p["fixes"]]  # noqa: E731


class Turbo:
    def laeuft(self):
        return True


class Helfer:
    einst, turbo, geheilt, daten, grund = {"an": True}, Turbo(), [[int(time.time()), "Qwen 4 neu gestartet"]], Path(tempfile.mkdtemp()), ""
    schutz = type("S", (), {"status": lambda s: {"cpu": {"grad": None, "grenze": 85}, "gpu": {"grad": 66, "grenze": 80}}})()

    def setzen(self, an=None):
        self.einst = {"an": an}


h = Helfer()
d.HELFER = lambda: h

# ---- Grafikkarte: Werte vom echten PC ----
w = {"name": "NVIDIA GeForce GTX 980 Ti", "gesamt": 6.0, "last": 78.0, "vram": 5.5, "grad": 66.0, "bremse": [], "jarvis": 43.0,
     "programme": [(1000001, "llama-server.exe", 0.0, 3752.0), (1000002, "javaw.exe", 7.0, 408.0), (1000003, "chrome.exe", 0.0, 401.0), (1000004, "dwm.exe", 5.0, 289.0)]}
p = d._gpu_punkt(w)
check(p["status"] == "warn" and "ruckeln" in p["text"], f"voller Grafikspeicher fällt auf: {p['wert']}")
check(ids(p) == ["jarvis", "kill:1000002", "kill:1000003"], f"Jarvis von der Karte nehmen oder Programme beenden, Windows bleibt außen vor: {ids(p)}")
p = d._gpu_punkt({**w, "vram": 2.0, "last": 20.0, "bremse": ["Netzteil liefert zu wenig"], "grad": 91.0})
check(p["status"] == "fehler" and {"staub", "strom"} <= set(ids(p)), "zu heiß und zu wenig Strom: Anleitung „Du musst selbst“")
check(d._gpu_punkt({**w, "vram": 2.0, "last": 20.0})["status"] == "ok" and d._gpu_punkt({}) is None, "alles gut, ohne Karte kein Punkt")

# ---- Speicherlecks ----
t = time.time()
l = [(1000010, 1, "spiel.exe", 2.0), (1000011, 1, "browser.exe", 3.0)]  # noqa: E741
p = d._leck_punkt(t, l, {})
check(not any(i.startswith("kill:1000010") for i in ids(p)) and "früheren Prüfungen" in " ".join(p["details"]), "erste Prüfung: noch kein Vergleich, das steht auch da")
p = d._leck_punkt(t + 300, [(1000010, 1, "spiel.exe", 5.0), l[1]], {})
check("wächst" not in p["wert"].split("·")[0] or "Kein" in p["wert"], "nach 5 Minuten noch zu früh")
p = d._leck_punkt(t + 3600, [(1000010, 1, "spiel.exe", 6.0), (1000011, 1, "browser.exe", 3.3)], {})
check(p["status"] != "ok" and ids(p)[0] == "kill:1000010" and "von 2.0 auf 6.0 GB" in p["details"][0], f"Leck gefunden: {p['details'][0]}")
p = d._leck_punkt(t + 7200, [(1000010, 99, "spiel.exe", 6.0)], {})
check("Kein Programm" in p["wert"], "gleiche Nummer, aber neu gestartet: kein Leck")
p = d._leck_punkt(t + 7300, [], {"commit": 66.0, "grenze": 68.0, "treiber": 5.0})
check(p["status"] == "fehler" and "Treiber" in p["text"], "voller Speicher und Treiber-Leck")
check("Von Jarvis selbst behoben" in " ".join(p["details"]), "zeigt, was Jarvis selbst behoben hat")
check(d._speicher_liste() is not None, "echte Prozessliste lesbar")

# ---- Prozessor ----
p = d._bremse_punkt({"last": 96.0, "takt": 60.0, "grad": 88.0, "programme": [(1000020, "encoder.exe", 70.0), (1000021, "svchost.exe", 12.0)]})
check(p["status"] == "warn" and "kill:1000020" in ids(p) and "kill:1000021" not in ids(p) and "staub" in ids(p), f"ausgelastet und gebremst: {p['wert']}")
p = d._bremse_punkt()
check(p["id"] == "bremse" and "% Last" in p["wert"], f"echte Messung: {p['wert']}")

# ---- Beheben, echt ----
q = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
name = d.psutil.Process(q.pid).name()
pt = d.P("leck", "system", "Speicherlecks", "warn", "", "", [], [d._kill_fix(q.pid, name, "")])
kp = d._kireste_punkt()
check(kp["status"] == "ok" and "66 °C" in " ".join(kp["details"]), f"Jarvis-KI: {kp['wert']}")
d._save(d.LAST_FILE, {"punkte": [pt, d._gpu_punkt(w), kp]})
r = d.fix("leck", f"kill:{q.pid}", {})
check(r.get("ok") and q.wait(10) is not None and r["punkt"]["fixes"] == [], f"Programm beenden: {r.get('meldung') or r}")
r = d.fix("gpu", "jarvis", {})
check(r.get("ok") and h.einst == {"an": False} and "jarvis" not in ids(r["punkt"]), f"Jarvis von der Karte: {r.get('meldung') or r}")
if os.name == "nt":
    x = d._win_speicher()
    check(0 < x["commit"] < x["grenze"] and 0 < x["treiber"] < 64, f"Windows-Speicherwerte: {x}")

# ---- Ganze Prüfung ----
s = d.scan()
check({"leck", "bremse", "kireste"} <= {p["id"] for p in s["punkte"]} and s["version"] == d.VERSION, "Punkte sind in der ganzen Prüfung dabei")

print(f"\n{len(fehler)} Fehler" + (": " + "; ".join(fehler) if fehler else ""))
sys.exit(1 if fehler else 0)
