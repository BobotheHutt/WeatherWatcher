#!/usr/bin/env python3
"""Precipitation now, learned (docs/SYSTEM.md 3.2; docs/RESEARCH.md sections 16, 18 and 20).

A gradient-boosted classifier estimates, for every 4.4 km cell of the radar grid, whether precipitation is reaching the ground now. Its
inputs are what is available live at the radar's time; the training rows are station reports of present weather with the same inputs:
    radar      MRMS composite reflectivity at the cell's center (zpt), its maximum within 2 km (zat) and 10 km (znear); MRMS precipitation
               rate at the center and its maximum within 2 km; the MRMS precipitation flag at the center; snow in the flag within 2 km;
               the radar quality index; the height of the lowest radar beam above the ground (beam, a fixed grid)
    model      the HRRR run of an hour earlier at forecast hour 1 (its newest valid hour):
               precipitation rate, categorical snow, rain, freezing rain and ice pellets, total cloud, composite reflectivity, 2 m temperature
    stations   the latest report of each station within 75 minutes: the share reporting precipitation within 50 and 100 km, the share
               reporting snow within 100 km, the distance to the nearest station reporting precipitation (up to 300 km), the number of
               stations within 100 km; a station within 3 km of a cell is left out of that cell's inputs, as a station's own report is
               left out of its training row
    place      longitude, latitude
The output is written like the flag frames (nowcast.precip_outputs): codes 0 = no coverage, otherwise 1 + round(20 x value), where the
value is the probability moved so that the model's decision threshold falls at 0.5 (the page's PRECIP_SHARE), and carried along the radar
motion to 90 minutes.

    import present; present.build(...)              from nowcast.py
    python pipeline/present.py features ISO_TIME OUT.npz [STATIONS]   the inputs on the grid at a time (for checks)
    python pipeline/present.py static STATIONS OUT.npz      the fixed grids: ground height and beam height (STATIONS: research/premise
                                                            stations.json, which lists the radars)
"""
import os, io, re, gzip, csv, math, json, sys, time, pickle, datetime as dt, urllib.request
import concurrent.futures as cf
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import metars
import outside

MRMS = 'https://noaa-mrms-pds.s3.amazonaws.com'
HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
PROD = {'z': 'MergedReflectivityQCComposite_00.50', 'rate': 'PrecipRate_00.00', 'flag': 'PrecipFlag_00.00', 'rqi': 'RadarQualityIndex_00.00',
        'wbt': 'Model_WetBulbTemp_00.50'}
HK = ('prate', 'csnow', 'crain', 'cfrzr', 'cicep', 'tcdc', 'refc', 't2m')
HWANT = {'prate': 'PRATE:surface', 'csnow': 'CSNOW:surface', 'crain': 'CRAIN:surface', 'cfrzr': 'CFRZR:surface', 'cicep': 'CICEP:surface',
         'tcdc': 'TCDC:entire atmosphere', 'refc': 'REFC:entire atmosphere', 't2m': 'TMP:2 m above ground'}
HX = {'tsfc': 'TMP:surface', 'd2m': 'DPT:2 m above ground', 't1000': 'TMP:1000 mb', 't925': 'TMP:925 mb', 't850': 'TMP:850 mb',
      't700': 'TMP:700 mb', 'cpofp': 'CPOFP:surface', 'frzr': 'FRZR:surface', 'hgt0c': 'HGT:0C isotherm',
      'hgtfrz': 'HGT:highest tropospheric freezing level', 'psfc': 'PRES:surface'}     # the icing call's extra HRRR fields (research/fzra_data.py)
FEATS = ['zat', 'znear', 'zpt', 'rate', 'ratemax', 'flag', 'fsnow', 'rqi', 'beam', 'nb_p50', 'nb_p100', 'nb_s100', 'nb_dist', 'nb_n100',
         'lon', 'lat'] + ['h_' + k for k in HK]
PRECIP = ('DZ', 'RA', 'SN', 'SG', 'PL', 'GR', 'GS', 'UP')
NY, NX = 875, 1750                                   # 4.4 km working grid (nowcast.py); cell centers at 0.01 degree cells 4i+2, 4j+2
CY = np.arange(NY) * 4 + 2
CX = np.arange(NX) * 4 + 2
LAT = 54.995 - CY * 0.01
LON = -129.995 + CX * 0.01


