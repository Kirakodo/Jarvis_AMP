"""Eigenes gekauftes/inklusives Zertifikat (z. B. STRATO SSL) fuer das HUD.

Aufruf: own_cert.py <ordner> <domain>
- Fehlt der Schluessel: erzeugt RSA-2048-Schluessel + Zertifikatsanforderung (CSR) und zeigt sie an.
- Liegt zertifikat.crt (und optional zwischen.crt) im Ordner: prueft alles und baut fullchain.pem.
Rueckgabe 0 = Zertifikat bereit, 1 = noch nicht bereit (Jarvis nutzt dann das eigene Zertifikat).
"""
from __future__ import annotations

import datetime
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

out = Path(sys.argv[1])
domain = sys.argv[2].strip().lower()
out.mkdir(parents=True, exist_ok=True)
key_f, csr_f = out / "key.pem", out / "jarvis.csr"
crt_f, int_f, full_f = out / "zertifikat.crt", out / "zwischen.crt", out / "fullchain.pem"
rel = f"jarvis/data/tls/eigenes/"


def show_csr() -> None:
    print(f"Zertifikatsanforderung (CSR) fuer {domain} liegt in {rel}jarvis.csr.")
    print("Kompletten Block (mit BEGIN- und END-Zeile) beim Anbieter ins CSR-Feld kopieren:")
    print(csr_f.read_text(encoding="ascii").strip())


if not key_f.exists():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_f.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                        serialization.NoEncryption()))
    key_f.chmod(0o600)
    csr = (x509.CertificateSigningRequestBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, domain)]))
           .add_extension(x509.SubjectAlternativeName([x509.DNSName(domain)]), critical=False)
           .sign(key, hashes.SHA256()))
    csr_f.write_bytes(csr.public_bytes(serialization.Encoding.PEM))
    show_csr()
    sys.exit(1)

if not crt_f.exists():
    print(f"Eigenes Zertifikat: noch keine Datei {rel}zertifikat.crt. Bis dahin laeuft das selbst erstellte Zertifikat.")
    if csr_f.exists():
        show_csr()
    sys.exit(1)

key = serialization.load_pem_private_key(key_f.read_bytes(), password=None)
blob = crt_f.read_bytes().replace(b"\r", b"") + b"\n" + (int_f.read_bytes().replace(b"\r", b"") if int_f.exists() else b"")
try:
    certs = x509.load_pem_x509_certificates(blob)
except ValueError as exc:
    print(f"FEHLER eigenes Zertifikat: Datei nicht lesbar ({exc}). Bitte den Block inkl. BEGIN/END-Zeile kopieren.")
    sys.exit(1)

pub = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
leaf = next((c for c in certs if c.public_key().public_bytes(
    serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo) == pub), None)
if leaf is None:
    print("FEHLER eigenes Zertifikat: Das Zertifikat passt nicht zum Schluessel in key.pem.")
    print("Wurde beim Anbieter genau die CSR aus jarvis.csr verwendet? Sonst dort neu ausstellen lassen.")
    sys.exit(1)

try:
    names = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
except x509.ExtensionNotFound:
    names = [a.value for a in leaf.subject.get_attributes_for_oid(NameOID.COMMON_NAME)]
names = [str(n).lower() for n in names]
if domain not in names and not any(n.startswith("*.") and domain.split(".", 1)[-1] == n[2:] for n in names):
    print(f"FEHLER eigenes Zertifikat: gilt fuer {', '.join(names)}, nicht fuer {domain}.")
    sys.exit(1)

now = datetime.datetime.now(datetime.timezone.utc)
until = leaf.not_valid_after_utc
if until <= now:
    print(f"FEHLER eigenes Zertifikat: abgelaufen am {until:%d.%m.%Y}. Beim Anbieter erneuern, neue zertifikat.crt ablegen.")
    sys.exit(1)

# Kette: Server-Zertifikat zuerst, dann Zwischenzertifikate (Wurzel-Zertifikate weglassen)
chain = [leaf] + [c for c in certs if c is not leaf and c.subject != c.issuer and c != leaf]
if len(chain) == 1:
    print("WARNUNG eigenes Zertifikat: kein Zwischenzertifikat gefunden. Handys melden dann oft 'nicht sicher'.")
    print(f"Das Intermediate-Zertifikat vom Anbieter als {rel}zwischen.crt ablegen.")
full_f.write_bytes(b"".join(c.public_bytes(serialization.Encoding.PEM) for c in chain))
days = (until - now).days
print(f"OK {until:%d.%m.%Y} {days}")
sys.exit(0)
