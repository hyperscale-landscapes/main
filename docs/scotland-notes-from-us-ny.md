# Notes for Scotland from the New York build (US-NY brief, Stages 1–5)

Written 3 December 2026, at the end of the US-NY branch (`us-ny`, last commit
6a9175f). These notes cover what changed, what Scotland already shares, where the two
regions now differ, and what a later rebake of the Scottish sites should do.

Nothing here has been applied to Scotland yet. Every Scottish bundle is as it was
before the branch (schema @6, no `region` field), and the Scottish print files are
byte-identical. The 3MF hashes were checked at the end of every stage:

| Site | 3MF hash (first 6 bytes of SHA-256) | Size |
|---|---|---|
| Duns | `d117765faad0` | 8,620,449 B |
| Hunterston | `355f158d25fe` | 10,228,505 B |
| Cockenzie | `199465e03786` | 13,604,200 B |

Any change below that touches Scottish output will change these values. When that
happens, record the new values here and update the baseline.

---

## 1. Fix first: relations arrive without their shape (affects 17 Scottish sites)

**What happens.** `data/overpass/web.ql` ends with `out tags geom({{bbox}})`. In
Overpass's `tags` mode, a relation is printed **without its members**. Any feature
mapped as a multipolygon relation therefore reaches the bundle with its tags but no
outline, and the web app cannot draw it.

This was found at Cayuga Lake, which was drawn as land. It is not only about water.
Member-less relations in the current bundles:

| Site | Member-less relations |
|---|---|
| auchtertool-cato | power=plant, natural=wetland |
| chapelcross | natural=wood |
| clydebridge | **natural=water (River Clyde)**, natural=wood ×2 |
| data-vita-fortis | natural=wood, landuse=farmland |
| data-vita-lancaster-road | natural=wood |
| dunbar | landuse=farmland, natural=wood, landuse=grass |
| greenock | landuse=residential, natural=heath |
| haspielaw | natural=wetland |
| hunterston | 15 (grassland ×3, scrub ×3, forest ×3, heath, farmyard, grass, wetland, power=circuit ×2) |
| irvine-i3 | **natural=water (Tarryholme Pond)**, natural=wood, power=plant |
| larbert | landuse=farmland, natural=wood, power=plant, landuse=residential |
| ochiltree | landuse=farmland ×2 |
| plean | landuse=farmland, natural=grassland, natural=scrub |
| ravenscraig | amenity=school |
| south-gyle | power=plant ×2, amenity=university |
| wester-hermiston | **natural=water (The Loch)**, natural=wood, landuse=grass |
| westerhill | landuse=farmland, natural=wetland, landuse=farmyard, landuse=forest |
| *kenwood-albany (NY)* | *landuse=industrial, landuse=retail, natural=wood, landuse=grass* |
| *lysander (NY)* | *natural=wood* |

Totals across all bundles: wood or forest 15, farmland 7, water 3 (all now fixed in
New York, still open in Scotland), wetland 4, grassland 4, scrub 4, power=plant 5,
plus a few others.

These missing relations affect:

- **the screen land-cover drape** (woods, farmland and wetland missing);
- **the painted looks**;
- **receptors**, such as schools and universities mapped as relations;
- **power plants** shown as areas;
- **the web 3MF**, which is built from the same OSM.

The Python print is partly protected: its water provider fetches water separately.
But `providers/features.py` uses the same `out tags geom` ending, so its land cover,
residues and receptors have the same gap.

The same query is also used live in the browser (`web/js/data/overpass.js` loads
`web.ql`), so any area a user draws in Scotland loses these relations too.

**What was done for New York.** A narrow fix was made in commit 6a9175f
(`pipeline/hyperscale_landscapes/osm_relations.py`):

- It applies to **water relations only**, and only in the **New York bake** (`add_us_sections`).
- For each water relation with no members, it fetches the whole outline (`rel(id:…); out geom;`).
- It clips that outline to the model area plus 100 m and stores closed rings, which `overpass.js` already draws.
- If a relation is cut into several pieces by the model edge, each piece becomes its own element; the extra pieces get negative ids.

**Options for a consistent fix.** Choose one and apply it to both regions:

