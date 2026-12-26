"""Hours 2 to 6 of the Hawaii picture: the RRFS and the NBM's hourly chance as they would have been there, and what the radars saw. python research/hawaii/later.py get DIR 2026-12-24T03 2026-12-25T18 | score DIR
Every hour an issue at :26 (the RRFS run of two hours before: a run is out after about 1.5 hours). RRFS files are kept for two days, so this is what there is."""
import sys, os, glob, datetime as dt, numpy as np, cv2, concurrent.futures as cf; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import region as G, radarfield as F, radarmap as V
A = G.AREAS['hawaii']; LEADS = (150, 180, 210, 240, 300, 360); KM = 1.14


def case(t0):
    g = G.Grid(A); r = t0.replace(minute=0) - dt.timedelta(hours=2); o = {}; dn = lambda a: cv2.resize(a, (V.W, V.H), interpolation=cv2.INTER_AREA)
    for m in LEADS:
        w = t0 + dt.timedelta(minutes=m); q = round((w - r).total_seconds() / 900) * 15; f = -(-q // 60); u = f'{G.NOMADS}/rrfs.{r:%Y%m%d}/{r:%H}/rrfs.t{r:%H}z.2dfld.2p5km.subh.f{f:03d}.hi.grib2'; o[f'z{m}'] = np.maximum(dn(g.model(G.message(G.nomads, u, rf':REFC:.*:{q // 60} hour fcst' if q % 60 == 0 else rf':REFC:.*:{q} min fcst'), -20.)), 0)
        n = t0.replace(minute=0) - dt.timedelta(hours=1); e = -(-int((w - n).total_seconds()) // 3600); o[f'n{m}'] = dn(g.model(G.message(G.http, f'{G.NBM}/blend.{n:%Y%m%d}/{n:%H}/core/blend.t{n:%H}z.core.f{e:03d}.hi.grib2', rf':APCP:surface:{e - 1}-{e} hour acc fcst:prob >0.254'), 0.))
        for d in (0, 1, 2, 3):
            K = G.re.findall(r'<Key>([^<]+)</Key>', G.http(f'{G.MRMS}?list-type=2&max-keys=2&prefix=HAWAII/PrecipFlag_00.00/{w + dt.timedelta(minutes=d):%Y%m%d}/MRMS_PrecipFlag_00.00_{w + dt.timedelta(minutes=d):%Y%m%d-%H%M}').decode())
            if K: _, v, on = g.mrms(G.http(G.MRMS + K[0]), False); o[f'truth{m}'] = dn(on(cv2.blur((v > 0).astype(np.float32), (3, 3))).clip(0, 1)); o['cov'] = dn((on(v) > -2.5).astype(np.float32)); break
    return {k: np.rint(v * (200 if k[0] == 't' or k == 'cov' else 2)).clip(0, 255).astype(np.uint8) for k, v in o.items()}


if __name__ == '__main__':
    F.use(*A['size']); cv2.setNumThreads(1); d = sys.argv[2]; os.makedirs(d, exist_ok=True)
    if sys.argv[1] == 'get':
        a, b = [dt.datetime.fromisoformat(x) for x in sys.argv[3:5]]
        def go(t):
            f = f'{d}/{t:%Y%m%d%H%M}.npz'
            if os.path.exists(f): return
            try: np.savez_compressed(f + '.t.npz', **case(t)); os.replace(f + '.t.npz', f)
            except Exception as e: print(t, type(e).__name__, str(e)[:100], flush=True)
        with cf.ThreadPoolExecutor(3) as ex: list(ex.map(go, [a + dt.timedelta(hours=h, minutes=26) for h in range(int((b - a).total_seconds() // 3600) + 1)]))
    else:
        from scipy.optimize import minimize; C = [dict(np.load(f)) | {'t': os.path.basename(f)[:10]} for f in sorted(glob.glob(d + '/2*.npz'))]; lg = lambda p: np.log(np.clip(p, .002, .998) / (1 - np.clip(p, .002, .998))); sp = lambda a, km: cv2.GaussianBlur(a.astype(np.float32), (0, 0), km / KM * V.SC); print(len(C), 'issues')
        X, Y, H = {n: [] for n in ('rrfs', 'nbm', 'both', 'guess', 'none')}, [], []
        for c in C:
            for m in LEADS:
                k = c['cov'] > 100; k[::2] = False; k[:, ::2] = False; z = c[f'z{m}'] / 2 >= G.ECHO; a, b, e = sp(z, 11)[k], sp(z, 40)[k], c[f'n{m}'][k] / 200; X['rrfs'].append(np.column_stack([lg(a), lg(b)])); X['nbm'].append(lg(e)[:, None]); X['both'].append(np.column_stack([lg(a), lg(b), lg(e)])); X['guess'].append((.5 * a + .5 * e)[:, None]); X['none'].append(np.zeros((k.sum(), 1))); Y.append((c[f'truth{m}'] >= 40)[k]); H.append(np.full(k.sum(), int(c['t'][:10]) // 6))
        X = {n: np.concatenate(v) for n, v in X.items()}; Y = np.concatenate(Y).astype(float); H = np.concatenate(H); print('falling at %.2f%%' % (100 * Y.mean())); q = np.unique(H)
        for n in X:                                           # each quarter of a day scored by weights fitted on the others (they are not independent: a first look, not a test)
            P = np.zeros(len(Y))
            if n == 'guess': P = X[n][:, 0]
            else:
                for i in range(3):
                    te = np.isin(H, q[i::3]); T = X[n][~te]; y = Y[~te]; f = lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean(), np.append(T.T @ (1 / (1 + np.exp(-z)) - y), (1 / (1 + np.exp(-z)) - y).sum()) / len(y)))(T @ w[:-1] + w[-1]); w = minimize(f, np.append(np.full(T.shape[1], .3), -1.), jac=True, method='L-BFGS-B', bounds=[(0, None)] * T.shape[1] + [(None, None)]).x; P[te] = 1 / (1 + np.exp(-(X[n][te] @ w[:-1] + w[-1])))
            h = lambda t: ((P >= t) & (Y > 0)).sum(); t = np.quantile(P, 1 - Y.mean()); print(f'{n:6s} Brier x1000 {1e3 * ((P - Y) ** 2).mean():.2f} | drawing as much as fell: CSI {h(t) / ((P >= t) | (Y > 0)).sum():.3f} | stated 10 to 30%: fell {100 * Y[(P >= .1) & (P < .3)].mean():.0f}%, 30% or more: {100 * Y[P >= .3].mean() if (P >= .3).any() else float("nan"):.0f}% ({(P >= .3).sum()})')
