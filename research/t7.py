"""T7: NBM snowfall against the NWS grid's (NDFD) snowfall, the snow maps' source today (REDESIGN section 5 T7; RESEARCH.md 41).

Question: the snow maps' next 24, 48 and 72 hours and the timeline's snow amounts take NDFD snowfall today; section 2 would take the NBM's.
Which is more accurate on held-out dates? Nothing is fitted.

Issues: 00 and 12 UTC on the 15th of the winter months (January to April, October to December) of 2025 and 2026 (held out).
  NBM    the run started 3 hours before the issue: its 6-hour snowfall (ASNOW, the deterministic value) for the 6-hour periods ending 6, 12,
         ... 72 hours after the issue, summed by day.
  NWS    the newest contiguous-US NDFD snowfall file (days 1 to 3) at least 10 minutes before the issue, its 6-hour periods summed the same
         way, as pipeline/snowmap.py sums them. A day is scored only where all four of its periods are in the file.
  truth  NOHRSC's 24-hour snowfall analysis ending 24, 48 and 72 hours after the issue (and its 72-hour analysis), the 4 km grid.
Both forecasts are put on the NOHRSC grid (nearest grid point). Scores per day (1, 2, 3) and for the 72 hours, on cells where the truth and
both forecasts exist: mean absolute error over the cells where the truth or either forecast has at least 0.1 in, the ratio of totals,
CSI, POD, FAR and frequency bias at 1, 4 and 8 in, and FSS at 1 and 4 in over squares of 9 cells (about 36 km). Differences NBM - NWS with
95% intervals over dates (2,000 resamples).

    python3 t7.py fetch [N]   -> $WW_DATA/t7/issue_<T>.npz (sums per issue), N workers
    python3 t7.py score       -> results/t7.json
"""
import sys, os, json, datetime as dt, urllib.request, concurrent.futures as cf
import numpy as np, pygrib, h5py
from scipy.ndimage import uniform_filter
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fetch_temps as FT
import week

OUT = f'{FT.DATA}/t7'
RES = os.path.join(HERE, 'results')
NOHRSC = 'https://www.nohrsc.noaa.gov/snowfall_v2/data'
M_IN = 39.3701
LAG = 3
WINTER = (1, 2, 3, 4, 10, 11, 12)
NOW = dt.datetime(2026, 12, 20, 12)
THR = (1.0, 4.0, 8.0)
FSS_THR, FSS_N = (1.0, 4.0), 9
PERIODS = ('d1', 'd2', 'd3', '72h')


def issues():
    out = []
    for y in (2025, 2026):
        for m in WINTER:
            for h in (0, 12):
                T = dt.datetime(y, m, 15, h)
                if T + dt.timedelta(hours=72 + 2) <= NOW:
                    out.append(T)
    return out


def nohrsc(hours, t):
    fn = f'{OUT}/sfav2_{hours}h_{t:%Y%m%d%H}.nc'
    if not os.path.exists(fn):
        url = f'{NOHRSC}/{t:%Y%m}/sfav2_CONUS_{hours}h_{t:%Y%m%d%H}.nc'
        b = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'weatherwatcher-research'}), timeout=120).read()
        open(fn, 'wb').write(b)
    f = h5py.File(fn, 'r')
    v = f['Data'][:].astype(np.float32) * M_IN
    v[v < -1] = np.nan
    return v


def grid():
    """indices of the nearest NBM and NDFD grid points to each NOHRSC cell (cached)"""
    fn = f'{OUT}/grid.npz'
    if not os.path.exists(fn):
        f = h5py.File(f'{OUT}/sfav2_24h_2025011612.nc', 'r') if os.path.exists(f'{OUT}/sfav2_24h_2025011612.nc') else None
        if f is None:
            nohrsc(24, dt.datetime(2025, 1, 16, 12)); f = h5py.File(f'{OUT}/sfav2_24h_2025011612.nc', 'r')
        la, lo = np.meshgrid(f['lat'][:], f['lon'][:], indexing='ij')
        q = FT.xyz(la.ravel(), lo.ravel()); out = {}
        gn = week.nbm_field(f'{FT.NBM}/blend.20250115/00/core/blend.t00z.core.f006.co.grib2', ['TMP:2 m above ground:6 hour fcst:'])[0]
        tmp = os.path.join(week.TMP, 't7_grid.grb')
        open(tmp, 'wb').write(FT.http(f'{week.NDFD}/{ndfd_key(dt.datetime(2025, 1, 15, 12))}', timeout=600))
        gd = pygrib.open(tmp).message(1)
        for k, g in (('n', gn), ('d', gd)):
            a, b = g.latlons(); b = np.where(b > 180, b - 360, b)
            dist, ix = cKDTree(FT.xyz(a.ravel(), b.ravel())).query(q)
            out[k] = np.where(dist * 6371 < 5, ix, -1).reshape(la.shape)
        os.remove(tmp)
        np.savez_compressed(fn, **out, shape=la.shape)
    z = np.load(fn)
    return z['n'], z['d']


