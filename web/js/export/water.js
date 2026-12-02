// Water layer downloads (water brief, Stage 4): a provenance manifest and a
// GeoJSON of what the model shows, both generated from the bundle's water
// section. Nothing here is typed in by hand: names, versions, layer ids,
// wording, tolerances, attributions and licence status all come from the data.
// Screen-side artefacts only; the print files never read the water section.
import { decodeGrid } from '../scene/surface-water-math.js';
import { WATER_GROUPS } from '../scene/legend.js';

const M_PER_DEG_LAT = 111320;    // as web/js/geo.js and the pipeline's app frame

// The bbox in either spelling (bundle: min_lat; web state: minLat).
function bboxOf(b) {
  return { minLat: b.minLat ?? b.min_lat, maxLat: b.maxLat ?? b.max_lat, minLon: b.minLon ?? b.min_lon, maxLon: b.maxLon ?? b.max_lon };
}

// App-frame metres (east and north of the bbox SW corner, equirectangular at
// the mid-latitude) back to lon/lat.
export function appToLonLat(bbox) {
  const b = bboxOf(bbox), mlon = M_PER_DEG_LAT * Math.cos((b.minLat + b.maxLat) / 2 * Math.PI / 180);
  const r = v => Math.round(v * 1e6) / 1e6;
  return (x, y) => [r(b.minLon + x / mlon), r(b.minLat + y / M_PER_DEG_LAT)];
}

// Flat rings [x0, y0, x1, y1, …] to a closed GeoJSON ring.
function ring(flat, to) {
  const out = [];
  for (let i = 0; i < flat.length; i += 2) out.push(to(flat[i], flat[i + 1]));
  if (out.length && (out[0][0] !== out.at(-1)[0] || out[0][1] !== out.at(-1)[1])) out.push(out[0]);
  return out;
}
const lonlat = (x, y) => [x, y];

// Cells passing test(v) as rectangles: runs along each row, merged down the
// rows while a run repeats exactly. Returns [col0, row0, col1, row1] (exclusive).
export function cellRects(cells, w, h, test) {
  const done = [];
  let open = new Map();
  for (let j = 0; j < h; j++) {
    const next = new Map();
    for (let x = 0; x < w;) {
      if (!test(cells[j * w + x])) { x++; continue; }
      let e = x + 1;
      while (e < w && test(cells[j * w + e])) e++;
      const k = x * 65536 + e, r = open.get(k);
      if (r) { r[3] = j + 1; next.set(k, r); open.delete(k); } else next.set(k, [x, j, e, j + 1]);
      x = e;
    }
    for (const r of open.values()) done.push(r);
    open = next;
  }
  for (const r of open.values()) done.push(r);
  return done;
}

const BANDS = [
  // [key, test on the cell byte, SEPA layer key]
  ['low', v => (v & 3) >= 1, 'low'],
  ['medium', v => (v & 3) >= 2, 'medium'],
  ['high', v => (v & 3) === 3, 'high'],
  ['medium_cc', v => (v & 4) !== 0, 'medium_cc'],
];

