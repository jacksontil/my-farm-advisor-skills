"""US state FIPS <-> USPS abbreviation helpers.

The geoadmin l2 county frames carry ``state_fips`` but not the postal
abbreviation, while farm metadata and CSB provenance carry the postal code.
Keeping one authoritative map here avoids the two drifting apart.
"""

from __future__ import annotations

from collections.abc import Iterable

STATE_ABBR_BY_FIPS: dict[str, str] = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO",
    "09": "CT", "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI",
    "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH",
    "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY",
}

STATE_NAME_BY_ABBR: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana",
    "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
    "ON": "Ontario", "QC": "Quebec",
}

FIPS_BY_STATE_ABBR: dict[str, str] = {
    abbr: fips for fips, abbr in STATE_ABBR_BY_FIPS.items()
}


def state_abbr_from_fips(value: object) -> str:
    """Return the USPS abbreviation for a state FIPS value, or ``""``.

    Accepts ``31``, ``"31"``, ``"031"`` and whitespace; unknown values return
    an empty string so callers can fall back explicitly.
    """
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none"}:
        return ""
    if text.endswith(".0"):
        text = text[:-2]
    if text.isdigit():
        # Normalise zero-padded forms ("031") to the canonical two digits.
        text = str(int(text))
    text = text.zfill(2)
    return STATE_ABBR_BY_FIPS.get(text, "")


def fips_from_state_abbr(value: object) -> str:
    """Return the two-digit state FIPS for a USPS abbreviation, or ``""``."""
    if value is None:
        return ""
    return FIPS_BY_STATE_ABBR.get(str(value).strip().upper(), "")


def resolve_state_fips_values(
    state_fips_values: Iterable[object] = (),
    state_abbr_values: Iterable[object] = (),
) -> list[str]:
    """Resolve CDL state coverage from FIPS and/or postal columns.

    Returns sorted unique two-digit FIPS strings. Raises ``ValueError`` when
    neither column yields a usable value: silently defaulting to one state
    would extract another state's crop history.
    """
    values: list[str] = []
    for value in state_fips_values:
        text = "" if value is None else str(value).strip()
        if text and text.lower() not in {"nan", "none"}:
            values.append(text)
    for value in state_abbr_values:
        fips = fips_from_state_abbr(value)
        if fips:
            values.append(fips)
    unique = sorted({value.zfill(2) for value in values if value})
    if not unique:
        raise ValueError(
            "cannot resolve CDL state coverage: boundary has no usable "
            "'state_fips' or 'state' values. Re-ingest the boundary with a "
            "state FIPS (USDA CSB: --state-fips) instead of defaulting to Iowa."
        )
    return unique


def state_from_geojson_document(document: object, fallback: str = "") -> str:
    """Return the first postal state found in a GeoJSON document's features."""
    if not isinstance(document, dict):
        return str(fallback or "").strip().upper()
    for feature in document.get("features", []) or []:
        if not isinstance(feature, dict):
            continue
        properties = feature.get("properties") or {}
        postal = str(properties.get("state") or "").strip().upper()
        if postal:
            return postal
        abbr = state_abbr_from_fips(properties.get("state_fips"))
        if abbr:
            return abbr
    return str(fallback or "").strip().upper()
