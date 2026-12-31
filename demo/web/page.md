# Backburn: where could the fire be tomorrow?

> Agent-facing counterpart to the [browser tool](/backburn/).

Backburn Nightly 0.2.1 takes the newest mapped perimeter of a US wildfire, its growth over the last day if known, and the hourly HRRR forecast. It gives the chance that each cell around the fire is inside the next mapped perimeter, for the 24 hours after the map. It runs in the browser: replay the 124 test fires of 2026, open a fire from the current national map, or load a GeoJSON perimeter.

**It is a research tool. Never use it for evacuation decisions. Send people to their county's alerts and to https://inciweb.wildfire.gov/.**

Test, scored once on 414 pairs of maps from 124 fires of 2026:

- Percentages: said 1.4%, 3.1%, 6.9%, 13.9%, 22.1% on average in five bands; 1.7%, 4.7%, 9.3%, 17.1%, 26.1% was inside the next map.
- Average precision: Backburn 0.168, distance alone 0.114 (lead 0.054, 95% interval 0.019 to 0.090), repeat the last growth 0.132.
- A simpler rule with distance and last growth, and no weather, does as well over all fires (0.182, no measurable difference). Inside a single map Backburn is a little better (+0.014).
- It can miss: 10% of the new ground was where it said under 1%.
- As a yes or no map, tonight's edge with no change is better (total Dice 0.909 and 0.845).

It does not see roads, rivers, fuel breaks, crews, slope or vegetation.
