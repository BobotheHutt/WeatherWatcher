"""Hawaii's days and nights from tomorrow on, with how wet the place is (docs/RESEARCH.md section 79): one fit for all places gave the dry sides far too much (section 78).

    WW_AREA=hawaii python research/daychance/hawaii_place.py dev DIR GAUGES ATLAS SETS | test DIR GAUGES ATLAS SETS SET
ATLAS: rfgrid_mm_state_ann.txt, the mean rainfall of a year on 250 m (Rainfall Atlas of Hawaii, Giambelluca et al. 2013, StateASCIIGrids_mm.zip).
wet: the logit of how often a day has 0.01 in or more: by the year's rainfall (a line on its logarithm, from the gauges), and near a gauge (3 km) what that gauge has measured since 2024-11; no day of the test's cases or the six after them is in it.
usual: the mean logit of the NBM's 12-hour chance at the place, 12 to 144 hours ahead, in the runs of the days fitted on: the NBM has a dry and a wet place of its own, not the true one; what tells is how far it is from its usual.
Each place is scored twice: as one with the gauge in the map (`at a gauge`), and with its own gauge left out (`with none`). Truth and rows: hawaii_days.py (rows)."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); mine = sys.argv[1:]; sys.argv = ['x', 'none', mine[1]]; import hawaii_days as Hd; from score import *; what, d, g, atlas, SETS_ = mine[:5]; KM, PULL = 3., .2
XY = {}; [XY.update(q) for q in sites(d, g)]; ids = sorted(XY); lon, lat = (np.array([XY[i][k] for i in ids]) for k in (0, 1)); DIST = np.hypot((lon[:, None] - lon) * 111.2 * np.cos(np.radians(20.8)), (lat[:, None] - lat) * 111.2)


def rain(lon, lat):                                            # the year's rainfall at places, mm; off the land the nearest within 2.5 km, else nan
    h = [float(next(l).split()[1]) for l in [open(atlas)] for _ in range(6)]; A = np.loadtxt(atlas, skiprows=6, dtype=np.float32); A[A == h[5]] = np.nan; out = []
    for x, y in zip(lon, lat):
        r, c = int(round(len(A) - 1 - ((y - h[3]) / h[4] - .5))), int(round((x - h[2]) / h[4] - .5)); v = np.nan
        for w in (0, 2, 5, 10):
            q = A[max(r - w, 0):r + w + 1, max(c - w, 0):c + w + 1]
            if q.size and np.isfinite(q).any(): v = float(np.nanmean(q)); break
        out.append(v)
    return np.array(out)
def measured():                                                # the share of wet days at each gauge (days of Hawaii's time, known for 22 hours or wet)
    f = d + '/wetdays.npy'
    if os.path.exists(f): return np.load(f)
    a = sites(d, g)[0]; J = json.load(open(d + '/gauges.json'))['p']; O = checked(d, g); O.update({i: {h: float(v) for h, v in J[i].items() if v not in (None, '', 'M', 'None')} for i in a if i in J}); skip = {f'{t + k * 24 * H:%Y-%m-%d}' for t in SETS['later'] for k in range(-1, 7)}; out = np.full(len(ids), np.nan)
    for j, i in enumerate(ids):
        D = {}
        for h, v in O.get(i, {}).items():
            k = f'{dt.datetime.strptime(h, "%Y-%m-%d %H") - 10 * H:%Y-%m-%d}'
            if k not in skip: q = D.setdefault(k, [0, 0]); q[0] += 1; q[1] += v >= .01
        q = [w > 0 for n, w in D.values() if w > 0 or n >= 22]; out[j] = np.mean(q) if len(q) >= 60 else np.nan
    np.save(f, out); return out
def usual(sets):
    s, n = np.zeros(len(ids)), np.zeros(len(ids))
    for run in sorted({run_at(t) for q in sets.split(',') for t in SETS[q]}):
        f = f'{d}/nbm/{run:%Y%m%d%H}.npz'
        if not os.path.exists(f): continue
        z = np.load(f); at = {i: k for k, i in enumerate(z['ids'])}; j = [at[i] for i in ids]
        for k in z.files:
            if k != 'ids' and (lambda a, b: b - a == 12 and a >= 12 and b <= 144)(*map(int, k.split(','))): v = z[k][j].astype(float); q = np.isfinite(v); s[q] += lg(v[q]); n[q] += 1
    return s / np.maximum(n, 1)
R = np.log(rain(lon, lat)); M = measured(); good = np.isfinite(R) & np.isfinite(M); Z_ = lg(np.where(good, M, .5)); LINE = np.polyfit(R[good], Z_[good], 1)
def wet(own):
    K = np.exp(-.5 * (DIST / KM) ** 2) * good
    if not own: np.fill_diagonal(K, 0)
    return np.polyval(LINE, R) + K @ np.where(good, Z_ - np.polyval(LINE, R), 0) / (K.sum(1) + PULL)
def rows(sets): T = Hd_days(sets); return T[(T[:, 2] >= 2) & np.isfinite(R)[T[:, 1].astype(int)]]
Hd_days = lambda s: np.concatenate([np.load(f'{d}/days_{q}.npy') for q in s.split(',')])
U, OWN, NONE = usual(SETS_), wet(True), wet(False)
def X(T, W, way='plain'):
    c = T[:, 1].astype(int); n, l, s = lg(T[:, 5]), np.minimum(T[:, 14], 2), T[:, 3] / 24; q = [n, Hd.all_(T), l, l * n, s, W[c], U[c]]
    if way == 'day and night apart': q += [s * W[c], s * U[c]]
    return np.column_stack(q + [np.ones(len(T))])
fit = lambda Z, y: minimize(lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean() + 1e-5 * (w ** 2).sum(), Z.T @ (sig(z) - y) / len(y) + 2e-5 * w))(Z @ w), np.zeros(Z.shape[1]), jac=True, method='L-BFGS-B').x
clip = lambda p, T: np.minimum(np.maximum(p, T[:, 7]), np.maximum(np.minimum(T[:, 8], 1), T[:, 7])); now_ = lambda T: np.maximum(T[:, 5], T[:, 7])      # the site: the NBM's, not under the highest of its hours


def tell(T, S, wetness):
    y = T[:, 4]; c = T[:, 1].astype(int); r = wetness[c]; u, di = np.unique(T[:, 0], return_inverse=True); pick = np.random.default_rng(1).integers(0, len(u), (2000, len(u)))
    P = [(nm, np.isin(T[:, 2], k)) for nm, k in (('all', (2, 3, 4, 5, 6)), ('tomorrow', (2,)), ('its night', (5,)), ('days 2 to 5', (3, 4)), ('their nights', (6,)))] + [(f'rain on {100 * lo:.0f}-{100 * min(hi, 1):.0f}% of days', (r >= lo) & (r < hi)) for lo, hi in ((0, .15), (.15, .3), (.3, .5), (.5, .7), (.7, 1.01))] + [(i, c == ids.index(i)) for i in ('PHNL', 'PHKO', 'PHOG', 'PHNY', 'PHMK', 'PHLI', 'PHTO')]
    for nm, q in P:
        if not q.any(): continue
        n = np.bincount(di[q], minlength=len(u)); B = None; o = f'{nm:24s} fell {100 * y[q].mean():3.0f}'
        for k, p in S.items():
            s = np.bincount(di[q], ((p - y) ** 2)[q], len(u)); B = s if B is None else B; e = (s - B)[pick].sum(1) / n[pick].sum(1); o += f' | {k} said {100 * p[q].mean():3.0f} Brier {s.sum() / n.sum():.4f}' + (f' [{np.percentile(e, 2.5):+.4f}, {np.percentile(e, 97.5):+.4f}]' if s is not B else '')
        print(o)
    for k, p in S.items(): f = p >= .5; pl = np.bincount(c, p - y) / np.maximum(np.bincount(c), 1); print(f'{k}: said/fell', *[f'{100 * p[q].mean():.0f}/{100 * y[q].mean():.0f}' for lo, hi in ((0, .1), (.1, .3), (.3, .5), (.5, .7), (.7, .9), (.9, 1.01)) for q in [(p >= lo) & (p < hi)] if q.sum() > 30], f'at 50%: POD {(f & (y > 0)).sum() / y.sum():.2f} FAR {1 - (f & (y > 0)).sum() / f.sum():.2f} bias {f.sum() / y.sum():.2f}; by place, off by {100 * np.sqrt((pl[np.bincount(c) > 0] ** 2).mean()):.0f} points')


if __name__ == '__main__':
    T = rows(SETS_); y = T[:, 4]; far = np.bincount(T[:, 1].astype(int), y, len(ids)) / np.maximum(np.bincount(T[:, 1].astype(int), minlength=len(ids)), 1)
    if what == 'dev':
        u, di = np.unique(T[:, 0], return_inverse=True); fo = (np.random.default_rng(3).permutation(len(u)) % 6)[di]; S = {'the site': now_(T)}
        for way in ('plain', 'day and night apart'):
            A, B = X(T, OWN, way), X(T, NONE, way); S[way + ', at a gauge'], S[way + ', with none'] = np.zeros(len(T)), np.zeros(len(T))
            for i in range(6): w = fit(A[fo != i][::3], y[fo != i][::3]); q = fo == i; S[way + ', at a gauge'][q], S[way + ', with none'][q] = sig(A[q] @ w), sig(B[q] @ w)
        S = {k: clip(p, T) if k != 'the site' else p for k, p in S.items()}; tell(T, S, far)
    else:
        w = fit(X(T, OWN), y); V = rows(mine[5]); print('THE TEST: logit(chance), logit(its hours together), lead, lead x logit(chance), length, wet, usual, 1:', w.round(4).tolist(), 'line', LINE.round(4).tolist()); tell(V, {'the site': now_(V), 'at a gauge': clip(sig(X(V, OWN) @ w), V), 'with none': clip(sig(X(V, NONE) @ w), V)}, far)
