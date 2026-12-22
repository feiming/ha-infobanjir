"""Public Infobanjir river levels, rainfall and weather warnings for Home Assistant."""
from __future__ import annotations

from hashlib import sha256
import json
import logging
from pathlib import Path

from homeassistant.const import EVENT_COMPONENT_LOADED, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import InfobanjirConfigEntry, InfobanjirCoordinator
from .websocket import async_register as async_register_websocket

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CARD_FILE = Path(__file__).parent / "frontend" / "infobanjir-card.js"
CARD_URL = f"/{DOMAIN}/infobanjir-card.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard card and load it into the frontend, once per start."""
    async_register_websocket(hass)
    await _register_card(hass)
    return True


async def _register_card(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_card"):
        return
    hass.data[f"{DOMAIN}_card"] = True
    if getattr(hass, "http", None) is None:  # no web server (e.g. some test setups)
        return
    try:
        from homeassistant.components.http import StaticPathConfig

        manifest = await hass.async_add_executor_job(
            (Path(__file__).parent / "manifest.json").read_text
        )
        card = await hass.async_add_executor_job(CARD_FILE.read_bytes)
        # Browsers cache the card for a month, so its URL changes whenever the file does.
        version = json.loads(manifest).get("version", "0")
        url = f"{CARD_URL}?v={version}-{sha256(card).hexdigest()[:8]}"
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=True)]
        )
    except Exception:  # noqa: BLE001 - the card must never break the sensors
        _LOGGER.exception("Could not serve the Infobanjir card")
        return

    @callback
    def _add(_event=None) -> None:
        try:
            from homeassistant.components.frontend import add_extra_js_url

            add_extra_js_url(hass, url)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Could not load the Infobanjir card into the frontend")

    if "frontend" in hass.config.components:
        _add()
    else:  # frontend not up yet: load the card as soon as it is

        @callback
        def _on_loaded(event) -> None:
            if event.data.get("component") == "frontend":
                unsub()
                _add()

        unsub = hass.bus.async_listen(EVENT_COMPONENT_LOADED, _on_loaded)
    _LOGGER.debug("Infobanjir card served at %s", CARD_URL)


async def async_setup_entry(hass: HomeAssistant, entry: InfobanjirConfigEntry) -> bool:
    """Set up from a config entry."""
    coordinator = InfobanjirCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: InfobanjirConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: InfobanjirConfigEntry) -> None:
    """Reload when the user changes the chosen locations."""
    await hass.config_entries.async_reload(entry.entry_id)
