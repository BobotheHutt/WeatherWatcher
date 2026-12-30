// WeatherWatcher API Worker.
//  1. Cron: starts the nowcast workflow every 5 minutes through GitHub's workflow_dispatch API; at 10 minutes past each hour
//     also the hourly temperature, dew point and wind correction (hourly.yml), and on Mondays at 03:10 UTC its weekly
//     retraining (train.yml); the day 1 to 3 forecast (days13.yml) at 20 minutes past 03, 09, 15 and 21 UTC. GitHub's own schedule
//     is not reliable on this account (see docs/DESIGN.md). Needs a Worker secret GH_TOKEN: a fine-grained token for
//     this repository only, Actions: read and write. It expires; renew it before then.
//  2. /v1/forecast?lat=&lon=: everything the page needs for a place in one streamed response (see forecast() below).
//     /v1/alerts: the active NWS alerts in the country, trimmed for the alert layer of the map (see mapAlerts() below).
//  3. /v1/manifest[?m=]: the manifest (docs/SYSTEM.md 10.5; pipeline/manifest.py): the version of every part of what the site shows, written
//     to R2 by each publishing job. The page reads it once and names its id (m) in every request, so one page view reads one version of
//     each part and never mixes two builds. The answer is the radar run's meta.json with the satellite and snow entries and the manifest's
//     id, time and issue times; /v1/meta.json is the same answer under its earlier name.

import { nearby, errorAt, weightsAt, km } from './now.js';
import { alarm } from './alarm.js';
import { restart } from './restart.js';
import { build as buildTimeline } from './timeline.js';

const GH_REPO = 'BobotheHutt/weatherwatcher';
const WORKFLOW = 'nowcast.yml';

const DATA = 'https://data.weatherwatcher.net';     // the R2 bucket ww-data

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type',
};

const FRAME = /^\/v1\/(regional|national)\/([of]-?\d{1,3})\.png$/;
const MID = /^\d{17}-[a-z0-9]+$/;           // a manifest id (pipeline/manifest.py)

function ghHeaders(env) {
  const h = { Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'weatherwatcher-api' };
  if (env && env.GH_TOKEN) h.Authorization = `Bearer ${env.GH_TOKEN}`;
  return h;
}

function reply(body, type, cache) {
  return new Response(body, { headers: { ...CORS, 'Content-Type': type, 'Cache-Control': cache } });
}

// Every answer carries X-Robots-Tag: noindex, so search engines leave the API out of their results (Google listed the bare
// address as a soft 404). Crawling stays allowed (no robots.txt block): Google reads the API when it renders the site's pages.
export async function handleFetch(request, env = {}, ctx = { waitUntil() {} }) {
  const r = await route(request, env, ctx);
  const out = new Response(r.body, r);
  out.headers.set('X-Robots-Tag', 'noindex');
  return out;
}
async function route(request, env, ctx) {
  if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return new Response('Method not allowed', { status: 405, headers: CORS });
  }
  const url = new URL(request.url);
  if (url.pathname === '/v1/manifest' || url.pathname === '/v1/meta.json') return manifestMeta(url, ctx);
  // the radar frames and motion by their earlier addresses, for pages loaded before the frames moved to R2: sent to the run the manifest names
  const m = url.pathname.match(FRAME);
  if (m || url.pathname === '/v1/motion.json') {
    const M = await manifest(url.searchParams.get('v'), ctx).catch(() => null), R = M && M.parts.radar;
    if (!R) return new Response('No data', { status: 503, headers: CORS });
    return new Response(null, { status: 302, headers: { ...CORS, Location: `${DATA}/${R.base}${m ? `now/${m[1]}/${m[2]}.png` : 'motion.json'}`, 'Cache-Control': 'public, max-age=10' } });
  }
  if (url.pathname === '/v1/forecast') return forecast(url, ctx);
  if (url.pathname === '/v1/soon') return soon(url, ctx);
  if (url.pathname === '/v1/alerts') return mapAlerts(ctx);

  if (url.pathname === '/') return new Response('WeatherWatcher API', { headers: { ...CORS, 'Content-Type': 'text/plain' } });
  return new Response('Not found', { status: 404, headers: CORS });
}

// ---- the manifest (docs/SYSTEM.md 10.5) ------------------------------------------------------------------------------------------
// The version a page names (m), read once per data center and kept a day (a version never changes); the newest when m is left out or its
// version is gone (versions are kept three hours, as the radar files). The newest is asked again after 10 seconds.
export async function manifest(id, ctx) {
  if (id && MID.test(id)) {
    const M = await cached(`mf/${id}`, async () => { const r = await fetch(`${DATA}/manifest/v/${id}.json`); return r.ok ? [await r.json(), 86400] : null; }, ctx);
    if (M) return M;
  }
  return cached('mf/latest', async () => {
    const r = await fetch(`${DATA}/manifest/latest.json`, { cf: { cacheTtl: 0 } });
    if (!r.ok) throw new Error('manifest ' + r.status);
    return [await r.json(), 10];
  }, ctx);
}
// the issue time of each part a manifest names
export const issues = (M) => Object.fromEntries(Object.entries(M.parts).map(([k, e]) => [k, e.issue]));
// /v1/manifest: the radar run's meta.json as the page reads it, with the satellite entry while its newest frame is within 75 minutes of the
// radar's issue (the loop's span), the snow entry when it has products, and the manifest's id (rev), time and issue times
const REGIONS = ['hawaii', 'alaska', 'puertorico'], TRIAL = [];      // TRIAL: only /radar-test/ draws and reads these, until the owner has judged them
async function manifestMeta(url, ctx) {
  const asked = url.searchParams.get('m');
  let M;
  try { M = await manifest(asked, ctx); } catch (e) { return new Response('No data yet', { status: 502, headers: CORS }); }
  const R = M.parts.radar;
  if (!R) return new Response('No data yet', { status: 503, headers: CORS });
  const meta = await cached(`mf/meta/${R.meta}`, async () => {
    const r = await fetch(`${DATA}/${R.meta}`); if (!r.ok) throw new Error('meta ' + r.status); return [await r.json(), 86400];
  }, ctx).catch(() => null);
  if (!meta) return new Response('No data yet', { status: 502, headers: CORS });
  const out = { ...meta, base: R.base, rev: M.id, manifest: { id: M.id, time: M.time, issues: issues(M) } };
  delete out.sat; delete out.snowmap; delete out.uses;
  const S = M.parts.sat, N = M.parts.snow;
  if (S && S.frames && S.frames.length && Date.parse(R.issue) - Date.parse(S.frames[S.frames.length - 1].time) <= 75 * 60e3) out.sat = S;
  // the clouds of Alaska and Hawaii (pipeline/satarea.py), each while its newest image is no older than the lower 48's may be
  const SA = M.parts.satarea, near = SA && SA.areas ? Object.entries(SA.areas).filter(([, e]) => e.frames && e.frames.length && Date.parse(R.issue) - Date.parse(e.frames[e.frames.length - 1].time) <= 75 * 60e3) : []; if (out.sat && near.length) out.sat = { ...S, areas: Object.fromEntries(near) };
  if (N && N.products && Object.keys(N.products).length) out.snowmap = N;
  // and the snow maps of Alaska, Hawaii and Puerto Rico (pipeline/snowarea.py)
  if (out.snowmap && M.parts.snowarea && M.parts.snowarea.areas) out.snowmap = { ...N, areas: M.parts.snowarea.areas };
  // the store's cloud cover per hour on its own grid, for the map; from the store the timeline reads (the
  // manifest's, while under 6 hours old, as timelinePart)
  const ST = M.parts.store;
  if (ST && Date.now() - Date.parse(ST.issue) < 6 * H1) {
    const root = await cached(`st/${ST.path}/meta`, async () => [await (await fetch(`${DATA}/${ST.path}/meta.json`)).json(), 86400], ctx).catch(() => null);
    if (root && root.map) out.storemap = { issue: ST.issue, ...root.map };
  }
  if (M.parts.field) { const { issue, base, index, rev } = M.parts.field; out.field = { issue, base, index, rev }; }      // the new radar's picture (pipeline/radarfield.py)
  // the areas beside the lower 48 (pipeline/region.py), each a piece of the same map, while it is no more than half an hour behind the radar
  const beside = REGIONS.filter((k) => M.parts[k] && Date.parse(R.issue) - Date.parse(M.parts[k].issue) <= 30 * 60e3);
  if (beside.length) out.regions = Object.fromEntries(beside.map((k) => { const { issue, base, index, coords, lite } = M.parts[k]; return [k, { issue, base, index, coords, lite }]; }));
  const trial = TRIAL.filter((k) => M.parts[k] && Date.parse(R.issue) - Date.parse(M.parts[k].issue) <= 30 * 60e3); if (trial.length) out.trial = Object.fromEntries(trial.map((k) => { const { issue, base, index, coords, lite } = M.parts[k]; return [k, { issue, base, index, coords, lite }]; }));
  const pinned = asked && asked === M.id;
  return reply(JSON.stringify(out), 'application/json', pinned ? 'public, max-age=86400, immutable' : 'public, max-age=10');
}

