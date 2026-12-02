// Pure helpers for the NAEI emissions drape (pollution brief, Stage 3), free
// of three.js and the DOM so Node can test them.
//
// Each pollutant in the bundle's pollution.naei.pollutants has a clipped 1 km
// grid (pipeline providers/naei.py): integers `data` (row 0 north) with
// value = q * scale + offset and `nodata`; `model_share`, the share of each
// cell inside the model; and `nodes_app`, the cell corners already taken from
// BNG into the app frame (metres east and north of the model's SW corner),
// w + 1 per row, rows from the north. Painting the cells from those corners
// keeps them on the BNG grid, which is turned a little against the model.

// Sequential, colour-blind-safe ramp (ColorBrewer YlOrBr, 5 classes), lightest = lowest.
export const RAMP = ['#ffffd4', '#fed98e', '#fe9929', '#d95f0e', '#993404'];
export const DRAPE_DEFAULT_OPACITY = 0.7;
export const GRID_LINE = 'rgba(34,29,24,0.35)';     // faint cell edges
export const DRAPE_POLLUTANTS = ['nox', 'pm2_5', 'pm10', 'so2', 'nh3', 'nmvoc', 'co2'];

// Cell values (NaN for nodata), row 0 north.
export function decodeValues(grid) {
  const out = new Float64Array(grid.w * grid.h);
  grid.data.forEach((q, i) => { out[i] = q === grid.nodata ? NaN : q * grid.scale + grid.offset; });
  return out;
}

// k-1 breaks splitting the values into k quantile classes, as the pipeline's
// naei.quantile_breaks (numpy's linear quantiles; ties collapse).
export function quantileBreaks(values, k = 5) {
  const v = [...values].filter(Number.isFinite).sort((a, b) => a - b);
  if (!v.length) return [];
  const q = p => { const h = (v.length - 1) * p, i = Math.floor(h); return i + 1 < v.length ? v[i] + (h - i) * (v[i + 1] - v[i]) : v[i]; };
  const out = [];
  for (let i = 1; i < k; i++) { const b = q(i / k); if (!out.length || b > out.at(-1)) out.push(b); }
  return out;
}

// Class 0..breaks.length for a value (a value equal to a break goes in the
// class below it, as numpy.digitize with right=True); -1 for nodata.
export function classOf(v, breaks) {
  if (!Number.isFinite(v)) return -1;
  let c = 0;
  while (c < breaks.length && v > breaks[c]) c++;
  return c;
}

// The colours for n classes, spread across the ramp (fewer classes when ties collapse).
export function classColours(n) {
  if (n >= RAMP.length) return RAMP.slice();
  if (n <= 1) return [RAMP[2]];
  return Array.from({ length: n }, (_, i) => RAMP[Math.round(i * (RAMP.length - 1) / (n - 1))]);
}

// The breaks in use: across all curated sites (data/naei_breaks.json; the
// default, so sites can be compared) or from this site's own model cells.
export function breaksFor(p, { mode = 'sites', shared = null } = {}) {
  if (mode === 'site') {
    const v = decodeValues(p.grid), s = p.grid.model_share;
    return quantileBreaks([...v].filter((x, i) => s[i] > 0));
  }
  const b = shared?.pollutants?.[p.code];
  return b && b.year === p.year ? b.breaks : quantileBreaks(decodeValues(p.grid));
}

// One quad per cell in print mm (flat [x0,y0, x1,y1, x2,y2, x3,y3]: NW, NE, SE, SW).
export function cellQuads(grid, mmPerM) {
  const N = grid.nodes_app, stride = grid.w + 1, out = [];
  const at = (i, j) => [N[2 * (j * stride + i)] * mmPerM, N[2 * (j * stride + i) + 1] * mmPerM];
  for (let j = 0; j < grid.h; j++) for (let i = 0; i < grid.w; i++) out.push([...at(i, j), ...at(i + 1, j), ...at(i + 1, j + 1), ...at(i, j + 1)]);
  return out;
}

const fmt = v => (v >= 100 ? Math.round(v).toLocaleString('en-GB') : v >= 1 ? +v.toPrecision(3) + '' : +v.toPrecision(2) + '');

// Legend rows: one per class, lowest first, with its range (MODELLED values,
// ASSUMED breaks).
export function legendRows(breaks, unit, { min = null, max = null } = {}) {
  const colours = classColours(breaks.length + 1);
  return colours.map((colour, c) => {
    const lo = c === 0 ? null : breaks[c - 1], hi = c === breaks.length ? null : breaks[c];
    const text = lo == null ? `up to ${fmt(hi ?? max ?? 0)}` : hi == null ? `over ${fmt(lo)}` : `${fmt(lo)}–${fmt(hi)}`;
    return { colour, text: `${text} ${unit}` };
  });
}

// "t/km²/yr, MODELLED (NAEI 2024)"
export const unitLabel = p => `${p.unit}, MODELLED (NAEI ${p.year})`;

// The caption line while the drape is on (null when off or no section).
export function emissionsCaption(sec, code, on, { mode = 'sites', classes = 5 } = {}) {
  const p = sec?.pollutants?.[code];
  if (!p || !on) return null;
  const licence = /to verify/i.test(sec.licence_status || '') ? ' Licence to verify.' : '';
  const basis = mode === 'site' ? 'quantile classes of this model\'s cells' : 'quantile classes across all curated sites';
  return `${p.pollutant} emissions, ${p.year} (NAEI ${p.year} 1 km grid, MODELLED), ${p.unit}; each square is one grid cell; colours: ${classes} ${basis} (ASSUMED). ${sec.caveat}${licence}`;
}
