// Backburn Nightly 0.2.6: the chance that each cell around a mapped fire is inside a later mapped perimeter, about a day on.
// The same method as src/backburn_nightly/core.py. It has no dependencies and runs in a browser or in Node.
export const SIZE = 128;
const RAD = Math.PI / 180, R = 6371008.8;

/** The polygons of a GeoJSON object. Each one is a list of rings, outline first, then holes. Throws when the file is damaged. */
export function polygonsOf(g) {
  if (!g || typeof g !== "object") throw new Error("This is not GeoJSON.");
  const read = x => x.type === "FeatureCollection" ? x.features.flatMap(read) : x.type === "Feature" ? (x.geometry ? read(x.geometry) : []) : x.type === "GeometryCollection" ? x.geometries.flatMap(read) : x.type === "Polygon" ? [x.coordinates] : x.type === "MultiPolygon" ? x.coordinates : [];
  let out;
  try { out = read(g).filter(p => p.length).map(p => p.map(r => r.map(([x, y]) => [x, y]))); } catch { throw new Error("This GeoJSON is damaged."); }
  if (out.some(p => p.some(r => r.length < 4 || r.some(([x, y]) => !Number.isFinite(x) || !Number.isFinite(y))))) throw new Error("Every ring needs at least 4 points, each with a longitude and a latitude.");
  return out;
}

const ringArea = r => { let a = 0; for (let i = 0, j = r.length - 1; i < r.length; j = i++) a += r[j][0] * r[i][1] - r[i][0] * r[j][1]; return Math.abs(a / 2); };

/** A square grid around the perimeter: 2.5 times the span of the fire and at least 16 km. */
export function gridFor(polygons) {
  let x0 = 180, y0 = 90, x1 = -180, y1 = -90;
  for (const r of polygons.flat()) for (const [x, y] of r) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const lat = (y0 + y1) / 2, lon = (x0 + x1) / 2, kx = R * RAD * Math.cos(lat * RAD), ky = R * RAD;
  const width = Math.max(16000, 2.5 * Math.max((x1 - x0) * kx, (y1 - y0) * ky, 500));
  return { lat, lon, kx, ky, width, cell: width / SIZE };
}
export const toGrid = (g, [x, y]) => [((x - g.lon) * g.kx + g.width / 2) / g.cell, (g.width / 2 - (y - g.lat) * g.ky) / g.cell];
export const toLonLat = (g, [c, r]) => [g.lon + (c * g.cell - g.width / 2) / g.kx, g.lat + (g.width / 2 - r * g.cell) / g.ky];

/** Cells whose centre is inside a polygon and outside its holes, and the area in hectares. Polygons may overlap. */
export function rasterise(polygons, g) {
  const mask = new Uint8Array(SIZE * SIZE);
  let area = 0, cells = 0, union = 0;
  for (const rings of polygons) {
    const P = rings.map(r => r.map(p => toGrid(g, p)));
    P.forEach((r, i) => { area += (i ? -1 : 1) * ringArea(r); });
    for (let r = 0; r < SIZE; r++) {
      const y = r + 0.5, xs = [];
      for (const ring of P) for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
        const [ax, ay] = ring[j], [bx, by] = ring[i];
        if ((ay > y) !== (by > y)) xs.push(ax + (y - ay) / (by - ay) * (bx - ax));
      }
      xs.sort((a, b) => a - b);
      for (let k = 0; k + 1 < xs.length; k += 2) for (let c = Math.max(0, Math.ceil(xs[k] - 0.5)); c < Math.min(SIZE, xs[k + 1] - 0.5); c++) { cells++; mask[r * SIZE + c] = 1; }
    }
  }
  for (const v of mask) union += v;
  return { mask, hectares: area * (cells ? union / cells : 1) * g.cell * g.cell / 1e4 };
}

/** Nearest burned cell for every cell (exact Euclidean distance, two passes). */
export function nearest(mask) {
  const n = SIZE, row = new Int32Array(n * n).fill(-1), out = new Int32Array(n * n);
  for (let c = 0; c < n; c++) {
    let last = -1;
    for (let r = 0; r < n; r++) { if (mask[r * n + c]) last = r; row[r * n + c] = last; }
    last = -1;
    for (let r = n - 1; r >= 0; r--) { if (mask[r * n + c]) last = r; const a = row[r * n + c]; if (last >= 0 && (a < 0 || last - r < r - a)) row[r * n + c] = last; }
  }
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    let best = Infinity, at = -1;
    for (let k = 0; k < n; k++) { const q = row[r * n + k]; if (q < 0) continue; const d = (q - r) ** 2 + (k - c) ** 2; if (d < best) { best = d; at = q * n + k; } }
    out[r * n + c] = at;
  }
  return out;
}

const mean = a => a.reduce((s, x) => s + x, 0) / a.length;

/** Weather numbers for the forecast window. `w` holds hourly arrays: speed, direction, gust (m/s), temp (C), rh (%), rain (mm), hour (local solar).
 *  A missing hour is left out of each number on its own, as in cell_features() in core.py. */
