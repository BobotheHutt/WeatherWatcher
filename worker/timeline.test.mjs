// Run with: node worker/timeline.test.mjs [recorded.ndjson ...]
// Synthetic inputs test each rule of docs/SYSTEM.md 10.3, 10.4 and 10.7; a recorded /v1/forecast response (saved under data/, not
// committed) can be passed to build a real timeline and run its checks.
import { nearby, errorAt } from './now.js';
import { build, clock, check, checkSoon, chanceWord, headline, iconOf, H1, POP_FIT, radarPart, RADAR_FIT, areaPeriod, laterHours, dayOf, possible, nbmWindows } from './timeline.js';
import assert from 'node:assert/strict';
import fs from 'node:fs';

// a synthetic NWS forecast part in America/Chicago (UTC-6 in December): 3 days from 2026-12-14 00 UTC (Dec 13, 6 PM local)
const T0 = Date.parse('2026-12-14T00:00:00Z'), N = 72;
const iso = (t) => new Date(t).toISOString().replace('.000Z', '+00:00');
const hourlyField = (f) => ({ values: Array.from({ length: N }, (_, i) => ({ validTime: `${iso(T0 + i * H1)}/PT1H`, value: f(i) })) });
const block = (list) => ({ values: list.map(([a, n, v]) => ({ validTime: `${iso(T0 + a * H1)}/PT${n}H`, value: v })) });
// temperature (C): a daily wave, coldest at 13 UTC (7 AM local), warmest 12 hours later
const tempC = (i) => 2 - 6 * Math.cos(((i % 24) - 13) / 24 * 2 * Math.PI);
function fc() {
  return { tz: 'America/Chicago', grid: { updateTime: '2026-12-13T23:30:00+00:00',
    temperature: hourlyField(tempC), dewpoint: hourlyField((i) => tempC(i) - 4), skyCover: hourlyField(() => 50), windDirection: hourlyField(() => 180),
    windSpeed: hourlyField(() => 10), windGust: hourlyField(() => 20), probabilityOfThunder: hourlyField(() => 0),
    probabilityOfPrecipitation: block([[0, 12, 10], [12, 6, 40], [18, 6, 70], [24, 48, 5]]),
    quantitativePrecipitation: block([[0, 12, 0], [12, 6, 2.54], [18, 6, 7.62], [24, 48, 0]]), snowfallAmount: block([[0, 72, 0]]),
    weather: block([[0, 12, []], [12, 12, [{ coverage: 'chance', weather: 'rain', intensity: 'light' }]], [24, 48, []]]),
    // the stated high of Dec 14 (13 to 02 UTC) is 1 C above the curve's peak; the low of the night of Dec 14 (01 to 15 UTC) 1 C below
    maxTemperature: block([[13, 13, 9], [37, 13, 8]]), minTemperature: block([[1, 14, -4], [25, 14, -5]]) } };
}
const NOW = T0 + 90 * 60e3;   // 7:30 PM local on Dec 13

// 1. hours, days and nights build, and the checks pass
let T = build({ fc: fc() }, NOW);
assert.deepEqual(T.checks, []);
assert.equal(T.hours[0].t, T0);                    // the past hour is kept
assert.ok(T.hours[0].past && !T.hours[1].past);

// 2. the chance: each hour carries its NWS block, the day's chance is at least every hourly chance in it
const d14 = T.days.find((d) => d.k === '2026-12-14');
assert.equal(d14.pop, 70); assert.equal(d14.popSrc, 'highest-hour');
const h = T.hours.find((x) => x.t === T0 + 13 * H1); assert.deepEqual(h.popBlock, [T0 + 12 * H1, T0 + 18 * H1]);

// 3. amounts: the 6-hour amounts are spread over their hours and the day is the sum of its hours
assert.ok(Math.abs(d14.qpf - 0.4) < 1e-9, d14.qpf);    // 0.1 + 0.3 inch, all inside Dec 14 local
assert.ok(Math.abs(T.hours.find((x) => x.t === T0 + 12 * H1).qpf - 0.1 / 6) < 1e-9);

// 4. high and low: the curve is moved to reach the stated values, and none of it is beyond them
const F = (c) => c * 1.8 + 32;
assert.ok(Math.abs(d14.hi - F(9)) <= 0.05, d14.hi); assert.equal(d14.hiStated, F(9));
const n14 = T.nights.find((n) => n.k === '2026-12-14');
assert.ok(Math.abs(n14.lo - F(-5)) <= 0.05, n14.lo);
// the coldest hour of the synthetic curve is 7 AM local: the low is read through 9 AM, so it counts for the night before
assert.ok(T.hours.some((x) => x.temp === n14.lo && x.local === 7));

// 5. words follow the numbers
assert.equal(chanceWord(18), 'slight'); assert.equal(chanceWord(14), null); assert.equal(chanceWord(45), 'chance'); assert.equal(chanceWord(65), 'likely');
assert.equal(chanceWord(80), 'definite');
assert.equal(d14.word, 'Rain Likely');
assert.equal(headline({ pop: 35, types: { rain: 0.5, snow: 0.5, ice: 0 } }, true), 'Chance of Rain and Snow');
assert.equal(headline({ pop: 5, sky: 90 }, true), 'Cloudy'); assert.equal(headline({ pop: 5, sky: 10 }, false), 'Clear');

// 6. seams: our next hours replace the official ones and their difference fades over 3 hours after the last one
const ours = Array.from({ length: 12 }, (_, i) => ({ t: T0 + (i + 2) * H1, temp: F(tempC(i + 2)) + 4, dpt: F(tempC(i + 2) - 4), wind: 5 }));
T = build({ fc: fc(), ours }, NOW);
assert.deepEqual(T.checks, []);
const at = (i) => T.hours.find((x) => x.t === T0 + i * H1);
assert.equal(at(13).src, 'ours'); assert.ok(Math.abs(at(13).temp - (F(tempC(13)) + 4)) <= 0.05);
const steps = [14, 15, 16, 17].map((i) => at(i).temp - F(tempC(i)));     // 3, 2, 1, 0 degrees: no jump
[3, 2, 1, 0].forEach((v, i) => assert.ok(Math.abs(steps[i] - v) <= 0.05, steps));   // hours are sent to 0.1 degree
assert.ok(Math.abs(at(1).temp - F(tempC(1)) - 2) <= 0.05);                   // the current hour leans halfway toward our first hour

// 7. a station report less than 90 minutes old sets now and fades out; an older one does not
const obs = { obs: { t: NOW - 10 * 60e3, temp: 50, dpt: 30, station: 'Test' } };
T = build({ fc: fc(), obs }, NOW);
assert.deepEqual(T.checks, []); assert.equal(at(1).temp, 50); assert.equal(T.now.temp, 50); assert.equal(T.now.src, 'station');
T = build({ fc: fc(), obs: { obs: { ...obs.obs, t: NOW - 100 * 60e3 } } }, NOW);
assert.equal(T.obs, null); assert.notEqual(at(1).temp, 50); assert.equal(T.now.src, 'forecast');

