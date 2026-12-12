#!/usr/bin/env python3
"""Score the published day 1 to 3 forecast against the station reports that followed (daily; docs/DESIGN.md, "Days 1 to 3").

    python pipeline/score13.py ARCHIVE_DIR OUT_DIR [--last 2] [--window 30] [--md FILE] [--maxmin DIR --stations FILE]

ARCHIVE_DIR holds the station tables of days13.py (archive/days/YYYYmmddHH.npz: for issue T and leads 12 to 78 hours, the NBM, the official
forecast and the published values at every station) and the hourly tables of hourly.py (archive/YYYY/mm/dd/HH.npz), whose obs_* are the
observations at each hour. The forecast for T+L is compared with the observation at T+L. Rows: the observation, the NBM, the official forecast
and the method's value exist, and the observation is within 20 deg F or kt of the NBM (the research's quality control, RESEARCH.md section 13).

Methods scored, each against the official forecast and the NBM:
    published        the value shown at the station's grid point (official / 2 + the file's value; the adjusted wind)
    between          temperature and dew point with the station's own MOS left out of the correction: what a place without MOS gets,
                     the fair figure for places between stations (the published value at a MOS station includes its own MOS)
Day 1: leads 12 to 24 hours; day 2: 27 to 48; day 3: 51 to 78 (as issued; RESEARCH.md scored day 3 to 63 hours).

Highs and lows (with --maxmin and --stations): the 6 periods of each issue (the first three maxima, 12 to 00 UTC, and minima, 00 to 12 UTC,
from T) against the observed maximum and minimum from the METAR 6-hour groups (pipeline/maxmin.py, RESEARCH.md 13c and 13g). The observations
of each date are kept in DIR/YYYYmmdd.npz (R2: archive/maxmin/); a missing date is fetched once all its reports are in. Same methods, the
same quality control (within 20 deg F of the NBM).

Writes, laid out as the keys in the R2 bucket:
    scores/days/daily/YYYYmmdd.json  for the newest --last issue days (UTC) whose 78 hours ahead are all in the archive: per variable, method and
                                     lead, rows and sums of absolute error and of error (forecast minus observation)
    scores/days/summary.json         the last --window days of OUT_DIR/scores/days/daily (copy the stored ones there first): per variable and day,
                                     MAE of each method, the changes and their 95% intervals over days (bootstrap of whole days), and the bias
With --md, a Markdown table of the summary (for the workflow's job summary).
"""
import os, sys, glob, json, argparse, datetime as dt
import numpy as np

VARS = ('temp', 'dpt', 'wind')
LEADS = list(range(12, 79, 3))
DAYS = {'day 1': [L for L in LEADS if L <= 24], 'day 2': [L for L in LEADS if 24 < L <= 48], 'day 3': [L for L in LEADS if L > 48]}
METHODS = ('official', 'nbm', 'published', 'between')
QC = 20.0
NBOOT = 2000
UNITS = {'temp': 'deg F', 'dpt': 'deg F', 'wind': 'kt'}
NAMES = {'temp': 'Temperature', 'dpt': 'Dew point', 'wind': 'Wind'}
KINDS = {'mx': 'High', 'mn': 'Low'}


def load(archive):
    obs, issues = {}, {}
    for f in glob.glob(os.path.join(archive, '**', '*.npz'), recursive=True):
        if os.path.basename(os.path.dirname(f)) == 'maxmin':
            continue
        z = np.load(f)
        T = dt.datetime.strptime(str(z['issue']), '%Y%m%d%H')
        if os.path.basename(os.path.dirname(f)) == 'days':
            issues[T] = {k: z[k] for k in z.files}
        else:
            obs[T] = {v: z[f'obs_{v}'] for v in VARS}
    return obs, issues


def score_day(obs, issues, day):
    """sums for the issues of one UTC day, or None if there is none"""
    out = {v: {m: {k: [0.0] * len(LEADS) for k in ('n', 'sae', 'se')} for m in METHODS} for v in VARS}
    n_iss = 0
    for h in range(24):
        T = day + dt.timedelta(hours=h); z = issues.get(T)
        if z is None:
            continue
        n_iss += 1
        for i, L in enumerate(LEADS):
            o_all = obs.get(T + dt.timedelta(hours=L))
            if o_all is None or L not in list(z['leads']):
                continue
            k = list(z['leads']).index(L)
            for v in VARS:
                o, nb, of = o_all[v], z[f'nbm_{v}'][k], z[f'official_{v}'][k]
                F = {'official': of, 'nbm': nb, 'published': z[f'pub_{v}'][k],
                     'between': z[f'loo_{v}'][k] if f'loo_{v}' in z else z[f'pub_{v}'][k]}
                base = np.isfinite(o) & np.isfinite(nb) & np.isfinite(of) & (np.abs(o - nb) <= QC) & np.all([np.isfinite(x) for x in F.values()], 0)
                if not base.any():
                    continue
                for m, x in F.items():
                    e = (x - o)[base]; s = out[v][m]
                    s['n'][i] += int(base.sum()); s['sae'][i] += float(np.abs(e).sum()); s['se'][i] += float(e.sum())
    if not n_iss:
        return None
    for v in VARS:
        for m in METHODS:
            for k in out[v][m]:
                out[v][m][k] = [int(x) if k == 'n' else round(x, 2) for x in out[v][m][k]]
    return {'day': day.strftime('%Y-%m-%d'), 'issues': n_iss, 'leads': LEADS, 'vars': out}


