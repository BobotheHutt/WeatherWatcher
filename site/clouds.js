'use strict';
// The satellite hour of the map's Clouds layer (site/app.js calls CL; loaded before it). Every image of the hour is on the graphics chip before it is needed, and a moment between two images is both of them moved
// along the clouds' motion (pipeline/cloudmotion.py) to that moment and mixed, so that clouds drift; the detail that is lost in between is given back, so that the loop does not pulse (research/cloud_motion).
// Two sizes: the whole country, and one for closer, which is loaded when the map is zoomed in and takes over once all of the hour is there (a smaller one on phones).
// One engine for each piece of the map: the lower 48 (CL), and Alaska and Hawaii (app.js cloudAreas), each with its own images. env: frames() of the loop, rect() of the images, store(): the cloud cover's entry, mid: the longitude of its middle, close: the zoom from which the closer size is drawn,
// room: how many images it holds, arrived(): all of the hour is here, cut(): what another piece shows (a rectangle in this one's own measure, 0 to 1), area: no pictures on the store's own grid, only the one sheet with a tile an hour
const makeClouds = (env) => {
const clamp = (x, a, b) => Math.max(a, Math.min(b, x)), PHONE = matchMedia('(pointer: coarse)').matches, CLOSE = env.close, ROOM = env.room, OPEN = 2, STRIP = 512;
let G = null, S_ = null, list = [], busy = 0, close = 0, before = 0, told = false; const up = [], NONE = 'none';
// one size of the hour: the layer of each image in its texture; an image no longer in the hour gives its layer to a new one
class Size {
  constructor(lv, w, h) { Object.assign(this, { lv, w, h, at: new Map(), loading: new Map(), bad: new Map(), tex: null }); }
  layer() { const used = new Set([...this.at.values(), ...this.loading.values()]); for (let k = 0; k < ROOM; k++) if (!used.has(k)) return k; for (const [n, k] of this.at) if (!list.some((f) => f.name === n)) { this.at.delete(n); return k; } return -1; }
}
let far = null, fine = null, moves = new Map(), movesLoading = new Map();
const zoomed = () => !!map && map.getZoom() >= CLOSE;
const get = async (f) => { const r = await fetch(`${DATA}/${S_.base}${f}`, { signal: AbortSignal.timeout(60e3) }); if (!r.ok) throw new Error('satellite ' + r.status); return r; };
function sync(sat) {           // the images of the hour as the page's data version lists them
  S_ = sat; list = sat ? sat.frames : []; if (!sat || !sat.levels) return; const lv = PHONE && sat.levels.m ? 'm' : 'r', same = (z, l) => z && z.lv === l && z.w === sat.levels[l].width && z.h === sat.levels[l].height;
  if (!same(far, 'n')) { drop(far); far = new Size('n', sat.levels.n.width, sat.levels.n.height); } if (!same(fine, lv)) { drop(fine); fine = new Size(lv, sat.levels[lv].width, sat.levels[lv].height); close = 0; } told = false; load();
}
const drop = (z) => { if (z && z.tex && G) G.gl.deleteTexture(z.tex); };
function load() {              // what is still missing, the nearest to the moment shown first: the whole country's, the motion, then the closer ones when they are seen
  if (!S_ || !far || document.hidden) return; const now = performance.now(), T = (S.T || 0) + Date.parse(S.meta.issued) / 60e3, order = list.map((f) => [Math.abs(Date.parse(f.time) / 60e3 - T), f]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
  if (S_.motion) for (const f of order) if (f.motion && !moves.has(f.motion) && !movesLoading.has(f.motion)) { const m = S_.motion; movesLoading.set(f.motion, 1); get(f.motion).then((r) => r.body.pipeThrough(new DecompressionStream('deflate'))).then((b) => new Response(b).arrayBuffer()).then((b) => field(new Uint8Array(b), m)).catch(() => null).then((v) => { moves.set(f.motion, v ? { v, grid: m.grid, layer: -1 } : NONE); movesLoading.delete(f.motion); if (!v) setTimeout(() => moves.delete(f.motion), 20e3); for (const k of moves.keys()) if (!list.some((x) => x.motion === k)) moves.delete(k); again(); }); }
  for (const z of zoomed() ? [far, fine] : [far]) for (const f of order) {
    if (busy >= OPEN + (z === far ? 2 : 0)) return; if (z.at.has(f.name) || z.loading.has(f.name) || now < (z.bad.get(f.name) || 0)) continue; const k = z.layer(); if (k < 0) return; z.loading.set(f.name, k); busy++;
    image(z, f.name, k).catch(() => { z.bad.set(f.name, performance.now() + 5000); setTimeout(load, 5100); }).finally(() => { z.loading.delete(f.name); busy--; load(); again(); });
  }
}
async function image(z, name, k) {       // opened off the page's own thread, and put on the graphics chip a strip a picture
  const b = await createImageBitmap(await (await get(`${name}-${z.lv}.webp`)).blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }), o = [];
  for (let y = 0; y < b.height; y += STRIP) { const h = Math.min(STRIP, b.height - y); o.push([y, h, await createImageBitmap(b, 0, y, b.width, h, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })]); } const w = b.width; b.close();
  await new Promise((ok) => { o.forEach(([y, h, c], i) => up.push((gl) => { gl.bindTexture(gl.TEXTURE_2D_ARRAY, texture(z)); gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, y, k, w, h, 1, gl.RED, gl.UNSIGNED_BYTE, c); c.close(); if (i === o.length - 1) { z.at.set(name, k); ok(); } })); again(); });
}
function field(y, m) {         // steps from the cell before (the first of a row: from the row above) -> the share of the image's width and height from the earlier image to the later
  const [w, h] = m.grid, c = w * h, H = y.length / 2, f = new Float32Array(H); if (H !== 2 * c) throw new Error('motion'); const full = [S_.levels.r.width, S_.levels.r.height];
  for (let g = 0; g < 2; g++) { let a = 0, u = 0; for (let i = 0; i < c; i++) { const j = g * c + i, q = (y[j] | y[H + j] << 8) << 16 >> 16; if (i % w) a += q; else { u += q; a = u; } f[i * 2 + g] = a / m.scale / full[g]; } } return f;
}
let timer = 0, lastCover = null, lean = false, pace = 16.7, painted = 0, count = 0; const again = () => { if (!timer) timer = setTimeout(() => { timer = 0; if (!map || S.layer !== 'clouds') return; if (!told && list.length && list.every((f) => has(f.name))) { told = true; env.arrived(); } VR.show(); }, 16); };
const has = (n) => !!far && far.at.has(n) && (close < 0.5 || !zoomed() || !fine || fine.at.has(n));      // a new image joins the loop once it is as sharp as the others

