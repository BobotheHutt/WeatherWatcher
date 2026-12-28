#!/usr/bin/env python3
"""WeatherWatcher next-12-hours correction of temperature, dew point and wind (hourly).

Starts from NOAA's National Blend of Models (NBM) and corrects it with the errors the NBM and the HRRR show at weather stations right now,
using the trained model of docs/RESEARCH.md sections 5 to 9 (the "between stations, no location" model; see corrlib.py).

    python pipeline/hourly.py OUT_DIR --models DIR --stations FILE [--at YYYYmmddHH]

Inputs: the station reports nearest T (aviationweather.gov), the NBM run started at T-2h and the HRRR run started at T-1h
(NOAA open data on AWS; only the needed GRIB messages are fetched). T is the whole hour; the job runs at about T+10 min.

Steps: current errors at the stations; their Gaussian-weighted fields on a 20 km grid; predictors on a 5 km grid (every second NBM point); the
model's correction for each lead; the correction added to the NBM at its full 2.5 km resolution (bilinear), so terrain detail is kept.

Output in OUT_DIR, laid out as the keys in the R2 bucket:
    corr/YYYYmmddHH/grid.bin    the corrected forecast, T+1h to T+12h, in tiles of 64 x 64 NBM grid points; each tile is zlib-compressed
                                int16, shape (3 variables, 12 leads, 64, 64): temperature and dew point in tenths of deg F, wind in tenths
                                of kt; -32768 where missing
    corr/YYYYmmddHH/base.bin    the model for the values now (pipeline/now.py), T to T+3h: 0.8 NBM + 0.2 HRRR, in the same tiles, 4 hours each
    corr/YYYYmmddHH/meta.json   issue time, grid (Lambert conformal, from the NBM file), tile offsets, the model used
    corr/latest.json            pointer to the newest issue
    archive/YYYY/mm/dd/HH.npz   the station table of this hour (observations at T, NBM and HRRR at the stations for T to T+12h, cloud cover):
                                and the published forecast at the stations (the value of grid.bin at each station's nearest grid point, T+1h to
                                T+12h, NaN where missing), and base.bin at the stations (base_*): the weekly training reads these, and score.py scores the published forecast with them
A model file still missing at T+32 min (NOAA's copy to the bucket sometimes runs late) leaves only that forecast hour out: it is written as
missing (the page then keeps the NWS value for that hour) and listed in meta.json. Nothing is written, and the last issue stays (outside.py), only without the
files for T itself, with fewer than 6 of the 12 hours, or with too few observations.
"""
import sys, os, io, gzip, json, time, zlib, argparse, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import numpy as np, cv2, joblib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C
import outside

TILE = 64
G_STEP, F_STEP = 2, 8                     # predictors every 2nd NBM point (5 km), station fields every 8th (20 km)
SCALE = 10.0
WAIT_MIN = 32                             # wait for late model files until T+32 min (the job starts at about T+10 min)
NOW_LEADS, NOW_HRRR = 4, 0.2              # the model for the values now: hours T to T+3h, the HRRR's share (docs/RESEARCH.md section 52)
MIN_LEADS = 6                             # publish only with at least this many of the 12 hours; otherwise the previous issue stays


def log(*a):
    print(f'[{time.strftime("%H:%M:%S")}]', *a, flush=True)


def patient(fun, urls, names, until):
    """messages of a file that may not be published yet: NOAA's copy to the bucket sometimes runs late (an HRRR file 27 minutes after T
    on 2026-12-06; the 23 UTC HRRR run's files after midnight about 50 minutes late every night), so each place in urls is tried in turn
    (the AWS copy, then NOMADS for the HRRR), again every 30 s until the deadline; then None (that lead is left out)"""
    urls = [urls] if isinstance(urls, str) else urls
    while True:
        for k, url in enumerate(urls):
            try:
                out = fun(url, names)
                if k:
                    log('from the second source:', url.split('/')[2], url.rsplit('/', 1)[-1])
                return out
            except Exception as e:
                if outside.ours(e): raise
                err = e
        if time.time() > until:
            log('left out:', urls[0].rsplit('/', 1)[-1], '-', str(err)[-60:])
            return None
        time.sleep(30)


