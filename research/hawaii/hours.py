"""The chance of rain of each hour H+1 to H+5 in Hawaii, made from the map's own chance (pipeline/region.py), against the NBM's hourly chance, which the site shows. Truth: 0.01 in or more measured in the hour at an airport (IEM p01i).

    python research/hawaii/hours.py gauges DIR | get DIR dev|held|more PART/OF | fit DIR | held DIR | more DIR        DIR as accuracy.py (its cases)
Development: the 8th and 22nd of 2026, each day scored by a fit without it; held out: the 15th, once; `more`, the 15ths of 2025, scored once with the same weights because 12 days were too few to tell. The issue's own hour is left out."""
import csv, io, urllib.request; from accuracy import *; from scipy.optimize import minimize
IEM = 'https://mesonet.agron.iastate.edu'


def gauges(d):
    st = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(G.http(IEM + '/geojson/network/HI_ASOS.geojson'))['features']}; o = {}
    for r in csv.DictReader(io.StringIO(G.http(f"{IEM}/cgi-bin/request/hourlyprecip.py?network=HI_ASOS&{'&'.join('station=' + i for i in st)}&year1=2025&month1=1&day1=1&year2=2026&month2=12&day2=17&tz=UTC&lalo=0&st=0").decode())):
        o.setdefault(r['station'], {})[r['valid'][:13]] = r['precip_in']
    json.dump({'st': {k: st[k] for k in o}, 'p': o}, open(d + '/gauges.json', 'w')); print({k: len(v) for k, v in o.items()})


def rows(d, part, k, n):
    g = json.load(open(d + '/gauges.json')); ids = sorted(i for i in g['st'] if g['st'][i][0] > A['west']); os.makedirs(f'{d}/{part}h', exist_ok=True)
    L = sorted(glob.glob(f'{d}/{part}/2*.npz')) if part != 'more' else [f'{d}/more/2025{m:02d}15{h:02d}{(m * 7 + h) % 60:02d}.npz' for m in range(1, 13) for h in (2, 8, 14, 20)]
    for f in L[k::n]:
        o = f.replace(f'/{part}/', f'/{part}h/')
        if os.path.exists(o): continue
        try:
            R = G.Area(A, dt.datetime.strptime(os.path.basename(f)[:12], '%Y%m%d%H%M')); w, nn, e, s = R.grid.coords; my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2))
            x = np.array([(g['st'][i][0] - w) / (e - w) * V.W for i in ids]).astype(int); y = np.array([(my(nn) - my(g['st'][i][1])) / (my(nn) - my(s)) * V.H for i in ids]).astype(int); T = np.arange(0, 361, 10)
            np.savez(o + '.t.npz', t0=R.t0.isoformat(), T=T, P=np.stack([R.chance(max(int(t), 1))[y, x] for t in T]), NT=R.NT, N=np.stack([q[y, x] for q in R.NP]), seen=R.seen[y, x]); os.replace(o + '.t.npz', o)
        except Exception as e: print(os.path.basename(f), type(e).__name__, str(e)[:90], flush=True)


def table(d, part):
    g = json.load(open(d + '/gauges.json')); ids = sorted(i for i in g['st'] if g['st'][i][0] > A['west']); out = []
    for f in sorted(glob.glob(f'{d}/{part}h/2*.npz')):
        z = np.load(f); t0 = dt.datetime.fromisoformat(str(z['t0'])); h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1)
        for k in range(5):
            a = h1 + dt.timedelta(hours=k); m = (a - t0).total_seconds() / 60; q = (z['T'] >= m - 5) & (z['T'] <= m + 65); N = z['N'][int(np.argmin(abs(z['NT'] - m - 30)))]
            for i, s in enumerate(ids):
                v = g['p'][s].get(f'{a:%Y-%m-%d %H}')
                if v in (None, '', 'M', 'None') or not (z['seen'][i] > .999): continue
                P = z['P'][q, i]; out.append((int(os.path.basename(f)[:8]), k, float(v) >= .01, P.mean(), P.max(), N[i], i))
    return np.array(out, float)


