"""HRRR at the stations for premise test P3 (RESEARCH.md section 16): for each hour H of the dates in premise_precip.py, the run started at
H-1, forecast hour 1 (valid at H; on AWS about 55 minutes after the run starts, so available live at H). Fields at the nearest grid point:
precipitation rate (mm/h), categorical snow, rain, freezing rain and ice pellets, total cloud cover, composite reflectivity, 2 m temperature.
Byte ranges from the .idx files, so only these messages are downloaded.
    python3 premise_hrrr.py [DATES]   ->  $WW_DATA/premise/hrrr/YYYYmmdd.npz
"""
import os, sys, json, datetime as dt, concurrent.futures as cf
import numpy as np, pygrib
from scipy.spatial import cKDTree
import premise_precip as PP

HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
WANT = {'prate': 'PRATE:surface', 'csnow': 'CSNOW:surface', 'crain': 'CRAIN:surface', 'cfrzr': 'CFRZR:surface', 'cicep': 'CICEP:surface',
        'tcdc': 'TCDC:entire atmosphere', 'refc': 'REFC:entire atmosphere', 't2m': 'TMP:2 m above ground'}
os.makedirs(PP.D + '/hrrr', exist_ok=True)
_tree = None


def ranges(idx):
    lines = [l.split(':') for l in idx.decode().strip().split('\n')]
    out = {}
    for i, l in enumerate(lines):
        tag = f'{l[3]}:{l[4]}'
        for k, w in WANT.items():
            if tag == w and k not in out and (k not in ('prate', 'csnow', 'crain', 'cfrzr', 'cicep') or 'ave' not in ':'.join(l[5:])):
                end = int(lines[i + 1][1]) - 1 if i + 1 < len(lines) else ''
                out[k] = (int(l[1]), end)
    return out


def get(url, rng):
    import urllib.request
    for t in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={'Range': f'bytes={rng[0]}-{rng[1]}'}), timeout=120).read()
        except Exception:
            if t == 3:
                raise


def one(args):
    day, h, iy = args
    v = dt.datetime.strptime(day, '%Y%m%d') + dt.timedelta(hours=h)
    r = v - dt.timedelta(hours=1)
    url = f'{HRRR}/hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf01.grib2'
    try:
        rg = ranges(PP.http(url + '.idx'))
    except Exception:
        return h, None
    res = {}
    for k, rr in rg.items():
        g = pygrib.fromstring(get(url, rr))
        res[k] = np.asarray(g.values, np.float32).ravel()[iy]
    return h, res


def main():
    global _tree
    ids, S, _ = PP.load_st()
    days = sys.argv[1:] or PP.DATES
    # the HRRR grid's points, from one TMP message
    r = dt.datetime(2026, 1, 11, 0)
    url = f'{HRRR}/hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf01.grib2'
    g = pygrib.fromstring(get(url, ranges(PP.http(url + '.idx'))['t2m']))
    la, lo = g.latlons()
    def xyz(lat, lon):
        lat, lon = np.radians(lat), np.radians(lon)
        return np.column_stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    tree = cKDTree(xyz(la.ravel(), lo.ravel()))
    _, iy = tree.query(xyz(np.array([S[s]['lat'] for s in ids]), np.array([S[s]['lon'] for s in ids])))
    for day in days:
        fn = f'{PP.D}/hrrr/{day}.npz'
        if os.path.exists(fn):
            continue
        out = {k: np.full((24, len(ids)), np.nan, np.float32) for k in WANT}
        with cf.ThreadPoolExecutor(6) as ex:
            for h, res in ex.map(one, [(day, h, iy) for h in range(24)]):
                for k, v in (res or {}).items():
                    out[k][h] = v
        np.savez_compressed(fn, ids=np.array(ids), **out)
        print('hrrr', day, flush=True)


if __name__ == '__main__':
    main()
