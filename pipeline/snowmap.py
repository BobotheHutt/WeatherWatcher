"""Snow maps for the map's Snow layer: snow on the ground, snowfall in the past 24, 48 and 72 hours, and the forecast snowfall for the
next 24, 48 and 72 hours. Run by the nowcast workflow every 5 minutes; a product is made only when its source has a newer issue than
the stored files, so most runs only read three small listings and snow/index.json (the products stored by the last run that wrote any).

Sources (official NOAA data; computed here: the sums of periods, and the snow on the ground carried forward):
    on the ground   SNODAS snow depth (NOHRSC, archived at NSIDC), daily for 06 UTC, 30 arc seconds (about 1 km), carried forward to the
                    end of the newest unbroken run of NOHRSC 6-hour analyses after it, in 3-hour steps with the weather of each step from
                    the HRRR (RESEARCH 28; see estimate()); the analysis alone when there is no 6-hour analysis after it yet
    past N hours    NOHRSC National Snowfall Analysis version 2, 0.04 degrees: its own 24-, 48- or 72-hour analysis (ending 00 and 12 UTC)
                    when that is the newest, else the sum of its newest 4, 8 or 12 six-hour analyses (ending every 6 hours; RESEARCH 26)
    next N hours    the store's hourly snowfall (the NBM's; pipeline/store.py snow.bin, 2.5 km) summed over the N hours from the radar
                    issue's hour, with the issue's hour and the 5 after it changed by the radar part (docs/REDESIGN.md rules 1 to 5) at
                    each cell as worker/timeline.js radarPart changes them at a place, so the map and the places' hours sum alike (step 6;
                    the radar read at the cell's center, the place at its own point). Made again for each radar issue or store version

Output, under snow/ in the R2 bucket, for each product and image size (n: 975 px wide, r: 2925 px, the cloud images' Mercator grid):
    snow/<product>-<YYYYmmddHH>-<n|r>.png   (past N hours: <product>v<ddHHMM>-..., the time NOHRSC wrote the file, which it reissues
                                            under the same name with more snow reports; each reissue is read again) gray: the amount in code k: k / 10 in up to 10 in (k 100), then 10 + (k - 100) / 2 in up
                                            to 60 in (k 200), then 60 + 2 (k - 200) in (k 254: 168 in); 0 = none or outside the data
    products: depth (depthv<ddHHMM>-<end>: carried forward to <end>, v: when NOHRSC last wrote its 6-hour analyses), past24, past48, past72, next24, next48, next72; the time is the source's (valid time for depth and past, issue
    hour for next, with v<ddHHMM>: the newer of the radar issue and the store version). meta.json gets "snowmap": {"base", "bounds", "products": {name: {"file", "start", "end", ...}}, "resorts": file}.
    snow/resorts-<YYYYmmddHHMM>.json        the ski areas with each product's lowest and highest amount over the area (at the sources'
                                            own resolution, sampled every 500 m inside the area's outline, or within 1.5 km of a point):
                                            {"v": 1, "areas": [{"n", "st", "c": [lon, lat], "el": [base, summit] m, "lifts", "web",
                                            "v": {product: [low, high] in}}]}
    snow/skiareas.json                      the list of ski areas, rebuilt weekly from OpenSkiMap (OpenStreetMap data): the operating
                                            downhill areas with at least one lift in the 48 states
"""
import os, io, re, sys, gzip, json, zlib, tarfile, tempfile, argparse, time, datetime as dt, urllib.request
import numpy as np, cv2
from PIL import Image
from pyproj import Transformer

sys.path.insert(0, os.path.dirname(__file__))
import satellite as SAT

NOHRSC = 'https://www.nohrsc.noaa.gov/snowfall_v2/data'
NSIDC = 'https://noaadata.apps.nsidc.org/NOAA/G02158/masked'
HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
SKI = 'https://tiles.openskimap.org/geojson/ski_areas.geojson'
SIZES = SAT.SIZES
M_IN = 39.3701
UA = {'User-Agent': 'weatherwatcher-pipeline'}


OUTSIDE_S, OWN = 170, 'https://data.weatherwatcher.net'      # seconds in all for what comes from others (NOHRSC, NSIDC, the HRRR, the ski areas): after that the maps stored are kept, and the forecast maps, made from our own data, still have their time. Until 2026-12-30 a slow source took the job's 6 minutes and nothing came out
_first = []                         # when the first of them was asked: they all come before the forecast maps


def http(url, head=False, tries=3, rng=None):
    if url.startswith(OWN) or not url.startswith('https://'): return _http(url, head, tries, rng, time.time() + 90)
    _first or _first.append(time.time())
    return _http(url, head, tries, rng, _first[0] + OUTSIDE_S)


