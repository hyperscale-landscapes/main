// US-NY brief, Stage 4: the region switch in the browser. Scotland's strings
// are unchanged (the 3MF hashes depend on them); New York gets US units first
// with metric in brackets, US dates, no OS credit, and heights from feet
// labelled as converted.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { region, regionOf, regionOfBBox, formatDate, formatLength, formatHeight, formatArea, scaleBar, osCredit } from '../../web/js/region.js';
import { niceBar } from '../../web/js/scene/scalebar.js';
import { makeGrid } from '../../web/js/geom/model.js';
import { planDatacentre } from '../../web/js/geom/datacentre-plan.js';
import { captionLine, heightOf } from '../../web/js/scene/datacentre-math.js';

const D = new Date(2026, 11, 2);

test('which region: the record, then the bundle, then the area', () => {
  assert.equal(regionOfBBox({ minLat: 42.6, maxLat: 42.62, minLon: -73.78, maxLon: -73.74 }), 'US-NY');
  assert.equal(regionOfBBox({ minLat: 56.0, maxLat: 56.01, minLon: -3.02, maxLon: -3.0 }), 'GB-SCT');
  assert.equal(regionOf({ site: { properties: { region: 'US-NY' } } }), 'US-NY');
  assert.equal(regionOf({ bundle: { region: 'US-NY' } }), 'US-NY');
  assert.equal(regionOf({}), 'GB-SCT');
  assert.equal(region('US-NY').countrycodes, 'us');
  assert.equal(region('nowhere').code, 'GB-SCT');
});

test('dates: "2 December 2026" and "December 2, 2026"; the GB engraving keeps its short form', () => {
  assert.equal(formatDate(D, 'GB-SCT'), '2 December 2026');
  assert.equal(formatDate(D, 'US-NY'), 'December 2, 2026');
  assert.equal(formatDate(D, 'GB-SCT', 'engraving'), D.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }));
  assert.equal(formatDate(D, 'US-NY', 'engraving'), 'December 2, 2026');
});

test('caption units: US first, metric in brackets; Scotland metric only', () => {
  assert.equal(formatLength(1200, 'GB-SCT'), '1.2 km');
  assert.equal(formatLength(1200, 'US-NY'), '0.75 mi (1.2 km)');
  assert.equal(formatLength(350, 'US-NY'), '1,148 ft (350 m)');
  assert.equal(formatHeight(45, 'GB-SCT'), '45 m');
  assert.equal(formatHeight(45, 'US-NY'), '148 ft (45 m)');
  assert.equal(formatArea(30.8, 'GB-SCT'), '30.8 ha');
  assert.equal(formatArea(30.8, 'US-NY'), '76.1 acres (30.8 ha)');
});

test('print scale bar: GB as before; US in feet and miles', () => {
  for (const mPerMm of [2, 5, 10, 20, 40]) {
    const metres = [2000, 1000, 500, 250, 200, 100, 50, 20, 10].find(v => v / mPerMm <= 50) || 10;
    assert.deepEqual(scaleBar(mPerMm, 50), { metres, label: metres >= 1000 ? `${metres / 1000} km` : `${metres} m` });
  }
  assert.deepEqual(scaleBar(10, 50, 'US-NY'), { metres: 304.8, label: '1,000 ft' });
  assert.equal(scaleBar(40, 50, 'US-NY').label, '1 mi');
  assert.equal(scaleBar(20, 50, 'US-NY').label, '1/2 mi');   // engraved: plain ASCII, as the Python print
});

test('screen scale bar: metric by default, feet and miles for US', () => {
  assert.equal(niceBar(10, 120).label, '1 km');
  assert.equal(niceBar(1, 120, 'us').label, '200 ft');
  assert.ok(Math.abs(niceBar(1, 120, 'us').metres - 60.96) < 1e-9);
  assert.match(niceBar(30, 120, 'us').label, /mi$/);
});

test('the OS credit is for British maps only', () => {
  assert.match(osCredit('GB-SCT'), /Contains OS data/);
  assert.equal(osCredit('US-NY'), '');
});

test('data-centre heights in feet are converted and labelled; no OS credit in New York', () => {
  const bbox = { minLat: 42.60, maxLat: 42.61, minLon: -73.78, maxLon: -73.76 };
  const grid = makeGrid(bbox, { printSize: 200, maxCols: 600, cellMm: 0.5 });
  const sq = (lon, lat, dl = 0.002, dt = 0.001) => ({ type: 'Polygon', coordinates: [[[lon - dl, lat - dt], [lon + dl, lat - dt], [lon + dl, lat + dt], [lon - dl, lat + dt], [lon - dl, lat - dt]]] });
  const m = {
    red_line: { ref: 'SP-1', evidence: 'documented', geometry: sq(-73.77, 42.605, 0.006, 0.003) },
    buildings: [{ name: 'A', kind: 'building', evidence: 'documented', height_ft: 60, source: 'drawing', geometry: sq(-73.772, 42.605) }],
    zones: [],
  };
  assert.deepEqual(heightOf({ height_ft: 60 }), { m: 18.3, ft: 60 });
  assert.deepEqual(heightOf({ height_m: 28 }), { m: 28, ft: null });
  const plan = planDatacentre(m, grid, () => 10);
  assert.equal(plan.items[0].heightM, 18.3);
  const us = captionLine(m, plan, { region: 'US-NY' });
  assert.match(us, /heights ~18\.3 m \(converted from 60 ft\) from the record/);
  assert.doesNotMatch(us, /OS data/);
  assert.match(captionLine(m, plan), /Contains OS data/);    // the default (Scotland) is unchanged
});
