"""Temperature-error test (RESEARCH.md section 5): does carrying the error stations show now improve the next 12 hours?

At issue time T each station's error e = observed - model at T (QC: errors larger than 20 deg F are dropped as bad readings). The
forecast for T + L at a point is the model plus a correction that fades as exp(-L / tau):
  own      the station's own error (only possible where there is a station)
  field    a Gaussian-weighted mean of nearby stations' errors (sigma in km), shrunk toward zero where stations are sparse
           (weight sum / (weight sum + 0.5)); with "loo": 1 the station being scored is left out, which is what any place without a
           station would get; with "k" > 0 the field is read at the point the air came from: a backward trajectory over L hours
           through the HRRR 10 m wind multiplied by k (10 m wind is slower than the air mass above it)
  ...@{"fit": 1}  instead of exp(-L / tau), a weight per issue hour and lead fitted by least squares on the development dates
           (future error regressed on the correction term); for held-out dates learned from development dates only
  static   the station's mean error at each lead over the development dates (an ordinary fixed bias correction; for held-out dates
           learned from development dates only)
Base models: hrrr (run started T-1h) and nbm (run started T-2h); see fetch_temps.py.

    python3 tempcorr.py run dev|A 'base:method@{json};...' OUT.json
    python3 tempcorr.py summary FILE[,FILE] BASE 'method;...' [region]
Results: {"res": {"method|lead|region|issue hour|date": [sum |error|, sum error^2, n]}}
"""
import sys, os, json, gzip, math, collections, datetime as dt, multiprocessing as mp
import numpy as np
from scipy.ndimage import map_coordinates

DATA = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
D = f'{DATA}/temps'
ISSUES, LEADS, WIND_LEADS = (3, 9, 15, 21), tuple(range(0, 13)), (0, 3, 6, 9, 12)
QC_MAX = 20.0
LON105 = -105.0

ST = OBS = STATIC = FIT = None


def load_common():
    global ST, OBS
    ST = json.load(open(f'{D}/stations.json'))
    OBS = {}
    for m in range(1, 13):
        for y in (2024, 2025, 2026):
            if os.path.exists(f'{D}/obs_{y}{m:02d}.npz'):
                z = np.load(f'{D}/obs_{y}{m:02d}.npz')
                OBS[(y, m)] = (dt.datetime.fromisoformat(str(z['t0'])), z['temp'])


