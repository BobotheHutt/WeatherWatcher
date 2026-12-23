'use strict';
// ---- configuration ----------------------------------------------------------------------------------------
const params = new URLSearchParams(location.search);
const WEEK_ROWS = params.get('week') === 'rows'; if (WEEK_ROWS) document.documentElement.classList.add('wr-on');
const LOCAL = ['localhost', '127.0.0.1'].includes(location.hostname);
const API = (LOCAL && params.get('api')) || 'https://api.weatherwatcher.net';
const DATA = (LOCAL && params.get('data')) || 'https://data.weatherwatcher.net';   // R2 bucket ww-data: our hourly correction
const MAPLIBRE = {
  js: ['https://cdnjs.cloudflare.com/ajax/libs/maplibre-gl/4.7.1/maplibre-gl.js', 'sha384-SYKAG6cglRMN0RVvhNeBY0r3FYKNOJtznwA0v7B5Vp9tr31xAHsZC0DqkQ/pZDmj'],
  css: ['https://cdnjs.cloudflare.com/ajax/libs/maplibre-gl/4.7.1/maplibre-gl.css', 'sha384-MinO0mNliZ3vwppuPOUnGa+iq619pfMhLVUXfC4LHwSCvF9H+6P/KO4Q7qBOYV5V'],
};
const STYLES = { light: 'https://tiles.openfreemap.org/styles/positron', dark: 'https://tiles.openfreemap.org/styles/dark' };
const US_VIEW = { center: [-96, 38.5], zoom: 3.3 };
const LEVEL_ZOOM = 4.8;                 // below this zoom the coarse national images are used
const RAIN_DBZ = 20;                    // reflectivity rule for precipitation at a place, used when a run has no flag frames
const STALE_MIN = 25;
const KT_MPH = 1.150779, KMH_MPH = 1 / 1.609344;
// One color family per kind of precipitation (MRMS precipitation type), each from light to heavy: 13 colors for 10, 15, ... 70+ dBZ.
// Rain: light under 30 dBZ, moderate 30 to 40, heavy from 40 (about 0.1 and 0.4 in per hour). Snow reflects less than rain at the same
// rate: light under 20 dBZ, moderate 20 to 30, heavy from 30 (near 1 in of snow per hour), pale to deep blue (pure white would not show
// on the light map); its colors are those of the legend 10 dBZ higher. Hail (rain mixed with hail): magenta, drawn from 40 dBZ.
// The color-vision-safe rain scale runs yellow to brown.
const PALETTES = {
  standard: ['#b2e5a4', '#80d27c', '#4cbb5a', '#249d45', '#f7e03a', '#f7ae2c', '#f2732a', '#e2382a', '#c41d25', '#a3122a', '#8a0d2a', '#7a0a28', '#7a0a28'],
  safe: ['#f6e27a', '#f8d35a', '#fbbf45', '#fca836', '#f48c22', '#e8731a', '#d45d12', '#bc4a0b', '#a33d07', '#8c3306', '#772a05', '#662406', '#662406'],
  snow: ['#a9c8f0', '#8cb3e8', '#6f9be0', '#5684d6', '#3f6ccb', '#2f5bbd', '#264daf', '#2145a3', '#1f3f9c', '#1f3f9c', '#1f3f9c', '#1f3f9c', '#1f3f9c'],
  ice: ['#f7bfcd', '#f3a3b8', '#ee87a2', '#e66b8c', '#da5077', '#c93a63', '#b42a52', '#9d1f45', '#88183b', '#88183b', '#88183b', '#88183b', '#88183b'],
  hail: ['#f45ad6', '#f45ad6', '#f45ad6', '#f45ad6', '#f45ad6', '#f04ad0', '#ee3cc6', '#e02fbb', '#d021ad', '#c4149f', '#c4149f', '#c4149f', '#c4149f'],
};
const LEVEL_DBZ = { rain: [30, 40], snow: [20, 30] };   // light below the first, heavy from the second (map legend, Today, the summary)

// ---- small helpers ----------------------------------------------------------------------------------------
const $ = (id) => document.getElementById(id);
// a look at another place from the map (see pickBind): the saved place while another is shown, and the clicked spot
const TMP = { at: null, seq: 0, last: 0, tap: null };
const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
const mercY = (lat) => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
const wide = () => matchMedia('(min-width: 1000px)').matches;
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const H1 = 3600e3;

const S = {
  meta: null, frames: [], idx: 0, level: 'national', playing: false, timer: null, T: 0, Tmin: -60, Tmax: 90, raf: 0,
  smooth: ['off', 'steps', 'ramp'].includes(params.get('look')) ? params.get('look') : 'steps', morph: params.get('morph') !== '0', tsm: params.get('tsm') !== '0',
  palette: store.get('ww.palette') === 'safe' ? 'safe' : 'standard', sat: store.get('ww.sat') === '1',
  themePref: store.get('ww.theme') || 'auto', theme: 'light', units: store.get('ww.units') === 'si' ? 'si' : 'us',
  loc: null, marker: null, blobs: {}, urls: {}, motion: null, series: null, mapReady: false, token: 0,
  view: null, day: null, more: store.get('ww.more') === '1', arrows: store.get('ww.arrows') !== '0', layer: 'precip',
};
try { S.loc = JSON.parse(store.get('ww.loc') || 'null'); if (!S.loc || !isFinite(S.loc.lat) || !isFinite(S.loc.lon)) S.loc = null; } catch (e) { S.loc = null; }
// a place page (/weather/<slug>/) carries its place, so its address can be shared and found by search engines
const PAGE = window.WW_PLACE || null, BASE = (location.pathname.match(/^\/(preview|radar-test)\//) || ['/'])[0];
// the radar loop as video (radar.js), on a page that loads it before this script; null elsewhere, where the map draws the frames below. On for the Precipitation layer only
const VID = typeof VR === 'undefined' ? null : VR, vid = () => !!VID && S.layer === 'precip' && !S.raw;
if (PAGE) { S.loc = { lat: PAGE.lat, lon: PAGE.lon, name: `${PAGE.name}, ${PAGE.st}`, slug: PAGE.slug }; store.set('ww.loc', JSON.stringify(S.loc)); }
let PIDX = null;   // [slug, lat, lon, name] of every place page, read once, when a search needs it
const slugOf = (s) => s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
async function findPage(lat, lon, name) {
  const k = slugOf(String(name).split(',')[0]); if (!k) return null;
  if (!PIDX) PIDX = fetch(BASE + 'weather/index.json').then((r) => r.ok ? r.json() : []).catch(() => []);
  let best = null;
  for (const x of await PIDX) if (x[0].length === k.length + 3 && x[0].startsWith(k + '-')) { const d = kmBetween(lat, lon, x[1], x[2]); if (d <= 20 && (!best || d < best.d)) best = { x, d }; }
  return best && best.x;
}

// ---- units ----------------------------------------------------------------------------------------------------
const U = {
  t: (f) => f == null ? null : Math.round(S.units === 'si' ? (f - 32) / 1.8 : f),
  w: (mph) => mph == null ? null : Math.round(S.units === 'si' ? mph * 1.609344 : mph),
  wu: () => S.units === 'si' ? 'km/h' : 'mph',
  p: (inch) => S.units === 'si' ? (inch * 25.4 < 1 ? '<1 mm' : Math.round(inch * 25.4) + ' mm') : (inch < 0.01 ? '<0.01 in' : inch.toFixed(2) + ' in'),
  sn: (inch) => S.units === 'si' ? (inch * 2.54 < 1 ? '<1 cm' : Math.round(inch * 2.54) + ' cm') : (inch < 0.1 ? '<0.1 in' : inch.toFixed(1) + ' in'),
  pr: (pa) => S.units === 'si' ? Math.round(pa / 100) + ' hPa' : (pa / 3386.39).toFixed(2) + ' inHg',
  vis: (m) => S.units === 'si' ? (m >= 10000 ? '10+ km' : (m / 1000).toFixed(m < 2000 ? 1 : 0) + ' km') : (m >= 16000 ? '10+ mi' : (m / 1609.344).toFixed(m < 3200 ? 1 : 0) + ' mi'),
};
const deg = (f) => f == null ? '–' : U.t(f) + '&deg;';

function applyTheme() {
  const dark = S.themePref === 'dark' || (S.themePref === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
  S.theme = dark ? 'dark' : 'light';
  document.documentElement.dataset.theme = S.theme;
  syncSettings();
}
function syncSettings() {
  const v = { units: S.units, theme: S.themePref };
  document.querySelectorAll('#settings .seg').forEach((g) => g.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.v === v[g.dataset.set])));
  $('setSat').checked = S.sat; $('setArrows').checked = S.arrows; $('setPalette').checked = S.palette === 'safe';
}
applyTheme();
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if (S.themePref === 'auto') { applyTheme(); restyle(); } });

// ---- sun: rise and set (after the NOAA solar equations, as in suncalc) --------------------------------------------
function sunTimes(ms, lat, lon) {
  const r = Math.PI / 180, e = r * 23.4397, d = ms / 864e5 - 0.5 + 2440588 - 2451545, lw = -lon * r, phi = lat * r;
  const n = Math.round(d - 0.0009 - lw / (2 * Math.PI)), ds = 0.0009 + lw / (2 * Math.PI) + n;
  const M = r * (357.5291 + 0.98560028 * ds), L = M + r * (1.9148 * Math.sin(M) + 0.02 * Math.sin(2 * M) + 0.0003 * Math.sin(3 * M)) + r * 102.9372 + Math.PI;
  const dec = Math.asin(Math.sin(e) * Math.sin(L)), noon = 2451545 + ds + 0.0053 * Math.sin(M) - 0.0069 * Math.sin(2 * L);
  const c = (Math.sin(-0.833 * r) - Math.sin(phi) * Math.sin(dec)) / (Math.cos(phi) * Math.cos(dec));
  const toMs = (j) => (j + 0.5 - 2440588) * 864e5;
  if (c < -1) return { rise: null, set: null, polar: 'day' }; if (c > 1) return { rise: null, set: null, polar: 'night' };
  const w = Math.acos(c), set = 2451545 + 0.0009 + (w + lw) / (2 * Math.PI) + n + 0.0053 * Math.sin(M) - 0.0069 * Math.sin(2 * L);
  return { rise: toMs(noon - (set - noon)), set: toMs(set) };
}

// ---- icons --------------------------------------------------------------------------------------------------------
const icon = (id, cls = 'ic') => `<svg class="${cls}" aria-hidden="true"><use href="#i-${id}"/></svg>`;
function iconFromText(t, day) {        // a station report's words ("Light Snow", "Overcast") to an icon
  t = String(t || '').toLowerCase();
  if (/thunder|t-storm/.test(t)) return 'thunder';
  if (/freezing|sleet|ice|wintry/.test(t) || (/snow/.test(t) && /rain/.test(t))) return 'mix';
  if (/snow|flurr|blizzard/.test(t)) return 'snow';
  if (/drizzle/.test(t)) return 'drizzle';
  if (/rain|shower/.test(t)) return 'rain';
  if (/fog|haze|smoke|mist|dust/.test(t)) return 'fog';
  if (/^(sunny|clear)/.test(t)) return day ? 'sun' : 'moon';
  if (/mostly sunny|mostly clear|partly cloudy/.test(t)) return day ? 'pday' : 'pnight';
  if (/partly sunny|mostly cloudy/.test(t)) return day ? 'mday' : 'mnight';
  if (/cloudy|overcast/.test(t)) return 'cloud';
  if (/wind|breezy|blustery/.test(t)) return 'wind';
  return day ? 'pday' : 'pnight';
}
// snow or ice in most of the precipitation the timeline expects in an hour (its type shares)
const snowy = (h) => !!h.types && h.types.snow + h.types.ice >= 0.5;
// a temperature to a color on one fixed scale (deg F), used for the lines
const TSTOPS = [[-10, '#7a68e0'], [15, '#4d7fe0'], [32, '#45a6e0'], [50, '#47b59a'], [65, '#d9b93c'], [80, '#ee8c35'], [95, '#de4a3a']];
// temperatures as text: the same scale in darker tones for the light theme and lighter ones for the dark theme (class tc reads --tl or --td)
const TT_L = [[-10, '#5a45c8'], [15, '#2d5ec8'], [32, '#167cbc'], [50, '#11866c'], [65, '#a9750a'], [80, '#c95a17'], [95, '#c42c23']];
const TT_D = [[-10, '#ab9dff'], [15, '#82a8ff'], [32, '#6cc7f5'], [50, '#5fd2b1'], [65, '#f2cd55'], [80, '#ffa45c'], [95, '#ff7569']];
const tvars = (f) => f == null ? '' : `--tl:${tcolor(f, TT_L)};--td:${tcolor(f, TT_D)}`;
function tcolor(f, ST = TSTOPS) {
  if (f <= ST[0][0]) return ST[0][1]; if (f >= ST[ST.length - 1][0]) return ST[ST.length - 1][1];
  let k = 0; while (ST[k + 1][0] < f) k++;
  const [a, ca] = ST[k], [b, cb] = ST[k + 1], u = (f - a) / (b - a), A = hex(ca), B = hex(cb);
  return `rgb(${A.map((x, i) => Math.round(x + (B[i] - x) * u)).join(',')})`;
}

// ---- data: National Weather Service ----------------------------------------------------------------------------
// The NWS grid (forecastGridData) has every hourly element through 7 days; the hourly and day/night products add the forecasters' wording.
async function getJSON(u, tries = 3) {
  for (let k = 0; ; k++) {
    try { const r = await fetch(u, { headers: { Accept: 'application/geo+json' } }); if (r.ok) return await r.json(); if (r.status < 500 || k >= tries - 1) throw new Error(u + ' ' + r.status); }
    catch (e) { if (k >= tries - 1) throw e; }
    await new Promise((ok) => setTimeout(ok, 600 * (k + 1)));
  }
}
// The forecast arrives as one timeline per place (docs/SYSTEM.md, Part 10; worker/timeline.js), built by the Worker from the NWS grid, our
// corrections and the station report. Every number, word and icon on the page is drawn from it; the active alerts and the NWS forecast
// text are shown as issued, as the National Weather Service's own.
// The Worker's /v1/forecast: one request, one line per part as each is ready; calls part(k, value) for each part it has
async function apiForecast(lat, lon, part) {
  const m = S.meta && S.meta.rev ? `&m=${encodeURIComponent(S.meta.rev)}` : '';    // the manifest version the page shows (docs/SYSTEM.md 10.5)
  const r = await fetch(`${API}/v1/forecast?lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}${m}`);
  if (!r.ok || !r.body) throw new Error('forecast ' + r.status);
  const rd = r.body.getReader(), dec = new TextDecoder(); let buf = '';
  for (;;) {
    const { done, value } = await rd.read(); if (done) break;
    buf += dec.decode(value, { stream: true });
    let i; while ((i = buf.indexOf('\n')) >= 0) { const x = JSON.parse(buf.slice(0, i)); buf = buf.slice(i + 1); if (!x.err) part(x.k, x.v); }
  }
}
async function nwsAlerts(lat, lon) {
  const al = await getJSON(`https://api.weather.gov/alerts/active?point=${lat.toFixed(4)},${lon.toFixed(4)}`);
  return al.features.map((x) => x.properties).filter((a) => a.status !== 'Test');
}
// Watches, warnings and advisories: the NWS grid lists them hour by hour ahead (VTEC codes); the active alerts add the official name and text.
const SIGW = { W: 'Warning', A: 'Watch', Y: 'Advisory', S: 'Statement' };
const HZN = { 'WI.Y': 'Wind Advisory', HW: 'High Wind', WS: 'Winter Storm', 'WW.Y': 'Winter Weather Advisory', BZ: 'Blizzard', IS: 'Ice Storm', LE: 'Lake Effect Snow',
  WC: 'Wind Chill', 'CW.Y': 'Cold Weather Advisory', EC: 'Extreme Cold', FZ: 'Freeze', HZ: 'Hard Freeze', 'FR.Y': 'Frost Advisory', 'HT.Y': 'Heat Advisory', EH: 'Excessive Heat',
  XH: 'Extreme Heat', 'FG.Y': 'Dense Fog Advisory', 'ZF.Y': 'Freezing Fog Advisory', 'SM.Y': 'Dense Smoke Advisory', 'DU.Y': 'Blowing Dust Advisory', DS: 'Dust Storm',
  'FW.W': 'Red Flag Warning', 'FW.A': 'Fire Weather Watch', FA: 'Flood', FF: 'Flash Flood', FL: 'Flood', CF: 'Coastal Flood', LS: 'Lakeshore Flood', SU: 'High Surf',
  'RP.S': 'Rip Current Statement', 'BH.S': 'Beach Hazards Statement', 'AQ.Y': 'Air Quality Alert', 'AS.Y': 'Air Stagnation Advisory', HU: 'Hurricane', TR: 'Tropical Storm',
  SS: 'Storm Surge', EW: 'Extreme Wind', 'LW.Y': 'Lake Wind Advisory', TO: 'Tornado', SV: 'Severe Thunderstorm', 'ZR.Y': 'Freezing Rain Advisory' };
const MARINE = new Set(['SC', 'GL', 'SR', 'HF', 'SE', 'UP', 'MH', 'MF', 'MS', 'BW', 'LO', 'SW', 'RB', 'SI']);
const sigOf = (name) => /warning/i.test(name) ? 'W' : /watch/i.test(name) ? 'A' : /advisory|alert/i.test(name) ? 'Y' : 'S';
const NWS_COL = { 'tornado warning': '#ff0000', 'extreme wind warning': '#ff8c00', 'severe thunderstorm warning': '#ffa500', 'flash flood warning': '#8b0000',
  'flash flood statement': '#8b0000', 'severe weather statement': '#00ffff', 'hurricane warning': '#dc143c', 'tropical storm warning': '#b22222', 'storm surge warning': '#b524f7',
  'blizzard warning': '#ff4500', 'ice storm warning': '#8b008b', 'winter storm warning': '#ff69b4', 'lake effect snow warning': '#008b8b', 'high wind warning': '#daa520',
  'extreme heat warning': '#c71585', 'excessive heat warning': '#c71585', 'extreme cold warning': '#0000ff', 'wind chill warning': '#b0c4de', 'red flag warning': '#ff1493',
  'flood warning': '#00ff00', 'coastal flood warning': '#228b22', 'hard freeze warning': '#9400d3', 'freeze warning': '#483d8b', 'dust storm warning': '#ffe4c4',
  'tornado watch': '#ffff00', 'severe thunderstorm watch': '#db7093', 'flash flood watch': '#2e8b57', 'flood watch': '#2e8b57', 'hurricane watch': '#ff00ff',
  'tropical storm watch': '#f08080', 'storm surge watch': '#db7ff7', 'winter storm watch': '#4682b4', 'high wind watch': '#b8860b', 'extreme heat watch': '#800000',
  'excessive heat watch': '#800000', 'extreme cold watch': '#5f9ea0', 'wind chill watch': '#5f9ea0', 'fire weather watch': '#ffdead', 'freeze watch': '#00ffff', 'hard freeze watch': '#4169e1',
  'winter weather advisory': '#7b68ee', 'wind advisory': '#d2b48c', 'lake wind advisory': '#d2b48c', 'heat advisory': '#ff7f50', 'cold weather advisory': '#afeeee',
  'wind chill advisory': '#afeeee', 'frost advisory': '#6495ed', 'dense fog advisory': '#708090', 'dense smoke advisory': '#f0e68c', 'freezing rain advisory': '#da70d6',
  'flood advisory': '#00ff7f', 'coastal flood advisory': '#7cfc00', 'blowing dust advisory': '#bdb76b', 'air quality alert': '#808080', 'special weather statement': '#ffe4b5',
  'hazardous weather outlook': '#eee8aa', 'hydrologic outlook': '#90ee90', 'beach hazards statement': '#40e0d0', 'rip current statement': '#40e0d0' };
const SEV = { W: '#d72638', A: '#ee7a12', Y: '#e0a100', S: '#2f7fd6' };
const hzColor = (sig, name) => NWS_COL[String(name || '').toLowerCase()] || ({ W: '#d0202e', A: '#e07800', Y: '#c59a00', S: '#6b7a88' }[sig]);
const hzRank = (sig) => ({ W: 3, A: 2, Y: 1, S: 0 }[sig]);
function hazards(d) {
  const out = [];
  for (const iv of d.hzGrid) for (const v of iv.v || []) {
    if (!v || MARINE.has(v.phenomenon)) continue;
    const k = v.phenomenon + '.' + v.significance, name = HZN[k] || (HZN[v.phenomenon] ? `${HZN[v.phenomenon]} ${SIGW[v.significance] || ''}`.trim() : `${v.phenomenon} ${SIGW[v.significance] || ''}`.trim());
    const prev = out.find((x) => x.name === name && x.b >= iv.a && x.a <= iv.b);
    if (prev) { prev.a = Math.min(prev.a, iv.a); prev.b = Math.max(prev.b, iv.b); } else out.push({ name, sig: v.significance, a: iv.a, b: iv.b });
  }
  for (const al of d.alerts) {
    const a = Date.parse(al.onset || al.effective), b = Date.parse(al.ends || al.expires);
    const same = out.find((x) => x.name === al.event && x.b >= a && x.a <= b);
    if (same) { same.alert = al; same.a = Math.min(same.a, a); same.b = Math.max(same.b, b); }
    else out.push({ name: al.event, sig: sigOf(al.event), a, b, alert: al });
  }
  return out.filter((x) => x.b > Date.now()).sort((x, y) => hzRank(y.sig) - hzRank(x.sig) || x.a - y.a);
}
const kmBetween = (a, b, c, d) => { const r = Math.PI / 180, x = Math.sin((c - a) * r / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin((d - b) * r / 2) ** 2; return 12742 * Math.asin(Math.sqrt(x)); };
// ---- forecast state -------------------------------------------------------------------------------------------------
const F = { data: null, token: 0 };
let fmtCache = {};
const fmt = (t, o) => { const k = JSON.stringify(o); if (!fmtCache[k]) fmtCache[k] = new Intl.DateTimeFormat('en-US', { timeZone: F.data.tz, ...o }); return fmtCache[k].format(new Date(t)); };
const dayKey = (t) => fmt(t, { year: 'numeric', month: '2-digit', day: '2-digit' });
const hourOf = (t) => +fmt(t, { hour: 'numeric', hourCycle: 'h23' });
const clock = (t) => fmt(t, { hour: 'numeric', minute: '2-digit' });
const hourLabel = (t) => fmt(t, { hour: 'numeric' }).replace(' ', ' ');

// the timeline as the page draws it: hours and days in the place's time zone, with the hazards of each and the NWS text quoted per day
function fromTimeline(tl, alerts) {
  const now = Date.now();
  const d = { tz: tl.tz, rel: tl.rel, updated: tl.updated, alerts: alerts || [], now: tl.now, obsWhy: tl.obsWhy, next: tl.next, soon: tl.soon || null, radar: tl.radar || null,
    periods: (tl.quoted && tl.quoted.periods) || [], hzGrid: (tl.quoted && tl.quoted.hazards) || [] };
  F.data = d; fmtCache = {};
  d.obs = tl.now && tl.now.src === 'station' ? { t: tl.now.t, station: tl.now.station, temp: tl.now.temp, text: tl.now.word, dp3: tl.now.dp3 } : null;
  d.hours = tl.hours.map((h) => ({ ...h, past: h.t + H1 <= now, ours: h.src === 'ours' }));
  d.hz = hazards(d);
  for (const h of d.hours) h.hz = d.hz.find((z) => z.a < h.t + H1 && z.b > h.t) || null;
  const todayK = dayKey(now);
  d.days = tl.days.filter((x) => x.t1 > now).slice(0, 7).map((x) => {
    const k = dayKey(x.t0), hrs = d.hours.filter((h) => h.t >= x.t0 && h.t < x.t1);
    return { ...x, k, hrs, hz: d.hz.filter((z) => z.a < x.t1 && z.b > Math.max(x.t0, now)),
      dayP: d.periods.find((p) => p.day && dayKey(p.a) === k && p.b > now), nightP: d.periods.find((p) => !p.day && dayKey(p.a) === k && hourOf(p.a) >= 12),
      snowy: hrs.some((h) => h.pop >= 30 && snowy(h)),
      name: k === todayK ? 'Today' : fmt(x.t0 + 12 * H1, { weekday: 'short' }), long: k === todayK ? 'Today' : fmt(x.t0 + 12 * H1, { weekday: 'long' }),
      date: fmt(x.t0 + 12 * H1, { month: 'short', day: 'numeric' }) };
  });
  return d;
}

// ---- what is ahead: the few changes that matter, in words, from the timeline's numbers ------------------------------------------
function when(t) {
  const now = Date.now(), k = dayKey(t), h = hourOf(t);
  const part = h < 5 ? 'overnight' : h < 12 ? 'morning' : h < 17 ? 'afternoon' : 'evening';
  const day = k === dayKey(now) ? (part === 'overnight' ? 'overnight' : h >= 18 ? 'tonight' : 'this ' + part) : k === dayKey(now + 24 * H1) ? 'tomorrow ' + (part === 'evening' && h >= 18 ? 'night' : part) : fmt(t, { weekday: 'long' }) + ' ' + part;
  return day;
}
function ahead(d) {
  const out = [], now = Date.now(), hrs = d.hours.filter((h) => !h.past), next48 = hrs.slice(0, 48), x = d.next;
  // precipitation: now, or the first likely spell within 48 hours, with its end and amount (timeline: next)
  const amt = (v, more) => v.snow >= 0.1 ? `, about ${U.sn(v.snow)} ${more ? 'more snow' : 'of snow'}` : v.qpf >= 0.05 ? `, about ${U.p(v.qpf)}${more ? ' more' : ''}` : '';
  if (x && !x.single && x.a <= now) {
    out.push({ t: now, precip: true, s: `${x.word} ${x.b == null ? 'continuing through the next two days' : 'ending around ' + clock(x.b) + (dayKey(x.b) !== dayKey(now) ? ' ' + fmt(x.b, { weekday: 'long' }) : '')}` + amt(x, true) + '.' });
  } else if (x && !x.single) {
    out.push({ t: x.a, precip: true, s: `${x.word} likely from about ${clock(x.a)} ${when(x.a)}` + (x.b != null ? ` until about ${clock(x.b)}` : '') + amt(x) + '.' });
  } else if (x) {
    // a period of the timeline (today, tonight, tomorrow, tomorrow night) and its own chance, as the Today and Week views show it
    const tod = dayKey(x.a) === dayKey(now), name = tod ? (x.night ? 'tonight' : 'today') : (x.night ? 'tomorrow night' : 'tomorrow');
    out.push({ t: x.a, precip: true, s: `A ${x.pop}% chance of ${x.word.toLowerCase()} ${name}` + (x.alone ? '; otherwise dry for the next two days.' : '.') });
  } else out.push({ t: now + 47 * H1, s: 'No precipitation expected in the next two days.' });
  // tomorrow compared with today
  const [td, tm] = d.days;
  if (td && tm && td.hi != null && tm.hi != null) {
    const diff = U.t(tm.hi) - U.t(td.hi);
    out.push({ t: tm.t0 + 12 * H1, s: `Tomorrow: high ${deg(tm.hi)}, ` + (Math.abs(diff) < 3 ? 'about the same as today.' : `${Math.abs(diff)}&deg; ${diff > 0 ? 'warmer' : 'colder'} than today.`) });
  }
  // freezing or heat in the week, strong gusts in the next two days
  const fr = d.days.find((x) => x.lo != null && x.lo <= 32), was = d.days.slice(0, d.days.indexOf(fr)).some((x) => x.lo <= 32);
  if (fr && !was && fr !== d.days[0]) out.push({ t: fr.t0 + 20 * H1, s: `Below freezing ${fr.long} night, low ${deg(fr.lo)}.` });
  else if (fr === d.days[0] && fr.lo <= 32) out.push({ t: fr.t0 + 20 * H1, s: `Below freezing tonight, low ${deg(fr.lo)}.` });
  const hot = d.days.find((x) => x.hi >= 95);
  if (hot) out.push({ t: hot.t0 + 15 * H1, s: `Hot ${hot.long === 'Today' ? 'today' : hot.long}, high ${deg(hot.hi)}.` });
  const g = next48.reduce((a, h) => (h.gust || 0) > (a.gust || 0) ? h : a, { gust: 0 });
  if (g.gust >= 35) out.push({ t: g.t, s: `Wind gusts to ${U.w(g.gust)} ${U.wu()} ${when(g.t)}.` });
  return out;
}

// ---- rendering -------------------------------------------------------------------------------------------------------
// the disclaimer and credits at the bottom appear once the page has content (or after 4 s), so they are not the first thing on screen
function showFoot() { document.body.classList.add('foot-on'); }
setTimeout(showFoot, 4000);
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function renderPlaceClimate() {
  const c = PAGE && PAGE.clim, el = $('pclim'); if (!c || !el) return;
  const n = c.normals, rec = c.rec || {}, f1 = (x) => x == null ? '' : U.t(x), pv = (x) => x == null ? '' : S.units === 'si' ? Math.round(x * 25.4) : x.toFixed(2), sv = (x) => x == null ? '' : S.units === 'si' ? Math.round(x * 2.54) : x.toFixed(1);
  const when = (iso) => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
  let h = `<h2>${esc(PAGE.name)} climate</h2>`;
  if (n) {
    const yr = [n.reduce((s, m) => s + m[0], 0) / 12, n.reduce((s, m) => s + m[1], 0) / 12, n.reduce((s, m) => s + (m[2] || 0), 0), n.reduce((s, m) => s + (m[3] || 0), 0)];
    const row = (lab, i, fmt) => `<tr><th scope="row">${lab}</th>${n.map((m) => `<td>${fmt(m[i])}</td>`).join('')}<td>${fmt(yr[i])}</td></tr>`;
    h += `<div class="ptw"><table class="ptab"><thead><tr><th></th>${MON.map((m) => `<th scope="col">${m}</th>`).join('')}<th scope="col">Year</th></tr></thead><tbody>`
      + row(`Average high (&deg;${S.units === 'si' ? 'C' : 'F'})`, 0, f1) + row(`Average low (&deg;${S.units === 'si' ? 'C' : 'F'})`, 1, f1)
      + row(`Precipitation (${S.units === 'si' ? 'mm' : 'in'})`, 2, pv) + (yr[3] >= 0.1 ? row(`Snowfall (${S.units === 'si' ? 'cm' : 'in'})`, 3, sv) : '') + '</tbody></table></div>';
  }
  const t = (lab, v, sub) => `<div><small>${lab}</small><b>${v}</b><span>${sub}</span></div>`, tiles = [];
  if (rec.hi) tiles.push(t('Highest temperature', deg(rec.hi[0]), when(rec.hi[1])));
  if (rec.lo) tiles.push(t('Lowest temperature', deg(rec.lo[0]), when(rec.lo[1])));
  if (rec.wet) tiles.push(t('Most precipitation in a day', U.p(rec.wet[0]), when(rec.wet[1])));
  if (rec.snow) tiles.push(t('Most snow in a day', U.sn(rec.snow[0]), when(rec.snow[1])));
  if (rec.depth) tiles.push(t('Deepest snow on the ground', U.sn(rec.depth[0]), when(rec.depth[1])));
  if (rec.warmYr) tiles.push(t('Warmest year', String(rec.warmYr[1]), `average ${deg(rec.warmYr[0])}`));
  if (rec.coldYr) tiles.push(t('Coldest year', String(rec.coldYr[1]), `average ${deg(rec.coldYr[0])}`));
  if (rec.wetYr) tiles.push(t('Wettest year', String(rec.wetYr[1]), U.p(rec.wetYr[0])));
  if (rec.dryYr) tiles.push(t('Driest year', String(rec.dryYr[1]), U.p(rec.dryYr[0])));
  if (tiles.length) h += `<h3>Records</h3><div class="cgrid">${tiles.join('')}</div>`;
  h += `<p class="note">${esc(c.station)}: normals for 1991 to 2020${c.since ? `, records since ${c.since}` : ''}, from NOAA's Applied Climate Information System.</p>`;
  el.innerHTML = h;
}
function renderAll() {
  const d = F.data; if (!d) return;
  $('intro').hidden = true;
  $('place').textContent = S.loc.name || (d.rel ? `${d.rel.city}, ${d.rel.state}` : '');
  const z = d.hz.find((x) => x.alert && x.a <= Date.now()) || d.hz.find((x) => x.alert);
  $('hAlert').hidden = !z;
  if (z) { $('hAlert').style.setProperty('--a', hzColor(z.sig, z.name)); $('hAlert').style.setProperty('--s', SEV[z.sig] || SEV.S); $('hAlert').dataset.alert = z.alert.id; $('hAlert').innerHTML = `<i></i><span>${esc(z.name)}</span>`;
    $('hAlert').setAttribute('aria-label', z.name + ', read the statement'); }
  showFoot();
  renderAlerts(d); renderNow(d); renderNext(d); renderWeek(d); loadClimate(d); renderPlaceClimate(); if (S.view === 'almanac') loadAlmanac(d);
  onPageScroll();
}
// Today: the next 24 hours, from the current hour, in the same rows as the week's hours
function renderNext(d) {
  const now = Date.now(), hrs = d.hours.filter((h) => h.t + H1 > now).slice(0, 24);
  $('next').hidden = !hrs.length; if (!hrs.length) return;
  const rows = stripRows(hrs), avail = $('nextHours').clientWidth;
  const C = wide() && avail > 0 ? Math.max(36, Math.floor((avail - PAD - 2) / hrs.length)) : COL;
  $('nextLabels').innerHTML = rows.map((r) => `<div${r.sep ? ' class="sep"' : ''} style="height:${r.h}px"><span class="l">${r.l}</span><span class="s">${r.s}</span></div>`).join('');
  $('nextHours').innerHTML = hourChart(d, hrs, rows, S.more, C);
  $('moreBtn2').setAttribute('aria-pressed', S.more); $('moreBtn2').textContent = S.more ? 'Fewer details' : 'More details';
}
function renderAlerts(d) {
  const col = (e) => hzColor(sigOf(e), e);
  const TRI = '<svg class="atri" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.2L22 20.5H2Z" fill="currentColor"/><path d="M12 9.5v5.2" stroke="var(--card)" stroke-width="2.2" stroke-linecap="round"/><circle cx="12" cy="17.6" r="1.25" fill="var(--card)"/></svg>';
  $('alerts').innerHTML = d.alerts.map((a) => `<details class="alert" data-id="${esc(a.id)}" style="--a:${col(a.event)};--s:${SEV[sigOf(a.event)]}"><summary>${TRI}<b>${esc(a.event)}<i></i></b>`
    + `<span>${a.ends || a.expires ? 'Until ' + esc(fmt(Date.parse(a.ends || a.expires), { weekday: 'short', hour: 'numeric', minute: '2-digit' })) : ''}${a.senderName ? ' &middot; ' + esc(a.senderName) : ''}</span></summary>`
    + `<p>${esc(a.description)}</p>${a.instruction ? `<p><strong>What to do:</strong> ${esc(a.instruction)}</p>` : ''}</details>`).join('');
}
function compass16(dg) { return dg == null ? '' : ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'][Math.round(dg / 22.5) % 16]; }
// what is ahead: the radar at this place first, when it shows precipitation here or approaching; then the forecast's changes
function renderAhead() {
  const d = F.data; if (!d) return;
  const r = d.soon && d.soon.show ? [d.soon.sentence] : [];
  const items = ahead(d), end = d.days[0] ? d.days[0].t1 : Date.now() + 12 * H1;
  let head = r[0];
  let lines = todaySentence(d);              // today and tonight in short lines under the headline (they are the headline when nothing else is)
  if (!head) { const p = items.find((x) => x.precip && x.t < end); if (p) { head = p.s; items.splice(items.indexOf(p), 1); } else { head = lines; lines = ''; } }
  $('headline').innerHTML = head || '';
  $('todayLines').innerHTML = lines;
  $('ahead').innerHTML = items.sort((a, b) => a.t - b.t).slice(0, 3).map((x) => `<li>${x.s}</li>`).join('');
  $('aheadBox').hidden = !items.length;
  renderRainStrip(r.length > 0);
}
// intensity in three fixed steps, as 1 to 3 filled symbols of 3: drops (rain), flakes (snow), wind lines
// rain, day total: light under 0.10 in, moderate 0.10 to 0.50, heavy over 0.50. Snow, day total: under 1 in, 1 to 4, over 4.
// wind, strongest of the day: breezy 15 to 19 mph, windy 20 to 29, very windy 30 or more or gusts 40 or more.
const rainLevel = (q) => q < 0.01 ? 0 : q < 0.10 ? 1 : q <= 0.50 ? 2 : 3;
const snowLevel = (sn) => sn < 0.05 ? 0 : sn < 1 ? 1 : sn <= 4 ? 2 : 3;
const windLevel = (w, g) => (w >= 30 || g >= 40) ? 3 : w >= 20 ? 2 : w >= 15 ? 1 : 0;
const LEVEL_WORDS = { rain: ['No rain', 'Light', 'Moderate', 'Heavy'], snow: ['No snow', 'Light snow', 'Moderate snow', 'Heavy snow'], wind: ['Light', 'Breezy', 'Windy', 'Very windy'] };
// per hour: rain light under 0.10 in, moderate 0.10 to 0.30, heavy over 0.30; snow light under 0.5 in, moderate 0.5 to 1, heavy over 1
const rateLevel = (a) => a < 0.10 ? 1 : a <= 0.30 ? 2 : 3;
const snowRateLevel = (a) => a < 0.5 ? 1 : a <= 1 ? 2 : 3;
function precipSym(qpf, snow, lv = null, snowy = null) {
  const sn = snowy ?? snow >= 0.05, n = lv ?? (sn ? snowLevel(snow) : rainLevel(qpf)), on = (i) => i < n ? (sn ? 'var(--snow)' : 'var(--rain)') : 'var(--off)';
  const one = (i) => sn
    ? `<g transform="translate(${i * 19 + 9},10.5)" stroke="${on(i)}" stroke-width="1.9" stroke-linecap="round">${[0, 60, 120].map((a) => `<g transform="rotate(${a})"><path d="M0,-7V7M-2.4,-4.6L0,-2.6L2.4,-4.6M-2.4,4.6L0,2.6L2.4,4.6"/></g>`).join('')}</g>`
    : `<path transform="translate(${i * 19 + 1},0)" d="M8 2C8 2 2.5 9 2.5 12.8A5.5 5.5 0 0 0 13.5 12.8C13.5 9 8 2 8 2Z" fill="${on(i)}"/>`;
  return `<svg class="sym" width="56" height="20" viewBox="0 0 56 20" role="img" aria-label="${(sn ? LEVEL_WORDS.snow : LEVEL_WORDS.rain)[n]}">${[0, 1, 2].map(one).join('')}</svg>`;
}
function windSym(n) {   // columns of 1, 2 and 3 wind lines; the top line curls up, the bottom one down
  return `<svg class="sym" width="64" height="30" viewBox="0 0 64 30" fill="none" stroke-width="2.5" stroke-linecap="round" role="img" aria-label="${LEVEL_WORDS.wind[n]}">`
    + [0, 1, 2].map((i) => { const x = 2 + i * 21, k = i + 1, c = i < n ? 'var(--wind)' : 'var(--off)';
      return Array.from({ length: k }, (_, j) => { const y = 22 - j * 7, top = j === k - 1, bot = j === 0 && k > 1;
        return top ? `<path d="M${x} ${y}h11a3 3 0 1 0-3-3" stroke="${c}"/>` : bot ? `<path d="M${x} ${y}h11a3 3 0 1 1-3 3" stroke="${c}"/>` : `<path d="M${x} ${y}h15" stroke="${c}"/>`; }).join(''); }).join('') + '</svg>';
}
// a symbol placed inside a chart, at x, y and the given size
const atXY = (sym, x, y, w, h) => sym.replace(/^<svg class="sym" width="\d+" height="\d+"/, `<svg x="${x}" y="${y}" width="${w}" height="${h}"`);
// the tiles under Today: a small picture for each, and an arrow where the value is changing
const TI = {
  pop: '<path d="M12 3.5s5.5 6.4 5.5 10.2a5.5 5.5 0 0 1-11 0C6.5 9.9 12 3.5 12 3.5z"/>',
  wind: '<path d="M3 9h10.5a2.8 2.8 0 1 0-2.8-2.8M3 14h14.5a2.8 2.8 0 1 1-2.8 2.8M3 19h6"/>',
  rh: '<path d="M12 3.5s5.5 6.4 5.5 10.2a5.5 5.5 0 0 1-11 0C6.5 9.9 12 3.5 12 3.5z"/><path d="M9.8 15.8l4.4-4.4"/><circle cx="10" cy="11.8" r=".9"/><circle cx="14" cy="15.6" r=".9"/>',
  dpt: '<path d="M10 13.5V5.5a2 2 0 0 1 4 0v8a4 4 0 1 1-4 0z"/><path d="M12 9v6.5"/>',
  pres: '<path d="M4.5 16.5a7.5 7.5 0 1 1 15 0"/><path d="M12 16.5l3.6-4.6"/><path d="M4.5 16.5h15"/>',
  vis: '<path d="M2.5 12s3.6-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.6 6.5-9.5 6.5S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  sky: '<path d="M7.5 18.5h9.5a4 4 0 0 0 .6-7.95A6 6 0 0 0 6.3 11.2a3.7 3.7 0 0 0 1.2 7.3z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.4M12 19.1v2.4M2.5 12h2.4M19.1 12h2.4M5.3 5.3l1.7 1.7M17 17l1.7 1.7M5.3 18.7L7 17M17 7l1.7-1.7"/>',
};
const tIc = (k) => `<svg class="tic" viewBox="0 0 24 24" aria-hidden="true">${TI[k]}</svg>`;
const trendIc = (dir, what) => dir ? `<svg class="trend" viewBox="0 0 12 12" role="img" aria-label="${what}"><path d="M6 10V2.5M2.6 5.6L6 2.2l3.4 3.4" transform="rotate(${dir > 0 ? 0 : 180} 6 6)"/></svg>` : '';
function windDial(dg) {   // a compass ring; the mark sits on the side the wind comes from and points inward
  if (dg == null) return '';
  return `<svg class="dial" viewBox="-24 -24 48 48" role="img" aria-label="Wind from the ${compass16(dg)}"><circle r="17" fill="none" stroke="var(--line2)" stroke-width="2"/>`
    + `<text y="-19.5" text-anchor="middle" font-size="8" fill="var(--muted)" font-weight="700">N</text>`
    + `<g transform="rotate(${dg})"><path d="M0,-10 L5.5,-21 L-5.5,-21Z" fill="var(--accent)"/><path d="M0,-10 L0,4" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" opacity=".45"/></g></svg>`;
}
function sunArc(rise, set, now) {   // the sun's path from sunrise to sunset, with the sun where it is now
  const W = 140, H = 46, rx = 58, ry = 36, cx = W / 2, by = 40, f = (now - rise) / (set - rise), up = f > 0 && f < 1;
  const sx = cx - rx * Math.cos(Math.PI * f), sy = by - ry * Math.sin(Math.PI * f);
  return `<svg class="arc" viewBox="0 0 ${W} ${H}" aria-hidden="true"><path d="M${cx - rx},${by} A${rx},${ry} 0 0 1 ${cx + rx},${by}" fill="none" stroke="var(--line2)" stroke-width="2" stroke-dasharray="3 4"/>`
    + `<line x1="4" x2="${W - 4}" y1="${by}" y2="${by}" stroke="var(--line2)"/>`
    + (up ? `<circle cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="6.5" fill="var(--sun)"/>` : '') + '</svg>';
}
const lvLine = (sym, word) => `<div class="lv">${sym}<i>${word}</i></div>`;
function tiles(d, cur, h0, td, pn) {
  const now = Date.now(), next = d.hours.filter((h) => h.t > now && h.t <= now + 3 * H1);
  const calm = cur.wind == null || U.w(cur.wind) === 0, gust = cur.gust != null && cur.gust >= (cur.wind || 0) + 5 ? U.w(cur.gust) : null;
  // wind over the next 3 hours (forecast); dew point over the next 3 hours (forecast); pressure over the past 3 hours (station)
  const wmax = next.length ? Math.max(...next.map((h) => h.wind || 0)) : null, wmin = next.length ? Math.min(...next.map((h) => h.wind || 0)) : null;
  const wtr = wmax == null || cur.wind == null ? 0 : wmax - cur.wind >= 5 ? 1 : cur.wind - wmin >= 5 && wmax < cur.wind ? -1 : 0;
  const d3 = next.length ? next[next.length - 1].dpt : null, dtr = d3 == null || cur.dpt == null ? 0 : d3 - cur.dpt >= 3 ? 1 : cur.dpt - d3 >= 3 ? -1 : 0;
  const dp = d.obs && d.obs.dp3, ptr = dp == null ? 0 : dp >= 100 ? 1 : dp <= -100 ? -1 : 0;
  const sun = td.sun || {}, tm = d.days[1], rise2 = tm && tm.sun ? tm.sun.rise : null;
  const before = sun.set && now < sun.set, dayLen = sun.rise && sun.set ? sun.set - sun.rise : null;
  // the level word: the strongest of the report now and the next 3 hours of the forecast, wind and gusts (a report without a gust would
  // otherwise call a gusty afternoon light)
  const lvl = windLevel(Math.max(cur.wind || 0, wmax || 0), Math.max(cur.gust || 0, ...next.map((h) => h.gust || 0)));
  const T = [
    // precipitation now (radar or a recent station report) first, the NWS chance for the rest of today under it; otherwise the NWS chance, with
    // the amount only when one is forecast
    pn && pn.kind ? ['pop', 'Precipitation', pn.kind === 'ice' ? 'Ice now' : pn.kind === 'snow' ? 'Snow now' : 'Rain now',
      [...(pn.kind === 'ice' ? ['freezing rain or sleet'] : []), pn.src === 'radar' ? (pn.end ? `ending in about ${pn.end} min` : 'for at least the next 90 min') : `reported at ${pn.station}`, `rest of today: ${td.pop}% chance`], '',
      lvLine(precipSym(0, 0, pn.lv, pn.kind === 'snow'), LEVEL_WORDS.rain[pn.lv])]
    : ['pop', 'Precipitation', `${td.pop}%`, popLine(td), '', popLevel(td)],
    ['wind', 'Wind', cur.wind == null ? '–' : calm ? 'Calm' : `${U.w(cur.wind)} ${U.wu()}${trendIc(wtr, wtr > 0 ? 'increasing' : 'decreasing')}`,
      calm ? '' : `from the ${compass16(cur.wdir)}${gust ? `, gusts ${gust}` : ''}${wtr ? (wtr > 0 ? '; increasing' : '; decreasing') : ''}`, calm ? '' : windDial(cur.wdir), calm ? '' : lvLine(windSym(lvl), LEVEL_WORDS.wind[lvl])],
    ['rh', 'Humidity', cur.rh == null ? '–' : Math.round(cur.rh) + '%', ''],
    ['dpt', 'Dew point', `${deg(cur.dpt)}${trendIc(dtr, dtr > 0 ? 'rising' : 'falling')}`, dtr ? (dtr > 0 ? 'rising, next 3 h' : 'falling, next 3 h') : ''],
    ['pres', 'Pressure', `${cur.pres ? U.pr(cur.pres) : '–'}${trendIc(ptr, ptr > 0 ? 'rising' : 'falling')}`, dp == null ? '' : ptr > 0 ? 'rising, past 3 h' : ptr < 0 ? 'falling, past 3 h' : 'steady, past 3 h'],
    ['vis', 'Visibility', cur.vis != null ? U.vis(cur.vis) : '–', ''],
    ['sky', 'Cloud cover', h0.sky != null ? Math.round(h0.sky) + '%' : '–', ''],
    ['sun', before ? 'Sunset' : 'Sunrise', before ? clock(sun.set) : rise2 ? clock(rise2) : '–',
      dayLen ? `Daylight ${Math.floor(dayLen / H1)} h ${Math.round(dayLen % H1 / 60000)} min` : '', sun.rise && sun.set ? sunArc(sun.rise, sun.set, now) : ''],
  ];
  // the lines that come and go with the weather (the level of rain, snow and wind; the change in dew point and pressure) keep their place when
  // empty, so the tiles, and everything under them, stay where they are when a refresh changes the numbers
  const room = (k, sub, lv) => ((k === 'pop' || k === 'wind') && !lv ? '<div class="lv room" aria-hidden="true"><i>&nbsp;</i></div>' : '')
    + ((k === 'dpt' || k === 'pres') && !sub ? '<span class="room" aria-hidden="true">&nbsp;</span>' : '');
  return T.map(([k, l, v, sub, pic, lv]) => `<div class="tile t-${k}"><small>${tIc(k)}${l}</small><b>${v}</b>${lv || ''}${[].concat(sub || []).filter(Boolean).map((x) => `<span>${x}</span>`).join('')}${room(k, sub, lv)}${pic || ''}</div>`).join('');
}
// the rest of today in one line each for the day and the night, from the timeline's words
// the rest of today's precipitation in the tile: the kind by the same rule as the day's words (the hours' rain, snow and ice, weighted by
// their chances), so that the tile, the headline and the lines say the same thing; the amount, snow in inches where it is mostly snow
function dayKind(td) {
  const { rain = 0, snow = 0, ice = 0 } = td.types || {}, s = rain + snow + ice;
  if (!s) return td.snow >= 0.05 ? 'snow' : 'rain';
  const r = rain / s, n = snow / s, i = ice / s;
  return i >= 0.2 ? 'ice' : r >= 0.2 && n >= 0.2 ? 'mix' : n > r ? 'snow' : 'rain';
}
function popLine(td) {
  const k = dayKind(td), wet = td.qpf >= 0.005 || td.snow >= 0.05;
  if (!wet) return 'chance, rest of today';
  const a = k === 'snow' ? `${U.sn(td.snow)} snow` : k === 'mix' && td.snow >= 0.1 ? `${U.p(td.qpf)}, ${U.sn(td.snow)} snow` : U.p(td.qpf);
  return k === 'mix' && td.snow >= 0.1 ? a : `${a}, rest of today`;
}
function popLevel(td) {
  if (!(td.qpf >= 0.005 || td.snow >= 0.05)) return '';
  const k = dayKind(td);
  if (k === 'snow') return lvLine(precipSym(td.qpf, td.snow, null, true), LEVEL_WORDS.snow[snowLevel(td.snow)]);
  const lv = rainLevel(td.qpf) || 1, w = LEVEL_WORDS.rain[lv];
  return lvLine(precipSym(td.qpf, 0, lv, false), k === 'mix' ? `${w} rain and snow` : k === 'ice' ? `${w} ice` : w);
}
function todaySentence(d) {
  const td = d.days[0]; if (!td) return '';
  const line = (name, w, t, lab) => `<span class="hl2"><b>${name}:</b> ${esc(w)}${t != null ? `, ${lab} ${deg(t)}` : ''}</span>`;
  return (td.hi != null ? line(hourOf(Date.now()) >= 12 ? 'This afternoon' : 'Today', td.word, td.hi, 'high') : '') + (td.night ? line('Tonight', td.night.word, td.lo, 'low') : '');
}
// the next 90 minutes at the place, in 5-minute bars: solid at the place, light within about 10 km; shown only when the radar line is
function renderRainStrip(show) {
  const d = F.data, s = d && d.soon && d.soon.steps, el = $('rainStrip');
  if (!show || !s) { el.hidden = true; el.innerHTML = ''; return; }
  const pn = d.now && d.now.precip, h0 = d.hours.find((h) => !h.past) || d.hours[0];
  const sn = pn && pn.kind ? pn.kind === 'snow' : !!(h0 && snowy(h0));
  const lo = 10, hi = 48, y = (z) => Math.max(0, Math.min(100, (z - lo) / (hi - lo) * 100)), cols = PALETTES[pn && pn.kind === 'ice' ? 'ice' : sn ? 'snow' : S.palette], lv = LEVEL_DBZ[sn ? 'snow' : 'rain'];
  const col = (z) => cols[Math.max(0, Math.min(12, Math.floor((z - 10) / 5)))];
  // the bars follow the timeline's steps (at least the lowest bar where a step is wet, none where it is dry); the height is the reflectivity
  const barZ = (z, wet) => (wet ? Math.max(z ?? -1, RAIN_DBZ - 5) : -1);
  const bar = (z, tag) => z >= RAIN_DBZ - 5 ? `<${tag} style="height:${Math.max(3, y(z))}%;background:${col(z)}"></${tag}>` : '';
  const pts = s.filter((x) => x.minutes >= 0 && x.minutes <= 90), n = pts.length;
  el.innerHTML = `<div class="rs" role="img" aria-label="Radar intensity at this place for the next 90 minutes">`
    + `<div class="rs-y" aria-hidden="true">${[[sn ? lo : RAIN_DBZ, 'Light'], [lv[0], 'Moderate'], [lv[1], 'Heavy']].map(([z, l]) => `<span style="bottom:${y(z)}%">${l}</span>`).join('')}</div>`
    + `<div class="rs-plot">${lv.map((z) => `<b class="gl" style="bottom:${y(z)}%"></b>`).join('')}`
    + pts.map((x) => `<i title="${x.minutes ? '+' + x.minutes + ' min' : 'Now'}">${bar(barZ(x.dbzNear, x.near), 'u')}${bar(barZ(x.dbz, x.here), 's')}</i>`).join('') + '</div>'
    + `<div class="rs-x" aria-hidden="true">${[[0, 'Now'], [30, '30 min'], [60, '60 min'], [90, '90 min']].map(([m, l]) => { const i = pts.findIndex((x) => x.minutes === m); return i < 0 ? '' : `<span style="left:${(i === n - 1 ? 100 : i === 0 ? 0 : (i + 0.5) / n * 100)}%">${l}</span>`; }).join('')}</div></div>`;
  el.hidden = false;
}
function renderNow(d) {
  const h0 = d.hours.find((h) => !h.past) || d.hours[0], o = d.obs, td = d.days[0], n = d.now || {};
  // now, from the timeline: the estimate at the place, with the rest of the nearest recent report (the current hour of the timeline equals it), else the current hour
  const cur = { temp: n.temp, text: n.word, feels: n.feels, wind: n.wind, gust: n.gust, wdir: n.wdir, rh: n.rh, dpt: n.dpt, pres: n.pres, vis: n.vis };
  // precipitation now, and the words for now that follow it, come from the timeline (worker/timeline.js nowAndSoon)
  const pn = n.precip;
  $('now').hidden = $('today').hidden = false;
  $('nowT').innerHTML = deg(cur.temp); $('nowT').classList.add('tc'); $('nowT').style.cssText = tvars(cur.temp);
  $('nowIc').innerHTML = `<use href="#i-${iconFromText(cur.text, h0.day)}"/>`;
  $('nowCond').textContent = cur.text || '';
  const feels = cur.feels != null && cur.temp != null && Math.abs(U.t(cur.feels) - U.t(cur.temp)) >= 3;
  $('nowSub').innerHTML = (feels ? `Feels like <b class="tc" style="${tvars(cur.feels)}">${deg(cur.feels)}</b> &middot; ` : '') + `High <b class="tc" style="${tvars(td.hi)}">${deg(td.hi)}</b> &middot; Low <b class="tc" style="${tvars(td.lo)}">${deg(td.lo)}</b>`;
  const amt = [td.qpf >= 0.005 ? U.p(td.qpf) : '', td.snow >= 0.05 ? `${U.sn(td.snow)} snow` : ''].filter(Boolean).join(', ');
  renderAhead();
  $('heroT').innerHTML = deg(cur.temp); $('heroT').classList.add('tc'); $('heroT').style.cssText = tvars(cur.temp);
  $('heroIc').innerHTML = `<use href="#i-${iconFromText(cur.text, h0.day)}"/>`;
  $('heroCond').textContent = cur.text || '';
  const tb = (f) => `<b class="tc" style="${tvars(f)}">${deg(f)}</b>`;
  $('heroHL').innerHTML = (feels ? `<span>Feels like</span>${tb(cur.feels)}` : '') + `<span>High</span>${tb(td.hi)}<span>Low tonight</span>${tb(td.lo)}`;
  // the card behind the current conditions takes the color of the sky: sun, cloud, rain, storm, snow, fog or night
  const ik = iconFromText(cur.text, h0.day), sn = td.sun || {}, nowT = Date.now();
  const twi = [sn.rise, sn.set].some((t) => t && Math.abs(nowT - t) < 45 * 60e3);   // within 45 minutes of sunrise or sunset
  let sky = { mday: 'cloud', cloud: 'cloud', wind: 'cloud', fog: 'fog', rain: 'rain', drizzle: 'rain', thunder: 'storm', snow: 'snow', mix: 'snow' }[ik];
  if (!sky) sky = twi ? 'dusk' : h0.day ? 'sun' : 'night';
  if (sky === 'cloud' && !h0.day && !twi) sky = 'night';
  $('now').dataset.sky = document.documentElement.dataset.sky = sky;
  $('nowFacts').innerHTML = tiles(d, cur, h0, td, pn);
  $('nowNote').textContent = (n.est != null ? (o ? `Estimated from nearby stations, closest ${o.station}, ${clock(o.t)}.` : 'Estimated from the nearest stations.')
    : o ? `Observed ${clock(o.t)} at ${o.station}.` : d.obsWhy === 'old' ? 'The latest station report is more than 90 minutes old; values are the forecast for this hour.'
    : d.obsWhy === 'elev' ? 'No station nearby at a similar elevation; values are the forecast for this hour.' : d.obsWhy === 'wait' ? 'Values are the forecast for this hour until the station report arrives.' : 'No recent station report nearby; values are the forecast for this hour.') + ` Forecast updated ${clock(d.updated)}.`;
  setHH();
}

// ---- climate: normals and records for today's date, from NOAA's Applied Climate Information System (ACIS) ---------------------
// The station: the nearest NWS threaded record ("<city> area", the city's official record joined across its past sites) within 60 km;
// otherwise, within about 60 km, the station with 50 or more years of daily data and a report in the last 10 days that has the longest
// record, less half a year for each km of distance.
const ACIS = 'https://data.rcc-acis.org/';
async function acis(svc, q, tries = 3) {
  for (let k = 1; ; k++) {
    try {
      const r = await fetch(ACIS + svc, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(q) });
      if (!r.ok) throw new Error('acis ' + r.status); const j = await r.json(); if (j.error) throw new Error(j.error); return j;
    } catch (e) { if (k >= tries) throw e; await new Promise((ok) => setTimeout(ok, 700 * k)); }
  }
}
const isoDay = (k) => { const [m, d, y] = k.split('/'); return `${y}-${m}-${d}`; };   // dayKey (MM/DD/YYYY) to YYYY-MM-DD
const addDays = (iso, n) => new Date(Date.parse(iso + 'T12:00:00Z') + n * 864e5).toISOString().slice(0, 10);
const titleCase = (t) => t.split(' ').map((w) => /\d/.test(w) ? w : w.charAt(0) + w.slice(1).toLowerCase()).join(' ');
let THR = null;
// one request per place and per station and day, however often the forecast is drawn
const CLST = {}, CLIM = {};
function climStation(lat, lon, today) {
  const k = `${lat.toFixed(2)},${lon.toFixed(2)}`;
  return CLST[k] || (CLST[k] = climStation1(lat, lon, today).catch((e) => { delete CLST[k]; throw e; }));
}
async function climStation1(lat, lon, today) {
  const ck = `ww.clst.${lat.toFixed(2)},${lon.toFixed(2)}`, c = store.get(ck);
  if (c) { try { const v = JSON.parse(c); if (Date.now() - v.at < 30 * 864e5) return v.st; } catch (e) {} }
  if (!THR) THR = await (await fetch('/climate/threaded.json')).json();
  let best = null;
  for (const [sid, name, la, lo] of THR) { const k = kmBetween(lat, lon, la, lo); if (k <= 60 && (!best || k < best.km)) best = { sid, name: name + ' area', km: k, thr: true }; }
  if (best) { const m = await acis('StnMeta', { sids: best.sid, meta: 'valid_daterange', elems: 'maxt' }); best.since = +((m.meta[0] || {}).valid_daterange || [[]])[0][0]?.slice(0, 4) || null; }
  else {
    const m = await acis('StnMeta', { bbox: [lon - 0.75, lat - 0.55, lon + 0.75, lat + 0.55].map((x) => x.toFixed(2)).join(','), elems: 'maxt', meta: 'name,sids,ll,valid_daterange' });
    const y0 = +today.slice(0, 4) - 50, fresh = addDays(today, -10);
    for (const x of m.meta) {
      const r = (x.valid_daterange || [])[0]; if (!r || !r[0] || !x.ll || r[0].slice(0, 4) > y0 || r[1] < fresh) continue;
      const k = kmBetween(lat, lon, x.ll[1], x.ll[0]), score = (+today.slice(0, 4) - +r[0].slice(0, 4)) - 0.5 * k; if (k > 60 || (best && score <= best.score)) continue;
      const sid = (x.sids.find((q) => / 2$/.test(q)) || x.sids[0]).split(' ')[0];
      best = { sid, name: titleCase(x.name), km: k, score, since: +r[0].slice(0, 4) };
    }
  }
  store.set(ck, JSON.stringify({ at: Date.now(), st: best }));
  return best;
}
// for each calendar date, the value of every year: [[year, value], ...]; T (trace) counts as 0.001, M (missing) is left out
const yearly = (rows, i) => rows.map((r) => [+r[0], r[i + 1][0]]).filter((x) => x[1] !== 'M' && x[1] != null).map(([y, v]) => [y, v === 'T' ? 0.001 : +v]).filter((x) => isFinite(x[1]));
function extreme(list, hi) {     // the record and its most recent year
  if (!list.length) return null;
  let v = list[0][1]; for (const x of list) if (hi ? x[1] > v : x[1] < v) v = x[1];
  return { v, y: Math.max(...list.filter((x) => x[1] === v).map((x) => x[0])) };
}
async function loadClimate(d) {
  const tk = d.days[0] && d.days[0].k; if (!tk || !S.loc) return;
  const today = isoDay(tk), tomorrow = addDays(today, 1), md = today.slice(5), md2 = tomorrow.slice(5);
  try {
    const st = await climStation(S.loc.lat, S.loc.lon, today); if (!st) { $('clim').hidden = true; almNone(); return; }
    const key = `ww.clim2.${st.sid}.${today}`; let c = null;
    try { c = JSON.parse(sessionStorage.getItem(key)); } catch (e) {}
    if (!c) c = await (CLIM[key] || (CLIM[key] = (async () => {
      const g = (m) => ({ groupby: ['year', m, m] });
      const season = today.slice(5) >= '07-01' ? today.slice(0, 4) + '-07-01' : (+today.slice(0, 4) - 1) + '-07-01';
      const [rec, nor] = await Promise.all([
        acis('StnData', { sid: st.sid, sdate: 'por', edate: addDays(today, -1), elems: [{ name: 'maxt', ...g(md) }, { name: 'mint', ...g(md) }, { name: 'pcpn', ...g(md) }, { name: 'snow', ...g(md) }, { name: 'mint', ...g(md2) }, { name: 'maxt', ...g(md2) }, { name: 'snwd', ...g(md) }] }),
        acis('StnData', { sid: st.sid, sdate: season, edate: today, elems: [{ name: 'pcpn' }, { name: 'snow' }, { name: 'pcpn', normal: '1' }, { name: 'snow', normal: '1' }, { name: 'maxt', normal: '1' }, { name: 'mint', normal: '1' }] }),
      ]);
      const R = rec.data || [], N = nor.data || [], last = N[N.length - 1] || [];
      const hiY = yearly(R, 0), loY = yearly(R, 1), loY2 = yearly(R, 4);
      // month and season to date: through the last day with a report, against the normals for the same days
      const num = (v) => v === 'T' ? 0.001 : +v, upto = (i) => { let k = N.length - 1; while (k >= 0 && (N[k][i] === 'M' || N[k][i] == null)) k--; return k; };
      const sumTo = (i, from, to) => { let s = 0, miss = 0; for (let k = from; k <= to; k++) { const v = N[k][i]; if (v === 'M' || v == null) miss++; else s += num(v); } return { s, miss, n: to - from + 1 }; };
      const m0 = N.findIndex((r) => r[0].slice(0, 7) === today.slice(0, 7)), pk = upto(1), sk = upto(2);
      const mtd = m0 >= 0 && pk >= m0 ? { obs: sumTo(1, m0, pk), nor: sumTo(3, m0, pk).s, through: N[pk][0] } : null;
      const std = sk >= 0 ? { obs: sumTo(2, 0, sk), nor: sumTo(4, 0, sk).s, through: N[sk][0] } : null;
      const c = { st, years: hiY.length, first: Math.min(...hiY.map((x) => x[0])),
        nHi: +last[5], nLo: +last[6], recHi: extreme(hiY, true), recLo: extreme(loY, false), coldHi: extreme(hiY, false), warmLo: extreme(loY, true),
        wetP: extreme(yearly(R, 2), true), snowP: extreme(yearly(R, 3), true), recLo2: extreme(loY2, false), warmLo2: extreme(loY2, true), recHi2: extreme(yearly(R, 5), true), snwdP: extreme(yearly(R, 6), true),
        hiY, loY2, mtd, std };
      try { sessionStorage.setItem(key, JSON.stringify(c)); } catch (e) {}
      return c;
    })().finally(() => { delete CLIM[key]; })));
    if (F.data !== d) return;
    renderClimate(d, c);
  } catch (e) { $('clim').hidden = true; }
}
// ---- the Almanac: the week, the month and the year so far against normal, with ranks and streaks ------------------------------
// One request for every day from July 1 of last year to 6 days ahead (observations and the 1991-2020 normals), and one for this month
// and this year so far in every year on record (the ranks). Most stations report once a day, so "so far" runs through yesterday.
const ALMSRC = {};
function almSrc(o) {
  Object.assign(ALMSRC, o); const a = ALMSRC; if (!a.name) return;
  const dist = a.km == null ? '' : S.units === 'si' ? `, ${Math.round(a.km)} km away` : `, ${Math.round(a.km / 1.609)} mi away`;
  $('almSrc').querySelector('summary').textContent = `${a.name} weather station${a.first ? `, records since ${a.first}` : ''}`;
  $('almSrc').querySelector('ul').innerHTML = `<li>Records, daily observations and 1991 to 2020 normals come from NOAA's Applied Climate Information System, for the long-term station nearest this place${dist}.</li>`
    + `<li>Most of these stations report once a day, so the figures run through ${a.thr ? shortDate(a.thr) : 'yesterday'}. Rankings compare against every year with nearly complete records at this station.</li>`;
  $('almSrc').hidden = false;
}
function almNone() { $('almSrc').hidden = true; $('almMsg').hidden = false; $('almMsg').textContent = 'No long-term weather station with daily records near this place.'; for (const id of ['alWeek', 'alMonth', 'alYear', 'alStreak']) $(id).hidden = true; }
const ddeg = (x) => Math.round(S.units === 'si' ? x / 1.8 : x);      // a temperature difference
const signed = (x, what = '') => { const v = ddeg(x); return v === 0 ? `at normal${what}` : `${Math.abs(v)}&deg; ${v > 0 ? 'above' : 'below'} normal${what}`; };
const ord = (n) => n + (n % 100 >= 11 && n % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th');
const shortDate = (iso) => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
let ALM = { key: null, busy: null };
async function loadAlmanac(d) {
  const tk = d.days[0] && d.days[0].k; if (!tk || !S.loc) return;
  const today = isoDay(tk), ref = addDays(today, -1);
  try {
    const st = await climStation(S.loc.lat, S.loc.lon, today); if (!st) { almNone(); return; }
    $('almMsg').hidden = true;
    const key = `ww.alm.${st.sid}.${today}`;
    let a = null; try { a = JSON.parse(sessionStorage.getItem(key)); } catch (e) {}
    if (!a) {
      if (ALM.key === key && ALM.busy) a = await ALM.busy;
      else {
        const dom = +ref.slice(8), doy = Math.round((Date.parse(ref) - Date.parse(ref.slice(0, 4) + '-01-01')) / 864e5) + 1;
        const mm = Math.max(1, Math.floor(dom / 10)), ym = Math.max(3, Math.floor(doy / 10));
        ALM.key = key; ALM.busy = Promise.all([
          acis('StnData', { sid: st.sid, sdate: (+ref.slice(0, 4) - 1) + '-07-01', edate: addDays(today, 6), elems: [{ name: 'maxt' }, { name: 'mint' }, { name: 'pcpn' }, { name: 'snow' },
            { name: 'maxt', normal: '1' }, { name: 'mint', normal: '1' }, { name: 'pcpn', normal: '1' }, { name: 'snow', normal: '1' }] }),
          acis('StnData', { sid: st.sid, sdate: '1850-' + ref.slice(5), edate: ref, elems: [
            { name: 'avgt', interval: [1, 0, 0], duration: 'mtd', reduce: 'mean', maxmissing: mm }, { name: 'pcpn', interval: [1, 0, 0], duration: 'mtd', reduce: 'sum', maxmissing: mm },
            { name: 'avgt', interval: [1, 0, 0], duration: 'ytd', reduce: 'mean', maxmissing: ym }, { name: 'pcpn', interval: [1, 0, 0], duration: 'ytd', reduce: 'sum', maxmissing: ym }] }),
        ]).then(([D, R]) => ({ st, ref, days: (D.data || []).map((r) => r.map((v, i) => i === 0 ? v : v === 'M' || v == null ? null : v === 'T' ? 0.001 : +v)),
          ranks: (R.data || []).map((r) => [+r[0].slice(0, 4), ...r.slice(1).map((v) => v === 'M' || v == null ? null : +v)]) }));
        a = await ALM.busy; ALM.busy = null;
      }
      try { sessionStorage.setItem(key, JSON.stringify(a)); } catch (e) {}
    }
    if (F.data !== d) return;
    renderAlmanac(d, a);
  } catch (e) { ALM.busy = null; $('almMsg').hidden = false; $('almMsg').textContent = 'The climate records could not be loaded right now.'; }
}
// a rank among the years on record: 1 = highest; shown when it is in the top or bottom ten
function rankLine(list, i, yr, hiWord, loWord) {
  const v = list.filter((r) => r[i] != null), me = v.find((r) => r[0] === yr); if (!me || v.length < 30) return '';
  const hi = 1 + v.filter((r) => r[i] > me[i]).length, lo = 1 + v.filter((r) => r[i] < me[i]).length, ties = v.filter((r) => r[i] === me[i]).length - 1;
  if (ties > 2) return '';                                   // a value shared by many years (often no precipitation at all) is no ranking
  const tie = ties ? 'Tied for ' : '', say = (n, w) => `${tie}${n === 1 ? (tie ? '' : '') + w : ord(n) + ' ' + w} of ${v.length} years on record`;
  const line = hi <= 10 ? say(hi, hiWord) : lo <= 10 ? say(lo, loWord) : '';
  return line && !tie ? line[0].toUpperCase() + line.slice(1) : line;
}
// highs and lows per day as bars against the normal range (gray band); forecast days lighter
function rangeChart(cols) {
  const vals = cols.flatMap((c) => [c.hi, c.lo, c.nhi, c.nlo]).filter((v) => v != null); if (!vals.length) return '';
  const lo = Math.min(...vals) - 3, hi = Math.max(...vals) + 3, P = (v) => ((v - lo) / (hi - lo) * 100).toFixed(1), nums = cols.length <= 16;
  return `<div class="rc${nums ? '' : ' dense'}" style="grid-template-columns:repeat(${cols.length},minmax(0,1fr))">` + cols.map((c) => {
    const band = c.nhi != null && c.nlo != null ? `<i style="bottom:${P(c.nlo)}%;height:${(P(c.nhi) - P(c.nlo)).toFixed(1)}%"></i>` : '';
    const bar = c.hi != null && c.lo != null ? `<b style="bottom:${P(c.lo)}%;height:${Math.max(1.5, P(c.hi) - P(c.lo)).toFixed(1)}%;background:linear-gradient(0deg,${tcolor(c.lo)},${tcolor(c.hi)})"></b>`
      + (nums ? `<em class="tc" style="bottom:calc(${P(c.hi)}% + 2px);${tvars(c.hi)}">${U.t(c.hi)}</em><em class="tc lo" style="top:calc(${(100 - P(c.lo)).toFixed(1)}% + 2px);${tvars(c.lo)}">${U.t(c.lo)}</em>` : '') : '';
    const tip = `${c.title}: ${c.hi != null ? `high ${deg(c.hi)}, low ${deg(c.lo)}` : 'no report'}${c.nhi != null ? `; normal ${deg(c.nhi)} and ${deg(c.nlo)}` : ''}${c.fc ? ' (forecast)' : ''}`;
    return `<div class="rc-c${c.fc ? ' fc' : ''}${c.now ? ' now' : ''}" title="${tip.replace(/&deg;/g, '°')}"><div class="rc-p">${band}${bar}</div><small>${c.sl ? `<span class="ll">${c.lab}</span><span class="sl">${c.sl}</span>` : c.lab || '&nbsp;'}</small></div>`;
  }).join('') + '</div>';
}
function renderAlmanac(d, a) {
  const rows = a.days.map((r) => ({ date: r[0], hi: r[1], lo: r[2], p: r[3], sn: r[4], nhi: r[5], nlo: r[6], np: r[7], nsn: r[8] }));
  const by = Object.fromEntries(rows.map((r) => [r.date, r])), ref = a.ref, today = addDays(ref, 1), yr = +ref.slice(0, 4);
  const past = rows.filter((r) => r.date <= ref), has = (r) => r.hi != null && r.lo != null;
  let end = past.length - 1; while (end >= 0 && !has(past[end]) && past[end].p == null) end--;
  if (end < 0) { almNone(); return; }
  const through = past[end].date, thr = `through ${shortDate(through)}`;
  const tile = (label, val, sub, ic = '') => `<div><small>${ic}${label}</small><b>${val}</b>${sub ? `<span>${sub}</span>` : ''}</div>`;
  const avg = (r) => (r.hi + r.lo) / 2, navg = (r) => (r.nhi + r.nlo) / 2;
  const tsum = (list) => { const t = list.filter(has); return t.length ? { n: t.length, a: t.reduce((s, r) => s + avg(r), 0) / t.length, na: t.reduce((s, r) => s + navg(r), 0) / t.length } : null; };
  const psum = (list, k = 'p', nk = 'np') => { const t = list.filter((r) => r[k] != null); return { n: t.length, of: list.length, s: t.reduce((s, r) => s + r[k], 0), ns: list.reduce((s, r) => s + (r[nk] || 0), 0) }; };
  const ok = (x) => x && x.n >= x.of * 0.9;
  const ext = (list, k, max) => { const t = list.filter((r) => r[k] != null); if (!t.length) return null; return t.reduce((b, r) => (max ? r[k] > b[k] : r[k] < b[k]) ? r : b); };
  const info = (id, text) => `<button class="infob" type="button" data-pop="${id}" aria-expanded="false" aria-controls="${id}" aria-label="About this chart">i</button></span></div><div id="${id}" class="pop" hidden><p>${text}</p></div>`;
  const CH = 'Bars: the low to the high of each day; lighter bars are the forecast. Gray band: the normal range for the date (1991 to 2020).';
  // the week: the past 7 days as observed and the next 7 from the forecast
  const fcBy = Object.fromEntries(d.days.map((x) => [isoDay(x.k), x]));
  const wk = []; for (let k = -7; k <= 6; k++) { const dt = addDays(today, k), r = by[dt] || {}, f = k >= 0 ? fcBy[dt] : null;
    wk.push({ title: shortDate(dt), lab: k === 0 ? 'Today' : new Date(dt + 'T12:00:00Z').toLocaleDateString('en-US', { weekday: 'short', timeZone: 'UTC' }), sl: k === 0 ? 'Now' : new Date(dt + 'T12:00:00Z').toLocaleDateString('en-US', { weekday: 'narrow', timeZone: 'UTC' }), hi: f ? f.hi : r.hi, lo: f ? f.lo : r.lo, nhi: r.nhi, nlo: r.nlo, fc: !!f, now: k === 0 }); }
  const pw = rows.filter((r) => r.date > addDays(ref, -7) && r.date <= ref), pT = tsum(pw), pP = psum(pw);
  const nf = wk.filter((c) => c.fc && c.hi != null && c.lo != null && c.nhi != null), nT = nf.length ? nf.reduce((s, c) => s + (c.hi + c.lo) / 2 - (c.nhi + c.nlo) / 2, 0) / nf.length : null;
  const wT = [];
  if (pT && pT.n >= 5) wT.push(tile('Past 7 days', `${deg(pT.a)} average`, signed(pT.a - pT.na)));
  if (ok(pP)) wT.push(tile('Past 7 days, precipitation', amtIn(pP.s), `normal ${amtIn(pP.ns)}`));
  const wh = ext(pw, 'hi', true); if (wh) wT.push(tile('Warmest day', deg(wh.hi), shortDate(wh.date)));
  if (nT != null) wT.push(tile('Next 7 days', signed(nT), 'forecast, on average'));
  $('alWeek').innerHTML = `<div class="nexthead"><span class="nh"><h2>This week records</h2>${info('infoAW', CH)}${rangeChart(wk)}<div class="cgrid">${wT.join('')}</div>`;
  $('alWeek').hidden = false;
  // the month: the month of yesterday, so far
  const mk = ref.slice(0, 7), mName = new Date(ref + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'long', timeZone: 'UTC' });
  const mRows = rows.filter((r) => r.date.slice(0, 7) === mk && r.date <= ref);
  const mDays = []; { let dt = mk + '-01'; while (dt.slice(0, 7) === mk) { const r = by[dt] || {}, f = dt >= today ? fcBy[dt] : null;
    const dn = +dt.slice(8), td = dt.slice(0, 7) === today.slice(0, 7) ? +today.slice(8) : 0;
    mDays.push({ title: shortDate(dt), lab: dn === td || (dn % 7 === 1 && Math.abs(dn - td) > 2) ? dn : '', hi: f ? f.hi : dt <= ref ? r.hi : null, lo: f ? f.lo : dt <= ref ? r.lo : null, nhi: r.nhi, nlo: r.nlo, fc: !!f, now: dt === today }); dt = addDays(dt, 1); } }
  const mT = tsum(mRows), mP = psum(mRows), mS = psum(mRows, 'sn', 'nsn'), mt = [];
  if (mT && mT.n >= Math.max(1, mRows.length * 0.9)) { const rk = mRows.length >= 7 ? rankLine(a.ranks, 1, yr, 'warmest', 'coldest') : ''; mt.push(tile('Average temperature', deg(mT.a), signed(mT.a - mT.na) + (rk ? `<br>${rk}` : ''))); }
  if (ok(mP)) { const rk = mRows.length >= 7 ? rankLine(a.ranks, 2, yr, 'wettest', 'driest') : ''; mt.push(tile('Precipitation', amtIn(mP.s), `normal ${amtIn(mP.ns)}` + (rk ? `<br>${rk}` : ''))); }
  if (ok(mS) && (mS.s >= 0.05 || mS.ns >= 0.1)) mt.push(tile('Snowfall', snowIn(mS.s), `normal ${snowIn(mS.ns)}`));
  const mh = ext(mRows, 'hi', true), ml = ext(mRows, 'lo', false);
  if (mh) mt.push(tile('Warmest day', deg(mh.hi), shortDate(mh.date)));
  if (ml) mt.push(tile('Coldest night', deg(ml.lo), shortDate(ml.date)));
  $('alMonth').innerHTML = `<div class="nexthead"><span class="nh"><h2>${mName} so far</h2>${info('infoAM', CH)}${rangeChart(mDays)}<div class="cgrid">${mt.join('')}</div>`;
  $('alMonth').hidden = !mRows.length;
  // the year so far, and the snow season from July 1
  const yRows = rows.filter((r) => r.date.slice(0, 4) === String(yr) && r.date <= ref), yT = tsum(yRows), yP = psum(yRows), yt = [];
  if (yT && yT.n >= yRows.length * 0.9) { const rk = rankLine(a.ranks, 3, yr, 'warmest', 'coldest'); yt.push(tile('Average temperature', deg(yT.a), signed(yT.a - yT.na) + (rk ? `<br>${rk}` : ''))); }
  if (ok(yP)) { const rk = rankLine(a.ranks, 4, yr, 'wettest', 'driest'); yt.push(tile('Precipitation', amtIn(yP.s), `normal ${amtIn(yP.ns)}` + (rk ? `<br>${rk}` : ''))); }
  const sStart = (+ref.slice(5, 7) >= 7 ? yr : yr - 1) + '-07-01', sRows = rows.filter((r) => r.date >= sStart && r.date <= ref), sS = psum(sRows, 'sn', 'nsn');
  if (ok(sS) && (sS.s >= 0.05 || sS.ns >= 0.1)) yt.push(tile('Snow this season', snowIn(sS.s), `normal ${snowIn(sS.ns)}, since July 1`));
  const yh = ext(yRows, 'hi', true), yl = ext(yRows, 'lo', false);
  if (yh) yt.push(tile('Warmest day', deg(yh.hi), shortDate(yh.date)));
  if (yl) yt.push(tile('Coldest night', deg(yl.lo), shortDate(yl.date)));
  const hot = yRows.filter((r) => r.hi != null && r.hi >= 90).length, frz = yRows.filter((r) => r.lo != null && r.lo <= 32).length;
  if (yT) { yt.push(tile(`Days at ${deg(90)} or above`, String(hot), '')); yt.push(tile(`Nights at ${deg(32)} or below`, String(frz), '')); }
  const spring = yRows.filter((r) => r.date.slice(5) < '07-01' && r.lo != null && r.lo <= 32).pop(), fall = yRows.find((r) => r.date.slice(5) >= '07-01' && r.lo != null && r.lo <= 32);
  if (spring) yt.push(tile('Last spring freeze', shortDate(spring.date), `low ${deg(spring.lo)}`));
  if (spring || fall) yt.push(tile('First fall freeze', fall ? shortDate(fall.date) : 'not yet', fall ? `low ${deg(fall.lo)}` : ''));
  $('alYear').innerHTML = `<h2>${yr} so far</h2><div class="cgrid">${yt.join('')}</div>`;
  $('alYear').hidden = !yt.length;
  // streaks, ending on the last day with a report
  const streak = (test) => { let n = 0, k = end; while (k >= 0 && test(past[k])) { n++; k--; } return { n, before: k >= 0 ? past[k] : null }; };
  const st = [];
  const dry = streak((r) => r.p != null && r.p < 0.01), wet = streak((r) => r.p != null && r.p >= 0.01);
  const lastP = wet.n ? past[end] : dry.before && dry.before.p != null ? dry.before : null;
  if (dry.n >= 2) st.push(tile('Dry days in a row', String(dry.n), lastP ? `last measurable precipitation ${shortDate(lastP.date)}, ${amtIn(lastP.p)}` : ''));
  else if (wet.n >= 2) st.push(tile('Days with precipitation in a row', String(wet.n), `${amtIn(past.slice(end - wet.n + 1, end + 1).reduce((s, r) => s + r.p, 0))} total`));
  else if (lastP) st.push(tile('Last measurable precipitation', shortDate(lastP.date), amtIn(lastP.p)));
  const sgn = (r) => has(r) && r.nhi != null ? Math.sign(avg(r) - navg(r)) : null, s0 = sgn(past[end]);
  if (s0) { const w = streak((r) => sgn(r) === s0); if (w.n >= 2) st.push(tile(`Days ${s0 > 0 ? 'warmer' : 'colder'} than normal in a row`, String(w.n), '')); }
  const fz = streak((r) => r.lo != null && r.lo <= 32); if (fz.n >= 2) st.push(tile(`Nights at ${deg(32)} or below in a row`, String(fz.n), ''));
  const h9 = streak((r) => r.hi != null && r.hi >= 90); if (h9.n >= 2) st.push(tile(`Days at ${deg(90)} or above in a row`, String(h9.n), ''));
  $('alStreak').innerHTML = `<h2>Streaks</h2><div class="cgrid">${st.join('')}</div>`;
  $('alStreak').hidden = !st.length;
  almSrc({ thr: through });
}
const dateName = (iso) => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'long', day: 'numeric', timeZone: 'UTC' });
const amtIn = (v) => v <= 0 ? (S.units === 'si' ? '0 mm' : '0 in') : v < 0.005 ? 'trace' : U.p(v);
const snowIn = (v) => v <= 0 ? (S.units === 'si' ? '0 cm' : '0 in') : v < 0.05 ? 'trace' : U.sn(v);
function renderClimate(d, c) {
  const td = d.days[0], today = isoDay(td.k), nm = dateName(today), nm2 = dateName(addDays(today, 1)), yr = +today.slice(0, 4);
  if (!c.recHi || !c.years || c.years < 30) { $('clim').hidden = true; $('recFlag').hidden = true; return; }
  const tc = (f) => `<b class="tc" style="${tvars(f)}">${deg(f)}</b>`, Y = (r) => `in ${r.y}`;
  const diff = td.hi != null && isFinite(c.nHi) ? U.t(td.hi) - U.t(c.nHi) : null;
  // a sentence when the forecast high would be the warmest for the date in 10 or more years, or tonight's low the coldest
  let lead = '';
  if (td.hi != null) { const prev = c.hiY.filter((x) => x[0] < yr && x[1] >= td.hi).map((x) => x[0]); const y = prev.length ? Math.max(...prev) : null;
    if (y && yr - y >= 10) lead = `A high of ${deg(td.hi)} would be the warmest ${nm} since ${y}.`; }
  if (!lead && td.lo != null) { const prev = c.loY2.filter((x) => x[0] < yr && x[1] <= td.lo).map((x) => x[0]); const y = prev.length ? Math.max(...prev) : null;
    if (y && yr - y >= 10) lead = `A low of ${deg(td.lo)} tonight would be the coldest ${nm2} morning since ${y}.`; }
  // temperatures: two thermometers on one scale, the day's highs and its lows over the years, from the lowest to the highest,
  // with the normal marked, and today's forecast high on the highs
  const smin = Math.min(c.recLo.v, td.lo ?? c.recLo.v) - 2, smax = Math.max(c.recHi.v, td.hi ?? c.recHi.v) + 2, P = (v) => (v - smin) / (smax - smin) * 100;
  const at = (v) => { const x = P(v); return `left:${x.toFixed(1)}%;transform:translateX(${x < 7 ? 0 : x > 93 ? -100 : -50}%)`; };
  const TH = '<svg class="cic" viewBox="0 0 24 24" aria-hidden="true"><path d="M10 13.5V5.5a2 2 0 0 1 4 0v8a4 4 0 1 1-4 0z"/><path d="M12 9v6.5"/></svg>';
  const therm = (label, col, sub, lo, hi, nv, loWord, hiWord, mark) => {
    const far = Math.min(Math.abs(P(nv) - P(lo.v)), Math.abs(P(hi.v) - P(nv))) >= 11;
    return `<div class="th" style="--cc:${col}"><div class="th-l">${TH}<b>${label}</b><span>${sub}</span></div><div class="th-t">`
      + `<div class="th-top">${mark ? `<span class="tc" style="${at(mark.v)};${tvars(mark.v)}">${mark.label} ${deg(mark.v)}</span>` : ''}</div>`
      + `<div class="th-tube"><i style="left:${P(lo.v).toFixed(1)}%;right:${(100 - P(hi.v)).toFixed(1)}%;background:linear-gradient(90deg,${tcolor(lo.v)},${tcolor(hi.v)})"></i>`
      + `<em style="left:${P(nv).toFixed(1)}%" title="Normal ${deg(nv)}"></em>${mark ? `<b style="left:${P(mark.v).toFixed(1)}%;background:${tcolor(mark.v)}"></b>` : ''}</div>`
      + `<div class="th-lbl"><span style="${at(lo.v)}">${tc(lo.v)}<small>${loWord}${lo.y}</small></span>`
      + (far ? `<span class="nm" style="${at(nv)}">${deg(nv)}<small>normal</small></span>` : '')
      + `<span style="${at(hi.v)}">${tc(hi.v)}<small>${hiWord}${hi.y}</small></span></div></div></div>`;
  };
  const above = diff == null ? '' : diff === 0 ? '<br>today at normal' : `<br>today ${Math.abs(diff)}&deg; ${diff > 0 ? 'above' : 'below'}`;
  const temps = therm('Highs', '#e0592a', `normal ${deg(c.nHi)}${above}`, c.coldHi, c.recHi, c.nHi, 'lowest, ', 'record, ', td.hi != null ? { v: td.hi, label: 'Today' } : null)
    + therm('Lows', '#2d6fd6', `normal ${deg(c.nLo)}`, c.recLo, c.warmLo, c.nLo, 'record, ', 'highest, ', null);
  // precipitation: the records for the date, the month so far and the season's snow
  const DROP = '<svg class="cic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.5s5.5 6.4 5.5 10.2a5.5 5.5 0 0 1-11 0C6.5 9.9 12 3.5 12 3.5z"/></svg>';
  const FLAKE = '<svg class="cic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v18M4.2 7.5l15.6 9M4.2 16.5l15.6-9M9.5 4.5L12 6.5l2.5-2M9.5 19.5L12 17.5l2.5 2"/></svg>';
  const SNOWD = '<svg class="cic" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 19.5h18M5 16.5c2-1.5 4-1.5 7 0s5 1.5 7 0M12 3v8M8.5 5l7 4M8.5 9l7-4"/></svg>';
  const tile = (ic, col, label, val, sub) => `<div style="--cc:${col}"><small>${ic}${label}</small><b>${val}</b>${sub ? `<span>${sub}</span>` : ''}</div>`;
  const cells = [];
  if (c.wetP && c.wetP.v >= 0.01) cells.push(tile(DROP, 'var(--rain)', 'Most precipitation', amtIn(c.wetP.v), `record, ${c.wetP.y}`));
  if (c.snowP && c.snowP.v >= 0.1) cells.push(tile(FLAKE, 'var(--snow)', 'Most snow', U.sn(c.snowP.v), `record, ${c.snowP.y}`));
  if (c.snwdP && c.snwdP.v >= 1) cells.push(tile(SNOWD, 'var(--snow)', 'Deepest snow on the ground', U.sn(c.snwdP.v), `record, ${c.snwdP.y}`));
  $('clim').innerHTML = `<h2>${nm} records</h2>${lead ? `<p class="since">${lead}</p>` : ''}<div class="therm">${temps}</div>`
    + (cells.length ? `<div class="cgrid">${cells.join('')}</div>` : '');
  almSrc({ name: c.st.name, first: c.first, km: c.st.km });
  $('clim').hidden = false;
  // the flag at the top of Today: a forecast within 3 degrees of a record, or near a record amount
  const near = [];
  if (td.hi != null && td.hi >= c.recHi.v - 3) near.push(['#e0592a', td.hi > c.recHi.v ? `Record high possible: forecast ${deg(td.hi)}, record ${deg(c.recHi.v)} (${c.recHi.y})` : `Near-record warmth: forecast high ${deg(td.hi)}, record ${deg(c.recHi.v)} (${c.recHi.y})`]);
  if (td.lo != null && c.recLo2 && td.lo <= c.recLo2.v + 3) near.push(['#2d6fd6', td.lo < c.recLo2.v ? `Record low possible tonight: forecast ${deg(td.lo)}, record ${deg(c.recLo2.v)} (${c.recLo2.y})` : `Near-record cold tonight: forecast low ${deg(td.lo)}, record ${deg(c.recLo2.v)} (${c.recLo2.y})`]);
  if (td.lo != null && c.warmLo2 && td.lo >= c.warmLo2.v - 2) near.push(['#e0592a', `Near-record warm night: forecast low ${deg(td.lo)}, record warmest ${deg(c.warmLo2.v)} (${c.warmLo2.y})`]);
  if (td.qpf >= 0.5 && c.wetP && c.wetP.v >= 0.25 && td.qpf >= c.wetP.v * 0.8) near.push(['#2f7fd6', `Near-record rain: forecast ${U.p(td.qpf)}, record ${U.p(c.wetP.v)} (${c.wetP.y})`]);
  if (td.snow >= 1 && c.snowP && c.snowP.v >= 0.5 && td.snow >= c.snowP.v * 0.8) near.push(['#6f7fe0', `Near-record snow: forecast ${U.sn(td.snow)}, record ${U.sn(c.snowP.v)} (${c.snowP.y})`]);
  const f = near[0], el = $('recFlag'); el.hidden = !f;
  if (f) { el.style.setProperty('--rc', f[0]); el.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.8l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 16.8l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" fill="currentColor"/></svg>${f[1]}`; }
}

// The hours: one strip from now to the end of the week, with day chips above it and the details of the day in view below it.
// The week: the days side by side for comparison; a tap on a day moves the strip to 6 AM that day.
const COL = 48, PAD = 16;
const windArrow = (dg) => dg == null ? '' : `<svg viewBox="-7 -7 14 14" aria-hidden="true"><path d="M0,-6 L4.5,5 L0,2.5 L-4.5,5Z" transform="rotate(${(dg + 180) % 360})" fill="currentColor"/></svg>`;
const hzSpan = (z) => { const f = (t) => fmt(t, { weekday: 'short', hour: 'numeric' }); return z.a <= Date.now() ? `until ${f(z.b)}` : `${f(z.a)} to ${f(z.b)}`; };
function renderWeek(d) {
  const days = d.days, n = days.length, el = $('weekgrid');
  $('weekcard').hidden = $('hourscard').hidden = !n; if (!n) return;
  if (!S.day || !days.some((x) => x.k === S.day)) S.day = days[0].k;
  const g = `style="grid-template-columns:repeat(${n},minmax(0,1fr))"`;
  const wlo = Math.min(...days.map((x) => x.lo ?? x.hi)), whi = Math.max(...days.map((x) => x.hi ?? x.lo)), wsp = Math.max(1, whi - wlo), wp = (v) => ((v - wlo) / wsp * 100).toFixed(1);
  const wbar = (x) => x.hi == null || x.lo == null ? '' : `<span class="wbar" aria-hidden="true"><i style="left:${wp(x.lo)}%;right:${(100 - wp(x.hi)).toFixed(1)}%;background:linear-gradient(90deg,${tcolor(x.lo)},${tcolor(x.hi)})"></i></span>`;
  const head = days.map((x) => `<button class="wd" type="button" data-k="${x.k}" aria-pressed="${x.k === S.day}" aria-label="${x.long}, ${x.date}">`
    + `<span class="wn">${x.name}</span><span class="wdt">${x.date}</span>${icon(x.ic)}<span class="wtx">${esc(x.word)}</span>`
    + `<span class="whi tc" style="${tvars(x.hi)}">${deg(x.hi)}</span>${wbar(x)}<span class="wlo tc" style="${tvars(x.lo)}">${deg(x.lo)}</span></button>`).join('');
  const hz = days.map((x) => { const z = x.hz[0]; return `<div>${z ? `<span class="hzb" style="--a:${hzColor(z.sig, z.name)}" title="${esc(x.hz.map((q) => q.name).join(', '))}"><i></i><em>${esc(z.name)}${x.hz.length > 1 ? ` and ${x.hz.length - 1} more` : ''}</em></span>` : ''}</div>`; }).join('');
  const pr = days.map((x) => {
    const amt = x.snow >= 0.05 ? `${U.sn(x.snow)} snow` : x.qpf >= 0.005 ? U.p(x.qpf) : '';
    return `<div>${precipSym(x.qpf, x.snow)}<span class="${x.pop >= 30 ? 'rain' : 'dry'}">${x.pop}%</span><small>${amt || '&nbsp;'}</small></div>`;
  }).join('');
  const wind = days.map((x) => `<div>${windSym(windLevel(x.wind, x.gust))}<em class="wlv">${LEVEL_WORDS.wind[windLevel(x.wind, x.gust)]}</em><small class="wdl">${x.wdir != null ? compass16(x.wdir) + ' ' : ''}<span class="wmin">${U.w(x.windMin)}&ndash;</span>${U.w(x.wind)}</small>`
    + `<small>${x.gust >= x.wind + 5 ? '<span class="gw">gusts </span>' + U.w(x.gust) : '&nbsp;'}</small></div>`).join('');
  // watches, warnings and advisories above the days they cover, with a band under the names over the hours they cover (the same time
  // scale as the chart: each day an equal width)
  const pct = (t) => { const i = Math.max(0, Math.min(n - 1, days.findIndex((dd) => t >= dd.t0 && t < dd.t1))), dd = days[i]; return (i + Math.max(0, Math.min(1, (t - dd.t0) / (dd.t1 - dd.t0)))) / n * 100; };
  const band = d.hz.map((z) => { const a = Math.max(z.a, days[0].t0), b = Math.min(z.b, days[n - 1].t1); if (b <= a) return '';
    return `<i style="left:${pct(a).toFixed(2)}%;width:${Math.max(0.4, pct(b - 1) - pct(a)).toFixed(2)}%;background:${hzColor(z.sig, z.name)}" title="${esc(z.name)}, ${esc(hzSpan(z))}"></i>`; }).join('');
  el.innerHTML = (days.some((x) => x.hz.length) ? `<div class="wgrid wrow whz" ${g}>${hz}</div><div class="hzband" aria-hidden="true">${band}</div>` : '')
    + `<div class="wgrid" ${g}>${head}</div>`
    + `<svg class="wchart" id="wchart" role="img" aria-label="Temperature and chance of precipitation through the week"></svg>`
    + `<div class="wcap">Precipitation</div><div class="wgrid wrow" ${g}>${pr}</div>`
    + `<div class="wcap">Wind (${U.wu()})</div><div class="wgrid wrow" ${g}>${wind}</div>`;
  el.querySelectorAll('.wd').forEach((b) => b.onclick = () => goDay(b.dataset.k));
  $('chips').innerHTML = days.map((x) => { const z = x.hz[0];
    return `<button class="chip" type="button" data-k="${x.k}" aria-pressed="${x.k === S.day}">${x.k === days[0].k ? 'Today' : `${x.name} ${fmt(x.t0 + 12 * H1, { day: 'numeric' })}`}`
      + `${z ? `<i style="--a:${hzColor(z.sig, z.name)}" title="${esc(z.name)}"></i>` : ''}</button>`; }).join('');
  $('chips').querySelectorAll('.chip').forEach((b) => b.onclick = () => jumpTo(b.dataset.k));
  drawWeekChart(d);
  renderStrip(d);
  renderWeekRows(d);
}
function renderWeekRows(d) {
  if (!WEEK_ROWS) return;
  const days = d.days; $('weekrows').hidden = !days.length; if (!days.length) return;
  const tmin = Math.min(...days.map((x) => x.lo ?? x.hi)), tmax = Math.max(...days.map((x) => x.hi ?? x.lo)), span = Math.max(1, tmax - tmin);
  const pos = (t) => (t - tmin) / span * 100, cur = d.obs ? d.obs.temp : null;
  $('wrows').innerHTML = `<div class="wscale" aria-hidden="true"><span>Day</span><span></span><span class="w8"></span><span>Precipitation</span><span style="text-align:right">Low</span><span></span><span>High</span><span class="w8">Wind (${U.wu()})</span></div>`
    + days.map((x, i) => {
    const amt = x.snow >= 0.05 ? `${U.sn(x.snow)} snow` : x.qpf >= 0.005 ? U.p(x.qpf) : '';
    const lo = x.lo ?? x.hi, hi = x.hi ?? x.lo, z = x.hz[0];
    const dot = i === 0 && cur != null ? `<em style="left:${Math.max(0, Math.min(100, pos(cur)))}%" title="Now ${deg(cur)}"></em>` : '';
    return `<button class="wr" type="button" data-k="${x.k}" aria-pressed="${x.k === S.day}" aria-label="${x.long}, ${x.date}">`
      + `<span class="d"><b>${i === 0 ? 'Today' : x.name}</b><small>${x.date}</small></span>${icon(x.ic)}<span class="cx">${esc(x.word)}</span>`
      + `<span class="pp ${x.pop >= 30 ? 'rain' : 'dry'}">${precipSym(x.qpf, x.snow)}<span><b>${x.pop}%</b><small>${amt || '&nbsp;'}</small></span></span>`
      + `<span class="lo tc" style="${tvars(lo)}">${deg(lo)}</span><span class="bar"><i style="left:${pos(lo)}%;right:${100 - pos(hi)}%;background:linear-gradient(90deg,${tcolor(lo)},${tcolor(hi)})"></i>${dot}</span><span class="hi tc" style="${tvars(hi)}">${deg(hi)}</span>`
      + `<span class="wn2">${windSym(windLevel(x.wind, x.gust))}<span><b>${LEVEL_WORDS.wind[windLevel(x.wind, x.gust)]}</b><small>${x.wdir != null ? compass16(x.wdir) + ' ' : ''}${U.w(x.windMin)}&ndash;${U.w(x.wind)}${x.gust >= x.wind + 5 ? `, gusts ${U.w(x.gust)}` : ''}</small></span></span>`
      + (z ? `<span class="hz" style="--a:${hzColor(z.sig, z.name)}">${esc(z.name)}</span>` : '') + '</button>';
  }).join('');
  $('wrows').querySelectorAll('.wr').forEach((b) => b.onclick = () => goDay(b.dataset.k));
}
function goDay(k) {   // from the week: move the strip to the day, and bring the hours into view
  jumpTo(k);
  const r = $('hourscard').getBoundingClientRect();
  if (r.top < 0 || r.top > innerHeight * 0.6) $('hourscard').scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
}
function drawWeekChart(d) {
  const svg = $('wchart'); if (!svg) return;
  const days = d.days, W = svg.clientWidth || 440, Hc = 64, Hp = 22, gap = 6, H = Hc + gap + Hp + 2, n = days.length;
  const t0 = days[0].t0, t1 = days[n - 1].t1, dw = W / n;
  // each day gets an equal width, as the columns above: x maps time within each day
  const x = (t) => { const i = Math.max(0, Math.min(n - 1, days.findIndex((dd) => t >= dd.t0 && t < dd.t1))), dd = days[i]; return i * dw + Math.max(0, Math.min(1, (t - dd.t0) / (dd.t1 - dd.t0))) * dw; };
  F.wx = x; F.dw = dw; F.wH = H;
  const hrs = d.hours.filter((h) => h.t >= t0 && h.t < t1 && h.temp != null);
  // the week's average temperature sits at mid height; the scale is symmetric around it
  const tv = hrs.map((h) => h.temp), lo = Math.min(...tv), hi = Math.max(...tv), avg = tv.reduce((a, v) => a + v, 0) / tv.length;
  const half = Math.max(4, hi - avg, avg - lo), y = (v) => Hc / 2 - (v - avg) / half * (Hc / 2 - 6);
  let s = '';
  const sel = Math.max(0, days.findIndex((dd) => dd.k === S.day));
  s += `<rect id="wsel" x="${sel * dw}" y="0" width="${dw}" height="${H}" fill="var(--sel)"/>`;
  s += `<line x1="0" x2="${W}" y1="${y(avg)}" y2="${y(avg)}" stroke="var(--line2)" stroke-dasharray="3 3"/>`;
  for (let i = 1; i < n; i++) s += `<line x1="${i * dw}" x2="${i * dw}" y1="0" y2="${H}" stroke="var(--line2)" stroke-width="1"/>`;
  // temperature line, colored by temperature
  const gid = 'tg' + Math.random().toString(36).slice(2, 7);
  s += `<defs><linearGradient id="${gid}" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${y(hi)}" y2="${y(lo)}">`
    + [0, 0.25, 0.5, 0.75, 1].map((u) => `<stop offset="${u}" stop-color="${tcolor(hi - u * (hi - lo))}"/>`).join('') + '</linearGradient></defs>';
  const pts = hrs.map((h) => `${(x(h.t) + dw / 48).toFixed(1)},${y(h.temp).toFixed(1)}`);
  const pastN = hrs.filter((h) => h.past).length;
  if (pastN > 1) s += `<polyline points="${pts.slice(0, pastN + 1).join(' ')}" fill="none" stroke="url(#${gid})" stroke-width="2.5" stroke-linejoin="round" opacity=".35"/>`;
  s += `<polyline points="${pts.slice(Math.max(0, pastN)).join(' ')}" fill="none" stroke="url(#${gid})" stroke-width="3" stroke-linejoin="round"/>`;
  // a dot at each day's highest and lowest hour, under the high and low printed above
  for (const dd of days) { const dh = hrs.filter((h) => h.t >= dd.t0 && h.t < dd.t1 && !h.past); if (dh.length < 3) continue;
    for (const h of [dh.reduce((a, b) => b.temp > a.temp ? b : a), dh.reduce((a, b) => b.temp < a.temp ? b : a)])
      s += `<circle cx="${(x(h.t) + dw / 48).toFixed(1)}" cy="${y(h.temp).toFixed(1)}" r="3.6" fill="${tcolor(h.temp)}" stroke="var(--card)" stroke-width="1.5"/>`; }
  // the average's label goes on the side of the dashed line that the temperature line crosses least near the right edge
  const near = hrs.filter((h) => x(h.t) > W - 34).map((h) => h.temp - avg), up = Math.max(0, ...near), dn = Math.max(0, ...near.map((v) => -v));
  s += `<text x="${W - 2}" y="${up > dn ? y(avg) + 14 : y(avg) - 5}" text-anchor="end" font-size="11.5" fill="var(--muted)" stroke="var(--card)" stroke-width="3" paint-order="stroke">${deg(avg)}</text>`;
  // precipitation: one bar per hour, height by chance, every chance above zero
  const pb = Hc + gap + Hp;
  for (const h of hrs) if (h.pop > 0) {
    const hh = Math.max(1, h.pop / 100 * Hp);
    s += `<rect x="${x(h.t).toFixed(1)}" y="${(pb - hh).toFixed(1)}" width="${Math.max(1.2, dw / 24 - 0.4).toFixed(1)}" height="${hh.toFixed(1)}" fill="${snowy(h) ? 'var(--snow)' : 'var(--rain)'}" opacity="${h.past ? 0.35 : 0.85}"/>`;
  }
  s += `<line x1="0" x2="${W}" y1="${pb + 0.5}" y2="${pb + 0.5}" stroke="var(--line2)"/>`;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('height', H); svg.innerHTML = s;
  // a tap anywhere in a day's part of the chart does what a tap on its column does
  svg.onclick = (e) => { const r = svg.getBoundingClientRect(), i = Math.min(n - 1, Math.floor((e.clientX - r.left) / r.width * n)); goDay(days[i].k); };
  updateMarks();
}
function renderRail() {
  const days = F.data.days, sc = $('hours'), W = sc.scrollWidth, rw = $('rail').clientWidth; if (!W || !rw || !F.strip.length) return;
  const k = rw / W, edges = [];
  F.strip.forEach((h, i) => { const dk = dayKey(h.t); if (!edges.length || edges[edges.length - 1].k !== dk) edges.push({ k: dk, a: i === 0 ? 0 : PAD + i * COL }); });
  edges.forEach((e, i) => { e.b = i + 1 < edges.length ? edges[i + 1].a : W; });
  $('raildays').innerHTML = edges.map((e) => { const x = days.find((dd) => dd.k === e.k), z = x && x.hz[0], w = (e.b - e.a) * k;
    return `<div class="rd" data-k="${e.k}" style="left:${(e.a * k).toFixed(1)}px;width:${w.toFixed(1)}px">${z ? `<b style="--a:${hzColor(z.sig, z.name)}"></b>` : ''}${w > 30 && x ? x.name : ''}</div>`; }).join('');
  moveThumb();
}
function moveThumb() { const sc = $('hours'), W = sc.scrollWidth, rw = $('rail').clientWidth; if (!W) return;
  $('thumb').style.left = (sc.scrollLeft / W * rw).toFixed(1) + 'px'; $('thumb').style.width = Math.max(16, sc.clientWidth / W * rw).toFixed(1) + 'px'; }
function railDrag() {
  const rail = $('rail'), th = $('thumb'), sc = $('hours'); let st = null;
  rail.addEventListener('pointerdown', (e) => {
    if (e.button) return; e.preventDefault();
    const W = sc.scrollWidth, rw = rail.clientWidth, r = rail.getBoundingClientRect();
    if (e.target !== th) {   // a tap on the rail: center the window there; on a day, the strip goes to that day's 6 AM
      const d = e.target.closest('.rd'); if (d) { jumpTo(d.dataset.k); return; }
      scrollStrip((e.clientX - r.left) / rw * W - sc.clientWidth / 2); return;
    }
    if (F.coast) F.coast();
    st = { x: e.clientX, left: sc.scrollLeft, k: W / rw }; th.setPointerCapture(e.pointerId); th.classList.add('drag');
  });
  th.addEventListener('pointermove', (e) => { if (st) sc.scrollLeft = st.left + (e.clientX - st.x) * st.k; });
  const end = () => { st = null; th.classList.remove('drag'); };
  th.addEventListener('pointerup', end); th.addEventListener('pointercancel', end);
}
function stripHours(d) { const now = Date.now(), end = d.days[d.days.length - 1].t1; return d.hours.filter((h) => h.t + H1 > now && h.t < end); }
// the rows of the strip; the labels sit in a column that does not scroll
function stripRows(hrs) {
  const rows = [
    { k: 'time', h: 26, l: '', s: '' },
    ...(hrs.some((h) => h.hz) ? [{ k: 'hz', h: 16, l: '', s: '' }] : []),
    { k: 'icon', h: 38, l: '', s: '' },
    { k: 'temp', h: 122, l: 'Temperature', s: 'Temp' },
    { k: 'pop', h: 72, l: 'Precipitation', s: 'Precip' },
    { k: 'wind', h: 80, l: `Wind (${U.wu()})`, s: `Wind<small>${U.wu()}</small>` },
  ];
  if (S.more) rows.push({ k: 'rh', h: 28, l: 'Humidity', s: 'Humid.', sep: true }, { k: 'dpt', h: 28, l: 'Dew point', s: 'Dew pt' }, { k: 'sky', h: 28, l: 'Cloud cover', s: 'Clouds' });
  return rows;
}
function renderStrip(d) {
  const sc = $('hours'), keep = F.stripFor === S.loc ? sc.scrollLeft : 0;
  F.strip = stripHours(d); F.stripFor = S.loc;
  const rows = stripRows(F.strip);
  $('rowlabels').innerHTML = rows.map((r) => `<div${r.sep ? ' class="sep"' : ''} style="height:${r.h}px"><span class="l">${r.l}</span><span class="s">${r.s}</span></div>`).join('');
  $('moreBtn').setAttribute('aria-pressed', S.more); $('moreBtn').textContent = S.more ? 'Fewer details' : 'More details';
  sc.innerHTML = hourChart(d, F.strip, rows);
  const anyOurs = F.strip.some((h) => h.ours);
  const hoursInfo = '<p>Feels-like temperatures are shown when they differ from the air temperature by 3 degrees or more. Precipitation: the chance in the hour, then the amount expected (liquid, or snowfall for snow). '
    + `Wind: the sustained speed, then the gust speed in blue when gusts exceed it by 5 ${U.wu()} or more, and every 3 hours the direction the wind comes from. Colored marks: watches, warnings and advisories in effect.</p>`
    + (anyOurs ? '<p>Hours underlined in blue: temperature, dew point and wind corrected every hour by WeatherWatcher from current station reports.</p>' : '');
  $('info').innerHTML = $('infoNext').innerHTML = hoursInfo;
  $('infoWeek').innerHTML = '<p>The line is the hourly temperature, on a scale centered on the week\'s average (the dashed line); the bars under it are the chance of precipitation for each hour. Colored marks: watches, warnings and advisories in effect. '
    + 'Wind: the direction it comes from and the range of sustained speeds over the day, then the highest gusts.</p>';
  sc.scrollLeft = keep; F.liveDay = null; renderRail(); onStripScroll(true);
}
// the day in view: the day of the first hour shown, or the next day when fewer than 3 of its hours are shown
function dayInView() {
  const sc = $('hours'), a = Math.max(0, Math.floor((sc.scrollLeft - PAD + 8) / COL)), b = Math.min(F.strip.length, Math.floor((sc.scrollLeft + sc.clientWidth - PAD) / COL));
  if (!F.strip.length) return null;
  const k = dayKey(F.strip[Math.min(a, F.strip.length - 1)].t), shown = F.strip.slice(a, b).filter((h) => dayKey(h.t) === k).length;
  const nxt = F.strip.slice(a, b).find((h) => dayKey(h.t) !== k);
  return shown < 3 && nxt ? dayKey(nxt.t) : k;
}
function updateMarks() {
  const sel = $('wsel'); if (!F.strip || !F.strip.length || !F.wx) return;
  const i = F.data.days.findIndex((dd) => dd.k === (F.liveDay || S.day));
  if (sel && i >= 0) sel.setAttribute('x', i * F.dw);
}
function onStripScroll(now) {
  const sc = $('hours'); if (!F.data || !F.strip) return;
  const k = dayInView();
  if (k && k !== F.liveDay) {
    F.liveDay = k;
    const x = F.data.days.find((dd) => dd.k === k);
    if (x) $('dayTitle').textContent = x === F.data.days[0] ? 'Today' : `${x.long}, ${fmt(x.t0 + 12 * H1, { month: 'long', day: 'numeric' })}`;
    document.querySelectorAll('.wd, .chip, .wr').forEach((b) => b.setAttribute('aria-pressed', b.dataset.k === k));
    const c = document.querySelector(`.chip[data-k="${k}"]`), cs = $('chips');
    if (c && (c.offsetLeft < cs.scrollLeft || c.offsetLeft + c.offsetWidth > cs.scrollLeft + cs.clientWidth)) cs.scrollLeft = c.offsetLeft - 8;
  }
  updateMarks(); moveThumb();
  $('prevH').disabled = sc.scrollLeft < 4; $('nextH').disabled = sc.scrollLeft + sc.clientWidth >= sc.scrollWidth - 4;
  // the details below change once the strip stops
  clearTimeout(F.settle);
  const settle = () => { if (now === true || S.day !== F.liveDay) { S.day = F.liveDay; renderDetail(F.data); } };
  if (now === true) settle(); else F.settle = setTimeout(settle, 180);
}
function scrollStrip(left) {
  const sc = $('hours'); if (F.coast) F.coast();
  sc.scrollTo({ left: Math.max(0, left), behavior: reduceMotion ? 'auto' : 'smooth' });
}
function jumpTo(k) {
  let i = F.strip.findIndex((h) => dayKey(h.t) === k && hourOf(h.t) === 6);
  if (i < 0) i = F.strip.findIndex((h) => dayKey(h.t) === k);
  if (i < 0) return;
  if (k === dayKey(Date.now())) i = 0;
  scrollStrip(i === 0 ? 0 : i * COL + PAD);
}
// mouse: grab and drag, with a short coast on release (touch screens and trackpads scroll this way already)
function dragScroll(sc) {
  let st = null, moved = false, anim = 0;
  F.coast = () => cancelAnimationFrame(anim);
  sc.addEventListener('pointerdown', (e) => {
    if (e.pointerType !== 'mouse' || e.button !== 0) return;
    cancelAnimationFrame(anim); moved = false;
    st = { x: e.clientX, left: sc.scrollLeft, pts: [[performance.now(), e.clientX]] };
  });
  sc.addEventListener('pointermove', (e) => {
    if (!st) return;
    const dx = e.clientX - st.x;
    if (!moved && Math.abs(dx) > 4) { moved = true; sc.setPointerCapture(e.pointerId); sc.classList.add('drag'); }
    if (!moved) return;
    sc.scrollLeft = st.left - dx;
    const t = performance.now(); st.pts.push([t, e.clientX]); while (st.pts.length > 2 && t - st.pts[0][0] > 100) st.pts.shift();
  });
  const end = () => {
    if (!st) return; const s = st; st = null; sc.classList.remove('drag');
    if (!moved || reduceMotion) return;
    const t = performance.now(), [ta, xa] = s.pts[0], [tb, xb] = s.pts[s.pts.length - 1];
    const v = t - tb > 80 || tb === ta ? 0 : (xb - xa) / (tb - ta);        // px per ms; a pause before letting go means no coast
    const tau = 325, cap = 12 * COL, A = Math.max(-cap, Math.min(cap, -v * tau));   // at most 12 hours of coast
    if (Math.abs(A) < 2) return;
    const from = sc.scrollLeft, t0 = performance.now();
    const step = () => { const k = 1 - Math.exp(-(performance.now() - t0) / tau); sc.scrollLeft = from + A * k; if (Math.abs(A) * (1 - k) > 0.5) anim = requestAnimationFrame(step); };
    anim = requestAnimationFrame(step);
  };
  sc.addEventListener('pointerup', end); sc.addEventListener('pointercancel', end);
  sc.addEventListener('click', (e) => { if (moved) { e.stopPropagation(); e.preventDefault(); moved = false; } }, true);
  sc.addEventListener('wheel', () => cancelAnimationFrame(anim), { passive: true });
  sc.addEventListener('touchstart', () => cancelAnimationFrame(anim), { passive: true });
  sc.addEventListener('scroll', () => onStripScroll(), { passive: true });
  sc.addEventListener('keydown', (e) => {
    const step = { ArrowRight: 6 * COL, ArrowLeft: -6 * COL }[e.key];
    if (step) { e.preventDefault(); scrollStrip(sc.scrollLeft + step); }
    if (e.key === 'Home') { e.preventDefault(); scrollStrip(0); }
    if (e.key === 'End') { e.preventDefault(); scrollStrip(sc.scrollWidth); }
  });
  $('prevH').onclick = () => scrollStrip(sc.scrollLeft - 6 * COL);
  $('nextH').onclick = () => scrollStrip(sc.scrollLeft + 6 * COL);
}
// the details of the day in view: summary, alerts, numbers, the forecasters' text
function renderDetail(d) {
  const x = d.days.find((dd) => dd.k === S.day); if (!x) return;
  const today = x === d.days[0];
  const tom = d.days[1] && x === d.days[1] ? 'Tomorrow. ' : '';
  const cmp = !today && d.days[0].hi != null && x.hi != null ? (() => { const df = U.t(x.hi) - U.t(d.days[0].hi); return Math.abs(df) < 3 ? ' About the same as today.' : ` ${Math.abs(df)}&deg; ${df > 0 ? 'warmer' : 'colder'} than today.`; })() : '';
  $('daySum').innerHTML = `${tom}${esc(x.word)}. ${[x.hi != null ? `High ${deg(x.hi)}` : '', x.lo != null ? `${x.hi != null ? 'low' : 'Low'} ${deg(x.lo)} at night` : ''].filter(Boolean).join(', ')}.${cmp}`
    + (x.night ? ` Night: ${esc(x.night.word.charAt(0).toLowerCase() + x.night.word.slice(1))}.` : '');
  $('dayHz').innerHTML = x.hz.map((z) => `<p class="hzline" style="--a:${hzColor(z.sig, z.name)}"><b>${esc(z.name)}</b>, ${hzSpan(z)}.`
    + (z.alert ? ` <button type="button" data-alert="${esc(z.alert.id)}">Read the statement</button>` : '') + '</p>').join('');
  const sun = x.sun, dl = sun.rise ? (sun.set - sun.rise) / 60e3 : null;
  const facts = [
    ['Precipitation', `${x.pop}% chance at some time in the day` + (x.qpf >= 0.005 ? `, ${U.p(x.qpf)}` : '')],
    ...(x.snow >= 0.05 ? [['Snow', U.sn(x.snow)]] : []),
    ['Wind', `${compass16(x.wdir)} ${U.w(x.windMin)} to ${U.w(x.wind)} ${U.wu()}` + (x.gust >= x.wind + 5 ? `, gusts ${U.w(x.gust)}` : '')],
    ['Humidity', x.rh ? `${Math.round(x.rh[0])} to ${Math.round(x.rh[1])}%` : '–'],
    ['Sunrise, sunset', sun.rise ? `${clock(sun.rise)}<br>${clock(sun.set)}` : sun.polar === 'day' ? 'Sun up all day' : 'Sun down all day'],
    ['Daylight', dl ? `${Math.floor(dl / 60)} h ${Math.round(dl % 60)} min` : '–'],
  ];
  $('dayFacts').innerHTML = facts.map(([k, v]) => `<div><small>${k}</small><b>${v}</b></div>`).join('');
  const link = `https://forecast.weather.gov/MapClick.php?lat=${S.loc.lat}&lon=${S.loc.lon}`;
  const qt = [x.dayP, x.nightP].filter(Boolean);
  $('dayText').innerHTML = qt.length ? '<p class="note">National Weather Service forecast:</p>' + qt.map((p) => `<p><a href="${link}" rel="noopener">${esc(p.name)}</a>${esc(p.text)}</p>`).join('') : '';
}
function hourChart(d, hrs, rows, more = S.more, C = COL) {
  if (!hrs.length) return '<p class="note">No hourly values.</p>';
  const n = hrs.length, W = n * C + PAD, y0 = {}, rh = {}; let H = 0;
  for (const r of rows) { y0[r.k] = H; rh[r.k] = r.h; H += r.h; }
  const vs = hrs.map((h) => U.t(h.temp)), lo = Math.min(...vs), hi = Math.max(...vs), sp = Math.max(6, hi - lo);
  const yT = (t) => y0.temp + rh.temp - 36 - (t - lo) / sp * (rh.temp - 62);
  const mid = (k) => y0[k] + rh[k] / 2 + 4.5;
  const txt = (x, y, v, o = '') => `<text x="${x}" y="${y}" text-anchor="middle" font-size="12.5" ${o}>${v}</text>`;
  const amt = (a) => S.units === 'si' ? (a * 25.4).toFixed(1) : a.toFixed(2);
  const xAt = (t) => { const i = hrs.findIndex((h) => t >= h.t && t < h.t + H1); return i < 0 ? null : PAD + i * C + (t - hrs[i].t) / H1 * C; };
  let s = '';
  if (hrs[0].t <= Date.now()) s += `<rect x="${PAD + 2}" y="2" width="${C - 4}" height="${H - 4}" rx="8" fill="var(--sel)"/>`;   // the current hour
  if (more) s += `<line x1="0" x2="${W}" y1="${y0.rh + 0.5}" y2="${y0.rh + 0.5}" stroke="var(--line)"/>`;
  // sunrise and sunset, at their minute
  for (const x of d.days) for (const [t, nm] of [[x.sun.rise, 'Sunrise'], [x.sun.set, 'Sunset']]) {
    const px = t ? xAt(t) : null; if (px == null) continue;
    s += `<line x1="${px.toFixed(1)}" x2="${px.toFixed(1)}" y1="${y0.icon + 2}" y2="${y0.temp + rh.temp - 14}" stroke="var(--sun)" stroke-dasharray="3 3" opacity=".8"/>`;
    s += `<text x="${px.toFixed(1)}" y="${y0.temp + rh.temp - 2}" text-anchor="${px > W - 60 ? 'end' : px < 60 ? 'start' : 'middle'}" font-size="11" fill="var(--sun)" font-weight="650" stroke="var(--card)" stroke-width="3" paint-order="stroke">${nm} ${clock(t)}</text>`;
  }
  hrs.forEach((h, i) => {
    const x0 = PAD + i * C, cx = x0 + C / 2, midn = hourOf(h.t) === 0;
    if (midn && i > 0) s += `<line x1="${x0}" x2="${x0}" y1="0" y2="${H}" stroke="var(--line2)"/>`;
    s += txt(cx, 17, i === 0 && !midn && h.t <= Date.now() ? 'Now' : midn ? fmt(h.t, { weekday: 'short' }) : hourLabel(h.t), `font-size="12" fill="${midn || i === 0 ? 'var(--text)' : 'var(--muted)'}" font-weight="${midn || i === 0 ? 700 : 400}"`);
    if (h.ours) s += `<rect x="${x0 + 8}" y="22" width="${C - 16}" height="2" rx="1" fill="var(--accent)" opacity=".7"/>`;
    if (h.hz && y0.hz != null) s += `<rect x="${x0}" y="${y0.hz + 5}" width="${C}" height="6" fill="${hzColor(h.hz.sig, h.hz.name)}"><title>${esc(h.hz.name)}</title></rect>`;
    s += `<use href="#i-${h.ic}" x="${cx - 14}" y="${y0.icon + 5}" width="28" height="28"/>`;
    s += txt(cx, yT(vs[i]) - 9, `${vs[i]}&deg;`, `font-size="13.5" font-weight="700" class="tc" style="${tvars(h.temp)}"`);
    const fl = U.t(h.feels);
    // feels-like: the word at the start of each run of hours, then the number alone
    const fd = (k) => { const f = U.t(hrs[k] && hrs[k].feels); return f != null && Math.abs(f - vs[k]) >= 3; };
    if (fd(i)) s += txt(cx, yT(vs[i]) + 17, (i > 0 && fd(i - 1) && hourOf(h.t) !== 0 ? '' : 'feels ') + `${fl}&deg;`, 'font-size="11" fill="var(--muted)"');
    if (h.wet) {        // an hour with a wet radar step shows its state, not a chance (worker/timeline.js radarPart); now's level where it is now
      const pn = d.now && d.now.precip, kind = h.types && h.types.ice >= 0.5 ? 'ice' : snowy(h) ? 'snow' : 'rain', sa = kind === 'snow' ? h.snow : 0;
      const lv = i === 0 && h.t <= Date.now() && pn && pn.kind ? pn.lv : kind === 'snow' ? snowRateLevel(sa) : rateLevel(h.qpf);
      s += atXY(precipSym(h.qpf, sa, lv, kind === 'snow'), cx - 22, y0.pop + 10, 44, 16);
      s += txt(cx, y0.pop + 43, kind === 'ice' ? 'Ice' : kind === 'snow' ? 'Snow' : 'Rain', `font-size="12" fill="${kind === 'ice' ? PALETTES.ice[6] : `var(--${kind === 'snow' ? 'snow' : 'rain'})`}" font-weight="650"`);
      if (sa >= 0.05) s += txt(cx, y0.pop + 57, U.sn(sa).replace(' in', '&Prime;'), 'font-size="11" fill="var(--snow)" font-weight="600"');
      else if (h.qpf >= 0.005) s += txt(cx, y0.pop + 57, amt(h.qpf), 'font-size="11" fill="var(--muted)"');
    } else if (h.pop > 0) {
      const base = y0.pop + 29, wet = h.pop >= 30, sn = snowy(h);
      const sa = sn ? h.snow : 0, a = h.qpf;
      if (h.pop >= 20) s += atXY(precipSym(a, sa, sn ? snowRateLevel(sa) : rateLevel(a), sn), cx - 22, y0.pop + 10, 44, 16);
      s += txt(cx, base + 14, `${h.pop}%`, `font-size="12" fill="${wet ? 'var(--rain)' : 'var(--muted)'}" font-weight="${wet ? 650 : 400}"`);
      if (sa >= 0.05) s += txt(cx, base + 28, U.sn(sa).replace(' in', '&Prime;'), 'font-size="11" fill="var(--snow)" font-weight="600"');
      else if (a >= 0.005) s += txt(cx, base + 28, amt(a), 'font-size="11" fill="var(--muted)"');
    }
    if (h.wind != null) {
      // wind lines for the level, then the sustained speed, the gust speed (when 5 or more above it), and the direction every 3 hours
      const w = U.w(h.wind), g = h.gust != null && h.gust >= h.wind + 5 ? U.w(h.gust) : null, base = y0.wind;
      s += atXY(windSym(windLevel(h.wind, h.gust || 0)), cx - 22, base + 4, 44, 21);
      s += txt(cx, base + 42, w > 0 ? w : 'calm', `font-size="${w > 0 ? 12.5 : 11}" font-weight="${w > 0 ? 650 : 400}" fill="${w > 0 ? 'var(--text)' : 'var(--muted)'}"`);
      if (g) s += txt(cx, base + 56, g, 'font-size="11" fill="var(--wind)" font-weight="600"');
      if (w > 0 && h.wdir != null && (i % 3 === 0)) s += txt(cx, base + 70, compass16(h.wdir), 'font-size="10.5" fill="var(--muted)"');
    }
    if (more) {
      s += txt(cx, mid('rh'), h.rh != null ? Math.round(h.rh) + '%' : '', 'fill="var(--muted)"');
      s += txt(cx, mid('dpt'), h.dpt != null ? U.t(h.dpt) + '&deg;' : '', 'fill="var(--muted)"');
      s += txt(cx, mid('sky'), h.sky != null ? Math.round(h.sky) + '%' : '', 'fill="var(--muted)"');
    }
  });
  const pts = vs.map((t, i) => `${PAD + i * C + C / 2},${yT(t).toFixed(1)}`).join(' ');
  const gid = 'hg' + Math.random().toString(36).slice(2, 7), F2 = (t) => S.units === 'si' ? t * 1.8 + 32 : t;
  s += `<defs><linearGradient id="${gid}" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${yT(hi)}" y2="${yT(lo)}"><stop offset="0" stop-color="${tcolor(F2(hi))}"/><stop offset="1" stop-color="${tcolor(F2(lo))}"/></linearGradient></defs>`;
  s += `<polyline points="${pts}" fill="none" stroke="url(#${gid})" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>`;
  vs.forEach((t, i) => { s += `<circle cx="${PAD + i * C + C / 2}" cy="${yT(t).toFixed(1)}" r="2.6" fill="var(--card)" stroke="url(#${gid})" stroke-width="2"/>`; });
  return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Hourly forecast">${s}</svg>`;
}

// ---- loading the forecast ----------------------------------------------------------------------------------------
// The timeline and the alerts as fetched (P) are kept, and saved in the browser for the place, so a return visit draws the last forecast at
// once and replaces it when the new one arrives. F.data is made from them each time one changes.
const P = { key: null, tl: null, alerts: null, at: 0, alertsAt: 0 };
const placeKey = () => S.loc.slug || `${S.loc.lat.toFixed(3)},${S.loc.lon.toFixed(3)}`;
const SAVED_MAX = 6 * H1, STALE = 20 * 60e3;
function restoreParts(key) {
  Object.assign(P, { key, tl: null, alerts: null, at: 0, alertsAt: 0 });
  try {
    const v = JSON.parse(store.get('ww.tl'));
    if (!v || v.key !== key || Date.now() - v.at > SAVED_MAX || !v.tl || v.tl.v !== 2) return;
    Object.assign(P, { tl: v.tl, alerts: v.alerts, at: v.at, alertsAt: v.alertsAt || 0 });
  } catch (e) {}
}
let saveT;
function saveParts() { clearTimeout(saveT); saveT = setTimeout(() => { if (P.tl) store.set('ww.tl', JSON.stringify({ key: P.key, at: P.at, alertsAt: P.alertsAt, tl: P.tl, alerts: P.alerts })); }, 500); }
function compose() {
  if (!P.tl) return;
  fromTimeline(P.tl, P.alerts); renderAll(); staleNote();
}
// a refresh in progress is shown by a thin bar on the header's bottom edge (a line in the page would push everything down and back);
// the note under the tabs only when a refresh failed and the forecast shown is old
function staleNote(failed) {
  const age = Date.now() - P.at;
  if (!P.tl || (age < STALE && !failed) || !failed) { $('msg').hidden = true; return; }
  $('msg').hidden = false;
  $('msg').textContent = `The forecast could not be refreshed; showing the one from ${clock(P.at)}.`;
}
function busy(on) { $('busy').hidden = !on; }
async function loadForecast() {
  if (!S.loc) { showFoot(); $('intro').hidden = false; for (const id of ['now', 'next', 'today', 'hourscard', 'weekcard', 'hAlert']) $(id).hidden = true; setHH(); openSearch(true, false); $('alerts').innerHTML = ''; return; }
  const tok = ++F.token, { lat, lon } = S.loc, key = placeKey();
  $('intro').hidden = true;
  if (P.key !== key) { restoreParts(key); F.data = null; if (P.tl) compose(); }
  if (!P.tl) { $('msg').hidden = false; $('msg').textContent = 'Loading the forecast'; }
  F.fetchedAt = Date.now(); busy(!!P.tl);
  let gotTl = false, gotAlerts = false;
  const ok = () => tok === F.token && P.key === key;
  try { await getMeta(); } catch (e) {}                     // the manifest first: the forecast is read at the version the map shows
  if (!ok()) return;
  try {
    await apiForecast(lat, lon, (k, v) => {
      if (!ok() || v == null) return;
      if (k === 'tl') { gotTl = true; P.tl = v; P.at = Date.now(); } else if (k === 'alerts') { gotAlerts = true; P.alerts = v; P.alertsAt = Date.now(); } else return;
      compose(); saveParts();
    });
  } catch (e) {}
  if (!ok()) return;
  busy(false);
  if (!gotAlerts && gotTl) nwsAlerts(lat, lon).then((a) => { if (ok()) { P.alerts = a; P.alertsAt = Date.now(); compose(); saveParts(); } }).catch(() => {});
  if (!gotTl) {
    if (P.tl) staleNote(true);
    else { $('msg').hidden = false; $('msg').textContent = 'The forecast is not available for this place right now. The National Weather Service covers the United States and its territories.'; }
  }
}
// the alerts alone, more often than the forecast: drawn again only when they change
async function refreshAlerts() {
  if (!S.loc || !P.tl || P.key !== placeKey()) return;
  const key = P.key;
  try {
    const a = await nwsAlerts(S.loc.lat, S.loc.lon);
    if (P.key !== key) return;
    const same = JSON.stringify(a.map((x) => [x.id, x.sent])) === JSON.stringify((P.alerts || []).map((x) => [x.id, x.sent]));
    P.alerts = a; P.alertsAt = Date.now(); saveParts();
    if (!same) compose();
  } catch (e) {}
}

// ---- radar: images, the point series, the map ------------------------------------------------------------------------
const version = () => S.meta.rev || S.meta.issued;
// The radar cycle: the newest scan and the model run of the 2 to 6 hour frames. The data is published more often than the radar changes
// (the same radar can come again with new satellite images); the radar images, and everything made from them, are kept per cycle.
const cycId = (M) => M.issued + '|' + ((M.long && M.long.base) || '');
function frameUrl(level, name, M = S.meta) {
  if (level.startsWith('p:')) return `${DATA}/${M.precip.base}${level.slice(2)}/${name}.png`;   // flag frames (precipitation at a place)
  const L = M && M.long;
  if (M._one && M._one.has(name)) return `${DATA}/${L.field.base}${level}/${name}.png`;
  if (L && M._long && M._long.has(name)) return `${DATA}/${L.base}${level}/${name}.png`;
  if (M._trans && M._trans.has(name)) return `${DATA}/${M.transition.base}${level}/${name}.png`;
  return `${DATA}/${M.base}now/${level}/${name}.png`;
}
function blobFor(level, name, M = S.meta) {
  const k = cycId(M) + '/' + level + '/' + name;
  if (!S.blobs[k]) {
    const get = async (left) => {
      try { const r = await fetch(frameUrl(level, name, M)); if (!r.ok) throw new Error('frame ' + r.status); return await r.blob(); }
      catch (e) { if (left > 0) { await new Promise((ok) => setTimeout(ok, 700)); return get(left - 1); } throw e; }
    };
    S.blobs[k] = get(2).catch((e) => { delete S.blobs[k]; throw e; });
  }
  return S.blobs[k];
}
const decoded = {};
async function decode(level, name) {
  const k = level + '/' + name + '/' + cycId(S.meta);
  if (!decoded[k]) decoded[k] = (async () => {
    const bmp = await createImageBitmap(await blobFor(level, name), { colorSpaceConversion: 'none' });
    const c = document.createElement('canvas'); c.width = bmp.width; c.height = bmp.height;
    const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(bmp, 0, 0);
    return { canvas: c, ctx: x, w: bmp.width, h: bmp.height };
  })().catch((e) => { delete decoded[k]; throw e; });
  return decoded[k];
}
function clearUrls() { for (const k in S.urls) S.urls[k].then(URL.revokeObjectURL).catch(() => {}); S.urls = {}; }
// true when the page took up new data now. The same radar published again keeps every image already loaded. A new radar cycle, with the
// map shown, is loaded in the background first (stageCycle) and taken up once the frames where the loop is can be drawn.
// The manifest (docs/SYSTEM.md 10.5): the radar run's meta.json with the satellite and snow entries, and the version (rev) the page names in
// every request to the Worker; one request at a time
let metaReq = null;
function getMeta() { if (!metaReq) metaReq = getMeta1().finally(() => { metaReq = null; }); return metaReq; }
async function getMeta1() {
  let meta;
  if (VID) { meta = await VID.manifest(); VID.want(meta); }
  else { const r = await fetch(`${API}/v1/manifest`); if (!r.ok) throw new Error('meta ' + r.status); meta = await r.json(); }
  if (S.meta && (meta.rev || meta.issued) === version()) return false;
  prepMeta(meta);
  if (!S.meta || cycId(meta) === cycId(S.meta) || !S.mapReady || !OVERLAY.gl || document.hidden) { applyMeta(meta); return true; }
  stageCycle(meta); return false;
}
// The map's frames. Precipitation: the radar to 90 minutes and its forecast to 2 hours, then the radar handed over to the HRRR at whole
// hours to about 6 hours (pipeline/longrange.py; RESEARCH sections 4 and 11), moved along the motion between frames. Since 2026-12-22, by the
// owner's decision (docs/AUDIT3.md), neither the change to the NBM of step 5c nor the store's hours of step 6 is drawn: both end at or
// draw the NBM's 50% area.
const MAP_HOURS = 48;          // the cloud cover's hours after the newest satellite image (step 6)
// preview only (localhost, ?shade=1 or ?shade=50): the store's hours to 48 hours after our states, drawn as the chance itself, shaded
// (1), or at 50% as in step 6 (50), for the owner to compare before anything ships (docs/AUDIT3.md way forward 1)
const SHADE = LOCAL ? ({ 1: 1, 50: 2, 40: 3 })[params.get('shade')] || 0 : 0;
function prepMeta(meta) {
  let F = meta.frames.slice().sort((a, b) => a.minutes - b.minutes);
  const L = meta.long && Array.isArray(meta.long.frames) ? meta.long.frames.filter((f) => f.minutes > F[F.length - 1].minutes) : [];
  meta._long = new Set(L.map((f) => f.name));
  meta._raw = F.concat(L.map((f) => ({ ...f, long: true }))).sort((a, b) => a.minutes - b.minutes);
  // the states end with the fifth whole hour after the issue, as at the place (worker/timeline.js radarPart)
  const t0 = Date.parse(meta.issued), lim = (Math.floor(t0 / 3600e3) * 3600e3 + 6 * 3600e3 - t0) / 60000;
  const X = meta.transition, SM = meta.storemap, hrs = SM ? new Set(SM.hours.map(Date.parse)) : null;
  const hourOf = (m) => Math.floor((t0 + m * 60e3) / 3600e3) * 3600e3;
  // the change to the NBM (A3 50, steps 5c) is not drawn since 2026-12-22 (the owner, docs/AUDIT3.md): it ends at the NBM's 50% area. The map
  // is the radar forecast to 2 hours, then the radar handed over to the HRRR (RESEARCH sections 4 and 11), as before step 5c
  const tr = SHADE && X && Array.isArray(X.frames) && SM ? X.frames.map((n) => ({ name: n, minutes: +n.slice(1), kind: 'trans' }))
    .filter((f) => f.minutes < lim).map((f) => ({ ...f, hour: hourOf(f.minutes) })) : [];
  if (tr.some((f) => !hrs.has(f.hour))) tr.length = 0;          // the store's map must hold every hour drawn
  meta._trans = new Set(tr.map((f) => f.name));
  meta._tlast = tr.length ? tr[tr.length - 1].minutes : null;
  meta._hfirst = null;
  meta._frames = tr.length ? meta._raw.filter((f) => f.minutes < tr[0].minutes || f.minutes > meta._tlast).concat(tr).sort((a, b) => a.minutes - b.minutes) : meta._raw;
  // after 2 hours: one finished field (meta.long.field, pipeline/field.py): intensity, type and how solid it is drawn, decided in the pipeline.
  // The radar layer (S.raw) keeps the blend's reflectivity; a run without the field draws the blend under our estimate, as before
  const one = !tr.length && meta.long && meta.long.field && Array.isArray(meta.long.field.frames) ? meta.long.field.frames : [];
  meta._one = one.length ? new Set(one.map((f) => f.name)) : null;
  if (one.length) meta._frames = meta._raw.filter((f) => f.minutes < one[0].minutes && f.minutes <= 120).concat(one).sort((a, b) => a.minutes - b.minutes);
  if (SHADE && tr.length) {          // the preview: the store's hours after the states in place of the model hours
    const hr = [];
    for (let h = Math.floor(t0 / 3600e3) * 3600e3 + 6 * 3600e3; h <= t0 + MAP_HOURS * 3600e3 && hrs.has(h); h += 3600e3) {
      const d = new Date(h), nm = `${d.getUTCFullYear()}${String(d.getUTCMonth() + 1).padStart(2, '0')}${String(d.getUTCDate()).padStart(2, '0')}${String(d.getUTCHours()).padStart(2, '0')}`;
      hr.push({ name: 'h' + nm, minutes: (h - t0) / 60000, kind: 'hour', hour: h });
    }
    meta._hfirst = hr.length ? hr[0].minutes : null;
    meta._frames = meta._frames.filter((f) => f.kind !== 'model').concat(hr).sort((a, b) => a.minutes - b.minutes);
  }
}
const framesOf = (meta) => (S.raw ? meta._raw : meta._frames);
function applyMeta(meta) {
  const old = S.meta, same = old && cycId(old) === cycId(meta);
  // the clock counts minutes from the newest scan: it moves back by the time between the cycles, so the loop goes on at the same moment
  if (old && !same && Number.isFinite(S.T)) S.T -= (Date.parse(meta.issued) - Date.parse(old.issued)) / 60000;
  S.meta = meta; S.frames = framesOf(meta); S.longNames = meta._long;
  if (same) return;
  const id = cycId(meta), gl = OVERLAY.gl;          // the images of the previous cycle
  for (const k in S.blobs) if (!k.startsWith(id + '/')) delete S.blobs[k];
  for (const k in decoded) if (!k.endsWith('/' + id)) delete decoded[k];
  clearUrls();
  for (const [k, t] of CT.tex) if (!k.endsWith('/' + id)) { if (gl) gl.deleteTexture(t); CT.tex.delete(k); }
}
const STAGE = { id: null, meta: null };
async function stageCycle(meta) {
  const id = cycId(meta); STAGE.meta = meta; if (STAGE.id === id) return;
  STAGE.id = id;
  const t0 = performance.now(), d = (Date.parse(meta.issued) - Date.parse(S.meta.issued)) / 60000, fr = fineFramesOf(meta);
  while (STAGE.id === id && performance.now() - t0 < 20000) {         // at most 20 s, then the new cycle is taken up as it is
    try { if (stageReady(meta, fr, S.T - d)) break; } catch (e) { break; }
    await new Promise((ok) => setTimeout(ok, 250));
  }
  if (STAGE.id !== id) return;          // a newer cycle came meanwhile
  STAGE.id = null; const m = STAGE.meta; STAGE.meta = null;
  applyMeta(m); cycleTail(false, true).catch(() => {});
}
// true when the new cycle can be drawn at T (in its minutes): the 4.4 km frames there and, at detail zoom, the 1 km tiles on screen
function stageReady(meta, fineFrames, T) {
  if (S.layer !== 'precip' || !map) return true;
  if (vid()) return VID.stage(meta);
  const F = framesOf(meta); T = Math.max(F[0].minutes, Math.min(F[F.length - 1].minutes, T));
  const q = coarseQuad(T, F); if (!q) return true;
  let ok = quadReady(q, S.level, meta);
  const i = F.indexOf(q.frames[3]); for (const f of F.slice(i + 1, i + 3)) frameLoad(S.level, f, meta);
  if (meta.fine && fineFrames.length && map.getZoom() >= DETAIL_MIN && T <= fineFrames[fineFrames.length - 1].t + 0.01) {
    const dx = Math.round((map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360), p = finePair(T, fineFrames);
    if (p && !fineReady([p.A, p.B], dx, true)) ok = false;
  }
  return ok;
}
// ---- map (loaded only when it is shown: beside the forecast on wide screens, in the Radar view on phones) --------------
let map, mapLoading = null;
function loadMap() {
  if (mapLoading) return mapLoading;
  const add = (tag, attrs) => new Promise((ok, err) => { const e = document.createElement(tag); Object.assign(e, attrs); e.crossOrigin = 'anonymous'; e.onload = ok; e.onerror = err; document.head.append(e); });
  mapLoading = Promise.all([add('link', { rel: 'stylesheet', href: MAPLIBRE.css[0], integrity: MAPLIBRE.css[1] }), add('script', { src: MAPLIBRE.js[0], integrity: MAPLIBRE.js[1] })])
    .then(() => (VID ? VID.check() : null)).then(() => { startMap(); return radarCycle(true); })
    .catch(() => { mapLoading = null; $('mapwait').textContent = 'The map could not be loaded. Check the connection and try again.'; });
  if (VID) getMeta().then(() => VID.start()).catch(() => {});        // the radar is fetched while the map's own script loads
  return mapLoading;
}
const COORDS = [[-130, 55], [-60, 55], [-60, 20], [-130, 20]];
function startMap() {
  map = new maplibregl.Map({
    container: 'map', style: STYLES[S.theme], center: S.loc ? [S.loc.lon, S.loc.lat] : US_VIEW.center, zoom: S.loc ? 7 : US_VIEW.zoom,
    minZoom: 1.5, maxZoom: 19, renderWorldCopies: true, attributionControl: false, dragRotate: false, pitchWithRotate: false,
    doubleClickZoom: false,         // a double click (or tap) opens the spot's card; zoom is the wheel, the buttons and a pinch
  });
  map.touchZoomRotate.disableRotation();
  map.on('styleimagemissing', (e) => { if (!map.hasImage(e.id)) map.addImage(e.id, { width: 1, height: 1, data: new Uint8Array(4) }); });
  map.on('load', () => { S.mapReady = true; $('mapwait').hidden = true; addLayers(); if (S.meta) showFrame(); });
  pickBind();
  map.on('zoom', arrowsVis); map.on('resize', arrowsVis); map.on('moveend', homeState);
  let pf; map.on('moveend', () => { clearTimeout(pf); pf = setTimeout(prefetchFine, 400); });
  map.on('zoomend', () => { const lv = map.getZoom() >= LEVEL_ZOOM ? 'regional' : 'national'; if (lv !== S.level) { S.level = lv; showFrame(); preload(); } });
  if (S.loc) setMarker();
}
function addLayers() {
  if (map.getSource('motion')) return;
  OVERLAY.veil = S.theme === 'dark' ? [255, 255, 255, 0.09] : [70, 80, 100, 0.16];
  const firstSym = (map.getStyle().layers.find((l) => l.type === 'symbol') || {}).id;
  if (!map.getLayer('overlay')) map.addLayer(OVERLAY, firstSym); else map.triggerRepaint();
  setSatellite();
  if (map.getLayer('housenumber')) map.removeLayer('housenumber');
  map.addLayer({ id: 'housenumber', type: 'symbol', source: 'openmaptiles', 'source-layer': 'housenumber', minzoom: 17,
    layout: { 'text-field': ['get', 'housenumber'], 'text-font': ['Noto Sans Regular'], 'text-size': 12 },
    paint: { 'text-color': S.theme === 'dark' ? '#c9d2dc' : '#46505c', 'text-halo-color': S.theme === 'dark' ? 'rgba(8,12,17,0.9)' : 'rgba(255,255,255,0.9)', 'text-halo-width': 1.2 } });
  map.addSource('motion', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
  if (!map.hasImage('ww-arrow')) {          // not 'arrow': the style's own icons have one, and it points right
    const c = document.createElement('canvas'); c.width = c.height = 48; const x = c.getContext('2d');
    x.fillStyle = '#fff'; x.strokeStyle = 'rgba(0,0,0,.85)'; x.lineWidth = 2.5; x.lineJoin = 'round';
    x.beginPath(); x.moveTo(24, 3); x.lineTo(37, 22); x.lineTo(28, 22); x.lineTo(28, 45); x.lineTo(20, 45); x.lineTo(20, 22); x.lineTo(11, 22); x.closePath(); x.stroke(); x.fill();
    map.addImage('ww-arrow', x.getImageData(0, 0, 48, 48), { pixelRatio: 3.3 });
  }
  map.addLayer({ id: 'motion', type: 'symbol', source: 'motion', layout: { 'icon-image': 'ww-arrow', 'icon-rotate': ['get', 'bearing'], 'icon-rotation-alignment': 'map', 'icon-allow-overlap': true, 'icon-ignore-placement': true, 'icon-size': ['interpolate', ['linear'], ['get', 'speed'], 0, 0.75, 30, 1.25], 'visibility': 'none' }, paint: { 'icon-opacity': 0.75 } }, firstSym);          // under the place names, and never hiding one
  arrowsVis();
  if (S.motion) setMotion();
  alLayers();
  skiLayers();
  if (VID && !map.getLayer('radar-top')) map.addLayer(VID.top);
  tune();
  styleLabels();
}
// More contrast as the map zooms in: pale at the national view (the radar is the subject), a readable street map up close.
function tune() {
  const d = S.theme === 'dark', z = (a, b) => ['interpolate', ['linear'], ['zoom'], 11, a, 15, b];
  const set = (id, k, v) => { if (map.getLayer(id)) map.setPaintProperty(id, k, v); };
  set('building', 'fill-color', z(d ? 'rgb(10,10,10)' : 'rgb(234,234,229)', d ? 'rgb(40,42,46)' : 'rgb(222,220,214)'));
  set('building', 'fill-outline-color', d ? 'rgb(70,72,78)' : 'rgb(180,178,172)');
  set('highway_minor', 'line-color', z(d ? '#181818' : 'hsl(0,0%,88%)', d ? 'rgb(62,64,70)' : '#ffffff'));
  set('highway_minor', 'line-opacity', 1);
  set('highway_major_casing', 'line-color', z(d ? 'rgba(60,60,60,0.8)' : 'rgb(213,213,213)', d ? 'rgb(95,98,105)' : 'rgb(170,170,170)'));
  set('highway_major_inner', 'line-color', z(d ? 'hsl(0,0%,7%)' : '#ffffff', d ? 'rgb(52,54,60)' : '#ffffff'));
  set('highway_path', 'line-color', z(d ? '#181818' : 'rgb(234,234,234)', d ? 'rgb(55,57,62)' : 'rgb(205,205,205)'));
  // water slightly blue, muted so it does not compete with the light-blue end of the radar scale
  set('water', 'fill-color', d ? 'rgb(26,42,64)' : 'rgb(182,205,226)');
  set('waterway', 'line-color', d ? 'rgb(34,52,76)' : 'rgb(168,196,222)');
  // woods and parks: a faint green, kept pale because the radar's light-rain colors are also green
  set('park', 'fill-color', d ? 'rgb(22,36,25)' : 'rgb(216,232,208)');
  set('landcover_wood', 'fill-color', d ? 'rgba(38,66,40,0.45)' : 'rgba(150,190,130,0.35)');
  set('landcover_wood', 'fill-opacity', 1);
  const wl = map.getStyle().layers.find((l) => l.id === 'landcover_wood');
  if (wl && !map.getLayer('landcover_grass')) map.addLayer({ id: 'landcover_grass', type: 'fill', source: wl.source, 'source-layer': 'landcover',
    filter: ['==', ['get', 'class'], 'grass'], paint: { 'fill-color': d ? 'rgba(34,60,38,0.5)' : 'rgba(170,205,150,0.4)' } }, 'landcover_wood');
  // terrain: shaded relief from elevation data (AWS Terrain Tiles, Terrarium encoding), under buildings, roads and the radar
  if (!map.getSource('dem')) map.addSource('dem', { type: 'raster-dem', encoding: 'terrarium', tileSize: 256, maxzoom: 14,
    tiles: ['https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'] });
  if (!map.getLayer('hillshade')) map.addLayer({ id: 'hillshade', type: 'hillshade', source: 'dem', paint: {
    'hillshade-exaggeration': ['interpolate', ['linear'], ['zoom'], 3, 0.7, 8, 0.55, 14, 0.3],
    'hillshade-shadow-color': d ? 'rgba(0,0,0,1)' : 'rgba(60,66,78,0.75)',
    'hillshade-highlight-color': d ? 'rgba(255,255,255,0.18)' : 'rgba(255,255,255,0.7)',
    'hillshade-accent-color': d ? 'rgba(0,0,0,0.3)' : 'rgba(70,78,90,0.15)' } }, map.getLayer('building') ? 'building' : undefined);
  if (VID) {          // the shading of the land under the water's fill, so the sea floor does not show; on the dark map light roads, since black ones cut through the radar
    if (map.getLayer('water')) map.moveLayer('water', map.getLayer('building') ? 'building' : undefined);
    if (d) {
      const near = { highway_minor: 'rgb(62,64,70)', highway_major_casing: 'rgb(95,98,105)', highway_major_inner: 'rgb(52,54,60)', highway_path: 'rgb(55,57,62)', highway_motorway_casing: 'rgb(95,98,105)', highway_motorway_inner: 'rgb(52,54,60)' };
      for (const l of map.getStyle().layers) if (l.type === 'line' && /^highway_/.test(l.id)) set(l.id, 'line-color', z(/casing/.test(l.id) ? 'rgba(150,168,186,0)' : /motorway/.test(l.id) ? 'rgba(160,176,194,0.26)' : 'rgba(150,168,186,0.15)', near[l.id] || 'rgba(150,168,186,0.15)'));
    }
  }
  const lay = map.getStyle().layers.find((l) => l.id === 'highway_minor');
  if (lay && !map.getLayer('minor_casing')) map.addLayer({ id: 'minor_casing', type: 'line', source: lay.source, 'source-layer': lay['source-layer'], filter: lay.filter, minzoom: 13,
    layout: lay.layout || {}, paint: { 'line-color': d ? 'rgb(30,31,34)' : 'rgb(196,196,196)', 'line-width': ['interpolate', ['exponential', 1.55], ['zoom'], 13, 2.8, 20, 23] } }, 'highway_minor');
}
function styleLabels() {
  const dark = S.theme === 'dark';
  for (const l of map.getStyle().layers) {
    if (l.type !== 'symbol' || !l.layout || !l.layout['text-field'] || l.id === 'motion') continue;
    map.setPaintProperty(l.id, 'text-color', dark ? '#f4f7fa' : '#0e1620');
    map.setPaintProperty(l.id, 'text-halo-color', dark ? 'rgba(8,12,17,0.95)' : 'rgba(255,255,255,0.95)');
    map.setPaintProperty(l.id, 'text-halo-width', 2);
    map.setPaintProperty(l.id, 'text-halo-blur', 0.4);
    map.setPaintProperty(l.id, 'text-opacity', 1);
    try {
      const ts = map.getLayoutProperty(l.id, 'text-size');
      if (typeof ts === 'number') map.setLayoutProperty(l.id, 'text-size', ts * 1.2);
      else if (Array.isArray(ts) && ts[0] === 'interpolate' && Array.isArray(ts[2]) && ts[2][0] === 'zoom') {
        const out = ts.slice(0, 3); let ok = true;
        for (let i = 3; i < ts.length; i += 2) { if (typeof ts[i + 1] !== 'number') { ok = false; break; } out.push(ts[i], ts[i + 1] * 1.2); }
        if (ok) map.setLayoutProperty(l.id, 'text-size', out);
      }
    } catch (e) { /* keep the original size */ }
  }
}
function setSatellite() {
  if (!map || !map.getLayer('overlay')) return;
  $('satcredit').hidden = !S.sat;
  if (!S.sat) { for (const id of ['sat-hi', 'sat-lo']) if (map.getLayer(id)) map.removeLayer(id); return; }
  if (!map.getSource('sat-lo')) map.addSource('sat-lo', { type: 'raster', tileSize: 256, maxzoom: 16,
    tiles: ['https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}'] });
  if (!map.getSource('sat-hi')) map.addSource('sat-hi', { type: 'raster', tileSize: 256, minzoom: 17, maxzoom: 19,
    tiles: ['https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer/exportImage?bbox={bbox-epsg-3857}&bboxSR=3857&imageSR=3857&size=256,256&format=jpg&f=image'] });
  if (!map.getLayer('sat-lo')) map.addLayer({ id: 'sat-lo', type: 'raster', source: 'sat-lo', paint: { 'raster-fade-duration': 150 } }, 'overlay');
  if (!map.getLayer('sat-hi')) map.addLayer({ id: 'sat-hi', type: 'raster', source: 'sat-hi', minzoom: 17, paint: { 'raster-fade-duration': 150 } }, 'overlay');
}
// The map scrolls around the world without end, but our data exists once (EarthTracker js/map/wrap.js): the radar image and the tint outside
// the radar area are drawn by this small WebGL layer at the copy of the world nearest the middle of the view.
const OVERLAY = {
  id: 'overlay', type: 'custom', renderingMode: '2d', veil: [0, 0, 0, 0],
  onAdd(m, gl) {
    const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); return o; };
    this.prog = gl.createProgram();
    gl.attachShader(this.prog, sh(gl.VERTEX_SHADER, 'attribute vec2 a_p; attribute vec2 a_t; uniform mat4 u_m; uniform float u_dx; varying vec2 v_t;'
      + 'void main() { v_t = a_t; gl_Position = u_m * vec4(a_p.x + u_dx, a_p.y, 0.0, 1.0); }'));
    gl.attachShader(this.prog, sh(gl.FRAGMENT_SHADER, 'precision mediump float; varying vec2 v_t; uniform sampler2D u_s; uniform vec4 u_c; uniform float u_tex; uniform float u_close;'
      + 'void main() { vec4 t = texture2D(u_s, v_t); float k = clamp((t.a - 0.62) / 0.2, 0.0, 1.0);'
      + 'gl_FragColor = u_tex > 0.5 ? t * u_c.a * mix(1.0, mix(0.3, 1.0, k), u_close) : u_c; }'));
    gl.linkProgram(this.prog);
    this.ubuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.ubuf);     // a unit square: the 1 km tiles are drawn with it
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 0, 1, 1, 0, 1]), gl.STATIC_DRAW);
    const C = COORDS.map(([lon, lat]) => maplibregl.MercatorCoordinate.fromLngLat({ lon, lat }));
    const x0 = C[0].x, x1 = C[1].x, y0 = C[0].y, y1 = C[2].y, W = 4;
    const quad = (a, b, c, d) => [a, c, 0, 0, b, c, 1, 0, a, d, 0, 1, b, c, 1, 0, b, d, 1, 1, a, d, 0, 1];
    this.buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([].concat(quad(x0, x1, y0, y1),
      quad(x0 - W, x0, -1, 2), quad(x1, x1 + W, -1, 2), quad(x0, x1, -1, y0), quad(x0, x1, y1, 2))), gl.STATIC_DRAW);
    this.gl = gl; this.map = m;
  },
  prerender(gl, matrix) { if (vid()) VID.pre(gl, matrix); },
  render(gl, matrix) {
    if (VID && !vid()) VID.stale();
    if (S.layer === 'snow') { this.renderSnow(gl, matrix); return; }
    const P = this.prog, z = this.map.getZoom(), mid = (COORDS[0][0] + COORDS[1][0]) / 2;
    gl.useProgram(P); gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
    const ap = gl.getAttribLocation(P, 'a_p'), at = gl.getAttribLocation(P, 'a_t');
    gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 2, gl.FLOAT, false, 16, 0);
    gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 16, 8);
    gl.uniformMatrix4fv(gl.getUniformLocation(P, 'u_m'), false, matrix);
    gl.uniform1f(gl.getUniformLocation(P, 'u_dx'), Math.round((this.map.getCenter().lng - mid) / 360));
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    const [r, g, b, a] = this.veil;
    gl.uniform1f(gl.getUniformLocation(P, 'u_tex'), 0);
    gl.uniform4f(gl.getUniformLocation(P, 'u_c'), r / 255 * a, g / 255 * a, b / 255 * a, a);
    gl.drawArrays(gl.TRIANGLES, 6, 24);
    if (S.layer === 'clouds') { this.renderClouds(gl, matrix); return; }
    if (vid()) { VID.render(gl, matrix); return; }
    // more transparent when zoomed in: 0.82 at national view, 0.6 at zoom 9, 0.4 from zoom 15
    const op = z <= 5 ? 0.82 : z <= 9 ? 0.82 - (z - 5) / 4 * 0.22 : z <= 15 ? 0.6 - (z - 9) / 6 * 0.2 : 0.4;
    if (this.renderFine(gl, matrix, z, op)) return;
    this.renderCoarse(gl, matrix, z, op);
  },
  lut(gl) {        // the color table, shared by both layers
    const lk = S.palette + '/' + S.smooth; if (this.flutKey === lk) return;
    this.flut = this.flut || gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, this.flut);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 256, 4, 0, gl.RGBA, gl.UNSIGNED_BYTE, fineLut());
    for (const [p, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, p, v);
    this.flutKey = lk;
  },
  // the 4.4 km (regional) or 17.6 km (national) frames: the same smooth path in time as the 1 km layer (see finePair), each frame moved
  // along the motion to time T; frames that are not loaded yet are left out and the weights of the others scaled up
  renderCoarse(gl, matrix, z, op, clip) {
    const q = coarseQuad(S.T); if (!q) return;
    if (q.frames[1].kind === 'hour') { if (!clip) this.renderHours(gl, matrix, q, op); return; }
    const texs = q.frames.map((f) => coarseTex(S.level, f));
    // a frame of the change counts where its quad is not moved (the edge frame of a moving quad is left out) and its store hours are here
    const sp = q.flow ? { none: true } : storePair(q.frames), isT = q.frames.map((f) => f.kind === 'trans' && !q.flow && !!sp && !sp.none);
    let w = q.w.map((x, i) => (texs[i] && (q.frames[i].kind !== 'trans' || isT[i]) ? x : 0)); const sw = w[0] + w[1] + w[2] + w[3]; if (sw < 0.3) return;
    w = w.map((x) => x / sw);
    if (!this.cprog) this.cprog = coarseProgram(gl);
    const P = this.cprog, U = (n) => gl.getUniformLocation(P, n);
    this.lut(gl);
    const C = FN.rect || (fineSetupRect(), FN.rect);
    let nv = 6;
    if (clip) {        // the same image coordinates as the full rectangle, so each piece lines up with the rest of the image
      const v = [];
      for (const [a0, b0, a1, b1] of clip) {
        const x0 = Math.max(a0, C[0]), x1 = Math.min(a1, C[2]), y0 = Math.max(b0, C[1]), y1 = Math.min(b1, C[3]);
        if (x1 <= x0 || y1 <= y0) continue;
        const u = (x) => (x - C[0]) / (C[2] - C[0]), w2 = (y) => (y - C[1]) / (C[3] - C[1]);
        v.push(x0, y0, u(x0), w2(y0), x1, y0, u(x1), w2(y0), x0, y1, u(x0), w2(y1), x1, y0, u(x1), w2(y0), x1, y1, u(x1), w2(y1), x0, y1, u(x0), w2(y1));
      }
      if (!v.length) return;
      this.cbuf = this.cbuf || gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.cbuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(v), gl.DYNAMIC_DRAW); nv = v.length / 4;
    }
    gl.useProgram(P); if (!clip) gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
    const ap = gl.getAttribLocation(P, 'a_p'), at = gl.getAttribLocation(P, 'a_t');
    gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 2, gl.FLOAT, false, 16, 0);
    gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 16, 8);
    gl.uniformMatrix4fv(U('u_m'), false, matrix);
    gl.uniform1f(U('u_dx'), Math.round((this.map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360));
    const fl = coarseFlow(q.flow);
    gl.uniform4f(U('u_w'), ...w); gl.uniform4f(U('u_o'), ...q.frames.map((f) => (f.minutes - S.T) / 10)); gl.uniform1f(U('u_hf'), fl ? 1 : 0);
    gl.uniform2f(U('u_sc'), 1 / (C[2] - C[0]), 1 / (C[3] - C[1]));
    gl.uniform1f(U('u_op'), op); gl.uniform1f(U('u_close'), Math.min(1, Math.max(0, (z - 10) / 4)));
    texs.forEach((t, i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t || texs.find(Boolean)); gl.uniform1i(U('u_s' + i), i); });
    // unit 4: the motion, or (a quad of the change, never moved) the store's kind and level
    gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, fl || (sp && sp.tex) || texs.find(Boolean)); gl.uniform1i(U('u_f'), 4); gl.uniform1i(U('u_k'), 4);
    gl.uniform4f(U('u_tr'), ...isT.map((x) => (x ? 1 : 0))); gl.uniform4f(U('u_one'), ...q.frames.map((f) => (f.one ? 1 : 0)));
    if (sp && sp.tex) {
      const wt = isT.reduce((s0, x, i) => s0 + (x ? w[i] : 0), 0), wb = sp.hB !== sp.hA ? isT.reduce((s0, x, i) => s0 + (x && q.frames[i].hour === sp.hB ? w[i] : 0), 0) : 0;
      const SM = S.meta.storemap, b = S.meta.bounds, my = (la) => Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360)), [l1, l2] = lccUniforms(SM.grid);
      gl.uniform1f(U('u_kb'), wt > 0 ? wb / wt : 0); gl.uniform4f(U('u_mb'), b.west, b.east, my(b.north), my(b.south));
      gl.uniform4f(U('u_l1'), ...l1); gl.uniform4f(U('u_l2'), ...l2); gl.uniform2f(U('u_ln'), SM.grid.nx, SM.grid.ny);
    }
    gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, this.flut); gl.uniform1i(U('u_lut'), 5);
    bindPrecip(gl, U, S.level, this.flut);
    gl.drawArrays(gl.TRIANGLES, 0, nv);
    gl.activeTexture(gl.TEXTURE0);
  },
  // the store's two hours either side of T (rule 3; see hourProgram), on the radar rectangle
  renderHours(gl, matrix, q, op) {
    const A = q.frames[1], B = q.frames[2].kind === 'hour' ? q.frames[2] : A;
    // while the hours at T load, the last hour drawn stays on the map (its first hour, unmoved), rather than none
    let st = storeTex(A.hour, B.hour), fl = st && (B === A ? { none: true } : storeFlow(A.hour)), a = B === A ? 0 : q.a;
    if (st && fl) this.lastHr = st; else if (this.lastHr && !this.lastHr.gone) { st = this.lastHr; fl = { none: true }; a = 0; } else return;
    if (!this.hprog) this.hprog = hourProgram(gl);
    const P = this.hprog, U = (n) => gl.getUniformLocation(P, n);
    this.lut(gl);
    gl.useProgram(P); gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
    const ap = gl.getAttribLocation(P, 'a_p'), at = gl.getAttribLocation(P, 'a_t');
    gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 2, gl.FLOAT, false, 16, 0);
    gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 16, 8);
    gl.uniformMatrix4fv(U('u_m'), false, matrix);
    gl.uniform1f(U('u_dx'), Math.round((this.map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360));
    const SM = S.meta.storemap, b = S.meta.bounds, my = (la) => Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360)), [l1, l2] = lccUniforms(SM.grid);
    gl.uniform4f(U('u_mb'), b.west, b.east, my(b.north), my(b.south));
    gl.uniform4f(U('u_l1'), ...l1); gl.uniform4f(U('u_l2'), ...l2); gl.uniform2f(U('u_ln'), SM.grid.nx, SM.grid.ny);
    gl.uniform1f(U('u_a'), a); gl.uniform1f(U('u_op'), op); gl.uniform1f(U('u_hf'), fl.none ? 0 : 1); gl.uniform1f(U('u_sh'), SHADE === 1 ? 1 : SHADE === 3 ? 2 : 0);
    gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, st.tex); gl.uniform1i(U('u_k'), 4);
    gl.activeTexture(gl.TEXTURE6); gl.bindTexture(gl.TEXTURE_2D, fl.none ? st.tex : fl); gl.uniform1i(U('u_f'), 6);
    gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, this.flut); gl.uniform1i(U('u_lut'), 5);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    gl.activeTexture(gl.TEXTURE0);
  },
  // the cloud images either side of T and their neighbors, each moved along the cloud motion to time T and blended with the same cubic
  // B-spline in time as the radar. Under them, a slate shade over the map (stronger in the light theme) makes white clouds stand out.
  renderClouds(gl, matrix) {
    const q = satQuad(S.T); if (!q) return;
    const A = q.frames[1], B = q.frames[2], a = q.a;
    // the forecast hours: the store's cloud cover; from the newest image to the first hour, the image fades into the cover
    const gc = A.cover ? 1 : B.cover ? a : 0;
    if (gc < 1) this.renderSat(gl, matrix, q, 1 - gc);
    if (gc > 0) this.renderCover(gl, matrix, A.cover ? A : B, B.cover ? B : A, A.cover ? a : 0, gc);
  },
  renderCover(gl, matrix, A, B, a, ga) {
    let st = storeTex(A.hour, B.hour, S.meta, 'cover');          // while loading, the last cover drawn (its first hour), as renderHours
    if (st) this.lastCv = st; else if (this.lastCv && !this.lastCv.gone) { st = this.lastCv; a = 0; B = A; } else return;
    if (!this.cvprog) this.cvprog = coverProgram(gl);
    const P = this.cvprog, U = (n) => gl.getUniformLocation(P, n), R = this.satBuf(gl);
    gl.useProgram(P); gl.bindBuffer(gl.ARRAY_BUFFER, this.sbuf);
    const ap = gl.getAttribLocation(P, 'a_p'), at = gl.getAttribLocation(P, 'a_t');
    gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 2, gl.FLOAT, false, 16, 0);
    gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 16, 8);
    gl.uniformMatrix4fv(U('u_m'), false, matrix);
    gl.uniform1f(U('u_dx'), Math.round((this.map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360));
    const SM = S.meta.storemap, unm = (y) => 2 * Math.atan(Math.exp(Math.PI * (1 - 2 * y))) * 180 / Math.PI - 90, my = (la) => Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360));
    const [l1, l2] = lccUniforms(SM.grid);
    gl.uniform4f(U('u_mb'), R[0] * 360 - 180, R[2] * 360 - 180, my(unm(R[1])), my(unm(R[3])));
    gl.uniform4f(U('u_l1'), ...l1); gl.uniform4f(U('u_l2'), ...l2); gl.uniform2f(U('u_ln'), SM.grid.nx, SM.grid.ny);
    gl.uniform1f(U('u_a'), A === B ? 0 : a); gl.uniform1f(U('u_ga'), ga); gl.uniform1f(U('u_dim'), S.theme === 'dark' ? 0.15 : 0.5);
    gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, st.tex); gl.uniform1i(U('u_k'), 4);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    gl.activeTexture(gl.TEXTURE0);
  },
  satBuf(gl) {      // the cloud images cover the radar rectangle and a margin around it
    const R = satRect();
    if (this.sbufKey !== R.join()) {
      const quad = (x0, x1, y0, y1) => [x0, y0, 0, 0, x1, y0, 1, 0, x0, y1, 0, 1, x1, y0, 1, 0, x1, y1, 1, 1, x0, y1, 0, 1];
      this.sbuf = this.sbuf || gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.sbuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(quad(R[0], R[2], R[1], R[3])), gl.STATIC_DRAW); this.sbufKey = R.join();
    }
    return R;
  },
  renderSat(gl, matrix, q, ga) {
    const lv = satLevel(), texs = q.frames.map((f) => satTex(lv, f)), a = q.a;
    let w = [(1 - a) ** 3 / 6, (3 * a ** 3 - 6 * a * a + 4) / 6, (-3 * a ** 3 + 3 * a * a + 3 * a + 1) / 6, a ** 3 / 6];
    w = w.map((x, i) => (texs[i] ? x : 0)); const sw = w[0] + w[1] + w[2] + w[3]; if (sw < 0.3) return;
    w = w.map((x) => x / sw);
    if (!this.sprog) this.sprog = cloudProgram(gl);
    const P = this.sprog, U = (n) => gl.getUniformLocation(P, n), R = satRect();
    if (this.sbufKey !== R.join()) {      // the cloud images cover the radar rectangle and a margin around it
      const quad = (x0, x1, y0, y1) => [x0, y0, 0, 0, x1, y0, 1, 0, x0, y1, 0, 1, x1, y0, 1, 0, x1, y1, 1, 1, x0, y1, 0, 1];
      this.sbuf = this.sbuf || gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.sbuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(quad(R[0], R[2], R[1], R[3])), gl.STATIC_DRAW); this.sbufKey = R.join();
    }
    gl.useProgram(P); gl.bindBuffer(gl.ARRAY_BUFFER, this.sbuf);
    const ap = gl.getAttribLocation(P, 'a_p'), at = gl.getAttribLocation(P, 'a_t');
    gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 2, gl.FLOAT, false, 16, 0);
    gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 16, 8);
    gl.uniformMatrix4fv(U('u_m'), false, matrix);
    gl.uniform1f(U('u_dx'), Math.round((this.map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360));
    gl.uniform4f(U('u_w'), ...w); gl.uniform1f(U('u_dim'), S.theme === 'dark' ? 0.15 : 0.5); gl.uniform1f(U('u_ga'), ga);
    gl.uniform4f(U('u_o'), ...q.frames.map((f) => (f.t - S.T) / 10));
    gl.uniform2f(U('u_sc'), 1 / (R[2] - R[0]), 1 / (R[3] - R[1]));
    gl.uniform1f(U('u_hp'), 0.5 / (2 * S.meta.sat.levels[lv].height));
    const fl = satFlow(q.flow); gl.uniform1f(U('u_hf'), fl ? 1 : 0);
    texs.forEach((t, i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t || texs.find(Boolean)); gl.uniform1i(U('u_s' + i), i); });
    gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, fl || texs.find(Boolean)); gl.uniform1i(U('u_f'), 4);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    gl.activeTexture(gl.TEXTURE0);
  },
  // the snow map chosen (snow on the ground, or snowfall in the past or next 24 to 72 hours): one image, colored by the snowfall scale
  renderSnow(gl, matrix) {
    const e = snowEntry(); if (!e) return;
    const lv = S.level === 'national' ? 'n' : 'r', t = snowTex(e.file, lv); if (!t) return;
    if (!this.nprog) this.nprog = snowProgram(gl);
    const P = this.nprog, U = (n) => gl.getUniformLocation(P, n), R = snowRect();
    if (this.nbufKey !== R.join()) {
      const quad = (x0, x1, y0, y1) => [x0, y0, 0, 0, x1, y0, 1, 0, x0, y1, 0, 1, x1, y0, 1, 0, x1, y1, 1, 1, x0, y1, 0, 1];
      this.nbuf = this.nbuf || gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.nbuf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(quad(R[0], R[2], R[1], R[3])), gl.STATIC_DRAW); this.nbufKey = R.join();
    }
    if (!this.nlut) {
      this.nlut = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, this.nlut);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 256, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, snowLut());
      for (const [p, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, p, v);
    }
    gl.useProgram(P); gl.bindBuffer(gl.ARRAY_BUFFER, this.nbuf);
    const ap = gl.getAttribLocation(P, 'a_p'), at = gl.getAttribLocation(P, 'a_t');
    gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 2, gl.FLOAT, false, 16, 0);
    gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 16, 8);
    gl.uniformMatrix4fv(U('u_m'), false, matrix);
    gl.uniform1f(U('u_dx'), Math.round((this.map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360));
    gl.uniform1f(U('u_op'), 0.8);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.uniform1i(U('u_s'), 0);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, this.nlut); gl.uniform1i(U('u_lut'), 1);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    gl.activeTexture(gl.TEXTURE0);
  },
  // version 2: the 1 km frames either side of the time S.T, each moved part of the way along the motion between them and blended
  // The 1 km frames end at 2 hours, where the 4.4 km frames go on. Over the last 15 minutes the view fades from one to the other: the 4.4 km
  // image is drawn under the 1 km one with opacities that add up, where both have echo, to the usual opacity.
  renderFine(gl, matrix, z, op) {
    const plan = this.finePlan(gl, z); if (!plan) return false;
    const last = FN.frames[FN.frames.length - 1].t, k = Math.max(0, Math.min(1, (S.T - (last - FINE_FADE)) / FINE_FADE));
    if (k > 0) { this.renderCoarse(gl, matrix, z, op * k / (1 - op * (1 - k))); op *= 1 - k; }
    this.drawFine(gl, matrix, z, op, plan);
    return true;
  },
  finePlan(gl, z) {           // what can be drawn at 1 km now (null: nothing); starts loading what is missing
    const fm = S.meta && S.meta.fine; if (!fm || z < DETAIL_MIN || !FN.frames.length) return null;
    const pr = finePair(S.T); if (!pr || S.T > FN.frames[FN.frames.length - 1].t + 0.01) return null;
    const { A0, A, B, B1 } = pr, dx = Math.round((this.map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360);
    if (!fineBase([A, B])) return null;
    fineEmpty(gl);
    const base0 = A0 !== A && fineBase([A0]), base1 = B1 !== B && fineBase([B1]);
    // each tile on screen is drawn at 1 km once both frames either side of T are loaded there; the neighbors A0 and B1 join the blend
    // in the tiles where they are loaded too. Tiles still loading show the 4.4 km image, so moving the map never blurs what was sharp.
    const draw = [], wait = [];
    for (const t of fineTiles([A0, A, B, B1], dx)) {
      const okA = fineTileOk(A, t, true), okB = fineTileOk(B, t, true);
      if (!okA || !okB) { wait.push(t); continue; }
      draw.push([t, base0 && fineTileOk(A0, t, true), base1 && fineTileOk(B1, t, true)]);
    }
    if (!draw.length) return null;       // nothing at 1 km yet (a new area): the 4.4 km image everywhere
    if (!S.playing) for (const t of fineTiles([A, B], dx, 1)) { fineTileOk(A, t, true); fineTileOk(B, t, true); }   // a ring beyond the view, for small moves
    return { pr, dx, draw, wait };
  },
  drawFine(gl, matrix, z, op, { pr, dx, draw, wait }) {
    const { A0, A, B, B1 } = pr, a = S.morph ? pr.a : (pr.a < 1 ? 0 : 1);
    if (!this.fprog) this.fprog = fineProgram(gl);
    const P = this.fprog, U = (n) => gl.getUniformLocation(P, n);
    this.lut(gl);
    gl.useProgram(P); gl.bindBuffer(gl.ARRAY_BUFFER, this.ubuf);
    const at = gl.getAttribLocation(P, 'a_t'); gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 8, 0);
    gl.uniformMatrix4fv(U('u_m'), false, matrix); gl.uniform1f(U('u_dx'), dx);
    gl.uniform1f(U('u_op'), op); gl.uniform1f(U('u_close'), Math.min(1, Math.max(0, (z - 10) / 4)));
    // weights of A0, A, B, B1 (uniform cubic B-spline at a; with smoothing in time off, A and B only) and their times from T in 10 minutes
    const w = S.tsm ? [(1 - a) ** 3 / 6, (3 * a ** 3 - 6 * a * a + 4) / 6, (-3 * a ** 3 + 3 * a * a + 3 * a + 1) / 6, a ** 3 / 6] : [0, 1 - a, a, 0];
    gl.uniform4f(U('u_o'), ...[A0, A, B, B1].map((f) => (f.t - S.T) / 10));
    gl.uniform1f(U('u_bs'), S.smooth === 'off' ? 0 : 1);
    const C = FN.rect; gl.uniform4f(U('u_fr'), C[0], C[1], C[2], C[3]);
    gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, this.flut); gl.uniform1i(U('u_lut'), 3);
    gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, FN.flowTex.get(B.flow)); gl.uniform1i(U('u_f'), 2);
    gl.uniform1i(U('u_a'), 0); gl.uniform1i(U('u_b'), 1); gl.uniform1i(U('u_a0'), 4); gl.uniform1i(U('u_b1'), 5);
    const lightOn = bindPrecip(gl, U, 'regional', this.flut);
    const n = 2 ** DETAIL_Z, ur = U('u_r'), uw = U('u_w');
    for (const [t, has0, has1] of draw) {
      const wt = [has0 ? w[0] : 0, w[1], w[2], has1 ? w[3] : 0], sw = wt[0] + wt[1] + wt[2] + wt[3];
      gl.uniform4f(uw, ...wt.map((x) => x / sw));
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, fineTex(A, t)); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, fineTex(B, t));
      gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, fineTex(has0 ? A0 : A, t)); gl.activeTexture(gl.TEXTURE5); gl.bindTexture(gl.TEXTURE_2D, fineTex(has1 ? B1 : B, t));
      const [x, y] = t.split('/').map(Number); gl.uniform4f(ur, x / n, y / n, (x + 1) / n, (y + 1) / n);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
    }
    gl.activeTexture(gl.TEXTURE0);
    // tiles still loading, and, while the learned precipitation is drawn, the tiles with no 1 km echo (which it can cover): the 4.4 km image
    const rest = lightOn ? fineTilesAll(dx).filter((t) => !draw.some((d) => d[0] === t) && !wait.includes(t)) : [];
    if (wait.length || rest.length) this.renderCoarse(gl, matrix, z, op, wait.concat(rest).map((t) => { const [x, y] = t.split('/').map(Number); return [x / n, y / n, (x + 1) / n, (y + 1) / n]; }));
  },
  onRemove() { if (VID) VID.lost(); this.gl = null; this.fprog = null; this.cprog = null; this.sprog = null; SAT.tex.clear(); SAT.loading = {}; SAT.flow.clear(); this.sbuf = null; this.sbufKey = null; this.flut = null; this.flutKey = null; FN.tex.clear(); FN.flowTex.clear(); FN.empty = null; CT.tex.clear(); CT.flow.clear(); PT.tex.clear(); PT.loading = {}; PT.blob.clear(); },
};
// ---- 1 km files in the R2 bucket: each starts with an index, read first; then only the tiles on screen, by range requests ----
const DETAIL_MIN = 6;                                   // the map zoom where the tiles take over from the 4.4 km image
const FINE_FADE = 15;                                   // minutes over which the 1 km frames fade into the 4.4 km ones at their end
const DT = { idx: {}, ready: {} };
function detailIndex(file) {
  if (!DT.idx[file]) DT.idx[file] = (async () => {
    const get = async (n) => new Uint8Array(await (await fetch(`${DATA}/${file}`, { cache: 'no-store', headers: { Range: `bytes=0-${n - 1}` } })).arrayBuffer());
    let b = await get(16384); const n = +new TextDecoder().decode(b.subarray(0, 8));
    if (!(n > 0)) throw new Error('detail index');
    if (b.length < 8 + n) b = await get(8 + n);
    return (DT.ready[file] = JSON.parse(new TextDecoder().decode(b.subarray(8, 8 + n))));
  })().catch((e) => { delete DT.idx[file]; throw e; });
  return DT.idx[file];
}
// ---- version 2: every scan of the last hour and the forecast at 1 km; the loop is drawn as continuous motion ----------------
// Data: one file per scan and one per forecast run (pipeline/fine.py). Each file starts with an index; the page reads only the tiles on screen,
// keeps their compressed PNGs (small), and turns into textures only those of the frames being drawn and the next ones.
const DETAIL_Z = 6, FT_SIZE = 544, FT_AP = 16;
const FN = { frames: [], blob: new Map(), tex: new Map(), dec: {}, flowTex: new Map(), flowLoading: {}, empty: null, rect: null, cap: 160, held: 0 };
function fineFramesOf(M) {
  const fm = M && M.fine, out = []; if (!fm) return out;
  const t0 = Date.parse(M.issued);
  for (const sc of fm.scans) out.push({ t: (Date.parse(sc.time) - t0) / 60000, file: sc.file, key: sc.file, flow: sc.file });
  if (!S.raw) for (const L of fm.forecast.leads_all || fm.forecast.leads) out.push({ t: L, file: fm.forecast.file, lead: String(L), key: fm.forecast.file + '#' + L, flow: fm.forecast.file });
  return out.sort((a, b) => a.t - b.t);
}
function fineSetup() {
  FN.frames = fineFramesOf(S.meta);
  if (!FN.frames.length) return;
  const live = new Set(FN.frames.map((f) => f.file));        // forget the indexes of files that left the loop (a page can stay open for days)
  if (STAGE.meta) for (const f of fineFramesOf(STAGE.meta)) live.add(f.file);     // and keep those of a cycle loading in the background
  for (const k in DT.idx) if (!live.has(k)) { delete DT.idx[k]; delete DT.ready[k]; }
  fineSetupRect();
}
function fineSetupRect() { if (!FN.rect) { const C = COORDS.map(([lon, lat]) => maplibregl.MercatorCoordinate.fromLngLat({ lon, lat })); FN.rect = [C[0].x, C[0].y, C[1].x, C[2].y]; } }
// The frames either side of T (A, B), their neighbors (A0 before A, B1 after B) and the fraction of the way from A to B. The image at T is
// a cubic B-spline in time over these four, each moved along the motion to time T: a smooth path through the scans that evens out
// the changes from one scan to the next (the composite changes shape every 2 minutes), while each scan keeps its detail.
function finePair(T, F = FN.frames) {
  const n = F.length; if (!n) return null;
  const at = (i) => F[Math.max(0, Math.min(n - 1, i))];
  if (T <= F[0].t) return { A0: F[0], A: F[0], B: F[0], B1: F[0], a: 0, list: [F[0]] };
  for (let i = 0; i < n - 1; i++) if (T <= F[i + 1].t) {
    const A = F[i], B = F[i + 1], d = B.t - A.t, A0 = at(i - 1), B1 = at(i + 2);
    return { A0, A, B, B1, a: d > 0 ? (T - A.t) / d : 0, list: [...new Set([A0, A, B, B1])] };
  }
  const L = F[n - 1]; return { A0: L, A: L, B: L, B1: L, a: 0, list: [L] };
}
const fineIx = (fr) => DT.ready[fr.file];
const fineSet = (fr) => { const ix = fineIx(fr); return ix ? (fr.lead ? ix.frames[fr.lead] : ix.tiles) : null; };
function fineTiles(list, dx, m = 0) {     // tile keys on screen (and m tiles beyond each edge) that hold something in any frame of the list
  const b = map.getBounds(), n = 2 ** DETAIL_Z, out = [], sets = list.map(fineSet);
  const tx = (lon) => Math.floor(((lon - dx * 360) + 180) / 360 * n);
  const ty = (lat) => Math.floor((1 - Math.log(Math.tan(Math.PI / 4 + Math.max(-85, Math.min(85, lat)) * Math.PI / 360)) / Math.PI) / 2 * n);
  for (let x = tx(b.getWest()) - m; x <= tx(b.getEast()) + m; x++) for (let y = ty(b.getNorth()) - m; y <= ty(b.getSouth()) + m; y++) { const k = `${x}/${y}`; if (sets.some((s) => s && s[k])) out.push(k); }
  return out;
}
function fineTilesAll(dx) {      // every tile key on screen
  const b = map.getBounds(), n = 2 ** DETAIL_Z, out = [];
  const tx = (lon) => Math.floor(((lon - dx * 360) + 180) / 360 * n);
  const ty = (lat) => Math.floor((1 - Math.log(Math.tan(Math.PI / 4 + Math.max(-85, Math.min(85, lat)) * Math.PI / 360)) / Math.PI) / 2 * n);
  for (let x = tx(b.getWest()); x <= tx(b.getEast()); x++) for (let y = Math.max(0, ty(b.getNorth())); y <= Math.min(n - 1, ty(b.getSouth())); y++) out.push(`${x}/${y}`);
  return out;
}
function fineTex(fr, k) { const s = fineSet(fr); return s && s[k] ? FN.tex.get(fr.key + '|' + k) : FN.empty; }
// true when the frames of the list can be drawn; otherwise starts what is missing. With draw set, the textures are made from the stored PNGs.
function fineReady(list, dx, draw) {
  const gl = OVERLAY.gl; if (!gl || !fineBase(list)) return false;
  fineEmpty(gl);
  let ok = true;
  for (const t of fineTiles(list, dx)) for (const fr of list) if (!fineTileOk(fr, t, draw)) ok = false;
  return ok;
}
// the index and the motion field of each frame of the list; starts loading what is missing
function fineBase(list) {
  let ok = true;
  for (const fr of list) if (!fineIx(fr)) { ok = false; detailIndex(fr.file).then(() => map.triggerRepaint()).catch(() => {}); }
  if (!ok) return false;
  for (const fr of list) if (!FN.flowTex.has(fr.flow)) { loadFlow(fr.flow); ok = false; }
  return ok;
}
// true when the frame has no data in tile t or its texture is made (the texture then counts as just used); with draw set, starts making it
function fineTileOk(fr, t, draw) {
  const s = fineSet(fr); if (!s || !s[t]) return true;
  const key = fr.key + '|' + t;
  if (FN.tex.has(key)) { const x = FN.tex.get(key); FN.tex.delete(key); FN.tex.set(key, x); return true; }
  if (draw) makeTex(fr, t);
  return false;
}
function fineEmpty(gl) {      // the texture drawn for a tile where a frame has no data
  if (!FN.empty) { FN.empty = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, FN.empty); gl.texImage2D(gl.TEXTURE_2D, 0, gl.LUMINANCE_ALPHA, 1, 1, 0, gl.LUMINANCE_ALPHA, gl.UNSIGNED_BYTE, new Uint8Array([0, 255])); }
}
// range requests skip the browser's HTTP cache: Chrome fails some concurrent range requests to one large cached file
// (ERR_CACHE_OPERATION_NOT_SUPPORTED), and the page keeps what it reads in memory anyway
function tileBlob(fr, k) {
  const key = fr.key + '|' + k;
  if (!FN.blob.has(key)) {
    const [off, len] = fineSet(fr)[k];
    FN.blob.set(key, fetch(`${DATA}/${fr.file}`, { cache: 'no-store', headers: { Range: `bytes=${off}-${off + len - 1}` } }).then(async (r) => {
      let b = await r.blob(); if (r.status === 200 && b.size !== len) b = b.slice(off, off + len); return b;
    }).catch((e) => { FN.blob.delete(key); throw e; }));
    if (FN.blob.size > 3000) FN.blob.delete(FN.blob.keys().next().value);
  }
  return FN.blob.get(key);
}
function makeTex(fr, k) {
  const key = fr.key + '|' + k; if (FN.dec[key]) return FN.dec[key];
  return (FN.dec[key] = tileBlob(fr, k).then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).then((bmp) => {
    const gl = OVERLAY.gl; if (!gl) { bmp.close(); return; }
    const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.LUMINANCE_ALPHA, gl.LUMINANCE_ALPHA, gl.UNSIGNED_BYTE, bmp); bmp.close();
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.BROWSER_DEFAULT_WEBGL);
    for (const [p, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, p, v);
    FN.tex.set(key, t);
    while (FN.tex.size > FN.cap) { const [k0, t0] = FN.tex.entries().next().value; gl.deleteTexture(t0); FN.tex.delete(k0); }   // see canAdvance
    map.triggerRepaint();
  }).finally(() => { delete FN.dec[key]; }));
}
function loadFlow(file) {
  if (FN.flowLoading[file]) return;
  FN.flowLoading[file] = detailIndex(file).then(async (ix) => {
    const [off, len] = ix.flow;
    const r = await fetch(`${DATA}/${file}`, { cache: 'no-store', headers: { Range: `bytes=${off}-${off + len - 1}` } });
    let b = await r.blob(); if (r.status === 200 && b.size !== len) b = b.slice(off, off + len);
    const bmp = await createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }), gl = OVERLAY.gl; if (!gl) return;
    const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, bmp); bmp.close();
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.BROWSER_DEFAULT_WEBGL);
    for (const [p, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, p, v);
    FN.flowTex.set(file, t); map.triggerRepaint();
  }).catch(() => {}).finally(() => { delete FN.flowLoading[file]; });
}
// the color table of the 1 km layer, over 0 to 100 dBZ: the palette's 5 dBZ steps, or a continuous ramp through the same colors
function fineLut() {          // four rows: rain (the chosen palette), snow, hail, freezing rain or sleet (ice)
  return new Uint8Array([...lutRow(PALETTES[S.palette]), ...lutRow(PALETTES.snow), ...lutRow(PALETTES.hail), ...lutRow(PALETTES.ice)]);
}
function lutRow(pal) {
  const out = new Uint8Array(256 * 4), cols = pal.map(hex), smooth = S.smooth === 'ramp';
  const tier = (d) => d < 20 ? 170 : d < 30 ? 195 : 215, ss = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
  for (let i = 0; i < 256; i++) {
    const d = (i + 0.5) / 256 * 100;
    // below 10 dBZ: the lightest color with no opacity, not transparent black, so that the table's linear filtering does not darken the edge
    if (!smooth) { const c = cols[Math.max(0, Math.min(12, Math.floor((d - 10) / 5)))]; out.set([c[0], c[1], c[2], d < 10 ? 0 : tier(d)], i * 4); continue; }
    const u = Math.max(0, Math.min(12, (d - 12.5) / 5)), j = Math.min(11, Math.floor(u)), f = u - j, c = cols[j].map((v, q) => v + (cols[j + 1][q] - v) * f);
    const al = (170 + 45 * ss(15, 35, d)) * ss(7.5, 11.5, d);
    out.set([c[0], c[1], c[2], al], i * 4);
  }
  return out;
}
// ---- precipitation that the radar image leaves out (meta.precip, the learned estimate of precipitation now and its forecast to 90 minutes):
// where the radar shows less than 10 dBZ and the estimate shows precipitation, both layers draw the lightest color of its kind, snow where the
// frame's green channel (share of snow) is at least one half. The frames come every 5 minutes; between two the estimate is blended in time.
const PRECIP_GLSL = `uniform sampler2D u_p0; uniform sampler2D u_p1; uniform vec3 u_pw;
    float iceAt(vec2 uv) {          // freezing rain or sleet: the learned icing call (blue, threshold at 128), 0 to 1
      if (u_pw.z <= 0.0) return 0.0;
      vec4 a = texture2D(u_p0, uv), b = texture2D(u_p1, uv);
      float ca = step(0.5 / 255.0, a.r), cb = step(0.5 / 255.0, b.r), cw = u_pw.x * ca + u_pw.y * cb;
      if (cw < 0.01) return 0.0;
      return smoothstep(0.45, 0.55, (u_pw.x * ca * a.b + u_pw.y * cb * b.b) / cw) * smoothstep(0.3, 0.7, cw) * u_pw.z;
    }
    // our estimate where its frames cover the point (docs/SYSTEM.md 10.1: the map's type and timing equal the page's): x the share of snow,
    // y 1 where precipitation reaches the ground, z the weight of the frames (0 where they do not cover the point)
    vec3 oursAt(vec2 uv) {
      if (u_pw.z <= 0.0) return vec3(0.0);
      vec4 a = texture2D(u_p0, uv), b = texture2D(u_p1, uv);
      float ca = step(0.5 / 255.0, a.r), cb = step(0.5 / 255.0, b.r), cw = u_pw.x * ca + u_pw.y * cb;
      if (cw < 0.01) return vec3(0.0);
      float v = ((u_pw.x * ca * a.r + u_pw.y * cb * b.r) * 255.0 - cw) / (20.0 * cw);
      return vec3((u_pw.x * ca * a.g + u_pw.y * cb * b.g) / cw, smoothstep(0.45, 0.55, v), smoothstep(0.3, 0.7, cw) * u_pw.z);
    }
    vec4 lightPrecip(vec4 c, float dbz, vec2 uv, float ic) {
      if (u_pw.z <= 0.0) return c;
      vec4 a = texture2D(u_p0, uv), b = texture2D(u_p1, uv);
      float ca = step(0.5 / 255.0, a.r), cb = step(0.5 / 255.0, b.r), cw = u_pw.x * ca + u_pw.y * cb;
      if (cw < 0.01) return c;
      float v = ((u_pw.x * ca * a.r + u_pw.y * cb * b.r) * 255.0 - cw) / (20.0 * cw);     // code = 1 + 20 x value
      float sn = smoothstep(0.4, 0.6, (u_pw.x * ca * a.g + u_pw.y * cb * b.g) / cw);
      float e = smoothstep(0.45, 0.55, v) * smoothstep(0.3, 0.7, cw) * u_pw.z;
      vec4 l = mix(mix(texture2D(u_lut, vec2(0.125, 0.5 / 4.0)), texture2D(u_lut, vec2(0.125, 1.5 / 4.0)), sn), texture2D(u_lut, vec2(0.125, 3.5 / 4.0)), ic);
      // the lightest color where the radar's own color is weaker than it, and the opacity of the stronger of the two: blending the two by
      // reflectivity left both partly transparent from 9 to 10 dBZ, a dark ring along every 10 dBZ edge (visible in the smooth forecast frames)
      float k = (1.0 - clamp(c.a / max(l.a, 0.001), 0.0, 1.0)) * smoothstep(0.0, 0.05, e);
      return vec4(mix(c.rgb, l.rgb, k), max(c.a, e * l.a));
    }`;
const PT = { tex: new Map(), loading: {}, blob: new Map(), list: null, listKey: null };
// the learned frames of the whole loop: the "now" frames of the runs of the past hour (meta.precip.past), then this run's own (o0, f5 ...
// f120, and m<minutes> at the model hours, handed over to the HRRR as the radar layer is); each with its minutes from this run and its base
function precipFrames(M = S.meta) {
  const P = M && M.precip; if (!P || !Array.isArray(P.frames)) return [];
  if (S.raw) return [];             // the radar layer: the radar's own drawing, without our estimate
  const key = (P.base || '') + '|' + M.issued; if (PT.listKey === key) return PT.list;
  const t0 = Date.parse(M.issued), out = [], X = M.transition, tl = M._tlast;
  for (const e of P.past || []) { const m = (Date.parse(e.time) - t0) / 60000; if (Number.isFinite(m) && m < 0 && m >= -65) out.push({ base: e.base, name: 'o0', m }); }
  for (const n of P.frames) { const m = n === 'o0' ? 0 : +n.slice(1); if (Number.isFinite(m) && !(M._one && m > 120) && !(tl != null && m > 120 && m <= tl)) out.push({ base: P.base, name: n, m }); }
  if (tl != null) for (const n of X.frames) if (+n.slice(1) <= tl) out.push({ base: X.base, name: n, m: +n.slice(1) });
  PT.list = out.sort((a, b) => a.m - b.m); PT.listKey = key;
  return PT.list;
}
function precipTex(level, f) {        // a learned frame as a texture (red = code, green = snow share), or null while it loads
  const gl = OVERLAY.gl; if (!gl) return null;
  const k = level + '/' + f.base + f.name;
  if (PT.tex.has(k)) { const t = PT.tex.get(k); PT.tex.delete(k); PT.tex.set(k, t); return t; }      // used last, dropped last
  if (!PT.loading[k]) {
    if (!PT.blob.has(k)) PT.blob.set(k, fetch(`${DATA}/${f.base}${level}/${f.name}.png`).then((r) => { if (!r.ok) throw new Error('precip ' + r.status); return r.blob(); }));
    PT.loading[k] = PT.blob.get(k).then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).then((bmp) => {
      const gl = OVERLAY.gl; if (!gl) { bmp.close(); return; }
      PT.tex.set(k, texFromBitmap(gl, bmp, gl.RGB));
      while (PT.tex.size > (level === 'national' ? 80 : 20)) { const [k0, t0] = PT.tex.entries().next().value; gl.deleteTexture(t0); PT.tex.delete(k0); }
      if (map) map.triggerRepaint();
    }).catch(() => { PT.blob.delete(k); }).finally(() => { delete PT.loading[k]; });
    while (PT.blob.size > 120) PT.blob.delete(PT.blob.keys().next().value);
  }
  return null;
}
// the two learned frames either side of the time T and their weights; null when there is nothing to draw. A run of the past hour without
// the learned type is bridged by its neighbors.
function precipPair(T, level, M = S.meta) {
  const F = precipFrames(M); if (!F.length) return null;
  const first = F[0], last = F[F.length - 1];
  const k = T < first.m ? 1 - (first.m - T) / 5 : T > last.m ? (M._one ? (T - last.m <= 30 ? 1 : 0) : 1 - (T - last.m) / 5) : 1; if (k <= 0) return null;       // with the one field, our last frame stays with the radar frames it belongs to while they fade
  let i = 0; while (i < F.length - 1 && T > F[i + 1].m) i++;
  const A = F[i], B = F[Math.min(F.length - 1, i + 1)], a = B.m > A.m ? Math.max(0, Math.min(1, (T - A.m) / (B.m - A.m))) : 0;
  const ta = precipTex(level, A), tb = precipTex(level, B);
  if (F[i + 2]) precipTex(level, F[i + 2]);
  if (!ta && !tb) return null;
  return { ta: ta || tb, tb: tb || ta, w: ta && tb ? [1 - a, a] : [1, 0], k: Math.min(1, k) };
}
function precipReady(T, level) {      // the learned frames either side of T are loaded (or none is drawn at T); the clock waits for them as for the radar
  if (S.layer !== 'precip') return true;
  const F = precipFrames(); if (!F.length || T < F[0].m - 5 || T > F[F.length - 1].m + 5) return true;
  let i = 0; while (i < F.length - 1 && T > F[i + 1].m) i++;
  const a = !!precipTex(level, F[i]), b = !!precipTex(level, F[Math.min(F.length - 1, i + 1)]);
  return a && b;
}
function bindPrecip(gl, U, level, spare) {          // texture units 6 and 7; true when the learned precipitation is drawn
  const p = S.layer === 'precip' ? precipPair(S.T, level) : null;
  gl.activeTexture(gl.TEXTURE6); gl.bindTexture(gl.TEXTURE_2D, p ? p.ta : spare); gl.uniform1i(U('u_p0'), 6);
  gl.activeTexture(gl.TEXTURE7); gl.bindTexture(gl.TEXTURE_2D, p ? p.tb : spare); gl.uniform1i(U('u_p1'), 7);
  gl.uniform3f(U('u_pw'), p ? p.w[0] : 0, p ? p.w[1] : 0, p ? p.k : 0);
  return !!p;
}
function fineProgram(gl) {
  const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(o)); return o; };
  const P = gl.createProgram();
  gl.attachShader(P, sh(gl.VERTEX_SHADER, 'attribute vec2 a_t; uniform mat4 u_m; uniform vec4 u_r; uniform float u_dx; varying vec2 v_t;'
    + 'void main() { v_t = a_t; gl_Position = u_m * vec4(mix(u_r.x, u_r.z, a_t.x) + u_dx, mix(u_r.y, u_r.w, a_t.y), 0.0, 1.0); }'));
  gl.attachShader(P, sh(gl.FRAGMENT_SHADER, `precision highp float; varying vec2 v_t;
    uniform vec4 u_r; uniform vec4 u_fr; uniform sampler2D u_a0; uniform sampler2D u_a; uniform sampler2D u_b; uniform sampler2D u_b1;
    uniform sampler2D u_f; uniform sampler2D u_lut; uniform vec4 u_w; uniform vec4 u_o; uniform float u_op; uniform float u_close; uniform float u_bs;
    ${PRECIP_GLSL}
    const float TS = ${FT_SIZE}.0; const float AP = ${FT_AP}.0; const float CS = ${FT_SIZE - 2 * FT_AP}.0;
    vec2 tuv(vec2 w) { return ((w - u_r.xy) / (u_r.zw - u_r.xy) * CS + AP) / TS; }
    // cubic B-spline from four bilinear reads (smooth edges without the blocks of single cells); lo = the lowest alpha of the reads, which
    // marks the edge of a hail area (there the alpha passes the snow value on its way from rain to hail)
    vec4 samp(sampler2D s, vec2 uv, out float lo) {
      if (u_bs < 0.5) { vec4 c = texture2D(s, uv); lo = c.a; return c; }
      vec2 p = uv * TS - 0.5; vec2 i = floor(p); vec2 f = p - i; vec2 f2 = f * f; vec2 f3 = f2 * f;
      vec2 w0 = (1.0 - 3.0 * f + 3.0 * f2 - f3) / 6.0; vec2 w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0;
      vec2 w2 = (1.0 + 3.0 * f + 3.0 * f2 - 3.0 * f3) / 6.0; vec2 w3 = f3 / 6.0;
      vec2 g0 = w0 + w1; vec2 g1 = w2 + w3; vec2 h0 = (i - 1.0 + w1 / g0 + 0.5) / TS; vec2 h1 = (i + 1.0 + w3 / g1 + 0.5) / TS;
      vec4 a = texture2D(s, h0), b = texture2D(s, vec2(h1.x, h0.y)), c = texture2D(s, vec2(h0.x, h1.y)), d = texture2D(s, h1);
      lo = min(min(a.a, b.a), min(c.a, d.a));
      return g0.y * (g0.x * a + g1.x * b) + g1.y * (g0.x * c + g1.x * d);
    }
    void main() {
      vec2 w = mix(u_r.xy, u_r.zw, v_t);
      vec2 v = (texture2D(u_f, (w - u_fr.xy) / (u_fr.zw - u_fr.xy)).rg * 255.0 - 128.0) * 0.5 / ${2 ** 6 * 512}.0;   // motion per 10 minutes
      float l0, l1, l2, l3;
      vec4 m = u_w.y * samp(u_a, tuv(w + u_o.y * v), l1) + u_w.z * samp(u_b, tuv(w + u_o.z * v), l2);
      m += u_w.x * samp(u_a0, tuv(w + u_o.x * v), l0) + u_w.w * samp(u_b1, tuv(w + u_o.w * v), l3);
      vec4 l = vec4(l0, l1, l2, l3); float edge = dot(u_w, step(l, vec4(250.0 / 255.0)) * step(vec4(150.0 / 255.0), l));   // not at the edge of coverage (alpha 0)
      float dbz = 5.0 + (m.r * 255.0 - 1.0) * 0.5;
      float u = (1.0 - m.a) * 255.0;          // alpha 255 rain, 254 snow, 204 rain mixed with hail (see pipeline/fine.py)
      float sn = smoothstep(0.35, 0.65, u) * (1.0 - smoothstep(1.35, 1.65, u)) * (1.0 - edge);
      float hl = smoothstep(2.0, 40.0, u) * smoothstep(38.0, 42.0, dbz);
      float x = clamp(dbz / 100.0, 0.0, 1.0);
      vec2 puv = (w - u_fr.xy) / (u_fr.zw - u_fr.xy); float ic = iceAt(puv);
      vec3 o = oursAt(puv); sn = mix(sn, smoothstep(0.4, 0.6, o.x), o.z);       // the type is ours where our frames cover the point
      vec4 c = mix(mix(mix(texture2D(u_lut, vec2(x, 0.5 / 4.0)), texture2D(u_lut, vec2(x, 1.5 / 4.0)), sn), texture2D(u_lut, vec2(x, 3.5 / 4.0)), ic), texture2D(u_lut, vec2(x, 2.5 / 4.0)), hl);
      c = lightPrecip(c, dbz, puv, ic);
      c.a *= 1.0 - o.z * (1.0 - o.y);      // rule 1: where our frames cover the point, only our wet state is drawn (the radar layer has none)
      float k = clamp((c.a - 0.62) / 0.2, 0.0, 1.0);
      float a = c.a * smoothstep(0.3, 0.7, m.a) * u_op * mix(1.0, mix(0.3, 1.0, k), u_close);
      gl_FragColor = vec4(c.rgb * a, a);
    }`));
  gl.linkProgram(P); if (!gl.getProgramParameter(P, gl.LINK_STATUS)) console.error(gl.getProgramInfoLog(P));
  return P;
}
// ---- the 4.4 km and 17.6 km frames as data (1 + dBZ per pixel, 0 = no coverage), colored and moved along the motion on the GPU ----
const CT = { tex: new Map(), loading: {}, flow: new Map(), flowLoading: {}, cap: 48 };
// the frames of a quad can be drawn: the radar images, the motion and the store's hours they need
function quadReady(q, level, M = S.meta) {
  if (q.frames[1].kind === 'hour') return !!storeTex(q.frames[1].hour, (q.frames[2].kind === 'hour' ? q.frames[2] : q.frames[1]).hour, M) && !!storeFlow(q.frames[1].hour, M);
  return q.frames.every((f) => f.kind === 'hour' || coarseTex(level, f, M)) && (!M.long || !q.flow || !!coarseFlow(q.flow, M)) && (!!q.flow || !!storePair(q.frames, M));
}
function frameLoad(level, f, M = S.meta) { if (f.kind === 'hour') { storeHour(f.hour, M); storeFlow(f.hour, M); } else coarseTex(level, f, M); }
function coarseQuad(T, F = S.frames) {      // the frames around T (as finePair) and the motion that carries them: the radar forecast's, or the model hour's
  const n = F.length; if (!n) return null;
  const at = (i) => F[Math.max(0, Math.min(n - 1, i))];
  let i = 0; while (i < n - 2 && T > F[i + 1].minutes) i++;
  const A = F[i], B = F[i + 1] || A, d = B.minutes - A.minutes, a = Math.max(0, Math.min(1, d > 0 ? (T - A.minutes) / d : 0));
  const w = S.tsm ? [(1 - a) ** 3 / 6, (3 * a ** 3 - 6 * a * a + 4) / 6, (-3 * a ** 3 + 3 * a * a + 3 * a + 1) / 6, a ** 3 / 6] : [0, 1 - a, a, 0];
  // the change to the NBM and the store's hours are not moved: no motion from its first frame to the model hours
  return { frames: [at(i - 1), A, B, at(i + 2)], w, a, flow: B.kind === 'model' ? (A.kind === 'trans' ? null : B.flow) : B.kind === 'trans' || B.kind === 'hour' ? null : 'fc' };
}
// ---- the store's kind and level per hour on its own grid (pipeline/store.py reg_code; meta.storemap), for the change to the NBM: the map
// draws each point in the kind and level of the store cell the Worker reads there (worker/index.js lccIJ, rounded), as at the place --------
const SMT = { data: new Map(), loading: {}, tex: new Map(), flow: new Map(), flowLoading: {} };
function storeHour(h, M = S.meta, sub = 'base') {        // the hour's values (one byte per cell, row 0 the grid's first row), or null while loading
  const SM = M.storemap, i = SM.hours.map(Date.parse).indexOf(h); if (i < 0 || !SM[sub]) return null;
  const k = SM[sub] + SM.names[i];
  if (SMT.data.has(k)) return SMT.data.get(k);
  if (!SMT.loading[k]) SMT.loading[k] = fetch(`${DATA}/${k}.png`).then((r) => { if (!r.ok) throw new Error('store map ' + r.status); return r.blob(); })
    .then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).then((bmp) => {
      const c = new OffscreenCanvas(bmp.width, bmp.height), x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(bmp, 0, 0);
      const d = x.getImageData(0, 0, bmp.width, bmp.height).data, a = new Uint8Array(d.length / 4); bmp.close();
      for (let p = 0, q = 0; q < a.length; p += 4, q++) a[q] = d[p];
      SMT.data.set(k, a); while (SMT.data.size > 10) SMT.data.delete(SMT.data.keys().next().value);
      if (map) map.triggerRepaint();
    }).catch(() => {}).finally(() => { delete SMT.loading[k]; });
  return null;
}
// the motion of the chance from an hour to the next (pipeline/store.py hour_flows: cells per hour on a grid of half the size): a texture,
// {none: true} where the store has none (the NBM's 6-hour chances: blended in place), or null while it loads
function storeFlow(h, M = S.meta) {
  const SM = M.storemap, i = SM.hours.map(Date.parse).indexOf(h), nm = SM.names[i], gl = OVERLAY.gl;
  if (i < 0 || !SM.flow || !(SM.flow_names || []).includes(nm)) return { none: true };
  const k = SM.flow + nm;
  if (SMT.flow.has(k)) return SMT.flow.get(k);
  if (!SMT.flowLoading[k] && gl) SMT.flowLoading[k] = fetch(`${DATA}/${k}.png`).then((r) => { if (!r.ok) throw new Error('store flow ' + r.status); return r.blob(); })
    .then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).then((bmp) => {
      const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
      gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, bmp); bmp.close();
      gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.BROWSER_DEFAULT_WEBGL);
      for (const [p, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, p, v);
      SMT.flow.set(k, t);
      while (SMT.flow.size > 6) { const [k0, t0] = SMT.flow.entries().next().value; gl.deleteTexture(t0); SMT.flow.delete(k0); }
      if (map) map.triggerRepaint();
    }).catch(() => {}).finally(() => { delete SMT.flowLoading[k]; });
  return null;
}
// the store texture for the frames of a quad: the first and the last hour among its frames of the change (luminance and alpha), or null
// while they load; {none: true} when the quad has none
function storePair(frames, M = S.meta) {
  const tf = frames.filter((f) => f.kind === 'trans'); if (!tf.length || !M.storemap) return { none: true };
  return storeTex(tf[0].hour, tf[tf.length - 1].hour, M);
}
// the store's values of two hours as one texture (luminance the first, alpha the second; nearest cell), or null while they load
function storeTex(hA, hB, M = S.meta, sub = 'base') {
  const gl = OVERLAY.gl, key = M.storemap[sub] + hA + '|' + hB;
  if (SMT.tex.has(key)) return SMT.tex.get(key);
  const a = storeHour(hA, M, sub), b = storeHour(hB, M, sub); if (!a || !b || !gl) return null;
  const g = M.storemap.grid, n = g.nx * g.ny, ab = new Uint8Array(2 * n);
  for (let q = 0; q < n; q++) { ab[2 * q] = a[q]; ab[2 * q + 1] = b[q]; }
  const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.LUMINANCE_ALPHA, g.nx, g.ny, 0, gl.LUMINANCE_ALPHA, gl.UNSIGNED_BYTE, ab); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
  for (const [p, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, p, v);
  const v = { tex: t, hA, hB }; SMT.tex.set(key, v);
  while (SMT.tex.size > 4) { const [k0, v0] = SMT.tex.entries().next().value; gl.deleteTexture(v0.tex); v0.gone = true; SMT.tex.delete(k0); }
  return v;
}
// the Lambert projection of the store grid for the shader (as lccIJ): (n, radius x F, central longitude, rho at the reference latitude),
// (x and y of the first point, dx, dy)
function lccUniforms(g) {
  const r = Math.PI / 180, p1 = g.latin1 * r, p2 = g.latin2 * r, p0 = g.lad * r, l0 = g.lov * r;
  const n = Math.abs(p1 - p2) < 1e-9 ? Math.sin(p1) : Math.log(Math.cos(p1) / Math.cos(p2)) / Math.log(Math.tan(Math.PI / 4 + p2 / 2) / Math.tan(Math.PI / 4 + p1 / 2));
  const RF = g.radius_m * Math.cos(p1) * Math.pow(Math.tan(Math.PI / 4 + p1 / 2), n) / n, rho = (p) => RF / Math.pow(Math.tan(Math.PI / 4 + p / 2), n);
  const d = (((g.lon1 * r - l0 + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI) - Math.PI;
  return [[n, RF, l0, rho(p0)], [rho(g.lat1 * r) * Math.sin(n * d), rho(p0) - rho(g.lat1 * r) * Math.cos(n * d), g.dx_m, g.dy_m]];
}
// ---- clouds from the GOES satellites (pipeline/satellite.py): one image per 5-minute scan, in the R2 bucket; the top half is the cloud
// opacity, the bottom half the shade (cold, high cloud tops white; warm, low ones gray). Then the cloud forecast (pipeline/satfcst.py):
// one packed file per image size, read by range requests like the 1 km radar, with the motion images -----------------------------------
const SAT = { frames: [], nowT: 0, tex: new Map(), loading: {}, blob: {}, flow: new Map(), flowLoading: {}, cap: 8, tok: 0 };
function satSetup() {
  const sm = S.meta && S.meta.sat; SAT.frames = []; const tok = ++SAT.tok;
  if (!sm || !Array.isArray(sm.frames) || !sm.frames.length) return;
  const t0 = Date.parse(S.meta.issued);
  SAT.frames = sm.frames.map((f) => ({ name: f.name, key: f.name, t: (Date.parse(f.time) - t0) / 60000, flow: null })).sort((a, b) => a.t - b.t);
  SAT.nowT = SAT.frames[SAT.frames.length - 1].t;
  // then the forecast (step 6): the store's cloud cover at each whole hour from the next one to 48 hours, as the timeline's hours show it
  const SM = S.meta.storemap, hs = SM && SM.cover ? new Set(SM.hours.map(Date.parse)) : null;
  if (hs) for (let h = Math.floor(t0 / 3600e3) * 3600e3 + 3600e3; h <= t0 + MAP_HOURS * 3600e3 && hs.has(h); h += 3600e3) SAT.frames.push({ key: 'cover#' + h, cover: true, hour: h, t: (h - t0) / 60000 });
  const k = new Set(SAT.frames.map((f) => f.key)); for (const b of Object.keys(SAT.blob)) if (!k.has(b.slice(2))) delete SAT.blob[b];
}
const satLevel = () => (S.level === 'national' ? 'n' : 'r');
function satRect() {          // the cloud images' rectangle in Mercator units: x0, y0 (north), x1, y1
  const b = S.meta.sat.bounds || { west: COORDS[0][0], east: COORDS[1][0], north: COORDS[0][1], south: COORDS[2][1] };
  const a = maplibregl.MercatorCoordinate.fromLngLat({ lon: b.west, lat: b.north }), c = maplibregl.MercatorCoordinate.fromLngLat({ lon: b.east, lat: b.south });
  return [a.x, a.y, c.x, c.y];
}
async function packed(file, name) {       // one entry of a packed file, by a range request
  const ix = await detailIndex(file), e = ix.frames && ix.frames[name]; if (!e) throw new Error('not in ' + file);
  const r = await fetch(`${DATA}/${file}`, { cache: 'no-store', headers: { Range: `bytes=${e[0]}-${e[0] + e[1] - 1}` } });
  if (!r.ok) throw new Error('satellite ' + r.status);
  let b = await r.blob(); if (r.status === 200 && b.size !== e[1]) b = b.slice(e[0], e[0] + e[1]); return b;
}
function satBlob(lv, f) {
  const k = lv + '/' + f.key;
  if (!SAT.blob[k]) SAT.blob[k] = (f.fc ? packed(S.meta.sat.fcst[lv], f.name)
    : fetch(`${DATA}/${S.meta.sat.base}${f.name}-${lv}.webp`).then((r) => { if (!r.ok) throw new Error('satellite ' + r.status); return r.blob(); }))
    .catch((e) => { delete SAT.blob[k]; throw e; });
  return SAT.blob[k];
}
function satTex(lv, f) {             // the texture of a frame, or null while it loads (loading starts here); at most SAT.cap are kept
  if (f.cover) return null;
  const k = lv + '/' + f.key, gl = OVERLAY.gl; if (!gl) return null;
  if (SAT.tex.has(k)) { const t = SAT.tex.get(k); SAT.tex.delete(k); SAT.tex.set(k, t); return t; }
  if (!SAT.loading[k]) SAT.loading[k] = satBlob(lv, f).then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).then((bmp) => {
    if (OVERLAY.gl !== gl) { bmp.close(); return; }
    SAT.tex.set(k, texFromBitmap(gl, bmp, gl.LUMINANCE));
    while (SAT.tex.size > SAT.cap) { const [o, t] = SAT.tex.entries().next().value; gl.deleteTexture(t); SAT.tex.delete(o); }
    if (map) map.triggerRepaint();
  }).catch(() => {}).finally(() => { delete SAT.loading[k]; });
  return null;
}
function satFlow(name) {            // the motion image of the forecast run, or null (while it loads, or without a forecast)
  const fc = S.meta && S.meta.sat && S.meta.sat.fcst, gl = OVERLAY.gl; if (!fc || !name || !gl) return null;
  const k = fc.n + '#' + name; if (SAT.flow.has(k)) return SAT.flow.get(k);
  if (!SAT.flowLoading[k]) SAT.flowLoading[k] = packed(fc.n, 'flow/' + name).then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).then((bmp) => {
    if (OVERLAY.gl !== gl) { bmp.close(); return; }
    if (SAT.flow.size > 10) for (const [k0, t0] of SAT.flow) { gl.deleteTexture(t0); SAT.flow.delete(k0); break; }
    SAT.flow.set(k, texFromBitmap(gl, bmp, gl.RGB)); if (map) map.triggerRepaint();
  }).catch(() => {}).finally(() => { delete SAT.flowLoading[k]; });
  return null;
}
function satQuad(T) {                // the frames either side of T, their neighbors, the fraction of the way between the two, and the motion
  const F = SAT.frames, n = F.length; if (!n) return null;
  const at = (i) => F[Math.max(0, Math.min(n - 1, i))];
  let i = 0; while (i < n - 2 && T > F[i + 1].t) i++;
  const A = F[i], B = at(i + 1), d = B.t - A.t;
  return { frames: [at(i - 1), A, B, at(i + 2)], a: d > 0 ? Math.max(0, Math.min(1, (T - A.t) / d)) : 0, flow: B.flow };
}
function satPreload() {        // the observed hour and the first hour of the forecast, nearest the current time first
  if (!S.meta || !S.meta.sat) return; const lv = satLevel();
  SAT.frames.filter((f) => !f.cover).sort((a, b) => Math.abs(a.t - S.T) - Math.abs(b.t - S.T)).forEach((f) => satBlob(lv, f).catch(() => {}));
}
// the store's cloud cover (the share of the sky; pipeline/store.py, 0 to 100, 255 no value), read smoothly between the cells (bilinear;
// at each cell center the cell's own value, which the Worker reads there), the two hours blended in place, over the same slate shade as the satellite images
function coverProgram(gl) {
  const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(o)); return o; }, P = gl.createProgram();
  gl.attachShader(P, sh(gl.VERTEX_SHADER, 'attribute vec2 a_p; attribute vec2 a_t; uniform mat4 u_m; uniform float u_dx; varying vec2 v_t;'
    + 'void main() { v_t = a_t; gl_Position = u_m * vec4(a_p.x + u_dx, a_p.y, 0.0, 1.0); }'));
  gl.attachShader(P, sh(gl.FRAGMENT_SHADER, `precision highp float; varying vec2 v_t; uniform sampler2D u_k, u_lut;
    uniform float u_a, u_ga, u_dim; uniform vec4 u_mb, u_l1, u_l2; uniform vec2 u_ln;
    ${STORE_GLSL}
    void main() {
      vec2 p = storeXY(v_t), ca = storeLin(p, 0.0, 0.0), cb = storeLin(p, 1.0, 0.0); float c = 0.0;
      if (ca.y > 0.5 && cb.y > 0.5) c = mix(ca.x, cb.x, u_a) / 100.0;
      float a = c * 0.85; vec3 col = vec3(0.88, 0.89, 0.91);
      gl_FragColor = u_ga * vec4(col * a + vec3(0.10, 0.13, 0.18) * u_dim * (1.0 - a), a + (1.0 - a) * u_dim);
    }`));
  gl.linkProgram(P); if (!gl.getProgramParameter(P, gl.LINK_STATUS)) console.error(gl.getProgramInfoLog(P));
  return P;
}
function cloudProgram(gl) {
  const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(o)); return o; }, P = gl.createProgram();
  gl.attachShader(P, sh(gl.VERTEX_SHADER, 'attribute vec2 a_p; attribute vec2 a_t; uniform mat4 u_m; uniform float u_dx; varying vec2 v_t;'
    + 'void main() { v_t = a_t; gl_Position = u_m * vec4(a_p.x + u_dx, a_p.y, 0.0, 1.0); }'));
  gl.attachShader(P, sh(gl.FRAGMENT_SHADER, `precision highp float; varying vec2 v_t; uniform sampler2D u_s0, u_s1, u_s2, u_s3, u_f;
    uniform vec4 u_w, u_o; uniform vec2 u_sc; uniform float u_dim, u_hp, u_hf, u_ga;
    vec2 s(sampler2D t, vec2 p) { float y = clamp(p.y * 0.5, u_hp, 0.5 - u_hp); return vec2(texture2D(t, vec2(p.x, y)).r, texture2D(t, vec2(p.x, y + 0.5)).r); }
    void main() {
      vec2 v = u_hf * (texture2D(u_f, v_t).rg * 255.0 - 128.0) * 0.5 / ${2 ** 6 * 512}.0 * u_sc;     // motion per 10 minutes, in image units
      vec2 m = u_w.x * s(u_s0, v_t + u_o.x * v) + u_w.y * s(u_s1, v_t + u_o.y * v) + u_w.z * s(u_s2, v_t + u_o.z * v) + u_w.w * s(u_s3, v_t + u_o.w * v);
      float a = clamp(m.x, 0.0, 1.0) * mix(0.55, 0.95, m.y);
      vec3 c = vec3(mix(0.70, 1.0, m.y), mix(0.72, 1.0, m.y), mix(0.75, 1.0, m.y));
      gl_FragColor = u_ga * vec4(c * a + vec3(0.10, 0.13, 0.18) * u_dim * (1.0 - a), a + (1.0 - a) * u_dim);
    }`));
  gl.linkProgram(P); return P;
}
// ---- snow maps (pipeline/snowmap.py): snow on the ground (SNODAS), snowfall in the past 24 to 72 hours (NOHRSC National Snowfall
// Analysis) and the forecast snowfall for the next 24 to 72 hours (the store's National Blend of Models snowfall with the radar part,
// pipeline/snowmap.py); one gray image each, the amount in a code (snowDec) -----------
const SNOW_BINS = [0.1, 1, 2, 3, 4, 6, 8, 12, 18, 24, 36, 48, 72, 96];          // inches: the NWS and NOHRSC snowfall scale
const SNOW_CM = ['0.3', '2.5', '5', '8', '10', '15', '20', '30', '46', '61', '91', '122', '183', '244'];
const SNOW_COLS = ['#bdd7e7', '#6baed6', '#3182bd', '#08519c', '#082694', '#ffff96', '#ffc400', '#ff8700', '#db1400', '#9e0000', '#690000', '#ccccff', '#9f8cd8', '#7c52a5'];
const snowDec = (k) => (k <= 100 ? k / 10 : k <= 200 ? 10 + (k - 100) / 2 : 60 + (k - 200) * 2);
const SNW = { tex: new Map(), loading: {}, blob: {}, prod: 'past24', here: null };
const SNOW_TITLES = { depth: 'Snow on the ground', past: 'Snowfall, past', next: 'Snowfall forecast, next' };
// the hours a product covers: its name's, except the longest forecast, which holds as many 6-hour periods as the NWS file has (54 to 72 hours)
function snowHours(k) {
  const m = S.meta && S.meta.snowmap && S.meta.snowmap.products, e = m && m[k];
  if (k === 'next72' && e && e.start && e.end) return String(Math.round((Date.parse(e.end) - Date.parse(e.start)) / 3.6e6));
  return k.slice(4);
}
function snowEntry() { const m = S.meta && S.meta.snowmap; return m && m.products && m.products[SNW.prod] || null; }
function snowRect() {
  const b = S.meta.snowmap.bounds, a = maplibregl.MercatorCoordinate.fromLngLat({ lon: b.west, lat: b.north }), c = maplibregl.MercatorCoordinate.fromLngLat({ lon: b.east, lat: b.south });
  return [a.x, a.y, c.x, c.y];
}
function snowBlob(file, lv) {
  const k = file + '-' + lv;
  if (!SNW.blob[k]) SNW.blob[k] = fetch(`${DATA}/${S.meta.snowmap.base}${k}.png`).then((r) => { if (!r.ok) throw new Error('snow ' + r.status); return r.blob(); })
    .catch((e) => { delete SNW.blob[k]; throw e; });
  return SNW.blob[k];
}
function snowTex(file, lv) {
  const k = file + '-' + lv, gl = OVERLAY.gl; if (!gl) return null;
  if (SNW.tex.has(k)) return SNW.tex.get(k);
  if (!SNW.loading[k]) SNW.loading[k] = snowBlob(file, lv).then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).then((bmp) => {
    if (OVERLAY.gl !== gl) { bmp.close(); return; }
    if (SNW.tex.size >= 6) for (const [k0, t0] of SNW.tex) { gl.deleteTexture(t0); SNW.tex.delete(k0); break; }
    SNW.tex.set(k, texFromBitmap(gl, bmp, gl.LUMINANCE)); if (map) map.triggerRepaint();
  }).catch(() => {}).finally(() => { delete SNW.loading[k]; });
  return null;
}
function snowLut() {          // code -> the color of its bin of the scale; under 0.1 in, nothing
  const out = new Uint8Array(256 * 4);
  for (let k = 0; k < 255; k++) { const v = snowDec(k) + 1e-6; let i = -1; SNOW_BINS.forEach((b, j) => { if (v >= b) i = j; }); if (i >= 0) out.set([...hex(SNOW_COLS[i]), 255], k * 4); }
  return out;
}
function snowProgram(gl) {
  const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(o)); return o; }, P = gl.createProgram();
  gl.attachShader(P, sh(gl.VERTEX_SHADER, 'attribute vec2 a_p; attribute vec2 a_t; uniform mat4 u_m; uniform float u_dx; varying vec2 v_t;'
    + 'void main() { v_t = a_t; gl_Position = u_m * vec4(a_p.x + u_dx, a_p.y, 0.0, 1.0); }'));
  gl.attachShader(P, sh(gl.FRAGMENT_SHADER, `precision highp float; varying vec2 v_t; uniform sampler2D u_s, u_lut; uniform float u_op;
    void main() {
      float k = texture2D(u_s, v_t).r * 255.0;
      vec4 c = texture2D(u_lut, vec2((k + 0.5) / 256.0, 0.5));
      float a = c.a * u_op; gl_FragColor = vec4(c.rgb * a, a);
    }`));
  gl.linkProgram(P); return P;
}
// the controls, the legend, the time the map covers and the amount at the place
function snowUI() {
  const p = SNW.prod, kind = p === 'depth' ? 'depth' : p.slice(0, 4), h = kind === 'depth' ? null : p.slice(4);
  document.querySelectorAll('#snowpick [data-k]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.k === kind));
  document.querySelectorAll('#snowhrs [data-h]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.h === h));
  $('snowhrs').hidden = kind === 'depth';
  $('snbar').innerHTML = SNOW_COLS.map((c) => `<i style="background:${c}"></i>`).join('') + '<b></b>';
  $('snlab').innerHTML = (S.units === 'si' ? SNOW_CM : SNOW_BINS.map(String)).map((x) => `<span>${x}</span>`).join('') + `<b>${S.units === 'si' ? 'cm' : 'in'}</b>`;
  const b72 = document.querySelector('#snowhrs [data-h="72"]'), pr = (S.meta && S.meta.snowmap && S.meta.snowmap.products) || {};
  if (b72) { const k72 = (kind === 'past' ? 'past' : 'next') + '72'; b72.textContent = snowHours(k72) + ' h'; b72.hidden = kind !== 'depth' && S.meta && !pr[k72]; }
  if (S.layer !== 'snow') return;
  $('mtitle').textContent = kind === 'depth' ? SNOW_TITLES.depth : `${SNOW_TITLES[kind]} ${snowHours(p)} hours`;
  $('sub').textContent = '';
  const e = snowEntry(), f = (t) => new Date(t).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' });
  // snow on the ground: our estimate (the SNODAS analysis carried forward through the snowfall and weather since), or the analysis alone
  $('snowwhen').textContent = !e ? '' : kind === 'depth' ? (e.analysis ? `Estimate for ${f(e.time)}, from the analysis for ${f(e.analysis)} and the snowfall since` : `Analysis for ${f(e.time)}`) : `${f(e.start)} to ${f(e.end)}` + (e.issued ? `, issued ${f(e.issued)}` : '');
  notice(S.meta && !e ? 'The snow maps are not available right now.' : '');
  snowHere(e);
}
async function snowHere(e) {
  const el = $('snowhere'); el.textContent = '';
  if (!e || !S.loc) return;
  const b = S.meta.snowmap.bounds, W = 2925, my = (la) => Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360));
  const x = (S.loc.lon - b.west) / (b.east - b.west), y = (my(b.north) - my(S.loc.lat)) / (my(b.north) - my(b.south));
  if (x < 0 || x > 1 || y < 0 || y > 1) return;
  const at = async (file) => {
    const bmp = await createImageBitmap(await snowBlob(file, 'r'), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
    const c = new OffscreenCanvas(1, 1), g = c.getContext('2d'); g.drawImage(bmp, Math.floor(x * bmp.width), Math.floor(y * bmp.height), 1, 1, 0, 0, 1, 1); bmp.close();
    return snowDec(g.getImageData(0, 0, 1, 1).data[0]);
  };
  try {
    const v = await at(e.file);
    if (snowEntry() !== e) return;
    const name = S.loc.name ? S.loc.name.split(',')[0] : 'this place';
    el.textContent = (v < 0.1 ? `None at ${name}` : `${U.sn(v)} at ${name}`);
  } catch (err) {}
}
function setSnow(p) {
  SNW.prod = p; snowUI(); skiSet(); if (map) map.triggerRepaint();
}
// Ski areas (OpenSkiMap, from OpenStreetMap: operating downhill areas with lifts), in the Snow layer: a dot with the name and the amount
// of the chosen map; a tap opens a card with every map's lowest and highest amount over the area (pipeline/snowmap.py)
const SKI = { file: null, data: null, loading: null, sel: null, bound: false, on: store.get('ww.ski') === '1' };        // off until turned on
const skiAmt = (v) => { const r = (x) => S.units === 'si' ? Math.round(x * 2.54) : x < 1 ? Math.round(x * 10) / 10 : Math.round(x); return r(v); };
function skiRange(w) {
  if (!w) return 'No data';
  const u = S.units === 'si' ? 'cm' : 'in', a = skiAmt(w[0]), b = skiAmt(w[1]);
  if (w[1] < 0.1) return 'None';
  return a === b ? `${b} ${u}` : `${a}&ndash;${b} ${u}`;
}
function skiLoad() {
  const m = S.meta && S.meta.snowmap, f = m && m.resorts; if (!f || SKI.file === f || SKI.loading === f) return;
  SKI.loading = f;
  fetch(`${DATA}/${m.base}${f}`).then((r) => { if (!r.ok) throw new Error('ski ' + r.status); return r.json(); })
    .then((d) => { SKI.file = f; SKI.data = d.areas; skiSet(); }).catch(() => {}).finally(() => { if (SKI.loading === f) SKI.loading = null; });
}
function skiSet() {
  if (!map || !map.getSource('ski') || !SKI.data) return;
  const u = S.units === 'si' ? ' cm' : '"';
  map.getSource('ski').setData({ type: 'FeatureCollection', features: SKI.data.map((a, i) => { const w = a.v && a.v[SNW.prod];
    return { type: 'Feature', geometry: { type: 'Point', coordinates: a.c }, properties: { i, n: a.n, amt: w && w[1] >= 0.1 ? skiAmt(w[1]) + u : '' } }; }) });
  if (SKI.sel != null) skiCard();
}
function skiVis() {
  const on = S.layer === 'snow' && SKI.on, b = $('skiBtn');
  b.setAttribute('aria-pressed', SKI.on); b.title = SKI.on ? 'Hide ski areas' : 'Show ski areas';
  if (!map) return;
  for (const id of ['ski-sel', 'ski-dot', 'ski-label']) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none');
  if (!on) skiClose(); else skiLoad();
}
$('skiBtn').onclick = () => { SKI.on = !SKI.on; store.set('ww.ski', SKI.on ? '1' : '0'); skiVis(); };
// the map legend can be folded away to leave the map clear; remembered, and folded by default on phones
function legendSet(open, save) {
  document.body.dataset.legend = open ? 'open' : 'closed';
  const b = $('legBtn'), t = open ? 'Hide the legend' : 'Show the legend';
  b.setAttribute('aria-expanded', open); b.title = t; b.setAttribute('aria-label', t);
  if (save) store.set('ww.legend', open ? 'open' : 'closed');
}
legendSet(store.get('ww.legend') ? store.get('ww.legend') === 'open' : !matchMedia('(max-width: 640px)').matches, false);
$('legBtn').onclick = () => legendSet(document.body.dataset.legend === 'closed', true);
function skiIcon() {        // a white mountain with a blue outline, readable on every snow color and on the bare map (drawn at 2x)
  const w = 52, h = 40, c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d');
  g.beginPath(); g.moveTo(5, 35); g.lineTo(19, 9); g.lineTo(27, 22); g.lineTo(33, 14); g.lineTo(47, 35); g.closePath();
  g.lineJoin = 'round'; g.fillStyle = '#ffffff'; g.fill(); g.lineWidth = 4.5; g.strokeStyle = '#1565c0'; g.stroke();
  return g.getImageData(0, 0, w, h);
}
function skiLayers() {
  const d = S.theme === 'dark';
  if (!map.getSource('ski')) map.addSource('ski', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
  if (!map.hasImage('ski-mtn')) map.addImage('ski-mtn', skiIcon(), { pixelRatio: 2 });
  map.addLayer({ id: 'ski-dot', type: 'symbol', source: 'ski', layout: { visibility: 'none', 'icon-image': 'ski-mtn', 'icon-anchor': 'bottom',
    'icon-size': ['interpolate', ['linear'], ['zoom'], 3, 0.55, 6, 0.8, 9, 1], 'icon-allow-overlap': true, 'icon-ignore-placement': true } });
  map.addLayer({ id: 'ski-sel', type: 'circle', source: 'ski', filter: ['==', ['get', 'i'], SKI.sel == null ? -1 : SKI.sel], layout: { visibility: 'none' },
    paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 3, 9, 6, 13, 9, 16], 'circle-translate': ['interpolate', ['linear'], ['zoom'], 3, ['literal', [0, -5]], 6, ['literal', [0, -8]], 9, ['literal', [0, -10]]], 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': d ? '#4aa3ff' : '#0b6bcb', 'circle-stroke-width': 3 } });
  map.addLayer({ id: 'ski-label', type: 'symbol', source: 'ski', minzoom: 6.5, layout: { visibility: 'none',
    'text-field': ['case', ['==', ['get', 'amt'], ''], ['get', 'n'], ['concat', ['get', 'n'], '  ', ['get', 'amt']]],
    'text-font': ['Noto Sans Regular'], 'text-size': 11.5, 'text-offset': [0, 0.25], 'text-anchor': 'top', 'text-max-width': 9, 'text-optional': true },
    paint: { 'text-color': d ? '#e6edf3' : '#1b2633', 'text-halo-color': d ? 'rgba(8,12,17,0.9)' : 'rgba(255,255,255,0.92)', 'text-halo-width': 1.3 } });
  skiSet(); skiVis();
  if (SKI.bound) return; SKI.bound = true;
  map.on('click', 'ski-dot', (e) => { const f = e.features && e.features[0]; if (f) skiOpen(f.properties.i); });
  map.on('move', skiPlace); SKI_SHEET.addEventListener('change', skiPlace);
  map.on('mouseenter', 'ski-dot', () => { map.getCanvas().style.cursor = 'pointer'; });
  map.on('mouseleave', 'ski-dot', () => { map.getCanvas().style.cursor = ''; });
}
const skiCol = (v) => { let c = null; SNOW_BINS.forEach((b, j) => { if (v >= b) c = SNOW_COLS[j]; }); return c; };
function skiOpen(i) {
  if (AL.sel) alClose();
  SKI.sel = i; skiCard();
  if (map.getLayer('ski-sel')) map.setFilter('ski-sel', ['==', ['get', 'i'], i]);
  const a = SKI.data && SKI.data[i], card = $('skicard'); if (!a || card.hidden) return;
  if (SKI_SHEET.matches) {        // phones: a bottom sheet; keep the resort's icon clear of it
    requestAnimationFrame(() => {
      const pt = map.project(a.c), r = card.getBoundingClientRect(), m = map.getContainer().getBoundingClientRect();
      if (pt.y + m.top > r.top - 30) map.panBy([0, pt.y + m.top - (m.top + (r.top - m.top) / 2)], { duration: 300 });
    });
  } else skiPlace();
}
// wider screens: the card opens beside the icon, on the side with room, with a pointer to it, and follows the map
const SKI_SHEET = matchMedia('(max-width: 640px)');
function skiPlace() {
  const card = $('skicard'), tip = $('skitip'), a = SKI.sel == null || !SKI.data ? null : SKI.data[SKI.sel];
  if (!a || card.hidden || SKI_SHEET.matches) { tip.hidden = true; card.style.left = card.style.top = ''; card.style.visibility = ''; return; }
  const W = map.getContainer().clientWidth, H = map.getContainer().clientHeight, w = card.offsetWidth, h = card.offsetHeight;
  const p = map.project(a.c), x = p.x, y = p.y - 11;        // the middle of the icon (anchored at its foot)
  const off = x < -10 || x > W + 10 || y < -10 || y > H + 10;
  card.style.visibility = off ? 'hidden' : ''; tip.hidden = off; if (off) return;
  const right = x + 22 + w <= W - 8 || x < W / 2, left = right ? Math.min(x + 22, W - 8 - w) : x - 22 - w;
  const top = Math.max(8, Math.min(H - h - 8, y - h / 2));
  card.style.left = `${Math.max(8, left)}px`; card.style.top = `${top}px`;
  tip.className = right ? 'r' : 'l'; tip.style.left = `${right ? x + 15 : x - 29}px`; tip.style.top = `${y - 7}px`;
}
function skiClose() {
  SKI.sel = null; const card = $('skicard'); card.hidden = true; card.innerHTML = ''; skiPlace();
  if (map && map.getLayer('ski-sel')) map.setFilter('ski-sel', ['==', ['get', 'i'], -1]);
}
function skiCard() {
  const card = $('skicard'), a = SKI.sel == null || !SKI.data ? null : SKI.data[SKI.sel];
  if (!a || S.layer !== 'snow') { if (!card.hidden) skiClose(); return; }
  const P = (S.meta && S.meta.snowmap && S.meta.snowmap.products) || {}, si = S.units === 'si';
  const num = (m) => si ? Math.round(m).toLocaleString() : Math.round(m * 3.28084).toLocaleString(), u = si ? 'm' : 'ft';
  const e0 = a.el && a.el[0] != null, e1 = a.el && a.el[1] != null;
  const elev = e0 && e1 ? `${num(a.el[0])}&ndash;${num(a.el[1])} ${u}` : e1 ? `${num(a.el[1])} ${u}` : e0 ? `${num(a.el[0])} ${u}` : '';
  const sub = [a.st, elev, a.lifts ? `${a.lifts} lift${a.lifts > 1 ? 's' : ''}` : ''].filter(Boolean).join(' &middot; ');
  const p = SNW.prod, w = a.v && a.v[p], kind = p === 'depth' ? 'depth' : p.slice(0, 4);
  const big = !w ? 'No data' : w[1] < 0.1 ? 'None' : skiRange(w).replace(/ (in|cm)$/, '<small> $1</small>');
  const lab = kind === 'depth' ? 'Snow on the ground' : `${kind === 'past' ? 'Snowfall, past' : 'Forecast, next'} ${snowHours(p)} hours`;
  const tile = (k, l, cls) => { if (!P[k]) return ''; const v = a.v && a.v[k], c = v && v[1] >= 0.1 ? skiCol(v[1]) : null;
    return `<button type="button" class="sk-t${cls || ''}" data-p="${k}" aria-pressed="${k === p}"${c ? ` style="--sc:${c}"` : ''}><span>${l}</span><b>${skiRange(v)}</b></button>`; };
  const web = a.web && /^https?:\/\//.test(a.web) ? `<a href="${esc(a.web)}" target="_blank" rel="noopener">Resort website</a>` : '';
  card.innerHTML = `<div class="sk-h"><div class="sk-ic" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M2.5 19.5 9 8.5l3.6 6 2.4-3.6 6.5 8.6z" fill="currentColor"/><path d="m7.4 11.2 1.6-2.7 1.6 2.7-.8.5-.8-.6-.8.6z" fill="#fff"/></svg></div>`
    + `<div class="sk-n"><h3>${esc(a.n)}</h3><div>${sub}</div></div><button type="button" class="sk-x" aria-label="Close">&times;</button></div>`
    + `<div class="sk-hero"${w && w[1] >= 0.1 ? ` style="--sc:${skiCol(w[1])}"` : ''}><span>${lab}</span><b>${big}</b><em>From the lowest to the highest part of the area</em></div>`
    + tile('depth', 'On the ground', ' sk-wide')
    + `<div class="sk-g"><h4>Past</h4>${['24', '48', '72'].map((h) => tile('past' + h, h + ' h')).join('')}<h4>Forecast</h4>${['24', '48', '72'].map((h) => tile('next' + h, snowHours('next' + h) + ' h')).join('')}</div>`
    + `<p>Natural snow from the NOAA analyses and the National Blend of Models forecast; snowmaking is not included.</p>`
    + `<div class="sk-act"><button type="button" class="btn" id="skiFc">Forecast for this resort</button>${web}</div>`;
  card.hidden = false;
  card.querySelector('.sk-x').onclick = skiClose;
  card.querySelectorAll('.sk-t').forEach((t) => { t.onclick = () => setSnow(t.dataset.p); });
  $('skiFc').onclick = () => { skiClose(); setLocation(a.c[1], a.c[0], a.st ? `${a.n}, ${a.st}` : a.n); };
  skiPlace();
}
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && SKI.sel != null) skiClose(); });
document.querySelectorAll('#snowpick [data-k]').forEach((b) => { b.onclick = () => { const k = b.dataset.k, h = SNW.prod === 'depth' ? '24' : SNW.prod.slice(4); const pr = (S.meta && S.meta.snowmap && S.meta.snowmap.products) || {}; setSnow(k === 'depth' ? 'depth' : pr[k + h] || !S.meta ? k + h : k + '48'); }; });
document.querySelectorAll('#snowhrs [data-h]').forEach((b) => { b.onclick = () => { if (SNW.prod !== 'depth') setSnow(SNW.prod.slice(0, 4) + b.dataset.h); }; });
// Alerts on the map: the active NWS watches, warnings and advisories of the whole country (marine alerts left out), in the NWS
// colors. Storm-based warnings are drawn with their own polygon; the others color the forecast zones, fire weather zones or
// counties they name, from vector tiles of the NWS zone shapefiles (pipeline/alertzones.py). The list comes from the Worker
// (/v1/alerts, kept 1 minute) and is fetched again every 2 minutes while the page is shown. A tap lists the alerts at that spot.
// Outlooks (hazardous weather, hydrologic) are not drawn: they cover large areas on most days and are not alerts in effect.
const AL = { on: store.get('ww.alerts') !== '0', key: null, zones: null, zonesLoading: null, list: [], by: {}, at: 0, loading: false, bound: false, sel: null, st: {}, data: null };
const AL_KINDS = ['z', 'f', 'c'], AL_SEV = { Extreme: 4, Severe: 3, Moderate: 2, Minor: 1 };
const alRank = (a) => hzRank(sigOf(a.e)) * 10 + (AL_SEV[a.s] || 0);
const alCol = (a) => hzColor(sigOf(a.e), a.e);
function alLoad(force) {
  if (!AL.on || AL.loading || (!force && Date.now() - AL.at < 2 * MIN)) return;
  AL.loading = true;
  if (!AL.zones && !AL.zonesLoading) AL.zonesLoading = fetch(`${DATA}/alerts/zones.json`).then((r) => r.ok ? r.json() : null).then((z) => { AL.zones = z; alLayers(); }).catch(() => {}).finally(() => { AL.zonesLoading = null; });
  fetch(`${API}/v1/alerts`).then((r) => { if (!r.ok) throw new Error('alerts ' + r.status); return r.json(); })
    .then((d) => { AL.list = (d.a || []).filter((a) => !/outlook/i.test(a.e) && Date.parse(a.end || 0) > Date.now()); AL.at = Date.now(); alSet(); })
    .catch(() => {}).finally(() => { AL.loading = false; });
}
// the time the map shows (the slider's on the Precipitation, Radar and Clouds layers; now on the Snow layer) and the alerts in effect
// then, from their onset to their end: only those are drawn
function alTime() { return S.meta && S.layer !== 'snow' ? Date.parse(S.meta.issued) + S.T * 60000 : Date.now(); }
const alIn = (a, t) => (!a.on || Date.parse(a.on) <= t) && (!a.end || Date.parse(a.end) > t);
function alTimeChanged() {
  const t = alTime(), key = AL.list.map((a, i) => (alIn(a, t) ? i : '')).join() + '|' + alFillOp();
  if (key !== AL.key) alSet();
}
// the fills are light on the Precipitation, Radar and Snow layers, so what is drawn over them stands out; the outlines are kept (on the
// Clouds layer the slate shade over the map already tones them down)
function alFillOp() { const d = S.theme === 'dark'; return S.layer !== 'clouds' ? (d ? 0.1 : 0.08) : d ? 0.26 : 0.22; }
// for each zone the alert drawn there is the most serious one in effect (warning, then watch, then advisory, then statement)
function alSet() {
  const by = {}, top = { z: {}, f: {}, c: {} }, t = alTime();
  AL.key = AL.list.map((a, i) => (alIn(a, t) ? i : '')).join() + '|' + alFillOp();
  AL.list.forEach((a, i) => { if (!alIn(a, t)) return; for (const k of AL_KINDS) for (const id of a[k] || []) {
    (by[k + id] = by[k + id] || []).push(i);
    const t = top[k][id]; if (t == null || alRank(a) > alRank(AL.list[t])) top[k][id] = i;
  } });
  AL.by = by;
  if (!map || !map.getSource('al-poly')) return;
  // which shapes are drawn is a state of each (its color), so an alert that starts or ends while the loop plays rebuilds no tiles
  if (AL.data !== AL.list) { AL.data = AL.list; map.getSource('al-poly').setData({ type: 'FeatureCollection', features: AL.list.map((a, i) => (a.g ? { type: 'Feature', id: i + 1, geometry: a.g, properties: { i, r: alRank(a) } } : null)).filter(Boolean) }); }
  const want = {}, op = alFillOp(); if (AL.on) { AL.list.forEach((a, i) => { if (a.g && alIn(a, t)) want['poly|' + (i + 1)] = alCol(a); }); for (const k of AL_KINDS) if (map.getSource('al-' + k)) for (const id in top[k]) want[k + '|' + id] = alCol(AL.list[top[k][id]]); }
  const st = (n, c) => { const i = n.indexOf('|'), k = n.slice(0, i), id = n.slice(i + 1); map.setFeatureState(k === 'poly' ? { source: 'al-poly', id: +id } : { source: 'al-' + k, sourceLayer: k, id }, { c }); };
  for (const n in AL.st) if (!(n in want)) st(n, null); for (const n in want) if (AL.st[n] !== want[n]) st(n, want[n]); AL.st = want;
  for (const k of [...AL_KINDS, 'poly']) {
    const f = `al-${k}-fill`; if (!map.getLayer(f)) continue; const vis = AL.on && (k === 'poly' || AL.list.some((a) => (a[k] || []).length)) ? 'visible' : 'none';      // tiles of a kind load only while it is in use
    if (map.getPaintProperty(f, 'fill-opacity') !== op) map.setPaintProperty(f, 'fill-opacity', op); for (const id of [f, `al-${k}-line`]) if (map.getLayoutProperty(id, 'visibility') !== vis) map.setLayoutProperty(id, 'visibility', vis);
  }
  if (AL.sel) alCard();
}
function alLayers() {
  if (!map || !map.getLayer('overlay')) return;
  const C = ['to-color', ['coalesce', ['feature-state', 'c'], 'rgba(0,0,0,0)']], fillOp = alFillOp(), firstSym = (map.getStyle().layers.find((l) => l.type === 'symbol') || {}).id;
  if (!map.getSource('al-poly')) {
    AL.st = {}; AL.data = null;
    map.addSource('al-poly', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    // fills under the radar, outlines over it and under the place names
    map.addLayer({ id: 'al-poly-fill', type: 'fill', source: 'al-poly', layout: { visibility: 'none', 'fill-sort-key': ['get', 'r'] }, paint: { 'fill-color': C, 'fill-opacity': fillOp } }, 'overlay');
    map.addLayer({ id: 'al-poly-line', type: 'line', source: 'al-poly', layout: { visibility: 'none', 'line-sort-key': ['get', 'r'], 'line-join': 'round' },
      paint: { 'line-color': C, 'line-width': ['interpolate', ['linear'], ['zoom'], 3, 1.6, 8, 2.8] } }, firstSym);
  }
  if (AL.zones && !map.getSource('al-z')) {
    AL.st = Object.fromEntries(Object.entries(AL.st).filter(([n]) => n.startsWith('poly|')));
    for (const k of AL_KINDS) {
      map.addSource('al-' + k, { type: 'vector', tiles: [`${DATA}/${AL.zones.base}${k}/{z}/{x}/{y}.pbf`], minzoom: 0, maxzoom: AL.zones.maxzoom || 8, promoteId: 'id' });
      map.addLayer({ id: `al-${k}-fill`, type: 'fill', source: 'al-' + k, 'source-layer': k, layout: { visibility: 'none' },
        paint: { 'fill-color': C, 'fill-opacity': fillOp } }, 'al-poly-fill');
      map.addLayer({ id: `al-${k}-line`, type: 'line', source: 'al-' + k, 'source-layer': k, layout: { visibility: 'none', 'line-join': 'round' },
        paint: { 'line-color': C, 'line-width': ['interpolate', ['linear'], ['zoom'], 3, 0.6, 8, 1.4], 'line-opacity': 0.9 } }, 'al-poly-line');
    }
  }
  alSet(); alLoad();
  if (AL.bound) return; AL.bound = true;
  const fills = () => ['al-poly-fill', ...AL_KINDS.map((k) => `al-${k}-fill`)].filter((id) => map.getLayer(id));
  map.on('click', (e) => {
    if (!AL.on || (map.getLayer('ski-dot') && map.queryRenderedFeatures(e.point, { layers: ['ski-dot'] }).length)) return;
    const hit = new Set();
    for (const f of map.queryRenderedFeatures(e.point, { layers: fills() })) {
      if (f.layer.id === 'al-poly-fill') hit.add(f.properties.i);
      else for (const i of AL.by[f.layer.id[3] + f.properties.id] || []) hit.add(i);
    }
    if (!hit.size) { if (AL.sel) alClose(); return; }
    skiClose(); alOpen([...hit].map((i) => AL.list[i]), [e.lngLat.lng, e.lngLat.lat]);
  });
  map.on('mousemove', (e) => {
    if (!AL.on || SKI_SHEET.matches) return;
    const on = map.queryRenderedFeatures(e.point, { layers: fills() }).length > 0, c = map.getCanvas();
    if (on && !c.style.cursor) { c.style.cursor = 'pointer'; c.dataset.al = '1'; } else if (!on && c.dataset.al) { c.style.cursor = ''; delete c.dataset.al; }
  });
  map.on('move', alPlace); SKI_SHEET.addEventListener('change', alPlace);
  // zone tiles exist only where there are zones; a missing tile (open ocean) is empty. Other map errors are logged as before
  map.on('error', (e) => { if (!(e.sourceId && e.sourceId.startsWith('al-') && e.error && e.error.status === 404)) console.error(e.error || e); });
}
function alVis() {
  const b = $('alBtn'); b.setAttribute('aria-pressed', AL.on); b.title = AL.on ? 'Hide alerts' : 'Show alerts';
  $('alcredit').hidden = !AL.on;
  if (!AL.on) alClose(); else if (map) alLoad(true);
  if (map) alSet();
}
$('alBtn').onclick = () => { AL.on = !AL.on; store.set('ww.alerts', AL.on ? '1' : '0'); alVis(); };
alVis();
function alOpen(list, c) {
  AL.sel = { ids: list.map((a) => a.id), c }; alCard();
  const card = $('alcard'); if (card.hidden) return;
  if (SKI_SHEET.matches) requestAnimationFrame(() => {
    const pt = map.project(c), r = card.getBoundingClientRect(), m = map.getContainer().getBoundingClientRect();
    if (pt.y + m.top > r.top - 30) map.panBy([0, pt.y + m.top - (m.top + (r.top - m.top) / 2)], { duration: 300 });
  });
}
function alClose() { AL.sel = null; const card = $('alcard'); card.hidden = true; card.innerHTML = ''; alPlace(); }
// the card beside the spot on wider screens, as for a ski area
function alPlace() {
  const card = $('alcard'), tip = $('altip');
  if (!AL.sel || card.hidden || SKI_SHEET.matches) { tip.hidden = true; card.style.left = card.style.top = ''; card.style.visibility = ''; return; }
  const W = map.getContainer().clientWidth, H = map.getContainer().clientHeight, w = card.offsetWidth, h = card.offsetHeight;
  const p = map.project(AL.sel.c), x = p.x, y = p.y;
  const off = x < -10 || x > W + 10 || y < -10 || y > H + 10;
  card.style.visibility = off ? 'hidden' : ''; tip.hidden = off; if (off) return;
  const right = x + 18 + w <= W - 8 || x < W / 2, left = right ? Math.min(x + 18, W - 8 - w) : x - 18 - w;
  card.style.left = `${Math.max(8, left)}px`; card.style.top = `${Math.max(8, Math.min(H - h - 8, y - h / 2))}px`;
  tip.className = right ? 'r' : 'l'; tip.style.left = `${right ? x + 11 : x - 25}px`; tip.style.top = `${y - 7}px`;
}
const alWhen = (t) => new Date(t).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' });
function alCard() {
  const card = $('alcard'), list = AL.sel ? AL.sel.ids.map((id) => AL.list.find((a) => a.id === id)).filter(Boolean) : [];
  if (!list.length) { alClose(); return; }
  list.sort((a, b) => alRank(b) - alRank(a));
  const TRI = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.2L22 20.5H2Z" fill="currentColor"/><path d="M12 9.5v5.2" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/><circle cx="12" cy="17.6" r="1.25" fill="#fff"/></svg>';
  const now = Date.now();
  card.innerHTML = `<div class="sk-h"><div class="sk-ic al-ic" style="--a:${alCol(list[0])}" aria-hidden="true">${TRI}</div>`
    + `<div class="sk-n"><h3>${list.length === 1 ? esc(list[0].e) : `${list.length} alerts`}</h3><div>National Weather Service</div></div><button type="button" class="sk-x" aria-label="Close">&times;</button></div>`
    + list.map((a) => { const on = Date.parse(a.on || 0);
      return `<div class="al-i" style="--a:${alCol(a)}">${list.length > 1 ? `<b>${esc(a.e)}</b>` : ''}`
        + `<span>${on > now ? `From ${esc(alWhen(on))} until ` : 'Until '}${esc(alWhen(Date.parse(a.end)))}</span>`
        + (a.area ? `<span class="al-area">${esc(a.area)}</span>` : '')
        + `<button type="button" class="al-more" data-id="${esc(a.id)}" aria-expanded="false">Full text</button><div class="al-txt" hidden></div></div>`; }).join('')
    + `<div class="sk-act"><button type="button" class="btn" id="alFc">Forecast for this place</button></div>`;
  card.hidden = false;
  card.querySelector('.sk-x').onclick = alClose;
  card.querySelectorAll('.al-more').forEach((b) => { b.onclick = () => alText(b); });
  $('alFc').onclick = () => { const c = AL.sel.c; alClose(); setLocation(c[1], c[0], ''); };
  alPlace();
}
// the full text of an alert, from the NWS when asked for
async function alText(b) {
  const box = b.nextElementSibling, open = b.getAttribute('aria-expanded') !== 'true';
  b.setAttribute('aria-expanded', open); b.textContent = open ? 'Hide the text' : 'Full text'; box.hidden = !open;
  if (!open || box.dataset.done) { alPlace(); return; }
  box.textContent = 'Loading…'; alPlace();
  try {
    const p = (await getJSON(`https://api.weather.gov/alerts/${encodeURIComponent(b.dataset.id)}`)).properties;
    box.innerHTML = `<p>${esc(p.description || '')}</p>${p.instruction ? `<p><strong>What to do:</strong> ${esc(p.instruction)}</p>` : ''}`; box.dataset.done = '1';
  } catch (e) { box.textContent = 'The text is not available right now.'; }
  alPlace();
}
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && AL.sel) alClose(); });
function texFromBitmap(gl, bmp, fmt) {
  const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
  gl.texImage2D(gl.TEXTURE_2D, 0, fmt, fmt, gl.UNSIGNED_BYTE, bmp); bmp.close();
  gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.BROWSER_DEFAULT_WEBGL);
  for (const [p, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, p, v);
  return t;
}
// the pixels of a map frame, decoded and combined in two background threads, so the page does not stop while a frame is made
const DEC = (() => {
  const src = `onmessage = async (e) => { const { id, bs, one } = e.data; try {
    const m = await Promise.all(bs.map((b) => b && createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }).catch(() => null))); if (!m[0]) throw new Error('frame');
    const w = m[0].width, h = m[0].height, px = (b) => { if (!b) return null; const c = new OffscreenCanvas(w, h), x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(b, 0, 0, w, h); b.close(); return x.getImageData(0, 0, w, h).data; };
    const v = px(m[0]), s = px(m[1]), hh = px(m[2]), n = w * h * 4, out = new Uint8Array(n);
    if (one) for (let i = 0; i < n; i += 4) { const g = v[i + 1]; out[i] = v[i]; out[i + 1] = g >= 128 ? (g - 128) * 2 : 0; out[i + 2] = v[i + 2]; out[i + 3] = g >= 128 ? 0 : g * 2.55; }
    else for (let i = 0; i < n; i += 4) { out[i] = v[i]; out[i + 1] = hh ? hh[i] : 0; out[i + 3] = s ? s[i] : 0; }
    postMessage({ id, w, h, out }, [out.buffer]); } catch (x) { postMessage({ id, err: String(x) }); } };`;
  try {
    const url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' })), W = [new Worker(url), new Worker(url)], wait = new Map(); let n = 0;
    for (const w of W) w.onmessage = (e) => { const k = wait.get(e.data.id); wait.delete(e.data.id); if (e.data.err) k[1](new Error(e.data.err)); else k[0](e.data); };
    return (bs, one) => new Promise((ok, no) => { const id = ++n; wait.set(id, [ok, no]); W[id % 2].postMessage({ id, bs, one: !!one }); });
  } catch (e) { return null; }
})();
function coarseTex(level, f, M = S.meta) {        // the texture of a frame, or null while it loads (loading starts here)
  if (f.kind === 'hour') return null;             // the store's hours have no radar image (see storeHour)
  const k = level + '/' + f.name + '/' + cycId(M), gl = OVERLAY.gl; if (!gl) return null;
  if (CT.tex.has(k)) { const t = CT.tex.get(k); CT.tex.delete(k); CT.tex.set(k, t); return t; }
  if (!CT.loading[k] && DEC) CT.loading[k] = Promise.all([blobFor(level, f.name, M), ...(f.one ? [] : ['snow', 'hail']).map((kind) => typeBlob(kind, level, f.name, M).catch(() => null))]).then((bs) => DEC(bs, f.one)).then((d) => {
    const gl = OVERLAY.gl; if (!gl) return;
    CT.tex.set(k, texPixels(gl, d.w, d.h, d.out)); trimTex(CT.tex, level === 'national' ? 160 : CT.cap); if (map) map.triggerRepaint();
  }).catch(() => {}).finally(() => { delete CT.loading[k]; });
  if (!CT.loading[k]) CT.loading[k] = Promise.all([blobFor(level, f.name, M).then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })),
    ...(f.one ? [] : ['snow', 'hail']).map((kind) => typeBlob(kind, level, f.name, M).then((b) => b && createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).catch(() => null))]).then(([bmp, sb, hb]) => {
    const gl = OVERLAY.gl; if (!gl) { [bmp, sb, hb].forEach((b) => b && b.close()); return; }
    CT.tex.set(k, texLA(gl, bmp, sb, hb, f.one));
    while (CT.tex.size > CT.cap) { const [k0, t0] = CT.tex.entries().next().value; gl.deleteTexture(t0); CT.tex.delete(k0); }
    if (map) map.triggerRepaint();
  }).catch(() => {}).finally(() => { delete CT.loading[k]; });
  return null;
}
function typeBlob(kind, level, name, M = S.meta) {        // the frame's share of snow or hail from the run's packed file, or null
  const L = M && M.long, file = L && L[kind] && L[kind][level]; if (!file) return Promise.resolve(null);
  return detailIndex(file).then(async (ix) => {
    const e = ix.frames && ix.frames[name]; if (!e) return null;
    const r = await fetch(`${DATA}/${file}`, { cache: 'no-store', headers: { Range: `bytes=${e[0]}-${e[0] + e[1] - 1}` } });
    let b = await r.blob(); if (r.status === 200 && b.size !== e[1]) b = b.slice(e[0], e[0] + e[1]); return b;
  });
}
// red = 1 + dBZ (0 = no coverage), green = hail share, alpha = snow share; a frame of the one field (pipeline/field.py): green = freezing rain
// or ice pellets, blue = how solid it is drawn, alpha = snow share
function texLA(gl, bmp, sb, hb, one) {
  const w = bmp.width, h = bmp.height, px = (b) => { const c = new OffscreenCanvas(w, h), x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(b, 0, 0, w, h); return x.getImageData(0, 0, w, h).data; };
  const v = px(bmp), s = sb ? px(sb) : null, hh = hb ? px(hb) : null, out = new Uint8Array(w * h * 4);
  if (one) for (let i = 0; i < out.length; i += 4) { const g = v[i + 1]; out[i] = v[i]; out[i + 1] = g >= 128 ? (g - 128) * 2 : 0; out[i + 2] = v[i + 2]; out[i + 3] = g >= 128 ? 0 : g * 2.55; }
  else for (let i = 0; i < out.length; i += 4) { out[i] = v[i]; out[i + 1] = hh ? hh[i] : 0; out[i + 3] = s ? s[i] : 0; }
  [bmp, sb, hb].forEach((b) => b && b.close());
  return texPixels(gl, w, h, out);
}
const trimTex = (m, cap) => { while (m.size > cap) { const [k0, t0] = m.entries().next().value, gl = OVERLAY.gl; if (gl) gl.deleteTexture(t0); m.delete(k0); } };
function texPixels(gl, w, h, out) {
  const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, out);
  for (const [p, q] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, p, q);
  return t;
}
function coarseFlow(name, M = S.meta) {
  const L = M && M.long, gl = OVERLAY.gl; if (!L || !name || !gl) return null;
  const k = L.base + name; if (CT.flow.has(k)) return CT.flow.get(k);
  if (!CT.flowLoading[k]) CT.flowLoading[k] = fetch(`${DATA}/${L.base}flow/${name}.png`).then((r) => { if (!r.ok) throw new Error('flow ' + r.status); return r.blob(); })
    .then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).then((bmp) => {
      const gl = OVERLAY.gl; if (!gl) { bmp.close(); return; }
      if (CT.flow.size > 12) { for (const [k0, t0] of CT.flow) { gl.deleteTexture(t0); CT.flow.delete(k0); break; } }
      CT.flow.set(k, texFromBitmap(gl, bmp, gl.RGB)); if (map) map.triggerRepaint();
    }).catch(() => {}).finally(() => { delete CT.flowLoading[k]; });
  return null;
}
// the store cell at a point of the radar rectangle (as worker/index.js lccIJ, rounded; (-1, -1) outside the grid), and a map byte's kind
// and level in the lut's colors (pipeline/store.py reg_code: 12 x chance class + 4 x kind + level; 255 no value)
const STORE_GLSL = `
    vec2 storeXY(vec2 t) {      // the point in grid cells, unrounded (cell centers at whole numbers)
      float lon = radians(mix(u_mb.x, u_mb.y, t.x)), lat = 2.0 * atan(exp(mix(u_mb.z, u_mb.w, t.y))) - 1.5707963;
      float d = mod(lon - u_l1.z + 3.1415927, 6.2831853) - 3.1415927, rho = u_l1.y / pow(tan(0.7853982 + 0.5 * lat), u_l1.x);
      return vec2((rho * sin(u_l1.x * d) - u_l2.x) / u_l2.z, (u_l1.w - rho * cos(u_l1.x * d) - u_l2.y) / u_l2.w);
    }
    vec2 storeIJ(vec2 t) {
      vec2 ij = floor(storeXY(t) + 0.5);
      return ij.x < 0.0 || ij.y < 0.0 || ij.x >= u_ln.x || ij.y >= u_ln.y ? vec2(-1.0) : ij;
    }
    // a byte of one hour (ch 0 luminance, 1 alpha) at cell ij; 255 outside the grid
    float storeByte(vec2 ij, float ch) {
      if (ij.x < 0.0 || ij.y < 0.0 || ij.x >= u_ln.x || ij.y >= u_ln.y) return 255.0;
      vec4 s = texture2D(u_k, (ij + 0.5) / u_ln); return floor((ch < 0.5 ? s.r : s.a) * 255.0 + 0.5);
    }
    // bilinear between the four cells around p, of the cells with a value: (value, share of the weight with a value). Chance mode (m 1)
    // reads the chance class (byte / 12), cover mode (m 0) the byte; at a cell center it is that cell's own value
    vec2 storeLin(vec2 p, float ch, float m) {
      vec2 f = floor(p), w = p - f; float s = 0.0, sw = 0.0;
      for (int k = 0; k < 4; k++) {
        vec2 o = vec2(mod(float(k), 2.0), floor(float(k) / 2.0)), wt = mix(1.0 - w, w, o);
        float b = storeByte(f + o, ch), ww = wt.x * wt.y;
        if (b < 254.5) { s += ww * (m > 0.5 ? floor(b / 12.0) : b); sw += ww; }
      }
      return vec2(sw > 0.0 ? s / sw : 0.0, sw);
    }
    vec4 storeColor(float v) {
      v = floor(v + 0.5); if (v > 254.5) return vec4(0.0);
      v -= 12.0 * floor(v / 12.0);
      float k = floor(v / 4.0), lv = v - 4.0 * k, z = k > 0.5 && k < 1.5 ? 5.0 + 10.0 * lv : 15.0 + 10.0 * lv;
      return texture2D(u_lut, vec2(z / 100.0, (k < 0.5 ? 0.5 : k < 1.5 ? 1.5 : 3.5) / 4.0));
    }`;
// the store's hours after the states (rule 3): each hour's chance class read smoothly between the cells (bilinear), the two hours moved
// along the motion between them (pipeline/store.py hour_flows; none where the NBM has only its 6-hour chance) and blended; drawn where it
// is above 9.5, halfway between the classes of 45% and 50%, so at each cell center exactly where that cell's chance is 50% or more. The
// color is the kind and level of the nearer hour, read smoothly in the same way.
function hourProgram(gl) {
  const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(o)); return o; };
  const P = gl.createProgram();
  gl.attachShader(P, sh(gl.VERTEX_SHADER, 'attribute vec2 a_p; attribute vec2 a_t; uniform mat4 u_m; uniform float u_dx; varying vec2 v_t;'
    + 'void main() { v_t = a_t; gl_Position = u_m * vec4(a_p.x + u_dx, a_p.y, 0.0, 1.0); }'));
  gl.attachShader(P, sh(gl.FRAGMENT_SHADER, `precision highp float; varying vec2 v_t;
    uniform sampler2D u_k; uniform sampler2D u_lut; uniform sampler2D u_f; uniform float u_a; uniform float u_op; uniform float u_hf; uniform float u_sh;
    uniform vec4 u_mb; uniform vec4 u_l1; uniform vec4 u_l2; uniform vec2 u_ln;
    ${STORE_GLSL}
    vec4 colorLin(vec2 p, float ch) {      // the kind and level's color, bilinear between the four cells with a value
      vec2 f = floor(p), w = p - f; vec4 c = vec4(0.0); float sw = 0.0;
      for (int k = 0; k < 4; k++) {
        vec2 o = vec2(mod(float(k), 2.0), floor(float(k) / 2.0)), wt = mix(1.0 - w, w, o);
        float b = storeByte(f + o, ch), ww = wt.x * wt.y;
        if (b < 254.5) { c += ww * storeColor(b); sw += ww; }
      }
      return sw > 0.0 ? c / sw : vec4(0.0);
    }
    void main() {
      vec2 p = storeXY(v_t);
      vec2 d = u_hf * (texture2D(u_f, (p + 0.5) / u_ln).rg * 255.0 - 128.0) * 0.5;      // cells per hour, from the first hour to the second
      vec2 pa = p - u_a * d, pb = p + (1.0 - u_a) * d;
      vec2 ca = storeLin(pa, 0.0, 1.0), cb = storeLin(pb, 1.0, 1.0);
      float sa = ca.y * (1.0 - u_a), sb = cb.y * u_a; if (sa + sb < 0.25) { gl_FragColor = vec4(0.0); return; }
      float c = (ca.x * sa + cb.x * sb) / max(sa + sb, 1e-6);
      // the class is the chance in 5% steps; at 50% (step 6) or shaded: from nothing under 10% to full at 70%, at least faint from 10%
      float e = u_sh > 1.5 ? smoothstep(0.5, 1.5, c) * (0.25 + 0.75 * clamp((c - 1.0) / 7.0, 0.0, 1.0))
        : u_sh > 0.5 ? smoothstep(1.5, 2.5, c) * (0.18 + 0.82 * clamp((c - 2.0) / 12.0, 0.0, 1.0)) : smoothstep(9.35, 9.65, c);
      if (e <= 0.0) { gl_FragColor = vec4(0.0); return; }
      vec4 col = u_a < 0.5 ? colorLin(pa, 0.0) : colorLin(pb, 1.0); float a = col.a * e * u_op;
      gl_FragColor = vec4(col.rgb * a, a);
    }`));
  gl.linkProgram(P); if (!gl.getProgramParameter(P, gl.LINK_STATUS)) console.error(gl.getProgramInfoLog(P));
  return P;
}
function coarseProgram(gl) {
  const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(o)); return o; };
  const P = gl.createProgram();
  gl.attachShader(P, sh(gl.VERTEX_SHADER, 'attribute vec2 a_p; attribute vec2 a_t; uniform mat4 u_m; uniform float u_dx; varying vec2 v_t;'
    + 'void main() { v_t = a_t; gl_Position = u_m * vec4(a_p.x + u_dx, a_p.y, 0.0, 1.0); }'));
  gl.attachShader(P, sh(gl.FRAGMENT_SHADER, `precision highp float; varying vec2 v_t;
    uniform sampler2D u_s0; uniform sampler2D u_s1; uniform sampler2D u_s2; uniform sampler2D u_s3; uniform sampler2D u_f; uniform sampler2D u_lut;
    uniform vec4 u_w; uniform vec4 u_o; uniform vec2 u_sc; uniform float u_hf; uniform float u_op; uniform float u_close;
    uniform vec4 u_one; uniform vec4 u_tr; uniform sampler2D u_k; uniform float u_kb; uniform vec4 u_mb; uniform vec4 u_l1; uniform vec4 u_l2; uniform vec2 u_ln;
    ${PRECIP_GLSL}
    ${STORE_GLSL}
    vec4 storeAt(vec2 t) {
      vec2 ij = storeIJ(t); if (ij.x < 0.0) return vec4(0.0);
      vec4 s = texture2D(u_k, (ij + 0.5) / u_ln);
      return mix(storeColor(s.r * 255.0), storeColor(s.a * 255.0), u_kb);
    }
    void main() {
      vec2 v = u_hf * (texture2D(u_f, v_t).rg * 255.0 - 128.0) * 0.5 / ${2 ** 6 * 512}.0 * u_sc;     // motion per 10 minutes, in image units
      vec4 t0 = texture2D(u_s0, v_t + u_o.x * v), t1 = texture2D(u_s1, v_t + u_o.y * v), t2 = texture2D(u_s2, v_t + u_o.z * v), t3 = texture2D(u_s3, v_t + u_o.w * v);
      vec4 c4 = vec4(t0.r, t1.r, t2.r, t3.r);
      vec4 cv = step(vec4(0.5 / 255.0), c4);
      float cov = dot(u_w, cv);
      // the radar's frames (1 + dBZ) and the change's (codes, drawn from the store: u_tr marks them, sw is their weight)
      vec4 wr = u_w * (1.0 - u_tr) * (1.0 - u_one); float sw = dot(u_w, u_tr), covr = dot(wr, cv);
      float dbz = dot(wr, c4) * 255.0 / max(covr, 0.001) - 1.0;
      float sn = smoothstep(0.4, 0.6, dot(wr * cv, vec4(t0.a, t1.a, t2.a, t3.a)) / max(covr, 0.001));    // share of snow (alpha)
      float hl = smoothstep(0.15, 0.35, dot(wr * cv, vec4(t0.g, t1.g, t2.g, t3.g)) / max(covr, 0.001)) * smoothstep(38.0, 42.0, dbz);   // hail (green)
      float x = clamp(dbz / 100.0, 0.0, 1.0);
      float ic = iceAt(v_t);
      vec3 o = oursAt(v_t); sn = mix(sn, smoothstep(0.4, 0.6, o.x), o.z);       // the type is ours where our frames cover the point
      vec4 c = mix(mix(mix(texture2D(u_lut, vec2(x, 0.5 / 4.0)), texture2D(u_lut, vec2(x, 1.5 / 4.0)), sn), texture2D(u_lut, vec2(x, 3.5 / 4.0)), ic), texture2D(u_lut, vec2(x, 2.5 / 4.0)), hl);
      c = lightPrecip(c, dbz, v_t, ic);
      if (sw > 0.0) c = mix(c, storeAt(v_t), sw);
      c.a *= 1.0 - o.z * (1.0 - o.y);      // rule 1: where our frames cover the point, only our wet state is drawn (the radar layer has none)
      vec4 w1 = u_w * u_one * cv; float s1 = dot(w1, vec4(1.0));
      if (s1 > 0.0) {                      // the one field after 2 hours: its own intensity, type and how solid (each weighted by how solid)
        vec4 bl = vec4(t0.b, t1.b, t2.b, t3.b) * w1; float sb = dot(bl, vec4(1.0)), q = max(sb, 0.0001);
        float x1 = clamp((max(dot(bl, c4) * 255.0 / q - 1.0, 12.0)) / 100.0, 0.0, 1.0);
        float s = smoothstep(0.4, 0.6, dot(bl, vec4(t0.a, t1.a, t2.a, t3.a)) / q), i1 = smoothstep(0.45, 0.55, dot(bl, vec4(t0.g, t1.g, t2.g, t3.g)) / q);
        vec4 d = mix(mix(texture2D(u_lut, vec2(x1, 0.5 / 4.0)), texture2D(u_lut, vec2(x1, 1.5 / 4.0)), s), texture2D(u_lut, vec2(x1, 3.5 / 4.0)), i1);
        d.a *= sb / s1;
        float all = covr + s1, a1 = d.a * s1 / all, a0 = c.a * covr / all;
        c = vec4((d.rgb * a1 + c.rgb * a0) / max(a0 + a1, 0.0001), a0 + a1);
      }
      float k = clamp((c.a - 0.62) / 0.2, 0.0, 1.0);
      float a = c.a * smoothstep(0.3, 0.7, cov) * u_op * mix(1.0, mix(0.3, 1.0, k), u_close);
      gl_FragColor = vec4(c.rgb * a, a);
    }`));
  gl.linkProgram(P); if (!gl.getProgramParameter(P, gl.LINK_STATUS)) console.error(gl.getProgramInfoLog(P));
  return P;
}
// with the view at rest: the index of every frame, the motion fields, and the compressed tiles on screen, nearest the current time first
function prefetchFine() {
  if (vid() || S.layer !== 'precip' || !map || !OVERLAY.gl || map.getZoom() < DETAIL_MIN || !FN.frames.length) return;
  const dx = Math.round((map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360), tok = FN.pf = (FN.pf || 0) + 1;
  // in the order the loop will play them from the current time (a new radar cycle brings a new forecast file, which playback reaches
  // within seconds), four frames at a time; a newer call (view moved, new cycle) replaces this one
  const F = FN.frames, i0 = Math.max(0, F.findIndex((f) => f.t >= S.T - 0.01)), order = F.slice(i0).concat(F.slice(0, i0));
  // first the tiles on screen for every frame; while the loop plays, then one ring of tiles beyond the view for every frame, so that small
  // moves find their tiles already here (paused, the drawing loads the ring for the frames on screen only, which costs far less)
  const jobs = order.map((fr) => [fr, 0]).concat(S.playing ? order.map((fr) => [fr, 1]) : []);
  let k = 0;
  const worker = async () => {
    while (k < jobs.length && tok === FN.pf) {
      const [fr, m] = jobs[k++];
      try { await detailIndex(fr.file); } catch (e) { continue; }
      if (!FN.flowTex.has(fr.flow)) loadFlow(fr.flow);
      await Promise.all(fineTiles([fr], dx, m).map((t) => tileBlob(fr, t).catch(() => {})));
    }
  };
  for (let j = 0; j < 4; j++) worker();
}
function arrowsVis() {
  if (!map || !map.getLayer('motion')) return;
  const world = 512 * Math.pow(2, map.getZoom()), span = (COORDS[1][0] - COORDS[0][0]) / 360;
  const on = S.arrows && S.layer === 'precip' && world * (1 - span) >= map.getCanvas().clientWidth;
  map.setLayoutProperty('motion', 'visibility', on ? 'visible' : 'none');
}
function restyle() {
  if (VID) drawScale();
  if (F.data) renderAll();
  if (!map) return;
  clearUrls();
  map.setStyle(STYLES[S.theme]);
  map.once('styledata', () => { const t = setInterval(() => { if (map.isStyleLoaded()) { clearInterval(t); addLayers(); showFrame(); } }, 50); });
}
function setMotion() {
  if (!S.motion || !map || !map.getSource('motion')) return;
  S.mT = VID ? S.T : null; S.mR = VID && VID.issued;          // with the video radar the arrows are the motion at the moment shown; at the newest scan otherwise
  const f = S.motion.vectors.map(([lon, lat, u0, v0]) => [lon, lat, ...((VID && VID.flow(lon, lat, S.T)) || [u0, v0])]).map(([lon, lat, u, v]) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties: { bearing: (Math.atan2(u, v) * 180 / Math.PI + 360) % 360, speed: Math.hypot(u, v) } }));
  map.getSource('motion').setData({ type: 'FeatureCollection', features: f });
}
// ---- a look at another place from the map: a click opens a card with the place's name and the radar there; "Weather here" shows that place
// in every view without saving it (a bar says so, with the way back); "Keep this place" makes it the place, as a search would
function pickBind() {
  map.on('click', (e) => {
    if (TMP.at) pickClose();        // a single click anywhere on the map closes the card; a double click opens one at the new spot
    if (map.getLayer('ski-dot') && map.queryRenderedFeatures(e.point, { layers: ['ski-dot'] }).length) return;
    if (AL.on) { const ids = map.getStyle().layers.map((l) => l.id).filter((id) => /^al-.*fill$/.test(id)); if (ids.length && map.queryRenderedFeatures(e.point, { layers: ids }).length) { pickClose(); return; } }
    const t = TMP.tap, now = Date.now(); TMP.tap = { t: now, x: e.point.x, y: e.point.y };
    if (!t || now - t.t > 400 || Math.hypot(e.point.x - t.x, e.point.y - t.y) > 20) return;
    TMP.tap = null; pickAt(e.lngLat.lat, e.lngLat.lng);
  });
  map.on('move', pickPlace);
}
async function pickAt(lat, lon) {
  const seq = ++TMP.seq; skiClose(); alClose();
  TMP.at = { lat, lon, name: null, ok: false, tl: null, wait: true };
  pickCard(); pickPlace();
  // the place's forecast, the same single request as for one's own place (kept at the edge a few minutes)
  apiForecast(lat, lon, (k, v) => { if (seq === TMP.seq && k === 'tl' && v != null) { TMP.at.tl = v; TMP.at.wait = false; pickCard(); pickPlace(); } })
    .catch(() => {}).finally(() => { if (seq === TMP.seq && TMP.at.wait) { TMP.at.wait = false; pickCard(); pickPlace(); } });
  // the place's name: at most one lookup a second (the free service's limit), only the newest click
  const wait = TMP.last + 1100 - Date.now(); if (wait > 0) await new Promise((ok) => setTimeout(ok, wait));
  if (seq !== TMP.seq) return; TMP.last = Date.now();
  try {
    const r = await (await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&addressdetails=1&zoom=12&lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}`)).json();
    if (seq !== TMP.seq) return;
    const us = r && r.address && r.address.country_code === 'us';
    TMP.at.name = us ? placeName(r) : null; TMP.at.ok = us; TMP.at.out = !us && !!(r && r.address);
  } catch (e) { if (seq === TMP.seq) { TMP.at.ok = true; TMP.at.name = null; } }
  if (seq === TMP.seq) { if (TMP.at.ok && !TMP.at.name) TMP.at.name = `${Math.abs(lat).toFixed(2)}° ${lat >= 0 ? 'N' : 'S'}, ${Math.abs(lon).toFixed(2)}° ${lon >= 0 ? 'E' : 'W'}`; pickCard(); pickPlace(); }
}
// the card's weather: now (temperature and words, the words not speaking of precipitation the radar there does not show), today's high and
// tonight's low, the wind
function pickWx(x) {
  const tl = x.tl; if (!tl || !tl.now) return '';
  const n = tl.now, now = Date.now(), h0 = (tl.hours || []).find((h) => h.t + H1 > now), td = (tl.days || []).find((d) => d.t1 > now) || {};
  const word = n.word || '';         // the timeline's words for now, which follow the radar there (worker/timeline.js nowAndSoon)
  const tb = (f) => `<b class="tc" style="${tvars(f)}">${deg(f)}</b>`;
  const calm = n.wind == null || U.w(n.wind) === 0, gust = n.gust != null && n.gust >= (n.wind || 0) + 5 ? U.w(n.gust) : null;
  const wind = n.wind == null ? '' : calm ? 'Calm' : `${n.wdir != null ? compass16(n.wdir) + ' ' : ''}${U.w(n.wind)} ${U.wu()}${gust ? `, gusts ${gust}` : ''}`;
  return `<div class="pk-now">${tb(n.temp)}<span>${esc(word)}</span></div>`
    + `<div class="pk-l">High ${tb(td.hi)} &middot; Low ${tb(td.lo)}${wind ? ` &middot; Wind ${wind}` : ''}</div>`;
}
function pickCard() {
  const c = $('pkcard'), x = TMP.at; if (!x) return;
  const name = x.name ? esc(x.name) : x.out ? 'Outside the United States' : 'Finding the place…';
  c.innerHTML = `<div class="sk-h"><div class="sk-n"><h3>${name}</h3></div><button type="button" class="sk-x" aria-label="Close">&times;</button></div>`
    + (VID ? '<div class="pk-l" id="pkAt" hidden></div>' : '') + `<div class="pk-r">${x.out ? 'Forecasts here cover the United States.' : pickWx(x) || (x.wait ? '<div class="pk-load" role="status"><span>Loading the forecast</span><i class="pk-busy"></i></div>' : '<div class="pk-l">The forecast is not available here right now.</div>')}</div>`
    + (x.ok ? `<div class="pk-b"><button type="button" class="tbtn pri" data-pk="keep">Make this my place</button></div>` : '');
  c.hidden = false; pickNow();
  c.onclick = (e) => {
    if (e.target.closest('.sk-x')) { pickClose(); return; }
    const b = e.target.closest('[data-pk]'); if (!b) return; const p = TMP.at; pickClose();
    setLocation(p.lat, p.lon, p.name, null, true);
  };
}
// with the video radar: what falls at the open card's spot at the moment the map shows
function pickNow() {
  TMP.now = 0; const el = $('pkAt'); if (!VID || !TMP.at || !el) return;
  const w = vid() && !TMP.at.out ? VID.at(TMP.at.lat, TMP.at.lon) : ''; if (w) el.textContent = `${$('tlabel').textContent}: ${w}`; else if (vid() && !TMP.at.out) return; el.hidden = !w;
}
function pickClose() { TMP.at = null; TMP.seq++; $('pkcard').hidden = true; $('pkcard').innerHTML = ''; $('pktip').hidden = true; }
function pickPlace() {      // beside the spot on wider screens (as the alert card); at the bottom on phones
  const card = $('pkcard'), tip = $('pktip'); if (!TMP.at || card.hidden || !map) return;
  if (SKI_SHEET.matches) { tip.hidden = true; return; }
  const W = map.getContainer().clientWidth, H = map.getContainer().clientHeight, w = card.offsetWidth, h = card.offsetHeight;
  const p = map.project([TMP.at.lon, TMP.at.lat]), x = p.x, y = p.y, off = x < -10 || x > W + 10 || y < -10 || y > H + 10;
  card.style.visibility = off ? 'hidden' : ''; tip.hidden = off; if (off) return;
  const right = x + 18 + w <= W - 8 || x < W / 2, left = right ? Math.min(x + 18, W - 8 - w) : x - 18 - w;
  card.style.left = `${Math.max(8, left)}px`; card.style.top = `${Math.max(8, Math.min(H - h - 8, y - h / 2))}px`;
  tip.className = right ? 'r' : 'l'; tip.style.left = `${right ? x + 11 : x - 25}px`; tip.style.top = `${y - 7}px`;
}
function setMarker() {
  if (!map || !S.loc) return;
  if (S.marker) S.marker.remove();
  S.marker = new maplibregl.Marker({ color: '#0b6bcb' }).setLngLat([S.loc.lon, S.loc.lat]).addTo(map);
}
function showFrame() {
  if (!S.meta || !S.mapReady) return;
  if (vid()) {                 // the radar alone is drawn again (radar.js show); the clock's words and the alerts when the minute changes
    const k = Math.round(S.T) + '|' + S.meta.issued; if (k !== S.lab || !S.playing) { S.lab = k; updateLabels(); } else if (document.activeElement !== $('slider')) $('slider').value = S.T;
    // the arrows follow about once a second while the loop plays: each change makes the whole map draw itself once
    if (S.arrows && S.motion && (S.mR !== VID.issued || Math.abs(S.T - (S.mT ?? 1e9)) > (S.playing ? 30 * S.speed : 3))) setMotion();
    if (TMP.at && !TMP.now) TMP.now = setTimeout(pickNow, 150); if (map) VID.show(); return;
  }
  S.idx = nearestFrame(S.T);
  updateLabels(); if (map) map.triggerRepaint();
}
function nearestFrame(T) { let b = 0; S.frames.forEach((f, i) => { if (Math.abs(f.minutes - T) < Math.abs(S.frames[b].minutes - T)) b = i; }); return b; }
// The timeline: one time scale from start to end (the owner, 2026-12-22: a loop that changes speed reads wrong). Slider positions are
// minutes after the newest scan; playback runs at one rate in minutes per second, times the speed the visitor chooses (1x to 4x).
const RADAR_END = 120;
const tPos = (T) => T, posT = (p) => p;
function updateLabels() {
  if (document.activeElement !== $('slider')) $('slider').value = tPos(S.T);
  alTimeChanged();
  const T = S.T, m = Math.round(T), t = new Date(Date.parse(S.meta.issued) + T * 60000);
  // two lines in every state, so the box never changes size: the clock time, then what the frame is
  $('tlabel').textContent = t.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  const ahead = m < 120 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`;
  $('tclock').textContent = m === 0 ? 'Latest observation' : (m < 0 ? `Observed ${-m} min ago` : `Forecast, in ${ahead}`);
  $('tclock').classList.toggle('fc', m > 0); $('toNow').disabled = Math.abs(T - nowT()) < 0.05;
  // the legend names what the frame shows: after the states, the hours where the chance is 50% or more (rule 3); the cloud cover after the
  // newest satellite image
  if (S.layer === 'clouds') {
    const fc = SAT.frames.length && T > SAT.nowT + 0.01;
    $('mtitle').textContent = fc ? 'Cloud cover' : 'Clouds from satellite'; $('crlab').textContent = fc ? 'Cloud cover' : 'Cloud tops'; $('crsl').textContent = fc ? '0 to 100%' : 'low to high';
  } else if (S.layer === 'precip') $('mtitle').textContent = S.raw ? 'Radar reflectivity' : S.meta._hfirst != null && T >= S.meta._hfirst - 0.01 ? (SHADE === 1 || SHADE === 3 ? 'Precipitation, chance in the hour' : 'Precipitation, 50% chance or more') : 'Precipitation';
  const a = tPos(S.Tmin), span = tPos(S.Tmax) - a, p = (nowT() - a) / span * 100, q = (tPos(Math.min(S.Tmax, RADAR_END)) - a) / span * 100;
  $('slider').style.background = `linear-gradient(90deg, var(--line2) 0 ${p}%, var(--fcst-bg) ${p}% ${q}%, var(--model-bg) ${q}% 100%)`;
}
function preload() {
  if (vid()) return;
  if (S.layer === 'clouds') { satPreload(); return; }
  if (S.layer === 'snow') return;
  const order = S.frames.map((f, i) => [Math.abs(f.minutes) + (f.minutes < 0 ? 1000 : 0), f]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
  const level = S.level; let i = 0;
  const next = async () => { while (i < order.length && S.level === level) { const f = order[i++]; if (f.kind === 'hour') continue; try { await blobFor(level, f.name); coarseTex(level, f); } catch (e) {} } };
  next(); next();
}
// The loop runs on a continuous clock: S.T in minutes from the newest scan. At detail zoom the 1 km frames are morphed, so it plays as motion;
// zoomed out, the 4.4 km frame nearest the clock is shown. The clock waits when the next 1 km frames are not loaded yet.
const PLAY_RATE = 30 / 1000;              // minutes of weather per millisecond at 1x: the radar loop (the past hour to about 6.5 hours) in about 15 s
const SPEEDS = [1, 2, 3, 4];
S.speed = SPEEDS.includes(+store.get('ww.speed')) ? +store.get('ww.speed') : 1;
function setSpeed(v) { S.speed = v; store.set('ww.speed', String(v)); $('speed').textContent = v + '\u00d7'; $('speed').setAttribute('aria-label', `Playback speed ${v} times`); }
function setPlaying(on) {
  S.playing = on; $('play').innerHTML = on ? '&#10074;&#10074;' : '&#9654;'; cancelAnimationFrame(S.raf);
  if (!on) return;
  let last = performance.now(), hold = 0;
  const tick = (now) => {
    // real time drives the clock: a slow frame skips ahead instead of slowing the loop (the cap only covers a return to a hidden tab)
    if (now - last < 13.5) { S.raf = requestAnimationFrame(tick); return; }        // at most about 72 pictures a second, on a screen of 120 Hz or more every second or third refresh
    const dt = Math.min(400, now - last); last = now;
    if (hold > 0) { hold -= dt; prepStart(); if (S.layer === 'precip') readyAhead(S.Tmax); if (hold <= 0) { if (canAdvance(S.Tmin)) S.T = S.Tmin; else hold = 1; } }
    else { const nT = Math.min(S.Tmax, S.T + dt * PLAY_RATE * S.speed); if (canAdvance(nT)) { S.T = nT; if (S.T >= S.Tmax) hold = 1600; } }
    showFrame(); S.raf = requestAnimationFrame(tick);
  };
  S.raf = requestAnimationFrame(tick);
}
// the n frames the loop reaches next, made ready before the clock gets there: ours and the 4.4 km images, past the end from the start again.
// Zoomed in, the loop holds more frames than are kept as textures (about 38 of ours, 58 images, 8 MB each), so on every pass they are made
// again; the whole-country images are small and all are kept
function readyAhead(T, n = 7) {
  if (vid()) return VID.can(T);
  const P = precipFrames(), F = S.frames, go = (L, m, fn) => { if (!L.length) return true; let i = L.findIndex((f) => m(f) > T); if (i < 0) i = L.length; let ok = true; for (let j = i; j < i + n; j++) if (!fn(L[j % L.length])) ok = false; return ok; };
  const a = S.raw ? true : go(P, (f) => f.m, (f) => !!precipTex(S.level, f)), b = go(F, (f) => f.minutes, (f) => f.kind === 'hour' || !!coarseTex(S.level, f)); return a && b;
}
function canAdvance(T) {
  if (!map || !S.meta || S.layer === 'snow') return true;
  if (S.layer === 'clouds') {            // the two cloud images either side of T; their neighbors and the next two start loading
    const q = satQuad(T); if (!q) return true;
    const lv = satLevel(), rd = (f) => (f.cover ? !!storeHour(f.hour, S.meta, 'cover') : !!satTex(lv, f));
    const ok = rd(q.frames[1]) && rd(q.frames[2]); rd(q.frames[0]); rd(q.frames[3]);
    const i = SAT.frames.indexOf(q.frames[3]); for (const f of SAT.frames.slice(i + 1, i + 3)) rd(f);
    return held(ok);
  }
  if (vid()) return VID.can(T);
  if (S.layer === 'precip') readyAhead(T);
  const fineOn = S.meta.fine && map.getZoom() >= DETAIL_MIN && FN.frames.length && T <= FN.frames[FN.frames.length - 1].t + 0.01;
  if (!fineOn) {           // the 4.4 km or 17.6 km frames: the four being drawn and the motion; the next two start loading
    const q = coarseQuad(T); if (!q) return true;
    let ok = quadReady(q, S.level) && precipReady(T, S.level);
    const i = S.frames.indexOf(q.frames[3]); for (const f of S.frames.slice(i + 1, i + 3)) frameLoad(S.level, f);
    if (FN.frames.length && T > FN.frames[FN.frames.length - 1].t) prepStart();
    return held(ok, T);
  }
  const dx = Math.round((map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360), p = finePair(T); if (!p) return true;
  // textures: the frames on screen and up to six ahead (scans come every 2 minutes, a new one about six times a second), within a budget of
  // about 96 MB (160 tiles); zoomed out, with many tiles on screen, fewer frames are prepared ahead, so the frames being drawn are never evicted
  const nt = Math.max(1, fineTiles(p.list, dx).length), ahead = Math.max(2, Math.min(6, Math.floor(160 / nt) - 4));
  FN.cap = Math.max(160, nt * (4 + ahead));
  const ok = fineReady([p.A, p.B], dx, true) && precipReady(T, 'regional'); fineReady([p.A0, p.B1], dx, true);
  const i = FN.frames.indexOf(p.B1);
  for (let j = i; j >= 0 && j < Math.min(FN.frames.length - 1, i + ahead); j++) fineReady([FN.frames[j + 1]], dx, true);
  return held(ok, T);
}
// The clock waits for frames that are loading. After 1.5 s it moves on if the 4.4 km image can be drawn at T (blurry rather than empty;
// what is loaded at 1 km is drawn over it); after 15 s it moves on whatever is loaded, so a frame that cannot load does not stop the loop.
function held(ok, T) {
  if (ok) { FN.held = 0; return true; }
  if (!FN.held) FN.held = performance.now();
  const w = performance.now() - FN.held;
  // where the 1 km tiles are not ready yet the 4.4 km frames are drawn for that moment, so the loop keeps one speed (the owner, 2026-12-22);
  // but never without our own frames: the map then drew the raw radar, without our snow and rain, for a moment (the flicker of 2026-12-22)
  return T === undefined ? w > 1500 : w > 15000 || (coarseDrawable(T) && precipReady(T, S.level));
}
function coarseDrawable(T) {      // as renderCoarse: the loaded frames around T carry at least 0.3 of the weight
  const q = coarseQuad(T); if (!q) return true;
  if (q.frames[1].kind === 'hour') return quadReady(q, S.level);
  return q.w.reduce((s, x, i) => s + (coarseTex(S.level, q.frames[i]) ? x : 0), 0) >= 0.3;
}
// While the 2 to 6 hour frames play and in the pause at the end, nothing is drawn at 1 km: the frames that start the loop are made ready
// again then (the texture budget cannot hold the whole hour, so they were given up on the way), as many as the budget holds.
function prepStart() {
  if (vid() || S.layer !== 'precip' || !map || !OVERLAY.gl || !S.meta || !S.meta.fine || map.getZoom() < DETAIL_MIN || !FN.frames.length) return;
  const dx = Math.round((map.getCenter().lng - (COORDS[0][0] + COORDS[1][0]) / 2) / 360);
  const nt = Math.max(1, fineTiles([FN.frames[0]], dx).length), k = Math.max(1, Math.min(6, Math.floor(FN.cap / nt) - 1));
  for (const fr of FN.frames.slice(0, k)) fineReady([fr], dx, true);
  const q = coarseQuad(S.Tmin); if (q) q.frames.forEach((f) => coarseTex(S.level, f));
}
function notice(msg) { const n = $('notice'); if (!msg && vid()) msg = VID.bad; if (!msg) { n.hidden = true; return; } n.textContent = msg; n.hidden = false; }
// the time range of the loop: the past hour and the forecast for precipitation, the past hour of satellite images for clouds
function setRange() {
  if (S.layer === 'clouds' && SAT.frames.length) { S.Tmin = SAT.frames[0].t; S.Tmax = SAT.frames[SAT.frames.length - 1].t; }
  else { S.Tmin = Math.min(S.frames[0].minutes, FN.frames.length ? FN.frames[0].t : 0); S.Tmax = S.frames[S.frames.length - 1].minutes; }
  $('slider').min = tPos(S.Tmin); $('slider').max = tPos(S.Tmax);
}
function setLayer(l) {
  S.layer = ['clouds', 'snow'].includes(l) ? l : 'precip'; document.body.dataset.layer = S.layer;
  const raw = l === 'radar';
  if (raw !== !!S.raw) { S.raw = raw; PT.listKey = null; if (S.meta) { S.frames = framesOf(S.meta); fineSetup(); } }
  document.querySelectorAll('#layers button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.layer === (S.raw && S.layer === 'precip' ? 'radar' : S.layer)));
  $('mtitle').textContent = S.layer === 'clouds' ? 'Clouds from satellite' : S.raw ? 'Radar reflectivity' : 'Precipitation';
  skiVis(); alTimeChanged();
  if (S.layer === 'snow') { if (S.playing) setPlaying(false); arrowsVis(); snowUI(); if (map) map.triggerRepaint(); return; }
  if (!S.meta || !S.frames.length) return;
  setRange(); S.T = Math.max(S.Tmin, Math.min(S.Tmax, S.T));
  notice(S.layer === 'clouds' && !SAT.frames.length ? 'The satellite images are not available right now.' : '');
  arrowsVis(); preload(); prefetchFine(); refreshHeadline(); showFrame();
}
async function refreshHeadline() {
  if (!S.meta) return;
  if (S.layer === 'snow') { snowUI(); if (SKI.on) skiLoad(); return; }
  const issued = S.layer === 'clouds' && SAT.frames.length ? new Date(Date.parse(S.meta.issued) + SAT.nowT * 60000) : new Date((vid() && VID.issued) || S.meta.issued), age = Math.round((Date.now() - issued.getTime()) / 60000);
  // the time of the latest image is on the timeline; here only a warning when it is old
  $('sub').textContent = age > STALE_MIN ? `latest image ${age} minutes old` : '';
}
async function radarCycle(first) {      // the map's frames: on first load and when new data is published
  try {
    const changed = await getMeta();
    if (!changed && !first) return;
    await cycleTail(first, changed);
  } catch (e) {
    if (!S.meta) notice('The radar service is not reachable right now. Try again in a few minutes.');
  }
}
async function cycleTail(first, changed) {
  {
    fineSetup(); satSetup(); setRange();
    S.T = first ? nowT() : Math.max(S.Tmin, Math.min(S.Tmax, S.T || 0));
    prefetchFine();
    notice(S.layer === 'clouds' && !SAT.frames.length ? 'The satellite images are not available right now.' : '');
    fetch(`${DATA}/${S.meta.base}motion.json`).then((x) => x.json()).then((m) => { S.motion = m; setMotion(); }).catch(() => {});
    S.level = map && map.getZoom() >= LEVEL_ZOOM ? 'regional' : 'national';
    await showFrame(); preload(); refreshHeadline();
    if (first && !reduceMotion && !(vid() && VID.bad)) { const t0 = performance.now(), go = () => { if (S.layer === 'snow' || S.playing) return; const w = performance.now() - t0; if (S.layer !== 'precip' || w > 8000 || (w > 1200 && S.mapReady && OVERLAY.gl && readyAhead(S.T - 0.01, 4) && (vid() || precipReady(S.T, S.level)))) setPlaying(true); else setTimeout(go, 120); }; setTimeout(go, 1200); }
  }
}

// ---- controls -------------------------------------------------------------------------------------------------------------
// Four views, one shown at a time, each with its own address (#radar, #week, #almanac; Today has none; no element may use these as ids, or the browser scrolls to it), so the back button and links work.
const VIEWS = ['today', 'radar', 'week', 'almanac'];
const viewFromHash = () => { const v = location.hash.slice(1); return VIEWS.includes(v) ? v : 'today'; };
function setView(v, push = true) {
  if (!VIEWS.includes(v)) v = 'today';
  const was = S.view; S.view = v; document.body.dataset.view = v; $('hdr').classList.remove('away');
  document.querySelectorAll('#tabbar button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.view === v));
  document.querySelectorAll('#secnav a').forEach((a) => { if (a.dataset.view === v) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
  if (push && v !== was) history.pushState(null, '', v === 'today' ? location.pathname + location.search : '#' + v);
  setHH();
  if (v === 'radar') { loadMap(); if (map) map.resize(); } else { if (S.playing) setPlaying(false); window.scrollTo(0, 0); }
  if (v === 'week' && F.data) { drawWeekChart(F.data); renderRail(); onStripScroll(); }
  if (v === 'today' && F.data) renderNext(F.data);
  if (v === 'almanac' && F.data) loadAlmanac(F.data);
}
addEventListener('popstate', () => setView(viewFromHash(), false));
// the place menu's lists (kept in this browser): up to five favorites, which stay until unstarred, in the order they were starred; and the
// last five other places chosen by name, the oldest dropped first
const FAV_MAX = 5, RECENT_MAX = 5;
const listOf = (k) => { try { const v = JSON.parse(store.get(k) || '[]'); return Array.isArray(v) ? v : []; } catch (e) { return []; } };
const favList = () => listOf('ww.fav'), recentList = () => listOf('ww.recent');
const samePlace = (a, b) => Math.abs(a.lat - b.lat) < 0.01 && Math.abs(a.lon - b.lon) < 0.01;
const isFav = (x) => favList().some((y) => samePlace(x, y));
const plain = (x) => ({ lat: x.lat, lon: x.lon, name: x.name, ...(x.slug ? { slug: x.slug } : {}) });
function setFav(x, on) {
  const f = favList().filter((y) => !samePlace(x, y)), r = recentList().filter((y) => !samePlace(x, y));
  if (on) { if (f.length >= FAV_MAX) return; f.push(plain(x)); } else r.unshift(plain(x));
  store.set('ww.fav', JSON.stringify(f)); store.set('ww.recent', JSON.stringify(r.slice(0, RECENT_MAX + 1)));
  renderRecent();
}
const STAR = (on) => `<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2.6l2.3 4.7 5.1.7-3.7 3.6.9 5.1L10 14.3l-4.6 2.4.9-5.1-3.7-3.6 5.1-.7z" fill="${on ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
const CLOCK = '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M10 6v4.5l3 2" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';
const PIN = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2a6 6 0 0 0-6 6c0 4.5 6 10 6 10s6-5.5 6-10a6 6 0 0 0-6-6z" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="10" cy="8" r="2.2" fill="currentColor"/></svg>';
const CHECK = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4.5 10.5l3.6 3.6 7.4-8" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
function renderRecent() {
  const cur = S.loc && S.loc.name ? S.loc : null, notCur = (x) => !cur || !samePlace(x, cur);
  const fav = favList(), favs = fav.filter(notCur), full = fav.length >= FAV_MAX;
  const rec = recentList().filter((x) => notCur(x) && !fav.some((y) => samePlace(x, y))).slice(0, RECENT_MAX);
  const star = (x, on, k) => {
    const off = !on && full, label = on ? `Remove ${esc(x.name)} from favorites` : off ? 'Remove a favorite to add another' : `Add ${esc(x.name)} to favorites`;
    return `<button class="plst${on ? ' on' : ''}" type="button" data-s="${k}" aria-pressed="${on}" aria-label="${label}" title="${label}"${off ? ' disabled' : ''}>${STAR(on)}</button>`;
  };
  const row = (x, k, ic, extra) => `<li><button class="plrow" type="button" data-i="${k}">${ic}<span>${esc(x.name)}</span></button>${extra}</li>`;
  const all = { c: cur }; favs.forEach((x, i) => { all['f' + i] = x; }); rec.forEach((x, i) => { all['r' + i] = x; });
  $('recent').innerHTML = (cur ? `<ul class="plcur"><li><span class="plrow plnow" aria-label="Shown now: ${esc(cur.name)}">${CHECK}<span>${esc(cur.name)}</span></span>${star(cur, isFav(cur), 'c')}</li></ul>` : '')
    + (favs.length ? `<h4>Favorites</h4><ul>${favs.map((x, i) => row(x, 'f' + i, PIN, star(x, true, 'f' + i))).join('')}</ul>` : '')
    + (rec.length ? `<h4>Recent</h4><ul>${rec.map((x, i) => row(x, 'r' + i, CLOCK, star(x, false, 'r' + i)
      + `<button class="plx" type="button" data-x="r${i}" aria-label="Remove ${esc(x.name)}">&times;</button>`)).join('')}</ul>` : '');
  $('recent').onclick = (e) => {
    const b = e.target.closest('[data-i],[data-x],[data-s]'); if (!b) return; e.stopPropagation();
    if (b.dataset.s) { const x = all[b.dataset.s]; setFav(x, !isFav(x)); return; }
    if (b.dataset.x) { const x = all[b.dataset.x]; store.set('ww.recent', JSON.stringify(recentList().filter((y) => !samePlace(y, x)))); renderRecent(); return; }
    const x = all[b.dataset.i]; setLocation(x.lat, x.lon, x.name, x.slug || null);
  };
}
function setLocation(lat, lon, name, slug = null, stay = false) {
  S.loc = { lat: Math.round(lat * 1000) / 1000, lon: Math.round(lon * 1000) / 1000, name: name || '' };
  if (slug) S.loc.slug = slug;
  store.set('ww.loc', JSON.stringify(S.loc));
  // a favorite is not added to the recent places; the place left behind stays in them (current place plus the five shown)
  if (name && !isFav(S.loc)) store.set('ww.recent', JSON.stringify([plain(S.loc), ...recentList().filter((x) => !samePlace(x, S.loc) && !isFav(x))].slice(0, RECENT_MAX + 1)));
  // a place with its own page opens that page; any other place opens the main page, so the address always matches the place shown
  if (slug && (!PAGE || PAGE.slug !== slug)) { location.assign(`${BASE}weather/${slug}/`); return; }
  if (!slug && PAGE) { location.assign(BASE + (stay ? '#' + S.view : '')); return; }
  S.day = null; F.data = null;
  $('place').textContent = name || 'Your location'; $('q').value = ''; $('q').blur(); openSearch(false);
  if (map) { setMarker(); if (!stay) map.flyTo({ center: [lon, lat], zoom: 7.5, essential: false }); }
  if (!stay) setView('today');
  loadForecast();
}
$('loc').onclick = () => {
  if (!navigator.geolocation) { $('msg').hidden = false; $('msg').textContent = 'Location is not available in this browser. Use the search box.'; return; }
  navigator.geolocation.getCurrentPosition((p) => setLocation(p.coords.latitude, p.coords.longitude, ''),
    () => { $('msg').hidden = false; $('msg').textContent = 'Location was not shared. Use the search box instead.'; }, { timeout: 10000, maximumAge: 600000 });
};
$('search').onsubmit = async (e) => {
  e.preventDefault(); const q = $('q').value.trim(); if (!q) return;
  try {
    const r = await fetch('https://nominatim.openstreetmap.org/search?format=json&addressdetails=1&limit=1&countrycodes=us&q=' + encodeURIComponent(q));
    const j = await r.json();
    if (!j.length) { $('msg').hidden = false; $('msg').textContent = 'No match in the United States.'; return; }
    const la = parseFloat(j[0].lat), lo = parseFloat(j[0].lon), nm = placeName(j[0]), pg = await findPage(la, lo, nm);
    if (pg) setLocation(pg[1], pg[2], pg[3], pg[0]); else setLocation(la, lo, nm);
  } catch (err) { $('msg').hidden = false; $('msg').textContent = 'Place search is not available right now.'; }
};
// a search result's name as "Place, ST": the city, town or village of the address (a ZIP code or a street address otherwise came first,
// as in "14548, Village of Manchester"), without the "Village of" or "Town of" that OpenStreetMap puts in some official names
function placeName(r) {
  const a = r.address || {}, st = String(a['ISO3166-2-lvl4'] || '').replace(/^US-/, '');
  const c = String(a.city || a.town || a.village || a.hamlet || a.suburb || a.municipality || a.county || r.name || '').replace(/^(City|Town|Village|Borough|Township|Hamlet) of /i, '');
  return c ? (st ? `${c}, ${st}` : c) : String(r.display_name).split(',').slice(0, 2).join(',');
}
// the frozen header: search opens under it; the current temperature appears once the Now card is out of view; the section in view is marked
function openSearch(on, focus = true) {
  if (!on && !S.loc) on = true;
  $('searchbar').hidden = !on; $('placeBtn').setAttribute('aria-expanded', on);
  if (on) {               // the place menu opens under the place name (on narrow screens, across the width)
    renderRecent();
    const b = $('placeBtn').getBoundingClientRect(), r = $('hdrrow').getBoundingClientRect(), sb = $('searchbar');
    sb.style.top = Math.round(r.bottom - $('hdr').getBoundingClientRect().top + 4) + 'px';
    sb.style.left = Math.round(Math.max(10, Math.min(b.left, innerWidth - sb.offsetWidth - 10))) + 'px';
  }
  if (on && focus) { $('hdr').classList.remove('away'); $('q').focus(); }
  setHH();
}
$('placeBtn').onclick = $('searchIc').onclick = (e) => { e.stopPropagation(); openSearch($('searchbar').hidden); };
document.addEventListener('click', (e) => { if (!$('searchbar').hidden && S.loc && !e.target.closest('#searchbar')) openSearch(false, false); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('searchbar').hidden && S.loc) { openSearch(false, false); $('placeBtn').focus(); } });
// settings: units and theme for the page, and the radar map's options; kept in this browser
$('setBtn').onclick = (e) => { e.stopPropagation(); const o = $('settings').hidden; $('settings').hidden = !o; $('setBtn').setAttribute('aria-expanded', o); };
const closeSettings = () => { $('settings').hidden = true; $('setBtn').setAttribute('aria-expanded', false); };
document.addEventListener('click', (e) => { if (!$('settings').hidden && !e.target.closest('#settings')) closeSettings(); });
$('settings').onclick = (e) => {
  const b = e.target.closest('.seg button'); if (!b) return;
  const k = b.closest('.seg').dataset.set, v = b.dataset.v;
  if (k === 'units' && v !== S.units) { S.units = v; store.set('ww.units', v); renderAll(); snowUI(); skiSet(); }
  if (k === 'theme' && v !== S.themePref) { S.themePref = v; store.set('ww.theme', v); applyTheme(); restyle(); }
  syncSettings();
};
$('setSat').onchange = (e) => { S.sat = e.target.checked; store.set('ww.sat', S.sat ? '1' : '0'); setSatellite(); };
$('setArrows').onchange = (e) => { S.arrows = e.target.checked; store.set('ww.arrows', S.arrows ? '1' : '0'); setMotion(); arrowsVis(); };
$('setPalette').onchange = (e) => { S.palette = e.target.checked ? 'safe' : 'standard'; store.set('ww.palette', S.palette); drawScale(); showFrame(); if (F.data) renderAhead(); };
syncSettings();
$('hAlert').onclick = () => { setView('today'); const el = document.querySelector(`#alerts details[data-id="${CSS.escape($('hAlert').dataset.alert || '')}"]`);
  if (el) { el.open = true; el.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' }); } };
$('secnav').onclick = (e) => { const a = e.target.closest('a[data-view]'); if (!a) return; e.preventDefault(); setView(a.dataset.view); };
let lastY = scrollY;
function setHH() { document.documentElement.style.setProperty('--hh', $('hdr').offsetHeight + 'px'); }
function onPageScroll() {
  const y = scrollY, hdr = $('hdr');
  hdr.classList.toggle('scrolled', y > 4);
  if (!wide() && $('searchbar').hidden && S.view !== 'radar') { if (y > lastY + 6 && y > 120) hdr.classList.add('away'); else if (y < lastY - 6 || y < 120) hdr.classList.remove('away'); }
  else hdr.classList.remove('away');
  lastY = y;
}
addEventListener('scroll', onPageScroll, { passive: true });
// full screen: the browser's own where it is offered for an element; otherwise the map covers the window
const fsEl = () => document.fullscreenElement || document.webkitFullscreenElement;
function fullState(on) {
  document.body.classList.toggle('mapfull', on && !fsEl()); $('fullBtn').setAttribute('aria-pressed', on);
  $('fullBtn').setAttribute('aria-label', on ? 'Exit full screen' : 'Full screen'); $('fullBtn').title = on ? 'Exit full screen' : 'Full screen';
  $('fullPath').setAttribute('d', on ? 'M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5' : 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5');
  setTimeout(() => map && map.resize(), 50);
}
$('fullBtn').onclick = () => {
  const mv = $('mapview'), on = $('fullBtn').getAttribute('aria-pressed') === 'true';
  if (on) { if (fsEl()) (document.exitFullscreen || document.webkitExitFullscreen).call(document); else fullState(false); return; }
  const req = mv.requestFullscreen || mv.webkitRequestFullscreen;
  if (req) Promise.resolve(req.call(mv)).catch(() => fullState(true)); else fullState(true);
};
for (const ev of ['fullscreenchange', 'webkitfullscreenchange']) document.addEventListener(ev, () => fullState(!!fsEl()));
$('zin').onclick = () => map && map.zoomIn(); $('zout').onclick = () => map && map.zoomOut();
$('dayHz').onclick = (e) => { const b = e.target.closest('button[data-alert]'); if (!b) return; setView('today'); const el = document.querySelector(`#alerts details[data-id="${CSS.escape(b.dataset.alert)}"]`);
  if (el) { el.open = true; el.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' }); } };
$('moreBtn').onclick = $('moreBtn2').onclick = () => { S.more = !S.more; store.set('ww.more', S.more ? '1' : '0'); if (F.data) { renderStrip(F.data); renderNext(F.data); } };
function closePops() { for (const b of document.querySelectorAll('.infob[data-pop]')) { const p = $(b.dataset.pop); if (p) p.hidden = true; b.setAttribute('aria-expanded', false); } }
document.addEventListener('click', (e) => {
  const b = e.target.closest('.infob[data-pop]');
  if (b) { const p = $(b.dataset.pop), o = p.hidden; closePops(); p.hidden = !o; b.setAttribute('aria-expanded', o); return; }
  if (!e.target.closest('.pop')) closePops();
});
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closePops(); closeSettings(); if (document.body.classList.contains('mapfull')) fullState(false); } });
$('tabbar').onclick = (e) => { const b = e.target.closest('button[data-view]'); if (b) setView(b.dataset.view); };
// one button: out to the national view, and back to the place
const ICON_US = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M3.5 12h17M12 3.5c2.6 2.6 3.6 5.5 3.6 8.5s-1 5.9-3.6 8.5c-2.6-2.6-3.6-5.5-3.6-8.5s1-5.9 3.6-8.5z" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>';
const ICON_PIN = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-6.5-6.2-6.5-11a6.5 6.5 0 0 1 13 0c0 4.8-6.5 11-6.5 11z" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="12" cy="10" r="2.4" fill="currentColor"/></svg>';
const homeBack = () => !!(map && S.loc && map.getZoom() < 5);
function homeState() {
  const back = homeBack(), b = $('home'), lab = back ? `Back to ${S.loc.name || 'your place'}` : 'National view';
  if (b.dataset.mode === String(back)) return;
  b.dataset.mode = back; b.innerHTML = back ? ICON_PIN : ICON_US; b.title = lab; b.setAttribute('aria-label', lab);
}
$('home').onclick = () => { if (!map) return;
  if (homeBack()) map.flyTo({ center: [S.loc.lon, S.loc.lat], zoom: 7.5 }); else map.flyTo({ center: US_VIEW.center, zoom: US_VIEW.zoom }); };
$('play').onclick = () => setPlaying(!S.playing);
$('speed').onclick = () => setSpeed(SPEEDS[(SPEEDS.indexOf(S.speed) + 1) % SPEEDS.length]); setSpeed(S.speed);
const nowT = () => (S.layer === 'clouds' && SAT.frames.length ? SAT.nowT : 0);
$('toNow').onclick = () => { setPlaying(false); S.T = nowT(); showFrame(); };
document.querySelectorAll('#layers button').forEach((b) => { b.onclick = () => setLayer(b.dataset.layer); });
$('slider').oninput = (e) => { setPlaying(false); S.T = posT(+e.target.value); showFrame(); };
document.addEventListener('keydown', (e) => { if (e.target.tagName === 'INPUT' || !S.mapReady || S.view !== 'radar') return; if (e.key === ' ') { e.preventDefault(); setPlaying(!S.playing); } });
function drawScale() {          // the legend: rain from 10 to 55 dBZ and snow from 0 to 45, under the words light, moderate and heavy
  const L = VID ? VID.pal() : { rain: PALETTES[S.palette], snow: PALETTES.snow };
  const bar = (p) => p.slice(0, 10).map((c) => `<i style="background:${c}"></i>`).join('');
  $('rscale').innerHTML = bar(L.rain); $('sscale').innerHTML = bar(L.snow === PALETTES.snow ? ['#dbe8f9', '#c6dbf6', ...L.snow] : [L.snow[0], L.snow[0], ...L.snow]);
  $('iscale').innerHTML = bar(PALETTES.ice); $('hscale').innerHTML = `<i style="background:${PALETTES.hail[7]}"></i>`;
}
drawScale();
dragScroll($('hours')); railDrag();
let rsz; addEventListener('resize', () => { clearTimeout(rsz); rsz = setTimeout(() => { setHH(); if (F.data) { drawWeekChart(F.data); renderRail(); onStripScroll(); renderNext(F.data); } if (map) map.resize(); }, 150); });
// Refresh while the page is shown: radar every 2 minutes, alerts every 2, the forecast every 15 and whenever the manifest names a newer part
// (a new radar run every few minutes). Phones stop timers
// in pages that are not shown, so a page that comes back (another tab, the phone unlocked, the network back) refreshes whatever is older than
// 2 minutes at once. A new version of the site is loaded when the page comes back after an hour or more, or after 10 minutes without use.
const MIN = 60e3, R = { soon: 0, hidden: 0, used: Date.now(), verAt: Date.now(), newVer: false };
function refreshDue(back) {
  if (document.hidden) return;
  const now = Date.now(), age = (t) => now - (t || 0);
  if (R.newVer && (back || age(R.used) > 10 * MIN)) { location.reload(); return; }
  if (mapLoading && back) radarCycle(false);
  if (S.loc) {
    // also when the manifest the page shows names other versions of the forecast's parts than the forecast was read at
    if (age(F.fetchedAt) >= 15 * MIN || (back && age(F.fetchedAt) >= 2 * MIN) || (age(F.fetchedAt) >= MIN && partsMoved())) loadForecast();
    else if (age(P.alertsAt) >= 2 * MIN) refreshAlerts();
    // the radar part is in the timeline: a new radar run (or any part) named in the manifest reloads it (partsMoved)
    if (age(R.soon) >= 2 * MIN || back) { R.soon = now; getMeta().then(() => { if (age(F.fetchedAt) >= MIN && partsMoved()) loadForecast(); }).catch(() => {}); }
  }
  if (map && AL.on && age(AL.at) >= 2 * MIN) alLoad();
  if (age(R.verAt) >= 60 * MIN) checkVersion();
}
function partsMoved() {
  const a = S.meta && S.meta.manifest && S.meta.manifest.issues, b = P.tl && P.tl.versions && P.tl.versions.issues;
  return !!a && ['corr', 'days', 'type', 'pop', 'radar', 'store'].some((k) => (a[k] || null) !== ((b && b[k]) || null));
}
// the script address in the page carries a hash of the script (?v=...); a different hash in the page as served now is a new version
async function checkVersion() {
  R.verAt = Date.now();
  const mine = (document.querySelector('script[src*="app.js"]') || {}).src || '', v = (u) => (u.match(/app\.js\?v=([\w-]+)/) || [])[1];
  if (!v(mine) || v(mine) === 'dev') return;
  try { const html = await (await fetch(location.pathname, { cache: 'no-cache' })).text(); const now = v(html); if (now && now !== v(mine)) R.newVer = true; } catch (e) {}
}
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { setPlaying(false); R.hidden = Date.now(); return; }
  if (R.hidden && Date.now() - R.hidden >= 60 * MIN) checkVersion().then(() => refreshDue(true)); else refreshDue(true);
});
addEventListener('pageshow', (e) => { if (e.persisted) refreshDue(true); });
addEventListener('online', () => refreshDue(true));
for (const ev of ['pointerdown', 'keydown', 'wheel']) addEventListener(ev, () => { R.used = Date.now(); }, { passive: true, capture: true });
setInterval(() => refreshDue(false), 30e3);
setInterval(() => { if (!document.hidden && mapLoading) radarCycle(false); }, 2 * MIN);

// start: the forecast first; the map after it, and only where it is shown
setView(viewFromHash(), false);
loadForecast();
