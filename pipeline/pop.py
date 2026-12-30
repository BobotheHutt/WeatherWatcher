#!/usr/bin/env python3
"""The NBM's chances of precipitation for the timeline (docs/SYSTEM.md 10.3, option B; docs/RESEARCH.md section 25), four times a day.

The National Blend of Models forecasts the chance of 0.01 inch or more of precipitation in windows of 1 hour (in its 00, 06, 12 and 18 UTC
runs; used to 36 hours ahead), and of 6 and 12 hours ending every 6 hours to day 7. The timeline takes each hour's chance from the 1-hour
windows, and each day's and night's chance from the 6- and 12-hour windows (worker/timeline.js); this job only publishes the windows.

    python pipeline/pop.py OUT_DIR [--at YYYYmmddHH]      (the issue hour of the day 1 to 3 job, 03, 09, 15 or 21 UTC; the NBM run 3 hours earlier)

Output in OUT_DIR, laid out as the keys in the R2 bucket:
    pop/YYYYmmddHH/grid.bin    tiles of 64 x 64 NBM grid points; each tile zlib-compressed uint8, shape (windows, 64, 64): the chance in
                               percent, 255 where missing
    pop/YYYYmmddHH/meta.json   issue, NBM run, the windows [start, end] in the order of the planes, the grid (as corr/days/), tile offsets
    pop/latest.json            pointer to the newest issue
"""
import os, sys, json, time, zlib, argparse, datetime as dt
import concurrent.futures as cf
import numpy as np, pygrib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C
import nbm as N
import shelf

TILE = 64
FH_MAX = 174
H1_MAX = 36                                 # the 1-hour windows are used to 36 hours, as tested (RESEARCH.md section 25); the runs have them to 48
                                            # hours since 2026, but those after about 36 hours jump from hour to hour (100%, then 26%) and were not tested


def log(*a):
    print(f'[{dt.datetime.now(dt.timezone.utc):%H:%M:%S}]', *a, flush=True)


def one(run, fh):
    """{(start hour, fh): uint8 plane} of one forecast hour's file, and the grid message for the metadata"""
    url = f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{fh:03d}.co.grib2'
    try:
        lines = C.http(url + '.idx').decode().splitlines()
    except Exception:
        return {}, None
    starts = ([fh - 1] if fh <= H1_MAX else []) + ([fh - 6] if fh % 6 == 0 else []) + ([fh - 12] if fh % 6 == 0 and fh >= 12 else [])
    got, g = {}, None
    for s in starts:
        j = next((i for i, l in enumerate(lines) if f':APCP:surface:{s}-{fh} hour acc fcst:prob >0.254:' in l), None)
        if j is None:
            continue
        a = int(lines[j].split(':')[1]); b = int(lines[j + 1].split(':')[1]) - 1 if j + 1 < len(lines) else ''
        g = pygrib.fromstring(C.http(url, (a, b)))
        v = np.ma.filled(np.ma.asarray(g.values, np.float32), np.nan)
        got[(s, fh)] = np.where(np.isfinite(v), np.clip(np.rint(v), 0, 100), 255).astype(np.uint8)
    return got, g


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--at')
    a = ap.parse_args()
    t0 = time.time(); saved = shelf.first()                   # what the gatherer saved is read first, NOAA for the rest
    if a.at:
        T = dt.datetime.strptime(a.at, '%Y%m%d%H')
    else:
        n = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0)
        T = n - dt.timedelta(hours=(n.hour - 3) % 6)
    run = T - dt.timedelta(hours=3)
    planes, g0 = {}, None
    with cf.ThreadPoolExecutor(8) as ex:
        for got, g in ex.map(lambda fh: one(run, fh), [f for f in range(1, FH_MAX + 1) if f == N.file_hour(f)]):
            planes.update(got); g0 = g0 or g
    if not planes or g0 is None:
        log('no NBM chances found for run', run); return 1
    keys = sorted(planes, key=lambda k: (k[1] - k[0], k[0]))       # the 1-hour windows, then the 6-hour, then the 12-hour, each in time order
    n6 = sum(1 for s, e in keys if e - s == 6)
    if n6 < 20:
        log(f'only {n6} six-hour windows: the run is incomplete; nothing written'); return 1
    ny, nx = planes[keys[0]].shape; ty, tx = -(-ny // TILE), -(-nx // TILE)
    key = f'pop/{T:%Y%m%d%H}'
    os.makedirs(os.path.join(a.out, key), exist_ok=True)
    offsets, pos = [], 0
    with open(os.path.join(a.out, key, 'grid.bin'), 'wb') as fh:
        for j in range(ty):
            for i in range(tx):
                t = np.full((len(keys), TILE, TILE), 255, np.uint8)
                for p, k in enumerate(keys):
                    blk = planes[k][j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE]
                    t[p, :blk.shape[0], :blk.shape[1]] = blk
                bb = zlib.compress(t.tobytes(), 6)
                offsets.append(pos); fh.write(bb); pos += len(bb)
    offsets.append(pos)
    g = g0
    iso = lambda h: (run + dt.timedelta(hours=h)).strftime('%Y-%m-%dT%H:00Z')
    meta = {
        'issue': T.strftime('%Y-%m-%dT%H:00Z'), 'nbm_run': run.strftime('%Y-%m-%dT%H:00Z'),
        'windows': [[iso(s), iso(e)] for s, e in keys], 'missing': 255,
        'value': 'percent chance of 0.01 inch (0.254 mm) or more in the window (NBM core, APCP prob >0.254)',
        'grid': {'proj': 'lcc', 'nx': int(nx), 'ny': int(ny), 'dx_m': float(g['DxInMetres']), 'dy_m': float(g['DyInMetres']),
                 'lat1': float(g['latitudeOfFirstGridPointInDegrees']), 'lon1': float(g['longitudeOfFirstGridPointInDegrees']),
                 'lov': float(g['LoVInDegrees']), 'latin1': float(g['Latin1InDegrees']), 'latin2': float(g['Latin2InDegrees']),
                 'lad': float(g['LaDInDegrees']), 'radius_m': float(g.projparams.get('R', g.projparams.get('a', 6371229.0))),
                 'j_scans_positively': int(g['jScansPositively']), 'first_point_is_row_0': True},
        'tile': TILE, 'tiles_x': tx, 'tiles_y': ty, 'tile_dtype': 'uint8', 'tile_shape': [len(keys), TILE, TILE], 'offsets': offsets,
    }
    json.dump(meta, open(os.path.join(a.out, key, 'meta.json'), 'w'), separators=(',', ':'))
    json.dump({'issue': meta['issue'], 'path': key}, open(os.path.join(a.out, 'pop', 'latest.json'), 'w'))
    n1 = sum(1 for s, e in keys if e - s == 1)
    log(saved.said())
    log(f'written {key}: {len(keys)} windows ({n1} of 1 hour, {n6} of 6 hours), {pos / 1e6:.1f} MB in {time.time() - t0:.0f} s')
    return 0


if __name__ == '__main__':
    sys.exit(main())
