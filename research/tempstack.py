"""Combining models and nearby stations for the temperature correction (RESEARCH.md section 6).

Uses the data of section 5 (fetch_temps.py). For every station, issue time T and lead L (1 to 12 hours) the target is the NBM's error at
T + L (observed - NBM; rows with an error above 20 deg F are left out of training and scoring as bad readings). Predictors:

  own_nbm, own_hrrr   the station's own error at T against each model (only for the "station" case)
  f50_nbm, f150_nbm   errors at other stations nearby (Gaussian weights, sigma 50 and 150 km, the station itself left out)
  f50_hrrr            the same for the HRRR
  dens50              the sum of the 50 km weights (how many stations are near)
  dmod_L, dmod_0      HRRR - NBM at T + L and at T (where the two models disagree)
  dnbm                NBM at T + L - NBM at T (the forecast change)
  hour, lead, lat, lon, elev

Corrections compared (each added to the NBM), trained on development dates, scored on held-out dates:
  own                 linear in own_nbm, one weight per issue hour and lead (section 5's "own fit")
  own+near            linear in own_nbm, f50_nbm, f150_nbm
  own+near+models     linear in own_nbm, own_hrrr, f50_nbm, f150_nbm, f50_hrrr, dmod_L, dmod_0
  station-gbm         gradient-boosted trees on all predictors
  near                linear in f50_nbm (section 5's "field fit")
  near+models         linear in f50_nbm, f150_nbm, f50_hrrr, dmod_L, dmod_0
  between-gbm         gradient-boosted trees on all predictors except own_*

    python3 tempstack.py OUT.json
    python3 tempstack.py OUT.json snow        (section 7: adds the snow and cloud predictors; scores also on snow rows)
    python3 tempstack.py OUT.json var=dpt|wind|gust  (section 8: the same for dew point, wind speed or gust, with cloud predictors;
                                                  data from fetch_vars.py; gust: where no gust is reported the mean wind is used)
    python3 tempstack.py OUT.json [var=...] set=B     (scores on 2024 dates instead: the second-year check)
    python3 tempstack.py OUT.json [...] train=dev+dev2 (trains on 48 days instead of 24)
    python3 tempstack.py OUT.json [...] ndfd           (also scores the official NWS forecast, fetch_ndfd.py, on the same rows)
    python3 tempstack.py OUT.json [...] ec             (section 9: ECMWF as an extra predictor, and ECMWF itself scored; ECMWF rows only)
    python3 tempstack.py OUT.json [...] om             (also scores the other models of fetch_openmeteo.py, on the sampled stations only)
    python3 tempstack.py summary FILE BASE 'method;method'
"""
import os, sys, json, datetime as dt
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
import tempcorr as TC

DATA = TC.DATA; D = TC.D
BASEF = ['own_nbm', 'own_hrrr', 'f50_nbm', 'f150_nbm', 'f50_hrrr', 'dens50', 'dmod_L', 'dmod_0', 'dnbm', 'hour', 'lead', 'lat', 'lon', 'elev']
SNOWF = ['snow_obs', 'snow_mod_cover', 'snow_mod_depth', 'snow_mismatch']   # section 7 (fetch_snow.py); NaN where not downloaded
CLOUDF = ['cloud_L', 'cloud_0']
OM = ['best_match', 'ecmwf_ifs025', 'gfs_seamless', 'icon_seamless', 'gem_seamless', 'jma_seamless', 'meteofrance_seamless', 'ukmo_seamless']
ECF = ['ec_L', 'ec_0']                         # ECMWF (fetch_ecmwf.py) minus the NBM at T+L and at T: tested as predictors (section 9)
FEAT = BASEF + SNOWF + CLOUDF + ['ndfd'] + ['om_' + m for m in OM] + ECF
# ndfd: the official NWS forecast minus the NBM; om_*: other models (fetch_openmeteo.py) minus the NBM. Scored as competitors, never predictors.
LIN = {
    'own': ['own_nbm'],
    'own+near': ['own_nbm', 'f50_nbm', 'f150_nbm'],
    'own+near+models': ['own_nbm', 'own_hrrr', 'f50_nbm', 'f150_nbm', 'f50_hrrr', 'dmod_L', 'dmod_0'],
    'near': ['f50_nbm'],
    'near+models': ['f50_nbm', 'f150_nbm', 'f50_hrrr', 'dmod_L', 'dmod_0'],
}
GBM = {'station-gbm': BASEF, 'between-gbm': [f for f in BASEF if not f.startswith('own_')]}
NOGEO = [f for f in BASEF if not f.startswith('own_') and f not in ('lat', 'lon', 'elev')]
GBM_SNOW = {                                    # section 7: what snow and cloud add (ablation)
    'between-gbm-nogeo': NOGEO,
    'between-gbm+cloud': GBM['between-gbm'] + CLOUDF,
    'between-gbm+snow': GBM['between-gbm'] + SNOWF,
    'between-gbm+snow+cloud': GBM['between-gbm'] + SNOWF + CLOUDF,
    'station-gbm+snow+cloud': BASEF + SNOWF + CLOUDF,
}


