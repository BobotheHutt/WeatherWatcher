"""T9g, the search over ways to draw the change from the radar part to the NBM (docs/TRANSITION.md; RESEARCH.md section 35e).

Reads the fields stored by t9f.py. Stage 1 (the screen) runs every family of docs/TRANSITION.md section 4 alone, each with three versions
of family E, on the screening runs, on the regional grid at half resolution (2 x 2 means; FSS windows 7 and 21 cells of 8.8 km,
the half-resolution counterparts of t9.py's 13 and 41). Every candidate gives a value at every pixel and frame (120 to 330 minutes,
every 5 minutes), drawn where it is 0.5 or more.

Terms: v, the learned estimate's value; c, the NBM 1-hour chance blended between hour midpoints; W(t), the weight on the radar part
(t9d.py's ramp); P2(t), the mix W v + (1 - W) c matched to the weighted quantiles of v and c over the covered area (t9d.py); S, the
switch at 180 minutes (decision D as recorded). Anchors: 150, 300 and every K minutes between.

Families (docs/TRANSITION.md section 4):
  base        P2
  A1 K        P2 at the anchors, values interpolated linearly in time between them
  A2 K        P2 at the anchors, moved along the optical flow from one anchor to the next and blended (in-between images)
  A3 K        as A1, but the pixels that change between two anchors change in the order A1 gives, an equal number in each frame;
              pixels that do not change between the anchors keep their side of 0.5
  C s         P2 smoothed in time (Gaussian, s minutes), the smoothing faded in over 2 s minutes from each end
  B r K p     a range around P2, narrowed to P2 at the ends and at anchors every K minutes (K = 0: the ends only), and a path in it:
              ranges w.125 and w.25 (P2 at weights W - d and W + d), e.05 and e.10 (P2 plus or minus that value), mem (anything
              between v and c); paths s20 and s40 (C's smoothing, clipped into the range), lazy (the value of the frame before, clipped
              into the range), A3 (A3 with anchors every 75 minutes, clipped into the range)
  D x         other weights: lin (W linear from 1 at 150 to 0 at 300), smooth (W = 1 - smoothstep over 150 to 300), g.25 and g.5 (W
              plus 0.25 or 0.5 times (v - 0.5), per pixel, between 150 and 300)
  E e         every candidate above with the NBM chance moved toward the radar part first: DIS optical flow from c at 120 minutes to v
              at 120 minutes (smoothed, sigma 8 cells, capped at 20 cells), applied to c at time t times e(t): e = 0 (none), W(t)
              (Ew) or the square root of W(t) (Er); so at 300 minutes and after the NBM is unmoved.
Measures per run and candidate: FSS sums and CSI counts against the MRMS flag at every frame from 150 to 300 minutes (t9f.py truth),
station CSI counts at the same frames (accuracy is reported for the frames within 15 minutes of 3, 3.5, 4 and 4.5 hours), the station hours from 3 to 5 hours drawn wet (any frame in the hour) against 0.01 in measured, the change between every
pair of frames, and flicker (pixels that change twice or more within 60 minutes).

    python3 t9g.py stage1 [N]      -> $WW_DATA/t9/search/stage1/<run>.npz
    python3 t9g.py report1         -> results/t9g_stage1.json and a ranked table
"""
import sys, os, json, glob, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t3, t9

FDIR = f'{t9.OUT}/fields'
SDIR = f'{t9.OUT}/search'
T = np.arange(120, 331, 5)                       # frames
TS = tuple(range(150, 301, 5))                 # frames scored (truth at every one)
BLOCKS = (180, 210, 240, 270)                  # accuracy is pooled over the frames within 15 minutes of these
FULL = os.environ.get('WW_FULL') == '1'         # stage 2: full resolution
WIN = (13, 41) if FULL else (7, 21)
SC = 1 if FULL else 2                           # grid cells per half-resolution cell
STAGE2 = ('base', 'B w.125 0 s40', 'B e.10 0 s20', 'B e.05 0 s20', 'B mem 0 s20', 'B w.25 0 s20', 'B w.125 0 s20', 'C 15', 'C 30',
          'A3 50', 'A3 30', 'A2 50', 'A3 50 Ew')    # fixed from stage 1 before any stage 2 run
KNOTS = ((150, 1.0), (180, 0.75), (210, 0.75), (240, 0.5), (270, 0.25), (300, 0.0))
WR = np.interp(T, [k[0] for k in KNOTS], [k[1] for k in KNOTS])


