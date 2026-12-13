// The timeline of one place (docs/SYSTEM.md, Part 10): one value per quantity per hour from the past hour to day 7, the day and night
// values defined once (10.3), and the checks every build runs before it is published (10.4). Every number, word and icon the page shows is
// meant to come from here; no display reads a source directly (10.1).
//
// build(src, now) takes the parts the Worker already gathers for /v1/forecast:
//   src.fc    the NWS forecast part (grid, hourly text, periods, tz)       src.ours  our next 12 hours [{t, temp, dpt, wind}]
//   src.days  our days 1 to 3 {h: [{t, th, dh, wind}], hl: [{kind, s, e, v}]}   src.obs  {obs: {...}} the representative station report
// and returns {v, built, tz, versions, hours, days, nights, checks}. It is a pure function (no fetches), so the same inputs give the same
// timeline, and it is tested on recorded inputs (worker/timeline.test.mjs).
//
// Stopgaps, until the sources behind them are replaced (each is named where it is used):
//   - the chance of precipitation is the NWS grid's, which comes in blocks of 3 to 12 hours, not per hour; each hour carries its block,
//     and the day's chance is the highest block chance in the day (10.3 B needs a source that forecasts the chance for the whole day:
//     the NBM's 12- and 24-hour chances, once they pass the held-out test);
//   - the amounts are the NWS 6-hour amounts spread evenly over their hours;
//   - the precipitation type beyond the radar part is the NWS grid's weather; the radar part (5-minute steps) is not yet in the timeline.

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
// sky words on the NWS cover classes (0 to 12, 13 to 37, 38 to 62, 63 to 87, 88 to 100 percent)
export function skyWord(cover, day) {
  const c = cover ?? 0, k = c <= 12 ? 0 : c <= 37 ? 1 : c <= 62 ? 2 : c <= 87 ? 3 : 4;
  return (day ? ['Sunny', 'Mostly Sunny', 'Partly Sunny', 'Mostly Cloudy', 'Cloudy'] : ['Clear', 'Mostly Clear', 'Partly Cloudy', 'Mostly Cloudy', 'Cloudy'])[k];
}
export function headline(x, day) {
  const w = chanceWord(x.pop);
  if (!w) return skyWord(x.sky, day);
  const t = typeWord(x.types, x.thunder >= 30);
  return w === 'slight' ? `Slight Chance of ${t}` : w === 'chance' ? `Chance of ${t}` : w === 'likely' ? `${t} Likely` : t;
}

// the NWS grid weather of one hour as shares of rain, snow and ice (each entry counts once; thunderstorms count as rain)
const KIND = { rain: 'rain', rain_showers: 'rain', drizzle: 'rain', thunderstorms: 'rain', snow: 'snow', snow_showers: 'snow', blowing_snow: null,
  freezing_rain: 'ice', freezing_drizzle: 'ice', sleet: 'ice', ice_pellets: 'ice', hail: 'rain' };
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
      pop: pb ? pb.v || 0 : 0, popBlock: pb ? [pb.a, pb.b] : null, thunder: v('probabilityOfThunder') || 0, types: typesOf(v('weather')),
      qpf: per(qb), snow: per(sb), src: 'nws' });
  }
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
  // a station report less than 30 minutes old sets "now"; its difference from the forecast fades out over the next hours (10.7)
  const o = src.obs && src.obs.obs;
  if (o && now - o.t <= 30 * 60e3 && o.temp != null) {
    const i = out.findIndex((h) => h.t <= now && now < h.t + H1);
    if (i >= 0 && out[i].temp != null) {
      const dT = o.temp - out[i].temp, dD = o.dpt != null && out[i].dpt != null ? o.dpt - out[i].dpt : 0;
      out[i].temp = o.temp; if (o.dpt != null) out[i].dpt = o.dpt; out[i].obs = o.t;
      fadeAfter(out, i, 'temp', dT, FADE_OBS); fadeAfter(out, i, 'dpt', dD, FADE_OBS);
    }
  }
  return out;
}

// ---- days and nights (10.3) ---------------------------------------------------------------------------------------------------------
// A day is midnight to midnight local time and a night 6 PM to 6 AM; today and tonight are what is left of them from the current hour.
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

