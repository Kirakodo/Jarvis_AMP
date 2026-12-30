"""Jarvis in Home Assistant: Sprachassistent (Assist) und Brücke zu ESP- und ThinkKira-Geräten."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import SOURCE_INTEGRATION_DISCOVERY, ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started

from .api import JarvisClient, JarvisError
from .bruecke import JarvisBridge
from .const import (
    ART_GERAET, CONF_ADRESSE, CONF_ART, CONF_BRIDGE, CONF_FILTER, CONF_FINGERPRINT, CONF_JARVIS_ID, CONF_NAME, CONF_PASSWORD,
    CONF_URL, CONF_VERBINDUNG, CONF_VERIFY_SSL, DOMAIN, bridge_id,
)
from .filterlisten import Filterlisten
from .thinkkira import ThinkKiraBruecke

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CONVERSATION, Platform.STT, Platform.TTS, Platform.BINARY_SENSOR, Platform.SCENE]
GERAET_PLATFORMS = [Platform.SENSOR]
TK_DATEN = "thinkkira_bruecke"  # Übergabe der ThinkKira-Integration: hass.data und Dispatcher-Signal


def jarvis_entry(hass: HomeAssistant) -> ConfigEntry | None:
    """Der (erste geladene) Jarvis-Server-Eintrag."""
    ents = [e for e in hass.config_entries.async_entries(DOMAIN) if e.data.get(CONF_ART) != ART_GERAET]
    return next((e for e in ents if e.state is ConfigEntryState.LOADED), None) or (ents[0] if ents else None)


def geraet_payload(entry: ConfigEntry, jid: str = "") -> dict:
    d = entry.data
    v = d.get(CONF_VERBINDUNG, "wlan")
    g = {"name": entry.title or d.get(CONF_NAME, ""), "verbindung": v, "bruecke": "ha", "quelle": "Home Assistant",
         "typ": d.get("typ") or "meshtastic"}
    if d.get("modell"):
        g["modell"] = d["modell"]
    if v == "ble":
        g["ble"] = d[CONF_ADRESSE]
        g["mac"] = d[CONF_ADRESSE]
    elif v == "usb":
        g["port"] = "ha:" + d[CONF_ADRESSE]
    else:
        g["adresse"] = d[CONF_ADRESSE]
    if jid:
        g["id"] = jid
    return g


def _thinkkira_einrichten(hass: HomeAssistant, entry: ConfigEntry, bridge: JarvisBridge) -> None:
    """ThinkKira-Geräte: Ist die ThinkKira-Integration da, holt Jarvis sie von dort, sonst macht es die eigene Brücke."""
    def neu() -> ThinkKiraBruecke:
        tk = ThinkKiraBruecke(hass, bridge)
        tk.erkannt = lambda _g: _gat_erkannt(hass, tk)
        return tk

    @callback
    def geaendert() -> None:
        if hass.data.get(TK_DATEN) is not None:
            if bridge.thinkkira_fremd:
                _gat_erkannt(hass, bridge.thinkkira)
        elif bridge.thinkkira_fremd:
            entry.async_create_background_task(hass, bridge.thinkkira_uebernehmen(), "jarvis_thinkkira_zurueck")

    bridge.thinkkira_neu = neu
    b = hass.data.get(TK_DATEN)
    if getattr(b, "schnittstelle", 0) == 1:
        bridge.thinkkira = b
        _gat_erkannt(hass, b)
    else:
        bridge.thinkkira = neu()
        bridge.thinkkira.start()
    entry.async_on_unload(async_dispatcher_connect(hass, TK_DATEN, geaendert))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.data.get(CONF_ART) == ART_GERAET:
        return await _setup_geraet(hass, entry)
    d = {**entry.data, **entry.options}
    client = JarvisClient(
        async_get_clientsession(hass), d[CONF_URL], d.get(CONF_PASSWORD, ""),
        d.get(CONF_FINGERPRINT, ""), d.get(CONF_VERIFY_SSL, True),
    )
    entry.runtime_data = client
    bridge = None
    if d.get(CONF_BRIDGE, True):
        bridge = JarvisBridge(hass, client, bridge_id(entry))
        bridge.start()
        _thinkkira_einrichten(hass, entry, bridge)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = bridge
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    # Geräte, die vor dem Server-Eintrag geladen werden sollten, jetzt nachziehen
    for e in hass.config_entries.async_entries(DOMAIN):
        if e.data.get(CONF_ART) == ART_GERAET and e.state is ConfigEntryState.SETUP_RETRY:
            hass.config_entries.async_schedule_reload(e.entry_id)
    async def bekannte(_jetzt=None) -> None:
        await _bekannte_anbieten(hass, client)

    entry.async_create_background_task(hass, bekannte(), "jarvis_bekannte_geraete")
    entry.async_on_unload(async_track_time_interval(hass, bekannte, timedelta(minutes=10)))
    await _filterlisten_einrichten(hass, entry, d.get(CONF_FILTER, False))
    return True


async def _filterlisten_einrichten(hass: HomeAssistant, entry: ConfigEntry, an: bool) -> None:
    listen = Filterlisten(hass)
    if not an:
        entry.async_create_background_task(hass, listen.abmelden(), "jarvis_filterlisten_aus")
        return
    try:
        await listen.start()
    except HomeAssistantError as err:
        _LOGGER.error("%s", err)
        return
    entry.async_on_unload(listen.stop)

    async def los(_hass: HomeAssistant) -> None:  # erst nach dem Start: vorher fehlen die Dienste von AdGuard Home
        entry.async_create_background_task(hass, listen.pflegen(), "jarvis_filterlisten")

    entry.async_on_unload(async_at_started(hass, los))


async def _bekannte_anbieten(hass: HomeAssistant, client: JarvisClient) -> None:
    """ThinkKira-Geräte im WLAN, die Jarvis kennt, unter „Entdeckt“ anbieten (ergänzt die Netzsuche von Home Assistant)."""
    try:
        liste = (await client.get_json("/j/esp")).get("geraete") or []
    except JarvisError as err:
        _LOGGER.debug("Geräteliste von Jarvis nicht erreichbar: %s", err)
        return
    da = {e.data.get(CONF_ADRESSE) for e in hass.config_entries.async_entries(DOMAIN)}
    for g in liste:
        if g.get("modell") in ("m5", "sx") and g.get("adresse") and g["adresse"] not in da:
            await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_INTEGRATION_DISCOVERY},
                                                      data={"adresse": g["adresse"], "name": g.get("name", "")})


def _usb_uebernehmen(hass: HomeAssistant, e: ConfigEntry, tk: ThinkKiraBruecke) -> bool:
    """Von Hand angelegten USB-Eintrag übernehmen: fester Anschluss, Modell und richtiger Name, damit das Gerät nicht doppelt auftaucht."""
    d = e.data
    g = tk.am_anschluss(d.get(CONF_ADRESSE, "")) if d.get(CONF_ART) == ART_GERAET and d.get(CONF_VERBINDUNG) == "usb" else None
    if not g:
        return False
    return hass.config_entries.async_update_entry(
        e, data={**d, CONF_ADRESSE: g["port"], "typ": "thinkkira", "modell": g["modell"]},
        title=g["name"] if "TinyUSB" in e.title or e.title.startswith("/dev/") else e.title)


def _gat_erkannt(hass: HomeAssistant, tk: ThinkKiraBruecke) -> None:
    ble = {f"ble-{a.lower()}" for a in tk.ble_adressen()}  # dasselbe Gerät nicht noch einmal per Bluetooth anbieten
    for f in hass.config_entries.flow.async_progress_by_handler(DOMAIN):
        if f["context"].get("unique_id") in ble:
            hass.config_entries.flow.async_abort(f["flow_id"])
    for e in hass.config_entries.async_entries(DOMAIN):
        if _usb_uebernehmen(hass, e, tk) and e.state is ConfigEntryState.LOADED:
            hass.config_entries.async_schedule_reload(e.entry_id)


async def _setup_geraet(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    main = jarvis_entry(hass)
    if not main or main.state is not ConfigEntryState.LOADED:
        raise ConfigEntryNotReady("Jarvis-Server ist in Home Assistant noch nicht eingerichtet")
    client: JarvisClient = main.runtime_data
    if tk := getattr(hass.data.get(DOMAIN, {}).get(main.entry_id), "thinkkira", None):
        _usb_uebernehmen(hass, entry, tk)
    try:
        r = await client.post_json("/j/esp", {"aktion": "speichern", "geraet": geraet_payload(entry, entry.data.get(CONF_JARVIS_ID, ""))})
    except JarvisError as err:
        raise ConfigEntryNotReady(f"Jarvis nicht erreichbar: {err}") from err
    if r.get("id") and r["id"] != entry.data.get(CONF_JARVIS_ID):
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_JARVIS_ID: r["id"]})
    entry.runtime_data = client
    await hass.config_entries.async_forward_entry_setups(entry, GERAET_PLATFORMS)
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.data.get(CONF_ART) == ART_GERAET:
        return await hass.config_entries.async_unload_platforms(entry, GERAET_PLATFORMS)
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    bridge = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if bridge:
        await bridge.stop()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Gerät in HA entfernt: in Jarvis bleibt es (Jarvis vergisst nichts), nur die Brücke über HA fällt weg."""
    if entry.data.get(CONF_ART) != ART_GERAET or not entry.data.get(CONF_JARVIS_ID):
        return
    main = jarvis_entry(hass)
    if not main or main.state is not ConfigEntryState.LOADED:
        return
    try:
        await main.runtime_data.post_json("/j/esp", {"aktion": "speichern", "geraet": {"id": entry.data[CONF_JARVIS_ID], "bruecke": ""}})
    except JarvisError as err:
        _LOGGER.debug("Jarvis nicht erreichbar beim Entfernen: %s", err)
