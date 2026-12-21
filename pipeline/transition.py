#!/usr/bin/env python3
"""The change from the radar part to the NBM, 2.5 to 5 hours after issue (docs/RESEARCH.md sections 35c and 35e; docs/TRANSITION.md).

Two pieces:

1. Once an hour (hourly workflow, job nbm1h): the NBM 1-hour chance of 0.01 inch or more from the newest hourly NBM run, for forecast hours
   1 to 14, on the map's regional grid (Web Mercator, the grid of radar/v3/<issue>/precip/regional/), nearest NBM point per pixel:
       python pipeline/transition.py nbm OUT_DIR [--at YYYYmmddHH]
   writes OUT_DIR/nbm1h/<run>/chance.bin (zlib of uint8 planes (hours, H, W): the chance in percent, 255 where missing),
   OUT_DIR/nbm1h/<run>/meta.json (run, the hour each plane ends, shape) and OUT_DIR/nbm1h/latest.json (pointer).

2. In every radar run (nowcast.py --long): build() reads the newest of those files and draws the change as tested on held-out dates
   (RESEARCH.md 35e, rule A3 50):
     v(t)  the learned estimate carried along the radar forecast (red channel codes of precip/f*.png, value (code - 1) / 20), 120 to 300 minutes;
     c(t)  the NBM 1-hour chance, blended linearly between the midpoints of the hours, 120 to 330 minutes;
     W(t)  the weight on v: 1 to 150 minutes, 0.75 at 180 and 210, 0.5 at 240, 0.25 at 270, 0 from 300 (linear between);
     P2(t) W v + (1 - W) c, its values replaced by the weighted quantiles W sort(v) + (1 - W) sort(c) over the covered pixels
           (covered: radar coverage at issue and an NBM value in every hour);
     A3 50 P2 at the anchors 150, 200, 250 and 300 minutes; between two anchors the pixels that change side of 0.5 change in the order of the
           linear interpolation, an equal number in each 5-minute frame, and the pixels on the same side at both anchors stay on it.
   Frames 125 to 330 minutes every 5 minutes are written to radar/v3/<issue>/transition/{regional,national}/fNNN.png, red channel only,
   encoded as the precip frames (0 = no coverage, otherwise 1 + round(20 x value); drawn where the value is 0.5 or more, code 11). The
   page does not draw them yet: the map draws the estimate's states from step 6 of docs/REDESIGN.md (open point 2).
"""
import os, sys, json, zlib, time, argparse, datetime as dt
import concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

NBM = 'https://noaa-nbm-grib2-pds.s3.amazonaws.com'
SOURCE = os.environ.get('WW_NBM1H', 'https://data.weatherwatcher.net/nbm1h/')
FH = tuple(range(1, 15))                               # forecast hours kept: enough for issue times up to 3 hours after the run
VLEADS = tuple(range(120, 301, 5))                    # the radar part's frames used (weight 0 from 300 minutes)
T = np.arange(120, 331, 5)                             # frames of the change (120 is the radar part's own frame, not written)
KNOTS = ((150, 1.0), (180, 0.75), (210, 0.75), (240, 0.5), (270, 0.25), (300, 0.0))
WR = np.interp(T, [k[0] for k in KNOTS], [k[1] for k in KNOTS])        # float64, as tested (ties sort as in research/t9g.py)
ANCHORS = (150, 200, 250, 300)                          # A3 50
LAST_NBM = None                                         # the NBM file the last build used, for pipeline/soon.py's hour chances


def log(*a):
    print(f'[{dt.datetime.now(dt.timezone.utc):%H:%M:%S}] transition:', *a, flush=True)


# ---- 1. the NBM 1-hour chance on the regional grid (hourly) -----------------------------------------------------------
def regional_latlon():
    import nowcast as N
    _, _, H, W = N.mercator_maps()
    y0, y1 = N.merc_y(N.LAT_BOT), N.merc_y(N.LAT_TOP)
    lat = N.merc_lat(y1 - (np.arange(H) + 0.5) * (y1 - y0) / H)
    lon = N.LON_W + (np.arange(W) + 0.5) * (N.LON_E - N.LON_W) / W
    return np.meshgrid(lon, lat)[::-1]


