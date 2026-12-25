'use strict';
// Test page: one saved hour of satellite clouds, as the site shows it today (four images faded in place) and with the clouds moved along their motion between the images (research/cloud_motion)
{
const $ = (id) => document.getElementById(id), clamp = (x, a, b) => Math.max(a, Math.min(b, x)), base = $('base'), top_ = $('top'), cv = $('gl'), bx = base.getContext('2d'), tx = top_.getContext('2d'), gl = cv.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, powerPreference: 'high-performance' });
const DATA = 'https://data.weatherwatcher.net/test/clouds/1/', PHONE = matchMedia('(pointer: coarse)').matches, my = (a) => (1 - Math.log(Math.tan(Math.PI / 4 + a * Math.PI / 360)) / Math.PI) / 2, cam = { x: 0.2292, y: 0.378, z: 3.9 };
let I = null, MAP = null, moved = true, dirty = true, ready = false, playing = false, speed = 1, T = 0, hold = 0, now_ = true, box = null, P0 = null, IMG = null, MOV = null; const say = (m) => { $('wait').textContent = m; $('wait').hidden = !m; }, scale = () => 512 * 2 ** cam.z, size = () => [cv.clientWidth, cv.clientHeight];
const VS = '#version 300 es\nout vec2 v; void main() { v = vec2(gl_VertexID & 1, gl_VertexID >> 1); gl_Position = vec4(v * 2.0 - 1.0, 0.0, 1.0); }';
const FS = `#version 300 es
precision highp float; precision highp sampler2DArray; in vec2 v; out vec4 o; uniform sampler2DArray u_s, u_m; uniform vec4 u_v, u_w; uniform vec2 u_px; uniform float u_i, u_n, u_f, u_new, u_dim, u_fine;
vec2 s(vec2 p, float k) { float h = u_px.y * 0.5, y = clamp(p.y, u_px.y, 1.0 - u_px.y) * 0.5; return vec2(texture(u_s, vec3(p.x, y, k)).r, texture(u_s, vec3(p.x, y + 0.5, k)).r); }
vec2 at(vec2 p, vec2 m) { return mix(s(p - u_f * m, u_i), s(p + (1.0 - u_f) * m, u_i + 1.0), u_f); }        // both neighbors moved along the motion to the moment, and mixed
void main() {
  vec2 p = u_v.xy + vec2(v.x, 1.0 - v.y) * u_v.zw; if (p.x < 0.0 || p.y < 0.0 || p.x > 1.0 || p.y > 1.0) { o = vec4(0.0); return; } vec2 q;
  if (u_new > 0.5) {
    vec2 m = texture(u_m, vec3(p, u_i)).rg, d = u_px * 1.2; q = at(p, m); float k = 0.5 * sqrt(max(4.0 * u_f * (1.0 - u_f), 0.0)) * u_fine;        // the detail lost between the images given back, so the loop does not pulse
    if (k > 0.01) q = clamp(q + k * (q - 0.25 * (at(p + d, m) + at(p - d, m) + at(p + vec2(d.x, -d.y), m) + at(p + vec2(-d.x, d.y), m))), 0.0, 1.0);
  } else q = u_w.x * s(p, max(u_i - 1.0, 0.0)) + u_w.y * s(p, u_i) + u_w.z * s(p, u_i + 1.0) + u_w.w * s(p, min(u_i + 2.0, u_n));
  float a = q.x * mix(0.55, 0.95, q.y); vec3 c = vec3(mix(0.70, 1.0, q.y), mix(0.72, 1.0, q.y), mix(0.75, 1.0, q.y)); o = vec4(c * a + vec3(0.10, 0.13, 0.18) * u_dim * (1.0 - a), a + (1.0 - a) * u_dim); }`;
