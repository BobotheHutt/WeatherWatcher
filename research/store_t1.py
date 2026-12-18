#!/usr/bin/env python3
"""T1 (docs/REDESIGN.md section 5; RESEARCH.md section 31): build one version of the NBM part of the store and measure it.

One NBM run (CONUS, 2.5 km), the 15 fields of the store, hourly to 48 hours and 3-hourly to 168 (88 steps), read by byte range. Writes
nothing to the bucket. Measures, each stage timed on its own:
  - download and decode (bytes of GRIB read);
  - place tiles: every field and step of a 16 x 16 (and 32 x 32) point tile, one byte per value in display units (amount two bytes),
    deflated: total bytes, median and 95th percentile per tile, time to build, time to inflate one median tile;
  - map images, only for the fields the map draws (chance, amount, the type chances, cloud cover, snowfall), resampled to the map's two
    grids (the regional Web Mercator image of pipeline/nowcast.py, 1750 wide over 20 to 55 N and 130 to 60 W, and the national one at
    a quarter of that), one 8-bit PNG per field, step and grid: bytes per image and per hour of map, time to build;
  - peak memory of the process.

Usage: python research/store_t1.py YYYYmmddHH OUT_DIR   (an NBM run that is complete, e.g. two hours after its start)
Prints the numbers and writes OUT_DIR/store_t1.json.
"""
import sys, time, zlib, io, json, resource, datetime as dt, concurrent.futures as cf, urllib.request
import numpy as np, pygrib, cv2, pyproj
from PIL import Image

RUN = dt.datetime.strptime(sys.argv[1], '%Y%m%d%H')
OUT = sys.argv[2]
B = f'https://noaa-nbm-grib2-pds.s3.amazonaws.com/blend.{RUN:%Y%m%d}/{RUN:%H}/core/blend.t{RUN:%H}z.core'
FH = list(range(1, 49)) + list(range(51, 169, 3))
# name: (inventory match, how to turn the GRIB value into display units, two bytes)
F = {
    'tmp': ('TMP:2 m above ground:', lambda v: (v - 273.15) * 1.8 + 32 + 80, False),        # deg F + 80
    'dpt': ('DPT:2 m above ground:', lambda v: (v - 273.15) * 1.8 + 32 + 80, False),
    'wspd': ('WIND:10 m above ground:', lambda v: v * 2.23694, False),                       # mph
    'gust': ('GUST:10 m above ground:', lambda v: v * 2.23694, False),
    'wdir': ('WDIR:10 m above ground:', lambda v: v / 2, False),                             # 2 degrees
    'tcdc': ('TCDC:surface:', lambda v: v, False),                                           # percent
    'pop': ('APCP:surface:*:prob >0.254', lambda v: v, False),
    'qpf': ('APCP:surface:*:', lambda v: v / 25.4 * 100, True),                              # hundredths of an inch
    'prain': ('PTYPE:surface:=:prob >=1 <2', lambda v: v, False),
    'pfrz': ('PTYPE:surface:=:prob >=3 <4', lambda v: v, False),
    'psnow': ('PTYPE:surface:=:prob >=5 <7', lambda v: v, False),
    'psleet': ('PTYPE:surface:=:prob >=8 <9', lambda v: v, False),
    'snow': ('ASNOW:surface:*:', lambda v: v * 1000 / 25.4 * 10, False),                     # tenths of an inch (ASNOW in m)
    'tstm': ('TSTM:surface:*:probability forecast', lambda v: v, False),
    'vis': ('VIS:surface:', lambda v: np.minimum(v / 1609.344 * 4, 40), False),              # quarter miles to 10
}
MAP_FIELDS = ['pop', 'qpf', 'prain', 'pfrz', 'psnow', 'psleet', 'tcdc', 'snow']
LAT_TOP, LAT_BOT, LON_W, LON_E, R_EARTH = 55.0, 20.0, -130.0, -60.0, 6371000.0


