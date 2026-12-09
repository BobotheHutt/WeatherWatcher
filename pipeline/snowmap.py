"""Snow maps for the map's Snow layer: snow on the ground, snowfall in the past 24, 48 and 72 hours, and the forecast snowfall for the
next 24, 48 and 72 hours. Run by the nowcast workflow every 5 minutes; a product is made only when its source has a newer issue than
the stored files, so most runs only read three small listings and snow/index.json (the products stored by the last run that wrote any).

Sources (all official NOAA data, nothing computed but the sums of the forecast periods):
    on the ground   SNODAS snow depth (NOHRSC, archived at NSIDC), daily for 06 UTC, 30 arc seconds (about 1 km)
    past N hours    NOHRSC National Snowfall Analysis version 2, 24, 48 and 72 hours ending 00 and 12 UTC, 0.04 degrees
    next N hours    the NWS National Digital Forecast Database snowfall (ds.snow.bin), 6-hour amounts, 2.5 km; the sum of the 4, 8 or 12
                    periods from the first one that ends after the issue time (so the first period can have begun up to 6 hours before)

Output, under snow/ in the R2 bucket, for each product and image size (n: 975 px wide, r: 2925 px, the cloud images' Mercator grid):
    snow/<product>-<YYYYmmddHH>-<n|r>.png   gray: the amount in code k: k / 10 in up to 10 in (k 100), then 10 + (k - 100) / 2 in up
                                            to 60 in (k 200), then 60 + 2 (k - 200) in (k 254: 168 in); 0 = none or outside the data
    products: depth, past24, past48, past72, next24, next48, next72; the time is the source's (valid time for depth and past, issue
    hour for next). meta.json gets "snowmap": {"base", "bounds", "products": {name: {"file", "start", "end", ...}}}.
"""
import os, io, re, sys, gzip, json, tarfile, argparse, datetime as dt, urllib.request
import numpy as np, cv2
from PIL import Image
from pyproj import Transformer

sys.path.insert(0, os.path.dirname(__file__))
import satellite as SAT

NOHRSC = 'https://www.nohrsc.noaa.gov/snowfall_v2/data'
NSIDC = 'https://noaadata.apps.nsidc.org/NOAA/G02158/masked'
NDFD = 'https://tgftp.nws.noaa.gov/SL.us008001/ST.opnl/DF.gr2/DC.ndfd/AR.conus/VP.001-003/ds.snow.bin'
SIZES = SAT.SIZES
M_IN = 39.3701
UA = {'User-Agent': 'weatherwatcher-pipeline'}


def http(url, head=False, tries=3):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA, method='HEAD' if head else 'GET')
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.headers if head else r.read()
        except Exception:
            if k == tries - 1:
                raise


def encode(inches):
    v = np.nan_to_num(np.asarray(inches, np.float32), nan=0.0).clip(0, 168)
    k = np.where(v <= 10, v * 10, np.where(v <= 60, 100 + (v - 10) * 2, 200 + (v - 60) / 2))
    return np.rint(k).clip(0, 254).astype(np.uint8)


class Grid:
    """the target Mercator grids (the cloud images' bounds) as longitude and latitude"""
    def __init__(self):
        self.lv = {}
        for s, W in SIZES.items():
            XX, YY = SAT.target_grid(W)
            lon = np.degrees(XX / SAT.R_EARTH)
            lat = np.degrees(2 * np.arctan(np.exp(YY / SAT.R_EARTH)) - np.pi / 2)
            self.lv[s] = (lon.astype(np.float64), lat.astype(np.float64))


