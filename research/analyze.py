import os
DATA = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
import json, numpy as np, collections
R = json.load(open(os.path.join(DATA, 'results.json'))); res = R['res']; times = R['times']
rows = collections.defaultdict(dict)   # (m,L,reg,thr) -> day -> vals
for k, v in res.items():
    m, L, reg, thr, day = k.split('|'); rows[(m, int(L), reg, int(thr))][day] = v
days = sorted({d for r in rows.values() for d in r})
def agg(vals, sel=None):
    a = np.sum([vals[d] for d in (sel or vals)], axis=0); h, mi, fa, n, s, r = a
    csi = h / (h + mi + fa) if (h + mi + fa) else np.nan
    pod = h / (h + mi) if (h + mi) else np.nan
    far = fa / (h + fa) if (h + fa) else np.nan
    bias = (h + fa) / (h + mi) if (h + mi) else np.nan
    fss = 1 - s / r if r else np.nan
    return csi, pod, far, bias, fss, int(n)
methods = ['persist', 'dis4', 'dis2', 'fb4', 'dis4s']
print('seconds per issue (flow + 4 advections):', {m: round(float(np.mean(t)), 3) for m, t in times.items() if t})
print('issue times scored:', len(times['persist']), '| dates with data:', len(days))
for thr in (20, 30, 40):
    print(f'\n=== threshold {thr} dBZ, whole US  (CSI | FSS@~22km)  [observed-event pixels pooled: {agg(rows[("persist",30,"all",thr)])[5]}] ===')
    print('method   ' + ''.join(f'  lead{L:>3}min     ' for L in (15, 30, 60, 90)))
    for m in methods:
        line = f'{m:8s}'
        for L in (15, 30, 60, 90):
            c = agg(rows[(m, L, 'all', thr)]); line += f'  {c[0]:.3f} | {c[4]:.3f}  '
        print(line)
print('\n=== POD / FAR / bias at 30 dBZ, lead 60 min (whole US) ===')
for m in methods:
    c = agg(rows[(m, 60, 'all', 30)]); print(f'{m:8s} POD {c[1]:.2f}  FAR {c[2]:.2f}  bias {c[3]:.2f}')
print('\n=== West (<105W) vs East, 30 dBZ, CSI at lead 30/60/90: persistence vs dis4 ===')
for reg in ('west', 'east'):
    for m in ('persist', 'dis4'):
        print(reg, f'{m:8s}', ' '.join(f'{agg(rows[(m, L, reg, 30)])[0]:.3f}' for L in (30, 60, 90)), '| obs px', agg(rows[(m, 60, reg, 30)])[5])
# bootstrap over dates: delta CSI vs persistence
rng = np.random.default_rng(1)
def boot(m, L, thr, reg='all', nb=2000):
    a = rows[(m, L, reg, thr)]; b = rows[('persist', L, reg, thr)]; ds = sorted(set(a) & set(b)); out = []
    for _ in range(nb):
        s = list(rng.choice(ds, len(ds)));
        out.append(agg(a, s)[0] - agg(b, s)[0])
    return np.nanpercentile(out, [2.5, 50, 97.5])
print('\n=== bootstrap over dates: CSI gain over persistence (2.5% / median / 97.5%) ===')
for m in ('dis4', 'dis2', 'fb4', 'dis4s'):
    for L in (30, 60, 90):
        lo, md, hi = boot(m, L, 30); print(f'{m:6s} lead {L:2d} min @30dBZ: {lo:+.3f} / {md:+.3f} / {hi:+.3f}')
print('\n=== dis2 vs dis4 (does the finer grid pay?) CSI gain, lead 60 @30dBZ ===')
a = rows[('dis2', 60, 'all', 30)]; b = rows[('dis4', 60, 'all', 30)]
ds = sorted(set(a) & set(b)); out = [agg(a, list(rng.choice(ds, len(ds))))[0] - agg(b, list(rng.choice(ds, len(ds))))[0] for _ in range(1)]
sel = []
outs = []
for _ in range(2000):
    s = list(rng.choice(ds, len(ds))); outs.append(agg(a, s)[0] - agg(b, s)[0])
print('dis2 - dis4: %+.3f / %+.3f / %+.3f' % tuple(np.nanpercentile(outs, [2.5, 50, 97.5])))
