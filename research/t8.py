"""T8: the NBM's thunder and fog against the NWS grid's (REDESIGN section 5 T8; RESEARCH.md 42).

Question: the page names thunder ("Showers and Thunderstorms" when the chance of thunder is 30% or more) and fog ("Patchy Fog", "Fog") in
the hours, days and nights. The forecast visibility itself is not shown (only the station's, "now"), so it is scored as fog. Today both
come from the NWS grid; section 2 would take them from the NBM unless the NWS grid is better on held-out dates (the fallback).

Issues: 03, 09, 15, 21 UTC on the 15th of every month from January 2025 to December 2026 (held out); the 8th of the same months
(development) only to choose the NBM's fog threshold. Leads 3, 9, ... 165 hours, as week.py.
  NBM thunder  the run started 3 hours before the issue: TSTM, the probability of thunder in the shortest window the run has ending at the
               valid time (1 hour to 36 hours, 3 hours to about 78, then 6 or 12); thunder named when it is 30% or more (the page's rule).
  NWS thunder  the NDFD weather string at the valid time (as t6.py): thunder named when an entry T has a coverage of 30% or more in the NWS
               terms (Chc, Sct, Lkly, Num, Def, Wide, Ocnl; SChc and Iso are 20%).
  NBM fog      the probability that the visibility is under 1 mile (VIS, to about 78 hours): fog named at a threshold chosen on the
               development dates (the largest CSI); none past the last VIS hour.
  NWS fog      the weather string has fog (F, ZF or IF) at the valid time.
  truth        thunder: any METAR or special report at the station with TS (TS, VCTS, TSRA, ...) in the window ending at the valid time;
               fog: the routine METAR nearest the valid time (within 15 minutes) has FG (FG, FZFG, BCFG, PRFG; not MIFG).
Scores on station hours where the truth and both sources exist: CSI, POD, FAR, frequency bias; the thunder Brier score (the NWS terms as
20, 40, 60, 80%); differences NBM - NWS with 95% intervals over dates (2,000 resamples); all, days 1 to 3, days 4 to 7, NBM version 5.

    python3 t8.py obs         METAR present weather, every report, the 8th to 16th and the 15th to 23rd -> $WW_DATA/t8/obs_<YYYYMM>_<D>.npz
    python3 t8.py fetch [N]   -> $WW_DATA/t8/issue_<T>.npz
    python3 t8.py score       -> results/t8.json
"""
import sys, os, io, csv, json, re, datetime as dt, concurrent.futures as cf
import numpy as np, pygrib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fetch_temps as FT
import week, t6

OUT = f'{FT.DATA}/t8'
RES = os.path.join(HERE, 'results')
MONTHS = [(y, m) for y in (2025, 2026) for m in range(1, 13)]
HOURS = (3, 9, 15, 21)
LL = tuple(range(3, 166, 6))
LAG = 3
ND = 9
NOW = dt.datetime(2026, 12, 20, 12)
COV = {'SChc': 20, 'Iso': 20, 'Chc': 40, 'Sct': 40, 'Lkly': 60, 'Num': 60, 'Def': 80, 'Wide': 80, 'Ocnl': 80}


# ---- METAR ----------------------------------------------------------------------------------------------------------
def obs_month(args):
    (y, m), d0 = args
    fn = f'{OUT}/obs_{y}{m:02d}_{d0}.npz'
    if os.path.exists(fn):
        return args, 'cached'
    st = json.load(open(f'{FT.OUT}/stations.json')); idx = {s['id']: i for i, s in enumerate(st)}
    t0 = dt.datetime(y, m, d0); nh = ND * 24
    ts = np.zeros((nh, len(st)), bool); seen = np.zeros((nh, len(st)), bool)        # hour bins (t0 + k - 1 h, t0 + k]
    fg = np.full((nh, len(st)), np.nan, np.float32); best = np.full((nh, len(st)), 99.0, np.float32)
    for s in FT.STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        txt = FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&data=wxcodes&year1={y}&month1={m}&day1={d0}&year2={y}&month2={m}'
                      f'&day2={d0 + ND}&tz=Etc/UTC&format=onlycomma&report_type=3&report_type=4&missing=empty', timeout=600).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M'); i = idx.get(r['station'])
            if i is None:
                continue
            w = r.get('wxcodes') or ''
            k = int(np.ceil((t - t0).total_seconds() / 3600))
            if 0 <= k < nh:
                seen[k, i] = True
                if 'TS' in w:
                    ts[k, i] = True
            h = round((t - t0).total_seconds() / 3600); off = abs((t - t0).total_seconds() / 60 - 60 * h)
            if 0 <= h < nh and off <= 15 and off < best[h, i]:
                best[h, i] = off
                fg[h, i] = float(any('FG' in tok and 'MIFG' not in tok for tok in w.split()))
    np.savez_compressed(fn, t0=str(t0), ts=ts, seen=seen, fg=fg)
    return args, int(ts.sum())


