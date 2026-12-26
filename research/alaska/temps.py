"""Alaska's temperature, dew point and wind corrected by its airports: now, and the next 12 hours, as RESEARCH 52 and 5 to 9 do for the lower 48 and RESEARCH 65 for Hawaii.

    python research/alaska/temps.py obs DIR | get DIR PART/OF | fit DIR [nbm] | test DIR (nbm: without the HRRR, as built)            DIR as see.py
Fixed before any score: development, the 8th and 22nd of 2025 and 2026; the test, once, the 1st and 15th (see.py's days, whose temperatures nobody has looked at); four moments a day at some minute. The NBM run of two hours before the hour and the newest HRRR-Alaska run that covers the hour before; an airport's report counts 5 minutes after it.
A place is predicted from the other airports, and at an airport also with its own."""
from see import *; import now as Nw
VAR, RXS, LD = ['temp', 'dpt', 'wind'], (':TMP:2 m above ground:{} hour fcst:', ':DPT:2 m above ground:{} hour fcst:', ':WIND:10 m above ground:{} hour fcst:'), (0, 1, 2, 3, 6, 9, 12); HH = (-1, 0, 1, 2, 3, 6, 9, 12); QC = (25., 25., 25.)      # a wider check than elsewhere: Alaska's cold air under an inversion can be 20 F off the model
mom = lambda L: [t.replace(minute=(t.month * 7 + t.hour) % 60) for t in L if t < dt.datetime(2026, 12, 25)]


