"""The first two hours of the Hawaii picture (pipeline/region.py) on a year of days. Development: the 8th and 22nd of every month of 2026; held out: the 15th; 02, 08, 14 and 20 UTC and some minutes.

    python research/hawaii/accuracy.py get DIR dev|held [PART/OF]      per case: where something falls in the newest scan (the MRMS precipitation flag, 2 km), carried along the storms' motion to each lead, and what the radars then saw
    python research/hawaii/accuracy.py dev DIR | held DIR              the scores; `dev` also chooses the spread and the shares and writes DIR/fit.json

Truth: something falls in at least 0.2 of the 2 km cell. Baselines: the newest scan left where it is, and the share of the time something falls there at all."""
import sys, os, json, glob, datetime as dt, numpy as np, cv2; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import region as G, radarfield as F, radarmap as V
LEADS = (15, 30, 45, 60, 90, 120); AREA = os.environ.get('WW_AREA', 'hawaii'); A = G.AREAS[AREA]; KM = 1.14 if AREA == 'hawaii' else 1.16                     # km a pixel of 1 km at 20.5 N


def case(t):
    R = G.Area(A, t, models=False); o = {'now': R.P[-1], 'cov': cv2.resize(R.cov.astype(np.uint8), (V.W, V.H), interpolation=cv2.INTER_NEAREST)}; g = R.grid; L = {}
    for d in {(R.t0 + dt.timedelta(minutes=m)).date() for m in (0, 125)}: L.update({dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S'): k for k in G.re.findall(r'<Key>([^<]+)</Key>', G.http(f'{G.MRMS}?list-type=2&max-keys=1000&prefix={A["mrms"]}/PrecipFlag_00.00/{d:%Y%m%d}/').decode())})
    for m in LEADS:
        w = R.t0 + dt.timedelta(minutes=m); u = min(L, key=lambda q: abs(q - w))
        if abs(u - w) > dt.timedelta(minutes=3): return None
        f, v, on = g.mrms(G.http(G.MRMS + L[u]), False); o[f'truth{m}'] = cv2.resize(on(cv2.blur((v > 0).astype(np.float32), (3, 3))).clip(0, 1), (V.W, V.H), interpolation=cv2.INTER_AREA); o[f'moved{m}'] = cv2.remap(R.P[-1], *R.back(m, V.SC), cv2.INTER_LINEAR)
    return {k: np.rint(np.asarray(v) * (200 if k != 'cov' else 1)).astype(np.uint8) for k, v in o.items()}


seen = lambda p: V.ss(p, .05, .3); lg = lambda p: np.log(np.clip(p, .002, .998) / (1 - np.clip(p, .002, .998)))
def load(d): return [{k: np.load(f)[k] for k in np.load(f).files} | {'day': os.path.basename(f)[:8]} for f in sorted(glob.glob(d + '/2*.npz'))]
def spread(a, km): return cv2.GaussianBlur(a, (0, 0), max(km / KM * V.SC, .3))


def score(C, ways, tag):
    rng = np.random.default_rng(1); days = np.array([c['day'] for c in C]); u = np.unique(days); pick = rng.integers(0, len(u), (3000, len(u)))
    for m in LEADS:
        S = {n: [] for n in ways}; q = []
        for c in C:
            k = c['cov'] > 0; y = (c[f'truth{m}'] >= 40).astype(np.float32); q.append([y[k].sum(), k.sum()])
            for n, f in ways.items(): p = f(c, m); b = lambda a: cv2.blur(np.where(k, a, 0).astype(np.float32), (13, 13)); fo, oo = b(p >= .3), b(y); h = ((p >= .3) & (y > 0) & k).sum(); S[n].append([((p - y) ** 2)[k].sum(), h, ((p >= .3) & k).sum(), ((fo - oo) ** 2)[k].sum(), (fo ** 2 + oo ** 2)[k].sum()])
        q = np.array(q, float); by = lambda a: np.stack([np.asarray(a, float)[days == x].sum(0) for x in u]); Q = by(q); s0 = by(S[list(ways)[0]]); print(f'{tag} {m:3d} min, falling at {100 * q[:, 0].sum() / q[:, 1].sum():.2f}%')
        for n in ways:
            s = by(S[n]); t, o = s.sum(0), Q.sum(0); e = ((s - s0)[pick, 0].sum(1) / Q[pick, 1].sum(1)) * 1e3; print(f'    {n:22s} Brier x1000 {1e3 * t[0] / o[1]:.3f} [{np.percentile(e, 2.5):+.3f},{np.percentile(e, 97.5):+.3f}] | at 30%: CSI {t[1] / (t[2] + o[0] - t[1]):.3f} POD {t[1] / o[0]:.2f} FAR {1 - t[1] / max(t[2], 1):.2f} bias {t[2] / o[0]:.2f} FSS 30 km {1 - t[3] / t[4]:.3f}')


if __name__ == '__main__':
    F.use(*A['size']); cv2.setNumThreads(1); what, d = sys.argv[1:3]
    if what == 'get':
        part = sys.argv[3]; k, n = map(int, (sys.argv[4] if len(sys.argv) > 4 else '0/1').split('/')); D = [dt.datetime(2026, m, x, h, (m * 7 + h) % 60) for m in range(1, 13) for x in ((8, 22) if part == 'dev' else (15,)) for h in (2, 8, 14, 20)]; os.makedirs(f'{d}/{part}', exist_ok=True)
        for t in D[k::n]:
            f = f'{d}/{part}/{t:%Y%m%d%H%M}.npz'
            if os.path.exists(f): continue
            try:
                o = case(t)
                if o: np.savez_compressed(f + '.t.npz', **o); os.replace(f + '.t.npz', f)
                else: print(t, 'a scan is missing', flush=True)
            except Exception as e: print(t, type(e).__name__, str(e)[:90], flush=True)
    else:
        C = load(f'{d}/{what}'); mv = lambda c, m: seen(c[f'moved{m}'] / 200.).astype(np.float32); clim = np.mean([np.mean([c[f'truth{m}'] >= 40 for m in LEADS], 0) for c in C], 0).astype(np.float32); print(len(C), 'cases', len({c['day'] for c in C}), 'days')
        if what == 'dev':
            from scipy.optimize import minimize; best = {}
            for m in LEADS:
                r = []
                for km in (2, 4, 7, 11, 16, 22, 30):          # the spread, and the chance it stands for: a logistic on the spread share near and wide
                    X, Y = [], []
                    for c in C: k = (c['cov'] > 0); k[::2] = False; k[:, ::2] = False; a = mv(c, m); X.append(np.column_stack([lg(spread(a, km)[k]), lg(spread(a, 40)[k])])); Y.append((c[f'truth{m}'] >= 40)[k])
                    X, Y = np.concatenate(X), np.concatenate(Y).astype(float); f = lambda w: (lambda z: (np.logaddexp(0, z).mean() - (Y * z).mean(), np.append(X.T @ (1 / (1 + np.exp(-z)) - Y), (1 / (1 + np.exp(-z)) - Y).sum()) / len(Y)))(X @ w[:2] + w[2]); w = minimize(f, np.array([.5, .3, 0.]), jac=True, method='L-BFGS-B', bounds=[(0, None), (0, None), (None, None)]).x; p = 1 / (1 + np.exp(-(X @ w[:2] + w[2]))); r.append((float(((p - Y) ** 2).mean()), km, w.round(4).tolist()))
                best[m] = min(r)[1:]; print(m, 'min: spread', best[m][0], 'km, weights', best[m][1], '| Brier by spread', [f'{1e3 * x[0]:.2f}' for x in r])
            json.dump(best, open(d + '/fit.json', 'w'))
        B = {int(k): v for k, v in json.load(open(d + '/fit.json')).items()}
        def fitted(c, m): km, w = B[m]; a = mv(c, m); return 1 / (1 + np.exp(-(w[0] * lg(spread(a, km)) + w[1] * lg(spread(a, 40)) + w[2])))
        score(C, {'left where it is': lambda c, m: seen(c['now'] / 200.).astype(np.float32), 'how often it falls there': lambda c, m: clim, 'first guess': lambda c, m: spread(mv(c, m), .176 * m), 'fitted': fitted}, what)
