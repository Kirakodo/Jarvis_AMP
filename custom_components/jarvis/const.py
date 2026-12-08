"""Konstanten der Jarvis-Integration."""

DOMAIN = "jarvis"

CONF_URL = "url"
CONF_PASSWORD = "password"
CONF_FINGERPRINT = "fingerprint"
CONF_VERIFY_SSL = "verify_ssl"

TIMEOUT = 120


def device_info(entry):
    """Ein gemeinsames Gerät "Jarvis" für Gespräch, Spracherkennung und Stimme."""
    from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)}, name=entry.title or "Jarvis",
        manufacturer="Jarvis", model="Jarvis auf dem AMP-Server", entry_type=DeviceEntryType.SERVICE,
    )
