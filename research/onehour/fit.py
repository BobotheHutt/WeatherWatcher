"""One calculation for the map after 2 hours and the hours H+2 to H+5 (docs/RESEARCH.md section 57): the hour's chance made from the map's own chance P (pipeline/field.py), against what was live (RESEARCH 49 and 53).

    python research/onehour/fit.py dev  DIR          forms compared on the development dates, each date scored by a fit without it; writes DIR/coef.json (the form FORM on all development dates)
    python research/onehour/fit.py held DIR          the held-out dates, scored once with DIR/coef.json

Truth, as RESEARCH 49 and 53: 0.01 in or more measured in the hour; where the NBM's types are mostly snow (share 0.5 or more), precipitation falling at the hourly report. The chance is (1 - share) x the rain fit + share x the snow
fit. Forms: P the map's chance alone; PN with the NBM's hourly chance too, PF with its chance of falling snow toward snow; one: rain by P, snow the map's chance itself (its mean over the hour)."""
import sys, os, re, csv, io, json, gzip, glob, datetime as dt, numpy as np
from scipy.optimize import minimize
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..')); import t3
FORM = 'one'; lg = lambda p: np.log(np.clip(p, .005, .995) / (1 - np.clip(p, .005, .995))); RX = re.compile('RA|SN|DZ|PL|IC|GS|SG|GR|UP'); ST = [s['id'] for s in t3.stations()]; _F = {}
C = ('date', 'k', 'y', 'snow', 'sw', 'live', 'nbm', 'fall', 'pmax', 'pmean', 'pnear', 'emax', 'enear', 'w')


def falling(d):                                               # {hour (UTC): 1 falling, 0 not, nan no report} at the stations, by the report nearest the hour (15 minutes)
    if d not in _F:
        ix = {(('K' + s) if len(s) == 3 else s): i for i, s in enumerate(ST)}; o, best = {}, {}
        for r in csv.DictReader(io.StringIO(gzip.decompress(open(f'{t3.OUT}/wx_{d:%Y%m%d}.csv.gz', 'rb').read()).decode())):
            i = ix.get(r['station_id'])
            if i is None: continue
            t = dt.datetime.fromisoformat(r['observation_time'][:19]); h = (t + dt.timedelta(minutes=30)).replace(minute=0, second=0); q = abs((t - h).total_seconds()) / 60
            if q > 15 or q >= best.get((h, i), 99): continue
            best[h, i] = q; o.setdefault(h, np.full(len(ST), np.nan, np.float32))[i] = bool(RX.search(r['wx_string']))
        _F[d] = o
    return _F[d]


def rows(f):
    z = np.load(f); t0 = dt.datetime.fromisoformat(str(z['t0'])); d = dt.datetime.strptime(os.path.basename(f)[:8], '%Y%m%d').date(); A = np.load(f'{t3.OUT}/amt_{d:%Y%m%d}.npz'); ta = dt.datetime.fromisoformat(str(A['t0'])); T, S, P, V = z['T'], z['S'], z['P'], z['V']; h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1); o = []
    for k in range(1, 5):
        a = (h1 - t0).total_seconds() / 60 + 60 * k
        if not z['fit'][k]: continue
        i = np.flatnonzero((T >= a - 5) & (T <= a + 65)); i = i if len(i) else [int(np.argmin(np.abs(T - a - 60)))]; s = np.flatnonzero((S >= a) & (S < a + 60)); p = P[i][:, 0]; e = h1 + dt.timedelta(hours=k + 1); h = round((e - ta).total_seconds() / 3600)
        val = (lambda c: np.where(c > 0, (c.astype(np.float32) - 1) / 20 - .125, 0).clip(0, 1).max(0)); em, en = (val(V[s][:, 0]), val(V[s][:, 1])) if len(s) else (np.zeros(p.shape[1]),) * 2
        sw = np.where(z['sw'][k] == 255, 0, z['sw'][k]) / 100; sn = sw >= .5; y = np.where(sn, falling(d).get(e, np.full(len(ST), np.nan)), np.where(np.isfinite(A['amt'][h]), A['amt'][h] >= .01, np.nan)); u = z['ok'] & (p >= 0).all(0) & (z['live'][k] != 255) & np.isfinite(y); n = u.sum()
        o.append(np.column_stack([np.full(n, d.toordinal()), np.full(n, k), y[u], sn[u], sw[u], z['live'][k][u] / 100, z['nbm'][k][u] / 100, np.where(z['fall'][k] == 255, 0, z['fall'][k])[u] / 100, p.max(0)[u], p.mean(0)[u], P[i][:, 1].max(0)[u], em[u], en[u], np.full(n, len(s) / 12)]))
    return np.concatenate(o) if o else np.zeros((0, len(C)))


def design(R, form):
    form = 'P' if form == 'one' else form
    q = lambda n: R[:, C.index(n)]; w = q('w'); B = [lg(q('pmean')), lg(q('pmax'))] + ([lg(q('pnear'))] if 'n' in form else []) + ([lg(q('nbm'))] if 'N' in form else []); E = [w, w * lg(q('enear'))]
    if 'F' in form: B.append(lg((1 - q('sw')) * q('nbm') + q('sw') * q('fall')))      # the NBM's chance, toward snow its chance that snow is falling (RESEARCH 53)
    return np.column_stack([*B, *E])


