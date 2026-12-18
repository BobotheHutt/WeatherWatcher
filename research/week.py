"""T2: the NBM against the NWS grid (NDFD) for days 1 to 7 (REDESIGN section 5, RESEARCH.md section 33).

Question: section 2 of the redesign takes temperature, dew point, wind, cloud cover and amount from the NBM out to day 7, and decision A takes
the days 4 to 7 highs and lows from whichever source is more accurate. Which is more accurate, held out?

Issue times T = 03, 09, 15, 21 UTC on the 15th of May to November 2026 (set C, NBM version 5; 28 issue times). Nothing is tuned: this is a
choice between two sources, scored once.
  NBM       the run started at T-3h (as in dayahead.py), forecast hour L+3, grid point nearest each station.
  official  for each quantity the newest contiguous-US NDFD file whose name time is at least 10 minutes before T: the day 1 to 3 file
            (..UZ98: hourly to 36 h, then 3-hourly to about 66 h) and the day 4 to 7 file (..UZ97: 6-hourly from about 72 to 162 h after
            its base hour, issued about five times a day). The day 1 to 3 file wins where both exist. The official amount (qpf) has no day
            4 to 7 file: it ends at about 66 hours.
Leads L = 3, 9, ... 165 hours, so every valid time is 00, 06, 12 or 18 UTC (where the day 4 to 7 files have values); day d holds the leads
in (24(d-1), 24d].

Quantities and what they are scored against:
  temperature, dew point (deg F), wind speed (kt)   the station's routine METAR nearest the hour (within 15 minutes)
  cloud cover (%)            URMA total cloud cover (the NWS's own analysis, used to verify its grids) at the station's grid point, and, as a
                             second truth, the METAR sky cover (the highest layer amount: clear 0, few 19, scattered 44, broken 75, overcast
                             or vertical visibility 100). ASOS ceilometers see only to 12,000 ft, so the METAR misses high cloud. The NBM is
                             calibrated toward URMA, which may favor it there; the METAR check does not share that.
  6-hour amount              URMA 6-hour precipitation analysis (inside the River Forecast Centers' areas) on the 2.5 km grid: CSI, POD, FAR,
                             frequency bias and FSS at 0.01, 0.10, 0.25 and 0.50 in (FSS over squares of 1, 5, 13 and 41 grid points, about
                             2.5, 13, 33 and 104 km), and MAE. The official grid is put on the NBM's grid (nearest point). The same at
                             stations against the sum of the six hourly METAR amounts (all six required).
  highs and lows (deg F)     the METAR 6-hour maximum and minimum groups, as in hilo.py (12 to 00 UTC and 00 to 12 UTC); day k is the k-th
                             period of each kind that starts at or after T, k = 1 to 7.
Errors larger than 20 deg F or kt against the NBM are dropped as bad readings (as in sections 5 and 13). Every comparison uses the rows
where both sources and the truth exist. 95% intervals of each difference come from resampling the dates (2,000 resamples).

    python3 week.py obs          stations (if missing), hourly METARs and the max/min groups for set C
    python3 week.py fetch        per issue time: the NBM, the official grids, URMA; amount scores on the grid
    python3 week.py score        results/week_C.json (kept as week_C.json.gz)
Writes $WW_DATA/temps/wk_obs_2026MM.npz, week_YYYYmmddHH.npz (station values and grid amount sums).
"""
import sys, os, io, re, csv, json, datetime as dt, tempfile, urllib.parse, multiprocessing as mp
import numpy as np, pygrib
from scipy.ndimage import uniform_filter
from scipy.spatial import cKDTree
import fetch_temps as FT
import hilo as HL

OUT = FT.OUT
TMP = os.environ.get('WW_TMP', tempfile.gettempdir())
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
NDFD = 'https://noaa-ndfd-pds.s3.amazonaws.com'
URMA = 'https://noaa-urma-pds.s3.amazonaws.com'
LL = tuple(range(3, 166, 6))
NBM_LAG = 3
KT = 1.943844
QC = 20.0
MONTHS = range(5, 12)
D0, ND = 15, 9                                   # observations: 9 days from the 15th
HV = ('temp', 'dpt', 'wind', 'sky')              # hourly quantities from both sources
NBM_NAME = {'temp': 'TMP:2 m above ground:{f} hour fcst:', 'dpt': 'DPT:2 m above ground:{f} hour fcst:',
            'wind': 'WIND:10 m above ground:{f} hour fcst:', 'sky': 'TCDC:surface:{f} hour fcst:',
            'qpf': 'APCP:surface:{a}-{f} hour acc fcst:'}
