"""Held-out test of a learned precipitation type (RESEARCH.md section 21): given that a station reports precipitation, is it rain, snow or a
wintry mix (freezing rain or drizzle, ice pellets, rain and snow together)?

Rows: station-hours whose report has precipitation of a known type (premise_report.parse_wx; drizzle counts as rain, "UP" is left out).
Trained on the development dates (the 8th, 11th, 19th and 22nd), scored on the held-out dates (the 15th).
Inputs: those of the learned precipitation estimate (present_heldout.py: radar, MRMS flag and snow, other stations' reports of the hour
before, place, HRRR; no MRMS wet-bulb), plus the other stations' reported types of the hour before (shares reporting rain and a wintry mix
within 100 km).

Baselines (each gives rain, snow or mix at every row):
  live map      the map's rule since 2026-12-13: snow where the MRMS flag marks snow within 2 cells and the flag marks precipitation at the
                cell; otherwise the HRRR snow category; everything else rain (no mix class)
  MRMS flag     snow where the flag at the cell is 3, rain where it marks other precipitation; HRRR categories where it marks none
  HRRR          the categories of the run started an hour earlier: freezing rain or ice pellets, or snow with rain -> mix; snow -> snow;
                rain -> rain; none -> snow at or below 0 C 2 m temperature, otherwise rain
Scores: share of rows typed correctly, Heidke skill score, and per class CSI, POD, FAR and bias. Intervals: 95% bootstrap over dates.
    WW_DATES=<file with development and held-out dates> python3 ptype_heldout.py [--json OUT]
"""
import sys, json, time
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import premise_report as PR
import premise_p3 as P3
import present_heldout as PH

CL = ('rain', 'snow', 'mix')
TY = {'rain': 0, 'drizzle': 0, 'snow': 1, 'mixed': 2, 'freezing': 2, 'ice pellets': 2}


def nb_types(X, st):
    """per station-hour: shares of the other stations within 100 km reporting rain and a wintry mix, in the hour before"""
    ids = sorted(st); pos = {s: i for i, s in enumerate(ids)}
    lat = np.radians([st[s]['lat'] for s in ids]); lon = np.radians([st[s]['lon'] for s in ids])
    a = np.sin((lat[:, None] - lat[None]) / 2) ** 2 + np.cos(lat[:, None]) * np.cos(lat[None]) * np.sin((lon[:, None] - lon[None]) / 2) ** 2
    Dk = (2 * 6371 * np.arcsin(np.sqrt(a))).astype(np.float32); np.fill_diagonal(Dk, np.inf)
    n = len(X['day']); cur = {k: np.full(n, np.nan, np.float32) for k in ('nb_r100', 'nb_m100')}
    t = np.array([TY.get(x, -1) for x in X['type']]); p = X['precip'].astype(bool)
    key = np.char.add(X['day'].astype(str), X['hour'].astype(str))
    for k in np.unique(key):
        rows = np.where(key == k)[0]; si = np.array([pos[s] for s in X['sid'][rows]])
        w = Dk[np.ix_(si, si)] < 100; c = w.sum(1)
        for nm, cls in (('nb_r100', 0), ('nb_m100', 2)):
            m = p[rows] & (t[rows] == cls)
            cur[nm][rows] = np.where(c > 0, (w & m[None]).sum(1) / np.maximum(c, 1), np.nan)
    # the hour before, per station
    idx = {(d, h, s): i for i, (d, h, s) in enumerate(zip(X['day'], X['hour'].astype(int), X['sid']))}
    src = np.array([idx.get((d, h - 1, s), -1) for d, h, s in zip(X['day'], X['hour'].astype(int), X['sid'])])
    out = {}
    for k, v in cur.items():
        o = np.full(n, np.nan, np.float32); ok = src >= 0; o[ok] = v[src[ok]]; out[k] = o
    return out


def hrrr_type(X):
    fz = (X['h_cfrzr'] > 0) | (X['h_cicep'] > 0); sn = X['h_csnow'] > 0; ra = X['h_crain'] > 0
    cold = X['h_t2m'] <= 273.15
    return np.where(fz | (sn & ra), 2, np.where(sn, 1, np.where(ra, 0, np.where(cold, 1, 0))))


def model():
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0,
                                          random_state=0)


def boot_share(day, ok, n=1000, seed=0):
    return PR.boot(day, ok, np.ones(len(ok), bool), n, seed)


def diff_acc(day, y, a, b, n=1000, seed=1):
    days = np.unique(day); rng = np.random.default_rng(seed)
    A = np.array([[(a == y)[day == d].sum(), (b == y)[day == d].sum(), (day == d).sum()] for d in days], float)
    v = (A[:, 0].sum() - A[:, 1].sum()) / A[:, 2].sum(); s = []
    for _ in range(n):
        k = rng.integers(0, len(days), len(days)); s.append((A[k, 0].sum() - A[k, 1].sum()) / A[k, 2].sum())
    return v, np.percentile(s, 2.5), np.percentile(s, 97.5)