// 8. the checks catch what they are for
T = build({ fc: fc() }, NOW);
const bad = (f) => { const c = structuredClone(T); f(c); return check(c); };
assert.ok(bad((c) => { c.days[1].pop = 10; }).some((x) => x.includes('below the highest hourly chance')));
assert.ok(bad((c) => { c.days[1].hi -= 1; }).some((x) => x.includes('above the high')));
assert.ok(bad((c) => { c.days[1].hi += 1; }).some((x) => x.includes('does not reach the high')));
assert.ok(bad((c) => { c.nights[1].lo += 1; }).some((x) => x.includes('below the low')));
assert.ok(bad((c) => { c.days[1].qpf += 0.01; }).some((x) => x.includes('sum of its hours')));
assert.ok(bad((c) => { c.days[1].word = 'Sunny'; }).some((x) => x.includes('words do not match')));
assert.ok(bad((c) => { c.hours.splice(5, 1); }).some((x) => x.includes('hour step')));

// 9. our type replaces the NWS weather's type in the hours it covers (the hour starting at t takes the value valid at t + 1 h): icing at 0.5,
// else snow at 0.5, else rain; a missing value or an uncovered hour keeps the NWS type
{
  const ty = [[13, 0.8, 0.1], [14, 0.8, 0.6], [15, 0.3, 0.2], [16, null, null]].map(([i, snow, ice]) => ({ t: T0 + i * H1, snow, ice }));
  const R = build({ fc: fc(), type: ty }, NOW), at = (i) => R.hours.find((x) => x.t === T0 + i * H1);
  assert.deepEqual(R.checks, []);
  assert.deepEqual([at(12).types, at(12).typeSrc], [{ rain: 0, snow: 1, ice: 0 }, 'ours']);
  assert.deepEqual(at(13).types, { rain: 0, snow: 0, ice: 1 });
  assert.deepEqual(at(14).types, { rain: 1, snow: 0, ice: 0 });
  assert.deepEqual([at(15).types, at(15).typeSrc], [{ rain: 1, snow: 0, ice: 0 }, undefined]);
  assert.equal(at(12).word, 'Chance of Snow'); assert.equal(at(13).word, 'Chance of Freezing Rain or Sleet');
  assert.equal(R.versions.type, T0 + 13 * H1);
}

// 10. the NBM's chances: an hour with a 1-hour window takes it; an hour beyond takes its 6-hour window's chance turned into one hour's. A whole day (6 AM to 6 AM) takes the fitted formula on its two 12-hour windows, never below its highest hour; a 12-hour night its own window; no hour is changed to suit its day
{
  const lg = (p) => Math.log(p / (1 - p)), sig = (z) => 1 / (1 + Math.exp(-z));
  const pop = [];
  for (let i = 0; i < 30; i++) pop.push({ a: T0 + i * H1, b: T0 + (i + 1) * H1, v: i === 20 ? 55 : 10 });       // 1-hour windows to T0 + 30 h
  for (let i = 0; i < 12; i++) pop.push({ a: T0 + 6 * i * H1, b: T0 + 6 * (i + 1) * H1, v: i === 3 ? 60 : 40 });            // 6-hour windows to T0 + 72 h
  for (let i = 0; i < 11; i++) pop.push({ a: T0 + 6 * i * H1, b: T0 + 6 * (i + 2) * H1, v: 60 });           // 12-hour windows
  const R = build({ fc: fc(), pop }, NOW), at = (i) => R.hours.find((x) => x.t === T0 + i * H1);
  assert.deepEqual(R.checks, []);
  assert.deepEqual([at(5).pop, at(5).popSrc, at(5).popBlock], [10, 'nbm-1h', null]);
  const h6 = Math.round(100 * sig(POP_FIT.h6.c * lg(0.4) + POP_FIT.h6.i));
  assert.deepEqual([at(40).pop, at(40).popSrc, at(40).popBlock], [h6, 'nbm-6h', [T0 + 36 * H1, T0 + 42 * H1]]);
  const d15 = R.days.find((d) => d.k === '2026-12-15');
  const top = (T, a, b) => Math.max(...T.hours.filter((h) => !h.past && h.t >= T0 + a * H1 && h.t < T0 + b * H1).map((h) => h.pop)); const f = POP_FIT.day, x = lg(0.6), z = f.c[0] * x + f.c[1] * x + f.c[2] * lg(0.4) + f.c[3] * lg(1 - 0.4 * 0.4) + f.c[4] * 2 + f.i; assert.equal(d15.popSrc, 'nbm-day'); assert.equal(d15.pop, Math.max(Math.round(100 * sig(z)), top(R, 36, 60))); assert.equal(top(R, 36, 60), h6);      // 6 AM to 6 AM
  const n14 = R.nights.find((n) => n.k === '2026-12-14');                                              // 6 PM to 6 AM: 00 to 12 UTC on Dec 15
  assert.deepEqual([n14.popSrc, n14.pop], ['nbm-12h', 60]);
  // no hour reaches 50% after the one at T0 + 20 h... here one does (55%), so the next spell starts there
  assert.equal(R.next.a, T0 + 20 * H1);
  // without it, the first period of 20% or more is named with its own chance, and "otherwise dry" only if it is alone
  // an hour over the chance of its 6 hours cannot be: it has theirs, and nothing else changes (possible)
  const X = build({ fc: fc(), pop: pop.map((w) => (w.b - w.a === H1 && w.v === 55 ? { ...w, v: 100 } : w)) }, NOW), hx = X.hours.find((h) => h.t === T0 + 20 * H1); assert.deepEqual(X.checks, []); assert.equal(hx.pop, 60);
  const Z = Array.from({ length: 6 }, (_, k) => ({ t: T0 + (6 + k) * H1, pop: k === 2 ? 100 : 30, thunder: 70, popSrc: 'nbm-1h' })); possible(Z, nbmWindows(pop)); assert.deepEqual(Z.map((h) => h.pop), [30, 30, 40, 30, 30, 30]); assert.equal(Z[2].thunder, 40);
  const Y = Array.from({ length: 6 }, (_, k) => ({ t: T0 + (6 + k) * H1, pop: 100, thunder: 0, popSrc: 'nbm-1h' })); possible(Y, nbmWindows(pop), T0 + 9 * H1); assert.deepEqual(Y.map((h) => h.pop === 100), [true, true, true, false, false, false]);      // not before 36 hours after the run
  const Q = build({ fc: fc(), pop: pop.map((w) => (w.b - w.a === H1 ? { ...w, v: 10 } : w)) }, NOW);
  assert.equal(Q.next.single, true); assert.equal(Q.next.pop, (Q.next.night ? Q.nights : Q.days).find((n) => n.k === Q.next.k).pop); assert.equal(Q.next.alone, false);
}