def nbm_message(run, fh):
    import corrlib as C, pygrib
    url = f'{NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{fh:03d}.co.grib2'
    idx = C.http(url + '.idx').decode().splitlines()
    name = f'APCP:surface:{fh - 1}-{fh} hour acc fcst:prob >0.254:prob fcst 255/255'
    k = next(i for i, l in enumerate(idx) if ':'.join(l.split(':')[3:]) == name)
    end = int(idx[k + 1].split(':')[1]) - 1 if k + 1 < len(idx) else None
    return pygrib.fromstring(C.http(url, (int(idx[k].split(':')[1]), end)))


def newest_run(at):
    """the newest hourly NBM run at or before the hour `at` whose last kept forecast hour has its 1-hour chance"""
    import corrlib as C
    for back in range(1, 5):
        run = at - dt.timedelta(hours=back)
        url = f'{NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{max(FH):03d}.co.grib2.idx'
        try:
            if f':APCP:surface:{max(FH) - 1}-{max(FH)} hour acc fcst:prob >0.254:' in C.http(url, tries=2).decode():
                return run
        except Exception:
            pass
    return None


def nbm_job(out_dir, at):
    import corrlib as C
    from scipy.spatial import cKDTree
    t1 = time.time()
    run = newest_run(at)
    if run is None:
        log('no NBM run with the 1-hour chances found'); return 1
    with cf.ThreadPoolExecutor(7) as ex:
        msgs = list(ex.map(lambda f: nbm_message(run, f), FH))
    la, lo = regional_latlon()
    gla, glo = msgs[0].latlons(); glo = np.where(glo > 180, glo - 360, glo)
    nb = cKDTree(C.xyz(gla.ravel(), glo.ravel())).query(C.xyz(la.ravel(), lo.ravel()))[1]
    planes = []
    for g in msgs:
        v = np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel()[nb].reshape(la.shape)
        planes.append(np.where(np.isfinite(v), np.clip(np.rint(v), 0, 100), 255).astype(np.uint8))
    d = os.path.join(out_dir, 'nbm1h', f'{run:%Y%m%d%H}')
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, 'chance.bin'), 'wb').write(zlib.compress(np.stack(planes).tobytes(), 6))
    meta = {'run': run.isoformat() + 'Z', 'hour_ends': [(run + dt.timedelta(hours=f)).isoformat() + 'Z' for f in FH],
            'shape': [len(FH)] + list(la.shape), 'encoding': 'uint8, chance of 0.01 in or more in the hour ending at hour_ends, percent; 255 missing'}
    json.dump(meta, open(os.path.join(d, 'meta.json'), 'w'))
    json.dump({'issue': f'{run:%Y%m%d%H}', 'run': meta['run']}, open(os.path.join(out_dir, 'nbm1h', 'latest.json'), 'w'))
    log(f'NBM run {run:%Y%m%d %H}Z, {len(FH)} hours, {time.time() - t1:.1f} s')
    return 0


# ---- 2. the change in the radar run ------------------------------------------------------------------------------------
def nbm_chance(t0):
    """-> (meta, planes (hours, H, W) uint8) of the newest hourly file, or None"""
    import nowcast as N
    try:
        p = json.loads(N.http(SOURCE + 'latest.json', tries=2))
        meta = json.loads(N.http(f"{SOURCE}{p['issue']}/meta.json"))
        planes = np.frombuffer(zlib.decompress(N.http(f"{SOURCE}{p['issue']}/chance.bin")), np.uint8).reshape(meta['shape'])
        return meta, planes
    except Exception as e:
        log('no NBM 1-hour chances:', repr(e)[:160]); return None


