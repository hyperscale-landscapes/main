// Shareable view state in the page URL:
//   ?site=<id>&style=guthrie|field|anthropogenic&az=<deg>&el=<deg>&ctx=landscape|energy|landscape,energy|geology&labels=1&dc=0&water=supply
// (water: the water layers shown, off by default: supply = Scottish Water supply catchments, runoff = SEPA surface-water extents)
// (naei: the NAEI drape shown, off by default: naei=<pollutant>[~site][~<opacity %>])
// (spri: the SPRI pins shown, off by default: spri=1, or spri=<year>~<medium>~<pollutant>[~nolabels] for another selection)
// (ctx: the context view; labels=1: labels shown, off by default; dc=0: the proposed data centre hidden; it is shown by default where the planning record has it)
// (style=mossmorran, from links made before that look was retired, opens as guthrie)
// az and el are the CAMERA's angles as seen from the model's centre: az is
// the compass bearing the camera stands at (clockwise from north, so 135 is
// looking from the south-east), el its height above the horizon, held to
// 0–90° (level with the base edge to straight down). (The sun's angles are not in the URL.)
// Pure functions, plus a throttled writer; no other imports, so Node can
// test this file directly.

export const STYLES = ['guthrie', 'field', 'anthropogenic', 'pointcloud'];
export const CONTEXT_VIEWS = ['landscape', 'energy', 'landscape,energy', 'geology'];
const RETIRED = { mossmorran: 'guthrie' };
// Water layers that can be named in ?water= (comma-separated, written in this order).
export const WATER_LAYERS = ['supply', 'runoff'];
export const EL_MIN = 0, EL_MAX = 90;
const SITE_ID = /^[a-z0-9][a-z0-9-]{0,63}$/;

const num = v => (v === null || v.trim() === '' ? NaN : Number(v));
const round1 = v => Math.round(v * 10) / 10;

// Read the view from a query string. Anything missing or invalid is left out.
export function parseView(search) {
  const p = new URLSearchParams(search), out = {};
  const site = p.get('site');
  if (site && SITE_ID.test(site)) out.site = site;
  const style = RETIRED[p.get('style')] || p.get('style');
  if (STYLES.includes(style)) out.style = style;
  const az = num(p.get('az'));
  if (Number.isFinite(az)) out.az = round1(((az % 360) + 360) % 360);
  const el = num(p.get('el'));
  if (Number.isFinite(el)) out.el = round1(Math.min(EL_MAX, Math.max(EL_MIN, el)));
  // Terrain and Electricity Grid may be on together (written landscape,energy in either order)
  const ctx = (p.get('ctx') || '').split(',').sort((a, b) => CONTEXT_VIEWS.indexOf(a) - CONTEXT_VIEWS.indexOf(b)).join(',');
  if (CONTEXT_VIEWS.includes(ctx)) out.ctx = ctx;
  if (p.get('labels') === '1') out.labels = true;
  else if (p.get('labels') === '0') out.labels = false;
  if (p.get('dc') === '1') out.dc = true;
  else if (p.get('dc') === '0') out.dc = false;
  if (p.has('water')) out.water = WATER_LAYERS.filter(w => p.get('water').split(',').includes(w)).join(',');
  if (p.has('spri')) { const v = parseSpri(p.get('spri')); if (v) out.spri = v; }
  if (p.has('naei')) { const v = parseNaei(p.get('naei')); if (v) out.naei = v; }
  return out;
}

// The query string for a view, keeping any other parameters already there.
// A key set to null or undefined is removed.
export function viewSearch(search, view) {
  const p = new URLSearchParams(search);
  for (const k of ['site', 'style', 'az', 'el', 'ctx', 'labels', 'dc', 'water', 'spri', 'naei']) {
    if (!(k in view)) continue;
    const v = view[k];
    if (k === 'labels') { if (v === true) p.set(k, '1'); else p.delete(k); continue; }
    if (k === 'water') { const w = WATER_LAYERS.filter(x => String(v || '').split(',').includes(x)).join(','); if (w) p.set(k, w); else p.delete(k); continue; }
    if (k === 'naei') { const w = naeiParam(v); if (w) p.set(k, w); else p.delete(k); continue; }
    if (k === 'spri') { const w = spriParam(v); if (w) p.set(k, w); else p.delete(k); continue; }
    if (k === 'dc') { if (v === false) p.set(k, '0'); else p.delete(k); continue; }   // on by default: only dc=0 is written
    if (v === null || v === undefined || (typeof v === 'number' && !Number.isFinite(v))) { p.delete(k); continue; }
    if (k === 'az') p.set(k, String(Math.round(((v % 360) + 360) % 360)));
    else if (k === 'el') p.set(k, String(Math.round(Math.min(EL_MAX, Math.max(EL_MIN, v)))));
    else p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : '';
}

// Write the view to the address bar at most every `ms` milliseconds (the
// last call always lands). `get` returns the current view object.
export function urlWriter(get, ms = 300) {
  let timer = null, last = 0;
  const write = () => {
    timer = null; last = Date.now();
    try {
      const s = viewSearch(location.search, get());
      if (s !== location.search) history.replaceState(history.state, '', `${location.pathname}${s}${location.hash}`);
    } catch { /* some file:// pages refuse; the view still works */ }
  };
  return () => {
    if (timer) return;
    timer = setTimeout(write, Math.max(0, ms - (Date.now() - last)));
  };
}

// The SPRI pins in the URL. { on, year, medium, pollutant, labels } <-> '1' or
// 'year~medium~pollutant[~nolabels]' (medium and pollutant 'all' for all);
// null when the pins are off. The year is omitted (empty) for the default.
export function spriParam(v) {
  if (!v || !v.on) return null;
  const parts = [v.year ?? '', v.medium ?? 'all', v.pollutant ?? 'all'];
  if (v.labels === false) parts.push('nolabels');
  const s = parts.join('~');
  return s === '~all~all' ? '1' : s;
}
export function parseSpri(s) {
  if (s == null || s === '0' || s === '') return null;
  if (s === '1') return { on: true };
  const [y, medium = 'all', pollutant = 'all', flag] = String(s).split('~');
  const year = /^\d{4}$/.test(y) ? +y : undefined;
  const out = { on: true, medium: medium.slice(0, 40), pollutant: pollutant.slice(0, 120) };
  if (year) out.year = year;
  if (flag === 'nolabels') out.labels = false;
  return out;
}

// The NAEI drape in the URL. { on, pollutant, mode, opacity } <-> 'nox',
// 'nox~site', 'nox~~60' (opacity in %); null when off. Defaults are left out.
const NAEI_CODE = /^[a-z0-9_]{1,12}$/;
export function naeiParam(v, defaults = { mode: 'sites', opacity: 0.7 }) {
  if (!v || !v.on || !NAEI_CODE.test(v.pollutant || '')) return null;
  const mode = v.mode === 'site' ? 'site' : '', op = v.opacity != null && Math.abs(v.opacity - defaults.opacity) > 0.004 ? String(Math.round(v.opacity * 100)) : '';
  return [v.pollutant, mode, op].join('~').replace(/~+$/, '');
}
export function parseNaei(s) {
  const [pollutant, mode, op] = String(s || '').split('~');
  if (!NAEI_CODE.test(pollutant || '')) return null;
  const out = { on: true, pollutant };
  if (mode === 'site') out.mode = 'site';
  const n = Number(op);
  if (op && Number.isFinite(n) && n >= 10 && n <= 100) out.opacity = n / 100;
  return out;
}
