// NLCD land cover as the ground of the land-cover drape (New York bundles).
//
// A US bundle carries `landcover`: NLCD classes on a 30 m grid in the app
// frame (pipeline/hyperscale_landscapes/providers/nlcd.py; rows south to
// north, -1 for no data). Each class is drawn in the colour of the nearest
// OpenStreetMap land-cover kind, so every look recolours it exactly as it
// recolours OSM land cover, and the legend needs no new rows. OSM polygons
// are drawn over it afterwards: where OSM maps land cover, OSM wins.
//
// Evidence class MODELLED (a classified Landsat pixel, not a survey). Screen
// only: print files never read the drape. Scottish bundles have no
// `landcover`, so their drape is unchanged.
//
// Cells are blended bilinearly per class and each pixel takes the class with
// the greatest weight: edges follow the grid smoothly instead of 30 m steps,
// and no colour appears that is not a class colour.

// NLCD class -> OSM land-cover kind (null: drawn as plain ground).
export const NLCD_KIND = {
  11: null,                          // open water: OSM water is drawn as its own layer
  12: 'natural:bare_rock',           // perennial ice/snow
  21: 'landuse:grass',               // developed, open space (lawns, parks, verges)
  22: 'landuse:residential',         // developed, low intensity
  23: 'landuse:residential',         // developed, medium intensity
  24: 'landuse:commercial',          // developed, high intensity
  31: 'natural:bare_rock',           // barren land
  41: 'natural:wood', 42: 'natural:wood', 43: 'natural:wood',   // deciduous, evergreen, mixed forest
  52: 'natural:scrub',               // shrub/scrub
  71: 'natural:grassland',           // grassland/herbaceous
  81: 'landuse:meadow',              // pasture/hay
  82: 'landuse:farmland',            // cultivated crops
  90: 'natural:wetland',             // woody wetlands
  95: 'natural:wetland',             // emergent herbaceous wetlands
};

// True when a bundle's land-cover section can be drawn.
export function hasNlcd(lc) {
  const g = lc?.grid, cells = lc?.land_cover?.cells;
  return !!(g && cells && g.rows > 0 && g.cols > 0 && cells.length === g.rows * g.cols);
}

// Per-pixel palette index for a W x H image of the grid (row 0 of the image is
// north). `colourOf(code)` gives an index (0 = ground). Returns Uint8Array.
export function classPixels(lc, W, H, colourOf) {
  const { rows, cols } = lc.grid, cells = lc.land_cover.cells;
  const idx = new Uint8Array(cells.length);
  for (let i = 0; i < cells.length; i++) idx[i] = colourOf(cells[i]);
  const out = new Uint8Array(W * H);
  const w = new Float64Array(256), seen = [];
  for (let py = 0; py < H; py++) {
    // image row (north at top) -> grid row (south first), in cell units, centred
    const v = Math.min(rows - 1, Math.max(0, (1 - (py + 0.5) / H) * rows - 0.5));
    const r0 = Math.floor(v), r1 = Math.min(rows - 1, r0 + 1), fv = v - r0;
    for (let px = 0; px < W; px++) {
      const u = Math.min(cols - 1, Math.max(0, (px + 0.5) / W * cols - 0.5));
      const c0 = Math.floor(u), c1 = Math.min(cols - 1, c0 + 1), fu = u - c0;
      const q = [[r0 * cols + c0, (1 - fu) * (1 - fv)], [r0 * cols + c1, fu * (1 - fv)],
        [r1 * cols + c0, (1 - fu) * fv], [r1 * cols + c1, fu * fv]];
      let best = 0, bw = -1;
      for (const [i, wt] of q) { const k = idx[i]; if (!w[k]) seen.push(k); w[k] += wt; }
      for (const k of seen) { if (w[k] > bw || (w[k] === bw && k < best)) { bw = w[k]; best = k; } w[k] = 0; }
      seen.length = 0;
      out[py * W + px] = best;
    }
  }
  return out;
}

// Paint the NLCD ground onto a land-cover canvas whose frame is `grid`.
// `bbox` is the bundle's (the area the cells cover); `colours` maps OSM kinds
// to hex; `base` is the ground colour. Returns true if anything was drawn.
export function paintNlcd(canvas, grid, lc, bbox, colours, base) {
  if (!hasNlcd(lc) || !bbox) return false;
  const k = canvas.width / grid.Wmm;
  const [x0, y0] = grid.mm(bbox.min_lon, bbox.min_lat), [x1, y1] = grid.mm(bbox.max_lon, bbox.max_lat);
  // pixel rectangle of the bundle area (canvas y runs south from the top)
  const L = Math.round(x0 * k), R = Math.round(x1 * k), T = Math.round(canvas.height - y1 * k), B = Math.round(canvas.height - y0 * k);
  const W = R - L, H = B - T;
  if (W <= 0 || H <= 0) return false;
  const hexes = [base], at = new Map([[base, 0]]);
  const colourOf = code => {
    const hex = colours[NLCD_KIND[code]];
    if (!hex) return 0;
    if (!at.has(hex)) { at.set(hex, hexes.length); hexes.push(hex); }
    return at.get(hex);
  };
  const pix = classPixels(lc, W, H, colourOf);
  const rgb = hexes.map(h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)));
  const g = canvas.getContext('2d');
  // clip the rectangle to the canvas
  const cx0 = Math.max(0, L), cy0 = Math.max(0, T), cx1 = Math.min(canvas.width, R), cy1 = Math.min(canvas.height, B);
  if (cx1 <= cx0 || cy1 <= cy0) return false;
  const id = g.getImageData(cx0, cy0, cx1 - cx0, cy1 - cy0), d = id.data;
  for (let y = cy0; y < cy1; y++) {
    for (let x = cx0; x < cx1; x++) {
      const c = rgb[pix[(y - T) * W + (x - L)]], o = ((y - cy0) * (cx1 - cx0) + (x - cx0)) * 4;
      d[o] = c[0]; d[o + 1] = c[1]; d[o + 2] = c[2]; d[o + 3] = 255;
    }
  }
  g.putImageData(id, cx0, cy0);
  return true;
}
