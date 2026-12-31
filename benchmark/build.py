"""Builds the benchmark data from public sources. Needs `requests`. Downloads go to benchmark/.cache.

python benchmark/build.py    writes data/pairs.json, masks.npz, weather.npz and counts.json

Sources: NIFC Operational Data Archives 2022 to 2025 (every saved version of every perimeter), the NIFC layer
WFIGS_Daily_Perimeters_Public for 2026 (one saved version for each fire and day), and HRRR through Open-Meteo.

The rules, written before any 2026 growth was measured:
  - Mapped perimeters (six methods), 100 acres or more, in the 48 connected states, with a fire ID and a map time.
  - One map for each map time: the first saved version, saved from 2 hours before to 18 hours after the map time.
  - The forecast is made when tonight's map is SAVED. Everything it uses was public by then: the map, the last growth
    (from a map saved before that moment) and a weather forecast that was issued before the map time.
  - The forecast covers the 24 hours after the map time, always. It is scored on the map nearest to 24 hours later, from
    18 to 30. The method is never told which hour that is. Tonight's map was saved before the next one was mapped.
  - Pairs stay in whether or not the fire grew. At most 6 for each fire, spread evenly over its maps.
  - If the next map covers less than 80% of tonight's cells, the two maps contradict each other. These pairs are marked
    "disagree". They are left out of the main score and reported on their own.
  - 2022 to 2025 is for development. 2026 is the test.
"""
from __future__ import annotations

import collections
import concurrent.futures as cf
import datetime as dt
import json
import re
import threading
import time
from pathlib import Path

import numpy as np
import requests

from backburn_nightly.core import ACRES, Grid, polygons_of
from backburn_nightly.weather import V

HERE = Path(__file__).parent
CACHE, OUT = HERE / ".cache", HERE / "data"
B = "https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services"
LAYER = {y: f"{B}/Operational_Data_Archive_{y}/FeatureServer/{n}" for y, n in ((2022, 7), (2023, 7), (2024, 6), (2025, 6))}
LAYER[2026] = f"{B}/WFIGS_Daily_Perimeters_Public/FeatureServer/0"
METHODS = {"IR Image Interpretation", "Mixed Methods", "Image Interpretation", "Remote Sensing Derived", "GPS-Flight", "Digitized-Image"}
F = "OBJECTID,IncidentName,IRWINID,GISAcres,PolygonDateTime,CreateDate,DateCurrent,GDB_FROM_DATE,GDB_TO_DATE,MapMethod,IsVisible,DeleteThis".split(",")
CAP, H = 6, 3.6e6


def post(url, data):
    for k in range(6):
        try:
            j = requests.post(url + "/query", data=data, timeout=120).json()
            if "error" not in j:
                return j
        except Exception:
            pass
        time.sleep(2 * (k + 1))
    raise RuntimeError(f"no answer from {url}")


def index(y):
    """The table of all daily perimeters of a year, without shapes. The time of saving is GDB_FROM_DATE (archive) or DateCurrent (2026)."""
    f = CACHE / f"index_{y}.json"
    if f.exists():
        return json.loads(f.read_text())
    pre = "poly_" if y == 2026 else ""
    names = [n for n in F if not (y == 2026 and n.startswith("GDB"))]
    fields = {n: n if n == "OBJECTID" else pre + n for n in names}
    where = f"{pre}FeatureCategory='Wildfire Daily Fire Perimeter' AND {pre}GISAcres>=100"
    if y == 2026:
        where += " AND poly_PolygonDateTime>=DATE '2026-01-01'"
    n = post(LAYER[y], dict(where=where, returnCountOnly="true", f="json"))["count"]
    step = 2000 if y != 2026 else 1000
    job = lambda o: post(LAYER[y], dict(where=where, outFields=",".join(fields.values()), returnGeometry="false", orderByFields="OBJECTID", resultOffset=o, resultRecordCount=step, f="json"))["features"]
    with cf.ThreadPoolExecutor(6) as ex:
        rows = [{n: r["attributes"].get(v) for n, v in fields.items()} for b in ex.map(job, range(0, n, step)) for r in b]
    assert len(rows) == n, f"{y}: {len(rows)} of {n} rows"
    if y == 2026:
        for r in rows:
            r["GDB_FROM_DATE"] = r["DateCurrent"]
    f.write_text(json.dumps(rows))
    return rows


