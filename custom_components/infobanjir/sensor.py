"""Sensors: water level + status per river station, rainfall per rain station, summaries."""
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfLength, UnitOfPrecipitationDepth
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util, slugify

from .api import RainStation, Station, WeatherWarning
from .const import (
    ABOVE_NORMAL,
    DOMAIN,
    GRAPH_URL,
    PAGE_URL,
    RAIN_GRAPH_URL,
    RAIN_NONE,
    RAIN_OFFLINE,
    RAIN_OPTIONS,
    RAIN_PAGE_URL,
    STATES,
    STATUS_OPTIONS,
    CONF_SEA,
    WARN_LEVELS,
    WEATHER_ATTRIBUTION,
)
from .coordinator import (
    InfobanjirConfigEntry,
    InfobanjirCoordinator,
    my_now,
    selected,
    selected_rain,
)

ATTRIBUTION = "Data: Department of Irrigation and Drainage Malaysia (publicinfobanjir.water.gov.my)"
MANUFACTURER = "JPS Malaysia – Public Infobanjir"
_MY_TZ = dt_util.get_time_zone("Asia/Kuala_Lumpur")


def _local(ts) -> str | None:
    return ts.replace(tzinfo=_MY_TZ).isoformat() if ts else None


def _entity_id(st: Station | RainStation, what: str) -> str:
    """sensor.infobanjir_<district>_<station>_<what>, so all of them list together."""
    return f"sensor.{DOMAIN}_{slugify(f'{st.district} {st.name}')}_{what}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: InfobanjirConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    keys = selected(coordinator.data.levels, entry.options)
    rain_keys = selected_rain(coordinator.data.rain, entry.options)

    entities: list[SensorEntity] = []
    if keys or coordinator.want_levels:
        entities.append(InfobanjirSummarySensor(coordinator, keys))
    for key in keys:
        entities += [WaterLevelSensor(coordinator, key), WaterStatusSensor(coordinator, key)]
        entities += [
            ThresholdSensor(coordinator, key, which)
            for which in ("alert", "warning", "danger")
            if getattr(coordinator.data.levels[key], which) is not None
        ]
    if rain_keys or coordinator.want_rain:
        entities.append(MaxRainSensor(coordinator, rain_keys))
    for key in rain_keys:
        entities += [
            RainTodaySensor(coordinator, key),
            RainHourSensor(coordinator, key),
            RainIntensitySensor(coordinator, key),
        ]

    if coordinator.want_warnings:
        entities.append(WeatherWarningSensor(coordinator))

    _remove_stale(hass, entry, {e.unique_id for e in entities})
    async_add_entities(entities)


def _remove_stale(hass: HomeAssistant, entry: InfobanjirConfigEntry, keep: set[str | None]) -> None:
    """Drop entities and devices for stations the user un-selected."""
    ent_reg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if ent.unique_id not in keep:
            ent_reg.async_remove(ent.entity_id)
    dev_reg = dr.async_get(hass)
    for dev in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if not er.async_entries_for_device(ent_reg, dev.id, include_disabled_entities=True):
            dev_reg.async_remove_device(dev.id)


def _group_device(coordinator: InfobanjirCoordinator) -> DeviceInfo:
    entry = coordinator.config_entry
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer=MANUFACTURER,
        entry_type=DeviceEntryType.SERVICE,
    )


# ------------------------------------------------------------------ water level


class _StationEntity(CoordinatorEntity[InfobanjirCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: InfobanjirCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._key = key
        st = coordinator.data.levels[key]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, key)},
            name=st.name,
            manufacturer=MANUFACTURER,
            model=f"Water level station {st.station_id}",
            suggested_area=st.district or None,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=PAGE_URL.format(state=st.state),
        )

    @property
    def station(self) -> Station | None:
        return self.coordinator.data.levels.get(self._key) if self.coordinator.data else None

    @property
    def available(self) -> bool:
        return super().available and self.station is not None

    def _common_attrs(self) -> dict[str, Any]:
        st = self.station
        if st is None:
            return {}
        return {
            "station_id": st.station_id,
            "state": STATES.get(st.state, st.state),
            "district": st.district,
            "river_basin": st.basin,
            "river": st.sub_basin,
            "normal_level": st.normal,
            "alert_level": st.alert,
            "warning_level": st.warning,
            "danger_level": st.danger,
            "status": st.status,
            "last_reading": _local(st.updated),
            "graph": GRAPH_URL.format(graph_id=st.graph_id) if st.graph_id else None,
        }