// ---- drawing
const VS = '#version 300 es\nin vec4 a; uniform mat4 u_m; uniform float u_dx; out vec2 v; void main() { v = a.zw; gl_Position = u_m * vec4(a.x + u_dx, a.y, 0.0, 1.0); }';
const FS = `#version 300 es
precision highp float; precision highp sampler2DArray; in vec2 v; out vec4 o; uniform sampler2DArray u_n, u_r, u_v; uniform vec4 u_k; uniform vec2 u_pn, u_pr; uniform float u_mv, u_f, u_l, u_dim, u_ga; uniform vec4 u_cut;       // u_cut: left to another piece; u_k: the layers of the two images, whole country and closer; u_l: how much of the closer one
vec2 s(sampler2DArray t, vec2 px, vec2 p, float k) { float y = clamp(p.y, px.y, 1.0 - px.y) * 0.5; return vec2(texture(t, vec3(p.x, y, k)).r, texture(t, vec3(p.x, y + 0.5, k)).r); }       // how solid; how high and cold
vec2 at(sampler2DArray t, vec2 px, vec2 k, vec2 p, vec2 m) { return mix(s(t, px, p - u_f * m, k.x), s(t, px, p + (1.0 - u_f) * m, k.y), u_f); }        // both neighbors moved along the motion to the moment, and mixed
vec2 cloud(sampler2DArray t, vec2 px, vec2 k, vec2 m, float size) {
  vec2 q = at(t, px, k, v, m); float g = 0.5 * sqrt(max(4.0 * u_f * (1.0 - u_f), 0.0)) * clamp(2.0 - size, 0.0, 1.0); if (g < 0.01) return q; vec2 d = px * 1.2;
  return clamp(q + g * (q - 0.25 * (at(t, px, k, v + d, m) + at(t, px, k, v - d, m) + at(t, px, k, v + vec2(d.x, -d.y), m) + at(t, px, k, v + vec2(-d.x, d.y), m))), 0.0, 1.0); }
void main() {
  if (v.x > u_cut.x && v.y > u_cut.y && v.x < u_cut.z && v.y < u_cut.w) discard;
  vec2 m = u_mv < 0.0 ? vec2(0.0) : texture(u_v, vec3(v, u_mv)).rg, w = fwidth(v), q = vec2(0.0); if (u_l < 1.0) q += (1.0 - u_l) * cloud(u_n, u_pn, u_k.xy, m, w.x / u_pn.x); if (u_l > 0.0) q += u_l * cloud(u_r, u_pr, u_k.zw, m, w.x / u_pr.x);
  float a = q.x * mix(0.55, 0.95, q.y); vec3 c = vec3(mix(0.70, 1.0, q.y), mix(0.72, 1.0, q.y), mix(0.75, 1.0, q.y)); o = u_ga * vec4(c * a + vec3(0.10, 0.13, 0.18) * u_dim * (1.0 - a), a + (1.0 - a) * u_dim); }`;