// ---- /v1/forecast ---------------------------------------------------------------------------------------------------
// One request instead of about ten from the browser, five of them one after another. The answer is newline-delimited JSON,
// one line per part, written as each part is ready so the page draws each at once: {"k":"fc"} the NWS forecast (grid,
// hourly wording, day and night periods, nearby stations, time zone), {"k":"alerts"}, {"k":"obs"} the station report the
// page shows as now (same rule as the page: within 30 km, within 300 m of the grid cell's elevation, under 90 minutes old,
// with the pressure change over about 3 hours), {"k":"ours"} our corrected next 12 hours, {"k":"days"} our days 1 to 3. A part that failed has "err"
// instead of "v"; the page then fetches that part itself. Each part is kept in the Cloudflare cache of the data center
// that answered (the forecast grid 5 minutes, alerts 1 minute, station reports 2, our correction until the next hour), so
// visitors in one area share them and the NWS is asked once.
const NWS = 'https://api.weather.gov';
const NWS_H = { 'User-Agent': 'weatherwatcher.net', Accept: 'application/geo+json' };
const H1 = 3600e3, KMH_MPH = 1 / 1.609344, KT_MPH = 1.150779;
const GRID = ['temperature', 'apparentTemperature', 'dewpoint', 'relativeHumidity', 'skyCover', 'windDirection', 'windSpeed', 'windGust',
  'probabilityOfPrecipitation', 'probabilityOfThunder', 'weather', 'maxTemperature', 'minTemperature', 'quantitativePrecipitation',
  'snowfallAmount', 'hazards'];
const ALERT = ['id', 'event', 'headline', 'description', 'instruction', 'senderName', 'severity', 'status', 'sent', 'onset', 'effective', 'ends', 'expires', 'areaDesc'];

