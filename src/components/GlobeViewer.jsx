import { CURRENT_YEAR, historicalImagery } from '../services/imagery.js';
import { apiFetch } from '../services/api.js';
import React, { useEffect, useRef, useCallback, useState } from 'react';
import {
  Viewer,
  Scene,
  Camera,
  ScreenSpaceEventHandler,
  ScreenSpaceEvent,
} from 'resium';
import {
  Cartesian3,
  Math as CesiumMath,
  ScreenSpaceEventType,
  Cartographic,
  defined,
  RequestScheduler,
  Color,
  UrlTemplateImageryProvider,
  WebMercatorTilingScheme,
  NearFarScalar,
  VerticalOrigin,
  HorizontalOrigin,
  LabelStyle,
  Cartesian2,
  ImageryLayer,
  GeoJsonDataSource,
  HeightReference,
} from 'cesium';
import 'cesium/Build/Cesium/Widgets/widgets.css';
import { useAthreix } from '../context/AthreixContext.jsx';

// ─── City Labels ───────────────────────────────────────────────────────────────
const CITY_LABELS = [
  // India — Maharashtra focus
  { name: 'Mumbai', lat: 19.076, lon: 72.8777, level: 'mega' },
  { name: 'Panvel', lat: 18.9894, lon: 73.1175, level: 'city' },
  { name: 'Navi Mumbai', lat: 19.033, lon: 73.0297, level: 'city' },
  { name: 'Thane', lat: 19.2183, lon: 72.9781, level: 'city' },
  { name: 'Kalyan', lat: 19.2403, lon: 73.1305, level: 'city' },
  { name: 'Dombivli', lat: 19.2167, lon: 73.0833, level: 'town' },
  { name: 'Titwala', lat: 19.3, lon: 73.209, level: 'town' },
  { name: 'Pune', lat: 18.5204, lon: 73.8567, level: 'mega' },
  { name: 'Nashik', lat: 19.9975, lon: 73.7898, level: 'city' },
  { name: 'Nagpur', lat: 21.1458, lon: 79.0882, level: 'city' },
  { name: 'Aurangabad', lat: 19.8762, lon: 75.3433, level: 'city' },
  // India — Major metros
  { name: 'New Delhi', lat: 28.6139, lon: 77.209, level: 'capital' },
  { name: 'Bengaluru', lat: 12.9716, lon: 77.5946, level: 'mega' },
  { name: 'Hyderabad', lat: 17.385, lon: 78.4867, level: 'mega' },
  { name: 'Chennai', lat: 13.0827, lon: 80.2707, level: 'mega' },
  { name: 'Kolkata', lat: 22.5726, lon: 88.3639, level: 'mega' },
  { name: 'Ahmedabad', lat: 23.0225, lon: 72.5714, level: 'mega' },
  { name: 'Jaipur', lat: 26.9124, lon: 75.7873, level: 'city' },
  { name: 'Surat', lat: 21.1702, lon: 72.8311, level: 'city' },
  { name: 'Lucknow', lat: 26.8467, lon: 80.9462, level: 'city' },
  { name: 'Chandigarh', lat: 30.7333, lon: 76.7794, level: 'city' },
  { name: 'Bhopal', lat: 23.2599, lon: 77.4126, level: 'city' },
  { name: 'Patna', lat: 25.5941, lon: 85.1376, level: 'city' },
  { name: 'Kochi', lat: 9.9312, lon: 76.2673, level: 'city' },
  { name: 'Goa', lat: 15.2993, lon: 74.124, level: 'city' },
  { name: 'Indore', lat: 22.7196, lon: 75.8577, level: 'city' },
  { name: 'Visakhapatnam', lat: 17.6868, lon: 83.2185, level: 'city' },
  { name: 'Varanasi', lat: 25.3176, lon: 82.9739, level: 'city' },
  { name: 'Amritsar', lat: 31.634, lon: 74.8723, level: 'city' },
  { name: 'Guwahati', lat: 26.1445, lon: 91.7362, level: 'city' },
  // International
  { name: 'Dubai', lat: 25.2048, lon: 55.2708, level: 'mega' },
  { name: 'Singapore', lat: 1.3521, lon: 103.8198, level: 'mega' },
  { name: 'London', lat: 51.5074, lon: -0.1278, level: 'mega' },
  { name: 'Tokyo', lat: 35.6762, lon: 139.6503, level: 'mega' },
  { name: 'New York', lat: 40.7128, lon: -74.006, level: 'mega' },
  { name: 'Paris', lat: 48.8566, lon: 2.3522, level: 'mega' },
  { name: 'Sydney', lat: -33.8688, lon: 151.2093, level: 'mega' },
  { name: 'Beijing', lat: 39.9042, lon: 116.4074, level: 'mega' },
  { name: 'Moscow', lat: 55.7558, lon: 37.6173, level: 'mega' },
  { name: 'São Paulo', lat: -23.5505, lon: -46.6333, level: 'mega' },
  { name: 'Cairo', lat: 30.0444, lon: 31.2357, level: 'mega' },
  { name: 'Istanbul', lat: 41.0082, lon: 28.9784, level: 'mega' },
  { name: 'Bangkok', lat: 13.7563, lon: 100.5018, level: 'mega' },
  { name: 'Los Angeles', lat: 34.0522, lon: -118.2437, level: 'mega' },
  { name: 'Seoul', lat: 37.5665, lon: 126.978, level: 'mega' },
  { name: 'Berlin', lat: 52.52, lon: 13.405, level: 'mega' },
  { name: 'Toronto', lat: 43.6532, lon: -79.3832, level: 'mega' },
];

