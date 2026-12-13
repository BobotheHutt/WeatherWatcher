"""Precipitation type beyond the radar forecast (RESEARCH.md section 23): does the learned icing call (section 22) hold when it is fed the
HRRR's forecast of the atmosphere 2, 4 and 6 hours ahead, and does a rain-or-snow model with the same inputs (HRRR and station reports, no
radar) beat the HRRR's own snow category at those leads?

The live map's model hours: a run issued at t0 uses the HRRR run started an hour earlier; for the hour V = t0 + L it reads that run's forecast
hour L + 1. Here, for each station-hour of the test (report nearest HH:54 at hour V, as in fzra_heldout.py): the HRRR run started at
V - (L + 1) hours, forecast hour L + 1, at the station's nearest grid point; the station inputs are the other stations' reports of hour
V - L - 1 (the hour before t0, as the training rows use the hour before). L = 2, 4, 6 (forecast hours 3, 5, 7). L = 0 is the test of
section 22 (forecast hour 1, reports of the hour before).

Models: fitted on the development dates with the forecast-hour-1 inputs (as live: the models are trained once, on the newest inputs), then
applied to the held-out dates at each lead. No setting is chosen on the held-out dates: the icing threshold is 0.10 (section 22); the
rain-or-snow threshold is chosen on the development dates out of fold, as in section 22.
Baselines at the same lead: the HRRR categories (freezing rain or ice pellets; snow), and the profile rule for icing.

    python3 fzra_leads.py fetch [DATES]        -> $WW_DATA/fzra/hrrr_f03/D.npz, hrrr_f05, hrrr_f07
    python3 fzra_leads.py test [--json OUT]
"""
import os, sys, csv, gzip, json, time, datetime as dt, concurrent.futures as cf
import numpy as np
import premise_precip as PP
import premise_report as PR
import premise_p3 as P3
import fzra_data as FD
import fzra_heldout as FH

LEADS = (2, 4, 6)


def one(args):
    day, h, fh = args[:3]; want = args[3] if len(args) > 3 else FD.WANT; back = args[4] if len(args) > 4 else fh   # run: back hours before
    v = dt.datetime.strptime(day, '%Y%m%d') + dt.timedelta(hours=h); r = v - dt.timedelta(hours=back)
    url = f'{FD.PH.HRRR}/hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf{fh:02d}.grib2'
    try:
        lines = [l.split(':') for l in PP.http(url + '.idx').decode().strip().split('\n')]
    except Exception:
        return h, None
    rg = {}
    for i, l in enumerate(lines):
        tag = f'{l[3]}:{l[4]}'
        for k, w in want.items():
            if tag == w and k not in rg and (k not in ('prate', 'csnow', 'crain', 'cfrzr', 'cicep') or 'ave' not in ':'.join(l[5:])):
                rg[k] = (int(l[1]), int(lines[i + 1][1]) - 1 if i + 1 < len(lines) else '')
    import pygrib
    res = {}
    for k, rr in rg.items():
        try:
            res[k] = np.asarray(pygrib.fromstring(FD.PH.get(url, rr)).values, np.float32).ravel()[FD._iy]
        except Exception:
            pass
    return h, res


def fetch_frzr(days):
    """after forecast hour 1 the file has only the freezing rain total since the run started: the total one forecast hour earlier too, so
    that the amount of the last hour (the input the model was trained on) is the difference"""
    _grid()
    for day in days:
        for L in LEADS:
            fh = L; d = f'{FD.D}/hrrr_frzr_f{fh:02d}'; os.makedirs(d, exist_ok=True); fn = f'{d}/{day}.npz'
            if os.path.exists(fn):
                continue
            out = np.full((24, len(FD._iy)), np.nan, np.float32)
            with cf.ThreadPoolExecutor(12) as ex:
                for h, res in ex.map(one, [(day, h, fh, {'frzr': 'FRZR:surface'}, fh + 1) for h in range(24)]):
                    if res and 'frzr' in res:
                        out[h] = res['frzr']
            np.savez_compressed(fn, frzr=out)
            print(day, f'frzr f{fh:02d}', flush=True)


