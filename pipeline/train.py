#!/usr/bin/env python3
"""Train the next-12-hours correction from the hourly archive (weekly), and replace the live model only if the new one is better.

    python pipeline/train.py ARCHIVE_DIR OUT_DIR --stations FILE --current DIR [--days 60] [--min-days 14] [--hold-days 7] [--md FILE]

ARCHIVE_DIR holds the station tables written by hourly.py (archive/YYYY/mm/dd/HH.npz). Every hour T with model values and observations at T gives
training rows for each lead L whose hour T+L also has observations: target = observation at T+L minus the NBM's forecast for T+L. Predictors as in
corrlib.py, with each station's own error left out of the fields around it (the station plays a place between stations). Only the newest --days
days are used: training on the current NBM version matters more than the number of days (docs/RESEARCH.md section 9).

The gate. The newest --hold-days days are held out: the new model is trained on the days before them only (no row whose issue time or target
hour falls in the held-out days), then the new model, the current model (--current, the one in R2) and the plain NBM are scored on the held-out
days, mean absolute error over leads 1 to 12, for each variable. The new model replaces the current one for a variable only if it beats both,
each with a 95% bootstrap interval over the held-out days (resampled whole days, as in the research) that excludes zero. Otherwise the current
model stays for that variable. The model that ships is the one that was scored, trained without the held-out days; next week's run includes them.

Writes OUT_DIR/gate.json (the scores and the decision) always. When at least one variable changes, also OUT_DIR/{temp,dpt,wind}.joblib (the new
model or a copy of the current one) and OUT_DIR/meta.json, with "vars" telling which model each variable uses, its training period and the issue
hours it was trained on (hourly.py reads them). Writes no model if fewer than --min-days days are available, or the gate rejects every variable.
With --md, appends a Markdown table of the gate to FILE (the workflow's job summary).
"""
import sys, os, glob, json, shutil, argparse, datetime as dt
import numpy as np, joblib, sklearn
from sklearn.ensemble import HistGradientBoostingRegressor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C

PARAMS = dict(max_iter=300, learning_rate=0.08, max_leaf_nodes=63, min_samples_leaf=200, l2_regularization=1.0, random_state=0)   # as in research
HOUR = C.FEATURES.index('hour')
SHOW_LEADS = (1, 3, 6, 12)
NBOOT = 2000


def load(archive, days):
    A = {}
    # only the hourly station tables (archive/YYYY/mm/dd/HH.npz): archive/ also holds the daily scoring's files (days/, wx/, maxmin/, p01/)
    for f in glob.glob(os.path.join(archive, '[0-9][0-9][0-9][0-9]', '[0-9][0-9]', '[0-9][0-9]', '[0-9][0-9].npz')):
        z = np.load(f)
        A[dt.datetime.strptime(str(z['issue']), '%Y%m%d%H')] = {k: z[k] for k in z.files}
    if not A:
        return A
    last = max(A)
    return {t: v for t, v in A.items() if t > last - dt.timedelta(days=days)}


def table(A, var, slat, slon):
    """rows for every issue hour T in A and lead L with T+L also in A: predictors, target, the issue day (for the bootstrap) and the lead"""
    X, Y, D, Ls = [], [], [], []
    for T, z in sorted(A.items()):
        if z[f'nbm_{var}'].size == 0:
            continue
        N, H, TC, o0 = z[f'nbm_{var}'], z[f'hrrr_{var}'], z['tcdc'], z[f'obs_{var}']
        en, eh = C.current_errors(var, o0, N[0], H[0])
        if np.isfinite(en).sum() < 100:
            continue
        f50n, d50 = C.field(slat, slon, en, 50, slat, slon, loo=True)
        f150n, _ = C.field(slat, slon, en, 150, slat, slon, loo=True)
        f50h, _ = C.field(slat, slon, eh, 50, slat, slon, loo=True)
        for L in C.LEADS[1:]:
            zl = A.get(T + dt.timedelta(hours=L))
            if zl is None:
                continue
            y = zl[f'obs_{var}'] - N[L]
            ok = np.isfinite(y) & (np.abs(y) <= C.QC[var]) & np.isfinite(H[L]) & np.isfinite(TC[L])   # a lead left out by hourly.py is NaN
            if ok.any():
                X.append(C.predictors(f50n, f150n, f50h, d50, N, H, TC, T.hour, L)[ok]); Y.append(y[ok].astype(np.float32))
                D.append(np.full(int(ok.sum()), T.toordinal(), np.int32)); Ls.append(np.full(int(ok.sum()), L, np.int8))
    if not X:
        return None, None, None, None
    return np.concatenate(X), np.concatenate(Y), np.concatenate(D), np.concatenate(Ls)


