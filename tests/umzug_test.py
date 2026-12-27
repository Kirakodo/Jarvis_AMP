"""Umzug auf einen anderen Server: alter und neuer Jarvis nebeneinander auf diesem Rechner, mit den echten Programmen.

Alter Server (127.0.0.2) = echtes HUD + Ersatz-Server der Schlussphase (assets/jarvis_umzug.py) + helfer.py danach.
Neuer Server (127.0.0.3) = debian/umzug_holen.py mit denselben Schritten wie debian/umzug.sh + echtes HUD.
Prüft: Code nur mit Passwort, Kopie bei laufendem Betrieb, Datenbanken erst am Schluss, Löschungen, Verweise, Abbruch, falscher Code,
Weiterleitung mit echter Absender-Adresse, Tunnel zum AMP-Panel (Attrappe), Anmeldung als Rechenhelfer.
Aufruf: python tests/umzug_test.py   (nur Linux, braucht openssl)
"""
import base64
import http.client
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
T = Path(tempfile.mkdtemp(prefix="umzug-"))
ALT, NEU = T / "alt", T / "neu"
PW = "geheim-für-den-Test"
AUTH = {"Authorization": "Basic " + base64.b64encode(f"jarvis:{PW}".encode()).decode()}
UMG = {k: v for k, v in os.environ.items() if not k.startswith(("JARVIS_", "OPENJARVIS_", "OLLAMA_")) and "proxy" not in k.lower()}
fehler, prozesse = [], []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was, flush=True)
    if not ok:
        fehler.append(was)


def port() -> int:
    with socket.socket() as s:
        s.bind(("", 0))
        return s.getsockname()[1]


PA, PN, PAMP = port(), port(), port()


