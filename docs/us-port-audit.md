# US port audit: Scotland-specific assumptions (Stage 0)

*Brief: `docs/claude-code-prompt-us-ny.md` (v3, 2 Dec 2026). Written 3 December 2026 on
branch `us-ny`. Stage 0 only: no feature code has been written.*

Contents: 0a the audit, by module · 0b the proposed region abstraction · 0d the
boundary test on the first five sites, with proposed tiers · questions for JC.
The 0c draft (legal basis for US material) and the 0d decision record are in
`DATA_LICENCES.md`; the 0d decision is also recorded in `PLAN.md`.

Key to the last column: **(a)** needs a region switch (same code, a setting
chosen by region); **(b)** needs a US provider; **(c)** nothing (Scotland-only
tooling, or already region-neutral).

## The one finding that shapes everything

The model frame is **already region-neutral**. `pipeline.py` (step 6) and
`web/js/geo.js makeProjection` place everything in metres east and north of the
bbox's SW corner by a local equirectangular projection from WGS84. Nothing in
the print path assumes BNG, positive northings or one CRS. The Scotland
assumptions sit in the **providers** and the **captions**, and in four places
where EPSG:27700 is used as a convenient local metric CRS for work that has
nothing to do with Britain (trees, structures, canopy, ArcGIS envelopes). Those
four are where a US site would run without error but be quietly wrong, so they
come first.

## 0a. The audit, by module

Searched: `pipeline/hyperscale_landscapes`, `pipeline/tests`, `web/js`,
`web/*.html`, `tools/*.py|mjs`, `tests/web`, for `27700`, `OSGB`, `BNG`, `srsp`,
`lidar`, `BGS`, `SEPA`, `NAEI`, `SPRI`, `Scottish`, `Scotland`, `Ordnance`/`OS data`,
`overpass`, `en-GB`, `toLocale*`, `km`, `ha`/`hectare`, `northing`/`easting`, `EPSG`.
(`tools/sources/` holds the APRS source files and is left out.)

### Pipeline core

| Where | What it assumes | Needs |
|---|---|---|
| `pipeline.py` step 6, `context.py projection`, `bake.app_projection` | local equirectangular frame from WGS84 | **(c)** |
| `pipeline.py` `_build_core` elevation call | `elevation.fetch(prefer="auto")` picks Scottish LiDAR by bbox | **(a)** region passes the elevation chain |
| `area.py` docstring and `area_bundle` | the screen sections (BGS, SEPA, Scottish Water, NAEI) are always fetched | **(a)** sections chosen by region; absent sections omitted, not empty |
| `bake.py` `add_sections`, `lidar_grid`, `water_section`, `pollution_section`; `SCHEMA = site-bundle@6` | every bundle has Scottish subsurface/water/pollution sections; `elevation.lidar` is the Scottish grid; one transform at l.330 is `27700 → 4326` | **(a)** + **(b)**; bundle schema gains `region` (Stage 4) |
| `provenance.py` (17 Scottish, 14 SEPA, 4 OS hits) | the source catalogue is all GB | **(a)** per-region attribution templates; entries move into the region module |
| `cli.py` | `--lidar` help text and defaults name Scotland | **(a)** wording |
| `structures.py` l.217 | **EPSG:27700 as a metric CRS** for bearings and spacing of pylons and poles | **(a)** region working CRS. In NY, BNG is far outside its area: it runs, but distances are distorted |
| `trees.py` l.267 | **EPSG:27700** to match OSM trees to CHM tops within 3 m | **(a)** region working CRS (same risk) |
| `export/threemf.py` l.86 | `xml:lang="en-GB"` in the 3MF | **(a)** but keep `en-GB` for GB: the 3MF bytes must not change |
| `export/viewer.py` l.196 | loads `data/i18n/en-GB.json` | **(a)** locale from region (`en-US` strings file) |
| `geometry/labels.py` | engraving text in km | **(a)** units; base engraving carries both (0b) |

### Providers