// 10b. a day is 6 AM to 6 AM (the owner's rule, settled): 3 AM belongs to the day before, except to today itself before 6 AM
{
  const Z = -6, C = { day: (t) => new Date(t + Z * H1).toISOString().slice(0, 10), hour: (t) => new Date(t + Z * H1).getUTCHours() }, L = (d, h) => Date.UTC(2026, 11, d, h) - Z * H1, of = (d, h, now) => dayOf(C, { t: L(d, h), local: h }, now);
  assert.deepEqual([of(15, 5, L(14, 12)), of(15, 6, L(14, 12)), of(16, 3, L(14, 12))], ['2026-12-14', '2026-12-15', '2026-12-15']);
  assert.deepEqual([of(15, 3, L(15, 2)), of(15, 9, L(15, 2)), of(16, 3, L(15, 2)), of(16, 6, L(15, 2))], ['2026-12-15', '2026-12-15', '2026-12-15', '2026-12-16']);
  const R = build({ fc: fc() }, NOW); assert.deepEqual(R.checks, []); for (const d of R.days.slice(1)) assert.equal(C.hour(d.t0), 6);
  const b = { ...R, days: R.days.map((d, i) => i === 1 ? { ...d, t0: d.t0 - 6 * H1 } : d) }; assert.ok(check(b).some((x) => /does not start at 6 AM/.test(x)));
}

// 10d. the last day is whole: the store goes on to 16 UTC (pipeline/store.py day_end), and the hours after a place's own 6 AM are no day of their own. A store that ends in the evening, as before, keeps its last day
{
  const now = Date.parse('2026-12-29T21:20:00Z'), a = Date.parse('2026-12-29T20:00:00Z'), go = (tz, area, end) => build({ fc: { tz, grid: {}, periods: [] }, store: { version: 'x', area, base: 'nbm', first: a, end,
    hours: Array.from({ length: (end - a) / H1 }, (_, i) => ({ t: a + i * H1, temp: 40 + 8 * Math.sin(i * Math.PI / 12), dpt: 30, wind: 5, gust: null, wdir: 0, sky: 50, pop: 10, psrc: 1, src: 0, tcode: 0, qpf: 0, snow: 0, thunder: 0, tsnow: 0, tice: 0, fog: 0 })),
    hilo: [{ kind: 'min', a: Date.parse('2027-01-06T00:00:00Z'), b: Date.parse('2027-01-06T12:00:00Z'), v: 25 }], windows: [] }, obs: null, words: true }, now);
  for (const [tz, area] of [['America/New_York', 'conus'], ['America/Chicago', 'conus'], ['America/Denver', 'conus'], ['America/Los_Angeles', 'conus'], ['America/Anchorage', 'ak'], ['Pacific/Honolulu', 'hi'], ['America/Puerto_Rico', 'pr']]) {
    const T = go(tz, area, Date.parse('2027-01-06T16:00:00Z')), C = clock(tz), d = T.days.at(-1); assert.deepEqual(T.checks, [], tz); assert.equal(d.k, '2027-01-05', tz); assert.equal(d.n, 24, tz); assert.equal(C.hour(d.t1), 6, tz); assert.equal(T.hours.at(-1).t + H1, d.t1, tz); assert.equal(d.lo, 25, tz); assert.ok(T.days.every((x) => !x.partial), tz);
    const O = go(tz, area, Date.parse('2027-01-06T04:00:00Z')); assert.equal(O.days.at(-1).k, '2027-01-05', tz); assert.ok(O.days.at(-1).n >= 12 && O.days.at(-1).partial, tz);
  }
}

// 10e. the hours after ours in an area beside the lower 48: the map's job makes the first of them by the same fit (pipeline/later.json) and the page takes them as they are; the others stay by the rule here
{
  assert.deepEqual(JSON.parse(fs.readFileSync(new URL('../pipeline/later.json', import.meta.url))), RADAR_FIT.later);
  const mk = () => Array.from({ length: 12 }, (_, i) => ({ t: T0 + i * H1, pop: 30, popNbm: 30, popSrc: i < 5 ? 'radar-ground' : 'nbm-1h', types: { rain: 1, snow: 0, ice: 0 } })), P = nbmWindows([0, 1, 2, 3].map((k) => ({ a: T0 + (k - 1) * 6 * H1, b: T0 + k * 6 * H1, v: 40 })));
  for (const area of ['ak', 'hi', 'pr']) { const a = mk(), b = mk(); laterHours(a, area, P); laterHours(b, area, P, [5, 6, 7].map((i) => ({ t: T0 + i * H1, chance: 70 + i, snow: 1 }))); assert.deepEqual(b.slice(5, 8).map((h) => [h.pop, h.types.snow]), [[75, 1], [76, 1], [77, 1]]); assert.deepEqual(b.slice(8).map((h) => h.pop), a.slice(8).map((h) => h.pop)); assert.deepEqual(b.slice(0, 5), a.slice(0, 5)); assert.ok(b.slice(5, 8).every((h) => h.popSrc === 'radar-later')); }
}

// 11. wind, thunder and the nights' checks (docs/AUDIT2.md A1, A2, A7)
{
  // our wind (5 mph) replaces the NWS grid's (10 km/h, gust 20 km/h): the gust moves by the same amount, so it stays 10 km/h above the wind
  const kmh = 1 / 1.609344, ours = Array.from({ length: 12 }, (_, i) => ({ t: T0 + (i + 2) * H1, temp: F(tempC(i + 2)), dpt: F(tempC(i + 2) - 4), wind: 5 }));
  let R = build({ fc: fc(), ours }, NOW), at = (i) => R.hours.find((x) => x.t === T0 + i * H1);
  assert.deepEqual(R.checks, []);
  assert.deepEqual([at(5).wind, at(5).gust], [5, Math.round((5 + 10 * kmh) * 10) / 10]);
  assert.deepEqual([at(20).wind, at(20).gust], [Math.round(10 * kmh * 10) / 10, Math.round(20 * kmh * 10) / 10]);   // after ours: the NWS grid's
  // an NWS gust not above its wind is no gust, in the hours and in the day
  const g = fc(); g.grid.windGust = hourlyField(() => 10);
  R = build({ fc: g }, NOW); at = (i) => R.hours.find((x) => x.t === T0 + i * H1);
  assert.deepEqual(R.checks, []); assert.equal(at(20).gust, null); assert.ok(R.days.every((d) => d.gust == null));
  // a report without a gust above its wind gives the current hour none
  R = build({ fc: fc(), obs: { obs: { t: NOW - 10 * 60e3, temp: 50, dpt: 30, wind: 12, gust: 12, station: 'Test' } } }, NOW);
  assert.deepEqual(R.checks, []); assert.equal(R.now.gust, null);
  // the chance of thunder is capped at the chance of precipitation
  const t = fc(); t.grid.probabilityOfThunder = hourlyField(() => 50);
  R = build({ fc: t }, NOW); at = (i) => R.hours.find((x) => x.t === T0 + i * H1);
  assert.deepEqual(R.checks, []);
  assert.deepEqual([at(5).pop, at(5).thunder], [10, 10]); assert.deepEqual([at(13).pop, at(13).thunder], [40, 40]);
  assert.equal(at(20).thunder, 50); assert.equal(at(20).word, 'Showers and Thunderstorms Likely');
  // the checks catch each fault
  R = build({ fc: fc() }, NOW);
  const bad = (f) => { const c = structuredClone(R); f(c); return check(c); };
  const h5 = (c) => c.hours.find((x) => x.t === T0 + 5 * H1);
  assert.ok(bad((c) => { h5(c).gust = h5(c).wind; }).some((x) => x.includes('gust not above the wind')));
  assert.ok(bad((c) => { c.days[1].gust = c.days[1].wind - 1; }).some((x) => x.includes(`${R.days[1].k}: gust not above`)));
  assert.ok(bad((c) => { c.nights[1].gust = c.nights[1].wind; }).some((x) => x.includes('gust not above')));
  assert.ok(bad((c) => { h5(c).thunder = h5(c).pop + 10; }).some((x) => x.includes('thunder above')));
  assert.ok(bad((c) => { c.days[1].thunder = c.days[1].pop + 1; }).some((x) => x.includes('thunder above')));
  assert.ok(bad((c) => { c.nights[1].thunder = c.nights[1].pop + 1; }).some((x) => x.includes('thunder above')));
  assert.ok(bad((c) => { c.nights[1].qpf += 0.01; }).some((x) => x.includes(`night ${R.nights[1].k}: amount is not the sum`)));
  assert.ok(bad((c) => { c.nights[1].word = 'Clear'; }).some((x) => x.includes(`night ${R.nights[1].k}: words do not match`)));
  assert.ok(bad((c) => { c.nights[1].ic = 'sun'; }).some((x) => x.includes(`night ${R.nights[1].k}: words do not match`)));
  // a night of which only the hours of its low are left (6 to 8 AM) is checked on those hours
  const late = Date.parse('2026-12-14T12:30:00Z');       // 6:30 AM local
  R = build({ fc: fc() }, late);
  assert.deepEqual(R.checks, []); assert.ok(R.nights.some((n) => n.k === '2026-12-13'));
}

