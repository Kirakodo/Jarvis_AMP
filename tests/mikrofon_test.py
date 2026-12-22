"""Mikrofon-Empfindlichkeit: /stt und /ue/stt heben mit Profil (sens, gain) leise Sprache an und machen die
Stimmenerkennung nachsichtiger; ohne Profil bleibt alles wie bisher. Whisper wird nachgebaut (kein Modell nötig).
Aufruf: python tests/mikrofon_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-mikro-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))

# Leiser Vortrag: Sprache sehr leise (rms ~0.004), dazu ein einzelnes lautes Klopfen
rng = np.random.default_rng(1)
t = np.arange(32000) / 16000
LEISE = (0.006 * np.sin(2 * np.pi * 220 * t) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t)) + rng.normal(0, 0.0005, t.size)).astype(np.float32)
LEISE[8000] = 0.6

fw = types.ModuleType("faster_whisper")
fw.decode_audio = lambda f, sampling_rate=16000: LEISE.copy()
sys.modules["faster_whisper"] = fw

import hud_server as h  # noqa: E402

fehler = []
calls = []


class Seg:
    text = " Hallo zusammen"
    avg_logprob = -0.3


class Info:
    language = "de"
    language_probability = 0.9


class Model:
    def transcribe(self, x, **kw):
        calls.append((np.asarray(x), kw))
        return iter([Seg()]), Info()


h._stt_get = lambda: Model()


class Upload:
    async def read(self):
        return b"RIFF"


def check(cond, msg):
    if not cond:
        fehler.append(msg)
        print("FEHLER:", msg)


def rms(x):
    k = x.size // 480
    e = np.sqrt(np.mean(x[: k * 480].reshape(k, 480) ** 2, axis=1))
    return float(np.percentile(e, 90))


async def main():
    # Ohne Profil: wie bisher (Spitze auf 0.9, Standard-Stimmenerkennung)
    r = await h.stt(Upload(), "de", "Jarvis", "1", "1")
    x, kw = calls[-1]
    check(r.status_code == 200, f"/stt ohne Profil: {r.status_code}")
    check(abs(float(np.max(np.abs(x))) - 0.9) < 1e-3, f"Ohne Profil Spitze {np.max(np.abs(x))}")
    check(kw.get("vad_parameters") is None, f"Ohne Profil VAD verändert: {kw.get('vad_parameters')}")
    normal = rms(x)

    # Vortrag-Profil: leise Sprache deutlich lauter, Spitze weich begrenzt, Stimmenerkennung nachsichtiger
    await h.stt(Upload(), "de", "Jarvis", "3", "6")
    x, kw = calls[-1]
    check(rms(x) > normal * 3, f"Vortrag hebt nicht an: {rms(x):.4f} vs {normal:.4f}")
    check(float(np.max(np.abs(x))) <= 0.951, f"Vortrag übersteuert: {np.max(np.abs(x))}")
    check(kw.get("vad_parameters") == {"threshold": 0.3}, f"Vortrag VAD: {kw.get('vad_parameters')}")
    print(f"Pegel Sprache: normal {normal:.4f}, Vortrag {rms(x):.4f}")

    # Unsinnige Werte werden begrenzt
    await h.stt(Upload(), "de", "Jarvis", "99", "abc")
    x, kw = calls[-1]
    check(kw.get("vad_parameters") == {"threshold": 0.2}, f"sens 99 nicht begrenzt: {kw.get('vad_parameters')}")
    check(abs(float(np.max(np.abs(x))) - 0.9) < 1e-3, "gain abc nicht als 1 behandelt")

    # Übersetzer: gleiches Profil
    await h.ue_stt(Upload(), "", "", "2", "3")
    x, kw = calls[-1]
    check(kw.get("vad_parameters") == {"threshold": 0.4} and rms(x) > normal * 1.5, f"/ue/stt Profil: {kw.get('vad_parameters')} {rms(x):.4f}")
    await h.ue_stt(Upload(), "", "")
    check("vad_parameters" not in calls[-1][1], "/ue/stt ohne Profil verändert")

    # Profil gilt nur für die eigene Anfrage
    check(h._stt_opts.get() == (1.0, 1.0), f"Profil sickert durch: {h._stt_opts.get()}")

    # Echo Spot/R1 (fern=1): besseres Modell, sobald es geladen ist; alle anderen behalten das normale
    class Klein(Model):
        def transcribe(self, x, **kw):
            fern_calls.append(1)
            return super().transcribe(x, **kw)

    fern_calls = []
    geladen = []
    h._ram_frei_mb = lambda: 8000
    h._stt_load = lambda name: (geladen.append(name), Klein())[1]
    await h.stt(Upload(), "de", "Jarvis", "3", "1", "1")   # stößt das Laden an
    for _ in range(100):
        if h._stt_fern_state["zustand"] == "bereit":
            break
        await asyncio.sleep(0.02)
    check(geladen == ["small"] and h.STT_FERN_FLAG.exists(), f"Modell für Echo nicht geladen: {geladen}")
    fern_calls.clear()
    await h.stt(Upload(), "de", "Jarvis", "3", "1", "1")
    check(len(fern_calls) == 1, "Echo nutzt das bessere Modell nicht")
    await h.stt(Upload(), "de", "Jarvis", "1", "1", "")
    check(len(fern_calls) == 1, "PC/Handy sollte beim normalen Modell bleiben")
    for _ in range(3):
        h._stt_fern_zeit(20.0)
    await h.stt(Upload(), "de", "Jarvis", "3", "1", "1")
    check(len(fern_calls) == 1 and h._stt_fern_state["zustand"] == "aus", "Zu langsam: kein Rückfall auf das normale Modell")
    h._stt_fern_state.update(model=None, zustand="", zeiten=[])
    h._ram_frei_mb = lambda: 700
    h._stt_fern_laden()
    check(h._stt_fern_state["zustand"] == "aus", "Zu wenig Speicher: Modell trotzdem geladen")


asyncio.run(main())
shutil.rmtree(tmp, ignore_errors=True)
print("OK" if not fehler else f"{len(fehler)} Fehler")
sys.exit(1 if fehler else 0)
