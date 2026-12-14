"""Field-season storyline: one dashboard per field-year.

The workflow joins three per-field sources on a shared date axis:

* Sentinel-2 NDVI scene means (polygon-masked, not the buffered clip window);
* daily NASA POWER weather at the field centroid;
* the dominant USDA CDL crop for the year.

It writes a four-panel PNG plus an events JSON/CSV per field-year. It does not
write a narrative report or any interactive artifact.
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "0.1.0"
