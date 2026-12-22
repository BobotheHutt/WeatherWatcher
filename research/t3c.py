"""T3c: the chance of precipitation in an hour from the blend the map draws (2026-12-22; docs/PLAN.md, the owner: "hours follow the blend").

Since 2026-12-22 the map shows the radar forecast to 2 hours, then the radar handed over to the HRRR (RESEARCH sections 4 and 11,
pipeline/longrange.py) at whole hours to about 6 hours. The hours at a place from H+2 still read the change to the NBM (A3 50, RESEARCH 35e
and 36), which the map no longer draws. This fits the hour's chance from the blend's frames themselves, so the hour and the map read the
same frames, and scores it once on the held-out dates against what is live (the A3 50 rule: a wet drawn hour at its verified rate, a dry
one at RESEARCH 36's fit) and against the NBM 1-hour chance.

No new runs: everything comes from stored files.
    $WW_DATA/t9/fields/{dev,held}/<run>.npz   t9f.py: lz (the blend's frames, 1 + dBZ, 0 no coverage) at lmin minutes (120, then whole
                                              hours), and what t3b.py reads to rebuild the live rule
    $WW_DATA/t9/run_<run>.npz, $WW_DATA/t3/amt_<date>.npz   as t3b.py

Rows: each station, each hour H+2 to H+5 whose steps all lie within 330 minutes (the live rule's reach), covered by the radar part and the
blend at the station.
  b0 to b3   the strongest reflectivity (dBZ / 10, 0 for none) of the blend frames that bound the hour (minutes a to a + 60), at the
             station and within 2, 6 and 12 pixels (about 9, 26 and 53 km)
  NBM        the hour's 1-hour chance (as T3)
  live       the chance live now (A3 50: wet -> RADAR_FIT.wetHour, dry -> RESEARCH 36's fit)
  truth      0.01 in or more measured in the hour
Fits (development dates only), logistic, separate coefficients for each hour: "blend" on b0 to b3; "blend+NBM" on b0 to b3 and the logit
of the NBM chance; "hybrid": an hour with a wet step of the radar part (to 120 minutes) at the place keeps its verified rate
(RADAR_FIT.wetHour), every other hour blend + NBM (scored no better than live at H+2; the rule built is blend + NBM for every hour). Scored once on the held-out dates: Brier score against live and the NBM, 95% intervals by resampling dates,
reliability; and how the chance follows the map at the place (mean chance by the blend's reflectivity at the station).

    python3 t3c.py sample [N]     -> $WW_DATA/t3c/<run>.npz
    python3 t3c.py score          -> results/t3c.json
"""
import sys, os, json, glob, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
import t3                                          # t9, t3b and transition are read in sample() only: pipeline/radarref.py imports design()

OUT = f'{t3.DATA}/t3c'
RADII = (0, 2, 6, 12)
HOURS = (1, 2, 3, 4)                               # H+2 ... H+5 (index from H+1)
WET_HOUR = [0.4526, 0.4163, 0.4092, 0.4521, 0.5087]  # worker/timeline.js RADAR_FIT.wetHour, H+1 ... H+5


