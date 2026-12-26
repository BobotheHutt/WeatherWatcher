// the place forecast read from the picture (placePart, radarOf): node worker/place.test.mjs
import assert from 'node:assert'; import zlib from 'node:zlib'; import { placePart, radarOf, soonPart } from './index.js';
const issue = '2026-01-01T00:00:00Z', W = 128, H = 64, n = 25, b = { west: -100, east: -99, south: 30, north: 30.5 }; Date.now = () => Date.parse(issue) + 60e3;
const byte = (kind, st, z) => kind * 64 + st * 16 + z / 5, tile = (f, m) => { const a = Buffer.alloc(n * 64 * 64 + n * 16 * 16); for (let s = 0; s < n; s++) { for (let y = 0; y < 64; y++) for (let x = 0; x < 64; x++) a[s * 4096 + y * 64 + x] = f(s, y, x); a.fill(m(s), n * 4096 + s * 256, n * 4096 + (s + 1) * 256); } return zlib.deflateSync(a); };
const A = tile((s, y, x) => (x === 10 && y === 20 ? (s < 6 ? byte(0, 2, 45) : byte(1, 1, 25)) : 0), (s) => (s < 6 ? 128 + 45 : 25)), B = tile(() => 255, () => 0), ix = Buffer.alloc(16); [16, A.length, 16 + A.length, B.length].forEach((v, i) => ix.writeUInt32LE(v, 4 * i)); const place = Buffer.concat([ix, A, B]);
const st = 25, raw = Buffer.alloc(st * 6 * 1024 + 5 * 1024); for (let f = 0; f < st; f++) raw.fill(1, (f * 6 + 2) * 1024, (f * 6 + 4) * 1024), raw.fill(1, f * 6 * 1024, (f * 6 + 1) * 1024); raw.fill(37, st * 6 * 1024); const z = zlib.deflateSync(raw), off = Buffer.alloc(8); off.writeUInt32LE(8, 0); off.writeUInt32LE(8 + z.length, 4); const soonBin = Buffer.concat([off, z]);
const soon = { issue, file: 'soon.bin', tile: 32, tiles_x: 1, tiles_y: 1, width: 32, height: 32, bounds: b, typed: true, iced: true, frames: [], steps: { every: 5, last: 120, radar_last: 90, precip_last: 120 }, hours: [0, 1, 2, 3, 4].map((h) => ({ start: `2026-01-01T0${h + 1}:00:00Z`, end: '', fit: 'x' })) };
let asked = []; globalThis.fetch = async (u, o) => { const f = String(u).split('/').pop(); asked.push(f); const d = f === 'soon.bin' ? soonBin : place, [a, e] = o.headers.Range.slice(6).split('-').map(Number); return new Response(d.subarray(a, e + 1), { status: 206 }); };
const F = { issue, soon, place: { file: 'place.bin', issue, tile: 64, tiles_x: 2, tiles_y: 1, width: W, height: H, steps: [0, 5, n] } }, my = (a) => Math.log(Math.tan(Math.PI / 4 + a * Math.PI / 360)), at = (x, y) => { const m = my(b.north) - (y + 0.5) / H * (my(b.north) - my(b.south)); return [(2 * Math.atan(Math.exp(m)) - Math.PI / 2) * 180 / Math.PI, b.west + (x + 0.5) / W]; }, ctx = { waitUntil() {} };
const v = await placePart(...at(10, 20), F, ctx), s = v.steps; assert.equal(s.length, 25); assert.deepEqual([s[0].code, s[0].dbz, s[0].psnow, s[0].near], [21, 45, 0, 21]); assert.deepEqual([s[6].code, s[6].dbz, s[6].psnow], [6, 25, 1]); assert.equal(s[24].dbz, null); assert.equal(v.hours[0].chance, 37);
const d = await placePart(...at(11, 20), F, ctx); assert.equal(d.steps[0].code, 1); assert.equal(d.steps[0].near, 21); assert.equal(d.steps[0].dbz, 0); assert.equal((await placePart(...at(100, 20), F, ctx)).steps[0].code, 0);
const P = { radar: { issue, soon }, field: F }, before = await soonPart(...at(10, 20), P.radar, ctx); asked = []; assert.deepEqual(await radarOf(...at(10, 20), P, ctx), before); assert.ok(!asked.includes('place.bin'), 'off: the picture is not read'); assert.equal((await radarOf(...at(10, 20), P, ctx, true)).picture, issue);
const late = { ...P, radar: { issue: '2026-01-01T00:20:00Z', soon } }; assert.equal((await radarOf(...at(10, 20), late, ctx, true)).picture, undefined); 

