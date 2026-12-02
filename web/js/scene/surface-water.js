// SEPA surface-water flood extents painted into the land drape (water brief,
// Stage 3). The bundle's grid spans the model area exactly (row 0 north), so
// it is drawn over the whole drape canvas. It goes over the terrain, imagery
// and land cover and under the OSM water linework, so real burns stay legible.
// MODELLED data; screen only: the print never reads it.
import { SW_DEFAULT_OPACITY, decodeGrid, gridPixels } from './surface-water-math.js';

// section: the bundle's water.surface_water.
export function createSurfaceWater(section) {
  const g = section?.grid;
  if (!g?.data?.length) return null;
  const cells = decodeGrid(g);
  const canvas = document.createElement('canvas'); canvas.width = g.w; canvas.height = g.h;
  canvas.getContext('2d').putImageData(new ImageData(gridPixels(cells, g.w, g.h), g.w, g.h), 0, 0);
  let opacity = SW_DEFAULT_OPACITY;
  function paint(ctx) {
    const W = ctx.canvas.width, H = ctx.canvas.height;
    ctx.save();
    ctx.globalAlpha = opacity;
    ctx.imageSmoothingEnabled = false;     // crisp 4 m cells: smoothing washes out narrow flow paths
    ctx.drawImage(canvas, 0, 0, W, H);
    ctx.restore();
  }
  return { paint, cells, w: g.w, h: g.h,
    get opacity() { return opacity; }, setOpacity(v) { opacity = Math.min(1, Math.max(0, +v)); } };
}
