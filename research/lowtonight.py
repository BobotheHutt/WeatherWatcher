"""Tonight's low from the next-12-hours correction (RESEARCH.md section 13j).

13i found the evening temperature error the strongest single predictor of the error of the night's low, and the station-based next-12-hours
correction measures that error. Test: the official low for tonight plus the correction's change at the hour the official hourly forecast is
coldest within the part of the night the correction covers (the "shift" of 13g, fixed in advance; nothing is chosen on the held-out dates):

    low = official low + (NBM + correction - official hourly) at that hour

Correction: the section 7 trees `between-gbm+cloud` (stations nearby, not the station's own error: what a place between stations gets),
trained on the 2025 development dates (the 8th and 22nd) as in tempstack.py, applied at every station for leads 1 to 12 hours.
Scored on the 2025 held-out dates (the 15th of each month, all seasons), issue times 03 UTC (tonight: the night 00 to 12 UTC that began 3 hours
earlier; leads 1 to 12 cover 04 to 15 UTC), 15 UTC and 21 UTC (tonight: the night that begins at the next 00 UTC; leads cover 16 to 03 UTC and
22 to 09 UTC). Night hours: from 00 UTC to 08:00 local standard time (by longitude). 09 UTC is left out (little of the night is left).
Official: the official forecast's low (NDFD mint: the newest file at least 10 minutes before T that holds tonight; at 03 UTC that is the last
one before 00 UTC, since the night under way leaves the files after it) and hourly temperature
(fetch_ndfd.py). Observed low: the METAR 6-hour minimum groups for 00 to 12 UTC (pipeline/maxmin.py), extended with the hourly reports to
08:00 local standard time (13h); also scored against the 00 to 12 UTC low alone. Rows: the observed low, the official low and the shift exist,
and the observation is within 20 deg F of the official low. MAE and bias by issue time and time zone; 95% intervals from resampling the 12 dates.

    python3 lowtonight.py prep      observed lows and official lows for the nights (Iowa Environmental Mesonet, NDFD)
    python3 lowtonight.py run       trains the correction and scores
Work files in $WW_DATA/lowtonight/; writes results/lowtonight_A.json.
"""
import os, sys, json, datetime as dt
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
import tempcorr as TC
import tempstack as TS
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'pipeline'))

D = TC.D
W = os.path.join(TC.DATA, 'lowtonight')
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
NIGHT_OF = {3: 0, 15: 1, 21: 1}            # issue hour -> the night's date (days after the issue date)
ZONES = {-5: 'Eastern', -6: 'Central', -7: 'Mountain', -8: 'Pacific'}


def issues():
    return [(dt.datetime(d.year, d.month, d.day, h), dt.datetime(d.year, d.month, d.day) + dt.timedelta(days=NIGHT_OF[h]))
            for d in TC.dates('A') for h in NIGHT_OF]


def prep():
    import maxmin, days13
    st = json.load(open(f'{D}/stations.json')); lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])
    os.makedirs(W, exist_ok=True)
    for T, X in issues():
        f = os.path.join(W, f'obs_{X:%Y%m%d}.npy')
        if not os.path.exists(f):
            np.save(f, maxmin.fetch(X, st)[1]); print('observed low', X.date(), flush=True)
        f = os.path.join(W, f'off_{T:%Y%m%d%H}.npy')
        if not os.path.exists(f):
            os.environ.setdefault('RUNNER_TEMP', W)
            try:
                np.save(f, official_low(days13, T, X, lat, lon)); print('official low', T, flush=True)
            except Exception as e:
                print('official low missing', T, str(e)[-100:], flush=True)
    print('DONE prep', flush=True)


