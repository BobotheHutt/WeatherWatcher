// The gate of the radar part at the places (docs/REDESIGN.md step 5d): what the timeline says at each place against the radar run's own
// frames, and (step 5c) each wet step of the change to the NBM against the map's kind and level at the place.
//
//     node worker/radarcheck.mjs LONG_DIR PIXELS.json [STORE_PATH] [MIRROR_DIR]
//
// LONG_DIR holds radar/soon/latest.json and radar/v3/<issue>/soon.bin as pipeline/soon.py wrote them; PIXELS.json is pipeline/radarref.py's
// output: for each place, its cell, the code of every step read from the published frames (precip/ PNGs, to 120 minutes) and each hour's
// chance computed again with the research code. For each place the Worker's reader (soonPart) and the timeline (build, with the store at
// STORE_PATH when given) must give: every step's code equal to the frame's pixel, each hour's chance equal to the reference, an hour wet
// exactly when one of its steps is, and the timeline's own checks passing. Exits 1 on any difference.
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { soonPart, storePart } from './index.js';
import { build } from './timeline.js';

const [longDir, refPath, storePath, mirror = path.join(longDir, 'mirror')] = process.argv.slice(2);
const L = JSON.parse(fs.readFileSync(path.join(longDir, 'radar', 'soon', 'latest.json'), 'utf8'));
const REF = JSON.parse(fs.readFileSync(refPath, 'utf8'));
const now = Date.parse(L.issue) + 10 * 60e3;
Date.now = () => now;
const files = new Map();
const local = (rel) => {
  const p0 = path.join(longDir, rel); if (fs.existsSync(p0)) return p0;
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
const ctx = { waitUntil() {} }, H1 = 3600e3;
const tzOf = (lon) => lon < -150 ? 'Pacific/Honolulu' : lon < -129 ? 'America/Anchorage' : lon < -114 ? 'America/Los_Angeles' : lon < -101 ? 'America/Denver'
  : lon < -87 ? 'America/Chicago' : lon > -68 && lon < -64 ? 'America/Puerto_Rico' : 'America/New_York';
const bad = new Map(), note = (k, s) => { if (!bad.has(k)) bad.set(k, []); bad.get(k).push(s); };
let nShown = 0, n = 0, nSteps = 0, nHours = 0, nTl = 0, nWetH = 0, nWetS = 0, nMapWet = 0, nModel = 0, nModel50 = 0;
const stat = { today: [], src: {} };
for (const r of REF.places) {
  const P = `${r.lat},${r.lon}`;
  const v = await soonPart(r.lat, r.lon, { issue: L.issue, soon: L }, ctx);
  if (!v || !v.steps) { note('no radar part', P); continue; }
  n++;
  v.steps.forEach((s, i) => { nSteps++; if (s.code !== r.codes[i]) note('step code', `${P} ${s.minutes} min: Worker ${s.code}, frame ${r.codes[i]}`); });
  v.hours.forEach((h, k) => { nHours++; if (h.chance !== r.hours[k]) note('hour chance', `${P} H+${k + 1}: Worker ${h.chance}, reference ${r.hours[k]}`); });
  if (L.amounts) v.hours.forEach((h, k) => { const x = h.amt == null ? 255 : Math.round(h.amt * L.amounts); if (x !== r.amounts[k]) note('amount scaling', `${P} H+${k + 1}: Worker ${x}, reference ${r.amounts[k]}`); });
  if (!storePath) continue;
  const st = await storePart(r.lat, r.lon, { path: storePath }, ctx);
  if (!st) continue;
  const B = build({ fc: { tz: tzOf(r.lon), periods: [], rel: null, grid: null }, store: st, obs: null, radar: v, lat: r.lat, lon: r.lon }, now);
  nTl++;
  if (B.checks.length) note('timeline checks', `${P}: ${B.checks.join('; ')}`);
  for (const h of B.hours) { if (h.popSrc && h.popSrc.startsWith('radar')) stat.src[h.popSrc] = (stat.src[h.popSrc] || 0) + 1; if (h.wet) nWetH++; }
  // what the timeline shows (2026-12-22): every hour H+1 to H+5 with a reference chance and no wet step shows that chance
  const h1 = Math.floor(Date.parse(L.issue) / H1) * H1 + H1;
  r.hours.forEach((c, k) => {
    if (c == null) return;
    const h = B.hours.find((x) => x.t === h1 + k * H1); if (!h || (h.wet && k === 0)) return;   // H+2 on show the chance even when wet
    nShown++; if (h.pop !== c) note('hour shown', `${P} H+${k + 1}: timeline ${h.pop}% (${h.popSrc}), reference ${c}%`);
  });
  nWetS += B.radar.steps.filter((s) => s.wet).length;
  // step 5c: each wet step of the change to the NBM against what the map draws at the place (the store hour at the place's cell, by the
  // rules of pipeline/store.py reg_code, checked against the images by worker/regionalcheck.mjs): the step's kind and its hour's level
  for (const s of B.radar.steps.filter((x) => x.src === 'transition' && x.wet)) {
    const t = Math.floor(s.t / H1) * H1, raw = st.hours.find((x) => x.t === t), h = B.hours.find((x) => x.t === t);
    if (!raw || !h) { note('map hour', `${P} ${s.minutes} min: no store hour`); continue; }
    nMapWet++;
    const typed = raw.tsnow != null && raw.tice != null, mk = typed && raw.tice >= 0.5 ? 2 : typed && raw.tsnow + raw.tice >= 0.5 ? 1 : 0;
    const q = Math.max(raw.qpf ?? 0, 0.01), sn = Math.max(raw.snow ?? 0, 0.1), ml = mk === 1 ? (sn < 0.5 ? 1 : sn <= 1 ? 2 : 3) : (q < 0.10 ? 1 : q <= 0.30 ? 2 : 3);
    const ty = s.type || { rain: 1, snow: 0, ice: 0 }, k = ty.ice >= 0.5 ? 2 : ty.snow + ty.ice >= 0.5 ? 1 : 0;
    if (k !== mk) { note('map kind', `${P} ${s.minutes} min: map ${mk}, place ${k}`); continue; }
    const lv = k === 1 ? (h.snow < 0.5 ? 1 : h.snow <= 1 ? 2 : 3) : (h.qpf < 0.10 ? 1 : h.qpf <= 0.30 ? 2 : 3);
    if (lv !== ml) note('map level', `${P} ${s.minutes} min: map level ${ml}, place level ${lv} (${h.qpf} in, ${h.snow} in snow)`);
  }
  // step 6: the model hours after the radar part to 48 hours, as the map draws them from the store hour at the place's cell (rule 3: wet
  // where the chance is 50% or more; the cloud cover): the timeline's hour must show the same chance class and cover
  const hm = Math.floor(Date.parse(L.issue) / H1) * H1 + 6 * H1;
  for (const h of B.hours.filter((x) => x.t >= hm && x.t <= hm + 42 * H1)) {
    const raw = st.hours.find((x) => x.t === h.t); if (!raw) { note('model hour', `${P} ${new Date(h.t).toISOString()}: no store hour`); continue; }
    nModel++; if ((raw.pop ?? 0) >= 50) nModel50++;
    const own = h.popHour ?? h.pop;      // the hour's own chance, not its block's
    if ((own >= 50) !== ((raw.pop ?? 0) >= 50)) note('model chance', `${P} ${new Date(h.t).toISOString()}: map ${raw.pop}%, place ${own}%`);
    if ((h.sky ?? null) !== (raw.sky ?? null)) note('model cover', `${P} ${new Date(h.t).toISOString()}: map ${raw.sky}%, place ${h.sky}%`);
  }
  const A = build({ fc: { tz: tzOf(r.lon), periods: [], rel: null, grid: null }, store: st, obs: null, lat: r.lat, lon: r.lon }, now);
  const d = B.days[0], d0 = A.days[0]; if (d && d0) stat.today.push([d.popSrc, d.pop, d0.pop, !!(B.radar.steps.find((s) => s.minutes === 0) || {}).wet]);
}
console.log(`radar part ${L.issue}: ${n} places, ${nSteps} steps and ${nHours} hours compared; ${nTl} timelines built, ${nShown} hours shown checked, ${nWetH} wet hours, ${nWetS} wet steps; ${nMapWet} wet steps of the change compared with the map; ${nModel} model hours (${nModel50} at 50% or more) compared with the map`);
console.log('hour chances by source', stat.src, '; today by source', stat.today.reduce((o, [s]) => (o[s] = (o[s] || 0) + 1, o), {}));
{ // what the radar part changes in today's chance (reported, not gating)
  const T = stat.today.filter((x) => x[0] === 'radar-day'), m = (a) => a.length ? +(a.reduce((q, v) => q + v, 0) / a.length).toFixed(1) : null;
  const wet = T.filter((x) => x[3]), dry = T.filter((x) => !x[3]);
  console.log(`today's chance with the radar part (${T.length} places): mean ${m(T.map((x) => x[1]))}% against ${m(T.map((x) => x[2]))}% without;`,
    `wet now: ${wet.length} places, ${m(wet.map((x) => x[1]))}% against ${m(wet.map((x) => x[2]))}%; dry now: ${m(dry.map((x) => x[1]))}% against ${m(dry.map((x) => x[2]))}%;`,
    `mean absolute change ${m(T.map((x) => Math.abs(x[1] - x[2])))} points`);
}
let nbad = 0;
for (const [k, list] of bad) { nbad += list.length; console.log(`  ${k}: ${list.length}, e.g.`, list.slice(0, process.env.ALL ? 1e9 : 3).join(' | ')); }
console.log(nbad ? `FAIL: ${nbad} differences` : 'PASS: the steps are the frames, the hours the reference, and the timelines pass their checks');
process.exit(nbad ? 1 : 0);
