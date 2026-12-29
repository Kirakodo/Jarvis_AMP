"""Aufnahmen lesen mit dem echten faster-whisper und dem gerade neuesten PyAV: PyAV 19 ließ „metadata_errors“ weg, danach brach jede
Spracherkennung mit HTTP 500 ab (Svens PC, 29.12.). Aufruf: python tests/ton_test.py
"""
import importlib.metadata
import io
import os
import shutil
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-ton-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_NO_STT_PRELOAD="1")
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

b = io.BytesIO()
with wave.open(b, "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000)
    w.writeframes((np.sin(np.arange(96000) / 20) * 9000).astype("<i2").tobytes())
print("PyAV", importlib.metadata.version("av"), "faster-whisper", importlib.metadata.version("faster-whisper"))
for n in (1, 2):   # beim zweiten Mal ist PyAV schon angepasst
    x = h._ton_lesen(b.getvalue())
    assert x.dtype == np.float32 and abs(x.size - 32000) < 400 and 0.2 < float(np.abs(x).max()) < 0.35, (x.dtype, x.size, x.max())
assert abs(h._ton_lesen(b.getvalue(), 8000).size - 16000) < 400
print("OK   Aufnahme wird gelesen")
os._exit(0)
