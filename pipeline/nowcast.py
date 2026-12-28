#!/usr/bin/env python3
"""WeatherWatcher radar nowcast pipeline (phase 1).

Reads the newest NOAA MRMS merged reflectivity composites from the public AWS bucket,
computes a motion field, extrapolates it to 90 minutes with the tracing + probability
matching method described in docs/RESEARCH.md, and writes small images and JSON files.

    python pipeline/nowcast.py OUT_DIR [--at YYYYmmddHHMM] [--fine DIR [--fine-have LISTING]]

Output (all Web Mercator, so the browser can place the images without reprojection):
    meta.json            frame list, extent, sizes, timing
    motion.json          sparse motion vectors for the arrow layer
    regional/*.png       4.4 km grid, one 8-bit image per frame: the strongest 1 km cell of each
    spot/*.png           the same from now to 90 minutes with the middle value of each cell, for the strength at a place (soon.py)
    national/*.png       about 18 km grid, smoothed

With --long DIR, the map's preview frames beyond 90 minutes are written to DIR for the R2 bucket (pipeline/longrange.py: radar
extrapolation to 2 hours, then the radar handed over to the HRRR to 6 hours); meta.json names them under "long".

With --long DIR, the precipitation-now frames are also written there (the learned estimate of pipeline/present.py when its model, at
WW_PRESENT_MODEL or data.weatherwatcher.net/models/present/model.pkl, loads; otherwise the MRMS flag as below): radar/v3/<issue>/precip/{regional,national}/o0.png and f5.png ... f90.png, the newest
MRMS PrecipFlag scan's share of precipitating cells per 4.4 km cell (national: the largest in each 4 x 4 block), carried along the motion; meta.json names them under "precip".

With --fine DIR [--fine-have LISTING], the 1 km loop of the map is written to DIR for the R2 bucket (pipeline/fine.py): one file
per MRMS scan of the last hour, radar/v2/scan/YYYYmmddHHMMSS.bin (scans named in LISTING, the output of `aws s3 ls` of that prefix,
are not written again), and one forecast file per run, radar/v2/fcst/YYYYmmddHHMMSS.bin. meta.json names them under "fine".

Pixel values: 0 = no radar coverage, otherwise 1 + reflectivity in dBZ (0, then 10 to 95 in steps of 5, rounded down).
With --long, also radar/v3/<issue>/soon.bin and radar/soon/latest.json (the radar entry's "soon" in the manifest): the values the map draws
every 5 minutes to 120 minutes and each hour's fitted chance (H+2 to H+5 from the chance the map is drawn from, RESEARCH 57), by tile, for the Worker
(pipeline/soon.py).
Frame names: o0.png (newest observation), o-5.png ... o-60.png, f5.png ... f90.png.
If the newest observation is more than 30 minutes old nothing is written.
"""
import sys, os, re, gzip, json, time, datetime as dt, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
import multiprocessing as mp
import concurrent.futures as cf
import numpy as np, cv2
import outside
from PIL import Image

BASE = 'https://noaa-mrms-pds.s3.amazonaws.com'
PFX = 'CONUS/MergedReflectivityQCComposite_00.50/'
FLAG_PFX = 'CONUS/PrecipFlag_00.00/'               # MRMS precipitation type, same grid, every 2 minutes (3 = snow, 7 = rain and hail)
NS = {'s': 'http://s3.amazonaws.com/doc/2006-03-01/'}
LAT_TOP, LAT_BOT, LON_W, LON_E = 55.0, 20.0, -130.0, -60.0
CELL = 0.04                                   # degrees, after 4 x 4 max pooling of the 0.01 degree grid
N_PAST = 12                                   # observed frames before the newest, 5 minutes apart
LEADS = tuple(range(5, 91, 5))                # forecast lead times in minutes
C_BLUR = 0.04                                 # probability matching blur: sigma = C_BLUR * lead (cells)
SIG_FLOW = 4.0                                # smoothing of the motion field (cells)
MAX_AGE_MIN = 30
R_EARTH = 6378137.0
cv2.setNumThreads(2)


# NOAA's bucket listings fail now and then for longer than a few seconds and less than 5 minutes ("404 Not Found" for the whole
# bucket: 2026-12-20 16:10 and 21:05Z, 2026-12-21 17:40Z); a listing waits up to about 2 minutes before the run gives up.
LIST_PAUSES = (5, 15, 30, 60)
TRANSITION_FRAMES = False           # the change to the NBM (A3 50); off since 2026-12-22 (docs/PLAN.md, RESEARCH 49)


