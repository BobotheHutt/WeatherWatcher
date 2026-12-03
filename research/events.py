import importlib.util, os, sys, pandas as pd, numpy as np, itertools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from load import S
spec = importlib.util.spec_from_file_location('arr', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'array.py')); A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
meta, data = A.load_all(); ids = sorted(data); xy = A.proj(meta, ids)
prepped = {i: A.prep(data[i]) for i in ids}
ref = pd.Timestamp('2025-05-01', tz='UTC'); mins = lambda t: (t - ref).total_seconds()/60.0
shocks = {i: A.detect_shocks(prepped[i]) for i in ids}
allsh = sorted([(mins(s['t']), i, s) for i in ids for s in shocks[i]], key=lambda z: z[0])
dist = lambda a, b: np.hypot(xy[a][0]-xy[b][0], xy[a][1]-xy[b][1])
print('shock detections:', len(allsh), '| stations with >=1:', len({i for _, i, _ in allsh}))
print('dp10 (hPa) of detections: median %.2f  max %.2f | gust at detection median %.0f kt' % (np.median([s['dp10'] for *_, s in allsh]), max(s['dp10'] for *_, s in allsh), np.median([s['gmax'] for *_, s in allsh])))
# cluster detections: chain within 120 min and 300 km
clusters = []
for tm, i, s in allsh:
    placed = False
    for c in clusters:
        if any(abs(tm - t2) <= 120 and dist(i, i2) <= 300 for t2, i2, _ in c) and i not in {x[1] for x in c}:
            c.append((tm, i, s)); placed = True; break
    if not placed: clusters.append([(tm, i, s)])
sizes = [len(c) for c in clusters]
print('clusters:', len(clusters), '| sizes >=3:', sum(1 for z in sizes if z >= 3), '| >=4:', sum(1 for z in sizes if z >= 4), '| max', max(sizes))
rows = []
for c in clusters:
    if len(c) < 4: continue
    det_all = [(t, xy[i][0], xy[i][1], i) for t, i, _ in sorted(c)]
    bf = A.best_fit(det_all, tol=6.0)
    if bf is None: continue
    inl_ids = {det_all[j][3] for j in bf[2]}
    # causal prediction of each member using only detections >=3 min earlier
    for t, i, s in sorted(c):
        prior = [(tt, xx, yy, ii) for tt, xx, yy, ii in det_all if ii != i and tt <= t - 3]
        if len(prior) < 3: continue
        b2 = A.best_fit(prior, tol=6.0)
        if b2 is None: continue
        t0, sx, sy = b2[1]; used = [prior[j] for j in b2[2]]
        tp = t0 + sx*xy[i][0] + sy*xy[i][1]
        now = max(u[0] for u in used)
        if tp < now: continue
        rows.append({'station': i, 'event_t': str(ref + pd.Timedelta(minutes=min(x[0] for x in c)))[:16], 'n_event': len(c), 'in_main_fit': i in inl_ids,
                     'err_min': tp - t, 'lead_min': t - now, 'speed_ms': 1000/60/np.hypot(sx, sy), 'dp10': s['dp10']})
R = pd.DataFrame(rows)
R.to_csv(os.path.join(S, 'loo.csv'), index=False)
print('events with >=4 stations and a valid plane-wave fit:', R['event_t'].nunique() if len(R) else 0, '| causal predictions:', len(R))
if len(R):
    print('timing error (predicted - actual) min: median %+.1f | mean abs %.1f | within 5 min: %.0f%% | within 10 min: %.0f%%' % (R['err_min'].median(), R['err_min'].abs().mean(), 100*(R['err_min'].abs()<=5).mean(), 100*(R['err_min'].abs()<=10).mean()))
    print('lead time (min before arrival): median %.0f  p25 %.0f  p75 %.0f  max %.0f' % (R['lead_min'].median(), R['lead_min'].quantile(.25), R['lead_min'].quantile(.75), R['lead_min'].max()))
    print('front speed m/s: median %.0f  range %.0f-%.0f' % (R['speed_ms'].median(), R['speed_ms'].min(), R['speed_ms'].max()))
    print(R.sort_values('event_t').round(1).to_string(index=False))
# base rate of gust >= 25 kt in a random 40-min window
tot = 0; hit = 0
for i in ids:
    g = prepped[i]['gw']; ok = g.notna()
    roll = g.rolling(40, min_periods=30).max()
    sel = roll.dropna()
    tot += len(sel); hit += int((sel >= 25).sum())
print('base rate: P(gust >= 25 kt in a random 40-min window at a random station) = %.1f%%' % (100*hit/tot))
