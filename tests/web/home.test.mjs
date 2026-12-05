// The home page (web/index.html): the redirect for old Scotland-tool links,
// social-preview tags, and the translation fallback in web/js/i18n.js.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const root = new URL('../../', import.meta.url);
const read = p => fs.readFileSync(new URL(p, root), 'utf8');
const home = read('web/index.html');

// Run the inline redirect script against a fake location; return where it went.
function redirectFor(search, hash = '') {
  const script = home.match(/<script>([\s\S]*?)<\/script>/)[1];
  let went = null;
  const location = { search, hash, replace: u => { went = u; } };
  vm.runInNewContext(script, { location, URLSearchParams });
  return went;
}

test('old tool links still reach the Scotland tool', () => {
  assert.equal(redirectFor('?site=cato&az=40', '#x'), 'scotland/?site=cato&az=40#x');
  assert.equal(redirectFor('?style=guthrie'), 'scotland/?style=guthrie');
  assert.equal(redirectFor('?dev=1'), 'scotland/?dev=1');
});

test('tracking parameters do not send visitors away from the home page', () => {
  for (const q of ['', '?fbclid=abc', '?utm_source=newsletter&utm_medium=email', '?gclid=1', '?ref=x'])
    assert.equal(redirectFor(q), null, q);
});

test('the redirect knows every view parameter the tool writes', () => {
  const urlstate = read('web/js/urlstate.js');
  const written = JSON.parse(urlstate.match(/for \(const k of (\[[^\]]+\])\)/)[1].replace(/'/g, '"'));
  const listed = JSON.parse(home.match(/var tool = (\[[^\]]+\])/)[1].replace(/'/g, '"'));
  for (const k of written) assert.ok(listed.includes(k), `missing ${k}`);
});

test('the home page has a social preview with an image that exists', () => {
  for (const tag of ['og:title', 'og:description', 'og:url', 'og:image'])
    assert.match(home, new RegExp(`<meta property="${tag}" content="[^"]+">`), tag);
  assert.match(home, /<meta name="twitter:card" content="summary_large_image">/);
  const img = home.match(/property="og:image" content="https:\/\/[^/]+\/main\/([^"]+)"/)[1];
  assert.ok(fs.existsSync(new URL(`web/${img}`, root)), img);
});

test('a missing translation keeps the page text instead of showing the key', async () => {
  const els = [
    { dataset: { i18n: 'app.title' }, textContent: 'Fallback title' },
    { dataset: { i18n: 'no.such.key' }, textContent: 'English text' },
    { dataset: { i18n: 'empty.key' }, textContent: '' },
  ];
  const saved = { fetch: globalThis.fetch, document: globalThis.document, warn: console.warn };
  globalThis.fetch = async () => ({ json: async () => ({ 'app.title': 'Hyperscale Landscapes' }) });
  globalThis.document = { querySelectorAll: () => els };
  console.warn = () => {};
  try {
    const { loadStrings } = await import('../../web/js/i18n.js');
    await loadStrings();
  } finally {
    globalThis.fetch = saved.fetch; globalThis.document = saved.document; console.warn = saved.warn;
  }
  assert.deepEqual(els.map(e => e.textContent), ['Hyperscale Landscapes', 'English text', 'empty.key']);
});
