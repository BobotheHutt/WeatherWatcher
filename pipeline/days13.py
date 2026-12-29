#!/usr/bin/env python3
"""WeatherWatcher day 1 to 3 forecast of temperature, dew point and wind (four times a day), as tested in docs/RESEARCH.md sections 13d to 13f.

    temperature, dew point   the mean of the NBM and the official forecast, plus the MOS correction spread from the stations with MOS
                             (sigma 50 km, shrinkage 0.25): at each station with MOS, d = mean(NBM, official, GFS MOS) - (NBM + official) / 2.
                             NAM MOS, in the four-forecast mean of section 13d, ended on 2026-11-03; the version without it was tested the
                             same way and passes (section 13f, `research/mosspread.py mav`)
    wind                     the NBM plus the fixed adjustment by NBM wind speed, local hour and day (section 13e, pipeline/days13.json)
    highs and lows           the same for the day's maximum and minimum (section 13g): the mean of the NBM's TMAX / TMIN, the official maxt /
                             mint and GFS MOS's own maximum / minimum (X/N), as a correction to the mean of the first two, spread the same way.
                             Periods as in the official grids: maximum 12 to 00 UTC, minimum 00 to 12 UTC, the first three of each kind starting
                             at or after T. The file holds half the NBM's value plus the correction; the page shows official / 2 + value.
                             If these inputs are missing the periods are written as missing and the page keeps the official highs and lows.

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
    corr/days/YYYYmmddHH/grid.bin    tiles of 64 x 64 NBM grid points, zlib int16, tenths, -32768 missing: 3 variables x leads planes of
                                     64 x 64 (temperature and dew point: NBM / 2 + correction, deg F; wind: the adjusted NBM wind, kt), then
                                     6 planes for the highs and lows (meta 'hilo': maximum days 1 to 3, minimum days 1 to 3; NBM / 2 + correction)
    corr/days/YYYYmmddHH/meta.json   issue time, leads, grid (as corr/), tile offsets, inputs used
    corr/days/latest.json            pointer to the newest issue
    archive/days/YYYYmmddHH.npz      the station table for the daily scoring (pipeline/score13.py), at every station of FILE (config/stations.json),
                                     leads x stations: the NBM, the official forecast (temperature, dew point, wind), the published forecast at
                                     the station's grid point (pub_*: official / 2 + the file's value, and the wind), and for temperature and dew
                                     point the same with the correction from the other MOS stations only (loo_*: what a place without MOS gets);
                                     the same for the highs and lows (*_hilo, 6 periods x stations, period starts in hilo_start)
Nothing is written, and the exit code is 1, if the NBM or the official forecast is missing.
"""
import sys, os, re, json, time, itertools, zlib, argparse, urllib.parse, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import numpy as np, cv2, pygrib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C
import shelf

TILE = 64
SCALE = 10.0
LEADS = tuple(range(12, 79, 3))
NBM_LAG = 3
F_STEP = 8                                 # the correction field on every 8th NBM point (20 km), then bilinear to 2.5 km
SIGMA, SHRINK = 50.0, 0.25                 # chosen on the development dates (RESEARCH.md section 13f), the same for both variables
NDFD = 'https://noaa-ndfd-pds.s3.amazonaws.com'
NDFD_FILES = {'temp': ('temp', 'YEUZ98'), 'dpt': ('td', 'YFUZ98'), 'wind': ('wspd', 'YCUZ98'), 'mx': ('maxt', 'YGUZ98'), 'mn': ('mint', 'YHUZ98'),
              'mx97': ('maxt', 'YGUZ97'), 'mn97': ('mint', 'YHUZ97')}   # 97: days 4 to 7, which can hold the last period
KINDS = ('mx', 'mn')
H0 = {'mx': 12, 'mn': 0}                   # periods: maximum 12 to 00 UTC, minimum 00 to 12 UTC
IEM = 'https://mesonet.agron.iastate.edu/api/1/mos.json'
MOS_COL = {'temp': 'tmp', 'dpt': 'dpt', 'wind': 'wsp'}
MOS_MIN = 15                               # minutes for the MOS service, when the gatherer has not saved the run: 3 to 7 is usual
WAIT_MIN = 40                              # wait for a late NBM file until T+40 min