function setup() {
  const sh = (t, s) => { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(x)); return x; }, p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(p); P0 = { p, u: new Proxy({}, { get: (o, n) => (n in o ? o[n] : (o[n] = gl.getUniformLocation(p, n))) }) };
  const n = I.t.length, [w, h] = I.size.map((x) => (PHONE ? x >> 1 : x)), A = gl.TEXTURE_2D_ARRAY, tex = (mip) => { const t = gl.createTexture(); gl.bindTexture(A, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, mip ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(A, k, v); return t; };
  IMG = tex(true); gl.texStorage3D(A, 6, gl.R8, w, h * 2, n); MOV = tex(false); gl.texStorage3D(A, 1, gl.RG16F, ...I.grid, n - 1);
}
function draw() {
  const d = PHONE ? 1 : Math.min(devicePixelRatio || 1, 2), [w, h] = size().map((x) => Math.max(16, Math.round(x * d))); if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; } let i = 0; while (i < I.t.length - 2 && T >= I.t[i + 1]) i++; const f = clamp((T - I.t[i]) / (I.t[i + 1] - I.t[i]), 0, 1), [cw, ch] = size(), s = scale(), bw = box[2] - box[0], bh = box[3] - box[1], u = P0.u, V = [(cam.x - cw / 2 / s - box[0]) / bw, (cam.y - ch / 2 / s - box[1]) / bh, cw / s / bw, ch / s / bh];
  gl.viewport(0, 0, w, h); gl.useProgram(P0.p); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D_ARRAY, IMG); gl.uniform1i(u.u_s, 0); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D_ARRAY, MOV); gl.uniform1i(u.u_m, 1); gl.uniform4f(u.u_v, ...V); gl.uniform4f(u.u_w, (1 - f) ** 3 / 6, (3 * f ** 3 - 6 * f * f + 4) / 6, (-3 * f ** 3 + 3 * f * f + 3 * f + 1) / 6, f ** 3 / 6);
  gl.uniform2f(u.u_px, 1 / I.size[0], 1 / I.size[1]); gl.uniform1f(u.u_i, i); gl.uniform1f(u.u_n, I.t.length - 1); gl.uniform1f(u.u_f, f); gl.uniform1f(u.u_new, now_ ? 1 : 0); gl.uniform1f(u.u_dim, 0.15); gl.uniform1f(u.u_fine, clamp(2 - V[2] * I.size[0] / w, 0, 1)); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
}
async function load() {
  const get = async (f) => { const r = await fetch(DATA + f); if (!r.ok) throw new Error('The clouds did not load (' + r.status + ').'); return r; }; I = await (await get('index.json')).json(); const b = I.bounds; box = [(b.west + 180) / 360, my(b.north), (b.east + 180) / 360, my(b.south)]; setup(); let have = 0; const n = I.t.length, A = gl.TEXTURE_2D_ARRAY;
  Object.assign($('time'), { min: I.t[0], max: 0, value: 0 }); $('run').textContent = `One saved hour: ${new Date(I.issued).toLocaleString([], { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}`; gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
  const mo = get('motion.bin').then((r) => r.arrayBuffer()).then(async (u) => { const [w, h] = I.grid, c = w * h; for (let k = 0; k < n - 1; k++) { const [o, l] = I.motion[k], y = new Uint8Array(await new Response(new Blob([u.slice(o, o + l)]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer()), H = y.length / 2, f = new Float32Array(H); for (let g = 0; g < 2; g++) { let a = 0, up = 0; for (let i = 0; i < c; i++) { const j = g * c + i, q = (y[j] | y[H + j] << 8) << 16 >> 16; if (i % w) a += q; else { up += q; a = up; } f[i * 2 + g] = a / 16 / I.size[g]; } } gl.bindTexture(A, MOV); gl.texSubImage3D(A, 0, 0, 0, k, w, h, 1, gl.RG, gl.FLOAT, f); } });
  let next = 0; const one = async () => { while (next < n) { const k = next++, x = await createImageBitmap(await (await get((PHONE ? 'm' : 'r') + k + '.webp')).blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }); gl.bindTexture(A, IMG); gl.texSubImage3D(A, 0, 0, 0, k, x.width, x.height, 1, gl.RED, gl.UNSIGNED_BYTE, x); x.close(); say(`Loading the loop: ${Math.round(100 * ++have / n)}%`); } }; await Promise.all([one(), one(), one(), mo]); gl.bindTexture(A, IMG); gl.generateMipmap(A); ready = true; say(''); T = I.t[0]; play(!matchMedia('(prefers-reduced-motion: reduce)').matches);
}
// ---- the map under and over the radar (its own, since the page can load nothing from elsewhere)
function lines(L) { const p = new Path2D(); let b = [1, 1, 0, 0]; for (const l of L) { let x = l[0], y = l[1]; p.moveTo(x, y); for (let i = 2; i < l.length; i += 2) { x += l[i]; y += l[i + 1]; p.lineTo(x, y); } b = [Math.min(b[0], x / 1e6), Math.min(b[1], y / 1e6), Math.max(b[2], x / 1e6), Math.max(b[3], y / 1e6)]; } return { p, b }; }
function fit(c, x) { const d = Math.min(devicePixelRatio || 1, 2), [w, h] = size(), W = Math.round(w * d), H = Math.round(h * d); if (c.width !== W || c.height !== H) { c.width = W; c.height = H; } x.setTransform(1, 0, 0, 1, 0, 0); return [d, w, h]; }
function world(x, d, w, h) { const s = scale() * d; x.setTransform(s / 1e6, 0, 0, s / 1e6, w * d / 2 - cam.x * s, h * d / 2 - cam.y * s); return 1e6 / s; }
function drawMap() {
  let [d, w, h] = fit(base, bx); bx.fillStyle = '#1a2a40'; bx.fillRect(0, 0, base.width, base.height); if (!MAP) return; let px = world(bx, d, w, h) * d; bx.fillStyle = '#101317'; bx.fill(MAP.near.p, 'evenodd'); bx.fillStyle = '#14181d'; bx.fill(MAP.land.p, 'evenodd');
  const s = scale(), box = [cam.x - w / 2 / s, cam.y - h / 2 / s, cam.x + w / 2 / s, cam.y + h / 2 / s], see = (b) => b[0] < box[2] && b[2] > box[0] && b[1] < box[3] && b[3] > box[1];
  if (cam.z > 5.6) { bx.strokeStyle = `rgba(120,138,158,${0.30 * clamp((cam.z - 5.6) / 1.2, 0, 1)})`; bx.lineWidth = 0.8 * px; for (const c of MAP.counties) if (see(c.b)) bx.stroke(c.p); }
  [d, w, h] = fit(top_, tx); tx.clearRect(0, 0, top_.width, top_.height); px = world(tx, d, w, h) * d; tx.lineJoin = 'round'; tx.strokeStyle = 'rgba(170,186,204,.55)'; tx.lineWidth = 1 * px; tx.stroke(MAP.states.p); tx.stroke(MAP.land.p); tx.strokeStyle = 'rgba(150,166,184,.35)'; tx.stroke(MAP.near.p);
  tx.setTransform(d, 0, 0, d, 0, 0); tx.textAlign = 'center'; tx.textBaseline = 'middle'; tx.lineJoin = 'round'; const used = [], least = 420 / 2 ** (1.55 * (cam.z - 3.9)); let n = 0;
  for (const c of MAP.cities) { if (c[3] < least || n > 60) break; const x = (c[1] / 1e6 - cam.x) * s + w / 2, y = (c[2] / 1e6 - cam.y) * s + h / 2; if (x < -40 || y < -20 || x > w + 40 || y > h + 20) continue; const big = c[3] > 600; tx.font = `${big ? 600 : 500} ${big ? 14 : 13}px system-ui, sans-serif`; const q = c[4] || (c[4] = tx.measureText(c[0]).width / 2 + 7), r = [x - q, y - 11, x + q, y + 11]; if (used.some((u) => u[0] < r[2] && u[2] > r[0] && u[1] < r[3] && u[3] > r[1])) continue; used.push(r); n++; tx.lineWidth = 3.5; tx.strokeStyle = 'rgba(8,12,17,.9)'; tx.strokeText(c[0], x, y); tx.fillStyle = '#eef3f8'; tx.fillText(c[0], x, y); }
}

// ---- time
let lastMin = null, before = performance.now(); const gaps = [];
function labels() { const m = Math.round(T); if (m !== lastMin) { lastMin = m; $('clock').firstElementChild.textContent = new Date(Date.parse(I.issued) + m * 60e3).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); $('clock').lastElementChild.textContent = m ? `${-m} min before` : 'Newest image'; } if (document.activeElement !== $('time') || playing) $('time').value = T; }
function tick(now) {
  requestAnimationFrame(tick); const dt = now - before; before = now; const glide = move(dt); if (moved) { moved = false; dirty = true; drawMap(); } if (!ready) return;
  if (playing) { gaps.push(dt); if (gaps.length > 180) gaps.shift(); if (gaps.length % 30 === 0) { const g = [...gaps].sort((a, b) => a - b); $('perf').innerHTML = `<b>${Math.round(1000 / g[g.length >> 1])}</b> pictures a second`; } const s = Math.min(dt, 250); if (hold > 0) { hold -= s; if (hold <= 0) T = I.t[0]; } else { T = Math.min(0, T + s * 0.01 * speed); if (T >= 0) hold = 1200; } } if (playing || dirty || glide) { dirty = false; draw(); labels(); }
}
function play(on) { playing = on; $('play').innerHTML = on ? '&#10074;&#10074;' : '&#9654;'; $('play').setAttribute('aria-label', on ? 'Pause' : 'Play'); gaps.length = 0; dirty = true; }

