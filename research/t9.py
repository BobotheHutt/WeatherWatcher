"""T9: how often a forecast wet radar step verifies, by lead; the radar part carried from 2 to 3 hours against the NBM; and the handover's
jumps in drawn area (REDESIGN section 3 rules 2, 3a and 4, section 5; RESEARCH.md section 35).

Runs: the live radar pipeline rerun at the issue times of t3.py (every 2 hours on the 8th and 22nd of May to November 2026, development, and
the 15th, held out; archived station reports as in t3.py), with one change in this harness only: the radar extrapolation and the learned
estimate's frames go on to 180 minutes (longrange.EXT_LEADS to 180) instead of 120, which is the radar part carried to 3 hours that rule 3a
proposes. The page's wet rule: the learned estimate's value 0.5 or more (site/app.js PRECIP_SHARE).

(a) Verified rate. Each forecast step at each station of config/stations.json, 0 to 180 minutes: wet or dry by the wet rule. Truth: the
    station's report (routine or special) nearest the step's valid time, within 10 minutes, reports precipitation (present.parse_wx). The
    rate of a lead is the share of wet steps whose report shows precipitation; the rates come from development dates and are checked on the
    held-out dates (Brier score of a wet step counted at its lead's rate against counted as certain).
(b) The radar part carried to 3 hours, at stations. For an issue at H:mm the hour H+3 to H+4 starts after the radar part; the carried steps
    cover it to H+3:mm. Chance of 0.01 in or more in that hour (truth as in t3.py): the NBM 1-hour chance (the baseline), the NBM chance
    recalibrated on development dates, and a fit that adds the carried steps (the estimate's largest value in the hour's carried steps at
    the station and within 2, 6 and 12 pixels, and their covered share). Ship rule: the fit against the NBM chance and against the
    recalibrated chance, Brier score with 95% intervals over dates. Also the hour drawn wet or not by the two handovers below (CSI, POD, FAR,
    frequency bias against the measured truth).
(c) Drawn area. Frames every 5 minutes. To 120 minutes both handovers draw the radar part (value 0.5 or more). Past 120 minutes:
    A, the handover ends at 2 hours: the frame draws where the hour's NBM chance is 50% or more (the chance between two hours blended in place,
    linearly between the hours' midpoints, section 3 rule 3);
    B, rule 3a: the union of the carried radar part, drawn where its value is at least 0.5 + 0.5 w, and the 50% area faded in, drawn where
    the chance is at least 1 - 0.5 w, with w = (minutes - 120) / 60; at 180 minutes B equals A.
    Jumps: for each pair of consecutive frames, the area that changes (appears or disappears) as a share of the mean drawn area, summed over
    the contiguous US where the radar covers. FSS of A, B and the carried radar alone at 150 and 180 minutes against the MRMS precipitation
    flag at the valid time (precipitating cells; windows 1, 5, 13 and 41 pixels of the regional grid, about 3 to 120 km).

    python3 t9.py run [N]        rerun and sample every issue time (N processes, default 3); needs t3.py obs first
    python3 t9.py one AT OUT     one run (used by run)
    python3 t9.py score          -> results/t9.json
    python3 t9.py record D0 D1   (a) on the live record from date D0 to D1 (winter check) -> results/t9_record.json
Writes $WW_DATA/t9/run_YYYYmmddHHMM.npz.
"""
import sys, os, io, csv, gzip, json, math, time, shutil, tempfile, subprocess, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import fetch_temps as FT
import t3

DATA = os.environ.get('WW_DATA', os.path.join(ROOT, 'data'))
OUT = f'{DATA}/t9'
RES = os.path.join(HERE, 'results')
MRMS = 'https://noaa-mrms-pds.s3.amazonaws.com'
END = 180
STEPS = tuple(range(0, END + 1, 5))
WET = 11                                         # code of value 0.5: 1 + round(20 x 0.5)
WIN = (1, 5, 13, 41)
RADII = (0, 2, 6, 12)
FSS_AT = (150, 180)


def one(at, out):
    sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
    import longrange
    longrange.EXT_LEADS = tuple(range(95, END + 1, 5))
    t3.one(at, out)


