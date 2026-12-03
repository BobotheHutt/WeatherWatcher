// WeatherWatcher API Worker.
//  1. Cron: starts the nowcast workflow every 5 minutes through GitHub's workflow_dispatch API. GitHub's own schedule
//     is not reliable on this account (see docs/DESIGN.md). Needs a Worker secret GH_TOKEN: a fine-grained token for
//     this repository only, Actions: read and write. It expires; renew it before then.
//  2. Fetch: serves the published nowcast files from the "data" branch with a short edge cache, so browsers never
//     read GitHub directly.

const GH_REPO = 'BobotheHutt/weatherwatcher';
const WORKFLOW = 'nowcast.yml';
const RAW = `https://raw.githubusercontent.com/${GH_REPO}/data`;

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type',
};

const FRAME = /^\/v1\/(regional|national)\/([of]-?\d{1,3})\.png$/;
const VERSION = /^[0-9TZ:.-]{1,32}$/;

// raw.githubusercontent.com keeps files for 5 minutes, so a changing query string is added upstream: the minute for
// the small index files, and the issue time (the "v" parameter the page takes from meta.json) for the images.
async function upstream(path, cb, ttl, type, browserTtl) {
  const res = await fetch(`${RAW}/${path}?cb=${encodeURIComponent(cb)}`, { cf: { cacheEverything: true, cacheTtl: ttl } });
  if (!res.ok) return new Response('No data yet', { status: res.status === 404 ? 404 : 502, headers: CORS });
  return new Response(res.body, {
    headers: { ...CORS, 'Content-Type': type, 'Cache-Control': `public, max-age=${browserTtl}` },
  });
}

export async function handleFetch(request) {
  if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return new Response('Method not allowed', { status: 405, headers: CORS });
  }
  const url = new URL(request.url);
  const minute = String(Math.floor(Date.now() / 60000));
  if (url.pathname === '/v1/meta.json') return upstream('meta.json', minute, 30, 'application/json', 30);
  if (url.pathname === '/v1/motion.json') {
    const v = url.searchParams.get('v');
    return upstream('motion.json', v && VERSION.test(v) ? v : minute, 300, 'application/json', 300);
  }
  const m = url.pathname.match(FRAME);
  if (m) {
    const v = url.searchParams.get('v');
    if (!v || !VERSION.test(v)) return new Response('Missing version', { status: 400, headers: CORS });
    return upstream(`${m[1]}/${m[2]}.png`, v, 600, 'image/png', 600);
  }
  if (url.pathname === '/') return new Response('WeatherWatcher API', { headers: { ...CORS, 'Content-Type': 'text/plain' } });
  return new Response('Not found', { status: 404, headers: CORS });
}

export async function dispatch(env) {
  if (!env.GH_TOKEN) return 'no token';
  const r = await fetch(`https://api.github.com/repos/${GH_REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${env.GH_TOKEN}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'weatherwatcher-api',
    },
    body: JSON.stringify({ ref: 'main' }),
  });
  if (!r.ok) console.log('dispatch failed', r.status);
  return r.status;
}

export default {
  fetch: (request) => handleFetch(request),
  scheduled: (event, env, ctx) => { ctx.waitUntil(dispatch(env).catch((e) => console.log('dispatch error', String(e)))); },
};
