'use strict';
// The radar as one moving picture (made by pack.py). Everything the loop shows is on the graphics chip before it plays, and any moment is worked out from it directly: the two nearest times,
// each moved along the storms' motion to the moment shown, and after now the newest scan's fine detail carried along its path. Nothing is opened or loaded for a moment, so nothing can be late.
// What still arrives while it plays (sharp.bin) only sharpens the picture.
{
const DATA = 'https://data.weatherwatcher.net/test/radar-field/1/';      // one saved run (research/radar_field/, put there by hand; remove it with this page)
const $ = (id) => document.getElementById(id), clamp = (x, a, b) => Math.max(a, Math.min(b, x)), base = $('base'), top_ = $('top'), cv = $('gl'), bx = base.getContext('2d'), tx = top_.getContext('2d');
const gl = cv.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: 'high-performance' });
const RX = [50 / 360, 120 / 360], my = (a) => (1 - Math.log(Math.tan(Math.PI / 4 + a * Math.PI / 360)) / Math.PI) / 2, RY = [my(55), my(20)];
let I = null, MAP = null, ready = false, playing = false, speed = 1, T = 0, hold = 0, light = 0, lightTo = 0, dirty = true, moved = true, pin = null, bytes = 0, tStart = performance.now(), firstAt = 0, sharpAt = 0;
const cam = { x: 0.2292, y: 0.378, z: 3.9 }, sharp = [], sharpTo = [], uploads = [];
const say = (m) => { $('wait').textContent = m; $('wait').hidden = !m; };

// ---- the picture, in two steps: the values at the moment shown (reflectivity, how solid, snow, ice; hail and height), then their colors and light
const HEAD = '#version 300 es\nprecision highp float; precision highp int; precision highp sampler2DArray; precision highp usampler2DArray; precision highp sampler3D;\n';
// every step is drawn only over the squares of 32 km that can hold weather near the moment (rows of them, side by side as one), so the dry part of the map costs nothing
const VS = HEAD + 'layout(location = 0) in vec3 a; uniform vec4 u_box; uniform vec2 u_sq; out vec2 v; void main() { vec2 c = vec2(gl_VertexID == 1 || gl_VertexID == 2 || gl_VertexID == 4 ? a.z : a.x, a.y + (gl_VertexID == 2 || gl_VertexID == 4 || gl_VertexID == 5 ? 1.0 : 0.0)); v = (c * u_sq - u_box.xy) / u_box.zw; v.y = 1.0 - v.y; gl_Position = vec4(v * 2.0 - 1.0, 0.0, 1.0); }';
const FS = HEAD + `in vec2 v; layout(location = 0) out vec4 o; layout(location = 1) out vec4 o1;
uniform sampler2DArray u_S, u_L, u_O, u_Y, u_E; uniform usampler2DArray u_P; uniform sampler3D u_M, u_D;
uniform vec4 u_view; uniform vec2 u_size, u_low, u_types, u_atlas; uniform vec4 u_t; uniform vec3 u_i; uniform vec2 u_w; uniform vec2 u_g; uniform vec2 u_z; uniform sampler2D u_C; uniform sampler2DArray u_K; uniform vec3 u_c; uniform float u_far;   // u_t: T, time a, time b, share of b; u_i: layers a, b, now; u_w: how sharp a and b are; u_g: detail, its place in time; u_z: the motion's place in time; u_c: the curve of the strengths, its rows for the 1 km and the 4 km picture, and how much of the 1 km one; u_far: seen from afar, two reads are enough; u_K: where anything is drawn at all
float cub(sampler2DArray s, vec2 p, vec2 sz, float k) { p -= 0.5; vec2 i = floor(p), f = p - i, f2 = f * f, f3 = f2 * f, w0 = (1.0 - 3.0 * f + 3.0 * f2 - f3) / 6.0, w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0, w3 = f3 / 6.0, w2 = 1.0 - w0 - w1 - w3, g0 = w0 + w1, g1 = w2 + w3, a = (i - 0.5 + w1 / g0) / sz, b = (i + 1.5 + w3 / g1) / sz;
  return g0.y * (g0.x * textureLod(s, vec3(a, k), 0.0).r + g1.x * textureLod(s, vec3(b.x, a.y, k), 0.0).r) + g1.y * (g0.x * textureLod(s, vec3(a.x, b.y, k), 0.0).r + g1.x * textureLod(s, vec3(b, k), 0.0).r); }
float low(sampler2DArray s, vec2 p, float k) { if (u_far > 0.5) { vec2 q = p / u_size, d = 0.3333 / u_low; return 0.5 * (textureLod(s, vec3(q - d, k), 0.0).r + textureLod(s, vec3(q + d, k), 0.0).r); } return cub(s, p / u_size * u_low, u_low, k); }
float fine(vec2 p, float k) { ivec2 b = ivec2(floor(p / 64.0)); if (p.x < 0.0 || p.y < 0.0 || p.x >= u_size.x || p.y >= u_size.y) return 0.0; uvec2 e = texelFetch(u_P, ivec3(b, int(k)), 0).rg; return e.x == 0u ? 0.0 : cub(u_S, vec2(float(e.x) - 1.0, float(e.y)) * 80.0 + 8.0 + p - vec2(b) * 64.0, u_atlas, k); }
vec3 kind(vec2 p, float k) { vec2 q = clamp(p / u_size * u_types, vec2(0.5), u_types - 0.5), s = vec2(u_types.x, u_types.y * 3.0); return vec3(textureLod(u_Y, vec3(q / s, k), 0.0).r, textureLod(u_Y, vec3((q + vec2(0.0, u_types.y)) / s, k), 0.0).r, textureLod(u_Y, vec3((q + vec2(0.0, 2.0 * u_types.y)) / s, k), 0.0).r); }
void main() {
  vec2 p = u_view.xy + vec2(v.x, 1.0 - v.y) * u_view.zw; o = o1 = vec4(0.0); if (p.x < 0.0 || p.y < 0.0 || p.x > u_size.x || p.y > u_size.y) return;
  if (max(textureLod(u_K, vec3(p / u_size, u_i.x), 0.0).r, textureLod(u_K, vec3(p / u_size, u_i.y), 0.0).r) == 0.0) return;      // dry far around, at both times
  vec2 m = textureLod(u_M, vec3(p / u_size, u_z.x), 0.0).rg, a = p + m * (u_t.y - u_t.x), b = p + m * (u_t.z - u_t.x); float f = u_t.w, h, z;
  float s = mix(low(u_O, a, u_i.x), low(u_O, b, u_i.y), f); if (s < 0.008) return;
  if (u_t.x <= 0.0) {
    z = mix(mix(u_w.x < 1.0 ? low(u_L, a, u_i.x) : 0.0, u_w.x > 0.0 ? fine(a, u_i.x) : 0.0, u_w.x), mix(u_w.y < 1.0 ? low(u_L, b, u_i.y) : 0.0, u_w.y > 0.0 ? fine(b, u_i.y) : 0.0, u_w.y), f);
    h = mix(textureLod(u_E, vec3(a / u_size, u_i.x), 0.0).r, textureLod(u_E, vec3(b / u_size, u_i.y), 0.0).r, f) * 21.25;
  } else {
    vec2 q = p - textureLod(u_D, vec3(p / u_size, u_z.y), 0.0).rg; z = mix(low(u_L, a, u_i.x), low(u_L, b, u_i.y), f);
    if (u_g.x * u_w.x > 0.004) z += u_g.x * u_w.x * (fine(q, u_i.z) - low(u_L, q, u_i.z));
    h = mix(textureLod(u_E, vec3(q / u_size, u_i.z), 0.0).r * 21.25, 1.5 + 10.4 * clamp(z, 0.0, 1.0), smoothstep(0.0, 150.0, u_t.x));      // the height is measured now and carried on; later it follows the strength
  }
  float cx = (clamp(z, 0.0, 1.0) * 26.0 + 0.5) / 27.0; z += mix(textureLod(u_C, vec2(cx, u_c.y), 0.0).r, textureLod(u_C, vec2(cx, u_c.x), 0.0).r, u_c.z) / 65.0;
  vec3 k = mix(kind(a, u_i.x), kind(b, u_i.y), f); o = vec4(clamp((10.0 + z * 65.0) / 75.0, 0.0, 1.0), s, k.xy); o1 = vec4(k.z, clamp(h / 20.0, 0.0, 1.0), 0.0, 1.0); }`;