def maxmin_obs(X, cache, stations):
    """(mx, mn) observed on UTC date X, from the cache or fetched (and cached); None if not all reports can be in yet"""
    f = os.path.join(cache, f'{X:%Y%m%d}.npz')
    if os.path.exists(f):
        z = np.load(f); return z['mx'], z['mn']
    if dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) < X + dt.timedelta(hours=25, minutes=30):
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import maxmin
    try:
        mx, mn = maxmin.fetch(X, stations)
    except Exception as e:
        print('maximum and minimum not fetched for', X.date(), str(e)[-100:], flush=True); return None
    os.makedirs(cache, exist_ok=True)
    np.savez_compressed(f, mx=mx, mn=mn)
    print('maximum and minimum fetched for', X.date(), 'stations', int(np.isfinite(mx).sum()), int(np.isfinite(mn).sum()), flush=True)
    return mx, mn


def score_hilo(issues, day, cache, stations):
    """highs and lows of the issues of one UTC day: per kind and method, rows and sums by day 1 to 3; None without tables"""
    out = {k: {m: {x: [0.0] * 3 for x in ('n', 'sae', 'se')} for m in METHODS} for k in KINDS}
    got = False
    for h in range(24):
        T = day + dt.timedelta(hours=h); z = issues.get(T)
        if z is None or 'hilo_start' not in z:
            continue
        got = True
        n_kind = {k: 0 for k in KINDS}
        for p, lab in enumerate(z['hilo_start']):
            kind, s = str(lab).split(); s = dt.datetime.strptime(s, '%Y%m%d%H')
            j = n_kind[kind]; n_kind[kind] += 1
            o = maxmin_obs(s.replace(hour=0), cache, stations)
            if o is None:
                continue
            o = o[0] if kind == 'mx' else o[1]
            nb, of = z['nbm_hilo'][p], z['official_hilo'][p]
            F = {'official': of, 'nbm': nb, 'published': z['pub_hilo'][p], 'between': z['loo_hilo'][p]}
            base = np.isfinite(o) & np.isfinite(nb) & np.isfinite(of) & (np.abs(o - nb) <= QC) & np.all([np.isfinite(x) for x in F.values()], 0)
            for m, x in F.items():
                e = (x - o)[base]; r = out[kind][m]
                r['n'][j] += int(base.sum()); r['sae'][j] += float(np.abs(e).sum()); r['se'][j] += float(e.sum())
    if not got:
        return None
    for k in KINDS:
        for m in METHODS:
            for x in out[k][m]:
                out[k][m][x] = [int(v) if x == 'n' else round(v, 2) for v in out[k][m][x]]
    return out


def change(a, b, cnt, rng):
    k = len(cnt)
    idx = rng.integers(0, k, (NBOOT, k)); d = (a[idx].sum(1) - b[idx].sum(1)) / cnt[idx].sum(1)
    return round(float((a.sum() - b.sum()) / cnt.sum()), 3), [round(float(np.percentile(d, 2.5)), 3), round(float(np.percentile(d, 97.5)), 3)]


