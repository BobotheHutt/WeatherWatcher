'use strict';
// The radar as one moving picture, drawn inside the map (site/app.js calls VR). The files come with every radar run
// (pipeline/radarfield.py). Everything the loop shows is on the graphics chip before it plays, and any moment is worked out from it: the two nearest times, each moved along the storms' motion to the moment
// shown, and after now the newest scan's fine detail carried along its path. Nothing is opened or loaded for a moment, so nothing can be late; what arrives while it plays (sharp.bin) only sharpens it.
// The map is one: beside the lower 48 it draws the areas the site's data names (`regions`: Hawaii; pipeline/region.py), each a run of its own with the same files, loaded when it comes into view. They never hold the loop up.
// The written forecast of a place is read from this same picture (place.bin; worker/index.js placePart), and so is what a tapped spot says.
const VR = (() => {
const clamp = (x, a, b) => Math.max(a, Math.min(b, x)), HEAD = '#version 300 es\nprecision highp float; precision highp int; precision highp sampler2DArray; precision highp usampler2DArray; precision highp sampler3D;\n';
let J = null, OLD = null, NEW = null, want = null, G = null, bad = '', retry = 0, T = 0, still = null, taking = false, drawn = false, mat = null, before_ = null, timer = 0, lutKey = '', ARROWS = null, fadeAt = 0, mid = null;
const again = (ms) => { if (!timer) timer = setTimeout(() => { timer = 0; if (map && S.layer === 'precip' && !S.playing) VR.show(); }, ms); };      // while the loop plays it draws anyway
const vt = (t, R = J) => clamp(t + (S.meta ? (Date.parse(S.meta.issued) - Date.parse(R.I.issued)) / 60e3 : 0), R.I.t[0], R.I.t[R.I.t.length - 1]);      // the run's minutes at the map's minute t
// Phones have little memory (their browsers close a page that takes too much), so there, and only there, the images of a run are opened a few at a time, and when a new run comes the 1 km detail of the one shown is
// let go before the new one's pictures are loaded, and the new one's comes once the old run is gone. The loop plays on; zoomed in it is a little softer for some seconds. Everywhere else both runs are held whole
const PHONE = matchMedia('(pointer: coarse)').matches, OPEN = { soft: 15, sharp: 2 }, STRIP = 400;      // about 100 MB of opened images at most
const FADE = 600;               // ms in which a new run takes over from the one before

// ---- a run's files: read as they come, opened off the page's own thread, put on the graphics chip before a picture is drawn (up)
const inflate = async (u) => new Uint8Array(await new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
const picture = (u) => createImageBitmap(new Blob([u], { type: 'image/webp' }), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
class Run {
  constructor(v, area = false) { Object.assign(this, { v, area, I: null, X: null, WET: null, sharp: [], sharpTo: [], uploads: [], Q: [], NX: null, SC: null, zWas: -1, sqKey: '', sqN: 0, ready: false, gone: false, got: 0, all: 0, tiles: new Map() }); this.alone = new Promise((ok) => { this.go = ok; }); this.done = this.read(); }
  get at() { return this.where || (this.where = frame(this.I.coords)); }      // the map's own script may still be loading when the run is read
  async read() {
    const r = await fetch(`${DATA}/${this.v.index}`); if (!r.ok) throw new Error('radar ' + r.status); this.I = await r.json(); this.I.issued = this.v.issue; for (let i = 0; i <= this.I.n0; i++) this.sharp[i] = this.sharpTo[i] = 0;
    await this.load('soft'); this.ready = true; again(0); if (PHONE) { await this.alone; if (this.gone || this.mute) return; this.uploads.push(() => G.sharpen(this)); } if (!this.v.light) this.fine();
  }
  async fine() {                // the 1 km detail; without it (after three tries) the run is drawn as it is
    for (let k = 0; k < 3 && !this.gone; k++) { try { await this.load('sharp'); return; } catch (e) { console.warn('radar detail', e); await new Promise((ok) => setTimeout(ok, 4000)); } } this.dull = true;
  }
  async load(name) {
    const I = this.I, r = await fetch(`${DATA}/${this.v.base}${(I.files && I.files[name]) || name + '.bin'}`, { signal: AbortSignal.timeout(120e3) }); if (!r.ok) throw new Error('radar ' + r.status); const parts = Object.entries(I[name]).sort((a, b) => a[1][0] - b[1][0]), n = parts.reduce((s, x) => s + x[1][1], 0), buf = new Uint8Array(n), rd = r.body.getReader(), jobs = [], gate = []; let have = 0, k = 0, busy = 0; const turn = async (f) => { if (busy >= OPEN[name]) await new Promise((ok) => gate.push(ok)); else busy++; try { return await f(); } finally { if (gate.length) gate.shift()(); else busy--; } };
    for (;;) { const { done, value } = await rd.read(); if (this.gone) { rd.cancel().catch(() => {}); throw new Error('dropped'); } if (value) { buf.set(value.subarray(0, Math.max(0, n - have)), have); have += value.length; }
      while (k < parts.length && parts[k][1][0] + parts[k][1][1] <= have) { const [id, [o, l]] = parts[k++]; const job = () => this.open(id, buf.slice(o, o + l)).then((f) => new Promise((ok) => { this.uploads.push(...(Array.isArray(f) ? f.slice(0, -1) : []), () => { (Array.isArray(f) ? f[f.length - 1] : f)(); ok(); }); again(0); })); jobs.push(PHONE ? turn(job) : job()); } if (done) break; }
    if (k < parts.length) throw new Error('radar short'); await Promise.all(jobs);
  }
  async open(id, u) {
    const I = this.I, k = +id.slice(1), A = 'TEXTURE_2D_ARRAY';
    if (id === 'motion' || id === 'moved') {      // steps from the cell before (the first of a row: from the row above), low bytes then high bytes
      const y = await inflate(u), h = y.length / 2, m = id === 'motion' ? I.mt : I.dt, f = new Float32Array(h), d = id === 'motion' ? 256 : 4, w = I.motion[0], n = w * I.motion[1]; let up = 0;
      for (let k = 0; k < h; k += n) { let c = 0; for (let i = 0; i < n; i++) { const q = (y[k + i] | y[h + k + i] << 8) << 16 >> 16; c = i % w ? c + q : (i ? up : 0) + q; if (i % w === 0) up = c; const g = k / n; f[((g >> 1) * n + i) * 2 + (g & 1)] = c / d; } }
      return () => { const gl = G.gl; this.X[id === 'motion' ? 'M' : 'D'] = G.tex(gl.TEXTURE_3D, gl.LINEAR); gl.texImage3D(gl.TEXTURE_3D, 0, gl.RG16F, ...I.motion, m[2], 0, gl.RG, gl.FLOAT, f); };
    }
    if (id === 'wet') { const m = this.WET = await inflate(u); return () => { const gl = G.gl; this.X.K = G.tex(gl[A], gl.NEAREST); gl.texImage3D(gl[A], 0, gl.R8, ...I.wet, I.t.length, 0, gl.RED, gl.UNSIGNED_BYTE, m); }; }
    if (id[0] === 'P') { const p = await inflate(u); return () => { const gl = G.gl; if (this.mute) return; gl.bindTexture(gl[A], this.X.P); gl.texSubImage3D(gl[A], 0, 0, 0, k, ...I.table, 1, gl.RG_INTEGER, gl.UNSIGNED_BYTE, p); }; }
    const b = await picture(u);
    if (PHONE && id[0] === 'S') {        // a tall picture goes up a strip a frame
      const o = [], w = b.width; for (let y = 0; y < b.height; y += STRIP) { const h = Math.min(STRIP, b.height - y), c = await createImageBitmap(b, 0, y, w, h, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }); o.push(() => { const gl = G.gl; if (!this.mute) { gl.bindTexture(gl[A], this.X.S); gl.texSubImage3D(gl[A], 0, 0, y, k, w, h, 1, gl.RED, gl.UNSIGNED_BYTE, c); } c.close(); }); } b.close(); o.push(() => { if (!this.mute) this.sharpTo[k] = 1; }); return o;
    }
    return () => { const gl = G.gl; gl.bindTexture(gl[A], this.X[id[0]]); gl.texSubImage3D(gl[A], 0, 0, 0, k, b.width, b.height, 1, gl.RED, gl.UNSIGNED_BYTE, b); b.close(); if (id[0] === 'S') this.sharpTo[k] = 1; };
  }
  up(ms) {                      // what has come onto the graphics chip, for at most ms (one at least)
    if (!this.uploads.length || this.gone) return; G.plain(); if (!this.X) { if (PHONE && !this.area && this !== J && J && J.X) { J.mute = true; if (J.sharp.some((x) => x > 0)) { J.sharpTo.fill(0); return; } G.soften(J); } G.room(this); } const t = performance.now(); do this.uploads.shift()(); while (this.uploads.length && performance.now() - t < ms); G.gl.pixelStorei(G.gl.UNPACK_ALIGNMENT, 4);
  }
  drop() { this.gone = true; this.uploads = []; if (G) G.free(this); }
  // the byte place.bin has for a spot at a step (dry 0; the kind x 64 + possible or falling x 16 + the strength in steps of 5 dBZ), once its tile is here; null until then
  byte(x, y, s) {
    const I = this.I, w = Math.ceil(I.size[0] / 64), k = Math.floor(y / 64) * w + Math.floor(x / 64), a = this.tiles.get(k); if (a) return a[s * 4096 + (y % 64) * 64 + x % 64]; if (this.tiles.has(k)) return null; this.tiles.set(k, null);
    const get = async (o, l) => { const r = await fetch(`${DATA}/${this.v.base}place.bin`, { headers: { Range: `bytes=${o}-${o + l - 1}` } }); if (r.status !== 206) throw new Error('place ' + r.status); return new Uint8Array(await r.arrayBuffer()); };
    get(8 * k, 8).then((b) => { const [o, l] = new Uint32Array(b.buffer); return get(o, l); }).then(inflate).then((a) => { this.tiles.set(k, a); if (TMP.at) pickNow(); }).catch(() => setTimeout(() => this.tiles.delete(k), 5000)); return null;
  }
}
// where a run lies: its corner and size in the map's own measure (coords: west, north, east, south)
const frame = (c) => { const M = maplibregl.MercatorCoordinate, a = M.fromLngLat([c[0], c[1]]), b = M.fromLngLat([c[2], c[3]]); return { x: a.x, y: a.y, w: b.x - a.x, h: b.y - a.y }; };
// an area beside the lower 48: its run, and the newer one that takes its place, both drawn for a moment as the lower 48's are
class Area {
  constructor(e) { Object.assign(this, { e, run: null, next: null, old: null, fadeAt: 0, retry: 0, left: 0 }); }
  drop() { for (const R of [this.run, this.next, this.old]) if (R) R.drop(); this.run = this.next = this.old = null; }
  // in view: what is looked at, half of it or more, or a twelfth of the screen. A corner of it at the edge of the whole country's view is not: nothing of it is loaded or drawn, so it costs the lower 48 nothing
  seen() {
    const b = map.getBounds(), [w, n, e, s] = this.e.coords, y = (a) => Math.log(Math.tan(Math.PI / 4 + clamp(a, -85, 85) * Math.PI / 360)), X = Math.min(e, b.getEast()) - Math.max(w, b.getWest()), Y = y(Math.min(n, b.getNorth())) - y(Math.max(s, b.getSouth()));
    return X > 0 && Y > 0 && (this.held() || X * Y >= 0.5 * (e - w) * (y(n) - y(s)) || X * Y >= (b.getEast() - b.getWest()) * (y(b.getNorth()) - y(b.getSouth())) / 12);
  }
  held() { const c = map.getCenter(), [w, n, e, s] = this.e.coords; return c.lng > w && c.lng < e && c.lat > s && c.lat < n; }      // the middle of the view is in it: it is what is looked at
  // what is asked for: the whole of it when it is what is looked at or near by, else its light one (pipeline/region.py light), a quarter of the size, which is all a wide view can show
  pick() { const e = this.e; return e.lite && !this.held() && map.getZoom() < 4.6 ? { issue: e.issue, light: true, ...e.lite } : e; }
  step(now) {                   // -> what to draw of it: runs, each with its share
    if (!this.seen()) { this.left = this.left || now; if (this.run && now - this.left > (PHONE ? 0 : 60e3)) this.drop(); } else this.left = 0;      // out of view it is let go: at once on a phone, which holds little, elsewhere after a minute
    if (!this.run && !this.seen()) return []; const v = this.pick(), R = this.next || this.run;
    // at the edge of the view it waits for the lower 48, whole and sharp, so it never slows that down
    if (this.seen() && (this.held() || J.sharp.every((x) => x === 1) && !J.uploads.length && !NEW) && !this.next && now > this.retry && (!this.run || Date.parse(v.issue) > Date.parse(this.run.v.issue) || (this.run.v.light && !v.light))) { const N = this.next = new Run(v, true); if (PHONE) N.go(); N.done.catch((x) => { if (this.next === N) this.next = null; N.drop(); this.retry = performance.now() + 15e3; console.warn('radar area', x); }); }
    for (const q of [this.run, this.next]) if (q && q.I) q.up(2);
    if (this.next && this.next.ready && !this.next.uploads.length) { if (this.old) this.old.drop(); this.old = this.run; this.run = this.next; this.next = null; this.fadeAt = now; }
    if (!this.run) return []; const f = clamp((now - this.fadeAt) / FADE, 0, 1); if (f >= 1 && this.old) { this.old.drop(); this.old = null; } this.busy = f < 1 || !!R && !!R.uploads.length;
    this.run.sharp.forEach((x, i) => { if (x < this.run.sharpTo[i]) { this.run.sharp[i] = Math.min(1, x + 1 / 24); this.busy = true; } }); return this.seen() ? [...(this.old ? [[this.old, 1 - f]] : []), [this.run, f]] : [];
  }
}
const AREAS = new Map();
function areas(list) { for (const [k, a] of AREAS) if (!list || !list[k]) { a.drop(); AREAS.delete(k); } for (const [k, e] of Object.entries(list || {})) { const a = AREAS.get(k); if (a) a.e = e; else AREAS.set(k, new Area(e)); } }
function seek() {              // the run the page's data version names, when it is not the one drawn
  if (!want || bad || NEW || performance.now() < retry || (J && Date.parse(want.issue) <= Date.parse(J.v.issue))) return;
  const R = NEW = new Run(want); R.done.catch((e) => { if (NEW === R) NEW = null; if (J === R) J = null; R.drop(); retry = performance.now() + 5000; setTimeout(seek, 5100); console.warn('radar', e); }); if (!J) J = R;
}
// a new run takes over once all that the loop needs of it is on the graphics chip, and the newest scan at 1 km; the two are drawn over each other for a moment, so nothing jumps
function follow() { if (!NEW || !NEW.ready || NEW.uploads.length || !G) return; if (J === NEW) { NEW = null; return; } if (!PHONE && !NEW.sharpTo[NEW.I.n0] && !NEW.dull) return; if (OLD) OLD.drop(); NEW.sharp[NEW.I.n0] = NEW.sharpTo[NEW.I.n0]; OLD = J; J = NEW; NEW = null; fadeAt = performance.now(); }
const can = () => { seek(); return !!bad || !!(J && J.ready && G && !(J === NEW && J.uploads.length)); };      // any moment can be drawn once the run is here

// ---- drawing
const NIGHT = { rain: ['#3f9f52', '#36a852', '#2fb457', '#33c566', '#f2dc3c', '#f7ae2c', '#f2732a', '#e2382a', '#c41d25', '#b0182f', '#a01436', '#93123a', '#93123a'], snow: ['#3e74cf', '#4a84de', '#5a94ea', '#6fa6f3', '#88b8f8', '#a3cafb', '#bedbfd', '#d6e9ff', '#e6f2ff', '#e6f2ff', '#e6f2ff', '#e6f2ff', '#e6f2ff'] };
// brighter on the dark map, where the site's pale greens and blues turn gray (the owner, 2026-12-23); the legend shows the same
const pal = () => ({ rain: S.palette === 'safe' ? PALETTES.safe : S.theme === 'dark' ? NIGHT.rain : PALETTES.standard, snow: S.theme === 'dark' ? NIGHT.snow : PALETTES.snow, ice: PALETTES.ice, hail: PALETTES.hail });
function lut() {
  const dark = S.theme === 'dark', PAL = pal();
  const N = 512, o = new Uint8Array(N * 4 * 4), rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255), lin = (c) => c.map((v) => v ** 2.2);
  ['rain', 'snow', 'ice', 'hail'].forEach((k, r) => { const c = PAL[k].map(rgb); for (let i = 0; i < N; i++) { const d = (i + 0.5) / N * 75, u = clamp((d - 12.5) / 5, 0, 12), j = Math.min(11, Math.floor(u)); let f = u - j; if (k === 'rain' && j === 3 && S.palette !== 'safe') f = clamp((f - 0.25) / 0.5, 0, 1); const a = lin(c[j]), b = lin(c[j + 1]), s = f * f * (3 - 2 * f), m = 0.5 * f + 0.5 * s, x = a.map((v, z) => (v + (b[z] - v) * m) ** (1 / 2.2) * 255), al = (dark ? clamp(0.66 + (d - 10) / 70, 0.66, 0.92) : clamp(0.58 + (d - 10) / 60, 0.58, 0.88)) * 255; o.set([...x, al], (r * N + i) * 4); } }); return o;
}
const VS = HEAD + 'layout(location = 0) in vec3 a; uniform vec4 u_box; uniform vec2 u_sq; out vec2 v; void main() { vec2 c = vec2(gl_VertexID == 1 || gl_VertexID == 2 || gl_VertexID == 4 ? a.z : a.x, a.y + (gl_VertexID == 2 || gl_VertexID == 4 || gl_VertexID == 5 ? 1.0 : 0.0)); v = (c * u_sq - u_box.xy) / u_box.zw; v.y = 1.0 - v.y; gl_Position = vec4(v * 2.0 - 1.0, 0.0, 1.0); }';
const FS = HEAD + `in vec2 v; layout(location = 0) out vec4 o; layout(location = 1) out vec4 o1;
uniform sampler2DArray u_S, u_L, u_O, u_Y; uniform usampler2DArray u_P; uniform sampler3D u_M, u_D;
uniform vec4 u_view; uniform vec2 u_size, u_low, u_types, u_atlas; uniform vec4 u_t; uniform vec3 u_i; uniform vec2 u_w; uniform float u_g; uniform vec2 u_z; uniform sampler2D u_C; uniform sampler2DArray u_K; uniform vec3 u_c; uniform float u_far;   // u_t: T, time a, time b, share of b; u_i: layers a, b, now; u_w: how sharp a and b are; u_g: detail, its place in time; u_z: the motion's place in time; u_c: the curve of the strengths, its rows for the 1 km and the 4 km picture, and how much of the 1 km one; u_far: seen from afar, two reads are enough; u_K: where anything is drawn at all
float cub(sampler2DArray s, vec2 p, vec2 sz, float k) { p -= 0.5; vec2 i = floor(p), f = p - i, f2 = f * f, f3 = f2 * f, w0 = (1.0 - 3.0 * f + 3.0 * f2 - f3) / 6.0, w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0, w3 = f3 / 6.0, w2 = 1.0 - w0 - w1 - w3, g0 = w0 + w1, g1 = w2 + w3, a = (i - 0.5 + w1 / g0) / sz, b = (i + 1.5 + w3 / g1) / sz;
  return g0.y * (g0.x * textureLod(s, vec3(a, k), 0.0).r + g1.x * textureLod(s, vec3(b.x, a.y, k), 0.0).r) + g1.y * (g0.x * textureLod(s, vec3(a.x, b.y, k), 0.0).r + g1.x * textureLod(s, vec3(b, k), 0.0).r); }
float low(sampler2DArray s, vec2 p, float k) { if (u_far > 0.5) { vec2 q = p / u_size, d = 0.3333 / u_low; return 0.5 * (textureLod(s, vec3(q - d, k), 0.0).r + textureLod(s, vec3(q + d, k), 0.0).r); } return cub(s, p / u_size * u_low, u_low, k); }
float fine(vec2 p, float k) { ivec2 b = ivec2(floor(p / 64.0)); if (p.x < 0.0 || p.y < 0.0 || p.x >= u_size.x || p.y >= u_size.y) return 0.0; uvec2 e = texelFetch(u_P, ivec3(b, int(k)), 0).rg; return e.x == 0u ? 0.0 : cub(u_S, vec2(float(e.x) - 1.0, float(e.y)) * 80.0 + 8.0 + p - vec2(b) * 64.0, u_atlas, k); }
vec3 kind(vec2 p, float k) { vec2 q = clamp(p / u_size * u_types, vec2(0.5), u_types - 0.5), s = vec2(u_types.x, u_types.y * 3.0); return vec3(textureLod(u_Y, vec3(q / s, k), 0.0).r, textureLod(u_Y, vec3((q + vec2(0.0, u_types.y)) / s, k), 0.0).r, textureLod(u_Y, vec3((q + vec2(0.0, 2.0 * u_types.y)) / s, k), 0.0).r); }
void main() {
  vec2 p = u_view.xy + vec2(v.x, 1.0 - v.y) * u_view.zw; o = o1 = vec4(0.0); if (p.x < 0.0 || p.y < 0.0 || p.x > u_size.x || p.y > u_size.y) return;
  if (max(textureLod(u_K, vec3(p / u_size, u_i.x), 0.0).r, textureLod(u_K, vec3(p / u_size, u_i.y), 0.0).r) == 0.0) return;      // dry far around, at both times
  vec2 m = textureLod(u_M, vec3(p / u_size, u_z.x), 0.0).rg, a = p + m * (u_t.y - u_t.x), b = p + m * (u_t.z - u_t.x); float f = u_t.w, z;
  float s = mix(low(u_O, a, u_i.x), low(u_O, b, u_i.y), f); if (s < 0.008) return;
  if (u_t.x <= 0.0) {
    z = mix(mix(u_w.x < 1.0 ? low(u_L, a, u_i.x) : 0.0, u_w.x > 0.0 ? fine(a, u_i.x) : 0.0, u_w.x), mix(u_w.y < 1.0 ? low(u_L, b, u_i.y) : 0.0, u_w.y > 0.0 ? fine(b, u_i.y) : 0.0, u_w.y), f);
  } else {
    vec2 q = p - textureLod(u_D, vec3(p / u_size, u_z.y), 0.0).rg; z = mix(low(u_L, a, u_i.x), low(u_L, b, u_i.y), f);
    if (u_g * u_w.x > 0.004) z += u_g * u_w.x * (fine(q, u_i.z) - low(u_L, q, u_i.z));
  }
  float cx = (clamp(z, 0.0, 1.0) * 26.0 + 0.5) / 27.0; z += mix(textureLod(u_C, vec2(cx, u_c.y), 0.0).r, textureLod(u_C, vec2(cx, u_c.x), 0.0).r, u_c.z) / 65.0;
  vec3 k = mix(kind(a, u_i.x), kind(b, u_i.y), f); o = vec4(clamp((10.0 + z * 65.0) / 75.0, 0.0, 1.0), s, k.xy); o1 = vec4(k.z, 0.0, 0.0, 1.0); }`;
const CS = HEAD + `in vec2 v; out vec4 o; uniform sampler2D u_d, u_e, u_l; uniform float u_k, u_z, u_soft, u_a; uniform vec2 u_c;
vec4 col(float x, float row) { return texture(u_l, vec2(x, (row + 0.5) / 4.0)); }
void main() {
  vec4 y = texture(u_d, v); if (y.y == 0.0) discard; vec2 n = u_soft * 0.85 * u_c; vec4 c = u_soft < 0.02 ? y : 0.25 * (texture(u_d, v + n) + texture(u_d, v - n) + texture(u_d, v + vec2(n.x, -n.y)) + texture(u_d, v + vec2(-n.x, n.y))); if (c.y < 0.012) discard;
  float w = max(fwidth(y.z), 0.02), sn = smoothstep(0.5 - max(0.1, w), 0.5 + max(0.1, w), y.z), ic = smoothstep(0.44, 0.56, y.w), x = c.x, d = x * 75.0, hl = smoothstep(0.15, 0.35, texture(u_e, v).r) * smoothstep(38.0, 42.0, d) * (1.0 - sn);      // hail in magenta from 40 dBZ
  vec4 k = mix(mix(mix(col(x, 0.0), col(x, 1.0), sn), col(x, 2.0), ic), col(x, 3.0), hl);
  // light from the upper left on the reflectivity as if it were ground: cores stand up, light rain stays flat
  vec2 r = vec2(-1.3, 1.3) * u_c; float g = (texture(u_d, v + r).x - texture(u_d, v - r).x) * 75.0, s = clamp(g * u_k, -1.0, 1.0) * smoothstep(16.0, 34.0, d); k.rgb = s > 0.0 ? mix(k.rgb, vec3(1.0), s * 0.26) : k.rgb * (1.0 + s * 0.30);
  float a = k.a * smoothstep(0.012, 0.95, c.y) * mix(1.0, 0.62, clamp((u_z - 10.0) / 4.0, 0.0, 1.0)) * u_a; o = vec4(k.rgb * a, a); }`;
const RS = HEAD + `in vec2 v; layout(location = 0) out vec4 o; layout(location = 1) out vec4 o1; uniform sampler2D u_d0, u_e0, u_d1, u_e1; uniform sampler3D u_M; uniform vec4 u_view, u_v0, u_v1, u_t; uniform vec2 u_size;
void main() { vec2 p = u_view.xy + vec2(v.x, 1.0 - v.y) * u_view.zw, m = textureLod(u_M, vec3(p / u_size, u_t.w), 0.0).rg, a = (p + m * u_t.x - u_v0.xy) / u_v0.zw, b = (p + m * u_t.y - u_v1.xy) / u_v1.zw; a.y = 1.0 - a.y; b.y = 1.0 - b.y;
  o = mix(texture(u_d0, a), texture(u_d1, b), u_t.z); if (o.g == 0.0) { o1 = vec4(0.0); return; } o1 = mix(texture(u_e0, a), texture(u_e1, b), u_t.z); }`;
const AV = `#version 300 es
precision highp float; precision highp sampler2D; in vec4 a; in vec4 b; uniform mat4 u_m; uniform float u_dx, u_t, u_own; uniform vec2 u_px; uniform highp sampler3D u_v; out vec2 v;
vec2 mot(vec2 p) { return textureLod(u_v, vec3(p, u_t), 0.0).rg; }        // pixels of 1 km a minute
void main() { vec2 m = mot(b.zw); float n = length(m), z = mix(0.75, 1.25, clamp(n * a.w / 30.0, 0.0, 1.0)) * mix(1.0, smoothstep(0.0, 0.05, n), u_own); vec2 d = n > 0.001 ? vec2(m.x, -m.y) / n : vec2(0.0, 1.0), q = a.xy * z; vec4 c = u_m * vec4(b.x + u_dx, b.y, 0.0, 1.0); v = a.xy * vec2(0.5, -0.5) + 0.5; gl_Position = vec4(c.xy + (d * q.y + vec2(d.y, -d.x) * q.x) * u_px * c.w, c.zw); }`;
const FULL = '#version 300 es\nin vec4 a; uniform mat4 u_m; uniform vec4 u_q; out vec2 v; void main() { v = a.zw; gl_Position = u_q.z == 0.0 ? vec4(a.xy, 0.0, 1.0) : u_m * vec4(u_q.x + a.z * u_q.z, u_q.y + (1.0 - a.w) * u_q.w, 0.0, 1.0); }', TEX = (k) => `#version 300 es\nprecision mediump float; in vec2 v; out vec4 o; uniform sampler2D u_s; void main() { o = texture(u_s, v)${k}; }`;
// how fine the storms are drawn, as a share of the screen's points each way: all of them, or 0.7 where the graphics chip is slow (next to nothing is lost). The map's lines and names are not touched
let detail = matchMedia('(pointer: coarse)').matches ? 0.7 : 1, pace = 16.7, before = 0, count = 0;
function setup(gl) {
  const M = maplibregl.MercatorCoordinate;
  const prog = (v, f) => { const p = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(x)); gl.attachShader(p, x); } gl.bindAttribLocation(p, 0, 'a'); gl.linkProgram(p); const u = {}; for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) { const n = gl.getActiveUniform(p, i).name; u[n] = gl.getUniformLocation(p, n); } return { p, u }; };
  const P1 = prog(VS, FS), P2 = prog(VS, CS), P4 = prog(VS, RS), C = prog(FULL, TEX('')), Y = prog(AV, TEX(' * 0.75')), full = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, full); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 0, 0, 1, -1, 1, 0, -1, 1, 0, 1, 1, 1, 1, 1]), gl.STATIC_DRAW);
  const tex = (target, filter) => { const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(target, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, filter], [gl.TEXTURE_MAG_FILTER, filter], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_R, gl.CLAMP_TO_EDGE]]) gl.texParameteri(target, k, v); return t; };
  const plain = () => { gl.activeTexture(gl.TEXTURE0); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); };
  const bind = (n, k, target, t) => { gl.activeTexture(gl.TEXTURE0 + k); gl.bindTexture(target, t); gl.uniform1i(n, k); }, flat = () => { gl.disable(gl.DEPTH_TEST); gl.disable(gl.STENCIL_TEST); gl.disable(gl.CULL_FACE); gl.disable(gl.SCISSOR_TEST); gl.colorMask(true, true, true, true); gl.clearColor(0, 0, 0, 0); };
  const A2 = gl.TEXTURE_2D_ARRAY, D3 = gl.TEXTURE_3D, D2 = gl.TEXTURE_2D, lt = tex(D2, gl.LINEAR), setLut = () => { plain(); gl.bindTexture(D2, lt); gl.texImage2D(D2, 0, gl.RGBA, 512, 4, 0, gl.RGBA, gl.UNSIGNED_BYTE, lut()); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4); };
  const slot = (w, h) => { const o = { w, h, f: gl.createFramebuffer() }; gl.bindFramebuffer(gl.FRAMEBUFFER, o.f); ['d', 'e'].forEach((k, i) => { o[k] = tex(D2, gl.LINEAR); gl.texStorage2D(D2, 1, gl.RGBA8, w, h); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0 + i, D2, o[k], 0); }); gl.drawBuffers([gl.COLOR_ATTACHMENT0, gl.COLOR_ATTACHMENT1]); return o; }, drop = (o) => { if (o) { gl.deleteFramebuffer(o.f); gl.deleteTexture(o.d); gl.deleteTexture(o.e); } };
  const POOL = [], take = (w, h) => { const i = POOL.findIndex((o) => o.w === w && o.h === h); return i < 0 ? slot(w, h) : POOL.splice(i, 1)[0]; }, give = (o) => { if (!o) return; POOL.push(o); const same = POOL.filter((q) => q.w === o.w && q.h === o.h), x = same.length > 2 ? same[0] : POOL.length > 5 ? POOL[0] : null; if (x) { POOL.splice(POOL.indexOf(x), 1); drop(x); } },      // two of a size are kept, so an area's do not push out the lower 48's
    reset = (R) => { R.Q.splice(0).forEach(give); give(R.NX); R.NX = null; };
  const arr = (f, w, h, k, filter = gl.LINEAR) => { const t = tex(A2, filter); gl.texStorage3D(A2, 1, f, w, h, k); return t; };
  const sharpen = (R) => { const I = R.I; for (const n of ['S', 'P']) if (R.X[n]) gl.deleteTexture(R.X[n]); R.X.S = arr(gl.R8, ...I.atlas, I.n0 + 1); R.X.P = arr(gl.RG8UI, ...I.table, I.n0 + 1, gl.NEAREST); };      // room for the 1 km detail
  const soften = (R) => { for (const n of ['S', 'P']) if (R.X[n]) gl.deleteTexture(R.X[n]); R.X.S = arr(gl.R8, 1, 1, 1, gl.NEAREST); R.X.P = arr(gl.RG8UI, 1, 1, 1, gl.NEAREST); };                                         // the 1 km detail let go
  const room = (R) => { const I = R.I, n = I.t.length; R.X = { S: null, P: null, L: arr(gl.R8, ...I.low, n), O: arr(gl.R8, ...I.low, n), Y: arr(gl.R8, I.types[0], I.types[1] * 3, n), C: tex(D2, gl.LINEAR) }; gl.texImage2D(D2, 0, gl.R16F, 27, I.curve.length, 0, gl.RED, gl.FLOAT, new Float32Array(I.curve.flat())); (PHONE ? soften : sharpen)(R); };
  const free = (R) => { reset(R); drop(R.SC); R.SC = null; if (R.X) for (const t of Object.values(R.X)) gl.deleteTexture(t); R.X = null; if (R.SQ) { gl.deleteVertexArray(R.SQ); gl.deleteBuffer(R.sqBuf); R.SQ = null; } };
  function squares(R, u, V, t0, t1) {       // the squares with weather at any kept time from just before t0 to just after t1, as instances
    const I = R.I; let i = 0, j = I.t.length - 1; while (i < j && I.t[i + 1] <= t0) i++; while (j > i && I.t[j - 1] >= t1) j--; const key = i + '-' + j;
    if (key !== R.sqKey || !R.SQ) { R.sqKey = key; const [w, h] = I.wet, n = w * h, m = new Uint8Array(n), o = []; for (let k = i; k <= j; k++) for (let q = 0; q < n; q++) m[q] |= R.WET[k * n + q]; for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (m[y * w + x]) { const a = x; while (x < w && m[y * w + x]) x++; o.push(a, y, x); } R.sqN = o.length / 3; if (!R.SQ) { R.SQ = gl.createVertexArray(); R.sqBuf = gl.createBuffer(); } gl.bindVertexArray(R.SQ); gl.bindBuffer(gl.ARRAY_BUFFER, R.sqBuf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(o), gl.DYNAMIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0); gl.vertexAttribDivisor(0, 1); }
    gl.bindVertexArray(R.SQ); gl.uniform4f(u.u_box, ...V); gl.uniform2f(u.u_sq, I.size[0] / I.wet[0], I.size[1] / I.wet[1]); gl.drawArraysInstanced(gl.TRIANGLES, 0, 6, R.sqN); gl.bindVertexArray(null);
  }
  // the storms of a run at its minute t over the area V (pixels of 1 km: x, y, across, down), into F (only the rows y0 to y1 when given): everything that is costly
  function values(R, t, V, F, w2, h2, w, y0 = 0, y1 = 0) {
    const I = R.I, X = R.X, u = P1.u; let i = I.t.length - 2; while (i > 0 && I.t[i] > t) i--; if (t <= 0 && i >= I.n0) i = I.n0 - 1; const a = I.t[i], b = I.t[i + 1], s = clamp((t - a) / (b - a), 0, 1);
    gl.disable(gl.BLEND); gl.bindFramebuffer(gl.FRAMEBUFFER, F); gl.viewport(0, 0, w2, h2); if (y1 > y0) { gl.enable(gl.SCISSOR_TEST); gl.scissor(0, y0, w2, y1 - y0); } gl.useProgram(P1.p); [['S', A2], ['P', A2], ['L', A2], ['O', A2], ['Y', A2], ['M', D3], ['D', D3], ['C', D2], ['K', A2]].forEach(([n, k], q) => bind(u['u_' + n], q, k, X[n]));
    gl.clear(gl.COLOR_BUFFER_BIT); gl.uniform4f(u.u_view, ...V); gl.uniform2f(u.u_size, ...I.size); gl.uniform2f(u.u_low, ...I.low); gl.uniform2f(u.u_types, ...I.types); gl.uniform2f(u.u_atlas, ...I.atlas); gl.uniform4f(u.u_t, t, a, b, s); gl.uniform3f(u.u_i, i, i + 1, I.n0);
    const past = t <= 0, km = V[2] / w, near = clamp((3 - km) / 1.2, 0, 1), wa = near * (past ? R.sharp[i] : R.sharp[I.n0]), wb = past ? near * R.sharp[i + 1] : 0, nc = I.curve.length / 2, row = 2 * (i + s) + 0.5, at = (m) => ((t - m[0]) / m[1] + 0.5) / m[2];      // the 1 km pictures are read only where a point on the screen is under 3 km
    gl.uniform2f(u.u_w, wa, wb); gl.uniform1f(u.u_far, km > 3 ? 1 : 0); gl.uniform3f(u.u_c, row / nc / 2, (row + nc) / nc / 2, past ? wa + (wb - wa) * s : wa); gl.uniform1f(u.u_g, past ? 0 : I.g[i] + (I.g[i + 1] - I.g[i]) * s); gl.uniform2f(u.u_z, at(I.mt), at(I.dt)); squares(R, u, V, t, t); gl.disable(gl.SCISSOR_TEST);
  }
  // While it plays, a full picture is worked out about ten times a second, a strip in every frame, for a moment a little ahead and an area a little larger than the screen; every frame in between is two of those
  // slid along the storms' motion to its own moment (and to where the map has been dragged since). Until two are ready (at the start, after a jump in time, while zooming) each frame is worked out in full
  function slide(R, t, V, w2, h2, w, step, parts) {
    const Q = R.Q, end = R.I.t[R.I.t.length - 1], ww = Math.ceil(w2 * 1.2), hh = Math.ceil(h2 * 1.2), fits = (o) => V[0] >= o.V[0] && V[1] >= o.V[1] && V[0] + V[2] <= o.V[0] + o.V[2] && V[1] + V[3] <= o.V[1] + o.V[3] && o.w === ww && o.h === hh, z = V[2] / w; if (Math.abs(z / R.zWas - 1) > 1e-6) { R.zWas = z; reset(R); return false; }
    if (!Q.every(fits) || (R.NX && !fits(R.NX)) || (Q.length && (t < Q[0].T - 2 * step || t > Q[Q.length - 1].T + step)) || (R.NX && !Q.length && (t < R.NX.T - 2 * step || t > R.NX.T + step))) reset(R); while (Q.length > 1 && t > Q[1].T) give(Q.shift());
    const last = Q.length ? Q[Q.length - 1].T : t; if (!R.NX && Q.length < 3 && last < end - 1e-6) { const N = R.NX = take(ww, hh); N.T = Math.min(end, Math.max(last, t - step) + step); N.V = [V[0] - V[2] * 0.1, V[1] - V[3] * 0.1, V[2] * 1.2, V[3] * 1.2]; N.row = 0; }
    if (R.NX) { const N = R.NX, y = Math.min(hh, N.row + Math.ceil(hh / parts)); values(R, N.T, N.V, N.f, ww, hh, w * 1.2, N.row, y); N.row = y; if (y >= hh) { Q.push(N); R.NX = null; } } if (Q.length < 2 || t < Q[0].T || t > Q[1].T) return false;
    const [a, b] = Q, u = P4.u, I = R.I; gl.bindFramebuffer(gl.FRAMEBUFFER, R.SC.f); gl.viewport(0, 0, w2, h2); gl.disable(gl.BLEND); gl.clear(gl.COLOR_BUFFER_BIT); gl.useProgram(P4.p); bind(u.u_d0, 0, D2, a.d); bind(u.u_e0, 1, D2, a.e); bind(u.u_d1, 2, D2, b.d); bind(u.u_e1, 3, D2, b.e); bind(u.u_M, 4, D3, R.X.M);
    gl.uniform4f(u.u_view, ...V); gl.uniform4f(u.u_v0, ...a.V); gl.uniform4f(u.u_v1, ...b.V); gl.uniform2f(u.u_size, ...I.size); gl.uniform4f(u.u_t, a.T - t, b.T - t, clamp((t - a.T) / Math.max(1e-6, b.T - a.T), 0, 1), ((t - I.mt[0]) / I.mt[1] + 0.5) / I.mt[2]); squares(R, u, V, a.T, b.T); return true;
  }
  const Z = { t: null, f: null, w: 0, h: 0 }, O = { t: null, f: gl.createFramebuffer(), w: 0, h: 0, box: null }, L = {}, px = new Uint8Array(4), one = slot(1, 1), ic = document.createElement('canvas'); ic.width = ic.height = 64;
  { const x = ic.getContext('2d'); x.scale(64 / 48, 64 / 48); x.fillStyle = '#fff'; x.strokeStyle = 'rgba(0,0,0,.85)'; x.lineWidth = 2.5; x.lineJoin = 'round'; x.beginPath(); [[24, 3], [37, 22], [28, 22], [28, 45], [20, 45], [20, 22], [11, 22]].forEach((p, i) => x[i ? 'lineTo' : 'moveTo'](...p)); x.closePath(); x.stroke(); x.fill(); }
  const arrow = tex(D2, gl.LINEAR); plain(); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); gl.texImage2D(D2, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, ic); gl.generateMipmap(D2); gl.texParameteri(D2, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); plain(); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4); const put = new Map();
  const world = () => Math.round((map.getCenter().lng + 95) / 360);
  // the area on the screen in pixels of 1 km; box: the same in the map's own measure when the map is tilted or turned, and the picture is laid on it
  function area(Rs) {
    const c = map.getCanvas(), w = c.clientWidth || c.width, h = c.clientHeight || c.height, dx = world(), at = (x, y) => { const m = M.fromLngLat(map.unproject([x, y])); return [m.x - dx, m.y]; }, tilt = map.getPitch() || map.getBearing(), q = (tilt ? [[0, 0], [w, 0], [0, h], [w, h]] : [[0, 0], [w, h]]).map((p) => at(...p)); let x0 = Math.min(...q.map((p) => p[0])), x1 = Math.max(...q.map((p) => p[0])), y0 = Math.min(...q.map((p) => p[1])), y1 = Math.max(...q.map((p) => p[1]));
    if (tilt) { const F = Rs.map(([R]) => R.at), a = Math.min(...F.map((f) => f.x)), b = Math.max(...F.map((f) => f.x + f.w)), c = Math.min(...F.map((f) => f.y)), d = Math.max(...F.map((f) => f.y + f.h)); x0 = Math.max(x0, a - 0.01); x1 = Math.max(x0 + 1e-6, Math.min(x1, b + 0.01)); y0 = Math.max(y0, c - 0.01); y1 = Math.max(y0 + 1e-6, Math.min(y1, d + 0.01)); } return { w, h, of: (R) => { const [sx, sy] = R.I.size, f = R.at; return [(x0 - f.x) / f.w * sx, (y0 - f.y) / f.h * sy, (x1 - x0) / f.w * sx, (y1 - y0) / f.h * sy]; }, box: tilt ? [x0 + dx, y0, x1 - x0, y1 - y0] : null };
  }
  return { gl, tex, plain, flat, room, soften, sharpen, free, setLut, reset,
    radar(Rs) {                 // the radar at the moment shown into its own picture (O): the values first, no finer than two points a cell, then the colors. Rs: the runs drawn, each with its share
      const { w: cw, h: ch, of, box } = area(Rs), w = Math.max(16, Math.round(cw * detail)), h = Math.max(16, Math.round(ch * detail)), z = map.getZoom(); O.box = box; flat();
      if (O.w !== w || O.h !== h) { if (O.t) gl.deleteTexture(O.t); O.t = tex(D2, gl.LINEAR); gl.texStorage2D(D2, 1, gl.RGBA8, O.w = w, O.h = h); gl.bindFramebuffer(gl.FRAMEBUFFER, O.f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, D2, O.t, 0); } gl.bindFramebuffer(gl.FRAMEBUFFER, O.f); gl.clear(gl.COLOR_BUFFER_BIT);
      for (const [R, share] of Rs) {
        let V = of(R), pw = w, ph = h, px = 0, py = 0;
        if (R.area) {             // an area beside the lower 48 works on the piece of the screen it is on (to 32 points), not on all of it: a corner in view costs a corner
          const [sx, sy] = R.I.size, g = 32, lo = (a) => Math.floor(clamp(a, 0, 1e6) / g) * g, hi = (a, m) => Math.min(m, Math.ceil(a / g) * g), X0 = lo(-V[0] / V[2] * w), X1 = hi((sx - V[0]) / V[2] * w, w), Y0 = lo(-V[1] / V[3] * h), Y1 = hi((sy - V[1]) / V[3] * h, h); if (X1 <= X0 || Y1 <= Y0) continue;
          V = [V[0] + X0 / w * V[2], V[1] + Y0 / h * V[3], (X1 - X0) / w * V[2], (Y1 - Y0) / h * V[3]]; pw = X1 - X0; ph = Y1 - Y0; px = X0; py = h - Y1;
        }
        const f = Math.min(1, 2 * V[2] / pw), w2 = Math.max(16, Math.ceil(pw * f)), h2 = Math.max(16, Math.ceil(ph * f));
        const t = vt(S.T, R), end = R.I.t[R.I.t.length - 1]; if (!R.SC || R.SC.w !== w2 || R.SC.h !== h2) { drop(R.SC); R.SC = slot(w2, h2); }
        const going = S.playing && t < end - 1e-6, parts = 6; if (!going) reset(R); if (!going || !slide(R, t, V, w2, h2, pw, clamp(0.03 * S.speed * clamp(pace, 8, 50) * (parts + 1), 1.5, 14), parts)) values(R, t, V, R.SC.f, w2, h2, pw);
        const c = P2.u; gl.bindFramebuffer(gl.FRAMEBUFFER, O.f); gl.viewport(px, py, pw, ph); gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); gl.blendFunc(gl.ONE, gl.ONE); gl.useProgram(P2.p); bind(c.u_d, 0, D2, R.SC.d); bind(c.u_e, 1, D2, R.SC.e); bind(c.u_l, 2, D2, lt); gl.uniform2f(c.u_c, Math.max(1, V[2] / pw) / V[2], Math.max(1, V[3] / ph) / V[3]);
        gl.uniform1f(c.u_k, t <= 0 ? 0.11 : 0.11 - 0.06 * Math.min(1, t / 30)); gl.uniform1f(c.u_z, z); gl.uniform1f(c.u_soft, clamp((z - 6.6) / 1.6, 0, 1)); gl.uniform1f(c.u_a, share); squares(R, c, V, t, t);
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, gl.canvas.width, gl.canvas.height); gl.activeTexture(gl.TEXTURE0); },
    put(...T_) {                // whole pictures over each other, on the canvas; the radar's own (null) laid on the map when that is tilted
      gl.useProgram(C.p); gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, full); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0); flat(); gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.activeTexture(gl.TEXTURE0); gl.uniform1i(C.u.u_s, 0);
      for (const t of T_) { const box = !t && O.box; gl.uniform4f(C.u.u_q, ...(box || [0, 0, 0, 0])); if (box) gl.uniformMatrix4fv(C.u.u_m, false, mat); gl.bindTexture(D2, t || O.t); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); } },
    // the motion arrows: the lower 48's (its list) and those of each area drawn (its own, in its index), each turned by the motion of the run it belongs to. An area's picture comes to rest within two hours, and its storms are taken to go on as they went in the hour before (within 45 degrees nine times in ten 5 hours on; RESEARCH 77)
    arrows(m) { if (!ARROWS) return; if (J && J.X) this.turn(m, 'lower48', J, ARROWS, 0); for (const [k, a] of AREAS) if (a.run && a.run.X && a.run.I.arrows && a.seen()) this.turn(m, k, a.run, a.run.I.arrows, 1); },
    turn(m, key, R, list, own) {
      if (!list.length || !R.X.M) return; let q = put.get(key); if (!q) put.set(key, q = { b: gl.createBuffer(), of: null, n: 0 }); gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, q.b); const at = R.at, I = R.I;
      if (q.of !== list) { q.of = list; const o = []; for (const [lon, lat] of list) { const c = M.fromLngLat([lon, lat]), k = 40075017 * Math.cos(lat * Math.PI / 180) * at.w / I.size[0] / 60, X = (c.x - at.x) / at.w, Q = (c.y - at.y) / at.h; if (X > 0 && Q > 0 && X < 1 && Q < 1) for (const [i, j] of [[-1, -1], [1, -1], [-1, 1], [1, -1], [1, 1], [-1, 1]]) o.push(i, j, 0, k, c.x, c.y, X, Q); } gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(o), gl.STATIC_DRAW); q.n = o.length / 8; }
      const u = Y.u, c = gl.canvas, lb = gl.getAttribLocation(Y.p, 'b'); gl.useProgram(Y.p); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0); gl.enableVertexAttribArray(lb); gl.vertexAttribPointer(lb, 4, gl.FLOAT, false, 32, 16);
      gl.uniformMatrix4fv(u.u_m, false, m); gl.uniform1f(u.u_own, own); gl.uniform1f(u.u_dx, world()); gl.uniform1f(u.u_t, (((own ? Math.min(vt(S.T, R), 0) : T) - I.mt[0]) / I.mt[1] + 0.5) / I.mt[2]); gl.uniform2f(u.u_px, 14.5 / (c.clientWidth || c.width), 14.5 / (c.clientHeight || c.height)); bind(u.u_v, 1, D3, R.X.M); bind(u.u_s, 0, D2, arrow);
      flat(); gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.drawArrays(gl.TRIANGLES, 0, q.n); gl.disableVertexAttribArray(lb); gl.activeTexture(gl.TEXTURE0); },
    small(scale, draw) {
      const w = Math.max(16, Math.round(gl.canvas.width * scale)), h = Math.max(16, Math.round(gl.canvas.height * scale)); if (Z.w !== w || Z.h !== h) { if (Z.t) gl.deleteTexture(Z.t); Z.f = Z.f || gl.createFramebuffer(); Z.t = tex(D2, gl.LINEAR); gl.texStorage2D(D2, 1, gl.RGBA8, Z.w = w, Z.h = h); gl.bindFramebuffer(gl.FRAMEBUFFER, Z.f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, D2, Z.t, 0); }
      gl.bindFramebuffer(gl.FRAMEBUFFER, Z.f); gl.viewport(0, 0, w, h); flat(); gl.clear(gl.COLOR_BUFFER_BIT); draw(); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, gl.canvas.width, gl.canvas.height); this.put(Z.t); },
    wipe() { flat(); gl.clear(gl.COLOR_BUFFER_BIT); }, L,
    keep(k) { gl.activeTexture(gl.TEXTURE0); L[k] = L[k] || tex(D2, gl.NEAREST); gl.bindTexture(D2, L[k]); const w = gl.canvas.width, h = gl.canvas.height; if (L[k].w === w && L[k].h === h) gl.copyTexSubImage2D(D2, 0, 0, 0, 0, 0, w, h); else { gl.copyTexImage2D(D2, 0, gl.RGBA, 0, 0, w, h, 0); L[k].w = w; L[k].h = h; } return L[k]; },
    cell(lat, lon, R = J) { const c = M.fromLngLat([lon, lat]), [sx, sy] = R.I.size, f = R.at, x = Math.floor((c.x - f.x) / f.w * sx), y = Math.floor((c.y - f.y) / f.h * sy); return x < 0 || y < 0 || x >= sx || y >= sy ? null : [x, y]; },
    read(x, y, t, R = J) { flat(); values(R, t, [x, y, 1, 1], one.f, 1, 1, 1); const o = []; for (const k of [0, 1]) { gl.bindFramebuffer(gl.FRAMEBUFFER, one.f); gl.readBuffer(gl.COLOR_ATTACHMENT0 + k); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); o.push(...[...px].map((v) => v / 255)); } gl.readBuffer(gl.COLOR_ATTACHMENT0); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, gl.canvas.width, gl.canvas.height); gl.activeTexture(gl.TEXTURE0); map.painter.context.setDirty(); map.painter.setBaseState(); return o; } };
}
// the pace of the pictures while it plays; where the graphics chip cannot keep up, the storms are drawn on fewer points, and stay so
function timing() { const now = performance.now(), dt = now - before; before = now; if (!S.playing) { count = 0; return; } if (dt > 200) return; pace += (dt - pace) * 0.08; if (detail === 1 && ++count > 90 && pace > 28) detail = 0.7; }

