#!/usr/bin/env python3
"""Precipitation type for the hours after the radar forecast (docs/RESEARCH.md section 23), once an hour.

For each whole hour V from T to T+9 h (the map's model hours reach about 7 hours past a radar run up to 2 hours after T), two learned models estimate on the 4.4 km working grid of pipeline/present.py what kind of
precipitation would reach the ground: rain or snow (model['snow_h']) and freezing rain or ice pellets (model['ice'], the icing call of
section 22). Their inputs are the HRRR's forecast for V and the latest station reports, no radar, so they run at any lead; section 23
tested exactly this (the HRRR run an hour or two older than V's lead, the reports of the issue hour) against the HRRR's own categories,
which the map used before, and both models were better at every lead to 6 hours. The models answer "if precipitation falls here, of which
kind": they are applied at every cell, whether or not precipitation is expected.

    python pipeline/ptype.py OUT_DIR --model MODEL.pkl [--at YYYYmmddHH]

Inputs: the HRRR run started at T-1h (T-2h if that one is not complete by T+35 min), forecast hours for V = T ... T+9h, the freezing rain total
one forecast hour earlier as well (the files hold only the total since the run started; the model's input is the amount of the last hour),
and the station reports of aviationweather.gov at the time the job runs.

Output in OUT_DIR, laid out as the keys in the R2 bucket:
    type/YYYYmmddHH/grid.bin    tiles of 64 x 64 cells of the working grid; each tile zlib-compressed uint8, shape (2, 10, 64, 64): snow and
                                icing for the 10 hours, each a probability moved so that the model's decision threshold is at 0.5, times 250;
                                255 where there is no HRRR forecast
    type/YYYYmmddHH/meta.json   issue, HRRR run, the valid hours, the grid, the tile offsets, the models
    type/latest.json            pointer to the newest issue

    import ptype; ptype.load(meta, grid_bytes) -> (valid times, snow (10, NY, NX), ice (10, NY, NX)) with NaN where missing   (nowcast.py)
"""
import os, sys, io, json, time, zlib, pickle, argparse, datetime as dt
import concurrent.futures as cf
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import present as P
import outside

HOURS = 10
TILE = 64
WAIT_MIN = 35
GRID = {'lat0': float(P.LAT[0]), 'lon0': float(P.LON[0]), 'step': 0.04, 'ny': P.NY, 'nx': P.NX}
WANT = dict(P.HWANT, **P.HX)
CAT = ('prate', 'csnow', 'crain', 'cfrzr', 'cicep')


def log(*a):
    print(f'[{dt.datetime.now(dt.timezone.utc):%H:%M:%S}]', *a, flush=True)


def ranges(url, want):
    """byte ranges of the wanted messages of one HRRR file (as present.hrrr_fields and research/fzra_leads.one: the instantaneous categories)"""
    lines = [l.split(':') for l in P.http(url + '.idx', tries=1).decode().strip().split('\n')]
    rg = {}
    for i, l in enumerate(lines):
        tag = f'{l[3]}:{l[4]}'
        for k, w in want.items():
            if tag == w and k not in rg and (k not in CAT or 'ave' not in ':'.join(l[5:])):
                rg[k] = (int(l[1]), int(lines[i + 1][1]) - 1 if i + 1 < len(lines) else '')
    return rg


def url_of(run, fh):
    return f'{P.HRRR}/hrrr.{run:%Y%m%d}/conus/hrrr.t{run:%H}z.wrfsfcf{fh:02d}.grib2'


def complete(run, fhs):
    try:
        return all(all(k in ranges(url_of(run, fh), WANT) for k in WANT) for fh in fhs)
    except Exception as e:
        if outside.ours(e): raise
        return False


def pick_run(T, until):
    """the HRRR run started at T-1h, or T-2h; waits for T-1h until the deadline, then takes T-2h if that one is complete"""
    while True:
        for back in (1, 2):
            run = T - dt.timedelta(hours=back)
            fhs = [back + k for k in range(HOURS)]
            if complete(run, fhs):
                return run, fhs
            if dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) < until:
                break                                           # wait for the newer run before falling back
        if dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) >= until:
            return None, None
        time.sleep(30)


def fields(run, fh):
    """the model inputs from the HRRR (h_ names, as present.features) on the working grid for forecast hour fh"""
    import pygrib
    url = url_of(run, fh)
    rg = ranges(url, WANT)
    prev = ranges(url_of(run, fh - 1), {'frzr': 'FRZR:surface'}) if fh > 1 else {}
    jobs = [(url, k, r) for k, r in rg.items()] + [(url_of(run, fh - 1), 'frzr_prev', r) for r in prev.values()]
    with cf.ThreadPoolExecutor(6) as ex:
        msgs = dict(zip([j[1] for j in jobs], ex.map(lambda j: pygrib.fromstring(P.http(j[0], j[2])), jobs)))
    jj, ii, ok = P.hrrr_map(next(iter(msgs.values())))
    out = {}
    for k, g in msgs.items():
        v = np.ma.filled(g.values, np.nan).astype(np.float32)
        out['h_' + k] = np.where(ok, v[jj, ii], np.nan).astype(np.float32)
    if 'h_frzr_prev' in out:                                    # the amount of the last hour
        out['h_frzr'] = np.maximum(out['h_frzr'] - out.pop('h_frzr_prev'), 0).astype(np.float32)
    return out


