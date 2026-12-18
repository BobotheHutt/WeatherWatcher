"""1 km radar for smooth playback (detail version 2), used by nowcast.py --fine.

Every MRMS scan (about every 2 minutes) of the last hour is written once to the R2 bucket as one file, and each run writes one
file holding the 18 forecast frames (5 to 90 minutes) at the same resolution. The page draws them as Web Mercator tiles and
morphs between consecutive frames along the motion field, so the loop plays as continuous motion; the frames themselves are
shown exactly as measured (observations) or computed (forecast).

File layout (both kinds): 8 ASCII digits giving the length of a JSON index, the index, then PNGs. Index:
    {"v": 2, "z": 6, "size": 512, "apron": 16, "time": ISO, "flow": [off, len], "nodata": ["x/y", ...],
     "tiles": {"x/y": [off, len]}}                                   scan file
     "frames": {"5": {"x/y": [off, len]}, ...}, "leads": [5, ...]    forecast file, instead of "tiles"
A tile is a two-channel (gray + alpha) PNG of (size + 2 apron) pixels square: the apron repeats the neighboring tiles' edges, so
the page can smooth and morph across tile edges. Gray: 0 = no echo, otherwise 1 + 2 x (reflectivity - 5 dBZ), in half-dBZ
steps from 5 dBZ (1) to 95 dBZ (181). Alpha: 255 where the radars cover the cell, 0 where they do not, 254 where MRMS
classifies the precipitation as snow (PrecipFlag 3) and 204 where it classifies it as rain mixed with hail (PrecipFlag 7). A page
that reads alpha only as coverage (full above 0.7) sees no difference; 204 stays below the 0.9 at which earlier pages read snow. Gaps in coverage of a
few kilometers (beam blockage by terrain) are filled from the neighboring cells. Tiles with no echo of 8 dBZ or more and full
coverage are left out; tiles with no coverage at all are listed in "nodata".
Flow: an RGB PNG on the 8.8 km Web Mercator grid of the 4.4 km images, covering the same bounds: R and G = 128 + 2 x the
motion in tile pixels (zoom 6, 512 px tiles) per 10 minutes, east and south.
"""
import io, json, concurrent.futures as cf
import numpy as np, cv2
from PIL import Image

DZ, DSIZE, APRON = 6, 512, 16
FULL = 0.01
WORLD = DSIZE * 2 ** DZ                       # tile pixels around the world at zoom 6
LAT_TOP, LAT_BOT, LON_W, LON_E = 55.0, 20.0, -130.0, -60.0
CELL = 0.04
HAIL_A = 204                                  # alpha of hail cells (see above)
ECHO_MIN = 8.0                                # tiles with nothing at or above this are left out
FILL_KM = 7                                   # gaps in coverage up to about this size are filled
_maps = None


def gx(lon):
    return (lon + 180) / 360 * WORLD


def gy(lat):
    return (1 - np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)) / np.pi) / 2 * WORLD


def mosaic_maps():
    """full-grid coordinates (fractional, cell centers at integers) of each pixel of the padded tile mosaic"""
    global _maps
    if _maps is None:
        tx0, tx1 = int(gx(LON_W) // DSIZE), int((gx(LON_E) - 1e-6) // DSIZE)
        ty0, ty1 = int(gy(LAT_TOP) // DSIZE), int((gy(LAT_BOT) - 1e-6) // DSIZE)
        px = np.arange(tx0 * DSIZE - APRON, (tx1 + 1) * DSIZE + APRON) + 0.5
        py = np.arange(ty0 * DSIZE - APRON, (ty1 + 1) * DSIZE + APRON) + 0.5
        lon = px / WORLD * 360 - 180
        lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * py / WORLD))))
        fx = ((lon - LON_W) / FULL - 0.5).astype(np.float32)
        fy = ((LAT_TOP - lat) / FULL - 0.5).astype(np.float32)
        _maps = dict(fx=np.tile(fx, (len(py), 1)), fy=np.tile(fy[:, None], (1, len(px))), tx0=tx0, ty0=ty0,
                     nx=tx1 - tx0 + 1, ny=ty1 - ty0 + 1, lat=lat.astype(np.float32))
    return _maps