function summarize(hrs, day) {
  const fut = hrs, mx = (k) => Math.max(0, ...fut.map((h) => h[k] || 0));
  const ty = { rain: 0, snow: 0, ice: 0 }; let wt = 0;
  for (const h of fut) if (h.types && h.pop) { for (const k in ty) ty[k] += h.types[k] * h.pop; wt += h.pop; }
  if (wt) for (const k in ty) ty[k] /= wt;
  const lit = fut.filter((h) => !day || (h.local >= 7 && h.local < 19)), sky = lit.length ? lit.reduce((s, h) => s + (h.sky || 0), 0) / lit.length : null;
  const x = { pop: mx('pop'), popSrc: 'nws-highest-block', thunder: mx('thunder'), types: wt ? ty : null, sky,
    qpf: fut.reduce((s, h) => s + h.qpf, 0), snow: fut.reduce((s, h) => s + h.snow, 0), wind: mx('wind'), gust: mx('gust') };
  x.word = headline(x, day);
  return x;
}

export function build(src, now = Date.now()) {
  const tz = src.fc.tz, C = clock(tz);
  const hours = hoursFrom(src, now);
  for (const h of hours) h.local = C.hour(h.t);
  // move the curve to the stated highs and lows whose period has not started yet (today's, once under way, is left as forecast)
  const S = stated(src, C), notes = [];
  const h0 = Math.floor(now / H1) * H1;
  reach(hours, [...S.hi.filter((s) => s.a >= h0).map((s) => ({ ...s, warm: true })), ...S.lo.filter((s) => s.a >= h0).map((s) => ({ ...s, warm: false }))], notes);
  for (const h of hours) {
    if (h.dpt != null && h.temp != null) h.dpt = Math.min(h.dpt, h.temp);
    h.rh = h.temp != null && h.dpt != null ? rhFrom(h.temp, h.dpt) : null;
    h.feels = h.temp == null ? null : feelsLike(h.temp, h.rh, h.wind ?? 0);
    // rounded here, before the days are read off the hours, so a day's values are exactly those of its hours as sent
    for (const k of ['temp', 'dpt', 'rh', 'feels', 'wind', 'gust']) if (h[k] != null) h[k] = Math.round(h[k] * 10) / 10;
    if (h.types) for (const k in h.types) h.types[k] = Math.round(h.types[k] * 100) / 100;
    h.word = headline(h, h.local >= 6 && h.local < 18);
    h.past = h.t + H1 <= now;
  }
  const fut = hours.filter((h) => !h.past), todayK = C.day(now);
  // days: midnight to midnight, from what is left of today
  const days = [], by = new Map();
  for (const h of fut) { const k = C.day(h.t); if (!by.has(k)) { const x = { k, hrs: [] }; by.set(k, x); days.push(x); } by.get(k).hrs.push(h); }
  // nights: 6 PM to 6 AM, named by the day they start on. The high and low use the NWS's periods (SYSTEM.md 10.3): the daytime high
  // from 7 AM to 7 PM (the hours starting 7 AM to 6 PM) and the overnight low from 7 PM to 8 AM (the hours starting 7 PM to 7 AM). The
  // stated high and low are forecast for those periods, so the value shown is the forecast high or low itself.
  const nights = [], byN = new Map(), getN = (k) => { if (!byN.has(k)) { const x = { k, hrs: [], ext: [] }; byN.set(k, x); nights.push(x); } return byN.get(k); };
  for (const h of fut) {
    if (h.local >= 18 || h.local < 6) getN(C.day(h.local >= 18 ? h.t : h.t - 12 * H1)).hrs.push(h);
    const k = lowK(C, h); if (k != null) getN(k).ext.push(h);
  }
  for (const x of days) x.ext = x.hrs.filter(inHigh);
  const fin = (x, day) => {
    if (!x.hrs.length) x.hrs = x.ext;
    const temps = x.ext.map((h) => h.temp).filter((v) => v != null);
    const st = (day ? S.hi : S.lo).find((s) => s.k === x.k);
    // partial: the forecast ends inside it (the first day and night are what is left of them, and are not partial)
    const span = day ? 24 : 12, first = x.k === todayK || (!day && x.k === C.day(now - 12 * H1));
    Object.assign(x, { t0: x.hrs[0].t, t1: x.hrs[x.hrs.length - 1].t + H1, today: x.k === todayK, n: x.hrs.length, partial: !first && x.hrs.length < span },
      summarize(x.hrs, day));
    // no high once today's daytime period is over (as the NWS forecast drops "Today" in the evening); likewise no low
    if (day) { x.hi = temps.length ? Math.max(...temps) : null; x.hiStated = st ? st.v : null; } else { x.lo = temps.length ? Math.min(...temps) : null; x.loStated = st ? st.v : null; }
    delete x.hrs; delete x.ext; return x;
  };
  const out = { v: 1, built: now, tz, versions: versions(src), hours, days: days.map((x) => fin(x, true)), nights: nights.map((x) => fin(x, false)), notes,
    obs: hours.some((h) => h.obs != null) ? { t: src.obs.obs.t, temp: src.obs.obs.temp, station: src.obs.obs.station } : null };
  out.checks = check(out);
  return out;
}

