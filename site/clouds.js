'use strict';
// The satellite hour of the map's Clouds layer (site/app.js calls CL; loaded before it). Every image of the hour is on the graphics chip before it is needed, and a moment between two images is both of them moved
// along the clouds' motion (pipeline/cloudmotion.py) to that moment and mixed, so that clouds drift; the detail that is lost in between is given back, so that the loop does not pulse (research/cloud_motion).
// Two sizes: the whole country, and one for closer, which is loaded when the map is zoomed in and takes over once all of the hour is there (a smaller one on phones).
const CL = (() => {
const clamp = (x, a, b) => Math.max(a, Math.min(b, x)), PHONE = matchMedia('(pointer: coarse)').matches, CLOSE = 4.6, ROOM = 16, OPEN = 2, STRIP = 512;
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
let timer = 0; const again = () => { if (!timer) timer = setTimeout(() => { timer = 0; if (!map || S.layer !== 'clouds') return; if (!told && list.length && list.every((f) => has(f.name))) { told = true; satArrived(); } map.triggerRepaint(); }, 16); };
const has = (n) => !!far && far.at.has(n) && (close < 0.5 || !zoomed() || !fine || fine.at.has(n));      // a new image joins the loop once it is as sharp as the others

// ---- drawing
const VS = '#version 300 es\nin vec4 a; uniform mat4 u_m; uniform float u_dx; out vec2 v; void main() { v = a.zw; gl_Position = u_m * vec4(a.x + u_dx, a.y, 0.0, 1.0); }';
const FS = `#version 300 es
precision highp float; precision highp sampler2DArray; in vec2 v; out vec4 o; uniform sampler2DArray u_n, u_r, u_v; uniform vec4 u_k; uniform vec2 u_pn, u_pr; uniform float u_mv, u_f, u_l, u_dim, u_ga;       // u_k: the layers of the two images, whole country and closer; u_l: how much of the closer one
vec2 s(sampler2DArray t, vec2 px, vec2 p, float k) { float y = clamp(p.y, px.y, 1.0 - px.y) * 0.5; return vec2(texture(t, vec3(p.x, y, k)).r, texture(t, vec3(p.x, y + 0.5, k)).r); }       // how solid; how high and cold
vec2 at(sampler2DArray t, vec2 px, vec2 k, vec2 p, vec2 m) { return mix(s(t, px, p - u_f * m, k.x), s(t, px, p + (1.0 - u_f) * m, k.y), u_f); }        // both neighbors moved along the motion to the moment, and mixed
vec2 cloud(sampler2DArray t, vec2 px, vec2 k, vec2 m, float size) {
  vec2 q = at(t, px, k, v, m); float g = 0.5 * sqrt(max(4.0 * u_f * (1.0 - u_f), 0.0)) * clamp(2.0 - size, 0.0, 1.0); if (g < 0.01) return q; vec2 d = px * 1.2;
  return clamp(q + g * (q - 0.25 * (at(t, px, k, v + d, m) + at(t, px, k, v - d, m) + at(t, px, k, v + vec2(d.x, -d.y), m) + at(t, px, k, v + vec2(-d.x, d.y), m))), 0.0, 1.0); }
void main() {
  vec2 m = u_mv < 0.0 ? vec2(0.0) : texture(u_v, vec3(v, u_mv)).rg, w = fwidth(v), q = vec2(0.0); if (u_l < 1.0) q += (1.0 - u_l) * cloud(u_n, u_pn, u_k.xy, m, w.x / u_pn.x); if (u_l > 0.0) q += u_l * cloud(u_r, u_pr, u_k.zw, m, w.x / u_pr.x);
  float a = q.x * mix(0.55, 0.95, q.y); vec3 c = vec3(mix(0.70, 1.0, q.y), mix(0.72, 1.0, q.y), mix(0.75, 1.0, q.y)); o = u_ga * vec4(c * a + vec3(0.10, 0.13, 0.18) * u_dim * (1.0 - a), a + (1.0 - a) * u_dim); }`;
function setup(gl) {
  const sh = (t, s) => { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(x)); return x; }, p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, FS)); gl.bindAttribLocation(p, 0, 'a'); gl.linkProgram(p);
  const u = {}; for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) { const n = gl.getActiveUniform(p, i).name; u[n] = gl.getUniformLocation(p, n); }
  gl.canvas.addEventListener('webglcontextlost', () => { G = null; for (const z of [far, fine]) if (z) { z.tex = null; z.at.clear(); } for (const m of moves.values()) if (m !== NONE) m.layer = -1; close = 0; }, { once: true }); return { gl, p, u, buf: gl.createBuffer(), key: '', mv: null, mvKey: '' };
}
function tex(filter) { const gl = G.gl, A = gl.TEXTURE_2D_ARRAY, t = gl.createTexture(); gl.bindTexture(A, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, filter], [gl.TEXTURE_MAG_FILTER, filter], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(A, k, v); return t; }
function texture(z) { if (!z.tex) { const gl = G.gl; z.tex = tex(gl.LINEAR); gl.texStorage3D(gl.TEXTURE_2D_ARRAY, 1, gl.R8, z.w, z.h * 2, ROOM); } return z.tex; }
function motionLayer(name) {   // the layer of a motion, put on the graphics chip when it is first needed; -1 while there is none
  const m = moves.get(name), gl = G.gl, A = gl.TEXTURE_2D_ARRAY; if (!m || m === NONE) return -1; const key = m.grid.join(); if (G.mvKey !== key) { if (G.mv) gl.deleteTexture(G.mv); G.mvKey = key; G.mv = tex(gl.LINEAR); gl.texStorage3D(A, 1, gl.RG16F, ...m.grid, ROOM); for (const x of moves.values()) if (x !== NONE) x.layer = -1; }
  if (m.layer < 0) { const used = new Set([...moves.values()].map((x) => x.layer)); for (let k = 0; k < ROOM && m.layer < 0; k++) if (!used.has(k)) m.layer = k; if (m.layer < 0) return -1; gl.bindTexture(A, G.mv); gl.texSubImage3D(A, 0, 0, 0, m.layer, ...m.grid, 1, gl.RG, gl.FLOAT, m.v); } return m.layer;
}
const unpack = (gl, own) => { gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, own ? gl.NONE : gl.BROWSER_DEFAULT_WEBGL); };

