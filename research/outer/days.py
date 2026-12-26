"""Days 1 to 3 in Alaska and Hawaii: temperature, dew point, wind, highs and lows from the NBM, the official forecast (NDFD) and GFS MOS, as RESEARCH 13 for the lower 48.

    python research/outer/days.py mos DIR | get DIR ak|hi PART/OF | fit DIR ak|hi | test DIR ak|hi
Fixed before any score: development, the 8th and 22nd of 2025 and 2026; the test, once, the 1st and 15th; issues at 03 and 15 UTC. NBM: the run of T-3 h, leads 12 to 78 h every 6; official: the newest file named 10 minutes before T; MOS: the run of T-9 h (IEM). Truth: the stations' reports (30 minutes); the day's high 7 AM to 7 PM local
standard time and the night's low 7 PM to 8 AM, from all reports of the period. The NBM's own high and low cover 12 hours from 00 and 12 UTC, in Alaska the wrong ones, so its are those of its temperatures every 3 hours in the period."""
import sys, os, re, io, csv, json, glob, time, datetime as dt, collections, numpy as np, cv2; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import region as G, now as Nw
IEM, ND = 'https://mesonet.agron.iastate.edu', 'https://noaa-ndfd-pds.s3.amazonaws.com'; LEAD = tuple(range(12, 79, 6)); VAR = ('temp', 'dpt', 'wind'); FOLD = {'temp': ('temp', 'YE'), 'dpt': ('td', 'YF'), 'wind': ('wspd', 'YC'), 'mx': ('maxt', 'YG'), 'mn': ('mint', 'YH')}
AREA = {'ak': dict(letter='R', off=-9, sites='ak/tw_*.csv'), 'hi': dict(letter='S', off=-10, sites='gq/tw_*.csv'), 'pr': dict(letter='A', off=-4, sites='pr/g/tw_*.csv')}; iss = lambda D: [dt.datetime(y, m, d, h) for y in (2025, 2026) for m in range(1, 13) for d in D for h in (3, 15) if dt.date(y, m, d) < dt.date(2026, 12, 21)]; DEV, TEST = iss((8, 22)), iss((1, 15))
def sites(d, a):                                              # the airports, {id: [lon, lat, elevation]}
    if a == 'ak': F = json.load(open(d + '/ak/asos.json'))['features']; S = {f['properties']['sid']: (*f['geometry']['coordinates'][:2], f['properties']['elevation'] or 0) for f in F}; S = {k: v for k, v in S.items() if 51 < v[1] < 71.8 and -175.5 < v[0] < -126.5}
    else: S = {k: v[:3] for k, v in json.load(open(d + ('/hiacc' if a == 'hi' else '/pr/d') + '/tsites.json')).items()}
    i = sorted(S); return i, np.array([S[k] for k in i], float)
periods = lambda T, a: [(k, s) for k, h in (('mx', 7), ('mn', 19)) for s in [(lambda b: b if b >= T else b + dt.timedelta(days=1))(T.replace(hour=0) + dt.timedelta(hours=(h - AREA[a]['off']) % 24)) + dt.timedelta(days=j) for j in range(3)]]      # the first three of each that start at or after T; local standard hours


