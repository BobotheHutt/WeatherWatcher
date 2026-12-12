"""Satellite microclimate map for places between stations (RESEARCH.md section 15).

Question: each station's habitual NBM error (13a) is local: spread from neighbors by distance it does nothing (13b). Can it be predicted from
what a satellite sees at the place instead? GOES land surface temperature shows, at about 2 km, which places run colder at night or warmer by
day than their surroundings (valleys that pool cold air, cities, irrigated fields, coasts). Where the satellite's local anomaly differs from the
NBM's own anomaly at the same place, the NBM may be missing a microclimate.

Maps (from days that are not near the held-out dates: every day of May to November 2026 except the 12th to the 18th):
  satellite   GOES-19 (GOES-East) ABI land surface temperature, CONUS sector (ABI-L2-LSTC, clear sky only, high or medium quality retrievals), the scan at 09 UTC
              (night) and 20 UTC (day); mean per pixel over the days it was clear; local anomaly = the mean over 3 x 3 pixels (about 6 km) minus
              the mean over 25 x 25 pixels (about 50 km).
  NBM         its 2 m temperature valid at the same hours (hourly runs: 06 UTC + 3 h and 18 UTC + 2 h), same days; local anomaly = the grid
              point minus the mean over 21 x 21 points (about 50 km).
Target: each station's bias (13a: the NBM's 1- to 12-hour errors on the 2026 development dates, by hour of the day, k = 32), for temperature and
dew point. Model: gradient-boosted trees (fixed settings) predicting the bias at each hour of the day from latitude, longitude, elevation, the
hour, the NBM's night and day anomalies ('terrain and location'), and with the satellite's night and day anomalies and their difference from
the NBM's added ('with satellite'). Stations in five groups; each group predicted by the model trained on the other four, so the prediction is
what a place without a station gets. Scored: the NBM plus the predicted bias on days 1 to 3 (dayahead.py rows, the 15th of May to November
2026), against the NBM alone; the station's own bias (13a) shown as the ceiling.

    python3 satellite.py fetch
    python3 satellite.py score
Writes $WW_DATA/temps/sat_maps.npz (per-station features); results/satellite_C.json.
"""
import sys, os, re, json, datetime as dt, tempfile, multiprocessing as mp
import numpy as np, h5py
from scipy.ndimage import uniform_filter
import fetch_temps as FT
import dayahead as DA

OUT = FT.OUT
RES = DA.RES
TMP = os.environ.get('WW_TMP', tempfile.gettempdir())
G19 = 'https://noaa-goes19.s3.amazonaws.com'
HOURS = {'night': 9, 'day': 20}
NBM_RUN = {'night': (6, 3), 'day': (18, 2)}


def days():
    out = []
    d = dt.date(2026, 5, 1)
    while d <= dt.date(2026, 11, 30):
        if not 12 <= d.day <= 18:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def lst_job(args):
    d, kind = args
    try:
        doy = d.timetuple().tm_yday
        x = FT.http(f'{G19}/?list-type=2&prefix=ABI-L2-LSTC/{d.year}/{doy:03d}/{HOURS[kind]:02d}/&max-keys=5').decode()
        keys = re.findall(r'<Key>([^<]*)</Key>', x)
        if not keys:
            return d, kind, None
        tmp = os.path.join(TMP, f'lst_{os.getpid()}.nc')
        open(tmp, 'wb').write(FT.http(f'{G19}/{keys[0]}', timeout=300))
        with h5py.File(tmp, 'r') as f:
            a = f['LST'][:]; q = f['DQF'][:]
            ok = (a != f['LST'].attrs['_FillValue']) & (q <= 1)          # high or medium quality retrieval
            v = np.where(ok, a * f['LST'].attrs['scale_factor'][0] + f['LST'].attrs['add_offset'][0], 0).astype(np.float64)
        os.remove(tmp)
        return d, kind, (v, ok)
    except Exception as e:
        print('FAIL lst', d, kind, str(e)[:100], flush=True)
        return d, kind, None


def nbm_job(args):
    d, kind = args
    run, f = NBM_RUN[kind]
    try:
        g = FT.field(f'{FT.NBM}/blend.{d:%Y%m%d}/{run:02d}/core/blend.t{run:02d}z.core.f{f:03d}.co.grib2', [f':TMP:2 m above ground:{f} hour fcst:'])[0]
        return d, kind, np.asarray(g.values, np.float64)
    except Exception as e:
        print('FAIL nbm', d, kind, str(e)[:100], flush=True)
        return d, kind, None


