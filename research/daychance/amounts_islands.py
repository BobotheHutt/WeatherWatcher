"""Hawaii's and Puerto Rico's amounts of the first 6 hours (docs/RESEARCH.md section 83): the site's rule (the NBM's amount times our chance over the NBM's, at least 0.01 in in an hour drawn wet; section 48's, tested in the lower 48 alone) against others.

    WW_AREA=hawaii python research/daychance/amounts_islands.py get DIR GAUGES SETS | rows DIR GAUGES SETS | dev DIR SETS | test DIR SETS SET WAY        DIR, GAUGES, SETS as score.py
Truth: the gauges' and airports' amounts, the hour of the issue and the 5 after together; every gauge from the others only, as the chances were made."""
import sys, os; mine = sys.argv[1:]; sys.argv = ['x', 'none', mine[1]]; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from score import *; import concurrent.futures as cf; from get import run_at, A; what, d, REST = mine[0], mine[1], mine[2:]


def get(g, sets):
    import pygrib, threading; a, b = sites(d, g); P = {**a, **b}; ids = sorted(P); lo, la = (np.array([P[i][k] for i in ids]) for k in (0, 1)); os.makedirs(d + '/amt', exist_ok=True); at, lock = {}, threading.Lock()
    def one(t):
        run = run_at(t); k0 = int((t.replace(minute=0) - run) / H); o = f'{d}/amt/{t:%Y%m%d%H}.npz'; R = []
        if os.path.exists(o): return
        try:
            for h in range(k0 + 1, k0 + 7):
                b = G.message(G.http, f'{G.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{h:03d}.{A["nbm"]}.grib2', rf':APCP:surface:{h - 1}-{h} hour acc fcst:$')
                with lock:
                    q = pygrib.fromstring(b); v = np.float32(np.ma.filled(q.values, np.nan))
                    if v.shape not in at: y, x = q.latlons(); x = np.where(x > 180, x - 360, x); at[v.shape] = np.argmin(abs(y[:, 0][None] - la[:, None]), 1), np.argmin(abs(x[0][None] - lo[:, None]), 1)
                R.append(v[at[v.shape]] / 25.4)
            np.savez(o + '.t.npz', q=np.stack(R)); os.replace(o + '.t.npz', o)
        except Exception as e: print(t, type(e).__name__, str(e)[:80], flush=True)
    with cf.ThreadPoolExecutor(24) as ex: list(ex.map(one, [t for s in sets.split(',') for t in SETS[s]]))
    print(len(glob.glob(d + '/amt/2*.npz')), 'kept')


def rows(g, part):                                            # day, place, measured, our chance x 6, the NBM's x 6, its amount x 6
    T = rows_(d, g, part); a, b = sites(d, g); J = json.load(open(d + '/gauges.json'))['p']; O = checked(d, g); O.update({i: {h: float(v) for h, v in J[i].items() if v not in (None, '', 'M', 'None')} for i in a if i in J}); ids = sorted({**a, **b}); p = np.zeros(len(T))
    for k in range(5):
        for h in np.unique(T[:, 16]): q = (T[:, 1] == k) & (T[:, 16] == h); p[q] = G.ground(k, inp(T[q]), int(h)) if q.any() else 0
    M = {}; [M.setdefault((int(r[0]), int(r[16] - 1 - r[1]) % 24), {}).setdefault(int(r[14]), {}).__setitem__(int(r[1]), float(v)) for r, v in zip(T, p)]; TS = {(int(np.float32(int(f'{t:%Y%m%d}'))), t.hour): t for t in SETS[part]}; out = []
    for (day, hr), P in M.items():
        t = TS.get((day, hr)); f, n = t and f'{d}/amt/{t:%Y%m%d%H}.npz', t and f'{d}/nbm/{run_at(t):%Y%m%d%H}.npz'
        if not t or not (os.path.exists(f) and os.path.exists(n)): continue
        Q = np.load(f)['q']; z = np.load(n); at = {i: j for j, i in enumerate(z['ids'])}; h0 = t.replace(minute=0); k0 = int((h0 - run_at(t)) / H)
        if any(f'{k0 + k},{k0 + k + 1}' not in z.files for k in range(6)): continue
        N = np.stack([z[f'{k0 + k},{k0 + k + 1}'] for k in range(6)])
        for c, v in P.items():
            y = [O.get(ids[c], {}).get(f'{h0 + k * H:%Y-%m-%d %H}') for k in range(6)]
            if len(v) == 5 and None not in y and max(y) <= 6: out.append([int(f'{t:%Y%m%d}'), c, sum(y), *[v[max(k - 1, 0)] for k in range(6)], *N[:, at[ids[c]]], *np.maximum(Q[:, c], 0)])
    X = np.array(out, float); X = X[np.isfinite(X).all(1)]; np.save(f'{d}/amt_{part}.npy', X); print(part, len(X), 'sums')


