// Used by tests/test_core.py: runs the browser forecast on the same input as Python.
import { readFileSync } from "node:fs";
import { forecast, gridFor, rasterise, polygonsOf, weatherSummary } from "./forecast.js";
const { model, cases } = JSON.parse(readFileSync(process.argv[2]));
console.log(JSON.stringify(cases.map(c => {
  const polys = polygonsOf(c.geo), g = gridFor(polys), { mask, hectares } = rasterise(polys, g), [speed, direction, gust, temp, rh, rain, hour] = c.weather;
  const { p } = forecast(model, { mask, hectares, cell: g.cell, growth: c.growth === null ? null : c.growth / 2.4710538, weather: weatherSummary({ speed, direction, gust, temp, rh, rain, hour }) });
  return [...p].map((v, i) => mask[i] ? 1 : v);
})));
