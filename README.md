# Public Infobanjir for Home Assistant

Malaysia's river levels, rainfall and weather warnings in Home Assistant, with a dashboard card included.

<p align="center">
  <img src="docs/card.png" width="800" alt="The Infobanjir card in light and dark themes, showing a thunderstorm warning, river levels with a 7-day graph, and rainfall">
</p>

- **River levels** for stations in every state that publishes them, with their Alert, Warning and Danger levels
- **7-day graph** for each river, with those levels marked
- **Rainfall** today and in the last hour
- **MET Malaysia weather warnings** for your states
- Updates every 15 minutes. No account or API key needed

> [!IMPORTANT]
> This is not an official JPS or MET Malaysia product, and readings can be late or missing. In an emergency, follow official warnings.

## Install

Needs Home Assistant 2026.2 or newer.

### HACS

1. In HACS, open **⋮ → Custom repositories**.
2. Add `https://github.com/feiming/ha-infobanjir` with the type **Integration**.
3. Install **Public Infobanjir** and restart Home Assistant.

### Manual

Copy `custom_components/infobanjir` into your `/config/custom_components/` folder and restart Home Assistant.

## Set up

1. Go to **Settings → Devices & services → Add integration** and choose **Public Infobanjir**.
2. Pick one or more states.
3. Pick what to follow, in any mix:
   - **Rivers** (every station on that river) or single river stations
   - **Rainfall districts** (every gauge in the district) or single rain gauges
   - **Weather warnings**, on by default. Sea warnings are optional

Start small: a whole state can create hundreds of sensors. Use **Configure** to change your choices later, or add the integration again for a separate group, such as "Home" and "Kampung".

## Dashboard card

The card comes with the integration, so there is nothing else to download. Refresh your browser after adding the integration, then edit a dashboard, choose **Add card** and search for **Infobanjir**. Or choose **Manual** and paste:

```yaml
type: custom:infobanjir-card
```

Rivers above normal and the heaviest rain are listed first. Tap a river for its past 7 days, or tap a rain gauge or warning for its details.

| Option | Default | What it does |
|---|---|---|
| `title` | `Infobanjir` | Card title. Use `""` to hide it |
| `show_warnings` | `true` | Show weather warnings |
| `show_rivers` | `true` | Show river levels |
| `show_rain` | `true` | Show rainfall |
| `only_alerts` | `false` | Hide rivers at normal level and gauges with no rain |
| `max_rows` | `8` | Rows in each section before **Show all** |
| `entry_id` | all groups | Show one group only. Easiest to set in the visual editor |

**Card missing, or "Custom element doesn't exist"?** Refresh fully with Ctrl+Shift+R (Cmd+Shift+R on a Mac), or close and reopen the Home Assistant app.

## Sensors

Names start with `sensor.infobanjir_`, then the district and station, so they list together. For example, `sensor.infobanjir_segamat_sg_muar_di_buloh_kasap_water_level`.

**Each river station**

| Ends with | Example | Notes |
|---|---|---|
| `_water_level` | `6.28 m` | Attributes include the thresholds, district, river and time of the last reading |
| `_status` | `normal` | `normal`, `alert`, `warning`, `danger` or `offline` |
| `_alert_level`, `_warning_level`, `_danger_level` | `7.92 m` | The station's thresholds, for use in history graphs |

**Each rain gauge**

| Ends with | Example | Notes |
|---|---|---|
| `_rainfall_today` | `48.0 mm` | Since midnight. Attributes include the previous 6 days |
| `_rainfall_last_hour` | `35.0 mm` | |
| `_rain_intensity` | `heavy` | `none`, `light` (up to 10 mm), `moderate` (up to 30), `heavy` (up to 60), `very_heavy` or `offline` |

**Each group**, named after its states, such as `sensor.infobanjir_johor_weather_warning`

| Ends with | Example | Notes |
|---|---|---|
| `_stations_above_normal` | `1` | How many rivers are above normal, with a list of them |
| `_heaviest_rain_last_hour` | `35.0 mm` | With a list of where it is raining |
| `_weather_warning` | `alert` | Highest warning in force: `none`, `warning`, `alert`, `severe` or `danger`. Attributes include the full text |

### History graph with thresholds

Home Assistant's own graph only shows what it has recorded since you added the sensors:

```yaml
type: history-graph
title: Sg. Muar di Buloh Kasap
hours_to_show: 24
entities:
  - entity: sensor.infobanjir_segamat_sg_muar_di_buloh_kasap_water_level
    name: Water level
  - entity: sensor.infobanjir_segamat_sg_muar_di_buloh_kasap_alert_level
    name: Alert
  - entity: sensor.infobanjir_segamat_sg_muar_di_buloh_kasap_warning_level
    name: Warning
  - entity: sensor.infobanjir_segamat_sg_muar_di_buloh_kasap_danger_level
    name: Danger
```

## Automations

Replace the sensor names and `notify.mobile_app_your_phone` with your own.

<details>
<summary><b>River reaches Warning or Danger</b></summary>

```yaml
alias: River level warning
triggers:
  - trigger: state
    entity_id:
      - sensor.infobanjir_segamat_sg_muar_di_buloh_kasap_status
    to: [warning, danger]
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "⚠️ {{ state_attr(trigger.entity_id, 'friendly_name') }}"
      message: >
        Now {{ trigger.to_state.state | upper }}.
        Level {{ states(trigger.entity_id | replace('_status', '_water_level')) }} m
        (danger at {{ states(trigger.entity_id | replace('_status', '_danger_level')) }} m).
```

</details>

<details>
<summary><b>Heavy rain upstream</b></summary>

```yaml
alias: Heavy rain upstream
triggers:
  - trigger: state
    entity_id: sensor.infobanjir_segamat_buloh_kasap_rain_intensity
    to: [heavy, very_heavy]
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "🌧️ Heavy rain at Buloh Kasap"
      message: "{{ states('sensor.infobanjir_segamat_buloh_kasap_rainfall_last_hour') }} mm in the last hour."
```

</details>

<details>
<summary><b>New MET Malaysia warning</b></summary>

```yaml
alias: MET Malaysia warning
triggers:
  - trigger: state
    entity_id: sensor.infobanjir_johor_weather_warning
    to: [warning, alert, severe, danger]
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "⚠️ {{ state_attr(trigger.entity_id, 'warnings')[0].title }}"
      message: "{{ state_attr(trigger.entity_id, 'warnings')[0].text }}"
```

</details>

## Good to know

- **No official API:** river and rain data are read from the tables on the Public Infobanjir site, so a redesign of the site could break the integration.
- **Missing data:** some stations have few or no past readings, so their 7-day graph can be empty. Putrajaya had no river stations when checked in December 2026.
- **Matching warnings to states:** the warning feed has no state field, so warnings are matched by the state names in their text.
- **Warning levels:** continuous rain warnings carry a level (Alert, Severe or Danger). Others, including sea warnings of any category, show as plain Warning.

## Data sources

- River levels and rainfall: [Public Infobanjir](https://publicinfobanjir.water.gov.my/), Department of Irrigation and Drainage Malaysia (JPS)
- Weather warnings: MET Malaysia through [data.gov.my](https://developer.data.gov.my/realtime-api/weather) (CC BY 4.0)

## License

[GPL-2.0](LICENSE)
