"""Days 1 to 3: a learned correction (gradient-boosted trees) on top of the NBM (RESEARCH.md section 13e).

Question: the station bias of 13a is one number per station and hour of day. Does a model that learns how the NBM's error depends on the weather
(cloud, wind, mixing, snow cover, model disagreement and spread, season, time of day, the error now) do better, at stations and between them?

Inputs for each station, issue time T (03, 09, 15, 21 UTC) and lead L (15 to 72 hours, 3-hour steps); NBM run T-3h as in dayahead.py:
  the NBM's temperature, dew point and wind at T+L; its ensemble spread (std dev) of each; total cloud, snow depth (published to 48 hours; missing beyond), 10 m wind direction,
  80 m wind (decoupling at night); the official forecast minus the NBM (the variable being corrected); lead, local hour and day of year
  (as sine and cosine); latitude, longitude, elevation; the error now (observed at T minus the NBM's 3-hour forecast for T, from the same run).
  At a station: also the station's own error now and its station bias (13a). Between stations: instead of the station's own values, the
  Gaussian-weighted mean of the other stations' errors now (sigma 50 km, as in section 5), and the model is trained without the station
  (five groups of stations; each group scored by the model trained on the other four), so it is what a place without a station gets.
Target: observed minus NBM. One model per variable (scikit-learn HistGradientBoostingRegressor, absolute error loss, 300 trees, learning rate
0.07, 63 leaves, at least 200 rows per leaf; fixed, not tuned). Training: the 8th, 11th, 19th and 22nd of May to November 2026, and for each
held-out date only the dates before it (as in real time: a first version trained on all of them, including the 19th and 22nd after the date
being forecast, and with the day of the year as an input it could learn that week's weather; it is not used).
Scored once on the 15th of May to November 2026 (set C), the same rows as dayahead.py (where the official forecast exists).

    python3 dayahead.py nbm dev2C && python3 dayahead.py ndfd dev2C
    python3 mlday.py fetch         the extra NBM fields for C, devC and dev2C
    python3 mlday.py score
    python3 mlday.py wind          the wind check: a fixed adjustment by NBM wind, local hour and lead against the trees
Writes $WW_DATA/temps/dayx_YYYYmmddHH.npz; results/mlday_C.json, results/mlday_wind_C.json.
"""
import sys, os, json, datetime as dt, multiprocessing as mp
import numpy as np
import fetch_temps as FT
import dayahead as DA

OUT = FT.OUT
RES = DA.RES
LL = DA.LL
VARS = DA.VARS
KT = 1.943844
X_NAMES = {'tmp_sd': ':TMP:2 m above ground:{L} hour fcst:ens std dev', 'dpt_sd': ':DPT:2 m above ground:{L} hour fcst:ens std dev',
           'wind_sd': ':WIND:10 m above ground:{L} hour fcst:ens std dev', 'tcdc': ':TCDC:surface:{L} hour fcst:',
           'snod': ':SNOD:surface:{L} hour fcst:', 'wdir': ':WDIR:10 m above ground:{L} hour fcst:', 'wind80': ':WIND:80 m above ground:{L} hour fcst:'}
NOW_NAMES = {'temp': ':TMP:2 m above ground:3 hour fcst:', 'dpt': ':DPT:2 m above ground:3 hour fcst:', 'wind': ':WIND:10 m above ground:3 hour fcst:'}
TRAIN = ('devC', 'dev2C')


def fetch_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/dayx_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        R = T - dt.timedelta(hours=DA.NBM_LAG)
        o = {k: [] for k in X_NAMES}
        for L in LL:
            Lr = L + DA.NBM_LAG
            url = f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{Lr:03d}.co.grib2'
            idx = FT.http(url + '.idx').decode()
            have = [k for k, n in X_NAMES.items() if n.format(L=Lr) in idx]          # snow depth is published only to 48 hours
            gs = dict(zip(have, FT.field(url, [X_NAMES[k].format(L=Lr) for k in have])))
            for k in X_NAMES:
                x = np.asarray(gs[k].values, np.float32).ravel()[S_N] if k in gs else np.full(len(S_N), np.nan, np.float32)
                o[k].append(x * 1.8 if k in ('tmp_sd', 'dpt_sd') else x * KT if k in ('wind_sd', 'wind80') else x)
        gs = FT.field(f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f003.co.grib2', list(NOW_NAMES.values()))
        now = {'now_temp': DA.k2f(gs[0].values.ravel()[S_N]), 'now_dpt': DA.k2f(gs[1].values.ravel()[S_N]),
               'now_wind': np.asarray(gs[2].values.ravel()[S_N], np.float32) * KT}
        np.savez_compressed(fn, **{k: np.array(a, np.float32) for k, a in o.items()}, **now)
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:120]}'


