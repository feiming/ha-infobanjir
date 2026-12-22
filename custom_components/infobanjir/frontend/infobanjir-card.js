/*
 * Infobanjir card — river levels, rainfall and MET Malaysia weather warnings.
 * Shipped with the Public Infobanjir integration, which loads this file into
 * Home Assistant automatically. Plain web component: no build step, no imports.
 */
const CARD_VERSION = "1.0.0";

const STATUS_ORDER = ["danger", "warning", "alert", "normal", "offline"];
const STATUS_COLOR = {
  danger: "var(--error-color, #db4437)",
  warning: "var(--warning-color, #ff9800)",
  alert: "#f4c430",
  normal: "var(--success-color, #43a047)",
  offline: "var(--disabled-text-color, #9e9e9e)",
};
const STATUS_LABEL = { danger: "Danger", warning: "Warning", alert: "Alert", normal: "Normal", offline: "Offline" };

const RAIN_ORDER = ["very_heavy", "heavy", "moderate", "light", "none", "offline"];
const RAIN_COLOR = {
  very_heavy: "#c62828",
  heavy: "#ef6c00",
  moderate: "#f9a825",
  light: "#1e88e5",
  none: "var(--disabled-text-color, #bdbdbd)",
  offline: "var(--disabled-text-color, #9e9e9e)",
};
const RAIN_LABEL = { very_heavy: "Very heavy", heavy: "Heavy", moderate: "Moderate", light: "Light", none: "No rain", offline: "Offline" };

const WARN_ORDER = ["danger", "severe", "alert", "warning"];
const WARN_COLOR = {
  danger: "var(--error-color, #db4437)",
  severe: "var(--error-color, #db4437)",
  alert: "var(--warning-color, #ff9800)",
  warning: "var(--warning-color, #ff9800)",
};

// Badges on yellow need dark text to stay readable.
const badgeText = (color) => (color === "#f4c430" || color === "#f9a825" ? "#212121" : "#fff");

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const num = (v) => {
  const n = parseFloat(v);
  return Number.isFinite(n) ? n : null;
};

/** Collect this integration's entities from the frontend registries, grouped by kind. */
export function collect(hass, entryId) {
  const out = { level: [], rain: [], warn: [], groups: [] };
  const ents = hass.entities || {};
  const devs = hass.devices || {};
  const byDevice = {};
  for (const e of Object.values(ents)) {
    if (e.platform !== "infobanjir") continue;
    const dev = devs[e.device_id];
    if (entryId && !(dev?.config_entries || []).includes(entryId)) continue;
    (byDevice[e.device_id] ||= {})[e.translation_key] = e.entity_id;
    if (["above_normal", "max_rain_1h", "weather_warning"].includes(e.translation_key) && dev) {
      if (!out.groups.find((g) => g.id === dev.id)) out.groups.push({ id: dev.id, entry: (dev.config_entries || [])[0], name: dev.name_by_user || dev.name });
    }
  }
  for (const [devId, keys] of Object.entries(byDevice)) {
    const dev = devs[devId] || {};
    const name = (dev.name_by_user || dev.name || "").replace(/ rain gauge$/, "");
    if (keys.water_level) {
      const st = hass.states[keys.water_level];
      if (!st) continue;
      const a = st.attributes;
      out.level.push({
        entity: keys.water_level,
        name: name || a.friendly_name,
        status: hass.states[keys.status]?.state || a.status || "offline",
        level: num(st.state),
        normal: num(a.normal_level),
        alert: num(a.alert_level),
        warning: num(a.warning_level),
        danger: num(a.danger_level),
        district: a.district,
        state: a.state,
        river: a.river_basin,
        time: a.last_reading,
      });
    }
    if (keys.rain_today) {
      const st = hass.states[keys.rain_today];
      if (!st) continue;
      const a = st.attributes;
      out.rain.push({
        entity: keys.rain_last_hour || keys.rain_today,
        name: name || a.friendly_name,
        intensity: hass.states[keys.rain_intensity]?.state || a.intensity || "offline",
        hour: num(hass.states[keys.rain_last_hour]?.state),
        today: num(st.state),
        week: num(a.last_7_days_total),
        district: a.district,
        state: a.state,
        time: a.last_reading,
      });
    }
    if (keys.weather_warning) {
      const st = hass.states[keys.weather_warning];
      for (const w of st?.attributes?.warnings || []) {
        if (!out.warn.find((x) => x.title === w.title && x.text === w.text)) out.warn.push({ ...w, entity: keys.weather_warning });
      }
    }
  }
  out.level.sort((a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) || a.name.localeCompare(b.name));
  out.rain.sort(
    (a, b) => RAIN_ORDER.indexOf(a.intensity) - RAIN_ORDER.indexOf(b.intensity) || (b.hour ?? -1) - (a.hour ?? -1) || a.name.localeCompare(b.name)
  );
  out.warn.sort((a, b) => WARN_ORDER.indexOf(a.level) - WARN_ORDER.indexOf(b.level));
  return out;
}

