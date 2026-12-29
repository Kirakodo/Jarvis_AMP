"""Einrichtung: Jarvis-Server (Adresse, Passwort, Fingerabdruck) und ESP-/ThinkKira-Geräte anschließen."""

from __future__ import annotations

from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import SelectOptionDict, SelectSelector, SelectSelectorConfig, SelectSelectorMode
from homeassistant.loader import async_get_custom_components

from .api import JarvisAuthError, JarvisCertError, JarvisClient, JarvisError, normalize_url, parse_fingerprint
from .bruecke import host_ok
from .const import (
    ART_GERAET, CONF_ADRESSE, CONF_ART, CONF_BRIDGE, CONF_FILTER, CONF_FINGERPRINT, CONF_NAME, CONF_PASSWORD, CONF_URL,
    CONF_VERBINDUNG, CONF_VERIFY_SSL, DOMAIN, MESH_SERVICE,
)

_MODELL = (("gat", "GAT"), ("sx", "SX"), ("m5", "M5"))


def _schema(d: dict, options: bool = False) -> vol.Schema:
    s = {
        vol.Required(CONF_URL, default=d.get(CONF_URL, "")): str,
        vol.Required(CONF_PASSWORD, default=d.get(CONF_PASSWORD, "")): str,
        vol.Optional(CONF_FINGERPRINT, default=d.get(CONF_FINGERPRINT, "")): str,
        vol.Optional(CONF_VERIFY_SSL, default=d.get(CONF_VERIFY_SSL, True)): bool,
    }
    if options:
        s[vol.Optional(CONF_BRIDGE, default=d.get(CONF_BRIDGE, True))] = bool
    return vol.Schema(s)


def _guess(name: str) -> dict:
    """ThinkKira-Modell am Namen erkennen (z. B. "ThinkKira GAT 1a2b")."""
    n = (name or "").lower()
    for k, w in _MODELL:
        if "thinkkira" in n and (any(t.startswith(w.lower()) for t in n.split()) or n.endswith(w.lower())):
            return {"typ": "thinkkira", "modell": k}
    return {"typ": "thinkkira"} if "thinkkira" in n else {"typ": "meshtastic"}


