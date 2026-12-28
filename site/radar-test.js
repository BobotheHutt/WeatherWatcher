'use strict';
// /radar-test/ only (pipeline/make_pages.py trial): the real page, live, with the areas the owner is judging (Puerto Rico: the manifest's "trial", and &pic=2 for its words, worker/index.js TRIAL), and buttons to go there.
// Loaded before app.js. To be taken out, with trial(), once the owner has decided.
(() => {
  const real = window.fetch.bind(window);
  window.fetch = async (u, o) => {
    const s = String((u && u.url) || u); if (s.includes('/v1/forecast')) return real(s.replace('&pic=1', '&pic=2'), o); const r = await real(u, o); if (!s.includes('/v1/manifest') || !r.ok) return r;
    const m = await r.json(); m.regions = { ...m.regions, ...m.trial }; return new Response(JSON.stringify(m), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
})();
addEventListener('DOMContentLoaded', () => {
  const b = document.createElement('div'); b.style.cssText = 'position:fixed;left:50%;transform:translateX(-50%);bottom:120px;z-index:60;display:flex;gap:6px;padding:8px;border-radius:12px;background:var(--card);box-shadow:0 2px 14px rgba(0,0,0,.35)';
  for (const [t, c, z] of [['Puerto Rico', [-65.9, 18.1], 7], ['Lower 48', [-96, 38.5], 4], ['All', [-105, 40], 2.6]]) { const x = document.createElement('button'); x.type = 'button'; x.className = 'tbtn'; x.textContent = t; x.onclick = () => { try { map.easeTo({ center: c, zoom: z, duration: 1200 }); } catch (e) {} }; b.append(x); }
  document.body.append(b); if (location.hash !== '#radar') location.hash = '#radar';
  const go = setInterval(() => { try { if (map && S.mapReady && S.meta) { clearInterval(go); map.jumpTo({ center: [-65.9, 18.1], zoom: 7 }); } } catch (e) {} }, 200);
});

// The gatherer's list (pipeline/gather.py): what the forecast needs from outside, how old each piece is, what is missing. On this page only; nothing on the site reads what is gathered yet
addEventListener('DOMContentLoaded', () => {
  const D = 'https://data.weatherwatcher.net/gather/list/', el = (t, c, s) => { const x = document.createElement(t); if (c) x.className = c; if (s != null) x.textContent = s; return x; };
  const css = el('style'); css.textContent = `#gl{position:fixed;left:12px;top:70px;z-index:60;width:340px;max-width:calc(100vw - 24px);max-height:calc(100vh - 230px);overflow:auto;padding:12px 14px;border-radius:12px;background:var(--card);box-shadow:0 2px 14px rgba(0,0,0,.35);font-size:13px;line-height:1.35}
#gl.shut{width:auto}#gl.shut>*:not(.h){display:none}#gl .h{display:flex;justify-content:space-between;gap:14px;font-weight:600;cursor:pointer;background:none;border:0;padding:0;width:100%;color:inherit;font-size:14px;text-align:left}#gl h4{margin:12px 0 4px;font-size:12px;opacity:.7;font-weight:600}
#gl .r{display:grid;grid-template-columns:10px 1fr auto;gap:0 8px;align-items:baseline;padding:2px 0}#gl i{width:8px;height:8px;border-radius:50%;background:#2e9e5b}#gl .late i{background:#d64545}#gl .try i{background:#d99a1c}#gl small{grid-column:2/4;opacity:.7}#gl p{margin:6px 0 0}`;
  const b = el('div', 'shut'); b.id = 'gl'; document.head.append(css); document.body.append(b);
  const ago = (s) => { const m = Math.max(0, Math.round((Date.now() - Date.parse(s)) / 6e4)); return m < 90 ? `${m} min` : m < 2880 ? `${Math.round(m / 6) / 10} h` : `${Math.round(m / 1440)} days`; };
  async function show() {
    const L = await Promise.all(['quick', 'slow'].map((k) => fetch(`${D}${k}.json?t=${Date.now()}`).then((r) => (r.ok ? r.json() : null)).catch(() => null))); const I = Object.assign({}, ...L.map((x) => (x ? x.items : {}))), late = Object.values(I).filter((x) => x.late).length; b.replaceChildren();
    const h = el('button', 'h'); h.type = 'button'; h.append(el('span', '', 'Gathered data'), el('span', '', !Object.keys(I).length ? 'no list yet' : late ? `${late} late` : 'all current')); h.onclick = () => b.classList.toggle('shut'); b.append(h); if (!Object.keys(I).length) return;
    for (const [k, t] of [['saved', 'Saved once on our storage'], ['direct', 'Read directly: where it is now'], ['own', 'Kept by our own jobs']]) {
      b.append(el('h4', '', t));
      for (const x of Object.values(I).filter((q) => q.kind === k)) {
        const r = el('div', 'r' + (x.late ? ' late' : x.trouble || x.filling ? ' try' : '')); r.append(el('i'), el('span', '', x.title), el('span', '', x.newest ? ago(x.newest) : 'none')); const n = [x.filling ? 'still coming in' : '', x.late ? `late: over ${x.limit_h} h${x.since ? `, since ${new Date(x.since).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' })}` : ''}` : '', x.trouble ? `last try: ${x.trouble}` : '', k !== 'own' && x.source ? `from ${x.source}` : '', x.note].filter(Boolean).join('; '); if (n) r.append(el('small', '', n)); b.append(r);
      }
    }
    const R = L.flatMap((x) => (x ? x.rejected : [])); if (R.length) { b.append(el('h4', '', 'Refused by a check, kept aside')); for (const x of R) b.append(el('p', '', `${x.name}: ${x.why} (${x.times} in a row, ${ago(x.time)} ago)`)); }
    const K = await Promise.all([['store', 'Hourly forecast'], ['days', 'Days 1 to 3']].map(([k, t]) => fetch(`${D}check-${k}.json?t=${Date.now()}`).then((r) => (r.ok ? r.json() : [])).catch(() => []).then((l) => l.map((x) => ({ ...x, t }))))), C = K.flat().sort((p, q) => (p.time < q.time ? 1 : -1));
    if (C.length) {
      b.append(el('h4', '', `Made again from gathered data: ${C.filter((x) => x.same).length} of ${C.length} the same as the site showed`));
      for (const x of C.slice(0, 8)) {
        const f = [...new Set(Object.values(x.fields || {}).flatMap(Object.keys))], r = el('div', 'r' + (x.trouble ? ' late' : x.same ? '' : ' try')), i = x.id || ''; r.append(el('i'), el('span', '', `${x.t} of ${i.slice(8, 10)}:${i.slice(10, 12) || '00'} UTC`), el('span', '', x.trouble ? 'not made' : x.same ? 'the same' : 'differs')); const n = [x.trouble || (x.same ? '' : `in ${f.join(', ')}`), x.late && x.late.n ? `${x.late.n} pieces were saved after the site's own was begun` : ''].filter(Boolean).join('; '); if (n) r.append(el('small', '', n)); b.append(r);
      }
    }
    const g = (x, n) => (x ? `${n}: ${ago(x.made)} ago, took ${x.runs[x.runs.length - 1].took_s} s` : `${n}: has not run`); b.append(el('h4', '', 'The gatherer itself'), el('p', '', g(L[0], 'Quick part')), el('p', '', g(L[1], 'Slow part')));
  }
  show(); setInterval(show, 60000);
});