// ---- moving the map: drag (it glides on), pinch, wheel
const P = new Map(); let vx = 0, vy = 0, zTo = null, zAt = null, tap = null;
function zoomAt(x, y, z) { const [w, h] = size(), s0 = scale(), wx = cam.x + (x - w / 2) / s0, wy = cam.y + (y - h / 2) / s0; cam.z = clamp(z, 2.6, 10.5); const s = scale(); cam.x = wx - (x - w / 2) / s; cam.y = wy - (y - h / 2) / s; edge(); }
function edge() { cam.x = clamp(cam.x, 0.12, 0.35); cam.y = clamp(cam.y, 0.30, 0.46); moved = true; }
function move(dt) { let on = false; if (zTo != null) { const d = zTo - cam.z; zoomAt(zAt[0], zAt[1], Math.abs(d) < 0.003 ? zTo : cam.z + d * (1 - Math.exp(-dt / 70))); if (Math.abs(d) < 0.003) zTo = null; on = true; } if (!P.size && (Math.abs(vx) > 0.01 || Math.abs(vy) > 0.01)) { const s = scale(); cam.x -= vx * dt / s; cam.y -= vy * dt / s; const k = Math.exp(-dt / 260); vx *= k; vy *= k; edge(); on = true; } return on; }
const map = $('map');
map.addEventListener('pointerdown', (e) => { map.setPointerCapture(e.pointerId); P.set(e.pointerId, [e.clientX, e.clientY, e.timeStamp]); vx = vy = 0; zTo = null; tap = P.size === 1 ? [e.clientX, e.clientY, e.timeStamp] : null; });
map.addEventListener('pointermove', (e) => { const q = P.get(e.pointerId); if (!q) return; const all = [...P.values()], s = scale(), other = all.find((x) => x !== q); if (tap && Math.hypot(e.clientX - tap[0], e.clientY - tap[1]) > 7) tap = null;
  if (other) { const a = Math.hypot(q[0] - other[0], q[1] - other[1]), b = Math.hypot(e.clientX - other[0], e.clientY - other[1]); cam.x -= (e.clientX - q[0]) / 2 / s; cam.y -= (e.clientY - q[1]) / 2 / s; if (a > 5 && b > 5) zoomAt((e.clientX + other[0]) / 2, (e.clientY + other[1]) / 2, cam.z + Math.log2(b / a)); }
  else { const dt = Math.max(1, e.timeStamp - q[2]), k = 0.6; vx = vx * (1 - k) + (e.clientX - q[0]) / dt * k; vy = vy * (1 - k) + (e.clientY - q[1]) / dt * k; cam.x -= (e.clientX - q[0]) / s; cam.y -= (e.clientY - q[1]) / s; }
  q[0] = e.clientX; q[1] = e.clientY; q[2] = e.timeStamp; edge(); });
