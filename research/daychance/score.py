"""The chance for the rest of today, tonight and tomorrow beside the lower 48 (docs/RESEARCH.md section 73): the site's (the NBM's own, never under the highest hour) against a fit that has our first hours in it, as RESEARCH 37 did for the lower 48.

    WW_AREA=puertorico python research/daychance/score.py table DIR GAUGES SET | dev DIR SETS | test DIR SETS SET | write DIR SETS OUT.json
A row is a place, a moment and a period: `today` (what is left of it), `tonight` (6 PM to 6 AM, what is left of it) when one of our hours is in it, and `day1` (tomorrow, the NBM alone). Truth: 0.01 in or more in any hour of it; none when every hour but at most a tenth is known and dry.
Our hours: pipeline/region.py ground, as published, every place from the other gauges only; it was fitted on other days than all of these. The site's rules: worker/timeline.js popPeriod, radarPart, restOfToday. The test set is scored once."""
import sys, os; what, d = sys.argv[1:3]; REST = sys.argv[3:]; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'hawaii')); import ground as Q; from ground import *; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from get import run_at
G.use(AREA); UTC = {'puertorico': -4, 'hawaii': -10}[AREA]; H = dt.timedelta(hours=1); lg = lambda p: np.log(np.clip(p, .005, .995) / (1 - np.clip(p, .005, .995))); sig = lambda z: 1 / (1 + np.exp(-z)); DAY = ((.1123, .0397, .42, .315, .0427), -.2883); COL = ['day', 'code', 'kind', 'left', 'wet', 'per', 'over', 'top', 'sum', 'R', 'share', 'late', 'latemax', 'hour']