# ---- grids ---------------------------------------------------------------------------------------------------------
def regional_latlon(meta):
    b, lv = meta['bounds'], meta['levels']['regional']; W, H = lv['width'], lv['height']
    lon = b['west'] + (np.arange(W) + 0.5) / W * (b['east'] - b['west'])
    yN, yS = t3.merc_y(b['north']), t3.merc_y(b['south'])
    ym = yN - (np.arange(H) + 0.5) / H * (yN - yS)
    lat = np.degrees(2 * np.arctan(np.exp(ym)) - np.pi / 2)
    return np.meshgrid(lon, lat)[::-1]                    # lat, lon (H, W)


def nbm_field(url, name):
    """the one NBM message whose idx entry is exactly name (field:level:time:...), decoded"""
    import pygrib
    idx = FT.http(url + '.idx').decode().splitlines()
    k = next(i for i, l in enumerate(idx) if ':'.join(l.split(':')[3:]) == name)
    return pygrib.fromstring(FT.http(url, (int(idx[k].split(':')[1]), int(idx[k + 1].split(':')[1]) - 1)))


IDX = {}
def maps(meta):
    """regional pixel -> NBM grid point and MRMS cell (cached in $WW_DATA/t9/maps.npz)"""
    if 'nbm' in IDX:
        return IDX
    fn = f'{OUT}/maps.npz'
    if not os.path.exists(fn):
        import pygrib
        from scipy.spatial import cKDTree
        la, lo = regional_latlon(meta)
        url = f'{t3.NBM}/blend.20260615/00/core/blend.t00z.core.f006.co.grib2'
        g = nbm_field(url, 'TMP:2 m above ground:6 hour fcst:')
        gla, glo = g.latlons(); glo = np.where(glo > 180, glo - 360, glo)
        tree = cKDTree(FT.xyz(gla.ravel(), glo.ravel()))
        nb = tree.query(FT.xyz(la.ravel(), lo.ravel()))[1].reshape(la.shape)
        mi = np.round((54.995 - la) / 0.01).astype(np.int32); mj = np.round((lo + 129.995) / 0.01).astype(np.int32)
        np.savez_compressed(fn, nbm=nb, mi=mi, mj=mj)
    z = np.load(fn); IDX.update(nbm=z['nbm'], mi=z['mi'], mj=z['mj'])
    return IDX