def geo_index(lat, lon, f):
    """row and column of each point in the GOES-19 CONUS fixed grid"""
    import pyproj
    p = f['goes_imager_projection'].attrs
    h = float(p['perspective_point_height'][0])
    proj = pyproj.Proj(proj='geos', h=h, lon_0=float(p['longitude_of_projection_origin'][0]), sweep='x',
                       a=float(p['semi_major_axis'][0]), b=float(p['semi_minor_axis'][0]))
    xm, ym = proj(lon, lat)
    xs, xo = f['x'].attrs['scale_factor'][0], f['x'].attrs['add_offset'][0]
    ys, yo = f['y'].attrs['scale_factor'][0], f['y'].attrs['add_offset'][0]
    col = np.round((np.asarray(xm) / h - xo) / xs).astype(int); row = np.round((np.asarray(ym) / h - yo) / ys).astype(int)
    return row, col


def anomaly(S, N, small, big):
    m_s = uniform_filter(S, small) / np.maximum(uniform_filter(N, small), 1e-9)
    m_b = uniform_filter(S, big) / np.maximum(uniform_filter(N, big), 1e-9)
    return m_s, m_s - m_b, uniform_filter(N, small)


def fetch():
    st = json.load(open(f'{OUT}/stations.json'))
    lat, lon = np.array([s['lat'] for s in st]), np.array([s['lon'] for s in st])
    jobs = [(d, k) for d in days() for k in HOURS]
    S = {k: 0 for k in HOURS}; N = {k: 0 for k in HOURS}; NB = {k: 0 for k in HOURS}; NN = {k: 0 for k in HOURS}
    with mp.Pool(4) as p:
        for n, (d, k, r) in enumerate(p.imap_unordered(lst_job, jobs)):
            if r is not None:
                S[k] = S[k] + r[0]; N[k] = N[k] + r[1]
            if n % 40 == 0:
                print('lst', n, len(jobs), flush=True)
        for n, (d, k, r) in enumerate(p.imap_unordered(nbm_job, jobs)):
            if r is not None:
                NB[k] = NB[k] + r; NN[k] = NN[k] + 1
            if n % 40 == 0:
                print('nbm', n, len(jobs), flush=True)
    # station positions in both grids
    doy = days()[0].timetuple().tm_yday
    x = FT.http(f'{G19}/?list-type=2&prefix=ABI-L2-LSTC/2026/{doy:03d}/09/&max-keys=1').decode()
    tmp = os.path.join(TMP, 'lst_grid.nc'); open(tmp, 'wb').write(FT.http(f'{G19}/{re.findall(r"<Key>([^<]*)</Key>", x)[0]}', timeout=300))
    with h5py.File(tmp, 'r') as f:
        row, col = geo_index(lat, lon, f)
    os.remove(tmp)
    g = FT.field(f'{FT.NBM}/blend.20261015/06/core/blend.t06z.core.f003.co.grib2', [':TMP:2 m above ground:3 hour fcst:'])[0]
    flat = FT.nearest(g, lat, lon)
    shp = g.values.shape
    out = {}
    for k in HOURS:
        m, a, c = anomaly(S[k], N[k].astype(np.float64), 3, 25)
        inside = (row >= 0) & (row < m.shape[0]) & (col >= 0) & (col < m.shape[1])
        rr, cc = np.clip(row, 0, m.shape[0] - 1), np.clip(col, 0, m.shape[1] - 1)
        enough = inside & (c[rr, cc] >= 10)                    # at least 10 clear scans per pixel (mean over the 3 x 3 pixels)
        out[f'lst_{k}'] = np.where(enough, (m[rr, cc] - 273.15) * 1.8 + 32, np.nan)
        out[f'lst_anom_{k}'] = np.where(enough, a[rr, cc] * 1.8, np.nan)
        out[f'lst_clear_{k}'] = np.where(inside, c[rr, cc], 0)
        nm = NB[k] / NN[k]
        out[f'nbm_{k}'] = ((nm.ravel()[flat]) - 273.15) * 1.8 + 32
        out[f'nbm_anom_{k}'] = (nm - uniform_filter(nm, 21)).ravel()[flat] * 1.8
        print(k, 'stations with a satellite value', int(enough.sum()), 'NBM days', NN[k], flush=True)
    np.savez_compressed(f'{OUT}/sat_maps.npz', **out)
    print('DONE fetch', flush=True)


