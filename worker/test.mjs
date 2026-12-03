// Run with: node worker/test.mjs
import worker, { handleFetch, dispatch } from './index.js';
import assert from 'node:assert/strict';
const calls = [];
globalThis.fetch = async (url, init) => {
  calls.push({ url: String(url), init });
  if (String(url).includes('api.github.com')) return new Response(null, { status: 204 });
  if (String(url).includes('missing')) return new Response('x', { status: 404 });
  return new Response('data', { status: 200 });
};
const get = (p) => handleFetch(new Request('https://api.weatherwatcher.net' + p));
let r = await get('/v1/meta.json'); assert.equal(r.status, 200); assert.equal(r.headers.get('content-type'), 'application/json');
assert.match(calls.at(-1).url, /^https:\/\/raw\.githubusercontent\.com\/BobotheHutt\/weatherwatcher\/data\/meta\.json\?cb=\d+$/);
r = await get('/v1/regional/f30.png?v=2026-12-03T21:54:38Z'); assert.equal(r.status, 200); assert.equal(r.headers.get('content-type'), 'image/png');
assert.match(calls.at(-1).url, /\/data\/regional\/f30\.png\?cb=2026-12-03T21%3A54%3A38Z$/);
r = await get('/v1/national/o-60.png?v=1'); assert.equal(r.status, 200);
assert.equal((await get('/v1/regional/f30.png')).status, 400);                       // version required
assert.equal((await get('/v1/regional/f30.png/extra?v=1')).status, 404);             // exact paths only
assert.equal((await get('/v1/regional/f30.png?v=../../x')).status, 400);
assert.equal((await get('/v1/regional/x1.png?v=1')).status, 404);
assert.equal((await handleFetch(new Request('https://x/v1/meta.json', { method: 'POST' }))).status, 405);
assert.equal(await dispatch({}), 'no token');
assert.equal(await dispatch({ GH_TOKEN: 't' }), 204);
const d = calls.at(-1); assert.match(d.url, /BobotheHutt\/weatherwatcher\/actions\/workflows\/nowcast\.yml\/dispatches$/);
assert.equal(d.init.headers.Authorization, 'Bearer t'); assert.deepEqual(JSON.parse(d.init.body), { ref: 'main' });
let waited; await worker.scheduled({}, { GH_TOKEN: 't' }, { waitUntil: (p) => { waited = p; } }); assert.equal(await waited, 204);
console.log('worker tests passed');