def from_latlon(field, lat0, lon0, dlat, dlon, grid, factor=1):
    """a field on a regular latitude-longitude grid (row 0 at lat0, column 0 at lon0, cell centers; dlat < 0 for north-up) -> {size: array}.
    NaN is outside the data. For the coarse sizes the field is first averaged over factor x factor cells."""
    out = {}
    for s, (lon, lat) in grid.lv.items():
        f, la0, lo0, dla, dlo = field, lat0, lon0, dlat, dlon
        k = max(1, int(round(factor * SIZES['r'] / SIZES[s])))
        if k > 1:
            h, w = (f.shape[0] // k) * k, (f.shape[1] // k) * k
            m = np.isfinite(f[:h, :w]).astype(np.float32)
            v = np.nan_to_num(f[:h, :w]).astype(np.float32)
            ms = m.reshape(h // k, k, w // k, k).mean(axis=(1, 3))
            vs = v.reshape(h // k, k, w // k, k).sum(axis=(1, 3)) / np.maximum(m.reshape(h // k, k, w // k, k).sum(axis=(1, 3)), 1)
            f = np.where(ms >= 0.5, vs, np.nan).astype(np.float32)
            la0, lo0, dla, dlo = lat0 + (k - 1) / 2 * dlat, lon0 + (k - 1) / 2 * dlon, dlat * k, dlon * k
        mx = ((lon - lo0) / dlo).astype(np.float32); my = ((lat - la0) / dla).astype(np.float32)
        out[s] = remap(f, mx, my)
    return out


def remap(f, mx, my):
    m = np.isfinite(f).astype(np.float32)
    v = cv2.remap(np.nan_to_num(f).astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    c = cv2.remap(m, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return np.where(c >= 0.5, v / np.maximum(c, 1e-6), np.nan)


def png(a):
    b = io.BytesIO(); Image.fromarray(encode(a), 'L').save(b, 'PNG', optimize=True); return b.getvalue()


# ---- the three sources -------------------------------------------------------------------------------------------------------------
def newest_depth(now):
    """(valid time, tar URL) of the newest SNODAS day, looking back 3 days"""
    for d in range(4):
        day = (now - dt.timedelta(days=d)).date()
        url = f'{NSIDC}/{day:%Y}/{day:%m_%b}/'
        try:
            names = set(re.findall(r'SNODAS_(\d{8})\.tar', http(url).decode()))
        except Exception:
            continue
        if f'{day:%Y%m%d}' in names:
            return dt.datetime(day.year, day.month, day.day, 6), f'{url}SNODAS_{day:%Y%m%d}.tar'
    return None, None


def depth(url, grid):
    tf = tarfile.open(fileobj=io.BytesIO(http(url)))
    mem = {m.name: m for m in tf.getmembers()}
    dat = next(n for n in mem if '11036tS__T0001TTNATS' in n and n.endswith('.dat.gz'))
    hdr = gzip.decompress(tf.extractfile(mem[dat.replace('.dat.gz', '.txt.gz')]).read()).decode(errors='replace')
    g = lambda k: float(re.search(k + r':\s*([-\d.]+)', hdr).group(1))
    ncol, nrow = int(g('Number of columns')), int(g('Number of rows'))
    x0, x1, y0, y1 = g('Minimum x-axis coordinate'), g('Maximum x-axis coordinate'), g('Minimum y-axis coordinate'), g('Maximum y-axis coordinate')
    a = np.frombuffer(gzip.decompress(tf.extractfile(mem[dat]).read()), '>i2').reshape(nrow, ncol).astype(np.float32)
    a[a == -9999] = np.nan
    dx, dy = (x1 - x0) / ncol, (y1 - y0) / nrow
    return from_latlon(a / 1000 * M_IN, y1 - dy / 2, x0 + dx / 2, -dy, dx, grid, factor=3)   # mm -> in


def newest_past(now):
    """the newest 00 or 12 UTC time with all three NOHRSC files, looking back 2 days"""
    names = ''
    for m in sorted({(now - dt.timedelta(days=d)).strftime('%Y%m') for d in range(3)}):
        try:
            names += http(f'{NOHRSC}/{m}/').decode()
        except Exception:
            pass
    have = {}
    for h, t in re.findall(r'sfav2_CONUS_(24|48|72)h_(\d{10})\.nc', names):
        have.setdefault(t, set()).add(h)
    ok = sorted(t for t, hs in have.items() if hs == {'24', '48', '72'})
    return dt.datetime.strptime(ok[-1], '%Y%m%d%H') if ok else None


def past(t, hours, grid):
    import h5py
    f = h5py.File(io.BytesIO(http(f'{NOHRSC}/{t:%Y%m}/sfav2_CONUS_{hours}h_{t:%Y%m%d%H}.nc')), 'r')
    v = f['Data'][:].astype(np.float32); lat = f['lat'][:]; lon = f['lon'][:]
    v[v < -1] = np.nan
    return from_latlon(v * M_IN, float(lat[0]), float(lon[0]), float(lat[1] - lat[0]), float(lon[1] - lon[0]), grid)


def ndfd_issue():
    h = http(NDFD, head=True)
    return dt.datetime.strptime(h['Last-Modified'], '%a, %d %b %Y %H:%M:%S GMT')


def nxt(grid):
    """{24: ..., 48: ..., 72: ...} each (start, end, {size: array}), and the issue time from the file"""
    import pygrib
    raw = http(NDFD)
    p = os.path.join(os.environ.get('RUNNER_TEMP', '/tmp'), 'ndfd_snow.bin'); open(p, 'wb').write(raw)
    per, issued, proj, first = [], None, None, None
    for m in pygrib.open(p):
        end = dt.datetime.strptime(f'{m.validityDate}{m.validityTime:04d}', '%Y%m%d%H%M')
        per.append((end - dt.timedelta(hours=m.endStep - m.startStep), end, m.values.filled(np.nan) if np.ma.isMaskedArray(m.values) else m.values))
        issued = m.analDate
        if proj is None:
            proj = m.projparams; first = (m.latitudeOfFirstGridPointInDegrees, m.longitudeOfFirstGridPointInDegrees)
            dx, dy = m['DxInMetres'], m['DyInMetres']
    per.sort(key=lambda x: x[1])
    per = [x for x in per if x[1] > issued]
    tr = Transformer.from_crs('EPSG:4326', proj_string(proj), always_xy=True)
    X0, Y0 = tr.transform(first[1], first[0])
    maps = {}
    for s, (lon, lat) in grid.lv.items():
        X, Y = tr.transform(lon, lat)
        maps[s] = (((X - X0) / dx).astype(np.float32), ((Y - Y0) / dy).astype(np.float32))
    out = {}
    for hours in (24, 48, 72):
        n = hours // 6
        if len(per) < n or any(b[0] != a[1] for a, b in zip(per[:n], per[1:n])):
            continue
        tot = np.sum([np.nan_to_num(x[2]) for x in per[:n]], axis=0).astype(np.float32)
        tot[~np.isfinite(per[0][2])] = np.nan
        out[hours] = (per[0][0], per[n - 1][1], {s: remap(tot * M_IN, *maps[s]) for s in grid.lv})
    return out, issued


def proj_string(p):
    return ' '.join(f'+{k}={v}' for k, v in p.items()) + ' +no_defs'


# ---- main --------------------------------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--meta', help='meta.json to add "snowmap" to')
    ap.add_argument('--data', default='https://data.weatherwatcher.net', help='where snow/index.json of the last run is read')
    ap.add_argument('--now', help='YYYYmmddHHMM (UTC), for tests')
    a = ap.parse_args()
    now = dt.datetime.strptime(a.now, '%Y%m%d%H%M') if a.now else dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    try:                                          # the products stored by earlier runs
        old = json.loads(http(f'{a.data}/snow/index.json?t={int(now.timestamp())}')).get('products') or {}
    except Exception as e:
        print('no earlier snow index:', repr(e)[:120]); old = {}
    grid, prods, changed = None, {}, False
    os.makedirs(os.path.join(a.out, 'snow'), exist_ok=True)
    iso = lambda t: t.isoformat() + 'Z'
    def write(name, t, arrs, info):
        nonlocal changed
        for sz, v in arrs.items():
            open(os.path.join(a.out, 'snow', f'{name}-{t:%Y%m%d%H}-{sz}.png'), 'wb').write(png(v))
        prods[name] = {'file': f'{name}-{t:%Y%m%d%H}', **info}; changed = True
        print(f'{name} {t:%Y-%m-%d %H} UTC written')
    def same(name, t):                            # stored already: keep the entry
        if name in old and old[name].get('file') == f'{name}-{t:%Y%m%d%H}':
            prods[name] = old[name]; return True
        return False
    def keep(*names):                             # a source failed: keep what is stored
        for n in names:
            if n in old: prods[n] = old[n]
    # on the ground
    try:
        t, url = newest_depth(now)
        if t is None:
            raise RuntimeError('no SNODAS day listed')
        if not same('depth', t):
            grid = grid or Grid(); write('depth', t, depth(url, grid), {'time': iso(t)})
    except Exception as e:
        print('snow depth failed:', repr(e)[:200]); keep('depth')
    # the past 24 to 72 hours
    try:
        t = newest_past(now)
        if t is None:
            raise RuntimeError('no NOHRSC analysis listed')
        for h in (24, 48, 72):
            if not same(f'past{h}', t):
                grid = grid or Grid(); write(f'past{h}', t, past(t, h, grid), {'start': iso(t - dt.timedelta(hours=h)), 'end': iso(t)})
    except Exception as e:
        print('snowfall analysis failed:', repr(e)[:200]); keep('past24', 'past48', 'past72')
    # the next 24 to 72 hours: read again only when the file changes (named by the hour of its last change)
    try:
        tag = ndfd_issue().replace(minute=0, second=0)
        if not all([same(f'next{h}', tag) for h in (24, 48, 72)]):
            grid = grid or Grid()
            res, issued = nxt(grid)
            for h, (s0, s1, arrs) in res.items():
                write(f'next{h}', tag, arrs, {'start': iso(s0), 'end': iso(s1), 'issued': iso(issued)})
    except Exception as e:
        print('snowfall forecast failed:', repr(e)[:200]); keep('next24', 'next48', 'next72')
    west, east, south, north = SAT.bounds()
    entry = {'base': 'snow/', 'bounds': {'west': west, 'east': east, 'south': south, 'north': north}, 'products': prods}
    if changed:
        json.dump(entry, open(os.path.join(a.out, 'snow', 'index.json'), 'w'), separators=(',', ':'))
    if a.meta and os.path.exists(a.meta) and prods:
        m = json.load(open(a.meta)); m['snowmap'] = entry
        json.dump(m, open(a.meta, 'w'), separators=(',', ':'))
    print(json.dumps(entry)[:800])


if __name__ == '__main__':
    main()
