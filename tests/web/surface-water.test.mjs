// SEPA surface-water drape (water brief, Stage 3): grid decoding, colours,
// the climate-change outline, and the legend and caption text.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import zlib from 'node:zlib';
import { SW_COLOURS, bandShares, decodeGrid, gridPixels, legendRows, surfaceCaption } from '../../web/js/scene/surface-water-math.js';

const rgb = (px, i) => [...px.slice(i * 4, i * 4 + 4)];
const hex = c => [1, 3, 5].map(k => parseInt(c.slice(k, k + 2), 16));

test('run-length grids decode, and a wrong length is refused', () => {
  assert.deepEqual([...decodeGrid({ w: 3, h: 2, data: [0, 2, 3, 1, 7, 3] })], [0, 0, 3, 7, 7, 7]);
  assert.throws(() => decodeGrid({ w: 3, h: 2, data: [0, 5] }), /expected 6/);
});

test('bands nest lightest to darkest; the climate-change extent is an outline only', () => {
  // 5 x 3: a 3 x 3 block of CC cells (bit 2) in the middle-left; low/medium/high along the top row.
  const w = 5, h = 3, cells = new Uint8Array([
    1 | 4, 2 | 4, 3 | 4, 0, 0,
    4, 4, 4, 0, 0,
    4, 4, 4, 0, 0]);
  const px = gridPixels(cells, w, h);
  assert.deepEqual(rgb(px, 3), [0, 0, 0, 0]);                       // outside every extent: transparent
  assert.deepEqual(rgb(px, 6), [0, 0, 0, 0]);                       // CC interior with no band: not filled
  assert.deepEqual(rgb(px, 7), [...hex(SW_COLOURS.cc), 255]);       // CC cell next to a non-CC cell: outline
  assert.deepEqual(rgb(px, 0), [...hex(SW_COLOURS.low), 255]);      // at the model edge: no outline, the band shows
  assert.deepEqual(rgb(px, 1), [...hex(SW_COLOURS.medium), 255]);
  assert.deepEqual(rgb(px, 2), [...hex(SW_COLOURS.cc), 255]);       // the outline sits over the band
  const bandsOnly = gridPixels(cells, w, h, { cc: false });
  assert.deepEqual(rgb(bandsOnly, 2), [...hex(SW_COLOURS.high), 255]);
});

test('band shares from the web decoder match the pipeline for every baked site', () => {
  const dir = new URL('../../data/sites/', import.meta.url);
  let checked = 0;
  for (const f of fs.readdirSync(dir).filter(n => n.endsWith('.bundle.json.gz'))) {
    const b = JSON.parse(zlib.gunzipSync(fs.readFileSync(new URL(f, dir))));
    const sw = b.water?.surface_water;
    if (!sw) continue;
    const s = bandShares(decodeGrid(sw.grid));
    for (const k of ['low', 'medium', 'high', 'medium_cc']) {
      // the pipeline's per-layer share counts each SEPA layer on its own, so a band
      // here (low = low or higher) can only be at least as large
      if (k === 'low' || k === 'medium') assert.ok(s[k] >= sw.share_of_bbox[k] - 1e-3, `${f} ${k}`);
      else assert.ok(Math.abs(s[k] - sw.share_of_bbox[k]) < 1e-3, `${f} ${k}: ${s[k]} vs ${sw.share_of_bbox[k]}`);
    }
    assert.ok(Math.abs(s.low - sw.share_of_bbox.any) < 1e-3, f);
    checked++;
  }
  assert.ok(checked >= 20, `only ${checked} bundles had a water section`);
});

test('legend and caption use SEPA wording from the bundle', () => {
  const sec = { caption: 'Modelled flood hazard from surface water and small watercourses (SEPA v3.0). Not a prediction for any individual property.',
    layers: { high: { wording: 'Each year this area has a 10% chance of flooding.' }, medium: { wording: 'Each year this area has a 0.5% chance of flooding.' },
      low: { wording: 'Each year this area has a 0.1% chance of flooding.' }, medium_cc: { scenario: 'climate change', scenario_field: '2070 RCP 8.5, 50th percentile' } } };
  const rows = legendRows(sec);
  assert.deepEqual(rows.map(r => r.band), ['high', 'medium', 'low', 'cc']);
  assert.equal(rows[0].text, 'High likelihood: each year this area has a 10% chance of flooding (MODELLED)');
  assert.equal(rows[3].text, 'Medium likelihood with climate change (2070 RCP 8.5, 50th percentile): outline (MODELLED)');
  assert.ok(rows[3].outline);
  assert.equal(surfaceCaption(sec, true), `${sec.caption} Shaded: high, medium, low likelihood; outline: medium likelihood with climate change (2070 RCP 8.5, 50th percentile).`);
  assert.equal(surfaceCaption(sec, false), null);
});