def score():
    from sklearn.ensemble import HistGradientBoostingRegressor
    st = json.load(open(f'{OUT}/stations.json')); NST = len(st); DA.NST = NST
    lat, lon = np.array([s['lat'] for s in st]), np.array([s['lon'] for s in st]); elev = np.array([s.get('elev') or 0 for s in st], float)
    M = np.load(f'{OUT}/sat_maps.npz')
    for d in FT.dates('devC'):
        DA.SRC[d] = DA.short_sums(d)
    chosen = {v: tuple(x) for v, x in json.load(open(f'{RES}/dayahead.json'))['chosen'].items()}
    fold = np.random.default_rng(1).integers(0, 5, NST)
    hrs = np.arange(24)
    base = [lat, lon, elev, M['nbm_anom_night'], M['nbm_anom_day'], M['nbm_night'] - M['nbm_day']]
    sat = [M['lst_anom_night'], M['lst_anom_day'], M['lst_anom_night'] - M['nbm_anom_night'], M['lst_anom_day'] - M['nbm_anom_day'],
           M['lst_night'] - M['nbm_night'], M['lst_day'] - M['nbm_day']]
    res = {'C': {}, 'stations with satellite values': int(np.isfinite(M['lst_anom_night']).sum())}
    PRED = {}
    for v in ('temp', 'dpt'):
        T_end = dt.datetime(2026, 11, 30)
        B = DA.bias(v, T_end, 365, chosen[v][1])                 # 24 x stations: each station's bias from all 2026 development dates
        has = np.isfinite(B).all(0) & (B != 0).any(0)          # stations with development-date errors
        def table(cols):
            X = np.concatenate([np.stack([np.repeat(c[None], 24, 0).ravel() for c in cols] +
                                          [np.repeat(np.sin(2 * np.pi * hrs / 24)[:, None], NST, 1).ravel(),
                                           np.repeat(np.cos(2 * np.pi * hrs / 24)[:, None], NST, 1).ravel()], 1)], 1)
            return X
        y = B.ravel(); stn = np.tile(np.arange(NST), 24); keep = np.tile(has, 24)
        for name, cols in (('terrain and location', base), ('with satellite', base + sat)):
            X = table(cols); P = np.zeros(len(y))
            for f in range(5):
                tr = keep & (fold[stn] != f); te = fold[stn] == f
                m = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=100, random_state=0)
                m.fit(X[tr], y[tr]); P[te] = m.predict(X[te])
            PRED[(v, name)] = P.reshape(24, NST)
    # score on days 1 to 3, the held-out dates
    for v in ('temp', 'dpt'):
        R = {}
        for day in FT.dates('C'):
            acc = R.setdefault(day, {})
            for hr in FT.ISSUES:
                T = dt.datetime(day.year, day.month, day.day, hr)
                fa, fb = f'{OUT}/day_{T:%Y%m%d%H}.npz', f'{OUT}/dayndfd_{T:%Y%m%d%H}.npz'
                if not (os.path.exists(fa) and os.path.exists(fb)):
                    continue
                A, Bf = np.load(fa), np.load(fb)
                own = np.nan_to_num(DA.bias(v, T, *chosen[v]))
                for i, L in enumerate(DA.LL):
                    V = T + dt.timedelta(hours=L)
                    o = DA.obs(v, V); nb = A['nbm_' + v][i]; off = Bf['ndfd_' + v][i]
                    ok = np.isfinite(o) & np.isfinite(nb) & np.isfinite(off) & (np.abs(o - nb) <= DA.QC) & np.isfinite(M['lst_anom_night'])
                    F = {'nbm': nb, "station's own bias": nb + own[V.hour],
                         'terrain and location': nb + PRED[(v, 'terrain and location')][V.hour],
                         'with satellite': nb + PRED[(v, 'with satellite')][V.hour]}
                    for nm, x in F.items():
                        a = acc.setdefault((nm, v, L), [0.0, 0]); a[0] += float(np.abs(o[ok] - x[ok]).sum()); a[1] += int(ok.sum())
        res['C'][v] = {}
        for g in ('day 1', 'day 2', 'day 3'):
            Ls = DA.GROUPS[g]
            r = {nm: round(DA.mae(R, R, nm, v, Ls)[0], 3) for nm in ('nbm', "station's own bias", 'terrain and location', 'with satellite')}
            r['rows'] = DA.mae(R, R, 'nbm', v, Ls)[1]
            r['terrain and location - nbm'] = DA.boot(R, 'terrain and location', 'nbm', v, Ls)
            r['with satellite - nbm'] = DA.boot(R, 'with satellite', 'nbm', v, Ls)
            r['with satellite - terrain and location'] = DA.boot(R, 'with satellite', 'terrain and location', v, Ls)
            res['C'][v][g] = r
            print(v, g, json.dumps(r), flush=True)
    json.dump(res, open(f'{RES}/satellite_C.json', 'w'), indent=1)


if __name__ == '__main__':
    {'fetch': fetch, 'score': score}[sys.argv[1]]()
