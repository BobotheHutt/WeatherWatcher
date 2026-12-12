#!/usr/bin/env python3
"""Score the published hourly correction against the station reports that followed (daily).

    python pipeline/score.py ARCHIVE_DIR OUT_DIR [--last 2] [--window 30] [--md FILE]

ARCHIVE_DIR holds the station tables written by hourly.py (archive/YYYY/mm/dd/HH.npz). Each one carries, for its issue hour T, the published
forecast at every station (corr_*: the value of grid.bin at the station's nearest grid point, T+1h to T+12h), the NBM at the stations and the
observations at T. The forecast for T+L is compared with the observation in the table of hour T+L, for the corrected forecast and for the plain
NBM it started from. Rows: the observation, the NBM and the published value exist, and the observation is within the training quality control
of the NBM (corrlib.QC; the rest are treated as bad readings, as in training).

Read with care: the scores are at the stations whose reports the correction uses, and a station's own error at T is part of the correction
around it. They describe the forecast at a station; between stations the gain is smaller (docs/RESEARCH.md sections 5 to 9: the held-out
"between stations" figures). What the scores show reliably is whether the correction keeps helping as the NBM and the weather change.

Writes, laid out as the keys in the R2 bucket:
    scores/daily/YYYYmmdd.json   for the newest --last issue days (UTC) whose 12 hours ahead are all in the archive (ARCHIVE_DIR must hold those
                                 days whole, and the first 12 hours of the day after): per variable and lead (1 to 12 h),
                                 rows, sums of absolute error and of error (forecast minus observation) for the corrected forecast and the NBM
    scores/summary.json          the last --window days of OUT_DIR/scores/daily (copy the stored ones there first): per variable and lead, MAE
                                 of both, the change and its 95% interval over days (bootstrap of whole days), and the same over all leads
With --md, a Markdown table of the summary (for the workflow's job summary).
"""
import os, glob, json, argparse, datetime as dt
import numpy as np, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C

LEADS = list(range(1, 13))
SHOW = (1, 3, 6, 12)
NBOOT = 2000
UNITS = {'temp': 'deg F', 'dpt': 'deg F', 'wind': 'kt'}
NAMES = {'temp': 'Temperature', 'dpt': 'Dew point', 'wind': 'Wind'}


def load(archive):
    A = {}
    for f in glob.glob(os.path.join(archive, '**', '*.npz'), recursive=True):
        if os.path.basename(os.path.dirname(f)) == 'days':          # day 1 to 3 tables (score13.py)
            continue
        z = np.load(f)
        A[dt.datetime.strptime(str(z['issue']), '%Y%m%d%H')] = {k: z[k] for k in z.files}
    return A


def score_day(A, day):
    """sums for the issue hours of one UTC day, or None if none of them has published values"""
    out = {v: {k: [0.0] * 12 for k in ('n', 'sae_corr', 'sae_nbm', 'se_corr', 'se_nbm')} for v in C.VARS}
    issues, models = 0, set()
    for h in range(24):
        T = day + dt.timedelta(hours=h); z = A.get(T)
        if z is None or 'corr_temp' not in z or z['nbm_temp'].size == 0:
            continue
        issues += 1; models.add(str(z['model']) if 'model' in z else '')
        for L in LEADS:
            zl = A.get(T + dt.timedelta(hours=L))
            if zl is None:
                continue
            for v in C.VARS:
                o, n, c = zl[f'obs_{v}'], z[f'nbm_{v}'][L], z[f'corr_{v}'][L - 1]
                ok = np.isfinite(o) & np.isfinite(n) & np.isfinite(c) & (np.abs(o - n) <= C.QC[v])
                if not ok.any():
                    continue
                s = out[v]; i = L - 1; ec, en = (c - o)[ok], (n - o)[ok]
                s['n'][i] += int(ok.sum()); s['sae_corr'][i] += float(np.abs(ec).sum()); s['sae_nbm'][i] += float(np.abs(en).sum())
                s['se_corr'][i] += float(ec.sum()); s['se_nbm'][i] += float(en.sum())
    if not issues:
        return None
    for v in C.VARS:
        for k in out[v]:
            out[v][k] = [round(x, 2) if k != 'n' else int(x) for x in out[v][k]]
    return {'day': day.strftime('%Y-%m-%d'), 'issues': issues, 'models': sorted(models), 'vars': out}