def _grid():
    import pygrib
    from scipy.spatial import cKDTree
    if FD._iy is not None:
        return
    ids, S, _ = PP.load_st()
    r = dt.datetime(2026, 1, 11, 0)
    url = f'{FD.PH.HRRR}/hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf01.grib2'
    g = pygrib.fromstring(FD.PH.get(url, FD.PH.ranges(PP.http(url + '.idx'))['t2m']))
    la, lo = g.latlons()
    xyz = lambda lat, lon: np.column_stack([np.cos(np.radians(lat)) * np.cos(np.radians(lon)), np.cos(np.radians(lat)) * np.sin(np.radians(lon)), np.sin(np.radians(lat))])
    _, FD._iy = cKDTree(xyz(la.ravel(), lo.ravel())).query(xyz(np.array([S[s]['lat'] for s in ids]), np.array([S[s]['lon'] for s in ids])))


def fetch(days):
    _grid()
    for day in days:
        for L in LEADS:
            fh = L + 1; d = f'{FD.D}/hrrr_f{fh:02d}'; os.makedirs(d, exist_ok=True); fn = f'{d}/{day}.npz'
            if os.path.exists(fn):
                continue
            out = {k: np.full((24, len(ids)), np.nan, np.float32) for k in FD.WANT}
            t0 = time.time()
            with cf.ThreadPoolExecutor(12) as ex:
                for h, res in ex.map(one, [(day, h, fh) for h in range(24)]):
                    for k, v in (res or {}).items():
                        out[k][h] = v
            np.savez_compressed(fn, **out)
            print(day, f'f{fh:02d}', f'{time.time() - t0:.0f} s', flush=True)


def table(hdir=None):
    """the rows of fzra_heldout.table, with the HRRR inputs from hdir (None: forecast hour 1)"""
    if hdir is None:
        return FH.table()
    import tempfile
    real = FD.D
    with tempfile.TemporaryDirectory() as tmp:     # fzra_heldout.table reads FD.D/hrrr/D.npz and FD.D/dates.json
        os.symlink(hdir, f'{tmp}/hrrr'); os.symlink(f'{real}/dates.json', f'{tmp}/dates.json')
        FD.D = tmp
        try:
            return FH.table()
        finally:
            FD.D = real