def log(*a):
    print(f'[{time.strftime("%H:%M:%S")}]', *a, flush=True)


def windows(T, kind):
    """start times of the first three periods of a kind that start at or after T"""
    s = T.replace(hour=H0[kind], minute=0)
    if s < T:
        s += dt.timedelta(days=1)
    return [s + dt.timedelta(days=k) for k in range(3)]


def periods(T):
    return [(kind, s) for kind in KINDS for s in windows(T, kind)]


def nbm(R, L, until, names=None):
    url = f'{C.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{L + NBM_LAG:03d}.co.grib2'
    while True:
        try:
            return C.messages(url, names or C.NBM_NAMES)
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


def ndfd_hilo(T, slat, slon):
    """official maximum and minimum at the stations for the 6 periods (deg F); NaN where missing"""
    P = periods(T)
    out = np.full((len(P), len(slat)), np.nan, np.float32)
    used = {}
    for kind, f in [(k, f) for k in KINDS for f in (k, k + '97')]:
        want = windows(T, kind)
        if f != kind and not any(np.isnan(out[P.index((kind, s))]).all() for s in want):
            continue
        t, key = ndfd_key(f, T); used[f] = t
        p = os.path.join(os.environ.get('RUNNER_TEMP', '/tmp'), f'ndfd_{f}.grb')
        open(p, 'wb').write(C.http(f'{NDFD}/{key}', timeout=600))
        idx = npts = None
        for m in pygrib.open(p):
            if idx is None:
                la, lo = m.latlons(); idx = C.nearest(la, lo, slat, slon); npts = la.size
            s = m.validDate                                 # the period's start or its end, depending on the message
            if s not in want and s - dt.timedelta(hours=12) in want:
                s -= dt.timedelta(hours=12)
            if s in want and m.values.size == npts:
                k = P.index((kind, s))
                if np.isnan(out[k]).all():
                    x = np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 9000), np.nan).ravel()[idx]
                    out[k] = (x - 273.15) * 1.8 + 32
        os.remove(p)
    return used, out


