# Backburn Nightly

Give it a mapped perimeter of a US wildfire. It gives you the chance that each patch of ground around the fire is inside a later mapped perimeter, about a day on.

> **Do not use this for evacuation decisions.** It is a research tool. If you are near a fire, follow your county's alerts and orders. Ground without a forecast is not safe ground.

```
pip install .
backburn-nightly tonight.geojson --growth 1200 --out forecast.geojson
```

`tonight.geojson` is a perimeter in longitude and latitude. `--growth` is the recent growth in acres per day. Give it if you can. `--mapped` is the time of the map with its time zone, such as `2026-08-01T21:30-07:00`, if it is not now. It must be in the last 24 hours. The forecast covers the 24 hours after that time. The wind and humidity forecast comes from Open-Meteo, with no key ([free for non-commercial use](https://open-meteo.com/en/terms)). The output opens in QGIS, ArcGIS or geojson.io. The file holds the cells with a `chance` of 0.01 or more.

In Python:

```python
import json
from backburn_nightly import forecast, to_geojson

from datetime import datetime, timezone

mapped = datetime.now(timezone.utc)  # when the perimeter was mapped, in the last 24 hours
grid, burned, chance = forecast(json.load(open("tonight.geojson")), growth_acres=1200, mapped=mapped)
json.dump(to_geojson(grid, burned, chance, mapped=mapped, growth_acres_per_day=1200), open("forecast.geojson", "w"))
```

`demo/web/` holds the same method as a web page: replay the 124 test fires, open a recent NIFC perimeter, or load a file. It needs a host for the files, and it calls Open-Meteo, USGS and NIFC from the browser. `demo/web/pack.sh` copies it into a website that wraps `page.html`. `demo/web/check_page.py` tests it in a browser.

## How good is it?

Learned from 390 fires of 2022 to 2025. Tested on 414 pairs of maps from 124 other fires of 2026. The main tests and pass bars were committed before the first recorded score ([run record](docs/run-0.2.md)). The second map of a pair is the eligible one nearest to 24 hours later, between 18 and 30.

The edges of the bands are approximate.

| It said | Average forecast | Share inside the later map |
| --- | ---: | ---: |
| 1 to 2% | 1.4% | 1.7% |
| 2 to 5% | 3.1% | 4.7% |
| 5 to 10% | 6.9% | 9.3% |
| 10 to 20% | 13.9% | 17.1% |
| 20% or more | 22.1% | 26.1% |

| Method | Pooled average precision | Growth Dice | Total Dice |
| --- | ---: | ---: | ---: |
| No change | | 0 | **0.909** |
| Distance to the fire only | 0.114 | 0.188 | 0.850 |
| Repeat the last growth | 0.132 | 0.181 | 0.850 |
| **Backburn Nightly** | 0.168 | **0.210** | 0.845 |
| Distance and size-adjusted growth, fitted | **0.182** | 0.172 | 0.877 |

Pooled average precision is one ranking of all cells outside the starting maps. Each cell is weighted by one over the number of map pairs of its fire, so that a fire with many maps does not dominate. Growth Dice is for the 236 pairs with at least 5 added cells and additions of at least 3% of the starting count. The Dice scores use cutoffs that were locked before the test.

- **Better than distance alone.** The lead is +0.054, 95% interval +0.019 to +0.090. This was the main test, and it passed.
- **No measurable difference from distance with size-adjusted growth** (-0.014, interval -0.047 to +0.020). That rule has no weather. It uses the last growth divided by four times the square root of the fire's area.
- Inside single maps, Backburn leads both of those rules by 0.014 on average (interval +0.009 to +0.020, 360 maps from 116 fires, measured after the test).
- **The percentages passed the bar (half to twice), and they were too low.** The real shares were 1.2 to 1.5 times the forecast. These are averages. One fire can be very different.
- **It can miss.** 10% of the ground added inside the test grids was where it said under 1%. In those 236 pairs, the expected area was 0.8 times the added area in the middle case, and 0.4 to 1.8 times in the middle half (`benchmark/describe.py`).
- As a yes or no map at the locked cutoffs, a copy of the starting map had the highest total Dice.

## What it does not know

- Roads, rivers, fuel breaks, crews, slope, vegetation and spot fires.
- When ground burned. A later map can add ground that burned earlier, or correct a mistake.
- Quiet fires, old maps and places outside the 48 connected states. It learned from fires with two maps 18 to 30 hours apart, and nothing else was tested.
- The exact public time of its test inputs. The test uses the save times that NIFC records and archived weather forecasts. We cannot prove the minute when each one was public.

Independent reviews rejected [0.1](docs/run-0.1.md) and the first versions of 0.2 before release. The scores of 0.2 did not change. Its page, its input checks and its claims did.

## The benchmark

1,694 pairs of mapped perimeters from 514 fires, 2022 to 2026, with 24 hours of weather and the recorded save time of the first map, in 1.5 MB. Another 35 pairs are marked, because the second map covers under 80% of the first. Beat it:

```
pip install -e . -r benchmark/requirements.txt
python benchmark/bench.py cv      # 5 folds on the 2022 to 2025 fires, about 80 seconds
python benchmark/bench.py test    # repeats the 2026 result and compares it with the saved one
```

`benchmark/data/pairs.json` describes each pair, with the row numbers of its source. `masks.npz` holds both maps as packed 128 x 128 grids, and `weather.npz` the 24 hours of weather. `benchmark/build.py` made these files. The public sources change, so a new download can differ. Its comments say that every input was public at the forecast time. That is too strong, and the file is locked with the test, so the correction is in the run record. The weather of 2022 and 2023 is a stitched series of short HRRR forecasts and is used only for training. Four test rows and one row behind a growth rate have the NIFC flag "Cooperators". NIFC serves them on its public layer. The 2026 fires are now public here, so a new method that is tuned on them needs newer fires for a clean test.

## Credit

Josiah Wilson came up with this project and directed it. Claude Code wrote the code and ran the tests. Data sources are in [NOTICE](NOTICE). Apache-2.0.