def prepare(v):
    """raw MRMS values -> (reflectivity float32 with 0 for no echo, coverage bool), small coverage gaps filled"""
    cov = v > -998
    z = np.where(cov, np.clip(v, 0, 95), 0).astype(np.float32)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (FILL_KM, FILL_KM))
    covc = cv2.morphologyEx(cov.astype(np.uint8), cv2.MORPH_CLOSE, k).astype(bool)
    gap = covc & ~cov
    if gap.any():
        s = cv2.GaussianBlur(z, (0, 0), 2.0)
        w = cv2.GaussianBlur(cov.astype(np.float32), (0, 0), 2.0)
        z[gap] = s[gap] / np.maximum(w[gap], 1e-3)
    return z, covc


def gray(z):
    g = np.where(z < 5, 0, 1 + np.rint((np.minimum(z, 95) - 5) * 2))
    return g.astype(np.uint8)


def tiles_of(z_m, cov_m, snow_m=None, hail_m=None):
    """mosaic arrays (and the snow and hail masks) -> ({"x/y": png bytes}, [no-data tiles])"""
    m = mosaic_maps()
    out, nodata = {}, []
    S = DSIZE + 2 * APRON
    for j in range(m['ny']):
        for i in range(m['nx']):
            sl = (slice(j * DSIZE, j * DSIZE + S), slice(i * DSIZE, i * DSIZE + S))
            c = cov_m[sl]
            inner = c[APRON:-APRON, APRON:-APRON]
            key = f"{m['tx0'] + i}/{m['ty0'] + j}"
            if not inner.any():
                nodata.append(key); continue
            zz = z_m[sl]
            if inner.all() and c.all() and zz.max() < ECHO_MIN:
                continue
            g = gray(zz); g[~c] = 0
            a = np.where(c, 255, 0).astype(np.uint8)
            if snow_m is not None:
                a[c & snow_m[sl]] = 254
            if hail_m is not None:
                a[c & hail_m[sl]] = HAIL_A
            b = io.BytesIO()
            Image.fromarray(np.dstack([g, a]), 'LA').save(b, 'PNG', compress_level=6)
            out[key] = b.getvalue()
    return out, nodata


