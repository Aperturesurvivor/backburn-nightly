# Backburn Nightly

Give it tonight's perimeter of a US wildfire. It gives you the chance that each patch of ground around the fire is inside the next mapped perimeter, about a day later.

> **Do not use this for evacuation decisions.** It is a research tool. If you are near a fire, follow your county's alerts and orders.

```
pip install .
backburn-nightly tonight.geojson --growth 1200 --out forecast.geojson
```

`tonight.geojson` is a perimeter in longitude and latitude. `--growth` is how many acres the fire grew over the last day; leave it out if you do not know. The wind and humidity forecast comes from Open-Meteo, for the next 24 hours, with no key. The output opens in QGIS, ArcGIS or geojson.io. Every cell has a `chance` from 0.01 up.

In Python:

```python
import json
from backburn_nightly import forecast, to_geojson

grid, burned, chance = forecast(json.load(open("tonight.geojson")), growth_acres=1200)
```

`demo/web/` holds the same method as a web page with no server: replay the 75 test fires, open a fire that burns now, or load a file.

## How good is it?

Learned from 297 fires of 2022 to 2024. Scored once on 247 pairs of maps from 75 fires of 2025, with the claims and pass bars committed first ([run record](docs/run-0.1.md)).

| It said | Average forecast | Share that burned |
| --- | ---: | ---: |
| 1 to 2% | 1.4% | 1.0% |
| 2 to 5% | 3.1% | 2.4% |
| 5 to 10% | 7.0% | 5.4% |
| 10 to 20% | 13.9% | 10.1% |
| 20% or more | 22.9% | 19.9% |

| Method | Average precision | Growth Dice | Total Dice |
| --- | ---: | ---: | ---: |
| No change | | 0 | **0.906** |
| Repeat yesterday's growth | 0.092 | 0.248 | 0.787 |
| Distance to the fire only | 0.109 | **0.268** | 0.841 |
| **Backburn Nightly** | **0.133** | 0.224 | 0.777 |

- The percentages hold, a little too high in every band.
- It orders the ground better than repeating yesterday's growth (+0.042, 95% interval +0.002 to +0.067).
- **It is not measurably better than distance alone** (+0.025, interval -0.005 to +0.064). That was the main claim, and it failed.
- Use the percentages. As a yes or no map, tonight's edge is the better guess, because most fires barely move in a day.

## What it does not see

Roads, rivers, fuel breaks, crews, slope, vegetation and spot fires. It learned from fires that crews mapped every day, so it is too high for a quiet fire or an old map. It covers the 48 connected states, 18 to 30 hours ahead.

## The benchmark

1,197 pairs of mapped perimeters from 372 fires, with the weather that was forecast at the time, in 1.4 MB. Beat it:

```
pip install -e ".[bench]"
python benchmark/bench.py cv      # 5 folds on the 2022 to 2024 fires, about a minute
python benchmark/bench.py test    # repeats the 2025 result and compares it with the saved one
```

`benchmark/data/pairs.json` describes each pair. `masks.npz` holds both maps as packed 128 x 128 grids, and `weather.npz` the hourly forecast (`fcst`) and the later analysis (`hind`). `bench.py` shows how to load them. The 2025 fires are now public, so a new method that is tuned on them needs newer fires for a clean test.

## Credit

Josiah Wilson came up with this project and directed it. Claude Code wrote the code and ran the tests. Data sources are in [NOTICE](NOTICE). Apache-2.0.
