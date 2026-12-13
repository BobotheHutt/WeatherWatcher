"""Western snow checks for the learned precipitation estimate (RESEARCH.md section 18).

Same station-hours, inputs and cross-validation as premise_p3.py (5 station groups x 2 date groups; each part predicted by a model trained
on other stations and other dates; thresholds chosen on the training part only). Run on the winter development dates (WW_DATES).
Scored group: west of 105 W, station reports snow or no precipitation (as in premise_p3.py).

1. Recent radar and satellite cloud inputs: the same model with and without them, paired difference.
2. A separate threshold for the West, chosen on the western training rows.
3. Staffed and automated stations scored separately.
4. Stations that never report precipitation on any date (likely without a working present-weather sensor).
5. False alarms by condition: for each condition, its share of the "precipitating" calls, the false-alarm ratio within it, and its share
   of all false alarms. Conditions overlap.
    WW_DATES=$WW_DATA/premise/dates_winter.txt python3 premise_west.py [--json OUT]
"""
import sys, json, time
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import premise_report as PR
import premise_p3 as P3


def cv(F, y, gst, gd, west):
    """raw probability, national threshold and western threshold per row (both chosen on the training part)"""
    prob = np.full(len(y), np.nan); th_all = np.full(len(y), np.nan); th_w = np.full(len(y), np.nan)
    ths = np.linspace(0.1, 0.8, 29)
    def best(yy, pp):
        c = [(yy & (pp >= t)).sum() / max((yy | (pp >= t)).sum(), 1) for t in ths]
        return ths[int(np.argmax(c))]
    for g in range(5):
        for h in range(2):
            te = (gst == g) & (gd == h); tr = (gst != g) & (gd != h)
            m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0)
            m.fit(F[tr], y[tr])
            ptr = m.predict_proba(F[tr])[:, 1]
            th_all[te] = best(y[tr], ptr); th_w[te] = best(y[tr][west[tr]], ptr[west[tr]])
            prob[te] = m.predict_proba(F[te])[:, 1]
            print(f'  fold {g},{h}: threshold {th_all[te][0]:.2f}, West {th_w[te][0]:.2f}', flush=True)
    return prob, th_all, th_w


def table(rows, day, y):
    print('| Rule | Station-hours | Reports | CSI | POD | FAR | Bias |'); print('|---|---|---|---|---|---|---|')
    out = {}
    for nm, g, d in rows:
        s = P3.scores(day[g], y[g], d[g]); out[nm] = dict(s, n=int(g.sum()), reports=int(y[g].sum()))
        print(f"| {nm} | {g.sum()} | {y[g].sum()} | {PR.fmt(s['csi'])} | {PR.fmt(s['pod'])} | {PR.fmt(s['far'])} | {s['bias']:.2f} |")
    return out


