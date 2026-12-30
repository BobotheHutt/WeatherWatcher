// Run with: node worker/test.mjs
import worker, { handleFetch, dispatch, workflowsAt, metarText, trimAlerts, lccIJ, daysPart, typePart, popPart, soonPart, again } from './index.js';
import { deflateSync } from 'node:zlib';
import assert from 'node:assert/strict';
const ID1 = '20261203222500123-radar', ID2 = '20261203223000456-corr';
const RADAR1 = { issue: '2026-12-03T22:22:38Z', base: 'radar/v3/20261203222238/', meta: 'radar/v3/20261203222238/meta.json' };
const RADAR2 = { issue: '2026-12-03T22:28:36Z', base: 'radar/v3/20261203222836/', meta: 'radar/v3/20261203222836/meta.json' };
const SAT = { issue: '2026-12-03T22:10:00Z', base: 'sat/v2/', frames: [{ name: '202612032210', time: '2026-12-03T22:10:00Z' }] };
const MF = {
  [ID1]: { id: ID1, time: '2026-12-03T22:25:00Z', parts: { radar: RADAR1, sat: SAT, snow: { issue: '2026-12-03T20:00:00Z', products: {} } } },
  [ID2]: { id: ID2, time: '2026-12-03T22:30:00Z', parts: { radar: RADAR2, sat: { ...SAT, frames: [{ name: '202612032100', time: '2026-12-03T21:00:00Z' }] }, snow: { issue: '2026-12-03T22:00:00Z', products: { depth: {} } } } },
};
let calls = [], latestId = ID1;
globalThis.fetch = async (url, init) => {
  url = String(url); calls.push({ url, init });
  if (url.includes('/dispatches')) return new Response(null, { status: 204 });
  if (url.split('?')[0].endsWith('/manifest/latest.json')) return Response.json(MF[latestId]);
  const v = url.match(/\/manifest\/v\/(.+)\.json$/); if (v) return MF[v[1]] ? Response.json(MF[v[1]]) : new Response('x', { status: 404 });
  if (url.endsWith('/meta.json')) return Response.json({ issued: url.includes('222238') ? RADAR1.issue : RADAR2.issue, frames: [], sat: 'stale', uses: {} });
  if (url.includes('missing')) return new Response('x', { status: 404 });
  return new Response('data', { status: 200 });
};
const get = (p, env = { GH_TOKEN: 't' }) => handleFetch(new Request('https://api.weatherwatcher.net' + p), env);
const last = () => calls.at(-1).url;
const noGitHub = () => assert.ok(!calls.some((c) => /api\.github\.com\/repos\/[^/]+\/[^/]+\/git|raw\.githubusercontent/.test(c.url)), 'page views must not reach GitHub');

