#!/usr/bin/env python3
"""T1 (docs/REDESIGN.md, RESEARCH 31): one store version from one NBM run (CONUS, 2.5 km), now to day 7, 15 fields.
Measures download, decode, place-tile and map-image sizes and times. Not for the repo."""
import sys, time, zlib, io, json, datetime as dt, concurrent.futures as cf
import numpy as np, pygrib, urllib.request
from PIL import Image

RUN = dt.datetime.strptime(sys.argv[1], '%Y%m%d%H')
OUT = sys.argv[2]
B = f'https://noaa-nbm-grib2-pds.s3.amazonaws.com/blend.{RUN:%Y%m%d}/{RUN:%H}/core/blend.t{RUN:%H}z.core'
FH = list(range(1, 49)) + list(range(51, 169, 3))
# name: (idx match pieces, scale, offset, dtype)   value stored = round((v - offset) * scale)
F = {
    'tmp':  ('TMP:2 m above ground:', 10, -60, np.uint16),     # 0.1 C
    'dpt':  ('DPT:2 m above ground:', 10, -80, np.uint16),
    'wspd': ('WIND:10 m above ground:', 10, 0, np.uint16),     # 0.1 m/s
    'gust': ('GUST:10 m above ground:', 10, 0, np.uint16),
    'wdir': ('WDIR:10 m above ground:', 0.5, 0, np.uint8),     # 2 degrees
    'tcdc': ('TCDC:surface:', 1, 0, np.uint8),
    'pop':  ('APCP:surface:*:prob >0.254', 1, 0, np.uint8),
    'qpf':  ('APCP:surface:*:', 100, 0, np.uint16),            # 0.01 mm
    'prain': ('PTYPE:surface:=:prob >=1 <2', 1, 0, np.uint8),
    'pfrz': ('PTYPE:surface:=:prob >=3 <4', 1, 0, np.uint8),
    'psnow': ('PTYPE:surface:=:prob >=5 <7', 1, 0, np.uint8),
    'psleet': ('PTYPE:surface:=:prob >=8 <9', 1, 0, np.uint8),
    'snow': ('ASNOW:surface:*:', 10000, 0, np.uint16),         # 0.1 mm
    'tstm': ('TSTM:surface:*:probability forecast', 1, 0, np.uint8),
    'vis':  ('VIS:surface:', 0.1, 0, np.uint16),               # 10 m
}
MISS = {np.uint8: 255, np.uint16: 65535}


def http(u, rng=None):
    for k in range(4):
        try:
            r = urllib.request.Request(u, headers={'Range': f'bytes={rng[0]}-{rng[1]}'} if rng else {})
            return urllib.request.urlopen(r, timeout=60).read()
        except Exception:
            if k == 3: raise
            time.sleep(2 * (k + 1))


def pick(lines, fh, pat):
    """the message for a field at fh: instantaneous, or the shortest window ending at fh"""
    best = None
    for i, l in enumerate(lines):
        p = l.split(':')
        if len(p) < 7: continue
        name, lev, tm, ext = p[3], p[4], p[5], ':'.join(p[6:])
        want = pat.split(':')
        if name != want[0] or lev != want[1]: continue
        if want[2] == '*':
            if not tm.endswith(f'-{fh} hour acc fcst'): continue
            tail = want[3] if len(want) > 3 else ''
            if (tail and not ext.startswith(tail)) or (not tail and ext.strip() not in ('', ':')): continue
            span = fh - int(tm.split('-')[0])
        else:
            tail = want[3] if len(want) > 3 else ''
            if tm != f'{fh} hour fcst': continue
            if (tail and not ext.startswith(tail)) or (not tail and ext.strip() not in ('', ':')): continue
            span = 0
        if best is None or span < best[0]:
            best = (span, i)
    return best


def one(fh):
    t = time.time()
    u = f'{B}.f{fh:03d}.co.grib2'
    lines = http(u + '.idx').decode().splitlines()
    out, nbytes, spans, dec = {}, 0, {}, 0.0
    for k, (pat, sc, off, ty) in F.items():
        b = pick(lines, fh, pat)
        if b is None: continue
        j = b[1]; a = int(lines[j].split(':')[1]); e = int(lines[j + 1].split(':')[1]) - 1 if j + 1 < len(lines) else None
        raw = http(u, (a, e if e is not None else ''))
        nbytes += len(raw); spans[k] = b[0]
        t1 = time.time()
        g = pygrib.fromstring(raw)
        v = np.ma.filled(np.ma.asarray(g.values, np.float32), np.nan)
        q = np.rint((v - off) * sc)
        hi = MISS[ty] - 1
        out[k] = np.where(np.isfinite(q), np.clip(q, 0, hi), MISS[ty]).astype(ty)
        dec += time.time() - t1
    return fh, out, nbytes, spans, time.time() - t, dec


def main():
    t0 = time.time()
    shape = None; mm = {}
    stats = {'bytes': 0, 'spans': {}, 'missing': [], 'decode_s': 0.0}
    with cf.ThreadPoolExecutor(8) as ex:
        for fh, out, nb, spans, el, dec in ex.map(one, FH):
            stats['bytes'] += nb; stats['decode_s'] += dec
            for k in F:
                if k not in out: stats['missing'].append((fh, k)); continue
                if not mm.get(k) is not None:
                    pass
                if k not in mm:
                    shape = out[k].shape
                    mm[k] = np.full((len(FH),) + shape, MISS[F[k][3]], F[k][3])
                mm[k][FH.index(fh)] = out[k]
            stats['spans'][fh] = spans
            print(f'f{fh:03d} {nb/1e6:6.1f} MB {el:5.1f} s', flush=True)
    t_fetch = time.time() - t0
    ny, nx = shape
    import collections; print(collections.Counter(k for _, k in stats['missing'])); print('grid', shape, 'fetch+decode', round(t_fetch), 's', round(stats['bytes'] / 1e9, 2), 'GB', 'missing', len(stats['missing']))

    np.savez(f'{OUT}/store_raw.npz', **mm); json.dump(FH, open(f'{OUT}/fh.json','w'))
    print('saved', time.time()-t0)

main()