def day_sums(err, days):
    """per held-out day: sum of absolute errors and row count"""
    u, inv = np.unique(days, return_inverse=True)
    return np.bincount(inv, np.abs(err)), np.bincount(inv).astype(float)


def boot(ref, new, cnt, rng):
    """change in MAE (new minus reference) over the days, median and 95% interval of the day bootstrap; negative is better"""
    k = len(cnt); idx = rng.integers(0, k, (NBOOT, k))
    c = cnt[idx].sum(1)
    d = (new[idx].sum(1) - ref[idx].sum(1)) / c
    obs = (new.sum() - ref.sum()) / cnt.sum()
    return round(float(obs), 4), [round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4)]


def gate(var, Xh, yh, dh, lh, new, cur, cur_hours):
    """scores of the new model, the current model and the NBM on the held-out rows, and the decision"""
    pred = {'nbm': np.zeros_like(yh), 'new': new.predict(Xh).astype(np.float32)}
    if cur is not None:
        Xc = Xh.copy()
        lut = np.array([C.model_hour(h, cur_hours) for h in range(24)], np.float32)   # the hour the live job gives this model
        Xc[:, HOUR] = lut[Xh[:, HOUR].astype(int)]
        pred['current'] = cur.predict(Xc).astype(np.float32)
    rng = np.random.default_rng(0)
    out = {'rows': int(len(yh)), 'days': int(len(np.unique(dh))), 'mae': {}, 'mae_by_lead': {}, 'change': {}}
    sums = {}
    for k, p in pred.items():
        e = yh - p
        out['mae'][k] = round(float(np.abs(e).mean()), 4)
        out['mae_by_lead'][k] = {str(L): round(float(np.abs(e[lh == L]).mean()), 4) for L in SHOW_LEADS if (lh == L).any()}
        sums[k], cnt = day_sums(e, dh)
    for ref in [k for k in pred if k != 'new']:
        m, iv = boot(sums[ref], sums['new'], cnt, rng)
        out['change'][f'new_vs_{ref}'] = {'mae_change': m, 'interval95': iv}
    if 'current' in pred:
        m, iv = boot(sums['nbm'], sums['current'], cnt, rng)
        out['change']['current_vs_nbm'] = {'mae_change': m, 'interval95': iv}
    better = [out['change'][f'new_vs_{ref}']['interval95'][1] < 0 for ref in pred if ref != 'new']
    out['replace'] = bool(all(better))
    return out


