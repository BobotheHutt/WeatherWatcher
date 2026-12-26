"""ground.py's chance with what is known at the moment itself: the gauges' last hour as far as each had reported, and the airports' weather now.

    python research/hawaii/fresh.py table DIR GAUGES SET | fit DIR SET[,SET] | score DIR SET
GAUGES: also raw/YYYYMMDD.csv (IEM hads.py, every 15 minutes) and wx_YYYY.csv (IEM asos.py, wxcodes). A gauge sends its reports once an hour at a minute of its own (DIR/minute.json, from the live feed): known at t is what it had sent 10 minutes before; an airport's
report counts from 5 minutes after it. The place's own gauge or airport is left out, as in ground.py."""
from ground import *; import bisect, functools; from joblib import Parallel, delayed
NEW = ['f8', 'f25', 'f60', 'a25', 'a60', 'fn25']; RX = __import__('re').compile('RA|DZ|SH|UP|TS')


@functools.lru_cache(4)
def raw(g, day):                                              # {station: ([minutes since the day before 20 UTC], [total])}
    o = {}; f = f'{g}/raw/{day}.csv'
    if not os.path.exists(f): raise SystemExit(f'no raw gauges for {day}')
    t0 = dt.datetime.strptime(day, '%Y%m%d') - dt.timedelta(hours=4); r = csv.reader(open(f)); c = [i for i, n in enumerate(next(r)) if n.startswith('PC')]
    for q in r:
        v = next((q[i] for i in c if i < len(q) and q[i] not in ('', 'M')), None)
        if v is None: continue
        a = o.setdefault(q[0], ([], [])); a[0].append((dt.datetime.strptime(q[1][:16], '%Y-%m-%d %H:%M') - t0).total_seconds() / 60); a[1].append(float(v))
    return t0, o


def airports(g):
    o = collections.defaultdict(lambda: ([], []))
    for f in sorted(glob.glob(g + '/wx_*.csv')):
        for r in csv.reader(open(f)):
            if len(r) == 3 and r[1][:2] == '20': a = o[r[0]]; a[0].append(dt.datetime.strptime(r[1], '%Y-%m-%d %H:%M').timestamp()); a[1].append(bool(RX.search(r[2])))
    return o


def known(d, g):
    M, W = json.load(open(d + '/minute.json')), airports(g)
    def f(t, ids, D):
        t0, R = raw(g, f'{t:%Y%m%d}'); m = (t - t0).total_seconds() / 60; w, a = np.full(len(ids), np.nan), np.full(len(ids), np.nan)
        for i, s in enumerate(ids):
            if s in W:
                T, v = W[s]; j = bisect.bisect_right(T, t.timestamp() - 300) - 1
                if j >= 0 and t.timestamp() - T[j] <= 4500: a[i] = v[j]
            if s in R:
                T, v = R[s]; e = m - 10; b = e - (e - M.get(s, 0)) % 60; j = bisect.bisect_right(T, b) - 1      # the last sending; t0 is on the hour
                if j < 0 or m - T[j] > 100: continue
                k = bisect.bisect_right(T, T[j] - 58) - 1
                if k >= 0 and T[j] - T[k] <= 80 and -.001 <= v[j] - v[k] <= 5: w[i] = v[j] - v[k] >= .009
        def near(x, km, pull=.3): ok = np.isfinite(x); K = np.exp(-.5 * (D[:, ok] / km) ** 2); return (K @ x[ok] + .08 * pull) / (K.sum(1) + pull), K.sum(1)
        g8, g25, g60 = near(w, 8), near(w, 25), near(w, 60); return np.column_stack([g8[0], g25[0], g60[0], near(a, 25)[0], near(a, 60)[0], g25[1]])
    return f


