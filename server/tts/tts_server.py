"""Lokaler Sprachdienst fuer Jarvis (Piper, offline).

POST /synthesize  JSON {"text": "...", "length_scale": 1.0, "noise_scale": 0.667,
                        "noise_w_scale": 0.8, "sentence_silence": 0.15, "voice": "de_DE-thorsten-high",
                        "speaker": "whisper"}   (speaker nur bei Stimmen mit mehreren Sprechern)
                  -> audio/wav
GET  /voices      -> Liste der vorhandenen Stimmen (+ Sprecher je Stimme)

Neben Piper: Kyutai Pocket TTS (Deutsch, läuft auf der CPU, natürlichere Betonung), Stimmen „pocket-<name>“ mit den
fertigen Sprechern des Modells. Nur wenn das Paket pocket-tts installiert ist; sonst springt Piper ein.
Eigene Stimmen „eigen-<id>“ (Fenster „Stimme lernen“, nur mit Zustimmung der Person): einmal aus referenz.wav gebaut
(POST /eigen/bauen, braucht die Klon-Gewichte von Hugging Face), danach nur noch die fertige stimme.safetensors.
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


# Eigene Stimmen: <Datenordner>/stimmen/<id>/stimme.safetensors (vom HUD angelegt, nur mit Zustimmung der Person)
EIGEN_DIR = Path(os.environ.get("JARVIS_EIGEN_DIR") or (Path(os.environ["JARVIS_DATA_DIR"]) / "stimmen" if os.environ.get("JARVIS_DATA_DIR")
                                                         else HERE.parent / "hud" / "data" / "stimmen"))


def eigen_pfad(name: str) -> Path | None:
    import re
    if not re.fullmatch(r"[a-f0-9]{12}", name or ""):
        return None
    f = EIGEN_DIR / name / "stimme.safetensors"
    return f if f.is_file() else None


def eigen_bauen(vid: str, hf_token: str = "") -> dict:
    """referenz.wav -> stimme.safetensors. Braucht das Pocket-Modell MIT Stimmklon-Gewichten (auf Hugging Face freigeschaltet:
    huggingface.co/kyutai/pocket-tts, Bedingungen annehmen + Token). Danach reicht das normale Modell."""
    import re
    if not re.fullmatch(r"[a-f0-9]{12}", vid or ""):
        raise ValueError("ungültige Stimme")
    ref = EIGEN_DIR / vid / "referenz.wav"
    if not ref.is_file():
        raise FileNotFoundError("referenz.wav fehlt")
    if not pocket_ok():
        raise RuntimeError("Pocket TTS ist auf dem Server nicht installiert")
    from pocket_tts import TTSModel, export_model_state  # noqa: PLC0415
    alt = os.environ.get("HF_TOKEN")
    if hf_token:
        os.environ["HF_TOKEN"] = hf_token
    try:
        with _pocket_lock:
            m = TTSModel.load_model(language=POCKET_LANG)   # eigenes Exemplar mit Klon-Gewichten (falls freigeschaltet)
            if not getattr(m, "has_voice_cloning", True):
                raise PermissionError("Die Stimmklon-Gewichte von Pocket TTS sind nicht freigeschaltet. Auf huggingface.co/kyutai/pocket-tts "
                                      "anmelden, Bedingungen annehmen und einen Hugging-Face-Token in Jarvis eintragen.")
            st = m.get_state_for_audio_prompt(ref, truncate=True)
            dst = EIGEN_DIR / vid / "stimme.safetensors"
            export_model_state(st, dst.with_suffix(".part"))
            dst.with_suffix(".part").replace(dst)
            _pocket["states"].pop("eigen-" + vid, None)
            del m
    finally:
        if hf_token:
            if alt is None:
                os.environ.pop("HF_TOKEN", None)
            else:
                os.environ["HF_TOKEN"] = alt
    return {"ok": True}


# ---- OmniVoice (k2-fsa/Xiaomi, 600+ Sprachen): automatische Stimme, Stimmdesign per Merkmalen, Stimmklon nur für gelernte
# Stimmen mit Zustimmung (Fenster „Stimme lernen“). Gewichte CC-BY-NC (privat ok). Läuft auf CPU, mit GPU schneller.
# Damit eine entworfene Stimme in jedem Satz gleich klingt: einmal eine Probe mit den Merkmalen erzeugen und daraus eine feste
# Stimme (Prompt) machen; die liegt in <Datenordner>/omnivoice/<name>.pt.
OMNI_DIR = EIGEN_DIR.parent / "omnivoice"
OMNI_STEPS = int(os.environ.get("JARVIS_OMNI_STEPS", "16"))   # 16 = schnell (CPU), 32 = beste Qualität
OMNI_PROBE = "Hallo, so klingt meine Stimme. Ich freue mich, dass wir uns unterhalten. Was kann ich heute für dich tun?"
OMNI_PRESETS = {   # fertige Stimmen = feste Merkmal-Kombinationen (OmniVoice hat keine Sprecherliste, nur Merkmale)
    "mann-jung": "male, young adult, moderate pitch", "mann": "male, middle-aged, moderate pitch", "mann-tief": "male, middle-aged, very low pitch",
    "mann-alt": "male, elderly, low pitch", "frau-jung": "female, young adult, moderate pitch", "frau": "female, middle-aged, moderate pitch",
    "frau-tief": "female, middle-aged, low pitch", "frau-hoch": "female, young adult, high pitch", "frau-alt": "female, elderly, moderate pitch",
    "kind": "child, high pitch", "jugend": "teenager, moderate pitch", "fluestern-mann": "male, young adult, whisper",
    "fluestern-frau": "female, young adult, whisper", "brit-mann": "male, middle-aged, low pitch, british accent",
    "brit-frau": "female, young adult, british accent", "us-mann": "male, young adult, american accent", "us-frau": "female, middle-aged, american accent",
    "aus-frau": "female, young adult, australian accent", "kan-mann": "male, middle-aged, canadian accent", "ind-mann": "male, young adult, indian accent",
}
_omni = {"model": None, "prompts": {}, "err": ""}
_omni_lock = threading.Lock()


def omni_ok() -> bool:
    try:
        import importlib
        import importlib.util
        if importlib.util.find_spec("omnivoice") is None:
            importlib.invalidate_caches()
            return importlib.util.find_spec("omnivoice") is not None
        return True
    except (ImportError, ValueError):
        return False


def _omni_model():
    if _omni["model"] is None:
        import torch  # noqa: PLC0415
        from omnivoice import OmniVoice  # noqa: PLC0415
        gpu = torch.cuda.is_available()
        _omni["model"] = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cuda:0" if gpu else "cpu",
                                                   dtype=torch.float16 if gpu else torch.float32)
    return _omni["model"]


def _omni_pcm(a) -> "object":
    import numpy as np
    return np.asarray(a[0] if isinstance(a, (list, tuple)) else a, dtype=np.float32).reshape(-1)


def omni_instruct(name: str) -> str:
    """Merkmale einer OmniVoice-Stimme: fertige (omni-<preset>) oder selbst entworfene (omni-d-<id>, Datei vom HUD)."""
    import re
    if name in OMNI_PRESETS:
        return OMNI_PRESETS[name]
    m = re.fullmatch(r"d-([a-f0-9]{12})", name)
    if m:
        f = OMNI_DIR / f"d-{m.group(1)}.json"
        if f.is_file():
            return str(json.loads(f.read_text(encoding="utf-8")).get("instruct") or "")
    return ""


def _omni_prompt(name: str):
    """Feste Stimme (Prompt) holen oder einmal bauen. name: preset | d-<id> | eigen-<id> | auto (None)."""
    from omnivoice import VoiceClonePrompt  # noqa: PLC0415
    if name == "auto":
        return None
    if name.startswith("eigen-"):
        f = EIGEN_DIR / name[6:] / "stimme_omni.pt" if len(name) == 18 else None
        if not f or not f.is_file():
            raise FileNotFoundError("eigene Stimme (OmniVoice) fehlt")
    else:
        f = OMNI_DIR / f"{name}.pt"
    key = f"{name}@{f.stat().st_mtime_ns if f.is_file() else 0}"
    if key in _omni["prompts"]:
        return _omni["prompts"][key]
    if not f.is_file():
        ins = omni_instruct(name)
        if not ins:
            raise FileNotFoundError("unbekannte OmniVoice-Stimme")
        omni_design(name, ins)
        key = f"{name}@{f.stat().st_mtime_ns}"
    _omni["prompts"] = {k: v for k, v in _omni["prompts"].items() if not k.startswith(name + "@")}
    _omni["prompts"][key] = VoiceClonePrompt.load(str(f))
    return _omni["prompts"][key]


def omni_design(name: str, instruct: str, probe: str = "") -> bytes:
    """Stimmdesign: Probe mit den Merkmalen erzeugen und als feste Stimme speichern. Gibt die Probe als WAV."""
    import torch  # noqa: PLC0415
    m = _omni_model()
    a = _omni_pcm(m.generate(text=probe or OMNI_PROBE, instruct=instruct, num_step=max(OMNI_STEPS, 24)))
    sr = getattr(m, "sampling_rate", 24000)
    pr = m.create_voice_clone_prompt(ref_audio=(torch.from_numpy(a).unsqueeze(0), sr), ref_text=probe or OMNI_PROBE)
    OMNI_DIR.mkdir(parents=True, exist_ok=True)
    tmp = OMNI_DIR / f"{name}.pt.part"
    pr.save(str(tmp))
    tmp.replace(OMNI_DIR / f"{name}.pt")
    return _wav(a, sr)


def omni_eigen(vid: str, ref_text: str) -> dict:
    """Gelernte Stimme (mit Zustimmung) für OmniVoice: referenz_kurz.wav (3-10 s) + Text -> stimme_omni.pt."""
    import re
    import torch  # noqa: PLC0415
    import numpy as np
    if not re.fullmatch(r"[a-f0-9]{12}", vid or ""):
        raise ValueError("ungültige Stimme")
    ref = EIGEN_DIR / vid / "referenz_kurz.wav"
    if not ref.is_file():
        raise FileNotFoundError("referenz_kurz.wav fehlt")
    with wave.open(str(ref)) as w:
        sr, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768.0
    with _omni_lock:
        m = _omni_model()
        pr = m.create_voice_clone_prompt(ref_audio=(torch.from_numpy(x).unsqueeze(0), sr), ref_text=ref_text or None)
        dst = EIGEN_DIR / vid / "stimme_omni.pt"
        pr.save(str(dst.with_suffix(".part")))
        dst.with_suffix(".part").replace(dst)
    return {"ok": True}


def _wav(a, sr: int) -> bytes:
    import numpy as np
    pcm = (np.clip(a, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)
    return buf.getvalue()


def omni_wav(text: str, name: str, speed: float = 1.0, steps: int = 0, silence: float = 0.25) -> bytes:
    """Text -> WAV mit OmniVoice. Nicht-Sprach-Zeichen wie [laughter], [sigh] gehen direkt im Text."""
    import numpy as np
    with _omni_lock:
        m = _omni_model()
        pr = _omni_prompt(name)
        kw = {"voice_clone_prompt": pr} if pr is not None else {}
        a = _omni_pcm(m.generate(text=text, speed=max(0.6, min(1.6, speed)), num_step=steps or OMNI_STEPS, **kw))
        sr = getattr(m, "sampling_rate", 24000)
    return _wav(np.concatenate([a, np.zeros(int(sr * max(0.1, silence)), np.float32)]), sr)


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
        if name.startswith("eigen-"):   # eigene Stimme: fertiger Zustand aus „Stimme lernen“
            f = eigen_pfad(name[6:])
            if f is None:
                raise FileNotFoundError("eigene Stimme fehlt")
            key = f"{name}@{f.stat().st_mtime_ns}"
            if key not in _pocket["states"]:
                _pocket["states"] = {k: v for k, v in _pocket["states"].items() if not k.startswith(name + "@")}
                _pocket["states"][key] = m.get_state_for_audio_prompt(f)
            name = key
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
    return (available() + ([f"pocket-{v}" for v in POCKET_VOICES] if pocket_ok() else [])
            + (["omni-auto"] + [f"omni-{k}" for k in OMNI_PRESETS] if omni_ok() else []))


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
            self._send(200, json.dumps({"voices": available_all(), "default": DEFAULT_VOICE, "version": 3, "pocket": pocket_ok(), "omni": omni_ok(),
                                          "speakers": {v: speakers(v) for v in available()}}).encode(), "application/json")
        else:
            self._send(404, b"{}", "application/json")

    def do_POST(self):
        if self.path == "/eigen/bauen":   # nur vom HUD (127.0.0.1): eigene Stimme aus referenz.wav bauen
            try:
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                return self._send(200, json.dumps(eigen_bauen(str(d.get("id") or ""), str(d.get("hf_token") or ""))).encode(), "application/json")
            except PermissionError as exc:
                return self._send(403, json.dumps({"detail": str(exc)}).encode(), "application/json")
            except Exception as exc:  # noqa: BLE001
                return self._send(500, json.dumps({"detail": str(exc)[:400]}).encode(), "application/json")
        if self.path in ("/omni/design", "/omni/eigen"):   # nur vom HUD: Stimmdesign / gelernte Stimme für OmniVoice
            try:
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if not omni_ok():
                    return self._send(404, b'{"detail":"OmniVoice ist nicht installiert"}', "application/json")
                if self.path == "/omni/eigen":
                    return self._send(200, json.dumps(omni_eigen(str(d.get("id") or ""), str(d.get("ref_text") or ""))).encode(), "application/json")
                import re
                name = str(d.get("name") or "")
                if not re.fullmatch(r"d-[a-f0-9]{12}", name):
                    return self._send(400, b'{"detail":"Name?"}', "application/json")
                ins = str(d.get("instruct") or "")[:300]
                OMNI_DIR.mkdir(parents=True, exist_ok=True)
                (OMNI_DIR / f"{name}.json").write_text(json.dumps({"instruct": ins}), encoding="utf-8")
                with _omni_lock:
                    wav_ = omni_design(name, ins, str(d.get("probe") or "")[:400])
                _omni["prompts"] = {k: v for k, v in _omni["prompts"].items() if not k.startswith(name + "@")}
                return self._send(200, wav_, "audio/wav")
            except ValueError as exc:   # z. B. unbekanntes Merkmal
                return self._send(400, json.dumps({"detail": str(exc)[:400]}).encode(), "application/json")
            except Exception as exc:  # noqa: BLE001
                _omni["err"] = str(exc)[:300]
                return self._send(500, json.dumps({"detail": str(exc)[:400]}).encode(), "application/json")
        if self.path != "/synthesize":
            return self._send(404, b"{}", "application/json")
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            text = str(data.get("text", "")).strip()[:4000]
            if not text:
                return self._send(400, b'{"detail":"Kein Text"}', "application/json")
            vname = str(data.get("voice") or DEFAULT_VOICE)
            if vname.startswith("omni-"):
                if not omni_ok():
                    return self._send(404, b'{"detail":"OmniVoice ist nicht installiert"}', "application/json")
                try:
                    return self._send(200, omni_wav(text, vname[5:], 1.0 / clamp(data.get("length_scale"), 0.6, 1.6, 1.0),
                                                    int(clamp(data.get("steps"), 0, 64, 0)), clamp(data.get("sentence_silence"), 0.0, 1.5, 0.25)), "audio/wav")
                except FileNotFoundError as exc:
                    return self._send(404, json.dumps({"detail": str(exc)}).encode(), "application/json")
            if vname.startswith("eigen-"):
                if not pocket_ok() or eigen_pfad(vname[6:]) is None:
                    return self._send(404, b'{"detail":"eigene Stimme nicht da"}', "application/json")
                return self._send(200, pocket_wav(text, vname, clamp(data.get("sentence_silence"), 0.0, 1.5, 0.25),
                                                     clamp(data.get("length_scale"), 0.7, 1.5, 1.0)), "audio/wav")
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
