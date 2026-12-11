"""Daily highs and lows, days 1 to 3: the NBM's maximum and minimum temperature against the official forecast's (RESEARCH.md section 13c).

The site's day highs and lows come from the official forecast (NWS maxTemperature and minTemperature). Would the NBM's be better, and does a
station bias correction help, at stations and between them? NBM version 5, the 15th of May to November 2026 (set C), scored once.

Periods: in both products the contiguous-US maximum covers 12 to 00 UTC and the minimum 00 to 12 UTC (the GRIB time ranges). For an issue time
T (03, 09, 15, 21 UTC) day k is the k-th period of each kind that starts at or after T, so day 1 ends 15 to 33 hours after T.
  NBM       the run started at T-3h (as in dayahead.py), TMAX and TMIN, grid point nearest each station.
  official  the newest NDFD maxt/mint file (YGUZ98 / YHUZ98, the first three days) whose name time is at least 10 minutes before T.
  observed  the METAR 6-hour maximum and minimum groups (1snTTT, 2snTTT): the maximum of those reported at 18 and 00 UTC covers 12 to 00 UTC
            exactly, the minimum of those at 06 and 12 UTC covers 00 to 12 UTC. Both reports are required. Stations without the groups (most
            AWOS) drop out.
Corrections (added to the NBM): the station's mean error (observed minus NBM) over the development dates (the 8th and 22nd of May to November
2026) before the issue date, one value per station for highs and one for lows, all three days pooled, shrunk toward zero: sum / (n + k);
`spread`: the same from nearby stations only (Gaussian weights, sigma in km, the scored station left out), which is what a place without a
station gets. k and sigma are chosen on the development dates (each scored with the development dates before it).

Scoring: errors larger than 20 deg F against the NBM are dropped as bad readings; every method on the same rows (where all exist); MAE by day;
95% intervals from resampling the dates (2,000 resamples).

    python3 hilo.py obs          METAR groups for days 7 to 27 of May to November 2026
    python3 hilo.py nbm          NBM for C and devC
    python3 hilo.py ndfd         official forecast for C and devC
    python3 hilo.py score
Writes $WW_DATA/temps/hilo_obs_2026MM.npz, hilo_nbm_YYYYmmddHH.npz, hilo_ndfd_YYYYmmddHH.npz (mx, mn: 3 days x stations); results/hilo_C.json.
"""
import sys, os, io, re, csv, json, datetime as dt, tempfile, multiprocessing as mp
import numpy as np, pygrib
import fetch_temps as FT
import fetch_ndfd as FN

OUT = FT.OUT
TMP = os.environ.get('WW_TMP', tempfile.gettempdir())
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
NBM_LAG = 3
QC = 20.0
KINDS = ('mx', 'mn')
H0 = {'mx': 12, 'mn': 0}
MONTHS = range(5, 12)
D0, D1 = 7, 27


def windows(T, kind):
    s = T.replace(hour=H0[kind], minute=0)
    if s < T:
        s += dt.timedelta(days=1)
    return [s + dt.timedelta(days=k) for k in range(3)]


def c2f(s, ttt):
    return (int(ttt) / 10.0 * (-1 if s == '1' else 1)) * 1.8 + 32


