"""Missed cloud as a predictor of the night's low (RESEARCH.md section 13k).

13i: the cold western lows of December 2026 were on nights with more cloud than the NBM forecast. Can the cloud seen at the issue time, against
the NBM's cloud for the same time, correct the coming nights' lows? Fixed in advance:

    mismatch   = observed cloud now, from the other stations nearby (METAR, the largest reported layer as cover 0 to 1; Gaussian weights,
                 sigma 50 km, the station itself left out: what a place between stations gets), minus the NBM's sky cover now (run T-3h, 3 h)
    correction = b * mismatch, added to our low (the day 1 to 3 mean of the official, NBM and GFS MOS lows, spread between stations: 13g);
                 b fitted by least squares without an intercept, one per issue hour and day, so where the NBM has the cloud right nothing
                 changes (not a bias). A second version adds b2 * mismatch * NBM night cloud (reported, not the decision).

Fitted on the 2026 development dates (the 8th and 22nd of May to November); scored on the held-out dates (the 15th of May to November 2026)
and on December 1 to 8, 2026 (winter; 13h's issues). Days 1 and 2 (the first and second minimum periods from T). Observed low: the METAR
6-hour minima for 00 to 12 UTC extended with the hourly reports to 08:00 local standard time (13h); rows within 20 deg F of the NBM.

    python3 cloudlows.py fetch     METAR cloud (May to November: days 7 to 24 of each month) and NBM sky cover
    python3 cloudlows.py run
Work files in $WW_DATA/cloudlows/; writes results/cloudlows.json.
"""
import os, io, csv, sys, glob, json, datetime as dt
import numpy as np
import fetch_temps as FT
import hilo as HL
import hilo2 as H2
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'pipeline'))
import corrlib as C

W = os.path.join(FT.DATA, 'cloudlows')
W13 = os.path.join(FT.DATA, 'winter13')
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
COVER = {'CLR': 0, 'SKC': 0, 'NSC': 0, 'NCD': 0, 'FEW': 0.2, 'SCT': 0.45, 'BKN': 0.75, 'OVC': 1, 'VV': 1}
SIG, K = 50, 0.25


def sets():
    dev = [dt.datetime(d.year, d.month, d.day, h) for d in FT.dates('devC') for h in FT.ISSUES]
    held = [dt.datetime(d.year, d.month, d.day, h) for d in FT.dates('C') for h in FT.ISSUES]
    dec = [dt.datetime(2026, 12, d, h) for d in range(1, 9) for h in FT.ISSUES]
    return {'dev': dev, 'C': held, 'December': dec}


def metar_month(st, m):
    """METAR cover per hour for days 7 to 24 of month m of 2026 (hour 0 = the 7th, 00 UTC)"""
    fn = os.path.join(W, f'sky_2026{m:02d}.npy')
    if os.path.exists(fn):
        return np.load(fn)
    idx = {s['id']: i for i, s in enumerate(st)}; t0 = dt.datetime(2026, m, 7)
    out = np.full((18 * 24, len(st)), np.nan, np.float32); best = np.full(out.shape, 99.0)
    for s in FT.STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        txt = FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&data=skyc1&data=skyc2&data=skyc3&data=skyc4&year1=2026&month1={m}&day1=6&hour1=23'
                      f'&year2=2026&month2={m}&day2=25&hour2=0&tz=Etc/UTC&format=onlycomma&report_type=3&missing=empty', timeout=600).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M'); h = round((t - t0).total_seconds() / 3600)
            off = abs((t - t0).total_seconds() / 60 - 60 * h); i = idx.get(r['station'])
            if i is None or not 0 <= h < out.shape[0] or off > 15 or off >= best[h, i]:
                continue
            c = [COVER.get((r.get(f'skyc{k}') or '').strip()) for k in range(1, 5)]
            c = [x for x in c if x is not None]
            if c:
                out[h, i] = max(c); best[h, i] = off
        print('metar', m, s, flush=True)
    np.save(fn, out)
    return out