function fmtTime(iso, hass) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return "";
  const tz = hass?.config?.time_zone;
  const opts = { hour: "2-digit", minute: "2-digit", hour12: false, ...(tz ? { timeZone: tz } : {}) };
  return d.toLocaleTimeString(hass?.locale?.language || "en-GB", opts);
}

function fmtUntil(iso, hass) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return "";
  const tz = hass?.config?.time_zone;
  return d.toLocaleString(hass?.locale?.language || "en-GB", {
    weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false,
    ...(tz ? { timeZone: tz } : {}),
  });
}

function where(r, multiState, hass) {
  const place = multiState ? [r.district, r.state].filter(Boolean).join(", ") : r.district || "";
  const t = r.time ? fmtTime(r.time, hass) : "";
  return esc([t, place].filter(Boolean).join(" · ")); // time first: a long place name truncates, not the time
}

/** "Alert 7.60 · Warning 8.70 · Danger 9.80 m", each with its colour. */
function levels(r) {
  const known = ["alert", "warning", "danger"].filter((k) => r[k] != null);
  if (!known.length) return "";
  return `<div class="lvls">${known
    .map((k) => `<span><i style="background:${STATUS_COLOR[k]}"></i>${STATUS_LABEL[k]} ${r[k].toFixed(2)} m</span>`)
    .join("")}</div>`;
}

/** Where the level sits between normal (0%) and danger (100%), for the small bar. */
function fill(r) {
  if (r.level == null || r.danger == null) return null;
  const lo = r.normal != null && r.normal < r.danger ? r.normal : r.danger - 3;
  return Math.max(0, Math.min(100, ((r.level - lo) / (r.danger - lo)) * 100));
}

/** SVG of the past 7 days with a line for each warning level. Hover or drag to read values. */
const G = { w: 400, h: 210, l: 34, r: 68, t: 10, b: 24 };

function scale(points, r) {
  const lines = [["alert", r.alert], ["warning", r.warning], ["danger", r.danger]].filter(([, v]) => v != null);
  const ys = [...points.map((p) => p[1]), ...lines.map(([, v]) => v)];
  let lo = Math.min(...ys);
  let hi = Math.max(...ys);
  const pad = (hi - lo || 1) * 0.08;
  lo -= pad;
  hi += pad;
  const t0 = points[0][0];
  const t1 = Math.max(points[points.length - 1][0], t0 + 1);
  return {
    lines, lo, hi, t0, t1,
    x: (t) => G.l + ((t - t0) / (t1 - t0)) * (G.w - G.l - G.r),
    y: (v) => G.t + ((hi - v) / (hi - lo)) * (G.h - G.t - G.b),
  };
}

