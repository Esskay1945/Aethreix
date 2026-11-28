"""
ORBITAL Earth Engine Integration

Provides real multispectral data extraction from:
- Sentinel-2 L2A (10m optical, bands B2/B3/B4/B8/B11/B12)
- Sentinel-1 SAR (C-band VV/VH polarization)
- Landsat-8/9 (30m optical)

Requires authentication: run `earthengine authenticate` first.
"""

import ee
import threading
import time
from typing import Dict, Any, Optional
import os


# ── Module-level state ──
_initialized = False
_init_error = None
_retry_after = 0.0
_init_lock = threading.Lock()


def _ensure_initialized():
    """Use configured credentials only. Retry transient failures after a cooldown."""
    global _initialized, _init_error, _retry_after
    with _init_lock:
        if _initialized or time.monotonic() < _retry_after:
            return _initialized
        project = os.getenv("EE_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT")
        if not project:
            _init_error = "Set EE_PROJECT_ID to enable Earth Engine."
            return False
        try:
            if os.getenv("EE_SERVICE_ACCOUNT") and os.getenv("EE_KEY_PATH"):
                creds = ee.ServiceAccountCredentials(os.environ["EE_SERVICE_ACCOUNT"], os.environ["EE_KEY_PATH"])
            else:
                creds = ee.data.get_persistent_credentials()
            ee.data.setDeadline(45_000)
            ee.Initialize(creds, project=project)
            _initialized = True
            _init_error = None
        except Exception:
            _init_error = "Earth Engine authentication or initialization failed. Check project access and credentials."
            _retry_after = time.monotonic() + 60
        return _initialized


def _resolve_aoi(lat, lon, buffer_m=5000, geojson_geom=None):
    if geojson_geom is None:
        return ee.Geometry.Point([lon, lat]).buffer(buffer_m)
    if geojson_geom["type"] == "Point":
        point = ee.Geometry.Point(geojson_geom["coordinates"])
        radius = geojson_geom.get("radius")
        return point.buffer(radius or 30)
    return ee.Geometry(geojson_geom)


def check_earth_engine_status() -> Dict[str, Any]:
    """Checks if Earth Engine API is authenticated and initialized."""
    if _ensure_initialized():
        return {
            "status": "connected",
            "message": "Earth Engine authenticated and ready.",
            "has_real_sar": True,
            "has_real_multispectral": True,
        }

    return {
        "status": "unconfigured",
        "message": f"Earth Engine not connected: {_init_error or 'Run earthengine authenticate'}",
        "has_real_sar": False,
        "has_real_multispectral": False,
    }


def _mask_s2_clouds(image):
    """Keep vegetation, bare ground and water using the L2A scene classification."""
    scl = image.select("SCL")
    return image.updateMask(scl.gte(4).And(scl.lte(6))).divide(10000)


def _get_s2_composite(aoi: ee.Geometry, year: int, max_cloud: int = 20):
    """
    Builds a cloud-masked Sentinel-2 L2A median composite for a given AOI and year.
    Returns (composite_image, scene_count, mean_cloud_pct) or raises if no data.
    """
    s2 = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(aoi)
        .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
        .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", max_cloud))
    )

    count = s2.size().getInfo()
    if count == 0:
        return None, 0, None

    # Compute mean cloud percentage across scenes
    mean_cloud = s2.aggregate_mean("CLOUDY_PIXEL_PERCENTAGE").getInfo()

    composite = s2.map(_mask_s2_clouds).median().setDefaultProjection(ee.Image(s2.sort("system:time_start").first()).select("B8").projection())
    return composite, count, mean_cloud


def get_sentinel2_composite(
    lat: float, lon: float, year: int, buffer_m: int = 5000,
    geojson_geom: Optional[Dict] = None
) -> Dict[str, Any]:
    """
    Retrieves a real Sentinel-2 L2A median composite for the given location and year.
    Returns band statistics (B2, B3, B4, B8, B11, B12) and computed indices.
    
    If geojson_geom is provided, analysis is clipped to the exact user-drawn polygon.
    """
    if not _ensure_initialized():
        return {"status": "unavailable", "error": _init_error}

    try:
        aoi = _resolve_aoi(lat, lon, buffer_m, geojson_geom)

        composite, count, mean_cloud = _get_s2_composite(aoi, year)

        if composite is None:
            return {
                "status": "no_data",
                "error": f"No Sentinel-2 scenes found for {year} at this location",
                "scene_count": 0,
            }

        return _index_stats(composite, aoi, year, count, mean_cloud, enhanced=False)
    except Exception:
        return {"status": "error", "error": "Earth Engine could not compute optical statistics."}


