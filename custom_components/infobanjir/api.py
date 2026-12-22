"""Fetch and parse river water levels from publicinfobanjir.water.gov.my."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import html
import logging
import re

import aiohttp

from .const import (
    DATA_URL,
    HISTORY_URL,
    STATUS_ALERT,
    STATUS_DANGER,
    STATUS_NORMAL,
    STATUS_OFFLINE,
    STATUS_WARNING,
)

_ROW_SPLIT = re.compile(r"<tr[^>]*class=['\"]item['\"][^>]*>", re.I)
_CELL = re.compile(r"<td[^>]*data-th=['\"]([^'\"]+)['\"][^>]*>(.*?)</td>", re.S | re.I)
_GRAPH = re.compile(r"stationid=([^'\"&]+)", re.I)
_TAGS = re.compile(r"<[^>]+>")
_LOGGER = logging.getLogger(__name__)


class InfobanjirError(Exception):
    """Raised when the site cannot be reached or returns nothing usable."""


@dataclass(slots=True)
class Station:
    """One water level station."""

    key: str  # "<STATE>_<station id>", unique across Malaysia
    state: str
    station_id: str
    name: str
    district: str
    basin: str
    sub_basin: str
    updated: datetime | None
    level: float | None
    normal: float | None
    alert: float | None
    warning: float | None
    danger: float | None
    graph_id: str | None

    @property
    def status(self) -> str:
        """Threshold band the current level falls in."""
        lvl = self.level
        if lvl is None:
            return STATUS_OFFLINE
        if self.danger is not None and lvl >= self.danger:
            return STATUS_DANGER
        if self.warning is not None and lvl >= self.warning:
            return STATUS_WARNING
        if self.alert is not None and lvl >= self.alert:
            return STATUS_ALERT
        return STATUS_NORMAL


def _num(text: str | None) -> float | None:
    try:
        value = round(float(text), 2)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if value <= -999 else value  # the site writes -9999 for "no reading"


def _time(text: str | None) -> datetime | None:
    try:
        return datetime.strptime(text or "", "%d/%m/%Y %H:%M")
    except ValueError:
        return None


def parse(state: str, page: str) -> dict[str, Station]:
    """Parse the HTML table the site returns. Its markup is malformed, so use regex."""
    stations: dict[str, Station] = {}
    for chunk in _ROW_SPLIT.split(page)[1:]:
        raw = dict(_CELL.findall(chunk))
        cells = {k.strip(): html.unescape(_TAGS.sub("", v)).strip() for k, v in raw.items()}
        sid = cells.get("Station ID")
        graph = _GRAPH.search(raw.get("wl", ""))
        # Station IDs can be blank or shared by several stations; the graph ID is unique.
        ident = html.unescape(graph.group(1)).strip() if graph else ""
        ident = ident or sid or cells.get("Station Name")
        if not ident:
            continue
        st = Station(
            key=f"{state}_{ident}",
            state=state,
            station_id=sid or ident,
            name=cells.get("Station Name") or ident,
            district=cells.get("District", ""),
            basin=cells.get("Main Basin (mm)", cells.get("Main Basin", "")),
            sub_basin=cells.get("Sub River Basin (mm)", cells.get("Sub River Basin", "")),
            updated=_time(cells.get("Last Update")),
            level=_num(cells.get("wl")),
            normal=_num(cells.get("Normal")),
            alert=_num(cells.get("Alert")),
            warning=_num(cells.get("Warning")),
            danger=_num(cells.get("Danger")),
            graph_id=graph.group(1) if graph else None,
        )
        stations[st.key] = st
    return stations


async def fetch_state(session: aiohttp.ClientSession, state: str) -> dict[str, Station]:
    """Fetch every station of one state."""
    params = {"state": state, "district": "ALL", "station": "ALL", "lang": "en"}
    try:
        async with asyncio.timeout(40):
            resp = await session.get(
                DATA_URL, params=params, headers={"User-Agent": "HomeAssistant-Infobanjir"}
            )
            resp.raise_for_status()
            page = await resp.text(errors="replace")
    except (aiohttp.ClientError, TimeoutError) as err:
        raise InfobanjirError(f"Cannot reach publicinfobanjir for {state}: {err}") from err
    stations = parse(state, page)
    if not stations and "Station ID" not in page:  # a table with no rows is valid (Putrajaya)
        raise InfobanjirError(f"No stations found for {state}; the site layout may have changed")
    return stations


async def fetch_states(session: aiohttp.ClientSession, states: list[str]) -> dict[str, Station]:
    """Fetch several states in parallel and merge them."""
    return _merge(await asyncio.gather(*(fetch_state(session, s) for s in states), return_exceptions=True))


def parse_history(data: dict) -> list[list[float]]:
    """[[epoch ms, metres], ...]; most 5-minute slots are -9999, meaning no reading."""
    points = []
    for row in data.get("values") or []:
        when, level = _time(row.get("dt")), _num(row.get("clean"))
        if when is not None and level is not None:
            points.append([int(when.replace(tzinfo=_MYT).timestamp() * 1000), level])
    return points


async def fetch_history(session: aiohttp.ClientSession, graph_id: str) -> list[list[float]]:
    """Past 7 days of one station, from the data behind the site's own graph."""
    try:
        async with asyncio.timeout(30):
            resp = await session.get(
                HISTORY_URL,
                params={"extra": "0", "station": graph_id},
                headers={"User-Agent": "HomeAssistant-Infobanjir"},
            )
            resp.raise_for_status()
            data = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise InfobanjirError(f"Cannot load past water levels: {err}") from err
    return parse_history(data) if isinstance(data, dict) else []