def summary(days):
    rng = np.random.default_rng(0)
    out = {'days': [d['day'] for d in days], 'issues': sum(d['issues'] for d in days), 'vars': {}}
    for v in VARS:
        r = {'units': UNITS[v]}
        for g, Ls in DAYS.items():
            cols = [LEADS.index(L) for L in Ls]
            n = np.array([np.array(d['vars'][v]['official']['n'])[cols].sum() for d in days], float)
            sae = {m: np.array([np.array(d['vars'][v][m]['sae'])[cols].sum() for d in days]) for m in METHODS}
            se = {m: np.array([np.array(d['vars'][v][m]['se'])[cols].sum() for d in days]) for m in METHODS}
            ok = n > 0
            if not ok.any():
                continue
            x = {'rows': int(n.sum()), 'mae': {m: round(float(sae[m][ok].sum() / n[ok].sum()), 3) for m in METHODS},
                 'bias': {m: round(float(se[m][ok].sum() / n[ok].sum()), 3) for m in METHODS}}
            for a, b in (('published', 'official'), ('published', 'nbm'), ('between', 'official'), ('between', 'nbm')):
                if v == 'wind' and a == 'between':
                    continue
                c, iv = change(sae[a][ok], sae[b][ok], n[ok], rng)
                x[f'{a} - {b}'] = {'change': c, 'interval95': iv}
            r[g] = x
        out['vars'][v] = r
    hd = [d for d in days if d.get('hilo')]
    if hd:
        out['hilo'] = {'days': [d['day'] for d in hd]}
        for k in KINDS:
            r = {'units': 'deg F'}
            for j, g in enumerate(DAYS):
                n = np.array([d['hilo'][k]['official']['n'][j] for d in hd], float)
                sae = {m: np.array([d['hilo'][k][m]['sae'][j] for d in hd]) for m in METHODS}
                se = {m: np.array([d['hilo'][k][m]['se'][j] for d in hd]) for m in METHODS}
                ok = n > 0
                if not ok.any():
                    continue
                x = {'rows': int(n.sum()), 'mae': {m: round(float(sae[m][ok].sum() / n[ok].sum()), 3) for m in METHODS},
                     'bias': {m: round(float(se[m][ok].sum() / n[ok].sum()), 3) for m in METHODS}}
                for a, b in (('published', 'official'), ('published', 'nbm'), ('between', 'official'), ('between', 'nbm')):
                    c, iv = change(sae[a][ok], sae[b][ok], n[ok], rng)
                    x[f'{a} - {b}'] = {'change': c, 'interval95': iv}
                r[g] = x
            out['hilo'][k] = r
    return out


def markdown(s):
    L = [f"Day 1 to 3 forecast against station reports, issue days {s['days'][0]} to {s['days'][-1]} ({len(s['days'])} days, {s['issues']} issues). "
         'MAE of the official forecast / the NBM / ours (between stations: the station\'s own MOS left out; wind: as published), and ours minus '
         'the official forecast with its 95% interval over days (negative: ours is better).', '',
         '| | ' + ' | '.join(DAYS) + ' |', '|---|' + '---|' * len(DAYS)]
    for v, r in s['vars'].items():
        m = 'published' if v == 'wind' else 'between'
        cells = []
        for g in DAYS:
            x = r.get(g)
            if not x:
                cells.append(''); continue
            c = x[f'{m} - official']
            cells.append(f"{x['mae']['official']:.2f} / {x['mae']['nbm']:.2f} / {x['mae'][m]:.2f}, {c['change']:+.2f} [{c['interval95'][0]:+.2f}, {c['interval95'][1]:+.2f}]")
        L.append(f"| {NAMES[v]} ({r['units']}) | " + ' | '.join(cells) + ' |')
    for k, nm in KINDS.items():
        r = s.get('hilo', {}).get(k)
        if not r:
            continue
        cells = []
        for g in DAYS:
            x = r.get(g)
            if not x:
                cells.append(''); continue
            c = x['between - official']
            cells.append(f"{x['mae']['official']:.2f} / {x['mae']['nbm']:.2f} / {x['mae']['between']:.2f}, {c['change']:+.2f} [{c['interval95'][0]:+.2f}, {c['interval95'][1]:+.2f}]")
        L.append(f"| {nm} (deg F, {len(s['hilo']['days'])} days) | " + ' | '.join(cells) + ' |')
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('archive'); ap.add_argument('out'); ap.add_argument('--last', type=int, default=2); ap.add_argument('--window', type=int, default=30); ap.add_argument('--md')
    ap.add_argument('--maxmin'); ap.add_argument('--stations')
    a = ap.parse_args()
    stations = json.load(open(a.stations)) if a.stations else None
    obs, issues = load(a.archive)
    dd = os.path.join(a.out, 'scores', 'days', 'daily'); os.makedirs(dd, exist_ok=True)
    if obs and issues:
        day = (max(obs) - dt.timedelta(hours=21 + 78)).replace(hour=0)   # the newest day whose last issue (21 UTC) has all 78 hours observed
        for k in range(a.last):
            d = day - dt.timedelta(days=k)
            r = score_day(obs, issues, d)
            if r and a.maxmin and stations:
                r['hilo'] = score_hilo(issues, d, a.maxmin, stations)
            if r:
                json.dump(r, open(os.path.join(dd, f'{d:%Y%m%d}.json'), 'w'), separators=(',', ':'))
                print('scored', r['day'], r['issues'], 'issues', flush=True)
            else:
                print('nothing to score for', d.date(), '(no day 1 to 3 tables in the archive)', flush=True)
    files = sorted(glob.glob(os.path.join(dd, '*.json')))[-a.window:]
    if not files:
        print('no scored days yet'); return
    s = summary([json.load(open(f)) for f in files])
    json.dump(s, open(os.path.join(a.out, 'scores', 'days', 'summary.json'), 'w'), indent=1)
    md = markdown(s); print(md)
    if a.md:
        open(a.md, 'a').write(md)


if __name__ == '__main__':
    main()