// 12. the checks of step 1c (docs/REDESIGN.md): a period's type shares are those of its hours; the next spell starts at the first likely hour,
// ends at the first hour below 30% and has the word of its hours; the radar's "ending in" is the first dry step (written ahead of step 5)
{
  const f = fc();                                                  // rain from 12 to 36 UTC, into the night of Dec 14
  f.grid.weather = block([[0, 12, []], [12, 24, [{ coverage: 'chance', weather: 'rain', intensity: 'light' }]], [36, 36, []]]);
  const R = build({ fc: f }, NOW);
  assert.deepEqual(R.checks, []);
  assert.ok(R.next && !R.next.single && R.next.b != null);         // the synthetic rain: 70% from 18 UTC, 5% from 24 UTC
  const bad = (f) => { const c = structuredClone(R); f(c); return check(c); };
  const wet = (L) => L.find((x) => x.types);
  // a period whose types (and, to match them, its word and icon) are not those of its hours
  const snowy = (x) => { x.types = { rain: 0, snow: 1, ice: 0 }; x.word = headline(x, true); x.ic = iconOf(x, true); };
  const kd = wet(R.days).k, kn = wet(R.nights).k;
  assert.ok(bad((c) => snowy(wet(c.days))).some((x) => x === `${kd}: type shares are not those of its hours`));
  assert.ok(bad((c) => { const n = wet(c.nights); n.types = { rain: 0, snow: 1, ice: 0 }; n.word = headline(n, false); n.ic = iconOf(n, false); })
    .some((x) => x === `night ${kn}: type shares are not those of its hours`));
  // the next spell: its end, its start, its word, and leaving it out
  assert.ok(bad((c) => { c.next.b += H1; }).includes('next: the spell does not end at the first hour below 30%'));
  assert.ok(bad((c) => { c.next.b = null; }).includes('next: the spell does not end at the first hour below 30%'));
  assert.ok(bad((c) => { c.next.a -= H1; }).includes('next: the spell does not start at the first likely hour'));
  assert.ok(bad((c) => { c.next.word = 'Snow'; }).includes('next: the word is not that of its hours'));
  assert.ok(bad((c) => { c.next = null; }).includes('next: a likely spell is not named'));
  // the radar's next 90 minutes (synthetic): falling now, dry from 25 minutes
  const steps = [0, 5, 10, 15, 20, 25, 30].map((m) => ({ minutes: m, kind: m ? 'fcst' : 'obs', here: m < 15, near: m < 25 }));
  assert.deepEqual(checkSoon({ steps, wet: true, end: 25 }), []);
  assert.ok(checkSoon({ steps, wet: true, end: 15 }).some((x) => x.includes('the first dry step is at 25')));
  assert.ok(checkSoon({ steps, wet: true, end: null }).some((x) => x.includes('the first dry step is at 25')));
  assert.ok(checkSoon({ steps, wet: false, end: null }).some((x) => x.includes('falling now')));
  const allWet = steps.map((x) => ({ ...x, here: true, near: true }));
  assert.deepEqual(checkSoon({ steps: allWet, wet: true, end: null }), []);
  assert.ok(checkSoon({ steps: allWet, wet: true, end: 90 }).length);
  const dryNow = steps.map((x) => ({ ...x, here: false }));
  assert.deepEqual(checkSoon({ steps: dryNow, wet: false, end: null }), []);
  assert.ok(checkSoon({ steps: dryNow, wet: false, end: 25 }).length);
  assert.ok(bad((c) => { c.soon = { steps, wet: true, end: 15 }; }).some((x) => x.startsWith('soon:')));
}