def irwin(x):
    """The bare fire ID. Some rows hold it with braces, spaces or a line break, which would split one fire in two."""
    m = re.search(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", str(x or "").upper())
    return m.group(0) if m else ""


def candidates():
    out, count = [], {}
    for y in LAYER:
        by, all_maps = collections.defaultdict(dict), collections.defaultdict(list)
        rows = [r for r in index(y) if r["GDB_FROM_DATE"] and r["PolygonDateTime"] and irwin(r["IRWINID"])]
        for r in sorted(rows, key=lambda r: (r["GDB_FROM_DATE"], r["OBJECTID"])):
            k = irwin(r["IRWINID"])
            if r["GISAcres"]:
                all_maps[k].append((r["PolygonDateTime"], r["GDB_FROM_DATE"], r["GISAcres"] / ACRES))
            if r["MapMethod"] not in METHODS or r["IsVisible"] == "No" or str(r["DeleteThis"]).startswith("Yes"):
                continue
            if -2 <= (r["GDB_FROM_DATE"] - r["PolygonDateTime"]) / H <= 18:
                by[k].setdefault(r["PolygonDateTime"], r)
        total = 0
        for k, s in by.items():
            ts = [t for t, u in zip(sorted(s), [None, *sorted(s)]) if u is None or t // 60000 != u // 60000]  # one map a minute
            pairs = []
            for a in ts:
                c = [b for b in ts if 18 <= (b - a) / H <= 30]
                if c:
                    b = min(c, key=lambda t: abs((t - a) / H - 24))
                    if s[a]["GDB_FROM_DATE"] < b:
                        pairs.append((a, b))
            total += len(pairs)
            if len(pairs) > CAP:
                pairs = [pairs[i] for i in sorted(set(np.linspace(0, len(pairs) - 1, CAP).round().astype(int)))]
            for a, b in pairs:
                made = max(a, s[a]["GDB_FROM_DATE"])
                before = [(t, ha) for t, saved, ha in all_maps[k] if 12 <= (a - t) / H <= 60 and saved <= made]
                out.append(dict(id=f"{y}_{k[:8]}_{int(a // 60000)}", fire=k, name=str(s[a]["IncidentName"] or "").strip().title(), year=y, split="test" if y == 2026 else "dev",
                                t0=a, saved=s[a]["GDB_FROM_DATE"], t1=b, hours=round((b - a) / H, 2), oid0=s[a]["OBJECTID"], oid1=s[b]["OBJECTID"],
                                method0=s[a]["MapMethod"], method1=s[b]["MapMethod"], before=max(before) if before else None))
        count[y] = dict(rows=len(rows), fires_with_maps=len(by), pairs_found=total, pairs_after_cap=sum(p["year"] == y for p in out))
    return out, count


def shapes(P):
    """The perimeters, as GeoJSON files in the cache."""
    d = CACHE / "geom"
    d.mkdir(parents=True, exist_ok=True)
    jobs = []
    for y in LAYER:
        ids = sorted({p[k] for p in P if p["year"] == y for k in ("oid0", "oid1") if not (d / f"{y}_{p[k]}.json").exists()})
        jobs += [(y, ids[i:i + 6]) for i in range(0, len(ids), 6)]

    def run(job):
        y, ids = job
        for f in post(LAYER[y], dict(objectIds=",".join(map(str, ids)), outFields="OBJECTID", outSR=4326, geometryPrecision=6, f="geojson"))["features"]:
            (d / f"{y}_{f['properties']['OBJECTID']}.json").write_text(json.dumps(f["geometry"]))

    with cf.ThreadPoolExecutor(6) as ex:
        list(ex.map(run, jobs))
    return d


def rasters(p):
    """Tonight's and the next perimeter on the grid that tonight's perimeter sets. Returns a word when the pair cannot be used."""
    d, poly = CACHE / "geom", []
    for k in ("oid0", "oid1"):
        f = d / f"{p['year']}_{p[k]}.json"
        g = json.loads(f.read_text()) if f.exists() else None
        if not g:
            return "no shape"
        try:
            poly.append(polygons_of(g))
        except ValueError:
            return "damaged shape"
    if not poly[0] or not poly[1]:
        return "no shape"
    g = Grid(poly[0])
    if not (24.5 < g.lat < 49.5 and -125 < g.lon < -66.5):
        return "outside the 48 states"
    (a, ha), (b, _) = g.rasterise(poly[0]), g.rasterise(poly[1])
    if a.sum() < 4:
        return "under 4 cells"
    t, hb = p.pop("before") or (None, None)
    return dict(p, lat=round(g.lat, 5), lon=round(g.lon, 5), cell_m=g.cell, area_ha=round(ha, 2), growth_ha_day=None if t is None else round(max(0.0, (ha - hb) / ((p["t0"] - t) / 8.64e7)), 2),
                disagree=bool((a & b).sum() < 0.8 * a.sum())), a, b


_lock, _last = threading.Lock(), [0.0]


def weather(p):
    """The 24 hours from the hour of the map. 2024 and later: for each hour, the forecast from a run at least 24 hours older, so every
    run started before the map time. 2022 and 2023 have no such archive and use the later HRRR analysis. They are never in the test."""
    a = dt.datetime.fromtimestamp(p["t0"] / 1000, dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    f = CACHE / "weather" / f"{p['id']}.npy"
    f.parent.mkdir(exist_ok=True)
    if f.exists():
        w = np.load(f)
        return w if w.size else None
    s = "_previous_day1" if p["year"] >= 2024 else ""
    url = "https://previous-runs-api.open-meteo.com/v1/forecast" if s else "https://historical-forecast-api.open-meteo.com/v1/forecast"
    for k in range(8):
        with _lock:
            time.sleep(max(0.0, _last[0] + 0.13 - time.time()))
            _last[0] = time.time()
        try:
            r = requests.get(url, timeout=60, params=dict(latitude=round(p["lat"], 4), longitude=round(p["lon"], 4), start_date=a.date(), end_date=(a + dt.timedelta(hours=24)).date(),
                                                          hourly=",".join(v + s for v in V), models="ncep_hrrr_conus", wind_speed_unit="ms", timezone="UTC"))
            if r.status_code == 200:
                break
            time.sleep(20 if r.status_code == 429 else 2 * (k + 1))
        except requests.RequestException:
            time.sleep(2 * (k + 1))
    else:
        raise RuntimeError(f"no weather for {p['id']}")
    h = r.json()["hourly"]
    t = [dt.datetime.fromisoformat(x).replace(tzinfo=dt.timezone.utc) for x in h["time"]]
    i = t.index(a)
    w = np.array([[np.nan if x is None else x for x in h[v + s]] for v in V], "float32")[:, i:i + 24]
    w = np.vstack([w, [(x.hour + 0.5 + p["lon"] / 15) % 24 for x in t[i:i + 24]]]).astype("float32")
    w = w if w.shape == (7, 24) and np.isfinite(w[:5]).mean() > 0.9 else np.zeros(0, "float32")
    np.save(f, w)
    return w if w.size else None


def folds(P):
    """Five folds. Fires of one year within 30 km of each other stay in one fold."""
    fires = sorted({p["fire"] for p in P})
    at = {k: (P0["year"], *np.mean([(p["lat"], p["lon"]) for p in P if p["fire"] == k], 0)) for k in fires for P0 in [next(p for p in P if p["fire"] == k)]}
    group = {k: k for k in fires}

    def root(k):
        while group[k] != k:
            k = group[k]
        return k

    for i, a in enumerate(fires):
        for b in fires[i + 1:]:
            (ya, la, oa), (yb, lb, ob) = at[a], at[b]
            if ya == yb and np.hypot((la - lb) * 111.2, (oa - ob) * 111.2 * np.cos(np.radians(la))) < 30:
                group[root(a)] = root(b)
    u = sorted({root(k) for k in fires})
    n = dict(zip(np.random.default_rng(7).permutation(u), np.arange(len(u)) % 5))
    return {k: int(n[root(k)]) for k in fires}


def main():
    CACHE.mkdir(exist_ok=True)
    P, count = candidates()
    print("candidates", {y: c["pairs_after_cap"] for y, c in count.items()}, flush=True)
    shapes(P)
    years = [p["year"] for p in P]
    with cf.ProcessPoolExecutor(4) as ex:
        R = list(ex.map(rasters, P, chunksize=8))
    keep = []
    with cf.ThreadPoolExecutor(6) as ex:
        for y, r, w in zip(years, R, ex.map(lambda r: None if isinstance(r, str) else weather(r[0]), R)):
            why = r if isinstance(r, str) else "no weather" if w is None else "disagree" if r[0]["disagree"] else "kept"
            count[y][why] = count[y].get(why, 0) + 1
            if not isinstance(r, str) and w is not None:
                keep.append((*r, w))
    rows = [k[0] for k in keep]
    fold = folds([p for p in rows if p["split"] == "dev"])
    for p in rows:
        p["fold"] = fold.get(p["fire"]) if p["split"] == "dev" else None
    OUT.mkdir(exist_ok=True)
    (OUT / "pairs.json").write_text("[\n" + ",\n".join(json.dumps(r, separators=(",", ":")) for r in rows) + "\n]\n")
    np.savez_compressed(OUT / "masks.npz", tonight=np.packbits(np.stack([k[1] for k in keep]), axis=-1), next=np.packbits(np.stack([k[2] for k in keep]), axis=-1))
    np.savez_compressed(OUT / "weather.npz", hourly=np.stack([k[3] for k in keep]))
    for s in ("dev", "test"):
        k = [p for p in rows if p["split"] == s and not p["disagree"]]
        count[s] = dict(pairs=len(k), fires=len({p["fire"] for p in k}), saved_after_map_hours_median=round(float(np.median([(p["saved"] - p["t0"]) / H for p in k])), 1))
    (OUT / "counts.json").write_text(json.dumps(count, indent=1) + "\n")
    print(json.dumps(count, indent=1))


if __name__ == "__main__":
    main()
