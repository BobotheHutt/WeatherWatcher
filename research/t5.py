"""T5: cloud cover now and to 2 hours from the satellite, against the NBM (REDESIGN section 2 and section 5 T5; RESEARCH.md 39).

Question: section 2 fills cloud cover from 5 minutes to 3 hours with the satellite's forecast or the NBM, whichever T5 shows is better.
The satellite gives a cloud probability per 2 km pixel, not the share of the sky covered, so it is converted first.

Cases: every 2 hours (00, 02, ... 22 UTC) on the 8th and 22nd (development) and the 15th (held out) of May to November 2026.
Per case t0:
  satellite   the map's cloud image as pipeline/satellite.py builds it (GOES-East CONUS and GOES-West PACUS, frame()), on the 975 px
              national grid, from the scans nearest t0 and t0 - 20 minutes; the forecast is pipeline/satfcst.py's extrapolation (the
              live setting, no model hours) at 60 and 120 minutes. At each station the mean opacity (0 to 1) inside a disc of radius
              0, 1, 3 or 6 pixels (about 0, 7, 22 and 44 km) around it.
  NBM         total cloud cover (TCDC) from the hourly run started at t0 - 1 h (the newest one the site holds at t0), forecast hours 1, 2
              and 3 (valid t0, t0 + 1 h, t0 + 2 h), at the station's grid point.
  truth       URMA total cloud cover at the valid time (the NWS analysis used to verify its cloud grids), and the METAR sky cover nearest the
              hour (within 15 minutes; clear 0, few 19, scattered 44, broken 75, overcast 100). ASOS ceilometers see only to 12,000 ft,
              so the METAR misses high cloud.
Conversion (development dates only): for each radius, an isotonic (non-decreasing) fit of URMA cover on the mean opacity at t0. The radius
with the smallest development error is kept, and the same conversion is applied to the forecast frames.
Scores on the held-out dates, per lead (0, 60, 120 minutes) and truth: mean absolute error, bias, the share of hours in the same NWS sky
class (0 to 12, 13 to 37, 38 to 62, 63 to 87, 88 to 100 percent: the page's words and icons), and the difference satellite - NBM with
a 95% interval over dates (2,000 resamples).

    python3 t5.py obs            METAR sky cover for the 8th and 9th of each month (15th to 23rd: week.py's stored observations)
    python3 t5.py fetch [N]      -> $WW_DATA/t5/case_<t0>.npz (N workers)
    python3 t5.py score          -> results/t5.json
"""
import sys, os, io, csv, json, glob, datetime as dt, concurrent.futures as cf
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
import fetch_temps as FT
import week

OUT = f'{FT.DATA}/t5'
RES = os.path.join(HERE, 'results')
W = 975
LEADS = (0, 60, 120)
RADII = (0, 1, 3, 6)
MONTHS = range(5, 12)
DEV, HELD = (8, 22), (15,)
CLASSES = (12.5, 37.5, 62.5, 87.5)


def cases(days):
    return [dt.datetime(2026, m, d, h, tzinfo=dt.timezone.utc) for m in MONTHS for d in days for h in range(0, 24, 2)]


# ---- METAR sky cover ------------------------------------------------------------------------------------------------
def obs_month(m):
    fn = f'{OUT}/obs_2026{m:02d}08.npz'
    if os.path.exists(fn):
        return m, 'cached'
    st = json.load(open(f'{FT.OUT}/stations.json')); idx = {s['id']: i for i, s in enumerate(st)}
    t0 = dt.datetime(2026, m, 8); nh = 48
    sky = np.full((nh, len(st)), np.nan, np.float32); best = np.full((nh, len(st)), 99.0, np.float32)
    for s in FT.STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        txt = FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&data=skyc1&data=skyc2&data=skyc3&data=skyc4'
                      f'&year1=2026&month1={m}&day1=8&year2=2026&month2={m}&day2=10&tz=Etc/UTC&format=onlycomma'
                      f'&report_type=3&missing=empty', timeout=600).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
            h = round((t - t0).total_seconds() / 3600)
            off = abs((t - t0).total_seconds() / 60 - 60 * h)
            i = idx.get(r['station'])
            if i is None or not 0 <= h < nh or off > 15 or off >= best[h, i]:
                continue
            best[h, i] = off
            cov = [week.COVER[r[f'skyc{j}'].strip()] for j in (1, 2, 3, 4) if r.get(f'skyc{j}', '').strip() in week.COVER]
            sky[h, i] = max(cov) if cov else np.nan
    np.savez_compressed(fn, t0=str(t0), sky=sky)
    return m, int(np.isfinite(sky).sum())


_OBS = {}
def metar_at(t):
    """METAR sky cover at the stations at hour t (naive or aware UTC), NaN where none"""
    t = t.replace(tzinfo=None)
    for fn in [f'{OUT}/obs_{t:%Y%m}08.npz', f'{FT.OUT}/wk_obs_{t:%Y%m}.npz']:
        if fn not in _OBS:
            _OBS[fn] = np.load(fn) if os.path.exists(fn) else None
        z = _OBS[fn]
        if z is None:
            continue
        h = round((t - dt.datetime.fromisoformat(str(z['t0']))).total_seconds() / 3600)
        if 0 <= h < z['sky'].shape[0]:
            return z['sky'][h]
    return None


