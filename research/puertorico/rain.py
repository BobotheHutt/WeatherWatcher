"""The chance of rain at the ground in Puerto Rico and the Virgin Islands, as ground.py for Hawaii (RESEARCH 63), with the hour of the day.

    WW_AREA=puertorico python research/puertorico/rain.py fit DIR | test DIR | write DIR OUT.json
DIR: the tables of fresh.py (fresh_SET.npy). Fixed before the test: development, the days of `fifty` and `devg` (the 3rd, 8th, 22nd and 26th; 74 days); the test, once, `final` and `last` (the 6th, 11th, 17th and 19th of 2025 and 2026; 96 days). On development the hour of the day was worth 1% of the score, the month and the newest reports nothing."""
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'hawaii')); what, d = sys.argv[1:3]; out = sys.argv[3:]; sys.argv = ['x', d]; from fresh import *
hour = lambda T: (lambda h: np.column_stack([np.cos(h), np.sin(h)]))((T[:, 16] - 4) % 24 * np.pi / 12)      # local time, of the hour's start
def line_(T): return np.column_stack([feats2(T, BASE), hour(T)])
def fit_(T):
    X = line_(T); y = T[:, 2].astype(float); n = 2 * len(BASE); f = lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean() + 1e-4 * (w[:-1] ** 2).sum(), np.append(X.T @ (1 / (1 + np.exp(-z)) - y) / len(y) + 2e-4 * w[:-1], (1 / (1 + np.exp(-z)) - y).mean())))(X @ w[:-1] + w[-1])
    w = minimize(f, np.zeros(X.shape[1] + 1), jac=True, method='L-BFGS-B', bounds=[(0, None)] * n + [(None, None)] * (X.shape[1] + 1 - n)).x; m = HistGradientBoostingClassifier(max_iter=120, learning_rate=.05, max_leaf_nodes=12, min_samples_leaf=500, l2_regularization=5, monotonic_cst=[0] + [0 if q == 'n25' else 1 for q in NAMES] + [0, 0]).fit(np.column_stack([in2(T, NAMES), hour(T)]), y); return w, m
def say_(T, M): w, m = M; return (1 / (1 + np.exp(-(line_(T) @ w[:-1] + w[-1]))) + m.predict_proba(np.column_stack([in2(T, NAMES), hour(T)]))[:, 1]) / 2
load = lambda s: np.concatenate([np.load(f'{d}/fresh_{p}.npy') for p in s])
if what == 'fit': pickle.dump(fit_(load(('fifty', 'devg'))), open(d + '/rain.pkl', 'wb'))
elif what == 'test':
    T = load(('final', 'last')); M = pickle.load(open(d + '/rain.pkl', 'rb')); S = {'NBM (now)': T[:, 3], 'ours': say_(T, M)}
    for tag, K in (('THE TEST, all places:', T[:, 15] >= 0), ('airports alone:', T[:, 15] == 1)): tell(T[K], {n: p[K] for n, p in S.items()}, tag)
    for n, p in S.items(): print(n, 'stated and fell:', ' | '.join(f'{lo:.0%}-{hi:.0%}: {100 * p[q].mean():.0f}% / {100 * T[q, 2].mean():.0f}%' for lo, hi in ((0, .05), (.05, .1), (.1, .2), (.2, .3), (.3, .5), (.5, .7), (.7, 1.01)) for q in [(p >= lo) & (p < hi)] if q.sum()))
else:
    w, m = pickle.load(open(d + '/rain.pkl', 'rb')); n = len(BASE); tr = [(lambda q: [[-1 if x['is_leaf'] else int(x['feature_idx']) for x in q], [round(float(x['num_threshold']), 5) if not x['is_leaf'] else 0 for x in q], [int(x['left']) for x in q], [int(x['right']) for x in q], [round(float(x['value']), 6) for x in q]])(p[0].nodes) for p in m._predictors]
    json.dump({'note': "Puerto Rico's chance of rain at the ground, RESEARCH 70 (research/puertorico/rain.py); as ground.json, with the hour of the day: 'hour', the local time's offset from UTC and the weights of its cosine and sine; the trees have them as their last two inputs", 'inputs': NAMES, 'use': BASE, 'w': [round(float(x), 5) for x in [*w[:2 * n + 1], w[-1]]], 'hour': [-4, *(round(float(x), 5) for x in w[2 * n + 1:-1])], 'base': float(np.ravel(m._baseline_prediction)[0]), 'trees': tr}, open(out[0], 'w'), separators=(',', ':'))
    T = load(('devg',)); np.savez(d + '/check.npz', X=T[:, 3:3 + len(NAMES)], k=T[:, 1], h=T[:, 16], p=say_(T, (w, m)))
