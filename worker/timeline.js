// The timeline of one place (docs/SYSTEM.md, Part 10): one value per quantity per hour from the past hour to day 7, the day and night
// values defined once (10.3), and the checks every build runs before it is published (10.4). Every number, word and icon the page shows is
// meant to come from here; no display reads a source directly (10.1).
//
// build(src, now) takes the parts the Worker already gathers for /v1/forecast:
//   src.fc    the NWS forecast part (grid, hourly text, periods, tz)       src.ours  our next 12 hours [{t, temp, dpt, wind}]
//   src.days  our days 1 to 3 {h: [{t, th, dh, wind}], hl: [{kind, s, e, v}]}   src.obs  {obs: {...}} the representative station report
//   src.type  our precipitation type for the next hours (pipeline/ptype.py) [{t, snow, ice}]: at each valid time, the probabilities of snow
//             and of freezing rain or ice pellets, each moved so that the model's decision threshold is at 0.5
// and returns {v, built, tz, versions, hours, days, nights, checks}. It is a pure function (no fetches), so the same inputs give the same
// timeline, and it is tested on recorded inputs (worker/timeline.test.mjs).
//
// Stopgaps, until the sources behind them are replaced (each is named where it is used):
//   - the chance of precipitation is the NBM's (RESEARCH 25) only inside the NBM CONUS grid; in Alaska, Hawaii and Puerto Rico it is still
//     the NWS grid's 3- to 12-hour blocks, each hour carrying its block and the day the highest block chance;
//   - the amounts are the NWS 6-hour amounts spread evenly over their hours;
//   - the precipitation type is ours for the hours src.type covers (about 8 to 10 hours, RESEARCH.md section 23), the NWS grid's weather
//     after that; the radar part (5-minute steps) is not yet in the timeline;
//   - the gust is the NWS grid's, moved by our change to the wind speed where ours replaces it (gust over wind kept as in the NWS grid),
//     and the direction is the NWS grid's (docs/AUDIT2.md A1);
//   - the chance of thunder is the NWS grid's, capped at the hour's chance of precipitation (the NBM's), so it is never the higher of the two
//     (docs/AUDIT2.md A2; the NBM's own thunder replaces it after T8).

import { wetness } from './hawaii-wet.js';
export const H1 = 3600e3;
const KMH_MPH = 1 / 1.609344, C2F = (c) => c == null ? null : c * 1.8 + 32;
const DUR = /P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?/;

export function intervals(field) {        // [{a, b, v}] in ms
  if (!field || !field.values) return [];
  return field.values.map(({ validTime, value }) => {
    const [s, d] = validTime.split('/'), m = d.match(DUR), a = Date.parse(s);
    return { a, b: a + ((+(m[1] || 0)) * 24 + (+(m[2] || 0))) * H1 + (+(m[3] || 0)) * 60e3, v: value };
  });
}
const blockAt = (iv, t) => iv.find((x) => x.a <= t && t < x.b) || null;

