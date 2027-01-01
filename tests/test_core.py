import datetime as dt
import io
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from backburn_nightly import forecast, to_geojson
from backburn_nightly.core import Grid, models, polygons_of

ROOT = Path(__file__).parent.parent


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def wind(direction, speed=10.0):
    h = np.arange(24)
    return np.stack([np.full(24, speed), np.full(24, direction), np.full(24, 1.5 * speed), np.full(24, 30.0), np.full(24, 15.0), np.zeros(24), (h + 0.5) % 24]).astype("float32")


FIRE = dict(type="Polygon", coordinates=[box(-115.03, 44.98, -114.97, 45.02)])


def test_downwind_is_more_likely():
    g, mask, p = forecast(FIRE, 500, weather=wind(270.0))  # wind from the west pushes the fire east
    mid = 64
    row = p[mid]
    edge = np.flatnonzero(mask[mid])
    assert row[edge[-1] + 4] > 1.5 * row[edge[0] - 4]


def test_chance_falls_with_distance_and_grows_with_recent_growth():
    _, mask, a = forecast(FIRE, 50, weather=wind(0.0, 2.0))
    _, _, b = forecast(FIRE, 5000, weather=wind(0.0, 2.0))
    e = np.flatnonzero(mask[64])[-1]
    assert (np.diff(a[64, e + 1:]) <= 0).all()
    assert b[mask == 0].sum() > a[mask == 0].sum()


def test_area_and_hole():
    hole = dict(type="Polygon", coordinates=[box(-115.03, 44.98, -114.97, 45.02), box(-115.01, 44.99, -114.99, 45.01)])
    r = polygons_of(hole)
    g = Grid(r)
    mask, ha = g.rasterise(r)
    want = (0.06 * 0.04 - 0.02 * 0.02) * g.kx * g.ky / 1e4
    assert ha == pytest.approx(want, rel=1e-6)
    assert mask.sum() * g.cell ** 2 / 1e4 == pytest.approx(want, rel=0.08)
    assert mask[64, 64] == 0


def test_bad_input():
    with pytest.raises(ValueError, match="polygon"):
        forecast(dict(type="Point", coordinates=[0, 0]), weather=wind(0))
    with pytest.raises(ValueError, match="longitude"):
        forecast(dict(type="Polygon", coordinates=[box(500000, 4e6, 510000, 4.1e6)]), weather=wind(0))
    with pytest.raises(ValueError, match="48 connected"):
        forecast(dict(type="Polygon", coordinates=[box(10, 45, 10.1, 45.1)]))
    with pytest.raises(ValueError, match="too small"):
        forecast(dict(type="Polygon", coordinates=[box(-115.0101, 45.0101, -115.01, 45.0102)]), weather=wind(0))
    for damaged in ([], None, dict(type="Polygon"), dict(type="Polygon", coordinates=[[]]), dict(type="Polygon", coordinates=[[[1], [2], [3], [4]]]), dict(type="Feature")):
        with pytest.raises(ValueError):
            forecast(damaged, weather=wind(0))
    for growth in (-1, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="growth"):
            forecast(FIRE, growth, weather=wind(0))


def test_crossed_outline_is_refused():
    bow = dict(type="Polygon", coordinates=[[[-115.03, 44.98], [-114.97, 45.02], [-114.97, 44.98], [-115.03, 45.02], [-115.03, 44.98]]])
    skew = [[[-115.02, 44.98], [-114.98, 45.02], [-114.98, 44.98], [-115.02, y], [-115.02, 44.98]] for y in (44.99, 44.984)]
    hole = [box(-115.03, 44.98, -114.97, 45.02), box(-114.975, 44.99, -114.96, 45.0)]  # a hole that leaves the outline
    for bad in (bow["coordinates"], skew[:1], skew[1:], hole):
        with pytest.raises(ValueError, match="area of this outline"):
            forecast(dict(type="Polygon", coordinates=bad), weather=wind(0))


def test_missing_or_short_weather_is_refused():
    for hour, row in ((13, 1), (0, 5)):
        w = wind(0.0)
        w[row, hour] = np.nan
        with pytest.raises(ValueError, match="weather"):
            forecast(FIRE, weather=w)
    with pytest.raises(ValueError, match="weather"):
        forecast(FIRE, weather=wind(0.0)[:, :5])


def answer(change=lambda rows: rows):
    """An Open-Meteo answer for three days from today, with one row for each hour."""
    day = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None) - dt.timedelta(days=1)
    rows = change([[(day + dt.timedelta(hours=i)).isoformat(timespec="minutes"), 5.0, 270.0, 10.0, 30.0, 15.0, 0.0] for i in range(96)])
    return json.dumps(dict(hourly=dict(zip(["time", "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m", "temperature_2m", "relative_humidity_2m", "precipitation"], zip(*rows))))).encode()


