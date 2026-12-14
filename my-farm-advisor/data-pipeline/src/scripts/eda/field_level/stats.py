"""Small statistical helpers with explicit effect sizes and Holm correction."""

from __future__ import annotations

import math
from itertools import combinations

import numpy as np
import pandas as pd
from scipy import stats


def holm_adjust(p_values: list[float]) -> list[float]:
    """Holm step-down adjustment, preserving the input order."""

    n = len(p_values)
    if n == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda item: item[1])
    adjusted = [1.0] * n
    running = 0.0
    for rank, (index, p_value) in enumerate(indexed):
        value = (n - rank) * float(p_value)
        running = max(running, value)
        adjusted[index] = min(1.0, running)
    return adjusted


def kruskal_test(frame: pd.DataFrame, value_col: str, group_col: str) -> dict:
    """Kruskal-Wallis test plus epsilon-squared effect size."""

    sub = frame[[value_col, group_col]].dropna()
    groups = [
        group[value_col].to_numpy(dtype=float)
        for _, group in sub.groupby(group_col, sort=True)
        if len(group) > 0
    ]
    result = {
        "test": "kruskal_wallis",
        "metric": value_col,
        "n": int(len(sub)),
        "n_groups": len(groups),
        "statistic": float("nan"),
        "p_value": float("nan"),
        "effect_size": float("nan"),
        "effect_size_name": "epsilon_squared",
    }
    if len(groups) < 2 or any(len(group) == 0 for group in groups):
        return result
    statistic, p_value = stats.kruskal(*groups)
    result["statistic"] = float(statistic)
    result["p_value"] = float(p_value)
    if len(sub) > 1:
        result["effect_size"] = float(statistic) / (len(sub) - 1)
    return result


def pairwise_mannwhitney(
    frame: pd.DataFrame,
    value_col: str,
    group_col: str,
) -> pd.DataFrame:
    """Pairwise Mann-Whitney U tests with Holm-adjusted p-values."""

    sub = frame[[value_col, group_col]].dropna()
    groups = {
        str(name): group[value_col].to_numpy(dtype=float)
        for name, group in sub.groupby(group_col, sort=True)
        if len(group) > 0
    }
    rows: list[dict] = []
    for left, right in combinations(sorted(groups), 2):
        a, b = groups[left], groups[right]
        try:
            statistic, p_value = stats.mannwhitneyu(a, b, alternative="two-sided")
        except ValueError:
            statistic, p_value = float("nan"), float("nan")
        rows.append(
            {
                "metric": value_col,
                "group_a": left,
                "group_b": right,
                "n_a": len(a),
                "n_b": len(b),
                "statistic": float(statistic),
                "p_value": float(p_value),
            }
        )
    if rows:
        adjusted = holm_adjust([row["p_value"] for row in rows])
        for row, value in zip(rows, adjusted):
            row["p_holm"] = value
    return pd.DataFrame(rows)


def spearman_test(
    frame: pd.DataFrame,
    x_col: str,
    y_col: str,
) -> dict:
    sub = frame[[x_col, y_col]].dropna()
    result = {
        "test": "spearman",
        "metric": f"{x_col} vs {y_col}",
        "n": int(len(sub)),
        "statistic": float("nan"),
        "p_value": float("nan"),
        "effect_size": float("nan"),
        "effect_size_name": "rho",
    }
    if len(sub) < 3:
        return result
    rho, p_value = stats.spearmanr(sub[x_col], sub[y_col])
    result["statistic"] = float(rho)
    result["p_value"] = float(p_value)
    result["effect_size"] = float(rho)
    return result


def format_p(value: float) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "p = n/a"
    if value < 0.001:
        return f"p = {value:.1e}"
    return f"p = {value:.3f}"