# ---- one case -------------------------------------------------------------------------------------------------------
_G = {}
def grid():
    import satellite as S
    if not _G:
        XX, YY = S.target_grid(W)
        lon = np.degrees(XX / S.R_EARTH)
        west, east, south, north = S.bounds()
        st = json.load(open(f'{FT.OUT}/stations.json'))
        la = np.radians([s['lat'] for s in st]); lo = np.array([s['lon'] for s in st])
        H = XX.shape[0]
        y = np.log(np.tan(np.pi / 4 + la / 2))
        y0 = np.log(np.tan(np.pi / 4 + np.radians(south) / 2)); y1 = np.log(np.tan(np.pi / 4 + np.radians(north) / 2))
        col = (lo - west) / (east - west) * W - 0.5; row = (y1 - y) / (y1 - y0) * H - 0.5
        _G.update(XX=XX, YY=YY, lon=lon, col=np.rint(col).astype(int).clip(0, W - 1), row=np.rint(row).astype(int).clip(0, H - 1),
                  geo={k: S.Geo(XX, YY) for k in ('G19', 'G18')})
    return _G


def image(t):
    """(op, sh) float32 at the scans nearest t, as pipeline/satellite.py combines them (CONUS sectors of both satellites)"""
    import satellite as S
    g = grid(); parts = {}
    for k in ('G19', 'G18'):
        acm = S.scans(k, 'ABI-L2-ACMC', t + dt.timedelta(minutes=6), 15)
        c13 = S.scans(k, 'ABI-L2-CMIPC', t + dt.timedelta(minutes=6), 15, 'C13_')
        ka, kc = S.nearest(acm, t, 150), S.nearest(c13, t, 150)
        if not ka or not kc:
            if k == 'G19':
                raise RuntimeError(f'no GOES-East scan near {t}')
            continue
        f, p, bt = S.read_pair(k, ka, kc)
        col, row = g['geo'][k].maps(f)
        parts[k] = (cv2.remap(p, col, row, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan),
                    cv2.remap(bt, col, row, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan))
    op, sh = S.frame(parts, g['lon'], W)
    return op.astype(np.float32), sh.astype(np.float32)


def discs(op):
    """(len(RADII), stations): mean opacity (0 to 1) in a disc around each station"""
    g = grid(); x = op / 255.0; out = []
    for r in RADII:
        if r == 0:
            m = x
        else:
            k = (np.hypot(*np.mgrid[-r:r + 1, -r:r + 1]) <= r + 0.01).astype(np.float32); k /= k.sum()
            m = cv2.filter2D(x, -1, k, borderType=cv2.BORDER_REPLICATE)
        out.append(m[g['row'], g['col']])
    return np.array(out, np.float32)


def urma(t):
    fn = f'{OUT}/urma_{t:%Y%m%d%H}.npy'
    if not os.path.exists(fn):
        c = week.urma_tcdc(t)
        if c is None:
            return None
        np.save(fn, c[week.S_N].astype(np.float32))
    return np.load(fn)


def case(t0):
    import satfcst as F
    fn = f'{OUT}/case_{t0:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return t0, 'cached'
    try:
        week.setup()
        cur = image(t0); prev = image(t0 - dt.timedelta(minutes=20))
        F.MODEL_HOURS = False
        _, _, ext = F.forecast(t0, cur, prev, 20, None, leads_only=True)
        sat = np.array([discs(cur[0])] + [discs(ext[L][0]) for L in LEADS[1:]])
        R = (t0 - dt.timedelta(hours=1)).replace(tzinfo=None)
        nbm = np.full((len(LEADS), len(week.S_N)), np.nan, np.float32)
        ur = np.full_like(nbm, np.nan); me = np.full_like(nbm, np.nan)
        for i, L in enumerate(LEADS):
            fh = 1 + L // 60; t = t0 + dt.timedelta(minutes=L)
            g = week.nbm_field(f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{fh:03d}.co.grib2',
                               [f'TCDC:surface:{fh} hour fcst:'])[0]
            if g is not None:
                nbm[i] = np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel()[week.S_N]
            u = urma(t.replace(tzinfo=None))
            if u is not None:
                ur[i] = u
            m = metar_at(t)
            if m is not None:
                me[i] = m
        np.savez_compressed(fn, sat=sat, nbm=nbm, urma=ur, metar=me)
        return t0, 'ok'
    except Exception as e:
        return t0, f'FAIL {repr(e)[:200]}'


def fetch(n):
    os.makedirs(OUT, exist_ok=True)
    todo = cases(DEV + HELD)
    with cf.ProcessPoolExecutor(n) as ex:
        for t0, r in ex.map(case, todo):
            print(t0.strftime('%Y-%m-%d %H'), r, flush=True)


# ---- scores ---------------------------------------------------------------------------------------------------------
def load(days):
    rows = []
    for t0 in cases(days):
        fn = f'{OUT}/case_{t0:%Y%m%d%H}.npz'
        if os.path.exists(fn):
            z = np.load(fn); rows.append((t0, {k: z[k] for k in z.files}))
    return rows


