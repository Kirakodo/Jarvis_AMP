"""Szene „Jarvis Update“: startet in Jarvis das Komplett-Update. Alexa sieht Szenen und kann sie in Routinen auslösen."""

from __future__ import annotations

from typing import Any

from homeassistant.components.scene import Scene
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import JarvisError
from .const import device_info


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([JarvisUpdateScene(entry)])


class JarvisUpdateScene(Scene):
    """Server, Bausteine, alle Geräte und Home Assistant aktualisieren. Den Ablauf führt der Jarvis-Server."""

    _attr_has_entity_name = True
    _attr_name = "Update"
    _attr_icon = "mdi:update"

    def __init__(self, entry: ConfigEntry) -> None:
        self._client = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}-komplett-update"
        self._attr_device_info = device_info(entry)

    async def async_activate(self, **kwargs: Any) -> None:
        try:
            await self._client.post_json("/j/komplett-update", {"aktion": "start", "von": "Home Assistant"})
        except JarvisError as err:
            if str(err).startswith("HTTP 404"):
                raise HomeAssistantError("Jarvis auf dem Server ist zu alt dafür, bitte einmal aktualisieren") from err
            raise HomeAssistantError(f"Jarvis-Update nicht gestartet: {err}") from err
