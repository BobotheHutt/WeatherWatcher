"""Premise tests P1, P2 and P6 of docs/SYSTEM.md (Part 9): station reports of precipitation against MRMS.

Data (development dates only, winter: the 8th, 11th, 19th and 22nd of December 2025 to March 2026, November 2026, and 2026-12-08 and 12-11):
  stations   every ASOS/AWOS station of the 48 states in the Iowa Environmental Mesonet's state ASOS networks, plus the NEXRAD sites
  metar D    all routine and special METARs of date D (present weather codes and the raw report), one request per state
  mrms D     at HH:54 of each hour (the nearest 2-minute file), at each station's 0.01 deg cell:
               zat    composite reflectivity, maximum within +-2 cells (about the 4.4 km block the page reads as "at")
               znear  maximum within +-10 cells (about the page's 5 x 5 block window, "near")
               zpt    the cell itself
               rate   MRMS surface precipitation rate (mm/h) at the cell; ratemax the maximum within +-2 cells
               flag   MRMS precipitation flag at the cell; fsnow 1 if any cell within +-2 is snow (3)
               rqi    radar quality index at the cell
               wbt    MRMS model surface wet-bulb temperature (deg C); tsfc model surface temperature
Outputs in $WW_DATA/premise/. `report` prints the tables used in RESEARCH.md section 16.
"""
import os, sys, io, re, csv, json, gzip, time, datetime as dt, urllib.request, urllib.parse, concurrent.futures as cf
import xml.etree.ElementTree as ET
import numpy as np

D = os.path.join(os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')), 'premise')
os.makedirs(D + '/metar', exist_ok=True); os.makedirs(D + '/mrms', exist_ok=True)
STATES = 'AL AZ AR CA CO CT DE FL GA ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split()
DATES = [f'{y}{m:02d}{d:02d}' for y, m in [(2025, 12), (2026, 1), (2026, 2), (2026, 3), (2026, 11)] for d in (8, 11, 19, 22)] + ['20261208', '20261211']
BASE = 'https://noaa-mrms-pds.s3.amazonaws.com'
NS = {'s': 'http://s3.amazonaws.com/doc/2006-03-01/'}
PRODUCTS = {'z': 'MergedReflectivityQCComposite_00.50', 'rate': 'PrecipRate_00.00', 'flag': 'PrecipFlag_00.00',
            'rqi': 'RadarQualityIndex_00.00', 'wbt': 'Model_WetBulbTemp_00.50', 'tsfc': 'Model_SurfaceTemp_00.50'}


def http(u, tries=4, timeout=180):
    for t in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'weatherwatcher-research'}), timeout=timeout).read()
        except Exception:
            if t == tries - 1:
                raise
            time.sleep(3 * (t + 1))


def stations():
    out = {}
    for st in STATES:
        g = json.loads(http(f'https://mesonet.agron.iastate.edu/geojson/network/{st}_ASOS.geojson'))
        for f in g['features']:
            p, c = f['properties'], f['geometry']['coordinates']
            out[p['sid']] = {'state': st, 'lon': c[0], 'lat': c[1], 'elev': p.get('elevation')}
    g = json.loads(http('https://mesonet.agron.iastate.edu/geojson/network/NEXRAD.geojson'))
    rad = [{'id': f['properties']['sid'], 'lon': f['geometry']['coordinates'][0], 'lat': f['geometry']['coordinates'][1],
            'elev': f['properties'].get('elevation')} for f in g['features']]
    json.dump({'stations': out, 'radars': rad}, open(D + '/stations.json', 'w'))
    print(len(out), 'stations', len(rad), 'radars')


def load_st():
    j = json.load(open(D + '/stations.json'))
    ids = sorted(j['stations'])
    return ids, j['stations'], j['radars']


def metar(day):
    fn = f'{D}/metar/{day}.csv.gz'
    if os.path.exists(fn):
        return
    ids, S, _ = load_st()
    a = dt.datetime.strptime(day, '%Y%m%d'); b = a + dt.timedelta(days=1)
    def get(st):
        q = '&'.join(f'station={s}' for s in ids if S[s]['state'] == st)
        return http(f'https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?{q}&data=tmpf&data=wxcodes&data=metar'
                    f'&year1={a.year}&month1={a.month}&day1={a.day}&hour1=0&minute1=0&year2={b.year}&month2={b.month}&day2={b.day}&hour2=0&minute2=0'
                    f'&tz=Etc/UTC&format=onlycomma&report_type=3&report_type=4&missing=empty', timeout=300).decode()
    rows = []
    with cf.ThreadPoolExecutor(3) as ex:
        for txt in ex.map(get, STATES):
            r = txt.split('\n', 1)
            if not rows:
                rows.append(r[0])
            rows.append(r[1].rstrip('\n') if len(r) > 1 else '')
    with gzip.open(fn, 'wt') as f:
        f.write('\n'.join(x for x in rows if x) + '\n')
    print('metar', day, flush=True)