def official_low(days13, T, X, lat, lon):
    """the official low for the night starting at X (00 UTC): the newest mint file at least 10 minutes before T that holds it (days 1 to 3, then 4 to 7)"""
    import pygrib, corrlib as C
    for f, at in (('mn', T), ('mn', X), ('mn97', T)):    # after 00 UTC the night under way has left the newest file: then the one before 00 UTC
        t, key = days13.ndfd_key(f, at)
        p = os.path.join(W, 'mint.grb'); open(p, 'wb').write(C.http(f'{days13.NDFD}/{key}', timeout=600))
        out = None
        for m in pygrib.open(p):
            if m.validDate in (X, X + dt.timedelta(hours=12)):
                la, lo = m.latlons()
                if m.values.size == la.size:
                    v = np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 9000), np.nan).ravel()[C.nearest(la, lo, lat, lon)]
                    out = ((v - 273.15) * 1.8 + 32).astype(np.float32); break
        os.remove(p)
        if out is not None:
            return out
    raise RuntimeError('no mint period starting ' + str(X))


def features(T, st, slat, slon, elev):
    """the tempstack.py predictors (FEAT order) for every station and lead 1 to 12: array (12, stations, features); None if no data"""
    fn = f'{D}/{T:%Y%m%d%H}.npz'; o0 = TC.obs_at(T)
    if not os.path.exists(fn) or o0 is None:
        return None, None
    z = np.load(fn); N, H = z['nbm'], z['hrrr']; Q = TS.QC['temp']
    en = np.where(np.abs(o0 - N[0]) <= Q, o0 - N[0], np.nan); eh = np.where(np.abs(o0 - H[0]) <= Q, o0 - H[0], np.nan)
    f50n, d50 = TS.field(slat, slon, en, 50); f150n, _ = TS.field(slat, slon, en, 150); f50h, _ = TS.field(slat, slon, eh, 50)
    nan = np.full(len(st), np.nan, np.float32)
    sf = f'{D}/snow_{T:%Y%m%d%H}.npz'
    if os.path.exists(sf):
        sz = np.load(sf); so, sc, sd, tc = sz['obs_depth'], sz['hrrr_snowc'], sz['hrrr_snod'] * 1000, sz['tcdc']
        mis = np.where(np.isfinite(so), (so >= 25).astype(np.float32) - (sc >= 50).astype(np.float32), nan)
    else:
        so = sc = sd = mis = nan; tc = np.tile(nan, (len(TC.LEADS), 1))
    out = []
    for L in TC.LEADS[1:]:
        out.append(np.stack([en, eh, f50n, f150n, f50h, d50, H[L] - N[L], H[0] - N[0], N[L] - N[0], np.full(len(st), T.hour), np.full(len(st), L),
                             slat, slon, elev, so, sc, sd, mis, tc[L], tc[0], nan] + [nan] * len(TS.OM) + [nan, nan], 1))
    return np.array(out, np.float32), N


def boot(d_new, d_old, n, days, rng):
    days = np.array(days); u = np.unique(days)
    a = np.array([d_new[days == x].sum() for x in u]); b = np.array([d_old[days == x].sum() for x in u]); c = np.array([n[days == x].sum() for x in u])
    s = [((a[i].sum() - b[i].sum()) / c[i].sum()) for i in (rng.integers(0, len(u), len(u)) for _ in range(2000))]
    return [round(float(x), 3) for x in np.percentile(s, [50, 2.5, 97.5])]


