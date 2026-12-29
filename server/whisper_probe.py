"""Probe für eine neue faster-whisper-Version, bevor Jarvis sie benutzt: kennt sie alles, was server/hud/hud_server.py aufruft, und erkennt sie
wirklich Sprache? Aufruf: python -I whisper_probe.py <Ordner mit den geladenen Modellen>. Rückgabe 0 = passt, sonst steht der Grund in der letzten Zeile."""
import inspect
import sys
from pathlib import Path

BRAUCHT = ("language", "beam_size", "vad_filter", "vad_parameters", "initial_prompt", "hotwords", "condition_on_previous_text")


def probe(cache: Path) -> str:
    import numpy as np
    from faster_whisper import WhisperModel
    from faster_whisper.vad import VadOptions, get_vad_model
    fehlt = [x for x in BRAUCHT if x not in inspect.signature(WhisperModel.transcribe).parameters]
    if fehlt:
        return "kennt nicht mehr: " + ", ".join(fehlt)
    VadOptions(threshold=0.5)
    ton = (np.random.default_rng(1).standard_normal(16384) * 0.01).astype(np.float32)
    if np.asarray(get_vad_model()(ton)).reshape(-1).size < 16:
        return "erkennt Sprachpausen anders als bisher"
    # Aufnahme lesen, wie _ton_lesen in hud_server.py („metadata_errors“ fehlt in PyAV ab 19, das fängt Jarvis ab)
    import io
    import wave
    from faster_whisper import decode_audio
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes((ton * 32767).astype("<i2").tobytes())
    try:
        n = decode_audio(io.BytesIO(puffer.getvalue()), sampling_rate=16000).size
    except TypeError as exc:
        if "metadata_errors" not in str(exc):
            raise
        n = ton.size
    if abs(n - ton.size) > 1600:
        return "liest Aufnahmen nicht mehr richtig"
    da = sorted((p for p in cache.glob("models--*whisper*/snapshots/*/model.bin")), key=lambda p: p.stat().st_size)
    if da:   # kleinstes schon geladenes Modell, hier wird nichts aus dem Netz geholt
        m = WhisperModel(str(da[0].parent), device="cpu", compute_type="int8")
        segs, info = m.transcribe(ton, language="de", beam_size=5, vad_filter=False, initial_prompt="Jarvis", hotwords="Jarvis", condition_on_previous_text=False)
        for s in segs:
            float(s.avg_logprob), float(s.no_speech_prob), s.start, s.end, s.text.strip()
        if info.language != "de":
            return "liefert keine Sprache mehr"
    return ""


if __name__ == "__main__":
    try:
        grund = probe(Path(sys.argv[1]))
    except Exception as exc:  # noqa: BLE001
        grund = f"läuft nicht: {type(exc).__name__}: {str(exc)[:160]}"
    if grund:
        print(grund.replace("\n", " ").replace("\t", " "))
        sys.exit(1)