function graphSvg(points, r, hass) {
  const s = scale(points, r);
  const right = G.w - G.r;
  const out = [];
  for (let i = 0; i <= 4; i++) {
    const v = s.lo + ((s.hi - s.lo) * i) / 4;
    out.push(`<line class="grid" x1="${G.l}" x2="${right}" y1="${s.y(v).toFixed(1)}" y2="${s.y(v).toFixed(1)}"/>`);
    out.push(`<text class="ax" x="${G.l - 6}" y="${(s.y(v) + 4).toFixed(1)}" text-anchor="end">${v.toFixed(1)}</text>`);
  }
  // one label per day, at midnight Malaysia time (UTC+8, no daylight saving)
  const day = 86400000;
  const off = 8 * 3600000;
  for (let t = Math.ceil((s.t0 + off) / day) * day - off; t <= s.t1; t += day) {
    const x = s.x(t).toFixed(1);
    out.push(`<line class="grid" x1="${x}" x2="${x}" y1="${G.t}" y2="${G.h - G.b}"/>`);
    const label = new Date(t).toLocaleDateString(hass?.locale?.language || "en-GB", { weekday: "short", timeZone: "Asia/Kuala_Lumpur" });
    if (s.x(t) < right - 12 && s.x(t) > G.l + 12) out.push(`<text class="ax" x="${x}" y="${G.h - 8}" text-anchor="middle">${esc(label)}</text>`);
  }
  // keep the level names readable when two levels are close together
  let last = Infinity;
  for (const [k, v] of s.lines) {
    const y = s.y(v);
    const ty = Math.min(y + 4, last - 14);
    last = ty;
    out.push(`<line x1="${G.l}" x2="${right}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" style="stroke:${STATUS_COLOR[k]}" stroke-width="1.5" stroke-dasharray="6 4"/>`);
    out.push(`<text class="lv" x="${right + 6}" y="${ty.toFixed(1)}"><tspan style="fill:${STATUS_COLOR[k]}">●</tspan> ${STATUS_LABEL[k]}</text>`);
  }
  // break the line where the station sent nothing for over 6 hours
  let d = "";
  points.forEach((p, i) => {
    const gap = i === 0 || p[0] - points[i - 1][0] > 6 * 3600000;
    d += `${gap ? "M" : "L"}${s.x(p[0]).toFixed(1)} ${s.y(p[1]).toFixed(1)}`;
  });
  out.push(`<path class="lvl" d="${d}"/>`);
  out.push(`<g class="cur" style="display:none"><line y1="${G.t}" y2="${G.h - G.b}"/><circle r="4"/></g>`);
  return `<svg viewBox="0 0 ${G.w} ${G.h}" role="img" aria-label="Water level, past 7 days">${out.join("")}</svg>`;
}

const STYLE = `
  :host { display: block; }
  ha-card { padding: 12px 0 8px; }
  .title { font-size: 1.25em; font-weight: 500; padding: 0 16px 8px; display: flex; align-items: center; gap: 8px; }
  .section { padding: 4px 16px 8px; }
  .shead { display: flex; justify-content: space-between; align-items: baseline; margin: 6px 0 4px;
           color: var(--secondary-text-color); font-size: 0.85em; text-transform: uppercase; letter-spacing: .04em; }
  .warn { border-left: 4px solid; border-radius: 6px; padding: 8px 10px; margin: 6px 0;
          background: color-mix(in srgb, currentColor 8%, transparent); cursor: pointer; }
  .warn .wt { font-weight: 600; }
  .warn .wx { color: var(--primary-text-color); font-size: .92em; margin-top: 2px; line-height: 1.35; }
  .warn .wu { color: var(--secondary-text-color); font-size: .8em; margin-top: 4px; }
  .ok { color: var(--success-color, #43a047); font-size: .92em; padding: 4px 0; }
  .row { display: grid; grid-template-columns: 12px 1fr auto; gap: 10px; align-items: center;
         padding: 7px 0; border-top: 1px solid var(--divider-color, #e0e0e0); cursor: pointer; }
  .row:first-of-type { border-top: none; }
  .dot { width: 12px; height: 12px; border-radius: 50%; }
  .name { font-weight: 500; display: flex; align-items: center; gap: 6px; min-width: 0; }
  .name .n { overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; line-height: 1.25; }
  .sub { color: var(--secondary-text-color); font-size: .8em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .val { text-align: right; font-variant-numeric: tabular-nums; }
  .val b { font-size: 1.05em; }
  .val .sub { text-align: right; }
  .lvls { grid-column: 2 / -1; display: flex; flex-wrap: wrap; gap: 2px 12px; margin-top: -5px;
          color: var(--secondary-text-color); font-size: .8em; font-variant-numeric: tabular-nums; }
  .lvls span { white-space: nowrap; }
  .lvls i { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 4px; }
  .bar { height: 4px; border-radius: 2px; background: var(--divider-color, #e0e0e0); margin-top: 4px; overflow: hidden; }
  .bar i { display: block; height: 100%; border-radius: 2px; }
  .badge { flex: none; font-size: .75em; padding: 1px 6px; border-radius: 8px; color: #fff; }
  .empty { color: var(--secondary-text-color); font-size: .92em; padding: 4px 0; }
  .graph { padding: 2px 0 10px; }
  .graph svg { display: block; width: 100%; height: auto; touch-action: pan-y; }
  .graph .grid { stroke: var(--divider-color, #e0e0e0); stroke-width: 1; }
  .graph .ax { fill: var(--secondary-text-color); font-size: 11px; }
  .graph .lv { fill: var(--primary-text-color); font-size: 12px; }
  .graph .lvl { fill: none; stroke: var(--primary-color, #03a9f4); stroke-width: 2; stroke-linejoin: round; }
  .graph .cur line { stroke: var(--secondary-text-color); stroke-width: 1; }
  .graph .cur circle { fill: var(--primary-color, #03a9f4); }
  .gfoot { display: flex; justify-content: space-between; gap: 8px; font-size: .85em; color: var(--secondary-text-color); }
  .gfoot a { color: var(--primary-color); cursor: pointer; white-space: nowrap; }
  .more { color: var(--primary-color); font-size: .85em; padding: 6px 0 0; cursor: pointer; }
`;

class InfobanjirCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement("infobanjir-card-editor");
  }

  static getStubConfig() {
    return { show_warnings: true, show_rivers: true, show_rain: true };
  }

  setConfig(config) {
    this._config = {
      title: "Infobanjir",
      show_warnings: true,
      show_rivers: true,
      show_rain: true,
      only_alerts: false,
      max_rows: 8,
      ...(config || {}),
    };
    this._expanded = {};
    this._open = null; // river whose graph is showing
    this._history = {}; // entity -> { at, points } | { at, error } | { loading }
    this._sig = null;
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 3 + Math.min(this._config?.max_rows ?? 8, 8);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  _render() {
    const hass = this._hass;
    const cfg = this._config;
    if (!hass || !cfg) return;
    const data = collect(hass, cfg.entry_id);
    const sig = JSON.stringify([data, this._expanded, cfg, this._open, this._history[this._open]]);
    if (sig === this._sig) return; // nothing changed for us
    this._sig = sig;

    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const multi = new Set([...data.level, ...data.rain].map((r) => r.state).filter(Boolean)).size > 1;
    const parts = [];
    if (cfg.title) parts.push(`<div class="title"><ha-icon icon="mdi:waves"></ha-icon>${esc(cfg.title)}</div>`);

    if (!data.level.length && !data.rain.length && !data.warn.length && !data.groups.length) {
      parts.push(`<div class="section empty">No Infobanjir sensors found. Add the Public Infobanjir integration under Settings → Devices &amp; services.</div>`);
    }

    if (cfg.show_warnings && data.groups.some((g) => this._hasWarnSensor(g))) {
      parts.push(`<div class="section">`);
      if (!data.warn.length) {
        parts.push(`<div class="ok">✓ No MET Malaysia weather warnings for your states</div>`);
      }
      for (const w of data.warn) {
        const lvl = w.level !== "warning" ? ` (${w.level[0].toUpperCase()}${w.level.slice(1)})` : "";
        const starts = w.in_force_now ? "" : ` · starts ${esc(fmtUntil(w.valid_from, hass))}`;
        parts.push(
          `<div class="warn" style="color:${WARN_COLOR[w.level] || WARN_COLOR.warning}" data-entity="${esc(w.entity)}">` +
            `<div class="wt">${esc(w.title)}${esc(lvl)}</div>` +
            `<div class="wx">${esc(w.text)}</div>` +
            `<div class="wu">Until ${esc(fmtUntil(w.valid_to, hass))}${starts} · MET Malaysia</div></div>`
        );
      }
      parts.push(`</div>`);
    }

    if (cfg.show_rivers && data.level.length) {
      let rows = data.level;
      const above = rows.filter((r) => ["alert", "warning", "danger"].includes(r.status)).length;
      if (cfg.only_alerts) rows = rows.filter((r) => r.status !== "normal");
      parts.push(`<div class="section"><div class="shead"><span>River level</span><span>${above ? `${above} of ${data.level.length} above normal` : `All ${data.level.length} normal`}</span></div>`);
      if (!rows.length) parts.push(`<div class="empty">All monitored rivers are at normal level.</div>`);
      const shown = this._expanded.level ? rows : rows.slice(0, cfg.max_rows);
      for (const r of shown) {
        const f = fill(r);
        const c = STATUS_COLOR[r.status] || STATUS_COLOR.offline;
        const badge = r.status !== "normal" ? `<span class="badge" style="background:${c};color:${badgeText(c)}">${STATUS_LABEL[r.status] || esc(r.status)}</span>` : "";
        parts.push(
          `<div class="row" data-river="${esc(r.entity)}">` +
            `<div class="dot" style="background:${c}"></div>` +
            `<div style="min-width:0"><div class="name"><span class="n">${esc(r.name)}</span>${badge}</div>` +
            `<div class="sub">${where(r, multi, hass)}</div>` +
            (f == null ? "" : `<div class="bar"><i style="width:${f.toFixed(0)}%;background:${c}"></i></div>`) +
            `</div>` +
            `<div class="val"><b>${r.level == null ? "–" : r.level.toFixed(2) + " m"}</b></div>` +
            `${levels(r)}</div>`
        );
        if (r.entity === this._open) parts.push(this._graph(r));
      }
      if (rows.length > shown.length) parts.push(`<div class="more" data-more="level">Show all ${rows.length}</div>`);
      parts.push(`</div>`);
    }

    if (cfg.show_rain && data.rain.length) {
      let rows = data.rain;
      const wet = rows.filter((r) => !["none", "offline"].includes(r.intensity)).length;
      if (cfg.only_alerts) rows = rows.filter((r) => !["none", "offline"].includes(r.intensity));
      parts.push(`<div class="section"><div class="shead"><span>Rainfall</span><span>${wet ? `Raining at ${wet} of ${data.rain.length}` : `Dry at all ${data.rain.length}`}</span></div>`);
      if (!rows.length) parts.push(`<div class="empty">No rain in the last hour.</div>`);
      const shown = this._expanded.rain ? rows : rows.slice(0, cfg.max_rows);
      for (const r of shown) {
        const c = RAIN_COLOR[r.intensity] || RAIN_COLOR.offline;
        const badge = !["none", "offline"].includes(r.intensity) ? `<span class="badge" style="background:${c};color:${badgeText(c)}">${RAIN_LABEL[r.intensity]}</span>` : "";
        parts.push(
          `<div class="row" data-entity="${esc(r.entity)}">` +
            `<div class="dot" style="background:${c}"></div>` +
            `<div style="min-width:0"><div class="name"><span class="n">${esc(r.name)}</span>${badge}</div>` +
            `<div class="sub">${where(r, multi, hass)}</div></div>` +
            `<div class="val"><b>${r.hour == null ? "–" : r.hour.toFixed(1) + " mm/h"}</b>` +
            `<div class="sub">today ${r.today == null ? "–" : r.today.toFixed(1) + " mm"}</div></div></div>`
        );
      }
      if (rows.length > shown.length) parts.push(`<div class="more" data-more="rain">Show all ${rows.length}</div>`);
      parts.push(`</div>`);
    }

    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${parts.join("")}</ha-card>`;
    this.shadowRoot.querySelectorAll("[data-entity]").forEach((el) =>
      el.addEventListener("click", () => this._moreInfo(el.dataset.entity))
    );
    this.shadowRoot.querySelectorAll("[data-river]").forEach((el) =>
      el.addEventListener("click", () => this._toggle(el.dataset.river))
    );
    const svg = this.shadowRoot.querySelector(".graph svg");
    if (svg) this._hover(svg, data.level.find((r) => r.entity === this._open));
    this.shadowRoot.querySelectorAll("[data-more]").forEach((el) =>
      el.addEventListener("click", () => {
        this._expanded = { ...this._expanded, [el.dataset.more]: true };
        this._render();
      })
    );
  }

  _toggle(entity) {
    this._open = this._open === entity ? null : entity;
    if (this._open) this._load(entity);
    this._render();
  }

  async _load(entity) {
    const have = this._history[entity];
    if (have?.loading || (have?.points && Date.now() - have.at < 600000)) return;
    this._history = { ...this._history, [entity]: { loading: true } };
    let res;
    try {
      const { points } = await this._hass.callWS({ type: "infobanjir/history", entity_id: entity });
      res = { at: Date.now(), points };
    } catch (err) {
      res = { at: Date.now(), error: err?.message || "unknown error" };
    }
    this._history = { ...this._history, [entity]: res };
    this._render();
  }

  _graph(r) {
    const h = this._history[r.entity] || { loading: true };
    let body;
    let note = "Past 7 days";
    if (h.loading) body = `<div class="empty">Loading past water levels…</div>`;
    else if (h.error) body = `<div class="empty">Couldn't load past water levels: ${esc(h.error)}</div>`;
    else if (h.points.length < 2) body = `<div class="empty">The flood site has no past readings for this station.</div>`;
    else {
      body = graphSvg(h.points, r, this._hass);
      const lv = h.points.map((p) => p[1]);
      note = `Past 7 days: ${Math.min(...lv).toFixed(2)}–${Math.max(...lv).toFixed(2)} m`;
    }
    return `<div class="graph">${body}<div class="gfoot"><span class="gnote">${note}</span><a data-entity="${esc(r.entity)}">Home Assistant history</a></div></div>`;
  }

  _hover(svg, r) {
    const pts = this._history[this._open]?.points;
    if (!r || !pts) return;
    const s = scale(pts, r);
    const cur = svg.querySelector(".cur");
    const note = this.shadowRoot.querySelector(".gnote");
    const idle = note.textContent;
    svg.addEventListener("pointermove", (ev) => {
      const box = svg.getBoundingClientRect();
      const px = ((ev.clientX - box.left) / box.width) * G.w;
      const p = pts.reduce((a, b) => (Math.abs(s.x(b[0]) - px) < Math.abs(s.x(a[0]) - px) ? b : a));
      const x = s.x(p[0]);
      cur.style.display = "";
      cur.querySelector("line").setAttribute("x1", x);
      cur.querySelector("line").setAttribute("x2", x);
      cur.querySelector("circle").setAttribute("cx", x);
      cur.querySelector("circle").setAttribute("cy", s.y(p[1]));
      note.textContent = `${fmtUntil(p[0], this._hass)}: ${p[1].toFixed(2)} m`;
    });
    svg.addEventListener("pointerleave", () => {
      cur.style.display = "none";
      note.textContent = idle;
    });
  }

  _hasWarnSensor(group) {
    return Object.values(this._hass.entities || {}).some(
      (e) => e.platform === "infobanjir" && e.device_id === group.id && e.translation_key === "weather_warning"
    );
  }

  _moreInfo(entityId) {
    this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }));
  }
}

class InfobanjirCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _schema() {
    const groups = this._hass ? collect(this._hass).groups : [];
    return [
      { name: "title", selector: { text: {} } },
      {
        name: "entry_id",
        selector: {
          select: {
            mode: "dropdown",
            options: [{ value: "", label: "All Infobanjir groups" }, ...groups.map((g) => ({ value: g.entry, label: g.name }))],
          },
        },
      },
      {
        type: "grid",
        name: "",
        schema: [
          { name: "show_warnings", selector: { boolean: {} } },
          { name: "show_rivers", selector: { boolean: {} } },
          { name: "show_rain", selector: { boolean: {} } },
          { name: "only_alerts", selector: { boolean: {} } },
        ],
      },
      { name: "max_rows", selector: { number: { min: 1, max: 50, mode: "box" } } },
    ];
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (s) =>
        ({
          title: "Title",
          entry_id: "Group",
          show_warnings: "Weather warnings",
          show_rivers: "River levels",
          show_rain: "Rainfall",
          only_alerts: "Only show stations above normal / raining",
          max_rows: "Rows per section before 'Show all'",
        })[s.name] ?? s.name;
      this._form.addEventListener("value-changed", (ev) => {
        const cfg = { ...ev.detail.value };
        if (!cfg.entry_id) delete cfg.entry_id;
        this._config = cfg;
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: cfg }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = this._schema();
    this._form.data = { show_warnings: true, show_rivers: true, show_rain: true, only_alerts: false, max_rows: 8, entry_id: "", title: "Infobanjir", ...this._config };
  }
}

if (!customElements.get("infobanjir-card")) {
  customElements.define("infobanjir-card", InfobanjirCard);
  customElements.define("infobanjir-card-editor", InfobanjirCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "infobanjir-card",
    name: "Infobanjir",
    description: "River levels, rainfall and MET Malaysia weather warnings from your Public Infobanjir stations.",
    preview: true,
    documentationURL: "https://publicinfobanjir.water.gov.my/",
  });
  console.info(`%c INFOBANJIR-CARD %c ${CARD_VERSION} `, "color:#fff;background:#1565c0;font-weight:700", "color:#1565c0");
}