def fit(X, y, up):                                            # logistic; every weight but the step share's is held at 0 or more, so that a stronger map never lowers the hour
    m, s = X.mean(0), X.std(0) + 1e-9; Z = np.column_stack([(X - m) / s, np.ones(len(X))])
    def f(w): z = Z @ w; p = 1 / (1 + np.exp(-z)); return np.logaddexp(0, z).sum() - y @ z + 1.5 * (w[:-1] ** 2).sum(), Z.T @ (p - y) + 3 * np.append(w[:-1], 0)
    w = minimize(f, np.zeros(Z.shape[1]), jac=True, method='L-BFGS-B', bounds=[(0, None) if u else (None, None) for u in up] + [(None, None)]).x; c = w[:-1] / s; return np.append(c, w[-1] - c @ m)


def train(R, form): X = design(R, form); up = [True] * X.shape[1]; up[-2] = False; sn = R[:, 3] > 0; return {'rain': fit(X[~sn], R[~sn, 2], up), 'snow': fit(X[sn], R[sn, 2], up)}
def give(R, c, form):
    if form == 'one': s = R[:, 4]; X = design(R, 'P'); b = np.asarray(c['rain']); return (1 - s) / (1 + np.exp(-(X @ b[:-1] + b[-1]))) + s * R[:, C.index('pmean')]
    X = design(R, form); g = lambda b: 1 / (1 + np.exp(-(X @ b[:-1] + b[-1]))); s = R[:, 4]; return (1 - s) * g(np.asarray(c['rain'])) + s * g(np.asarray(c['snow']))
def table(d): return np.concatenate([rows(f) for f in sorted(glob.glob(d + '/2???????????.npz'))])


def report(R, Q):
    y, D = R[:, 2], R[:, 0]; u = np.unique(D); rng = np.random.default_rng(1); pick = rng.integers(0, len(u), (4000, len(u)))
    for nm, m in (('all', np.ones(len(R), bool)), ('rain', R[:, 3] == 0), ('snow', R[:, 3] > 0), *((f'rain H+{k + 1}', (R[:, 3] == 0) & (R[:, 1] == k)) for k in range(1, 5)), *((f'snow H+{k + 1}', (R[:, 3] > 0) & (R[:, 1] == k)) for k in range(1, 5))):
        if not m.any(): continue
        n = np.array([(m & (D == d)).sum() for d in u]); print(f'{nm:9s} n {m.sum():7d} wet {y[m].mean():.3f} | Brier', end='')
        L = np.array([((R[m & (D == d), 5] - y[m & (D == d)]) ** 2).sum() for d in u])
        for q, p in Q.items():
            s = np.array([((p[m & (D == d)] - y[m & (D == d)]) ** 2).sum() for d in u]); b = ((s - L)[pick].sum(1)) / n[pick].sum(1); print(f'  {q} {s.sum() / n.sum():.5f}' + ('' if q == 'live' else f' [{np.percentile(b, 2.5):+.5f},{np.percentile(b, 97.5):+.5f}]'), end='')
        print()
    B = [0, .02, .05, .1, .2, .3, .5, .7, 1.01]
    for nm, m in (('rain', R[:, 3] == 0), ('snow', R[:, 3] > 0)):
        for q, p in Q.items(): print(nm, q, 'stated: observed (n)', '  '.join(f'{a:.2f}: {y[m & (p >= a) & (p < b)].mean():.3f} ({(m & (p >= a) & (p < b)).sum()})' for a, b in zip(B, B[1:]) if (m & (p >= a) & (p < b)).any()))
        hv = m & (R[:, 9] >= .3); print(f'{nm} where the map is drawn half solid or more (mean P of the hour 0.3 or more), n {hv.sum()}, observed {y[hv].mean():.2f}: chance under 10% at', {q: round(float((p[hv] < .1).mean()), 3) for q, p in Q.items()})


if __name__ == '__main__':
    part, d = sys.argv[1:3]; R = table(f'{d}/{part}'); print(part, len(R), 'rows', len(np.unique(R[:, 0])), 'dates')
    if part == 'dev':
        u = np.unique(R[:, 0]); Q = {'live': R[:, 5], 'P itself': R[:, 9]}
        for form in ('one', 'P', 'PN', 'PF'):
            p = np.zeros(len(R))
            for q in range(6): te = np.isin(R[:, 0], u[q::6]); p[te] = give(R[te], train(R[~te], form), form)
            Q[form] = p
        report(R, Q); c = train(R, FORM)
        b = c['rain']; print('rain, the map half solid all hour (P = 0.3): the hour at least', round(1 / (1 + np.exp(-((b[0] + b[1]) * lg(.3) + b[-1]))), 3)); del c['snow']
        json.dump({'form': FORM, **{k: [round(float(x), 5) for x in v] for k, v in c.items()}, 'rows': len(R), 'dates': len(u)}, open(d + '/coef.json', 'w')); print(json.load(open(d + '/coef.json')))
    else: c = json.load(open(d + '/coef.json')); report(R, {'live': R[:, 5], 'one': give(R, c, c['form'])})
