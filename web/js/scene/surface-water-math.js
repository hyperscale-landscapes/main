// Pure helpers for the SEPA surface-water drape (water brief, Stage 3), free
// of three.js and the DOM so they can be tested in Node.
//
// The bundle's water.surface_water.grid (pipeline providers/surface_water.py)
// spans the model area exactly, row 0 north, one byte per cell:
//   bits 0-1: highest present-day likelihood (0 none, 1 low, 2 medium, 3 high)
//   bit 2:    inside the medium + climate change extent
// run-length coded as a flat [value, count, value, count, …] list.

// Colours (ASSUMED): nested bands, lightest (low) to darkest (high), and the
// climate-change extent as an outline only, in a colour apart from the blues
// and from the red line.
export const SW_COLOURS = { low: '#c6dbef', medium: '#6baed6', high: '#2171b5', cc: '#cc79a7' };
export const SW_DEFAULT_OPACITY = 0.75;
const LEVELS = ['low', 'medium', 'high'];

export function decodeGrid(g) {
  const out = new Uint8Array(g.w * g.h);
  let at = 0;
  for (let i = 0; i < g.data.length; i += 2) {
    out.fill(g.data[i], at, at + g.data[i + 1]);
    at += g.data[i + 1];
  }
  if (at !== g.w * g.h) throw new Error(`surface-water grid: runs cover ${at} cells, expected ${g.w * g.h}`);
  return out;
}

const hex = c => [parseInt(c.slice(1, 3), 16), parseInt(c.slice(3, 5), 16), parseInt(c.slice(5, 7), 16)];

// RGBA pixels (one per cell) for the drape: bands filled, the climate-change
// extent outlined where it meets cells outside it (the model edge is not an
// outline). show: { bands, cc } booleans.
export function gridPixels(cells, w, h, { bands = true, cc = true, colours = SW_COLOURS } = {}) {
  const px = new Uint8ClampedArray(w * h * 4);
  const C = [null, ...LEVELS.map(k => hex(colours[k]))], CC = hex(colours.cc);
  for (let j = 0, i = 0; j < h; j++) for (let x = 0; x < w; x++, i++) {
    const v = cells[i];
    let rgb = bands && (v & 3) ? C[v & 3] : null;
    if (cc && (v & 4)) {
      const out = (x > 0 && !(cells[i - 1] & 4)) || (x < w - 1 && !(cells[i + 1] & 4))
        || (j > 0 && !(cells[i - w] & 4)) || (j < h - 1 && !(cells[i + w] & 4));
      if (out) rgb = CC;
    }
    if (rgb) { px.set(rgb, i * 4); px[i * 4 + 3] = 255; }
  }
  return px;
}

// Share of the model area in each band, from the cells (as the bundle's
// share_of_bbox, which comes from the same grid).
export function bandShares(cells) {
  const n = cells.length, c = [0, 0, 0, 0];
  let cc = 0;
  for (const v of cells) { c[v & 3]++; if (v & 4) cc++; }
  return { low: (c[1] + c[2] + c[3]) / n, medium: (c[2] + c[3]) / n, high: c[3] / n, medium_cc: cc / n };
}

// Legend rows in SEPA's own likelihood wording, from the bundle (MODELLED).
export function legendRows(sec) {
  const L = sec?.layers || {}, rows = [];
  for (const k of ['high', 'medium', 'low']) {
    if (!L[k]) continue;
    rows.push({ band: k, colour: SW_COLOURS[k],
      text: `${k[0].toUpperCase()}${k.slice(1)} likelihood: ${(L[k].wording || '').replace(/\.$/, '').replace(/^Each/, 'each')} (MODELLED)` });
  }
  if (L.medium_cc) rows.push({ band: 'cc', colour: SW_COLOURS.cc, outline: true,
    text: `Medium likelihood with ${L.medium_cc.scenario_field ? `climate change (${L.medium_cc.scenario_field})` : L.medium_cc.scenario}: outline (MODELLED)` });
  return rows;
}

// The caption line while the layer is on: SEPA's map, version, bands and the
// climate scenario, all from the bundle.
export function surfaceCaption(sec, on) {
  if (!sec || !on) return null;
  const L = sec.layers || {}, cc = L.medium_cc?.scenario_field;
  const bands = ['high', 'medium', 'low'].filter(k => L[k]).join(', ');
  return `${sec.caption} Shaded: ${bands} likelihood${cc ? `; outline: medium likelihood with climate change (${cc})` : ''}.`;
}
