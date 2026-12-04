"""Convert research data into the hourly archive format of pipeline/hourly.py, so pipeline/train.py can train the starting model before the live
archive has enough days.

    python3 to_archive.py devC OUT_DIR

Writes OUT_DIR/archive/YYYY/mm/dd/HH.npz: for every hour of the given dates and the 12 hours after, the observations (temperature, dew point,
wind; fetch_temps.py and fetch_vars.py), and at the research issue times (03, 09, 15, 21 UTC) also the NBM and HRRR at the stations for T to
T+12h and the HRRR cloud cover (fetch_temps.py, fetch_vars.py, fetch_snow.py).
"""
import sys, os, datetime as dt
import numpy as np
import fetch_temps as FT, tempcorr as TC, tempstack as S

which, out = sys.argv[1], sys.argv[2]
TC.load_common()
n = len(TC.ST)
empty = np.zeros((0,), np.float32)
hours = sorted({dt.datetime(d.year, d.month, d.day) + dt.timedelta(hours=h) for d in FT.dates(which) for h in range(0, 24 + 13)})
issues = {dt.datetime(d.year, d.month, d.day, h) for d in FT.dates(which) for h in FT.ISSUES}
for t in hours:
    o = {'temp': TC.obs_at(t)}
    for v in ('dpt', 'wind'):
        S.VAR = v; o[v] = S.var_obs(t)
    if any(x is None for x in o.values()):
        continue
    rec = {f'obs_{v}': np.asarray(o[v], np.float32) for v in o}
    if t in issues and os.path.exists(f'{FT.OUT}/{t:%Y%m%d%H}.npz') and os.path.exists(f'{FT.OUT}/vars_{t:%Y%m%d%H}.npz') \
            and os.path.exists(f'{FT.OUT}/snow_{t:%Y%m%d%H}.npz'):
        a, b, s = np.load(f'{FT.OUT}/{t:%Y%m%d%H}.npz'), np.load(f'{FT.OUT}/vars_{t:%Y%m%d%H}.npz'), np.load(f'{FT.OUT}/snow_{t:%Y%m%d%H}.npz')
        rec.update(nbm_temp=a['nbm'], hrrr_temp=a['hrrr'], nbm_dpt=b['nbm_dpt'], hrrr_dpt=b['hrrr_dpt'], nbm_wind=b['nbm_wind'],
                   hrrr_wind=b['hrrr_wind'], tcdc=s['tcdc'])
    else:
        rec.update({f'{m}_{v}': empty for m in ('nbm', 'hrrr') for v in ('temp', 'dpt', 'wind')}, tcdc=empty)
    fn = os.path.join(out, f'archive/{t:%Y/%m/%d/%H}.npz')
    os.makedirs(os.path.dirname(fn), exist_ok=True)
    np.savez_compressed(fn, issue=t.strftime('%Y%m%d%H'), **rec)
print('done', len(hours))