def _index_stats(composite, aoi, year, count, cloud, enhanced):
    bands = ["B2", "B3", "B4", "B8", "B11", "B12"]
    pairs = {"ndvi": ("B8", "B4"), "ndwi": ("B3", "B8"), "ndbi": ("B11", "B8")}
    if enhanced:
        pairs.update(ndmi=("B8", "B11"), nbr=("B8", "B12"), mndwi=("B3", "B11"))
    image = composite.select(bands)
    indices = list(pairs)
    for name, pair in pairs.items():
        image = image.addBands(composite.normalizedDifference(list(pair)).rename(name))
    if enhanced:
        red, nir, blue = (composite.select(b) for b in ("B4", "B8", "B2"))
        difference = nir.subtract(red)
        evi_den = nir.add(red.multiply(6)).subtract(blue.multiply(7.5)).add(1)
        evi = difference.multiply(2.5).divide(evi_den).updateMask(evi_den.neq(0))
        savi = difference.multiply(1.5).divide(nir.add(red).add(0.5))
        image = image.addBands(evi.rename("evi")).addBands(savi.rename("savi"))
        indices.extend(["evi", "savi"])
    values = image.reduceRegion(ee.Reducer.mean(), aoi, 10, maxPixels=1e8).getInfo()
    if any(values.get(name) is None for name in indices):
        return {"status": "no_data", "error": "No valid optical measurements for this area and year."}
    return {"status": "success", "year": year, "scene_count": count, "mean_cloud_pct": cloud,
            "indices": {name: round(values[name], 4) for name in indices},
            "bands": {name: values.get(name) for name in bands},
            "source": "Earth Engine Sentinel-2 L2A", "data_quality": "real_multispectral"}


def get_sentinel1_sar(
    lat: float, lon: float, year: int, buffer_m: int = 5000,
    geojson_geom: Optional[Dict] = None
) -> Dict[str, Any]:
    """
    Retrieves real Sentinel-1 SAR backscatter (VV + VH) for the given location and year.
    Returns mean backscatter in dB.
    
    If geojson_geom is provided, analysis is clipped to the exact user-drawn polygon.
    """
    if not _ensure_initialized():
        return {"status": "unavailable", "error": _init_error}

    try:
        aoi = _resolve_aoi(lat, lon, buffer_m, geojson_geom)

        s1 = (
            ee.ImageCollection("COPERNICUS/S1_GRD")
            .filterBounds(aoi)
            .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
            .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
            .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VH"))
            .filter(ee.Filter.eq("instrumentMode", "IW"))
            .select(["VV", "VH"])
        )

        count = s1.size().getInfo()
        if count == 0:
            return {
                "status": "no_data",
                "error": f"No Sentinel-1 SAR scenes found for {year}",
                "scene_count": 0,
            }

        composite = s1.median()

        stats = composite.reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=aoi,
            scale=10,
            maxPixels=1e8,
        ).getInfo()

        vv_db = stats.get("VV", None)
        vh_db = stats.get("VH", None)

        # VV/VH ratio (useful for structural classification)
        if vv_db is None or vh_db is None:
            return {"status": "no_data", "error": "No valid dual-polarization pixels."}
        vv_vh_ratio = vv_db - vh_db

        return {
            "status": "success",
            "source": "Google Earth Engine — Sentinel-1 GRD IW",
            "scene_count": count,
            "year": year,
            "backscatter": {
                "vv_db": round(vv_db, 2) if vv_db is not None else None,
                "vh_db": round(vh_db, 2) if vh_db is not None else None,
                "vv_vh_ratio_db": round(vv_vh_ratio, 2) if vv_vh_ratio is not None else None,
            },
            "interpretation": interpret_sar(vv_db, vh_db),
            "data_quality": "real_sar",
        }

    except Exception:
        return {"status": "error", "error": "Earth Engine could not complete this operation."}


