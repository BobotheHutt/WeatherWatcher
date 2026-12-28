#!/usr/bin/env python3
"""The radar loop as one moving picture, and the place forecast read from it (docs/HANDOFF.md, 2026-12-24). Run after the nowcast has published a run. The map is
drawn at about 34 moments (pipeline/radarmap.py) and kept with the motion; the page works out any moment between them on the graphics chip. Nothing is opened while it plays.

    python pipeline/radarfield.py OUT [--data URL] [--have ISSUE]      nothing is made when the newest run is ISSUE; prints made=<stamp> or made= to GITHUB_OUTPUT

    OUT/<stamp>/soft.bin    needed before the loop plays: at every kept time (`t`) the reflectivity and how solid it is drawn at a quarter of the 1 km grid, snow, ice and hail at a sixteenth; the motion; how far
                            everything has come since the newest scan; where there is any weather
    OUT/<stamp>/sharp.bin   the 1 km reflectivity of the past hour and now, the newest first, only the blocks of 64 with echo; it sharpens the picture as it comes
    OUT/<stamp>/place.bin   ONE SOURCE: what the picture shows at every 1 km spot, every 5 minutes from now to 2 hours, worked out here from soft.bin and sharp.bin as written, with the page's own arithmetic
                            (site/, the field's shader). The written forecast reads it (worker/index.js placePart), so the words and the map are one value
    OUT/<stamp>/index.json  the times and where each part lies; OUT/entry.json the manifest's part ("field")

A moment t between two kept times: both moved along the motion to t and blended; after now, plus g x the newest scan's own detail carried along its whole path; then the strengths set by `curve`, since
blending flattens the cores. A run is published only when its storms hold together from one moment to the next (steady) and what the page
will show is the map as drawn (against, LIMITS); otherwise it fails and the last one stays."""
import argparse, collections, concurrent.futures as cf, datetime as dt, io, json, multiprocessing as mp, os, sys, time, zlib
import numpy as np, cv2
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import radarmap as V, growth, hail
import outside

W1, H1, LW, LH, YW, YH, MW, MH = V.W1, V.H1, 1592, 1040, 398, 260, 110, 72; SQ = 32      # SQ: the squares in which there can be weather (`wet`), pixels of 1 km
KEPT = (6, 12, 21, 30, 45, 60, 75, 90, 102, 111, 120, 132, 150, 165, 180, 204, 228, 252, 279, 309, 339, 369)      # closer where the picture itself changes: just after now, and into the later field near 2 hours
def use(w1, h1):                                              # another area (pipeline/region.py), as radarmap.use
    global W1, H1, LW, LH, YW, YH, MW, MH, SQ, AREA; AREA = True
    V.use(w1, h1); W1, H1, LW, LH, YW, YH, MW, MH, SQ = w1, h1, w1 // 2, h1 // 2, w1 // 16, h1 // 16, max(w1 // 58, 8), max(h1 // 58, 8), 16


LEV, NODES = np.arange(10, 75.01, .25), np.arange(10, 75.01, 2.5)
STEPS, TILE = tuple(range(0, 121, 5)), 64
Drawn = collections.namedtuple('Drawn', 'dbz solid low_dbz low_solid types storms'); RUN = None      # RUN: the run, seen by every process that draws
LIMITS = {'dbz': 1.5, 'wet': .06, 'strong': (.8, 1.25), 'left': .6}         # the mean difference where drawn, the share of the wet area that is wet in one and dry in the other, the area of 40 dBZ against the map's; the share of the storms that must be left from one time to the next (on five runs at least 0.87)
AREA, ALIKE = False, {'dbz': 1.2, 'wet': .03}               # an area beside the lower 48: how far its packed picture may be from the map as drawn, over about 5 km (alike); cell by cell, LIMITS refused good maps of Hawaii and Puerto Rico for hours on 2026-12-27 (RESEARCH 81)
CARRIED = 1.15      # how much further off the moments between may be when moved along the motion than when not (follows): the lower 48 0.36 to 0.39, the islands 0.4 to 0.7, Alaska 0.76 to 1.09; with the motion reversed 1.1 to 1.6 (RESEARCH 80, 84)
DRY, POSSIBLE, WET, NONE = 0, 1, 2, 255
code = lambda z: np.rint((np.clip(z, 10, 75) - 10) / 65 * 255).astype(np.uint8)
webp = lambda a, q: cv2.imencode('.webp', a, [cv2.IMWRITE_WEBP_QUALITY, q])[1].tobytes()
down = lambda a, w=None, h=None: cv2.resize(a, (w or LW, h or LH), interpolation=cv2.INTER_AREA)


