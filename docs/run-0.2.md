# Run record: Backburn Nightly 0.2

> **Correction, 2026-12-31, after the independent reviews.** The locked scores below were reproduced. Some words are too strong, and they stay here because they were written before the test:
> - "Uses only what existed then" and "at most 0.5% of the test hours": we have recorded save times and the start times of weather runs. Public times are not on record. The delay of each weather run is unknown.
> - "The next map" is the eligible map nearest to 24 hours later, from 18 to 30. Other maps can come first. The middle time from the save to that map was 18.2 hours.
> - "Does as well" and "adds nothing measurable" mean only that this test found no difference. It does not prove that the methods are equal.
> - The last growth comes from a map 12 to 60 hours earlier.
> - "One saved version for each fire and day" is wrong. The test layer has more than one saved version for some fires and days (29 cases in the test starts).
> - "The later analysis" for 2022 and 2023 is a stitched series of short HRRR forecasts.
> - "Distance and growth" uses the last growth divided by four times the square root of the fire's area, so it does use the size of the fire.
> - "Pairs that grew by 3% or more" means pairs with at least 5 added cells and additions of at least 3% of the starting count (236 pairs).
> - "Burned" in the files that are locked, and in what they print, means "inside the later map". The maps do not show when ground burned.
> - Average precision is pooled: one ranking of all cells outside the starting maps. Each cell is weighted by one over the number of map pairs of its fire. The edges of the percentage bands are approximate.

Written 2026-12-31, before any growth on the 2026 test fires was measured. `benchmark/lock.json` holds the hashes of the data, code and model, and the thresholds.

## The job

A person who follows a wildfire has the newest mapped perimeter and a weather forecast. They want to know which ground around the fire is most likely to be inside the next map. By hand, they look at the distance to the edge, or repeat the last growth.

## The forecast

- It is made at the moment when tonight's map is **saved** in the national system. In the middle case that is 6 hours after the map time (2026).
- It uses only what existed then: the map, the growth since a map that was saved earlier, and weather forecasts from runs that started before the map time.
- It covers the 24 hours after the map time, always. It is scored on the map nearest to 24 hours later, from 18 to 30. The method is never told that time.
- What it forecasts is the next **mapped** perimeter. Some new area on a map is ground that burned earlier and was mapped late.

## The data

`benchmark/build.py` downloads everything and holds the rules. `benchmark/data/counts.json` has the count of every pair that was left out.

| | Years | Pairs | Fires |
| --- | --- | ---: | ---: |
| Development | 2022 to 2025 | 1,280 | 390 |
| Test | 2026 | 414 | 124 |

- Development comes from the NIFC Operational Data Archives, which keep every saved version. The archive for 2026 is not out yet, so the test comes from the NIFC daily perimeter layer, which keeps one saved version for each fire and day.
- No fire is in both. No Backburn version was trained or scored on a 2026 fire before this run.
- Weather for 2024 to 2026 is the archived HRRR forecast: each hour comes from a run at least 24 hours older. For 2022 and 2023 no such archive exists, so those training fires use the later analysis.
- 35 pairs (31 in development, 4 in the test) have a next map that covers less than 80% of tonight's cells. The two maps contradict each other. They are left out of the main score, and the test is also reported with them.

## Known limits

- Fires that crews map every day are the larger and more active ones. For a quiet fire or an old map, the forecast is probably too high.
- A pair needs a next map 18 to 30 hours later. Whether a crew makes one can depend on how the fire behaves.
- A weather run needs about 2 hours to come out. When a map was saved within minutes, the last hour of its weather may come from a run that was not out yet. That is at most 0.5% of the test hours.
- The model form, the weather terms and the limit on chances above 20% were chosen while the 2022 to 2024 fires were in use, and the 2025 fires were seen in the rejected 0.1 test. Both are development data now.

## Cross-validation on the development fires

| Method | Average precision | Growth Dice | Total Dice |
| --- | ---: | ---: | ---: |
| No change | | 0 | 0.904 |
| Repeat yesterday | 0.091 | 0.193 | 0.840 |
| Distance | 0.097 | 0.231 | 0.830 |
| Distance and growth | 0.135 | 0.169 | 0.867 |
| Distance and fire | 0.136 | 0.209 | 0.852 |
| Nightly | 0.152 | 0.217 | 0.830 |

## Claims and pass bars

