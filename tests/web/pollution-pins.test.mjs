// Pollution brief, Stage 2: SPRI pin values, heights, edge placement, labels,
// caption and URL state. Pure helpers only (no three.js).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ALL, PIN, distanceLabel, fmtKg, kgOf, mediaOptions, pinHeight, pinNote, pinPosition, pinValue,
  pollutantOptions, regulatedOnModel, series, spreadEdge, spriCaption, yearsOf, defaultYear } from '../../web/js/scene/pollution-pins-math.js';
import { parseSpri, spriParam, parseView, viewSearch } from '../../web/js/urlstate.js';

const site = (over = {}) => ({
  nic: '1', name: 'Carron Works, Falkirk', operator: 'Acme Ltd', app: [500, 400], in_bbox: true, outside_m: 0, bearing_deg: 0,
  location: { method: 'spri_coordinates', label: 'REPORTED' },
  releases: [
    [2025, 'Air', 'Methane', 'ART', 91000, 'kg', null, 'Calculated'],
    [2025, 'Air', 'Carbon dioxide', 'ART', 1.2e7, 'kg', null, 'Calculated'],
    [2025, 'Water', 'Ammonia', 'ART', 380000, 'kg', null, 'Measured'],
    [2025, 'Air', 'Tritium', 'ART', 5e6, 'MBq', null, 'Measured'],
    [2025, 'Waste transfer', 'Hazardous waste, disposal', 'ART', 15.5, 'tonnes', null, 'Measured'],
    [2025, 'Water', 'Zinc', 'BRT', null, 'kg', null, 'Calculated'],
    [2023, 'Air', 'Methane', 'ART', 70000, 'kg', null, 'Calculated'],
  ], ...over });
const sec = (sites, over = {}) => ({ sites, latest_year: 2025, buffer_m: 2000, counts: { in_bbox: sites.filter(s => s.in_bbox).length },
  regulated_no_spri: [], licence_status: 'to verify: no licence statement', missing_years: { 2024: 'no file' }, ...over });

test('kg only from above-threshold rows; tonnes to kg; MBq never', () => {
  const r = (flag, quantity, unit) => ({ flag, quantity, unit });
  assert.equal(kgOf(r('ART', 5, 'kg')), 5);
  assert.equal(kgOf(r('ART', 15.5, 'tonnes')), 15500);
  assert.equal(kgOf(r('ART', 5e6, 'MBq')), null);
  assert.equal(kgOf(r('BRT', null, 'kg')), null);
});

test('pin values: count mode counts ART pollutants; one pollutant sums kg; nothing is not zero', () => {
  const s = site();
  const all = pinValue(s, { year: 2025 });
  assert.deepEqual([all.value, all.medium, all.unit, all.returned], [3 + 1 + 1, 'Air', 'count', true]);   // Air: methane, CO2, tritium
  assert.equal(pinValue(s, { year: 2025, medium: 'Water' }).value, 1);
  const m = pinValue(s, { year: 2025, pollutant: 'Methane' });
  assert.deepEqual([m.value, m.medium, m.unit], [91000, 'Air', 'kg']);
  assert.equal(pinValue(s, { year: 2025, pollutant: 'Tritium' }).value, null);          // MBq: no height
  const z = pinValue(s, { year: 2025, pollutant: 'Zinc' });
  assert.equal(z.value, null); assert.equal(z.returned, true);
  assert.equal(pinValue(s, { year: 2021 }).returned, false);
});

test('pin heights: log10(kg + 1) over 10 decades, clamped; counts linear and capped', () => {
  assert.equal(pinHeight(null), PIN.hMin);
  assert.equal(pinHeight(0), PIN.hMin);
  assert.ok(Math.abs(pinHeight(1e5 - 1) - (PIN.hMin + (PIN.hMax - PIN.hMin) * 0.5)) < 1e-9);
  assert.equal(pinHeight(1e14), PIN.hMax);                                                   // clamped
  assert.ok(pinHeight(1e6) > pinHeight(1e5));
  assert.equal(pinHeight(PIN.countCap * 2, 'count'), PIN.hMax);
  assert.ok(Math.abs(pinHeight(PIN.countCap / 2, 'count') - (PIN.hMin + PIN.hMax) / 2) < 1e-9);
});

test('pickers list only what is above threshold in kg, by number of sites', () => {
  const S = sec([site(), site({ nic: '2', releases: [[2025, 'Air', 'Methane', 'ART', 10, 'kg', null, null]] })]);
  const o = pollutantOptions(S, 2025);
  assert.deepEqual(o[0], { pollutant: 'Methane', sites: 2 });
  assert.ok(!o.some(x => x.pollutant === 'Tritium' || x.pollutant === 'Zinc'));
  assert.ok(o.some(x => x.pollutant === 'Hazardous waste, disposal'));
  assert.deepEqual(pollutantOptions(S, 2025, 'Water').map(x => x.pollutant), ['Ammonia']);
  assert.deepEqual(mediaOptions(S, 2025), ['Air', 'Water', 'Waste transfer']);
  assert.deepEqual(yearsOf(S), [2025, 2023]);
  assert.equal(defaultYear(S), 2025);
  assert.deepEqual(series(site(), [2025, 2023], { pollutant: 'Methane', medium: ALL }), [{ year: 2023, value: 70000 }, { year: 2025, value: 91000 }]);
});

