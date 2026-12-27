"""What the test of the day's chance beside the lower 48 needs (docs/RESEARCH.md section 73): our map's chance at the gauges at past moments, and the NBM's 1-, 6- and 12-hour chances there of the run the site had then.

    WW_AREA=puertorico python research/daychance/get.py map DIR GAUGES SET PART/OF | nbm DIR GAUGES SET[,SET] | far DIR GAUGES SET[,SET] (its 6-hour chances from hour 60 to 174)
DIR, GAUGES: as research/hawaii/gauges50.py (research/puertorico/data.py makes them). SET: `last` and `final` (the 6th, 11th, 17th, 19th) to fit on, `ship` (the 1st and 24th) for the test, of 2025 and 2026, at 02, 08, 14 and 20 UTC and some minutes."""
import sys, os, re, warnings, concurrent.futures as cf; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'hawaii')); from gauges50 import *; import hail
LATE = dt.timedelta(hours=3, minutes=20); HOURS, WIN = range(1, 37), range(6, 175, 6)               # the store's NBM run: 00, 06, 12 or 18 UTC, at least 3 hours before


def run_at(t): r = t - LATE; return r.replace(hour=r.hour // 6 * 6, minute=0, second=0, microsecond=0)


def nbm(d, g, run, P, far=False):
    """-> {'s,e': chance (0 to 1) at the places}, s and e hours after the run"""
    import pygrib; o, f_ = f'{d}/nbm{"far" if far else ""}/{run:%Y%m%d%H}.npz', None
    if os.path.exists(o): return
    ids = sorted(P); lo, la = (np.array([P[i][k] for i in ids]) for k in (0, 1)); R = {}
    for h in sorted({*HOURS, *WIN}) if not far else range(66, 175, 6):
        u = f'{G.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{h:03d}.{A["nbm"]}.grib2'; L = G.http(u + '.idx').decode().splitlines(); K = [(i, re.search(r':APCP:surface:(\d+)-(\d+) hour acc fcst:prob >0.254:', l)) for i, l in enumerate(L)]; K = [(i, m) for i, m in K if m]
        if not K: continue
        a, b = K[0][0], K[-1][0]; at = lambda i: int(L[i].split(':')[1]); B = G.http(u, (at(a), at(b + 1) - 1 if b + 1 < len(L) else ''))
        for i, m in K:
            q = pygrib.fromstring(B[at(i) - at(a):(at(i + 1) - at(a)) if i + 1 < len(L) else None]); 
            if f_ is None: y, x = q.latlons(); x = np.where(x > 180, x - 360, x); f_ = np.argmin(abs(y[:, 0][None] - la[:, None]), 1), np.argmin(abs(x[0][None] - lo[:, None]), 1)
            R[f'{m[1]},{m[2]}'] = np.float32(np.ma.filled(q.values, np.nan))[f_] / 100
    np.savez(o + '.t.npz', ids=ids, **R); os.replace(o + '.t.npz', o)


if __name__ == '__main__':
    what, d, g, s = sys.argv[1:5]
    if what == 'map':
        def none(*a, **k): raise RuntimeError('not needed')
        hail.Hail = none; F.use(*A['size']); cv2.setNumThreads(1); k, n = map(int, sys.argv[5].split('/')); get(d, g, k, n, s)
    else:
        far = what == 'far'; a, b = sites(d, g); os.makedirs(d + ('/nbmfar' if far else '/nbm'), exist_ok=True); L = sorted({run_at(t) for q in s.split(',') for t in SETS[q]})
        def one(r):
            try: nbm(d, g, r, {**a, **b}, far)
            except Exception as e: print(r, type(e).__name__, str(e)[:90], flush=True)
        with cf.ThreadPoolExecutor(24) as ex: list(ex.map(one, L))
        print(len(L), 'runs,', len(glob.glob(d + ('/nbmfar' if far else '/nbm') + '/2*.npz')), 'kept')