NDFD_VAR = {'temp': 'temp', 'dpt': 'td', 'wind': 'wspd', 'sky': 'sky', 'qpf': 'qpf', 'mx': 'maxt', 'mn': 'mint'}
THR = (0.254, 2.54, 6.35, 12.7)                  # mm: 0.01, 0.10, 0.25, 0.50 in
WIN = (1, 5, 13, 41)
COVER = {'CLR': 0, 'SKC': 0, 'NSC': 0, 'NCD': 0, 'FEW': 19, 'SCT': 44, 'BKN': 75, 'OVC': 100, 'VV': 100}


def k2f(a):
    return (np.asarray(a, np.float64) - 273.15) * 1.8 + 32


def windows(T, kind, n=7):
    s = T.replace(hour=HL.H0[kind], minute=0)
    if s < T:
        s += dt.timedelta(days=1)
    return [s + dt.timedelta(days=k) for k in range(n)]


# ---- observations -----------------------------------------------------------------------------------------------
def obs_month(m):
    fn = f'{OUT}/wk_obs_2026{m:02d}.npz'
    if os.path.exists(fn):
        return m, 'cached'
    st = json.load(open(f'{OUT}/stations.json')); idx = {s['id']: i for i, s in enumerate(st)}
    t0 = dt.datetime(2026, m, D0); nh = ND * 24
    a = {k: np.full((nh, len(st)), np.nan, np.float32) for k in ('temp', 'dpt', 'wind', 'sky', 'pcp')}
    best = np.full((nh, len(st)), 99.0, np.float32)
    for s in FT.STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        txt = FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&data=tmpf&data=dwpf&data=sknt&data=skyc1&data=skyc2&data=skyc3&data=skyc4'
                      f'&data=p01i&year1=2026&month1={m}&day1={D0}&year2=2026&month2={m}&day2={D0 + ND}&tz=Etc/UTC&format=onlycomma'
                      f'&report_type=3&missing=empty&trace=0.0001', timeout=600).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
            h = round((t - t0).total_seconds() / 3600)
            off = abs((t - t0).total_seconds() / 60 - 60 * h)
            i = idx.get(r['station'])
            if i is None or not 0 <= h < nh or off > 15 or off >= best[h, i]:
                continue
            best[h, i] = off
            for k, c, lo, hi in (('temp', 'tmpf', -60, 130), ('dpt', 'dwpf', -80, 100), ('wind', 'sknt', 0, 150), ('pcp', 'p01i', 0, 10)):
                v = r.get(c)
                a[k][h, i] = float(v) if v and lo <= float(v) <= hi else np.nan
            cov = [COVER[r[f'skyc{j}'].strip()] for j in (1, 2, 3, 4) if r.get(f'skyc{j}', '').strip() in COVER]
            a['sky'][h, i] = max(cov) if cov else np.nan
        print(m, s, flush=True)
    np.savez_compressed(fn, t0=str(t0), **a)
    return m, int(np.isfinite(a['temp']).sum())


# ---- grids and files ----------------------------------------------------------------------------------------------
def nbm_field(url, names):
    """decoded messages whose idx entry is exactly each name (field:level:time:), None where absent"""
    idx = FT.http(url + '.idx').decode().splitlines()
    out = []
    for nm in names:
        k = next((i for i, l in enumerate(idx) if ':'.join(l.split(':')[3:]) == nm), None)
        if k is None:
            out.append(None); continue
        a = int(idx[k].split(':')[1]); b = int(idx[k + 1].split(':')[1]) - 1 if k + 1 < len(idx) else ''
        out.append(pygrib.fromstring(FT.http(url, (a, b))))
    return out