const CS = HEAD + `in vec2 v; out vec4 o; uniform sampler2D u_d, u_e, u_l; uniform vec2 u_km; uniform float u_k, u_zoom, u_light, u_soft; uniform vec2 u_cell;   // u_km: km across and down the screen
vec4 col(float x, float row) { return texture(u_l, vec2(x, (row + 0.5) / 4.0)); }
float H(vec2 q) { vec2 e = texture(u_e, q).rg, d = texture(u_d, q).rg; return (e.g * 20.0 + 3.2 * max(d.r - 0.2, 0.0)) * smoothstep(0.02, 0.6, d.g); }
void main() {
  vec2 q = v; if (u_light == 0.0 && texture(u_d, q).y == 0.0) discard; float shade = 0.0, dif = 0.0, occ = 0.0;
  if (u_light > 0.0) {       // light from the upper left on the storms' real heights: slopes, the shadows they throw, and the hollows between them
    float st = clamp(max(u_km.x, u_km.y) / 260.0, 0.7, 9.0), h0 = H(q), up = 0.8 * pow(st, 0.35); vec2 k = 1.0 / u_km, d = vec2(st) * k;
    vec2 g = vec2(H(q - vec2(d.x, 0.0)) - H(q + vec2(d.x, 0.0)), H(q + vec2(0.0, d.y)) - H(q - vec2(0.0, d.y))) / (2.0 * st) * up; dif = dot(normalize(vec3(g.x, g.y, 0.75)), normalize(vec3(-0.58, -0.58, 0.72)));
    float j = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))); for (int i = 1; i <= 9; i++) { float r = (float(i) - 0.5 * j) * st * 1.5, hh = H(q + vec2(-r, r) * 0.7071 * k); shade = max(shade, clamp((hh - h0) * up - r * 0.42, 0.0, 2.2) / 2.2 * (1.0 - float(i) / 11.0)); }
    for (int i = 0; i < 4; i++) { float t = 0.785 + 1.571 * float(i); occ += H(q + vec2(cos(t), sin(t)) * st * 4.0 * k) - h0; } occ = clamp(occ * 0.25 * up * 0.35, 0.0, 1.0);
  }
  vec2 n = u_soft * 0.85 * u_cell; vec4 y = texture(u_d, q), c = u_soft < 0.02 ? y : 0.25 * (texture(u_d, q + n) + texture(u_d, q - n) + texture(u_d, q + vec2(n.x, -n.y)) + texture(u_d, q + vec2(-n.x, n.y))); vec2 e = texture(u_e, q).rg;
  if (c.y < 0.012) { o = vec4(0.0, 0.0, 0.0, 0.42 * shade * u_light); return; }
  float w = max(fwidth(y.z), 0.02), sn = smoothstep(0.5 - max(0.1, w), 0.5 + max(0.1, w), y.z), ic = smoothstep(0.44, 0.56, y.w), x = c.x, d = x * 75.0, hl = smoothstep(0.15, 0.35, e.r) * smoothstep(38.0, 42.0, d) * (1.0 - sn);
  vec4 k = mix(mix(mix(col(x, 0.0), col(x, 1.0), sn), col(x, 2.0), ic), col(x, 3.0), hl);
  vec2 r = vec2(-1.3, 1.3) * u_cell; float gg = (texture(u_d, q - r).x - texture(u_d, q + r).x) * -75.0, s = clamp(gg * u_k, -1.0, 1.0) * smoothstep(16.0, 34.0, d);      // today's light: on the strength as if it were ground
  vec3 now = s > 0.0 ? mix(k.rgb, vec3(1.0), s * 0.26) : k.rgb * (1.0 + s * 0.30);
  float lit = 0.50 + 0.72 * max(dif, 0.0); vec3 deep = k.rgb * lit * (1.0 - 0.52 * shade) * (1.0 - 0.35 * occ); deep = mix(deep, vec3(1.0), 0.22 * smoothstep(0.80, 1.0, dif) * smoothstep(3.0, 10.0, e.g * 20.0));
  float al = k.a * smoothstep(0.012, 0.95, c.y) * mix(1.0, 0.62, clamp((u_zoom - 10.0) / 4.0, 0.0, 1.0)); al = mix(al, min(1.0, al * 1.12), u_light); o = vec4(mix(now, deep, u_light) * al, al); }`;