def snow_mosaic(snow):
    """a type mask (bool, full grid: snow or hail) on the tile mosaic"""
    m = mosaic_maps()
    return cv2.remap(snow.astype(np.uint8), m['fx'], m['fy'], cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0


def to_mosaic(z, cov):
    m = mosaic_maps()
    zm = cv2.remap(z, m['fx'], m['fy'], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    cm = cv2.remap(cov.astype(np.uint8), m['fx'], m['fy'], cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0
    return zm, cm


def flow_png(flow, merc):
    """motion on the 4.4 km lat/lon working grid (cells per 10 min) -> RGB PNG on the 8.8 km Web Mercator grid"""
    mx, my, H, W = merc
    u = cv2.remap(flow[..., 0], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    v = cv2.remap(flow[..., 1], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    lat = LAT_TOP - (my[:, :1] + 0.5) * CELL
    px = u * CELL / 360 * WORLD
    py = v * CELL / 360 * WORLD / np.cos(np.radians(lat))
    px = cv2.resize(px, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
    py = cv2.resize(py, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
    enc = lambda a: np.clip(np.rint(128 + 2 * a), 0, 255).astype(np.uint8)
    b = io.BytesIO()
    Image.fromarray(np.dstack([enc(px), enc(py), np.zeros_like(enc(px))]), 'RGB').save(b, 'PNG', compress_level=9)
    return b.getvalue()


def pack(index, blobs):
    """index (with offsets relative to the first PNG) + PNGs -> file bytes with absolute offsets"""
    base = 0
    while True:
        idx = shift(index, base)
        head = json.dumps(idx, separators=(',', ':')).encode()
        if 8 + len(head) == base:
            break
        base = 8 + len(head)
    return b'%08d' % len(head) + head + b''.join(blobs)


def shift(o, base):
    if isinstance(o, dict):
        return {k: (shift(v, base) if k not in ('v', 'z', 'size', 'apron', 'time', 'leads', 'nodata', 'issued') else v) for k, v in o.items()}
    if isinstance(o, list) and len(o) == 2 and all(isinstance(x, int) for x in o):
        return [o[0] + base, o[1]]
    return o


class Writer:
    def __init__(self):
        self.blobs, self.off = [], 0

    def add(self, b):
        r = [self.off, len(b)]
        self.blobs.append(b); self.off += len(b)
        return r


def scan_file(v, flow, merc, when, snow=None, hail=None):
    """one scan: raw MRMS values, its motion field (and snow and hail masks) -> file bytes, number of tiles"""
    z, cov = prepare(v)
    zm, cm = to_mosaic(z, cov)
    tl, nodata = tiles_of(zm, cm, snow_mosaic(snow) if snow is not None else None, snow_mosaic(hail) if hail is not None else None)
    w = Writer()
    idx = {'v': 2, 'z': DZ, 'size': DSIZE, 'apron': APRON, 'time': when, 'flow': w.add(flow_png(flow, merc)), 'nodata': nodata,
           'tiles': {k: w.add(b) for k, b in tl.items()}}
    return pack(idx, w.blobs), len(tl)


def forecast_file(v, flow, maps_by_lead, merc, issued, c_blur, prob_match, pool=None, snow=None, hail=None):
    """1 km forecast: the newest scan carried along the same trajectories as the 4.4 km forecast, blurred with lead time as there;
    its snow and hail masks are carried and blurred the same way (the type where at least half)"""
    z, cov = prepare(v)
    sf = snow.astype(np.float32) if snow is not None else None
    hf = hail.astype(np.float32) if hail is not None else None
    m = mosaic_maps()
    h, w = flow.shape[:2]
    wx = (m['fx'] + 0.5) / 4 - 0.5
    wy = (m['fy'] + 0.5) / 4 - 0.5
    gxw, gyw = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    _, cm = to_mosaic(z, cov)
    wr = Writer()
    frames, nodata = {}, None

    def lead(L):
        px, py = maps_by_lead[L]
        dx = cv2.remap(px - gxw, wx, wy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        dy = cv2.remap(py - gyw, wx, wy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        f = cv2.remap(z, m['fx'] + 4 * dx, m['fy'] + 4 * dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        sn = cv2.remap(sf, m['fx'] + 4 * dx, m['fy'] + 4 * dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0) if sf is not None else None
        hl = cv2.remap(hf, m['fx'] + 4 * dx, m['fy'] + 4 * dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0) if hf is not None else None
        del dx, dy
        s = c_blur * L * 4                                             # the 4.4 km blur, in 1 km pixels
        if s > 0.3:
            f = prob_match_fast(cv2.GaussianBlur(f, (0, 0), s), f)
            if sn is not None:
                sn = cv2.GaussianBlur(sn, (0, 0), s)
            if hl is not None:
                hl = cv2.GaussianBlur(hl, (0, 0), s)
        return tiles_of(f, cm, sn >= 0.5 if sn is not None else None, hl >= 0.5 if hl is not None else None)
    # the leads in 4 threads (OpenCV, NumPy's sorting and Pillow's encoder work without the GIL), added to the file in lead order, so the
    # file is byte for byte that of one lead after another (RESEARCH.md section 31)
    with cf.ThreadPoolExecutor(4) as ex:
        for L, (tl, nd) in zip(sorted(maps_by_lead), ex.map(lead, sorted(maps_by_lead))):
            nodata = nd
            frames[str(L)] = {k: wr.add(b) for k, b in tl.items()}
    idx = {'v': 2, 'z': DZ, 'size': DSIZE, 'apron': APRON, 'issued': issued, 'leads': sorted(maps_by_lead), 'flow': wr.add(flow_png(flow, merc)),
           'nodata': nodata or [], 'frames': frames}
    return pack(idx, wr.blobs), sum(len(x) for x in frames.values())


def prob_match_fast(b, f, n=2001):
    """probability matching on quantiles: the pattern of b with the value distribution of f, over pixels where either has echo"""
    m = (b > 0.5) | (f > 0.5)
    if not m.any():
        return f
    bv, fv = b[m], f[m]
    q = np.linspace(0, 1, n)
    step = max(1, bv.size // 400000)
    qb = np.quantile(bv[::step], q)
    qf = np.quantile(fv[::step], q)
    qb = np.maximum.accumulate(qb + np.arange(n) * 1e-6)          # strictly increasing for interp
    out = np.zeros_like(f)
    out[m] = np.interp(bv, qb, qf)
    return out
