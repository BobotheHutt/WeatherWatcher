"""Cloud forecast (pipeline/satfcst.py) against persistence, scored on later GOES-East images.

Cases: the 8th and 22nd of each month of 2025 (development) or the 15th (held out), at 04:01 and 16:01 UTC (night and day). Images are
built as pipeline/satellite.py builds them, from the GOES-East CONUS sector only (GOES-16 to 6 April 2025, GOES-19 after), on the
national image grid (975 px wide). Forecast frames are scored at 60 and 120 minutes (extrapolation) and at the model hours (about 179,
239, 299 and 359 minutes); persistence is the image at t0. A cell is cloudy when its opacity is at least 128 (cloud probability about
0.6). Scores inside the radar rectangle where both images have coverage: CSI, POD, FAR, frequency bias, and FSS in 9-cell (about
75 km) windows.

Second development run (devsig): the extrapolation alone with the motion smoothed over 6, 12, 24 or 48 cells of the half-size grid
(about 10 to 80 km at the national image's density), scored at 1 to 6 hours.

Held out: the extrapolation alone with the motion smoothed over 24 cells (the choice from the development dates), scored at 1 to 6
hours.

Variants (development only, with the model hours on): the weight on the extrapolation exp(-L / TB) for TB in 1, 3 (the radar's), 6 and 12 hours, extrapolation only
(TB infinite) and model only (TB 0).

    python clouds.py run dev|test [workers]      cases -> $WW_DATA/clouds/<set>.jsonl
    python clouds.py report dev|test             means and bootstrap 95% intervals of (variant - persistence)
"""
import os, sys, json, math, datetime as dt
import numpy as np, cv2
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
DATA = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
OUT = os.path.join(DATA, 'clouds')
W = 975
VARIANTS = {'tb1': 1.0, 'tb3': 3.0, 'tb6': 6.0, 'tb12': 12.0, 'ext': 1e9, 'model': 1e-9}
SIGS = {'sig6': 6.0, 'sig12': 12.0, 'sig24': 24.0, 'sig48': 48.0}      # smoothing of the motion (devsig: extrapolation only)
THR, FSS_N = 128, 9


def cases(which):
    days = (15,) if which == 'test' else (8, 22)
    return [dt.datetime(2025, m, d, h, 1, tzinfo=dt.timezone.utc) for m in range(1, 13) for d in days for h in (4, 16)]


def image(t, grid, lon):
    """(op, sh, coverage) from the GOES-East CONUS scan nearest t"""
    import satellite as S
    S.SATS['G19'] = 'noaa-goes16' if t < dt.datetime(2025, 4, 7, tzinfo=dt.timezone.utc) else 'noaa-goes19'
    acm = S.scans('G19', 'ABI-L2-ACMC', t + dt.timedelta(minutes=6), 15)
    c13 = S.scans('G19', 'ABI-L2-CMIPC', t + dt.timedelta(minutes=6), 15, 'C13_')
    ka, kc = S.nearest(acm, t, 200), S.nearest(c13, t, 200)
    if not ka or not kc:
        raise RuntimeError(f'no scan near {t}')
    f, p, bt = S.read_pair('G19', ka, kc)
    col, row = grid.maps(f)
    P = cv2.remap(p, col, row, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan)
    T = cv2.remap(bt, col, row, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan)
    op, sh = S.frame({'G19': (P, T)}, lon, W)
    cov = np.isfinite(P) & np.isfinite(T)
    return op.astype(np.float32), sh.astype(np.float32), cov


def scores(fc, ob, mask):
    f, o = (fc >= THR), (ob >= THR)
    f, o = f & mask, o & mask
    hit = (f & o).sum(); miss = (~f & o & mask).sum(); fa = (f & ~o).sum()
    pf = cv2.blur(f.astype(np.float32), (FSS_N, FSS_N)); po = cv2.blur(o.astype(np.float32), (FSS_N, FSS_N))
    pf, po = pf[mask], po[mask]
    mse = ((pf - po) ** 2).mean(); ref = (pf ** 2).mean() + (po ** 2).mean()
    return {'csi': float(hit) / max(1, hit + miss + fa), 'pod': hit / max(1, hit + miss), 'far': fa / max(1, hit + fa),
            'bias': (hit + fa) / max(1, hit + miss), 'fss': float(1 - mse / ref) if ref > 0 else float('nan')}


