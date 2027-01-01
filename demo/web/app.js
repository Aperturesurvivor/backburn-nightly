// The Backburn page. forecast.js holds the method; this file loads fires, draws the map and shows the numbers.
import { SIZE, areaIsClear, forecast, gridFor, polygonsOf, rasterise, toLonLat, weatherComplete, weatherSummary } from "./forecast.js";

const $ = id => document.getElementById(id);
const BASE = new URL("./data/", import.meta.url);
const NIFC = "https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/WFIGS_Interagency_Perimeters_Current/FeatureServer/0/query";
const TILE = (z, x, y) => `https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/${z}/${y}/${x}`;
const ACRES = 2.4710538, STEPS = [0.01, 0.02, 0.05, 0.1, 0.2], COLORS = ["#fbd9bd", "#f7b483", "#ee8648", "#d2521a", "#9c2a08"], ALPHA = [0.5, 0.64, 0.75, 0.83, 0.9];
const canvas = $("bb-canvas"), ctx = canvas.getContext("2d"), W = canvas.width;
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const getJson = async (url, opt) => { const r = await fetch(url, opt); if (!r.ok) throw new Error(`${r.status}`); return r.json(); };
const acres = ha => { const a = ha * ACRES; return a === 0 ? "0 acres" : a < 1 ? "under 1 acre" : `${Number(a.toPrecision(a < 100 ? 2 : 3)).toLocaleString("en-US")} acres`; };
const when = ms => `${new Date(ms).toLocaleString("en-US", { timeZone: "UTC", year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })} UTC`;

const title = n => (n || "No name").trim().toLowerCase().replace(/(^|[ -])[a-z]/g, c => c.toUpperCase());

const HOUR = 3.6e6, SOURCE = "Backburn Nightly 0.2.6, a research forecast. Do not use it for evacuation decisions.";
// `job` counts requests. An answer that belongs to an older request is thrown away, so the map, the menus and the saved files always agree.
/** The state of every control that shapes a forecast. A forecast keeps the key it was made with, and only a forecast with the present key can be shown or saved. */
const badEntry = () => [$("bb-growth"), $("bb-mapped")].some(e => e.offsetParent && e.validity.badInput); // typed, but not a full number or date
const source = () => document.querySelector("[name=bb-src]:checked").value;
const key = () => { const s = source(); return s === "replay" ? `replay ${$("bb-fire").value} ${step}` : s === "live" ? `live ${$("bb-now").value} ${$("bb-growth").value}` : `own ${fileNo} ${$("bb-mapped").value} ${$("bb-growth").value}`; };
let fileNo = 0, model, fires = [], fire, step = 0, revealed = false, view = null, job = 0;

const say = t => { $("bb-status").textContent = t; };
/** Removes the forecast on the page and cancels every request that still runs. */
function clear(text = "") {
  view = null;
  $("bb-facts").replaceChildren();
  $("bb-after").hidden = $("bb-key1").hidden = $("bb-tip").hidden = true;
  $("bb-save").disabled = $("bb-png").disabled = true;
  ctx.globalAlpha = 1;
  ctx.fillStyle = css("--mist") || "#eef1f2";
  ctx.fillRect(0, 0, W, W);
  say(text);
  return ++job;
}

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
  const { g, f, mask, layer } = view, sheet = () => { const c = new OffscreenCanvas(W, W); return [c, c.getContext("2d")]; };
  const fill = (polygons, color) => {
    const [c, x] = sheet();
    x.fillStyle = color;
    for (const rings of polygons) {
      x.beginPath();
      for (const r of rings) r.forEach(([lon, lat], i) => { const px = ((lon - g.lon) * g.kx + g.width / 2) / g.width * W, py = (g.width / 2 - (lat - g.lat) * g.ky) / g.width * W; i ? x.lineTo(px, py) : x.moveTo(px, py); });
      x.fill("evenodd");
    }
    return c;
  };
  const tonight = fill(view.polygons, "#14191c"), without = c => { const [o, x] = sheet(); x.drawImage(c, 0, 0, W, W); x.globalCompositeOperation = "destination-out"; x.drawImage(tonight, 0, 0); return o; };
  ctx.globalAlpha = 1;
  ctx.fillStyle = css("--mist") || "#eef1f2";
  ctx.fillRect(0, 0, W, W);
  if (layer) { ctx.globalAlpha = 0.72; ctx.filter = "grayscale(1)"; ctx.drawImage(layer, 0, 0); ctx.filter = "none"; ctx.globalAlpha = 1; }
  ctx.drawImage(without(view.shade ??= shade(f.p, mask)), 0, 0);
  ctx.globalAlpha = 0.72;
  ctx.drawImage(tonight, 0, 0);
  ctx.globalAlpha = 1;
  if (view.next) ctx.drawImage(without(fill(view.next, "#1261b5")), 0, 0); // new ground: inside the next perimeter and outside tonight's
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
  tip.textContent = view.mask[i] ? "Inside the starting map" : view.f.p[i] < 0.01 ? "Under 1% chance" : `${Math.round(view.f.p[i] * 100)}% chance`;
  const x = e.clientX - b.left, y = e.clientY - b.top;
  tip.style.left = `${Math.min(x + 14, b.width - tip.offsetWidth - 4)}px`;
  tip.style.top = `${Math.max(4, y - 42)}px`;
});
canvas.addEventListener("pointerleave", () => { $("bb-tip").hidden = true; });