def http(url, rng=None, tries=3, timeout=60):
    for k in range(tries):
        try:
            h = {'User-Agent': 'weatherwatcher'}
            if rng:
                h['Range'] = f'bytes={rng[0]}-{rng[1]}'
            return outside.open(urllib.request.Request(url, headers=h), timeout=timeout).read()
        except urllib.error.HTTPError as e:
            if e.code == 404 or k == tries - 1:
                raise
        except Exception:
            if k == tries - 1:
                raise
        time.sleep(1 + k)


def parse_wx(codes):
    """present weather -> (precipitating, snow, kind): as research/premise_report.parse_wx (snow = snow, snow grains or snow pellets, no
    rain); kind as research/ptype_heldout.py: 0 rain or drizzle, 1 snow, 2 wintry mix (freezing, ice pellets, rain and snow), -1 none or
    unknown"""
    found = set()
    for tok in (codes or '').split():
        if tok.startswith('VC') or 'BL' in tok or 'DR' in tok:
            continue
        t = tok.lstrip('+-')
        ph = {t[i:i + 2] for i in range(0, len(t), 2)}
        p = ph & set(PRECIP)
        if p:
            found |= p
            if 'FZ' in ph and p & {'RA', 'DZ'}:
                found.add('FZ')
    if not found:
        return False, False, -1
    sg, rd = bool(found & {'SN', 'SG', 'GS'}), bool(found & {'RA', 'DZ'})
    snow = 'FZ' not in found and 'PL' not in found and sg and not rd
    kind = 2 if ('FZ' in found or 'PL' in found or (sg and rd)) else 1 if sg else 0 if (rd or 'GR' in found) else -1
    return True, snow, kind


def icing(codes):
    """freezing rain, freezing drizzle or ice pellets in the present weather (research/premise_report.parse_wx types 'freezing' and
    'ice pellets'; the icing call's label)"""
    for tok in (codes or '').split():
        if tok.startswith('VC') or 'BL' in tok or 'DR' in tok:
            continue
        t = tok.lstrip('+-'); ph = {t[i:i + 2] for i in range(0, len(t), 2)}
        if 'PL' in ph or ('FZ' in ph and ph & {'RA', 'DZ'}):
            return True
    return False


def window_max(v, r):
    """maximum of v over (2r+1)^2 0.01 degree cells around each cell center of the working grid"""
    out = np.full((NY, NX), -np.inf, np.float32)
    for dy in range(-r, r + 1):
        rows = v[np.clip(CY + dy, 0, 3499)]
        for dx in range(-r, r + 1):
            out = np.maximum(out, rows[:, np.clip(CX + dx, 0, 6999)])
    return out


def mrms_fields(keys):
    """keys: product -> MRMS key (z, rate, flag, rqi, wbt; any may be None) -> dict of working-grid inputs; NaN where missing"""
    import pygrib
    def get(k):
        return np.asarray(pygrib.fromstring(gzip.decompress(http(f'{MRMS}/{k}'))).values, np.float32)
    raw = {}
    with cf.ThreadPoolExecutor(5) as ex:
        for p, v in zip(keys, ex.map(lambda p: get(keys[p]) if keys[p] else None, keys)):
            raw[p] = v
    nan = np.full((NY, NX), np.nan, np.float32)
    out = {}
    v = raw.get('z')
    cov = v[CY][:, CX] > -998
    z = np.where(v > -998, np.clip(v, 0, 95), 0).astype(np.float32)
    out['zat'] = np.where(cov, window_max(z, 2), np.nan); out['znear'] = np.where(cov, window_max(z, 10), np.nan)
    out['zpt'] = np.where(cov, z[CY][:, CX], np.nan)
    v = raw.get('rate')
    if v is not None:
        c = v[CY][:, CX]; out['rate'] = np.where(c >= 0, c, np.nan)
        out['ratemax'] = np.where(c >= 0, window_max(np.where(v >= 0, v, 0), 2), np.nan)
    else:
        out['rate'] = out['ratemax'] = nan
    v = raw.get('flag')
    if v is not None:
        c = v[CY][:, CX]; out['flag'] = np.where(c >= -2, c, np.nan); out['fsnow'] = window_max((v == 3).astype(np.float32), 2)
    else:
        out['flag'] = out['fsnow'] = nan
    v = raw.get('rqi'); out['rqi'] = np.where(v[CY][:, CX] >= 0, v[CY][:, CX], np.nan) if v is not None else nan
    v = raw.get('wbt'); out['wbt'] = np.where(v[CY][:, CX] > -900, v[CY][:, CX], np.nan) if v is not None else nan
    return out, cov


