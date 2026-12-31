# Run record: Backburn Nightly 0.2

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

Not scored yet.