const RS = HEAD + `in vec2 v; layout(location = 0) out vec4 o; layout(location = 1) out vec4 o1; uniform sampler2D u_d0, u_e0, u_d1, u_e1; uniform sampler3D u_M; uniform vec4 u_view, u_v0, u_v1, u_t; uniform vec2 u_size;
void main() { vec2 p = u_view.xy + vec2(v.x, 1.0 - v.y) * u_view.zw, m = textureLod(u_M, vec3(p / u_size, u_t.w), 0.0).rg, a = (p + m * u_t.x - u_v0.xy) / u_v0.zw, b = (p + m * u_t.y - u_v1.xy) / u_v1.zw; a.y = 1.0 - a.y; b.y = 1.0 - b.y;
  o = mix(texture(u_d0, a), texture(u_d1, b), u_t.z); if (o.g == 0.0) { o1 = vec4(0.0); return; } o1 = mix(texture(u_e0, a), texture(u_e1, b), u_t.z); }`;
const BV = HEAD + 'layout(location = 0) in vec3 a; uniform vec4 u_view; uniform vec2 u_size; uniform float u_T, u_px; out float b; void main() { float g = u_T - a.z; b = g < 0.0 || g > 5.0 ? 0.0 : exp(-g / 1.1); vec2 p = (a.xy * u_size - u_view.xy) / u_view.zw; gl_Position = b > 0.0 ? vec4(p.x * 2.0 - 1.0, 1.0 - p.y * 2.0, 0.0, 1.0) : vec4(3.0); gl_PointSize = u_px; }';
const BF = HEAD + 'in float b; out vec4 o; void main() { float r = length(gl_PointCoord - 0.5) * 2.0, g = exp(-r * r * 7.0) * 0.55 + exp(-r * r * 90.0); o = vec4(vec3(0.80, 0.88, 1.0) * g * b * (1.0 - smoothstep(0.8, 1.0, r)), 0.0); }';
const prog = (vs, fs) => { const p = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(x)); gl.attachShader(p, x); } gl.linkProgram(p); const u = {}; for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) { const n = gl.getActiveUniform(p, i).name; u[n] = gl.getUniformLocation(p, n); } return { p, u }; };
// the same colors as the site's dark map
const PAL = { rain: ['#3f9f52', '#36a852', '#2fb457', '#33c566', '#f2dc3c', '#f7ae2c', '#f2732a', '#e2382a', '#c41d25', '#b0182f', '#a01436', '#93123a', '#93123a'], snow: ['#3e74cf', '#4a84de', '#5a94ea', '#6fa6f3', '#88b8f8', '#a3cafb', '#bedbfd', '#d6e9ff', '#e6f2ff', '#e6f2ff', '#e6f2ff', '#e6f2ff', '#e6f2ff'],
  ice: ['#f7bfcd', '#f3a3b8', '#ee87a2', '#e66b8c', '#da5077', '#c93a63', '#b42a52', '#9d1f45', '#88183b', '#88183b', '#88183b', '#88183b', '#88183b'], hail: ['#f45ad6', '#f45ad6', '#f45ad6', '#f45ad6', '#f45ad6', '#f04ad0', '#ee3cc6', '#e02fbb', '#d021ad', '#c4149f', '#c4149f', '#c4149f', '#c4149f'] };
