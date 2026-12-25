"""Durchlauf Server <-> Jarvis-Knoten mit echten HUD-Diensten (kein Pi nötig).

* "AMP-Server": hud_server.py im Server-Betrieb mit Passwort und eigenem Zertifikat (HTTPS)
* "Pi": hud_server.py im PC-Betrieb (pinnt das Zertifikat per Fingerabdruck) + client/knoten.py
* Prüft: Knoten meldet sich (/j/knoten online), Aufträge info/usb/befehl laufen über den Server bis zum Knoten und zurück.
Aufruf: python tests/knoten_e2e_test.py   (braucht openssl)
"""
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
import base64
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRV_PORT, PC_PORT, PW = 8831, 8832, "testpasswort-123"
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg, flush=True)
    if not ok:
        fehler.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="knoten-e2e-"))
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(tmp / "key.pem"), "-out", str(tmp / "cert.pem"),
                "-days", "2", "-subj", "/CN=jarvis"], check=True, capture_output=True)
fp = subprocess.run(["openssl", "x509", "-in", str(tmp / "cert.pem"), "-noout", "-fingerprint", "-sha256"], check=True,
                    capture_output=True, text=True).stdout.strip().split("=", 1)[1]


def hud_copy(dest: Path) -> None:
    dest.mkdir(parents=True)
    for f in ("hud_server.py", "index.html"):
        shutil.copy2(ROOT / "server" / "hud" / f, dest / f)
    shutil.copytree(ROOT / "server" / "hud" / "assets", dest / "assets")
    (dest / "autoupdate.flag").write_text("0", encoding="ascii")


