"""Lokaler Sprachdienst fuer Jarvis (Piper, offline).

POST /synthesize  JSON {"text": "...", "length_scale": 1.0, "noise_scale": 0.667,
                        "noise_w_scale": 0.8, "sentence_silence": 0.15, "voice": "de_DE-thorsten-high",
                        "speaker": "whisper"}   (speaker nur bei Stimmen mit mehreren Sprechern)
                  -> audio/wav
GET  /voices      -> Liste der vorhandenen Stimmen (+ Sprecher je Stimme)

Neben Piper: Kyutai Pocket TTS (Deutsch, läuft auf der CPU, natürlichere Betonung), Stimmen „pocket-<name>“ mit den
fertigen Sprechern des Modells (kein Stimmklonen). Nur wenn das Paket pocket-tts installiert ist; sonst springt Piper ein.
GET  /health

Lauscht nur auf 127.0.0.1 (Port 8766, per JARVIS_TTS_PORT aenderbar). Die Stimme bleibt im Speicher, dadurch sind Antworten schnell.
"""

from __future__ import annotations

import io
import json
import os
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from piper_tts import PiperVoice, SynthesisConfig

HERE = Path(__file__).resolve().parent
VOICE_DIR = Path(os.environ.get("JARVIS_VOICE_DIR", HERE / "voices"))
DEFAULT_VOICE = os.environ.get("JARVIS_VOICE", "de_DE-thorsten-high")
DEFAULT_SPEED = float(os.environ.get("JARVIS_SPEECH_SPEED", "1.0") or 1.0)
PORT = int(os.environ.get("JARVIS_TTS_PORT", "8766"))

_voices: dict[str, PiperVoice] = {}
_lock = threading.Lock()

# ---- Kyutai Pocket TTS (CC-BY-4.0, fertige Sprecher, ohne Stimmklonen) ----
POCKET_LANG = os.environ.get("JARVIS_POCKET_LANG", "german")
POCKET_VOICES = ["charles", "george", "stuart_bell", "juergen", "paul", "michael", "anna", "vera"]
_pocket = {"model": None, "states": {}, "err": ""}
_pocket_lock = threading.Lock()


def pocket_ok() -> bool:
    try:
        import importlib
        import importlib.util
        if importlib.util.find_spec("pocket_tts") is None:
            importlib.invalidate_caches()   # nach Nachinstallation aus dem HUD ohne Neustart erkennen
            return importlib.util.find_spec("pocket_tts") is not None
        return True
    except (ImportError, ValueError):
        return False


POCKET_LANGSAM = float(os.environ.get("JARVIS_POCKET_LANGSAM", "1.08"))   # >1 = ruhiger (Grundtempo des Modells ist flott)


def dehnen(x, faktor: float, sr: int):
    """Zeitdehnung ohne Tonhöhenänderung (WSOLA): faktor 1.1 = 10 % langsamer. Reines numpy, kein Zusatzpaket."""
    import numpy as np
    if abs(faktor - 1.0) < 0.01 or x.size < sr // 10:
        return x
    n = int(sr * 0.04)               # 40-ms-Fenster
    hs = n // 2                      # Ausgabe-Schritt
    ha = hs / faktor                 # Eingabe-Schritt
    such = int(sr * 0.01)            # ±10 ms Suche nach der passendsten Stelle
    win = np.hanning(n).astype(np.float32)
    anz = int((x.size - n - such) / ha)
    if anz < 2:
        return x
    y = np.zeros(anz * hs + n, dtype=np.float32)
    norm = np.zeros_like(y)
    pos_vor = 0
    for i in range(anz):
        soll = int(i * ha)
        if i == 0:
            p = soll
        else:   # Stelle suchen, die am besten an das bisher Ausgegebene anschließt
            ref = x[pos_vor + hs: pos_vor + hs + n]
            lo, hi = max(0, soll - such), min(x.size - n, soll + such)
            if hi <= lo or ref.size < n:
                p = min(soll, x.size - n)
            else:
                seg = np.lib.stride_tricks.sliding_window_view(x[lo:hi + n], n)[: hi - lo + 1]
                p = lo + int(np.argmax(seg @ ref))
        y[i * hs: i * hs + n] += x[p: p + n] * win
        norm[i * hs: i * hs + n] += win
        pos_vor = p
    return y / np.maximum(norm, 1e-3)