async def _wlan_geraet(hass, ip: str) -> dict:
    """Voller Name und Modell direkt vom ThinkKira-Gerät (M5, SX). In der Netzsuche steht nur die Kurzbezeichnung."""
    try:
        async with async_get_clientsession(hass).get(f"http://{ip}/json/report", timeout=aiohttp.ClientTimeout(total=8), allow_redirects=False) as r:
            d = (await r.json(content_type=None))["data"]["thinkkira"]
        return {"name": str(d.get("name") or "").strip()[:60], "modell": str(d.get("modell") or "").strip().lower()[:10], "kurz": str(d.get("kurz") or "").strip()[:10]}
    except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError, AttributeError):
        return {}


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
    """Jarvis hinzufuegen, oder ein ESP-/ThinkKira-Geraet ueber Home Assistant an Jarvis anschliessen."""

    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, Any] = {}

    def _has_server(self) -> bool:
        return any(e.data.get(CONF_ART) != ART_GERAET for e in self._async_current_entries(include_ignore=False))

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._has_server():
            return self.async_show_menu(step_id="user", menu_options=["geraet", "server"])
        return await self.async_step_server(user_input)

    async def async_step_server(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await _check(self.hass, user_input)
            if not errors:
                await self.async_set_unique_id(data[CONF_URL].lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Jarvis", data=data)
        return self.async_show_form(step_id="server", data_schema=_schema(user_input or {}), errors=errors)

    # ---------- ESP-/ThinkKira-Geraet anschliessen (von Hand) ----------
    async def async_step_geraet(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Auswahl: was Home Assistant per Bluetooth sieht, USB-Anschluesse am HA-Rechner, oder eine WLAN-Adresse."""
        if not self._has_server():
            return self.async_abort(reason="jarvis_fehlt")
        errors: dict[str, str] = {}
        opts: list[SelectOptionDict] = []
        try:
            from homeassistant.components import bluetooth  # noqa: PLC0415
            for i in bluetooth.async_discovered_service_info(self.hass, connectable=True):
                if MESH_SERVICE in [u.lower() for u in i.service_uuids or []]:
                    opts.append(SelectOptionDict(value=f"ble|{i.address}|{i.name or ''}", label=f"Bluetooth: {i.name or i.address} ({i.address})"))
        except Exception:  # noqa: BLE001
            pass
        try:
            from serial.tools import list_ports  # noqa: PLC0415
            ports = await self.hass.async_add_executor_job(list_ports.comports)
            for p in ports:
                if p.vid:
                    opts.append(SelectOptionDict(value=f"usb|{p.device}|{p.description or ''}", label=f"USB: {p.description or p.device} ({p.device})"))
        except Exception:  # noqa: BLE001
            pass
        opts.append(SelectOptionDict(value="wlan||", label="WLAN: Adresse unten eintragen"))
        if user_input is not None:
            v, adr, nm = (str(user_input.get("auswahl") or "wlan||").split("|", 2) + ["", ""])[:3]
            if v == "wlan":
                adr = str(user_input.get(CONF_ADRESSE) or "").strip().removeprefix("http://").rstrip("/")
                if not host_ok(adr):
                    errors[CONF_ADRESSE] = "bad_address"
            name = str(user_input.get(CONF_NAME) or "").strip() or nm or adr
            if not errors:
                await self.async_set_unique_id(f"{v}-{adr.lower()}")
                self._abort_if_unique_id_configured()
                return self._make(v, adr, name)
        return self.async_show_form(step_id="geraet", errors=errors, data_schema=vol.Schema({
            vol.Required("auswahl", default=opts[0]["value"]): SelectSelector(SelectSelectorConfig(options=opts, mode=SelectSelectorMode.LIST)),
            vol.Optional(CONF_ADRESSE, default=""): str,
            vol.Optional(CONF_NAME, default=""): str,
        }))

    def _make(self, v: str, adr: str, name: str, modell: str = "") -> ConfigFlowResult:
        art = {"typ": "thinkkira", "modell": modell} if modell in [m for m, _ in _MODELL] else _guess(name)
        return self.async_create_entry(title=name or adr, data={CONF_ART: ART_GERAET, CONF_VERBINDUNG: v, CONF_ADRESSE: adr,
                                                                CONF_NAME: name, **art})

    # ---------- von Home Assistant selbst gefunden ----------
    async def async_step_bluetooth(self, discovery_info) -> ConfigFlowResult:
        """Meshtastic/ThinkKira per Bluetooth (direkt oder ueber ESPHome-Bluetooth-Proxy)."""
        if not self._has_server():
            return self.async_abort(reason="jarvis_fehlt")
        await self.async_set_unique_id(f"ble-{discovery_info.address.lower()}")
        self._abort_if_unique_id_configured()
        for b in self.hass.data.get(DOMAIN, {}).values():
            if (tk := getattr(b, "thinkkira", None)) and discovery_info.address.upper() in tk.ble_adressen():
                return self.async_abort(reason="usb_bruecke")  # dasselbe GAT steckt schon am USB
        name = discovery_info.name or ""
        if not name or name.upper().replace("-", ":") == discovery_info.address.upper():
            name = "Meshtastic-Gerät"
        self._found = {"v": "ble", "adr": discovery_info.address, "name": name}
        self.context["title_placeholders"] = {"name": f"{name} · Bluetooth · {discovery_info.address}"}
        return await self.async_step_bestaetigen()

    async def async_step_usb(self, discovery_info) -> ConfigFlowResult:
        """GAT am USB: nichts einzurichten, die ThinkKira-Brücke (thinkkira.py) findet es selbst."""
        return self.async_abort(reason="usb_bruecke")

    async def async_step_zeroconf(self, discovery_info) -> ConfigFlowResult:
        """Meshtastic/ThinkKira im WLAN (_meshtastic._tcp)."""
        if not self._has_server():
            return self.async_abort(reason="jarvis_fehlt")
        ip = str(getattr(discovery_info, "host", "") or "")
        if not host_ok(ip):
            return self.async_abort(reason="not_supported")
        t = discovery_info.properties or {}
        if t.get("thinkkira") and "thinkkira" in await async_get_custom_components(self.hass):
            return self.async_abort(reason="usb_bruecke")  # die eigene ThinkKira-Integration bietet es an
        host = discovery_info.hostname.removesuffix(".local.")
        kurz, modell = str(t.get("shortname") or "").strip(), str(t.get("tk_model") or "").strip()
        genau = await _wlan_geraet(self.hass, ip) if t.get("thinkkira") else {}
        kurz, modell = genau.get("kurz") or kurz, genau.get("modell") or modell
        name = genau.get("name") or " ".join(x for x in ((f"ThinkKira {modell.upper()}" if modell else "ThinkKira") if t.get("thinkkira") else "", kurz) if x) or host or ip
        if any(e.data.get(CONF_ADRESSE) == ip for e in self._async_current_entries()):
            return self.async_abort(reason="already_configured")
        if not host.lower().startswith("meshtastic"):
            await self.async_set_unique_id(f"wlan-{discovery_info.hostname.lower()}")
            self._abort_if_unique_id_configured(updates={CONF_ADRESSE: ip})
        return await self._wlan_anbieten(ip, name, modell)

    async def async_step_integration_discovery(self, discovery_info: dict[str, Any]) -> ConfigFlowResult:
        """ThinkKira im WLAN, das Jarvis schon kennt: In der Netzsuche verdecken sich Geräte mit gleichem Namen gegenseitig."""
        ip = str(discovery_info.get("adresse") or "")
        if not self._has_server() or not host_ok(ip):
            return self.async_abort(reason="not_supported")
        if "thinkkira" in await async_get_custom_components(self.hass):
            return self.async_abort(reason="usb_bruecke")
        if any(e.data.get(CONF_ADRESSE) == ip for e in self._async_current_entries()):
            return self.async_abort(reason="already_configured")
        genau = await _wlan_geraet(self.hass, ip)
        if not genau:
            return self.async_abort(reason="not_supported")
        return await self._wlan_anbieten(ip, genau["name"] or str(discovery_info.get("name") or "ThinkKira"), genau["modell"])

    async def _wlan_anbieten(self, ip: str, name: str, modell: str) -> ConfigFlowResult:
        # Neue Adresse vom Router: schon hinzugefügtes Gerät umziehen, wenn es unter der alten nicht mehr antwortet
        for e in self._async_current_entries():
            alt = e.data.get(CONF_ADRESSE)
            if modell and e.data.get(CONF_VERBINDUNG) == "wlan" and e.data.get(CONF_NAME) == name and e.data.get("modell") == modell \
                    and (await _wlan_geraet(self.hass, alt)).get("name") != name:
                self.hass.config_entries.async_update_entry(e, data={**e.data, CONF_ADRESSE: ip}, unique_id=f"wlan-{ip}")
                self.hass.config_entries.async_schedule_reload(e.entry_id)
                return self.async_abort(reason="already_configured")
        # Die Geräte heißen im WLAN alle „Meshtastic“, mal mit, mal ohne Nummer dahinter: nur die Adresse unterscheidet sie sicher
        await self.async_set_unique_id(f"wlan-{ip}")
        self._abort_if_unique_id_configured()
        self._found = {"v": "wlan", "adr": ip, "name": name, "modell": modell}
        self.context["title_placeholders"] = {"name": f"{name} · WLAN · {ip}"}
        return await self.async_step_bestaetigen()

    async def async_step_bestaetigen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        f = self._found
        if user_input is not None:
            return self._make(f["v"], f["adr"], str(user_input.get(CONF_NAME) or "").strip() or f["name"], f.get("modell") or "")
        return self.async_show_form(step_id="bestaetigen", description_placeholders={"name": f["name"], "adresse": f["adr"]},
                                    data_schema=vol.Schema({vol.Optional(CONF_NAME, default=f["name"]): str}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return JarvisOptionsFlow()

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry: ConfigEntry) -> bool:
        return config_entry.data.get(CONF_ART) != ART_GERAET


class JarvisOptionsFlow(OptionsFlow):
    """Adresse, Passwort oder Fingerabdruck aendern, ThinkKira-Programme koppeln."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=[*(["thinkkira"] if self._thinkkira() else []), "filterlisten", "verbindung"])

    async def async_step_filterlisten(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Eigene Filterlisten für AdGuard Home ein- oder ausschalten."""
        if user_input is not None:
            return self.async_create_entry(title="", data={**self.config_entry.options, **user_input})
        return self.async_show_form(step_id="filterlisten", data_schema=vol.Schema(
            {vol.Required(CONF_FILTER, default=self.config_entry.options.get(CONF_FILTER, False)): bool}))

    def _thinkkira(self):
        return getattr(self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id), "thinkkira", None)

    async def async_step_thinkkira(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Code für das ThinkKira-Programm oder die App zeigen, gekoppelte Programme entfernen."""
        tk = self._thinkkira()
        if not tk:
            return self.async_abort(reason="bruecke_aus")
        if user_input is not None:
            if user_input.get("entfernen"):
                await tk.loesen(user_input["entfernen"])
            return self.async_abort(reason="fertig")
        code = tk.code() or tk.neuer_code()
        kunden = [SelectOptionDict(value=k["id"], label=k["name"]) for k in tk.kunden()]
        schema = {vol.Optional("entfernen", default=[]): SelectSelector(SelectSelectorConfig(options=kunden, multiple=True,
                                                                                             mode=SelectSelectorMode.LIST))} if kunden else {}
        geraete = ", ".join(f"{g['name']} ({g['version'] or 'Update-Modus'})" for g in (tk.liste() if hasattr(tk, "liste") else [g for g in tk.geraete() if g.get("weg") == "usb" or g.get("port")])) or "-"
        return self.async_show_form(step_id="thinkkira", data_schema=vol.Schema(schema),
                                    description_placeholders={"code": f"{code[:3]} {code[3:]}", "geraete": geraete})

    async def async_step_verbindung(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await _check(self.hass, user_input)
            if not errors:
                return self.async_create_entry(title="", data={**self.config_entry.options, **data})
        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(step_id="verbindung", data_schema=_schema(user_input or current, options=True), errors=errors)
