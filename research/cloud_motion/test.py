#!/usr/bin/env python3
"""Does moving the satellite images beat fading them? The image at t is hidden and remade from the ones 5 minutes before and after (10 minutes apart, twice the real gap): python test.py DIR dev|held [variant]
fade: the page today (cubic B-spline in time over four images, in place); moved: both neighbors moved along the motion between them to t, and mixed. Scored on what is seen (the cloud's opacity as drawn), inside
the radar rectangle: mean error, the share of the real picture's fine detail that is left (1 is right), and cloudy or not (opacity 128): CSI, POD, FAR, bias, FSS in 9-cell windows. Intervals: bootstrap of cases."""
import sys, os, glob, numpy as np, cv2, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from get import CASES
V = {'fine': ('mix', 2, 1.5), 'm3': ('mix', 2, 3), 'm8': ('mix', 2, 8), 'm20': ('mix', 2, 20), 'ir8': ('ir', 2, 8), 'full3': ('mix', 1, 3)}       # what is followed, the grid's step, the smoothing in its cells


def motion(a, b, how):
    """pixels from a to b at every pixel; a, b: (opacity, shade)"""
    kind, ds, sg = V[how]; h, w = a[0].shape; f = lambda q: (q[1] if kind == 'ir' else (q[0] // 2 + q[1] // 2)); A, B = [cv2.resize(f(q), (w // ds, h // ds), interpolation=cv2.INTER_AREA) for q in (a, b)]; D = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    v = (D.calc(A, B, None) - D.calc(B, A, None)) / 2; g = cv2.GaussianBlur(np.maximum(A, B).astype(np.float32), (0, 0), 2)[..., None] + 1; v = cv2.GaussianBlur(v * g, (0, 0), sg) / cv2.GaussianBlur(g, (0, 0), sg)[..., None]; return cv2.resize(v, (w, h), interpolation=cv2.INTER_LINEAR) * ds


def moved(a, b, v, f):                                        # at the share f of the way from a to b
    h, w = v.shape[:2]; X, Y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)); r = lambda q, k: cv2.remap(q.astype(np.float32), X + k * v[..., 0], Y + k * v[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return [(1 - f) * r(p, -f) + f * r(q, 1 - f) for p, q in zip(a, b)]


def even(p, f):                                               # moving and mixing softens the picture between the images: their detail raised as much as it lost, so that the loop does not pulse
    k = .5 * np.sqrt(4 * f * (1 - f)); return [np.clip(x + k * (x - cv2.GaussianBlur(x, (0, 0), 1.2)), 0, 255) for x in p]


drawn = lambda q: np.clip(q[0], 0, 255) * (.55 + .4 * q[1] / 255.)
def fade(q, f): w = ((1 - f) ** 3 / 6, (3 * f ** 3 - 6 * f * f + 4) / 6, (-3 * f ** 3 + 3 * f * f + 3 * f + 1) / 6, f ** 3 / 6); return [sum(k * p[i].astype(np.float32) for k, p in zip(w, q)) for i in (0, 1)]


def score(p, t):
    s = (slice(160, -160), slice(160, -160)); P, T = drawn(p)[s], drawn(t)[s]; e = lambda x: x - cv2.GaussianBlur(x, (0, 0), 3); a, b = p[0][s] >= 128, t[0][s] >= 128; box = lambda m: cv2.blur(m.astype(np.float32), (9, 9)); u, v = box(a), box(b); n = max((a & b).sum(), 1)
    return [np.abs(P - T).mean(), np.sqrt((e(P) ** 2).mean() / (e(T) ** 2).mean()), n / (a | b).sum(), n / b.sum(), (a & ~b).sum() / a.sum(), a.sum() / b.sum(), 1 - ((u - v) ** 2).sum() / ((u ** 2).sum() + (v ** 2).sum())]


def case(c):
    cv2.setNumThreads(1); Z = np.load(f'{sys.argv[1]}/{c[0]}{c[1]:02d}.npz'); q = {u: (Z[f'o{u}'], Z[f's{u}']) for u in (-15, -5, 0, 5, 15)}; o = {'fade': score(fade([q[u] for u in (-15, -5, 5, 15)], .5), q[0])}
    for n in WHICH: v = motion(q[-5], q[5], n); p = moved(q[-5], q[5], v, .5); o[n] = score(p, q[0]); o[n + '+even'] = score(even(p, .5), q[0])
    o['today at an image'] = score(fade([q[-5], q[0], q[5], q[5]], 0), q[0]); return c, o


if __name__ == '__main__':
    WHICH = sys.argv[3:] or list(V); C = [c for c in CASES if c[2] == sys.argv[2] and os.path.exists(f'{sys.argv[1]}/{c[0]}{c[1]:02d}.npz')]
    with cf.ProcessPoolExecutor(4) as ex: R = list(ex.map(case, C))
    rng = np.random.default_rng(1); ix = rng.integers(0, len(R), (4000, len(R))); F = np.array([r[1]['fade'] for r in R]); print(len(R), 'cases', sys.argv[2]); print(f'{"":18} error  detail  CSI    POD    FAR    bias   FSS   | error against the fade [95%] | CSI | better in')
    for n in ['fade', *[x for w in WHICH for x in (w, w + '+even')], 'today at an image']:
        A = np.array([r[1][n] for r in R]); d, k = A[:, 0] - F[:, 0], A[:, 2] - F[:, 2]; b, bk = [np.percentile(x[ix].mean(1), (2.5, 97.5)) for x in (d, k)]; print(f'{n:18}' + ' '.join(f'{x:6.3f}' for x in A.mean(0)) + f' | {d.mean():+.3f} [{b[0]:+.3f}, {b[1]:+.3f}] | {k.mean():+.4f} [{bk[0]:+.4f}, {bk[1]:+.4f}] | {(d < 0).sum()}/{len(d)}')