// local calendar: day key and hour of day. Formatting a date in a time zone is the slow part of a build, so the zone's offset from UTC
// is looked up once per day (and hour by hour only on a day where it changes) and the rest is arithmetic.
const CLOCKS = new Map();
export function clock(tz) {
  if (CLOCKS.has(tz)) return CLOCKS.get(tz);
  const f = new Intl.DateTimeFormat('en-US', { timeZone: tz, year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', hourCycle: 'h23' });
  const look = (t) => { const p = {}; for (const x of f.formatToParts(new Date(t))) p[x.type] = +x.value;
    return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) - Math.floor(t / 60e3) * 60e3; };
  const days = new Map(), hrs = new Map();
  const offset = (t) => {
    const d = Math.floor(t / 864e5); let o = days.get(d);
    if (o === undefined) { if (days.size > 400) { days.clear(); hrs.clear(); } const a = look(d * 864e5), b = look(d * 864e5 + 864e5 - 1); o = a === b ? a : null; days.set(d, o); }
    if (o !== null) return o;
    const h = Math.floor(t / H1); let x = hrs.get(h); if (x === undefined) { x = look(h * H1); hrs.set(h, x); } return x;
  };
  const pad = (n) => String(n).padStart(2, '0');
  const c = {
    day: (t) => { const d = new Date(t + offset(t)); return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`; },
    hour: (t) => new Date(t + offset(t)).getUTCHours(),
  };
  CLOCKS.set(tz, c); return c;
}

// ---- words from numbers (10.3): one vocabulary, used for hours, days and nights ------------------------------------------------------
// chance words follow the NWS terms on the chance rounded to tens: 20 slight chance, 30 to 50 chance, 60 to 70 likely, 80 and more plain
export function chanceWord(p) {
  const r = Math.round((p || 0) / 10) * 10;
  return r < 20 ? null : r === 20 ? 'slight' : r <= 50 ? 'chance' : r <= 70 ? 'likely' : 'definite';
}
// the type from the shares of rain, snow and ice (freezing rain, freezing drizzle or sleet) among the precipitation expected
export function typeWord(ty, thunder) {
  if (thunder) return 'Showers and Thunderstorms';
  const { rain = 0, snow = 0, ice = 0 } = ty || {}, s = rain + snow + ice;
  if (!s) return 'Precipitation';
  const r = rain / s, n = snow / s, i = ice / s;
  if (i >= 0.2) return n >= 0.2 ? 'Wintry Mix' : 'Freezing Rain or Sleet';
  if (r >= 0.2 && n >= 0.2) return 'Rain and Snow';
  return n > r ? 'Snow' : 'Rain';
}
// How hard, and thunder as an addition (approved by the owner 2026-12-26): light, heavy, or neither for moderate, by the page's own cutoffs: rain in an hour under 0.10 in and over 0.30, in a day or night under 0.10 and over 0.50; snow in an hour under
// 0.5 in and over 1, in a day under 1 and over 4. An hour with a wet radar step takes its strongest step instead (it is a state, and "now" reads the same step). Mixes and ice carry none. Thunder is added to snow and ice, never put in their place
export function level(x, span) {
  const w = typeWord(x.types, false), k = w === 'Snow' ? 'snow' : 'rain', c = { hour: { rain: [0.1, 0.3], snow: [0.5, 1] }, day: { rain: [0.1, 0.5], snow: [1, 4] } }[span][k];
  if (span === 'hour' && x.wet && x.wetDbz != null) return x.wetDbz >= LEVEL_DBZ[k][1] ? 3 : x.wetDbz >= LEVEL_DBZ[k][0] ? 2 : 1;
  const a = (k === 'snow' ? x.snow : x.qpf) || 0; return a < c[0] ? 1 : a <= c[1] ? 2 : 3;
}
export function nameOf(x) {
  const t = x.thunder >= 30; if (x.lv == null) return typeWord(x.types, t);
  const w = typeWord(x.types, false), s = (w === 'Rain' || w === 'Snow' ? ['', 'Light ', '', 'Heavy '][x.lv] : '') + w;
  return !t ? s : w === 'Rain' || w === 'Precipitation' ? 'Showers and Thunderstorms' : w === 'Rain and Snow' ? 'Rain, Snow and Thunderstorms' : `${s} and Thunderstorms`;
}
// sky words on the NWS cover classes (0 to 12, 13 to 37, 38 to 62, 63 to 87, 88 to 100 percent)
export function skyWord(cover, day) {
  const c = cover ?? 0, k = c <= 12 ? 0 : c <= 37 ? 1 : c <= 62 ? 2 : c <= 87 ? 3 : 4;
  return (day ? ['Sunny', 'Mostly Sunny', 'Partly Sunny', 'Mostly Cloudy', 'Cloudy'] : ['Clear', 'Mostly Clear', 'Partly Cloudy', 'Mostly Cloudy', 'Cloudy'])[k];
}
export function headline(x, day) {
  const w = chanceWord(x.pop);
  if (!w) return x.fog ? x.fog : skyWord(x.sky, day);
  const t = nameOf(x);
  return w === 'slight' ? `Small Chance of ${t}` : w === 'chance' ? `Chance of ${t}` : w === 'likely' ? `${t} Likely` : t;
}

// the icon for the same numbers as the words (the page draws it from its icon set)
export function iconOf(x, day) {
  if (chanceWord(x.pop)) {
    const t = typeWord(x.types, x.thunder >= 30);
    return t === 'Showers and Thunderstorms' ? 'thunder' : t === 'Snow' ? 'snow' : t === 'Rain' || t === 'Precipitation' ? 'rain' : 'mix';
  }
  if (x.fog) return 'fog';
  const c = x.sky ?? 0;
  return c <= 12 ? (day ? 'sun' : 'moon') : c <= 62 ? (day ? 'pday' : 'pnight') : c <= 87 ? (day ? 'mday' : 'mnight') : 'cloud';
}
// sunrise and sunset (NOAA's simplified equations, as before on the page)
export function sunTimes(ms, lat, lon) {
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

// the NWS grid weather of one hour as shares of rain, snow and ice (each entry counts once; thunderstorms count as rain)
const KIND = { rain: 'rain', rain_showers: 'rain', drizzle: 'rain', thunderstorms: 'rain', snow: 'snow', snow_showers: 'snow', blowing_snow: null,
  freezing_rain: 'ice', freezing_drizzle: 'ice', sleet: 'ice', ice_pellets: 'ice', hail: 'rain' };
function fogOf(wx) {
  const f = (wx || []).find((w) => w && w.weather === 'fog'); if (!f) return null;
  return /areas|widespread|definite|likely/.test(f.coverage || '') ? 'Fog' : 'Patchy Fog';
}
// the store's type (step 4c): the shares of snow and ice, rain the rest; none where the store has no type
function sharesOf(s, i) {
  if (s == null || i == null) return null;
  return { rain: Math.max(0, 1 - s - i), snow: s, ice: i };
}
function typesOf(wx) {
  const o = { rain: 0, snow: 0, ice: 0 }; let n = 0;
  for (const w of wx || []) { const k = w && KIND[w.weather]; if (k) { o[k]++; n++; } }
  if (n) for (const k in o) o[k] /= n;
  return n ? o : null;
}

// feels-like (NWS definitions) and relative humidity, as on the page
export function feelsLike(t, rh, w) {
  if (t <= 50 && w > 3) return 35.74 + 0.6215 * t - 35.75 * Math.pow(w, 0.16) + 0.4275 * t * Math.pow(w, 0.16);
  if (t >= 80 && rh != null) { const R = rh; return -42.379 + 2.04901523 * t + 10.14333127 * R - 0.22475541 * t * R - 0.00683783 * t * t - 0.05481717 * R * R + 0.00122874 * t * t * R + 0.00085282 * t * R * R - 0.00000199 * t * t * R * R; }
  return t;
}
export function rhFrom(t, td) { const c = (f) => (f - 32) / 1.8, es = (x) => Math.exp(17.625 * x / (243.04 + x)); return Math.max(1, Math.min(100, 100 * es(c(td)) / es(c(t)))); }

// a 3-hourly series at hour t, linear between the steps around it; null outside it
function at3(dd, t, k) {
  if (!dd || !dd.length || t < dd[0].t || t > dd[dd.length - 1].t) return null;
  const b = dd.findIndex((x) => x.t >= t), B = dd[b], A = dd[Math.max(0, b - 1)];
  if (B.t === t) return B[k];
  if (A[k] == null || B[k] == null) return null;
  return A[k] + (B[k] - A[k]) * (t - A.t) / (B.t - A.t);
}

// ---- the hours ----------------------------------------------------------------------------------------------------------------------
// Seams are blended (10.7): where a source ends, its difference from the next source at its last hour fades out over the following hours
// instead of the value jumping.
const FADE_OURS = 3, FADE_DAYS = 6, FADE_OBS = 3;
export const OBS_MAX = 90 * 60e3;
function fadeAfter(hours, iLast, key, delta, n) {
  for (let k = 1; k <= n && iLast + k < hours.length; k++) { const h = hours[iLast + k]; if (h[key] != null) h[key] += delta * (1 - k / (n + 1)); }
}
function fadeBefore(hours, iFirst, key, delta, n) {
  for (let k = 1; k <= n && iFirst - k >= 0; k++) { const h = hours[iFirst - k]; if (h[key] != null) h[key] += delta * (1 - k / (n + 1)); }
}

function hoursFrom(src, now) {
  const G = src.fc.grid, f = {};
  for (const k of ['temperature', 'dewpoint', 'skyCover', 'windDirection', 'windSpeed', 'windGust', 'probabilityOfPrecipitation', 'probabilityOfThunder', 'weather',
    'quantitativePrecipitation', 'snowfallAmount']) f[k] = intervals(G[k]);
  const T = f.temperature; if (!T.length) return [];
  const start = Math.floor(now / H1) * H1 - H1, end = T[T.length - 1].b, out = [];
  for (let t = Math.max(start, T[0].a); t < end; t += H1) {
    const v = (k) => { const b = blockAt(f[k], t); return b ? b.v : null; };
    const pb = blockAt(f.probabilityOfPrecipitation, t), qb = blockAt(f.quantitativePrecipitation, t), sb = blockAt(f.snowfallAmount, t);
    const per = (b) => b && b.v ? b.v / 25.4 * H1 / (b.b - b.a) : 0;          // stopgap: the block amount spread evenly over its hours
    out.push({ t, temp: C2F(v('temperature')), dpt: C2F(v('dewpoint')), sky: v('skyCover'), wdir: v('windDirection'),
      wind: v('windSpeed') == null ? null : v('windSpeed') * KMH_MPH, gust: v('windGust') == null ? null : v('windGust') * KMH_MPH,
      pop: pb ? pb.v || 0 : 0, popBlock: pb ? [pb.a, pb.b] : null, thunder: v('probabilityOfThunder') || 0, types: typesOf(v('weather')), fog: fogOf(v('weather')),
      qpf: per(qb), snow: per(sb), src: 'nws' });
  }
  const w0 = out.map((h) => h.wind);       // the NWS grid's wind speed, before ours replaces it
  // days 1 to 3: half the official value plus ours (temperature, dew point), our wind; the difference fades out after the last step
  const dd = src.days && (Array.isArray(src.days) ? src.days : src.days.h);
  if (dd && dd.length) {
    let last = -1, dT = 0, dD = 0;
    out.forEach((h, i) => {
      const th = at3(dd, h.t, 'th'), dh = at3(dd, h.t, 'dh'), w = at3(dd, h.t, 'wind');
      if (th == null || h.temp == null) return;
      const nt = h.temp / 2 + th, nd = dh != null && h.dpt != null ? h.dpt / 2 + dh : h.dpt;
      dT = nt - h.temp; dD = nd - h.dpt; h.temp = nt; h.dpt = nd; if (w != null) h.wind = w; h.src = 'days'; last = i;
    });
    if (last >= 0) { fadeAfter(out, last, 'temp', dT, FADE_DAYS); fadeAfter(out, last, 'dpt', dD, FADE_DAYS); }
  }
  // our next 12 hours replace temperature, dew point and wind; the difference fades out after the last hour
  if (src.ours && src.ours.length) {
    const by = new Map(src.ours.map((x) => [x.t, x])); let first = -1, last = -1, dT = 0, dD = 0, dT0 = 0, dD0 = 0;
    out.forEach((h, i) => {
      const x = by.get(h.t); if (!x || x.temp == null || h.temp == null) return;
      dT = x.temp - h.temp; dD = x.dpt != null && h.dpt != null ? x.dpt - h.dpt : 0;
      if (first < 0) { first = i; dT0 = dT; dD0 = dD; }
      h.temp = x.temp; if (x.dpt != null) h.dpt = x.dpt; if (x.wind != null) h.wind = x.wind; h.src = 'ours'; last = i;
    });
    if (last >= 0) { fadeAfter(out, last, 'temp', dT, FADE_OURS); fadeAfter(out, last, 'dpt', dD, FADE_OURS); }
    // the hours before our first one (the current hour, while the next issue is not out) lean toward it
    if (first > 0) { fadeBefore(out, first, 'temp', dT0, 1); fadeBefore(out, first, 'dpt', dD0, 1); }
  }
  // where our wind replaced the NWS grid's, the NWS gust moves with it by the same amount, so the gust stays as far above the wind as the NWS
  // grid has it (docs/AUDIT2.md A1; a factor of the two winds gave 346 mph where the grid's wind was near 0); a gust not above the wind is no gust
  out.forEach((h, i) => {
    if (h.gust != null && h.wind != null && w0[i] != null && h.wind !== w0[i]) h.gust += h.wind - w0[i];
    if (h.gust != null && h.wind != null && h.gust <= h.wind) h.gust = null;
  });
  return withObs(out, src, now);
}

// now: the temperature, dew point and wind estimated at the place (src.est, nowPart in index.js; RESEARCH 52), or, without it, those of a station report less
// than 90 minutes old (the Worker chooses the station: near, at a similar elevation). The current hour takes them, and the difference from our
// forecast fades out over the next hours (10.7): with the estimate, its difference from the next hour's forecast moved back to now by the
// model's own change, so a warming morning is not carried on as an error. Gusts and wind direction are the report's.
function withObs(out, src, now) {
  const r = src.obs && src.obs.obs, o = r && now - r.t <= OBS_MAX && r.temp != null ? r : null, e = src.est || null;
  const i = out.findIndex((h) => h.t <= now && now < h.t + H1);
  if ((!o && !e) || i < 0 || out[i].temp == null) return out;
  if (e && e.err) {             // an area corrected by its own stations (areaNow): the model's error there on now and, by the share of it that is left, on the hours after (to day 3); then it fades out over 6 more; the gust moves with the wind, and now is the report's, as elsewhere
    const x = (now - out[i].t) / H1, nx = out[i + 1], last = e.at.length - 1, share = (k, L) => { if (L >= e.at[last]) return e.share[k][last] * Math.max(0, 1 - (L - e.at[last]) / 6); let j = 0; while (e.at[j + 1] < L) j++; const f = Math.max(0, L - e.at[j]) / (e.at[j + 1] - e.at[j]); return e.share[k][j] * (1 - f) + e.share[k][j + 1] * f; };
    for (let j = i; j < out.length && (out[j].t - now) / H1 < e.at[last] + 6; j++) {
      const q = out[j], L = Math.max(0, (q.t - now) / H1); for (const k of ['temp', 'dpt', 'wind']) { if (q[k] == null) continue; const m = j === i && nx && nx[k] != null ? q[k] * (1 - x) + nx[k] * x : q[k], v = m + e.err[k] * share(k, L); if (k === 'temp') q.adj = v - q[k]; if (k === 'wind') { const w = Math.max(0, v); if (q.gust != null) q.gust += w - q.wind; q.wind = w; } else q[k] = v; }
      if (q.dpt != null && q.dpt > q.temp) q.dpt = q.temp; if (q.gust != null && q.wind != null && q.gust <= q.wind) q.gust = null;
    }
    out[i].obs = o ? o.t : e.t; if (o) { out[i].gust = o.gust != null && o.gust > out[i].wind ? o.gust : null; if (o.wdir != null) out[i].wdir = o.wdir; } return out;
  }
  const h = out[i], n = out[i + 1];
  const diff = (k) => {
    if (!e) return o[k] != null && h[k] != null ? o[k] - h[k] : 0;
    return n && n[k] != null && e.next[k] != null ? e[k] - (n[k] + e.model[k] - e.next[k]) : h[k] != null ? e[k] - h[k] : 0;
  };
  const dT = diff('temp'), dD = diff('dpt'), wind = e ? e.wind : o.wind;
  h.temp = e ? e.temp : o.temp; if (e || o.dpt != null) h.dpt = e ? e.dpt : o.dpt; h.obs = o ? o.t : e.t;
  if (wind != null) { h.wind = wind; h.gust = o && o.gust != null && o.gust > wind ? o.gust : null; if (o && o.wdir != null) h.wdir = o.wdir; }
  fadeAfter(out, i, 'temp', dT, FADE_OBS); fadeAfter(out, i, 'dpt', dD, FADE_OBS);
  if (e) for (let k = 1; k <= FADE_OBS && i + k < out.length; k++) { const x = out[i + k]; if (x.dpt != null && x.temp != null && x.dpt > x.temp) x.dpt = x.temp; }
  return out;
}

// The hours from the store (pipeline/store.py; docs/REDESIGN.md step 3): the sources are already blended there, by the rules of hoursFrom,
// ourType, ourPop and the thunder cap above, once per version for every cell of the NBM grid; here the hours from the current hour's one
// before, then the station report.
const TCODE = [null, { rain: 1, snow: 0, ice: 0 }, { rain: 0, snow: 1, ice: 0 }, { rain: 0, snow: 0, ice: 1 }];
const PSRC = [null, 'nbm-1h', 'nbm-6h'], VSRC = ['nws', 'days', 'ours'];
function hoursFromStore(src, now) {
  const st = src.store, start = Math.max(Math.floor(now / H1) * H1 - H1, st.first), out = [];
  for (const x of st.hours) {
    if (x.t < start || x.t >= st.end) continue;
    const h = { t: x.t, temp: x.temp, dpt: x.dpt, sky: x.sky, wdir: x.wdir, wind: x.wind, gust: x.gust, pop: x.pop ?? 0,
      popBlock: x.psrc === 1 ? null : x.psrc === 2 ? [Math.floor(x.t / (6 * H1)) * 6 * H1, Math.floor(x.t / (6 * H1)) * 6 * H1 + 6 * H1] : x.popBlock,
      thunder: x.thunder ?? 0, types: 'tsnow' in x ? sharesOf(x.tsnow, x.tice) : x.tcode ? { ...TCODE[x.tcode] } : typesOf(x.wx),
      fog: 'fog' in x ? (x.fog ? 'Fog' : null) : fogOf(x.wx), ...('fogp' in x ? { fogChance: x.fogp } : {}), qpf: x.qpf ?? 0, snow: x.snow ?? 0,
      src: x.src === 0 && st.base ? st.base : VSRC[x.src] };
    if (x.psrc) h.popSrc = PSRC[x.psrc];
    if (x.tcode) h.typeSrc = 'ours';
    out.push(h);
  }
  return withOuter(withObs(out, src, now), src.outer, now);
}
// days 1 to 3 in Alaska and Hawaii: what MOS adds to the NBM there (src.outer, outerPart in index.js; RESEARCH 69), in full from 12 hours on, eased in from 9 and out over 6 after its last hour
function withOuter(out, m, now) {
  if (!m) return out; const n = m.temp.length - 1;
  for (const q of out) {
    const L = (q.t - now) / H1, x = (q.t - m.t0) / m.step, u = Math.min(1, Math.max(0, (L - 9) / 3)) * Math.max(0, 1 - Math.max(0, x - n) * m.step / (6 * H1)); if (!u) continue;
    const y = Math.min(n, Math.max(0, x)), i = Math.min(n - 1, Math.floor(y)), at = (k) => u * (m[k][i] * (1 - y + i) + m[k][i + 1] * (y - i));
    if (q.temp != null) { q.adj = (q.adj || 0) + at('temp'); q.temp += at('temp'); } if (q.dpt != null) q.dpt += at('dpt'); if (q.dpt != null && q.temp != null && q.dpt > q.temp) q.dpt = q.temp;
    if (q.wind != null) { const w = Math.max(0, q.wind + at('wind')); if (q.gust != null) q.gust += w - q.wind; q.wind = w; if (q.gust != null && q.gust <= w) q.gust = null; }
  }
  return out;
}
// the stated highs and lows from the store: each the NWS period's value, or ours (half the NWS value plus the correction) where our period
// holds its middle, as stated() does
function statedFromStore(src, C) {
  const mid = (iv) => iv.a + (iv.b - iv.a) / 2;
  const pick = (kind, night) => src.store.hilo.filter((x) => x.kind === kind && x.v != null && x.b - x.a >= 6 * H1)
    .map((x) => ({ a: x.a, b: x.b, v: x.v, src: 'store', k: C.day(night ? mid(x) - 12 * H1 : mid(x)) }));
  return { hi: pick('max', false), lo: pick('min', true) };
}

// ---- days and nights (10.3) ---------------------------------------------------------------------------------------------------------
// A day is 6 AM to 6 AM local time, as the Weather Service's day and night together and as the page's tabs show it, and a night 6 PM to 6 AM (settled by the owner; confirmed 2026-12-29: not to be reopened). Its name is the date it starts on. Today is from the current hour to the next day's 6 AM, and before 6 AM
// too, by its calendar date; tonight is what is left of the night.
// The stated high (low) comes from our day 1 to 3 forecast where it has one, else from the NWS grid. The hourly curve is moved toward it
// with a weight that is 1 at the warmest (coldest) hour and falls to 0 at the edges of the stated period, so that it reaches the stated
// value (reach). A period that includes our next 12 hours is not moved: there the hours are the better forecast. Afterwards the high and low are read off the curve, so no hour is ever above the high or below the low and the curve touches both.
function stated(src, C) {
  const G = src.fc.grid, hl = (src.days && src.days.hl) || [], mid = (iv) => iv.a + (iv.b - iv.a) / 2;
  const ours = (iv, kind) => { const p = hl.find((p) => p.kind === kind && p.v != null && mid(iv) >= p.s && mid(iv) < p.e); return p ? C2F(iv.v) / 2 + p.v : null; };
  const pick = (field, kind, night) => intervals(G[field]).filter((iv) => iv.v != null && iv.b - iv.a >= 6 * H1).map((iv) => {
    const o = ours(iv, kind); return { a: iv.a, b: iv.b, v: o != null ? o : C2F(iv.v), src: o != null ? 'days' : 'nws', k: C.day(night ? mid(iv) - 12 * H1 : mid(iv)) };
  });
  return { hi: pick('maxTemperature', 'max', false), lo: pick('minTemperature', 'min', true) };
}
// All windows are measured on the same unmoved curve and their moves added, so a night's low does not undo the day's high where the
// windows meet; the warmest (coldest) hour of each window is then set to the stated value and the window clamped to it.
function reach(hours, wins, notes) {
  const orig = hours.map((h) => h.temp), add = hours.map(() => 0), pins = [];
  for (const { a, b, v, warm, k: name } of wins) {
    const idx = []; hours.forEach((h, i) => { if (h.t >= a && h.t < b && orig[i] != null && (warm ? inHigh(h) : inLow(h))) idx.push(i); });
    if (idx.length < 2) continue;
    let k = idx[0]; for (const i of idx) if (warm ? orig[i] > orig[k] : orig[i] < orig[k]) k = i;
    if (idx.some((i) => hours[i].src === 'ours' || hours[i].obs != null)) continue;   // our next 12 hours and the report are kept as they are
    const tk = hours[k].t, d = v - orig[k], a0 = a - H1;
    for (const i of idx) { const t = hours[i].t; add[i] += d * Math.max(0, Math.min(1, t <= tk ? (t - a0) / (tk - a0) : (b - t) / (b - tk))); }
    pins.push([k, v, idx, warm]);
    if (Math.abs(d) > 5) notes.push(`${warm ? 'high' : 'low'} ${name} moved ${d.toFixed(1)} F`);
  }
  hours.forEach((h, i) => { if (orig[i] != null) h.temp = orig[i] + add[i]; });
  for (const [, v, idx, warm] of pins) for (const i of idx) hours[i].temp = warm ? Math.min(hours[i].temp, v) : Math.max(hours[i].temp, v);
  for (const [k, v] of pins) hours[k].temp = v;
}

// Alaska, Hawaii and Puerto Rico (the lower 48 has `blocks`, below). Our own first hours, from the radar, are the chance in that very hour, as the map draws it, and stay. Every other hour is raised, all of a day by as much (in odds), eased from one day's middle to the next, until the day's highest hour has the day's chance: a day says 26% and so
// do its likeliest hours. Before, each hour was the chance in that hour alone, 9% at most on such a day, and the day's icon rain over hours of sun. Of 8,485 station days of which about 24% was said, it rained on 24 to 26%; the highest single hour would have said it where it rained on 34 to 41% (RESEARCH 86).
// The Weather Service does the same with the chance of 6 hours. popHour: the chance in the hour itself, for the scoring
const inHour = (h) => h.popSrc === 'nbm-block' ? h.pop : h.popHour ?? h.pop;      // "Coming up" names a start and an end: by the hours as shown where they are blocks, else by the chance in the hour itself
const ours6 = (h) => /^radar/.test(h.popSrc || '');
// The lower 48 after our own first hours (the owner, 2026-12-29: as the Weather Service does it): every hour has the chance of its block of 6 hours, the NBM's own, and the day is the highest of them. No single hour's chance is used: more than 36 hours ahead they contradict their own block (100% in one of 51%).
// Of a block partly past or partly ours, only what is left for its other hours, by their number: the whole block's chance said 49% where it rained on 25% (RESEARCH 87). Alaska, Hawaii and Puerto Rico have their own fits (laterHours, hoursReach)
export function blocks(hours, P, now) {
  if (!P) return; const H6 = 6 * H1, B = new Map(), left = (h) => h.t + H1 > now && !ours6(h);
  for (const h of hours) { const a = Math.floor(h.t / H6) * H6; if (!P[6].has(a)) continue; if (!B.has(a)) B.set(a, { hrs: [], used: 0 }); const b = B.get(a); if (left(h)) b.hrs.push(h); else b.used++; }
  for (const [a, b] of B) { const v = P[6].get(a), p = Math.round(100 * (b.used ? 1 - (1 - v) ** ((6 - b.used) / 6) : v)); for (const h of b.hrs) { h.popNbm ??= h.pop; h.popHour = h.pop; h.pop = p; h.popSrc = 'nbm-block'; h.popBlock = [a, a + H6]; if (h.thunder > h.pop) h.thunder = h.pop; } }
}
// the one rule for which day an hour belongs to
export function dayOf(C, h, now) { const k = C.day(h.t); return h.local >= 6 || (k === C.day(now) && C.hour(now) < 6) ? k : C.day(h.t - 12 * H1); }
export function hoursReach(hours, C, chance, now) {      // chance(k, hrs, day) -> {v: the chance of the day k, or of the night that starts on it, as made for it; aim: what its hours are raised to, 0 not at all}
  const lift = (h) => !ours6(h) && h.pop != null, group = (of) => { const m = new Map(); for (const h of hours) { const k = of(h); if (k == null) continue; if (!m.has(k)) m.set(k, []); m.get(k).push(h); } return [...m].map(([k, all]) => ({ k, all, hrs: all.filter(lift) })).filter((x) => x.hrs.length); };
  const D = group((h) => dayOf(C, h, now)), N = group((h) => h.local >= 18 ? C.day(h.t) : h.local < 6 ? C.day(h.t - 12 * H1) : null), raw = new Map(D.flatMap((d) => d.hrs.map((h) => [h, h.pop]))), cap = new Map(), more = new Map();
  for (const [L, day] of [[D, true], [N, false]]) for (const x of L) { x.s = 0; const c = chance(x.k, x.all, day); x.v = c && c.v; x.aim = c && c.aim; x.mid = x.all[x.all.length - 1].t + H1 - 12 * H1; if (x.v != null) for (const h of x.hrs) cap.set(h, Math.min(cap.get(h) ?? 100, x.v)); }      // no hour over the chance of its own day or its own night
  const at = (t) => { const i = D.findIndex((d) => d.mid >= t); if (i <= 0) return D[i < 0 ? D.length - 1 : 0].s; const a = D[i - 1], b = D[i]; return a.s + (b.s - a.s) * (t - a.mid) / (b.mid - a.mid); };
  const up = (h) => { const r = raw.get(h); return r > 0 ? Math.max(r, Math.min(cap.get(h) ?? 100, 100 * sig(lg(r / 100) + at(h.t + H1 / 2) + (more.get(h) || 0)))) : 0; };
  const step = (x) => { if (!x.aim) return 0; const m = Math.max(...x.hrs.map(up)); return m > 0 && m < x.aim ? lg(x.aim / 100) - lg(m / 100) : 0; };
  for (let n = 0; n < 12; n++) for (const d of D) d.s += Math.min(2, step(d));
  for (let n = 0; n < 3; n++) for (const x of N) { const q = step(x); if (q) for (const h of x.hrs) more.set(h, (more.get(h) || 0) + q); }
  for (const h of raw.keys()) { const v = Math.round(up(h)); if (v > raw.get(h)) { h.popHour = raw.get(h); h.pop = v; } }
}
// the type shares of a period: its hours' shares weighted by their chances of precipitation; null when no hour has both
export function typeShares(hrs) {
  const ty = { rain: 0, snow: 0, ice: 0 }; let wt = 0;
  for (const h of hrs) if (h.types && h.pop) { for (const k in ty) ty[k] += h.types[k] * h.pop; wt += h.pop; }
  if (!wt) return null;
  for (const k in ty) ty[k] /= wt;
  return ty;
}
function summarize(hrs, day, period, words = false) {
  const fut = hrs, mx = (k) => Math.max(0, ...fut.map((h) => h[k] || 0));
  const ty = typeShares(fut), wt = ty ? 1 : 0;
  const lit = fut.filter((h) => !day || (h.local >= 7 && h.local < 19)), sky = lit.length ? lit.reduce((s, h) => s + (h.sky || 0), 0) / lit.length : null;
  let su = 0, sv = 0; for (const h of fut) if (h.wdir != null && h.wind) { su += h.wind * Math.sin(h.wdir * Math.PI / 180); sv += h.wind * Math.cos(h.wdir * Math.PI / 180); }
  const rh = fut.map((h) => h.rh).filter((v) => v != null), fogs = fut.filter((h) => h.fog);
  // the period's own chance where the NBM gives one (popPeriod), never below its highest hour (10.3 B); else the highest hour
  const x = { pop: period ? Math.max(period.v, mx('pop')) : mx('pop'), popSrc: period ? period.src : 'highest-hour', thunder: mx('thunder'), types: wt ? ty : null, sky,
    fog: fogs.length >= 3 ? (fogs.some((h) => h.fog === 'Fog') ? 'Fog' : 'Patchy Fog') : null,
    qpf: fut.reduce((s, h) => s + h.qpf, 0), snow: fut.reduce((s, h) => s + h.snow, 0), wind: mx('wind'), gust: mx('gust'),
    windMin: Math.min(...fut.map((h) => h.wind ?? 0)), wdir: su || sv ? Math.round((Math.atan2(su, sv) * 180 / Math.PI + 360) % 360) : null,
    rh: rh.length ? [Math.min(...rh), Math.max(...rh)] : null };
  if (!(x.gust > x.wind)) x.gust = null;       // the strongest gust of the period, only when it is above the strongest wind
  if (words) x.lv = level(x, 'day');
  x.word = headline(x, day); x.ic = iconOf(x, day);
  return x;
}

export function build(src, now = Date.now()) {
  const tz = src.fc.tz, C = clock(tz);
  const hours = src.store ? hoursFromStore(src, now) : hoursFrom(src, now);
  for (const h of hours) h.local = C.hour(h.t);
  // sunrise and sunset of each local day (at local noon), and whether the middle of each hour is in daylight
  const sunOf = new Map(), lat = src.lat, lon = src.lon;
  for (const h of hours) { const k = C.day(h.t); if (!sunOf.has(k) && h.local === 12) sunOf.set(k, lat == null ? null : sunTimes(h.t, lat, lon)); }
  for (const h of hours) {
    const sn = sunOf.get(C.day(h.t)) || (lat == null ? null : sunTimes(h.t, lat, lon)), m = h.t + H1 / 2;
    h.day = !sn ? h.local >= 6 && h.local < 18 : sn.polar ? sn.polar === 'day' : m > sn.rise && m < sn.set;
  }
  // with the store, our type, the NBM chance and the thunder cap are already in the hours
  const P = nbmWindows(src.store ? src.store.windows : src.pop);
  if (!src.store) {
    ourType(hours, src.type); ourPop(hours, P);
    // the chance of thunder is never above the chance of precipitation (docs/AUDIT2.md A2)
    for (const h of hours) if (h.thunder > h.pop) h.thunder = h.pop;
  }
  const S = src.store ? statedFromStore(src, C) : stated(src, C), notes = [];
  // Alaska and Hawaii: the periods are written as 12 to 00 and 00 to 12 UTC, there 3 AM to 3 PM; what is forecast is the high of 7 AM to 7 PM and the low of 7 PM to 8 AM, there as elsewhere (RESEARCH 69: by the reports 2.70 against 2.83 deg F). A period already under way starts before the hours here
  if (src.store && ['ak', 'hi'].includes(src.store.area)) for (const [L, of, first] of [[S.hi, (h) => inHigh(h) ? C.day(h.t) : null, 7], [S.lo, (h) => lowK(C, h), 19]]) for (const s of L) { const w = hours.filter((h) => of(h) === s.k); if (w.length) { s.a = w[0].local === first ? w[0].t : w[0].t - 12 * H1; s.b = w[w.length - 1].t + H1; } }
  // the inputs of the shared steps below, as they are now (the check of the store compares them: worker/storecheck.mjs)
  if (src.inputs) src.inputs({ hours: hours.map((h) => ({ ...h, types: h.types && { ...h.types } })), P, S });
  const R = radarPart(hours, src.radar, now);
  laterHours(hours, src.store && src.store.area, P);
  // the day's chance is its highest hour, as a high is (the owner, 2026-12-29): the hours come up to it (hoursReach); what each day's was made as is kept for the days that need it below
  const wetHere = src.store && src.store.area === 'hi' ? wetness(src.lat, src.lon) : null, todayK = C.day(now), area = src.store && src.store.area;
  const firstOf = (x, day) => x.k === todayK || (!day && x.k === C.day(now - 12 * H1)), madeOf = (x, day) => { const per = popPeriod(P, x.hrs, day ? Math.round((Date.parse(x.k) - Date.parse(todayK)) / 864e5) : null); return areaPeriod(per, x.hrs, R, area, now, firstOf(x, day), wetHere) || (day && x.k === todayK ? restOfToday(per, x.hrs, R) : per); };
  const made = new Map(), periodOf = (x, day) => { const k = (day ? 'd' : 'n') + x.k; if (!made.has(k)) made.set(k, madeOf(x, day)); return made.get(k); };      // made once, of the hours as they were before they are raised
  // a day or night in which the radar draws precipitation here keeps the chance made for it (RESEARCH 37): such an hour is shown as a state, without a number
  const chanceOf = (x, day) => x.hrs.some((h) => h.wet) ? periodOf(x, day) : null;
  if (!['ak', 'hi', 'pr'].includes(area)) blocks(hours, P, now);
  else hoursReach(hours.filter((h) => h.t + H1 > now), C, (k, hrs, day) => {
    // where some of its hours are our own first ones, the others have it only when they are the likelier ones; else the day's highest hour is ours
    const v = (periodOf({ k, hrs }, day) || {}).v, m = Math.max(0, ...hrs.filter(ours6).map((h) => h.pop || 0)); return v == null ? null : { v, aim: 100 * (1 - (1 - v / 100) / (1 - Math.min(m, 99) / 100)) >= m ? v : 0 };
  }, now);
  // move the curve to the stated highs and lows whose period has not started yet (today's, once under way, is left as forecast)
  const h0 = Math.floor(now / H1) * H1;
  // where an area's stations corrected the hours (withObs), the highs and lows shape the model's own curve and the correction goes on top of it, so it stays as smooth as it was made; a stated value is then the one of its corrected hours
  const fixed = hours.some((h) => h.adj); if (fixed) for (const h of hours) if (h.adj) h.temp -= h.adj;
  reach(hours, [...S.hi.filter((s) => s.a >= h0).map((s) => ({ ...s, warm: true })), ...S.lo.filter((s) => s.a >= h0).map((s) => ({ ...s, warm: false }))], notes);
  if (fixed) {
    for (const h of hours) if (h.adj) h.temp += h.adj;
    for (const [L, up, inW] of [[S.hi, 1, inHigh], [S.lo, -1, inLow]]) for (const s of L) { const w = hours.filter((h) => h.t >= s.a && h.t < s.b && h.temp != null && inW(h)); if (w.some((h) => h.adj)) s.v = up * Math.max(...w.map((h) => up * h.temp)); }
  }
  for (const h of hours) delete h.adj;
  for (const h of hours) {
    if (h.dpt != null && h.temp != null) h.dpt = Math.min(h.dpt, h.temp);
    h.rh = h.temp != null && h.dpt != null ? rhFrom(h.temp, h.dpt) : null;
    h.feels = h.temp == null ? null : feelsLike(h.temp, h.rh, h.wind ?? 0);
    // rounded here, before the days are read off the hours, so a day's values are exactly those of its hours as sent
    for (const k of ['temp', 'dpt', 'rh', 'feels', 'wind', 'gust']) if (h[k] != null) h[k] = Math.round(h[k] * 10) / 10;
    if (h.gust != null && h.wind != null && h.gust <= h.wind) h.gust = null;
    if (h.types) for (const k in h.types) h.types[k] = Math.round(h.types[k] * 100) / 100;
    // an hour with a wet radar step states its precipitation plainly (rule 2); its chance is not a word for it
    if (src.words) h.lv = level(h, 'hour');
    if (h.wet) { h.word = nameOf(h); h.ic = iconOf({ ...h, pop: 100 }, h.day); } else { h.word = headline(h, h.day); h.ic = iconOf(h, h.day); }
    h.past = h.t + H1 <= now;
  }
  const fut = hours.filter((h) => !h.past);
  // days: 6 AM to 6 AM, from what is left of today
  const days = [], by = new Map();
  for (const h of fut) { const k = dayOf(C, h, now); if (!by.has(k)) { const x = { k, hrs: [] }; by.set(k, x); days.push(x); } by.get(k).hrs.push(h); }
  // nights: 6 PM to 6 AM, named by the day they start on. The high and low use the NWS's periods (SYSTEM.md 10.3): the daytime high
  // from 7 AM to 7 PM (the hours starting 7 AM to 6 PM) and the overnight low from 7 PM to 8 AM (the hours starting 7 PM to 7 AM). The
  // stated high and low are forecast for those periods, so the value shown is the forecast high or low itself.
  const nights = [], byN = new Map(), getN = (k) => { if (!byN.has(k)) { const x = { k, hrs: [], ext: [] }; byN.set(k, x); nights.push(x); } return byN.get(k); };
  for (const h of fut) {
    if (h.local >= 18 || h.local < 6) getN(C.day(h.local >= 18 ? h.t : h.t - 12 * H1)).hrs.push(h);
    const k = lowK(C, h); if (k != null) getN(k).ext.push(h);
  }
  for (const x of days) x.ext = x.hrs.filter(inHigh);
  // Hawaii and Puerto Rico: a day or night as likely as not to have 0.01 in or more has at least that, spread over its hours by their chance (none is drawn wet, or it would have it): the chance is ours, the amount the NBM's, and "rain likely" with no amount is a contradiction (2026-12-27). In Alaska a chance is of a few flakes too
  if (src.store && ['hi', 'pr'].includes(src.store.area)) for (const [L, day] of [[days, true], [nights, false]]) for (const x of L) {
    if (!x.hrs.length) continue; const c = chanceOf(x, day) || { v: 0 }, sum = x.hrs.reduce((q, h) => q + (h.qpf || 0), 0), all = x.hrs.reduce((q, h) => q + (h.pop || 0), 0); if (Math.max(c.v, ...x.hrs.map((h) => h.pop || 0)) < 50 || sum >= 0.01 || !all) continue;
    for (const h of x.hrs) h.qpf = (h.qpf || 0) + (0.0100001 - sum) * (h.pop || 0) / all;
  }
  const fin = (x, day) => {
    if (!x.hrs.length) x.hrs = x.ext;
    const temps = x.ext.map((h) => h.temp).filter((v) => v != null);
    const st = (day ? S.hi : S.lo).find((s) => s.k === x.k);
    // partial: the forecast ends inside it (the first day and night are what is left of them, and are not partial)
    const span = day ? 24 : 12, first = firstOf(x, day);
    Object.assign(x, { t0: x.hrs[0].t, t1: x.hrs[x.hrs.length - 1].t + H1, today: x.k === todayK, n: x.hrs.length, partial: !first && x.hrs.length < span },
      summarize(x.hrs, day, chanceOf(x, day), src.words));
    // no high once today's daytime period is over (as the NWS forecast drops "Today" in the evening); likewise no low
    if (day) { x.hi = temps.length ? Math.max(...temps) : null; x.hiStated = st ? st.v : null; } else { x.lo = temps.length ? Math.min(...temps) : null; x.loStated = st ? st.v : null; }
    delete x.hrs; delete x.ext; return x;
  };
  const D = days.map((x) => fin(x, true)), N = nights.map((x) => fin(x, false));
  // each day carries the low of the night that starts on it, and that night's words (the Week view shows a day and its night)
  for (const d of D) {
    const n = N.find((x) => x.k === d.k); d.sun = sunOf.get(d.k) || (lat == null ? null : sunTimes(d.t0 + 12 * H1, lat, lon));
    d.lo = n ? n.lo : null; d.loStated = n ? n.loStated : null; d.night = n ? { word: n.word, ic: n.ic, pop: n.pop } : null;
  }
  const cur = hours.find((h) => h.t <= now && now < h.t + H1) || fut[0];
  // the next precipitation in the next 48 hours: the first spell of hours with a chance of 50% or more, until the chance falls below 30%;
  // without one, the hour with the highest chance (the summary line of the page says these in words)
  // an hour with a wet radar step is precipitation (REDESIGN section 3 rule 2), whatever its chance
  const n48 = fut.slice(0, 48), i0 = n48.findIndex((h) => h.wet || inHour(h) >= 50);
  let next = null;
  // no likely spell: the first of today, tonight, tomorrow and tomorrow night with a chance of 20% or more, with that period's own chance
  // (the one the page shows for it), and whether every other one of them is below 20% ("otherwise dry")
  const period = () => {
    const per = [];
    for (const d of D.slice(0, 2)) { per.push({ x: d, night: false, k: d.k }); const n = N.find((y) => y.k === d.k); if (n) per.push({ x: n, night: true, k: d.k }); }
    const hit = per.find((p) => p.x.pop >= 20);
    return hit ? { a: hit.x.t0, b: null, k: hit.k, night: hit.night, word: nameOf(hit.x), qpf: hit.x.qpf, snow: hit.x.snow,
      pop: hit.x.pop, single: true, alone: per.every((p) => p === hit || p.x.pop < 20) } : null;
  };
  if (i0 >= 0) {
    const rest = n48.slice(i0), e = rest.findIndex((h) => !h.wet && inHour(h) < 30), sp = e < 0 ? rest : rest.slice(0, e), x = summarize(sp, true, null, src.words);
    next = { a: sp[0].t, b: e < 0 ? null : rest[e].t, word: nameOf(x), qpf: x.qpf, snow: x.snow, pop: x.pop };
  } else next = period();
  const o = src.obs && src.obs.obs, fresh = o && cur && cur.obs === o.t, est = src.est && cur && cur.obs != null ? src.est : null;
  const out = { v: 2, built: now, tz, lat, lon, rel: src.fc.rel || null, updated: src.manifest ? Date.parse(src.manifest.time) : null, versions: versions(src),
    hours, days: D, nights: N, next, notes, radar: R ? R.out : null,
    // now: the estimate at the place (est: the stations within 100 km it used) with the rest of the nearest report less than 90 minutes old; without an
    // estimate the report's own values, else the forecast for the current hour
    now: cur ? { t: fresh ? o.t : est ? est.t : cur.t, src: fresh ? 'station' : est ? 'estimate' : 'forecast', est: est ? est.n : null, station: fresh ? o.station : null, temp: cur.temp, dpt: cur.dpt, rh: cur.rh,
      feels: cur.feels, wind: cur.wind, gust: cur.gust, wdir: cur.wdir, sky: cur.sky, day: cur.day, word: fresh && o.text ? o.text : cur.word,
      pres: fresh ? o.pres : null, vis: fresh ? o.vis : null, dp3: fresh ? o.dp3 : null } : null,
    obsWhy: src.obs ? (fresh ? null : src.obs.why === 'metar' ? 'old' : src.obs.why || 'none') : 'none',
    obs: fresh ? { t: o.t, temp: o.temp, station: o.station } : null,
    // quoted, never used to build our numbers or words (10.8): the NWS forecast text and the hazards in the grid
    quoted: { periods: (src.fc.periods || []).map((p) => ({ a: Date.parse(p.startTime), b: Date.parse(p.endTime), name: p.name, day: p.isDaytime, text: p.detailedForecast })),
      hazards: intervals(src.fc.grid && src.fc.grid.hazards).filter((x) => x.b > now) } };
  nowAndSoon(out, R, src, cur, now);
  if (src.words) out.words = true;
  if (src.follows && out.soon && out.radar) { out.follows = true; out.next = comingUp(out, n48, period); }
  out.checks = check(out);
  return out;
}

// "Coming up" after the radar's steps (REDESIGN section 3 rule 1: what is falling is a state and comes first, a chance speaks of what is after it). While precipitation falls at the place and its end is known, the main sentence states that end and this
// names only what comes after; when it goes on past the steps the sentence reads (90 minutes), its end here is not before them; when it is dry, a spell starts at its first wet step. Without a spell, the period's chance
export function comingUp(T, hours, period) {
  const t0 = Date.parse(T.soon.issue), M = 60e3, S = T.soon, wetIn = (h, from) => T.radar.steps.filter((s) => s.wet && s.t >= from && s.t >= h.t && s.t < h.t + H1), reach = Math.max(...T.radar.steps.map((s) => s.t)) + 5 * M;
  if (S.wet && S.end == null && T.next && !T.next.single && (T.next.b == null || T.next.b >= t0 + 90 * M)) return T.next;
  const from = !S.wet ? t0 : t0 + (S.end ?? 95) * M, on = (h, p) => wetIn(h, from).length > 0 || (h.t >= from && inHour(h) >= p);
  const i = hours.findIndex((h) => on(h, 50)); if (i < 0) return period();
  const rest = hours.slice(i), e = rest.findIndex((h) => !on(h, 30)), sp = e < 0 ? rest : rest.slice(0, e), x = summarize(sp, true, null, T.words), f = sp[0], l = sp[sp.length - 1], w = wetIn(l, from), five = (t) => Math.ceil(t / (5 * M)) * 5 * M;      // "about": to 5 minutes, never before the step
  const a = f.t >= from && inHour(f) >= 50 ? f.t : five(wetIn(f, from)[0].t);
  return { a, b: e < 0 ? null : Math.max(a + 5 * M, w.length && inHour(l) < 30 && reach >= l.t + H1 ? five(w[w.length - 1].t + 5 * M) : l.t + H1),      // a lone step in an hour's last minutes starts, rounded, where the hour ends
    word: nameOf(x), qpf: x.qpf, snow: x.snow, pop: x.pop };
}
// the two displays against each other: "Coming up" may not give what is falling another end than the main sentence does, nor call precipitation falling where it is dry
export function checkFollows(T) {
  const S = T.soon, x = T.next, t0 = S ? Date.parse(S.issue) : 0; if (!S || !x || x.single) return [];
  if (S.wet && S.end != null && x.a < t0 + S.end * 60e3) return [`next: starts before the end the main sentence gives (${S.end} minutes)`];
  if (S.wet && S.end == null && x.a <= t0 && x.b != null && x.b < t0 + 90 * 60e3) return ['next: ends within the 90 minutes the main sentence says it goes on'];
  if (!S.wet && x.a < t0) return ['next: precipitation falling already, and the place is dry'];
  if (x.b != null && x.b <= x.a) return ['next: ends before it starts'];
  return [];
}

export const inHigh = (h) => h.local >= 7 && h.local < 19;
export const inLow = (h) => h.local >= 19 || h.local < 8;
export const lowK = (C, h) => h.local >= 19 ? C.day(h.t) : h.local < 8 ? C.day(h.t - 12 * H1) : null;

// our type replaces the NWS weather's type in the hours it covers: the hour starting at t takes the value valid at its end (t + 1 h; the HRRR's
// freezing rain input is the amount of the hour before the valid time). The models' decisions as tested: icing at 0.5, else snow at 0.5, else rain
export function ourType(hours, ty) {
  if (!ty || !ty.length) return;
  const by = new Map(ty.map((x) => [x.t, x]));
  for (const h of hours) {
    const x = by.get(h.t + H1);
    if (!x || x.snow == null || x.ice == null) continue;
    h.types = x.ice >= 0.5 ? { rain: 0, snow: 0, ice: 1 } : x.snow >= 0.5 ? { rain: 0, snow: 1, ice: 0 } : { rain: 1, snow: 0, ice: 0 };
    h.typeSrc = 'ours';
  }
}

// ---- the chance of precipitation from the NBM (pipeline/pop.py; RESEARCH.md section 25) -------------------------------------------------
// Fitted on the development dates only (research/pop_day.py) and tested on the held-out dates: a 6-hour chance turned into the chance in one
// of its hours, and a day's chance from the two NBM windows that split it.
// day inputs, in order: logits of the first and second window that split the day, of its highest 6-hour chance and of 1 - (1 - a)(1 - b),
// then the lead in days (0 today)
export const POP_FIT = { h6: { c: 0.8574, i: -1.7989 }, day: { c: [0.1123, 0.0397, 0.42, 0.315, 0.0427], i: -0.2883 } };
const lg = (p) => { const q = Math.min(0.995, Math.max(0.005, p)); return Math.log(q / (1 - q)); }, sig = (z) => 1 / (1 + Math.exp(-z));
export function nbmWindows(list) {
  if (!list || !list.length) return null;
  const P = { 1: new Map(), 6: new Map(), 12: new Map() };
  for (const w of list) { const n = Math.round((w.b - w.a) / H1); if (P[n]) P[n].set(w.a, w.v / 100); }
  return P;
}
// each hour's chance: the NBM's 1-hour chance where it has one, else its 6-hour window's chance turned into one hour's; else the NWS block's
export function ourPop(hours, P) {
  if (!P) return;
  const H6 = 6 * H1;
  for (const h of hours) {
    if (P[1].has(h.t)) { h.pop = Math.round(100 * P[1].get(h.t)); h.popBlock = null; h.popSrc = 'nbm-1h'; continue; }
    const a6 = Math.floor(h.t / H6) * H6;
    if (P[6].has(a6)) { h.pop = Math.round(100 * sig(POP_FIT.h6.c * lg(P[6].get(a6)) + POP_FIT.h6.i)); h.popBlock = [a6, a6 + H6]; h.popSrc = 'nbm-6h'; }
  }
}
// a period's chance (some time in its hours still ahead): its span rounded to the NBM's 6-hour boundaries; 6 or 12 hours: the NBM's own window;
// 18 or 24 hours: the fitted formula on the two windows that split it (12 + 6 or 12 + 12) and the highest 6-hour chance, as tested; else none
export function popPeriod(P, hrs, lead) {
  if (!P || !hrs.length) return null;
  const H6 = 6 * H1, r6 = (t) => Math.round(t / H6) * H6, s = r6(hrs[0].t), e = r6(hrs[hrs.length - 1].t + H1), n = (e - s) / H1;
  if (n === 30) return popPeriod(P, hrs.slice(hrs.findIndex((h) => h.t >= e - 24 * H1)), lead);      // today before 6 AM: its last 24 hours, the night before being nearly over
  const w = (a, len) => P[len] && P[len].get(a);
  if (n === 6 || n === 12) { const v = w(s, n); return v == null ? null : { v: Math.round(100 * v), src: `nbm-${n}h` }; }
  if (n !== 18 && n !== 24) return null;
  const x1 = w(s, 12), x2 = w(s + 12 * H1, n - 12), six = [0, 1, 2, 3].slice(0, n / 6).map((k) => w(s + k * H6, 6));
  if (x1 == null || x2 == null || six.some((v) => v == null)) return null;
  const m6 = Math.max(...six), orr = 1 - (1 - x1) * (1 - x2), f = POP_FIT.day;
  const z = f.c[0] * lg(x1) + f.c[1] * lg(x2) + f.c[2] * lg(m6) + f.c[3] * lg(orr) + f.c[4] * (lead ?? 0) + f.i;
  return { v: Math.round(100 * sig(z)), src: 'nbm-day' };
}

// ---- the radar part (docs/REDESIGN.md section 3 rules 1, 2, 4 and 5; step 5b) ----------------------------------------------------------
// R: the radar part at the place (worker/index.js soonPart: steps every 5 minutes from the issue to 120 minutes, each hour's fitted chance).
// A step is wet where the drawn value at the place is 0.5 or more (code 11 or more), as the map draws it. An hour with a wet step is shown
// by its state; its chance (used by the day, never shown for it) is how often such an hour measured 0.01 in or more. A dry hour has its
// fitted chance, and its amount scaled to it (RESEARCH 48). Tested: the current hour, research/h0.py (RESEARCH 47); H+1, RESEARCH 34; H+2 to H+5, RESEARCH 57 (from the chance the map after 2 hours is drawn from; since 2026-12-25); the wet hours' rates
// and the rest of today, RESEARCH 37 (T10).
export const RADAR_FIT = {
  wetHour: [0.4526, 0.4163, 0.4092, 0.4521, 0.5087],                      // H+1 ... H+5 (research/results/t10.json.gz rate_wet_hour_dev)
  h0: { i: -2.3121, nbm: 0.6533, wet: 2.7148 },                            // the issue's hour: logit of the NBM 1-hour chance, drawn wet
  // the rest of today (t10.json.gz coef): intercept, logit(NBM day chance), logit(radar hours combined), now wet, rest of the issue's
  // hour wet, share of the window the radar hours cover, that share times logit(NBM day chance)
  day: [0.8391, 0.7997, 0.1919, 0.456, 0.4479, -2.5324, -0.2992],
  // the same beside the lower 48, by area, for today and for tonight alone (RESEARCH 73): intercept, logit(NBM chance of the period), logit(our hours combined), the share of its hours that are ours, that share times logit(NBM chance)
  area: { puertorico: [0.8112, 0.6933, 0.5465, -1.7756, -0.5276] },
  // the hours after ours there (RESEARCH 74), by the store's area: the NBM's hour (counted to `cap`), how far our last hour is from the NBM's at it (fading over `keep` hours), the NBM's 6 hours around, a constant
  // Alaska's and Hawaii's (RESEARCH 75, 78; `over`): our last hour handing over to the NBM refitted: ours, how the NBM changes from there, the NBM's hour, its 6 hours, and a constant for each side. In Alaska a chance is of any rain or snow falling, as the map and the first hours have it; the NBM's is of 0.01 in
  later: { pr: { w: [0.2322, 0.2444, 0.5101, -1.8906], cap: 0.6, keep: 6 }, ak: { over: [1.326, 0.5524, 0.1226, 0.4259, 0.4074, -0.1981], cap: 0.8, keep: 6 }, hi: { over: [1.2385, 0.2904, 0.1101, 0.6998, -0.009, -0.7218], cap: 0.8, keep: 6 } },
  // the days and nights there, by the store's area. Alaska's, all of them: logit(NBM chance of the period), logit(all its hours together), logit(its highest hour), a constant
  // Hawaii's (`by`, RESEARCH 78), today and tonight alone: logit(NBM chance), logit(all its hours together), how many days ahead it starts (at most 2), that times logit(NBM chance), the share of its hours that are ours, that times logit(NBM chance), its length in days, a constant
  // Hawaii's days and nights after those (`after`, RESEARCH 79): the first four and the length in days as there, and to them how wet the place is (hawaii-wet.js): one fit for all its places gives the dry sides far too much
  days: { ak: [0.1137, 0.1541, 0.7395, 0.9141], hi: { by: [0.5614, 0.4075, 0.1885, -0.1793, 0.2179, -0.0749, 0.1958, -0.6012], after: [0.6555, 0.3092, 0.1087, -0.2155, 0.553] } },
  // the amounts of the first 6 hours there (RESEARCH 76; pipeline/snowarea.py has the same): the NBM's, times our chance of anything falling over what the NBM's chance of 0.01 in comes to as one of anything falling, at most `most` times; no least amount
  amount: { alaska: { any: [0.5745, 0.6698], most: 1.5 } },
};
const stepType = (s) => s.psnow == null ? null : s.pice != null && s.pice >= 0.5 ? { rain: 0, snow: 0, ice: 1 } : s.psnow >= 0.5 ? { rain: 0, snow: 1, ice: 0 } : { rain: 1, snow: 0, ice: 0 };
export function radarPart(hours, R, now) {
  if (!R || !R.steps || !R.steps.length) return null;
  const t0 = Date.parse(R.issue), h1 = Math.floor(t0 / H1) * H1 + H1;
  // the steps are the radar part's own, to 120 minutes (since 2026-12-22 the change to the NBM is not read, docs/PLAN.md); an hour with a wet
  // step at H+1 takes its verified rate; H+2 to H+5 take theirs from the map's own chance (RESEARCH 57)
  const steps = R.steps.map((s) => ({ ...s, t: t0 + s.minutes * 60e3, covered: s.code != null && s.code > 0, wet: s.code != null && s.code >= 11 }))
    .filter((s) => s.t < h1 + 5 * H1);
  const byT = new Map(hours.map((h) => [h.t, h]));
  const now0 = steps[0], restH0 = steps.filter((s) => s.minutes > 0 && s.t < h1);
  const info = { t0, h1, now: now0.covered && now0.wet, rest: restH0.some((s) => s.covered && s.wet), okst: now0.covered, hours: [] };
  const named = (h, x) => { if (x.snow != null) { const i = h.types ? h.types.ice || 0 : 0; h.types = { rain: (1 - x.snow) * (1 - i), snow: x.snow * (1 - i), ice: i }; } };      // an area whose map tells rain from snow (Alaska): the hour names what it draws
  // the issue's hour (k = -1) and H+1 ... H+5 (k = 0 ... 4)
  for (let k = -1; k < 5; k++) {
    const a = k < 0 ? Math.floor(t0 / H1) * H1 : h1 + k * H1, h = byT.get(a);
    const hs = steps.filter((s) => s.t >= Math.max(a, t0) && s.t < a + H1);
    // an hour past the steps (after 120 minutes) still takes its chance from the map's (RESEARCH 57)
    if (!h || (!hs.length && !(k >= 0 && R.hours[k] && R.hours[k].chance != null))) continue;
    const wetS = hs.filter((s) => s.covered && s.wet), wet = wetS.length > 0, cov = hs.every((s) => s.covered);
    h.popNbm = h.pop;
    let p = null, src = null;
    if (k < 0) {
      // an area beside the lower 48: this hour as the map draws it, from its chance of H+1 (RESEARCH 64); no fit of the lower 48 applies there
      if (R.ground) { if (cov && R.hours[0]) { p = R.hours[0].chance / 100; src = 'radar-ground'; named(h, R.hours[0]); } }
      else if (cov && h.pop != null) { const f = RADAR_FIT.h0; p = sig(f.i + f.nbm * lg(h.pop / 100) + f.wet * (wet ? 1 : 0)); src = 'radar-hour'; }
    } else {
      const fx = R.hours[k];
      // H+1: a wet hour at its verified rate, else RESEARCH 34's fit. H+2 to H+5: made from the map's own chance (RESEARCH 57),
      // a wet hour included (it keeps its type, amount and times from the wet steps); at its verified rate it scored no better than live
      if (R.ground && fx) { p = fx.chance / 100; src = 'radar-ground'; named(h, fx); }
      else if (k > 0 && fx && fx.chance != null) { p = fx.chance / 100; src = wet ? 'radar-fit-wet' : 'radar-fit'; }
      else if (wet) { p = RADAR_FIT.wetHour[k]; src = 'radar-wet'; }
      else if (fx && fx.chance != null) { p = fx.chance / 100; src = 'radar-fit'; }
      info.hours.push({ k, wet, usable: !!(fx && fx.fit && fx.chance != null), p });
    }
    const like = R.ground && RADAR_FIT.amount[R.area];
    if (like && p != null) { const f = Math.min(like.most, p / sig(like.any[0] * lg((h.popNbm ?? 0) / 100) + like.any[1])); h.qpf = (h.qpf || 0) * f; h.snow = (h.snow || 0) * f; }
    if (wet) {
      h.wet = true; h.wetSteps = wetS.length; h.wetFrom = wetS[0].t; h.wetTo = wetS[wetS.length - 1].t + 5 * 60e3; h.wetDbz = wetS.some((s) => s.dbz != null) ? Math.max(...wetS.map((s) => s.dbz ?? 0)) : null;
      // the type: each wet step's own (the learned type, to 120 minutes) or else the hour's; the hour's type is their mean. A step of the
      // change to the NBM takes the hour's store type as its own (the map draws the store's type at each point from the 125 to 330 minutes)
      const ty = { rain: 0, snow: 0, ice: 0 };
      for (const s of wetS) { const x = stepType(s) || h.types || { rain: 1, snow: 0, ice: 0 }; if (s.src === 'transition') s.ty = x; for (const q in ty) ty[q] += x[q] / wetS.length; }
      h.types = ty; h.typeSrc = 'radar';
      if (!like) {
      // amounts (rule 5; T4 did not pass): the NBM amount of the hour, at least 0.01 in (0.1 in of snow for a snow hour), spread over its wet steps
      h.qpf = Math.max(h.qpf || 0, 0.01);
      if (ty.snow >= 0.5) h.snow = Math.max(h.snow || 0, 0.1);
      }
      for (const s of wetS) { s.qpf = h.qpf / wetS.length; s.snow = (h.snow || 0) / wetS.length; }
    }
    // a dry hour's amount follows its chance (RESEARCH 48): the NBM amount times our chance over the NBM's, where the NBM's is 1% or more
    // snowfall by the same ratio, so the NBM's snow-to-liquid ratio is kept (decided by the owner 2026-12-21; no hourly snowfall to test on)
    // toward snow the scaling comes with the hour (R.hours amt), so the chance that snow is falling does not raise the amount (RESEARCH 53)
    if (!like && !wet && p != null && h.popNbm >= 1) { const r = (k >= 0 && R.hours[k] ? R.hours[k].amt : null) ?? p / (h.popNbm / 100); h.qpf = (h.qpf || 0) * r; h.snow = (h.snow || 0) * r; }
    if (p != null) { h.pop = Math.round(100 * p); h.popSrc = src; h.popBlock = null; }
    if (h.thunder > h.pop) h.thunder = h.pop;
  }
  const out = { issue: R.issue, ...(R.ground && RADAR_FIT.amount[R.area] ? { trace: true } : {}), steps: steps.filter((s) => s.t + 5 * 60e3 > now - 60 * 60e3).map((s) => ({ t: s.t, minutes: s.minutes, kind: s.kind, src: s.src,
    covered: s.covered, wet: s.wet, near: s.near != null && s.near >= 11, value: s.code ? (s.code - 1) / 20 : null, dbz: s.dbz, dbzNear: s.dbzNear,
    psnow: s.psnow, ...(s.hail ? { hail: true } : {}), ...(s.maybe != null ? { maybe: s.maybe } : {}),
    type: s.wet ? s.ty || stepType(s) : null, ...(s.qpf != null ? { qpf: s.qpf, snow: s.snow } : {}) })) };
  return { ...info, ground: !!R.ground, area: R.area || null, out };
}
// ---- precipitation now and in the next 90 minutes at the place (rule 1; these were the page's own reading of the radar until step 5) --------
// now.precip: where the radar covers the place it decides: the step at 0 minutes wet at the place ({kind, lv, src: 'radar', end}) or not
// ({dry: true}); without radar coverage, a station report of the last hour that speaks of precipitation ({kind, lv, src: 'station'}); else
// null. The kind: the learned type and icing call at the step, else the report's words, else the current hour's type. The level: the
// reflectivity at the place against the kind's thresholds (light, moderate, heavy). now.word follows it: the report's words when they speak of
// precipitation too, else the level's words; a dry radar turns words of precipitation into the sky's.
// soon: the steps to 90 minutes (here: wet at the place; near: within 2 cells), wet, end (the first forecast step with none at or near the
// place, while wet now) and the sentence the page shows.
const PRECIP_RX = /rain|drizzle|shower|thunder|snow|sleet|ice pellets|hail|graupel|flurr/i;
const PN_WORDS = { rain: ['', 'Light Rain', 'Rain', 'Heavy Rain'], snow: ['', 'Light Snow', 'Snow', 'Heavy Snow'], ice: ['', 'Freezing Rain or Sleet', 'Freezing Rain or Sleet', 'Freezing Rain or Sleet'] };
const KIND_WORD = { rain: 'rain', snow: 'snow', ice: 'freezing rain or sleet' };
export const LEVEL_DBZ = { rain: [30, 40], snow: [20, 30] };
const hourKind = (h) => h && h.types && h.types.ice >= 0.5 ? 'ice' : h && h.types && h.types.snow + h.types.ice >= 0.5 ? 'snow' : 'rain';
function nowAndSoon(out, R, src, cur, now) {
  const o = src.obs && src.obs.obs && now - src.obs.obs.t < H1 ? src.obs.obs : null, txt = (o && o.text) || '';
  const oKind = !PRECIP_RX.test(txt) ? null : /freezing|sleet|ice pellets/i.test(txt) ? 'ice' : /snow|flurr|graupel/i.test(txt) ? 'snow' : 'rain';
  const oLv = /heavy/i.test(txt) ? 3 : /light/i.test(txt) ? 1 : 2;
  const steps = R ? R.out.steps.filter((s) => s.minutes <= 90) : [], s0 = steps.find((s) => s.minutes === 0);
  let pn = null;
  if (s0 && s0.covered) {
    const k = s0.type ? (s0.type.ice ? 'ice' : s0.type.snow ? 'snow' : 'rain') : oKind || hourKind(cur);
    if (!s0.wet) pn = { dry: true };
    else {
      const end = steps.find((s) => s.kind === 'fcst' && !s.near), lv = LEVEL_DBZ[k] || LEVEL_DBZ.rain, z = s0.dbz ?? -1;
      pn = { kind: k, lv: z >= lv[1] ? 3 : z >= lv[0] ? 2 : 1, src: 'radar', end: end ? end.minutes : null, ...(src.words && s0.hail ? { hail: true } : {}) };
    }
  } else if (oKind) pn = { kind: oKind, lv: oLv, src: 'station', station: o.station };
  if (out.now) {
    out.now.precip = pn;
    if (pn && pn.hail) out.now.word = `${PN_WORDS[pn.kind][pn.lv]} with Hail`;      // the radar's hail at the place, as the map draws it, whatever the station (which may be miles away) says
    else if (pn && pn.kind) out.now.word = oKind && out.now.src === 'station' ? out.now.word : PN_WORDS[pn.kind][pn.lv];
    else if (pn && pn.dry && PRECIP_RX.test(out.now.word || '')) out.now.word = skyWord(cur ? cur.sky : null, cur ? cur.day : true);
  }
  if (!R || !s0) { out.soon = null; return; }
  const kind = pn && pn.kind ? pn.kind : hourKind(cur), word = KIND_WORD[kind];
  const lv = LEVEL_DBZ[kind] || LEVEL_DBZ.rain, fc = steps.filter((s) => s.kind === 'fcst');
  // hail: "with hail" is only said of now, where the map draws it; for the minutes to come, or where half an inch or more is expected (RESEARCH 71), "possibly". A run that does not say so (from before it was made): by the radar's strength
  const later = src.words && fc.some((s) => s.wet && (s.hail || s.maybe)), poss = s0.hail || s0.maybe, strong = s0.maybe == null ? 50 : 999;
  const what = (z, on) => src.words && kind === 'rain' && s0.hail && !on ? `${z >= lv[1] ? 'Heavy ' : ''}rain with hail`.replace(/^r/, 'R') : src.words && kind === 'rain' && (later || poss) ? `${z >= lv[1] ? 'Heavy ' : z >= lv[0] ? 'Moderate ' : 'Light '}rain, possibly hail,` : kind === 'ice' ? 'Freezing rain or sleet' : (z >= lv[1] ? 'Heavy ' : z >= lv[0] ? 'Moderate ' : 'Light ') + kind + (z >= strong && kind === 'rain' ? ', possibly hail,' : '');
  let sentence;
  if (!s0.covered) sentence = 'No radar data at this place right now.';
  else if (s0.wet) {
    const e = fc.find((s) => !s.near);
    sentence = e ? `${what(Math.max(s0.dbz ?? 0, 0))} ending in about ${e.minutes} minutes.` : `${what(Math.max(s0.dbz ?? 0, 0), true)} for at least the next 90 minutes.`;
  } else {
    const a = fc.find((s) => s.wet), e = fc.find((s) => s.near), W = word.charAt(0).toUpperCase() + word.slice(1) + (later && kind === 'rain' ? ', possibly hail,' : '');
    // an area beside the lower 48: showers are small and many, so rain near the place is not said to be coming to it
    if (R.ground) sentence = a ? `${W} likely to start in about ${a.minutes} minutes.` : s0.near || e ? `${W.replace(', possibly hail,', '')} nearby, not expected here in the next 90 minutes.` : `No ${word} expected in the next 90 minutes.`;
    else sentence = !e ? (s0.near ? `${W.replace(', possibly hail,', '')} nearby, not expected here in the next 90 minutes.` : `No ${word} expected in the next 90 minutes.`)
      : a && a.minutes !== e.minutes ? `${W} likely to start in ${e.minutes} to ${a.minutes} minutes.` : `${W} likely to start in about ${e.minutes} minutes.`;
  }
  const end = s0.wet ? (fc.find((s) => !s.near) || {}).minutes ?? null : null;
  out.soon = { issue: R.out.issue, covered: s0.covered, wet: s0.wet, end, kind, sentence, show: s0.covered && steps.some((s) => s.near),
    steps: steps.map((s) => ({ minutes: s.minutes, kind: s.kind, here: s.wet, near: s.near, ...(s.hail ? { hail: true } : {}), dbz: s.dbz, dbzNear: s.dbzNear })) };
}

// the hours after ours in an area beside the lower 48 that has a fit for them (RESEARCH 74): the NBM's chance refitted to what is measured there, starting from where our last hour stands, so the row does not jump where ours ends
export function laterHours(hours, area, P) {
  const F = RADAR_FIT.later[area]; if (!F || !P) return;
  const i5 = hours.findLastIndex((h) => h.popSrc === 'radar-ground'), o = i5 < 0 ? null : hours[i5], off = o ? lg(o.pop / 100) - lg(o.popNbm / 100) : 0, W = [...P[6].entries()].sort((a, b) => a[0] - b[0]).map(([a, v]) => [a + 3 * H1, lg(v)]); if (!W.length) return;
  const six = (t) => { const k = W.findIndex((w) => w[0] >= t); if (k <= 0) return W[k < 0 ? W.length - 1 : 0][1]; const [a, x] = W[k - 1], [b, y] = W[k]; return x + (y - x) * (t - a) / (b - a); };
  const nb = (p) => lg(Math.min(p / 100, F.cap));
  for (let i = i5 + 1; i < hours.length; i++) {
    const h = hours[i]; if (h.pop == null) continue;
    const g = o ? Math.exp(-(h.t - o.t) / H1 / F.keep) : 0, w = F.over, z = w ? (g ? g * (w[0] * lg(o.pop / 100) + w[1] * (nb(h.pop) - nb(o.popNbm)) + w[4]) : 0) + (1 - g) * (w[2] * nb(h.pop) + w[3] * six(h.t + H1 / 2) + w[5]) : F.w[0] * nb(h.pop) + F.w[1] * g * off + F.w[2] * six(h.t + H1 / 2) + F.w[3];
    h.popNbm = h.pop; h.pop = Math.round(100 * sig(z)); h.popSrc = 'area-later'; h.popBlock = null; if (h.thunder > h.pop) h.thunder = h.pop;
    if (w && !h.types && h.temp != null) { const cold = h.temp <= 34; h.types = { rain: cold ? 0 : 1, snow: cold ? 1 : 0, ice: 0 }; }      // a chance raised here needs a name also where the NBM and the NWS name nothing: by the temperature (alone right 95% of the time, RESEARCH 67)
  }
}
// a day or night in an area beside the lower 48 that has some of our hours in it (RESEARCH 73): the NBM's chance of the period and our hours in one fit, never under its highest hour and never over all its hours together. null: the area has no fit, or the period none of our hours
// now: the moment; near: the period is today or tonight, the only ones Puerto Rico's fit is used for (in the evening tomorrow has some of our hours too). wet: how wet the place is (Hawaii, the days after)
export function areaPeriod(per, hrs, R, area, now, near = true, wet = null) {
  const D = per && RADAR_FIT.days[area], T = hrs.map((h) => h.pop || 0), high = Math.max(...T), sum = Math.min(100, T.reduce((q, p) => q + p, 0));
  if (D && D.by && !near && wet == null) return null;
  if (D) {
    const b = D.by, n = lg(per.v / 100), all = lg(1 - T.reduce((q, p) => q * (1 - p / 100), 1)), lead = b && Math.min(2, Math.max(0, (hrs[0].t - Math.floor(now / H1) * H1) / (24 * H1))), own = b && hrs.filter((h) => h.popSrc === 'radar-ground').length / hrs.length;
    const a = D.after, z = b && !near ? a[0] * n + a[1] * all + a[2] * lead + a[3] * lead * n + a[4] * hrs.length / 24 + wet : b ? b[0] * n + b[1] * all + b[2] * lead + b[3] * lead * n + b[4] * own + b[5] * own * n + b[6] * hrs.length / 24 + b[7] : D[0] * n + D[1] * all + D[2] * lg(high / 100) + D[3];
    return { v: Math.max(high, Math.min(sum, Math.round(100 * sig(z)))), src: 'area-period' };
  }
  const f = near && R && R.ground && RADAR_FIT.area[R.area], ours = f && per ? hrs.filter((h) => h.popSrc === 'radar-ground') : []; if (!ours.length) return null;
  const share = ours.length / hrs.length, lb = lg(per.v / 100), comb = 1 - ours.reduce((q, h) => q * (1 - h.pop / 100), 1), top = Math.max(...hrs.map((h) => h.pop || 0)), all = Math.min(100, hrs.reduce((q, h) => q + (h.pop || 0), 0));
  return { v: Math.max(top, Math.min(all, Math.round(100 * sig(f[0] + f[1] * lb + f[2] * lg(comb) + f[3] * share + f[4] * share * lb)))), src: 'area-period' };
}
// the rest of today (rule 4, RESEARCH 37): the fit of the NBM day chance (per, before the radar) and the radar hours; null without either
export function restOfToday(per, hrs, R) {
  if (!R || !R.okst || !per) return per;
  if (R.ground) { const v = Math.max(per.v, ...hrs.map((h) => h.pop ?? 0)); return v > per.v ? { v, src: 'radar-day' } : per; }      // never under one of its own hours
  const end = hrs[hrs.length - 1].t + H1, nb = Math.max(...hrs.map((h) => h.popNbm ?? h.pop));
  const base = Math.max(per.v, nb) / 100;
  const inDay = R.hours.filter((x) => R.h1 + (x.k + 1) * H1 <= end);
  const use = inDay.filter((x) => x.usable);
  const comb = 1 - use.reduce((q, x) => q * (1 - (x.wet ? RADAR_FIT.wetHour[x.k] : x.p)), 1);
  const nh = Math.round((end - Math.floor(R.t0 / H1) * H1) / H1), share = use.length / Math.max(nh, 1), f = RADAR_FIT.day, lb = lg(base);
  const z = f[0] + f[1] * lb + f[2] * lg(comb) + f[3] * (R.now ? 1 : 0) + f[4] * (R.rest ? 1 : 0) + f[5] * share + f[6] * share * lb;
  return { v: Math.round(100 * sig(z)), src: 'radar-day' };
}

export function versions(src) {
  if (src.store) return { store: src.store.version, nws: src.store.nws || null, obs: src.obs && src.obs.obs ? src.obs.obs.t : null,
    manifest: src.manifest ? src.manifest.id : null, issues: src.manifest ? src.manifest.issues : null };
  return { nws: src.fc.grid.updateTime || null, ours: src.ours && src.ours.length ? src.ours[0].t : null,
    type: src.type && src.type.length ? src.type[0].t : null, pop: src.pop && src.pop.length ? src.pop[0].a : null,
    days: src.days && src.days.h && src.days.h.length ? src.days.h[0].t : null, obs: src.obs && src.obs.obs ? src.obs.obs.t : null,
    manifest: src.manifest ? src.manifest.id : null, issues: src.manifest ? src.manifest.issues : null };
}

const sameShares = (a, b) => (a == null || b == null) ? a == b : ['rain', 'snow', 'ice'].every((k) => Math.abs(a[k] - b[k]) < 1e-9);
// The radar's next 90 minutes at the place, once the timeline carries them (REDESIGN step 5): soon = {steps: [{minutes, kind, here, near}],
// wet, end}: wet, precipitation falling at the place now (the step at 0 minutes); end, the minutes to the first forecast step with none at
// or near the place, null when every step to 90 minutes has some. Stated "ending in about N minutes" must be that step. Written ahead of
// step 5 and tested on synthetic steps (worker/timeline.test.mjs).
export function checkSoon(soon) {
  if (!soon) return [];
  const bad = [], now = soon.steps.find((s) => s.minutes === 0), dry = soon.steps.find((s) => s.kind === 'fcst' && !s.near);
  if (!now) return ['soon: no step at 0 minutes'];
  if (soon.wet !== !!now.here) bad.push('soon: "falling now" is not the step at 0 minutes');
  const end = soon.wet ? (dry ? dry.minutes : null) : null;
  if (soon.end !== end) bad.push(`soon: ending at ${soon.end} minutes, the first dry step is at ${end}`);
  return bad;
}

// the radar part against the hours (rule 2 and 5): an hour is wet exactly when one of its steps is, a wet hour carries at least 0.01 in
// spread over its wet steps, and a dry hour's chance is not shown as a state
export function checkRadar(T) {
  if (!T.radar) return [];
  const bad = [], byT = new Map(T.hours.map((h) => [h.t, h]));
  const per = new Map();
  for (const s of T.radar.steps) { const a = Math.floor(s.t / H1) * H1; if (!per.has(a)) per.set(a, []); per.get(a).push(s); }
  for (const [a, ss] of per) {
    const h = byT.get(a); if (!h) continue;
    const w = ss.filter((s) => s.wet);
    if (!!h.wet !== (w.length > 0) && ss.length === ss.filter((s) => s.t >= a).length) bad.push(`radar: hour ${new Date(a).toISOString()} wet ${!!h.wet}, wet steps ${w.length}`);
    if (h.wet && !T.radar.trace && !(h.qpf >= 0.01)) bad.push(`radar: wet hour ${new Date(a).toISOString()} with ${h.qpf} in`);
    if (h.wet && w.length && Math.abs(w.reduce((q, s) => q + (s.qpf || 0), 0) - h.qpf) > 1e-9) bad.push(`radar: steps of ${new Date(a).toISOString()} do not add to the hour`);
  }
  return bad;
}

// ---- the checks (10.4): a list of failures; an empty list means the timeline may be published ------------------------------------------
export function check(T) {
  const bad = [], C = clock(T.tz), eps = 1e-6;
  // a chance made with our hours is never over all of its hours together (an area beside the lower 48: areaPeriod)
  const over = (x, hrs) => x.popSrc === 'area-period' && x.pop > Math.max(...hrs.map((h) => h.pop), Math.min(100, hrs.reduce((q, h) => q + h.pop, 0)));
  const fut = T.hours.filter((h) => !h.past);
  for (let i = 1; i < T.hours.length; i++) if (T.hours[i].t - T.hours[i - 1].t !== H1) bad.push(`hour step at ${new Date(T.hours[i].t).toISOString()}`);
  for (const h of T.hours) for (const k of ['temp', 'dpt', 'pop', 'qpf']) if (h[k] != null && !Number.isFinite(h[k])) bad.push(`${k} not a number at ${h.t}`);
  T.days.forEach((d, i) => { if (i && C.hour(d.t0) !== 6) bad.push(`${d.k}: the day does not start at 6 AM`); if (i && T.days[i - 1].t1 !== d.t0) bad.push(`${d.k}: the day does not follow the one before`); });
  for (const d of T.days) {
    const hrs = fut.filter((h) => dayOf(C, h, T.built) === d.k), temps = hrs.filter(inHigh).map((h) => h.temp).filter((v) => v != null);
    if (!temps.length !== (d.hi == null)) bad.push(`${d.k}: a high without daytime hours, or none with them`);
    if (temps.some((v) => v > d.hi + eps)) bad.push(`${d.k}: an hour above the high`);
    if (temps.length && Math.abs(Math.max(...temps) - d.hi) > eps) bad.push(`${d.k}: the curve does not reach the high`);
    const mh = Math.max(0, ...hrs.map((h) => h.pop));
    if (over(d, hrs)) bad.push(`${d.k}: chance for the day ${d.pop} over all its hours together`);
    if (d.pop < mh) bad.push(`${d.k}: chance for the day ${d.pop} below the highest hourly chance ${mh}`);
    if (d.pop > mh && !hrs.some((h) => h.wet)) bad.push(`${d.k}: chance for the day ${d.pop} is not its highest hour ${mh}`);
    if (Math.abs(d.qpf - hrs.reduce((s, h) => s + h.qpf, 0)) > 1e-9) bad.push(`${d.k}: amount is not the sum of its hours`);
    if (T.words && d.lv !== level(d, 'day')) bad.push(`${d.k}: light or heavy is not that of its amount`);
    if (d.word !== headline(d, true) || d.ic !== iconOf(d, true)) bad.push(`${d.k}: words do not match the numbers`);
    if (d.gust != null && !(d.gust > d.wind)) bad.push(`${d.k}: gust not above the wind`);
    if (d.thunder > d.pop) bad.push(`${d.k}: chance of thunder above the chance of precipitation`);
    if (!sameShares(d.types, typeShares(hrs))) bad.push(`${d.k}: type shares are not those of its hours`);
  }
  if (T.now && T.now.src !== 'forecast') {
    const h = T.hours.find((x) => x.obs === T.now.t);
    if (!h || h.temp !== T.now.temp) bad.push('now does not match the current hour');
  }
  for (const n of T.nights) {
    // the hours the night was summarized from: 6 PM to 6 AM, or, when none of those is left, the hours of its low (as fin() in build)
    let hrs = fut.filter((h) => (h.local >= 18 || h.local < 6) && C.day(h.local >= 18 ? h.t : h.t - 12 * H1) === n.k);
    if (!hrs.length) hrs = fut.filter((h) => lowK(C, h) === n.k);
    const temps = fut.filter((h) => lowK(C, h) === n.k).map((h) => h.temp).filter((v) => v != null);
    if (temps.some((v) => v < n.lo - eps)) bad.push(`night ${n.k}: an hour below the low`);
    if (temps.length && Math.abs(Math.min(...temps) - n.lo) > eps) bad.push(`night ${n.k}: the curve does not reach the low`);
    const mh = Math.max(0, ...hrs.map((h) => h.pop));
    if (over(n, hrs)) bad.push(`night ${n.k}: chance ${n.pop} over all its hours together`);
    if (n.pop < mh) bad.push(`night ${n.k}: chance ${n.pop} below the highest hourly chance ${mh}`);
    if (n.pop > mh && !hrs.some((h) => h.wet)) bad.push(`night ${n.k}: chance ${n.pop} is not its highest hour ${mh}`);
    if (Math.abs(n.qpf - hrs.reduce((s, h) => s + h.qpf, 0)) > 1e-9) bad.push(`night ${n.k}: amount is not the sum of its hours`);
    if (T.words && n.lv !== level(n, 'day')) bad.push(`night ${n.k}: light or heavy is not that of its amount`);
    if (n.word !== headline(n, false) || n.ic !== iconOf(n, false)) bad.push(`night ${n.k}: words do not match the numbers`);
    if (n.gust != null && !(n.gust > n.wind)) bad.push(`night ${n.k}: gust not above the wind`);
    if (n.thunder > n.pop) bad.push(`night ${n.k}: chance of thunder above the chance of precipitation`);
    if (!sameShares(n.types, typeShares(hrs))) bad.push(`night ${n.k}: type shares are not those of its hours`);
  }
  // the next precipitation ("Coming up", the summary line): a spell starts at the first of the next 48 hours with a chance of 50% or more and
  // ends ("ending around") at the first hour after it with a chance below 30%, null when none is within the 48 hours; its word is that of its
  // own hours. A single period named instead carries that period's word.
  const n48 = fut.slice(0, 48), i0 = n48.findIndex((h) => h.wet || inHour(h) >= 50), x = T.next;
  if (T.follows && !(x && x.single)) bad.push(...checkFollows(T));
  else if (!T.follows && i0 >= 0) {
    const rest = n48.slice(i0), e = rest.findIndex((h) => !h.wet && inHour(h) < 30), sp = e < 0 ? rest : rest.slice(0, e);
    if (!x || x.single) bad.push('next: a likely spell is not named');
    else {
      if (x.a !== sp[0].t) bad.push('next: the spell does not start at the first likely hour');
      if (x.b !== (e < 0 ? null : rest[e].t)) bad.push('next: the spell does not end at the first hour below 30%');
      if (x.word !== nameOf(summarize(sp, true, null, T.words))) bad.push('next: the word is not that of its hours');
    }
  } else if (x && !x.single) bad.push('next: a spell without a likely hour');
  else if (x && x.single) {
    const p = (x.night ? T.nights : T.days).find((y) => y.k === x.k);
    if (!p || x.word !== nameOf(p) || x.pop !== p.pop) bad.push('next: the period named does not match its words');
  }
  if (T.words && T.now && T.now.precip && T.now.precip.src === 'radar' && T.soon) { const m = T.soon.steps.find((s) => s.minutes === 0); if (m && !!m.hail && !/hail/i.test(T.now.word || '')) bad.push('now: the map has hail at the place and the words do not'); }
  bad.push(...checkSoon(T.soon), ...checkRadar(T));
  for (const h of T.hours) {
    if (T.words && h.lv !== level(h, 'hour')) bad.push(`hour ${h.t}: light or heavy is not that of its amount`);
    const hw = h.wet ? nameOf(h) : headline(h, h.day), hi = h.wet ? iconOf({ ...h, pop: 100 }, h.day) : iconOf(h, h.day);
    if (h.word !== hw || h.ic !== hi) bad.push(`hour ${h.t}: words do not match the numbers`);
    if (h.dpt != null && h.temp != null && h.dpt > h.temp + eps) bad.push(`hour ${h.t}: dew point above temperature`);
    if (h.gust != null && !(h.gust > h.wind)) bad.push(`hour ${h.t}: gust not above the wind`);
    if (h.thunder > h.pop) bad.push(`hour ${h.t}: chance of thunder above the chance of precipitation`);
  }
  return bad;
}