| Provider | What it assumes | Needs |
|---|---|---|
| `providers/elevation.py` | `_is_uk_bbox`, `_is_scotland_bbox`, `_is_england_bbox` (lat/lon boxes); OSGB grid refs and 1° grid rotation; Scottish LiDAR first, then Copernicus, then SRTM | **(b)** USGS 3DEP 1 m (primary), NYS 1 m (cross-check), Copernicus (fill). Replace the bbox tests with the region's chain |
| `providers/lidar.py` | `srsp-open-data` bucket, OS 100 km letters, programme credits | **(c)** stays GB; US equivalent is a new `usgs_3dep.py` |
| `providers/canopy.py` | CHM = Scottish DSM − DTM, written in **EPSG:27700**; Meta/WRI fallback reprojected to 27700 | **(a)** output in region CRS; **(b)** 3DEP point clouds (EPT) for the US DSM; Meta/WRI fallback is global already |
| `providers/woodland.py` | NFI Scotland 2025 and Native Woodland Survey of Scotland, `outSR: 27700` | **(b)** NLCD land cover + tree canopy cover (30 m); OSM trees unchanged |
| `providers/subsurface.py` | BGS 50k WMS, BritPits, coal mine plans, borehole index, `council_tokens(local_authority)` | **(b)** NYS Museum 1:250k bedrock, USGS GeMS surficial; DEC wells and mines. Walls captioned 1:250,000 |
| `providers/water_supply.py` | Scottish Water supply catchments, BNG | **(b)** 3DHP (or NHDPlus HR) catchments; public-water source areas **excluded** (brief) |
| `providers/surface_water.py` | SEPA flood map v3.0, MODELLED, BNG cells | **(b)** FEMA NFHL as **REGULATORY**, a new evidence class |
| `providers/spri.py` | SEPA SPRI workbooks, BNG sanity box for Scotland (l.110), SEPA permits | **(b)** EPA TRI (REPORTED), GHGRP (REPORTED) |
| `providers/naei.py` | NAEI 1 km BNG grid, origin (−50 000, −50 000), OS credit | **(b)** EPA NEI at facility and county level, **not gridded** (brief) |
| `providers/arcgis.py` | default `in_sr`/`out_sr` 27700; `bng_envelope` | **(a)** envelope in the region CRS (or 4326); the client itself is general and reusable for DEC/FEMA/3DHP |
| `providers/xlsx.py`, `downloads.py` | docstrings name SEPA/NAEI | **(c)** general utilities |
| `providers/__init__.py`, `roads.py`, `buildings.py`, `water.py`, `features.py` | Overpass with lat/lon bboxes, 3 mirrors | **(c)** region-neutral |
| `providers/coastline.py` | GSHHG then OSM | **(c)**; the Great Lakes are lakes in OSM, not sea (check at Tonawanda: Niagara River) |
| `context.py` | Copernicus 30 m + Overpass apron | **(c)** region-neutral, as the brief expects |

### Browser app