def mrms_keys(t, list_day):
    """the MRMS keys nearest t: composite and flag within 150 s (the radar's own scan), rate and quality within 5 minutes; list_day(day,
    prefix) lists a day's keys (nowcast.list_day)"""
    out = {}
    for p, tol in (('z', 150), ('flag', 150), ('rate', 300), ('rqi', 300)):   # not the model wet-bulb (85 minutes late; not an input)
        keys = []
        for d in {t.date(), (t - dt.timedelta(hours=1)).date()}:
            keys += list_day(d, f'CONUS/{PROD[p]}/')
        best = None
        for k in keys:
            m = re.search(r'_(\d{8})-(\d{6})\.grib2', k)
            if not m:
                continue
            kt = dt.datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S')
            if kt <= t + dt.timedelta(seconds=60) and abs((kt - t).total_seconds()) <= tol and (best is None or abs((kt - t).total_seconds()) < best[0]):
                best = (abs((kt - t).total_seconds()), k)
        out[p] = best[1] if best else None
    return out


_hmap = None
def hrrr_map(g):
    """index of the HRRR point nearest to each working-grid cell center"""
    global _hmap
    if _hmap is None:
        import pyproj
        p = pyproj.Proj(g.projparams)
        lats, lons = g.latlons()
        x0, y0 = p(lons[0, 0], lats[0, 0])
        LO, LA = np.meshgrid(LON, LAT)
        x, y = p(LO, LA)
        ny, nx = g.values.shape
        ii = np.rint((x - x0) / 3000).astype(np.int64); jj = np.rint((y - y0) / 3000).astype(np.int64)
        ok = (ii >= 0) & (ii < nx) & (jj >= 0) & (jj < ny)
        _hmap = (np.where(ok, jj, 0), np.where(ok, ii, 0), ok)
    return _hmap


def hrrr_fields(t):
    """HRRR forecast hour 1 of the newest run whose hour 1 is published, valid at t's hour or the hour before (as in training: the run
    started an hour before the valid hour); NaN fields when none is"""
    import pygrib
    nan = {('h_' + k): np.full((NY, NX), np.nan, np.float32) for k in list(HK) + list(HX)}
    want = dict(HWANT, **HX)
    for back in (0, 1):
        valid = t.replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=back)
        run = valid - dt.timedelta(hours=1)
        url = f'{HRRR}/hrrr.{run:%Y%m%d}/conus/hrrr.t{run:%H}z.wrfsfcf01.grib2'
        try:
            idx = http(url + '.idx', tries=1).decode().strip().split('\n')
        except Exception:
            continue
        lines = [l.split(':') for l in idx]; rng = {}
        for i, l in enumerate(lines):
            tag = f'{l[3]}:{l[4]}'
            for k, w in want.items():
                if tag == w and k not in rng and (k not in ('prate', 'csnow', 'crain', 'cfrzr', 'cicep') or 'ave' not in ':'.join(l[5:])):
                    rng[k] = (int(l[1]), int(lines[i + 1][1]) - 1 if i + 1 < len(lines) else '')
        if any(k not in rng for k in HWANT):                       # the extra fields are optional (the icing call is skipped without them)
            continue
        with cf.ThreadPoolExecutor(4) as ex:
            msgs = dict(zip(rng, ex.map(lambda k: pygrib.fromstring(http(url, rng[k])), rng)))
        jj, ii, ok = hrrr_map(next(iter(msgs.values())))
        out = dict(nan)
        for k, g in msgs.items():
            v = np.ma.filled(g.values, np.nan).astype(np.float32)
            out['h_' + k] = np.where(ok, v[jj, ii], np.nan)
        return out, valid
    return nan, None


def icao(sid):
    return 'K' + sid if len(sid) == 3 else sid