def nbm_hour(t0, hour_end):
    """the NBM 1-hour chance (0 to 1) for the hour ending at hour_end, whole grid, from the run t3.py uses"""
    import pygrib
    R = (t0 - dt.timedelta(minutes=95)).replace(minute=0, second=0, microsecond=0)
    f = int((hour_end - R).total_seconds() // 3600)
    url = f'{t3.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{f:03d}.co.grib2'
    g = nbm_field(url, f'APCP:surface:{f - 1}-{f} hour acc fcst:prob >0.254:prob fcst 255/255')
    return np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel() / 100.0


def mrms_flag(t):
    """MRMS precipitation flag nearest t (within 4 minutes): (3500, 7000) array, -3 no coverage, 0 none, > 0 precipitating"""
    import pygrib
    for dm in (0, -2, 2, -4, 4):
        u = t + dt.timedelta(minutes=dm)
        u = u.replace(minute=u.minute - u.minute % 2, second=0)
        url = f'{MRMS}/CONUS/PrecipFlag_00.00/{u:%Y%m%d}/MRMS_PrecipFlag_00.00_{u:%Y%m%d-%H%M}00.grib2.gz'
        try:
            b = gzip.decompress(FT.http(url, tries=2))
        except Exception:
            continue
        g = pygrib.fromstring(b)
        return np.ma.filled(np.ma.asarray(g.values, np.float32), -3)
    return None


def fss_sums(f, o, ok):
    from scipy.ndimage import uniform_filter
    okf = ok.astype(np.float64); out = np.zeros((len(WIN), 2))
    for j, w in enumerate(WIN):
        if w == 1:
            pf, po = (f & ok).astype(float), (o & ok).astype(float)
        else:
            n = np.maximum(uniform_filter(okf, w, mode='constant'), 1e-9)
            pf = uniform_filter((f & ok).astype(float), w, mode='constant') / n
            po = uniform_filter((o & ok).astype(float), w, mode='constant') / n
        out[j] = [np.sum((pf[ok] - po[ok]) ** 2), np.sum(pf[ok] ** 2 + po[ok] ** 2)]
    h = int((f & o & ok).sum()); mi = int((~f & o & ok).sum()); fa = int((f & ~o & ok).sum())
    return out, np.array([h, mi, fa])


# ---- one issue time ------------------------------------------------------------------------------------------------
def sample(t, out):
    from PIL import Image
    from scipy.ndimage import maximum_filter
    meta = json.load(open(f'{out}/out/meta.json'))
    st = t3.stations(); lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])
    b, lv = meta['bounds'], meta['levels']['regional']; W, H = lv['width'], lv['height']
    cx = np.floor((lon - b['west']) / (b['east'] - b['west']) * W).astype(int)
    yN, yS = t3.merc_y(b['north']), t3.merc_y(b['south'])
    cy = np.floor((yN - np.array([t3.merc_y(a) for a in lat])) / (yN - yS) * H).astype(int)
    ok = (cx >= 0) & (cy >= 0) & (cx < W) & (cy < H); cx, cy = np.clip(cx, 0, W - 1), np.clip(cy, 0, H - 1)
    pr = meta['precip']; t0 = dt.datetime.strptime(meta['issued'][:19], '%Y-%m-%dT%H:%M:%S')
    fr = {}
    for m in STEPS:
        p = os.path.join(out, 'detail', pr['base'].strip('/'), 'regional', ('o0' if m == 0 else f'f{m}') + '.png')
        img = np.asarray(Image.open(p)); fr[m] = img[..., 0] if img.ndim == 3 else img
    at = np.stack([np.where(ok, fr[m][cy, cx], 0) for m in STEPS]).astype(np.uint8)
    M = maps(meta)
    # the NBM chance for the hours H+1 to H+4 (ends H+2 to H+5), on the regional grid and at the stations
    h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1)
    hours = [h1 + dt.timedelta(hours=k) for k in range(4)]
    nb = [nbm_hour(t0, h + dt.timedelta(hours=1)) for h in hours]
    nreg = [x[M['nbm']] for x in nb]
    nst = np.stack([nreg[k][cy, cx] for k in range(4)]).astype(np.float32)
    mids = np.array([((h + dt.timedelta(minutes=30)) - t0).total_seconds() / 60 for h in hours])
    def chance(m):                                       # blended in place between the hours' midpoints
        k = int(np.clip(np.searchsorted(mids, m) - 1, 0, 2)); a = np.clip((m - mids[k]) / 60.0, 0, 1)
        return (1 - a) * nreg[k] + a * nreg[k + 1]
    cov = fr[0] > 0
    val = {m: np.where(fr[m] > 0, (fr[m].astype(np.float32) - 1) / 20.0, 0.0) for m in STEPS}
    def drawn(m, kind):
        if m <= 120:
            return val[m] >= 0.5
        w = (m - 120) / 60.0; c = chance(m)
        if kind == 'A':
            return c >= 0.5
        if kind == 'B':
            return ((val[m] >= 0.5 + 0.5 * w) if w < 1 else np.zeros_like(cov)) | (c >= 1 - 0.5 * w)
        return val[m] >= 0.5                              # 'R': the carried radar part alone
    valid = cov & np.isfinite(nreg[0]) & np.isfinite(nreg[3])
    jumps = {k: np.zeros((len(STEPS), 3)) for k in ('A', 'B')}
    prev = {}
    for i, m in enumerate(STEPS):
        for k in ('A', 'B'):
            d = drawn(m, k) & valid
            if m:
                jumps[k][i] = [np.sum(d ^ prev[k]), d.sum(), prev[k].sum()]
            prev[k] = d
    fss = {}
    for m in FSS_AT:
        fl = mrms_flag(t0 + dt.timedelta(minutes=m))
        if fl is None:
            continue
        mi, mj = np.clip(M['mi'], 0, fl.shape[0] - 1), np.clip(M['mj'], 0, fl.shape[1] - 1)
        f2 = fl[mi, mj]; inside = (M['mi'] >= 0) & (M['mi'] < fl.shape[0]) & (M['mj'] >= 0) & (M['mj'] < fl.shape[1])
        o = f2 > 0; okm = valid & inside & (f2 > -3)
        for k in ('A', 'B', 'R'):
            fss[f'fss_{k}{m}'], fss[f'ct_{k}{m}'] = fss_sums(drawn(m, k), o, okm)
    # per station and hour: the estimate's largest value over the hour's radar-part steps (to 120) and carried steps (125 to 180),
    # at the pixel and within 2, 6, 12 pixels, and whether the hour is drawn at the station by A and B
    hx = {}
    for k, h in enumerate(hours):
        a = (h - t0).total_seconds() / 60
        for part, lo_, hi_ in (('r', 0, 120), ('c', 121, END)):
            ms = [m for m in STEPS if lo_ <= m <= hi_ and a <= m < a + 60]
            if ms:
                mx = np.max(np.stack([fr[m] for m in ms]), 0)
                hx[f'{part}{k}'] = np.stack([(maximum_filter(mx, 2 * r + 1) if r else mx)[cy, cx] for r in RADII]).astype(np.uint8)
            hx[f'n{part}{k}'] = np.int16(len(ms))
        ms = [m for m in STEPS if a <= m < a + 60]
        for kd in ('A', 'B'):
            hx[f'draw{kd}{k}'] = np.any(np.stack([drawn(m, kd)[cy, cx] for m in ms]), 0) if ms else np.zeros(len(st), bool)
            if a + 60 > END:                              # the rest of the hour after 180 minutes: the chance at 50% (both)
                hx[f'draw{kd}{k}'] |= nst[k] >= 0.5
        hx[f'hs{k}'] = np.array(str(h))
    return dict(issued=np.array(str(t0)), at=at, nst=nst, jA=jumps['A'], jB=jumps['B'], **fss, **hx)


