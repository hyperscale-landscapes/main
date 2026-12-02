# Later

Work noted for later, not yet planned or approved. Site-record checks are in
`data/sites/TODO.md`.

## Water (from docs/claude-code-prompt-water.md, Dec 2026)

- **Where drainage goes.** Scottish Water sewer catchments (drainage operational
  areas) and septic-tank works as one layer. Both services are queried during
  `bake --water` but only counted (`water.supply_catchments.extras`); nothing is
  drawn. Their licence status needs the same check as the supply catchments.
- **Mains access.** Scottish Water stopcock density (connected properties)
  against DWQR Private Water Supply Sources (unconnected supplies). Aggregate the
  stopcocks to a density surface; never draw household points.
- **Flow accumulation from the LiDAR DTM**, to compare with the SEPA
  surface-water extents and to catch channels below SEPA's 10 km² river-network
  threshold. Would be MODELLED by this project, so it needs its own method note.
- **Watershed walls.** SEPA baseline confluence inter-catchments
  (`https://map.sepa.org.uk/server/rest/services/Open/Hydrography/MapServer/10`).
- **Surface-water depth, velocity and flow direction.** Not in SEPA's
  `Open/Flood_Maps` REST service (checked 1 Dec 2026); only in the national
  geodatabases. Needs a download, a size budget and a licence check before any
  work. The bundle records this under `water.surface_water.unavailable`.
- **Scottish Water licence.** The supply-catchment licence is still "to verify"
  (data.gov.uk says "Licence: not set"; the ISO metadata says OGL). Confirm with
  Scottish Water before any public release that shows the layer.
- **Draft layer notes.** The "why" text for both water layers in
  `data/layers.json` is marked `why_status: "draft, for JC review"`.