test('sites beyond the model stand on the slab edge on the bearing, spread apart', () => {
  const W = 200, H = 100, k = 0.0625;
  const inside = pinPosition(site(), W, H, k);
  assert.deepEqual([inside.x, inside.y, inside.edge], [500 * k, 400 * k, false]);
  const east = pinPosition(site({ in_bbox: false, outside_m: 1400, bearing_deg: 90 }), W, H, k);
  assert.ok(east.edge && Math.abs(east.x - (W - PIN.edgeInset)) < 1e-9 && Math.abs(east.y - H / 2) < 1e-9);
  const a = pinPosition(site({ in_bbox: false, bearing_deg: 90 }), W, H, k), b = pinPosition(site({ in_bbox: false, bearing_deg: 90.2 }), W, H, k);
  spreadEdge([a, b, inside], W, H);
  assert.ok(Math.hypot(a.x - b.x, a.y - b.y) >= PIN.edgeGap - 1e-6);
  assert.ok(a.x <= W - PIN.edgeInset + 1e-9 && b.x <= W - PIN.edgeInset + 1e-9);
  assert.deepEqual([inside.x, inside.y], [500 * k, 400 * k]);                               // inside pins untouched
  assert.equal(distanceLabel(1400, 225), '1.4 km SW →');
  assert.equal(distanceLabel(12345, 0), '12 km N →');
  assert.equal(distanceLabel(42, 270), '40 m W →');
});

test('labels and quantities read as reported', () => {
  assert.equal(fmtKg(91000), '91 t');
  assert.equal(fmtKg(758e6), '758 kt');
  assert.equal(fmtKg(2.32), '2.3 kg');
  assert.equal(fmtKg(1600), '1.6 t');
  assert.equal(pinNote(site(), { year: 2025, pollutant: 'Methane', medium: ALL }), '91 t methane · 2025');
  assert.equal(pinNote(site({ in_bbox: false, outside_m: 900, bearing_deg: 180 }), { year: 2025, pollutant: ALL, medium: ALL }), '5 pollutants above threshold · 2025 · 900 m S →');
  assert.equal(pinNote(site(), { year: 2021, pollutant: ALL, medium: ALL }), 'no SPRI return for 2021');
});

test('caption is built from the data and says the licence is to be verified', () => {
  const S = sec([site(), site({ nic: '2', in_bbox: false })], { regulated_no_spri: [{ in_bbox: true }, { in_bbox: false }] });
  const c = spriCaption(S, { year: 2025, pollutant: 'Methane', medium: 'Air' }, true);
  assert.match(c, /REPORTED/); assert.match(c, /2 sites, 1 on the model and 1 within 2 km/); assert.match(c, /Methane to air/);
  assert.match(c, /not a zero/); assert.match(c, /Licence to verify\.$/); assert.match(c, /1 permitted industrial site with no SPRI return/);
  assert.equal(spriCaption(S, {}, false), null);
  assert.match(spriCaption(sec([]), null, true), /no site reporting/);
  assert.equal(regulatedOnModel(S).length, 1);
});

test('URL state round-trips the selection', () => {
  assert.equal(spriParam(null), null);
  assert.equal(spriParam({ on: true, medium: 'all', pollutant: 'all' }), '1');
  const v = { on: true, year: 2023, medium: 'Water', pollutant: 'Ammonia', labels: false };
  assert.deepEqual(parseSpri(spriParam(v)), v);
  assert.deepEqual(parseView('?spri=1'), { spri: { on: true } });
  assert.equal(viewSearch('?site=larbert', { spri: { on: true, medium: 'Air', pollutant: 'Methane' } }), '?site=larbert&spri=%7EAir%7EMethane');
  assert.deepEqual(parseView('?spri=%7EAir%7EMethane').spri, { on: true, medium: 'Air', pollutant: 'Methane' });
  assert.equal(viewSearch('?spri=1', { spri: null }), '');
});

test('the pin legend follows the pins: a linear count, or kg on a log scale', async () => {
  const { pinLegend, pinHeight, PIN, ALL } = await import('../../web/js/scene/pollution-pins-math.js');
  const c = pinLegend({ pollutant: ALL });
  assert.deepEqual(c.ticks.map(t => t.label), ['1', '10', '20', '30', '40 or more']);
  assert.equal(c.ticks.at(-1).h, PIN.hMax);
  const k = pinLegend({ pollutant: 'Ammonia' });
  assert.equal(k.ticks[1].label, '1 t');
  assert.equal(k.ticks[1].h, pinHeight(1000, 'kg'));
  assert.equal(k.ticks.at(-1).label, '10 million t');
  assert.equal(k.ticks.at(-1).h, PIN.hMax);
  assert.match(k.title, /Ammonia/);
});