# ---- forecasts ------------------------------------------------------------------------------------------------------
def wx_codes(s):
    """(thunder %, fog) from one NDFD weather string"""
    th, fog = 0, 0.0
    for e in s.split('^'):
        p = e.split(':')
        if len(p) > 1:
            if p[1] == 'T':
                th = max(th, COV.get(p[0], 0))
            if p[1] in ('F', 'ZF', 'IF'):
                fog = 1.0
    return th, fog


def ndfd(T):
    ks = [k for d in (T.date() - dt.timedelta(days=1), T.date()) for k in week.ndfd_keys('wx', d) if k[1] <= T - dt.timedelta(minutes=10)]
    out = {}
    for kind in ('8', '7'):
        c = [k for k in ks if k[0] == kind]
        if not c:
            continue
        b = FT.http(f'{week.NDFD}/{max(c, key=lambda k: k[1])[2]}', timeout=600)
        tmp = os.path.join(week.TMP, f't8_{os.getpid()}.grb'); open(tmp, 'wb').write(b)
        for raw, m in zip(t6.raw_messages(b), pygrib.open(tmp)):
            t = m.validDate
            if t in out or m.values.size != week.NPTS_D:
                continue
            tab = np.array([wx_codes(s) for s in t6.wx_table(raw)], np.float32)
            ix = np.ma.filled(np.ma.asarray(m.values), -1).ravel()[week.S_D].astype(int)
            v = np.full((len(ix), 2), np.nan, np.float32); ok = (ix >= 0) & (ix < len(tab))
            v[ok] = tab[ix[ok]]
            out[t] = v
        os.remove(tmp)
    return out


def nbm(R, f):
    """(thunder %, window hours, P(vis < 1 mi) %) at the stations"""
    url = f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{f:03d}.co.grib2'
    idx = FT.http(url + '.idx').decode().splitlines()
    names = [':'.join(l.split(':')[3:]) for l in idx]
    win = [(f - int(m.group(1)), n) for n in names for m in [re.match(rf'TSTM:surface:(\d+)-{f} hour acc fcst:probability forecast$', n)] if m]
    vis = f'VIS:surface:{f} hour fcst:prob <1609.34:prob fcst 2/6:probability forecast'
    want = ([min(win)[1]] if win else []) + ([vis] if vis in names else [])
    gs = dict(zip(want, week.nbm_field(url, want))) if want else {}
    val = lambda g: np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel()[week.S_N].astype(np.float32)
    ns = len(week.S_N)
    th = val(gs[min(win)[1]]) if win and gs.get(min(win)[1]) is not None else np.full(ns, np.nan, np.float32)
    fv = val(gs[vis]) if gs.get(vis) is not None else np.full(ns, np.nan, np.float32)
    return th, (min(win)[0] if win else 0), fv


def issue(T):
    fn = f'{OUT}/issue_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return T, 'cached'
    try:
        week.setup()
        R = T - dt.timedelta(hours=LAG); ns = len(week.S_N); nl = len(LL)
        o = {k: np.full((nl, ns), np.nan, np.float32) for k in ('nbm_th', 'nbm_fog', 'nws_th', 'nws_fog')}
        o['win'] = np.zeros(nl, np.int16)
        held = T.day == 15
        wx = ndfd(T) if held else {}
        for i, L in enumerate(LL):
            t = T + dt.timedelta(hours=L)
            if t > NOW or (not held and L > 78):
                continue
            o['nbm_th'][i], o['win'][i], o['nbm_fog'][i] = nbm(R, L + LAG)
            if t in wx:
                o['nws_th'][i], o['nws_fog'][i] = wx[t][:, 0], wx[t][:, 1]
        np.savez_compressed(fn, **o)
        return T, 'ok'
    except Exception as e:
        return T, f'FAIL {repr(e)[:200]}'


