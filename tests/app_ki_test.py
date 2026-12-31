"""KI direkt in der Handy-App (KiLokal.java): Start, Antwort Stück für Stück, Stopp, Speicher freigeben, Modell laden mit Fortsetzen und Prüfsumme.

Kein Handy nötig, aber Java (javac); holt org.json von Maven. Statt llama-server läuft tests/handy/llama_attrappe.py.
Aufruf: python tests/app_ki_test.py
Mit echtem Programm und Modell:  KI_ECHT=/pfad/llama-server KI_MODELL=/pfad/modell.gguf python tests/app_ki_test.py
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis"
HELFER = ROOT / "android" / "helfer"
fehl = 0


def check(ok, was):
    global fehl
    fehl += not ok
    print(("ok   " if ok else "FEHL ") + was)


# Was zusammenpassen muss, damit die App das Programm überhaupt findet und starten darf
ki, bau = (APP / "HandyKi.java").read_text("utf-8"), (HELFER / "ki_bauen.sh").read_text("utf-8")
wf, gradle = (ROOT / ".github/workflows/android-app.yml").read_text("utf-8"), (ROOT / "android/app/build.gradle").read_text("utf-8")
namen = set(re.findall(r"libjarvis_ki\w*\.so", ki))
check(namen == {"libjarvis_ki.so", "libjarvis_ki_neu.so"} and all(f"arm64-v8a {n[3:-3]} " in bau and f"$VON/{n}" in wf for n in namen), "KI-Programme werden gebaut und in die App gelegt")
check("useLegacyPackaging = true" in gradle, "App packt das KI-Programm aus (sonst nicht startbar)")
netz = (ROOT / "android/app/src/main/res/xml/netz.xml").read_text("utf-8")
check(re.findall(r">([\d.]+)</domain>", netz) == ["127.0.0.1"] and '<base-config cleartextTrafficPermitted="false"' in netz
      and "@xml/netz" in (ROOT / "android/app/src/main/AndroidManifest.xml").read_text("utf-8"), "unverschlüsselt nur auf dem Handy selbst")
haupt = (APP / "MainActivity.java").read_text("utf-8")
hud = (ROOT / "server/hud/index.html").read_text("utf-8")
bruecke = set(re.findall(r"@JavascriptInterface public \w+ (ki\w+)\(", haupt))
check(bruecke and set(re.findall(r"JarvisApp\.(ki[A-Z]\w+)", hud)) == bruecke, f"HUD und App kennen dieselben Befehle: {sorted(bruecke)}")
check(haupt.count("HandyKi.beenden()") >= 2 and "HandyKi.beenden()" in (APP / "BackgroundService.java").read_text("utf-8"), "Beenden und knapper Speicher geben die KI frei")

if not shutil.which("javac"):
    check(not os.environ.get("CI"), "Java fehlt: KiLokal nicht geprüft")
    sys.exit(1 if fehl else 0)
jar = Path(tempfile.gettempdir()) / "org-json-20261213.jar"
if not jar.is_file():
    for n in range(6):   # Maven bremst manchmal (429)
        try:
            jar.write_bytes(urllib.request.urlopen("https://repo1.maven.org/maven2/org/json/json/20261213/json-20261213.jar", timeout=60).read())
            break
        except OSError as exc:
            print("     org.json:", exc)
            time.sleep(5 * (n + 1))
tmp = Path(tempfile.mkdtemp(prefix="app-ki-"))
daten = os.urandom(3_000_000)


class H(BaseHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def do_GET(self):
        d = {"/gut": daten, "/falsch": daten[:-1] + b"x", "/gross": daten + b"mehr"}[self.path]
        ab = int((re.match(r"bytes=(\d+)-", self.headers.get("Range") or "") or [0, 0])[1])
        self.send_response(206 if ab else 200)
        self.send_header("Content-Length", str(len(d) - ab))
        self.end_headers()
        try:
            self.wfile.write(d[ab:])
        except OSError:
            pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
env = {k: v for k, v in os.environ.items() if k not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS") and not k.lower().endswith("_proxy")}
env["ATTRAPPE"] = str(tmp)
try:
    c = subprocess.run(["javac", "-encoding", "UTF-8", "-cp", str(jar), "-d", str(tmp / "java"), str(APP / "KiLokal.java"), str(ROOT / "tests/app_ki/KiProbe.java")], capture_output=True, text=True, env=env)
    check(c.returncode == 0, "übersetzt " + c.stderr[-900:])
    echt = os.environ.get("KI_ECHT")
    modell = Path(os.environ.get("KI_MODELL") or tmp / "gut.gguf")
    if not echt:
        modell.write_bytes(b"GGUF")
    prog = [echt] if echt else [sys.executable, str(ROOT / "tests/handy/llama_attrappe.py")]
    r = subprocess.run(["java", "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-cp", f"{tmp / 'java'}{os.pathsep}{jar}", "de.devsven.jarvis.KiProbe", str(tmp), str(modell), f"http://127.0.0.1:{srv.server_port}/",
                        hashlib.sha256(daten).hexdigest(), str(len(daten)), "echt" if echt else "attrappe", *prog], capture_output=True, text=True, encoding="utf-8", env=env, timeout=170)
    print(r.stdout + r.stderr[-1500:])
    fehl += r.stdout.count("FEHL ")
    check(r.returncode == 0 and r.stdout.count("ok   ") >= 15, "alle Schritte gelaufen")
    if not echt:
        import json
        s = [json.loads(z) for z in (tmp / "starts.jsonl").read_text("utf-8").splitlines()][0]
        q = [json.loads(z) for z in (tmp / "fragen.jsonl").read_text("utf-8").splitlines() if "messages" in z]
        a = s["args"]
        check(a[a.index("--host") + 1] == "127.0.0.1" and s["key"] and all(x["schluessel"] for x in q), "nur auf dem Handy und nur mit Schlüssel erreichbar")
        check(a[a.index("--ctx-checkpoints") + 1] != "0" and "--no-repack" not in a, "Anfang wird wiederverwendet")
        check(all(x["temperature"] == 0 and x["chat_template_kwargs"] == {"enable_thinking": False} and x["max_tokens"] <= 1000 for x in q), "Anfrage: ohne Nachdenken, begrenzt")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("ALLES OK" if not fehl else f"{fehl} FEHLER")
sys.exit(1 if fehl else 0)
