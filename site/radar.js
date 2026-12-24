'use strict';
// The radar loop as video, drawn inside the map (site/app.js calls VR; a page loads this file to have it). The files come with every radar run (pipeline/radarvideo.py): one key picture
// every 3 minutes, compressed as video, and the storms' motion. The browser's video chip opens the keys (WebCodecs), and the graphics chip makes every picture in between: the key before and
// the key after, each moved along the motion to the moment shown. So the loop runs at the screen's own rate at any speed, any moment is there at once, and one complete set (reflectivity, how
// solid, snow, ice, hail) is drawn: the country's, or the area's in view at 1 km. The map's clock is app.js's (S.T, minutes from S.meta.issued); here it is turned into the run's own minutes.
const VR = (() => {
const clamp = (x, a, b) => Math.max(a, Math.min(b, x)), codec = 'avc1.640033';
let J = null, GLX = null, MOTION = null, T = 0, PEND = null, want = null, loading = false, retry = 0, lutKey = '', motionNew = false, bad = '', still = null, taking = false, drawn = false, mat = null, timer = 0, ARROWS = null;
const again = (ms) => { if (!timer) timer = setTimeout(() => { timer = 0; if (map && S.layer === 'precip' && !S.playing) VR.show(); }, ms); };      // while the loop plays it draws anyway
const last = () => J.first + (J.n - 1) * J.step, vt = (t, j = J) => t + (S.meta ? (Date.parse(S.meta.issued) - Date.parse(j.issued)) / 60e3 : 0);      // the run's minutes at the map's minute t

// ---- one set of keys: its groups of 12 are fetched by range and opened as they are needed; opened keys are kept as small textures, the ones used longest ago dropped
class Keys {
  constructor(name, w, h, cap, J) { Object.assign(this, { name, w, h, cap, J, us: name === 'n', bad: 0, used: 0, sizes: J.files[name], data: [], got: [], fly: 0, tex: new Map(), queue: [], busy: false, err: 0 }); let o = 0; this.off = this.sizes.map((s) => { const a = o; o += s; return a; }); this.end = o; }
  group(g) {        // the bytes of one group of keys; after a failure it waits 2 seconds before asking again
    const J = this.J; if (!this.data[g] && performance.now() < this.bad) return Promise.reject(new Error('waiting'));
    if (!this.data[g]) { const a = g * J.gop, b = Math.min(J.n, a + J.gop) - 1, x = this.off[a], y = this.off[b] + this.sizes[b];
      this.fly++; this.data[g] = fetch(`${DATA}/${J.base}${this.name}.264`, { headers: { Range: `bytes=${x}-${y - 1}` } }).then((r) => { if (!r.ok) throw new Error('radar ' + r.status); return r.arrayBuffer().then((u) => (r.status === 200 && u.byteLength > y - x ? u.slice(x, y) : u)); }).then((u) => { this.got[g] = true; return u; }).catch((e) => { delete this.data[g]; this.bad = performance.now() + 2000; throw e; }).finally(() => { this.fly--; }); }
    return this.data[g];
  }
  // while the loop plays, the rest of it is fetched in the order it comes, three groups at a time; true once all of it is here
  fill(t) { const J = this.J, n = Math.ceil(J.n / J.gop), g0 = Math.floor(clamp((t - J.first) / J.step, 0, J.n - 1) / J.gop); let all = true; for (let k = 0; k < n; k++) { const g = (g0 + k) % n; if (!this.got[g]) all = false; if (!this.data[g] && this.fly < 3 && performance.now() >= this.bad) this.group(g).catch(() => {}); } return all; }
  has(i) { return this.tex.has(clamp(i, 0, this.J.n - 1)); }
  get(i) { const t = this.tex.get(i); if (t) { this.tex.delete(i); this.tex.set(i, t); } return t; }
  need(list) { const J = this.J;     // the keys wanted, in order: opens the group of the first one missing; fetches the groups after it
    for (const i of list) { const g = Math.floor(i / J.gop); this.group(g).catch(() => {}); }
    this.used = performance.now(); if (this.busy || performance.now() < this.bad) return; const m = list.find((i) => !this.tex.has(i)); if (m == null) return; const g = Math.floor(m / J.gop); this.busy = true; this.open(g).catch((e) => { if (e.name !== 'AbortError' && e.message !== 'waiting') { this.err++; this.bad = performance.now() + 2000; console.warn(this.name, e); } if (this.dec) try { this.dec.close(); } catch (x) {} this.dec = null; }).finally(() => { this.busy = false; again(0); });
  }
  async open(g) {
    const u = await this.group(g), J = this.J; if (this.gone) return; if (!this.dec) { const d = this.dec = new VideoDecoder({ output: (f) => { if (this.gone) { f.close(); return; } this.queue.push(f); again(0); }, error: (e) => { this.dead = e; } }); d.configure({ codec, codedWidth: this.w, codedHeight: this.h, optimizeForLatency: true, hardwareAcceleration: 'no-preference' }); }
    const a = g * J.gop, b = Math.min(J.n, a + J.gop), o0 = this.off[a]; for (let i = a; i < b; i++) this.dec.decode(new EncodedVideoChunk({ type: i === a ? 'key' : 'delta', timestamp: i, data: new Uint8Array(u, this.off[i] - o0, this.sizes[i]) }));
    await this.dec.flush(); while (this.queue.length) await new Promise((ok) => setTimeout(ok, 8));
  }
  rest() { if (this.dec && !this.busy && !this.queue.length && performance.now() - this.used > 3000) { try { this.dec.close(); } catch (e) {} this.dec = null; } }      // phones have only a few video chips
  drop() { this.gone = true; if (GLX) for (const t of this.tex.values()) GLX.free(t); this.tex.clear(); this.queue.splice(0).forEach((f) => f.close()); if (this.dec) try { this.dec.close(); } catch (e) {} this.dec = null; }
}
// opened keys kept of a set (about 8 MB each on the graphics chip; fewer on phones), and how many are opened ahead of the moment shown: 2.5 seconds of the loop, as far as they fit beside the group being opened
const CAP = matchMedia('(pointer: coarse)').matches ? 30 : 40, reach = (K) => Math.min(K.cap - 12, Math.ceil(25 * S.speed));
let US, AREA = null, NEXT = null; const kept = new Map();
const near = (S, t, n) => { const J = S.J, i = Math.floor((t - J.first) / J.step), o = []; for (let k = 0; k < n; k++) o.push(((i + k) % J.n + J.n) % J.n); return o; };
const at = (S, t) => { const J = S.J, x = clamp((t - J.first) / J.step, 0, J.n - 1.0001), i = Math.floor(x); return S.has(i) && S.has(i + 1) ? [i, x - i] : null; };
const area = (J, c, r) => Object.assign(new Keys(`a${c}${r}`, 3072, 1664, CAP, J), { c, r, x: J.areas.x[c], y: J.areas.y[r] });
// the area that covers most of the view; from zoom 5.4 on it takes over from the country
function choose() {
  if (!J || !map || !GLX) return; const b = map.getBounds(), M = maplibregl.MercatorCoordinate, A = M.fromLngLat(b.getNorthWest()), B = M.fromLngLat(b.getSouthEast()), R = GLX.rect, w = R[2] - R[0], h = R[3] - R[1], z = map.getZoom(), a = J.areas;
  let best = null; a.x.forEach((x, c) => a.y.forEach((y, r) => { const x0 = R[0] + x * w, y0 = R[1] + y * h; let v = Math.max(0, Math.min(B.x, x0 + a.w * w) - Math.max(A.x, x0)) * Math.max(0, Math.min(B.y, y0 + a.h * h) - Math.max(A.y, y0)); if (AREA && AREA.c === c && AREA.r === r) v *= 1.12; if (!best || v > best[0]) best = [v, c, r]; }));
  if (z < 4.6 || !(best[0] > 0)) { NEXT = null; return; }
  const n = `a${best[1]}${best[2]}`; if (!kept.has(n)) { kept.set(n, area(J, best[1], best[2])); while (kept.size > 3) { const k = [...kept.keys()].find((k) => k !== n && kept.get(k) !== AREA); if (!k) break; kept.get(k).drop(); kept.delete(k); } }
  NEXT = kept.get(n);       // it is drawn once its keys at the moment shown are open; until then what is drawn stays
}
// ---- a run: its keys at the moment shown are opened while the run before plays on, then it takes over at the same clock time
async function run(v) {
  const ok = (x) => { if (!x.ok) throw new Error('radar ' + x.status); return x; }, j = await fetch(`${DATA}/${v.keys}`).then(ok).then((x) => x.json()), K = new Keys('n', 2640, 2304, 40, j); if (!(J && alone(NEXT))) K.group(Math.floor(clamp(vt(S.T || 0, j) - j.first, 0, (j.n - 1) * j.step) / j.step / j.gop)).catch(() => {});      // the keys of the moment to show, with the motion
  const b = await fetch(`${DATA}/${j.base}motion.png`).then(ok).then((x) => x.blob()); return { J: j, t: performance.now(), motion: await createImageBitmap(b, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }), US: K, A: null };
}
function seek() {              // the run the page's data version names, when it is not the one drawn
  if (!want || bad || loading || PEND || performance.now() < retry || (J && Date.parse(want.issued) <= Date.parse(J.issued))) return; loading = true;
  run(want).then((P) => { if (J) PEND = P; else { J = P.J; US = P.US; MOTION = P.motion; } }).catch((e) => { retry = performance.now() + 5000; setTimeout(seek, 5100); console.warn('radar', e); }).finally(() => { loading = false; again(0); });
}
function follow(t0, zin) {      // the new run takes over once what comes next in it is open too, so that the loop goes on without a stop (after 15 seconds, once the moment itself is)
  const P = PEND, t = clamp(vt(t0, P.J), P.J.first, P.J.first + (P.J.n - 1) * P.J.step), S1 = zin && NEXT, wait = performance.now() - P.t < 15000, solo = S1 && alone(S1) && wait; if (S1 && (!P.A || P.A.name !== S1.name)) { if (P.A) P.A.drop(); P.A = area(P.J, S1.c, S1.r); }
  const M = S1 ? P.A : P.US, next = near(M, t, S.playing ? Math.min(12, reach(M)) : 2); M.need(next); if (S.playing) M.fill(t); if (M !== P.US && !solo) P.US.need(near(P.US, t, 2));
  if ((!solo && !at(P.US, t)) || (wait && !next.every((i) => M.tex.has(i)))) return;
  const old = [US, ...kept.values()]; J = P.J; US = P.US; MOTION = P.motion; motionNew = true; kept.clear(); AREA = NEXT = null; if (P.A) { if (S1) { kept.set(P.A.name, P.A); if (at(P.A, t)) AREA = P.A; } else P.A.drop(); } PEND = null; old.forEach((k) => k.drop()); choose();
}
const zin = () => map.getZoom() >= 5.4;
// what the moment t (the map's minutes) needs is asked for, and what comes next; true when all that is on the screen can be drawn at t, so the clock never runs ahead of the storms.
// An area more than LATE ms behind gives way to the country at the right time, and comes back when it is ready some way ahead (pre)
const LATE = 1500; let late = 0, slow = false;
// zoomed in with one area over the whole screen: the country is not seen
const alone = (S1) => !!(GLX && AREA && S1 && S1.name === AREA.name && map.getZoom() >= 6 && covers(AREA, 0.2));
function can(t0) {
  if (bad) return true; seek(); if (!J || !GLX) return false; const t = clamp(vt(t0), J.first, last()), z = zin(); choose(); const S1 = z && NEXT ? NEXT : US, next = near(S1, t, S.playing ? reach(S1) : 9); S1.need(next);
  // the country under an area is opened only where it is seen, or about to be, or while the area is behind: two videos at once slow each other. Its bytes are fetched after the area's (fill)
  if (S1 !== US) { if (!alone(S1) || (late && performance.now() - late > 500)) US.need(near(US, t, AREA && !covers(AREA) ? reach(US) : 2)); }
  else if (NEXT) NEXT.group(Math.floor(near(NEXT, t, 1)[0] / J.gop)).catch(() => {});
  if (S.playing && S1.fill(t) && S1 !== US) US.fill(t);
  if (!AREA) late = 0; else if (!at(AREA, t)) late = late || performance.now(); else if (!S.playing || t0 !== S.T) late = 0;      // playing, the moment already on the screen says nothing about the next one
  if (late && at(US, t) && (AREA !== S1 || performance.now() - late > LATE)) { AREA = null; late = 0; slow = true; }
  if (PEND) follow(t0, z); const u = clamp(vt(t0), J.first, last()); return !!(AREA ? at(AREA, u) && (covers(AREA) || at(US, u)) : at(US, u));
}
setInterval(() => { for (const k of [US, ...kept.values(), PEND && PEND.US, PEND && PEND.A]) if (k) k.rest(); }, 1000);
// ---- drawing
// the same colors as the live map, run into each other (rows 0 to 3) or as its bands (4 to 7); 512 steps from 0 to 75 dBZ
const NIGHT = { rain: ['#3f9f52', '#36a852', '#2fb457', '#33c566', '#f2dc3c', '#f7ae2c', '#f2732a', '#e2382a', '#c41d25', '#b0182f', '#a01436', '#93123a', '#93123a'], snow: ['#3e74cf', '#4a84de', '#5a94ea', '#6fa6f3', '#88b8f8', '#a3cafb', '#bedbfd', '#d6e9ff', '#e6f2ff', '#e6f2ff', '#e6f2ff', '#e6f2ff', '#e6f2ff'] };
// brighter on the dark map, where the site's pale greens and blues turn gray (the owner, 2026-12-23); the legend shows the same
const pal = () => ({ rain: S.palette === 'safe' ? PALETTES.safe : S.theme === 'dark' ? NIGHT.rain : PALETTES.standard, snow: S.theme === 'dark' ? NIGHT.snow : PALETTES.snow, ice: PALETTES.ice, hail: PALETTES.hail });
function lut() {
  const dark = S.theme === 'dark', PAL = pal();
  const N = 512, o = new Uint8Array(N * 8 * 4), rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255), lin = (c) => c.map((v) => v ** 2.2);
  ['rain', 'snow', 'ice', 'hail'].forEach((k, r) => { const c = PAL[k].map(rgb); for (let i = 0; i < N; i++) { const d = (i + 0.5) / N * 75, u = clamp((d - 12.5) / 5, 0, 12), j = Math.min(11, Math.floor(u)); let f = u - j; if (k === 'rain' && j === 3 && S.palette !== 'safe') f = clamp((f - 0.25) / 0.5, 0, 1); const a = lin(c[j]), b = lin(c[j + 1]), s = f * f * (3 - 2 * f), m = 0.5 * f + 0.5 * s, x = a.map((v, z) => (v + (b[z] - v) * m) ** (1 / 2.2) * 255), al = (dark ? clamp(0.66 + (d - 10) / 70, 0.66, 0.92) : clamp(0.58 + (d - 10) / 60, 0.58, 0.88)) * 255; o.set([...x, al], (r * N + i) * 4);
    const p = c[clamp(Math.floor((d - 10) / 5), 0, 12)].map((v) => v * 255); o.set([...p, d < 20 ? 170 : d < 30 ? 195 : 215], ((r + 4) * N + i) * 4); } }); return o;
}
const VS = '#version 300 es\nin vec4 a; uniform mat4 u_m; uniform float u_dx; out vec2 v; void main() { v = a.zw; gl_Position = u_m * vec4(a.x + u_dx, a.y, 0.0, 1.0); }';
// first step: the radar at the moment shown, blended from the two keys, as values (reflectivity, how solid, snow, ice; hail) in a picture of the screen
const FS = `#version 300 es
precision highp float; precision highp sampler2D; in vec2 v; layout(location = 0) out vec4 o; layout(location = 1) out vec4 o1;
uniform sampler2D u_a, u_b, u_as, u_bs, u_v; uniform vec2 u_sz; uniform vec4 u_r; uniform float u_f, u_t; uniform vec4 u_mv; uniform vec2 u_mc;
vec2 mot(vec2 p) {         // pixels of 1 km a minute, between two of the motion pictures
  vec2 q = clamp(p * u_mv.xy, vec2(0.5), u_mv.xy - 0.5), g = vec2(textureSize(u_v, 0)); float i = floor(u_t), n = u_mc.y - 1.0, a = min(i, n), b = min(i + 1.0, n);
  vec2 A = texture(u_v, (q + vec2(mod(a, u_mv.z), floor(a / u_mv.z)) * u_mv.xy) / g).rg, B = texture(u_v, (q + vec2(mod(b, u_mv.z), floor(b / u_mv.z)) * u_mv.xy) / g).rg; return (mix(A, B, u_t - i) * 255.0 - 128.0) / u_mv.w; }
vec2 cub(sampler2D s, vec2 t) {        // cubic B-spline from four reads: x the reflectivity, y how solid
  vec2 p = t * u_sz - 0.5, i = floor(p), f = p - i, f2 = f * f, f3 = f2 * f, w0 = (1.0 - 3.0 * f + 3.0 * f2 - f3) / 6.0, w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0, w2 = (1.0 + 3.0 * f + 3.0 * f2 - 3.0 * f3) / 6.0, w3 = f3 / 6.0;
  vec2 g0 = w0 + w1, g1 = w2 + w3, h0 = (i - 0.5 + w1 / g0) / u_sz, h1 = (i + 1.5 + w3 / g1) / u_sz;
  return g0.y * (g0.x * texture(s, h0).rg + g1.x * texture(s, vec2(h1.x, h0.y)).rg) + g1.y * (g0.x * texture(s, vec2(h0.x, h1.y)).rg + g1.x * texture(s, h1).rg); }
void main() {
  vec2 t = (v - u_r.xy) / u_r.zw; if (t.x < 0.0 || t.y < 0.0 || t.x > 1.0 || t.y > 1.0) discard;
  vec2 m = mot(v) * ${'${STEP}'} / ${'${PX}'}; m = m / u_r.zw; vec2 ta = t - m * u_f, tb = t + m * (1.0 - u_f);
  vec3 ty = mix(texture(u_as, ta).rgb, texture(u_bs, tb).rgb, u_f); o = vec4(mix(cub(u_a, ta), cub(u_b, tb), u_f), ty.xy); o1 = vec4(ty.z, 0.0, 0.0, 1.0); }`;
