"""T3 refit: the chance of precipitation in a dry hour of the drawn radar part, now to 5 hours (REDESIGN section 3 rule 2 and section 5,
T3; RESEARCH.md sections 34, 35e and 36).

Since 2026-12-20 the radar run draws A3 50 from 125 to 330 minutes (pipeline/transition.py): the radar part's learned estimate to 150
minutes, then the matched mix toward the NBM 1-hour chance, which it equals from 300 minutes. By the consistency rule an hour at a place up to
330 minutes shows "Rain" if any drawn step at the place is wet (value 0.5 or more) and otherwise a chance; the crossing hour at the 2-hour
edge of RESEARCH 34 no longer exists. This refits that chance for the hours H+2 to H+5 after an issue at H:mm, and measures how often a wet
drawn step turns out wet at the place by lead (rule 2's verified rate, RESEARCH 35 for the steps to 180 minutes).

No new runs: everything comes from stored files.
    $WW_DATA/t9/fields/{dev,held}/<run>.npz   t9f.py: the estimate's frames (120 to 300 minutes), the NBM chance (120 to 330), on the grid
    $WW_DATA/t9/run_<run>.npz                 t9.py: the estimate at the stations every 5 minutes to 180 minutes ('at') and, per hour from
                                              H+1, its largest value over the hour's steps to 120 minutes at the station and within 2, 6 and
                                              12 pixels ('r<k>'), and the NBM 1-hour chance at the stations for H+1 to H+4 ('nst')
    $WW_DATA/t3/amt_<date>.npz                the measured hourly amounts (t3.py obs)
A3 50 is computed from the fields with pipeline/transition.py (identical to the live radar run).

Rows: each station of config/stations.json in the fields' grid, each hour H+2 to H+5 whose steps all lie within 330 minutes (H+5 only for
issues at :35 and :50), drawn dry at every step and covered.
  NBM        the hour's 1-hour chance at the station (as T3)
  f0 to f3   the largest drawn value over the hour's steps at the station's pixel and within 2, 6 and 12 pixels
  up         the largest drawn value within 12 pixels over the steps from H+1 to the hour's end (T3's "from now" without the minutes before
             H+1, which the stored samples do not hold at 12 pixels)
  truth      0.01 in or more measured in the hour (T3)
Fit (development dates only): logistic regression on the logit of the NBM chance, f0 to f3 and up, separate coefficients and intercept for
each hour (H+2, H+3, H+4, H+5); "recalibrated": the logit of the NBM chance alone per hour. Scored once on the held-out dates: Brier score
against the NBM chance, the recalibrated chance and climatology, reliability, 95% intervals by resampling dates.

Verified rate: at every station and step from 125 to 300 minutes drawn wet, whether precipitation was reported within 10 minutes (t9.py
truth_steps), by lead.

    python3 t3b.py sample [N]     -> $WW_DATA/t3b/<run>.npz
    python3 t3b.py score          -> results/t3b.json
"""
import sys, os, json, glob, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
import t3, t9
import transition as X

OUT = f'{t3.DATA}/t3b'
FDIR = f'{t9.OUT}/fields'
RADII = (0, 2, 6, 12)
HOURS = (1, 2, 3, 4)                               # H+2 ... H+5 (index from H+1, as t9.py's hours)
WLEADS = tuple(range(125, 301, 5))
WET = 0.5


def code_val(cd):
    cd = np.asarray(cd, np.float32)
    return np.where(cd > 0, (cd - 1) / 20.0, 0.0)


