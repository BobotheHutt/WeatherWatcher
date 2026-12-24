#!/usr/bin/env python3
"""The radar loop as video, for the map (site/radar.js; docs/HANDOFF.md, 2026-12-23): key pictures and motion. Run after the nowcast has published a run; reads that run's files from the
public bucket and writes, for the whole country and for 12 overlapping areas at 1 km, one key picture every 3 minutes from an hour back to the end of the map's forecast, compressed as video, and the
storms' motion. The page opens the keys with the browser's video chip and makes every picture in between on the graphics chip.

    python pipeline/radarvideo.py OUT [--data URL] [--have ISSUE]      nothing is made when the newest run is ISSUE; prints made=<stamp> or made= to GITHUB_OUTPUT

    OUT/<stamp>/n.264, a<col><row>.264   the keys as H.264, frame after frame (sizes in keys.json), a full picture every 10 keys so any group opens by itself; the newest scan is the first of its group, so it shows after opening two keys
    OUT/<stamp>/motion.png               the motion every 12 minutes on a grid of 219 x 143: red and green 128 + 40 x (1 km pixels a minute, east and south)
    OUT/<stamp>/keys.json, OUT/latest.json
    OUT/record/map/YYYYmmdd/<stamp>.npz  what the keys show at every station of config/stations.json, for the daily scoring (pipeline/score_map.py): `minutes` (every 15 from now, the end, and the key
                                         nearest to each hour of the older blend), `shown` (minutes, 4: how solid, snow, ice, reflectivity, stations), the keys' own gray values (16 + 219 x value;
                                         reflectivity / 75 dBZ at 1 km; 0 off the map). A record that fails is left out; the video is published all the same

A key holds gray pictures side by side (gray survives every browser's color conversion): the reflectivity (0 to 75 dBZ), how solid it is drawn, the shares of snow and of ice, and hail.
It is not one scan but the scans around its time (about 8 minutes of them, fewer at the newest), each moved to that time along a steadied motion and blended: the scans differ from one to the next, and played one
after another the storms shake. The first two hours carry the newest scan's own detail (below). From 106 to 126 minutes the 1 km forecast passes into the map's later field; both are moved to the key's own time. A key whose storms all but vanish from the key
before, or jump away from where the motion takes them, fails the run, and the last run stays. When the later field has the storms far from
where the 1 km forecast has them, the loop ends before the handover."""
import argparse, io, multiprocessing as mp, json, os, subprocess, sys, tarfile, time, datetime as dt, concurrent.futures as cf, urllib.request
import numpy as np, cv2
from PIL import Image
import growth

