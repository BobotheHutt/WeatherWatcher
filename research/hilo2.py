"""Daily highs and lows from the day 1 to 3 combined forecast (RESEARCH.md section 13g).

Question: the combined day 1 to 3 forecast (the mean of the NBM, the official forecast and GFS MOS, spread between stations) has lower hourly
errors than the official forecast. Does that carry over to the day's high and low, which the site still takes from the official forecast?

Same periods, issue times, observations, rows and quality control as hilo.py (13c): maximum 12 to 00 UTC, minimum 00 to 12 UTC, day k the k-th
period of each kind starting at or after T, observed from the METAR 6-hour groups. Set C (the 15th of May to November 2026), scored once.
Nothing is fitted here: the spreading settings are the live ones (sigma 50 km, k 0.25), chosen on the development dates in 13f.

Methods (the official forecast's high or low is the baseline):
  official          the official maxt / mint (what the site shows now)
  nbm               the NBM's TMAX / TMIN
  blend             their mean
  mean3             the mean of the official, the NBM and GFS MOS's own maximum / minimum (MAV X/N, run T-9h; its period is 7 am to 7 pm and
                    7 pm to 8 am local standard time, not quite the UTC periods): the same three members as the hourly method. At a station
                    with MOS ("own") and spread from the other stations' MOS ("between": blend + the distance-weighted MOS correction,
                    the station's own MOS left out), as the live method does for hourly values.
  shift             the official high / low plus the combined forecast's hourly change at the 3-hourly step where the official hourly
                    forecast is warmest (coldest) in the period: what the site would get by carrying its hourly correction over.
  hourly max        the warmest (coldest) 3-hourly value of the combined forecast in the period, used directly: shows how much the
                    3-hourly steps and the averaging miss the extremes.
The hourly-based methods need 3-hourly steps inside the period (leads 15 to 72 h), so some periods have none; every comparison uses the rows
where both methods exist. Differences: median and 95% interval from resampling the dates (2,000 resamples).

    python3 hilo2.py        (needs the hilo_, day_, dayndfd_, mos_ files and the mos_raw cache)
Writes results/hilo2_C.json.
"""
import os, io, csv, gzip, json, datetime as dt
import numpy as np
import fetch_temps as FT
import hilo as HL
import dayahead as DA

OUT = FT.OUT
RES = HL.RES
LL = DA.LL
SIG, K = 50, 0.25
QC = 20.0


def mav_xn(Ts, st):
    """MAV maximum / minimum per issue: {T: {'mx': 3 x stations, 'mn': ...}} for the periods of hilo.windows"""
    want = {}
    for T in Ts:
        R = T - dt.timedelta(hours=9)
        for kind in HL.KINDS:
            for j, s in enumerate(HL.windows(T, kind)):
                want.setdefault((R, s + dt.timedelta(hours=12)), []).append((T, kind, j))
    out = {T: {k: np.full((3, len(st)), np.nan, np.float32) for k in HL.KINDS} for T in Ts}
    for i, s in enumerate(st):
        fn = f'{OUT}/mos_raw/K{s["id"]}_GFS.csv.gz'
        if not os.path.exists(fn):
            continue
        for r in csv.DictReader(io.StringIO(gzip.decompress(open(fn, 'rb').read()).decode())):
            x = r.get('n_x', '')
            if not x or float(x) >= 900:
                continue
            key = (dt.datetime.strptime(r['runtime'], '%Y-%m-%d %H:%M:%S'), dt.datetime.strptime(r['ftime'], '%Y-%m-%d %H:%M:%S'))
            for T, kind, j in want.get(key, ()):
                out[T][kind][j, i] = float(x)
    return out


