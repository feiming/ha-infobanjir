"""Config and options flow: pick states, then rivers / stations / rainfall."""
from __future__ import annotations

import asyncio
from collections import Counter
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import InfobanjirError, fetch_rain_states, fetch_states  # noqa: F401
from .const import (
    CONF_BASINS,
    CONF_RAIN_DISTRICTS,
    CONF_RAIN_STATIONS,
    CONF_STATES,
    CONF_SEA,
    CONF_STATIONS,
    CONF_WEATHER,
    DOMAIN,
    STATES,
)
from .coordinator import InfobanjirConfigEntry, InfobanjirData, basin_key, district_key

_LOGGER = logging.getLogger(__name__)
_PICKS = (CONF_BASINS, CONF_STATIONS, CONF_RAIN_DISTRICTS, CONF_RAIN_STATIONS)


def _multi(options: list[SelectOptionDict]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.DROPDOWN)
    )


def _states_schema(default: list[str]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_STATES, default=default): _multi(
                [SelectOptionDict(value=k, label=v) for k, v in STATES.items()]
            )
        }
    )


def _grouped(keys: Counter, multi: bool) -> list[SelectOptionDict]:
    """'State|Name' -> 'Name (State) · n stations', sorted by state then name."""
    out = []
    for key, n in sorted(keys.items(), key=lambda kv: tuple(kv[0].split("|", 1))):
        state, name = key.split("|", 1)
        out.append(
            SelectOptionDict(
                value=key,
                label=f"{name}{f' ({STATES[state]})' if multi else ''} · {n} station{'s' if n != 1 else ''}",
            )
        )
    return out


def _locations_schema(data: InfobanjirData, states: list[str], current: dict) -> vol.Schema:
    multi = len(states) > 1
    sfx = (lambda s: f", {STATES[s]}") if multi else (lambda s: "")
    fields: dict[Any, Any] = {}

    if data.levels:
        basin_opts = _grouped(Counter(basin_key(s.state, s.basin) for s in data.levels.values()), multi)
        station_opts = [
            SelectOptionDict(value=s.key, label=f"{s.name} — {s.district}{sfx(s.state)}")
            for s in sorted(data.levels.values(), key=lambda s: (s.state, s.district, s.name))
        ]
        ok_b = {o["value"] for o in basin_opts}
        fields[vol.Optional(CONF_BASINS, default=[b for b in current.get(CONF_BASINS, []) if b in ok_b])] = _multi(basin_opts)
        fields[vol.Optional(CONF_STATIONS, default=[p for p in current.get(CONF_STATIONS, []) if p in data.levels])] = _multi(station_opts)

    if data.rain:
        dist_opts = _grouped(Counter(district_key(s.state, s.district) for s in data.rain.values()), multi)
        rain_opts = [
            SelectOptionDict(value=s.key, label=f"{s.name} — {s.district}{sfx(s.state)}")
            for s in sorted(data.rain.values(), key=lambda s: (s.state, s.district, s.name))
        ]
        ok_d = {o["value"] for o in dist_opts}
        fields[vol.Optional(CONF_RAIN_DISTRICTS, default=[d for d in current.get(CONF_RAIN_DISTRICTS, []) if d in ok_d])] = _multi(dist_opts)
        fields[vol.Optional(CONF_RAIN_STATIONS, default=[p for p in current.get(CONF_RAIN_STATIONS, []) if p in data.rain])] = _multi(rain_opts)

    fields[vol.Optional(CONF_WEATHER, default=current.get(CONF_WEATHER, True))] = BooleanSelector()
    fields[vol.Optional(CONF_SEA, default=current.get(CONF_SEA, False))] = BooleanSelector()
    return vol.Schema(fields)


def _title(states: list[str]) -> str:
    return "Infobanjir – " + ", ".join(STATES[s] for s in states)


