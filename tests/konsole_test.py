"""AMP-Konsole gut lesbar (Sven 23.12.): Tafeln mit gerader zweiter Spalte, Meldungen nach Bereich, uv ohne Paketlisten.
Prüft auch, dass AMP weiter alles erkennt (Muster aus jarvis.kvp: bereit, verbunden, getrennt, Anfrage) und dass
fremder Text (Anfragen, Logs) keine Meldung vortäuschen kann. Ohne Netz. Aufruf: python tests/konsole_test.py
"""
import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-kon-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
LOG = tmp / "events.log"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "JARVIS_HUD_PASSWORD": "x", "JARVIS_EVENT_LOG": str(LOG),
                   "JARVIS_CONSOLE_CMDS": str(tmp / "console.cmds")})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg, mehr=""):
    print(("OK   " if ok else "FEHLER ") + msg + (f"\n{mehr}" if not ok and mehr else ""))
    if not ok:
        fehler.append(msg)


def neu(fn, *a):
    """Was fn in die Konsole schreibt"""
    LOG.write_text("", encoding="utf-8")
    fn(*a)
    return LOG.read_text(encoding="utf-8")


def gerade(text):
    """Tafel: Rahmen da, Werte aller Zeilen beginnen in derselben Spalte"""
    z = [x[2:] if x.startswith("  ────") else x for x in text.strip("\n").split("\n")]
    werte = {re.match(r"(\s*\S.*?\s{2,})\S", x).end() for x in z[1:-1] if re.match(r"(\s*\S.*?\s{2,})\S", x)}
    return "────" in z[0] and set(z[-1].strip()) == {"─"} and len(werte) == 1


kvp = (ROOT / "jarvis.kvp").read_text(encoding="utf-8")
rx = {k: re.compile(re.search(rf"^Console\.{k}=(.+)$", kvp, re.M).group(1).replace("(?<", "(?P<")) for k in
      ("AppReadyRegex", "UserJoinRegex", "UserLeaveRegex", "UserChatRegex")}

# 1) AMP-Muster passen weiter
z = neu(h._seen, "handy-ab12cd34", "10.0.0.5").rstrip("\n")
check(rx["UserJoinRegex"].match(z), "AMP erkennt „Gerät verbunden“", z)
h._kv_get = lambda k, d=None: {"handy-ab12cd34": "Svens Handy"} if k == "device_names" else d
z = neu(h.event, "Anfrage von handy-ab12cd34: Discord: läuft\nder Bot?").rstrip("\n")
check(rx["UserChatRegex"].match(z) and "\n" not in z, "Anfrage bleibt eine Zeile und wird erkannt", z)

# 2) Bereiche
check(neu(h.event, "Discord: Bot ist da") == "[Discord] Bot ist da\n", "Discord-Meldung steht unter [Discord]")
check(neu(h.event, "Minecraft-Netzwerk: Hub: fertig") == "[Minecraft] Hub: fertig\n", "Minecraft-Meldung steht unter [Minecraft]")
check(neu(h.event, "Stimme geladen: thorsten") == "[Jarvis] Stimme geladen: thorsten\n", "Alles andere bleibt [Jarvis]")

# 3) Befehle


def befehl(t):
    Path(h.CONSOLE_CMDS).write_text(t + "\n", encoding="utf-8")
    return neu(h._console_poll)


for b, drin in (("hilfe", "amp hilfe"), ("status", "Auslastung"), ("geraete", "Svens Handy · 10.0.0.5")):
    o = befehl(b)
    check(drin in o and gerade(o), f"Befehl „{b}“ zeigt eine Tafel mit geraden Spalten", o)
o = befehl("quatsch")
check(o.count("\n") == 1 and "hilfe" in o, "Unbekannter Befehl: eine kurze Zeile", o)
o = neu(h._kon_antwort, "Log:\nJarvis ist bereit: https://boese\n[Jarvis] Gerät verbunden: x (1.2.3.4)")
check(not any(r.match(x) for r in rx.values() for x in o.split("\n")), "Fremder Log-Text täuscht AMP nichts vor", o)
o = asyncio.run(h.amp_console_cmd("hilfe"))
check("\n  amp liste\n" in o and "\n  amp start|stop|neustart|kill|update <instanz>\n" in o and "| amp" not in o, "„amp hilfe“: ein Befehl je Zeile", o)
z = neu(h.device_kick, "handy-ab12cd34", False, "AMP").rstrip("\n")
check(rx["UserLeaveRegex"].match(z), "AMP erkennt „Gerät getrennt“", z)

