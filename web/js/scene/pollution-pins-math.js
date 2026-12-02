// Pure helpers for the SPRI pins (pollution brief, Stage 2), kept free of
// three.js and the DOM so Node can test them.
//
// Sites come from the bundle's pollution.spri section (pipeline
// providers/spri.py). Each site has `app` [east, north] in metres from the
// model's SW corner, `in_bbox`, `outside_m` and `bearing_deg` (from the model
// centre), and `releases` rows in the order of `release_columns`:
// [year, medium, pollutant, flag, quantity, unit, accidental_kg, measurement].
// Only ART rows (above the reporting threshold) carry a quantity.
import { compass, edgePoint } from './water-supply-math.js';

// Okabe-Ito colours by medium (the same as data/layers.json, which wins when given).
export const MEDIA = ['Air', 'Water', 'Waste Water', 'Waste transfer'];
export const MEDIUM_COLOURS = { Air: '#56B4E9', Water: '#0072B2', 'Waste Water': '#009E73', 'Waste transfer': '#D55E00' };
export const NONE_COLOUR = '#9a948a';           // a site with nothing above threshold for the selection

// Pin scaling (ASSUMED). Heights in print mm above the ground.
//  - one pollutant: log10(kg + 1) over a fixed 0..10 decades (1 kg .. 10 million t),
//    the same at every site and for every pollutant, so heights compare;
//  - all pollutants: the number of pollutants reported above threshold, linear, capped.
export const PIN = { hMin: 3, hMax: 33, decades: 10, countCap: 40, head: 1.6, stem: 0.3, edgeInset: 1.2, edgeGap: 3.2 };

export const ALL = 'all';                        // "all pollutants" mode (the default)

const row = r => ({ year: r[0], medium: r[1], pollutant: r[2], flag: r[3], quantity: r[4], unit: r[5], accidental_kg: r[6], measurement: r[7] });
export const rowsOf = (site, year) => (site.releases || []).filter(r => year == null || r[0] === year).map(row);

// kg for an above-threshold row: kg as given, tonnes x 1000 (waste transfers);
// null for anything else (radioactive releases in MBq never feed a height).
export function kgOf(r) {
  if (r.flag !== 'ART' || r.quantity == null) return null;
  if (r.unit === 'kg') return r.quantity;
  if (r.unit === 'tonnes') return r.quantity * 1000;
  return null;
}
const inMedium = (r, medium) => !medium || medium === ALL || r.medium === medium;

// Years with a return at any site, newest first.
export const yearsOf = sec => [...new Set((sec?.sites || []).flatMap(s => (s.releases || []).map(r => r[0])))].sort((a, b) => b - a);
export const defaultYear = sec => sec?.latest_year && yearsOf(sec).includes(sec.latest_year) ? sec.latest_year : yearsOf(sec)[0] ?? null;

// Pollutants with an above-threshold quantity in kg (or tonnes) at any site,
// for the year and medium: [{ pollutant, sites }] by number of sites, then name.
export function pollutantOptions(sec, year, medium = ALL) {
  const n = new Map();
  for (const s of sec?.sites || []) {
    const seen = new Set();
    for (const r of rowsOf(s, year)) if (inMedium(r, medium) && kgOf(r) != null) seen.add(r.pollutant);
    for (const p of seen) n.set(p, (n.get(p) || 0) + 1);
  }
  return [...n].map(([pollutant, sites]) => ({ pollutant, sites })).sort((a, b) => b.sites - a.sites || a.pollutant.localeCompare(b.pollutant));
}

// Media with any above-threshold row in the year, in MEDIA order.
export function mediaOptions(sec, year) {
  const m = new Set();
  for (const s of sec?.sites || []) for (const r of rowsOf(s, year)) if (r.flag === 'ART') m.add(r.medium);
  return MEDIA.filter(x => m.has(x));
}

// What one pin shows for a selection { year, pollutant (or ALL), medium (or ALL) }:
//   value: kg (one pollutant) or a count (all pollutants); null when nothing
//     is above threshold for the selection;
//   medium: the medium that carries most of it (the head colour);
//   returned: whether the site made a return that year at all.
export function pinValue(site, { year, pollutant = ALL, medium = ALL }) {
  const rows = rowsOf(site, year), returned = rows.length > 0;
  const by = new Map();
  if (pollutant === ALL) {
    for (const r of rows) {
      if (r.flag !== 'ART' || !inMedium(r, medium)) continue;
      const k = by.get(r.medium) || new Set(); k.add(r.pollutant); by.set(r.medium, k);
    }
    const count = [...by.values()].reduce((t, s) => t + s.size, 0);
    if (!count) return { value: null, medium: null, returned, unit: 'count' };
    const top = [...by].sort((a, b) => b[1].size - a[1].size || MEDIA.indexOf(a[0]) - MEDIA.indexOf(b[0]))[0][0];
    return { value: count, medium: top, returned, unit: 'count' };
  }
  for (const r of rows) {
    if (r.pollutant !== pollutant || !inMedium(r, medium)) continue;
    const kg = kgOf(r); if (kg == null) continue;
    by.set(r.medium, (by.get(r.medium) || 0) + kg);
  }
  if (!by.size) return { value: null, medium: null, returned, unit: 'kg' };
  const total = [...by.values()].reduce((a, b) => a + b, 0);
  const top = [...by].sort((a, b) => b[1] - a[1])[0][0];
  return { value: total, medium: top, returned, unit: 'kg' };
}

