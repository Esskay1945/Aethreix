"""
ORBITAL FastAPI Backend Server
Entrypoint for the Agentic Multimodal Earth Observation Intelligence Platform.
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from typing import Literal, Annotated
from datetime import date
from contextlib import asynccontextmanager
from pathlib import Path
import asyncio
import time
from server.missions import MissionStore
from server.access import protect_requests
from server.config import GROQ_API_KEY
from typing import Optional, Dict, Any
import uvicorn
import os

from server.agent.orchestrator import OrbitalAgent
from fastapi.responses import StreamingResponse
from server.data.stac_pipeline import query_stac_scenes, CatalogUnavailable
from fastapi.staticfiles import StaticFiles
from server.services.location import resolve_location, reverse_geocode
from server.services.earth_engine import check_earth_engine_status

@asynccontextmanager
async def lifespan(app):
    path = Path(os.getenv("MISSION_DB", "var/missions.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    app.state.missions = MissionStore(str(path))
    yield
    app.state.missions.pool.shutdown(wait=True)


app = FastAPI(
    lifespan=lifespan,
    title="ORBITAL — Agentic Multimodal Intelligence for Earth Observation",
    description="Backend API for SIH26167 SatQuery AI: Optical, SAR, and Bi-Temporal Analysis",
    version="2.0.0"
)

# Enable CORS for the Aethreix React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
)

app.middleware("http")(protect_requests)

agent = OrbitalAgent()


# ═══════════════════════════════════════════════════════════════════════════
# REQUEST MODELS
# ═══════════════════════════════════════════════════════════════════════════

Year = Annotated[int, Field(ge=2000, le=date.today().year)]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
QueryText = Annotated[str, Field(min_length=1, max_length=4000)]


class AOIRequest(BaseModel):
    aoi: Optional[Dict[str, Any]] = None

    @field_validator("aoi")
    @classmethod
    def valid_geometry(cls, value):
        if value is None:
            return value
        def point(p):
            return (isinstance(p, list) and len(p) == 2 and
                    all(type(n) in (int, float) for n in p) and
                    -180 <= p[0] <= 180 and -90 <= p[1] <= 90)
        def ring(r):
            return isinstance(r, list) and 4 <= len(r) <= 5000 and all(point(p) for p in r) and r[0] == r[-1]
        coords = value.get("coordinates")
        kind = value.get("type")
        if kind == "Point" and point(coords):
            radius = value.get("radius")
            if radius is None or (type(radius) in (int, float) and 0 < radius <= 100000):
                return value
        polygons = [coords] if kind == "Polygon" else coords if kind == "MultiPolygon" else None
        if polygons and isinstance(polygons, list) and all(isinstance(p, list) and p and all(ring(r) for r in p) for p in polygons):
            return {"type": kind, "coordinates": coords}
        raise ValueError("Invalid area geometry.")


class Location(BaseModel):
    lat: Latitude
    lon: Longitude
    name: str = Field(default="Target", max_length=512)
    cameraAlt: float = 5000


class MissionRequest(AOIRequest):
    query: QueryText
    location: Location
    selectedYear: Year = 2024


class QueryRequest(MissionRequest):
    image_base64: Optional[str] = Field(default=None, max_length=8_000_000)


class ChangeRequest(AOIRequest):
    latitude: Latitude
    longitude: Longitude
    year_baseline: Year = 2020
    year_target: Year = Field(default_factory=lambda: date.today().year)
    radius_km: float = Field(default=3.5, gt=0, le=100)


class LocationRequest(BaseModel):
    query: QueryText


class ReverseGeocodeRequest(BaseModel):
    lat: Latitude
    lon: Longitude


# ═══════════════════════════════════════════════════════════════════════════
# HEALTH & STATUS
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/health")
def liveness():
    return {"status": "online"}


@app.get("/api/orbital/health")
@app.get("/api/status")
def health_check():
    ee_status = check_earth_engine_status()
    return {
        "status": "online" if ee_status["status"] == "connected" else "degraded",
        "system": "ORBITAL Agentic Engine v2.0",
        "specification": "SIH26167 SatQuery AI",
        "specialists_active": [
            "OpticalVQASpecialist",
            "BiTemporalChangeSpecialist (Sentinel-2 spectral differencing)",
            "SARFusionSpecialist (Sentinel-1 VV/VH)",
            "VisualGeolocationSpecialist",
            "Copernicus_STAC_Pipeline"
        ],
        "earth_engine": ee_status,
        "stac_endpoint": "https://stac.dataspace.copernicus.eu/v1",
        "evidence_score": "heuristic",
        "groq_configured": bool(GROQ_API_KEY),
        "object_detection": "unavailable",
        "learned_change_model": "unavailable",
        "data_honesty": "No simulated data. All outputs are real or explicitly marked as unavailable.",
    }


# ═══════════════════════════════════════════════════════════════════════════
# CORE QUERY ENDPOINT
# ═══════════════════════════════════════════════════════════════════════════

@app.post("/api/orbital/query")
def process_query(req: QueryRequest):
    """
    Main agent endpoint: Decomposes natural-language questions, dynamically calls
    specialist vision models, runs change detection and SAR verification, and returns
    evidence-grounded analysis + GeoJSON masks.
    """
    try:
        context = {**req.location.model_dump(), "selectedYear": req.selectedYear,
                   "image_base64": req.image_base64, "aoi": req.aoi}
        result = agent.execute_pipeline(req.query, context)
        return result
    except ValueError as exc:
        raise HTTPException(422, "Invalid analysis request or date range.") from exc


# ═══════════════════════════════════════════════════════════════════════════
# CHANGE DETECTION
# ═══════════════════════════════════════════════════════════════════════════

@app.post("/api/orbital/change")
def compute_change(req: ChangeRequest):
    """
    Direct bi-temporal change detection endpoint:
    Returns quantitative land-cover change metrics and GeoJSON polygons.
    """
    if req.year_baseline >= req.year_target:
        raise HTTPException(422, "Select two years in chronological order.")
    return agent.change_specialist.execute("", {
        "lat": req.latitude, "lon": req.longitude, "from_year": req.year_baseline,
        "to_year": req.year_target, "buffer_m": int(req.radius_km * 1000), "aoi": req.aoi})


# ═══════════════════════════════════════════════════════════════════════════
# LOCATION SERVICES
# ═══════════════════════════════════════════════════════════════════════════

@app.get("/api/catalog/availability")
def catalog_availability(lat: Latitude, lon: Longitude):
    try:
        catalog = query_stac_scenes(lat, lon, 2017, date.today().year, max_cloud_cover=100)
    except CatalogUnavailable:
        raise HTTPException(503, "Satellite catalogue unavailable.")
    return {"truncated": catalog["truncated"],
            "years_with_scenes": sorted({int(s["datetime"][:4]) for s in catalog["scenes"]
                                       if s["datetime"][:4].isdigit()})}


@app.post("/api/location/geocode")
def geocode(req: LocationRequest):
    """Forward geocode: name/address/coordinates → structured location."""
    result = resolve_location(req.query)
    if not result:
        raise HTTPException(status_code=404, detail="Location not found")
    return result


@app.post("/api/location/reverse")
def reverse(req: ReverseGeocodeRequest):
    """Reverse geocode: coordinates → address and place info."""
    result = reverse_geocode(req.lat, req.lon)
    if not result:
        raise HTTPException(status_code=404, detail="Could not reverse geocode this location")
    return result

# ═══════════════════════════════════════════════════════════════════════════
# EARTH ENGINE — Real Multispectral & SAR Data
# ═══════════════════════════════════════════════════════════════════════════

from server.services.earth_engine import (
    get_sentinel2_composite,
    get_sentinel1_sar,
    get_bitemporal_indices,
    get_ee_tile_url,
    get_enhanced_indices,
    get_pixel_spectrum,
)


class EERequest(AOIRequest):
    lat: Latitude
    lon: Longitude
    year: Year = 2024
    buffer_m: int = Field(default=5000, gt=0, le=100000)


class EEBitemporalRequest(AOIRequest):
    lat: Latitude
    lon: Longitude
    year_a: Year = 2020
    year_b: Year = 2024
    buffer_m: int = Field(default=5000, gt=0, le=100000)


@app.post("/api/ee/sentinel2")
def ee_sentinel2(req: EERequest):
    """Get real Sentinel-2 multispectral composite and spectral indices."""
    return get_sentinel2_composite(req.lat, req.lon, req.year, req.buffer_m, req.aoi)


@app.post("/api/ee/sentinel1")
def ee_sentinel1(req: EERequest):
    """Get real Sentinel-1 SAR backscatter (VV/VH)."""
    return get_sentinel1_sar(req.lat, req.lon, req.year, req.buffer_m, req.aoi)


@app.post("/api/ee/bitemporal")
def ee_bitemporal(req: EEBitemporalRequest):
    """Get real bi-temporal spectral index comparison from Earth Engine."""
    if req.year_a >= req.year_b:
        raise HTTPException(422, "Select two years in chronological order.")
    return get_bitemporal_indices(req.lat, req.lon, req.year_a, req.year_b, req.buffer_m, req.aoi)


class EETileRequest(AOIRequest):
    lat: Latitude
    lon: Longitude
    year: Year = 2024
    layer_type: Literal["ndvi", "ndwi", "ndbi", "true_color", "false_color", "sar_vv", "sar_vh"] = "ndvi"
    buffer_m: int = Field(default=10000, gt=0, le=100000)


@app.post("/api/ee/tiles")
def ee_tiles(req: EETileRequest):
    """Get Earth Engine tile URL for rendering analysis layers on the map."""
    return get_ee_tile_url(req.lat, req.lon, req.year, req.layer_type, req.buffer_m, req.aoi)


@app.post("/api/ee/enhanced-indices")
def ee_enhanced(req: EERequest):
    """Get all 8 spectral indices (NDVI, NDWI, NDBI, EVI, SAVI, NDMI, NBR, MNDWI)."""
    return get_enhanced_indices(req.lat, req.lon, req.year, req.buffer_m, req.aoi)


class PixelSpectrumRequest(BaseModel):
    lat: Latitude
    lon: Longitude
    year: Year = 2024
    date_window_days: int = Field(default=30, ge=1, le=183)


@app.post("/api/ee/pixel-spectrum")
def ee_pixel_spectrum(req: PixelSpectrumRequest):
    """Get spectral signature at a single pixel across the 12 Sentinel-2 L2A reflectance bands."""
    return get_pixel_spectrum(req.lat, req.lon, req.year, req.date_window_days)


# ═══════════════════════════════════════════════════════════════════════════
# BENCHMARK RUNNER — Research Evaluation Suite
# ═══════════════════════════════════════════════════════════════════════════

@app.post("/api/benchmark/run")
def run_benchmark():
    """Run the research benchmark suite with sample test cases."""
    from server.benchmarks.benchmark_runner import BenchmarkRunner, SAMPLE_TEST_CASES
    runner = BenchmarkRunner()
    return runner.run_full_benchmark(SAMPLE_TEST_CASES)


@app.post("/api/benchmark/ablation")
def run_ablation():
    """Run ablation experiments (full, without SAR, without temporal, etc.)."""
    from server.benchmarks.benchmark_runner import BenchmarkRunner, SAMPLE_TEST_CASES
    runner = BenchmarkRunner()
    return runner.run_ablation(SAMPLE_TEST_CASES)


# ═══════════════════════════════════════════════════════════════════════════
# MISSION SYSTEM — SSE Streaming Autonomous Agent
# ═══════════════════════════════════════════════════════════════════════════

@app.post("/api/mission")
def create_mission(req: MissionRequest):
    try:
        return app.state.missions.create(req.model_dump(), agent)
    except RuntimeError as exc:
        raise HTTPException(429, "Mission queue is full. Try again later.") from exc


@app.get("/api/mission/{mission_id}")
def get_mission(mission_id: str):
    mission = app.state.missions.get(mission_id)
    if mission is None:
        raise HTTPException(404, "Mission not found")
    return mission


@app.get("/api/mission/{mission_id}/stream")
async def stream_mission(mission_id: str, request: Request):
    await asyncio.to_thread(get_mission, mission_id)
    try:
        last = int(request.headers.get("last-event-id", "0"))
    except ValueError as exc:
        raise HTTPException(400, "Invalid event cursor.") from exc

    async def events():
        cursor = last
        heartbeat = time.monotonic()
        while True:
            rows = await asyncio.to_thread(app.state.missions.events, mission_id, cursor)
            for cursor, kind, data in rows:
                yield f"id: {cursor}\nevent: {kind}\ndata: {data}\n\n"
                if kind in ("mission_complete", "mission_error"):
                    return
            if not rows and (await asyncio.to_thread(get_mission, mission_id))["status"] in ("complete", "failed"):
                # A worker can commit between the events query and status read.
                if not await asyncio.to_thread(app.state.missions.events, mission_id, cursor):
                    return
            if time.monotonic() - heartbeat >= 10:
                yield ": heartbeat\n\n"
                heartbeat = time.monotonic()
            await asyncio.sleep(0.25)
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=6000)


class LLMProxyRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=8)
    temperature: float = Field(default=0.4, ge=0, le=1)
    stream: Literal[False] = False
    max_tokens: int = Field(default=1024, ge=1, le=2048)


@app.post("/api/ai/chat")
async def groq_proxy(req: LLMProxyRequest):
    """
    Proxies chat requests to Groq API (OpenAI-compatible), keeping the API key on the server.
    Frontend should call this instead of calling any LLM API directly.
    """
    if not GROQ_API_KEY:
        raise HTTPException(status_code=503, detail="Groq API key not configured. Set GROQ_API_KEY environment variable.")

    import httpx
    async with httpx.AsyncClient() as client:
        try:
            resp = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                    "messages": [m.model_dump() for m in req.messages],
                    "temperature": req.temperature,
                    "max_tokens": req.max_tokens,
                    "stream": req.stream,
                },
                timeout=30.0,
            )
            if resp.status_code == 200:
                return resp.json()
            raise HTTPException(status_code=429 if resp.status_code == 429 else 502, detail="Chat provider could not complete this request.")
        except httpx.TimeoutException:
            raise HTTPException(status_code=504, detail="Groq API timeout")
        except httpx.RequestError as exc:
            raise HTTPException(502, "Chat provider unavailable.") from exc


# A production build and the API share one origin and one authentication boundary.
if Path("dist/index.html").is_file():
    app.mount("/", StaticFiles(directory="dist", html=True), name="frontend")


if __name__ == "__main__":
    uvicorn.run("server.main:app", host="127.0.0.1", port=8000, reload=False)
