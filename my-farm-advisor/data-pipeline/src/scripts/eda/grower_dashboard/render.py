"""Render the payload as one self-contained interactive HTML file.

Plotly.js is inlined, the per-year figures, tables, and field drill-down
records are embedded as JSON, and vanilla JavaScript swaps sections when the
crop-year or field dropdown changes. No data files, images, or absolute paths
are written into the document; the satellite basemaps are embedded data URIs.

Three charts are drawn in the browser rather than at build time — the field
drill-down's NDVI curve and its weather panel — because 50 field-years of
figures would outweigh the rest of the page while the underlying series are a
few thousand numbers.
"""

from __future__ import annotations

import json
from pathlib import Path

from plotly.offline import get_plotlyjs

_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root {
    --ink: #1b1b1b; --muted: #5f6368; --line: #e3e3e3; --bg: #fafafa;
    --green: #2E7D32; --amber: #E69F00; --red: #C62828; --blue: #0072B2;
  }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
  body { margin: 0; background: var(--bg); color: var(--ink);
         font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
  header { background: #fff; border-bottom: 1px solid var(--line); padding: 22px clamp(14px, 4vw, 28px) 16px; }
  header h1 { margin: 0 0 4px; font-size: clamp(20px, 4.6vw, 26px); letter-spacing: -0.2px; }
  header p { margin: 0; color: var(--muted); font-size: 14px; }
  .controls { margin-top: 14px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  .controls label { font-size: 13px; color: var(--muted); text-transform: uppercase; letter-spacing: .06em; }
  input[type="range"] { width: 300px; max-width: 100%; accent-color: var(--green); }
  .month-wrap { display: flex; flex-direction: column; gap: 2px; max-width: 100%; }
  .month-ticks { position: relative; width: 300px; max-width: 100%; height: 15px; font-size: 10.5px; color: var(--muted); }
  .month-ticks span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
  .month-ticks span.active { color: var(--ink); font-weight: 650; }
  button.play { font: inherit; font-size: 13px; padding: 4px 10px; border: 1px solid var(--line);
                border-radius: 6px; background: #fff; cursor: pointer; color: var(--ink); }
  button.play:hover { background: #F4F8F4; }
  .detail-months { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
  select { font-size: 15px; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px; background: #fff; max-width: 100%; }
  main { max-width: 1280px; margin: 0 auto; padding: 22px clamp(12px, 3vw, 28px) 60px; }
  section { background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 18px clamp(12px, 2.4vw, 20px); margin-bottom: 18px; min-width: 0; }
  section h2 { margin: 0 0 12px; font-size: 17px; letter-spacing: -0.1px; }
  section h2 small { color: var(--muted); font-weight: 400; font-size: 13px; margin-left: 8px; }
  h3.panel-title { margin: 18px 0 8px; font-size: 13.5px; letter-spacing: .01em; color: #37474F; }
  h3.panel-title:first-child { margin-top: 0; }
  .kpis { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; }
  .kpi { border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; background: #fff; }
  .kpi .value { font-size: 26px; font-weight: 650; letter-spacing: -0.5px; }
  .kpi .label { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; }
  .kpi .note { font-size: 12px; color: var(--muted); margin-top: 2px; }
  ul.findings { margin: 0; padding-left: 18px; }
  ul.findings li { margin-bottom: 6px; }
  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
  .detail-grid { display: grid; grid-template-columns: 1.55fr 1fr; gap: 18px; margin-bottom: 4px; }
  table { width: 100%; border-collapse: collapse; font-size: 13.5px; }
  th, td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
  th { font-size: 11.5px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }
  /* Wide tables scroll inside their card instead of pushing the page sideways
     on a phone. The wrapper is also the only element allowed to overflow. */
  .table-wrap { width: 100%; max-width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }
  td.num { text-align: right; font-variant-numeric: tabular-nums; }
  td.field { white-space: nowrap; }
  tbody tr.clickable { cursor: pointer; }
  tbody tr.clickable:hover { background: #F4F8F4; }
  tbody tr.selected { background: #FFF8E1; }
  tbody tr.selected td:first-child { box-shadow: inset 3px 0 0 #FFD400; }
  tbody tr.current { background: #F1F8E9; }
  tbody tr.current td:first-child { box-shadow: inset 3px 0 0 #2E7D32; font-weight: 600; }
  tbody tr.unavailable { cursor: default; color: #7A7A7A; }
  tbody tr.unavailable:hover { background: transparent; }
  #detail-crop td:nth-child(3) { padding-right: 22px; }
  .pill { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 11.5px; font-weight: 600; white-space: nowrap; }
  .pill.good { background: #E8F5E9; color: #1B5E20; }
  .pill.fair { background: #F1F8E9; color: #33691E; }
  .pill.watch { background: #FFF8E1; color: #8D6E00; }
  .pill.poor { background: #FFEBEE; color: #B71C1C; }
  .pill.driver, .pill.ndvi, .pill.soil, .pill.weather { background: #EEF3F8; color: #1A4971; }
  .pill.ponding { background: #E3F2FD; color: #0D47A1; text-transform: none; }
  .pill.monitor { background: #F2F2F2; color: #5F6368; text-transform: none; }
  .pill.none { background: #F5F5F5; color: #616161; }
  .pill.no-data { background: #F5F5F5; color: #616161; }
  td .pill { text-transform: capitalize; }
  .note-text { margin: 10px 0 0; font-size: 12.5px; color: var(--muted); }
  .chart { width: 100%; min-width: 0; }
  .detail-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 12px; margin-bottom: 6px; }
  .detail-head .who { font-size: 20px; font-weight: 650; letter-spacing: -0.2px; }
  .detail-head .who small { font-size: 13px; font-weight: 400; color: var(--muted); margin-left: 8px; }
  .detail-head .pills { display: flex; gap: 6px; flex-wrap: wrap; }
  .detail-lines p { margin: 2px 0; font-size: 13.5px; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
  .chip { background: #F1F5F9; border: 1px solid #DDE5EC; border-radius: 999px;
          padding: 2px 9px; font-size: 12px; color: #29434E; }
  .empty { margin: 8px 0; font-size: 13px; color: #8A4B00; }
  footer { max-width: 1280px; margin: 0 auto 40px; padding: 0 28px; color: var(--muted); font-size: 12.5px; }
  footer ul { margin: 6px 0 0; padding-left: 18px; }
  .muted { color: var(--muted); }
  [hidden] { display: none !important; }
  @media (max-width: 1100px) {
    .kpis { grid-template-columns: repeat(3, 1fr); }
  }
  @media (max-width: 1000px) {
    .grid-2, .detail-grid, .detail-months { grid-template-columns: 1fr; }
  }
  @media (max-width: 760px) {
    .kpis { grid-template-columns: repeat(2, 1fr); gap: 8px; }
    .kpi { padding: 10px 11px; }
    .kpi .value { font-size: 21px; }
    .kpi .label, .kpi .note { font-size: 11px; }
    header p { font-size: 13px; }
    section { border-radius: 8px; margin-bottom: 12px; }
    section h2 { font-size: 16px; }
    section h2 small { display: block; margin: 2px 0 0; }
    h3.panel-title { font-size: 13px; }
    .table-wrap table { min-width: 560px; }
    .table-wrap #soil-table { min-width: 820px; }
    .table-wrap #risk-table { min-width: 1080px; }
    .table-wrap #detail-soil { min-width: 460px; }
    .table-wrap #detail-crop { min-width: 440px; }
    .table-wrap td:first-child, .table-wrap th:first-child { white-space: nowrap; }
    select { font-size: 16px; }
    button.play { min-height: 34px; padding: 6px 12px; }
    /* Month row: label + Play on one line, the slider full width beneath it,
       then the as-of caption, so the thumb is easy to hit on a phone. */
    /* minmax(0, 1fr) lets the columns shrink: the as-of caption is a long
       sentence, and as a max-content column it widened the whole page. */
    #month-row { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 10px; align-items: center; }
    #month-row .month-wrap { grid-column: 1 / -1; width: 100%; min-width: 0; }
    #month-row #month-label, #month-row #month-scope { min-width: 0; overflow-wrap: anywhere; }
    #month-row #month-play { grid-row: 3; grid-column: 1; }
    #month-row #month-label { grid-row: 3; grid-column: 2; align-self: center; }
    #month-row #month-scope { grid-row: 4; grid-column: 1 / -1; }
    .detail-months { gap: 8px; }
  }
</style>
</head>
<body>
<header>
  <h1>__TITLE__</h1>
  <p id="subtitle"></p>
  <div class="controls">
    <label for="year">Crop year</label>
    <select id="year"></select>
    <label for="field">Field</label>
    <select id="field"></select>
    <span class="muted" id="year-note"></span>
  </div>
  <div class="controls" id="month-row" style="margin-top:10px">
    <label for="month">Month</label>
    <div class="month-wrap">
      <input id="month" type="range" min="0" max="9" step="1" value="0"
             aria-label="Month slider, Season through November">
      <div class="month-ticks" id="month-ticks"></div>
    </div>
    <button class="play" id="month-play" type="button">▶ Play</button>
    <span class="muted" id="month-label">Full season (Mar–Nov)</span>
    <span class="muted" id="month-scope"></span>
  </div>
</header>
<main>
  <section>
    <h2>Findings <small id="findings-year"></small></h2>
    <ul class="findings" id="findings"></ul>
  </section>

  <section>
    <h2>Key numbers</h2>
    <div class="kpis" id="kpis"></div>
  </section>

  <section>
    <h2>Field map <small id="map-note">Colour = soil health score; click a field for its detail</small></h2>
    <div id="map" class="chart"></div>
  </section>

  <section id="field-detail" hidden>
    <h2>Field detail <small id="detail-title"></small></h2>
    <div class="detail-head">
      <div class="who" id="detail-who"></div>
      <div class="pills" id="detail-pills"></div>
    </div>
    <div class="detail-lines">
      <p id="detail-reason"></p>
      <p id="detail-action"></p>
    </div>

    <div class="detail-grid" style="margin-top:14px">
      <div>
        <h3 class="panel-title">NDVI this season vs the field's own multi-year mean</h3>
        <div id="detail-ndvi" class="chart"></div>
        <p class="note-text" id="detail-ndvi-note"></p>
      </div>
      <div>
        <h3 class="panel-title">Field zoom <small class="muted">satellite basemap</small></h3>
        <div id="detail-map" class="chart"></div>
      </div>
    </div>

    <h3 class="panel-title">Crop history <small class="muted">CDL dominant class, click a row to switch the crop year</small></h3>
    <div class="table-wrap"><table id="detail-crop"></table></div>

    <h3 class="panel-title">Season weather <small class="muted">the field's own Mar 1 - Nov 30 storyline</small></h3>
    <div id="detail-rain" class="chart"></div>
    <div id="detail-temp" class="chart"></div>
    <div id="detail-gdd" class="chart"></div>
    <div class="chips" id="detail-chips"></div>
    <p class="note-text" id="detail-events"></p>

    <h3 class="panel-title">Monthly NDVI, rain, and GDD <small class="muted">this field; the selected month is shaded</small></h3>
    <div class="detail-months">
      <div id="detail-month-ndvi" class="chart"></div>
      <div id="detail-month-rain" class="chart"></div>
      <div id="detail-month-gdd" class="chart"></div>
    </div>
    <p class="note-text" id="detail-month-note"></p>

    <h3 class="panel-title">Soil components vs the farm average</h3>
    <div class="table-wrap"><table id="detail-soil"></table></div>
  </section>

  <div class="grid-2">
    <section>
      <h2>Fields ranked by peak-season NDVI</h2>
      <div id="ndvi" class="chart"></div>
    </section>
    <section>
      <h2>Soil health vs NDVI</h2>
      <div id="scatter" class="chart"></div>
    </section>
  </div>

  <section>
    <h2>Weather <small>Season vs multi-year mean, with monthly anomalies</small></h2>
    <div id="weather" class="chart"></div>
  </section>

  <section>
    <h2>Monthly NDVI by field <small>Mar-Nov monthly mean; a gap means no cloud-free pass that month</small></h2>
    <div id="monthly-ndvi" class="chart"></div>
    <p class="note-text" id="monthly-note"></p>
  </section>

  <section>
    <h2>Soil health components <small>Weighted 0-100 score</small></h2>
    <div class="table-wrap"><table id="soil-table"></table></div>
    <p class="note-text" id="soil-note"></p>
  </section>

  <section>
    <h2>Fields to watch <small>Ranked by NDVI shortfall vs own multi-year mean and soil score</small></h2>
    <p class="note-text" id="risk-note"></p>
    <div class="table-wrap"><table id="risk-table"></table></div>
  </section>

  <section id="gap-section">
    <h2>Data gaps <small>Not scored or ranked</small></h2>
    <div class="table-wrap"><table id="gap-table"></table></div>
  </section>
</main>
<footer>
  <div id="sources"></div>
  <div class="muted" id="method-note"></div>
</footer>

<script>__PLOTLYJS__</script>
<script>
const PAYLOAD = __PAYLOAD__;
const YEARS = PAYLOAD.meta.years.map(String);
const FIELD_IDS = (PAYLOAD.years[YEARS[YEARS.length - 1]].field_summary || []).map(row => row.field_id);
const STATE = {year: null, field: null, month: null};
const MONTHS = [3, 4, 5, 6, 7, 8, 9, 10, 11];
const MONTH_LABELS = PAYLOAD.meta.month_labels || {};
const PLAY_MS = 1200;
const DRIVERS = {ndvi: "NDVI", soil: "Soil", none: "None", weather: "Weather"};
const FLAGS = {ponding: "Ponding watch", monitor: "Monitor"};
const GREEN = "#2E7D32", BLUE = "#0072B2", RED = "#D55E00", ORANGE = "#E69F00", CYAN = "#56B4E9";

function esc(value) {
  if (value === null || value === undefined) return "";
  return String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function fmt(value, digits = 0) {
  if (value === null || value === undefined) return "n/a";
  return Number(value).toLocaleString(undefined, {minimumFractionDigits: digits, maximumFractionDigits: digits});
}
function signed(value, digits = 0) {
  if (value === null || value === undefined) return "n/a";
  return (value >= 0 ? "+" : "-") + fmt(Math.abs(value), digits);
}
function pill(text) {
  const cls = String(text).toLowerCase().replace(/\\s+/g, "-");
  return `<span class="pill ${esc(cls)}">${esc(text)}</span>`;
}
function block() { return PAYLOAD.years[String(STATE.year)]; }

function addDays(iso, days) {
  const parts = iso.split("-").map(Number);
  const date = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}
function seasonDate(offset) { return addDays(block().season.start, offset); }
function seasonRange() {
  const start = block().season.start;
  return [start, addDays(start, 274)];
}

/* ------------------------------------------------------------- month state */

function monthData() {
  if (!STATE.month) return null;
  return (block().months || {})[String(STATE.month)] || null;
}
function monthText() {
  if (!STATE.month) return "Full season (Mar–Nov)";
  const rec = monthData();
  const label = MONTH_LABELS[STATE.month] || String(STATE.month);
  return rec ? `As of ${label} ${Number(rec.as_of.slice(8, 10))}` : label;
}
function shortDate(iso) {
  const parts = iso.split("-").map(Number);
  return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]))
    .toLocaleDateString(undefined, {month: "short", day: "numeric", timeZone: "UTC"});
}

/* NDVI ramp: red-yellow-green, the same "red is worse" language as the soil
   score, binned so a colour names a range rather than pretending a decimal read
   off a screen. Grey is reserved for "no scene". */
const NDVI_CLASSES = [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9];
const NDVI_COLORS = ["#A50026", "#D73027", "#F46D43", "#FDAE61", "#FFFFBF",
                     "#D9EF8B", "#A6D96A", "#66BD63", "#1A9850"];
const NDVI_SCALE = [[0, NDVI_COLORS[0]], [0.125, NDVI_COLORS[1]], [0.25, NDVI_COLORS[2]],
                    [0.375, NDVI_COLORS[3]], [0.5, NDVI_COLORS[4]], [0.625, NDVI_COLORS[5]],
                    [0.75, NDVI_COLORS[6]], [0.875, NDVI_COLORS[7]], [1, NDVI_COLORS[8]]];
const NDVI_TICKS = [0.1, 0.3, 0.5, 0.7, 0.9];
function ndviColor(value) {
  if (value === null || value === undefined) return "#BDBDBD";
  let index = 0;
  for (let step = 0; step < NDVI_CLASSES.length; step += 1) {
    if (value >= NDVI_CLASSES[step]) index = step + 1;
  }
  return NDVI_COLORS[index];
}

function plot(divId, traces, layout) {
  const el = document.getElementById(divId);
  // Emptying innerHTML destroys the SVG but leaves Plotly's cached
  // _fullLayout on the node, so a later react() thinks the plot is intact and
  // draws nothing. Purge first, then draw from scratch.
  el.innerHTML = "";
  try { Plotly.purge(el); } catch (error) { /* nothing plotted yet */ }
  return Plotly.newPlot(divId, traces, layout, {responsive: true, displayModeBar: false});
}
function plotFigure(divId, data, layout) {
  const el = document.getElementById(divId);
  el.innerHTML = "";
  try { Plotly.purge(el); } catch (error) { /* nothing plotted yet */ }
  return Plotly.newPlot(divId, data, layout, {responsive: true, displayModeBar: false});
}
function clearPlot(divId, message) {
  const el = document.getElementById(divId);
  try { Plotly.purge(el); } catch (error) { /* div never had a plot */ }
  el.innerHTML = message ? `<p class="empty">${esc(message)}</p>` : "";
}

/* ----------------------------------------------------------- responsive */

const NARROW_PX = 760;
function narrow() { return document.documentElement.clientWidth <= NARROW_PX; }

// Heights are designed for a laptop. A phone needs less of the same chart,
// because a full-height panel mostly adds empty sky above the data.
function chartHeight(base) {
  const width = document.documentElement.clientWidth;
  if (width <= 480) return Math.round(base * 0.78);
  if (width <= NARROW_PX) return Math.round(base * 0.9);
  return base;
}

/* Map figures are drawn for a 1.515:1 plot box. Plotly's scaleanchor keeps
   the x range and grows the y range when the box is narrower than that, so at
   700 px the farm is already zoomed out twice over and a phone renders ten
   fields as a thumbnail inside a tall empty frame. Re-derive the height from
   the plot width instead and pin both ranges, so the aspect never drifts.

   The ranges have to be captured before the first Plotly call: react() and
   newPlot() mutate the range arrays they are given, and a "designed" range
   read after that first draw is already the expanded one. */
const MAP_GEOMETRY = {};
function mapGeometry(key, figure) {
  if (!MAP_GEOMETRY[key] && figure && figure.layout && figure.layout.xaxis) {
    MAP_GEOMETRY[key] = {
      x: (figure.layout.xaxis.range || []).slice(),
      y: (figure.layout.yaxis.range || []).slice(),
      annotations: JSON.parse(JSON.stringify(figure.layout.annotations || [])),
    };
  }
  return MAP_GEOMETRY[key];
}
function fitMap(divId, key, figure) {
  const el = document.getElementById(divId);
  const geometry = mapGeometry(key, figure);
  if (!el || !el._fullLayout || !geometry) return;
  const fl = el._fullLayout;
  if (!fl.xaxis || !fl.xaxis._length) return;
  const height = Math.round(fl.xaxis._length * (geometry.y[1] - geometry.y[0])
                            / (geometry.x[1] - geometry.x[0]));
  if (!height || height < 140) return;
  const update = {height: height, "xaxis.range": geometry.x, "yaxis.range": geometry.y};
  if (narrow()) {
    if (el.dataset.fitted !== "1" && geometry.annotations.length) {
      // A phone map is ~250 px wide. The bottom-left caption ("Regional view…",
      // or the field's acreage line) collides with the imagery credit, so drop
      // it — the section heading and the drill-down header already say it — and
      // keep the credit and the north arrow.
      update.annotations = geometry.annotations
        .filter(note => !((note.x || 0) < 0.5 && (note.y || 0) < 0.2))
        .map(note => Object.assign({}, note, {
          font: Object.assign({}, note.font, {size: Math.min(9, note.font ? note.font.size : 9)}),
        }));
      el.dataset.fitted = "1";
    }
  } else if (el.dataset.fitted === "1") {
    update.annotations = geometry.annotations;
    el.dataset.fitted = "";
  }
  if (Math.abs((fl.height || 0) - height) > 1 || update.annotations) {
    Plotly.relayout(el, update);
  }
}

// Titles, title wrapping and marker sizes are captured before the first
// phone-sized pass, because relayout/restyle overwrite the live values.
const FIGURE_ORIGINALS = {};
function figureOriginal(el) {
  if (!FIGURE_ORIGINALS[el.id]) {
    const layout = el.layout || {};
    const marker = (el.data && el.data[0] && el.data[0].marker) || {};
    FIGURE_ORIGINALS[el.id] = {
      title: (layout.title && layout.title.text) || "",
      titleSize: (el._fullLayout && el._fullLayout.title && el._fullLayout.title.font
                  && el._fullLayout.title.font.size) || 17,
      markerSize: Array.isArray(marker.size) ? marker.size.slice() : marker.size,
      margin: Object.assign({}, layout.margin || {}),
      legend: layout.legend ? Object.assign({}, layout.legend) : null,
      annotations: JSON.parse(JSON.stringify(layout.annotations || [])),
      names: (el.data || []).map(trace => trace.name),
    };
  }
  return FIGURE_ORIGINALS[el.id];
}
// Plotly does not wrap titles; break the long ones at their colon so the
// second clause is not clipped on a narrow card.
function wrapTitle(text) {
  if (text.length <= 30 || text.indexOf(": ") < 0) return text;
  return text.replace(": ", ":<br>");
}

// Apply the phone-sized heights and automargin to the farm figures, then let
// both maps size themselves. Called after every render and on resize.
function adaptFigures() {
  if (STATE.year === null || !block()) return;
  const heights = {ndvi: 340, scatter: 340, weather: 620, "monthly-ndvi": 380};
  Object.keys(heights).forEach(divId => {
    const el = document.getElementById(divId);
    if (!el || !el._fullLayout) return;
    const target = chartHeight(heights[divId]);
    const update = {"xaxis.automargin": true, "yaxis.automargin": true};
    if (Math.abs((el._fullLayout.height || 0) - target) > 1) update.height = target;
    Plotly.relayout(el, update);
  });

  // Titles: wrap the long ones and drop a size on a phone so they fit the card.
  ["ndvi", "scatter"].forEach(divId => {
    const el = document.getElementById(divId);
    if (!el || !el._fullLayout) return;
    const original = figureOriginal(el);
    Plotly.relayout(el, {
      title: {
        text: narrow() ? wrapTitle(original.title) : original.title,
        font: {size: narrow() ? 13.5 : original.titleSize},
      },
    });
  });

  // Scatter bubbles are sized for a 500 px panel; scale them down with the card.
  const scatter = document.getElementById("scatter");
  if (scatter && scatter._fullLayout) {
    const original = figureOriginal(scatter);
    if (Array.isArray(original.markerSize)) {
      const sizes = narrow() ? original.markerSize.map(value => value * 0.65) : original.markerSize;
      Plotly.restyle(scatter, {"marker.size": [sizes]}, [0]);
    }
  }

  // The weather figure's four-entry legend sits above the first panel; at a
  // phone's height it wraps down onto the panel title, so give it room.
  const weather = document.getElementById("weather");
  if (weather && weather._fullLayout) {
    const original = figureOriginal(weather);
    // The first panel title sits just above the plot area, which is exactly
    // where a horizontal legend wants to grow, so on a phone the legend moves
    // below the month axis and its labels shorten to fit two rows.
    Plotly.relayout(weather, narrow()
      ? {margin: {l: 56, r: 12, t: 50, b: 92},
         legend: {orientation: "h", x: 0, y: -0.16, yanchor: "top", font: {size: 10}},
         annotations: original.annotations.map(note => Object.assign({}, note, {
           font: Object.assign({}, note.font, {size: 13}),
         }))}
      : {margin: original.margin, legend: original.legend,
         annotations: original.annotations});
    const names = narrow()
      ? ["2025 rain", "Mean rain", "Anomaly", "2025 GDD", "Mean GDD"]
      : original.names;
    if (names) {
      [0, 1, 2, 3, 4].forEach(index => {
        if (names[index]) Plotly.restyle(weather, {name: [names[index]]}, [index]);
      });
    }
  }

  fitMap("map", "map:" + STATE.year, block().figures.map);
  const fieldMap = STATE.field && (PAYLOAD.meta.field_maps || {})[STATE.field];
  if (fieldMap) fitMap("detail-map", "detail-map:" + STATE.field, fieldMap);
}

// Plotly's own responsive handler, and Plots.resize(), did not pick up a
// rotated phone or a resized window in testing: the SVG kept its original
// width while the container grew. Setting the width explicitly from the
// container does move it, and the maps then re-derive their height.
const CHART_IDS = [
  "map", "ndvi", "scatter", "weather", "monthly-ndvi", "detail-map",
  "detail-ndvi", "detail-rain", "detail-temp", "detail-gdd",
  "detail-month-ndvi", "detail-month-rain", "detail-month-gdd",
];
function resizePlots() {
  CHART_IDS.forEach(divId => {
    const el = document.getElementById(divId);
    if (el && el._fullLayout && el.clientWidth > 0) {
      Plotly.relayout(el, {width: el.clientWidth});
    }
  });
}

let resizeTimer = null;
window.addEventListener("resize", () => {
  if (resizeTimer) clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    resizeTimer = null;
    resizePlots();
    adaptFigures();
  }, 160);
});

function renderKpis(data, rec) {
  const k = data.kpis;
  let cards;
  if (rec) {
    const w = rec.weather;
    const d = rec.delta;
    const label = rec.label;
    const base = PAYLOAD.meta.month_baseline || {};
    const baseYears = ((base[String(rec.month)] || {}).years || []).length;
    const meanText = baseYears ? `${baseYears}-yr mean at ${label} end` : "multi-year mean";
    cards = [
      ["Fields", fmt(k.field_count), `${fmt(k.acres, 0)} ac total`],
      [`Avg NDVI ${label}`, rec.avg_ndvi === null ? "no scenes" : fmt(rec.avg_ndvi, 2),
       `${rec.ndvi_n} of ${k.field_count} fields with a clear scene`
       + (rec.avg_ndvi !== null && rec.avg_ndvi < 0.3 ? " · bare soil, not canopy" : "")],
      ["Rain to date", `${fmt(w.rain_mm, 0)} mm`,
       `${signed(d.rain_mm, 0)} mm vs ${meanText}`],
      ["GDD to date", fmt(w.gdd, 0), `${signed(d.gdd, 0)} vs ${meanText}`],
      ["Hot days to date", fmt(w.hot_days), `${signed(d.hot_days, 1)} days vs ${meanText}`],
    ];
  } else {
    cards = [
      ["Fields", fmt(k.field_count), `${fmt(k.acres, 0)} ac total`],
      ["Avg peak NDVI", k.avg_ndvi === null ? "n/a" : fmt(k.avg_ndvi, 2), `${k.ndvi_n} of ${k.field_count} fields`],
      ["Avg rainfall", `${fmt(k.avg_rain_mm, 0)} mm`, `Mar-Nov, ${signed(k.rain_anomaly_mm, 0)} mm vs mean`],
      ["Avg soil score", k.avg_soil === null ? "n/a" : `${fmt(k.avg_soil, 0)}/100`, `${k.soil_n} of ${k.field_count} fields`],
      ["GDD", fmt(k.gdd_total, 0), `${signed(k.gdd_anomaly, 0)} vs mean`],
    ];
  }
  document.getElementById("kpis").innerHTML = cards.map(([label, value, note]) => `
    <div class="kpi"><div class="label">${esc(label)}</div>
    <div class="value">${esc(value)}</div><div class="note">${esc(note)}</div></div>`).join("");
}

function renderFindings(data) {
  document.getElementById("findings").innerHTML = data.findings.map(line => `<li>${esc(line)}</li>`).join("");
  document.getElementById("findings-year").textContent = data.year;
}

function renderSoil(data) {
  const head = `<thead><tr>
    <th>Field</th><th>Acres</th><th>Score</th><th>Band</th>
    <th>Organic matter</th><th>pH</th><th>Drainage</th><th>AWC</th><th>Dominant soil</th>
  </tr></thead>`;
  const rows = data.soil_table.map(row => {
    const c = row.components || {};
    const cell = key => {
      if (!c[key]) return `<td class="num muted">-</td>`;
      const item = c[key];
      const raw = item.unit === "%" ? `${fmt(item.raw, 2)} %`
        : item.unit === "in" ? `${fmt(item.raw, 1)} in`
        : item.raw === null || item.raw === undefined ? "-"
        : typeof item.raw === "number" ? fmt(item.raw, 2) : esc(item.raw);
      return `<td class="num">${raw}<br><span class="muted">${fmt(item.score, 0)} pts &middot; ${fmt(item.weight, 0)}%</span></td>`;
    };
    return `<tr class="clickable" data-field="${esc(row.field_id)}">
      <td><b>${esc(row.field_id)}</b></td>
      <td class="num">${fmt(row.acres, 0)}</td>
      <td class="num">${row.score === null ? "-" : fmt(row.score, 0)}</td>
      <td>${pill(row.band)}</td>
      ${cell("organic_matter")}${cell("ph")}${cell("drainage")}${cell("awc")}
      <td>${row.dominant_soil ? esc(row.dominant_soil) : '<span class="muted">no SSURGO</span>'}</td>
    </tr>`;
  }).join("");
  document.getElementById("soil-table").innerHTML = head + `<tbody>${rows}</tbody>`;
  const note = document.getElementById("soil-note");
  note.textContent = data.soil_note || "";
  note.style.display = data.soil_note ? "" : "none";
}

function renderRiskRows(rows, note) {
  document.getElementById("risk-note").textContent = note || "";
  const head = `<thead><tr>
    <th>#</th><th>Field</th><th>Crop</th><th>Risk</th><th>Driver</th><th>Why</th><th>Suggested action</th>
  </tr></thead>`;
  const body = rows.map((row, index) => {
    const crop = row.crop && typeof row.crop === "object" ? row.crop.name : row.crop;
    const flags = (row.flags || []).map(flag =>
      ` <span class="pill ${esc(flag)}">${esc(FLAGS[flag] || flag)}</span>`).join("");
    return `<tr class="clickable" data-field="${esc(row.field_id)}">
    <td class="num">${index + 1}</td>
    <td class="field"><b>${esc(row.field_id)}</b><br><span class="muted">${fmt(row.acres, 0)} ac</span></td>
    <td>${esc(crop || "unknown")}</td>
    <td class="num">${fmt(row.risk, 0)}</td>
    <td>${pill(DRIVERS[row.dominant_driver] || row.dominant_driver)}${flags}</td>
    <td>${esc(row.reason)}</td>
    <td>${esc(row.action)}</td>
  </tr>`;
  }).join("");
  document.getElementById("risk-table").innerHTML = head + `<tbody>${body || '<tr><td colspan="7" class="muted">No field has both a growth and soil signal this year.</td></tr>'}</tbody>`;
}

function renderRisk(data) {
  renderRiskRows(data.risk_table, data.risk_note);
}

function renderGaps(data) {
  const section = document.getElementById("gap-section");
  if (!data.gap_table.length) { section.style.display = "none"; return; }
  section.style.display = "";
  const head = `<thead><tr><th>Field</th><th>Acres</th><th>Missing</th></tr></thead>`;
  const rows = data.gap_table.map(row => `<tr>
    <td><b>${esc(row.field_id)}</b></td>
    <td class="num">${fmt(row.acres, 0)}</td>
    <td>${esc(row.missing)}</td>
  </tr>`).join("");
  document.getElementById("gap-table").innerHTML = head + `<tbody>${rows}</tbody>`;
}

/* ---------------------------------------------------------------- detail */

function detailRecord(fieldId) {
  return (block().field_detail || {})[fieldId] || {ndvi: null, crop_history: [], weather: null};
}

function viewRiskRows() {
  const rec = monthData();
  if (rec) return rec.risk_table || [];
  return block().risk_table || [];
}

function renderDetailHeader(fieldId) {
  const data = block();
  const summary = (data.field_summary || []).find(row => row.field_id === fieldId) || {};
  const risk = viewRiskRows().find(row => row.field_id === fieldId) || {};
  const crop = summary.crop || "unknown";
  const asOf = STATE.month ? ` · ${monthText()}` : "";

  document.getElementById("detail-title").textContent = `${fieldId} · ${data.year}${asOf}`;
  document.getElementById("detail-who").innerHTML =
    `${esc(fieldId)}<small>${fmt(summary.acres, 0)} ac &middot; ${esc(crop)}</small>`;

  const pills = [];
  if (summary.soil_score !== null && summary.soil_score !== undefined) {
    pills.push(`<span class="pill ${esc(summary.soil_band)}">Soil ${fmt(summary.soil_score, 0)} · ${esc(summary.soil_band)}</span>`);
  } else {
    pills.push('<span class="pill no-data">no soil data</span>');
  }
  if (risk.risk !== undefined && risk.risk !== null) {
    pills.push(`<span class="pill ${esc(risk.dominant_driver || "none")}">Risk ${fmt(risk.risk, 0)} · ${esc(DRIVERS[risk.dominant_driver] || risk.dominant_driver)}</span>`);
  }
  (risk.flags || []).forEach(flag => {
    pills.push(`<span class="pill ${esc(flag)}">${esc(FLAGS[flag] || flag)}</span>`);
  });
  const missing = (summary.missing || []).length;
  if (missing) pills.push(`<span class="pill no-data">Missing ${esc(summary.missing.join(", "))}</span>`);
  document.getElementById("detail-pills").innerHTML = pills.join(" ");

  const reason = document.getElementById("detail-reason");
  reason.innerHTML = risk.reason
    ? `<b>Why:</b> ${esc(risk.reason)}`
    : `<b>Why:</b> no NDVI or soil signal ${STATE.month ? "at this point in the season" : "this year"}, so the field is not ranked.`;
  const action = document.getElementById("detail-action");
  action.innerHTML = risk.action
    ? `<b>Suggested action:</b> ${esc(risk.action)}`
    : "<b>Suggested action:</b> nothing beyond routine scouting.";
}

function renderDetailNdvi(fieldId) {
  const record = detailRecord(fieldId);
  const ndvi = record.ndvi;
  const note = document.getElementById("detail-ndvi-note");
  if (!ndvi || !ndvi.scenes || !ndvi.scenes.length) {
    clearPlot("detail-ndvi", `No usable Sentinel-2 scenes for ${fieldId} in ${STATE.year}.`);
    note.textContent = "Peak NDVI needs at least one cloud-free scene inside the field polygon that year.";
    return;
  }

  const gridX = block().season.offsets.map(seasonDate);
  const traces = [];
  if (ndvi.own_mean) {
    traces.push({
      x: gridX, y: ndvi.own_mean, mode: "lines", name: "Own mean (other years)",
      line: {color: "#616161", dash: "dash", width: 1.7},
      hovertemplate: "%{x|%b %d}: %{y:.2f}<extra>own mean</extra>",
    });
  }
  if (ndvi.farm_mean) {
    traces.push({
      x: gridX, y: ndvi.farm_mean, mode: "lines", name: `Farm mean ${STATE.year}`,
      line: {color: "#BDBDBD", dash: "dot", width: 1.7},
      hovertemplate: "%{x|%b %d}: %{y:.2f}<extra>farm mean</extra>",
    });
  }
  traces.push({
    x: ndvi.scenes.map(point => seasonDate(point[0])),
    y: ndvi.scenes.map(point => point[1]),
    mode: "lines+markers", name: `${STATE.year} scenes`,
    line: {color: GREEN, width: 2.1}, marker: {size: 7, color: GREEN},
    hovertemplate: "%{x|%b %d}: %{y:.2f}<extra>scene mean</extra>",
  });

  const peakScene = ndvi.scenes.reduce((best, point) => (point[1] > best[1] ? point : best), ndvi.scenes[0]);
  traces.push({
    x: [seasonDate(peakScene[0])], y: [peakScene[1]], mode: "markers+text",
    text: [`peak ${fmt(peakScene[1], 2)}`], textposition: "top center",
    textfont: {size: 10, color: "#1B5E20"},
    marker: {size: 13, symbol: "circle-open", line: {width: 2, color: "#1B5E20"}},
    hoverinfo: "skip", showlegend: false,
  });

  plot("detail-ndvi", traces, {
    height: chartHeight(320),
    margin: {l: 55, r: 20, t: 12, b: 45},
    plot_bgcolor: "white",
    hovermode: "x unified",
    legend: {orientation: "h", y: -0.22, x: 0, font: {size: 11}},
    xaxis: {type: "date", range: seasonRange(), dtick: "M1", tickformat: "%b", gridcolor: "#eeeeee"},
    yaxis: {title: "NDVI", range: [0, 1], gridcolor: "#e6e6e6"},
  });
  note.textContent =
    `Scene means joined for readability. The dashed line is the mean of the field's other years on a ` +
    `7-day grid, clamped outside each year's scene span; the dotted line is the farm mean for ${STATE.year}. ` +
    `Peak = maximum scene mean between Jun 1 and Aug 31.`;
}

function renderDetailCrop(fieldId) {
  const record = detailRecord(fieldId);
  const head = `<thead><tr><th>Year</th><th>CDL crop</th><th>Peak NDVI</th><th>Peak date</th></tr></thead>`;
  const rows = (record.crop_history || []).map(item => {
    const current = String(item.year) === String(STATE.year);
    const clickable = item.rendered !== false;
    const classes = ["clickable"];
    if (current) classes.push("current");
    if (!clickable) classes.push("unavailable");
    return `<tr class="${classes.join(" ")}"${clickable ? ` data-year="${item.year}"` : ""}>
      <td>${item.year}${current ? ' <span class="muted">(shown)</span>' : (clickable ? '' : ' <span class="muted">(not built)</span>')}</td>
      <td>${esc(item.crop || "unknown")}</td>
      <td class="num">${item.peak_ndvi === null || item.peak_ndvi === undefined ? "-" : fmt(item.peak_ndvi, 2)}</td>
      <td>${esc(item.peak_date || "-")}</td>
    </tr>`;
  }).join("");
  document.getElementById("detail-crop").innerHTML =
    head + `<tbody>${rows || '<tr><td colspan="4" class="muted">No crop history.</td></tr>'}</tbody>`;
}

function renderDetailWeather(fieldId) {
  const record = detailRecord(fieldId);
  const weather = record.weather;
  const chips = document.getElementById("detail-chips");
  const eventsLine = document.getElementById("detail-events");

  if (!weather) {
    clearPlot("detail-rain", `No daily weather rows for ${fieldId} in ${STATE.year}.`);
    clearPlot("detail-temp", "");
    clearPlot("detail-gdd", "");
    chips.innerHTML = "";
    eventsLine.textContent = "";
    return;
  }

  const start = block().season.start;
  const dates = weather.precip.map((_, index) => addDays(start, index));
  const m = weather.metrics;

  plot("detail-rain", [{
    x: dates, y: weather.precip, type: "bar",
    marker: {color: BLUE}, name: "Daily rain",
    hovertemplate: "%{x|%b %d}: %{y:.1f} mm<extra></extra>",
  }], {
    height: chartHeight(150), margin: {l: 55, r: 20, t: 8, b: 26},
    plot_bgcolor: "white", bargap: 0,
    xaxis: {type: "date", range: seasonRange(), dtick: "M1", tickformat: "%b", showticklabels: false, gridcolor: "#eeeeee"},
    yaxis: {title: "mm/day", gridcolor: "#e6e6e6", rangemode: "tozero"},
  });

  const hotX = [], hotY = [], frostX = [], frostY = [];
  weather.tmax.forEach((value, index) => { if (value >= 32) { hotX.push(dates[index]); hotY.push(value); } });
  weather.tmin.forEach((value, index) => { if (value <= 0) { frostX.push(dates[index]); frostY.push(value); } });

  plot("detail-temp", [
    {x: dates, y: weather.tmax, mode: "lines", name: "Tmax", line: {color: RED, width: 1.4},
     hovertemplate: "%{x|%b %d}: %{y:.1f} °C<extra>Tmax</extra>"},
    {x: dates, y: weather.tmin, mode: "lines", name: "Tmin", line: {color: CYAN, width: 1.4},
     hovertemplate: "%{x|%b %d}: %{y:.1f} °C<extra>Tmin</extra>"},
    {x: hotX, y: hotY, mode: "markers", name: "Tmax ≥ 32 °C",
     marker: {color: RED, size: 4.5}, hovertemplate: "%{x|%b %d}: %{y:.1f} °C<extra>hot day</extra>"},
    {x: frostX, y: frostY, mode: "markers", name: "Tmin ≤ 0 °C",
     marker: {color: CYAN, size: 5, symbol: "diamond"}, hovertemplate: "%{x|%b %d}: %{y:.1f} °C<extra>frost</extra>"},
  ], {
    height: chartHeight(190), margin: {l: 55, r: 20, t: narrow() ? 46 : 8, b: 26},
    plot_bgcolor: "white",
    // yanchor bottom pins the legend above the plot area, so the two rows it
    // needs on a phone grow into the top margin instead of over the Tmax line.
    legend: narrow()
      ? {orientation: "h", y: 1.02, yanchor: "bottom", x: 0, font: {size: 11}}
      : {orientation: "h", y: 1.16, x: 0, font: {size: 11}},
    xaxis: {type: "date", range: seasonRange(), dtick: "M1", tickformat: "%b", showticklabels: false, gridcolor: "#eeeeee"},
    yaxis: {title: "°C", gridcolor: "#e6e6e6"},
    shapes: [
      {type: "line", xref: "paper", x0: 0, x1: 1, yref: "y", y0: 32, y1: 32,
       line: {color: RED, width: 1, dash: "dot"}},
      {type: "line", xref: "paper", x0: 0, x1: 1, yref: "y", y0: 0, y1: 0,
       line: {color: "#9E9E9E", width: 1, dash: "dash"}},
    ],
  });

  plot("detail-gdd", [{
    x: dates, y: weather.gdd_cum, mode: "lines", name: "Cumulative GDD",
    line: {color: ORANGE, width: 2.4, shape: "hv"},
    hovertemplate: "%{x|%b %d}: %{y:,.0f} GDD<extra></extra>",
  }], {
    height: chartHeight(170), margin: {l: 55, r: 20, t: 8, b: 40},
    plot_bgcolor: "white", showlegend: false,
    xaxis: {type: "date", range: seasonRange(), dtick: "M1", tickformat: "%b", gridcolor: "#eeeeee"},
    yaxis: {title: "GDD", gridcolor: "#e6e6e6", rangemode: "tozero"},
  });

  chips.innerHTML = [
    `${fmt(m.precip_mm, 0)} mm rain`,
    `${fmt(m.heavy_rain_days)} days ≥ 25 mm`,
    `${fmt(m.hot_days)} days ≥ 32 °C`,
    `${fmt(m.frost_days)} frost days`,
    `${fmt(m.gdd, 0)} GDD`,
    `hottest ${fmt(m.tmax_max_c, 1)} °C on ${esc(m.tmax_max_date)}`,
    `coldest ${fmt(m.tmin_min_c, 1)} °C on ${esc(m.tmin_min_date)}`,
  ].map(text => `<span class="chip">${esc(text)}</span>`).join("");

  const labels = (weather.events || []).slice()
    .sort((a, b) => (a.severity === "high" ? 0 : 1) - (b.severity === "high" ? 0 : 1) || a.date.localeCompare(b.date))
    .map(event => event.label);
  const shown = labels.slice(0, 6);
  const more = labels.length - shown.length;
  eventsLine.textContent = shown.length
    ? `Threshold events (Mar 1 - Nov 30): ${shown.join(" · ")}`
      + (more > 0 ? `, plus ${more} more.` : ".")
      + " GDD base 10 °C / cap 30 °C, capped-average method."
    : "No threshold events passed this season: no 25 mm day, no 2-day heat spell, no 14-day dry spell, no frost.";
}

function renderDetailMonthly(fieldId) {
  const record = detailRecord(fieldId);
  const labels = MONTHS.map(month => MONTH_LABELS[month] || String(month));
  const note = document.getElementById("detail-month-note");
  const ndviRecord = record.ndvi || {};
  const monthly = ndviRecord.monthly || {};
  const ndviValues = MONTHS.map(month => {
    const item = monthly[String(month)];
    return item ? item.value : null;
  });
  const sceneCounts = MONTHS.map(month => {
    const item = monthly[String(month)];
    return item ? item.n : 0;
  });
  const weather = record.weather;

  if (ndviValues.every(value => value === null)) {
    clearPlot("detail-month-ndvi", `No clear scene in any month of ${STATE.year}.`);
  } else {
    plot("detail-month-ndvi", [{
      x: labels, y: ndviValues, mode: "lines+markers", connectgaps: false,
      line: {color: GREEN, width: 2}, marker: {size: 7, color: GREEN},
      customdata: sceneCounts,
      hovertemplate: "%{x}: %{y:.2f} (%{customdata} clear)<extra></extra>",
    }], {
      height: chartHeight(170), margin: {l: 45, r: 10, t: 24, b: 30},
      plot_bgcolor: "white", showlegend: false,
      title: {text: "NDVI", x: 0, xanchor: "left", font: {size: 12}},
      xaxis: {gridcolor: "#eeeeee"},
      yaxis: {range: [0, 1], gridcolor: "#e6e6e6"},
    });
  }

  if (!weather) {
    clearPlot("detail-month-rain", `No daily weather rows for ${fieldId} in ${STATE.year}.`);
    clearPlot("detail-month-gdd", "");
    note.textContent = "";
    return;
  }

  const rain = MONTHS.map(month => (weather.monthly_rain || {})[month] ?? null);
  const gdd = MONTHS.map(month => (weather.monthly_gdd_cum || {})[month] ?? null);

  plot("detail-month-rain", [{
    x: labels, y: rain, type: "bar",
    marker: {color: BLUE},
    hovertemplate: "%{x}: %{y:.1f} mm<extra></extra>",
  }], {
    height: chartHeight(170), margin: {l: 45, r: 10, t: 24, b: 30},
    plot_bgcolor: "white", bargap: 0.25,
    title: {text: "Rain (mm)", x: 0, xanchor: "left", font: {size: 12}},
    xaxis: {gridcolor: "#eeeeee"},
    yaxis: {gridcolor: "#e6e6e6", rangemode: "tozero"},
  });

  plot("detail-month-gdd", [{
    x: labels, y: gdd, mode: "lines+markers",
    line: {color: ORANGE, width: 2.2}, marker: {size: 6.5, color: ORANGE},
    hovertemplate: "%{x}: %{y:,.0f} GDD<extra></extra>",
  }], {
    height: chartHeight(170), margin: {l: 52, r: 10, t: 24, b: 30},
    plot_bgcolor: "white", showlegend: false,
    title: {text: "GDD (cumulative)", x: 0, xanchor: "left", font: {size: 12}},
    xaxis: {gridcolor: "#eeeeee"},
    yaxis: {gridcolor: "#e6e6e6", rangemode: "tozero"},
  });

  const missing = MONTHS.filter((month, index) => sceneCounts[index] === 0)
    .map(month => MONTH_LABELS[month]);
  note.textContent =
    "Monthly mean of the field's own clear Sentinel-2 scenes"
    + (missing.length ? `; no cloud-free pass in ${missing.join(", ")}` : "")
    + ". Rain is the monthly total; GDD is cumulative from January 1, so the March value matches the season storyline.";
}

function renderDetailSoil(fieldId) {
  const data = block();
  const row = (data.soil_table || []).find(item => item.field_id === fieldId);
  const average = data.soil_farm_average || {};
  const head = `<thead><tr>
    <th>Component</th><th>This field</th><th>Points</th>
    <th>Farm average</th><th>Points</th><th>Field &minus; farm</th>
  </tr></thead>`;
  const table = document.getElementById("detail-soil");

  if (!row || !row.components) {
    table.innerHTML = head + `<tbody><tr><td colspan="6" class="muted">No SSURGO soil summary for this field, so there is no score to compare.</td></tr></tbody>`;
    return;
  }

  const names = [
    ["organic_matter", "Organic matter"], ["ph", "pH"],
    ["drainage", "Drainage"], ["awc", "Available water capacity"],
  ];
  const rawText = item => {
    if (!item) return "-";
    if (item.unit === "%") return `${fmt(item.raw, 2)} %`;
    if (item.unit === "in") return `${fmt(item.raw, 1)} in`;
    if (typeof item.raw === "number") return fmt(item.raw, 2);
    return item.raw === null || item.raw === undefined ? "-" : esc(item.raw);
  };

  const rows = names.map(([key, label]) => {
    const mine = (row.components || {})[key];
    const farm = average[key] || {};
    const delta = mine && mine.score !== null && farm.score !== null && farm.score !== undefined
      ? mine.score - farm.score : null;
    const deltaCell = delta === null ? '<td class="num muted">-</td>' : `<td class="num">${signed(delta, 1)} pts</td>`;
    return `<tr>
      <td>${esc(label)}</td>
      <td class="num">${rawText(mine)}</td>
      <td class="num">${mine && mine.score !== null ? fmt(mine.score, 1) : "-"}</td>
      <td class="num">${rawText(farm)}</td>
      <td class="num">${farm.score === null || farm.score === undefined ? "-" : fmt(farm.score, 1)}</td>
      ${deltaCell}
    </tr>`;
  }).join("");

  const scores = (data.soil_table || []).map(item => item.score).filter(value => value !== null && value !== undefined);
  const farmScore = scores.length ? scores.reduce((sum, value) => sum + value, 0) / scores.length : null;
  const fieldScore = row.score === null || row.score === undefined ? null : row.score;
  const totalDelta = fieldScore !== null && farmScore !== null ? fieldScore - farmScore : null;

  const total = `<tr>
    <td><b>Weighted score</b></td><td class="num">-</td>
    <td class="num"><b>${fieldScore === null ? "-" : fmt(fieldScore, 1)}</b></td>
    <td class="num">-</td>
    <td class="num">${farmScore === null ? "-" : fmt(farmScore, 1)}</td>
    <td class="num">${totalDelta === null ? "-" : signed(totalDelta, 1) + " pts"}</td>
  </tr>`;

  table.innerHTML = head + `<tbody>${rows}${total}</tbody>`;
}

function renderDetailMap(fieldId) {
  const figure = (PAYLOAD.meta.field_maps || {})[fieldId];
  if (!figure) {
    clearPlot("detail-map", "No field boundary available for this field.");
    return;
  }
  mapGeometry("detail-map:" + fieldId, figure);
  plotFigure("detail-map", figure.data, figure.layout)
    .then(() => fitMap("detail-map", "detail-map:" + fieldId, figure));
}

function renderDetail() {
  const fieldId = STATE.field;
  if (!fieldId) return;
  renderDetailHeader(fieldId);
  renderDetailNdvi(fieldId);
  renderDetailCrop(fieldId);
  renderDetailWeather(fieldId);
  renderDetailMonthly(fieldId);
  renderDetailSoil(fieldId);
  renderDetailMap(fieldId);
  applyBands();
}

/* ------------------------------------------------------------- selection */

function traceFieldIds(divId) {
  const el = document.getElementById(divId);
  if (!el || !el.data) return [];
  return el.data.map(trace => (trace.ids && trace.ids.length) ? trace.ids[0] : null);
}

function applyHighlight() {
  const fieldId = STATE.field;

  const mapEl = document.getElementById("map");
  if (mapEl && mapEl.data && mapEl.data.length) {
    const ids = traceFieldIds("map");
    const opacity = ids.map(id => !id ? 1 : (!fieldId ? 0.8 : (id === fieldId ? 0.95 : 0.3)));
    const width = ids.map(id => !id ? 0 : (!fieldId ? 2.4 : (id === fieldId ? 5 : 1.6)));
    const color = ids.map(id => (!fieldId || id !== fieldId ? "#ffffff" : "#FFD400"));
    Plotly.restyle("map", {opacity: opacity});
    Plotly.restyle("map", {"line.width": width});
    Plotly.restyle("map", {"line.color": color});
  }

  const ndviEl = document.getElementById("ndvi");
  if (ndviEl && ndviEl.data && ndviEl.data.length) {
    const ids = ndviEl.data[0].ids || [];
    const colors = ids.map(id => (!fieldId || id === fieldId ? GREEN : "#C8E6C9"));
    const widths = ids.map(id => (!fieldId || id === fieldId ? 1 : 0));
    Plotly.restyle("ndvi", {"marker.color": [colors]});
    Plotly.restyle("ndvi", {"marker.line.width": [widths]});
    Plotly.restyle("ndvi", {"marker.line.color": ["#1B5E20"]});
  }

  const scatterEl = document.getElementById("scatter");
  if (scatterEl && scatterEl.data && scatterEl.data.length && scatterEl.data[0].ids) {
    const ids = scatterEl.data[0].ids;
    const colors = ids.map(id => (!fieldId || id === fieldId ? GREEN : "#C8E6C9"));
    const widths = ids.map(id => (!fieldId || id === fieldId ? 1 : 0));
    Plotly.restyle("scatter", {"marker.color": [colors]}, [0]);
    Plotly.restyle("scatter", {"marker.line.width": [widths]}, [0]);
    Plotly.restyle("scatter", {"marker.line.color": ["#1B5E20"]}, [0]);
  }

  const monthlyEl = document.getElementById("monthly-ndvi");
  if (monthlyEl && monthlyEl.data && monthlyEl.data.length) {
    const traceIds = monthlyEl.data.map(trace => (trace.ids && trace.ids.length) ? trace.ids[0] : null);
    Plotly.restyle("monthly-ndvi", {
      opacity: traceIds.map(id => (!fieldId ? 0.55 : (id === fieldId ? 0.95 : 0.18))),
    });
    Plotly.restyle("monthly-ndvi", {
      "line.width": traceIds.map(id => (fieldId && id === fieldId ? 3 : 1.5)),
    });
  }

  document.querySelectorAll("#soil-table tbody tr[data-field], #risk-table tbody tr[data-field]")
    .forEach(row => row.classList.toggle("selected", !!fieldId && row.dataset.field === fieldId));
}

function setField(fieldId, options) {
  const opts = options || {};
  STATE.field = fieldId || null;
  const select = document.getElementById("field");
  if (select.value !== (STATE.field || "")) select.value = STATE.field || "";

  const section = document.getElementById("field-detail");
  if (STATE.field) {
    section.hidden = false;
    renderDetail();
    if (opts.scroll) {
      const rect = section.getBoundingClientRect();
      if (rect.top > window.innerHeight * 0.55 || rect.bottom < 0) {
        section.scrollIntoView({behavior: "smooth", block: "start"});
      }
    }
  } else {
    section.hidden = true;
  }
  applyHighlight();
}

function setYear(year, options) {
  const opts = options || {};
  const select = document.getElementById("year");
  if (select.value !== String(year)) select.value = String(year);
  render(String(year));
  if (opts.scroll !== false && STATE.field) {
    document.getElementById("field-detail").scrollIntoView({behavior: "smooth", block: "start"});
  }
}

/* ------------------------------------------------------------------ month */

let MAP_BASE = null;
let playTimer = null;

/* The farm map is drawn once per year from soil colours. A month view only
   changes the fill colour and the hover text of those same polygons, so the
   geometry, the satellite mosaic, and the click targets stay put. Capturing the
   delivered styles lets "Season" put the original page back exactly. */
function captureMapBase(data) {
  const traces = data.figures.map.data;
  const ids = traces.map(trace => (trace.ids && trace.ids.length) ? trace.ids[0] : null);
  const colorbarIndex = traces.findIndex(trace => trace.marker && trace.marker.showscale);
  const bar = colorbarIndex >= 0 ? traces[colorbarIndex].marker : null;
  MAP_BASE = {
    ids: ids.slice(),
    hover: traces.map(trace => trace.hovertemplate || ""),
    fill: traces.map(trace => trace.fillcolor || "#BDBDBD"),
    colorbarIndex: colorbarIndex,
    colorbar: bar ? {
      cmin: bar.cmin,
      cmax: bar.cmax,
      title: (bar.colorbar && bar.colorbar.title && bar.colorbar.title.text) || "Soil score",
      colorscale: JSON.parse(JSON.stringify(bar.colorscale || [])),
      tickvals: JSON.parse(JSON.stringify((bar.colorbar && bar.colorbar.tickvals) || [])),
    } : null,
  };
}

function monthlyHover(fieldId, rec) {
  const summary = ((block().field_summary || []).find(row => row.field_id === fieldId)) || {};
  const item = (rec.ndvi || {})[fieldId];
  const score = summary.soil_score === null || summary.soil_score === undefined
    ? "Soil score: n/a"
    : `Soil score: ${fmt(summary.soil_score, 0)} (${summary.soil_band})`;
  const scene = item
    ? `${rec.label} NDVI ${fmt(item.value, 2)} · ${item.n} clear scene${item.n === 1 ? "" : "s"}: `
      + item.dates.map(shortDate).join(", ")
    : `No clear Sentinel-2 scene in ${rec.label}`;
  return `<b>${esc(fieldId)}</b> ${fmt(summary.acres, 0)} ac · ${esc(summary.crop || "unknown")}<br>`
    + `${esc(scene)}<br>${esc(score)}<extra></extra>`;
}

function paintMap(rec) {
  const el = document.getElementById("map");
  if (!el || !el.data || !MAP_BASE) return;
  if (!rec) {
    Plotly.restyle("map", {fillcolor: MAP_BASE.fill, hovertemplate: MAP_BASE.hover});
    if (MAP_BASE.colorbarIndex >= 0 && MAP_BASE.colorbar) {
      Plotly.restyle("map", {
        "marker.cmin": [MAP_BASE.colorbar.cmin],
        "marker.cmax": [MAP_BASE.colorbar.cmax],
        "marker.colorbar.title.text": [MAP_BASE.colorbar.title],
        "marker.colorscale": [MAP_BASE.colorbar.colorscale],
        "marker.colorbar.tickvals": [MAP_BASE.colorbar.tickvals],
      }, [MAP_BASE.colorbarIndex]);
    }
    return;
  }
  const fill = MAP_BASE.ids.map((id, index) => {
    if (!id) return MAP_BASE.fill[index];
    const item = (rec.ndvi || {})[id];
    return ndviColor(item ? item.value : null);
  });
  const hover = MAP_BASE.ids.map((id, index) => (id ? monthlyHover(id, rec) : MAP_BASE.hover[index]));
  Plotly.restyle("map", {fillcolor: fill, hovertemplate: hover});
  if (MAP_BASE.colorbarIndex >= 0) {
    Plotly.restyle("map", {
      "marker.cmin": [0.1],
      "marker.cmax": [0.9],
      "marker.colorbar.title.text": ["Monthly NDVI"],
      "marker.colorscale": [NDVI_SCALE],
      "marker.colorbar.tickvals": [NDVI_TICKS],
    }, [MAP_BASE.colorbarIndex]);
  }
}

function bandForMonths(rec) {
  if (!rec) return [];
  const index = MONTHS.indexOf(rec.month);
  if (index < 0) return [];
  // Nine evenly spaced categories: one ninth of the plot area is exactly one
  // month. The weather and NDVI charts both use month categories, so a
  // paper-referenced band lands on the right month without an axis lookup.
  const x0 = index / MONTHS.length;
  const x1 = (index + 1) / MONTHS.length;
  return [
    {type: "rect", xref: "paper", yref: "paper", x0: x0, x1: x1, y0: 0, y1: 1,
     fillcolor: "rgba(255,212,0,0.20)", line: {width: 0}, layer: "below"},
    {type: "line", xref: "paper", yref: "paper", x0: x1, x1: x1, y0: 0, y1: 1,
     line: {color: "#F0A400", width: 1.2, dash: "dot"}},
  ];
}

function relayoutShapes(divId, shapes) {
  const el = document.getElementById(divId);
  if (!el || !el.data) return;
  Plotly.relayout(divId, {shapes: shapes});
}

function applyBands() {
  const shapes = bandForMonths(monthData());
  ["weather", "monthly-ndvi", "detail-month-ndvi", "detail-month-rain", "detail-month-gdd"]
    .forEach(divId => relayoutShapes(divId, shapes));
}

function updateMonthTicks() {
  const active = STATE.month ? STATE.month - 2 : 0;
  document.querySelectorAll("#month-ticks span").forEach(span => {
    span.classList.toggle("active", Number(span.dataset.index) === active);
  });
}

function applyMonth() {
  const data = block();
  if (!data) return;
  const rec = monthData();
  renderKpis(data, rec);
  renderRiskRows(rec ? rec.risk_table : data.risk_table, rec ? rec.risk_note : data.risk_note);
  paintMap(rec);
  applyBands();

  document.getElementById("month-label").textContent = monthText();
  document.getElementById("month-scope").textContent = rec
    ? `As of ${shortDate(rec.as_of)}: map, key numbers, fields to watch, and the shaded month.`
      + " Findings, the peak-NDVI ranking, and the soil-vs-NDVI scatter stay full-season."
    : "";
  document.getElementById("map-note").textContent = rec
    ? `Colour = ${rec.label} NDVI (month mean); grey = no clear scene that month; soil score in the tooltip`
      + (rec.avg_ndvi !== null && rec.avg_ndvi < 0.3 ? "; early-season values are mostly bare soil" : "")
    : "Colour = soil health score; click a field for its detail";
  updateMonthTicks();
  if (STATE.field) renderDetailHeader(STATE.field);
  applyHighlight();
}

function setMonth(month) {
  STATE.month = month ? Number(month) : null;
  const slider = document.getElementById("month");
  const value = STATE.month ? STATE.month - 2 : 0;
  if (slider.value !== String(value)) slider.value = String(value);
  applyMonth();
}

function updatePlayLabel() {
  document.getElementById("month-play").textContent = playTimer ? "❚❚ Pause" : "▶ Play";
}

function stopPlay() {
  if (!playTimer) return;
  clearInterval(playTimer);
  playTimer = null;
  updatePlayLabel();
}

function togglePlay() {
  if (playTimer) { stopPlay(); return; }
  if (!STATE.month || STATE.month >= 11) setMonth(3);
  playTimer = setInterval(() => {
    if (!STATE.month || STATE.month >= 11) { stopPlay(); return; }
    setMonth(STATE.month + 1);
  }, PLAY_MS);
  updatePlayLabel();
}

/* ------------------------------------------------------------------ page */

function render(year) {
  const data = PAYLOAD.years[year];
  if (!data) return;
  STATE.year = Number(year);
  const opts = {responsive: true, displayModeBar: false};
  mapGeometry("map:" + year, data.figures.map);
  const mapLayout = Object.assign({}, data.figures.map.layout);
  const baseImages = PAYLOAD.meta.basemap_images || [];
  if (baseImages.length) mapLayout.images = baseImages;
  const mapEl = document.getElementById("map");
  mapEl.dataset.fitted = "";
  const drawn = [Plotly.react("map", data.figures.map.data, mapLayout, opts)];
  drawn.push(Plotly.react("ndvi", data.figures.ndvi.data, data.figures.ndvi.layout, opts));
  drawn.push(Plotly.react("scatter", data.figures.scatter.data, data.figures.scatter.layout, opts));
  drawn.push(Plotly.react("weather", data.figures.weather.data, data.figures.weather.layout, opts));
  if (data.figures.monthly_ndvi) {
    drawn.push(Plotly.react("monthly-ndvi", data.figures.monthly_ndvi.data,
                            data.figures.monthly_ndvi.layout, opts));
  } else {
    clearPlot("monthly-ndvi", "No monthly NDVI is available for this year.");
  }
  Promise.all(drawn).then(adaptFigures).catch(adaptFigures);
  captureMapBase(data);
  renderKpis(data, null);
  renderFindings(data);
  renderSoil(data);
  renderRisk(data);
  renderGaps(data);
  document.getElementById("year-note").textContent =
    `${data.kpis.field_count} fields · ${fmt(data.kpis.acres, 0)} ac`;
  setField(STATE.field, {scroll: false});
  applyMonth();
}

(function init() {
  const meta = PAYLOAD.meta;
  document.getElementById("subtitle").textContent =
    `${meta.grower} · ${meta.farm} · ${meta.field_count} fields`;

  const yearSelect = document.getElementById("year");
  yearSelect.innerHTML = YEARS.map(y => `<option value="${y}">${y}</option>`).join("");
  yearSelect.value = YEARS[YEARS.length - 1];
  yearSelect.addEventListener("change", event => render(event.target.value));

  const fieldSelect = document.getElementById("field");
  fieldSelect.innerHTML = `<option value="">All fields</option>`
    + FIELD_IDS.map(id => `<option value="${esc(id)}">${esc(id)}</option>`).join("");
  fieldSelect.addEventListener("change", event => setField(event.target.value, {scroll: true}));

  document.getElementById("month-ticks").innerHTML =
    ["Season"].concat(MONTHS.map(month => MONTH_LABELS[month] || String(month)))
      .map((label, index) => {
        // Labels are pinned to the slider's ten thumb positions (the track is
        // inset by the thumb radius at each end), so the active month sits under
        // the handle instead of drifting a few pixels off.
        const left = `calc(8px + (100% - 16px) * ${index} / 9)`;
        return `<span data-index="${index}" style="left: ${left}">${esc(label)}</span>`;
      }).join("");
  document.getElementById("month").addEventListener("input", event => {
    stopPlay();
    const value = Number(event.target.value);
    setMonth(value === 0 ? null : value + 2);
  });
  document.getElementById("month-play").addEventListener("click", togglePlay);
  document.getElementById("month-ticks").addEventListener("click", event => {
    const span = event.target.closest("span[data-index]");
    if (!span) return;
    stopPlay();
    const index = Number(span.dataset.index);
    setMonth(index === 0 ? null : index + 2);
  });
  document.getElementById("monthly-note").textContent =
    "Monthly mean of each field's clear Sentinel-2 scenes, March to November. A blank month had no " +
    "cloud-free pass over that field, so the line breaks: that is missing evidence, not zero growth. " +
    "NDVI also depends on when the pass fell, so one late pass can read low for that month.";

  ["map", "ndvi", "scatter", "monthly-ndvi"].forEach(divId => {
    document.getElementById(divId).addEventListener("plotly_click", event => {
      const point = event.points && event.points[0];
      if (!point || !point.id) return;
      setField(point.id, {scroll: true});
    });
  });

  ["soil-table", "risk-table"].forEach(tableId => {
    document.getElementById(tableId).addEventListener("click", event => {
      const row = event.target.closest("tr[data-field]");
      if (row) setField(row.dataset.field, {scroll: true});
    });
  });

  document.getElementById("detail-crop").addEventListener("click", event => {
    const row = event.target.closest("tr[data-year]");
    if (row) setYear(row.dataset.year);
  });

  document.getElementById("sources").innerHTML =
    `<b>Sources:</b> ${meta.sources.map(esc).join("; ")}. Generated ${esc(meta.generated_at)}.`;
  document.getElementById("method-note").textContent =
    "Peak NDVI is the maximum polygon-masked Sentinel-2 scene mean between Jun 1 and Aug 31, " +
    "recomputed from red/NIR with the L2A BOA offset for 2022+ scenes. GDD uses the capped-average " +
    "method (base 10 C / cap 30 C). The soil score is a documented weighted index, not a lab test. " +
    "Risk ranks NDVI shortfall against each field's own multi-year mean and soil score; weather " +
    "is not scored because fields share it. These are rain-fed fields. " +
    "Field detail curves interpolate the field's other years onto a 7-day grid and clamp outside each " +
    "year's scene span. The month slider shows the season as of each month end: map NDVI is that " +
    "month's own clear scenes (grey = none), fields to watch use only scenes and weather through " +
    "that date, and rain, GDD, and hot days are cumulative to date. NDVI depends on cloud-free " +
    "satellite passes, so a month can be missing or represented by a single late pass. " +
    "The satellite basemaps are Esri World Imagery mosaics embedded at build time; " +
    "this page needs no network access.";
  render(yearSelect.value);
})();
</script>
</body>
</html>
"""


def write_dashboard(payload: dict, output_path: Path, title: str) -> Path:
    document = (
        _TEMPLATE.replace("__TITLE__", title)
        .replace("__PLOTLYJS__", get_plotlyjs())
        .replace("__PAYLOAD__", json.dumps(payload, allow_nan=False).replace("</", "<\\/"))
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(document, encoding="utf-8")
    return output_path
