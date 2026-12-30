// what has not come is started again, and not too often (restart.js)
import { missing, held, restart, MOST } from './restart.js';
import { workflowsAt } from './index.js';
import assert from 'node:assert/strict';
const H = 3600e3, M = 60e3, iso = (t) => new Date(t).toISOString(), at = (s) => Date.parse(`2026-12-30T${s}:00Z`), P = (o) => Object.fromEntries(Object.entries(o).map(([k, t]) => [k, { issue: t == null ? undefined : iso(t) }]));
const good = (now) => { const h = Math.floor(now / H) * H - (now % H < 16 * M ? H : 0), T = Math.floor((now - 3.5 * H) / (6 * H)) * 6 * H + 3 * H; return P({ corr: h, type: h, store: h - H + 20 * M, days: T, pop: T, outer: T }); };
// a day in which all goes as it should: never anything to start
for (let t = at('00:00'); t < at('00:00') + 24 * H; t += 5 * M) assert.deepEqual(missing(good(t), t), [], iso(t));
// one part late: its job
const now = at('08:40'), G = good(now), w = (o, t = now) => missing({ ...good(t), ...P(o) }, t).map((x) => x[0]);
assert.deepEqual(w({ corr: at('06:00') }), ['hourly.yml']); assert.deepEqual(w({ type: null }), ['hourly.yml']); assert.deepEqual(w({ store: at('06:00') }), ['store.yml']); assert.deepEqual(w({ store: at('06:00'), corr: at('06:00') }), ['hourly.yml']);
assert.deepEqual(w({ corr: at('06:00') }, at('08:10')), []);                                   // the clock is starting it
for (const k of ['days', 'pop', 'outer']) { assert.deepEqual(w({ [k]: at('03:00') }, at('10:25')), []); assert.deepEqual(w({ [k]: at('03:00') }, at('10:35')), ['days13.yml']); assert.deepEqual(w({ [k]: at('09:00') }, at('10:35')), []); }
assert.deepEqual(w({ days: at('03:00'), store: at('07:00') }, at('10:35')), ['days13.yml']);      // it makes the forecast at its end
// the limit
const L = MOST['hourly.yml'], run = (ago, status = 'completed') => ({ created_at: iso(now - ago * M), status });
assert.equal(held([], now, L), ''); assert.equal(held([run(30), run(90)], now, L), ''); assert.match(held([run(30, 'in_progress')], now, L), /going/); assert.match(held([run(30, 'queued')], now, L), /going/); assert.equal(held([run(300, 'in_progress')], now, L), '');      // a run GitHub has forgotten holds nothing up for ever
assert.match(held([run(10)], now, L), /moment/); assert.match(held([run(25), run(50), run(75), run(100)], now, L), /4 runs/); assert.equal(held([run(25), run(50), run(75), run(130)], now, L), ''); assert.match(held(null, now, L), /cannot be read/);
// against a GitHub that starts jobs: what is run, and that a job that always fails is not started without end
async function play(from, hours, o) {
  const runs = { 'hourly.yml': [], 'days13.yml': [], 'store.yml': [] }, parts = good(from), log = []; let lost = o.lost || 0; const went = (f, t, by) => { runs[f].unshift({ created_at: iso(t), status: 'in_progress', end: t + (o.takes || 30) * M, by, ok: !(o.fails && o.fails(f, t)) }); log.push([f, by, iso(t).slice(11, 16)]); };
  globalThis.fetch = async (u) => { if (o.dead) throw new Error('dead'); const f = /workflows\/([^/]+)/.exec(u)[1]; return new Response(JSON.stringify({ workflow_runs: runs[f].map(({ created_at, status }) => ({ created_at, status })) })); };
  for (let t = from; t < from + hours * H; t += 5 * M) {
    for (const f in runs) for (const r of runs[f]) if (r.status !== 'completed' && r.end <= t) { r.status = 'completed'; if (r.ok) { const s = Date.parse(r.created_at), h = Math.floor(s / H) * H; if (f === 'hourly.yml') parts.corr = parts.type = { issue: iso(h) }; if (f === 'days13.yml') { const T = Math.floor((s - 3 * H) / (6 * H)) * 6 * H + 3 * H; parts.days = parts.pop = parts.outer = { issue: iso(T) }; } parts.store = { issue: iso(s + 10 * M) }; } }
    for (const f of workflowsAt(t)) if (runs[f]) { if (o.loses && o.loses(f, t)) continue; went(f, t, 'clock'); }
    await restart({ GH_TOKEN: 'x' }, t, async () => ({ parts }), async (_, f) => { went(f, t, 'restart'); return 204; });
  }
  return { log, again: log.filter((x) => x[1] === 'restart'), parts };
}
assert.deepEqual((await play(at('00:00'), 24, {})).again, []); assert.deepEqual((await play(at('00:00'), 24, { takes: 50 })).again, []);      // all well, and all slow: nothing extra
let r = await play(at('00:00'), 6, { loses: (f, t) => f === 'hourly.yml' && iso(t).slice(11, 13) === '02' }); assert.equal(r.again.length, 1); assert.equal(r.again[0][0], 'hourly.yml'); assert.ok(r.again[0][2] <= '02:50');      // GitHub loses one start
r = await play(at('08:00'), 4, { loses: (f) => f === 'days13.yml' }); assert.deepEqual(r.again.map((x) => x[0]), ['days13.yml']); assert.equal(r.again[0][2], '10:30');
r = await play(at('00:00'), 24, { fails: () => true }); for (const f of ['hourly.yml', 'days13.yml', 'store.yml']) { const T = r.log.filter((x) => x[0] === f).map((x) => at(x[2])); for (const t of r.again.filter((x) => x[0] === f).map((x) => at(x[2]))) assert.ok(T.filter((x) => x <= t && t - x < MOST[f].hours * H).length <= MOST[f].most, f); }
assert.ok(r.log.length <= 70, `${r.log.length} runs in a day in which everything fails`); console.log(`a day in which every run fails: ${r.log.length} runs, ${r.again.length} of them started again`);
assert.deepEqual((await play(at('00:00'), 12, { fails: () => true, dead: true })).again, []);      // GitHub's list cannot be read
assert.deepEqual(await restart({}, now, null, null), ['no token']); assert.match((await restart({ GH_TOKEN: 'x' }, now, async () => { throw new Error('x'); }, null))[0], /cannot be read/);
console.log('restart tests pass');
