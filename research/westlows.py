"""Why do western lows run cold in December 2026? (RESEARCH.md section 13i)

13h found every forecast's lows about 1 deg F too cold in the Central, Mountain and Pacific time zones on December 1 to 8, 2026, after extending
the observed low to 08:00 local standard time. This looks for the cause, by night and station, using the day 1 low of the issue at 15 UTC the
day before (its night is 12 to 24 hours ahead):
  step 1   is the error a property of the station (the same every night) or of the weather (changing)? split-half reliability of station means
  step 2   by night, by elevation
  step 3   against candidate causes: observed overnight cloud (METAR ceilings, 03 to 15 UTC) and the NBM's forecast sky cover; snow on the
           ground (SNODAS, 06 UTC) and the HRRR's snow cover; observed and forecast overnight wind; the evening dew point and temperature
           errors (at 03 UTC, lead 12 h)
Errors are forecast minus observed. Ours: the value for places between stations (loo_hilo of the days13.py table).

    python3 westlows.py          (needs the files of winter13.py and lowcheck.py's observed lows; fetches METAR sky cover, NBM sky cover,
                                  SNODAS and HRRR snow for the nights)
Writes results/westlows.json.
"""
import os, io, csv, sys, glob, json, datetime as dt
import numpy as np
import fetch_temps as FT
import fetch_snow as FS
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'pipeline'))
import corrlib as C

W = os.path.join(FT.DATA, 'winter13')
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
NIGHTS = [dt.datetime(2026, 12, d) for d in range(2, 10)]      # the night 00-12 UTC of each date; issue at 15 UTC the day before
ZONES = {-5: 'Eastern', -6: 'Central', -7: 'Mountain', -8: 'Pacific'}
HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
COVER = {'CLR': 0, 'SKC': 0, 'NSC': 0, 'NCD': 0, 'FEW': 0.2, 'SCT': 0.45, 'BKN': 0.75, 'OVC': 1, 'VV': 1}


def sky_obs(st):
    """per station and hour (Dec 1 00 UTC on): the METAR total cover (largest layer, 0 to 1), NaN where no report"""
    fn = os.path.join(W, 'sky_obs.npy')
    if os.path.exists(fn):
        return np.load(fn)
    idx = {s['id']: i for i, s in enumerate(st)}; t0 = dt.datetime(2026, 12, 1)
    out = np.full((24 * 11, len(st)), np.nan, np.float32); best = np.full(out.shape, 99.0)
    for s in FT.STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        txt = FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&data=skyc1&data=skyc2&data=skyc3&data=skyc4&year1=2026&month1=11&day1=30&hour1=23'
                      f'&year2=2026&month2=12&day2=12&hour2=0&tz=Etc/UTC&format=onlycomma&report_type=3&missing=empty', timeout=600).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M'); h = round((t - t0).total_seconds() / 3600)
            off = abs((t - t0).total_seconds() / 60 - 60 * h); i = idx.get(r['station'])
            if i is None or not 0 <= h < out.shape[0] or off > 15 or off >= best[h, i]:
                continue
            c = [COVER.get((r.get(f'skyc{k}') or '').strip()) for k in range(1, 5)]
            c = [x for x in c if x is not None]
            if c:
                out[h, i] = max(c); best[h, i] = off
        print('sky', s, flush=True)
    np.save(fn, out)
    return out


def nbm_sky(st):
    """NBM sky cover (0 to 1) at the stations for each night, mean of 03 to 15 UTC, run 12 UTC the day before (lead 12 to 24 h of the 15 UTC issue)"""
    fn = os.path.join(W, 'nbm_sky.npy')
    if os.path.exists(fn):
        return np.load(fn)
    lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])
    out = np.zeros((len(NIGHTS), len(st)), np.float32); idx = None
    for n, X in enumerate(NIGHTS):
        R = X - dt.timedelta(hours=12)
        for h in (3, 6, 9, 12, 15):
            f = round((X + dt.timedelta(hours=h) - R).total_seconds() / 3600)
            g = C.messages(f'{C.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{f:03d}.co.grib2', [':TCDC:surface:'])[0]
            if idx is None:
                la, lo = g.latlons(); idx = C.nearest(la, np.where(lo > 180, lo - 360, lo), lat, lon)
            out[n] += np.asarray(g.values, np.float32).ravel()[idx] / 100 / 5
        print('nbm sky', X.date(), flush=True)
    np.save(fn, out)
    return out


