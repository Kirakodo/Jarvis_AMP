"""Husten, Niesen, Lachen, Klopfen dürfen Jarvis nicht wecken: Whisper erfindet daraus „Hallo Jarvis.“ (Hinweis auf das Wachwort).
Die Fälle unten sind Messwerte aus echten Aufnahmen (ESC-50: Husten, Niesen, Schnarchen …) und gesprochenen Jarvis-Sätzen.
Whisper und Silero werden nachgebaut (kein Modell nötig).  Aufruf: python tests/husten_test.py
"""
import asyncio
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-husten-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))

fw = types.ModuleType("faster_whisper")
fw.__path__ = []
fw.decode_audio = lambda f, sampling_rate=16000: np.random.default_rng(1).normal(0, 0.05, 32000).astype(np.float32)
vad = types.ModuleType("faster_whisper.vad")
STIMME = [0]   # ms sichere Stimme
vad.get_vad_model = lambda: lambda x: np.where(np.arange(x.size // 512) < STIMME[0] // 32, 0.95, 0.1)
sys.modules["faster_whisper"], sys.modules["faster_whisper.vad"] = fw, vad

import hud_server as h  # noqa: E402

SEGS: list = []


class Model:
    def transcribe(self, x, **kw):
        return iter([types.SimpleNamespace(text=" " + t, no_speech_prob=ns, avg_logprob=lp) for t, ns, lp in SEGS]), None


h._stt_get = lambda: Model()

# (Text von Whisper, no_speech_prob, avg_logprob, Stimme in ms)
GERAEUSCH = [
    ("Hallo Jarvis. Hallo Jarvis. Hallo Jarvis.", 0.75, -0.47, 32),   # Husten
    ("Hallo Jarvis. Hallo Jarvis.", 0.28, -0.90, 448),
    ("Hallo Jarvis.", 0.12, -0.88, 0), ("Hallo Jarvis.", 0.18, -0.54, 160),
    ("Hallo Jarvis.", 0.45, -0.95, 192),
    ("Hallo Jarvis, wie spät ist es?", 0.67, -0.62, 0),
    ("Hallo Jarvis, wie spät ist es? Jarvis, wie spät ist es?", 0.40, -0.60, 160),
    ("Hallo Jarvis.", 0.13, -0.94, 0),                                # Niesen
    ("Hallo Jarvis.", 0.36, -0.39, 0),                                # Klatschen
    ("Hallo Jarvis, wie spät ist es?", 0.38, -0.57, 0),               # Schnarchen
    ("Hallo Jarvis.", 0.84, -0.58, 96),                               # Mausklick
    ("Puh!", 0.10, -1.06, 192), ("Ah, ah, ah, ah, ah!", 0.59, -0.73, 96), ("Hahahaha!", 0.26, -1.35, 32),
    ("Ja, ja, ja, ja.", 0.44, -1.03, 32),
]
SPRACHE = [
    ("Jarvis.", 0.01, -0.39, 320), ("Jarvis.", 0.01, -0.82, 352), ("Hallo Jarvis.", 0.02, -0.78, 576),
    ("Ja, Jarvis.", 0.01, -0.45, 0), ("Jarvis.", 0.01, -0.50, 192),
    ("Jarvis, wie spät ist es?", 0.02, -0.40, 900), ("Hallo Jarvis, wie wird das Wetter morgen?", 0.03, -0.30, 1300),
    ("Jarvis, stopp.", 0.00, -0.30, 544),
    ("Ja.", 0.07, -0.44, 0), ("Nein.", 0.02, -0.27, 0), ("Stopp.", 0.02, -0.50, 200), ("Stopp, stopp, stopp, stopp!", 0.02, -0.50, 700),
    ("Ich gehe jetzt einkaufen und komme gleich wieder.", 0.48, -0.90, 0),   # leise, weit weg
]
fehler = []


async def stt(segs, ms, wort="Jarvis"):
    import json
    SEGS[:] = segs
    STIMME[0] = ms

    class Upload:
        async def read(self):
            return b"RIFF"
    return json.loads((await h.stt(Upload(), "de", wort, "1", "1")).body)


def check(cond, msg):
    if not cond:
        fehler.append(msg)
        print("FEHLER:", msg)


async def main():
    for t, ns, lp, ms in GERAEUSCH:
        r = await stt([(t, ns, lp)], ms)
        check(r["text"] == "" and r.get("geraeusch"), f"Geräusch kommt durch: {t} {ns} {lp} {ms} -> {r['text']!r}")
    for t, ns, lp, ms in SPRACHE:
        r = await stt([(t, ns, lp)], ms)
        check(r["text"] == t and "geraeusch" not in r, f"Sprache verworfen: {t} {ns} {lp} {ms} -> {r['text']!r}")
    # Erst Husten, dann ein echter Satz: nur der Satz bleibt
    r = await stt([("Hallo Jarvis.", 0.7, -0.7), ("Jarvis, mach das Licht an.", 0.02, -0.3)], 900)
    check(r["text"] == "Jarvis, mach das Licht an.", f"Husten vor Satz: {r['text']!r}")
    # Zweimal gehustet, zwei Stücke
    r = await stt([("Hallo Jarvis.", 0.2, -0.7), ("Hallo Jarvis.", 0.2, -0.7)], 200)
    check(r["text"] == "", f"Zwei Husten-Stücke: {r['text']!r}")
    # Eigenes Wachwort
    r = await stt([("Hallo Friday.", 0.5, -0.6)], 64, "Friday")
    check(r["text"] == "", f"Eigenes Wachwort aus Geräusch: {r['text']!r}")
    r = await stt([("Friday.", 0.02, -0.4)], 400, "Friday")
    check(r["text"] == "Friday.", f"Eigenes Wachwort verworfen: {r['text']!r}")
    # Altes faster-whisper ohne messbare Stimme: Sprache geht weiter, klares Geräusch nicht
    alt, vad.get_vad_model = vad.get_vad_model, None
    r = await stt([("Jarvis.", 0.01, -0.8)], 0)
    check(r["text"] == "Jarvis.", "Ohne Silero wird Sprache verworfen")
    r = await stt([("Hallo Jarvis.", 0.6, -0.6)], 0)
    check(r["text"] == "", "Ohne Silero kommt Geräusch durch")
    vad.get_vad_model = alt


asyncio.run(main())
shutil.rmtree(tmp, ignore_errors=True)
print("OK" if not fehler else f"{len(fehler)} Fehler")
sys.exit(1 if fehler else 0)
