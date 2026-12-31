# Run record: Backburn Nightly 0.1 (rejected)

> **Do not use these numbers.** An independent review on 2026-12-31 reproduced them and rejected the version before release. The forecast started at the time of the map, and 245 of the 247 maps were saved hours later. The method also knew the true time of the next map, and some of its weather was issued after the start. One test fire had been scored by an older Backburn version. [Version 0.2](run-0.2.md) corrects this and has a new test. The code and data of 0.1 are in the Git tag `v0.1.0-rejected`.

Written 2026-12-31, before the 2025 test fires were scored. `benchmark/lock.json` holds the hashes of the data, code and model, and the thresholds.

## The job

A person who follows a wildfire has tonight's mapped perimeter and a weather forecast. They want to know which ground around the fire is most likely to be inside the next map, about a day later. By hand, they look at the distance to the edge, or repeat yesterday's growth.

## The data

Every version of every perimeter in the NIFC Operational Data Archives, 2022 to 2025. The rules were set before anyone measured growth:

- The perimeter was mapped (infrared, GPS, image interpretation or mixed methods) and is at least 100 acres, in the 48 connected states.
- It is the first version saved, from 2 hours before to 18 hours after the map time.
- The next map is 18 to 30 hours later, the one nearest to 24 hours. Pairs stay in whether or not the fire grew.
- At most 6 pairs for each fire, spread over its life. A pair is dropped if the next map covers less than 80% of tonight's burned area.

That gives 1,197 pairs from 372 fires. The 297 fires of 2022 to 2024 are for development. The 75 fires of 2025 are the test. 2025 fires that earlier Backburn versions had used were left out.

Weather in the test is the HRRR forecast that was issued about a day before each hour, from the Open-Meteo archive, so a real user could have had it. Three pairs of 2024 and 2025 have no archived forecast and use the later analysis. Weather for the training fires is the later analysis, because the forecast archive starts in 2024.

## Known limits of the data

- Fires that crews map every day are the larger and more active ones. For a fire that is quiet or no longer mapped, the forecast is too high.
- A map shows what a crew saw at one moment. Some growth in the data is a better map of ground that had burned earlier.
- 13 fires were in the archive under two spellings of one ID. They were merged before this run.

## Claims and pass bars

1. **Better order than distance alone.** Passes if average precision of `nightly` minus `distance` is above zero with its whole 95% interval (whole fires resampled, 2025 test).
2. **The percentages mean what they say.** Passes if, in each band from 1% to 20% (1 to 2, 2 to 5, 5 to 10, 10 to 20), the share that burned is between half and twice the average forecast.
3. **No claim against "no change" as a yes or no map.** Most fires barely grow in a day, so the map that repeats tonight's edge has the higher total Dice in cross-validation (0.908 and 0.832). The test reports both.
4. The comparison with `repeat yesterday` is reported either way. It counts as better only if the whole interval is above zero.

The test is scored once. The result goes in this record, good or bad.

## Result

Scored once on 2026-12-31, after the commit that holds the lock. `benchmark/test-result.json` has every number.

| Method | Average precision | Growth Dice | Total Dice |
| --- | ---: | ---: | ---: |
| No change | | 0 | **0.906** |
| Repeat yesterday | 0.092 | 0.248 | 0.787 |
| Distance | 0.109 | **0.268** | 0.841 |
| Distance and fire | 0.123 | 0.249 | 0.851 |
| **Nightly** | **0.133** | 0.224 | 0.777 |
| Nightly and dryness | 0.131 | 0.247 | 0.773 |

1. **Better order than distance alone: fails.** The difference in average precision is +0.025, 95% interval -0.005 to +0.064. On 75 fires there is no measurable difference.
2. **The percentages mean what they say: passes.** In the four bands from 1% to 20% the share that burned was 0.7 to 0.8 of the average forecast. The forecast runs a little high.
3. **Against "no change":** as a yes or no map, tonight's edge has the higher total Dice, as expected.
4. **Against "repeat yesterday":** average precision is higher by 0.042, interval +0.002 to +0.067. Growth Dice shows no measurable difference.

Nightly has a lower total Dice than distance alone when both become yes or no maps (-0.064, interval -0.093 to -0.033). Use it for its percentages. Do not turn it into one line on a map.

Dryness data from gridMET adds nothing measurable to average precision, so the tool does not need it. The forecast weather is as good as the later analysis for average precision.