// the manifest: the radar run's meta, its base, the manifest's id as rev, the issue times; the satellite while within 75 minutes of the radar
let r = await get('/v1/manifest'); assert.equal(r.status, 200);
let meta = await r.json(); assert.equal(meta.rev, ID1); assert.equal(meta.issued, RADAR1.issue); assert.equal(meta.base, RADAR1.base);
assert.deepEqual(meta.manifest, { id: ID1, time: '2026-12-03T22:25:00Z', issues: { radar: RADAR1.issue, sat: SAT.issue, snow: '2026-12-03T20:00:00Z' } });
assert.deepEqual(meta.sat, SAT); assert.equal(meta.snowmap, undefined); assert.equal(meta.uses, undefined);      // a snow entry without products is left out
assert.equal(r.headers.get('content-type'), 'application/json'); assert.equal(r.headers.get('cache-control'), 'public, max-age=10');
// an area beside the lower 48 is named while it is no more than half an hour behind the radar, by what the map needs only
assert.deepEqual(meta.regions, undefined);
for (const [min, there] of [[-4, true], [12, true], [31, false]]) {
  const real = globalThis.fetch, e = { issue: new Date(Date.parse(RADAR1.issue) - min * 60e3).toISOString(), base: 'radar/region/hawaii/x/', index: 'radar/region/hawaii/x/index.json', coords: [-163.5, 25, -151.5, 15.8] };
  globalThis.fetch = async (u, o) => { const q = await real(u, o); if (!String(u.url || u).includes('/manifest/')) return q; const M = await q.json(); M.parts.hawaii = { ...e, place: { file: 'x' } }; return Response.json(M); };
  const m = await (await get('/v1/manifest')).json(); globalThis.fetch = real; assert.deepEqual(m.regions, there ? { hawaii: e } : undefined); assert.equal(m.base, RADAR1.base);
}
// a newer manifest: the newest is read again (no cache in tests); its satellite is 88 minutes older than its radar, so left out
latestId = ID2; meta = await (await get('/v1/meta.json')).json(); assert.equal(meta.rev, ID2); assert.equal(meta.sat, undefined); assert.deepEqual(meta.snowmap.products, { depth: {} });
// a page that names the older version gets that version, immutable; an unknown or removed one gets the newest
r = await get(`/v1/manifest?m=${ID1}`); meta = await r.json(); assert.equal(meta.rev, ID1); assert.equal(meta.issued, RADAR1.issue); assert.match(r.headers.get('cache-control'), /immutable/);
meta = await (await get('/v1/manifest?m=20261203000000000-radar')).json(); assert.equal(meta.rev, ID2);
meta = await (await get('/v1/manifest?m=../x')).json(); assert.equal(meta.rev, ID2);
// the frames by their earlier addresses: sent to the run the manifest names
r = await get(`/v1/regional/f30.png?v=${ID1}`); assert.equal(r.status, 302); assert.equal(r.headers.get('location'), `https://data.weatherwatcher.net/${RADAR1.base}now/regional/f30.png`);
r = await get('/v1/national/o-60.png?v=abc'); assert.equal(r.headers.get('location'), `https://data.weatherwatcher.net/${RADAR2.base}now/national/o-60.png`);
r = await get('/v1/motion.json'); assert.equal(r.headers.get('location'), `https://data.weatherwatcher.net/${RADAR2.base}motion.json`);
noGitHub();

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
const waits = [], wait = { waitUntil: (p) => waits.push(p) }, jobs = () => calls.filter((c) => c.url.includes('/dispatches') && !c.url.includes('/alarm.yml/')); await worker.scheduled({ scheduledTime: Date.UTC(2026, 11, 4, 6, 5) }, { GH_TOKEN: 't' }, wait);
await Promise.all(waits); assert.deepEqual(await waits[0], [204]); assert.equal(waits.length, 3);      // the jobs, and on their own what is started again and the alarm's look
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 4, 6, 5)), ['nowcast.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 4, 6, 10)), ['nowcast.yml', 'hourly.yml', 'gather.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 3, 10)), ['nowcast.yml', 'hourly.yml', 'train.yml', 'gather.yml']);   // a Monday
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 3, 15)), ['nowcast.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 13, 20)), ['nowcast.yml', 'gather.yml', 'score.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 13, 25)), ['nowcast.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 12, 20)), ['nowcast.yml', 'gather.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 3, 20)), ['nowcast.yml', 'gather.yml', 'days13.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 21, 20)), ['nowcast.yml', 'gather.yml', 'days13.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 9, 25)), ['nowcast.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 6, 20)), ['nowcast.yml', 'gather.yml']);
assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 7, 45)), ['nowcast.yml', 'gathercheck.yml']); assert.deepEqual(workflowsAt(Date.UTC(2026, 11, 7, 6, 45)), ['nowcast.yml']);
const n0 = jobs().length; await worker.scheduled({ scheduledTime: Date.UTC(2026, 11, 4, 6, 10) }, { GH_TOKEN: 't' }, wait);
await Promise.all(waits); assert.deepEqual(jobs().slice(n0).map((c) => /workflows\/(\w+)\.yml\/dispatches$/.exec(c.url)[1]), ['nowcast', 'hourly', 'gather']);