def get(d, k, n):
    import pygrib; ids, X = sites(d); os.makedirs(d + '/tm', exist_ok=True); P = {}
    def pt(m, z):
        s = z.shape
        if s not in P: import pyproj; p = pyproj.Proj(m.projparams); la, lo = m.latlons(); x0, y0 = p(lo[0, 0], la[0, 0]); x1, y1 = p(lo[-1, -1], la[-1, -1]); x, y = p(X[:, 0], X[:, 1]); P[s] = np.float32((x - x0) / (x1 - x0) * (s[1] - 1))[None], np.float32((y - y0) / (y1 - y0) * (s[0] - 1))[None]
        return cv2.remap(z, *P[s], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan)[0]
    def one(t):
        o = f'{d}/tm/{t:%Y%m%d%H%M}.npy'
        if os.path.exists(o): return
        try:
            h = t.replace(minute=0); a = h - dt.timedelta(hours=2); b = min(h - dt.timedelta(hours=2), t - dt.timedelta(minutes=65)).replace(minute=0); b = b.replace(hour=b.hour // 3 * 3); R = np.full((2, len(HH), 3, len(ids)), np.nan, np.float32)
            for q, r in enumerate((a, b)):
                for i, e in enumerate(HH):
                    f = int((h + dt.timedelta(hours=e) - r).total_seconds() // 3600); U = f'{G.NBM}/blend.{r:%Y%m%d}/{r:%H}/core/blend.t{r:%H}z.core.f{f:03d}.ak.grib2' if q == 0 else f'{HR}/hrrr.{r:%Y%m%d}/alaska/hrrr.t{r:%H}z.wrfsfcf{f:02d}.ak.grib2'; I = G.http(U + '.idx').decode().splitlines()
                    for v in range(3):
                        rx = RXS[v].format(f) + ('$' if q == 0 else '') if v < 2 or q == 0 else f':WIND:10 m above ground:{f - 1}-{f} hour max'
                        m = pygrib.fromstring(G.message(G.http, U, rx, I)); z = pt(m, np.asarray(np.ma.filled(m.values, np.nan), np.float32)); R[q, i, v] = z * 1.8 - 459.67 if v < 2 else z * 1.943844
            np.save(o, R)
        except Exception as e: print(t, type(e).__name__, str(e)[:100], flush=True)
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(5) as ex: list(ex.map(one, sorted(mom(DEV) + mom(TEST))[k::n]))


if __name__ == '__main__':
    what, d = sys.argv[1:3]
    if what == 'get': get(d, *map(int, sys.argv[3].split('/')))
    elif what == 'obs':
        import time; ids, _ = sites(d)
        for y in (2025, 2026):
            for k in range(0, len(ids), 40):
                f = f'{d}/tw_{y}_{k}.csv'
                if os.path.exists(f): continue
                b = G.http(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in ids[k:k + 40])}&data=tmpf&data=dwpf&data=sknt&year1={y}&month1=1&day1=1&year2={y + 1}&month2=1&day2=1&tz=Etc/UTC&format=onlycomma&missing=empty&report_type=3&report_type=4"); open(f, 'wb').write(b); print(y, k, len(b), flush=True); time.sleep(3)
    else:
        import itertools, collections; ids, X = sites(d); n = len(ids); have = {s: i for i, s in enumerate(ids)}; LIVE = np.array([s in set(json.load(open(d + '/live_ids.json'))) for s in ids]); T0 = dt.datetime(1970, 1, 1); mn = lambda t: (t - T0).total_seconds() / 60
        def readings(ms):
            days = {x.strftime('%Y-%m-%d') for t in ms for x in (t - dt.timedelta(days=1), t, t + dt.timedelta(days=1))}; o = collections.defaultdict(list); fl = lambda x: float(x) if x else np.nan
            for f in sorted(glob.glob(d + '/tw_*.csv')):
                for r in csv.reader(open(f)):
                    if len(r) == 5 and r[1][:10] in days and r[0] in have: o[r[0]].append((mn(dt.datetime.strptime(r[1], '%Y-%m-%d %H:%M')), fl(r[2]), fl(r[3]), fl(r[4])))
            return {k: np.array(sorted(set(v))) for k, v in o.items()}
        def cases(ms, w):                                     # w: the HRRR's share in the model
            R = readings(ms); out = []; hh = np.array(HH) * 60.
            for t in ms:
                f = f'{d}/tm/{t:%Y%m%d%H%M}.npy'
                if not os.path.exists(f): continue
                N = np.load(f); B = np.where(np.isfinite(N[1]), (1 - w) * N[0] + w * N[1], N[0]); h0 = mn(t.replace(minute=0)); m = mn(t); at = lambda T, i: np.array([np.interp(T - h0, hh, B[:, v, i]) for v in range(3)]); last, base, tm = np.full((n, 3), np.nan), np.full((n, 3), np.nan), np.full(n, m); y, fu = np.full((len(LD), n, 3), np.nan), np.full((len(LD), n, 3), np.nan)
                for i, s in enumerate(ids):
                    if s not in R: continue
                    q = R[s]; T = q[:, 0]; j = np.searchsorted(T, m - 5, side='right') - 1
                    while j >= 0 and not np.isfinite(q[j, 1]) and m - T[j] <= 90: j -= 1
                    if j >= 0 and m - T[j] <= 90 and T[j] >= h0 - 60: tm[i], last[i], base[i] = T[j], q[j, 1:], at(T[j], i)
                    for k, L in enumerate(LD):
                        c, a, b = (m + 15, m, m + 40) if L == 0 else (h0 + 60 * L, h0 + 60 * L - 30, h0 + 60 * L + 30); z = np.flatnonzero((T >= a) & (T <= b) & np.isfinite(q[:, 1]))
                        if len(z): z = z[np.argmin(abs(T[z] - c))]; y[k, i], fu[k, i] = q[z, 1:], at(T[z], i)
                out.append(dict(day=int(f'{t:%Y%m%d}'), m=m, tm=tm, last=last, base=base, y=y, fu=fu))
            return out
        qc = lambda e, v: np.where(abs(e) <= QC[v], e, np.nan)
        def spread(C, v, p, hide): return np.array([Nw.krige(X[:, 1], X[:, 0], X[:, 2], np.full(n, c['m']), X[:, 1], X[:, 0], X[:, 2], c['tm'], np.where(LIVE, qc(c['last'][:, v] - c['base'][:, v], v), np.nan), p, np.arange(n) if hide else None) for c in C])
        def res(C, v, k): return np.array([qc(c['y'][k][:, v] - c['fu'][k][:, v], v) for c in C])
        D = np.hypot(111.2 * (X[:, None, 1] - X[None, :, 1]), 111.2 * (X[:, None, 0] - X[None, :, 0]) * np.cos(np.radians(X[:, 1]))[:, None]); np.fill_diagonal(D, 1e9)
        def nearest(C, v): Z = np.where((D > 30) | (abs(X[:, None, 2] - X[None, :, 2]) > 300) | ~LIVE[None], 1e9, D); o = []; [o.append((lambda d_: np.where(d_.min(1) < 1e8, c['last'][d_.argmin(1), v], np.nan))(np.where(np.isfinite(c['last'][None, :, v]), Z, 1e9))) for c in C]; return np.array(o)
        def line(tag, day, E, base): u = np.unique(day); pk = np.random.default_rng(1).integers(0, len(u), (3000, len(u))); ok = np.all([np.isfinite(e) for e in E.values()], 0); a = {q: np.array([np.where(ok, abs(e), 0)[day == x].sum() for x in u]) for q, e in E.items()}; m_ = np.array([ok[day == x].sum() for x in u]); return tag + ' ' + ' | '.join(f'{q} {s.sum() / m_.sum():.2f}, over 5: {100 * (abs(E[q])[ok] > 5).mean():.0f}%' + ('' if q == base else ' [%+.2f,%+.2f]' % tuple(np.percentile((s - a[base])[pk].sum(1) / m_[pk].sum(1), (2.5, 97.5)))) for q, s in a.items()) + f' ({int(m_.sum())})'
        def share(e, K): g = np.linspace(0, 1.2, 25); return float(g[np.argmin([np.nanmean(abs(e - x * K)) for x in g])])
        def report(C, J, tag, shares):
            day = np.array([c['day'] for c in C]); print(tag, len(C), 'moments', len(np.unique(day)), 'days')
            N0 = cases([T0 + dt.timedelta(minutes=c['m']) for c in C], 0.)
            for v, nm in enumerate(VAR):
                H_, V_ = (spread(C, v, J['fits'][nm], h) for h in (True, False)); e = res(C, v, 0); b = res(N0, v, 0); ob = np.array([c['fu'][0][:, v] for c in N0]); nr = nearest(C, v); own = np.array([c['last'][:, v] for c in C]); y = b + ob
                print(line(f'  {nm} now, away from airports:', day, {'NBM': b, 'nearest airport, else NBM': np.where(np.isfinite(nr), y - nr, b), 'corrected': e - H_}, 'NBM')); print(line('      at an airport, its report known:', day, {'its own last report': np.where(LIVE[None], y - own, np.nan), 'NBM': b, 'corrected': e - V_}, 'its own last report'))
                for k, L in enumerate(LD[1:], 1): e, b = res(C, v, k), res(N0, v, k); s = shares[nm]; print(line(f'      +{L} h:', day, {'NBM': b, 'corrected, away': e - s[k - 1] * H_, 'corrected, at an airport': np.where(LIVE[None], e - s[k - 1] * V_, np.nan)}, 'NBM'), f'share {s[k - 1]:.2f}')
        if what == 'fit':
            best = {}
            for w in ((0.,) if 'nbm' in sys.argv else (0., .3, .5)): C = cases(mom(DEV), w); best[w] = [np.nanmean(abs(res(C, v, k))) for v in range(3) for k in (0, 3, 5)]; print('HRRR share', w, 'model alone, temp dpt wind at 0, 3, 9 h:', np.round(best[w], 2))
            w = 0. if 'nbm' in sys.argv else min(best, key=lambda q: sum(best[q][:6])); C = cases(mom(DEV), w); print('HRRR share taken', w); J = {'hrrr': w, 'fits': {}, 'share': {}}
            for v, nm in enumerate(VAR):
                r = []; S = C[::3]; e = res(S, v, 0)
                for a, La, b, c, Lc, n_, Lz in itertools.product((3., 8.), (60., 120.), (2.,), (4., 12.), (3., 10.), (.3, 1.5), (300., 800.)): q = dict(a=a, La=La, b=b, Lb=400., c=c, Lc=Lc, n=n_, Lz=Lz, Lt=600.); r.append(q)
                from joblib import Parallel, delayed; z = Parallel(n_jobs=4)(delayed(lambda q: np.nanmean(abs(e - spread(S, v, q, True))) + np.nanmean(abs(np.where(LIVE[None], e - spread(S, v, q, False), np.nan))))(q) for q in r); J['fits'][nm] = r[int(np.argmin(z))]; K = spread(C, v, J['fits'][nm], True); J['share'][nm] = [round(share(res(C, v, k), K), 2) for k in range(1, len(LD))]; print(nm, J['fits'][nm])
            J['share'] = {k: [min(x, 1.) for x in v] for k, v in J['share'].items()}; J['share']['wind'][4:] = [0., 0.]; json.dump(J, open(d + '/temps.json', 'w')); report(C, J, 'development', J['share'])
        else: J = json.load(open(d + '/temps.json')); report(cases(mom(TEST), J['hrrr']), J, 'THE TEST', J['share'])