async def _load(hass: HomeAssistant, states: list[str]) -> InfobanjirData:
    """Fetch both feeds; one failing is fine, both failing is an error."""
    session = async_get_clientsession(hass)
    levels, rain = await asyncio.gather(
        fetch_states(session, states), fetch_rain_states(session, states), return_exceptions=True
    )
    for res in (levels, rain):
        if isinstance(res, BaseException) and not isinstance(res, InfobanjirError):
            raise res
    for name, res in (("water level", levels), ("rainfall", rain)):
        if isinstance(res, InfobanjirError):
            _LOGGER.warning("Setup: %s data unavailable: %s", name, res)
    return InfobanjirData(
        levels={} if isinstance(levels, BaseException) else levels,
        rain={} if isinstance(rain, BaseException) else rain,
    )


def _picks(user_input: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {k: list(user_input.get(k, [])) for k in _PICKS}
    out[CONF_WEATHER] = bool(user_input.get(CONF_WEATHER, False))
    out[CONF_SEA] = bool(user_input.get(CONF_SEA, False))
    return out


def _anything(picks: dict[str, Any]) -> bool:
    return any(picks[k] for k in _PICKS) or picks[CONF_WEATHER]


def _placeholders(data: InfobanjirData) -> dict[str, str]:
    return {"levels": str(len(data.levels)), "rain": str(len(data.rain))}


class InfobanjirConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add an Infobanjir location group. Can be added more than once."""

    VERSION = 1

    def __init__(self) -> None:
        self._states: list[str] = []
        self._data = InfobanjirData()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._states = [s for s in STATES if s in user_input[CONF_STATES]]
            if not self._states:
                errors["base"] = "no_state"
            else:
                self._data = await _load(self.hass, self._states)
                return await self.async_step_locations()
        return self.async_show_form(
            step_id="user", data_schema=_states_schema(self._states), errors=errors
        )

    async def async_step_locations(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current: dict[str, Any] = {}
        if user_input is not None:
            current = _picks(user_input)
            if _anything(current):
                return self.async_create_entry(
                    title=_title(self._states),
                    data={CONF_STATES: self._states},
                    options={CONF_STATES: self._states, **current},
                )
            errors["base"] = "nothing_selected"
        elif not self._data.levels and not self._data.rain:
            errors["base"] = "stations_unavailable"
        return self.async_show_form(
            step_id="locations",
            data_schema=_locations_schema(self._data, self._states, current),
            errors=errors,
            description_placeholders=_placeholders(self._data),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: InfobanjirConfigEntry) -> InfobanjirOptionsFlow:
        return InfobanjirOptionsFlow()


class InfobanjirOptionsFlow(OptionsFlow):
    """Change states, rivers, stations and rainfall after setup (Configure button)."""

    def __init__(self) -> None:
        self._states: list[str] = []
        self._data = InfobanjirData()

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = list(
            self.config_entry.options.get(CONF_STATES) or self.config_entry.data[CONF_STATES]
        )
        if user_input is not None:
            self._states = [s for s in STATES if s in user_input[CONF_STATES]]
            if not self._states:
                errors["base"] = "no_state"
            else:
                self._data = await _load(self.hass, self._states)
                return await self.async_step_locations()
        return self.async_show_form(
            step_id="init", data_schema=_states_schema(current), errors=errors
        )

    async def async_step_locations(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = _picks(dict(self.config_entry.options))
        if user_input is not None:
            current = _picks(user_input)
            if _anything(current):
                self.hass.config_entries.async_update_entry(
                    self.config_entry, title=_title(self._states)
                )
                return self.async_create_entry(data={CONF_STATES: self._states, **current})
            errors["base"] = "nothing_selected"
        elif not self._data.levels and not self._data.rain:
            errors["base"] = "stations_unavailable"
        return self.async_show_form(
            step_id="locations",
            data_schema=_locations_schema(self._data, self._states, current),
            errors=errors,
            description_placeholders=_placeholders(self._data),
        )
