'use strict';
// /radar-test/ only (pipeline/make_pages.py trial): the real page, live, with the words the owner is judging (light and heavy, hail, thunder as an addition: &pic=2, worker/index.js), and buttons to go to Hawaii and back.
// Loaded before app.js. To be taken out, with trial(), once the owner has decided.
(() => { const real = window.fetch.bind(window); window.fetch = (u, o) => real(typeof u === 'string' && u.includes('/v1/forecast') ? u.replace('&pic=1', '&pic=2') : u, o); })();
addEventListener('DOMContentLoaded', () => {
  const b = document.createElement('div'); b.style.cssText = 'position:fixed;left:50%;transform:translateX(-50%);bottom:120px;z-index:60;display:flex;gap:6px;padding:8px;border-radius:12px;background:var(--card);box-shadow:0 2px 14px rgba(0,0,0,.35)';
  for (const [t, c, z] of [['Hawaii', [-157.3, 20.7], 6.4], ['Lower 48', [-96, 38.5], 4], ['Both', [-122, 32], 3.1]]) { const x = document.createElement('button'); x.type = 'button'; x.className = 'tbtn'; x.textContent = t; x.onclick = () => { try { map.easeTo({ center: c, zoom: z, duration: 1200 }); } catch (e) {} }; b.append(x); }
  document.body.append(b); if (location.hash !== '#radar') location.hash = '#radar';
  const go = setInterval(() => { try { if (map && S.mapReady && S.meta) { clearInterval(go); map.jumpTo({ center: [-157.3, 20.7], zoom: 6.4 }); } } catch (e) {} }, 200);
});