/* forecast */
const answers = new Map(); // weather of the last 10 minutes, so that typing does not ask again
function getWeather(url) {
  const old = answers.get(url);
  if (old && Date.now() - old.at < 6e5) return old.answer;
  const answer = getJson(url);
  answers.set(url, { at: Date.now(), answer });
  answer.catch(() => answers.delete(url));
  return answer;
}
async function openMeteo(lat, lon, start, hours) {
  const names = ["wind_speed_10m", "wind_direction_10m", "wind_gusts_10m", "temperature_2m", "relative_humidity_2m", "precipitation"];
  const day = ms => new Date(ms).toISOString().slice(0, 10);
  const j = await getWeather(`https://api.open-meteo.com/v1/forecast?latitude=${lat.toFixed(3)}&longitude=${lon.toFixed(3)}&hourly=${names}&models=ncep_hrrr_conus&wind_speed_unit=ms&timezone=UTC&start_date=${day(start)}&end_date=${day(start + (hours + 1) * 3.6e6)}`);
  if (j.utc_offset_seconds) return null; // the times must be in UTC
  const at = j.hourly.time.map(t => Date.parse(/(Z|[+-]\d\d:\d\d)$/.test(t) ? t : `${t}Z`)), first = Math.floor(start / 3.6e6) * 3.6e6, a = at.indexOf(first), cut = k => j.hourly[k].slice(a, a + hours);
  for (let i = 0; i < hours; i++) if (a < 0 || at[a + i] !== first + i * 3.6e6) return null; // an hour is missing, repeated or out of order
  if (names.some(k => j.hourly[k]?.length !== at.length)) return null;
  return { speed: cut(names[0]), direction: cut(names[1]), gust: cut(names[2]), temp: cut(names[3]), rh: cut(names[4]), rain: cut(names[5]), hour: at.slice(a, a + hours).map(t => (new Date(t).getUTCHours() + 0.5 + lon / 15 + 24) % 24) };
}
const compass = w => ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"][Math.round((Math.atan2(-w.u, -w.v) * 180 / Math.PI + 360) % 360 / 45) % 8];

