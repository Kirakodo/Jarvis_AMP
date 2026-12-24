"""Angeschlossenes ESP-/ThinkKira-Gerät: Zustand, wie Jarvis ihn kennt."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import JarvisError
from .const import CONF_ADRESSE, CONF_JARVIS_ID, CONF_VERBINDUNG, DOMAIN, geraet_device_info

SCAN_INTERVAL = timedelta(seconds=60)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([JarvisGeraetSensor(entry)], update_before_add=True)


class JarvisGeraetSensor(SensorEntity):
    """online | offline | unbekannt, dazu Firmware, Modell und Verbindung als Merkmale."""

    _attr_has_entity_name = True
    _attr_name = "Status"
    _attr_translation_key = "geraet_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["online", "offline", "unbekannt", "nicht_in_jarvis"]

    def __init__(self, entry: ConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}-status"
        self._attr_device_info = geraet_device_info(entry)
        self._attr_native_value = "unbekannt"
        self._attr_icon = "mdi:access-point"

    async def async_update(self) -> None:
        jid = self.entry.data.get(CONF_JARVIS_ID)
        try:
            d = await self.entry.runtime_data.get_json("/j/esp")
        except JarvisError:
            self._attr_available = False
            return
        self._attr_available = True
        x = next((g for g in d.get("geraete") or [] if g.get("id") == jid), None)
        if not x:
            self._attr_native_value = "nicht_in_jarvis"
            self._attr_extra_state_attributes = {}
            return
        self._attr_native_value = "online" if x.get("online") else "offline" if x.get("online") is False else "unbekannt"
        self._attr_extra_state_attributes = {k: x.get(k) for k in ("typ_name", "version", "neueste", "update", "verbindung", "adresse", "ble", "port", "hw")
                                             if x.get(k) not in (None, "")}
        self._attr_extra_state_attributes["jarvis_id"] = jid
        # Am USB von Home Assistant weiß die eigene Brücke es sofort und genauer als Jarvis
        d = self.entry.data
        for b in self.hass.data.get(DOMAIN, {}).values() if d.get(CONF_VERBINDUNG) == "usb" and self.hass else ():
            tk = getattr(b, "thinkkira", None)
            if tk and (g := tk.am_anschluss(d[CONF_ADRESSE])):
                self._attr_native_value = "online"
                self._attr_extra_state_attributes["version"] = g["version"] or "Update-Modus"
