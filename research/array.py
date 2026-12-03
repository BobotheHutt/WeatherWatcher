import numpy as np, pandas as pd, itertools, json, sys, os
from load import load_all, S
KM = 111.2
def proj(meta, ids):
    lat0 = np.mean([meta[i]['lat'] for i in ids]); lon0 = np.mean([meta[i]['lon'] for i in ids])
    return {i: ((meta[i]['lon']-lon0)*np.cos(np.radians(lat0))*KM, (meta[i]['lat']-lat0)*KM) for i in ids}
def prep(d):
    idx = pd.date_range(d.index.min().floor('min'), d.index.max().ceil('min'), freq='1min')
    d = d.reindex(idx)
    d['p'] = d['p'].interpolate(limit=5)
    # QC: single-minute spikes (e.g. 109-125 kt next to a 16-21 kt gust) are sensor glitches; a 3-min median removes them
    # QC 2: a sustained wind cannot exceed its own gust, so w much larger than the reported gust is a bad reading
    d['w'] = d['w'].where(~((d['w'] > d['g'] + 8) & d['g'].notna()))
    d['w'] = d['w'].where(d['w'] < 150).rolling(3, center=True, min_periods=2).median()
    d['g'] = d['g'].where(d['g'] < 150).rolling(3, center=True, min_periods=2).median()
    d['gw'] = d[['g','w']].max(axis=1)
    return d
def detect_shocks(d, thr=1.0, wmin=18):
    p = d['p']; dp10 = p - p.shift(10); dp3 = p - p.shift(3)
    gw = d['gw']
    cand = dp10 >= thr
    out = []
    if not cand.any(): return out
    ts = cand[cand].index
    start = ts[0]; last = ts[0]; groups = []
    for t in ts[1:]:
        if (t - last).total_seconds() > 45*60: groups.append((start, last)); start = t
        last = t
    groups.append((start, last))
    for a, b in groups:
        seg = dp10[a:b]; peak = seg.idxmax()
        w0 = peak - pd.Timedelta(minutes=15); w1 = peak + pd.Timedelta(minutes=5)
        t_s = dp3[w0:w1].idxmax()
        gmax = gw[peak - pd.Timedelta(minutes=10): peak + pd.Timedelta(minutes=15)].max()
        prior = d['w'][peak - pd.Timedelta(minutes=45): peak - pd.Timedelta(minutes=15)].median()
        if np.isnan(gmax) or gmax < wmin: continue
        if not np.isnan(prior) and gmax - prior < 8: continue
        out.append({'t': t_s, 'dp10': float(seg.max()), 'gmax': float(gmax)})
    return out
def gust_targets(d, onset=30, peak=35, quiet=20):
    gw = d['gw']; out = []
    hi = gw >= onset
    if not hi.any(): return out
    cand_t = hi[hi].index; last_t = None
    for t in cand_t:
        if last_t is not None and (t - last_t).total_seconds() < 180*60: continue
        prior = gw[t - pd.Timedelta(minutes=30): t - pd.Timedelta(minutes=1)]
        if prior.notna().sum() < 20 or prior.max() > quiet: continue
        pk = gw[t: t + pd.Timedelta(minutes=30)].max()
        if pk < peak: continue
        out.append({'t': t, 'peak': float(pk)}); last_t = t
    return out
def fit_plane(pts):
    A = np.array([[1, x, y] for _, x, y in pts]); tt = np.array([t for t, _, _ in pts])
    sol, *_ = np.linalg.lstsq(A, tt, rcond=None)
    return sol
def ok_speed(sx, sy):
    s = np.hypot(sx, sy)
    if s < 1e-9: return False
    c = 1.0 / s
    return 0.3 <= c <= 2.5   # km/min -> 5..42 m/s
def best_fit(det, tol=5.0):
    # det: list of (t_min, x, y, station)
    n = len(det); best = None
    for tri in itertools.combinations(range(n), 3):
        pts = [(det[i][0], det[i][1], det[i][2]) for i in tri]
        A = np.array([[1, x, y] for _, x, y in pts])
        if abs(np.linalg.det(A)) < 2000: continue   # nearly collinear stations
        t0, sx, sy = np.linalg.solve(A, np.array([p[0] for p in pts]))
        if not ok_speed(sx, sy): continue
        inl = [i for i in range(n) if abs(det[i][0] - (t0 + sx*det[i][1] + sy*det[i][2])) <= tol]
        if len(inl) < 3: continue
        t0, sx, sy = fit_plane([(det[i][0], det[i][1], det[i][2]) for i in inl])
        if not ok_speed(sx, sy): continue
        inl = [i for i in range(n) if abs(det[i][0] - (t0 + sx*det[i][1] + sy*det[i][2])) <= tol]
        if len(inl) < 3: continue
        rms = np.sqrt(np.mean([(det[i][0] - (t0 + sx*det[i][1] + sy*det[i][2]))**2 for i in inl]))
        key = (len(inl), -rms)
        if best is None or key > best[0]: best = (key, (t0, sx, sy), inl)
    return best
