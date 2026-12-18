// T1 (RESEARCH.md section 31): the Worker's CPU per page view, measured in Node (the Worker's V8; Workers time may differ a little).
// 1. Inflating one tile of each part with DecompressionStream('deflate'), as worker/index.js does: pass files holding one deflated tile
//    each (name=path ...), for example the median tile of each part's grid.bin and the median 16 x 16 tile of the NBM store
//    (research/store_t1.py writes tile16_median.bin).
// 2. Building the timeline (worker/timeline.js build) for 7 days of hourly input, with our 12 hours, the NBM chances and a station report.
// Each is timed warm (after 20 runs) as the median of 200 runs, and cold (the first run in this process).
// Usage: node research/store_t1_worker.mjs corr=corrmed.bin days=daysmed.bin ...
import fs from 'node:fs';
import { build, H1 } from '../worker/timeline.js';

const inflate = async (b) => new Uint8Array(await new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
async function time(f, n = 200) {
  const t0 = performance.now(); await f(); const cold = performance.now() - t0;
  for (let i = 0; i < 20; i++) await f();
  const v = [];
  for (let i = 0; i < n; i++) { const t = performance.now(); await f(); v.push(performance.now() - t); }
  v.sort((a, b) => a - b);
  return { cold_ms: +cold.toFixed(2), warm_ms: +v[n >> 1].toFixed(3), p95_ms: +v[Math.floor(0.95 * n)].toFixed(3) };
}

const out = { inflate: {}, timeline: null };
for (const a of process.argv.slice(2)) {
  const [name, path] = a.split('='), b = fs.readFileSync(path);
  const raw = await inflate(b);
  out.inflate[name] = { kb: +(b.length / 1e3).toFixed(1), raw_kb: +(raw.length / 1e3).toFixed(1), ...(await time(() => inflate(b))) };
}

// 7 days of hourly NWS-grid input in America/Chicago, as the recorded responses have (168 hours), plus our 12 hours, the NBM chances
// (1-hour to 36 hours, 6- and 12-hour to 174) and a station report
const T0 = Math.floor(Date.parse('2026-12-14T00:00:00Z') / H1) * H1, N = 168;
const iso = (t) => new Date(t).toISOString().replace('.000Z', '+00:00');
const hourly = (f) => ({ values: Array.from({ length: N }, (_, i) => ({ validTime: `${iso(T0 + i * H1)}/PT1H`, value: f(i) })) });
const six = (f) => ({ values: Array.from({ length: N / 6 }, (_, i) => ({ validTime: `${iso(T0 + 6 * i * H1)}/PT6H`, value: f(i) })) });
const tempC = (i) => 2 - 6 * Math.cos(((i % 24) - 13) / 24 * 2 * Math.PI);
const fc = { tz: 'America/Chicago', grid: { updateTime: iso(T0), temperature: hourly(tempC), dewpoint: hourly((i) => tempC(i) - 4),
  skyCover: hourly((i) => (i * 7) % 100), windDirection: hourly(() => 200), windSpeed: hourly((i) => 10 + (i % 9)), windGust: hourly((i) => 25 + (i % 9)),
  probabilityOfThunder: hourly(() => 0), probabilityOfPrecipitation: six((i) => (i * 13) % 90), quantitativePrecipitation: six((i) => (i % 3) * 1.27),
  snowfallAmount: six(() => 0), weather: six((i) => (i % 3 ? [{ coverage: 'chance', weather: 'rain', intensity: 'light' }] : [])),
  maxTemperature: { values: Array.from({ length: 7 }, (_, d) => ({ validTime: `${iso(T0 + (13 + 24 * d) * H1)}/PT13H`, value: 9 })) },
  minTemperature: { values: Array.from({ length: 7 }, (_, d) => ({ validTime: `${iso(T0 + (1 + 24 * d) * H1)}/PT14H`, value: -4 })) } } };
const ours = Array.from({ length: 12 }, (_, i) => ({ t: T0 + (i + 2) * H1, temp: 40, dpt: 30, wind: 8 }));
const pop = [];
for (let i = 0; i < 36; i++) pop.push({ a: T0 + i * H1, b: T0 + (i + 1) * H1, v: (i * 7) % 60 });
for (let i = 0; i < 29; i++) pop.push({ a: T0 + 6 * i * H1, b: T0 + 6 * (i + 1) * H1, v: (i * 11) % 80 });
for (let i = 0; i < 28; i++) pop.push({ a: T0 + 6 * i * H1, b: T0 + 6 * (i + 2) * H1, v: (i * 13) % 90 });
const NOW = T0 + 90 * 60e3, obs = { obs: { t: NOW - 600e3, temp: 41, dpt: 30, wind: 9, gust: 20, station: 'Test' } };
const src = { fc, ours, pop, obs, lat: 39.1, lon: -94.6 };
const T = build(structuredClone(src), NOW);
out.timeline = { hours: T.hours.length, checks: T.checks.length, json_kb: +(JSON.stringify(T).length / 1e3).toFixed(1),
  ...(await time(async () => build(structuredClone(src), NOW))) };
console.log(JSON.stringify(out, null, 1));
