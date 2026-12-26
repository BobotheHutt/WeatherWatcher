'use strict';
// /radar-test/ only (pipeline/make_pages.py trial): the real page with the radar code that also draws Hawaii (radar-field-next.js), on one moment, December 25 2026 at 15:58 UTC: the lower 48 and Hawaii of that time.
// Loaded before app.js; the files are in the bucket under test/region/1/. To be taken out, with trial() and radar-field-next.js, once the owner has decided.
(() => {
  const B = 'https://data.weatherwatcher.net/test/region/1/', real = window.fetch.bind(window), empty = () => Promise.resolve(new Response('{"type":"FeatureCollection","features":[]}', { headers: { 'Content-Type': 'application/json' } }));
  window.fetch = (u, o) => { const s = String((u && u.url) || u); return /\/v1\/manifest/.test(s) ? real(B + 'meta.json') : /\/v1\/alerts/.test(s) ? empty() : real(u, o); };
  addEventListener('DOMContentLoaded', () => {
    const b = document.createElement('div'); b.style.cssText = 'position:fixed;left:50%;transform:translateX(-50%);bottom:120px;z-index:60;display:flex;gap:6px;padding:8px;border-radius:12px;background:var(--card);box-shadow:0 2px 14px rgba(0,0,0,.35)';
    for (const [t, c, z] of [['Hawaii', [-157.3, 20.7], 6.4], ['Lower 48', [-96, 38.5], 4], ['Both', [-122, 32], 3.1]]) { const x = document.createElement('button'); x.type = 'button'; x.className = 'tbtn'; x.textContent = t; x.onclick = () => { try { map.easeTo({ center: c, zoom: z, duration: 1200 }); } catch (e) {} }; b.append(x); }
    document.body.append(b); if (location.hash !== '#radar') location.hash = '#radar'; let first = true;
    setInterval(() => { const q = document.getElementById('sub'); if (q) q.textContent = ''; try { if (first && map && S.mapReady && S.meta) { first = false; map.jumpTo({ center: [-157.3, 20.7], zoom: 6.4 }); } } catch (e) {} }, 200);
  });
})();
