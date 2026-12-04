"""Data for the model-displacement test (RESEARCH.md section 4): HRRR composite reflectivity and the matching MRMS frames.

For each date and issue time T (03, 09, 15, 21 UTC) the forecast that would have been available at T is the HRRR run started
at T-2h (its 2-hour field is "the model's now"; its 3- to 14-hour fields are leads of 1 to 12 hours). HRRR files reach the bucket
about 55 minutes after the run starts and the 14-hour field shortly after, so a run started at T-2h is safely complete by T.

Only the REFC field (the first message of each wrfsfc file, about 0.4 MB) is downloaded with an HTTP range request. Both HRRR and
MRMS are put on the 0.04 degree grid used in the radar work (875 x 1750, 55N to 20N, 130W to 60W) as a 4 x 4 block maximum of
a 0.01 degree grid, so the two products are compared on the same footing.

    python3 fetch_hrrr.py dev|A
Writes $WW_DATA/hrrr/YYYYmmddHH_fFF.npy (uint8 dBZ, 255 = outside the HRRR domain) and $WW_DATA/mrms/YYYYmmddHHMM_4.npy.
"""
import sys, os, re, gzip, urllib.request, urllib.parse, datetime as dt, multiprocessing as mp, xml.etree.ElementTree as ET
import numpy as np, pygrib, pyproj

DATA = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
HR, MR = f'{DATA}/hrrr', f'{DATA}/mrms'
HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
MRMS = 'https://noaa-mrms-pds.s3.amazonaws.com'
PFX = 'CONUS/MergedReflectivityQCComposite_00.50/'
NS = {'s': 'http://s3.amazonaws.com/doc/2006-03-01/'}
ISSUES = (3, 9, 15, 21)          # UTC hours
LAG = int(os.environ.get('WW_LAG', 2))   # hours between the HRRR run start and the issue time (WW_LAG=1: the fresher run)
LEADS = range(0, 13)             # hours after the issue time (0 = the model's "now")
OUTSIDE = 255


def http(url, rng=None, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={'Range': f'bytes={rng[0]}-{rng[1]}'} if rng else {})
            return urllib.request.urlopen(req, timeout=120).read()
        except Exception:
            if k == tries - 1:
                raise


_maps = None
def target_maps(g):
    """index of the HRRR point nearest to each 0.01 degree cell; -1 outside the HRRR grid"""
    global _maps
    if _maps is None:
        p = pyproj.Proj(g.projparams)
        lat0, lon0 = g.latlons()[0][0, 0], g.latlons()[1][0, 0]
        x0, y0 = p(lon0, lat0)
        lat = 55 - (np.arange(3500) + 0.5) * 0.01
        lon = -130 + (np.arange(7000) + 0.5) * 0.01
        LON, LAT = np.meshgrid(lon, lat)
        x, y = p(LON, LAT)
        i = np.rint((x - x0) / 3000).astype(np.int32)
        j = np.rint((y - y0) / 3000).astype(np.int32)    # rows go north with j (jScansPositively = 1)
        ny, nx = g.values.shape
        ok = (i >= 0) & (i < nx) & (j >= 0) & (j < ny)
        _maps = (np.where(ok, j, 0), np.where(ok, i, 0), ok)
    return _maps


def pool4(v):
    return v.reshape(875, 4, 1750, 4).max(axis=(1, 3))


def hrrr_job(args):
    init, fh = args
    fn = f'{HR}/{init:%Y%m%d%H}_f{fh:02d}.npy'
    if os.path.exists(fn):
        return 'cached'
    url = f'{HRRR}/hrrr.{init:%Y%m%d}/conus/hrrr.t{init:%H}z.wrfsfcf{fh:02d}.grib2'
    try:
        idx = http(url + '.idx').decode().splitlines()
        if 'REFC' not in idx[0]:
            return 'FAIL REFC is not the first field'
        end = int(idx[1].split(':')[1]) - 1
        g = pygrib.fromstring(http(url, (0, end)))
        jj, ii, ok = target_maps(g)
        v = np.clip(np.ma.filled(g.values, 0), 0, 95)[jj, ii]
        z = pool4(np.rint(v)).astype(np.uint8)
        z[~pool4(ok)] = OUTSIDE
        np.save(fn, z)
        return 'ok'
    except Exception as e:
        return 'FAIL ' + str(e)[:80]


def list_day(d):
    keys, tok = [], None
    while True:
        u = f'{MRMS}/?list-type=2&prefix={PFX}{d:%Y%m%d}/&max-keys=1000' + (f'&continuation-token={urllib.parse.quote(tok)}' if tok else '')
        r = ET.fromstring(http(u))
        keys += [c.find('s:Key', NS).text for c in r.findall('s:Contents', NS)]
        t = r.find('s:NextContinuationToken', NS)
        if t is None:
            return keys
        tok = t.text


def ktime(k):
    m = re.search(r'_(\d{8})-(\d{6})\.grib2', k)
    return dt.datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S')


def mrms_job(args):
    key, mark = args
    fn = f'{MR}/{mark:%Y%m%d%H%M}_4.npy'
    if os.path.exists(fn):
        return 'cached'
    try:
        g = pygrib.fromstring(gzip.decompress(http(f'{MRMS}/{key}')))
        v = np.clip(np.ma.filled(g.values, 0).astype(np.float32), 0, 95)
        np.save(fn, np.rint(pool4(v)).astype(np.uint8))
        return 'ok'
    except Exception as e:
        return 'FAIL ' + str(e)[:80]


def dates(which):
    return [dt.date(2025, m, d) for m in range(1, 13) for d in ((8, 22) if which == 'dev' else (15,))]


def marks_for(day):
    """MRMS times needed: each issue time and each whole hour after it, plus 10 minutes before (for radar extrapolation)"""
    out = set()
    for h in ISSUES:
        T = dt.datetime(day.year, day.month, day.day, h)
        out.add(T - dt.timedelta(minutes=10))
        out.update(T + dt.timedelta(hours=L) for L in LEADS)
    return sorted(out)


if __name__ == '__main__':
    which = sys.argv[1] if len(sys.argv) > 1 else 'dev'
    os.makedirs(HR, exist_ok=True); os.makedirs(MR, exist_ok=True)
    hjobs, mjobs, listed = [], [], {}
    for day in dates(which):
        for h in ISSUES:
            init = dt.datetime(day.year, day.month, day.day, h) - dt.timedelta(hours=LAG)
            hjobs += [(init, LAG + L) for L in LEADS]
        for mark in marks_for(day):
            d = mark.date()
            if d not in listed:
                listed[d] = [(ktime(k), k) for k in list_day(d)]
            kt = listed[d]
            if not kt:
                continue
            best = min(kt, key=lambda z: abs((z[0] - mark).total_seconds()))
            if abs((best[0] - mark).total_seconds()) <= 150:
                mjobs.append((best[1], mark))
        print(day, 'listed', flush=True)
    target_maps(pygrib.fromstring(http(f'{HRRR}/hrrr.20250108/conus/hrrr.t19z.wrfsfcf02.grib2', (0, 373437))))
    print('HRRR fields', len(hjobs), ' MRMS frames', len(mjobs), flush=True)
    for name, fn, jobs in (('hrrr', hrrr_job, hjobs), ('mrms', mrms_job, mjobs)):
        n = bad = 0
        with mp.Pool(6) as p:
            for st in p.imap_unordered(fn, jobs, chunksize=2):
                n += 1; bad += st.startswith('FAIL')
                if st.startswith('FAIL') or n % 200 == 0:
                    print(name, n, st, flush=True)
        print('DONE', name, n, 'failed', bad, flush=True)
