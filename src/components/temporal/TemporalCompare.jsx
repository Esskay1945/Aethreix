import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { useAthreix } from '../../context/AthreixContext.jsx';
import { apiFetch } from '../../services/api.js';

export default function TemporalCompare() {
  const { state, dispatch } = useAthreix();
  const selection = state.temporalCompare;
  if (!selection.active) return null;

  return <Comparison key={JSON.stringify(selection)} selection={selection}
    close={() => dispatch({ type: 'SET_TEMPORAL_COMPARE', payload: { active: false } })} />;
}

function Comparison({ selection, close }) {
  const { location, aoi, beforeYear, afterYear } = selection;
  const [before, setBefore] = useState(beforeYear);
  const [after, setAfter] = useState(afterYear);
  const [mode, setMode] = useState('swipe');
  const [position, setPosition] = useState(50);
  const [showAfter, setShowAfter] = useState(true);
  const center = aoi?.center || location;
  const maxYear = new Date().getFullYear();

  useEffect(() => {
    if (mode !== 'flicker') return;
    const timer = setInterval(() => setShowAfter(current => !current), 800);
    return () => clearInterval(timer);
  }, [mode]);

  const validYears = before >= 2017 && after <= maxYear && before < after;
  const sideBySide = mode === 'sidebyside';
  return (
    <div className="temporal-compare glass-panel">
      <div className="temporal-header">
        <span className="temporal-title">Compare Sentinel-2 composites</span>
        <button aria-label="Close comparison" className="temporal-close-btn" onClick={close}>✕</button>
      </div>
      <div className="temporal-options">
        <label>Before <input type="number" min="2017" max={maxYear} value={before} onChange={e => setBefore(Number(e.target.value))} /></label>
        <label>After <input type="number" min="2017" max={maxYear} value={after} onChange={e => setAfter(Number(e.target.value))} /></label>
        {Object.entries({ swipe: 'Swipe', flicker: 'Flicker', sidebyside: 'Side by side' }).map(([key, label]) =>
          <button key={key} className={`temporal-mode-btn ${mode === key ? 'active' : ''}`}
            onClick={() => setMode(key)}>{label}</button>)}
      </div>
      {validYears ? <div className={`temporal-comparison-area comparison-maps ${sideBySide ? 'split' : ''}`}>
        <ImageryPane {...{ center, aoi }} year={before} hidden={mode === 'flicker' && showAfter} />
        <ImageryPane {...{ center, aoi }} year={after} hidden={mode === 'flicker' && !showAfter}
          clip={mode === 'swipe' ? `inset(0 0 0 ${position}%)` : undefined} />
      </div> : <div className="temporal-options">Choose two different years in chronological order from 2017 onward.</div>}
      {validYears && mode === 'swipe' &&
        <label className="temporal-options">Swipe divider
          <input type="range" min="5" max="95" value={position} onChange={e => setPosition(Number(e.target.value))} />
        </label>}
    </div>
  );
}

function ImageryPane({ center, aoi, year, clip, hidden }) {
  const container = useRef();
  const [status, setStatus] = useState('');
  const { lat, lon } = center;
  const geometry = aoi?.geometry;
  useEffect(() => {
    const map = L.map(container.current, { zoomControl: false, attributionControl: false, dragging: false,
      scrollWheelZoom: false, doubleClickZoom: false, boxZoom: false, keyboard: false, touchZoom: false })
      .setView([lat, lon], 13);
    const resize = new ResizeObserver(() => {
      map.invalidateSize();
      map.setView([lat, lon], 13, { animate: false });
    });
    resize.observe(container.current);
    const controller = new AbortController();
    setStatus('Loading imagery…');
    apiFetch('/api/ee/tiles', {
      method: 'POST', signal: controller.signal, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lat, lon, year, layer_type: 'true_color', aoi: geometry?.type === 'Point' && !geometry.radius ? null : geometry }),
    }).then(response => response.json()).then(result => {
      if (controller.signal.aborted) return;
      if (result.status !== 'success') throw new Error(result.error || 'No imagery available.');
      const tile = L.tileLayer(result.tile_url).addTo(map);
      tile.once('load', () => setStatus(''));
      tile.on('tileerror', () => setStatus('Some imagery tiles unavailable.'));
    }).catch(error => {
      if (!controller.signal.aborted) setStatus(error.message);
    });
    return () => { controller.abort(); resize.disconnect(); map.remove(); };
  }, [lat, lon, year, geometry]);
  return <div className="comparison-pane" style={{ clipPath: clip, visibility: hidden ? 'hidden' : 'visible' }}>
    <div ref={container} className="comparison-map" />
    <div className="comparison-caption" style={clip ? { left: "auto", right: 8 } : undefined}>{year} · Earth Engine{status && ` · ${status}`}</div>
  </div>;
}
