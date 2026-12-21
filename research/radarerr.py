"""The radar forecast's errors explained by a few inputs (REDESIGN section 0, the analyses before step 5; RESEARCH.md 46).

Data: the fields of the 252 reruns stored by t9f.py ($WW_DATA/t9/fields/dev and held: every 2 hours on the 8th and 22nd of May to November
2026, development, and the 15th, held out). They hold the learned estimate's frames from 120 to 300 minutes (the radar part carried on by
the same motion), the frame at issue time, the NBM 1-hour chance blended between hours, and the MRMS precipitation flag (the truth) every 30
minutes. Nothing before 120 minutes is stored on the grid.

For each run and each lead L in 120, 150, ..., 300 minutes, on the cells the radar and the NBM cover:
  a wet cell (the page's wet rule: the estimate's value 0.5 or more) verifies if the MRMS flag shows precipitation there at L (and, as a
  second reading, anywhere within 5 cells, about 15 km: right but misplaced). Its inputs:
    lead       L
    value      the estimate's value at the cell (0.5 to 1)
    area       the area of the wet echo the cell belongs to (8-connected cells, km2 with 3 km cells)
    edge       the distance from the cell to the echo's edge (km)
    meanv      the mean value over that echo
    speed      the motion speed of the echoes in the cell's 384 km square (km/h; phase correlation of the frame at issue with the frame at
               120 minutes, which is the same echoes moved)
    nbm        the NBM chance at the cell and time (percent)
    hour       local solar hour of the valid time; month
  a missed cell (the flag shows precipitation, the forecast is dry) gets the distance to the nearest forecast wet cell and the NBM chance:
  near a forecast echo it is an echo in the wrong place or one that grew; far from any, one that formed.
  Up to 4,000 wet and 2,000 missed cells are sampled per run and lead; the area of the wet forecast and of the flag are kept per run and
  lead (growth and decay of the whole field against the forecast, which moves the echoes without changing them).

Then: boosted trees on the development runs give each wet cell's chance of verifying from these inputs; scored on the held-out runs
against the rate by lead alone (what the page uses today, RESEARCH 35a) by the Brier score, with 95% intervals over dates; importance (log
loss when one input is shuffled) and the verified rate in bins of each input.

    python3 radarerr.py rows [N]   -> $WW_DATA/radarerr/rows.npz
    python3 radarerr.py score      -> results/radarerr.json
"""
import sys, os, glob, json, time, datetime as dt, concurrent.futures as cf
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get('WW_DATA', os.path.join(HERE, '..', 'data'))
FDIR = f'{DATA}/t9/fields'
OUT = f'{DATA}/radarerr'
RES = os.path.join(HERE, 'results')
LEADS = (120, 150, 180, 210, 240, 270, 300)
WET = 11                       # code of value 0.5 (1 + round(20 x value))
KM = 3.0                       # the regional grid's cell, about 3 km (t9.py: 41 cells are about 120 km)
TILE = 128
NEAR = 5
NW, NM = 4000, 2000
COLS = ['lead', 'value', 'area', 'edge', 'meanv', 'speed', 'nbm', 'hour', 'month']


