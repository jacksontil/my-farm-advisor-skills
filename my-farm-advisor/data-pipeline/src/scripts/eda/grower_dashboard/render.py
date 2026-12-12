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
  body { margin: 0; background: var(--bg); color: var(--ink);
         font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
  header { background: #fff; border-bottom: 1px solid var(--line); padding: 22px 28px 16px; }
  header h1 { margin: 0 0 4px; font-size: 26px; letter-spacing: -0.2px; }
  header p { margin: 0; color: var(--muted); font-size: 14px; }
  .controls { margin-top: 14px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  .controls label { font-size: 13px; color: var(--muted); text-transform: uppercase; letter-spacing: .06em; }
  select { font-size: 15px; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px; background: #fff; }
  main { max-width: 1280px; margin: 0 auto; padding: 22px 28px 60px; }
  section { background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 18px 20px; margin-bottom: 18px; }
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
  .pill { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 11.5px; font-weight: 600; }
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
  .chart { width: 100%; }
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
  @media (max-width: 1000px) {
    .kpis { grid-template-columns: repeat(2, 1fr); }
    .grid-2, .detail-grid { grid-template-columns: 1fr; }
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
    <h2>Field map <small>Colour = soil health score; click a field for its detail</small></h2>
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
    <table id="detail-crop"></table>

    <h3 class="panel-title">Season weather <small class="muted">the field's own Mar 1 - Nov 30 storyline</small></h3>
    <div id="detail-rain" class="chart"></div>
    <div id="detail-temp" class="chart"></div>
    <div id="detail-gdd" class="chart"></div>
    <div class="chips" id="detail-chips"></div>
    <p class="note-text" id="detail-events"></p>

    <h3 class="panel-title">Soil components vs the farm average</h3>
    <table id="detail-soil"></table>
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
    <h2>Soil health components <small>Weighted 0-100 score</small></h2>
    <table id="soil-table"></table>
    <p class="note-text" id="soil-note"></p>
  </section>

  <section>
    <h2>Fields to watch <small>Ranked by NDVI shortfall vs own multi-year mean and soil score</small></h2>
    <p class="note-text" id="risk-note"></p>
    <table id="risk-table"></table>
  </section>

  <section id="gap-section">
    <h2>Data gaps <small>Not scored or ranked</small></h2>
    <table id="gap-table"></table>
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
const STATE = {year: null, field: null};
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

function plot(divId, traces, layout) {
  const el = document.getElementById(divId);
  // Emptying innerHTML destroys the SVG but leaves Plotly's cached
  // _fullLayout on the node, so a later react() thinks the plot is intact and
  // draws nothing. Purge first, then draw from scratch.
  el.innerHTML = "";
  try { Plotly.purge(el); } catch (error) { /* nothing plotted yet */ }
  Plotly.newPlot(divId, traces, layout, {responsive: true, displayModeBar: false});
}
function plotFigure(divId, data, layout) {
  const el = document.getElementById(divId);
  el.innerHTML = "";
  try { Plotly.purge(el); } catch (error) { /* nothing plotted yet */ }
  Plotly.newPlot(divId, data, layout, {responsive: true, displayModeBar: false});
}
function clearPlot(divId, message) {
  const el = document.getElementById(divId);
  try { Plotly.purge(el); } catch (error) { /* div never had a plot */ }
  el.innerHTML = message ? `<p class="empty">${esc(message)}</p>` : "";
}

function renderKpis(data) {
  const k = data.kpis;
  const cards = [
    ["Fields", fmt(k.field_count), `${fmt(k.acres, 0)} ac total`],
    ["Avg peak NDVI", k.avg_ndvi === null ? "n/a" : fmt(k.avg_ndvi, 2), `${k.ndvi_n} of ${k.field_count} fields`],
    ["Avg rainfall", `${fmt(k.avg_rain_mm, 0)} mm`, `Mar-Nov, ${signed(k.rain_anomaly_mm, 0)} mm vs mean`],
    ["Avg soil score", k.avg_soil === null ? "n/a" : `${fmt(k.avg_soil, 0)}/100`, `${k.soil_n} of ${k.field_count} fields`],
    ["GDD", fmt(k.gdd_total, 0), `${signed(k.gdd_anomaly, 0)} vs mean`],
  ];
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

function renderRisk(data) {
  document.getElementById("risk-note").textContent = data.risk_note || "";
  const head = `<thead><tr>
    <th>#</th><th>Field</th><th>Crop</th><th>Risk</th><th>Driver</th><th>Why</th><th>Suggested action</th>
  </tr></thead>`;
  const rows = data.risk_table.map((row, index) => {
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
  document.getElementById("risk-table").innerHTML = head + `<tbody>${rows || '<tr><td colspan="7" class="muted">No field has both a growth and soil signal this year.</td></tr>'}</tbody>`;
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

function renderDetailHeader(fieldId) {
  const data = block();
  const summary = (data.field_summary || []).find(row => row.field_id === fieldId) || {};
  const risk = (data.risk_table || []).find(row => row.field_id === fieldId) || {};
  const crop = summary.crop || "unknown";

  document.getElementById("detail-title").textContent = `${fieldId} · ${data.year}`;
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
    : "<b>Why:</b> no NDVI or soil signal this year, so the field is not ranked.";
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
    height: 320,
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
    height: 150, margin: {l: 55, r: 20, t: 8, b: 26},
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
    height: 190, margin: {l: 55, r: 20, t: 8, b: 26},
    plot_bgcolor: "white",
    legend: {orientation: "h", y: 1.16, x: 0, font: {size: 11}},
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
    height: 170, margin: {l: 55, r: 20, t: 8, b: 40},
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
  plotFigure("detail-map", figure.data, figure.layout);
}

function renderDetail() {
  const fieldId = STATE.field;
  if (!fieldId) return;
  renderDetailHeader(fieldId);
  renderDetailNdvi(fieldId);
  renderDetailCrop(fieldId);
  renderDetailWeather(fieldId);
  renderDetailSoil(fieldId);
  renderDetailMap(fieldId);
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

/* ------------------------------------------------------------------ page */

function render(year) {
  const data = PAYLOAD.years[year];
  if (!data) return;
  STATE.year = Number(year);
  const opts = {responsive: true, displayModeBar: false};
  const mapLayout = Object.assign({}, data.figures.map.layout);
  const baseImages = PAYLOAD.meta.basemap_images || [];
  if (baseImages.length) mapLayout.images = baseImages;
  Plotly.react("map", data.figures.map.data, mapLayout, opts);
  Plotly.react("ndvi", data.figures.ndvi.data, data.figures.ndvi.layout, opts);
  Plotly.react("scatter", data.figures.scatter.data, data.figures.scatter.layout, opts);
  Plotly.react("weather", data.figures.weather.data, data.figures.weather.layout, opts);
  renderKpis(data);
  renderFindings(data);
  renderSoil(data);
  renderRisk(data);
  renderGaps(data);
  document.getElementById("year-note").textContent =
    `${data.kpis.field_count} fields · ${fmt(data.kpis.acres, 0)} ac`;
  setField(STATE.field, {scroll: false});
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

  ["map", "ndvi", "scatter"].forEach(divId => {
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
    "year's scene span. The satellite basemaps are Esri World Imagery mosaics embedded at build time; " +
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
