// The last night of the forecast, scored through the site's own code (docs/RESEARCH.md section 90): node research/lastnight/score.mjs DIR. Files by fetch.py. Intervals: 2,000 resamples of the dates
import fs from 'node:fs';
import { nbmWindows, popPeriod, laterHours, areaPeriod, ourPop } from '../../worker/timeline.js';
import { wetness } from '../../worker/hawaii-wet.js';
const D = process.argv[2], H = 36e5, tzOf = (d, lon) => d === 'hi' ? 'Pacific/Honolulu' : d === 'pr' ? 'America/Puerto_Rico' : d === 'ak' ? 'America/Anchorage' : lon < -114 ? 'America/Los_Angeles' : lon < -101 ? 'America/Denver' : lon < -87 ? 'America/Chicago' : 'America/New_York';
const F = {}, hr = (tz, t) => +(F[tz] ||= new Intl.DateTimeFormat('en-US', { timeZone: tz, hour: 'numeric', hourCycle: 'h23' })).format(t);
let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length;
function diff(R, f, g) {      // mean of f - g over the rows, and its interval by date
  const by = new Map(); for (const r of R) { const o = by.get(r.day) || [0, 0]; o[0] += f(r) - g(r); o[1]++; by.set(r.day, o); } const A = [...by.values()], B = [];
  for (let k = 0; k < 2000; k++) { let s = 0, n = 0; for (let i = 0; i < A.length; i++) { const x = A[Math.floor(rnd() * A.length)]; s += x[0]; n += x[1]; } B.push(s / n); } B.sort((a, b) => a - b); return `${(mean(R.map((r) => f(r) - g(r)))).toFixed(4)} [${B[50].toFixed(4)}, ${B[1949].toFixed(4)}]`;
}
const said = (R, k) => [[0, 10], [10, 30], [30, 50], [50, 70], [70, 101]].map(([a, b]) => { const q = R.filter((r) => r[k] >= a && r[k] < b); return q.length < 20 ? null : `${mean(q.map((r) => r[k])).toFixed(0)}/${(100 * mean(q.map((r) => +r.wet))).toFixed(0)} (${q.length})`; }).filter(Boolean).join(', ');
for (const dom of ['co', 'ak', 'hi', 'pr']) {
  if (!fs.existsSync(`${D}/nbm_${dom}.json`)) continue;
  const N = JSON.parse(fs.readFileSync(`${D}/nbm_${dom}.json`)), O = new Map(); let head = null;
  for (const l of fs.readFileSync(`${D}/obs_${dom}.csv`, 'utf8').split('\n')) { const c = l.split(','); if (!head) { head = c; continue; } if (c.length < 6) continue; const [s, v, , , t, p, w] = c, k = s + v.slice(0, 0); if (!O.has(k)) O.set(k, []); O.get(k).push([Date.parse(v.replace(' ', 'T') + 'Z'), t === 'M' ? null : +t, p === 'M' ? null : +p, w || '']); }
  const lows = [], temps = [], days = [], hoursR = [];
  for (const [day, V] of Object.entries(N.days)) N.ids.forEach((id, i) => {
    const run = Date.parse(day + 'T18:00Z'), [lat, lon] = N.at[i], tz = tzOf(dom, lon), v = (k) => V[k] ? V[k][i] : null, f = (k) => (v(k) - 273.15) * 1.8 + 32; if (v('t186') == null || v('n186') == null) return;
    const ob = O.get(id) || [], at = (t) => { const a = Math.floor((t - run) / H / 3) * 3, x = (t - run) / H - a; return x ? f('t' + a) * (1 - x / 3) + f('t' + (a + 3)) * x / 3 : f('t' + a); };
    let six = run + 160 * H; while (hr(tz, six) !== 6) six += H; const near = (a, b) => ob.filter((r) => r[0] > a && r[0] <= b);
    // lows: 7 PM to 8 AM; before: the lowest of the hours to 04 UTC, as the site had it
    for (const [n, k, eve] of [['last', 'n186', six + 13 * H], ['before it', 'n162', six - 11 * H]]) {
      const q = near(eve - 10 * 6e4, eve + 13 * H).filter((r) => r[1] != null); if (new Set(q.map((r) => Math.floor(r[0] / H))).size < 11) continue; const o = Math.min(...q.map((r) => r[1])), old = []; if (n === 'last') for (let t = eve; t < run + 178 * H; t += H) old.push(at(t));
      if (Math.abs(f(k) - o) <= 40) lows.push({ day, n, ours: f(k), was: old.length ? Math.min(...old) : null, o });
    }
    for (const L of [162, 165, 168, 171, 174, 177, 180, 183, 186]) { const t = run + L * H, q = ob.filter((r) => r[1] != null && Math.abs(r[0] - t) <= 15 * 6e4); if (q.length && v('t' + L) != null) temps.push({ day, L, e: f('t' + L) - q[0][1] }); }
    // chances: the day whole (6 AM to 6 AM) against as far as the site had it
    const list = []; for (const [k, a] of Object.entries(V)) { const m = /^p(6|12)(\d{3})$/.exec(k); if (m && a[i] != null) list.push({ a: run + (m[2] - m[1]) * H, b: run + m[2] * H, v: a[i] }); } const P = nbmWindows(list); if (!P || P[6].size < 5) return;
    const mk = () => { const h = Array.from({ length: 24 }, (_, k) => ({ t: six + k * H, local: hr(tz, six + k * H), pop: 0, temp: at(six + k * H) })); ourPop(h, P); return h; };
    const falls = (r) => r[3].split(' ').some((w) => /RA|DZ|SN|SG|PL|IC|GS|GR|UP|SH/.test(w) && !/VC|BL|DR/.test(w)), plain = mk(), ours = mk(); if (dom !== 'co') laterHours(ours, dom, P);
    const wet = (a, b) => { const q = near(a, b); if (dom === 'ak') return q.length ? q.some(falls) : null; const p = q.filter((r) => r[2] != null); return p.length ? p.some((r) => r[2] >= 0.01) : null; };
    const W = plain.map((h) => wet(h.t, h.t + H)); if (W.filter((x) => x != null).length < 21) return; const all = W.some(Boolean), say = (hs) => { const per = popPeriod(P, hs, 7), a = dom === 'co' ? null : areaPeriod(per, hs, null, dom, six - 7 * 24 * H, false, dom === 'hi' ? wetness(lat, lon) : null); return Math.max((a || per || { v: 0 }).v, ...hs.map((h) => h.pop)); };
    const cut = ours.filter((h) => h.t < run + 178 * H), p0 = popPeriod(P, plain, 7); days.push({ day, now: say(ours), was: say(cut), nbm: Math.max(p0 ? p0.v : 0, ...plain.map((h) => h.pop)), wet: all });
    plain.forEach((h, k) => { if (W[k] == null) return; let w = W[k]; if (dom === 'ak') { const m = h.t + H / 2, q = ob.filter((r) => Math.abs(r[0] - m) <= H / 2).sort((a, b) => Math.abs(a[0] - m) - Math.abs(b[0] - m))[0]; if (!q) return; w = falls(q); } hoursR.push({ day, night: h.t >= run + 178 * H, nbm: h.pop, now: ours[k].pop, wet: w }); });
  });
  const mae = (R, k) => mean(R.map((r) => Math.abs(r[k] - r.o))).toFixed(2), bias = (R, k) => mean(R.map((r) => r[k] - r.o)).toFixed(2), br = (k) => (r) => (r[k] / 100 - r.wet) ** 2, B = (R, k) => mean(R.map(br(k))).toFixed(4);
  console.log(`\n== ${dom}: ${Object.keys(N.days).length} dates, ${N.ids.length} airports`); const L = lows.filter((r) => r.n === 'last'), Lb = lows.filter((r) => r.n !== 'last'), Lw = L.filter((r) => r.was != null);
  console.log(`low of the last night: MAE ${mae(L, 'ours')} bias ${bias(L, 'ours')} (${L.length}); of the night before ${mae(Lb, 'ours')} (${Lb.length})`); if (Lw.length) console.log(`  as the site had it ${mae(Lw, 'was')} bias ${bias(Lw, 'was')}, ours on the same ${mae(Lw, 'ours')}; difference ${diff(Lw, (r) => Math.abs(r.ours - r.o), (r) => Math.abs(r.was - r.o))} deg F (${Lw.length})`);
  console.log('temperature MAE by hours after the run:', [162, 165, 168, 171, 174, 177, 180, 183, 186].map((q) => { const R = temps.filter((r) => r.L === q); return R.length ? `${q}: ${mean(R.map((r) => Math.abs(r.e))).toFixed(2)}` : ''; }).join(' '));
  if (days.length) console.log(`the last day's chance (${days.length} days, rain on ${(100 * mean(days.map((r) => +r.wet))).toFixed(0)}%): Brier whole ${B(days, 'now')}, cut ${B(days, 'was')}, difference ${diff(days, br('now'), br('was'))}` + (dom === 'co' ? '' : `; the NBM alone ${B(days, 'nbm')}, ours against it ${diff(days, br('now'), br('nbm'))}`) + `\n  said and fell, whole: ${said(days, 'now')}\n  cut: ${said(days, 'was')}`);
  for (const [n, q] of [['the hours before', false], ['the new hours', true]]) { const R = hoursR.filter((r) => r.night === q); if (R.length) console.log(`${n}: Brier ${B(R, 'now')}` + (dom === 'co' ? `, always saying how often it rained ${((m) => (m * (1 - m)).toFixed(4))(mean(R.map((x) => +x.wet)))}` : `, the NBM alone ${B(R, 'nbm')}, difference ${diff(R, br('now'), br('nbm'))}`) + `; said and fell ${said(R, 'now')} (${R.length})`); }
}
