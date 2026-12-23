"""Eintrag fürs Setup des Echos („Install your own add-on“) aus dem gebauten Programm und addon.json.

Aufruf: python3 eintrag.py <ordner mit jarvis-techo5-arm und addon.json> <basis-url> > eintrag.json
Gleiche Felder wie ein Eintrag im TECHO5-Katalog (HuskerMinion/techo5-addons), geprüft mit mkcatalog -entry.
"""
import hashlib
import json
import os
import sys

# Welche Stufe der Add-on-API jede Fähigkeit braucht (docs/addon-api.md, „requires“)
STUFE = {"screen": "screen1", "screen.full": "page1", "screen.face": "face1", "turn.style": "turn1", "screen.skin": "skin1",
         "voice.events": "voice1", "device.state": "device1", "volume.set": "volume1", "buttons": "device1"}


def pin(pfad, url):
    b = open(pfad, "rb").read()
    return {"url": url, "sha256": hashlib.sha256(b).hexdigest(), "size": len(b)}


def main():
    ordner, basis = sys.argv[1], sys.argv[2].rstrip("/")
    m = json.load(open(os.path.join(ordner, "addon.json"), encoding="utf-8"))
    req = ["api1"] + sorted({STUFE[c] for c in m["capabilities"] if c in STUFE})
    ein = {
        "id": m["id"], "name": "Jarvis", "author": "Kirakodo",
        "summary": "Jarvis auf dem Echo: Uhr mit Jarvis-Kreis, Schnellmenü, Wetter und Termine.",
        "repo": "https://github.com/Kirakodo/Jarvis_AMP",
        "versions": [{
            "version": m["version"], "requires": req, "api": 1, "capabilities": m["capabilities"],
            "min_techo5": {"spot": os.environ.get("T5_MIN_SPOT", "v1.4.73")},
            "binaries": {"arm": pin(os.path.join(ordner, "jarvis-techo5-arm"), basis + "/jarvis-techo5-arm")},
            "manifest": pin(os.path.join(ordner, "addon.json"), basis + "/addon.json"),
            "ports": [], "root": False, "memory_mb": m["memory_mb"], "disk_mb": 12,
        }],
    }
    json.dump(ein, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
