// Scottish Water public supply catchments on the model (water brief, Stage 2).
// Each catchment that reaches the model is painted into the land drape: a
// very light tint inside and an ink boundary, dashed where the slab edge cuts
// it. A catchment that goes on beyond the slab gets an arrow at the slab edge
// on the bearing to its centroid (SCHEMATIC). One floating label per
// catchment, laid out like the pit labels (no overlaps, a thread down to the
// catchment, kept out of the ink pass). Screen only: the print never reads it.
import * as THREE from 'three';
import { heightSampler } from './props-math.js';
import { layoutLabels, silhouette } from './pits-math.js';
import { anchorPoint, continuation, labelLines, ringsMm, splitEdgeRuns } from './water-supply-math.js';

const FONT = 'DejaVu Sans, Helvetica, Arial, sans-serif';
const LABEL_PX = 24;                          // label height on screen, CSS px
const PALE = 'rgba(255,250,236,0.97)';
export const SUPPLY_STYLE = {
  line: 2,            // boundary width, px on a 1024 px drape (scaled with the drape)
  dash: [7, 5],       // where the slab edge clips the catchment
  tintAlpha: 0.14,    // the light fill inside
  arrow: 22,          // edge arrow length, px on a 1024 px drape (SCHEMATIC)
};

// section: the bundle's water.supply_catchments; grid, heights: from buildModel;
// terrain: the terrain mesh's position array (for the screen silhouette);
// ink: the label and line colour.
export function createWaterSupply({ section, grid, heights, terrain, ink = '#221d18' }) {
  const cs = section?.catchments || [];
  if (!cs.length) return null;
  const mmPerM = grid.mmPerM, zAt = heightSampler(grid, heights);
  const parts = cs.map(c => ringsMm(c, mmPerM));
  const anchors = parts.map(anchorPoint);
  const conts = cs.map((c, k) => continuation(c, grid.Wmm, grid.Hmm, mmPerM, anchors[k]));
  const group = new THREE.Group(); group.name = 'water-supply';
  const threadMat = new THREE.LineBasicMaterial({ color: ink, transparent: true, opacity: 0.85, depthTest: true, fog: false });
  const topPts = [];
  for (let i = 0; i < terrain.length; i += 3 * 7) topPts.push(new THREE.Vector3(terrain[i], terrain[i + 1], terrain[i + 2]));
  let lastKey = '';

  const labels = cs.map((c, k) => {
    const [ax, ay] = anchors[k], az = zAt(ax, ay);
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: labelTexture(labelLines(c, conts[k].bearing)), depthTest: false, depthWrite: false, sizeAttenuation: false, fog: false }));
    sp.center.set(0.5, 0); sp.renderOrder = 10; sp.userData.aspect = sp.material.map.image.width / sp.material.map.image.height;
    sp.position.set(ax, ay, az + 10);
    const lg = new THREE.BufferGeometry();
    lg.setAttribute('position', new THREE.BufferAttribute(new Float32Array([ax, ay, az + 0.05, ax, ay, az + 10]), 3));
    const lines = new THREE.LineSegments(lg, threadMat); lines.renderOrder = 9;
    group.add(lines, sp);
    return { sp, lines, cx: ax, cy: ay };
  });

  function labelTexture({ title, note }) {
    const c0 = document.createElement('canvas').getContext('2d');
    c0.font = `bold 44px ${FONT}`; const w1 = c0.measureText(title).width;
    c0.font = `30px ${FONT}`; const w2 = c0.measureText(note).width;
    const cv = document.createElement('canvas'); cv.width = Math.ceil(Math.max(w1, w2)) + 40; cv.height = 112;
    const c = cv.getContext('2d');
    c.fillStyle = PALE; c.fillRect(0, 0, cv.width, cv.height);
    c.strokeStyle = ink; c.lineWidth = 5; c.strokeRect(2.5, 2.5, cv.width - 5, cv.height - 5);
    c.fillStyle = ink; c.font = `bold 44px ${FONT}`; c.fillText(title, 20, 50);
    c.fillStyle = '#5a5248'; c.font = `30px ${FONT}`; c.fillText(note, 20, 92);
    const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; t.generateMipmaps = true;
    return t;
  }

  // Tint, boundary and edge arrows, painted into a drape canvas covering the W x H mm plate.
  // tint: the fill colour (the look's water colour).
  function paint(g, { Wmm, Hmm }, { tint = '#5b8fb0' } = {}) {
    const W = g.canvas.width, H = g.canvas.height, px = W / 1024;
    const X = x => x / Wmm * W, Y = y => (1 - y / Hmm) * H;
    g.save();
    g.lineCap = 'round'; g.lineJoin = 'round';
    for (const rings of parts) {           // tint: one path per part, holes by even-odd
      for (const part of rings) {
        g.beginPath();
        for (const r of part) { g.moveTo(X(r[0]), Y(r[1])); for (let i = 2; i < r.length; i += 2) g.lineTo(X(r[i]), Y(r[i + 1])); g.closePath(); }
        g.globalAlpha = SUPPLY_STYLE.tintAlpha; g.fillStyle = tint; g.fill('evenodd');
      }
    }
    g.globalAlpha = 1; g.strokeStyle = ink; g.lineWidth = SUPPLY_STYLE.line * px;
    for (const rings of parts) for (const part of rings) for (const r of part) {
      for (const run of splitEdgeRuns(r, Wmm, Hmm)) {
        g.setLineDash(run.edge ? SUPPLY_STYLE.dash.map(v => v * px) : []);
        g.beginPath(); g.moveTo(X(run.p[0]), Y(run.p[1]));
        for (let i = 2; i < run.p.length; i += 2) g.lineTo(X(run.p[i]), Y(run.p[i + 1]));
        g.stroke();
      }
    }
    g.setLineDash([]);
    const drawn = [];                       // one arrow where several would overlap
    cs.forEach((c, k) => {
      if (!c.extends_beyond) return;
      const { edge: [ex, ey], bearing } = conts[k], at = [X(ex), Y(ey)];
      if (drawn.some(([x, y, b]) => Math.hypot(x - at[0], y - at[1]) < SUPPLY_STYLE.arrow * px && Math.abs(((b - bearing + 540) % 360) - 180) < 30)) return;
      drawn.push([...at, bearing]);
      arrow(g, at[0], at[1], bearing, px);
    });
    g.restore();
  }
  // A filled arrowhead just inside the slab edge at canvas (ex, ey), pointing out on `bearing`.
  function arrow(g, ex, ey, bearing, px) {
    const r = bearing * Math.PI / 180, dx = Math.sin(r), dy = -Math.cos(r);   // canvas y runs down
    const L = SUPPLY_STYLE.arrow * px, tipX = ex - dx * 3 * px, tipY = ey - dy * 3 * px;
    const bx = tipX - dx * L, by = tipY - dy * L, nx = -dy * L * 0.42, ny = dx * L * 0.42;
    g.beginPath(); g.moveTo(tipX, tipY); g.lineTo(bx + nx, by + ny); g.lineTo(bx - nx, by - ny); g.closePath();
    g.lineWidth = 3 * px; g.strokeStyle = PALE; g.stroke();
    g.fillStyle = ink; g.fill();
  }

  // Screen layout for the current camera and canvas (CSS px): as pits.js.
  const v = new THREE.Vector4(), M = new THREE.Matrix4();
  function layout(camera, size, inner) {
    if (!group.visible || !labels.length) return;
    inner.updateMatrixWorld(true); camera.updateMatrixWorld();
    const key = [...camera.matrixWorld.elements, ...camera.projectionMatrix.elements, ...inner.matrixWorld.elements, size.x, size.y].map(n => n.toFixed(5)).join();
    if (key === lastKey) return;
    lastKey = key;
    const W = size.x, H = size.y;
    M.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse).multiply(inner.matrixWorld);
    const scr = (x, y, z) => { v.set(x, y, z, 1).applyMatrix4(M); return [(v.x / v.w + 1) / 2 * W, (1 - v.y / v.w) / 2 * H, v.w]; };
    const silTop = silhouette(topPts.map(p => scr(p.x, p.y, p.z)).filter(q => q[2] > 0), W, H);
    const P11 = camera.projectionMatrix.elements[5], sy = LABEL_PX * 2 / (P11 * H);
    const items = labels.map(L => ({ ax: scr(L.cx, L.cy, 0)[0], hpx: LABEL_PX, wpx: LABEL_PX * L.sp.userData.aspect }));
    const boxes = layoutLabels(items, silTop, { width: W, pad: 4, sep: 5 });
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
  function setVisible(on) { group.visible = !!on; lastKey = ''; }
  function dispose() {
    for (const L of labels) { L.sp.material.map.dispose(); L.sp.material.dispose(); L.lines.geometry.dispose(); }
    threadMat.dispose(); group.removeFromParent();
  }
  return { group, paint, layout, setVisible, dispose, count: cs.length };
}
