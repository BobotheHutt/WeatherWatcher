// The gate of the store's map file (docs/REDESIGN.md step 5c): store/<version>/regional.bin (pipeline/store.py reg_code) against the store
// as the Worker reads it (storePart) at the center of sampled pixels of the radar's regional grid, with the place's rules: the kind as
// worker/timeline.js hourKind (the type's shares; rain where there is none), the level of the hour's amount as site/app.js rateLevel
// (at least 0.01 in) or, for snow, snowRateLevel (at least 0.1 in).
//
//     node worker/regionalcheck.mjs STORE_OUT VERSION_PATH [SAMPLES]
//
// STORE_OUT is the store job's output folder (holding store/<version>/); VERSION_PATH is store/<version>. Exits 1 on any difference.
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { storePart } from './index.js';

const [out, vp, nS = '4000'] = process.argv.slice(2);
const files = new Map();
globalThis.fetch = async (url, o) => {
  const f = path.join(out, String(url).replace(/^https:\/\/data\.weatherwatcher\.net\//, ''));
  if (!files.has(f)) files.set(f, fs.readFileSync(f));
  const b = files.get(f);
  if (!o || !o.headers || !o.headers.Range) return new Response(b, { status: 200 });
  const [a, z] = o.headers.Range.slice(6).split('-').map(Number);
  return new Response(b.subarray(a, z + 1), { status: 206 });
};
const root = JSON.parse(fs.readFileSync(path.join(out, vp, 'meta.json'), 'utf8')), R = root.regional;
if (!R) { console.log('FAIL: no regional entry in', vp); process.exit(1); }
const A = zlib.inflateSync(fs.readFileSync(path.join(out, R.path))), HW = R.height * R.width;
if (A.length !== R.hours.length * HW) { console.log('FAIL: size', A.length); process.exit(1); }
// the regional grid (pipeline/nowcast.py: 55 to 20 N, 130 to 60 W, Web Mercator rows)
const LAT_TOP = 55, LAT_BOT = 20, LON_W = -130, LON_E = -60, my = (la) => Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360));
const lat = (y) => (2 * Math.atan(Math.exp(y)) - Math.PI / 2) * 180 / Math.PI, y0 = my(LAT_BOT), y1 = my(LAT_TOP);
const T = R.hours.map(Date.parse);
let seed = 12345; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
const ctx = { waitUntil() {} }, bad = [], kinds = [0, 0, 0], levels = [0, 0, 0, 0];
let n = 0, nv = 0, tries = 0, outside = 0;
while (n < +nS && tries < 50 * +nS) {
  tries++;
  const j = Math.floor(rnd() * R.height), i = Math.floor(rnd() * R.width), p = j * R.width + i;
  if (A[p] === 255) continue;
  const la = lat(y1 - (j + 0.5) * (y1 - y0) / R.height), lo = LON_W + (i + 0.5) * (LON_E - LON_W) / R.width;
  const st = await storePart(la, lo, { path: vp }, ctx);
  if (!st) { outside++; continue; }       // a cell without the NWS grid's temperature (the Worker has no store value there)
  n++;
  for (let k = 0; k < T.length; k++) {
    const h = st.hours.find((x) => x.t === T[k]); if (!h) { bad.push(`${la.toFixed(3)},${lo.toFixed(3)} ${R.hours[k]}: hour missing`); continue; }
    nv++;
    const typed = h.tsnow != null && h.tice != null;
    const kind = typed && h.tice >= 0.5 ? 2 : typed && h.tsnow + h.tice >= 0.5 ? 1 : 0;
    const q = Math.max(h.qpf ?? 0, 0.01), s = Math.max(h.snow ?? 0, 0.1);
    const lv = kind === 1 ? (s < 0.5 ? 1 : s <= 1 ? 2 : 3) : (q < 0.10 ? 1 : q <= 0.30 ? 2 : 3);
    const v = A[k * HW + p]; kinds[kind]++; levels[lv]++;
    if (v !== kind * 4 + lv) bad.push(`${la.toFixed(3)},${lo.toFixed(3)} ${R.hours[k]}: file ${v}, Worker ${kind * 4 + lv} (qpf ${h.qpf}, snow ${h.snow}, tsnow ${h.tsnow}, tice ${h.tice})`);
  }
}
console.log(`store map file ${vp}: ${n} pixels (${outside} more with no store value at their center), ${nv} pixel hours; kinds rain/snow/ice ${kinds.join('/')}, levels 1/2/3 ${levels.slice(1).join('/')}`);
console.log(bad.length ? `FAIL: ${bad.length} differences, e.g. ${bad.slice(0, 3).join(' | ')}` : 'PASS: the file is the store as the Worker reads it');
process.exit(bad.length ? 1 : 0);