def get(d, a, k, n):
    import pygrib, pyproj; ids, X = sites(d, a); os.makedirs(f'{d}/d13/{a}', exist_ok=True); P = {}
    def pt(m):
        z = np.asarray(np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 9000), np.nan), np.float32); s = (*z.shape, round(m.latitudeOfFirstGridPointInDegrees, 3))
        if s not in P: p = pyproj.Proj(m.projparams); la, lo = m.latlons(); (x0, y0), (x1, y1), (x, y) = p(lo[0, 0], la[0, 0]), p(lo[-1, -1], la[-1, -1]), p(X[:, 0], X[:, 1]); P[s] = np.rint((x - x0) / (x1 - x0) * (z.shape[1] - 1)).astype(int), np.rint((y - y0) / (y1 - y0) * (z.shape[0] - 1)).astype(int)
        j, i = P[s]; ok = (i >= 0) & (j >= 0) & (i < z.shape[0]) & (j < z.shape[1]); o = np.full(len(ids), np.nan, np.float32); o[ok] = z[i[ok], j[ok]]; return o
    F = lambda x: x * 1.8 - 459.67
    for T in sorted(DEV + TEST)[k::n]:
        f = f'{d}/d13/{a}/{T:%Y%m%d%H}.npz'
        if os.path.exists(f): continue
        try:
            R = T - dt.timedelta(hours=3); o = {}; pr = periods(T, a); N = np.full((len(LEAD), 3, len(ids)), np.nan, np.float32); H = np.full((6, len(ids)), np.nan, np.float32); O, OH = N.copy(), H.copy(); import concurrent.futures as cf
            L3 = [L for L in range(0, 91, 3) if (R + dt.timedelta(hours=L + 3)).hour % 3 == 0]
            def msg(L):
                U = f'{G.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{L + 3:03d}.{a}.grib2'
                try: I = G.http(U + '.idx').decode().splitlines()
                except Exception: return L, []
                return L, [G.message(G.http, U, rx, I) for rx in (rf':TMP:2 m above ground:{L + 3} hour fcst:$', rf':DPT:2 m above ground:{L + 3} hour fcst:$', rf':WIND:10 m above ground:{L + 3} hour fcst:$')[:3 if L in LEAD else 1]]
            with cf.ThreadPoolExecutor(4) as ex: B = [x for x in ex.map(msg, L3) if x[1]]
            def hilo(m, A, x):
                v = m.analDate + dt.timedelta(hours=int(m.endStep)); kd = 'mx' if 'ax' in m.name else 'mn'
                for q, (kk, s) in enumerate(pr):
                    if kk == kd and abs((v - (s + dt.timedelta(hours=12.5))).total_seconds()) <= 7 * 3600 and np.isnan(A[q]).all(): A[q] = F(x)
            T3 = {}
            for L, m3 in B:
                for v, b in enumerate(m3):
                    x = pt(pygrib.fromstring(b))
                    if v == 0: T3[L] = F(x)
                    if L in LEAD: N[LEAD.index(L), v] = F(x) if v < 2 else x * 1.943844
            for q, (kk, s) in enumerate(pr): w_ = [T3[L] for L in T3 if s <= T + dt.timedelta(hours=L) <= s + dt.timedelta(hours=12 if kk == 'mx' else 13)]; H[q] = (np.max if kk == 'mx' else np.min)(w_, 0) if len(w_) >= 4 else np.nan
            for v, (fo, w) in FOLD.items() if a != 'pr' else ():      # the official forecast is no part of what is built
                best = None
                for day in (T.date() - dt.timedelta(days=1), T.date()):
                    for key in re.findall(r'<Key>([^<]*)</Key>', G.http(f'{ND}/?list-type=2&prefix=wmo/{fo}/{day:%Y/%m/%d}/{w}{AREA[a]["letter"]}Z98&max-keys=1000').decode()):
                        t = dt.datetime.strptime(key[-12:], '%Y%m%d%H%M')
                        if t <= T - dt.timedelta(minutes=10) and (best is None or t > best[0]): best = (t, key)
                p = f'{d}/d13/{a}_{os.getpid()}.grb'; open(p, 'wb').write(G.http(f'{ND}/{best[1]}'))
                for m in pygrib.open(p):
                    if v in ('mx', 'mn'): hilo(m, OH, pt(m)); continue
                    L = round((m.validDate - T).total_seconds() / 3600)
                    if L in LEAD: x = pt(m); O[LEAD.index(L), VAR.index(v)] = F(x) if v != 'wind' else x * 1.943844
                os.remove(p)
            np.savez(f + '.t.npz', N=N, O=O, H=H, OH=OH); os.replace(f + '.t.npz', f)
        except Exception as e: print(T, type(e).__name__, str(e)[:110], flush=True)