def fetch():
    global S_N
    st = json.load(open(f'{OUT}/stations.json'))
    g = FT.field(f'{FT.NBM}/blend.20261015/06/core/blend.t06z.core.f042.co.grib2', [':TMP:2 m above ground:42 hour fcst:'])[0]
    S_N = FT.nearest(g, [s['lat'] for s in st], [s['lon'] for s in st])
    jobs = [(d, h) for w in ('C',) + TRAIN for d in FT.dates(w) for h in FT.ISSUES]
    n = bad = 0
    with mp.Pool(4) as p:
        for s in p.imap_unordered(fetch_job, jobs):
            n += 1; bad += s.startswith('FAIL')
            if s.startswith('FAIL') or n % 20 == 0:
                print(n, s, flush=True)
    print('DONE fetch', n, 'failed', bad, flush=True)


# ---- data set ---------------------------------------------------------------------------------------------------------
def gauss(sig, lat, lon):
    dx = (lon[None] - lon[:, None]) * 111.32 * np.cos(np.radians(lat[:, None])); dy = (lat[None] - lat[:, None]) * 111.2
    G = np.exp(-(dx * dx + dy * dy) / (2 * sig * sig)).astype(np.float32); np.fill_diagonal(G, 0)
    return G


def build(which, chosen, lat, lon, elev, G):
    """rows for all variables: features (station and between variants share most columns), target, reference forecasts, keys"""
    rows = {v: [] for v in VARS}
    for day in FT.dates(which):
        for hr in FT.ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr)
            fa, fb, fx = (f'{OUT}/{p}_{T:%Y%m%d%H}.npz' for p in ('day', 'dayndfd', 'dayx'))
            if not all(os.path.exists(f) for f in (fa, fb, fx)):
                continue
            A, B, X = np.load(fa), np.load(fb), np.load(fx)
            err_now = {}
            for v in VARS:
                e = DA.obs(v, T) - X['now_' + v]
                e = np.where(np.isfinite(e) & (np.abs(e) <= DA.QC), e, np.nan)
                ok = np.isfinite(e)
                err_now[v] = (e, (G @ np.nan_to_num(e)) / (G @ ok + 0.5))
            bias = {v: np.nan_to_num(DA.bias(v, T, *chosen[v])) for v in VARS}
            for i, L in enumerate(LL):
                V = T + dt.timedelta(hours=L)
                lh = (V.hour + lon / 15.0) % 24
                doy = V.timetuple().tm_yday
                nb = {v: A['nbm_' + v][i] for v in VARS}
                wd = np.radians(X['wdir'][i])
                common = [np.full(len(lat), L, np.float32), np.sin(2 * np.pi * lh / 24), np.cos(2 * np.pi * lh / 24),
                          np.full(len(lat), np.sin(2 * np.pi * doy / 365.25)), np.full(len(lat), np.cos(2 * np.pi * doy / 365.25)),
                          lat, lon, elev, nb['temp'], nb['dpt'], nb['wind'], nb['temp'] - nb['dpt'], X['tmp_sd'][i], X['dpt_sd'][i],
                          X['wind_sd'][i], X['tcdc'][i], X['snod'][i], np.sin(wd), np.cos(wd), X['wind80'][i] - nb['wind']]
                for v in VARS:
                    o = DA.obs(v, V)
                    off = B['ndfd_' + v][i]
                    ok = np.isfinite(o) & np.isfinite(nb[v]) & np.isfinite(off) & (np.abs(o - nb[v]) <= DA.QC)
                    idx = np.nonzero(ok)[0]
                    if not len(idx):
                        continue
                    f_common = np.stack([c[idx] for c in common] + [(off - nb[v])[idx]] + [err_now[w][1][idx] for w in VARS], 1)
                    f_own = np.stack([err_now[w][0][idx] for w in VARS] + [bias[v][V.hour][idx]], 1)
                    rows[v].append({'common': f_common.astype(np.float32), 'own': f_own.astype(np.float32), 'y': (o - nb[v])[idx].astype(np.float32),
                                    'nbm': nb[v][idx], 'off': off[idx], 'obs': o[idx], 'st': idx, 'date': np.full(len(idx), day.toordinal()),
                                    'L': np.full(len(idx), L)})
    return {v: {k: np.concatenate([r[k] for r in rows[v]]) for k in rows[v][0]} for v in VARS}