// recorded responses: build and print the checks
for (const f of process.argv.slice(2)) {
  const src = {}; for (const l of fs.readFileSync(f, 'utf8').trim().split('\n')) { const x = JSON.parse(l); if (!x.err) src[x.k] = x.v; }
  const [, la, lo] = (f.match(/_(-?[\d.]+)_(-?[\d.]+)\.ndjson$/) || []).map(Number);
  const R = build({ ...src, lat: la, lon: lo }, fs.statSync(f).mtimeMs);
  console.log(f, R.checks.length ? R.checks : 'checks pass', R.notes.length ? R.notes : '');
}
// the radar part (REDESIGN section 3 rules 2 and 5): a wet step makes its hour wet, with the wet hour's rate, at least 0.01 in spread over its
// wet steps and the steps' type; a dry hour takes its fitted chance; the issue's hour its fit on the NBM chance
{
  const t0 = Date.parse('2026-12-21T06:20:00Z'), h0 = Date.parse('2026-12-21T06:00:00Z');
  const hours = [0, 1, 2, 3].map((k) => ({ t: h0 + k * H1, pop: 20, qpf: 0.04, snow: 0.4, thunder: 30, types: { rain: 1, snow: 0, ice: 0 } }));
  const steps = Array.from({ length: 67 }, (_, i) => ({ minutes: 5 * i, kind: i ? 'fcst' : 'obs', src: 'precip', code: 1, near: 1, psnow: 0.9, pice: 0, dbz: null }));
  steps[10].code = 12; steps[11].code = 15;                           // 50 and 55 minutes: 07:10 and 07:15, in H+1
  const R = radarPart(hours, { issue: '2026-12-21T06:20:00Z', steps, hours: [{ fit: 't3', chance: 33 }, { fit: 't3b', chance: 7 }, { fit: 't3b', chance: null }, { fit: null, chance: null }, { fit: null, chance: null }] }, t0);
  const [a, b, c, d] = hours;
  assert.equal(a.wet, undefined); assert.equal(a.popSrc, 'radar-hour');
  assert.equal(a.pop, Math.round(100 / (1 + Math.exp(-(RADAR_FIT.h0.i + RADAR_FIT.h0.nbm * Math.log(0.2 / 0.8))))));
  assert.equal(b.wet, true); assert.equal(b.pop, Math.round(100 * RADAR_FIT.wetHour[0])); assert.equal(b.qpf, 0.04); assert.equal(b.snow, 0.4);
  assert.deepEqual(b.types, { rain: 0, snow: 1, ice: 0 }); assert.equal(b.thunder, 30);
  assert.deepEqual(R.out.steps.filter((s) => s.wet).map((s) => s.qpf), [0.02, 0.02]);
  assert.equal(c.pop, 7); assert.equal(c.popSrc, 'radar-fit'); assert.equal(c.thunder, 7); assert.ok(Math.abs(c.qpf - 0.04 * 0.07 / 0.2) < 1e-12); assert.ok(Math.abs(c.snow - 0.4 * 0.07 / 0.2) < 1e-12);
  assert.equal(d.pop, 20); assert.equal(d.qpf, 0.04);              // no chance for the hour: the NBM's chance and amount stay
  assert.equal(R.now, false); assert.equal(R.rest, false);
}
// an hour's amount toward snow (RESEARCH 53): the scaling that comes with the hour, else the ratio of the chances; the current hour always the ratio
{
  const t0 = Date.parse('2026-12-21T06:00:00Z'), mk = () => Array.from({ length: 4 }, (_, i) => ({ t: t0 + i * H1, pop: 40, qpf: 0.04, snow: 0.4, thunder: 0, types: { rain: 0, snow: 1, ice: 0 } }));
  const steps = Array.from({ length: 25 }, (_, i) => ({ minutes: 5 * i, kind: i ? 'fcst' : 'obs', src: 'precip', code: 1, near: 1, psnow: 0.9, pice: 0, dbz: null })), none = { fit: null, chance: null, amt: null };
  const run = (amt) => { const h = mk(); radarPart(h, { issue: '2026-12-21T06:20:00Z', steps, hours: [{ fit: 't3', chance: 20, amt }, { fit: 't3c', chance: 60, amt }, none, none, none] }, t0); return h; };
  const a = run(0.1), b = run(null), c = run(undefined);
  assert.ok(Math.abs(a[1].snow - 0.04) < 1e-9 && Math.abs(a[2].snow - 0.04) < 1e-9 && a[2].pop === 60);
  assert.ok(Math.abs(b[1].snow - 0.2) < 1e-9 && Math.abs(b[2].snow - 0.6) < 1e-9); assert.deepEqual(b.map((h) => h.snow), c.map((h) => h.snow));
  assert.ok(a[0].snow > 0 && a[0].snow === b[0].snow);
}
// now estimated at the place (RESEARCH 52): the current hour is the estimate, the report gives the station, gust and direction, and the next hours take
// 3/4, 1/2 and 1/4 of its difference from the next hour's forecast after the model's own change from now to then
{
  const plain = build({ fc: fc() }, NOW), i = plain.hours.findIndex((h) => h.t <= NOW && NOW < h.t + 3600e3), f = plain.hours[i + 1].temp;
  const est = { t: NOW, n: 9, temp: 45, dpt: 30, wind: 7, model: { temp: 40, dpt: 28, wind: 5 }, next: { temp: 42, dpt: 28, wind: 5 } };
  const E = build({ fc: fc(), est, obs: { obs: { ...obs.obs, wind: 12, gust: 20 } } }, NOW), d = 45 - (f + 40 - 42);
  assert.equal(E.now.temp, 45); assert.equal(E.now.wind, 7); assert.equal(E.now.gust, 20); assert.equal(E.now.est, 9); assert.equal(E.now.station, 'Test'); assert.equal(E.hours[i].temp, 45);
  assert.ok(Math.abs(E.hours[i + 1].temp - (f + 0.75 * d)) <= 0.1); assert.equal(E.hours[i + 4].temp, plain.hours[i + 4].temp); assert.deepEqual(E.checks, []);
  const F = build({ fc: fc(), est }, NOW); assert.equal(F.now.src, 'estimate'); assert.equal(F.now.temp, 45); assert.equal(F.now.station, null); assert.deepEqual(F.checks, []);
}
// the weights: at a station with a new report the estimate is close to that report, far from every station it is the model alone, and a missing value is skipped
{
  const p = { a: 2.5, La: 30, b: 2.3, Lb: 150, c: 1.3, Lc: 3, n: 0.2, Lz: 800, Lt: 600 }, m = NOW / 60e3;
  const P = { near: 24, max_age: 90, fits: { temp: p }, lat: [40, 40.1, 40.2, 40], lon: [-100, -100.2, -100, -100.1], elev: [500, 500, 520, 500], t: [m - 5, m - 20, m - 30, m - 95], temp: [40, null, -10, 200] };
  const at = (a, b) => errorAt(P, nearby(P, a, b, NOW), 500, NOW, 'temp');
  assert.equal(nearby(P, 40, -100, NOW).length, 3); assert.ok(Math.abs(at(40, -100) - 4) < 0.4); assert.ok(Math.abs(at(49, -80)) < 0.01);
}

// "Coming up" follows the radar's steps (REDESIGN section 3 rule 1): over many random patterns of steps and chances the two displays agree, and the check between them catches the rule used before
{
  const { checkFollows } = await import('./timeline.js'); let seed = 7, old = 0, n = 0; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647, kinds = {};
  for (let q = 0; q < 3000; q++) {
    const wet = [], near = []; let w = rnd() < 0.5; for (let i = 0; i < 25; i++) { if (rnd() < 0.15) w = !w; wet.push(w); near.push(w || rnd() < 0.2); }
    const radar = { issue: new Date(NOW - 4 * 60e3).toISOString(), ground: rnd() < 0.5, steps: wet.map((x, i) => ({ minutes: 5 * i, kind: i ? 'fcst' : 'obs', src: 'radar', code: x ? 21 : 1, near: near[i] ? 21 : 1, dbz: x ? 20 : 0, dbzNear: 20, psnow: 0, pice: 0 })),
      hours: Array.from({ length: 5 }, (_, k) => ({ t: T0 + (2 + k) * H1, fit: true, chance: Math.round(100 * rnd() ** 2), amt: null })) };
    const f = fc(); if (q % 3) f.grid.probabilityOfPrecipitation = block([[0, 72, q % 3 === 1 ? 5 : 30]]);
    const A = build({ fc: f, radar, follows: true }, NOW), B = build({ fc: f, radar }, NOW); n++;
    assert.deepEqual(A.checks, [], JSON.stringify([wet.map(Number).join(''), A.soon, A.next])); assert.deepEqual(B.checks, []); if (checkFollows(B).length) old++;
    const k = `${A.soon.wet ? (A.soon.end == null ? 'wet on' : 'wet ending') : 'dry'} ${!A.next ? 'nothing' : A.next.single ? 'chance' : 'spell'}`; kinds[k] = (kinds[k] || 0) + 1;
    if (A.next && !A.next.single && A.soon.wet && A.soon.end != null) assert.ok(A.next.a >= Date.parse(radar.issue) + A.soon.end * 60e3);
  }
  assert.ok(old > 100); console.log('coming up:', n, 'patterns agree; the rule before disagreed in', old, JSON.stringify(kinds));
}

