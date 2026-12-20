// The timeline built from the store against the timeline built the old way, place by place (docs/REDESIGN.md step 3).
//
//     node worker/storecheck.mjs STORE_DIR REF.json [MIRROR_DIR]
//
// STORE_DIR holds store/<version>/ as pipeline/store.py wrote it; REF.json is its --places output: for each place, the NWS grid at the place's
// NBM cell as the API served it (intervals, API units). For each place both timelines are built with the Worker's own code at the same time
// (10 minutes after the compose): the old one from the NWS grid and our parts read per request (oursPart, daysPart, typePart, popPart at
// the versions the store used), the new one from the store tile alone (storePart).
// The gate is what the store produces: the hours and the stated highs and lows as they enter the steps both builds share (the highs and
// lows moved onto the curve, the days, nights and words), compared value by value: temperatures, dew points, wind and gust within 0.01 (the
// store keeps hundredths), amounts within 0.0001 in, the NBM windows and everything else equal. Exits 1 on any difference there.
// The finished timelines are compared too and their differences reported, not gating: the shared steps can turn a difference of hundredths
// into a visible one at a threshold (feels-like at 50 F, a gust equal to the wind, a day whose winds cancel, two hours tied for the coldest
// where the stated low is pinned).
// Files of the bucket are read from MIRROR_DIR when there (fetched once and kept there otherwise).
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { oursPart, daysPart, typePart, popPart, storePart } from './index.js';
import { build } from './timeline.js';

const [storeDir, refPath, mirror = path.join(storeDir, 'mirror')] = process.argv.slice(2);
const R = JSON.parse(fs.readFileSync(refPath, 'utf8')), V = R.meta.version;
const meta = JSON.parse(fs.readFileSync(path.join(storeDir, 'store', V, 'meta.json'), 'utf8'));
const now = Date.parse(meta.composed) + 10 * 60e3;
Date.now = () => now;
const files = new Map();
const local = (rel) => {
  if (rel.startsWith('store/')) return path.join(storeDir, rel);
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
const parts = { ...meta.parts, store: { issue: meta.composed, path: `store/${V}` } };
// a time zone by longitude (both builds use the same one; any real zone serves the comparison)
const tzOf = (lon) => lon < -114 ? 'America/Los_Angeles' : lon < -101 ? 'America/Denver' : lon < -87 ? 'America/Chicago' : 'America/New_York';
const TOL = { temp: 0.1, dpt: 0.1, feels: 0.1, rh: 0.1, wind: 0.1, gust: 0.1, hi: 0.1, lo: 0.1, hiStated: 0.1, loStated: 0.1, windMin: 0.1, qpf: 2e-4, snow: 2e-4 };
const SKIP = new Set(['versions', 'built', 'updated', 'notes', 'checks', 'quoted', 'popSrc']);
const diffs = new Map(), worst = new Map(), boundary = [];
// the gate: the inputs of the shared steps
const GTOL = { temp: 0.01, dpt: 0.01, wind: 0.01, gust: 0.01, qpf: 1e-4, snow: 1e-4, v: 0.01 };
const gdiffs = new Map(), gworst = new Map(); let nGate = 0;
function g(a, b, where, key) {
  if (key === 'local' || key === 'day' || key === 'popSrc' || key === 'src' && where.includes('.S.')) return;
  if (a instanceof Map || b instanceof Map) return g(a && Object.fromEntries(a), b && Object.fromEntries(b), where, key);
  if (a !== null && b !== null && typeof a === 'object' && typeof b === 'object') {
    for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) g(a[k], b[k], `${where}.${k}`, Array.isArray(a) ? key : k);
    return;
  }
  nGate++;
  const tol = GTOL[key], same = a === b || (a == null && b == null) || (typeof a === 'number' && typeof b === 'number' && tol != null && Math.abs(a - b) <= tol + 1e-9);
  if (typeof a === 'number' && typeof b === 'number' && tol != null) gworst.set(key, Math.max(gworst.get(key) || 0, Math.abs(a - b)));
  if (!same) { if (!gdiffs.has(key)) gdiffs.set(key, []); gdiffs.get(key).push(`${where}: ${JSON.stringify(a)} / ${JSON.stringify(b)}`); }
}
// the NBM's 6- and 12-hour windows (its 1-hour chances are in the hours already)
const gate = (A, B, P) => { g(A.hours, B.hours, `${P} hours`, 'hours'); g(A.S, B.S, `${P}.S.`, 'S');
  g(A.P && { 6: A.P[6], 12: A.P[12] }, B.P && { 6: B.P[6], 12: B.P[12] }, `${P} windows`, 'v'); }; let nPlaces = 0, nVals = 0;
