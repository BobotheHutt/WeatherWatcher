#!/usr/bin/env python3
"""WeatherWatcher day 1 to 3 forecast of temperature, dew point and wind (four times a day), as tested in docs/RESEARCH.md sections 13d to 13f.

    temperature, dew point   the mean of the NBM and the official forecast, plus the MOS correction spread from the stations with MOS
                             (sigma 50 km, shrinkage 0.25): at each station with MOS, d = mean(NBM, official, GFS MOS) - (NBM + official) / 2.
                             NAM MOS, in the four-forecast mean of section 13d, ended on 2026-11-03; the version without it was tested the
                             same way and passes (section 13f, `research/mosspread.py mav`)
    wind                     the NBM plus the fixed adjustment by NBM wind speed, local hour and day (section 13e, pipeline/days13.json)

The official forecast is the one the visitor's page already has (the NWS gridpoint forecast), so for temperature and dew point the file holds
half the NBM plus the correction, and the page shows official / 2 + value; where the official forecast is missing the page keeps its own value.
The official forecast enters here only at the MOS stations, to form d.

    python pipeline/days13.py OUT_DIR --config pipeline/days13.json --stations FILE [--at YYYYmmddHH]

Issue times T: 03, 09, 15 and 21 UTC (the job starts at about T+20 min). Inputs, at the ages used in the research:
  NBM       the run started at T-3h, valid T+12h to T+78h every 3 hours (the 3-hourly steps past 36 hours line up with these runs only)
  official  the newest NDFD files (temperature, dew point, wind speed) named at least 10 minutes before T, at the MOS stations
  GFS MOS   the run started at T-9h (Iowa Environmental Mesonet MOS service; NCEP's server refuses this kind of client)
Where GFS MOS is missing at a lead (it ends at T+63h), d is missing and the correction is 0, so the forecast is the mean of the NBM and the
official forecast, as in the test.

Output in OUT_DIR, laid out as the keys in the R2 bucket (under corr/, so the bucket's 1-day lifecycle rule removes old issues):
    corr/days/YYYYmmddHH/grid.bin    tiles of 64 x 64 NBM grid points, zlib int16, shape (3 variables, leads, 64, 64), tenths;
                                     temperature and dew point: NBM / 2 + correction (deg F); wind: the adjusted NBM wind (kt); -32768 missing
    corr/days/YYYYmmddHH/meta.json   issue time, leads, grid (as corr/), tile offsets, inputs used
    corr/days/latest.json            pointer to the newest issue
    archive/days/YYYYmmddHH.npz      the station table for the daily scoring (pipeline/score13.py), at every station of FILE (config/stations.json),
                                     leads x stations: the NBM, the official forecast (temperature, dew point, wind), the published forecast at
                                     the station's grid point (pub_*: official / 2 + the file's value, and the wind), and for temperature and dew
                                     point the same with the correction from the other MOS stations only (loo_*: what a place without MOS gets)
Nothing is written, and the exit code is 1, if the NBM or the official forecast is missing.
"""
import sys, os, re, json, time, zlib, argparse, urllib.parse, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import numpy as np, cv2, pygrib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C

TILE = 64
SCALE = 10.0
LEADS = tuple(range(12, 79, 3))
NBM_LAG = 3
F_STEP = 8                                 # the correction field on every 8th NBM point (20 km), then bilinear to 2.5 km
SIGMA, SHRINK = 50.0, 0.25                 # chosen on the development dates (RESEARCH.md section 13f), the same for both variables
NDFD = 'https://noaa-ndfd-pds.s3.amazonaws.com'
NDFD_FILES = {'temp': ('temp', 'YEUZ98'), 'dpt': ('td', 'YFUZ98'), 'wind': ('wspd', 'YCUZ98')}
IEM = 'https://mesonet.agron.iastate.edu/api/1/mos.json'
MOS_COL = {'temp': 'tmp', 'dpt': 'dpt', 'wind': 'wsp'}
WAIT_MIN = 40                              # wait for a late NBM file until T+40 min


def log(*a):
    print(f'[{time.strftime("%H:%M:%S")}]', *a, flush=True)


def nbm(R, L, until):
    url = f'{C.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{L + NBM_LAG:03d}.co.grib2'
    while True:
        try:
            return C.messages(url, C.NBM_NAMES)
        except Exception as e:
            if time.time() > until:
                log('NBM missing:', url.rsplit('/', 1)[-1], str(e)[-60:]); return None
            time.sleep(30)


