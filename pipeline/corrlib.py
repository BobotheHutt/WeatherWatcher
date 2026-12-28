"""Shared parts of the next-12-hours correction (docs/RESEARCH.md sections 5 to 9): data access, quality control and the predictors.

The hourly job (hourly.py) and the weekly training (train.py) both build their predictors here, so the live model sees exactly the inputs it was
trained on. The predictors are those of the "between stations, no location" model (`between-gbm-nogeo+cloud` in research/tempstack.py):

    f50_nbm, f150_nbm   Gaussian-weighted mean of the NBM's current error at stations, 50 and 150 km
    f50_hrrr            the same for the HRRR, 50 km
    dens50              sum of the 50 km weights (how much station information there is)
    dmod_L, dmod_0      HRRR minus NBM at T+L and at T
    dnbm                NBM change from T to T+L
    hour, lead          issue hour (UTC) and lead time (hours)
    cloud_L, cloud_0    HRRR total cloud cover at T+L and at T

The target is the observation at T+L minus the NBM's forecast for T+L. Latitude, longitude and elevation are deliberately not used, so the model
cannot learn a bias tied to a station's location and is valid between stations.
"""
import time, json, urllib.request, urllib.error
import numpy as np, pygrib
import outside
from scipy.spatial import cKDTree

HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
HRRR_NOMADS = 'https://nomads.ncep.noaa.gov/pub/data/nccf/com/hrrr/prod'      # NCEP's own server: the same files, kept about 2 days
NBM = 'https://noaa-nbm-grib2-pds.s3.amazonaws.com'
HLAG, NLAG = 1, 2                  # HRRR run started at T-1h, NBM at T-2h: the newest complete runs at T+10 min
LEADS = tuple(range(0, 13))
VARS = ('temp', 'dpt', 'wind')
QC = {'temp': 20.0, 'dpt': 20.0, 'wind': 25.0}     # current errors beyond this (deg F or kt) are treated as bad readings
FEATURES = ['f50_nbm', 'f150_nbm', 'f50_hrrr', 'dens50', 'dmod_L', 'dmod_0', 'dnbm', 'hour', 'lead', 'cloud_L', 'cloud_0']
KT = 1.943844
K2F = lambda a: (np.asarray(a, np.float32) - 273.15) * 1.8 + 32


def http(url, rng=None, tries=6, timeout=180):
    for k in range(tries):
        try:
            h = {'User-Agent': 'weatherwatcher'}
            if rng:
                h['Range'] = f'bytes={rng[0]}-{rng[1]}'
            return outside.open(urllib.request.Request(url, headers=h), timeout=timeout).read()
        except Exception as e:
            if outside.ours(e): raise
            if k == tries - 1 or (isinstance(e, urllib.error.HTTPError) and e.code == 404):     # a missing file is reported at once
                raise RuntimeError(f'{url[:100]}: {e}')
            time.sleep(2 * (k + 1))


def messages(url, names):
    """the GRIB messages whose .idx line contains each of names (first match), decoded"""
    idx = http(url + '.idx').decode().splitlines()
    out = []
    for nm in names:
        k = next(i for i, l in enumerate(idx) if nm in l)
        a = int(idx[k].split(':')[1]); b = int(idx[k + 1].split(':')[1]) - 1 if k + 1 < len(idx) else ''
        out.append(pygrib.fromstring(http(url, (a, b))))
    return out


def nbm_url(run, L):
    return f'{NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{NLAG + L:03d}.co.grib2'


def hrrr_url(run, L, base=HRRR):
    return f'{base}/hrrr.{run:%Y%m%d}/conus/hrrr.t{run:%H}z.wrfsfcf{HLAG + L:02d}.grib2'


def hrrr_urls(run, L):
    """the AWS copy first, then NOMADS: in the AWS copy, the files of the 23 UTC run written after midnight arrive together at about 00:45
    to 00:55 UTC every night (checked 2026-12-05 to 12-08), while NOMADS has them within minutes of being written"""
    return [hrrr_url(run, L), hrrr_url(run, L, HRRR_NOMADS)]


NBM_NAMES = [':TMP:2 m above ground:', ':DPT:2 m above ground:', ':WIND:10 m above ground:']
HRRR_NAMES = [':TMP:2 m above ground', ':DPT:2 m above ground:', ':UGRD:10 m above ground:', ':VGRD:10 m above ground:', ':TCDC:entire atmosphere:']


def nbm_fields(g):
    """NBM messages (TMP, DPT, WIND) to {var: array} in deg F and kt"""
    return {'temp': K2F(g[0].values), 'dpt': K2F(g[1].values), 'wind': np.asarray(g[2].values, np.float32) * KT}


def hrrr_fields(g):
    """HRRR messages (TMP, DPT, UGRD, VGRD, TCDC) to {var: array}, plus total cloud cover (percent)"""
    return {'temp': K2F(g[0].values), 'dpt': K2F(g[1].values), 'wind': (np.hypot(g[2].values, g[3].values) * KT).astype(np.float32),
            'tcdc': np.asarray(g[4].values, np.float32)}


def xyz(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)


def nearest(glat, glon, lat, lon):
    """flat indices of the grid points (glat, glon arrays) nearest to the points"""
    glon = np.where(glon > 180, glon - 360, glon)
    return cKDTree(xyz(glat.ravel(), glon.ravel())).query(xyz(np.asarray(lat), np.asarray(lon)))[1]