def speeds(v0, v120, valid):
    """km/h of the echoes per 128-cell square (NaN where too little echo)"""
    a = np.where(valid & (v0 >= WET), v0, 0).astype(np.float32); b = np.where(valid & (v120 >= WET), v120, 0).astype(np.float32)
    ny, nx = a.shape; S = np.full((-(-ny // TILE), -(-nx // TILE)), np.nan, np.float32)
    win = cv2.createHanningWindow((3 * TILE, 3 * TILE), cv2.CV_32F)
    for r in range(S.shape[0]):
        for c in range(S.shape[1]):
            y0, x0 = max(0, (r - 1) * TILE), max(0, (c - 1) * TILE)
            pa, pb = a[y0:y0 + 3 * TILE, x0:x0 + 3 * TILE], b[y0:y0 + 3 * TILE, x0:x0 + 3 * TILE]
            if pa.shape != (3 * TILE, 3 * TILE) or (pa > WET).sum() < 100 or (pb > WET).sum() < 100:
                continue
            (dx, dy), resp = cv2.phaseCorrelate(pa, pb, win)
            if resp > 0.03:
                S[r, c] = np.hypot(dx, dy) * KM / 2.0          # cells in 120 minutes -> km/h
    return np.kron(S, np.ones((TILE, TILE), np.float32))[:ny, :nx]


def run_rows(fn):
    rng = np.random.default_rng(abs(hash(os.path.basename(fn))) % 2 ** 32)
    z = np.load(fn); iss = dt.datetime.strptime(str(z['issued'])[:16].replace('T', ' '), '%Y-%m-%d %H:%M')
    v, v0, c, o, valid = z['v'], z['v0'], z['c'], z['o'], z['valid']
    ny, nx = valid.shape
    sp = speeds(v0, v[0], valid)
    # longitude of each column for the local solar hour: the regional grid spans the contiguous US (t9.regional_latlon); approximated
    # linearly across the columns from 125 W to 66 W
    lon = np.linspace(-125, -66, nx)[None, :]
    W, M, A = [], [], []
    for k, L in enumerate(LEADS):
        F = v[(L - 120) // 5]; ob = o[k]; cov = valid & (F > 0) & (ob != 255)
        wet = (F >= WET) & cov; truth = (ob == 1) & cov
        n, lab, st, _ = cv2.connectedComponentsWithStats(wet.astype(np.uint8), connectivity=8)
        area = st[:, cv2.CC_STAT_AREA].astype(np.float32) * KM * KM
        sums = np.bincount(lab.ravel(), weights=F.ravel().astype(np.float64), minlength=n); meanv = ((sums / np.maximum(st[:, 4], 1)) - 1) / 20
        edge = cv2.distanceTransform(wet.astype(np.uint8), cv2.DIST_L2, 5) * KM
        near = cv2.dilate(truth.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * NEAR + 1, 2 * NEAR + 1))) > 0
        dwet = cv2.distanceTransform((~wet).astype(np.uint8), cv2.DIST_L2, 5) * KM
        nbm = c[(L - 120) // 5].astype(np.float32)
        when = iss + dt.timedelta(minutes=L)
        A.append([L, int(wet.sum()), int(truth.sum()), int((wet & truth).sum()), int(cov.sum())])
        yy, xx = np.nonzero(wet)
        if len(yy):
            s = rng.choice(len(yy), min(NW, len(yy)), replace=False); yy, xx = yy[s], xx[s]
            hr = (when.hour + when.minute / 60 + lon[0, xx] / 15) % 24
            W.append(np.column_stack([np.full(len(yy), L), (F[yy, xx] - 1) / 20, area[lab[yy, xx]], edge[yy, xx], meanv[lab[yy, xx]], sp[yy, xx],
                                      nbm[yy, xx], hr, np.full(len(yy), when.month), truth[yy, xx], near[yy, xx]]).astype(np.float32))
        yy, xx = np.nonzero(truth & ~wet)
        if len(yy):
            s = rng.choice(len(yy), min(NM, len(yy)), replace=False); yy, xx = yy[s], xx[s]
            M.append(np.column_stack([np.full(len(yy), L), dwet[yy, xx], nbm[yy, xx], sp[yy, xx]]).astype(np.float32))
    day = int(iss.strftime('%Y%m%d'))
    W = np.concatenate(W) if W else np.zeros((0, 11), np.float32); M = np.concatenate(M) if M else np.zeros((0, 4), np.float32)
    return day, W, M, np.array(A, np.int64)


def rows(nproc):
    files = sorted(f for part in ('dev', 'held') for f in glob.glob(f'{FDIR}/{part}/*.npz') if not f.endswith('_o.npz'))
    os.makedirs(OUT, exist_ok=True)
    Wd, Wr, Md, Mr, Ad, Ar = [], [], [], [], [], []
    t0 = time.time()
    with cf.ProcessPoolExecutor(nproc) as ex:
        for i, (day, W, M, A) in enumerate(ex.map(run_rows, files)):
            Wr.append(W); Wd.append(np.full(len(W), day)); Mr.append(M); Md.append(np.full(len(M), day)); Ar.append(A); Ad.append(np.full(len(A), day))
            if i % 20 == 0:
                print(i, len(files), f'{time.time() - t0:.0f} s', flush=True)
    np.savez_compressed(f'{OUT}/rows.npz', W=np.concatenate(Wr), Wday=np.concatenate(Wd), M=np.concatenate(Mr), Mday=np.concatenate(Md),
                        A=np.concatenate(Ar), Aday=np.concatenate(Ad), cols=np.array(COLS + ['hit', 'near']))
    print('rows', sum(len(w) for w in Wr), 'missed', sum(len(m) for m in Mr), f'{time.time() - t0:.0f} s')


def score():
    from sklearn.ensemble import HistGradientBoostingClassifier
    z = np.load(f'{OUT}/rows.npz'); W, day = z['W'], z['Wday']
    X, y, near = W[:, :len(COLS)], W[:, len(COLS)] > 0, W[:, len(COLS) + 1] > 0
    held = day % 100 == 15; dev = ~held
    out = {'wet_rows': int(len(W)), 'dev_dates': int(len(np.unique(day[dev]))), 'held_dates': int(len(np.unique(day[held])))}
    # the rate by lead alone (development), as the page counts a wet step today
    rate = {L: float(y[dev & (X[:, 0] == L)].mean()) for L in LEADS}
    base = np.array([rate[L] for L in X[:, 0]])
    m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, max_leaf_nodes=31, min_samples_leaf=500, random_state=0).fit(X[dev], y[dev])
    p = m.predict_proba(X)[:, 1]
    dates = np.unique(day[held])
    def brier(q, sel):
        return np.array([((q - y)[sel & (day == d)] ** 2).sum() for d in dates]), np.array([(sel & (day == d)).sum() for d in dates])
    rng = np.random.default_rng(0); ix = rng.integers(0, len(dates), (2000, len(dates)))
    res = {}
    for nm, sel in [('All', held)] + [(f'{L} min', held & (X[:, 0] == L)) for L in LEADS]:
        b0, n = brier(base, sel); b1, _ = brier(p, sel)
        d = (b1.sum() - b0.sum()) / n.sum(); bs = [(b1[i].sum() - b0[i].sum()) / n[i].sum() for i in ix]
        res[nm] = {'rows': int(n.sum()), 'verified': float(y[sel].mean()), 'within 15 km': float(near[sel].mean()), 'brier_lead': float(b0.sum() / n.sum()),
                   'brier_inputs': float(b1.sum() / n.sum()), 'diff': [float(d), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]}
        print(f"{nm:8s} rows {n.sum():7d} verified {y[sel].mean():.3f} (within 15 km {near[sel].mean():.3f}); Brier by lead {b0.sum() / n.sum():.4f}, "
              f"with the inputs {b1.sum() / n.sum():.4f}, diff {d:+.4f} [{np.percentile(bs, 2.5):+.4f}, {np.percentile(bs, 97.5):+.4f}]")
    out['scores'] = res
    # importance on the held-out rows
    H = np.nonzero(held)[0]; S = rng.choice(H, min(200000, len(H)), replace=False)
    def ll(Xs):
        q = np.clip(m.predict_proba(Xs)[:, 1], 1e-6, 1 - 1e-6); return -(y[S] * np.log(q) + (~y[S]) * np.log(1 - q)).mean()
    l0 = ll(X[S]); imp = {}
    for j, f in enumerate(COLS):
        r = []
        for _ in range(3):
            Xs = X[S].copy(); Xs[:, j] = Xs[rng.permutation(len(S)), j]; r.append(ll(Xs) - l0)
        imp[f] = float(np.mean(r))
    out['importance'] = dict(sorted(imp.items(), key=lambda kv: -kv[1]))
    print('importance (log loss rise):', {k: round(v, 4) for k, v in out['importance'].items()})
    # the verified rate in bins of each input (held-out rows)
    BINS = {'value': [0.5, 0.6, 0.7, 0.8, 0.9, 1.01], 'area': [0, 100, 1000, 10000, 50000, 1e9], 'edge': [0, 4, 10, 20, 40, 1e9],
            'meanv': [0.5, 0.6, 0.7, 0.8, 1.01], 'speed': [0, 15, 30, 45, 60, 1e9], 'nbm': [0, 10, 25, 50, 75, 101],
            'hour': [0, 6, 10, 14, 18, 22, 24]}
    tabs = {}
    for f, b in BINS.items():
        j = COLS.index(f); x = X[held, j]; yy = y[held]; t = []
        for lo, hi in zip(b[:-1], b[1:]):
            s = (x >= lo) & (x < hi); t.append([lo, hi, int(s.sum()), float(yy[s].mean()) if s.any() else None])
        if f == 'speed':
            s = np.isnan(x); t.append(['none', None, int(s.sum()), float(yy[s].mean()) if s.any() else None])
        tabs[f] = t
        print(f, ' '.join(f'[{lo},{hi}) n={n} {r:.3f}' if r is not None else f'[{lo},{hi}) n=0' for lo, hi, n, r in t))
    out['bins'] = tabs
    # the misses: distance to the nearest forecast wet cell
    M, md = z['M'], z['Mday']; mh = md % 100 == 15
    db = [0, 5, 15, 30, 60, 1e9]; t = []
    for lo, hi in zip(db[:-1], db[1:]):
        s = mh & (M[:, 1] >= lo) & (M[:, 1] < hi); t.append([lo, hi, float(s.sum() / mh.sum()), float(np.nanmean(M[s, 2])) if s.any() else None])
    out['misses_by_distance_km'] = t
    print('misses by distance to the forecast echo (km): share, mean NBM chance:', t)
    # growth and decay: the flag's area against the forecast's wet area, per run and lead
    A, ad = z['A'], z['Aday']; t = {}
    for L in LEADS:
        s = (A[:, 0] == L) & (A[:, 1] > 0)
        r = A[s, 2] / A[s, 1]; t[L] = [float(np.median(r)), float(np.percentile(r, 25)), float(np.percentile(r, 75)), float((A[s, 3] / A[s, 1]).mean())]
    out['area_ratio_by_lead'] = t
    print('flag area / forecast wet area by lead (median, quartiles), mean share of the forecast area that verifies:', t)
    os.makedirs(RES, exist_ok=True)
    json.dump(out, open(os.path.join(RES, 'radarerr.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    if sys.argv[1] == 'rows':
        rows(int(sys.argv[2]) if len(sys.argv) > 2 else 3)
    else:
        score()