def ndfd_key(T):
    ks = [k for d in (T.date() - dt.timedelta(days=1), T.date()) for k in week.ndfd_keys('snow', d)
          if k[0] == '8' and k[1] <= T - dt.timedelta(minutes=10)]
    return max(ks, key=lambda k: k[1])[2]


def on(ix, x):
    out = np.full(ix.shape, np.nan, np.float32); ok = ix >= 0
    out[ok] = x[ix[ok]]
    return out


def issue(T):
    fn = f'{OUT}/issue_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return T, 'cached'
    try:
        gi, di = grid()
        R = T - dt.timedelta(hours=LAG)
        ends = [T + dt.timedelta(hours=6 * k) for k in range(1, 13)]
        nbm = []
        for e in ends:
            f = int((e - R).total_seconds() // 3600)
            g = week.nbm_field(f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{f:03d}.co.grib2', [f'ASNOW:surface:{f - 6}-{f} hour acc fcst:'])[0]
            nbm.append(None if g is None else on(gi, np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel() * M_IN))
        tmp = os.path.join(week.TMP, f't7_{os.getpid()}.grb')
        open(tmp, 'wb').write(FT.http(f'{week.NDFD}/{ndfd_key(T)}', timeout=600))
        per = {}
        for m in pygrib.open(tmp):
            end = dt.datetime.strptime(f'{m.validityDate}{m.validityTime:04d}', '%Y%m%d%H%M')
            if m['lengthOfTimeRange'] == 6 and m['indicatorOfUnitForTimeRange'] == 1 and end in ends and end not in per:
                per[end] = on(di, np.ma.filled(np.ma.asarray(m.values, np.float64), np.nan).ravel() * M_IN)
        os.remove(tmp)
        o = {}
        for d in range(3):
            ee = ends[4 * d:4 * d + 4]
            o[f'nbm_d{d + 1}'] = np.sum(nbm[4 * d:4 * d + 4], 0) if all(x is not None for x in nbm[4 * d:4 * d + 4]) else np.full(gi.shape, np.nan, np.float32)
            o[f'nws_d{d + 1}'] = np.sum([per[e] for e in ee], 0) if all(e in per for e in ee) else np.full(gi.shape, np.nan, np.float32)
            o[f'obs_d{d + 1}'] = nohrsc(24, ee[-1])
        o['nbm_72h'] = o['nbm_d1'] + o['nbm_d2'] + o['nbm_d3']; o['nws_72h'] = o['nws_d1'] + o['nws_d2'] + o['nws_d3']
        o['obs_72h'] = nohrsc(72, ends[-1])
        np.savez_compressed(fn, **{k: v.astype(np.float32) for k, v in o.items()})
        return T, 'ok'
    except Exception as e:
        return T, f'FAIL {repr(e)[:200]}'


# ---- scores ---------------------------------------------------------------------------------------------------------
def sums(f, o):
    """per-case sums: |e| and n over the cells with any value >= 0.1, totals, contingency at THR, FSS parts at FSS_THR"""
    ok = np.isfinite(f) & np.isfinite(o)
    fz, oz = np.where(ok, f, 0), np.where(ok, o, 0)
    w = ok & ((fz >= 0.1) | (oz >= 0.1))
    r = [np.abs(fz - oz)[w].sum(), w.sum(), fz[ok].sum(), oz[ok].sum()]
    for t in THR:
        a, b = (fz >= t) & ok, (oz >= t) & ok
        r += [(a & b).sum(), (~a & b).sum(), (a & ~b).sum()]
    for t in FSS_THR:
        pf = uniform_filter(((fz >= t) & ok).astype(np.float32), FSS_N, mode='constant')
        po = uniform_filter(((oz >= t) & ok).astype(np.float32), FSS_N, mode='constant')
        r += [((pf - po) ** 2)[ok].sum(), (pf ** 2)[ok].sum() + (po ** 2)[ok].sum()]
    return np.array(r, np.float64)


def metrics(s):
    out = {'mae': s[0] / max(s[1], 1), 'ratio': s[2] / max(s[3], 1e-9)}
    for k, t in enumerate(THR):
        h, m, fa = s[4 + 3 * k:7 + 3 * k]
        out[f'{t:g}in'] = {'csi': h / max(h + m + fa, 1), 'pod': h / max(h + m, 1), 'far': fa / max(h + fa, 1), 'bias': (h + fa) / max(h + m, 1)}
    j = 4 + 3 * len(THR)
    for k, t in enumerate(FSS_THR):
        mse, ref = s[j + 2 * k:j + 2 * k + 2]
        out[f'fss{t:g}in'] = 1 - mse / ref if ref > 0 else float('nan')
    return out


def score():
    rows = {}
    for T in issues():
        fn = f'{OUT}/issue_{T:%Y%m%d%H}.npz'
        if not os.path.exists(fn):
            continue
        z = np.load(fn)
        for p in PERIODS:
            o = z[f'obs_{p}']; a, b = z[f'nbm_{p}'], z[f'nws_{p}']
            ok = np.isfinite(a) & np.isfinite(b)
            if not ok.any():
                continue
            a, b = np.where(ok, a, np.nan), np.where(ok, b, np.nan)
            rows.setdefault(p, []).append((T.year * 100 + T.month, sums(a, o), sums(b, o)))
    out = {}
    rng = np.random.default_rng(0)
    for p in PERIODS:
        R = rows.get(p, [])
        dates = sorted({r[0] for r in R}); D = len(dates)
        per = {s: np.array([sum(r[1 + i] for r in R if r[0] == d) for d in dates]) for i, s in enumerate(('nbm', 'nws'))}
        res = {'cases': len(R), 'dates': D, 'nbm': metrics(per['nbm'].sum(0)), 'nws': metrics(per['nws'].sum(0))}
        keys = ['mae', 'ratio'] + [f'{t:g}in' for t in THR] + [f'fss{t:g}in' for t in FSS_THR]
        bs = {k: [] for k in keys}
        for _ in range(2000):
            ix = rng.integers(0, D, D); a, b = metrics(per['nbm'][ix].sum(0)), metrics(per['nws'][ix].sum(0))
            for k in keys:
                bs[k].append((a[k]['csi'] - b[k]['csi']) if isinstance(a[k], dict) else a[k] - b[k])
        res['diff'] = {}
        for k in keys:
            a, b = res['nbm'][k], res['nws'][k]
            d0 = (a['csi'] - b['csi']) if isinstance(a, dict) else a - b
            res['diff'][k] = [d0, float(np.nanpercentile(bs[k], 2.5)), float(np.nanpercentile(bs[k], 97.5))]
        out[p] = res
        a, b, d = res['nbm'], res['nws'], res['diff']
        print(f"{p}: {res['cases']} cases, {D} dates")
        print(f"  MAE nbm {a['mae']:.3f} nws {b['mae']:.3f} diff {d['mae'][0]:+.3f} [{d['mae'][1]:+.3f}, {d['mae'][2]:+.3f}]   ratio nbm {a['ratio']:.2f} nws {b['ratio']:.2f}")
        for t in THR:
            k = f'{t:g}in'
            print(f"  {k:4s} CSI nbm {a[k]['csi']:.3f} nws {b[k]['csi']:.3f} diff {d[k][0]:+.3f} [{d[k][1]:+.3f}, {d[k][2]:+.3f}]"
                  f"  POD {a[k]['pod']:.3f}/{b[k]['pod']:.3f} FAR {a[k]['far']:.3f}/{b[k]['far']:.3f} bias {a[k]['bias']:.2f}/{b[k]['bias']:.2f}")
        for t in FSS_THR:
            k = f'fss{t:g}in'
            print(f"  {k} nbm {a[k]:.3f} nws {b[k]:.3f} diff {d[k][0]:+.3f} [{d[k][1]:+.3f}, {d[k][2]:+.3f}]")
    os.makedirs(RES, exist_ok=True)
    json.dump(out, open(os.path.join(RES, 't7.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    if sys.argv[1] == 'fetch':
        grid()
        with cf.ProcessPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 4) as ex:
            for T, r in ex.map(issue, issues()):
                print(T, r, flush=True)
    else:
        score()