def field(slat, slon, err, sig):
    """leave-one-out Gaussian-weighted mean of station errors at each station, and the weight sum"""
    ok = np.isfinite(err); idx = np.nonzero(ok)[0]
    m = np.zeros(len(slat), np.float32); ws = np.zeros(len(slat), np.float32)
    for a in range(0, len(slat), 400):
        pl, po = slat[a:a + 400, None], slon[a:a + 400, None]
        dx = (po - slon[ok][None]) * 111.32 * np.cos(np.radians(pl)); dy = (pl - slat[ok][None]) * 111.2
        w = np.exp(-(dx * dx + dy * dy) / (2 * sig * sig))
        w[np.arange(len(pl))[:, None] + a == idx[None]] = 0
        s = w.sum(1); m[a:a + 400] = (w @ err[ok]) / (s + 0.5); ws[a:a + 400] = s
    return m, ws


VAR = 'temp'
QC = {'temp': 20.0, 'dpt': 20.0, 'wind': 25.0, 'gust': 30.0}     # errors above this (deg F or kt) are treated as bad readings
OBSV = {}


def var_obs(t):
    """observed VAR at hour t for all stations (fetch_vars.py), or None"""
    m = (t.year, t.month if t.day >= 8 else t.month - 1)
    if m not in OBSV:
        fn = f'{D}/obsv_{m[0]}{m[1]:02d}.npz'
        if not os.path.exists(fn):
            return None
        z = np.load(fn); OBSV[m] = (dt.datetime.fromisoformat(str(z['t0'])), z['dwpf'], z['sknt'], np.fmax(z['gust'], z['sknt']))
    t0, dp, ws, gs = OBSV[m]
    h = int((t - t0).total_seconds() // 3600)
    if not 0 <= h < len(dp):
        return None
    return {'dpt': dp, 'wind': ws, 'gust': gs}[VAR][h]


def table(which):
    TC.load_common()
    st = TC.ST
    slat = np.array([s['lat'] for s in st]); slon = np.array([s['lon'] for s in st])
    elev = np.array([s['elev'] if s['elev'] is not None else np.nan for s in st], np.float32)
    rows, ys, days = [], [], []
    for di, day in enumerate(TC.dates(which)):
        for hr in TC.ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr); fn = f'{D}/{T:%Y%m%d%H}.npz'
            obs = TC.obs_at if VAR == 'temp' else var_obs
            if VAR != 'temp':
                fn = f'{D}/vars_{T:%Y%m%d%H}.npz'
            o0 = obs(T)
            if not os.path.exists(fn) or o0 is None:
                continue
            z = np.load(fn); N, H = (z['nbm'], z['hrrr']) if VAR == 'temp' else (z[f'nbm_{VAR}'], z[f'hrrr_{VAR}'])
            Q = QC[VAR]
            en = np.where(np.abs(o0 - N[0]) <= Q, o0 - N[0], np.nan)
            eh = np.where(np.abs(o0 - H[0]) <= Q, o0 - H[0], np.nan)
            f50n, d50 = field(slat, slon, en, 50); f150n, _ = field(slat, slon, en, 150); f50h, _ = field(slat, slon, eh, 50)
            sf = f'{D}/snow_{T:%Y%m%d%H}.npz'
            nan = np.full(len(st), np.nan, np.float32)
            if os.path.exists(sf):
                sz = np.load(sf); so, sc, sd, tc = sz['obs_depth'], sz['hrrr_snowc'], sz['hrrr_snod'] * 1000, sz['tcdc']
                mis = np.where(np.isfinite(so), (so >= 25).astype(np.float32) - (sc >= 50).astype(np.float32), np.nan)
            else:
                so = sc = sd = mis = nan; tc = np.tile(nan, (len(TC.LEADS), 1))
            nf = f'{D}/ndfd_{T:%Y%m%d%H}.npz'
            ND = np.load(nf)[{'temp': 'temp', 'dpt': 'td', 'wind': 'wspd'}.get(VAR, 'temp')] if os.path.exists(nf) else np.full((len(TC.LEADS), len(st)), np.nan)
            ef = f'{D}/ec_{T:%Y%m%d%H}.npz'
            EC = np.load(ef)[VAR] if os.path.exists(ef) and VAR in ('temp', 'dpt', 'wind') else np.full((len(TC.LEADS), len(st)), np.nan)
            of = f'{D}/om_{T:%Y%m%d}.npz'
            OMZ = np.load(of) if os.path.exists(of) else None
            for L in TC.LEADS[1:]:
                oL = obs(T + dt.timedelta(hours=L))
                if oL is None:
                    continue
                y = oL - N[L]
                ok = np.isfinite(y) & (np.abs(y) <= Q)
                X = np.stack([en, eh, f50n, f150n, f50h, d50, H[L] - N[L], H[0] - N[0], N[L] - N[0],
                              np.full(len(st), hr), np.full(len(st), L), slat, slon, elev, so, sc, sd, mis, tc[L], tc[0], ND[L] - N[L]]
                             + [OMZ[f'{m}|{VAR}'][hr + L] - N[L] if OMZ is not None else nan for m in OM]
                             + [EC[L] - N[L], EC[0] - N[0]], 1)[ok]
                rows.append(X.astype(np.float32)); ys.append(y[ok].astype(np.float32)); days.append(np.full(ok.sum(), di, np.int16))
        print(which, day, flush=True)
    return np.concatenate(rows), np.concatenate(ys), np.concatenate(days)


