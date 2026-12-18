"""Snow maps for the map's Snow layer: snow on the ground, snowfall in the past 24, 48 and 72 hours, and the forecast snowfall for the
next 24, 48 and 72 hours. Run by the nowcast workflow every 5 minutes; a product is made only when its source has a newer issue than
the stored files, so most runs only read three small listings and snow/index.json (the products stored by the last run that wrote any).

Sources (official NOAA data; computed here: the sums of periods, and the snow on the ground carried forward):
    on the ground   SNODAS snow depth (NOHRSC, archived at NSIDC), daily for 06 UTC, 30 arc seconds (about 1 km), carried forward to the
                    end of the newest unbroken run of NOHRSC 6-hour analyses after it, in 3-hour steps with the weather of each step from
                    the HRRR (RESEARCH 28; see estimate()); the analysis alone when there is no 6-hour analysis after it yet
    past N hours    NOHRSC National Snowfall Analysis version 2, 0.04 degrees: its own 24-, 48- or 72-hour analysis (ending 00 and 12 UTC)
                    when that is the newest, else the sum of its newest 4, 8 or 12 six-hour analyses (ending every 6 hours; RESEARCH 26)
    next N hours    the NWS National Digital Forecast Database snowfall (ds.snow.bin), 6-hour amounts, 2.5 km; the sum of the 4, 8 or 12
                    periods from the first one that ends after the issue time (so the first period can have begun up to 6 hours before);
                    the longest ("next72") holds 9 to 12 periods, as many as the file has (it ends at 00 UTC of its third day until extended)

Output, under snow/ in the R2 bucket, for each product and image size (n: 975 px wide, r: 2925 px, the cloud images' Mercator grid):
    snow/<product>-<YYYYmmddHH>-<n|r>.png   (past N hours: <product>v<ddHHMM>-..., the time NOHRSC wrote the file, which it reissues
                                            under the same name with more snow reports; each reissue is read again) gray: the amount in code k: k / 10 in up to 10 in (k 100), then 10 + (k - 100) / 2 in up
                                            to 60 in (k 200), then 60 + 2 (k - 200) in (k 254: 168 in); 0 = none or outside the data
    products: depth (depthv<ddHHMM>-<end>: carried forward to <end>, v: when NOHRSC last wrote its 6-hour analyses), past24, past48, past72, next24, next48, next72; the time is the source's (valid time for depth and past, issue
    hour for next). meta.json gets "snowmap": {"base", "bounds", "products": {name: {"file", "start", "end", ...}}, "resorts": file}.
    snow/resorts-<YYYYmmddHHMM>.json        the ski areas with each product's lowest and highest amount over the area (at the sources'
                                            own resolution, sampled every 500 m inside the area's outline, or within 1.5 km of a point):
                                            {"v": 1, "areas": [{"n", "st", "c": [lon, lat], "el": [base, summit] m, "lifts", "web",
                                            "v": {product: [low, high] in}}]}
    snow/skiareas.json                      the list of ski areas, rebuilt weekly from OpenSkiMap (OpenStreetMap data): the operating
                                            downhill areas with at least one lift in the 48 states
"""
import os, io, re, sys, gzip, json, tarfile, argparse, datetime as dt, urllib.request
import numpy as np, cv2
from PIL import Image
from pyproj import Transformer

sys.path.insert(0, os.path.dirname(__file__))
import satellite as SAT

NOHRSC = 'https://www.nohrsc.noaa.gov/snowfall_v2/data'
NSIDC = 'https://noaadata.apps.nsidc.org/NOAA/G02158/masked'
HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
NDFD = 'https://tgftp.nws.noaa.gov/SL.us008001/ST.opnl/DF.gr2/DC.ndfd/AR.conus/VP.001-003/ds.snow.bin'
SKI = 'https://tiles.openskimap.org/geojson/ski_areas.geojson'
SIZES = SAT.SIZES
M_IN = 39.3701
UA = {'User-Agent': 'weatherwatcher-pipeline'}


def http(url, head=False, tries=3, rng=None):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA | ({'Range': f'bytes={rng[0]}-{rng[1]}'} if rng else {}), method='HEAD' if head else 'GET')
            with urllib.request.urlopen(req, timeout=60) as r:
                if head:
                    return r.headers
                b, n = r.read(), r.headers.get('Content-Length')
                if n is not None and len(b) != int(n):           # a transfer cut short: read again
                    raise IOError(f'{len(b)} of {n} bytes')
                return b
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
    return out, lambda la, lo: points(field, (lo - lon0) / dlon, (la - lat0) / dlat)


