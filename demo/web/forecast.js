// Backburn Nightly 0.1: the chance that each cell around tonight's fire perimeter is inside the next mapped perimeter.
// The same method as src/backburn/nightly/simple.py. It has no dependencies and runs in a browser or in Node.
export const SIZE = 128;
const RAD = Math.PI / 180, R = 6371008.8;

/** Outer rings and holes of a GeoJSON Polygon, MultiPolygon, Feature or FeatureCollection. */
export function ringsOf(g) {
  if (!g) return [];
  if (g.type === "FeatureCollection") return g.features.flatMap(ringsOf);
  if (g.type === "Feature") return ringsOf(g.geometry);
  if (g.type === "GeometryCollection") return g.geometries.flatMap(ringsOf);
  if (g.type === "Polygon") return g.coordinates;
  if (g.type === "MultiPolygon") return g.coordinates.flat();
  return [];
}

const ringArea = r => { let a = 0; for (let i = 0, j = r.length - 1; i < r.length; j = i++) a += r[j][0] * r[i][1] - r[i][0] * r[j][1]; return a / 2; };

/** A square grid around the perimeter: 2.5 times the span of the fire and at least 16 km. */
export function gridFor(rings) {
  let x0 = 180, y0 = 90, x1 = -180, y1 = -90;
  for (const r of rings) for (const [x, y] of r) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const lat = (y0 + y1) / 2, lon = (x0 + x1) / 2, kx = R * RAD * Math.cos(lat * RAD), ky = R * RAD;
  const width = Math.max(16000, 2.5 * Math.max((x1 - x0) * kx, (y1 - y0) * ky, 500));
  return { lat, lon, kx, ky, width, cell: width / SIZE };
}
export const toGrid = (g, [x, y]) => [((x - g.lon) * g.kx + g.width / 2) / g.cell, (g.width / 2 - (y - g.lat) * g.ky) / g.cell];
export const toLonLat = (g, [c, r]) => [g.lon + (c * g.cell - g.width / 2) / g.kx, g.lat + (g.width / 2 - r * g.cell) / g.ky];

/** Cells whose centre is inside the rings (even-odd rule, so holes stay open), and the area in hectares. */
export function rasterise(rings, g) {
  const m = new Uint8Array(SIZE * SIZE), P = rings.map(r => r.map(p => toGrid(g, p)));
  for (let r = 0; r < SIZE; r++) {
    const y = r + 0.5, xs = [];
    for (const ring of P) for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [ax, ay] = ring[j], [bx, by] = ring[i];
      if ((ay > y) !== (by > y)) xs.push(ax + (y - ay) / (by - ay) * (bx - ax));
    }
    xs.sort((a, b) => a - b);
    for (let k = 0; k + 1 < xs.length; k += 2) for (let c = Math.max(0, Math.ceil(xs[k] - 0.5)); c < Math.min(SIZE, xs[k + 1] - 0.5); c++) m[r * SIZE + c] = 1;
  }
  let signed = 0;
  for (const ring of P) { const a = Math.abs(ringArea(ring)); signed += isHole(ring, P) ? -a : a; }
  return { mask: m, hectares: signed * g.cell * g.cell / 1e4 };
}
function isHole(ring, all) {
  const [x, y] = ring[0];
  let inside = 0;
  for (const o of all) {
    if (o === ring) continue;
    let c = false;
    for (let i = 0, j = o.length - 1; i < o.length; j = i++) if ((o[i][1] > y) !== (o[j][1] > y) && x < (o[j][0] - o[i][0]) * (y - o[i][1]) / (o[j][1] - o[i][1]) + o[i][0]) c = !c;
    inside += c;
  }
  return inside % 2 === 1;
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

/** Weather numbers for the forecast window. `w` holds hourly arrays: speed, direction, gust (m/s), temp (C), rh (%), rain (mm), hour (local solar). */
export function weatherSummary(w) {
  const ok = w.speed.map((_, i) => i).filter(i => [w.speed, w.direction, w.gust, w.temp, w.rh].every(a => Number.isFinite(a[i])));
  let day = ok.filter(i => w.hour[i] > 10 && w.hour[i] < 20);
  if (!day.length) day = ok;
  const u = mean(day.map(i => -w.speed[i] * Math.sin(w.direction[i] * RAD))), v = mean(day.map(i => -w.speed[i] * Math.cos(w.direction[i] * RAD)));
  const g = k => ok.map(i => w[k][i]);
  return { u, v, windMax: Math.max(...g("speed")), gustMax: Math.max(...g("gust")), rhMin: Math.min(...g("rh")), rhMean: mean(g("rh")), tempMax: Math.max(...g("temp")), rain: w.rain.reduce((s, x) => s + (Number.isFinite(x) ? x : 0), 0), wind: Math.hypot(u, v) };
}

/** Forecast. `growth` is the recent growth in hectares a day, or null when it is not known. */
export function forecast(model, { mask, hectares, cell, hours = 24, growth = null, weather }) {
  const n = SIZE, near = nearest(mask), side = Math.sqrt(hectares * 1e4), known = growth !== null && Number.isFinite(growth) ? 1 : 0;
  const adv = known ? growth * (hours / 24) * 1e4 / (4 * side) : 0, ls = Math.log(side) - 8.5, la = known ? Math.log(adv + 20) - 4.5 : 0, hr = (hours - 24) / 6;
  const w = weather, ws = (w.windMax - 6) / 3, gu = (w.gustMax - 12) / 5, rmin = (w.rhMin - 20) / 12, rmean = (w.rhMean - 38) / 18, tm = (w.tempMax - 28) / 8, pr = Math.min((w.rain - 1) / 3, 4);
  const p = new Float32Array(n * n);
  let expected = 0;
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    const i = r * n + c;
    if (mask[i]) { p[i] = 1; continue; }
    const q = near[i], dy = Math.floor(q / n) - r, dx = c - q % n, L = Math.hypot(dx, dy), d = L * cell;
    const ld = Math.log(d + 60) - 6.5, al = (dx * w.u + dy * w.v) / L / 5;
    const x = [ld, ld * ld, d / 5000, ls, ls * ld, la, la * ld, known, known * ld, hr, ls * ls, al, al * ld, al * rmin, ws, ws * ld, gu, rmin, rmin * ld, rmean, tm, pr, al * al, gu * rmin];
    let z = model.intercept;
    for (let k = 0; k < x.length; k++) z += model.coef[k] * x[k];
    const s = 1 / (1 + Math.exp(-z));
    p[i] = s > 0.2 ? 0.2 + 0.25 * (s - 0.2) : s; // see calm() in final.py
    expected += p[i];
  }
  return { p, expectedHectares: expected * cell * cell / 1e4 };
}