def hrrr_snow(st):
    """HRRR snow cover (0 to 1) at the stations at 00 UTC of each night (run 23 UTC, 1 h)"""
    fn = os.path.join(W, 'hrrr_snow.npy')
    if os.path.exists(fn):
        return np.load(fn)
    lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])
    out = np.zeros((len(NIGHTS), len(st)), np.float32); idx = None
    for n, X in enumerate(NIGHTS):
        R = X - dt.timedelta(hours=1)
        g = C.messages(f'{HRRR}/hrrr.{R:%Y%m%d}/conus/hrrr.t{R:%H}z.wrfsfcf01.grib2', [':SNOWC:surface:'])[0]
        if idx is None:
            la, lo = g.latlons(); idx = C.nearest(la, np.where(lo > 180, lo - 360, lo), lat, lon)
        out[n] = np.asarray(g.values, np.float32).ravel()[idx] / 100
    np.save(fn, out)
    return out


def corr(x, y):
    ok = np.isfinite(x) & np.isfinite(y)
    return round(float(np.corrcoef(x[ok], y[ok])[0, 1]), 3) if ok.sum() > 10 else None


def binned(x, e, edges, names):
    out = {}
    for (a, b), nm in zip(zip(edges[:-1], edges[1:]), names):
        r = np.isfinite(x) & np.isfinite(e) & (x >= a) & (x < b)
        if r.sum():
            out[nm] = {'bias': round(float(e[r].mean()), 2), 'rows': int(r.sum())}
    return out