def change(c, n, cnt, rng):
    """MAE change (corrected minus NBM) over the days and its 95% day-bootstrap interval; negative means the correction helps"""
    k = len(cnt)
    idx = rng.integers(0, k, (NBOOT, k)); d = (c[idx].sum(1) - n[idx].sum(1)) / cnt[idx].sum(1)
    return round(float((c.sum() - n.sum()) / cnt.sum()), 3), [round(float(np.percentile(d, 2.5)), 3), round(float(np.percentile(d, 97.5)), 3)]


def summary(days):
    rng = np.random.default_rng(0)
    out = {'days': [d['day'] for d in days], 'issues': sum(d['issues'] for d in days), 'models': sorted({m for d in days for m in d['models']}), 'vars': {}}
    for v in C.VARS:
        n = np.array([d['vars'][v]['n'] for d in days], float)
        c = np.array([d['vars'][v]['sae_corr'] for d in days]); b = np.array([d['vars'][v]['sae_nbm'] for d in days])
        bc = np.array([d['vars'][v]['se_corr'] for d in days]); bn = np.array([d['vars'][v]['se_nbm'] for d in days])
        r = {'units': UNITS[v], 'by_lead': {}}
        for i, L in enumerate(LEADS):
            m = n[:, i] > 0
            if not m.any():
                continue
            ch, iv = change(c[m, i], b[m, i], n[m, i], rng)
            r['by_lead'][str(L)] = {'rows': int(n[m, i].sum()), 'mae_corrected': round(float(c[m, i].sum() / n[m, i].sum()), 3),
                                   'mae_nbm': round(float(b[m, i].sum() / n[m, i].sum()), 3), 'change': ch, 'interval95': iv,
                                   'bias_corrected': round(float(bc[m, i].sum() / n[m, i].sum()), 3), 'bias_nbm': round(float(bn[m, i].sum() / n[m, i].sum()), 3)}
        m = n.sum(1) > 0
        if m.any():
            ch, iv = change(c[m].sum(1), b[m].sum(1), n[m].sum(1), rng)
            r['all_leads'] = {'rows': int(n.sum()), 'mae_corrected': round(float(c.sum() / n.sum()), 3), 'mae_nbm': round(float(b.sum() / n.sum()), 3),
                              'change': ch, 'interval95': iv}
        out['vars'][v] = r
    return out


def markdown(s):
    L = [f"Published correction against station reports, issue days {s['days'][0]} to {s['days'][-1]} ({len(s['days'])} days, {s['issues']} issues). "
         'MAE of the corrected forecast / the NBM; change with its 95% interval over days (negative: the correction helps).', '',
         '| | ' + ' | '.join(f'{L} h' for L in SHOW) + ' | all leads |', '|---|' + '---|' * (len(SHOW) + 1)]
    for v, r in s['vars'].items():
        cells = []
        for k in [str(x) for x in SHOW] + ['all']:
            x = r['all_leads'] if k == 'all' else r['by_lead'].get(k)
            cells.append('' if not x else f"{x['mae_corrected']:.2f} / {x['mae_nbm']:.2f}, {x['change']:+.2f} [{x['interval95'][0]:+.2f}, {x['interval95'][1]:+.2f}]")
        L.append(f"| {NAMES[v]} ({r['units']}) | " + ' | '.join(cells) + ' |')
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('archive'); ap.add_argument('out'); ap.add_argument('--last', type=int, default=2); ap.add_argument('--window', type=int, default=30); ap.add_argument('--md')
    a = ap.parse_args()
    A = load(a.archive)
    dd = os.path.join(a.out, 'scores', 'daily'); os.makedirs(dd, exist_ok=True)
    if A:
        day = (max(A) - dt.timedelta(hours=23 + 12)).replace(hour=0)      # the newest day whose last issue has all 12 hours in the archive
        for k in range(a.last):
            d = day - dt.timedelta(days=k)
            r = score_day(A, d)
            if r:
                json.dump(r, open(os.path.join(dd, f'{d:%Y%m%d}.json'), 'w'), separators=(',', ':'))
                print('scored', r['day'], r['issues'], 'issues', flush=True)
            else:
                print('nothing to score for', d.date(), '(no published values in the archive)', flush=True)
    files = sorted(glob.glob(os.path.join(dd, '*.json')))[-a.window:]
    if not files:
        print('no scored days yet'); return
    s = summary([json.load(open(f)) for f in files])
    json.dump(s, open(os.path.join(a.out, 'scores', 'summary.json'), 'w'), indent=1)
    md = markdown(s); print(md)
    if a.md:
        open(a.md, 'a').write(md)


if __name__ == '__main__':
    main()
