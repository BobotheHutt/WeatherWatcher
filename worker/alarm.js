// The alarm for data that has stopped updating (the owner, 2026-12-26: the snow forecast stood still for three days while its job reported success). The Worker's timer looks every 5 minutes at the dates of the live data itself, not at what the jobs say of
// themselves. Too old, or missing: it starts .github/workflows/alarm.yml, which fails, and GitHub writes to the owner. An email for each new thing that is late, and about the same thing at most one a day (the owner's word, 2026-12-27; until then one a day in all, which would have
// kept two of that day's three outages from them). At least an hour apart and at most 8 a day, so that everything failing at once is a few emails. What was told is read from the titles of the alarm's own runs of the last 24 hours, [letters], one for each thing; none is sent when they cannot be read.
const H = 3600e3, REPO = 'https://api.github.com/repos/BobotheHutt/weatherwatcher/actions/workflows/alarm.yml';
// hours after which a part of the manifest is late: some runs missed, and before the site itself stops using it (days 1 to 3 at 9 hours, the hourly correction and the type at 3, an area's map at half an hour; until 2026-12-29 the first three were told of at 14 and 4, hours after)
export const LIMIT = { radar: ['Radar', 0.6], field: ['Radar map', 0.75], now: ['Temperatures now', 0.75], sat: ['Clouds', 1], satarea: ['Clouds, Alaska and Hawaii', 1.25], hawaii: ['Hawaii map', 0.6], alaska: ['Alaska map', 0.6], puertorico: ['Puerto Rico map', 0.6], store: ['Hourly forecast', 4], corr: ['Hourly correction', 2.75], type: ['Rain or snow type', 2.75],
  days: ['Days 1 to 3', 8], pop: ['Rain chances', 8], outer: ['Days 1 to 3, Alaska, Hawaii and Puerto Rico', 8] };
// what the forecast is made from, by the gatherer's list (pipeline/gather.py): a forecast made anew every hour from old pieces has a new date, so the pieces are looked at themselves. Hours, and what the site does meanwhile
export const PIECES = { airports: ['Airport reports', 1, 'the maps ask the airport service themselves'], official: ['Official NWS forecast', 3, 'the last one is used'], stations: ['Iowa station statistics', 14, 'days 1 to 3 ask Iowa themselves, or go without that adjustment'], model: ['Main weather model', 10, 'the run before it is used'], hrrr: ['Fast model', 4, 'the run before it is used'],
  gauges_hi: ['Rain gauges, Hawaii', 6, 'the map is made from the radar and the models'], gauges_pr: ['Rain gauges, Puerto Rico', 6, 'the map is made from the radar and the models'] };
const GATHERER = { quick: ['Gatherer, quick part', 0.75], slow: ['Gatherer, slow part', 0.9] }, WITHOUT = { days: 'Hourly forecast without days 1 to 3', corr: 'Hourly forecast without its correction', type: 'Hourly forecast without its rain or snow type' };
const MEANWHILE = { ...Object.fromEntries(Object.values(PIECES).map((x) => [x[0], x[2]])), ...Object.fromEntries(Object.values(GATHERER).map((x) => [x[0], 'the jobs get their data themselves'])), [WITHOUT.days]: 'the plain weather model is shown for those days', [WITHOUT.corr]: 'the plain weather model is shown for the next hours', [WITHOUT.type]: 'the weather model says what falls',
  'Days 1 to 3': 'the last one is used until it is 9 hours old, then the plain weather model', 'Hourly correction': 'the last one is used until it is 3 hours old, then the plain weather model', 'Hawaii map': 'it is taken off the site after half an hour', 'Alaska map': 'it is taken off the site after half an hour', 'Puerto Rico map': 'it is taken off the site after half an hour' };
// the snow maps, each by the time it is for
const SNOW = { next: ['forecast', 4], past: ['past', 40], depth: ['on the ground', 54] }, AREA_SNOW = { alaska: { next: 4, past: 100, depth: 100 }, hawaii: { next: 4 }, puertorico: { next: 4 } }, NAME = { alaska: 'Alaska', hawaii: 'Hawaii', puertorico: 'Puerto Rico' };

const NAMES = [...Object.values(LIMIT).map((x) => x[0]), ...Object.values(SNOW).map((x) => 'Snow ' + x[0]), ...Object.entries(AREA_SNOW).flatMap(([a, K]) => Object.keys(K).map((k) => `Snow ${SNOW[k][0]}, ${NAME[a]}`)), 'All data', ...Object.values(PIECES).map((x) => x[0]), ...Object.values(GATHERER).map((x) => x[0]), ...Object.values(WITHOUT)], LETTERS = 'abcdefghijklmnopqrstuvwxyz0123456789';
const nameOf = (x) => x.replace(/ \([^()]*\)$/, ''), letter = (x) => LETTERS[NAMES.indexOf(nameOf(x))];