# ---------------------------------------------------------------- rainfall

from .const import (  # noqa: E402
    RAIN_HEAVY,
    RAIN_LIGHT,
    RAIN_MODERATE,
    RAIN_NONE,
    RAIN_OFFLINE,
    RAIN_URL,
    RAIN_VERY_HEAVY,
)

# The live page leaves out <tr> before data rows, so also split at each "No" cell.
_TR = re.compile(r"<tr[\s>]|(?=<td[^>]*data-th=['\"]No['\"])", re.I)
# Cells may lack a closing tag; stop at the next cell or row.
_TD = re.compile(r"<td[^>]*>(.*?)(?=</td>|<td[\s>]|</tr>|$)", re.S | re.I)
_RAIN_GRAPH = re.compile(r"rf-graph/?\?stationid=([^'\"&>]+)", re.I)
_DATE = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
_SLUG = re.compile(r"[^a-z0-9]+")


@dataclass(slots=True)
class RainStation:
    """One rainfall station."""

    key: str
    state: str
    station_id: str
    name: str
    district: str
    updated: datetime | None
    today: float | None  # since midnight, mm
    last_hour: float | None  # mm
    daily: dict[str, float | None]  # "YYYY-MM-DD" -> mm, previous 6 days
    graph_id: str | None

    @property
    def intensity(self) -> str:
        """Category of the last hour's rain, using the site's own bands."""
        mm = self.last_hour
        if mm is None:
            return RAIN_OFFLINE
        if mm <= 0:
            return RAIN_NONE
        if mm <= 10:
            return RAIN_LIGHT
        if mm <= 30:
            return RAIN_MODERATE
        if mm <= 60:
            return RAIN_HEAVY
        return RAIN_VERY_HEAVY


def _text(cell: str) -> str:
    return html.unescape(_TAGS.sub("", cell)).strip()


def _iso(dmy: str) -> str:
    d, m, y = dmy.split("/")
    return f"{y}-{m}-{d}"


def parse_rain(state: str, page: str) -> dict[str, RainStation]:
    """Parse searchresultrainfall.php.

    Columns: No, Station ID, Station, District, Last Updated,
    6 x daily rainfall, rainfall from midnight, total 1 hour.
    """
    rows = _TR.split(page)
    # The six daily-rainfall dates are in the header, before the first data row.
    first_data = next(
        (i for i, r in enumerate(rows) if (c := _TD.findall(r)) and _text(c[0]).isdigit()),
        len(rows),
    )
    # Header order is "from midnight (today)" then the six past days, so sort them:
    # the six earliest distinct dates are the daily columns, left to right.
    day_keys = sorted({_iso(d) for d in _DATE.findall(" ".join(rows[:first_data]))})[:6]

    stations: dict[str, RainStation] = {}
    for row in rows[first_data:]:
        cells = _TD.findall(row)
        if len(cells) < 13 or not _text(cells[0]).isdigit():
            continue
        vals = [_text(c) for c in cells]
        graph = None
        for c in cells:
            if m := _RAIN_GRAPH.search(c):
                graph = html.unescape(m.group(1)).strip()
                break
        sid = vals[1] if vals[1] and vals[1].lower() != "no data" else ""
        ident = graph or sid or vals[2]
        key = f"{state}_rf_{_SLUG.sub('_', ident.lower()).strip('_')}"
        if key in stations:  # never let two rows collide
            key = f"{key}_{_SLUG.sub('_', vals[2].lower()).strip('_')}"
        daily = {k: _num(v) for k, v in zip(day_keys, vals[5:11])}
        stations[key] = RainStation(
            key=key,
            state=state,
            station_id=sid or ident,
            name=vals[2] or ident,
            district=vals[3],
            updated=_rain_time(vals[4]),
            today=_num(vals[11]),
            last_hour=_num(vals[12]),
            daily=daily,
            graph_id=graph,
        )
    return stations


def _rain_time(text: str) -> datetime | None:
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


async def fetch_rain_state(session: aiohttp.ClientSession, state: str) -> dict[str, RainStation]:
    """Fetch every rainfall station of one state."""
    params = {
        "state": state,
        "district": "ALL",
        "station": "ALL",
        "language": "1",
        "loginStatus": "0",
    }
    try:
        async with asyncio.timeout(40):
            resp = await session.get(
                RAIN_URL, params=params, headers={"User-Agent": "HomeAssistant-Infobanjir"}
            )
            resp.raise_for_status()
            page = await resp.text(errors="replace")
    except (aiohttp.ClientError, TimeoutError) as err:
        raise InfobanjirError(f"Cannot reach rainfall data for {state}: {err}") from err
    stations = parse_rain(state, page)
    if not stations:
        raise InfobanjirError(f"No rainfall stations found for {state}; the site may have changed")
    return stations