def col(X, names):
    return X[:, [FEAT.index(n) for n in names]]


def fit_linear(X, y, names):
    """one least-squares fit (no intercept; missing predictors as 0) per issue hour and lead"""
    W = {}
    for hr in TC.ISSUES:
        for L in TC.LEADS[1:]:
            m = (X[:, FEAT.index('hour')] == hr) & (X[:, FEAT.index('lead')] == L)
            A = np.nan_to_num(col(X[m], names)); W[(hr, L)] = np.linalg.lstsq(A, y[m], rcond=None)[0]
    return W


def pred_linear(W, X, names):
    out = np.zeros(len(X), np.float32); A = np.nan_to_num(col(X, names))
    for (hr, L), w in W.items():
        m = (X[:, FEAT.index('hour')] == hr) & (X[:, FEAT.index('lead')] == L)
        out[m] = A[m] @ w
    return out


def subsets(X):
    so, sc = X[:, FEAT.index('snow_obs')], X[:, FEAT.index('snow_mod_cover')]
    obs_snow, mod_snow = np.nan_to_num(so) >= 25, np.nan_to_num(sc) >= 50
    return {'': np.ones(len(X), bool), '@snow': obs_snow | mod_snow, '@mismatch': obs_snow ^ mod_snow}


def scores(name, pred, X, y, days, subs=None):
    """per lead and date: [sum |error|, sum error^2, n], for all rows and for each subset"""
    e = y - pred; out = {}
    for tag, sm in (subs or {'': np.ones(len(X), bool)}).items():
        for L in TC.LEADS[1:]:
            for d in np.unique(days):
                m = (X[:, FEAT.index('lead')] == L) & (days == d) & sm
                if m.any():
                    out[f'{name}{tag}|{L}|{d}'] = [float(np.abs(e[m]).sum()), float((e[m] ** 2).sum()), int(m.sum())]
    return out


def summary(path, base, methods):
    import gzip, collections
    R = json.load((gzip.open if path.endswith('.gz') else open)(path, 'rt'))['res']
    rows = collections.defaultdict(dict)
    for k, v in R.items():
        m, L, d = k.split('|'); rows[(m, int(L))][d] = np.array(v)
    mae = lambda r, sel=None: (lambda a: a[0] / a[2])(sum(r[d] for d in (sel if sel is not None else r)))
    show = (1, 2, 3, 6, 9, 12)
    print(f'MAE (deg F for temperature and dew point, kt for wind) by lead (hours), dates {len(rows[(base, 1)])}')
    print(f'{"method":20s}' + ''.join(f'{"L" + str(L):>8s}' for L in show))
    for m in [base] + methods:
        print(f'{m:20s}' + ''.join(f'{mae(rows[(m, L)]):8.3f}' for L in show))
    rng = np.random.default_rng(3)
    print(f'change in MAE vs {base}, median [95% interval over dates]')
    for m in methods:
        cells = []
        for L in (1, 3, 6, 12):
            a, b = rows[(m, L)], rows[(base, L)]; ds = sorted(a); o = []
            for _ in range(2000):
                sel = list(rng.choice(ds, len(ds))); o.append(mae(a, sel) - mae(b, sel))
            lo, md, hi = np.percentile(o, [2.5, 50, 97.5]); cells.append(f'L{L}: {md:+.3f} [{lo:+.3f},{hi:+.3f}]')
        print(f'{m:20s}' + '  '.join(cells))


