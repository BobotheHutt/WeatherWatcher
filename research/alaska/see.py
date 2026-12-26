"""What sees Alaska's precipitation: now and to 6 hours, against the airports' reports of what is falling.

    python research/alaska/see.py get DIR PART/OF | obs DIR | fit DIR | test DIR
Fixed before any score: development, the 8th and 22nd of every month of 2025 and 2026; the test, once, the 1st and 15th. Four whole hours a day that go round the clock with the month. Only what was out at the hour counts: radar to 2 minutes before, NOAA's multi-sensor amount of the hour before the last, the newest HRRR-Alaska run
(every 3 hours, 65 minutes to come out), the NBM run of 2 hours before. A place is never told its own report. Truth: precipitation in the report nearest the hour (15 minutes), at stations that ever report any."""
import sys, os, re, io, csv, json, glob, gzip, datetime as dt, numpy as np, cv2, collections; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import region as G
from scipy.spatial import cKDTree
HR, IEM, LEAD = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com', 'https://mesonet.agron.iastate.edu', (0, 1, 2, 3, 4, 6); RX = re.compile('RA|DZ|SN|SG|PL|IC|GS|GR|UP|SH')
RAD = {'PAIH': (59.4603, -146.3031), 'PAHG': (60.7259, -151.3514), 'PAPD': (65.0351, -147.5014), 'PACG': (56.8525, -135.5292), 'PAKC': (58.6794, -156.6294), 'PABC': (60.7919, -161.8764), 'PAEC': (64.5114, -165.2950)}
hours = lambda days: [dt.datetime(y, m, d, (6 * k + m + d) % 24) for y in (2025, 2026) for m in range(1, 13) for d in days for k in range(4)]; DEV, TEST = hours((8, 22)), hours((1, 15))
def sites(d): F = json.load(open(d + '/asos.json'))['features']; S = {f['properties']['sid']: (*f['geometry']['coordinates'][:2], f['properties']['elevation'] or 0) for f in F}; S = {k: v for k, v in S.items() if 51 < v[1] < 71.8 and -175.5 < v[0] < -126.5}; i = sorted(S); return i, np.array([S[k] for k in i])
_T = {}
def cells(m, X, r):                                           # the cells within r km of each station, by the grid's own places
    k = (m.gridType, m.Ni if m.has_key('Ni') else m.Nx, r)
    if k not in _T: la, lo = m.latlons(); p = lambda a, o: np.stack([np.cos(np.radians(a)) * np.cos(np.radians(o)), np.cos(np.radians(a)) * np.sin(np.radians(o)), np.sin(np.radians(a))], -1).reshape(-1, 3); _T[k] = cKDTree(p(la, lo)).query_ball_point(p(X[:, 1], X[:, 0]), r / 6371)
    return _T[k]
def around(m, X, r, f): z = np.asarray(np.ma.filled(m.values, np.nan), np.float32).ravel(); return np.array([f(z[c]) if len(c) else np.nan for c in cells(m, X, r)], np.float32)


