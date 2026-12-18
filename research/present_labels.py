"""Cleaner training labels for the learned precipitation estimate (RESEARCH.md section 29).

Section 18 found that 27% of the western false alarms were at stations whose remarks show precipitation beginning or ending earlier in the
hour, or a trace: the report says "nothing" at its minute, but precipitation fell within the hour. Section 20 already leaves out stations
that never report precipitation. This tests the label itself, with everything else as section 20's live model (hour-old neighbor reports,
no MRMS wet-bulb, beam from the live grid, same settings):

- baseline: trained on the report at its minute (the live model);
- drop: the same, but the station-hours whose remarks show precipitation earlier in the hour (or a trace) are left out of training;
- within: those station-hours are labeled as precipitation (precipitation within the hour).

The choice between "drop" and "within" is made on the development dates only (out of fold over two date halves), scored against the report
at its minute, which is what the page shows ("precipitation now"). The chosen variant and the baseline are then trained on all development
dates and scored on the held-out dates (the 15th), each with its own threshold chosen out of fold on the development dates.
    WW_DATES=<file with development and held-out dates> python3 present_labels.py [--json OUT]
"""
import sys, json, time
import numpy as np
import premise_report as PR
import premise_p3 as P3
import present_heldout as PH

THS = np.linspace(0.1, 0.8, 29)


def csi(y, d):
    return (y & d).sum() / max((y | d).sum(), 1)


def oof(F, lab, train, day):
    """out-of-fold probability on the development rows (two halves of the dates), each half predicted by a model fit on the other"""
    days = np.unique(day[train]); half = {d: i % 2 for i, d in enumerate(days)}
    hv = np.array([half.get(d, -1) for d in day]); p = np.full(len(lab), np.nan)
    for h in (0, 1):
        tr = train & (hv != h)
        te = (hv == h)
        p[te] = PH.model().fit(F[tr], lab[tr]).predict_proba(F[te])[:, 1]
    return p


def main():
    t0 = time.time()
    X, feats, F = P3.dataset(True, False)
    keep = [i for i, f in enumerate(feats) if f != 'wbt']
    feats = [feats[i] for i in keep]; F = F[:, keep]
    F[:, feats.index('beam')] = PH.station_beam(X)
    old = PH.hour_old(X)
    for k in PH.NB:
        F[:, feats.index(k)] = old[k]
    y = X['precip'].astype(bool); day = X['day']; ear = X['earlier'].astype(bool)
    held = np.array([d[6:8] == '15' for d in day]); dev = ~held
    nrep = {}
    for s, p, dv in zip(X['sid'], y, dev):
        if dv:
            nrep[s] = nrep.get(s, 0) + int(p)
    use = np.array([nrep.get(s, 0) > 0 for s in X['sid']])
    amb = ear & ~y                        # "nothing" at the report's minute, but precipitation earlier in the hour or a trace
    D, H = dev & use, held & use
    print(f'{len(y)} station-hours; development rows used {D.sum()}, held out {H.sum()}; reports of nothing with precipitation earlier '
          f'in the hour or a trace: {amb[D].sum()} development ({amb[D].mean():.1%}), {amb[H].sum()} held out ({amb[H].mean():.1%})\n',
          flush=True)
    variants = {'baseline': (y, D), 'drop': (y, D & ~amb), 'within': (y | amb, D)}
    out = {'rows_dev': int(D.sum()), 'rows_held': int(H.sum()), 'amb_dev': int(amb[D].sum()), 'amb_held': int(amb[H].sum()), 'dev': {}}

    # 1. development dates only: out-of-fold, scored against the report at its minute; threshold chosen on the same out-of-fold rows
    print('Development dates, out of fold, scored against the report at its minute:')
    print('| Variant | Threshold | CSI | POD | FAR | Bias |'); print('|---|---|---|---|---|---|')
    po, th = {}, {}
    for k, (lab, tr) in variants.items():
        p = oof(F, lab, tr, day); po[k] = p
        c = [csi(y[D], p[D] >= t) for t in THS]; th[k] = float(THS[int(np.argmax(c))])
        s = P3.scores(day[D], y[D], p[D] >= th[k]); out['dev'][k] = {'threshold': th[k], **s}
        print(f"| {k} | {th[k]:.3f} | {PR.fmt(s['csi'])} | {PR.fmt(s['pod'])} | {PR.fmt(s['far'])} | {s['bias']:.2f} | "
              f"({time.time() - t0:.0f} s)", flush=True)
    for k in ('drop', 'within'):
        v = P3.diff_boot(day[D], y[D], po[k][D] >= th[k], po['baseline'][D] >= th['baseline'])
        out['dev'][f'{k} minus baseline'] = v
        print(f'CSI, {k} minus baseline (development): {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]')
    pick = max(('drop', 'within'), key=lambda k: out['dev'][k]['csi'][0] if isinstance(out['dev'][k]['csi'], (list, tuple)) else out['dev'][k]['csi'])
    out['picked'] = pick
    print(f'\nPicked on the development dates: {pick}\n', flush=True)

    # 2. held-out dates: the picked variant and the baseline, each trained on all development rows, with its development threshold
    pr = {}
    for k in ('baseline', pick):
        lab, tr = variants[k]
        pr[k] = PH.model().fit(F[tr], lab[tr]).predict_proba(F[H])[:, 1] >= th[k]
        print(f'held-out prediction {k} ({time.time() - t0:.0f} s)', flush=True)
    west = X['lon'][H] < -105; snow = (y & (X['type'] == 'snow'))[H]
    wb = X['wbt'][H]; cold = np.where(np.isnan(wb), X['h_csnow'][H] > 0, wb <= 1)
    summer = np.array([d[4:6] in ('05', '06', '07', '08', '09', '10') for d in day[H]])
    yH, dH, aH = y[H], day[H], amb[H]
    groups = [('All', np.ones(len(yH), bool), yH, False), ('Winter held-out dates', ~summer, yH, False), ('Summer held-out dates', summer, yH, False),
              ('Snow reported or none', ~(yH & ~snow), yH, False), ('West, snow by type', west, snow, True),
              ('All, without the reports of nothing with precipitation earlier in the hour', ~aH, yH, False)]
    out['held'] = {}
    for nm, g, yy, typ in groups:
        print(f'\nHeld out, {nm}:'); print('| Variant | CSI | POD | FAR | Bias |'); print('|---|---|---|---|---|')
        r = {}
        for k in ('baseline', pick):
            dd = pr[k] & cold if typ else pr[k]
            s = P3.scores(dH[g], yy[g], dd[g]); r[k] = s
            print(f"| {k} | {PR.fmt(s['csi'])} | {PR.fmt(s['pod'])} | {PR.fmt(s['far'])} | {s['bias']:.2f} |")
        a, b = (pr[pick] & cold, pr['baseline'] & cold) if typ else (pr[pick], pr['baseline'])
        v = P3.diff_boot(dH[g], yy[g], a[g], b[g]); r['diff'] = v
        print(f'CSI, {pick} minus baseline: {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]', flush=True)
        out['held'][nm] = r
    out['seconds'] = round(time.time() - t0)
    print(f'\n{out["seconds"]} s')
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
