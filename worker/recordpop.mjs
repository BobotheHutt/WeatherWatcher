// The chance of precipitation the site shows for each day, at every station, kept once a day for scoring (pipeline/score_pop.py; docs/RESEARCH.md 56): the timeline built from the store as the Worker builds
// it, without the radar part (which moves only today's chance).
//
//     node worker/recordpop.mjs STORE_OUT STATIONS.json OUT.json
//
// STORE_OUT is the store job's output folder. -> {version, composed, ids, days: per station [[start, end, chance], ...]} (hours since 1970 UTC, percent), today first, whole days only after it.
import fs from 'node:fs';
import path from 'node:path';
import { storePart } from './index.js';
import { build } from './timeline.js';

const [out, stations, dest] = process.argv.slice(2), H1 = 3600e3;
const p = JSON.parse(fs.readFileSync(path.join(out, 'store/latest.json'), 'utf8')).path, meta = JSON.parse(fs.readFileSync(path.join(out, p, 'meta.json'), 'utf8')), now = Date.parse(meta.composed);
if (!Number.isFinite(now)) throw new Error('no time in ' + p);
Date.now = () => now;
const fd = new Map(), open = (f) => { if (!fd.has(f)) fd.set(f, fs.openSync(f, 'r')); return fd.get(f); };
globalThis.fetch = async (url, o) => {      // the store's files from the folder, by the ranges the Worker asks for
  const f = path.join(out, String(url).replace(/^https:\/\/data\.weatherwatcher\.net\//, '')), g = o && o.headers && o.headers.Range;
  if (!g) return new Response(fs.readFileSync(f), { status: 200 });
  const [a, z] = g.slice(6).split('-').map(Number), b = Buffer.alloc(z - a + 1), n = fs.readSync(open(f), b, 0, b.length, a); return new Response(b.subarray(0, n), { status: 206 });
};
const tzOf = (s) => s.lon < -150 ? 'Pacific/Honolulu' : s.lon < -129 ? 'America/Anchorage' : s.lon < -114 ? 'America/Los_Angeles' : s.lon < -101 ? 'America/Denver' : s.lon < -87 ? 'America/Chicago' : 'America/New_York';
const R = { version: path.basename(p), composed: meta.composed, ids: [], days: [] };
for (const s of JSON.parse(fs.readFileSync(stations, 'utf8'))) {
  const st = await storePart(+s.lat, +s.lon, { path: p }, { waitUntil() {} }).catch(() => null); if (!st || st.area !== 'conus') continue;
  const T = build({ fc: { tz: tzOf(s), periods: [], rel: null, grid: null }, store: st, obs: null, lat: +s.lat, lon: +s.lon }, now);
  const d = T.days.filter((x) => (x.today || !x.partial) && x.pop != null).slice(0, 7).map((x) => [x.t0 / H1, x.t1 / H1, x.pop]); if (d.length) { R.ids.push(s.id); R.days.push(d); }
}
if (R.ids.length < 1000) throw new Error('only ' + R.ids.length + ' stations');
fs.writeFileSync(dest, JSON.stringify(R)); console.log(`chances shown at ${R.composed}: ${R.ids.length} stations, ${R.days.reduce((a, x) => a + x.length, 0)} days`);