1. **Change the query ending** from `out tags geom` to `out geom` in `web.ql` and
   `features.py`. This is the root fix: relations come back with clipped member ways.
   The browser parser (`geometryOf` in `overpass.js`) then has to assemble clipped,
   open member ways into rings, because it currently keeps only closed rings. The
   Python features provider needs the same.
   - Bundles will get larger, especially near big relations (Loch Lomond, forests).
   - The live browser fetch for drawn areas is fixed at the same time.
2. **Generalise `osm_relations.fill_water_relations`** to every area relation the app
   draws (land use, natural, power, amenity), and call it from `add_sections` for
   Scotland as well as New York.
   - This fixes the curated bundles only, not areas drawn live.
   - It is the smaller change.

Option 1 is recommended, because it also fixes drawn areas and the Python print.
Whichever you choose, the New York water-only fill should then be removed or
folded in, so that both regions run the same code.

**The context apron (the land round the model) has the same gap.** The apron's own
OSM (`context.py`) did not contain Cayuga Lake either, so the lake still shows as
land outside the model. Check the apron query when you fix the main one.

---

## 2. Dates on the engraved base and in captions

| Where | Scotland now | New York | The brief asked for |
|---|---|---|---|
| Web print engraving (`region.js formatDate(…, 'engraving')`) | `3 Dec 2026` (legacy form, kept for byte-identical 3MFs) | `December 3, 2026` | GB: `3 December 2026` |
| Python print engraving (`pipeline.py`) | `03 Dec 2026`: `time.strftime('%d %b %Y')`, **zero-padded** | `December 3, 2026` | GB: `3 December 2026` |
| Offline viewer footer (Python) | `3 December 2026` | `December 3, 2026` | — |
| Captions (`formatDate(…, 'long')`) | `3 December 2026` | `December 3, 2026` | as is |

The web and Python engravings already disagree in Scotland: `3 Dec` against `03 Dec`.
That inconsistency predates this branch.

**Decision for JC:** move GB to `3 December 2026` everywhere. The region table
already holds that format, `%-d %B %Y`, in `regions/__init__.py`. This means:

- in `formatDate`, drop the GB special case for `'engraving'`;
- in `pipeline.py`, replace `time.strftime('%d %b %Y')` with `time.strftime(reg.date_format)` for every region.

This changes every Scottish 3MF. Do it in the same rebake as section 1.

---

## 3. Scale bars

- **Print scale bar.**
  - The rule is now region-aware in both tiers: `region.js scaleBar` and Python `labels.scale_bar(units=…)`.
  - Scotland keeps the same metric list and labels. The US labels are in feet and miles; the half mile is written `1/2 mi` in plain ASCII so the engraving font can cut it.
  - One difference predates this branch: Python also requires the bar to be shorter than the model width (`metres < width_m`), and JavaScript does not. It makes no difference at the current print sizes, but the two rules should be made the same.
- **Screen scale bar** (`scalebar.js niceBar`): takes a `units` argument; the default is metric, as before.

---

## 4. Bundles and schema

- `bundle.schema.json` had stayed at @4 while Scottish bundles were baked at @5 and @6. It is now @7 and accepts @2–@7.
  - The new optional keys are `region`, `dev_only`, `landcover`, `imagery`, `indigenous` and `not_baked`.
  - `subsurface.nonCommercial` is now any boolean. It used to be `const: true`; BGS bundles stay `true`.
- **A Scottish rebake writes `schema: …@7` but no `region` field.** A missing region means Scotland, so this works. For consistency, consider writing `region: "GB-SCT"` explicitly in `add_sections`, as New York writes `US-NY`.
- **Use `bake.py <id> --reuse` for the rebake.** It keeps the existing OSM and elevation and refreshes only the screen sections. That limits changes to what you intend, unlike a fresh Overpass fetch.
  - Caveat: a fix under option 1 (changing the query) needs a **fresh** OSM fetch, so `--reuse` is not enough there.
  - Under option 2, the fill can run on the reused OSM.
- **Rebake mechanics.** Overpass mirrors failed often during this branch (502s and empty responses). Retry with a wait of about 90 seconds; the loop used here is in the bake logs. Bundles must stay under 5 MB (`test_sites.py`).

