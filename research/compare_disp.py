"""Summary tables for displace.py results.

    python3 compare_disp.py FILE[,FILE] BASE 'method;method' [region]
CSI, FSS at 22 km and 92 km, POD, FAR, bias; gain over BASE with a bootstrap interval over dates.
"""
import os, sys, json, gzip, collections
import numpy as np

DATA = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
files, base, methods = sys.argv[1].split(','), sys.argv[2], sys.argv[3].split(';')
region = sys.argv[4] if len(sys.argv) > 4 else 'all'
res = {}
for f in files:
    path = f if os.path.exists(f) else os.path.join(DATA, f)
    res.update(json.load((gzip.open if path.endswith('.gz') else open)(path, 'rt'))['res'])
rows = collections.defaultdict(dict)
for k, v in res.items():
    m, L, reg, thr, day = k.split('|')
    rows[(m, int(L), reg, int(thr))][day] = np.array(v, dtype=float)

SHOW = (1, 2, 3, 6, 9, 12)


def agg(vals, sel=None):
    h, mi, fa, n, s5, r5, s21, r21 = np.sum([vals[d] for d in (sel if sel is not None else vals)], axis=0)
    div = lambda a, b: a / b if b else np.nan
    return dict(csi=div(h, h + mi + fa), pod=div(h, h + mi), far=div(fa, h + fa), bias=div(h + fa, h + mi),
                fss5=1 - div(s5, r5), fss21=1 - div(s21, r21))


rng = np.random.default_rng(3)
def boot(a, b, score, nb=2000):
    ds = sorted(set(a) & set(b)); o = []
    for _ in range(nb):
        s = list(rng.choice(ds, len(ds)))
        o.append(agg(a, s)[score] - agg(b, s)[score])
    return np.nanpercentile(o, [2.5, 50, 97.5])


allm = [base] + [m for m in methods if m != base]
for thr in (20, 30, 40):
    n = len(rows.get((base, 1, region, thr), {}))
    print(f'\n=== {thr} dBZ, region {region}, dates {n}: CSI / FSS 22 km / FSS 92 km by lead (hours) ===')
    print(f'{"method":46s}' + ''.join(f'{"L" + str(L):>19s}' for L in SHOW))
    for m in allm:
        if (m, 1, region, thr) not in rows:
            continue
        cells = []
        for L in SHOW:
            r = rows.get((m, L, region, thr))
            if not r:
                cells.append(f'{"-":>19s}'); continue
            a = agg(r); cells.append(f'  {a["csi"]:.3f} {a["fss5"]:.2f} {a["fss21"]:.2f}')
        print(f'{m:46s}' + ''.join(cells))
    print(f'--- POD / FAR / bias at 3 h and 9 h ---')
    for m in allm:
        if (m, 3, region, thr) not in rows:
            continue
        a, b = agg(rows[(m, 3, region, thr)]), agg(rows[(m, 9, region, thr)])
        print(f'{m:46s} 3h: {a["pod"]:.2f} {a["far"]:.2f} {a["bias"]:.2f}   9h: {b["pod"]:.2f} {b["far"]:.2f} {b["bias"]:.2f}')

for score in ('csi', 'fss21'):
    print(f'\n--- gain over {base} in {score} at 30 dBZ, region {region}, median [95% interval] ---')
    for m in methods:
        if m == base or (m, 1, region, 30) not in rows:
            continue
        cells = []
        for L in (1, 2, 3, 6, 12):
            lo, md, hi = boot(rows[(m, L, region, 30)], rows[(base, L, region, 30)], score)
            cells.append(f'L{L}: {md:+.3f} [{lo:+.3f},{hi:+.3f}]')
        print(f'{m:46s}' + '  '.join(cells))