def obs_at(t):
    t0, a = OBS.get((t.year, t.month) if t.day >= 8 else (t.year, t.month - 1), (None, None))
    if t0 is None:
        return None
    h = int((t - t0).total_seconds() // 3600)
    return a[h] if 0 <= h < len(a) else None


def dates(which):
    if which == 'B':            # second-year check: the 15th of each month in 2024, scored only (models trained on 2025)
        return [dt.date(2024, m, 15) for m in range(1, 13)]
    if which == 'C':            # NBM version 5 (operational from late April 2026): the 15th of May to November 2026, scored only
        return [dt.date(2026, m, 15) for m in range(5, 12)]
    if which == 'devC':         # NBM version 5 era training days: the 8th and 22nd of May to November 2026
        return [dt.date(2026, m, d) for m in range(5, 12) for d in (8, 22)]
    if which == 'dev2':         # extra training days, at least 4 days from the held-out 15th
        return [dt.date(2025, m, d) for m in range(1, 13) for d in (11, 19)]
    return [dt.date(2025, m, d) for m in range(1, 13) for d in ((8, 22) if which == 'dev' else (15,))]


def upstream(lat, lon, u, v, L, k):
    """backward trajectory from (lat, lon) at T+L to T through 10 m wind times k, hourly steps"""
    la, lo = np.array(lat, float), np.array(lon, float)
    for j in range(L, 0, -1):
        tt = j - 0.5                                    # hours after T at the middle of this step
        a = min(int(tt // 3), 3); w = (tt - 3 * a) / 3  # interpolate between the 3-hourly wind fields
        r = (55 - la) / 0.25; c = (lo + 130) / 0.25
        uu = (1 - w) * map_coordinates(u[a], [r, c], order=1, mode='nearest') + w * map_coordinates(u[a + 1], [r, c], order=1, mode='nearest')
        vv = (1 - w) * map_coordinates(v[a], [r, c], order=1, mode='nearest') + w * map_coordinates(v[a + 1], [r, c], order=1, mode='nearest')
        la = la - k * vv * 3600 / 111200
        lo = lo - k * uu * 3600 / (111320 * np.cos(np.radians(la)))
    return la, lo


def field_corr(plat, plon, slat, slon, err, sig, loo):
    """Gaussian-weighted mean of station errors at the given points; NaN errors ignored; shrunk where stations are sparse"""
    ok = np.isfinite(err)
    sl, so, e = slat[ok], slon[ok], err[ok]
    idx = np.nonzero(ok)[0]
    out = np.zeros(len(plat), np.float32)
    for a in range(0, len(plat), 400):
        pl, po = plat[a:a + 400, None], plon[a:a + 400, None]
        dx = (po - so[None]) * 111.32 * np.cos(np.radians(pl)); dy = (pl - sl[None]) * 111.2
        w = np.exp(-(dx * dx + dy * dy) / (2 * sig * sig))
        if loo:
            w[np.arange(len(pl))[:, None] + a == idx[None]] = 0
        sw = w.sum(1)
        out[a:a + 400] = (w @ e) / (sw + 0.5)
    return out


def corr_term(base, name, p, L, err, cache, slat, slon, u, v):
    if name == 'own':
        return np.nan_to_num(err[base])
    k, sig, loo = p.get('k', 0), p.get('sig', 75), p.get('loo', 1)
    key = (base, L if k else 0, k, sig, loo)
    if key not in cache:
        pl, po = upstream(slat, slon, u, v, L, k) if k else (slat, slon)
        cache[key] = field_corr(pl, po, slat, slon, err[base], sig, loo)
    return cache[key]


def fit_key(spec):
    base, name, p = parse(spec)
    return json.dumps([base, name, {a: b for a, b in p.items() if a not in ('fit', 'tau')}])


def build_fit(specs):
    """least-squares weight per issue hour and lead: future error ~ weight * correction term, development dates only"""
    keys = {fit_key(s): s for s in specs if parse(s)[2].get('fit')}
    num = {k: collections.defaultdict(float) for k in keys}; den = {k: collections.defaultdict(float) for k in keys}
    slat = np.array([s['lat'] for s in ST]); slon = np.array([s['lon'] for s in ST])
    for day in dates('dev'):
        for hr in ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr); fn = f'{D}/{T:%Y%m%d%H}.npz'
            o0 = obs_at(T)
            if not os.path.exists(fn) or o0 is None:
                continue
            z = np.load(fn); M = {'hrrr': z['hrrr'], 'nbm': z['nbm']}
            err = {b: np.where(np.abs(o0 - M[b][0]) <= QC_MAX, o0 - M[b][0], np.nan) for b in M}
            cache = {}
            for k, spec in keys.items():
                base, name, p = parse(spec)
                for L in LEADS:
                    oL = obs_at(T + dt.timedelta(hours=L))
                    c0 = corr_term(base, name, p, L, err, cache, slat, slon, z['u'], z['v'])
                    e = oL - M[base][L]; ok = np.isfinite(e) & (np.abs(e) <= QC_MAX)
                    num[k][(hr, L)] += float((c0[ok] * e[ok]).sum()); den[k][(hr, L)] += float((c0[ok] ** 2).sum())
    return {k: {hr: [num[k][(hr, L)] / den[k][(hr, L)] if den[k][(hr, L)] else 0.0 for L in LEADS] for hr in ISSUES} for k in keys}


def parse(spec):
    base, _, rest = spec.partition(':')
    name, _, p = rest.partition('@')
    return base, name, (json.loads(p) if p else {})


def run_issue(day, hr, specs):
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{D}/{T:%Y%m%d%H}.npz'
    if not os.path.exists(fn):
        return {}
    z = np.load(fn); M = {'hrrr': z['hrrr'], 'nbm': z['nbm']}; u, v = z['u'], z['v']
    o0 = obs_at(T)
    if o0 is None:
        return {}
    slat = np.array([s['lat'] for s in ST]); slon = np.array([s['lon'] for s in ST])
    west = slon < LON105
    err = {b: np.where(np.abs(o0 - M[b][0]) <= QC_MAX, o0 - M[b][0], np.nan) for b in M}
    cache, out = {}, {}
    for spec in specs:
        base, name, p = parse(spec)
        tau = p.get('tau', 6)
        for L in LEADS:
            oL = obs_at(T + dt.timedelta(hours=L))
            if oL is None:
                continue
            f = M[base][L].copy()
            if name in ('own', 'field'):
                c0 = corr_term(base, name, p, L, err, cache, slat, slon, u, v)
                wgt = FIT[fit_key(spec)][hr][L] if p.get('fit') else math.exp(-L / tau)
                f += c0 * wgt
            elif name == 'static':
                f -= np.nan_to_num(STATIC[base][L])
            elif name != 'raw':
                raise ValueError(name)
            good = np.isfinite(oL) & np.isfinite(f)
            for reg, m in (('all', good), ('west', good & west), ('east', good & ~west)):
                d = (f - oL)[m]
                k_ = f'{spec}|{L}|{reg}|{hr}|{day}'
                out[k_] = [float(np.abs(d).sum()), float((d * d).sum()), int(m.sum())]
    return out


def build_static():
    """mean (model - observed) per station and lead over the development dates"""
    s = {b: np.zeros((len(LEADS), len(ST))) for b in ('hrrr', 'nbm')}; n = {b: np.zeros((len(LEADS), len(ST))) for b in s}
    for day in dates('dev'):
        for hr in ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr); fn = f'{D}/{T:%Y%m%d%H}.npz'
            if not os.path.exists(fn):
                continue
            z = np.load(fn)
            for L in LEADS:
                o = obs_at(T + dt.timedelta(hours=L))
                if o is None:
                    continue
                for b in s:
                    d = z[b][L] - o; ok = np.isfinite(d) & (np.abs(d) <= QC_MAX)
                    s[b][L][ok] += d[ok]; n[b][L][ok] += 1
    return {b: np.where(n[b] >= 20, s[b] / np.maximum(n[b], 1), np.nan) for b in s}


def run_day(args):
    day, specs = args
    res = {}
    for hr in ISSUES:
        res.update(run_issue(day, hr, specs))
    return day, res


def summary(files, base, methods, region):
    res = {}
    for f in files:
        path = f if os.path.exists(f) else os.path.join(DATA, f)
        res.update(json.load((gzip.open if path.endswith('.gz') else open)(path, 'rt'))['res'])
    rows = collections.defaultdict(lambda: collections.defaultdict(lambda: np.zeros(3)))
    for k, v in res.items():
        m, L, reg, hr, day = k.split('|')
        if reg == region:
            rows[(m, int(L))][day] += np.array(v)
    mae = lambda r, sel=None: (lambda a: a[0] / a[2])(sum(r[d] for d in (sel if sel is not None else r)))
    rmse = lambda r: (lambda a: math.sqrt(a[1] / a[2]))(sum(r.values()))
    show = (0, 1, 2, 3, 6, 9, 12)
    print(f'\n=== 2 m temperature, region {region}, dates {len(rows[(base, 1)])}: MAE (RMSE), deg F, by lead (hours) ===')
    print(f'{"method":44s}' + ''.join(f'{"L" + str(L):>14s}' for L in show))
    for m in [base] + methods:
        if (m, 1) not in rows:
            continue
        print(f'{m:44s}' + ''.join(f'  {mae(rows[(m, L)]):5.2f} ({rmse(rows[(m, L)]):5.2f})' for L in show))
    rng = np.random.default_rng(3)
    print(f'\n--- change in MAE vs {base} (negative is better), median [95% interval over dates] ---')
    for m in methods:
        if (m, 1) not in rows:
            continue
        cells = []
        for L in (1, 3, 6, 12):
            a, b = rows[(m, L)], rows[(base, L)]; ds = sorted(set(a) & set(b)); o = []
            for _ in range(2000):
                s = list(rng.choice(ds, len(ds))); o.append(mae(a, s) - mae(b, s))
            lo, md, hi = np.percentile(o, [2.5, 50, 97.5]); cells.append(f'L{L}: {md:+.3f} [{lo:+.3f},{hi:+.3f}]')
        print(f'{m:44s}' + '  '.join(cells))


if __name__ == '__main__':
    if sys.argv[1] == 'summary':
        summary(sys.argv[2].split(','), sys.argv[3], sys.argv[4].split(';'), sys.argv[5] if len(sys.argv) > 5 else 'all')
        sys.exit()
    which, specs, outf = sys.argv[2], sys.argv[3].split(';'), sys.argv[4]
    load_common()
    if any(':static' in s for s in specs):
        STATIC = build_static()
    if any('"fit"' in s for s in specs):
        FIT = build_fit(specs)
        json.dump(FIT, open(outf.replace('.json', '_fit.json'), 'w'), indent=0)
    res = {}
    with mp.Pool(4) as pool:
        for day, r in pool.imap_unordered(run_day, [(d, specs) for d in dates(which)]):
            res.update(r); print('done', day, flush=True)
    json.dump({'res': res}, open(outf, 'w'), separators=(',', ':'))