def current_errors(var, obs0, n0, h0):
    """NBM and HRRR errors at stations at T (observation minus model), with the research quality control"""
    q = QC[var]
    en = np.where(np.abs(obs0 - n0) <= q, obs0 - n0, np.nan)
    eh = np.where(np.abs(obs0 - h0) <= q, obs0 - h0, np.nan)
    return en.astype(np.float32), eh.astype(np.float32)


def field(slat, slon, err, sig, plat, plon, loo=False):
    """Gaussian-weighted mean of the station errors at the points, and the weight sum. loo: the points are the stations themselves and each
    station's own error is left out (training), as in research/tempstack.py"""
    ok = np.isfinite(err); idx = np.nonzero(ok)[0]
    m = np.zeros(len(plat), np.float32); ws = np.zeros(len(plat), np.float32)
    sl, so, e = slat[ok], slon[ok], err[ok]
    for a in range(0, len(plat), 2000):
        pl, po = plat[a:a + 2000, None], plon[a:a + 2000, None]
        dx = (po - so[None]) * 111.32 * np.cos(np.radians(pl)); dy = (pl - sl[None]) * 111.2
        w = np.exp(-(dx * dx + dy * dy) / (2 * sig * sig))
        if loo:
            w[np.arange(len(pl))[:, None] + a == idx[None]] = 0
        s = w.sum(1); m[a:a + 2000] = (w @ e) / (s + 0.5); ws[a:a + 2000] = s
    return m, ws


def predictors(f50n, f150n, f50h, d50, N, H, TC, hour, L):
    """predictor matrix (rows = points) for lead L; N, H: model values at the points for leads 0..12 (index by lead); TC: cloud cover"""
    n = len(f50n)
    return np.stack([f50n, f150n, f50h, d50, H[L] - N[L], H[0] - N[0], N[L] - N[0], np.full(n, hour, np.float32),
                     np.full(n, L, np.float32), TC[L], TC[0]], 1).astype(np.float32)


def model_hour(hour, trained_hours):
    """the issue hour given to the model: the hour itself once training covers it, otherwise the nearest trained hour (the starting model was
    trained on 03, 09, 15 and 21 UTC only; the weekly retraining on the live archive covers every hour)"""
    if hour in trained_hours:
        return hour
    return min(trained_hours, key=lambda h: min(abs(h - hour), 24 - abs(h - hour)))


def fetch_obs(stations, T, max_min=15):
    """observations at T from aviationweather.gov (all reports of the hour before T+15 min, 60 stations per request; the service returns at
    most 400 reports per request): per station the report nearest T within max_min minutes, a routine METAR preferred over a special (the
    research used routine reports). Deg F and kt, with the research quality control. Station ids in the list are IEM ids (3 characters for
    most US stations); METAR ids add a leading K."""
    import datetime as dt
    ids = [('K' + s['id']) if len(s['id']) == 3 else s['id'] for s in stations]
    pos = {k: i for i, k in enumerate(ids)}
    t0 = T.replace(tzinfo=dt.timezone.utc).timestamp()
    best, dumb = {}, 0
    for a in range(0, len(ids), 60):
        if dumb >= 2: break                        # two in a row without an answer: it is down, and the second source has them all
        q = (f'https://aviationweather.gov/api/data/metar?ids={",".join(ids[a:a + 60])}'
             f'&date={(T + dt.timedelta(minutes=max_min)):%Y-%m-%dT%H:%M:00Z}&hours=1&format=json')
        try:
            reps = json.loads(http(q, tries=3, timeout=30)); dumb = 0
        except Exception as e:                     # not a fault of our own; one failed request costs its 60 stations, not the hour (the caller checks the count)
            if outside.ours(e): raise
            dumb += 1; print('observations: request failed,', str(e)[-80:], flush=True)
            continue
        for r in reps:
            off = abs(r['obsTime'] - t0)
            i = pos.get(r.get('icaoId'))
            if i is None or off > max_min * 60:
                continue
            rank = (r.get('metarType') != 'METAR', off)
            if i not in best or rank < best[i][0]:
                best[i] = (rank, r)
    if dumb >= 2 or len(best) < len(ids) // 2:      # the service is down: the same reports from the Weather Service's own server (metars.raw)
        import metars
        try:
            n = len(best); num = lambda x: float(x) if x != '' else None
            for r in metars.raw([T], now=T + dt.timedelta(minutes=45)):
                i = pos.get(r['station_id']); t = dt.datetime.fromisoformat(r['observation_time'][:19]); off = abs(t.replace(tzinfo=dt.timezone.utc).timestamp() - t0); rank = (r['metar_type'] != 'METAR', off)
                if i is not None and off <= max_min * 60 and (i not in best or rank < best[i][0]): best[i] = (rank, {'temp': num(r['temp_c']), 'dewp': num(r['dewpoint_c']), 'wspd': num(r['wind_speed_kt'])})
            print(f'::warning::observations: {n} stations from aviationweather.gov, {len(best)} with the second source', flush=True)
        except Exception as e:
            if outside.ours(e): raise
            print('observations: second source failed,', str(e)[-80:], flush=True)
    out = {v: np.full(len(stations), np.nan, np.float32) for v in VARS}
    for i, (_, r) in best.items():
        tc, dc, ws = (np.nan if r.get(k) is None else float(r[k]) for k in ('temp', 'dewp', 'wspd'))
        tf, df = tc * 1.8 + 32, dc * 1.8 + 32
        out['temp'][i] = tf if -60 <= tf <= 130 else np.nan
        out['dpt'][i] = df if -60 <= df <= 90 and not df > tf + 1 else np.nan
        out['wind'][i] = ws if 0 <= ws <= 100 else np.nan
    return out