export const inHigh = (h) => h.local >= 7 && h.local < 19;
export const inLow = (h) => h.local >= 19 || h.local < 8;
export const lowK = (C, h) => h.local >= 19 ? C.day(h.t) : h.local < 8 ? C.day(h.t - 12 * H1) : null;

export function versions(src) {
  return { nws: src.fc.grid.updateTime || null, ours: src.ours && src.ours.length ? src.ours[0].t : null,
    days: src.days && src.days.h && src.days.h.length ? src.days.h[0].t : null, obs: src.obs && src.obs.obs ? src.obs.obs.t : null };
}

// ---- the checks (10.4): a list of failures; an empty list means the timeline may be published ------------------------------------------
export function check(T) {
  const bad = [], C = clock(T.tz), eps = 1e-6;
  const fut = T.hours.filter((h) => !h.past);
  for (let i = 1; i < T.hours.length; i++) if (T.hours[i].t - T.hours[i - 1].t !== H1) bad.push(`hour step at ${new Date(T.hours[i].t).toISOString()}`);
  for (const h of T.hours) for (const k of ['temp', 'dpt', 'pop', 'qpf']) if (h[k] != null && !Number.isFinite(h[k])) bad.push(`${k} not a number at ${h.t}`);
  for (const d of T.days) {
    const hrs = fut.filter((h) => C.day(h.t) === d.k), temps = hrs.filter(inHigh).map((h) => h.temp).filter((v) => v != null);
    if (!temps.length !== (d.hi == null)) bad.push(`${d.k}: a high without daytime hours, or none with them`);
    if (temps.some((v) => v > d.hi + eps)) bad.push(`${d.k}: an hour above the high`);
    if (temps.length && Math.abs(Math.max(...temps) - d.hi) > eps) bad.push(`${d.k}: the curve does not reach the high`);
    const mh = Math.max(0, ...hrs.map((h) => h.pop));
    if (d.pop < mh) bad.push(`${d.k}: chance for the day ${d.pop} below the highest hourly chance ${mh}`);
    if (Math.abs(d.qpf - hrs.reduce((s, h) => s + h.qpf, 0)) > 1e-9) bad.push(`${d.k}: amount is not the sum of its hours`);
    if (d.word !== headline(d, true)) bad.push(`${d.k}: words do not match the numbers`);
  }
  for (const n of T.nights) {
    const hrs = fut.filter((h) => (h.local >= 18 || h.local < 6) && C.day(h.local >= 18 ? h.t : h.t - 12 * H1) === n.k);
    const temps = fut.filter((h) => lowK(C, h) === n.k).map((h) => h.temp).filter((v) => v != null);
    if (temps.some((v) => v < n.lo - eps)) bad.push(`night ${n.k}: an hour below the low`);
    if (temps.length && Math.abs(Math.min(...temps) - n.lo) > eps) bad.push(`night ${n.k}: the curve does not reach the low`);
    const mh = Math.max(0, ...hrs.map((h) => h.pop));
    if (n.pop < mh) bad.push(`night ${n.k}: chance ${n.pop} below the highest hourly chance ${mh}`);
  }
  for (const h of T.hours) {
    if (h.word !== headline(h, h.local >= 6 && h.local < 18)) bad.push(`hour ${h.t}: words do not match the numbers`);
    if (h.dpt != null && h.temp != null && h.dpt > h.temp + eps) bad.push(`hour ${h.t}: dew point above temperature`);
    if (h.obs != null && T.obs && Math.abs(h.temp - T.obs.temp) > eps) bad.push('now does not match the station report');
  }
  return bad;
}
