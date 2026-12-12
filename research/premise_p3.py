"""Premise test P3 (docs/SYSTEM.md Part 9; RESEARCH.md section 16): does a learned estimate of "is it precipitating here now" beat radar
thresholds at stations it has never seen, on dates it has never seen?

Station-hours as in premise_report.py (winter development dates). Label: the station reports precipitation (present weather).
Inputs (all available live every 2 minutes; the station's own report is never an input):
  radar      composite at the point (max within 2 cells), within 10 cells, at the cell; MRMS precipitation rate (cell, within 2 cells);
             precipitation flag; snow within 2 cells; radar quality index; beam height
  model      MRMS model surface wet-bulb temperature (from the RAP/HRRR)
  neighbors  the other stations' reports this hour: share reporting precipitation within 50 and 100 km, share reporting snow within 100 km,
             distance to the nearest station reporting precipitation (capped at 300 km), number of stations within 100 km
  place      longitude, latitude
  HRRR       (unless --no-hrrr) the run started an hour earlier, forecast hour 1 (premise_hrrr.py): precipitation rate, categorical snow,
             rain, freezing rain, ice pellets, total cloud, composite reflectivity, 2 m temperature
  extra      (with --extra; premise_extra.py) radar-only 15-minute precipitation ending at H:45 and H:30, GOES cloud probability and phase
Scoring: 5 station groups x 2 date groups. Each (station group, date group) is predicted by a model trained on the other stations and the
other dates only. The decision threshold is chosen on the training part (maximum CSI). Baselines: the page's rule (composite >= 20 dBZ at the
point), the best fixed rules of P2. Intervals: 95% bootstrap over dates.
    python3 premise_p3.py [--json OUT]
"""
import os, sys, json, time, math
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import premise_report as PR


def neighbors(X, st):
    """per station-hour: neighbor report features from the other stations in the same date and hour"""
    ids = sorted(st)
    pos = {s: i for i, s in enumerate(ids)}
    lat = np.radians([st[s]['lat'] for s in ids]); lon = np.radians([st[s]['lon'] for s in ids])
    # pairwise distance (km), stations x stations
    a = np.sin((lat[:, None] - lat[None]) / 2) ** 2 + np.cos(lat[:, None]) * np.cos(lat[None]) * np.sin((lon[:, None] - lon[None]) / 2) ** 2
    Dk = (2 * 6371 * np.arcsin(np.sqrt(a))).astype(np.float32)
    np.fill_diagonal(Dk, np.inf)
    n = len(X['day'])
    out = {k: np.full(n, np.nan, np.float32) for k in ('nb_p50', 'nb_p100', 'nb_s100', 'nb_dist', 'nb_n100')}
    key = np.char.add(X['day'].astype(str), X['hour'].astype(str))
    for k in np.unique(key):
        rows = np.where(key == k)[0]
        si = np.array([pos[s] for s in X['sid'][rows]])
        p = X['precip'][rows].astype(bool); sn = p & (X['type'][rows] == 'snow')
        d = Dk[np.ix_(si, si)]
        w50, w100 = d < 50, d < 100
        c50, c100 = w50.sum(1), w100.sum(1)
        out['nb_p50'][rows] = np.where(c50 > 0, (w50 & p[None]).sum(1) / np.maximum(c50, 1), np.nan)
        out['nb_p100'][rows] = np.where(c100 > 0, (w100 & p[None]).sum(1) / np.maximum(c100, 1), np.nan)
        out['nb_s100'][rows] = np.where(c100 > 0, (w100 & sn[None]).sum(1) / np.maximum(c100, 1), np.nan)
        dp = np.where(p[None], d, np.inf).min(1)
        out['nb_dist'][rows] = np.minimum(dp, 300)
        out['nb_n100'][rows] = c100
    return out


def scores(day, y, d):
    tp, fp, fn = y & d, ~y & d, y & ~d
    return {'csi': PR.boot(day, tp, tp | fp | fn), 'pod': PR.boot(day, tp, y), 'far': PR.boot(day, fp, d), 'bias': (d.sum() / max(y.sum(), 1))}


def diff_boot(day, y, d1, d2, n=1000, seed=1):
    """CSI(d1) - CSI(d2), 95% interval over dates"""
    days = np.unique(day); rng = np.random.default_rng(seed)
    def parts(d):
        return np.array([[(y & d)[day == x].sum(), ((y | d))[day == x].sum()] for x in days], float)
    A, B = parts(d1), parts(d2)
    v = A[:, 0].sum() / A[:, 1].sum() - B[:, 0].sum() / B[:, 1].sum(); s = []
    for _ in range(n):
        k = rng.integers(0, len(days), len(days))
        s.append(A[k, 0].sum() / A[k, 1].sum() - B[k, 0].sum() / B[k, 1].sum())
    return v, np.percentile(s, 2.5), np.percentile(s, 97.5)