def ways(T, w=None):
    p, n, q = (T[:, 3 + 6 * k:9 + 6 * k] for k in range(3)); wet = (p >= .47) & (np.arange(6) < 3); r = np.where(n >= .01, p / np.maximum(n, .01), 1); m = p / sig(w[0] * lg(n) + w[1]); mean = lambda c: (c * np.ones(6)); o = {'the site': np.where(wet, np.maximum(q, .01), q * r), 'the NBM as it is': q, 'the site without the least amount': q * r}
    for c in (1, 1.5, 2, 3): o[f'at most {c:g} times'] = q * np.minimum(r, c)
    for c in (1.5, 3): o[f'against the NBM as it comes true, at most {c:g} times'] = q * np.minimum(m, c)
    o['half (the root)'] = q * np.sqrt(np.minimum(r, 9)); o['half, at most 1.5 times'] = q * np.minimum(np.sqrt(r), 1.5); o['our chance times its usual amount'] = p * w[2]; o['half its usual, half the NBM\'s'] = .5 * p * w[2] + .5 * q * np.minimum(r, 1.5); return {k: v.sum(1) for k, v in o.items()}
load = lambda s, f='amt': np.concatenate([np.load(f'{d}/{f}_{q}.npy') for q in s.split(',')])
def true_(s): L = load(s, 'later'); L = L[L[:, 3] <= 5]; A_ = load(s); return np.append(minimize(lambda w: (lambda z: np.logaddexp(0, z).mean() - (L[:, 4] * z).mean())(lg(L[:, 5]) * w[0] + w[1]), [1., 0.], method='BFGS').x, A_[:, 2].sum() / A_[:, 3:9].sum())      # the NBM's chance as it comes true; the amount an hour of chance 1 comes to


def tell(T, W, tag):
    y = T[:, 2]; u, di = np.unique(T[:, 0], return_inverse=True); pick = np.random.default_rng(1).integers(0, len(u), (3000, len(u))); N = np.bincount(di); sq = lambda a: np.sqrt(np.maximum(a, 0)); B = Ab = None; print(f'{tag}: {len(T)} six-hour sums, {len(u)} days, {100 * (y >= .01).mean():.0f}% with 0.01 in or more, measured {y.sum():.0f} in')
    for n, q in W.items():
        E, A2 = np.bincount(di, (sq(q) - sq(y)) ** 2), np.bincount(di, abs(q - y)); B = E if B is None else B; Ab = A2 if Ab is None else Ab; ci = lambda a, b: np.percentile((a - b)[pick].sum(1) / N[pick].sum(1), [2.5, 97.5]); a, b = ci(E, B), ci(A2, Ab); hit = lambda c: (lambda f, o: f'{(f & o).sum() / max((f | o).sum(), 1):.2f}')(q >= c, y >= c)
        print(f'  {n:52s} total {q.sum() / y.sum():.2f} | mean abs. error {A2.sum() / N.sum():.4f} [{b[0]:+.4f}, {b[1]:+.4f}] | roots squared {1000 * E.sum() / N.sum():.2f} [{1000 * a[0]:+.2f}, {1000 * a[1]:+.2f}] | CSI 0.02, 0.1, 0.25 in {hit(.02)} {hit(.1)} {hit(.25)}')


if __name__ == '__main__':
    if what == 'get': get(REST[0], REST[1])
    elif what == 'rows': [rows(REST[0], s) for s in REST[1].split(',')]
    else:
        w = true_(REST[0]); print('the NBM as it comes true, and the usual amount:', w.round(4).tolist()); T = load(REST[0] if what == 'dev' else REST[1]); W = ways(T, w); W = W if what == 'dev' else {k: v for k, v in W.items() if k in ('the site', 'the NBM as it is', REST[2])}; p, n = T[:, 3:9].mean(1), T[:, 9:15].mean(1); A_ = load(REST[0]); r = np.bincount(A_[:, 1].astype(int), A_[:, 2], 400) / np.maximum(np.bincount(A_[:, 1].astype(int), minlength=400), 1); r = r[T[:, 1].astype(int)]; mid = np.median(r)
        for tag, k in (('all', p >= 0), ('our chance 30% or more', p >= .3), ('under it', p < .3), ('ours over the NBM\'s', p > n), ('ours under it', p <= n), ('the drier half of the places', r <= mid), ('the wetter half', r > mid)): tell(T[k], {a: b[k] for a, b in W.items()}, tag)
