"""Zertifikat (server/acme.sh) mit nachgebautem lego: Version 4 und 5, Umzug des Kontos, Rückfall auf die alte Version, Erneuern kurz vor Ablauf.

Ohne Internet, nur Linux. Aufruf: python tests/acme_test.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R = Path(tempfile.mkdtemp(prefix="acme-")) / "jarvis"
for d in ("openjarvis/.venv/bin", "data/logs", "tools/lego"):
    (R / d).mkdir(parents=True)
(R / "openjarvis/.venv/bin/python").symlink_to(sys.executable)
fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


# lego 4: „lego --optionen run|renew“, lego 5: „lego run --optionen“ und „lego migrate“ mit Rückfrage. Falsche Aufrufe brechen ab wie beim echten.
KOPF = '''#!/bin/bash
echo "$*" >> "$R_/lego.log"
[[ "$1" == --version ]] && { echo "lego version %s linux/amd64"; exit 0; }
alle="$*"; pfad=""; while (( $# )); do case "$1" in --path) pfad="$2"; shift;; %s) echo "flag provided but not defined: $1"; exit 1;; migrate) mig=1;; run|renew) was="$1";; esac; shift; done
[[ -n "$mig" ]] && { read -r j; [[ "$j" == Y ]] || exit 1; touch "$pfad/umgezogen"; exit 0; }
[[ -f "$R_/sperre" ]] && exit 1
[[ -n "$was" ]] || exit 1
mkdir -p "$pfad/certificates" "$pfad/accounts"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days "${TAGE:-90}" -subj "/CN=v%s" -keyout "$pfad/certificates/$JARVIS_DOMAIN.key" -out "$pfad/certificates/$JARVIS_DOMAIN.crt" 2>/dev/null
'''
LEGO = {4: KOPF % ("4.35.2", "--renew-force|--tls.address", "4"), 5: KOPF % ("5.10.3", "--tls.port|renew|--days", "5"),
        6: '#!/bin/bash\n[[ "$1" == --version ]] && { echo "lego version 6.0.0"; exit; }\nexit 1\n'}


def lego(v, wo="lego"):
    (R / "tools" / wo).mkdir(exist_ok=True)
    f = R / "tools" / wo / "lego"
    f.write_text(LEGO[v])
    f.chmod(0o755)


def hol(tage=90, port=443, **env):
    """acme_cert wie in start.sh. Rückgabe: (Rückgabewert, Version, die das Zertifikat geholt hat, Seriennummer, Pfad)"""
    for k in ("JARVIS_DNS_PROVIDER", "DUCKDNS_TOKEN"):
        os.environ.pop(k, None)
    sh = f'R="{R}"; . "{ROOT}/server/acme.sh"; acme_cert; rc=$?; echo "rc=$rc"; [[ $rc == 0 ]] && openssl x509 -in "$JARVIS_HUD_CERT" -noout -subject -serial && echo "$JARVIS_HUD_CERT"'
    r = subprocess.run(["bash", "-c", sh], env={**os.environ, "R_": str(R), "TAGE": str(tage), "JARVIS_DOMAIN": "jarvis.test", "HUD_PORT": str(port), **env},
                       capture_output=True, text=True, timeout=90)
    z = [x for x in r.stdout.splitlines() if x]
    if "rc=0" not in z:
        return 1, "", "", r.stdout + r.stderr
    i = z.index("rc=0")
    return 0, z[i + 1][-1], z[i + 2], z[i + 3]


log = lambda: (R / "lego.log").read_text() if (R / "lego.log").exists() else ""  # noqa: E731

lego(4)
a = hol()
check(a[:2] == (0, "4") and a[3].endswith("data/acme/aktiv/hud.crt"), f"lego 4 holt das erste Zertifikat {a}")
lego(4, "lego.alt")
lego(5)
b = hol()
check(b == a, "lego 5 eingespielt, Zertifikat noch gültig: nichts wird neu geholt")
shutil.rmtree(R / "data/acme")
lego(4)
c = hol(tage=3650)
check(c[1] == "4", "Ausgangslage mit lego 4")
# „Fast abgelaufen“ lässt sich ohne Uhr-Trick nicht stellen, deshalb acme_due vorgeben
FAELLIG = f'R="{R}"; . "{ROOT}/server/acme.sh"; acme_due() {{ true; }}; acme_cert renew; echo "rc=$?"; openssl x509 -in "$JARVIS_HUD_CERT" -noout -subject; echo "$JARVIS_HUD_CERT"'


def faellig(**env):
    r = subprocess.run(["bash", "-c", FAELLIG], env={**os.environ, "R_": str(R), "JARVIS_DOMAIN": "jarvis.test", "HUD_PORT": "8443", "DUCKDNS_TOKEN": "x",
                                                                            "JARVIS_DNS_PROVIDER": "test", **env}, capture_output=True, text=True, timeout=90)
    return r.stdout


lego(5)
t = faellig()
check("CN = v5" in t.replace("CN=v5", "CN = v5") and "aktiv/hud.crt" in t and (R / "data/acme-v5/umgezogen").exists(), f"Erneuern mit lego 5, Konto zieht mit um, gleicher Pfad fürs HUD ({t[-200:]})")
check((R / "data/acme/certificates/jarvis.test.crt").exists() and not (R / "data/acme/umgezogen").exists(), "Der Ordner von lego 4 bleibt unverändert (Weg zurück)")
check("--dns test" in log() and "--key-type EC256" in log(), "DNS-Weg und Schlüsselart in lego 5")
lego(6)
t = faellig()
check("CN = v4" in t.replace("CN=v4", "CN = v4") and "vorherigen Version" in t, f"Neues lego geht nicht: die vorherige Version holt das Zertifikat ({t[-300:]})")
(R / "sperre").touch()
t = faellig()
check("rc=0" in t and "WARNUNG" in t, "Let's Encrypt nicht erreichbar: das vorhandene Zertifikat bleibt in Betrieb")
(R / "sperre").unlink()

# Fälligkeit: ein Drittel der Laufzeit, höchstens 30 Tage
for tage, soll in ((90, 1), (6, 1), (365, 1)):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", str(tage), "-subj", "/CN=x", "-keyout", str(R / "k"), "-out", str(R / "c")],
                   capture_output=True, check=True)
    rc = subprocess.run(["bash", "-c", f'R="{R}"; . "{ROOT}/server/acme.sh"; acme_due "{R}/c"']).returncode
    check(rc == soll, f"Frisches Zertifikat über {tage} Tage ist nicht fällig")
r = subprocess.run(["bash", "-c", f'R="{R}"; . "{ROOT}/server/acme.sh"; acme_due /gibt/es/nicht']).returncode
check(r == 1, "Unlesbares Zertifikat löst kein Dauer-Erneuern aus")

shutil.rmtree(R.parent, ignore_errors=True)
print(f"\n{'ALLES OK' if not fehler else str(len(fehler)) + ' FEHLER: ' + '; '.join(fehler)}")
sys.exit(1 if fehler else 0)
