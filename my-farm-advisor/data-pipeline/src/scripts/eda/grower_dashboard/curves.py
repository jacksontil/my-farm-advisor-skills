"""Season NDVI curves on a fixed day grid.

The dashboard's drill-down compares one field's season against its own
multi-year average and against the farm. Scene dates are irregular (at most
about nine clear scenes a year), so a raw scene list cannot be averaged across
years: the curves have to share one x grid.

Rules:

* Offsets are days since March 1, so every year lands on the same axis without
  leap-year drift.
* Interpolation is linear between scenes and **clamped** outside the observed
  span. Holding the nearest scene value is honest about where evidence stops;
  extrapolating a straight line past the last scene would invent growth.
* The own-field average is **leave-one-out**: the mean of the other years, never
  including the year being compared. This matches the risk model, so a single
  odd year cannot hide inside its own baseline.
"""

from __future__ import annotations

from datetime import date

SEASON_START = (3, 1)
SEASON_END = (11, 30)
GRID_STEP_DAYS = 7


def season_start(year: int) -> date:
    return date(year, SEASON_START[0], SEASON_START[1])


def season_end(year: int) -> date:
    return date(year, SEASON_END[0], SEASON_END[1])


def season_length(year: int) -> int:
    """Days in the Mar 1 - Nov 30 window, inclusive."""

    return (season_end(year) - season_start(year)).days + 1


def grid_offsets(year: int, step: int = GRID_STEP_DAYS) -> list[int]:
    """Day offsets for the shared curve grid (always includes the last day)."""

    last = season_length(year) - 1
    offsets = list(range(0, last + 1, step))
    if offsets[-1] != last:
        offsets.append(last)
    return offsets


def offset_for(iso_day: str, year: int) -> int:
    """Days from March 1 to ``iso_day`` (negative before the window opens)."""

    return (date.fromisoformat(str(iso_day)[:10]) - season_start(year)).days


def _interpolate(points: list[tuple[int, float]], offsets: list[int]) -> list[float]:
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    if len(points) == 1:
        return [ys[0]] * len(offsets)

    curve: list[float] = []
    for offset in offsets:
        if offset <= xs[0]:
            curve.append(ys[0])
            continue
        if offset >= xs[-1]:
            curve.append(ys[-1])
            continue
        for index in range(1, len(xs)):
            if offset <= xs[index]:
                span = xs[index] - xs[index - 1]
                if span <= 0:
                    curve.append(ys[index])
                    break
                weight = (offset - xs[index - 1]) / span
                curve.append(ys[index - 1] + weight * (ys[index] - ys[index - 1]))
                break
    return curve


def season_curve(scenes: list[dict], year: int, offsets: list[int]) -> list[float] | None:
    """Interpolate one year's scene means onto ``offsets``.

    ``scenes`` are ``{"date": ISO, "mean": float}`` records. Returns ``None``
    when the field has no usable scenes that year.
    """

    points = sorted(
        (offset_for(scene["date"], year), round(float(scene["mean"]), 3))
        for scene in scenes
        if scene.get("mean") is not None
    )
    if not points:
        return None
    return [round(value, 3) for value in _interpolate(points, offsets)]


def average_curves(curves: list[list[float]], offsets: list[int]) -> list[float] | None:
    """Element-wise mean across curves, ignoring gaps at each position."""

    usable = [curve for curve in curves if curve]
    if not usable:
        return None
    width = len(offsets)
    result: list[float] = []
    for index in range(width):
        values = [curve[index] for curve in usable if index < len(curve)]
        result.append(round(sum(values) / len(values), 3) if values else 0.0)
    return result


def leave_one_out_mean(
    curves_by_year: dict[int, list[float] | None],
    offsets: list[int],
    exclude_year: int,
) -> list[float] | None:
    """Mean of every other year's curve (never the year being compared)."""

    return average_curves(
        [curve for year, curve in curves_by_year.items() if year != exclude_year and curve],
        offsets,
    )