---

## 5. What the web app now does by region (Scotland unchanged)

`web/js/region.js` is the single place for:

- units;
- date formats;
- the OS credit (British maps only);
- Nominatim `countrycodes`;
- the map's start view.

Scotland is the default, and every GB string is unchanged. With `?dev=1`, when sites
from both regions are listed:

- the site list is grouped by region and then council (`Scotland: Fife`);
- a "Search in" select appears;
- the legend reads "Hyperscale data centre sites: Scotland and New York".

Without `?dev=1`, the public page is exactly as before. Things to keep in step:

- **Site facts:** the label is "Council" in Scotland and "Municipality" in New York. Site area is in hectares in Scotland and "76 acres (30.8 ha)" in New York.
- **Water and pollution sections:** `web/js/data/sections.js` (`scotWater`, `scotPollution`, `screenSections`) decides which sections are drawn, downloaded and packed into the offline viewer.
  - Scottish sections are drawn as before.
  - New York's (hydrography; TRI, NEI and EIA-860) are baked but **not drawn yet**.
  - Python follows the same rule (`export/viewer.py screen_sections`).
  - A test runs the JavaScript rule in Node over **every** bundle, Scottish ones included, and compares it with Python's (`test_us_viewer_parity`). If either side changes, change both.
  - The Python rule copies JavaScript truthiness: an empty `{}` section counts as present. Before this branch, the Python viewer skipped empty sections and the browser did not.
- **Aerial drape:** New York has a photograph baked into its bundle (NAIP, public domain, `imagery.naip`, the `naip` surface in `imagery.js`). Scotland still uses EOX Sentinel-2 fetched live (CC BY-NC-SA, 10 m).
  - A baked aerial for Scotland would need an openly licensed source, for example Scottish Government aerial photography, with its licence checked.
  - The bundle-surface code (`bundleImageryCanvas`) would work unchanged.
- **Data-centre heights:** heights given in feet (`height_ft`) or areas in square feet (`area_sqft`) are converted and labelled "converted from … ft". Scottish records use `height_m` and `area_m2` and are unaffected.

---

### Added after Stage 5: region pages and the NLCD drape

- **One page per region, and a home page.** `web/index.html` is now the home page, linking to both regions. Old links with a query (`index.html?site=…`) redirect to `scotland/`. The Scotland tool is `web/scotland/index.html`: it carries `data-region="GB-SCT"` and lists only Scottish sites, even with `?dev=1`. `web/new-york/index.html` lists only New York sites. It is generated from the Scotland page by `tools/make_region_pages.py`, so edit the Scotland page and rerun the script. `tests/web/region-pages.test.mjs` fails if the two drift apart, and a change to the Scotland page reaches New York only after the script is rerun. `tools/shoot.mjs` opens each site on its region's page.
- **Land-cover ground.** New York drapes draw NLCD classes as the ground, with OSM land cover over them (`web/js/scene/nlcd-drape.js`). Scotland has no equivalent grid, so its drape is still OSM on plain ground. If you want parity, the Scottish counterpart would be a gridded land-cover layer baked into the bundles (for example from NFI/NWSS woodland). That is a design decision, not a fix.
- **Python offline viewer.** `export/viewer.py` `landcover_drape` still draws OSM only, in both regions. The web app's exported viewer does include NLCD for New York.

## 6. Pipeline: what is shared and what differs

- **Region switch** (`pipeline/hyperscale_landscapes/regions/`):
  - working CRS: EPSG:27700 for Scotland; NAD83(2011) UTM zone 17N or 18N for New York;
  - elevation order: Scottish LiDAR, or USGS 3DEP S1M, first; then Copernicus;
  - locale, date format and units.
  - The canopy, trees and pylons work in the region's CRS. Scottish outputs were checked to be unchanged.
- **Land cover:** Scotland uses OSM land cover (with the relation gap in section 1). New York bundles carry NLCD land cover and tree canopy, which are **not yet used** on screen.
  - If NLCD is wired in for New York (as a drape, or for tree typing), consider the Scottish equivalents (NFI, NWSS) for the same role, so both regions draw land cover the same way.
