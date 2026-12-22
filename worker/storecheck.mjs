// The gate of the store (docs/REDESIGN.md steps 3 and 4b): what the Worker reads from the store, place by place, against the store's rules
// computed again at each place.
//
//     node worker/storecheck.mjs STORE_DIR REF.json [MIRROR_DIR] [OLD_STORE_PATH]
//
// STORE_DIR holds store/<version>/ as pipeline/store.py wrote it; REF.json is its --places output: for each place, the hours, the highs and
// lows and the NBM windows as the store's rules give them, computed hour by hour from the inputs at the place's cell apart from the
// vectorized compose (ref_place in pipeline/store.py). For each place the Worker's own reader (storePart) reads the store, and every value
// must equal the reference: temperatures, dew point, wind and gust within 0.011 (the store keeps hundredths), cloud cover and direction
// within 0.5 (whole numbers), amounts within 0.0001 in, the rest exactly. A gust present in one and not the other within 0.02 of the wind
// is a threshold (the rule "a gust not above the wind is none" on hundredths) and reported, not gating. Then the timeline is built from the
// store with the Worker's code at 10 minutes after the compose, and its own checks (check() in worker/timeline.js) must pass.
// With OLD_STORE_PATH (store/<version> of the bucket), the timeline is also built from that version and the differences reported (what
// the page changes), not gating.
// Files of the bucket are read from MIRROR_DIR when there (fetched once and kept there otherwise). Exits 1 on any gating difference.
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { storePart } from './index.js';
import { build } from './timeline.js';

