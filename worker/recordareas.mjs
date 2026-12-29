// What the site shows in Alaska, Hawaii and Puerto Rico, kept four times a day for scoring (pipeline/score_areas.py; docs/RESEARCH.md section 82): at every station and rain gauge there, the forecast as the Worker builds it for a visitor from the live data, and beside it the NBM's own.
//
//     node worker/recordareas.mjs OUT.json
//
// -> {issue, places: [{a: area, s: id, t0: the hour in progress, p: 49 hours' chance, pb: the NBM's, t: 49 hours' temperature (deg F; airports alone), tb: the NBM's, d: [[start, end, night 0/1, chance, the NBM's], ...]}]}; times in hours since 1970 UTC
import fs from 'node:fs';
const mem = new Map(), files = new Map(), real = globalThis.fetch; globalThis.caches = { default: { match: async (r) => { const v = mem.get(r.url); return v ? new Response(v) : undefined; }, put: async (r, x) => { mem.set(r.url, await x.text()); } } };
const load = async (u) => { for (let k = 0; ; k++) try { const r = await real(u, { signal: AbortSignal.timeout(30e3) }); return { s: r.status, b: new Uint8Array(await r.arrayBuffer()) }; } catch (e) { if (k > 2) throw e; } };
// the areas' own files whole, once, and cut here; the store's (hundreds of MB) by the pieces the Worker asks for
globalThis.fetch = async (u, o = {}) => {
  u = String(u); const g = o.headers && o.headers.Range; if (g && !u.includes('/region/')) { for (let k = 0; ; k++) try { return await real(u, { headers: o.headers, signal: AbortSignal.timeout(30e3) }); } catch (e) { if (k > 2) throw e; } }
  if (!files.has(u)) files.set(u, load(u)); const { s, b } = await files.get(u); if (!g || s !== 200) return new Response(b, { status: s }); const [a, z] = g.slice(6).split('-').map(Number); return new Response(b.subarray(a, z + 1), { status: 206 });
};
const W = await import('./index.js'), { build } = await import('./timeline.js'), DATA = 'https://data.weatherwatcher.net', H1 = 3600e3, ctx = { waitUntil() {} }, get = async (p) => { const r = await fetch(`${DATA}/${p}`); if (!r.ok) throw new Error(`${p}: ${r.status}`); return r.json(); };
const M = await get(`manifest/latest.json?t=${Date.now()}`), P = M.parts, TZ = { alaska: 'America/Anchorage', hawaii: 'Pacific/Honolulu', puertorico: 'America/Puerto_Rico' }, L = [], now = Date.now(), bad = [];
for (const a of Object.keys(TZ)) {
  if (!P[a]) { console.log(a, 'has no map'); continue; } const seen = new Set();
  if (P[a].now) { const n = await get(P[a].now.path); n.id.forEach((s, i) => { seen.add(s); L.push({ a, s, lat: n.lat[i], lon: n.lon[i], elev: n.elev[i], air: /^(P[AFHO]|T[IJ])/.test(s) && s.length === 4 }); }); }
  if (a !== 'alaska') for (const [s, [lon, lat]] of Object.entries((await get(`radar/region/${a}/gauges.json`)).st)) if (!seen.has(s)) L.push({ a, s, lat, lon, elev: null, air: false });
}
const places = []; let q = 0, held = 0;
await Promise.all(Array.from({ length: 8 }, async () => {
  while (q < L.length) {
    const { a, s, lat, lon, elev, air } = L[q++], la = +lat.toFixed(4), lo = +lon.toFixed(4);
    try {
      const store = await W.storePart(la, lo, P.store, ctx); if (!store) continue; const raw = new Map(store.hours.map((h) => [h.t, h])), base = { ...store, area: null, hours: store.hours.map((h) => ({ ...h })) };
      const radar = await W.radarOf(la, lo, P, ctx, true).catch(() => null), F = await W.areaFile(la, lo, P, now, ctx).catch(() => null), est = elev == null ? null : W.areaNow(F, la, lo, elev, now), outer = await W.outerPart(la, lo, elev, P, now, ctx).catch(() => null);
      const fc = () => ({ tz: TZ[a], periods: [], rel: null, grid: { elevation: elev } }), T = build({ fc: fc(), store, radar, est, outer, obs: null, lat: la, lon: lo, words: true, follows: true }, now), B = build({ fc: fc(), store: base, radar: null, est: null, outer: null, obs: null, lat: la, lon: lo, words: true }, now);
      if (T.checks.length) { held++; if (bad.length < 3) bad.push(`${s}: ${T.checks[0]}`); continue; }
      const t0 = Math.floor(now / H1) * H1, of = (X) => new Map(X.hours.map((h) => [h.t, h])), x = of(T), y = of(B), row = (f) => Array.from({ length: 49 }, (_, k) => f(t0 + k * H1) ?? null), r1 = (v) => v == null ? null : Math.round(v * 10) / 10;
      const d = []; for (const [n, X, Y] of [[0, T.days, B.days], [1, T.nights, B.nights]]) X.slice(0, 6).forEach((e) => { const b = Y.find((z) => z.k === e.k); if (e.pop != null && b && b.pop != null && !e.partial) d.push([e.t0 / H1, e.t1 / H1, n, e.pop, b.pop]); });
      places.push({ a, s, t0: t0 / H1, p: row((t) => x.get(t)?.popHour ?? x.get(t)?.pop), pb: row((t) => y.get(t)?.popHour ?? y.get(t)?.pop), ...(air ? { t: row((t) => r1(x.get(t)?.temp)), tb: row((t) => r1(raw.get(t)?.temp)) } : {}), d });
    } catch (e) { if (bad.length < 3) bad.push(`${s}: ${e}`); held++; }
  }
}));
const n = (a) => places.filter((x) => x.a === a).length; console.log(`shown at ${new Date(now).toISOString()}: Alaska ${n('alaska')}, Hawaii ${n('hawaii')}, Puerto Rico ${n('puertorico')}; not built ${held}`, bad.join(' | '));
if (places.length < 100) throw new Error('only ' + places.length + ' places'); fs.writeFileSync(process.argv[2], JSON.stringify({ issue: new Date(now).toISOString(), manifest: M.id, places }));