function lut() { const N = 512, o = new Uint8Array(N * 16), hex = (h) => [1, 3, 5].map((i) => (parseInt(h.slice(i, i + 2), 16) / 255) ** 2.2); ['rain', 'snow', 'ice', 'hail'].forEach((n, r) => { const c = PAL[n].map(hex); for (let i = 0; i < N; i++) { const d = (i + 0.5) / N * 75, u = clamp((d - 12.5) / 5, 0, 12), j = Math.min(11, Math.floor(u)); let f = u - j; if (n === 'rain' && j === 3) f = clamp((f - 0.25) / 0.5, 0, 1); const m = 0.5 * f + 0.5 * f * f * (3 - 2 * f); o.set([...c[j].map((v, z) => (v + (c[j + 1][z] - v) * m) ** (1 / 2.2) * 255), clamp(0.66 + (d - 10) / 70, 0.66, 0.92) * 255], (r * N + i) * 4); } }); return o; }
const deep = !!gl && !!(gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float'));      // finer steps between values where the chip can: no rings under the light
let P1, P2, P3, X = {}, F1, F2, vw = 0, vh = 0, points = null, nPoints = 0;
function tex(target, filter) { const t = gl.createTexture(); gl.bindTexture(target, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, filter], [gl.TEXTURE_MAG_FILTER, filter], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_R, gl.CLAMP_TO_EDGE]]) gl.texParameteri(target, k, v); return t; }
function setup() {
  P1 = prog(VS, FS); P2 = prog(VS, CS); P3 = prog(BV, BF); P4 = prog(VS, RS); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE); const A = gl.TEXTURE_2D_ARRAY, n = I.t.length, arr = (f, w, h, k, filter = gl.LINEAR) => { const t = tex(A, filter); gl.texStorage3D(A, 1, f, w, h, k); return t; };
  if (gl.getParameter(gl.MAX_TEXTURE_SIZE) < Math.max(...I.atlas)) throw new Error('This graphics chip is too small for the prototype.');
  X = { S: arr(gl.R8, ...I.atlas, I.n0 + 1), P: arr(gl.RG8UI, ...I.table, I.n0 + 1, gl.NEAREST), L: arr(gl.R8, ...I.low, n), O: arr(gl.R8, ...I.low, n), Y: arr(gl.R8, I.types[0], I.types[1] * 3, n), E: arr(gl.R8, ...I.low, I.n0 + 1), l: tex(gl.TEXTURE_2D, gl.LINEAR) };
  X.C = tex(gl.TEXTURE_2D, gl.LINEAR); gl.texImage2D(gl.TEXTURE_2D, 0, gl.R16F, 27, I.curve.length, 0, gl.RED, gl.FLOAT, new Float32Array(I.curve.flat())); gl.bindTexture(gl.TEXTURE_2D, X.l);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 512, 4, 0, gl.RGBA, gl.UNSIGNED_BYTE, lut()); for (let i = 0; i <= I.n0; i++) sharp[i] = sharpTo[i] = 0;
}
let asked = false;
async function flashes() {       // lightning is read only when it is asked for: a summer hour has up to 80,000 flashes
  if (asked) return; asked = true; const q = new Uint16Array(await (await fetch(DATA + 'flash.bin')).arrayBuffer()), f = new Float32Array(q.length); for (let i = 0; i < q.length; i += 3) { f[i] = q[i + 1] / 65535; f[i + 1] = q[i + 2] / 65535; f[i + 2] = q[i] / 1000 - 60; }
  points = gl.createVertexArray(); gl.bindVertexArray(points); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, f, gl.STATIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0); gl.bindVertexArray(null); nPoints = q.length / 3; dirty = true;
}
function slot(w, h, d) { const o = { w, h, deep: d, f: gl.createFramebuffer() }; gl.bindFramebuffer(gl.FRAMEBUFFER, o.f); ['d', 'e'].forEach((k, i) => { o[k] = tex(gl.TEXTURE_2D, gl.LINEAR); gl.texStorage2D(gl.TEXTURE_2D, 1, d ? gl.RGBA16F : gl.RGBA8, w, h); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0 + i, gl.TEXTURE_2D, o[k], 0); }); gl.drawBuffers([gl.COLOR_ATTACHMENT0, gl.COLOR_ATTACHMENT1]); return o; }
function drop(o) { if (o) { gl.deleteFramebuffer(o.f); gl.deleteTexture(o.d); gl.deleteTexture(o.e); } }
function targets(w, h) { if (vw === w && vh === h) return; vw = w; vh = h; if (SC) drop(SC); SC = slot(w, h, deep); F1 = SC.f; X.d = SC.d; X.e = SC.e; }
const bind = (n, k, target, t) => { gl.activeTexture(gl.TEXTURE0 + k); gl.bindTexture(target, t); gl.uniform1i(n, k); };
let SC = null, NX = null, P4 = null, zWas = 0, slid = 0; const POOL = [], Q = [];
let WET = null, SQ = null, sqBuf = null, sqKey = '', sqN = 0;
function squares(u, V, t0, t1) {       // the squares with weather at any kept time from just before t0 to just after t1, as instances -> how many
  let i = 0, j = I.t.length - 1; while (i < j && I.t[i + 1] <= t0) i++; while (j > i && I.t[j - 1] >= t1) j--; const key = i + '-' + j;
  if (key !== sqKey) { sqKey = key; const [w, h] = I.wet, n = w * h, m = new Uint8Array(n), o = []; for (let k = i; k <= j; k++) for (let q = 0; q < n; q++) m[q] |= WET[k * n + q]; for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (m[y * w + x]) { const a = x; while (x < w && m[y * w + x]) x++; o.push(a, y, x); } sqN = o.length / 3; if (!SQ) { SQ = gl.createVertexArray(); sqBuf = gl.createBuffer(); } gl.bindVertexArray(SQ); gl.bindBuffer(gl.ARRAY_BUFFER, sqBuf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(o), gl.DYNAMIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0); gl.vertexAttribDivisor(0, 1); }
  gl.bindVertexArray(SQ); gl.uniform4f(u.u_box, ...V); gl.uniform2f(u.u_sq, I.size[0] / I.wet[0], I.size[1] / I.wet[1]); gl.drawArraysInstanced(gl.TRIANGLES, 0, 6, sqN);
}
const scale = () => 512 * 2 ** cam.z, size = () => [cv.clientWidth, cv.clientHeight];
function view() { const [w, h] = size(), s = scale(), W = I.size[0] / (RX[1] - RX[0]), H = I.size[1] / (RY[1] - RY[0]); return [(cam.x - w / 2 / s - RX[0]) * W, (cam.y - h / 2 / s - RY[0]) * H, w / s * W, h / s * H]; }
// the storms at minute T over the area V, into F (only the rows y0 to y1 when given): everything that is costly
function values(T, V, F, W2, H2, w, y0 = 0, y1 = 0) {
  let i = I.t.length - 2; while (i > 0 && I.t[i] > T) i--; if (T <= 0 && i >= I.n0) i = I.n0 - 1; const a = I.t[i], b = I.t[i + 1], s = clamp((T - a) / (b - a), 0, 1), u = P1.u;
  const A = gl.TEXTURE_2D_ARRAY;
  gl.disable(gl.BLEND); gl.bindFramebuffer(gl.FRAMEBUFFER, F); gl.viewport(0, 0, W2, H2); if (y1 > y0) { gl.enable(gl.SCISSOR_TEST); gl.scissor(0, y0, W2, y1 - y0); } gl.useProgram(P1.p); bind(u.u_S, 0, A, X.S); bind(u.u_P, 1, A, X.P); bind(u.u_L, 2, A, X.L); bind(u.u_O, 3, A, X.O); bind(u.u_Y, 4, A, X.Y); bind(u.u_E, 5, A, X.E); bind(u.u_M, 6, gl.TEXTURE_3D, X.M); bind(u.u_D, 7, gl.TEXTURE_3D, X.D); bind(u.u_C, 8, gl.TEXTURE_2D, X.C); bind(u.u_K, 9, A, X.K);
  gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.uniform4f(u.u_view, ...V); gl.uniform2f(u.u_size, ...I.size); gl.uniform2f(u.u_low, ...I.low); gl.uniform2f(u.u_types, ...I.types); gl.uniform2f(u.u_atlas, ...I.atlas); gl.uniform4f(u.u_t, T, a, b, s); gl.uniform3f(u.u_i, i, i + 1, I.n0);
  const past = T <= 0, km = V[2] / w, near = clamp((3 - km) / 1.2, 0, 1), wa = near * (past ? sharp[i] : sharp[I.n0]), wb = past ? near * sharp[i + 1] : 0, nc = I.curve.length / 2, row = 2 * (i + s) + 0.5;      // the 1 km pictures are read only where a point on the screen is under 3 km
  gl.uniform2f(u.u_w, wa, wb); gl.uniform1f(u.u_far, km > 3 ? 1 : 0); gl.uniform3f(u.u_c, row / nc / 2, (row + nc) / nc / 2, past ? wa + (wb - wa) * s : wa); gl.uniform2f(u.u_g, past ? 0 : I.g[i] + (I.g[i + 1] - I.g[i]) * s, 0); const at = (m) => ((T - m[0]) / m[1] + 0.5) / m[2]; gl.uniform2f(u.u_z, at(I.mt), at(I.dt)); squares(u, V, T, T); gl.disable(gl.SCISSOR_TEST);
}
// While it plays, a full picture is worked out about ten times a second, a strip in every frame, for a moment a little ahead and an area a little larger than the screen; every frame in between is two of those
// slid along the storms' motion to its own moment (and to where the map has been dragged since). Until two are ready (at the start, after a jump in time, while zooming) each frame is worked out in full
const wide = (V) => [V[0] - V[2] * 0.1, V[1] - V[3] * 0.1, V[2] * 1.2, V[3] * 1.2];
function take(W2, H2) { const d = deep && light > 0, i = POOL.findIndex((o) => o.w === W2 && o.h === H2 && o.deep === d); return i < 0 ? slot(W2, H2, d) : POOL.splice(i, 1)[0]; }
const give = (o) => { if (o) { POOL.push(o); if (POOL.length > 2) drop(POOL.shift()); } }, reset = () => { Q.splice(0).forEach(give); give(NX); NX = null; };
function slide(V, W2, H2, w, stepT, parts) {
  const end = I.t[I.t.length - 1], ww = Math.ceil(W2 * 1.2), hh = Math.ceil(H2 * 1.2), d = deep && light > 0, fits = (o) => V[0] >= o.V[0] && V[1] >= o.V[1] && V[0] + V[2] <= o.V[0] + o.V[2] && V[1] + V[3] <= o.V[1] + o.V[3] && o.w === ww && o.h === hh && o.deep === d;
  if (cam.z !== zWas) { zWas = cam.z; reset(); return false; }
  if (!Q.every(fits) || (NX && !fits(NX)) || (Q.length && (T < Q[0].T - 2 * stepT || T > Q[Q.length - 1].T + stepT)) || (NX && !Q.length && (T < NX.T - 2 * stepT || T > NX.T + stepT))) reset();
  while (Q.length > 1 && T > Q[1].T) give(Q.shift());
  const lastT = Q.length ? Q[Q.length - 1].T : T; if (!NX && Q.length < 3 && lastT < end - 1e-6) { NX = take(ww, hh); NX.T = Math.min(end, Math.max(lastT, T - stepT) + stepT); NX.V = wide(V); NX.row = 0; }
  if (NX) { const y = Math.min(hh, NX.row + Math.ceil(hh / parts)); values(NX.T, NX.V, NX.f, ww, hh, w * 1.2, NX.row, y); NX.row = y; if (y >= hh) { Q.push(NX); NX = null; } }
  if (Q.length < 2 || T < Q[0].T || T > Q[1].T) return false;
  const [a, b] = Q, u = P4.u; gl.bindFramebuffer(gl.FRAMEBUFFER, F1); gl.viewport(0, 0, W2, H2); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.useProgram(P4.p); bind(u.u_d0, 0, gl.TEXTURE_2D, a.d); bind(u.u_e0, 1, gl.TEXTURE_2D, a.e); bind(u.u_d1, 2, gl.TEXTURE_2D, b.d); bind(u.u_e1, 3, gl.TEXTURE_2D, b.e); bind(u.u_M, 4, gl.TEXTURE_3D, X.M);
  gl.uniform4f(u.u_view, ...V); gl.uniform4f(u.u_v0, ...a.V); gl.uniform4f(u.u_v1, ...b.V); gl.uniform2f(u.u_size, ...I.size); gl.uniform4f(u.u_t, a.T - T, b.T - T, clamp((T - a.T) / Math.max(1e-6, b.T - a.T), 0, 1), ((T - I.mt[0]) / I.mt[1] + 0.5) / I.mt[2]); squares(u, V, a.T, b.T); return true;
}
let detail = 0.7;      // the storms are drawn on this share of the screen's points each way and stretched; the map's lines and names are not. At 0.7 next to nothing is lost, at 0.5 small storms fade from afar
function draw() {
  const [w, h] = size().map((v) => Math.max(16, Math.round(v * detail))); if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; } const V = view(), f = Math.min(1, 2 * V[2] / w), W2 = Math.max(16, Math.ceil(w * f)), H2 = Math.max(16, Math.ceil(h * f)); targets(W2, H2);
  if (playing && hold <= 0 && $('vr').checked) { const parts = 6; if (slide(V, W2, H2, w, clamp(0.03 * speed * clamp(pace, 8, 50) * (parts + 1), 1.5, 14), parts)) slid++; else values(T, V, F1, W2, H2, w); } else { if (Q.length || NX) reset(); values(T, V, F1, W2, H2, w); }
  const c = P2.u; gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, w, h); gl.clear(gl.COLOR_BUFFER_BIT); gl.useProgram(P2.p); bind(c.u_d, 0, gl.TEXTURE_2D, X.d); bind(c.u_e, 1, gl.TEXTURE_2D, X.e); bind(c.u_l, 2, gl.TEXTURE_2D, X.l); gl.uniform2f(c.u_km, V[2], V[3]); gl.uniform2f(c.u_cell, Math.max(1, V[2] / w) / V[2], Math.max(1, V[3] / h) / V[3]); gl.uniform1f(c.u_k, T <= 0 ? 0.11 : 0.11 - 0.06 * Math.min(1, T / 30)); gl.uniform1f(c.u_zoom, cam.z); gl.uniform1f(c.u_light, light); gl.uniform1f(c.u_soft, clamp((cam.z - 6.6) / 1.6, 0, 1)); squares(c, V, T, T);
  if (points && $('bolt').checked && T <= 5) { const p = P3.u; gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); gl.useProgram(P3.p); gl.bindVertexArray(points); gl.uniform4f(p.u_view, ...V); gl.uniform2f(p.u_size, ...I.size); gl.uniform1f(p.u_T, T); gl.uniform1f(p.u_px, clamp(26 * w / V[2], 16 * detail, 120 * detail)); gl.drawArrays(gl.POINTS, 0, nPoints); }
}