def ndfd_key(var, T):
    """the newest NDFD file of a variable named at least 10 minutes before T"""
    folder, wmo = NDFD_FILES[var]
    best = None
    for day in (T.date() - dt.timedelta(days=1), T.date()):
        tok = ''
        while True:
            x = C.http(f'{NDFD}/?list-type=2&prefix=wmo/{folder}/{day:%Y/%m/%d}/&max-keys=1000{tok}').decode()
            for k in re.findall(r'<Key>([^<]*)</Key>', x):
                m = re.search(wmo + r'_KWBN_(\d{12})$', k)
                if m:
                    t = dt.datetime.strptime(m.group(1), '%Y%m%d%H%M')
                    if t <= T - dt.timedelta(minutes=10) and (best is None or t > best[0]):
                        best = (t, k)
            n = re.search(r'<NextContinuationToken>([^<]*)<', x)
            if not n:
                break
            tok = '&continuation-token=' + urllib.parse.quote(n.group(1))
    return best


def ndfd_at(var, T, slat, slon):
    """official forecast at the stations for each lead, deg F or kt (its own 2.5 km grid: the same size as the NBM's, but not the same points)"""
    t, key = ndfd_key(var, T)
    out = np.full((len(LEADS), len(slat)), np.nan, np.float32)
    idx = npts = None
    p = os.path.join(os.environ.get('RUNNER_TEMP', '/tmp'), f'ndfd_{var}.grb')
    open(p, 'wb').write(C.http(f'{NDFD}/{key}', timeout=600))
    for m in pygrib.open(p):
        if idx is None:
            la, lo = m.latlons(); idx = C.nearest(la, lo, slat, slon); npts = la.size
        L = round((m.validDate - T).total_seconds() / 3600)
        if L in LEADS and m.values.size == npts:       # points outside the forecast area carry 9999
            x = np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 9000), np.nan).ravel()[idx]
            out[LEADS.index(L)] = (x - 273.15) * 1.8 + 32 if var != 'wind' else x * C.KT
    os.remove(p)
    return t, out