def run(radius=300.0, tol=5.0, thr=1.0):
    meta, data = load_all()
    ids = sorted(data); xy = proj(meta, ids)
    prepped = {i: prep(data[i]) for i in ids}
    shocks = {i: detect_shocks(prepped[i], thr=thr) for i in ids}
    targets = {i: gust_targets(prepped[i]) for i in ids}
    ref = pd.Timestamp('2025-05-01', tz='UTC')
    mins = lambda t: (t - ref).total_seconds() / 60.0
    allsh = [(mins(s['t']), i, s) for i in ids for s in shocks[i]]
    allsh.sort(key=lambda z: z[0])
    print('stations', len(ids), '| shock detections', len(allsh), '| gust targets', sum(len(v) for v in targets.values()))
    dist = lambda a, b: np.hypot(xy[a][0]-xy[b][0], xy[a][1]-xy[b][1])
    # warnings: scan in time; at each detection time, form fit from detections of the last 3 h
    warnings = []; seen = set()
    for k, (tm, i, s) in enumerate(allsh):
        win = [(t, st, ss) for t, st, ss in allsh[:k+1] if tm - t <= 180]
        if len(win) < 3: continue
        # restrict to stations within radius of the newest detection's station
        win = [(t, st, ss) for t, st, ss in win if dist(st, i) <= radius]
        # unique stations: keep latest per station
        lastper = {}
        for t, st, ss in win: lastper[st] = (t, st, ss)
        win = sorted(lastper.values(), key=lambda z: z[0])
        if len(win) < 3: continue
        det = [(t, xy[st][0], xy[st][1], st) for t, st, _ in win]
        bf = best_fit(det, tol)
        if bf is None: continue
        _, (t0, sx, sy), inl = bf
        inl_st = {det[j][3] for j in inl}
        if i not in inl_st: continue      # the newest detection must be part of the fit (fresh warning)
        now = tm
        for T in ids:
            if T in inl_st or dist(T, i) > radius: continue
            tp = t0 + sx*xy[T][0] + sy*xy[T][1]
            if tp < now + 3 or tp > now + 150: continue
            key = (T, round(tp/20), tuple(sorted(inl_st)))
            if key in seen: continue
            seen.add(key)
            warnings.append({'T': T, 'now': now, 'tp': tp, 'lead': tp - now, 'n': len(inl_st),
                             'speed_ms': 1000/60.0/np.hypot(sx, sy), 'stations': ','.join(sorted(inl_st))})
    W = pd.DataFrame(warnings)
    # verification of warnings: did T see gust >= 25 kt (or shock) within +/-20 min of tp?
    def verify(row):
        d = prepped[row['T']]; tp = ref + pd.Timedelta(minutes=row['tp'])
        seg = d['gw'][tp - pd.Timedelta(minutes=20): tp + pd.Timedelta(minutes=20)]
        sh = [s for s in shocks[row['T']] if abs(mins(s['t']) - row['tp']) <= 20]
        return pd.Series({'gust25': bool(seg.max() >= 25) if seg.notna().any() else False, 'shock': len(sh) > 0,
                          'err': (mins(sh[0]['t']) - row['tp']) if sh else np.nan})
    if len(W): W = pd.concat([W, W.apply(verify, axis=1)], axis=1)
    # target recall: for each abrupt gust target, any warning for T with tp within +/-20 min of onset and issued >=5 min earlier
    rows = []
    for T in ids:
        for g in targets[T]:
            tt = mins(g['t'])
            cand = W[(W['T'] == T) & ((W['tp'] - tt).abs() <= 20) & (W['now'] <= tt - 5)] if len(W) else W
            has_shock = any(abs(mins(s['t']) - tt) <= 20 for s in shocks[T])
            if len(cand):
                c = cand.sort_values('now').iloc[0]
                rows.append({'T': T, 't': g['t'], 'peak': g['peak'], 'has_shock': has_shock, 'warned': True,
                             'lead': tt - c['now'], 'err': c['tp'] - tt, 'n': c['n']})
            else:
                rows.append({'T': T, 't': g['t'], 'peak': g['peak'], 'has_shock': has_shock, 'warned': False, 'lead': np.nan, 'err': np.nan, 'n': 0})
    E = pd.DataFrame(rows)
    return meta, W, E, shocks, targets
if __name__ == '__main__':
    meta, W, E, shocks, targets = run()
    W.to_csv(f'{S}/warnings.csv', index=False); E.to_csv(f'{S}/targets.csv', index=False)
    print('targets', len(E), '| with a pressure/wind shock at target itself:', int(E['has_shock'].sum()))
    print('warned targets:', int(E['warned'].sum()), f"({E['warned'].mean():.0%})")
    w = E[E['warned']]
    if len(w):
        print('lead min  median %.1f  p25 %.1f  p75 %.1f  max %.0f' % (w['lead'].median(), w['lead'].quantile(.25), w['lead'].quantile(.75), w['lead'].max()))
        print('timing error (pred-actual) min: median %.1f  mean abs %.1f' % (w['err'].median(), w['err'].abs().mean()))
    print('warnings issued:', len(W))
    if len(W):
        print('  verified by gust>=25kt within +/-20min: %.0f%%' % (100*W['gust25'].mean()))
        print('  verified by a detected shock within +/-20min: %.0f%%' % (100*W['shock'].mean()))
        print('  lead of warnings (min) median %.1f' % W['lead'].median())