def even(t):                                                  # how solid the picture is where precipitation is as likely as not (the page's place card reads "possible" under it)
    u = min(max(t / 30, 0), 1); return .47 + .46 * u * u * (3 - 2 * u)


def draw(t):
    """the map at minute t: the reflectivity at 1 km (code), how solid at 2 km (0 to 255), both at the soft pictures' size, and the types at theirs; the number of 2 km cells of 40 dBZ and more"""
    cv2.setNumThreads(1); p = RUN.picture(t); z2 = cv2.resize(p.dbz, (V.W, V.HD), interpolation=cv2.INTER_AREA); b = lambda a: np.rint(np.clip(a, 0, 1) * 255).astype(np.uint8); ty = [p.snow[:V.HD], p.ice[:V.HD], np.zeros((8, 8), np.float32) if p.hail is None else p.hail]
    return t, Drawn(code(p.dbz), b(p.solid[:V.HD]), code(down(p.dbz)), b(down(p.solid[:V.HD])), b(np.vstack([down(a, YW, YH) for a in ty])), int(((z2 >= 40) & (p.solid[:V.HD] > .5)).sum()))


def steady(T, K, MO):
    """storms that all but vanish from one kept time to the next: the run is not published and the last one stays. Where the motion does not carry them: the run goes out, not moved after now (follows). How far off they are, box by box, is printed only: it is the middle of three or four boxes, and refused good
    maps of the lower 48 and of Alaska, 150 of them from 2026-12-25 to 28, the longest time for 50 minutes and for two hours (RESEARCH 80, 84)"""
    Z = {t: cv2.resize((10 + K[t].dbz * np.float32(65 / 255)), (V.W, V.HD), interpolation=cv2.INTER_AREA) * (K[t].solid > 76) for t in T}; y, x = np.mgrid[:V.HD, :V.W].astype(np.float32); P = list(zip(T, T[1:]))
    def off(p):                                               # km the storms at b are from where the motion takes those at a
        a, b = p; v = cv2.resize(MO[min(MO, key=lambda u: abs(u - (a + b) / 2))], (V.W, V.HD), interpolation=cv2.INTER_CUBIC) * np.float32(V.SC * (b - a)); o = V.apart(cv2.remap(Z[a], x - v[..., 0], y - v[..., 1], cv2.INTER_LINEAR), Z[b]); return float(np.median(o)) if len(o) > 2 else 0.
    with cf.ThreadPoolExecutor(4) as ex: J = list(ex.map(off, P))
    left = [K[b].storms / K[a].storms if K[a].storms >= 400 else 1. for a, b in P]; i, j = int(np.argmax(J)), int(np.argmin(left)); print(f'  storms at most {J[i]:.0f} km from where the motion takes them (at {P[i][1]} minutes); at least {left[j]:.2f} of the strong ones kept from one time to the next (at {P[j][1]})')
    if getattr(RUN, 'still', None) is None: RUN.still = follows(T, K, MO)
    if left[j] < LIMITS['left']: raise RuntimeError(f'storms vanish at {P[j][1]} minutes: {left[j]:.2f} of them left')


def follows(T, K, MO):
    """does the motion carry what is drawn? Every kept time made again from the one before and the one after, moved along the motion and mixed, and only mixed; when over all of them the error with the motion is much more than without, the picture is
    not moved after now (write; the run is published all the same: an area without its map loses all its precipitation). -> True then.
    (25 moments of Alaska: 0.76 to 1.06 times; with the motion reversed 1.11 to 1.38, 2.5 times too fast 1.10 to 1.86). Where the storms are, box by box (`steady`), tells little here: four soft patches that stand still"""
    Q = {t: cv2.resize(K[t].dbz * np.float32(65 / 255), (V.W, V.HD), interpolation=cv2.INTER_AREA) * K[t].solid / np.float32(255) for t in T}; y, x = np.mgrid[:V.HD, :V.W].astype(np.float32); at = lambda q, v, n: cv2.remap(q, x + np.float32(n) * v[..., 0], y + np.float32(n) * v[..., 1], cv2.INTER_LINEAR)
    def one(p):
        a, t, b = p; f = np.float32((t - a) / (b - a)); v = cv2.resize(MO[min(MO, key=lambda u: abs(u - (a + b) / 2))], (V.W, V.HD), interpolation=cv2.INTER_CUBIC) * np.float32(V.SC); m = (1 - f) * at(Q[a], v, a - t) + f * at(Q[b], v, b - t); n = (1 - f) * Q[a] + f * Q[b]; on = np.maximum(np.maximum(m, n), Q[t]) > 2
        return (float(np.abs(m - Q[t])[on].mean()), float(np.abs(n - Q[t])[on].mean())) if on.sum() > 500 else (0., 0.)
    with cf.ThreadPoolExecutor(4) as ex: E = np.array(list(ex.map(one, zip(T, T[1:], T[2:])))).sum(0)
    q = E[0] / E[1] if E[1] > 0 else 1.; print(f'  moved along the motion, the moments between are {q:.2f} times as far off as not moved')
    if q > CARRIED: print(f'::warning::the motion does not carry what is drawn ({q:.2f} times the error without it): after now the moments pass into each other in place')
    return q > CARRIED


