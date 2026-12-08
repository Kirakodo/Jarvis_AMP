"""Jarvis als Sprachassistent (Assist) in Home Assistant."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import JarvisClient
from .const import CONF_FINGERPRINT, CONF_PASSWORD, CONF_URL, CONF_VERIFY_SSL

PLATFORMS = [Platform.CONVERSATION, Platform.STT, Platform.TTS]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    d = {**entry.data, **entry.options}
    entry.runtime_data = JarvisClient(
        async_get_clientsession(hass), d[CONF_URL], d.get(CONF_PASSWORD, ""),
        d.get(CONF_FINGERPRINT, ""), d.get(CONF_VERIFY_SSL, True),
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