def sample(fn):
    from scipy.ndimage import maximum_filter
    at = os.path.basename(fn)[:-4]; out = f'{OUT}/{at}.npz'
    if os.path.exists(out):
        return at, 'cached'
    try:
        z = np.load(fn); R9 = np.load(f'{t9.OUT}/run_{at}.npz')
        t0 = dt.datetime.fromisoformat(str(z['issued']))
        ok = (z['v0'] > 0) & z['valid']; idx = np.flatnonzero(ok.ravel())
        v = np.zeros((len(X.T),) + ok.shape, np.float32)
        for i, L in enumerate(X.VLEADS):
            v[X.fi(L)] = code_val(z['v'][i])
        c = z['c'].astype(np.float32) / 100
        m = X.a3(X.p2(v, c, idx), ok)                                  # the drawn value, 120 to 330 minutes
        ids = [s['id'] for s in t3.stations()]; pos = {s: i for i, s in enumerate(ids)}
        sid = [str(s) for s in z['sid']]; sel = np.array([pos[s] for s in sid]); sy, sx = z['sy'].astype(int), z['sx'].astype(int)
        okst = ok[sy, sx]
        h1 = t0.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
        a_amt = np.load(f'{t3.OUT}/amt_{t0:%Y%m%d}.npz'); ta = dt.datetime.fromisoformat(str(a_amt['t0'])); amt = a_amt['amt']
        rows = []
        for k in HOURS:
            hs = h1 + dt.timedelta(hours=k); a = (hs - t0).total_seconds() / 60
            steps = [s for s in range(0, 331, 5) if a <= s < a + 60]
            if a + 55 > 330:
                continue
            lo = [s for s in steps if s <= 120]; hi = [s for s in steps if s > 120]
            val = np.zeros(len(sid), np.float32); cov = np.ones(len(sid), bool); f = np.zeros((len(RADII), len(sid)), np.float32)
            if lo:
                cds = R9['at'][[s // 5 for s in lo]][:, sel]
                val = np.maximum(val, code_val(cds).max(0)); cov &= (cds > 0).all(0)
                f = np.maximum(f, code_val(R9[f'r{k}'][:, sel]))
            if hi:
                mx = np.max(np.stack([m[X.fi(s)] for s in hi]), 0)
                val = np.maximum(val, mx[sy, sx]); cov &= okst
                f = np.maximum(f, np.stack([(maximum_filter(mx, 2 * r + 1) if r else mx)[sy, sx] for r in RADII]))
            up = np.zeros(len(sid), np.float32)                     # within 12 pixels, from H+1 to the hour's end
            for j in range(0, k + 1):
                if f'r{j}' in R9.files:
                    up = np.maximum(up, code_val(R9[f'r{j}'][3, sel]))
            hi_all = [s for s in range(125, int(a) + 60, 5) if s <= 330 and s >= (h1 - t0).total_seconds() / 60]
            if hi_all:
                up = np.maximum(up, maximum_filter(np.max(np.stack([m[X.fi(s)] for s in hi_all]), 0), 25)[sy, sx])
            up = np.maximum(up, f[3])
            mid = a + 30
            nbm = R9['nst'][k][sel] if k < R9['nst'].shape[0] else c[X.fi(int(round(mid / 5) * 5))][sy, sx]
            h = round((hs + dt.timedelta(hours=1) - ta).total_seconds() / 3600)
            y = amt[h][sel].astype(np.float32) if 0 <= h < amt.shape[0] else np.full(len(sid), np.nan, np.float32)
            dry = cov & (val < WET) & np.isfinite(nbm) & np.isfinite(y)
            n = int(dry.sum())
            rows.append(np.column_stack([np.full(n, k), nbm[dry], f[:, dry].T, up[dry], (y[dry] >= 0.01).astype(np.float32)]))
        # verified rate of a wet drawn step, by lead
        old = t9.STEPS; t9.STEPS = WLEADS
        try:
            ys = t9.truth_steps(t0.date(), t0, sid)
        finally:
            t9.STEPS = old
        wet = np.stack([(m[X.fi(s)][sy, sx] >= WET) & okst for s in WLEADS])
        g = np.isfinite(ys)
        rate = np.stack([(wet & g).sum(1), (wet & g & (ys == 1)).sum(1), (~wet & okst & g).sum(1), (~wet & okst & g & (ys == 1)).sum(1)], 1)
        np.savez_compressed(out, rows=np.concatenate(rows) if rows else np.zeros((0, 8), np.float32), rate=rate)
        return at, 'ok'
    except Exception as e:
        import traceback
        return at, f'FAIL {e} {traceback.format_exc()[-400:]}'


# ---- scoring -----------------------------------------------------------------------------------------------------------
def table(part):
    out = []
    for di, fn in enumerate(sorted(glob.glob(f'{OUT}/*.npz'))):
        d = dt.datetime.strptime(os.path.basename(fn)[:8], '%Y%m%d').date()
        if (part == 'dev') != (d in t3.DEV):
            continue
        r = np.load(fn)['rows']
        out.append(np.column_stack([np.full(len(r), d.toordinal()), r]))
    T = np.concatenate(out); _, T[:, 0] = np.unique(T[:, 0], return_inverse=True)
    return T


def design(T, radar=True):
    lp = t3.logit(T[:, 2]); f = T[:, 3:7]; up = T[:, 7:8]
    base = np.column_stack([lp, f, up]) if radar else lp[:, None]
    cols = []
    for k in HOURS:
        e = (T[:, 1] == k).astype(float)[:, None]
        cols += [e, base * e]
    return np.column_stack(cols)[:, 1:]                       # the first hour's indicator is the fit's own intercept


def score():
    Td, Th = table('dev'), table('held')
    w = t3.fit(design(Td), Td[:, 8]); w0 = t3.fit(design(Td, False), Td[:, 8])
    ph = t3.predict(w, design(Th)); p0 = t3.predict(w0, design(Th, False)); di = Th[:, 0].astype(int); y = Th[:, 8]
    res = {'coef': [round(float(x), 4) for x in w], 'coef_recal': [round(float(x), 4) for x in w0], 'rows_dev': int(len(Td)), 'rows_held': int(len(Th))}
    for k in HOURS:
        m = Th[:, 1] == k
        if not m.any():
            continue
        a, b, r = ph[m], Th[m, 2], p0[m]; clim = Td[Td[:, 1] == k, 8].mean()
        res[f'H+{k + 1}'] = {'rows': int(m.sum()), 'base_rate': round(float(y[m].mean()), 4), 'base_rate_dev': round(float(clim), 4),
                             'brier_fit': round(float(np.mean((a - y[m]) ** 2)), 5), 'brier_recal': round(float(np.mean((r - y[m]) ** 2)), 5),
                             'brier_nbm': round(float(np.mean((b - y[m]) ** 2)), 5), 'brier_clim': round(float(np.mean((clim - y[m]) ** 2)), 5),
                             'fit-nbm': t3.boot(di[m], a, b, y[m]), 'recal-nbm': t3.boot(di[m], r, b, y[m]), 'fit-recal': t3.boot(di[m], a, r, y[m]),
                             'cats_fit': t3.cats(a, y[m]), 'cats_nbm': t3.cats(b, y[m]),
                             'reliability_fit': t3.reliab(a, y[m]), 'reliability_nbm': t3.reliab(b, y[m])}
    for part in ('dev', 'held'):
        R = 0
        for fn in sorted(glob.glob(f'{OUT}/*.npz')):
            d = dt.datetime.strptime(os.path.basename(fn)[:8], '%Y%m%d').date()
            if (part == 'dev') == (d in t3.DEV):
                R = R + np.load(fn)['rate']
        res[f'verified_{part}'] = {int(L): [int(R[i, 0]), round(float(R[i, 1] / max(R[i, 0], 1)), 4), round(float(R[i, 3] / max(R[i, 2], 1)), 4)]
                                   for i, L in enumerate(WLEADS)}
    os.makedirs(t3.RES, exist_ok=True)
    json.dump(res, open(f'{t3.RES}/t3b.json', 'w'), indent=1)
    print(json.dumps({k: (v if not isinstance(v, dict) else {x: v[x] for x in v if not x.startswith('reliab')}) for k, v in res.items()
                      if not k.startswith('verified')}, indent=1))
    for part in ('dev', 'held'):
        print(part, 'verified rate of a wet drawn step (lead: wet steps, rate wet, rate when drawn dry):')
        print(' ', {L: v for L, v in res[f'verified_{part}'].items() if L % 30 == 0 or L == 125})


if __name__ == '__main__':
    if sys.argv[1] == 'sample':
        os.makedirs(OUT, exist_ok=True)
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        files = sorted(f for p in ('dev', 'held') for f in glob.glob(f'{FDIR}/{p}/*.npz') if not f.endswith('_o.npz') and 'tmp' not in f)
        if len(sys.argv) > 3:
            files = files[:int(sys.argv[3])]
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(sample, files)):
                print(i + 1, len(files), at, s, flush=True)
    elif sys.argv[1] == 'score':
        score()