1. **Better order than distance alone.** Passes if average precision of `nightly` minus `distance` is above zero with its whole 95% interval (whole fires resampled, 2026 test).
2. **The percentages hold.** Passes if, in each of the five bands from 1% up (1 to 2, 2 to 5, 5 to 10, 10 to 20, 20 and more), the share that was inside the next map is between half and twice the average forecast.
3. `nightly` against `distance+growth`, `distance+fire` and `repeat yesterday` is reported either way. It counts as better only if the whole interval of average precision is above zero. `distance+growth` came from the independent review of 0.1 as the strongest simple rule.
4. **No claim against "no change" as a yes or no map.** Most fires barely grow in a day, so tonight's edge has the higher total Dice in cross-validation.

The test is scored once. The result goes in this record, good or bad.

## Result

Scored once on 2026-12-31, after the commit that holds the lock (`8e2d666`). `benchmark/test-result.json` has the locked scores.

| Method | Average precision | Growth Dice | Total Dice |
| --- | ---: | ---: | ---: |
| No change | | 0 | **0.909** |
| Repeat yesterday | 0.132 | 0.181 | 0.850 |
| Distance | 0.114 | 0.188 | 0.850 |
| Distance and growth | **0.182** | 0.172 | 0.877 |
| Distance and fire | 0.181 | 0.197 | 0.868 |
| **Nightly** | 0.168 | **0.210** | 0.845 |

| It said | Average forecast | Share inside the next map | 95% interval |
| --- | ---: | ---: | ---: |
| 1 to 2% | 1.4% | 1.7% | 1.1 to 2.6% |
| 2 to 5% | 3.1% | 4.7% | 3.1 to 6.8% |
| 5 to 10% | 6.9% | 9.3% | 7.0 to 12.2% |
| 10 to 20% | 13.9% | 17.1% | 13.4 to 21.3% |
| 20% or more | 22.1% | 26.1% | 19.2 to 33.4% |

1. **Better order than distance alone: passes.** Average precision is higher by 0.054, 95% interval +0.019 to +0.090. With the 4 contradicting pairs added it is +0.053, interval +0.021 to +0.087.
2. **The percentages hold: passes.** The share inside the next map was 1.2 to 1.5 times the average forecast. In 2026 the forecast was a little low in every band from 1% up.
3. **The simplest rule with growth: no measurable difference.** `distance+growth` has no weather. Its growth is adjusted for the size of the fire. Its average precision is 0.182, and the difference (-0.014, interval -0.047 to +0.020) is not measurable. `nightly` has a higher growth Dice (+0.038, interval +0.009 to +0.067) and a lower total Dice (-0.032, interval -0.046 to -0.019).
4. Against `repeat yesterday`, average precision is +0.035, interval -0.016 to +0.083: no measurable difference.
5. As a yes or no map, tonight's edge has the highest total Dice, as expected.

6. Misses (`benchmark/describe.py`, written after the test, nothing fitted): 10% of the new ground inside the grids was where the forecast said under 1%. In the 236 pairs with at least 5 added cells and additions of at least 3%, the expected new area was 0.79 of the real one in the middle case, and 0.41 to 1.79 in the middle half.

## What this means

Distance with the last growth, turned into a percentage, is already a strong method. Distance alone gives a worse order over all fires. Inside a single map, Backburn is a little better than the rules that only use distance (+0.014, interval +0.009 to +0.020, 116 fires with growth, measured after the test).

## After the independent review

A second independent review on 2026-12-31 reproduced the locked scores. It asked for a smaller claim and for repairs. Versions 0.2.1 to 0.2.5 have the repairs, after more reviews. The method, the model, the data and the scores did not change, and the lock still holds.

- **"Existed then" is weaker than it sounds.** The record above says that the forecast uses only what existed when the map was saved. That rests on the save times in the NIFC layer and on the start times of the weather runs. The review found no scored pair with a later shape. It did find rows of the layer, outside the test, where a shape did not match its save time, and NIFC says that a map can take up to 15 minutes to appear. So the exact public time of each input is not proven. Two test maps were saved about 90 minutes after their last weather run started. Without those two fires the lead over distance alone is +0.058.
- **The score mixes fires.** Average precision over all fires also compares cells of different maps. Inside single maps the mean lead over distance is +0.014.
- **Other maps can lie between the two.** The next map is the one nearest to 24 hours. At least 89 test pairs have another map between.
- **The grid cuts some fires.** Three next maps reach past the grid, with about 8,260 hectares outside it. Those hectares are not scored.
- **No operational model was compared.** We have no archived forecasts of the tools that fire agencies use. No neural network was scored on this test. In an earlier study on 296 fires of 2022 to 2024 (one seed, five folds, the older forecast rule of 0.1), no network beat a small formula like this one on average precision. The two main networks learned badly, so this is weak evidence about networks in general. A physics model of spread had a better growth Dice there (0.266 and 0.198) and a much lower average precision (0.065 and 0.154).
