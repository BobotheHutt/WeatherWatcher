"""Days 1 to 3: the NBM against the official NWS forecast, and a station bias correction on top (RESEARCH.md section 13).

Question: past the 12 hours of the hourly correction the site shows the official forecast (NDFD). Is the NBM better there too, as it is in the
first 12 hours (section 9), and does removing each station's habitual error help?

Forecasts, for each issue time T (03, 09, 15, 21 UTC), at leads L = 15, 18, ... 72 hours, at the grid point nearest each station:
  NBM       the run started at T-3h (00, 06, 12 or 18 UTC). Past 36 hours the NBM is 3-hourly, and only the runs at those hours reach the
            3-hour steps that line up with T; a run 3 hours old at T is complete (runs arrive 70 to 90 minutes after they start), so this is
            a forecast a visitor could have seen, one hour older than the T-2h run used for the first 12 hours.
  official  the newest NDFD file whose name time is at least 10 minutes before T, as in fetch_ndfd.py.
Variables: temperature and dew point (deg F), wind speed (kt).

Station bias correction (sbias): for each station and variable, the mean error of the NBM (observed minus forecast) at the same time of day
(within an hour), from the NBM's 1- to 12-hour forecasts of section 5 and 8 (data already on disk) on development dates (the 8th, 11th, 19th and
22nd) strictly before the issue date and at most W days before it, shrunk toward zero: sum / (n + k). The corrected forecast is NBM + bias.
W and k are chosen on the 19th of each month (development); the held-out 15ths are scored once with the chosen values.

Scoring: errors larger than 20 deg F or kt against the NBM are dropped as bad readings (as in section 5); every method is scored on the same
rows, where the official forecast exists. MAE by day (day 1: leads 15 to 24 h, day 2: 27 to 48 h, day 3: 51 to 63 h, because the NDFD files used here end at
about 64 hours) and at 24, 48 and 63 hours; the 95% interval of each difference comes from resampling the dates (2,000 resamples).

    python3 dayahead.py nbm dev19|A        fetch the NBM
    python3 dayahead.py ndfd dev19|A       fetch the official forecast
    python3 dayahead.py score              tune on dev19, score A
    python3 dayahead.py nbm C; python3 dayahead.py ndfd C; python3 dayahead.py score C
                                           NBM version 5: the 15th of May to November 2026, with the 2025 settings
    python3 dayahead.py score spread       the station bias spread between stations (station left out): sigma, k on dev19; A and C
Writes $WW_DATA/temps/day_YYYYmmddHH.npz (nbm_*) and dayndfd_YYYYmmddHH.npz (ndfd_*), shape leads x stations; results/dayahead.json.
"""
import sys, os, json, datetime as dt, tempfile, multiprocessing as mp
import numpy as np, pygrib
import fetch_temps as FT
import fetch_ndfd as FN

OUT = FT.OUT
LL = tuple(range(15, 73, 3))
NBM_LAG = 3
KT = 1.943844
VARS = ('temp', 'dpt', 'wind')
NBM_NAME = {'temp': ':TMP:2 m above ground:', 'dpt': ':DPT:2 m above ground:', 'wind': ':WIND:10 m above ground:'}
NDFD_VAR = {'temp': 'temp', 'dpt': 'td', 'wind': 'wspd'}
QC = 20.0
TMP = os.environ.get('WW_TMP', tempfile.gettempdir())
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')


def dates(which):
    if which == 'dev19':
        return [dt.date(2025, m, 19) for m in range(1, 13)]
    return FT.dates(which)


def k2f(a):
    return (np.asarray(a, np.float32) - 273.15) * 1.8 + 32


# ---- NBM ------------------------------------------------------------------------------------------------------
def nbm_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/day_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        R = T - dt.timedelta(hours=NBM_LAG)
        o = {v: [] for v in VARS}
        for L in LL:
            url = f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{L + NBM_LAG:03d}.co.grib2'
            gs = FT.field(url, [NBM_NAME[v] for v in VARS])
            o['temp'].append(k2f(gs[0].values.ravel()[S_N]))
            o['dpt'].append(k2f(gs[1].values.ravel()[S_N]))
            o['wind'].append(np.asarray(gs[2].values.ravel()[S_N], np.float32) * KT)
        np.savez_compressed(fn, **{'nbm_' + v: np.array(a, np.float32) for v, a in o.items()})
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:100]}'


