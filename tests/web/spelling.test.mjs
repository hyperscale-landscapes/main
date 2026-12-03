// American spelling on the New York page (<html lang="en-US">): the word list
// in data/i18n/en-US-spelling.json, applied to the page's fixed HTML by
// tools/make_region_pages.py and to text the scripts add by web/js/spelling.js.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { toUS } from '../../web/js/spelling.js';

const root = new URL('../../', import.meta.url);
const read = p => fs.readFileSync(new URL(p, root), 'utf8');
const LIST = JSON.parse(read('data/i18n/en-US-spelling.json'));

test('British spellings become American, keeping case', () => {
  assert.equal(toUS('Data Centre colours, modelled in metres', LIST), 'Data Center colors, modeled in meters');
  assert.equal(toUS('DATA CENTRES', LIST), 'DATA CENTERS');
  assert.equal(toUS('Digital artefacts; grey', LIST), 'Digital artifacts; gray');
});

test('words inside other words and protected names are left alone', () => {
  assert.equal(toUS('hl/datacentre', LIST), 'hl/datacentre');
  assert.equal(toUS('Contains public sector information licensed under the Open Government Licence v3.0', LIST),
    'Contains public sector information licensed under the Open Government Licence v3.0');
  assert.equal(toUS('UK Centre for Ecology & Hydrology; the centre of view', LIST), 'UK Centre for Ecology & Hydrology; the center of view');
});

test("the New York page's text has no British spellings from the list", () => {
  const html = read('web/new-york/index.html')
    .replace(/<(script|style)\b[\s\S]*?<\/\1>/g, '')
    .replace(/<[^>]+>/g, ' ');
  const re = new RegExp(`\\b(${Object.keys(LIST.words).join('|')})\\b`, 'i');
  const protectedGone = LIST.protect.reduce((s, p) => s.replaceAll(p, ''), html);
  assert.equal(protectedGone.match(re)?.[0] ?? null, null);
});
