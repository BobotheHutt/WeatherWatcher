'use strict';
// /radar-test/ only (pipeline/make_pages.py trial): the real page with two past radar runs in place of the live one, each made twice, with the motion of the map after 2 hours as it is live and as proposed
// (docs/RESEARCH.md section 58). Loaded before app.js. The files are in the bucket under test/motion/. To be taken out, with trial(), once the owner has decided.
(() => {
  const K = 'ww.rt', C = Object.assign({ storm: 'summer', motion: 'new' }, JSON.parse(sessionStorage.getItem(K) || '{}')), real = window.fetch.bind(window);
  window.fetch = (u, o) => {
    const s = String((u && u.url) || u); if (/\/v1\/manifest/.test(s)) return real(`https://data.weatherwatcher.net/test/motion/1/${C.storm}-${C.motion}/meta.json`);
    if (/\/v1\/alerts/.test(s)) return Promise.resolve(new Response('{"type":"FeatureCollection","features":[]}', { headers: { 'Content-Type': 'application/json' } })); return real(u, o);
  };
  const go = (k, v) => { if (C[k] === v) return; const keep = { ...C, [k]: v }; try { const c = map.getCenter(); keep.at = [c.lng, c.lat, map.getZoom()]; if (k === 'motion') { keep.T = S.T; keep.on = S.playing; } } catch (e) {} sessionStorage.setItem(K, JSON.stringify(keep)); location.reload(); };
  addEventListener('DOMContentLoaded', () => {
    const b = document.createElement('div'); b.setAttribute('role', 'group'); b.style.cssText = 'position:fixed;left:50%;transform:translateX(-50%);bottom:120px;z-index:60;display:flex;flex-wrap:wrap;gap:6px;justify-content:center;max-width:94vw;padding:8px;border-radius:12px;background:var(--card);color:var(--text);box-shadow:0 2px 14px rgba(0,0,0,.35);font-size:14px';
    for (const [k, v, t] of [['motion', 'now', 'Motion as it is live'], ['motion', 'new', 'New motion'], ['storm', 'summer', 'Storms of August 22'], ['storm', 'winter', 'December 25, morning']]) { const x = document.createElement('button'); x.type = 'button'; x.className = 'tbtn'; x.setAttribute('aria-pressed', String(C[k] === v)); x.textContent = t; if (C[k] === v) x.style.cssText = 'background:#0b6bcb;border-color:#0b6bcb;color:#fff;font-weight:600'; x.onclick = () => go(k, v); b.append(x); }
    document.body.append(b); if (location.hash !== '#radar') location.hash = '#radar';
    let left = !!C.at; const t0 = performance.now(), wait = setInterval(() => {      // the same place, moment and playing as before the switch
      const sub = document.getElementById('sub'); if (sub) sub.textContent = ''; if (!left) return; if (performance.now() - t0 > 20000) { left = false; return; }
      try { if (!map || !S.mapReady || !S.meta || !VR.can()) return; map.jumpTo({ center: C.at.slice(0, 2), zoom: C.at[2] }); if (Number.isFinite(C.T)) { S.T = C.T; if (C.on === false) setPlaying(false); showFrame(); } left = false; } catch (e) {}
    }, 200);
  });
})();