DATA = 'https://data.weatherwatcher.net/'
DT, GOP, GW, GH, WORLD, W, H = 3, 10, 219, 143, 32768, 1750, 1143
gx = lambda l: (l + 180) / 360 * WORLD
gy = lambda a: (1 - np.log(np.tan(np.pi / 4 + np.radians(a) / 2)) / np.pi) / 2 * WORLD
X0, Y0, X1, Y1 = gx(-130.), gy(55.), gx(-60.), gy(20.)
W1, H1, TX, TY = int(X1 - X0), int(Y1 - Y0), int(X0 // 512), int(Y0 // 512)
NX, NY = int((X1 - 1e-6) // 512) - TX + 1, int((Y1 - 1e-6) // 512) - TY + 1
OX, OY, SC = X0 - TX * 512, Y0 - TY * 512, W / (X1 - X0)
AX = [round(i * (W1 - 2048) / 3) // 2 * 2 for i in range(4)]; AY = [round(j * (H1 - 1664) / 2) // 2 * 2 for j in range(3)]
SIZE = {'n': (2640, 2304), **{f'a{c}{r}': (3072, 1664) for c in range(4) for r in range(3)}}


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
        """the strengths of a key set so that as much area is at each strength as in the newest scan (from 28 dBZ, none below 18, 10 dBZ at most): blending pictures flattens the storms and the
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
        """where strong storms are to grow and fade (pipeline/growth.py); without it the keys keep the newest scan's strengths everywhere"""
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

    def key(self, t):
        so, sn, ic, fd = self.coarse(t); dr = (so > .02).astype(np.float32)
        def ex(a):                                            # beyond what is drawn, the values at its edge go on, so compression has no hard step there
            b = cv2.blur(np.dstack([a * dr, dr]).astype(np.float32), (25, 25)); return np.where(dr > 0, a, np.where(b[..., 1] > .004, b[..., 0] / np.maximum(b[..., 1], 1e-3), 0))
        sn, ic = ex(sn), ex(ic); r = lambda x, w, h, i=cv2.INTER_AREA: cv2.resize(x.astype(np.float32), (w, h), interpolation=i); u8 = lambda x: np.rint(16 + 219 * np.clip(x, 0, 1)).astype(np.uint8)
        kf = float(ss(t, 106, 126)); z = hl = None
        if kf < 1: z, hl, m = self.fine(t); hl = None if hl is None else hl * np.float32(1 - kf)
        if kf > 0:
            g = np.maximum(ex(fd), 10).astype(np.float32); y, x = np.nonzero(g > 10); l = np.zeros((BH, BW), np.uint8); l[np.minimum((y / SC).astype(int) // BLK, BH - 1), np.minimum((x / SC).astype(int) // BLK, BW - 1)] = 1; l = cv2.dilate(l, np.ones((3, 3), np.uint8)) > 0; g = r(g, W1, H1, cv2.INTER_CUBIC)
            if z is None: z, m = np.full((H1, W1), 10, np.float32), l
            m = m | l
            for i in spans(m, BLK, H1, W1): z[i] = np.float32(1 - kf) * z[i] + np.float32(kf) * g[i]
        if 0 < t < 240: d = self.moved(t); at = self.back(d); self.detail(z, 1 - float(ss(t, 120, 240)), m, d, at)
        if t > 0: self.level(z, so, m)
        if 0 < t < 180 and self.G: self.grow(t, z, so, m, at)
        U = np.full((H1, W1), u8(np.float32(10 / 75)), np.uint8)
        for i in spans(m, BLK, H1, W1): U[i] = u8(z[i] / 75)
        N = np.full((2304, 2640), 16, np.uint8); zn = r(z, 1750, 1142); N[:1142, :1750] = u8(zn / 75); N[1152:2294, :1750] = u8(so[:1142]); N[:571, 1760:2635] = u8(r(sn, 875, 571)); N[576:1147, 1760:2635] = u8(r(ic, 875, 571))
        if hl is not None: N[1152:1723, 1760:2635] = u8(r(hl, 875, 571))
        R = {'n': N}
        for c, x in enumerate(AX):
            for q, y in enumerate(AY):
                A = np.full((1664, 3072), 16, np.uint8); A[:, :2048] = U[y:y + 1664, x:x + 2048]
                def cut(a, w, h, k, i=cv2.INTER_CUBIC): s = 2048 / w; X, Y = np.meshgrid(((np.arange(w) + .5) * s + x) * k - .5, ((np.arange(h) + .5) * s + y) * k - .5); return cv2.remap(a.astype(np.float32), X.astype(np.float32), Y.astype(np.float32), i, borderMode=cv2.BORDER_REPLICATE)
                A[:832, 2048:] = u8(cut(so, 1024, 832, SC)); A[832:1248, 2048:2560] = u8(cut(sn, 512, 416, SC)); A[832:1248, 2560:] = u8(cut(ic, 512, 416, SC))
                if hl is not None: A[1248:, 2048:2560] = u8(cut(cv2.blur(hl, (2, 2)), 512, 416, .5, cv2.INTER_LINEAR))
                R[f'a{c}{q}'] = A
        return R, int(((zn >= 40) & (so[:1142] > .5)).sum())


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


def frames(b):                                                # an H.264 stream cut into its pictures (each starts with an access unit delimiter)
    i, p = [], b.find(b'\x00\x00\x00\x01\x09')
    while p >= 0: i.append(p); p = b.find(b'\x00\x00\x00\x01\x09', p + 5)
    return [y - x for x, y in zip(i, i[1:] + [len(b)])]


RUN = OUT = FF = None                                         # the run, seen by every process that draws
SPOTS, WHEN = None, ()                                        # where the record reads the keys (spots()), and at which minutes


def spots(st):
    """for every station its cells in the gray pictures of a key, the ones the page reads there (site/radar.js at): the country's picture (how solid; snow and ice) and, for the 1 km reflectivity, the
    area it lies deepest in -> (inside, cells of the country's picture, half cells, area names, their cells)"""
    X, Y = [(np.array(v) - a) / (b - a) for v, a, b in ((gx(np.array([s['lon'] for s in st], float)), X0, X1), (gy(np.array([s['lat'] for s in st], float)), Y0, Y1))]
    ok = (X >= 0) & (X < 1) & (Y >= 0) & (Y < 1); cell = lambda u, v, w, h: (np.clip((v * h).astype(int), 0, h - 1), np.clip((u * w).astype(int), 0, w - 1))
    best, area, ay, ax = np.full(len(st), -1.), np.zeros(len(st), int), np.zeros(len(st), int), np.zeros(len(st), int); names = [f'a{c}{q}' for c in range(4) for q in range(3)]
    for i, n in enumerate(names):
        u, v = (X * W1 - AX[int(n[1])]) / 2048, (Y * H1 - AY[int(n[2])]) / 1664; d = np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v)); m = d > best; y, x = cell(u, v, 2048, 1664); best[m], area[m], ay[m], ax[m] = d[m], i, y[m], x[m]
    return ok, cell(X, Y, 1750, 1142), cell(X, Y, 875, 571), names, area, (ay, ax)


def seen(t, K):                                               # the record of one key, {t: (4, stations)}: how solid, snow, ice, reflectivity; {} when it fails, so the video goes on
    try:
      ok, (y, x), (hy, hx), names, area, (ay, ax) = SPOTS; N = K['n']; z = np.zeros(len(ok), np.uint8)
      for i, n in enumerate(names): m = area == i; z[m] = K[n][ay[m], ax[m]]
      return {t: np.where(ok, np.stack([N[1152 + y, x], N[hy, 1760 + hx], N[576 + hy, 1760 + hx], z]), 0).astype(np.uint8)}
    except Exception as e: print(f'::warning::the map at {t} minutes was not recorded ({type(e).__name__}: {str(e)[:120]})'); return {}


def recording(data, m):
    """what the record needs, before the keys are drawn; without it (the station list not there) there is none"""
    global SPOTS, WHEN
    try:
        st = json.loads(http(data + 'config/stations.json', 2)); old = [x['minutes'] for x in m['long'].get('frames', []) if x.get('kind') == 'model']
        near = [min(RUN.TT, key=lambda t: abs(t - x)) for x in old if x <= RUN.TT[-1]]; WHEN = sorted({t for t in RUN.TT if t >= 0 and t % 15 == 0} | {RUN.TT[-1]} | set(near)); SPOTS = spots(st); return [s['id'] for s in st]
    except Exception as e: SPOTS, WHEN = None, (); print(f'::warning::no record of the map in this run ({type(e).__name__}: {str(e)[:120]})')


def record(out, stamp, issued, ids, got):
    try:
        t = sorted(got); p = os.path.join(out, 'record', 'map', stamp[:8], stamp + '.npz'); os.makedirs(os.path.dirname(p), exist_ok=True)
        if t != list(WHEN): raise RuntimeError('keys are missing from the record')
        np.savez_compressed(p, ids=np.array(ids), minutes=np.array(t, np.int16), shown=np.stack([got[k] for k in t]), issued=np.array(issued)); print(f'record of the map: {len(t)} times, {len(ids)} stations, {os.path.getsize(p) / 1e3:.0f} KB')
    except Exception as e: print(f'::warning::the record of the map failed ({type(e).__name__}: {str(e)[:120]})')


def drawn(N): return (N[:1142, :1750].astype(np.float32) - 16) / 219 * 75 * (N[1152:2294, :1750] > 82)


def off(was, z, t):                                           # km the storms are off from where the motion takes those of the key before
    v = cv2.resize(RUN.MO[t - DT], (W, 1142), interpolation=cv2.INTER_CUBIC) * np.float32(SC * DT); o = apart(cv2.remap(was, RUN.gx[:1142] - v[..., 0], RUN.gy[:1142] - v[..., 1], cv2.INTER_LINEAR), z, M=12); return float(np.median(o)) if len(o) > 2 else 0.


def group(g):
    """one group of keys, drawn and compressed: a group opens by itself, so each process makes whole ones and the files are the groups one after another"""
    cv2.setNumThreads(1); T = RUN.TT[g * GOP:(g + 1) * GOP]; Y = {n: [] for n in SIZE}; storms, jumps, first, was, got = [], [], None, None, {}
    for t in T:
        K, s = RUN.key(t); storms.append(s); z = drawn(K['n']); jumps.append(off(was, z, t) if was is not None else 0.); first, was = z if first is None else first, z
        if t in WHEN: got.update(seen(t, K))
        for n in SIZE: Y[n].append(K[n])
    for n, (w, h) in SIZE.items():
        half = bytes([128]) * (w * h // 2)
        q = subprocess.Popen([FF, '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-color_range', 'tv', '-s', f'{w}x{h}', '-r', '30', '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '1', '-crf', '21', '-bf', '0', '-g', str(GOP),
                              '-keyint_min', str(GOP), '-sc_threshold', '0', '-x264-params', 'aud=1:ipratio=1.05:repeat-headers=1', '-pix_fmt', 'yuv420p', '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-f', 'h264', os.path.join(OUT, f'{n}.{g:02d}')], stdin=subprocess.PIPE)
        for y in Y.pop(n): q.stdin.write(y.data); q.stdin.write(half)
        q.stdin.close()
        if q.wait(): raise RuntimeError('the video could not be made')
    return g, storms, jumps, first, was, got


def main():
    global RUN, OUT, FF
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--data', default=DATA); ap.add_argument('--have', default=''); a = ap.parse_args(); t0 = time.time(); cv2.setNumThreads(1)
    said = lambda s: os.environ.get('GITHUB_OUTPUT') and open(os.environ['GITHUB_OUTPUT'], 'a').write(f'made={s}\n')
    mf = json.loads(http(a.data + f'manifest/latest.json?t={int(t0)}')); p = mf['parts']['radar']; m = json.loads(http(a.data + p['meta']))
    if m['issued'] == a.have: print('already made:', a.have); said(''); return
    if not (m.get('long') or {}).get('field'): print('this run has no later field; the last video stays'); said(''); return
    gr = cf.ThreadPoolExecutor(1).submit(growth.Growth, dt.datetime.fromisoformat(m['issued'][:19])); R = Run(a.data, p['base'], m); t1 = time.time(); far = handover(R)
    if far > 14:                                              # the storms would slide or double: the loop ends before the handover instead, and goes on updating
        print(f'::warning::the later forecast has the storms {far:.0f} km from the radar forecast; the loop ends at 105 minutes'); R.TT = [t for t in R.TT if t <= 105]
    print(f'storms at the handover {far:.1f} km apart'); stamp = m['issued'][:19].replace('-', '').replace(':', '').replace('T', ''); d = os.path.join(a.out, stamp); os.makedirs(d, exist_ok=True)
    import imageio_ffmpeg; FF, OUT, RUN = imageio_ffmpeg.get_ffmpeg_exe(), d, R
    R.scan()
    try: R.growing(gr.result(timeout=45)); print('growth: added %.2f to %.2f at 1 hour, %.2f to %.2f at 2 (logarithm of the strong area)' % (R.G[1].min(), R.G[1].max(), R.G[2].min(), R.G[2].max()))
    except Exception as e: R.G = None; print(f'::warning::no growth in this run ({type(e).__name__}: {str(e)[:120]}); the strengths stay as in the newest scan')
    ids = recording(a.data, m); n = -(-len(R.TT) // GOP); done = {}
    with mp.get_context('fork').Pool(min(4, os.cpu_count() or 4)) as pool:      # the groups that take longest (the first hours of the forecast) first
        for g, *x in pool.imap_unordered(group, sorted(range(n), key=lambda g: (not 0 <= R.TT[g * GOP] + GOP * DT <= 260, g))): done[g] = x
    storms, jumps = [x for g in range(n) for x in done[g][0]], [x for g in range(n) for x in done[g][1]]
    got = {t: v for x in done.values() for t, v in x[4].items()}
    for g in range(1, n): jumps[g * GOP] = off(done[g - 1][3], done[g][2], R.TT[g * GOP])
    jump = max(jumps)
    if jump > 8: raise RuntimeError(f'storms jump {jump:.0f} km at {R.TT[jumps.index(jump)]} minutes')
    for f in SIZE:
        with open(os.path.join(d, f + '.264'), 'wb') as o:
            for g in range(n): b = os.path.join(d, f'{f}.{g:02d}'); o.write(open(b, 'rb').read()); os.remove(b)
    for i in range(1, len(storms)):
        if storms[i - 1] >= 400 and storms[i] < .6 * storms[i - 1]: raise RuntimeError(f'storms vanish at {R.TT[i]} minutes: {storms[i - 1]} to {storms[i]} cells of 40 dBZ')
    J = {'issued': m['issued'], 'base': f'radar/video/{stamp}/', 'first': R.TT[0], 'step': DT, 'n': len(R.TT), 'gop': GOP, 'coords': [-130, 55, -60, 20], 'files': {}, 'areas': {'x': [x / W1 for x in AX], 'y': [y / H1 for y in AY], 'w': 2048 / W1, 'h': 1664 / H1}}
    for n in SIZE: J['files'][n] = z = frames(open(os.path.join(d, n + '.264'), 'rb').read()); assert len(z) == len(R.TT), (n, len(z))
    ts = R.TT[::4]; A = np.full(((len(ts) + 5) // 6 * GH, 6 * GW, 3), 128, np.uint8)
    for i, t in enumerate(ts): A[i // 6 * GH:i // 6 * GH + GH, i % 6 * GW:i % 6 * GW + GW, :2] = np.clip(np.rint(128 + 40 * R.MO[t]), 0, 255)
    Image.fromarray(A).save(os.path.join(d, 'motion.png'), optimize=True); J['motion'] = {'every': 4, 'cols': 6, 'n': len(ts), 'gw': GW, 'gh': GH, 'scale': 40, 'px': [W1, H1]}
    json.dump(J, open(os.path.join(d, 'keys.json'), 'w'), separators=(',', ':')); json.dump({'issued': m['issued'], 'keys': J['base'] + 'keys.json', 'rev': mf['id']}, open(os.path.join(a.out, 'latest.json'), 'w'))
    said(stamp)
    if ids: record(a.out, stamp, m['issued'], ids, got)
    print(f"radar video of {m['issued']}: {len(R.TT)} keys to {R.TT[-1]} min, {sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d)) / 1e6:.1f} MB; read {t1 - t0:.0f} s, all {time.time() - t0:.0f} s; largest jump {jump:.0f} km; storms by key {storms[::6]}")


if __name__ == '__main__':
    main()