def points(f, mx, my):
    """f at fractional cell positions (any number of points), NaN outside the data"""
    n = len(mx); w = 1000; h = (n + w - 1) // w
    pad = lambda a: np.concatenate([np.asarray(a, np.float32), np.full(h * w - n, -10, np.float32)]).reshape(h, w)
    return remap(f, pad(mx), pad(my)).ravel()[:n] if n else np.zeros(0)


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
    return from_latlon(a / 1000 * M_IN, y1 - dy / 2, x0 + dx / 2, -dy, dx, grid, factor=3)   # mm -> in; (arrays, sampler)


def past_listing(now):
    """{(hours, time)} of the NOHRSC analyses listed for the last 3 days (6, 24, 48 and 72 hours)"""
    names = ''
    for m in sorted({(now - dt.timedelta(days=d)).strftime('%Y%m') for d in range(4)}):
        try:
            names += http(f'{NOHRSC}/{m}/').decode()
        except Exception:
            pass
    return {(int(h), dt.datetime.strptime(t, '%Y%m%d%H')) for h, t in re.findall(r'sfav2_CONUS_(6|24|48|72)h_(\d{10})\.nc', names)}


def past_source(have, hours):
    """the files for the newest map of the past `hours`: NOHRSC's own analysis when it is the newest (it uses more reports, chiefly the
    daily observer reports), else the sum of the newest hours / 6 six-hour analyses, which end every 6 hours (RESEARCH 26: the sums are
    close to NOHRSC's own and far closer than the analysis 6 hours older). -> (end time, [(hours, time), ...]) or (None, None)"""
    six = sorted(t for h, t in have if h == 6)
    full = sorted(t for h, t in have if h == hours)
    e6 = next((t for t in reversed(six) if all((6, t - dt.timedelta(hours=k)) in have for k in range(0, hours, 6))), None)
    ef = full[-1] if full else None
    if ef is not None and (e6 is None or ef >= e6):
        return ef, [(hours, ef)]
    if e6 is not None:
        return e6, [(6, e6 - dt.timedelta(hours=k)) for k in range(0, hours, 6)]
    return None, None


def past_modified(files):
    """when NOHRSC last wrote any of the files: it reissues an analysis hours later with more snow reports, under the same name"""
    out = None
    for f in files:
        if f not in _MOD:                         # once per file and run (the 72-hour sum shares its files with the 24 and 48)
            hours, t = f
            h = http(f'{NOHRSC}/{t:%Y%m}/sfav2_CONUS_{hours}h_{t:%Y%m%d%H}.nc', head=True)
            _MOD[f] = dt.datetime.strptime(h['Last-Modified'], '%a, %d %b %Y %H:%M:%S GMT')
        out = _MOD[f] if out is None or _MOD[f] > out else out
    return out


_MOD = {}


def past(files, grid):
    """the sum of the NOHRSC analyses (one file, or the six-hour analyses that make up the period); NaN where any is missing"""
    import h5py
    tot, geo = None, None
    for hours, t in files:
        f = h5py.File(io.BytesIO(http(f'{NOHRSC}/{t:%Y%m}/sfav2_CONUS_{hours}h_{t:%Y%m%d%H}.nc')), 'r')
        v = f['Data'][:].astype(np.float32); lat = f['lat'][:]; lon = f['lon'][:]
        v[v < -1] = np.nan
        g = (float(lat[0]), float(lon[0]), float(lat[1] - lat[0]), float(lon[1] - lon[0]))
        if geo is None:
            geo, tot = g, v
        elif g != geo or v.shape != tot.shape:
            raise RuntimeError(f'NOHRSC grid differs in {hours}h {t:%Y%m%d%H}')
        else:
            tot = tot + v
    return from_latlon(tot * M_IN, *geo, grid)


def ndfd_issue():
    h = http(NDFD, head=True)
    return dt.datetime.strptime(h['Last-Modified'], '%a, %d %b %Y %H:%M:%S GMT')


def period(m):
    """the length of a forecast period (GRIB2 unit of the time range: 0 minutes, 1 hours); the steps can be in minutes ("90m")"""
    n, u = m['lengthOfTimeRange'], m['indicatorOfUnitForTimeRange']
    return dt.timedelta(minutes=n) if u == 0 else dt.timedelta(hours=n) if u == 1 else dt.timedelta(days=n)