def metar_at(t, st):
    if t.month == 12:
        a = np.load(os.path.join(W13, 'sky_obs.npy')); h = int((t - dt.datetime(2026, 12, 1)).total_seconds() // 3600)
    else:
        a = metar_month(st, t.month); h = int((t - dt.datetime(2026, t.month, 7)).total_seconds() // 3600)
    return a[h] if 0 <= h < len(a) else np.full(len(st), np.nan, np.float32)


def nbm_sky(T, st, idx_cache={}):
    """NBM sky cover (0 to 1) at the stations: at T and the mean over each of the first two minimum periods (03 to 12 UTC), run T-3h"""
    fn = os.path.join(W, f'nbm_{T:%Y%m%d%H}.npz')
    if os.path.exists(fn):
        z = np.load(fn); return z['now'], z['night']
    R = T - dt.timedelta(hours=3)
    lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])

    def get(f):
        g = C.messages(f'{C.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{f:03d}.co.grib2', [':TCDC:surface:'])[0]
        if 'i' not in idx_cache:
            la, lo = g.latlons(); idx_cache['i'] = C.nearest(la, np.where(lo > 180, lo - 360, lo), lat, lon)
        return np.asarray(g.values, np.float32).ravel()[idx_cache['i']] / 100
    now = get(3)
    night = []
    for s in HL.windows(T, 'mn')[:2]:
        fs = [round((s + dt.timedelta(hours=h) - R).total_seconds() / 3600) for h in (3, 6, 9, 12)]
        night.append(np.mean([get(f) for f in fs], 0))
    np.savez_compressed(fn, now=now, night=np.array(night))
    return now, np.array(night)


def fetch():
    st = json.load(open(f'{FT.OUT}/stations.json')); os.makedirs(W, exist_ok=True)
    for m in range(5, 12):
        metar_month(st, m)
    for name, Ts in sets().items():
        for T in Ts:
            nbm_sky(T, st); print('nbm', T, flush=True)
    print('DONE fetch', flush=True)