// second step: its colors. Zoomed in past a cell's own size the values are read at four places around the point, so the cells and the video's blocks do not show
const CS = `#version 300 es
precision highp float; precision highp sampler2D; in vec2 v; out vec4 o; uniform sampler2D u_d, u_e, u_l; uniform vec2 u_w, u_c; uniform vec4 u_r, u_h; uniform float u_mode, u_z, u_edge, u_soft, u_k;
float rim(vec2 t) { return smoothstep(0.0, 0.03, min(min(t.x, 1.0 - t.x), min(t.y, 1.0 - t.y))); }
vec4 col(float x, float row) { return texture(u_l, vec2(x, (row + u_mode * 4.0 + 0.5) / 8.0)); }
void main() {
  vec2 t = (v - u_r.xy) / u_r.zw; if (t.x < 0.0 || t.y < 0.0 || t.x > 1.0 || t.y > 1.0) discard;
  vec2 q = gl_FragCoord.xy / u_w, h = u_soft * 0.85 * u_c; vec4 c = u_soft < 0.02 ? texture(u_d, q) : 0.25 * (texture(u_d, q + h) + texture(u_d, q - h) + texture(u_d, q + vec2(h.x, -h.y)) + texture(u_d, q + vec2(-h.x, h.y))); vec4 y4 = texture(u_d, q); vec3 ty = vec3(y4.zw, texture(u_e, q).r);
  float w = max(fwidth(ty.x), 0.02); if (c.y < 0.012) discard; float sn = smoothstep(0.5 - max(0.1, w), 0.5 + max(0.1, w), ty.x), ic = smoothstep(0.44, 0.56, ty.y);
  float x = c.x, d = x * 75.0, hl = smoothstep(0.15, 0.35, ty.z) * smoothstep(38.0, 42.0, d) * (1.0 - sn); vec4 k;      // hail in magenta from 40 dBZ
  if (u_mode > 0.5) {      // the live map's bands, with their edges smoothed to one pixel of the screen
    float s = d / 5.0, fw = clamp(fwidth(s) * 0.75, 0.0001, 0.5), e = floor(s + 0.5), y = clamp((s - e) / fw, -0.5, 0.5) + 0.5; vec4 lo = mix(mix(col((e - 0.5) / 15.0, 0.0), col((e - 0.5) / 15.0, 1.0), sn), col((e - 0.5) / 15.0, 2.0), ic), hi = mix(mix(col((e + 0.5) / 15.0, 0.0), col((e + 0.5) / 15.0, 1.0), sn), col((e + 0.5) / 15.0, 2.0), ic); k = mix(mix(lo, hi, y), col(x, 3.0), hl);
  } else {
    k = mix(mix(mix(col(x, 0.0), col(x, 1.0), sn), col(x, 2.0), ic), col(x, 3.0), hl);
    // light from the upper left on the reflectivity as if it were ground: cores stand up, light rain stays flat
    vec2 n = vec2(-1.3, -1.3) * u_c; float g = (texture(u_d, q - n).x - texture(u_d, q + n).x) * 75.0, s = clamp(g * u_k, -1.0, 1.0) * smoothstep(16.0, 34.0, d); k.rgb = s > 0.0 ? mix(k.rgb, vec3(1.0), s * 0.26) : k.rgb * (1.0 + s * 0.30);
  }
  float ed = u_edge > 0.5 ? rim(t) : u_h.z > 0.0 ? 1.0 - rim((v - u_h.xy) / u_h.zw) : 1.0, a = k.a * smoothstep(0.012, 0.95, c.y) * mix(1.0, 0.62, clamp((u_z - 10.0) / 4.0, 0.0, 1.0));
  o = vec4(k.rgb * a, a) * ed; }`;
