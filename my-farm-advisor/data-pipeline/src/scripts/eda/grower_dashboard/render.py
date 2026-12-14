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
  /* The map is the page's only direct-manipulation panel. Controls float over
     it, the field labels are HTML (MapLibre has no font sprite in a custom
     style, so Plotly text cannot draw them), and the tooltip replaces Plotly's
     hover layer because MapLibre owns the pointer. */
  .map-shell { position: relative; }
  .map-shell #map { border-radius: 6px; overflow: hidden; }
  .map-tools { position: absolute; top: 8px; right: 8px; z-index: 3; display: flex;
               flex-direction: column; align-items: stretch; gap: 6px; }
  .map-tools button { min-width: 34px; height: 34px; padding: 0 10px; cursor: pointer;
                      border: 1px solid #C9D2C6; border-radius: 6px;
                      background: rgba(255,255,255,0.95); color: #1F2A1C;
                      font: inherit; font-size: 16px; font-weight: 650; line-height: 1;
                      box-shadow: 0 1px 3px rgba(0,0,0,0.2); }
  .map-tools button:hover { background: #FFFFFF; }
  .map-tools button:focus-visible { outline: 2px solid #2E7D32; outline-offset: 1px; }
  #map-reset { height: 30px; font-size: 12.5px; font-weight: 600; }
  .map-tip { position: absolute; z-index: 4; max-width: 250px; padding: 6px 8px;
             border-radius: 6px; background: rgba(22,26,20,0.93); color: #FFFFFF;
             font-size: 12px; line-height: 1.35; pointer-events: none; }
  .map-labels { position: absolute; inset: 0; z-index: 2; overflow: hidden; pointer-events: none; }
  .map-labels span { position: absolute; transform: translate(-50%, -115%); white-space: nowrap;
                     font-size: 10px; font-weight: 650; color: #FFFFFF;
                     text-shadow: 0 0 3px rgba(0,0,0,0.95), 0 0 6px rgba(0,0,0,0.75); }
  /* The legend lives under the map instead of inside it: a Plotly colorbar
     reserves ~100 px of the plot width for itself, which on a phone left the
     map about 240 px wide. */
  .map-legend { display: flex; align-items: center; gap: 8px; margin-top: 8px;
                font-size: 12px; color: var(--muted); }
  .map-legend-bar { width: 132px; height: 9px; border-radius: 5px;
                    border: 1px solid var(--line); }
  #map-credit { margin-top: 4px; font-size: 11.5px; }
  /* Inside the field: a pixel panel, not a chart. The map box is square
     because the frame is; every overlay is drawn at the data's own resolution
     and upscaled by the browser, so a 10 m cell is visibly a cell. */
  .pixel-grid { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
                gap: 16px; align-items: start; margin-top: 6px; }
  .pixel-main, .pixel-side { min-width: 0; }
  .pixel-tools { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 8px; }
  .pixel-tools label { font-size: 12px; text-transform: uppercase; letter-spacing: .05em; }
  #pixel-scene { font-size: 13.5px; padding: 4px 8px; max-width: 100%; }
  .pixel-modes { display: inline-flex; border: 1px solid var(--line); border-radius: 7px; overflow: hidden; }
  .pixel-modes button, .pixel-toggle { font: inherit; font-size: 12.5px; padding: 5px 9px;
      border: 0; background: #fff; color: var(--ink); cursor: pointer; }
  .pixel-modes button + button { border-left: 1px solid var(--line); }
  .pixel-modes button[aria-pressed="true"] { background: #E8F5E9; color: #1B5E20; font-weight: 650; }
  .pixel-toggle { border: 1px solid var(--line); border-radius: 7px; }
  .pixel-toggle[aria-pressed="true"] { background: #E8F5E9; color: #1B5E20; font-weight: 650; }
  .pixel-modes button:focus-visible, .pixel-toggle:focus-visible,
  #pixel-scene:focus-visible { outline: 2px solid var(--green); outline-offset: 1px; }
  .pixel-map { position: relative; width: 100%; aspect-ratio: 1 / 1; border-radius: 6px;
               overflow: hidden; background: #20261f; }
  .pixel-layer { position: absolute; inset: 0; width: 100%; height: 100%;
                 image-rendering: pixelated; }
  .pixel-soil { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
  /* Dark line with a light casing: readable on the NDVI greens, on the cream
     multi-year wash, and over the imagery wherever the field has a gap. */
  .pixel-soil path.halo { fill: none; stroke: rgba(255,255,255,0.86); stroke-width: 0.38;
                          stroke-linejoin: round; vector-effect: non-scaling-stroke; }
  .pixel-soil path.line { fill: none; stroke: rgba(22,26,22,0.74); stroke-width: 0.16;
                          stroke-linejoin: round; vector-effect: non-scaling-stroke; }
  .pixel-labels { position: absolute; inset: 0; pointer-events: none; overflow: hidden; }
  .pixel-labels span { position: absolute; transform: translate(-50%, -50%); white-space: nowrap;
      font-size: 9.5px; font-weight: 650; color: #FFFFFF; padding: 0 3px; border-radius: 3px;
      background: rgba(20,24,18,0.62); text-shadow: 0 0 2px rgba(0,0,0,0.9); }
  .pixel-tip { position: absolute; z-index: 4; max-width: 210px; padding: 5px 7px;
      border-radius: 5px; background: rgba(22,26,20,0.94); color: #FFFFFF;
      font-size: 11.5px; line-height: 1.35; pointer-events: none; }
  .pixel-legend { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px;
                  margin-top: 8px; font-size: 12px; color: var(--muted); }
  .pixel-legend .scale { width: 150px; height: 10px; border-radius: 5px; border: 1px solid var(--line); }
  .pixel-legend .swatch { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; }
  .pixel-legend .dot { width: 12px; height: 12px; border-radius: 3px; border: 1px solid rgba(0,0,0,0.25); }
  .pixel-notes { list-style: none; margin: 10px 0 0; padding: 0; }
  .pixel-notes li { border-left: 3px solid #FFD400; padding: 2px 0 2px 9px; margin-bottom: 9px;
                    font-size: 13px; }
  .pixel-notes li.small { border-left-color: #BDBDBD; }
  .pixel-notes li .suggest { display: block; color: var(--muted); font-size: 12.5px; margin-top: 2px; }
  #pixel-table td, #pixel-table th { padding: 5px 6px; font-size: 12.5px; }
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
    .pixel-grid { grid-template-columns: 1fr; }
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
    /* Buttons have to be thumb-sized, and the map must not steal the page's
       vertical scroll: MapLibre asks for two fingers on touch. */
    .map-tools button { min-width: 38px; height: 38px; }
    #map-reset { height: 34px; padding: 0 8px; font-size: 12px; }
    .map-labels span { font-size: 9px; }
    .map-legend { font-size: 11.5px; }
    .map-legend-bar { width: 104px; }
    /* The pixel panel is the one place a phone gets more room than a desk:
       full card width, thumb-sized layer buttons, labels that still read. */
    .pixel-modes button, .pixel-toggle { min-height: 34px; font-size: 12px; padding: 4px 8px; }
    #pixel-scene { font-size: 16px; }
    .pixel-labels span { font-size: 9px; }
    /* Five columns in 340 px is a wall of numbers; the mean is the one the
       reader can live without, because "vs median" already says the direction. */
    #pixel-table th:nth-child(4), #pixel-table td:nth-child(4) { display: none; }
    .pixel-legend { font-size: 11.5px; }
    .pixel-legend .scale { width: 120px; }
    .pixel-notes li { font-size: 12.5px; }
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
    <div class="map-shell" id="map-shell">
      <div id="map" class="chart"></div>
      <div class="map-tools">
        <button type="button" id="map-zoom-in" aria-label="Zoom in" title="Zoom in">+</button>
        <button type="button" id="map-zoom-out" aria-label="Zoom out" title="Zoom out">&minus;</button>
        <button type="button" id="map-reset" aria-label="Reset view to every field"
                title="Fit every field">Reset view</button>
      </div>
      <div class="map-tip" id="map-tip" hidden></div>
      <div class="map-labels" id="map-labels" aria-hidden="true"></div>
    </div>
    <div class="map-legend" id="map-legend">
      <span class="map-legend-bar" id="map-legend-bar"></span>
      <span id="map-legend-text">Soil score 0 (poor) &middot; 100 (good)</span>
    </div>
    <p class="note-text" id="map-credit" hidden></p>
    <p class="note-text" id="map-hint" hidden></p>
    <p class="note-text" id="map-offline" hidden></p>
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

    <h3 class="panel-title">Inside the field
      <small class="muted">10 m Sentinel-2 pixels, each scene on the same grid</small></h3>
    <div class="pixel-grid">
      <div class="pixel-main">
        <div class="pixel-tools">
          <label for="pixel-scene" class="muted">Scene</label>
          <select id="pixel-scene" aria-label="Sentinel-2 scene to show"></select>
          <div class="pixel-modes" id="pixel-modes" role="group" aria-label="Within-field layer">
            <button type="button" data-layer="ndvi" aria-pressed="true">NDVI</button>
            <button type="button" data-layer="zones" aria-pressed="false">Zones</button>
            <button type="button" data-layer="consistency" aria-pressed="false">Multi-year</button>
          </div>
          <button type="button" class="pixel-toggle" id="pixel-soil" aria-pressed="true">Soil units</button>
          <button type="button" class="pixel-toggle" id="pixel-export">Export</button>
        </div>
        <div class="pixel-map" id="pixel-map">
          <canvas id="pixel-base" class="pixel-layer" aria-hidden="true"></canvas>
          <canvas id="pixel-canvas" class="pixel-layer" role="img"
                  aria-label="Within-field NDVI map"></canvas>
          <svg id="pixel-soil-svg" class="pixel-soil" viewBox="0 0 1 1"
               preserveAspectRatio="none" aria-hidden="true"></svg>
          <div class="pixel-labels" id="pixel-labels" aria-hidden="true"></div>
          <div class="pixel-tip" id="pixel-tip" hidden></div>
        </div>
        <div class="pixel-legend" id="pixel-legend"></div>
        <p class="note-text" id="pixel-caption"></p>
        <p class="note-text" id="pixel-empty" hidden></p>
      </div>
      <div class="pixel-side">
        <div class="table-wrap"><table id="pixel-table"></table></div>
        <ul class="pixel-notes" id="pixel-notes"></ul>
        <p class="note-text" id="pixel-caveat"></p>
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
/* The soil ramp, as CSS: same five stops the Python side fills polygons with,
   so the legend cannot drift from the colours on the map. */
const SOIL_RAMP = ["#A50026", "#F46D43", "#FEE08B", "#66BD63", "#006837"];
function updateMapLegend(rec) {
  const bar = document.getElementById("map-legend-bar");
  const text = document.getElementById("map-legend-text");
  if (!bar || !text) return;
  bar.style.background = `linear-gradient(90deg, ${(rec ? NDVI_COLORS : SOIL_RAMP).join(", ")})`;
  text.textContent = rec
    ? `${rec.label} NDVI 0.1 (bare soil) \u00b7 0.9 (full canopy)`
    : "Soil score 0 (poor) \u00b7 100 (good)";
}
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

/* ---------------------------------------------------------------- farm map */

/* The field map has two personalities, chosen before the first draw.

   "tiles"  MapLibre with live Esri World Imagery: wheel and pinch zoom, drag
            pan, and imagery that sharpens as you zoom. Needs a network and
            WebGL, so it cannot serve a copy opened from a file.
   "static" The same fields over the mosaic embedded at build time. It still
            zooms (wheel, box, buttons), pans, and resets — a downloaded copy is
            usable, the imagery is just fixed and pixelates when magnified.

   Both draw the same polygons, colours, hover text, and click targets, and both
   keep the camera in Plotly's layout, so a crop-year change redraws the fields
   without throwing the user's zoom away. */

const MAP_MODE = {
  name: null, fitted: false, drawn: false, farm: null,
  boundsLl: {}, boundsPx: {}, labels: [],
};

/* Plotly mutates the range arrays it is given, so the designed view has to be
   captured before the first react(). Static mode only: the tile map has no
   axes to pin. */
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

function hasWebGL() {
  try {
    const canvas = document.createElement("canvas");
    return !!(canvas.getContext("webgl2") || canvas.getContext("webgl"));
  } catch (error) {
    return false;
  }
}

/* A copy opened from file:// never renders MapLibre's GeoJSON layers — the
   raster paints and the fields silently disappear, which is worse than an
   honest static map. That check is the one place the protocol matters. */
function initialMapMode() {
  if (location.protocol === "file:") return "static";
  return hasWebGL() ? "tiles" : "static";
}

function activeMapFigure(data) {
  const tiles = data && data.figures ? data.figures.map_tiles : null;
  return (MAP_MODE.name === "tiles" && tiles) ? tiles : data.figures.map;
}

/* Plotly adds its GeoJSON sources as soon as it has a map, which can beat the
   style's first load and throws "Style is not done loading" once per trace.
   The first draw therefore installs the map alone and waits for the style
   before handing over the polygons. */
function styleReady(map, timeout) {
  return new Promise(resolve => {
    if (!map) { resolve(false); return; }
    let settled = false;
    const finish = value => { if (!settled) { settled = true; resolve(value); } };
    if (map.isStyleLoaded && map.isStyleLoaded()) { finish(true); return; }
    const timer = setTimeout(() => finish(!!(map.isStyleLoaded && map.isStyleLoaded())), timeout || 5000);
    map.once("styledata", () => { clearTimeout(timer); finish(true); });
  });
}

function mapInstance() {
  const el = document.getElementById("map");
  const layout = el && el._fullLayout;
  const sub = layout && layout.map && layout.map._subplot;
  return (sub && sub.map) || null;
}

/* Per-field boxes in both coordinate spaces: lon/lat for the tile map, the
   projected metres of the embedded mosaic for the fallback. */
function captureMapBounds(data) {
  const boxes = (figure, lonlat) => {
    const out = {};
    ((figure && figure.data) || []).forEach(trace => {
      const id = trace.ids && trace.ids.length ? trace.ids[0] : null;
      const xs = lonlat ? trace.lon : trace.x;
      const ys = lonlat ? trace.lat : trace.y;
      if (!id || !xs || !ys) return;
      const box = out[id] || (out[id] = {w: Infinity, s: Infinity, e: -Infinity, n: -Infinity});
      for (let i = 0; i < xs.length; i += 1) {
        if (xs[i] === null || ys[i] === null) continue;
        box.w = Math.min(box.w, xs[i]);
        box.e = Math.max(box.e, xs[i]);
        box.s = Math.min(box.s, ys[i]);
        box.n = Math.max(box.n, ys[i]);
      }
    });
    return out;
  };
  MAP_MODE.boundsLl = boxes((data.figures || {}).map_tiles, true);
  MAP_MODE.boundsPx = boxes(data.figures.map, false);
  const farm = {w: Infinity, s: Infinity, e: -Infinity, n: -Infinity};
  Object.keys(MAP_MODE.boundsLl).forEach(id => {
    const box = MAP_MODE.boundsLl[id];
    farm.w = Math.min(farm.w, box.w);
    farm.s = Math.min(farm.s, box.s);
    farm.e = Math.max(farm.e, box.e);
    farm.n = Math.max(farm.n, box.n);
  });
  MAP_MODE.farm = Number.isFinite(farm.w) ? farm : null;
}

/* Heights: a phone gets a map it can still see the fields on, and the tile map
   takes its height from the card width so it never letterboxes. */
function mapHeight() {
  const el = document.getElementById("map");
  const width = (el && el.clientWidth) || 0;
  return Math.round(Math.max(300, Math.min(620, width * 0.55)));
}

function sizeTileMap() {
  const el = document.getElementById("map");
  if (!el || !el._fullLayout) return;
  const update = {};
  const height = mapHeight();
  if (Math.abs((el._fullLayout.height || 0) - height) > 1) update.height = height;
  if (el.clientWidth > 0 && Math.abs((el._fullLayout.width || 0) - el.clientWidth) > 1) {
    update.width = el.clientWidth;
  }
  if (Object.keys(update).length) {
    return Plotly.relayout(el, update).then(positionMapLabels).catch(() => {});
  }
  return Promise.resolve();
}

function sameRange(a, b) {
  if (!a || !b || a.length !== 2 || b.length !== 2) return false;
  const tolerance = Math.max(1e-9, Math.abs(b[1] - b[0]) * 1e-6);
  return Math.abs(a[0] - b[0]) <= tolerance && Math.abs(a[1] - b[1]) <= tolerance;
}

/* The designed view of the embedded mosaic, re-derived when the card width
   changes. Once the user has zoomed, their ranges win — only the height is
   re-derived, so the imagery never stretches. "Has the user zoomed" is read
   from the live ranges rather than a flag: a wheel zoom does not emit the
   relayout event a flag would have to hang on. */
function fitMap(divId, key, figure) {
  const el = document.getElementById(divId);
  const geometry = mapGeometry(key, figure);
  if (!el || !el._fullLayout || !geometry) return;
  const fl = el._fullLayout;
  if (!fl.xaxis || !fl.xaxis._length) return;
  const zoomed = !sameRange(fl.xaxis.range, geometry.x)
    || !sameRange(fl.yaxis.range, geometry.y);
  const xr = zoomed && fl.xaxis.range ? fl.xaxis.range : geometry.x;
  const yr = zoomed && fl.yaxis.range ? fl.yaxis.range : geometry.y;
  if (!xr || !yr || !xr.length || !yr.length) return;
  const height = Math.round(fl.xaxis._length * (yr[1] - yr[0]) / (xr[1] - xr[0]));
  if (!height || height < 140) return;
  const update = {height: height};
  if (!zoomed) {
    // Copies: Plotly adopts and mutates the arrays it is given, and the
    // designed range has to survive for the next reset.
    update["xaxis.range"] = geometry.x.slice();
    update["yaxis.range"] = geometry.y.slice();
  }
  if (narrow()) {
    if (el.dataset.fitted !== "1" && geometry.annotations.length) {
      // A phone map is ~350 px wide. The bottom-left caption ("Regional view…")
      // collides with the imagery credit, so drop it — the section heading
      // already says it — and keep the credit and the north arrow.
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
  const annotationsChanged = !!update.annotations;
  if (Math.abs((fl.height || 0) - height) > 1 || annotationsChanged || !zoomed) {
    Plotly.relayout(el, update);
  }
}

/* ------------------------------------------------------------------ camera */

function farmCamera(bounds, padding) {
  const map = mapInstance();
  if (!map || !bounds) return null;
  try {
    return map.cameraForBounds([[bounds.w, bounds.s], [bounds.e, bounds.n]], {padding: padding});
  } catch (error) {
    return null;
  }
}

function fitFarmView() {
  const camera = farmCamera(MAP_MODE.farm, 26);
  const el = document.getElementById("map");
  if (!camera || !camera.center || !el) return;
  Plotly.relayout(el, {
    "map.center": {lon: camera.center.lng, lat: camera.center.lat},
    "map.zoom": camera.zoom,
  });
}

/* Static ranges that frame one field with the box's own aspect, so
   scaleanchor has nothing left to expand. */
function staticFieldRanges(box) {
  const el = document.getElementById("map");
  const fl = el && el._fullLayout;
  if (!fl || !fl.xaxis || !fl.yaxis) return null;
  const ratio = (fl.xaxis._length || 1) / (fl.yaxis._length || 1);
  let x0 = box.w, x1 = box.e, y0 = box.s, y1 = box.n;
  const padX = Math.max((x1 - x0) * 0.14, 70);
  const padY = Math.max((y1 - y0) * 0.14, 70);
  x0 -= padX; x1 += padX; y0 -= padY; y1 += padY;
  const spanX = x1 - x0, spanY = y1 - y0;
  if (spanX / spanY > ratio) {
    const mid = (y0 + y1) / 2, half = spanX / ratio / 2;
    y0 = mid - half; y1 = mid + half;
  } else {
    const mid = (x0 + x1) / 2, half = spanY * ratio / 2;
    x0 = mid - half; x1 = mid + half;
  }
  return {x: [x0, x1], y: [y0, y1]};
}

function setStaticRanges(x, y) {
  const el = document.getElementById("map");
  if (!el) return null;
  return Plotly.relayout(el, {"xaxis.range": x.slice(), "yaxis.range": y.slice()});
}

/* Plotly's uirevision keeps the map instance across a year change, but it also
   re-derives the zoom from the new figure's boxes, which nudged the camera by
   a third of a zoom level on every redraw. Reading the camera before the draw
   and putting it back afterwards is exact, and costs one relayout. */
function restoreCamera(camera) {
  const el = document.getElementById("map");
  const layout = el && el._fullLayout && el._fullLayout.map;
  if (!camera || !layout || !layout.center) return;
  const moved = Math.abs((layout.zoom || 0) - camera.zoom) > 0.005
    || Math.abs(layout.center.lon - camera.center.lon) > 1e-6
    || Math.abs(layout.center.lat - camera.center.lat) > 1e-6;
  if (moved) Plotly.relayout(el, {"map.zoom": camera.zoom, "map.center": camera.center});
}

/* One field in view, or the whole farm. Called from the dropdown, a table row,
   and a polygon click, so all three behave the same way. */
function zoomToField(fieldId) {
  const el = document.getElementById("map");
  if (!el || !el._fullLayout) return;
  if (!fieldId) {
    resetMapView();
    return;
  }
  if (MAP_MODE.name === "tiles") {
    const box = MAP_MODE.boundsLl[fieldId];
    if (!box) return;
    const camera = farmCamera(box, 40);
    if (!camera || !camera.center) return;
    Plotly.relayout(el, {
      "map.center": {lon: camera.center.lng, lat: camera.center.lat},
      "map.zoom": camera.zoom,
    });
    return;
  }
  const box = MAP_MODE.boundsPx[fieldId];
  const ranges = box ? staticFieldRanges(box) : null;
  if (ranges) setStaticRanges(ranges.x, ranges.y);
}

function mapZoomStep(delta) {
  const el = document.getElementById("map");
  if (!el || !el._fullLayout) return;
  if (MAP_MODE.name === "tiles") {
    const zoom = Number((el._fullLayout.map || {}).zoom);
    if (!Number.isFinite(zoom)) return;
    Plotly.relayout(el, {"map.zoom": Math.max(2, Math.min(19, zoom + delta))});
    return;
  }
  const fl = el._fullLayout;
  if (!fl.xaxis || !fl.xaxis.range || !fl.yaxis.range) return;
  const xr = fl.xaxis.range.slice(), yr = fl.yaxis.range.slice();
  const factor = delta > 0 ? 0.5 : 2;
  const cx = (xr[0] + xr[1]) / 2, cy = (yr[0] + yr[1]) / 2;
  setStaticRanges(
    [cx - (cx - xr[0]) * factor, cx + (xr[1] - cx) * factor],
    [cy - (cy - yr[0]) * factor, cy + (yr[1] - cy) * factor],
  );
}

function resetMapView() {
  if (MAP_MODE.name === "tiles") {
    fitFarmView();
    return;
  }
  const figure = (block() && block().figures.map) || null;
  const key = "map:" + STATE.year;
  const geometry = mapGeometry(key, figure);
  if (!geometry) return;
  setStaticRanges(geometry.x, geometry.y);
  const el = document.getElementById("map");
  el.dataset.fitted = "";
  fitMap("map", key, figure);
}

/* ------------------------------------------------------- hit test, tooltip */

/* MapLibre owns the pointer, so Plotly never emits hover or click for a map
   trace. Hit-testing the polygons the traces already carry is the honest way
   to keep click-to-select, and it costs one ray cast per field. */
function pointInRing(x, y, xs, ys) {
  let inside = false;
  for (let i = 0, j = xs.length - 1; i < xs.length; j = i, i += 1) {
    const xi = xs[i], yi = ys[i], xj = xs[j], yj = ys[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/* The embedded mosaic is a cartesian plot, but Plotly only hovers a scatter
   trace's points or outline — not the inside of a filled polygon — so the same
   ray cast serves it, in projected metres instead of degrees. */
function fieldAtPixel(el, clientX, clientY) {
  const fl = el && el._fullLayout;
  if (!fl || !fl.xaxis || !fl.xaxis.p2c || !fl.yaxis || !fl.yaxis.p2c) return null;
  const rect = el.getBoundingClientRect();
  const x = fl.xaxis.p2c(clientX - rect.left - fl.xaxis._offset);
  const y = fl.yaxis.p2c(clientY - rect.top - fl.yaxis._offset);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  const traces = el.data || [];
  for (let index = 0; index < traces.length; index += 1) {
    const trace = traces[index];
    const id = trace.ids && trace.ids.length ? trace.ids[0] : null;
    if (!id || !trace.x || !trace.y) continue;
    if (pointInRing(x, y, trace.x, trace.y)) return id;
  }
  return null;
}

function fieldAtLonLat(lon, lat) {
  const el = document.getElementById("map");
  const traces = (el && el.data) || [];
  for (let index = 0; index < traces.length; index += 1) {
    const trace = traces[index];
    const id = trace.ids && trace.ids.length ? trace.ids[0] : null;
    if (!id || !trace.lon || !trace.lat) continue;
    if (pointInRing(lon, lat, trace.lon, trace.lat)) return id;
  }
  return null;
}

function hideMapTip() {
  const tip = document.getElementById("map-tip");
  if (tip) tip.hidden = true;
}

/* x and y are relative to the map shell, so the tooltip follows the cursor
   inside its own card instead of escaping into the page. */
function showMapTip(fieldId, x, y) {
  const tip = document.getElementById("map-tip");
  const shell = document.getElementById("map-shell");
  if (!tip || !shell) return;
  if (!fieldId) { tip.hidden = true; return; }
  const html = (MAP_BASE && MAP_BASE.hoverById && MAP_BASE.hoverById[fieldId])
    || `<b>${esc(fieldId)}</b>`;
  tip.innerHTML = html;
  tip.hidden = false;
  const width = tip.offsetWidth, height = tip.offsetHeight;
  let left = x + 14, top = y + 14;
  if (left + width > shell.clientWidth - 6) left = Math.max(6, x - width - 14);
  if (top + height > shell.clientHeight - 6) top = Math.max(6, y - height - 14);
  tip.style.left = `${Math.round(left)}px`;
  tip.style.top = `${Math.round(top)}px`;
}

/* ---------------------------------------------------------------- labels */

function clearMapLabels() {
  const layer = document.getElementById("map-labels");
  if (layer) layer.innerHTML = "";
  MAP_MODE.labels = [];
}

function buildMapLabels() {
  clearMapLabels();
  const layer = document.getElementById("map-labels");
  const el = document.getElementById("map");
  if (!layer || !el || MAP_MODE.name !== "tiles") return;
  const seen = {};
  (el.data || []).forEach(trace => {
    const id = trace.ids && trace.ids.length ? trace.ids[0] : null;
    if (!id || seen[id] || !trace.lon || !trace.lon.length) return;
    seen[id] = true;
    let west = Infinity, east = -Infinity, north = -Infinity;
    for (let i = 0; i < trace.lon.length; i += 1) {
      if (trace.lon[i] === null || trace.lat[i] === null) continue;
      west = Math.min(west, trace.lon[i]);
      east = Math.max(east, trace.lon[i]);
      north = Math.max(north, trace.lat[i]);
    }
    if (!Number.isFinite(west)) return;
    const span = document.createElement("span");
    span.textContent = id;
    span.hidden = true;
    layer.appendChild(span);
    MAP_MODE.labels.push({el: span, lon: (west + east) / 2, lat: north});
  });
  positionMapLabels();
}

function positionMapLabels() {
  const map = mapInstance();
  if (!map || !MAP_MODE.labels.length) return;
  MAP_MODE.labels.forEach(item => {
    try {
      const point = map.project([item.lon, item.lat]);
      item.el.style.left = `${Math.round(point.x)}px`;
      item.el.style.top = `${Math.round(point.y)}px`;
    } catch (error) { /* map not laid out yet */ }
    item.el.hidden = true;
  });
  // Ten short labels over a county: a greedy first pass that skips anything
  // overlapping an already-placed label keeps them readable without a layout
  // engine, and the zoomed-in view shows only the fields in frame.
  const placed = [];
  MAP_MODE.labels.forEach(item => {
    const left = parseFloat(item.el.style.left);
    const top = parseFloat(item.el.style.top);
    if (!Number.isFinite(left) || !Number.isFinite(top)) return;
    const width = item.el.offsetWidth || 54;
    const box = {x0: left - width / 2, x1: left + width / 2, y0: top - 13, y1: top};
    if (box.x1 < 0 || box.x0 > (map.getCanvas().clientWidth || 0)) return;
    if (box.y1 < 0 || box.y0 > (map.getCanvas().clientHeight || 0)) return;
    if (placed.some(other => !(box.x1 < other.x0 || box.x0 > other.x1
                               || box.y1 < other.y0 || box.y0 > other.y1))) return;
    placed.push(box);
    item.el.hidden = false;
  });
}

function wireStaticMap() {
  const el = document.getElementById("map");
  if (!el || el.__farmWired) return;
  el.__farmWired = true;
  let pressed = null;
  el.addEventListener("mousedown", event => {
    pressed = {x: event.clientX, y: event.clientY};
    hideMapTip();
  });
  // Plotly's drag layer stops the mouseup from bubbling back to this div, so
  // the pick hangs on the click it still emits — with a movement guard,
  // because a pan or a box zoom ends in a click at the release point too.
  el.addEventListener("click", event => {
    const from = pressed;
    pressed = null;
    const moved = from ? Math.abs(event.clientX - from.x) + Math.abs(event.clientY - from.y) : 0;
    if (moved > 6) return;
    const id = fieldAtPixel(el, event.clientX, event.clientY);
    if (id) setField(id, {scroll: false});
  });
  el.addEventListener("mousemove", event => {
    if (pressed) return;
    const id = fieldAtPixel(el, event.clientX, event.clientY);
    el.style.cursor = id ? "pointer" : "";
    if (!id) { hideMapTip(); return; }
    const rect = el.getBoundingClientRect();
    showMapTip(id, event.clientX - rect.left, event.clientY - rect.top);
  });
  el.addEventListener("mouseleave", () => {
    hideMapTip();
    el.style.cursor = "";
  });
}

/* --------------------------------------------------------------- gestures */

/* MapLibre's attribution control is an overlay: on a 340 px map it wraps to two
   lines and covers the southern fields. The provider's credit is a licence
   term, not decoration, so it moves to a caption directly under the map where
   it is always readable and can never hide data. */
function moveAttributionToCaption(map) {
  (map._controls || []).slice().forEach(control => {
    const container = control && control._container;
    if (container && container.className && String(container.className).indexOf("maplibregl-ctrl-attrib") >= 0) {
      try { map.removeControl(control); } catch (error) { container.remove(); }
      if (container.parentNode) container.remove();
    }
  });
  const style = map.getStyle && map.getStyle();
  const source = style && style.sources && style.sources.esri;
  const credit = document.getElementById("map-credit");
  if (credit && source && source.attribution) {
    credit.hidden = false;
    credit.textContent = `${source.attribution}. Tiles stream from Esri World Imagery.`;
  }
}

function wireTileMap() {
  const map = mapInstance();
  if (!map || map.__farmWired) return;
  map.__farmWired = true;
  moveAttributionToCaption(map);

  // On a phone one finger has to scroll the page. MapLibre's cooperative mode
  // asks for two, and draws its own prompt when someone tries one.
  if (narrow() || window.matchMedia("(any-pointer: coarse)").matches) {
    try {
      map.cooperativeGestures.enable();
      const hint = document.getElementById("map-hint");
      if (hint) {
        hint.hidden = false;
        hint.textContent = "Two fingers to move and zoom the map; one finger scrolls the page. "
          + "The buttons zoom in, zoom out, and fit every field.";
      }
    } catch (error) { /* older MapLibre: plain gestures still work */ }
  }

  map.on("click", event => {
    const id = fieldAtLonLat(event.lngLat.lng, event.lngLat.lat);
    hideMapTip();
    // Selecting from the map zooms but does not scroll: the user is looking at
    // the map, and the zoom is the feedback.
    if (id) setField(id, {scroll: false});
  });
  map.on("mousemove", event => {
    const id = fieldAtLonLat(event.lngLat.lng, event.lngLat.lat);
    map.getCanvas().style.cursor = id ? "pointer" : "";
    if (!id) { hideMapTip(); return; }
    const point = map.project(event.lngLat);
    showMapTip(id, point.x, point.y);
  });
  map.on("mouseout", hideMapTip);
  map.on("move", positionMapLabels);
  map.on("zoom", positionMapLabels);
  map.on("resize", positionMapLabels);
}

/* One tile is enough to know whether the imagery is reachable. Done after the
   first paint, in parallel, so a working map is never delayed by the check. */
function tileTemplate() {
  const data = PAYLOAD.years[YEARS[0]] || {};
  const figure = (data.figures || {}).map_tiles;
  const style = figure && figure.layout && figure.layout.map && figure.layout.map.style;
  const source = style && style.sources && style.sources.esri;
  return source && source.tiles && source.tiles[0] ? source.tiles[0] : null;
}

function tileUrlAt(template, lon, lat, zoom) {
  const span = Math.pow(2, zoom);
  const x = Math.floor((lon + 180) / 360 * span);
  const radians = lat * Math.PI / 180;
  const y = Math.floor((1 - Math.log(Math.tan(radians) + 1 / Math.cos(radians)) / Math.PI) / 2 * span);
  return template
    .replace("{z}", zoom)
    .replace("{x}", Math.max(0, Math.min(span - 1, x)))
    .replace("{y}", Math.max(0, Math.min(span - 1, y)));
}

function probeTileAccess() {
  const template = tileTemplate();
  const farm = MAP_MODE.farm;
  if (!template || !farm) return Promise.resolve(false);
  const url = tileUrlAt(template, (farm.w + farm.e) / 2, (farm.s + farm.n) / 2, 13);
  return new Promise(resolve => {
    const image = new Image();
    let settled = false;
    const done = value => { if (!settled) { settled = true; resolve(value); } };
    const timer = setTimeout(() => done(false), 6000);
    image.onload = () => { clearTimeout(timer); done(true); };
    image.onerror = () => { clearTimeout(timer); done(false); };
    image.referrerPolicy = "no-referrer";
    image.src = url;
  });
}

function fallBackToStatic() {
  MAP_MODE.name = "static";
  MAP_MODE.fitted = false;
  MAP_MODE.drawn = false;
  const note = document.getElementById("map-offline");
  if (note) {
    note.hidden = false;
    note.textContent = "The imagery tiles could not be reached, so the map shows the basemap "
      + "embedded at build time. Zoom, pan, and Reset view all still work on it; zooming in "
      + "magnifies that mosaic rather than fetching sharper imagery.";
  }
  if (STATE.year !== null) render(STATE.year);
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

  if (MAP_MODE.name === "tiles") {
    sizeTileMap();
  } else {
    fitMap("map", "map:" + STATE.year, block().figures.map);
  }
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
    positionMapLabels();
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
  renderFieldPixels(fieldId);
  applyBands();
}

/* ------------------------------------------------------- inside the field */

const PIXEL = {
  field: null, layer: "ndvi", scene: null, soil: true, decoded: null, raster: null, token: 0
};
const PIXEL_IMAGES = new Map();
const PIXEL_ZONES = [
  {id: 1, color: "#C62828", label: ">10 % below the median"},
  {id: 2, color: "#EFE7C6", label: "within 10 %"},
  {id: 3, color: "#2E7D32", label: ">10 % above"}
];
/* Five steps, not a gradient: "weak in 4 of 5 years" is a count, and a colour
   that names the count stops the reader estimating a shade. */
const PIXEL_WEAK = ["#F7F4E6", "#EFE0BE", "#EFB366", "#D9694B", "#9E0142"];
const PIXEL_WEAK_YEARS = 3;
/* Only the biggest map units get a label on the map. The rest are still in the
   hover and the note, and a crowded map names nothing. */
const PIXEL_MAX_LABELS = 6;
const PIXEL_CLOUD = [232, 232, 232];
const PIXEL_UNKNOWN = [186, 186, 186];

function hexRgb(hex) {
  const raw = hex.replace("#", "");
  const full = raw.length === 3 ? raw.split("").map(c => c + c).join("") : raw;
  return [
    parseInt(full.slice(0, 2), 16),
    parseInt(full.slice(2, 4), 16),
    parseInt(full.slice(4, 6), 16)
  ];
}
/* The page's own NDVI ramp, sampled to the number of levels the build stored,
   so a pixel map and an NDVI bar never disagree about what green means. */
function rampRgb(colors, t) {
  const pos = Math.max(0, Math.min(1, t)) * (colors.length - 1);
  const index = Math.min(colors.length - 2, Math.floor(pos));
  const left = hexRgb(colors[index]);
  const right = hexRgb(colors[index + 1]);
  const fraction = pos - index;
  return [0, 1, 2].map(i => Math.round(left[i] + (right[i] - left[i]) * fraction));
}
function ndviStops(levels) {
  const stops = [];
  for (let step = 0; step < levels; step += 1) {
    stops.push(rampRgb(NDVI_COLORS, levels === 1 ? 0.5 : step / (levels - 1)));
  }
  return stops;
}
function pixelRecord(fieldId) {
  return ((PAYLOAD.meta.fieldpixels || {})[fieldId]) || null;
}
function pixelScenes(rec) {
  return ((rec && rec.scenes) || {})[String(STATE.year)] || [];
}
function pixelScene(rec) {
  const scenes = pixelScenes(rec);
  if (!scenes.length) return null;
  const chosen = scenes.filter(scene => scene.date === PIXEL.scene)[0];
  if (chosen) return chosen;
  const peak = scenes.filter(scene => scene.peak)[0];
  return peak || scenes[scenes.length - 1];
}

/* One decode per overlay, kept for the session: switching layers re-paints
   from memory, switching scenes decodes once. */
function decodeImage(uri) {
  if (PIXEL_IMAGES.has(uri)) {
    const cached = PIXEL_IMAGES.get(uri);
    PIXEL_IMAGES.delete(uri);   // re-insert: Map keeps insertion order, so the
    PIXEL_IMAGES.set(uri, cached);  // front is the least recently used entry
    return cached;
  }
  {
    PIXEL_IMAGES.set(uri, new Promise(resolve => {
      const image = new Image();
      image.onload = () => {
        const canvas = document.createElement("canvas");
        canvas.width = image.naturalWidth;
        canvas.height = image.naturalHeight;
        const context = canvas.getContext("2d", {willReadFrequently: true});
        context.drawImage(image, 0, 0);
        resolve({
          width: canvas.width,
          height: canvas.height,
          image,
          data: context.getImageData(0, 0, canvas.width, canvas.height).data
        });
      };
      image.onerror = () => resolve(null);
      image.src = uri;
    }));
  }
  // A decoded scene is 170 KB on a phone; a grower browsing a season must not
  // accumulate 400 of them. Sixteen covers the scenes of a year plus the
  // multi-year layer and the basemap.
  while (PIXEL_IMAGES.size > 16) PIXEL_IMAGES.delete(PIXEL_IMAGES.keys().next().value);
  return PIXEL_IMAGES.get(uri);
}

function renderFieldPixels(fieldId) {
  const rec = pixelRecord(fieldId);
  PIXEL.field = fieldId;
  PIXEL.decoded = null;
  PIXEL.raster = null;
  PIXEL.token += 1;
  const map = document.getElementById("pixel-map");
  const empty = document.getElementById("pixel-empty");
  if (!rec || !rec.available) {
    map.style.display = "none";
    ["pixel-scene", "pixel-table", "pixel-notes", "pixel-legend", "pixel-caption"]
      .forEach(id => { const el = document.getElementById(id); if (el) el.innerHTML = ""; });
    empty.hidden = false;
    empty.textContent = `No 10 m Sentinel-2 scenes for ${fieldId}, so there is nothing to show inside it.`;
    return;
  }
  empty.hidden = true;
  map.style.display = "";
  pixelSceneOptions(rec);
  pixelRaster(rec).then(raster => { if (PIXEL.field === fieldId) PIXEL.raster = raster; });
  pixelDraw();
}

function pixelSceneOptions(rec) {
  const select = document.getElementById("pixel-scene");
  const scenes = pixelScenes(rec);
  const active = pixelScene(rec);
  select.innerHTML = scenes.map(scene =>
    `<option value="${esc(scene.date)}">${esc(shortDate(scene.date))}`
    + `${scene.peak ? " · peak" : ""} · median ${fmt(scene.median, 2)}</option>`
  ).join("") || `<option value="">no clear scene</option>`;
  if (active) select.value = active.date;
  select.disabled = !scenes.length || PIXEL.layer === "consistency";
}

function pixelDraw() {
  const rec = pixelRecord(PIXEL.field);
  if (!rec || !rec.available) return;
  const scene = pixelScene(rec);
  const source = PIXEL.layer === "consistency" ? rec.consistency : scene;
  const empty = document.getElementById("pixel-empty");
  if (!source) {
    empty.hidden = false;
    empty.textContent = `No clear Sentinel-2 scene for ${PIXEL.field} in ${STATE.year}.`;
    return;
  }
  empty.hidden = true;
  const token = ++PIXEL.token;
  decodeImage(source.overlay).then(decoded => {
    if (token !== PIXEL.token || !decoded) return;
    PIXEL.decoded = decoded;
    paintPixels(rec, scene, decoded);
    drawPixelBase(rec);
    drawSoil(rec);
    pixelLegend(rec, scene);
    pixelCaption(rec, scene);
    pixelTable(rec, scene);
    pixelNotes(rec);
  });
}

function paintPixels(rec, scene, decoded) {
  const n = rec.frame.n;
  const canvas = document.getElementById("pixel-canvas");
  canvas.width = n;
  canvas.height = n;
  const context = canvas.getContext("2d");
  if (decoded.width !== n || decoded.height !== n) {
    context.clearRect(0, 0, n, n);
    return;
  }
  const image = context.createImageData(n, n);
  const out = image.data;
  const src = decoded.data;
  const layer = PIXEL.layer;
  const levels = rec.levels || 8;
  const ramp = ndviStops(levels);
  const weak = PIXEL_WEAK.map(hexRgb);
  const zones = PIXEL_ZONES.map(zone => hexRgb(zone.color));

  for (let cell = 0; cell < n * n; cell += 1) {
    const source = cell * 4;
    const target = cell * 4;
    const alpha = src[source + 3];
    if (alpha === 0) continue;  // outside the field: the imagery shows through
    if (alpha === 120) {
      // Cloud-masked: a light veil, not a hole and not a low NDVI reading.
      // The reader has to see that the pixel was not measured.
      out[target] = PIXEL_CLOUD[0];
      out[target + 1] = PIXEL_CLOUD[1];
      out[target + 2] = PIXEL_CLOUD[2];
      out[target + 3] = 120;
      continue;
    }
    let rgb = null;
    let cover = layer === "ndvi" ? 200 : 212;
    if (layer === "ndvi") {
      const level = src[source];
      if (level > 0) rgb = ramp[Math.min(level, levels) - 1];
    } else if (layer === "zones") {
      const zone = src[source + 1];
      if (zone >= 1 && zone <= 3) rgb = zones[zone - 1];
    } else {
      const years = src[source + 1];
      const count = Math.min(5, Math.max(0, src[source]));
      if (years < PIXEL_WEAK_YEARS) {
        rgb = PIXEL_UNKNOWN;
        cover = 92;
      } else if (count === 0) {
        // Never weak in a clear year: leave the imagery and the soil lines
        // showing. A wash over the whole field would say nothing about where
        // the weakness is, which is the only question this layer answers.
        continue;
      } else {
        rgb = weak[count - 1];
        // A one-year dip is noise on most fields, so it is a wash the imagery
        // and the soil lines still read through; a four-year pattern is nearly
        // solid, because that is the thing the panel is for.
        cover = count >= 3 ? 226 : (count === 2 ? 168 : 132);
      }
    }
    if (!rgb) continue;
    out[target] = rgb[0];
    out[target + 1] = rgb[1];
    out[target + 2] = rgb[2];
    out[target + 3] = cover;
  }
  context.putImageData(image, 0, 0);
}

function drawPixelBase(rec) {
  const n = rec.frame.n;
  const canvas = document.getElementById("pixel-base");
  canvas.width = n;
  canvas.height = n;
  const context = canvas.getContext("2d");
  context.fillStyle = "#20261f";
  context.fillRect(0, 0, n, n);
  if (!rec.basemap) return;
  const frame = rec.frame;
  decodeImage(rec.basemap.source).then(decoded => {
    if (!decoded || canvas.width !== n) return;
    const {west, south, east, north} = rec.basemap;
    const scaleX = decoded.width / (east - west);
    const scaleY = decoded.height / (north - south);
    context.imageSmoothingEnabled = true;
    context.drawImage(
      decoded.image,
      (frame.west - west) * scaleX,
      (north - frame.north) * scaleY,
      n * frame.px * scaleX,
      n * frame.px * scaleY,
      0, 0, n, n
    );
  });
}

/* Soil boundaries arrive as flat integer deltas in tenths of a cell. */
function ringPath(flat) {
  let x = 0, y = 0;
  const parts = [];
  for (let index = 0; index < flat.length; index += 2) {
    if (index === 0) {
      x = flat[0] / 10;
      y = flat[1] / 10;
      parts.push(`M${x.toFixed(1)} ${y.toFixed(1)}`);
    } else {
      x += flat[index] / 10;
      y += flat[index + 1] / 10;
      parts.push(`L${x.toFixed(1)} ${y.toFixed(1)}`);
    }
  }
  return parts.join(" ");
}

/* A phone map is 340 px wide: three labels, and only the number that matters
   most after the name. The full text is still on the desktop map and in hover. */
function pixelSoilLabel(soil, label) {
  if (!narrow()) return label.text;
  const unit = soil.units[label.index] || {};
  if (unit.om_pct !== null && unit.om_pct !== undefined) {
    return `${unit.name} · ${fmt(unit.om_pct, 1)}% OM`;
  }
  return unit.name;
}

function drawSoil(rec) {
  const svg = document.getElementById("pixel-soil-svg");
  const labels = document.getElementById("pixel-labels");
  const soil = rec.soil;
  svg.innerHTML = "";
  labels.innerHTML = "";
  const show = PIXEL.soil && soil && soil.lines && soil.lines.length;
  svg.style.display = show ? "" : "none";
  labels.style.display = show ? "" : "none";
  if (!show) return;
  const n = rec.frame.n;
  svg.setAttribute("viewBox", `0 0 ${n} ${n}`);
  const data = soil.lines.map(ringPath).join(" ");
  svg.innerHTML =
    `<path class="halo" d="${data}"></path><path class="line" d="${data}"></path>`;

  // Labels: biggest unit first; a label that would collide with one already
  // placed is dropped rather than drawn on top of it.
  const map = document.getElementById("pixel-map");
  const boxWidth = map.clientWidth || 1;
  const boxHeight = map.clientHeight || 1;
  const scale = boxWidth / n;
  const placed = [];
  const gap = 3;
  soil.labels
    .map(label => Object.assign({}, label, {acres: ((soil.units[label.index] || {}).acres) || 0}))
    .sort((left, right) => right.acres - left.acres)
    .slice(0, narrow() ? 3 : PIXEL_MAX_LABELS)
    .forEach(label => {
      const span = document.createElement("span");
      span.textContent = pixelSoilLabel(soil, label);
      labels.appendChild(span);
      const width = span.offsetWidth;
      const height = span.offsetHeight;
      // Clamp inside the map: a label hanging off the edge names nothing.
      const centreX = Math.min(
        Math.max(label.at[0] * scale, width / 2 + 2),
        Math.max(width / 2 + 2, boxWidth - width / 2 - 2)
      );
      const centreY = Math.min(
        Math.max(label.at[1] * scale, height / 2 + 2),
        Math.max(height / 2 + 2, boxHeight - height / 2 - 2)
      );
      span.style.left = `${centreX}px`;
      span.style.top = `${centreY}px`;
      const box = {
        left: centreX - width / 2 - gap,
        right: centreX + width / 2 + gap,
        top: centreY - height / 2 - gap,
        bottom: centreY + height / 2 + gap
      };
      const clash = placed.some(other =>
        !(box.right < other.left || box.left > other.right
          || box.bottom < other.top || box.top > other.bottom)
      );
      if (clash) { span.remove(); return; }
      placed.push(box);
    });
}

function pixelLegend(rec, scene) {
  const legend = document.getElementById("pixel-legend");
  if (PIXEL.layer === "ndvi") {
    const levels = rec.levels || 8;
    const stops = ndviStops(levels).map(rgb => `rgb(${rgb.join(",")})`);
    legend.innerHTML =
      `<span class="scale" style="background: linear-gradient(90deg, ${stops.join(", ")})"></span>`
      + `<span>NDVI ${fmt(scene.lo, 2)}–${fmt(scene.hi, 2)} in this scene`
      + ` (field median ${fmt(scene.median, 2)})</span>`
      + `<span class="swatch"><span class="dot" style="background:#E8E8E8"></span>cloud-masked</span>`;
    return;
  }
  if (PIXEL.layer === "zones") {
    legend.innerHTML = PIXEL_ZONES.map(zone =>
      `<span class="swatch"><span class="dot" style="background:${zone.color}"></span>${esc(zone.label)}</span>`
    ).join("")
      + `<span class="swatch"><span class="dot" style="background:#E8E8E8"></span>cloud-masked</span>`;
    return;
  }
  legend.innerHTML = PIXEL_WEAK.map((color, index) =>
    `<span class="swatch"><span class="dot" style="background:${color}"></span>`
    + `weak in ${index + 1} of ${rec.consistency.years}</span>`
  ).join("")
    + `<span class="swatch"><span class="dot" style="background:#BABABA"></span>`
    + `under ${PIXEL_WEAK_YEARS} clear years</span>`;
}

function pixelCaption(rec, scene) {
  const caption = document.getElementById("pixel-caption");
  const soilOn = PIXEL.soil && rec.soil;
  if (PIXEL.layer === "consistency") {
    const acres = rec.consistency.acres;
    caption.innerHTML =
      `Each year's peak scene on this grid, each pixel tested against that year's own field median. `
      + `<b>${fmt(acres.persistent, 0)} ac</b> were more than 10 % below in `
      + `${PIXEL_WEAK_YEARS} or more of ${rec.consistency.years} years; `
      + `${fmt(acres.once, 0)} ac were weak in one year, which is as often weather or a pass `
      + `artefact as soil.`
      + (soilOn ? " White lines are SSURGO map-unit boundaries." : "");
    return;
  }
  caption.innerHTML =
    `<b>${esc(shortDate(scene.date))}</b> · field median ${fmt(scene.median, 2)} · `
    + `10–90 % ${fmt(scene.p10, 2)}–${fmt(scene.p90, 2)} · `
    + `${fmt(scene.weak_pct, 0)} % of the clear field is more than 10 % below the median · `
    + `${fmt(scene.cloud_pct, 0)} % cloud-masked.`
    + (soilOn ? " White lines are SSURGO map-unit boundaries." : "");
}

function pixelTable(rec, scene) {
  const table = document.getElementById("pixel-table");
  if (PIXEL.layer === "consistency") {
    const acres = rec.consistency.acres;
    const total = acres.known || 1;
    const rows = [1, 2, 3, 4, 5].map(count => {
      const value = acres[`weak_${count}`] || 0;
      return `<tr>
        <td><span style="display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;`
        + `background:${PIXEL_WEAK[count - 1]}"></span>Weak in ${count} of ${rec.consistency.years}</td>
        <td class="num">${fmt(value, 1)}</td>
        <td class="num">${fmt((value / total) * 100, 0)}</td>
      </tr>`;
    }).join("");
    table.innerHTML =
      `<thead><tr><th>Recurrence</th><th>Acres</th><th>% clear</th></tr></thead>`
      + `<tbody>${rows}
        <tr><td><b>Persistent (${PIXEL_WEAK_YEARS}+ years)</b></td>
          <td class="num"><b>${fmt(acres.persistent, 1)}</b></td>
          <td class="num"><b>${fmt(rec.consistency.persistent_pct, 0)}</b></td></tr>
      </tbody>`;
    return;
  }
  const field = scene.acres.field || 1;
  const rows = [
    {label: "Below (>10 % under)", key: "below"},
    {label: "Near median", key: "near"},
    {label: "Above (>10 % over)", key: "above"}
  ].map(zone => {
    const value = scene.acres[zone.key] || 0;
    const mean = (scene.means || {})[zone.key];
    const delta = mean === null || mean === undefined || !scene.median
      ? null
      : (mean / scene.median - 1) * 100;
    return `<tr>
      <td>${zone.label}</td>
      <td class="num">${fmt(value, 1)}</td>
      <td class="num">${fmt((value / field) * 100, 0)}</td>
      <td class="num">${mean === null || mean === undefined ? "-" : fmt(mean, 2)}</td>
      <td class="num">${delta === null ? "-" : signed(delta, 0) + " %"}</td>
    </tr>`;
  }).join("");
  table.innerHTML =
    `<thead><tr><th>Zone</th><th>Acres</th><th>% field</th><th>Mean NDVI</th><th>vs median</th></tr></thead>`
    + `<tbody>${rows}
      <tr><td class="muted">No clear pixel</td>
        <td class="num">${fmt(scene.acres.field - scene.acres.clear, 1)}</td>
        <td class="num">${fmt(((scene.acres.field - scene.acres.clear) / field) * 100, 0)}</td>
        <td class="num">-</td><td class="num">-</td></tr>
    </tbody>`;
}

function pixelNotes(rec) {
  const list = document.getElementById("pixel-notes");
  document.getElementById("pixel-caveat").textContent = rec.caveat || "";
  if (!rec.notes || !rec.notes.length) {
    list.innerHTML = `<li class="small">No zone in this field is weak in three years, so nothing `
      + `recurs enough to act on. The multi-year layer still shows the individual years.</li>`;
    return;
  }
  list.innerHTML = rec.notes.map(note =>
    `<li class="${note.acres < 6 ? "small" : ""}">${note.text}`
    + `<span class="suggest"><b>Suggested:</b> ${esc(note.suggestion)}</span></li>`
  ).join("");
}

function pixelRaster(rec) {
  if (!rec.soil || !rec.soil.raster) return Promise.resolve(null);
  return decodeImage(rec.soil.raster);
}

function wirePixelHover() {
  const canvas = document.getElementById("pixel-canvas");
  const tip = document.getElementById("pixel-tip");
  const map = document.getElementById("pixel-map");
  canvas.addEventListener("mousemove", event => {
    const rec = pixelRecord(PIXEL.field);
    if (!rec || !rec.available || !PIXEL.decoded) { tip.hidden = true; return; }
    const rect = canvas.getBoundingClientRect();
    const n = rec.frame.n;
    const x = Math.floor(((event.clientX - rect.left) / rect.width) * n);
    const y = Math.floor(((event.clientY - rect.top) / rect.height) * n);
    if (x < 0 || y < 0 || x >= n || y >= n) { tip.hidden = true; return; }
    const offset = (y * n + x) * 4;
    const data = PIXEL.decoded.data;
    const alpha = data[offset + 3];
    if (alpha === 0) { tip.hidden = true; return; }
    const scene = pixelScene(rec);
    const lines = [];
    if (alpha === 120) {
      lines.push("<b>Cloud-masked</b>", "not measured in this scene");
    } else if (PIXEL.layer === "ndvi") {
      const levels = rec.levels || 8;
      const value = scene.lo
        + ((data[offset] - 1) / Math.max(1, levels - 1)) * (scene.hi - scene.lo);
      lines.push(`<b>NDVI ${fmt(value, 2)}</b>`, `field median ${fmt(scene.median, 2)}`);
    } else if (PIXEL.layer === "zones") {
      const zone = data[offset + 1];
      const label = zone === 1 ? "Below the median"
        : zone === 2 ? "Near the median" : "Above the median";
      lines.push(`<b>${label}</b>`, `${esc(shortDate(scene.date))} · median ${fmt(scene.median, 2)}`);
    } else {
      const count = data[offset];
      const years = data[offset + 1];
      if (count === 0) {
        lines.push(`<b>Not weak in any of ${years} clear years</b>`,
          "no recurring shortfall here");
      } else {
        lines.push(`<b>Weak in ${count} of ${years} clear years</b>`,
          count >= PIXEL_WEAK_YEARS ? "persistent, worth scouting"
            : "once or twice: weather or a pass artefact");
      }
    }
    if (PIXEL.raster && rec.soil && rec.soil.units) {
      const unit = rec.soil.units[PIXEL.raster.data[offset] - 1];
      if (unit) {
        lines.push(esc(unit.name + (unit.drainage ? ` · ${unit.drainage.toLowerCase()}` : "")));
      }
    }
    tip.innerHTML = lines.join("<br>");
    const box = map.getBoundingClientRect();
    const left = event.clientX - box.left + 12;
    const top = event.clientY - box.top + 12;
    tip.style.left = `${Math.max(2, Math.min(left, box.width - 190))}px`;
    tip.style.top = `${Math.max(2, Math.min(top, box.height - 74))}px`;
    tip.hidden = false;
  });
  canvas.addEventListener("mouseleave", () => { tip.hidden = true; });
}

/* Exact merged 10 m cells, in lon/lat. The grid is already the data's own
   resolution, so an export that follows cell edges is the geometry the
   analysis actually used — no contour smoothing to imply a precision the
   pixels do not have. */
function pixelExport() {
  const rec = pixelRecord(PIXEL.field);
  if (!rec || !rec.available || !PIXEL.decoded) return;
  const n = rec.frame.n;
  const frame = rec.frame;
  const src = PIXEL.decoded.data;
  const consistency = PIXEL.layer === "consistency";
  const scene = pixelScene(rec);
  const isWeak = (x, y) => {
    const offset = (y * n + x) * 4;
    if (!src[offset + 3]) return false;
    return consistency ? src[offset] >= PIXEL_WEAK_YEARS : src[offset + 1] === 1;
  };

  // Greedy merge: horizontal runs, then runs that repeat on the next row.
  const rects = [];
  let open = new Map();
  for (let y = 0; y < n; y += 1) {
    const next = new Map();
    let start = -1;
    for (let x = 0; x <= n; x += 1) {
      const on = x < n && isWeak(x, y);
      if (on && start < 0) start = x;
      if (!on && start >= 0) {
        const key = `${start}:${x}`;
        const existing = open.get(key);
        if (existing) {
          existing.y1 = y + 1;
          next.set(key, existing);
        } else {
          const rect = {x0: start, x1: x, y0: y, y1: y + 1};
          rects.push(rect);
          next.set(key, rect);
        }
        start = -1;
      }
    }
    open = next;
  }
  if (!rects.length) {
    const caption = document.getElementById("pixel-caption");
    caption.innerHTML = caption.innerHTML
      + ` <b>Nothing to export: this layer has no weak cells.</b>`;
    return;
  }

  const RADIUS = 6378137;
  const lonAt = x => ((frame.west + x * frame.px) / RADIUS) * 180 / Math.PI;
  const latAt = y => {
    const northing = frame.north - y * frame.px;
    return (2 * Math.atan(Math.exp(northing / RADIUS)) - Math.PI / 2) * 180 / Math.PI;
  };
  const round = value => Math.round(value * 10000000) / 10000000;

  let acres = 0;
  const features = rects.map(rect => {
    const cellAcres = (rect.x1 - rect.x0) * (rect.y1 - rect.y0) * frame.cell_acres;
    acres += cellAcres;
    const west = round(lonAt(rect.x0));
    const east = round(lonAt(rect.x1));
    const north = round(latAt(rect.y0));
    const south = round(latAt(rect.y1));
    return {
      type: "Feature",
      properties: {field_id: PIXEL.field, acres: Math.round(cellAcres * 1000) / 1000},
      geometry: {type: "Polygon", coordinates: [[
        [west, south], [east, south], [east, north], [west, north], [west, south]
      ]]}
    };
  });

  const document_ = {
    type: "FeatureCollection",
    properties: {
      field_id: PIXEL.field,
      layer: consistency ? "multi-year persistent weak" : "below the field median",
      scene: consistency
        ? `peak scenes ${rec.consistency.span[0]}-${rec.consistency.span[1]}`
        : scene.date,
      threshold: consistency
        ? `NDVI < 0.9 x that year's field median in ${PIXEL_WEAK_YEARS}+ years`
        : "NDVI < 0.9 x the field median of that scene",
      method: "Sentinel-2 L2A red/NIR, 10 m, polygon- and SCL-cloud-masked, "
        + "pixels merged into axis-aligned boxes on the Web Mercator frame",
      cell_m: frame.cell_m,
      acres: Math.round(acres * 10) / 10,
      features: features.length,
      crs: "EPSG:4326",
      generated: new Date().toISOString().slice(0, 10)
    },
    features
  };

  const name = consistency
    ? `${PIXEL.field}_persistent_weak_${rec.consistency.span[0]}-${rec.consistency.span[1]}.geojson`
    : `${PIXEL.field}_weak_${scene.date}.geojson`;
  const blob = new Blob([JSON.stringify(document_)], {type: "application/geo+json"});
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 4000);

  document.getElementById("pixel-caption").innerHTML +=
    ` <b>Exported ${features.length} areas totalling ${fmt(acres, 1)} ac to ${esc(name)}.</b>`;
}

function wirePixelControls() {
  document.getElementById("pixel-modes").addEventListener("click", event => {
    const button = event.target.closest("button[data-layer]");
    if (!button) return;
    PIXEL.layer = button.dataset.layer;
    Array.prototype.forEach.call(
      document.querySelectorAll("#pixel-modes button"),
      other => other.setAttribute("aria-pressed", String(other === button))
    );
    document.getElementById("pixel-scene").disabled = PIXEL.layer === "consistency";
    pixelDraw();
  });
  document.getElementById("pixel-scene").addEventListener("change", event => {
    PIXEL.scene = event.target.value || null;
    pixelDraw();
  });
  document.getElementById("pixel-soil").addEventListener("click", event => {
    PIXEL.soil = !PIXEL.soil;
    event.currentTarget.setAttribute("aria-pressed", String(PIXEL.soil));
    const rec = pixelRecord(PIXEL.field);
    if (!rec || !rec.available) return;
    drawSoil(rec);
    pixelCaption(rec, pixelScene(rec));
  });
  document.getElementById("pixel-export").addEventListener("click", pixelExport);
  wirePixelHover();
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
    const base = (MAP_BASE && MAP_BASE.baseOpacity) || 0.8;
    const opacity = ids.map(id => !id ? 1
      : (!fieldId ? base : (id === fieldId ? Math.min(1, base + 0.18) : 0.3)));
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
  // Dropdown, table row, and polygon click all land here, so all three frame
  // the field the same way. A plain re-render passes zoom: false, because the
  // camera belongs to the user once they have moved it.
  if (opts.zoom !== false) zoomToField(STATE.field);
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
  const traces = activeMapFigure(data).data || [];
  const ids = traces.map(trace => (trace.ids && trace.ids.length) ? trace.ids[0] : null);
  const first = traces.find(trace => trace.ids && trace.ids.length);
  MAP_BASE = {
    ids: ids.slice(),
    hover: traces.map(trace => trace.hovertemplate || ""),
    fill: traces.map(trace => trace.fillcolor || "#BDBDBD"),
    // The tooltip is HTML we own, so a per-field lookup beats re-scanning the
    // trace list on every mouse move.
    hoverById: traces.reduce((out, trace, index) => {
      const id = ids[index];
      if (id && !out[id]) out[id] = (trace.hovertemplate || "").replace("<extra></extra>", "");
      return out;
    }, {}),
    baseOpacity: (first && typeof first.opacity === "number") ? first.opacity : 0.8,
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
    MAP_BASE.ids.forEach((id, index) => {
      if (id) MAP_BASE.hoverById[id] = (MAP_BASE.hover[index] || "").replace("<extra></extra>", "");
    });
    Plotly.restyle("map", {fillcolor: MAP_BASE.fill, hovertemplate: MAP_BASE.hover});
    updateMapLegend(null);
    return;
  }
  const fill = MAP_BASE.ids.map((id, index) => {
    if (!id) return MAP_BASE.fill[index];
    const item = (rec.ndvi || {})[id];
    return ndviColor(item ? item.value : null);
  });
  const hover = MAP_BASE.ids.map((id, index) => (id ? monthlyHover(id, rec) : MAP_BASE.hover[index]));
  // The tile map has no Plotly hover, so the tooltip reads this map instead.
  MAP_BASE.ids.forEach((id, index) => {
    if (id) MAP_BASE.hoverById[id] = String(hover[index]).replace("<extra></extra>", "");
  });
  Plotly.restyle("map", {fillcolor: fill, hovertemplate: hover});
  updateMapLegend(rec);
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
  const tiles = MAP_MODE.name === "tiles" && !!data.figures.map_tiles;
  const figure = tiles ? data.figures.map_tiles : data.figures.map;
  // Plotly turns MapLibre's own scroll handler off and zooms the camera from
  // its wheel listener, so the flag has to stay on for the tile map too —
  // without it the map simply refuses to zoom with a wheel or trackpad.
  const opts = {responsive: true, displayModeBar: false, scrollZoom: true};
  if (!tiles) mapGeometry("map:" + year, figure);
  const mapLayout = Object.assign({}, figure.layout);
  const baseImages = tiles ? [] : (PAYLOAD.meta.basemap_images || []);
  if (baseImages.length) mapLayout.images = baseImages;
  const mapEl = document.getElementById("map");
  mapEl.dataset.fitted = "";
  const camera = (tiles && mapEl._fullLayout && mapEl._fullLayout.map
                  && mapEl._fullLayout.map.center)
    ? {zoom: mapEl._fullLayout.map.zoom,
       center: {lon: mapEl._fullLayout.map.center.lon, lat: mapEl._fullLayout.map.center.lat}}
    : null;
  if (tiles) {
    // Draw at the size the card actually is. Reacting at the designed 780 px
    // and shrinking afterwards makes Plotly "preserve the bounds" twice, which
    // quietly inflated the zoom by ~0.35 every crop-year change.
    mapLayout.height = mapHeight();
    if (mapEl.clientWidth > 0) mapLayout.width = mapEl.clientWidth;
  }
  let mapDraw;
  if (tiles && !MAP_MODE.drawn) {
    MAP_MODE.drawn = true;
    mapDraw = Plotly.newPlot("map", [], mapLayout, opts)
      .then(() => styleReady(mapInstance()))
      .then(() => Plotly.react("map", figure.data, mapLayout, opts));
  } else {
    mapDraw = Plotly.react("map", figure.data, mapLayout, opts);
  }
  const drawn = [mapDraw];
  drawn.push(Plotly.react("ndvi", data.figures.ndvi.data, data.figures.ndvi.layout, opts));
  drawn.push(Plotly.react("scatter", data.figures.scatter.data, data.figures.scatter.layout, opts));
  drawn.push(Plotly.react("weather", data.figures.weather.data, data.figures.weather.layout, opts));
  if (data.figures.monthly_ndvi) {
    drawn.push(Plotly.react("monthly-ndvi", data.figures.monthly_ndvi.data,
                            data.figures.monthly_ndvi.layout, opts));
  } else {
    clearPlot("monthly-ndvi", "No monthly NDVI is available for this year.");
  }
  // captureMapBase reads the payload, not the DOM, and applyMonth() below
  // needs it, so it cannot wait for the draw.
  captureMapBase(data);
  captureMapBounds(data);
  const ready = Promise.all(drawn).then(() => {
    if (tiles) {
      wireTileMap();
      buildMapLabels();
      restoreCamera(camera);
      // The height has to be final before the farm is fitted: fitting a 780 px
      // tall box and then shrinking it to 620 clips the northern fields.
      sizeTileMap().then(() => {
        if (!MAP_MODE.fitted) { MAP_MODE.fitted = true; fitFarmView(); }
      });
    } else {
      clearMapLabels();
      hideMapTip();
      wireStaticMap();
      fitMap("map", "map:" + year, figure);
    }
    adaptFigures();
  }).catch(adaptFigures);
  renderKpis(data, null);
  renderFindings(data);
  renderSoil(data);
  renderRisk(data);
  renderGaps(data);
  document.getElementById("year-note").textContent =
    `${data.kpis.field_count} fields · ${fmt(data.kpis.acres, 0)} ac`;
  setField(STATE.field, { scroll: false, zoom: false });
  applyMonth();
  return ready;
}

(function init() {
  const meta = PAYLOAD.meta;
  // Chosen before the first draw: the figure, the gestures, and whether the
  // wheel belongs to Plotly or to MapLibre all follow from it.
  MAP_MODE.name = initialMapMode();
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

  document.getElementById("map-zoom-in").addEventListener("click", () => mapZoomStep(1));
  document.getElementById("map-zoom-out").addEventListener("click", () => mapZoomStep(-1));
  document.getElementById("map-reset").addEventListener("click", resetMapView);
  wirePixelControls();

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
    "The field map streams Esri World Imagery tiles, so its imagery sharpens as you zoom. " +
    "When the tiles cannot be reached — offline, or a copy opened straight from a file — the " +
    "same fields are drawn over a mosaic embedded at build time, which still zooms and pans " +
    "but magnifies a fixed image. Labels, hover, and click-to-select are the page's own: " +
    "MapLibre draws the polygons, so Plotly never sees the pointer on them.";
  render(yearSelect.value).then(() => {
    // One tile decides it. Offline, or behind a proxy that eats the imagery,
    // the page switches to the embedded mosaic instead of showing a blank map.
    if (MAP_MODE.name !== "tiles") return;
    return probeTileAccess().then(ok => { if (!ok) fallBackToStatic(); });
  });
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