function getLabelStyle(level) {
  switch (level) {
    case 'capital':
      return { font: 'bold 16px "Space Grotesk", sans-serif', pointSize: 11, pointColor: '#ff5252', farScale: 5e7 };
    case 'mega':
      return { font: 'bold 15px "Space Grotesk", sans-serif', pointSize: 9, pointColor: '#00e5ff', farScale: 4e7 };
    case 'city':
      return { font: '600 13px "Inter", sans-serif', pointSize: 7, pointColor: '#69f0ae', farScale: 1.5e7 };
    case 'town':
    default:
      return { font: '500 11px "Inter", sans-serif', pointSize: 5, pointColor: '#b0bec5', farScale: 5e6 };
  }
}

export default function GlobeViewer() {
  const viewerRef = useRef(null);
  const initDoneRef = useRef(false);
  const roadsLayerRef = useRef(null);
  const labelsLayerRef = useRef(null);
  const sentinelLayerRef = useRef(null);
  const baseLayerRef = useRef(null);

  const [imageryToast, setImageryToast] = useState(null);
  const [ready, setReady] = useState(false);

  const { state, dispatch } = useAthreix();
  const { flyToTrigger, cameraAction, selectedYear, activeLayers, analysisLayers, layerOpacities, aoi, location, activeChangeMaskGeoJSON, showChangeMask } = state;

  // ═══════════════════════════════════════════════════════════════════════════
  // INIT: Set up the Cesium Viewer after component mounts
  // ═══════════════════════════════════════════════════════════════════════════
  useEffect(() => {
    const tryInit = () => {
      if (initDoneRef.current) return;
      const viewer = viewerRef.current?.cesiumElement;
      if (!viewer) return;

      initDoneRef.current = true;

      // Maximise tile streaming throughput & concurrency
      RequestScheduler.maximumRequests = 48;
      RequestScheduler.maximumRequestsPerServer = 24;
      if (RequestScheduler.requestsByServer) {
        RequestScheduler.requestsByServer['server.arcgisonline.com:443'] = 32;
        RequestScheduler.requestsByServer['tiles.maps.eox.at:443'] = 24;
        RequestScheduler.requestsByServer['a.basemaps.cartocdn.com:443'] = 24;
        RequestScheduler.requestsByServer['b.basemaps.cartocdn.com:443'] = 24;
        RequestScheduler.requestsByServer['c.basemaps.cartocdn.com:443'] = 24;
      }

      // Globe & atmosphere rendering optimizations for instant tile streaming
      const globe = viewer.scene.globe;
      globe.show = true;
      globe.enableLighting = false;
      globe.depthTestAgainstTerrain = false;
      globe.baseColor = Color.fromCssColorString('#0a0d16'); // Prevents white screen if tiles fail to load
      globe.tileCacheSize = 2500; // Keep up to 2500 tiles in memory for instantaneous panning
      globe.preloadAncestors = true; // Show low-res parent tiles instantly while high-res stream in
      globe.preloadSiblings = true; // Preload adjacent tiles for silky smooth flying
      globe.maximumScreenSpaceError = 2.0; // Optimal balance of crisp resolution & fast streaming
      globe.loadingDescendantLimit = 16;
      globe.backFaceCulling = true;

      viewer.scene.skyAtmosphere.show = true;
      viewer.scene.fog.enabled = true;
      viewer.scene.fog.density = 0.00012;
      viewer.scene.fog.screenSpaceErrorFactor = 2.0;

      // ── Remove default Bing base layer ──────────────────────────────────
      viewer.imageryLayers.removeAll();

      // ── Layer 0: High-res satellite (Esri World Imagery) ────────────────
      const baseProvider = new UrlTemplateImageryProvider({
        url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        tilingScheme: new WebMercatorTilingScheme(),
        maximumLevel: 19,
        credit: 'Esri World Imagery',
        enablePickFeatures: false,
      });
      const baseLayer = viewer.imageryLayers.addImageryProvider(baseProvider);
      baseLayerRef.current = baseLayer;

      // ── Layer 1: Roads & highways ───────────────────────────────────────
      const roadsProvider = new UrlTemplateImageryProvider({
        url: 'https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}',
        tilingScheme: new WebMercatorTilingScheme(),
        maximumLevel: 19,
        hasAlphaChannel: true,
        credit: 'Esri Transportation',
      });
      const roadsLayer = viewer.imageryLayers.addImageryProvider(roadsProvider);
      roadsLayer.alpha = 0.9;
      roadsLayerRef.current = roadsLayer;

      // ── Layer 2: City names & country borders (CartoDB) ─────────────────
      const labelsProvider = new UrlTemplateImageryProvider({
        url: 'https://{s}.basemaps.cartocdn.com/rastertiles/voyager_only_labels/{z}/{x}/{y}@2x.png',
        subdomains: ['a', 'b', 'c', 'd'],
        tilingScheme: new WebMercatorTilingScheme(),
        maximumLevel: 19,
        hasAlphaChannel: true,
        credit: 'CartoDB / OSM',
      });
      const labelsLayer = viewer.imageryLayers.addImageryProvider(labelsProvider);
      labelsLayer.alpha = 1.0;
      labelsLayerRef.current = labelsLayer;

      // ── Layer 3: Esri Reference Labels (world boundaries & places) ──────
      const refProvider = new UrlTemplateImageryProvider({
        url: 'https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',
        tilingScheme: new WebMercatorTilingScheme(),
        maximumLevel: 19,
        hasAlphaChannel: true,
        credit: 'Esri Labels',
      });
      viewer.imageryLayers.addImageryProvider(refProvider);

      // ── Entity labels for cities (always visible, independent of tiles) ─
      CITY_LABELS.forEach((loc) => {
        const s = getLabelStyle(loc.level);
        viewer.entities.add({
          position: Cartesian3.fromDegrees(loc.lon, loc.lat, 50),
          point: {
            pixelSize: s.pointSize,
            color: Color.fromCssColorString(s.pointColor),
            outlineColor: Color.BLACK,
            outlineWidth: 2,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
            scaleByDistance: new NearFarScalar(1e4, 1.2, s.farScale, 0.4),
          },
          label: {
            text: loc.name,
            font: s.font,
            fillColor: Color.WHITE,
            outlineColor: Color.BLACK,
            outlineWidth: 4,
            style: LabelStyle.FILL_AND_OUTLINE,
            verticalOrigin: VerticalOrigin.BOTTOM,
            horizontalOrigin: HorizontalOrigin.CENTER,
            pixelOffset: new Cartesian2(0, -14),
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
            scaleByDistance: new NearFarScalar(1e3, 1.0, s.farScale, 0.5),
            translucencyByDistance: new NearFarScalar(s.farScale, 1.0, s.farScale * 1.5, 0.0),
          },
        });
      });

      // ── Initial camera position: 3D orbit over India ────────────────────
      viewer.camera.flyTo({
        destination: Cartesian3.fromDegrees(location.lon, location.lat, Math.max(1000, location.cameraAlt)),
        duration: 0,
      });
      setReady(true);
    };

    // Try immediately, then retry briefly in case viewer isn't ready yet
    tryInit();
    const retryTimer = setTimeout(tryInit, 500);
    const retryTimer2 = setTimeout(tryInit, 1500);
    return () => {
      initDoneRef.current = false;
      clearTimeout(retryTimer);
      clearTimeout(retryTimer2);
    };
  }, []);

  // ═══════════════════════════════════════════════════════════════════════════
  // TIMELINE: Swap imagery when selectedYear changes (2005 - 2026 Archive)
  // ═══════════════════════════════════════════════════════════════════════════
  useEffect(() => {
    if (!ready) return;
    const viewer = viewerRef.current?.cesiumElement;
    if (!viewer) return;
    if (sentinelLayerRef.current) viewer.imageryLayers.remove(sentinelLayerRef.current, true);
    sentinelLayerRef.current = null;
    baseLayerRef.current.show = selectedYear >= CURRENT_YEAR;
    if (selectedYear >= CURRENT_YEAR) {
      setImageryToast('Reference basemap · date varies');
    } else {
      const archive = historicalImagery(selectedYear);
      const provider = new UrlTemplateImageryProvider({
        url: archive.url, tilingScheme: new WebMercatorTilingScheme(), maximumLevel: 9, credit: 'NASA GIBS',
      });
      provider.errorEvent.addEventListener(() => setImageryToast(`${archive.title} · some tiles unavailable`));
      sentinelLayerRef.current = viewer.imageryLayers.addImageryProvider(provider, 1);
      setImageryToast(archive.title);
    }
    dispatch({ type: 'SET_IMAGERY_LOADING', payload: false });
  }, [selectedYear, ready, dispatch]);

  // ═══════════════════════════════════════════════════════════════════════════
  // ORBITAL: Render Real GeoJSON Change Polygons on the 3D Globe
  // ═══════════════════════════════════════════════════════════════════════════
  useEffect(() => {
    if (!initDoneRef.current) return;
    const viewer = viewerRef.current?.cesiumElement;
    if (!viewer) return;

    if (!ready) return;
    let disposed = false;
    const loaded = [];
    const add = async (geojson, color) => {
      const source = await GeoJsonDataSource.load(geojson, {
        stroke: Color.fromCssColorString(color), fill: Color.fromCssColorString(color).withAlpha(0.25),
        markerColor: Color.fromCssColorString(color), strokeWidth: 2, clampToGround: true,
      });
      if (!disposed && !viewer.isDestroyed()) {
        await viewer.dataSources.add(source);
        if (disposed && !viewer.isDestroyed()) viewer.dataSources.remove(source, true);
        else loaded.push(source);
      }
    };
    if (activeChangeMaskGeoJSON && showChangeMask) add(activeChangeMaskGeoJSON, '#ff6e40').catch(console.warn);
    const geom = aoi.geometry;
    const circle = geom?.type === 'Point' && geom.radius ? viewer.entities.add({
      position: Cartesian3.fromDegrees(...geom.coordinates),
      ellipse: { semiMajorAxis: geom.radius, semiMinorAxis: geom.radius,
        material: Color.CYAN.withAlpha(0.2), heightReference: HeightReference.CLAMP_TO_GROUND },
    }) : null;
    if (geom && !circle) add(geom, '#00e5ff').catch(console.warn);
    return () => {
      disposed = true;
      if (!viewer.isDestroyed()) {
        if (circle) viewer.entities.remove(circle);
        loaded.forEach(source => viewer.dataSources.remove(source, true));
      }
    };
  }, [ready, aoi.geometry, activeChangeMaskGeoJSON, showChangeMask]);

  // ═══════════════════════════════════════════════════════════════════════════
  // CAMERA ACTIONS: Zoom, tilt, compass
  // ═══════════════════════════════════════════════════════════════════════════
  useEffect(() => {
    if (!cameraAction) return;
    const viewer = viewerRef.current?.cesiumElement;
    if (!viewer) return;
    const cam = viewer.camera;

    switch (cameraAction.action) {
      case 'zoomIn': {
        const h = cam.positionCartographic.height;
        cam.zoomIn(Math.max(h * 0.4, 100));
        break;
      }
      case 'zoomOut': {
        const h = cam.positionCartographic.height;
        cam.zoomOut(Math.max(h * 0.4, 100));
        break;
      }
      case 'toggleTilt': {
        const pitch = CesiumMath.toDegrees(cam.pitch);
        cam.flyTo({
          destination: cam.position,
          orientation: {
            heading: cam.heading,
            pitch: pitch < -65 ? CesiumMath.toRadians(-40) : CesiumMath.toRadians(-89.9),
            roll: 0,
          },
          duration: 0.8,
        });
        break;
      }
      case 'resetNorth':
        cam.flyTo({
          destination: cam.position,
          orientation: { heading: 0, pitch: cam.pitch, roll: 0 },
          duration: 0.8,
        });
        break;
    }
  }, [cameraAction]);

  // ═══════════════════════════════════════════════════════════════════════════
  // FLY TO: Navigate to searched location
  // ═══════════════════════════════════════════════════════════════════════════
  useEffect(() => {
    if (!flyToTrigger) return;
    const viewer = viewerRef.current?.cesiumElement;
    if (!viewer) return;
    const { lat, lon } = flyToTrigger;

    viewer.camera.flyTo({
      destination: Cartesian3.fromDegrees(lon, lat, 3500),
      duration: 2.5,
      orientation: {
        heading: CesiumMath.toRadians(0),
        pitch: CesiumMath.toRadians(-45),
        roll: 0,
      },
    });
  }, [flyToTrigger]);

  // ═══════════════════════════════════════════════════════════════════════════
  // LAYER TOGGLES & MAP MODE
  // ═══════════════════════════════════════════════════════════════════════════
  useEffect(() => {
    if (!ready) return;
    labelsLayerRef.current.show = activeLayers.labels;
    roadsLayerRef.current.show = activeLayers.roads;
  }, [ready, activeLayers.labels, activeLayers.roads]);

  useEffect(() => {
    const viewer = viewerRef.current?.cesiumElement;
    if (!viewer || !ready) return;
    const layers = [];
    const controller = new AbortController();
    const center = aoi.center || location;
    const types = { ndvi: 'ndvi', ndwi: 'ndwi', ndbi: 'ndbi', sar: 'sar_vv' };
    const timer = setTimeout(() => {
      for (const [key, layer_type] of Object.entries(types)) {
        if (!analysisLayers[key]) continue;
        apiFetch('/api/ee/tiles', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          signal: controller.signal, body: JSON.stringify({ lat: center.lat, lon: center.lon,
            year: selectedYear, layer_type, aoi: aoi.geometry }) })
          .then(res => res.json()).then(data => {
            if (controller.signal.aborted || viewer.isDestroyed()) return;
            if (data.status !== 'success') throw new Error('Spectral layer unavailable');
            const layer = viewer.imageryLayers.addImageryProvider(new UrlTemplateImageryProvider({
              url: data.tile_url, tilingScheme: new WebMercatorTilingScheme(), credit: 'Earth Engine',
            }));
            layer.alpha = layerOpacities[key] ?? 0.7;
            layers.push(layer);
          }).catch(() => {
            if (!controller.signal.aborted) setImageryToast('Some spectral layers unavailable');
          });
      }
    }, 350);
    return () => {
      clearTimeout(timer);
      controller.abort();
      if (!viewer.isDestroyed()) layers.forEach(layer => viewer.imageryLayers.remove(layer, true));
    };
  }, [ready, aoi, location.lat, location.lon, selectedYear, analysisLayers, layerOpacities]);

  // ═══════════════════════════════════════════════════════════════════════════
  // HUD: Track camera position
  // ═══════════════════════════════════════════════════════════════════════════
  const handleCameraMove = useCallback(() => {
    const viewer = viewerRef.current?.cesiumElement;
    if (!viewer) return;
    const carto = Cartographic.fromCartesian(viewer.camera.position);
    if (carto) {
      const alt = carto.height;
      dispatch({
        type: 'SET_LOCATION',
        payload: {
          lat: CesiumMath.toDegrees(carto.latitude),
          lon: CesiumMath.toDegrees(carto.longitude),
          cameraAlt: alt,
        },
      });
    }
  }, [dispatch]);

  // ═══════════════════════════════════════════════════════════════════════════
  // CLICK: Pick coordinates on globe
  // ═══════════════════════════════════════════════════════════════════════════
  const handleClick = useCallback(
    (movement) => {
      const viewer = viewerRef.current?.cesiumElement;
      if (!viewer) return;
      const ray = viewer.camera.getPickRay(movement.position);
      const cartesian = viewer.scene.globe.pick(ray, viewer.scene);
      if (defined(cartesian)) {
        const carto = Cartographic.fromCartesian(cartesian);
        dispatch({
          type: 'SET_LOCATION',
          payload: {
            lat: CesiumMath.toDegrees(carto.latitude),
            lon: CesiumMath.toDegrees(carto.longitude),
            elevation: carto.height,
          },
        });
      }
    },
    [dispatch]
  );

  return (
    <div className="globe-container">
      {imageryToast && (
        <div className="imagery-toast glass-panel-subtle">
          <span className="toast-icon">🛰️</span>
          <span>{imageryToast}</span>
        </div>
      )}

      <Viewer
        ref={viewerRef}
        full
        animation={false}
        baseLayerPicker={false}
        fullscreenButton={false}
        geocoder={false}
        homeButton={false}
        infoBox={false}
        navigationHelpButton={false}
        sceneModePicker={false}
        selectionIndicator={false}
        timeline={false}
        vrButton={false}
      >
        <Scene backgroundColor={Color.fromCssColorString('#06080f')} />
        <Camera onMoveEnd={handleCameraMove} />
        <ScreenSpaceEventHandler>
          <ScreenSpaceEvent action={handleClick} type={ScreenSpaceEventType.LEFT_CLICK} />
        </ScreenSpaceEventHandler>
      </Viewer>
    </div>
  );
}