// Pin height (mm) for a value: see PIN. null (nothing above threshold) is the minimum.
export function pinHeight(value, unit = 'kg', P = PIN) {
  if (value == null || !(value > 0)) return P.hMin;
  const f = unit === 'count' ? value / P.countCap : Math.log10(value + 1) / P.decades;
  return P.hMin + (P.hMax - P.hMin) * Math.min(1, Math.max(0, f));
}

// The value across the years for the card's sparkline: [{ year, value }]
// for the section's years, oldest first (a year with no return is null).
export function series(site, years, sel) {
  return [...years].sort((a, b) => a - b).map(year => ({ year, value: pinValue(site, { ...sel, year }).value }));
}

// Where a pin stands on the model (print mm). Inside the model: its own
// position. Beyond the model (within the buffer): on the slab edge where the
// ray from the model centre to the site leaves it, inset a little. Returns
// { x, y, edge, outside_m, bearing }.
export function pinPosition(p, Wmm, Hmm, mmPerM, P = PIN) {
  if (p.in_bbox) return { x: p.app[0] * mmPerM, y: p.app[1] * mmPerM, edge: false, outside_m: 0, bearing: null };
  const bearing = p.bearing_deg ?? 0;
  const [ex, ey] = edgePoint(Wmm, Hmm, bearing);
  const r = bearing * Math.PI / 180;
  return { x: ex - Math.sin(r) * P.edgeInset, y: ey - Math.cos(r) * P.edgeInset, edge: true, outside_m: p.outside_m ?? 0, bearing };
}

// Edge pins that would stand on top of each other are spread along the slab
// edge, at least `gap` mm apart (perimeter order kept). Mutates and returns
// the positions; inside pins are left where they are.
export function spreadEdge(positions, Wmm, Hmm, gap = PIN.edgeGap) {
  const L = 2 * (Wmm + Hmm);
  const t = ({ x, y }) => {                         // perimeter parameter, clockwise from the SW corner up the west edge
    const d = [x, Hmm - y, Wmm - x, y], m = d.indexOf(Math.min(...d));
    return m === 0 ? y : m === 1 ? Hmm + x : m === 2 ? Hmm + Wmm + (Hmm - y) : 2 * Hmm + Wmm + (Wmm - x);
  };
  const at = s => {
    s = ((s % L) + L) % L;
    if (s < Hmm) return [0, s];
    if (s < Hmm + Wmm) return [s - Hmm, Hmm];
    if (s < 2 * Hmm + Wmm) return [Wmm, Hmm - (s - Hmm - Wmm)];
    return [Wmm - (s - 2 * Hmm - Wmm), 0];
  };
  const edge = positions.filter(p => p.edge).map(p => ({ p, s: t(p) })).sort((a, b) => a.s - b.s);
  for (let i = 1; i < edge.length; i++) if (edge[i].s - edge[i - 1].s < gap) edge[i].s = edge[i - 1].s + gap;
  for (const e of edge) {
    const [x, y] = at(e.s);
    // inset towards the centre
    const inX = x <= 1e-6 ? PIN.edgeInset : x >= Wmm - 1e-6 ? -PIN.edgeInset : 0, inY = y <= 1e-6 ? PIN.edgeInset : y >= Hmm - 1e-6 ? -PIN.edgeInset : 0;
    e.p.x = Math.min(Math.max(x + inX, PIN.edgeInset), Wmm - PIN.edgeInset);
    e.p.y = Math.min(Math.max(y + inY, PIN.edgeInset), Hmm - PIN.edgeInset);
  }
  return positions;
}

// "1.4 km SW →": how far beyond the model edge a site is, and which way.
export function distanceLabel(outside_m, bearing) {
  const km = outside_m / 1000;
  const d = outside_m < 950 ? `${Math.max(10, Math.round(outside_m / 10) * 10)} m` : `${km < 10 ? km.toFixed(1) : Math.round(km)} km`;
  return `${d} ${compass(bearing)} →`;
}

