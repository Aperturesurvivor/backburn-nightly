# Backburn Nightly

Give it tonight's perimeter of a US wildfire. It gives you the chance that each patch of ground around the fire is inside the next mapped perimeter, about 24 hours after that map.

> **Do not use this for evacuation decisions.** It is a research tool. If you are near a fire, follow your county's alerts and orders.

```
pip install .
backburn-nightly tonight.geojson --growth 1200 --out forecast.geojson
```

`tonight.geojson` is a perimeter in longitude and latitude. `--growth` is how many acres the fire grew over the last day. Give it if you can: it is the most useful number after the map itself. `--mapped` is the time of the map, if it is not now. The forecast covers the 24 hours after that time. The wind and humidity forecast comes from Open-Meteo, with no key ([free for non-commercial use](https://open-meteo.com/en/terms)). The output opens in QGIS, ArcGIS or geojson.io. Every cell has a `chance` from 0.01 up.

In Python:

```python
import json
from backburn_nightly import forecast, to_geojson

grid, burned, chance = forecast(json.load(open("tonight.geojson")), growth_acres=1200)
```

`demo/web/` holds the same method as a web page with no server: replay the 124 test fires, open a fire from the current national map, or load a file. `demo/web/pack.sh` copies it into a website that wraps `page.html`.

## How good is it?

Learned from 390 fires of 2022 to 2025. Scored once on 414 pairs of maps from 124 fires of 2026, with the claims and pass bars committed first ([run record](docs/run-0.2.md)). Every map and growth number in the test has a save time before the forecast starts, and every weather run started before the map time. The exact minute when each one became public is not on record.

| It said | Average forecast | Share inside the next map |
| --- | ---: | ---: |
| 1 to 2% | 1.4% | 1.7% |
| 2 to 5% | 3.1% | 4.7% |
| 5 to 10% | 6.9% | 9.3% |
| 10 to 20% | 13.9% | 17.1% |
| 20% or more | 22.1% | 26.1% |

| Method | Average precision | Growth Dice | Total Dice |
| --- | ---: | ---: | ---: |
| No change | | 0 | **0.909** |
| Distance to the fire only | 0.114 | 0.188 | 0.850 |
| Repeat the last growth | 0.132 | 0.181 | 0.850 |
| **Backburn Nightly** | 0.168 | **0.210** | 0.845 |
| Distance and last growth, fitted | **0.182** | 0.172 | 0.877 |

- It orders the ground better than distance alone: +0.054, 95% interval +0.019 to +0.090. That was the main claim, and it passed. Most of this lead is knowing which fires will grow. Inside a single map the lead is small: +0.014, interval +0.009 to +0.020.
- The percentages hold within the bar that was set (half to twice). In 2026 they were a little low.
- **A simpler rule does as well over all fires.** Distance and last growth, with no weather, has no measurable difference in average precision (interval -0.047 to +0.020). Inside a single map Backburn is a little better (+0.014, interval +0.009 to +0.020, measured after the test).
- It can miss. 10% of the new ground inside the test grids was where it said under 1%. In the middle half of the pairs that grew, it expected 0.4 to 1.8 times the real new area (`benchmark/describe.py`).
- If you need one yes or no map, tonight's edge has the highest total Dice of the methods here, at the cutoffs that were locked, because most fires barely move in a day.

Version 0.1 was [rejected by an independent review](docs/run-0.1.md) before release, because its test used information from after the forecast time.

## What it does not see

Roads, rivers, fuel breaks, crews, slope, vegetation and spot fires. It learned from fires that crews map every day, so it is probably too high for a quiet fire or an old map. It covers the 48 connected states. A map can show ground that burned earlier and was mapped late, so "inside the next map" is close to "burned", with exceptions.

## The benchmark

1,694 pairs of mapped perimeters from 514 fires, 2022 to 2026, with the weather forecasts and the time when each map was saved, in 1.5 MB. Another 35 pairs are marked, because their two maps contradict each other. Beat it:

```
pip install -e . -r benchmark/requirements.txt
python benchmark/bench.py cv      # 5 folds on the 2022 to 2025 fires, about 80 seconds
python benchmark/bench.py test    # repeats the 2026 result and compares it with the saved one
```

`benchmark/data/pairs.json` describes each pair, with the row numbers of its source. `masks.npz` holds both maps as packed 128 x 128 grids, and `weather.npz` the 24 hours of weather. `benchmark/build.py` rebuilds all of it from the public sources. The 2026 fires are now public here, so a new method that is tuned on them needs newer fires for a clean test.

## Credit

Josiah Wilson came up with this project and directed it. Claude Code wrote the code and ran the tests. Data sources are in [NOTICE](NOTICE). Apache-2.0.
