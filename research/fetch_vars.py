"""Data for the dew point, wind and gust test (RESEARCH.md section 8). Same stations, dates and issue times as section 5 (fetch_temps.py).

Observations (IEM, routine METARs, the report nearest each whole hour within 15 minutes): dew point (deg F), wind speed (kt, the 2-minute
mean the METAR reports) and gust (kt; METARs report a gust only when it exceeds the mean wind clearly, so a missing gust with a reported wind
is stored as NaN here and the scoring uses the mean wind in its place, as is usual in gust verification).
Quality control: dew point -60 to 90 deg F and not above the temperature by more than 1 deg F; wind 0 to 100 kt; gust 0 to 150 kt and not
below the wind. (The 1-minute spike rule in CLAUDE.md is for 1-minute data; hourly METARs are already 2-minute means.)
Models, at the grid point nearest each station, T to T+12h:
  NBM, run started at T-2h: DPT 2 m, WIND 10 m, GUST 10 m
  HRRR, run started at T-1h: DPT 2 m, wind speed from UGRD and VGRD 10 m, GUST at the surface

    python3 fetch_vars.py obs | models dev|A
Writes $WW_DATA/temps/obsv_YYYYMM.npz (WW_YEAR, default 2025) and vars_YYYYmmddHH.npz.
"""
import sys, os, io, csv, json, datetime as dt, multiprocessing as mp
import numpy as np
import fetch_temps as FT

OUT = FT.OUT
KT = 1.943844
K2F = lambda a: (np.asarray(a, np.float32) - 273.15) * 1.8 + 32


def obs_month(m):
    st = json.load(open(f'{OUT}/stations.json')); idx = {s['id']: i for i, s in enumerate(st)}
    t0 = dt.datetime(FT.YEAR, m, 8)
    n = 17 * 24
    A = {k: np.full((n, len(st)), np.nan, np.float32) for k in ('dwpf', 'sknt', 'gust')}
    best = np.full((n, len(st)), 99.0, np.float32)
    for s in FT.STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        txt = FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&data=tmpf&data=dwpf&data=sknt&data=gust&year1={FT.YEAR}&month1={m}&day1={FT.DAYS[0]}'
                      f'&year2={FT.YEAR}&month2={m}&day2={FT.DAYS[1]}&tz=Etc/UTC&format=onlycomma&report_type=3&missing=empty').decode()
        for r in csv.DictReader(io.StringIO(txt)):
            if not (r.get('dwpf') or r.get('sknt')):
                continue
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
            h = round((t - t0).total_seconds() / 3600)
            off = abs((t - t0).total_seconds() / 60 - 60 * h)
            j = idx[r['station']]
            if not (0 <= h < n and off <= 15 and off < best[h, j]):
                continue
            best[h, j] = off
            tf = float(r['tmpf']) if r.get('tmpf') else np.nan
            dp = float(r['dwpf']) if r.get('dwpf') else np.nan
            ws = float(r['sknt']) if r.get('sknt') else np.nan
            gs = float(r['gust']) if r.get('gust') else np.nan
            A['dwpf'][h, j] = dp if -60 <= dp <= 90 and not dp > tf + 1 else np.nan
            A['sknt'][h, j] = ws if 0 <= ws <= 100 else np.nan
            A['gust'][h, j] = gs if 0 <= gs <= 150 and not gs < ws else np.nan
    np.savez_compressed(f'{OUT}/obsv_{FT.YEAR}{m:02d}.npz', t0=str(t0), **A)
    return m, {k: int(np.isfinite(v).sum()) for k, v in A.items()}


def issue_job(args):
    day, hr = args
    T = dt.datetime(day.year, day.month, day.day, hr)
    fn = f'{OUT}/vars_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return 'cached'
    try:
        hi, ni = T - dt.timedelta(hours=FT.HLAG), T - dt.timedelta(hours=FT.NLAG)
        o = {k: [] for k in ('nbm_dpt', 'nbm_wind', 'nbm_gust', 'hrrr_dpt', 'hrrr_wind', 'hrrr_gust')}
        for L in FT.LEADS:
            g = FT.field(f'{FT.HRRR}/hrrr.{hi:%Y%m%d}/conus/hrrr.t{hi:%H}z.wrfsfcf{FT.HLAG + L:02d}.grib2',
                         [':DPT:2 m above ground:', ':UGRD:10 m above ground:', ':VGRD:10 m above ground:', ':GUST:surface:'])
            v = [x.values.ravel()[FT.S_H] for x in g]
            o['hrrr_dpt'].append(K2F(v[0])); o['hrrr_wind'].append(np.hypot(v[1], v[2]) * KT); o['hrrr_gust'].append(v[3] * KT)
            g = FT.field(f'{FT.NBM}/blend.{ni:%Y%m%d}/{ni:%H}/core/blend.t{ni:%H}z.core.f{FT.NLAG + L:03d}.co.grib2',
                         [':DPT:2 m above ground:', ':WIND:10 m above ground:', ':GUST:10 m above ground:'])
            v = [x.values.ravel()[FT.S_N] for x in g]
            o['nbm_dpt'].append(K2F(v[0])); o['nbm_wind'].append(v[1] * KT); o['nbm_gust'].append(v[2] * KT)
        np.savez_compressed(fn, **{k: np.array(a, np.float32) for k, a in o.items()})
        return 'ok'
    except Exception as e:
        return f'FAIL {T} {str(e)[:100]}'


if __name__ == '__main__':
    if sys.argv[1] == 'obs':
        for m in (range(5, 12) if FT.YEAR == 2026 else range(1, 13)):                      # sequential: the IEM archive rate-limits
            if not os.path.exists(f'{OUT}/obsv_{FT.YEAR}{m:02d}.npz'):
                print('obs month', *obs_month(m), flush=True)
        sys.exit()
    st = json.load(open(f'{OUT}/stations.json'))
    lat, lon = [s['lat'] for s in st], [s['lon'] for s in st]
    gh = FT.field(f'{FT.HRRR}/hrrr.20251115/conus/hrrr.t19z.wrfsfcf02.grib2', [':TMP:2 m above ground'])[0]
    gn = FT.field(f'{FT.NBM}/blend.20251115/17/core/blend.t17z.core.f002.co.grib2', [':TMP:2 m above ground:'])[0]
    FT.S_H, FT.S_N = FT.nearest(gh, lat, lon), FT.nearest(gn, lat, lon)
    jobs = [(d, h) for d in FT.dates(sys.argv[2]) for h in FT.ISSUES]
    n = bad = 0
    with mp.Pool(6) as p:
        for s in p.imap_unordered(issue_job, jobs):
            n += 1; bad += s.startswith('FAIL')
            if s.startswith('FAIL') or n % 24 == 0:
                print(n, s, flush=True)
    print('DONE vars', n, 'failed', bad, flush=True)
