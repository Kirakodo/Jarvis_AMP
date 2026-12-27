"""Baut devsven-status.streamDeckPlugin (Doppelklick installiert es im Stream-Deck-Programm).
Aufruf: python extras/streamdeck/bauen.py [Zielordner]
"""
import sys
import zipfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
PLUGIN = HIER / "com.devsven.status.sdPlugin"
HELFER = HIER.parent.parent / "server" / "hud" / "assets" / "jarvis-audio.ps1"  # dieselbe Datei wie in Jarvis, keine Kopie im Repo


def bauen(ziel: Path) -> Path:
    ziel.mkdir(parents=True, exist_ok=True)
    datei = ziel / "devsven-status.streamDeckPlugin"
    with zipfile.ZipFile(datei, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(p for p in PLUGIN.rglob("*") if p.is_file()):
            z.write(f, f"{PLUGIN.name}/{f.relative_to(PLUGIN).as_posix()}")
        z.write(HELFER, f"{PLUGIN.name}/{HELFER.name}")
    return datei


if __name__ == "__main__":
    print(bauen(Path(sys.argv[1]) if len(sys.argv) > 1 else HIER / "dist"))