def ndfd_keys(var, day):
    out, tok = [], ''
    while True:
        x = FT.http(f'{NDFD}/?list-type=2&prefix=wmo/{var}/{day:%Y/%m/%d}/&max-keys=1000{tok}').decode()
        for k in re.findall(r'<Key>([^<]*)</Key>', x):
            m = re.search(r'Y.UZ9([78])_KWBN_(\d{12})$', k)
            if m:
                out.append((m.group(1), dt.datetime.strptime(m.group(2), '%Y%m%d%H%M'), k))
        t = re.search(r'<NextContinuationToken>([^<]*)<', x)
        if not t:
            return out
        tok = '&continuation-token=' + urllib.parse.quote(t.group(1))


def ndfd_messages(var, T):
    """(file kind, message) of the newest day 1 to 3 and day 4 to 7 files at least 10 minutes before T, day 1 to 3 first"""
    ks = [k for d in (T.date() - dt.timedelta(days=1), T.date()) for k in ndfd_keys(var, d) if k[1] <= T - dt.timedelta(minutes=10)]
    for kind in ('8', '7'):
        c = [k for k in ks if k[0] == kind]
        if not c:
            continue
        tmp = os.path.join(TMP, f'wk_{os.getpid()}.grb')
        open(tmp, 'wb').write(FT.http(f'{NDFD}/{max(c, key=lambda k: k[1])[2]}', timeout=600))
        for m in pygrib.open(tmp):
            if m.values.size == NPTS_D:
                yield kind, m
        os.remove(tmp)


def ndfd_values(m):
    return np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 9000), np.nan).ravel()


def urma_tcdc(t):
    g = nbm_field(f'{URMA}/urma2p5.{t:%Y%m%d}/urma2p5.t{t:%H}z.2dvaranl_ndfd.grb2_wexp',
                  ['TCDC:entire atmosphere (considered as a single layer):anl:'])[0]
    return None if g is None else np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel()


def urma_pcp(t):
    """6-hour precipitation (mm) ending at t on the NBM grid, NaN outside the River Forecast Centers' areas (the mask file's codes 150 to
    162; 98 and 99 are outside them) and where the analysis has no value"""
    b = f'{URMA}/urma2p5.{t:%Y%m%d}/urma2p5.{t:%Y%m%d%H}.pcp_06h'
    try:
        g = pygrib.fromstring(FT.http(f'{b}.wexp.grb2')); k = pygrib.fromstring(FT.http(f'{b}.mask.grb2'))
    except Exception:
        return None
    x = np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel()
    c = np.ma.filled(np.ma.asarray(k.values, np.float64), np.nan).ravel()
    x[~((c >= 150) & (c <= 162))] = np.nan
    return x


def grid_sums(f, o, ok):
    """contingency, FSS and MAE sums of one 6-hour amount field f against o where ok (flat arrays on the NBM grid)"""
    f2, o2, okg = f.reshape(GSHAPE), o.reshape(GSHAPE), ok.reshape(GSHAPE).astype(np.float64)
    c = np.zeros((len(THR), 4)); fs = np.zeros((len(THR), len(WIN), 2))
    for i, t in enumerate(THR):
        bf, bo = (f2 >= t) & (okg > 0), (o2 >= t) & (okg > 0)
        c[i] = [np.sum(bf & bo), np.sum(~bf & bo), np.sum(bf & ~bo), np.sum(~bf & ~bo & (okg > 0))]
        for j, w in enumerate(WIN):
            if w == 1:
                pf, po = bf.astype(np.float64), bo.astype(np.float64)
            else:
                n = np.maximum(uniform_filter(okg, w, mode='constant'), 1e-9)
                pf = uniform_filter(bf.astype(np.float64), w, mode='constant') / n
                po = uniform_filter(bo.astype(np.float64), w, mode='constant') / n
            m = okg > 0
            fs[i, j] = [np.sum((pf[m] - po[m]) ** 2), np.sum(pf[m] ** 2 + po[m] ** 2)]
    d = np.abs(f2 - o2)[okg > 0]
    return c, fs, np.array([d.sum(), d.size, f2[okg > 0].sum(), o2[okg > 0].sum()])