# ---- official forecast ---------------------------------------------------------------------------------------
def ndfd_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/dayndfd_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        res = {}
        for v in VARS:
            var = NDFD_VAR[v]
            ks = [k for k in FN.keys(var, T.date()) + (FN.keys(var, T.date() - dt.timedelta(days=1)) if hr < 2 else [])
                  if k[0] <= T - dt.timedelta(minutes=10)]
            a = np.full((len(LL), len(IDX)), np.nan, np.float32)
            if ks:
                tmp = os.path.join(TMP, f'dayndfd_{os.getpid()}.grb')
                open(tmp, 'wb').write(FT.http(f'{FN.BUCKET}/{max(ks)[1]}', timeout=600))
                for m in pygrib.open(tmp):
                    L = round((m.validDate - T).total_seconds() / 3600)
                    if L in LL and m.values.size == NPTS:
                        x = np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 9000), np.nan).ravel()[IDX]
                        a[LL.index(L)] = (x - 273.15) * 1.8 + 32 if v in ('temp', 'dpt') else x * KT
                os.remove(tmp)
            res['ndfd_' + v] = a
        np.savez_compressed(fn, **res)
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:100]}'


# ---- scoring --------------------------------------------------------------------------------------------------
OBS = {}
def obs(v, t):
    """observations at hour t for all stations (NaN where missing or outside the stored days 8 to 24)"""
    key = (t.year, t.month)
    if key not in OBS:
        a = np.load(f'{OUT}/obs_{t.year}{t.month:02d}.npz'); b = np.load(f'{OUT}/obsv_{t.year}{t.month:02d}.npz')
        OBS[key] = (dt.datetime.fromisoformat(str(a['t0'])), {'temp': a['temp'], 'dpt': b['dwpf'], 'wind': b['sknt']})
    t0, d = OBS[key]
    h = int((t - t0).total_seconds() // 3600)
    return d[v][h] if 0 <= h < d[v].shape[0] else np.full(d[v].shape[1], np.nan, np.float32)


def short_sums(day):
    """per variable: sum and count of the NBM's 1- to 12-hour errors on one development date, by station and UTC hour of the valid time"""
    out = {}
    for v in VARS:
        S = np.zeros((24, NST)); N = np.zeros((24, NST))
        for hr in FT.ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr)
            f1, f2 = f'{OUT}/{T:%Y%m%d%H}.npz', f'{OUT}/vars_{T:%Y%m%d%H}.npz'
            if not (os.path.exists(f1) and os.path.exists(f2)):
                continue
            fc = np.load(f1)['nbm'] if v == 'temp' else np.load(f2)['nbm_dpt' if v == 'dpt' else 'nbm_wind']
            for L in range(1, 13):
                V = T + dt.timedelta(hours=L)
                e = obs(v, V) - fc[L]
                ok = np.isfinite(e) & (np.abs(e) <= QC)
                S[V.hour] += np.where(ok, e, 0); N[V.hour] += ok
        out[v] = (S, N)
    return out


SRC = {}
GS = {}
def bias(v, T, W, *p):
    """station bias for each valid hour of day, from development dates before T's date and within W days. p = (k,): the station's own;
    p = (sigma, k): spread from nearby stations with Gaussian weights, the station itself left out"""
    S = np.zeros((24, NST)); N = np.zeros((24, NST))
    for d in SRC:
        if d < T.date() and (T.date() - d).days <= W:
            S += SRC[d][v][0]; N += SRC[d][v][1]
    S3 = S + np.roll(S, 1, 0) + np.roll(S, -1, 0); N3 = N + np.roll(N, 1, 0) + np.roll(N, -1, 0)
    if len(p) == 2:
        G = GS[p[0]]
        return (S3 @ G.T) / (N3 @ G.T + p[1])
    return S3 / (N3 + p[0])


def gauss(sig):
    st = json.load(open(f'{OUT}/stations.json'))
    lat, lon = np.array([s['lat'] for s in st]), np.array([s['lon'] for s in st])
    dx = (lon[None] - lon[:, None]) * 111.32 * np.cos(np.radians(lat[:, None])); dy = (lat[None] - lat[:, None]) * 111.2
    G = np.exp(-(dx * dx + dy * dy) / (2.0 * sig * sig))
    np.fill_diagonal(G, 0)
    return G


def sname(s):
    return 'sbias W={} k={}'.format(*s) if len(s) == 2 else 'spread W={} sigma={} k={}'.format(*s)