def period(N, run, a, b, lead):                               # popPeriod: hours a to b (times); N: the run's windows at one place
    r6 = lambda t: round((t - EP).total_seconds() / 21600 + 1e-9) * 6; e0 = (run - EP).total_seconds() / 3600; s, e = r6(a), r6(b); n = e - s; w = lambda x, l: N.get((int(x - e0), int(x - e0 + l)))
    if n in (6, 12): return w(s, n)
    if n not in (18, 24): return None
    x1, x2, six = w(s, 12), w(s + 12, n - 12), [w(s + 6 * k, 6) for k in range(n // 6)]
    if x1 is None or x2 is None or None in six: return None
    c, i = DAY; return float(sig(c[0] * lg(x1) + c[1] * lg(x2) + c[2] * lg(max(six)) + c[3] * lg(1 - (1 - x1) * (1 - x2)) + c[4] * lead + i))
EP = dt.datetime(2024, 1, 1)


LATER = {'puertorico': (.2322, .2444, .5101, -1.8906, .6, 6)}      # section 74 (later.py): the hours after ours refitted; with it `table2` makes the rows again
NEWEST = AREA == 'hawaii'                                      # Hawaii's hours know the newest reports too (research/hawaii/fresh.py), Puerto Rico's do not
def rows_(d, g, part):
    f = f"{d}/{'fresh' if NEWEST else 'ground'}_{part}.npy"
    if not os.path.exists(f):
        if NEWEST: import fresh; Q.table_(d, g, part, fresh.known(d, g), 'fresh')
        else: Q.table_(d, g, part)
    return np.load(f)
inp = lambda T: np.column_stack([T[:, 3:14], T[:, 17:23]]) if NEWEST else T[:, 3:14]
def periods(d, g, part, new=False):
    T = rows_(d, g, part); a, b = sites(d, g); J = json.load(open(d + '/gauges.json'))['p']; O = checked(d, g); O.update({i: {h: float(v) for h, v in J[i].items() if v not in (None, '', 'M', 'None')} for i in a if i in J}); ids = sorted({**a, **b}); p = np.zeros(len(T))
    for k in range(5):
        for h in np.unique(T[:, 16]): q = (T[:, 1] == k) & (T[:, 16] == h); p[q] = G.ground(k, inp(T[q]), int(h)) if q.any() else 0
    M = {}; [M.setdefault((int(r[0]), int(r[16] - 1 - r[1]) % 24, int(r[14])), {}).__setitem__(int(r[1]), float(v)) for r, v in zip(T, p)]; TS = {(int(np.float32(int(f'{t:%Y%m%d}'))), t.hour): t for t in SETS[part]}      # the table keeps the day in 32 bits, which rounds it; still one number a day
    NB, out = {}, []
    for (day, hr, c), P in M.items():
        t = TS.get((day, hr)); i = ids[c]
        if t is None or len(P) < 5: continue
        run = run_at(t)
        if run not in NB: f = f'{d}/nbm/{run:%Y%m%d%H}.npz'; z = np.load(f) if os.path.exists(f) else None; NB[run] = z and (list(z['ids']), {tuple(map(int, k.split(','))): z[k] for k in z.files if k != 'ids'})
        if not NB[run]: continue
        j = NB[run][0].index(i); N = {k: float(v[j]) for k, v in NB[run][1].items() if np.isfinite(v[j])}; h0 = t.replace(minute=0); L = h0 + UTC * H; mid = L.replace(hour=0) + 24 * H; six = L.replace(hour=6) + (24 * H if L.hour >= 18 else 0 * H); eve = L.replace(hour=18) - (24 * H if L.hour < 6 else 0 * H)
        ours = {h0: P[0], **{h0 + (k + 1) * H: P[k] for k in range(5)}}; raw = lambda h: N.get((int((h - run) / H), int((h - run) / H) + 1)); chance = lambda h: ours.get(h, raw(h))
        if new:
            w = LATER[AREA]; W6 = [q for q in range(0, 60, 6) if (q, q + 6) in N]; r5 = raw(h0 + 5 * H); at6 = lambda h: np.interp(int((h - run) / H) + .5, [q + 3 for q in W6], [lg(N[q, q + 6]) for q in W6])
            def one(h):
                f = int((h - run) / H); q = raw(h) if f < 36 else (lambda v: None if v is None else sig(.8574 * lg(v) - 1.7989))(N.get((f // 6 * 6, f // 6 * 6 + 6))); return None if q is None or r5 is None else float(sig(w[0] * lg(min(q, w[4])) + w[1] * np.exp(-((h - h0) / H - 5) / w[5]) * (lg(P[4]) - lg(r5)) + w[2] * at6(h) + w[3]))
            chance = lambda h: ours.get(h) if h in ours else one(h)
        W = [(0, h0, mid - UTC * H, 0), (2, mid - UTC * H, mid + (24 - UTC) * H, 1)]; e1 = six if L.hour >= 18 or L.hour < 6 else L.replace(hour=6) + 24 * H; W.append((1, max(h0, (eve if L.hour >= 18 or L.hour < 6 else L.replace(hour=18)) - UTC * H), e1 - UTC * H, 0))
        for kind, x, y, lead in W:
            hs = [x + k * H for k in range(round((y - x) / H))]; near = [ours[h] for h in hs if h in ours]
            if not hs or kind == 1 and not near: continue
            per = period(N, run, x, y, lead); v = [O.get(i, {}).get(f'{h:%Y-%m-%d %H}') for h in hs]; known = [u >= .01 for u in v if u is not None]; ps = [chance(h) for h in hs]
            if per is None or not (any(known) or len(known) >= .9 * len(hs)) or kind != 2 and None in ps: continue
            ps = [q for q in ps if q is not None]; late = [q for h, q in zip(hs, ps) if h not in ours] if kind != 2 else []; top = max(ps) if kind != 2 or new and ps else 0; out.append([day, c, kind, len(hs), any(known), per, max(per, top), top, sum(ps) if kind != 2 or new and len(ps) == len(hs) else 9, 1 - np.prod([1 - q for q in near]) if near else 0, len(near) / len(hs), 1 - np.prod([1 - q for q in late]) if late else 0, max(late) if late else 0, L.hour])
    np.save(f'{d}/periods{2 if new else ""}_{part}.npy', np.array(out, np.float64)); print(part, len(out), 'rows')


X_ = {'fit (as RESEARCH 37)': lambda T: [lg(T[:, 5]), lg(T[:, 9]), T[:, 10], T[:, 10] * lg(T[:, 5])], 'fit with the hours after ours': lambda T: [lg(T[:, 5]) * (1 - T[:, 10]), lg(T[:, 9]), T[:, 10], lg(np.maximum(T[:, 11], .005)) * (1 - T[:, 10])], 'our hours and the NBM, weights by share': lambda T: [lg(T[:, 5]) * (1 - T[:, 10]), lg(T[:, 5]) * T[:, 10], lg(T[:, 9]) * (1 - T[:, 10]), lg(T[:, 9]) * T[:, 10], T[:, 10]]}
FREE = {'fit (as RESEARCH 37)': (2, 3), 'fit with the hours after ours': (2,), 'our hours and the NBM, weights by share': (4,)}      # the others 0 or more
def fit_(T, n):
    X = np.column_stack(X_[n](T)); y = T[:, 4]; f = lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean() + 1e-4 * (w[:-1] ** 2).sum(), np.append(X.T @ (sig(z) - y) / len(y) + 2e-4 * w[:-1], (sig(z) - y).mean())))(X @ w[:-1] + w[-1]); return minimize(f, np.zeros(X.shape[1] + 1), jac=True, method='L-BFGS-B', bounds=[(None, None) if k in FREE[n] else (0, None) for k in range(X.shape[1])] + [(None, None)]).x
def use_(T, n, w): return np.minimum(np.maximum(sig(np.column_stack(X_[n](T)) @ w[:-1] + w[-1]), T[:, 7]), np.maximum(np.minimum(T[:, 8], 1), T[:, 7]))      # never under its highest hour, never over all its hours together
def day_(T): X = lg(T[:, 5]); y = T[:, 4]; return minimize(lambda w: np.logaddexp(0, X * w[0] + w[1]).mean() - (y * (X * w[0] + w[1])).mean(), [1., 0.], method='BFGS').x


def tell2(T, S, tag):
    u = np.unique(T[:, 0]); y = T[:, 4]; pick = np.random.default_rng(1).integers(0, len(u), (4000, len(u))); print(f'{tag}: {len(T)} rows, {len(u)} days, rain in {100 * y.mean():.0f}%'); n = np.array([(T[:, 0] == x).sum() for x in u]); B = None
    for nm, p in S.items(): s = np.array([((p - y) ** 2)[T[:, 0] == x].sum() for x in u]); B = s if B is None else B; e = (s - B)[pick].sum(1) / n[pick].sum(1); f = p >= .5; print(f'  {nm:42s} Brier {s.sum() / n.sum():.4f} [{np.percentile(e, 2.5):+.4f}, {np.percentile(e, 97.5):+.4f}] at 50%: POD {(f & (y > 0)).sum() / y.sum():.2f} FAR {1 - (f & (y > 0)).sum() / max(f.sum(), 1):.2f} bias {f.sum() / y.sum():.2f} | said/fell ' + ' '.join(f'{100 * p[q].mean():.0f}/{100 * y[q].mean():.0f}' for lo, hi in ((0, .1), (.1, .3), (.3, .5), (.5, .7), (.7, .9), (.9, 1.01)) for q in [(p >= lo) & (p < hi)] if q.sum() > 30))
load = lambda s: np.concatenate([np.load(f'{d}/periods_{q}.npy') for q in s.split(',')])
PARTS = [('the rest of today', lambda T: T[:, 2] == 0), ('  6 hours or less of it', lambda T: (T[:, 2] == 0) & (T[:, 3] <= 6)), ('  7 hours or more', lambda T: (T[:, 2] == 0) & (T[:, 3] > 6)), ('tonight', lambda T: T[:, 2] == 1)]


if __name__ == '__main__':
    if what in ('table', 'table2'): periods(d, REST[0], REST[1], what == 'table2')
    elif what == 'dev':
        T = load(REST[0]); u = np.unique(T[:, 0]); fold = {x: i % 6 for i, x in enumerate(np.random.default_rng(3).permutation(u))}; fo = np.array([fold[x] for x in T[:, 0]]); S = {'the site now': T[:, 6], 'the NBM, not over its hours together': np.maximum(np.minimum(T[:, 6], T[:, 8]), T[:, 7])}; near = T[:, 2] < 2
        for n in X_:
            S[n] = np.zeros(len(T))
            for i in range(6): S[n][fo == i] = use_(T[fo == i], n, fit_(T[(fo != i) & near], n))
        for tag, k in PARTS: tell2(T[k(T)], {n: p[k(T)] for n, p in S.items()}, tag)
        k = T[:, 2] == 2; D = np.zeros(len(T))
        for i in range(6): w = day_(T[(fo != i) & k]); q = fo == i; D[q] = sig(lg(T[q, 5]) * w[0] + w[1])
        tell2(T[k], {'the site now': T[k, 6], 'refitted here': D[k]}, 'tomorrow'); r = T[T[:, 2] == 0]; print('over all its hours together by 5 points, today:', f'{100 * (r[:, 6] > np.minimum(r[:, 8], 1) + .05).mean():.0f}%')
    elif what == 'test':
        n = REST[2]; A_ = load(REST[0]); T = load(REST[1]); S = {'the site now': T[:, 6], 'ours': use_(T, n, fit_(A_[A_[:, 2] < 2], n))}; w = day_(A_[A_[:, 2] == 2]); D = sig(lg(T[:, 5]) * w[0] + w[1]); print('THE TEST')
        for tag, k in PARTS: tell2(T[k(T)], {a: p[k(T)] for a, p in S.items()}, tag)
        k = T[:, 2] == 2; tell2(T[k], {'the site now': T[k, 6], 'refitted here': D[k]}, 'tomorrow')
    elif what == 'write': n = REST[2]; T = load(REST[0]); print(json.dumps({'fit': fit_(T[T[:, 2] < 2], n).round(4).tolist(), 'day': day_(T[T[:, 2] == 2]).round(4).tolist()}))
    if what == 'again':                                        # the published fit on the rows with the hours of section 74, beside the rows as they were
        w = np.array(json.loads(REST[1])); n = 'fit (as RESEARCH 37)'
        for v in ('', '2'):
            T = np.load(f'{d}/periods{v}_{REST[0]}.npy'); print('with the refitted hours' if v else 'as it is live')
            for tag, k in PARTS[:1] + PARTS[3:]: q = T[k(T)]; p = use_(q, n, w); tell2(q, {'the NBM': q[:, 6], 'ours': p}, tag)
            q = T[T[:, 2] == 2]; m = np.maximum(q[:, 5], q[:, 7]); tell2(q, {'tomorrow': m}, 'tomorrow'); print('  tomorrow over all its hours together by 5 points:', f'{100 * (m > np.minimum(q[:, 8], 1) + .05).mean():.0f}%') if v else None
