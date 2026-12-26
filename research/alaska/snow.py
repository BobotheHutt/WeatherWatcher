"""Alaska's snow on the ground and snowfall of the past 24 to 72 hours: HRRR-Alaska, and HRRR-Alaska corrected by the stations around (RESEARCH 72).

    python research/alaska/snow.py stations DIR | get DIR PART/OF | gfs DIR | depth DIR | depth_test DIR | fit DIR | test DIR      (fit, test: the snowfall)
Fixed before any score: winters 2024-25 and 2025-26, October to May; development the 8th and 22nd, the test, once, the 1st and 15th. Truth: the morning readings of the day (ACIS: observers and airports; depth also SNOTEL's daily value). Depth: HRRR-Alaska's at 18 UTC; snowfall of 24 h: the sum of its 0 to 3 hour amounts of 8 runs, 18 UTC to 18 UTC.
A station is always predicted from the others only. Correction: the stations' differences on a scale that is nearly the size itself when small and its logarithm when large (asinh), spread by kriging; compared with HRRR alone and with the nearest station."""
import sys, os, json, datetime as dt, concurrent.futures as cf, urllib.request as u, numpy as np; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import region as G, now as Nw
DAYS = lambda D: [d for y in (2024, 2025) for m in (10, 11, 12, 1, 2, 3, 4, 5) for q in D for d in [dt.date(y + (m < 9), m, q)]]; DEV, TEST = DAYS((8, 22)), DAYS((1, 15)); HR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'


def stations(d):
    A = json.load(open(d + '/acis.json'))['data']; f = lambda v: 0.05 if v == 'T' else float(v) if v not in ('M', 'S', '') and v[-1] not in 'AS' else None; t0 = dt.date(2024, 10, 1); S, V = {}, {}
    for x in A:
        k = x['meta']['sids'][0].split()[0]
        if x['meta'].get('elev') is None or 'll' not in x['meta']: continue
        S[k] = [*x['meta']['ll'], x['meta']['elev'] * .3048, 'obs']; V[k] = {str(t0 + dt.timedelta(days=i)): [f(q[0]), f(q[1])] for i, q in enumerate(x['data']) if t0 + dt.timedelta(days=i) in {t for D in DEV + TEST for t in (D, D - dt.timedelta(days=1), D - dt.timedelta(days=2))}}
    L = json.loads(u.urlopen('https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/stations?stationTriplets=*:AK:SNTL&elements=SNWD&activeOnly=true', timeout=60).read())
    for i in range(0, len(L), 20):
        q = ','.join(x['stationTriplet'] for x in L[i:i + 20]); R = json.loads(u.urlopen(f'https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data?stationTriplets={q}&elements=SNWD&duration=DAILY&beginDate=2024-10-01&endDate=2026-06-01', timeout=120).read())
        for r in R: x = next(z for z in L if z['stationTriplet'] == r['stationTriplet']); k = r['stationTriplet'].split(':')[0]; S[k] = [x['longitude'], x['latitude'], x['elevation'] * .3048, 'snotel']; V[k] = {v['date'][:10]: [None, v.get('value')] for e in r['data'] for v in e['values'] if dt.date.fromisoformat(v['date'][:10]) in DEV + TEST}
    T_ = [k for k in S if S[k][3] == 'snotel']; twin = [k for k in S if S[k][3] == 'obs' and any(np.hypot((S[k][0] - S[q][0]) * 111.2 * np.cos(np.radians(S[k][1])), (S[k][1] - S[q][1]) * 111.2) < 3 and abs(S[k][2] - S[q][2]) < 80 for q in T_)]; S = {k: v for k, v in S.items() if k not in twin}; V = {k: V[k] for k in S}; print(len(twin), 'entries of ACIS are SNOTEL sites: left out')
    json.dump({'st': S, 'v': V}, open(d + '/st.json', 'w')); print(len(S), 'stations,', sum(v[3] == 'snotel' for v in S.values()), 'SNOTEL')