/** `input`: polygons, growth (hectares a day or null), weather, from (time of the map) and, for replays, exact cells and the later map. */
async function show(input, id) {
  if (!model) return clear("Loading");
  const { polygons, growth, weather } = input, g = input.grid ?? gridFor(polygons), r = input.mask ? input : rasterise(polygons, g);
  if (!r.mask.some(Boolean)) return clear("This perimeter is too small. Backburn needs a fire that fills at least one 125 m cell.");
  if (!input.mask && !areaIsClear(polygons)) return clear("The area of this outline is not clear, probably because the outline crosses itself. Repair the file first.");
  const w = weatherSummary(weather), f = forecast(model, { mask: r.mask, hectares: r.hectares, cell: g.cell, growth, weather: w });
  if (![f.expectedHectares, w.wind, w.gustMax, w.rhMin].every(Number.isFinite)) return clear("No forecast. The weather or the perimeter has a value that cannot be used.");
  if (id !== job) return;
  view = { ...input, g, f, w, mask: r.mask, hectares: r.hectares, nextPolygons: input.next, next: null, layer: null };
  $("bb-save").disabled = $("bb-png").disabled = false;
  update();
  const layer = await background(g, id).catch(() => null);
  if (id === job && layer) { view.layer = layer; paint(); }
}
function update() {
  if (!view) return;
  const { f, g, mask, w, hectares } = view, ha = g.cell * g.cell / 1e4;
  view.next = revealed ? view.nextPolygons : null;
  paint();
  const row = (a, b) => `<div><dt>${a}</dt><dd>${b}</dd></div>`;
  let hot = 0, wide = 0;
  for (let i = 0; i < f.p.length; i++) if (!mask[i]) { hot += f.p[i] >= 0.1; wide += f.p[i] >= 0.01; }
  $("bb-facts").innerHTML = row("Mapped area at the start", acres(hectares)) + row("Last growth, per day", view.growth == null ? "not known" : acres(view.growth)) + row("Average daytime wind", `${Math.round(w.wind * 2.237)} mph from the ${compass(w)}`) + row("Strongest gust", `${Math.round(w.gustMax * 2.237)} mph`) + row("Driest air", `${Math.round(w.rhMin)}% humidity`) + row("Expected added area", acres(f.expectedHectares)) + row("Shaded area, 1% chance or more", acres(wide * ha)) + row("Area with a 10% chance or more", acres(hot * ha));
  $("bb-key1").hidden = !view.next;
  const after = $("bb-after");
  after.hidden = !view.next;
  if (view.next) {
    const m1 = view.nextMask;
    let grown = 0, inside = 0;
    for (let i = 0; i < m1.length; i++) if (m1[i] && !mask[i]) { grown++; if (f.p[i] >= 0.01) inside++; }
    after.textContent = grown ? `The map of ${when(view.nextTime)} added about ${acres(grown * ha)} inside this square. The forecast expected ${acres(f.expectedHectares)}. ${Math.round(100 * inside / grown)}% of that ground was inside the shaded area.` : `No added grid cell has its centre inside the map of ${when(view.nextTime)}. The forecast expected ${acres(f.expectedHectares)}. Thin blue slivers can show, because the map draws the outlines.`;
  }
}

/* test fires */
const unpack = r => { let x = 0, y = 0; const o = []; for (let i = 0; i < r.length; i += 2) { x += r[i]; y += r[i + 1]; o.push([x / 1e4, y / 1e4]); } return o; };
const cells = s => { const b = atob(s), m = new Uint8Array(SIZE * SIZE); for (let i = 0; i < m.length; i++) m[i] = b.charCodeAt(i >> 3) >> (7 - (i & 7)) & 1; return m; };
async function openFire(i) {
  fire = null; // the old fire must not come back while the new one loads, or if it fails
  $("bb-prev").disabled = $("bb-next").disabled = $("bb-reveal").disabled = true;
  $("bb-when").textContent = "";
  const id = clear("Loading the fire"), data = await getJson(new URL(`fires/${fires[i].id}.json`, BASE));
  if (id !== job) return;
  fire = { ...data, at: i };
  step = 0;
  revealed = false;
  openStep();
}
function openStep() {
  $("bb-reveal").disabled = false;
  const p = fire.maps[step];
  $("bb-prev").disabled = step === 0;
  $("bb-next").disabled = step === fire.maps.length - 1;
  $("bb-when").innerHTML = `Mapped ${when(p.t0)}<br>${step + 1} of ${fire.maps.length}`;
  $("bb-reveal").setAttribute("aria-pressed", revealed);
  $("bb-reveal").textContent = revealed ? "Hide what happened" : "Show what happened";
  const id = clear(), kx = 6371008.8 * Math.PI / 180 * Math.cos(p.lat * Math.PI / 180), ky = 6371008.8 * Math.PI / 180;
  const poly = a => a.map(q => q.map(unpack));
  show({ key: key(), name: fire.name, grid: { lat: p.lat, lon: p.lon, kx, ky, width: p.cell * SIZE, cell: p.cell }, mask: cells(p.cells), nextMask: cells(p.nextCells), hectares: p.hectares, polygons: poly(p.now), next: poly(p.next), hours: p.hours, nextTime: p.t1, from: p.t0, mapped: p.t0, origin: "NIFC", growth: p.growth, weather: p.weather }, id);
}
const pickFire = () => { const p = openFire(+$("bb-fire").value), id = job; return p.catch(() => { if (id === job) clear("The fire did not load. Choose it again."); }); };
$("bb-fire").onchange = pickFire;
$("bb-prev").onclick = () => { step--; openStep(); };
$("bb-next").onclick = () => { step++; openStep(); };
$("bb-reveal").onclick = () => { revealed = !revealed; $("bb-reveal").setAttribute("aria-pressed", revealed); $("bb-reveal").textContent = revealed ? "Hide what happened" : "Show what happened"; update(); };

