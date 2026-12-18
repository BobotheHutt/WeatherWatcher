"""One rain-or-snow call for the first 2 hours (RESEARCH.md section 30): the page types the first 2 hours twice. The map and the 90-minute
radar strip use the radar-based learned type (section 21: radar, MRMS flag, station reports, HRRR; the "now" frame moved along the radar
motion), while the timeline's hours use the HRRR-and-stations model (section 23: no radar, run on the HRRR forecast hour of the lead).
Which one gets rain or snow right at a station that reports precipitation, at lead 0 and lead 2 hours?

Rows: held-out station-hours (the 15th of each month) whose report has precipitation of a known type, present in the tables of both tests
(the 47 dates of section 21 are among the 87 of section 23). Truth: the report says snow (against everything else that falls, as the
section 23 model is fitted).
  radar-based   section 21's model fitted on its development dates (the 8th, 11th, 19th and 22nd); snow where P(snow) >= 0.5, as the page.
                At lead L it is the call made at the same station L hours earlier: the live map moves that call along the radar motion,
                which this does not, so at lead 2 this is a lower bound of the live call.
  HRRR-stations section 23's rain-or-snow model fitted on its development dates with forecast-hour-1 inputs; snow at 0.48 or more (its
                threshold, from development dates). Lead 0: HRRR forecast hour 1, reports of the hour before; lead 2: forecast hour 3,
                reports of 3 hours before (fzra_leads.py).
Every lead is scored on the same rows (hours 2 to 23, so the call 2 hours earlier exists on the same day).
    python3 type_one.py [--json OUT]
"""
import sys, json, time
import numpy as np
import premise_report as PR
import premise_p3 as P3
import present_heldout as PH
import ptype_heldout as PT
import fzra_data as FD
import fzra_heldout as FH
import fzra_leads as FL


def radar_based():
    """section 21's learned type: P(snow) at every station-hour of its table, fitted on its development dates"""
    X, feats, F = P3.dataset(True, False)
    keep = [i for i, f in enumerate(feats) if f != 'wbt']; feats = [feats[i] for i in keep]; F = F[:, keep]
    F[:, feats.index('beam')] = PH.station_beam(X)
    old = PH.hour_old(X)
    for k in PH.NB:
        F[:, feats.index(k)] = old[k]
    st = json.load(open(PR.D + '/stations.json'))['stations']
    nt = PT.nb_types(X, st)
    F = np.column_stack([F] + [nt[k] for k in ('nb_r100', 'nb_m100')])
    y = np.array([PT.TY.get(x, -1) for x in X['type']]); rows = X['precip'].astype(bool) & (y >= 0)
    held = np.array([d[6:8] == '15' for d in X['day']])
    m = PT.model().fit(F[rows & ~held], y[rows & ~held])
    p = m.predict_proba(F)[:, list(m.classes_).index(1)]
    return {(d, int(h), s): v for d, h, s, v in zip(X['day'], X['hour'].astype(int), X['sid'], p)}


def hrrr_stations():
    """section 23's rain-or-snow model at leads 0 and 2: P(snow) by station-hour, and the threshold"""
    X1, J, F1, rows1, _ = FL.build(None, 1)
    held = set(J['held']); dev = rows1 & ~np.isin(X1['day'], list(held)); ys1 = X1['type'] == 'snow'
    snow = FH.model().fit(F1[dev], ys1[dev])
    out = {}
    for L in (0, 2):
        if L == 0:
            X, F = X1, F1
        else:
            X, _, F, _, _ = FL.build(f'{FD.D}/hrrr_f{L + 1:02d}', L + 1)
        ok = np.isfinite(X['h_t2m'])
        p = np.full(len(ok), np.nan); p[ok] = snow.predict_proba(F[ok])[:, 1]
        out[L] = {(d, int(h), s): v for d, h, s, v in zip(X['day'], X['hour'].astype(int), X['sid'], p) if np.isfinite(v)}
    typ = {(d, int(h), s): (pr, t) for d, h, s, pr, t in zip(X1['day'], X1['hour'].astype(int), X1['sid'], X1['precip'], X1['type'])}
    return out, typ


def main():
    t0 = time.time()
    R = radar_based(); print(f'radar-based model: {len(R)} station-hours ({time.time() - t0:.0f} s)', flush=True)
    Hs, typ = hrrr_stations(); print(f'HRRR-stations model: {len(Hs[0])} / {len(Hs[2])} station-hours ({time.time() - t0:.0f} s)\n', flush=True)
    keys = [k for k, (pr, t) in typ.items() if k[0][6:8] == '15' and pr and t in ('rain', 'drizzle', 'snow', 'mixed', 'freezing', 'ice pellets')
            and k[1] >= 2 and k in R and (k[0], k[1] - 2, k[2]) in R and k in Hs[0] and k in Hs[2]]
    day = np.array([k[0] for k in keys]); y = np.array([typ[k][1] == 'snow' for k in keys])
    print(f'{len(keys)} held-out station-hours with typed precipitation in both tables ({y.sum()} snow) on {len(np.unique(day))} dates\n')
    calls = {
        'Radar-based, lead 0': np.array([R[k] >= 0.5 for k in keys]),
        'HRRR-stations, lead 0': np.array([Hs[0][k] >= 0.48 for k in keys]),
        'Radar-based, lead 1 (same station, no motion)': np.array([R[(k[0], k[1] - 1, k[2])] >= 0.5 if (k[0], k[1] - 1, k[2]) in R else R[k] >= 0.5 for k in keys]),
        'Radar-based, lead 2 (same station, no motion)': np.array([R[(k[0], k[1] - 2, k[2])] >= 0.5 for k in keys]),
        'HRRR-stations, lead 2': np.array([Hs[2][k] >= 0.48 for k in keys]),
    }
    out = {'n': len(keys), 'snow': int(y.sum()), 'dates': int(len(np.unique(day)))}
    print('| Call | Correct | Snow CSI | POD | FAR | Bias |\n|---|---|---|---|---|---|')
    for nm, c in calls.items():
        s = P3.scores(day, y, c); acc = PT.boot_share(day, c == y); out[nm] = {'correct': acc, **s}
        print(f"| {nm} | {PR.fmt(acc)} | {PR.fmt(s['csi'])} | {PR.fmt(s['pod'])} | {PR.fmt(s['far'])} | {s['bias']:.2f} |")
    print()
    for a, b in (('HRRR-stations, lead 0', 'Radar-based, lead 0'), ('HRRR-stations, lead 2', 'Radar-based, lead 2 (same station, no motion)')):
        d = P3.diff_boot(day, y, calls[a], calls[b]); v = PT.diff_acc(day, y.astype(int), calls[a].astype(int), calls[b].astype(int))
        out[f'{a} minus {b}'] = {'csi': d, 'correct': v}
        print(f'{a} minus {b}: snow CSI {d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}], correct {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]')
    agree = (calls['Radar-based, lead 0'] == calls['HRRR-stations, lead 0']).mean(); out['agree_lead0'] = float(agree)
    print(f'\nThe two calls agree at lead 0 on {agree:.1%} of rows.')
    out['seconds'] = round(time.time() - t0); print(f'{out["seconds"]} s')
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
