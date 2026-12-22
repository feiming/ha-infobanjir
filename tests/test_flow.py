"""End-to-end tests: config flow, sensors, options flow, against real site rows."""
from pathlib import Path

import aiohttp
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.infobanjir.const import DATA_URL, DOMAIN, RAIN_URL, WEATHER_URL

FIX = Path(__file__).parent / "fixtures"


def mock_site(aioclient_mock, fail=False):
    for st in ("SRK",):  # not in fixtures: JPS feeds fail for it
        aioclient_mock.get(DATA_URL, params={"state": st, "district": "ALL", "station": "ALL", "lang": "en"}, exc=aiohttp.ClientError())
        aioclient_mock.get(RAIN_URL, params={"state": st, "district": "ALL", "station": "ALL", "language": "1", "loginStatus": "0"}, exc=aiohttp.ClientError())
    if fail:
        aioclient_mock.get(WEATHER_URL, exc=aiohttp.ClientError())
    else:
        aioclient_mock.get(WEATHER_URL, text=(FIX / "warnings.json").read_text())
    for st in ("JHR", "WLH"):
        params = {"state": st, "district": "ALL", "station": "ALL", "lang": "en"}
        rparams = {"state": st, "district": "ALL", "station": "ALL", "language": "1", "loginStatus": "0"}
        if fail:
            aioclient_mock.get(DATA_URL, params=params, exc=aiohttp.ClientError())
            aioclient_mock.get(RAIN_URL, params=rparams, exc=aiohttp.ClientError())
            continue
        aioclient_mock.get(DATA_URL, params=params, text=(FIX / f"{st}.html").read_text())
        if st == "JHR":
            aioclient_mock.get(RAIN_URL, params=rparams, text=(FIX / "JHR_rain.html").read_text())
        else:  # KL rainfall feed down: water level must still work
            aioclient_mock.get(RAIN_URL, params=rparams, exc=aiohttp.ClientError())


async def _setup(hass, aioclient_mock):
    mock_site(aioclient_mock)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "user"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"states": ["WLH", "JHR"]})
    assert r["step_id"] == "locations"
    # labels show the state when several are chosen
    schema = r["data_schema"].schema
    basin_sel = next(v for k, v in schema.items() if k == "basins")
    labels = [o["label"] for o in basin_sel.config["options"]]
    assert "Sungai Klang (WPKL) (W.P. Kuala Lumpur) · 3 stations" in labels, labels
    # nothing chosen (warnings switched off too) -> error
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"weather_warnings": False})
    assert r["errors"] == {"base": "nothing_selected"}
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"],
        {
            "basins": ["WLH|Sungai Klang (WPKL)"],
            "stations": ["JHR_26121"],
            "rain_districts": ["JHR|Muar"],
            "rain_stations": ["JHR_rf_ldgsgsegamat"],
            "weather_warnings": True,
        },
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    assert r["title"] == "Infobanjir – W.P. Kuala Lumpur, Johor"
    await hass.async_block_till_done()
    return r["result"]


async def test_full_flow_and_sensors(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    ids = sorted(s.entity_id for s in hass.states.async_all("sensor"))
    print("\n".join(ids))
    assert len(ids) == (4 * 5 + 1) + (3 * 3 + 1) + 1

    lvl = hass.states.get("sensor.infobanjir_muar_sg_sarang_buaya_di_kg_parit_tengah_water_level")
    assert lvl.state == "2.84"
    assert lvl.attributes["unit_of_measurement"] == "m"
    assert lvl.attributes["alert_level"] == 2.0
    assert lvl.attributes["status"] == "alert"
    assert lvl.attributes["state"] == "Johor"
    assert lvl.attributes["last_reading"] == "2026-12-20T10:00:00+08:00"
    assert hass.states.get("sensor.infobanjir_muar_sg_sarang_buaya_di_kg_parit_tengah_status").state == "alert"
    assert hass.states.get("sensor.infobanjir_gombak_wpkl_empangan_klang_gates_status").state == "normal"

    for which in ("alert", "warning", "danger"):
        st = hass.states.get(f"sensor.infobanjir_muar_sg_sarang_buaya_di_kg_parit_tengah_{which}_level")
        assert float(st.state) == lvl.attributes[f"{which}_level"]
        assert st.attributes["unit_of_measurement"] == "m"

    summ = hass.states.get("sensor.infobanjir_w_p_kuala_lumpur_johor_stations_above_normal")
    assert summ.state == "1"
    assert summ.attributes["monitored"] == 4
    print(summ.attributes)

    # rainfall
    today = hass.states.get("sensor.infobanjir_muar_parit_jawa_rainfall_today")
    assert today.state == "48.0"
    assert today.attributes["unit_of_measurement"] == "mm"
    assert today.attributes["daily"]["2026-12-19"] == 31.0
    assert today.attributes["last_7_days_total"] == 86.0
    assert hass.states.get("sensor.infobanjir_muar_parit_jawa_rainfall_last_hour").state == "35.0"
    assert hass.states.get("sensor.infobanjir_muar_parit_jawa_rain_intensity").state == "heavy"
    assert hass.states.get("sensor.infobanjir_muar_felda_maokil_rain_intensity").state == "light"
    assert hass.states.get("sensor.infobanjir_segamat_ladang_sg_gemas_rain_intensity").state == "none"
    mx = hass.states.get("sensor.infobanjir_w_p_kuala_lumpur_johor_heaviest_rain_last_hour")
    assert mx.state == "35.0"
    assert mx.attributes["monitored"] == 3
    assert mx.attributes["raining_now"][0].startswith("Parit Jawa (Muar): 35.0 mm/h – heavy")
    print(mx.attributes)

    # MET warnings: Johor continuous rain (Alert); sea warning hidden by default; Sarawak not chosen
    ww = hass.states.get("sensor.infobanjir_w_p_kuala_lumpur_johor_weather_warning")
    print(ww.state, ww.attributes)
    assert ww.state == "alert"
    assert ww.attributes["count"] == 1
    assert ww.attributes["summary"] == ["CONTINUOUS RAIN WARNING (ALERT) – Johor until Mon 21 Dec 23:59"]
    assert ww.attributes["warnings"][0]["in_force_now"] is True
    assert ww.attributes["warnings"][0]["valid_to"] == "2026-12-21T23:59:59+08:00"
    # the warning API was asked only for recent bulletins
    url = next(str(c[1]) for c in aioclient_mock.mock_calls if "weather/warning" in str(c[1]))
    assert "warning_issue__issued" in url and "2026-12-13" in url, url


async def test_cannot_connect(hass: HomeAssistant, aioclient_mock) -> None:
    mock_site(aioclient_mock, fail=True)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"states": ["JHR"]})
    assert r["step_id"] == "locations"
    assert r["errors"] == {"base": "stations_unavailable"}


