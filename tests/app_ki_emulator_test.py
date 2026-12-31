"""KI direkt in der Handy-App im echten Android (Emulator): Die echte App startet, lädt ein (winziges) Modell, startet das KI-Programm,
antwortet über die HUD-Brücke, bricht ab, gibt im Hintergrund den Speicher frei und stürzt nicht ab.

Aufruf: python tests/app_ki_emulator_test.py <app-handy-debug.apk>      (genau ein laufender Emulator, adb im PATH)
"""
import hashlib
import http.server
import json
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

PAKET = "de.devsven.jarvis"
TEST = {"url": "https://huggingface.co/ggml-org/models/resolve/main/tinyllamas/stories260K.gguf", "bytes": 1185376,
        "sha": "270cba1bd5109f42d03350f60406024560464db173c0e387d91f0426d3bd256d", "ram": 500}
tmp, fehler, post = Path(tempfile.mkdtemp(prefix="app-ki-emu-")), [], {}

SEITE = """<!doctype html><meta charset=utf-8><title>Jarvis</title><body>Test<script>
if (/offline=1/.test(location.search)) fetch("/ergebnis/kopie", { method: "POST", body: JSON.stringify({ merk: localStorage.getItem("merk"), da: !!window.JarvisApp }) });
else { localStorage.setItem("merk", "ja"); los(); }
function los() {
const st = () => JSON.parse(JarvisApp.kiStand()), warte = ms => new Promise(r => setTimeout(r, ms)), W = {};
const melde = (n, d) => fetch("/ergebnis/" + n, { method: "POST", body: JSON.stringify(d) });
window.__kiTeil = (i, t) => W[i].teile.push(t); window.__kiEnde = (i, j) => W[i].zu(JSON.parse(j));
const frage = (i, t, n) => new Promise(zu => { W[i] = { teile: [], zu: r => zu({ ...r, teile: W[i].teile }) }; JarvisApp.kiFrage(i, JSON.stringify({ messages: [{ role: "user", content: t }], max_tokens: n })); });
(async () => {
  try {
    await melde("start", { api: JarvisApp.api(), stand: st() });
    JarvisApp.kiErlaubt(true); const f = JarvisApp.kiLaden(true); let s;
    for (let i = 0; i < 240; i++) { s = st(); if (s.da && !s.laedt || s.fehler) break; await warte(500); }
    await melde("geladen", { f, stand: s });
    melde("antwort", { r: await frage("a", "Once upon a time", 30), stand: st() });
    const p = frage("b", "Tell me a very long story", 1000); await warte(400); JarvisApp.kiStopp("b"); await melde("stopp", await p);
    let zu; const fertig = new Promise(r => zu = r); window.__sprich = (i, was) => { if (was !== "start") zu(was); };
    JarvisApp.sprich("s1", "Hallo, hier ist Jarvis.", 1, 1); await melde("stimme", await Promise.race([fertig, warte(40000).then(() => "nichts")]));
    await melde("danach", { r: await frage("c", "Once upon a time", 10), stand: st() });
  } catch (e) { melde("fehler", String(e)); }
})();
}
</script></body></html>"""


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + str(was), flush=True)
    if not ok:
        fehler.append(was)


def adb(*a, timeout=120, **k):
    r = subprocess.run(["adb", *a], capture_output=True, text=True, errors="replace", timeout=timeout, **k)
    return r.stdout + r.stderr


def bis(f, dauer):
    t0 = time.time()
    while time.time() - t0 < dauer:
        if r := f():
            return r
        time.sleep(1)
    return f()


aus = False


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def antwort(self, code, b, art="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", art)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):  # noqa: N802
        print("     GET", self.path, "(Server aus)" if aus else "", flush=True)
        if aus:   # wie ein gestoppter Server: Verbindung zu, keine Antwort
            self.close_connection = True
            return
        self.antwort(200, SEITE.encode(), "text/html") if self.path.split("?")[0] == "/" else self.antwort(404, b"{}")

    def do_POST(self):  # noqa: N802
        b = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.startswith("/ergebnis/"):
            post[self.path.split("/")[-1]] = json.loads(b)
            print("    ", self.path, b.decode("utf-8", "replace")[:600], flush=True)
        self.antwort(200, b"{}")

    def log_message(self, *a):
        pass


subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650", "-subj", "/CN=jarvis", "-keyout", tmp / "k.pem", "-out", tmp / "c.pem"], check=True, capture_output=True)
fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert((tmp / "c.pem").read_text())).hexdigest()
srv = http.server.ThreadingHTTPServer(("0.0.0.0", 0), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(tmp / "c.pem", tmp / "k.pem")
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()

laeuft = lambda: "libjarvis_ki" in adb("shell", "ps -A -o NAME,ARGS")  # noqa: E731
# Direkt nach dem Start hat der Emulator oft noch kein Netz
check(bis(lambda: "1 received" in adb("shell", "ping -c 1 -W 2 10.0.2.2"), 90), "Emulator hat Netz")
print(adb("install", "-r", "-g", sys.argv[1], timeout=300))
adb("logcat", "-c")
(tmp / "t.json").write_text(json.dumps(TEST) + "\n")
adb("push", str(tmp / "t.json"), "/data/local/tmp/t.json")
print(adb("shell", f"run-as {PAKET} sh -c 'mkdir -p files; cat /data/local/tmp/t.json > files/ki_test.json; cat files/ki_test.json'"))
print(adb("shell", "am", "start", "-W", "-n", f"{PAKET}/.MainActivity", "--es", "einrichten_url", f"https://10.0.2.2:{srv.server_address[1]}", "--es", "einrichten_fp", fp))

if not bis(lambda: "start" in post, 90):
    check(False, "App startet und zeigt das HUD")
    Path("bilder").mkdir(exist_ok=True)
    with open("bilder/start.png", "wb") as f:
        subprocess.run(["adb", "exec-out", "screencap", "-p"], stdout=f, timeout=60)
    pid = adb("shell", "pidof", PAKET).strip()
    print(adb("logcat", "-d", f"--pid={pid}")[-9000:])
    print("\n".join(z for z in adb("logcat", "-d").splitlines() if "chromium" in z.lower() or "cr_" in z or "webview" in z.lower())[-6000:])
    sys.exit(1)
check(True, "App startet und zeigt das HUD")
s = post.get("start", {})
check(s.get("api", 0) >= 29 and s.get("stand", {}).get("geht") is True, f"KI-Programm passt zu diesem Handy: {s}")
check(bis(lambda: "geladen" in post, 150) and post["geladen"]["f"] == "" and post["geladen"]["stand"]["da"] and not post["geladen"]["stand"]["fehler"], "Modell geladen und geprüft")
check(bis(lambda: "antwort" in post, 90), "Antwort kam an")
r = post.get("antwort", {}).get("r", {})
check(r.get("text") and r.get("teile") and "".join(r["teile"]) == r["text"] and r.get("tempo", 0) > 0, f"Antwort Stück für Stück vom Handy: {str(r)[:300]}")
check(bis(lambda: "stopp" in post, 60) and post["stopp"].get("fehler") == "abgebrochen", "Stopp bricht ab")
check(bis(lambda: "stimme" in post, 60) and post["stimme"] in ("ende", "fehler"), f"Stimme vom Handy meldet sich: {post.get('stimme')} (fehler = der Emulator hat keine deutsche Stimme)")
check(bis(lambda: "danach" in post, 60) and post["danach"]["r"].get("text") and post["danach"]["stand"]["laeuft"], "danach geht die nächste Frage")
check("fehler" not in post, post.get("fehler", "keine Fehler in der Seite"))
check(laeuft(), "KI-Programm läuft, solange die App offen ist")
adb("shell", "input", "keyevent", "HOME")
check(bis(lambda: not laeuft(), 90), "1 Minute im Hintergrund: Programm beendet, Speicher frei")
print(adb("shell", "am", "start", "-W", "-n", f"{PAKET}/.MainActivity"))
time.sleep(5)
check(PAKET in adb("shell", "dumpsys activity activities | grep -i resumedactivity"), "App geht wieder auf")
# Server beim Öffnen nicht da: die Oberfläche kommt aus der Kopie auf dem Handy, unter derselben Adresse
aus = True
adb("shell", "am", "force-stop", PAKET)
print(adb("shell", "am", "start", "-W", "-n", f"{PAKET}/.MainActivity"))
check(bis(lambda: "kopie" in post, 60) and post["kopie"] == {"merk": "ja", "da": True}, f"Server aus: Jarvis geht trotzdem auf, mit denselben Daten: {post.get('kopie')}")
aus = False
log = adb("logcat", "-d", "-b", "crash")
check(PAKET not in log, "kein Absturz " + log[-1500:] if PAKET in log else "kein Absturz")
if fehler:
    print(adb("logcat", "-d", "-t", "300")[-9000:])
print("ALLES OK" if not fehler else f"{len(fehler)} FEHLER")
sys.exit(1 if fehler else 0)