def chance_frames(t0, meta, planes):
    """c at every frame of T (0 to 1, NaN where missing): the 1-hour chance blended between hour midpoints, as research/t9f.py"""
    ends = [dt.datetime.fromisoformat(e.rstrip('Z')) for e in meta['hour_ends']]
    h1 = t0.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    hours = [h1 + dt.timedelta(hours=k) for k in range(7)]            # the hours starting at h1 ... h1 + 6
    pos = {e: i for i, e in enumerate(ends)}
    want = [h + dt.timedelta(hours=1) for h in hours]
    if any(w not in pos for w in want):
        return None
    reg = [np.where(planes[pos[w]] == 255, np.nan, planes[pos[w]] / 100.0).astype(np.float32) for w in want]
    mids = np.array([((h + dt.timedelta(minutes=30)) - t0).total_seconds() / 60 for h in hours])
    out = []
    for m in T:
        k = int(np.clip(np.searchsorted(mids, m) - 1, 0, len(mids) - 2)); a = float(np.clip((m - mids[k]) / 60.0, 0, 1))
        out.append((1 - a) * reg[k] + a * reg[k + 1])
    return np.stack(out), np.all([np.isfinite(x) for x in reg], 0)


def encode(v):
    """as present.encode: code 1 + round(20 v), with code >= 11 exactly where v >= 0.5"""
    c = np.rint(np.clip(v, 0, 1) * 20)
    c = np.where(v >= 0.5, np.maximum(c, 10), np.minimum(c, 9))
    return (1 + c).astype(np.uint8)


STORE_REG = {}                                          # the store's map file per store version (pipeline/store.py reg_code)


def store_regional(t0):
    """the store's kind and level per hour on the regional grid (step 5c): (manifest entry of the store, {hour start: plane}), from the
    store the manifest names now; None when there is none or it is over 6 hours old"""
    import nowcast as N
    try:
        P = json.loads(N.http(N.MANIFEST, tries=2))['parts'].get('store')
        if not P or (t0 - dt.datetime.strptime(P['issue'], '%Y-%m-%dT%H:%MZ')).total_seconds() > 6 * 3600:
            log('no store under 6 hours old'); return None
        if P['path'] not in STORE_REG:
            rg = json.loads(N.http(f"{N.MANIFEST.rsplit('/manifest/', 1)[0]}/{P['path']}/meta.json", tries=2)).get('regional')
            if not rg:
                log('the store has no map file'); return None
            a = np.frombuffer(zlib.decompress(N.http(f"{N.MANIFEST.rsplit('/manifest/', 1)[0]}/{rg['path']}", tries=2)), np.uint8).reshape(len(rg['hours']), rg['height'], rg['width'])
            STORE_REG.clear(); STORE_REG[P['path']] = (P, {dt.datetime.strptime(h, '%Y-%m-%dT%H:%MZ'): a[k] for k, h in enumerate(rg['hours'])})
        return STORE_REG[P['path']]
    except Exception as e:
        log('no store map file:', repr(e)[:160]); return None


def typed_frame(code, kl):
    """the transition frame with the store's kind and level (step 5c): red the code; green 255 for snow, blue 255 for ice (as the learned
    frames' type channels); and the reflectivity image the map's radar layer draws: 1 + the level's dBZ where the code is wet, 1 where it is
    dry and covered, 0 where not covered (rain and ice 25, 35, 45 dBZ; snow 15, 25, 35; the colors of the levels on the map's scale).
    Pixels outside the store's grid are not covered."""
    kind, lv = kl // 4, kl % 4
    known = kl != 255
    code = np.where(known, code, 0).astype(np.uint8)        # outside the store's grid there is no kind or level: not covered
    rgb = np.zeros(code.shape + (3,), np.uint8); rgb[..., 0] = code
    rgb[..., 1] = np.where(kind == 1, 255, 0); rgb[..., 2] = np.where(kind == 2, 255, 0)
    rgb[code == 0, 1:] = 0
    z = np.where(kind == 1, 5 + 10 * lv, 15 + 10 * lv)
    ref = np.where(code >= 11, 1 + z, np.where(code > 0, 1, 0)).astype(np.uint8)
    return rgb, ref


