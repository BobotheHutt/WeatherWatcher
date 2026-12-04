// WeatherWatcher API Worker.
//  1. Cron: starts the nowcast workflow every 5 minutes through GitHub's workflow_dispatch API; at 10 minutes past each hour
//     also the hourly temperature, dew point and wind correction (hourly.yml), and on Mondays at 03:10 UTC its weekly
//     retraining (train.yml). GitHub's own schedule
//     is not reliable on this account (see docs/DESIGN.md). Needs a Worker secret GH_TOKEN: a fine-grained token for
//     this repository only, Actions: read and write. It expires; renew it before then.
//  2. Fetch: serves the published nowcast files from the "data" branch. raw.githubusercontent.com caches a branch
//     path for 5 minutes and ignores the query string, so the Worker first looks up which commit the branch points to
//     (cached 20 seconds) and then reads every file from that exact commit. Commit URLs never change, so they can be
//     cached for a long time, and all files a page uses come from the same cycle.

const GH_REPO = 'BobotheHutt/weatherwatcher';
const WORKFLOW = 'nowcast.yml';
const RAW = `https://raw.githubusercontent.com/${GH_REPO}`;
const HEAD_TTL_MS = 20000;

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type',
};

const FRAME = /^\/v1\/(regional|national)\/([of]-?\d{1,3})\.png$/;
const SHA = /^[0-9a-f]{40}$/;

let head = { sha: null, at: 0 };   // per-isolate cache of the commit the data branch points to

function ghHeaders(env) {
  const h = { Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'weatherwatcher-api' };
  if (env && env.GH_TOKEN) h.Authorization = `Bearer ${env.GH_TOKEN}`;
  return h;
}

export async function headSha(env) {
  if (head.sha && Date.now() - head.at < HEAD_TTL_MS) return head.sha;
  try {
    const r = await fetch(`https://api.github.com/repos/${GH_REPO}/git/ref/heads/data`, { headers: ghHeaders(env) });
    if (r.ok) {
      const sha = ((await r.json()).object || {}).sha;
      if (SHA.test(sha)) { head = { sha, at: Date.now() }; return sha; }
    }
  } catch (e) { /* fall through to the last known commit */ }
  return head.sha;
}

export function resetHead() { head = { sha: null, at: 0 }; }

async function file(ref, path, ttl) {
  return fetch(`${RAW}/${ref}/${path}`, { cf: { cacheEverything: true, cacheTtl: ttl } });
}

function reply(body, type, cache) {
  return new Response(body, { headers: { ...CORS, 'Content-Type': type, 'Cache-Control': cache } });
}

export async function handleFetch(request, env = {}) {
  if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return new Response('Method not allowed', { status: 405, headers: CORS });
  }
  const url = new URL(request.url);
  const v = url.searchParams.get('v');

  if (url.pathname === '/v1/meta.json') {
    const sha = await headSha(env);
    // without a commit (GitHub API unavailable) fall back to the branch path, which may be up to 5 minutes old
    const res = await file(sha || 'data', 'meta.json', sha ? 86400 : 30);
    if (!res.ok) return new Response('No data yet', { status: res.status === 404 ? 404 : 502, headers: CORS });
    if (!sha) return reply(res.body, 'application/json', 'public, max-age=20');
    const meta = await res.json();
    return reply(JSON.stringify({ ...meta, rev: sha }), 'application/json', 'public, max-age=20');
  }

  let path = null, type = null;
  if (url.pathname === '/v1/motion.json') { path = 'motion.json'; type = 'application/json'; }
  const m = url.pathname.match(FRAME);
  if (m) { path = `${m[1]}/${m[2]}.png`; type = 'image/png'; }
  if (path) {
    // a commit id pins the file for good; without one (fallback mode) read the branch path
    const pinned = v && SHA.test(v);
    const res = await file(pinned ? v : 'data', path, pinned ? 86400 : 60);
    if (!res.ok) return new Response('No data', { status: res.status === 404 ? 404 : 502, headers: CORS });
    return reply(res.body, type, pinned ? 'public, max-age=86400, immutable' : 'public, max-age=60');
  }

  if (url.pathname === '/') return new Response('WeatherWatcher API', { headers: { ...CORS, 'Content-Type': 'text/plain' } });
  return new Response('Not found', { status: 404, headers: CORS });
}

// which workflows to start at a cron time (every 5 minutes): the nowcast always, the hourly correction at :10 (the NBM run
// started at T-2h and the HRRR run started at T-1h are complete by then), the retraining on Mondays at 03:10 UTC
export function workflowsAt(ms) {
  const t = new Date(ms), m = t.getUTCMinutes(), out = [WORKFLOW];
  if (m >= 10 && m < 15) {
    out.push('hourly.yml');
    if (t.getUTCDay() === 1 && t.getUTCHours() === 3) out.push('train.yml');
  }
  return out;
}

export async function dispatch(env, workflow = WORKFLOW) {
  if (!env.GH_TOKEN) return 'no token';
  const r = await fetch(`https://api.github.com/repos/${GH_REPO}/actions/workflows/${workflow}/dispatches`, {
    method: 'POST',
    headers: ghHeaders(env),
    body: JSON.stringify({ ref: 'main' }),
  });
  if (!r.ok) console.log('dispatch failed', workflow, r.status);
  return r.status;
}

export default {
  fetch: (request, env) => handleFetch(request, env),
  scheduled: (event, env, ctx) => {
    const when = event && event.scheduledTime ? event.scheduledTime : Date.now();
    ctx.waitUntil(Promise.all(workflowsAt(when).map((w) => dispatch(env, w).catch((e) => console.log('dispatch error', w, String(e))))));
  },
};