def http(url, tries=3, pauses=None):
    pauses = list(pauses) if pauses else [1 + k for k in range(tries - 1)]
    for k in range(len(pauses) + 1):
        try:
            # a named client: Cloudflare refuses the default Python one at data.weatherwatcher.net (the model download)
            return outside.open(urllib.request.Request(url, headers={'User-Agent': 'weatherwatcher.net'}), timeout=60).read()
        except Exception as e:
            if k == len(pauses):
                raise
            print(f'{url[:120]}: {e}; trying again in {pauses[k]} s', flush=True)
            time.sleep(pauses[k])


def list_day(day, pfx=PFX):
    keys, tok = [], None
    while True:
        u = f"{BASE}/?list-type=2&prefix={pfx}{day:%Y%m%d}/&max-keys=1000"
        if tok:
            u += '&continuation-token=' + urllib.parse.quote(tok)
        r = ET.fromstring(http(u, pauses=LIST_PAUSES))
        keys += [c.find('s:Key', NS).text for c in r.findall('s:Contents', NS)]
        t = r.find('s:NextContinuationToken', NS)
        if t is None:
            break
        tok = t.text
    return keys


def key_time(k):
    m = re.search(r'_(\d{8})-(\d{6})\.grib2', k)
    return dt.datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S') if m else None


def decode(key):
    """download one composite and reduce it to the 4.4 km working grid: (dBZ uint8, coverage uint8[, full-resolution codes])"""
    import pygrib
    raw = gzip.decompress(http(f'{BASE}/{key}'))
    v = np.asarray(pygrib.fromstring(raw).values, dtype=np.float32)
    covf = v > -998                                                    # -999 = outside radar coverage
    cov = covf.reshape(875, 4, 1750, 4).max(axis=(1, 3))
    zf = np.clip(v, 0, 95)                                             # -99 (no echo) and below -> 0
    z = np.rint(zf.reshape(875, 4, 1750, 4).max(axis=(1, 3))).astype(np.uint8)
    return z, cov.astype(np.uint8)


def raw(key):
    """one composite at full resolution: float32 values as stored (-999 = no coverage, -99 = no echo)"""
    import pygrib
    return np.asarray(pygrib.fromstring(gzip.decompress(http(f'{BASE}/{key}'))).values, dtype=np.float32)


def spot(key):
    """how strong the echo is at a spot, on the 4.4 km working grid: the middle one of the 4 x 4 cells of 1 km (their strongest, decode(), is the strongest nearby; RESEARCH 55)"""
    b = np.clip(raw(key), 0, 95).reshape(875, 4, 1750, 4).transpose(0, 2, 1, 3).reshape(875, 1750, 16)
    return np.partition(b, (7, 8), axis=-1)[..., 7:9].mean(-1).astype(np.float32)


def flag_raw(key):
    """one MRMS precipitation-type field at full resolution (-3 no coverage, 0 none, 3 snow, 7 rain mixed with hail, others rain)"""
    import pygrib
    return np.asarray(pygrib.fromstring(gzip.decompress(http(f'{BASE}/{key}'))).values, dtype=np.int16)


def type_frac(key):
    """shares of the precipitating 0.01 degree cells classified as snow and as hail, per 4.4 km working-grid cell (None without a field)"""
    if not key:
        return None
    v = flag_raw(key)
    pr = np.maximum((v > 0).reshape(875, 4, 1750, 4).sum(axis=(1, 3)), 1)
    share = lambda c: ((v == c).reshape(875, 4, 1750, 4).sum(axis=(1, 3)) / pr).astype(np.float32)
    return share(3), share(7)


def precip_share(key):
    """share of the covered 0.01 degree cells with precipitation in the MRMS flag (flag > 0), per 4.4 km working-grid cell, and coverage"""
    v = flag_raw(key)
    cov = (v >= -2).reshape(875, 4, 1750, 4).sum(axis=(1, 3))
    pr = (v > 0).reshape(875, 4, 1750, 4).sum(axis=(1, 3))
    return (pr / np.maximum(cov, 1)).astype(np.float32), (cov > 0).astype(np.uint8)


