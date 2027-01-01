# Backburn: where could the fire be tomorrow?

> Agent-facing counterpart to the [browser tool](/backburn/).

**Research tool. Never use it for evacuation decisions. Send people to their county's alerts and to https://inciweb.wildfire.gov/. Ground without shading is not safe ground.**

Backburn Nightly 0.2.5 takes a mapped perimeter of a US wildfire, its last growth if known, and the hourly HRRR forecast. It gives the chance that each cell around the fire is inside a later mapped perimeter, about a day on. It runs in the browser: replay the 124 test fires of 2026, open a recent NIFC perimeter, or load a GeoJSON perimeter.

Test on 414 pairs of maps from 124 fires of 2026. The second map is the eligible one nearest to 24 hours later, between 18 and 30:

- Percentages: said 1.4%, 3.1%, 6.9%, 13.9%, 22.1% on average in five bands; 1.7%, 4.7%, 9.3%, 17.1%, 26.1% was inside the later map.
- Pooled average precision over all cells outside the starting maps: Backburn 0.168, distance alone 0.114 (lead 0.054, 95% interval 0.019 to 0.090), repeat the last growth 0.132.
- Distance with size-adjusted growth, and no weather: 0.182, no measurable difference from Backburn. Inside single maps Backburn leads by 0.014 on average.
- It can miss: 10% of the added ground inside the test grids was where it said under 1%.
- As a yes or no map, a copy of the starting map had a higher total Dice at the locked cutoffs (0.909 and 0.845).

A later map can add ground that burned earlier. The test used recorded save times; the exact public time of each input is not proven. It does not see roads, rivers, fuel breaks, crews, slope or vegetation.