// a JSON value kept in this data center's cache under a made-up address; make() returns [value, seconds to keep] or null
async function cached(key, make, ctx) {
  const c = typeof caches !== 'undefined' ? caches.default : null, req = new Request('https://cache.weatherwatcher.net/' + key);
  if (c) { const hit = await c.match(req); if (hit) return hit.json(); }
  const r = await make();
  if (!r) return null;
  const [v, ttl] = r;
  if (c && ttl > 0) ctx.waitUntil(c.put(req, new Response(JSON.stringify(v), { headers: { 'Content-Type': 'application/json', 'Cache-Control': `max-age=${ttl}` } })));
  return v;
}
// each try is given 4 seconds: the NWS sometimes leaves a request hanging for many seconds, and a second try usually answers at once.
// A try that timed out is repeated at once; one that failed with a server error after a short pause.
const NWS_WAIT = 4000;
async function nws(u, tries = 3) {
  for (let k = 0; ; k++) {
    let r;
    try { r = await fetch(u, { headers: NWS_H, signal: AbortSignal.timeout(NWS_WAIT) }); if (r.ok) return await r.json(); }
    catch (e) { r = { ok: false, status: 0, e }; }
    if ((r.status && r.status < 500) || k >= tries - 1) throw new Error(`${u.replace(NWS, '')} ${r.status || 'timeout'}`);
    if (r.status) await new Promise((ok) => setTimeout(ok, 400 * (k + 1)));
  }
}
const kmBetween = (a, b, c, d) => { const r = Math.PI / 180, x = Math.sin((c - a) * r / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin((d - b) * r / 2) ** 2; return 12742 * Math.asin(Math.sqrt(x)); };

async function fcPart(lat, lon, ctx) {
  const pt = await cached(`pt/${lat},${lon}`, async () => {
    const x = (await nws(`${NWS}/points/${lat},${lon}`)).properties, rel = x.relativeLocation && x.relativeLocation.properties;
    return [{ grid: x.forecastGridData, hourly: x.forecastHourly, forecast: x.forecast, stations: x.observationStations, tz: x.timeZone,
      rel: rel ? { city: rel.city, state: rel.state } : null }, 7 * 86400];
  }, ctx);
  const f = await cached(`fc/${pt.grid.split('/gridpoints/')[1]}`, async () => {
    const [g, h, d, st] = await Promise.all([nws(pt.grid), nws(pt.hourly).catch(() => null), nws(pt.forecast).catch(() => null), nws(pt.stations + '?limit=4').catch(() => null)]);
    const G = g.properties, grid = { updateTime: G.updateTime, elevation: G.elevation && G.elevation.value };
    for (const k of GRID) grid[k] = G[k] ? { values: G[k].values } : null;
    const v = { grid, hourly: h ? h.properties.periods.map((x) => [x.startTime, x.shortForecast]) : null,
      periods: d ? d.properties.periods.map((x) => ({ startTime: x.startTime, endTime: x.endTime, name: x.name, isDaytime: x.isDaytime, temperature: x.temperature,
        shortForecast: x.shortForecast, detailedForecast: x.detailedForecast })) : null,
      stations: st ? st.features.slice(0, 4).map((s) => ({ id: s.properties.stationIdentifier, name: s.properties.name, lat: s.geometry.coordinates[1],
        lon: s.geometry.coordinates[0], elev: s.properties.elevation && s.properties.elevation.value })) : null };
    return [v, h && d && st ? 300 : 30];          // a forecast with a missing piece is kept only briefly
  }, ctx);
  return { ...f, tz: pt.tz, rel: pt.rel };
}
async function alertsPart(lat, lon, ctx) {
  return cached(`al/${lat},${lon}`, async () => {
    const al = await nws(`${NWS}/alerts/active?point=${lat},${lon}`);
    return [al.features.map((x) => Object.fromEntries(ALERT.map((k) => [k, x.properties[k] ?? null]))).filter((a) => a.status !== 'Test'), 60];
  }, ctx);
}

// ---- /v1/alerts -----------------------------------------------------------------------------------------------------
// The active alerts in the country for the map: about 2 MB from the NWS, about 10 KB here once compressed. Each alert has
// its id, event, headline, area, severity, start and end, and where it applies: its own polygon (g) for storm-based
// warnings, otherwise the codes of the forecast zones (z), fire weather zones (f) and counties (c) it names, which the page
// matches to its zone tiles (pipeline/alertzones.py). Marine alerts are left out, as are marine zones in an alert that also
// covers land. Kept 1 minute in the data center's cache, like the alerts of a place.
const MARINE_UGC = /^(AM|AN|GM|LC|LE|LH|LM|LO|LS|PH|PK|PM|PS|PZ|SL)Z/;
const KIND = { forecast: 'z', fire: 'f', county: 'c' };
const r4 = (c) => (typeof c[0] === 'number' ? c.map((x) => Math.round(x * 1e4) / 1e4) : c.map(r4));
export function trimAlerts(fc) {
  const out = [];
  for (const x of fc.features || []) {
    const p = x.properties || {};
    if (p.status !== 'Actual') continue;
    const ugc = (p.geocode && p.geocode.UGC) || [];
    if (ugc.length && ugc.every((u) => MARINE_UGC.test(u))) continue;
    const a = { id: p.id, e: p.event, h: p.headline || null, area: p.areaDesc || null, s: p.severity || null,
      on: p.onset || p.effective || null, end: p.ends || p.expires || null, sent: p.sent || null };
    if (x.geometry) a.g = { type: x.geometry.type, coordinates: r4(x.geometry.coordinates) };
    else {
      const k = { z: [], f: [], c: [] };
      for (const u of p.affectedZones || []) {
        const m = String(u).match(/\/zones\/(forecast|fire|county)\/([A-Z]{2}[ZC]\d{3})$/);
        if (m && !MARINE_UGC.test(m[2])) k[KIND[m[1]]].push(m[2]);
      }
      if (!k.z.length && !k.f.length && !k.c.length) {          // no zone links: the UGC codes, counties by their C
        for (const u of ugc) if (!MARINE_UGC.test(u)) k[u[2] === 'C' ? 'c' : 'z'].push(u);
      }
      if (!k.z.length && !k.f.length && !k.c.length) continue;
      for (const t of ['z', 'f', 'c']) if (k[t].length) a[t] = k[t];
    }
    out.push(a);
  }
  return out;
}
async function mapAlerts(ctx) {
  try {
    const v = await cached('al/all', async () => [{ t: new Date().toISOString(), a: trimAlerts(await nws(`${NWS}/alerts/active?status=actual`)) }, 60], ctx);
    return reply(JSON.stringify(v), 'application/json', 'public, max-age=60');
  } catch (e) {
    return new Response(JSON.stringify({ err: String(e.message || e) }), { status: 502, headers: { ...CORS, 'Content-Type': 'application/json', 'Cache-Control': 'no-store' } });
  }
}
// The station report as the page shows it (deg F, mph), or null with the reason. Two sources for each station, the newer report used: the NWS
// observations, and the METAR from aviationweather.gov, which has the hourly report minutes after it is sent while the NWS feed can lag by over
// an hour (Tri-Cities Airport, 2026-12-09: the 7:53 AM report on aviationweather.gov, the NWS feed still at 6:50 AM at 8:21 AM).
async function obsPart(st, lat, lon, elev, ctx, more = []) {
  // the stations the NWS lists for the grid cell and every other one near (more, from the national file), nearest first: the NWS list leaves
  // some out (Richland, WA: without Richland's own airport, 3 km away, 2026-12-22)
  const seen = new Set(); st = [...(st || []), ...more].map((s) => ({ ...s, km: kmBetween(lat, lon, s.lat, s.lon) })).sort((a, b) => a.km - b.km || (b.name ? 1 : 0) - (a.name ? 1 : 0))
    .filter((s) => !seen.has(s.id) && seen.add(s.id)).slice(0, 8);
  if (!st.length) return { obs: null, why: 'none' };
  let why = 'none', old = false;
  for (const s of st) {
    if (kmBetween(lat, lon, s.lat, s.lon) > 30) { why = 'elev'; continue; }
    if (elev != null && s.elev != null && Math.abs(s.elev - elev) > 300) { why = 'elev'; continue; }
    const [p, mt] = await Promise.all([
      cached(`ob/${s.id}`, async () => [(await nws(`${NWS}/stations/${s.id}/observations/latest`, 1)).properties, 120], ctx).catch(() => null),
      /^[A-Z][A-Z0-9]{3}$/.test(s.id) ? metars(s.id, ctx).catch(() => null) : null]);
    const fresh = (t) => Date.now() - t <= 90 * 60e3;
    const pt = p && p.temperature && p.temperature.value != null ? Date.parse(p.timestamp) : 0;
    const m = (mt || []).find((x) => x.temp != null), mtT = m ? m.t : 0;
    if (!fresh(Math.max(pt, mtT))) { if (pt || mtT) old = true; continue; }
    const name = s.name || await cached(`sn/${s.id}`, async () => [(await nws(`${NWS}/stations/${s.id}`, 1)).properties.name, 30 * 86400], ctx).catch(() => s.id);
    if (mtT > pt) return { obs: fromMetar(m, mt, name), why: 'metar' };
    const v = (k) => p[k] && p[k].value;
    return { obs: { t: pt, station: name, text: p.textDescription, temp: v('temperature') * 1.8 + 32,
      dpt: v('dewpoint') == null ? null : v('dewpoint') * 1.8 + 32, rh: v('relativeHumidity'), wdir: v('windDirection'),
      wind: v('windSpeed') == null ? null : v('windSpeed') * KMH_MPH, gust: v('windGust') == null ? null : v('windGust') * KMH_MPH,
      pres: v('seaLevelPressure') ?? v('barometricPressure'), vis: v('visibility'),
      feels: v('windChill') != null ? v('windChill') * 1.8 + 32 : v('heatIndex') != null ? v('heatIndex') * 1.8 + 32 : null, dp3: await pres3h(s.id, p, ctx) } };
  }
  return { obs: null, why: old ? 'old' : why };
}
// the last 4 hours of METARs of one station, newest first
async function metars(id, ctx) {
  return cached(`mt/${id}`, async () => {
    const r = await fetch(`https://aviationweather.gov/api/data/metar?ids=${id}&hours=4&format=json`, { headers: { 'User-Agent': 'weatherwatcher.net' } });
    if (r.status === 204) return [[], 120];
    if (!r.ok) throw new Error('metar ' + r.status);
    const a = await r.json();
    return [a.map((m) => ({ t: m.obsTime * 1000, temp: m.temp, dewp: m.dewp, wdir: m.wdir, wspd: m.wspd, wgst: m.wgst, visib: m.visib, slp: m.slp,
      altim: m.altim, wx: m.wxString || null, clouds: (m.clouds || []).map((c) => c.cover) })).sort((x, y) => y.t - x.t), 120];
  }, ctx);
}
const WX_PH = { RA: 'Rain', DZ: 'Drizzle', SN: 'Snow', SG: 'Snow Grains', PL: 'Ice Pellets', GR: 'Hail', GS: 'Small Hail', IC: 'Ice Crystals', UP: 'Precipitation',
  FG: 'Fog', BR: 'Mist', HZ: 'Haze', FU: 'Smoke', DU: 'Dust', SA: 'Sand', VA: 'Volcanic Ash', SQ: 'Squalls', FC: 'Funnel Cloud', DS: 'Dust Storm', SS: 'Sandstorm', PO: 'Dust Whirls' };
const WX_PRE = { FZ: 'Freezing ', BL: 'Blowing ', DR: 'Drifting ', MI: 'Shallow ', BC: 'Patches of ', PR: 'Partial ' };
// METAR present weather and cloud cover in the words of the NWS observations ("-RA BR" as "Light Rain and Mist")
export function metarText(wx, clouds) {
  const one = (g) => {
    if (/^VC/.test(g)) return null;                              // in the vicinity, not at the station
    const i = g[0] === '-' ? 'Light ' : g[0] === '+' ? 'Heavy ' : '', codes = g.replace(/^[-+]/, '').match(/[A-Z]{2}/g) || [];
    const ph = codes.filter((c) => WX_PH[c]).map((c) => WX_PH[c]).join(' and '), pre = codes.filter((c) => WX_PRE[c]).map((c) => WX_PRE[c]).join('');
    if (codes.includes('TS')) return `Thunderstorm${ph ? `, ${(i + ph).toLowerCase()}` : ''}`;
    return ph ? `${i}${pre}${ph}${codes.includes('SH') ? ' Showers' : ''}` : null;
  };
  const w = String(wx || '').split(/\s+/).filter(Boolean).map(one).filter(Boolean).slice(0, 2);
  if (w.length) return w.join(' and ');
  const rank = { CLR: 0, SKC: 0, CAVOK: 0, NSC: 0, FEW: 1, SCT: 2, BKN: 3, OVC: 4, OVX: 4, VV: 4 }, c = Math.max(-1, ...(clouds || []).map((x) => rank[x] ?? -1));
  return c < 0 ? null : ['Clear', 'A Few Clouds', 'Partly Cloudy', 'Mostly Cloudy', 'Overcast'][c];
}
export function fromMetar(m, all, station) {
  const F = (c) => c == null ? null : c * 1.8 + 32, es = (x) => Math.exp(17.625 * x / (243.04 + x));
  const temp = F(m.temp), dpt = F(m.dewp), rh = m.dewp == null ? null : Math.max(1, Math.min(100, 100 * es(m.dewp) / es(m.temp)));
  const wind = m.wspd == null ? null : m.wspd * KT_MPH, gust = m.wgst == null ? null : m.wgst * KT_MPH;
  const vis = m.visib == null ? null : /\+/.test(String(m.visib)) ? 16093.44 : parseFloat(m.visib) * 1609.344;
  let feels = null;
  if (temp <= 50 && wind > 3) feels = 35.74 + 0.6215 * temp - 35.75 * Math.pow(wind, 0.16) + 0.4275 * temp * Math.pow(wind, 0.16);
  else if (temp >= 80 && rh != null) { const t = temp, R = rh; feels = -42.379 + 2.04901523 * t + 10.14333127 * R - 0.22475541 * t * R - 0.00683783 * t * t - 0.05481717 * R * R + 0.00122874 * t * t * R + 0.00085282 * t * R * R - 0.00000199 * t * t * R * R; }
  // the change over 3 hours: of the sea level pressure, or, at stations that do not report it (most small airports), of the altimeter setting
  const pk = m.slp != null ? 'slp' : 'altim', before = all.filter((x) => x[pk] != null && Math.abs(m.t - x.t - 3 * H1) <= 40 * 60e3).sort((a, b) => Math.abs(m.t - a.t - 3 * H1) - Math.abs(m.t - b.t - 3 * H1))[0];
  return { t: m.t, station, text: metarText(m.wx, m.clouds), temp, dpt, rh, wdir: typeof m.wdir === 'number' ? m.wdir : null, wind, gust,
    pres: m.slp != null ? m.slp * 100 : m.altim != null ? m.altim * 100 : null, vis, feels, dp3: m[pk] != null && before ? (m[pk] - before[pk]) * 100 : null };
}
async function pres3h(id, p, ctx) {
  const pr = (q) => q.seaLevelPressure && q.seaLevelPressure.value != null ? q.seaLevelPressure.value : q.barometricPressure && q.barometricPressure.value;
  const now = pr(p), t = Date.parse(p.timestamp); if (now == null) return null;
  try {
    const f = await cached(`ph/${id}/${p.timestamp}`, async () => [((await nws(`${NWS}/stations/${id}/observations?start=${new Date(t - 4 * H1).toISOString()}&limit=20`, 1)).features || [])
      .map((x) => ({ timestamp: x.properties.timestamp, seaLevelPressure: x.properties.seaLevelPressure, barometricPressure: x.properties.barometricPressure })), 3600], ctx);
    const old = f.filter((q) => pr(q) != null && Math.abs(t - Date.parse(q.timestamp) - 3 * H1) <= 40 * 60000)
      .sort((a, b) => Math.abs(t - Date.parse(a.timestamp) - 3 * H1) - Math.abs(t - Date.parse(b.timestamp) - 3 * H1))[0];
    return old ? now - pr(old) : null;
  } catch (e) { return null; }
}
// Lambert conformal conic (spherical), the NBM grid: latitude and longitude to fractional row and column (as lccIJ in the page)
export function lccIJ(g, lat, lon) {
  const r = Math.PI / 180, p1 = g.latin1 * r, p2 = g.latin2 * r, p0 = g.lad * r, l0 = g.lov * r;
  const n = Math.abs(p1 - p2) < 1e-9 ? Math.sin(p1) : Math.log(Math.cos(p1) / Math.cos(p2)) / Math.log(Math.tan(Math.PI / 4 + p2 / 2) / Math.tan(Math.PI / 4 + p1 / 2));
  const Fc = Math.cos(p1) * Math.pow(Math.tan(Math.PI / 4 + p1 / 2), n) / n, rho = (p) => g.radius_m * Fc / Math.pow(Math.tan(Math.PI / 4 + p / 2), n);
  const xy = (la, lo) => { const d = (((lo * r - l0 + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI) - Math.PI; return [rho(la * r) * Math.sin(n * d), rho(p0) - rho(la * r) * Math.cos(n * d)]; };
  const [x1, y1] = xy(g.lat1, g.lon1), [x, y] = xy(lat, lon);
  return [(y - y1) / g.dy_m, (x - x1) / g.dx_m];
}
// our corrected next 12 hours at the place: one tile of the hourly file by byte range (as ours() in the page); null when there is none
export async function oursPart(lat, lon, latest, ctx) {
  if (!latest) return null;
  if (Date.now() - Date.parse(latest.issue) > 3 * H1) return null;
  return cached(`co/${latest.path}/${lat},${lon}`, async () => {
    const m = await cached(`co/${latest.path}/meta`, async () => [await (await fetch(`${DATA}/${latest.path}/meta.json`)).json(), 86400], ctx);
    let [j, i] = lccIJ(m.grid, lat, lon); j = Math.round(j); i = Math.round(i);
    if (j < 0 || i < 0 || j >= m.grid.ny || i >= m.grid.nx) return [[], 86400];
    const T = m.tile, k = Math.floor(j / T) * m.tiles_x + Math.floor(i / T);
    const r = await fetch(`${DATA}/${latest.path}/grid.bin`, { headers: { Range: `bytes=${m.offsets[k]}-${m.offsets[k + 1] - 1}` } });
    if (r.status !== 206 && r.status !== 200) throw new Error('tile ' + r.status);
    const a = new Int16Array(await new Response(r.body.pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
    const at = (v, L) => { const x = a[((v * 12 + L) * T + (j % T)) * T + (i % T)]; return x === m.missing ? null : x / 10; };
    const t0 = Date.parse(m.issue);
    return [m.leads_h.map((h, L) => ({ t: t0 + h * H1, temp: at(0, L), dpt: at(1, L), wind: at(2, L) == null ? null : at(2, L) * KT_MPH })), 2 * 3600];
  }, ctx);
}
// the stations' errors now (pipeline/now.py), the file the manifest names; null when there is none
async function nowFile(latest, ctx) {
  if (!latest) return null;
  return cached(`nw/${latest.path}`, async () => { const r = await fetch(`${DATA}/${latest.path}`); if (!r.ok) throw new Error('now ' + r.status); return [await r.json(), 3 * 3600]; }, ctx);
}
// the temperature, dew point (deg F) and wind (mph) at the place at this moment, estimated from the model there and the stations near it (worker/now.js), with
// the model alone now and at the next full hour (the timeline joins the next hours by them); null outside the grid or without data
export async function nowPart(lat, lon, elev, P, now, ctx) {
  if (!P || elev == null) return null;
  const v = await cached(`nb/${P.base}/${lat},${lon}`, async () => {
    const m = await cached(`co/${P.base}/meta`, async () => [await (await fetch(`${DATA}/${P.base}/meta.json`)).json(), 86400], ctx);
    let [j, i] = lccIJ(m.grid, lat, lon); j = Math.round(j); i = Math.round(i);
    if (!m.base_offsets || j < 0 || i < 0 || j >= m.grid.ny || i >= m.grid.nx) return [null, 86400];
    const T = m.tile, n = m.base_hours, k = Math.floor(j / T) * m.tiles_x + Math.floor(i / T);
    const r = await fetch(`${DATA}/${P.base}/base.bin`, { headers: { Range: `bytes=${m.base_offsets[k]}-${m.base_offsets[k + 1] - 1}` } });
    if (r.status !== 206 && r.status !== 200) throw new Error('tile ' + r.status);
    const a = new Int16Array(await new Response(r.body.pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
    const at = (q) => Array.from({ length: n }, (_, L) => { const x = a[((q * n + L) * T + (j % T)) * T + (i % T)]; return x === m.missing ? null : x / 10; });
    return [{ t0: Date.parse(m.issue), temp: at(0), dpt: at(1), wind: at(2) }, 6 * 3600];
  }, ctx);
  if (!v) return null;
  const model = (k, t) => { const x = (t - v.t0) / H1, j = Math.floor(x), a = v[k][j], b = v[k][j + 1]; return x < 0 || a == null || (x > j && b == null) ? null : x === j ? a : a + (b - a) * (x - j); };
  const near = nearby(P, lat, lon, now), next = (Math.floor(now / H1) + 1) * H1, out = { t: now, n: 0, model: {}, next: {} };
  if (!near.length || near[0].d > 150) return null;
  for (const k of ['temp', 'dpt', 'wind']) {
    const m = model(k, now), e = errorAt(P, near, elev, now, k); if (m == null || e == null) return null;
    out[k] = m + e; out.model[k] = m; out.next[k] = model(k, next);
  }
  out.dpt = Math.min(out.dpt, out.temp); out.wind = Math.max(0, out.wind) * KT_MPH;
  out.n = near.filter((x) => x.d <= 100).length;
  return out;
}
// an area beside the lower 48 (Alaska, Hawaii) corrected by its own stations (pipeline/region.py station_errors; RESEARCH 65 and 68): the model's errors at them, spread to the place as nowPart's. The timeline adds them to its own hours, now and to 12 hours. null: no such area, or its file is over 45 minutes old
export async function areaFile(lat, lon, P, now, ctx, trial = false) {
  const E = (trial ? [...REGIONS, ...TRIAL] : REGIONS).map((k) => P[k]).find((e) => e && e.now && lon > e.coords[0] && lat < e.coords[1] && lon < e.coords[2] && lat > e.coords[3]); if (!E || now - Date.parse(E.issue) > 45 * 60e3) return null;
  return cached(`rn/${E.now.path}`, async () => { const r = await fetch(`${DATA}/${E.now.path}`); if (!r.ok) throw new Error('area now ' + r.status); return [await r.json(), 3 * 3600]; }, ctx);
}
// days 1 to 3 there (pipeline/outer.py; RESEARCH 69): what MOS says beyond the NBM at the stations that have it, spread to the place, times its share: {t0, step, temp, dpt, wind (mph)} every 3 hours; null: none, or the file is over 14 hours old (two issues missed)
export async function outerPart(lat, lon, elev, P, now, ctx, trial = false) {
  const area = (trial ? [...REGIONS, ...TRIAL] : REGIONS).find((k) => { const e = P[k]; return e && e.coords && lon > e.coords[0] && lat < e.coords[1] && lon < e.coords[2] && lat > e.coords[3]; }), E = P.outer; if (!area || !E || now - Date.parse(E.issue) > 14 * H1) return null;
  const F = await cached(`ou/${E.path}`, async () => { const r = await fetch(`${DATA}/${E.path}`); if (!r.ok) throw new Error('outer ' + r.status); return [await r.json(), 12 * 3600]; }, ctx), N = F.areas[area]; if (!N) return null;
  const near = N.lat.map((_, i) => ({ i, d: km(lat, lon, N.lat[i], N.lon[i]) })).sort((a, b) => a.d - b.d); if (!near.length || near[0].d > 400) return null;
  const el = elev ?? N.elev[near[0].i], out = { t0: Date.parse(F.first), step: F.step * H1 };
  for (const k of ['temp', 'dpt', 'wind']) { const u = N.share[k] * (k === 'wind' ? KT_MPH : 1) / 10, W = new Map(); out[k] = N[k].map((row) => { const key = row.map((x) => x == null ? 0 : 1).join(''); if (!W.has(key)) W.set(key, weightsAt(N, near, el, k, (i) => row[i] != null)); return W.get(key).reduce((q, [i, w]) => q + w * row[i], 0) * u; }); }
  return out;
}
export function areaNow(N, lat, lon, elev, now) {
  const near = N ? nearby(N, lat, lon, now) : []; if (!near.length || !N.share || near[0].d > 400) return null;
  const el = elev ?? N.elev[near[0].i], e = (k) => errorAt(N, near, el, now, k) ?? 0; return { t: now, n: near.filter((s) => s.d <= 100).length, err: { temp: e('temp'), dpt: e('dpt'), wind: e('wind') * KT_MPH }, at: N.at, share: N.share };
}
// days 1 to 3 at the place (pipeline/days13.py): one tile of corr/days/ by byte range, as oursPart. Temperature and dew point are half the
// NBM plus the MOS correction (th, dh; the page adds half the official forecast), wind the adjusted NBM wind in mph; null when there is none
export async function daysPart(lat, lon, latest, ctx) {
  if (!latest) return null;
  if (Date.now() - Date.parse(latest.issue) > 9 * H1) return null;
  return cached(`cd/${latest.path}/${lat},${lon}`, async () => {
    const m = await cached(`cd/${latest.path}/meta`, async () => [await (await fetch(`${DATA}/${latest.path}/meta.json`)).json(), 86400], ctx);
    let [j, i] = lccIJ(m.grid, lat, lon); j = Math.round(j); i = Math.round(i);
    if (j < 0 || i < 0 || j >= m.grid.ny || i >= m.grid.nx) return [[], 86400];
    const T = m.tile, k = Math.floor(j / T) * m.tiles_x + Math.floor(i / T), nl = m.leads_h.length;
    const r = await fetch(`${DATA}/${latest.path}/grid.bin`, { headers: { Range: `bytes=${m.offsets[k]}-${m.offsets[k + 1] - 1}` } });
    if (r.status !== 206 && r.status !== 200) throw new Error('tile ' + r.status);
    const a = new Int16Array(await new Response(r.body.pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
    const at = (v, L) => { const x = a[((v * nl + L) * T + (j % T)) * T + (i % T)]; return x === m.missing ? null : x / 10; };
    const t0 = Date.parse(m.issue);
    const h = m.leads_h.map((h, L) => ({ t: t0 + h * H1, th: at(0, L), dh: at(1, L), wind: at(2, L) == null ? null : at(2, L) * KT_MPH }));
    // highs and lows: planes after the 3 x leads planes; v is half the NBM's value plus the correction (the page adds half the official)
    const hl = (m.hilo || []).map((p, q) => { const x = a[((3 * nl + q) * T + (j % T)) * T + (i % T)];
      return { kind: p.kind, s: Date.parse(p.start), e: Date.parse(p.end), v: x === m.missing ? null : x / 10 }; });
    return [{ h, hl }, 6 * 3600];
  }, ctx);
}
// our precipitation type for the next hours at the place (pipeline/ptype.py): one tile of type/ by byte range, as oursPart. [{t, snow, ice}]
// (probabilities moved so that the decision threshold is at 0.5; null where there is no HRRR forecast); null when there is none
export async function typePart(lat, lon, latest, ctx) {
  if (!latest) return null;
  if (Date.now() - Date.parse(latest.issue) > 3 * H1) return null;
  return cached(`ty/${latest.path}/${lat},${lon}`, async () => {
    const m = await cached(`ty/${latest.path}/meta`, async () => [await (await fetch(`${DATA}/${latest.path}/meta.json`)).json(), 86400], ctx);
    const g = m.grid, j = Math.round((g.lat0 - lat) / g.step), i = Math.round((lon - g.lon0) / g.step);
    if (j < 0 || i < 0 || j >= g.ny || i >= g.nx) return [[], 86400];
    const T = m.tile, k = Math.floor(j / T) * m.tiles_x + Math.floor(i / T), nh = m.valid.length;
    const r = await fetch(`${DATA}/${latest.path}/grid.bin`, { headers: { Range: `bytes=${m.offsets[k]}-${m.offsets[k + 1] - 1}` } });
    if (r.status !== 206 && r.status !== 200) throw new Error('tile ' + r.status);
    const a = new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
    const at = (v, L) => { const x = a[((v * nh + L) * T + (j % T)) * T + (i % T)]; return x === 255 ? null : x / 250; };
    return [m.valid.map((s, L) => ({ t: Date.parse(s.replace('Z', ':00Z')), snow: at(0, L), ice: at(1, L) })), 2 * 3600];
  }, ctx);
}
// a place's fractional row and column on a store area's grid: Lambert conformal (the contiguous US), polar stereographic (Alaska) or Mercator
// (Hawaii, Puerto Rico), spherical as the NBM's grids (checked against pyproj)
export function gridIJ(g, lat, lon) {
  if (g.proj === 'lcc') return lccIJ(g, lat, lon);
  const r = Math.PI / 180, d = ((((lon - g.lon_0 + 180) % 360) + 360) % 360) - 180;
  let x, y;
  if (g.proj === 'stere') { const rho = g.radius_m * (1 + Math.sin(g.lat_ts * r)) * Math.tan(Math.PI / 4 - lat * r / 2); x = rho * Math.sin(d * r); y = -rho * Math.cos(d * r); }
  else { const k = g.radius_m * Math.cos(g.lat_ts * r); x = k * d * r; y = k * Math.log(Math.tan(Math.PI / 4 + lat * r / 2)); }
  return [(y - g.y1) / g.dy_m, (x - g.x1) / g.dx_m];
}
// the store at the place (pipeline/store.py; docs/REDESIGN.md step 3): the version's areas (the contiguous US, Alaska, Hawaii, Puerto Rico) in
// order; in the first whose grid holds the place with a value, one tile of <area>/grid.bin by byte range (its header holds the tile offsets).
// -> {version, nws, first, end, hours: [{t, temp, ...}], hilo, windows}; null where no area has the place
// a read of the store that fails is tried again (3 tries, each request given 2.5 seconds; they take under 1): one failed read used to send the place to the parts before
// the store, whose numbers differ (2026-12-22, about 1 request in 100). The last error is thrown
export async function again(f, waits = [150, 500]) {
  for (let k = 0; ; k++) {
    try { return await f(); } catch (e) { if (k >= waits.length) throw e; console.log('read again', String(e)); await new Promise((ok) => setTimeout(ok, waits[k])); }
  }
}
const READ = () => ({ signal: AbortSignal.timeout(2500) });
const readJson = async (u) => { const r = await fetch(u, READ()); if (!r.ok) throw new Error(`${u.replace(DATA, '')} ${r.status}`); return r.json(); };
export async function storePart(lat, lon, latest, ctx) {
  if (!latest) return null;
  const root = await cached(`st/${latest.path}/meta`, async () => [await readJson(`${DATA}/${latest.path}/meta.json`), 86400], ctx);
  const areas = root.domains || [{ name: 'conus', path: latest.path, grid: root.grid }];       // a version written before the areas: one
  for (const A of areas) {
    let [j, i] = gridIJ(A.grid, lat, lon); j = Math.round(j); i = Math.round(i);
    if (j < 0 || i < 0 || j >= A.grid.ny || i >= A.grid.nx) continue;
    const v = await storeCell(A.path, j, i, ctx);
    if (v) return v;
  }
  return null;
}
async function storeCell(path, j, i, ctx) {
  const m = await cached(`st/${path}/meta`, async () => [await readJson(`${DATA}/${path}/meta.json`), 86400], ctx);
  const T = m.tile, nt = m.tiles_x * m.tiles_y, k = Math.floor(j / T) * m.tiles_x + Math.floor(i / T);
  return cached(`st/${path}/${j},${i}`, async () => {
    const head = await cached(`st/${path}/head`, async () => {
      const r = await fetch(`${DATA}/${path}/grid.bin`, { ...READ(), headers: { Range: `bytes=0-${4 * (nt + 1) - 1}` } });
      if (r.status !== 206 && r.status !== 200) throw new Error('store ' + r.status);
      return [Array.from(new Uint32Array((await r.arrayBuffer()).slice(0, 4 * (nt + 1)))), 86400];
    }, ctx);
    if (head[k + 1] === head[k]) return [null, 86400];                  // outside the NWS grid
    const r = await fetch(`${DATA}/${path}/grid.bin`, { ...READ(), headers: { Range: `bytes=${head[k]}-${head[k + 1] - 1}` } });
    if (r.status !== 206 && r.status !== 200) throw new Error('store tile ' + r.status);
    const buf = await new Response(r.body.pipeThrough(new DecompressionStream('deflate'))).arrayBuffer();
    const a = new Int16Array(buf), u = new Uint16Array(buf), c = (j % T) * T + (i % T), ns = m.hours.length;
    const val = (f, s) => { const F = m.fields[f], p = (f * ns + s) * T * T + c, x = F.uint16 ? u[p] : a[p]; return x === F.missing ? null : x / F.scale; };
    let any = false; for (let q = 0; q < ns && !any; q++) any = val(0, q) != null;
    if (!any) return [null, 86400];                                       // a cell of the tile without the NWS grid (sea)
    const steps = m.hours.map(Date.parse), first = Date.parse(m.temp_first), end = Date.parse(m.hour_end), f0 = Date.parse(m.hour_first);
    const P12 = m.pop12.map(([s, e]) => [Date.parse(s), Date.parse(e)]), F = Object.fromEntries(m.fields.map((x, q) => [x.name, q]));
    const hours = [];
    // after the hourly part: the fields of m.interp linear between steps (the direction along the shorter arc; a gust only between two gusts and
    // above the wind), the others held from their step (a version written before the NBM: every field held over its 6-hour block)
    const lin = new Set(m.interp || []), cut = m.hourly_to ? Date.parse(m.hourly_to) : Infinity;
    for (let t = f0, s = 0; t < end; t += H1) {
      while (s + 1 < ns && steps[s + 1] <= t) s++;
      const between = t >= cut && t > steps[s] && s + 1 < ns, f = between ? (t - steps[s]) / (steps[s + 1] - steps[s]) : 0;
      const g = (n) => {
        const va = val(F[n], s);
        if (!between || !lin.has(n)) return va;
        const vb = val(F[n], s + 1);
        if (va == null || vb == null) return n === 'gust' ? null : va;
        return n === 'wdir' ? (va + f * ((((vb - va + 540) % 360) + 360) % 360 - 180) + 360) % 360 : va + f * (vb - va);
      };
      let gust = g('gust');
      const wind = g('wind');
      if (between && gust != null && wind != null && gust <= wind) gust = null;
      const fl = g('flags') ?? 0, wx = g('wx'), pb = P12.find(([x, y]) => x <= t && t < y);
      hours.push({ t, temp: g('temp'), dpt: g('dpt'), wind, gust, wdir: g('wdir'), sky: g('sky'), pop: g('pop'),
        thunder: g('thunder'), psrc: fl & 3, src: (fl >> 2) & 3, tcode: (fl >> 4) & 3, wx: wx == null ? null : m.wx_table[wx], qpf: g('qpf'), snow: g('snow'),
        popBlock: pb || null });
      // step 4c: the type as shares of snow and ice, and fog (flag 64); a version written before has neither (the timeline reads its weather)
      if (F.tsnow != null) { const h = hours[hours.length - 1]; h.tsnow = g('tsnow'); h.tice = g('tice'); h.fog = (fl >> 6) & 1; h.fogp = g('fogp'); }
    }
    let p = m.fields.length * ns * T * T + c;
    const hilo = m.hilo.map((x) => { const v = a[p]; p += T * T; return { kind: x.kind, a: Date.parse(x.start), b: Date.parse(x.end), v: v === -32768 ? null : v / 100 }; });
    const windows = [];
    for (const [s, e] of m.windows) { const v = a[p]; p += T * T; if (v !== -32768) windows.push({ a: Date.parse(s), b: Date.parse(e), v }); }
    return [{ version: m.version, run: (m.sources && Date.parse(m.sources.nbm_run)) || null, area: m.domain || 'conus', base: m.interp ? 'nbm' : null, nws: m.sources && m.sources.nws_files ? m.sources.nws_files.temp[0] : null, first, end, hours, hilo, windows }, 6 * 3600];
  }, ctx);
}
// ---- /v1/soon?lat=&lon=[&m=] ----------------------------------------------------------------------------------------------
// The next 90 minutes at the place: the radar and the precipitation estimate from now to 90 minutes, for each frame, read from one tile
// of radar/v3/<issue>/soon.bin (pipeline/soon.py), as the page read them from the radar images (pointSeries), for the radar run of the
// manifest the page names (m; the newest when left out). -> {issue, series: [{minutes, kind, at, near, covered, pat, pnear, psnow, pice}]},
// series null outside the radar area.
const mercY = (lat) => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
export async function soonPart(lat, lon, radar, ctx) {
  const L = radar && radar.soon;
  if (!L) return null;
  const want = L.issue;
  if (Date.now() - Date.parse(want) > 30 * 60e3) return null;           // the radar runs have stopped: no series rather than an old one
  const b = L.bounds, cx = Math.floor((lon - b.west) / (b.east - b.west) * L.width);
  const cy = Math.floor((mercY(b.north) - mercY(lat)) / (mercY(b.north) - mercY(b.south)) * L.height);
  if (cx < 0 || cy < 0 || cx >= L.width || cy >= L.height) return { issue: want, series: null };
  const file = L.file, T = L.tile, nt = L.tiles_x * L.tiles_y;
  return cached(`sn/${want}/${cx},${cy}`, async () => {
    const offs = await cached(`sn/${want}/offsets`, async () => {
      const r = await fetch(`${DATA}/${file}`, { headers: { Range: `bytes=0-${4 * (nt + 1) - 1}` } });
      if (r.status !== 206 && r.status !== 200) throw new Error('soon ' + r.status);
      return [Array.from(new Uint32Array((await r.arrayBuffer()).slice(0, 4 * (nt + 1)))), 3 * 3600];
    }, ctx);
    const k = Math.floor(cy / T) * L.tiles_x + Math.floor(cx / T);
    const r = await fetch(`${DATA}/${file}`, { headers: { Range: `bytes=${offs[k]}-${offs[k + 1] - 1}` } });
    if (r.status !== 206 && r.status !== 200) throw new Error('soon tile ' + r.status);
    const a = new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
    const yx = (cy % T) * T + (cx % T), at = (f, v) => a[(f * 6 + v) * T * T + yx];
    const series = L.frames.map((fr, f) => {
      const v = at(f, 0), red = at(f, 2), hasP = red !== 255, rn = at(f, 3);
      return { minutes: fr.minutes, kind: fr.kind, at: v ? v - 1 : -1, near: at(f, 1), covered: v !== 0,
        pat: hasP ? (red ? (red - 1) / 20 : -1) : null, pnear: hasP ? (rn ? (rn - 1) / 20 : -1) : null,
        psnow: hasP && rn && L.typed ? at(f, 4) / 255 : null, pice: hasP && rn && L.typed && L.iced ? at(f, 5) / 255 : null };
    });
    if (!L.steps || !L.hours) return [{ issue: want, series }, 3 * 3600];
    // step 5: every step to L.steps.last (the radar and precipitation frames, then the change to the NBM, which carries pat and pnear
    // only) and each hour's fitted chance (pipeline/soon.py). Codes: 0 no coverage, else 1 + round(20 x value); 255 no value
    const S = L.steps, n1 = S.precip_last / S.every + 1, n2 = (S.last - S.precip_last) / S.every, o2 = n1 * 6 * T * T, o3 = o2 + n2 * 2 * T * T;
    const steps = [];
    for (let f = 0; f < n1 + n2; f++) {
      const m = f * S.every, radar = m <= S.radar_last;
      const red = f < n1 ? at(f, 2) : a[o2 + (f - n1) * 2 * T * T + yx], rn = f < n1 ? at(f, 3) : a[o2 + ((f - n1) * 2 + 1) * T * T + yx];
      const typed = f < n1 && red !== 255 && rn && L.typed;
      steps.push({ minutes: m, kind: m === 0 ? 'obs' : 'fcst', src: radar ? 'radar' : f < n1 ? 'precip' : 'transition',
        dbz: radar && at(f, 0) ? at(f, 0) - 1 : null, dbzNear: radar ? at(f, 1) : null, code: red === 255 ? null : red, near: rn === 255 ? null : rn,
        psnow: typed ? at(f, 4) / 255 : null, pice: typed && L.iced ? at(f, 5) / 255 : null });
    }
    // toward snow the chance is that snow is falling (RESEARCH 53); amt: what the hour's amount is scaled by there (null: by the chances)
    const amt = (k) => { const v = L.amounts ? a[o3 + (L.hours.length + k) * T * T + yx] : 255; return v === 255 ? null : v / L.amounts; };
    const hours = L.hours.map((h, k) => ({ t: Date.parse(h.start), fit: h.fit, chance: h.fit && a[o3 + k * T * T + yx] !== 255 ? a[o3 + k * T * T + yx] : null, amt: amt(k) }));
    return [{ issue: want, series, steps, hours }, 3 * 3600];
  }, ctx);
}
// ---- one source for the map and the words (pipeline/radarfield.py; docs/HANDOFF.md, 2026-12-24) -----------------------------------------
// The manifest's part "field": the picture the map draws, and place.bin, what that picture shows at every 1 km spot every 5 minutes to 2 hours. The steps of the place come from it, so the words, the strip and the
// hours are wet or dry, light or heavy, rain or snow exactly as the map draws the spot; the hours' chances stay those of the same run's soon.bin (soonPart). null when there is none: the radar part is then as before
// Off until the owner turns the new radar on: only a request that asks for it (&pic=1, as every page does) reads the picture and the areas beside the lower 48; &pic=2 (/radar-test/) has the areas being judged too (TRIAL); every other answer is as before
const PICTURE = false;
const SAID = { 0: 1, 1: 6, 2: 21 };        // dry, possible, falling, as the precipitation frames' codes: 11 and more counts as falling
// hail at a step: `hail`, where the map draws it; `maybe`, whether it is possible (half an inch or more expected, RESEARCH 71). A run from before 2026-12-27 has the first alone
function hailAt(a, D, s, i, T, Q) {
  const n = D.steps[2], o = n * (T * T + Q * Q), bit = (p) => a[p + ((s * T * T + i) >> 3)] >> (7 - (i & 7)) & 1, h = bit(o); return D.hail === 2 ? { ...(h ? { hail: true } : {}), maybe: !!(h || bit(o + n * T * T / 8)) } : h ? { hail: true } : 0;
}
// place.bin at one spot: for each step to 2 hours what the picture shows there, and nearby
function placeSteps(D, x, y, ctx) {
  const T = D.tile, Q = T / 4;
  return cached(`pl/${D.file}/${x},${y}`, async () => {
    const get = async (a, l) => { const r = await fetch(`${DATA}/${D.file}`, { headers: { Range: `bytes=${a}-${a + l - 1}` } }); if (r.status !== 206) throw new Error('place ' + r.status); return r; };
    const k = Math.floor(y / T) * D.tiles_x + Math.floor(x / T), I = new Uint32Array(await (await get(8 * k, 8)).arrayBuffer()), r = await get(I[0], I[1]);
    const a = new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream('deflate'))).arrayBuffer()), i = (y % T) * T + (x % T), j = Math.floor((y % T) / 4) * Q + Math.floor((x % T) / 4);
    return [Array.from({ length: D.steps[2] }, (_, s) => [a[s * T * T + i], a[D.steps[2] * T * T + s * Q * Q + j], D.hail ? hailAt(a, D, s, i, T, Q) : 0]), 3 * 3600];
  }, ctx);
}
export async function placePart(lat, lon, F, ctx) {
  const D = F && F.place; if (!D || !F.soon) return null;
  const v = await soonPart(lat, lon, { soon: F.soon }, ctx); if (!v || !v.steps) return v;
  const b = F.soon.bounds, x = Math.floor((lon - b.west) / (b.east - b.west) * D.width), y = Math.floor((mercY(b.north) - mercY(lat)) / (mercY(b.north) - mercY(b.south)) * D.height);
  if (x < 0 || y < 0 || x >= D.width || y >= D.height) return v;
  const S = await placeSteps(D, x, y, ctx);
  const steps = v.steps.map((s) => {
    const q = S[(s.minutes - D.steps[0]) / D.steps[1]]; if (!q) return s; const [c, m, hail] = q, radar = s.dbz != null || s.dbzNear != null;
    if (c === 255) return { ...s, code: 0, near: m >> 7 ? 21 : 0, dbz: null, dbzNear: radar ? m & 127 : null, psnow: null, pice: null };
    const st = c >> 4 & 3, kd = c >> 6; return { ...s, code: SAID[st], near: m >> 7 ? 21 : st ? 6 : 1, dbz: s.minutes <= F.soon.steps.radar_last ? (st ? (c & 15) * 5 : 0) : null, dbzNear: s.minutes <= F.soon.steps.radar_last ? m & 127 : null, psnow: kd === 1 ? 1 : 0, pice: kd === 2 ? 1 : 0, ...hail };
  });
  return { ...v, steps, picture: D.issue };
}
// the radar part of a place in an area beside the lower 48 (pipeline/region.py), all of it from that area's map: the steps to 2 hours from its place.bin, as placePart, and the chance of each hour H+1 to H+5 from hours.bin, what the map
// is drawn from (`ground`: a chance of rain at the ground, so the timeline takes it as it is). null: the place is in none of them, or its map is over half an hour behind
export async function regionPart(lat, lon, P, ctx, trial = false) {
  const E = (trial ? [...REGIONS, ...TRIAL] : REGIONS).map((k) => P[k]).find((e) => e && e.place && e.hours && lon > e.coords[0] && lat < e.coords[1] && lon < e.coords[2] && lat > e.coords[3]);
  if (!E || (P.radar && Date.parse(P.radar.issue) - Date.parse(E.issue) > 30 * 60e3)) return null;
  const [w, n, e, s] = E.coords, u = (lon - w) / (e - w), q = (mercY(n) - mercY(lat)) / (mercY(n) - mercY(s)), D = E.place, H = E.hours, x = Math.floor(u * D.width), y = Math.floor(q * D.height), i = Math.floor(q * H.height) * H.width + Math.floor(u * H.width), nb = H.snow ? 2 * H.n : H.n;
  const [S, C] = await Promise.all([placeSteps(D, x, y, ctx), cached(`rh/${H.file}/${i}`, async () => {
    const r = await fetch(`${DATA}/${H.file}`, { headers: { Range: `bytes=${i * nb}-${i * nb + nb - 1}` } }); if (r.status !== 206) throw new Error('hours ' + r.status); return [Array.from(new Uint8Array(await r.arrayBuffer())), 3 * 3600];
  }, ctx)]);
  const steps = S.map(([c, m, hail], k) => { const st = c === 255 ? null : c >> 4 & 3; return { minutes: D.steps[0] + k * D.steps[1], kind: k ? 'fcst' : 'obs', src: 'radar', code: st == null ? 0 : SAID[st], near: m >> 7 ? 21 : st ? 6 : st == null ? 0 : 1, dbz: st == null ? null : st ? (c & 15) * 5 : 0, dbzNear: m & 127, psnow: H.snow && st ? +(c >> 6 === 1) : null, pice: H.snow && st ? +(c >> 6 === 2) : null, ...hail }; });
  const hrs = C.slice(0, H.n).map((c, k) => ({ t: Date.parse(H.start) + k * H1, fit: true, chance: c, amt: null, ...(H.snow ? { snow: C[H.n + k] / 100 } : {}) }));      // to H+5 our own; after them, handed over to the NBM by the map's own job (region.py later_)
  return { issue: E.issue, steps, hours: hrs.slice(0, 5), later: hrs.slice(5), picture: E.issue, ground: true, area: E.area };
}
// the radar part of a place: from the picture, unless there is none or it is more than 15 minutes behind the newest radar run
export async function radarOf(lat, lon, P, ctx, pic = PICTURE, trial = false) {
  const B = pic ? await regionPart(lat, lon, P, ctx, trial).catch((e) => { console.error('area part', lat, lon, String(e)); return null; }) : null; if (B) return B;
  const F = pic ? P.field : null, late = F && P.radar ? Date.parse(P.radar.issue) - Date.parse(F.issue) : 0;
  return F && F.place && late <= 15 * 60e3 ? placePart(lat, lon, F, ctx).catch((e) => { console.error('place part', lat, lon, String(e)); return soonPart(lat, lon, P.radar, ctx); }) : soonPart(lat, lon, P.radar, ctx);
}
function soon(url, ctx) {
  const lat = +url.searchParams.get('lat'), lon = +url.searchParams.get('lon');
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return new Response('lat and lon required', { status: 400, headers: CORS });
  return manifest(url.searchParams.get('m'), ctx).then((M) => soonPart(lat, lon, M.parts.radar, ctx))
    .then((v) => v ? reply(JSON.stringify(v), 'application/json', 'public, max-age=60') : new Response('No radar data', { status: 503, headers: CORS }))
    .catch(() => new Response('No radar data', { status: 502, headers: CORS }));
}
// the NBM's chances of precipitation at the place (pipeline/pop.py): one tile of pop/ by byte range, as daysPart. [{a, b, v}] windows of 1, 6
// and 12 hours (ms; v in percent), missing ones left out; [] outside the NBM grid; null when there is none
export async function popPart(lat, lon, latest, ctx) {
  if (!latest) return null;
  if (Date.now() - Date.parse(latest.issue) > 12 * H1) return null;
  return cached(`pp/${latest.path}/${lat},${lon}`, async () => {
    const m = await cached(`pp/${latest.path}/meta`, async () => [await (await fetch(`${DATA}/${latest.path}/meta.json`)).json(), 86400], ctx);
    let [j, i] = lccIJ(m.grid, lat, lon); j = Math.round(j); i = Math.round(i);
    if (j < 0 || i < 0 || j >= m.grid.ny || i >= m.grid.nx) return [[], 86400];
    const T = m.tile, k = Math.floor(j / T) * m.tiles_x + Math.floor(i / T);
    const r = await fetch(`${DATA}/${latest.path}/grid.bin`, { headers: { Range: `bytes=${m.offsets[k]}-${m.offsets[k + 1] - 1}` } });
    if (r.status !== 206 && r.status !== 200) throw new Error('tile ' + r.status);
    const a = new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
    const out = [];
    m.windows.forEach(([s, e], p) => { const x = a[(p * T + (j % T)) * T + (i % T)]; if (x !== m.missing) out.push({ a: Date.parse(s), b: Date.parse(e), v: x }); });
    return [out, 6 * 3600];
  }, ctx);
}
// The forecast of one place as one timeline (docs/SYSTEM.md, Part 10; worker/timeline.js), built here from the store (every source blended
// once per version, pipeline/store.py) or, where the store has no tile, from the NWS grid, our next 12 hours, our days 1 to 3, our type and
// the NBM chances (each at the version of the manifest the page names, m; the newest when left out), and the station report, and streamed as NDJSON lines {k, v} or {k, err}: "tl" (the timeline) and "alerts" (the active alerts,
// quoted as issued). A timeline whose checks fail is not sent while an earlier good one of the place is cached (kept 6 hours); it is logged.
export function forecast(url, ctx) {
  const lat = +url.searchParams.get('lat'), lon = +url.searchParams.get('lon');
  if (!(lat >= -15 && lat <= 72 && lon >= -180 && lon <= 180 && url.searchParams.get('lat') && url.searchParams.get('lon'))) {
    return new Response('lat and lon needed', { status: 400, headers: CORS });
  }
  const la = lat.toFixed(4), lo = lon.toFixed(4);
  const { readable, writable } = new TransformStream(), w = writable.getWriter(), enc = new TextEncoder();
  const send = (k, p) => p.then((v) => ({ k, v }), (e) => ({ k, err: String((e && e.message) || e) })).then((x) => w.write(enc.encode(JSON.stringify(x) + '\n')));
  const M = manifest(url.searchParams.get('m'), ctx);
  ctx.waitUntil(Promise.all([send('tl', M.then((m) => timelinePart(la, lo, lat, lon, ctx, Date.now(), m, PICTURE || !!url.searchParams.get('pic'), url.searchParams.get('pic') === '2'))), send('alerts', alertsPart(la, lo, ctx))])
    .finally(() => w.close().catch(() => {})));
  return new Response(readable, { headers: { ...CORS, 'Content-Type': 'application/x-ndjson; charset=utf-8', 'Cache-Control': 'no-store' } });
}
export async function timelinePart(la, lo, lat, lon, ctx, now = Date.now(), M = null, pic = PICTURE, trial = false) {
  M = M || await manifest(null, ctx);
  const P = M.parts, fc = await fcPart(la, lo, ctx);
  // the store (docs/REDESIGN.md step 3; the contiguous US, Alaska, Hawaii and Puerto Rico) where it has the place and is under 6 hours old;
  // should the store stop, or for a place it lacks, the parts as before
  const fresh = P.store && Date.now() - Date.parse(P.store.issue) < 6 * H1;
  const E = await nowFile(P.now, ctx).catch((e) => { console.error('now file', String(e)); return null; });
  const A = pic ? await areaFile(+la, +lo, P, now, ctx, trial).catch((e) => { console.error('area now', la, lo, String(e)); return null; }) : null, L = A || E;
  const more = L ? nearby(L, lat, lon, now).filter((x) => x.d <= 30 && /^[A-Z][A-Z0-9]{3}$/.test(L.id[x.i])).slice(0, 6).map((x) => ({ id: L.id[x.i], lat: L.lat[x.i], lon: L.lon[x.i], elev: L.elev[x.i] })) : [];
  let why = null;               // the store could not be read (not: it does not have the place)
  const [store, obs, radar, est, outer] = await Promise.all([fresh ? again(() => storePart(+la, +lo, P.store, ctx)).catch((e) => { why = String((e && e.message) || e).slice(0, 160); console.error('store', la, lo, why); return null; }) : null,
    obsPart(fc.stations, lat, lon, fc.grid.elevation, ctx, more).catch(() => null),
    radarOf(+la, +lo, P, ctx, pic, trial).catch((e) => { console.error('radar part', la, lo, String(e)); return null; }),
    Promise.resolve(areaNow(A, +la, +lo, fc.grid.elevation, now)).then((r) => r || nowPart(+la, +lo, fc.grid.elevation, E, now, ctx)).catch((e) => { console.error('now part', la, lo, String(e)); return null; }),
    pic ? outerPart(+la, +lo, fc.grid.elevation, P, now, ctx, trial).catch((e) => { console.error('outer', la, lo, String(e)); return null; }) : null]);
  const c = typeof caches !== 'undefined' ? caches.default : null, key = new Request(`https://cache.weatherwatcher.net/tlg/${la},${lo}${pic && !PICTURE ? '/pic' : ''}${trial ? '/2' : ''}`);
  if (why) {                    // the place's last timeline, when it is from the store and under an hour old, rather than other sources' numbers
    const hit = c ? await c.match(key).catch(() => null) : null, g = hit ? await hit.json().catch(() => null) : null;
    if (g && g.versions && g.versions.store && now - g.built < H1) return { ...g, stale: true, versions: { ...g.versions, why } };
  }
  let src;
  if (store) src = { fc, store, obs, est, outer, radar, lat: +la, lon: +lo, manifest: { id: M.id, time: M.time, issues: issues(M) } };
  else {
    const [ours, days, type, pop] = await Promise.all([oursPart(la, lo, P.corr, ctx).catch(() => null), daysPart(la, lo, P.days, ctx).catch(() => null),
      typePart(+la, +lo, P.type, ctx).catch(() => null), popPart(la, lo, P.pop, ctx).catch(() => null)]);
    src = { fc, ours, days, obs, est: est && est.err ? null : est, type, pop, radar, lat: +la, lon: +lo, manifest: { id: M.id, time: M.time, issues: issues(M) } };
  }
  src.words = true;                // light and heavy, hail, and thunder as an addition (level, nameOf in timeline.js); live for every page since 2026-12-26
  src.follows = true;              // "Coming up" after the radar's steps (comingUp in timeline.js); live for every page since 2026-12-26
  const v = buildTimeline(src, now); if (why) v.versions.why = why;
  if (!v.checks.length) {
    if (c && !why) ctx.waitUntil(c.put(key, new Response(JSON.stringify(v), { headers: { 'Content-Type': 'application/json', 'Cache-Control': 'max-age=21600' } })));
    return v;
  }
  console.error('timeline checks failed', la, lo, JSON.stringify(v.checks));
  const good = c ? await c.match(key) : null;
  return good ? { ...(await good.json()), stale: true } : v;
}

// which workflows to start at a cron time (every 5 minutes): the nowcast always, the hourly correction at :10 (the NBM run
// started at T-2h and the HRRR run started at T-1h are complete by then), the retraining on Mondays at 03:10 UTC, and the daily
// scoring of the published correction at 13:20 UTC (the 12 hours after the last issue of the day before are in the archive by then), and
// the day 1 to 3 forecast at 03:20, 09:20, 15:20 and 21:20 UTC (the NBM run started at T-3h and GFS MOS started at T-9h are out by then)
export function workflowsAt(ms) {
  const t = new Date(ms), m = t.getUTCMinutes(), h = t.getUTCHours(), out = [WORKFLOW];
  if (m >= 10 && m < 15) {
    out.push('hourly.yml');
    if (t.getUTCDay() === 1 && h === 3) out.push('train.yml');
  }
  if (m % 10 < 5) out.push('gather.yml');      // the gatherer (pipeline/gather.py), every 10 minutes: the forecast jobs read what it saves first
  if (m >= 45 && m < 50 && h % 3 === 1) out.push('gathercheck.yml');      // what the site showed, made again from what was gathered, and compared (stage 2)
  if (m >= 20 && m < 25 && h === 13) out.push('score.yml');
  if (m >= 20 && m < 25 && h % 6 === 3) out.push('days13.yml');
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

// the list of what is live, as it is this moment; tried three times, so that one slow answer is no alarm
async function liveManifest() {
  for (let k = 0; ; k++) try { const r = await fetch(`${DATA}/manifest/latest.json?alarm=${Date.now()}`, { signal: AbortSignal.timeout(8000) }); if (!r.ok) throw new Error('manifest ' + r.status); return await r.json(); } catch (e) { if (k >= 2) throw e; await new Promise((ok) => setTimeout(ok, 3000)); }
}

// for the alarm: the list of what is live, the gatherer's two lists, and what the newest hourly forecast was made with. Only the first has to be there
export async function liveAll() {
  const m = await liveManifest(), get = (p) => fetch(`${DATA}/${p}`, { signal: AbortSignal.timeout(8000) }).then((r) => (r.ok ? r.json() : null)).catch(() => null), t = Date.now();
  const [quick, slow, store] = await Promise.all([get(`gather/list/quick.json?alarm=${t}`), get(`gather/list/slow.json?alarm=${t}`), m.parts && m.parts.store ? get(`${m.parts.store.path}/meta.json`) : null]);
  return { ...m, lists: { quick, slow }, made: store && store.parts };
}

export default {
  fetch: (request, env, ctx) => handleFetch(request, env, ctx),
  scheduled: (event, env, ctx) => {
    const when = event && event.scheduledTime ? event.scheduledTime : Date.now();
    ctx.waitUntil(Promise.all(workflowsAt(when).map((w) => dispatch(env, w).catch((e) => console.log('dispatch error', w, String(e))))));
    // what has not come is started again, within a limit (restart.js); on its own, as the alarm
    ctx.waitUntil(restart(env, when, liveManifest, dispatch).then((x) => x.forEach((l) => console.log('restart', l))).catch((e) => console.log('restart error', String(e))));
    // has anything stopped updating (alarm.js); on its own, so it can never hold up the jobs
    ctx.waitUntil(alarm(env, when, liveAll).then((x) => { if (x !== 'all fresh') console.log('alarm', x); }).catch((e) => console.log('alarm error', String(e))));
  },
};
