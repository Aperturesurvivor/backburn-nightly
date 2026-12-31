"""Writes the data of the web page from the benchmark: every test fire with its maps, weather and exact cells, and the fitted model.

python demo/export.py    needs `requests`, `shapely` and the shapes that benchmark/build.py leaves in benchmark/.cache
"""
import base64
import json
import shutil
from pathlib import Path

import numpy as np
import requests
from shapely.geometry import Point, shape

ROOT = Path(__file__).parent.parent
CACHE, OUT = ROOT / "benchmark/.cache", ROOT / "demo/web/data"


def states():
    f = CACHE / "states.json"
    if not f.exists():
        f.write_text(requests.get("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/0/query", timeout=90, params=dict(
            where="1=1", outFields="STUSAB", outSR=4326, maxAllowableOffset=0.01, geometryPrecision=3, f="geojson")).text)
    return [(x["properties"]["STUSAB"], shape(x["geometry"]).buffer(0)) for x in json.loads(f.read_text())["features"]]


def pack(g, tol):
    """Polygons for drawing. Points are whole numbers of 1/10000 degree, each as the step from the point before it."""
    g, out = g.simplify(tol), []
    for p in getattr(g, "geoms", [g]):
        rings = []
        for r in (p.exterior, *p.interiors) if p.geom_type == "Polygon" else ():
            a = np.round(np.array(r.coords) * 1e4).astype(int)
            a = a[np.r_[True, (np.diff(a, axis=0) != 0).any(1)]]
            if len(a) >= 4:
                rings.append(np.vstack([a[:1], np.diff(a, axis=0)]).ravel().tolist())
            elif not rings:
                break  # an outline that is too small to draw
        if rings:
            out.append(rings)
    return out


P = json.loads((ROOT / "benchmark/data/pairs.json").read_text())
z, W, S, fires = np.load(ROOT / "benchmark/data/masks.npz"), np.load(ROOT / "benchmark/data/weather.npz")["hourly"], states(), {}
tonight, after = z["tonight"], z["next"]
b64 = lambda a: base64.b64encode(a.tobytes()).decode()
for i, p in enumerate(P):
    if p["split"] != "test" or p["disagree"]:
        continue
    g = [shape(json.loads((CACHE / "geom" / f"{p['year']}_{p[k]}.json").read_text())).buffer(0) for k in ("oid0", "oid1")]
    tol = 0.2 * p["cell_m"] / 111000
    w = {n: [None if not np.isfinite(v) else round(float(v), 3) for v in a] for n, a in zip(("speed", "direction", "gust", "temp", "rh", "rain", "hour"), W[i])}
    fires.setdefault(p["fire"], []).append(dict(t0=p["t0"], t1=p["t1"], lat=p["lat"], lon=p["lon"], cell=p["cell_m"], hours=p["hours"], hectares=p["area_ha"], growth=p["growth_ha_day"], weather=w,
                                                cells=b64(tonight[i]), nextCells=b64(after[i]), now=pack(g[0], tol), next=pack(g[1], tol), name=p["name"]))
shutil.rmtree(OUT, ignore_errors=True)
(OUT / "fires").mkdir(parents=True)
index = []
for k, maps in fires.items():
    maps.sort(key=lambda m: m["t0"])
    name, at = maps[-1]["name"], Point(maps[-1]["lon"], maps[-1]["lat"])
    for m in maps:
        del m["name"]
    f = f"2026-{k[:8].lower()}"
    (OUT / "fires" / f"{f}.json").write_text(json.dumps(dict(name=name, maps=maps), separators=(",", ":")))
    index.append(dict(id=f, name=name, state=min(S, key=lambda s: s[1].distance(at))[0], hectares=maps[-1]["hectares"]))
index.sort(key=lambda f: -f["hectares"])
(OUT / "fires.json").write_text(json.dumps(index, separators=(",", ":")))
(OUT / "model.json").write_text(json.dumps(json.loads((ROOT / "src/backburn_nightly/models.json").read_text())["nightly"]))
print(len(index), "fires", sum(f.stat().st_size for f in OUT.rglob("*.json")) // 1024, "KB")
