"""Render both example dashboard cards against a live setup."""
from pathlib import Path

import yaml
from homeassistant.helpers.template import Template

from .test_flow import _setup


async def test_cards_render(hass, aioclient_mock):
    await hass.config.async_set_time_zone("Asia/Kuala_Lumpur")
    await _setup(hass, aioclient_mock)
    river, rain, warn = list(yaml.safe_load_all((Path(__file__).parents[1] / "examples/dashboard-card.yaml").read_text()))
    out = Template(river["content"], hass).async_render(parse_result=False)
    print(out)
    assert "1 of 4 stations above normal" in out
    assert out.index("🟡") < out.index("🟢")
    assert "| 🟡 | Sg. Sarang Buaya di Kg. Parit Tengah<br><sub>Muar, Johor · 10:00</sub> | **2.84 m** | 4.0 m |" in out

    out = Template(rain["content"], hass).async_render(parse_result=False)
    print(out)
    assert "Raining now at 2 of 3 stations." in out
    assert out.index("🟧") < out.index("🟦") < out.index("⬜")
    assert "| 🟧 | Parit Jawa<br><sub>Muar, Johor · 10:15</sub> | **35.0 mm** | 48.0 mm |" in out

    out = Template(warn["content"], hass).async_render(parse_result=False)
    print(out)
    assert out.count("<ha-alert") == 1
    assert 'alert-type="warning" title="Continuous Rain Warning (Alert)"' in out
    assert "Until Mon 21 Dec, 23:59 · MET Malaysia" in out


async def test_card_is_served_and_loaded(hass, aioclient_mock, hass_client):
    """The integration serves its card and asks the frontend to load it."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    await _setup(hass, aioclient_mock)
    # frontend comes up after us here: the card must still get registered
    from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, UrlManager
    from homeassistant.const import EVENT_COMPONENT_LOADED

    hass.data[DATA_EXTRA_MODULE_URL] = UrlManager(lambda *a: None, [])
    hass.config.components.add("frontend")
    hass.bus.async_fire(EVENT_COMPONENT_LOADED, {"component": "frontend"})
    await hass.async_block_till_done()

    urls = list(hass.data[DATA_EXTRA_MODULE_URL].urls)
    print(urls)
    assert len(urls) == 1
    assert urls[0].startswith("/infobanjir/infobanjir-card.js?v=1.0.1-")
    client = await hass_client()
    resp = await client.get("/infobanjir/infobanjir-card.js")
    assert resp.status == 200
    body = await resp.text()
    assert 'customElements.define("infobanjir-card"' in body