def nxt(grid):
    """{24: ..., 48: ..., 72: ...} each (start, end, {size: array}), and the issue time from the file"""
    import pygrib
    raw = http(NDFD)
    p = os.path.join(os.environ.get('RUNNER_TEMP', '/tmp'), 'ndfd_snow.bin'); open(p, 'wb').write(raw)
    per, issued, proj, first = [], None, None, None
    for m in pygrib.open(p):
        end = dt.datetime.strptime(f'{m.validityDate}{m.validityTime:04d}', '%Y%m%d%H%M')
        per.append((end - period(m), end, m.values.filled(np.nan) if np.ma.isMaskedArray(m.values) else m.values))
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
    # the longest map ("72") holds what the file has, up to 12 periods: the file ends at a fixed time (00 UTC of its third day) until the NWS
    # extends it, so for part of each day only 9 to 11 periods remain after the issue; the map's start and end say which hours it covers
    for hours in (24, 48, 72):
        n = hours // 6 if hours < 72 else min(12, len(per))
        if n < (hours // 6 if hours < 72 else 9) or len(per) < n or any(b[0] != a[1] for a, b in zip(per[:n], per[1:n])):
            continue
        tot = np.sum([np.nan_to_num(x[2]) for x in per[:n]], axis=0).astype(np.float32)
        tot[~np.isfinite(per[0][2])] = np.nan
        f = tot * M_IN
        def smp(la, lo, f=f):
            X, Y = tr.transform(lo, la); return points(f, (X - X0) / dx, (Y - Y0) / dy)
        out[hours] = (per[0][0], per[n - 1][1], {s: remap(f, *maps[s]) for s in grid.lv}, smp)
    return out, issued


# ---- snow on the ground carried forward (RESEARCH 28) ------------------------------------------------------------------------------
EST = {'Tg': 0.0, 'R': 0.25, 'k': 0.9, 'm': 0.03, 'r': 1.0}     # chosen on the development dates (research/snow_depth2.py)
HFIELDS = {'tsfc': ('TMP:surface', ''), 't2m': ('TMP:2 m above ground', ''), 'apcp': ('APCP:surface', '0-3 hour acc'), 'crain': ('CRAIN:surface', '')}


def since_run(have, td, most=12):
    """the unbroken run of NOHRSC 6-hour analyses after td: [(6, end), ...] (at most `most`)"""
    run = []
    while len(run) < most and (6, td + dt.timedelta(hours=6 * (len(run) + 1))) in have:
        run.append((6, td + dt.timedelta(hours=6 * (len(run) + 1))))
    return run


def hrrr_step(v):
    """the HRRR fields for the 3 hours ending v (the run 3 hours before, forecast hour 3): {name: grib message}"""
    import pygrib
    r = v - dt.timedelta(hours=3)
    url = f'{HRRR}/hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf03.grib2'
    lines = [l.split(':') for l in http(url + '.idx').decode().strip().split('\n')]
    out = {}
    for k, (w, lead) in HFIELDS.items():
        i = next((i for i, l in enumerate(lines) if f'{l[3]}:{l[4]}' == w and l[5].startswith(lead) and (k != 'crain' or 'ave' not in l[5])), None)
        if i is None:
            raise RuntimeError(f'{w} not in {url}')
        out[k] = pygrib.fromstring(http(url, rng=(int(lines[i][1]), int(lines[i + 1][1]) - 1 if i + 1 < len(lines) else '')))
    return v, out


def estimate(td, run, base, grid):
    """SNODAS (base: {size: in}, valid td) carried forward through the 6-hour analyses in run, in 3-hour steps (RESEARCH 28):
        new snow (half the 6-hour analysis) counts where snow is on the ground (at least 0.5 in), the HRRR surface skin temperature is at
        most Tg, or it falls at least R in the step; k of it is added (it settles); m x (2 m temperature above 0 C) x 3 h melts; r x the
        rain of the step (HRRR precipitation where its rain category is on) is taken away; never below 0.
    -> ({size: in}, sampler) for the end of the run"""
    import concurrent.futures as cf
    P = EST
    six = [past([f], grid)[0] for f in run]
    steps = [td + dt.timedelta(hours=3 * (k + 1)) for k in range(2 * len(run))]
    d = {s: a.copy() for s, a in base.items()}
    maps = None
    with cf.ThreadPoolExecutor(4) as ex:
        for v, g in ex.map(hrrr_step, steps):
            if maps is None:
                m = g['t2m']
                tr = Transformer.from_crs('EPSG:4326', proj_string(m.projparams), always_xy=True)
                X0, Y0 = tr.transform(m.longitudeOfFirstGridPointInDegrees, m.latitudeOfFirstGridPointInDegrees)
                maps = {}
                for s, (lon, lat) in grid.lv.items():
                    X, Y = tr.transform(lon, lat)
                    maps[s] = (((X - X0) / m['DxInMetres']).astype(np.float32), ((Y - Y0) / m['DyInMetres']).astype(np.float32))
            k = (int((v - td).total_seconds() // 10800) - 1) // 2          # the 6-hour analysis this step is half of
            for s in d:
                f = {n: np.nan_to_num(remap(np.asarray(g[n].values, np.float32), *maps[s])) for n in HFIELDS}
                new = np.nan_to_num(six[k][s]) / 2
                stick = (d[s] >= 0.5) | (f['tsfc'] - 273.15 <= P['Tg']) | (new >= P['R'])
                x = d[s] + P['k'] * new * stick
                x -= P['m'] * np.maximum(f['t2m'] - 273.15, 0) * 3
                x -= P['r'] * f['apcp'] / 25.4 * (f['crain'] > 0.5)
                d[s] = np.maximum(x, 0)               # NaN (outside SNODAS) stays NaN
    return d, merc_sampler(d['r'])


def merc_sampler(a):
    """values of an array on the r grid at latitudes and longitudes"""
    west, east, south, north = SAT.bounds()
    my = lambda la: np.log(np.tan(np.pi / 4 + np.radians(la) / 2))
    H, W = a.shape
    return lambda la, lo: points(a, (np.asarray(lo) - west) / (east - west) * W - 0.5, (my(north) - my(np.asarray(la))) / (my(north) - my(south)) * H - 0.5)


# ---- ski areas ------------------------------------------------------------------------------------------------------------------------
def build_areas():
    """the operating downhill ski areas with a lift in the 48 states, from OpenSkiMap"""
    fs = json.loads(http(SKI))['features']
    out = []
    for f in fs:
        p = f['properties']; pl = p.get('places') or []
        if not p.get('name') or p.get('status') != 'operating' or 'downhill' not in (p.get('activities') or []):
            continue
        if not any(x.get('iso3166_1Alpha2') == 'US' for x in pl):
            continue
        st = p.get('statistics') or {}
        lifts = sum(v.get('count', 0) for v in (st.get('lifts') or {}).get('byType', {}).values())
        if lifts < 1:
            continue
        g = f['geometry']
        polys = [g['coordinates']] if g['type'] == 'Polygon' else g['coordinates'] if g['type'] == 'MultiPolygon' else []
        rings = []
        for poly in polys:
            r = np.asarray(poly[0], np.float64)
            r = cv2.approxPolyDP(r.astype(np.float32).reshape(-1, 1, 2), 0.0008, True).reshape(-1, 2)
            if len(r) >= 3: rings.append([[round(float(x), 4), round(float(y), 4)] for x, y in r])
        c = (p.get('viewportHint') or {}).get('center') or (g['coordinates'] if g['type'] == 'Point' else None)
        if c is None and rings:
            a = np.asarray(rings[0]); c = a.mean(axis=0).tolist()
        if c is None or not (24 < c[1] < 50 and -125 < c[0] < -66.5):
            continue
        state = next((x.get('iso3166_2') for x in pl if (x.get('iso3166_2') or '').startswith('US-')), '') or ''
        el = [st.get('minElevation'), st.get('maxElevation')]
        out.append({'id': p['id'][:12], 'n': p['name'], 'st': state[3:], 'c': [round(c[0], 4), round(c[1], 4)],
                    'el': [round(e) if e is not None else None for e in el], 'lifts': lifts, 'web': (p.get('websites') or [None])[0], 'rings': rings})
    out.sort(key=lambda a: (a['st'], a['n']))
    return out


def area_points(a):
    """sample points inside the area's outline every 500 m (or within 1.5 km of its point); always includes the center"""
    lat0 = a['c'][1]; kx = 1 / np.cos(np.radians(lat0)); step = 0.0045
    lons, lats = [a['c'][0]], [a['c'][1]]
    if a['rings']:
        allp = np.concatenate([np.asarray(r) for r in a['rings']])
        x0, y0 = allp.min(axis=0); x1, y1 = allp.max(axis=0)
        nx, ny = int((x1 - x0) / (step * kx)) + 2, int((y1 - y0) / step) + 2
        if nx * ny > 40000:
            return np.array(lats), np.array(lons)
        m = np.zeros((ny, nx), np.uint8)
        for r in a['rings']:
            q = np.asarray(r); px = np.rint((q[:, 0] - x0) / (step * kx)).astype(np.int32); py = np.rint((q[:, 1] - y0) / step).astype(np.int32)
            cv2.fillPoly(m, [np.stack([px, py], 1)], 1)
        j, i = np.nonzero(m)
        lons += list(x0 + i * step * kx); lats += list(y0 + j * step)
    else:
        r = 1.5 / 111.0
        for dy in np.arange(-r, r + 1e-9, step):
            for dx in np.arange(-r, r + 1e-9, step):
                if dx * dx + dy * dy <= r * r:
                    lons.append(a['c'][0] + dx * kx); lats.append(a['c'][1] + dy)
    return np.array(lats), np.array(lons)


def area_values(areas, pts, sampler):
    """[low, high] in inches for each area (None where the source has no data there)"""
    la = np.concatenate([p[0] for p in pts]); lo = np.concatenate([p[1] for p in pts])
    v = sampler(la, lo); out, k = [], 0
    for p in pts:
        x = v[k:k + len(p[0])]; k += len(p[0]); x = x[np.isfinite(x)]
        out.append([round(float(x.min()), 1), round(float(x.max()), 1)] if len(x) else None)
    return out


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
        oldix = json.loads(http(f'{a.data}/snow/index.json?t={int(now.timestamp())}'))
    except Exception as e:
        print('no earlier snow index:', repr(e)[:120]); oldix = {}
    old = oldix.get('products') or {}
    grid, prods, changed = None, {}, False
    os.makedirs(os.path.join(a.out, 'snow'), exist_ok=True)
    # the ski areas: the list (rebuilt weekly) and the values of the last run
    areas, rebuilt = None, False
    try:
        sk = json.loads(http(f'{a.data}/snow/skiareas.json?t={int(now.timestamp())}'))
        if (now - dt.datetime.strptime(sk['built'], '%Y-%m-%dT%H:%MZ')).days < 7: areas = sk['areas']
    except Exception as e:
        print('no stored ski area list:', repr(e)[:120]); sk = None
    if areas is None:
        try:
            areas, rebuilt = build_areas(), True
            json.dump({'built': f'{now:%Y-%m-%dT%H:%MZ}', 'source': SKI, 'areas': areas}, open(os.path.join(a.out, 'snow', 'skiareas.json'), 'w'), separators=(',', ':'))
            print(f'ski area list rebuilt: {len(areas)} areas')
        except Exception as e:
            print('ski area list failed:', repr(e)[:160]); areas = sk['areas'] if sk else []
    pts = [area_points(x) for x in areas]
    oldv = {}
    if oldix.get('resorts') and not rebuilt:
        try:
            oldv = {x['id']: x.get('v') or {} for x in json.loads(http(f"{a.data}/snow/{oldix['resorts']}"))['areas']}
        except Exception as e:
            print('no earlier ski area values:', repr(e)[:120])
    if areas and (rebuilt or not oldv):
        old = {}                                  # every product again, for the values at the ski areas
    vals = {}
    iso = lambda t: t.isoformat() + 'Z'
    # file names: <product>-<time>, or <product>v<ddHHMM>-<time> for a source reissued under the same time (v: when it was written),
    # so that a reissue gets a new name (the images are cached as immutable)
    fname = lambda name, t, rev=None: f'{name}{"v" + format(rev, "%d%H%M") if rev else ""}-{t:%Y%m%d%H}'
    def write(name, t, arrs, info, sampler=None, rev=None):
        nonlocal changed
        if sampler is not None and areas:
            vals[name] = area_values(areas, pts, sampler)
        for sz, v in arrs.items():
            open(os.path.join(a.out, 'snow', f'{fname(name, t, rev)}-{sz}.png'), 'wb').write(png(v))
        prods[name] = {'file': fname(name, t, rev), **info}; changed = True
        print(f'{name} {t:%Y-%m-%d %H} UTC written' + (f' (source written {rev:%Y-%m-%d %H:%M} UTC)' if rev else ''))
    def same(name, t, rev=None):                  # stored already: keep the entry
        if name in old and old[name].get('file') == fname(name, t, rev):
            prods[name] = old[name]; return True
        return False
    def keep(*names):                             # a source failed: keep what is stored
        for n in names:
            if n in (oldix.get('products') or {}): prods[n] = oldix['products'][n]
    # the NOHRSC analyses listed (the past maps, and the snow on the ground carried forward)
    have = None
    try:
        have = past_listing(now)
    except Exception as e:
        print('NOHRSC listing failed:', repr(e)[:200])
    # on the ground: the SNODAS analysis carried forward to the end of the 6-hour analyses after it
    try:
        td, url = newest_depth(now)
        if td is None:
            raise RuntimeError('no SNODAS day listed')
        run = since_run(have or set(), td)
        rev = past_modified(run) if run else None
        t = run[-1][1] if run else td
        if not same('depth', t, rev):
            grid = grid or Grid(); arrs, smp = depth(url, grid); info = {'time': iso(td)}
            if run:
                try:
                    arrs, smp = estimate(td, run, arrs, grid)
                    info = {'time': iso(t), 'analysis': iso(td), 'revised': iso(rev), 'source': 'estimate'}
                except Exception as e:
                    print('snow depth estimate failed, the analysis alone:', repr(e)[:200]); t, rev = td, None
            write('depth', t, arrs, info, smp, rev)
    except Exception as e:
        print('snow depth failed:', repr(e)[:200]); keep('depth')
    # the past 24 to 72 hours
    try:
        if not have:
            raise RuntimeError('no NOHRSC analysis listed')
        for h in (24, 48, 72):
            t, files = past_source(have, h)
            if t is None:
                keep(f'past{h}'); continue
            rev = past_modified(files)
            src = 'nohrsc' if len(files) == 1 else 'nohrsc-6h-sum'
            if not same(f'past{h}', t, rev):
                grid = grid or Grid(); arrs, smp = past(files, grid)
                write(f'past{h}', t, arrs, {'start': iso(t - dt.timedelta(hours=h)), 'end': iso(t), 'revised': iso(rev), 'source': src}, smp, rev)
    except Exception as e:
        print('snowfall analysis failed:', repr(e)[:200]); keep('past24', 'past48', 'past72')
    # the next 24 to 72 hours: read again only when the file changes (named by the hour of its last change)
    try:
        tag = ndfd_issue().replace(minute=0, second=0)
        # the products the last read of this file made (the longest from 9 to 12 six-hour periods, as many as the file holds after its issue)
        if not all([same(f'next{h}', tag) for h in (24, 48, 72) if h == 24 or f'next{h}' in old]):
            grid = grid or Grid()
            res, issued = nxt(grid)
            for h, (s0, s1, arrs, smp) in res.items():
                write(f'next{h}', tag, arrs, {'start': iso(s0), 'end': iso(s1), 'issued': iso(issued)}, smp)
    except Exception as e:
        print('snowfall forecast failed:', repr(e)[:200]); keep('next24', 'next48', 'next72')
    west, east, south, north = SAT.bounds()
    entry = {'base': 'snow/', 'bounds': {'west': west, 'east': east, 'south': south, 'north': north}, 'products': prods}
    if areas and (vals or rebuilt):               # the values at the ski areas: new where a product was made, the last run's otherwise
        res = []
        for i, x in enumerate(areas):
            v = {n: vals[n][i] if n in vals else (oldv.get(x['id']) or {}).get(n) for n in prods}
            res.append({k: x[k] for k in ('id', 'n', 'st', 'c', 'el', 'lifts', 'web')} | {'v': {n: w for n, w in v.items() if w is not None}})
        name = f'resorts-{now:%Y%m%d%H%M}.json'
        json.dump({'v': 1, 'areas': res}, open(os.path.join(a.out, 'snow', name), 'w'), separators=(',', ':'))
        entry['resorts'] = name; changed = True
    elif oldix.get('resorts'):
        entry['resorts'] = oldix['resorts']
    if changed:
        json.dump(entry, open(os.path.join(a.out, 'snow', 'index.json'), 'w'), separators=(',', ':'))
    if a.meta and os.path.exists(a.meta) and prods:
        m = json.load(open(a.meta)); m['snowmap'] = entry
        json.dump(m, open(a.meta, 'w'), separators=(',', ':'))
    print(json.dumps(entry)[:800])


if __name__ == '__main__':
    main()