const AV = `#version 300 es
precision highp float; precision highp sampler2D; in vec4 a; in vec4 b; uniform mat4 u_m; uniform float u_dx, u_t; uniform vec2 u_px; uniform vec4 u_mv; uniform vec2 u_mc; uniform sampler2D u_v; out vec2 v;
vec2 mot(vec2 p) {         // pixels of 1 km a minute, between two of the motion pictures
  vec2 q = clamp(p * u_mv.xy, vec2(0.5), u_mv.xy - 0.5), g = vec2(textureSize(u_v, 0)); float i = floor(u_t), n = u_mc.y - 1.0, a = min(i, n), b = min(i + 1.0, n);
  vec2 A = textureLod(u_v, (q + vec2(mod(a, u_mv.z), floor(a / u_mv.z)) * u_mv.xy) / g, 0.0).rg, B = textureLod(u_v, (q + vec2(mod(b, u_mv.z), floor(b / u_mv.z)) * u_mv.xy) / g, 0.0).rg; return (mix(A, B, u_t - i) * 255.0 - 128.0) / u_mv.w; }
void main() { vec2 m = mot(b.zw); float n = length(m), z = mix(0.75, 1.25, clamp(n * a.w / 30.0, 0.0, 1.0)); vec2 d = n > 0.001 ? vec2(m.x, -m.y) / n : vec2(0.0, 1.0), q = a.xy * z; vec4 c = u_m * vec4(b.x + u_dx, b.y, 0.0, 1.0); v = a.xy * vec2(0.5, -0.5) + 0.5; gl_Position = vec4(c.xy + (d * q.y + vec2(d.y, -d.x) * q.x) * u_px * c.w, c.zw); }`;
const PS = `#version 300 es
precision highp float; in vec2 v; out vec4 o; uniform sampler2D u_s; uniform vec2 u_f; uniform vec4 u_p, u_q, u_h;
void main() { vec2 a = (u_p.xy + clamp(v * u_p.zw, vec2(0.5), u_p.zw - 0.5)) / u_f, b = (u_q.xy + clamp(v * u_q.zw, vec2(0.5), u_q.zw - 0.5)) / u_f, c = (u_h.xy + clamp(v * u_h.zw, vec2(0.5), u_h.zw - 0.5)) / u_f; o = vec4(texture(u_s, a).r, texture(u_s, b).r, texture(u_s, c).r, 1.0); }`;
function setup(gl) {
    const sh = (t, s) => { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(x)); return x; };
    const prog = (v, f) => { const p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, v)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, f)); gl.bindAttribLocation(p, 0, 'a'); gl.linkProgram(p); const u = {}; for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) { const n = gl.getActiveUniform(p, i).name; u[n] = gl.getUniformLocation(p, n); } return { p, u }; };
    const px = J.motion.px, D = prog(VS, FS.replace('${STEP}', J.step.toFixed(1)).replace('${PX}', `vec2(${px[0].toFixed(1)}, ${px[1].toFixed(1)})`)), Q = prog(VS, CS), K = prog('#version 300 es\nin vec4 a; out vec2 v; void main() { v = a.zw; gl_Position = vec4(a.xy, 0.0, 1.0); }', PS);
    const M = maplibregl.MercatorCoordinate, A = M.fromLngLat([J.coords[0], J.coords[1]]), B = M.fromLngLat([J.coords[2], J.coords[3]]), buf = (x) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(x), gl.STATIC_DRAW); return b; };
    const quad = buf([A.x, A.y, 0, 0, B.x, A.y, 1, 0, A.x, B.y, 0, 1, B.x, B.y, 1, 1]), full = buf([-1, -1, 0, 0, 1, -1, 1, 0, -1, 1, 0, 1, 1, 1, 1, 1]);
    const tex = (f) => { const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, f || gl.LINEAR], [gl.TEXTURE_MAG_FILTER, f || gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v); return t; };
    const plain = () => { gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4); };
    gl.activeTexture(gl.TEXTURE0); plain(); const lt = tex(), mv = tex(), raw = tex(gl.NEAREST), rd = new Uint8Array(4), fb = gl.createFramebuffer(); const setMotion = () => { gl.activeTexture(gl.TEXTURE0); plain(); gl.bindTexture(gl.TEXTURE_2D, mv); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, MOTION); }; setMotion();
    const setLut = () => { gl.activeTexture(gl.TEXTURE0); plain(); gl.bindTexture(gl.TEXTURE_2D, lt); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 512, 8, 0, gl.RGBA, gl.UNSIGNED_BYTE, lut()); }; setLut();
    const R = { t: null, fb: null, w: 0, h: 0 }, L = {}, C = prog('#version 300 es\nin vec4 a; out vec2 v; void main() { v = a.zw; gl_Position = vec4(a.xy, 0.0, 1.0); }', '#version 300 es\nprecision mediump float; in vec2 v; out vec4 o; uniform sampler2D u_s; void main() { o = texture(u_s, v); }');
    const Y = prog(AV, '#version 300 es\nprecision mediump float; in vec2 v; out vec4 o; uniform sampler2D u_s; void main() { o = texture(u_s, v) * 0.75; }'), ic = document.createElement('canvas'); ic.width = ic.height = 64;
    { const x = ic.getContext('2d'); x.scale(64 / 48, 64 / 48); x.fillStyle = '#fff'; x.strokeStyle = 'rgba(0,0,0,.85)'; x.lineWidth = 2.5; x.lineJoin = 'round'; x.beginPath(); [[24, 3], [37, 22], [28, 22], [28, 45], [20, 45], [20, 22], [11, 22]].forEach((p, i) => x[i ? 'lineTo' : 'moveTo'](...p)); x.closePath(); x.stroke(); x.fill(); }
    const at_ = tex(); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, ic); gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); plain(); let abuf = null, akey = null;
    const attr = () => { gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0); };
    GLX = { gl, rect: [A.x, A.y, B.x, B.y], setMotion, free: (t) => { gl.deleteTexture(t.m); gl.deleteTexture(t.s); }, setLut,
      take(S) {              // an opened key: its four gray pictures into two small textures
        const f = S.queue.shift(); if (!f) return false; const us = S.us, i = f.timestamp; if (S.tex.has(i)) { f.close(); return true; }
        gl.activeTexture(gl.TEXTURE0); plain(); gl.bindTexture(gl.TEXTURE_2D, raw); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, f); f.close();
        const t = { m: tex(), s: tex() }, dim = us ? [1750, 1142, 875, 571] : [2048, 1664, 512, 416], P = us ? [[0, 0, 1750, 1142], [0, 1152, 1750, 1142], [1760, 0, 875, 571], [1760, 576, 875, 571], [1760, 1152, 875, 571]] : [[0, 0, 2048, 1664], [2048, 0, 1024, 832], [2048, 832, 512, 416], [2560, 832, 512, 416], [2048, 1248, 512, 416]];
        gl.useProgram(K.p); gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, full); attr(); gl.disable(gl.BLEND); gl.disable(gl.DEPTH_TEST); gl.disable(gl.STENCIL_TEST); gl.disable(gl.SCISSOR_TEST); gl.disable(gl.CULL_FACE); gl.colorMask(true, true, true, true); gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.uniform1i(K.u.u_s, 0); gl.uniform2f(K.u.u_f, S.w, S.h);
        [[t.m, dim[0], dim[1], P[0], P[1], gl.RG8, gl.RG], [t.s, dim[2], dim[3], P[2], P[3], gl.RGBA8, gl.RGBA]].forEach(([x, w, h, a, b, fi, fo]) => { gl.bindTexture(gl.TEXTURE_2D, x); gl.texImage2D(gl.TEXTURE_2D, 0, fi, w, h, 0, fo, gl.UNSIGNED_BYTE, null); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, x, 0); gl.viewport(0, 0, w, h); gl.bindTexture(gl.TEXTURE_2D, raw); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR); gl.uniform4f(K.u.u_p, ...a); gl.uniform4f(K.u.u_q, ...b); gl.uniform4f(K.u.u_h, ...P[4]); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); });
        gl.bindFramebuffer(gl.FRAMEBUFFER, null); S.tex.set(i, t); while (S.tex.size > S.cap) { const [k, x] = S.tex.entries().next().value; GLX.free(x); S.tex.delete(k); } return true; },
      read(S, i, t, x, y) { gl.bindFramebuffer(gl.FRAMEBUFFER, fb); const k = S.tex.get(i), g = (tx, w, h) => { gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tx, 0); gl.readPixels(clamp(Math.floor(x * w), 0, w - 1), clamp(Math.floor(y * h), 0, h - 1), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, rd); return [rd[0] / 255, rd[1] / 255, rd[2] / 255]; }; const us = S.us, a = g(k.m, us ? 1750 : 2048, us ? 1142 : 1664), b = g(k.s, us ? 875 : 512, us ? 571 : 416); gl.bindFramebuffer(gl.FRAMEBUFFER, null); return [a[0], a[1], ...b]; },
      radar(mat) {              // the radar at T into its own picture (R.t, one point a CSS pixel): the values first, no finer than two points a cell, then the colors
        const c = gl.canvas, dpr = c.width / (c.clientWidth || c.width), w = Math.max(16, Math.ceil(c.width / Math.max(1, dpr))), h = Math.max(16, Math.ceil(c.height / Math.max(1, dpr))), cell = 512 * 2 ** map.getZoom() / 32768 * (zin() ? 1 : 3.64), f = Math.min(1, 2 / cell), W2 = Math.max(16, Math.ceil(w * f)), H2 = Math.max(16, Math.ceil(h * f));
        gl.activeTexture(gl.TEXTURE0); if (!R.t) { R.t = tex(); R.d = tex(); R.e = tex(); R.fb = gl.createFramebuffer(); R.fd = gl.createFramebuffer(); }
        const size = (t, w, h) => { gl.bindTexture(gl.TEXTURE_2D, t); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null); }; plain();
        if (R.w !== w || R.h !== h) { size(R.t, R.w = w, R.h = h); gl.bindFramebuffer(gl.FRAMEBUFFER, R.fb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, R.t, 0); }
        if (R.w2 !== W2 || R.h2 !== H2) { size(R.d, R.w2 = W2, R.h2 = H2); size(R.e, W2, H2); gl.bindFramebuffer(gl.FRAMEBUFFER, R.fd); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, R.d, 0); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT1, gl.TEXTURE_2D, R.e, 0); gl.drawBuffers([gl.COLOR_ATTACHMENT0, gl.COLOR_ATTACHMENT1]); }
        gl.disable(gl.SCISSOR_TEST); gl.colorMask(true, true, true, true); gl.clearColor(0, 0, 0, 0); gl.bindFramebuffer(gl.FRAMEBUFFER, R.fb); gl.clear(gl.COLOR_BUFFER_BIT); const ok = GLX.draw(mat); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, c.width, c.height); return ok; },
      put(...T_) {              // whole pictures over each other, on the canvas
        gl.useProgram(C.p); gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, full); attr(); gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.disable(gl.DEPTH_TEST); gl.disable(gl.STENCIL_TEST); gl.disable(gl.CULL_FACE); gl.disable(gl.SCISSOR_TEST); gl.colorMask(true, true, true, true); gl.activeTexture(gl.TEXTURE0); gl.uniform1i(C.u.u_s, 0);
        for (const t of T_) { gl.bindTexture(gl.TEXTURE_2D, t); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); } },
      arrows(mat) {
        if (!ARROWS || !ARROWS.length) return; if (akey !== ARROWS) { akey = ARROWS; const o = []; for (const [lon, lat] of ARROWS) { const c = maplibregl.MercatorCoordinate.fromLngLat([lon, lat]), k = 40075017 * Math.cos(lat * Math.PI / 180) / 32768 / 60, X = (c.x - A.x) / (B.x - A.x), Q = (c.y - A.y) / (B.y - A.y); if (X > 0 && Q > 0 && X < 1 && Q < 1) for (const [i, j] of [[-1, -1], [1, -1], [-1, 1], [1, -1], [1, 1], [-1, 1]]) o.push(i, j, 0, k, c.x, c.y, X, Q); } abuf = abuf || gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, abuf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(o), gl.STATIC_DRAW); abuf.n = o.length / 8; }
        const u = Y.u, c = gl.canvas, w = c.clientWidth || c.width, h = c.clientHeight || c.height, mo = J.motion, lb = gl.getAttribLocation(Y.p, 'b'); gl.useProgram(Y.p); gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, abuf); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0); gl.enableVertexAttribArray(lb); gl.vertexAttribPointer(lb, 4, gl.FLOAT, false, 32, 16);
        gl.uniformMatrix4fv(u.u_m, false, mat); gl.uniform1f(u.u_dx, Math.round((map.getCenter().lng + 95) / 360)); gl.uniform1f(u.u_t, (T - J.first) / J.step / mo.every); gl.uniform2f(u.u_px, 14.5 / w, 14.5 / h); gl.uniform4f(u.u_mv, mo.gw, mo.gh, mo.cols, mo.scale); gl.uniform2f(u.u_mc, mo.every, mo.n); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, mv); gl.uniform1i(u.u_v, 1); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, at_); gl.uniform1i(u.u_s, 0);
        gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.disable(gl.DEPTH_TEST); gl.disable(gl.STENCIL_TEST); gl.disable(gl.CULL_FACE); gl.drawArrays(gl.TRIANGLES, 0, abuf.n); gl.disableVertexAttribArray(lb); },
      wipe() { gl.disable(gl.SCISSOR_TEST); gl.colorMask(true, true, true, true); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); },
      keep(k) { gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, L[k] = L[k] || tex(gl.NEAREST)); const w = gl.canvas.width, h = gl.canvas.height; if (L[k].w === w && L[k].h === h) gl.copyTexSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 0, 0, w, h); else { gl.copyTexImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 0, 0, w, h, 0); L[k].w = w; L[k].h = h; } return L[k]; }, L, R,
      draw(mat) {
        const pick = [], h = shown(US), a = AREA && shown(AREA); if (a && !covers(AREA) && h) pick.push([US, h, 0, [AREA.x, AREA.y, J.areas.w, J.areas.h]]);      // the country only where the area is not, so that no storm is drawn twice
         if (a) pick.push([AREA, a, covers(AREA) ? 0 : 1]); else if (h) pick.push([US, h, 0]); if (!pick.length) return false;
        gl.bindVertexArray(null); gl.disable(gl.DEPTH_TEST); gl.disable(gl.STENCIL_TEST); gl.disable(gl.CULL_FACE); gl.bindBuffer(gl.ARRAY_BUFFER, quad); attr(); const z = map.getZoom(), mo = J.motion, dx = Math.round((map.getCenter().lng + 95) / 360);
        for (const [S, [i, f], e, hole] of pick) {
          const a = S.get(i), b = S.get(i + 1), us = S === US, r = us ? [0, 0, 1, 1] : [S.x, S.y, J.areas.w, J.areas.h], sw = us ? 1750 : 2048, sh_ = us ? 1142 : 1664; let u = D.u; const bind = (n, t, k) => { gl.activeTexture(gl.TEXTURE0 + k); gl.bindTexture(gl.TEXTURE_2D, t); gl.uniform1i(n, k); };
          gl.bindFramebuffer(gl.FRAMEBUFFER, R.fd); gl.viewport(0, 0, R.w2, R.h2); gl.disable(gl.BLEND); gl.clear(gl.COLOR_BUFFER_BIT); gl.useProgram(D.p); gl.uniformMatrix4fv(u.u_m, false, mat); gl.uniform1f(u.u_dx, dx); bind(u.u_a, a.m, 0); bind(u.u_b, b.m, 1); bind(u.u_as, a.s, 2); bind(u.u_bs, b.s, 3); bind(u.u_v, mv, 4);
          gl.uniform4f(u.u_mv, mo.gw, mo.gh, mo.cols, mo.scale); gl.uniform2f(u.u_mc, mo.every, mo.n); gl.uniform2f(u.u_sz, sw, sh_); gl.uniform4f(u.u_r, ...r); gl.uniform1f(u.u_f, f); gl.uniform1f(u.u_t, (i + f) / mo.every); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
          gl.bindFramebuffer(gl.FRAMEBUFFER, R.fb); gl.viewport(0, 0, R.w, R.h); gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); u = Q.u; gl.useProgram(Q.p); gl.uniformMatrix4fv(u.u_m, false, mat); gl.uniform1f(u.u_dx, dx); bind(u.u_d, R.d, 0); bind(u.u_e, R.e, 1); bind(u.u_l, lt, 5); gl.uniform2f(u.u_w, R.w, R.h);
          { const c = maplibregl.MercatorCoordinate.fromLngLat(map.getCenter()), w = mat[3] * c.x + mat[7] * c.y + mat[15]; gl.uniform2f(u.u_c, mat[0] / w * (B.x - A.x) / 2 * r[2] / sw, mat[5] / w * (B.y - A.y) / 2 * r[3] / sh_); } /* a cell on the screen */ gl.uniform4f(u.u_r, ...r); gl.uniform1f(u.u_mode, params.get('look') === 'steps' ? 1 : 0); gl.uniform1f(u.u_z, z); gl.uniform1f(u.u_k, T <= 0 ? 0.11 : 0.11 - 0.06 * Math.min(1, T / 30)); gl.uniform1f(u.u_edge, e); gl.uniform4f(u.u_h, ...(hole || [0, 0, 0, 0])); gl.uniform1f(u.u_soft, clamp((z - (us ? 4.6 : 6.6)) / 1.6, 0, 1)); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        }
        gl.activeTexture(gl.TEXTURE0); return true; } };
  }