/* fires burning now, and your own file */
const grown = () => { const v = $("bb-growth").value; return v === "" ? null : +v / ACRES; };
/** Forecast for a fire of today. `mapped` is the time of the map. An older map is treated as if it were made now, with a warning in `note`. */
async function showNow(name, polygons, mapped, note, origin) {
  const id = clear(), made = key(); // the choices at this moment
  if (!polygons.length) return say("There is no polygon in this file.");
  if (polygons.flat(2).some(([x, y]) => Math.abs(x) > 180 || Math.abs(y) > 90)) return say("The file must use longitude and latitude (WGS 84).");
  const g = gridFor(polygons), growth = grown();
  if (g.lat < 24 || g.lat > 50 || g.lon < -125 || g.lon > -66) return say("Backburn works only in the 48 connected US states, because its wind forecast stops there.");
  if (growth !== null && !(growth >= 0 && growth < Infinity)) return say("The growth must be zero or more acres.");
  const age = (Date.now() - mapped) / HOUR;
  if (!(age >= 0)) return say("No forecast. The time of this map is missing or in the future.");
  const from = age < 24 ? mapped : Date.now(); // the page lets only NIFC maps be older
  say("Getting the wind forecast");
  let weather;
  try { weather = await openMeteo(g.lat, g.lon, from, 24); } catch { if (id === job) { say("The wind forecast did not load. Try again in a minute."); asked = null; } return; }
  if (id !== job) return;
  if (!weather || !weatherComplete(weather)) return say("No forecast. The wind forecast has missing hours for this time.");
  say(`${note} The forecast covers ${when(from)} to ${when(from + 24 * HOUR)}.`.trim());
  await show({ assumed: source() === "own" && !$("bb-mapped").value, key: made, name, polygons, mapped, note, origin, from, hours: 24, growth, weather }, id);
}
let current;
/** Growth and map time belong to one fire, so they open only when that fire is loaded. */
let open = false;
const fields = on => { open = on; $("bb-growth").disabled = $("bb-mapped").disabled = !on; };
const mapTime = f => f.properties.poly_PolygonDateTime; // maps without it, or with a future one, are left out
const usable = f => { const t = mapTime(f); return Number.isFinite(t) && t <= Date.now() && Date.now() - t < 7 * 24 * HOUR; };
async function loadLive() {
  const sel = $("bb-now"), id = clear();
  if (!current) {
    fields(false);
    sel.replaceChildren();
    say("Loading the current fires");
    const q = new URLSearchParams({ where: "attr_IncidentTypeCategory='WF' OR attr_IncidentTypeCategory IS NULL", outFields: "poly_IncidentName,poly_GISAcres,poly_PolygonDateTime,poly_DateCurrent,attr_POOState,attr_PercentContained", orderByFields: "poly_DateCurrent DESC", outSR: 4326, geometryPrecision: 5, maxAllowableOffset: 0.0003, resultRecordCount: 200, f: "geojson" });
    const j = await getJson(`${NIFC}?${q}`);
    if (!j.features) throw new Error("no fires");
    if (id !== job) return;
    current = j.features.filter(f => f.geometry && !["US-AK", "US-HI"].includes(f.properties.attr_POOState) && f.properties.attr_PercentContained !== 100 && usable(f)).sort((a, b) => mapTime(b) - mapTime(a));
    sel.replaceChildren(...current.map((f, i) => new Option(`${title(f.properties.poly_IncidentName)}, ${(f.properties.attr_POOState || "").slice(3)}: ${Math.round(f.properties.poly_GISAcres || 0).toLocaleString("en-US")} acres`, i)));
  }
  fields(current.length > 0);
  if (!current.length) return say("NIFC shows no open fire with a map from the last 7 days.");
  restart();
}
function openLive() {
  const f = current[+$("bb-now").value], t = mapTime(f), hours = (Date.now() - t) / HOUR;
  const note = hours >= 24 ? `Old map, from ${when(t)}. The fire has probably changed since. This shows today's weather on the old outline, which was never tested.` : `Mapped ${when(t)}.`;
  showNow(f.properties.poly_IncidentName, polygonsOf(f.geometry), t, note, "NIFC");
}
$("bb-now").onchange = () => { $("bb-growth").value = ""; restart(); };
const own = () => { const v = $("bb-mapped").value; return v ? Date.parse(`${v}Z`) : Date.now(); }; // the field is in UTC, so no hour is missing or doubled when the clocks change
let file = null;
const UNFINISHED = "Complete the growth or the map time, or empty the field.";
let asked = null; // the state of the fields for which the last forecast was asked
/** One rule for both fields: after any event, a forecast that does not belong to the fields goes away, and a new one is asked for.
 *  A half-typed date or number reads as empty, and the browser does not always send a change event, so this looks at the fields themselves. */