def interpret_sar(vv_db: Optional[float], vh_db: Optional[float]) -> str:
    """Interprets SAR backscatter values into land cover hints."""
    if vv_db is None:
        return "No SAR data"

    if vv_db > -5:
        return "Strong backscatter — likely urban/built-up structures or metallic surfaces"
    elif vv_db > -10:
        return "Moderate backscatter — mixed urban/vegetation, agricultural land with structures"
    elif vv_db > -15:
        return "Low-moderate backscatter — agricultural fields, sparse vegetation"
    elif vv_db > -20:
        return "Low backscatter — smooth surfaces (water, bare soil, roads)"
    else:
        return "Very low backscatter — calm water body or very smooth terrain"


def get_bitemporal_indices(
    lat: float, lon: float, year_a: int, year_b: int, buffer_m: int = 5000,
    geojson_geom: Optional[Dict] = None
) -> Dict[str, Any]:
    """
    Performs TRUE PIXEL-LEVEL bi-temporal change detection using Earth Engine.

    Workflow:
    1. Build cloud-masked Sentinel-2 median composites for year_a and year_b.
    2. Compute pixel-level ΔNDVI, ΔNDBI, ΔNDWI difference images.
    3. Apply fixed thresholding to generate a binary change mask.
    4. Apply morphological cleanup (erosion + dilation) to remove noise.
    5. Vectorize the cleaned mask using reduceToVectors() into real GeoJSON polygons.
    6. Return the genuine change polygons, AOI-level statistics, and provenance metadata.
    """
    if not _ensure_initialized():
        return {"status": "unavailable", "error": _init_error}

    try:
        aoi = _resolve_aoi(lat, lon, buffer_m, geojson_geom)

        # ── Step 1: Build composites ──
        composite_a, count_a, cloud_a = _get_s2_composite(aoi, year_a)
        composite_b, count_b, cloud_b = _get_s2_composite(aoi, year_b)

        if composite_a is None or composite_b is None:
            return {
                "status": "partial",
                "error": "Could not retrieve Sentinel-2 data for one or both years",
                "year_a": {"status": "no_data" if composite_a is None else "success", "scene_count": count_a},
                "year_b": {"status": "no_data" if composite_b is None else "success", "scene_count": count_b},
            }

        # ── Step 2: Compute pixel-level index images ──
        ndvi_a = composite_a.normalizedDifference(["B8", "B4"]).rename("NDVI")
        ndwi_a = composite_a.normalizedDifference(["B3", "B8"]).rename("NDWI")
        ndbi_a = composite_a.normalizedDifference(["B11", "B8"]).rename("NDBI")

        ndvi_b = composite_b.normalizedDifference(["B8", "B4"]).rename("NDVI")
        ndwi_b = composite_b.normalizedDifference(["B3", "B8"]).rename("NDWI")
        ndbi_b = composite_b.normalizedDifference(["B11", "B8"]).rename("NDBI")

        # Pixel-level difference images
        delta_ndvi = ndvi_b.subtract(ndvi_a).rename("delta_ndvi")
        delta_ndwi = ndwi_b.subtract(ndwi_a).rename("delta_ndwi")
        delta_ndbi = ndbi_b.subtract(ndbi_a).rename("delta_ndbi")

        deltas = delta_ndvi.addBands(delta_ndwi).addBands(delta_ndbi)
        valid = deltas.mask().reduce(ee.Reducer.min())
        period_indices = (ndvi_a.rename("ndvi_baseline").addBands(ndvi_b.rename("ndvi_target"))
                          .addBands(ndbi_a.rename("ndbi_baseline")).addBands(ndbi_b.rename("ndbi_target"))
                          .addBands(ndwi_a.rename("ndwi_baseline")).addBands(ndwi_b.rename("ndwi_target")))
        grid = dict(geometry=aoi, scale=20, crs=composite_a.select("B8").projection(), maxPixels=1e8)
        stats = deltas.addBands(period_indices).updateMask(valid).reduceRegion(ee.Reducer.mean(), **grid).getInfo()
        if any(stats.get(b) is None for b in ("delta_ndvi", "delta_ndwi", "delta_ndbi")):
            return {"status": "no_data", "error": "No common valid pixels across the two periods."}
        ndvi_change, ndwi_change, ndbi_change = (stats[b] for b in ("delta_ndvi", "delta_ndwi", "delta_ndbi"))
        baseline_indices = {b: round(stats[b + "_baseline"], 4) for b in ("ndvi", "ndwi", "ndbi")}
        target_indices = {b: round(stats[b + "_target"], 4) for b in baseline_indices}

        flags = delta_ndvi.abs().gt(0.15).Or(delta_ndbi.abs().gt(0.10)).Or(delta_ndwi.abs().gt(0.15))
        kernel = ee.Kernel.circle(radius=30, units="meters")
        mask = flags.unmask(0).focal_min(kernel=kernel).focal_max(kernel=kernel).updateMask(valid).toInt()
        pixel_area = ee.Image.pixelArea()
        areas = (pixel_area.rename("aoi").addBands(pixel_area.updateMask(valid).rename("valid"))
                 .addBands(pixel_area.multiply(mask).rename("changed"))
                 .reduceRegion(ee.Reducer.sum(), **grid).getInfo())
        if not areas.get("valid") or areas.get("changed") is None:
            return {"status": "no_data", "error": "No common valid area for this comparison."}
        # Segment statistics describe each polygon independently. Raster areas use every pixel.
        change_polygons_geojson = None
        vector_count = None
        if areas["changed"] == 0:
            change_polygons_geojson = {"type": "FeatureCollection", "features": []}
            vector_count = 0
        else:
            try:
                vectors = mask.selfMask().addBands(deltas).reduceToVectors(
                    reducer=ee.Reducer.mean(), geometryType="polygon", eightConnected=True, **grid)
                vectors = vectors.map(lambda f: ee.Feature(f).set("area_sq_km", ee.Feature(f).geometry().area(1).divide(1e6)))
                features = vectors.sort("area_sq_km", False).limit(50).getInfo()["features"]
                for feature in features:
                    feature["properties"]["change_type"] = "spectral_change"
                change_polygons_geojson = {"type": "FeatureCollection", "features": features}
                vector_count = vectors.size().getInfo()
            except ee.EEException:
                pass  # The measured raster area is still available.
        area_metrics = {"total_changed_area_sq_km": areas["changed"] / 1e6,
                        "valid_area_sq_km": areas["valid"] / 1e6,
                        "valid_coverage_percentage": 100 * areas["valid"] / areas["aoi"],
                        "total_change_percentage": 100 * areas["changed"] / areas["valid"]}

        return {
            "status": "success",
            "year_a": year_a,
            "year_b": year_b,
            "deltas": {
                "ndvi_change": round(ndvi_change, 4),
                "ndwi_change": round(ndwi_change, 4),
                "ndbi_change": round(ndbi_change, 4),
            },
            "baseline": baseline_indices,
            "target": target_indices,
            "change_polygons": change_polygons_geojson,
            "polygon_count": vector_count,
            "area_metrics": area_metrics,
            "provenance": {
                "sensor": "Sentinel-2 L2A (COPERNICUS/S2_SR_HARMONIZED)",
                "baseline_scenes": count_a,
                "target_scenes": count_b,
                "baseline_mean_cloud_pct": round(cloud_a, 2) if cloud_a is not None else None,
                "target_mean_cloud_pct": round(cloud_b, 2) if cloud_b is not None else None,
                "composite_method": "median",
                "processing_level": "L2A (BOA Reflectance)",
                "change_threshold_ndvi": 0.15,
                "change_threshold_ndbi": 0.10,
                "change_threshold_ndwi": 0.15,
                "vector_display_limit": 50,
                "vectorization_status": "available" if change_polygons_geojson is not None else "unavailable",
                "morphological_cleanup": "erosion(30m) + dilation(30m)",
                "vectorization_scale_m": 20,
            },
            "data_quality": "real_multispectral",
            "source": "Google Earth Engine — Sentinel-2 L2A Pixel-Level Bi-Temporal",
        }

    except Exception:
        return {"status": "error", "error": "Earth Engine could not complete this operation."}


