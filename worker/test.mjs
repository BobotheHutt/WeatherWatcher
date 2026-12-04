// Run with: node worker/test.mjs
import worker, { handleFetch, dispatch, resetHead, workflowsAt } from './index.js';
import assert from 'node:assert/strict';
const SHA1 = 'a'.repeat(40), SHA2 = 'b'.repeat(40);
let calls = [], refSha = SHA1, refOk = true;
globalThis.fetch = async (url, init) => {
  url = String(url); calls.push({ url, init });
  if (url.includes('/git/ref/heads/data')) return refOk ? Response.json({ object: { sha: refSha } }) : new Response('x', { status: 500 });
  if (url.includes('/dispatches')) return new Response(null, { status: 204 });
  if (url.endsWith('/meta.json')) return Response.json({ issued: '2026-12-03T22:22:38Z', frames: [] });
  if (url.includes('missing')) return new Response('x', { status: 404 });
  return new Response('data', { status: 200 });
};
const get = (p, env = { GH_TOKEN: 't' }) => handleFetch(new Request('https://api.weatherwatcher.net' + p), env);
const last = () => calls.at(-1).url;

// meta: looks up the commit, reads the file from that commit, adds "rev"
let r = await get('/v1/meta.json'); assert.equal(r.status, 200);
let meta = await r.json(); assert.equal(meta.rev, SHA1); assert.equal(meta.issued, '2026-12-03T22:22:38Z');
assert.equal(last(), `https://raw.githubusercontent.com/BobotheHutt/weatherwatcher/${SHA1}/meta.json`);
assert.equal(calls.find((c) => c.url.includes('/git/ref')).init.headers.Authorization, 'Bearer t');
assert.equal(r.headers.get('content-type'), 'application/json'); assert.equal(r.headers.get('cache-control'), 'public, max-age=20');

// the commit lookup is cached for a short time
const n = calls.length; await get('/v1/meta.json'); assert.equal(calls.filter((c) => c.url.includes('/git/ref')).length, 1); assert.ok(calls.length === n + 1);

// frames and motion pinned to a commit: immutable
r = await get(`/v1/regional/f30.png?v=${SHA1}`); assert.equal(r.status, 200);
assert.equal(last(), `https://raw.githubusercontent.com/BobotheHutt/weatherwatcher/${SHA1}/regional/f30.png`);
assert.equal(r.headers.get('content-type'), 'image/png'); assert.match(r.headers.get('cache-control'), /immutable/);
r = await get(`/v1/national/o-60.png?v=${SHA2}`); assert.equal(r.status, 200);
r = await get(`/v1/motion.json?v=${SHA1}`); assert.equal(r.status, 200); assert.equal(last().endsWith(`${SHA1}/motion.json`), true);

// compatibility with the first page version (v = issue time): read from the branch path, short cache
r = await get('/v1/regional/f30.png?v=2026-12-03T22:22:38Z'); assert.equal(r.status, 200);
assert.equal(last(), 'https://raw.githubusercontent.com/BobotheHutt/weatherwatcher/data/regional/f30.png'); assert.equal(r.headers.get('cache-control'), 'public, max-age=60');
r = await get('/v1/regional/f30.png'); assert.equal(r.status, 200);

// GitHub API down: meta still served from the branch path, without rev
resetHead(); refOk = false;
r = await get('/v1/meta.json'); assert.equal(r.status, 200); assert.equal(last(), 'https://raw.githubusercontent.com/BobotheHutt/weatherwatcher/data/meta.json');
assert.equal((await r.json()).rev, undefined);
refOk = true; resetHead(); refSha = SHA2; meta = await (await get('/v1/meta.json')).json(); assert.equal(meta.rev, SHA2);

// paths and methods
assert.equal((await get('/v1/regional/f30.png/extra?v=1')).status, 404);
assert.equal((await get('/v1/regional/x1.png?v=1')).status, 404);
assert.equal((await get('/nope')).status, 404);
assert.equal((await handleFetch(new Request('https://x/v1/meta.json', { method: 'POST' }))).status, 405);
assert.equal((await handleFetch(new Request('https://x/v1/meta.json', { method: 'OPTIONS' }))).status, 204);

// cron
assert.equal(await dispatch({}), 'no token');
assert.equal(await dispatch({ GH_TOKEN: 't' }), 204);
const d = calls.at(-1); assert.match(d.url, /BobotheHutt\/weatherwatcher\/actions\/workflows\/nowcast\.yml\/dispatches$/);
assert.equal(d.init.headers.Authorization, 'Bearer t'); assert.deepEqual(JSON.parse(d.init.body), { ref: 'main' });
let waited; await worker.scheduled({ scheduledTime: Date.UTC(2026, 11, 4, 6, 5) }, { GH_TOKEN: 't' }, { waitUntil: (p) => { waited = p; } });
assert.deepEqual(await waited, [204]);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 4, 6, 5)), ['nowcast.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 4, 6, 10)), ['nowcast.yml', 'hourly.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 3, 10)), ['nowcast.yml', 'hourly.yml', 'train.yml']);   // a Monday
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 3, 15)), ['nowcast.yml']);
const n0 = calls.length; await worker.scheduled({ scheduledTime: Date.UTC(2026, 11, 4, 6, 10) }, { GH_TOKEN: 't' }, { waitUntil: (p) => { waited = p; } });
await waited; assert.match(calls.at(-1).url, /workflows\/hourly\.yml\/dispatches$/); assert.equal(calls.length - n0, 2);
console.log('worker tests passed');
