"""Held-out test of the learned precipitation estimate (RESEARCH.md section 20).

Trained on all development dates (the 8th, 11th, 19th and 22nd; winter and summer), scored on the held-out dates (the 15th), which no
earlier choice used. Inputs as premise_p3.py (radar, model wet-bulb, the other stations' reports, place, HRRR), without the recent radar
and satellite inputs (section 18: no gain for western snow). Stations that never report precipitation on the development dates are left
out of training and scoring (section 18). The decision threshold is chosen on the development dates (out-of-fold over two date halves).

Not used: the MRMS model wet-bulb temperature. It is hourly and published about 85 minutes after its valid hour; the training rows took the
hour nearest the report (often the next one), which a live run does not have for 1.5 to 2.5 hours. The HRRR 2 m temperature stays.
The snow-by-type score below still uses that wet-bulb to separate snow calls from rain calls; it is part of the scoring, not an input.

Beam height: from the live step's fixed grid (radars and HRRR terrain at the station's 4.4 km cell), not the station's own elevation.

Report age: live, most stations report once an hour, so the other stations' reports can be up to an hour old. The variant "hour-old
reports" builds the neighbor inputs from the reports of the hour before, in training and in scoring.

Baselines: the 20 dBZ rule the page used until 2026-12-13 (composite >= 20 dBZ within 2 km), and the MRMS flag at the station's cell (the
rule now live is the flag's share >= 0.5 in the 4.4 km cell, which scored the same as the cell on the winter dates, section 19).
    WW_DATES=<file with development and held-out dates> python3 present_heldout.py [--json OUT]
"""
import sys, json, time
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import premise_report as PR
import premise_p3 as P3

NB = ('nb_p50', 'nb_p100', 'nb_s100', 'nb_dist', 'nb_n100')