// ---- the files: read as they come, opened off the page's own thread, put on the graphics chip one a frame
async function file(name, got) {
  const r = await fetch(DATA + name + '.bin'); if (!r.ok) throw new Error('The radar data did not load (' + r.status + ').'); const parts = Object.entries(I[name]).sort((a, b) => a[1][0] - b[1][0]), n = parts.reduce((s, x) => s + x[1][1], 0), buf = new Uint8Array(n), rd = r.body.getReader(); let have = 0, k = 0;
  for (;;) { const { done, value } = await rd.read(); if (value) { buf.set(value.subarray(0, Math.max(0, n - have)), have); have += value.length; bytes += value.length; } while (k < parts.length && parts[k][1][0] + parts[k][1][1] <= have) { const [id, [o, l]] = parts[k++]; got(id, buf.slice(o, o + l)); } if (name === 'soft' && !ready) say(`Loading the loop: ${Math.round(100 * have / n)}%`); if (done) break; }
  if (k < parts.length) throw new Error('The radar data came in short.');
}
const inflate = async (u) => new Uint8Array(await new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
const picture = (u) => createImageBitmap(new Blob([u], { type: 'image/webp' }), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
async function open(id, u) {
  const k = +id.slice(1); let up0 = 0;
  if (id === 'motion' || id === 'moved') { const y = await inflate(u), h = y.length / 2, m = id === 'motion' ? I.mt : I.dt, f = new Float32Array(h), d = id === 'motion' ? 256 : 4, w = I.motion[0], n = w * I.motion[1]; for (let k = 0; k < h; k += n) { let c = 0; for (let i = 0; i < n; i++) { const q = (y[k + i] | y[h + k + i] << 8) << 16 >> 16; c = i % w ? c + q : (i ? up0 : 0) + q; if (i % w === 0) up0 = c; const g = k / n; f[((g >> 1) * n + i) * 2 + (g & 1)] = c / d; } } return () => { const t = X[id === 'motion' ? 'M' : 'D'] = tex(gl.TEXTURE_3D, gl.LINEAR); gl.texImage3D(gl.TEXTURE_3D, 0, gl.RG16F, ...I.motion, m[2], 0, gl.RG, gl.FLOAT, f); return t; }; }
  if (id === 'wet') { const m = await inflate(u); WET = m; return () => { X.K = tex(gl.TEXTURE_2D_ARRAY, gl.NEAREST); gl.texImage3D(gl.TEXTURE_2D_ARRAY, 0, gl.R8, ...I.wet, I.t.length, 0, gl.RED, gl.UNSIGNED_BYTE, m); }; }
  if (id[0] === 'P') { const p = await inflate(u); return () => { gl.bindTexture(gl.TEXTURE_2D_ARRAY, X.P); gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, k, ...I.table, 1, gl.RG_INTEGER, gl.UNSIGNED_BYTE, p); }; }
  const b = await picture(u); return () => { gl.bindTexture(gl.TEXTURE_2D_ARRAY, X[id[0]]); gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, k, b.width, b.height, 1, gl.RED, gl.UNSIGNED_BYTE, b); b.close(); if (id[0] === 'S') { sharpTo[k] = 1; if (sharpTo.every((x) => x)) sharpAt = performance.now() - tStart; } };
}
function load(name) { const jobs = []; return file(name, (id, u) => jobs.push(open(id, u).then((f) => new Promise((ok) => uploads.push(() => { f(); ok(); }))))).then(() => Promise.all(jobs)); }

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
  if (pin) { const x = (pin[0] - cam.x) * s + w / 2, y = (pin[1] - cam.y) * s + h / 2; tx.beginPath(); tx.arc(x, y, 6, 0, 7); tx.fillStyle = '#5fb0ff'; tx.fill(); tx.lineWidth = 2.5; tx.strokeStyle = '#fff'; tx.stroke(); $('spot').style.left = clamp(x, 80, w - 80) + 'px'; $('spot').style.top = Math.max(y, 60) + 'px'; }
}

