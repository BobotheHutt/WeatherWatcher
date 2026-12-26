'use strict';
// /radar-test/ only (pipeline/make_pages.py trial): the real page, live, with the areas the owner is judging (Alaska: the manifest's "trial", and &pic=2 for its words, worker/index.js TRIAL), and buttons to go there.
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
  for (const [t, c, z] of [['Alaska', [-151, 62.5], 3.6], ['Lower 48', [-96, 38.5], 4], ['All', [-125, 48], 2.4]]) { const x = document.createElement('button'); x.type = 'button'; x.className = 'tbtn'; x.textContent = t; x.onclick = () => { try { map.easeTo({ center: c, zoom: z, duration: 1200 }); } catch (e) {} }; b.append(x); }
  VR.parts.push('alaska'); document.body.append(b); if (location.hash !== '#radar') location.hash = '#radar';
  const go = setInterval(() => { try { if (map && S.mapReady && S.meta) { clearInterval(go); map.jumpTo({ center: [-151, 62.5], zoom: 3.6 }); } } catch (e) {} }, 200);
});