def listing(pfx, day):
    keys, tok = [], None
    while True:
        u = f'{BASE}/?list-type=2&prefix=CONUS/{pfx}/{day}/&max-keys=1000' + (f'&continuation-token={urllib.parse.quote(tok)}' if tok else '')
        r = ET.fromstring(http(u))
        keys += [c.find('s:Key', NS).text for c in r.findall('s:Contents', NS)]
        t = r.find('s:NextContinuationToken', NS)
        if t is None:
            return keys
        tok = t.text


def ktime(k):
    m = re.search(r'_(\d{8})-(\d{6})\.grib2', k)
    return dt.datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S')


def window_max(v, iy, ix, r):
    """maximum of v over (2r+1)^2 cells around each (iy, ix), by shifting"""
    out = np.full(len(iy), -np.inf, np.float32)
    H, W = v.shape
    for dy in range(-r, r + 1):
        yy = np.clip(iy + dy, 0, H - 1)
        for dx in range(-r, r + 1):
            out = np.maximum(out, v[yy, np.clip(ix + dx, 0, W - 1)])
    return out


def mrms(day):
    import pygrib
    fn = f'{D}/mrms/{day}.npz'
    if os.path.exists(fn):
        return
    ids, S, _ = load_st()
    lat = np.array([S[s]['lat'] for s in ids]); lon = np.array([S[s]['lon'] for s in ids])
    iy = np.rint((54.995 - lat) / 0.01).astype(int); ix = np.rint((lon + 129.995) / 0.01).astype(int)
    ok = (iy >= 0) & (iy < 3500) & (ix >= 0) & (ix < 7000)
    iy, ix = np.clip(iy, 0, 3499), np.clip(ix, 0, 6999)
    lists = {p: listing(PRODUCTS[p], day) for p in PRODUCTS}
    d0 = dt.datetime.strptime(day, '%Y%m%d')
    out = {k: np.full((24, len(ids)), np.nan, np.float32) for k in ('zat', 'znear', 'zpt', 'rate', 'ratemax', 'flag', 'fsnow', 'rqi', 'wbt', 'tsfc')}
    out['tz'] = np.zeros(24, 'int64')

    def one(h):
        want = d0 + dt.timedelta(hours=h, minutes=54)
        res = {}
        for p, keys in lists.items():
            if not keys:
                continue
            k = min(keys, key=lambda k: abs((ktime(k) - want).total_seconds()))
            if abs((ktime(k) - want).total_seconds()) > (2400 if p in ('wbt', 'tsfc') else 300):
                continue
            v = np.asarray(pygrib.fromstring(gzip.decompress(http(f'{BASE}/{k}'))).values, np.float32)
            if v.shape != (3500, 7000):
                continue
            if p == 'z':
                cov = v[iy, ix] > -998
                z = np.where(v > -998, np.clip(v, 0, 95), np.nan)
                z0 = np.nan_to_num(z, nan=0)
                res['zat'] = np.where(cov, window_max(z0, iy, ix, 2), np.nan)
                res['znear'] = np.where(cov, window_max(z0, iy, ix, 10), np.nan)
                res['zpt'] = z[iy, ix]
                res['tz'] = int(ktime(k).timestamp())
            elif p == 'rate':
                r = np.where(v >= 0, v, np.nan)
                res['rate'] = r[iy, ix]
                res['ratemax'] = np.where(np.isnan(r[iy, ix]), np.nan, window_max(np.nan_to_num(r, nan=0), iy, ix, 2))
            elif p == 'flag':
                f = np.where(v >= -2, v, np.nan)
                res['flag'] = f[iy, ix]
                res['fsnow'] = window_max((v == 3).astype(np.float32), iy, ix, 2)
            elif p == 'rqi':
                res['rqi'] = np.where(v >= 0, v, np.nan)[iy, ix]
            else:
                res[p] = np.where(v > -900, v, np.nan)[iy, ix]
        return h, res

    with cf.ThreadPoolExecutor(4) as ex:
        for h, res in ex.map(one, range(24)):
            for k, v in res.items():
                if k == 'tz':
                    out['tz'][h] = v
                else:
                    out[k][h] = np.where(ok, v, np.nan)
    np.savez_compressed(fn, ids=np.array(ids), **out)
    print('mrms', day, flush=True)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'stations':
        stations()
    elif cmd in ('metar', 'mrms'):
        for day in (sys.argv[2:] or DATES):
            try:
                globals()[cmd](day)
            except Exception as e:
                print('FAIL', cmd, day, repr(e), flush=True)
