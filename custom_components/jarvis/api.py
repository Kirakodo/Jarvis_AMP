"""Verbindung zum Jarvis-Server (HUD auf dem AMP-Server)."""

from __future__ import annotations

import re
from typing import Any

import aiohttp

from .const import TIMEOUT


class JarvisError(Exception):
    """Jarvis nicht erreichbar oder Fehler."""


class JarvisAuthError(JarvisError):
    """Passwort falsch."""


class JarvisCertError(JarvisError):
    """Zertifikat passt nicht (Fingerabdruck) oder kann nicht geprueft werden."""


def normalize_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url and not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url


def parse_fingerprint(fp: str) -> bytes | None:
    """SHA-256-Fingerabdruck aus der AMP-Konsole (mit oder ohne Doppelpunkte) -> 32 Bytes."""
    hexs = re.sub(r"[^0-9a-fA-F]", "", (fp or "").split("=", 1)[-1])
    if not hexs:
        return None
    if len(hexs) != 64:
        raise ValueError("fingerprint")
    return bytes.fromhex(hexs)


class JarvisClient:
    """Spricht mit /j/ha/assist."""

    def __init__(self, session: aiohttp.ClientSession, url: str, password: str,
                 fingerprint: str = "", verify_ssl: bool = True) -> None:
        self._session = session
        self._url = normalize_url(url)
        self._auth = aiohttp.BasicAuth("jarvis", password or "")
        fp = parse_fingerprint(fingerprint)
        if fp:
            self._ssl: Any = aiohttp.Fingerprint(fp)  # eigenes Zertifikat: genau dieses annehmen
        else:
            self._ssl = None if verify_ssl else False

    async def _req(self, method: str, json: dict | None = None, path: str = "/j/ha/assist", data=None,
                   raw: bool = False, params: dict | None = None, device: str = "homeassistant", timeout: float = TIMEOUT):
        try:
            async with self._session.request(
                method, self._url + path, json=json, data=data, auth=self._auth, ssl=self._ssl, params=params,
                headers={"X-Jarvis-Device": device},
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as r:
                if r.status in (401, 403):
                    raise JarvisAuthError(await r.text())
                if r.status == 429:
                    raise JarvisAuthError("Zu viele Fehlversuche, bitte spaeter erneut")
                if r.status != 200:
                    raise JarvisError(f"HTTP {r.status}: {(await r.text())[:200]}")
                if raw:
                    return await r.read()
                return await r.json(content_type=None)
        except JarvisError:
            raise
        except (aiohttp.ServerFingerprintMismatch, aiohttp.ClientConnectorCertificateError, aiohttp.ClientSSLError) as err:
            raise JarvisCertError(str(err) or type(err).__name__) from err
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise JarvisError(str(err) or type(err).__name__) from err

    async def post_stream(self, path: str, data, device: str = "homeassistant") -> int:
        """Daten Stück für Stück hochladen (async-Generator, chunked), ohne Gesamt-Zeitlimit."""
        async with self._session.post(self._url + path, data=data, auth=self._auth, ssl=self._ssl,
                                      headers={"X-Jarvis-Device": device, "Content-Type": "application/octet-stream"},
                                      timeout=aiohttp.ClientTimeout(total=None, sock_connect=15)) as r:
            return r.status

    async def info(self) -> dict:
        d = await self._req("GET")
        if not d.get("ok"):
            raise JarvisError("Keine Jarvis-Antwort (Adresse pruefen)")
        return d

    async def ask(self, text: str, conversation_id: str | None, language: str) -> dict:
        return await self._req("POST", {"text": text, "conversation_id": conversation_id or "", "language": language})

    async def transcribe(self, wav: bytes, language: str = "de") -> str:
        """Sprache -> Text mit der Spracherkennung von Jarvis (faster-whisper auf dem Server)."""
        form = aiohttp.FormData()
        form.add_field("file", wav, filename="ha.wav", content_type="audio/wav")
        form.add_field("language", (language or "de").split("-")[0])
        form.add_field("hotword", "Jarvis")
        d = await self._req("POST", path="/stt", data=form)
        return str(d.get("text") or "").strip()

    async def voices(self) -> list[dict]:
        """Installierte Jarvis-Stimmen (Piper) mit Namen."""
        d = await self._req("GET", path="/voice/catalog")
        return [v for v in d.get("voices") or [] if v.get("installed")]

    async def speak(self, text: str, voice: str = "", speaker: str = "") -> bytes:
        """Text -> WAV mit der Stimme von Jarvis."""
        body: dict = {"text": text}
        if voice:
            body["voice"] = voice
        if speaker:
            body["speaker"] = speaker
        return await self._req("POST", body, path="/tts/synthesize", raw=True)

    async def get_json(self, path: str, params: dict | None = None, device: str = "homeassistant", timeout: float = 25) -> dict:
        """Beliebige Jarvis-Schnittstelle lesen (z. B. /j/poll für die Geräte-Brücke, /j/esp)."""
        return await self._req("GET", path=path, params={k: str(v) for k, v in (params or {}).items()}, device=device, timeout=timeout)

    async def post_json(self, path: str, body: dict, device: str = "homeassistant", timeout: float = 60) -> dict:
        return await self._req("POST", body, path=path, device=device, timeout=timeout)
