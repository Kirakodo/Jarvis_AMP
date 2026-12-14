"""Brücke zu den ESP-/ThinkKira-Geräten: verbunden mit Jarvis?"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, device_info

SCAN_INTERVAL = timedelta(seconds=15)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    if hass.data.get(DOMAIN, {}).get(entry.entry_id):
        async_add_entities([JarvisBridgeSensor(hass, entry)])


class JarvisBridgeSensor(BinarySensorEntity):
    """An, wenn Home Assistant gerade Aufträge von Jarvis für ESP-Geräte abholt."""

    _attr_has_entity_name = True
    _attr_name = "Geräte-Brücke"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass, self.entry = hass, entry
        self._attr_unique_id = f"{entry.entry_id}-bruecke"
        self._attr_device_info = device_info(entry)

    @property
    def _bridge(self):
        return self.hass.data.get(DOMAIN, {}).get(self.entry.entry_id)

    @property
    def is_on(self) -> bool:
        return bool(self._bridge and self._bridge.online)

    @property
    def extra_state_attributes(self) -> dict:
        b = self._bridge
        return {"fehler": b.last_error if b else "", "offene_verbindungen": len(b._links) if b else 0}  # noqa: SLF001