def http(u, rng=None):
    for k in range(5):
        try:
            r = urllib.request.Request(u, headers={'Range': f'bytes={rng[0]}-{rng[1]}'} if rng else {})
            return urllib.request.urlopen(r, timeout=90).read()
        except Exception:
            if k == 4:
                raise
            time.sleep(2 * (k + 1))


def pick(lines, fh, pat):
    """the inventory line of a field at fh: instantaneous, or the shortest window ending at fh"""
    best, want = None, pat.split(':')
    tail = want[3] if len(want) > 3 else ''
    for i, l in enumerate(lines):
        p = l.split(':')
        if len(p) < 7 or p[3] != want[0] or p[4] != want[1]:
            continue
        tm, ext = p[5], ':'.join(p[6:])
        if (tail and not ext.startswith(tail)) or (not tail and ext.strip() not in ('', ':')):
            continue
        if want[2] == '*':
            if not tm.endswith(f'-{fh} hour acc fcst'):
                continue
            span = fh - int(tm.split('-')[0])
        else:
            if tm != f'{fh} hour fcst':
                continue
            span = 0
        if best is None or span < best[0]:
            best = (span, i)
    return best


GRID = {}


def one(fh):
    u = f'{B}.f{fh:03d}.co.grib2'
    lines = http(u + '.idx').decode().splitlines()
    out, nbytes, t_dl, t_dec = {}, 0, 0.0, 0.0
    for k, (pat, conv, two) in F.items():
        b = pick(lines, fh, pat)
        if b is None:
            continue
        j = b[1]
        a = int(lines[j].split(':')[1])
        e = int(lines[j + 1].split(':')[1]) - 1 if j + 1 < len(lines) else ''
        t = time.time(); raw = http(u, (a, e)); t_dl += time.time() - t
        nbytes += len(raw)
        t = time.time()
        g = pygrib.fromstring(raw)
        if 'proj' not in GRID:
            GRID['proj'] = g.projparams; GRID['lat1'] = g['latitudeOfFirstGridPointInDegrees']; GRID['lon1'] = g['longitudeOfFirstGridPointInDegrees']
            GRID['dx'] = g['DxInMetres']; GRID['dy'] = g['DyInMetres']
        v = np.ma.filled(np.ma.asarray(g.values, np.float32), np.nan)
        d = np.rint(conv(v))
        if two:
            out[k] = np.where(np.isfinite(d), np.clip(d, 0, 65534), 65535).astype(np.uint16)
        else:
            out[k] = np.where(np.isfinite(d), np.clip(d, 0, 254), 255).astype(np.uint8)
        t_dec += time.time() - t
    return fh, out, nbytes, t_dl, t_dec


def tiles(D, T):
    ny, nx = D['tmp'].shape[1:]
    out = []
    for y0 in range(0, ny, T):
        for x0 in range(0, nx, T):
            out.append(zlib.compress(b''.join(D[k][:, y0:y0 + T, x0:x0 + T].tobytes() for k in D), 6))
    return out


def map_grid(ny, nx):
    """cv2.remap coordinates from the NBM grid to the map's regional Web Mercator grid (as nowcast.mercator_maps)"""
    W = 1750
    my = lambda lat: R_EARTH * np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))
    dx = R_EARTH * np.radians(LON_E - LON_W) / W
    y0, y1 = my(LAT_BOT), my(LAT_TOP)
    H = int(round((y1 - y0) / dx))
    ys = y1 - (np.arange(H) + 0.5) * (y1 - y0) / H
    lat = np.degrees(2 * np.arctan(np.exp(ys / R_EARTH)) - np.pi / 2)
    lon = LON_W + (np.arange(W) + 0.5) * (LON_E - LON_W) / W
    LO, LA = np.meshgrid(lon, lat)
    p = pyproj.Proj(GRID['proj'])
    x, y = p(LO, LA)
    x0, y0_ = p(GRID['lon1'] - 360 if GRID['lon1'] > 180 else GRID['lon1'], GRID['lat1'])
    return ((x - x0) / GRID['dx']).astype(np.float32), ((y - y0_) / GRID['dy']).astype(np.float32), H, W