def markdown(g):
    f = lambda c: '' if not c else f"{c['mae_change']:+.3f} [{c['interval95'][0]:+.3f}, {c['interval95'][1]:+.3f}]"
    L = [f"Training gate: trained on {g['training_period'][0]} to {g['training_period'][1]}, scored on the issues after {g['held_out_after']}. "
         'Mean absolute error over leads 1 to 12 (deg F, kt); changes with their 95% interval over days (negative: the new model is better).', '',
         '| | new | current | NBM | new vs current | new vs NBM | replace |', '|---|---|---|---|---|---|---|']
    for v, r in g['vars'].items():
        m, c = r['mae'], r['change']
        L.append(f"| {v} | {m['new']:.3f} | {m['current']:.3f} | {m['nbm']:.3f} | " if 'current' in m else f"| {v} | {m['new']:.3f} | | {m['nbm']:.3f} | ")
        L[-1] += f"{f(c.get('new_vs_current'))} | {f(c.get('new_vs_nbm'))} | {'yes' if r['replace'] else 'no'} |"
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('archive'); ap.add_argument('out'); ap.add_argument('--stations', required=True)
    ap.add_argument('--current', help='directory of the live model (meta.json and one .joblib per variable); without it the new model only has to beat the NBM')
    ap.add_argument('--days', type=int, default=60); ap.add_argument('--min-days', type=int, default=14); ap.add_argument('--hold-days', type=int, default=7); ap.add_argument('--md')
    a = ap.parse_args()
    st = json.load(open(a.stations))
    slat = np.array([s['lat'] for s in st]); slon = np.array([s['lon'] for s in st])
    A = load(a.archive, a.days)
    with_models = sorted(t for t, z in A.items() if z['nbm_temp'].size)
    ndays = len({t.date() for t in with_models})
    print('archive hours', len(A), 'with model values', len(with_models), 'days', ndays, flush=True)
    if ndays < a.min_days:
        print('not enough days to train; the current model stays'); sys.exit(0)
    cut = max(A) - dt.timedelta(days=a.hold_days)
    A_train = {t: z for t, z in A.items() if t <= cut}
    A_hold = {t: z for t, z in A.items() if t > cut}
    tr = sorted(t for t in with_models if t <= cut)
    print('training', tr[0], 'to', tr[-1], '; held out after', cut, flush=True)

    cur_meta, cur_models = {}, {}
    if a.current and os.path.exists(os.path.join(a.current, 'meta.json')):
        cur_meta = json.load(open(os.path.join(a.current, 'meta.json')))
        if cur_meta.get('features') == C.FEATURES:
            cur_models = {v: joblib.load(os.path.join(a.current, f'{v}.joblib')) for v in C.VARS}
        else:
            print('the current model uses other predictors; it is not scored', flush=True)
    cvars = cur_meta.get('vars') or {}
    cur_info = lambda v: {k: (cvars.get(v) or {}).get(k, cur_meta.get(k)) for k in ('trained', 'period', 'hours')}

    os.makedirs(a.out, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    report = {'run': now, 'training_period': [tr[0].strftime('%Y-%m-%dT%H'), tr[-1].strftime('%Y-%m-%dT%H')],
              'held_out_after': cut.strftime('%Y-%m-%dT%H'), 'current_model': cur_meta.get('trained'), 'vars': {}}
    new_models, info = {}, {}
    for v in C.VARS:
        X, y, _, _ = table(A_train, v, slat, slon)
        Xh, yh, dh, lh = table(A_hold, v, slat, slon)
        g = HistGradientBoostingRegressor(**PARAMS).fit(X, y)
        r = gate(v, Xh, yh, dh, lh, g, cur_models.get(v), cur_info(v)['hours'] or [])
        r['training_rows'] = int(len(y))
        report['vars'][v] = r
        new_models[v] = g
        print(v, json.dumps(r), flush=True)
        info[v] = {'from': 'new', 'trained': now, 'period': report['training_period'], 'hours': sorted({t.hour for t in tr}), 'rows': int(len(y))} \
            if r['replace'] else dict(cur_info(v), **{'from': 'current'})
    json.dump(report, open(os.path.join(a.out, 'gate.json'), 'w'), indent=1)
    if a.md:
        open(a.md, 'a').write(markdown(report))
    if not any(report['vars'][v]['replace'] for v in C.VARS):
        print('the gate kept the current model for every variable', flush=True); return
    if not cur_models and not all(report['vars'][v]['replace'] for v in C.VARS):
        print('no current model to keep for the variables that failed; nothing written', flush=True); return
    for v in C.VARS:
        f = os.path.join(a.out, f'{v}.joblib')
        if report['vars'][v]['replace']:
            joblib.dump(new_models[v], f, compress=3)
        else:
            shutil.copyfile(os.path.join(a.current, f'{v}.joblib'), f)
    hours = sorted(set.intersection(*[set(info[v]['hours']) for v in C.VARS]))
    meta = {'trained': now, 'vars': info, 'hours': hours, 'days': ndays, 'features': C.FEATURES, 'params': PARAMS,
            'gate': {v: report['vars'][v]['replace'] for v in C.VARS}, 'sklearn': sklearn.__version__, 'numpy': np.__version__}
    json.dump(meta, open(os.path.join(a.out, 'meta.json'), 'w'), indent=1)
    print(json.dumps(meta), flush=True)


if __name__ == '__main__':
    main()
