"""Are the cold lows of 13h real, or an artifact of the observed period? (RESEARCH.md section 13h)

The observed low of 13c, 13g and 13h is the smaller of the METAR 6-hour minima reported at 06 and 12 UTC: exactly 00 to 12 UTC. In winter the
coldest hour is near sunrise, after 12 UTC in most of the country (07:00 local standard time is 12 UTC in the East and 15 UTC in the West),
while the official low is meant for the night as a whole (about 7 pm to 8 am local time). Here the same December forecasts (13h: 32 issues of
December 1 to 8, 2026) are compared with
    00-12 UTC          the observed low as scored (6-hour groups)
    to 08 LST          the same, extended with the hourly reports from 12 UTC to 08:00 local standard time: the smaller of the two
and the same for highs as a control (12-00 UTC groups, extended with hourly reports to 19:00 local standard time, which matters little).
Local standard time from the longitude (offset = round(longitude / 15) hours). By time zone, all three days pooled: bias (forecast minus
observed) and MAE of the official forecast, the NBM and ours (the value for places between stations), on the rows where all exist and the
observation is within 20 deg F of the NBM.

    python3 lowcheck.py          (needs the files of winter13.py)
Writes results/lowcheck.json.
"""
import os, glob, json, datetime as dt
import numpy as np
import fetch_temps as FT

W = os.path.join(FT.DATA, 'winter13')
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
ZONES = {-5: 'Eastern', -6: 'Central', -7: 'Mountain', -8: 'Pacific'}


def main():
    st = json.load(open(f'{FT.OUT}/stations.json'))
    lon = np.array([s['lon'] for s in st]); off = np.clip(np.round(lon / 15), -8, -5).astype(int)
    hourly = {}
    for f in glob.glob(os.path.join(W, 'archive', '2026', '*', '*', '*.npz')):
        z = np.load(f); hourly[dt.datetime.strptime(str(z['issue']), '%Y%m%d%H')] = z['obs_temp']
    nan = np.full(len(st), np.nan, np.float32)

    def hourly_min(a, hours, fn):
        """per station: fn of the hourly reports from a to a + hours[station] hours (inclusive)"""
        out = np.full(len(st), np.nan, np.float32)
        for h in range(int(hours.max()) + 1):
            x = hourly.get(a + dt.timedelta(hours=h), nan)
            x = np.where(h <= hours, x, np.nan)
            out = np.where(np.isnan(out), x, np.where(np.isnan(x), out, fn(out, x)))
        return out

    obs = {}
    for f in glob.glob(os.path.join(W, 'maxmin', '*.npz')):
        X = dt.datetime.strptime(os.path.basename(f)[:8], '%Y%m%d'); z = np.load(f)
        lo_ext = hourly_min(X + dt.timedelta(hours=12), (8 - off) - 12, np.fmin)        # 12 UTC to 08:00 LST
        hi_ext = hourly_min(X + dt.timedelta(hours=24), (19 - off) - 24, np.fmax)       # 00 UTC to 19:00 LST
        lo = z['mn']; hi = z['mx']
        obs[X] = {'mn': {'00-12 UTC': lo, 'to 08 LST': np.where(np.isfinite(lo_ext), np.fmin(lo, lo_ext), np.nan)},
                  'mx': {'12-00 UTC': hi, 'to 19 LST': np.where(np.isfinite(hi_ext), np.fmax(hi, hi_ext), np.nan)}}
    acc = {}
    for f in sorted(glob.glob(os.path.join(W, 'archive', 'days', '*.npz'))):
        z = np.load(f)
        for p, lab in enumerate(z['hilo_start']):
            kind, s = str(lab).split(); X = dt.datetime.strptime(s, '%Y%m%d%H').replace(hour=0)
            if X not in obs:
                continue
            F = {'official': z['official_hilo'][p], 'nbm': z['nbm_hilo'][p], 'ours': z['loo_hilo'][p]}
            O = obs[X][kind]
            ok = np.all([np.isfinite(x) for x in list(F.values()) + list(O.values())], 0)
            ok &= np.all([np.abs(o - F['nbm']) <= 20 for o in O.values()], 0)
            for zo, zn in ZONES.items():
                r = ok & (off == zo)
                for on, o in O.items():
                    for m, x in F.items():
                        a = acc.setdefault((kind, zn, on, m), [0.0, 0.0, 0])
                        e = (x - o)[r]; a[0] += float(e.sum()); a[1] += float(np.abs(e).sum()); a[2] += int(r.sum())
    res = {}
    for (kind, zn, on, m), (se, sae, n) in sorted(acc.items()):
        res.setdefault(kind, {}).setdefault(zn, {}).setdefault(on, {})[m] = {'bias': round(se / n, 2), 'mae': round(sae / n, 2), 'rows': n}
    json.dump(res, open(f'{RES}/lowcheck.json', 'w'), indent=1)
    for kind in res:
        for zn in ZONES.values():
            for on, r in res[kind][zn].items():
                print(kind, zn.ljust(8), on.ljust(10), '  '.join(f"{m} {x['bias']:+.2f} ({x['mae']:.2f})" for m, x in r.items()), r['ours']['rows'])


if __name__ == '__main__':
    main()