def fi(t):
    return int((t - 120) // 5)


def p2(v, c, idx):
    """the matched mix at every frame (research/t9g.py Run.p2, e = None)"""
    out = np.empty_like(c)
    for i in range(len(T)):
        w = WR[i]
        if w >= 1:
            out[i] = v[i]
        elif w <= 0:
            out[i] = c[i]
        else:
            tgt = float(w) * np.sort(v[i].ravel()[idx]) + (1 - float(w)) * np.sort(c[i].ravel()[idx])
            m = w * v[i] + (1 - w) * c[i]; flat = m.ravel()
            o = np.argsort(flat[idx], kind='stable'); flat[idx[o]] = tgt
            out[i] = m
    return out


def a3(P, ok):
    """research/t9g.py sched_anchor with anchors every 50 minutes from 150 to 300"""
    m = P.copy()
    A = list(ANCHORS)
    for a, b in zip(A, A[1:]):                                        # linear interpolation between anchors (interp_anchor)
        for t in range(a + 5, b, 5):
            f = (t - a) / (b - a); m[fi(t)] = (1 - f) * P[fi(a)] + f * P[fi(b)]
    for a, b in zip(A, A[1:]):
        va, vb = P[fi(a)], P[fi(b)]; wa, wb = va >= 0.5, vb >= 0.5
        nf = (b - a) // 5
        ch = (wa != wb) & ok
        same = ~ch
        for t in range(a + 5, b, 5):                                  # no flicker where the anchors agree
            x = m[fi(t)]; x[same & wa] = np.maximum(x[same & wa], 0.5); x[same & ~wa] = np.minimum(x[same & ~wa], 0.4999)
        if not ch.any():
            continue
        with np.errstate(divide='ignore', invalid='ignore'):
            tc = a + np.clip((0.5 - va[ch]) / (vb[ch] - va[ch]), 0, 1) * (b - a)
        r = np.argsort(np.argsort(tc, kind='stable'), kind='stable')
        k = np.minimum(r * nf // max(len(r), 1), nf - 1)              # changes between frame a + 5k and a + 5(k + 1)
        ts = a + 5 * k + 2.5
        for t in range(a + 5, b, 5):
            pa, pb = va[ch], vb[ch]
            x = np.where(t <= ts, pa + (0.5 - pa) * (t - a) / (ts - a), 0.5 + (pb - 0.5) * (t - ts) / (b - ts))
            x = np.where(t <= ts, np.where(pa >= 0.5, np.maximum(x, 0.5), np.minimum(x, 0.4999)),
                         np.where(pb >= 0.5, np.maximum(x, 0.5), np.minimum(x, 0.4999)))
            mm = m[fi(t)]; mm[ch] = x
    return m


def write_frames(long_dir, base, t0, imgs, save_png, sr=False):
    """writes the frames of the change (imgs: {minutes: code image}) at regional and national size; with the store's map file (sr: as
    store_regional, read here when left out) each frame carries the store hour's kind and a reflectivity image. -> (names, sr or None)"""
    if sr is False:
        sr = store_regional(t0)
    hr = lambda t: (t0 + dt.timedelta(minutes=int(t))).replace(minute=0, second=0, microsecond=0)
    # every hour of the frames must be in the store's file, else the frames carry no type and no reflectivity image
    if sr and not all(hr(t) in sr[1] for t in imgs):
        log('the store map file does not cover the frames'); sr = None
    if sr:
        import nowcast as N
        N.USES['store'] = {'issue': sr[0]['issue'], 'path': sr[0]['path']}      # the Worker reads the same store version at the places
    names = []
    for t, img in sorted(imgs.items()):
        H, W = img.shape
        if sr:
            rgb, ref = typed_frame(img, sr[1][hr(t)])
            save_png(os.path.join(long_dir, base, 'regional', f'f{t}.png'), rgb)
            save_png(os.path.join(long_dir, base, 'regional', f't{t}.png'), ref)
            # national: in each 4 x 4 block the pixel of the largest code (the first such), with its type and reflectivity
            blk = lambda x: x[:H // 4 * 4, :W // 4 * 4].reshape(H // 4, 4, W // 4, 4, *x.shape[2:]).swapaxes(1, 2).reshape(H // 4, W // 4, 16, *x.shape[2:])
            fr, rr = blk(rgb), blk(ref)
            am = fr[..., 0].argmax(-1)
            save_png(os.path.join(long_dir, base, 'national', f'f{t}.png'), np.ascontiguousarray(np.take_along_axis(fr, am[..., None, None], 2)[:, :, 0]))
            save_png(os.path.join(long_dir, base, 'national', f't{t}.png'), np.ascontiguousarray(np.take_along_axis(rr, am[..., None], 2)[..., 0]))
        else:
            save_png(os.path.join(long_dir, base, 'regional', f'f{t}.png'), img)
            b = img[:H // 4 * 4, :W // 4 * 4].reshape(H // 4, 4, W // 4, 4)
            save_png(os.path.join(long_dir, base, 'national', f'f{t}.png'), b.max(axis=(1, 3)).astype(np.uint8))
        names.append(f'f{t}')
    return names, sr


def build(long_dir, t0, codes, save_png):
    """codes: {minutes: red-channel code image of the learned estimate on the regional grid} for 0 and VLEADS (present.build keep=).
    Writes the frames and returns the meta entry, or None"""
    t1 = time.time()
    global LAST_NBM
    got = nbm_chance(t0)
    if got is None:
        return None
    LAST_NBM = got
    cf_ = chance_frames(t0, *got)
    if cf_ is None:
        log(f"the NBM file ({got[0]['run']}) does not cover this issue's hours"); return None
    c, cok = cf_
    if any(L not in codes for L in (0,) + VLEADS):
        log('learned estimate frames missing'); return None
    ok = (codes[0] > 0) & cok
    idx = np.flatnonzero(ok.ravel())
    v = np.zeros_like(c)
    for L in VLEADS:
        cd = codes[L].astype(np.float32); v[fi(L)] = np.where(cd > 0, (cd - 1) / 20.0, 0.0)
    c = np.nan_to_num(c)
    m = a3(p2(v, c, idx), ok)
    base = f'radar/v3/{t0:%Y%m%d%H%M%S}/transition/'
    imgs = {}
    for i, t in enumerate(T):
        if t > 120:
            img = encode(m[i]); img[~ok] = 0; imgs[int(t)] = img
    names, sr = write_frames(long_dir, base, t0, imgs, save_png)
    sec = round(time.time() - t1, 1)
    log(f"{len(names)} frames, NBM run {got[0]['run']}, store {sr[0]['issue'] if sr else None}, {sec} s")
    return {'base': base, 'frames': names, 'rule': 'A3 50 (docs/RESEARCH.md 35e)', 'nbm_run': got[0]['run'], 'seconds': sec,
            'encoding': '0 = no coverage; otherwise 1 + round(20 x value); drawn where the value is 0.5 or more',
            **({'store': sr[0]['issue'], 'typed': True, 'refl': [f't{t}' for t in T if t > 120],
                'type_encoding': 'green 255 snow, blue 255 ice (the store hour\'s kind, pipeline/store.py reg_code)',
                'refl_encoding': '1 + dBZ of the store hour\'s level where the code is 11 or more (rain and ice 25, 35, 45; snow 15, 25, 35); 1 dry; 0 no coverage'}
               if sr else {})}


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['nbm'])
    ap.add_argument('out')
    ap.add_argument('--at')
    a = ap.parse_args()
    at = dt.datetime.strptime(a.at, '%Y%m%d%H') if a.at else dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0)
    sys.exit(nbm_job(a.out, at))