def run_job(at):
    fn = f'{OUT}/run_{at}.npz'
    if os.path.exists(fn):
        return at, 'cached'
    tmp = tempfile.mkdtemp(dir=os.environ.get('WW_TMP'))
    try:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), 'one', at, tmp], capture_output=True, text=True, timeout=1800)
        if not os.path.exists(f'{tmp}/out/meta.json'):
            return at, 'FAIL run ' + (r.stdout[-200:] + r.stderr[-400:]).replace('\n', ' | ')
        z = sample(dt.datetime.strptime(at, '%Y%m%d%H%M'), tmp)
        np.savez_compressed(fn, **z)
        return at, 'ok'
    except Exception as e:
        import traceback
        return at, f'FAIL {e} {traceback.format_exc()[-300:]}'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---- scoring -------------------------------------------------------------------------------------------------------
REP = {}
def reports(d):
    """{station id: (sorted times as minutes since d-1 00 UTC, precipitating)} from t3.py's archived reports"""
    if d in REP:
        return REP[d]
    sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
    import present
    t0 = dt.datetime(d.year, d.month, d.day) - dt.timedelta(days=1); acc = {}
    for r in csv.DictReader(io.StringIO(gzip.decompress(open(f'{t3.OUT}/wx_{d:%Y%m%d}.csv.gz', 'rb').read()).decode())):
        s = r['station_id']; s = s[1:] if len(s) == 4 and s[0] == 'K' else s
        tm = (dt.datetime.strptime(r['observation_time'][:16], '%Y-%m-%dT%H:%M') - t0).total_seconds() / 60
        acc.setdefault(s, []).append((tm, present.parse_wx(r['wx_string'])[0]))
    REP[d] = {s: (np.array([x[0] for x in sorted(v)]), np.array([x[1] for x in sorted(v)])) for s, v in acc.items()}
    return REP[d]


def truth_steps(d, t0, ids):
    """steps x stations: 1 precipitation reported, 0 not, NaN no report within 10 minutes"""
    R = reports(d); base = dt.datetime(d.year, d.month, d.day) - dt.timedelta(days=1)
    q = np.array([(t0 - base).total_seconds() / 60 + m for m in STEPS])
    out = np.full((len(STEPS), len(ids)), np.nan, np.float32)
    for i, s in enumerate(ids):
        if s not in R:
            continue
        tm, pp = R[s]
        j = np.clip(np.searchsorted(tm, q), 1, len(tm) - 1) if len(tm) > 1 else np.zeros(len(q), int)
        jj = np.where(np.abs(tm[j - 1] - q) <= np.abs(tm[j] - q), j - 1, j) if len(tm) > 1 else j
        near = np.abs(tm[jj] - q) <= 10
        out[near, i] = pp[jj][near]
    return out


