// Pollution layer downloads (pollution brief, Stage 4): a provenance manifest
// and a CSV per site, both generated from the bundle's pollution section.
// Nothing about a site is typed in here: files, URLs, hashes, years, units,
// counts, join method, class breaks, attributions and licence status all come
// from the data. SPRI (REPORTED) and NAEI (MODELLED) are kept apart: separate
// records in the CSV and separate layers in the manifest, never combined.
// Screen-side artefacts only; the print files never read the pollution section.
import { POLLUTION_GROUPS } from '../scene/legend.js';
import { ALL, PIN, scaleNote } from '../scene/pollution-pins-math.js';
import { breaksFor, decodeValues } from '../scene/emissions-drape-math.js';

const bboxOf = b => (b ? { minLat: b.minLat ?? b.min_lat, maxLat: b.maxLat ?? b.max_lat, minLon: b.minLon ?? b.min_lon, maxLon: b.maxLon ?? b.max_lon } : null);

// The manifest. shown: { spri, naei }; spriSelection: the pins' selection;
// naeiView: { code, mode, breaks } as on screen; shared: data/naei_breaks.json.
export function pollutionManifest(pollution, { name = null, bbox = null, shown = {}, spriSelection = null, naeiView = null, shared = null,
  generated = new Date().toISOString().slice(0, 10) } = {}) {
  const sp = pollution?.spri, na = pollution?.naei;
  const out = { schema: 'hyperscale-landscapes/pollution-manifest@1', site: name, bbox: bboxOf(bbox), generated,
    description: 'SPRI releases reported by operators to SEPA for the sites in and around this model, and NAEI modelled emissions for each 1 km cell, with the file, date and hash each came from. The two measure different things and are listed separately. Licences still to be verified.',
    label_groups: Object.fromEntries(POLLUTION_GROUPS),
    note: 'SPRI releases are REPORTED by operators; NAEI cells are MODELLED estimates. They measure different things and are never combined.',
    layers: {} };
  if (sp) {
    const sel = spriSelection || { year: sp.latest_year, pollutant: ALL, medium: ALL };
    out.layers.spri = {
      shown: !!shown.spri, label: 'REPORTED', title: 'Scottish Pollutant Release Inventory (SEPA)',
      fetched: sp.fetched, years: sp.years, latest_year: sp.latest_year, missing_years: sp.missing_years, files: sp.files,
      units: sp.units, release_columns: sp.release_columns,
      counts: sp.counts, sites: (sp.sites || []).length,
      location: { methods: sp.counts?.by_location_method, frame: 'app frame: metres east and north of the model SW corner' },
      permits: sp.permits, join: sp.join,
      regulated_no_spri: { count: (sp.regulated_no_spri || []).length, on_model: (sp.regulated_no_spri || []).filter(p => p.in_bbox).length,
        note: 'industrial-activity permits with no SPRI return in the years loaded; drawn as pale pins when on the model' },
      data_centre_permits: sp.data_centre_permits,
      selection_on_screen: sel,
      assumed: { buffer_m: sp.buffer_m, buffer: 'sites within this distance of the model edge are drawn on the slab edge on the bearing to the site',
        scaling: scaleNote(sel), scale: { min_mm: PIN.hMin, max_mm: PIN.hMax, log_decades: PIN.decades, count_cap: PIN.countCap },
        heights_from: 'above-threshold (ART) rows only; kg, with waste transfers converted from tonnes; radioactive releases (MBq) never set a kg height',
        permit_join: sp.labels?.ASSUMED },
      schematic: 'pin shape, stem and head size; edge position for sites beyond the model',
      caveat: sp.caveat, attribution: sp.attribution, licence_status: sp.licence_status, labels: sp.labels,
    };
  }
  if (na) {
    const code = naeiView?.code || na.default, mode = naeiView?.mode || 'sites';
    out.layers.naei = {
      shown: !!shown.naei, label: 'MODELLED', title: 'NAEI gridded emissions (1 km)',
      fetched: na.fetched, source: na.source, clip: na.clip,
      pollutants: Object.fromEntries(Object.entries(na.pollutants || {}).map(([c, p]) => [c, {
        pollutant: p.pollutant, year: p.year, inventory: p.inventory, unit: p.unit, unit_note: p.unit_note,
        grid: { w: p.grid.w, h: p.grid.h, cell_m: p.grid.cell_m, origin_bng: p.grid.origin_bng, origin_is: p.grid.origin_is,
          quantised: { format: p.grid.format, scale: p.grid.scale, offset: p.grid.offset, nodata: p.grid.nodata }, nodes_are: p.grid.nodes_are },
        stats_model_cells: p.stats_model_cells, uk_grid_total_t: p.uk_grid_total_t, file: p.file,
        class_breaks: breaksFor(p, { mode, shared }),
      }])),
      on_screen: { pollutant: code, classes: mode === 'site' ? 'this site only' : 'across all curated sites', opacity: naeiView?.opacity ?? null },
      assumed: { class_breaks: mode === 'site' ? 'quantiles of this model\'s cells' : `${shared?.method || 'quantiles across all curated sites'} (data/naei_breaks.json, made ${shared?.made || '?'})`,
        ramp: 'ColorBrewer YlOrBr, 5 classes (colour-blind safe)', display: 'flat 1 km squares on the BNG grid, no smoothing; faint cell edges; adjustable opacity' },
      caveat: na.caveat, attribution: na.attribution, licence_status: na.licence_status, labels: na.labels,
    };
  }
  return out;
}