def lagged_neighbors(X, lag):
    """station inputs from the reports of hour V - lag (lag = 1: fzra_heldout.neighbors), across days"""
    FH.neighbors(X)                                  # shares of the same hour are computed there and then moved by one hour; redo with lag
    if lag == 1:
        return
    # recompute the same-hour shares, then take them from hour V - lag
    keep = {k: X[k].copy() for k in ('nb_ice', 'nb_snow', 'nb_rain')}
    hrs = np.array([int(dt.datetime.strptime(d, '%Y%m%d').timestamp() // 3600) for d in X['day']]) + X['hour'].astype(int)
    pos = {(h, s): r for r, (h, s) in enumerate(zip(hrs, X['sid']))}
    # the lag-1 shares at row r are the same-hour shares of hour V-1; the lag-L shares are the lag-1 shares of hour V-L+1
    src = np.array([pos.get((h - (lag - 1), s), -1) for h, s in zip(hrs, X['sid'])])
    for k, v in keep.items():
        o = np.full(len(v), np.nan, np.float32); ok = src >= 0; o[ok] = v[src[ok]]; X[k] = o


def build(hdir, lag):
    X, J = table(hdir)
    if hdir is not None:                             # the amount of the last forecast hour: total minus the total an hour earlier
        fh = int(hdir[-2:]); ids, _, _ = PP.load_st(); idx = {s_: i for i, s_ in enumerate(ids)}
        P = {}
        for d in np.unique(X['day']):
            f = f'{FD.D}/hrrr_frzr_f{fh - 1:02d}/{d}.npz'
            P[d] = np.load(f)['frzr'] if os.path.exists(f) else None
        prev = np.array([P[d][h, idx[s_]] if P[d] is not None else np.nan for d, h, s_ in zip(X['day'], X['hour'].astype(int), X['sid'])], np.float32)
        X['h_frzr'] = np.maximum(X['h_frzr'] - prev, 0).astype(np.float32)
    FH.derived(X); lagged_neighbors(X, lag)
    feats = ['h_' + k for k in FD.WANT] + ['warm_aloft', 'frz_depth', 'nb_ice', 'nb_snow', 'nb_rain', 'lon', 'lat']
    F = np.column_stack([X[k].astype(np.float32) for k in feats])
    rows = X['precip'].astype(bool) & np.isin(X['type'], ('rain', 'drizzle', 'snow', 'mixed', 'freezing', 'ice pellets'))
    key = np.char.add(np.char.add(X['day'].astype(str), X['hour'].astype(str)), X['sid'].astype(str))
    return X, J, F, rows, key


def test():
    t0 = time.time()
    X1, J, F1, rows1, k1 = build(None, 1)
    day1 = X1['day']; held = set(J['held']); dev = rows1 & ~np.isin(day1, list(held))
    yi1 = np.isin(X1['type'], FH.ICE); ys1 = X1['type'] == 'snow'
    ice = FH.model().fit(F1[dev], yi1[dev])
    # rain or snow (snow against everything else that falls): threshold out of fold over two halves of the development storms and dates
    storm = {d: i for i, s in enumerate(J['storms']) for d in s}
    grp = np.array([storm.get(d, 1000 + int(d[4:6]) * 40 + int(d[6:8])) for d in day1])
    ug = np.unique(grp[dev]); half = dict(zip(ug, np.arange(len(ug)) % 2)); hv = np.array([half.get(g, -1) for g in grp])
    oof = np.full(len(ys1), np.nan)
    for h in (0, 1):
        tr, te = dev & (hv != h), dev & (hv == h)
        oof[te] = FH.model().fit(F1[tr], ys1[tr]).predict_proba(F1[te])[:, 1]
    ths = np.linspace(0.2, 0.8, 25)
    th_s = float(ths[int(np.argmax([(ys1[dev] & (oof[dev] >= t)).sum() / max((ys1[dev] | (oof[dev] >= t)).sum(), 1) for t in ths]))])
    snow = FH.model().fit(F1[dev], ys1[dev])
    print(f'models fitted on {dev.sum()} development rows (forecast hour 1); snow threshold {th_s:.2f} ({time.time() - t0:.0f} s)\n', flush=True)
    out = {'snow_threshold': th_s, 'ice_threshold': 0.10}
    for L in (0,) + LEADS:
        if L == 0:
            X, F, rows = X1, F1, rows1
        else:
            X, _, F, rows, _ = build(f'{FD.D}/hrrr_f{L + 1:02d}', L + 1)
        day = X['day']; H = rows & np.isin(day, list(held)) & np.isfinite(X['h_t2m'])
        yi, ys = np.isin(X['type'], FH.ICE), X['type'] == 'snow'
        pi = ice.predict_proba(F[H])[:, 1] >= 0.10; ps = snow.predict_proba(F[H])[:, 1] >= th_s
        R = {f'Icing: learned': (yi, pi), 'Icing: HRRR categories (freezing rain or ice pellets)': (yi, ((X['h_cfrzr'] > 0) | (X['h_cicep'] > 0))[H]),
             'Icing: profile rule': (yi, ((X['warm_aloft'] > 1) & (X['h_t2m'] <= 273.15))[H]),
             'Snow: learned (HRRR and stations)': (ys, ps), 'Snow: HRRR snow category': (ys, (X['h_csnow'] > 0)[H])}
        lab = f'Lead {L} h (forecast hour {L + 1}, station reports {L + 1} h old)'
        print(f'{lab}: {H.sum()} held-out station-hours, {(yi & H).sum()} icing, {(ys & H).sum()} snow')
        print('| Rule | CSI | POD | FAR | Bias |'); print('|---|---|---|---|---|'); out[lab] = {}
        for nm, (y, d) in R.items():
            s = P3.scores(day[H], y[H], d); out[lab][nm] = s
            print(f"| {nm} | {PR.fmt(s['csi'])} | {PR.fmt(s['pod'])} | {PR.fmt(s['far'])} | {s['bias']:.2f} |")
        for a, b in (('Icing: learned', 'Icing: HRRR categories (freezing rain or ice pellets)'), ('Icing: learned', 'Icing: profile rule'),
                     ('Snow: learned (HRRR and stations)', 'Snow: HRRR snow category')):
            v = P3.diff_boot(day[H], R[a][0][H], R[a][1], R[b][1]); out[lab][f'{a} minus {b}'] = v
            print(f'CSI, {a} minus {b}: {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]')
        print(flush=True)
    out['seconds'] = round(time.time() - t0); print(f"{out['seconds']} s")
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=float)


if __name__ == '__main__':
    if sys.argv[1] == 'fetch':
        fetch(sys.argv[2:] or json.load(open(FD.D + '/dates.json'))['dates'])
    elif sys.argv[1] == 'frzr':
        fetch_frzr(sys.argv[2:] or json.load(open(FD.D + '/dates.json'))['dates'])
    elif sys.argv[1] == 'test':
        test()
