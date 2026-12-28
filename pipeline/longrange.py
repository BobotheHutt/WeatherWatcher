"""Radar forecast beyond 90 minutes for the map: radar extrapolation to 2 hours, then radar handed over to the HRRR.

Used by nowcast.py --long DIR. Writes, for one nowcast run issued at t0, to DIR/radar/v3/<t0>/ (the R2 bucket ww-data):
    regional/f95.png ... f120.png       radar extrapolation, 95 to 120 minutes (same method and encoding as f5 ... f90)
    regional/mNNN.png                   the blend at each whole hour from 2 to 6 hours after t0 (NNN = minutes after t0)
    national/...                        the same frames on the coarse grid
    flow/fc.png                         the motion of the radar forecast (the page moves the 4.4 km frames along it between frames)
    flow/mNNN.png                       the motion from the frame before mNNN to mNNN (optical flow between the two frames)
    snow-regional.bin, snow-national.bin   the share of precipitation that is snow for every frame of the run (past, radar forecast,
                                        model hours), one gray PNG per frame (0 to 255) on the grid of that level, packed as fine.pack
                                        does with the index {"v": 3, "frames": {name: [offset, length]}}. From MRMS PrecipFlag for the
                                        scans, carried along with the radar forecast, and the HRRR's categorical snow for the model hours.
    hail-regional.bin, hail-national.bin   the same for the share that is rain mixed with hail (PrecipFlag 7), for the scans and the
                                        radar forecast only (the HRRR has no hail category).
Flow images use the encoding of fine.flow_png. Returns the entry nowcast.py puts in meta.json under "long".

The blend is the method chosen and tested in docs/RESEARCH.md section 4, with the settings frozen there
(blend@{"sig":16,"ds":4,"tau":6,"tb":3,"amp":"now","match":1}):
  - the model's field for "now" is the HRRR field valid at the whole hour nearest t0, from the newest run whose fields are published;
  - offset = DIS optical flow from that field to the radar at t0, on a 4x coarser grid, smoothed (sigma 16 cells), capped at 40 cells;
  - the HRRR field for each later hour is moved by the offset times exp(-L / 6 h), and its values mapped so that the model's "now"
    has the radar's value distribution at t0;
  - the radar extrapolation and that field are averaged with weight exp(-L / 3 h) on the extrapolation, then probability matched to
    the member with the larger weight.
L is the time after t0 in hours. In the research, t0 was a whole hour; here it is the time of the newest scan, and the model's "now"
is the field nearest to it (up to 30 minutes away). Outside the HRRR domain the model frames show no coverage.
"""
import os, math, datetime as dt, urllib.request, concurrent.futures as cf
import numpy as np, cv2
import outside
from PIL import Image

HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
HRRR_NOMADS = 'https://nomads.ncep.noaa.gov/pub/data/nccf/com/hrrr/prod'      # NCEP's own server: the same files, kept about 2 days
EXT_LEADS = tuple(range(95, 121, 5))          # radar extrapolation beyond the 90 minutes of the main frames
RADAR_END = 120                               # minutes: the radar forecast ends here, the blend starts after
LONG_END = 360                                # minutes: the last blend frame is the first whole hour at or after this
MODEL_HOURS = True                            # the blend with the HRRR to about 6 hours: off in step 6 (the store's 50% hours to 48 hours),
                                              # back on 2026-12-22 by the owner's decision (docs/AUDIT3.md) until the map's chance shading is tested
SIG, DS, CAP, TAU, TB = 16, 4, 40, 6.0, 3.0   # frozen settings (RESEARCH.md section 4)
RAMP = True                                   # frames every 5 minutes from 125 minutes to the first whole hour, the HRRR's weight rising from 0 at
                                              # 2 hours to the blend's own at that hour, the value distribution moving from the radar forecast's to
                                              # the HRRR's over the same frames (research/t9h.py, RESEARCH 50; on since 2026-12-22, the owner's decision)
