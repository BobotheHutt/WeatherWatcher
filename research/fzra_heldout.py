"""Held-out test of a learned freezing rain and sleet call (RESEARCH.md section 22): given that a station reports precipitation, is it
freezing rain or drizzle, or ice pellets ("icing")?

Rows: station-hours whose report nearest HH:54 (within 10 minutes) has precipitation of a known type (premise_report.parse_wx), on the
dates of fzra_data.py. The development and held-out dates are fixed there before any fitting (whole storms held out).
Inputs (all available live at HH:54): the HRRR run started an hour earlier, forecast hour 1, at the station's nearest grid point: precipitation
rate, the four precipitation categories, cloud, composite reflectivity, temperature at 2 m, at the surface and at 1000, 925, 850 and 700 mb,
2 m dew point, percent of frozen precipitation, freezing rain amount, heights of the lowest and highest freezing levels, surface pressure;
derived: the warmest temperature aloft (levels at least 10 hPa above the ground), the difference of the two freezing-level heights; the
other stations' reports of the hour before (within 100 km: shares reporting icing, snow, rain); longitude and latitude.
No radar input: the radar does not separate freezing rain from rain.
Baselines: HRRR categories (freezing rain or ice pellets category set); HRRR freezing rain amount above zero; a profile rule (warmest
temperature aloft above 1 C and 2 m temperature at or below 0 C); the live site (never calls icing).
Threshold of the learned call: chosen on the development dates, out of fold over two halves of the storms and dates (maximum CSI).
    python3 fzra_heldout.py [--json OUT]
"""
import os, sys, csv, gzip, json, time, datetime as dt
import numpy as np
from scipy.spatial import cKDTree
from sklearn.ensemble import HistGradientBoostingClassifier
import premise_report as PR
import premise_precip as PP
import premise_p3 as P3
import fzra_data as FD

ICE = ('freezing', 'ice pellets')


def table():
    J = json.load(open(FD.D + '/dates.json'))
    ids, S, _ = PP.load_st(); idx = {s: i for i, s in enumerate(ids)}
    rows, hr = [], []
    for day in J['dates']:
        mf, hf = f'{PP.D}/metar/{day}.csv.gz', f'{FD.D}/hrrr/{day}.npz'
        if not (os.path.exists(mf) and os.path.exists(hf)):
            continue
        H = dict(np.load(hf))
        d0 = dt.datetime.strptime(day, '%Y%m%d').replace(tzinfo=dt.timezone.utc).timestamp()
        best = {}
        with gzip.open(mf, 'rt') as f:
            for r in csv.DictReader(f):
                s = r['station']
                if s not in idx or not r.get('valid'):
                    continue
                t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M').replace(tzinfo=dt.timezone.utc).timestamp()
                hh = int((t - d0 - 54 * 60 + 1800) // 3600); tgt = d0 + hh * 3600 + 54 * 60
                if 0 <= hh < 24 and abs(t - tgt) <= 600:
                    k = (s, hh)
                    if k not in best or abs(t - tgt) < best[k][0]:
                        best[k] = (abs(t - tgt), r.get('wxcodes'))
        for (s, hh), (_, wx) in best.items():
            p, ty, _ = PR.parse_wx(wx)
            rows.append((day, s, hh, p, ty)); hr.append([H[k][hh, idx[s]] for k in FD.WANT])
    X = {c: np.array([r[i] for r in rows]) for i, c in enumerate(('day', 'sid', 'hour', 'precip', 'type'))}
    Hh = np.array(hr, np.float32)
    for j, k in enumerate(FD.WANT):
        X['h_' + k] = Hh[:, j]
    X['lat'] = np.array([S[s]['lat'] for s in X['sid']], np.float32); X['lon'] = np.array([S[s]['lon'] for s in X['sid']], np.float32)
    return X, J


def derived(X):
    ps = X['h_psfc'] / 100.0
    lev = [(1000, X['h_t1000']), (925, X['h_t925']), (850, X['h_t850']), (700, X['h_t700'])]
    warm = np.full(len(ps), -99.0, np.float32)
    for p, t in lev:
        warm = np.where(p <= ps - 10, np.fmax(warm, t - 273.15), warm)
    X['warm_aloft'] = np.where(warm > -99, warm, np.nan).astype(np.float32)
    X['frz_depth'] = (X['h_hgtfrz'] - X['h_hgt0c']).astype(np.float32)


def neighbors(X):
    """shares of the other stations within 100 km reporting icing, snow and rain, in the hour before (NaN without stations)"""
    S = json.load(open(PR.D + '/stations.json'))['stations']
    xyz = lambda la, lo: np.column_stack([np.cos(np.radians(la)) * np.cos(np.radians(lo)), np.cos(np.radians(la)) * np.sin(np.radians(lo)), np.sin(np.radians(la))]) * 6371.0
    n = len(X['day']); cur = {k: np.full(n, np.nan, np.float32) for k in ('nb_ice', 'nb_snow', 'nb_rain')}
    p = X['precip'].astype(bool); ice = p & np.isin(X['type'], ICE); sn = p & (X['type'] == 'snow'); ra = p & np.isin(X['type'], ('rain', 'drizzle'))
    key = np.char.add(X['day'].astype(str), X['hour'].astype(str))
    order = np.argsort(key, kind='stable'); ks = key[order]
    cuts = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1], True])
    for a, b in zip(cuts[:-1], cuts[1:]):
        rows = order[a:b]; c = xyz(X['lat'][rows], X['lon'][rows]); T = cKDTree(c)
        M = T.sparse_distance_matrix(T, 100.0, output_type='coo_matrix'); keep = M.row != M.col
        i, j = M.row[keep], M.col[keep]; cnt = np.bincount(i, minlength=len(rows))
        for k, m in (('nb_ice', ice), ('nb_snow', sn), ('nb_rain', ra)):
            cur[k][rows] = np.where(cnt > 0, np.bincount(i, weights=m[rows][j].astype(float), minlength=len(rows)) / np.maximum(cnt, 1), np.nan)
    pos = {(d, h, s): r for r, (d, h, s) in enumerate(zip(X['day'], X['hour'].astype(int), X['sid']))}
    src = np.array([pos.get((d, h - 1, s), -1) for d, h, s in zip(X['day'], X['hour'].astype(int), X['sid'])])
    for k, v in cur.items():
        o = np.full(n, np.nan, np.float32); ok = src >= 0; o[ok] = v[src[ok]]; X[k] = o