def moved(p, th):
    return np.where(p < th, 0.5 * p / th, 0.5 + 0.5 * (p - th) / (1 - th)).astype(np.float32)


def apply(part, F, m):
    """a model of the file (snow_h or ice) at the cells of m -> probability moved so that its threshold is at 0.5; NaN elsewhere"""
    out = np.full((P.NY, P.NX), np.nan, np.float32)
    if m.any():
        X = np.column_stack([F[k][m].astype(np.float32) for k in part['features']])
        out[m] = moved(part['model'].predict_proba(X)[:, 1], part['threshold'])
    return out


def pack(planes):
    """(2, HOURS, NY, NX) values 0..1 or NaN -> grid.bin bytes and tile offsets"""
    q = np.where(np.isfinite(planes), np.rint(np.clip(planes, 0, 1) * 250), 255).astype(np.uint8)
    ty, tx = -(-P.NY // TILE), -(-P.NX // TILE)
    buf, offs = io.BytesIO(), [0]
    for a in range(ty):
        for b in range(tx):
            t = np.full((2, HOURS, TILE, TILE), 255, np.uint8)
            s = q[:, :, a * TILE:(a + 1) * TILE, b * TILE:(b + 1) * TILE]
            t[:, :, :s.shape[2], :s.shape[3]] = s
            buf.write(zlib.compress(t.tobytes(), 6)); offs.append(buf.tell())
    return buf.getvalue(), offs, tx


def load(meta, data):
    """grid.bin of one issue -> (valid times, snow, ice) on the working grid, NaN where missing"""
    T, tx, nh = meta['tile'], meta['tiles_x'], len(meta['valid'])
    out = np.full((2, nh, -(-P.NY // T) * T, tx * T), 255, np.uint8)
    o = meta['offsets']
    for k in range(len(o) - 1):
        a, b = divmod(k, tx)
        out[:, :, a * T:(a + 1) * T, b * T:(b + 1) * T] = np.frombuffer(zlib.decompress(data[o[k]:o[k + 1]]), np.uint8).reshape(2, nh, T, T)
    v = out[:, :, :P.NY, :P.NX].astype(np.float32)
    v = np.where(v == 255, np.nan, v / 250)
    return [dt.datetime.strptime(s, '%Y-%m-%dT%H:%MZ') for s in meta['valid']], v[0], v[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--model', required=True); ap.add_argument('--at')
    a = ap.parse_args()
    t0 = time.time()
    T = dt.datetime.strptime(a.at, '%Y%m%d%H') if a.at else dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0)
    M = pickle.load(open(a.model, 'rb'))
    S, I = M.get('snow_h'), M.get('ice')
    if not S or not I:
        log('the model file has no snow_h or ice model; nothing written'); return 1
    run, fhs = pick_run(T, T + dt.timedelta(minutes=WAIT_MIN))
    if run is None:
        raise outside.Late('no complete HRRR run (T-1h or T-2h)')
    log('HRRR run', f'{run:%Y-%m-%d %H}Z', 'forecast hours', fhs)
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    rep = P.station_reports(min(now, T + dt.timedelta(minutes=55)), M['stations'])
    if rep is None:
        raise outside.Late('no station reports')
    base = P.neighbor_fields(rep)
    LO, LA = np.meshgrid(P.LON, P.LAT)
    base['lon'] = LO.astype(np.float32); base['lat'] = LA.astype(np.float32)
    log('station reports', len(rep[0]))
    planes = np.full((2, HOURS, P.NY, P.NX), np.nan, np.float32)
    valid = []
    for k, fh in enumerate(fhs):
        F = dict(base); F.update(fields(run, fh)); F.update(P.profile_fields(F))
        m = np.isfinite(F['h_t2m']) & np.isfinite(F['h_psfc'])
        planes[0, k] = apply(S, F, m); planes[1, k] = apply(I, F, m)
        valid.append(run + dt.timedelta(hours=fh))
        log(f'{valid[-1]:%H}Z: snow at {(planes[0, k] >= 0.5).mean():.1%} of cells, icing at {(planes[1, k] >= 0.5).mean():.1%}')
    data, offs, tx = pack(planes)
    path = f'type/{T:%Y%m%d%H}'
    os.makedirs(os.path.join(a.out, path), exist_ok=True)
    open(os.path.join(a.out, path, 'grid.bin'), 'wb').write(data)
    meta = {'issue': f'{T:%Y-%m-%dT%H:00Z}', 'hrrr_run': f'{run:%Y-%m-%dT%H:00Z}', 'valid': [f'{v:%Y-%m-%dT%H:%MZ}' for v in valid],
            'grid': GRID, 'tile': TILE, 'tiles_x': tx, 'offsets': offs, 'models': {'snow': S.get('name'), 'ice': I.get('name')},
            'reports': int(len(rep[0])),
            'encoding': 'uint8, shape (2, hours, tile, tile): snow, then icing (freezing rain or ice pellets); probability moved so that the '
                        'decision threshold is at 0.5, times 250; 255 = no forecast. Cell (i, j) is centered at lat0 - step i, lon0 + step j'}
    json.dump(meta, open(os.path.join(a.out, path, 'meta.json'), 'w'))
    json.dump({'issue': meta['issue'], 'path': path}, open(os.path.join(a.out, 'type', 'latest.json'), 'w'))
    log(f'written {path}: {len(data) / 1e6:.1f} MB in {time.time() - t0:.0f} s')
    return 0


if __name__ == '__main__':
    sys.exit(outside.run(main))