OUTSIDE = 255


def http(url, rng=None, tries=3):
    for k in range(tries):
        try:
            h = {'User-Agent': 'weatherwatcher'}
            if rng:
                h['Range'] = f'bytes={rng[0]}-{rng[1]}'
            return outside.open(urllib.request.Request(url, headers=h), timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code == 404 or k == tries - 1:
                raise
        except Exception:
            if k == tries - 1:
                raise


def hrrr_url(run, fh, base=HRRR):
    return f'{base}/hrrr.{run:%Y%m%d}/conus/hrrr.t{run:%H}z.wrfsfcf{fh:02d}.grib2'


_src = {}
def source(run, fh):
    """(url, .idx lines) of a published file: the AWS copy, else NOMADS (in the AWS copy, the 23 UTC run's files written after midnight
    arrive about 50 minutes late every night; NOMADS has them within minutes); None if neither has it yet. The whole file has to be there, by the
    four characters every GRIB file ends with: NOMADS lists a file up to about half a minute before it can be read"""
    k = (run, fh)
    if k not in _src:
        for base in (HRRR, HRRR_NOMADS):
            url = hrrr_url(run, fh, base)
            try:
                idx = http(url + '.idx').decode().splitlines()
                if http(url, ('', 4)) != b'7777':            # the last four bytes
                    continue
                _src[k] = (url, idx); break
            except Exception:
                continue
        else:
            return None
    return _src[k]


_maps = None
def target_maps(g):
    """index of the HRRR point nearest to each 0.01 degree cell; as research/fetch_hrrr.py"""
    global _maps
    if _maps is None:
        import pyproj
        p = pyproj.Proj(g.projparams)
        lats, lons = g.latlons()
        x0, y0 = p(lons[0, 0], lats[0, 0])
        lat = (55 - (np.arange(3500) + 0.5) * 0.01).astype(np.float64)
        lon = (-130 + (np.arange(7000) + 0.5) * 0.01).astype(np.float64)
        ny, nx = g.values.shape
        jj = np.empty((3500, 7000), np.int32); ii = np.empty((3500, 7000), np.int32)
        for r0 in range(0, 3500, 500):                                 # in bands, to keep memory low
            LON, LAT = np.meshgrid(lon, lat[r0:r0 + 500])
            x, y = p(LON, LAT)
            ii[r0:r0 + 500] = np.rint((x - x0) / 3000).astype(np.int32)
            jj[r0:r0 + 500] = np.rint((y - y0) / 3000).astype(np.int32)
        ok = (ii >= 0) & (ii < nx) & (jj >= 0) & (jj < ny)
        _maps = (np.where(ok, jj, 0), np.where(ok, ii, 0), ok)
    return _maps


def pool4(v):
    return v.reshape(875, 4, 1750, 4).max(axis=(1, 3))


def message(run, fh, name):
    """one message of the HRRR wrfsfc file, by the text of its .idx line"""
    import pygrib
    url, idx = source(run, fh) or (None, None)
    if url is None:
        raise RuntimeError(f'HRRR {run:%Y%m%d%H} f{fh:02d} is not published')
    k = next(i for i, l in enumerate(idx) if name in l)
    a = int(idx[k].split(':')[1]); b = int(idx[k + 1].split(':')[1]) - 1 if k + 1 < len(idx) else ''
    return pygrib.fromstring(http(url, (a, b)))


def csnow(run, fh):
    """the HRRR's categorical snow (0 or 1) as a share per 0.04 degree cell"""
    g = message(run, fh, ':CSNOW:surface:')
    jj, ii, ok = target_maps(g)
    v = (np.ma.filled(g.values, 0)[jj, ii] > 0.5) & ok
    return v.reshape(875, 4, 1750, 4).mean(axis=(1, 3)).astype(np.float32)


def categories(run, fh):
    """the HRRR's precipitation categories as shares per 0.04 degree cell: (any category: snow, rain, freezing rain or ice pellets; snow;
    freezing rain or ice pellets)"""
    out = {}
    for k in ('CSNOW', 'CRAIN', 'CFRZR', 'CICEP'):
        g = message(run, fh, f':{k}:surface:')
        jj, ii, ok = target_maps(g)
        out[k] = (np.ma.filled(g.values, 0)[jj, ii] > 0.5) & ok
    share = lambda v: v.reshape(875, 4, 1750, 4).mean(axis=(1, 3)).astype(np.float32)
    return share(out['CSNOW'] | out['CRAIN'] | out['CFRZR'] | out['CICEP']), share(out['CSNOW']), share(out['CFRZR'] | out['CICEP'])


def snow_pack(snow, maps, level):
    """{frame name: share on the 0.04 degree grid} -> the packed file for one level"""
    import fine, io
    mx, my, H, W = maps
    wr, idx = fine.Writer(), {}
    for name, f in snow.items():
        m = cv2.remap(f.astype(np.float32), mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        if level == 'national':
            m = m[:H // 4 * 4, :W // 4 * 4].reshape(H // 4, 4, W // 4, 4).mean(axis=(1, 3))
        b = io.BytesIO()
        Image.fromarray(np.clip(np.rint(m * 255), 0, 255).astype(np.uint8), 'L').save(b, 'PNG', compress_level=9)
        idx[name] = wr.add(b.getvalue())
    return fine.pack({'v': 3, 'frames': idx}, wr.blobs)


def refc(run, fh):
    """HRRR composite reflectivity (the first field of the wrfsfc file) on the 0.04 degree grid: uint8 dBZ, 255 outside the domain"""
    import pygrib
    url, idx = source(run, fh) or (None, None)
    if url is None:
        raise RuntimeError(f'HRRR {run:%Y%m%d%H} f{fh:02d} is not published')
    if 'REFC' not in idx[0]:
        raise RuntimeError('REFC is not the first field')
    g = pygrib.fromstring(http(url, (0, int(idx[1].split(':')[1]) - 1)))
    jj, ii, ok = target_maps(g)
    v = np.clip(np.ma.filled(g.values, 0), 0, 95)[jj, ii]
    z = pool4(np.rint(v)).astype(np.uint8)
    z[~pool4(ok)] = OUTSIDE
    return z


def published(run, fh):
    return source(run, fh) is not None


def pick_run(t0, valid_hours):
    """the newest HRRR run (started 1 to 3 hours before t0) that has every hour needed; (run, {valid: forecast hour}). Every one is looked for: a
    run's hours do not come out in order (2026-12-24, the 14 UTC run: hour 7 came 38 minutes after hour 8, and six radar runs had no map after 2 hours)"""
    base = t0.replace(minute=0, second=0, microsecond=0)
    for back in (1, 2, 3):
        run = base - dt.timedelta(hours=back)
        fhs = {v: int((v - run).total_seconds() // 3600) for v in valid_hours}
        with cf.ThreadPoolExecutor(6) as ex:
            if all(ex.map(lambda fh: published(run, fh), sorted(set(fhs.values()), reverse=True))):
                return run, fhs
    return None, None


def offset(model_now, obs_now):
    """flow from the model field to the observed field, in 0.04 degree cells (research/displace.py offset with ds 4, sig 16, cap 40)"""
    from nowcast import img8
    a, b = img8(model_now), img8(obs_now)
    h, w = a.shape
    a = a[:h // DS * DS, :w // DS * DS].reshape(h // DS, DS, w // DS, DS).max(axis=(1, 3))
    b = b[:h // DS * DS, :w // DS * DS].reshape(h // DS, DS, w // DS, DS).max(axis=(1, 3))
    fl = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(a, b, None)
    fl = cv2.resize(fl, (model_now.shape[1], model_now.shape[0]), interpolation=cv2.INTER_LINEAR) * DS
    fl = cv2.GaussianBlur(fl, (0, 0), SIG)
    m = np.hypot(fl[..., 0], fl[..., 1])
    return fl * np.minimum(1, CAP / np.maximum(m, 1e-6))[..., None]


def move(field, fl, wgt):
    h, w = field.shape
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(field, gx - fl[..., 0] * wgt, gy - fl[..., 1] * wgt, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def value_map(model_now, obs_now, mask):
    mv = np.rint(model_now[mask]).astype(int); ov = np.rint(obs_now[mask]).astype(int)
    cm = np.cumsum(np.bincount(mv, minlength=96)[:96]) / mv.size
    co = np.cumsum(np.bincount(ov, minlength=96)[:96]) / ov.size
    m = np.searchsorted(co, cm, side='left').clip(0, 95).astype(np.float32)
    m[0] = 0             # dry stays dry: with fewer 0 dBZ cells on the radar than in the model, 0 would map to an echo everywhere (RESEARCH 51)
    return m


def prob_match_mix(raw, ext, f, q):
    """keep the spatial pattern of raw, take the value distribution q x (the radar forecast's) + (1 - q) x (the HRRR field's), quantile by
    quantile (nowcast.prob_match with a mixed target; q = 1 or 0 is matching to one member)"""
    m = (raw > 0.5) | (ext > 0.5) | (f > 0.5)
    if not m.any():
        return raw
    tv = q * np.sort(ext[m]) + (1 - q) * np.sort(f[m])
    order = np.argsort(raw[m], kind='stable')
    out, tmp = np.zeros_like(raw), np.empty_like(tv)
    tmp[order] = tv
    out[m] = tmp
    return out


def pair_motion(a, b, minutes):
    """motion from frame a to frame b (0.04 degree grid), as cells per 10 minutes, smoothed like the radar forecast's motion"""
    from nowcast import img8, SIG_FLOW
    fl = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(img8(a), img8(b), None)
    return cv2.GaussianBlur(fl, (0, 0), SIG_FLOW) * (10 / minutes)


def build(out_dir, t0, cur, cov0, flow, maps, extrap_at, snow=None, hail=None, cats=None, hours=None):
    """everything under radar/v3/<t0>/; extrap_at(minutes) gives the radar extrapolation (0.04 degree grid) at a multiple of 5 minutes.
    cats: filled with {model frame name: (weight of the radar side, HRRR any-category share, snow share, freezing rain or ice pellets share)} for the learned
    precipitation's own handover (present.build). hours: filled with {'minutes', 'F', 'A'}, the HRRR hours from the one before 2 hours on the
    map's grid, reflectivity codes and 1 + percent of any precipitation (0 outside), both moved by the position correction (pipeline/field.py)"""
    import nowcast as N, fine
    base = f'radar/v3/{t0:%Y%m%d%H%M%S}/'
    root = os.path.join(out_dir, base)
    def save(level, name, img):
        p = os.path.join(root, level, name + '.png'); os.makedirs(os.path.dirname(p), exist_ok=True)
        Image.fromarray(img, 'L').save(p, optimize=True, compress_level=9)
    def emit(name, z, cov):
        img = N.to_mercator(z, cov, maps)
        save('regional', name, img); save('national', name, N.national(img))
    def save_flow(name, fl):
        p = os.path.join(root, 'flow', name + '.png'); os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'wb').write(fine.flow_png(fl, maps))
    frames = []
    for L in EXT_LEADS:
        emit(f'f{L}', extrap_at(L), cov0)
        frames.append({'name': f'f{L}', 'minutes': L, 'kind': 'fcst', 'time': (t0 + dt.timedelta(minutes=L)).isoformat() + 'Z'})
    save_flow('fc', flow)
    out = {'base': base, 'frames': frames, 'flow': 'fc', 'model': None}
    # the blend at whole hours after the radar forecast ends (MODEL_HOURS)
    first = (t0 + dt.timedelta(minutes=RADAR_END)).replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    valid = [first + dt.timedelta(hours=k) for k in range(8) if first + dt.timedelta(hours=k - 1) < t0 + dt.timedelta(minutes=LONG_END)]
    now_h = (t0 + dt.timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
    try:
        if not MODEL_HOURS:
            raise RuntimeError('off since docs/REDESIGN.md step 6')
        run, fhs = pick_run(t0, [now_h, first - dt.timedelta(hours=1)] + valid)
        if run is None:
            raise RuntimeError('no HRRR run with the fields needed')
        H0 = refc(run, fhs[now_h])
        mask0 = H0 != OUTSIDE
        model_now = np.where(mask0, H0, 0).astype(np.float32)
        fl = offset(model_now, cur)
        lut = value_map(model_now, cur, mask0)
        prev, prev_m, mframes = extrap_at(RADAR_END), RADAR_END, []
        ramp_end, skipped = None, None
        if RAMP:                                    # the ramp from the radar forecast at 2 hours into the blend at a whole hour
            # it ends at the first whole hour at least 30 minutes after 2 hours (the first one, or the next when the first comes sooner:
            # a ramp of 5 to 25 minutes made the largest changes, research/t9h.py on the development dates); a first hour inside the
            # ramp is not drawn (its file is kept for the comparison of the research script)
            ramp_end = first if (first - t0).total_seconds() / 60 - RADAR_END >= 30 else first + dt.timedelta(hours=1)
            if ramp_end not in fhs:
                ramp_end = first
            fm = (ramp_end - t0).total_seconds() / 60
            def hfield(fh, Lh):
                Hv = refc(run, fh); ins = Hv != OUTSIDE
                f = move(np.where(ins, Hv, 0).astype(np.float32), fl, math.exp(-Lh / TAU))
                return lut[np.rint(np.clip(f, 0, 95)).astype(int)], ins
            hrs, hcache = {}, {}
            def hat(v):                             # the HRRR field valid at whole hour v, moved and mapped; cached
                if v not in hcache:
                    fh = fhs.get(v, int((v - run).total_seconds() // 3600))
                    hcache[v] = hfield(fh, (v - t0).total_seconds() / 3600)
                return hcache[v]
            a_end = math.exp(-(fm / 60) / TB)
            for L in range(RADAR_END + 5, int(fm), 5):
                tL = t0 + dt.timedelta(minutes=L)
                ha = tL.replace(minute=0, second=0, microsecond=0); hb = ha + dt.timedelta(hours=1)
                (Fa, ia), (Fb, ib) = hat(ha), hat(hb)
                u = (tL - ha).total_seconds() / 3600
                f = (1 - u) * Fa + u * Fb
                a = 1 - (1 - a_end) * (L - RADAR_END) / (fm - RADAR_END)
                ext = extrap_at(L)
                # the value distribution moves gradually from the radar forecast's to the one the first whole-hour frame is matched to
                # (the member with the larger weight there), so no frame switches it (RESEARCH 50: the switch at a = 0.5 made the ramp's
                # largest change); q runs from 1 at 120 minutes to the end value at the first whole hour
                q_end = 1.0 if a_end >= 0.5 else 0.0
                q = 1 - (1 - q_end) * (L - RADAR_END) / (fm - RADAR_END)
                g = prob_match_mix((a * ext + (1 - a) * f).astype(np.float32), ext.astype(np.float32), f.astype(np.float32), q)
                name = f'r{L}'
                emit(name, g, ((cov0 > 0) & ia & ib & mask0).astype(np.uint8))
                mframes.append({'name': name, 'minutes': L, 'kind': 'fcst', 'time': (t0 + dt.timedelta(minutes=L)).isoformat() + 'Z', 'ramp': round(a, 4), 'match': round(q, 4)})
                if snow is not None and 'f120' in snow:
                    try:
                        if 'sn_first' not in locals():
                            sn_first = csnow(run, fhs[ramp_end])
                        snow[name] = a * snow['f120'] + (1 - a) * sn_first
                    except Exception:
                        pass
                prev, prev_m = g, L
        for v in valid:
            if ramp_end is not None and v < ramp_end:   # a whole hour inside the ramp: written for the comparison, not drawn
                skipped = v
            Hv = refc(run, fhs[v])
            inside = Hv != OUTSIDE
            mins = (v - t0).total_seconds() / 60
            Lh = mins / 60
            f = move(np.where(inside, Hv, 0).astype(np.float32), fl, math.exp(-Lh / TAU))
            f = lut[np.rint(np.clip(f, 0, 95)).astype(int)]
            ext = extrap_at(int(round(mins / 5) * 5))
            a = math.exp(-Lh / TB)
            g = N.prob_match((a * ext + (1 - a) * f).astype(np.float32), (ext if a >= 0.5 else f).astype(np.float32))
            name = f'm{int(round(mins))}'
            emit(name, g, ((cov0 > 0) & inside & mask0).astype(np.uint8))
            if skipped == v:
                out['ramp_skipped'] = {'name': name, 'minutes': int(round(mins))}
                continue
            save_flow(name, pair_motion(prev, g, mins - prev_m))
            mframes.append({'name': name, 'minutes': int(round(mins)), 'kind': 'model', 'time': v.isoformat() + 'Z', 'flow': name})
            if snow is not None or cats is not None:
                try:
                    anyc, sn, ic = categories(run, fhs[v])
                    if snow is not None:
                        snow[name] = sn
                    if cats is not None:
                        cats[name] = (a, anyc, sn, ic)
                except Exception as e:
                    print('HRRR precipitation categories unavailable:', repr(e)[:120])
            prev, prev_m = g, mins
        if hours is not None:                       # for the one field after 2 hours (pipeline/field.py); without it the older frames are drawn
            try:
                got = {'minutes': [], 'F': [], 'A': []}
                for v in [first - dt.timedelta(hours=1)] + valid:
                    Lh = (v - t0).total_seconds() / 3600; fh = fhs.get(v, int((v - run).total_seconds() // 3600)); w = math.exp(-Lh / TAU)
                    Hv = refc(run, fh); c = (Hv != OUTSIDE).astype(np.uint8)
                    f = lut[np.rint(np.clip(move(np.where(c > 0, Hv, 0).astype(np.float32), fl, w), 0, 95)).astype(int)]
                    nm = f'm{int(round(Lh * 60))}'
                    anyc = cats[nm][1] if cats and nm in cats else categories(run, fh)[0]
                    a = np.clip(move(np.nan_to_num(np.asarray(anyc, np.float32)), fl, w), 0, 1) * 100
                    a = 1 + np.rint(cv2.remap(a, maps[0], maps[1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)).astype(np.uint8)
                    a[cv2.remap(c, maps[0], maps[1], cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0) == 0] = 0
                    got['minutes'].append(Lh * 60); got['F'].append(N.to_mercator(f, c, maps)); got['A'].append(a)
                hours.update(got)
            except Exception as e:
                print('HRRR hours for the field unavailable:', repr(e)[:160])
        out['model'] = {'run': run.isoformat() + 'Z', 'now': now_h.isoformat() + 'Z', 'frames': mframes}
        out['frames'] += mframes
    except Exception as e:
        print('long range: no model frames:', repr(e)[:200])
    for kind, d in (('snow', snow), ('hail', hail)):                  # hail: radar frames only (the HRRR has no hail category)
        if not d:
            continue
        try:
            out[kind] = {}
            for level in ('regional', 'national'):
                p = os.path.join(root, f'{kind}-{level}.bin'); open(p, 'wb').write(snow_pack(d, maps, level))
                out[kind][level] = base + f'{kind}-{level}.bin'
        except Exception as e:
            print(f'{kind} files failed:', repr(e)[:160]); out.pop(kind, None)
    return out