def main():
    st = json.load(open(f'{OUT}/stations.json')); HL.NST = DA.NST = len(st)
    HL.LAT, HL.LON = np.array([s['lat'] for s in st]), np.array([s['lon'] for s in st])
    G = HL.gauss(SIG)                                    # diagonal 0: the station's own MOS left out
    Gown = G.copy(); np.fill_diagonal(Gown, 1.0)
    days = FT.dates('C')
    Ts = [dt.datetime(d.year, d.month, d.day, h) for d in days for h in FT.ISSUES]
    X = mav_xn(Ts, st)
    print('MAV max/min read', flush=True)
    acc = {}                                             # (date, method, kind, j) -> [abs err method, abs err official, n, signed err method]
    for T in Ts:
        f = HL.load(T)
        fa, fb, fc = (f'{OUT}/{p}_{T:%Y%m%d%H}.npz' for p in ('day', 'dayndfd', 'mos'))
        if f is None or not all(os.path.exists(p) for p in (fa, fb, fc)):
            print('skip', T, flush=True); continue
        nb3, of3, mv3 = np.load(fa)['nbm_temp'], np.load(fb)['ndfd_temp'], np.load(fc)['mav_temp']
        has3 = np.isfinite(nb3) & np.isfinite(of3) & np.isfinite(mv3)
        d3 = np.where(has3, (nb3 + of3 + mv3) / 3 - (nb3 + of3) / 2, 0.0)
        h3 = has3.astype(float)
        ours3 = {'own': (nb3 + of3) / 2 + (d3 @ Gown.T) / (h3 @ Gown.T + K),
                 'between': (nb3 + of3) / 2 + (d3 @ G.T) / (h3 @ G.T + K)}
        valid = [T + dt.timedelta(hours=L) for L in LL]
        for kind in HL.KINDS:
            nbm, off = f[kind]
            mx = X[T][kind]
            pick = np.nanargmax if kind == 'mx' else np.nanargmin
            ext = np.nanmax if kind == 'mx' else np.nanmin
            for j, s in enumerate(HL.windows(T, kind)):
                o = HL.obs(kind, s)
                ok = np.isfinite(o) & np.isfinite(nbm[j]) & np.isfinite(off[j]) & (np.abs(o - nbm[j]) <= QC)
                blend = (nbm[j] + off[j]) / 2
                hasm = np.isfinite(mx[j]) & np.isfinite(blend)
                dm = np.where(hasm, (nbm[j] + off[j] + mx[j]) / 3 - blend, 0.0)  # 0 where any member is missing
                m = {'nbm': nbm[j], 'blend': blend,
                     'mean3 own': blend + (Gown @ dm) / (Gown @ hasm.astype(float) + K),
                     'mean3 between': blend + (G @ dm) / (G @ hasm.astype(float) + K),
                     'mean3 at MOS stations': np.where(hasm, blend + dm, np.nan)}
                ii = [i for i, v in enumerate(valid) if s <= v <= s + dt.timedelta(hours=12)]
                if ii:
                    O = of3[ii]
                    okc = np.isfinite(O).all(0)
                    k = pick(np.where(np.isfinite(O), O, -1e9 if kind == 'mx' else 1e9), axis=0)
                    for w in ('own', 'between'):
                        U = ours3[w][ii]
                        m[f'shift {w}'] = np.where(okc, off[j] + U[k, np.arange(U.shape[1])] - O[k, np.arange(O.shape[1])], np.nan)
                        m[f'hourly max {w}'] = np.where(okc, ext(U, axis=0), np.nan)
                    m['official hourly max'] = np.where(okc, ext(O, axis=0), np.nan)
                for nm, x in m.items():
                    r = ok & np.isfinite(x)
                    a = acc.setdefault((T.date(), nm, kind, j), [0.0, 0.0, 0, 0.0])
                    a[0] += float(np.abs(o[r] - x[r]).sum()); a[1] += float(np.abs(o[r] - off[j][r]).sum()); a[2] += int(r.sum())
                    a[3] += float((x[r] - o[r]).sum())
                a = acc.setdefault((T.date(), 'official', kind, j), [0.0, 0.0, 0, 0.0])
                a[0] += float(np.abs(o[ok] - off[j][ok]).sum()); a[1] = a[0]; a[2] += int(ok.sum()); a[3] += float((off[j][ok] - o[ok]).sum())
        print(T, flush=True)
    names = sorted({k[1] for k in acc})
    rng = np.random.default_rng(0)
    res = {'settings': {'sigma_km': SIG, 'k': K}, 'C': {}}
    for kind in HL.KINDS:
        res['C'][kind] = {}
        for j in range(3):
            r = {}
            for nm in names:
                a = np.array([acc.get((d, nm, kind, j), [0, 0, 0, 0]) for d in days], float)
                n = a[:, 2].sum()
                if not n:
                    continue
                bs = [((a[i, 0].sum() - a[i, 1].sum()) / a[i, 2].sum()) for i in (rng.integers(0, len(days), len(days)) for _ in range(2000))]
                r[nm] = {'mae': round(a[:, 0].sum() / n, 3), 'official same rows': round(a[:, 1].sum() / n, 3),
                         'bias': round(a[:, 3].sum() / n, 3), 'rows': int(n),
                         'minus official': [round(float(x), 3) for x in np.percentile(bs, [50, 2.5, 97.5])]}
            res['C'][kind][f'day {j + 1}'] = r
            print(kind, j + 1, json.dumps(r), flush=True)
    json.dump(res, open(f'{RES}/hilo2_C.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
