// The NLCD ground of the land-cover drape (New York bundles): every NLCD class
// maps to a kind the drape palette has, cells land the right way up, and edges
// blend without inventing colours.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import zlib from 'node:zlib';
import { NLCD_KIND, hasNlcd, classPixels } from '../../web/js/scene/nlcd-drape.js';
import { LANDCOVER_CLASSES } from '../../web/js/scene/palettes.js';

const lc = (rows, cols, cells) => ({ grid: { rows, cols }, land_cover: { cells } });

test('every NLCD kind is a land-cover class the looks recolour', () => {
  for (const [code, kind] of Object.entries(NLCD_KIND)) if (kind) assert.ok(LANDCOVER_CLASSES.includes(kind), `${code} -> ${kind}`);
});

test('hasNlcd needs a whole grid', () => {
  assert.equal(hasNlcd(null), false);
  assert.equal(hasNlcd(lc(2, 2, [1, 2, 3])), false);
  assert.equal(hasNlcd(lc(2, 2, [1, 2, 3, 4])), true);
});

test('rows run south to north; the image is north up', () => {
  // south row forest (41), north row crops (82)
  const px = classPixels(lc(2, 1, [41, 82]), 4, 8, c => ({ 41: 1, 82: 2 }[c] || 0));
  assert.equal(px[0], 2);                 // top-left: north
  assert.equal(px[7 * 4], 1);             // bottom-left: south
});

test('only class indices appear, and no data is ground', () => {
  const px = classPixels(lc(2, 2, [41, -1, 82, 11]), 50, 50, c => ({ 41: 1, 82: 2 }[c] || 0));
  assert.deepEqual([...new Set(px)].sort(), [0, 1, 2]);
});

test('baked New York bundles carry a drawable NLCD grid', () => {
  const dir = new URL('../../data/sites/', import.meta.url);
  const us = fs.readdirSync(dir).filter(f => f.endsWith('.bundle.json.gz'))
    .map(f => JSON.parse(zlib.gunzipSync(fs.readFileSync(new URL(f, dir)))))
    .filter(b => b.region === 'US-NY');
  assert.ok(us.length > 0);
  for (const b of us) {
    assert.ok(hasNlcd(b.landcover), b.site?.id);
    for (const c of new Set(b.landcover.land_cover.cells)) assert.ok(c === -1 || c in NLCD_KIND, `unknown class ${c}`);
  }
});