ALL = NAMES + NEW; C_ = lambda T, n: T[:, 3 + NAMES.index(n)] if n in NAMES else T[:, 17 + NEW.index(n)]
BASE = ['nbm', 'mean', 'max', 'g8', 'g25', 'g60', 'h8', 'h25', 'day25']; F_USE = BASE + ['f8', 'f25', 'f60', 'a25', 'a60']; T_IN = NAMES + NEW
def feats2(T, use): k = T[:, 1:2] / 4; X = np.column_stack([L_(C_(T, n)) for n in use]); return np.column_stack([X * (1 - k), X * k, k])
def fit2(T, use): X = feats2(T, use); y = T[:, 2].astype(float); f = lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean() + 1e-4 * (w[:-1] ** 2).sum(), np.append(X.T @ (1 / (1 + np.exp(-z)) - y) / len(y) + 2e-4 * w[:-1], (1 / (1 + np.exp(-z)) - y).mean())))(X @ w[:-1] + w[-1]); return minimize(f, np.zeros(X.shape[1] + 1), jac=True, method='L-BFGS-B', bounds=[(0, None)] * (X.shape[1] - 1) + [(None, None)] * 2).x
def in2(T, cols): return np.column_stack([T[:, 1]] + [C_(T, n) for n in cols])
def trees2(T, cols): return HistGradientBoostingClassifier(max_iter=120, learning_rate=.05, max_leaf_nodes=12, min_samples_leaf=500, l2_regularization=5, monotonic_cst=[0] + [0 if n in ('n25', 'fn25') else 1 for n in cols]).fit(in2(T, cols), T[:, 2])
def both(T, use, cols, w, m): return (1 / (1 + np.exp(-(feats2(T, use) @ w[:-1] + w[-1]))) + m.predict_proba(in2(T, cols))[:, 1]) / 2


if __name__ == '__main__':
    what, d = sys.argv[1:3]; load = lambda s: np.concatenate([np.load(f'{d}/fresh_{p}.npy') for p in s.split(',')])
    if what == 'table': table_(d, sys.argv[3], sys.argv[4], known(d, sys.argv[3]), 'fresh')
    elif what == 'fit':
        T = load(sys.argv[3]); u = np.unique(T[:, 0]); fold = {x: i % 5 for i, x in enumerate(np.random.default_rng(3).permutation(u))}; fo = np.array([fold[x] for x in T[:, 0]]); WAY = {'as built': (BASE, NAMES), 'and fresh': (F_USE, T_IN)}; J_ = [(n, i) for n in WAY for i in range(5)]; S = {'as built': None}
        def one(n, i): a, b = T[fo != i], T[fo == i]; return both(b, *WAY[n], fit2(a, WAY[n][0]), trees2(a, WAY[n][1]))
        for (n, i), p in zip(J_, Parallel(n_jobs=4)(delayed(one)(n, i) for n, i in J_)):
            if S.get(n) is None: S[n] = np.zeros(len(T))
            S[n][fo == i] = p
        S = {'as built': S['as built'], 'and fresh': S['and fresh'], 'NBM (now)': T[:, 3]}; tell(T, S, 'development, days left out in turn:'); pickle.dump({n: (*w, fit2(T, w[0]), trees2(T, w[1])) for n, w in WAY.items()}, open(d + '/fresh.pkl', 'wb'))
    else:
        T = load(sys.argv[3]); M = pickle.load(open(d + '/fresh.pkl', 'rb')); old = pickle.load(open(d + '/ground.pkl', 'rb')); S = {'as built': made(old, T), 'and fresh': both(T, *M['and fresh']), 'NBM (now)': T[:, 3]}
        for tag, K in (('THE TEST, all places:', T[:, 15] >= 0), ('airports alone:', T[:, 15] == 1)): tell(T[K], {n: p[K] for n, p in S.items()}, tag)
        p = S['and fresh']; print('stated and fell:', ' | '.join(f'{lo:.0%}-{hi:.0%}: {100 * p[q].mean():.0f}% / {100 * T[q, 2].mean():.0f}%' for lo, hi in ((0, .05), (.05, .1), (.1, .2), (.2, .3), (.3, .5), (.5, .7), (.7, 1)) for q in [(p >= lo) & (p < hi)] if q.sum()))
