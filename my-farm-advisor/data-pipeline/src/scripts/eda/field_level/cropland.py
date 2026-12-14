"""CDL/cropland aggregation: dominant crop, shares, rotation, diversity."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .load import field_sort_key

CROP_ORDER = [
    "Corn",
    "Soybeans",
    "Winter Wheat",
    "Alfalfa",
    "Grass/Pasture",
    "Fallow/Idle",
    "Forest",
    "Open Water",
    "Unknown",
]

_PRIMARY_CROPS = {"Corn", "Soybeans"}


def dominant_crop_table(cdl: pd.DataFrame) -> pd.DataFrame:
    """One row per field-year with the dominant and runner-up CDL class."""

    keys = ["grower_slug", "farm_slug", "field_id", "year"]
    ordered = cdl.sort_values(
        keys + ["pixel_count", "crop_name"],
        ascending=[True, True, True, True, False, True],
    ).copy()
    ordered["_rank"] = ordered.groupby(keys, sort=False).cumcount() + 1

    top = ordered.loc[
        ordered["_rank"] == 1,
        keys + ["crop_code", "crop_name", "pixel_count", "pct"],
    ].rename(
        columns={
            "crop_code": "dominant_crop_code",
            "crop_name": "dominant_crop",
            "pixel_count": "dominant_pixels",
            "pct": "dominant_pct",
        }
    )
    second = ordered.loc[
        ordered["_rank"] == 2,
        keys + ["crop_name", "pct"],
    ].rename(
        columns={
            "crop_name": "runner_up_crop",
            "pct": "runner_up_pct",
        }
    )
    counts = (
        ordered.groupby(keys, sort=False)
        .size()
        .rename("n_classes")
        .reset_index()
    )
    result = (
        top.merge(second, on=keys, how="left")
        .merge(counts, on=keys, how="left")
        .sort_values(keys)
        .reset_index(drop=True)
    )
    result["year"] = result["year"].astype(int)
    return result


def crop_share(cdl: pd.DataFrame) -> pd.DataFrame:
    """Pixel-weighted CDL share for each grower/crop pair."""

    grouped = (
        cdl.groupby(["grower_slug", "state", "crop_name"], dropna=False)
        .agg(pixel_count=("pixel_count", "sum"))
        .reset_index()
    )
    totals = grouped.groupby("grower_slug")["pixel_count"].transform("sum")
    grouped["share_pct"] = 100.0 * grouped["pixel_count"] / totals
    grouped["crop_group"] = grouped["crop_name"].map(
        lambda crop: crop if crop in _PRIMARY_CROPS else "Other"
    )
    return grouped.sort_values(["grower_slug", "share_pct"], ascending=[True, False])


def grouped_crop_share(share: pd.DataFrame) -> pd.DataFrame:
    """Collapse minor classes into ``Other`` for the stacked-bar figure."""

    grouped = (
        share.groupby(["grower_slug", "state", "crop_group"], dropna=False)
        .agg(pixel_count=("pixel_count", "sum"), share_pct=("share_pct", "sum"))
        .reset_index()
    )
    grouped["crop_group"] = pd.Categorical(
        grouped["crop_group"], categories=["Corn", "Soybeans", "Other"], ordered=True
    )
    return grouped.sort_values(["grower_slug", "crop_group"])


def rotation_table(cdl: pd.DataFrame) -> pd.DataFrame:
    """Per-field rotation sequence, distinct dominant classes, and entropy."""

    dominant = dominant_crop_table(cdl)
    dominant = dominant.sort_values(["grower_slug", "farm_slug", "field_id", "year"])
    rotation = (
        dominant.groupby(["grower_slug", "farm_slug", "field_id"], dropna=False)
        .agg(
            distinct_dominant=("dominant_crop", "nunique"),
            sequence=("dominant_crop", lambda values: "-".join(str(v) for v in values)),
            min_purity=("dominant_pct", "min"),
            mean_purity=("dominant_pct", "mean"),
            n_years=("year", "nunique"),
        )
        .reset_index()
    )
    rotation["continuous_corn"] = (
        (rotation["distinct_dominant"] == 1)
        & rotation["sequence"].str.startswith("Corn")
    )
    rotation["has_corn_and_soy"] = (
        rotation["sequence"].str.contains("Corn", regex=False)
        & rotation["sequence"].str.contains("Soybeans", regex=False)
    )
    rotation = (
        rotation.assign(_field_key=rotation["field_id"].map(field_sort_key))
        .sort_values(["grower_slug", "farm_slug", "_field_key"])
        .drop(columns="_field_key")
        .reset_index(drop=True)
    )

    keys = ["grower_slug", "farm_slug", "field_id"]
    composition = cdl.pivot_table(
        index=keys,
        columns="crop_name",
        values="pixel_count",
        aggfunc="sum",
        fill_value=0.0,
    )
    probability = composition.div(composition.sum(axis=1).replace(0, np.nan), axis=0)
    entropy = -(probability * np.log2(probability.where(probability > 0))).sum(axis=1)
    stats = pd.DataFrame(
        {
            "entropy_bits": entropy,
            "n_classes": (composition > 0).sum(axis=1),
        }
    ).reset_index()
    return rotation.merge(stats, on=keys, how="left")


def rotation_summary(rotation: pd.DataFrame) -> pd.DataFrame:
    """Grower-level rotation counts used in the story-check table."""

    grouped = (
        rotation.groupby(["grower_slug"], dropna=False)
        .agg(
            n_fields=("field_id", "nunique"),
            continuous_corn_fields=("continuous_corn", "sum"),
            corn_soy_fields=("has_corn_and_soy", "sum"),
            mean_distinct_dominant=("distinct_dominant", "mean"),
            mean_entropy_bits=("entropy_bits", "mean"),
            min_purity=("min_purity", "min"),
        )
        .reset_index()
    )
    return grouped.sort_values("grower_slug")