if __name__ == '__main__' and sys.argv[1] == 'summary':
    summary(sys.argv[2], sys.argv[3], sys.argv[4].split(';')); sys.exit()
if __name__ == '__main__':
    opts = sys.argv[2:]
    VAR = next((o[4:] for o in opts if o.startswith('var=')), 'temp')
    HOLD = next((o[4:] for o in opts if o.startswith('set=')), 'A')     # A: 2025 held-out dates; B: 2024 (second-year check)
    TRAIN = next((o[6:] for o in opts if o.startswith('train=')), 'dev')   # dev, or dev+dev2 (48 training days)
    parts = [table(w) for w in TRAIN.split('+')]
    Xd, yd, dd = (np.concatenate([p[k] for p in parts]) for k in range(3)); Xa, ya, da = table(HOLD)
    has_own = np.isfinite(Xa[:, FEAT.index('own_nbm')])
    print('rows dev', len(yd), 'held out', len(ya), 'held-out rows with own error', has_own.mean().round(3), flush=True)
    # every method is scored on the same rows: those where the station had a usable error at T
    keep = has_own
    if 'ndfd' in opts:     # score every method only where the official forecast is also available, and score the official forecast itself
        keep &= np.isfinite(Xa[:, FEAT.index('ndfd')])
        print('held-out rows with the official forecast', keep.mean().round(3), flush=True)
    if 'om' in opts:       # the same for the other models: only rows (the sampled stations) where every one of them has a value
        for m in OM:
            keep &= np.isfinite(Xa[:, FEAT.index('om_' + m)])
        print('held-out rows with all other models', keep.mean().round(3), flush=True)
    if 'ec' in opts:       # and for ECMWF; training keeps only rows with ECMWF too
        keep &= np.isfinite(Xa[:, FEAT.index('ec_L')])
        print('held-out rows with ECMWF', keep.mean().round(3), flush=True)
        kd = np.isfinite(Xd[:, FEAT.index('ec_L')]); Xd, yd, dd = Xd[kd], yd[kd], dd[kd]
        print('training rows with ECMWF', kd.mean().round(3), flush=True)
    Xa, ya, da = Xa[keep], ya[keep], da[keep]
    res = {}
    snow = 'snow' in opts
    if VAR != 'temp' or ((HOLD != 'A' or TRAIN != 'dev') and not snow):      # section 8 (and the second-year check): the section 6 methods plus cloud cover (section 7), no snow
        GBM_SNOW = {'between-gbm+cloud': GBM['between-gbm'] + CLOUDF, 'station-gbm+cloud': BASEF + CLOUDF,
                    'between-gbm-nogeo+cloud': NOGEO + CLOUDF}
    subs = subsets(Xa) if snow else None
    print('held-out rows with snow (observed or model)', subs['@snow'].mean().round(3) if snow else '-', flush=True)
    res.update(scores('nbm', np.zeros(len(ya)), Xa, ya, da, subs))
    if 'ndfd' in opts:
        res.update(scores('nws', Xa[:, FEAT.index('ndfd')], Xa, ya, da, subs))
    if 'ec' in opts:
        res.update(scores('ecmwf', Xa[:, FEAT.index('ec_L')], Xa, ya, da, subs))
        GBM_SNOW = {'between-gbm+cloud': GBM['between-gbm'] + CLOUDF, 'between-gbm+cloud+ec': GBM['between-gbm'] + CLOUDF + ECF,
                    'station-gbm+cloud': BASEF + CLOUDF, 'station-gbm+cloud+ec': BASEF + CLOUDF + ECF}
    if 'om' in opts:
        for m in OM:
            res.update(scores('om:' + m, Xa[:, FEAT.index('om_' + m)], Xa, ya, da, subs))
    for name, names in ({} if snow or 'ec' in opts else LIN).items():
        res.update(scores(name, pred_linear(fit_linear(Xd, yd, names), Xa, names), Xa, ya, da)); print('done', name, flush=True)
    for name, names in (GBM_SNOW if 'ec' in opts else {**GBM, **GBM_SNOW} if snow or VAR != 'temp' or HOLD != 'A' or TRAIN != 'dev' else GBM).items():
        g = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.08, max_leaf_nodes=63, min_samples_leaf=200,
                                          l2_regularization=1.0, random_state=0)
        g.fit(col(Xd, names), yd)
        res.update(scores(name, g.predict(col(Xa, names)), Xa, ya, da, subs)); print('done', name, flush=True)
    json.dump({'res': res, 'dates': [str(d) for d in TC.dates(HOLD)]}, open(sys.argv[1], 'w'), separators=(',', ':'))
