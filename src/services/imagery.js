export const CURRENT_YEAR = new Date().getFullYear();
export const ESRI_IMAGERY = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';

export function historicalImagery(year) {
  const date = `${year}-10-15`;
  const layer = year >= 2017 ? 'VIIRS_SNPP_CorrectedReflectance_TrueColor' : 'MODIS_Terra_CorrectedReflectance_TrueColor';
  const matrix = "GoogleMapsCompatible_Level9";
  return {
    url: `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/${layer}/default/${date}/${matrix}/{z}/{y}/{x}.jpg`,
    title: `NASA GIBS · ${date}`,
  };
}