def _http(url, head, tries, rng, end):
    for k in range(tries):
        if time.time() > end: raise IOError(f'out of time: {url[:80]}')
        try:
            req = urllib.request.Request(url, headers=UA | ({'Range': f'bytes={rng[0]}-{rng[1]}'} if rng else {}), method='HEAD' if head else 'GET')
            with urllib.request.urlopen(req, timeout=max(1, min(30, end - time.time()))) as r:
                if head:
                    return r.headers
                b, n = [], r.headers.get('Content-Length')
                while x := r.read(1 << 20):               # a source that trickles is given up at the end of its time too
                    b.append(x)
                    if time.time() > end: raise IOError('out of time')
                b = b''.join(b)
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


# ---- the next 24 to 72 hours: the store's hourly snowfall (the NBM's) with the radar part, as the Worker's timeline (docs/REDESIGN.md step 6)
RADAR_FIT = {'wetHour': [0.4526, 0.4163, 0.4092, 0.4521, 0.5087], 'h0': (-2.3121, 0.6533, 2.7148)}     # worker/timeline.js RADAR_FIT
H_MS = 3600


def soon_arrays(raw, L):
    """soon.bin (pipeline/soon.py) as arrays: the steps to precip_last (n1, 6, H, W), the change's steps (n2, 2, H, W), the hours (5, H, W), their amount scaling toward snow (5, H, W; 255 none)"""
    T, tx, ty, H, W = L['tile'], L['tiles_x'], L['tiles_y'], L['height'], L['width']
    S = L['steps']; n1 = S['precip_last'] // S['every'] + 1; n2 = (S['last'] - S['precip_last']) // S['every']
    offs = np.frombuffer(raw[:4 * (tx * ty + 1)], '<u4')
    A = np.zeros((n1, 6, ty * T, tx * T), np.uint8); B = np.zeros((n2, 2, ty * T, tx * T), np.uint8); C = np.full((5, ty * T, tx * T), 255, np.uint8); Q = C.copy(); z = 5 * T * T
    for k in range(tx * ty):
        a, c = divmod(k, tx); b = np.frombuffer(zlib.decompress(raw[offs[k]:offs[k + 1]]), np.uint8)
        x, y = n1 * 6 * T * T, n2 * 2 * T * T
        A[:, :, a * T:(a + 1) * T, c * T:(c + 1) * T] = b[:x].reshape(n1, 6, T, T)
        B[:, :, a * T:(a + 1) * T, c * T:(c + 1) * T] = b[x:x + y].reshape(n2, 2, T, T)
        C[:, a * T:(a + 1) * T, c * T:(c + 1) * T] = b[x + y:x + y + z].reshape(5, T, T)
        if L.get('amounts'):
            Q[:, a * T:(a + 1) * T, c * T:(c + 1) * T] = b[x + y + z:].reshape(5, T, T)
    return A[:, :, :H, :W], B[:, :, :H, :W], C[:, :H, :W], Q[:, :H, :W], n1, n2


def store_lcc(g):
    """the store grid's Lambert projection (pyproj) and its first point"""
    p = (f"+proj=lcc +lat_1={g['latin1']} +lat_2={g['latin2']} +lat_0={g['lad']} +lon_0={g['lov']} +R={g['radius_m']} +units=m +no_defs")
    tr = Transformer.from_crs('EPSG:4326', p, always_xy=True)
    return tr, tr.transform(g['lon1'], g['lat1'])


def next_store(data, grid, now):
    """{24: ..., 48: ..., 72: ...} each (start, end, {size: array}, sampler), the time that names the files (the newer of the radar issue
    and the store version), the issue and the store-grid totals (for the check). Each map is the sum over the hours from the radar issue's
    hour, of the store's snowfall, with the issue's hour and the 5 after it changed by the radar part at each cell exactly as
    worker/timeline.js radarPart changes them at a place (the radar read at the cell's center)"""
    M = json.loads(http(f'{data}/manifest/latest.json?t={int(now.timestamp())}'))
    L = (M['parts'].get('radar') or {}).get('soon'); st = M['parts'].get('store')
    if not L or not L.get('steps') or not st:
        raise RuntimeError('no radar part or store in the manifest')
    t0 = dt.datetime.strptime(L['issue'][:19], '%Y-%m-%dT%H:%M:%S')
    SM = json.loads(http(f"{data}/{st['path']}/meta.json"))['map']; E = SM['snow']; g = SM['grid']
    tag = max(t0, dt.datetime.strptime(st['path'].rsplit('/', 1)[1], '%Y%m%d%H%M'))
    return t0, tag, (L, SM, E, g)


