"""The National Weather Service's official forecast (NDFD, the gridded forecast behind weather.gov) at the stations of section 5, for scoring
next to the NBM and our corrections (RESEARCH.md section 9).

Source: the NDFD archive on AWS (noaa-ndfd-pds, WMO files for the contiguous US, 2.5 km grid, hourly values to 72 hours, reissued about twice an
hour). For an issue time T the file used is the latest one whose name time is at least 10 minutes before T (the file appears a few minutes after
the time in its name), so it is the official forecast a visitor could have seen at T. Values at T+1 to T+12 hours at the grid point nearest each
station: temperature and dew point (deg F), wind speed (kt).

    python3 fetch_ndfd.py A|C|...
Writes $WW_DATA/temps/ndfd_YYYYmmddHH.npz (temp, td, wspd; shape 13 x stations, NaN at lead 0 and where missing).
"""
import sys, os, re, json, datetime as dt, tempfile, multiprocessing as mp
import numpy as np, pygrib
import fetch_temps as FT

OUT = FT.OUT
BUCKET = 'https://noaa-ndfd-pds.s3.amazonaws.com'
VARS = {'temp': 'YEUZ98', 'td': 'YFUZ98', 'wspd': 'YCUZ98'}
TMP = os.environ.get('WW_TMP', tempfile.gettempdir())


def keys(var, day):
    """(time in the file name, key) of the contiguous-US files for one variable and day"""
    out, tok = [], ''
    while True:
        x = FT.http(f'{BUCKET}/?list-type=2&prefix=wmo/{var}/{day:%Y/%m/%d}/&max-keys=1000{tok}').decode()
        for k in re.findall(r'<Key>([^<]*)</Key>', x):
            m = re.search(VARS[var] + r'_KWBN_(\d{12})$', k)
            if m:
                out.append((dt.datetime.strptime(m.group(1), '%Y%m%d%H%M'), k))
        t = re.search(r'<NextContinuationToken>([^<]*)<', x)
        if not t:
            return sorted(out)
        import urllib.parse
        tok = '&continuation-token=' + urllib.parse.quote(t.group(1))


def issue_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/ndfd_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        res = {}
        for var in VARS:
            ks = [k for k in keys(var, T.date()) + (keys(var, T.date() - dt.timedelta(days=1)) if hr < 2 else []) if k[0] <= T - dt.timedelta(minutes=10)]
            a = np.full((len(FT.LEADS), len(IDX)), np.nan, np.float32)
            if ks:
                tmp = os.path.join(TMP, f'ndfd_{os.getpid()}.grb')
                open(tmp, 'wb').write(FT.http(f'{BUCKET}/{max(ks)[1]}', timeout=600))
                for m in pygrib.open(tmp):
                    L = round((m.validDate - T).total_seconds() / 3600)
                    if 1 <= L <= 12 and m.values.size == NPTS:      # same grid as the one the station indices came from
                        v = np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 9000), np.nan).ravel()[IDX]   # points outside the forecast area carry 9999
                        a[L] = (v - 273.15) * 1.8 + 32 if var in ('temp', 'td') else v * 1.943844
                os.remove(tmp)
            res[var] = a
        np.savez_compressed(fn, **res)
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:100]}'


IDX = NPTS = None
if __name__ == '__main__':
    st = json.load(open(f'{OUT}/stations.json'))
    k = keys('temp', dt.date(2025, 1, 15))[0][1]
    tmp = os.path.join(TMP, 'ndfd_grid.grb'); open(tmp, 'wb').write(FT.http(f'{BUCKET}/{k}', timeout=600))
    g = pygrib.open(tmp).message(1); NPTS = g.values.size
    IDX = FT.nearest(g, [s['lat'] for s in st], [s['lon'] for s in st]); os.remove(tmp)
    jobs = [(d, h) for d in FT.dates(sys.argv[1]) for h in FT.ISSUES]
    n = bad = 0
    with mp.Pool(3) as p:                       # files are about 45 MB each
        for s in p.imap_unordered(issue_job, jobs):
            n += 1; bad += s.startswith('FAIL')
            if s.startswith('FAIL') or n % 12 == 0:
                print(n, s, flush=True)
    print('DONE ndfd', n, 'failed', bad, flush=True)
