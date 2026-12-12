"""Data for the temperature-error test (RESEARCH.md section 5).

Stations: ASOS in the 48 contiguous states and DC (Iowa Environmental Mesonet network lists), hourly 2 m temperature from routine
METARs (the report nearest each whole hour, within 15 minutes).
Models, for each issue time T (03, 09, 15, 21 UTC):
  HRRR, run started at T-1h (optimistic: its later hours reach the bucket up to about 15 minutes after T); 2 m temperature at each
       station for T to T+12h, and 10 m wind on a 0.25 degree grid at T, T+3h, ... T+12h (for tracing where the air comes from)
  NBM  (National Blend of Models, NOAA's calibrated blend that NWS forecasts start from), run started at T-2h (the freshest complete
       run at T: runs arrive 70 to 90 minutes after they start); 2 m temperature at each station for T to T+12h
Model values are taken at the grid point nearest each station. Only the needed GRIB messages are downloaded (HTTP range requests).

    python3 fetch_temps.py stations | obs | models dev|A
Writes $WW_DATA/temps/: stations.json, obs_YYYYMM.npz, YYYYmmddHH.npz (one per issue time)
"""
import sys, os, io, csv, json, time, datetime as dt, urllib.request, urllib.error, multiprocessing as mp
import numpy as np, pygrib
from scipy.spatial import cKDTree

DATA = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
OUT = f'{DATA}/temps'
IEM = 'https://mesonet.agron.iastate.edu'
HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
NBM = 'https://noaa-nbm-grib2-pds.s3.amazonaws.com'
STATES = ('AL AZ AR CA CO CT DE DC FL GA ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD '
          'TN TX UT VT VA WA WV WI WY').split()
ISSUES, LEADS = (3, 9, 15, 21), tuple(range(0, 13))
WIND_LEADS = (0, 3, 6, 9, 12)
HLAG, NLAG = 1, 2
YEAR = int(os.environ.get('WW_YEAR', 2025))   # observations: the year to download (2024 for the second-year check)
DAYS = (14, 17) if YEAR == 2024 else (7, 25)  # 2024: only the days around the 15th are needed
WLAT = 55 - np.arange(141) * 0.25          # wind grid, north to south
WLON = -130 + np.arange(281) * 0.25


def http(url, rng=None, tries=6, timeout=180):
    for k in range(tries):
        try:
            if url.startswith(IEM):
                time.sleep(float(os.environ.get('WW_IEM_PAUSE', 1.0)))              # one request at a time with a pause: the IEM archive rate-limits (HTTP 429)
            req = urllib.request.Request(url, headers={'Range': f'bytes={rng[0]}-{rng[1]}', 'User-Agent': 'weatherwatcher-research'} if rng
                                         else {'User-Agent': 'weatherwatcher-research'})
            return urllib.request.urlopen(req, timeout=timeout).read()
        except Exception as e:
            if k == tries - 1:
                raise RuntimeError(f'{url[:80]}: {e}')
            time.sleep(30 * (k + 1) if isinstance(e, urllib.error.HTTPError) and e.code == 429 else 2 * (k + 1))


def dates(which):
    if which == 'B':            # second-year check: the 15th of each month in 2024, scored only (models trained on 2025)
        return [dt.date(2024, m, 15) for m in range(1, 13)]
    if which == 'C':            # NBM version 5 (operational from late April 2026): the 15th of May to November 2026, scored only
        return [dt.date(2026, m, 15) for m in range(5, 12)]
    if which == 'devC':         # NBM version 5 era training days: the 8th and 22nd of May to November 2026
        return [dt.date(2026, m, d) for m in range(5, 12) for d in (8, 22)]
    if which == 'dev2C':        # extra NBM version 5 era training days, at least 4 days from the held-out 15th (days 1 to 3 learned correction)
        return [dt.date(2026, m, d) for m in range(5, 12) for d in (11, 19)]
    if which == 'dev2':         # extra training days, at least 4 days from the held-out 15th
        return [dt.date(2025, m, d) for m in range(1, 13) for d in (11, 19)]
    return [dt.date(2025, m, d) for m in range(1, 13) for d in ((8, 22) if which == 'dev' else (15,))]


# ---- stations and observations ------------------------------------------------------------------------------
def stations():
    out = []
    for s in STATES:
        for f in json.loads(http(f'{IEM}/geojson/network/{s}_ASOS.geojson'))['features']:
            p = f['properties']; lon, lat = f['geometry']['coordinates'][:2]
            if not (20 < lat < 55 and -130 < lon < -60):
                continue
            if (p.get('archive_begin') or '9999') > '2025-01-01' or (p.get('archive_end') and p['archive_end'] < '2026-01-01'):
                continue
            out.append({'id': p['sid'], 'lat': lat, 'lon': lon, 'elev': p.get('elevation'), 'state': s})
    json.dump(out, open(f'{OUT}/stations.json', 'w'))
    print('stations', len(out))


