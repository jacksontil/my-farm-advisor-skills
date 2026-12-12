"""Render the payload as one self-contained interactive HTML file.

Plotly.js is inlined, the per-year figures and tables are embedded as JSON, and
vanilla JavaScript swaps sections when the year dropdown changes. No data
files, images, or absolute paths are written into the document; only the
satellite basemap tiles are fetched at view time.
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
  .controls { margin-top: 14px; display: flex; gap: 10px; align-items: center; }
  .controls label { font-size: 13px; color: var(--muted); text-transform: uppercase; letter-spacing: .06em; }
  select { font-size: 15px; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px; background: #fff; }
  main { max-width: 1280px; margin: 0 auto; padding: 22px 28px 60px; }
  section { background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 18px 20px; margin-bottom: 18px; }
  section h2 { margin: 0 0 12px; font-size: 17px; letter-spacing: -0.1px; }
  section h2 small { color: var(--muted); font-weight: 400; font-size: 13px; margin-left: 8px; }
  .kpis { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; }
  .kpi { border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; background: #fff; }
  .kpi .value { font-size: 26px; font-weight: 650; letter-spacing: -0.5px; }
  .kpi .label { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; }
  .kpi .note { font-size: 12px; color: var(--muted); margin-top: 2px; }
  ul.findings { margin: 0; padding-left: 18px; }
  ul.findings li { margin-bottom: 6px; }
  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
  table { width: 100%; border-collapse: collapse; font-size: 13.5px; }
  th, td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
  th { font-size: 11.5px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }
  td.num { text-align: right; font-variant-numeric: tabular-nums; }
  td.field { white-space: nowrap; }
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
  footer { max-width: 1280px; margin: 0 auto 40px; padding: 0 28px; color: var(--muted); font-size: 12.5px; }
  footer ul { margin: 6px 0 0; padding-left: 18px; }
  .muted { color: var(--muted); }
  @media (max-width: 1000px) {
    .kpis { grid-template-columns: repeat(2, 1fr); }
    .grid-2 { grid-template-columns: 1fr; }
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
    <h2>Field map <small>Colour = soil health score; grey = no SSURGO soil</small></h2>
    <div id="map" class="chart"></div>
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
    return `<tr>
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
  const drivers = {ndvi: "NDVI", soil: "Soil", none: "None", weather: "Weather"};
  const flagLabels = {ponding: "Ponding watch", monitor: "Monitor"};
  const head = `<thead><tr>
    <th>#</th><th>Field</th><th>Crop</th><th>Risk</th><th>Driver</th><th>Why</th><th>Suggested action</th>
  </tr></thead>`;
  const rows = data.risk_table.map((row, index) => {
    const crop = row.crop && typeof row.crop === "object" ? row.crop.name : row.crop;
    const flags = (row.flags || []).map(flag =>
      ` <span class="pill ${esc(flag)}">${esc(flagLabels[flag] || flag)}</span>`).join("");
    return `<tr>
    <td class="num">${index + 1}</td>
    <td class="field"><b>${esc(row.field_id)}</b><br><span class="muted">${fmt(row.acres, 0)} ac</span></td>
    <td>${esc(crop || "unknown")}</td>
    <td class="num">${fmt(row.risk, 0)}</td>
    <td>${pill(drivers[row.dominant_driver] || row.dominant_driver)}${flags}</td>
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

function render(year) {
  const data = PAYLOAD.years[year];
  if (!data) return;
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
}

(function init() {
  const meta = PAYLOAD.meta;
  document.getElementById("subtitle").textContent =
    `${meta.grower} · ${meta.farm} · ${meta.field_count} fields`;
  const select = document.getElementById("year");
  select.innerHTML = YEARS.map(y => `<option value="${y}">${y}</option>`).join("");
  select.value = YEARS[YEARS.length - 1];
  select.addEventListener("change", event => render(event.target.value));
  document.getElementById("sources").innerHTML =
    `<b>Sources:</b> ${meta.sources.map(esc).join("; ")}. Generated ${esc(meta.generated_at)}.`;
  document.getElementById("method-note").textContent =
    "Peak NDVI is the maximum polygon-masked Sentinel-2 scene mean between Jun 1 and Aug 31, " +
    "recomputed from red/NIR with the L2A BOA offset for 2022+ scenes. GDD uses the capped-average " +
    "method (base 10 C / cap 30 C). The soil score is a documented weighted index, not a lab test. " +
    "Risk ranks NDVI shortfall against each field's own multi-year mean and soil score; weather " +
    "is not scored because fields share it. These are rain-fed fields. " +
    "The satellite basemap is an Esri World Imagery mosaic embedded at build time; " +
    "this page needs no network access.";
  render(select.value);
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
