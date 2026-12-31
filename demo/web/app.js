// The Backburn page. forecast.js holds the method; this file loads fires, draws the map and shows the numbers.
import { SIZE, forecast, gridFor, rasterise, ringsOf, toLonLat, weatherSummary } from "./forecast.js";

const $ = id => document.getElementById(id);
const BASE = new URL("./data/", import.meta.url);
const NIFC = "https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/WFIGS_Interagency_Perimeters_Current/FeatureServer/0/query";
const TILE = (z, x, y) => `https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/${z}/${y}/${x}`;
const ACRES = 2.4710538, STEPS = [0.01, 0.02, 0.05, 0.1, 0.2], COLORS = ["#fbd9bd", "#f7b483", "#ee8648", "#d2521a", "#9c2a08"], ALPHA = [0.5, 0.64, 0.75, 0.83, 0.9];
const canvas = $("bb-canvas"), ctx = canvas.getContext("2d"), W = canvas.width;
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const getJson = async (url, opt) => { const r = await fetch(url, opt); if (!r.ok) throw new Error(`${r.status}`); return r.json(); };
const acres = ha => { const a = ha * ACRES; return a < 1 ? "under 1 acre" : `${Number(a.toPrecision(a < 100 ? 2 : 3)).toLocaleString("en-US")} acres`; };
const dayText = (ms, lon) => new Date(ms + Math.round(lon / 15) * 3.6e6).toLocaleString("en-US", { timeZone: "UTC", month: "short", day: "numeric", hour: "numeric" });

const title = n => (n || "No name").trim().toLowerCase().replace(/(^|[ -])[a-z]/g, c => c.toUpperCase());

let model, fires = [], fire, step = 0, revealed = false, now = null, view = null, job = 0;

const say = t => { $("bb-status").textContent = t; };