def main():
    t0 = time.time()
    X, feats, F = P3.dataset(True, True)
    y = X['precip'].astype(bool); day = X['day']
    sids = np.unique(X['sid']); rng = np.random.default_rng(42)          # the same groups as premise_p3.py
    sg = dict(zip(sids, rng.integers(0, 5, len(sids)))); gst = np.array([sg[s] for s in X['sid']])
    days = np.unique(day); dg = dict(zip(days, np.arange(len(days)) % 2)); gd = np.array([dg[d] for d in day])
    west = X['lon'] < -105
    snow = y & (X['type'] == 'snow')
    G = west & ~(y & ~snow)                                               # West, snow reported or none
    print(f'{len(y)} station-hours, {len(days)} dates; West snow-or-none: {G.sum()} station-hours, {y[G].sum()} snow reports\n')
    out = {'n': int(len(y)), 'dates': days.tolist(), 'west_group_n': int(G.sum()), 'west_group_reports': int(y[G].sum())}

    print('Model without the recent radar and satellite inputs')
    base = [i for i, f in enumerate(feats) if not f.startswith('x_')]
    p0, t0a, t0w = cv(F[:, base], y, gst, gd, west)
    print('Model with them')
    p1, t1a, t1w = cv(F, y, gst, gd, west)
    d0, d1, d1w = p0 >= t0a, p1 >= t1a, p1 >= t1w
    flag = X['flag'] > 0

    print('\n1-2. Inputs and threshold (West, snow reported or none)')
    out['inputs_threshold'] = table([('MRMS flag shows precipitation', G, flag), ('Learned, without recent radar and satellite', G, d0),
                                     ('Learned, with them', G, d1), ('Learned, with them, western threshold', G, d1w)], day, y)
    out['diffs'] = {}
    for nm, g, a, b in (('With minus without the new inputs, West snow-or-none', G, d1, d0),
                        ('With minus without the new inputs, all station-hours', np.ones_like(y), d1, d0),
                        ('Western threshold minus national, West snow-or-none', G, d1w, d1),
                        ('Western threshold minus national, all West station-hours', west, d1w, d1)):
        v = P3.diff_boot(day[g], y[g], a[g], b[g]); out['diffs'][nm] = v
        print(f'CSI, {nm}: {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]')

    print('\n3. Staffed and automated stations (West, snow reported or none; learned with the new inputs, national threshold)')
    auto = X['auto'].astype(bool)
    out['staffed_auto'] = table([('Staffed: MRMS flag', G & ~auto, flag), ('Staffed: learned', G & ~auto, d1),
                                 ('Automated: MRMS flag', G & auto, flag), ('Automated: learned', G & auto, d1)], day, y)

    print('\n4. Stations that never report precipitation on any of the dates')
    nrep = {}
    for s, p in zip(X['sid'], y):
        nrep[s] = nrep.get(s, 0) + int(p)
    silent = np.array([nrep[s] == 0 for s in X['sid']])
    ws = np.unique(X['sid'][west]); wsil = [s for s in ws if nrep[s] == 0]
    fa = G & d1 & ~y
    print(f'West stations: {len(ws)}; never report precipitation: {len(wsil)}; their share of western false alarms: '
          f'{100 * (fa & silent).sum() / max(fa.sum(), 1):.0f}% (share of western snow-or-none station-hours {100 * (G & silent).sum() / G.sum():.0f}%)')
    out['silent'] = {'west_stations': int(len(ws)), 'west_silent': int(len(wsil)), 'fa_share': float((fa & silent).sum() / max(fa.sum(), 1))}
    out['without_silent'] = table([('Learned, all stations', G, d1), ('Learned, without stations that never report', G & ~silent, d1),
                                   ('MRMS flag, without stations that never report', G & ~silent, flag)], day, y)

    print('\n5. False alarms by condition (West, snow reported or none; learned with the new inputs, national threshold)')
    yes = G & d1; nfa = fa.sum()
    cond = {
        'Station remarks show precipitation earlier in the hour': X['earlier'].astype(bool),
        'Satellite: clear (cloud probability < 0.5)': X['x_cprob'] < 0.5,
        'Satellite: cloud top liquid or clear (phase 0-1)': X['x_phase'] <= 1,
        'Radar beam at the station >= 3 km above it': X['beam'] >= 3,
        'Radar at the point < 5 dBZ': X['zat'] < 5,
        'Radar at the point >= 20 dBZ': X['zat'] >= 20,
        'No neighbor within 100 km reports precipitation': X['nb_p100'] == 0,
        'A neighbor within 100 km reports snow': X['nb_s100'] > 0,
        'HRRR shows no precipitation': X['h_prate'] <= 0,
        'Surface wet-bulb above 1 C': X['wbt'] > 1,
        'Automated station': auto,
        'Station never reports precipitation': silent,
    }
    print(f'All "precipitating" calls: {yes.sum()}; false alarms: {nfa} (FAR {100 * nfa / max(yes.sum(), 1):.0f}%)')
    print('| Condition | Share of calls | FAR within | Share of false alarms |'); print('|---|---|---|---|')
    out['conditions'] = {}
    for nm, c in cond.items():
        c = np.asarray(c, bool); k = yes & c
        r = (k.sum() / max(yes.sum(), 1), (fa & c).sum() / max(k.sum(), 1), (fa & c).sum() / max(nfa, 1)); out['conditions'][nm] = r
        print(f'| {nm} | {100 * r[0]:.0f}% | {100 * r[1]:.0f}% | {100 * r[2]:.0f}% |')
    near = fa & X['earlier'].astype(bool)
    print(f'\nIf false alarms with precipitation earlier in the hour counted as hits: West snow-or-none CSI '
          f'{(G & d1 & y).sum() / (G & (d1 | y)).sum():.3f} -> {((G & d1 & y) | near).sum() / (G & (d1 | y)).sum():.3f}')

    print('\n6. Snow scored by type over all western station-hours')
    print('The group above drops rain reports but keeps the estimate\'s calls in warm air, so a correct rain call at a station that reported')
    print('nothing counts as a false alarm, and one at a station that reported rain disappears. Here the event is "the station reports snow"')
    print('at every western station-hour, and a snow call is a precipitation call where the surface wet-bulb is at or below 1 C (HRRR')
    print('categorical snow where the wet-bulb is missing). A snow call at a station reporting rain is a false alarm.')
    wb = X['wbt']; cold = np.where(np.isnan(wb), X['h_csnow'] > 0, wb <= 1)
    ys = snow
    ok = ~silent; ear = X['earlier'].astype(bool)
    rows6 = [('MRMS flag shows snow', west, X['fsnow'] > 0), ('Learned, snow call', west, d1 & cold),
             ('Learned, snow call, without stations that never report', west & ok, d1 & cold)]
    out['snow_by_type'] = table(rows6, day, ys)
    hit = west & ok & d1 & cold & ys; fa6 = west & ok & d1 & cold & ~ys; miss = west & ok & ~(d1 & cold) & ys
    near6 = fa6 & ear
    print(f'Without stations that never report, counting calls with precipitation earlier in the hour as hits: CSI '
          f'{hit.sum() / (hit | fa6 | miss).sum():.3f} -> {(hit | near6).sum() / (hit | fa6 | miss).sum():.3f}')
    v = P3.diff_boot(day[west], ys[west], (d1 & cold)[west], (X['fsnow'] > 0)[west]); out['snow_by_type_diff'] = v
    print(f'CSI, learned snow call minus MRMS snow flag, all western station-hours: {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]')
    print('False alarms of the snow call, what the station reported instead:')
    fb = west & d1 & cold & ~ys
    for nm, c in (('rain or other precipitation', fb & y), ('nothing, station never reports precipitation', fb & ~y & silent),
                  ('nothing, remarks show precipitation earlier in the hour', fb & ~y & ~silent & ear),
                  ('nothing, otherwise', fb & ~y & ~silent & ~ear)):
        print(f'  {nm}: {100 * c.sum() / max(fb.sum(), 1):.0f}%')
    np.savez_compressed(PR.D + '/west_pred.npz', p0=p0, p1=p1, t0a=t0a, t1a=t1a, t1w=t1w, sid=X['sid'], day=day, hour=X['hour'])

    out['seconds'] = round(time.time() - t0)
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
