"""Browser tests of the page: slow loads, late answers, old map times and missing weather. Weather is made up here.

Run: pip install playwright && playwright install chromium && python demo/web/check_page.py
"""

import datetime as dt
import functools
import http.server
import json
import pathlib
import sys
import tempfile
import threading
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).parent
ROOT = pathlib.Path(tempfile.mkdtemp())
(ROOT / "backburn").symlink_to(HERE)
(ROOT / "index.html").write_text(
    '<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="/backburn/backburn.css">'
    + (HERE / "page.html").read_text()
    + '<script type="module" src="/backburn/app.js"></script>'
)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=server.serve_forever, daemon=True).start()
U = f"http://127.0.0.1:{server.server_port}/"


def wx(u, gap=False, short=False, drop=None, twice=None):
    q = parse_qs(urlparse(u).query)
    s = dt.datetime.fromisoformat(q["start_date"][0])
    h = {"time": []}
    V = dict(wind_speed_10m=5, wind_direction_10m=270, wind_gusts_10m=10, temperature_2m=30, relative_humidity_2m=15, precipitation=0)
    for i in range(20 if short else 72):
        t = s + dt.timedelta(hours=i)
        h["time"].append(t.strftime("%Y-%m-%dT%H:%M"))
        sun = (t.hour + 0.5 - 115 / 15) % 24
        for k, v in V.items():
            h.setdefault(k, []).append(None if gap and k == "wind_direction_10m" and 10 < sun < 20 else v)
    if drop is not None or twice is not None:  # one hour missing, or one hour given twice
        first = h["time"].index(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:00"))
        for v in h.values():
            if drop is not None:
                del v[first + drop]
            else:
                v[first + twice + 1] = v[first + twice]
    return json.dumps({"hourly": h})


def box(x=-115.0, d=0.02):
    return dict(type="Polygon", coordinates=[[[x - d, 45 - d], [x + d, 45 - d], [x + d, 45 + d], [x - d, 45 + d], [x - d, 45 - d]]])


F = lambda n, g: [dict(name=n + ".geojson", mimeType="application/geo+json", buffer=json.dumps(g).encode())]


def ex(pg):
    if pg.is_disabled("#bb-save"):
        return None
    with pg.expect_download() as d:
        pg.click("#bb-save")
    j = json.load(open(d.value.path()))
    p = j["properties"]
    return dict(
        file=d.value.suggested_filename,
        **{k: v for k, v in p.items() if k in ("fire", "from", "to", "mapped", "growth_acres_per_day", "cells_saved")},
        n=len(j["features"]),
    )


st = lambda pg: pg.inner_text("#bb-status")
ready = lambda pg: pg.wait_for_function("!document.querySelector('#bb-save').disabled", timeout=9000)
fails = 0


def ok(name, c, *x):
    global fails
    fails += not c
    print("ok  " if c else "FAIL", name, *x)


with sync_playwright() as p:
    b = p.chromium.launch()
    cfg = {}

    def page(hold=None):
        pg = b.new_page(viewport=dict(width=1440, height=1000), timezone_id="America/Los_Angeles")
        pg.errs = []
        pg.held = []
        pg.on("pageerror", lambda e: pg.errs.append(str(e)))
        pg.route(
            "**/api.open-meteo.com/**",
            lambda r: (
                pg.wheld.append(r)
                if getattr(pg, "holdw", 0)
                else r.fulfill(body=wx(r.request.url, **cfg), content_type="application/json", headers={"access-control-allow-origin": "*"})
            ),
        )
        pg.wheld = []
        pg.route("**/*nationalmap.gov/**", lambda r: r.abort())
        if hold:
            pg.route(f"**/{hold}*", lambda r: pg.held.append(r))
        pg.set_default_timeout(5000)
        pg.goto(U, wait_until="commit")
        pg.wait_for_selector("#bb-save", state="attached")
        pg.wait_for_timeout(700)
        pg.evaluate("document.querySelectorAll('.bb details').forEach(d=>d.open=true)")
        return pg

    for hold in ("model.json", "fires.json"):
        for src in ("Your file", "Recent maps"):
            pg = page(hold)
            dis = pg.eval_on_selector_all("[name=bb-src]", "e=>e.map(x=>x.disabled)")
            try:
                pg.click(".bb-side label:has([value=%s])" % ("own" if src == "Your file" else "live"), timeout=800, force=True)
            except Exception:
                pass
            if src == "Your file":
                try:
                    pg.set_input_files("#bb-file", F("SelectedFire", box()), timeout=800)
                except Exception:
                    pass
            pg.wait_for_timeout(200)
            [r.continue_() for r in pg.held]
            pg.wait_for_timeout(900)
            chosen = pg.eval_on_selector("[name=bb-src]:checked", "e=>e.value")
            ok(f"startup {hold} {src}", not pg.errs and (ex(pg) is not None), "disabled", dis, "chosen", chosen, ex(pg), st(pg), pg.errs)
            pg.close()
    pg = page(hold="model.json")
    [r.abort() for r in pg.held]
    pg.wait_for_timeout(800)
    ok("model fails", pg.is_disabled("#bb-save"), st(pg), pg.errs)
    pg.close()
    pg = page()
    pg.check("[name=bb-src][value=own]", force=True)
    pg.set_input_files("#bb-file", F("One", box()))
    ready(pg)
    a = ex(pg)
    ok("own", a["fire"] == "One", a)
    now = dt.datetime.now(dt.timezone.utc)
    print("  mapped type", pg.get_attribute("#bb-mapped", "type"), "tz", pg.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone"))
    loc = lambda h: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M")  # the field is in UTC
    pg.fill("#bb-mapped", loc(20))
    pg.eval_on_selector("#bb-mapped", "e=>e.blur()")
    ready(pg)
    a = ex(pg)
    ok("20 h old", a is not None, a, st(pg))
    pg.fill("#bb-growth", "500")
    pg.eval_on_selector("#bb-growth", "e=>e.blur()")
    ready(pg)
    c = ex(pg)
    ok("growth keeps time", c and c["from"] == a["from"], c)
    pg.holdw = 1
    pg.set_input_files("#bb-file", F("Two", box(-114.9)))
    pg.wait_for_timeout(300)
    ok("second file loading", pg.is_disabled("#bb-save"), "mapped", repr(pg.input_value("#bb-mapped")), "growth", repr(pg.input_value("#bb-growth")))
    pg.set_input_files("#bb-file", F("Three", box(-114.8)))
    pg.wait_for_timeout(300)
    old, new = pg.wheld[0], pg.wheld[-1]
    H = {"access-control-allow-origin": "*"}
    new.fulfill(body=wx(new.request.url), content_type="application/json", headers=H)
    ready(pg)
    old.fulfill(body=wx(old.request.url), content_type="application/json", headers=H)
    pg.wait_for_timeout(500)
    d = ex(pg)
    ok("late weather of old file", d["fire"] == "Three", d)
    pg.holdw = 0
    pg.fill("#bb-mapped", loc(30))
    pg.eval_on_selector("#bb-mapped", "e=>e.blur()")
    pg.wait_for_timeout(700)
    ok("30 h old refused", ex(pg) is None, st(pg))
    pg.fill("#bb-growth", "700")
    pg.eval_on_selector("#bb-growth", "e=>e.blur()")
    pg.wait_for_timeout(700)
    ok("growth does not revive it", ex(pg) is None, st(pg))
    pg.set_input_files("#bb-file", F("Four", box(-114.7)))
    ready(pg)
    pg.fill("#bb-mapped", loc(23.9))
    pg.eval_on_selector("#bb-mapped", "e=>e.blur()")
    ready(pg)
    pg.evaluate("()=>{const n=Date.now;Date.now=()=>n()+36e5*2}")
    pg.fill("#bb-growth", "900")
    pg.eval_on_selector("#bb-growth", "e=>e.blur()")
    pg.wait_for_timeout(700)
    ok("time expires, then growth edit", ex(pg) is None, st(pg))
    pg.close()
    pg = page()  # the fields open only with a fire, so nothing typed can be lost
    locked = lambda: [pg.is_disabled("#bb-mapped"), pg.is_disabled("#bb-growth")]
    pg.check("[name=bb-src][value=own]", force=True)
    ok("fields wait for a file", locked() == [True, True])
    pg.set_input_files("#bb-file", F("First", box()))
    ready(pg)
    ok("fields open with the file", locked() == [False, False] and "starts now" in st(pg), st(pg))
    pg.fill("#bb-mapped", loc(20))
    pg.eval_on_selector("#bb-mapped", "e=>e.blur()")
    ready(pg)
    ok("time given", "starts now" not in st(pg), st(pg))
    pg.evaluate("()=>{const t=File.prototype.text;window.go=[];File.prototype.text=function(){return new Promise(r=>go.push(r)).then(()=>t.call(this))}}")
    pg.set_input_files("#bb-file", F("Slow", box(-114.9)))
    pg.wait_for_timeout(200)
    ok("fields lock while a file loads", locked() == [True, True] and ex(pg) is None)
    pg.evaluate("go.forEach(f=>f())")
    ready(pg)
    ok("slow file", locked() == [False, False] and ex(pg)["fire"] == "Slow" and "starts now" in st(pg))
    pg.set_input_files("#bb-file", [dict(name="bad.geojson", mimeType="application/json", buffer=b"{")])
    pg.evaluate("go.forEach(f=>f())")
    pg.wait_for_timeout(300)
    ok("bad file", locked() == [True, True] and ex(pg) is None, st(pg))
    pg.close()
    pg = page()  # typed one key at a time, then deleted: the browser sends no change event for this
    facts = lambda: pg.inner_text("#bb-facts")
    pg.check("[name=bb-src][value=own]", force=True)
    pg.set_input_files("#bb-file", F("Keys", box()))
    ready(pg)
    first = facts()
    for text in (".5", "1200"):
        pg.focus("#bb-growth")
        for c in text:
            pg.keyboard.type(c)
        pg.wait_for_timeout(200)
        ok(f"typed {text}", ex(pg)["growth_acres_per_day"] == float(text) and facts() != first)
        pg.focus("#bb-growth")
        pg.keyboard.press("ControlOrMeta+a")
        pg.keyboard.press("Backspace")
        pg.wait_for_timeout(200)
        ok(f"deleted {text}", facts() == first and ex(pg)["growth_acres_per_day"] is None)
        pg.keyboard.press("Tab")
        pg.wait_for_timeout(100)
        ok(f"deleted {text}, after Tab", facts() == first and ex(pg)["growth_acres_per_day"] is None)
    for src in ("live", "own", "replay", "own"):  # change the source with the cursor in a field
        if not pg.is_disabled("#bb-growth"):
            pg.focus("#bb-growth")
        pg.check(f"[name=bb-src][value={src}]", force=True)
        pg.wait_for_timeout(150)
    ok("no script errors", not pg.errs, pg.errs)
    pg.close()
    for k, v in (("gap", True), ("short", True), ("drop", 0), ("drop", 8), ("twice", 7)):
        cfg = {k: v}
        pg = page()
        pg.check("[name=bb-src][value=own]", force=True)
        pg.set_input_files("#bb-file", F("G", box()))
        pg.wait_for_timeout(700)
        ok(f"weather {k} {v}", ex(pg) is None and "missing hours" in st(pg), st(pg), pg.errs)
        pg.close()
    cfg = {}
    pg = page()  # crossed outlines and half-typed fields
    pg.check("[name=bb-src][value=own]", force=True)
    for name, y in (("wide crossing", 44.99), ("narrow crossing", 44.984)):
        pg.set_input_files("#bb-file", F("X", dict(type="Polygon", coordinates=[[[-115.02, 44.98], [-114.98, 45.02], [-114.98, 44.98], [-115.02, y], [-115.02, 44.98]]])))
        pg.wait_for_timeout(500)
        ok(name, ex(pg) is None and "crosses itself" in st(pg), st(pg))
    for field, typed in (("#bb-growth", "1e"), ("#bb-mapped", "12")):
        pg.set_input_files("#bb-file", F("Typed", box()))
        ready(pg)
        pg.focus(field)
        pg.keyboard.type(typed)
        pg.wait_for_timeout(200)
        ok(f"half-typed {field}", ex(pg) is None and "Complete" in st(pg), st(pg))
        pg.keyboard.press("Tab")
        pg.wait_for_timeout(300)
        ok(f"half-typed {field}, after Tab", ex(pg) is None and "Complete" in st(pg), st(pg))
        if field == "#bb-growth":
            pg.fill(field, "")
            ready(pg)
            ok("emptied again", ex(pg)["growth_acres_per_day"] is None)
            pg.fill(field, "111")
            pg.keyboard.press("Tab")
            ready(pg)
            ok("growth in the file", ex(pg)["growth_acres_per_day"] == 111)
            pg.fill(field, "")
            pg.keyboard.press("Tab")
    pg.set_input_files("#bb-file", F("Next", box()))
    pg.wait_for_timeout(700)
    print("  a new file after a half-typed date:", ex(pg) and ex(pg)["fire"], "|", st(pg), "|", pg.evaluate("document.querySelector('#bb-mapped').validity.badInput"))
    pg.check("[name=bb-src][value=replay]", force=True)
    ready(pg)
    ok("replay after a half-typed date", ex(pg)["fire"] != "Typed")
    pg.close()
    pg = page()  # maps of the national service with a missing, a future, an old and a good time
    ms = lambda h: int((dt.datetime.now().timestamp() - h * 3600) * 1000)
    live = [("Good", ms(3)), ("Future", ms(-6)), ("Notime", None), ("Ancient", ms(24 * 9)), ("Old", ms(50))]
    body = json.dumps(dict(type="FeatureCollection", features=[dict(type="Feature", geometry=box(), properties=dict(poly_IncidentName=n, poly_GISAcres=900, poly_PolygonDateTime=t, poly_DateCurrent=ms(1), attr_POOState="US-ID", attr_PercentContained=5)) for n, t in live]))
    pg.route("**/services3.arcgis.com/**", lambda r: r.fulfill(body=body, content_type="application/json", headers={"access-control-allow-origin": "*"}))
    pg.check("[name=bb-src][value=live]", force=True)
    ready(pg)
    names = pg.eval_on_selector_all("#bb-now option", "e=>e.map(x=>x.textContent.split(',')[0])")
    a = ex(pg)
    ok("recent maps", names == ["Good", "Old"] and a["fire"] == "Good" and a["from"] == a["mapped"], names, a, st(pg))
    pg.select_option("#bb-now", "1")
    ready(pg)
    ok("old map warning", "never tested" in st(pg) and ex(pg)["from"] > ex(pg)["mapped"], st(pg))
    pg.close()
    pg = page()  # typing while the national list loads
    late = []
    pg.route("**/services3.arcgis.com/**", lambda r: late.append(r))
    pg.check("[name=bb-src][value=live]", force=True)
    pg.wait_for_timeout(300)
    ok("growth waits for the list", pg.is_disabled("#bb-growth"))
    late[0].fulfill(body=body, content_type="application/json", headers={"access-control-allow-origin": "*"})
    ready(pg)
    ok("growth opens with the list", not pg.is_disabled("#bb-growth") and ex(pg)["fire"] == "Good")
    pg.close()
    for clock, typed, want in (("2026-11-01T09:45:00Z", "2026-11-01T09:30", "2026-11-01T09:30:00.000Z"), ("2026-03-08T12:00:00Z", "2026-03-08T10:30", "2026-03-08T10:30:00.000Z")):
        pg = page()  # the nights when the clocks change
        pg.evaluate("t=>{const d=Date.parse(t)-Date.now(),n=Date.now.bind(Date);Date.now=()=>n()+d}", clock)
        pg.check("[name=bb-src][value=own]", force=True)
        pg.set_input_files("#bb-file", F("Clock", box()))
        ready(pg)
        pg.fill("#bb-mapped", typed)
        pg.eval_on_selector("#bb-mapped", "e=>e.blur()")
        ready(pg)
        ok("clock change", ex(pg)["from"] == want, ex(pg)["from"])
        pg.close()
    pg = page()  # a later map with no added cell
    for i, f in enumerate(json.loads((HERE / "data" / "fires.json").read_text())):
        if f["name"] == "Bear Trap":
            pg.select_option("#bb-fire", str(i))
    ready(pg)
    pg.click("#bb-reveal")
    ok("no added cell", "No added grid cell" in pg.inner_text("#bb-after"), pg.inner_text("#bb-after"), pg.inner_text("#bb-when"))
    pg.close()
    cfg = {}
    pg = page()  # the picture must give the real minute of both maps
    pg.evaluate("()=>{window.T=[];const f=CanvasRenderingContext2D.prototype.fillText;CanvasRenderingContext2D.prototype.fillText=function(t,...a){T.push(t);return f.call(this,t,...a)}}")
    ready(pg)
    for k in range(6):
        pg.evaluate("T.length=0")
        pg.click("#bb-reveal")
        with pg.expect_download():
            pg.click("#bb-png")
        m = json.loads((HERE / "data" / "fires" / f"{json.loads((HERE / 'data' / 'fires.json').read_text())[0]['id']}.json").read_text())["maps"][k]
        want = [dt.datetime.fromtimestamp(m[t] / 1000, dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC") for t in ("t0", "t1")]
        text = " ".join(map(str, pg.evaluate("T")))
        ok(f"picture times, map {k + 1}", all(w in text for w in want), want)
        pg.click("#bb-reveal")
        if k < 5:
            pg.click("#bb-next")
            ready(pg)
    pg.close()
    b.close()
print("failed:", fails)
sys.exit(fails > 0)
