"""Gespraechs-Agent: jeder Satz aus Assist geht an Jarvis."""

from __future__ import annotations

from typing import Literal

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import ulid

from .api import JarvisClient, JarvisError
from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([JarvisConversationEntity(entry)])


class JarvisConversationEntity(conversation.ConversationEntity, conversation.AbstractConversationAgent):
    """Jarvis als Assistent in Home Assistant."""

    _attr_has_entity_name = True
    _attr_name = None
    # Jarvis schaltet Geraete selbst (eigene HA-Verbindung). Damit bietet Assist auch
    # "Befehle bevorzugt lokal verarbeiten" an: einfache Befehle erledigt dann HA direkt, schneller.
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    def __init__(self, entry: ConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name=entry.title or "Jarvis",
            manufacturer="Jarvis", model="Jarvis auf dem AMP-Server", entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return MATCH_ALL

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        conversation.async_set_agent(self.hass, self.entry, self)

    async def async_will_remove_from_hass(self) -> None:
        conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    async def async_process(self, user_input: conversation.ConversationInput) -> conversation.ConversationResult:
        """Satz an Jarvis schicken, Antwort zurueck an Assist."""
        client: JarvisClient = self.entry.runtime_data
        cid = user_input.conversation_id or ulid.ulid_now()
        response = intent.IntentResponse(language=user_input.language)
        try:
            d = await client.ask(user_input.text, cid, user_input.language)
        except JarvisError as err:
            response.async_set_error(intent.IntentResponseErrorCode.UNKNOWN, f"Jarvis ist gerade nicht erreichbar: {err}")
            return conversation.ConversationResult(response=response, conversation_id=cid)
        response.async_set_speech(d.get("speech") or d.get("text") or "Erledigt.")
        kw = {}
        if d.get("continue"):
            kw["continue_conversation"] = True  # Jarvis fragt "Ja oder Nein?": Mikrofon bleibt offen
        try:
            return conversation.ConversationResult(response=response, conversation_id=d.get("conversation_id") or cid, **kw)
        except TypeError:  # aeltere Home-Assistant-Versionen
            return conversation.ConversationResult(response=response, conversation_id=d.get("conversation_id") or cid)