class WaterLevelSensor(_StationEntity):
    """Current river level in metres, with thresholds as attributes."""

    _attr_translation_key = "water_level"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_native_unit_of_measurement = UnitOfLength.METERS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:waves"

    def __init__(self, coordinator: InfobanjirCoordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._attr_unique_id = f"{key}_level"
        self.entity_id = _entity_id(coordinator.data.levels[key], "water_level")

    @property
    def native_value(self) -> float | None:
        return self.station.level if self.station else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._common_attrs()


class ThresholdSensor(_StationEntity):
    """Alert / warning / danger level, so history graphs can draw it beside the water level."""

    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_native_unit_of_measurement = UnitOfLength.METERS
    _attr_suggested_display_precision = 2
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:arrow-collapse-up"

    def __init__(self, coordinator: InfobanjirCoordinator, key: str, which: str) -> None:
        super().__init__(coordinator, key)
        self._which = which
        self._attr_translation_key = f"{which}_level"
        self._attr_unique_id = f"{key}_{which}_level"
        self.entity_id = _entity_id(coordinator.data.levels[key], f"{which}_level")

    @property
    def native_value(self) -> float | None:
        return getattr(self.station, self._which) if self.station else None


class WaterStatusSensor(_StationEntity):
    """Normal / alert / warning / danger / offline – easy to use in automations."""

    _attr_translation_key = "status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUS_OPTIONS

    def __init__(self, coordinator: InfobanjirCoordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._attr_unique_id = f"{key}_status"
        self.entity_id = _entity_id(coordinator.data.levels[key], "status")

    @property
    def native_value(self) -> str | None:
        return self.station.status if self.station else None

    @property
    def icon(self) -> str:
        return {
            "normal": "mdi:check-circle",
            "alert": "mdi:alert-circle-outline",
            "warning": "mdi:alert",
            "danger": "mdi:alert-octagon",
        }.get(self.native_value or "", "mdi:help-circle-outline")


class InfobanjirSummarySensor(CoordinatorEntity[InfobanjirCoordinator], SensorEntity):
    """How many of the chosen river stations are above normal."""

    _attr_has_entity_name = True
    _attr_translation_key = "above_normal"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "stations"
    _attr_icon = "mdi:waves-arrow-up"
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: InfobanjirCoordinator, keys: list[str]) -> None:
        super().__init__(coordinator)
        self._keys = keys
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_above_normal"
        self._attr_device_info = _group_device(coordinator)

    def _stations(self) -> list[Station]:
        data = self.coordinator.data.levels if self.coordinator.data else {}
        return [data[k] for k in self._keys if k in data]

    @property
    def native_value(self) -> int:
        return sum(1 for s in self._stations() if s.status in ABOVE_NORMAL)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        sts = self._stations()
        counts = {o: sum(1 for s in sts if s.status == o) for o in STATUS_OPTIONS}
        return {
            "monitored": len(sts),
            **counts,
            "above_normal_stations": [
                f"{s.name} ({s.district}): {s.level} m – {s.status}"
                for s in sorted(sts, key=lambda s: STATUS_OPTIONS.index(s.status), reverse=True)
                if s.status in ABOVE_NORMAL
            ],
        }


# --------------------------------------------------------------------- rainfall


class _RainEntity(CoordinatorEntity[InfobanjirCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: InfobanjirCoordinator, key: str, suffix: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_unique_id = f"{key}_{suffix}"
        st = coordinator.data.rain[key]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, key)},
            name=f"{st.name} rain gauge",
            manufacturer=MANUFACTURER,
            model=f"Rainfall station {st.station_id}",
            suggested_area=st.district or None,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=RAIN_PAGE_URL.format(state=st.state),
        )

    @property
    def station(self) -> RainStation | None:
        return self.coordinator.data.rain.get(self._key) if self.coordinator.data else None

    @property
    def available(self) -> bool:
        return super().available and self.station is not None

    def _common_attrs(self) -> dict[str, Any]:
        st = self.station
        if st is None:
            return {}
        return {
            "station_id": st.station_id,
            "state": STATES.get(st.state, st.state),
            "district": st.district,
            "intensity": st.intensity,
            "last_reading": _local(st.updated),
            "graph": RAIN_GRAPH_URL.format(graph_id=st.graph_id) if st.graph_id else None,
        }


class RainTodaySensor(_RainEntity):
    """Rain since midnight (mm); the previous six days are attributes."""

    _attr_translation_key = "rain_today"
    _attr_device_class = SensorDeviceClass.PRECIPITATION
    _attr_native_unit_of_measurement = UnitOfPrecipitationDepth.MILLIMETERS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: InfobanjirCoordinator, key: str) -> None:
        super().__init__(coordinator, key, "rain_today")
        self.entity_id = _entity_id(coordinator.data.rain[key], "rainfall_today")

    @property
    def native_value(self) -> float | None:
        return self.station.today if self.station else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        st = self.station
        if st is None:
            return {}
        known = [v for v in st.daily.values() if v is not None]
        return {
            **self._common_attrs(),
            "daily": st.daily,
            "last_7_days_total": round(sum(known) + (st.today or 0), 1),
        }


