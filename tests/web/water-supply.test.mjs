// Water supply catchments (water brief, Stage 2): slab-edge arrows, edge
// runs, anchors, label and caption text. Pure helpers only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { anchorPoint, bearingOf, compass, continuation, edgePoint, edgePointFrom, inPolygon, labelLines, splitEdgeRuns, supplyCaption } from '../../web/js/scene/water-supply-math.js';
import { parseView, viewSearch } from '../../web/js/urlstate.js';

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);

test('slab-edge arrow bearing: rays from the centre meet the right edge (as the pipeline)', () => {
  const [W, H] = [3200, 1600];
  assert.deepEqual(edgePoint(W, H, 0).map(Math.round), [1600, 1600]);
  assert.deepEqual(edgePoint(W, H, 90).map(Math.round), [3200, 800]);
  assert.deepEqual(edgePoint(W, H, 180).map(Math.round), [1600, 0]);
  assert.deepEqual(edgePoint(W, H, 315).map(Math.round), [800, 1600]);   // NW on a wide slab: the north edge
  assert.deepEqual(edgePoint(W, H, 260).map(v => Math.round(v)), [0, Math.round(800 - 1600 / Math.tan(80 * Math.PI / 180))]);
});

test('rays from an off-centre point leave through the nearest edge on that bearing', () => {
  const [x, y] = edgePointFrom(3000, 100, 3200, 1600, 135);     // SE from near the SE corner
  near(y, 0); near(x, 3100);
  const [x2, y2] = edgePointFrom(100, 100, 200, 200, 270);
  near(x2, 0); near(y2, 100);
  near(bearingOf(0, 1), 0); near(bearingOf(1, 0), 90); near(bearingOf(-1, -1), 225);
  assert.equal(compass(0), 'N'); assert.equal(compass(292.5), 'WNW'); assert.equal(compass(359), 'N'); assert.equal(compass(-90), 'W');
});

test('a catchment continues from its own anchor toward its centroid', () => {
  // Slab 100 x 50 mm, 0.05 mm per m; centroid 4 km SE of the slab centre.
  const c = { centroid: { bearing_deg: 135, km: 4 } };
  const k = continuation(c, 100, 50, 0.05, [90, 5]);
  // centroid in mm: (50 + 200 sin135, 25 + 200 cos135) = (191.4, -116.4)
  near(k.bearing, bearingOf(191.42 - 90, -116.42 - 5), 0.05);
  assert.ok(k.edge[1] === 0 || Math.abs(k.edge[0] - 100) < 1e-9, 'meets the S or E edge');
  // a centroid at the anchor falls back to the slab-centre bearing
  const k2 = continuation({ centroid: { bearing_deg: 90, km: 0 } }, 100, 50, 0.05, [50, 25]);
  near(k2.bearing, 90);
});

test('ring runs on the slab edge are told apart from interior runs', () => {
  // A catchment occupying the slab's west strip: the left side and the top and bottom pieces lie on the edge.
  const ring = [0, 0, 30, 0, 25, 50, 0, 50];
  const runs = splitEdgeRuns(ring, 100, 50);
  assert.deepEqual(runs.map(r => r.edge), [true, false, true]);
  assert.deepEqual(runs[2].p, [25, 50, 0, 50, 0, 0]);       // top then down the west edge, joined into one run
  assert.equal(runs.reduce((n, r) => n + r.p.length / 2 - 1, 0), 4);   // every side once
});

test('anchor points land inside concave catchments', () => {
  const C = [[[0, 0, 10, 0, 10, 10, 8, 10, 8, 2, 2, 2, 2, 10, 0, 10]]];   // a U: its vertex centroid is outside
  const [x, y] = anchorPoint(C);
  assert.ok(inPolygon(x, y, C[0]));
  const sq = [[[0, 0, 4, 0, 4, 4, 0, 4]]], big = [[[10, 10, 30, 10, 30, 30, 10, 30]]];
  assert.deepEqual(anchorPoint([...sq, ...big]), [20, 20]);    // the largest part
});

test('label and caption text come from the data', () => {
  const c = { plant: 'WSC000035', share_of_bbox: 0.2579, extends_beyond: true, reach: { km: 6.37 }, centroid: { bearing_deg: 280, km: 3 } };
  assert.deepEqual(labelLines(c, 292), { title: 'Supply catchment WSC000035', note: 'Scottish Water · 26% of this model · continues WNW, to ~6.4 km from the model centre' });
  assert.equal(labelLines({ ...c, extends_beyond: false, share_of_bbox: 0.001 }).note, 'Scottish Water · 1% of this model');
  assert.equal(supplyCaption({ in_any: false, catchments: [], note: 'Not within a Scottish Water public supply catchment.' }, true),
    'Not within a Scottish Water public supply catchment.');
  assert.equal(supplyCaption({ in_any: true, catchments: [c] }, false), null);
  assert.equal(supplyCaption(null, true), null);
  const two = supplyCaption({ in_any: true, share_of_bbox: 0.012, catchments: [c, { ...c, plant: 'WSC000249', extends_beyond: false }] }, true);
  assert.match(two, /^Water supply catchments \(Scottish Water, DATA\): WSC000035, WSC000249, covering 1% of this model; arrows .*\(SCHEMATIC\)\.$/);
  assert.doesNotMatch(supplyCaption({ in_any: true, share_of_bbox: 0.3, catchments: [{ ...c, extends_beyond: false }] }, true), /arrows/);
});

test('the water layers round-trip through the URL; off stays out of it', () => {
  assert.deepEqual(parseView('?water=supply,bogus'), { water: 'supply' });
  assert.equal(viewSearch('?site=duns', { water: 'supply' }), '?site=duns&water=supply');
  assert.equal(viewSearch('?site=duns&water=supply', { water: '' }), '?site=duns');
});
