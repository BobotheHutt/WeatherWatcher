#!/usr/bin/env python3
"""Train the next-12-hours correction from the hourly archive (weekly).

    python pipeline/train.py ARCHIVE_DIR OUT_DIR --stations FILE [--days 60] [--min-days 14]

ARCHIVE_DIR holds the station tables written by hourly.py (archive/YYYY/mm/dd/HH.npz). Every hour T with model values and observations at T gives
training rows for each lead L whose hour T+L also has observations: target = observation at T+L minus the NBM's forecast for T+L. Predictors as in
corrlib.py, with each station's own error left out of the fields around it (the station plays a place between stations). Only the newest --days
days are used: training on the current NBM version matters more than the number of days (docs/RESEARCH.md section 9).

Writes OUT_DIR/{temp,dpt,wind}.joblib and OUT_DIR/meta.json (training period, hours covered, rows, library versions). Exits with 1 and writes
nothing if fewer than --min-days days are available.
"""
import sys, os, glob, json, argparse, datetime as dt
import numpy as np, joblib, sklearn
from sklearn.ensemble import HistGradientBoostingRegressor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C

PARAMS = dict(max_iter=300, learning_rate=0.08, max_leaf_nodes=63, min_samples_leaf=200, l2_regularization=1.0, random_state=0)   # as in research


def load(archive, days):
    A = {}
    for f in glob.glob(os.path.join(archive, '**', '*.npz'), recursive=True):
        z = np.load(f)
        A[dt.datetime.strptime(str(z['issue']), '%Y%m%d%H')] = {k: z[k] for k in z.files}
    if not A:
        return A
    last = max(A)
    return {t: v for t, v in A.items() if t > last - dt.timedelta(days=days)}


def table(A, var, slat, slon):
    X, Y = [], []
    for T, z in sorted(A.items()):
        if z[f'nbm_{var}'].size == 0:
            continue
        N, H, TC, o0 = z[f'nbm_{var}'], z[f'hrrr_{var}'], z['tcdc'], z[f'obs_{var}']
        en, eh = C.current_errors(var, o0, N[0], H[0])
        if np.isfinite(en).sum() < 100:
            continue
        f50n, d50 = C.field(slat, slon, en, 50, slat, slon, loo=True)
        f150n, _ = C.field(slat, slon, en, 150, slat, slon, loo=True)
        f50h, _ = C.field(slat, slon, eh, 50, slat, slon, loo=True)
        for L in C.LEADS[1:]:
            zl = A.get(T + dt.timedelta(hours=L))
            if zl is None:
                continue
            y = zl[f'obs_{var}'] - N[L]
            ok = np.isfinite(y) & (np.abs(y) <= C.QC[var]) & np.isfinite(H[L]) & np.isfinite(TC[L])   # a lead left out by hourly.py is NaN
            if ok.any():
                X.append(C.predictors(f50n, f150n, f50h, d50, N, H, TC, T.hour, L)[ok]); Y.append(y[ok].astype(np.float32))
    return (np.concatenate(X), np.concatenate(Y)) if X else (None, None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('archive'); ap.add_argument('out'); ap.add_argument('--stations', required=True)
    ap.add_argument('--days', type=int, default=60); ap.add_argument('--min-days', type=int, default=14)
    a = ap.parse_args()
    st = json.load(open(a.stations))
    slat = np.array([s['lat'] for s in st]); slon = np.array([s['lon'] for s in st])
    A = load(a.archive, a.days)
    with_models = sorted(t for t, z in A.items() if z['nbm_temp'].size)
    ndays = len({t.date() for t in with_models})
    print('archive hours', len(A), 'with model values', len(with_models), 'days', ndays, flush=True)
    if ndays < a.min_days:
        print('not enough days to train; the current model stays'); sys.exit(0)
    os.makedirs(a.out, exist_ok=True)
    rows = {}
    for v in C.VARS:
        X, y = table(A, v, slat, slon)
        g = HistGradientBoostingRegressor(**PARAMS).fit(X, y)
        joblib.dump(g, os.path.join(a.out, f'{v}.joblib'), compress=3)
        rows[v] = int(len(y)); print(v, 'rows', len(y), flush=True)
    meta = {'trained': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
            'period': [with_models[0].strftime('%Y-%m-%dT%H'), with_models[-1].strftime('%Y-%m-%dT%H')], 'days': ndays,
            'hours': sorted({t.hour for t in with_models}), 'rows': rows, 'features': C.FEATURES, 'params': PARAMS,
            'sklearn': sklearn.__version__, 'numpy': np.__version__}
    json.dump(meta, open(os.path.join(a.out, 'meta.json'), 'w'), indent=1)
    print(json.dumps(meta), flush=True)


if __name__ == '__main__':
    main()