async def test_options_change_removes_old(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert r["step_id"] == "init"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"states": ["JHR"]})
    assert r["step_id"] == "locations"
    # defaults carry over: previously chosen rain district is pre-ticked
    sch = r["data_schema"].schema
    assert next(k for k in sch if k == "rain_districts").default() == ["JHR|Muar"]
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"basins": ["JHR|Sungai Kesang (Johor)"], "stations": [], "rain_districts": [], "rain_stations": ["JHR_rf_1832001"]}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.title == "Infobanjir – Johor"
    reg = er.async_get(hass)
    ents = sorted(e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id))
    print(ents)
    assert len(ents) == (2 * 5 + 1) + (1 * 3 + 1) + 1  # rivers, rain gauge, weather warning
    assert hass.states.get("sensor.infobanjir_tangkak_sg_tangkak_di_kg_seri_ma_amor_status").state == "alert"
    assert hass.states.get("sensor.infobanjir_gombak_wpkl_empangan_klang_gates_water_level") is None


async def test_rain_only(hass: HomeAssistant, aioclient_mock) -> None:
    """Someone who only wants rainfall gets no river sensors and no river polling."""
    mock_site(aioclient_mock)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"states": ["JHR"]})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"rain_districts": ["JHR|Segamat"]})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    ids = sorted(s.entity_id for s in hass.states.async_all("sensor"))
    print(ids)
    assert len(ids) == 2 * 3 + 1 + 1
    assert not any("water_level" in i or "above_normal" in i for i in ids)


async def test_warnings_only_with_sea(hass: HomeAssistant, aioclient_mock, freezer) -> None:
    """Warnings alone are a valid setup; sea warnings can be included; expired ones drop off."""
    mock_site(aioclient_mock)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"states": ["SRK"]})
    # Sarawak isn't in the fixtures, so both station feeds fail: the form still offers warnings
    assert r["type"] is FlowResultType.FORM, r
    assert r["errors"] == {"base": "stations_unavailable"}
    assert set(r["data_schema"].schema) == {"weather_warnings", "sea_warnings"}
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"weather_warnings": True, "sea_warnings": True}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    ids = [s.entity_id for s in hass.states.async_all("sensor")]
    assert ids == ["sensor.infobanjir_sarawak_weather_warning"], ids
    ww = hass.states.get(ids[0])
    assert ww.state == "warning"
    assert ww.attributes["count"] == 2  # Sarawak thunderstorms + sea warning

    # 16:00: the 15:00 thunderstorm warning has expired, sea warning remains
    freezer.move_to("2026-12-20 08:00:00+00:00")
    from homeassistant.helpers.entity_component import async_update_entity
    await async_update_entity(hass, ids[0])
    ww = hass.states.get(ids[0])
    assert ww.attributes["count"] == 1
    assert ww.attributes["warnings"][0]["sea"] is True


async def test_nothing_selected_without_warnings(hass: HomeAssistant, aioclient_mock) -> None:
    mock_site(aioclient_mock)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"states": ["JHR"]})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"weather_warnings": False})
    assert r["errors"] == {"base": "nothing_selected"}


async def test_history_for_graph(hass: HomeAssistant, aioclient_mock, hass_ws_client) -> None:
    """The card can ask for a river's past readings; empty slots are dropped; repeats are cached."""
    from custom_components.infobanjir.const import HISTORY_URL
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    await _setup(hass, aioclient_mock)
    aioclient_mock.get(
        HISTORY_URL,
        json={"values": [
            {"dt": "15/12/2026 00:00", "clean": "-9999"},
            {"dt": "15/12/2026 01:00", "clean": "6.35"},
        ]},
    )
    client = await hass_ws_client(hass)
    level = "sensor.infobanjir_muar_sg_sarang_buaya_di_kg_parit_tengah_water_level"
    for _ in range(2):
        await client.send_json_auto_id({"type": "infobanjir/history", "entity_id": level})
        msg = await client.receive_json()
        assert msg["result"] == {"points": [[1797267600000, 6.35]]}, msg
    assert sum("getwaterlevellast7days" in str(c[1]) for c in aioclient_mock.mock_calls) == 1
    await client.send_json_auto_id({"type": "infobanjir/history", "entity_id": level.replace("water_level", "status")})
    assert not (await client.receive_json())["success"]