def rows(which, settings):
    """per date: abs errors summed by method, variable and lead, with counts. settings: {var: (W, k)} for sbias, or a list of them to try"""
    out = {}
    for day in dates(which):
        acc = {}
        for hr in FT.ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr)
            fa, fb = f'{OUT}/day_{T:%Y%m%d%H}.npz', f'{OUT}/dayndfd_{T:%Y%m%d%H}.npz'
            if not os.path.exists(fa):
                continue
            A = np.load(fa); B = np.load(fb) if os.path.exists(fb) else None
            for v in VARS:
                nbm = A['nbm_' + v]
                off = B['ndfd_' + v] if B is not None else np.full(nbm.shape, np.nan, np.float32)
                bs = {s: bias(v, T, *s) for s in settings[v]}
                for i, L in enumerate(LL):
                    V = T + dt.timedelta(hours=L)
                    o = obs(v, V)
                    ok = np.isfinite(o) & np.isfinite(nbm[i]) & (np.abs(o - nbm[i]) <= QC)
                    if B is not None:
                        ok &= np.isfinite(off[i])
                    m = {'nbm': nbm[i], 'official': off[i]}
                    for s, b in bs.items():
                        m[sname(s)] = nbm[i] + np.nan_to_num(b[V.hour])
                    for name, f in m.items():
                        a = acc.setdefault((name, v, L), [0.0, 0])
                        a[0] += float(np.abs(o[ok] - f[ok]).sum()); a[1] += int(ok.sum())
        out[day] = acc
    return out


GROUPS = {'day 1': [L for L in LL if L <= 24], 'day 2': [L for L in LL if 24 < L <= 48], 'day 3': [L for L in LL if 48 < L <= 63],
          '24 h': [24], '48 h': [48], '63 h': [63]}


def mae(R, days, name, v, Ls):
    s = sum(R[d].get((name, v, L), [0, 0])[0] for d in days for L in Ls); n = sum(R[d].get((name, v, L), [0, 0])[1] for d in days for L in Ls)
    return s / n if n else float('nan'), n


def boot(R, a, b, v, Ls, n=2000, seed=0):
    days = sorted(R); rng = np.random.default_rng(seed)
    sa = np.array([[R[d].get((a, v, L), [0, 0])[0] for L in Ls] for d in days]).sum(1)
    sb = np.array([[R[d].get((b, v, L), [0, 0])[0] for L in Ls] for d in days]).sum(1)
    nn = np.array([[R[d].get((a, v, L), [0, 0])[1] for L in Ls] for d in days]).sum(1)
    out = []
    for _ in range(n):
        i = rng.integers(0, len(days), len(days))
        out.append(sa[i].sum() / nn[i].sum() - sb[i].sum() / nn[i].sum())
    return [round(float(x), 3) for x in np.percentile(out, [50, 2.5, 97.5])]


def score_c():
    """NBM version 5 (2026): the 15th of May to November 2026, with the settings chosen on the 2025 development dates (nothing is tuned on
    2026); the station bias comes from the 2026 development dates (the 8th and 22nd) before each issue date"""
    for d in FT.dates('devC'):
        SRC[d] = short_sums(d)
    chosen = json.load(open(f'{RES}/dayahead.json'))['chosen']
    held = rows('C', {v: [tuple(chosen[v])] for v in VARS})
    res = {'chosen (from 2025)': chosen, 'C': {}}
    for v in VARS:
        sb = 'sbias W={} k={}'.format(*chosen[v])
        res['C'][v] = {}
        for g, Ls in GROUPS.items():
            r = {name: round(mae(held, held, name, v, Ls)[0], 3) for name in ('official', 'nbm', sb)}
            r['rows'] = mae(held, held, 'nbm', v, Ls)[1]
            r['nbm - official'] = boot(held, 'nbm', 'official', v, Ls)
            r['sbias - nbm'] = boot(held, sb, 'nbm', v, Ls)
            r['sbias - official'] = boot(held, sb, 'official', v, Ls)
            res['C'][v][g] = r
            print(v, g, json.dumps(r), flush=True)
    json.dump(res, open(f'{RES}/dayahead_C.json', 'w'), indent=1)


def score_spread():
    """the station bias spread to places between stations: Gaussian weights over the other stations, the scored station left out. W as chosen
    in 2025; sigma and k chosen on dev19 (2025); scored on A (2025) and C (2026, bias from the 2026 development dates)"""
    chosen = json.load(open(f'{RES}/dayahead.json'))['chosen']
    SIG = (25, 50, 100); KS = (8, 32, 128)
    for sg in SIG:
        GS[sg] = gauss(sg)
    for m in range(1, 13):
        for d in (8, 11, 19, 22):
            SRC[dt.date(2025, m, d)] = short_sums(dt.date(2025, m, d))
    grid = {v: [(chosen[v][0], sg, k) for sg in SIG for k in KS] for v in VARS}
    dev = rows('dev19', grid)
    res = {'dev19': {}, 'chosen': {}}
    for v in VARS:
        base = mae(dev, dev, 'nbm', v, LL)[0]
        tried = {sname(s): round(mae(dev, dev, sname(s), v, LL)[0] - base, 4) for s in grid[v]}
        best = min(grid[v], key=lambda s: tried[sname(s)])
        res['dev19'][v] = {'nbm': round(base, 3), 'change by setting': tried}; res['chosen'][v] = best
        print(v, 'dev19', round(base, 3), 'best', best, tried[sname(best)], flush=True)
    for which in ('A', 'C'):
        if which == 'C':
            SRC.clear()
            for d in FT.dates('devC'):
                SRC[d] = short_sums(d)
        specs = {v: [tuple(chosen[v]), tuple(res['chosen'][v])] for v in VARS}
        held = rows(which, specs)
        res[which] = {}
        for v in VARS:
            sb, sp = sname(specs[v][0]), sname(specs[v][1])
            res[which][v] = {}
            for g, Ls in GROUPS.items():
                r = {name: round(mae(held, held, name, v, Ls)[0], 3) for name in ('official', 'nbm', sb, sp)}
                r['rows'] = mae(held, held, 'nbm', v, Ls)[1]
                r['spread - nbm'] = boot(held, sp, 'nbm', v, Ls)
                r['spread - official'] = boot(held, sp, 'official', v, Ls)
                r['station - nbm'] = boot(held, sb, 'nbm', v, Ls)
                res[which][v][g] = r
                print(which, v, g, json.dumps(r), flush=True)
    json.dump(res, open(f'{RES}/dayahead_spread.json', 'w'), indent=1)


