import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { publicSites } from '../../web/js/data/sites.js';

const idx = JSON.parse(readFileSync(new URL('../../data/sites/index.json', import.meta.url)));

test('dev-only sites are hidden from the public list and shown with ?dev=1', () => {
  const pub = publicSites(idx.sites, '');
  assert.ok(pub.length > 0 && pub.every(s => !s.dev_only));
  // New York sites go public one by one as the release gate clears for each
  // (pipeline/hyperscale_landscapes/release_gate.py): Cayuga-Lansing 3 Dec, Ilion and Kenwood 4 Dec 2026.
  assert.deepEqual(pub.filter(s => s.region === 'US-NY').map(s => s.id).sort(), ['cayuga-lansing', 'ilion-remington', 'kenwood-albany']);
  assert.equal(publicSites(idx.sites, '?dev=1').length, idx.sites.length);
});

test('the Scottish site list is unchanged by the US entries', () => {
  const scot = idx.sites.filter(s => !s.region);
  assert.deepEqual(publicSites(idx.sites, '').filter(s => !s.region).map(s => s.id), scot.map(s => s.id));
});
