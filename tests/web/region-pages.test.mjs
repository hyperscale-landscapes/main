// Each region has its own page: web/scotland/index.html and
// web/new-york/index.html (New York), the second generated from the first by
// tools/make_region_pages.py. The pages keep the same controls, and each
// lists only its own region's sites.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { pageSites, publicSites } from '../../web/js/data/sites.js';

const root = new URL('../../', import.meta.url);
const read = p => fs.readFileSync(new URL(p, root), 'utf8');
const ids = html => [...html.matchAll(/\sid="([^"]+)"/g)].map(m => m[1]).filter(id => id !== 'region-pages').sort();

test('the New York page is up to date with web/scotland/index.html', () => {
  execFileSync('python3', [fileURLToPath(new URL('tools/make_region_pages.py', root)), '--check']);
});

test('both pages have the same controls and declare their region', () => {
  const sc = read('web/scotland/index.html'), ny = read('web/new-york/index.html');
  assert.deepEqual(ids(ny), ids(sc));
  assert.match(sc, /<html lang="en-GB" data-region="GB-SCT">/);
  assert.match(ny, /<html lang="en-US" data-region="US-NY">/);
  assert.match(ny, /<base href="\.\.\/">/);
});

test('a page lists only its own region; the release gate still applies', () => {
  const sites = JSON.parse(read('data/sites/index.json')).sites;
  const sc = pageSites(publicSites(sites, '?dev=1'), 'GB-SCT'), ny = pageSites(publicSites(sites, '?dev=1'), 'US-NY');
  assert.ok(sc.length > 0 && ny.length > 0);
  assert.ok(sc.every(s => (s.region || 'GB-SCT') === 'GB-SCT'));
  assert.ok(ny.every(s => s.region === 'US-NY'));
  assert.equal(sc.length + ny.length, sites.length);
  // without ?dev=1, dev_only New York sites stay hidden on their own page too
  assert.deepEqual(pageSites(publicSites(sites, ''), 'US-NY').filter(s => s.dev_only), []);
  assert.equal(pageSites(sites, null).length, sites.length);
});
