import React, { useEffect, useState } from 'react';
import { useAthreix } from '../../context/AthreixContext.jsx';
import { apiFetch } from '../../services/api.js';

export default function PixelInspector() {
  const { state, dispatch } = useAthreix();
  const target = state.pixelTarget;
  const [reading, setReading] = useState(null);
  useEffect(() => {
    if (!target) return;
    const controller = new AbortController();
    setReading(null);
    apiFetch('/api/ee/pixel-spectrum', {
      method: 'POST', signal: controller.signal, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(target),
    }).then(res => res.json()).then(result => {
      if (!controller.signal.aborted) setReading(result);
    }).catch(() => {
      if (!controller.signal.aborted) setReading({ error: 'Pixel data unavailable.' });
    });
    return () => controller.abort();
  }, [target]);

  if (!target) return null;
  return (
    <div className="draw-analyze pixel-inspector glass-panel">
      <div className="draw-analyze-header">
        <strong>Sentinel-2 pixel spectrum</strong>
        <button className="temporal-close-btn" aria-label="Close pixel inspector"
          onClick={() => dispatch({ type: 'SET_PIXEL_TARGET', payload: null })}>✕</button>
      </div>
      <p>{target.lat.toFixed(5)}, {target.lon.toFixed(5)} · {target.year}</p>
      {!reading ? <p>Reading reflectance…</p> : reading.status !== 'success' ?
        <p role="status">{reading.error || reading.reason || 'Pixel data unavailable.'}</p> : <>
          <p>{reading.acquisition_date} · {reading.spacecraft}</p>
          <table>
            <thead><tr><th>Band</th><th>Native pixel</th><th>Reflectance</th></tr></thead>
            <tbody>{reading.spectral_curve.map(band => (
              <tr key={band.band}><td title={band.name}>{band.band} · {band.wavelength_nm} nm</td>
                <td>{band.native_resolution_m} m</td><td>{band.reflectance?.toFixed(4) ?? 'Unavailable'}</td></tr>
            ))}</tbody>
          </table>
        </>}
    </div>
  );
}