// ---- time, the readouts, the frame timing
const words = (m) => { const a = Math.abs(Math.round(m)), t = a >= 60 ? `${Math.floor(a / 60)} h ${a % 60} min` : `${a} min`; return a < 1 ? 'Newest scan' : m < 0 ? `${t} before` : `${t} ahead`; };
let lastMin = null, lastRead = 0; const px4 = new Float32Array(4), px8 = new Uint8Array(4); const info = gl && gl.getExtension('WEBGL_debug_renderer_info'), chip = !gl ? '' : String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER)).replace(/^ANGLE \((.*)\)$/, '$1').replace(/ Direct3D.*$| vs_.*$/, ''); const read = (x, y) => { gl.bindFramebuffer(gl.FRAMEBUFFER, F1); gl.readBuffer(gl.COLOR_ATTACHMENT0); if (deep) gl.readPixels(x, y, 1, 1, gl.RGBA, gl.FLOAT, px4); else { gl.readPixels(x, y, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px8); px8.forEach((v, i) => { px4[i] = v / 255; }); } };
function labels(now) {
  const m = Math.round(T); if (m !== lastMin) { lastMin = m; const d = new Date(Date.parse(I.issued) + m * 60e3); $('clock').firstElementChild.textContent = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); $('clock').lastElementChild.textContent = words(m); } if (document.activeElement !== $('time') || playing) $('time').value = T;
  if (pin && now - lastRead > 180) { lastRead = now; const V = view(), kx = (pin[0] - RX[0]) / (RX[1] - RX[0]) * I.size[0], ky = (pin[1] - RY[0]) / (RY[1] - RY[0]) * I.size[1], x = (kx - V[0]) / V[2], y = 1 - (ky - V[1]) / V[3]; let s = ''; if (x > 0 && y > 0 && x < 1 && y < 1) { read(Math.floor(x * vw), Math.floor(y * vh)); const z = px4[0] * 75, o = px4[1], k = px4[3] > 0.5 ? 'ice' : px4[2] > 0.5 ? 'snow' : 'rain', lv = k === 'snow' ? [20, 30] : [30, 40], u = clamp(T / 30, 0, 1), even = 0.47 + 0.46 * u * u * (3 - 2 * u); s = o < 0.1 ? 'Dry' : `${o < even ? 'Possible ' : ''}${z >= lv[1] ? 'heavy' : z >= lv[0] ? 'moderate' : 'light'} ${k === 'ice' ? 'freezing rain or sleet' : k}`; s = s[0].toUpperCase() + s.slice(1); } $('spot').textContent = s; $('spot').hidden = !s; }
}
const gaps = []; let since = 0, slow = 0, longest = 0;
function timing(dt, now) { if (!playing || dt > 1000) return; gaps.push(dt); if (gaps.length > 180) gaps.shift(); if (now - since > 1500) { if (dt > 50) slow++; longest = Math.max(longest, dt); } if (gaps.length % 30 === 0) { const g = [...gaps].sort((a, b) => a - b); $('perf').innerHTML = `<b>${Math.round(1000 / g[g.length >> 1])}</b> pictures a second, longest gap <b>${Math.round(longest)} ms</b>`; } }
let before = performance.now(), pace = 16.7;
function tick(now) {
  requestAnimationFrame(tick); const dt = now - before; before = now; if (dt < 200) pace += (dt - pace) * 0.08; if (uploads.length) { const t = performance.now(); do uploads.shift()(); while (!ready && uploads.length && performance.now() - t < 14); dirty = true; }      // once it plays, one a frame
  if (!ready) { if (moved) { moved = false; drawMap(); } return; }
  const glide = move(dt); let fade = false; for (let i = 0; i < sharp.length; i++) if (sharp[i] < sharpTo[i]) { sharp[i] = Math.min(1, sharp[i] + dt / 500); fade = true; } if (light !== lightTo) { light = lightTo > light ? Math.min(lightTo, light + dt / 300) : Math.max(lightTo, light - dt / 300); fade = true; }
  if (playing) { timing(dt, now); const s = Math.min(dt, 250); if (hold > 0) { hold -= s; if (hold <= 0) T = I.t[0]; } else { T = Math.min(I.t[I.t.length - 1], T + s * 0.03 * speed); if (T >= I.t[I.t.length - 1]) hold = 1600; } }
  if (moved) { moved = false; dirty = true; drawMap(); } if (playing || dirty || fade || glide) { dirty = false; draw(); labels(now); }
}
function play(on) { playing = on; $('play').innerHTML = on ? '&#10074;&#10074;' : '&#9654;'; $('play').setAttribute('aria-label', on ? 'Pause' : 'Play'); since = performance.now(); gaps.length = 0; slow = longest = 0; dirty = true; }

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
const lift = (e) => { const q = P.get(e.pointerId); if (!q) return; P.delete(e.pointerId); if (P.size || e.timeStamp - q[2] > 60) vx = vy = 0; if (tap && e.type === 'pointerup' && e.timeStamp - tap[2] < 500) { const [w, h] = size(), s = scale(); pin = pin && Math.hypot((pin[0] - cam.x) * s + w / 2 - tap[0], (pin[1] - cam.y) * s + h / 2 - tap[1]) < 14 ? null : [cam.x + (tap[0] - w / 2) / s, cam.y + (tap[1] - h / 2) / s]; if (!pin) $('spot').hidden = true; lastRead = 0; vx = vy = 0; moved = true; } tap = null; };
map.addEventListener('pointerup', lift); map.addEventListener('pointercancel', lift);
map.addEventListener('wheel', (e) => { e.preventDefault(); zAt = [e.clientX, e.clientY]; zTo = clamp((zTo ?? cam.z) - e.deltaY * (e.deltaMode ? 0.05 : 0.0022), 2.6, 10.5); }, { passive: false });
const step = (d) => { const [w, h] = size(); zAt = [w / 2, h / 2]; zTo = clamp((zTo ?? cam.z) + d, 2.6, 10.5); }; $('in').onclick = () => step(1); $('out').onclick = () => step(-1);
const home = () => { const [w, h] = size(); cam.x = 0.2292; cam.z = clamp(Math.log2(Math.min(w / 0.172, (h - 130) / 0.108) / 512), 2.6, 5); cam.y = 0.3795 + 55 / scale(); zTo = null; vx = vy = 0; moved = true; }; $('us').onclick = home;
$('play').onclick = () => play(!playing); $('speed').onclick = () => { speed = speed % 4 + 1; $('speed').textContent = speed + '\u00d7'; $('speed').setAttribute('aria-label', `Playback speed ${speed} times`); }; $('time').oninput = () => { if (playing) play(false); hold = 0; T = +$('time').value; dirty = true; };
$('detail').onclick = () => { detail = detail === 0.7 ? 1 : detail === 1 ? 0.5 : 0.7; $('detail').textContent = `Detail ${Math.round(detail * 100)}%`; $('vr').onchange(); }; $('vr').onchange = () => { gaps.length = 0; slow = longest = 0; since = performance.now(); dirty = true; }; $('light').onchange = () => { lightTo = $('light').checked ? 1 : 0; dirty = true; }; $('bolt').onchange = () => { dirty = true; if ($('bolt').checked && I) flashes().catch((e) => { asked = false; console.error(e); }); }; addEventListener('resize', () => { moved = true; });
addEventListener('keydown', (e) => { if (e.code === 'Space' && !/BUTTON|INPUT/.test(e.target.tagName)) { e.preventDefault(); play(!playing); } });
cv.addEventListener('webglcontextlost', (e) => { e.preventDefault(); ready = false; say('The graphics chip ran out of memory or was reset. Reload the page.'); });
window.PROTO = { detail(x) { detail = x; reset(); }, sim(on, ms, sp) { playing = on; pace = ms; speed = sp; hold = 0; }, mode(x) { $('vr').checked = x; reset(); }, slid: () => slid, get T() { return T; }, set(t) { T = t; dirty = true; }, cam, ready: () => ready && sharp.every((x) => x === 1), values(w, h) { targets(w, h); }, gl, frame: () => F1, draw, dims: () => [vw, vh], view, moved() { moved = true; } };

