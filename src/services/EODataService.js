import { apiFetch } from './api.js';
import { CURRENT_YEAR } from './imagery.js';

export async function getDataAvailability(lat, lon) {
  try {
    const response = await apiFetch(`/api/catalog/availability?lat=${lat}&lon=${lon}`, { signal: AbortSignal.timeout(27000) });
    if (!response.ok) throw new Error('Catalogue unavailable');
    const data = await response.json();
    return catalogYears(data);
  } catch {
    return catalogYears();
  }
}

export function catalogYears(data) {
  return Array.from({ length: CURRENT_YEAR - 2012 }, (_, index) => {
    const year = 2013 + index;
    const hasScene = data?.years_with_scenes?.includes(year);
    return { year, hasData: hasScene ? true : data && !data.truncated && year >= 2017 ? false : null };
  });
}

export function formatCoords(lat, lon) {
  const latDir = lat >= 0 ? 'N' : 'S';
  const lonDir = lon >= 0 ? 'E' : 'W';
  return `${Math.abs(lat).toFixed(4)}°${latDir}, ${Math.abs(lon).toFixed(4)}°${lonDir}`;
}

export function estimateViewportArea(cameraAlt) {
  const widthKm = cameraAlt * 0.001 * 2;
  return (widthKm * widthKm).toFixed(0);
}
