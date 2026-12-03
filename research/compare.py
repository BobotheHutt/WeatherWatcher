import os
DATA = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
import json, sys, numpy as np, collections
files = sys.argv[1].split(','); base = sys.argv[2]; methods = sys.argv[3].split(';'); res = {}; times = {}
for f in files:
    R = json.load(open(os.path.join(DATA, f))); res.update(R['res']); times.update(R['times'])
rows = collections.defaultdict(dict)
for k, v in res.items():
    m, L, reg, thr, day = k.split('|'); rows[(m, int(L), reg, int(thr))][day] = v
def agg(vals, sel=None):
    a = np.sum([vals[d] for d in (sel or vals)], axis=0); h, mi, fa, n, s, r = a
    return (h / (h + mi + fa) if (h + mi + fa) else np.nan, h / (h + mi) if (h + mi) else np.nan, fa / (h + fa) if (h + fa) else np.nan, (h + fa) / (h + mi) if (h + mi) else np.nan, 1 - s / r if r else np.nan)
rng = np.random.default_rng(3)
def boot(a, b, nb=1500):
    ds = sorted(set(a) & set(b)); o = []
    for _ in range(nb):
        s = list(rng.choice(ds, len(ds))); o.append(agg(a, s)[0] - agg(b, s)[0])
    return np.nanpercentile(o, [2.5, 50, 97.5])
print('seconds/issue:', {m: round(float(np.mean(t)), 2) for m, t in times.items() if t and (m in methods or m == base)})
for thr in (30, 40):
    print(f'\n--- {thr} dBZ: CSI (FSS@22km) ---   dates: {len(rows[(base, 60, "all", thr)])}')
    print(f'{"method":28s}' + ''.join(f'  L{L:<3d}          ' for L in (15, 30, 60, 90)))
    for m in [base] + methods:
        if (m, 60, 'all', thr) not in rows: continue
        print(f'{m:28s}' + ''.join(f'  {agg(rows[(m, L, "all", thr)])[0]:.3f} ({agg(rows[(m, L, "all", thr)])[4]:.3f})' for L in (15, 30, 60, 90)))
print('\n--- gain over', base, ' CSI @30dBZ, bootstrap 95% interval ---')
for m in methods:
    if (m, 60, 'all', 30) not in rows: continue
    print(f'{m:28s}' + '   '.join(f'L{L}: {boot(rows[(m, L, "all", 30)], rows[(base, L, "all", 30)])[1]:+.3f} [{boot(rows[(m, L, "all", 30)], rows[(base, L, "all", 30)])[0]:+.3f},{boot(rows[(m, L, "all", 30)], rows[(base, L, "all", 30)])[2]:+.3f}]' for L in (30, 60, 90)))
print('\n--- bias / FAR / POD @30dBZ lead 60 ---')
for m in [base] + methods:
    if (m, 60, 'all', 30) not in rows: continue
    c = agg(rows[(m, 60, 'all', 30)]); print(f'{m:28s} POD {c[1]:.2f}  FAR {c[2]:.2f}  bias {c[3]:.2f}')
print('\n--- WEST only, CSI @30dBZ lead 60/90 ---')
for m in [base] + methods:
    if (m, 60, 'west', 30) not in rows: continue
    print(f'{m:28s} {agg(rows[(m, 60, "west", 30)])[0]:.3f}  {agg(rows[(m, 90, "west", 30)])[0]:.3f}')