// GeoJSON FeatureCollection (WGS84 lon/lat) of the water layers for one site:
//   - each supply catchment clipped to the model (from the app-frame rings),
//   - each whole catchment, as simplified in the bundle,
//   - each SEPA band as the model's 4 m cells (low = low or higher, etc.).
export function waterGeoJSON(water, bbox, { name = null } = {}) {
  const features = [], to = appToLonLat(bbox);
  const ws = water?.supply_catchments;
  if (ws) {
    const src = ws.source || {};
    const base = { label: 'DATA', publisher: src.publisher, source_layer: src.layer, source_title: src.title, service: src.service,
      data_last_edited: src.data_last_edited, fetched: ws.fetched, licence_status: src.licence_status, attribution: ws.attribution };
    for (const c of ws.catchments || []) {
      const common = { ...base, layer: 'supply_catchment', plant: c.plant, facility_id: c.facility_id, area_km2: c.area_km2 };
      if (c.clip?.length) features.push({ type: 'Feature',
        properties: { ...common, part: 'within model', share_of_model: c.share_of_bbox, extends_beyond: c.extends_beyond,
          simplified_m: ws.tolerances_m?.clip, simplification: 'ASSUMED' },
        geometry: { type: 'MultiPolygon', coordinates: c.clip.map(poly => poly.map(r => ring(r, to))) } });
      if (c.full?.length) features.push({ type: 'Feature',
        properties: { ...common, part: 'whole catchment', share_in_model: c.share_in_bbox,
          simplified_m: ws.tolerances_m?.full, simplification: 'ASSUMED' },
        geometry: { type: 'MultiPolygon', coordinates: c.full.map(poly => poly.map(r => ring(r, lonlat))) } });
    }
  }
  const sw = water?.surface_water;
  if (sw?.grid?.data?.length) {
    const g = sw.grid, cells = decodeGrid(g), b = bboxOf(bbox);
    const H = (b.maxLat - b.minLat) * M_PER_DEG_LAT;
    for (const [key, test, lk] of BANDS) {
      const L = sw.layers?.[lk];
      if (!L) continue;
      const rects = cellRects(cells, g.w, g.h, test);
      if (!rects.length) continue;
      // row 0 is north: y in app metres runs up from the south edge
      const coords = rects.map(([x0, j0, x1, j1]) => {
        const X0 = x0 * g.dx_m, X1 = x1 * g.dx_m, Yn = H - j0 * g.dy_m, Ys = H - j1 * g.dy_m;
        return [[to(X0, Ys), to(X1, Ys), to(X1, Yn), to(X0, Yn), to(X0, Ys)]];
      });
      features.push({ type: 'Feature',
        properties: { label: 'MODELLED', layer: 'surface_water', band: key, includes: key === 'low' ? 'low, medium and high' : key === 'medium' ? 'medium and high' : key,
          sepa_layer_id: L.id, sepa_layer_name: L.name, probability: L.probability, scenario: L.scenario, scenario_field: L.scenario_field,
          wording: L.wording, map: sw.map, map_version: sw.map_version, data_version: L.version, issue_date: L.issue_date, service: sw.service,
          fetched: sw.fetched, share_of_model: sw.share_of_bbox?.[key],
          cell_m: sw.assumptions?.cell_m, sampling: sw.assumptions?.sampling, sampling_label: 'ASSUMED',
          caveat: sw.caption, licence: sw.licence, attribution: sw.attribution },
        geometry: { type: 'MultiPolygon', coordinates: coords } });
    }
  }
  return { type: 'FeatureCollection', name: name ? `${name}: water layers` : 'water layers',
    hyperscale_landscapes: { schema: 'hyperscale-landscapes/water-geojson@1', crs: 'WGS84 lon/lat (EPSG:4326)', bbox: bboxOf(bbox) },
    features };
}

// The provenance manifest: what each water layer is, where it came from, how
// it was fetched and drawn, and how it is labelled on the model.
export function waterManifest(water, { name = null, bbox = null, shown = {}, generated = new Date().toISOString().slice(0, 10) } = {}) {
  const ws = water?.supply_catchments, sw = water?.surface_water;
  const out = { schema: 'hyperscale-landscapes/water-manifest@1', site: name, bbox: bbox ? bboxOf(bbox) : null, generated,
    description: 'The water supply catchments (Scottish Water) and SEPA surface-water extents for this model, with where each came from and how it is drawn. The SEPA extents are modelled, not observed.',
    label_groups: Object.fromEntries(WATER_GROUPS), layers: {} };
  if (ws) out.layers.supply_catchments = {
    shown: !!shown.supply, label: 'DATA', ...ws.source, fetched: ws.fetched,
    in_any: ws.in_any, note: ws.note, share_of_model: ws.share_of_bbox,
    catchments: (ws.catchments || []).map(c => ({ plant: c.plant, facility_id: c.facility_id, area_km2: c.area_km2,
      share_of_model: c.share_of_bbox, share_in_model: c.share_in_bbox, extends_beyond: c.extends_beyond, centroid: c.centroid, reach: c.reach })),
    method: { query: 'ArcGIS REST query, envelope in British National Grid', query_margin_m: ws.query_margin_m, frames: ws.frames },
    assumed: { simplification_m: ws.tolerances_m, display: 'tint and dashed boundary; where the model edge cuts a catchment the boundary is drawn plain' },
    schematic: (ws.catchments || []).some(c => c.extends_beyond)
      ? 'edge arrows point from each catchment toward its whole-catchment centroid; the glyph shape and length are not data' : null,
    extras_not_shown: ws.extras, attribution: ws.attribution, labels: ws.labels };
  if (sw) out.layers.surface_water = {
    shown: !!shown.runoff, label: 'MODELLED', map: sw.map, map_version: sw.map_version, service: sw.service, fetched: sw.fetched,
    bands: Object.fromEntries(Object.entries(sw.layers || {}).map(([k, L]) => [k, { sepa_layer_id: L.id, name: L.name, probability: L.probability,
      scenario: L.scenario, scenario_field: L.scenario_field, wording: L.wording, data_version: L.version, issue_date: L.issue_date,
      features_fetched: L.features, method: L.method, share_of_model: L.share_of_bbox }])),
    share_of_model: sw.share_of_bbox, not_available: sw.unavailable,
    grid: { format: sw.grid?.format, w: sw.grid?.w, h: sw.grid?.h, dx_m: sw.grid?.dx_m, dy_m: sw.grid?.dy_m, frame: sw.grid?.frame, bits: sw.grid?.bits },
    assumed: { ...sw.assumptions, display: 'nested bands, lightest (low) to darkest (high); medium with climate change as an outline only; adjustable opacity' },
    caveat: sw.caption, licence: sw.licence, attribution: sw.attribution, labels: sw.labels };
  return out;
}
