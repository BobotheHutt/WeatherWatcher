"""Temperature, dew point and wind in Hawaii corrected by its own stations: now (as RESEARCH 52) and the next 12 hours.

    python research/hawaii/temps.py sites DIR GAUGES | get DIR GAUGES PART/OF | fit DIR GAUGES | test DIR GAUGES
Moments: gauges50.py's SETS. Fixed before any score: development, the days of `fifty` and `devg` (the 3rd, 8th, 22nd and 26th; 74 days); the test, once, `last` and `final` (the 6th, 11th, 17th and 19th; 96 days). The model is the newest NBM run that was out (72 minutes).
Stations: the airports (IEM asos.py: tmpf, dwpf, sknt) and Hawaii's other stations (IEM hads.py: TA, XR, US; a report counts when it had been sent, as fresh.py). A place is always predicted from the other stations only. A reading more than 20 F or 25 kt from the model is dropped, as pipeline/now.py."""
from fresh import *; VAR = ['temp', 'dpt', 'wind']; NB = [r':TMP:2 m above ground:{} hour fcst:$', r':DPT:2 m above ground:{} hour fcst:$', r':WIND:10 m above ground:{} hour fcst:$']; QC = (20., 20., 25.); DEV, TEST = ('fifty', 'devg'), ('last', 'final'); SETS['temps'], SETS['ship'] = ([t for t in SETS[x] if t < dt.datetime(2026, 12, 20)] for x in ('temps', 'ship'))


def places_(d): S = json.load(open(d + '/tsites.json')); i = sorted(S); return i, np.array([S[k][:3] for k in i], float), [S[k][3] for k in i]


def sites_t(d, g):
    A_ = {f['properties']['sid']: (*f['geometry']['coordinates'][:2], f['properties']['elevation'] or 0, 'asos') for q in NET for f in json.loads(G.http(IEM + f'/geojson/network/{q}.geojson'))['features']}; B = {f['properties']['sid']: (*f['geometry']['coordinates'][:2], f['properties']['elevation'] or 0, 'dcp') for f in json.load(open(g + '/dcp.json'))['features']}
    o = {k: v for k, v in {**B, **A_}.items() if inside(v)}; have = collections.Counter()
    for day in ('20250203', '20250606', '20251011', '20260226', '20260919'):
        for r in csv.DictReader(open(f'{g}/raw/{day}.csv')):
            if (r.get('TAIRGZZ') or r.get('TAIRMZZ')) not in (None, '', 'M'): have[r['station']] += 1
    o = {k: v for k, v in o.items() if v[3] == 'asos' or have[k] >= 20}; json.dump(o, open(d + '/tsites.json', 'w')); print(len(o), collections.Counter(v[3] for v in o.values()))
    ids = '&'.join('station=' + k for k, v in o.items() if v[3] == 'asos')
    for y in (2024, 2025, 2026):
        b = G.http(f'{IEM}/cgi-bin/request/asos.py?{ids}&data=tmpf&data=dwpf&data=sknt&year1={y}&month1=1&day1=1&year2={y + 1}&month2=1&day2=1&tz=Etc/UTC&format=onlycomma&missing=empty&report_type=3&report_type=4'); open(f'{g}/tw_{y}.csv', 'wb').write(b); print(y, len(b))