def score():
    global SRC
    for m in range(1, 13):
        for d in (8, 11, 19, 22):
            SRC[dt.date(2025, m, d)] = short_sums(dt.date(2025, m, d))
    grid = [(W, k) for W in (30, 120, 365) for k in (2, 8, 32)]
    dev = rows('dev19', {v: grid for v in VARS})
    res = {'dev19': {}, 'chosen': {}, 'A': {}}
    for v in VARS:
        base = mae(dev, dev, 'nbm', v, LL)[0]
        tried = {f'W={W} k={k}': round(mae(dev, dev, f'sbias W={W} k={k}', v, LL)[0] - base, 4) for W, k in grid}
        res['dev19'][v] = {'nbm': round(base, 3), 'change by setting': tried}
        best = min(grid, key=lambda s: tried[f'W={s[0]} k={s[1]}'])
        res['chosen'][v] = best
        print(v, 'dev19 NBM', round(base, 3), 'best', best, tried[f'W={best[0]} k={best[1]}'], flush=True)
    held = rows('A', {v: [tuple(res['chosen'][v])] for v in VARS})
    for v in VARS:
        sb = 'sbias W={} k={}'.format(*res['chosen'][v])
        res['A'][v] = {}
        for g, Ls in GROUPS.items():
            r = {name: round(mae(held, held, name, v, Ls)[0], 3) for name in ('official', 'nbm', sb)}
            r['rows'] = mae(held, held, 'nbm', v, Ls)[1]
            r['nbm - official'] = boot(held, 'nbm', 'official', v, Ls)
            r['sbias - nbm'] = boot(held, sb, 'nbm', v, Ls)
            r['sbias - official'] = boot(held, sb, 'official', v, Ls)
            res['A'][v][g] = r
            print(v, g, json.dumps(r), flush=True)
    os.makedirs(RES, exist_ok=True)
    json.dump(res, open(f'{RES}/dayahead.json', 'w'), indent=1)


S_N = IDX = NPTS = None
NST = 0
if __name__ == '__main__':
    st = json.load(open(f'{OUT}/stations.json')); NST = len(st)
    lat, lon = [s['lat'] for s in st], [s['lon'] for s in st]
    what = sys.argv[1]
    if what == 'score':
        score_c() if sys.argv[2:] == ['C'] else score_spread() if sys.argv[2:] == ['spread'] else score(); sys.exit()
    jobs = [(d, h) for d in dates(sys.argv[2]) for h in FT.ISSUES]
    if what == 'nbm':
        g = FT.field(f'{FT.NBM}/blend.20251115/18/core/blend.t18z.core.f042.co.grib2', [NBM_NAME['temp']])[0]
        S_N = FT.nearest(g, lat, lon); fun, procs = nbm_job, 4
    else:
        k = FN.keys('temp', dt.date(2025, 1, 15))[0][1]
        tmp = os.path.join(TMP, 'dayndfd_grid.grb'); open(tmp, 'wb').write(FT.http(f'{FN.BUCKET}/{k}', timeout=600))
        g = pygrib.open(tmp).message(1); NPTS = g.values.size; IDX = FT.nearest(g, lat, lon); os.remove(tmp)
        fun, procs = ndfd_job, 3
    n = bad = 0
    with mp.Pool(procs) as p:
        for s in p.imap_unordered(fun, jobs):
            n += 1; bad += s.startswith('FAIL')
            if s.startswith('FAIL') or n % 12 == 0:
                print(n, s, flush=True)
    print('DONE', what, n, 'failed', bad, flush=True)
