// The gate of the snow maps' next 24, 48 and 72 hours (docs/REDESIGN.md step 6): at each station, the map's total at the station's store
// cell against the station's timeline (the Worker's own soonPart, storePart and build) with its hourly snowfall summed over the same hours.
//
//     node worker/snowcheck.mjs SNOW_DIR STATIONS.json [LOCAL_DIR] [MIRROR_DIR]
//
// SNOW_DIR is pipeline/snowmap.py --check: meta.json (the radar issue, its soon entry, the store version and grid), next<N>.f32 (the totals
// on the store grid, row 0 the grid's first row) and rc.i32 (the radar cell the map read at each cell's center). The files the Worker reads
// come from LOCAL_DIR when there, else from the public bucket (kept in MIRROR_DIR). Equal within 0.0005 in where the cell's center reads the
// station's own radar cell (gating); elsewhere the map reads the radar up to about 1.3 km from the station, and the difference is reported.
// Exits 1 on any gating difference, or when fewer than 100 stations could be compared.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { soonPart, storePart, lccIJ } from './index.js';
import { build } from './timeline.js';

const [snowDir, stationsPath, localDir, mirror = path.join(os.tmpdir(), 'ww-mirror')] = process.argv.slice(2);
const SN = JSON.parse(fs.readFileSync(path.join(snowDir, 'meta.json'), 'utf8')), L = SN.soon;
const f32 = (n) => { const b = fs.readFileSync(path.join(snowDir, n)); return new Float32Array(b.buffer, b.byteOffset, b.length / 4); };
const V = Object.fromEntries(SN.hours.map((h) => [h, f32(`next${h}.f32`)]));
const RC = (() => { const b = fs.readFileSync(path.join(snowDir, 'rc.i32')); return new Int32Array(b.buffer, b.byteOffset, b.length / 4); })();
const now = Date.parse(L.issue) + 10 * 60e3;
Date.now = () => now;
const files = new Map();
const local = (rel) => {
  if (localDir) { const p0 = path.join(localDir, rel); if (fs.existsSync(p0)) return p0; }
  const p = path.join(mirror, rel);
  if (!fs.existsSync(p)) { fs.mkdirSync(path.dirname(p), { recursive: true }); execFileSync('curl', ['-sfo', p, `https://data.weatherwatcher.net/${rel}`]); }
  return p;
};
globalThis.fetch = async (url, o) => {
  const rel = String(url).replace(/^https:\/\/data\.weatherwatcher\.net\//, '');
  if (!files.has(rel)) files.set(rel, fs.readFileSync(local(rel)));
  const b = files.get(rel);
  if (!o || !o.headers || !o.headers.Range) return new Response(b, { status: 200 });
  const [a, z] = o.headers.Range.slice(6).split('-').map(Number);
  return new Response(b.subarray(a, z + 1), { status: 206 });
};
const ctx = { waitUntil() {} }, H1 = 3600e3, H0 = Math.floor(Date.parse(L.issue) / H1) * H1;
const tzOf = (lon) => lon < -114 ? 'America/Los_Angeles' : lon < -101 ? 'America/Denver' : lon < -87 ? 'America/Chicago' : 'America/New_York';
const my = (la) => Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360)), b = L.bounds;
const bad = [], other = [];
let n = 0, places = 0, same = 0;
for (const s of JSON.parse(fs.readFileSync(stationsPath, 'utf8'))) {
  const lat = +s.lat, lon = +s.lon, [jf, if_] = lccIJ(SN.grid, lat, lon), j = Math.floor(jf + 0.5), i = Math.floor(if_ + 0.5);
  if (!(j >= 0 && j < SN.ny && i >= 0 && i < SN.nx)) continue;
  const q = j * SN.nx + i; if (!Number.isFinite(V[SN.hours[0]][q])) continue;
  const v = await soonPart(lat, lon, { issue: L.issue, soon: L }, ctx); if (!v || !v.steps) continue;
  const st = await storePart(lat, lon, { path: SN.store }, ctx); if (!st) continue;
  const B = build({ fc: { tz: tzOf(lon), periods: [], rel: null, grid: null }, store: st, obs: null, radar: v, lat, lon }, now);
  const cx = Math.floor((lon - b.west) / (b.east - b.west) * L.width), cy = Math.floor((my(b.north) - my(lat)) / (my(b.north) - my(b.south)) * L.height);
  const own = RC[q] === cy * L.width + cx; places++;
  for (const h of SN.hours) {
    const hs = B.hours.filter((x) => x.t >= H0 && x.t < H0 + h * H1); if (hs.length !== h) continue;
    const tl = hs.reduce((a, x) => a + (x.snow || 0), 0), m = V[h][q], d = Math.abs(tl - m); n++;
    if (own) { same++; if (!(d <= 0.0005)) bad.push(`${lat},${lon} next ${h} h: map ${m.toFixed(4)} in, place ${tl.toFixed(4)} in`); }
    else if (d > 0.0005) other.push(d);
  }
}
other.sort((a, c) => a - c);
const pct = (p) => other.length ? other[Math.min(other.length - 1, Math.floor(p * other.length))].toFixed(3) : '-';
console.log(`snow maps, radar ${L.issue}, store ${SN.store}: ${places} stations, ${n} totals compared; ${same} where the map's cell reads the station's radar cell`,
  `(gating), ${n - same} elsewhere: ${other.length} differ, median ${pct(0.5)} in, 95th percentile ${pct(0.95)} in, largest ${pct(1)} in (reported)`);
if (bad.length) console.log(`  differences: ${bad.length}, e.g. ${bad.slice(0, 3).join(' | ')}`);
const ok = !bad.length && places >= 100;
console.log(ok ? 'PASS: the snow maps are the places\' hourly snowfall summed' : `FAIL: ${bad.length} differences, ${places} stations compared`);
process.exit(ok ? 0 : 1);