def main():
    st = json.load(open(f'{FT.OUT}/stations.json'))
    lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st]); elev = np.array([s.get('elev') or np.nan for s in st], float)
    off = np.clip(np.round(lon / 15), -8, -5).astype(int)
    hourly = {}
    for f in glob.glob(os.path.join(W, 'archive', '2026', '*', '*', '*.npz')):
        z = np.load(f); hourly[dt.datetime.strptime(str(z['issue']), '%Y%m%d%H')] = {v: z[f'obs_{v}'] for v in ('temp', 'dpt', 'wind')}
    t0 = dt.datetime(2026, 12, 1)
    sky = sky_obs(st); nsky = nbm_sky(st); hsnow = hrrr_snow(st)
    N, S = len(NIGHTS), len(st)
    E = {m: np.full((N, S), np.nan) for m in ('ours', 'official', 'nbm')}
    P = {k: np.full((N, S), np.nan) for k in ('obs_cloud', 'nbm_cloud', 'snow_depth', 'hrrr_snow', 'obs_wind', 'fc_wind', 'dpt_err', 'temp03_err', 'obs_low')}
    for n, X in enumerate(NIGHTS):
        T = X - dt.timedelta(hours=9)                                     # 15 UTC the day before
        z = np.load(os.path.join(W, 'archive', 'days', f'{T:%Y%m%d%H}.npz'))
        p = [str(x) for x in z['hilo_start']].index(f'mn {X:%Y%m%d}00')
        mm = np.load(os.path.join(W, 'maxmin', f'{X:%Y%m%d}.npz'))['mn']
        ext = np.full(S, np.nan)
        for h in range(0, 5):                                              # 12 UTC to 08 LST (up to 16 UTC)
            x = hourly.get(X + dt.timedelta(hours=12 + h), {}).get('temp', np.full(S, np.nan))
            x = np.where(h <= (8 - off) - 12, x, np.nan)
            ext = np.where(np.isnan(ext), x, np.where(np.isnan(x), ext, np.fmin(ext, x)))
        o = np.where(np.isfinite(ext) & np.isfinite(mm), np.fmin(mm, ext), np.nan)
        nb = z['nbm_hilo'][p]
        ok = np.isfinite(o) & (np.abs(o - nb) <= 20)
        for m, k in (('ours', 'loo_hilo'), ('official', 'official_hilo'), ('nbm', 'nbm_hilo')):
            E[m][n] = np.where(ok, z[k][p] - o, np.nan)
        P['obs_low'][n] = o
        hrs = [X + dt.timedelta(hours=h) for h in range(3, 16)]
        P['obs_cloud'][n] = np.nanmean([sky[int((t - t0).total_seconds() // 3600)] for t in hrs], 0)
        P['nbm_cloud'][n] = nsky[n]
        P['snow_depth'][n] = FS.snodas_depth(X.date(), lat, lon)
        P['hrrr_snow'][n] = hsnow[n]
        leads = list(z['leads'])
        wl = [leads.index(L) for L in (12, 15, 18, 21, 24)]                 # 03 to 15 UTC
        P['obs_wind'][n] = np.nanmean([hourly[T + dt.timedelta(hours=L)]['wind'] for L in (12, 15, 18, 21, 24)], 0)
        P['fc_wind'][n] = np.nanmean(z['pub_wind'][wl], 0)
        k12 = leads.index(12)
        P['dpt_err'][n] = z['loo_dpt'][k12] - hourly[T + dt.timedelta(hours=12)]['dpt']
        P['temp03_err'][n] = z['loo_temp'][k12] - hourly[T + dt.timedelta(hours=12)]['temp']
    res = {'by zone': {}, 'step 1': {}, 'step 2': {}, 'step 3': {}}
    for zo, zn in ZONES.items():
        r = off == zo
        res['by zone'][zn] = {m: round(float(np.nanmean(E[m][:, r])), 2) for m in E}
    west = (off <= -7)
    e = E['ours']
    # step 1: station-fixed or weather? split-half reliability of station means (odd against even nights), western stations with 6+ nights
    ok = west & (np.isfinite(e).sum(0) >= 6)
    a, b = np.nanmean(e[0::2][:, ok], 0), np.nanmean(e[1::2][:, ok], 0)
    sm = np.nanmean(e[:, ok], 0)
    res['step 1'] = {'stations': int(ok.sum()), 'split-half correlation of station means': corr(a, b),
                     'spread of station means (sd)': round(float(np.nanstd(sm)), 2), 'mean': round(float(np.nanmean(sm)), 2),
                     'night-to-night sd within a station': round(float(np.nanmean(np.nanstd(e[:, ok], 0))), 2),
                     'share of stations with a cold mean (< -1)': round(float(np.mean(sm < -1)), 2),
                     'share with a warm mean (> +1)': round(float(np.mean(sm > 1)), 2)}
    # step 2: by night and elevation
    res['step 2']['by night'] = {f'{X:%m-%d}': {m: round(float(np.nanmean(E[m][n, west])), 2) for m in E} for n, X in enumerate(NIGHTS)}
    ee = np.where(west[None], e, np.nan)
    res['step 2']['by elevation (m)'] = binned(np.broadcast_to(elev, e.shape).ravel(), ee.ravel(), [-100, 500, 1000, 1500, 2000, 4000],
                                               ['< 500', '500-1000', '1000-1500', '1500-2000', '>= 2000'])
    # step 3: candidate causes, western station-nights
    x = {k: np.where(west[None], v, np.nan).ravel() for k, v in P.items()}
    ev = ee.ravel()
    cl_err = x['nbm_cloud'] - x['obs_cloud']
    w_err = x['fc_wind'] - x['obs_wind']
    res['step 3'] = {
        'correlation with the low error': {'observed cloud': corr(x['obs_cloud'], ev), 'cloud: NBM minus observed': corr(cl_err, ev),
                                           'snow depth': corr(x['snow_depth'], ev), 'HRRR snow cover': corr(x['hrrr_snow'], ev),
                                           'observed wind': corr(x['obs_wind'], ev), 'wind: forecast minus observed': corr(w_err, ev),
                                           'evening dew point error': corr(x['dpt_err'], ev), 'evening temperature error (03 UTC)': corr(x['temp03_err'], ev)},
        'by observed cloud': binned(x['obs_cloud'], ev, [0, 0.1, 0.4, 0.7, 1.01], ['clear (< 0.1)', '0.1-0.4', '0.4-0.7', 'cloudy (>= 0.7)']),
        'by cloud, NBM minus observed': binned(cl_err, ev, [-2, -0.4, -0.15, 0.15, 0.4, 2], ['NBM much clearer', 'NBM clearer', 'about right', 'NBM cloudier', 'NBM much cloudier']),
        'by snow depth (mm)': binned(x['snow_depth'], ev, [0, 1, 50, 200, 1e9], ['none', '1-50', '50-200', '> 200']),
        'by snow: HRRR cover against SNODAS': {
            nm: {'bias': round(float(np.nanmean(ev[r])), 2), 'rows': int(np.isfinite(ev[r]).sum())}
            for nm, r in (('both bare', (x['hrrr_snow'] < 0.5) & (x['snow_depth'] < 1)), ('both snow', (x['hrrr_snow'] >= 0.5) & (x['snow_depth'] >= 1)),
                          ('HRRR snow, SNODAS bare', (x['hrrr_snow'] >= 0.5) & (x['snow_depth'] < 1)), ('HRRR bare, SNODAS snow', (x['hrrr_snow'] < 0.5) & (x['snow_depth'] >= 1)))},
        'by observed wind (kt)': binned(x['obs_wind'], ev, [0, 2, 5, 10, 100], ['calm (< 2)', '2-5', '5-10', '>= 10']),
        'by wind, forecast minus observed (kt)': binned(w_err, ev, [-50, -3, -1, 1, 3, 50], ['forecast much lower', 'lower', 'about right', 'higher', 'much higher']),
        'by evening temperature error (deg F)': binned(x['temp03_err'], ev, [-50, -3, -1, 1, 3, 50], ['< -3', '-3 to -1', '-1 to 1', '1 to 3', '> 3']),
        'by evening dew point error (deg F)': binned(x['dpt_err'], ev, [-50, -3, -1, 1, 3, 50], ['< -3', '-3 to -1', '-1 to 1', '1 to 3', '> 3']),
    }
    # how much each explains together: least squares on the western station-nights (standardized coefficients, R^2)
    cols = {'observed cloud': x['obs_cloud'], 'cloud: NBM minus observed': cl_err, 'snow depth (log)': np.log1p(x['snow_depth']),
            'HRRR snow cover': x['hrrr_snow'], 'observed wind': x['obs_wind'], 'wind: forecast minus observed': w_err,
            'evening temperature error': x['temp03_err'], 'evening dew point error': x['dpt_err']}
    M = np.column_stack(list(cols.values())); r = np.isfinite(M).all(1) & np.isfinite(ev)
    Z = (M[r] - M[r].mean(0)) / M[r].std(0); A = np.column_stack([np.ones(r.sum()), Z])
    coef, *_ = np.linalg.lstsq(A, ev[r], rcond=None)
    pred = A @ coef
    res['step 3']['together (least squares, standardized)'] = {'rows': int(r.sum()), 'R2': round(float(1 - ((ev[r] - pred) ** 2).sum() / ((ev[r] - ev[r].mean()) ** 2).sum()), 3),
                                                              'coefficients (deg F per sd)': {k: round(float(c), 3) for k, c in zip(cols, coef[1:])},
                                                              'intercept': round(float(coef[0]), 3)}
    json.dump(res, open(f'{RES}/westlows.json', 'w'), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