def get(d, k, n):
    import pygrib, pyproj; J = json.load(open(d + '/st.json'))['st']; ids = sorted(J); X = np.array([J[i][:2] for i in ids]); os.makedirs(d + '/m', exist_ok=True); at = {}
    def pt(b):
        m = pygrib.fromstring(b); z = np.ma.filled(m.values, np.nan)
        if not at: p = pyproj.Proj(m.projparams); la, lo = m.latlons(); (x0, y0), (x1, y1), (x, y) = p(lo[0, 0], la[0, 0]), p(lo[-1, -1], la[-1, -1]), p(X[:, 0], X[:, 1]); at['i'] = np.rint((x - x0) / (x1 - x0) * (z.shape[1] - 1)).astype(int), np.rint((y - y0) / (y1 - y0) * (z.shape[0] - 1)).astype(int); at['z'] = None
        i, j = at['i']; ok = (i >= 0) & (j >= 0) & (i < z.shape[1]) & (j < z.shape[0]); o = np.full(len(ids), np.nan); o[ok] = z[j[ok], i[ok]]; return o * 39.3701
    for D in sorted(DEV + TEST)[k::n]:
        f = f'{d}/m/{D:%Y%m%d}.json'
        if os.path.exists(f) or D > dt.date(2026, 6, 1): continue
        T = dt.datetime(D.year, D.month, D.day, 18); one = lambda q: G.message(G.http, f'{HR}/hrrr.{q[0]:%Y%m%d}/alaska/hrrr.t{q[0]:%H}z.wrfsfcf{q[1]:02d}.ak.grib2', q[2])
        try:
            Q = [(T, 0, r':SNOD:surface:')] + [(T - dt.timedelta(hours=3 * h), 3, r':ASNOW:surface:0-3 hour acc') for h in range(1, 9)]
            with cf.ThreadPoolExecutor(4) as ex: B = list(ex.map(one, Q))
            P = [pt(b) for b in B]; json.dump({'depth': np.round(P[0], 3).tolist(), 'snow': np.round(np.sum(P[1:], 0), 3).tolist(), 'ids': ids}, open(f, 'w'), allow_nan=True)
        except Exception as e: print(D, type(e).__name__, str(e)[:80], flush=True)


def gfs(d):                                                   # the global model's snow depth at 18 UTC at the stations, beside HRRR's
    import pygrib, cv2; J = json.load(open(d + '/st.json'))['st']; ids = sorted(J); X = np.array([J[i][:2] for i in ids])
    def one(D):
        try: m = pygrib.fromstring(G.message(G.http, f'{G.GFS}/gfs.{D:%Y%m%d}/18/atmos/gfs.t18z.pgrb2.0p25.f000', r':SNOD:surface:')); z = np.float32(np.ma.filled(m.values, 0)); return str(D), np.round(cv2.remap(z, np.float32((X[:, 0] % 360) / .25)[None], np.float32((90 - X[:, 1]) / .25)[None], cv2.INTER_LINEAR)[0] * 39.3701, 3).tolist()
        except Exception as e: print(D, str(e)[:60]); return str(D), None
    with cf.ThreadPoolExecutor(4) as ex: json.dump({'ids': ids, 'v': dict(ex.map(one, sorted(DEV + TEST)))}, open(d + '/gfs.json', 'w'))