function setup(gl) {
  const sh = (t, s) => { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(x)); return x; };
  const prog = (f) => { const p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, f)); gl.bindAttribLocation(p, 0, 'a'); gl.linkProgram(p); const u = {}; for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) { const n = gl.getActiveUniform(p, i).name; u[n] = gl.getUniformLocation(p, n); } return { p, u }; };
  gl.canvas.addEventListener('webglcontextlost', () => { G = null; for (const z of [far, fine]) if (z) { z.tex = null; z.at.clear(); } for (const m of moves.values()) if (m !== NONE) m.layer = -1; close = 0; HOURS.clear(); WIDE = null; wideFor = ''; AHEAD_ = null; aheadFor = ''; WATER = null; waterAt = 0; }, { once: true }); return { gl, ...prog(FS), cv: prog(CS), buf: gl.createBuffer(), key: '', mv: null, mvKey: '' };
}
function sheet(gl, R) {         // the images' rectangle
  gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, G.buf); if (G.key !== R.join()) { G.key = R.join(); const [x0, y0, x1, y1] = R; gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([x0, y0, 0, 0, x1, y0, 1, 0, x0, y1, 0, 1, x1, y1, 1, 1]), gl.STATIC_DRAW); } gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0);
}
function tex(filter) { const gl = G.gl, A = gl.TEXTURE_2D_ARRAY, t = gl.createTexture(); gl.bindTexture(A, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, filter], [gl.TEXTURE_MAG_FILTER, filter], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(A, k, v); return t; }
function texture(z) { if (!z.tex) { const gl = G.gl; z.tex = tex(gl.LINEAR); gl.texStorage3D(gl.TEXTURE_2D_ARRAY, 1, gl.R8, z.w, z.h * 2, ROOM); } return z.tex; }
function motionLayer(name) {   // the layer of a motion, put on the graphics chip when it is first needed; -1 while there is none
  const m = moves.get(name), gl = G.gl, A = gl.TEXTURE_2D_ARRAY; if (!m || m === NONE) return -1; const key = m.grid.join(); if (G.mvKey !== key) { if (G.mv) gl.deleteTexture(G.mv); G.mvKey = key; G.mv = tex(gl.LINEAR); gl.texStorage3D(A, 1, gl.RG16F, ...m.grid, ROOM); for (const x of moves.values()) if (x !== NONE) x.layer = -1; }
  if (m.layer < 0) { const used = new Set([...moves.values()].map((x) => x.layer)); for (let k = 0; k < ROOM && m.layer < 0; k++) if (!used.has(k)) m.layer = k; if (m.layer < 0) return -1; gl.bindTexture(A, G.mv); gl.texSubImage3D(A, 0, 0, 0, m.layer, ...m.grid, 1, gl.RG, gl.FLOAT, m.v); } return m.layer;
}
const unpack = (gl, own) => { gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, own ? gl.NONE : gl.BROWSER_DEFAULT_WEBGL); };