# ---- observed ------------------------------------------------------------------------------------------------------
G1 = re.compile(r'(?<=\s)1([01])(\d{3})(?=\s|$)'); G2 = re.compile(r'(?<=\s)2([01])(\d{3})(?=\s|$)')
def obs_month(m):
    fn = f'{OUT}/hilo_obs_2026{m:02d}.npz'
    if os.path.exists(fn):
        return
    st = json.load(open(f'{OUT}/stations.json')); idx = {s['id']: i for i, s in enumerate(st)}
    t0 = dt.datetime(2026, m, D0); nd = D1 - D0
    g = {(k, h): np.full((nd + 1, len(st)), np.nan, np.float32) for k in KINDS for h in ((18, 0) if k == 'mx' else (6, 12))}
    for s in FT.STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        txt = FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&data=metar&year1=2026&month1={m}&day1={D0}&year2=2026&month2={m}&day2={D1 + 1}'
                      f'&tz=Etc/UTC&format=onlycomma&report_type=3&missing=empty', timeout=600).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
            syn = (t + dt.timedelta(minutes=15)).replace(minute=0)          # 17:45 to 18:14 is the 18 UTC report
            if syn.hour not in (0, 6, 12, 18) or t.minute < 45 and t.minute > 14:
                continue
            rmk = ' ' + r['metar'].split(' RMK ', 1)[1] if ' RMK ' in r['metar'] else ''
            d = (syn - t0).days
            i = idx[r['station']]
            if syn.hour in (18, 0):
                x = G1.search(rmk)
                dd = d - 1 if syn.hour == 0 else d                           # the 00 UTC report closes the previous day's 12-00 UTC period
                if x and 0 <= dd <= nd:
                    g[('mx', syn.hour)][dd, i] = c2f(*x.groups())
            else:
                x = G2.search(rmk)
                if x and 0 <= d <= nd:
                    g[('mn', syn.hour)][d, i] = c2f(*x.groups())
        print(m, s, flush=True)
    mx = np.fmax(g[('mx', 18)], g[('mx', 0)]); mx[np.isnan(g[('mx', 18)]) | np.isnan(g[('mx', 0)])] = np.nan
    mn = np.fmin(g[('mn', 6)], g[('mn', 12)]); mn[np.isnan(g[('mn', 6)]) | np.isnan(g[('mn', 12)])] = np.nan
    mx[(mx < -60) | (mx > 130)] = np.nan; mn[(mn < -60) | (mn > 130)] = np.nan
    np.savez_compressed(fn, t0=str(t0), mx=mx, mn=mn)


OBS = {}
def obs(kind, s):
    """observed maximum (period starting 12 UTC on s's date) or minimum (starting 00 UTC), all stations"""
    if s.month not in OBS:
        a = np.load(f'{OUT}/hilo_obs_2026{s.month:02d}.npz'); OBS[s.month] = (dt.datetime.fromisoformat(str(a['t0'])), a['mx'], a['mn'])
    t0, mx, mn = OBS[s.month]
    d = (s.replace(hour=0) - t0).days
    a = mx if kind == 'mx' else mn
    return a[d] if 0 <= d < a.shape[0] else np.full(a.shape[1], np.nan, np.float32)


# ---- forecasts -------------------------------------------------------------------------------------------------------
def issues():
    return [(d, h) for d in FT.dates('C') + FT.dates('devC') for h in FT.ISSUES]


def nbm_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/hilo_nbm_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        R = T - dt.timedelta(hours=NBM_LAG)
        o = {}
        for kind in KINDS:
            a = []
            for s in windows(T, kind):
                L = round((s + dt.timedelta(hours=12) - R).total_seconds() / 3600)
                nm = f":{'TMAX' if kind == 'mx' else 'TMIN'}:2 m above ground:{L - 12}-{L} hour {'max' if kind == 'mx' else 'min'} fcst:"
                g = FT.field(f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{L:03d}.co.grib2', [nm])[0]
                a.append((np.asarray(g.values, np.float32).ravel()[S_N] - 273.15) * 1.8 + 32)
            o[kind] = np.array(a, np.float32)
        np.savez_compressed(fn, **o)
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:120]}'


def ndfd_keys(folder, hdr, day):
    FN.VARS[folder] = hdr
    return FN.keys(folder, day)


def ndfd_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/hilo_ndfd_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        o = {}
        for kind, folder, hdrs in (('mx', 'maxt', ('YGUZ98', 'YGUZ97')), ('mn', 'mint', ('YHUZ98', 'YHUZ97'))):
            want = windows(T, kind)
            a = np.full((3, len(IDX)), np.nan, np.float32)
            for hdr in hdrs:
                if not np.isnan(a).all(1).any():
                    break
                ks = [k for k in ndfd_keys(folder, hdr, T.date()) + ndfd_keys(folder, hdr, T.date() - dt.timedelta(days=1))
                      if k[0] <= T - dt.timedelta(minutes=10)]
                if not ks:
                    continue
                tmp = os.path.join(TMP, f'hilo_{os.getpid()}.grb')
                open(tmp, 'wb').write(FT.http(f'{FN.BUCKET}/{max(ks)[1]}', timeout=600))
                for m in pygrib.open(tmp):
                    s = m.validDate
                    if s not in want and s - dt.timedelta(hours=12) in want:
                        s -= dt.timedelta(hours=12)
                    if s in want and m.values.size == NPTS and np.isnan(a[want.index(s)]).all():
                        x = np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 9000), np.nan).ravel()[IDX]
                        a[want.index(s)] = (x - 273.15) * 1.8 + 32
                os.remove(tmp)
            o[kind] = a
        np.savez_compressed(fn, **o)
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:120]}'