export function weatherSummary(w) {
  const ok = a => a.filter(Number.isFinite), n = w.speed.length, part = f => w.speed.map((s, i) => Number.isFinite(s) && Number.isFinite(w.direction[i]) ? -s * f(w.direction[i] * RAD) : NaN);
  let day = [...Array(n).keys()].filter(i => w.hour[i] > 10 && w.hour[i] < 20);
  if (!day.length) day = [...Array(n).keys()];
  const us = part(Math.sin), vs = part(Math.cos), u = mean(ok(day.map(i => us[i]))), v = mean(ok(day.map(i => vs[i])));
  return { u, v, windMax: Math.max(...ok(w.speed)), gustMax: Math.max(...ok(w.gust)), rhMin: Math.min(...ok(w.rh)), rhMean: mean(ok(w.rh)), tempMax: Math.max(...ok(w.temp)), rain: ok(w.rain).reduce((s, x) => s + x, 0), wind: Math.hypot(u, v) };
}
/** A new forecast needs every value of all 24 hours. The same rule as in api.py. */
export const weatherComplete = w => [w.speed, w.direction, w.gust, w.temp, w.rh, w.rain, w.hour].every(a => a.length === 24 && a.every(Number.isFinite));
/** True when no outline crosses itself. The area from the outline must agree with the area that is really enclosed, measured along 2,048 lines, or 32,768 when that is not enough.
 *  The fire maps of 2026 agree within 0.01%. The same rule as check_outlines() in api.py. */
export function areaIsClear(polygons, rows = 2048) {
  let wrong = 0, total = 0;
  for (const rings of polygons) {
    const [ox, oy] = rings[0][0], R = rings.map(r => r.map(([x, y]) => [x - ox, y - oy]));
    let y0 = Infinity, y1 = -Infinity, inside = 0;
    for (const r of R) for (const [, y] of r) { y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    const h = (y1 - y0) / rows, hits = Array.from({ length: rows }, () => []);
    if (!(h > 0)) continue; // no area
    const line = y => Math.min(rows, Math.max(0, Math.ceil((y - y0) / h - 0.5)));
    for (const r of R) for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
      const [ax, ay] = r[j], [bx, by] = r[i];
      for (let k = line(Math.min(ay, by)); k < line(Math.max(ay, by)); k++) hits[k].push(ax + (y0 + (k + 0.5) * h - ay) / (by - ay) * (bx - ax));
    }
    for (const x of hits) { x.sort((a, b) => a - b); for (let k = 0; k + 1 < x.length; k += 2) inside += (x[k + 1] - x[k]) * h; }
    const outline = R.reduce((a, r, i) => a + (i ? -1 : 1) * ringArea(r), 0);
    wrong += Math.abs(outline - inside);
    total += inside;
  }
  return total > 0 && (wrong <= 0.001 * total || (rows < 32768 && wrong < 0.01 * total && areaIsClear(polygons, 32768)));
}

/** The chance that each cell is inside a later mapped perimeter, about 24 hours after this map. `growth` is the recent growth in hectares a day, or null when it is not known. */
export function forecast(model, { mask, hectares, cell, growth = null, weather }) {
  const n = SIZE, near = nearest(mask), side = Math.sqrt(hectares * 1e4), known = growth !== null && Number.isFinite(growth) ? 1 : 0;
  const adv = known ? growth * 1e4 / (4 * side) : 0, ls = Math.log(side) - 8.5, la = known ? Math.log(adv + 20) - 4.5 : 0;
  const w = weather, ws = (w.windMax - 6) / 3, gu = (w.gustMax - 12) / 5, rmin = (w.rhMin - 20) / 12, rmean = (w.rhMean - 38) / 18, tm = (w.tempMax - 28) / 8, pr = Math.min((w.rain - 1) / 3, 4);
  const p = new Float32Array(n * n);
  let expected = 0;
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    const i = r * n + c;
    if (mask[i]) { p[i] = 1; continue; }
    const q = near[i], dy = Math.floor(q / n) - r, dx = c - q % n, L = Math.hypot(dx, dy), d = L * cell;
    const ld = Math.log(d + 60) - 6.5, al = (dx * w.u + dy * w.v) / L / 5;
    const x = [ld, ld * ld, d / 5000, ls, ls * ld, la, la * ld, known, known * ld, ls * ls, al, al * ld, al * rmin, ws, ws * ld, gu, rmin, rmin * ld, rmean, tm, pr, al * al, gu * rmin];
    let z = model.intercept;
    for (let k = 0; k < x.length; k++) z += model.coef[k] * x[k];
    const s = 1 / (1 + Math.exp(-z));
    p[i] = s > 0.2 ? 0.2 + 0.25 * (s - 0.2) : s; // see calm() in core.py
    expected += p[i];
  }
  return { p, expectedHectares: expected * cell * cell / 1e4 };
}