function sync() {
  if (source() === "replay" || !open) return; // no fire is loaded
  const now = badEntry() ? "unfinished" : key();
  if (now === asked) return;
  asked = now;
  if (now === "unfinished") clear(UNFINISHED); else if (source() === "live") openLive(); else openOwn();
}
const restart = () => { asked = null; sync(); };
for (const k of ["bb-growth", "bb-mapped"]) for (const e of ["input", "change", "keyup", "blur"]) $(k).addEventListener(e, sync);
function openOwn() {
  const t = own(), age = (Date.now() - t) / HOUR;
  if (!(age >= 0 && age < 24)) return clear("The map time must be in the last 24 hours.");
  return showNow(file.name, file.polygons, t, $("bb-mapped").value ? "" : "No map time is given, so the forecast starts now. Enter the time if the map is older.", "the user's own file");
}
$("bb-file").onchange = async e => {
  const f = e.target.files[0], id = clear();
  file = null;
  fileNo++;
  fields(false);
  $("bb-growth").value = $("bb-mapped").value = "";
  if (!f) return;
  try { const polygons = polygonsOf(JSON.parse(await f.text())); if (id !== job) return; file = { name: f.name.replace(/\.[^.]*$/, ""), polygons }; } catch (err) { if (id === job) say(err instanceof SyntaxError ? "This file is not GeoJSON." : err.message); return; }
  fields(true);
  restart();
};

document.querySelectorAll("[name=bb-src]").forEach(r => { r.onchange = () => {
  const v = r.value;
  fields(false); // first, because hiding a field makes the browser send a blur event
  for (const k of ["replay", "live", "own"]) $(`bb-${k}`).hidden = k !== v;
  $("bb-growrow").hidden = v === "replay";
  revealed = false;
  file = null;
  $("bb-growth").value = $("bb-file").value = $("bb-mapped").value = "";
  clear();
  if (v === "replay") fire && fire.at === +$("bb-fire").value ? openStep() : pickFire();
  if (v === "live") { const p = loadLive(), id = job; p.catch(() => { if (id === job) say("The national fire map did not load. Try again in a minute."); }); }
  if (v === "own") say("Choose a file to start.");
}; });