# ---- inputs ----------------------------------------------------------------------------------------------------------
def down(a):
    if FULL:
        return np.asarray(a, np.float32)
    H, W = a.shape[-2] // 2 * 2, a.shape[-1] // 2 * 2
    a = a[..., :H, :W]
    return a.reshape(a.shape[:-2] + (H // 2, 2, W // 2, 2)).mean(axis=(-3, -1))


def load(fn):
    z = np.load(fn)
    val = np.where(z['v'] > 0, (z['v'].astype(np.float32) - 1) / 20.0, 0.0)
    ok = down(z['valid'].astype(np.float32)) == 1.0
    v = np.zeros((len(T),) + ok.shape, np.float32)
    v[:val.shape[0]] = down(val)                 # 120 to 300; after 300 the radar part is not used (weight 0)
    c = down(z['c'].astype(np.float32) / 100.0).astype(np.float32)
    o = np.load(fn[:-4] + '_o.npz')['o5']; obs = np.full((o.shape[0],) + ok.shape, 255, np.uint8)
    for i in range(o.shape[0]):
        cov = down((o[i] != 255).astype(np.float32)) == 1.0
        obs[i] = np.where(cov, (down((o[i] == 1).astype(np.float32)) >= 0.5).astype(np.uint8), 255)
    live = {}
    if 'lz' in z.files:                              # the live map after 2 hours: dBZ, NaN where not covered
        lz = z['lz'].astype(np.float32); lz = np.where(lz > 0, lz - 1, np.nan)
        live = dict(lz=np.stack([down(np.nan_to_num(x, nan=-10.0)) for x in lz]).astype(np.float32), lmin=z['lmin'].astype(int))
    return dict(**live, issued=dt.datetime.fromisoformat(str(z['issued'])), v=v, c=c, ok=ok, obs=obs,
                sx=z['sx'] // SC, sy=z['sy'] // SC, sid=[str(x) for x in z['sid']])


# ---- building blocks -------------------------------------------------------------------------------------------------
class Run:
    def __init__(self, d):
        self.__dict__.update(d)
        self.idx = np.flatnonzero(self.ok.ravel())
        self.vs = [np.sort(self.v[i].ravel()[self.idx]) for i in range(len(T))]
        self.cache = {}
        from scipy.ndimage import uniform_filter
        self.tr = []                                   # per scored frame: covered, observed, and the observed field filtered
        for i in range(len(TS)):
            ob = self.obs[i]; okm = self.ok & (ob != 255); o = ob == 1; okf = okm.astype(np.float32)
            n = {w: np.maximum(uniform_filter(okf, w, mode='constant'), 1e-6) for w in WIN}
            po = {w: uniform_filter((o & okm).astype(np.float32), w, mode='constant') / n[w] for w in WIN}
            self.tr.append((okm, o, n, po))

    def match(self, m, tgt):
        out = m.copy(); flat = out.ravel(); o = np.argsort(flat[self.idx], kind='stable'); flat[self.idx[o]] = tgt
        return out

    def cshift(self, e):
        """the NBM chance at every frame, moved toward the radar part by e(t) times the flow (e: None, 'w' or 'r')"""
        key = ('c', e)
        if key not in self.cache:
            if e is None:
                self.cache[key] = self.c
            else:
                import cv2
                from scipy.ndimage import gaussian_filter
                a = np.clip(self.c[0] * 255, 0, 255).astype(np.uint8); b = np.clip(self.v[0] * 255, 0, 255).astype(np.uint8)
                F = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(a, b, None)
                F = np.stack([gaussian_filter(F[..., k], 8 * SC) for k in range(2)], -1)
                n = np.hypot(F[..., 0], F[..., 1]); F *= np.minimum(1, 20 * SC / np.maximum(n, 1e-6))[..., None]
                f = (WR if e == 'w' else np.sqrt(WR)).astype(np.float32)
                H, W = self.ok.shape; gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
                out = np.empty_like(self.c)
                for i in range(len(T)):
                    out[i] = cv2.remap(self.c[i], (gx - f[i] * F[..., 0]).astype(np.float32), (gy - f[i] * F[..., 1]).astype(np.float32), cv2.INTER_LINEAR,
                                       borderMode=cv2.BORDER_REPLICATE) if f[i] > 0 else self.c[i]
                self.cache[key] = out
        return self.cache[key]

    def p2(self, e, w=None, tag='W'):
        """P2 at every frame for weights w (per frame scalars, or per-pixel arrays), with the NBM moved by e"""
        key = ('p2', e, tag)
        if key not in self.cache:
            w = WR if w is None else w
            c = self.cshift(e); out = np.empty_like(c)
            for i in range(len(T)):
                wi = w[i]; wm = float(np.mean(wi)) if np.ndim(wi) else float(wi)
                if wm >= 1 and np.ndim(wi) == 0:
                    out[i] = self.v[i]
                elif wm <= 0 and np.ndim(wi) == 0:
                    out[i] = c[i]
                else:
                    cs = np.sort(c[i].ravel()[self.idx])
                    out[i] = self.match(wi * self.v[i] + (1 - wi) * c[i], wm * self.vs[i] + (1 - wm) * cs)
            self.cache[key] = out.astype(np.float32)
        return self.cache[key]


def anchors(K):
    return [150, 300] if K == 0 else list(range(150, 301, K)) + ([] if (300 - 150) % K == 0 else [300])


def fi(t):
    return int((t - 120) // 5)


def interp_anchor(P, K):
    m = P.copy()
    A = anchors(K)
    for a, b in zip(A, A[1:]):
        for t in range(a + 5, b, 5):
            f = (t - a) / (b - a); m[fi(t)] = (1 - f) * P[fi(a)] + f * P[fi(b)]
    return m


def warp(img, D, s):
    import cv2
    H, W = img.shape; gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    return cv2.remap(img, (gx - s * D[..., 0]).astype(np.float32), (gy - s * D[..., 1]).astype(np.float32), cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REPLICATE)


def motion_anchor(P, K):
    import cv2
    from scipy.ndimage import gaussian_filter
    m = P.copy(); A = anchors(K)
    for a, b in zip(A, A[1:]):
        Pa, Pb = P[fi(a)], P[fi(b)]
        F = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(
            np.clip(Pa * 255, 0, 255).astype(np.uint8), np.clip(Pb * 255, 0, 255).astype(np.uint8), None)
        F = np.stack([gaussian_filter(F[..., k], 2 * SC) for k in range(2)], -1)
        for t in range(a + 5, b, 5):
            f = (t - a) / (b - a)
            m[fi(t)] = (1 - f) * warp(Pa, F, f) + f * warp(Pb, -F, 1 - f)
    return m


def sched_anchor(P, K, ok):
    m = interp_anchor(P, K); A = anchors(K)
    for a, b in zip(A, A[1:]):
        va, vb = P[fi(a)], P[fi(b)]; wa, wb = va >= 0.5, vb >= 0.5
        nf = (b - a) // 5
        ch = (wa != wb) & ok
        same = ~ch
        for t in range(a + 5, b, 5):                       # no flicker where the anchors agree
            x = m[fi(t)]; x[same & wa] = np.maximum(x[same & wa], 0.5); x[same & ~wa] = np.minimum(x[same & ~wa], 0.4999)
        if not ch.any():
            continue
        with np.errstate(divide='ignore', invalid='ignore'):
            tc = a + np.clip((0.5 - va[ch]) / (vb[ch] - va[ch]), 0, 1) * (b - a)
        r = np.argsort(np.argsort(tc, kind='stable'), kind='stable')
        k = np.minimum(r * nf // max(len(r), 1), nf - 1)            # changes between frame a + 5k and a + 5(k + 1)
        ts = a + 5 * k + 2.5
        for t in range(a + 5, b, 5):
            pa, pb = va[ch], vb[ch]
            x = np.where(t <= ts, pa + (0.5 - pa) * (t - a) / (ts - a), 0.5 + (pb - 0.5) * (t - ts) / (b - ts))
            x = np.where(t <= ts, np.where(pa >= 0.5, np.maximum(x, 0.5), np.minimum(x, 0.4999)),
                         np.where(pb >= 0.5, np.maximum(x, 0.5), np.minimum(x, 0.4999)))
            mm = m[fi(t)]; mm[ch] = x
    return m


def smooth_time(P, s):
    from scipy.ndimage import gaussian_filter1d
    S = gaussian_filter1d(P, s / 5.0, axis=0, mode='nearest')
    g = np.clip(np.minimum(T - 150, 300 - T) / (2.0 * s), 0, 1)[:, None, None]
    return P + g * (S - P)


def taper(K, t, width=15.0):
    A = anchors(K)
    return min(1.0, min(abs(t - a) for a in A) / width) if 150 < t < 300 else 0.0


# ---- the candidates ----------------------------------------------------------------------------------------------------
def candidates():
    out = []
    for e in (None, 'w', 'r'):
        E = '' if e is None else f' E{e}'
        out.append(('base' + E, e, ('base',)))
        for K in (15, 30, 50, 75):
            for kind in ('A1', 'A2', 'A3'):
                out.append((f'{kind} {K}{E}', e, (kind, K)))
        for s in (15, 30, 60):
            out.append((f'C {s}{E}', e, ('C', s)))
        for r in ('w.125', 'w.25', 'e.05', 'e.10', 'mem'):
            for K in (0, 30, 50, 75):
                for p in ('s20', 's40', 'lazy', 'A3'):
                    out.append((f'B {r} {K} {p}{E}', e, ('B', r, K, p)))
        for x in ('lin', 'smooth', 'g.25', 'g.5'):
            out.append((f'D {x}{E}', e, ('D', x)))
    return out


def live(R):
    """the live map (main): at 120 minutes reflectivity of 10 dBZ or more or the learned estimate's states (as the page draws both), then
    reflectivity of 10 dBZ or more, moved between the extrapolation at 120 minutes and the blend's whole hours along the optical flow between them (in-between
    images as the page makes them, approximately); returned as a value drawn at 0.5"""
    import cv2
    from scipy.ndimage import gaussian_filter
    Z, mins = R.lz, list(R.lmin); m = np.empty_like(R.v)
    flows = []
    for a, b in zip(Z, Z[1:]):
        F = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(
            np.clip((a + 10) * 2.5, 0, 255).astype(np.uint8), np.clip((b + 10) * 2.5, 0, 255).astype(np.uint8), None)
        flows.append(np.stack([gaussian_filter(F[..., k], 2 * SC) for k in range(2)], -1))
    for i, t in enumerate(T):
        if t <= 120:                                 # the page at 120 minutes: reflectivity of 10 dBZ or more, or the estimate's states
            m[i] = np.maximum(R.v[i], 0.5 + (Z[0] - 10.0) / 100.0) if t == 120 else R.v[i]; continue
        k = max(j for j in range(len(mins)) if mins[j] <= t) if t < mins[-1] else len(mins) - 1
        if k == len(mins) - 1:
            z = Z[k]
        else:
            f = (t - mins[k]) / (mins[k + 1] - mins[k]); F = flows[k]
            z = (1 - f) * warp(Z[k], F, f) + f * warp(Z[k + 1], -F, 1 - f)
        m[i] = 0.5 + (z - 10.0) / 100.0
    return m


def build(R, e, spec):
    kind = spec[0]
    if kind == 'base':
        return R.p2(e)
    if kind == 'A1':
        return interp_anchor(R.p2(e), spec[1])
    if kind == 'A2':
        return motion_anchor(R.p2(e), spec[1])
    if kind == 'A3':
        return sched_anchor(R.p2(e), spec[1], R.ok)
    if kind == 'C':
        return smooth_time(R.p2(e), spec[1])
    if kind == 'D':
        x = spec[1]
        if x == 'lin':
            w = np.clip((300 - T) / 150.0, 0, 1)
        elif x == 'smooth':
            u = np.clip((T - 150) / 150.0, 0, 1); w = 1 - u * u * (3 - 2 * u)
        else:
            g = float(x[1:]); w = [np.clip(WR[i] + g * (R.v[i] - 0.5), 0, 1) if 0 < WR[i] < 1 else WR[i] for i in range(len(T))]
        return R.p2(e, w, x)
    if kind == 'B':
        _, r, K, p = spec
        P = R.p2(e)
        if r.startswith('w'):
            d = float(r[1:])
            lo_w = np.clip(WR - np.minimum(d, np.minimum(WR, 1 - WR)), 0, 1); hi_w = np.clip(WR + np.minimum(d, np.minimum(WR, 1 - WR)), 0, 1)
            a, b = R.p2(e, lo_w, f'lo{d}'), R.p2(e, hi_w, f'hi{d}')
            lo, hi = np.minimum(a, b), np.maximum(a, b)
        elif r.startswith('e'):
            d = float(r[1:]); lo, hi = P - d, P + d
        else:
            c = R.cshift(e); lo, hi = np.minimum(R.v, c), np.maximum(R.v, c)
            lo, hi = np.minimum(lo, P), np.maximum(hi, P)
        tp = np.array([taper(K, t) for t in T], np.float32)[:, None, None]
        lo, hi = P - tp * (P - lo), P + tp * (hi - P)
        if p == 'lazy':
            m = P.copy()
            for i in range(1, len(T)):
                m[i] = np.clip(m[i - 1], lo[i], hi[i])
            return m
        tgt = smooth_time(P, 20) if p == 's20' else smooth_time(P, 40) if p == 's40' else sched_anchor(P, 75, R.ok)
        return np.clip(tgt, lo, hi)
    raise ValueError(spec)


# ---- measures ----------------------------------------------------------------------------------------------------------
def measure(R, m, truth_st, hours):
    d = (m >= 0.5) & R.ok[None]
    ch = d[1:] ^ d[:-1]
    jumps = np.stack([np.r_[0, ch.reshape(len(T) - 1, -1).sum(1)], d.reshape(len(T), -1).sum(1)], 1)
    # flicker: pixels that change twice or more within any 60 minutes (12 frame steps)
    cs = np.cumsum(np.concatenate([np.zeros((1,) + ch.shape[1:], np.int16), ch.astype(np.int16)]), 0)
    win = cs[12:] - cs[:-12]
    flick = np.array([int((win >= 2).any(0).sum()), int(ch.any(0).sum())])
    from scipy.ndimage import uniform_filter
    F = np.zeros((len(TS), len(WIN), 2)); C = np.zeros((len(TS), 3)); ST = np.zeros((len(TS), 3))
    for k, L in enumerate(TS):
        i = fi(L); okm, o, n, po = R.tr[k]
        for j, w in enumerate(WIN):
            pf = uniform_filter((d[i] & okm).astype(np.float32), w, mode='constant') / n[w]
            F[k, j] = [np.sum((pf[okm] - po[w][okm]) ** 2), np.sum(pf[okm] ** 2 + po[w][okm] ** 2)]
        C[k] = [(d[i] & o & okm).sum(), (~d[i] & o & okm).sum(), (d[i] & ~o & okm).sum()]
        y = truth_st[k]; s = d[i][R.sy, R.sx]; g = np.isfinite(y) & R.ok[R.sy, R.sx]; yy = y == 1
        ST[k] = [(s & yy & g).sum(), (~s & yy & g).sum(), (s & ~yy & g).sum()]
    HR = np.zeros((len(hours), 3))
    for k, (frames, y) in enumerate(hours):
        if not frames:
            continue
        s = np.any(np.stack([d[fi(t)][R.sy, R.sx] for t in frames]), 0); g = np.isfinite(y) & R.ok[R.sy, R.sx]; yy = y >= 0.01
        HR[k] = [(s & yy & g).sum(), (~s & yy & g).sum(), (s & ~yy & g).sum()]
    return dict(jumps=jumps, flick=flick, fss=F, ct=C, st=ST, hr=HR)


def truths(R, at):
    d = dt.datetime.strptime(at[:8], '%Y%m%d'); t0 = R.issued
    old = t9.STEPS; t9.STEPS = tuple(TS)
    try:
        y = t9.truth_steps(d, t0, R.sid)
    finally:
        t9.STEPS = old
    a = np.load(f'{t3.OUT}/amt_{d:%Y%m%d}.npz'); ta = dt.datetime.fromisoformat(str(a['t0'])); amt = a['amt']
    pos = {s['id']: i for i, s in enumerate(t3.stations())}; si = np.array([pos.get(s, -1) for s in R.sid])
    hours = []
    h0 = t0.replace(minute=0, second=0, microsecond=0)
    for k in (3, 4):                                  # the hours H+3 to H+4 and H+4 to H+5: inside the change
        hs = h0 + dt.timedelta(hours=k); a0 = (hs - t0).total_seconds() / 60
        frames = [int(t) for t in T if a0 <= t < a0 + 60]
        h = round((hs + dt.timedelta(hours=1) - ta).total_seconds() / 3600)
        yy = amt[h][si].astype(np.float32) if 0 <= h < amt.shape[0] else np.full(len(si), np.nan, np.float32)
        yy[si < 0] = np.nan
        hours.append((frames, yy))
    return y, hours


HELD_RULE = 'A3 50'                                    # chosen by stage 2 on development dates (b1fe28b), fixed before any held-out run
HELD = os.environ.get('WW_HELD') == '1'


def stage1_job(fn):
    at = os.path.basename(fn)[:-4]; out = f"{SDIR}/{'held' if HELD else 'stage2' if FULL else 'stage1'}/{at}.npz"
    if os.path.exists(out):
        return at, 'cached'
    try:
        R = Run(load(fn)); y, hours = truths(R, at)
        res = {}
        # S: the switch at 180 minutes, unmoved NBM
        S = np.where((T <= 180)[:, None, None], R.v, R.c)
        for k, v in measure(R, S, y, hours).items():
            res[f'S|{k}'] = v
        if hasattr(R, 'lz'):
            for k, v in measure(R, live(R), y, hours).items():
                res[f'live|{k}'] = v
        last = 'start'
        for name, e, spec in candidates():
            if HELD and name not in ('base', HELD_RULE):
                continue
            if FULL and name not in STAGE2:
                continue
            if e != last:                              # keep only one version of the NBM's fields in memory
                R.cache = {k: v for k, v in R.cache.items() if k[1] is None and k[0] == 'c'}; last = e
            m = build(R, e, spec)
            for k, v in measure(R, m, y, hours).items():
                res[f'{name}|{k}'] = v
        np.savez_compressed(out, **res)
        return at, 'ok'
    except Exception as ex:
        import traceback
        return at, f'FAIL {ex} {traceback.format_exc()[-400:]}'


# ---- report ------------------------------------------------------------------------------------------------------------
TOL_FSS = {180: 0.013, 210: 0.009, 240: 0.011, 270: 0.003}     # docs/TRANSITION.md section 3
TOL_ST = {180: 0.007, 210: 0.008, 240: 0.015, 270: 0.003}


def report(stage):
    files = sorted(glob.glob(f'{SDIR}/{stage}/*.npz'))
    agg, bydate = {}, {}
    for f in files:
        z = np.load(f); d = os.path.basename(f)[:8]
        for key in z.files:
            name, k = key.split('|')
            a = agg.setdefault(name, {})
            if k == 'jumps':
                a.setdefault('jumps', []).append(z[key])
            else:
                a[k] = a.get(k, 0) + z[key]
                b = bydate.setdefault(name, {}).setdefault(d, {}); b[k] = b.get(k, 0) + z[key]
    csi = lambda c: c[..., 0] / np.maximum(c.sum(-1), 1)
    rows = {}
    for name, a in agg.items():
        J = np.stack(a['jumps'])                                      # runs x frames x [changed, area]
        tot_c, tot_a = J[:, :, 0].sum(0), J[:, :, 1].sum(0)
        rel = tot_c[1:] / np.maximum((tot_a[1:] + tot_a[:-1]) / 2, 1)
        per = J[:, 1:, 0] / np.maximum((J[:, 1:, 1] + J[:, :-1, 1]) / 2, 1000)
        def blk(L, arr):
            k = [i for i, t in enumerate(TS) if abs(t - L) <= 15]
            return arr[k].sum(0)
        fsb = {L: blk(L, a['fss']) for L in BLOCKS}
        rows[name] = {'max_jump': float(rel.max()), 'at': int(T[1:][rel.argmax()]), 'median_jump': float(np.median(rel[1:])),
                      'p95_run_max_jump': float(np.percentile(per.max(1), 95)),
                      'flicker': float(a['flick'][0] / max(a['flick'][1], 1)),
                      'fss7': {L: round(float(1 - fsb[L][0, 0] / fsb[L][0, 1]), 4) for L in BLOCKS},
                      'fss21': {L: round(float(1 - fsb[L][1, 0] / fsb[L][1, 1]), 4) for L in BLOCKS},
                      'csi': {L: round(float(csi(blk(L, a['ct']))), 4) for L in BLOCKS},
                      'st': {L: round(float(csi(blk(L, a['st']))), 4) for L in BLOCKS},
                      'hour_csi': [round(float(x), 4) for x in csi(a['hr'])]}
    base = rows['base']; S = rows['S']
    for name, r in rows.items():
        short = {L: base['fss7'][L] - r['fss7'][L] for L in TOL_FSS}
        shs = {L: base['st'][L] - r['st'][L] for L in TOL_ST}
        r['fss_shortfall'] = {L: round(v, 4) for L, v in short.items()}
        r['st_shortfall'] = {L: round(v, 4) for L, v in shs.items()}
        r['beats_switch'] = all(r['fss7'][L] > S['fss7'][L] and r['st'][L] > S['st'][L] for L in TOL_FSS)
        r['within_tol'] = all(short[L] <= TOL_FSS[L] for L in TOL_FSS) and all(shs[L] <= TOL_ST[L] for L in TOL_ST)
        r['passes'] = r['beats_switch'] and r['within_tol']
    # 95% intervals over dates of the differences from P2 (base) and from the switch (S), per block
    def blkv(b, L, k, j=0):
        ks = [i for i, t in enumerate(TS) if abs(t - L) <= 15]
        x = b[k][ks].sum(0)
        return (1 - x[j, 0] / max(x[j, 1], 1e-9)) if k == 'fss' else x[0] / max(x.sum(), 1)
    rng = np.random.default_rng(0); dates = sorted(bydate['base'])
    draws = [rng.integers(0, len(dates), len(dates)) for _ in range(1000)]
    for name, r in (rows.items() if FULL else []):
        r['ci'] = {}
        for ref in ('base', 'S'):
            for k in ('fss', 'st'):
                for L in TOL_FSS:
                    out = []
                    for dr in draws:
                        sa, sb = {}, {}
                        for i in dr:
                            for kk in (k,):
                                sa[kk] = sa.get(kk, 0) + bydate[name][dates[i]][kk]; sb[kk] = sb.get(kk, 0) + bydate[ref][dates[i]][kk]
                        out.append(blkv(sa, L, k) - blkv(sb, L, k))
                    r['ci'][f'{name}-{ref} {k} {L}'] = [round(float(x), 4) for x in np.percentile(out, [50, 2.5, 97.5])]
    os.makedirs(t9.RES, exist_ok=True)
    json.dump({'runs': len(files), 'rows': rows}, open(f'{t9.RES}/t9g_{stage}.json', 'w'), indent=1)
    order = sorted(rows, key=lambda n: (not rows[n]['passes'], rows[n]['max_jump'], rows[n]['flicker'], rows[n]['median_jump']))
    print(len(files), 'runs;', sum(r['passes'] for r in rows.values()), 'of', len(rows), 'pass')
    print(f"{'name':28s} pass  maxJ   at  p95run  flick  medJ  | FSS7 180 210 240 270 | st 180 210 240 270 | hours")
    for n in order:
        r = rows[n]
        print(f"{n:28s} {'yes ' if r['passes'] else ' no '} {r['max_jump']:.3f} {r['at']:4d} {r['p95_run_max_jump']:.3f} {r['flicker']:.3f} "
              f"{r['median_jump']:.3f} | " + ' '.join(f"{r['fss7'][L]:.3f}" for L in TOL_FSS) + ' | ' +
              ' '.join(f"{r['st'][L]:.3f}" for L in TOL_ST) + ' | ' + ' '.join(f'{x:.3f}' for x in r['hour_csi']))


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'stage1':
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        os.makedirs(f'{SDIR}/stage1', exist_ok=True)
        files = sorted(f for f in glob.glob(f'{FDIR}/dev/*.npz') if not f.endswith('_o.npz'))
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(stage1_job, files)):
                print(i + 1, len(files), at, s, flush=True)
    elif cmd == 'report1':
        report('stage1')
    elif cmd == 'stage2':                              # WW_FULL=1
        assert FULL
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 2
        os.makedirs(f'{SDIR}/stage2', exist_ok=True)
        files = sorted(f for f in glob.glob(f'{FDIR}/dev/*.npz') if not f.endswith('_o.npz'))
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(stage1_job, files)):
                print(i + 1, len(files), at, s, flush=True)
    elif cmd == 'report2':
        report('stage2')
    elif cmd == 'held':                                # WW_FULL=1 WW_HELD=1: the final check of HELD_RULE
        assert FULL and HELD
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 2
        os.makedirs(f'{SDIR}/held', exist_ok=True)
        files = sorted(f for f in glob.glob(f'{FDIR}/held/*.npz') if not f.endswith('_o.npz') and 'tmp' not in f)
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(stage1_job, files)):
                print(i + 1, len(files), at, s, flush=True)
    elif cmd == 'reportheld':
        report('held')
