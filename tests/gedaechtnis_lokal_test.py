"""Gedächtnis-Fragen beantwortet das Server-Modell (Sven 26.12.: „Weiter das Modell auf deinem Server“).
Fehlerbild: Das Wort „Gedächtnis“ in der Anweisung machte daraus Hintergrund-Arbeit ohne Vorrang, und das PC-Programm brach nach 90 s ab.
Kein Netz nötig. Aufruf: python tests/gedaechtnis_lokal_test.py"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-gedlokal-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_DATA_DIR=str(tmp / "data"), JARVIS_NEMOTRON_AUTO="0")
sys.path.insert(0, str(tmp))
os.chdir(tmp)
import hud_server as h  # noqa: E402

h._db_init()

fehler = []


def check(ok, was):
    print(("ok   " if ok else "FEHL ") + was, flush=True)
    if not ok:
        fehler.append(was)


extern, lokal = [], []


async def nichts():
    return None


async def f_call(conf, *a, **k):
    extern.append(conf["provider"])
    return "Aus dem Internet. [1]"


async def f_lokal(messages, max_tokens, temperature, json_mode=False, model=""):
    lokal.append((h._KI_TASK.get(), h._ki_fristen()))
    return {"text": "Vorher Bescheid geben. [1]", "source": "lokal", "model": "qwen"}


h._ollama_installed_refresh = nichts
h._ai_confs = lambda *a, **k: [{"provider": "anthropic", "model": "claude", "url": "http://127.0.0.1:9", "key": "x"}]
h._ai_call = f_call
h._ai_local_once = f_lokal
eintrag = [{"id": 1, "kind": "fakt", "ts": time.time(), "text": "Neustart: Sven vorher Bescheid geben.", "score": 0.9}]

r = asyncio.run(h.mem_answer("Was muss ich vor einem Neustart beachten?", hits=list(eintrag)))
check(r["text"] == "Vorher Bescheid geben." and len(r["sources"]) == 1, f"Antwort vom Server-Modell mit Quelle: {r['text']}")
check(not extern, "Einträge gehen nicht ins Internet, obwohl eine Internet-KI eingerichtet ist")
check(lokal and lokal[0][0] == "chat", f"Zählt als wartender Nutzer, nicht als Hintergrund: {lokal}")
check(lokal and lokal[0][1][1] + 60 < h._MEM_WARTEN, "Server gibt auf, bevor der PC abbricht (auch mit kaltem Modell)")
check(not h._KI_NUR_LOKAL.get() and not h._KI_TASK.get(), "Danach alles wie vorher")
check(h._ki_fristen()[0] == h._ki_warte(), "Andere Fragen warten wie bisher")

w = lambda pfad, d=None: h._upstream_warten(pfad, json.dumps(d or {}).encode()).read  # noqa: E731
check(w("/j/mem/ask") == h._MEM_WARTEN, "PC wartet beim Gedächtnis-Fenster lange")
check(w("/j/intent", {"text": "Was weißt du über den Lichtvorhang?"}) == h._MEM_WARTEN, "PC wartet bei „Was weißt du über …“ lange")
check(w("/j/intent", {"text": "Licht an"}) == 90 and w("/j/status") == 90, "Alles andere bleibt bei 90 s")
check(h._upstream_warten("/j/intent", b"kaputt").read == 90, "Kaputte Anfrage stört nicht")

print("\nalles ok" if not fehler else f"\n{len(fehler)} Fehler")
sys.stdout.flush()
os._exit(1 if fehler else 0)