if __name__ == '__main__':
    what, d = sys.argv[1:3]
    if what == 'zero':                                        # the NBM at T itself, of the same run (3 h ahead): its error by the reports then
        import pygrib, pyproj; a = sys.argv[3]; ids, X = sites(d, a); f = f'{d}/d13/{a}_0.json'; import concurrent.futures as cf
        def one(T):
            R = T - dt.timedelta(hours=3); U = f'{G.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f003.{a}.grib2'; o = []
            try: I = G.http(U + '.idx').decode().splitlines(); return T, [G.message(G.http, U, rf':{q}:3 hour fcst:$', I) for q in ('TMP:2 m above ground', 'DPT:2 m above ground', 'WIND:10 m above ground')]
            except Exception as e: print(T, str(e)[:60]); return T, None
        ij = None; O_ = {}
        with cf.ThreadPoolExecutor(8) as ex:
            for T, b in ex.map(one, sorted(DEV + TEST)):
                if b is None: continue
                Z = []
                for v, x in enumerate(b):
                    m = pygrib.fromstring(x); z = np.ma.filled(m.values, np.nan)
                    if ij is None: p = pyproj.Proj(m.projparams); la, lo = m.latlons(); (x0, y0), (x1, y1), (x_, y_) = p(lo[0, 0], la[0, 0]), p(lo[-1, -1], la[-1, -1]), p(X[:, 0], X[:, 1]); j, i = np.rint((x_ - x0) / (x1 - x0) * (z.shape[1] - 1)).astype(int), np.rint((y_ - y0) / (y1 - y0) * (z.shape[0] - 1)).astype(int); ij = i, j, (i >= 0) & (j >= 0) & (i < z.shape[0]) & (j < z.shape[1])
                    i, j, g = ij; q = np.full(len(ids), np.nan); q[g] = z[i[g], j[g]]; Z.append([None if np.isnan(t) else round(float(t * 1.8 - 459.67 if v < 2 else t * 1.943844), 2) for t in q])
                O_[f'{T:%Y%m%d%H}'] = Z
        json.dump(O_, open(f, 'w')); print(len(O_))
    elif what == 'hilo':                                        # the NBM's own high and low, beside the rest: DIR/d13/AREA/x/
        import pygrib, pyproj; a = sys.argv[3]; k_, n_ = map(int, sys.argv[4].split('/')); ids, X = sites(d, a); os.makedirs(f'{d}/d13/{a}_x', exist_ok=True); w = None
        import concurrent.futures as cf
        def one(T):
            f = f'{d}/d13/{a}_x/{T:%Y%m%d%H}.json'
            if os.path.exists(f): return
            try:
                R = T - dt.timedelta(hours=3); o = []
                for L in range(12, 97, 12):
                    U = f'{G.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{L:03d}.{a}.grib2'; I = G.http(U + '.idx').decode().splitlines(); q = next((q for q, l in enumerate(I) if re.search(rf':(TMAX|TMIN):2 m above ground:{L - 12}-{L} hour (max|min) fcst:$', l)), None)
                    if q is None: continue
                    m = pygrib.fromstring(G.http(U, (int(I[q].split(':')[1]), int(I[q + 1].split(':')[1]) - 1 if q + 1 < len(I) else ''))); z = np.ma.filled(m.values, np.nan); p = pyproj.Proj(m.projparams); la, lo = m.latlons(); (x0, y0), (x1, y1), (x, y) = p(lo[0, 0], la[0, 0]), p(lo[-1, -1], la[-1, -1]), p(X[:, 0], X[:, 1]); j, i = np.rint((x - x0) / (x1 - x0) * (z.shape[1] - 1)).astype(int), np.rint((y - y0) / (y1 - y0) * (z.shape[0] - 1)).astype(int); g = (i >= 0) & (j >= 0) & (i < z.shape[0]) & (j < z.shape[1]); v = np.full(len(ids), np.nan); v[g] = z[i[g], j[g]] * 1.8 - 459.67
                    o.append(['mx' if 'TMAX' in I[q] else 'mn', f'{R + dt.timedelta(hours=L):%Y%m%d%H}', [None if np.isnan(t) else round(float(t), 2) for t in v]])
                json.dump(o, open(f, 'w'))
            except Exception as e: print(T, type(e).__name__, str(e)[:80], flush=True)
        for T in sorted(DEV + TEST)[k_::n_]: one(T)
    elif what == 'get': get(d, sys.argv[3], *map(int, sys.argv[4].split('/')))
    elif what == 'mos':
        S = {a: sites(d, a)[0] for a in ([sys.argv[3]] if len(sys.argv) > 3 else AREA)}; ids = [i for a in S for i in S[a] if re.fullmatch('[PT][A-Z]{3}', i)]; os.makedirs(d + '/d13/mos', exist_ok=True)
        for i in ids:                                         # a station's two years at once, the runs and leads used kept
            f = f'{d}/d13/mos/{i}.csv'
            if os.path.exists(f): continue
            try: b = G.http(f'{IEM}/cgi-bin/request/mos.py?station={i}&model=GFS&sts=2024-12-31T00:00Z&ets=2026-12-21T00:00Z&format=csv').decode()
            except Exception as e: print(i, str(e)[:60], flush=True); open(f, 'w').write(''); time.sleep(5); continue
            want = {f'{T - dt.timedelta(hours=9):%Y-%m-%d %H}' for T in DEV + TEST}; L = b.splitlines(); open(f, 'w').write('\n'.join([L[0]] + [x for x in L[1:] if x[:13] in want]) if L else ''); time.sleep(1.5)
    else:
        import bisect, itertools; a = sys.argv[3]; ids, X = sites(d, a); n = len(ids); pos = {s: i for i, s in enumerate(ids)}; T0 = dt.datetime(1970, 1, 1); mn = lambda t: (t - T0).total_seconds() / 60; fl = lambda x: float(x) if x not in ('', None, 'M') else np.nan; ALL = DEV if what == 'fit' else TEST
        need = {(T + dt.timedelta(days=k)).strftime('%Y-%m-%d') for T in ALL for k in range(0, 6)}; R = collections.defaultdict(list)
        for f in sorted(glob.glob(f'{d}/{AREA[a]["sites"]}')):
            for r in csv.reader(open(f)):
                if len(r) == 5 and r[1][:10] in need and r[0] in pos and r[2]: R[r[0]].append((mn(dt.datetime.strptime(r[1], '%Y-%m-%d %H:%M')), fl(r[2]), fl(r[3]), fl(r[4])))
        if a == 'hi':
            for f in sorted(glob.glob(d + '/gq/raw/2*.csv')): pass                      # the gauges' reports are kept for single days only: airports are the truth here
        R = {k: np.array(sorted(set(v))) for k, v in R.items()}; MOS = {}
        for i in ids:
            f = f'{d}/d13/mos/{i}.csv'
            if os.path.exists(f) and os.path.getsize(f) > 200:
                for r in csv.DictReader(open(f)): MOS.setdefault(r['runtime'][:13], {}).setdefault(i, {})[r['ftime'][:13]] = (fl(r['tmp']), fl(r['dpt']), fl(r['wsp']), fl(r.get('n_x')))
        C = []
        for T in ALL:
            f = f'{d}/d13/{a}/{T:%Y%m%d%H}.npz'
            if not os.path.exists(f): continue
            z = np.load(f); c = dict(day=int(f'{T:%Y%m%d}'), N=z['N'], O=z['O'], H=z['H'], OH=z['OH'], M=np.full(z['N'].shape, np.nan), MH=np.full(z['H'].shape, np.nan), Y=np.full(z['N'].shape, np.nan), YH=np.full(z['H'].shape, np.nan)); q = MOS.get(f'{T - dt.timedelta(hours=9):%Y-%m-%d %H}', {})
            for s, i in pos.items():
                for k, L in enumerate(LEAD):
                    v = q.get(s, {}).get(f'{T + dt.timedelta(hours=L):%Y-%m-%d %H}')
                    if v: c['M'][k, :, i] = v[:3]
                    if s in R: t = mn(T + dt.timedelta(hours=L)); j = np.argmin(abs(R[s][:, 0] - t)); c['Y'][k, :, i] = R[s][j, 1:] if abs(R[s][j, 0] - t) <= 30 else np.nan
                for k, (kk, st) in enumerate(periods(T, a)):
                    e = st + dt.timedelta(hours=12.5); x = [v[3] for h, v in q.get(s, {}).items() if np.isfinite(v[3]) and abs((dt.datetime.strptime(h, '%Y-%m-%d %H') - e).total_seconds()) <= 7 * 3600]; c['MH'][k, i] = x[0] if x else np.nan
                    if s in R: w = R[s][(R[s][:, 0] >= mn(st)) & (R[s][:, 0] <= mn(st) + (720 if kk == 'mx' else 780)), 1]; c['YH'][k, i] = np.nan if len(w) < 9 else w.max() if kk == 'mx' else w.min()
            C.append(c)
        day = np.array([c['day'] for c in C]); S = lambda k: np.array([c[k] for c in C]); N, O, M, Y, H, OH, MH, YH = map(S, ('N', 'O', 'M', 'Y', 'H', 'OH', 'MH', 'YH')); print(what, a, len(C), 'issues', len(np.unique(day)), 'days; airports', n, 'with MOS', int(np.isfinite(M[:, :, 0]).any((0, 1)).sum()))
        M[:, :, :2][abs(M[:, :, :2]) > 130] = np.nan; M[:, :, 2][M[:, :, 2] > 90] = np.nan; MH[abs(MH) > 130] = np.nan      # MOS writes 999, and 99 for wind, for missing
        def nbx(T):                                           # the NBM's own high and low of each period, by the end NOAA gives it (00 and 12 UTC)
            f = f'{d}/d13/{a}_x/{T:%Y%m%d%H}.json'; o = np.full((6, n), np.nan); J_ = json.load(open(f)) if os.path.exists(f) else []
            for k, (kk, st) in enumerate(periods(T, a)):
                for q, e, v in J_:
                    if q == kk and abs((dt.datetime.strptime(e, '%Y%m%d%H') - st - dt.timedelta(hours=12.5)).total_seconds()) <= 7 * 3600: o[k] = np.array(v, float)
            return o
        TX = np.array([nbx(T) for T in ALL if os.path.exists(f'{d}/d13/{a}/{T:%Y%m%d%H}.npz')])
        def sp(D, hide=True): z = np.zeros(n); return np.array([[Nw.krige(X[:, 1], X[:, 0], X[:, 2], z, X[:, 1], X[:, 0], X[:, 2], z, q, P, np.arange(n) if hide else None) if np.isfinite(q).sum() > 4 else z for q in Q] for Q in D])      # what MOS changes, known where MOS is, spread to the other places; none: 0
        def line(tag, E, b, sel=slice(None)):
            u = np.unique(day); pk = np.random.default_rng(1).integers(0, len(u), (3000, len(u))); E = {k: e[:, sel] for k, e in E.items() if np.isfinite(e[:, sel]).any()}; ok = np.all([np.isfinite(e) for e in E.values()], 0); s = {k: np.array([np.where(ok, abs(e), 0)[day == x].sum() for x in u]) for k, e in E.items()}; m = np.array([ok[day == x].sum() for x in u]); print(tag, ' | '.join(f'{k} {v.sum() / m.sum():.2f}' + ('' if k == b else ' [%+.2f,%+.2f]' % tuple(np.percentile((v - s[b])[pk].sum(1) / m[pk].sum(1), (2.5, 97.5)))) for k, v in s.items()), f'({int(m.sum())})')
        J = {} if what == 'fit' else json.load(open(f'{d}/d13/{a}.json'))
        if what == 'fit':                                     # which hours the stated highs and lows are of: the reports' extreme over 12 hours from each start, against the official and MOS
            for kk, name in (('mx', 'high'), ('mn', 'low')):
                o = []
                for sh in range(-6, 7, 1):
                    e = []
                    for c_, T in enumerate([T for T in ALL if os.path.exists(f'{d}/d13/{a}/{T:%Y%m%d%H}.npz')][::3]):
                        for k, (q, st) in enumerate(periods(T, a)):
                            if q != kk: continue
                            t0 = mn(st) + 60 * sh
                            for s_, i in pos.items():
                                if s_ in R: w = R[s_][(R[s_][:, 0] >= t0) & (R[s_][:, 0] <= t0 + 720), 1]; e.append([TX[c_ * 3, k, i] - (w.max() if kk == 'mx' else w.min()), OH[c_ * 3, k, i] - (w.max() if kk == 'mx' else w.min())]) if len(w) >= 9 and np.isfinite(w).all() else None
                    e = np.array(e); o.append(f'{sh:+d}: {np.nanmean(abs(e[:, 0])):.2f} / {np.nanmean(abs(e[:, 1])):.2f}')
                print(f'  the {name} against the 12 hours from', '7 AM' if kk == 'mx' else '7 PM', 'moved by h: NBM own / official', '  '.join(o))
        Z0 = json.load(open(f'{d}/d13/{a}_0.json')); E0 = np.full((len(C), 3, n), np.nan)      # today's error: the last report up to T against the NBM at T
        for c_, T in enumerate([T for T in ALL if os.path.exists(f'{d}/d13/{a}/{T:%Y%m%d%H}.npz')]):
            z0 = np.array(Z0.get(f'{T:%Y%m%d%H}', [[None] * n] * 3), float)
            for s_, i in pos.items():
                if s_ in R: j = np.searchsorted(R[s_][:, 0], mn(T) + 5) - 1; E0[c_, :, i] = R[s_][j, 1:] - z0[:, i] if j >= 0 and mn(T) - R[s_][j, 0] <= 60 else np.nan
        E0[abs(E0) > 25] = np.nan; P = json.load(open(f'{d}/{dict(ak="ak", hi="hiacc", pr="pr/d")[a]}/temps.json'))[{'ak': 'fits'}.get(a, 'one')]; K = {}
        for v, nm in enumerate(VAR):
            P_ = P[nm]; z_ = np.zeros(n); sp0 = lambda hide: np.array([Nw.krige(X[:, 1], X[:, 0], X[:, 2], z_, X[:, 1], X[:, 0], X[:, 2], z_, q, P_, np.arange(n) if hide else None) if np.isfinite(q).sum() > 4 else z_ for q in E0[:, v]]); K[v] = sp0(False), sp0(True)
        for k in range(12): M[:, k][~np.isfinite(M[:, k])] = np.nan
        for k in range(4, 12): f_ = ~np.isfinite(M[:, k]); q = N[:, k] + M[:, k - 4] - N[:, k - 4]; M[:, k][f_] = q[f_]      # MOS ends: what it said beyond the NBM at the same hour the day before
        # as built: the NBM + today's error at the stations x its share so many hours ahead + a share of what MOS says beyond the NBM, both known at stations and spread; one set of shares, fitted on the places at stations and those away from them (the place's own station hidden) together
        PM = dict(a=1., La=60. if a == 'ak' else 30., b=0., Lb=150., c=1., Lc=10., n=.3, Lz=500., Lt=1e9); PV = dict(temp=PM, dpt=PM, wind=dict(PM, a=0., Lc=4.)); g = np.linspace(0, 1, 21); TOT = {}; near = lambda k: np.where(np.isfinite(E0[:, 0]), 0, np.nan)
        def spd(D, hide):                                     # as sp, all leads of an issue with the same stations at once
            z = np.zeros(n); o = np.zeros(D.shape)
            for c_ in range(len(D)):
                h = np.isfinite(D[c_]); pat = {}
                for k in range(D.shape[1]): pat.setdefault(h[k].tobytes(), []).append(k)
                for ks in pat.values():
                    on = h[ks[0]]
                    if on.sum() <= (1 if a == 'pr' else 4): continue      # Puerto Rico and the Virgin Islands: four places have MOS
                    o[c_, ks] = (kw(on, hide) @ np.where(on, D[c_, ks], 0).T).T
            return o
        W_ = {}      # wind: close by a station alone
        def kw(on, hide):                                     # the weights of the stations at every place: they depend on the places alone
            key = (on.tobytes(), hide)
            if key not in W_:
                st = np.nonzero(on)[0]; DD = Nw.distance(X[:, 1], X[:, 0], X[st, 1], X[st, 0]); DD[np.arange(n)[:, None] == st[None]] = 1e9 if hide else 0; k = min(Nw.NEAR, len(st) - 1); o = np.argpartition(DD, k, 1)[:, :k]; q = st[o]; dd = np.take_along_axis(DD, o, 1); el = X[:, 2]; c0 = Nw.cov(dd, abs(el[:, None] - el[q]), 0., PM); A_, B_ = np.radians(X[q, 1]), np.radians(X[q, 0]); dn = 6371 * np.hypot(A_[:, :, None] - A_[:, None], (B_[:, :, None] - B_[:, None]) * np.cos((A_[:, :, None] + A_[:, None]) / 2)); CC = Nw.cov(dn, abs(el[q][:, :, None] - el[q][:, None]), 0., PM); CC[:, range(k), range(k)] += PM['n']; w = np.linalg.solve(CC, c0[..., None])[..., 0]; M_ = np.zeros((n, n)); np.put_along_axis(M_, q, w, 1); W_[key] = M_
            return W_[key]
        for v, nm in enumerate(VAR):
            PM = PV[nm]; W_.clear(); lim = 30 if v == 2 else 45; D_ = M[:, :, v] - N[:, :, v]; D_ = np.where(abs(D_) < 25, D_, np.nan); y_ = Y[:, :, v] - N[:, :, v]; y_ = np.where(abs(y_) < lim, y_, np.nan); Dm = spd(D_, False), spd(D_, True); e_ = np.where(near(0)[:, None] == 0, y_, np.nan)
            if what == 'fit':
                best = (9e9,)
                for wm in np.linspace(0, .8, 9):
                    tot, ws = 0, []
                    for k in range(12): c = [np.nanmean(abs(e_[:, k] - wm * Dm[0][:, k] - w * K[v][0])) + np.nanmean(abs(y_[:, k] - wm * Dm[1][:, k] - w * K[v][1])) for w in g]; tot += min(c); ws.append(round(float(g[int(np.argmin(c))]), 2))
                    best = min(best, (tot, round(float(wm), 2), ws))
                J[nm] = dict(mos=best[1], today=best[2]); print(nm, J[nm])
            T_ = [J[nm]['mos'] * Dm[q] + np.array(J[nm]['today'])[None, :, None] * K[v][q][:, None] for q in (0, 1)]; TOT[v] = T_
            for tag, sel in ((f'  {nm} day 1', slice(0, 3)), (f'  {nm} day 2', slice(3, 7)), (f'  {nm} day 3', slice(7, 12))): line(tag + ' at a station:', {'NBM (now)': e_, 'official': O[:, :, v] - N[:, :, v] - e_, 'corrected': e_ - T_[0]}, 'NBM (now)', sel) if sel.start < 7 else line(tag + ' at a station:', {'NBM (now)': e_, 'corrected': e_ - T_[0]}, 'NBM (now)', sel); line(tag + ' away from one:', {'NBM (now)': y_, 'corrected': y_ - T_[1]}, 'NBM (now)', sel)
        # the highs and lows: the NBM's own plus the temperature's correction at the usual hour of each (3 PM, 6 AM)
        hrs = np.array(LEAD, float); off = AREA[a]['off']
        for q, w_ in ((0, 'at a station'), (1, 'away from one')):
            C_ = np.full(YH.shape, np.nan)
            for c_, T in enumerate([T for T in ALL if os.path.exists(f'{d}/d13/{a}/{T:%Y%m%d%H}.npz')]):
                for k, (kk, st) in enumerate(periods(T, a)): L = (st - T).total_seconds() / 3600 + (8 if kk == 'mx' else 11); C_[c_, k] = np.array([np.interp(L, hrs, TOT[0][q][c_, :, i]) for i in range(n)]) if L <= 81 else 0
            yh = YH - TX; yh = np.where(abs(yh) < 45, yh, np.nan); yh = np.where(near(0)[:, None] == 0, yh, np.nan) if q == 0 else yh
            for tag, sel in (('  highs', slice(0, 3)), ('  lows', slice(3, 6))): line(f'{tag} {w_}:', {'NBM (now)': yh, 'official': OH - TX - yh, 'corrected': yh - C_}, 'NBM (now)', sel)
        if what == 'fit': json.dump(dict(fits=PV, **J), open(f'{d}/d13/{a}.json', 'w'))