/** what is late: ['Snow forecast (5 hours old, limit 4)', ...]. parts: the manifest's; more: {lists: the gatherer's quick and slow lists, made: the parts the newest hourly forecast was made with}, each left out when it could not be read */
export function late(parts, now, more = {}) {
  const out = [], age = (s) => (now - Date.parse(s)) / H, say = (n, a, lim) => { if (!(a <= lim)) out.push(Number.isFinite(a) ? `${n} (${a < 48 ? Math.round(a * 10) / 10 + ' hours' : Math.round(a / 24) + ' days'} old, limit ${lim})` : `${n} (missing)`); };
  for (const [k, [n, lim]] of Object.entries(LIMIT)) say(n, age(parts[k] && parts[k].issue), lim);
  // of a kind (24, 48 and 72 hours) the oldest speaks for all; one that is not there counts as missing
  const kind = (n, P, k, lim) => { const L = k === 'depth' ? ['depth'] : [24, 48, 72].map((h) => k + h), a = L.map((q) => { const x = P && P[q]; return x ? age(k === 'next' ? x.start : k === 'past' ? x.end : x.time) : NaN; }); say(n, a.some((v) => !Number.isFinite(v)) ? NaN : Math.max(...a), lim); };
  for (const [k, [n, lim]] of Object.entries(SNOW)) kind('Snow ' + n, parts.snow && parts.snow.products, k, lim);
  for (const [a, K] of Object.entries(AREA_SNOW)) for (const [k, lim] of Object.entries(K)) kind(`Snow ${SNOW[k][0]}, ${NAME[a]}`, parts.snowarea && parts.snowarea.areas && parts.snowarea.areas[a] && parts.snowarea.areas[a].products, k, lim);
  for (const [k, [n, lim]] of Object.entries(GATHERER)) { const l = more.lists && more.lists[k]; if (l) say(n, age(l.made), lim); }
  const I = Object.assign({}, ...Object.values(more.lists || {}).map((l) => (l && l.items) || {}));
  for (const [k, [n, lim]] of Object.entries(PIECES)) if (I[k] && I[k].newest) say(n, age(I[k].newest), lim);
  // a forecast made without a part that is itself in time: the one sign that they do not find each other. When the part is late, that has been said
  if (more.made && !out.some((x) => x.startsWith('Hourly forecast ('))) for (const [k, n] of Object.entries(WITHOUT)) if (!more.made[k] && !out.some((x) => nameOf(x) === LIMIT[k][0])) out.push(`${n} (made ${parts.store.issue.slice(11, 16)} UTC)`);
  return out;
}

/** every thing it can speak of has its own letter */
export const letters = () => NAMES.map((n) => letter(n));

/** one look. read: () => the manifest, with lists and made as late() takes them. -> what was done, for the log and the tests */
export async function alarm(env, now, read) {
  if (!env || !env.GH_TOKEN) return 'no token';
  let L; try { const r = await read(); L = late(r.parts, now, r); } catch (e) { L = ['All data (the list of what is live cannot be read)']; }
  if (!L.length) return 'all fresh';
  const head = { Authorization: `Bearer ${env.GH_TOKEN}`, Accept: 'application/vnd.github+json', 'User-Agent': 'weatherwatcher-worker', 'X-GitHub-Api-Version': '2022-11-28' };
  let runs; try { const r = await fetch(`${REPO}/runs?per_page=30`, { headers: head }); if (!r.ok) return `late, silent: the last alarms cannot be read (${r.status})`; runs = (await r.json()).workflow_runs; } catch (e) { runs = null; }
  if (!Array.isArray(runs)) return 'late, silent: the last alarms cannot be read';
  runs = runs.map((w) => ({ t: Date.parse(w.created_at), told: (/\[([a-z0-9]+)\]\s*$/.exec(w.display_title || '') || [])[1] })).filter((w) => !(now - w.t >= 24 * H));
  const fresh = L.filter((x) => !runs.some((w) => w.told == null || w.told.includes(letter(x)))), still = L.filter((x) => !fresh.includes(x));      // a title that cannot be read told of everything
  if (!fresh.length) return 'late, already told today';
  if (runs.length >= 8 || runs.some((w) => !(now - w.t >= H))) return 'late, told a moment ago: waits';
  const some = (l) => l.slice(0, 3).map(nameOf).join('; ') + (l.length > 3 ? ` and ${l.length - 3} more` : ''), say = (x) => x + (MEANWHILE[nameOf(x)] ? ': ' + MEANWHILE[nameOf(x)] : ''), what = [...fresh.map(say), ...still.map((x) => 'Still: ' + x)].join('; '), short = `${some(fresh)}${still.length ? ` (still: ${some(still)})` : ''} [${L.map(letter).join('')}]`;
  const r = await fetch(`${REPO}/dispatches`, { method: 'POST', headers: { ...head, 'Content-Type': 'application/json' }, body: JSON.stringify({ ref: 'main', inputs: { what: what.length > 1800 ? what.slice(0, 1800) + ' ...' : what, short } }) });
  return `told (${r.status}): ${what}`;
}
