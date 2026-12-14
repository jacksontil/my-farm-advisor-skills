"""QA gates for the grower dashboard payload."""

from __future__ import annotations


def _number(value) -> bool:
    return isinstance(value, (int, float)) and value == value


def check_payload(payload: dict) -> dict:
    checks: list[dict] = []
    warnings: list[dict] = []

    meta = payload.get("meta", {})
    years = meta.get("years") or []
    checks.append(
        {
            "check": "years present",
            "status": "pass" if years else "fail",
            "detail": ", ".join(str(year) for year in years) or "no years",
        }
    )

    for key, block in payload.get("years", {}).items():
        figures = block.get("figures", {})
        missing = [name for name in ("map", "ndvi", "scatter", "weather") if not figures.get(name)]
        checks.append(
            {
                "check": f"{key}: figures",
                "status": "pass" if not missing else "fail",
                "detail": "all four figures" if not missing else f"missing {', '.join(missing)}",
            }
        )

        kpis = block.get("kpis", {})
        bad = [name for name, value in kpis.items() if value is None and name in ("field_count", "acres")]
        checks.append(
            {
                "check": f"{key}: kpis",
                "status": "pass" if not bad else "fail",
                "detail": "field count and acres present" if not bad else f"missing {', '.join(bad)}",
            }
        )

        if not block.get("findings"):
            checks.append({"check": f"{key}: findings", "status": "fail", "detail": "no findings"})
        else:
            checks.append(
                {
                    "check": f"{key}: findings",
                    "status": "pass",
                    "detail": f"{len(block['findings'])} sentences",
                }
            )

        unknowns = [
            row["field_id"]
            for row in block.get("risk_table", [])
            if row.get("risk") is None or not _number(row.get("risk"))
        ]
        checks.append(
            {
                "check": f"{key}: risk scores",
                "status": "pass" if not unknowns else "fail",
                "detail": "all ranked rows scored" if not unknowns else f"unscored {', '.join(unknowns)}",
            }
        )

        ndvi_n = kpis.get("ndvi_n", 0)
        soil_n = kpis.get("soil_n", 0)
        field_count = kpis.get("field_count", 0)
        if field_count and ndvi_n < field_count:
            warnings.append(
                {
                    "check": f"{key}: NDVI coverage",
                    "status": "warn",
                    "detail": f"{ndvi_n} of {field_count} fields have usable scenes",
                }
            )
        if field_count and soil_n < field_count:
            warnings.append(
                {
                    "check": f"{key}: soil coverage",
                    "status": "warn",
                    "detail": f"{soil_n} of {field_count} fields have SSURGO soil",
                }
            )

        correlation = block.get("correlation")
        if correlation and correlation.get("n", 0) < 3:
            warnings.append(
                {
                    "check": f"{key}: correlation sample",
                    "status": "warn",
                    "detail": f"n = {correlation['n']}",
                }
            )

        detail = block.get("field_detail") or {}
        fields = [row["field_id"] for row in block.get("field_summary", [])]
        missing_detail = [field_id for field_id in fields if field_id not in detail]
        incomplete = [
            field_id
            for field_id, record in detail.items()
            if not all(section in record for section in ("ndvi", "crop_history", "weather"))
        ]
        checks.append(
            {
                "check": f"{key}: field detail",
                "status": "pass" if not missing_detail and not incomplete else "fail",
                "detail": (
                    f"{len(detail)} field records"
                    if not missing_detail and not incomplete
                    else "missing "
                    + ", ".join(missing_detail + incomplete)
                ),
            }
        )
        no_weather = [field_id for field_id, record in detail.items() if not record.get("weather")]
        if no_weather:
            warnings.append(
                {
                    "check": f"{key}: field detail weather",
                    "status": "warn",
                    "detail": f"no season rows for {', '.join(no_weather)}",
                }
            )

        months = block.get("months") or {}
        expected = [str(month) for month in range(3, 12)]
        absent = [month for month in expected if month not in months]
        thin_ndvi = [
            month
            for month, record in months.items()
            if any(field_id not in (record.get("ndvi") or {}) for field_id in fields)
        ]
        no_rank = [month for month, record in months.items() if not isinstance(record.get("risk_table"), list)]
        checks.append(
            {
                "check": f"{key}: month view",
                "status": "pass" if not absent and not thin_ndvi and not no_rank else "fail",
                "detail": (
                    f"{len(months)} months"
                    if not absent and not thin_ndvi and not no_rank
                    else "missing months "
                    + ", ".join(absent + thin_ndvi + no_rank)
                ),
            }
        )
        monthly_figure = (block.get("figures") or {}).get("monthly_ndvi")
        if months and not monthly_figure:
            warnings.append(
                {
                    "check": f"{key}: monthly NDVI figure",
                    "status": "warn",
                    "detail": "no per-field monthly line",
                }
            )

    # The within-field panel is one record per field, stored once, and every
    # available record must carry the three layers the panel draws. A missing
    # overlay is a build fault, not a field with thin data.
    pixels = meta.get("fieldpixels") or {}
    rendered_fields = [
        row["field_id"]
        for block in (payload.get("years") or {}).values()
        for row in block.get("field_summary", [])
    ]
    unavailable = []
    incomplete = []
    for field_id in sorted(set(rendered_fields)):
        record = pixels.get(field_id)
        if not record or not record.get("available"):
            unavailable.append(field_id)
            continue
        scenes = record.get("scenes") or {}
        overlays = [scene.get("overlay") for year in scenes.values() for scene in year]
        if not overlays or not record.get("consistency", {}).get("overlay"):
            incomplete.append(field_id)
    checks.append(
        {
            "check": "within-field pixels",
            "status": "pass" if pixels and not incomplete else "fail",
            "detail": (
                f"{len(pixels)} field records, {sum(len(y) for r in pixels.values() for y in (r.get('scenes') or {}).values())} scene overlays"
                if pixels and not incomplete
                else "missing overlays for " + ", ".join(incomplete or ["every field"])
            ),
        }
    )
    if unavailable:
        warnings.append(
            {
                "check": "within-field coverage",
                "status": "warn",
                "detail": f"no pixel records for {', '.join(unavailable)}",
            }
        )

    failures = [item for item in checks if item["status"] == "fail"]
    return {
        "status": "pass" if not failures else "fail",
        "checks": checks,
        "warnings": warnings,
    }