def model():
    from sklearn.ensemble import HistGradientBoostingRegressor
    return HistGradientBoostingRegressor(loss='absolute_error', max_iter=300, learning_rate=0.07, max_leaf_nodes=63, min_samples_leaf=200,
                                         early_stopping=False, random_state=0)


def score():
    st = json.load(open(f'{OUT}/stations.json'))
    lat, lon = np.array([s['lat'] for s in st], np.float32), np.array([s['lon'] for s in st], np.float32)
    elev = np.array([s.get('elev') or 0 for s in st], np.float32)
    G = gauss(50.0, lat, lon)
    chosen = {v: tuple(x) for v, x in json.load(open(f'{RES}/dayahead.json'))['chosen'].items()}
    for d in FT.dates('devC'):                    # station bias sources: the 2026 development dates (8th and 22nd), as in 13a
        DA.SRC[d] = DA.short_sums(d)
    tr = [build(w, chosen, lat, lon, elev, G) for w in TRAIN]
    tr = {v: {k: np.concatenate([t[v][k] for t in tr]) for k in tr[0][v]} for v in VARS}
    te = build('C', chosen, lat, lon, elev, G)
    fold = np.random.default_rng(0).integers(0, 5, len(st))
    res = {'training rows': {v: int(len(tr[v]['y'])) for v in VARS}, 'C': {}}
    for v in VARS:
        a, b = tr[v], te[v]
        Xa_s = np.concatenate([a['common'], a['own']], 1); Xb_s = np.concatenate([b['common'], b['own']], 1)
        p_station = np.zeros(len(b['y']), np.float32); p_between = np.zeros(len(b['y']), np.float32)
        for d in np.unique(b['date']):                  # each held-out date: trained only on development dates before it, as in real time
            past = a['date'] < d; now = b['date'] == d
            p_station[now] = model().fit(Xa_s[past], a['y'][past]).predict(Xb_s[now])
            for f in range(5):
                keep = past & (fold[a['st']] != f)
                sel = now & (fold[b['st']] == f)
                p_between[sel] = model().fit(a['common'][keep], a['y'][keep]).predict(b['common'][sel])
            print(v, 'trained for', dt.date.fromordinal(int(d)), 'rows', int(past.sum()), flush=True)
        sb = b['own'][:, -1]
        F = {'official': b['off'], 'nbm': b['nbm'], 'blend': (b['nbm'] + b['off']) / 2, 'nbm+sbias': b['nbm'] + sb,
             'trees at station': b['nbm'] + p_station, 'trees between stations': b['nbm'] + p_between}
        R = {}
        for d in np.unique(b['date']):
            sel_d = b['date'] == d
            R[d] = {}
            for L in LL:
                s = sel_d & (b['L'] == L)
                for nm, x in F.items():
                    R[d][(nm, v, L)] = [float(np.abs(b['obs'][s] - x[s]).sum()), int(s.sum())]
        res['C'][v] = {}
        for g in ('day 1', 'day 2', 'day 3'):
            Ls = DA.GROUPS[g]
            r = {nm: round(DA.mae(R, R, nm, v, Ls)[0], 3) for nm in F}
            r['rows'] = DA.mae(R, R, 'nbm', v, Ls)[1]
            for x, y in (('trees at station', 'nbm+sbias'), ('trees at station', 'official'), ('trees between stations', 'nbm'),
                         ('trees between stations', 'blend'), ('trees between stations', 'official')):
                r[f'{x} - {y}'] = DA.boot(R, x, y, v, Ls)
            res['C'][v][g] = r
            print(v, g, json.dumps(r), flush=True)
    json.dump(res, open(f'{RES}/mlday_C.json', 'w'), indent=1)


def fixed_table(a, b, past, now):
    """median observed-minus-NBM wind by NBM wind (1 kt bins to 25 kt), local hour (3-hour bins) and day group, from past dates"""
    def key(r, m):
        w = np.clip(np.floor(r['common'][m, 10]), 0, 25).astype(int)
        h = (np.floor((np.arctan2(r['common'][m, 1], r['common'][m, 2]) / (2 * np.pi) * 24) % 24 / 3)).astype(int)
        g = np.searchsorted([24, 48], r['common'][m, 0])
        return (w * 8 + h) * 3 + g
    ka, kb = key(a, past), key(b, now)
    ya = a['y'][past]
    med = np.zeros(26 * 8 * 3, np.float32)
    for k in np.unique(ka):
        sel = ka == k
        if sel.sum() >= 50:
            med[k] = np.median(ya[sel])
    return med[kb]


