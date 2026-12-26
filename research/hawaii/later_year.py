"""Hours 2 to 6 of the Hawaii picture on accuracy.py's year of cases, from the models that are archived: the NBM's hourly chance and amount, and GFS; with where the radar's storms would have gone. (The RRFS is kept for two days only: later.py.)

    python research/hawaii/later_year.py get DIR dev|held [PART/OF] | score DIR            DIR as accuracy.py; a model run counts as out 1.2 hours (NBM) or 4.5 hours (GFS) after its start
Truth and scores as accuracy.py. Weights on the development dates; the held-out dates scored with them."""
import sys, os, glob, json, datetime as dt, numpy as np, cv2; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from accuracy import *
L2 = (150, 180, 240, 300, 360); S3G = 'https://noaa-gfs-bdp-pds.s3.amazonaws.com'


def more(t):
    g = G.Grid(A); K = {dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S'): k for d in {(t + dt.timedelta(minutes=m)).date() for m in (0, 365)} for k in G.re.findall(r'<Key>([^<]+)</Key>', G.http(f'{G.MRMS}?list-type=2&max-keys=1000&prefix=HAWAII/PrecipFlag_00.00/{d:%Y%m%d}/').decode())}; dn = lambda a: cv2.resize(a, (V.W, V.H), interpolation=cv2.INTER_AREA); o = {}
    n = (t - dt.timedelta(minutes=72)).replace(minute=0); q = t - dt.timedelta(minutes=270); q = q.replace(hour=q.hour // 6 * 6, minute=0)
    for m in L2:
        w = t + dt.timedelta(minutes=m); u = min(K, key=lambda x: abs(x - w))
        if abs(u - w) > dt.timedelta(minutes=3): return None
        _, v, on = g.mrms(G.http(G.MRMS + K[u]), False); o[f'truth{m}'] = dn(on(cv2.blur((v > 0).astype(np.float32), (3, 3))).clip(0, 1)) * 200
        e = -(-int((w - n).total_seconds()) // 3600); U = f'{G.NBM}/blend.{n:%Y%m%d}/{n:%H}/core/blend.t{n:%H}z.core.f{e:03d}.hi.grib2'; I = G.http(U + '.idx').decode().splitlines(); o[f'n{m}'] = dn(g.model(G.message(G.http, U, rf':APCP:surface:{e - 1}-{e} hour acc fcst:prob >0.254', I), 0.)) * 2
        h = round((w - q).total_seconds() / 3600); b = G.message(G.http, f'{S3G}/gfs.{q:%Y%m%d}/{q:%H}/atmos/gfs.t{q:%H}z.pgrb2.0p25.f{h:03d}', rf':PRATE:surface:{h} hour fcst'); import pygrib; x = np.asarray(pygrib.fromstring(b).values, np.float32) * 3600; X, Y = np.meshgrid(((g.lon % 360) / .25).astype(np.float32), ((90 - g.lat) / .25).astype(np.float32)); o[f'g{m}'] = np.sqrt(dn(cv2.remap(x, X, Y, cv2.INTER_LINEAR)).clip(0, 25)) * 50
    return {k: np.rint(v).clip(0, 255).astype(np.uint8) for k, v in o.items()}


if __name__ == '__main__':
    F.use(*A['size']); cv2.setNumThreads(1); d = sys.argv[2]
    if sys.argv[1] == 'get':
        p = sys.argv[3]; k, n = map(int, sys.argv[4].split('/')); os.makedirs(f'{d}/{p}2', exist_ok=True)
        for f in sorted(glob.glob(f'{d}/{p}/2*.npz'))[k::n]:
            o = f.replace(f'/{p}/', f'/{p}2/')
            if os.path.exists(o): continue
            try:
                x = more(dt.datetime.strptime(os.path.basename(f)[:12], '%Y%m%d%H%M'))
                if x: np.savez_compressed(o + '.t.npz', **x); os.replace(o + '.t.npz', o)
            except Exception as e: print(os.path.basename(f), type(e).__name__, str(e)[:90], flush=True)
    else:
        from scipy.optimize import minimize
        def tab(p):
            o = []
            for f in sorted(glob.glob(f'{d}/{p}2/2*.npz')):
                a, b = np.load(f.replace(f'/{p}2/', f'/{p}/')), np.load(f); k = a['cov'] > 0; k[np.arange(k.shape[0]) % 4 != 0] = False; k[:, np.arange(k.shape[1]) % 4 != 0] = False; r = seen(a['moved120'] / 200.).astype(np.float32); r = [lg(spread(r, 40))[k], lg(spread(r, 90))[k]]
                for m in L2: o.append(np.column_stack([np.full(k.sum(), int(os.path.basename(f)[:8])), np.full(k.sum(), m), (b[f'truth{m}'] >= 40)[k], *r, lg(b[f'n{m}'][k] / 200.), (b[f'g{m}'][k] / 50.), lg(np.full(k.sum(), (b[f'n{m}'] / 200.)[a['cov'] > 0].mean()))]).astype(np.float32))
            return np.concatenate(o)
        D, H = tab('dev'), tab('held'); print(len(np.unique(D[:, 0])), 'development days,', len(np.unique(H[:, 0])), 'held out'); W = {'none': [], 'NBM': [5], 'GFS': [6], 'NBM + GFS': [5, 6], 'radar carried': [3, 4], 'all': [3, 4, 5, 6]}
        def design(T, c): u = ((T[:, 1] - 150) / 210)[:, None]; X = T[:, c]; return np.column_stack([X, X * u, u])
        out = {}
        for n, c in W.items():
            X, y = design(D, c), D[:, 2]; s = X.std(0) + 1e-6; Z = X / s; f = lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean() + 1e-5 * (w[:-1] ** 2).sum(), np.append(Z.T @ (1 / (1 + np.exp(-z)) - y) / len(y) + 2e-5 * w[:-1], (1 / (1 + np.exp(-z)) - y).mean())))(Z @ w[:-1] + w[-1]); w = minimize(f, np.append(np.zeros(X.shape[1]), -3.), jac=True, method='L-BFGS-B').x; out[n] = (np.append(w[:-1] / s, w[-1]).tolist(), c)
        json.dump(out, open(d + '/later.json', 'w')); y = H[:, 2]; u = np.unique(H[:, 0]); pick = np.random.default_rng(1).integers(0, len(u), (3000, len(u)))
        for a, b in ((150, 180), (240, 360)):
            k0 = (H[:, 1] >= a) & (H[:, 1] <= b); N = np.array([(k0 & (H[:, 0] == x)).sum() for x in u]); print(f'held out, {a} to {b} minutes, falling at {100 * y[k0].mean():.2f}%'); base = None
            for n, (w, c) in {**out, 'first guess': (None, None)}.items():
                P = np.clip(.5 / (1 + np.exp(-H[:, 5])), 0, 1) if w is None else 1 / (1 + np.exp(-(design(H, c) @ np.array(w[:-1]) + w[-1]))); S = np.array([((P - y) ** 2)[k0 & (H[:, 0] == x)].sum() for x in u]); base = S if base is None else base; e = 1e3 * (S - base)[pick].sum(1) / N[pick].sum(1); t = np.quantile(P[k0], 1 - y[k0].mean()); h = (P[k0] >= t) & (y[k0] > 0); hi = P[k0] >= .3
                print(f'   {n:14s} Brier x1000 {1e3 * S.sum() / N.sum():.2f} [{np.percentile(e, 2.5):+.2f},{np.percentile(e, 97.5):+.2f}] | drawing as much as fell, CSI {h.sum() / ((P[k0] >= t) | (y[k0] > 0)).sum():.2f} | stated 30% or more: {hi.sum()} places, fell {100 * y[k0][hi].mean() if hi.any() else float("nan"):.0f}%')
