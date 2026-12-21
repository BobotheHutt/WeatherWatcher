"""What the learned precipitation estimate learned: does it need latitude and longitude, and can a short formula replace it? (RESEARCH.md 44)

The learned precipitation estimate (section 20, pipeline/present.py) is one set of boosted trees applied to every cell; its inputs are the
radar, MRMS, beam height, the neighbor reports of the hour before, the HRRR's fields, and the cell's longitude and latitude. Position is the
only input through which it can learn something per place. Candidates, each fitted on the development dates only, its threshold chosen
out of fold on two halves of them (as section 20):
  live        the live model's inputs and settings (section 20)
  noposition  the same without longitude and latitude
  tree3       one decision tree three levels deep (at most 8 rules), without position
  formula     a logistic equation on at most 5 inputs (and a missing-report indicator), chosen by forward selection on the development
              dates out of fold, without position
Scored on the held-out dates (the 15th): CSI, POD, FAR, bias, with 95% intervals over dates (2,000 resamples) for each difference from
the live model; also the MRMS flag (the baseline). Rows: the research table of the weekly retraining (models/present/base.npz in R2,
research/present_base.py: the 47 dates, hour-old neighbor reports); stations that never report precipitation on the development dates
are left out (section 18).

    python3 noposition.py        (reads $WW_DATA/present/base.npz)  -> results/noposition.json
"""
import os, sys, json, time
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.tree import DecisionTreeClassifier, export_text
from sklearn.linear_model import LogisticRegression

D = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
POS = ('lon', 'lat')


def hgb():
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0,
                                          random_state=0)


def tree3():
    return DecisionTreeClassifier(max_depth=3, min_samples_leaf=200, random_state=0)


class Formula:
    """logistic on the chosen inputs: missing values set to the development median, with one indicator for a missing neighbor report"""
    def __init__(self, cols):
        self.cols = cols
    def prep(self, F):
        Z = F[:, self.cols].astype(np.float64)
        miss = np.isnan(Z).any(1, keepdims=True).astype(np.float64)
        Z = np.where(np.isnan(Z), self.med, Z)
        return np.hstack([(Z - self.mu) / self.sd, miss])
    def fit(self, F, y):
        Z = F[:, self.cols].astype(np.float64)
        self.med = np.nanmedian(Z, 0); Zf = np.where(np.isnan(Z), self.med, Z)
        self.mu, self.sd = Zf.mean(0), Zf.std(0) + 1e-9
        self.m = LogisticRegression(max_iter=500).fit(self.prep(F), y)
        return self
    def predict_proba(self, F):
        return self.m.predict_proba(self.prep(F))


def halves(day, dev):
    days = np.unique(day[dev]); half = {d: i % 2 for i, d in enumerate(days)}
    return np.array([half.get(d, -1) for d in day])


def fit_predict(make, F, y, dev, held, hv):
    oof = np.full(len(y), np.nan)
    for h in (0, 1):
        tr, te = dev & (hv != h), dev & (hv == h)
        oof[te] = make().fit(F[tr], y[tr]).predict_proba(F[te])[:, 1]
    ths = np.linspace(0.1, 0.8, 29)
    csi = [(y[dev] & (oof[dev] >= t)).sum() / max((y[dev] | (oof[dev] >= t)).sum(), 1) for t in ths]
    th = float(ths[int(np.argmax(csi))])
    m = make().fit(F[dev], y[dev])
    p = np.full(len(y), np.nan); p[held] = m.predict_proba(F[held])[:, 1]
    return p, th, m


def counts(day, y, c, dates):
    return np.array([[(c & y & (day == d)).sum(), (~c & y & (day == d)).sum(), (c & ~y & (day == d)).sum()] for d in dates], float)


def score(C):
    h, m, f = C.sum(0)
    return {'csi': h / max(h + m + f, 1), 'pod': h / max(h + m, 1), 'far': f / max(h + f, 1), 'bias': (h + f) / max(h + m, 1)}


