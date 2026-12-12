"""Gerätediagnose: Scan muss auf Windows und Linux laufen und sauber aufgebaute Punkte liefern.

Prüft ausserdem den Papierkorb-Weg (Datei landet im Papierkorb, nicht endgültig gelöscht).
Aufruf: python tests/diag_test.py
"""
import json
import os
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("JARVIS_DIAG_DIR", tempfile.mkdtemp(prefix="diag-state-"))
sys.path.insert(0, str(ROOT / "server" / "hud" / "assets"))
import jarvis_diag as d  # noqa: E402

fehler = []
r = d.scan(False)
punkte = r.get("punkte") or []
print(f"{r.get('titel')} | {r.get('os')} | Admin: {r.get('admin')} | {len(punkte)} Punkte")
for p in punkte:
    print(f"  [{p.get('status'):6}] {p.get('id'):22} {p.get('titel')} -> {p.get('wert')}")
    for k in ("id", "bereich", "titel", "status", "fixes"):
        if k not in p:
            fehler.append(f"{p.get('id')}: Feld {k} fehlt")
    if p.get("status") not in ("ok", "info", "warn", "fehler"):
        fehler.append(f"{p.get('id')}: Status {p.get('status')}")
    for f in p.get("fixes") or []:
        for k in ("id", "name", "gefahr", "risiko"):
            if not f.get(k):
                fehler.append(f"{p.get('id')}/{f.get('id')}: {k} fehlt (Risiko-Hinweis Pflicht)")
        if f.get("gefahr") not in ("gering", "mittel", "hoch"):
            fehler.append(f"{p.get('id')}/{f.get('id')}: Gefahr {f.get('gefahr')}")
if len(punkte) < 6:
    fehler.append(f"nur {len(punkte)} Punkte")
ids = {p.get("id") for p in punkte}
for muss in ("ram", "space", "junk", "upd", "os") + (("bios", "disk:", "drv", "sfc") if os.name == "nt" else ()):
    if muss.endswith(":"):
        if not any(i.startswith(muss) for i in ids):
            fehler.append(f"Punkt {muss}* fehlt")
        continue
    if muss not in ids:
        fehler.append(f"Punkt {muss} fehlt")
json.dumps(r, ensure_ascii=False)

# Hohes Risiko ohne Bestätigung muss abgelehnt werden
hoch = next(((p["id"], f["id"]) for p in punkte for f in p.get("fixes") or [] if f.get("gefahr") == "hoch"), None)
if hoch:
    res = d.fix(hoch[0], hoch[1], {})
    print("Hohes Risiko ohne Häkchen:", res)
    if res.get("ok"):
        fehler.append("hohes Risiko lief ohne Bestätigung")

# Papierkorb
tmp = Path(tempfile.mkdtemp(prefix="diag-papierkorb-")) / "jarvis-diag-test.txt"
tmp.write_text("Jarvis Diagnose Test\n", encoding="utf-8")
res = d.recycle([str(tmp)], False)
print("Papierkorb:", res)
if res.get("frage_endgueltig"):
    print("  (Papierkorb hier zu klein/aus, Rückfrage kam wie gewollt)")
elif not res.get("ok") or tmp.exists():
    fehler.append(f"Papierkorb: {res}")

if fehler:
    print("FEHLER:\n  " + "\n  ".join(fehler))
    sys.exit(1)
print("OK")