async def fetch_rain_states(
    session: aiohttp.ClientSession, states: list[str]
) -> dict[str, RainStation]:
    return _merge(
        await asyncio.gather(*(fetch_rain_state(session, s) for s in states), return_exceptions=True)
    )


def _merge(results: list) -> dict:
    """Combine per-state results; one state failing doesn't sink the others."""
    merged: dict = {}
    errors: list[InfobanjirError] = []
    for res in results:
        if isinstance(res, InfobanjirError):
            errors.append(res)
        elif isinstance(res, BaseException):
            raise res
        else:
            merged.update(res)
    if not merged:
        raise errors[0] if errors else InfobanjirError("No stations in the chosen states")
    for err in errors:
        _LOGGER.warning("%s", err)
    return merged


# ------------------------------------------------------------ weather warnings

from datetime import timedelta, timezone  # noqa: E402

_MYT = timezone(timedelta(hours=8), "MYT")

from .const import STATE_NAMES, WEATHER_URL  # noqa: E402

_LEVEL = re.compile(r"\((ALERT|SEVERE|DANGER|WASPADA|BURUK|BAHAYA)\)", re.I)
_LEVEL_MAP = {"waspada": "alert", "buruk": "severe", "bahaya": "danger"}
_STATE_RE = {
    # "Straits of Melaka" is a sea area, not the state
    code: re.compile(r"(?<!straits of )\b(" + "|".join(re.escape(n) for n in names) + r")\b", re.I)
    for code, names in STATE_NAMES.items()
}


@dataclass(slots=True)
class WeatherWarning:
    """One MET Malaysia warning."""

    title: str
    heading: str
    text: str
    instruction: str | None
    issued: datetime | None
    valid_from: datetime | None
    valid_to: datetime | None
    level: str  # warning / alert / severe / danger
    marine: bool
    states: list[str]  # state codes named in the text

    def as_dict(self) -> dict:
        # API times are Malaysia time with no offset: say so, so nothing reads them as UTC.
        iso = lambda d: d.replace(tzinfo=_MYT).isoformat() if d else None  # noqa: E731
        return {
            "title": self.title,
            "heading": self.heading,
            "level": self.level,
            "sea": self.marine,
            "issued": iso(self.issued),
            "valid_from": iso(self.valid_from),
            "valid_to": iso(self.valid_to),
            "text": self.text,
            "instruction": self.instruction,
        }


def _ts(text: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


def parse_warnings(items: list[dict], now: datetime) -> list[WeatherWarning]:
    """Keep warnings still in force (or starting later), newest issue per text.

    Times from the API are Malaysia time without an offset; `now` must be too.
    """
    seen: dict[tuple[str, str], WeatherWarning] = {}
    for it in items:
        issue = it.get("warning_issue") or {}
        title = (issue.get("title_en") or "").strip()
        text = (it.get("text_en") or "").strip()
        valid_to = _ts(it.get("valid_to"))
        if not text or valid_to is None or valid_to < now:  # "No Advisory" has no validity
            continue
        heading = (it.get("heading_en") or title).strip()
        m = _LEVEL.search(heading) or _LEVEL.search(it.get("heading_bm") or "")
        level = _LEVEL_MAP.get(m.group(1).lower(), m.group(1).lower()) if m else "warning"
        w = WeatherWarning(
            title=title,
            heading=heading,
            text=text,
            instruction=(it.get("instruction_en") or None),
            issued=_ts(issue.get("issued")),
            valid_from=_ts(it.get("valid_from")),
            valid_to=valid_to,
            level=level,
            marine="seas" in title.lower() or text.upper().startswith("SECTION A"),
            states=[c for c, rx in _STATE_RE.items() if rx.search(f"{heading} {text}")],
        )
        # The same bulletin is often listed twice with different validity: keep the longest.
        k = (title, text)
        if k not in seen or (seen[k].valid_to or now) < valid_to:
            seen[k] = w
    return sorted(
        seen.values(),
        key=lambda w: (WARN_ORDER.index(w.level), w.issued or now),
        reverse=True,
    )


WARN_ORDER = ["warning", "alert", "severe", "danger"]


async def fetch_warnings(session: aiohttp.ClientSession, now: datetime) -> list[WeatherWarning]:
    """Warnings issued in the last 7 days that are still in force."""
    params = {
        "timestamp_start": f"{(now - timedelta(days=7)):%Y-%m-%d %H:%M:%S}@warning_issue__issued",
        "limit": "200",
    }
    try:
        async with asyncio.timeout(30):
            resp = await session.get(
                WEATHER_URL, params=params, headers={"User-Agent": "HomeAssistant-Infobanjir"}
            )
            resp.raise_for_status()
            data = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise InfobanjirError(f"Cannot reach MET Malaysia warnings: {err}") from err
    items = data.get("data", []) if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise InfobanjirError("Unexpected weather warning response")
    return parse_warnings(items, now)