def run():
    TS.VAR = 'temp'
    Xd, yd, _ = TS.table('dev')
    names = TS.GBM['between-gbm'] + TS.CLOUDF
    g = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.08, max_leaf_nodes=63, min_samples_leaf=200, l2_regularization=1.0, random_state=0)
    g.fit(TS.col(Xd, names), yd); del Xd, yd
    print('trained', flush=True)
    st = TC.ST; slat = np.array([s['lat'] for s in st]); slon = np.array([s['lon'] for s in st])
    elev = np.array([s['elev'] if s['elev'] is not None else np.nan for s in st], np.float32)
    off = np.clip(np.round(slon / 15), -8, -5).astype(int)
    rows = []                                             # (issue hour, zone offset, date index, err official, err shift) per station-night, two windows
    for di, (T, X) in enumerate(issues()):
        F, N = features(T, st, slat, slon, elev)
        fo, fl = os.path.join(W, f'obs_{X:%Y%m%d}.npy'), os.path.join(W, f'off_{T:%Y%m%d%H}.npy')
        nf = f'{D}/ndfd_{T:%Y%m%d%H}.npz'
        if F is None or not (os.path.exists(fo) and os.path.exists(fl) and os.path.exists(nf)):
            print('skip', T, flush=True); continue
        corr = g.predict(TS.col(F.reshape(-1, F.shape[2]), names)).reshape(12, -1)
        ours = N[1:] + corr                                # leads 1 to 12
        offh = np.load(nf)['temp'][1:]
        lo_off = np.load(fl); o_grp = np.load(fo)
        ext = np.full(len(st), np.nan)                     # hourly reports 12 UTC to 08 LST
        for h in range(5):
            x = TC.obs_at(X + dt.timedelta(hours=12 + h))
            x = np.full(len(st), np.nan) if x is None else np.where(h <= (8 - off) - 12, x, np.nan)
            ext = np.where(np.isnan(ext), x, np.where(np.isnan(x), ext, np.fmin(ext, x)))
        o_ext = np.where(np.isfinite(ext) & np.isfinite(o_grp), np.fmin(o_grp, ext), np.nan)
        valid = np.array([(T + dt.timedelta(hours=L) - X).total_seconds() / 3600 for L in range(1, 13)])      # hours after the night's 00 UTC
        cover = (valid[:, None] >= 0) & (valid[:, None] <= (8 - off)[None, :]) & np.isfinite(offh) & np.isfinite(ours)
        oh = np.where(cover, offh, np.inf)
        k = np.argmin(oh, 0); has = cover.any(0)
        j = np.arange(len(st))
        shift = np.where(has, lo_off + ours[k, j] - offh[k, j], np.nan)
        for wname, o in (('to 08 LST', o_ext), ('00-12 UTC', o_grp)):
            ok = np.isfinite(o) & np.isfinite(lo_off) & np.isfinite(shift) & (np.abs(o - lo_off) <= 20)
            for i in np.where(ok)[0]:
                rows.append((wname, T.hour, int(off[i]), T.date().isoformat(), float(lo_off[i] - o[i]), float(shift[i] - o[i]),
                             int(has[i] and cover[:, i].sum())))
        print(T, 'stations', int(has.sum()), flush=True)
    rng = np.random.default_rng(0)
    W_, H_, Z_, D_, EO, ES, NC = (np.array(c) for c in zip(*rows))
    res = {'rows': len(rows), 'C': {}}
    for wname in ('to 08 LST', '00-12 UTC'):
        res['C'][wname] = {}
        for hr in ('all', 3, 15, 21):
            for zo in ('all',) + tuple(ZONES):
                m = (W_ == wname) & ((H_ == hr) if hr != 'all' else True) & ((Z_ == zo) if zo != 'all' else True)
                if not m.any():
                    continue
                key = f'{"issue " + str(hr).zfill(2) + " UTC" if hr != "all" else "all issues"}, {ZONES.get(zo, "all zones")}'
                res['C'][wname][key] = {'rows': int(m.sum()), 'mae official': round(float(np.abs(EO[m]).mean()), 3),
                                        'mae shift': round(float(np.abs(ES[m]).mean()), 3), 'bias official': round(float(EO[m].mean()), 3),
                                        'bias shift': round(float(ES[m].mean()), 3),
                                        'shift - official': boot(np.abs(ES[m]), np.abs(EO[m]), np.ones(m.sum()), D_[m], rng)}
                print(wname, key, json.dumps(res['C'][wname][key]), flush=True)
    json.dump(res, open(f'{RES}/lowtonight_A.json', 'w'), indent=1)


if __name__ == '__main__':
    {'prep': prep, 'run': run}[sys.argv[1]]()