// the keys drawn for a set: at the moment shown, or, while those open, the open pair nearest to it (when dragging, so the map always answers)
function shown(S) {
  const p = at(S, T); if (p) return p; const x = (T - J.first) / J.step; let b = null; for (const i of S.tex.keys()) if (S.tex.has(i + 1)) { const d = Math.abs(i + 0.5 - x); if (!b || d < b[0]) b = [d, i]; } return b && b[0] < 14 ? [b[1], x > b[1] ? 0.999 : 0] : null;
}
function covers(S, m = 0) { const b = map.getBounds(), M = maplibregl.MercatorCoordinate, A = M.fromLngLat(b.getNorthWest()), B = M.fromLngLat(b.getSouthEast()), R = GLX.rect, w = R[2] - R[0], h = R[3] - R[1], u = m * (B.x - A.x), v = m * (B.y - A.y); return A.x - u >= R[0] + S.x * w && B.x + u <= R[0] + (S.x + J.areas.w) * w && A.y - v >= R[1] + S.y * h && B.y + v <= R[1] + (S.y + J.areas.h) * h; }      // m: with this share of the view around it

// ---- what app.js calls
return {
  pal, can, get bad() { return bad; }, get issued() { return J && J.issued; },
  // the version of the site's data to show: the newest whose radar run has its video, so that the map and every other view stay on one run. A video more than 15 minutes behind does not hold the rest back
  async manifest() {
    const get = async (m) => { const r = await fetch(`${API}/v1/manifest${m ? '?m=' + m : ''}`); if (!r.ok) throw new Error('meta ' + r.status); return r.json(); };
    const early = (v) => { if (!J && !want && v && mapLoading) { want = v; seek(); } return v; };      // the first run is fetched at once
    const [M, v] = await Promise.all([get(), fetch(`${DATA}/radar/video/latest.json?t=${Math.floor(Date.now() / 15000)}`).then((r) => (r.ok ? r.json() : null)).then(early).catch(() => null)]); let out = M;
    if (v && v.rev && v.issued !== M.issued && Math.abs(Date.parse(M.issued) - Date.parse(v.issued)) < 15 * 60e3) { const o = await get(v.rev).catch(() => null); if (o && o.issued === v.issued) out = o; }
    out.video = v; return out;
  },
  want(meta) { if (meta && meta.video) want = meta.video; },
  start: () => seek(),
  stage(meta) { this.want(meta); if (!want || bad) return true; can(S.T); return !!J && J.issued === want.issued; },
  // The map draws itself only when it changes. While it stands still, what is under the radar and what is over it (names, alert outlines, arrows) are kept as two pictures, and each picture of
  // the loop is those two with the radar between them (frame). While the map moves, the radar is drawn within the map as any layer.
  pre(gl, m) {                 // before the map draws: opened keys into textures, then the radar into its own picture. Playing or not, a picture is wanted
    if (bad) return; if (!J || !MOTION) { seek(); return; } if (!GLX) { setup(gl); lutKey = ''; still = null; } const lk = S.theme + S.palette; if (lk !== lutKey) { lutKey = lk; GLX.setLut(); } if (motionNew) { motionNew = false; GLX.setMotion(); }
    const all = [US, NEXT, AREA, PEND && PEND.US, PEND && PEND.A]; for (const k of new Set(all)) if (k) for (let n = 0; n < 2 && k.queue.length; n++) GLX.take(k);
    const ok = can(S.T); T = clamp(vt(S.T), J.first, last()); if (zin() && NEXT && AREA !== NEXT && at(NEXT, T) && (!slow || !S.playing || near(NEXT, T, 6).every((i) => NEXT.tex.has(i)))) { AREA = NEXT; slow = false; } if (!zin() && at(US, T)) AREA = null; drawn = GLX.radar(m);
    if (all.some((k) => k && k.queue.length)) again(16); else if (!ok) again(60);
  },
  render(gl, m) {              // in the map's own drawing, under the names
    if (!J || !GLX) return; still = null; const o = map.getLayersOrder(), last_ = o[o.length - 1] === 'radar-top'; if (!last_ && map.getLayer('radar-top')) setTimeout(() => map.getLayer('radar-top') && map.moveLayer('radar-top'), 0); taking = last_ && !map.isMoving(); if (!taking) { if (drawn) GLX.put(GLX.R.t); GLX.arrows(m); return; }
    GLX.keep('under'); GLX.wipe(); mat = Float64Array.from(m);
  },
  top: { id: 'radar-top', type: 'custom', renderingMode: '2d', render(gl) {        // after everything else: what was drawn over the radar is kept, then all three are put together
    if (!taking || !GLX) return; taking = false; GLX.keep('over'); GLX.wipe(); GLX.put(GLX.L.under, ...(drawn ? [GLX.R.t] : [])); GLX.arrows(mat); GLX.put(GLX.L.over); still = [gl.canvas.width, gl.canvas.height];
  } },
  stale() { still = null; },     // another layer was drawn
  show() {                     // the moment S.T on the map: without the map drawing itself when it stands still
    if (!GLX || !still || map.isMoving() || map._frameRequest) { map.triggerRepaint(); return; } const gl = GLX.gl, c = gl.canvas; if (still[0] !== c.width || still[1] !== c.height || gl.isContextLost()) { map.triggerRepaint(); return; }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); this.pre(gl, mat); GLX.wipe(); GLX.put(GLX.L.under, ...(drawn ? [GLX.R.t] : [])); GLX.arrows(mat); GLX.put(GLX.L.over); const p = map.painter; p.context.setDirty(); p.setBaseState();
  },
  lost() { GLX = null; still = null; for (const k of [US, ...kept.values(), PEND && PEND.US, PEND && PEND.A]) if (k) { k.tex.clear(); k.drop(); k.gone = false; } },      // the map's style was replaced: the drawing is set up again, the downloaded data stays
  // what falls at a place at the moment shown, read from the picture drawn: '' when it is not open. "Possible" where it is less likely than not, as the written forecast counts it (wet from an estimate of 0.5):
  // how solid the picture is there at 0.5 goes from a half now to full at 30 minutes (pipeline/radarvideo.py coarse), less a little for the video's compression
  at(lat, lon) {
    if (!J || !GLX) return ''; const c = maplibregl.MercatorCoordinate.fromLngLat([lon, lat]), R = GLX.rect, X = (c.x - R[0]) / (R[2] - R[0]), Y = (c.y - R[1]) / (R[3] - R[1]), t = clamp(vt(S.T), J.first, last()), K = AREA && at(AREA, t) && X > AREA.x && X < AREA.x + J.areas.w && Y > AREA.y && Y < AREA.y + J.areas.h ? AREA : US, p = at(K, t); if (!p || X < 0 || Y < 0 || X > 1 || Y > 1) return '';
    const n = p[1] < 0.5 ? p[0] : p[0] + 1, u = clamp((J.first + n * J.step) / 30, 0, 1), even = 0.47 + 0.46 * u * u * (3 - 2 * u), g = GLX.read(K, n, 0, K === US ? X : (X - K.x) / J.areas.w, K === US ? Y : (Y - K.y) / J.areas.h), z = g[0] * 75, k = g[3] > 0.5 ? 'ice' : g[2] > 0.5 ? 'snow' : 'rain', lv = LEVEL_DBZ[k === 'snow' ? 'snow' : 'rain'], how = z >= lv[1] ? 'heavy' : z >= lv[0] ? 'moderate' : 'light', w = `${how} ${k === 'ice' ? 'freezing rain or sleet' : k}${g[4] > 0.25 && z >= 40 && k === 'rain' ? ' with hail' : ''}`;
    return g[1] < 0.1 ? 'dry' : g[1] < even ? 'possible ' + w : w;
  },
  arrows(list) { if (list === ARROWS) return; ARROWS = list; if (map && S.mapReady) this.show(); },      // the places of the motion arrows, or null
  async check() { if (!('VideoDecoder' in window) || !(await VideoDecoder.isConfigSupported({ codec, codedWidth: 3072, codedHeight: 1664 }).catch(() => ({}))).supported) { bad = 'Your browser is out of date and cannot show the radar. Update it, or use the current Chrome, Edge or Safari.'; notice(''); } },
};
})();