// an area beside the lower 48 (pipeline/region.py): every step and every hour of a place come from that area's map, and only for a page that asks for it
{
  const { deflateSync } = await import('node:zlib'), { radarOf, regionPart } = await import('./index.js'), { radarPart } = await import('./timeline.js'), real = globalThis.fetch;
  const n = 25, T = 64, Q = 16, raw = new Uint8Array(n * T * T + n * Q * Q); raw.fill(0x24, 0, T * T); raw.fill(0x13, T * T, 2 * T * T);      // now: rain falling, 20 dBZ; 5 minutes: possible; then dry
  const z = deflateSync(raw), place = new Uint8Array(8 + z.length); new Uint32Array(place.buffer, 0, 2).set([8, z.length]); place.set(z, 8);
  const hours = new Uint8Array(32 * 32 * 5).map((_, i) => [40, 30, 20, 10, 5][i % 5]), iso = '2026-12-26T03:04:56Z';
  const E = { issue: iso, coords: [-163.5, 25, -151.5, 15.8], place: { file: 'a/place.bin', tile: T, tiles_x: 1, width: T, height: T, steps: [0, 5, n] }, hours: { file: 'a/hours.bin', width: 32, height: 32, start: '2026-12-26T04:00:00Z', n: 5 } };
  globalThis.fetch = async (u, o) => { const b = String(u).endsWith('place.bin') ? place : hours, [x, y] = o.headers.Range.slice(6).split('-').map(Number); return new Response(b.slice(x, y + 1), { status: 206 }); };
  const P = { hawaii: E, radar: { issue: '2026-12-26T03:06:00Z' } }, R = await radarOf(21.3, -157.86, P, null, true);
  assert.deepEqual(R.steps.slice(0, 3).map((s) => [s.code, s.dbz]), [[21, 20], [6, 15], [1, 0]]); assert.deepEqual(R.hours.map((h) => h.chance), [40, 30, 20, 10, 5]); assert.equal(R.ground, true);
  assert.equal(await regionPart(39.7, -105, P, null), null); assert.equal(await regionPart(21.3, -157.86, { ...P, radar: { issue: '2026-12-26T03:40:00Z' } }, null), null);      // outside; its map too old
  const H = 36e5, t0 = Date.parse('2026-12-26T03:00:00Z'), hrs = Array.from({ length: 8 }, (_, k) => ({ t: t0 + k * H, pop: 80, qpf: 0.1 })); radarPart(hrs, R, Date.parse(iso)); assert.deepEqual(hrs.map((h) => h.pop), [40, 40, 30, 20, 10, 5, 80, 80]);      // the map's numbers, a wet hour's too
  globalThis.fetch = real;
}

// an area corrected by its own stations (areaFile, areaNow, withObs): at a station nearly its own error, far away little; the hours take it by its share, then let it go; null when old or outside
{
  const { areaFile, areaNow } = await import('./index.js'), { build } = await import('./timeline.js'), real = globalThis.fetch, iso = '2026-12-26T03:30:00Z', t = Date.parse(iso), H = 36e5, fit = (c, n, a = 1) => ({ a, La: 30, b: 0, Lb: 150, c, Lc: 1.5, n, Lz: 800, Lt: 600 });
  const N = { issue: iso, fits: { temp: fit(7, 0.2), dpt: fit(3, 1), wind: fit(4, 2, 0) }, at: [0, 1, 2, 3, 6, 9, 12], share: { temp: [1, 1, 1, 0.9, 0.8, 0.7, 0.6], dpt: [1, 1, 1, 1, 1, 1, 1], wind: [1, 0, 0, 0, 0, 0, 0] }, near: 24, max_age: 100, id: ['PSTN'], lat: [21], lon: [-158.05], elev: [10], t: [t / 60e3 - 5], temp: [50], dpt: [-20], wind: [null] };
  globalThis.fetch = async () => Response.json(N); const P = { hawaii: { issue: iso, coords: [-163.5, 25, -151.5, 15.8], now: { path: 'a/now.json' } } };
  const F = await areaFile(21, -158.05, P, t, null), a = areaNow(F, 21, -158.05, 10, t), far = areaNow(F, 19.5, -156.5, null, t); assert.ok(a.err.temp > 4.7 && a.err.temp < 5 && a.err.dpt < -1 && a.err.wind === 0 && a.n === 1); assert.ok(Math.abs(far.err.temp) < 0.05);
  assert.equal(await areaFile(39.7, -105, P, t, null), null); assert.equal(await areaFile(21, -158, P, t + 50 * 60e3, null), null); assert.equal(areaNow(null, 21, -158, 0, t), null); globalThis.fetch = real;
  const t0 = t - 0.5 * H, hours = Array.from({ length: 60 }, (_, k) => ({ t: t0 - H + k * H, temp: 40, dpt: 38, sky: 50, wdir: 90, wind: 5, gust: null, pop: 0, qpf: 0, snow: 0, src: 0 })), src = { fc: { grid: {}, periods: [] , tz: 'Pacific/Honolulu' }, store: { version: 'x', first: t0 - H, end: t0 + 58 * H, base: 'nbm', hours, hilo: [] }, lat: 21, lon: -158.05 }, go = (est) => build({ ...src, store: { ...src.store, hours: hours.map((h) => ({ ...h })) }, est }, t);
  const T = go({ ...a, err: { temp: 5, dpt: -3, wind: 0 } }), at = (k) => T.hours.find((h) => h.t === t0 + k * H); assert.equal(T.now.temp, 45); assert.equal(at(1).temp, 45); assert.equal(at(1).dpt, 35); assert.ok(Math.abs(at(9).temp - (40 + 5 * (0.7 + 0.1 / 6))) < 0.11, String(at(9).temp)); assert.ok(at(14).temp > 40 && at(14).temp < 43); assert.equal(at(20).temp, 40); assert.deepEqual(T.checks, []);
}
console.log('place tests pass');