const lift = (e) => { const q = P.get(e.pointerId); if (!q) return; P.delete(e.pointerId); if (P.size || e.timeStamp - q[2] > 60) vx = vy = 0; tap = null; };
map.addEventListener('pointerup', lift); map.addEventListener('pointercancel', lift);
map.addEventListener('wheel', (e) => { e.preventDefault(); zAt = [e.clientX, e.clientY]; zTo = clamp((zTo ?? cam.z) - e.deltaY * (e.deltaMode ? 0.05 : 0.0022), 2.6, 10.5); }, { passive: false });
const step = (d) => { const [w, h] = size(); zAt = [w / 2, h / 2]; zTo = clamp((zTo ?? cam.z) + d, 2.6, 10.5); }; $('in').onclick = () => step(1); $('out').onclick = () => step(-1);
const home = () => { const [w, h] = size(); cam.x = 0.2292; cam.z = clamp(Math.log2(Math.min(w / 0.172, (h - 130) / 0.108) / 512), 2.6, 5); cam.y = 0.3795 + 55 / scale(); zTo = null; vx = vy = 0; moved = true; }; $('us').onclick = home;
$('play').onclick = () => play(!playing); $('speed').onclick = () => { speed = speed % 4 + 1; $('speed').textContent = speed + '\u00d7'; }; $('time').oninput = () => { if (playing) play(false); hold = 0; T = +$('time').value; dirty = true; };
$('old').onclick = $('new').onclick = (e) => { now_ = e.target.id === 'new'; $('old').setAttribute('aria-pressed', !now_); $('new').setAttribute('aria-pressed', now_); gaps.length = 0; dirty = true; }; addEventListener('resize', () => { moved = true; });
window.TEST = { set(t, n) { T = t; now_ = n; draw(); }, cam, ready: () => ready, gl, go() { moved = true; } };
(async () => { if (!gl) throw new Error('This browser cannot draw the clouds (it needs WebGL 2).'); home(); requestAnimationFrame(tick); fetch(DATA + 'base.json').then((r) => r.json()).then((m) => { MAP = { near: lines(m.near), land: lines(m.land), states: lines(m.states), counties: Object.values(m.counties).map(lines), cities: m.cities }; moved = true; }).catch(console.error); await load(); })().catch((e) => { console.error(e); say(e.message); });
}