# ---- scoring ---------------------------------------------------------------------------------------------------------
def load(T):
    a, b = f'{OUT}/hilo_nbm_{T:%Y%m%d%H}.npz', f'{OUT}/hilo_ndfd_{T:%Y%m%d%H}.npz'
    if not (os.path.exists(a) and os.path.exists(b)):
        return None
    A, B = np.load(a), np.load(b)
    return {k: (A[k], B[k]) for k in KINDS}


def gauss(sig):
    la, lo = np.radians(LAT), np.radians(LON)
    dx = (LON[None] - LON[:, None]) * 111.32 * np.cos(la[:, None]); dy = (LAT[None] - LAT[:, None]) * 111.2
    G = np.exp(-(dx * dx + dy * dy) / (2.0 * sig * sig)).astype(np.float32)
    np.fill_diagonal(G, 0)
    return G


def src_sums():
    """per development date and kind: sum and count of the NBM's errors, all issue times and days of that date"""
    out = {}
    for day in FT.dates('devC'):
        S = {k: np.zeros(NST) for k in KINDS}; N = {k: np.zeros(NST) for k in KINDS}
        for hr in FT.ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr)
            f = load(T)
            if f is None:
                continue
            for kind in KINDS:
                for j, s in enumerate(windows(T, kind)):
                    e = obs(kind, s) - f[kind][0][j]
                    ok = np.isfinite(e) & (np.abs(e) <= QC)
                    S[kind] += np.where(ok, e, 0); N[kind] += ok
        out[day] = (S, N)
    return out


def rows(which, specs, SRC, GS):
    """per date: abs errors summed by (method, kind, day), with counts. specs: ('station', k) or ('spread', sigma, k)"""
    out = {}
    for day in FT.dates(which):
        S = {k: np.zeros(NST) + sum(SRC[d][0][k] for d in SRC if d < day) for k in KINDS}
        N = {k: np.zeros(NST) + sum(SRC[d][1][k] for d in SRC if d < day) for k in KINDS}
        acc = {}
        for hr in FT.ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr)
            f = load(T)
            if f is None:
                continue
            for kind in KINDS:
                nbm, off = f[kind]
                b = {}
                for sp in specs:
                    s0, n0 = S[kind], N[kind]
                    if sp[0] == 'station':
                        b[sp] = s0 / (n0 + sp[1])
                    else:
                        G = GS[sp[1]]
                        b[sp] = (G @ s0) / (G @ n0 + sp[2])
                for j, s in enumerate(windows(T, kind)):
                    o = obs(kind, s)
                    ok = np.isfinite(o) & np.isfinite(nbm[j]) & np.isfinite(off[j]) & (np.abs(o - nbm[j]) <= QC)
                    m = {'nbm': nbm[j], 'official': off[j]}
                    for sp, bb in b.items():
                        m[name(sp)] = nbm[j] + bb
                    for nm, x in m.items():
                        a = acc.setdefault((nm, kind, j), [0.0, 0])
                        a[0] += float(np.abs(o[ok] - x[ok]).sum()); a[1] += int(ok.sum())
        out[day] = acc
    return out


def name(sp):
    return f'station k={sp[1]}' if sp[0] == 'station' else f'spread sigma={sp[1]} k={sp[2]}'


def mae(R, nm, kind, j):
    s = sum(R[d].get((nm, kind, j), [0, 0])[0] for d in R); n = sum(R[d].get((nm, kind, j), [0, 0])[1] for d in R)
    return s / n if n else float('nan'), n


def boot(R, a, b, kind, j, n=2000, seed=0):
    days = sorted(R); rng = np.random.default_rng(seed)
    sa = np.array([R[d].get((a, kind, j), [0, 0])[0] for d in days]); sb = np.array([R[d].get((b, kind, j), [0, 0])[0] for d in days])
    nn = np.array([R[d].get((a, kind, j), [0, 0])[1] for d in days])
    out = []
    for _ in range(n):
        i = rng.integers(0, len(days), len(days))
        out.append((sa[i].sum() - sb[i].sum()) / nn[i].sum())
    return [round(float(x), 3) for x in np.percentile(out, [50, 2.5, 97.5])]


