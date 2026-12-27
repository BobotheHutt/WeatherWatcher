"""Alaska's amounts of the first 6 hours (docs/RESEARCH.md section 76): the site's rule (the NBM's amount times our chance over the NBM's, at least 0.01 in and 0.1 in of snow in an hour drawn wet) against others.

    WW_AREA=puertorico python research/daychance/amounts.py gauges DIR | get DIR PART/OF | dev DIR | test DIR WAY        DIR as alaska.py, its moments, its days to fit on and its test days
Truth: the melted amount at the airports that measure any, the hours H to H+5 together (IEM hourlyprecip; a gauge catches too little snow in wind, so the sizes are judged by the liquid of all, and snowfall by section 72's readings)."""
import sys, os, importlib.util as iu; mine = sys.argv[1:]; sys.argv = ['x', 'none', mine[1]]; HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); from score import *; m_ = iu.spec_from_file_location('ak_', HERE + '/alaska.py'); K = iu.module_from_spec(m_); m_.loader.exec_module(K); what, d, REST = mine[0], mine[1], mine[2:]
import csv, io, time


def get(k, n):
    import pygrib, pyproj; os.makedirs(d + '/amt', exist_ok=True); S = json.load(open(d + '/sites.json')); q = None
    for f in sorted(glob.glob(d + '/case/2*.npz'))[k::n]:
        o = f.replace('/case/', '/amt/')
        if os.path.exists(o): continue
        z = np.load(f); P = np.array([S[i] for i in z['ids']]); run = K.run_at(dt.datetime.strptime(os.path.basename(f)[:12], '%Y%m%d%H%M')); h0 = dt.datetime.fromisoformat(str(z['t0'])).replace(minute=0, second=0, microsecond=0); a = int((h0 - run) / H); R = {}
        try:
            for h in range(a + 1, a + 7):
                u = f'{G.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{h:03d}.ak.grib2'; I = G.http(u + '.idx').decode().splitlines()
                for nm in ('APCP', 'ASNOW'):
                    try: m = pygrib.fromstring(G.message(G.http, u, rf':{nm}:surface:{h - 1}-{h} hour acc fcst:$', I))
                    except StopIteration: continue
                    v = np.asarray(np.ma.filled(m.values, np.nan), np.float32)
                    if q is None: p = pyproj.Proj(m.projparams); la, lo = m.latlons(); (x0, y0), (x1, y1), (px, py) = p(lo[0, 0], la[0, 0]), p(lo[-1, -1], la[-1, -1]), p(P[:, 0], P[:, 1]); q = np.rint((py - y0) / (y1 - y0) * (v.shape[0] - 1)).astype(int), np.rint((px - x0) / (x1 - x0) * (v.shape[1] - 1)).astype(int)
                    R[f'{nm}{h - a - 1}'] = v[q] / (25.4 if nm == 'APCP' else .0254)
            np.savez(o + '.t.npz', **R); os.replace(o + '.t.npz', o)
        except Exception as x: print(run, type(x).__name__, str(x)[:100], flush=True)


if what == 'gauges':
    L = sorted(json.load(open(d + '/sites.json')))
    for y in (2025, 2026):
        for k in range(0, len(L), 40):
            f = f'{d}/pr_{y}_{k}.csv'
            if not os.path.exists(f): b = G.http(f"https://mesonet.agron.iastate.edu/cgi-bin/request/hourlyprecip.py?network=AK_ASOS&{'&'.join('station=' + i for i in L[k:k + 40])}&year1={y}&month1=1&day1=1&year2={y + 1}&month2=1&day2=1&tz=UTC&lalo=0&st=0"); open(f, 'wb').write(b); print(y, k, len(b), b[:120], flush=True); time.sleep(2)
elif what == 'get': get(*map(int, REST[0].split('/')))
if what in ('get', 'gauges'): sys.exit()


def load_(part):
    P = collections.defaultdict(dict)
    for f in glob.glob(d + '/pr_*.csv'):
        for r in csv.reader(open(f)):
            if len(r) == 4 and r[2][:2] == '20' and r[3] not in ('', 'None', 'M'): P[r[0]][r[2][:13]] = float(r[3])
    good = {i for i, v in P.items() if len(v) > 4000 and sum(v.values()) > 2}; out = []      # an airport that measures any
    for t in K.SETS[part]:
        f, g = (f'{d}/{q}/{t:%Y%m%d%H%M}.npz' for q in ('case', 'amt'))
        if not (os.path.exists(f) and os.path.exists(g)): continue
        z, y = dict(np.load(f)), dict(np.load(g)); run = K.run_at(t); h0 = dt.datetime.fromisoformat(str(z['t0'])).replace(minute=0, second=0, microsecond=0); a = int((h0 - run) / H)
        if any(f'APCP{k}' not in y or f'ASNOW{k}' not in y or f'n{a + k}_{a + k + 1}' not in z for k in range(6)): continue
        for c, i in enumerate(z['ids']):
            v = [P[i].get(f'{h0 + k * H:%Y-%m-%d %H}') for k in range(6)] if i in good else [None]
            if None in v or max(v) > 3: continue
            out.append([int(f'{t:%Y%m%d}'), c, sum(v), *[z['C'][max(k - 1, 0)][c] for k in range(6)], *[z[f'n{a + k}_{a + k + 1}'][c] for k in range(6)], *[max(float(y[f'APCP{k}'][c]), 0) for k in range(6)], *[max(float(y[f'ASNOW{k}'][c]), 0) for k in range(6)]])
    T = np.array(out, float); return T[np.isfinite(T).all(1)], len(good)