def cls(x):
    return np.digitize(x, CLASSES)


def score():
    from sklearn.isotonic import IsotonicRegression
    dev, held = load(DEV), load(HELD)
    out = {'cases': {'dev': len(dev), 'held': len(held)}, 'conversion': {}, 'held': {}}
    # conversion: fitted at t0 on development dates against URMA; radius chosen by development MAE (2-fold by date, so the choice is not
    # made on the points the fit saw)
    fits, cv = {}, {}
    for j, r in enumerate(RADII):
        x = np.concatenate([z['sat'][0, j] for _, z in dev]); y = np.concatenate([z['urma'][0] for _, z in dev])
        d = np.concatenate([np.full(z['urma'].shape[1], t0.day) for t0, z in dev])
        ok = np.isfinite(x) & np.isfinite(y)
        err = []
        for a, b in ((8, 22), (22, 8)):
            f = IsotonicRegression(y_min=0, y_max=100, out_of_bounds='clip').fit(x[ok & (d == a)], y[ok & (d == a)])
            err.append(np.abs(f.predict(x[ok & (d == b)]) - y[ok & (d == b)]))
        cv[r] = float(np.concatenate(err).mean())
        fits[r] = IsotonicRegression(y_min=0, y_max=100, out_of_bounds='clip').fit(x[ok], y[ok])
    rb = min(cv, key=cv.get); jb = RADII.index(rb); f = fits[rb]
    out['conversion'] = {'dev_mae_by_radius': cv, 'radius_px': rb,
                         'table': [[round(float(q), 3), round(float(f.predict([q])[0]), 1)] for q in np.linspace(0, 1, 21)]}
    print('development MAE (URMA, t0) by radius:', {k: round(v, 2) for k, v in cv.items()}, '-> radius', rb)
    print('conversion (opacity -> cover):', out['conversion']['table'])
    # held-out
    rng = np.random.default_rng(0)
    days = sorted({t0.date() for t0, _ in held}); D = len(days)
    for truth in ('urma', 'metar'):
        for i, L in enumerate(LEADS):
            per = {k: np.zeros((D, 4)) for k in ('sat', 'nbm')}         # per date: sum |e|, sum e, same class, n
            for t0, z in held:
                k = days.index(t0.date())
                s = f.predict(np.nan_to_num(z['sat'][i, jb])).astype(np.float64); s[~np.isfinite(z['sat'][i, jb])] = np.nan
                y = z[truth][i].astype(np.float64); nb = z['nbm'][i].astype(np.float64)
                ok = np.isfinite(s) & np.isfinite(y) & np.isfinite(nb)
                for nm, p in (('sat', s), ('nbm', nb)):
                    e = p[ok] - y[ok]
                    per[nm][k] += (np.abs(e).sum(), e.sum(), (cls(p[ok]) == cls(y[ok])).sum(), ok.sum())
            res = {}
            for nm in ('sat', 'nbm'):
                t = per[nm].sum(0)
                res[nm] = {'mae': t[0] / t[3], 'bias': t[1] / t[3], 'class': t[2] / t[3]}
            n = per['sat'][:, 3]
            bs = {'mae': [], 'class': []}
            for _ in range(2000):
                ix = rng.integers(0, D, D); nn = n[ix].sum()
                bs['mae'].append((per['sat'][ix, 0].sum() - per['nbm'][ix, 0].sum()) / nn)
                bs['class'].append((per['sat'][ix, 2].sum() - per['nbm'][ix, 2].sum()) / nn)
            res['diff'] = {s: [res['sat'][s] - res['nbm'][s], float(np.percentile(bs[s], 2.5)), float(np.percentile(bs[s], 97.5))]
                           for s in ('mae', 'class')}
            res['n'] = int(n.sum())
            out['held'][f'{truth}_{L}'] = res
            print(f"{truth:5s} {L:3d} min n {res['n']:7d}  MAE sat {res['sat']['mae']:5.2f} nbm {res['nbm']['mae']:5.2f}"
                  f"  diff {res['diff']['mae'][0]:+.2f} [{res['diff']['mae'][1]:+.2f}, {res['diff']['mae'][2]:+.2f}]"
                  f"  bias sat {res['sat']['bias']:+5.1f} nbm {res['nbm']['bias']:+5.1f}"
                  f"  class sat {res['sat']['class']:.3f} nbm {res['nbm']['class']:.3f}"
                  f"  diff {res['diff']['class'][0]:+.3f} [{res['diff']['class'][1]:+.3f}, {res['diff']['class'][2]:+.3f}]")
    os.makedirs(RES, exist_ok=True)
    json.dump(out, open(os.path.join(RES, 't5.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'obs':
        os.makedirs(OUT, exist_ok=True)
        with cf.ThreadPoolExecutor(4) as ex:
            for r in ex.map(obs_month, MONTHS):
                print(r, flush=True)
    elif c == 'fetch':
        fetch(int(sys.argv[2]) if len(sys.argv) > 2 else 4)
    elif c == 'score':
        score()
