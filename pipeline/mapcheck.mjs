// The map at a fixed list of places against what the place shows (docs/SYSTEM.md 10.4; docs/REDESIGN.md step 1c), part 2 of 2.
//
//     node pipeline/mapcheck.mjs EXPECTED.json SOON_LATEST.json LONG_DIR
//
// EXPECTED.json is part 1's (pipeline/mapcheck.py): for each place, the map's pixel in each frame. Here each place is read from the 90-minute
// file just written (LONG_DIR/<soon file>) with the Worker's own code (soonPart in worker/index.js, its reads of the bucket served from the
// local file), and the place's values are compared with the map's: covered and the reflectivity (radar frame), the precipitation estimate
// (its frame's red byte), and outside the radar area no series. Exits 1 on any difference, after printing the first few.
import fs from 'node:fs';
import path from 'node:path';
import { soonPart } from '../worker/index.js';

const [expPath, latestPath, longDir] = process.argv.slice(2);
const E = JSON.parse(fs.readFileSync(expPath, 'utf8')), L = JSON.parse(fs.readFileSync(latestPath, 'utf8'));
// read as a page would a minute after the run (soonPart answers nothing for a run over 30 minutes old; here only the values are compared)
Date.now = () => Date.parse(L.issue) + 60e3;
const files = new Map();
globalThis.fetch = async (url, o) => {
  const rel = String(url).replace(/^https:\/\/data\.weatherwatcher\.net\//, '');
  if (!files.has(rel)) files.set(rel, fs.readFileSync(path.join(longDir, rel)));
  const b = files.get(rel), [a, z] = o.headers.Range.slice(6).split('-').map(Number);
  return new Response(b.subarray(a, z + 1), { status: 206 });
};
const bad = [];
if (L.issue !== E.issued) bad.push(`the 90-minute file is for ${L.issue}, the map for ${E.issued}`);
if (JSON.stringify(L.frames.map((f) => f.name)) !== JSON.stringify(E.frames)) bad.push('the 90-minute file and the map have different frames');
const ctx = { waitUntil() {} };
let n = 0;
for (const p of E.places) {
  if (bad.length > 20) break;
  const v = await soonPart(p.lat, p.lon, { issue: L.issue, soon: L }, ctx);
  if (!v) { bad.push(`${p.id}: no answer for the place`); continue; }
  if (!p.inside) { if (v.series !== null) bad.push(`${p.id}: outside the map, but a series`); continue; }
  if (!v.series) { bad.push(`${p.id}: inside the map, but no series`); continue; }
  n++;
  E.frames.forEach((name, f) => {
    const s = v.series[f], reg = p.reg[f], red = p.red[f];
    const want = { covered: reg !== 0, at: reg ? reg - 1 : -1, pat: red == null ? null : red ? (red - 1) / 20 : -1 };
    for (const k of ['covered', 'at', 'pat']) if (s[k] !== want[k]) bad.push(`${p.id} (${p.lat}, ${p.lon}) ${name}: ${k} ${s[k]} at the place, ${want[k]} on the map`);
  });
}
if (bad.length) { console.error('map check failed:\n' + bad.slice(0, 20).join('\n')); process.exit(1); }
console.log(`map check passed: ${n} places inside the radar area, ${E.places.length - n} outside, ${E.frames.length} frames each`);
