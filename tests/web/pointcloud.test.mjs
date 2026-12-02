// Node tests for the Point Cloud look's pure parts (run: node --test tests/web).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { groundLight, samplePoints, lodCount, niceStep, contourSegments, drapeLine, pointsAlong, latticeTower, placeGlyph, boxEdges, treePoints } from '../../web/js/scene/pointcloud-math.js';
import { PALETTES } from '../../web/js/scene/palettes.js';
import { STYLES } from '../../web/js/urlstate.js';

const cfg = PALETTES.pointcloud.pc;
const nx = 40, ny = 30, grid = { nx, ny, dx: 1, dy: 1, Wmm: nx - 1, Hmm: ny - 1, mmPerM: 0.1 };
const ridge = new Float32Array(nx * ny).map((_, k) => 5 + 3 * Math.max(0, 1 - Math.abs((k % nx) - 20) / 6));   // a ridge along x = 20
const zAt = (x, y) => 5 + 3 * Math.max(0, 1 - Math.abs(x - 20) / 6);

test('ridges and slopes are brighter than flat ground', () => {
  const L = groundLight(grid, ridge, cfg);
  assert.ok(L[15 * nx + 20] > L[15 * nx + 2]);
  assert.ok(L[15 * nx + 17] > L[15 * nx + 2]);
  assert.ok(Math.abs(L[15 * nx + 2] - cfg.floor) < 1e-6);
});

test('points are on the plate, on the ground, and the same for a seed', () => {
  const a = samplePoints({ grid, z: ridge, zAt, count: 500, seed: 7, cfg }), b = samplePoints({ grid, z: ridge, zAt, count: 500, seed: 7, cfg });
  assert.deepEqual(a.pos, b.pos);
  for (let k = 0; k < 500; k++) {
    const x = a.pos[3 * k], y = a.pos[3 * k + 1];
    assert.ok(x >= 0 && x <= grid.Wmm && y >= 0 && y <= grid.Hmm);
    assert.ok(Math.abs(a.pos[3 * k + 2] - zAt(x, y) - cfg.lift) < 1e-4);
    assert.ok(Number.isFinite(a.aux[2 * k]) && a.aux[2 * k + 1] > 0);
  }
});

test('the LOD stays within the budget and the floor', () => {
  assert.equal(lodCount({ Wmm: 150, Hmm: 100, pxPerMm: 100, spacingPx: 3, min: 1000, max: 5000 }), 5000);
  assert.equal(lodCount({ Wmm: 150, Hmm: 100, pxPerMm: 0.01, spacingPx: 3, min: 1000, max: 5000 }), 1000);
  assert.equal(niceStep(10, 20), 0.5);
});

test('contours lie at their levels; drape and spacing helpers', () => {
  const s = contourSegments(grid, ridge, 1);
  assert.ok(s.length > 0);
  for (let k = 2; k < s.length; k += 3) assert.ok(Math.abs(s[k] - Math.round(s[k])) < 1e-6);
  const d = drapeLine([0, 5, 30, 5], zAt, { step: 1, lift: 0.1, Wmm: grid.Wmm, Hmm: grid.Hmm });
  assert.equal(d.length / 6, 30);
  for (let k = 0; k < d.length; k += 3) assert.ok(Math.abs(d[k + 2] - zAt(d[k], d[k + 1]) - 0.1) < 1e-9);
  assert.equal(pointsAlong([0, 0, 0, 10, 0, 0], 2).length / 3, 6);
});

test('glyphs, box and trees', () => {
  const t = latticeTower();
  assert.equal(t.length % 6, 0);
  const p = placeGlyph(t, { x: 10, y: 10, z0: 2, h: 4, yaw: 0.3 });
  for (let k = 2; k < p.length; k += 3) assert.ok(p[k] >= 2 - 1e-9 && p[k] <= 6 + 0.3);
  const b = boxEdges(10, 5, 3);
  assert.equal(b.segments.length, 12 * 6); assert.equal(b.corners.length, 8 * 3);
  const trees = { count: 2, x: Float32Array.of(100, 9999), y: Float32Array.of(100, 100), h: Float32Array.of(15, 15), crownR: Float32Array.of(4, 4) };
  const T = treePoints(trees, { mmPerM: 0.1, zAt, Wmm: grid.Wmm, Hmm: grid.Hmm, cfg });
  assert.ok(T.pos.length > 0);
  for (let k = 0; k < T.pos.length; k += 3) assert.ok(T.pos[k + 2] > zAt(T.pos[k], T.pos[k + 1]));   // above the ground; the off-plate tree is left out
});

test('the look is registered for the URL', () => assert.ok(STYLES.includes('pointcloud')));

test('turbine strokes become four-line tubes of the given radius (Ursula)', async () => {
  const { tubeGlyph, turbineGlyph } = await import('../../web/js/scene/pointcloud-math.js');
  const unit = turbineGlyph(0.6), t = tubeGlyph(unit, 0.02);
  assert.equal(t.length, unit.length * 4);
  // the tower (0,0,0)-(0,0,1): four lines 0.02 from the axis, still vertical
  for (let i = 0; i < 4; i++) {
    const s = t.slice(i * 6, i * 6 + 6);
    assert.ok(Math.abs(Math.hypot(s[0], s[1]) - 0.02) < 1e-9);
    assert.ok(Math.abs(s[2]) < 1e-9 && Math.abs(s[5] - 1) < 1e-9 && Math.abs(s[0] - s[3]) < 1e-9);
  }
  assert.deepEqual(tubeGlyph(unit, 0), unit);
});