def score():
    SRC = src_sums()
    SIG = (25, 50, 100); KS = (4, 16, 64)
    GS = {s: gauss(s) for s in SIG}
    grid = [('station', k) for k in KS] + [('spread', s, k) for s in SIG for k in KS]
    dev = rows('devC', grid, SRC, GS)
    res = {'devC': {}, 'chosen': {}, 'C': {}}
    for kind in KINDS:
        base = sum(mae(dev, 'nbm', kind, j)[0] for j in range(3))
        tried = {name(sp): round(sum(mae(dev, name(sp), kind, j)[0] for j in range(3)) / 3 - base / 3, 4) for sp in grid}
        res['devC'][kind] = {'nbm': round(base / 3, 3), 'official': round(sum(mae(dev, 'official', kind, j)[0] for j in range(3)) / 3, 3),
                             'change by setting': tried}
        res['chosen'][kind] = {t: min((sp for sp in grid if sp[0] == t), key=lambda sp: tried[name(sp)]) for t in ('station', 'spread')}
        print(kind, json.dumps(res['devC'][kind]), res['chosen'][kind], flush=True)
    specs = sorted({sp for kind in KINDS for sp in res['chosen'][kind].values()})
    held = rows('C', specs, SRC, GS)
    for kind in KINDS:
        st, sp = name(res['chosen'][kind]['station']), name(res['chosen'][kind]['spread'])
        res['C'][kind] = {}
        for j in range(3):
            r = {nm: round(mae(held, nm, kind, j)[0], 3) for nm in ('official', 'nbm', st, sp)}
            r['rows'] = mae(held, 'nbm', kind, j)[1]
            r['nbm - official'] = boot(held, 'nbm', 'official', kind, j)
            r['station - nbm'] = boot(held, st, 'nbm', kind, j)
            r['station - official'] = boot(held, st, 'official', kind, j)
            r['spread - nbm'] = boot(held, sp, 'nbm', kind, j)
            r['spread - official'] = boot(held, sp, 'official', kind, j)
            res['C'][kind][f'day {j + 1}'] = r
            print(kind, j + 1, json.dumps(r), flush=True)
    res['chosen'] = {k: {t: name(v) for t, v in d.items()} for k, d in res['chosen'].items()}
    json.dump(res, open(f'{RES}/hilo_C.json', 'w'), indent=1)


S_N = IDX = NPTS = None
NST = 0
if __name__ == '__main__':
    st = json.load(open(f'{OUT}/stations.json')); NST = len(st)
    LAT, LON = np.array([s['lat'] for s in st]), np.array([s['lon'] for s in st])
    what = sys.argv[1]
    if what == 'obs':
        for m in MONTHS:
            obs_month(m)
        print('DONE obs', flush=True); sys.exit()
    if what == 'score':
        score(); sys.exit()
    if what == 'nbm':
        g = FT.field(f'{FT.NBM}/blend.20261015/06/core/blend.t06z.core.f042.co.grib2', [':TMAX:2 m above ground:30-42 hour max fcst:'])[0]
        S_N = FT.nearest(g, LAT, LON); fun, procs = nbm_job, 4
    else:
        k = ndfd_keys('maxt', 'YGUZ98', dt.date(2026, 10, 15))[0][1]
        tmp = os.path.join(TMP, 'hilo_grid.grb'); open(tmp, 'wb').write(FT.http(f'{FN.BUCKET}/{k}', timeout=600))
        g = pygrib.open(tmp).message(1); NPTS = g.values.size; IDX = FT.nearest(g, LAT, LON); os.remove(tmp)
        fun, procs = ndfd_job, 3
    n = bad = 0
    with mp.Pool(procs) as p:
        for s in p.imap_unordered(fun, issues()):
            n += 1; bad += s.startswith('FAIL')
            if s.startswith('FAIL') or n % 12 == 0:
                print(n, s, flush=True)
    print('DONE', what, n, 'failed', bad, flush=True)
