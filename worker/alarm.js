// The alarm for data that has stopped updating (the owner, 2026-12-26: the snow forecast stood still for three days while its job reported success). The Worker's timer looks every 5 minutes at the dates of the live data itself, not at what the jobs say of
// themselves. Too old, or missing: it starts .github/workflows/alarm.yml, which fails, and GitHub writes to the owner. An email for each new thing that is late, and about the same thing at most one a day (the owner's word, 2026-12-27; until then one a day in all, which would have
// kept two of that day's three outages from them). At least an hour apart and at most 8 a day, so that everything failing at once is a few emails. What was told is read from the titles of the alarm's own runs of the last 24 hours, [letters], one for each thing; none is sent when they cannot be read.
const H = 3600e3, REPO = 'https://api.github.com/repos/BobotheHutt/weatherwatcher/actions/workflows/alarm.yml';
// hours after which a part of the manifest is late (about twice its usual greatest age, or more)
export const LIMIT = { radar: ['Radar', 0.75], field: ['Radar map', 1], now: ['Temperatures now', 1.5], sat: ['Clouds', 1.25], satarea: ['Clouds, Alaska and Hawaii', 1.25], hawaii: ['Hawaii map', 1], alaska: ['Alaska map', 1], puertorico: ['Puerto Rico map', 1], store: ['Hourly forecast', 4], corr: ['Hourly correction', 4], type: ['Rain or snow type', 4],
  days: ['Days 1 to 3', 14], pop: ['Rain chances', 14], outer: ['Days 1 to 3, Alaska, Hawaii and Puerto Rico', 14] };
// the snow maps, each by the time it is for
const SNOW = { next: ['forecast', 4], past: ['past', 40], depth: ['on the ground', 54] }, AREA_SNOW = { alaska: { next: 4, past: 100, depth: 100 }, hawaii: { next: 4 }, puertorico: { next: 4 } }, NAME = { alaska: 'Alaska', hawaii: 'Hawaii', puertorico: 'Puerto Rico' };

const NAMES = [...Object.values(LIMIT).map((x) => x[0]), ...Object.values(SNOW).map((x) => 'Snow ' + x[0]), ...Object.entries(AREA_SNOW).flatMap(([a, K]) => Object.keys(K).map((k) => `Snow ${SNOW[k][0]}, ${NAME[a]}`)), 'All data'], LETTERS = 'abcdefghijklmnopqrstuvwxyz0123456789';
const nameOf = (x) => x.replace(/ \([^()]*\)$/, ''), letter = (x) => LETTERS[NAMES.indexOf(nameOf(x))];

/** what is late: ['Snow forecast (5 hours old, limit 4)', ...]. parts: the manifest's */
export function late(parts, now) {
  const out = [], age = (s) => (now - Date.parse(s)) / H, say = (n, a, lim) => { if (!(a <= lim)) out.push(Number.isFinite(a) ? `${n} (${a < 48 ? Math.round(a * 10) / 10 + ' hours' : Math.round(a / 24) + ' days'} old, limit ${lim})` : `${n} (missing)`); };
  for (const [k, [n, lim]] of Object.entries(LIMIT)) say(n, age(parts[k] && parts[k].issue), lim);
  // of a kind (24, 48 and 72 hours) the oldest speaks for all; one that is not there counts as missing
  const kind = (n, P, k, lim) => { const L = k === 'depth' ? ['depth'] : [24, 48, 72].map((h) => k + h), a = L.map((q) => { const x = P && P[q]; return x ? age(k === 'next' ? x.start : k === 'past' ? x.end : x.time) : NaN; }); say(n, a.some((v) => !Number.isFinite(v)) ? NaN : Math.max(...a), lim); };
  for (const [k, [n, lim]] of Object.entries(SNOW)) kind('Snow ' + n, parts.snow && parts.snow.products, k, lim);
  for (const [a, K] of Object.entries(AREA_SNOW)) for (const [k, lim] of Object.entries(K)) kind(`Snow ${SNOW[k][0]}, ${NAME[a]}`, parts.snowarea && parts.snowarea.areas && parts.snowarea.areas[a] && parts.snowarea.areas[a].products, k, lim);
  return out;
}

/** every thing it can speak of has its own letter */
export const letters = () => NAMES.map((n) => letter(n));

/** one look. read: () => the manifest. -> what was done, for the log and the tests */
export async function alarm(env, now, read) {
  if (!env || !env.GH_TOKEN) return 'no token';
  let L; try { L = late((await read()).parts, now); } catch (e) { L = ['All data (the list of what is live cannot be read)']; }
  if (!L.length) return 'all fresh';
  const head = { Authorization: `Bearer ${env.GH_TOKEN}`, Accept: 'application/vnd.github+json', 'User-Agent': 'weatherwatcher-worker', 'X-GitHub-Api-Version': '2022-11-28' };
  let runs; try { const r = await fetch(`${REPO}/runs?per_page=30`, { headers: head }); if (!r.ok) return `late, silent: the last alarms cannot be read (${r.status})`; runs = (await r.json()).workflow_runs; } catch (e) { runs = null; }
  if (!Array.isArray(runs)) return 'late, silent: the last alarms cannot be read';
  runs = runs.map((w) => ({ t: Date.parse(w.created_at), told: (/\[([a-z0-9]+)\]\s*$/.exec(w.display_title || '') || [])[1] })).filter((w) => !(now - w.t >= 24 * H));
  const fresh = L.filter((x) => !runs.some((w) => w.told == null || w.told.includes(letter(x)))), still = L.filter((x) => !fresh.includes(x));      // a title that cannot be read told of everything
  if (!fresh.length) return 'late, already told today';
  if (runs.length >= 8 || runs.some((w) => !(now - w.t >= H))) return 'late, told a moment ago: waits';
  const some = (l) => l.slice(0, 3).map(nameOf).join('; ') + (l.length > 3 ? ` and ${l.length - 3} more` : ''), what = [...fresh, ...still.map((x) => 'Still: ' + x)].join('; '), short = `${some(fresh)}${still.length ? ` (still: ${some(still)})` : ''} [${L.map(letter).join('')}]`;
  const r = await fetch(`${REPO}/dispatches`, { method: 'POST', headers: { ...head, 'Content-Type': 'application/json' }, body: JSON.stringify({ ref: 'main', inputs: { what: what.length > 1800 ? what.slice(0, 1800) + ' ...' : what, short } }) });
  return `told (${r.status}): ${what}`;
}
