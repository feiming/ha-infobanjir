"""Quirks seen on the live site on 22 Dec 2026."""
from custom_components.infobanjir.api import parse, parse_rain


def _level(sid, graph, name):
    return (
        f"<tr  class='item'><td data-th='No'>1</td><td data-th='Station ID'>{sid}</td>"
        f"<td data-th='Station Name'>{name}</td><td data-th='wl'>"
        f"<a href='/index.php/wl-graph/?stationid={graph}'>1.0</a></td></tr></tr>"
    )


def test_blank_and_shared_station_ids_are_kept():
    page = _level("", "1", "A") + _level("", "2", "B") + _level("X", "3", "C") + _level("X", "4", "D")
    assert [s.name for s in parse("SEL", page).values()] == ["A", "B", "C", "D"]


def test_rain_rows_without_tr_and_missing_readings():
    days = "".join(f"<th>{d}/12/2026</th>" for d in range(16, 23))
    row = (
        "</tr></tr><td data-th='No'>{n}</td><td data-th='Station ID'></td><td>G{n}</td><td>D</td>"
        "<td>22/12/2026 11:00:00</td><td>-9999</td>" + "<td>2.0</td>" * 5
        + "<td><a href='/index.php/rf-graph/?stationid={n}'>3.0</a></td><td>1.0</a></td>"
    )
    got = list(parse_rain("SEL", f"<tr>{days}</tr><tr>" + row.format(n=1) + row.format(n=2)).values())
    assert [s.name for s in got] == ["G1", "G2"]
    assert got[0].daily["2026-12-16"] is None
    assert got[0].last_hour == 1.0