/* files */
function save(blob, ext, name = view.name) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `backburn-${(name || "fire").toLowerCase().replace(/[^a-z0-9]+/g, "-")}.${ext}`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); }
const ready = () => view && !badEntry() && view.key === key() || (clear("The choices changed. Choose the fire again."), false);
const growthText = v => v.growth == null ? "not known" : `${+(v.growth * ACRES).toPrecision(3)} acres per day`;
const utc = ms => new Date(ms).toISOString().slice(0, 16).replace("T", " ") + " UTC";
$("bb-save").onclick = () => {
  if (!ready()) return;
  const { f, g, mask } = view, features = [];
  for (let i = 0; i < f.p.length; i++) if (!mask[i] && f.p[i] >= 0.01) { const c = i % SIZE, r = Math.floor(i / SIZE), q = [[c, r + 1], [c + 1, r + 1], [c + 1, r], [c, r], [c, r + 1]].map(p => toLonLat(g, p).map(v => +v.toFixed(5))); features.push({ type: "Feature", properties: { chance: +f.p[i].toFixed(3) }, geometry: { type: "Polygon", coordinates: [q] } }); }
  save(new Blob([JSON.stringify({ type: "FeatureCollection", properties: { source: SOURCE, fire: view.name, from: new Date(view.from).toISOString(), to: new Date(view.from + 24 * HOUR).toISOString(), mapped: new Date(view.mapped).toISOString(), ...(view.note && { note: view.note }), growth_acres_per_day: view.growth == null ? null : +(view.growth * ACRES).toPrecision(12), least_chance: 0.01, cells_saved: features.length, data: `Weather: NOAA HRRR through Open-Meteo.com, CC BY 4.0, https://open-meteo.com/en/licence, changed into fire weather numbers. Perimeter: ${view.origin}.` }, features })], { type: "application/geo+json" }), "geojson");
};
$("bb-png").onclick = () => {
  if (!ready()) return;
  const c = document.createElement("canvas"), foot = 172, x = c.getContext("2d");
  c.width = W; c.height = W + foot;
  const { name, from, mapped, origin } = view, old = from - mapped > HOUR;
  x.fillStyle = "#fff"; x.fillRect(0, 0, W, W + foot);
  x.drawImage(canvas, 0, 0);
  x.fillStyle = "#14191c"; x.font = "500 26px Barlow, Arial, sans-serif";
  x.fillText(`${name || "Fire"}: chance of being inside a later map, ${utc(from)} to ${utc(from + 24 * HOUR)}`, 20, W + 40, W - 40);
  x.font = "400 22px Barlow, Arial, sans-serif"; const lines = [`Gray: ${view.assumed ? "map time not given, assumed" : "mapped"} ${utc(mapped)}. Growth: ${growthText(view)}.${old ? " OLD MAP, never tested." : ""} Orange: 1, 2, 5, 10, 20% and more.${view.next ? ` Blue: added on the map of ${utc(view.nextTime)}.` : ""}`, SOURCE, `Weather: NOAA HRRR, Open-Meteo.com, CC BY 4.0, https://open-meteo.com/en/licence, changed. Background: USGS. Perimeter: ${origin}.`];
  lines.forEach((t, i) => x.fillText(t, 20, W + 76 + 34 * i, W - 40));
  c.toBlob(b => save(b, "png", name));
};

const controls = document.querySelectorAll(".bb-side input, .bb-side select, .bb-side button");
(async () => {
  controls.forEach(c => { c.disabled = true; }); // nothing can be chosen before the model and the list are here
  document.querySelector("[name=bb-src][value=replay]").checked = true;
  say("Loading");
  [model, fires] = await Promise.all([getJson(new URL("model.json", BASE)), getJson(new URL("fires.json", BASE))]);
  $("bb-fire").replaceChildren(...fires.map((f, i) => new Option(`${f.name}, ${f.state}`, i)));
  controls.forEach(c => { c.disabled = false; });
  fields(false);
  $("bb-fire").value = "0";
  file = null;
  await pickFire();
})().catch(() => say("The page did not load its data. Try again."));
