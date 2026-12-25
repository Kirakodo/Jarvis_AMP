#!/usr/bin/env python3
"""Einrichtung eines Jarvis-Knotens ohne Bildschirm (läuft als root, nur Standardbibliothek).

Drei Wege, alle gleichwertig:
1. Datei jarvis.txt auf der SD-Karte (Boot-Partition, am PC lesbar): WLAN, Jarvis-Adresse, Passwort eintragen.
2. Einrichtungsseite im Browser: http://jarvis-knoten.local (im Heimnetz) oder über den Hotspot „Jarvis-Setup“
   (Passwort jarvis-setup, Seite http://10.42.0.1), den der Knoten aufmacht, wenn er kein Netz findet.
   Beschreibt Jarvis die Karte selbst (Geräte → Raspberry Pi), ist jarvis.txt schon ausgefüllt: nur noch Strom an.
3. Per SSH/Tastatur: sudo jarvis-knoten-setup (fragt alles im Terminal ab).

Netz: Kabel und WLAN dürfen beide da sein. Steckt ein Kabel, geht alles darüber, sonst über WLAN (eingebaut oder Stick).
Das wechselt auch im Betrieb von selbst (NetworkManager: Kabel hat Vorrang, WLAN verbindet sich immer wieder neu).

Aufruf: knoten_setup.py --dienst   (beim Start, wartet bis eingerichtet)
        knoten_setup.py            (im Terminal fragen)   --neu: Verbindung vergessen und neu einrichten
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import pwd
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

USER = os.environ.get("JARVIS_KNOTEN_USER", "jarvis")
BOOT_TXT = [Path("/boot/firmware/jarvis.txt"), Path("/boot/jarvis.txt")]
STATE = Path("/var/lib/jarvis-knoten")
HOTSPOT_SSID, HOTSPOT_PW, HOTSPOT_CON = "Jarvis-Setup", "jarvis-setup", "jarvis-setup"
WLAN_CON = "jarvis-wlan"
KEYS = ("NAME", "WLAN_NAME", "WLAN_PASSWORT", "WLAN_LAND", "JARVIS_ADRESSE", "JARVIS_PASSWORT", "FINGERABDRUCK", "SSH", "PI_PASSWORT")
SECRET = ("WLAN_PASSWORT", "JARVIS_PASSWORT", "PI_PASSWORT")
_lock = threading.Lock()
_status = {"text": "", "fehler": ""}


def log(msg: str) -> None:
    print(f"[knoten-setup] {msg}", flush=True)
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        with open(STATE / "setup.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')}  {msg}\n")
    except OSError:
        pass


def home() -> Path:
    return Path(pwd.getpwnam(USER).pw_dir)


def remote_json() -> Path:
    return home() / ".openjarvis" / "remote.json"


def configured() -> bool:
    try:
        return bool(json.loads(remote_json().read_text(encoding="utf-8")).get("url"))
    except (OSError, ValueError):
        return False


def run(cmd: list[str], timeout: float = 30) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]} fehlt"
    except subprocess.TimeoutExpired:
        return 124, "Zeitüberschreitung"


# ---------------------------------------------------------------- jarvis.txt
def boot_txt() -> Path | None:
    return next((p for p in BOOT_TXT if p.exists()), None)


def read_txt() -> dict:
    p = boot_txt()
    out = {}
    if not p:
        return out
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip().lstrip("﻿")
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _s, v = line.partition("=")
        k, v = k.strip().upper(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if k in KEYS:
            out[k] = v
    return out


def scrub_txt() -> None:
    """Passwörter aus jarvis.txt entfernen, sobald sie übernommen sind (die Boot-Partition kann jeder lesen)."""
    p = boot_txt()
    if not p:
        return
    lines = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        k = line.split("=", 1)[0].strip().upper() if "=" in line and not line.strip().startswith("#") else ""
        if k in SECRET and line.split("=", 1)[1].strip():
            line = f"{k}="
        if k == "JARVIS_ADRESSE":
            lines.append(f"# Übernommen am {time.strftime('%d.%m.%Y %H:%M')} (Passwörter wurden aus dieser Datei gelöscht)")
        lines.append(line)
    with open(p, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        os.fsync(f.fileno())


# ---------------------------------------------------------------- Netz
def online() -> bool:
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 53), timeout=3).close()
            return True
        except OSError:
            continue
    return False


def wlan_country(cc: str) -> None:
    cc = (cc or "DE").upper()[:2]
    if shutil.which("raspi-config"):
        run(["raspi-config", "nonint", "do_wifi_country", cc], 30)
    elif shutil.which("iw"):
        run(["iw", "reg", "set", cc])
    run(["rfkill", "unblock", "wifi"])


def wlan_scan() -> list[str]:
    if not shutil.which("nmcli"):
        return []
    _rc, out = run(["nmcli", "-t", "-f", "SSID,SIGNAL", "dev", "wifi", "list", "--rescan", "yes"], 30)
    seen, nets = set(), []
    for line in out.splitlines():
        ssid = re.split(r"(?<!\\):", line)[0].replace("\\:", ":")
        if ssid and ssid not in seen and ssid != HOTSPOT_SSID:
            seen.add(ssid)
            nets.append(ssid)
    return nets[:30]


def wlan_geraet() -> str:
    """Eingebautes WLAN oder Stick ("" = keins)."""
    _rc, out = run(["nmcli", "-t", "-f", "DEVICE,TYPE", "dev"])
    return next((ln.split(":")[0] for ln in out.splitlines() if ln.endswith(":wifi")), "")


def wlan_connect(ssid: str, pw: str, cc: str) -> bool:
    if not ssid or not shutil.which("nmcli"):
        return False
    wlan_country(cc)
    hotspot_off()
    run(["nmcli", "connection", "delete", "id", WLAN_CON])
    # ifname *: eingebautes WLAN oder Stick, auch wenn er erst später steckt. retries 0: ohne Ende neu versuchen.
    cmd = ["nmcli", "connection", "add", "type", "wifi", "ifname", "*", "con-name", WLAN_CON, "ssid", ssid,
           "connection.autoconnect", "yes", "connection.autoconnect-priority", "10", "connection.autoconnect-retries", "0",
           "802-11-wireless.powersave", "2"]
    if ssid not in wlan_scan():
        cmd += ["802-11-wireless.hidden", "yes"]
    if pw:
        cmd += ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", pw]
    rc, out = run(cmd)
    if rc != 0:
        log(f"WLAN anlegen fehlgeschlagen: {out[-200:]}")
        return False
    if not wlan_geraet():
        log(f"WLAN {ssid} gespeichert. Dieser Pi hat kein WLAN: Kabel einstecken oder einen WLAN-Stick nehmen.")
        return False
    rc, out = run(["nmcli", "connection", "up", "id", WLAN_CON], 60)
    log(f"WLAN {ssid}: {'verbunden' if rc == 0 else 'nicht verbunden: ' + out[-200:]}")
    return rc == 0


def hotspot_on() -> None:
    if not shutil.which("nmcli"):
        return
    wlan_country("")
    dev = wlan_geraet()
    if not dev:
        return
    rc, out = run(["nmcli", "dev", "wifi", "hotspot", "ifname", dev, "con-name", HOTSPOT_CON, "ssid", HOTSPOT_SSID, "password", HOTSPOT_PW], 40)
    log("Hotspot „Jarvis-Setup“ an (http://10.42.0.1)" if rc == 0 else f"Hotspot geht nicht: {out[-200:]}")


def hotspot_off() -> None:
    if shutil.which("nmcli"):
        run(["nmcli", "connection", "delete", "id", HOTSPOT_CON])


def hotspot_active() -> bool:
    _rc, out = run(["nmcli", "-t", "-f", "NAME", "connection", "show", "--active"])
    return HOTSPOT_CON in out.splitlines()


def hotspot_benutzt() -> bool:
    """Ist gerade jemand mit dem Hotspot verbunden (Einrichtungsseite offen)?"""
    dev = wlan_geraet()
    return bool(dev and "Station " in run(["iw", "dev", dev, "station", "dump"])[1])


def uhr_warten(sek: float = 60) -> None:
    """Der Pi hat keine Uhr mit Batterie: erst die Zeit aus dem Netz, dann Zertifikate prüfen."""
    if not Path("/run/systemd/timesync").exists():
        return
    end = time.time() + sek
    t0 = time.monotonic()
    while not Path("/run/systemd/timesync/synchronized").exists() and time.monotonic() - t0 < sek and time.time() < end + 10:
        time.sleep(2)


# ---------------------------------------------------------------- Jarvis-Server
def server_check(url: str, pw: str, fp: str) -> tuple[str, str]:
    """-> (fingerabdruck oder "" bei echtem Zertifikat, fehler)"""
    u = urllib.parse.urlsplit(url)
    host, port = u.hostname, u.port or 443
    try:
        pem = ssl.get_server_certificate((host, port), timeout=10)
    except OSError as exc:
        return "", f"Jarvis-Server nicht erreichbar ({exc.__class__.__name__}). Adresse prüfen, läuft die Instanz in AMP?"
    seen = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper()
    seen_c = ":".join(seen[i:i + 2] for i in range(0, 64, 2))
    want = fp.replace(":", "").replace(" ", "").upper()
    trusted = True
    try:
        with socket.create_connection((host, port), timeout=10) as s:
            ssl.create_default_context().wrap_socket(s, server_hostname=host).close()
    except ssl.SSLCertVerificationError as exc:
        if exc.verify_code == 9:  # "noch nicht gültig": die Uhr des Pi steht noch falsch
            return "", "Jarvis-Server nicht erreichbar (die Uhr ist noch nicht gestellt)."
        trusted = False
    except (OSError, ssl.SSLError):
        trusted = False
    if want and want != seen:
        return "", f"Fingerabdruck passt nicht. Server zeigt {seen_c}"
    ctx = ssl.create_default_context()
    use_fp = ""
    if want or not trusted:
        ctx = ssl.create_default_context(cadata=pem)
        ctx.check_hostname = False
        use_fp = seen_c  # eigenes Zertifikat: festpinnen (ohne Angabe: beim ersten Mal übernehmen)
    r = urllib.request.Request(url + "/update/status", headers={"Authorization": "Basic " + base64.b64encode(f"jarvis:{pw}".encode()).decode()})
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
    try:
        op.open(r, timeout=15).close()
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return "", "Jarvis-Passwort falsch."
        if exc.code == 429:
            return "", "Zu viele Fehlversuche, Jarvis sperrt kurz. In ein paar Minuten nochmal."
    except OSError as exc:
        return "", f"Jarvis-Server antwortet nicht ({exc.__class__.__name__})."
    return use_fp, ""


def write_remote(url: str, pw: str, fp: str, name: str) -> None:
    pw_ = pwd.getpwnam(USER)
    cfg = home() / ".openjarvis"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "jarvis-server.pem").unlink(missing_ok=True)
    c = {"url": url, "password": pw, "name": name}
    if fp:
        c["fingerprint"] = fp
    p = remote_json()
    tmp = p.with_name("remote.json.neu")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=2, ensure_ascii=False)
    os.chown(tmp, pw_.pw_uid, pw_.pw_gid)
    os.chown(cfg, pw_.pw_uid, pw_.pw_gid)
    tmp.replace(p)
    os.sync()  # der Strom kann jederzeit weg sein
    run(["systemctl", "restart", "jarvis-knoten.service"])


def norm_url(u: str) -> str:
    u = (u or "").strip().rstrip("/")
    if u and not re.match(r"^https?://", u):
        u = "https://" + u
    return u


# ---------------------------------------------------------------- Einrichten
def apply(c: dict, wait_net: float = 120) -> str:
    """Werte übernehmen (aus jarvis.txt oder der Einrichtungsseite). -> Fehlertext oder ""."""
    with _lock:
        name = (c.get("NAME") or "").strip()[:40]
        if c.get("PI_PASSWORT"):
            subprocess.run(["chpasswd"], input=f"{USER}:{c['PI_PASSWORT']}".encode(), check=False)
            log("Passwort für Benutzer jarvis gesetzt")
        if str(c.get("SSH") or "").lower() in ("ja", "an", "1", "yes", "true"):
            run(["systemctl", "enable", "--now", "ssh"])
            log("SSH an")
        if name:
            host = re.sub(r"[^a-z0-9-]+", "-", name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")).strip("-")[:30]
            if host and host != socket.gethostname():
                run(["hostnamectl", "set-hostname", host])
                try:
                    hosts = Path("/etc/hosts").read_text()
                    hosts = re.sub(r"^127\.0\.1\.1\s+.*$", f"127.0.1.1\t{host}", hosts, flags=re.M)
                    if "127.0.1.1" not in hosts:
                        hosts += f"127.0.1.1\t{host}\n"
                    Path("/etc/hosts").write_text(hosts)
                except OSError:
                    pass
                log(f"Rechnername {host}")
        if c.get("WLAN_NAME"):
            wlan_connect(c["WLAN_NAME"], c.get("WLAN_PASSWORT", ""), c.get("WLAN_LAND", "DE"))
        url = norm_url(c.get("JARVIS_ADRESSE", ""))
        if not url:
            return "Jarvis-Adresse fehlt."
        if not c.get("JARVIS_PASSWORT"):
            return "Jarvis-Passwort fehlt."
        uhr_warten()
        end = time.monotonic() + wait_net
        err = ""
        while True:
            fp, err = server_check(url, c["JARVIS_PASSWORT"], c.get("FINGERABDRUCK", ""))
            if not err or "nicht erreichbar" not in err and "antwortet nicht" not in err or time.monotonic() > end:
                break
            time.sleep(10)
        if err:
            log(f"Jarvis-Server: {err}")
            return err
        write_remote(url, c["JARVIS_PASSWORT"], fp, name)
        log(f"Eingerichtet: {url}" + (f" (Fingerabdruck {fp})" if fp else " (echtes Zertifikat)"))
        return ""


# ---------------------------------------------------------------- Einrichtungsseite
PAGE = """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jarvis-Knoten einrichten</title><style>
body{{background:#0b1220;color:#d8e6f5;font:16px system-ui,sans-serif;margin:0;padding:20px}}
.box{{max-width:520px;margin:auto}} h1{{color:#4fc3f7;font-size:22px}} label{{display:block;margin:14px 0 4px;color:#9fb3c8}}
input,select{{width:100%;box-sizing:border-box;padding:10px;border-radius:8px;border:1px solid #2a3b55;background:#111a2b;color:#e6f1ff;font-size:16px}}
button{{margin-top:20px;width:100%;padding:12px;border:0;border-radius:8px;background:#0288d1;color:#fff;font-size:17px}}
.err{{background:#4a1d1d;color:#ffb4a8;padding:10px;border-radius:8px}} .ok{{background:#173a2a;color:#a5e6c0;padding:10px;border-radius:8px}}
small{{color:#7f93aa}}</style></head><body><div class="box"><h1>Jarvis-Knoten einrichten</h1>{msg}{body}</div></body></html>"""


def form_html(c: dict) -> str:
    nets = wlan_scan()
    opts = "".join(f'<option value="{html.escape(n)}"{" selected" if n == c.get("WLAN_NAME") else ""}>{html.escape(n)}</option>' for n in nets)
    v = lambda k: html.escape(c.get(k, ""))  # noqa: E731
    return f"""<form method="post">
<label>Name in Jarvis</label><input name="NAME" value="{v('NAME') or 'Jarvis-Knoten'}">
<label>WLAN</label><select name="WLAN_NAME"><option value="">(LAN-Kabel / nicht ändern)</option>{opts}</select>
<small>Nicht in der Liste? Name hier eintippen:</small><input name="WLAN_NAME2" placeholder="WLAN-Name">
<label>WLAN-Passwort</label><input name="WLAN_PASSWORT" type="password" autocomplete="off">
<label>Jarvis-Adresse</label><input name="JARVIS_ADRESSE" value="{v('JARVIS_ADRESSE')}" placeholder="https://… (Zeile „Jarvis ist bereit“ in der AMP-Konsole)">
<label>Jarvis-Passwort (HUD)</label><input name="JARVIS_PASSWORT" type="password" autocomplete="off">
<label>Zertifikat-Fingerabdruck <small>(aus der AMP-Konsole, leer = beim ersten Mal übernehmen)</small></label>
<input name="FINGERABDRUCK" value="{v('FINGERABDRUCK')}" placeholder="AB:12:…">
<button>Speichern und verbinden</button></form>"""


class Setup(BaseHTTPRequestHandler):
    server_version = "jarvis-knoten"

    def log_message(self, *a):  # noqa: D401 - keine Zugriffsprotokolle
        pass

    def _send(self, body: str, code: int = 200) -> None:
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):  # noqa: N802
        if configured():
            return self._send(PAGE.format(msg='<p class="ok">Dieser Knoten ist eingerichtet und mit Jarvis verbunden.</p>',
                                          body="<p>Neu einrichten: per SSH <code>sudo jarvis-knoten-setup --neu</code>.</p>"))
        msg = ""
        if _status["text"]:
            msg = f'<p class="ok">{html.escape(_status["text"])}</p>'
        if _status["fehler"]:
            msg += f'<p class="err">{html.escape(_status["fehler"])}</p>'
        self._send(PAGE.format(msg=msg, body=form_html(read_txt())))

    def do_POST(self):  # noqa: N802
        if configured():
            return self.do_GET()
        n = min(int(self.headers.get("Content-Length") or 0), 20000)
        f = {k: v[0].strip() for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8", "replace")).items()}
        c = {k: f.get(k, "") for k in KEYS}
        c["WLAN_NAME"] = f.get("WLAN_NAME2") or f.get("WLAN_NAME", "")
        c["WLAN_LAND"] = "DE"
        if not c["WLAN_NAME"]:
            c.pop("WLAN_PASSWORT", None)
        via_hotspot = hotspot_active()
        msg = ("Gespeichert. Der Knoten verbindet sich jetzt" + (" mit dem WLAN – der Hotspot geht dabei aus. "
                       "Klappt es nicht, kommt er nach etwa 2 Minuten mit der Fehlermeldung wieder." if via_hotspot and c["WLAN_NAME"] else "."))
        _status.update(text=msg, fehler="")

        def work():
            err = apply(c, 90)
            _status.update(text="", fehler=err)
            if err and c["WLAN_NAME"] and not online():
                hotspot_on()
        threading.Thread(target=work, daemon=True).start()
        self._send(PAGE.format(msg=f'<p class="ok">{html.escape(msg)}</p>',
                               body="<p>Nach etwa einer Minute erscheint der Knoten in Jarvis (Frag einfach: „Welche Knoten gibt es?“).</p>"
                                    '<p><a style="color:#4fc3f7" href="/">Status neu laden</a></p>'))


def serve_setup() -> ThreadingHTTPServer | None:
    for port in (80, 8080):
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", port), Setup)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            log(f"Einrichtungsseite auf Port {port}")
            return srv
        except OSError:
            continue
    return None


# ---------------------------------------------------------------- Abläufe
def dienst(pause: float = 10, nochmal: float = 300) -> None:
    """Beim Start: jarvis.txt übernehmen, sonst Einrichtungsseite (+ Hotspot ohne Netz), bis eingerichtet.
    Klappt es nicht (Router startet noch, Server aus …), alle 5 Minuten neu, ohne dass jemand etwas tun muss."""
    srv = None
    t0 = time.monotonic()
    naechster, wlan_da = 0.0, False
    while True:
        c = read_txt()
        voll = bool(c.get("JARVIS_ADRESSE") and c.get("JARVIS_PASSWORT"))
        jetzt = time.monotonic()
        if naechster is not None and jetzt >= naechster and not (naechster and hotspot_benutzt()):
            if voll:
                err = apply(c, 180 if not naechster else 60)
                _status["fehler"] = f"jarvis.txt: {err}" if err else ""
                if not err:
                    scrub_txt()
                elif "Passwort" in err or "Fingerabdruck" in err:
                    naechster = None  # hilft kein Wiederholen (und der Server sperrt nach Fehlversuchen)
            elif c.get("WLAN_NAME") and not wlan_da:
                wlan_da = wlan_connect(c["WLAN_NAME"], c.get("WLAN_PASSWORT", ""), c.get("WLAN_LAND", "DE"))
            if naechster is not None:
                naechster = time.monotonic() + nochmal
        if configured():
            break
        if not srv:
            srv = serve_setup()
        if time.monotonic() - t0 > 90 and not hotspot_active() and not online():
            hotspot_on()
        time.sleep(pause)
    hotspot_off()
    if srv:
        time.sleep(min(30, pause * 3))  # Erfolgsseite noch kurz zeigen
        srv.shutdown()
    log("Knoten ist eingerichtet")


def frage(text: str, vorgabe: str = "", geheim: bool = False) -> str:
    import getpass
    t = f"{text}{f' [{vorgabe}]' if vorgabe else ''}: "
    a = getpass.getpass(t) if geheim else input(t)
    return a.strip() or vorgabe


def terminal(neu: bool) -> None:
    if neu:
        remote_json().unlink(missing_ok=True)
        run(["systemctl", "restart", "jarvis-knoten-setup.service"])
    print("== Jarvis-Knoten einrichten ==")
    old = {}
    try:
        old = json.loads(remote_json().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    c = {"NAME": frage("Name in Jarvis", old.get("name") or socket.gethostname())}
    if frage("WLAN einrichten? (j/n)", "n").lower().startswith("j"):
        nets = wlan_scan()
        if nets:
            print("Gefunden: " + ", ".join(nets[:12]))
        c["WLAN_NAME"] = frage("WLAN-Name")
        c["WLAN_PASSWORT"] = frage("WLAN-Passwort", geheim=True)
        c["WLAN_LAND"] = frage("Land", "DE")
    print('Die Adresse steht in der AMP-Konsole in der Zeile "Jarvis ist bereit: https://..."')
    c["JARVIS_ADRESSE"] = frage("Jarvis-Adresse", old.get("url", ""))
    c["JARVIS_PASSWORT"] = frage("Jarvis-Passwort (HUD)", geheim=True)
    c["FINGERABDRUCK"] = frage("Zertifikat-Fingerabdruck (leer = übernehmen)", old.get("fingerprint", ""))
    err = apply(c, 30)
    print(f"FEHLER: {err}" if err else "Fertig. Der Knoten meldet sich in einer Minute in Jarvis.")
    sys.exit(1 if err else 0)


if __name__ == "__main__":
    if os.geteuid() != 0:
        sys.exit("Bitte mit sudo starten: sudo jarvis-knoten-setup")
    if "--dienst" in sys.argv:
        dienst()
    else:
        terminal("--neu" in sys.argv)
