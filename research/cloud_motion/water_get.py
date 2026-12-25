#!/usr/bin/env python3
"""For the test of our own cloud forecast over water: satellite images (975 px, as pipeline/satellite.py makes them) 20 minutes before t0, at t0 and 1 to 8 hours after, and the GFS cloud cover for those hours from the
newest run that was out at t0 (5 hours old or more): python water_get.py OUT"""
import sys, os, datetime as dt, numpy as np, cv2, pygrib, multiprocessing as mp
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../pipeline')); import satellite as S, corrlib as C, cloudwide as W
LEADS, H = (1, 2, 3, 4, 6, 8), (3, 9, 15, 18, 21, 0); CASES = [(f'2025{m:02d}{d:02d}', H[(2 * m + (d > 8)) % 6], 'dev') for m in range(4, 13) for d in (8, 22)] + [(f'2025{m:02d}15', H[(m + 3 * k) % 6], 'held') for m in range(4, 13) for k in (0, 1)]


def one(c):
    d, h, _ = c; f = f'{OUT}/{d}{h:02d}.npz'
    if os.path.exists(f): return
    cv2.setNumThreads(1); t0 = dt.datetime.strptime(f'{d}{h:02d}', '%Y%m%d%H').replace(tzinfo=dt.timezone.utc); XX, YY = S.target_grid(975); lon = np.degrees(XX / S.R_EARTH); lat = np.degrees(2 * np.arctan(np.exp(YY / S.R_EARTH)) - np.pi / 2); geo, o = {}, {}
    try:
        for u in (-20, *[60 * L for L in (0, *LEADS)]):
            t = t0 + dt.timedelta(minutes=u); parts = {}
            for k in ('G19', 'G18'):
                a, b = [S.nearest(S.scans(k, p, t + dt.timedelta(minutes=4), 9, q), t, 240) for p, q in (('ABI-L2-ACMC', ''), ('ABI-L2-CMIPC', 'C13_'))]
                if not a or not b: raise RuntimeError(f'no scan {k} {t}')
                g, p, bt = S.read_pair(k, a, b); col, row = geo.setdefault(k, S.Geo(XX, YY)).maps(g); parts[k] = tuple(cv2.remap(x, col, row, cv2.INTER_AREA, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan) for x in (cv2.blur(p, (3, 3)), cv2.blur(bt, (3, 3))))
            o[f'o{u}'], o[f's{u}'] = S.frame(parts, lon, 975); o['seen'] = o.get('seen', True) & (np.isfinite(parts['G19'][0]) | np.isfinite(parts['G18'][0]))
        r = t0.replace(tzinfo=None) - dt.timedelta(hours=5); r = r.replace(hour=r.hour // 6 * 6); x, y = ((lon % 360) / .25).astype(np.float32), ((90 - lat) / .25).astype(np.float32)
        for L in (0, *LEADS):
            n = int((t0.replace(tzinfo=None) - r).total_seconds() // 3600) + L; u = f'{W.GFS}/gfs.{r:%Y%m%d}/{r:%H}/atmos/gfs.t{r:%H}z.pgrb2.0p25.f{n:03d}'; I = C.http(u + '.idx').decode().splitlines()
            for q in ('TCDC:entire atmosphere', *(['LAND:surface'] if not L else [])): k = next(i for i, l in enumerate(I) if q in l and f':{n} hour fcst' in l); v = np.ma.filled(pygrib.fromstring(C.http(u, (int(I[k].split(':')[1]), int(I[k + 1].split(':')[1]) - 1))).values, 0).astype(np.float32); v = cv2.remap(np.hstack([v, v[:, :1]]), x, y, cv2.INTER_LINEAR); o['land' if 'LAND' in q else f'g{L}'] = v.astype(np.float16)
        np.savez_compressed(f, **o); print(d, h, 'ok', flush=True)
    except Exception as e: print(d, h, 'left out:', repr(e)[:140], flush=True)


if __name__ == '__main__':
    OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True)
    with mp.get_context('fork').Pool(6) as p: p.map(one, CASES, chunksize=1)
