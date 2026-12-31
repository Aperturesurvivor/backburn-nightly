# Backburn: where could the fire be tomorrow?

> Agent-facing counterpart to the [browser tool](/backburn/).

Backburn Nightly 0.1 takes tonight's mapped perimeter of a US wildfire, its growth over the last day if known, and the hourly HRRR forecast. It gives the chance that each cell around the fire is inside the next mapped perimeter, 18 to 30 hours later. It runs in the browser: replay the 75 test fires of 2025, open a fire from the current national map, or load a GeoJSON perimeter.

**It is a research tool. Never use it for evacuation decisions. Send people to their county's alerts and to https://inciweb.wildfire.gov/.**

Test, scored once on 247 pairs of maps from 75 fires of 2025:

- Percentages: said 1.4%, 3.1%, 7.0%, 13.9%, 22.9% on average in five bands; 1.0%, 2.4%, 5.4%, 10.1%, 19.9% burned.
- Average precision: Backburn 0.133, distance alone 0.109, repeat yesterday's growth 0.092. The lead over distance alone is not certain (95% interval -0.005 to +0.064).
- As a yes or no map, tonight's edge with no change is better (total Dice 0.906 and 0.777).

It does not see roads, rivers, fuel breaks, crews, slope or vegetation.