def run_case(t0):
    import satellite as S, satfcst as F, longrange
    from functools import lru_cache
    longrange.message = lru_cache(maxsize=64)(longrange.message)
    XX, YY = S.target_grid(W); lon = np.degrees(XX / S.R_EARTH)
    west, east, south, north = S.bounds()
    lat = np.degrees(2 * np.arctan(np.exp(YY / S.R_EARTH)) - np.pi / 2)
    rect = (lon >= S.LON_W) & (lon <= S.LON_E) & (lat >= S.LAT_BOT) & (lat <= S.LAT_TOP)
    geo = S.Geo(XX, YY); hg = F.HRRRGrid(XX, YY)
    op0, sh0, c0 = image(t0, geo, lon)
    opp, shp, _ = image(t0 - dt.timedelta(minutes=20), geo, lon)
    out = {'t0': t0.isoformat(), 'leads': {}}
    obs = {}
    res = {}
    F.MODEL_HOURS = WHICH == 'dev'
    variants = VARIANTS if WHICH == 'dev' else SIGS if WHICH == 'devsig' else {'ext': 1e9}
    for name, tb in variants.items():
        F.TB = tb
        if WHICH == 'devsig':
            F.TB, F.SIG_MOT = 1e9, tb
        fr, _, _ = F.forecast(t0, (op0, sh0), (opp, shp), 20, hg)
        for n, L, (op, sh), _ in fr:
            if not (L in (60, 120) or n.startswith('m') or (not F.MODEL_HOURS and L in (180, 240, 300, 360))):
                continue
            if L not in obs:
                obs[L] = image(t0 + dt.timedelta(minutes=L), geo, lon)
            ob, _, cv = obs[L]
            m = rect & c0 & cv
            res.setdefault(L, {})[name] = scores(op, ob, m)
            res[L].setdefault('persist', scores(op0, ob, m))
    F.TB, F.SIG_MOT = 3.0, 24.0
    out['leads'] = {str(L): v for L, v in sorted(res.items())}
    return out


WHICH = 'dev'


def init(which):
    global WHICH
    WHICH = which


def run(which, workers):
    from multiprocessing import Pool
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f'{which}.jsonl')
    done = set()
    if os.path.exists(path):
        done = {json.loads(l)['t0'] for l in open(path)}
    todo = [t for t in cases(which) if t.isoformat() not in done]
    with Pool(workers, initializer=init, initargs=(which,)) as p:
        for t, r in zip(todo, p.imap(safe, todo)):
            if r:
                open(path, 'a').write(json.dumps(r) + '\n'); print('done', t, flush=True)


def safe(t):
    try:
        return run_case(t)
    except Exception as e:
        print('case', t, 'failed:', repr(e)[:200], flush=True); return None


def lead_key(L):
    L = int(L)
    return L if L <= 120 else int(round(L / 60) * 60)


def report(which):
    rows = [json.loads(l) for l in open(os.path.join(OUT, f'{which}.jsonl'))]
    rng = np.random.default_rng(1)
    by = {}
    for r in rows:
        for L, v in r['leads'].items():
            by.setdefault(lead_key(L), []).append(v)
    print(f'{which}: {len(rows)} cases')
    for L in sorted(by):
        vs = by[L]
        print(f'lead {L} min ({len(vs)} cases)')
        names = [k for k in vs[0] if k != 'persist']
        p = {s: np.array([v['persist'][s] for v in vs]) for s in ('csi', 'fss', 'pod', 'far', 'bias')}
        print(f'  {"persist":8s} csi {p["csi"].mean():.3f} fss {np.nanmean(p["fss"]):.3f} pod {p["pod"].mean():.3f} far {p["far"].mean():.3f} bias {p["bias"].mean():.2f}')
        for n in names:
            x = {s: np.array([v[n][s] for v in vs]) for s in ('csi', 'fss', 'pod', 'far', 'bias')}
            line = f'  {n:8s} csi {x["csi"].mean():.3f} fss {np.nanmean(x["fss"]):.3f} pod {x["pod"].mean():.3f} far {x["far"].mean():.3f} bias {x["bias"].mean():.2f}'
            for s in ('csi', 'fss'):
                d = np.nan_to_num(x[s] - p[s]); bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(2000)]
                line += f'  d{s} {d.mean():+.3f} [{np.percentile(bs, 2.5):+.3f}, {np.percentile(bs, 97.5):+.3f}]'
            print(line)


if __name__ == '__main__':
    if sys.argv[1] == 'run':
        run(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 4)
    else:
        report(sys.argv[2])