def station_reports(t, stations, text=None):
    """the latest report within 75 minutes before t (and up to 5 minutes after) of each listed station, from aviationweather.gov's cache:
    -> (lat, lon, precipitating, snow, kind, icing) arrays (kind: parse_wx; icing: icing())"""
    want = {icao(s): (v['lat'], v['lon']) for s, v in stations.items()}
    if text is None:
        try:
            text = metars.text()
        except metars.Bad as e:                               # the map is made all the same, and the log says that it lacks them
            print(f'::warning::the estimate of precipitation is made without airport reports: {e}', flush=True); return None
    best = {}
    for r in csv.DictReader(io.StringIO(text)):
        sid = r.get('station_id')
        if sid not in want or not r.get('observation_time'):
            continue
        ot = dt.datetime.strptime(r['observation_time'][:19], '%Y-%m-%dT%H:%M:%S')
        if not (t - dt.timedelta(minutes=75) <= ot <= t + dt.timedelta(minutes=5)):
            continue
        if sid not in best or ot > best[sid][0]:
            best[sid] = (ot, r.get('wx_string') or '')
    rows = [(*want[s], *parse_wx(w), icing(w)) for s, (_, w) in best.items()]
    if not rows:
        return None
    a = np.array(rows, dtype=object)
    return (a[:, 0].astype(float), a[:, 1].astype(float), a[:, 2].astype(bool), a[:, 3].astype(bool), a[:, 4].astype(int),
            a[:, 5].astype(bool))


def xyz(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.column_stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)]) * 6371.0


def neighbor_fields(rep, own_km=3.0):
    """station-report inputs for every working-grid cell (premise_p3.neighbors on the grid); chord distances (km), exact enough to 300 km"""
    from scipy.spatial import cKDTree
    out = {k: np.full((NY, NX), np.nan, np.float32) for k in ('nb_p50', 'nb_p100', 'nb_s100', 'nb_dist', 'nb_n100', 'nb_r100', 'nb_m100', 'nb_i100')}
    if rep is None:
        return out
    slat, slon, p, sn, kind, ic = rep
    ra, mx = (p & (kind == 0)).astype(float), (p & (kind == 2)).astype(float)     # reporting rain, a wintry mix (the type model's inputs)
    ice = (p & ic).astype(float)                                                   # reporting freezing rain or ice pellets (the icing call's)
    S = cKDTree(xyz(slat, slon))
    Pt = cKDTree(xyz(slat[p], slon[p])) if p.any() else None
    LO, LA = np.meshgrid(LON, LAT)
    for r0 in range(0, NY, 100):                                    # in bands of rows, to keep memory low
        c = xyz(LA[r0:r0 + 100].ravel(), LO[r0:r0 + 100].ravel()); n = len(c)
        C = cKDTree(c)
        M = C.sparse_distance_matrix(S, 100.0, output_type='coo_matrix')
        keep = M.data >= own_km
        i, j, d = M.row[keep], M.col[keep], M.data[keep]
        n100 = np.bincount(i, minlength=n); w50 = d < 50; n50 = np.bincount(i[w50], minlength=n)
        p100 = np.bincount(i, weights=p[j], minlength=n); p50 = np.bincount(i[w50], weights=p[j][w50], minlength=n)
        s100 = np.bincount(i, weights=sn[j], minlength=n)
        sl = (slice(r0, r0 + 100), slice(None)); shp = out['nb_n100'][sl].shape
        out['nb_n100'][sl] = n100.reshape(shp)
        out['nb_p100'][sl] = np.where(n100 > 0, p100 / np.maximum(n100, 1), np.nan).reshape(shp)
        out['nb_p50'][sl] = np.where(n50 > 0, p50 / np.maximum(n50, 1), np.nan).reshape(shp)
        out['nb_s100'][sl] = np.where(n100 > 0, s100 / np.maximum(n100, 1), np.nan).reshape(shp)
        for k, w in (('nb_r100', ra), ('nb_m100', mx), ('nb_i100', ice)):
            out[k][sl] = np.where(n100 > 0, np.bincount(i, weights=w[j], minlength=n) / np.maximum(n100, 1), np.nan).reshape(shp)
        if Pt is not None:
            dd, _ = Pt.query(c, k=2, distance_upper_bound=300.0)
            first = np.where(dd[:, 0] >= own_km, dd[:, 0], dd[:, 1])
            out['nb_dist'][sl] = np.minimum(first, 300.0).reshape(shp)
        else:
            out['nb_dist'][sl] = 300.0
    return out