def png(a):
    b = io.BytesIO(); Image.fromarray(a, 'L').save(b, 'PNG', compress_level=6); return len(b.getvalue())


def main():
    res = {'run': RUN.isoformat() + 'Z', 'steps': len(FH)}
    t0 = time.time(); shape = None; D = {}; nbytes = 0; t_dl = t_dec = 0.0; missing = []
    with cf.ThreadPoolExecutor(8) as ex:
        for fh, out, nb, a, b in ex.map(one, FH):
            nbytes += nb; t_dl += a; t_dec += b
            for k, (_, _, two) in F.items():
                if k not in out:
                    missing.append(f'{k}@{fh}'); continue
                if k not in D:
                    shape = out[k].shape
                    D[k] = np.full((len(FH),) + shape, 65535 if two else 255, np.uint16 if two else np.uint8)
                D[k][FH.index(fh)] = out[k]
    res.update(grib_gb=round(nbytes / 1e9, 3), fetch_decode_s=round(time.time() - t0, 1), decode_cpu_s=round(t_dec, 1), grid=list(shape),
               missing=len(missing), missing_fields=sorted({m.split('@')[0] for m in missing}))
    print(json.dumps(res), flush=True)

    for T in (16, 32):
        t = time.time(); ts = tiles(D, T); el = time.time() - t
        s = sorted(map(len, ts)); med = ts[len(ts) // 2]
        t2 = time.perf_counter()
        for _ in range(50):
            zlib.decompress(med)
        res[f'tiles{T}'] = {'n': len(ts), 'mb': round(sum(s) / 1e6, 1), 'median_kb': round(s[len(s) // 2] / 1e3, 1),
                            'p95_kb': round(s[int(.95 * len(s))] / 1e3, 1), 'build_s': round(el, 1),
                            'inflate_ms_python': round(1000 * (time.perf_counter() - t2) / 50, 2)}
        if T == 16:
            open(f'{OUT}/tile16_median.bin', 'wb').write(med)
        print(T, res[f'tiles{T}'], flush=True)
        del ts

    t = time.time(); mx, my_, H, W = map_grid(*shape); res['map_grid'] = [H, W]
    per = {k: [0, 0] for k in MAP_FIELDS}       # bytes regional, national over all steps

    def img(job):
        k, i = job
        a = D[k][i]
        if a.dtype == np.uint16:
            a = np.where(a == 65535, 255, np.minimum(a, 254)).astype(np.uint8)
        r = cv2.remap(a, mx, my_, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=255)
        n = cv2.resize(r, (W // 4, H // 4), interpolation=cv2.INTER_NEAREST)
        return k, png(r), png(n)
    with cf.ThreadPoolExecutor(4) as ex:
        for k, a, b in ex.map(img, [(k, i) for k in MAP_FIELDS for i in range(len(FH))]):
            per[k][0] += a; per[k][1] += b
    res['map_images'] = {'build_s': round(time.time() - t, 1),
                         'per_image_kb': {k: [round(v[0] / len(FH) / 1e3, 1), round(v[1] / len(FH) / 1e3, 1)] for k, v in per.items()},
                         'per_step_kb': round(sum(v[0] + v[1] for v in per.values()) / len(FH) / 1e3, 1),
                         'all_steps_mb': round(sum(v[0] + v[1] for v in per.values()) / 1e6, 1)}
    res['peak_rss_gb'] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 2)
    res['total_s'] = round(time.time() - t0, 1)
    print(json.dumps(res, indent=1), flush=True)
    json.dump(res, open(f'{OUT}/store_t1.json', 'w'), indent=1)


main()