def mos(model, run, ids, T):
    """{var: array (leads, stations)} of one MOS run from the IEM service, six stations per request (its limit); NaN where missing"""
    out = {v: np.full((len(LEADS), len(ids)), np.nan, np.float32) for v in MOS_COL}
    pos = {s: j for j, s in enumerate(ids)}

    def get(chunk):
        q = '&'.join(f'station={s}' for s in chunk) + f'&model={model}&runtime={run:%Y-%m-%dT%H:%M}Z'
        try:
            return json.loads(C.http(f'{IEM}?{q}', tries=3, timeout=60)).get('data', [])
        except Exception as e:
            return [] if '404' in str(e) else None
    chunks = [ids[a:a + 6] for a in range(0, len(ids), 6)]
    bad = 0
    with ThreadPoolExecutor(3) as ex:
        for rows in ex.map(get, chunks):
            if rows is None:
                bad += 1; continue
            for r in rows:
                V = dt.datetime.strptime(r['ftime_utc'][:16], '%Y-%m-%dT%H:%M')
                L = round((V - T).total_seconds() / 3600)
                if L in LEADS and r['station'] in pos:
                    for v, c in MOS_COL.items():
                        x = r.get(c)
                        if x is not None and float(x) < 900:
                            out[v][LEADS.index(L), pos[r['station']]] = float(x)
    have = int(np.isfinite(out['temp']).any(0).sum())
    log(model, 'MOS run', run, 'stations', have, 'of', len(ids), 'failed requests', bad)
    return out, have


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--config', required=True); ap.add_argument('--stations', required=True); ap.add_argument('--at')
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    if a.at:
        T = dt.datetime.strptime(a.at, '%Y%m%d%H')
    else:
        T = now.replace(minute=0, second=0, microsecond=0)
        T -= dt.timedelta(hours=(T.hour - 3) % 6)
    cfg = json.load(open(a.config))
    R = T - dt.timedelta(hours=NBM_LAG)
    mav_run = T - dt.timedelta(hours=9)
    log('issue', T, 'NBM run', R, 'GFS MOS', mav_run)

    until = max((T + dt.timedelta(minutes=WAIT_MIN)).replace(tzinfo=dt.timezone.utc).timestamp(), time.time() + 60)
    with ThreadPoolExecutor(8) as ex:
        fut = [ex.submit(nbm, R, L, until) for L in LEADS]
        msgs = [f.result() for f in fut]
    if any(m is None for m in msgs):
        log('NBM incomplete; nothing written'); sys.exit(1)
    g0 = msgs[0][0]
    nlat, nlon = g0.latlons(); shape = nlat.shape; npts = nlat.size
    nlon = np.where(nlon > 180, nlon - 360, nlon)
    N = {v: np.empty((len(LEADS),) + shape, np.float32) for v in C.VARS}
    for i, m in enumerate(msgs):
        f = C.nbm_fields(m)
        for v in C.VARS:
            N[v][i] = np.ma.filled(np.ma.asarray(f[v], np.float32), np.nan)
    del msgs
    log('NBM fetched', len(LEADS), 'leads')

    ids = [s[0] for s in cfg['mos']['stations']]
    slat = np.array([s[1] for s in cfg['mos']['stations']]); slon = np.array([s[2] for s in cfg['mos']['stations']])
    st = json.load(open(a.stations))
    alat = np.array([x['lat'] for x in st]); alon = np.array([x['lon'] for x in st])
    a_n = C.nearest(nlat, nlon, alat, alon)
    stpos = {'K' + x['id']: j for j, x in enumerate(st)}
    keep = [k for k, s_ in enumerate(ids) if s_ in stpos]                  # MOS stations that are in the station list (all of them, as built)
    ids, slat, slon = [ids[k] for k in keep], slat[keep], slon[keep]
    m_idx = np.array([stpos[s_] for s_ in ids])
    s_n = a_n[m_idx]
    off_all, ndfd_t = {}, {}
    for v in C.VARS:
        try:
            ndfd_t[v], off_all[v] = ndfd_at(v, T, alat, alon)
        except Exception as e:
            if v != 'wind':
                log('official forecast missing:', v, str(e)[-80:]); sys.exit(1)
            log('official wind missing (scoring only):', str(e)[-80:]); off_all[v] = np.full((len(LEADS), len(st)), np.nan, np.float32)
    off = {v: off_all[v][:, m_idx] for v in ('temp', 'dpt')}
    log('official forecast files', {v: str(t) for v, t in ndfd_t.items()})
    mav, n_mav = mos('GFS', mav_run, ids, T)

    # correction field: weights from the 20 km points to the MOS stations, once
    flat, flon = nlat[::F_STEP, ::F_STEP], nlon[::F_STEP, ::F_STEP]; fshape = flat.shape
    pl, po = flat.ravel()[:, None], flon.ravel()[:, None]
    W = np.empty((pl.shape[0], len(ids)), np.float32)
    for b in range(0, pl.shape[0], 4000):
        dx = (po[b:b + 4000] - slon[None]) * 111.32 * np.cos(np.radians(pl[b:b + 4000])); dy = (pl[b:b + 4000] - slat[None]) * 111.2
        W[b:b + 4000] = np.exp(-(dx * dx + dy * dy) / (2 * SIGMA * SIGMA))
    up = lambda x: cv2.resize(x.astype(np.float32), (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)

    out = np.full((len(C.VARS), len(LEADS)) + shape, -32768, np.int16)
    stats = {}
    # station table for the daily scoring: weights from every station to the MOS stations, the station's own MOS left out
    dx = (slon[None] - alon[:, None]) * 111.32 * np.cos(np.radians(alat[:, None])); dy = (slat[None] - alat[:, None]) * 111.2
    W2 = np.exp(-(dx * dx + dy * dy) / (2 * SIGMA * SIGMA)).astype(np.float32); W2[m_idx, np.arange(len(ids))] = 0
    table = {f'nbm_{v}': N[v].reshape(len(LEADS), -1)[:, a_n] for v in C.VARS}
    table.update({f'official_{v}': off_all[v] for v in C.VARS})
    for vi, v in enumerate(('temp', 'dpt')):
        nb_s = N[v].reshape(len(LEADS), -1)[:, s_n]
        blend = (nb_s + off[v]) / 2
        d = (nb_s + off[v] + mav[v]) / 3 - blend
        has = np.isfinite(d)
        stats[v] = {'stations_with_correction_by_lead': has.sum(1).tolist(),
                    'mean_station_correction_by_lead': [round(float(np.nanmean(x)), 3) if np.isfinite(x).any() else None for x in d]}
        for i in range(len(LEADS)):
            num = W @ np.where(has[i], d[i], 0).astype(np.float32)
            den = W @ has[i].astype(np.float32)
            c = up((num / (den + SHRINK)).reshape(fshape))
            x = (N[v][i] / 2 + c) * SCALE
            out[vi, i] = np.where(np.isfinite(x), np.clip(np.round(x), -32767, 32767), -32768)
        log(v, 'stations with a correction at', LEADS[0], 'h:', int(has[0].sum()), 'at', LEADS[-1], 'h:', int(has[-1].sum()))
        dz = np.where(has, d, 0).astype(np.float32)
        c_loo = (dz @ W2.T) / (has.astype(np.float32) @ W2.T + SHRINK)
        nb_a = table[f'nbm_{v}']
        table[f'loo_{v}'] = (nb_a + off_all[v]) / 2 + c_loo
        x = out[vi].reshape(len(LEADS), -1)[:, a_n]
        table[f'pub_{v}'] = np.where(x == -32768, np.nan, off_all[v] / 2 + x / SCALE)

    # wind: NBM plus the fixed table, by NBM speed, local hour and day
    tab = np.array(cfg['wind']['table'], np.float32)
    for i, L in enumerate(LEADS):
        V = T + dt.timedelta(hours=L)
        w = N['wind'][i]
        lh = ((V.hour + nlon / 15.0) % 24 // 3).astype(np.int64)
        b = np.clip(np.floor(np.nan_to_num(w)), 0, 25).astype(np.int64)
        g = 0 if L <= 24 else 1 if L <= 48 else 2
        x = np.maximum(w + tab[(b * 8 + lh) * 3 + g], 0) * SCALE
        out[2, i] = np.where(np.isfinite(x), np.clip(np.round(x), -32767, 32767), -32768)
    del N
    x = out[2].reshape(len(LEADS), -1)[:, a_n]
    table['pub_wind'] = np.where(x == -32768, np.nan, x / SCALE)

    ny, nx = shape; ty, tx = -(-ny // TILE), -(-nx // TILE)
    key = f'corr/days/{T:%Y%m%d%H}'
    os.makedirs(os.path.join(a.out, key), exist_ok=True)
    offsets, pos = [], 0
    with open(os.path.join(a.out, key, 'grid.bin'), 'wb') as fh:
        for j in range(ty):
            for i in range(tx):
                t = np.full((len(C.VARS), len(LEADS), TILE, TILE), -32768, np.int16)
                blk = out[:, :, j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE]
                t[:, :, :blk.shape[2], :blk.shape[3]] = blk
                bb = zlib.compress(t.tobytes(), 6)
                offsets.append(pos); fh.write(bb); pos += len(bb)
    offsets.append(pos)
    g = g0
    meta = {
        'issue': T.strftime('%Y-%m-%dT%H:00Z'), 'nbm_run': R.strftime('%Y-%m-%dT%H:00Z'),
        'gfs_mos_run': mav_run.strftime('%Y-%m-%dT%H:00Z'),
        'official_files': {v: t.strftime('%Y-%m-%dT%H:%MZ') for v, t in ndfd_t.items()}, 'mos_stations': n_mav,
        'leads_h': list(LEADS),
        'vars': {'temp': 'deg F x 10: NBM / 2 + correction; the forecast is official / 2 + value',
                 'dpt': 'deg F x 10: NBM / 2 + correction; the forecast is official / 2 + value', 'wind': 'kt x 10: the forecast'},
        'missing': -32768,
        'grid': {'proj': 'lcc', 'nx': int(nx), 'ny': int(ny), 'dx_m': float(g['DxInMetres']), 'dy_m': float(g['DyInMetres']),
                 'lat1': float(g['latitudeOfFirstGridPointInDegrees']), 'lon1': float(g['longitudeOfFirstGridPointInDegrees']),
                 'lov': float(g['LoVInDegrees']), 'latin1': float(g['Latin1InDegrees']), 'latin2': float(g['Latin2InDegrees']),
                 'lad': float(g['LaDInDegrees']), 'radius_m': float(g.projparams.get('R', g.projparams.get('a', 6371229.0))),
                 'j_scans_positively': int(g['jScansPositively']), 'first_point_is_row_0': True},
        'tile': TILE, 'tiles_x': tx, 'tiles_y': ty, 'tile_dtype': 'int16 little-endian', 'tile_shape': [len(C.VARS), len(LEADS), TILE, TILE],
        'offsets': offsets, 'stats': stats,
        'method': 'Days 1 to 3: NBM and official mean plus spread MOS correction; wind NBM plus fixed adjustment (docs/RESEARCH.md 13d to 13f)',
    }
    json.dump(meta, open(os.path.join(a.out, key, 'meta.json'), 'w'), separators=(',', ':'))
    json.dump({'issue': meta['issue'], 'path': key, 'written': now.strftime('%Y-%m-%dT%H:%M:%SZ')},
              open(os.path.join(a.out, 'corr', 'days', 'latest.json'), 'w'))
    ak = f'archive/days/{T:%Y%m%d%H}.npz'
    os.makedirs(os.path.join(a.out, 'archive', 'days'), exist_ok=True)
    np.savez_compressed(os.path.join(a.out, ak), issue=T.strftime('%Y%m%d%H'), leads=np.array(LEADS),
                        **{k: np.asarray(v, np.float32) for k, v in table.items()})
    log('written', key, 'grid.bin', round(pos / 1e6, 1), 'MB', ak)


if __name__ == '__main__':
    main()
