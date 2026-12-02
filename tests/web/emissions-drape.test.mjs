// Pollution brief, Stage 3: the NAEI drape's decoding, cell placement, class
// breaks, legend, caption and URL state. Pure helpers only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import zlib from 'node:zlib';
import { RAMP, breaksFor, cellQuads, classColours, classOf, decodeValues, emissionsCaption, legendRows, quantileBreaks } from '../../web/js/scene/emissions-drape-math.js';
import { naeiParam, parseNaei, parseView, viewSearch } from '../../web/js/urlstate.js';

const grid = { w: 2, h: 1, scale: 0.5, offset: 1, nodata: 65535, data: [4, 65535], model_share: [1, 0.2],
  // two cells, corners turned a little (as BNG against the model): x east, y north, rows from the north
  nodes_app: [0, 1000, 1000, 1020, 2000, 1040, 20, 0, 1020, 20, 2020, 40] };

test('values decode from the quantised integers; nodata is NaN', () => {
  const v = decodeValues(grid);
  assert.equal(v[0], 3); assert.ok(Number.isNaN(v[1]));
});

test('each cell is drawn from its own BNG corners, in print mm', () => {
  const q = cellQuads(grid, 0.05);
  assert.equal(q.length, 2);
  assert.deepEqual(q[0], [0, 50, 50, 51, 51, 1, 1, 0]);            // NW, NE, SE, SW of cell (0, 0)
  assert.deepEqual(q[1].slice(0, 2), [50, 51]);                      // cell (1, 0) starts where (0, 0) ends
});

test('a known cell lands on the right drape pixels', () => {
  // Larbert's NOx grid: the cell holding the model's centre paints the drape pixel at the plate centre
  const b = JSON.parse(zlib.gunzipSync(fs.readFileSync(new URL('../../data/sites/larbert.bundle.json.gz', import.meta.url))));
  const g = b.pollution.naei.pollutants.nox.grid, bb = b.bbox;
  const mPerDegLat = 111320, mlon = mPerDegLat * Math.cos((bb.min_lat + bb.max_lat) / 2 * Math.PI / 180);
  const Wm = (bb.max_lon - bb.min_lon) * mlon, Hm = (bb.max_lat - bb.min_lat) * mPerDegLat;
  const inside = (x, y, q) => {           // point in a convex quad (either winding)
    let s = 0;
    for (let i = 0; i < 4; i++) { const [ax, ay, bx, by] = [q[2 * i], q[2 * i + 1], q[(2 * i + 2) % 8], q[(2 * i + 3) % 8]]; const c = Math.sign((bx - ax) * (y - ay) - (by - ay) * (x - ax)); if (c) { if (s && c !== s) return false; s = c; } }
    return true;
  };
  const quads = cellQuads(g, 1);
  const hits = quads.map((q, i) => inside(Wm / 2, Hm / 2, q) ? i : -1).filter(i => i >= 0);
  assert.equal(hits.length, 1);
  assert.equal(g.model_share[hits[0]], 1);          // a cell wholly inside the model, as the pipeline reckoned
  // cells tile: shared edges coincide and each spans about 1 km
  const q = quads[0];
  assert.ok(Math.abs(Math.hypot(q[2] - q[0], q[3] - q[1]) - 1000) < 15);
  assert.deepEqual(quads[1].slice(0, 2), q.slice(2, 4));
});

test('quantile breaks match the pipeline; classes and colours follow them', () => {
  assert.deepEqual(quantileBreaks([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]).map(x => +x.toFixed(6)), [2.8, 4.6, 6.4, 8.2]);
  assert.deepEqual(quantileBreaks([1, 1, 1, 1, 5]).map(x => +x.toFixed(6)), [1, 1.8]);
  assert.deepEqual(quantileBreaks([NaN]), []);
  const br = [1, 2, 3, 4];
  assert.deepEqual([0.5, 1, 1.5, 4, 9, NaN].map(v => classOf(v, br)), [0, 0, 1, 3, 4, -1]);
  assert.deepEqual(classColours(5), RAMP);
  assert.deepEqual(classColours(3), [RAMP[0], RAMP[2], RAMP[4]]);
  const shared = { pollutants: { nox: { year: 2024, breaks: [9, 10] } } };
  const p = { code: 'nox', year: 2024, grid };
  assert.deepEqual(breaksFor(p, { shared }), [9, 10]);
  assert.deepEqual(breaksFor(p, { mode: 'site', shared }), [3]);      // only cells inside the model, one value
  const rows = legendRows([0.24, 0.42, 1.5, 7.1], 't/km²/yr');
  assert.equal(rows.length, 5); assert.equal(rows[0].text, 'up to 0.24 t/km²/yr'); assert.equal(rows[4].text, 'over 7.1 t/km²/yr');
});

test('caption: MODELLED, the year, the class basis and the licence status', () => {
  const sec = { caveat: 'Modelled emissions estimates, not measured concentrations or exposure.', licence_status: 'to verify: x',
    pollutants: { nox: { pollutant: 'NOx', year: 2024, unit: 't/km²/yr' } } };
  const c = emissionsCaption(sec, 'nox', true);
  assert.match(c, /^NOx emissions, 2024 \(NAEI 2024 1 km grid, MODELLED\), t\/km²\/yr/);
  assert.match(c, /across all curated sites \(ASSUMED\)/); assert.match(c, /not measured concentrations/); assert.match(c, /Licence to verify\.$/);
  assert.match(emissionsCaption(sec, 'nox', true, { mode: 'site' }), /this model's cells/);
  assert.equal(emissionsCaption(sec, 'nox', false), null);
});

test('URL state round-trips the drape', () => {
  assert.equal(naeiParam({ on: true, pollutant: 'nox', mode: 'sites', opacity: 0.7 }), 'nox');
  assert.equal(naeiParam({ on: true, pollutant: 'pm2_5', mode: 'site', opacity: 0.55 }), 'pm2_5~site~55');
  assert.deepEqual(parseNaei('pm2_5~site~55'), { on: true, pollutant: 'pm2_5', mode: 'site', opacity: 0.55 });
  assert.deepEqual(parseNaei('nox~~60'), { on: true, pollutant: 'nox', opacity: 0.6 });
  assert.equal(parseNaei('<script>'), null);
  assert.deepEqual(parseView('?naei=nox').naei, { on: true, pollutant: 'nox' });
  assert.equal(viewSearch('?site=larbert&naei=nox', { naei: null }), '?site=larbert');
});
