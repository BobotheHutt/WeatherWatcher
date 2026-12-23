#!/usr/bin/env python3
"""How strong the rain is at the place (the written "light, moderate, heavy" now and the solid bars of the 90-minute strip): the strongest 1 km cell of the 4 x 4 block around it, as until 2026-12-23, against
values for the spot itself. docs/RESEARCH.md 55. The truth is the MRMS composite of the moment at 1 km, at random spots with echo; the forecast to 30 and 60 minutes is the nowcast's own, with each kind of value
carried along. The value is chosen on the 8th and 22nd of the months of 2025, and scored once on the 15th.

    python research/spotdbz.py dev|test OUT.json"""
import concurrent.futures as cf, datetime as dt, json, os, sys
import numpy as np, cv2
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'pipeline'))
import nowcast as N

LEADS, KINDS = (30, 60), ('block max', 'block mean', 'block median', '6th strongest', '4th strongest')
B = lambda v: np.clip(v, 0, 95).reshape(875, 4, 1750, 4).transpose(0, 2, 1, 3).reshape(875, 1750, 16)


def fields(v):
    b = np.sort(B(v), -1); return {'block max': np.rint(b[..., -1]), 'block mean': b.mean(-1), 'block median': b[..., 7:9].mean(-1), '6th strongest': b[..., -6], '4th strongest': b[..., -4]}


def case(a):
    """one moment -> {kind: {lead: 3 x 3 counts, written level by true level, for rain's thresholds and for snow's}}"""
    cv2.setNumThreads(1); d, h = a; t0 = dt.datetime.combine(d, dt.time(h)); K = {N.key_time(k): k for k in N.list_day(d)}
    if h == 23: K.update({N.key_time(k): k for k in N.list_day(d + dt.timedelta(days=1))})
    def at(m):
        t = t0 + dt.timedelta(minutes=m); c = min(K, key=lambda x: abs((x - t).total_seconds())); return N.raw(K[c]) if abs((c - t).total_seconds()) < 150 else None
    try: V = {m: at(m) for m in (-10, 0, *LEADS)}
    except Exception as e: return a, repr(e)[:80]
    if any(v is None for v in V.values()): return a, 'missing'
    now, was = fields(V[0]), np.rint(B(V[-10]).max(-1)); fc, flow, maps = N.forecast(was.astype(np.float32), now['block max'].astype(np.float32), LEADS); rng = np.random.default_rng(d.toordinal() + h); out = {}
    j, i = rng.integers(0, 3500, 1500000), rng.integers(0, 7000, 1500000)
    for L in (0, *LEADS):
        f = {}
        for k, z in now.items():
            if L == 0: f[k] = z; continue
            m = cv2.remap(z.astype(np.float32), *maps[L], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0); f[k] = N.prob_match(cv2.GaussianBlur(m, (0, 0), N.C_BLUR * L), m)
        tr = V[L][j, i]; wet = (tr >= 10) & (f['block max'][j // 4, i // 4] >= 10); T = tr[wet]
        for k, z in f.items():
            q = z[j[wet] // 4, i[wet] // 4]
            if k == 'block max': q = np.floor(q / 5) * 5      # as published
            for nm, (lo, hi) in (('rain', (30, 40)), ('snow', (20, 30))):
                lv = lambda x: (x >= lo).astype(int) + (x >= hi); out.setdefault(k, {})[f'{nm} {L}'] = np.bincount(lv(q) * 3 + lv(T), minlength=9).tolist()
    return a, out


def main():
    days = [dt.date(2025, m, d) for m in range(1, 13) for d in ((8, 22) if sys.argv[1] == 'dev' else (15,))]; R = {}
    jobs = [(d, h) for d in days for h in ((21,) if sys.argv[1] == 'dev' else (3, 21))]
    with cf.ProcessPoolExecutor(4) as ex:
        for (d, h), o in ex.map(case, jobs): R[f'{d} {h:02d}Z'] = o; print(d, h, o if isinstance(o, str) else 'ok', flush=True)
    json.dump(R, open(sys.argv[2], 'w')); C = {k: v for k, v in R.items() if not isinstance(v, str)}; rng = np.random.default_rng(1); names = list(C); pick = rng.integers(0, len(names), (4000, len(names)))
    for part, sel in (('all', names), ('May to September', [n for n in names if 5 <= int(n[5:7]) <= 9])):
        for w in ('rain 0', 'rain 30', 'rain 60', 'snow 0', 'snow 60'):
            print(f'--- {part}, {w} min, {len(sel)} moments')
            A = {k: np.array([C[n][k][w] for n in sel], float).reshape(-1, 3, 3) for k in KINDS}; right = lambda x: 100 * np.trace(x) / x.sum()
            for k in KINDS:
                x = A[k].sum(0); s = f'{k:14s} right word {right(x):.1f}%, too strong {100 * np.tril(x, -1).sum() / x.sum():.1f}%, too weak {100 * np.triu(x, 1).sum() / x.sum():.1f}%; heavy said / real {x[2].sum() / max(1, x[:, 2].sum()):.2f}, heavy said and real {100 * x[2, 2] / max(1, x[2].sum()):.0f}%, real heavy caught {100 * x[2, 2] / max(1, x[:, 2].sum()):.0f}%'
                if k != 'block max' and part == 'all': g = [right(A[k][p].sum(0)) - right(A['block max'][p].sum(0)) for p in pick]; s += '; right word more by %.1f [%.1f, %.1f]' % (right(x) - right(A['block max'].sum(0)), *np.percentile(g, [2.5, 97.5]))
                print(s)


if __name__ == '__main__': main()
