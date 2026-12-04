// American spelling on pages in US English (<html lang="en-US">, the New York
// page). The shared interface strings (data/i18n/en-GB.json) and the text the
// scripts write stay British; this converts what the page shows, and the
// captions drawn into saved images, using the word list in
// data/i18n/en-US-spelling.json (tools/make_region_pages.py uses the same list
// for the page's fixed HTML). Names in the list's `protect` stay as written.

let LIST = null;
const isUS = () => typeof document !== 'undefined' && document.documentElement.lang === 'en-US';

// Pure conversion, for tests and for callers that pass their own list.
export function toUS(text, list) {
  if (!text || !list) return text;
  const keep = [];
  let s = text;
  for (const p of list.protect || []) s = s.replaceAll(p, m => `\u0000${keep.push(m) - 1}\u0000`);
  const words = Object.keys(list.words);
  const re = new RegExp(`\\b(${words.join('|')})\\b`, 'gi');
  s = s.replace(re, w => {
    const us = list.words[w.toLowerCase()];
    if (w === w.toUpperCase() && w.length > 1) return us.toUpperCase();
    if (w[0] === w[0].toUpperCase()) return us[0].toUpperCase() + us.slice(1);
    return us;
  });
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => keep[+i]);
}

// American spelling when the page is in US English; otherwise unchanged.
export const spell = text => (LIST && isUS() ? toUS(text, LIST) : text);

const ATTRS = ['aria-label', 'title', 'placeholder'];
function convertNode(node) {
  if (node.nodeType === 3) {
    const p = node.parentNode;
    if (p && (/^(SCRIPT|STYLE)$/.test(p.nodeName) || p.closest?.('[data-verbatim]'))) return;
    const v = toUS(node.nodeValue, LIST);
    if (v !== node.nodeValue) node.nodeValue = v;
  } else if (node.nodeType === 1) {
    if (node.closest('[data-verbatim]')) return;   // quoted or signed text stays as written (e.g. the site note)
    for (const a of ATTRS) if (node.hasAttribute(a)) { const v = toUS(node.getAttribute(a), LIST); if (v !== node.getAttribute(a)) node.setAttribute(a, v); }
    if (/^(SCRIPT|STYLE)$/.test(node.nodeName)) return;
    for (const c of node.childNodes) convertNode(c);
  }
}

// Load the list and convert the page now and as the scripts add to it.
export async function americanise() {
  if (!isUS()) return;
  try { LIST = await (await fetch('data/i18n/en-US-spelling.json')).json(); } catch { return; }
  document.title = toUS(document.title, LIST);
  convertNode(document.body);
  new MutationObserver(records => {
    for (const r of records) {
      if (r.type === 'characterData') convertNode(r.target);
      else if (r.type === 'attributes') convertNode(r.target);
      else r.addedNodes.forEach(convertNode);
    }
  }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
}
