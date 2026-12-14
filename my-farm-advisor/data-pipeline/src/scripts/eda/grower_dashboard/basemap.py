"""Satellite basemap for the dashboard map, embedded at build time.

The repository's map policy is Esri World Imagery (keyless XYZ, no account),
fetched through contextily. The dashboard embeds one mosaic as a PNG data URI
instead of loading tiles in the browser: the HTML stays self-contained, works
offline, and renders identically in every browser (MapLibre vector layers do
not render under headless SwiftShader, and tiles would otherwise be a view-time
network dependency).

If the fetch fails the dashboard degrades to polygons on a plain background;
a basemap must never break the report.
"""

from __future__ import annotations

import base64
import io
import math

import numpy as np

ESRI_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery"
    "/MapServer/tile/{z}/{y}/{x}"
)
ATTRIBUTION = (
    "Imagery (c) Esri, Maxar, Earthstar Geographics, and the GIS User Community"
)
MAX_PIXELS = 1600
FIELD_MAX_PIXELS = 760
FIELD_QUALITY = 80


def _zoom_for(bounds: tuple[float, float, float, float], max_pixels: int = MAX_PIXELS) -> int:
    """Largest zoom whose mosaic stays under ``max_pixels`` on the long side."""

    west, south, east, north = bounds
    # A field-level view can afford a tighter zoom than a whole-farm view: the
    # bounds are smaller, so the same pixel budget buys more ground detail.
    for zoom in (16, 15, 14, 13, 12, 11):
        tiles_x = (east - west) * 2**zoom / 360.0 * 2
        tiles_y = (
            math.asinh(math.tan(math.radians(north)))
            - math.asinh(math.tan(math.radians(south)))
        ) * 2**zoom / (2 * math.pi) * 2
        pixels = max(tiles_x, tiles_y) * 256
        if pixels <= max_pixels:
            return zoom
    return 11


def fetch_basemap(
    bounds: tuple[float, float, float, float],
    *,
    max_pixels: int = MAX_PIXELS,
    quality: int = 82,
) -> dict | None:
    """Return ``{"data_uri", "extent"}`` for the given bounding box.

    ``extent`` is ``(left, right, bottom, top)`` in EPSG:3857 — contextily's
    order, which is *not* ``(west, south, east, north)``. Callers that store it
    should name the edges rather than pass the tuple on. The defaults reproduce the whole-farm mosaic; the
    drill-down asks for smaller tiles (``max_pixels``) so ten field views do not
    outweigh the rest of the page.
    """

    try:
        import contextily as ctx
        from PIL import Image
    except ImportError:
        return None

    west, south, east, north = bounds
    if not (west < east and south < north):
        return None

    try:
        image, extent = ctx.bounds2img(
            west,
            south,
            east,
            north,
            zoom=_zoom_for(bounds, max_pixels),
            source=ESRI_URL,
            ll=True,
        )
    except Exception:  # tile outage, DNS, provider change
        return None

    if image is None or image.size == 0:
        return None

    array = np.asarray(image)
    if array.ndim == 3 and array.shape[2] == 4:
        rgb = Image.fromarray(array.astype("uint8"), mode="RGBA").convert("RGB")
    else:
        rgb = Image.fromarray(array.astype("uint8")).convert("RGB")
    # Keep the payload small without visible loss on a 1280 px mosaic.
    rgb.thumbnail((max_pixels, max_pixels), Image.LANCZOS)
    buffer = io.BytesIO()
    # JPEG keeps a county-scale mosaic around 400 KB; PNG of imagery is ~5x.
    rgb.save(buffer, format="JPEG", quality=quality, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")

    return {
        "data_uri": f"data:image/jpeg;base64,{encoded}",
        "extent": tuple(float(value) for value in extent),
    }
