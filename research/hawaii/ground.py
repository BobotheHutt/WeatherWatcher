"""The chance of rain at the ground in Hawaii (RESEARCH 62: the radar misses half of it): the NBM's hourly chance, the radar's showers carried along, and what the gauges around measured. Every place is predicted from the other gauges only, as a place without one.

    python research/hawaii/ground.py table DIR GAUGES SET | fit DIR SET[,SET] | score DIR SET         SET: a folder of moments made by gauges50.py `get`
A gauge's hour counts as known LATE minutes after it ends, and only the gauges NOAA's live feed (HADS, 2026-12-26) carries, with the airports, are inputs (DIR/real.json); all are predicted."""
import pickle; from gauges50 import *; from sklearn.ensemble import HistGradientBoostingClassifier
LATE = 75; NAMES = ['nbm', 'mean', 'max', 'g8', 'g25', 'g60', 'h8', 'h25', 'day25', 'n25', 'mon8']


def table_(d, g, part, extra=None, name='ground'):
    a, b = sites(d, g); J = json.load(open(d + '/gauges.json'))['p']; O = checked(d, g); O.update({i: {h: float(v) for h, v in J[i].items() if v not in (None, '', 'M', 'None')} for i in a if i in J}); P = {**a, **b}; out = []; live = set(json.load(open(d + '/real.json'))) | set(a); code = {i: k for k, i in enumerate(sorted(P))}
    for f in sorted(glob.glob(f'{d}/{part}/2*.npz')):
        z = np.load(f); ids = list(z['ids']); t0 = dt.datetime.fromisoformat(str(z['t0'])); t = dt.datetime.strptime(os.path.basename(f)[:12], '%Y%m%d%H%M'); h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1); X = np.array([[104 * P[i][0], 111.2 * P[i][1]] for i in ids]); D = np.hypot(*(X[:, None] - X[None]).transpose(2, 0, 1)); np.fill_diagonal(D, 1e9); D[D < .5] = 1e9
        L = (t - dt.timedelta(minutes=LATE)).replace(minute=0, second=0) - dt.timedelta(hours=1); wet = np.array([[(lambda v: np.nan if v is None else float(v >= .01))(O.get(i, {}).get(f'{L - dt.timedelta(hours=q):%Y-%m-%d %H}')) for q in range(24)] for i in ids]); wet[[i not in live for i in ids]] = np.nan; ok = np.isfinite(wet); w0 = np.where(ok, wet, 0)
        def month(L):                                     # hours known and wet at each gauge over the 30 days before
            A_ = [L - dt.timedelta(hours=q) for q in range(24, 744, 3)]; q = [[O.get(i, {}).get(x) for x in map('{:%Y-%m-%d %H}'.format, A_)] if i in live else [] for i in ids]; return np.array([sum(v is not None for v in r) for r in q], float), np.array([sum(v is not None and v >= .01 for v in r) for r in q], float)
        def near(km, q): K = np.exp(-.5 * (D / km) ** 2); n = K @ ok[:, :q].sum(1); return (K @ w0[:, :q].sum(1) + .08 * .3) / (n + .3), n / q      # toward the usual share (8%) where there are none
        G_ = [near(8, 1)[0], near(25, 1)[0], near(60, 1)[0], near(8, 3)[0], near(25, 3)[0], near(25, 24)[0], near(25, 1)[1], (lambda K, n, w: (K @ w + .08 * 100) / (K @ n + 100))(np.exp(-.5 * (D / 8) ** 2), *month(L))]

        E_ = extra(t, ids, D) if extra else np.zeros((len(ids), 0))
        for k in range(5):
            h = h1 + dt.timedelta(hours=k); m = (h - t0).total_seconds() / 60; q = (z['T'] >= m - 5) & (z['T'] <= m + 65); N = z['N'][int(np.argmin(abs(z['NT'] - m - 30)))]; pm, px = z['P'][q].mean(0), z['P'][q].max(0)
            for i, s in enumerate(ids):
                v = O.get(s, {}).get(f'{h:%Y-%m-%d %H}')
                if v is None or not z['seen'][i] > .999: continue
                out.append([int(os.path.basename(f)[:8]), k, v >= .01, N[i], pm[i], px[i], *[g_[i] for g_ in G_], code[s], s in a, h.hour, *E_[i]])
    np.save(f'{d}/{name}_{part}.npy', np.array(out, np.float32)); print(part, len(out))