def heidke(y, d, k=3):
    C = np.array([[((y == i) & (d == j)).sum() for j in range(k)] for i in range(k)], float); N = C.sum()
    pc = np.trace(C) / N; pe = (C.sum(0) * C.sum(1)).sum() / N ** 2
    return (pc - pe) / (1 - pe)


def main():
    t0 = time.time()
    X, feats, F = P3.dataset(True, False)
    keep = [i for i, f in enumerate(feats) if f != 'wbt']; feats = [feats[i] for i in keep]; F = F[:, keep]
    F[:, feats.index('beam')] = PH.station_beam(X)
    old = PH.hour_old(X)
    for k in PH.NB:
        F[:, feats.index(k)] = old[k]
    st = json.load(open(PR.D + '/stations.json'))['stations']
    nt = nb_types(X, st)
    F = np.column_stack([F] + [nt[k] for k in ('nb_r100', 'nb_m100')]); feats += ['nb_r100', 'nb_m100']
    y = np.array([TY.get(x, -1) for x in X['type']]); rows = X['precip'].astype(bool) & (y >= 0)
    day = X['day']; held = np.array([d[6:8] == '15' for d in day])
    dev, H = rows & ~held, rows & held
    print(f'{rows.sum()} station-hours with typed precipitation ({dev.sum()} development, {H.sum()} held out); '
          f'held out by type: ' + ', '.join(f'{c} {(y[H] == i).sum()}' for i, c in enumerate(CL)) + '\n', flush=True)
    m = model().fit(F[dev], y[dev])
    pr = np.full((len(y), 3), np.nan); pr[H] = m.predict_proba(F[H])
    learned = np.full(len(y), -1); learned[H] = np.argmax(pr[H], 1)
    hr = hrrr_type(X)
    flagged = X['flag'] > 0
    live = np.where(flagged, (X['fsnow'] > 0).astype(int), (X['h_csnow'] > 0).astype(int))
    flag = np.where(flagged, (X['flag'] == 3).astype(int), hr)
    rules = {'Live map rule': live, 'MRMS flag, then HRRR': flag, 'HRRR categories': hr, 'Learned': learned}
    west = X['lon'] < -105
    summer = np.array([d[4:6] in ('05', '06', '07', '08', '09', '10') for d in day])
    out = {'n': int(rows.sum()), 'n_held': int(H.sum()), 'features': feats}
    for nm, g in (('All held-out', H), ('Winter held-out dates (Dec to Mar)', H & ~summer), ('West', H & west),
                  ('Light precipitation', H & (X['inten'] == 1)), ('No radar flag at the cell', H & ~flagged)):
        if g.sum() < 50:
            continue
        print(f'{nm} ({g.sum()} station-hours):')
        print('| Rule | Correct | Heidke | Snow CSI | Snow POD | Snow FAR | Snow bias | Mix CSI | Mix POD | Mix FAR | Rain CSI |')
        print('|---|---|---|---|---|---|---|---|---|---|---|')
        out[nm] = {}
        for k, d in rules.items():
            r = {'correct': boot_share(day[g], (d == y)[g]), 'heidke': heidke(y[g], d[g])}
            for i, c in enumerate(CL):
                yy, dd = (y == i)[g], (d == i)[g]
                r[c] = P3.scores(day[g], yy, dd)
            out[nm][k] = r
            print(f"| {k} | {PR.fmt(r['correct'])} | {r['heidke']:.2f} | {PR.fmt(r['snow']['csi'])} | {PR.fmt(r['snow']['pod'])} | "
                  f"{PR.fmt(r['snow']['far'])} | {r['snow']['bias']:.2f} | {PR.fmt(r['mix']['csi'])} | {PR.fmt(r['mix']['pod'])} | "
                  f"{PR.fmt(r['mix']['far'])} | {PR.fmt(r['rain']['csi'])} |")
        for b in ('Live map rule', 'MRMS flag, then HRRR', 'HRRR categories'):
            v = diff_acc(day[g], y[g], learned[g], rules[b][g]); out[nm][f'Learned minus {b}, correct'] = v
            s = P3.diff_boot(day[g], (y == 1)[g], (learned == 1)[g], (rules[b] == 1)[g]); out[nm][f'Learned minus {b}, snow CSI'] = s
            print(f'Learned minus {b}: correct {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}], snow CSI {s[0]:+.3f} [{s[1]:+.3f}, {s[2]:+.3f}]')
        print(flush=True)
    out['seconds'] = round(time.time() - t0)
    print(f'{out["seconds"]} s')
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
