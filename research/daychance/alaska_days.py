"""Alaska's days and nights, and its hours past H+42, with the hours after ours as fitted by later.py (docs/RESEARCH.md section 74).

    WW_AREA=puertorico python research/daychance/alaska_days.py rows DIR SET | dev DIR | test DIR | hours DIR SET          (the area is only what the modules read; DIR as alaska.py)
Truth: rain or snow falling in the report nearest the middle of any hour of the period, as the hours mean it. `site`: the NBM's chance of the period (0.01 in or more), never under its highest hour, with the hours as they will be."""
import sys, os; mine = sys.argv[1:]; sys.argv = ['x', 'none', mine[1]]; HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import score as S; from score import *; import bisect
import importlib.util as iu; m_ = iu.spec_from_file_location('ak_', HERE + '/alaska.py'); K = iu.module_from_spec(m_); m_.loader.exec_module(K)
what, d, REST = mine[0], mine[1], mine[2:]
W = (1.326, .5524, .1226, .4259, .4074, -.1981); CAP, KEEP = .8, 6; UTC = -9; NAMES_ = ['the rest of today', 'tonight', 'tomorrow', 'day 2', 'day 3 to 5']


def cases(part):
    R = K.reports(d); T = {i: (t, [bool(K.alaska.RX.search(x)) for x in v]) for i, (t, v) in R.items()}
    for t in K.SETS[part]:
        f, g = (f'{d}/{q}/{t:%Y%m%d%H%M}.npz' for q in ('case', 'far'))
        if not (os.path.exists(f) and os.path.exists(g)): continue
        z = {**np.load(f), **np.load(g)}; run = K.run_at(t); h0 = dt.datetime.fromisoformat(str(z['t0'])).replace(minute=0, second=0, microsecond=0); N = {tuple(map(int, k[1:].split('_'))): v for k, v in z.items() if k[0] == 'n'}; W6 = [a for a in range(0, 170, 6) if (a, a + 6) in N]; Z6 = np.stack([lg(N[a, a + 6]) for a in W6])
        def raw(h):                                           # the NBM's hour as the site has it; an hour not fetched: between its neighbors
            a = int((h - run) / H)
            if a < 36: return N[a, a + 1] if (a, a + 1) in N else sig((lg(N[a - 1, a]) + lg(N[a + 1, a + 2])) / 2) if (a - 1, a) in N and (a + 1, a + 2) in N else sig(.8574 * lg(N[a // 6 * 6, a // 6 * 6 + 6]) - 1.7989)
            return sig(.8574 * lg(N[a // 6 * 6, a // 6 * 6 + 6]) - 1.7989) if (a // 6 * 6, a // 6 * 6 + 6) in N else None
        six = lambda h: (lambda x: (lambda k, u: Z6[k] * (1 - u) + Z6[k + 1] * u)(min(max(int(np.searchsorted([a + 3 for a in W6], x, side='right')) - 1, 0), len(W6) - 2), min(max((x - W6[min(max(int(np.searchsorted([a + 3 for a in W6], x, side='right')) - 1, 0), len(W6) - 2)] - 3) / 6, 0), 1)))(int((h - run) / H) + .5)
        C = z['C']; n5 = lg(np.minimum(raw(h0 + 5 * H), CAP)); o5 = lg(C[4]); M = {}
        def chance(h):
            if h not in M:
                L = int((h - h0) / H)
                if L <= 5: M[h] = C[max(L - 1, 0)]
                else: q = raw(h); g = np.exp(-(L - 5) / KEEP); n = None if q is None else lg(np.minimum(q, CAP)); M[h] = None if q is None else sig(W[0] * g * o5 + W[1] * g * (n - n5) + W[2] * (1 - g) * n + W[3] * (1 - g) * six(h) + W[4] * g + W[5] * (1 - g))
            return M[h]
        fell = {}
        def falls(h):
            if h not in fell:
                m = (h + .5 * H).timestamp() / 60; o = []
                for i in z['ids']: x, v = T[i]; j = bisect.bisect_left(x, m); j = min((q for q in (j - 1, j) if 0 <= q < len(x)), key=lambda q: abs(x[q] - m)); o.append(float(v[j]) if abs(x[j] - m) <= 35 else np.nan)
                fell[h] = np.array(o)
            return fell[h]
        yield t, h0, run, z['ids'], N, chance, falls, raw


def rows(part):
    out = []
    for t, h0, run, ids, N, chance, falls, raw in cases(part):
        L = h0 + UTC * H; mid = L.replace(hour=0) + 24 * H; night = L.hour >= 18 or L.hour < 6; e1 = (L.replace(hour=6) + (24 * H if L.hour >= 18 else 0 * H)) if night else L.replace(hour=6) + 24 * H
        P = [(0, h0, mid - UTC * H, 0), (1, h0 if night else L.replace(hour=18) - UTC * H, e1 - UTC * H, 0)] + [(k + 1 if k < 3 else 4, mid + 24 * (k - 1) * H - UTC * H, mid + 24 * k * H - UTC * H, k) for k in range(1, 6)]
        for kind, x, y, lead in P:
            hs = [x + k * H for k in range(round((y - x) / H))]; ps = [chance(h) for h in hs]
            if not hs or any(p is None for p in ps): continue
            ps = np.stack(ps); f = np.stack([falls(h) for h in hs]); near = [k for k, h in enumerate(hs) if h <= h0 + 5 * H]; late = [k for k in range(len(hs)) if k not in near]
            for c in range(len(ids)):
                kn = np.isfinite(f[:, c]); wet = np.nansum(f[:, c]) > 0
                if not (wet or kn.mean() >= .9) or not np.isfinite(ps[:, c]).all(): continue
                per = S.period({k: float(v[c]) for k, v in N.items() if k[1] - k[0] > 1}, run, x, y, lead)
                if per is None or not np.isfinite(per): continue
                q = ps[:, c]; pn = q[near]; pl = q[late]; out.append([int(f'{t:%Y%m%d}'), c, kind, len(hs), wet, per, max(per, q.max()), q.max(), q.sum(), 1 - np.prod(1 - pn) if near else 0, len(near) / len(hs), 1 - np.prod(1 - pl) if late else 0, pl.max() if late else 0, L.hour])
    np.save(f'{d}/days_{part}.npy', np.array(out, float)); print(part, len(out), 'rows')


Y = {'the NBM refitted': lambda T: [lg(T[:, 5])], 'with all its hours together': lambda T: [lg(T[:, 5]), lg(1 - (1 - T[:, 9]) * (1 - T[:, 11]))], 'and the highest hour': lambda T: [lg(T[:, 5]), lg(1 - (1 - T[:, 9]) * (1 - T[:, 11])), lg(T[:, 7])], 'and how long it is': lambda T: [lg(T[:, 5]), lg(1 - (1 - T[:, 9]) * (1 - T[:, 11])), lg(T[:, 7]), np.log(T[:, 3])]}
def fitY(T, n): Z = np.column_stack(Y[n](T) + [np.ones(len(T))]); y = T[:, 4]; return minimize(lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean() + 1e-5 * (w ** 2).sum(), Z.T @ (sig(z) - y) / len(y) + 2e-5 * w))(Z @ w), np.zeros(Z.shape[1]), jac=True, method='L-BFGS-B').x
def useY(T, n, w): return np.minimum(np.maximum(sig(np.column_stack(Y[n](T) + [np.ones(len(T))]) @ w), T[:, 7]), np.maximum(np.minimum(T[:, 8], 1), T[:, 7]))


if what == 'rows': rows(REST[0])
elif what == 'dev':
    T = np.load(f'{d}/days_fit.npy'); u = np.unique(T[:, 0]); fold = {x: i % 6 for i, x in enumerate(np.random.default_rng(3).permutation(u))}; fo = np.array([fold[x] for x in T[:, 0]]); A_ = {'site': T[:, 6]}
    for n in Y:
        A_[n] = np.zeros(len(T))
        for i in range(6): A_[n][fo == i] = useY(T[fo == i], n, fitY(T[fo != i], n))
    for k, nm in enumerate(NAMES_): q = T[:, 2] == k; tell2(T[q], {n: p[q] for n, p in A_.items()}, nm)
elif what == 'test':
    n = REST[0]; w = fitY(np.load(f'{d}/days_fit.npy'), n); T = np.load(f'{d}/days_test.npy'); p = useY(T, n, w); print('THE TEST', n, w.round(4).tolist())
    for k, nm in enumerate(NAMES_): q = T[:, 2] == k; tell2(T[q], {'site': T[q, 6], 'ours': p[q]}, nm)
elif what == 'hours':
    o = []
    for t, h0, run, ids, N, chance, falls, raw in cases(REST[0]):
        for L in range(43, 160, 6):
            h = h0 + L * H; p, r = chance(h), raw(h)
            if p is not None and r is not None: f = falls(h); k = np.isfinite(f) & np.isfinite(p); o += [[int(f'{t:%Y%m%d}'), c, 0, L, f[c], p[c], r[c]] for c in np.flatnonzero(k)]
    T = np.array(o)
    for nm, lo, hi in (('H+43 to H+72', 43, 72), ('H+73 to H+120', 73, 120), ('H+121 to H+160', 121, 160)): q = (T[:, 3] >= lo) & (T[:, 3] <= hi); tell2(T[q], {'the site now': T[q, 6], 'ours': T[q, 5]}, nm)