function ready(gl) { if (G && G.gl === gl) return; G = setup(gl); lutKey = ''; still = null; gl.canvas.addEventListener('webglcontextlost', () => { G = null; still = null; for (const R of [J, OLD, NEW, ...[...AREAS.values()].flatMap((a) => [a.run, a.next, a.old])]) if (R) { R.gone = true; R.X = null; } J = OLD = NEW = null; for (const a of AREAS.values()) a.run = a.next = a.old = null; }, { once: true }); }
const topmost = () => { const o = map.getLayersOrder(), yes = o[o.length - 1] === 'radar-top'; if (!yes && map.getLayer('radar-top')) setTimeout(() => map.getLayer('radar-top') && map.moveLayer('radar-top'), 0); return yes; };
// what moves, between what is under it and what is over it: the radar and its arrows, or another layer's own drawing (between)
function together(gl) { G.wipe(); G.put(G.L.under); if (mid) mid(gl, mat); else { if (drawn) G.put(null); G.arrows(mat); } G.put(G.L.over); }

// ---- what app.js calls
return {
  pal, can, query: '&pic=1', get bad() { return bad; }, get issued() { return J && J.I && J.I.issued; },
  // the version of the site's data to show: the newest, with the times and the motion of the radar run its picture is of, so that the map's clock and every view that follows it stay on one run
  async manifest() {
    const get = async (m) => { const r = await fetch(`${API}/v1/manifest${m ? '?m=' + m : ''}`); if (!r.ok) throw new Error('meta ' + r.status); return r.json(); }, M = await get(), F = M.field; if (!F) { if (!J) { bad = 'The radar is not available right now. Try again in a few minutes.'; notice(''); } return M; }
    if (bad) { bad = ''; notice(''); } if (!J && !want && mapLoading) { want = F; seek(); }      // the first run is fetched at once
    if (F.issue === M.issued) return M; const o = await get(F.rev).catch(() => null); return o && o.issued === F.issue ? { ...o, rev: M.rev, manifest: M.manifest, sat: M.sat, snowmap: M.snowmap, storemap: M.storemap, regions: M.regions, field: F } : M;
  },
  want(meta) { if (meta && meta.field) want = meta.field; if (meta) areas(meta.regions); },
  start: () => seek(),
  stage(meta) { this.want(meta); if (!want || bad) return true; seek(); if (!S.playing) this.show(); return !!J && J.ready && J.v.issue === want.issue; },
  // The map draws itself only when it changes. While it stands still, what is under the radar and what is over it (names, alert outlines, arrows) are kept as two pictures, and each picture of
  // the loop is those two with the radar between them (show). While the map moves, the radar is drawn within the map as any layer.
  pre(gl, m) {                 // before the map draws: what has come onto the graphics chip, then the radar into its own picture. Playing or not, a picture is wanted
    if (bad) return; if (!J || !J.I) { seek(); return; } mat = m; ready(gl);
    const lk = S.theme + S.palette; if (lk !== lutKey) { lutKey = lk; G.setLut(); } for (const R of new Set([J, NEW])) if (R && R.I) R.up(R === J && !drawn ? 12 : 2); follow(); timing(); gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    let more = [J, NEW].some((R) => R && R.uploads.length); if (!can()) { drawn = false; again(more ? 0 : 60); return; } const now = performance.now(), f = OLD ? clamp((now - fadeAt) / FADE, 0, 1) : 1; if (f >= 1 && OLD) { OLD.drop(); OLD = null; } if (PHONE && J && !OLD && NEW !== J) J.go();
    J.sharp.forEach((x, i) => { if (x < J.sharpTo[i]) { J.sharp[i] = Math.min(1, x + 1 / 24); more = true; } else if (x > J.sharpTo[i]) { J.sharp[i] = Math.max(0, x - 1 / 12); more = true; } }); T = vt(S.T); const beside = [...AREAS.values()].flatMap((a) => a.step(now)); if (beside.length) { G.plain(); G.gl.pixelStorei(G.gl.UNPACK_ALIGNMENT, 4); } G.radar([...(OLD ? [[OLD, 1 - f], [J, f]] : [[J, 1]]), ...beside]); drawn = true; for (const a of AREAS.values()) if (a.busy || (a.next && a.seen())) more = true; if (OLD || more) again(16); else if (NEW) again(100);
  },
  render(gl, m) {              // in the map's own drawing, under the names
    mid = null; if (!J || !G) return; still = null; taking = topmost() && !map.isMoving(); if (!taking) { mat = m; if (drawn) G.put(null); G.arrows(m); return; }
    G.keep('under'); G.wipe(); mat = Float64Array.from(m);
  },
  // the same for another layer that moves (the clouds): draw(gl, matrix) draws it on the canvas, over the map's water whether the map stands still or not (flat: the water is in the depth buffer). prepare(gl) comes before each picture drawn without the map
  between(gl, m, draw, prepare) {
    ready(gl); still = null; taking = topmost() && !map.isMoving(); mid = null; if (!taking) { G.flat(); draw(gl, m); return; } mid = draw; before_ = prepare; G.keep('under'); G.wipe(); mat = Float64Array.from(m);
  },
  // draw() on a smaller picture (scale: its points each way as a share of the canvas's), stretched over the canvas
  smaller(gl, scale, draw) { G.small(scale, draw); },
  top: { id: 'radar-top', type: 'custom', renderingMode: '2d', render(gl) {        // after everything else: what was drawn over the radar is kept, then all three are put together
    if (!taking || !G) return; taking = false; G.keep('over'); together(gl); still = [gl.canvas.width, gl.canvas.height];
  } },
  stale() { still = null; mid = null; },     // another layer is to be drawn
  show() {                     // the moment S.T on the map: without the map drawing itself when it stands still
    if (!map) return; if (!G || !still || map.isMoving() || map._frameRequest) { map.triggerRepaint(); return; } const gl = G.gl, c = gl.canvas; if (still[0] !== c.width || still[1] !== c.height || gl.isContextLost()) { map.triggerRepaint(); return; }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); if (mid) before_(gl); else this.pre(gl, mat); if (!G) return; together(gl); const p = map.painter; p.context.setDirty(); p.setBaseState();
  },
  lost() { still = null; lutKey = ''; },      // the map's style was replaced: what is on the graphics chip stays
  // what falls at a place at the moment shown: '' when it is not known yet. On the written forecast's own steps (every 5 minutes from now to 2 hours) the very byte that is read there; between them, and in the past
  // hour, the picture at the middle of the same 1 km cell. "Possible" where it is less likely than not
  at(lat, lon) {
    if (!can() || bad || !drawn) return ''; let R = J, c = G.cell(lat, lon); if (!c) for (const a of AREAS.values()) if (a.run && a.run.X && (c = G.cell(lat, lon, a.run))) { R = a.run; break; } if (!c) return ''; const t = vt(S.T, R), s = Math.round(t / 5), say = (st, k, z, hail) => { const lv = LEVEL_DBZ[k === 'snow' ? 'snow' : 'rain'], w = `${z >= lv[1] ? 'heavy' : z >= lv[0] ? 'moderate' : 'light'} ${k === 'ice' ? 'freezing rain or sleet' : k}${hail && z >= 40 && k === 'rain' ? ' with hail' : ''}`; return st === 0 ? 'dry' : st === 1 ? 'possible ' + w : w; };
    const b = !R.v.light && Math.abs(t - s * 5) < 0.5 && s >= 0 && s <= 24 ? R.byte(...c, s) : null, g = G.read(...c, b == null ? t : s * 5, R), hail = g[4] > 0.25; if (b === 255) return ''; if (b != null) return say(b >> 4 & 3, ['rain', 'snow', 'ice'][b >> 6], (b & 15) * 5, hail);
    const u = clamp(t / 30, 0, 1), even = 0.47 + 0.46 * u * u * (3 - 2 * u); return say(g[1] < 0.1 ? 0 : g[1] < even ? 1 : 2, g[3] > 0.5 ? 'ice' : g[2] > 0.5 ? 'snow' : 'rain', g[0] * 75, hail);
  },
  arrows(list) { if (list === ARROWS) return; ARROWS = list; if (map && S.mapReady) this.show(); },      // the places of the motion arrows, or null
  async check() { const g = document.createElement('canvas').getContext('webgl2'); if (!g || !('DecompressionStream' in window)) { bad = 'Your browser is out of date and cannot show the radar. Update it, or use the current Chrome, Edge or Safari.'; notice(''); } else { const x = g.getExtension('WEBGL_lose_context'); if (x) x.loseContext(); } },
  state: () => ({ drawn, detail, pace, runs: [J, OLD, NEW].map((R) => R && R.v.issue), sharp: J && J.sharp.every((x) => x === 1), areas: [...AREAS].map(([k, a]) => [k, a.run && a.run.v.issue, a.run && a.run.sharp.every((x) => x === 1)]), slid: J ? J.Q.length : 0 }),      // for the tests
};
})();