def get_ee_tile_url(
    lat: float, lon: float, year: int, layer_type: str = "ndvi",
    buffer_m: int = 10000, geojson_geom: Optional[Dict] = None
) -> Dict[str, Any]:
    """
    Generates a tile URL from Earth Engine for rendering on Google Maps.
    
    Supported layer_type: 'ndvi', 'ndwi', 'ndbi', 'true_color', 'false_color',
    'sar_vv', 'sar_vh', 'change_ndvi'
    """
    if not _ensure_initialized():
        return {"status": "unavailable", "error": _init_error}

    try:
        aoi = _resolve_aoi(lat, lon, buffer_m, geojson_geom)

        vis_params = {}
        image = None

        if layer_type in ("ndvi", "ndwi", "ndbi", "true_color", "false_color"):
            composite, count, _ = _get_s2_composite(aoi, year)
            if composite is None:
                return {"status": "no_data", "error": f"No scenes for {year}"}

            if layer_type == "ndvi":
                image = composite.normalizedDifference(["B8", "B4"]).rename("NDVI")
                vis_params = {"min": -0.2, "max": 0.8, "palette": ["d73027", "fc8d59", "fee08b", "d9ef8b", "91cf60", "1a9850"]}
            elif layer_type == "ndwi":
                image = composite.normalizedDifference(["B3", "B8"]).rename("NDWI")
                vis_params = {"min": -0.5, "max": 0.5, "palette": ["a52a2a", "f5deb3", "87ceeb", "4169e1", "000080"]}
            elif layer_type == "ndbi":
                image = composite.normalizedDifference(["B11", "B8"]).rename("NDBI")
                vis_params = {"min": -0.3, "max": 0.3, "palette": ["006400", "90ee90", "f5deb3", "cd853f", "8b0000"]}
            elif layer_type == "true_color":
                image = composite.select(["B4", "B3", "B2"])
                vis_params = {"min": 0, "max": 0.3}
            elif layer_type == "false_color":
                image = composite.select(["B8", "B4", "B3"])
                vis_params = {"min": 0, "max": 0.4}

        elif layer_type in ("sar_vv", "sar_vh"):
            s1 = (
                ee.ImageCollection("COPERNICUS/S1_GRD")
                .filterBounds(aoi)
                .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
                .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
                .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VH"))
                .filter(ee.Filter.eq("instrumentMode", "IW"))
            )
            if s1.size().getInfo() == 0:
                return {"status": "no_data", "error": f"No SAR scenes for {year}"}

            composite = s1.median()
            band = "VV" if layer_type == "sar_vv" else "VH"
            image = composite.select(band)
            vis_params = {"min": -25, "max": 0, "palette": ["000000", "444444", "888888", "cccccc", "ffffff"]}

        if image is None:
            return {"status": "error", "error": f"Unknown layer type: {layer_type}"}

        # Generate tile URL
        map_id = image.clip(aoi).getMapId(vis_params)
        tile_url = map_id["tile_fetcher"].url_format

        return {
            "status": "success",
            "tile_url": tile_url,
            "layer_type": layer_type,
            "year": year,
            "vis_params": vis_params,
        }

    except Exception:
        return {"status": "error", "error": "Earth Engine could not complete this operation."}


