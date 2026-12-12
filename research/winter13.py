"""Days 1 to 3 in early winter: the live method on December 2026 (RESEARCH.md section 13h).

Sets A to C hold no winter dates for days 1 to 3 (NBM version 5 began in late April 2026, and set C ends in November). The live method has no
setting fitted on December, so every December issue whose 78 hours are already observed is an independent test. This runs the live code itself:
pipeline/days13.py for each issue (03, 09, 15, 21 UTC of December 1 to 8, 2026), then pipeline/score13.py against hourly station reports and
the METAR 6-hour maximum and minimum.

Observations: hourly temperature, dew point and wind speed from the Iowa Environmental Mesonet's ASOS archive (routine reports, the one nearest
each hour within 15 minutes; as fetch_temps.py), written as hourly tables in the layout score13.py reads (archive/YYYY/mm/dd/HH.npz, obs_*).
The site's own hourly archive starts on 2026-12-05, so the research observations are used throughout.

    python3 winter13.py obs        hourly observations, December 1 00 UTC to 12 06 UTC
    python3 winter13.py tables     pipeline/days13.py for each issue (keeps the station tables only)
    python3 winter13.py score      pipeline/score13.py, all 8 issue days
Work files in $WW_DATA/winter13/; writes results/winter13.json.
"""
import os, io, csv, sys, json, glob, shutil, subprocess, datetime as dt
import numpy as np
import fetch_temps as FT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W = os.path.join(FT.DATA, 'winter13')
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
DAYS = [dt.datetime(2026, 12, d) for d in range(1, 9)]
OBS0, OBS1 = dt.datetime(2026, 12, 1), dt.datetime(2026, 12, 12, 6)


def obs():
    st = json.load(open(f'{FT.OUT}/stations.json')); idx = {s['id']: i for i, s in enumerate(st)}
    hours = int((OBS1 - OBS0).total_seconds() // 3600) + 1
    V = {v: np.full((hours, len(st)), np.nan, np.float32) for v in ('temp', 'dpt', 'wind')}
    best = np.full((hours, len(st)), 99.0, np.float32)
    for s in FT.STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        b = OBS1 + dt.timedelta(hours=1)
        txt = FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&data=tmpf&data=dwpf&data=sknt&year1=2026&month1=11&day1=30&hour1=23'
                      f'&year2={b.year}&month2={b.month}&day2={b.day}&hour2={b.hour}&tz=Etc/UTC&format=onlycomma&report_type=3&missing=empty',
                      timeout=600).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
            h = round((t - OBS0).total_seconds() / 3600); off = abs((t - OBS0).total_seconds() / 60 - 60 * h)
            i = idx.get(r['station'])
            if i is None or not 0 <= h < hours or off > 15 or off >= best[h, i] or not r.get('tmpf'):
                continue
            best[h, i] = off
            for v, c, lo, hi in (('temp', 'tmpf', -60, 130), ('dpt', 'dwpf', -80, 100), ('wind', 'sknt', 0, 150)):
                x = float(r[c]) if r.get(c) else np.nan
                V[v][h, i] = x if lo <= x <= hi else np.nan
        print('obs', s, flush=True)
    for h in range(hours):
        t = OBS0 + dt.timedelta(hours=h)
        d = os.path.join(W, 'archive', f'{t:%Y/%m/%d}'); os.makedirs(d, exist_ok=True)
        np.savez_compressed(os.path.join(d, f'{t:%H}.npz'), issue=t.strftime('%Y%m%d%H'), **{f'obs_{v}': V[v][h] for v in V})
    print('DONE obs', {v: int(np.isfinite(x).sum()) for v, x in V.items()}, flush=True)


def tables():
    os.makedirs(os.path.join(W, 'archive', 'days'), exist_ok=True)
    for day in DAYS:
        for hr in FT.ISSUES:
            T = day + dt.timedelta(hours=hr)
            dst = os.path.join(W, 'archive', 'days', f'{T:%Y%m%d%H}.npz')
            if os.path.exists(dst):
                continue
            tmp = os.path.join(W, 'tmp'); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
            r = subprocess.run([sys.executable, os.path.join(ROOT, 'pipeline', 'days13.py'), tmp, '--config', os.path.join(ROOT, 'pipeline', 'days13.json'),
                                '--stations', f'{FT.OUT}/stations.json', '--at', f'{T:%Y%m%d%H}'], env={**os.environ, 'RUNNER_TEMP': tmp},
                               capture_output=True, text=True)
            ok = os.path.exists(os.path.join(tmp, 'archive', 'days', f'{T:%Y%m%d%H}.npz'))
            if ok:
                shutil.move(os.path.join(tmp, 'archive', 'days', f'{T:%Y%m%d%H}.npz'), dst)
            print(T, 'ok' if ok else 'FAIL ' + r.stdout[-300:] + r.stderr[-300:], flush=True)
            shutil.rmtree(tmp, ignore_errors=True)
    print('DONE tables', flush=True)


def score():
    out = os.path.join(W, 'out'); shutil.rmtree(out, ignore_errors=True)
    subprocess.run([sys.executable, os.path.join(ROOT, 'pipeline', 'score13.py'), os.path.join(W, 'archive'), out, '--last', str(len(DAYS)),
                    '--window', '30', '--maxmin', os.path.join(W, 'maxmin'), '--stations', f'{FT.OUT}/stations.json'], check=True)
    s = json.load(open(os.path.join(out, 'scores', 'days', 'summary.json')))
    json.dump(s, open(f'{RES}/winter13.json', 'w'), indent=1)


if __name__ == '__main__':
    {'obs': obs, 'tables': tables, 'score': score}[sys.argv[1]]()
