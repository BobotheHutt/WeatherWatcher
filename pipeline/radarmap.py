#!/usr/bin/env python3
"""What the radar map shows at any minute, from an hour back to the end of its forecast: the picture itself, worked out from the files of one radar run in the public bucket. pipeline/radarfield.py makes the page's
moving picture and the place forecast from it.

    R = Run(data, base, meta); R.scan(); R.growing(G); R.picture(t) -> Picture: the reflectivity over the country at 1 km, and how solid it is drawn, snow, ice and hail at 2 km or coarser

A picture is not one scan but the scans around its time (about 8 minutes of them, fewer at the newest), each moved to that time along a steadied motion and blended: the scans differ from one to the next, and
played one after another the storms shake. The first two hours carry the newest scan's own detail (below) and grow and fade by region (pipeline/growth.py). From 106 to 126 minutes the 1 km forecast passes into the
map's later field; both are moved to the picture's own time. When the later field has the storms far from where the 1 km forecast has them (handover), the loop is to end before it."""
import collections, io, json, tarfile, time, datetime as dt, concurrent.futures as cf, urllib.request
import numpy as np, cv2
from PIL import Image
import growth

Picture = collections.namedtuple('Picture', 'dbz solid snow ice hail')       # dbz: H1 x W1, 10 where dry; solid, snow, ice: H x W, 0 to 1; hail: about 2 km, 0 to 1, or None
DATA = 'https://data.weatherwatcher.net/'
DT, GW, GH, WORLD, W, H = 3, 219, 143, 32768, 1750, 1143          # minutes between the times the motion is kept at; its grid; the map's size at 1 km; the country at 2 km
gx = lambda l: (l + 180) / 360 * WORLD
gy = lambda a: (1 - np.log(np.tan(np.pi / 4 + np.radians(a) / 2)) / np.pi) / 2 * WORLD
X0, Y0, X1, Y1 = gx(-130.), gy(55.), gx(-60.), gy(20.)
W1, H1, TX, TY = int(X1 - X0), int(Y1 - Y0), int(X0 // 512), int(Y0 // 512)
HD = 1142                                                     # the rows of the 2 km pictures that are used
NX, NY = int((X1 - 1e-6) // 512) - TX + 1, int((Y1 - 1e-6) // 512) - TY + 1
OX, OY, SC = X0 - TX * 512, Y0 - TY * 512, W / (X1 - X0)


def http(url, tries=4):
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'weatherwatcher'}), timeout=60).read()
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(1 + 2 * k)


def ss(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)


# ---- only where there is weather. About a tenth of the country has any echo; the 1 km steps work on the blocks of 64 pixels that can hold some and leave the rest dry (10 dBZ)
def use(w1, h1):
    """another area (pipeline/region.py), of w1 x h1 pixels of the same size, multiples of 32, its coarse pictures at half of that (an island's showers are a few km across); for the whole process. The lower 48 needs no call"""
    global W1, H1, W, H, HD, GW, GH, SC, BH, BW
    W1, H1, W, H, HD, GW, GH, SC = w1, h1, w1 // 2, h1 // 2, h1 // 2, w1 // 32, h1 // 32, .5; BH, BW = -(-H1 // BLK), -(-W1 // BLK)