L_ = lambda p: np.log(np.clip(p, .01, .98) / (1 - np.clip(p, .01, .98)))
def feats(T, use): k = T[:, 1:2] / 4; X = np.column_stack([L_(T[:, 3 + NAMES.index(n)]) for n in use]); return np.column_stack([X * (1 - k), X * k, k])      # weights for the first hour and the last, 0 or more
def lr(T, use): X = feats(T, use); y = T[:, 2].astype(float); f = lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean() + 1e-4 * (w[:-1] ** 2).sum(), np.append(X.T @ (1 / (1 + np.exp(-z)) - y) / len(y) + 2e-4 * w[:-1], (1 / (1 + np.exp(-z)) - y).mean())))(X @ w[:-1] + w[-1]); return minimize(f, np.zeros(X.shape[1] + 1), jac=True, method='L-BFGS-B', bounds=[(0, None)] * (X.shape[1] - 1) + [(None, None)] * 2).x
def on(T, use, w): return 1 / (1 + np.exp(-(feats(T, use) @ w[:-1] + w[-1])))
WAYS = {'NBM refitted': ['nbm'], 'NBM + radar': ['nbm', 'mean', 'max'], 'NBM + gauges': ['nbm', 'g8', 'g25', 'g60', 'h8', 'h25', 'day25'], 'all': ['nbm', 'mean', 'max', 'g8', 'g25', 'g60', 'h8', 'h25', 'day25'], 'all + month': ['nbm', 'mean', 'max', 'g8', 'g25', 'g60', 'h8', 'h25', 'day25', 'mon8']}
TREES = {'trees, free': (False, 12, 120), 'trees, rising': (True, 12, 120), 'rising, small': (True, 6, 200), 'rising, large': (True, 24, 150)}      # rising: no input can lower the chance by going up
inputs = lambda T: np.column_stack([T[:, 1], T[:, 3:14]])
def trees(T, up, leaves, n): return HistGradientBoostingClassifier(max_iter=n, learning_rate=.05, max_leaf_nodes=leaves, min_samples_leaf=500, l2_regularization=5, monotonic_cst=[0] + [1] * 9 + [0, 1] if up else None).fit(inputs(T), T[:, 2])
def made(M, T): return (on(T, M['use'], M['w']) + M['trees'].predict_proba(inputs(T))[:, 1]) / 2
def tell(T, S, tag):
    u = np.unique(T[:, 0]); y = T[:, 2]; pick = np.random.default_rng(1).integers(0, len(u), (4000, len(u))); print(tag, len(T), 'station hours,', len(u), f'days, rain in {100 * y.mean():.1f}%')
    for nm, K in (('all', T[:, 1] < 9), ('H+1', T[:, 1] == 0), ('H+2, H+3', (T[:, 1] > 0) & (T[:, 1] < 3)), ('H+4, H+5', T[:, 1] > 2)):
        N = np.array([((T[:, 0] == x) & K).sum() for x in u]); B = None
        for n, p in S.items(): s = np.array([(((p - y) ** 2) * K)[T[:, 0] == x].sum() for x in u]); B = s if B is None else B; e = (s - B)[pick].sum(1) / N[pick].sum(1); F_ = (p >= .3) & K; O = (y > 0) & K; h = (F_ & O).sum(); print(f'  {nm:9s}{n:14s} Brier {s.sum() / N.sum():.5f} [{np.percentile(e, 2.5):+.5f},{np.percentile(e, 97.5):+.5f}] | at 30%: CSI {h / (F_ | O).sum():.3f} POD {h / O.sum():.2f} FAR {1 - h / max(F_.sum(), 1):.2f} bias {F_.sum() / O.sum():.2f}')


if __name__ == '__main__':
    what, d = sys.argv[1:3]
    if what == 'table': table_(d, sys.argv[3], sys.argv[4])
    elif what == 'fit':
        T = np.concatenate([np.load(f'{d}/ground_{p}.npy') for p in sys.argv[3].split(',')]); u = np.unique(T[:, 0]); fold = {x: i % 6 for i, x in enumerate(np.random.default_rng(3).permutation(u))}; fo = np.array([fold[x] for x in T[:, 0]]); S = {'NBM (now)': T[:, 3]}
        from joblib import Parallel, delayed; J_ = [(n, i) for n in WAYS if n in ('NBM + gauges', 'all') for i in range(6)]; J2 = [(n, i) for n in ('trees, rising',) for i in range(6)]
        for (n, i), p in zip(J_, Parallel(n_jobs=4)(delayed(lambda n, i: on(T[fo == i], WAYS[n], lr(T[fo != i], WAYS[n])))(n, i) for n, i in J_)): S.setdefault(n, np.zeros(len(T)))[fo == i] = p
        for (n, i), p in zip(J2, Parallel(n_jobs=4)(delayed(lambda n, i: trees(T[fo != i], *TREES[n]).predict_proba(inputs(T[fo == i]))[:, 1])(n, i) for n, i in J2)): S.setdefault(n, np.zeros(len(T)))[fo == i] = p
        S['mean of two'] = (S['trees, rising'] + S['all']) / 2
        tell(T, S, 'development, days left out in turn:'); pickle.dump({'use': WAYS['all'], 'w': lr(T, WAYS['all']), 'trees': trees(T, *TREES['trees, rising'])}, open(d + '/ground.pkl', 'wb'))
    elif what == 'score':                                    # THE TEST, once: the mean of the two, fitted on all development days
        T = np.load(f'{d}/ground_{sys.argv[3]}.npy'); M = pickle.load(open(d + '/ground.pkl', 'rb')); S = {'NBM (now)': T[:, 3], 'ground': made(M, T)}
        for tag, K in (('THE TEST, all places:', T[:, 15] >= 0), ('airports alone:', T[:, 15] == 1)): tell(T[K], {n: p[K] for n, p in S.items()}, tag)
        p = S['ground']; print('stated and fell:', ' | '.join(f'{lo:.0%}-{hi:.0%}: {100 * p[q].mean():.0f}% / {100 * T[q, 2].mean():.0f}%' for lo, hi in ((0, .05), (.05, .1), (.1, .2), (.2, .3), (.3, .5), (.5, .7), (.7, 1)) for q in [(p >= lo) & (p < hi)] if q.sum()))
