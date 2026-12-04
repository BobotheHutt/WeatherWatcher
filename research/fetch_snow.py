"""Snow data for the snow-cover test (RESEARCH.md section 7).

Observed snow: NOAA NOHRSC SNODAS daily analysis (NSIDC G02158, masked US grid, 30 arc-second, valid 06 UTC), snow depth (product 1036, mm)
at each station of section 5. For an issue time T the analysis used is the latest one valid at or before T (the same day's for T >= 06 UTC,
otherwise the previous day's); in real time SNODAS appears some hours after its valid time, so this is slightly optimistic.
Model snow and cloud: from the HRRR run started at T-1h (as in section 5): snow cover (SNOWC, percent) and snow depth (SNOD, m) at T, and total
cloud cover (TCDC, percent) at T to T+12h, at the grid point nearest each station.

    python3 fetch_snow.py dev|A
Writes $WW_DATA/temps/snow_YYYYmmddHH.npz.
"""
import sys, os, io, gzip, tarfile, datetime as dt, multiprocessing as mp
import numpy as np
import fetch_temps as FT

OUT = FT.OUT
SNODAS = 'https://noaadata.apps.nsidc.org/NOAA/G02158/masked'
NCOL, NROW, X0, Y0, RES = 6935, 3351, -124.733333333328, 52.8749999999979, 0.008333333333333
MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def snodas_depth(day, lat, lon):
    """snow depth (mm) at the points from the SNODAS analysis valid at 06 UTC on day; NaN outside the grid or missing"""
    fn = f'{OUT}/snodas_{day:%Y%m%d}.npy'
    if os.path.exists(fn):
        return np.load(fn)
    raw = FT.http(f'{SNODAS}/{day:%Y}/{day:%m}_{MON[day.month - 1]}/SNODAS_{day:%Y%m%d}.tar', timeout=300)
    with tarfile.open(fileobj=io.BytesIO(raw)) as t:
        m = next(x for x in t.getmembers() if '11036' in x.name and x.name.endswith('.dat.gz'))
        a = np.frombuffer(gzip.decompress(t.extractfile(m).read()), '>i2').reshape(NROW, NCOL)
    c = np.floor((np.asarray(lon) - X0) / RES).astype(int); r = np.floor((Y0 - np.asarray(lat)) / RES).astype(int)
    ok = (c >= 0) & (c < NCOL) & (r >= 0) & (r < NROW)
    v = np.full(len(c), np.nan, np.float32)
    v[ok] = a[r[ok], c[ok]]
    v[v < 0] = np.nan
    np.save(fn, v)
    return v


def issue_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/snow_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        hi = T - dt.timedelta(hours=FT.HLAG)
        tc = []
        for L in FT.LEADS:
            url = f'{FT.HRRR}/hrrr.{hi:%Y%m%d}/conus/hrrr.t{hi:%H}z.wrfsfcf{FT.HLAG + L:02d}.grib2'
            names = [':TCDC:entire atmosphere:'] + ([':SNOWC:surface:', ':SNOD:surface:'] if L == 0 else [])
            gs = FT.field(url, names)
            tc.append(gs[0].values.ravel()[FT.S_H])
            if L == 0:
                snowc, snod = gs[1].values.ravel()[FT.S_H], gs[2].values.ravel()[FT.S_H]
        sday = T.date() if hr >= 6 else T.date() - dt.timedelta(days=1)
        np.savez_compressed(fn, obs_depth=snodas_depth(sday, LAT, LON), hrrr_snowc=np.float32(snowc), hrrr_snod=np.float32(snod),
                            tcdc=np.array(tc, np.float32))
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:100]}'


LAT = LON = None
if __name__ == '__main__':
    import json
    st = json.load(open(f'{OUT}/stations.json'))
    LAT, LON = [s['lat'] for s in st], [s['lon'] for s in st]
    gh = FT.field(f'{FT.HRRR}/hrrr.20251115/conus/hrrr.t19z.wrfsfcf02.grib2', [':TMP:2 m above ground'])[0]
    FT.S_H = FT.nearest(gh, LAT, LON)
    days = FT.dates(sys.argv[1])
    for d in sorted(set(days) | {d - dt.timedelta(days=1) for d in days}):   # SNODAS first, one at a time (about 22 MB each)
        snodas_depth(d, LAT, LON)
        print('snodas', d, flush=True)
    jobs = [(d, h) for d in days for h in FT.ISSUES]
    n = bad = 0
    with mp.Pool(6) as p:
        for s in p.imap_unordered(issue_job, jobs):
            n += 1; bad += s.startswith('FAIL')
            if s.startswith('FAIL') or n % 24 == 0:
                print(n, s, flush=True)
    print('DONE snow', n, 'failed', bad, flush=True)
