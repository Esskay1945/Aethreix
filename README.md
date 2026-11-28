# AETHREIX ORBITAL — Multimodal Agentic Intelligence for Earth Observation

> **Smart India Hackathon (SIH26167) — "SatQuery AI" | Indian Space Research Organisation (ISRO)**  
> Earth observation platform for exploring imagery and measuring multispectral change.

[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18.3.1-61DAFB.svg?logo=react&logoColor=black)](https://react.dev)
[![Google Earth Engine](https://img.shields.io/badge/Google_Earth_Engine-Integration-34A853.svg?logo=google&logoColor=white)](https://earthengine.google.com)
[![Copernicus](https://img.shields.io/badge/Copernicus-Sentinel--1%20%2F%20Sentinel--2-FF6600.svg)](https://dataspace.copernicus.eu)
[![Vite](https://img.shields.io/badge/Vite-5.0+-646CFF.svg?logo=vite&logoColor=white)](https://vitejs.dev)

---

Aethreix combines Sentinel-2 optical observations, Sentinel-1 radar measurements, and Copernicus catalogue metadata. The map works with Google Maps or the bundled Leaflet fallback. Cesium provides a 3D view.

## Local setup

Use Node.js 22 or later and Python 3.11 or later.

```bash
cp .env.example .env
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm ci
```

Set `EE_PROJECT_ID` to a Google Cloud project enabled for Earth Engine. Run `earthengine authenticate` for user credentials, or set both `EE_SERVICE_ACCOUNT` and `EE_KEY_PATH` for a service account. Set `GROQ_API_KEY` to enable conversational chat. Supply a browser-restricted `VITE_GOOGLE_MAPS_API_KEY` to enable Google Maps.

Run `python server.py` in one terminal and `npm run dev` in another. Open [localhost:3000](http://localhost:3000). Vite proxies API and mission events to FastAPI. Check [provider status](http://localhost:8000/api/status) for Earth Engine and Groq configuration.

## Deployment

Run `npm ci` and `npm run build` before starting `python server.py --host 0.0.0.0 --port 8000` from the repository root. FastAPI serves the build and API on one origin. Set `ORBITAL_PASSWORD` and use HTTPS at the reverse proxy. The browser signs in as `orbital` with that password. Preserve and forward the public Host header and disable buffering for event streams.

Use one API process with a persistent volume for `MISSION_DB`. Completed reports and stream events survive restarts. In-flight missions are marked as interrupted. A deployment that hosts the UI separately must set `VITE_API_BASE_URL` and allow its origin in `CORS_ORIGINS`. Serve the UI and API together for browser sign-in and SSE.

## Analysis behavior

- Draw a point, radius, rectangle, or polygon in 2D. Point analysis uses a 30 m buffer. Use **Quick Spectral Stats** or **Full ORBITAL Analysis** for the selected area.
- Use map search or add a line such as `Location: Navi Mumbai` to an analysis query. A selected AOI takes priority.
- Use **Compare years** to load two Sentinel-2 true-color composites. The archival 2D/3D basemap shows its NASA GIBS acquisition date. Reference basemap acquisition dates vary.
- Right-click in 2D to inspect the 12 Sentinel-2 L2A reflectance bands at a pixel. The inspector gives the acquisition date, native band resolution, and sampled reflectance.
- Change metrics measure pixels observed in both years on a 20 m grid. The report publishes joint coverage and limits displayed vectors to the 50 largest. Spectral thresholds identify change candidates. Confirming land-cover transitions or causes requires independent validation.
- The evidence score summarizes the checks that passed. The output identifies insufficient evidence, unavailable providers, and incomplete catalogue samples.
- Image geolocation reads embedded EXIF coordinates. Learned object detection, learned change segmentation, and visual localization for images without GPS metadata require trained models and validation.
- Reports export JSON, GeoJSON, CSV, and Markdown. Exports use the mission's saved coordinates, geometry, and dates.

## API

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Process liveness |
| `/api/status` | GET | Provider and feature status |
| `/api/mission` | POST | Start a mission |
| `/api/mission/{id}` | GET | Read the stored mission |
| `/api/mission/{id}/stream` | GET | Stream or replay events using `Last-Event-ID` |
| `/api/orbital/query` | POST | Run analysis or extract image EXIF GPS |
| `/api/orbital/change` | POST | Request bi-temporal optical change measurements |
| `/api/ee/tiles` | POST | Request a visualization tile template |
| `/api/ee/enhanced-indices` | POST | Compute AOI averages of eight pixel indices |
| `/api/ee/pixel-spectrum` | POST | Sample twelve L2A bands |
| `/api/location/geocode` | POST | Search by place name, address, or coordinates |
| `/api/benchmark/run` | POST | Run the development benchmark cases |
| `/api/benchmark/ablation` | POST | Run baseline and three specialist ablations |

Run the offline regression suite with `python -m unittest discover -s tests -v`. The development benchmark cases are examples. Publishing accuracy figures requires independently labeled ground truth.

## 👥 Authors & Acknowledgements

- **Project**: Aethreix ORBITAL
- **Hackathon**: Smart India Hackathon (SIH26167 — SatQuery AI)
- **Problem Statement Owner**: Indian Space Research Organisation (ISRO)
- **Developed By**: Team Aethreix