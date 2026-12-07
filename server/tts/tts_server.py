"""Lokaler Sprachdienst fuer Jarvis (Piper, offline).

POST /synthesize  JSON {"text": "...", "length_scale": 1.0, "noise_scale": 0.667,
                        "noise_w_scale": 0.8, "sentence_silence": 0.15, "voice": "de_DE-thorsten-high",
                        "speaker": "whisper"}   (speaker nur bei Stimmen mit mehreren Sprechern)
                  -> audio/wav
GET  /voices      -> Liste der vorhandenen Stimmen (+ Sprecher je Stimme)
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


def available() -> list[str]:
    return sorted(p.name[: -len(".onnx")] for p in VOICE_DIR.glob("*.onnx"))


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
            self._send(200, json.dumps({"voices": available(), "default": DEFAULT_VOICE, "version": 2,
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
            voice = get_voice(str(data.get("voice") or DEFAULT_VOICE))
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