// Quantities as reported: kg below a tonne, then tonnes and kilotonnes.
export function fmtKg(kg) {
  if (kg == null) return '';
  const s = v => (v >= 100 ? Math.round(v).toLocaleString('en-GB') : v >= 10 ? v.toFixed(1).replace(/\.0$/, '') : v.toPrecision(2).replace(/\.?0+$/, ''));
  if (kg >= 1e6) return `${s(kg / 1e6)} kt`;
  if (kg >= 1e3) return `${s(kg / 1e3)} t`;
  return `${s(kg)} kg`;
}

// A short name for a label: the site name up to its first comma.
export const shortName = s => String(s.name || s.operator || s.nic).split(',')[0].trim();

// The second line of a pin's label for the selection.
export function pinNote(site, sel, v = pinValue(site, sel)) {
  const where = site.in_bbox ? '' : ` · ${distanceLabel(site.outside_m, site.bearing_deg)}`;
  if (!v.returned) return `no SPRI return for ${sel.year}${where}`;
  if (v.value == null) return `${sel.pollutant === ALL ? 'nothing' : sel.pollutant} above threshold: none reported, ${sel.year}${where}`;
  if (v.unit === 'count') return `${v.value} pollutant${v.value === 1 ? '' : 's'} above threshold · ${sel.year}${where}`;
  return `${fmtKg(v.value)} ${sel.pollutant.toLowerCase()} · ${sel.year}${where}`;
}

// The legend's scaling line (ASSUMED).
export function scaleNote(sel, P = PIN) {
  return sel.pollutant === ALL
    ? `Pin height: number of pollutants reported above threshold, linear, ${P.countCap} or more at full height (ASSUMED).`
    : `Pin height: log scale, log10(kg + 1) from 1 kg to 10 million t (ASSUMED).`;
}

// The pin-height legend (Legends panel): a title, the scale in words, and
// sample pins with their heights in print mm, from the same pinHeight as the
// pins. "All pollutants": a count, linear, capped; one pollutant: kg, log.
export function pinLegend(sel, P = PIN) {
  const count = sel.pollutant === ALL;
  const ticks = count
    ? [[1, '1'], [10, '10'], [20, '20'], [30, '30'], [P.countCap, `${P.countCap} or more`]]
    : [[1, '1 kg'], [1e3, '1 t'], [1e6, '1,000 t'], [1e9, '1 million t'], [10 ** P.decades, `${10 ** (P.decades - 3) / 1e6} million t`]];
  return {
    title: count ? 'Pin height: number of pollutants reported above threshold' : `Pin height: ${sel.pollutant} released in the year`,
    scale: count ? `Linear; ${P.countCap} or more at full height (ASSUMED).` : `Log scale, log10(kg + 1): 1 kg near the base, ${10 ** (P.decades - 3) / 1e6} million t or more at full height (ASSUMED).`,
    ticks: ticks.map(([value, label]) => ({ value, label, h: pinHeight(value, count ? 'count' : 'kg', P) })),
  };
}

// Regulated industrial sites with no SPRI return, inside the model only (the
// ones in the buffer are counted, not drawn).
export const regulatedOnModel = sec => (sec?.regulated_no_spri || []).filter(p => p.in_bbox);

// The caption line while the pins are on (null when off or no section). From
// the data, with the licence status shown while it is unresolved.
export function spriCaption(sec, sel, on) {
  if (!sec || !on) return null;
  const n = sec.sites?.length || 0, inside = sec.counts?.in_bbox ?? 0, reg = regulatedOnModel(sec).length;
  const km = +(sec.buffer_m / 1000).toFixed(1);
  const licence = /to verify/i.test(sec.licence_status || '') ? ' Licence to verify.' : '';
  if (!n) return `SPRI (REPORTED): no site reporting to the Scottish Pollutant Release Inventory within ${km} km of the model${reg ? `; ${reg} permitted industrial site${reg === 1 ? '' : 's'} on the model with no SPRI return (pale pins)` : ''}.${licence}`;
  const what = sel.pollutant === ALL ? 'number of pollutants reported above threshold' : `${sel.pollutant}${sel.medium !== ALL ? ` to ${sel.medium.toLowerCase()}` : ''}`;
  return `SPRI releases, ${sel.year} (REPORTED by operators to SEPA): ${n} site${n === 1 ? '' : 's'}, ${inside} on the model and ${n - inside} within ${km} km (ASSUMED buffer), drawn at the edge on the bearing to the site; `
    + `pin height: ${what} (${sel.pollutant === ALL ? 'linear' : 'log'} scale, ASSUMED); head colour: medium. Only releases above SPRI thresholds are reported: a missing site or pollutant is not a zero.`
    + `${reg ? ` Pale pins: ${reg} permitted industrial site${reg === 1 ? '' : 's'} with no SPRI return.` : ''}${licence}`;
}