def main():
    st = json.load(open(f'{FT.OUT}/stations.json')); n = len(st)
    lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])
    HL.NST = n; HL.LAT, HL.LON = lat, lon
    G = HL.gauss(SIG)                                       # diagonal 0: the station itself left out
    off = np.clip(np.round(lon / 15), -8, -5).astype(int)
    import tempcorr as TC
    TC.load_common()
    w13h = {}
    for f in glob.glob(os.path.join(W13, 'archive', '2026', '*', '*', '*.npz')):
        z = np.load(f); w13h[dt.datetime.strptime(str(z['issue']), '%Y%m%d%H')] = z['obs_temp']

    def hourly(t):
        if t.month == 12:
            return w13h.get(t)
        return TC.obs_at(t)

    def obs_low(X):
        if X.month == 12:
            f = os.path.join(W13, 'maxmin', f'{X:%Y%m%d}.npz')
            if not os.path.exists(f):
                return None
            grp = np.load(f)['mn']
        else:
            grp = HL.obs('mn', X)
        ext = np.full(n, np.nan)
        for h in range(5):
            x = hourly(X + dt.timedelta(hours=12 + h))
            x = np.full(n, np.nan) if x is None else np.where(h <= (8 - off) - 12, x, np.nan)
            ext = np.where(np.isnan(ext), x, np.where(np.isnan(x), ext, np.fmin(ext, x)))
        return np.where(np.isfinite(ext) & np.isfinite(grp), np.fmin(grp, ext), np.nan)

    S = sets()
    Xn = H2.mav_xn(S['dev'] + S['C'], st)
    rows = {k: [] for k in S}                               # (issue hour, day j, date, e, mismatch, nbm night cloud, zone)
    for name, Ts in S.items():
        for T in Ts:
            now, night = nbm_sky(T, st)
            c_obs = metar_at(T, st)
            has = np.isfinite(c_obs)
            field = (G @ np.where(has, c_obs, 0)) / (G @ has.astype(float))
            field = np.where(G @ has.astype(float) >= 0.1, field, np.nan)
            mis = field - now
            if name == 'December':
                z = np.load(os.path.join(W13, 'archive', 'days', f'{T:%Y%m%d%H}.npz'))
                lab = [str(x) for x in z['hilo_start']]
            else:
                f = HL.load(T)
                if f is None:
                    continue
                nbm_mn, off_mn = f['mn']
            for j, s in enumerate(HL.windows(T, 'mn')[:2]):
                o = obs_low(s)
                if o is None:
                    continue
                if name == 'December':
                    p = lab.index(f'mn {s:%Y%m%d%H}')
                    base, nb = z['loo_hilo'][p], z['nbm_hilo'][p]
                else:
                    nb, of = nbm_mn[j], off_mn[j]; blend = (nb + of) / 2
                    mx = Xn[T]['mn'][j]; hm = np.isfinite(mx) & np.isfinite(blend)
                    dm = np.where(hm, (nb + of + mx) / 3 - blend, 0.0)
                    base = blend + (G @ dm) / (G @ hm.astype(float) + K)
                ok = np.isfinite(o) & np.isfinite(base) & np.isfinite(nb) & (np.abs(o - nb) <= 20) & np.isfinite(mis) & np.isfinite(night[j])
                for i in np.where(ok)[0]:
                    rows[name].append((T.hour, j, T.date().isoformat(), float(base[i] - o[i]), float(mis[i]), float(night[j][i]), int(off[i])))
            print(name, T, flush=True)
    R = {k: np.array([r[:2] + r[3:] for r in v], float) for k, v in rows.items()}
    Dd = {k: np.array([r[2] for r in v]) for k, v in rows.items()}
    # fit on dev: per issue hour and day, no intercept: e ~ b * mismatch (and the second version with mismatch * night cloud)
    fits = {}
    for hr in FT.ISSUES:
        for j in (0, 1):
            m = (R['dev'][:, 0] == hr) & (R['dev'][:, 1] == j)
            e, x, c = R['dev'][m, 2], R['dev'][m, 3], R['dev'][m, 4]
            b1 = float(np.linalg.lstsq(x[:, None], e, rcond=None)[0][0])
            b2 = np.linalg.lstsq(np.column_stack([x, x * c]), e, rcond=None)[0]
            fits[(hr, j)] = (b1, b2)
    rng = np.random.default_rng(0)
    out = {'fits (deg F per unit of mismatch)': {f'{hr:02d} UTC day {j + 1}': {'b': round(v[0], 3), 'b, b2': [round(float(x), 3) for x in v[1]]}
                                                 for (hr, j), v in fits.items()}}
    for name in ('dev', 'C', 'December'):
        A, Dn = R[name], Dd[name]
        if not len(A):
            continue
        out[name] = {}
        for j in (0, 1):
            for grp, sel in (('all', np.ones(len(A), bool)), ('West (Mountain, Pacific)', A[:, 5] <= -7), ('East, Central', A[:, 5] >= -6)):
                m = (A[:, 1] == j) & sel
                e = A[m, 2]; x = A[m, 3]; c = A[m, 4]; hr = A[m, 0]
                b1 = np.array([fits[(int(h), j)][0] for h in hr]); B2 = np.array([fits[(int(h), j)][1] for h in hr])
                e1 = e - b1 * x                                    # corrected: base - b*x - obs  (b*x predicts the error)
                e2 = e - (B2[:, 0] * x + B2[:, 1] * x * c)
                days = Dn[m]; u = np.unique(days)

                def bt(ea):
                    a = np.array([np.abs(ea[days == d]).sum() for d in u]); b = np.array([np.abs(e[days == d]).sum() for d in u]); k = np.array([(days == d).sum() for d in u])
                    v = [((a[i].sum() - b[i].sum()) / k[i].sum()) for i in (rng.integers(0, len(u), len(u)) for _ in range(2000))]
                    return [round(float(q), 3) for q in np.percentile(v, [50, 2.5, 97.5])]
                out[name][f'day {j + 1}, {grp}'] = {'rows': int(m.sum()), 'dates': len(u), 'mae ours': round(float(np.abs(e).mean()), 3),
                                                    'mae with cloud': round(float(np.abs(e1).mean()), 3), 'mae with cloud x night cloud': round(float(np.abs(e2).mean()), 3),
                                                    'bias ours': round(float(e.mean()), 3), 'bias with cloud': round(float(e1.mean()), 3),
                                                    'cloud - ours': bt(e1), 'cloud x night - ours': bt(e2),
                                                    'mean |correction|': round(float(np.abs(b1 * x).mean()), 3)}
                print(name, j + 1, grp, json.dumps(out[name][f'day {j + 1}, {grp}']), flush=True)
    json.dump(out, open(f'{RES}/cloudlows.json', 'w'), indent=1)


if __name__ == '__main__':
    {'fetch': fetch, 'run': main}[sys.argv[1]]()