| Where | What it assumes | Needs |
|---|---|---|
| `web/js/picker.js` l.9, l.87–88 | start view `[56.0, −3.8]` z9; Nominatim `countrycodes=gb`; `Accept-Language: en-GB` | **(a)** region start view and country code |
| `web/js/data/elevation.js` | bundles carry `elevation.lidar`; label `Scottish Government LiDAR (OGL v3)` hard-coded (l.38) | **(a)** label from the bundle's own attribution |
| `web/js/data/imagery.js` | EOX drape; comment on Scottish latitudes | **(a)**; US NAIP is baked into the bundle in Python, never fetched by the browser (brief) |
| `web/js/scene/caption.js` l.13, `app.js` l.246 | dates `toLocaleDateString('en-GB')` | **(a)** `2 December 2026` (GB) / `December 2, 2026` (US) |
| `web/js/scene/scalebar.js` | metric labels only | **(a)** both units on US sites (0b) |
| `web/js/app.js` l.171 | red-line caption "<x> Council's public-access map … contains OS data © Crown copyright" | **(a)** caption by `red_line.kind` and region; never "application boundary" for parcels or remediation sites (Stage 2) |
| `web/js/app.js` l.181 | site area in `ha` | **(a)** acres first on US sites |
| `web/js/app.js` l.583 | bbox shown as `…°N, …°W` with `Math.abs` | **(c)** correct for NY; wrong east of Greenwich (already true for Scotland's east coast sites: check) |
| `web/js/scene/datacentre-math.js` l.161–163 | OS credit on every data-centre caption; `en-GB` number format | **(a)** credit by region; heights in feet labelled "converted" |
| `web/js/scene/pollution-pins*.js`, `legend.js` l.49, l.115, `export/pollution.js` | REPORTED means "by operators to SEPA"; SPRI thresholds; SEPA permit matching | **(a)** wording from the bundle's source block; **(b)** TRI |
| `web/js/scene/emissions-drape*.js` | NAEI 1 km cells on the BNG grid | **(c)** stays GB; NEI is not gridded |
| `web/js/scene/water-supply*.js`, `surface-water*.js`, `export/water.js` | Scottish Water and SEPA wording | **(a)** wording from the bundle; FEMA layer adds REGULATORY |
| `web/js/scene/geology.js`, `export/walls.js`, `studio.js`, `subsurface-info.js` | BGS 50k, NC notice | **(a)** scale and credit from the bundle; NC notice only where a source needs it |
| `web/js/i18n.js`, `web/index.html`, `web/viewer.html` | `lang="en-GB"` | **(a)** strings file per region locale; page `lang` follows the site |
| `web/js/export/threemf.js` l.33 | `xml:lang="en-GB"` | as the Python 3MF: keep for GB |

### Tools

| Tool | What it assumes | Needs |
|---|---|---|
| `tools/georef_drawing.py` | drawings fitted in EPSG:27700 to council red lines by ICP | **(a)** + Stage 2d: State Plane (EPSG:2260–2263, US survey feet), engineering scales in feet, fit to printed grid ticks first |
| `tools/fetch_council_boundaries.py` | Idox WFS, 27700, hectares | **(c)** Scotland only |
| `tools/import_aprs_map.py` | APRS map of Scottish sites | **(c)** Scotland only; US register is Stage 1 |
| `tools/shoot.mjs`, `palette_check.mjs` | none found | **(c)** |

### Tests

`pipeline/tests/test_sites.py`, `test_lidar.py`, `test_water.py`, `test_pollution.py`,
`test_datacentre.py`, `test_trees.py`, `test_provenance.py` and the web tests use
Scottish fixtures. **(c)** for Scotland: they stay byte-identical and are the regression
guard. US fixtures are added alongside, never in place of them.

## 0b. Proposed region abstraction

1. **Site field.** `region` (ISO 3166-2: `GB-SCT`, `US-NY`), defaulting to `GB-SCT`
   when absent, so every existing site file validates and builds unchanged.
2. **One module per region**, `pipeline/hyperscale_landscapes/regions/`:

   ```python
   # regions/__init__.py
   def get(code: str | None) -> Region     # None -> GB-SCT
   def for_bbox(bb) -> Region              # custom areas: by centroid; else a "global" region

   @dataclass(frozen=True)
   class Region:
       code: str                     # "GB-SCT"
       working_crs: Callable[[lon, lat], int]   # GB: 27700; US-NY: 6346 west of 78°W, else 6347
       elevation: tuple[str, ...]    # provider chain, e.g. ("usgs3dep", "nys_dem", "copernicus")
       imagery: str | None           # "eox" | "naip"
       geology: str | None           # "bgs50k" | "nysm250k"
       water: tuple[str, ...]        # ("scottish_water", "sepa_flood") | ("3dhp", "fema_nfhl")
       pollution: tuple[str, ...]    # ("spri", "naei") | ("tri", "ghgrp", "nei")
       residues: tuple[str, ...]     # BritPits/OSM | DEC mines, wells, remediation sites
       woodland: tuple[str, ...]     # NFI + NWSS | NLCD + tree canopy cover
       receptors: tuple[str, ...]    # OSM | OSM + NCES schools + DAC tracts
       attribution: dict             # templates by source key
       units: Units                  # display: ("m", "ha", "km") | ("ft", "acre", "mi") first, metric in brackets
       date_format: str              # "2 December 2026" | "December 2, 2026"
       locale: str                   # "en-GB" | "en-US"
   regions/gb_sct.py, regions/us_ny.py, regions/_global.py
   ```

   `gb_sct.py` declares exactly what the code does today; the Scotland parity tests
   are what prove the refactor changed nothing.
3. **Providers chosen by region, not by `if scotland:`.** `elevation.fetch` takes the
   chain from the region; `_is_scotland_bbox` survives only inside
   `regions.for_bbox` for custom areas. `bake.add_sections` asks the region which
   sections exist; a section the region lacks is omitted, and the browser already
   treats missing sections as "layer not available".
4. **Working CRS.** US sites: the UTM zone of the site centroid on NAD83(2011):
   EPSG:6346 (17N) west of 78°W, EPSG:6347 (18N) east of it. Tonawanda Coke
   (78.93°W) is 17N; the other four are 18N. Storage stays WGS84. Every manifest and
   bundle records `working_crs`. DEC remediation boundaries arrive in EPSG:26918
   (UTM 18N, NAD83) statewide, even west of 78°W: the provider reprojects them and
   records the source CRS.
5. **Units.** Model and print stay metric (mm, m). US captions and labels give feet
   and acres first with metres and hectares in brackets (`420 ft (128 m)`,
   `180 acres (73 ha)`); the scale card and base engraving carry both. A region
   setting, not a user toggle. GB is unchanged.
6. **Locale.** Dates and number formats from `region.locale`; `data/i18n/en-US.json`
   for US-only wording (e.g. "REGULATORY").

Order of work (Stage 3): introduce `regions/` with `gb_sct` only and prove the
Scottish outputs byte-identical (3MF hashes; parity and offline-build tests); then add
`us_ny` providers one at a time.

## 0d. Boundary test on the first five sites (3 December 2026)

**Method.** Census TIGERweb `AIANNHA` MapServer, current layers 2 (Federal American
Indian Reservations), 3 (Off-Reservation Trust Lands) and 4 (State American Indian
Reservations), queried within 60 km of each pin. Model extent 3.2 × 1.6 km centred
on the pin, plus the 1.6 km apron (6.4 × 4.8 km), in UTM NAD83 (EPSG:26917/26918).
**Pins are provisional**: OSM/Nominatim positions of the named plant or address, not
site records (Stage 1 replaces them). Script and raw responses are in the session
scratchpad, not the repo; I will add the test as code with the schema in Stage 2a.

| Site | Pin (provisional) | Nearest boundary (TIGER name, layer) | Distance from model | Extent + apron crosses? | Proposed tier |
|---|---|---|---|---|---|
| `massena` | Alcoa St Lawrence smelter, 44.9816, −74.7511 (the data-centre plot is not yet located) | St. Regis Mohawk Reservation (federal AIR) | **421 m** | **Yes: 464 ha of the reservation lies inside the extent** | **A (forced by the test)** |
| `cayuga-lansing` | Cayuga Power Plant, Milliken Station Rd, 42.6021, −76.6355 | Onondaga Nation Reservation (federal AIR) | 49.0 km | no | **C** (JC's assessment stands) |
| `lysander` | 2200 Hencle Blvd, 43.1849, −76.3512 | Onondaga Nation Reservation | 26.1 km | no | **C, or B** if the Onondaga Nation's own published land-rights material names this land (to check; Q4) |
| `tonawanda-coke` | Tonawanda Coke, 42.9823, −78.9262 | Tuscarora Nation Reservation | 17.0 km (Tonawanda Reservation 34.9 km) | no | **C, or B** if the Seneca Nation's own published words name the Niagara River islands claim as current (to check; Q5) |
| `ilion-remington` | Remington Arms, 43.0136, −75.0337 | Oneida Indian Nation Reservation | 31.3 km | no | **C** (Mohawk Valley; check Oneida and Mohawk published statements; Q6) |

Notes:

- **Massena.** The reservation is 421 m from the 3.2 × 1.6 km model and well inside
  the apron, so even a pin moved 2 km west would still cross. Under the rule this is
  Tier A: dev build only, `DEV_ONLY` until `contact_status = agreed`. Massena leaves
  the public first batch; **JC to choose the replacement** (the brief names
  `kenwood-albany` or another from the register). The 6.4 km St. Regis Mohawk
  Off-Reservation Trust Land is outside the extent.
- **Naming.** TIGER labels the reservation "St. Regis Mohawk Reservation". Rule 1
  requires the Nation's own name on the line (e.g. Akwesasne / Saint Regis Mohawk
  Tribe). Which name to print is JC's call (Q2).
- **Cayuga.** No Cayuga land appears in TIGER's current layers within 60 km. If the
  Cayuga Nation holds land in trust near Seneca Falls or Union Springs that TIGER does
  not yet show, it would be a Nation-published boundary under the rule and should be
  tested too (Q3).
- **Town of Tonawanda.** Every caption must say "Town of Tonawanda, Erie County"; the
  Tonawanda Reservation is 34.9 km away and unconnected.
- STAMP was not tested, fetched or modelled.

## Questions for JC

1. **0c**: is the draft "Planning records and drawings: United States" section in
   `DATA_LICENCES.md` right as a basis, and may code start to depend on it? (Stage 2b
   red lines and 2d drawings wait on this.)
2. **Massena** is Tier A by the test. Which site replaces it in the first batch
   (`kenwood-albany`, or another from the Stage 1 register)? And for the dev build,
   which name goes on the boundary line?
3. **Cayuga**: test against Cayuga Nation trust land as well as TIGER, if the Nation
   publishes a boundary for it?
4. **Lysander**: B or C? B only if the Onondaga Nation's own published statement on
   its land rights action names the land round Baldwinsville; I have not read that
   statement yet and will quote it in Stage 1 if it exists.
5. **Tonawanda Coke**: B or C? The site faces Grand Island across the Niagara River;
   whether the Seneca Nation's islands claim counts as land "the Nation itself
   publicly names as claimed" is a judgement for you. I will find the Nation's own
   words in Stage 1.
6. **Ilion**: C proposed; confirm, after Stage 1 has the Oneida and Mohawk sources.
7. **Working CRS**: UTM by centroid (6346/6347) as briefed, or one CRS for the state
   (e.g. 6347 for all, accepting distortion at Tonawanda)? I recommend by centroid.
8. **3MF language tag**: US files written with `xml:lang="en-US"`? (GB files stay
   `en-GB`; no Scottish byte changes either way.)
9. **Branch**: work continues on `us-ny`, one commit per stage or feature, nothing
   pushed until you say. Should this Stage 0 commit include the brief itself
   (`docs/claude-code-prompt-us-ny.md`, currently untracked)?
