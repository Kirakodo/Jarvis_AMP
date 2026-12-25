"""Fertiges Pi-Image so auf eine nachgebaute Karte schreiben, wie Jarvis es tut, und jarvis.txt mit dem echten System zurücklesen.
Aufruf (root, im Image-Bau): python3 -I tests/pi_image_probe.py <image.img.xz> <Zieldatei>"""
import hashlib
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sp = importlib.util.spec_from_file_location("jarvis_sd", Path(__file__).resolve().parent.parent / "server/hud/assets/jarvis_sd.py")
sd = importlib.util.module_from_spec(sp)
sp.loader.exec_module(sd)
xz, ziel = Path(sys.argv[1]), Path(sys.argv[2])
with open(xz, "rb") as f:
    f.seek(max(0, xz.stat().st_size - 65536))
    gesamt = sd.xz_groesse(f.read())
ziel.write_bytes(b"")
os.truncate(ziel, gesamt + 8 * sd.MIB)
konf = {"NAME": "Jarvis-Pi 1", "WLAN_NAME": "Netz " + "x" * 27, "WLAN_PASSWORT": "p" * 63, "WLAN_LAND": "DE", "JARVIS_ADRESSE": "https://" + "a" * 120 + ".example:8443",
        "JARVIS_PASSWORT": "j" * 100, "FINGERABDRUCK": ":".join(["AB"] * 32)}
z = sd.DateiZiel(str(ziel), excl=False)
r = sd.aufspielen(z, sd.datei_stuecke(xz), hashlib.sha256(xz.read_bytes()).hexdigest(), gesamt, sd.konfig_text(konf))
z.zu()
assert r["bytes"] == gesamt, (r, gesamt)
loop = subprocess.run(["losetup", "-rfP", "--show", str(ziel)], check=True, capture_output=True, text=True).stdout.strip()
try:
    with tempfile.TemporaryDirectory() as m:
        subprocess.run(["mount", "-o", "ro", loop + "p1", m], check=True)
        try:
            assert (Path(m) / "jarvis.txt").read_bytes().rstrip() == sd.konfig_text(konf).rstrip(), "jarvis.txt stimmt nicht"
            assert (Path(m) / "config.txt").exists()
        finally:
            subprocess.run(["umount", m], check=True)
    subprocess.run(["fsck.vfat", "-n", loop + "p1"], check=True)
finally:
    subprocess.run(["losetup", "-d", loop], check=False)
print(f"OK   Image auf der Karte, jarvis.txt ausgefüllt ({gesamt / 1e9:.1f} GB entpackt)")