def beam_grid(radars, terrain=None):
    """height (km) of the lowest radar beam (0.5 degrees, 4/3 Earth radius) above the ground at every working-grid cell center;
    terrain: ground height (m) on the working grid, 0 where unknown (as premise_report.beam_km with the stations' own elevation)"""
    Re = 4 / 3 * 6371.0
    rl = np.radians([[r['lat'], r['lon']] for r in radars]); re_ = np.array([(r.get('elev') or 0) for r in radars], float)
    la = np.radians(LAT)[:, None]; lo = np.radians(LON)[None, :]
    best = np.full((NY, NX), np.inf, np.float32)
    for (rla, rlo), e in zip(rl, re_):
        a = np.sin((rla - la) / 2) ** 2 + np.cos(la) * math.cos(rla) * np.sin((rlo - lo) / 2) ** 2
        d = 2 * 6371 * np.arcsin(np.sqrt(a))
        h = np.sqrt(d ** 2 + Re ** 2 + 2 * d * Re * math.sin(math.radians(0.5))) - Re + e / 1000
        best = np.minimum(best, h.astype(np.float32))
    return best - (terrain if terrain is not None else 0) / 1000


def terrain_grid():
    """ground height (m) at every working-grid cell center, from the HRRR's surface height (any recent run; it does not change)"""
    import pygrib
    run = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0) - dt.timedelta(hours=3)
    url = f'{HRRR}/hrrr.{run:%Y%m%d}/conus/hrrr.t{run:%H}z.wrfsfcf00.grib2'
    idx = [l.split(':') for l in http(url + '.idx').decode().strip().split('\n')]
    i = next(k for k, l in enumerate(idx) if f'{l[3]}:{l[4]}' == 'HGT:surface')
    g = pygrib.fromstring(http(url, (int(idx[i][1]), int(idx[i + 1][1]) - 1)))
    jj, ii, ok = hrrr_map(g)
    return np.where(ok, np.ma.filled(g.values, 0).astype(np.float32)[jj, ii], 0).astype(np.float32)


def features(t, list_day, stations, beam, metar_text=None):
    """every input on the working grid at time t -> (dict name -> (NY, NX) array, radar coverage, details)"""
    t1 = time.time()
    keys = mrms_keys(t, list_day)
    if not keys.get('z'):
        return None, None, {'error': 'no composite near the time'}
    with cf.ThreadPoolExecutor(3) as ex:
        fm = ex.submit(mrms_fields, keys); fh = ex.submit(hrrr_fields, t); fr = ex.submit(station_reports, t, stations, metar_text)
        (F, cov), (H, hvalid), rep = fm.result(), fh.result(), fr.result()
    t2 = time.time()
    F.update(H); F.update(neighbor_fields(rep))
    F['beam'] = beam
    F.update(profile_fields(F))
    LO, LA = np.meshgrid(LON, LAT)
    F['lon'] = LO.astype(np.float32); F['lat'] = LA.astype(np.float32)
    info = {'keys': {k: (os.path.basename(v) if v else None) for k, v in keys.items()}, 'hrrr_valid': hvalid.isoformat() + 'Z' if hvalid else None,
            'reports': 0 if rep is None else int(len(rep[0])), 'seconds_download': round(t2 - t1, 1), 'seconds_inputs': round(time.time() - t2, 1)}
    return F, cov, info


def profile_fields(F):
    """the icing call's derived inputs (research/fzra_heldout.derived): the warmest temperature (C) at 1000, 925, 850 or 700 mb at least
    10 hPa above the ground, and the depth between the lowest and highest freezing levels (m)"""
    ps = F['h_psfc'] / 100.0
    warm = np.full((NY, NX), -99.0, np.float32)
    for p, k in ((1000, 'h_t1000'), (925, 'h_t925'), (850, 'h_t850'), (700, 'h_t700')):
        with np.errstate(invalid='ignore'):
            warm = np.where(p <= ps - 10, np.fmax(warm, F[k] - 273.15), warm)
    return {'warm_aloft': np.where(warm > -99, warm, np.nan).astype(np.float32), 'frz_depth': (F['h_hgtfrz'] - F['h_hgt0c']).astype(np.float32)}


