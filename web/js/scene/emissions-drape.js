// NAEI gridded emissions painted into the land drape (pollution brief, Stage
// 3): each 1 km cell as a flat square on the BNG grid, coloured by class, with
// faint cell edges. Not smoothed or interpolated: the cell is the unit of the
// data. Over the terrain, imagery and land cover, under the OSM linework.
// MODELLED data; screen only: the print never reads it.
import { DRAPE_DEFAULT_OPACITY, GRID_LINE, breaksFor, cellQuads, classColours, classOf, decodeValues } from './emissions-drape-math.js';

// sec: the bundle's pollution.naei; shared: data/naei_breaks.json (or null).
export function createEmissionsDrape(sec, { mmPerM, shared = null } = {}) {
  const codes = Object.keys(sec?.pollutants || {}).filter(c => sec.pollutants[c]?.grid?.nodes_app);
  if (!codes.length) return null;
  let code = codes.includes(sec.default) ? sec.default : codes[0], mode = 'sites', opacity = DRAPE_DEFAULT_OPACITY;
  let cache = null;
  const state = () => {
    if (cache?.code === code && cache.mode === mode) return cache;
    const p = sec.pollutants[code], breaks = breaksFor(p, { mode, shared });
    cache = { code, mode, p, breaks, colours: classColours(breaks.length + 1), values: decodeValues(p.grid), quads: cellQuads(p.grid, mmPerM) };
    return cache;
  };
  // ctx: the drape canvas covering the Wmm x Hmm plate.
  function paint(ctx, { Wmm, Hmm }) {
    const s = state(), W = ctx.canvas.width, H = ctx.canvas.height, px = W / 1024;
    const X = x => x / Wmm * W, Y = y => (1 - y / Hmm) * H;
    const path = q => { ctx.beginPath(); ctx.moveTo(X(q[0]), Y(q[1])); for (let i = 2; i < 8; i += 2) ctx.lineTo(X(q[i]), Y(q[i + 1])); ctx.closePath(); };
    ctx.save();
    ctx.globalAlpha = opacity;
    s.quads.forEach((q, i) => {
      const c = classOf(s.values[i], s.breaks);
      if (c < 0) return;
      path(q); ctx.fillStyle = s.colours[c]; ctx.fill();
    });
    ctx.globalAlpha = 1; ctx.strokeStyle = GRID_LINE; ctx.lineWidth = 1.2 * px;
    for (const q of s.quads) { path(q); ctx.stroke(); }
    ctx.restore();
  }
  return {
    paint, codes,
    get code() { return code; }, get mode() { return mode; }, get opacity() { return opacity; },
    get current() { const s = state(); return { code: s.code, mode: s.mode, pollutant: s.p, breaks: s.breaks, colours: s.colours }; },
    setPollutant(c) { if (codes.includes(c)) code = c; },
    setMode(m) { mode = m === 'site' ? 'site' : 'sites'; },
    setOpacity(v) { opacity = Math.min(1, Math.max(0.1, +v)); },
  };
}