def curves(T, K, L, O, g, D, MO):
    """what to add to each strength so that as much area is at each strength as the map as drawn has, at every kept time and halfway between two, for the 1 km picture and the 4 km one; the area halfway is taken as
    the mean of its neighbors', so nothing further is drawn. From 28 dBZ, none below 18"""
    Y, X = np.mgrid[1:H1:3, 1:W1:3].astype(np.float32); at = lambda a, x, y: cv2.remap(a, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32); lo = lambda a, x, y: cv2.remap(a.astype(np.float32), (x + .5) * LW / W1 - .5, (y + .5) * LH / H1 - .5, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    grid = lambda m: cv2.remap(np.float32(m), (X + .5) * V.GW / W1 - .5, (Y + .5) * V.GH / H1 - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); near = lambda q, t: q[min(q, key=lambda u: abs(u - t))]
    above = lambda z, on: np.histogram((z[on] * 65 / 255 + 10), np.append(LEV, 200))[0][::-1].cumsum()[::-1].astype(float); have = {t: [above(at(K[t].dbz, X, Y), lo(O[t], X, Y) > 128), above(lo(L[t], X, Y), lo(O[t], X, Y) > 128)] for t in T}
    def one(c):
        i, h = divmod(c, 2); j = min(i + 1, len(T) - 1); f = h / 2; t = T[i] * (1 - f) + T[j] * f; v = grid(near(MO, t)); A, B = [(X + v[..., 0] * (u - t), Y + v[..., 1] * (u - t)) for u in (T[i], T[j])]; on = (1 - f) * lo(O[T[i]], *A) + f * lo(O[T[j]], *B) > 128
        soft = (1 - f) * lo(L[T[i]], *A) + f * lo(L[T[j]], *B)
        if t <= 0: fine = (1 - f) * at(K[T[i]].dbz, *A) + f * at(K[T[j]].dbz, *B)
        else: d = grid(near(D, t)); q = X - d[..., 0], Y - d[..., 1]; fine = soft + ((1 - f) * g[i] + f * g[j]) * (at(K[0].dbz, *q) - lo(L[0], *q))
        o = []
        for q, z in enumerate((fine, soft)):
            n, want = above(z, on), (1 - f) * have[T[i]][q] + f * have[T[j]][q]; u = np.interp(-n, np.arange(len(LEV)) * 1e-6 - want, LEV)
            w = np.maximum.accumulate(LEV + V.ss(LEV, 18, 28) * np.clip(u - LEV, -8, 8) * (want > 20)); o.append(np.round(np.interp(NODES, LEV, w - LEV), 2).tolist())
        return o
    with cf.ThreadPoolExecutor(4) as ex: R = list(ex.map(one, range(2 * len(T) - 1)))
    return [r[q] for q in (0, 1) for r in R]


def curve(a):                                                 # values made so that the chip's smooth reading (a cubic B-spline, four reads) passes through the real ones instead of blurring them
    from scipy.ndimage import spline_filter; return np.clip(np.rint(spline_filter(a.astype(np.float32), 3, mode='nearest')), 0, 255).astype(np.uint8)


def anywhere(O):                                              # where anything is drawn near a kept time, by 32 km (and 64 km around it, for the motion between times); elsewhere the page draws nothing
    return np.stack([cv2.dilate(cv2.dilate((a > 1).astype(np.uint8), np.ones((8, 8), np.uint8), anchor=(0, 0))[::8, ::8], np.ones((5, 5), np.uint8)) * 255 for a in O])


def blocks(a):
    """the blocks of 64 with echo, side by side with 8 cells around each, so that a tile is 5 x 5 of the compression's own blocks and what it smears over a tile's edge is never read -> (atlas, table)"""
    h, w = -(-H1 // 64), -(-W1 // 64); p = np.pad(a, ((8, h * 64 - H1 + 8), (8, w * 64 - W1 + 8)), mode='edge'); m = cv2.dilate(p, np.ones((80, 80), np.uint8), anchor=(0, 0))[:h * 64:64, :w * 64:64][:h, :w] > code(np.float32(12)); Y, X = np.nonzero(m)
    A = np.zeros((max(1, -(-len(Y) // 51)) * 80, 4080), np.uint8); P = np.zeros((h, w, 2), np.uint8)
    for i, (y, x) in enumerate(zip(Y, X)): r, c = divmod(i, 51); A[r * 80:r * 80 + 80, c * 80:c * 80 + 80] = p[y * 64:y * 64 + 80, x * 64:x * 64 + 80]; P[y, x] = c + 1, r
    return A, P


def steps_of(a):                                              # pictures of two values as their steps from the cell before (the first of a row: from the row above), low bytes then high bytes
    a = np.moveaxis(a, 3, 1).astype(np.int32); q = np.diff(a, axis=3, prepend=0); q[..., 0] = np.diff(a[..., 0], axis=2, prepend=0); q = q.astype('<i2').tobytes(); return zlib.compress(q[::2] + q[1::2], 9)


def back_of(b, n):
    q = np.frombuffer(zlib.decompress(b), np.uint8); h = q.size // 2; q = (q[:h].astype(np.uint16) | q[h:].astype(np.uint16) << 8).astype('<u2').view('<i2').reshape(n, 2, MH, MW).astype(np.int32).copy(); q[..., 0] = q[..., 0].cumsum(2); return np.moveaxis(q.cumsum(3), 1, 3)


class Picture:
    """the picture as the page works it out, from the files as written: at(t) at the middle of every 1 km cell. The same steps in the same order as the page's shader"""
    def __init__(self, d, upto=135):
        I = self.I = json.load(open(os.path.join(d, 'index.json'))); s, h = [open(os.path.join(d, f + '.bin'), 'rb').read() for f in ('soft', 'sharp')]; part = lambda k, b, m: b[m[k][0]:sum(m[k])]; pic = lambda b: cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR)[..., 2]
        self.M, self.D = back_of(part('motion', s, I['soft']), I['mt'][2]) / 256., back_of(part('moved', s, I['soft']), I['dt'][2]) / 4.; self.C = np.array(I['curve'], np.float32); n0 = I['n0']; self.use = [i for i in range(n0, len(I['t'])) if i == n0 or I['t'][i - 1] < upto]
        def up(a):                                            # the smooth reading at the middle of every 1 km cell, x 256
            a = a.astype(np.float32)
            for n, m, ax in ((H1, LH, 0), (W1, LW, 1)):
                p = (np.arange(n) + .5) * m / n - .5; i = np.floor(p).astype(int); f = (p - i).astype(np.float32); w = ((1 - f) ** 3 / 6, (3 * f ** 3 - 6 * f * f + 4) / 6, (-3 * f ** 3 + 3 * f * f + 3 * f + 1) / 6, f ** 3 / 6); a = sum((q[:, None] if ax == 0 else q[None]) * np.take(a, np.clip(i + k - 1, 0, m - 1), ax) for k, q in enumerate(w))
            return np.rint(np.clip(a, 0, 255.99) * 256).astype(np.uint16)
        with cf.ThreadPoolExecutor(4) as ex:
            self.O = dict(zip(self.use, ex.map(lambda i: up(pic(part(f'O{i}', s, I['soft']))), self.use))); self.L = dict(zip(self.use, ex.map(lambda i: up(pic(part(f'L{i}', s, I['soft']))), self.use)))
        self.W = np.frombuffer(zlib.decompress(part('wet', s, I['soft'])), np.uint8).reshape(len(I['t']), LH // 8, LW // 8); self.Y = {i: pic(part(f'Y{i}', s, I['soft'])).reshape(3, YH, YW) for i in self.use}
        P = np.frombuffer(zlib.decompress(part(f'P{n0}', h, I['sharp'])), np.uint8).reshape(I['table'][1], I['table'][0], 2); A = pic(part(f'S{n0}', h, I['sharp'])); Z = np.zeros((P.shape[0] * 64, P.shape[1] * 64), np.uint8)
        for y, x in zip(*np.nonzero(P[..., 0])): c, r = int(P[y, x, 0]) - 1, int(P[y, x, 1]); Z[y * 64:y * 64 + 64, x * 64:x * 64 + 64] = A[r * 80 + 8:r * 80 + 72, c * 80 + 8:c * 80 + 72]
        k = np.array([1, 4, 1], np.float32) / 6; self.S = np.rint(cv2.sepFilter2D(Z[:H1, :W1].astype(np.float32), -1, k, k, borderType=cv2.BORDER_REPLICATE) * 256).astype(np.uint16)

    def at(self, t):
        """minute t (0 or later) -> reflectivity (dBZ), how solid (0 to 1), snow, ice, hail, as float32 pictures of the 1 km grid; only where there can be weather, as the page (0 elsewhere)"""
        I, T = self.I, self.I['t']; i = max(k for k in self.use[:-1] if T[k] <= t); a, b = T[i], T[i + 1]; f = np.float32((t - a) / (b - a)); o = [np.zeros((H1, W1), np.float32) for _ in range(5)]
        def grid(q, m):
            p = min(max((t - m[0]) / m[1], 0), m[2] - 1); k = min(int(p), m[2] - 2); return ((1 - p + k) * q[k] + (p - k) * q[k + 1]).astype(np.float32)
        mo, di = grid(self.M, I['mt']), grid(self.D, I['dt']); g = I['g'][i] * (1 - f) + I['g'][i + 1] * f; n = len(self.C) // 2; c = 2 * (i + f); j = min(int(c), n - 2); cv = (1 - c + j) * self.C[j] + (c - j) * self.C[j + 1]; w = np.maximum(self.W[i], self.W[i + 1]) > 0
        for sy, sx in V.spans(w[:, :W1 // SQ + 1], SQ, H1, W1):
            Y, X = np.mgrid[sy, sx].astype(np.float32); at = lambda q, x, y: cv2.remap(q, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32); v, d = [at(q, (X + .5) * MW / W1 - .5, (Y + .5) * MH / H1 - .5) for q in (mo, di)]
            A, B = [(X + v[..., 0] * (u - t), Y + v[..., 1] * (u - t)) for u in (np.float32(a), np.float32(b))]; mix = lambda q: ((1 - f) * at(q[i], *A) + f * at(q[i + 1], *B)) / 256; z = mix(self.L); q = X - d[..., 0], Y - d[..., 1]
            if g > .004: z = z + g * (at(self.S, *q) - at(self.L[I['n0']], *q)) / 256
            z = np.clip(z, 0, 255); z = 10 + z * 65 / 255 + np.interp(z * 65 / 255 + 10, NODES, cv).astype(np.float32); s = (sy, sx); o[0][s] = np.clip(z, 0, 75); o[1][s] = np.clip(mix(self.O), 0, 255) / 255
            ty = lambda m, r: at(self.Y[m][r], (r_[0] + .5) * YW / W1 - .5, (r_[1] + .5) * YH / H1 - .5)
            for r in range(3): r_ = A; p = ty(i, r); r_ = B; o[2 + r][s] = ((1 - f) * p + f * ty(i + 1, r)) / 255
        return o


def says(z, s, sn, ic, t):
    """one byte a spot: the kind (0 rain, 1 snow, 2 freezing rain or sleet) x 64 + dry, possible or falling x 16 + the strength in steps of 5 dBZ, as the page's place card reads the picture; 0 where dry"""
    st = np.where(s < .1, DRY, np.where(s < even(t), POSSIBLE, WET)); return np.where(st > 0, np.where(ic > .5, 2, np.where(sn > .5, 1, 0)) * 64 + st * 16 + np.clip(z // 5, 0, 15).astype(int), 0).astype(np.uint8)


def places(P, covered, path, K):
    """place.bin: (offset, length) of every tile as uint32, then the tiles, zlib: for the steps to 2 hours (25) the byte of says() at 64 x 64 spots (NONE where the radars do not reach), then by 4 km (16 x 16) the strongest
    dBZ drawn within about 10 km and, as 128 more, whether precipitation falls within that; then, one bit a spot (64 x 64), where the map draws hail (as the page's place card: hail over a quarter, 40 dBZ or more, rain falling), and one more where it is possible (pipeline/hail.py). Equal tiles are stored once: most are dry"""
    HA = getattr(RUN, 'HA', None); steps = [t for t in STEPS if t <= P.I['t'][-1]]           # none past the end of the loop: the picture says nothing there, and the words are then the run's own (worker/index.js placePart)
    def step(t):
        z, s, sn, ic, hl = P.at(t); good = t not in K or against(z, s, K[t], t); b = says(z, s, sn, ic, t); st = b >> 4 & 3; box = np.ones((19, 19), np.uint8); nz = cv2.dilate(np.where(st > 0, z, 0).astype(np.uint8), box)[2::4, 2::4]; nw = cv2.dilate((st == WET).astype(np.uint8), box)[2::4, 2::4]; rain = (st == WET) & (b >> 6 == 0) & covered; big = rain & ((b & 15) >= 8) & (hl > .25); q = HA.at(RUN, t, hail.MAYBE) if HA else None; may = big if q is None else big | rain & (cv2.resize(q, (W1, H1), interpolation=cv2.INTER_LINEAR) > .5); b[~covered] = NONE; return b, np.minimum(nz, 127) | nw << 7, good, big, may
    with cf.ThreadPoolExecutor(3) as ex: R = list(ex.map(step, steps))
    bad = [t for t, x in zip(steps, R) if not x[2]]
    if bad: raise RuntimeError(f'the picture is not the map it stands for at {bad} minutes')
    h, w = -(-H1 // TILE), -(-W1 // TILE); full = lambda a, k, fill: np.pad(a, ((0, 0), (0, h * TILE // k - a.shape[1]), (0, w * TILE // k - a.shape[2])), constant_values=fill); A, N = full(np.stack([r[0] for r in R]), 1, NONE), full(np.stack([r[1] for r in R]), 4, 0); L, Q = (full(np.stack([r[k] for r in R]), 1, False) for k in (3, 4))
    seen, blobs, ix, o = {}, [], np.zeros((h * w, 2), '<u4'), h * w * 8
    raws = [A[:, y * 64:y * 64 + 64, x * 64:x * 64 + 64].tobytes() + N[:, y * 16:y * 16 + 16, x * 16:x * 16 + 16].tobytes() + np.packbits(L[:, y * 64:y * 64 + 64, x * 64:x * 64 + 64]).tobytes() + np.packbits(Q[:, y * 64:y * 64 + 64, x * 64:x * 64 + 64]).tobytes() for y in range(h) for x in range(w)]; uniq = list(dict.fromkeys(raws))
    with cf.ThreadPoolExecutor(4) as ex:
        for r, b in zip(uniq, ex.map(lambda r: zlib.compress(r, 6), uniq)): seen[r] = (o, len(b)); blobs.append(b); o += len(b)
    for k, r in enumerate(raws): ix[k] = seen[r]
    with open(path, 'wb') as f: f.write(ix.tobytes()); f.writelines(blobs)
    return A[:, :H1, :W1], {'tile': TILE, 'tiles_x': w, 'tiles_y': h, 'width': W1, 'height': H1, 'steps': [steps[0], 5, len(steps)], 'hail': 2}, o


def alike(z, s, q, o, on, t):
    """an area: the same over about 5 km, for a shower of a few km is a little softer in the packed picture, and a wide field of a middling chance lies on the very line between wet and dry; there a hair's breadth is no fault. A map 7 km out of place, 5 dBZ too strong, half as solid or half missing fails (RESEARCH 81)"""
    g = lambda a: cv2.GaussianBlur(np.float32(a), (0, 0), 2); S, O = g(s), g(o); e = float(np.abs(g(np.maximum(z - 10, 0) * s) - g(np.maximum(q - 10, 0) * o))[on].mean()); w = float((((S > .5) != (O > .5)) & (np.abs(S - O) > .1))[on].mean())
    print(f'  against the map drawn at {t} minutes, over 5 km: {e:.2f} dBZ, wet or dry differs {w:.3f}'); return e <= ALIKE['dbz'] and w <= ALIKE['wet']


def against(z, s, K, t):                                      # the picture against the map as drawn -> False when outside LIMITS
    q = 10 + K.dbz.astype(np.float32) * 65 / 255; o = cv2.resize(K.solid, (W1, H1), interpolation=cv2.INTER_CUBIC); wet = o > 128; on = np.maximum(s * 255, o) > 76
    if on.sum() < 5000: return True
    if AREA: return alike(z, s, q, o / np.float32(255), on, t)
    e = float(np.abs(z - q)[on].mean()); w = float(((s > .5) != wet)[on].mean()); a, b = int(((z >= 40) & (s > .5)).sum()), int(((q >= 40) & wet).sum()); print(f'  against the map drawn at {t} minutes: {e:.2f} dBZ, wet or dry differs {w:.3f}, 40 dBZ area {a / max(b, 1):.2f}')
    ok = e <= LIMITS['dbz'] and w <= LIMITS['wet'] and (b <= 3000 or LIMITS['strong'][0] <= a / b <= LIMITS['strong'][1])
    if not ok: ok = alike(z, s, q, o / np.float32(255), on, t); ok and print(f'::warning::the picture at {t} minutes is outside the limits cell by cell and good over 5 km: it goes out')      # a hair over a limit is no wrong map (40 dBZ area 0.78 against 0.80, 2026-12-27)
    return ok


def write(R, issued, out, base, coords, covered, lap):
    """a run's picture into OUT/<stamp>/ -> (stamp, its index, the description of place.bin). R: what draws the map at any minute (radarmap.Run, or an area's own); base: the bucket's folder; coords: west, north, east,
    south; covered(): where the radars reach, at 1 km"""
    global RUN; RUN = R
    end = R.TT[-1]; past = list(range(-60, 1, 6)); T = past + [t for t in KEPT if t < end - 9] + [end]; n0 = len(past) - 1
    with mp.get_context('fork').Pool(min(3, os.cpu_count() or 3)) as pool: K = dict(pool.imap_unordered(draw, T))
    lap(f'{len(T)} moments drawn'); steady(T, K, R.MO); MO = {t: v * np.float32(t <= 0) for t, v in R.MO.items()} if getattr(R, 'still', None) else R.MO; lap('storms followed'); L, O, Y = [{t: getattr(K[t], n) for t in T} for n in ('low_dbz', 'low_solid', 'types')]
    D = {0: np.zeros((V.GH, V.GW, 2), np.float32), **{t: R.moved(t) for t in range(3, end + 1, 3)}}; gx, gy = np.meshgrid(np.arange(W1, dtype=np.float32), np.arange(H1, dtype=np.float32)); up = lambda b: cv2.resize(b.astype(np.float32), (W1, H1), interpolation=cv2.INTER_CUBIC); det = K[0].dbz.astype(np.float32) - up(L[0]); gx, gy = gx[::3, ::2], gy[::3, ::2]
    def detail(t):                                            # how much of the newest scan's fine detail the map at t has
        d = cv2.resize(D[t], (W1, H1), interpolation=cv2.INTER_LINEAR)[::3, ::2]; c = cv2.remap(det, gx - d[..., 0], gy - d[..., 1], cv2.INTER_LINEAR); k = cv2.resize((K[t].solid > 100).astype(np.uint8), (W1, H1), interpolation=cv2.INTER_NEAREST)[::3, ::2] > 0; c = c[k]; return round(float(np.clip(((K[t].dbz.astype(np.float32) - up(L[t]))[::3, ::2][k] * c).sum() / max((c * c).sum(), 1), 0, 1.5)), 3)
    with cf.ThreadPoolExecutor(3) as ex: g = [1.] * (n0 + 1) + list(ex.map(detail, T[n0 + 1:]))
    C = curves(T, K, L, O, g, D, MO); lap('detail and strengths'); stamp = issued[:19].replace('-', '').replace(':', '').replace('T', ''); d = os.path.join(out, stamp); os.makedirs(d, exist_ok=True)
    sm = lambda b: cv2.resize(b, (MW, MH), interpolation=cv2.INTER_AREA); mt, dm = list(range(-60, end + 1, 12)), list(range(0, end + 1, 12)); q16 = lambda b, s: np.clip(np.rint(b * s), -32767, 32767).astype('<i2')
    ix = {'issued': issued, 'base': f'{base}{stamp}/', 't': T, 'n0': n0, 'g': g, 'curve': C, 'size': [W1, H1], 'low': [LW, LH], 'types': [YW, YH], 'motion': [MW, MH], 'mt': [mt[0], 12, len(mt)], 'dt': [0, 12, len(dm)], 'wet': [LW // 8, LH // 8], 'coords': coords, 'soft': {}, 'sharp': {}, **({'arrows': R.arrows()} if hasattr(R, 'arrows') else {})}
    def put(name, parts):
        o = 0
        with open(os.path.join(d, name + '.bin'), 'wb') as f:
            for k, b in parts: f.write(b); ix[name][k] = [o, len(b)]; o += len(b)
        return o
    with cf.ThreadPoolExecutor(4) as ex:
        pics = list(ex.map(lambda x: (x[0], webp(curve(x[1]) if x[0][0] != 'Y' else x[1], x[2])), [(f'{n}{i}', q[t], w) for n, q, w in (('O', O, 60), ('L', L, 65), ('Y', Y, 60)) for i, t in enumerate(T)])); B = dict(zip(range(n0 + 1), ex.map(lambda i: blocks(K[T[i]].dbz), range(n0 + 1)))); S = dict(zip(B, ex.map(lambda i: webp(B[i][0], 70), B)))
    s1 = put('soft', [('motion', steps_of(np.stack([q16(sm(MO[t]), 256) for t in mt]))), ('moved', steps_of(np.stack([q16(sm(D[t]), 4) for t in dm]))), ('wet', zlib.compress(anywhere([O[t] for t in T]).tobytes(), 9)), *pics])
    s2 = put('sharp', [x for i in [n0, *range(n0 - 1, -1, -1)] for x in ((f'P{i}', zlib.compress(B[i][1].tobytes(), 9)), (f'S{i}', S[i]))]); ix['atlas'], ix['table'] = [4080, max(b.shape[0] for b, _ in B.values())], [B[0][1].shape[1], B[0][1].shape[0]]
    json.dump(ix, open(os.path.join(d, 'index.json'), 'w'), separators=(',', ':')); lap(f'pictures written: soft {s1 / 1e6:.2f} MB, sharp {s2 / 1e6:.2f} MB')
    keep = {t: K[t] for t in (0, 30, 60, 90, 120) if t in K}; del K, B, S; P = Picture(d); lap('pictures read back'); A, desc, s3 = places(P, covered(), os.path.join(d, 'place.bin'), keep); lap(f'place forecast written from the picture: {s3 / 1e6:.2f} MB'); return stamp, ix, desc


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--data', default=V.DATA); ap.add_argument('--have', default=''); a = ap.parse_args(); t1 = time.time(); cv2.setNumThreads(1); lap = lambda s: print(f'{time.time() - t1:5.0f} s  {s}', flush=True)
    said = lambda s: os.environ.get('GITHUB_OUTPUT') and open(os.environ['GITHUB_OUTPUT'], 'a').write(f'made={s}\n')
    mf = json.loads(V.http(a.data + (f'manifest/latest.json?t={int(t1)}' if a.data.startswith('http') else 'manifest/latest.json'))); p = mf['parts']['radar']; m = json.loads(V.http(a.data + p['meta']))
    if m['issued'] == a.have: print('already made:', a.have); said(''); return
    if not (m.get('long') or {}).get('field'): print('this run has no later field; the last picture stays'); said(''); return
    t0 = dt.datetime.fromisoformat(m['issued'][:19]); G = cf.ThreadPoolExecutor(1).submit(growth.Growth, t0); HA = cf.ThreadPoolExecutor(1).submit(hail.Hail, V.http, 'CONUS', t0, [-130, 55, -60, 20], (V.HD, V.W)); R = V.Run(a.data, p['base'], m); far = V.handover(R); R.scan(); lap(f'run {m["issued"]} read')
    if far > 14: print(f'::warning::the later forecast has the storms about {far:.0f} km from the radar forecast (a rough measure where little falls); one passes into the other as always')      # never a shorter loop: on 2026-12-26 two boxes of four without a match cut the lower 48 at 105 minutes
    try: R.growing(G.result(timeout=45))
    except Exception as e: R.G = None; print(f'::warning::no growth in this run ({type(e).__name__}: {str(e)[:120]}); the strengths stay as in the newest scan')
    try: R.HA = HA.result(timeout=60)
    except Exception as e: print(f'::warning::no hail in this run ({type(e).__name__}: {str(e)[:120]})')
    def covered(): o0 = np.array(Image.open(io.BytesIO(V.http(a.data + m['precip']['base'] + 'regional/o0.png')))); return cv2.resize(((o0 if o0.ndim == 2 else o0[..., 0]) > 0).astype(np.uint8), (W1, H1), interpolation=cv2.INTER_NEAREST) > 0
    stamp, ix, desc = write(R, m['issued'], a.out, 'radar/field/', [-130, 55, -60, 20], covered, lap)
    json.dump({'issue': m['issued'], 'base': ix['base'], 'index': ix['base'] + 'index.json', 'place': {'file': ix['base'] + 'place.bin', 'issue': m['issued'], **desc}, 'soon': p.get('soon'), 'rev': mf['id']}, open(os.path.join(a.out, 'entry.json'), 'w'), separators=(',', ':')); said(stamp)


if __name__ == '__main__': outside.run(main)