def station_beam(X):
    """beam height above the ground at each row's station, from the grid the live step uses (HRRR terrain), at the station's 4.4 km cell"""
    import os
    g = np.load(os.path.join(os.path.dirname(PR.D), 'present', 'static.npz'))['beam']
    j = json.load(open(PR.D + '/stations.json'))['stations']
    by = {s: min(874, max(0, int(round((54.995 - v['lat']) / 0.01)) // 4)) for s, v in j.items()}
    bx = {s: min(1749, max(0, int(round((v['lon'] + 129.995) / 0.01)) // 4)) for s, v in j.items()}
    return np.array([g[by[s], bx[s]] for s in X['sid']], np.float32)


def model():
    return HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0,
                                          random_state=0)


def hour_old(X):
    """neighbor inputs of the hour before, per station-hour (NaN for the first hour of a date)"""
    key = {(d, h, s): i for i, (d, h, s) in enumerate(zip(X['day'], X['hour'].astype(int), X['sid']))}
    src = np.array([key.get((d, h - 1, s), -1) for d, h, s in zip(X['day'], X['hour'].astype(int), X['sid'])])
    out = {}
    for k in NB:
        v = np.full(len(src), np.nan, np.float32); ok = src >= 0; v[ok] = X[k][src[ok]]; out[k] = v
    return out


def fit_predict(F, y, dev, held, day):
    """threshold out-of-fold on two halves of the development dates, then one model on all of them; -> probability, threshold"""
    days = np.unique(day[dev]); half = {d: i % 2 for i, d in enumerate(days)}
    hv = np.array([half.get(d, -1) for d in day])
    oof = np.full(len(y), np.nan)
    for h in (0, 1):
        tr, te = dev & (hv != h), dev & (hv == h)
        oof[te] = model().fit(F[tr], y[tr]).predict_proba(F[te])[:, 1]
    ths = np.linspace(0.1, 0.8, 29)
    csi = [(y[dev] & (oof[dev] >= t)).sum() / max((y[dev] | (oof[dev] >= t)).sum(), 1) for t in ths]
    th = ths[int(np.argmax(csi))]
    p = np.full(len(y), np.nan)
    if held.any():
        p[held] = model().fit(F[dev], y[dev]).predict_proba(F[held])[:, 1]
    return p, th


def main():
    t0 = time.time()
    X, feats, F = P3.dataset(True, False)
    keep = [i for i, f in enumerate(feats) if f != 'wbt']     # MRMS model wet-bulb: published about 85 minutes after its hour, so the
    feats = [feats[i] for i in keep]; F = F[:, keep]           # training rows had a fresher one than a live run can (see the docstring)
    F[:, feats.index('beam')] = station_beam(X)               # beam height from the live step's fixed grid (pipeline/present.py static)
    y = X['precip'].astype(bool); day = X['day']
    held = np.array([d[6:8] == '15' for d in day]); dev = ~held
    nrep = {}
    for s, p, dv in zip(X['sid'], y, dev):
        if dv:
            nrep[s] = nrep.get(s, 0) + int(p)
    silent = np.array([nrep.get(s, 0) == 0 for s in X['sid']])
    use = ~silent
    print(f'{len(y)} station-hours ({dev.sum()} development, {held.sum()} held out); dates: {len(np.unique(day[dev]))} development, '
          f'{len(np.unique(day[held]))} held out; stations that never report precipitation (development dates): '
          f'{len(set(X["sid"][silent]))}\n', flush=True)
    out = {'n': int(len(y)), 'dev_dates': sorted(set(day[dev])), 'held_dates': sorted(set(day[held]))}

    p1, th1 = fit_predict(F, y, dev & use, held, day)
    print(f'learned, current reports: threshold {th1:.2f} ({time.time() - t0:.0f} s)', flush=True)
    Fo = F.copy(); old = hour_old(X)
    for k in NB:
        Fo[:, feats.index(k)] = old[k]
    p2, th2 = fit_predict(Fo, y, dev & use, held, day)
    print(f'learned, hour-old reports: threshold {th2:.2f} ({time.time() - t0:.0f} s)\n', flush=True)
    d1, d2 = p1 >= th1, p2 >= th2
    out['thresholds'] = [float(th1), float(th2)]

    west = X['lon'] < -105; snow = y & (X['type'] == 'snow')
    wb = X['wbt']; cold = np.where(np.isnan(wb), X['h_csnow'] > 0, wb <= 1)
    summer = np.array([d[4:6] in ('05', '06', '07', '08', '09', '10') for d in day])
    H = held & use
    rules = {'20 dBZ rule (page until 2026-12-13)': X['zat'] >= 20, 'MRMS flag (now live)': X['flag'] > 0,
             'Learned, current reports': d1, 'Learned, hour-old reports': d2}
    groups = [('All', H, y, None), ('Winter held-out dates (Dec to Mar)', H & ~summer, y, None),
              ('Summer held-out dates (May to Oct)', H & summer, y, None),
              ('Snow reported or none', H & ~(y & ~snow), y, None),
              ('West, snow by type (all western station-hours; a call is a snow call in air at or below 1 C wet-bulb)', H & west, snow, cold)]
    for nm, g, yy, ph in groups:
        print(f'{nm}:'); print('| Rule | CSI | POD | FAR | Bias |'); print('|---|---|---|---|---|')
        out[nm] = {}
        rr = {k: (v & ph if ph is not None and k.startswith('Learned') else v) for k, v in rules.items()}
        if ph is not None:
            rr['MRMS flag (now live)'] = X['fsnow'] > 0
            rr['20 dBZ rule (page until 2026-12-13)'] = (X['zat'] >= 20) & cold
        for k, v in rr.items():
            s = P3.scores(day[g], yy[g], v[g]); out[nm][k] = s
            print(f"| {k} | {PR.fmt(s['csi'])} | {PR.fmt(s['pod'])} | {PR.fmt(s['far'])} | {s['bias']:.2f} |")
        for a, b in (('Learned, hour-old reports', 'MRMS flag (now live)'), ('Learned, hour-old reports', '20 dBZ rule (page until 2026-12-13)'),
                     ('Learned, current reports', 'Learned, hour-old reports')):
            v = P3.diff_boot(day[g], yy[g], rr[a][g], rr[b][g]); out[nm][f'{a} minus {b}'] = v
            print(f'CSI, {a} minus {b}: {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]')
        print(flush=True)
    out['seconds'] = round(time.time() - t0)
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
