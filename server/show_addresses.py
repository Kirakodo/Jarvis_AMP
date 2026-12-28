"""Gibt beim Start alle vollstaendigen Adressen von Jarvis aus (fuer die AMP-Konsole).

Quellen: eigene Adressen aus den AMP-Einstellungen (JARVIS_PUBLIC_HOST, mehrere mit Komma),
oeffentliche IPv4/IPv6 des Servers und deren DNS-Namen. Port = tatsaechlicher AMP-Port.
"""
from __future__ import annotations

import hashlib
import os
import socket
import ssl
import sys
import urllib.request

port = sys.argv[1]
cert = sys.argv[2]
domain = sys.argv[3] if len(sys.argv) > 3 else ""
mode = sys.argv[4] if len(sys.argv) > 4 else "0"   # 0 = selbst erstellt, 1 = Let's Encrypt, 2 = eigenes (z. B. STRATO)
real = mode in ("1", "2")


def fetch(url: str) -> str:
    try:
        with urllib.request.urlopen(url, timeout=4) as r:
            return r.read().decode().strip()
    except Exception:
        return ""


hosts: list[str] = [domain] if domain else []
for h in os.environ.get("JARVIS_PUBLIC_HOST", "").split(","):
    h = h.strip()
    if h and not h.startswith("{{"):
        hosts.append(h)
ips = [ip for ip in (fetch("https://api.ipify.org"), fetch("https://api6.ipify.org")) if ip]
for ip in ips:
    try:
        name = socket.gethostbyaddr(ip)[0]
        if name and name not in hosts:
            hosts.append(name)
    except Exception:
        pass
hosts += [f"[{ip}]" if ":" in ip else ip for ip in ips]

sfx = "" if port == "443" else f":{port}"
urls = list(dict.fromkeys(f"https://{h}{sfx}" for h in hosts)) or [f"https://SERVER:{port} (oeffentliche Adresse nicht ermittelbar)"]
pem = open(cert, encoding="ascii").read()
pem = pem[:pem.index("-----END CERTIFICATE-----") + 25]  # nur das erste Zertifikat (bei einer Kette)
fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper()

zeilen: list[tuple[str, str]] = [("Erreichbar unter" if i == 0 else "", u) for i, u in enumerate(urls)]
zeilen.append(("Port" if os.environ.get("JARVIS_BETRIEB") == "debian" else "Port (AMP)", port))
alt = ""
if real:
    try:
        import datetime
        info = ssl._ssl._test_decode_cert(cert)  # noqa: SLF001
        until = datetime.datetime.strptime(info["notAfter"], "%b %d %H:%M:%S %Y %Z").strftime("%d.%m.%Y")
    except Exception:
        until = "?"
    fb = os.environ.get("JARVIS_HUD_FALLBACK_CERT", "")
    if fb and os.path.isfile(fb):
        fpem = open(fb, encoding="ascii").read()
        ffp = hashlib.sha256(ssl.PEM_cert_to_DER_cert(fpem[:fpem.index("-----END CERTIFICATE-----") + 25])).hexdigest().upper()
        alt = ":".join(ffp[i:i + 2] for i in range(0, len(ffp), 2))
    if mode == "2":
        zeilen += [("Zertifikat", f"eigenes für {domain}, gültig bis {until}"), ("", "Vor Ablauf beim Anbieter erneuern. Kein Fingerabdruck nötig.")]
    else:
        zeilen += [("Zertifikat", f"Let's Encrypt für {domain}, gültig bis {until}"), ("", "Erneuert sich automatisch. Kein Fingerabdruck nötig.")]
else:
    zeilen.append(("Zertifikat", "selbst erstellt, Fingerabdruck siehe unten"))
for z in os.environ.get("JARVIS_TAFEL", "").splitlines():
    name, _, wert = z.partition("=")
    if name and wert:
        zeilen.append((name, wert))

titel = os.environ.get("JARVIS_TAFEL_TITEL", "") or "Jarvis"
breit = max(len(n) for n, _ in zeilen) + 2
# Die erste Zeile braucht AMP genau so (Console.AppReadyRegex), App und Installer verweisen auf die Namen darunter.
out = [f"Jarvis ist bereit: {urls[0]}", f"──── {titel} " + "─" * max(4, 50 - len(titel))]
out += [f"  {n:<{breit}}{w}" for n, w in zeilen]
if not real:
    out += ["  Zertifikat-Fingerabdruck SHA-256:", "    " + ":".join(fp[i:i + 2] for i in range(0, len(fp), 2))]
elif alt:
    out += ["  Alte Verbindungen (IP-Adresse, PC mit Fingerabdruck) gehen weiter, Fingerabdruck SHA-256:", "    " + alt]
out.append("─" * 56)
print("\n".join(out), flush=True)