class RainHourSensor(_RainEntity):
    """Rain in the last hour (mm)."""

    _attr_translation_key = "rain_last_hour"
    _attr_device_class = SensorDeviceClass.PRECIPITATION
    _attr_native_unit_of_measurement = UnitOfPrecipitationDepth.MILLIMETERS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: InfobanjirCoordinator, key: str) -> None:
        super().__init__(coordinator, key, "rain_1h")
        self.entity_id = _entity_id(coordinator.data.rain[key], "rainfall_last_hour")

    @property
    def native_value(self) -> float | None:
        return self.station.last_hour if self.station else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._common_attrs()


class RainIntensitySensor(_RainEntity):
    """None / light / moderate / heavy / very heavy, from the last hour."""

    _attr_translation_key = "rain_intensity"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = RAIN_OPTIONS

    def __init__(self, coordinator: InfobanjirCoordinator, key: str) -> None:
        super().__init__(coordinator, key, "rain_intensity")
        self.entity_id = _entity_id(coordinator.data.rain[key], "rain_intensity")

    @property
    def native_value(self) -> str | None:
        return self.station.intensity if self.station else None

    @property
    def icon(self) -> str:
        return {
            "none": "mdi:weather-cloudy",
            "light": "mdi:weather-rainy",
            "moderate": "mdi:weather-pouring",
            "heavy": "mdi:weather-pouring",
            "very_heavy": "mdi:weather-lightning-rainy",
        }.get(self.native_value or "", "mdi:help-circle-outline")


class MaxRainSensor(CoordinatorEntity[InfobanjirCoordinator], SensorEntity):
    """Heaviest last-hour rain among the chosen rain stations."""

    _attr_has_entity_name = True
    _attr_translation_key = "max_rain_1h"
    _attr_device_class = SensorDeviceClass.PRECIPITATION
    _attr_native_unit_of_measurement = UnitOfPrecipitationDepth.MILLIMETERS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: InfobanjirCoordinator, keys: list[str]) -> None:
        super().__init__(coordinator)
        self._keys = keys
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_max_rain_1h"
        self._attr_device_info = _group_device(coordinator)

    def _stations(self) -> list[RainStation]:
        data = self.coordinator.data.rain if self.coordinator.data else {}
        return [data[k] for k in self._keys if k in data]

    @property
    def native_value(self) -> float | None:
        vals = [s.last_hour for s in self._stations() if s.last_hour is not None]
        return max(vals) if vals else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        sts = self._stations()
        live = [s for s in sts if s.last_hour is not None]
        top = max(live, key=lambda s: s.last_hour or 0, default=None)
        return {
            "monitored": len(sts),
            "station": f"{top.name} ({top.district})" if top and top.last_hour else None,
            **{o: sum(1 for s in sts if s.intensity == o) for o in RAIN_OPTIONS},
            "raining_now": [
                f"{s.name} ({s.district}): {s.last_hour} mm/h – {s.intensity.replace('_', ' ')}"
                for s in sorted(live, key=lambda s: s.last_hour or 0, reverse=True)
                if s.intensity not in (RAIN_NONE, RAIN_OFFLINE)
            ],
            "max_today": max((s.today for s in sts if s.today is not None), default=None),
        }


# ------------------------------------------------------------- weather warnings


class WeatherWarningSensor(CoordinatorEntity[InfobanjirCoordinator], SensorEntity):
    """Highest MET Malaysia warning level in force for the chosen states."""

    _attr_has_entity_name = True
    _attr_translation_key = "weather_warning"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["none", *WARN_LEVELS]
    _attr_attribution = WEATHER_ATTRIBUTION

    def __init__(self, coordinator: InfobanjirCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_weather_warning"
        self._attr_device_info = _group_device(coordinator)
        self._sea = bool(coordinator.config_entry.options.get(CONF_SEA, False))

    def _warnings(self) -> list[WeatherWarning]:
        if not self.coordinator.data:
            return []
        now = my_now()
        mine = set(self.coordinator.states)
        return [
            w
            for w in self.coordinator.data.warnings
            if (w.valid_to is None or w.valid_to >= now)  # drop ones that expired between polls
            and mine.intersection(w.states)
            and (self._sea or not w.marine)
        ]

    @property
    def native_value(self) -> str:
        ws = self._warnings()
        return max((w.level for w in ws), key=WARN_LEVELS.index) if ws else "none"

    @property
    def icon(self) -> str:
        return {
            "none": "mdi:weather-partly-cloudy",
            "warning": "mdi:weather-lightning-rainy",
            "alert": "mdi:alert-circle-outline",
            "severe": "mdi:alert",
            "danger": "mdi:alert-octagon",
        }.get(self.native_value, "mdi:alert")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        ws = self._warnings()
        now = my_now()
        mine = set(self.coordinator.states)
        return {
            "count": len(ws),
            "summary": [
                f"{w.heading} – {', '.join(STATES[c] for c in w.states if c in mine)}"
                f" until {w.valid_to:%a %d %b %H:%M}" if w.valid_to else w.heading
                for w in ws
            ],
            "warnings": [
                {**w.as_dict(), "in_force_now": w.valid_from is None or w.valid_from <= now}
                for w in ws
            ],
        }
