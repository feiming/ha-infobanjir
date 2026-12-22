"""Data coordinator for Public Infobanjir."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    InfobanjirError,
    RainStation,
    Station,
    WeatherWarning,
    fetch_rain_states,
    fetch_states,
    fetch_warnings,
)
from .const import (
    CONF_BASINS,
    CONF_RAIN_DISTRICTS,
    CONF_RAIN_STATIONS,
    CONF_STATES,
    CONF_STATIONS,
    CONF_WEATHER,
    DOMAIN,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type InfobanjirConfigEntry = ConfigEntry[InfobanjirCoordinator]


@dataclass(slots=True)
class InfobanjirData:
    """Everything fetched in one update."""

    levels: dict[str, Station] = field(default_factory=dict)
    rain: dict[str, RainStation] = field(default_factory=dict)
    warnings: list[WeatherWarning] = field(default_factory=list)


_MY_TZ = dt_util.get_time_zone("Asia/Kuala_Lumpur")


def my_now():
    """Malaysia time without an offset, matching the warning API's timestamps."""
    return dt_util.now(_MY_TZ).replace(tzinfo=None)


def basin_key(state: str, basin: str) -> str:
    """Rivers are chosen per state: the same basin name can exist in two states."""
    return f"{state}|{basin}"


def district_key(state: str, district: str) -> str:
    return f"{state}|{district}"


def wants_levels(options: dict) -> bool:
    return bool(options.get(CONF_BASINS) or options.get(CONF_STATIONS))


def wants_rain(options: dict) -> bool:
    return bool(options.get(CONF_RAIN_DISTRICTS) or options.get(CONF_RAIN_STATIONS))


def selected(stations: dict[str, Station], options: dict) -> list[str]:
    """Water level station keys matching the chosen rivers or stations."""
    basins = set(options.get(CONF_BASINS, []))
    picked = set(options.get(CONF_STATIONS, []))
    return sorted(
        key
        for key, st in stations.items()
        if key in picked or basin_key(st.state, st.basin) in basins
    )


def selected_rain(stations: dict[str, RainStation], options: dict) -> list[str]:
    """Rainfall station keys matching the chosen districts or stations."""
    districts = set(options.get(CONF_RAIN_DISTRICTS, []))
    picked = set(options.get(CONF_RAIN_STATIONS, []))
    return sorted(
        key
        for key, st in stations.items()
        if key in picked or district_key(st.state, st.district) in districts
    )


class InfobanjirCoordinator(DataUpdateCoordinator[InfobanjirData]):
    """Polls the chosen states every 15 minutes."""

    config_entry: InfobanjirConfigEntry

    def __init__(self, hass: HomeAssistant, entry: InfobanjirConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.states: list[str] = list(entry.options.get(CONF_STATES) or entry.data[CONF_STATES])
        self.want_levels = wants_levels(entry.options)
        self.want_rain = wants_rain(entry.options)
        self.want_warnings = bool(entry.options.get(CONF_WEATHER, False))

    async def _async_update_data(self) -> InfobanjirData:
        session = async_get_clientsession(self.hass)
        prev = self.data or InfobanjirData()
        jobs = {}
        if self.want_levels:
            jobs["levels"] = fetch_states(session, self.states)
        if self.want_rain:
            jobs["rain"] = fetch_rain_states(session, self.states)
        if self.want_warnings:
            jobs["warnings"] = fetch_warnings(session, my_now())
        results = dict(
            zip(jobs, await asyncio.gather(*jobs.values(), return_exceptions=True), strict=True)
        )
        errors = {k: v for k, v in results.items() if isinstance(v, BaseException)}
        for err in errors.values():
            if not isinstance(err, InfobanjirError):
                raise err
        if errors and len(errors) == len(jobs):
            raise UpdateFailed("; ".join(str(e) for e in errors.values()))
        # One feed failing keeps the other feed's fresh data and its own last good data.
        for name, err in errors.items():
            _LOGGER.warning("Keeping previous %s data: %s", name, err)
        return InfobanjirData(
            levels=results["levels"] if "levels" in results and "levels" not in errors else prev.levels,
            rain=results["rain"] if "rain" in results and "rain" not in errors else prev.rain,
            warnings=results["warnings"]
            if "warnings" in results and "warnings" not in errors
            else prev.warnings,
        )
