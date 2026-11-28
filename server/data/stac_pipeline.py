"""
ORBITAL STAC & Earth Observation Data Pipeline
Fetches Copernicus Sentinel-2 optical scene metadata and imagery tiles.

IMPORTANT: No fake NIR synthesis. No simulated fallback data.
If real data is unavailable, the system reports it honestly.
"""

import requests
import numpy as np
from typing import Dict, Any, List
from json import dumps
import io
from PIL import Image

from urllib.parse import urljoin, urlsplit

COPERNICUS_STAC_URL = "https://stac.dataspace.copernicus.eu/v1/search"


class CatalogUnavailable(Exception):
    pass


def query_stac_scenes(lat, lon, start_year, end_year, max_cloud_cover=20, geometry=None):
    """Read up to 300 catalogue records. Return the sample and its coverage explicitly."""
    params = {"collections": "sentinel-2-l2a", "limit": 100,
              "datetime": f"{start_year}-01-01T00:00:00Z/{end_year}-12-31T23:59:59Z",
              "filter-lang": "cql2-text", "filter": f"eo:cloud_cover <= {float(max_cloud_cover)}"}
    if geometry:
        params["intersects"] = dumps({k: geometry[k] for k in ("type", "coordinates")})
    else:
        params["bbox"] = ",".join(map(str, [max(-180, lon-.05), max(-90, lat-.05),
                                             min(180, lon+.05), min(90, lat+.05)]))
    url = COPERNICUS_STAC_URL
    scenes = {}
    try:
        for _ in range(3):
            response = requests.get(url, params=params, timeout=8, allow_redirects=False)
            if response.status_code != 200:
                raise CatalogUnavailable("Catalogue request failed.")
            page = response.json()
            for feature in page["features"]:
                props = feature["properties"]
                scenes[feature["id"]] = {"id": feature["id"], "platform": props.get("platform") or "Sentinel-2",
                    "datetime": props.get("datetime") or "", "cloud_cover": props.get("eo:cloud_cover"),
                    "source": "Copernicus Data Space"}
            url = next((link["href"] for link in page.get("links", []) if link.get("rel") == "next"), None)
            if not url:
                break
            # Pagination stays on the official HTTPS search endpoint.
            url = urljoin(COPERNICUS_STAC_URL, url)
            target = urlsplit(url)
            if (target.scheme, target.netloc, target.path) != ("https", "stac.dataspace.copernicus.eu", "/v1/search"):
                raise CatalogUnavailable("Unsupported catalogue continuation.")
            params = None
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        raise CatalogUnavailable("Catalogue unavailable.") from exc
    return {"scenes": list(scenes.values()), "truncated": bool(url), "status": "available"}


def fetch_tile_spectral_matrix(
    lat: float,
    lon: float,
    year: int,
    grid_size: int = 32
) -> Dict[str, Any]:
    """
    Fetches real tile image for the coordinate and year, extracts RGB channels.
    
    NOTE: This provides RGB from rendered satellite mosaics (e.g., EOX Sentinel-2 cloudless).
    These are true-color composites, but they do NOT contain real multispectral bands.
    Real multispectral analysis requires Earth Engine integration.
    
    IMPORTANT: No fake NIR synthesis. The 'nir' channel is OMITTED when we don't have
    real NIR data. Any analysis using NIR must check for this.
    """
    # Calculate Web Mercator tile coordinates at zoom 12
    zoom = 12
    n = 2.0 ** zoom
    lat_rad = np.radians(lat)
    xtile = int((lon + 180.0) / 360.0 * n)
    ytile = int((1.0 - np.arcsinh(np.tan(lat_rad)) / np.pi) / 2.0 * n)

    tile_url = None
    if year >= 2017:
        y_clamped = min(max(year, 2017), 2024)
        tile_url = f"https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-{y_clamped}_3857/default/GoogleMapsCompatible/{zoom}/{ytile}/{xtile}.jpg"
    else:
        y_clamped = max(2005, min(2016, year))
        tile_url = f"https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/{y_clamped}-06-20/GoogleMapsCompatible_Level9/8/{int(ytile/16)}/{int(xtile/16)}.jpg"

    try:
        resp = requests.get(tile_url, timeout=4, headers={"User-Agent": "ORBITAL/2.0"})
        if resp.status_code == 200:
            img = Image.open(io.BytesIO(resp.content)).convert('RGB')
            img_resized = img.resize((grid_size, grid_size), Image.Resampling.BILINEAR)
            arr = np.array(img_resized)
            red = arr[:, :, 0]
            green = arr[:, :, 1]
            blue = arr[:, :, 2]

            return {
                "red": red,
                "green": green,
                "blue": blue,
                # NO fake NIR synthesis — if you need NIR, use Earth Engine
                "nir": None,
                "status": "real_rgb",
                "data_source": "EOX Sentinel-2 Cloudless Mosaic" if year >= 2017 else "NASA GIBS MODIS",
                "tile_url": tile_url,
                "warning": "RGB only — no real multispectral bands. NDVI requires Earth Engine integration.",
            }
    except Exception:
        pass

    # Total failure — return honest unavailable status
    return {
        "red": None,
        "green": None,
        "blue": None,
        "nir": None,
        "status": "unavailable",
        "data_source": "none",
        "tile_url": tile_url,
        "warning": "Tile server unreachable. No data available.",
    }