if __name__ == '__main__':
    what, d = sys.argv[1:3]
    if what == 'stations': stations(d)
    elif what == 'gfs': gfs(d)
    elif what == 'depth' or what == 'depth_test':              # the ways to snow on the ground: a first guess from what is given, then the stations' differences spread
        J = json.load(open(d + '/st.json')); g_ = json.load(open(d + '/gfs.json')); DD = [D for D in (DEV if what == 'depth' else TEST) if os.path.exists(f'{d}/m/{D:%Y%m%d}.json') and g_['v'].get(str(D))]; ids = g_['ids']; X = np.array([J['st'][i][:3] for i in ids], float); n = len(ids); z0 = np.zeros(n); sc = 2.; g = lambda a: np.arcsinh(np.maximum(a, 0) / sc); inv = lambda a: np.maximum(np.sinh(a) * sc, 0)
        Y = np.array([[(lambda q: np.nan if q is None else q)(J['v'][i].get(str(D), [None, None])[1]) for i in ids] for D in DD], float); HM = [dict(zip(m['ids'], m['depth'])) for m in (json.load(open(f'{d}/m/{D:%Y%m%d}.json')) for D in DD)]; H = np.array([[m[i] for i in ids] for m in HM], float); Q = np.array([g_['v'][str(D)] for D in DD], float); el = np.tile(X[:, 2], (len(DD), 1)) / 1000; lat = np.tile(X[:, 1] - 62, (len(DD), 1)); dist = Nw.distance(X[:, 1], X[:, 0], X[:, 1], X[:, 0]); np.fill_diagonal(dist, 1e9)
        near = np.array([[(lambda q: np.nan if not len(q) else y[q[np.argmin(dist[i][q])]])(np.nonzero(np.isfinite(y) & (np.arange(n) != i))[0]) for i in range(n)] for y in Y]); hc = np.minimum(H, 80); one_ = np.ones_like(Y); WAY = {'stations alone': [], 'and elevation': [el], 'GFS': [g(Q)], 'GFS, elevation': [g(Q), el], 'GFS, HRRR to 80 in, elevation': [g(Q), g(hc), el]}; F = json.load(open(d + '/depth.json')) if what == 'depth_test' else {}; W_ = {'HRRR-Alaska': H, 'GFS': Q, 'nearest station': near}
        ok = np.isfinite(Y) & np.isfinite(Q) & np.isfinite(H) & np.isfinite(near)
        def spread(B, p): return np.array([inv(b + Nw.krige(X[:, 1], X[:, 0], X[:, 2], z0, X[:, 1], X[:, 0], X[:, 2], z0, np.where(np.isfinite(y), g(y) - b, np.nan), p, np.arange(n))) for b, y in zip(B, Y)])
        for nm, C in WAY.items():                             # the first guess: least squares on that day's own stations (as it would be live), the place's own among them: one of about 200
            B = np.array([(lambda A, k: A @ np.linalg.lstsq(np.vstack([A[k], np.eye(A.shape[1]) * [0, *[.5] * (A.shape[1] - 1)]]), np.r_[g(y)[k], np.zeros(A.shape[1])], rcond=None)[0])(np.column_stack([one_[t], *[np.nan_to_num(c[t]) for c in C]]), np.isfinite(y)) for t, y in enumerate(Y)])
            if what == 'depth':
                b_ = []
                for La in (60., 150., 400.):
                    for nz in (.3, 1.):
                        for Lz in (250., 800.):
                            for c in (0., 1.): p = dict(a=1., La=La, b=0., Lb=1., c=c, Lc=15., n=nz, Lz=Lz, Lt=1e9); K = spread(B, p); b_.append((float(np.abs(K - Y)[ok].mean()), p, K))
                b_.sort(key=lambda q: q[0]); F[nm] = b_[0][1]; W_['ours: ' + nm] = b_[0][2]
            else: W_['ours: ' + nm] = spread(B, F[nm])
        if what == 'depth': json.dump(F, open(d + '/depth.json', 'w'), indent=1)
        pk = np.random.default_rng(1).integers(0, len(DD), (3000, len(DD)))
        for sel, k in (('all', ok), ('1 in or more measured', ok & (Y >= 1)), ('mountain sensors', ok & np.array([J['st'][i][3] == 'snotel' for i in ids])[None])):
            m = k.sum(1); b = np.where(k, abs(near - Y), 0).sum(1); print(('THE TEST, ' if what == 'depth_test' else '') + sel, len(DD), 'days', int(k.sum()), 'readings, mean', round(float(Y[k].mean()), 1), 'in')
            for q, a in W_.items(): e = np.where(k, abs(a - Y), 0).sum(1); print(f'   {q:42s} off by {e.sum() / m.sum():6.2f} in (bias {(a - Y)[k].mean():+.1f}) against the nearest station [%+.2f,%+.2f]' % tuple(np.percentile((e - b)[pk].sum(1) / m[pk].sum(1), (2.5, 97.5))))
    elif what == 'get': get(d, *map(int, sys.argv[3].split('/')))
    else:
        J = json.load(open(d + '/st.json')); DD = [D for D in (DEV if what == 'fit' else TEST) if os.path.exists(f'{d}/m/{D:%Y%m%d}.json')]; M = [json.load(open(f'{d}/m/{D:%Y%m%d}.json')) for D in DD]; ids = sorted(J['st']); X = np.array([J['st'][i][:3] for i in ids], float); n = len(ids); z0 = np.zeros(n); dist = Nw.distance(X[:, 1], X[:, 0], X[:, 1], X[:, 0]); np.fill_diagonal(dist, 1e9); F = json.load(open(d + '/fit.json')) if what == 'test' else {}
        for v, nm in ((0, 'snow'),):
            Y = np.array([[(lambda q: np.nan if q is None else q)(J['v'][i].get(str(D), [None, None])[v]) for i in ids] for D in DD], float); H = np.array([[dict(zip(m['ids'], m[nm]))[i] for i in ids] for m in M], float); H = np.maximum(H, 0); sc = 2. if nm == 'depth' else 1.; g = lambda a: np.arcsinh(a / sc); inv = lambda a: np.maximum(np.sinh(a) * sc, 0)
            E = g(Y) - g(H); bad = np.abs(E) > (3 if nm == 'depth' else 9); E[bad] = np.nan; best = []; near = np.array([[(lambda q: np.nan if not len(q) else y[q[np.argmin(dist[i][q])]])(np.nonzero(np.isfinite(y) & (np.arange(n) != i))[0]) for i in range(n)] for y in Y])
            def ours(p, sh): return np.array([inv(g(h) + sh * Nw.krige(X[:, 1], X[:, 0], X[:, 2], z0, X[:, 1], X[:, 0], X[:, 2], z0, e, p, np.arange(n))) if np.isfinite(e).sum() > 4 else h for h, e in zip(H, E)])
            if what == 'fit':
                for La in (40., 80., 150., 300.):
                    for nz in (.3, 1., 2.):
                        for Lz in (300., 1000.):
                            for c in (0., 1.): p = dict(a=1., La=La, b=0., Lb=1., c=c, Lc=15., n=nz, Lz=Lz, Lt=1e9); K = ours(p, 1.); best += [(float(np.nanmean(abs(inv(g(H) + sh * (g(K) - g(H))) - Y))), sh, p) for sh in (.6, .8, 1.)]
                best.sort(key=lambda q: q[0]); F[nm] = {'share': best[0][1], 'fit': best[0][2]}; print(nm, [(round(b[0], 3), b[1], b[2]['La'], b[2]['n'], b[2]['Lz'], b[2]['c']) for b in best[:3]])
            O = ours(F[nm]['fit'], F[nm]['share']); W_ = {'HRRR-Alaska': H, 'nearest station': near, 'corrected': O}; ok = np.all([np.isfinite(q) for q in (*W_.values(), Y)], 0); u_ = np.arange(len(DD)); pk = np.random.default_rng(1).integers(0, len(DD), (3000, len(DD))); say = {}
            for sel, k in (('all', ok), ('where some was measured', ok & (Y >= 1)), ('mountain sensors', ok & np.array([J['st'][i][3] == 'snotel' for i in ids])[None])):
                if not k.sum(): continue
                s = {q: np.where(k, abs(a - Y), 0).sum(1) for q, a in W_.items()}; m = k.sum(1); b = s['HRRR-Alaska']; print(f"{'THE TEST ' if what == 'test' else ''}{nm}, {sel}: {len(DD)} days, {k.sum()} readings, mean {Y[k].mean():.1f} in |", ' | '.join(f'{q} off by {a.sum() / m.sum():.2f} (bias {(W_[q] - Y)[k].mean():+.2f})' + ('' if q == 'HRRR-Alaska' else ' [%+.2f,%+.2f]' % tuple(np.percentile((a - b)[pk].sum(1) / m[pk].sum(1), (2.5, 97.5)))) for q, a in s.items()))
        if what == 'fit': json.dump(F, open(d + '/fit.json', 'w'), indent=1)
