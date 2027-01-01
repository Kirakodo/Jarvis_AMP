"""Szenen für Alexa: „Jarvis Update“ und je Alexa-Befehl aus Jarvis (Lockdown, Silvester, eigene …) eine eigene.

Alexa sieht Szenen von Home Assistant und kann sie direkt („Alexa, aktiviere Lockdown“) oder in Routinen auslösen.
Was ein Befehl tut, steht nur in Jarvis. Die Liste wird regelmäßig abgeholt, neue Szenen werden für Alexa freigegeben.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.scene import Scene
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from .api import JarvisError
from .const import device_info

_LOGGER = logging.getLogger(__name__)
_TAKT = timedelta(seconds=30)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([JarvisUpdateScene(entry)])
    befehle = Befehle(hass, entry, async_add_entities)
    entry.async_create_background_task(hass, befehle.abgleichen(), "jarvis_alexa_befehle")
    entry.async_on_unload(async_track_time_interval(hass, befehle.abgleichen, _TAKT))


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


class JarvisBefehlScene(Scene):
    """Ein Alexa-Befehl aus Jarvis. Der Name steht ohne „Jarvis“ davor, so wie man ihn zu Alexa sagt."""

    _attr_has_entity_name = False

    def __init__(self, entry: ConfigEntry, befehl: dict, neu: bool) -> None:
        self._client = entry.runtime_data
        self._befehl, self._was, self._neu = str(befehl["id"]), str(befehl["was"]), neu
        self._attr_name = str(befehl["name"])
        self._attr_icon = "mdi:stop-circle-outline" if self._was == "beenden" else "mdi:shield-star"
        self._attr_unique_id = f"{entry.entry_id}-{schluessel(befehl)}"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._neu:  # nur beim ersten Mal: Wer eine Szene für Alexa wieder sperrt, behält das so
            async_expose_entity(self.hass, "cloud.alexa", self.entity_id, True)

    async def async_activate(self, **kwargs: Any) -> None:
        try:
            await self._client.post_json("/j/alexa", {"aktion": self._was, "id": self._befehl})
        except JarvisError as err:
            raise HomeAssistantError(f"„{self._attr_name}“ nicht ausgeführt: {err}") from err


def schluessel(befehl: dict) -> str:
    return f"befehl-{befehl['id']}-{befehl['was']}"


class Befehle:
    """Hält die Szenen in Home Assistant gleich mit den Befehlen in Jarvis."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
        self._hass, self._entry, self._add = hass, entry, add
        self._szenen: dict[str, JarvisBefehlScene] = {}
        self._gemeldet: dict | None = None
        self._laeuft = False

    async def abgleichen(self, _jetzt=None) -> None:
        if self._laeuft:
            return
        self._laeuft = True
        try:
            await self._abgleichen()
        except JarvisError as err:  # nicht erreichbar oder älterer Server: alles lassen, wie es ist
            _LOGGER.debug("Alexa-Befehle nicht geladen: %s", err)
        finally:
            self._laeuft = False

    async def _abgleichen(self) -> None:
        liste = (await self._entry.runtime_data.get_json("/j/alexa/szenen")).get("szenen")
        if not isinstance(liste, list):  # keine gültige Antwort ist kein „alles gelöscht“
            return
        soll = {schluessel(b): b for b in liste}
        reg = er.async_get(self._hass)
        vor = f"{self._entry.entry_id}-befehl-"
        for e in er.async_entries_for_config_entry(reg, self._entry.entry_id):
            if e.unique_id.startswith(vor) and e.unique_id[len(self._entry.entry_id) + 1:] not in soll:
                self._szenen.pop(e.unique_id[len(self._entry.entry_id) + 1:], None)
                reg.async_remove(e.entity_id)
        neu = []
        for k, b in soll.items():
            if (s := self._szenen.get(k)) is None:
                bekannt = reg.async_get_entity_id("scene", "jarvis", f"{self._entry.entry_id}-{k}")
                self._szenen[k] = JarvisBefehlScene(self._entry, b, bekannt is None)
                neu.append(self._szenen[k])
            elif s._attr_name != b["name"] and s.hass:
                s._attr_name = b["name"]
                s.async_write_ha_state()
        if neu:
            self._add(neu)
        stand = {k: s.entity_id for k, s in self._szenen.items() if s.hass and s.entity_id}
        if stand != self._gemeldet:
            await self._entry.runtime_data.post_json("/j/alexa", {"aktion": "ha_stand", "szenen": stand})
            self._gemeldet = stand