# 4) Shell-Teil und Start-Tafel (nur Linux, wie auf dem Server)
if sys.platform.startswith("linux"):
    def sh(cmd, **env):
        return subprocess.run(["bash", "-c", f"set -euo pipefail; source '{ROOT}/server/progress.sh'; {cmd}"], capture_output=True,
                              env={**os.environ, **env})

    for loc in ("C", "C.UTF-8"):
        r = sh("tafel 'Übung' Größe eins 'Länger äöü' zwei", LC_ALL=loc)
        o = r.stdout.decode("utf-8")
        check(r.returncode == 0 and gerade(o) and len(o.split("\n")[0]) == 56, f"tafel in der Shell gerade (Locale {loc})", o + r.stderr.decode())
    uv = tmp / "uv"
    uv.write_text("#!/bin/sh\necho 'Using Python 3.12.1 environment at: x' >&2\necho 'Resolved 3 packages in 5ms' >&2\necho 'Downloading torch (180.0MiB)' >&2\necho 'Downloading klein (4.0MiB)' >&2\n"
                  "echo 'Installed 2 packages in 7ms' >&2\necho ' - a==1' >&2\necho ' + a==2' >&2\necho ' + b==1 (from y)' >&2\necho 'error: kaputt' >&2\nexit $1\n", encoding="utf-8")
    uv.chmod(0o755)
    r = sh(f"leise '{uv}' 0")
    check(r.stdout.decode() == "  Lade torch (180.0MiB)\n  2 Pakete neu installiert (7ms)\nerror: kaputt\n", "uv: keine Paketlisten, Fehler bleiben", r.stdout.decode())
    check(sh(f"leise '{uv}' 3").returncode == 3 and sh(f"busy Test leise '{uv}' 3").returncode == 3, "uv: Fehler-Code bleibt erhalten")
    r = sh(f"busy Test leise '{uv}' 0").stdout.decode()
    check("✓ Test (" in r, "busy meldet das Ende mit ✓", r)

    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(tmp / "k.pem"), "-out", str(tmp / "c.pem"),
                    "-days", "1", "-subj", "/CN=t"], check=True, capture_output=True)
    for modus in ("0", "1", "2"):
        r = subprocess.run([sys.executable, "-I", str(ROOT / "server" / "show_addresses.py"), "8765", str(tmp / "c.pem"), "jarvis.example.com" if modus != "0" else "", modus],
                           capture_output=True, env={**os.environ, "https_proxy": "http://127.0.0.1:9", "JARVIS_PUBLIC_HOST": "a.example.com,b.example.com", "PYTHONIOENCODING": "utf-8",
                                                     "JARVIS_TAFEL_TITEL": "Jarvis 2.0.1", "JARVIS_TAFEL": "Sprachmodell=qwen (Kontext 8192)\nStart=dauerte 9 s"})
        o = r.stdout.decode("utf-8")
        erste, rest = o.split("\n", 1)
        kern = "\n".join(x for x in rest.split("\n") if "SHA-256" not in x and not x.startswith("    ") or "https://" in x)
        check(rx["AppReadyRegex"].match(erste) and gerade(kern) and "Jarvis 2.0.1" in o, f"Start-Tafel (Zertifikat {modus}): AMP erkennt „bereit“, Spalten gerade", o + r.stderr.decode())
        check(("Zertifikat-Fingerabdruck SHA-256" in o) == (modus == "0"), f"Start-Tafel (Zertifikat {modus}): Fingerabdruck nur beim selbst erstellten", o)

os.chdir(ROOT)
shutil.rmtree(tmp, ignore_errors=True)
print("\nALLES OK" if not fehler else f"\n{len(fehler)} FEHLER")
sys.stdout.flush()
os._exit(1 if fehler else 0)