def mos(model, run, ids, T):
    """{var: array (leads, stations)} of one MOS run: what the gatherer saved of it (pipeline/gather.py), and the stations it does not have from the IEM service, six per request (its limit); NaN where missing. The service is asked
    for MOS_MIN minutes at most: on 2026-12-28 it was so slow that the job was cut off at 40, and there was no forecast at all. A station without MOS has no correction of its own"""
    out = {v: np.full((len(LEADS), len(ids)), np.nan, np.float32) for v in MOS_COL}
    nx = {}                                                # MOS maximum / minimum by valid time (00 UTC: maximum, 12 UTC: minimum)
    pos = {s: j for j, s in enumerate(ids)}

    saved, known = shelf.mos(run, C.http); until = time.time() + MOS_MIN * 60; late = [0]

    def get(chunk):
        if time.time() > until: late[0] += 1; return None
        q = '&'.join(f'station={s}' for s in chunk) + f'&model={model}&runtime={run:%Y-%m-%dT%H:%M}Z'
        try:
            return json.loads(C.http(f'{IEM}?{q}', tries=2, timeout=40)).get('data', [])
        except Exception as e:
            return [] if '404' in str(e) else None
    ask = [i for i in ids if i not in known]; chunks = [ask[a:a + 6] for a in range(0, len(ask), 6)]
    bad = 0
    with ThreadPoolExecutor(3) as ex:
        for rows in itertools.chain([saved], ex.map(get, chunks)):
            if rows is None:
                bad += 1; continue
            for r in rows:
                V = dt.datetime.strptime(r['ftime_utc'][:16], '%Y-%m-%dT%H:%M')
                L = round((V - T).total_seconds() / 3600)
                x = r.get('n_x')
                if x is not None and float(x) < 900 and r['station'] in pos:
                    nx.setdefault(V, np.full(len(ids), np.nan, np.float32))[pos[r['station']]] = float(x)
                if L in LEADS and r['station'] in pos:
                    for v, c in MOS_COL.items():
                        x = r.get(c)
                        if x is not None and float(x) < 900:
                            out[v][LEADS.index(L), pos[r['station']]] = float(x)
    have = int(np.isfinite(out['temp']).any(0).sum())
    log(model, 'MOS run', run, 'stations', have, 'of', len(ids), 'failed requests', bad, f'({late[0]} not asked: out of time)' if late[0] else '', 'asked of Iowa:', len(ask))
    return out, have, nx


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
    saved = shelf.first()                                  # what the gatherer saved is read first, NOAA for the rest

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
    mav, n_mav, mav_nx = mos('GFS', mav_run, ids, T)

    # highs and lows: the NBM's TMAX / TMIN, the official maxt / mint and MOS X/N for the 6 periods; missing inputs leave them missing
    P = periods(T)
    hl_nbm = hl_off = None
    try:
        names = []
        for kind, s in P:
            L = round((s + dt.timedelta(hours=12) - R).total_seconds() / 3600)
            names.append((L, f":{'TMAX' if kind == 'mx' else 'TMIN'}:2 m above ground:{L - 12}-{L} hour {'max' if kind == 'mx' else 'min'} fcst:"))
        until2 = max(until, time.time() + 60)
        with ThreadPoolExecutor(6) as ex:
            got = list(ex.map(lambda x: nbm(R, x[0] - NBM_LAG, until2, [x[1]]), names))
        if any(g is None for g in got):
            raise RuntimeError('NBM maximum / minimum incomplete')
        hl_nbm = np.array([np.ma.filled(np.ma.asarray((g[0].values - 273.15) * 1.8 + 32, np.float32), np.nan) for g in got], np.float32)
        ndfd_t['hilo'], hl_off_all = ndfd_hilo(T, alat, alon)
        hl_off = hl_off_all[:, m_idx]
        log('highs and lows: official files', {k: str(t) for k, t in ndfd_t['hilo'].items()})
    except Exception as e:
        log('highs and lows missing (written as missing):', str(e)[-100:])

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

    # highs and lows: the same correction, from MOS X/N
    out_hl = np.full((len(P),) + shape, -32768, np.int16)
    if hl_nbm is not None:
        nb_s = hl_nbm.reshape(len(P), -1)[:, s_n]
        mx = np.array([mav_nx.get(s + dt.timedelta(hours=12), np.full(len(ids), np.nan, np.float32)) for _, s in P])
        blend = (nb_s + hl_off) / 2
        d = (nb_s + hl_off + mx) / 3 - blend
        has = np.isfinite(d)
        stats['hilo'] = {'stations_with_correction': has.sum(1).tolist(),
                         'mean_station_correction': [round(float(np.nanmean(x)), 3) if np.isfinite(x).any() else None for x in d]}
        for k in range(len(P)):
            num = W @ np.where(has[k], d[k], 0).astype(np.float32)
            den = W @ has[k].astype(np.float32)
            c = up((num / (den + SHRINK)).reshape(fshape))
            x = (hl_nbm[k] / 2 + c) * SCALE
            out_hl[k] = np.where(np.isfinite(x), np.clip(np.round(x), -32767, 32767), -32768)
        log('highs and lows: stations with a correction', has.sum(1).tolist())
        dz = np.where(has, d, 0).astype(np.float32)
        c_loo = (dz @ W2.T) / (has.astype(np.float32) @ W2.T + SHRINK)
        table['nbm_hilo'] = hl_nbm.reshape(len(P), -1)[:, a_n]
        table['official_hilo'] = hl_off_all
        table['loo_hilo'] = (table['nbm_hilo'] + hl_off_all) / 2 + c_loo
        x = out_hl.reshape(len(P), -1)[:, a_n]
        table['pub_hilo'] = np.where(x == -32768, np.nan, hl_off_all / 2 + x / SCALE)
        del hl_nbm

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
                t = np.full((len(C.VARS) * len(LEADS) + len(P), TILE, TILE), -32768, np.int16)
                blk = out[:, :, j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE]
                t[:len(C.VARS) * len(LEADS), :blk.shape[2], :blk.shape[3]] = blk.reshape(-1, blk.shape[2], blk.shape[3])
                blk = out_hl[:, j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE]
                t[len(C.VARS) * len(LEADS):, :blk.shape[1], :blk.shape[2]] = blk
                bb = zlib.compress(t.tobytes(), 6)
                offsets.append(pos); fh.write(bb); pos += len(bb)
    offsets.append(pos)
    g = g0
    meta = {
        'issue': T.strftime('%Y-%m-%dT%H:00Z'), 'nbm_run': R.strftime('%Y-%m-%dT%H:00Z'),
        'gfs_mos_run': mav_run.strftime('%Y-%m-%dT%H:00Z'),
        'official_files': {v: t.strftime('%Y-%m-%dT%H:%MZ') for v, t in ndfd_t.items() if v != 'hilo'},
        'official_hilo_files': {k: t.strftime('%Y-%m-%dT%H:%MZ') for k, t in ndfd_t.get('hilo', {}).items()}, 'mos_stations': n_mav,
        'leads_h': list(LEADS),
        'vars': {'temp': 'deg F x 10: NBM / 2 + correction; the forecast is official / 2 + value',
                 'dpt': 'deg F x 10: NBM / 2 + correction; the forecast is official / 2 + value', 'wind': 'kt x 10: the forecast'},
        'hilo': [{'kind': 'max' if kind == 'mx' else 'min', 'start': s.strftime('%Y-%m-%dT%H:00Z'),
                  'end': (s + dt.timedelta(hours=12)).strftime('%Y-%m-%dT%H:00Z')} for kind, s in P],
        'hilo_value': 'deg F x 10: NBM / 2 + correction; the high (low) is official / 2 + value; planes after the 3 x leads planes',
        'missing': -32768,
        'grid': {'proj': 'lcc', 'nx': int(nx), 'ny': int(ny), 'dx_m': float(g['DxInMetres']), 'dy_m': float(g['DyInMetres']),
                 'lat1': float(g['latitudeOfFirstGridPointInDegrees']), 'lon1': float(g['longitudeOfFirstGridPointInDegrees']),
                 'lov': float(g['LoVInDegrees']), 'latin1': float(g['Latin1InDegrees']), 'latin2': float(g['Latin2InDegrees']),
                 'lad': float(g['LaDInDegrees']), 'radius_m': float(g.projparams.get('R', g.projparams.get('a', 6371229.0))),
                 'j_scans_positively': int(g['jScansPositively']), 'first_point_is_row_0': True},
        'tile': TILE, 'tiles_x': tx, 'tiles_y': ty, 'tile_dtype': 'int16 little-endian', 'tile_shape': [len(C.VARS) * len(LEADS) + len(P), TILE, TILE],
        'offsets': offsets, 'stats': stats, 'read': {**saved.n, 'why': saved.why},
        'method': 'Days 1 to 3: NBM and official mean plus spread MOS correction, also for highs and lows; wind NBM plus fixed adjustment '
                  '(docs/RESEARCH.md 13d to 13g)',
    }
    json.dump(meta, open(os.path.join(a.out, key, 'meta.json'), 'w'), separators=(',', ':'))
    json.dump({'issue': meta['issue'], 'path': key, 'written': now.strftime('%Y-%m-%dT%H:%M:%SZ')},
              open(os.path.join(a.out, 'corr', 'days', 'latest.json'), 'w'))
    ak = f'archive/days/{T:%Y%m%d%H}.npz'
    os.makedirs(os.path.join(a.out, 'archive', 'days'), exist_ok=True)
    np.savez_compressed(os.path.join(a.out, ak), issue=T.strftime('%Y%m%d%H'), leads=np.array(LEADS),
                        hilo_start=np.array([f'{kind} {s:%Y%m%d%H}' for kind, s in P]),
                        **{k: np.asarray(v, np.float32) for k, v in table.items()})
    log(saved.said())
    log('written', key, 'grid.bin', round(pos / 1e6, 1), 'MB', ak)


if __name__ == '__main__':
    main()
