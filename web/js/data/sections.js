// Which of a site bundle's screen sections the app draws (US-NY brief,
// Stage 4). Scotland's water and pollution sections are drawn; a New York
// bundle's hydrography is baked but not yet drawn. Its TRI, NEI and EIA-860
// facilities and DEC records are drawn in the tool as record pins
// (scene/record-pins-math.js), but are left out of the downloads and the
// offline viewer, so they are not listed here.
// The Python build applies the same rule (export/viewer.py screen_sections);
// pipeline/tests/test_build_offline.py checks the two agree on every bundle.

export const scotWater = b => (b?.water?.supply_catchments || b?.water?.surface_water ? b.water : null);
export const scotPollution = b => (b?.pollution?.spri || b?.pollution?.naei ? b.pollution : null);

// The sections packed for the offline viewer, in order.
export function screenSections(b) {
  if (!b) return [];
  return [b.props && 'props', b.subsurface && 'subsurface', scotWater(b) && 'water', scotPollution(b) && 'pollution',
    b.context && 'context'].filter(Boolean);
}
