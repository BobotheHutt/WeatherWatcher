#!/usr/bin/env python3
"""Satellite cloud images around a moment t (t-15, -5, 0, +5, +15 minutes), made by the live pipeline's own functions (pipeline/satellite.py), for the test of moving them: python get.py OUT
Development: the 8th and 22nd of April to December 2025; held out: the 15th, at two hours (GOES-19 is GOES-East since April 2025)."""
import sys, os, datetime as dt, numpy as np, cv2, multiprocessing as mp
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../pipeline')); import satellite as S
OFF, H = (-15, -5, 0, 5, 15), (3, 9, 15, 18, 21, 0)
CASES = [(f'2025{m:02d}{d:02d}', H[(2 * m + (d > 8)) % 6], 'dev') for m in range(4, 13) for d in (8, 22)] + [(f'2025{m:02d}15', H[(m + 3 * k) % 6], 'held') for m in range(4, 13) for k in (0, 1)]


def one(c):
    d, h, _ = c; f = f'{OUT}/{d}{h:02d}.npz'
    if os.path.exists(f): return
    t0 = dt.datetime.strptime(f'{d}{h:02d}', '%Y%m%d%H').replace(tzinfo=dt.timezone.utc) + dt.timedelta(minutes=31); now = t0 + dt.timedelta(minutes=22); XX, YY = S.target_grid(2925); lon = np.degrees(XX / S.R_EARTH); K = {k: (S.scans(k, 'ABI-L2-ACMC', now, 50), S.scans(k, 'ABI-L2-CMIPC', now, 50, 'C13_')) for k in ('G19', 'G18')}; geo = {}; o = {}
    try:
        for u in OFF:
            t = t0 + dt.timedelta(minutes=u); parts = {}
            for k in K:
                a, b = S.nearest(K[k][0], t), S.nearest(K[k][1], t)
                if not a or not b: raise RuntimeError(f'no scan {k} {t}')
                g, p, bt = S.read_pair(k, a, b); col, row = geo.setdefault(k, S.Geo(XX, YY)).maps(g); parts[k] = tuple(cv2.remap(x, col, row, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan) for x in (p, bt))
            o[f'o{u}'], o[f's{u}'] = S.frame(parts, lon, 2925)
        np.savez_compressed(f, **o); print(d, h, 'ok', flush=True)
    except Exception as e: print(d, h, 'left out:', str(e)[:120], flush=True)


if __name__ == '__main__':
    OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True); cv2.setNumThreads(1)
    with mp.get_context('fork').Pool(4) as p: p.map(one, CASES, chunksize=1)