// /v1/forecast: the timeline and the alerts, one line each; a failed part has "err"; a station report too old is skipped for the next station
{
  const T = new Date(Math.floor(Date.now() / 3600e3) * 3600e3 - 3600e3).toISOString().replace('.000Z', '+00:00'), now = new Date(Date.now() - 20 * 60e3).toISOString(), old = new Date(Date.now() - 3 * 3600e3).toISOString();
  globalThis.caches = undefined; calls = [];
  const FM = { id: '20200101030500000-pop', time: '2020-01-01T03:05:00Z', parts: { corr: { issue: '2020-01-01T00:00Z', path: 'corr/2020010100' },
    days: { issue: '2020-01-01T03:00Z', path: 'corr/days/2020010103' }, type: { issue: '2020-01-01T03:00Z', path: 'type/2020010103' },
    pop: { issue: '2020-01-01T03:00Z', path: 'pop/2020010103' } } };
  globalThis.fetch = async (url) => {
    calls.push({ url: String(url) });
    url = String(url);
    const J = (x) => Response.json(x);
    if (url.includes('/points/')) return J({ properties: { forecastGridData: 'https://api.weather.gov/gridpoints/PDT/1,2', forecastHourly: 'https://api.weather.gov/h',
      forecast: 'https://api.weather.gov/d', observationStations: 'https://api.weather.gov/st', timeZone: 'America/Los_Angeles', relativeLocation: { properties: { city: 'Richland', state: 'WA' } } } });
    if (url.endsWith('/gridpoints/PDT/1,2')) return J({ properties: { updateTime: T, elevation: { value: 120 }, temperature: { uom: 'degC', values: [{ validTime: T + '/PT6H', value: 5 }] }, extra: { values: [1] } } });
    if (url.endsWith('/h')) return J({ properties: { periods: [{ startTime: T, shortForecast: 'Patchy Fog', other: 1 }] } });
    if (url.endsWith('/d')) return J({ properties: { periods: [{ startTime: T, endTime: T, name: 'Tonight', isDaytime: false, temperature: 33, shortForecast: 'Fog', detailedForecast: 'Fog.', icon: 'x' }] } });
    if (url.includes('/st?limit=4')) return J({ features: [['KAAA', -119.2, 46.2], ['KBBB', -119.3, 46.3]].map(([id, lo, la]) => ({ properties: { stationIdentifier: id, name: id, elevation: { value: 130 } }, geometry: { coordinates: [lo, la] } })) });
    if (url.includes('/stations/KAAA/observations/latest')) return J({ properties: { timestamp: old, temperature: { value: 9 } } });
    if (url.includes('/stations/KBBB/observations/latest')) return J({ properties: { timestamp: now, temperature: { value: 5 }, textDescription: 'Fog', seaLevelPressure: { value: 102000 } } });
    if (url.includes('/stations/KBBB/observations?')) return J({ features: [] });
    if (url.includes('/alerts/active')) return new Response('x', { status: 503 });
    if (url.endsWith('/manifest/latest.json') || url.endsWith('/manifest/v/' + FM.id + '.json')) return J(FM);
    if (/\/manifest\/v\//.test(url)) return new Response('x', { status: 404 });
    throw new Error('unexpected ' + url);
  };
  const pend = []; r = await handleFetch(new Request('https://api.weatherwatcher.net/v1/forecast?lat=46.287&lon=-119.294'), {}, { waitUntil: (p) => pend.push(p) });
  assert.equal(r.status, 200); assert.match(r.headers.get('Content-Type'), /ndjson/);
  const parts = Object.fromEntries((await r.text()).trim().split('\n').map((l) => JSON.parse(l)).map((x) => [x.k, x]));
  assert.deepEqual(Object.keys(parts).sort(), ['alerts', 'tl']);
  const tl = parts.tl.v;
  assert.equal(tl.tz, 'America/Los_Angeles'); assert.deepEqual(tl.rel, { city: 'Richland', state: 'WA' }); assert.deepEqual(tl.checks, []);
  assert.equal(tl.hours.length, 6); assert.equal(tl.quoted.periods[0].text, 'Fog.');
  assert.ok(parts.alerts.err);                                         // the page fetches the alerts itself
  assert.equal(tl.now.src, 'station'); assert.equal(tl.now.station, 'KBBB'); assert.equal(tl.now.temp, 41); assert.equal(tl.now.word, 'Fog');
  assert.equal(tl.versions.ours, null); assert.equal(tl.versions.days, null);   // an old correction and old days 1 to 3 are not used
  // the manifest's version is recorded, and "Forecast updated" is its time (docs/AUDIT2.md A3); no GitHub on a page view
  assert.equal(tl.versions.manifest, FM.id); assert.equal(tl.versions.issues.corr, '2020-01-01T00:00Z'); assert.equal(tl.updated, Date.parse(FM.time));
  noGitHub(); assert.ok(!calls.some((c) => /latest\.json$/.test(c.url) && !c.url.endsWith('/manifest/latest.json')), 'no part read from its own pointer');
  // a page that names the version reads that one
  calls = []; r = await handleFetch(new Request(`https://api.weatherwatcher.net/v1/forecast?lat=46.287&lon=-119.294&m=${FM.id}`), {}, { waitUntil() {} });
  assert.equal((await r.text()).trim().split('\n').map((l) => JSON.parse(l)).find((x) => x.k === 'tl').v.versions.manifest, FM.id);
  assert.ok(calls.some((c) => c.url.endsWith(`/manifest/v/${FM.id}.json`)));
  assert.equal((await handleFetch(new Request('https://api.weatherwatcher.net/v1/forecast?lat=x'), {})).status, 400);

  // a METAR newer than the NWS feed is used (with the pressure change from the METAR 3 hours before); both too old gives "old"
  const prev = globalThis.fetch, t = (min) => Math.round((Date.now() - min * 60e3) / 1000);
  globalThis.fetch = async (url) => {
    url = String(url);
    if (url.includes('aviationweather.gov') && url.includes('KBBB')) return Response.json([
      { obsTime: t(5), temp: 8.3, dewp: 7.2, wdir: 150, wspd: 8, visib: '10+', slp: 1028.2, wxString: '-RA', clouds: [{ cover: 'OVC' }] },
      { obsTime: t(185), temp: 8.9, dewp: 4.4, wdir: 'VRB', wspd: 2, visib: '10+', slp: 1028.7, wxString: null, clouds: [{ cover: 'BKN' }] }]);
    if (url.includes('aviationweather.gov')) return Response.json([{ obsTime: t(200), temp: 9, dewp: 1, wspd: 0, clouds: [] }]);
    return prev(url);
  };
  r = await handleFetch(new Request('https://api.weatherwatcher.net/v1/forecast?lat=46.287&lon=-119.294'), {}, { waitUntil() {} });
  let o = (await r.text()).trim().split('\n').map((l) => JSON.parse(l)).find((x) => x.k === 'tl').v.now;
  assert.equal(o.src, 'station'); assert.equal(o.station, 'KBBB'); assert.equal(o.word, 'Light Rain');
  assert.equal(o.temp, 46.9); assert.equal(o.wind, 9.2); assert.equal(o.vis, 16093.44); assert.equal(Math.round(o.dp3), -50);
  globalThis.fetch = async (url) => {
    url = String(url);
    if (url.includes('aviationweather.gov')) return Response.json([{ obsTime: t(120), temp: 9, dewp: 1, wspd: 0, clouds: [] }]);
    if (url.includes('/observations/latest')) return Response.json({ properties: { timestamp: new Date(Date.now() - 3 * 3600e3).toISOString(), temperature: { value: 9 } } });
    return prev(url);
  };
  r = await handleFetch(new Request('https://api.weatherwatcher.net/v1/forecast?lat=46.287&lon=-119.294'), {}, { waitUntil() {} });
  o = (await r.text()).trim().split('\n').map((l) => JSON.parse(l)).find((x) => x.k === 'tl').v;
  assert.equal(o.now.src, 'forecast'); assert.equal(o.obsWhy, 'old');
  globalThis.fetch = prev;
}
assert.equal(metarText('-RA BR', ['OVC']), 'Light Rain and Mist');
assert.equal(metarText('+TSRA', []), 'Thunderstorm, heavy rain');
assert.equal(metarText('-SHSN', []), 'Light Snow Showers');
assert.equal(metarText('-FZDZ', []), 'Light Freezing Drizzle');
assert.equal(metarText('VCSH', ['SCT', 'BKN']), 'Mostly Cloudy');
assert.equal(metarText(null, ['CLR']), 'Clear');
assert.equal(metarText(null, []), null);
// /v1/alerts: marine alerts and test messages left out, zones sorted by kind, marine zones dropped from a land alert,
// storm-based polygons kept (rounded), UGC codes used when there are no zone links
{
  const Z = (k, c) => `https://api.weather.gov/zones/${k}/${c}`;
  const F = (props, geometry = null) => ({ geometry, properties: { status: 'Actual', id: 'urn:x', event: 'E', sent: 's', onset: 'o', expires: 'x', ...props } });
  const fc = { features: [
    F({ id: 'a', event: 'Small Craft Advisory', geocode: { UGC: ['ANZ330', 'PZZ130'] }, affectedZones: [Z('forecast', 'ANZ330')] }),
    F({ id: 'b', status: 'Test', geocode: { UGC: ['TXZ211'] }, affectedZones: [Z('forecast', 'TXZ211')] }),
    F({ id: 'c', event: 'Coastal Flood Advisory', ends: 'e', geocode: { UGC: ['NJZ012', 'ANZ450'] }, affectedZones: [Z('forecast', 'NJZ012'), Z('forecast', 'ANZ450'), Z('county', 'NJC029')] }),
    F({ id: 'd', event: 'Red Flag Warning', geocode: { UGC: ['HIZ328'] }, affectedZones: [Z('fire', 'HIZ328')] }),
    F({ id: 'e', event: 'Tornado Warning', geocode: { UGC: ['OKC109'] }, affectedZones: [Z('county', 'OKC109')] }, { type: 'Polygon', coordinates: [[[-97.123456, 35.1], [-97, 35.2], [-97.1, 35.3], [-97.123456, 35.1]]] }),
    F({ id: 'f', event: 'Tornado Watch', geocode: { UGC: ['KSC001', 'KSC003'] }, affectedZones: [] }),
    F({ id: 'g', event: 'Special Marine Warning', geocode: { UGC: ['GMZ655'] } }, { type: 'Polygon', coordinates: [[[-90, 29], [-89, 29], [-89, 30], [-90, 29]]] })] };
  const t = trimAlerts(fc);
  assert.deepEqual(t.map((a) => a.id), ['c', 'd', 'e', 'f']);
  assert.deepEqual([t[0].z, t[0].c, t[0].f, t[0].end], [['NJZ012'], ['NJC029'], undefined, 'e']);
  assert.deepEqual(t[1].f, ['HIZ328']); assert.equal(t[1].end, 'x');
  assert.equal(t[2].g.coordinates[0][0][0], -97.1235); assert.equal(t[2].c, undefined);
  assert.deepEqual(t[3].c, ['KSC001', 'KSC003']);
  const prev = globalThis.fetch;
  globalThis.fetch = async (url) => (String(url).includes('/alerts/active?status=actual') ? Response.json(fc) : prev(url));
  r = await handleFetch(new Request('https://api.weatherwatcher.net/v1/alerts'), {}, { waitUntil() {} });
  assert.equal(r.status, 200); assert.equal(r.headers.get('cache-control'), 'public, max-age=60');
  const body = await r.json(); assert.equal(body.a.length, 4); assert.ok(body.t);
  globalThis.fetch = async (url) => (String(url).includes('/alerts/active') ? new Response('x', { status: 503 }) : prev(url));
  r = await handleFetch(new Request('https://api.weatherwatcher.net/v1/alerts'), {}, { waitUntil() {} });
  assert.equal(r.status, 502); assert.ok((await r.json()).err);
  globalThis.fetch = prev;
}
// days 1 to 3: the place's tile is read by byte range and unpacked (temperature and dew point as stored, wind in mph, then the highs and lows)
{
  const grid = { proj: 'lcc', nx: 2345, ny: 1597, dx_m: 2539.703, dy_m: 2539.703, lat1: 19.229, lon1: 233.7234, lov: 265, latin1: 25, latin2: 25, lad: 25, radius_m: 6371200 };
  const lat = 46.287, lon = -119.294, [jf, if_] = lccIJ(grid, lat, lon), j = Math.round(jf), i = Math.round(if_), T = 64, nl = 2, tx = Math.ceil(grid.nx / T);
  const k = Math.floor(j / T) * tx + Math.floor(i / T), tile = new Int16Array((3 * nl + 2) * T * T).fill(-32768);
  [[0, 0, 201], [0, 1, 215], [1, 0, 150], [2, 0, 87], [3, 0, 255]].forEach(([v, L, x]) => { tile[((v * nl + L) * T + (j % T)) * T + (i % T)] = x; });
  const blob = deflateSync(Buffer.from(tile.buffer)), offsets = new Array(k).fill(0).concat([0, blob.length]);
  const issue = new Date(Math.floor(Date.now() / 3600e3) * 3600e3 - 3600e3).toISOString().slice(0, 13) + ':00Z';
  const prev = globalThis.fetch; let range = null;
  globalThis.fetch = async (url, o) => {
    url = String(url);
    if (url.endsWith('/corr/days/x/meta.json')) return Response.json({ issue, leads_h: [12, 15], grid, tile: T,
      hilo: [{ kind: 'max', start: '2026-12-12T12:00Z', end: '2026-12-13T00:00Z' }, { kind: 'min', start: '2026-12-13T00:00Z', end: '2026-12-13T12:00Z' }], tiles_x: tx, offsets, missing: -32768 });
    if (url.endsWith('/corr/days/x/grid.bin')) { range = o.headers.Range; return new Response(blob, { status: 206 }); }
    return prev(url, o);
  };
  const d = await daysPart(lat.toFixed(4), lon.toFixed(4), { issue, path: 'corr/days/x' }, { waitUntil() {} });
  assert.equal(range, `bytes=0-${blob.length - 1}`);
  const h = d.h;
  assert.equal(h.length, 2); assert.equal(h[0].t, Date.parse(issue) + 12 * 3600e3);
  assert.deepEqual([h[0].th, h[0].dh, h[1].th, h[1].dh, h[1].wind], [20.1, 15, 21.5, null, null]); assert.equal(Math.round(h[0].wind * 100), 1001);
  assert.deepEqual(d.hl, [{ kind: 'max', s: Date.parse('2026-12-12T12:00Z'), e: Date.parse('2026-12-13T00:00Z'), v: 25.5 },
    { kind: 'min', s: Date.parse('2026-12-13T00:00Z'), e: Date.parse('2026-12-13T12:00Z'), v: null }]);
  globalThis.fetch = prev;
}
// precipitation type for the next hours: the place's cell of its tile (uint8 per 250, 255 = none), snow then icing for each valid hour
{
  const lat = 39.1, lon = -94.58, g = { lat0: 54.975, lon0: -129.975, step: 0.04, ny: 875, nx: 1750 }, T = 64, nh = 3, tx = Math.ceil(g.nx / T);
  const j = Math.round((g.lat0 - lat) / g.step), i = Math.round((lon - g.lon0) / g.step), k = Math.floor(j / T) * tx + Math.floor(i / T);
  const tile = new Uint8Array(2 * nh * T * T).fill(255);
  [[0, 0, 200], [0, 1, 100], [1, 0, 25], [1, 1, 150]].forEach(([v, L, x]) => { tile[((v * nh + L) * T + (j % T)) * T + (i % T)] = x; });
  const blob = deflateSync(Buffer.from(tile.buffer)), offsets = new Array(k).fill(0).concat([0, blob.length]);
  const h0 = Math.floor(Date.now() / 3600e3) * 3600e3, iso = (t) => new Date(t).toISOString().slice(0, 16) + 'Z';
  const prev = globalThis.fetch; let range = null;
  globalThis.fetch = async (url, o) => {
    url = String(url);
    if (url.endsWith('/type/x/meta.json')) return Response.json({ issue: iso(h0), valid: [0, 1, 2].map((n) => iso(h0 + n * 3600e3)), grid: g, tile: T, tiles_x: tx, offsets });
    if (url.endsWith('/type/x/grid.bin')) { range = o.headers.Range; return new Response(blob, { status: 206 }); }
    return prev(url, o);
  };
  const ty = await typePart(lat, lon, { issue: iso(h0), path: 'type/x' }, { waitUntil() {} });
  assert.equal(range, `bytes=0-${blob.length - 1}`);
  assert.deepEqual(ty, [{ t: h0, snow: 0.8, ice: 0.1 }, { t: h0 + 3600e3, snow: 0.4, ice: 0.6 }, { t: h0 + 7200e3, snow: null, ice: null }]);
  globalThis.fetch = prev;
}
// the NBM's chances: the place's cell of its tile, one plane per window, 255 left out
{
  const grid = { proj: 'lcc', nx: 2345, ny: 1597, dx_m: 2539.703, dy_m: 2539.703, lat1: 19.229, lon1: 233.7234, lov: 265, latin1: 25, latin2: 25, lad: 25, radius_m: 6371200 };
  const lat = 46.287, lon = -119.294, [jf, if_] = lccIJ(grid, lat, lon), j = Math.round(jf), i = Math.round(if_), T = 64, tx = Math.ceil(grid.nx / T);
  const k = Math.floor(j / T) * tx + Math.floor(i / T), tile = new Uint8Array(3 * T * T).fill(255);
  [[0, 12], [2, 70]].forEach(([p, x]) => { tile[(p * T + (j % T)) * T + (i % T)] = x; });
  const blob = deflateSync(Buffer.from(tile.buffer)), offsets = new Array(k).fill(0).concat([0, blob.length]);
  const issue = new Date(Math.floor(Date.now() / 3600e3) * 3600e3 - 3600e3).toISOString().slice(0, 13) + ':00Z';
  const windows = [['2026-12-13T07:00Z', '2026-12-13T08:00Z'], ['2026-12-13T06:00Z', '2026-12-13T12:00Z'], ['2026-12-13T06:00Z', '2026-12-13T18:00Z']];
  const prev = globalThis.fetch;
  globalThis.fetch = async (url, o) => {
    url = String(url);
    if (url.endsWith('/pop/x/meta.json')) return Response.json({ issue, windows, grid, tile: T, tiles_x: tx, offsets, missing: 255 });
    if (url.endsWith('/pop/x/grid.bin')) return new Response(blob, { status: 206 });
    return prev(url, o);
  };
  const p = await popPart(lat.toFixed(4), lon.toFixed(4), { issue, path: 'pop/x' }, { waitUntil() {} });
  assert.deepEqual(p, [{ a: Date.parse(windows[0][0]), b: Date.parse(windows[0][1]), v: 12 }, { a: Date.parse(windows[2][0]), b: Date.parse(windows[2][1]), v: 70 }]);
  globalThis.fetch = prev;
}
// the next 90 minutes at a place: one tile of radar/v3/<issue>/soon.bin, the cell's bytes per frame (pipeline/soon.py)
{
  const issue = new Date(Date.now() - 5 * 60e3).toISOString().slice(0, 19) + 'Z', T = 32, W = 3, H = 2;
  const bounds = { west: -100, east: -97, south: 40, north: 42 }, mY = (la) => Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360));
  const cx = 1, cy = 1, lon = bounds.west + (cx + 0.5) / W * 3, yy = mY(42) - (cy + 0.5) / H * (mY(42) - mY(40)), lat = (2 * Math.atan(Math.exp(yy)) - Math.PI / 2) * 180 / Math.PI;
  const tile = new Uint8Array(2 * 6 * T * T), put = (f, v, x) => { tile[((f * 6 + v) * T + cy) * T + cx] = x; };
  [31, 40, 11, 15, 200, 10].forEach((x, v) => put(0, v, x));          // now: 30 dBZ, 40 near, estimate 0.5, near 0.7, snow, no ice
  [0, 0, 255, 0, 0, 0].forEach((x, v) => put(1, v, x));               // 5 minutes: no coverage, no precipitation frame
  const z = deflateSync(Buffer.from(tile)), head = new Uint32Array([8, 8 + z.length]);
  const blob = Buffer.concat([Buffer.from(head.buffer), z]), file = `radar/v3/${issue.slice(0, 19).replace(/[-:T]/g, '')}/soon.bin`;
  const L = { issue, file, tile: T, tiles_x: 1, tiles_y: 1, width: W, height: H, bounds, typed: true, iced: true,
    frames: [{ name: 'o0', minutes: 0, kind: 'obs' }, { name: 'f5', minutes: 5, kind: 'fcst' }] };
  const prev = globalThis.fetch;
  globalThis.fetch = async (url, o) => {
    url = String(url);
    if (url.split('?')[0].endsWith('/manifest/latest.json')) return Response.json({ id: '20261203222500123-radar', time: issue, parts: { radar: { issue, soon: L } } });
    if (url.endsWith('/' + file)) { const [a, b] = o.headers.Range.slice(6).split('-').map(Number); return new Response(blob.subarray(a, b + 1), { status: 206 }); }
    return prev(url, o);
  };
  const v = await soonPart(lat, lon, { issue, soon: L }, { waitUntil() {} });
  assert.equal(v.issue, issue);
  assert.deepEqual(v.series, [{ minutes: 0, kind: 'obs', at: 30, near: 40, covered: true, pat: 0.5, pnear: 0.7, psnow: 200 / 255, pice: 10 / 255 },
    { minutes: 5, kind: 'fcst', at: -1, near: 0, covered: false, pat: null, pnear: null, psnow: null, pice: null }]);
  assert.equal((await soonPart(43, lon, { issue, soon: L }, { waitUntil() {} })).series, null);                // outside the grid
  r = await get(`/v1/soon?lat=${lat}&lon=${lon}`); assert.equal(r.status, 200); assert.equal((await r.json()).issue, issue); assert.equal(r.headers.get('cache-control'), 'public, max-age=60');
  assert.equal((await get('/v1/soon?lat=x')).status, 400);
  globalThis.fetch = prev;
}
// a read of the store that fails is tried again, three times in all; the last error is thrown
{
  let n = 0; assert.equal(await again(async () => { if (++n < 3) throw new Error('x'); return 7; }, [1, 1]), 7); assert.equal(n, 3);
  n = 0; await assert.rejects(again(async () => { n++; throw new Error('store 503'); }, [1, 1]), /store 503/); assert.equal(n, 3);
  n = 0; assert.equal(await again(async () => { n++; return null; }, [1, 1]), null); assert.equal(n, 1);        // a place without the store is not a failure
}
// every answer is kept out of search results
for (const path of ['/', '/nothing']) assert.equal((await get(path)).headers.get('x-robots-tag'), 'noindex');
console.log('worker tests passed');