return {
  sync, load, has,
  pre(gl) { if (!G || G.gl !== gl) G = setup(gl); load(); if (up.length) { gl.activeTexture(gl.TEXTURE0); unpack(gl, true); const t = performance.now(), first = !list.some((f) => far.at.has(f.name)); do up.shift()(gl); while (up.length && first && performance.now() - t < 10); unpack(gl, false); if (up.length) again(); } },      // before the map draws
  // the clouds between the images A and B (names), the share f of the way, over the rectangle R (the map's own measure); mv: the motion from A to B
  draw(gl, matrix, A, B, f, mv, R, ga, dim) {
    if (!G || !far) return; const near = (n) => (far.at.has(n) ? n : null), a = near(A) || near(B), b = near(B) || a; if (!a) return; if (a !== A || b !== B) f = a === b ? 0 : f; const now = performance.now(), dt = Math.min(now - before, 100); before = now;
    const all = !!fine && SAT.frames.every((x) => x.cover || fine.at.has(x.name)), to = all && zoomed() ? 1 : 0; if (close !== to) { close = clamp(close + (to > close ? 1 : -1) * dt / 400, 0, 1); again(); } const l = fine && fine.at.has(a) && fine.at.has(b) ? close : 0, u = G.u;
    gl.useProgram(G.p); gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, G.buf); if (G.key !== R.join()) { G.key = R.join(); const [x0, y0, x1, y1] = R; gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([x0, y0, 0, 0, x1, y0, 1, 0, x0, y1, 0, 1, x1, y1, 1, 1]), gl.STATIC_DRAW); } gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0);
    const k = mv && a === A && b === B ? motionLayer(mv) : -1, bind = (n, i, t) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D_ARRAY, t); gl.uniform1i(n, i); }; bind(u.u_n, 0, texture(far)); bind(u.u_r, 1, l > 0 ? texture(fine) : texture(far)); bind(u.u_v, 2, k >= 0 ? G.mv : texture(far));
    gl.uniformMatrix4fv(u.u_m, false, matrix); gl.uniform1f(u.u_dx, Math.round((map.getCenter().lng + 95) / 360)); gl.uniform4f(u.u_k, far.at.get(a), far.at.get(b), l > 0 ? fine.at.get(a) : 0, l > 0 ? fine.at.get(b) : 0); gl.uniform2f(u.u_pn, 1 / far.w, 1 / far.h); gl.uniform2f(u.u_pr, 1 / fine.w, 1 / fine.h);
    gl.uniform1f(u.u_mv, k); gl.uniform1f(u.u_f, f); gl.uniform1f(u.u_l, l); gl.uniform1f(u.u_dim, dim); gl.uniform1f(u.u_ga, ga); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); gl.activeTexture(gl.TEXTURE0);
  },
  state: () => ({ far: far && far.at.size, fine: fine && fine.at.size, lv: fine && fine.lv, moves: [...moves.values()].filter((m) => m !== NONE).length, of: list.length, close, waiting: up.length }),      // for the tests
};
})();
