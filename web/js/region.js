// Regions in the browser (US-NY brief, Stage 4; pipeline regions/__init__.py).
// What a region decides on screen and in print: the place search, the map's
// start view, units, date formats and the attribution templates. The model
// frame itself is region-neutral.
//
// GB-SCT is the default and reproduces, string for string, what the app did
// before regions existed (the Scottish 3MF hashes depend on it).

export const FT_PER_M = 1 / 0.3048;          // international foot
export const ACRES_PER_HA = 2.4710538;
export const NY_BOX = { minLat: 40.4, maxLat: 45.1, minLon: -79.8, maxLon: -71.8 };   // as the pipeline

export const REGIONS = {
  'GB-SCT': { code: 'GB-SCT', group: 'Scotland', locale: 'en-GB', units: 'metric', countrycodes: 'gb',
    start: { lat: 56.0, lon: -3.8, zoom: 9 }, os: true },
  'GB': { code: 'GB', group: 'United Kingdom', locale: 'en-GB', units: 'metric', countrycodes: 'gb',
    start: { lat: 54.5, lon: -2.5, zoom: 6 }, os: true },
  'US-NY': { code: 'US-NY', group: 'New York', locale: 'en-US', units: 'us', countrycodes: 'us',
    start: { lat: 42.9, lon: -75.6, zoom: 7 }, os: false },
};
export const DEFAULT_REGION = 'GB-SCT';

export const region = code => REGIONS[code] || REGIONS[DEFAULT_REGION];

// A bbox ({minLat, ...}) or a centre, by its centre: New York or the default.
export function regionOfBBox(b) {
  if (!b) return DEFAULT_REGION;
  const lat = (b.minLat + b.maxLat) / 2, lon = (b.minLon + b.maxLon) / 2;
  const B = NY_BOX;
  return lat >= B.minLat && lat <= B.maxLat && lon >= B.minLon && lon <= B.maxLon ? 'US-NY' : DEFAULT_REGION;
}

// The region of what is on screen: the site record's own field, then the
// bundle's, then the area's.
export function regionOf({ site = null, bundle = null, bbox = null } = {}) {
  return site?.properties?.region || bundle?.region || regionOfBBox(bbox);
}

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
  'November', 'December'];

// Dates. 'long': "2 December 2026" (GB) or "December 2, 2026" (US).
// 'engraving': the base of the print. GB keeps its existing short form
// ("2 Dec 2026") so Scottish print files stay byte-identical.
export function formatDate(d, code = DEFAULT_REGION, style = 'long') {
  const r = region(code);
  if (style === 'engraving' && r.locale === 'en-GB') return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  const day = d.getDate(), month = MONTHS[d.getMonth()], year = d.getFullYear();
  return r.locale === 'en-US' ? `${month} ${day}, ${year}` : `${day} ${month} ${year}`;
}

const trim = v => +v.toFixed(v >= 100 ? 0 : v >= 10 ? 1 : 2);
const groupNum = (v, locale) => v.toLocaleString(locale);

// Lengths: metric "1.2 km" / "350 m"; US "0.75 mi (1.2 km)" / "1,150 ft (350 m)".
export function formatLength(m, code = DEFAULT_REGION) {
  const metric = m >= 1000 ? `${trim(m / 1000)} km` : `${Math.round(m)} m`;
  if (region(code).units !== 'us') return metric;
  const ft = m * FT_PER_M;
  const us = ft >= 2640 ? `${trim(ft / 5280)} mi` : `${groupNum(Math.round(ft), 'en-US')} ft`;
  return `${us} (${metric})`;
}

// Heights: "45 m" / "148 ft (45 m)".
export function formatHeight(m, code = DEFAULT_REGION) {
  const metric = `${trim(m)} m`;
  return region(code).units === 'us' ? `${groupNum(Math.round(m * FT_PER_M), 'en-US')} ft (${metric})` : metric;
}

// Areas from hectares: "30.8 ha" / "76.1 acres (30.8 ha)".
export function formatArea(ha, code = DEFAULT_REGION) {
  const metric = `${trim(ha)} ha`;
  return region(code).units === 'us' ? `${trim(ha * ACRES_PER_HA)} acres (${metric})` : metric;
}

// The print's scale bar: the longest round length that fits maxMm.
// Metric as before; US in feet, then miles.
export function scaleBar(mPerMm, maxMm, code = DEFAULT_REGION) {
  if (region(code).units !== 'us') {
    const metres = [2000, 1000, 500, 250, 200, 100, 50, 20, 10].find(v => v / mPerMm <= maxMm) || 10;
    return { metres, label: metres >= 1000 ? `${metres / 1000} km` : `${metres} m` };
  }
  const feet = [10560, 5280, 2640, 2000, 1000, 500, 200, 100, 50].find(f => f / FT_PER_M / mPerMm <= maxMm) || 50;
  const label = feet >= 5280 ? `${feet / 5280} mi` : feet === 2640 ? '1/2 mi' : `${groupNum(feet, 'en-US')} ft`;
  return { metres: feet / FT_PER_M, label };
}

// The OS credit is for British maps only.
export const osCredit = code => (region(code).os ? ' Contains OS data © Crown copyright and database right 2026.' : '');
