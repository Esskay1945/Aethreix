import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { importLibrary, setOptions } from '@googlemaps/js-api-loader';
import { useAthreix } from '../context/AthreixContext.jsx';
import { apiFetch } from '../services/api.js';
import { CURRENT_YEAR, ESRI_IMAGERY, historicalImagery } from '../services/imagery.js';

const mapKey = import.meta.env.VITE_GOOGLE_MAPS_API_KEY;
if (mapKey) setOptions({ key: mapKey, v: 'weekly' });

const AOI_STYLE = { color: '#00e5ff', weight: 2, fillOpacity: 0.18 };
const SPECTRAL_LAYERS = { ndvi: 'ndvi', ndwi: 'ndwi', ndbi: 'ndbi', sar: 'sar_vv' };

export default function GoogleMapViewer() {
  const mapContainerRef = useRef(null);
  const { state, dispatch, setAOI } = useAthreix();
  const { drawingMode, aoi, cameraAction, flyToTrigger, mapType, activeLayers, analysisLayers,
    layerOpacities, selectedYear, location, activeChangeMaskGeoJSON, showChangeMask, measurements } = state;
  const historical = selectedYear < CURRENT_YEAR && mapType !== 'roadmap' && mapType !== 'terrain'
    ? historicalImagery(selectedYear) : null;
  const latestMeasurement = measurements.at(-1);
  const initial = useRef(location);
  const [engine, setEngine] = useState(null);
  const [points, setPoints] = useState([]);
  const [radius, setRadius] = useState(1000);
  const [activeFeatureInfo, setActiveFeatureInfo] = useState(null);
  const [contextMenu, setContextMenu] = useState(null);
  const [layerStatus, setLayerStatus] = useState('');
  const [archiveStatus, setArchiveStatus] = useState('');
  const isGoogle = engine?.kind === 'google';

  useEffect(() => {
    const element = mapContainerRef.current;
    let disposed = false;
    let mounted;
    const { lat, lon, cameraAlt } = initial.current;
    const zoom = Math.max(2, Math.min(19, Math.round(Math.log2(40000000 / cameraAlt))));
    function mountLeaflet() {
      if (disposed || mounted?.kind === 'leaflet') return;
      mounted?.dispose();
      element.replaceChildren();
      const map = L.map(element, { zoomControl: false, maxZoom: 19 }).setView([lat, lon], zoom);
      mounted = { kind: 'leaflet', map, dispose: () => map.remove() };
      setEngine(mounted);
    }
    const previousAuthFailure = window.gm_authFailure;
    window.gm_authFailure = mountLeaflet;
    if (mapKey) {
      importLibrary('maps').then(({ Map }) => {
        if (disposed || mounted) return;
        const map = new Map(element, { center: { lat, lng: lon }, zoom, mapTypeId: 'hybrid',
          disableDefaultUI: true, gestureHandling: 'greedy' });
        mounted = { kind: 'google', map, dispose: () => window.google.maps.event.clearInstanceListeners(map) };
        setEngine(mounted);
      }).catch(mountLeaflet);
    } else {
      mountLeaflet();
    }
    return () => {
      disposed = true;
      window.gm_authFailure = previousAuthFailure;
      mounted?.dispose();
    };
  }, []);

  useEffect(() => {
    if (!engine) return;
    const { map } = engine;
    const update = () => {
      const center = map.getCenter();
      const lat = isGoogle ? center.lat() : center.lat;
      const lon = wrapLongitude(isGoogle ? center.lng() : center.lng);
      dispatch({ type: 'SET_LOCATION', payload: { lat, lon, cameraAlt: Math.round(40000000 / 2 ** map.getZoom()) } });
    };
    const menu = event => {
      const point = readPoint(event, isGoogle);
      const pointer = isGoogle ? event.domEvent : event.originalEvent;
      if (point && pointer) setContextMenu({ lat: point[1], lon: point[0], x: pointer.clientX, y: pointer.clientY });
    };
    if (isGoogle) {
      const listeners = [map.addListener('idle', update), map.addListener('rightclick', menu)];
      return () => listeners.forEach(listener => listener.remove());
    }
    map.on('moveend', update).on('contextmenu', menu);
    return () => { map.off('moveend', update).off('contextmenu', menu); };
  }, [engine, isGoogle, dispatch]);

  useEffect(() => {
    if (!engine || !cameraAction) return;
    const { map } = engine;
    if (cameraAction.action === 'zoomIn') map.setZoom(map.getZoom() + 1);
    if (cameraAction.action === 'zoomOut') map.setZoom(map.getZoom() - 1);
    if (cameraAction.action === 'fullscreen') {
      if (document.fullscreenElement) document.exitFullscreen?.();
      else mapContainerRef.current.requestFullscreen?.();
    }
  }, [engine, cameraAction]);

  useEffect(() => {
    if (!engine || !flyToTrigger) return;
    const { lat, lon } = flyToTrigger;
    if (isGoogle) {
      engine.map.panTo({ lat, lng: lon });
      engine.map.setZoom(16);
    } else engine.map.flyTo([lat, lon], 16);
  }, [engine, isGoogle, flyToTrigger]);

  const archiveUrl = historical?.url;
  useEffect(() => {
    if (!engine) return;
    const { map } = engine;
    setArchiveStatus('');
    if (isGoogle) {
      if (archiveUrl) {
        const archive = new window.google.maps.ImageMapType({
          getTileUrl: (tile, zoom) => tileUrlAt(archiveUrl, tile, zoom),
          tileSize: new window.google.maps.Size(256, 256), maxZoom: 9, name: 'NASA GIBS',
        });
        map.mapTypes.set('archive', archive);
        map.setMapTypeId('archive');
      } else map.setMapTypeId(mapType);
      return;
    }
    const street = mapType === 'roadmap' || mapType === 'terrain';
    const url = archiveUrl || (street ? 'https://tile.openstreetmap.org/{z}/{x}/{y}.png' : ESRI_IMAGERY);
    const base = L.tileLayer(url, { maxNativeZoom: archiveUrl ? 9 : 19, maxZoom: 19,
      attribution: archiveUrl ? 'NASA GIBS' : street ? '© OpenStreetMap contributors' : 'Esri World Imagery' }).addTo(map);
    const context = [];
    if (!street && mapType === 'hybrid' && activeLayers.labels) context.push(L.tileLayer(
      'https://{s}.basemaps.cartocdn.com/rastertiles/voyager_only_labels/{z}/{x}/{y}@2x.png',
      { attribution: '© CARTO, © OpenStreetMap contributors', maxZoom: 19 }).addTo(map));
    if (!street && mapType === 'hybrid' && activeLayers.roads) context.push(L.tileLayer(
      'https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}',
      { attribution: 'Esri', maxZoom: 19 }).addTo(map));
    if (archiveUrl) base.on('tileerror', () => setArchiveStatus('Some archive tiles unavailable'));
    return () => [base, ...context].forEach(layer => layer.remove());
  }, [engine, isGoogle, archiveUrl, mapType, activeLayers.labels, activeLayers.roads]);

  useEffect(() => {
    setPoints([]);
  }, [drawingMode, engine]);

  useEffect(() => {
    if (!engine) return;
    const { map } = engine;
    const click = event => {
      setContextMenu(null);
      const point = readPoint(event, isGoogle);
      if (!point) return;
      if (!drawingMode) {
        dispatch({ type: 'SET_LOCATION', payload: { lat: point[1], lon: point[0], name: 'Selected point' } });
      } else if (drawingMode === 'point' || drawingMode === 'radius') {
        setAOI(makeAOI(drawingMode, [point], Math.max(10, Math.min(100000, Number(radius) || 1000))));
        dispatch({ type: 'SET_DRAWING_MODE', payload: null });
      } else {
        setPoints(existing => [...existing, point]);
      }
    };
    if (isGoogle) {
      const subscription = map.addListener('click', click);
      return () => subscription.remove();
    }
    map.on('click', click);
    return () => { map.off('click', click); };
  }, [engine, isGoogle, drawingMode, dispatch, setAOI, radius]);

  useEffect(() => {
    if (drawingMode === 'rectangle' && points.length === 2) {
      const result = makeAOI('rectangle', points, radius);
      if (result.area > 0) setAOI(result);
      dispatch({ type: 'SET_DRAWING_MODE', payload: null });
    }
  }, [drawingMode, points, radius, setAOI, dispatch]);

  const minimum = drawingMode === 'measure_distance' ? 2 : 3;
  const canFinish = ['polygon', 'measure_area', 'measure_distance'].includes(drawingMode) && points.length >= minimum;
  const finishDrawing = () => {
    if (drawingMode === 'measure_distance') {
      const value = points.slice(1).reduce((sum, p, i) => sum + L.latLng(points[i][1], points[i][0]).distanceTo([p[1], p[0]]), 0);
      dispatch({ type: 'ADD_MEASUREMENT', payload: { type: drawingMode, points, value } });
    } else {
      const polygon = makeAOI('polygon', points, radius);
      if (polygon.area <= 0) return;
      if (drawingMode === 'measure_area') dispatch({ type: 'ADD_MEASUREMENT', payload: { type: drawingMode, points, value: polygon.area } });
      else setAOI(polygon);
    }
    dispatch({ type: 'SET_DRAWING_MODE', payload: null });
  };
  const drawingHint = drawingMode === 'point' || drawingMode === 'radius' ? 'Click the map to place the AOI'
    : drawingMode === 'rectangle' ? 'Click two opposite corners' : 'Click vertices, then select Finish';

  useEffect(() => {
    if (!engine) return;
    const layers = [];
    if (aoi.geometry) layers.push(drawGeometry(engine, aoi.geometry, AOI_STYLE));
    const draft = drawingMode ? points : latestMeasurement?.points;
    if (draft?.length) layers.push(drawGeometry(engine, draft.length === 1
      ? { type: 'Point', coordinates: draft[0] }
      : { type: 'LineString', coordinates: latestMeasurement?.type === 'measure_area' && !drawingMode ? [...draft, draft[0]] : draft }, AOI_STYLE));
    return () => layers.forEach(remove => remove());
  }, [engine, aoi.geometry, points, drawingMode, latestMeasurement]);

  useEffect(() => {
    setActiveFeatureInfo(null);
    if (!engine || !showChangeMask || !activeChangeMaskGeoJSON) return;
    const layers = (activeChangeMaskGeoJSON.features || []).filter(feature => feature.geometry).map(feature => {
      const props = feature.properties || {};
      const color = getChangeColor(props.change_type);
      return drawGeometry(engine, feature.geometry, { color, weight: 2, fillOpacity: 0.25 },
        () => setActiveFeatureInfo({ ...props, color }));
    });
    return () => layers.forEach(remove => remove());
  }, [engine, showChangeMask, activeChangeMaskGeoJSON]);

  useEffect(() => {
    if (!engine) return;
    const selected = Object.keys(SPECTRAL_LAYERS).filter(key => analysisLayers[key]);
    setLayerStatus('');
    if (!selected.length) return;
    const controller = new AbortController();
    const layers = [];
    const timer = setTimeout(() => {
      const center = aoi.center || location;
      Promise.all(selected.map(async key => {
        try {
          const response = await apiFetch('/api/ee/tiles', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
            body: JSON.stringify({ lat: center.lat, lon: center.lon, year: selectedYear,
              layer_type: SPECTRAL_LAYERS[key], aoi: aoi.geometry }),
          });
          const data = await response.json();
          if (controller.signal.aborted) return;
          if (data.status !== 'success') throw new Error('No tiles');
          const opacity = layerOpacities[key] ?? 0.7;
          layers.push(addOverlay(engine, data.tile_url, opacity));
        } catch {
          if (!controller.signal.aborted) setLayerStatus('Some spectral layers unavailable');
        }
      }));
    }, 350);
    return () => {
      clearTimeout(timer);
      controller.abort();
      layers.forEach(remove => remove());
    };
  }, [engine, analysisLayers, layerOpacities, selectedYear, aoi, location.lat, location.lon]);

  const handleContextAction = async action => {
    const { lat, lon } = contextMenu;
    setContextMenu(null);
    if (action === 'set_aoi_point' || action === 'set_aoi_radius') {
      setAOI(makeAOI(action === 'set_aoi_point' ? 'point' : 'radius', [[lon, lat]], 1000));
    } else if (action === 'what_changed') {
      dispatch({ type: 'QUEUE_QUERY', payload: { text: 'What changed at this point?', location: { lat, lon, name: 'Selected point' } } });
    } else if (action === 'pixel_spectrum') {
      dispatch({ type: 'SET_PIXEL_TARGET', payload: { lat, lon, year: selectedYear } });
    } else if (action === 'copy_coords') {
      navigator.clipboard?.writeText(`${lat.toFixed(6)}, ${lon.toFixed(6)}`);
    } else if (action === 'reverse_geocode') {
      dispatch({ type: 'SET_LOCATION', payload: { lat, lon, name: 'Selected point' } });
      try {
        const response = await apiFetch('/api/location/reverse', { method: 'POST',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lat, lon }) });
        if (response.ok) {
          const place = await response.json();
          dispatch({ type: 'SET_REVERSE_GEOCODE', payload: place.address || {} });
          dispatch({ type: 'SET_LOCATION', payload: { name: place.name || place.display_name || 'Selected point' } });
        }
      } catch {
        // The selected coordinates remain usable without reverse geocoding.
      }
    }
  };

  return (
    <div className="globe-container">
      {/* Map Viewport */}
      <div
        ref={mapContainerRef}
        id="athreix-map-viewport"
        style={{
          width: '100%',
          height: '100%',
          position: 'absolute',
          inset: 0,
          background: '#06080f',
        }}
      />

      <div className="map-imagery-status glass-panel-subtle" role="status">
        {historical ? historical.title : 'Reference basemap · date varies'}
        {archiveStatus && <span> · {archiveStatus}</span>}
        {layerStatus && <span> · {layerStatus}</span>}
      </div>
      {latestMeasurement && <div className="map-measurement glass-panel-subtle">
        {latestMeasurement.type === 'measure_distance' ? `${(latestMeasurement.value / 1000).toFixed(2)} km`
          : formatArea(latestMeasurement.value / 1e6)}
      </div>}
      {/* Real Evidence Feature Inspector (replaces fake zone inspector) */}
      {activeFeatureInfo && (
        <div className="vector-inspector glass-panel">
          <div className="inspector-header">
            <span className="inspector-title">
              {activeFeatureInfo.change_type
                ? formatChangeType(activeFeatureInfo.change_type)
                : activeFeatureInfo.id || 'Change Detected'}
            </span>
            <button
              className="inspector-close"
              onClick={() => setActiveFeatureInfo(null)}
            >
              ✕
            </button>
          </div>

          {activeFeatureInfo.change_type && (
            <div className="inspector-badge" style={{ color: activeFeatureInfo.color }}>
              {formatChangeType(activeFeatureInfo.change_type)}
            </div>
          )}

          <div className="inspector-details-grid">
            {activeFeatureInfo.area_sq_km && (
              <div className="inspector-detail">
                <span className="detail-label">Area</span>
                <span className="detail-value">{formatArea(activeFeatureInfo.area_sq_km)}</span>
              </div>
            )}
            {activeFeatureInfo.area_ha && (
              <div className="inspector-detail">
                <span className="detail-label">Area</span>
                <span className="detail-value">{activeFeatureInfo.area_ha} ha</span>
              </div>
            )}
            {activeFeatureInfo.confidence && (
              <div className="inspector-detail">
                <span className="detail-label">Confidence</span>
                <span className="detail-value">{Math.round(activeFeatureInfo.confidence * 100)}%</span>
              </div>
            )}
          </div>

          <div className="inspector-footer">
            <span>Source: Backend Analysis</span>
            <span>Real Data</span>
          </div>
        </div>
      )}

      {/* Right-Click Context Menu */}
      {contextMenu && (
        <div
          className="map-context-menu glass-panel"
          style={{
            position: 'fixed',
            left: contextMenu.x,
            top: contextMenu.y,
            zIndex: 9999,
          }}
          onClick={(e) => e.stopPropagation()}
        >
          <div className="context-menu-coords">
            {contextMenu.lat.toFixed(6)}°N, {contextMenu.lon.toFixed(6)}°E
          </div>
          <button onClick={() => handleContextAction('reverse_geocode')}>
            📍 What is this place?
          </button>
          <button onClick={() => handleContextAction('set_aoi_point')}>
            🎯 Set as AOI point
          </button>
          <button onClick={() => handleContextAction('set_aoi_radius')}>
            ⭕ Analyze 1 km radius
          </button>
          <button onClick={() => handleContextAction('what_changed')}>
            🔍 What changed here?
          </button>
          <button onClick={() => handleContextAction('pixel_spectrum')}>Inspect pixel spectrum</button>
          <button onClick={() => handleContextAction('copy_coords')}>
            📋 Copy coordinates
          </button>
        </div>
      )}

      {/* Drawing Mode Indicator */}
      {drawingMode && (
        <div className="drawing-mode-indicator glass-panel-subtle">
          <span className="drawing-mode-icon">
            {drawingMode === 'point' ? '📍' :
             drawingMode === 'radius' ? '⭕' :
             drawingMode === 'rectangle' ? '⬜' :
             drawingMode === 'polygon' ? '🔷' :
             drawingMode === 'measure_distance' ? '📏' :
             drawingMode === 'measure_area' ? '📐' : '✏️'}
          </span>
          <span>{drawingHint}</span>
          {drawingMode === "radius" && <label>Radius (m) <input type="number" min="10" max="100000" value={radius}
            onChange={e => setRadius(e.target.value)} /></label>}
          {canFinish && <button className="cancel-drawing-btn" onClick={finishDrawing}>Finish</button>}
          <button className="cancel-drawing-btn" onClick={() => dispatch({ type: 'SET_DRAWING_MODE', payload: null })}>Cancel</button>
        </div>
      )}
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// HELPER FUNCTIONS
// ═══════════════════════════════════════════════════════════════════════════
function getChangeColor(changeType) {
  const colors = {
    built_up_expansion: '#ff5252',
    vegetation_to_builtup: '#ff5252',
    vegetation_loss: '#ff9100',
    vegetation_transition: '#ffab40',
    water_to_land: '#ff6e40',
    land_to_water: '#448aff',
    bare_to_builtup: '#e040fb',
    deforestation: '#ff3d00',
    urban_expansion: '#f50057',
    flood: '#2979ff',
    default: '#ff5252',
  };
  return colors[changeType] || colors.default;
}

function formatChangeType(type) {
  if (!type) return 'Change Detected';
  return type
    .replace(/_/g, ' → ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatArea(sqKm) {
  if (sqKm < 0.01) return `${Math.round(sqKm * 1e6)} m²`;
  if (sqKm < 1) return `${(sqKm * 100).toFixed(1)} ha`;
  return `${sqKm.toFixed(2)} km²`;
}

function wrapLongitude(lon) {
  return ((lon + 180) % 360 + 360) % 360 - 180;
}

function readPoint(event, isGoogle) {
  const p = event.latLng || event.latlng;
  if (!p) return null;
  return isGoogle ? [wrapLongitude(p.lng()), p.lat()] : [wrapLongitude(p.lng), p.lat];
}

function makeAOI(type, points, radius) {
  const [lon, lat] = points[0];
  if (type === 'point' || type === 'radius') {
    const geometry = { type: 'Point', coordinates: [lon, lat] };
    if (type === 'radius') geometry.radius = radius;
    return { type, geometry, center: { lat, lon }, area: type === 'radius' ? Math.PI * radius ** 2 : 0 };
  }
  const [oppositeLon, oppositeLat] = points[1];
  const vertices = type === 'rectangle' ? [[lon, lat], [oppositeLon, lat], [oppositeLon, oppositeLat], [lon, oppositeLat]] : points;
  const ring = [...vertices, vertices[0]];
  const radians = Math.PI / 180;
  const area = Math.abs(vertices.reduce((sum, p, i) => {
    const n = ring[i + 1];
    return sum + wrapLongitude(n[0] - p[0]) * radians * (Math.sin(p[1] * radians) + Math.sin(n[1] * radians));
  }, 0)) * 6371008.8 ** 2 / 2;
  const mid = vertices.reduce((sum, p) => sum + wrapLongitude(p[0] - lon), 0);
  const center = { lat: vertices.reduce((sum, p) => sum + p[1], 0) / vertices.length,
    lon: wrapLongitude(lon + mid / vertices.length) };
  return { type, geometry: { type: 'Polygon', coordinates: [ring] }, center, area };
}

function drawGeometry(engine, geometry, style, onClick) {
  const { map, kind } = engine;
  const { coordinates, type, radius } = geometry;
  if (kind === 'leaflet') {
    const layer = L.geoJSON({ type: 'Feature', properties: {}, geometry }, {
      style: { ...style, interactive: !!onClick },
      pointToLayer: (_, latlng) => radius ? L.circle(latlng, { ...style, radius, interactive: !!onClick })
        : L.circleMarker(latlng, { ...style, radius: 6, interactive: !!onClick }),
    }).addTo(map);
    if (onClick) layer.on('click', onClick);
    return () => layer.remove();
  }
  const g = window.google.maps;
  const position = ([lon, lat]) => ({ lat, lng: lon });
  const options = { map, clickable: !!onClick, strokeColor: style.color, fillColor: style.color,
    strokeWeight: style.weight, fillOpacity: style.fillOpacity };
  let shapes;
  if (type === 'Point') {
    shapes = radius ? [new g.Circle({ ...options, center: position(coordinates), radius })]
      : [new g.Marker({ ...options, position: position(coordinates), icon: { path: g.SymbolPath.CIRCLE,
        scale: 6, strokeColor: style.color, fillColor: style.color, fillOpacity: 1 } })];
  } else if (type === 'LineString') {
    shapes = [new g.Polyline({ ...options, path: coordinates.map(position) })];
  } else {
    const polygons = type === 'MultiPolygon' ? coordinates : [coordinates];
    shapes = polygons.map(rings => new g.Polygon({ ...options, paths: rings.map(ring => ring.map(position)) }));
  }
  if (onClick) shapes.forEach(shape => shape.addListener('click', onClick));
  return () => shapes.forEach(shape => shape.setMap(null));
}

function tileUrlAt(url, tile, zoom) {
  const width = 2 ** zoom;
  const x = ((tile.x % width) + width) % width;
  return tile.y >= 0 && tile.y < width ? url.replace('{z}', zoom).replace('{x}', x).replace('{y}', tile.y) : null;
}

function addOverlay(engine, url, opacity) {
  const { map } = engine;
  if (engine.kind === 'leaflet') {
    const layer = L.tileLayer(url, { opacity, attribution: 'Google Earth Engine' }).addTo(map);
    return () => layer.remove();
  }
  const layer = new window.google.maps.ImageMapType({
    getTileUrl: (tile, zoom) => tileUrlAt(url, tile, zoom),
    tileSize: new window.google.maps.Size(256, 256), opacity,
  });
  map.overlayMapTypes.push(layer);
  return () => {
    const index = map.overlayMapTypes.getArray().indexOf(layer);
    if (index >= 0) map.overlayMapTypes.removeAt(index);
  };
}
