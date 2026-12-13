"""Data for the freezing rain and sleet test (RESEARCH.md section 22).

Dates: the 47 dates of the precipitation tests (premise_precip.py and the held-out 15th), plus the 40 days since 2023-01 with the most
"Ice Storm" events in NOAA's Storm Events database (NCEI), which are rare otherwise. The split is fixed here, before any model is fitted:
  - consecutive new ice dates (at most 2 days apart) form one storm; storms in date order, every third (index 2, 5, 8, ...) is held out, and so is a storm that includes a 15th;
  - every 15th of a month is held out (as in the other tests); the other existing dates are development dates.
Fetched per date:
  metar D   all METARs (premise_precip.metar, one request at a time; the existing dates already have them)
  hrrr D    for each hour H, the HRRR run started at H-1, forecast hour 1, at each station's nearest grid point: the fields of
            premise_hrrr.py plus the temperature profile (surface, 1000, 925, 850 and 700 mb), the 2 m dew point, the percent of frozen
            precipitation, the freezing rain amount of the hour, the heights of the lowest (0 C isotherm) and highest freezing levels,
            and the surface pressure
    python3 fzra_data.py select            -> $WW_DATA/fzra/dates.json
    python3 fzra_data.py fetch [DATES]     -> $WW_DATA/fzra/hrrr/D.npz
    python3 fzra_data.py metar [DATES]     -> $WW_DATA/premise/metar/D.csv.gz
"""
import os, sys, csv, gzip, glob, json, collections, datetime as dt, concurrent.futures as cf
import numpy as np
import premise_precip as PP
import premise_hrrr as PH

D = os.path.join(os.path.dirname(PP.D), 'fzra')
os.makedirs(D + '/hrrr', exist_ok=True)
WANT = dict(PH.WANT, tsfc='TMP:surface', d2m='DPT:2 m above ground', t1000='TMP:1000 mb', t925='TMP:925 mb', t850='TMP:850 mb',
            t700='TMP:700 mb', cpofp='CPOFP:surface', frzr='FRZR:surface', hgt0c='HGT:0C isotherm',
            hgtfrz='HGT:highest tropospheric freezing level', psfc='PRES:surface')


def select():
    c = collections.Counter()
    for f in glob.glob(D + '/StormEvents_details-*.csv.gz'):
        for r in csv.DictReader(gzip.open(f, 'rt', errors='replace')):
            if r['EVENT_TYPE'] == 'Ice Storm':
                c[r['BEGIN_YEARMONTH'] + r['BEGIN_DAY'].zfill(2)] += 1
    old = sorted(set(PP.DATES) | set(open(os.path.join(PP.D, 'dates_all.txt')).read().split()))
    new = sorted([d for d, n in sorted(c.items(), key=lambda t: (-t[1], t[0])) if d >= '20230101' and d not in old][:40])
    storms, cur = [], []
    for d in new:
        t = dt.datetime.strptime(d, '%Y%m%d')
        if cur and (t - dt.datetime.strptime(cur[-1], '%Y%m%d')).days > 2:
            storms.append(cur); cur = []
        cur.append(d)
    storms.append(cur)
    # a storm with a 15th in it is held out whole, so that no storm is split between development and held-out dates
    held = {d for i, s in enumerate(storms) if i % 3 == 2 or any(x[6:8] == '15' for x in s) for d in s} | {d for d in old if d[6:8] == '15'}
    out = {'dates': old + new, 'new': new, 'storms': storms, 'held': sorted(held),
           'events': {d: c[d] for d in new}}
    json.dump(out, open(D + '/dates.json', 'w'), indent=1)
    print(f'{len(old)} existing dates, {len(new)} ice dates in {len(storms)} storms; held out: {len(held)} dates '
          f'({len(held & set(new))} ice dates)')


_iy = None


def one(args):
    day, h = args
    v = dt.datetime.strptime(day, '%Y%m%d') + dt.timedelta(hours=h); r = v - dt.timedelta(hours=1)
    url = f'{PH.HRRR}/hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf01.grib2'
    try:
        lines = [l.split(':') for l in PP.http(url + '.idx').decode().strip().split('\n')]
    except Exception:
        return h, None
    rg = {}
    for i, l in enumerate(lines):
        tag = f'{l[3]}:{l[4]}'
        for k, w in WANT.items():
            if tag == w and k not in rg and (k not in ('prate', 'csnow', 'crain', 'cfrzr', 'cicep') or 'ave' not in ':'.join(l[5:])):
                rg[k] = (int(l[1]), int(lines[i + 1][1]) - 1 if i + 1 < len(lines) else '')
    import pygrib
    res = {}
    for k, rr in rg.items():
        try:
            res[k] = np.asarray(pygrib.fromstring(PH.get(url, rr)).values, np.float32).ravel()[_iy]
        except Exception:
            pass
    return h, res


def fetch(days):
    global _iy
    import pygrib
    from scipy.spatial import cKDTree
    ids, S, _ = PP.load_st()
    r = dt.datetime(2026, 1, 11, 0)
    url = f'{PH.HRRR}/hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf01.grib2'
    g = pygrib.fromstring(PH.get(url, PH.ranges(PP.http(url + '.idx'))['t2m']))
    la, lo = g.latlons()
    xyz = lambda lat, lon: np.column_stack([np.cos(np.radians(lat)) * np.cos(np.radians(lon)), np.cos(np.radians(lat)) * np.sin(np.radians(lon)), np.sin(np.radians(lat))])
    _, _iy = cKDTree(xyz(la.ravel(), lo.ravel())).query(xyz(np.array([S[s]['lat'] for s in ids]), np.array([S[s]['lon'] for s in ids])))
    for day in days:
        fn = f'{D}/hrrr/{day}.npz'
        if os.path.exists(fn):
            continue
        out = {k: np.full((24, len(ids)), np.nan, np.float32) for k in WANT}
        t0 = dt.datetime.now()
        with cf.ThreadPoolExecutor(8) as ex:
            for h, res in ex.map(one, [(day, h) for h in range(24)]):
                for k, v in (res or {}).items():
                    out[k][h] = v
        np.savez_compressed(fn, ids=np.array(ids), **out)
        print('hrrr', day, f'{(dt.datetime.now() - t0).seconds} s', 'hours missing:', int(np.isnan(out['t2m']).all(1).sum()), flush=True)


if __name__ == '__main__':
    if sys.argv[1] == 'select':
        select()
    elif sys.argv[1] == 'metar':                                    # one request at a time (the Iowa Environmental Mesonet limits the rate)
        import time
        _pool = cf.ThreadPoolExecutor
        PP.cf = type('cf1', (), {'ThreadPoolExecutor': staticmethod(lambda n: _pool(1))})
        for day in sys.argv[2:] or json.load(open(D + '/dates.json'))['dates']:
            for k in range(3):
                try:
                    PP.metar(day); break
                except Exception as e:
                    print('retry metar', day, repr(e)[:80], flush=True); time.sleep(60)
    elif sys.argv[1] == 'fetch':
        fetch(sys.argv[2:] or json.load(open(D + '/dates.json'))['dates'])