def share_mercator(sh, cov, maps):
    """a 0 to 1 share on the working grid -> Web Mercator image: 0 = no coverage, otherwise 1 + round(20 * share) (steps of 0.05)"""
    mx, my, H, W = maps
    ss = cv2.remap(sh.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    cc = cv2.remap(cov, mx, my, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    out = 1 + np.rint(np.clip(ss, 0, 1) * 20).astype(np.uint8)
    out[cc == 0] = 0
    return out


def precip_outputs(long_dir, t0, flags, tmaps, cov0, maps):
    """precipitation now from the MRMS flag, for the page's "is it precipitating here" (RESEARCH.md section 19): the newest scan's share
    of precipitating cells per 4.4 km cell, carried along the motion to 90 minutes like the snow share; written next to the long frames"""
    k0 = nearest_key(flags, t0)
    if not k0:
        return None
    sh, cov = precip_share(k0)
    base = f'radar/v3/{t0:%Y%m%d%H%M%S}/precip/'
    names = {'o0': (sh, cov)}
    for L in LEADS:
        px, py = tmaps[L]
        f = cv2.remap(sh, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        names[f'f{L}'] = (cv2.GaussianBlur(f, (0, 0), C_BLUR * L) if C_BLUR * L > 0.3 else f, cov0)
    for nm, (a, c) in names.items():
        img = share_mercator(a, c, maps)
        save_png(os.path.join(long_dir, base, 'regional', nm + '.png'), img)
        H, W = img.shape                                            # national: the largest share in each 4 x 4 block (the page's first check)
        b = img[:H // 4 * 4, :W // 4 * 4].reshape(H // 4, 4, W // 4, 4)
        save_png(os.path.join(long_dir, base, 'national', nm + '.png'), b.max(axis=(1, 3)).astype(np.uint8))
    return {'base': base, 'frames': list(names), 'time': key_time(k0).isoformat() + 'Z',
            'encoding': '0 = no coverage; otherwise 1 + round(20 x share of the 0.01 degree cells with precipitation in MRMS PrecipFlag)'}


PRESENT_MODEL = os.environ.get('WW_PRESENT_MODEL', 'https://data.weatherwatcher.net/models/present/model.pkl')


def learned_past(t0):
    """the learned "now" frames of the runs of the past hour, from the meta.json published last (their own list and their own frame), so
    that the map shows the learned precipitation through the past hour: [{'time', 'base'}], newest first; only runs with the learned type"""
    try:
        prev = json.loads(http(os.environ.get('WW_PREV_META', 'https://api.weatherwatcher.net/v1/manifest')))
    except Exception as e:
        print('previous meta unavailable:', repr(e)[:120]); return []
    p = prev.get('precip') or {}
    out = list(p.get('past') or [])
    if p.get('base') and (p.get('info') or {}).get('type'):
        out.insert(0, {'time': p.get('time'), 'base': p['base']})
    keep, seen = [], set()
    for e in out:
        try:
            age = (t0 - dt.datetime.strptime(e['time'][:19], '%Y-%m-%dT%H:%M:%S')).total_seconds() / 60
        except Exception:
            continue
        if 0 < age <= 65 and e['base'] not in seen:
            seen.add(e['base']); keep.append({'time': e['time'], 'base': e['base']})
    return keep


TYPE_URL = os.environ.get('WW_TYPE', 'https://data.weatherwatcher.net/type/')
MANIFEST = os.environ.get('WW_MANIFEST', 'https://data.weatherwatcher.net/manifest/latest.json')
USES = {}                                                           # the versions of other parts this run read


def type_hours(t0):
    """the hourly precipitation type of the hours after the radar forecast (pipeline/ptype.py), when its newest issue is less than 3 hours
    old: (valid times, snow, icing) on the working grid; None otherwise (the map then keeps the HRRR's categories)"""
    import ptype
    try:
        get = (lambda n: open(os.path.join(TYPE_URL, n), 'rb').read()) if os.path.isdir(TYPE_URL) else (lambda n: http(TYPE_URL.rstrip('/') + '/' + n))
        # the type version the manifest names (docs/SYSTEM.md 10.5), so the map's types are those of the version the page reads
        latest = json.loads(get('latest.json')) if os.path.isdir(TYPE_URL) else json.loads(http(MANIFEST))['parts']['type']
        issue = dt.datetime.strptime(latest['issue'], '%Y-%m-%dT%H:%MZ')
        if not dt.timedelta(0) <= t0 - issue < dt.timedelta(hours=3):
            print('precipitation type: issue', latest['issue'], 'not usable at', t0); return None
        sub = latest['path'][len('type/'):]
        USES['type'] = latest['issue']                              # the manifest records the type issue this radar run used
        meta = json.loads(get(sub + '/meta.json'))
        return ptype.load(meta, get(sub + '/grid.bin'))
    except Exception as e:
        print('precipitation type unavailable:', repr(e)[:160]); return None


def learned_precip(long_dir, t0, tmaps, cov0, maps, cats=None, keep=None):
    """precipitation now from the learned estimate (pipeline/present.py), written where precip_outputs writes; None without a model"""
    import pickle, present, longrange
    src = PRESENT_MODEL
    blob = open(src, 'rb').read() if os.path.exists(src) else http(src)   # our own bucket, written only by our training
    model = pickle.loads(blob)
    rec = None
    st = os.environ.get('WW_STATIONS')                              # config/stations.json: record the inputs there for retraining, for the
    if st and os.path.exists(st) and t0.minute >= 40:               # runs of the last 20 minutes of the hour (near the routine reports)
        rec = (json.load(open(st)), long_dir)
    leads = tuple(L for L in LEADS + longrange.EXT_LEADS if L in tmaps)          # to 2 hours, as the radar forecast
    out = present.build(long_dir, t0, list_day, tmaps, leads, cov0, maps, model, model['stations'], model['beam'], save_png, C_BLUR, rec,
                        cats=cats, ptype=type_hours(t0), keep=keep)
    if out:
        out['past'] = learned_past(t0)
    return out


def nearest_key(keys, t, tol=150):
    if not keys:
        return None
    c = min(keys, key=lambda x: abs((x - t).total_seconds()))
    return keys[c] if abs((c - t).total_seconds()) <= tol else None


def pooled(v):
    return np.rint(np.clip(v, 0, 95).reshape(875, 4, 1750, 4).max(axis=(1, 3))).astype(np.float32)


def pair_flow(a, b, minutes):
    """motion between two scans for the in-between images of the loop: DIS on the 2 km grid (2 x 2 maximum), 4 km smoothing;
    returned like smooth_flow (4.4 km working-grid cells per 10 minutes). Chosen over smooth_flow's broad field on the development
    dates and confirmed on the held-out dates (research/morph.py, docs/RESEARCH.md)."""
    p2 = lambda v: np.clip(v, 0, 95).reshape(1750, 2, 3500, 2).max(axis=(1, 3))
    f = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(img8(p2(a)), img8(p2(b)), None)
    f = cv2.GaussianBlur(f, (0, 0), 2.0)
    return cv2.resize(f, (1750, 875), interpolation=cv2.INTER_AREA) / 2 * (10 / minutes)


def scan_job(key, key_prev, path, when, minutes, flag_key=None):
    """version 2 detail of one scan (see fine.py), written to path; the motion comes from the scan about 4 minutes earlier"""
    import fine
    cv2.setNumThreads(1)
    v = raw(key)
    if key_prev:
        flow = pair_flow(raw(key_prev), v, minutes)
    else:
        flow = np.zeros((875, 1750, 2), np.float32)
    snow = hail = None
    if flag_key:
        try:
            fl = flag_raw(flag_key); snow, hail = fl == 3, fl == 7
        except Exception as e:
            print('precipitation type unavailable:', repr(e)[:120])
    blob, n = fine.scan_file(v, flow, mercator_maps(), when, snow, hail)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'wb').write(blob)
    return len(blob), n


# ---- motion and extrapolation (see docs/RESEARCH.md) -------------------------------------------------
def img8(v):
    v = np.where(v < 10, 0, v)
    return (np.clip(v, 0, 70) / 70 * 255).astype(np.uint8)


def smooth_flow(prev, cur):
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    fl = dis.calc(img8(prev), img8(cur), None)                          # pixels per 10 minutes
    return cv2.GaussianBlur(fl, (0, 0), SIG_FLOW)


def trace_maps(flow, leads, dt_sub=5.0, step=10.0):
    """backward trajectory tracing through the smoothed flow, re-sampled at the moving position each step"""
    h, w = flow.shape[:2]
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    px, py = gx.copy(), gy.copy()
    out, k = {}, dt_sub / step
    for i in range(1, int(max(leads) / dt_sub) + 1):
        u = cv2.remap(flow[..., 0], px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        v = cv2.remap(flow[..., 1], px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        px = px - u * k
        py = py - v * k
        if int(round(i * dt_sub)) in leads:
            out[int(round(i * dt_sub))] = (px.copy(), py.copy())
    return out


def prob_match(b, f):
    """keep the spatial pattern of b (blurred), take the value distribution of f"""
    m = (b > 0.5) | (f > 0.5)
    if not m.any():
        return f
    bv, fv = b[m], np.sort(f[m])
    order = np.argsort(bv, kind='stable')
    out, tmp = np.zeros_like(f), np.empty_like(bv)
    tmp[order] = fv
    out[m] = tmp
    return out


def forecast(prev, cur, leads):
    flow = smooth_flow(prev, cur)
    maps = trace_maps(flow, leads)
    out = {}
    for L in leads:
        px, py = maps[L]
        f = cv2.remap(cur, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        s = C_BLUR * L
        out[L] = prob_match(cv2.GaussianBlur(f, (0, 0), s), f) if s > 0.3 else f
    return out, flow, maps


# ---- Web Mercator output grid -----------------------------------------------------------------------
def merc_y(lat):
    return R_EARTH * np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))


def merc_lat(y):
    return np.degrees(2 * np.arctan(np.exp(y / R_EARTH)) - np.pi / 2)


def mercator_maps(w_src=1750, h_src=875):
    """cv2.remap coordinates that resample the lat/lon working grid onto a uniform Web Mercator grid"""
    W = w_src
    dx = R_EARTH * np.radians(LON_E - LON_W) / W
    y0, y1 = merc_y(LAT_BOT), merc_y(LAT_TOP)
    H = int(round((y1 - y0) / dx))
    ys = y1 - (np.arange(H) + 0.5) * (y1 - y0) / H
    lat = merc_lat(ys)
    lon = LON_W + (np.arange(W) + 0.5) * (LON_E - LON_W) / W
    mx = ((lon - LON_W) / CELL - 0.5).astype(np.float32)
    my = ((LAT_TOP - lat) / CELL - 0.5).astype(np.float32)
    return np.tile(mx, (H, 1)), np.tile(my[:, None], (1, W)), H, W


def to_mercator(z, cov, maps):
    mx, my, H, W = maps
    zz = cv2.remap(z.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    cc = cv2.remap(cov, mx, my, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    zq = np.clip(np.rint(zz), 0, 95)
    zq = np.where(zq < 10, 0, np.floor(zq / 5) * 5)                 # 5 dBZ steps, rounded down; below 10 dBZ is not drawn
    out = 1 + zq.astype(np.uint8)
    out[cc == 0] = 0
    return out


def national(img):
    """provisional coarse level: 4 x 4 block maximum of the reflectivity, lightly smoothed; coverage kept"""
    H, W = img.shape
    h, w = H // 4, W // 4
    a = img[:h * 4, :w * 4].reshape(h, 4, w, 4)
    covered = (a > 0).any(axis=(1, 3))
    z = np.where(a > 0, a.astype(np.int16) - 1, 0).max(axis=(1, 3)).astype(np.float32)
    z = cv2.GaussianBlur(z, (0, 0), 0.8)
    out = 1 + np.clip(np.rint(z), 0, 95).astype(np.uint8)
    out[~covered] = 0
    return out


_PNG = {'pool': None, 'jobs': []}


def _write_png(path, arr):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.fromarray(arr, 'L' if arr.ndim == 2 else 'RGB').save(path, optimize=True, compress_level=9)


def save_png(path, arr):
    """writes the image in a background thread (Pillow encodes without holding the GIL, so 4 threads encode about 4 images at once; the
    files are byte for byte those of a serial write; RESEARCH.md section 31). The caller must not change arr afterwards; png_wait() waits
    for every image written so far and raises the first error."""
    if _PNG['pool'] is None:
        _PNG['pool'] = cf.ThreadPoolExecutor(4)
    _PNG['jobs'].append(_PNG['pool'].submit(_write_png, path, arr))


def png_wait():
    jobs, _PNG['jobs'] = _PNG['jobs'], []
    for f in jobs:
        f.result()


def motion_vectors(flow, cur, spacing=24):
    """one vector per block where there is echo; flow is pixels per 10 min on the lat/lon working grid"""
    h, w = cur.shape
    vec = []
    for r in range(spacing // 2, h, spacing):
        for c in range(spacing // 2, w, spacing):
            blk = cur[max(0, r - spacing // 2):r + spacing // 2, max(0, c - spacing // 2):c + spacing // 2]
            if blk.max() < 25:
                continue
            lat = LAT_TOP - (r + 0.5) * CELL
            lon = LON_W + (c + 0.5) * CELL
            dx_km = flow[r, c, 0] * CELL * 111.32 * np.cos(np.radians(lat))
            dy_km = -flow[r, c, 1] * CELL * 111.2                         # image rows grow southward
            u, v = dx_km * 1000 / 600, dy_km * 1000 / 600                  # m/s east, north
            vec.append([round(lon, 2), round(lat, 2), round(float(u), 1), round(float(v), 1)])
    return vec


def pick_frames(keys_by_time, t0):
    marks = [t0 - dt.timedelta(minutes=5 * k) for k in range(N_PAST + 1)]
    stamps = sorted(keys_by_time)
    times = np.array([t.timestamp() for t in stamps])
    chosen = []
    for k, m in enumerate(marks):
        j = int(np.argmin(np.abs(times - m.timestamp())))
        if abs(times[j] - m.timestamp()) <= 150:
            chosen.append((-5 * k, stamps[j]))
    return chosen


FINE_PAST_MIN = 60                            # scans kept in the version 2 loop


def fine_outputs(fdir, keys, t0, tmaps, flow, maps, flags=None):
    """version 2 detail: one file per scan of the last hour (written once) and one forecast file per run; returns the meta entry"""
    import fine
    have = set()
    if '--fine-have' in sys.argv:
        have = set(re.findall(r'(\d{14})\.bin', open(sys.argv[sys.argv.index('--fine-have') + 1]).read()))
    stamps = sorted(t for t in keys if t >= t0 - dt.timedelta(minutes=FINE_PAST_MIN))
    allt = sorted(keys)
    def prev_of(t):                                                 # the scan nearest 4 minutes earlier, within 90 seconds
        m = t - dt.timedelta(minutes=4)
        c = min(allt, key=lambda x: abs((x - m).total_seconds()))
        return (keys[c], (t - c).total_seconds() / 60) if abs((c - m).total_seconds()) <= 90 else (None, 4.0)
    name = lambda t: f'radar/v2/scan/{t:%Y%m%d%H%M%S}.bin'
    jobs = [(keys[t], *prev_of(t)[:1], f'{fdir}/{name(t)}', t.isoformat() + 'Z', prev_of(t)[1], nearest_key(flags, t))
            for t in stamps if f'{t:%Y%m%d%H%M%S}' not in have]
    if jobs:
        with mp.get_context('spawn').Pool(min(4, len(jobs))) as pool:     # not fork: OpenCV's threads in this process can deadlock a forked child
            for (k, _, pth, _, _, _), (nb, nt) in zip(jobs, pool.starmap(scan_job, jobs)):
                print(f'scan {os.path.basename(pth)}: {nt} tiles, {nb / 1e6:.2f} MB')
    issued = t0.isoformat() + 'Z'
    fname = f'radar/v2/fcst/{t0:%Y%m%d%H%M%S}.bin'
    snow0 = hail0 = None
    k0 = nearest_key(flags, t0)
    if k0:
        try:
            fl = flag_raw(k0); snow0, hail0 = fl == 3, fl == 7
        except Exception as e:
            print('precipitation type unavailable:', repr(e)[:120])
    blob, n = fine.forecast_file(raw(keys[t0]), flow, tmaps, maps, issued, C_BLUR, None, snow=snow0, hail=hail0)
    os.makedirs(f'{fdir}/radar/v2/fcst', exist_ok=True)
    open(f'{fdir}/{fname}', 'wb').write(blob)
    print(f'forecast {fname}: {n} tiles, {blob.__len__() / 1e6:.2f} MB')
    return {'version': 2, 'zoom': fine.DZ, 'tile': fine.DSIZE, 'apron': fine.APRON,
            'scans': [{'time': t.isoformat() + 'Z', 'file': name(t)} for t in stamps],
            'forecast': {'issued': issued, 'file': fname, 'leads': list(LEADS), 'leads_all': sorted(tmaps)}}


def main():
    out_dir = sys.argv[1]
    at = None
    if '--at' in sys.argv:
        at = dt.datetime.strptime(sys.argv[sys.argv.index('--at') + 1], '%Y%m%d%H%M')
    now = at or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    days = [now.date()] + ([now.date() - dt.timedelta(days=1)] if now.hour < 2 else [])
    keys = {}
    try:
        for d in days:
            for k in list_day(d):
                t = key_time(k)
                if t and t <= now:
                    keys[t] = k
    except Exception as e:
        # NOAA's listing down for longer than the retries (about 2 minutes; 2026-12-20 16:10Z, 21:05Z, 2026-12-21 17:40Z): nothing is written,
        # so the workflow publishes nothing and the page keeps the previous radar run; the next run (5 minutes) tries again
        print(f'::warning::the MRMS listing did not answer ({repr(e)[:160]}); the radar is not updated in this run'); return 0
    if not keys:
        print('no files found'); return 0
    t0 = max(keys)
    age = (now - t0).total_seconds() / 60
    if age > MAX_AGE_MIN:
        print(f'newest file is {age:.0f} min old; nothing written'); return 0
    flags = {}
    if '--long' in sys.argv or '--fine' in sys.argv:            # precipitation type: preview only; without it there is no snow coloring
        try:
            for d in days:
                for k in list_day(d, FLAG_PFX):
                    t = key_time(k)
                    if t and t <= now:
                        flags[t] = k
        except Exception as e:
            print('precipitation type listing failed:', repr(e)[:120]); flags = {}
    chosen = pick_frames(keys, t0)
    have = dict(chosen)
    if 0 not in have or -10 not in have:
        print('missing the newest frame or the one 10 minutes earlier; nothing written'); return 0
    t_start = time.time()
    with mp.Pool(min(4, len(chosen))) as pool:
        here = pool.apply_async(spot, (keys[t0],))
        decoded = pool.map(decode, [keys[t] for _, t in chosen]); here = here.get()
    frames = {off: d for (off, _), d in zip(chosen, decoded)}
    del decoded
    t_dl = time.time() - t_start
    cur = frames[0][0].astype(np.float32)
    prev = frames[-10][0].astype(np.float32)
    long_dir = sys.argv[sys.argv.index('--long') + 1] if '--long' in sys.argv else None
    if long_dir:
        import longrange, transition
    fc, flow, tmaps = forecast(prev, cur, LEADS + (longrange.EXT_LEADS if long_dir else ()))
    cov0 = frames[0][1]
    maps = mercator_maps()
    H, W = maps[2], maps[3]
    os.makedirs(out_dir, exist_ok=True)
    # the strength at the spot itself, now and carried along like the frames: the written "light, moderate, heavy" and the solid bars (soon.py)
    def emit_spot(name, z):
        save_png(f'{out_dir}/spot/{name}.png', to_mercator(z, cov0, maps))
    emit_spot('o0', here)
    for L in LEADS:
        f = cv2.remap(here, *tmaps[L], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        emit_spot(f'f{L}', prob_match(cv2.GaussianBlur(f, (0, 0), C_BLUR * L) if C_BLUR * L > 0.3 else f, f))
    listing = []
    def emit(name, lead, kind, when, z, cov):
        img = to_mercator(z, cov, maps)
        save_png(f'{out_dir}/regional/{name}.png', img)
        save_png(f'{out_dir}/national/{name}.png', national(img))
        listing.append({'name': name, 'minutes': lead, 'kind': kind, 'time': when.isoformat() + 'Z'})
    for off in sorted(frames):
        z, cov = frames[off]
        emit(f'o{off}', off, 'obs', t0 + dt.timedelta(minutes=off), z, cov)
    for L in LEADS:
        emit(f'f{L}', L, 'fcst', t0 + dt.timedelta(minutes=L), fc[L], cov0)
    long_meta, t_long = None, time.time()
    cats = {}
    if long_dir:
        snow, hail, hrrr_hours = {}, {}, {}
        try:                                                        # snow and hail shares per frame: the scans' own, carried along for the forecast
            with mp.Pool(4) as pool:
                fr = pool.map(type_frac, [nearest_key(flags, t0 + dt.timedelta(minutes=off)) for off in sorted(frames)])
            snow = {f'o{off}': f[0] for off, f in zip(sorted(frames), fr) if f is not None}
            hail = {f'o{off}': f[1] for off, f in zip(sorted(frames), fr) if f is not None}
            for d in (snow, hail):
                if 'o0' in d:
                    for L, (px, py) in tmaps.items():
                        f = cv2.remap(d['o0'], px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
                        d[f'f{L}'] = cv2.GaussianBlur(f, (0, 0), C_BLUR * L) if C_BLUR * L > 0.3 else f
        except Exception as e:
            print('snow and hail shares failed:', repr(e)[:160]); snow, hail = {}, {}
        def extrap_at(L):                                           # the radar forecast at any multiple of 5 minutes
            if L not in fc:
                px, py = trace_maps(flow, (L,))[L]
                f = cv2.remap(cur, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
                fc[L] = prob_match(cv2.GaussianBlur(f, (0, 0), C_BLUR * L), f)
            return fc[L]
        try:                                                        # preview only; never block the radar
            long_meta = longrange.build(long_dir, t0, cur, cov0, flow, maps, extrap_at, snow, hail, cats, hrrr_hours)
        except Exception as e:
            print('long range failed:', repr(e))
    t_long = time.time() - t_long
    precip_meta, trans_meta, t_trans, keep = None, None, 0.0, None
    if long_dir:
        # the change to the NBM (A3 50, pipeline/transition.py) is no longer made since 2026-12-22: the map shows the radar handed over to
        # the HRRR after 2 hours, and the hours H+2 to H+5 are made from its chance (RESEARCH 57, pipeline/soon.py). TRANSITION_FRAMES turns it back on
        keep = {L: None for L in (0,) + transition.VLEADS} if TRANSITION_FRAMES else None
        # the trajectories carried on to 5 hours fed only the change to the NBM; every other output keeps tmaps (to 2 hours)
        tall = {**trace_maps(flow, tuple(L for L in transition.VLEADS if L not in tmaps)), **tmaps} if TRANSITION_FRAMES else tmaps
        try:                                                        # the learned estimate (pipeline/present.py) when its model loads
            precip_meta = learned_precip(long_dir, t0, tall, cov0, maps, cats, keep)
        except Exception as e:
            print('learned precipitation failed:', repr(e)[:200])
        if precip_meta is None:
            try:                                                    # else the MRMS flag; without either the page uses 20 dBZ
                precip_meta = precip_outputs(long_dir, t0, flags, tmaps, cov0, maps)
            except Exception as e:
                print('precipitation flag frames failed:', repr(e)[:160])
        t_trans = time.time()
        if precip_meta is not None and TRANSITION_FRAMES:
            try:                                                    # the change to the NBM, 2.5 to 5 hours (not drawn by the page)
                trans_meta = transition.build(long_dir, t0, keep, save_png)
            except Exception as e:
                print('transition failed:', repr(e)[:200])
        if transition.LAST_NBM is None:                             # the newest hourly NBM 1-hour chances, for the hours' chances (soon.py)
            transition.LAST_NBM = transition.nbm_chance(t0)
        if long_meta and precip_meta:
            try:                                                    # the map after 2 hours as one finished field (pipeline/field.py, RESEARCH 51)
                import field
                png_wait()                                          # it reads the estimate's frames as published
                long_meta['field'] = field.build(long_dir, t0, long_meta, precip_meta, {'west': LON_W, 'east': LON_E, 'south': LAT_BOT, 'north': LAT_TOP},
                                                 hrrr_hours, transition.LAST_NBM)
            except Exception as e:                                  # the page then draws the blend and the estimate as before
                print('field failed:', repr(e)[:200])
        t_trans = time.time() - t_trans
        keep = tall = None
    listing.sort(key=lambda f: f['minutes'])
    nat_h, nat_w = national(to_mercator(frames[0][0], cov0, maps)).shape
    fine_meta, t_fine = None, time.time()
    if '--fine' in sys.argv:
        try:                                                        # the version 2 files only feed the preview page; never block the radar
            fine_meta = fine_outputs(sys.argv[sys.argv.index('--fine') + 1], keys, t0, tmaps, flow, maps, flags)
        except Exception as e:
            print('version 2 detail failed:', repr(e))
    t_fine = time.time() - t_fine
    meta = {
        'version': 1,
        'issued': t0.isoformat() + 'Z',
        'generated': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'source': 'NOAA MRMS MergedReflectivityQCComposite 00.50',
        'method': 'optical-flow trajectory tracing with probability-matched smoothing',
        'horizon_minutes': max(LEADS),
        'encoding': '0 = no radar coverage; otherwise 1 + reflectivity in dBZ (0, or 10 to 95 in steps of 5, rounded down)',
        'bounds': {'west': LON_W, 'east': LON_E, 'south': LAT_BOT, 'north': LAT_TOP, 'projection': 'EPSG:3857'},
        'levels': {'regional': {'width': W, 'height': H, 'cell_km': 4.4}, 'national': {'width': nat_w, 'height': nat_h, 'cell_km': 17.6}},
        'frames': listing,
        'motion': 'motion.json',
        **({'fine': fine_meta} if fine_meta else {}),
        **({'long': long_meta} if long_meta else {}),
        **({'precip': precip_meta} if precip_meta else {}),
        **({'transition': trans_meta} if trans_meta else {}),
        **({'uses': dict(USES)} if USES else {}),
        'seconds': {'download_decode': round(t_dl, 1), 'long': round(t_long, 1), 'fine': round(t_fine, 1), 'transition': round(t_trans, 1), 'total': round(time.time() - t_start, 1)},
    }
    png_wait()                                                      # every image is written before meta.json and soon.build reads them
    json.dump(meta, open(f'{out_dir}/meta.json', 'w'), separators=(',', ':'))
    if long_dir:
        try:                                                        # the radar part at any place, for the Worker (pipeline/soon.py)
            import soon
            sec, size = soon.build(out_dir, long_dir, meta)
            print(f'radar part for the Worker: {size / 1e6:.1f} MB in {sec} s')
        except Exception as e:
            print('radar part for the Worker failed:', repr(e)[:200])
    json.dump({'issued': meta['issued'], 'units': 'm/s', 'vectors': motion_vectors(flow, cur)},
              open(f'{out_dir}/motion.json', 'w'), separators=(',', ':'))
    print(f"issued {meta['issued']}  frames {len(listing)}  {meta['seconds']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
