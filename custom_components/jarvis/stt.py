"""Sprache-zu-Text: die Spracherkennung von Jarvis (faster-whisper auf dem Server)."""

from __future__ import annotations

import io
import logging
import wave
from collections.abc import AsyncIterable

from homeassistant.components import stt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import JarvisClient, JarvisError
from .const import device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([JarvisStt(entry)])


class JarvisStt(stt.SpeechToTextEntity):
    """Jarvis hört zu."""

    _attr_has_entity_name = True
    _attr_name = "Spracherkennung"

    def __init__(self, entry: ConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}-stt"
        self._attr_device_info = device_info(entry)

    @property
    def supported_languages(self) -> list[str]:
        return ["de", "de-DE", "de-AT", "de-CH"]

    @property
    def supported_formats(self) -> list[stt.AudioFormats]:
        return [stt.AudioFormats.WAV]

    @property
    def supported_codecs(self) -> list[stt.AudioCodecs]:
        return [stt.AudioCodecs.PCM]

    @property
    def supported_bit_rates(self) -> list[stt.AudioBitRates]:
        return [stt.AudioBitRates.BITRATE_16]

    @property
    def supported_sample_rates(self) -> list[stt.AudioSampleRates]:
        return [stt.AudioSampleRates.SAMPLERATE_16000]

    @property
    def supported_channels(self) -> list[stt.AudioChannels]:
        return [stt.AudioChannels.CHANNEL_MONO]

    async def async_process_audio_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        pcm = bytearray()
        async for chunk in stream:
            pcm += chunk
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(bytes(pcm))
        client: JarvisClient = self.entry.runtime_data
        try:
            text = await client.transcribe(buf.getvalue(), metadata.language)
        except JarvisError as err:
            _LOGGER.warning("Jarvis-Spracherkennung fehlgeschlagen: %s", err)
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)
        if not text:
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)
        return stt.SpeechResult(text, stt.SpeechResultState.SUCCESS)