def ice_value(I, F, m):
    """the icing call (RESEARCH.md section 22) at the cells of m: the probability moved so that its threshold is at 0.5 (0 elsewhere)"""
    out = np.zeros((NY, NX), np.float32)
    if m.any():
        X = np.column_stack([F[k][m].astype(np.float32) for k in I['features']])
        p = I['model'].predict_proba(X)[:, 1]; th = I['threshold']
        out[m] = np.where(p < th, 0.5 * p / th, 0.5 + 0.5 * (p - th) / (1 - th))
    return out


def predict(model, F, cov):
    """-> value on the grid (probability moved so that the threshold is at 0.5); NaN outside radar coverage"""
    th = model['threshold']; clf = model['model']
    X = np.column_stack([F[k][cov].astype(np.float32) for k in model['features']])
    p = np.full((NY, NX), np.nan, np.float32)
    p[cov] = clf.predict_proba(X)[:, 1]
    return np.clip(p - th + 0.5, 0, 1)


def ptype_snow(T, F, m):
    """probability of snow from the learned type at the cells of m (NaN-free elsewhere: 0)"""
    out = np.zeros((NY, NX), np.float32)
    if m.any():
        X = np.column_stack([F[k][m].astype(np.float32) for k in T['features']])
        out[m] = T['model'].predict_proba(X)[:, T['classes'].index('snow')]
    return out


def encode(v):
    """value -> code 1 + round(20 v) such that code >= 11 exactly where v >= 0.5"""
    c = np.rint(np.clip(v, 0, 1) * 20)
    c = np.where(v >= 0.5, np.maximum(c, 10), np.minimum(c, 9))
    return (1 + c).astype(np.uint8)