def case(t, X):
    import pygrib; o = {}
    def mrms(p, u, back):
        K = [(k, dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S')) for d in {u.date(), (u - dt.timedelta(minutes=back)).date()} for k in re.findall(r'<Key>([^<]+)</Key>', G.http(f'{G.MRMS}?list-type=2&max-keys=1000&prefix=ALASKA/{p}/{d:%Y%m%d}/').decode())]; K = [x for x in K if x[1] <= u and (u - x[1]).total_seconds() <= back * 60]
        return None if not K else np.asarray(pygrib.fromstring(gzip.decompress(G.http(G.MRMS + max(K, key=lambda x: x[1])[0]))).values, np.float32)
    ij = np.rint((72 - X[:, 1]) / .01 - .5).astype(int), np.rint((X[:, 0] + 176) / .01 - .5).astype(int)
    def win(v, km, f):
        r = []
        for i, j, la in zip(*ij, X[:, 1]): a, b = max(1, round(km / 1.112)), max(1, round(km / 1.112 / np.cos(np.radians(la)))); w = v[max(i - a, 0):i + a + 1, max(j - b, 0):j + b + 1]; r.append(f(w) if w.size else np.nan)
        return np.array(r, np.float32)
    u = t - dt.timedelta(minutes=2); v = mrms('PrecipFlag_00.00', u, 20)
    if v is None: return None
    o['cov'] = win(v, 1, lambda w: (w > -2.5).mean()); o['flag3'], o['flag10'], o['flag25'] = (win(v, k, lambda w: (w > 0).mean()) for k in (3, 10, 25)); v = mrms('MergedReflectivityQCComposite_00.50', u, 20); o['ref10'] = win(v, 10, np.max) if v is not None else np.full(len(X), np.nan); v = mrms('RadarQualityIndex_00.00', u, 20); o['rqi'] = win(v, 1, np.mean) if v is not None else np.full(len(X), np.nan)
    v = mrms('MultiSensor_QPE_01H_Pass1_00.00', t - dt.timedelta(minutes=58), 5); o['qpe'] = win(v, 3, np.max) if v is not None else np.full(len(X), np.nan)
    r = t - dt.timedelta(minutes=65); r = r.replace(minute=0, hour=r.hour // 3 * 3); n = t - dt.timedelta(hours=2)
    for L in LEAD:
        w = t + dt.timedelta(hours=L); f = int((w - r).total_seconds() // 3600); U = f'{HR}/hrrr.{r:%Y%m%d}/alaska/hrrr.t{r:%H}z.wrfsfcf{f:02d}.ak.grib2'; I = G.http(U + '.idx').decode().splitlines(); m = pygrib.fromstring(G.message(G.http, U, f':PRATE:surface:{f} hour fcst', I)); o[f'hp{L}'] = around(m, X, 8, lambda z: (z * 3600 > .02).mean()); o[f'hr{L}'] = around(m, X, 8, lambda z: z.mean() * 3600); o[f'hw{L}'] = around(m, X, 30, lambda z: (z * 3600 > .02).mean())
        e = int((w - n).total_seconds() // 3600) + (L == 0); U = f'{G.NBM}/blend.{n:%Y%m%d}/{n:%H}/core/blend.t{n:%H}z.core.f{e:03d}.ak.grib2'; o[f'nb{L}'] = around(pygrib.fromstring(G.message(G.http, U, rf':APCP:surface:{e - 1}-{e} hour acc fcst:prob >0.254')), X, 4, np.nanmean)
    return o


if __name__ == '__main__':
    what, d = sys.argv[1:3]; ids, X = sites(d)
    if what == 'get':
        k, n = map(int, sys.argv[3].split('/')); os.makedirs(d + '/case', exist_ok=True)
        for t in sorted(DEV + TEST)[k::n]:
            f = f'{d}/case/{t:%Y%m%d%H}.npz'
            if os.path.exists(f) or t > dt.datetime(2026, 12, 25): continue
            try:
                o = case(t, X)
                if o: np.savez(f + '.t.npz', **o); os.replace(f + '.t.npz', f)
                else: print(t, 'no radar', flush=True)
            except Exception as e: print(t, type(e).__name__, str(e)[:100], flush=True)
    elif what == 'obs':
        import time
        for y in (2025, 2026):
            for k in range(0, len(ids), 40):
                f = f'{d}/wx_{y}_{k}.csv'
                if os.path.exists(f): continue
                b = G.http(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in ids[k:k + 40])}&data=wxcodes&year1={y}&month1=1&day1=1&year2={y + 1}&month2=1&day2=1&tz=Etc/UTC&format=onlycomma&missing=empty&report_type=3&report_type=4"); open(f, 'wb').write(b); print(y, k, len(b), flush=True); time.sleep(3)
    else:
        from sklearn.ensemble import HistGradientBoostingClassifier; from sklearn.linear_model import LogisticRegression; from sklearn.metrics import roc_auc_score; from joblib import Parallel, delayed; import bisect
        R = collections.defaultdict(lambda: ([], []))
        for f in sorted(glob.glob(d + '/wx_*.csv')):
            for q in csv.reader(open(f)):
                if len(q) == 3 and q[1][:2] == '20': a = R[q[0]]; a[0].append(dt.datetime.strptime(q[1], '%Y-%m-%d %H:%M').timestamp() / 60); a[1].append(bool(RX.search(q[2])))
        able = {s: np.mean(R[s][1]) > .01 for s in ids if len(R[s][1]) > 2000}; use = np.array([able.get(s, False) for s in ids]); km = np.min([111.2 * np.hypot(X[:, 1] - a, (X[:, 0] - b) * np.cos(np.radians(X[:, 1]))) for a, b in RAD.values()], 0); D = 111.2 * np.hypot(X[:, None, 1] - X[None, :, 1], (X[:, None, 0] - X[None, :, 0]) * np.cos(np.radians(X[:, 1]))[:, None]); np.fill_diagonal(D, 1e9)
        def rep(s, m, lo, hi):                               # the report nearest minute m within lo..hi
            T, v = R[s]; j = bisect.bisect_left(T, m); b = [k for k in (j - 1, j) if 0 <= k < len(T) and lo <= T[k] - m <= hi]; return float(v[min(b, key=lambda k: abs(T[k] - m))]) if b else np.nan
        def table(cs):
            o = []
            for t in sorted(cs):
                f = f'{d}/case/{t:%Y%m%d%H}.npz'
                if not os.path.exists(f): continue
                z = dict(np.load(f)); m = t.timestamp() / 60; w = np.array([rep(s, m - 5, -60, 0) if u else np.nan for s, u in zip(ids, use)]); ok = np.isfinite(w); near = [(lambda K: (K @ np.where(ok, w, 0) + .15 * .3) / (K @ ok + .3))(np.exp(-.5 * (D / k) ** 2)) for k in (40, 120, 300)]
                for L in LEAD:
                    y = np.array([rep(s, m + 60 * L, -15, 15) if u else np.nan for s, u in zip(ids, use)])
                    for i in np.flatnonzero(np.isfinite(y)): o.append([int(f'{t:%Y%m%d}') - 20000000, L, y[i], km[i], z['cov'][i], z['flag3'][i], z['flag10'][i], z['flag25'][i], z['ref10'][i], z['rqi'][i], z['qpe'][i], z[f'hp{L}'][i], z[f'hr{L}'][i], z[f'hw{L}'][i], z[f'nb{L}'][i] / 100, near[0][i], near[1][i], near[2][i], X[i, 2], i])
            return np.array(o, np.float32)
        C = ['day', 'L', 'y', 'km', 'cov', 'flag3', 'flag10', 'flag25', 'ref10', 'rqi', 'qpe', 'hp', 'hr', 'hw', 'nb', 'n40', 'n120', 'n300', 'elev', 'site']; c = lambda T, n: T[:, C.index(n)]; SETS_ = {'NBM refitted': ['nb'], 'HRRR': ['hp', 'hr', 'hw'], 'NBM + HRRR': ['nb', 'hp', 'hr', 'hw'], 'and airports': ['nb', 'hp', 'hr', 'hw', 'n40', 'n120', 'n300'], 'and radar': ['nb', 'hp', 'hr', 'hw', 'n40', 'n120', 'n300', 'cov', 'flag3', 'flag10', 'flag25', 'ref10', 'rqi', 'qpe']}
        mk = lambda T, S: np.column_stack([c(T, 'L')] + [c(T, n) for n in S]); fit = lambda T, S: HistGradientBoostingClassifier(max_iter=150, learning_rate=.05, max_leaf_nodes=12, min_samples_leaf=300, l2_regularization=5, monotonic_cst=[0] + [0 if n in ('cov', 'rqi') else 1 for n in S]).fit(mk(T, S), c(T, 'y'))
        def tell(T, P, tag):
            dy = c(T, 'day'); u = np.unique(dy); pk = np.random.default_rng(1).integers(0, len(u), (3000, len(u))); y = c(T, 'y'); print(tag, len(T), 'reports', len(u), f'days, precipitation in {100 * y.mean():.1f}%')
            for nm, k in (('now, to 120 km of a radar', (c(T, 'L') == 0) & (c(T, 'km') < 120)), ('now, 120 to 230 km', (c(T, 'L') == 0) & (c(T, 'km') >= 120) & (c(T, 'km') < 230)), ('now, beyond', (c(T, 'L') == 0) & (c(T, 'km') >= 230)), ('+1 h', c(T, 'L') == 1), ('+2, +3 h', (c(T, 'L') == 2) | (c(T, 'L') == 3)), ('+4, +6 h', c(T, 'L') >= 4)):
                N = np.array([(k & (dy == x)).sum() for x in u]); b = None; print(f'  {nm} ({k.sum()}, {100 * y[k].mean():.0f}%)')
                for n, p in P.items(): s = np.array([(((p - y) ** 2) * k)[dy == x].sum() for x in u]); b = s if b is None else b; e = (s - b)[pk].sum(1) / N[pk].sum(1); F = (p >= .4) & k; O = (y > 0) & k; h = (F & O).sum(); print(f'     {n:14s} Brier {s.sum() / N.sum():.4f} [{np.percentile(e, 2.5):+.4f},{np.percentile(e, 97.5):+.4f}] AUC {roc_auc_score(y[k], p[k]):.3f} | at 40%: CSI {h / (F | O).sum():.2f} POD {h / O.sum():.2f} FAR {1 - h / max(F.sum(), 1):.2f} bias {F.sum() / O.sum():.2f}')
        import pickle; print('stations that report weather', int(use.sum()), 'of', len(ids), '| within 120, 230 km of a radar', int((use & (km < 120)).sum()), int((use & (km < 230)).sum()))
        if what == 'fit':
            T = table(DEV); np.save(d + '/dev.npy', T); y = c(T, 'y'); k0 = c(T, 'L') == 0
            print('each alone, now: AUC by distance from a radar'); [print(f'   {n:7s}', ' | '.join(f'{a}-{b} km {roc_auc_score(y[q], np.nan_to_num(c(T, n)[q], nan=-99)):.3f}' for a, b in ((0, 120), (120, 230), (230, 9999)) for q in [k0 & (c(T, 'km') >= a) & (c(T, 'km') < b)])) for n in ('flag3', 'flag10', 'ref10', 'qpe', 'hp', 'hw', 'nb', 'n40', 'n120')]
            u = np.unique(c(T, 'day')); fo = np.array([{x: i % 5 for i, x in enumerate(np.random.default_rng(3).permutation(u))}[x] for x in c(T, 'day')]); J = [(n, i) for n in SETS_ for i in range(5)]; P = {n: np.zeros(len(T)) for n in SETS_}
            for (n, i), p in zip(J, Parallel(n_jobs=4)(delayed(lambda n, i: fit(T[fo != i], SETS_[n]).predict_proba(mk(T[fo == i], SETS_[n]))[:, 1])(n, i) for n, i in J)): P[n][fo == i] = p
            tell(T, P, 'development, days left out in turn:'); pickle.dump({n: fit(T, S) for n, S in SETS_.items()}, open(d + '/see.pkl', 'wb'))
        else: T = table(TEST); M = pickle.load(open(d + '/see.pkl', 'rb')); tell(T, {n: M[n].predict_proba(mk(T, S))[:, 1] for n, S in SETS_.items()}, 'THE TEST:')