def fetch_models(T):
    """NBM (T-2h) and HRRR (T-1h) messages for leads 0..12, fetched in parallel; a file still missing WAIT_MIN minutes after T is None"""
    ni, hi = T - dt.timedelta(hours=C.NLAG), T - dt.timedelta(hours=C.HLAG)
    until = max((T + dt.timedelta(minutes=WAIT_MIN)).replace(tzinfo=dt.timezone.utc).timestamp(), time.time() + 60)
    with ThreadPoolExecutor(2 * len(C.LEADS)) as ex:
        n = [ex.submit(patient, C.messages, C.nbm_url(ni, L), C.NBM_NAMES, until) for L in C.LEADS]
        h = [ex.submit(patient, C.messages, C.hrrr_urls(hi, L), C.HRRR_NAMES, until) for L in C.LEADS]
        return ni, hi, [f.result() for f in n], [f.result() for f in h]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--models', required=True); ap.add_argument('--stations', required=True); ap.add_argument('--at')
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    T = dt.datetime.strptime(a.at, '%Y%m%d%H') if a.at else now.replace(minute=0, second=0, microsecond=0)
    st = json.load(open(a.stations))
    slat = np.array([s['lat'] for s in st]); slon = np.array([s['lon'] for s in st])
    meta_m = json.load(open(os.path.join(a.models, 'meta.json')))
    models = {v: joblib.load(os.path.join(a.models, f'{v}.joblib')) for v in C.VARS}
    vmeta = meta_m.get('vars') or {}
    hours = {v: C.model_hour(T.hour, (vmeta.get(v) or {}).get('hours', meta_m['hours'])) for v in C.VARS}
    hour = hours['temp']
    log('issue', T, 'model hours', hours, 'model', meta_m.get('trained'))

    obs = C.fetch_obs(st, T)
    nobs = {v: int(np.isfinite(obs[v]).sum()) for v in C.VARS}
    log('observations', nobs)
    if nobs['temp'] < 0.5 * len(st):
        raise outside.Late('too few observations at T')

    ni, hi, nmsg, hmsg = fetch_models(T)
    if nmsg[0] is None or hmsg[0] is None:
        raise outside.Late('no model values at T')
    have = [L for L in C.LEADS[1:] if nmsg[L] is not None and hmsg[L] is not None]
    missing = [L for L in C.LEADS[1:] if L not in have]
    log('models fetched: NBM', ni, 'HRRR', hi, '; hours left out:', missing or 'none')
    if len(have) < MIN_LEADS:
        raise outside.Late('too few forecast hours')
    g0 = nmsg[0][0]
    nlat, nlon = g0.latlons(); shape = nlat.shape
    hlat, hlon = hmsg[0][0].latlons()
    s_n = C.nearest(nlat, nlon, slat, slon); s_h = C.nearest(hlat, hlon, slat, slon)
    glat, glon = nlat[::G_STEP, ::G_STEP], nlon[::G_STEP, ::G_STEP]; gshape = glat.shape
    flat_, flon_ = nlat[::F_STEP, ::F_STEP], nlon[::F_STEP, ::F_STEP]; fshape = flat_.shape
    flon_ = np.where(flon_ > 180, flon_ - 360, flon_)
    h_g = C.nearest(hlat, hlon, glat.ravel(), glon.ravel())

    # per lead: {var: 2-D array}; a lead that is left out gets NaN everywhere (and NaN in the archive, which the training skips)
    nan_n = lambda: {k: np.full(shape, np.nan, np.float32) for k in C.VARS}
    nan_h = lambda: {k: np.full(hlat.shape, np.nan, np.float32) for k in C.VARS + ('tcdc',)}
    N = [C.nbm_fields(m) if m is not None else nan_n() for m in nmsg]
    H = [C.hrrr_fields(m) if m is not None else nan_h() for m in hmsg]
    del nmsg, hmsg
    filled = lambda x: np.ma.filled(np.ma.asarray(x, np.float32), np.nan)
    Nst = {v: np.array([filled(N[L][v]).ravel()[s_n] for L in C.LEADS]) for v in C.VARS}
    Hst = {v: np.array([H[L][v].ravel()[s_h] for L in C.LEADS]) for v in C.VARS}
    TCst = np.array([H[L]['tcdc'].ravel()[s_h] for L in C.LEADS])
    TCg = np.array([H[L]['tcdc'].ravel()[h_g] for L in C.LEADS])

    out = np.full((len(C.VARS), 12) + shape, -32768, np.int16)
    up = lambda x, shp: cv2.resize(x.astype(np.float32), (shp[1], shp[0]), interpolation=cv2.INTER_LINEAR)
    corrected, base = {}, np.full((len(C.VARS), NOW_LEADS) + shape, -32768, np.int16)
    for vi, v in enumerate(C.VARS):
        en, eh = C.current_errors(v, obs[v], Nst[v][0], Hst[v][0])
        f50n, d50 = C.field(slat, slon, en, 50, flat_.ravel(), flon_.ravel())
        f150n, _ = C.field(slat, slon, en, 150, flat_.ravel(), flon_.ravel())
        f50h, _ = C.field(slat, slon, eh, 50, flat_.ravel(), flon_.ravel())
        F = [up(x.reshape(fshape), gshape).ravel() for x in (f50n, f150n, f50h, d50)]
        Ng = [filled(N[L][v])[::G_STEP, ::G_STEP].ravel() for L in C.LEADS]
        Hg = [H[L][v].ravel()[h_g] for L in C.LEADS]
        res = []
        for L in C.LEADS[1:]:
            if L in missing:
                res.append(np.full(shape, np.nan, np.float32)); continue
            X = C.predictors(*F, Ng, Hg, TCg, hours[v], L)
            c = models[v].predict(X).astype(np.float32).reshape(gshape)
            full = filled(N[L][v]) + up(c, shape)
            res.append(full)
        corrected[v] = np.array(res)
        for L in range(NOW_LEADS):                    # the model for the values now (pipeline/now.py): 0.8 NBM + 0.2 HRRR at T to T+3h
            if L not in missing:
                x = (filled(N[L][v]) + NOW_HRRR * up((Hg[L] - Ng[L]).reshape(gshape), shape)) * SCALE
                base[vi, L] = np.where(np.isfinite(x), np.clip(np.round(x), -32767, 32767), -32768).astype(np.int16)
        L1 = have[0]
        log(v, 'stations with a current error', int(np.isfinite(en).sum()), f'mean correction at T+{L1}h', float(np.nanmean(res[L1 - 1] - filled(N[L1][v]))))
    corrected['wind'] = np.maximum(corrected['wind'], 0)
    corrected['dpt'] = np.minimum(corrected['dpt'], corrected['temp'])
    for vi, v in enumerate(C.VARS):
        x = corrected[v] * SCALE
        out[vi] = np.where(np.isfinite(x), np.clip(np.round(x), -32767, 32767), -32768).astype(np.int16)

    # tiles
    ny, nx = shape; ty, tx = -(-ny // TILE), -(-nx // TILE)

    def tiles(x):
        """x (variables, hours, ny, nx) as zlib-compressed tiles, with the offset of each and of the end"""
        blobs, offsets, pos = [], [], 0
        for j in range(ty):
            for i in range(tx):
                t = np.full(x.shape[:2] + (TILE, TILE), -32768, np.int16)
                blk = x[:, :, j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE]
                t[:, :, :blk.shape[2], :blk.shape[3]] = blk
                b = zlib.compress(t.tobytes(), 6)
                offsets.append(pos); blobs.append(b); pos += len(b)
        return blobs, offsets + [pos], pos
    blobs, offsets, pos = tiles(out)
    bblobs, boffsets, _ = tiles(base)
    key = f'corr/{T:%Y%m%d%H}'
    os.makedirs(os.path.join(a.out, key), exist_ok=True)
    with open(os.path.join(a.out, key, 'grid.bin'), 'wb') as f:
        for b in blobs:
            f.write(b)
    with open(os.path.join(a.out, key, 'base.bin'), 'wb') as f:
        for b in bblobs:
            f.write(b)
    g = g0
    meta = {
        'issue': T.strftime('%Y-%m-%dT%H:00Z'), 'nbm_run': ni.strftime('%Y-%m-%dT%H:00Z'), 'hrrr_run': hi.strftime('%Y-%m-%dT%H:00Z'),
        'leads_h': list(range(1, 13)), 'leads_missing_h': missing, 'vars': {'temp': 'deg F x 10', 'dpt': 'deg F x 10', 'wind': 'kt x 10'}, 'missing': -32768,
        'grid': {'proj': 'lcc', 'nx': int(nx), 'ny': int(ny), 'dx_m': float(g['DxInMetres']), 'dy_m': float(g['DyInMetres']),
                 'lat1': float(g['latitudeOfFirstGridPointInDegrees']), 'lon1': float(g['longitudeOfFirstGridPointInDegrees']),
                 'lov': float(g['LoVInDegrees']), 'latin1': float(g['Latin1InDegrees']), 'latin2': float(g['Latin2InDegrees']),
                 'lad': float(g['LaDInDegrees']), 'radius_m': float(g.projparams.get('R', g.projparams.get('a', 6371229.0))),
                 'j_scans_positively': int(g['jScansPositively']), 'first_point_is_row_0': True},
        'tile': TILE, 'tiles_x': tx, 'tiles_y': ty, 'tile_dtype': 'int16 little-endian', 'tile_shape': [len(C.VARS), 12, TILE, TILE],
        'offsets': offsets, 'base_hours': NOW_LEADS, 'base_offsets': boffsets, 'observations': nobs, 'model': meta_m.get('trained'), 'model_hour': hour, 'model_hours': hours,
        'method': 'NBM corrected with current station errors (docs/RESEARCH.md sections 5 to 9)',
    }
    json.dump(meta, open(os.path.join(a.out, key, 'meta.json'), 'w'), separators=(',', ':'))
    json.dump({'issue': meta['issue'], 'path': key, 'written': now.strftime('%Y-%m-%dT%H:%M:%SZ')},
              open(os.path.join(a.out, 'corr', 'latest.json'), 'w'))
    ak = f'archive/{T:%Y/%m/%d/%H}.npz'
    os.makedirs(os.path.dirname(os.path.join(a.out, ak)), exist_ok=True)
    pub = out.reshape(len(C.VARS), 12, -1)[:, :, s_n]          # the published values at the stations, as the page reads them
    pub = np.where(pub == -32768, np.nan, pub / SCALE).astype(np.float32)
    bst = base.reshape(len(C.VARS), NOW_LEADS, -1)[:, :, s_n]
    bst = np.where(bst == -32768, np.nan, bst / SCALE).astype(np.float32)
    np.savez_compressed(os.path.join(a.out, ak), issue=T.strftime('%Y%m%d%H'), **{f'base_{v}': bst[vi] for vi, v in enumerate(C.VARS)},
                        **{f'obs_{v}': obs[v] for v in C.VARS}, **{f'nbm_{v}': Nst[v] for v in C.VARS},
                        **{f'hrrr_{v}': Hst[v] for v in C.VARS}, tcdc=TCst,
                        **{f'corr_{v}': pub[vi] for vi, v in enumerate(C.VARS)}, model=str(meta_m.get('trained')))
    log('written', key, 'grid.bin', round(pos / 1e6, 1), 'MB', ak)


if __name__ == '__main__':
    outside.run(main)
