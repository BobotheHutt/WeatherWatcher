// What is missing is started again (the last stage of the gatherer's plan, docs/HANDOFF.md). The Worker's clock starts each job at its time; a start that GitHub loses, or a job that fails, left a part old until the clock came round: an hour for the hourly forecast, six for days 1 to 3.
// Every 5 minutes the dates of the live data are looked at, and the job whose part has not come is started. The radar's jobs and the gatherer are not here: the clock starts them every 5 and 10 minutes as it is.
// The limit: never while a run of that job is waiting or going, not within 20 minutes of the last start, and no more than `most` runs of it, the clock's own among them, in `hours`. That is read from GitHub's list of runs, so nothing has to be remembered; when the list cannot be read nothing is started.
const H = 3600e3, M = 60e3, REPO = 'https://api.github.com/repos/BobotheHutt/WeatherWatcher/actions/workflows/';
// hours after which a part should have been replaced. Until 2026-12-30 the hourly forecast was at most 1.7 hours old and its correction 1.3 when the next came; the alarm writes at 4 and 2.75
export const DUE = { corr: 1.75, type: 1.75, store: 2.25 }, SIX = { days: 1.5, pop: 1.5, outer: 1.5 };
export const MOST = { 'hourly.yml': { most: 4, hours: 2 }, 'store.yml': { most: 2, hours: 2, also: ['hourly.yml', 'days13.yml'] }, 'days13.yml': { most: 3, hours: 4 } };      // also: jobs that make the same part at their end; while one of them goes it is on its way

/** the jobs to start, and why: [[workflow, why], ...]. parts: the manifest's */
export function missing(parts, now) {
  const age = (k) => { const a = (now - Date.parse(parts[k] && parts[k].issue)) / H; return Number.isFinite(a) ? a : Infinity; }, d = new Date(now), m = d.getUTCMinutes(), out = [], say = (k) => `${k} ${age(k) === Infinity ? 'missing' : age(k).toFixed(1) + ' h old'}`;
  // days 1 to 3 are of 03, 09, 15 and 21 UTC, started 20 minutes after: a newer issue is due from an hour and a half after its time on
  const six = Object.keys(SIX).filter((k) => { const t = now - SIX[k] * H, D = 6 * H, T = Math.floor((t - 3 * H) / D) * D + 3 * H; return !(Date.parse(parts[k] && parts[k].issue) >= T); });
  if (six.length) out.push(['days13.yml', six.map(say).join(', ')]);
  // from 5 past to a quarter past the hour the clock starts the hourly job itself
  const old = Object.keys(DUE).filter((k) => age(k) > DUE[k]);
  if (old.length && !(m >= 5 && m < 15)) { if (old.some((k) => k !== 'store')) out.push(['hourly.yml', old.map(say).join(', ')]); else if (!six.length) out.push(['store.yml', say('store')]); }      // the forecast alone is late: it is made from what there is, without the hour's other work; days13.yml makes it too
  return out;
}

/** whether GitHub's list of a job's runs, the newest first, lets it be started: '' or why not */
export function held(runs, now, { most, hours }) {
  if (!Array.isArray(runs)) return 'the list of its runs cannot be read';
  if (runs.some((r) => r.status !== 'completed' && now - Date.parse(r.created_at) < 3 * H)) return 'a run is going';
  const at = runs.map((r) => Date.parse(r.created_at)).filter((t) => t <= now + M);
  if (at.some((t) => now - t < 20 * M)) return 'started a moment ago';
  const n = at.filter((t) => now - t < hours * H).length; return n >= most ? `${n} runs in ${hours} hours: left to the clock and the alarm` : '';
}

/** one look: read() -> the manifest; start(env, workflow) starts it. -> what was done, a line for each */
export async function restart(env, now, read, start) {
  if (!env || !env.GH_TOKEN) return ['no token'];
  let L; try { L = missing((await read()).parts, now); } catch (e) { return ['the list of what is live cannot be read']; }
  const out = [];
  for (const [w, why] of L) {
    const list = async (f) => { try { const r = await fetch(`${REPO}${f}/runs?per_page=20`, { headers: { Authorization: `Bearer ${env.GH_TOKEN}`, Accept: 'application/vnd.github+json', 'User-Agent': 'weatherwatcher-worker', 'X-GitHub-Api-Version': '2022-11-28' }, signal: AbortSignal.timeout(8000) }); if (r.ok) return (await r.json()).workflow_runs; } catch (e) { /* held says so */ } return null; };
    let no = held(await list(w), now, MOST[w]); for (const f of MOST[w].also || []) if (!no && /cannot be read|going/.test(held(await list(f), now, { most: 1e9, hours: 1 }))) no = `${f} is going, or cannot be read`; out.push(no ? `${w} not started (${why}): ${no}` : `${w} started (${why}): ${await start(env, w)}`);
  }
  return out;
}
