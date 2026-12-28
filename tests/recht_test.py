"""Impressum, Datenschutz, Nutzungsbedingungen stecken direkt in Jarvis (Sven 28.12.: keine Weiterleitung).
Prüft: App-Kopie der Texte ist gleich, alle Seiten sind da, alle Verweise bleiben in Jarvis, Knöpfe im HUD und in
der App-Einrichtung zeigen auf vorhandene Seiten.
Aufruf: python tests/recht_test.py
"""
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent


def lies(p: str) -> str:
    return (ROOT / p).read_text(encoding="utf-8")


fehler = []


def check(ok: bool, was: str) -> None:
    print(("OK   " if ok else "FEHLER ") + was)
    if not ok:
        fehler.append(was)


recht = lies("server/hud/assets/recht.js")
hud = lies("server/hud/index.html")
setup = lies("android/app/src/main/assets/setup/index.html")
seiten = {"impressum", "datenschutz", "nutzungsbedingungen"}

check(recht == lies("android/app/src/main/assets/setup/recht.js"),
      "App-Kopie gleich (sonst: cp server/hud/assets/recht.js android/app/src/main/assets/setup/recht.js)")
check(set(re.findall(r'\{ id: "([a-z]+)"', recht)) == seiten, "alle drei Seiten da")
check(set(re.findall(r"\(recht:([a-z]+)\)", recht)) <= seiten, "Verweise zwischen den Texten zeigen auf vorhandene Seiten")
check(not re.search(r"https?://", recht), "keine Weiterleitung auf eine Webseite")
for name, html in (("HUD", hud), ("App-Einrichtung", setup)):
    check(set(re.findall(r'<button[^>]*data-recht="([a-z]+)"', html)) == seiten, f"{name}: Knöpfe für alle drei Seiten")
check('data-sec="recht"' in hud and 'src = "/assets/recht.js' in hud, "HUD: Einstellungen → Rechtliches lädt die Texte vom eigenen Server")
check('<script src="recht.js">' in setup, "App-Einrichtung: Texte aus der App, ohne Verbindung")

if fehler:
    sys.exit(f"{len(fehler)} Fehler")
print("Alles gut")