def record_inputs(path, t0, F, v, feats, stations, model_name):
    """the inputs and the value at each listed station's 4.4 km cell (config/stations.json), for retraining (present_train.py)"""
    lat = np.array([s['lat'] for s in stations]); lon = np.array([s['lon'] for s in stations])
    by = np.clip(np.rint((54.995 - lat) / 0.01).astype(int) // 4, 0, NY - 1); bx = np.clip(np.rint((lon + 129.995) / 0.01).astype(int) // 4, 0, NX - 1)
    X = np.column_stack([F[k][by, bx].astype(np.float32) for k in feats])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    np.savez_compressed(path, ids=np.array([s['id'] for s in stations]), X=X, value=v[by, bx].astype(np.float32), features=np.array(feats),
                        issued=np.array(t0.isoformat() + 'Z'), model=np.array(model_name or ''))


def build(long_dir, t0, list_day, tmaps, leads, cov0, maps, model, stations, beam, save_png, c_blur, record=None, cats=None, ptype=None, keep=None):
    """write the learned frames next to the long frames (radar/v3/<issue>/precip/{regional,national}/o0.png, f5.png ...); -> meta entry.
    record = (stations, root): also write the inputs at those stations to root/record/present/YYYYmmdd/<issue>.npz
    cats = {model frame name: (radar weight a, HRRR any-category share, snow share, icing share)} (longrange.build): frames at the radar layer's
    model hours, handed over from the last learned frame to the HRRR's categories with the radar layer's weights
    ptype = (valid times, snow, icing) of pipeline/ptype.py (RESEARCH.md section 23), or None: where it has a value, it replaces the HRRR's
    categories at the model hours, and the HRRR's snow category where the "now" frame falls back to it
    keep = {minutes: None}: filled with the red-channel code image on the regional grid of the estimate at issue (0) and at those leads
    (moved and blurred as the written frames, not written; pipeline/transition.py)"""
    import cv2
    t1 = time.time()
    F, cov, info = features(t0, list_day, stations, beam)
    if F is None:
        print('present:', info); return None
    v = predict(model, F, cov)
    t2 = time.time()
    T, I = model.get('type'), model.get('ice')
    if record:                                                      # (station list, root): inputs at the stations, for retraining
        try:
            rf = list(model['features'])
            for extra in (T, I):
                rf += [k for k in (extra['features'] if extra else []) if k not in rf]
            record_inputs(os.path.join(record[1], 'record', 'present', f'{t0:%Y%m%d}', f'{t0:%Y%m%d%H%M%S}.npz'), t0, F, v,
                          rf, record[0], model.get('name'))
        except Exception as e:
            print('present: recording the inputs failed:', repr(e)[:160])
    v0 = np.nan_to_num(v, nan=0.0)
    # the kind for the map, where the learned estimate shows precipitation the radar image leaves out (green channel, 0 to 255): the learned
    # type's probability of snow where the estimate is 0.3 or more; elsewhere, or with a model file without it, snow where the MRMS flag marks
    # snow within 2 cells and precipitation at the cell, otherwise the HRRR snow category
    fl, fs, hs = (np.asarray(F[k], np.float32) for k in ('flag', 'fsnow', 'h_csnow'))
    pt = lambda v, k: None                                          # the hourly type's plane k (0 snow, 1 icing) nearest to time v, if any
    if ptype:
        pv, psn, pic = ptype
        def pt(v, k):
            d = [abs((x - v).total_seconds()) for x in pv]; i = int(np.argmin(d))
            return (psn, pic)[k][i] if d[i] <= 1800 else None
        p0 = pt(t0, 0)
        if p0 is not None:
            hs = np.where(np.isfinite(p0), p0, hs)
            info['type_hours'] = 'ptype'
    s0 = np.nan_to_num(np.where(fl > 0, fs, hs), nan=0.0).clip(0, 1).astype(np.float32)
    if T:          # the learned type (RESEARCH.md section 21): the probability of snow, at the cells near or above the precipitation decision
        try:
            s0 = np.where(cov & (v0 >= 0.3), ptype_snow(T, F, cov & (v0 >= 0.3)), s0).astype(np.float32)
            info['type'] = T.get('name')
        except Exception as e:
            print('present: the learned type failed:', repr(e)[:160])
    # the icing call (blue channel, 0 to 255): freezing rain, freezing drizzle or ice pellets, as a probability moved so that its threshold
    # is at 0.5 (128), at the same cells as the type; 0 without it (a model file without it, or the HRRR's profile fields missing)
    i0 = np.zeros((NY, NX), np.float32)
    if I:
        try:
            m = cov & (v0 >= 0.3) & np.isfinite(F['h_t850']) & np.isfinite(F['h_psfc'])
            i0 = ice_value(I, F, m)
            info['ice'] = I.get('name'); info['ice_cells'] = int((i0 >= 0.5).sum())
        except Exception as e:
            print('present: the icing call failed:', repr(e)[:160])
    names = {'o0': (v0, s0, i0, cov.astype(np.uint8))}
    for L in leads:
        px, py = tmaps[L]
        mv = lambda a: cv2.remap(a, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        f = mv(v0)
        names[f'f{L}'] = (cv2.GaussianBlur(f, (0, 0), c_blur * L) if c_blur * L > 0.3 else f, mv(s0), mv(i0), cov0)
    # one rain-or-snow call for the first 2 hours (RESEARCH.md section 30): the "now" frame and the radar forecast take the type of the
    # hourly model, for the hour the timeline gives that time (the plane valid at the end of the clock hour, worker/timeline.js ourType),
    # so the map, the 90-minute strip and the hours agree. Without that plane (no hourly type, or outside its grid) the call above stays.
    if ptype:
        def ph(v, k):
            want = v.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
            for x, a in zip(pv, (psn, pic)[k]):
                if abs((x - want).total_seconds()) < 60:
                    return a
            return None
        used = 0
        for nm in list(names):
            a, sn, ice, c = names[nm]
            v = t0 + dt.timedelta(minutes=0 if nm == 'o0' else int(nm[1:]))
            ps, pi = ph(v, 0), ph(v, 1)
            if ps is not None:
                sn = np.where(np.isfinite(ps), ps, sn).astype(np.float32); used += 1
            if pi is not None and I:
                ice = np.where(np.isfinite(pi), pi, ice).astype(np.float32)
            names[nm] = (a, sn, ice, c)
        if used:
            info['type_first2h'] = f'ptype ({used} of {len(names)} frames)'
            info.setdefault('type', 'ptype')
    if cats and leads:
        vl, sl, il, _ = names[f'f{max(leads)}']
        for nm, c in sorted(cats.items(), key=lambda t: int(t[0][1:])):
            a, anyc, sn = c[:3]; ic = c[3] if len(c) > 3 else None
            share = lambda x, own: np.where(anyc > 0, x / np.maximum(anyc, 1e-6), own)   # the HRRR's share among its precipitation
            sc = share(sn, sl); icc = share(ic, il) if ic is not None and I else il
            v = t0 + dt.timedelta(minutes=int(nm[1:]))
            ps, pi = pt(v, 0), pt(v, 1)
            if ps is not None:                                      # the learned type at the model hours (pipeline/ptype.py)
                sc = np.where(np.isfinite(ps), ps, sc)
            if pi is not None and I:
                icc = np.where(np.isfinite(pi), pi, icc)
            names[nm] = ((a * vl + (1 - a) * anyc).astype(np.float32), (a * sl + (1 - a) * sc).astype(np.float32),
                         (a * il + (1 - a) * icc).astype(np.float32), cov0)
    base = f'radar/v3/{t0:%Y%m%d%H%M%S}/precip/'
    mx, my, H, W = maps
    if keep is not None:                                            # the estimate's codes for the change to the NBM (pipeline/transition.py)
        cc0 = cv2.remap(cov0, mx, my, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        for L in list(keep):
            if L == 0:
                a, c = v0, cov.astype(np.uint8)
            elif L in tmaps:
                px, py = tmaps[L]
                a = cv2.remap(v0, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
                a, c = (cv2.GaussianBlur(a, (0, 0), c_blur * L) if c_blur * L > 0.3 else a), cov0
            else:
                keep.pop(L); continue
            img = encode(cv2.remap(a.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE))
            img[(cc0 if L else cv2.remap(c, mx, my, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0)) == 0] = 0
            keep[L] = img
    for nm, (a, sn, ice, c) in names.items():                         # red = the code, green = the snow share, blue = the icing call (above)
        aa = cv2.remap(a.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        ss = cv2.remap(sn, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        ii = cv2.remap(ice, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        cc = cv2.remap(c, mx, my, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        img = encode(aa); img[cc == 0] = 0
        g = np.rint(np.clip(ss, 0, 1) * 255).astype(np.uint8); g[cc == 0] = 0
        b = np.rint(np.clip(ii, 0, 1) * 255).astype(np.uint8); b[cc == 0] = 0
        save_png(os.path.join(long_dir, base, 'regional', nm + '.png'), np.dstack([img, g, b]))
        blk = lambda x: x[:H // 4 * 4, :W // 4 * 4].reshape(H // 4, 4, W // 4, 4)
        nr, ng, nb = blk(img).max(axis=(1, 3)).astype(np.uint8), np.rint(blk(g).mean(axis=(1, 3))).astype(np.uint8), np.rint(blk(b).mean(axis=(1, 3))).astype(np.uint8)
        save_png(os.path.join(long_dir, base, 'national', nm + '.png'), np.dstack([nr, ng, nb]))
    info.update(seconds_predict=round(t2 - t1 - info['seconds_download'] - info['seconds_inputs'], 1), seconds_total=round(time.time() - t1, 1))
    print('present:', info)
    return {'base': base, 'frames': list(names), 'time': t0.isoformat() + 'Z', 'method': 'learned', 'model': model.get('name'), 'threshold': float(model['threshold']),
            'encoding': 'red: 0 = no coverage; otherwise 1 + round(20 x value); value = probability of precipitation now, moved so '
                        'that the decision threshold is at 0.5. green: share of snow, 0 to 255. blue: freezing rain or ice pellets, probability moved so that '
                        'the decision threshold is at 128, 0 to 255', 'info': info}


if __name__ == '__main__':
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if len(sys.argv) >= 4 and sys.argv[1] == 'features':
        import nowcast
        t = dt.datetime.strptime(sys.argv[2][:16], '%Y-%m-%dT%H:%M')
        j = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else None
        F, cov, info = features(t, nowcast.list_day, j['stations'] if j else {}, np.zeros((NY, NX), np.float32))
        print(info)
        np.savez_compressed(sys.argv[3], cov=cov, **F)
    elif len(sys.argv) >= 4 and sys.argv[1] == 'static':
        j = json.load(open(sys.argv[2]))
        ter = terrain_grid()
        np.savez_compressed(sys.argv[3], terrain=ter, beam=beam_grid(j['radars'], ter).astype(np.float32))
        print('static grids written', sys.argv[3])
    else:
        print(__doc__)
