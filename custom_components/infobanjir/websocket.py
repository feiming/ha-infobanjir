"""Past water levels for the dashboard card's graph, fetched only when one is opened."""
from __future__ import annotations

import time
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import InfobanjirError, fetch_history
from .const import DOMAIN

_CACHE = f"{DOMAIN}_history"
_CACHE_SECONDS = 600


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_history)


@websocket_api.websocket_command(
    {vol.Required("type"): "infobanjir/history", vol.Required("entity_id"): str}
)
@websocket_api.async_response
async def ws_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the past 7 days of one station as [[epoch ms, metres], ...]."""
    ent = er.async_get(hass).async_get(msg["entity_id"])
    entry = (
        hass.config_entries.async_get_entry(ent.config_entry_id)
        if ent and ent.platform == DOMAIN and ent.config_entry_id
        else None
    )
    coordinator = getattr(entry, "runtime_data", None)
    station = None
    if coordinator and coordinator.data:
        station = coordinator.data.levels.get(ent.unique_id.removesuffix("_level"))
    if station is None or not station.graph_id:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "No water level station")
        return

    cache = hass.data.setdefault(_CACHE, {})
    hit = cache.get(station.graph_id)
    if hit is None or time.monotonic() - hit[0] > _CACHE_SECONDS:
        try:
            points = await fetch_history(async_get_clientsession(hass), station.graph_id)
        except InfobanjirError as err:
            connection.send_error(msg["id"], "fetch_failed", str(err))
            return
        hit = cache[station.graph_id] = (time.monotonic(), points)
    connection.send_result(msg["id"], {"points": hit[1]})