class Amp(BaseHTTPRequestHandler):
    """AMP-Panel auf dem alten Server, lauscht nur lokal."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        b = b"AMP hier"
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


amp = ThreadingHTTPServer(("127.0.0.1", PAMP), Amp)
threading.Thread(target=amp.serve_forever, daemon=True).start()


def frage(host, p, pfad, body=None, kopf=None, quelle=None):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    c = http.client.HTTPSConnection(host, p, timeout=30, context=ctx, source_address=(quelle, 0) if quelle else None)
    try:
        c.request("POST" if body is not None else "GET", pfad, json.dumps(body) if body is not None else None,
                  {"Content-Type": "application/json", **(AUTH if kopf is None else kopf)})
        r = c.getresponse()
        t = r.read().decode("utf-8", "replace")
        try:
            return r.status, json.loads(t)
        except ValueError:
            return r.status, t
    finally:
        c.close()


def warte(tun, sek=60, was=""):
    t0 = time.time()
    while time.time() - t0 < sek:
        try:
            if x := tun():
                return x
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(0.3)
    print(f"     (Zeit abgelaufen: {was})", flush=True)
    return None


def umgebung(R, p, host, **mehr):
    tls = R / "data" / "tls"
    return {**UMG, "JARVIS_DATA_DIR": str(R / "data"), "JARVIS_HUD_PORT": str(p), "JARVIS_HUD_HOST": host, "JARVIS_HUD_PASSWORD": PW,
            "JARVIS_HUD_CERT": str(tls / "cert.pem"), "JARVIS_HUD_KEY": str(tls / "key.pem"), "JARVIS_EVENT_LOG": str(R / "events.log"),
            "JARVIS_SELFUPDATE": "1", "HF_HUB_OFFLINE": "1", "HOME": str(R), **mehr}


def start(R, name, cmd, env):
    log = open(R / f"{name}.log", "ab")
    p = subprocess.Popen([sys.executable, *map(str, cmd)], env=env, stdout=log, stderr=subprocess.STDOUT, cwd=R)
    prozesse.append(p)
    return p


def hud(R, p, host, **mehr):
    x = start(R, "hud", [R / "app/server/hud/hud_server.py"], umgebung(R, p, host, **mehr))
    if not warte(lambda: frage(host, p, "/login", kopf={})[0] in (200, 303), 90, "HUD startet"):
        print((R / "hud.log").read_text()[-3000:])
        sys.exit("HUD startet nicht")
    return x


def halt(p):
    p.send_signal(signal.SIGTERM)
    try:
        p.wait(15)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def holer(schritt, code, **mehr):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "debian/umzug_holen.py"), schritt, str(NEU)], capture_output=True, text=True, timeout=300,
                       env={**UMG, "JARVIS_UMZUG_CODE": code, **mehr})
    return r.returncode, r.stdout + r.stderr


def schlussphase(altes_hud):
    """Macht, was start.sh auf data/umzug.req hin macht: Dienste anhalten, Ersatz-Server starten."""
    def lauf():
        warte(lambda: (ALT / "data/umzug.req").exists(), 60, "umzug.req")
        halt(altes_hud)
        (ALT / "data/umzug.req").unlink(missing_ok=True)
        env = umgebung(ALT, PA, "127.0.0.2")
        erg["p"] = start(ALT, "umzug", ["-I", ALT / "app/server/hud/assets/jarvis_umzug.py", "schluss", PA, ALT], env)
    erg = {}
    t = threading.Thread(target=lauf)
    t.start()
    return t, erg


try:
    for R in (ALT, NEU):
        (R / "app").mkdir(parents=True)
        (R / "data/tls").mkdir(parents=True)
        shutil.copytree(ROOT / "server", R / "app/server", ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
        (R / "app/server/hud/autoupdate.flag").write_text("0")
    d = ALT / "data"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", d / "tls/key.pem", "-out", d / "tls/cert.pem", "-days", "30",
                    "-subj", "/CN=jarvis", "-addext", "subjectAltName=DNS:jarvis"], check=True, capture_output=True)
    (d / "notizen").mkdir()
    for i in range(1500):
        (d / "notizen" / f"n{i}.txt").write_text(f"Notiz {i}")
    (d / "gross.bin").write_bytes(os.urandom(5_000_000))
    (d / "mit leer und ü.txt").write_text("ü")
    (d / "wird-geloescht.txt").write_text("weg")
    os.symlink(ALT / "data/gross.bin", d / "verweis")
    with sqlite3.connect(d / "eigene.db") as db:
        db.execute("CREATE TABLE t(x)")
        db.executemany("INSERT INTO t VALUES(?)", [(i,) for i in range(1000)])
    (d / "logs").mkdir()
    (d / "logs/alt.log").write_text("bleibt hier")

    print("== Alter Server ==", flush=True)
    h1 = hud(ALT, PA, "127.0.0.2", JARVIS_PUBLIC_HOST="jarvis.example.org,127.0.0.2")
    s, j = frage("127.0.0.2", PA, "/j/umzug")
    check(s == 200 and j["art"] == "alt" and not j["grund"], f"Fenster: Umzug von hier möglich ({j.get('grund')!r})")
    check(frage("127.0.0.2", PA, "/j/umzug", kopf={})[0] == 401, "ohne Anmeldung kein Zugriff auf den Umzug")
    s, j = frage("127.0.0.2", PA, "/j/umzug", {"aktion": "messen"})
    check(s == 200 and j["bytes"] > 5_000_000 and j["teile"], f"Platz gemessen: {j.get('bytes')} Bytes, {len(j.get('teile', []))} Teile")
    check(frage("127.0.0.2", PA, "/j/umzug", {"aktion": "code", "passwort": "falsch", "adresse": "127.0.0.2"})[0] == 403, "Code nur mit richtigem Passwort")
    s, j = frage("127.0.0.2", PA, "/j/umzug", {"aktion": "code", "passwort": PW, "adresse": "127.0.0.2"})
    check(s == 200 and "install-server.sh | bash -s -- --umzug " in j.get("befehl", ""), "fertiger Befehl mit Code")
    code = j["befehl"].split("--umzug ")[1].split()[0]
    check(code not in (d / "umzug.json").read_text() and json.loads(base64.urlsafe_b64decode(code + "==="))["k"] not in (d / "umzug.json").read_text(),
          "gespeichert ist nur eine Prüfsumme des Codes")
    check(frage("127.0.0.2", PA, "/j/umzug/holen/liste")[0] == 401, "Daten nur mit Umzugscode, auch nicht mit dem HUD-Passwort")
    # AMP-Panel als Ziel wie aus den Einstellungen
    u = json.loads((d / "umzug.json").read_text())
    u["ziele"] = [f"127.0.0.1:{PAMP}"]
    (d / "umzug.json").write_text(json.dumps(u))

    print("== Daten holen, alter Jarvis läuft weiter ==", flush=True)
    c, t = holer("pruefen", code)
    check(c == 0 and "Platz reicht" in t, "Prüfung sagt, was umzieht und ob der Platz reicht" + ("" if c == 0 else "\n" + t))
    c, t = holer("env", code)
    check(c == 0 and f'JARVIS_HUD_PASSWORD="{PW}"' in t and 'JARVIS_PUBLIC_HOST="jarvis.example.org"' in t, "Einstellungen ziehen mit, die alte IP nicht")
    c, t = holer("holen", code)
    n = NEU / "data"
    check(c == 0 and len(list((n / "notizen").iterdir())) == 1500 and (n / "gross.bin").read_bytes() == (d / "gross.bin").read_bytes(), "Dateien sind da" + ("" if c == 0 else "\n" + t))
    check(not (n / "eigene.db").exists(), "Datenbanken noch nicht (könnten halb geschrieben sein)")
    check((n / "mit leer und ü.txt").read_text() == "ü" and not (n / "logs/alt.log").exists(), "Umlaute gehen, Protokolle bleiben da")
    check(os.readlink(n / "verweis") == str(NEU / "data/gross.bin"), "Verweise zeigen auf den neuen Ordner")
    check(warte(lambda: frage("127.0.0.2", PA, "/j/umzug")[1]["stand"] == "holt", 5), "Fenster zeigt „holt gerade die Daten“")
    falsch = json.loads(base64.urlsafe_b64decode(code + "==="))
    falsch["f"] = ["00" * 32]
    c, t = holer("holen", base64.urlsafe_b64encode(json.dumps(falsch).encode()).decode())
    check(c == 1 and "Zertifikat" in t, "fremdes Zertifikat: Der Schlüssel geht nicht raus")

    print("== Abbruch: alter Jarvis startet wieder ==", flush=True)
    (d / "wird-geloescht.txt").unlink()
    (d / "notizen/n1.txt").write_text("geändert")
    th, erg = schlussphase(h1)
    c, t = holer("schluss", code)
    th.join()
    check(c == 0, "Schlussphase holt den Rest" + ("" if c == 0 else "\n" + t))
    s, j = frage("127.0.0.2", PA, "/irgendwas", kopf={"Accept": "application/json"})
    check(s == 503 and j.get("jarvis_wartung"), "wer jetzt anklopft, bekommt „Jarvis zieht um“")
    check(sqlite3.connect(n / "eigene.db").execute("SELECT count(*) FROM t").fetchone()[0] == 1000 and (n / "jarvis.db").exists() == (d / "jarvis.db").exists(),
          "Datenbanken sind jetzt da")
    check(not (n / "wird-geloescht.txt").exists() and (n / "notizen/n1.txt").read_text() == "geändert", "Gelöschtes und Geändertes stimmt")
    c, t = holer("abbruch", code)
    check(c == 0 and erg["p"].wait(20) == 1 and not (d / "helfer.json").exists(), "Abbruch: Ersatz-Server endet, start.sh startet Jarvis normal")
    h1 = hud(ALT, PA, "127.0.0.2")
    check(frage("127.0.0.2", PA, "/j/umzug")[0] == 200, "alter Jarvis läuft wieder normal")

    print("== Umzug fertig machen ==", flush=True)
    s, j = frage("127.0.0.2", PA, "/j/umzug", {"aktion": "code", "passwort": PW, "adresse": "127.0.0.2"})
    code = j["befehl"].split("--umzug ")[1].split()[0]
    u = json.loads((d / "umzug.json").read_text())
    u["ziele"] = [f"127.0.0.1:{PAMP}"]
    (d / "umzug.json").write_text(json.dumps(u))
    for s_ in ("pruefen", "holen"):
        c, t = holer(s_, code)
        check(c == 0, f"zweiter Versuch: {s_}" + ("" if c == 0 else "\n" + t))
    th, erg = schlussphase(h1)
    c, t = holer("schluss", code)
    th.join()
    check(c == 0, "zweiter Versuch: schluss" + ("" if c == 0 else "\n" + t))
    h2 = hud(NEU, PN, "127.0.0.3", JARVIS_BETRIEB="debian")
    c, t = holer("fertig", code, JARVIS_NEU_PORT=str(PN), JARVIS_NEU_HOST="127.0.0.3")
    check(c == 0 and erg["p"].wait(20) == 0, "alter Server hat den neuen geprüft und übernimmt die Weiterleitung" + ("" if c == 0 else "\n" + t))
    hj = json.loads((d / "helfer.json").read_text())
    check(hj["host"] == "127.0.0.3" and hj["port"] == PN and hj["ziele"] == [f"127.0.0.1:{PAMP}"], "helfer.json stimmt")
    check(not json.loads((d / "umzug.json").read_text()).get("hash"), "der Umzugscode gilt danach nicht mehr")
    check((d / "gross.bin").exists() and (d / "eigene.db").exists(), "auf dem alten Server ist nichts gelöscht")

    print("== Danach ==", flush=True)
    start(ALT, "helfer", ["-I", ALT / "app/server/helfer.py", PA, ALT], umgebung(ALT, PA, "127.0.0.2"))
    s = warte(lambda: frage("127.0.0.2", PA, "/j/umzug")[1], 30, "Weiterleitung")
    check(s and s.get("art") == "neu", "alte Adresse führt zum neuen Jarvis")
    for _ in range(12):
        frage("127.0.0.2", PA, "/j/umzug", kopf={"Authorization": "Basic " + base64.b64encode(b"x:falsch").decode()}, quelle="127.0.0.9")
    check(frage("127.0.0.2", PA, "/j/umzug", quelle="127.0.0.9")[0] == 429 and frage("127.0.0.2", PA, "/j/umzug", quelle="127.0.0.8")[0] == 200,
          "falsche Passwörter sperren nur den, der sie eingibt, nicht alle hinter der Weiterleitung")
    check(frage("127.0.0.3", PN, "/j/umzug/wer", {"port": 1, "ip": "1.2.3.4"})[0] == 401, "Absender melden darf nur der alte Server")
    check(warte(lambda: "ist hier über" in (NEU / "hud.log").read_text(), 40, "Tunnel"), "Tunnel zum AMP-Panel steht")
    tp = int(re.search(r"ist hier über 127\.0\.0\.1:(\d+)", (NEU / "hud.log").read_text())[1])
    c = http.client.HTTPConnection("127.0.0.1", tp, timeout=20)
    c.request("GET", "/")
    check(tp != PAMP and c.getresponse().read() == b"AMP hier", "AMP-Panel des alten Servers antwortet durch den Tunnel (Port war hier belegt)")
    w = warte(lambda: (x := frage("127.0.0.3", PN, "/j/umzug")[1])["rechnet"] and x["fertig"] and x, 60, "Rechenhelfer")
    check(w, "alter Server ist als Rechenhelfer angemeldet, Umzug gemeldet")
    s, j = frage("127.0.0.3", PN, "/j/umzug", {"aktion": "code", "passwort": PW, "adresse": "127.0.0.3"})
    check(s == 409, "vom neuen Server aus nicht gleich noch einmal umziehen")
    check("pre>" in frage("127.0.0.3", PN, "/j/umzug/fenster")[1], "Fenster Umzug kommt")
finally:
    for p in prozesse:
        if p.poll() is None:
            p.kill()
            p.wait()
    amp.shutdown()
    if fehler:
        for x in (ALT / "umzug.log", ALT / "helfer.log", NEU / "hud.log"):
            if x.exists():
                print(f"--- {x.name}\n{x.read_text(errors='replace')[-2500:]}")
    shutil.rmtree(T, ignore_errors=True)

print(f"\n{len(fehler)} Fehler" if fehler else "\nAlles in Ordnung")
sys.exit(1 if fehler else 0)