def boot_ratio(per, fun, n=2000, seed=0):
    ds = sorted(per); a = np.array([per[d] for d in ds]); rng = np.random.default_rng(seed); out = []
    for _ in range(n):
        out.append(fun(a[rng.integers(0, len(ds), len(ds))].sum(0)))
    return [round(float(x), 5) for x in np.nanpercentile(out, [50, 2.5, 97.5])]


def score():
    ids = [s['id'] for s in t3.stations()]
    res = {}
    # (a) verified rate by lead, and the station-hour table for (b)
    cnt = {'dev': {}, 'held': {}}                         # date -> steps x [wet n, wet verified, dry n, dry verified]
    rows = {'dev': [], 'held': []}
    jumps = {'A': np.zeros((len(STEPS), 3)), 'B': np.zeros((len(STEPS), 3))}
    fss = {}
    held_wet = {}                                         # date -> list of (lead index, truth) for wet steps on held-out dates
    for part, dates in (('dev', t3.DEV), ('held', t3.HELD)):
        for di, d in enumerate(dates):
            a = np.load(f'{t3.OUT}/amt_{d:%Y%m%d}.npz'); ta = dt.datetime.fromisoformat(str(a['t0'])); amt = a['amt']
            c = np.zeros((len(STEPS), 4))
            for t in t3.issues(d):
                fn = f'{OUT}/run_{t:%Y%m%d%H%M}.npz'
                if not os.path.exists(fn):
                    continue
                z = np.load(fn); t0 = dt.datetime.fromisoformat(str(z['issued']))
                y = truth_steps(d, t0, ids); at = z['at']; wet = at >= WET; dry = (at > 0) & ~wet; ok = np.isfinite(y)
                c += np.column_stack([(wet & ok).sum(1), (wet & ok & (y == 1)).sum(1), (dry & ok).sum(1), (dry & ok & (y == 1)).sum(1)])
                if part == 'held':
                    li, si = np.nonzero(wet & ok); held_wet.setdefault(d, []).append(np.column_stack([li, y[li, si]]))
                for k in ('A', 'B'):
                    jumps[k] += z[f'j{k}']
                for key in z.files:
                    if key.startswith(('fss_', 'ct_')):
                        r = fss.setdefault(key, {}); r[d] = r.get(d, 0) + z[key].ravel()
                # (b): hour H+3 (index 2), beyond the radar part at its start
                k = 2; hs = dt.datetime.fromisoformat(str(z[f'hs{k}']))
                h = round((hs + dt.timedelta(hours=1) - ta).total_seconds() / 3600)
                yy = amt[h] if 0 <= h < amt.shape[0] else np.full(amt.shape[1], np.nan)
                carried = z[f'c{k}'] if f'c{k}' in z.files else np.zeros((len(RADII), len(ids)), np.uint8)
                nc = int(z[f'nc{k}'])
                p = z['nst'][k]; okr = np.isfinite(p) & np.isfinite(yy) & (carried[0] > 0 if nc else True)
                n = int(okr.sum())
                cv = np.where(carried > 0, (carried.astype(np.float32) - 1) / 20.0, 0.0)
                rows[part].append(np.column_stack([np.full(n, di), p[okr], cv[:, okr].T, np.full(n, nc / 12.0),
                                                   z[f'drawA{k}'][okr], z[f'drawB{k}'][okr], (yy[okr] >= 0.01)]))
            cnt[part][d] = c
    # (a) results
    dev = np.sum(list(cnt['dev'].values()), 0); held = np.sum(list(cnt['held'].values()), 0)
    rate = dev[:, 1] / np.maximum(dev[:, 0], 1)
    res['a'] = {'steps': list(STEPS),
                'wet_rate_dev': [round(float(x), 4) for x in rate], 'wet_n_dev': [int(x) for x in dev[:, 0]],
                'wet_rate_held': [round(float(x), 4) for x in held[:, 1] / np.maximum(held[:, 0], 1)], 'wet_n_held': [int(x) for x in held[:, 0]],
                'dry_rate_dev': [round(float(x), 4) for x in dev[:, 3] / np.maximum(dev[:, 2], 1)],
                'dry_rate_held': [round(float(x), 4) for x in held[:, 3] / np.maximum(held[:, 2], 1)],
                'wet_rate_held_ci': [boot_ratio({d: cnt['held'][d][i, :2] for d in cnt['held']}, lambda s: s[1] / max(s[0], 1)) for i in range(len(STEPS))]}
    per = {}
    for d, L in held_wet.items():
        x = np.concatenate(L); li = x[:, 0].astype(int); yt = x[:, 1]
        per[d] = np.array([np.sum((rate[li] - yt) ** 2), np.sum((1 - yt) ** 2), len(yt)])
    res['a']['brier_wet_steps_rate-certain_held'] = boot_ratio(per, lambda s: (s[0] - s[1]) / s[2])
    # (b) results
    Td, Th = np.concatenate(rows['dev']), np.concatenate(rows['held'])
    def X(T, carried):
        lp = t3.logit(T[:, 1])[:, None]
        return np.column_stack([lp, T[:, 2:6], T[:, 6:7], T[:, 6:7] * lp]) if carried else lp
    yd, yh = Td[:, 9], Th[:, 9]; di = Th[:, 0].astype(int)
    w1, w0 = t3.fit(X(Td, True), yd), t3.fit(X(Td, False), yd)
    p1, p0, pn = t3.predict(w1, X(Th, True)), t3.predict(w0, X(Th, False)), Th[:, 1]
    bs = lambda p: round(float(np.mean((p - yh) ** 2)), 5)
    res['b'] = {'rows_dev': int(len(Td)), 'rows_held': int(len(Th)), 'base_rate': round(float(yh.mean()), 4),
                'brier_nbm': bs(pn), 'brier_recal': bs(p0), 'brier_fit_carried': bs(p1),
                'fit-nbm': t3.boot(di, p1, pn, yh), 'recal-nbm': t3.boot(di, p0, pn, yh), 'fit-recal': t3.boot(di, p1, p0, yh),
                'coef': [round(float(x), 4) for x in w1],
                'drawn_A': t3.cats(Th[:, 7], yh), 'drawn_B': t3.cats(Th[:, 8], yh),
                'reliability_fit': t3.reliab(p1, yh), 'reliability_nbm': t3.reliab(pn, yh)}
    # (c) results
    res['c'] = {'steps': list(STEPS)}
    for k in ('A', 'B'):
        J = jumps[k]; res['c'][f'jump_{k}'] = [round(float(J[i, 0] / max((J[i, 1] + J[i, 2]) / 2, 1)), 4) for i in range(len(STEPS))]
        res['c'][f'area_{k}'] = [int(J[i, 1]) for i in range(len(STEPS))]
    for m in FSS_AT:
        for k in ('A', 'B', 'R'):
            f = fss.get(f'fss_{k}{m}')
            if not f:
                continue
            s = np.sum(list(f.values()), 0).reshape(len(WIN), 2); c = np.sum(list(fss[f'ct_{k}{m}'].values()), 0)
            res['c'][f'{k}{m}'] = {'fss': {str(WIN[j]): round(1 - s[j, 0] / s[j, 1], 4) for j in range(len(WIN))},
                                   'csi': round(c[0] / max(c.sum(), 1), 4), 'pod': round(c[0] / max(c[0] + c[1], 1), 4),
                                   'far': round(c[2] / max(c[0] + c[2], 1), 4), 'bias': round((c[0] + c[2]) / max(c[0] + c[1], 1), 3)}
        if f'fss_B{m}' in fss and f'fss_A{m}' in fss:
            A, B = fss[f'fss_A{m}'], fss[f'fss_B{m}']; com = {d: np.concatenate([B[d], A[d]]) for d in B if d in A}
            L = len(WIN) * 2
            for j in range(len(WIN)):
                res['c'][f'B-A {m} fss{WIN[j]}'] = boot_ratio(com, lambda s, j=j: (1 - s[2 * j] / s[2 * j + 1]) - (1 - s[L + 2 * j] / s[L + 2 * j + 1]))
    os.makedirs(RES, exist_ok=True)
    json.dump(res, open(f'{RES}/t9.json', 'w'), indent=1)
    return res