const [storeDir, refPath, mirror = path.join(storeDir, 'mirror'), oldPath] = process.argv.slice(2);
const R = JSON.parse(fs.readFileSync(refPath, 'utf8')), V = R.meta.version;
const meta = JSON.parse(fs.readFileSync(path.join(storeDir, 'store', V, 'meta.json'), 'utf8'));
const now = Date.parse(meta.composed) + 10 * 60e3;
Date.now = () => now;
const files = new Map();
const local = (rel) => {
  if (rel.startsWith(`store/${V}/`)) return path.join(storeDir, rel);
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
const ctx = { waitUntil() {} };
const H1 = 3600e3;
const tzOf = (lon) => lon < -150 ? 'Pacific/Honolulu' : lon < -129 ? 'America/Anchorage' : lon < -114 ? 'America/Los_Angeles' : lon < -101 ? 'America/Denver'
  : lon < -87 ? 'America/Chicago' : lon > -68 && lon < -64 ? 'America/Puerto_Rico' : 'America/New_York';
const TOL = { temp: 0.011, dpt: 0.011, wind: 0.011, gust: 0.011, sky: 0.5, wdir: 0.5, qpf: 1e-4, snow: 1e-4, tsnow: 6e-4, tice: 6e-4, fogp: 0, pop: 0, popm: 0, fall: 0, thunder: 0, hilo: 0.011, windows: 0 };
const bad = new Map(), worst = new Map(), threshold = [];
const note = (k, s) => { if (!bad.has(k)) bad.set(k, []); bad.get(k).push(s); };
let nPlaces = 0, nVals = 0;
function same(k, a, b) {
  nVals++;
  if (a == null || b == null) return a == null && b == null;
  if (typeof a === 'object') return JSON.stringify(a) === JSON.stringify(b);
  const d = k === 'wdir' ? Math.abs(((a - b) % 360 + 540) % 360 - 180) : Math.abs(a - b);
  if (TOL[k] != null) worst.set(k, Math.max(worst.get(k) || 0, d));
  return d <= (TOL[k] ?? 0) + 1e-9;
}
const diff = { n: 0 }, dsum = new Map();
for (const ref of R.places) {
  if (!ref) continue;
  const P = `${ref.place[0]},${ref.place[1]}`, [lat, lon] = ref.place;
  const st = await storePart(lat, lon, { path: `store/${V}` }, ctx);
  if (!ref.expect) { if (st && st.area === ref.domain) note('a store value where the NWS grid has none', P); continue; }
  if (!st) { note('no store value', P); continue; }
  nPlaces++;
  const want = new Map(ref.expect.hours.map((x) => [x.t * H1, x]));
  for (const h of st.hours) {
    const x = want.get(h.t);
    if (!x) { note('hours', `${P} ${new Date(h.t).toISOString()}: not in the reference`); continue; }
    for (const k of ['temp', 'dpt', 'wind', 'gust', 'wdir', 'sky', 'pop', 'psrc', 'src', 'tcode', 'thunder', 'wx', 'qpf', 'snow', 'tsnow', 'tice', 'fog', 'fogp', 'popm', 'fall']) {
      if (k === 'fog' && !('fog' in h)) { note('fog', `${P}: the store has no type shares or fog`); break; }
      if (same(k, h[k], x[k])) continue;
      if (k === 'gust' && (h.gust == null) !== (x.gust == null) && Math.abs((h.gust ?? x.gust) - (h.wind ?? x.wind)) <= 0.02) {
        threshold.push(`${P} ${new Date(h.t).toISOString()} gust ${h.gust} / ${x.gust} at wind ${h.wind}`); continue;
      }
      note(k, `${P} ${new Date(h.t).toISOString()}: store ${JSON.stringify(h[k])}, reference ${JSON.stringify(x[k])}`);
    }
    want.delete(h.t);
  }
  if (want.size) note('hours', `${P}: ${want.size} hours of the reference not in the store`);
  const m = JSON.parse(fs.readFileSync(path.join(storeDir, 'store', V, st.area, 'meta.json'), 'utf8'));
  st.hilo.forEach((x, q) => { if (!same('hilo', x.v, ref.expect.hilo[q])) note('hilo', `${P} ${x.kind} ${new Date(x.a).toISOString()}: ${x.v} / ${ref.expect.hilo[q]}`); });
  const wv = new Map(st.windows.map((w) => [w.a + '/' + w.b, w.v]));
  m.windows.forEach(([a, b], q) => { const v = wv.get(Date.parse(a) + '/' + Date.parse(b)) ?? null;
    if (!same('windows', v, ref.expect.windows[q])) note('windows', `${P} ${a}: ${v} / ${ref.expect.windows[q]}`); });
  // the timeline from the store, with its own checks
  const tz = tzOf(lon), fc = { tz, periods: [], rel: null, grid: null };
  const B = build({ fc, store: st, obs: null, lat, lon }, now);
  if (B.checks.length) note('timeline checks', `${P}: ${B.checks.join('; ')}`);
  if (oldPath) {
    const old = await storePart(lat, lon, { path: oldPath }, ctx);
    if (old) {
      const A = build({ fc, store: old, obs: null, lat, lon }, now);
      const by = new Map(A.hours.map((h) => [h.t, h]));
      for (const h of B.hours) {
        const a = by.get(h.t); if (!a) continue;
        const day = Math.floor((h.t - now) / (24 * H1));
        for (const k of ['temp', 'dpt', 'wind', 'sky', 'pop', 'qpf']) {
          if (a[k] == null || h[k] == null) continue;
          const key = `${k} day ${day}`, s = dsum.get(key) || [0, 0]; s[0] += Math.abs(a[k] - h[k]); s[1]++; dsum.set(key, s);
        }
      }
      diff.n++;
    }
  }
}
console.log(`store ${V}: ${nPlaces} places, ${nVals} values compared; largest differences`, Object.fromEntries([...worst].map(([k, v]) => [k, +v.toFixed(6)])));
console.log(`thresholds (reported, not gating): ${threshold.length}`, threshold.slice(0, 5));
if (oldPath) {
  console.log(`against ${oldPath} at ${diff.n} places (reported, not gating), mean absolute difference of the hours by day from now:`);
  const rows = {};
  for (const [k, [s, n]] of dsum) { const [f, , d] = k.split(' '); (rows[f] = rows[f] || {})[`day ${d}`] = +(s / n).toFixed(2); }
  console.log(rows);
}
let nbad = 0;
for (const [k, list] of bad) { nbad += list.length; console.log(`  ${k}: ${list.length} differences, e.g.`, list.slice(0, 3).join(' | ')); }
console.log(nbad ? `FAIL: ${nbad} differences` : 'PASS: the Worker reads from the store what the rules give, at every place, and the timelines pass their checks');
process.exit(nbad ? 1 : 0);
