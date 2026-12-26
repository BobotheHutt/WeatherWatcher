#!/usr/bin/env python3
"""The forecast's cloud cover where the store has none: the oceans, Canada and Mexico, for the map's clouds (site/clouds.js). The store's cover (NOAA's NBM) reaches over the United States and the waters near them,
the satellite images over the whole rectangle; without this the clouds ended in a ragged line as soon as the loop came to the forecast.

NOAA's global model (GFS, 0.25 degree, every hour), moved to meet the store's cover at its edge: what the two differ by there is carried outward and fades over REACH km. Inside, the page draws the store's own values,
which the written forecast reads too; the ones here are only its mean. One gray WebP: a tile an hour, 2 x the percent, row 0 north, in the satellite images' rectangle."""
import concurrent.futures as cf, datetime as dt, io
import numpy as np, cv2, pygrib
from PIL import Image
from scipy.ndimage import distance_transform_edt
import corrlib as C
from satellite import bounds, target_grid, R_EARTH

GFS = 'https://noaa-gfs-bdp-pds.s3.amazonaws.com'
W, COLS, REACH, HOLD = 456, 8, 400., 120.


def fetch(hours, now):
    """the cloud cover of every hour, as GRIB messages, from the newest run that has them all: a run's files do not come out in the order of their hours, so while one is coming out the run before it is read"""
    r, why = now.replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=now.hour % 6), None
    for _ in range(5):
        def raw(h):
            L = int((h - r).total_seconds() // 3600); u = f'{GFS}/gfs.{r:%Y%m%d}/{r:%H}/atmos/gfs.t{r:%H}z.pgrb2.0p25.f{L:03d}'; x = C.http(u + '.idx', tries=3).decode().splitlines(); k = next(i for i, l in enumerate(x) if 'TCDC:entire atmosphere:' in l and (f':{L} hour fcst' in l or (L == 0 and ':anl' in l)))
            return C.http(u, (int(x[k].split(':')[1]), int(x[k + 1].split(':')[1]) - 1), tries=3)
        if (hours[-1] - r).total_seconds() <= 120 * 3600 and hours[0] >= r:
            try:
                raw(hours[-1])
                with cf.ThreadPoolExecutor(8) as ex: return list(ex.map(raw, hours)), r
            except Exception as e: why = f'{type(e).__name__}: {str(e)[:120]}'; print(f'GFS {r:%Y-%m-%d %H}Z is not complete ({why}); the run before it is tried', flush=True)
        r -= dt.timedelta(hours=6)
    raise RuntimeError(f'no complete GFS run; the last: {why}')


def model(B, X, Y):
    """GFS cloud cover in percent at each hour (B: fetch()'s messages) at the points X, Y (Mercator meters), row 0 north"""
    lon, lat = np.degrees(X / R_EARTH), np.degrees(2 * np.arctan(np.exp(Y / R_EARTH)) - np.pi / 2); x, y = ((lon % 360) / .25).astype(np.float32), ((90 - lat) / .25).astype(np.float32); o = []
    for b in B:
        g = pygrib.fromstring(b).values; g = np.ma.filled(g, 0).astype(np.float32); assert g.shape == (721, 1440); o.append(cv2.remap(np.hstack([g, g[:, :1]]), x, y, cv2.INTER_LINEAR))
    return np.stack(o), lat, lon


def store_mean(G, g, lat, lon):
    """the store's cover on the rectangle: the mean of the cells around (about 18 km), and the share of them with a value"""
    r = np.pi / 180; n = np.sin(g['latin1'] * r); p0, l0 = g['lad'] * r, g['lov'] * r; F = np.cos(g['latin1'] * r) * np.tan(np.pi / 4 + g['latin1'] * r / 2) ** n / n; rho = lambda p: g['radius_m'] * F / np.tan(np.pi / 4 + p / 2) ** n
    def xy(la, lo): d = (lo * r - l0 + np.pi) % (2 * np.pi) - np.pi; return rho(la * r) * np.sin(n * d), rho(p0) - rho(la * r) * np.cos(n * d)
    x1, y1 = xy(np.float64(g['lat1']), np.float64(g['lon1'])); x, y = xy(lat, lon); i, j = ((x - x1) / g['dx_m']).astype(np.float32), ((y - y1) / g['dy_m']).astype(np.float32); ok = (G != 255).astype(np.float32)
    f = lambda a: cv2.remap(cv2.blur(a, (7, 7), borderType=cv2.BORDER_CONSTANT), i, j, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0); s = f(ok); return f(np.where(G == 255, 0, G).astype(np.float32)) / np.maximum(s, 1e-3), s


def join(f, n, s, km, hold=HOLD):
    """the model f moved to meet the store's mean n at the edge of where it has values (share s); km a cell. In the first `hold` km the store's own value at the edge goes on, easing into the model"""
    m = s > .95; b = lambda a, z: cv2.GaussianBlur(a.astype(np.float32), (0, 0), z); d, ix = distance_transform_edt(~m, return_indices=True); edge = lambda a: np.where(m, a, 0)[tuple(ix)]; mean = lambda a, z: b(a * m, z) / np.maximum(b(m, z), 1e-3)
    e, v = edge(mean(n - f, 1.5)), edge(mean(n, .7)); k = np.clip(d / 12, 0, 1); d = d * km; q = f + ((1 - k) * b(e, 1.5) + k * b(e, 8)) * np.exp(-(d / REACH) ** 2)
    if hold: w = np.exp(-(d / hold) ** 2); q = w * b(v, .7) + (1 - w) * q
    return np.where(m, n, np.clip(q, 0, 100)).astype(np.float32)


def points(g, proj, lat, lon):
    """the row and column (not whole) of each place on a store area's grid"""
    x, y = proj(lon, lat); return ((y - g['y1']) / g['dy_m']).astype(np.float32), ((x - g['x1']) / g['dx_m']).astype(np.float32)


def values(G, j, i, wide=0):
    """the store's cover at those points, between the cells around (wide: the mean of so many), and the share of them with a value"""
    ok = (G != 255).astype(np.float32); f = lambda a: cv2.remap(cv2.blur(a, (wide, wide), borderType=cv2.BORDER_CONSTANT) if wide else a, i, j, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0); s = f(ok); return f(np.where(G == 255, 0, G).astype(np.float32)) / np.maximum(s, 1e-3), s


def area(G, hours, g, proj, got, box, w, cols, path):
    """Alaska's or Hawaii's cloud cover for the map (site/clouds.js): the store's own values as they are, and beyond them the global model moved to meet them, in the rectangle of the area's satellite images (pipeline/satarea.py). got: fetch()'s; box: west, east, south, north; w: a tile's width"""
    from satarea import target
    B, r = got; X, Y = target(box, w); F, lat, lon = model(B, X, Y); h = F.shape[1]; km = float((np.radians((box[1] - box[0]) / w) * R_EARTH / 1000 * np.cos(np.radians(lat))).mean()); j, i = points(g, proj, lat, lon); A = np.zeros((-(-len(hours) // cols) * h, cols * w), np.uint8)
    for k in range(len(hours)): t = join(cv2.GaussianBlur(F[k], (0, 0), 14 / km), *values(G[k], j, i), km); y, x = divmod(k, cols); A[y * h:y * h + h, x * w:x * w + w] = np.rint(t * 2)
    b = io.BytesIO(); Image.fromarray(A, 'L').save(b, 'WEBP', quality=80)
    with open(path, 'wb') as o: o.write(b.getvalue())
    return {'cols': cols, 'tile': [w, h], 'size': [A.shape[1], A.shape[0]], 'bounds': {'west': box[0], 'east': box[1], 'south': box[2], 'north': box[3]}, 'run': r.strftime('%Y-%m-%dT%HZ')}, len(b.getvalue())


def make(G, hours, g, path, got, also=()):
    """G: the store's cover (hours, ny, nx), 255 no value; hours: naive UTC times; got: fetch()'s; also: [(cover, grid, projection)] of areas inside the rectangle that the page does not draw from the store itself (Puerto Rico), so that the map there is the words' too. Writes path and returns what the page needs to read it"""
    B, r = got; F, lat, lon = model(B, *target_grid(W)); km = np.radians(78 / W) * R_EARTH / 1000 * np.cos(np.radians(lat)); km = float(km.mean()); h = F.shape[1]
    A = np.zeros((-(-len(hours) // COLS) * h, COLS * W), np.uint8)
    P = [(q, *points(gq, p, lat, lon)) for q, gq, p in also]
    for k in range(len(hours)):
        t = join(F[k], *store_mean(G[k], g, lat, lon), km)
        for q, j, i in P: t = join(t, *values(q[k], j, i, 5), km, 0)
        y, x = divmod(k, COLS); A[y * h:y * h + h, x * W:x * W + W] = np.rint(t * 2)
    b = io.BytesIO(); Image.fromarray(A, 'L').save(b, 'WEBP', quality=75)
    with open(path, 'wb') as o: o.write(b.getvalue())
    w_, e_, s_, n_ = bounds(); return {'cols': COLS, 'tile': [W, h], 'size': [A.shape[1], A.shape[0]], 'bounds': {'west': w_, 'east': e_, 'south': s_, 'north': n_}, 'run': r.strftime('%Y-%m-%dT%HZ')}, len(b.getvalue())