def score_wind():
    """Section 13e check: how much of the trees' wind gain does a fixed adjustment by NBM wind speed, local hour and lead get?"""
    st = json.load(open(f'{OUT}/stations.json'))
    lat, lon = np.array([s['lat'] for s in st], np.float32), np.array([s['lon'] for s in st], np.float32)
    elev = np.array([s.get('elev') or 0 for s in st], np.float32)
    G = gauss(50.0, lat, lon)
    chosen = {v: tuple(x) for v, x in json.load(open(f'{RES}/dayahead.json'))['chosen'].items()}
    for d in FT.dates('devC'):
        DA.SRC[d] = DA.short_sums(d)
    v = 'wind'
    tr = [build(w, chosen, lat, lon, elev, G)[v] for w in TRAIN]
    a = {k: np.concatenate([t[k] for t in tr]) for k in tr[0]}
    b = build('C', chosen, lat, lon, elev, G)[v]
    fold = np.random.default_rng(0).integers(0, 5, len(st))
    FX = [0, 1, 2, 10]                                   # lead, local hour (sine, cosine), NBM wind
    Xa_f = a['common'][:, FX]; Xb_f = b['common'][:, FX]
    Xa_fs = np.concatenate([Xa_f, a['own'][:, -1:]], 1); Xb_fs = np.concatenate([Xb_f, b['own'][:, -1:]], 1)
    Xa_s = np.concatenate([a['common'], a['own']], 1); Xb_s = np.concatenate([b['common'], b['own']], 1)
    P = {k: np.zeros(len(b['y']), np.float32) for k in ('table', 'fixed', 'fixed+sb', 'station', 'between')}
    for d in np.unique(b['date']):
        past = a['date'] < d; now = b['date'] == d
        P['table'][now] = fixed_table(a, b, past, now)
        P['fixed'][now] = model().fit(Xa_f[past], a['y'][past]).predict(Xb_f[now])
        P['fixed+sb'][now] = model().fit(Xa_fs[past], a['y'][past]).predict(Xb_fs[now])
        P['station'][now] = model().fit(Xa_s[past], a['y'][past]).predict(Xb_s[now])
        for f in range(5):
            keep = past & (fold[a['st']] != f); sel = now & (fold[b['st']] == f)
            P['between'][sel] = model().fit(a['common'][keep], a['y'][keep]).predict(b['common'][sel])
        print('trained for', dt.date.fromordinal(int(d)), flush=True)
    sb = b['own'][:, -1]
    F = {'nbm': b['nbm'], 'nbm+sbias': b['nbm'] + sb, 'fixed table': b['nbm'] + P['table'], 'fixed trees': b['nbm'] + P['fixed'],
         'fixed trees with station bias': b['nbm'] + P['fixed+sb'], 'trees at station': b['nbm'] + P['station'],
         'trees between stations': b['nbm'] + P['between']}
    R = {}
    for d in np.unique(b['date']):
        R[d] = {}
        for L in LL:
            s = (b['date'] == d) & (b['L'] == L)
            for nm, x in F.items():
                R[d][(nm, v, L)] = [float(np.abs(b['obs'][s] - x[s]).sum()), int(s.sum())]
    res = {}
    for g in ('day 1', 'day 2', 'day 3'):
        Ls = DA.GROUPS[g]; m = np.isin(b['L'], Ls)
        r = {nm: round(DA.mae(R, R, nm, v, Ls)[0], 3) for nm in F}
        r['mean error'] = {nm: round(float(np.mean(b['obs'][m] - x[m])), 3) for nm, x in F.items()}
        for x, y in (('fixed table', 'nbm'), ('fixed trees', 'nbm'), ('trees between stations', 'fixed trees'),
                     ('fixed trees with station bias', 'nbm+sbias'), ('trees at station', 'fixed trees with station bias')):
            r[f'{x} - {y}'] = DA.boot(R, x, y, v, Ls)
        res[g] = r
        print(g, json.dumps(r), flush=True)
    json.dump(res, open(f'{RES}/mlday_wind_C.json', 'w'), indent=1)


S_N = None
if __name__ == '__main__':
    DA.NST = len(json.load(open(f'{OUT}/stations.json')))
    {'fetch': fetch, 'score': score, 'wind': score_wind}[sys.argv[1]]()
