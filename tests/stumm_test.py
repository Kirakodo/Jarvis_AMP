"""Stumm / nicht mehr zuhören: Sprachbefehle ("Sei stumm", "Hör nicht mehr zu" …) landen bei der richtigen HUD-Aktion,
ähnliche Sätze nicht; das Werkzeug hud_bedienen kennt die neuen Aktionen; das HUD hat die Knöpfe im Chat-Kopf.
Aufruf: python tests/stumm_test.py
"""
import asyncio
import os
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-stumm-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))

import hud_server as h  # noqa: E402

FAIL = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        FAIL.append(msg)


FAELLE = {
    "Sei stumm": "stumm_an", "Jarvis, schalte dich stumm": "stumm_an", "Ton aus": "stumm_an", "sprich nicht mehr": "stumm_an",
    "sei leise bitte": "stumm_an", "Vorlesen aus": "stumm_an",
    "Sprich wieder": "stumm_aus", "Stummschaltung aufheben": "stumm_aus", "Vorlesen an": "stumm_aus", "schalte den Ton wieder an": "stumm_aus",
    "Hör nicht mehr zu": "zuhoeren_aus", "Jarvis, hör auf zuzuhören": "zuhoeren_aus", "Wachwort aus": "zuhoeren_aus",
    "Schalte das Mikrofon aus": "zuhoeren_aus",
    # darf nichts auslösen
    "Hör nur zu": "", "mach an": "", "Schalte das Licht an": "", "Was ist stumm?": "", "wie schalte ich das Wachwort aus?": "",
    "Leere den Chat": "chat_leeren", "Töne aus": "toene_aus", "Klickgeräusche aus": "toene_aus", "Schalte die Töne wieder an": "toene_an",
}
for satz, soll in FAELLE.items():
    ist = h._hud_match(satz)
    check(ist == soll, f"{satz!r} -> {ist or '-'} (soll {soll or '-'})")

for akt in ("stumm_an", "stumm_aus", "zuhoeren_aus", "zuhoeren_an", "toene_aus", "toene_an"):
    r = asyncio.run(h._t_hud_bedienen({"aktion": akt}, {}))
    check(r.get("_client", {}).get("hud") == akt, f"hud_bedienen kennt {akt}")

html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
for frag in ('data-qc="voice"', 'data-qc="wake"', 'data-qc="listen"', 'data-act="qc-wake"', 'id="i-ear-off"',
             'a === "stumm_an"', 'data-qc="sfx"', 'if (!settings.uiClick) return;', 'id="qc-float"', 'id="i-mic-chat"', 'var MLP = {', 'co-exp" data-act="export"', 'MLP.reply()', 'id="opt-uiclick"', 'a === "zuhoeren_aus"', "var QC = {"):
    check(frag in html, "HUD enthält " + frag)

print("\nFEHLER: " + str(len(FAIL)) if FAIL else "\nAlles ok")
sys.exit(1 if FAIL else 0)