def next_compute(data, grid, t0, ctx):
    L, SM, E, g = ctx
    ny, nx = g['ny'], g['nx']
    hrs = [dt.datetime.strptime(h, '%Y-%m-%dT%H:%MZ') for h in E['hours']]; nh = [dt.datetime.strptime(h, '%Y-%m-%dT%H:%MZ') for h in E['near']]
    raw = http(f"{data}/{E['file']}"); o = E['offsets']
    block = lambda q, dtp: np.frombuffer(zlib.decompress(raw[o[q]:o[q + 1]]), dtp)
    H0 = t0.replace(minute=0, second=0, microsecond=0)
    # the store grid's cell centers and the radar cell the Worker would read there (worker/index.js soonPart)
    tr, (x1, y1) = store_lcc(g)
    X, Y = np.meshgrid(x1 + np.arange(nx) * g['dx_m'], y1 + np.arange(ny) * g['dy_m'])
    lon, lat = tr.transform(X, Y, direction='INVERSE')
    b = L['bounds']; my = lambda la: np.log(np.tan(np.pi / 4 + np.radians(la) / 2))
    cx = np.floor((lon - b['west']) / (b['east'] - b['west']) * L['width']).astype(np.int64)
    cy = np.floor((my(b['north']) - my(lat)) / (my(b['north']) - my(b['south'])) * L['height']).astype(np.int64)
    inr = (cx >= 0) & (cy >= 0) & (cx < L['width']) & (cy < L['height'])
    cx, cy = np.clip(cx, 0, L['width'] - 1), np.clip(cy, 0, L['height'] - 1)
    A, B, C, Q, n1, n2 = soon_arrays(http(f"{data}/{L['file']}"), L)
    S = L['steps']; mins = [f * S['every'] for f in range(n1 + n2)]
    code = lambda f: (A[f, 2] if f < n1 else B[f - n1, 0])[cy, cx]
    snow = {}                                   # hour -> snowfall at every cell (inches; NaN outside the store)
    def hour_snow(h):
        if h not in snow:
            v = block(hrs.index(h), np.uint16).reshape(ny, nx); snow[h] = np.where(v == 65535, np.nan, v / 10000.0)
        return snow[h]
    t0s = t0.timestamp(); h1 = H0 + dt.timedelta(hours=1)
    changed = {}
    sig = lambda z: 1 / (1 + np.exp(-z)); lg = lambda p: (lambda q: np.log(q / (1 - q)))(np.clip(p, 0.005, 0.995))
    for k in range(-1, 5):
        a = H0 if k < 0 else h1 + dt.timedelta(hours=k)
        if a not in hrs or a not in nh:
            continue
        fs = [f for f, m in enumerate(mins) if max(a.timestamp(), t0s) <= t0s + 60 * m < a.timestamp() + H_MS and t0s + 60 * m < (h1 + dt.timedelta(hours=5)).timestamp()]
        # an hour past the steps (after 120 minutes) still takes its chance from the blend (RESEARCH 49), as the Worker does
        fitted = k >= 0 and bool((L['hours'][k] or {}).get('fit'))
        if not fs and not fitted:
            continue
        nb2 = block(len(hrs) + nh.index(a), np.int16).reshape(2, ny, nx).astype(np.float64); nb2[nb2 == -32768] = np.nan
        pop, ts = nb2[0], nb2[1] / 1000
        sn0 = np.nan_to_num(hour_snow(a))
        cd = np.stack([code(f) for f in fs]) if fs else np.zeros((0, ny, nx), np.uint8); cov_s = (cd != 255) & (cd > 0); wet_s = cov_s & (cd >= 11)
        wet = wet_s.any(0); cov = cov_s.all(0); nw = wet_s.sum(0)
        if k < 0:
            i_, nb_, w_ = RADAR_FIT['h0']
            p = np.where(cov & np.isfinite(pop), sig(i_ + nb_ * lg(pop / 100) + w_ * wet), np.nan)
        else:
            ch = C[k][cy, cx].astype(np.float64) if fitted else np.full((ny, nx), 255.0)
            fx = np.where(ch != 255, ch / 100, np.nan)              # H+2 to H+5: the blend's chance, a wet hour included; H+1: its verified rate
            p = np.where(wet & ((k == 0) | (ch == 255)), RADAR_FIT['wetHour'][k], fx)
        # the wet hour's share of snow: the mean over its wet steps of the step's own type (the learned type, to 120 minutes, where the step
        # has one) or else the hour's store type (a missing type is rain), summed in the Worker's order
        ty = np.zeros((ny, nx))
        for q, f in enumerate(fs):
            x = np.nan_to_num(ts)
            if f < n1 and L.get('typed'):
                red, rn = A[f, 2][cy, cx], A[f, 3][cy, cx]
                has = (red != 255) & (rn != 0)
                ps = A[f, 4][cy, cx] / 255; pi = A[f, 5][cy, cx] / 255 if L.get('iced') else np.zeros((ny, nx))
                x = np.where(has, np.where(L.get('iced') & (pi >= 0.5), 0.0, (ps >= 0.5) * 1.0), x)
            ty = ty + np.where(wet_s[q], x / np.maximum(nw, 1), 0.0)
        v = np.where(wet & (ty >= 0.5), np.maximum(sn0, 0.1), sn0)
        dry = ~wet & np.isfinite(p) & (pop >= 1)
        r = p / np.where(dry, pop / 100, 1)
        if k >= 0 and L.get('amounts'):          # toward snow the hour's own scaling, as the Worker
            am = Q[k][cy, cx]; r = np.where(am != 255, am / L['amounts'], r)
        v = np.where(dry, sn0 * r, v)
        changed[a] = np.where(inr, v, sn0)
    out, totals = {}, {}
    for n in (24, 48, 72):
        hs = [H0 + dt.timedelta(hours=q) for q in range(n)]
        if not all(h in hrs for h in hs):
            continue
        tot = np.zeros((ny, nx))
        for h in hs:
            tot += changed[h] if h in changed else np.nan_to_num(hour_snow(h))
        tot[~np.isfinite(hour_snow(H0))] = np.nan
        totals[n] = tot
        f = tot.astype(np.float32)
        maps = {}
        for s_, (lo, la) in grid.lv.items():
            Xs, Ys = tr.transform(lo, la)
            maps[s_] = remap(f, ((Xs - x1) / g['dx_m']).astype(np.float32), ((Ys - y1) / g['dy_m']).astype(np.float32))
        def smp(la_, lo_, f=f):
            Xp, Yp = tr.transform(lo_, la_); return points(f, (np.asarray(Xp) - x1) / g['dx_m'], (np.asarray(Yp) - y1) / g['dy_m'])
        out[n] = (H0, H0 + dt.timedelta(hours=n), maps, smp)
    totals['rc'] = np.where(inr, cy * L['width'] + cx, -1)
    return out, totals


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
    ap.add_argument('--gate', help='stations.json: write the forecast maps only when worker/snowcheck.mjs passes at these stations')
    ap.add_argument('--check', help='a directory: the next hours\' totals on the store grid, for worker/radarcheck.mjs')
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
            x = (oldix.get('products') or {}).get(n)
            if x and n.startswith('next') and now - dt.datetime.strptime(x['start'][:16], '%Y-%m-%dT%H:%M') > dt.timedelta(hours=7): print(f'::error::{n} is from {x["start"]}: no longer shown'); continue      # a forecast that has gone by is not a forecast (one from 2026-12-23 stood for three days)
            if x: prods[n] = x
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
    # the next 24 to 72 hours: made again for each radar issue or store version (named by the newer of the two)
    try:
        t0, tag, ctx = next_store(a.data, grid, now)
        if not all([same(f'next{h}', t0.replace(minute=0, second=0), tag) for h in (24, 48, 72)]):
            grid = grid or Grid()
            res, totals = next_compute(a.data, grid, t0, ctx)
            chk = a.check or (a.gate and tempfile.mkdtemp())
            if chk:                     # the totals on the store grid and the radar cell read at each cell's center, for the check
                os.makedirs(chk, exist_ok=True)
                for h, v in totals.items():
                    if h == 'rc':
                        continue
                    v.astype('<f4').tofile(os.path.join(chk, f'next{h}.f32'))
                totals['rc'].astype('<i4').tofile(os.path.join(chk, 'rc.i32'))
                json.dump({'radar': iso(t0), 'soon': ctx[0], 'store': ctx[1]['cover'].rsplit('/', 2)[0], 'grid': ctx[3],
                           'ny': ctx[3]['ny'], 'nx': ctx[3]['nx'], 'hours': [h for h in totals if h != 'rc']},
                          open(os.path.join(chk, 'meta.json'), 'w'))
            if a.gate:                  # the gate (worker/snowcheck.mjs): the maps are written only when they are the places' sums
                import subprocess
                r = subprocess.run(['node', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'worker', 'snowcheck.mjs'),
                                    chk, a.gate] + ([os.environ['WW_LOCAL_DATA']] if os.environ.get('WW_LOCAL_DATA') else []),     # tests: local files
                                   capture_output=True, text=True, timeout=900)
                print(r.stdout.strip()[-2000:], r.stderr.strip()[-500:])
                if r.returncode:
                    raise RuntimeError('the snow check failed: the forecast maps are not written')
            for h, (s0, s1, arrs, smp) in res.items():
                write(f'next{h}', s0, arrs, {'start': iso(s0), 'end': iso(s1), 'radar': iso(t0), 'store': ctx[1]['cover'].split('/')[1],
                                            'source': 'nbm-store'}, smp, tag)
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