base_env = {k: v for k, v in os.environ.items() if not k.startswith(("JARVIS_", "OPENJARVIS_")) and k.lower() not in ("https_proxy", "http_proxy", "all_proxy")}
base_env.update(HF_HUB_OFFLINE="1", PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
procs = []
srv = tmp / "srv"
hud_copy(srv)
procs.append(subprocess.Popen([sys.executable, "-I", "hud_server.py"], cwd=srv, stdout=open(srv / "out.log", "wb"), stderr=open(srv / "err.log", "wb"),
                              env={**base_env, "JARVIS_HUD_PORT": str(SRV_PORT), "JARVIS_HUD_CERT": str(tmp / "cert.pem"),
                                   "JARVIS_HUD_KEY": str(tmp / "key.pem"), "JARVIS_HUD_PASSWORD": PW}))
home = tmp / "pi"
cfg = home / ".openjarvis"
hud_copy(cfg / "hud")
(cfg / "launcher").mkdir()
for f in ("knoten.py", "knoten_setup.py", "knoten_leicht.py", "start-jarvis.sh"):
    shutil.copy2(ROOT / "client" / f, cfg / "launcher" / f)
(cfg / "remote.json").write_text(json.dumps({"url": f"https://127.0.0.1:{SRV_PORT}", "password": PW, "fingerprint": fp, "name": "Test-Pi"}))
procs.append(subprocess.Popen([sys.executable, "-I", "hud_server.py"], cwd=cfg / "hud", stdout=open(cfg / "hud" / "out.log", "wb"),
                              stderr=open(cfg / "hud" / "err.log", "wb"),
                              env={**base_env, "HOME": str(home), "JARVIS_HUD_PORT": str(PC_PORT), "JARVIS_BACKEND": f"https://127.0.0.1:{SRV_PORT}/api",
                                   "JARVIS_BACKEND_PASSWORD": PW, "JARVIS_BACKEND_CERT": str(cfg / "jarvis-server.pem"),
                                   "JARVIS_BACKEND_FINGERPRINT": fp}))

ctx = ssl.create_default_context(cafile=str(tmp / "cert.pem"))
ctx.check_hostname = False
op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
AUTH = {"Authorization": "Basic " + base64.b64encode(f"jarvis:{PW}".encode()).decode(), "Content-Type": "application/json"}


def api(path, body=None, timeout=60):
    r = urllib.request.Request(f"https://127.0.0.1:{SRV_PORT}{path}", data=json.dumps(body).encode() if body is not None else None, headers=AUTH)
    with op.open(r, timeout=timeout) as resp:
        return json.loads(resp.read())


def up(port, https):
    try:
        if https:
            api("/stats", timeout=3)
        else:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/stats", timeout=3).close()
        return True
    except Exception:  # noqa: BLE001
        return False


try:
    end = time.time() + 90
    while time.time() < end and not (up(SRV_PORT, True) and up(PC_PORT, False)):
        time.sleep(1)
    check(up(SRV_PORT, True) and up(PC_PORT, False), "Server (HTTPS) und HUD-Dienst am Pi laufen")
    procs.append(subprocess.Popen([sys.executable, "-I", str(cfg / "launcher" / "knoten.py")], stdout=open(tmp / "knoten.log", "wb"), stderr=subprocess.STDOUT,
                                  env={**base_env, "HOME": str(home), "JARVIS_HUD_PORT": str(PC_PORT)}))
    kn = []
    end = time.time() + 40
    while time.time() < end and not kn:
        kn = [k for k in api("/j/knoten").get("knoten") or [] if k["online"]]
        time.sleep(1)
    check(bool(kn) and kn[0]["name"] == "Test-Pi", f"Knoten meldet sich am Server: {kn}")
    kid = kn[0]["id"] if kn else ""
    time.sleep(4)  # erste Abfrage liefert nur den Stand
    r = api("/j/knoten", {"aktion": "info", "id": kid})
    check(r.get("ok") and r["daten"]["ram_mb"][1] > 0, f"Zustand vom Knoten: {str(r)[:160]}")
    r = api("/j/knoten", {"aktion": "usb", "id": kid})
    check(r.get("ok") and isinstance(r["daten"].get("usb"), list), f"USB vom Knoten: {str(r)[:120]}")
    r = api("/j/knoten", {"aktion": "befehl", "id": kid, "befehl": "echo vom-knoten"})
    check(r.get("ok") and "vom-knoten" in r["daten"]["ausgabe"], f"Befehl auf dem Knoten: {r}")
    r = api("/j/knoten", {"aktion": "name", "id": kid, "name": "Keller"})
    check(api("/j/knoten")["knoten"][0]["name"] == "Keller", "Umbenennen")
    # Leichte Version (alte Pis): ohne HUD-Dienst direkt am Server, Aktionen aus hud_server.py gezogen
    alt = tmp / "pi-alt"
    al = alt / ".openjarvis" / "launcher"
    al.mkdir(parents=True)
    for f in ("knoten.py", "knoten_setup.py", "knoten_leicht.py"):
        shutil.copy2(ROOT / "client" / f, al / f)
    subprocess.run([sys.executable, "-I", str(al / "knoten_leicht.py"), "--aktionen", str(ROOT / "server/hud/hud_server.py"), str(al / "knoten_aktionen.py")], check=True)
    (alt / ".openjarvis" / "remote.json").write_text(json.dumps({"url": f"https://127.0.0.1:{SRV_PORT}", "password": PW, "fingerprint": fp, "name": "Alter-Pi"}))
    aenv = {**base_env, "HOME": str(alt)}
    r = subprocess.run([sys.executable, "-I", str(al / "knoten.py"), "--pruefen"], env=aenv, capture_output=True, text=True, timeout=60)
    check(r.returncode == 0, f"leichte Version: Probelauf {r.stderr[-300:]}")
    procs.append(subprocess.Popen([sys.executable, "-I", str(al / "knoten.py")], stdout=open(tmp / "alt.log", "wb"), stderr=subprocess.STDOUT, env=aenv))
    kl = []
    end = time.time() + 30
    while time.time() < end and not kl:
        kl = [k for k in api("/j/knoten").get("knoten") or [] if k["online"] and k["leicht"]]
        time.sleep(1)
    check(bool(kl) and kl[0]["name"] == "Alter-Pi", f"leichter Knoten meldet sich: {kl}")
    lid = kl[0]["id"] if kl else ""
    time.sleep(4)
    r = api("/j/knoten", {"aktion": "info", "id": lid})
    check(r.get("ok") and r["daten"].get("leicht") and "karte" in r["daten"], f"leichter Knoten: Zustand {str(r)[:160]}")
    r = api("/j/knoten", {"aktion": "befehl", "id": lid, "befehl": "echo leicht"})
    check(r.get("ok") and "leicht" in r["daten"]["ausgabe"], "leichter Knoten: Befehl")
    r = api("/j/knoten", {"aktion": "thinkkira", "id": lid})
    check("leichte Version" in str(r.get("fehler")), f"leichter Knoten: sagt klar, was nicht geht: {r}")
    r = api("/j/geraet-befehl", {"geraet": lid, "befehl": "update"})
    check(r.get("ok"), f"leichter Knoten: Update-Befehl {r}")
    for p in (srv / "err.log", cfg / "hud" / "err.log"):
        t = p.read_text(encoding="utf-8", errors="replace")
        check("Traceback" not in t, f"keine Fehler in {p.parent.name}/err.log" + ("" if "Traceback" not in t else ":\n" + t[-2000:]))
finally:
    for p in procs:
        p.terminate()
    for p in procs:
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    print((tmp / "knoten.log").read_text(errors="replace")[-1500:] if (tmp / "knoten.log").exists() else "")

print()
if fehler:
    print(f"{len(fehler)} FEHLER")
    sys.exit(1)
print("Alles OK")