def pocket_wav(text: str, name: str, silence: float = 0.25, langsam: float = 1.0) -> bytes:
    """Text -> WAV (16 Bit, mono) mit einem fertigen Pocket-TTS-Sprecher. Satzweise, damit lange Antworten stabil bleiben."""
    import re
    import numpy as np
    with _pocket_lock:   # Modell ist nicht threadsicher
        if _pocket["model"] is None:
            from pocket_tts import TTSModel  # noqa: PLC0415
            _pocket["model"] = TTSModel.load_model(language=POCKET_LANG)
        m = _pocket["model"]
        if name not in _pocket["states"]:
            _pocket["states"][name] = m.get_state_for_audio_prompt(name)
        st = _pocket["states"][name]
        sr = m.sample_rate
        teile = [t.strip() for t in re.findall(r"[^.!?]+[.!?]*", text) if t.strip()] or [text]
        # kurze Sätze zusammen: Betonung im Zusammenhang
        # jeder Satz einzeln mit echter Pause danach (21.12. Sven: nicht so schnell hintereinander reden);
        # nur sehr kurze Sätze („Gewiss.“) hängen am nächsten, damit sie nicht abgehackt klingen
        stuecke: list[str] = []
        for t in teile:
            if stuecke and len(stuecke[-1]) < 25:
                stuecke[-1] += " " + t
            else:
                stuecke.append(t)
        pause = np.zeros(int(sr * max(0.45, silence + 0.15)), dtype=np.float32)
        out = []
        for t in stuecke:
            a = m.generate_audio(st, t).detach().cpu().numpy().reshape(-1).astype(np.float32)
            out += [dehnen(a, POCKET_LANGSAM * langsam, sr), pause]
    pcm = (np.clip(np.concatenate(out), -1.0, 1.0) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)
    return buf.getvalue()


def available() -> list[str]:
    return sorted(p.name[: -len(".onnx")] for p in VOICE_DIR.glob("*.onnx"))


def available_all() -> list[str]:
    return available() + ([f"pocket-{v}" for v in POCKET_VOICES] if pocket_ok() else [])


def speakers(name: str) -> list[str]:
    """Sprecher-Namen einer Stimme (leer = nur ein Sprecher), direkt aus der .onnx.json."""
    try:
        cfg = json.loads((VOICE_DIR / f"{name}.onnx.json").read_text(encoding="utf-8"))
        return list((cfg.get("speaker_id_map") or {}).keys()) if int(cfg.get("num_speakers") or 1) > 1 else []
    except (OSError, ValueError):
        return []


def speaker_id(voice: PiperVoice, speaker) -> int | None:
    if voice.config.num_speakers <= 1 or speaker in (None, ""):
        return None
    if isinstance(speaker, int) or str(speaker).isdigit():
        sid = int(speaker)
        return sid if 0 <= sid < voice.config.num_speakers else None
    return voice.config.speaker_id_map.get(str(speaker))


def get_voice(name: str) -> PiperVoice:
    if name not in available():
        name = DEFAULT_VOICE
    with _lock:
        if name not in _voices:
            _voices[name] = PiperVoice.load(str(VOICE_DIR / f"{name}.onnx"))
        return _voices[name]


def clamp(v, lo, hi, default):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # ruhig bleiben
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, b'{"status":"ok"}', "application/json")
        elif self.path == "/voices":
            self._send(200, json.dumps({"voices": available_all(), "default": DEFAULT_VOICE, "version": 3, "pocket": pocket_ok(),
                                          "speakers": {v: speakers(v) for v in available()}}).encode(), "application/json")
        else:
            self._send(404, b"{}", "application/json")

    def do_POST(self):
        if self.path != "/synthesize":
            return self._send(404, b"{}", "application/json")
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            text = str(data.get("text", "")).strip()[:4000]
            if not text:
                return self._send(400, b'{"detail":"Kein Text"}', "application/json")
            vname = str(data.get("voice") or DEFAULT_VOICE)
            if vname.startswith("pocket-") and vname[7:] in POCKET_VOICES and pocket_ok():
                try:
                    return self._send(200, pocket_wav(text, vname[7:], clamp(data.get("sentence_silence"), 0.0, 1.5, 0.25),
                                                         clamp(data.get("length_scale"), 0.7, 1.5, 1.0)), "audio/wav")
                except Exception as exc:  # noqa: BLE001 - Ersatz: Piper, damit Jarvis nie stumm bleibt
                    _pocket["err"] = str(exc)[:300]
                    vname = DEFAULT_VOICE
            voice = get_voice(vname)
            cfg = SynthesisConfig(
                length_scale=clamp(data.get("length_scale"), 0.5, 2.0, DEFAULT_SPEED),
                noise_scale=clamp(data.get("noise_scale"), 0.0, 1.5, 0.667),
                noise_w_scale=clamp(data.get("noise_w_scale"), 0.0, 1.5, 0.8),
                sentence_silence=clamp(data.get("sentence_silence"), 0.0, 1.5, 0.15),
                speaker_id=speaker_id(voice, data.get("speaker")),
            )
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                voice.synthesize_wav(text, w, syn_config=cfg)
            self._send(200, buf.getvalue(), "audio/wav")
        except Exception as exc:  # noqa: BLE001
            self._send(500, json.dumps({"detail": str(exc)}).encode(), "application/json")


if __name__ == "__main__":
    get_voice(DEFAULT_VOICE)  # vorladen
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