// CSV: one row per SPRI release (REPORTED), per permitted site without a
// return (REPORTED), and per NAEI cell and pollutant (MODELLED), each with its
// provenance columns. RFC 4180 quoting.
export const CSV_COLUMNS = ['record', 'label', 'source', 'source_file', 'source_sha256', 'retrieved', 'licence_status',
  'id', 'name', 'operator', 'authorisation_no', 'regime', 'activity', 'location_method', 'bng_e', 'bng_n', 'lon', 'lat', 'on_model', 'outside_model_m',
  'year', 'medium', 'pollutant', 'flag', 'quantity', 'unit', 'measurement', 'cell_col', 'cell_row', 'cell_share_in_model'];
const q = v => (v == null ? '' : /[",\n\r]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));

export function pollutionCSV(pollution) {
  const rows = [CSV_COLUMNS];
  const put = o => rows.push(CSV_COLUMNS.map(c => o[c]));
  const sp = pollution?.spri, na = pollution?.naei;
  if (sp) {
    const lic = sp.licence_status;
    for (const s of sp.sites || []) {
      const base = { record: 'spri_release', label: 'REPORTED', licence_status: lic, id: `NIC ${s.nic}`, name: s.name, operator: s.operator,
        authorisation_no: s.permit?.authorisation_no, regime: s.permit?.level || s.regime, activity: [s.activity_code, s.activity].filter(Boolean).join(' '),
        location_method: s.location?.method, bng_e: s.bng?.[0], bng_n: s.bng?.[1], lon: s.lonlat?.[0], lat: s.lonlat?.[1], on_model: s.in_bbox, outside_model_m: s.outside_m };
      for (const r of s.releases || []) {
        const f = sp.files?.[r[0]] || {};
        put({ ...base, source: f.url, source_file: f.file, source_sha256: f.sha256, retrieved: f.retrieved,
          year: r[0], medium: r[1], pollutant: r[2], flag: r[3], quantity: r[4], unit: r[5], measurement: r[7] });
      }
    }
    for (const p of sp.regulated_no_spri || []) {
      put({ record: 'permit_no_spri_return', label: 'REPORTED', source: sp.permits?.service, retrieved: sp.fetched, licence_status: sp.permits?.licence_status,
        id: p.authorisation_no, name: String(p.description || '').split(' --- ')[0], operator: p.holder, authorisation_no: p.authorisation_no, regime: p.level,
        activity: p.activity, location_method: p.location?.method, bng_e: p.bng?.[0], bng_n: p.bng?.[1], lon: p.lonlat?.[0], lat: p.lonlat?.[1],
        on_model: p.in_bbox, outside_model_m: p.outside_m });
    }
  }
  if (na) {
    for (const [code, p] of Object.entries(na.pollutants || {})) {
      const g = p.grid, v = decodeValues(g);
      for (let j = 0; j < g.h; j++) for (let i = 0; i < g.w; i++) {
        const k = j * g.w + i, e = g.origin_bng[0] + (i + 0.5) * g.cell_m, n = g.origin_bng[1] - (j + 0.5) * g.cell_m;
        put({ record: 'naei_cell', label: 'MODELLED', source: p.file?.url, source_file: p.file?.member || p.file?.file, source_sha256: p.file?.sha256,
          retrieved: p.file?.retrieved, licence_status: na.licence_status, id: `${code} ${e - g.cell_m / 2},${n + g.cell_m / 2}`,
          location_method: 'NAEI 1 km cell centre (BNG)', bng_e: e, bng_n: n, on_model: g.model_share[k] > 0,
          year: p.year, pollutant: p.pollutant, quantity: Number.isFinite(v[k]) ? +v[k].toPrecision(6) : null, unit: p.unit,
          measurement: 'modelled estimate', cell_col: i, cell_row: j, cell_share_in_model: g.model_share[k] });
      }
    }
  }
  return rows.map(r => r.map(q).join(',')).join('\r\n') + '\r\n';
}
