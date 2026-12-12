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

    failures = [item for item in checks if item["status"] == "fail"]
    return {
        "status": "pass" if not failures else "fail",
        "checks": checks,
        "warnings": warnings,
    }