def test_every_hour_must_be_there_once(monkeypatch):
    now = dt.datetime.now(dt.timezone.utc)
    k = 24 + now.hour  # the row of the present hour
    use = lambda change: monkeypatch.setattr("urllib.request.urlopen", lambda *a, **b: io.BytesIO(answer(change)))
    use(lambda r: r)
    forecast(FIRE, 111, now)
    for change in (lambda r: r[:k] + r[k + 1:], lambda r: r[:k + 8] + r[k + 9:], lambda r: r[:k + 8] + [r[k + 7]] + r[k + 9:], lambda r: r[:k + 9], lambda r: r[k + 3:] + r[:k + 3]):
        use(change)
        with pytest.raises(RuntimeError, match="hour is missing"):
            forecast(FIRE, 111, now)
    for empty in (b'{"hourly": {"time": []}}', b'{"hourly": {}}', b'{}', b'{"hourly": {"time": [null]}}'):
        monkeypatch.setattr("urllib.request.urlopen", lambda *a, **b: io.BytesIO(empty))
        with pytest.raises(RuntimeError):
            forecast(FIRE, 111, now)


def test_bad_time_or_growth_is_refused_before_any_request(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **b: pytest.fail("a request was sent"))
    now = dt.datetime.now(dt.timezone.utc)
    for mapped in (now + dt.timedelta(hours=6), now - dt.timedelta(hours=36), now.replace(tzinfo=None)):
        with pytest.raises(ValueError, match="map time"):
            forecast(FIRE, 111, mapped)
    with pytest.raises(ValueError, match="growth"):
        forecast(FIRE, -1, now)


def test_coordinates_must_be_numbers():
    with pytest.raises(ValueError, match="number"):
        forecast(dict(type="Polygon", coordinates=[[[str(x), y] for x, y in box(-115.03, 44.98, -114.97, 45.02)]]), weather=wind(0))


def test_overlapping_polygons_add_up():
    a, b = box(-115.03, 44.98, -114.97, 45.02), box(-115.0, 44.98, -114.94, 45.02)
    both = polygons_of(dict(type="FeatureCollection", features=[dict(type="Feature", geometry=dict(type="Polygon", coordinates=[r])) for r in (a, b)]))
    g = Grid(both)
    mask, ha = g.rasterise(both)
    assert mask[64, 64] == 1
    assert ha == pytest.approx(0.09 * 0.04 * g.kx * g.ky / 1e4, rel=0.02)


def test_output_is_geojson():
    out = json.loads(json.dumps(to_geojson(*forecast(FIRE, weather=wind(90.0)))))
    assert out["features"] and all(0.01 <= f["properties"]["chance"] <= 0.4 for f in out["features"])
    assert "evacuation" in out["properties"]["source"] and "CC BY 4.0" in out["properties"]["data"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_page_gives_the_same_forecast(tmp_path):
    two = dict(type="MultiPolygon", coordinates=[[box(-115.03, 44.98, -114.97, 45.02), box(-115.02, 44.99, -115.01, 45.0)], [box(-115.0, 44.98, -114.94, 45.03)]])
    cases = [dict(geo=x, growth=g, weather=wind(d).tolist()) for x, g, d in ((FIRE, None, 200.0), (two, 300.0, 45.0), (FIRE, 4000.0, 310.0))]
    want = [forecast(c["geo"], c["growth"], weather=np.array(c["weather"], "float32")) for c in cases]
    (tmp_path / "in.json").write_text(json.dumps(dict(model=models()["nightly"], cases=cases)))
    r = subprocess.run(["node", str(ROOT / "demo/web/check.mjs"), str(tmp_path / "in.json")], capture_output=True, text=True, check=True)
    for (g, mask, p), q in zip(want, json.loads(r.stdout)):
        q = np.array(q).reshape(p.shape)
        assert ((q == 1) == (mask == 1)).all()
        assert np.quantile(np.abs(q - p), 0.99) < 1e-4  # cells with two equally near edge cells may differ
        assert q[mask == 0].sum() == pytest.approx(p[mask == 0].sum(), rel=0.002)


def test_a_thin_valid_fire_is_not_refused():
    # Straight edges that lie between two of the 2,048 lines: the finer count must settle it.
    n, x0 = 12, -115.02
    top = [[x0 + 0.04 * i / n, 45.0 + 0.00002 * (i % 2)] for i in range(n + 1)]
    forecast(dict(type="Polygon", coordinates=[top + [[x0 + 0.04, 44.985], [x0, 44.985], top[0]]]), weather=wind(0))


def test_command_line_needs_a_time_zone(tmp_path):
    from backburn_nightly.cli import main
    (tmp_path / "fire.geojson").write_text(json.dumps(FIRE))
    with pytest.raises(SystemExit, match="time zone"):
        main([str(tmp_path / "fire.geojson"), "--mapped", dt.datetime.now().isoformat(timespec="minutes")])


def test_file_keeps_its_own_facts():
    r = forecast(FIRE, weather=wind(90.0))
    now = dt.datetime.now(dt.timezone.utc)
    p = json.loads(json.dumps(to_geojson(*r, mapped=now, source="other", cells_saved=-1)))["properties"]
    assert "evacuation" in p["source"] and p["cells_saved"] > 0 and p["mapped"].endswith("+00:00")