def any_():                                                   # the NBM's chance of 0.01 in turned into one of anything falling, on the days to fit on (later.py's rows): so that like is set against like
    T = np.load(f'{d}/later_fit.npy'); T = T[T[:, 3] <= 5]; return minimize(lambda w: (lambda z: np.logaddexp(0, z).mean() - (T[:, 4] * z).mean())(lg(T[:, 5]) * w[0] + w[1]), [1., 0.], method='BFGS').x
def ways(T):
    p, n, q, s = (T[:, 3 + 6 * k:9 + 6 * k] for k in range(4)); wet = (p >= .47) & (np.arange(6) < 3); w = any_(); m = sig(lg(n) * w[0] + w[1]); snowy = s > 3 * q; r0 = np.where(n >= .01, p / np.maximum(n, .01), 1); r1 = p / m
    old = np.where(wet, np.maximum(q, .01), q * r0); olds = np.where(wet, np.maximum(s, np.where(snowy, .1, 0)), s * r0); o = {'the site': (old, olds), 'the NBM as it is': (q, s), 'the site without the least amounts': (np.where(wet, q, q * r0), np.where(wet, s, s * r0)), 'like for like': (q * r1, s * r1)}
    for c in (1.5, 2): o[f'like for like, at most {c} times'] = (q * np.minimum(r1, c), s * np.minimum(r1, c))
    o['half like for like'] = (q * np.sqrt(r1), s * np.sqrt(r1)); return {k: (a.sum(1), b.sum(1)) for k, (a, b) in o.items()}
def say2(T, W, tag):
    y = T[:, 2]; u = np.unique(T[:, 0]); pick = np.random.default_rng(1).integers(0, len(u), (3000, len(u))); print(f'{tag}: {len(T)} six-hour sums, {len(u)} days, {100 * (y >= .01).mean():.0f}% with 0.01 in or more, measured {y.sum():.1f} in'); B = Ab = None; sq = lambda a: np.sqrt(np.maximum(a, 0))
    for n, (q, s) in W.items():
        day = lambda e: np.array([e[T[:, 0] == x].sum() for x in u]); N = day(np.ones(len(T))); E, A2 = day((sq(q) - sq(y)) ** 2), day(abs(q - y)); B = E if B is None else B; Ab = A2 if Ab is None else Ab; ci = lambda a, b: np.percentile((a - b)[pick].sum(1) / N[pick].sum(1), [2.5, 97.5]); a, b = ci(E, B), ci(A2, Ab); hit = lambda c: (lambda f, o: f'{(f & o).sum() / max((f | o).sum(), 1):.2f}')(q >= c, y >= c)
        print(f'  {n:36s} total {q.sum() / y.sum():.2f} of measured | mean abs. error {A2.sum() / N.sum():.4f} [{b[0]:+.4f}, {b[1]:+.4f}] | of the roots, squared {1000 * E.sum() / N.sum():.2f} [{1000 * a[0]:+.2f}, {1000 * a[1]:+.2f}] | CSI at 0.02, 0.05, 0.1 in {hit(.02)} {hit(.05)} {hit(.1)} | snow {s.sum() / W["the NBM as it is"][1].sum():.2f} of the NBM')


print("the NBM of any falling:", any_().round(4).tolist()); T, g = load_('fit' if what == 'dev' else 'test'); W = ways(T); W = W if what == 'dev' else {k: v for k, v in W.items() if k in ('the site', 'the NBM as it is', *REST)}; print(g, 'airports measure any'); p = T[:, 3:9].mean(1)
for tag, k in (('all', p >= 0), ('where our chance is 30% or more', p >= .3), ('under it', p < .3), ('cold half (October to April)', np.isin(T[:, 0] // 100 % 100, (10, 11, 12, 1, 2, 3, 4)))): say2(T[k], {n: (a[k], b[k]) for n, (a, b) in W.items()}, tag)