X_ = {'map': lambda T: [lg(T[:, 3]), lg(T[:, 4])], 'map + NBM': lambda T: [lg(T[:, 3]), lg(T[:, 4]), lg(T[:, 5])]}
def fit(T, n): X = np.column_stack(X_[n](T)); y = T[:, 2]; f = lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean(), np.append(X.T @ (1 / (1 + np.exp(-z)) - y), (1 / (1 + np.exp(-z)) - y).sum()) / len(y)))(X @ w[:-1] + w[-1]); return minimize(f, np.append(np.full(X.shape[1], .3), -1.), jac=True, method='L-BFGS-B', bounds=[(0, None)] * X.shape[1] + [(None, None)]).x
def use(T, n, w): return 1 / (1 + np.exp(-(np.column_stack(X_[n](T)) @ np.array(w[:-1]) + w[-1])))
def say(T, S, tag):
    D = T[:, 0]; u = np.unique(D); y = T[:, 2]; pick = np.random.default_rng(1).integers(0, len(u), (4000, len(u))); print(tag, len(T), 'station hours,', len(u), f'days, rain in {100 * y.mean():.1f}%')
    for nm, K in (('all', T[:, 1] < 9), ('H+1', T[:, 1] == 0), ('H+2 to H+5', T[:, 1] > 0)):
        N = np.array([((D == x) & K).sum() for x in u]); b = np.array([(((T[:, 5] - y) ** 2) * K)[D == x].sum() for x in u])
        for n, p in S.items():
            s = np.array([(((p - y) ** 2) * K)[D == x].sum() for x in u]); e = (s - b)[pick].sum(1) / N[pick].sum(1); h = (p >= .3) & (y > 0) & K; F_ = (p >= .3) & K; O = (y > 0) & K
            print(f'  {nm:11s}{n:10s} Brier {s.sum() / N.sum():.5f} [{np.percentile(e, 2.5):+.5f},{np.percentile(e, 97.5):+.5f}] mean stated {100 * p[K].mean():.1f}% | at 30%: CSI {h.sum() / max((F_ | O).sum(), 1):.3f} POD {h.sum() / max(O.sum(), 1):.2f} FAR {1 - h.sum() / max(F_.sum(), 1):.2f} bias {F_.sum() / max(O.sum(), 1):.2f}')


if __name__ == '__main__':
    F.use(*A['size']); cv2.setNumThreads(1); what, d = sys.argv[1:3]
    if what == 'gauges': gauges(d)
    elif what == 'get': rows(d, sys.argv[3], *map(int, sys.argv[4].split('/')))
    elif what == 'fit':
        T = table(d, 'dev'); S = {'NBM (now)': T[:, 5]}
        for n in X_:
            S[n] = np.zeros(len(T))
            for x in np.unique(T[:, 0]): S[n][T[:, 0] == x] = use(T[T[:, 0] == x], n, fit(T[T[:, 0] != x], n))
        say(T, S, 'development'); W = {n: fit(T, n).round(5).tolist() for n in X_}; print(W); json.dump(W, open(d + '/hours.json', 'w'))
    else: T = table(d, what); W = json.load(open(d + '/hours.json')); say(T, {'NBM (now)': T[:, 5], **{n: use(T, n, W[n]) for n in X_}}, 'held out' if what == 'held' else 'more held out')
    if what in ('fit', 'held', 'more'):                               # does it contradict the map? the map draws nothing in the hour (its chance under 10% all through) and the words say 30%, 50% or more; and how often it then rained
        for n, p in (('NBM (now)', T[:, 5]), *((n, use(T, n, W[n])) for n in X_)):
            e = T[:, 4] < .1; print(f'  {n:10s} map empty in {100 * e.mean():.0f}% of the hours; of those', ', '.join(f'{t:.0%} or more: {100 * (p[e] >= t).mean():.1f}% (rained in {100 * T[e & (p >= t), 2].mean() if (e & (p >= t)).any() else float("nan"):.0f}% of {(e & (p >= t)).sum()})' for t in (.3, .5)), f'| rained in {100 * T[e, 2].mean():.1f}% of the empty hours')
