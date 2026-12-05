"""Uebernimmt die AMP-Einstellungen beim Start: Systemprompt, Sprache, Stimme.

Laeuft mit der OpenJarvis-Python (tomlkit ist dort vorhanden). Liest nur Umgebungsvariablen.
"""
from __future__ import annotations

import os
import sys
import urllib.request
from pathlib import Path

import tomlkit

R = Path(sys.argv[1])


def env(name: str, default: str = "") -> str:
    v = os.environ.get(name, "").strip()
    return default if not v or v.startswith("{{") else v


# 1) Persoenlichkeit -> ~/.openjarvis/config.toml
cfg_path = R / "data" / ".openjarvis" / "config.toml"
cfg_path.parent.mkdir(parents=True, exist_ok=True)
doc = tomlkit.parse(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else tomlkit.document()

lang = env("JARVIS_LANGUAGE", "de")
custom = env("JARVIS_SYSTEM_PROMPT")
if custom:
    prompt = custom
else:
    name = env("JARVIS_NAME", "J.A.R.V.I.S.")
    title = env("JARVIS_USER_TITLE", "Sir")
    style = env("JARVIS_PERSONALITY", "ruhig, höflich, leicht trocken, wie ein britischer Butler")
    if lang == "en":
        prompt = (f"You are {name}, the user's personal AI assistant. You run on the user's own server. "
                  f"You are not Claude, ChatGPT or Gemini. Always answer in English. Your tone: {style}. "
                  f"Address the user as {title}. Keep answers short, usually one to three sentences, "
                  f"because they are often read aloud. Confirm instructions briefly and carry them out.")
    else:
        prompt = (f"Du bist {name}, der persönliche KI-Assistent des Nutzers. Du läufst auf seinem eigenen Server. "
                  f"Du bist kein Cloud-Dienst und nicht Claude, ChatGPT oder Gemini. Sprich immer Deutsch. Dein Ton: {style}. "
                  f"Sprich den Nutzer mit {title} an. Antworte knapp und präzise, meist in ein bis drei "
                  f"Sätzen, weil deine Antworten oft vorgelesen werden. Bei Anweisungen bestätigst du kurz und erledigst sie.")

# Ohne "Nachdenken" antworten kleine Modelle auf der CPU deutlich schneller (Qwen-Schalter /no_think)
if env("JARVIS_THINK", "0") != "1" and "/no_think" not in prompt:
    prompt += " /no_think"
doc.setdefault("agent", tomlkit.table())["default_system_prompt"] = prompt
doc.setdefault("speech", tomlkit.table())["language"] = lang
doc.setdefault("analytics", tomlkit.table())
doc["analytics"]["enabled"] = False
doc["analytics"]["choice_recorded"] = True
cfg_path.write_text(tomlkit.dumps(doc), encoding="utf-8")
print(f"Persoenlichkeit uebernommen ({lang}).")

# 2) Stimme laden, falls noch nicht vorhanden
voice = env("JARVIS_VOICE", "de_DE-thorsten-high")
vdir = R / "tts" / "voices"
if not (vdir / f"{voice}.onnx").exists():
    try:
        loc, speaker, quality = voice.split("-", 2)
        base = (f"https://huggingface.co/rhasspy/piper-voices/resolve/main/"
                f"{loc.split('_')[0]}/{loc}/{speaker}/{quality}/{voice}")
        vdir.mkdir(parents=True, exist_ok=True)
        for suffix in (".onnx.json", ".onnx"):
            tmp = vdir / f"{voice}{suffix}.part"
            urllib.request.urlretrieve(base + suffix, tmp)
            tmp.replace(vdir / f"{voice}{suffix}")
        print(f"Stimme {voice} geladen.")
    except Exception as exc:  # noqa: BLE001
        print(f"WARNUNG: Stimme {voice} nicht ladbar ({exc}), nutze Thorsten.")