def dataset(hrrr=True, extra=False):
    """station-hour table with every input; -> (X, feats, F)"""
    X = PR.build()
    j = json.load(open(PR.D + '/stations.json')); st = j['stations']
    X.update(neighbors(X, st))
    hk = ('prate', 'csnow', 'crain', 'cfrzr', 'cicep', 'tcdc', 'refc', 't2m')
    for k in hk:
        X['h_' + k] = np.full(len(X['day']), np.nan, np.float32)
    for d in np.unique(X['day']):
        fn = f'{PR.D}/hrrr/{d}.npz'
        if not os.path.exists(fn):
            continue
        Hh = dict(np.load(fn)); pos = {s: i for i, s in enumerate(Hh['ids'])}
        rows = np.where(X['day'] == d)[0]
        si = np.array([pos[s] for s in X['sid'][rows]]); hr = X['hour'][rows].astype(int)
        for k in hk:
            X['h_' + k][rows] = Hh[k][hr, si]
    ek = ('q45', 'q45max', 'q30', 'q30max', 'cprob', 'phase')
    if extra:
        for k in ek:
            X['x_' + k] = np.full(len(X['day']), np.nan, np.float32)
        for d in np.unique(X['day']):
            fn = f'{PR.D}/extra/{d}.npz'
            if not os.path.exists(fn):
                continue
            E = dict(np.load(fn)); pos = {s: i for i, s in enumerate(E['ids'])}
            rows = np.where(X['day'] == d)[0]
            si = np.array([pos[s] for s in X['sid'][rows]]); hr = X['hour'][rows].astype(int)
            for k in ek:
                X['x_' + k][rows] = E[k][hr, si]
    cov = ~np.isnan(X['zat'])
    X = {k: v[cov] for k, v in X.items()}
    X['lat'] = np.array([st[s]['lat'] for s in X['sid']])
    feats = ['zat', 'znear', 'zpt', 'rate', 'ratemax', 'flag', 'fsnow', 'rqi', 'beam', 'wbt', 'nb_p50', 'nb_p100', 'nb_s100', 'nb_dist', 'nb_n100', 'lon', 'lat']
    if hrrr:
        feats += ['h_' + k for k in hk]
    if extra:
        feats += ['x_' + k for k in ek]
    F = np.column_stack([X[f].astype(np.float32) for f in feats])
    return X, feats, F


def main():
    t0 = time.time()
    X, feats, F = dataset('--no-hrrr' not in sys.argv, '--extra' in sys.argv)
    y = X['precip'].astype(bool); day = X['day']
    sids = np.unique(X['sid']); rng = np.random.default_rng(42)
    sg = dict(zip(sids, rng.integers(0, 5, len(sids))))
    gst = np.array([sg[s] for s in X['sid']])
    days = np.unique(day); dg = dict(zip(days, np.arange(len(days)) % 2))
    gd = np.array([dg[d] for d in day])
    prob = np.full(len(y), np.nan)
    for g in range(5):
        for h in range(2):
            te = (gst == g) & (gd == h); tr = (gst != g) & (gd != h)
            m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0)
            m.fit(F[tr], y[tr])
            ptr = m.predict_proba(F[tr])[:, 1]
            ths = np.linspace(0.1, 0.7, 25)
            csi = [((y[tr] & (ptr >= t)).sum()) / max(((y[tr] | (ptr >= t))).sum(), 1) for t in ths]
            th = ths[int(np.argmax(csi))]
            prob[te] = m.predict_proba(F[te])[:, 1] - th + 0.5      # shift so that 0.5 is the chosen threshold
            print(f'fold {g},{h}: threshold {th:.2f}', flush=True)
    learned = prob >= 0.5
    west = X['lon'] < -105
    snow = y & (X['type'] == 'snow')
    rules = {'Page rule: composite >= 20 dBZ at the point': X['zat'] >= 20, 'Composite >= 5 dBZ': X['zat'] >= 5,
             'MRMS flag shows precipitation': X['flag'] > 0, 'Learned estimate': learned}
    out = {'n': int(len(y)), 'reports': int(y.sum()), 'features': feats}
    print(f'\n{len(y)} station-hours, {y.sum()} with precipitation reported, {len(days)} dates\n')
    for nm_g, g in (('All', np.ones_like(y)), ('West of 105 W', west), ('Snow reported or no precipitation', ~(y & ~snow)),
                    ('West, snow reported or none', west & ~(y & ~snow))):
        print(f'{nm_g}:')
        print('| Rule | CSI | POD | FAR | Bias |'); print('|---|---|---|---|---|')
        out[nm_g] = {}
        for nm, d in rules.items():
            s = scores(day[g], y[g], d[g]); out[nm_g][nm] = s
            print(f"| {nm} | {PR.fmt(s['csi'])} | {PR.fmt(s['pod'])} | {PR.fmt(s['far'])} | {s['bias']:.2f} |")
        for nm in list(rules)[:3]:
            v = diff_boot(day[g], y[g], learned[g], rules[nm][g])
            out[nm_g]['learned_minus_' + nm] = v
            print(f'CSI, learned minus "{nm}": {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]')
        print()
    # Brier score of the probability (after the threshold shift it is not calibrated exactly; reported for reference)
    out['seconds'] = round(time.time() - t0)
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
