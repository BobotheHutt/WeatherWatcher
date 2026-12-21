// The gate of the store's map images (docs/REDESIGN.md steps 5c and 6): store/<version>/map/<hour>.png and cover/<hour>.png (pipeline/store.py
// reg_code) against the store as the Worker reads it (storePart) at sampled points and at the given places, with the place's rules: the
// chance class (the hour's chance // 5: 10 or more exactly when the hour shows 50% or more, rule 3), the kind as worker/timeline.js hourKind
// (the type's shares; rain where there is none), the level of the hour's amount as site/app.js rateLevel (at least 0.01 in) or, for snow,
// snowRateLevel (at least 0.1 in), and the cloud cover. The map reads each point's value at the cell lccIJ gives, rounded, as the Worker
// does; the images hold 255 where the Worker has no store value.
//
//     node worker/regionalcheck.mjs STORE_OUT VERSION_PATH [PLACES.json] [SAMPLES]
//
// STORE_OUT is the store job's output folder (holding store/<version>/); VERSION_PATH is store/<version>. Exits 1 on any difference.
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { storePart, lccIJ } from './index.js';

const [out, vp, placesPath, nS = '3000'] = process.argv.slice(2);
const files = new Map();
globalThis.fetch = async (url, o) => {
  const f = path.join(out, String(url).replace(/^https:\/\/data\.weatherwatcher\.net\//, ''));
  if (!files.has(f)) files.set(f, fs.readFileSync(f));
  const b = files.get(f);
  if (!o || !o.headers || !o.headers.Range) return new Response(b, { status: 200 });
  const [a, z] = o.headers.Range.slice(6).split('-').map(Number);
  return new Response(b.subarray(a, z + 1), { status: 206 });
};
// an 8-bit grayscale PNG (as Pillow writes mode L) -> {w, h, px}
function png(buf) {
  let p = 8, w, h, idat = [];
  while (p < buf.length) {
    const n = buf.readUInt32BE(p), t = buf.toString('latin1', p + 4, p + 8), d = buf.subarray(p + 8, p + 8 + n);
    if (t === 'IHDR') { w = d.readUInt32BE(0); h = d.readUInt32BE(4); if (d[8] !== 8 || d[9] !== 0 || d[12] !== 0) throw new Error('not 8-bit gray'); }
    if (t === 'IDAT') idat.push(d);
    p += 12 + n;
  }
  const raw = zlib.inflateSync(Buffer.concat(idat)), px = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) {
    const f = raw[y * (w + 1)], r = raw.subarray(y * (w + 1) + 1, (y + 1) * (w + 1)), o = y * w;
    for (let x = 0; x < w; x++) {
      const a = x ? px[o + x - 1] : 0, b = y ? px[o - w + x] : 0, c = x && y ? px[o - w + x - 1] : 0;
      const pr = () => { const q = a + b - c, pa = Math.abs(q - a), pb = Math.abs(q - b), pc = Math.abs(q - c); return pa <= pb && pa <= pc ? a : pb <= pc ? b : c; };
      px[o + x] = (r[x] + [0, a, b, (a + b) >> 1, f === 4 ? pr() : 0][f]) & 255;
    }
  }
  return { w, h, px };
}
const root = JSON.parse(fs.readFileSync(path.join(out, vp, 'meta.json'), 'utf8')), M = root.map;
if (!M) { console.log('FAIL: no map entry in', vp); process.exit(1); }
const g = M.grid, img = M.names.map((n) => png(fs.readFileSync(path.join(out, M.base, n + '.png'))));
const cimg = M.names.map((n) => png(fs.readFileSync(path.join(out, M.cover, n + '.png'))));
if (img.concat(cimg).some((x) => x.w !== g.nx || x.h !== g.ny)) { console.log('FAIL: image size'); process.exit(1); }
const T = M.hours.map(Date.parse);
let seed = 12345; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
const pts = [];
if (placesPath) for (const s of JSON.parse(fs.readFileSync(placesPath, 'utf8'))) pts.push(Array.isArray(s) ? [+s[0], +s[1], 'place'] : [+s.lat, +s.lon, 'place']);      // [lat, lon] or {lat, lon}
for (let k = 0; k < +nS; k++) pts.push([24 + rnd() * 26, -125 + rnd() * 58, 'sample']);
const ctx = { waitUntil() {} }, bad = [], kinds = [0, 0, 0], levels = [0, 0, 0, 0];
let n = 0, nv = 0, none = 0, outside = 0, n50 = 0;
for (const [la, lo, kind0] of pts) {
  let [j, i] = lccIJ(g, la, lo); j = Math.round(j); i = Math.round(i);
  if (j < 0 || i < 0 || j >= g.ny || i >= g.nx) { outside++; continue; }
  const st = await storePart(la, lo, { path: vp }, ctx), area = st && st.area;
  if (!st || area !== 'conus') {          // no store value of the contiguous US here: the image must hold 255 in every hour
    none++;
    if (!st) for (let k = 0; k < T.length; k++) for (const [nm, I] of [['map', img], ['cover', cimg]]) if (I[k].px[j * g.nx + i] !== 255) bad.push(`${la.toFixed(3)},${lo.toFixed(3)} ${M.hours[k]}: ${nm} ${I[k].px[j * g.nx + i]}, Worker none`);
    continue;
  }
  n++;
  for (let k = 0; k < T.length; k++) {
    const h = st.hours.find((x) => x.t === T[k]); if (!h) { bad.push(`${la.toFixed(3)},${lo.toFixed(3)} ${M.hours[k]}: hour missing`); continue; }
    nv++;
    const typed = h.tsnow != null && h.tice != null;
    const kind = typed && h.tice >= 0.5 ? 2 : typed && h.tsnow + h.tice >= 0.5 ? 1 : 0;
    const q = Math.max(h.qpf ?? 0, 0.01), s = Math.max(h.snow ?? 0, 0.1);
    const lv = kind === 1 ? (s < 0.5 ? 1 : s <= 1 ? 2 : 3) : (q < 0.10 ? 1 : q <= 0.30 ? 2 : 3);
    const pc = Math.floor(Math.min(100, Math.max(0, h.pop ?? 0)) / 5), want = 12 * pc + kind * 4 + lv;
    const v = img[k].px[j * g.nx + i]; kinds[kind]++; levels[lv]++; if (pc >= 10) n50++;
    if (v !== want) bad.push(`${kind0} ${la.toFixed(3)},${lo.toFixed(3)} ${M.hours[k]}: image ${v}, Worker ${want} (pop ${h.pop}, qpf ${h.qpf}, snow ${h.snow}, tsnow ${h.tsnow}, tice ${h.tice})`);
    const cv = cimg[k].px[j * g.nx + i], cw = h.sky == null ? 255 : Math.round(h.sky);
    if (cv !== cw) bad.push(`${kind0} ${la.toFixed(3)},${lo.toFixed(3)} ${M.hours[k]}: cover ${cv}, Worker ${h.sky}`);
  }
}
console.log(`store map ${vp}: ${n} points with a store value (${none} without, ${outside} outside the grid), ${nv} point hours;`,
  `${n50} at 50% or more; kinds rain/snow/ice ${kinds.join('/')}, levels 1/2/3 ${levels.slice(1).join('/')}`);
console.log(bad.length ? `FAIL: ${bad.length} differences, e.g. ${bad.slice(0, 3).join(' | ')}` : 'PASS: the images are the store as the Worker reads it');
process.exit(bad.length ? 1 : 0);