def main():
    t0 = time.time()
    z = np.load(os.path.join(D, 'present', 'base.npz'))
    feats = [str(x) for x in z['features']]; F = z['X'].astype(np.float32); y = z['y']; day = z['day']; sid = z['sid']
    held = day % 100 == 15; dev = ~held
    rep = {}
    for s in np.unique(sid[dev & y]):
        rep[s] = True
    use = np.array([s in rep for s in sid])
    dev &= use; held &= use
    hv = halves(day, dev)
    print(f'{len(y)} station-hours; development {dev.sum()} ({len(np.unique(day[dev]))} dates), held out {held.sum()} '
          f'({len(np.unique(day[held]))} dates); {time.time() - t0:.0f} s', flush=True)
    nopos = [i for i, f in enumerate(feats) if f not in POS]
    out = {'features': feats, 'rows_dev': int(dev.sum()), 'rows_held': int(held.sum())}
    P, TH = {}, {}
    P['live'], TH['live'], _ = fit_predict(hgb, F, y, dev, held, hv)
    print('live', TH['live'], f'{time.time() - t0:.0f} s', flush=True)
    Fn = F[:, nopos]; fn = [feats[i] for i in nopos]
    P['noposition'], TH['noposition'], _ = fit_predict(hgb, Fn, y, dev, held, hv)
    print('noposition', TH['noposition'], f'{time.time() - t0:.0f} s', flush=True)
    P['tree3'], TH['tree3'], mt = fit_predict(tree3, Fn, y, dev, held, hv)
    out['tree3_rules'] = export_text(mt, feature_names=fn, decimals=2)
    print('tree3', TH['tree3'], f'{time.time() - t0:.0f} s\n' + out['tree3_rules'], flush=True)
    # forward selection of the formula's inputs on the development dates: out-of-fold log loss over the two halves
    sub = dev & (np.random.default_rng(0).random(len(y)) < 0.1)
    chosen, path = [], []
    for k in range(5):
        best = None
        for j in range(len(fn)):
            if j in chosen:
                continue
            ll = 0.0
            for h in (0, 1):
                tr, te = sub & (hv != h), sub & (hv == h)
                p = Formula(chosen + [j]).fit(Fn[tr], y[tr]).predict_proba(Fn[te])[:, 1]
                p = np.clip(p, 1e-6, 1 - 1e-6); ll -= (y[te] * np.log(p) + (~y[te]) * np.log(1 - p)).sum()
            ll /= sub.sum()
            if best is None or ll < best[0]:
                best = (ll, j)
        chosen.append(best[1]); path.append([fn[best[1]], round(best[0], 5)])
        print('formula input', k + 1, fn[best[1]], round(best[0], 5), flush=True)
    out['formula_inputs'] = path
    P['formula'], TH['formula'], mf = fit_predict(lambda: Formula(chosen), Fn, y, dev, held, hv)
    out['formula_coef'] = {'inputs (standardized)': [fn[j] for j in chosen] + ['missing report'], 'coef': mf.m.coef_[0].tolist(),
                           'intercept': float(mf.m.intercept_[0]), 'median': mf.med.tolist(), 'mean': mf.mu.tolist(), 'sd': mf.sd.tolist()}
    print('formula', TH['formula'], out['formula_coef'], f'{time.time() - t0:.0f} s', flush=True)
    calls = {k: P[k] >= TH[k] for k in P}
    calls['MRMS flag'] = F[:, feats.index('flag')] > 0
    out['thresholds'] = TH
    west = F[:, feats.index('lon')] < -105
    summer = np.isin(day // 100 % 100, (5, 6, 7, 8, 9, 10))
    rng = np.random.default_rng(0)
    for nm, g in (('All', held), ('West (longitude below -105)', held & west), ('East', held & ~west), ('Winter dates', held & ~summer),
                  ('Summer dates', held & summer)):
        dates = np.unique(day[g]); Cn = {k: counts(day[g], y[g], c[g], dates) for k, c in calls.items()}
        res = {k: score(v) for k, v in Cn.items()}
        ix = rng.integers(0, len(dates), (2000, len(dates)))
        for k in ('noposition', 'tree3', 'formula', 'MRMS flag'):
            b = [score(Cn[k][i])['csi'] - score(Cn['live'][i])['csi'] for i in ix]
            res[f'{k} minus live'] = [res[k]['csi'] - res['live']['csi'], float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))]
        out[nm] = res
        print(f'\n{nm}: {g.sum()} rows, {len(dates)} dates')
        for k in calls:
            s = res[k]; print(f"  {k:11s} CSI {s['csi']:.3f} POD {s['pod']:.3f} FAR {s['far']:.3f} bias {s['bias']:.2f}"
                              + (f"   minus live {res[k + ' minus live'][0]:+.3f} [{res[k + ' minus live'][1]:+.3f}, {res[k + ' minus live'][2]:+.3f}]"
                                 if k != 'live' else ''))
    out['seconds'] = round(time.time() - t0)
    os.makedirs(RES, exist_ok=True)
    json.dump(out, open(os.path.join(RES, 'noposition.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
