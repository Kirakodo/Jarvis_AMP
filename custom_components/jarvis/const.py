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

# Geräte-Brücke und angeschlossene ESP-/ThinkKira-Geräte
CONF_BRIDGE = "bruecke"          # Option am Jarvis-Eintrag: Home Assistant ist Brücke zu ESP-Geräten (Standard an)
CONF_FILTER = "filterlisten"     # Option am Jarvis-Eintrag: eigene Filterlisten für AdGuard Home (Standard aus)
CONF_ART = "art"                 # "geraet" = Eintrag für ein angeschlossenes ESP-/ThinkKira-Gerät
ART_GERAET = "geraet"
CONF_VERBINDUNG = "verbindung"   # wlan | ble | usb
CONF_ADRESSE = "adresse"         # IP (wlan), Bluetooth-Adresse (ble) oder Anschluss (usb)
CONF_NAME = "name"
CONF_JARVIS_ID = "jarvis_id"     # ID des Geräts in Jarvis
MESH_SERVICE = "6ba1b218-15a8-461f-9fa8-5dcae273eafd"


def bridge_id(entry) -> str:
    """Geräte-Kennung der Brücke bei Jarvis (eine je Jarvis-Eintrag)."""
    return "homeassistant-" + "".join(c for c in entry.entry_id.lower() if c.isalnum())[-8:]


def geraet_device_info(entry):
    from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo

    d = entry.data
    conns = {(CONNECTION_BLUETOOTH, d[CONF_ADRESSE].upper())} if d.get(CONF_VERBINDUNG) == "ble" else set()
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)}, connections=conns, name=entry.title,
        manufacturer="ThinkKira / Meshtastic", model={"ble": "per Bluetooth", "usb": "per USB", "wlan": "per WLAN"}.get(d.get(CONF_VERBINDUNG), ""),
    )
