"""ECMWF IFS forecasts at the stations of section 5, to test ECMWF as an extra predictor of our correction (RESEARCH.md section 9).

Source: ECMWF open data (0.25 degree, free), the copy on Google Cloud (ecmwf-open-data; the AWS copy refuses requests at this rate with
HTTP 503). That copy holds the 00 and 12 UTC runs only. They appear about 8.6 hours after their start (AWS times checked on 2025-01-15), so for
an issue time T the run used is the newest 00 or 12 UTC run started at least 9 hours before T: 9 hours before at 09 and 21 UTC, 15 hours
before at 03 and 15 UTC. Steps are 3-hourly; hourly values for T to T+12h are linear in time between them. Only the four fields needed are fetched,
by byte range from the index of each file. Nearest grid point to each station: 2 m temperature and dew point (deg F), 10 m wind speed (kt).

    python3 fetch_ecmwf.py dev|A|C|...
Writes $WW_DATA/temps/ec_YYYYmmddHH.npz (temp, dpt, wind; shape 13 x stations).
"""
import sys, os, json, datetime as dt, multiprocessing as mp
import numpy as np, pygrib
import fetch_temps as FT

OUT = FT.OUT
BUCKET = 'https://storage.googleapis.com/ecmwf-open-data'
LAG = 9
PARAMS = ('2t', '2d', '10u', '10v')


def fields(R, step):
    """the four fields of run R at one step, as arrays at the stations"""
    s = 'oper'
    url = f'{BUCKET}/{R:%Y%m%d}/{R:%H}z/ifs/0p25/{s}/{R:%Y%m%d%H}0000-{step}h-{s}-fc'
    idx = [json.loads(l) for l in FT.http(url + '.index', tries=10).decode().splitlines()]
    out = {}
    for p in PARAMS:
        e = next(x for x in idx if x['param'] == p and x['levtype'] == 'sfc')
        g = pygrib.fromstring(FT.http(url + '.grib2', (e['_offset'], e['_offset'] + e['_length'] - 1), tries=10))
        out[p] = g.values.ravel()[nearest_idx(g)]
    return out


IDX = None
def nearest_idx(g):
    global IDX
    if IDX is None:
        st = json.load(open(f'{OUT}/stations.json'))
        IDX = FT.nearest(g, [s['lat'] for s in st], [s['lon'] for s in st])
    return IDX


def issue_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/ec_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        R = T - dt.timedelta(hours=LAG); R = R.replace(hour=R.hour // 12 * 12)
        off = round((T - R).total_seconds() / 3600)
        STEPS = list(range(off - off % 3, off + 13 + 2, 3))[:6] if off % 3 else list(range(off, off + 13, 3))
        f = {s: fields(R, s) for s in STEPS}
        res = {}
        for name, fun in (('temp', lambda v: (v['2t'] - 273.15) * 1.8 + 32), ('dpt', lambda v: (v['2d'] - 273.15) * 1.8 + 32),
                          ('wind', lambda v: np.hypot(v['10u'], v['10v']) * 1.943844)):
            a = np.array([fun(f[s]) for s in STEPS], np.float32)           # 3-hourly, T to T+12h
            res[name] = np.array([[np.interp(off + L, STEPS, a[:, j]) for j in range(a.shape[1])] for L in FT.LEADS], np.float32)
        np.savez_compressed(fn, **res)
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:100]}'


if __name__ == '__main__':
    jobs = [(d, h) for d in FT.dates(sys.argv[1]) for h in FT.ISSUES]
    n = bad = 0
    with mp.Pool(4) as p:
        for s in p.imap_unordered(issue_job, jobs):
            n += 1; bad += s.startswith('FAIL')
            if s.startswith('FAIL') or n % 12 == 0:
                print(n, s, flush=True)
    print('DONE ecmwf', n, 'failed', bad, flush=True)