// ---- the forecast hours: the store's cloud cover (docs/SYSTEM.md 10.4), a picture an hour on the store's grid. Each hour is on the graphics chip, the next ones ahead of time; between two hours the cover follows a curve
// through the hours' own values, so that it is exactly the hour's on the hour, as the written forecast, and does not jerk there as a straight line from hour to hour does
const HOURS = new Map(), getting = new Set(), AHEAD = 6;
// Our own forecast over water (pipeline/cloudmotion.py ahead): the newest image itself, moved back along the paths its clouds take, hour by hour, and let go by 12 hours. On land, and near the coast, there is none of it
let AHEAD_ = null, aheadFor = '', WATER = null, waterAt = 0;
function drift() {
  const e = S_ && S_.ahead; if (!e) return; if (!WATER && performance.now() > waterAt) { waterAt = performance.now() + 20e3; fetch('/clouds-water.webp').then((r) => { if (!r.ok) throw new Error('water ' + r.status); return r.blob(); }).then((b) => createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' })).then((b) => { up.push((gl) => { const t = sheetTex(gl, gl.LUMINANCE, b.width, b.height); gl.bindTexture(gl.TEXTURE_2D, t); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, b.width, b.height, gl.LUMINANCE, gl.UNSIGNED_BYTE, b); b.close(); WATER = t; }); again(); }).catch(() => {}); }
  if (aheadFor === e.file) return; aheadFor = e.file; get(e.file).then((r) => new Response(r.body.pipeThrough(new DecompressionStream('deflate'))).arrayBuffer()).then((b) => {
    const y = new Uint8Array(b), [w, h] = e.grid, c = w * h, H = y.length / 2, f = new Float32Array(2 * c * (e.hours + 2)); if (H !== 2 * c * (e.hours + 1)) throw new Error('ahead');       // the first layer: now, nothing has moved; the last: how well the satellites see each place
    for (let k = 0; k <= e.hours; k++) for (let g = 0; g < 2; g++) { let a = 0, u = 0; const o = (2 * k + g) * c, q = 2 * c * (k + 1); for (let i = 0; i < c; i++) { const d = (y[o + i] | y[H + o + i] << 8) << 16 >> 16; if (i % w) a += d; else { u += d; a = u; } f[q + i * 2 + g] = a / e.scale / (k < e.hours ? e.size[g] : 1); } }
    up.push((gl) => { const t = tex(gl.LINEAR), A = gl.TEXTURE_2D_ARRAY; gl.texImage3D(A, 0, gl.RG16F, w, h, e.hours + 2, 0, gl.RG, gl.FLOAT, f); if (AHEAD_) gl.deleteTexture(AHEAD_.tex); AHEAD_ = { ...e, tex: t }; }); again();
  }).catch(() => { setTimeout(() => { if (aheadFor === e.file) aheadFor = ''; again(); }, 10e3); });
}
const share = (h) => { const P = AHEAD_.share; for (let i = 1; i < P.length; i++) if (h <= P[i][0]) return P[i - 1][1] + (P[i][1] - P[i - 1][1]) * (h - P[i - 1][0]) / (P[i][0] - P[i - 1][0]); return 0; };
let WIDE = null, wideFor = '';     // the cover beyond the store's (oceans, Canada, Mexico; pipeline/cloudwide.py): one picture with a tile an hour, already moved to meet the store's at its edge
function beyond(M) {           // true once it is here, or there is none
  const e = M.cover_wide; if (!e) return true; if (WIDE && WIDE.file === e.file) return true; if (wideFor === e.file) return !!WIDE; wideFor = e.file;
  (async () => {
    const r = await fetch(`${DATA}/${e.file}`, { signal: AbortSignal.timeout(60e3) }); if (!r.ok) throw new Error('cover ' + r.status); const plain = { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }, b = await createImageBitmap(await r.blob(), plain), o = []; for (let y = 0; y < b.height; y += STRIP) { const n = Math.min(STRIP, b.height - y); o.push([y, n, await createImageBitmap(b, 0, y, b.width, n, plain)]); } const w = b.width, h = b.height; b.close(); let t = null;
    o.forEach(([y, n, c], i) => up.push((gl) => { if (!t) t = sheetTex(gl, gl.LUMINANCE, w, h); gl.bindTexture(gl.TEXTURE_2D, t); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, y, w, n, gl.LUMINANCE, gl.UNSIGNED_BYTE, c); c.close(); if (i === o.length - 1) { if (WIDE) gl.deleteTexture(WIDE.tex); WIDE = { ...e, tex: t, at: new Map(M.hours.map((x, k) => [Date.parse(x), k])) }; if (env.area) { HOURS.clear(); for (const x of WIDE.at.keys()) HOURS.set(x, { key: e.file, tex: t, webp: true }); } } })); again();
  })().catch(() => { if (wideFor === e.file) setTimeout(() => { wideFor = ''; again(); }, 5000); }); return !!WIDE;
}
function sheetTex(gl, f, w, h) { const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); for (const [a, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, v); gl.texImage2D(gl.TEXTURE_2D, 0, f, w, h, 0, f, gl.UNSIGNED_BYTE, null); return t; }
function hour(h) {             // true when the hour can be drawn; its loading starts here. An hour of the store's version before stays until the new one is here
  const M = env.store(); if (env.area) return !M || !M.cover_wide || beyond(M); const i = M && M.cover ? M.hours.map(Date.parse).indexOf(h) : -1; if (i < 0) return true; const key = M.cover + M.names[i], x = HOURS.get(h);
  if ((!x || x.key !== key) && !getting.has(key) && getting.size < 3 && !(performance.now() < (failed.get(key) || 0))) { getting.add(key); one(h, key, M).catch(() => { failed.set(key, performance.now() + 5000); setTimeout(again, 5100); }).finally(() => { getting.delete(key); again(); }); } return beyond(M) && !!x;
}
const failed = new Map();
async function one(h, key, M) {
  const webp = !!M.cover_webp, r = await fetch(`${DATA}/${key}.${webp ? 'webp' : 'png'}`, { signal: AbortSignal.timeout(60e3) }); if (!r.ok) throw new Error('store map ' + r.status); const k = PHONE ? 2 : 1, w = Math.floor(M.grid.nx / k), hh = Math.floor(M.grid.ny / k), plain = { colorSpaceConversion: 'none', premultiplyAlpha: 'none' };
  const b = await createImageBitmap(await r.blob(), PHONE ? { ...plain, resizeWidth: w, resizeHeight: hh, resizeQuality: 'medium' } : plain), o = []; for (let y = 0; y < hh; y += STRIP) { const n = Math.min(STRIP, hh - y); o.push([y, n, await createImageBitmap(b, 0, y, w, n, plain)]); } b.close();
  await new Promise((ok) => { let t = null; o.forEach(([y, n, c], i) => up.push((gl) => {      // webp: twice the percent, and transparent where there is no value; the png: the percent, 255 no value
    if (!t) t = sheetTex(gl, gl.LUMINANCE_ALPHA, w, hh);
    gl.bindTexture(gl.TEXTURE_2D, t); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, y, w, n, gl.LUMINANCE_ALPHA, gl.UNSIGNED_BYTE, c); c.close(); if (i < o.length - 1) return;
    const old = HOURS.get(h); if (old) gl.deleteTexture(old.tex); HOURS.set(h, { key, tex: t, webp, w, h: hh }); const T = Date.parse(S.meta.issued) + S.T * 60e3, far_ = (x) => (x < T - 7200e3 ? x + 1e12 : x); while (HOURS.size > AHEAD + 5) { const z = [...HOURS.keys()].sort((p, q) => far_(q) - far_(p))[0]; gl.deleteTexture(HOURS.get(z).tex); HOURS.delete(z); } ok(); })); again(); });
}
function ahead() {             // the hours the loop comes to next
  if (S.layer !== 'clouds' || !S.meta) return; const F = env.frames().filter((f) => f.cover), i = Math.max(0, F.findIndex((f) => f.t > S.T) - 2); for (const f of F.slice(i, i + AHEAD + 2)) hour(f.hour);
}
const CS = `#version 300 es
precision highp float; precision highp sampler2DArray; in vec2 v; out vec4 o; uniform sampler2DArray u_n, u_r, u_d; uniform sampler2D u_water; uniform vec4 u_im; uniform vec2 u_pn, u_pr; uniform vec3 u_on; uniform float u_last;       // u_im: the image's layer, whole country and closer, how much of the closer one, how much of the image where the cover is coming in; u_on: hours ahead, how much of ours over water, whether there is an image
uniform sampler2D u_0, u_1, u_2, u_3, u_wide; uniform vec4 u_wr, u_wk; uniform vec3 u_wt; uniform vec4 u_mb, u_l1, u_l2; uniform vec2 u_ln; uniform float u_a, u_ga, u_dim, u_webp; uniform vec4 u_cut;
vec2 cell(vec2 t) {         // the point in cells of the store's grid (Lambert conformal; centers at whole numbers)
  float lon = radians(mix(u_mb.x, u_mb.y, t.x)), lat = 2.0 * atan(exp(mix(u_mb.z, u_mb.w, t.y))) - 1.5707963, d = mod(lon - u_l1.z + 3.1415927, 6.2831853) - 3.1415927, rho = u_l1.y / pow(tan(0.7853982 + 0.5 * lat), u_l1.x);
  return vec2((rho * sin(u_l1.x * d) - u_l2.x) / u_l2.z, (u_l1.w - rho * cos(u_l1.x * d) - u_l2.y) / u_l2.w); }
vec2 val(vec4 s) { return u_webp > 0.5 ? vec2(s.r * 1.275, step(0.5, s.a)) : vec2(s.r * 2.55, step(s.r, 0.998)); }
vec2 read(sampler2D t, vec2 p) {         // the cover (0 to 1), and the share of the four cells around with a value
  vec2 q = (p + 0.5) / u_ln; vec4 s = texture(t, q); if (u_webp > 0.5 && s.a > 0.999) return vec2(s.r * 1.275, 1.0); vec2 n = vec2(textureSize(t, 0)), g = q * n - 0.5, f = floor(g), w = g - f; float a = 0.0, b = 0.0;
  for (int k = 0; k < 4; k++) { ivec2 e = ivec2(k & 1, k >> 1), c = ivec2(f) + e; if (c.x < 0 || c.y < 0 || c.x >= int(n.x) || c.y >= int(n.y)) continue; vec2 x = val(texelFetch(t, c, 0)); float z = (e.x == 1 ? w.x : 1.0 - w.x) * (e.y == 1 ? w.y : 1.0 - w.y) * x.y; a += z * x.x; b += z; }
  return vec2(b > 0.0 ? a / b : 0.0, b); }
vec2 two(sampler2DArray t, vec2 px, vec2 p, float k) { float y = clamp(p.y, px.y, 1.0 - px.y) * 0.5; return vec2(texture(t, vec3(p.x, y, k)).r, texture(t, vec3(p.x, y + 0.5, k)).r); }
vec4 seen(vec2 p) {          // the satellite image at a place, in the colors of the hour before
  vec2 q = vec2(0.0); if (u_im.z < 1.0) q += (1.0 - u_im.z) * two(u_n, u_pn, p, u_im.x); if (u_im.z > 0.0) q += u_im.z * two(u_r, u_pr, p, u_im.y); float a = q.x * mix(0.55, 0.95, q.y); return vec4(vec3(mix(0.70, 1.0, q.y), mix(0.72, 1.0, q.y), mix(0.75, 1.0, q.y)) * a, a); }
float around(float k) {      // the cover beyond the store's at an hour: its tile (u_wt: tiles across, a tile's size; u_wr: the picture's rectangle on ours)
  vec2 q = clamp((v - u_wr.xy) / u_wr.zw * u_wt.yz, vec2(0.5), u_wt.yz - 0.5); return texture(u_wide, (vec2(mod(k, u_wt.x), floor(k / u_wt.x)) * u_wt.yz + q) / vec2(textureSize(u_wide, 0))).r * 1.275; }
void main() {
  if (v.x > u_cut.x && v.y > u_cut.y && v.x < u_cut.z && v.y < u_cut.w) discard;
  vec2 p = cell(v); float c = 0.0; bool in_ = p.x > -1.0 && p.y > -1.0 && p.x < u_ln.x && p.y < u_ln.y;
  if (u_wt.x > 0.0) {         // the store's own values where it has them, and beyond it the wider model's
    vec2 a = in_ ? read(u_0, p) : vec2(0.0), b = in_ ? read(u_1, p) : vec2(0.0), n = in_ ? read(u_2, p) : vec2(0.0), d = in_ ? read(u_3, p) : vec2(0.0); vec4 y = vec4(a.x, b.x, n.x, d.x), s = vec4(a.y, b.y, n.y, d.y);
    if (min(min(s.x, s.y), min(s.z, s.w)) < 0.999) y = mix(vec4(around(u_wk.x), around(u_wk.y), around(u_wk.z), around(u_wk.w)), y, s); float f = u_a, f2 = f * f, f3 = f2 * f;
    c = clamp((2.0 * f3 - 3.0 * f2 + 1.0) * y.y + (f3 - 2.0 * f2 + f) * 0.5 * (y.z - y.x) + (3.0 * f2 - 2.0 * f3) * y.z + (f3 - f2) * 0.5 * (y.w - y.y), 0.0, 1.0);
  } else
  if (in_) { vec2 b = read(u_1, p), n = read(u_2, p); if (b.y > 0.5 && n.y > 0.5) { vec2 a = read(u_0, p), d = read(u_3, p); if (a.y < 0.5) a = b; if (d.y < 0.5) d = n; float f = u_a, f2 = f * f, f3 = f2 * f;
    c = clamp((2.0 * f3 - 3.0 * f2 + 1.0) * b.x + (f3 - 2.0 * f2 + f) * 0.5 * (n.x - a.x) + (3.0 * f2 - 2.0 * f3) * n.x + (f3 - f2) * 0.5 * (d.x - b.x), 0.0, 1.0); } }        // through the hours' own values, the slope at an hour from the hours beside it
  if (u_on.z > 0.0) {         // the newest image: as it is while the cover comes in, and over water moved along its clouds' paths
    float a = c * 0.85, w = u_on.y > 0.0 ? texture(u_water, v).r * u_on.y : 0.0; vec4 k = vec4(vec3(0.88, 0.89, 0.91) * a, a); if (u_im.w > 0.0 && w < 1.0) k = mix(k, seen(v), u_im.w);
    if (w > 0.0) { float t = floor(u_on.x); vec2 q = v - mix(texture(u_d, vec3(v, t)).rg, texture(u_d, vec3(v, t + 1.0)).rg, u_on.x - t), e = min(q, 1.0 - q); w *= smoothstep(0.0, 0.03, min(e.x, e.y)) * smoothstep(0.1, 0.9, texture(u_d, vec3(q, u_last)).r); if (w > 0.0) k = mix(k, seen(q), w); }
    o = u_ga * vec4(k.rgb + vec3(0.10, 0.13, 0.18) * u_dim * (1.0 - k.a), k.a + (1.0 - k.a) * u_dim); return;
  }
  float a = c * 0.85; o = u_ga * vec4(vec3(0.88, 0.89, 0.91) * a + vec3(0.10, 0.13, 0.18) * u_dim * (1.0 - a), a + (1.0 - a) * u_dim); }`;
