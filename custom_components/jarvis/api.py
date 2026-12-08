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

    async def _req(self, method: str, json: dict | None = None) -> dict:
        try:
            async with self._session.request(
                method, self._url + "/j/ha/assist", json=json, auth=self._auth, ssl=self._ssl,
                headers={"X-Jarvis-Device": "homeassistant"},
                timeout=aiohttp.ClientTimeout(total=TIMEOUT),
            ) as r:
                if r.status in (401, 403):
                    raise JarvisAuthError(await r.text())
                if r.status == 429:
                    raise JarvisAuthError("Zu viele Fehlversuche, bitte spaeter erneut")
                if r.status != 200:
                    raise JarvisError(f"HTTP {r.status}: {(await r.text())[:200]}")
                return await r.json(content_type=None)
        except JarvisError:
            raise
        except (aiohttp.ServerFingerprintMismatch, aiohttp.ClientConnectorCertificateError, aiohttp.ClientSSLError) as err:
            raise JarvisCertError(str(err) or type(err).__name__) from err
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise JarvisError(str(err) or type(err).__name__) from err

    async def info(self) -> dict:
        d = await self._req("GET")
        if not d.get("ok"):
            raise JarvisError("Keine Jarvis-Antwort (Adresse pruefen)")
        return d

    async def ask(self, text: str, conversation_id: str | None, language: str) -> dict:
        return await self._req("POST", {"text": text, "conversation_id": conversation_id or "", "language": language})
