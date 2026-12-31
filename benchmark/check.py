"""Scores the test again on this machine and compares it with the saved result. bench.py is locked, so this check is a separate file.

Processors and numpy versions round differently in the last digits, and a cell that sits exactly on a band edge can then move.
The check passes when every score is within 0.001 of the saved one.
"""

import json
import tempfile
from pathlib import Path

import bench

saved = json.loads(bench.RESULT.read_text())
bench.RESULT = Path(tempfile.mkdtemp()) / "test-result.json"
bench.test()
new = json.loads(bench.RESULT.read_text())
gaps = {}
for part in ("methods", "compare"):
    for name, row in saved[part].items():
        for k, v in row.items():
            for i, (a, b) in enumerate(zip(*[x if isinstance(x, list) else [x] for x in (v, new[part][name][k])])):
                if a != b:
                    gaps[f"{name}, {k}, {i}"] = (abs(a - b) / (abs(a) if k == "brier" else 1), a, b)
for name, (g, a, b) in sorted(gaps.items(), key=lambda x: -x[1][0]):
    print(f"{name}: saved {a}, here {b}")
worst = max((g for g, *_ in gaps.values()), default=0)
print(f"\n{len(gaps)} numbers differ from the saved result. Largest difference: {worst:.5f}")
assert worst <= 0.001, "this run differs from the saved result by more than 0.001"