def get_enhanced_indices(
    lat: float, lon: float, year: int, buffer_m: int = 5000,
    geojson_geom: Optional[Dict] = None
) -> Dict[str, Any]:
    """
    Computes additional spectral indices beyond the basic NDVI/NDWI/NDBI:
    - EVI (Enhanced Vegetation Index)
    - SAVI (Soil-Adjusted Vegetation Index)
    - NDMI (Normalized Difference Moisture Index)
    - NBR (Normalized Burn Ratio)
    - MNDWI (Modified NDWI using SWIR)
    """
    if not _ensure_initialized():
        return {"status": "unavailable", "error": _init_error}

    try:
        aoi = _resolve_aoi(lat, lon, buffer_m, geojson_geom)

        composite, count, mean_cloud = _get_s2_composite(aoi, year)
        if composite is None:
            return {"status": "no_data", "scene_count": 0}

        return _index_stats(composite, aoi, year, count, mean_cloud, enhanced=True)

    except Exception:
        return {"status": "error", "error": "Earth Engine could not complete this operation."}


def get_pixel_spectrum(
    lat: float, lon: float, year: int, date_window_days: int = 30
) -> Dict[str, Any]:
    """
    Extracts the spectral signature at a single coordinate point.

    Returns surface reflectance (BOA, scaled 0-1) across 12 Sentinel-2 L2A reflectance bands.
    Bands are resampled to 10m using nearest-neighbor sampling for consistent output.
    Native resolution per band is recorded in the response.

    Parameters:
        lat, lon: WGS84 coordinate of the target pixel.
        year: Target year for image selection.
        date_window_days: Search window (±days) from mid-year for closest cloud-free image.
    """
    if not _ensure_initialized():
        return {"status": "unavailable", "error": _init_error}

    BAND_INFO = {
        "B1":  {"native_m": 60,  "wavelength_nm": 443,  "name": "Coastal Aerosol"},
        "B2":  {"native_m": 10,  "wavelength_nm": 490,  "name": "Blue"},
        "B3":  {"native_m": 10,  "wavelength_nm": 560,  "name": "Green"},
        "B4":  {"native_m": 10,  "wavelength_nm": 665,  "name": "Red"},
        "B5":  {"native_m": 20,  "wavelength_nm": 705,  "name": "Red Edge 1"},
        "B6":  {"native_m": 20,  "wavelength_nm": 740,  "name": "Red Edge 2"},
        "B7":  {"native_m": 20,  "wavelength_nm": 783,  "name": "Red Edge 3"},
        "B8":  {"native_m": 10,  "wavelength_nm": 842,  "name": "NIR"},
        "B8A": {"native_m": 20,  "wavelength_nm": 865,  "name": "NIR Narrow"},
        "B9":  {"native_m": 60,  "wavelength_nm": 945,  "name": "Water Vapour"},
        "B11": {"native_m": 20,  "wavelength_nm": 1610, "name": "SWIR 1"},
        "B12": {"native_m": 20,  "wavelength_nm": 2190, "name": "SWIR 2"},
    }

    try:
        point = ee.Geometry.Point([lon, lat])

        # Find closest cloud-free image to mid-year
        mid_date = f"{year}-07-01"
        start_date = ee.Date(mid_date).advance(-date_window_days, "day")
        end_date = ee.Date(mid_date).advance(date_window_days, "day")

        s2 = (
            ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(point)
            .filterDate(start_date, end_date)
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 15))
            .sort("CLOUDY_PIXEL_PERCENTAGE")
        )

        count = s2.size().getInfo()
        if count == 0:
            # Expand search to full year
            s2 = (
                ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
                .filterBounds(point)
                .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
                .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 20))
                .sort("CLOUDY_PIXEL_PERCENTAGE")
            )
            count = s2.size().getInfo()
            if count == 0:
                return {
                    "status": "no_data",
                    "error": f"No cloud-free Sentinel-2 images found for {year}",
                }

        # Take the best (least cloudy) image
        best_image = ee.Image(s2.first())

        # Get image metadata
        img_info = best_image.getInfo()
        img_id = img_info.get("id", "unknown")
        img_props = img_info.get("properties", {})
        acquisition_date = ee.Date(img_props["system:time_start"]).format("YYYY-MM-dd").getInfo()
        cloud_pct = img_props.get("CLOUDY_PIXEL_PERCENTAGE", None)
        spacecraft = img_props.get("SPACECRAFT_NAME", "unknown")

        # Apply cloud mask and scale
        masked = _mask_s2_clouds(best_image)

        # Extract band values at this pixel (resampled to 10m)
        band_names = list(BAND_INFO.keys())
        pixel_values = masked.select(band_names).reduceRegion(
            reducer=ee.Reducer.first(),
            geometry=point,
            scale=10,
            maxPixels=1e6,
        ).getInfo()

        if not any(v is not None for v in pixel_values.values()):
            return {"status": "no_data", "error": "No valid reflectance at the selected pixel."}

        # Build response
        spectral_curve = []
        for band, info in BAND_INFO.items():
            value = pixel_values.get(band)
            spectral_curve.append({
                "band": band,
                "name": info["name"],
                "wavelength_nm": info["wavelength_nm"],
                "native_resolution_m": info["native_m"],
                "resampled_resolution_m": 10,
                "reflectance": round(value, 6) if value is not None else None,
                "missing_reason": "no_data_at_pixel" if value is None else None,
            })

        return {
            "status": "success",
            "coordinate": {"lat": lat, "lon": lon, "projection": "EPSG:4326"},
            "image_id": img_id,
            "spacecraft": spacecraft,
            "acquisition_date": acquisition_date,
            "cloud_pct": round(cloud_pct, 2) if cloud_pct is not None else None,
            "scaling": "BOA reflectance (0-1), divided by 10000",
            "resampling_method": "nearest neighbor on the 10 m sampling grid",
            "spectral_curve": spectral_curve,
        }

    except Exception:
        return {"status": "error", "error": "Earth Engine could not complete this operation."}