def model():
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=50, l2_regularization=1.0,
                                          random_state=0)


def main():
    t0 = time.time()
    X, J = table(); derived(X); neighbors(X)
    feats = ['h_' + k for k in FD.WANT] + ['warm_aloft', 'frz_depth', 'nb_ice', 'nb_snow', 'nb_rain', 'lon', 'lat']
    F = np.column_stack([X[k].astype(np.float32) for k in feats])
    rows = X['precip'].astype(bool) & np.isin(X['type'], ('rain', 'drizzle', 'snow', 'mixed', 'freezing', 'ice pellets'))
    y = np.isin(X['type'], ICE); day = X['day']
    held = np.isin(day, J['held']); dev, H = rows & ~held, rows & held
    print(f'{rows.sum()} station-hours with typed precipitation on {len(np.unique(day[rows]))} dates; icing: {(y & dev).sum()} of {dev.sum()} '
          f'development, {(y & H).sum()} of {H.sum()} held out ({time.time() - t0:.0f} s)\n', flush=True)
    # threshold out of fold over two halves of the development dates (whole storms in one half)
    storm = {d: i for i, s in enumerate(J['storms']) for d in s}
    grp = np.array([storm.get(d, 1000 + int(d[4:6]) * 40 + int(d[6:8])) for d in day])
    ug = np.unique(grp[dev]); half = dict(zip(ug, np.arange(len(ug)) % 2)); hv = np.array([half.get(g, -1) for g in grp])
    oof = np.full(len(y), np.nan)
    for h in (0, 1):
        tr, te = dev & (hv != h), dev & (hv == h)
        oof[te] = model().fit(F[tr], y[tr]).predict_proba(F[te])[:, 1]
    ths = np.linspace(0.05, 0.8, 31)
    cs = [(y[dev] & (oof[dev] >= t)).sum() / max((y[dev] | (oof[dev] >= t)).sum(), 1) for t in ths]
    th = float(ths[int(np.argmax(cs))])
    pr = np.full(len(y), np.nan); pr[H] = model().fit(F[dev], y[dev]).predict_proba(F[H])[:, 1]
    learned = pr >= th
    rules = {'Live site (never icing)': np.zeros(len(y), bool),
             'HRRR categories (freezing rain or ice pellets)': (X['h_cfrzr'] > 0) | (X['h_cicep'] > 0),
             'HRRR freezing rain amount > 0': X['h_frzr'] > 0,
             'Profile rule (warm aloft > 1 C, 2 m <= 0 C)': (X['warm_aloft'] > 1) & (X['h_t2m'] <= 273.15),
             f'Learned (threshold {th:.2f})': learned}
    out = {'n': int(rows.sum()), 'threshold': th, 'features': feats}
    ice_days = set(J['new'])
    for nm, g in (('All held-out dates', H), ('Held-out ice storm dates', H & np.isin(day, list(ice_days))),
                  ('Held-out, 2 m temperature -3 to +3 C', H & (np.abs(X['h_t2m'] - 273.15) <= 3))):
        print(f'{nm}: {g.sum()} station-hours, {(y & g).sum()} icing')
        print('| Rule | CSI | POD | FAR | Bias |'); print('|---|---|---|---|---|'); out[nm] = {}
        for k, d in rules.items():
            s = P3.scores(day[g], y[g], d[g]); out[nm][k] = s
            print(f"| {k} | {PR.fmt(s['csi'])} | {PR.fmt(s['pod'])} | {PR.fmt(s['far'])} | {s['bias']:.2f} |")
        lk = f'Learned (threshold {th:.2f})'
        for b in ('HRRR categories (freezing rain or ice pellets)', 'HRRR freezing rain amount > 0', 'Profile rule (warm aloft > 1 C, 2 m <= 0 C)'):
            v = P3.diff_boot(day[g], y[g], learned[g], rules[b][g]); out[nm][f'Learned minus {b}'] = v
            print(f'CSI, learned minus {b}: {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]')
        print(flush=True)
    out['seconds'] = round(time.time() - t0); print(f"{out['seconds']} s")
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
