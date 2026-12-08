"""Einrichtung: Adresse, Passwort und Fingerabdruck aus der AMP-Konsole."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import JarvisAuthError, JarvisCertError, JarvisClient, JarvisError, normalize_url, parse_fingerprint
from .const import CONF_FINGERPRINT, CONF_PASSWORD, CONF_URL, CONF_VERIFY_SSL, DOMAIN


def _schema(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_URL, default=d.get(CONF_URL, "")): str,
        vol.Required(CONF_PASSWORD, default=d.get(CONF_PASSWORD, "")): str,
        vol.Optional(CONF_FINGERPRINT, default=d.get(CONF_FINGERPRINT, "")): str,
        vol.Optional(CONF_VERIFY_SSL, default=d.get(CONF_VERIFY_SSL, True)): bool,
    })


async def _check(hass, data: dict) -> tuple[dict, dict]:
    errors: dict[str, str] = {}
    data = {**data, CONF_URL: normalize_url(data[CONF_URL]), CONF_FINGERPRINT: (data.get(CONF_FINGERPRINT) or "").strip()}
    try:
        parse_fingerprint(data[CONF_FINGERPRINT])
    except ValueError:
        return data, {CONF_FINGERPRINT: "bad_fingerprint"}
    client = JarvisClient(async_get_clientsession(hass), data[CONF_URL], data[CONF_PASSWORD],
                          data[CONF_FINGERPRINT], data.get(CONF_VERIFY_SSL, True))
    try:
        await client.info()
    except JarvisAuthError:
        errors["base"] = "invalid_auth"
    except JarvisCertError:
        errors["base"] = "cert"
    except JarvisError:
        errors["base"] = "cannot_connect"
    return data, errors


class JarvisConfigFlow(ConfigFlow, domain=DOMAIN):
    """Jarvis hinzufuegen."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await _check(self.hass, user_input)
            if not errors:
                await self.async_set_unique_id(data[CONF_URL].lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Jarvis", data=data)
        return self.async_show_form(step_id="user", data_schema=_schema(user_input or {}), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return JarvisOptionsFlow()


class JarvisOptionsFlow(OptionsFlow):
    """Adresse, Passwort oder Fingerabdruck aendern."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await _check(self.hass, user_input)
            if not errors:
                return self.async_create_entry(title="", data=data)
        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(step_id="init", data_schema=_schema(user_input or current), errors=errors)