def obs_month(m):
    """hourly temperature (deg F) for days 8 to 24 of month m, all stations; NaN where missing"""
    st = json.load(open(f'{OUT}/stations.json')); idx = {s['id']: i for i, s in enumerate(st)}
    t0 = dt.datetime(YEAR, m, 8)
    hours = [t0 + dt.timedelta(hours=h) for h in range(17 * 24)]
    T = np.full((len(hours), len(st)), np.nan, np.float32); best = np.full(T.shape, 99.0, np.float32)
    for s in STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        txt = http(f'{IEM}/cgi-bin/request/asos.py?{q}&data=tmpf&year1={YEAR}&month1={m}&day1={DAYS[0]}&year2={YEAR}&month2={m}&day2={DAYS[1]}'
                   f'&tz=Etc/UTC&format=onlycomma&report_type=3&missing=empty').decode()
        for r in csv.DictReader(io.StringIO(txt)):
            if not r.get('tmpf'):
                continue
            v = float(r['tmpf'])
            if not -60 <= v <= 130:
                continue
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
            h = round((t - t0).total_seconds() / 3600)
            off = abs((t - t0).total_seconds() / 60 - 60 * h)
            if 0 <= h < len(hours) and off <= 15 and off < best[h, idx[r['station']]]:
                T[h, idx[r['station']]] = v; best[h, idx[r['station']]] = off
    np.savez_compressed(f'{OUT}/obs_{YEAR}{m:02d}.npz', t0=str(t0), temp=T)
    return m, int(np.isfinite(T).sum())


# ---- models ---------------------------------------------------------------------------------------------------
def field(url, names):
    """the GRIB messages whose idx line contains each of names, decoded"""
    idx = http(url + '.idx').decode().splitlines()
    out = []
    for nm in names:
        k = next(i for i, l in enumerate(idx) if nm in l)
        a = int(idx[k].split(':')[1]); b = int(idx[k + 1].split(':')[1]) - 1 if k + 1 < len(idx) else ''    # the last message runs to the end of the file
        out.append(pygrib.fromstring(http(url, (a, b))))
    return out


def xyz(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)


TREES = {}
def nearest(g, lat, lon):
    """flat indices of the grid points of g nearest to the given points (one KD-tree per grid shape)"""
    key = g.values.shape
    if key not in TREES:
        la, lo = g.latlons()
        TREES[key] = cKDTree(xyz(la.ravel(), np.where(lo.ravel() > 180, lo.ravel() - 360, lo.ravel())))
    return TREES[key].query(xyz(np.asarray(lat), np.asarray(lon)))[1]


def issue_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        hi, ni = T - dt.timedelta(hours=HLAG), T - dt.timedelta(hours=NLAG)
        ht, nt, u, v = [], [], [], []
        for L in LEADS:
            url = f'{HRRR}/hrrr.{hi:%Y%m%d}/conus/hrrr.t{hi:%H}z.wrfsfcf{HLAG + L:02d}.grib2'
            names = [':TMP:2 m above ground'] + ([':UGRD:10 m above ground', ':VGRD:10 m above ground'] if L in WIND_LEADS else [])
            gs = field(url, names)
            ht.append(gs[0].values.ravel()[S_H])
            if L in WIND_LEADS:
                u.append(gs[1].values.ravel()[W_H].reshape(len(WLAT), len(WLON)))
                v.append(gs[2].values.ravel()[W_H].reshape(len(WLAT), len(WLON)))
            g = field(f'{NBM}/blend.{ni:%Y%m%d}/{ni:%H}/core/blend.t{ni:%H}z.core.f{NLAG + L:03d}.co.grib2', [':TMP:2 m above ground:'])[0]
            nt.append(g.values.ravel()[S_N])
        k2f = lambda a: (np.array(a, np.float32) - 273.15) * 1.8 + 32
        np.savez_compressed(fn, hrrr=k2f(ht), nbm=k2f(nt), u=np.array(u, np.float32), v=np.array(v, np.float32))
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:80]}'


S_H = S_N = W_H = None
if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    what = sys.argv[1]
    if what == 'stations':
        stations()
    elif what == 'obs':
        for m in (range(5, 12) if YEAR == 2026 else range(1, 13)):                # sequential: the IEM archive allows few concurrent requests
            if os.path.exists(f'{OUT}/obs_{YEAR}{m:02d}.npz'):
                continue
            print('obs month', *obs_month(m), flush=True)
    elif what == 'models':
        st = json.load(open(f'{OUT}/stations.json'))
        lat, lon = [s['lat'] for s in st], [s['lon'] for s in st]
        gh = field(f'{HRRR}/hrrr.20251115/conus/hrrr.t19z.wrfsfcf02.grib2', [':TMP:2 m above ground'])[0]
        gn = field(f'{NBM}/blend.20251115/17/core/blend.t17z.core.f002.co.grib2', [':TMP:2 m above ground:'])[0]
        S_H, S_N = nearest(gh, lat, lon), nearest(gn, lat, lon)
        WL, WO = np.meshgrid(WLAT, WLON, indexing='ij')
        W_H = nearest(gh, WL.ravel(), WO.ravel())
        jobs = [(d, h) for d in dates(sys.argv[2]) for h in ISSUES]
        n = bad = 0
        with mp.Pool(6) as p:
            for st_ in p.imap_unordered(issue_job, jobs):
                n += 1; bad += st_.startswith('FAIL')
                if st_.startswith('FAIL') or n % 20 == 0:
                    print(n, st_, flush=True)
        print('DONE models', n, 'failed', bad, flush=True)
