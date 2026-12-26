"""Days 1 to 3 in Alaska and Hawaii: temperature, dew point, wind, highs and lows from the NBM, the official forecast (NDFD) and GFS MOS, as RESEARCH 13 for the lower 48.

    python research/outer/days.py mos DIR | get DIR ak|hi PART/OF | fit DIR ak|hi | test DIR ak|hi
Fixed before any score: development, the 8th and 22nd of 2025 and 2026; the test, once, the 1st and 15th; issues at 03 and 15 UTC. NBM: the run of T-3 h, leads 12 to 78 h every 6; official: the newest file named 10 minutes before T; MOS: the run of T-9 h (IEM). Truth: the stations' reports (30 minutes); the day's high 7 AM to 7 PM local
standard time and the night's low 7 PM to 8 AM, from all reports of the period. The NBM's own high and low cover 12 hours from 00 and 12 UTC, in Alaska the wrong ones, so its are those of its temperatures every 3 hours in the period."""
import sys, os, re, io, csv, json, glob, time, datetime as dt, collections, numpy as np, cv2; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import region as G, now as Nw
IEM, ND = 'https://mesonet.agron.iastate.edu', 'https://noaa-ndfd-pds.s3.amazonaws.com'; LEAD = tuple(range(12, 79, 6)); VAR = ('temp', 'dpt', 'wind'); FOLD = {'temp': ('temp', 'YE'), 'dpt': ('td', 'YF'), 'wind': ('wspd', 'YC'), 'mx': ('maxt', 'YG'), 'mn': ('mint', 'YH')}
AREA = {'ak': dict(letter='R', off=-9, sites='ak/tw_*.csv'), 'hi': dict(letter='S', off=-10, sites='gq/tw_*.csv')}; iss = lambda D: [dt.datetime(y, m, d, h) for y in (2025, 2026) for m in range(1, 13) for d in D for h in (3, 15) if dt.date(y, m, d) < dt.date(2026, 12, 21)]; DEV, TEST = iss((8, 22)), iss((1, 15))
def sites(d, a):                                              # the airports, {id: [lon, lat, elevation]}
    if a == 'ak': F = json.load(open(d + '/ak/asos.json'))['features']; S = {f['properties']['sid']: (*f['geometry']['coordinates'][:2], f['properties']['elevation'] or 0) for f in F}; S = {k: v for k, v in S.items() if 51 < v[1] < 71.8 and -175.5 < v[0] < -126.5}
    else: S = {k: v[:3] for k, v in json.load(open(d + '/hiacc/tsites.json')).items()}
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
            for v, (fo, w) in FOLD.items():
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
    if what == 'get': get(d, sys.argv[3], *map(int, sys.argv[4].split('/')))
    elif what == 'mos':
        S = {a: sites(d, a)[0] for a in AREA}; ids = [i for a in S for i in S[a] if re.fullmatch('P[A-Z]{3}', i)]; os.makedirs(d + '/d13/mos', exist_ok=True)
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
                for r in csv.DictReader(open(f)): MOS.setdefault(r['runtime'][:13], {}).setdefault(i, {})[r['ftime'][:13]] = (fl(r['tmp']), fl(r['dpt']), fl(r['wsp']), fl(r['n_x']))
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
        for A_, B_ in ((N, Y), (O, Y), (M, Y), (H, YH), (OH, YH), (MH, YH)): A_[abs(A_ - B_) > 45] = np.nan
        def sp(D, p, hide): z = np.zeros(n); return np.array([[Nw.krige(X[:, 1], X[:, 0], X[:, 2], z, X[:, 1], X[:, 0], X[:, 2], z, q, p, np.arange(n) if hide else None) if np.isfinite(q).sum() > 4 else z for q in Q] for Q in D])      # a correction known where MOS is, spread to the others
        def line(tag, E, b, sel=slice(None)):
            u = np.unique(day); pk = np.random.default_rng(1).integers(0, len(u), (3000, len(u))); E = {k: e[:, sel] for k, e in E.items()}; ok = np.all([np.isfinite(e) for e in E.values()], 0); s = {k: np.array([np.where(ok, abs(e), 0)[day == x].sum() for x in u]) for k, e in E.items()}; m = np.array([ok[day == x].sum() for x in u]); print(tag, ' | '.join(f'{k} {v.sum() / m.sum():.2f}' + ('' if k == b else ' [%+.2f,%+.2f]' % tuple(np.percentile((v - s[b])[pk].sum(1) / m[pk].sum(1), (2.5, 97.5)))) for k, v in s.items()), f'({int(m.sum())})')
        J = {} if what == 'fit' else json.load(open(f'{d}/d13/{a}.json'))
        if what == 'fit':                                     # the weights of the three (the NBM the rest), and how far a MOS correction reaches
            for v, nm in enumerate((*VAR, 'hilo')):
                n_, o_, m_, y_ = (N[:, :, v], O[:, :, v], M[:, :, v], Y[:, :, v]) if v < 3 else (H, OH, MH, YH); g = [(wo, wm) for wo in np.linspace(0, 1, 11) for wm in np.linspace(0, 1, 11) if wo + wm <= 1.001]; e = [np.nanmean(abs(wo * o_ + wm * m_ + (1 - wo - wm) * n_ - y_)) for wo, wm in g]; wo, wm = g[int(np.argmin(e))]; J[nm] = dict(official=round(float(wo), 2), mos=round(float(wm), 2)); print(nm, 'best weights: official', round(wo, 1), 'MOS', round(wm, 1), 'NBM', round(1 - wo - wm, 1), 'error', round(min(e), 3), '| thirds', round(float(np.nanmean(abs((o_ + m_ + n_) / 3 - y_))), 3))
            json.dump(J, open(f'{d}/d13/{a}.json', 'w'))
        P = dict(a=1., La=60., b=0., Lb=150., c=1., Lc=10., n=.3, Lz=500., Lt=1e9)
        for v, nm in enumerate((*VAR, 'hilo')):
            n_, o_, m_, y_ = (N[:, :, v], O[:, :, v], M[:, :, v], Y[:, :, v]) if v < 3 else (H, OH, MH, YH); wo, wm = J[nm]['official'], J[nm]['mos']; third = (n_ + o_ + m_) / 3; mix = wo * o_ + wm * m_ + (1 - wo - wm) * n_; half = (n_ + o_) / 2; dlt = third - half; away = half + sp(dlt, P, True)
            for tag, sel in (((f'  {nm} day 1', slice(0, 3)), (f'  {nm} day 2', slice(3, 7)), (f'  {nm} day 3', slice(7, 12))) if v < 3 else (('  highs', slice(0, 3)), ('  lows', slice(3, 6)))): line(tag, {'NBM': n_ - y_, 'official': o_ - y_, 'MOS': m_ - y_, 'as the lower 48': third - y_, 'its own weights': mix - y_, 'a place without MOS': away - y_}, 'official' if v == 3 else 'NBM', sel)
