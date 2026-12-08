"""Text-zu-Sprache: die Stimme von Jarvis (Piper auf dem Server)."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components import tts
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import JarvisClient, JarvisError
from .const import device_info

_LOGGER = logging.getLogger(__name__)
DEFAULT_VOICE = "de_DE-thorsten-high"
LANGS = ["de", "de-DE", "de-AT", "de-CH"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    ent = JarvisTts(entry)
    try:
        ent.set_voices(await entry.runtime_data.voices())
    except JarvisError as err:
        _LOGGER.warning("Jarvis-Stimmen nicht abrufbar, nutze Standardstimme: %s", err)
    async_add_entities([ent])


class JarvisTts(tts.TextToSpeechEntity):
    """Jarvis spricht."""

    _attr_has_entity_name = True
    _attr_name = "Stimme"
    _attr_supported_languages = LANGS
    _attr_default_language = "de-DE"
    _attr_supported_options = [tts.ATTR_VOICE]

    def __init__(self, entry: ConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}-tts"
        self._attr_device_info = device_info(entry)
        self._voices: list[tts.Voice] = [tts.Voice(DEFAULT_VOICE, "Thorsten")]

    def set_voices(self, catalog: list[dict]) -> None:
        out: list[tts.Voice] = []
        for v in catalog:
            if not str(v.get("id", "")).startswith("de_"):
                continue
            out.append(tts.Voice(v["id"], v.get("name") or v["id"]))
            for sp, label in (v.get("speakers") or {}).items():
                out.append(tts.Voice(f"{v['id']}#{sp}", f"{v.get('name') or v['id']} – {label}"))
        if out:
            self._voices = out

    @property
    def default_options(self) -> dict[str, Any]:
        ids = [v.voice_id for v in self._voices]
        return {tts.ATTR_VOICE: DEFAULT_VOICE if DEFAULT_VOICE in ids else ids[0]}

    @callback
    def async_get_supported_voices(self, language: str) -> list[tts.Voice] | None:
        return self._voices

    async def async_get_tts_audio(self, message: str, language: str, options: dict[str, Any]) -> tts.TtsAudioType:
        voice, _, speaker = str(options.get(tts.ATTR_VOICE) or "").partition("#")
        client: JarvisClient = self.entry.runtime_data
        try:
            return "wav", await client.speak(message, voice, speaker)
        except JarvisError as err:
            _LOGGER.warning("Jarvis-Stimme fehlgeschlagen: %s", err)
            return None, None