def get(d, k, n, old=False, full=False):                              # old: the run of two hours before the hour, so it covers every report, for "now" only (tnbm2)
    import pygrib; ids, X, _ = places_(d); fo = 'tnbm3' if full else 'tnbm2' if old else 'tnbm'; os.makedirs(f'{d}/{fo}', exist_ok=True)
    def one(t):
        o = f'{d}/{fo}/{t:%Y%m%d%H%M}.npy'
        if os.path.exists(o): return
        try:
            r = (t.replace(minute=0) - dt.timedelta(hours=2)) if old else (t - dt.timedelta(minutes=72)).replace(minute=0); h0 = t.replace(minute=0) - dt.timedelta(hours=1); H = [h0 + dt.timedelta(hours=q) for q in range(15)]; out = np.full((15, 3, len(ids)), np.nan, np.float32)
            for q, h in enumerate(H):
                f = int((h - r).total_seconds() // 3600)
                if f < 1 or old and q > 3 and not full: continue
                U = f'{G.NBM}/blend.{r:%Y%m%d}/{r:%H}/core/blend.t{r:%H}z.core.f{f:03d}.{A["nbm"]}.grib2'; I = G.http(U + '.idx').decode().splitlines()
                for v in range(3):
                    m = pygrib.fromstring(G.message(G.http, U, NB[v].format(f), I)); z = np.asarray(np.ma.filled(m.values, np.nan)); la, lo = m.latlons(); lo = np.where(lo > 180, lo - 360, lo); i = (X[:, 0] - lo[0, 0]) / (lo[0, -1] - lo[0, 0]) * (lo.shape[1] - 1); j = np.interp(X[:, 1], la[:, 0], np.arange(la.shape[0])) if la[0, 0] < la[-1, 0] else la.shape[0] - 1 - np.interp(X[:, 1], la[::-1, 0], np.arange(la.shape[0]))
                    z = cv2.remap(z.astype(np.float32), i.astype(np.float32)[None], j.astype(np.float32)[None], cv2.INTER_LINEAR)[0]; out[q, v] = z * 1.8 - 459.67 if v < 2 else z * 1.943844
            np.save(o, out)
        except Exception as e: print(t, type(e).__name__, str(e)[:90], flush=True)
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(6) as ex: list(ex.map(one, sorted(sum((SETS[x] for x in ((*DEV, *TEST) if full else DEV + ('ship',) if old else SETS)), []))[k::n]))


LEAD = (0, 1, 2, 3, 6, 9, 12); BASEFIT = dict(a=2.5, La=30.0, b=2.3, Lb=150.0, c=1.3, Lc=3.0, n=0.2, Lz=800.0, Lt=600.0)
def dew(t, rh): c = (t - 32) / 1.8; g_ = np.log(np.clip(rh, 1, 100) / 100) + 17.625 * c / (243.04 + c); return 243.04 * g_ / (17.625 - g_) * 1.8 + 32


def readings(d, g):                                           # {station: (minutes since 1970, [temp, dpt, wind] a row)}, all stations; an impossible value is left out
    o = collections.defaultdict(list); ids, X, kind = places_(d); have = set(ids); T0 = dt.datetime(1970, 1, 1); mins = lambda s: (dt.datetime.strptime(s[:16], '%Y-%m-%d %H:%M') - T0).total_seconds() / 60; fl = lambda x: float(x) if x not in (None, '', 'M') else np.nan
    days = {x.strftime('%Y-%m-%d') for c in SETS.values() for t in c for x in (t - dt.timedelta(days=1), t, t + dt.timedelta(days=1))}
    for f in sorted(glob.glob(g + '/tw_*.csv')):
        for r in csv.reader(open(f)):
            if len(r) == 5 and r[1][:10] in days and r[0] in have: o[r[0]].append((mins(r[1]), fl(r[2]), fl(r[3]), fl(r[4])))
    for f in sorted(glob.glob(g + '/raw/2*.csv')):
        for r in csv.DictReader(open(f)):
            if r['station'] in have and kind[ids.index(r['station'])] == 'dcp':
                t, h, w = (fl(r.get(q + 'IRGZZ') or r.get(q + 'IRMZZ')) for q in ('TA', 'XR', 'US')); t = t if 10 <= t <= 110 else np.nan; o[r['station']].append((mins(r['utc_valid']), t, dew(t, h) if 2 <= h <= 101 else np.nan, w * .868976 if 0 <= w <= 100 else np.nan))
    return {k: np.array(sorted(set(v))) for k, v in o.items()}


def cases(d, g, sets, fo='tnbm'):                                        # a row a moment: what each station had last said and when, the model there, and what came after
    ids, X, kind = places_(d); R = readings(d, g); M = json.load(open(d + '/minute_t.json')); out = []; pick = np.array
    for t in sorted(sum((SETS[s] for s in sets), [])):
        f = f'{d}/{fo}/{t:%Y%m%d%H%M}.npy'
        if not os.path.exists(f): continue
        N = np.load(f); m = (t - dt.datetime(1970, 1, 1)).total_seconds() / 60; h0 = m - t.minute - 60; at = lambda T: (lambda x, j: N[j, :, np.arange(len(ids))] * (1 - (x - j))[:, None] + N[j + 1, :, np.arange(len(ids))] * (x - j)[:, None])((T - h0) / 60, np.clip(((T - h0) / 60).astype(int), 0, 13))
        n = len(ids); tm = np.full(n, m); last = np.full((n, 3), np.nan); truth = np.full((len(LEAD), n, 3), np.nan); tt = np.tile(m + 60 * pick(LEAD, float)[:, None], (1, n))
        for i, s in enumerate(ids):
            if s not in R: continue
            q = R[s]; T = q[:, 0]; e = m - 5 if kind[i] == 'asos' else (m - 10) - ((m - 10) - M.get(s, 0)) % 60; j = np.searchsorted(T, e, side='right') - 1
            if j >= 0 and m - T[j] <= 90: tm[i] = max(T[j], h0); last[i] = q[j, 1:]
            for k, L in enumerate(LEAD):
                a, b = (m, m + 30) if L == 0 else (m + 60 * L - 30, m + 60 * L + 30); w = np.flatnonzero((T >= a) & (T <= b) & np.isfinite(q[:, 1]))
                if len(w): z = w[np.argmin(abs(T[w] - m - 60 * L))]; truth[k, i] = q[z, 1:]; tt[k, i] = T[z]
        out.append(dict(day=int(f'{t:%Y%m%d}'), h=t.hour + t.minute / 60, m=m, tm=tm, last=last, base=at(tm), truth=truth, tt=tt, fut=np.stack([at(np.minimum(tt[k], h0 + 14 * 60 - 1)) for k in range(len(LEAD))])))
    return ids, X, kind, out


def carried(X, C, v, p):                                      # the stations' errors at every place, itself left out -> (moments, places)
    import now as Nw; o = []
    for c in C: e = c['last'][:, v] - c['base'][:, v]; e = np.where(abs(e) <= QC[v], e, np.nan); o.append(Nw.krige(X[:, 1], X[:, 0], X[:, 2], np.full(len(X), c['m']), X[:, 1], X[:, 0], X[:, 2], c['tm'], e, p, np.arange(len(X))))
    return np.array(o)


def near(X, C, v, only=None, lo=0, hi=30):                                            # the nearest other station's report within 30 km and 300 m, as the page takes it; nan where there is none
    D = np.hypot(104 * (X[:, None, 0] - X[None, :, 0]), 111.2 * (X[:, None, 1] - X[None, :, 1])); np.fill_diagonal(D, 1e9)
    if only is not None: D[:, ~only] = 1e9
    D[(D > 30) | (abs(X[:, None, 2] - X[None, :, 2]) > 300)] = 1e9; o = []
    for c in C: d_ = np.where(np.isfinite(c['last'][None, :, v]), D, 1e9); j = d_.argmin(1); o.append(np.where(d_.min(1) < 1e8, c['last'][j, v], np.nan))
    return np.array(o)


def line(tag, day, E, base):                                  # mean absolute errors and the difference from the base, by days
    u = np.unique(day); pk = np.random.default_rng(1).integers(0, len(u), (3000, len(u))); a = {n: np.array([np.nansum(abs(e[day == x])) for x in u]) for n, e in E.items()}; n_ = np.array([np.isfinite(E[base][day == x]).sum() for x in u]); return tag + ' ' + ' | '.join(f'{n} {s.sum() / n_.sum():.2f}' + ('' if n == base else ' [%+.2f,%+.2f]' % tuple(np.percentile((s - a[base])[pk].sum(1) / n_[pk].sum(1), (2.5, 97.5)))) for n, s in a.items()) + f' ({int(n_.sum())})'


hod = lambda C, L: np.array([int(((c['h'] + L) % 24) // 3) for c in C])
def fitted(C, K, v, k):                                       # share of the carried error that is left at this lead, and the model's own error by the time of day (3-hour bins): medians, robust to a bad sensor
    y = np.array([c['truth'][k][:, v] - c['fut'][k][:, v] for c in C]); y = np.where(abs(y) <= QC[v], y, np.nan); b = hod(C, LEAD[k]); s, c_ = .5, np.zeros(8)
    for _ in range(8):
        for q in range(8): z = (y - s * K)[b == q]; c_[q] = np.nanmedian(z) if np.isfinite(z).sum() > 200 else 0
        g_ = np.linspace(0, 1.2, 25); s = g_[np.argmin([np.nanmean(abs(y - c_[b][:, None] - x * K)) for x in g_])]
    return s, c_


# --- a station's usual error (its spot: a ridge, a hot roof) apart from today's: only today's is weather, and it carries; the usual one carries little
def usual(C, v, n):                                           # (8 three-hour bins, stations): the median of truth less model over moments C, drawn to 0 where few
    b0, e0 = [], []
    for k in range(len(LEAD)): b0.append(hod(C, LEAD[k])); e0.append(np.array([c['truth'][k][:, v] - c['fut'][k][:, v] for c in C]))
    b, e = np.concatenate(b0), np.concatenate(e0); e = np.where(abs(e) <= QC[v], e, np.nan); U = np.zeros((8, n)); G_ = np.nanmedian(e, 0); G_ = np.where(np.isfinite(G_), G_, 0)
    for q in range(8): z = e[b == q]; m = np.isfinite(z).sum(0); U[q] = np.where(m > 0, (np.nan_to_num(np.nanmedian(z, 0)) * m + G_ * 10) / (m + 10), G_)
    return U


def parts(X, C, v, p, U, pu):                                 # carried: today's error (the station's usual one taken off), and the usual ones of the bin at the lead; itself left out
    import now as Nw; n = len(X); one = np.arange(n); T_ = []; z0 = np.zeros(n); Q = np.array([Nw.krige(X[:, 1], X[:, 0], X[:, 2], z0, X[:, 1], X[:, 0], X[:, 2], z0, np.where(np.any(U != 0, 0), U[q], np.nan), pu, one) for q in range(8)])
    for c in C: e = c['last'][:, v] - c['base'][:, v]; e = np.where(abs(e) <= QC[v], e - U[int(((c['tm'][0] / 60) % 24) // 3)], np.nan); T_.append(Nw.krige(X[:, 1], X[:, 0], X[:, 2], np.full(n, c['m']), X[:, 1], X[:, 0], X[:, 2], c['tm'], e, p, one))
    return np.array(T_), Q


def fit3(C, T_, Q, v, k):                                     # shares of today's and of the usual errors, and the model's own by the time of day
    y = np.array([c['truth'][k][:, v] - c['fut'][k][:, v] for c in C]); y = np.where(abs(y) <= QC[v], y, np.nan); b = hod(C, LEAD[k]); q = Q[b]; s, u, c_ = .5, .3, np.zeros(8); g_ = np.linspace(0, 1.2, 25)
    for _ in range(6):
        for j in range(8): z = (y - s * T_ - u * q)[b == j]; c_[j] = np.nanmedian(z) if np.isfinite(z).sum() > 200 else 0
        r = y - c_[b][:, None]; s = g_[np.argmin([np.nanmean(abs(r - u * q - x * T_)) for x in g_])]; u = g_[np.argmin([np.nanmean(abs(r - s * T_ - x * q)) for x in g_])]
    return float(s), float(u), c_


P1 = {'wide': {}, 'near': dict(La=12.), 'smooth': dict(n=2.), 'smooth, heights': dict(n=2., Lz=400.)}; PU = dict(a=2.5, La=12., b=.5, Lb=100., c=1.3, Lc=3., n=2., Lz=300., Lt=1e9)
# --- one formula at a station and away from it: the errors of near stations are alike only within a few km (c, Lc) and little beyond (a, b), so the weights themselves fall from nearly 1 at a station to little a few km away: no share
def spread_(X, C, v, p, hide): import now as Nw; n = len(X); return np.array([Nw.krige(X[:, 1], X[:, 0], X[:, 2], np.full(n, c['m']), X[:, 1], X[:, 0], X[:, 2], c['tm'], np.where(abs(c['last'][:, v] - c['base'][:, v]) <= QC[v], c['last'][:, v] - c['base'][:, v], np.nan), p, np.arange(n) if hide else None) for c in C])
def left(X, C, v, K, cc): y = np.array([c['truth'][0][:, v] - c['fut'][0][:, v] for c in C]); y = np.where(abs(y) <= QC[v], y, np.nan); return y, y - K - (np.array(cc)[hod(C, 0)][:, None] if cc is not None else 0)
def own(C, v): return np.array([np.where(abs(c['last'][:, v] - c['base'][:, v]) <= QC[v], c['truth'][0][:, v] - c['last'][:, v], np.nan) for c in C])


if __name__ == '__main__':
    what, d, g = sys.argv[1:4]
    if what == 'sites': sites_t(d, g)
    elif what == 'get': get(d, *map(int, sys.argv[4].split('/')), old=len(sys.argv) > 5, full=sys.argv[5:6] == ['full'])
    elif what == 'fit':
        ids, X, kind, C = cases(d, g, DEV); day = np.array([c['day'] for c in C]); print(len(C), 'moments', len(np.unique(day)), 'days'); fold = {x: i % 6 for i, x in enumerate(np.random.default_rng(3).permutation(np.unique(day)))}; fo = np.array([fold[x] for x in day]); best = {}
        OPT = {'mainland': {}, 'closer heights': dict(Lz=300.), 'closest heights': dict(Lz=150.), 'near': dict(La=12.), 'near, heights': dict(La=12., Lz=300.), 'noisier': dict(n=2.), 'noisier, heights': dict(n=2., Lz=300.), 'noisier, near, heights': dict(n=2., La=12., Lz=300.), 'noisiest, heights': dict(n=5., Lz=300.)}
        for v, nm in enumerate(VAR):
            K = {o: carried(X, C, v, {**BASEFIT, **q}) for o, q in OPT.items()}; tr = np.array([c['truth'][:, :, v] - c['fut'][:, :, v] for c in C]); tr = np.where(abs(tr) <= QC[v], tr, np.nan); s = {o: np.mean([np.nanmean(abs(tr[:, k] - fitted(C, K[o], v, k)[0] * K[o])) for k in (0, 1, 3)]) for o in OPT}; o = min(s, key=s.get); best[nm] = o; print(nm, 'spread chosen:', o, {a: round(float(b), 3) for a, b in s.items()})
            for k, L in enumerate(LEAD):
                P = {'NBM': tr[:, k], 'corrected': np.full(tr[:, k].shape, np.nan)}
                if L == 0: nr = near(X, C, v); full = np.array([c['fut'][0][:, v] for c in C]); r = tr[:, 0] + full - nr; P['nearest report (else NBM)'] = np.where(np.isfinite(nr), r, tr[:, 0])
                for q in range(6): sh, cc = fitted([c for c, x in zip(C, fo) if x != q], K[o][fo != q], v, k); P['corrected'][fo == q] = tr[fo == q, k] - sh * K[o][fo == q] - cc[hod(C, L)[fo == q]][:, None]
                print(line(f'  {nm} +{L} h', day, P, 'NBM'), 'share', fitted(C, K[o], v, k)[0])
        json.dump({'opt': {n: {**BASEFIT, **OPT[o]} for n, o in best.items()}, 'fit': {nm: [[float(a), [round(float(z), 3) for z in b]] for a, b in (fitted(C, carried(X, C, v, {**BASEFIT, **OPT[best[nm]]}), v, k) for k in range(len(LEAD)))] for v, nm in enumerate(VAR)}}, open(d + '/temps.json', 'w'))
    elif what == 'fit2':
        ids, X, kind, C = cases(d, g, DEV); n = len(ids); day = np.array([c['day'] for c in C]); fold = {x: i % 6 for i, x in enumerate(np.random.default_rng(3).permutation(np.unique(day)))}; fo = np.array([fold[x] for x in day]); W_ = json.load(open(d + '/temps.json')); best = {}
        for v, nm in enumerate(VAR):
            tr = np.array([c['truth'][:, :, v] - c['fut'][:, :, v] for c in C]); tr = np.where(abs(tr) <= QC[v], tr, np.nan); H = {}
            for q in range(6): U = usual([c for c, x in zip(C, fo) if x != q], v, n); H[q] = {o: parts(X, C, v, {**BASEFIT, **a}, U, PU) for o, a in P1.items()}
            def go(o, k):
                r = np.full(tr[:, k].shape, np.nan)
                for q in range(6): T_, Q = H[q][o]; s_, u_, c_ = fit3([c for c, x in zip(C, fo) if x != q], T_[fo != q], Q, v, k); b = hod(C, LEAD[k])[fo == q]; r[fo == q] = tr[fo == q, k] - s_ * T_[fo == q] - u_ * Q[b] - c_[b][:, None]
                return r
            sc = {o: np.mean([np.nanmean(abs(go(o, k))) for k in (0, 1, 3)]) for o in P1}; o = min(sc, key=sc.get); best[nm] = o; print(nm, 'chosen', o, {a: round(float(b), 3) for a, b in sc.items()}); K = carried(X, C, v, W_['opt'][nm])
            for k, L in enumerate(LEAD):
                old = np.full(tr[:, k].shape, np.nan)
                for q in range(6): sh, cc = fitted([c for c, x in zip(C, fo) if x != q], K[fo != q], v, k); old[fo == q] = tr[fo == q, k] - sh * K[fo == q] - cc[hod(C, L)[fo == q]][:, None]
                print(line(f'  {nm} +{L} h', day, {'NBM': tr[:, k], 'as the lower 48': old, 'usual apart': go(o, k)}, 'NBM'))
    elif what == 'now':                                      # development: "now" by the nearest report as the page takes it, of any station and of airports only, by how far it is
        ids, X, kind, C = cases(d, g, DEV); day = np.array([c['day'] for c in C]); W_ = json.load(open(d + '/temps.json')); air = np.array([k == 'asos' for k in kind]); D = np.hypot(104 * (X[:, None, 0] - X[None, :, 0]), 111.2 * (X[:, None, 1] - X[None, :, 1])); np.fill_diagonal(D, 1e9)
        for v, nm in enumerate(VAR):
            tr = np.array([c['truth'][0][:, v] - c['fut'][0][:, v] for c in C]); tr = np.where(abs(tr) <= QC[v], tr, np.nan); F0 = np.array([c['fut'][0][:, v] for c in C]); sh, cc = W_['fit'][nm][0]; new = tr - sh * carried(X, C, v, W_['opt'][nm]) - np.array(cc)[hod(C, 0)][:, None]
            for tag, only in (('any station', None), ('airports only', air)):
                nr = near(X, C, v, only); DD = D if only is None else np.where(only[None], D, 1e9); m = DD.min(1); print(nm, 'nearest report,', tag)
                for lo, hi in ((0, 5), (5, 10), (10, 30)): k = (m >= lo) & (m < hi); q = np.isfinite(nr) & k[None]; print(line(f'    {lo}-{hi} km', day, {'NBM': np.where(q, tr, np.nan), 'nearest': np.where(q, tr + F0 - nr, np.nan), 'corrected': np.where(q, new, np.nan)}, 'nearest')) if k.any() else None
    elif what == 'one':                                      # development: the settings of the one formula; hidden and at the station
        import itertools; ids, X, kind, C = cases(d, g, DEV, 'tnbm3' if sys.argv[4:5] == ['full'] else 'tnbm'); day = np.array([c['day'] for c in C])
        for v, nm in enumerate(VAR[:2]):
            r = []
            for a, La, b, c, Lc, n_, Lz in itertools.product((1., 2.5), (12., 30.), (0., 1.), (3., 7., 12.), (1.5, 3.), (.2, 1.), (800.,)):
                q = dict(a=a, La=La, b=b, Lb=150., c=c, Lc=Lc, n=n_, Lz=Lz, Lt=600.); H_, V_ = (left(X, C[::3], v, spread_(X, C[::3], v, q, h), None)[1] for h in (True, False)); seen = np.isfinite(own(C[::3], v)); r.append((np.nanmean(abs(H_)) + np.nanmean(abs(np.where(seen, V_, np.nan))), np.nanmean(abs(H_)), np.nanmean(abs(np.where(seen, V_, np.nan))), q))
            r.sort(key=lambda x: x[0]); print(nm, [(round(x[1], 3), round(x[2], 3), {k: x[3][k] for k in ('a', 'La', 'b', 'c', 'Lc', 'n')}) for x in r[:4]]); q = r[0][3]; y, H_ = left(X, C, v, spread_(X, C, v, q, True), None); V_ = left(X, C, v, spread_(X, C, v, q, False), None)[1]; o = own(C, v); k = np.isfinite(o); f = lambda e: np.where(k, e, np.nan)
            print(line('  hidden:', day, {'NBM': y, 'one formula': H_}, 'NBM')); print(line('  at the station:', day, {'its own last report': f(o), 'NBM': f(y), 'one formula': f(V_)}, 'its own last report')); W_ = json.load(open(d + '/temps.json')); W_.setdefault('one', {})[nm] = q; json.dump(W_, open(d + '/temps.json', 'w'))
    elif what in ('hours', 'hours_test'):                    # the hours ahead with the formula that is live (RESEARCH 65 left out a place at a station): away from stations and at one, shares fitted on development
        ids, X, kind, C = cases(d, g, DEV if what == 'hours' else TEST, 'tnbm3'); day = np.array([c['day'] for c in C]); W_ = json.load(open(d + '/temps.json')); air = np.array([k == 'asos' for k in kind]); W_.setdefault('share', {}); print(what, len(C), 'moments', len(np.unique(day)), 'days')
        for v, nm in enumerate(VAR):
            B = C if v < 2 else [dict(c, last=np.where(air[:, None], c['last'], np.nan)) for c in C]; H_, V_ = (spread_(X, B, v, W_['one'][nm], h) for h in (True, False)); sh = []
            for k, L in enumerate(LEAD):
                y = np.array([c['truth'][k][:, v] - c['fut'][k][:, v] for c in C]); y = np.where(abs(y) <= QC[v], y, np.nan); own_ = np.isfinite(np.array([c['last'][:, v] for c in B])); z = np.where(own_, y, np.nan); G_ = np.linspace(0, 1, 21)
                if what == 'hours': sh.append(float(G_[np.argmin([np.nanmean(abs(y - q * H_)) + np.nanmean(abs(z - q * V_)) for q in G_])]) if L else 1.)
                q = (sh if what == 'hours' else W_['share'][nm])[k]; print(line(f'  {nm} +{L} h away:', day, {'NBM': y, 'corrected': y - q * H_}, 'NBM'), '|', line('at a station:', day, {'NBM': z, 'corrected': np.where(own_, z - q * V_, np.nan)}, 'NBM'), f'share {q:.2f}')
            if what == 'hours': W_['share'][nm] = sh
        if what == 'hours': json.dump(W_, open(d + '/temps.json', 'w'))
    elif what == 'more':                                     # development: the older run; wind by one formula of the airports alone, near nothing but at them
        ids, X, kind, C = cases(d, g, DEV); _, _, _, B = cases(d, g, DEV, 'tnbm2'); W_ = json.load(open(d + '/temps.json')); air = np.array([k == 'asos' for k in kind]); have = {(c['day'], c['h']) for c in B}; C = [c for c in C if (c['day'], c['h']) in have]; have = {(c['day'], c['h']) for c in C}; B = [c for c in B if (c['day'], c['h']) in have]; day = np.array([c['day'] for c in C])
        for v, nm in enumerate(VAR[:2]):
            for tag, h in (('hidden', True), ('at the station', False)): E = {n: left(X, c, v, spread_(X, c, v, W_['one'][nm], h), None)[1] for n, c in (('newest run', C), ('run 2 h before', B))}; k = np.isfinite(own(B, v)) if not h else True; print(line(f'  {nm} {tag}:', day, {n: np.where(k, e, np.nan) for n, e in E.items()}, 'newest run'))
        A_ = [dict(c, last=np.where(air[:, None], c['last'], np.nan)) for c in B]; y = np.array([c['truth'][0][:, 2] - c['fut'][0][:, 2] for c in B]); o = np.where(air[None], own(B, 2), np.nan); best = []
        for c_, n_, Lc in ((4., 2., 2.), (4., 4., 2.), (4., 8., 2.), (4., 2., 4.), (4., 4., 4.)): q = dict(a=0., La=30., b=0., Lb=150., c=c_, Lc=Lc, n=n_, Lz=800., Lt=600.); a, b = (left(X, A_, 2, spread_(X, A_, 2, q, h), None)[1] for h in (True, False)); best.append((np.nanmean(abs(np.where(np.isfinite(o), b, np.nan))) + np.nanmean(abs(a)), q, a, b))
        _, q, a, b = min(best, key=lambda z: z[0]); print('wind', {k: q[k] for k in ('c', 'Lc', 'n')}); print(line('  hidden:', day, {'NBM': y, 'one formula': a}, 'NBM')); f = lambda e: np.where(np.isfinite(o), e, np.nan); print(line('  at an airport:', day, {'its own last report': f(o), 'NBM': f(y), 'one formula': f(b)}, 'its own last report')); W_['one']['wind'] = q; json.dump(W_, open(d + '/temps.json', 'w'))
    elif what == 'ship':                                     # THE TEST of what is built, once: the 1st and 24th of every month; the run of two hours before, wind from the airports alone
        ids, X, kind, C = cases(d, g, ('ship',), 'tnbm2'); day = np.array([c['day'] for c in C]); W_ = json.load(open(d + '/temps.json')); air = np.array([k == 'asos' for k in kind]); print('THE TEST', len(C), 'moments', len(np.unique(day)), 'days')
        for v, nm in enumerate(VAR):
            B = C if v < 2 else [dict(c, last=np.where(air[:, None], c['last'], np.nan)) for c in C]; nr = near(X, C, v, air); F0 = np.array([c['fut'][0][:, v] for c in C]); y = np.array([c['truth'][0][:, v] for c in C]) - F0; y = np.where(abs(y) <= QC[v], y, np.nan); H_, V_ = (left(X, B, v, spread_(X, B, v, W_['one'][nm], h), None)[1] for h in (True, False)); P = {'nearest airport (else NBM)': np.where(np.isfinite(nr), y + F0 - nr, y), 'NBM': y, 'built': H_}
            print(line(f'  {nm} now, away from stations:', day, P, 'nearest airport (else NBM)')); print(line('      at airports, each left out:', day, {n: e[:, air] for n, e in P.items()}, 'nearest airport (else NBM)')); o = own(B, v); f = lambda e: np.where(np.isfinite(o), e, np.nan)
            for t, q in (('a station', air | True), ('an airport', air)): print(line(f'      at {t}, its report known:', day, {n: e[:, q] for n, e in {'its own last report': f(o), 'NBM': f(y), 'built': f(V_)}.items()}, 'its own last report'))
    elif what == 'last':                                     # THE TEST of the one formula, once: the 13th and 28th of every month
        ids, X, kind, C = cases(d, g, ('temps',)); day = np.array([c['day'] for c in C]); W_ = json.load(open(d + '/temps.json')); air = np.array([k == 'asos' for k in kind]); print('THE TEST', len(C), 'moments', len(np.unique(day)), 'days')
        for v, nm in enumerate(VAR):
            nr = near(X, C, v, air); F0 = np.array([c['fut'][0][:, v] for c in C]); y = np.array([c['truth'][0][:, v] for c in C]) - F0; y = np.where(abs(y) <= QC[v], y, np.nan); P = {'nearest airport (else NBM)': np.where(np.isfinite(nr), y + F0 - nr, y), 'NBM': y}
            if v < 2: H_, V_ = (left(X, C, v, spread_(X, C, v, W_['one'][nm], h), None)[1] for h in (True, False)); P['one formula'] = H_
            print(line(f'  {nm} now, away from stations:', day, P, 'nearest airport (else NBM)')); print(line('      at airports, each left out:', day, {n: e[:, air] for n, e in P.items()}, 'nearest airport (else NBM)'))
            if v < 2: o = own(C, v); f = lambda e: np.where(np.isfinite(o), e, np.nan); [print(line(f'      at {t}, its report known:', day, {n: e[:, q] for n, e in {'its own last report': f(o), 'NBM': f(y), 'one formula': f(V_)}.items()}, 'its own last report')) for t, q in (('a station', air | True), ('an airport', air))]
    else:
        ids, X, kind, C = cases(d, g, TEST); day = np.array([c['day'] for c in C]); W_ = json.load(open(d + '/temps.json')); print('THE TEST', len(C), 'moments', len(np.unique(day)), 'days'); air = np.array([k == 'asos' for k in kind])
        for v, nm in enumerate(VAR):
            K = carried(X, C, v, W_['opt'][nm]); tr = np.array([c['truth'][:, :, v] - c['fut'][:, :, v] for c in C]); tr = np.where(abs(tr) <= QC[v], tr, np.nan)
            for k, L in enumerate(LEAD):
                sh, cc = W_['fit'][nm][k]; P = {'NBM': tr[:, k], 'corrected': tr[:, k] - sh * K - np.array(cc)[hod(C, L)][:, None]}
                if L == 0: nr = near(X, C, v); r = tr[:, 0] + np.array([c['fut'][0][:, v] for c in C]) - nr; P['nearest report (else NBM)'] = np.where(np.isfinite(nr), r, tr[:, 0]); nr = near(X, C, v, air); P['nearest airport (else NBM)'] = np.where(np.isfinite(nr), tr[:, 0] + np.array([c['fut'][0][:, v] for c in C]) - nr, tr[:, 0])
                print(line(f'  {nm} +{L} h', day, P, 'NBM')); L in (0, 3) and print(line('      airports alone', day, {n: e[:, air] for n, e in P.items()}, 'NBM'))