def sample(fn):
    from scipy.ndimage import maximum_filter
    import gzip, t9, t3b
    import transition as X
    W36 = json.load(gzip.open(f'{t3.RES}/t3b.json.gz'))['coef']
    at = os.path.basename(fn)[:-4]; out = f'{OUT}/{at}.npz'
    if os.path.exists(out):
        return at, 'cached'
    try:
        z = np.load(fn); R9 = np.load(f'{t9.OUT}/run_{at}.npz')
        if 'lz' not in z.files:
            return at, 'no blend frames'
        t0 = dt.datetime.fromisoformat(str(z['issued']))
        ok = (z['v0'] > 0) & z['valid']; idx = np.flatnonzero(ok.ravel())
        v = np.zeros((len(X.T),) + ok.shape, np.float32)
        for i, L in enumerate(X.VLEADS):
            v[X.fi(L)] = t3b.code_val(z['v'][i])
        c = z['c'].astype(np.float32) / 100
        m = X.a3(X.p2(v, c, idx), ok)                                  # A3 50, the live drawn value, 120 to 330 minutes
        lz, lmin = z['lz'], z['lmin'].astype(int)
        ids = [s['id'] for s in t3.stations()]; pos = {s: i for i, s in enumerate(ids)}
        sid = [str(s) for s in z['sid']]; sel = np.array([pos[s] for s in sid]); sy, sx = z['sy'].astype(int), z['sx'].astype(int)
        okst = ok[sy, sx]
        h1 = t0.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
        a_amt = np.load(f'{t3.OUT}/amt_{t0:%Y%m%d}.npz'); ta = dt.datetime.fromisoformat(str(a_amt['t0'])); amt = a_amt['amt']
        rows = []
        for k in HOURS:
            hs = h1 + dt.timedelta(hours=k); a = (hs - t0).total_seconds() / 60
            if a + 55 > 330:
                continue
            steps = [s for s in range(0, 331, 5) if a <= s < a + 60]
            # the live rule, exactly as t3b.py builds its rows (wet: any drawn step 0.5 or more)
            lo = [s for s in steps if s <= 120]; hi = [s for s in steps if s > 120]
            val = np.zeros(len(sid), np.float32); cov = okst.copy(); f = np.zeros((len(RADII), len(sid)), np.float32)
            vlo = np.zeros(len(sid), np.float32)              # the radar part's own steps (to 120 minutes) only
            if lo:
                cds = R9['at'][[s // 5 for s in lo]][:, sel]
                vlo = t3b.code_val(cds).max(0)
                val = np.maximum(val, vlo); cov &= (cds > 0).all(0)
                f = np.maximum(f, t3b.code_val(R9[f'r{k}'][:, sel]))
            if hi:
                mx = np.max(np.stack([m[X.fi(s)] for s in hi]), 0)
                val = np.maximum(val, mx[sy, sx])
                f = np.maximum(f, np.stack([(maximum_filter(mx, 2 * r + 1) if r else mx)[sy, sx] for r in RADII]))
            up = np.zeros(len(sid), np.float32)
            for j in range(0, k + 1):
                if f'r{j}' in R9.files:
                    up = np.maximum(up, t3b.code_val(R9[f'r{j}'][3, sel]))
            hi_all = [s for s in range(125, int(a) + 60, 5) if s <= 330 and s >= (h1 - t0).total_seconds() / 60]
            if hi_all:
                up = np.maximum(up, maximum_filter(np.max(np.stack([m[X.fi(s)] for s in hi_all]), 0), 25)[sy, sx])
            up = np.maximum(up, f[3])
            mid = a + 30
            nbm = R9['nst'][k][sel] if k < R9['nst'].shape[0] else c[X.fi(int(round(mid / 5) * 5))][sy, sx]
            T = np.column_stack([np.full(len(sid), k), nbm, f.T, up, np.zeros(len(sid))])
            live = np.where(val >= t3b.WET, WET_HOUR[k], t3.predict(np.array(W36), t3b.design(np.column_stack([np.zeros(len(sid)), T]))))
            # the blend's frames that bound the hour
            fr = [i for i, L in enumerate(lmin) if a - 0.5 <= L <= a + 60.5]
            if not fr:
                continue
            Z = lz[fr].astype(np.float32); bcov = (Z > 0).all(0)
            dbz = np.where(Z > 0, Z - 1, 0).max(0)
            b = np.stack([(maximum_filter(dbz, 2 * r + 1) if r else dbz)[sy, sx] for r in RADII]) / 10.0
            h = round((hs + dt.timedelta(hours=1) - ta).total_seconds() / 3600)
            y = amt[h][sel].astype(np.float32) if 0 <= h < amt.shape[0] else np.full(len(sid), np.nan, np.float32)
            use = cov & bcov[sy, sx] & np.isfinite(nbm) & np.isfinite(y)
            n = int(use.sum())
            rows.append(np.column_stack([np.full(n, k), nbm[use], live[use], b[:, use].T, (val[use] >= t3b.WET).astype(np.float32),
                                         (vlo[use] >= t3b.WET).astype(np.float32), (y[use] >= 0.01).astype(np.float32)]))
        np.savez_compressed(out, rows=np.concatenate(rows) if rows else np.zeros((0, 10), np.float32))
        return at, 'ok'
    except Exception as e:
        import traceback
        return at, f'FAIL {e} {traceback.format_exc()[-400:]}'


def table(part):
    out = []
    for fn in sorted(glob.glob(f'{OUT}/*.npz')):
        d = dt.datetime.strptime(os.path.basename(fn)[:8], '%Y%m%d').date()
        if (part == 'dev') != (d in t3.DEV):
            continue
        r = np.load(fn)['rows']
        out.append(np.column_stack([np.full(len(r), d.toordinal()), r]))
    T = np.concatenate(out); _, T[:, 0] = np.unique(T[:, 0], return_inverse=True)
    return T
# columns: 0 date index, 1 k, 2 NBM, 3 live, 4-7 b0..b3, 8 live wet, 9 wet in the radar part's steps (to 120 minutes), 10 truth


def design(T, nbm):
    base = T[:, 4:8] if not nbm else np.column_stack([T[:, 4:8], t3.logit(T[:, 2])])
    cols = []
    for k in HOURS:
        e = (T[:, 1] == k).astype(float)[:, None]
        cols += [e, base * e]
    return np.column_stack(cols)[:, 1:]


def score():
    Td, Th = table('dev'), table('held')
    res = {'rows_dev': int(len(Td)), 'rows_held': int(len(Th))}
    P = {}
    for name, nb in (('blend', False), ('blend_nbm', True)):
        w = t3.fit(design(Td, nb), Td[:, 10]); res[f'coef_{name}'] = [round(float(x), 4) for x in w]
        P[name] = t3.predict(w, design(Th, nb))
    # a variant: an hour with a wet step of the radar part (to 120 minutes) stays at its verified rate, else blend + NBM
    P['hybrid'] = np.where(Th[:, 9] > 0, np.array(WET_HOUR)[Th[:, 1].astype(int)], P['blend_nbm'])
    di = Th[:, 0].astype(int); y = Th[:, 10]
    for k in HOURS:
        mk = Th[:, 1] == k
        if not mk.any():
            continue
        r = {'rows': int(mk.sum()), 'base_rate': round(float(y[mk].mean()), 4), 'live_wet_share': round(float(Th[mk, 8].mean()), 4), 'radar_wet_share': round(float(Th[mk, 9].mean()), 4)}
        r['brier'] = {n: round(float(np.mean((p[mk] - y[mk]) ** 2)), 5) for n, p in (('live', Th[:, 3]), ('nbm', Th[:, 2]), *P.items())}
        for n, p in P.items():
            r[f'{n}-live'] = t3.boot(di[mk], p[mk], Th[mk, 3], y[mk])
            r[f'{n}-nbm'] = t3.boot(di[mk], p[mk], Th[mk, 2], y[mk])
            r[f'reliability_{n}'] = t3.reliab(p[mk], y[mk])
        r['reliability_live'] = t3.reliab(Th[mk, 3], y[mk])
        # the chance against the blend at the station (does the hour follow the map?)
        bins = [(-1, 0.05), (0.05, 1.0), (1.0, 2.0), (2.0, 3.0), (3.0, 4.0), (4.0, 99)]
        r['by_dbz_at_station'] = {f'{lo * 10:.0f}-{hi * 10:.0f} dBZ' if hi < 99 else f'{lo * 10:.0f}+ dBZ':
                                  [int(((Th[mk, 4] > lo) & (Th[mk, 4] <= hi)).sum())] +
                                  [round(float(p[mk][(Th[mk, 4] > lo) & (Th[mk, 4] <= hi)].mean()), 3) if ((Th[mk, 4] > lo) & (Th[mk, 4] <= hi)).any() else None
                                   for p in (y, Th[:, 3], P['blend'], P['blend_nbm'], P['hybrid'])] for lo, hi in bins}
        res[f'H+{k + 1}'] = r
    os.makedirs(t3.RES, exist_ok=True)
    json.dump(res, open(f'{t3.RES}/t3c.json', 'w'), indent=1)
    for k, v in res.items():
        if isinstance(v, dict):
            print(k, {x: v[x] for x in v if not x.startswith('reliab')})
        else:
            print(k, v if not isinstance(v, list) else len(v))


if __name__ == '__main__':
    if sys.argv[1] == 'sample':
        os.makedirs(OUT, exist_ok=True)
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        import t9
        FDIR = f'{t9.OUT}/fields'
        files = sorted(f for p in ('dev', 'held') for f in glob.glob(f'{FDIR}/{p}/*.npz') if not f.endswith('_o.npz') and 'tmp' not in f)
        if len(sys.argv) > 3:
            files = files[:int(sys.argv[3])]
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(sample, files)):
                print(i + 1, len(files), at, s, flush=True)
    elif sys.argv[1] == 'score':
        score()