# ---- one issue time -----------------------------------------------------------------------------------------------
def issue_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/week_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        R = T - dt.timedelta(hours=NBM_LAG)
        nl, ns = len(LL), len(S_N)
        o = {f'{s}_{v}': np.full((nl, ns), np.nan, np.float32) for s in ('nbm', 'ndfd') for v in HV + ('qpf',)}
        o.update({f'{s}_{k}': np.full((7, ns), np.nan, np.float32) for s in ('nbm', 'ndfd') for k in ('mx', 'mn')})
        o['urma_sky'] = np.full((nl, ns), np.nan, np.float32); o['urma_qpf'] = np.full((nl, ns), np.nan, np.float32)
        gc = {s: np.full((nl, len(THR), 4), np.nan) for s in ('nbm', 'ndfd')}
        gf = {s: np.full((nl, len(THR), len(WIN), 2), np.nan) for s in ('nbm', 'ndfd')}
        gm = {s: np.full((nl, 4), np.nan) for s in ('nbm', 'ndfd')}
        W = {k: windows(T, k) for k in ('mx', 'mn')}
        # official grids: station values, and the whole amount grid per lead
        qd = {}
        for v in HV + ('qpf', 'mx', 'mn'):
            for kind, m in ndfd_messages(NDFD_VAR[v], T):
                x = ndfd_values(m)
                if v in ('mx', 'mn'):
                    if m.validDate in W[v]:
                        k = W[v].index(m.validDate)
                        if np.isnan(o[f'ndfd_{v}'][k]).all():
                            o[f'ndfd_{v}'][k] = k2f(x[S_D])
                    continue
                if v == 'qpf':
                    if m['lengthOfTimeRange'] != 6 or m.validDate.minute or m.validDate.hour % 6:
                        continue
                    t = m.validDate + dt.timedelta(hours=6)
                else:
                    t = m.validDate
                L = round((t - T).total_seconds() / 3600)
                if L not in LL or not np.isnan(o[f'ndfd_{v}'][LL.index(L)]).all():
                    continue
                y = k2f(x) if v in ('temp', 'dpt') else x * KT if v == 'wind' else x
                o[f'ndfd_{v}'][LL.index(L)] = y[S_D]
                if v == 'qpf':
                    q = y[D2N]; q[FAR_] = np.nan; qd[L] = q
        # NBM, URMA, amount scores
        for i, L in enumerate(LL):
            f = L + NBM_LAG; t = T + dt.timedelta(hours=L)
            names = [NBM_NAME[v].format(f=f, a=f - 6) for v in HV + ('qpf',)]
            ex = {}
            for k in ('mx', 'mn'):
                for j, s in enumerate(W[k]):
                    if s + dt.timedelta(hours=12) == R + dt.timedelta(hours=f):
                        ex[k] = j; names.append(f"{'TMAX' if k == 'mx' else 'TMIN'}:2 m above ground:{f - 12}-{f} hour {'max' if k == 'mx' else 'min'} fcst:")
            gs = nbm_field(f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{f:03d}.co.grib2', names)
            vals = [None if g is None else np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel() for g in gs]
            for v, x in zip(HV + ('qpf',), vals):
                if x is not None:
                    o[f'nbm_{v}'][i] = (k2f(x) if v in ('temp', 'dpt') else x * KT if v == 'wind' else x)[S_N]
            for n, k in enumerate(ex):
                x = vals[len(HV) + 1 + n]
                if x is not None:
                    o[f'nbm_{k}'][ex[k]] = k2f(x)[S_N]
            c = urma_tcdc(t)
            if c is not None:
                o['urma_sky'][i] = c[S_N]
            u = urma_pcp(t); qn = vals[len(HV)]
            if u is not None:
                o['urma_qpf'][i] = u[S_N]
                if qn is not None:
                    ok = np.isfinite(u) & np.isfinite(qn)
                    if L in qd:
                        ok &= np.isfinite(qd[L])
                        gc['ndfd'][i], gf['ndfd'][i], gm['ndfd'][i] = grid_sums(np.nan_to_num(qd[L]), u, ok)
                    gc['nbm'][i], gf['nbm'][i], gm['nbm'][i] = grid_sums(np.nan_to_num(qn), u, ok)
        for s in ('nbm', 'ndfd'):
            o[f'g_{s}_ct'], o[f'g_{s}_fss'], o[f'g_{s}_mae'] = gc[s], gf[s], gm[s]
        np.savez_compressed(fn, **o)
        return 'ok'
    except Exception as e:
        import traceback
        return f'FAIL {T} {str(e)[:120]} {traceback.format_exc()[-300:]}'


S_N = S_D = D2N = FAR_ = NPTS_D = GSHAPE = None
def setup():
    """station and grid indices, from one NBM and one official message (cached in $WW_DATA/temps/week_grid.npz)"""
    global S_N, S_D, D2N, FAR_, NPTS_D, GSHAPE
    fn = f'{OUT}/week_grid.npz'
    if not os.path.exists(fn):
        st = json.load(open(f'{OUT}/stations.json')); lat = [s['lat'] for s in st]; lon = [s['lon'] for s in st]
        gn = nbm_field(f'{FT.NBM}/blend.20260615/00/core/blend.t00z.core.f006.co.grib2', [NBM_NAME['temp'].format(f=6)])[0]
        tmp = os.path.join(TMP, 'wk_grid.grb')
        open(tmp, 'wb').write(FT.http(f'{NDFD}/wmo/maxt/2026/06/15/YGUZ97_KWBN_202606150533', timeout=600))
        gd = pygrib.open(tmp).message(1)
        la, lo = gd.latlons(); lo = np.where(lo > 180, lo - 360, lo)
        tree = cKDTree(FT.xyz(la.ravel(), lo.ravel()))
        nla, nlo = gn.latlons(); nlo = np.where(nlo > 180, nlo - 360, nlo)
        dist, d2n = tree.query(FT.xyz(nla.ravel(), nlo.ravel()))
        np.savez_compressed(fn, s_n=FT.nearest(gn, lat, lon), s_d=FT.nearest(gd, lat, lon), d2n=d2n, far=dist * 6371 > 2.0,
                            npts_d=gd.values.size, gshape=gn.values.shape)
        os.remove(tmp)
    z = np.load(fn)
    S_N, S_D, D2N, FAR_, NPTS_D, GSHAPE = z['s_n'], z['s_d'], z['d2n'], z['far'], int(z['npts_d']), tuple(z['gshape'])


# ---- scoring ------------------------------------------------------------------------------------------------------
OBS = {}
def obs_at(k, t):
    m = t.month if t.day >= D0 else t.month - 1
    if m not in OBS:
        z = np.load(f'{OUT}/wk_obs_2026{m:02d}.npz'); OBS[m] = (dt.datetime.fromisoformat(str(z['t0'])), {x: z[x] for x in z.files if x != 't0'})
    t0, d = OBS[m]
    h = round((t - t0).total_seconds() / 3600)
    if k == 'pcp6':
        if not 5 <= h < d['pcp'].shape[0]:
            return None
        return d['pcp'][h - 5:h + 1].sum(0) * 25.4          # mm; NaN unless all six hours are there
    return d[k][h] if 0 <= h < d[k].shape[0] else None


def day_of(L):
    return (L - 1) // 24 + 1


def boot_diff(per, n=2000, seed=0):
    """per: {date: (sum_a, sum_b, count)}; median and 95% interval of mean_a - mean_b over resampled dates"""
    ds = sorted(per); a = np.array([per[d] for d in ds]); rng = np.random.default_rng(seed); out = []
    for _ in range(n):
        s = a[rng.integers(0, len(ds), len(ds))].sum(0)
        out.append((s[0] - s[1]) / s[2])
    return [round(float(x), 4) for x in np.percentile(out, [50, 2.5, 97.5])]


def boot_ratio(per, fun, n=2000, seed=0):
    """per: {date: array of sums}; fun(sums) -> value; median and 95% interval over resampled dates"""
    ds = sorted(per); a = np.array([per[d] for d in ds]); rng = np.random.default_rng(seed); out = []
    for _ in range(n):
        out.append(fun(a[rng.integers(0, len(ds), len(ds))].sum(0)))
    return [round(float(x), 4) for x in np.nanpercentile(out, [50, 2.5, 97.5])]


def score():
    days = FT.dates('C'); res = {}
    acc = {}                                      # (quantity, truth, day) -> date -> [sum |e| nbm, sum |e| ndfd, n]
    def add(key, d, en, eo):
        r = acc.setdefault(key, {}).setdefault(d, np.zeros(3))
        r += [np.abs(en).sum(), np.abs(eo).sum(), en.size]
    pc = {}                                       # amount at stations: (truth, day, thr) -> date -> 2 x 4 contingency
    gr = {}                                       # amount on the grid: (src, day) -> date -> sums
    for day in days:
        for hr in (3, 9, 15, 21):
            T = dt.datetime(day.year, day.month, day.day, hr)
            fn = f'{OUT}/week_{T:%Y%m%d%H}.npz'
            if not os.path.exists(fn):
                print('missing', fn); continue
            z = np.load(fn)
            for i, L in enumerate(LL):
                t = T + dt.timedelta(hours=L); dd = day_of(L)
                for v in HV:
                    n, f = z[f'nbm_{v}'][i], z[f'ndfd_{v}'][i]
                    truths = (('obs', obs_at(v, t)),) if v != 'sky' else (('urma', z['urma_sky'][i]), ('metar', obs_at('sky', t)))
                    for tn, ob in truths:
                        if ob is None:
                            continue
                        ok = np.isfinite(n) & np.isfinite(f) & np.isfinite(ob)
                        if v != 'sky':
                            ok &= np.abs(ob - n) <= QC
                        if ok.any():
                            add((v, tn, dd), day, (n - ob)[ok], (f - ob)[ok])
                # amount at stations, 6 hours ending at t
                for tn, ob in (('metar', obs_at('pcp6', t)), ('urma', z['urma_qpf'][i])):
                    if ob is None:
                        continue
                    n, f = z['nbm_qpf'][i], z['ndfd_qpf'][i]
                    for src, x in (('nbm', n), ('ndfd', f)):
                        ok = np.isfinite(n) & np.isfinite(ob) & (np.isfinite(f) if np.isfinite(f).any() else True)
                        if src == 'ndfd' and not np.isfinite(f).any():
                            continue
                        for j, th in enumerate(THR):
                            bf, bo = x[ok] >= th, ob[ok] >= th
                            r = pc.setdefault((src, tn, dd, j), {}).setdefault(day, np.zeros(4))
                            r += [np.sum(bf & bo), np.sum(~bf & bo), np.sum(bf & ~bo), np.sum(~bf & ~bo)]
                # amount on the grid
                for src in ('nbm', 'ndfd'):
                    if np.isfinite(z[f'g_{src}_mae'][i]).all():
                        both = np.isfinite(z['g_ndfd_mae'][i]).all()
                        key = (src, dd, 'both' if both else 'nbm_only')
                        s = np.concatenate([z[f'g_{src}_ct'][i].ravel(), z[f'g_{src}_fss'][i].ravel(), z[f'g_{src}_mae'][i]])
                        r = gr.setdefault(key, {}); r[day] = r.get(day, 0) + s
            # highs and lows
            for k in ('mx', 'mn'):
                for j, s in enumerate(windows(T, k)):
                    ob = obs_hilo(k, s)
                    if ob is None:
                        continue
                    n, f = z[f'nbm_{k}'][j], z[f'ndfd_{k}'][j]
                    ok = np.isfinite(n) & np.isfinite(f) & np.isfinite(ob) & (np.abs(ob - n) <= QC)
                    if ok.any():
                        add((k, 'metar', j + 1), day, (n - ob)[ok], (f - ob)[ok])
    out = {'mae': {}, 'amount_stations': {}, 'amount_grid': {}}
    for (v, tn, dd), per in sorted(acc.items()):
        s = np.sum(list(per.values()), 0)
        out['mae'][f'{v} {tn} day{dd}'] = {'n': int(s[2]), 'nbm': round(s[0] / s[2], 3), 'official': round(s[1] / s[2], 3),
                                           'nbm-official': boot_diff(per)}
    def csi(c): return c[0] / (c[0] + c[1] + c[2]) if c[0] + c[1] + c[2] else np.nan
    for key in sorted(pc):
        src, tn, dd, j = key
        if src != 'nbm':
            continue
        pn = pc[key]; s = np.sum(list(pn.values()), 0)
        e = {'n': int(s.sum()), 'nbm': stats(s)}
        po = pc.get(('ndfd', tn, dd, j))
        if po:
            so = np.sum(list(po.values()), 0); e['official'] = stats(so)
            com = {d: np.concatenate([pn[d], po[d]]) for d in pn if d in po}
            e['csi nbm-official'] = boot_ratio(com, lambda a: csi(a[:4]) - csi(a[4:]))
        out['amount_stations'][f'{tn} day{dd} >={THR[j] / 25.4:.2f}in'] = e
    nt, nw = len(THR), len(WIN)
    def unpack(a):
        return a[:nt * 4].reshape(nt, 4), a[nt * 4:nt * 4 + nt * nw * 2].reshape(nt, nw, 2), a[-4:]
    for (src, dd, kind), per in sorted(gr.items()):
        c, f, m = unpack(np.sum(list(per.values()), 0))
        e = {'mae_mm': round(m[0] / m[1], 4), 'bias_total': round(m[2] / m[3], 3), 'points': int(m[1])}
        for j, th in enumerate(THR):
            e[f'>={th / 25.4:.2f}in'] = dict(stats(c[j]), fss={f'{WIN[w]}': round(1 - f[j, w, 0] / f[j, w, 1], 4) for w in range(nw)})
        if src == 'nbm' and kind == 'both' and ('ndfd', dd, 'both') in gr:
            po = gr[('ndfd', dd, 'both')]; com = {d: np.concatenate([per[d], po[d]]) for d in per if d in po}
            L2 = len(per[next(iter(per))])
            e['nbm-official'] = {'mae_mm': boot_ratio(com, lambda a: unpack(a[:L2])[2][0] / unpack(a[:L2])[2][1] - unpack(a[L2:])[2][0] / unpack(a[L2:])[2][1])}
            for j, th in enumerate(THR):
                e['nbm-official'][f'csi >={th / 25.4:.2f}in'] = boot_ratio(com, lambda a, j=j: csi(unpack(a[:L2])[0][j]) - csi(unpack(a[L2:])[0][j]))
                for w in range(nw):
                    e['nbm-official'][f'fss{WIN[w]} >={th / 25.4:.2f}in'] = boot_ratio(
                        com, lambda a, j=j, w=w: (1 - unpack(a[:L2])[1][j, w, 0] / unpack(a[:L2])[1][j, w, 1]) - (1 - unpack(a[L2:])[1][j, w, 0] / unpack(a[L2:])[1][j, w, 1]))
        out['amount_grid'][f'{src} day{dd} {kind}'] = e
    os.makedirs(RES, exist_ok=True)
    json.dump(out, open(f'{RES}/week_C.json', 'w'), indent=1)
    for k, e in out['mae'].items():
        print(f"{k:24s} n={e['n']:7d} nbm={e['nbm']:.3f} off={e['official']:.3f} diff={e['nbm-official']}")


def stats(c):
    h, mi, fa, cn = c
    return {'csi': round(h / max(h + mi + fa, 1), 4), 'pod': round(h / max(h + mi, 1), 4), 'far': round(fa / max(h + fa, 1), 4),
            'bias': round((h + fa) / max(h + mi, 1), 3)}


HILO = {}
def obs_hilo(k, s):
    """observed max (12-00 UTC) or min (00-12 UTC) for the period starting at s, from hilo.py's files"""
    if s.month not in HILO:
        fn = f'{OUT}/hilo_obs_2026{s.month:02d}.npz'
        HILO[s.month] = np.load(fn) if os.path.exists(fn) else None
    z = HILO[s.month]
    d = s.day - HL.D0
    if z is None or not 0 <= d < z[k].shape[0]:
        return None
    return z[k][d]


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    what = sys.argv[1]
    if what == 'obs':
        if not os.path.exists(f'{OUT}/stations.json'):
            FT.stations()
        for m in MONTHS:
            print(obs_month(m), flush=True)
            HL.obs_month(m)
    elif what == 'fetch':
        setup()
        jobs = [(d, h) for d in FT.dates('C') for h in (3, 9, 15, 21)]
        if len(sys.argv) > 2:
            jobs = jobs[:int(sys.argv[2])]
        with mp.Pool(int(os.environ.get('WW_PROCS', 4))) as p:
            for r in p.imap_unordered(issue_job, jobs):
                print(r, flush=True)
    elif what == 'score':
        score()
