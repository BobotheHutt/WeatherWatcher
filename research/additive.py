"""RESEARCH.md 45: is the learned precipitation estimate a sum of one curve per input? Boosted trees without position, each tree on one
input (sklearn interaction_cst 'no_interactions'), against the live model's inputs and settings; fitted and scored as noposition.py.
    python3 additive.py  -> results/additive.json"""
import os, json
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import noposition as NP


def additive():
    return HistGradientBoostingClassifier(max_iter=600, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0,
                                          interaction_cst='no_interactions', random_state=0)


z = np.load(os.path.join(NP.D, 'present', 'base.npz'))
feats = [str(x) for x in z['features']]; F = z['X'].astype(np.float32); y = z['y']; day = z['day']; sid = z['sid']
held = day % 100 == 15; dev = ~held
rep = set(np.unique(sid[dev & y])); use = np.array([s in rep for s in sid]); dev &= use; held &= use
hv = NP.halves(day, dev)
nopos = [i for i, f in enumerate(feats) if f not in NP.POS]
P, TH = {}, {}
P['live'], TH['live'], _ = NP.fit_predict(NP.hgb, F, y, dev, held, hv)
P['additive'], TH['additive'], _ = NP.fit_predict(additive, F[:, nopos], y, dev, held, hv)
west = F[:, feats.index('lon')] < -105
out = {'thresholds': TH}
rng = np.random.default_rng(0)
for nm, g in (('All', held), ('West', held & west), ('East', held & ~west)):
    dates = np.unique(day[g]); C = {k: NP.counts(day[g], y[g], (P[k] >= TH[k])[g], dates) for k in P}
    r = {k: NP.score(v) for k, v in C.items()}
    ix = rng.integers(0, len(dates), (2000, len(dates)))
    b = [NP.score(C['additive'][i])['csi'] - NP.score(C['live'][i])['csi'] for i in ix]
    r['additive minus live'] = [r['additive']['csi'] - r['live']['csi'], float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))]
    out[nm] = r
    print(nm, {k: (round(v['csi'], 3), round(v['pod'], 3), round(v['far'], 3), round(v['bias'], 2)) for k, v in r.items() if k in P},
          'additive minus live', [round(x, 3) for x in r['additive minus live']], flush=True)
json.dump(out, open(os.path.join(NP.RES, 'additive.json'), 'w'), indent=1, default=float)