function lccUniforms(g) {
  const r = Math.PI / 180, p1 = g.latin1 * r, p2 = g.latin2 * r, p0 = g.lad * r, l0 = g.lov * r;
  const n = Math.abs(p1 - p2) < 1e-9 ? Math.sin(p1) : Math.log(Math.cos(p1) / Math.cos(p2)) / Math.log(Math.tan(Math.PI / 4 + p2 / 2) / Math.tan(Math.PI / 4 + p1 / 2));
  const RF = g.radius_m * Math.cos(p1) * Math.pow(Math.tan(Math.PI / 4 + p1 / 2), n) / n, rho = (p) => RF / Math.pow(Math.tan(Math.PI / 4 + p / 2), n);
  const d = (((g.lon1 * r - l0 + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI) - Math.PI;
  return [[n, RF, l0, rho(p0)], [rho(g.lat1 * r) * Math.sin(n * d), rho(p0) - rho(g.lat1 * r) * Math.cos(n * d), g.dx_m, g.dy_m]];
}

return {
  sync, load, has, hour,
  pre(gl) { if (!G || G.gl !== gl) G = setup(gl); load(); ahead(); drift(); if (up.length) { gl.activeTexture(gl.TEXTURE0); unpack(gl, true); const t = performance.now(), first = !list.some((f) => far.at.has(f.name)); do up.shift()(gl); while (up.length && performance.now() - t < (first ? 10 : 3)); unpack(gl, false); if (up.length) again(); } },      // before the map draws
  // draw(), on as many points as the images have and no more where the graphics chip is slow (found out while it plays, and kept); else on all of the screen's
  paint(gl, draw) {
    const now = performance.now(), dt = now - painted; painted = now; if (S.playing && dt < 1000) { pace += (dt - pace) * 0.08; if (!lean && ++count > 40 && pace > 28) lean = true; } else count = 0;
    const z = zoomed() && close > 0.5 && fine ? fine : far, cell = z ? 512 * 2 ** map.getZoom() * (env.rect()[2] - env.rect()[0]) / z.w * (gl.canvas.width / (gl.canvas.clientWidth || gl.canvas.width)) : 1, scale = Math.min(1, 1.3 / cell); if (lean && scale < 0.95 && !map.getPitch() && !map.getBearing()) VR.smaller(gl, scale, draw); else draw();
  },
  // the clouds between the images A and B (names), the share f of the way, over the rectangle R (the map's own measure); mv: the motion from A to B
  draw(gl, matrix, A, B, f, mv, R, ga, dim) {
    if (!G || !far) return; const near = (n) => (far.at.has(n) ? n : null), a = near(A) || near(B), b = near(B) || a; if (!a) return; if (a !== A || b !== B) f = a === b ? 0 : f; const now = performance.now(), dt = Math.min(now - before, 100); before = now;
    const all = !!fine && env.frames().every((x) => x.cover || fine.at.has(x.name)), to = all && zoomed() ? 1 : 0; if (close !== to) { close = clamp(close + (to > close ? 1 : -1) * dt / 400, 0, 1); again(); } const l = fine && fine.at.has(a) && fine.at.has(b) ? close : 0, u = G.u;
    gl.useProgram(G.p); sheet(gl, R);
    const k = mv && a === A && b === B ? motionLayer(mv) : -1, bind = (n, i, t) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D_ARRAY, t); gl.uniform1i(n, i); }; bind(u.u_n, 0, texture(far)); bind(u.u_r, 1, l > 0 ? texture(fine) : texture(far)); bind(u.u_v, 2, k >= 0 ? G.mv : texture(far));
    gl.uniformMatrix4fv(u.u_m, false, matrix); gl.uniform1f(u.u_dx, Math.round((map.getCenter().lng - env.mid) / 360)); gl.uniform4f(u.u_k, far.at.get(a), far.at.get(b), l > 0 ? fine.at.get(a) : 0, l > 0 ? fine.at.get(b) : 0); gl.uniform2f(u.u_pn, 1 / far.w, 1 / far.h); gl.uniform2f(u.u_pr, 1 / fine.w, 1 / fine.h);
    gl.uniform4f(u.u_cut, ...env.cut()); gl.uniform1f(u.u_mv, k); gl.uniform1f(u.u_f, f); gl.uniform1f(u.u_l, l); gl.uniform1f(u.u_dim, dim); gl.uniform1f(u.u_ga, ga); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); gl.activeTexture(gl.TEXTURE0);
  },
  // the cloud cover the share f of the way from the second of the four hours to the third
  // with an image (its name, the hours since it and how much of it still shows on land, `rest`), the image and our own forecast over water are drawn in the same picture: true when that can be
  ahead: (name) => !!(AHEAD_ && WATER && AHEAD_.from === name && far && far.at.has(name)),
  cover(gl, matrix, F, f, R, ga, dim, image) {
    if (!G) return; const at = (x) => (x && x.cover && HOURS.get(x.hour)) || null; let b = at(F[1]), c = at(F[2]) || b; if (!b) { b = lastCover; c = b; f = 0; if (!b || ![...HOURS.values()].includes(b)) return; } lastCover = b; const a = at(F[0]) || b, d = at(F[3]) || c, u = G.cv.u, M = S.meta.storemap, [l1, l2] = lccUniforms(M.grid), un = (y) => 2 * Math.atan(Math.exp(Math.PI * (1 - 2 * y))) * 180 / Math.PI - 90, my = (l) => Math.log(Math.tan(Math.PI / 4 + l * Math.PI / 360));
    gl.useProgram(G.cv.p); sheet(gl, R); [a, b, c, d].forEach((x, i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, x.tex); gl.uniform1i(u['u_' + i], i); }); gl.uniformMatrix4fv(u.u_m, false, matrix); gl.uniform1f(u.u_dx, Math.round((map.getCenter().lng - env.mid) / 360)); gl.uniform4f(u.u_mb, R[0] * 360 - 180, R[2] * 360 - 180, my(un(R[1])), my(un(R[3])));
    gl.uniform4f(u.u_l1, ...l1); gl.uniform4f(u.u_l2, ...l2); gl.uniform2f(u.u_ln, ...(env.area ? [-1, -1] : [M.grid.nx, M.grid.ny])); gl.uniform4f(u.u_cut, ...env.cut()); gl.uniform1f(u.u_a, f); gl.uniform1f(u.u_ga, ga); gl.uniform1f(u.u_dim, dim); gl.uniform1f(u.u_webp, b.webp ? 1 : 0);
    const hourOf = (x, y) => (HOURS.get(x && x.hour) ? x.hour : y), h1 = [...HOURS].find((x) => x[1] === b)[0], h2 = [...HOURS].find((x) => x[1] === c)[0], k = WIDE ? [hourOf(F[0], h1), h1, h2, hourOf(F[3], h2)].map((x) => WIDE.at.get(x)) : [], on = k.length && k.every((x) => x != null); gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, on ? WIDE.tex : b.tex); gl.uniform1i(u.u_wide, 4); gl.uniform3f(u.u_wt, on ? WIDE.cols : 0, ...(on ? WIDE.tile : [1, 1]));
    if (on) { const e = WIDE.bounds, X = (l) => (l + 180) / 360, Y = (l) => (1 - my(l) / Math.PI) / 2, rw = R[2] - R[0], rh = R[3] - R[1]; gl.uniform4f(u.u_wk, ...k); gl.uniform4f(u.u_wr, (X(e.west) - R[0]) / rw, (Y(e.north) - R[1]) / rh, (X(e.east) - X(e.west)) / rw, (Y(e.south) - Y(e.north)) / rh); } {
      const n = image && image.name, l = n && fine && fine.at.has(n) ? close : 0, own = n ? share(image.hours) : 0, arr = (x, i, t) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D_ARRAY, t); gl.uniform1i(x, i); }; arr(u.u_n, 5, texture(far)); arr(u.u_r, 6, l > 0 ? texture(fine) : texture(far)); arr(u.u_d, 7, n ? AHEAD_.tex : texture(far)); gl.activeTexture(gl.TEXTURE8); gl.bindTexture(gl.TEXTURE_2D, n ? WATER : b.tex); gl.uniform1i(u.u_water, 8);
      gl.uniform4f(u.u_im, n ? far.at.get(n) : 0, l > 0 ? fine.at.get(n) : 0, l, n ? image.rest : 0); gl.uniform3f(u.u_on, n ? clamp(image.hours, 0, AHEAD_.hours - 0.001) : 0, own, n ? 1 : 0); gl.uniform1f(u.u_last, n ? AHEAD_.hours + 1 : 0); gl.uniform2f(u.u_pn, 1 / far.w, 1 / far.h); if (fine) gl.uniform2f(u.u_pr, 1 / fine.w, 1 / fine.h);
    }
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); gl.activeTexture(gl.TEXTURE0);
  },
  free() { for (const z of [far, fine]) { drop(z); if (z) { z.tex = null; z.at.clear(); } } if (G) { const gl = G.gl; if (G.mv) gl.deleteTexture(G.mv); G.mv = null; G.mvKey = ''; if (WIDE) gl.deleteTexture(WIDE.tex); } for (const m of moves.values()) if (m !== NONE) m.layer = -1; if (env.area) HOURS.clear(); WIDE = null; wideFor = ''; lastCover = null; close = 0; list = []; },      // an area out of view
  state: () => ({ far: far && far.at.size, fine: fine && fine.at.size, lv: fine && fine.lv, moves: [...moves.values()].filter((m) => m !== NONE).length, of: list.length, close, waiting: up.length, hours: HOURS.size, ours: AHEAD_ && AHEAD_.from, lean, pace: Math.round(pace) }),      // for the tests
};
};
const CL = makeClouds({ frames: () => SAT.frames, rect: () => satRect(), store: () => S.meta && S.meta.storemap, mid: -95, close: 4.6, room: 16, arrived: () => satArrived(), cut: () => cloudCut() });