(async () => {
  if (!gl) throw new Error('This browser cannot draw the radar (it needs WebGL 2).'); home(); requestAnimationFrame(tick);
  const js = (f) => fetch(DATA + f).then((r) => { if (!r.ok) throw new Error('The data did not load (' + r.status + ').'); return r.json(); }), M = js('base.json').then((m) => { MAP = { near: lines(m.near), land: lines(m.land), states: lines(m.states), counties: Object.values(m.counties).map(lines), cities: m.cities }; moved = true; }).catch(console.error);
  I = await js('index.json'); setup(); const end = I.t[I.t.length - 1]; Object.assign($('time'), { min: I.t[0], max: end, value: 0 }); $('nowmark').style.left = `calc(8px + (100% - 16px) * ${-I.t[0] / (end - I.t[0])})`; $('run').textContent = `One saved run: ${new Date(I.issued).toLocaleString([], { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}`;
  const later = load('sharp'), done = () => { const mb = (I.low[0] * I.low[1] * (2 * I.t.length + I.n0 + 1) + I.types[0] * I.types[1] * 3 * I.t.length + I.atlas[0] * I.atlas[1] * (I.n0 + 1)) / 1e6; $('more').textContent = `Loop ready in ${(firstAt / 1000).toFixed(1)} s, sharp in ${(sharpAt / 1000).toFixed(1)} s. ${(bytes / 1e6).toFixed(1)} MB loaded, ${Math.round(mb)} MB on the graphics chip. Drawn by: ${chip}.`; };
  await load('soft'); firstAt = performance.now() - tStart; ready = true; T = 0; say(''); moved = true; if (!matchMedia('(prefers-reduced-motion: reduce)').matches) { T = I.t[0]; play(true); } await Promise.all([later, M]); done();
})().catch((e) => { console.error(e); say(e.message || 'The radar could not be loaded.'); });
}