// how hard, hail, and thunder as an addition: the owner's list of 2026-12-26, line by line
{
  const { nameOf, level, LEVEL_DBZ } = await import('./timeline.js'), R = { rain: 1, snow: 0, ice: 0 }, N = { rain: 0, snow: 1, ice: 0 }, I = { rain: 0, snow: 0, ice: 1 }, X = { rain: 0.5, snow: 0.5, ice: 0 }, G = { rain: 0, snow: 0.6, ice: 0.4 };
  const d = (types, pop, qpf, snow = 0, thunder = 0) => { const x = { types, pop, qpf, snow, thunder }; x.lv = level(x, 'day'); return headline(x, true); };
  assert.equal(d(R, 60, 0.05), 'Light Rain Likely'); assert.equal(d(R, 60, 0.3), 'Rain Likely'); assert.equal(d(N, 90, 0.4, 5), 'Heavy Snow'); assert.equal(d(R, 40, 0.8), 'Chance of Heavy Rain'); assert.equal(d(X, 90, 0.8, 5), 'Rain and Snow');
  assert.equal(d(R, 90, 0.8, 0, 40), 'Showers and Thunderstorms'); assert.equal(d(N, 90, 0.2, 2, 40), 'Snow and Thunderstorms'); assert.equal(d(N, 90, 0.5, 6, 40), 'Heavy Snow and Thunderstorms'); assert.equal(d(I, 90, 0.3, 0, 40), 'Freezing Rain or Sleet and Thunderstorms');
  assert.equal(d(X, 90, 0.3, 2, 40), 'Rain, Snow and Thunderstorms'); assert.equal(d(G, 90, 0.3, 2, 40), 'Wintry Mix and Thunderstorms'); assert.equal(headline({ types: N, pop: 90, qpf: 0.4, snow: 5, thunder: 0 }, true), 'Snow');      // without a level: as before
  assert.deepEqual([[R, 0.09, 0], [R, 0.1, 0], [R, 0.3, 0], [R, 0.31, 0], [N, 0, 0.4], [N, 0, 0.5], [N, 0, 1], [N, 0, 1.1]].map(([types, qpf, snow]) => level({ types, qpf, snow }, 'hour')), [1, 2, 2, 3, 1, 2, 2, 3]);
  assert.deepEqual([[R, 0.1, 0], [R, 0.5, 0], [R, 0.51, 0], [N, 0, 0.9], [N, 0, 4], [N, 0, 4.1]].map(([types, qpf, snow]) => level({ types, qpf, snow }, 'day')), [2, 2, 3, 1, 2, 3]);
  // now and the next 90 minutes, with hail where the map draws it
  const at = (f, words = true) => build({ fc: fc(), words, follows: true, radar: { issue: new Date(NOW - 4 * 60e3).toISOString(), hours: Array.from({ length: 5 }, (_, k) => ({ t: T0 + (2 + k) * H1, fit: true, chance: 20, amt: null })),
    steps: Array.from({ length: 25 }, (_, i) => { const [z, hail, maybe] = f(i); return { minutes: 5 * i, kind: i ? 'fcst' : 'obs', src: 'radar', code: z ? 21 : 1, near: z ? 21 : 1, dbz: z, dbzNear: z, psnow: 0, pice: 0, ...(maybe != null ? { maybe } : {}), ...(hail ? { hail: true } : {}) }; }) } }, NOW);
  const say = (f, w) => { const T = at(f, w); assert.deepEqual(T.checks, []); return [T.now.word, T.soon.sentence]; };
  assert.deepEqual(say((i) => i < 3 ? [45, true] : [0]), ['Heavy Rain with Hail', 'Heavy rain with hail ending in about 15 minutes.']); assert.deepEqual(say(() => [45, true]), ['Heavy Rain with Hail', 'Heavy rain, possibly hail, for at least the next 90 minutes.']);
  assert.deepEqual(say((i) => i < 3 ? [45] : [0]), ['Heavy Rain', 'Heavy rain ending in about 15 minutes.']); assert.deepEqual(say((i) => i < 6 ? [i < 2 ? 25 : 45, i >= 2] : [0]), ['Light Rain', 'Light rain, possibly hail, ending in about 30 minutes.']);
  assert.equal(say((i) => i > 3 && i < 9 ? [45, true] : [0])[1], 'Rain, possibly hail, likely to start in about 20 minutes.'); assert.equal(say((i) => i < 3 ? [45, true] : [0], false)[0], 'Heavy Rain');
  // a run that says where hail is possible (RESEARCH 71): then strong rain alone no longer says it
  assert.equal(say((i) => i < 3 ? [55, false, false] : [0, false, false])[1], 'Heavy rain ending in about 15 minutes.'); assert.deepEqual(say((i) => i < 3 ? [45, false, true] : [0, false, false]), ['Heavy Rain', 'Heavy rain, possibly hail, ending in about 15 minutes.']); assert.deepEqual(say((i) => i < 3 ? [45, true, true] : [0, false, false]), ['Heavy Rain with Hail', 'Heavy rain with hail ending in about 15 minutes.']);
  const T = at((i) => i < 3 ? [45, true] : [0]); T.now.word = 'Heavy Rain'; assert.ok(check(T).some((x) => x.includes('the map has hail'))); assert.equal(T.hours.find((h) => h.wet).word, 'Heavy Rain');
  // a place without a radar part (Alaska, Puerto Rico): the words of "Coming up" pass their check, rain or snow, light to heavy (2026-12-26: they did not, and no test had such a place)
  for (const [mm, c] of [[0.5, 5], [2.54, 5], [30, 5], [2.54, -10], [30, -10]]) { const f = fc(); f.grid.quantitativePrecipitation = block([[0, 12, 0], [12, 12, mm], [24, 48, 0]]); if (c < 0) { f.grid.snowfallAmount = block([[0, 12, 0], [12, 12, mm * 10], [24, 48, 0]]); f.grid.weather = block([[0, 12, []], [12, 12, [{ coverage: 'likely', weather: 'snow', intensity: 'light' }]], [24, 48, []]]); }
    const T = build({ fc: f, words: true, follows: true }, NOW); assert.deepEqual(T.checks, [], JSON.stringify(T.next)); assert.ok(T.next && !T.next.single); }
  let seed = 11; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let q = 0; q < 1500; q++) { let z = 0; const zs = Array.from({ length: 25 }, () => { if (rnd() < 0.3) z = rnd() < 0.4 ? 0 : 15 + 5 * Math.floor(rnd() * 9); return z; }); say((i) => [zs[i], zs[i] >= 40 && rnd() < 0.5]); }
}
// a day or night beside the lower 48 with our hours in it (RESEARCH 73): never over all its hours together, never under the highest; tomorrow, which has some of our hours in the evening, as before; an area without a fit too
{
  const hs = (ours, late) => [...ours.map((pop) => ({ pop, popSrc: 'radar-ground' })), ...late.map((pop) => ({ pop, popSrc: 'nbm-1h' }))], R = { ground: true, area: 'puertorico' };
  assert.equal(areaPeriod({ v: 90 }, hs([3, 3, 13, 19], []), R).v, 27); assert.ok(areaPeriod({ v: 90 }, hs([3, 3, 13, 19], []), R).v <= 38);      // San Juan, 2026-12-26: it said 90%
  assert.equal(areaPeriod({ v: 90 }, hs([1, 1, 1], []), R).v, 3); assert.equal(areaPeriod({ v: 5 }, hs([10, 60], [40]), R).v, 60);
  for (const [per, H, r] of [[{ v: 90 }, hs([], [40, 50]), R], [null, hs([5], []), R], [{ v: 90 }, hs([5], []), { ground: true, area: 'hawaii' }], [{ v: 90 }, hs([5], []), { ground: false }], [{ v: 90 }, hs([5], []), null]]) assert.equal(areaPeriod(per, H, r), null);
  assert.equal(areaPeriod({ v: 90 }, hs([3, 3], [40]), R, 'pr', 0, false), null);
  const T = build({ fc: fc(), words: true }, NOW); assert.deepEqual(T.checks, []); T.days[0].popSrc = 'area-period'; T.days[0].pop = 100; for (const h of T.hours) h.pop = Math.min(h.pop, 1); assert.ok(check(T).some((x) => x.includes('over all its hours together')));
}
// the hours after ours in Puerto Rico (RESEARCH 74): worked out by hand from the published weights; no spike, no step where ours ends; other areas and a store without 6-hour chances untouched
{
  const P = { 1: new Map(), 6: new Map([[0, 0.3], [6 * H1, 0.3], [12 * H1, 0.3]]), 12: new Map() }, row = () => [[10, 40], [12, 45], [0, 40], [0, 98], [0, 40]].map(([a, n], i) => ({ t: i * H1, pop: i < 2 ? a : n, thunder: 90, ...(i < 2 ? { popSrc: 'radar-ground', popNbm: n } : {}) }));
  const lg = (p) => Math.log(p / (1 - p)), want = (n, L) => Math.round(100 / (1 + Math.exp(-(0.2322 * lg(Math.min(n, 0.6)) + 0.2444 * Math.exp(-L / 6) * (lg(0.12) - lg(0.45)) + 0.5101 * lg(0.3) - 1.8906))));
  const h = row(); laterHours(h, 'pr', P); assert.deepEqual(h.map((x) => x.pop), [10, 12, want(0.4, 1), want(0.98, 2), want(0.4, 3)]); assert.ok(h.slice(2).every((x) => x.thunder <= x.pop && x.popSrc === 'area-later')); assert.equal(h[3].popNbm, 98);
  for (const [area, p] of [['conus', P], [undefined, P], ['pr', null], ['pr', { ...P, 6: new Map() }]]) { const q = row(); laterHours(q, area, p); assert.deepEqual(q, row()); }
  const q = row().map(({ t, pop }) => ({ t, pop, thunder: 0 })); laterHours(q, 'pr', P); assert.ok(q.every((x) => x.popSrc === 'area-later' && x.pop < 30));      // the area's map missing: refitted all the same
}
// Alaska (RESEARCH 74): our last hour handed over within 6 hours, no step where it ends; every day and night by its own fit, within its hours
{
  const P = { 1: new Map(), 6: new Map([[0, 0.1], [6 * H1, 0.1]]), 12: new Map() }, h = Array.from({ length: 12 }, (_, i) => ({ t: i * H1, pop: i < 6 ? 45 : 9, thunder: 0, ...(i < 6 ? { popSrc: 'radar-ground', popNbm: 9 } : {}) })); laterHours(h, 'ak', P);
  const lg = (p) => Math.log(p / (1 - p)), g = Math.exp(-1 / 6), z = g * (1.326 * lg(0.45) + 0.4074) + (1 - g) * (0.1226 * lg(0.09) + 0.4259 * lg(0.1) - 0.1981); assert.equal(h[6].pop, Math.round(100 / (1 + Math.exp(-z)))); for (let i = 6; i < 12; i++) assert.ok(Math.abs(h[i].pop - h[i - 1].pop) <= 12, h.map((x) => x.pop).join());
  const day = (v, T) => areaPeriod({ v }, T.map((pop) => ({ pop })), null, 'ak'), d = day(19, [20, 30, 25, 20]); assert.ok(d.v >= 30 && d.v <= 95 && d.src === 'area-period'); assert.equal(day(90, [1, 1, 1]).v, 3); assert.equal(day(5, [95, 10]).v >= 95, true); assert.equal(areaPeriod(null, [{ pop: 5 }], null, 'ak'), null);
}
// Hawaii (RESEARCH 78): the hours as Alaska's, by its own weights; today and tonight by the NBM's chance, their hours, how far ahead they start, what of them is ours, their length: worked out by hand, within its hours
{
  const lg = (p) => Math.log(p / (1 - p)), P = { 1: new Map(), 6: new Map([[0, 0.3], [6 * H1, 0.3]]), 12: new Map() }, h = Array.from({ length: 12 }, (_, i) => ({ t: i * H1, pop: i < 6 ? 45 : 9, thunder: 0, ...(i < 6 ? { popSrc: 'radar-ground', popNbm: 9 } : {}) })); laterHours(h, 'hi', P);
  const g = Math.exp(-1 / 6), z = g * (1.2385 * lg(0.45) - 0.009) + (1 - g) * (0.1101 * lg(0.09) + 0.6998 * lg(0.3) - 0.7218); assert.equal(h[6].pop, Math.round(100 / (1 + Math.exp(-z)))); assert.ok(Math.abs(h[6].pop - 45) < 20);
  const now = 100 * H1 + 5 * 60e3, hrs = (from, n, ours, pop) => Array.from({ length: n }, (_, i) => ({ t: (100 + from + i) * H1, pop, popSrc: i < ours ? 'radar-ground' : 'area-later' })), all = (n, p) => lg(1 - (1 - p) ** n), want = (v, n, p, lead, own) => { const x = 0.5614 * lg(v) + 0.4075 * all(n, p) + 0.1885 * lead - 0.1793 * lead * lg(v) + 0.2179 * own - 0.0749 * own * lg(v) + 0.1958 * n / 24 - 0.6012; return Math.round(100 / (1 + Math.exp(-x))); };
  assert.equal(areaPeriod({ v: 40 }, hrs(0, 12, 6, 10), null, 'hi', now).v, want(0.4, 12, 0.1, 0, 0.5)); assert.equal(areaPeriod({ v: 40 }, hrs(12, 24, 0, 10), null, 'hi', now).v, want(0.4, 24, 0.1, 0.5, 0)); assert.equal(areaPeriod({ v: 40 }, hrs(84, 24, 0, 10), null, 'hi', now, false), null);
  // the days after (RESEARCH 79): how wet the place is counts too; off the map's land as before
  const { wetness } = await import('./hawaii-wet.js'), after = (v, n, p, lead, w) => { const x = 0.6555 * lg(v) + 0.3092 * all(n, p) + 0.1087 * lead - 0.2155 * lead * lg(v) + 0.553 * n / 24 + w; return Math.round(100 / (1 + Math.exp(-x))); }, hilo = wetness(19.72, -155.08), hon = wetness(21.32, -157.93); assert.ok(hilo > hon + 1 && wetness(21, -158.5) === null && wetness(40, -100) === null && wetness(null, null) === null);
  for (const w of [hilo, hon]) { assert.equal(areaPeriod({ v: 20 }, hrs(84, 24, 0, 8), null, 'hi', now, false, w).v, after(0.2, 24, 0.08, 2, w)); assert.equal(areaPeriod({ v: 20 }, hrs(30, 12, 0, 8), null, 'hi', now, false, w).v, after(0.2, 12, 0.08, 1.25, w)); } assert.equal(areaPeriod({ v: 90 }, hrs(84, 12, 0, 1), null, 'hi', now, false, hilo).v, 12);
  assert.equal(areaPeriod({ v: 90 }, hrs(0, 3, 3, 2), null, 'hi', now).v, 6); assert.equal(areaPeriod({ v: 5 }, hrs(0, 3, 3, 70), null, 'hi', now).v >= 70, true); assert.equal(areaPeriod(null, hrs(0, 3, 3, 70), null, 'hi', now), null);
}
// a day or night in Hawaii and Puerto Rico at 50% or more has the 0.01 in its chance is of, spread over its hours; under 50%, in Alaska and in the lower 48 the amounts are as they were (2026-12-27)
{
  const t0 = Math.floor(NOW / (6 * H1)) * 6 * H1, go = (area, p, q = 0) => build({ fc: { tz: 'Pacific/Honolulu', grid: {}, periods: [] }, words: true, lat: 19.72, lon: -155.08, store: { version: 'x', area, base: 'nbm', first: t0, end: t0 + 96 * H1, hilo: [], hours: Array.from({ length: 96 }, (_, i) => ({ t: t0 + i * H1, temp: 70, dpt: 65, wind: 5, wdir: 90, sky: 60, pop: 12, qpf: i === 40 ? q : 0, snow: 0, thunder: 0, types: { rain: 1, snow: 0, ice: 0 } })), windows: [6, 12].flatMap((n) => Array.from({ length: 96 / 6 - n / 6 + 1 }, (_, i) => ({ a: t0 + i * 6 * H1, b: t0 + (i * 6 + n) * H1, v: p }))) } }, NOW);
  let met = 0; for (const area of ['hi', 'pr', 'ak', 'conus']) for (const p of [80, 5]) { const T = go(area, p); assert.deepEqual(T.checks, []); for (const d of [...T.days, ...T.nights]) if (['hi', 'pr'].includes(area) && d.pop >= 50 && !d.partial) met++, assert.ok(d.qpf >= 0.01 && d.qpf < 0.03, `${area} ${d.pop} ${d.qpf}`); else if (!['hi', 'pr'].includes(area)) assert.equal(d.qpf, 0); }
  assert.ok(met >= 6, 'only ' + met + ' such periods');
}
// Alaska's amounts of the first 6 hours (RESEARCH 76): like set against like, at most 1.5 times, nothing added where the NBM has nothing; the lower 48's and Hawaii's as before. And a name for what may fall on a quiet day
{
  const steps = Array.from({ length: 25 }, (_, i) => ({ minutes: 5 * i, kind: i ? 'fcst' : 'obs', src: 'radar', code: 21, near: 21, dbz: 20, dbzNear: 20, psnow: 1, pice: 0 })), run = (area, n, q, sn, ch) => { const hs = Array.from({ length: 8 }, (_, i) => ({ t: T0 + i * H1, pop: n, qpf: q, snow: sn, thunder: 0, types: null })); const R = radarPart(hs, { issue: new Date(T0 + 60e3).toISOString(), steps, ground: true, area, hours: Array.from({ length: 5 }, (_, k) => ({ t: T0 + (1 + k) * H1, fit: true, chance: ch, amt: null })) }, T0 + 2 * 60e3); return [hs, R]; };
  const any = (n) => 1 / (1 + Math.exp(-(0.5745 * Math.log(n / (1 - n)) + 0.6698))), [a, R] = run('alaska', 20, 0.02, 0.3, 60), f = Math.min(1.5, 0.6 / any(0.2)); for (const h of a.slice(0, 6)) assert.ok(Math.abs(h.qpf - 0.02 * f) < 1e-12 && Math.abs(h.snow - 0.3 * f) < 1e-12); assert.equal(a[6].qpf, 0.02); assert.equal(R.out.trace, true); assert.ok(a[0].wet && Math.abs(R.out.steps.filter((s) => s.t < T0 + H1).reduce((q, s) => q + (s.qpf || 0), 0) - a[0].qpf) < 1e-9);
  assert.deepEqual(run('alaska', 20, 0, 0, 80)[0].slice(0, 6).map((h) => [h.qpf, h.snow]), Array(6).fill([0, 0])); const [b, Q] = run('hawaii', 20, 0, 0, 80); assert.equal(b[0].qpf, 0.01); assert.equal(b[0].snow, 0.1); assert.equal(Q.out.trace, undefined);
  const P = { 1: new Map(), 6: new Map([[0, 0.1]]), 12: new Map() }, q = [{ t: 0, pop: 5, temp: 12, thunder: 0, types: null }, { t: H1, pop: 5, temp: 50, thunder: 0, types: null }]; laterHours(q, 'ak', P); assert.deepEqual(q.map((h) => [h.types.snow, h.types.rain]), [[1, 0], [0, 1]]);
}
// one wet step alone, at every minute of the clock and every place in the 2 hours: "Coming up" never ends where it starts (K1YT, 2026-12-27: a step at 4:58, "from 5:00 to 5:00")
{
  for (let m = 0; m < 60; m++) for (let k = 1; k < 25; k++) {
    const iss = T0 + m * 6e4 + 20e3, hours = Array.from({ length: 72 }, (_, i) => ({ t: T0 - H1 + i * H1, temp: 40, dpt: 35, wind: 5, gust: null, wdir: 180, sky: 50, pop: 10, thunder: 0, psrc: 1, src: 0, tcode: 1, wx: null, qpf: 0.01, snow: 0, popBlock: null }));
    const T = build({ fc: { tz: 'America/Los_Angeles', grid: {}, periods: [] }, store: { version: 'x', area: 'conus', base: 'nbm', first: T0 - H1, end: T0 + 70 * H1, hours, hilo: [], windows: [] }, obs: null, words: true, follows: true, lat: 46, lon: -120,
      radar: { issue: new Date(iss).toISOString(), steps: Array.from({ length: 25 }, (_, i) => ({ minutes: 5 * i, kind: i ? 'fcst' : 'obs', src: 'radar', code: i === k ? 21 : 1, near: i === k ? 21 : 1, dbz: i === k ? 20 : 0, dbzNear: 0, psnow: 0, pice: 0 })), hours: Array.from({ length: 5 }, (_, q) => ({ t: T0 + H1 + q * H1, fit: true, chance: 10, amt: null })) } }, iss + 12e4);
    assert.deepEqual(T.checks, [], `${m} ${k}`); assert.ok(T.next.b >= T.next.a + 5 * 60e3 && T.next.a >= iss + 5 * k * 60e3 && T.next.a < iss + 5 * (k + 1) * 60e3, `${m} ${k}`);
  }
}
console.log('timeline tests pass');
