#!/usr/bin/env python3
"""Our own cloud forecast over water against GFS and the last image left still, judged by the satellite images that followed: python water.py DIR dev|held
moved: the image at t0 carried along the motion of the 20 minutes before it (backward, in steps of 10 minutes); mix: moved and GFS, the share of ours by lead. Water only, where the satellites see at every time.
Error: mean difference of the cloud as drawn (0 to 100), at a pixel (8 km) and over 40 km; CSI: cloudy (50 and more) or not; FSS: the same in 9-cell windows. Intervals: bootstrap of cases."""
import sys, os, numpy as np, cv2, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from water_get import CASES, LEADS
SHARE = {1: 1., 2: .95, 3: .9, 4: .85, 6: .75, 8: .6}               # chosen on the development dates, with the motion smoothed over 6 cells


def flow(a, b, sg):                                           # pixels in 10 minutes, a to b being 20 minutes apart
    h, w = a[0].shape; A, B = [cv2.resize(q[0] // 2 + q[1] // 2, (w // 2, h // 2), interpolation=cv2.INTER_AREA) for q in (a, b)]; D = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); v = (D.calc(A, B, None) - D.calc(B, A, None)) / 2; g = cv2.GaussianBlur(np.maximum(A, B).astype(np.float32), (0, 0), 2)[..., None] + 1
    v = cv2.GaussianBlur(v * g, (0, 0), sg) / cv2.GaussianBlur(g, (0, 0), sg)[..., None]; return cv2.resize(v, (w, h)) * 2 / 2


def carry(q, v, n):                                           # q carried n steps along v: each place looks back along the path that leads to it
    h, w = q.shape; X, Y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)); x, y = X.copy(), Y.copy()
    for _ in range(n): u = cv2.remap(v, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); x -= u[..., 0]; y -= u[..., 1]
    return cv2.remap(q.astype(np.float32), x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), (x >= 0) & (y >= 0) & (x < w) & (y < h)


def score(p, t, m):
    b = lambda a: cv2.blur(np.float32(a), (5, 5)); P, T = p >= 50, t >= 50; f = lambda a: cv2.blur(np.float32(a), (9, 9)); u, v = f(P)[m], f(T)[m]; return [np.abs(p - t)[m].mean(), np.abs(b(p) - b(t))[m].mean(), (P & T & m).sum() / max(((P | T) & m).sum(), 1), 1 - ((u - v) ** 2).sum() / max((u ** 2).sum() + (v ** 2).sum(), 1e-6)]


def case(c):
    cv2.setNumThreads(1); Z = np.load(f'{sys.argv[1]}/{c[0]}{c[1]:02d}.npz'); q = lambda u: (Z[f'o{u}'], Z[f's{u}']); m = (Z['land'] < .5) & (cv2.erode(np.uint8(Z['seen']), np.ones((61, 61), np.uint8)) > 0); m[:12] = m[-12:] = 0; m[:, :12] = m[:, -12:] = 0; o = {}; now = q(0)[0] / 2.55
    V = {s: flow(q(-20), q(0), s) for s in SG}
    for L in LEADS:
        t = Z[f'o{60 * L}'] / 2.55; g = Z[f'g{L}'].astype(np.float32); o[L] = {'GFS': score(g, t, m), 'still': score(now, t, m)}
        for s in SG:
            a, ok = carry(now, V[s], 6 * L); a = np.where(ok, a, g); o[L][f'moved {s}'] = score(a, t, m)
            for w in WS or [SHARE[L]]: o[L][f'mix {s} {w if WS else "chosen"}'] = score(w * a + (1 - w) * g, t, m)
    return o


if __name__ == '__main__':
    held = sys.argv[2] == 'held'; SG, WS = (6,) if held else (6, 12, 24), None if held else (.3, .5, .7, .85); C = [c for c in CASES if c[2] == sys.argv[2] and os.path.exists(f'{sys.argv[1]}/{c[0]}{c[1]:02d}.npz')]
    with cf.ProcessPoolExecutor(4) as ex: R = list(ex.map(case, C))
    rng = np.random.default_rng(1); ix = rng.integers(0, len(R), (4000, len(R))); print(len(R), 'cases', sys.argv[2])
    for L in LEADS:
        G = np.array([r[L]['GFS'] for r in R]); print(f'{L} h' + ' ' * 18 + 'error  40 km   CSI    FSS')
        for n in R[0][L]: A = np.array([r[L][n] for r in R]); d = A - G; s = lambda k: '%+.2f [%+.2f, %+.2f]' % (d[:, k].mean(), *np.percentile(d[ix, k].mean(1), (2.5, 97.5))); print(f'  {n:18}' + ' '.join(f'{x:6.2f}' for x in A.mean(0)) + ('' if n == 'GFS' else f'  | against GFS: error {s(0)}, CSI {s(2)}, better in {(d[:, 0] < 0).sum()}/{len(d)}'))