- **The Indigenous record is read only in `indigenous.py`.** A test enforces this, and it applies to all code, Scottish paths included. Bake code calls `indigenous.for_bake`; the release gate calls `indigenous.site_release_check`.

---

## 7. Licences and release

- **The release gate is US only.** `tools/release_gate.py` and `release_gate.py` cover New York items only.
- **Scotland has its own open "to verify" items** in `DATA_LICENCES.md`, for example:
  - SPRI and the SEPA authorised sites;
  - NAEI;
  - Scottish Water catchments;
  - the BGS minerals and borehole services;
  - Copernicus DEM;
  - GSHHG;
  - Overture;
  - the Aileron font;
  - the 2025 LiDAR programme record.

  Yet the Scottish sites are public. If the same standard should apply to both regions, extend the gate to read every "to verify" row, perhaps per region, and decide what it means for sites that are already public.
- **The US legal basis (0c)** is a draft section in `DATA_LICENCES.md` that sits beside the decided UK basis. When it is decided, check whether any UK wording should be aligned.

---

## 8. Tests and tools added (they run on Scottish data too)

| What | Covers Scotland? |
|---|---|
| `tests/web/region.test.mjs`: GB date, units and scale-bar strings unchanged; US forms | yes (GB defaults) |
| `test_build_offline.py::test_us_fixture_build` (fixtures in `pipeline/tests/fixtures/cache_us`, 0.26 MB) | no (the Scottish fixture test is unchanged) |
| `test_build_offline.py::test_us_viewer_parity`: the JS and Python section rules on every bundle | yes |
| `test_release_gate.py`, `test_osm_relations.py` | no |
| `tools/shoot.mjs --ctx <view> --dev --out <dir>` | yes: use `--ctx` for Scottish context-view shots |
| `tests/make_fixtures.py --us` | the Scottish default is unchanged |

---

## 9. Checklist for the Scottish rebake

1. Decide on the relation fix (section 1, option 1 or 2), then implement it once for both regions.
2. Decide on the GB date (section 2). If changing it, change it in `region.js` and `pipeline.py` together.
3. Optionally: write `region: "GB-SCT"` into Scottish bundles, and make the `metres < width_m` scale-bar rule the same in both tiers.
4. Rebake the affected sites. Use `--reuse` if possible; a fresh fetch is needed if the query changed. Retry when Overpass mirrors fail.
5. Validate every bundle against `bundle.schema.json`, and run the Python suite, the web suite and pyflakes.
6. Run the 3MF hash check:

   ```bash
   node tools/shoot.mjs --sites duns,hunterston,cockenzie --label X --eval "$(cat hash3mf.js)"
   ```

   Expect the hashes to change. Record the new baselines here, with the reason.
7. Take before-and-after screenshots of the affected sites:

   ```bash
   node tools/shoot.mjs --sites clydebridge,irvine-i3,wester-hermiston --ctx landscape --label rebake
   ```

   These three have water drawn as land today. Look as well at the sites with missing woods and farmland.

---

## Appendix: the 3MF hash script (`hash3mf.js`)

Passed to `tools/shoot.mjs --eval`. It clicks the 3MF download with the clock fixed
at 1 December 2026, 12:00 UTC (so the engraved date is stable), and prints the first
6 bytes of the SHA-256 and the size. Save it as `hash3mf.js` before running step 6.

```js
{ let got; const RD = Date; const FIX = new RD('2026-12-01T12:00:00Z').getTime();
  window.Date = class extends RD { constructor(...a) { a.length ? super(...a) : super(FIX); } static now() { return FIX; } }; const orig = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () { if (/\.3mf$/.test(this.download)) got = this.href; else orig.call(this); };
  document.getElementById('dl-3mf').click();
  for (let i = 0; i < 600 && !got; i++) await new Promise(r => setTimeout(r, 100));
  HTMLAnchorElement.prototype.click = orig; window.Date = RD;
  const buf = await (await fetch(got)).arrayBuffer();
  const h = new Uint8Array(await crypto.subtle.digest('SHA-256', buf));
  window.__shootInfo = '3MF ' + [...h].slice(0, 6).map(b => b.toString(16).padStart(2, '0')).join('') + ' ' + buf.byteLength + ' B'; }
```
