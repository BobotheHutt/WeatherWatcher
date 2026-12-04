"""Is the 1 km forecast of the smooth loop at least as good as the 4.4 km forecast the site shows? (docs/RESEARCH.md)

Both use the same motion and trajectories (pipeline/nowcast.py). The 4.4 km forecast moves the 4 x 4 maximum of the newest scan,
the 1 km one moves the scan itself (pipeline/fine.py); both are blurred with lead time and probability matched in the same way.
Scored against the real scan at full resolution (0.01 degrees, about 1 km); the 4.4 km forecast is spread over its 4 x 4 cells.

    python3 fine_fc.py dev        # the 8th and 22nd of each month of 2025, issued 21:00 UTC
    python3 fine_fc.py A          # held out: the 15th (use once)
"""
import sys, os, json, datetime as dt, multiprocessing as mp
import numpy as np, cv2
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import nowcast as N, fine as FN
from morph import list_day, ktime, load

SET = sys.argv[1] if len(sys.argv) > 1 else 'dev'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results', f'finefc_{SET}.json')
LEADS = (10, 30, 60, 90)


def scores(f, t):
    out = {}
    for th in (20, 30, 40):
        a, b = f >= th, t >= th
        h, fa, mi = int((a & b).sum()), int((a & ~b).sum()), int((~a & b).sum())
        out[f'h{th}'], out[f'f{th}'], out[f'm{th}'] = h, fa, mi
    a, b = (f >= 30).astype(np.float32), (t >= 30).astype(np.float32)
    for w in (5, 25):
        pa, pb = cv2.blur(a, (w, w)), cv2.blur(b, (w, w))
        out[f'fss{w}_n'] = float(((pa - pb) ** 2).sum()); out[f'fss{w}_d'] = float((pa ** 2).sum() + (pb ** 2).sum())
    return out


def case(d):
    cache = os.path.join(os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')), 'finefc', f'{d}.json')
    if os.path.exists(cache):
        return json.load(open(cache))
    res = case_run(d)
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    json.dump(res, open(cache, 'w'))
    return res


def case_run(d):
    cv2.setNumThreads(1)
    keys = {ktime(k): k for k in list_day(d)}
    ts = sorted(keys)
    near = lambda m: min(ts, key=lambda x: abs((x - m).total_seconds()))
    t0 = near(dt.datetime(d.year, d.month, d.day, 21, 0)); tp = near(t0 - dt.timedelta(minutes=10))
    cur, prev = load(keys[t0]), load(keys[tp])
    c4, p4 = N.pooled(cur), N.pooled(prev)
    fc4, flow, maps = N.forecast(p4, c4, LEADS)
    h, w = c4.shape
    gx4, gy4 = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    GX, GY = np.meshgrid(np.arange(7000, dtype=np.float32), np.arange(3500, dtype=np.float32))
    res = []
    for L in LEADS:
        tv = near(t0 + dt.timedelta(minutes=L))
        if abs((tv - t0).total_seconds() / 60 - L) > 1.5:
            continue
        truth = load(keys[tv])
        px, py = maps[L]
        dx = cv2.resize(px - gx4, (7000, 3500), interpolation=cv2.INTER_LINEAR)
        dy = cv2.resize(py - gy4, (7000, 3500), interpolation=cv2.INTER_LINEAR)
        f1 = cv2.remap(cur, GX + 4 * dx, GY + 4 * dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        s = N.C_BLUR * L * 4
        f1 = FN.prob_match_fast(cv2.GaussianBlur(f1, (0, 0), s), f1)
        f4 = np.repeat(np.repeat(fc4[L], 4, axis=0), 4, axis=1)
        res.append({'date': str(d), 'lead': L, 'fine': scores(f1, truth), 'coarse': scores(f4, truth)})
    print(d, len(res), flush=True)
    return res


def csi(rows, m, th):
    h = sum(r[m][f'h{th}'] for r in rows); f = sum(r[m][f'f{th}'] for r in rows); mi = sum(r[m][f'm{th}'] for r in rows)
    return h / max(1, h + f + mi), h / max(1, h + mi), f / max(1, h + f), (h + f) / max(1, h + mi)


if __name__ == '__main__':
    days = (8, 22) if SET == 'dev' else (15,)
    dates = [dt.date(2025, m, dd) for m in range(1, 13) for dd in days]
    with mp.Pool(3) as pool:
        rows = [r for rs in pool.map(case, dates) for r in rs]
    json.dump(rows, open(OUT, 'w'))
    rng = np.random.default_rng(0)
    for L in LEADS:
        sub = [r for r in rows if r['lead'] == L]
        dts = sorted({r['date'] for r in sub})
        print(f'\nlead {L} min, {len(dts)} dates')
        for th in (20, 30, 40):
            for m in ('coarse', 'fine'):
                c, pod, far, bias = csi(sub, m, th)
                print(f'  {th} dBZ {m:6s} CSI {c:.3f}  POD {pod:.3f}  FAR {far:.3f}  bias {bias:.2f}')
            diffs = []
            for _ in range(2000):
                pick = rng.choice(dts, len(dts)); rs = [r for d in pick for r in sub if r['date'] == d]
                diffs.append(csi(rs, 'fine', th)[0] - csi(rs, 'coarse', th)[0])
            print(f'  {th} dBZ CSI fine - coarse {csi(sub, "fine", th)[0] - csi(sub, "coarse", th)[0]:+.3f}  95% {np.percentile(diffs, 2.5):+.3f} to {np.percentile(diffs, 97.5):+.3f}')
        for wdw in (5, 25):
            for m in ('coarse', 'fine'):
                n = sum(r[m][f'fss{wdw}_n'] for r in sub); dd = sum(r[m][f'fss{wdw}_d'] for r in sub)
                print(f'  FSS 30 dBZ {wdw} km {m:6s} {1 - n / max(1e-9, dd):.3f}')