def issues(day):
    return [dt.datetime(y, m, day, h) for y, m in MONTHS for h in HOURS if dt.datetime(y, m, day, h) + dt.timedelta(hours=LL[0]) <= NOW]


# ---- scores ---------------------------------------------------------------------------------------------------------
def rows(day):
    R = {k: [] for k in ('nbm_th', 'nws_th', 'nbm_fog', 'nws_fog', 'ts', 'fg', 'date', 'lead')}
    cache = {}
    for T in issues(day):
        fn = f'{OUT}/issue_{T:%Y%m%d%H}.npz'
        if not os.path.exists(fn):
            continue
        z = np.load(fn); key = (T.year, T.month)
        if key not in cache:
            cache[key] = np.load(f'{OUT}/obs_{T.year}{T.month:02d}_{day}.npz')
        ob = cache[key]; t0 = dt.datetime(T.year, T.month, day)
        for i, L in enumerate(LL):
            h = round(((T + dt.timedelta(hours=L)) - t0).total_seconds() / 3600)
            w = max(int(z['win'][i]), 1)
            if h >= ob['ts'].shape[0] or h - w + 1 < 0:
                continue
            ts = ob['ts'][h - w + 1:h + 1].any(0).astype(np.float32); ts[~ob['seen'][h - w + 1:h + 1].any(0)] = np.nan
            for k in ('nbm_th', 'nws_th', 'nbm_fog', 'nws_fog'):
                R[k].append(z[k][i])
            R['ts'].append(ts); R['fg'].append(ob['fg'][h])
            R['date'].append(np.full(len(ts), T.year * 100 + T.month)); R['lead'].append(np.full(len(ts), L))
    return {k: np.concatenate(v) for k, v in R.items()}


def cont(f, o):
    return np.array([(f & o).sum(), (~f & o).sum(), (f & ~o).sum()], np.float64)


def met(c):
    h, m, fa = c
    return {'csi': h / max(h + m + fa, 1), 'pod': h / max(h + m, 1), 'far': fa / max(h + fa, 1), 'bias': (h + fa) / max(h + m, 1)}


def compare(name, fa, fb, ob, sel, R, extra=None):
    """fa (NBM), fb (NWS) boolean forecasts, ob boolean truth over the rows in sel"""
    dates = np.unique(R['date'][sel]); D = len(dates)
    per = {s: np.array([cont(f[sel & (R['date'] == d)], ob[sel & (R['date'] == d)]) for d in dates]) for s, f in (('nbm', fa), ('nws', fb))}
    res = {'rows': int(sel.sum()), 'events': int(ob[sel].sum()), 'dates': D, 'nbm': met(per['nbm'].sum(0)), 'nws': met(per['nws'].sum(0))}
    rng = np.random.default_rng(0); bs = []
    for _ in range(2000):
        ix = rng.integers(0, D, D); bs.append(met(per['nbm'][ix].sum(0))['csi'] - met(per['nws'][ix].sum(0))['csi'])
    res['diff_csi'] = [res['nbm']['csi'] - res['nws']['csi'], float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]
    if extra is not None:
        pa, pb = extra
        bd = np.array([[((pa - ob) ** 2)[sel & (R['date'] == d)].sum(), ((pb - ob) ** 2)[sel & (R['date'] == d)].sum(), (sel & (R['date'] == d)).sum()] for d in dates])
        t = bd.sum(0); res['brier'] = {'nbm': t[0] / t[2], 'nws': t[1] / t[2]}
        bb = []
        for _ in range(2000):
            ix = rng.integers(0, D, D); s = bd[ix].sum(0); bb.append((s[0] - s[1]) / s[2])
        res['diff_brier'] = [res['brier']['nbm'] - res['brier']['nws'], float(np.percentile(bb, 2.5)), float(np.percentile(bb, 97.5))]
    a, b, d = res['nbm'], res['nws'], res['diff_csi']
    line = (f"  {name:14s} rows {res['rows']:8d} events {res['events']:6d}  CSI nbm {a['csi']:.3f} nws {b['csi']:.3f} diff {d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]"
            f"  POD {a['pod']:.3f}/{b['pod']:.3f} FAR {a['far']:.3f}/{b['far']:.3f} bias {a['bias']:.2f}/{b['bias']:.2f}")
    if extra is not None:
        e = res['diff_brier']; line += f"  Brier {res['brier']['nbm']:.4f}/{res['brier']['nws']:.4f} diff {e[0]:+.4f} [{e[1]:+.4f}, {e[2]:+.4f}]"
    print(line)
    return res


