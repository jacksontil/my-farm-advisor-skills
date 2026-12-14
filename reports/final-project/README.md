# Final project — grower dashboard

The grower dashboard for the Iowa prototype grower (`ia-grower`, 10 fields,
6,409.2 ac, Kossuth County, 2021–2025). Full write-up:
[`../../DASHBOARD_INFO.md`](../../DASHBOARD_INFO.md).

## Where the page is

The generated dashboard lives in the runtime data root, not in this repository:

```text
$DATA_PIPELINE_DATA_ROOT/data-pipeline/shared/eda/grower-dashboard/ia-grower/
  ia-grower_dashboard.html          ~11.6 MB, one file; live imagery, 10 m pixel overlays, offline fallback
  ia-grower_dashboard_fields.csv    tidy per-field-year table
  ia-grower_dashboard_manifest.json inputs, QA, and the command that ran
```

`ia-grower_dashboard.html` is **deliberately not tracked here**. Generated
outputs outside skill example fixtures are excluded by
[`ASSET_POLICY.md`](../../ASSET_POLICY.md): repository content is instructions,
scripts, and small fixtures, never operational data or rendered runtime
artifacts. A build of a second grower would add megabytes to every clone for a
file that one command regenerates.

## Where it is published

<https://dashboard.tillemafarms.com/ia-grower/> — one host serving every grower
under its own path, with a generated index at `/`. Republishing after a rebuild
is one command:

```bash
./scripts/publish-grower-dashboard.sh                 # every rendered grower
./scripts/publish-grower-dashboard.sh --grower ia-grower
./scripts/publish-grower-dashboard.sh --dry-run       # validate and stage only
```

It refuses to ship an artifact that is under 1 MB, has no embedded payload or
basemap, or disagrees with its manifest (QA not `pass`, wrong grower, HTML older
than the build), then verifies `/` and `/ia-grower/` over HTTPS after the
deploy. Credentials stay in `~/.config/my-farm-advisor/publish.env`; nothing
generated is committed. Contract:
[`../../my-farm-advisor/eda/eda-grower-dashboard/GUIDE.md`](../../my-farm-advisor/eda/eda-grower-dashboard/GUIDE.md#publishing).

## Regenerating it

```bash
export DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime
cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"

"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m scripts.eda.grower_dashboard \
  --grower ia-grower \
  --years 2021-2025
```

Requires `plotly>=6.0` in addition to the pipeline environment. The build fetches
Esri World Imagery once to embed the offline basemap and embeds one WebP per
Sentinel-2 scene for the within-field view; at view time the page streams the
same tiles for sharp imagery and falls back to that mosaic when the network is
unavailable. Point `--grower` at any slug under
`$DATA_PIPELINE_DATA_ROOT/data-pipeline/growers/` to build another grower's
dashboard.

## What to look at

- The **field map** — soil score on a red-to-green ramp over embedded imagery.
  Click any field to open its drill-down.
- The **month slider** — `Season` is the full-season page; Mar–Nov show the
  season as of that month end. The map recolours by that month's NDVI (grey = no
  clear pass), the KPIs become rain/GDD/hot-days to date, and the fields-to-watch
  table is rebuilt from scenes through that date. `Play` steps through the season.
- The **field drill-down** — the season NDVI curve against the field's own
  multi-year mean and the farm mean, a sharp field-level satellite zoom, the
  2021–2025 crop history, the season weather storyline, the field's own monthly
  NDVI/rain/GDD strip, and soil components against the farm average. Clicking a
  crop-history row switches the crop year.
- The **soil components table** — each field's score broken into organic matter,
  pH, drainage, and AWC with weights and contributions, so the 0–100 index is
  auditable rather than a black box.
- The **fields to watch** table for 2024 and 2025 — wet-year ponding checks on
  `ia-csb-5`, `ia-csb-6`, and `ia-csb-4` (2024) and `ia-csb-6` (2025), capped at
  the three worst-affected fields.
- The **soil vs NDVI scatter** — no trend line is drawn, because |r| never
  reaches 0.4 with n = 10.

Method and limits: [`../../my-farm-advisor/eda/eda-grower-dashboard/GUIDE.md`](../../my-farm-advisor/eda/eda-grower-dashboard/GUIDE.md).
