// Pure helpers for the water supply catchments (water brief, Stage 2), kept
// free of three.js and the DOM so they can be tested in Node.
//
// Catchments come from the bundle's water.supply_catchments section
// (pipeline providers/water_supply.py): `clip` rings are flat
// [x0, y0, x1, y1, …] arrays in app-frame metres (east and north of the
// model's SW corner), outer ring first, without the closing vertex.

const COMPASS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];
export const compass = bearing => COMPASS[Math.round((((bearing % 360) + 360) % 360) / 22.5) % 16];

// Where a ray from the slab centre on `bearing` (degrees clockwise from
// north) leaves a W x H slab: the anchor for a "continues" arrow. Matches
// water_supply.edge_point in the pipeline.
export function edgePoint(W, H, bearing) {
  const r = bearing * Math.PI / 180, dx = Math.sin(r), dy = Math.cos(r);
  const t = Math.min(dx ? (W / 2) / Math.abs(dx) : Infinity, dy ? (H / 2) / Math.abs(dy) : Infinity);
  return [W / 2 + dx * t, H / 2 + dy * t];
}

// Where a ray from (x0, y0) inside a W x H slab on `bearing` leaves it.
export function edgePointFrom(x0, y0, W, H, bearing) {
  const r = bearing * Math.PI / 180, dx = Math.sin(r), dy = Math.cos(r);
  const t = Math.min(dx > 1e-9 ? (W - x0) / dx : dx < -1e-9 ? -x0 / dx : Infinity,
    dy > 1e-9 ? (H - y0) / dy : dy < -1e-9 ? -y0 / dy : Infinity);
  return [x0 + dx * t, y0 + dy * t];
}
export const bearingOf = (dx, dy) => ((Math.atan2(dx, dy) * 180 / Math.PI) % 360 + 360) % 360;

// Which way a catchment goes on beyond the slab, seen from where it is on the
// model: the bearing from its anchor (mm) to the whole catchment's centroid,
// and where that ray meets the slab edge (SCHEMATIC). The centroid is given
// in the bundle relative to the slab centre. Falls back to the slab-centre
// bearing when the centroid is (nearly) at the anchor.
export function continuation(c, Wmm, Hmm, mmPerM, anchor) {
  const r = c.centroid.bearing_deg * Math.PI / 180, d = c.centroid.km * 1000 * mmPerM;
  const fx = Wmm / 2 + Math.sin(r) * d, fy = Hmm / 2 + Math.cos(r) * d;
  const far = Math.hypot(fx - anchor[0], fy - anchor[1]) > 1;
  const bearing = far ? bearingOf(fx - anchor[0], fy - anchor[1]) : c.centroid.bearing_deg;
  return { bearing, edge: far ? edgePointFrom(anchor[0], anchor[1], Wmm, Hmm, bearing) : edgePoint(Wmm, Hmm, bearing) };
}

// The catchment's clipped rings in print mm (flat arrays, y north).
export const ringsMm = (c, mmPerM) => c.clip.map(rings => rings.map(r => r.map(v => v * mmPerM)));

// Split a closed ring (flat, mm) into runs that lie on the slab edge and runs
// that do not, so edge runs can be drawn dashed. Returns [{ edge, p: flat }].
export function splitEdgeRuns(ring, Wmm, Hmm, eps = 0.05) {
  const n = ring.length / 2;
  const on = (i, j) => {
    const x0 = ring[2 * i], y0 = ring[2 * i + 1], x1 = ring[2 * j], y1 = ring[2 * j + 1];
    return (Math.abs(x0) < eps && Math.abs(x1) < eps) || (Math.abs(x0 - Wmm) < eps && Math.abs(x1 - Wmm) < eps)
      || (Math.abs(y0) < eps && Math.abs(y1) < eps) || (Math.abs(y0 - Hmm) < eps && Math.abs(y1 - Hmm) < eps);
  };
  const runs = [];
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n, edge = on(i, j), last = runs.at(-1);
    if (last && last.edge === edge) last.p.push(ring[2 * j], ring[2 * j + 1]);
    else runs.push({ edge, p: [ring[2 * i], ring[2 * i + 1], ring[2 * j], ring[2 * j + 1]] });
  }
  return runs;
}

function inRing(x, y, r) {
  let inside = false;
  for (let i = 0, j = r.length - 2; i < r.length; j = i, i += 2) {
    const xi = r[i], yi = r[i + 1], xj = r[j], yj = r[j + 1];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
export const inPolygon = (x, y, rings) => inRing(x, y, rings[0]) && !rings.slice(1).some(h => inRing(x, y, h));

const ringArea = r => { let a = 0; for (let i = 0, j = r.length - 2; i < r.length; j = i, i += 2) a += r[j] * r[i + 1] - r[i] * r[j + 1]; return Math.abs(a) / 2; };

// A point inside the largest part of a catchment (flat mm rings per part):
// its vertex centroid if that is inside, else the inside grid point nearest
// to it. Where the label's thread lands.
export function anchorPoint(parts) {
  const rings = parts.reduce((best, p) => (ringArea(p[0]) > ringArea(best[0]) ? p : best), parts[0]);
  const o = rings[0];
  let cx = 0, cy = 0, x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let i = 0; i < o.length; i += 2) {
    cx += o[i]; cy += o[i + 1];
    x0 = Math.min(x0, o[i]); x1 = Math.max(x1, o[i]); y0 = Math.min(y0, o[i + 1]); y1 = Math.max(y1, o[i + 1]);
  }
  cx /= o.length / 2; cy /= o.length / 2;
  if (inPolygon(cx, cy, rings)) return [cx, cy];
  let best = null, bd = Infinity;
  for (let a = 0.5; a < 24; a++) for (let b = 0.5; b < 24; b++) {
    const x = x0 + (x1 - x0) * a / 24, y = y0 + (y1 - y0) * b / 24, d = (x - cx) ** 2 + (y - cy) ** 2;
    if (d < bd && inPolygon(x, y, rings)) { bd = d; best = [x, y]; }
  }
  return best || [o[0], o[1]];
}

// The two lines of a catchment's floating label.
// bearing: the continuation's bearing (continuation()); reach: the farthest
// point of the catchment from the model centre (DATA, from the bundle).
export function labelLines(c, bearing = c.centroid.bearing_deg) {
  const pct = Math.max(1, Math.round(c.share_of_bbox * 100));
  const more = c.extends_beyond ? ` · continues ${compass(bearing)}, to ~${c.reach.km.toFixed(c.reach.km < 10 ? 1 : 0)} km from the model centre` : '';
  return { title: `Supply catchment ${c.plant}`, note: `Scottish Water · ${pct}% of this model${more}` };
}

// The caption line while the catchments layer is on (null when it is off or
// there is no section). Built from the data, never hard-coded per site.
export function supplyCaption(sec, on) {
  if (!sec || !on) return null;
  if (!sec.in_any) return sec.note || 'Not within a Scottish Water public supply catchment.';
  const codes = sec.catchments.map(c => c.plant).join(', ');
  const pct = Math.max(1, Math.round(sec.share_of_bbox * 100));
  const arrows = sec.catchments.some(c => c.extends_beyond)
    ? '; arrows at the edge show the direction in which a catchment continues off the model (SCHEMATIC)' : '';
  return `Water supply catchment${sec.catchments.length > 1 ? 's' : ''} (Scottish Water, DATA): ${codes}, covering ${pct}% of this model${arrows}.`;
}