def score():
    out = {}
    # fog threshold on the development dates (the 8th): the largest CSI of P(vis < 1 mi) >= p
    D = rows(8)
    ok = np.isfinite(D['nbm_fog']) & np.isfinite(D['fg'])
    o = D['fg'][ok] > 0.5; best = (0, None)
    for p in range(5, 100, 5):
        c = met(cont(D['nbm_fog'][ok] >= p, o))['csi']
        if c > best[0]:
            best = (c, p)
    PF = best[1]; out['fog_threshold_pct'] = PF; out['fog_threshold_dev_csi'] = best[0]
    print(f'fog threshold (development, {ok.sum()} rows, {o.sum()} fog): P(vis < 1 mi) >= {PF}% (CSI {best[0]:.3f})')
    R = rows(15)
    th_ok = np.isfinite(R['nbm_th']) & np.isfinite(R['nws_th']) & np.isfinite(R['ts'])
    fg_ok = np.isfinite(R['nbm_fog']) & np.isfinite(R['nws_fog']) & np.isfinite(R['fg'])
    subs = {'all': np.ones(len(R['ts']), bool), 'days 1-3': R['lead'] <= 72, 'days 4-7': R['lead'] > 72, 'NBM v5': R['date'] >= 202605}
    for sname, s in subs.items():
        print(sname)
        out[sname] = {
            'thunder': compare('thunder', R['nbm_th'] >= 30, R['nws_th'] >= 30, R['ts'] > 0.5, s & th_ok, R,
                               (np.nan_to_num(R['nbm_th']) / 100, np.nan_to_num(R['nws_th']) / 100)),
            'fog': compare('fog', R['nbm_fog'] >= PF, R['nws_fog'] > 0.5, R['fg'] > 0.5, s & fg_ok, R) if (s & fg_ok).any() else None}
    nf = np.isfinite(R['nws_fog']) & np.isfinite(R['fg']) & ~np.isfinite(R['nbm_fog'])
    out['fog_rows_without_nbm_vis'] = int(nf.sum())
    print('fog rows where the NBM has no visibility (past about 78 hours):', int(nf.sum()))
    # the NWS grid's fog words alone where the NBM has none (decides whether days 4 to 7 show fog)
    m = met(cont(R['nws_fog'][nf] > 0.5, R['fg'][nf] > 0.5))
    m['events'] = int((R['fg'][nf] > 0.5).sum()); out['fog_nws_without_nbm_vis'] = m
    print('  NWS fog there:', {k: round(float(v), 3) for k, v in m.items()})
    os.makedirs(RES, exist_ok=True)
    json.dump(out, open(os.path.join(RES, 't8.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    c = sys.argv[1]
    os.makedirs(OUT, exist_ok=True)
    if c == 'obs':
        todo = [(ym, d) for ym in MONTHS for d in (8, 15) if dt.datetime(ym[0], ym[1], d) < NOW]
        with cf.ThreadPoolExecutor(3) as ex:
            for r in ex.map(obs_month, todo):
                print(r, flush=True)
    elif c == 'fetch':
        with cf.ProcessPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 4) as ex:
            for T, r in ex.map(issue, issues(15) + issues(8)):
                print(T, r, flush=True)
    elif c == 'score':
        score()
