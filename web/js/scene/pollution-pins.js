// SPRI pins on the model (pollution brief, Stage 2). One pin per site that
// reports to the Scottish Pollutant Release Inventory, within the model or
// the buffer round it: a thin stem (SCHEMATIC) and a round head coloured by
// medium. Height follows the selection (pollution-pins-math.js; the scaling
// is ASSUMED). Sites beyond the model stand on the slab edge on the bearing
// to the site, labelled with the distance. Permitted industrial sites on the
// model with no SPRI return get a short pin with a pale hollow head; a dashed
// stem marks a position that is ASSUMED. One floating label per SPRI pin,
// laid out like the pit labels and kept out of the ink pass. A hover or click
// on a head opens a card with the site's releases. Screen only.
import * as THREE from 'three';
import { heightSampler } from './props-math.js';
import { layoutLabels, silhouette } from './pits-math.js';
import { ALL, MEDIA, MEDIUM_COLOURS, NONE_COLOUR, PIN, fmtKg, pinHeight, pinNote, pinPosition, pinValue,
  regulatedOnModel, rowsOf, series, shortName, spreadEdge, yearsOf, defaultYear, distanceLabel } from './pollution-pins-math.js';

const FONT = 'DejaVu Sans, Helvetica, Arial, sans-serif';
const LABEL_PX = 22, LABEL_PX_DENSE = 18;
const PALE = 'rgba(255,250,236,0.97)';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// sec: the bundle's pollution.spri; grid, heights: from buildModel; terrain:
// the terrain mesh's position array; colours: medium colours (layers.json).
export function createPollutionPins({ sec, grid, heights, terrain, ink = '#221d18', colours = MEDIUM_COLOURS }) {
  const sites = sec?.sites || [], regulated = regulatedOnModel(sec);
  if (!sites.length && !regulated.length) return null;
  const mmPerM = grid.mmPerM, zAt = heightSampler(grid, heights);
  const group = new THREE.Group(); group.name = 'pollution-pins';
  const stemMat = new THREE.MeshBasicMaterial({ color: ink, fog: false });
  const paleStemMat = new THREE.MeshBasicMaterial({ color: '#7d756a', fog: false });
  const threadMat = new THREE.LineBasicMaterial({ color: ink, transparent: true, opacity: 0.7, depthTest: true, fog: false });
  const stemGeo = new THREE.CylinderGeometry(PIN.stem, PIN.stem, 1, 6); stemGeo.rotateX(Math.PI / 2); stemGeo.translate(0, 0, 0.5);
  const headTex = new Map();
  const topPts = [];
  for (let i = 0; i < terrain.length; i += 3 * 7) topPts.push(new THREE.Vector3(terrain[i], terrain[i + 1], terrain[i + 2]));
  const years = yearsOf(sec);
  const sel = { year: defaultYear(sec), pollutant: ALL, medium: ALL };
  let pins = [], labels = [], labelsOn = true, lastKey = '';

  // Positions are fixed for the model; heights and colours follow the selection.
  const all = [...sites.map(s => ({ kind: 'spri', site: s })), ...regulated.map(p => ({ kind: 'regulated', site: p }))];
  const pos = spreadEdge(all.map(p => pinPosition(p.site, grid.Wmm, grid.Hmm, mmPerM)), grid.Wmm, grid.Hmm);
  all.forEach((p, i) => { p.pos = pos[i]; p.z0 = zAt(p.pos.x, p.pos.y); });

  function head(colour, hollow) {
    const key = `${colour}|${hollow}`;
    if (headTex.has(key)) return headTex.get(key);
    const cv = document.createElement('canvas'); cv.width = cv.height = 64;
    const c = cv.getContext('2d');
    c.beginPath(); c.arc(32, 32, 27, 0, Math.PI * 2);
    c.fillStyle = hollow ? 'rgba(255,250,236,0.92)' : colour; c.fill();
    c.lineWidth = hollow ? 6 : 5; c.strokeStyle = hollow ? '#7d756a' : ink; c.stroke();
    if (hollow) { c.beginPath(); c.arc(32, 32, 9, 0, Math.PI * 2); c.fillStyle = '#7d756a'; c.fill(); }
    const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace;
    const m = new THREE.SpriteMaterial({ map: t, depthTest: true, fog: false });
    headTex.set(key, m);
    return m;
  }
  function stem(z0, h, dashed, mat) {
    const g = new THREE.Group();
    if (!dashed) { const m = new THREE.Mesh(stemGeo, mat); m.position.z = z0; m.scale.z = h; g.add(m); return g; }
    for (let z = 0; z < h; z += 2) { const m = new THREE.Mesh(stemGeo, mat); m.position.z = z0 + z; m.scale.z = Math.min(1.2, h - z); g.add(m); }
    return g;
  }
  function labelTexture(title, note) {
    const c0 = document.createElement('canvas').getContext('2d');
    c0.font = `bold 40px ${FONT}`; const w1 = c0.measureText(title).width;
    c0.font = `28px ${FONT}`; const w2 = c0.measureText(note).width;
    const cv = document.createElement('canvas'); cv.width = Math.ceil(Math.max(w1, w2)) + 40; cv.height = 104;
    const c = cv.getContext('2d');
    c.fillStyle = PALE; c.fillRect(0, 0, cv.width, cv.height);
    c.strokeStyle = ink; c.lineWidth = 4; c.strokeRect(2, 2, cv.width - 4, cv.height - 4);
    c.fillStyle = ink; c.font = `bold 40px ${FONT}`; c.fillText(title, 20, 46);
    c.fillStyle = '#5a5248'; c.font = `28px ${FONT}`; c.fillText(note, 20, 86);
    const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; t.generateMipmaps = true;
    return t;
  }

  function clear() {
    for (const L of labels) { L.sp.material.map.dispose(); L.sp.material.dispose(); L.lines.geometry.dispose(); }
    group.clear(); pins = []; labels = []; lastKey = '';
  }
  function build() {
    clear();
    for (const p of all) {
      const spri = p.kind === 'spri';
      const v = spri ? pinValue(p.site, sel) : null;
      const h = spri ? pinHeight(v.value, v.unit) : PIN.hMin * 1.4;
      const colour = spri ? (v.value != null ? colours[v.medium] || MEDIUM_COLOURS[v.medium] : NONE_COLOUR) : null;
      const assumed = p.site.location?.label === 'ASSUMED';
      const s = stem(p.z0, h, assumed, spri ? stemMat : paleStemMat);
      const hd = new THREE.Sprite(head(colour, !spri));
      const r = spri && v.value != null ? PIN.head : PIN.head * 0.8;
      hd.scale.set(2 * r, 2 * r, 1); hd.position.set(p.pos.x, p.pos.y, p.z0 + h + r * 0.6); hd.renderOrder = 8;
      s.position.x = p.pos.x; s.position.y = p.pos.y;
      hd.userData.pin = p;
      group.add(s, hd);
      pins.push({ ...p, head: hd, value: v, h });
      if (!spri) continue;
      const top = hd.position.z + r;
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: labelTexture(shortName(p.site), pinNote(p.site, sel, v)), depthTest: false, depthWrite: false, sizeAttenuation: false, fog: false }));
      sp.center.set(0.5, 0); sp.renderOrder = 10; sp.userData.aspect = sp.material.map.image.width / sp.material.map.image.height;
      sp.position.set(p.pos.x, p.pos.y, top + 10);
      const lg = new THREE.BufferGeometry();
      lg.setAttribute('position', new THREE.BufferAttribute(new Float32Array([p.pos.x, p.pos.y, top, p.pos.x, p.pos.y, top + 10]), 3));
      const lines = new THREE.LineSegments(lg, threadMat); lines.renderOrder = 9;
      sp.visible = lines.visible = labelsOn;
      group.add(lines, sp);
      labels.push({ sp, lines, cx: p.pos.x, cy: p.pos.y });
    }
  }

  // Screen layout for the labels, as pits.js.
  const v4 = new THREE.Vector4(), M = new THREE.Matrix4();
  function layout(camera, size, inner) {
    if (!group.visible || !labelsOn || !labels.length) return;
    inner.updateMatrixWorld(true); camera.updateMatrixWorld();
    const key = [...camera.matrixWorld.elements, ...camera.projectionMatrix.elements, ...inner.matrixWorld.elements, size.x, size.y].map(n => n.toFixed(5)).join();
    if (key === lastKey) return;
    lastKey = key;
    const W = size.x, H = size.y;
    M.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse).multiply(inner.matrixWorld);
    const scr = (x, y, z) => { v4.set(x, y, z, 1).applyMatrix4(M); return [(v4.x / v4.w + 1) / 2 * W, (1 - v4.y / v4.w) / 2 * H, v4.w]; };
    // the silhouette includes the pins, so labels clear them too
    const pts = [...topPts.map(p => scr(p.x, p.y, p.z)), ...pins.map(p => scr(p.pos.x, p.pos.y, p.head.position.z + PIN.head))];
    const silTop = silhouette(pts.filter(q => q[2] > 0), W, H);
    const px = labels.length > 8 ? LABEL_PX_DENSE : LABEL_PX;
    const P11 = camera.projectionMatrix.elements[5], sy = px * 2 / (P11 * H);
    const items = labels.map(L => ({ ax: scr(L.cx, L.cy, 0)[0], hpx: px, wpx: px * L.sp.userData.aspect }));
    const boxes = layoutLabels(items, silTop, { width: W, gap: 18, pad: 4, sep: 5 });
    labels.forEach((L, i) => {
      L.sp.scale.set(sy * L.sp.userData.aspect, sy, 1);
      L.sp.center.set(0.5 - boxes[i].shift / items[i].wpx, 0);
      let lo = -50, hi = 2000;
      for (let n = 0; n < 40; n++) { const mid = (lo + hi) / 2, q = scr(L.cx, L.cy, mid); if (q[2] > 0 && q[1] > boxes[i].bottom) lo = mid; else hi = mid; }
      const z = (lo + hi) / 2;
      L.sp.position.z = z;
      const pa = L.lines.geometry.attributes.position; pa.setZ(1, z); pa.needsUpdate = true; L.lines.geometry.computeBoundingSphere();
    });
  }

  // The pin whose head a ray hits, or null.
  function pick(raycaster) {
    if (!group.visible) return null;
    const hit = raycaster.intersectObjects(pins.map(p => p.head), false)[0];
    return hit ? hit.object.userData.pin : null;
  }

  // The card for a pin (HTML), for the current selection.
  function card(p) {
    const s = p.site;
    if (p.kind === 'regulated') {
      return `<div class="pin-card-label">REPORTED · SEPA authorised sites</div>
        <h4>${esc(s.holder)}</h4>
        <p>${esc(String(s.description || '').split(' --- ')[0])}</p>
        <dl><dt>Regime</dt><dd>${esc(s.level)}</dd><dt>Authorisation</dt><dd>${esc(s.authorisation_no)}</dd><dt>Activity</dt><dd>${esc(s.activity)}</dd>
        <dt>Position</dt><dd>SEPA's representative grid reference${s.ngr ? ` (${esc(s.ngr)})` : ''}</dd></dl>
        <p class="pin-card-note">A permitted industrial site with no SPRI return in ${esc(sec.years?.join(', '))}: it may release less than the thresholds, or fall outside SPRI. Not a zero.</p>`;
    }
    const v = pinValue(s, sel), rows = rowsOf(s, sel.year).filter(r => sel.medium === ALL || r.medium === sel.medium);
    const art = rows.filter(r => r.flag === 'ART').sort((a, b) => MEDIA.indexOf(a.medium) - MEDIA.indexOf(b.medium) || (b.unit === a.unit ? (b.quantity || 0) - (a.quantity || 0) : 0));
    const brt = rows.filter(r => r.flag === 'BRT').length;
    const qty = r => (r.unit === 'kg' ? fmtKg(r.quantity) : r.unit === 'tonnes' ? fmtKg(r.quantity * 1000) : `${r.quantity.toLocaleString('en-GB')} ${r.unit}`);
    const table = art.length ? `<table><thead><tr><th>Medium</th><th>Pollutant</th><th>Quantity</th><th>Basis</th></tr></thead><tbody>${art.map(r =>
      `<tr${r.pollutant === sel.pollutant ? ' class="sel"' : ''}><td><span class="dot" style="background:${colours[r.medium] || MEDIUM_COLOURS[r.medium] || NONE_COLOUR}"></span>${esc(r.medium)}</td><td>${esc(r.pollutant)}</td><td class="num">${esc(qty(r))}</td><td>${esc(r.measurement || '')}</td></tr>`).join('')}</tbody></table>`
      : `<p>${rows.length ? 'Nothing above threshold' : 'No SPRI return'} for ${sel.year}${sel.medium !== ALL ? ` to ${esc(sel.medium.toLowerCase())}` : ''}.</p>`;
    const permit = s.permit ? `<dt>Regime</dt><dd>${esc(s.permit.level || s.regime)}</dd><dt>Authorisation</dt><dd>${esc(s.permit.authorisation_no)} <span class="muted">(matched by ${esc(s.permit.join)}, ${Math.round(s.permit.distance_m)} m; ASSUMED)</span></dd>`
      : `<dt>Authorisation</dt><dd class="muted">no SEPA permit matched by name within ${sec.join?.radius_m ?? 500} m</dd>`;
    const where = s.in_bbox ? 'on the model' : `${distanceLabel(s.outside_m, s.bearing_deg).replace(' →', '')} beyond the model edge (pin at the edge)`;
    return `<div class="pin-card-label">REPORTED · SPRI ${sel.year}</div>
      <h4>${esc(shortName(s))}</h4>
      <p>${esc(s.operator)}</p>
      <dl><dt>Activity</dt><dd>${esc(s.activity_code)} ${esc(s.activity)}</dd>${permit}
      <dt>Position</dt><dd>${s.location?.method === 'spri_coordinates' ? 'SPRI coordinates' : esc(s.location?.method)} (${esc(s.location?.label)}), ${where}</dd></dl>
      ${sparkline(series(s, years, sel), v.unit)}
      ${table}${brt ? `<p class="muted">${brt} more reported below threshold (no quantity).</p>` : ''}
      <p class="pin-card-note">Reported by the operator to SEPA. Only releases above SPRI thresholds are reported.</p>`;
  }
  function sparkline(pts, unit) {
    const W = 220, H = 36, all = [...pts], vals = all.map(p => p.value).filter(v => v != null);
    const what = sel.pollutant === ALL ? 'pollutants above threshold' : `${sel.pollutant}${sel.medium !== ALL ? ` to ${sel.medium.toLowerCase()}` : ''}, ${unit}`;
    if (!vals.length) return `<p class="muted">Trend (${esc(what)}): nothing above threshold in ${all.map(p => p.year).join(', ')}.</p>`;
    const y0 = Math.min(...all.map(p => p.year)), y1 = Math.max(...all.map(p => p.year)) + (sec.missing_years ? 0 : 0);
    const span = Math.max(1, y1 - y0), max = Math.max(...vals);
    const X = y => 10 + (y - y0) / span * (W - 20), Y = v => H - 8 - (v / max) * (H - 16);
    const dots = all.map(p => (p.value == null ? `<circle cx="${X(p.year)}" cy="${H - 8}" r="2.5" fill="none" stroke="#9a948a"/>`
      : `<circle cx="${X(p.year)}" cy="${Y(p.value)}" r="3" fill="${ink}"${p.year === sel.year ? ' stroke="#D55E00" stroke-width="2"' : ''}/>`)).join('');
    const line = all.filter(p => p.value != null).map((p, i) => `${i ? 'L' : 'M'}${X(p.year).toFixed(1)},${Y(p.value).toFixed(1)}`).join('');
    const gaps = Object.keys(sec.missing_years || {}).map(Number).filter(y => y > y0 && y < y1)
      .map(y => `<text x="${X(y)}" y="${H - 2}" font-size="9" text-anchor="middle" fill="#9a948a">${y}: no file</text>`).join('');
    const ticks = all.map(p => `<text x="${X(p.year)}" y="10" font-size="9" text-anchor="middle" fill="#5a5248">${String(p.year).slice(2)}</text>`).join('');
    return `<div class="spark"><svg width="${W}" height="${H + 4}" viewBox="0 0 ${W} ${H + 4}" role="img" aria-label="Trend ${esc(what)}">
      <path d="${line}" fill="none" stroke="${ink}" stroke-width="1.2"/>${dots}${ticks}${gaps}</svg>
      <div class="muted">Trend: ${esc(what)}${unit === 'kg' ? ` (max ${fmtKg(max)})` : ` (max ${max})`}</div></div>`;
  }

  function select(next) {
    Object.assign(sel, next);
    build();
  }
  function setVisible(on) { group.visible = !!on; lastKey = ''; }
  function setLabels(on) { labelsOn = !!on; for (const L of labels) L.sp.visible = L.lines.visible = labelsOn; lastKey = ''; }
  function dispose() {
    clear(); stemGeo.dispose(); stemMat.dispose(); paleStemMat.dispose(); threadMat.dispose();
    for (const m of headTex.values()) { m.map.dispose(); m.dispose(); }
    group.removeFromParent();
  }
  build();
  return { group, layout, pick, card, select, setVisible, setLabels, dispose, years,
    get selection() { return { ...sel }; }, get labelsOn() { return labelsOn; },
    counts: { spri: sites.length, in_bbox: sites.filter(s => s.in_bbox).length, regulated: regulated.length } };
}