/* map */
const mercX = lon => (lon + 180) / 360;
const mercY = lat => (1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2;
const tiles = new Map();
function tile(url) {
  if (!tiles.has(url)) tiles.set(url, new Promise(ok => { const i = new Image(); i.crossOrigin = "anonymous"; i.onload = () => ok(i); i.onerror = () => ok(null); i.src = url; }));
  return tiles.get(url);
}
async function background(g, id) {
  const [w, n] = toLonLat(g, [0, 0]), [e, s] = toLonLat(g, [SIZE, SIZE]);
  const box = { x: mercX(w), y: mercY(n), w: mercX(e) - mercX(w), h: mercY(s) - mercY(n) };
  const z = Math.min(13, Math.max(4, Math.ceil(Math.log2(W / 256 / box.w)))), k = 2 ** z;
  const layer = new OffscreenCanvas(W, W), c = layer.getContext("2d"), all = [];
  for (let x = Math.floor(box.x * k); x <= Math.floor((box.x + box.w) * k); x++) for (let y = Math.floor(box.y * k); y <= Math.floor((box.y + box.h) * k); y++)
    all.push(tile(TILE(z, x, y)).then(i => i && c.drawImage(i, (x / k - box.x) / box.w * W, (y / k - box.y) / box.h * W, W / k / box.w + 0.7, W / k / box.h + 0.7)));
  await Promise.all(all);
  return id === job ? layer : null;
}
/** The forecast as smooth bands. Values between cell centres are interpolated; the cells under the fire take their neighbours' value. */
function shade(p, mask) {
  const n = SIZE, q = Float32Array.from(p), N = 640, c = new OffscreenCanvas(N, N), x = c.getContext("2d"), im = x.createImageData(N, N);
  let todo = [];
  for (let i = 0; i < q.length; i++) if (mask[i]) { q[i] = -1; todo.push(i); }
  for (let pass = 0; pass < 3; pass++) {
    const set = [];
    for (const i of todo) { const r = Math.floor(i / n), k = i % n; let s = 0, m = 0; for (const [a, b] of [[r - 1, k], [r + 1, k], [r, k - 1], [r, k + 1]]) if (a >= 0 && b >= 0 && a < n && b < n && q[a * n + b] >= 0) { s += q[a * n + b]; m++; } if (m) set.push([i, s / m]); }
    for (const [i, v] of set) q[i] = v;
    todo = todo.filter(i => q[i] < 0);
  }
  const rgb = COLORS.map(h => [1, 3, 5].map(k => parseInt(h.slice(k, k + 2), 16))), at = (r, k) => Math.max(0, q[Math.min(n - 1, Math.max(0, r)) * n + Math.min(n - 1, Math.max(0, k))]);
  for (let r = 0; r < N; r++) for (let k = 0; k < N; k++) {
    const y = (r + 0.5) / N * n - 0.5, z = (k + 0.5) / N * n - 0.5, a = Math.floor(y), b = Math.floor(z), u = y - a, v = z - b;
    const w = (at(a, b) * (1 - v) + at(a, b + 1) * v) * (1 - u) + (at(a + 1, b) * (1 - v) + at(a + 1, b + 1) * v) * u;
    let j = -1;
    while (j + 1 < STEPS.length && w >= STEPS[j + 1]) j++;
    if (j >= 0) im.data.set([...rgb[j], 255 * ALPHA[j]], (r * N + k) * 4);
  }
  x.putImageData(im, 0, 0);
  return c;
}
function paint() {
  if (!view) return;
  const { g, f, mask, rings, next, layer } = view;
  const ground = () => {
    ctx.globalAlpha = 1;
    ctx.fillStyle = css("--mist") || "#eef1f2";
    ctx.fillRect(0, 0, W, W);
    if (layer) { ctx.globalAlpha = 0.72; ctx.filter = "grayscale(1)"; ctx.drawImage(layer, 0, 0); ctx.filter = "none"; }
    ctx.globalAlpha = 1;
  };
  ground();
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(view.shade ??= shade(f.p, mask), 0, 0, W, W);
  const path = rs => { ctx.beginPath(); for (const r of rs) r.forEach(([x, y], i) => { const px = ((x - g.lon) * g.kx + g.width / 2) / g.width * W, py = (g.width / 2 - (y - g.lat) * g.ky) / g.width * W; i ? ctx.lineTo(px, py) : ctx.moveTo(px, py); }); ctx.closePath(); };
  path(rings);
  ctx.save();
  ctx.clip("evenodd");
  ground();
  ctx.restore();
  ctx.globalAlpha = 0.72;
  ctx.fillStyle = "#14191c";
  path(rings);
  ctx.fill("evenodd");
  ctx.globalAlpha = 1;
  if (next) {
    // Ground that burned between the two maps: inside the next perimeter and outside tonight's.
    const c = new OffscreenCanvas(W, W), x = c.getContext("2d");
    const trace = rs => { x.beginPath(); for (const r of rs) r.forEach(([lon, lat], i) => { const px = ((lon - g.lon) * g.kx + g.width / 2) / g.width * W, py = (g.width / 2 - (lat - g.lat) * g.ky) / g.width * W; i ? x.lineTo(px, py) : x.moveTo(px, py); }); x.closePath(); };
    x.fillStyle = "#1261b5"; trace(next); x.fill("evenodd");
    x.globalCompositeOperation = "destination-out"; trace(rings); x.fill("evenodd");
    ctx.drawImage(c, 0, 0);
  }
  const km = [1, 2, 5, 10, 20, 50].filter(k => k * 1000 / g.width < 0.28).pop() || 1, len = km * 1000 / g.width * W;
  const e = W / (canvas.clientWidth || W);
  ctx.fillStyle = "rgba(255,255,255,.88)"; ctx.fillRect(12 * e, W - 50 * e, len + 20 * e, 38 * e);
  ctx.fillStyle = "#14191c"; ctx.fillRect(22 * e, W - 22 * e, len, 2 * e);
  ctx.font = `500 ${14 * e}px Barlow, Arial, sans-serif`; ctx.fillText(`${km} km`, 22 * e, W - 28 * e);
}
$("bb-scale").innerHTML = STEPS.map((s, i) => `<li><i style="background:${COLORS[i]}"></i>${Math.round(s * 100)}%+</li>`).join("");

canvas.addEventListener("pointermove", e => {
  if (!view) return;
  const b = canvas.getBoundingClientRect(), c = Math.floor((e.clientX - b.left) / b.width * SIZE), r = Math.floor((e.clientY - b.top) / b.height * SIZE), i = r * SIZE + c, tip = $("bb-tip");
  if (c < 0 || r < 0 || c >= SIZE || r >= SIZE) return;
  tip.hidden = false;
  tip.textContent = view.mask[i] ? "Burned already" : view.f.p[i] < 0.01 ? "Under 1% chance" : `${Math.round(view.f.p[i] * 100)}% chance`;
  const x = e.clientX - b.left, y = e.clientY - b.top;
  tip.style.left = `${Math.min(x + 14, b.width - tip.offsetWidth - 4)}px`;
  tip.style.top = `${Math.max(4, y - 42)}px`;
});
canvas.addEventListener("pointerleave", () => { $("bb-tip").hidden = true; });

/* forecast */
async function openMeteo(lat, lon, start, hours) {
  const names = ["wind_speed_10m", "wind_direction_10m", "wind_gusts_10m", "temperature_2m", "relative_humidity_2m", "precipitation"];
  const day = ms => new Date(ms).toISOString().slice(0, 10);
  const j = await getJson(`https://api.open-meteo.com/v1/forecast?latitude=${lat.toFixed(3)}&longitude=${lon.toFixed(3)}&hourly=${names}&models=ncep_hrrr_conus&wind_speed_unit=ms&timezone=UTC&start_date=${day(start)}&end_date=${day(start + (hours + 1) * 3.6e6)}`);
  const at = j.hourly.time.map(t => Date.parse(`${t}Z`)), a = at.findIndex(t => t >= Math.floor(start / 3.6e6) * 3.6e6), cut = k => j.hourly[k].slice(a, a + hours);
  return { speed: cut(names[0]), direction: cut(names[1]), gust: cut(names[2]), temp: cut(names[3]), rh: cut(names[4]), rain: cut(names[5]), hour: at.slice(a, a + hours).map(t => (new Date(t).getUTCHours() + 0.5 + lon / 15 + 24) % 24) };
}
const compass = w => ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"][Math.round((Math.atan2(-w.u, -w.v) * 180 / Math.PI + 360) % 360 / 45) % 8];

async function show(input) {
  const id = ++job, { rings, next, hours, growth, weather } = input, g = gridFor(rings), { mask, hectares } = rasterise(rings, g);
  const w = weatherSummary(weather), f = forecast(model, { mask, hectares: input.hectares ?? hectares, cell: g.cell, hours, growth, weather: w });
  view = { ...input, g, f, mask, hectares: input.hectares ?? hectares, w, rings, next: null, layer: null };
  view.nextRings = next;
  update();
  const layer = await background(g, id).catch(() => null);
  if (id === job && layer) { view.layer = layer; paint(); }
}
function update() {
  if (!view) return;
  const { f, g, mask, w, hectares } = view, ha = g.cell * g.cell / 1e4;
  view.next = revealed ? view.nextRings : null;
  paint();
  const row = (a, b) => `<div><dt>${a}</dt><dd>${b}</dd></div>`;
  let hot = 0, wide = 0;
  for (let i = 0; i < f.p.length; i++) if (!mask[i]) { hot += f.p[i] >= 0.1; wide += f.p[i] >= 0.01; }
  $("bb-facts").innerHTML = row("Burned area tonight", acres(hectares)) + row("Growth over the last day", view.growth == null ? "not known" : acres(view.growth)) + row("Average daytime wind", `${Math.round(w.wind * 2.237)} mph from the ${compass(w)}`) + row("Strongest gust", `${Math.round(w.gustMax * 2.237)} mph`) + row("Driest air", `${Math.round(w.rhMin)}% humidity`) + row("Expected new area", acres(f.expectedHectares)) + row("Shaded area, 1% chance or more", acres(wide * ha)) + row("Area with a 10% chance or more", acres(hot * ha));
  $("bb-key1").hidden = !view.next;
  const after = $("bb-after");
  after.hidden = !view.next;
  if (view.next) {
    const m1 = rasterise(view.next, g).mask;
    let grown = 0, inside = 0;
    for (let i = 0; i < m1.length; i++) if (m1[i] && !mask[i]) { grown++; if (f.p[i] >= 0.01) inside++; }
    after.textContent = grown ? `The next map, ${Math.round(view.hours)} hours later, showed about ${acres(grown * ha)} more. The forecast expected ${acres(f.expectedHectares)}. ${Math.round(100 * inside / grown)}% of the new ground was inside the shaded area.` : `The next map, ${Math.round(view.hours)} hours later, showed no new area. The forecast expected ${acres(f.expectedHectares)}.`;
  }
}

/* 2025 fires */
const unpack = r => { let x = 0, y = 0; const o = []; for (let i = 0; i < r.length; i += 2) { x += r[i]; y += r[i + 1]; o.push([x / 1e4, y / 1e4]); } return o; };
async function openFire(i) {
  fire = await getJson(new URL(`fires/${fires[i].id}.json`, BASE));
  step = 0;
  revealed = false;
  openStep();
}
function openStep() {
  const p = fire.maps[step];
  $("bb-prev").disabled = step === 0;
  $("bb-next").disabled = step === fire.maps.length - 1;
  $("bb-when").innerHTML = `Map of ${dayText(p.t0, p.lon)}<br>${step + 1} of ${fire.maps.length}`;
  $("bb-reveal").setAttribute("aria-pressed", revealed);
  $("bb-reveal").textContent = revealed ? "Hide what happened" : "Show what happened";
  say("");
  show({ name: fire.name, rings: p.now.map(unpack), next: p.next.map(unpack), hours: p.hours, growth: p.growth, hectares: p.hectares, weather: p.weather });
}
$("bb-fire").onchange = e => openFire(+e.target.value).catch(() => say("The fire did not load. Try again."));
$("bb-prev").onclick = () => { step--; openStep(); };
$("bb-next").onclick = () => { step++; openStep(); };
$("bb-reveal").onclick = () => { revealed = !revealed; $("bb-reveal").setAttribute("aria-pressed", revealed); $("bb-reveal").textContent = revealed ? "Hide what happened" : "Show what happened"; update(); };

/* fires burning now, and your own file */
const grown = () => { const v = $("bb-growth").value; return v === "" ? null : +v / ACRES; };
async function showNow(name, rings, note) {
  if (!rings.length) return say("There is no polygon in this file.");
  if (rings.some(r => r.some(([x, y]) => Math.abs(x) > 180 || Math.abs(y) > 90))) return say("The file must use longitude and latitude (WGS 84).");
  const g = gridFor(rings);
  if (g.lat < 24 || g.lat > 50 || g.lon < -125 || g.lon > -66) return say("Backburn works only in the 48 connected US states, because its wind forecast stops there.");
  say("Getting the wind forecast");
  now = { name, rings, note };
  try {
    const weather = await openMeteo(g.lat, g.lon, Date.now(), 24);
    if (now.rings !== rings) return;
    say(note || "");
    await show({ name, rings, hours: 24, growth: grown(), weather });
  } catch { say("The wind forecast did not load. Try again in a minute."); }
}
let current;
async function loadLive() {
  const sel = $("bb-now");
  if (!current) {
    say("Loading the current fires");
    const q = new URLSearchParams({ where: "attr_IncidentTypeCategory='WF' OR attr_IncidentTypeCategory IS NULL", outFields: "poly_IncidentName,poly_GISAcres,poly_PolygonDateTime,poly_DateCurrent,attr_POOState,attr_PercentContained", orderByFields: "poly_DateCurrent DESC", outSR: 4326, geometryPrecision: 5, maxAllowableOffset: 0.0003, resultRecordCount: 200, f: "geojson" });
    const j = await getJson(`${NIFC}?${q}`);
    if (!j.features) throw new Error("no fires");
    current = j.features.filter(f => f.geometry && (f.properties.attr_POOState || "").slice(3) !== "AK" && f.properties.attr_POOState !== "US-HI");
    sel.replaceChildren(...current.map((f, i) => new Option(`${title(f.properties.poly_IncidentName)}, ${(f.properties.attr_POOState || "").slice(3)}: ${Math.round(f.properties.poly_GISAcres || 0).toLocaleString("en-US")} acres`, i)));
  }
  if (!current.length) return say("The national map shows no fire perimeters now.");
  openLive();
}
function openLive() {
  const f = current[+$("bb-now").value], t = f.properties.poly_PolygonDateTime || f.properties.poly_DateCurrent, days = (Date.now() - t) / 8.64e7, c = f.properties.attr_PercentContained;
  const old = days > 2 ? `This map is ${Math.round(days)} days old${c === 100 ? " and the fire is reported as fully contained" : ""}. Backburn learned from fires that crews mapped every day, so its forecast is too high for a fire like this.` : `Mapped ${Math.max(1, Math.round(days * 24))} hours ago.`;
  showNow(f.properties.poly_IncidentName, ringsOf(f.geometry), old);
}
$("bb-now").onchange = openLive;
$("bb-growth").onchange = () => { if (now && view) showNow(now.name, now.rings, now.note); };
$("bb-file").onchange = async e => { const f = e.target.files[0]; if (!f) return; try { await showNow(f.name.replace(/\.[^.]*$/, ""), ringsOf(JSON.parse(await f.text()))); } catch { say("This file is not GeoJSON."); } };

document.querySelectorAll("[name=bb-src]").forEach(r => { r.onchange = () => {
  const v = r.value;
  for (const k of ["replay", "live", "own"]) $(`bb-${k}`).hidden = k !== v;
  $("bb-growrow").hidden = v === "replay";
  revealed = false;
  say("");
  if (v === "replay") openStep();
  if (v === "live") loadLive().catch(() => say("The national fire map did not load. Try again in a minute."));
  if (v === "own") { say("Choose a file to start."); }
}; });

/* files */
function save(blob, ext) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `backburn-${(view.name || "fire").toLowerCase().replace(/[^a-z0-9]+/g, "-")}.${ext}`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); }
$("bb-save").onclick = () => {
  if (!view) return;
  const { f, g, mask } = view, features = [];
  for (let i = 0; i < f.p.length; i++) if (!mask[i] && f.p[i] >= 0.02) { const c = i % SIZE, r = Math.floor(i / SIZE), q = [[c, r + 1], [c + 1, r + 1], [c + 1, r], [c, r], [c, r + 1]].map(p => toLonLat(g, p).map(v => +v.toFixed(5))); features.push({ type: "Feature", properties: { chance: +f.p[i].toFixed(3) }, geometry: { type: "Polygon", coordinates: [q] } }); }
  save(new Blob([JSON.stringify({ type: "FeatureCollection", properties: { source: "Backburn Nightly 0.1, research forecast. Do not use it for evacuation decisions.", fire: view.name, hours: view.hours }, features })], { type: "application/geo+json" }), "geojson");
};
$("bb-png").onclick = () => view && canvas.toBlob(b => save(b, "png"));

(async () => {
  say("Loading");
  [model, fires] = await Promise.all([getJson(new URL("model.json", BASE)), getJson(new URL("fires.json", BASE))]);
  $("bb-fire").replaceChildren(...fires.map((f, i) => new Option(`${f.name}, ${f.state}: ${acres(f.hectares)}`, i)));
  await openFire(0);
})().catch(() => say("The page did not load its data. Try again."));