BLK = 64
BH, BW = -(-H1 // BLK), -(-W1 // BLK)


def pool(a, b=BLK):                                           # the largest value of every block
    h, w = a.shape; H_, W_ = -(-h // b), -(-w // b)
    return cv2.dilate(a, np.ones((b, b), np.uint8), anchor=(0, 0), borderType=cv2.BORDER_CONSTANT, borderValue=0)[::b, ::b][:H_, :W_]


def spans(m, b, h, w):                                        # the blocks as rectangles: neighbors in a row together, across a gap of one block too
    for y, row in enumerate(m):
        x = np.flatnonzero(row)
        if len(x):
            for g in np.split(x, np.flatnonzero(np.diff(x) > 2) + 1): yield slice(y * b, min(y * b + b, h)), slice(g[0] * b, min(g[-1] * b + b, w))


def blend(A, P, d, q, v, off, k, h, w, b, thr):
    """sum of q x (picture moved by d minutes along v), and the blocks worked on: those a picture has a value over thr for, with a block to spare. k: pixels of v's grid a pixel here; v in pixels here"""
    m = np.zeros((-(-h // b), -(-w // b)), bool); cy, cx = np.mgrid[0:m.shape[0], 0:m.shape[1]].astype(np.float32) * b + b / 2; vb = cv2.remap(v, cx * k - .5, cy * k - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); o = np.zeros((h, w), np.float32)
    for p, e in zip(P, d):
        y, x = ((cy + off[1] + e * vb[..., 1]) // b).astype(int), ((cx + off[0] + e * vb[..., 0]) // b).astype(int); ok = (y >= 0) & (x >= 0) & (y < p.shape[0]) & (x < p.shape[1]); m |= ok & (p[np.clip(y, 0, p.shape[0] - 1), np.clip(x, 0, p.shape[1] - 1)] > thr)
    for sy, sx in spans(m, b, h, w):
        yy, xx = np.mgrid[sy, sx].astype(np.float32); vv = cv2.remap(v, (xx + .5) * k - .5, (yy + .5) * k - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); t = 0
        for a, e, c in zip(A, d, q): t = t + np.float32(c) * window(a, xx + np.float32(off[0]) + e * vv[..., 0], yy + np.float32(off[1]) + e * vv[..., 1])
        o[sy, sx] = t
    return o, m


def window(a, x, y):                                          # cv2.remap that reads only the part of a it needs
    x0, y0 = max(int(x.min()) - 2, 0), max(int(y.min()) - 2, 0); a = a[y0:max(int(y.max()) + 3, y0 + 1), x0:max(int(x.max()) + 3, x0 + 1)]
    return cv2.remap(a, x - x0, y - y0, cv2.INTER_LINEAR) if a.size else np.zeros_like(x)


def window8(a, x, y):                                         # the same for the bands, kept as int8
    x0, y0 = max(int(x.min()) - 2, 0), max(int(y.min()) - 2, 0); a = a[y0:max(int(y.max()) + 3, y0 + 1), x0:max(int(x.max()) + 3, x0 + 1)]
    return cv2.remap(a.astype(np.float32), x - x0, y - y0, cv2.INTER_LINEAR) if a.size else np.zeros_like(x)


class Run:
    def __init__(self, data, base, meta):
        self.m = m = meta; P, L, F, f = m['precip'], m['long'], m['long']['field'], m['fine']; t0 = dt.datetime.fromisoformat(m['issued'][:19]); mins = lambda s: (dt.datetime.fromisoformat(s[:19]) - t0).total_seconds() / 60
        our = {0: P['base'] + 'regional/o0.png', **{int(n[1:]): P['base'] + f'regional/{n}.png' for n in P['frames'] if n[0] == 'f'}}
        our.update({round(mins(e['time']), 2): e['base'] + 'regional/o0.png' for e in P.get('past', []) if -66 <= mins(e['time']) < 0})
        fld = [(x['minutes'], F['base'] + f"regional/{x['name']}.png", L['base'] + f"flow/{x['flow']}.png" if x.get('flow') else None) for x in F['frames']]
        need = [*our.values(), *[x[1] for x in fld], *{x[2] for x in fld if x[2]}, *[s['file'] for s in f['scans']], f['forecast']['file']]
        have = {}                                              # the run's own frames come in one file (pipeline/bundle.py); without it, one by one
        if m.get('bundle'):
            try:
                with tarfile.open(fileobj=io.BytesIO(http(data + m['bundle']))) as t: have = {x.name: t.extractfile(x).read() for x in t if x.isfile()}
            except Exception as e: print(f'::warning::the bundle of frames could not be read ({type(e).__name__})')
        with cf.ThreadPoolExecutor(16) as ex:
            def get(p):
                if p in have: return p, have[p]
                try: return p, http(data + p)
                except Exception: return p, None              # a frame of the past hour can be gone already
            B = dict(ex.map(get, need))
        png = lambda p: np.array(Image.open(io.BytesIO(B[p]))).astype(np.float32); our = {k: p for k, p in our.items() if B[p]}; fld = [x for x in fld if B[x[1]]]
        if 0 not in our or len(fld) < 8 or not B[f['forecast']['file']]: raise RuntimeError('files of the run are missing')
        # a chance of 10% in the estimate's stored values, which are the chance + 0.5 - the model's threshold (present.predict): a dry place holds 0.125, not 0. On 8 days of station
        # reports (2026-12-14 to 22) precipitation fell at 8% of the places at 0.20 and 12% at 0.25. Without the learned estimate (the MRMS flag's share) 0.1
        self.low = .6 - float(P.get('threshold', .375)) if P.get('method') == 'learned' else .1
        # our estimate to 2 hours (drawn, snow, ice; type weighted by the estimate) and the finished field after (solid, snow, ice, reflectivity; weighted by how solid)
        self.OT = np.array(sorted(our)); self.O = []
        for k in self.OT: a = png(our[k]); v = np.clip((a[..., 0] - 1) / 20, 0, 1); self.O.append(np.dstack([v, a[..., 1] / 255 * v, a[..., 2] / 255 * v]))
        self.FT = np.array([x[0] for x in fld], float); self.F = []
        for x in fld:
            a = png(x[1]); g, s = a[..., 1], a[..., 2] / 255; v = np.maximum(a[..., 0] - 1, 12); b = lambda q: cv2.GaussianBlur(q, (0, 0), 1.6); v = np.where(s > .02, b(v * s) / np.maximum(b(s), .01), 12)      # stored in steps of 5 dBZ: the steps smoothed
            self.F.append(np.dstack([s, np.where(g >= 128, 0, g / 100) * s, np.where(g >= 128, (g - 128) / 127, 0) * s, v * s]))
        # the 1 km scans and forecast: reflectivity, and hail at 2 km
        J = []
        for s in f['scans']:
            if B[s['file']]: b = B[s['file']]; ix = json.loads(b[8:8 + int(b[:8])]); J.append((mins(s['time']), b, ix['tiles'], ix['flow']))
        b = B[f['forecast']['file']]; ix = json.loads(b[8:8 + int(b[:8])])
        J += [(float(l), b, ix['frames'][str(l)], ix['flow']) for l in f['forecast'].get('leads_all', f['forecast']['leads'])]
        def put(j):
            M, Q = np.zeros((NY * 512, NX * 512), np.uint8), np.zeros((NY * 256, NX * 256), np.uint8); any_ = False
            for k, (o, n) in j[2].items():
                x, y = map(int, k.split('/')); a = np.array(Image.open(io.BytesIO(j[1][o:o + n])))[16:-16, 16:-16]; y, x = y - TY, x - TX
                M[y * 512:y * 512 + 512, x * 512:x * 512 + 512] = a[..., 0]; hl = a[..., 1] == 204
                if hl.any(): any_ = True; Q[y * 256:y * 256 + 256, x * 256:x * 256 + 256] = hl.reshape(256, 2, 256, 2).max((1, 3)) * 255
            return M, Q if any_ else None
        with cf.ThreadPoolExecutor(4) as ex: Z = list(ex.map(put, J))
        order = np.argsort([j[0] for j in J]); self.ST = np.array([J[i][0] for i in order]); self.S = [Z[i] for i in order]
        near_ = lambda a: cv2.dilate(a, np.ones((3, 3), np.uint8))
        with cf.ThreadPoolExecutor(4) as ex: self.P = list(ex.map(lambda z: (near_(pool(z[0])), None if z[1] is None else near_(pool(z[1], 32))), self.S))
        # the motion, 1 km pixels a minute
        sm = lambda v: cv2.GaussianBlur(cv2.resize(v, (GW, GH), interpolation=cv2.INTER_AREA), (0, 0), 2.5); seen, mo = {}, []
        for t, b, _, fl in J:
            if id(b) not in seen: seen[id(b)] = sm(np.array(Image.open(io.BytesIO(b[fl[0]:sum(fl)]))).astype(np.float32)[..., :2] / 2 - 64) / 10
            mo.append((t, seen[id(b)]))
        for x in fld:
            if x[2] and B[x[2]]: mo.append((x[0], sm((png(x[2])[..., :2] - 128) * .5) / 10))
        mt = np.array([x[0] for x in mo]); dens = np.array([np.exp(-.5 * ((mt - t) / 8) ** 2).sum() for t in mt])
        self.TT = list(range(-60, int(self.FT[-1]) + 1, DT)); self.MO = {}
        for t in self.TT: w = np.exp(-.5 * ((mt - t) / 12) ** 2) / dens; w /= w.sum(); self.MO[t] = sum(np.float32(a) * x[1] for a, x in zip(w, mo) if a > 1e-4)
        self.gx, self.gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32)); self.G = None

    def along(self, ts, A, near, t, v, s):
        """the pictures around minute `near`, moved along v to minute t, blended"""
        q = np.exp(-.5 * ((ts - near) / s) ** 2); q = np.where(q > q.max() * .02, q, 0); q /= q.sum(); o = 0
        for i in np.nonzero(q)[0]: d = np.float32(ts[i] - t); o = o + np.float32(q[i]) * cv2.remap(A[i], self.gx + d * v[..., 0], self.gy + d * v[..., 1], cv2.INTER_LINEAR)
        return o

    def coarse(self, t):
        """how solid (measured: drawn or not; from 30 minutes on faint at a chance of 10% to full at 50%, as the later field), snow, ice, and the later field's reflectivity with its weight"""
        v = cv2.resize(self.MO[t], (W, H), interpolation=cv2.INTER_CUBIC) * np.float32(SC); k = float(ss(t, 105, 135)); n = f = None
        if k < 1: a = self.along(self.OT, self.O, min(t, 120), t, v, 4.); q = np.maximum(a[..., 0], .02); u = np.float32(ss(t, 0, 30)); n = ((1 - u) * ss(a[..., 0], .38, .62) + u * np.clip((a[..., 0] - self.low) / (.5 - self.low), 0, 1), a[..., 1] / q, a[..., 2] / q)
        if t > 100: a = self.along(self.FT, self.F, max(t, 130), t, v, 7. if t < 190 else 9.); q = np.maximum(a[..., 0], .01); f = (a[..., 0], a[..., 1] / q, a[..., 2] / q, a[..., 3] / q)
        if n is None: return f
        if f is None: return (*n, None)
        so = (1 - k) * n[0] + k * f[0]; q = np.maximum(so, .01); mix = lambda a, b: ((1 - k) * n[0] * a + k * f[0] * b) / q; return so, mix(n[1], f[1]), mix(n[2], f[2]), np.where(f[0] > .02, f[3], 12)

    def fine(self, t):
        """the 1 km reflectivity over the country at minute t (10 where dry), hail (0 to 1, 2 km) or None, and the blocks that are not dry"""
        v = cv2.resize(self.MO[t], (W1 // 4, H1 // 4), interpolation=cv2.INTER_CUBIC); s = 1.3 if abs(t) < 1.5 else 2. if t < 0 else 2.2; q = np.exp(-.5 * ((self.ST - min(t, 120)) / s) ** 2); q = np.where(q > q.max() * .03, q, 0); q /= q.sum(); ix = np.nonzero(q)[0]
        o, m = blend([self.S[i][0] for i in ix], [self.P[i][0] for i in ix], [np.float32(self.ST[i] - t) for i in ix], q[ix], v, (OX, OY), .25, H1, W1, BLK, 11); z = np.full((H1, W1), 10, np.float32); hx = [i for i in ix if self.S[i][1] is not None]
        hl = blend([self.S[i][1] for i in hx], [self.P[i][1] for i in hx], [np.float32(self.ST[i] - t) for i in hx], q[hx] / 255, v / 2, (OX / 2, OY / 2), .5, H1 // 2, W1 // 2, 32, 0)[0] if hx else None
        for i in spans(m, BLK, H1, W1): z[i] = np.maximum(5 + (o[i] - 1) * .5, 10)
        return z, hl, m

    def scan(self):                                           # the newest scan's bands, at 1 km (5 a dBZ) and at the country's 2 km
        z = self.fine(0)[0]; self.B1 = [np.clip(np.rint(b * 5), -127, 127).astype(np.int8) for b in bands(z, 1.)[0]]; self.strong = cv2.resize(np.float32(z >= 40), (W, H), interpolation=cv2.INTER_AREA); z = cv2.resize(z, (W, H), interpolation=cv2.INTER_AREA); self.B2, self.m2 = bands(z, 1 / SC); self.N0 = above(z, self.coarse(0)[0])

    def level(self, z, so, m):
        """the strengths of a picture set so that as much area is at each strength as in the newest scan (from 28 dBZ, none below 18, 10 dBZ at most): blending pictures flattens the storms and the
        detail raises them; without this the strong storms were 1.8 times too large at 90 minutes and halved at the handover"""
        n = above(cv2.resize(z, (W, H), interpolation=cv2.INTER_AREA), so); u = np.interp(-n, np.arange(len(LEVELS)) * 1e-6 - self.N0, LEVELS)
        q = np.maximum.accumulate(LEVELS + ss(LEVELS, 18, 28) * np.clip(u - LEVELS, -10, 10)); x = np.append(LEVELS, 100.); q = np.append(q, max(q[-1], 100.))
        for i in spans(m, BLK, H1, W1): z[i] = np.interp(z[i], x, q)

    def moved(self, t):                                       # how far what is at each place has come since the newest scan, 1 km pixels
        X, Y = np.meshgrid(np.arange(GW, dtype=np.float32), np.arange(GH, dtype=np.float32)); d = np.zeros((GH, GW, 2), np.float32)
        for u in range(DT, t + 1, DT): v = np.float32(self.MO[u] * DT); d = v + cv2.remap(d, X - v[..., 0] * GW / W1, Y - v[..., 1] * GH / H1, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return d

    def back(self, d):                                        # for the country's pixels, where to read the newest scan
        q = cv2.resize(d, (W, H), interpolation=cv2.INTER_CUBIC) * np.float32(SC); return self.gx - q[..., 0], self.gy - q[..., 1]

    def carried(self, x, y): return self.boxes(cv2.remap(self.strong, x, y, cv2.INTER_LINEAR))      # the newest scan's strong area by 1 degree box, had it only moved

    def boxes(self, a): return (np.bincount(self.bi, a[:1142].ravel(), minlength=2450) / self.bn * 1e4).reshape(35, 70)

    def growing(self, G):
        """where strong storms are to grow and fade (pipeline/growth.py); without it the pictures keep the newest scan's strengths everywhere"""
        lon = -130 + (np.arange(W) + .5) / W * 70; lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (Y0 + (np.arange(1142) + .5) / SC) / WORLD)))); r, c = np.clip(np.floor(55 - lat), 0, 34).astype(int), np.clip(np.floor(lon + 130), 0, 69).astype(int)
        self.bi = (r[:, None] * 70 + c[None]).ravel(); self.bn = np.maximum(np.bincount(self.bi, minlength=2450), 1); self.by, self.bx = [a.astype(np.float32) for a in np.meshgrid(54.5 - lat, lon + 129.5, indexing='ij')]
        n = lambda v: max(self.N0[int((v - 10) * 4)], 30.); self.fall = float(np.clip(np.log(n(37) / n(43)) / 6, .08, .3))      # the strong area's fall with each dBZ
        self.G = [np.zeros((35, 70)), G.add(self.carried(*self.back(self.moved(60))), 1), G.add(self.carried(*self.back(self.moved(120))), 2)]

    def grow(self, t, z, so, m, at):
        """the storms stronger where they are to grow and weaker where they are to fade (8 dBZ at most, nothing under 30 dBZ), the country's strong area unchanged; past 2 hours less and less, none from 3"""
        i = min(t // 60, 1); f = min(t / 60 - i, 1); part = .5 * (1 - float(ss(t, 120, 180))); near = growth.near; zc = cv2.resize(z, (W, H), interpolation=cv2.INTER_AREA)[:1142]; on = so[:1142] > .5
        d = np.clip(np.log(near(self.carried(*at)) + 100) + (1 - f) * self.G[i] + f * self.G[i + 1] - np.log(near(self.boxes(np.float64((zc >= 40) & on))) + 100), -1.1, 1.1) * part / self.fall
        d = cv2.remap(np.float32(d), self.bx, self.by, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE); k = on & (zc > 30); a, e, n = zc[k], d[k], ((zc >= 40) & on).sum(); w = ss(a, 30, 38); lo, hi = -10., 10.
        for _ in range(12):
            c = (lo + hi) / 2
            if (a + w * np.clip(e + c, -8, 8) >= 40).sum() < n: lo = c
            else: hi = c
        for j in spans(m, BLK, H1, W1):
            b = z[j]
            if b.max() > 30: yy, xx = np.mgrid[j].astype(np.float32); z[j] = b + ss(b, 30, 38) * np.clip(cv2.remap(d, (xx + .5) * np.float32(SC) - .5, (yy + .5) * np.float32(SC) - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) + np.float32(c), -8, 8)

    def detail(self, z, part, m, d, at):
        """the picture z with the newest scan's detail, carried there along the motion (part: all to 2 hours, then less, none from 4)"""
        mv = lambda a: cv2.remap(a, *at, cv2.INTER_LINEAR); S = shares(*bands(cv2.resize(z, (W, H), interpolation=cv2.INTER_AREA), 1 / SC), [mv(b) for b in self.B2], mv(self.m2))
        for j in spans(m, BLK, H1, W1):
            b = z[j]
            if b.max() <= 12: continue
            yy, xx = np.mgrid[j].astype(np.float32); e = cv2.remap(d, (xx + .5) * GW / W1 - .5, (yy + .5) * GH / H1 - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); mx, my, o = xx - e[..., 0], yy - e[..., 1], 0
            for w, a in zip(S, self.B1):
                if w * part > .02: o = o + np.float32(w * part / 5) * window8(a, mx, my)
            z[j] = np.maximum(b + ss(b, 12, 24) * o, 10)

    def picture(self, t):
        so, sn, ic, fd = self.coarse(t); dr = (so > .02).astype(np.float32)
        def ex(a):                                            # beyond what is drawn, the values at its edge go on, so that neither compression nor the page's smooth reading has a hard step there
            b = cv2.blur(np.dstack([a * dr, dr]).astype(np.float32), (25, 25)); return np.where(dr > 0, a, np.where(b[..., 1] > .004, b[..., 0] / np.maximum(b[..., 1], 1e-3), 0)).astype(np.float32)
        kf = float(ss(t, 106, 126)); z = hl = None
        if kf < 1: z, hl, m = self.fine(t); hl = None if hl is None else hl * np.float32(1 - kf)
        if kf > 0:
            g = np.maximum(ex(fd), 10).astype(np.float32); y, x = np.nonzero(g > 10); l = np.zeros((BH, BW), np.uint8); l[np.minimum((y / SC).astype(int) // BLK, BH - 1), np.minimum((x / SC).astype(int) // BLK, BW - 1)] = 1; l = cv2.dilate(l, np.ones((3, 3), np.uint8)) > 0; g = cv2.resize(g, (W1, H1), interpolation=cv2.INTER_CUBIC)
            if z is None: z, m = np.full((H1, W1), 10, np.float32), l
            m = m | l
            for i in spans(m, BLK, H1, W1): z[i] = np.float32(1 - kf) * z[i] + np.float32(kf) * g[i]
        if 0 < t < 240: d = self.moved(t); at = self.back(d); self.detail(z, 1 - float(ss(t, 120, 240)), m, d, at)
        if t > 0: self.level(z, so, m)
        if 0 < t < 180 and self.G: self.grow(t, z, so, m, at)
        return Picture(z, so.astype(np.float32), ex(sn), ex(ic), hl)


def apart(a, b, S=150, M=24):
    """how far (km) the storms of b are from those of a: the best match of each box of 300 km that holds storms in both (2 km pictures of dBZ, 0 where nothing is drawn)"""
    o = []
    for y in range(0, a.shape[0] - S, S):
        for x in range(0, a.shape[1] - S, S):
            A, y0, x0 = a[y:y + S, x:x + S], max(0, y - M), max(0, x - M); B = b[y0:y + S + M, x0:x + S + M]
            if (A > 25).mean() < .03 or (B > 25).mean() < .02: continue
            _, c, _, (i, j) = cv2.minMaxLoc(cv2.matchTemplate(np.float32(B), np.float32(A), cv2.TM_CCOEFF_NORMED))
            if c > .35: o.append(2 * float(np.hypot(i + x0 - x, j + y0 - y)))
    return o


def handover(R):
    """the 1 km forecast and the later field at 117 minutes, where one passes into the other: the middle distance between their storms (km), 0 with fewer than 3 places to compare"""
    z = R.fine(117)[0]; f = R.coarse(117)
    if f[3] is None: return 0.
    o = apart(cv2.resize(z, (W, H), interpolation=cv2.INTER_AREA), f[3] * (f[0] > .02)); return float(np.median(o)) if len(o) > 2 else 0.


# ---- the detail of the first hours. The 1 km forecast is an average of what could happen, so its storms are smooth and too weak; the newest scan's own detail is moved along with
# the storms and added to it, in each band of sizes only as much as makes the forecast vary as the real radar does. The forecast still says where the storms are and how strong on the whole.
BANDS = (1.5, 3., 6., 12.)                                    # km, the smoothings between which the bands lie


def bands(z, k):                                              # z in dBZ (10: dry), k km a cell; smoothed over the raining cells only
    m, o, q0 = np.float32(z > 12), [], z; h, w = z.shape
    for s in BANDS:
        f = max(1, int(s / k / 2)); g = lambda x: cv2.GaussianBlur(cv2.resize(x, (w // f, h // f), interpolation=cv2.INTER_AREA) if f > 1 else x, (0, 0), s / k / f); q = g(z * m) / np.maximum(g(m), .02)
        q = cv2.resize(q, (w, h), interpolation=cv2.INTER_LINEAR) if f > 1 else q; o.append((q0 - q) * m); q0 = q
    return o, m


def shares(F, fm, A, am):                                     # how much of each band of the scan makes the forecast vary as much as the scan
    o, fn, an, cn = [], max(fm.sum(), 1), max(am.sum(), 1), max((fm * am).sum(), 1)
    for f, a in zip(F, A): va, vf, c = float((a * a).sum() / an), float((f * f).sum() / fn), float((f * a).sum() / cn); o.append(min(max(0., (-c + np.sqrt(max(c * c - va * (vf - va), 0))) / max(va, 1e-6)), 1.2))
    return o


LEVELS = np.arange(10, 75.01, .25)


def above(z, so):                                             # how many drawn cells are at each level or stronger
    return np.histogram(z[so > .5], np.append(LEVELS, 200))[0][::-1].cumsum()[::-1].astype(float)