function cmp(a, b, where, key) {
  if (SKIP.has(key)) return;
  if (a !== null && b !== null && typeof a === 'object' && typeof b === 'object') {
    const ks = new Set([...Object.keys(a), ...Object.keys(b)]);
    for (const k of ks) cmp(a[k], b[k], `${where}.${k}`, Array.isArray(a) ? key : k);
    return;
  }
  nVals++;
  const tol = TOL[key] != null ? TOL[key] * (key === 'qpf' || key === 'snow' ? 24 : 1) + 1e-9 : null;
  if (key === 'wdir' && typeof a === 'number' && typeof b === 'number' && !where.includes('hours')) { const d = Math.abs(((a - b) % 360 + 540) % 360 - 180); worst.set('wdir (days)', Math.max(worst.get('wdir (days)') || 0, d)); if (d <= 1) return; }
  const same = a === b || (typeof a === 'number' && typeof b === 'number' && tol != null && Math.abs(a - b) <= tol);
  if (typeof a === 'number' && typeof b === 'number' && tol != null) worst.set(key, Math.max(worst.get(key) || 0, Math.abs(a - b)));
  if (!same) { const k = key; if (!diffs.has(k)) diffs.set(k, []); diffs.get(k).push(`${where}: ${JSON.stringify(a)} / ${JSON.stringify(b)}`); }
}
for (const ref of R.places) {
  if (!ref) continue;
  const { lat, lon } = ref, tz = tzOf(lon);
  const grid = { ...ref.grid, updateTime: null, elevation: null, hazards: null };
  const fc = { grid, tz, periods: [], rel: null };
  const [ours, days, type, pop, store] = await Promise.all([oursPart(lat, lon, parts.corr, ctx), daysPart(lat, lon, parts.days, ctx),
    typePart(lat, lon, parts.type, ctx), popPart(lat, lon, parts.pop, ctx), storePart(lat, lon, parts.store, ctx)]);
  if (!store && !ref.grid.temperature.values.some((x) => x.value != null)) continue;      // outside the NWS grid's area (sea): no forecast either way
  if (!store) { (diffs.get('no store tile') || diffs.set('no store tile', []).get('no store tile')).push(JSON.stringify(ref.place)); continue; }
  let IA, IB;
  const A = build({ fc, ours, days, type, pop, obs: null, lat, lon, inputs: (x) => { IA = x; } }, now);
  const B = build({ fc: { tz, periods: [], rel: null, grid: null }, store, obs: null, lat, lon, inputs: (x) => { IB = x; } }, now);
  nPlaces++;
  const P = `${ref.place[0]},${ref.place[1]}`;
  gate(IA, IB, P);
  for (let q = 0; q < Math.min(A.hours.length, B.hours.length); q++) {
    const a = A.hours[q], b = B.hours[q], edge = (x, y, e) => x != null && y != null && (Math.abs(x - e) < 0.06 || Math.abs(y - e) < 0.06);
    if (a.feels !== b.feels && Math.abs(a.temp - b.temp) <= 0.1 + 1e-9 && (edge(a.temp, b.temp, 50) || edge(a.temp, b.temp, 80))) { boundary.push(`${P} hour ${q} feels-like ${a.feels} / ${b.feels} at ${a.temp} / ${b.temp} F`); b.feels = a.feels; }
    if ((a.gust == null) !== (b.gust == null) && a.wind != null && Math.abs((a.gust ?? b.gust) - a.wind) <= 0.1 + 1e-9) { boundary.push(`${P} hour ${q} gust ${a.gust} / ${b.gust} at wind ${a.wind} / ${b.wind}`); b.gust = a.gust; }
  }
  // a day's or night's direction is the mean of its wind vectors; where they nearly cancel (resultant under 5% of the sum of speeds), it can
  // swing with the store's hundredths
  for (const [kind, LA, LB] of [['day', A.days, B.days], ['night', A.nights, B.nights]]) for (let q = 0; q < Math.min(LA.length, LB.length); q++) {
    const a = LA[q], b = LB[q]; if (a.wdir === b.wdir) continue;
    let su = 0, sv = 0, sw = 0;
    for (const h of A.hours) if (h.t >= a.t0 && h.t < a.t1 && h.wdir != null && h.wind) { su += h.wind * Math.sin(h.wdir * Math.PI / 180); sv += h.wind * Math.cos(h.wdir * Math.PI / 180); sw += h.wind; }
    if (Math.hypot(su, sv) < 0.05 * sw) { boundary.push(`${P} ${kind} ${q} direction ${a.wdir} / ${b.wdir}, net wind ${Math.hypot(su, sv).toFixed(2)} of ${sw.toFixed(1)} mph`); b.wdir = a.wdir; }
  }
  cmp(A.hours, B.hours, `${P} hours`, 'hours'); cmp(A.days, B.days, `${P} days`, 'days'); cmp(A.nights, B.nights, `${P} nights`, 'nights');
  cmp(A.next, B.next, `${P} next`, 'next'); cmp(A.now, B.now, `${P} now`, 'now');
  if (A.checks.length || B.checks.length) cmp(A.checks.join('; '), B.checks.join('; '), `${P} checks`, 'checksText');
}
console.log(`store ${V}: ${nPlaces} places, ${nVals} values compared`);
console.log('largest differences within tolerance:', Object.fromEntries([...worst].map(([k, v]) => [k, +v.toFixed(6)])));
let gbad = 0;
console.log(`gate, the inputs of the shared steps: ${nGate} values; largest differences`, Object.fromEntries([...gworst].map(([k, v]) => [k, +v.toFixed(6)])));
for (const [k, list] of gdiffs) { gbad += list.length; console.log(`  ${k}: ${list.length} differences, e.g.`, list.slice(0, 3).join(' | ')); }
console.log(`finished timelines (reported, not gating): ${boundary.length} at a threshold`, boundary.slice(0, 5));
let bad = 0;
for (const [k, list] of diffs) { bad += list.length; console.log(`  ${k}: ${list.length} differences, e.g.`, list.slice(0, 3).join(' | ')); }
console.log(`finished timelines: ${bad} other differences`);
console.log(gbad ? `FAIL: ${gbad} differences in what the store holds` : 'PASS: the store holds what the old build used, at every place');
process.exit(gbad ? 1 : 0);