# ---- the live record (winter check of (a)) ----------------------------------------------------------------------------
CF = 'https://api.cloudflare.com/client/v4/accounts/' + os.environ.get('WW_CF_ACCOUNT', '') + '/r2/buckets/ww-data/objects'
def record(days):
    """(a) on the live record of published radar forecasts (record/radar/YYYYmmdd/*.npz, every run since 2026-12-12; steps 0 to 120
    minutes), with the station reports of those days; -> results/t9_record.json. Needs WW_CF_ACCOUNT (listing the bucket)."""
    rd = f'{OUT}/record'; os.makedirs(rd, exist_ok=True)
    ids = [s['id'] for s in t3.stations()]
    cnt = {}
    for d in days:
        x = json.loads(FT.http(f'{CF}?prefix=record/radar/{d:%Y%m%d}/&per_page=1000'))
        keys = [o['key'] for o in x['result']]
        wfn = f'{t3.OUT}/wx_{d:%Y%m%d}.csv.gz'
        if not os.path.exists(wfn):
            rows = []; ms = t3.model_stations()
            for k in range(0, len(ms), 150):
                for r in csv.DictReader(io.StringIO(t3.iem(ms[k:k + 150], d - dt.timedelta(days=1), d + dt.timedelta(days=2), ['wxcodes'], (3, 4)))):
                    t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
                    rows.append((t3.FT_icao(r['station']), f'{t:%Y-%m-%dT%H:%M:00Z}', r.get('wxcodes') or ''))
            sio = io.StringIO(); w = csv.writer(sio); w.writerow(['station_id', 'observation_time', 'wx_string']); w.writerows(rows)
            open(wfn, 'wb').write(gzip.compress(sio.getvalue().encode()))
        c = np.zeros((25, 4))
        for k in keys:
            fn = f'{rd}/{os.path.basename(k)}'
            if not os.path.exists(fn):
                open(fn, 'wb').write(FT.http('https://data.weatherwatcher.net/' + k))
            z = np.load(fn)
            if 'pat' not in z.files or list(z['ids']) != ids:
                continue
            t0 = dt.datetime.strptime(str(z['issued'])[:19], '%Y-%m-%dT%H:%M:%S')
            pm = list(z['pminutes']); sel = [pm.index(m) for m in range(0, 121, 5) if m in pm]
            if len(sel) != 25:
                continue
            at = z['pat'][sel]; y = truth_steps(d, t0, ids)[:25]
            wet = at >= WET; dry = (at > 0) & ~wet; ok = np.isfinite(y)
            c += np.column_stack([(wet & ok).sum(1), (wet & ok & (y == 1)).sum(1), (dry & ok).sum(1), (dry & ok & (y == 1)).sum(1)])
        cnt[d] = c
        print(d, len(keys), int(c[0, 0]), flush=True)
    tot = np.sum(list(cnt.values()), 0); held = cnt.get(dt.date(2026, 12, 15))
    res = {'steps': list(range(0, 121, 5)), 'days': [str(d) for d in days],
           'wet_rate': [round(float(x), 4) for x in tot[:, 1] / np.maximum(tot[:, 0], 1)], 'wet_n': [int(x) for x in tot[:, 0]],
           'dry_rate': [round(float(x), 4) for x in tot[:, 3] / np.maximum(tot[:, 2], 1)],
           'wet_rate_ci': [boot_ratio({d: cnt[d][i, :2] for d in cnt}, lambda s: s[1] / max(s[0], 1)) for i in range(25)]}
    if held is not None:
        res['wet_rate_15th'] = [round(float(x), 4) for x in held[:, 1] / np.maximum(held[:, 0], 1)]
    os.makedirs(RES, exist_ok=True)
    json.dump(res, open(f'{RES}/t9_record.json', 'w'), indent=1)
    return res


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    what = sys.argv[1]
    if what == 'one':
        one(sys.argv[2], sys.argv[3])
    elif what == 'run':
        jobs = [f'{t:%Y%m%d%H%M}' for d in t3.DEV + t3.HELD for t in t3.issues(d)]
        if len(sys.argv) > 3:
            jobs = jobs[:int(sys.argv[3])]
        with cf.ThreadPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 3) as ex:
            for at, msg in ex.map(run_job, jobs):
                print(at, msg, flush=True)
    elif what == 'record':
        d0, d1 = (dt.date.fromisoformat(x) for x in sys.argv[2:4])
        r = record([d0 + dt.timedelta(days=k) for k in range((d1 - d0).days + 1)])
        print(json.dumps({k: v for k, v in r.items() if k != 'wet_rate_ci'}))
    elif what == 'score':
        r = score()
        print(json.dumps({k: {x: v for x, v in r[k].items() if not x.startswith(('reliab', 'area'))} for k in r}, indent=0)[:6000])
