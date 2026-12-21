"""The amount of a dry radar hour (REDESIGN section 3 rule 5, step 5b; RESEARCH.md 48): an hour of the radar part drawn dry at the place
shows a chance below the NBM's (its fit, RESEARCH 34, 36, 47) but the NBM's expected amount. Is the amount better scaled to the chance?

Stored files only: the T10 run files (the hours H+1 to H+5 drawn wet or dry with their fitted chance, RESEARCH 37), the T9 fields (the
stations), the NBM 1-hour amounts (t4.py fetch) and chances (t10.py fetch) of the run the timeline holds (t10.run_at), the measured hourly
amounts (t3.py). The current hour's chance is research/h0.py's fit (RESEARCH 47).

Rows: each station covered at the issue, each hour from the issue's hour to H+5 drawn dry with a fitted chance, NBM amount and chance and a
measured amount. Candidates, fixed before scoring (no fitting):
  nbm      the NBM hour's amount (as the timeline now)
  scaled   nbm x (our chance / NBM chance) where the NBM chance is 1% or more, else nbm
  down     as scaled but never above nbm
Scored on the held-out dates (the 15th): mean absolute error of the hour, of the sum over the dry radar hours of an issue at a station,
the ratio of totals (bias), and how often an amount of 0.01 in or more is shown (rounded to hundredths) where under 0.01 in fell and
the reverse; 95% intervals over resampled dates.

    python3 scale.py          -> results/scale.json
"""
import sys, os, json, glob, datetime as dt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t3, t9, t10

H0 = (-2.3121, 0.6533, 2.7148)                         # research/h0.py fit (RESEARCH 47)
OUT = os.path.join(HERE, 'results', 'scale.json')


def rows():
    ids = [s['id'] for s in t3.stations()]; pos = {s: i for i, s in enumerate(ids)}
    R = {'dev': [], 'held': []}
    for fn in sorted(glob.glob(f'{t3.DATA}/t10/run_*.npz')):
        at = os.path.basename(fn)[4:-4]; t0 = dt.datetime.strptime(at[:12], '%Y%m%d%H%M')
        part = 'dev' if t0.date() in t3.DEV else 'held'
        fp = f'{t9.DATA}/t9/fields/{part}/{at}.npz'
        run = t10.run_at(t0); fq = f'{t3.DATA}/t4/nbmq_{run:%Y%m%d%H}.npz'; fc = f'{t10.OUT}/nbm_{run:%Y%m%d%H}.npz'
        if not (os.path.exists(fp) and os.path.exists(fq) and os.path.exists(fc)):
            continue
        r = np.load(fn); z = np.load(fp); sel = np.array([pos[str(s)] for s in z['sid']])
        Q = np.load(fq)['q'][:, sel]; zc = np.load(fc); W = {(int(a), int(b)): v[sel] for (a, b), v in zip(zc['win'], zc['v'])}
        A = np.load(f'{t3.OUT}/amt_{t0:%Y%m%d}.npz'); ta = dt.datetime.fromisoformat(str(A['t0'])); amt = A['amt']
        h0 = t0.replace(minute=0, second=0, microsecond=0)
        okst = r['okst']; wet0 = r['now'] | r['rest']
        for k in range(-1, 5):
            hs = h0 + dt.timedelta(hours=k + 1); fh = int(round((hs + dt.timedelta(hours=1) - run).total_seconds() / 3600))
            j = round((hs + dt.timedelta(hours=1) - ta).total_seconds() / 3600)
            if not (1 <= fh <= Q.shape[0] and (fh - 1, fh) in W and 0 <= j < amt.shape[0]):
                continue
            q, c, y = Q[fh - 1], W[(fh - 1, fh)], amt[j][sel]
            if k < 0:
                p = 1 / (1 + np.exp(-(H0[0] + H0[1] * t3.logit(c) + H0[2] * wet0))); dry = ~wet0
            else:
                p = r['H'][k]; dry = ~r['wet'][k] & np.isfinite(p)
            g = okst & dry & np.isfinite(q) & np.isfinite(c) & np.isfinite(y) & np.isfinite(p)
            n = int(g.sum())
            R[part].append(np.column_stack([np.full(n, t0.date().toordinal()), np.full(n, int(at[:12]) % 10**8), np.flatnonzero(g),
                                            np.full(n, k), q[g], c[g], p[g], y[g]]))
    return {k: np.concatenate(v) for k, v in R.items()}


def cands(T):
    q, c, p = T[:, 4], T[:, 5], T[:, 6]
    s = np.where(c >= 0.01, q * p / np.maximum(c, 0.01), q)
    return {'nbm': q, 'scaled': s, 'down': np.minimum(s, q)}


def boot_mae(di, a, b, y, n=2000, seed=0):
    D = int(di.max()) + 1; rng = np.random.default_rng(seed)
    ea = np.bincount(di, np.abs(a - y), D); eb = np.bincount(di, np.abs(b - y), D); nn = np.bincount(di, None, D)
    out = [(ea[i].sum() - eb[i].sum()) / nn[i].sum() for i in (rng.integers(0, D, D) for _ in range(n))]
    return [round(float(x), 6) for x in np.percentile(out, [50, 2.5, 97.5])]


def score(T):
    y = T[:, 7]; _, di = np.unique(T[:, 0], return_inverse=True); C = cands(T)
    # the sum over an issue's dry radar hours at a station
    key = T[:, 1] * 10000 + T[:, 2]; uk, inv = np.unique(key, return_inverse=True)
    ys = np.bincount(inv, y); dis = np.zeros(len(uk), int); dis[inv] = di
    res = {'rows': int(len(T)), 'sums': int(len(uk)), 'measured_mean': round(float(y.mean()), 5), 'wet_share': round(float((y >= 0.01).mean()), 4)}
    for name, a in C.items():
        sh = np.round(a, 2) >= 0.01; wet = y >= 0.01; s = np.bincount(inv, a)
        res[name] = {'mae_hour': round(float(np.mean(np.abs(a - y))), 6), 'mae_sum': round(float(np.mean(np.abs(s - ys))), 6),
                     'bias': round(float(a.sum() / y.sum()), 3), 'shown_not_fallen': int((sh & ~wet).sum()), 'fallen_not_shown': int((~sh & wet).sum()),
                     'shown': int(sh.sum())}
        if name != 'nbm':
            res[name]['mae_hour-nbm'] = boot_mae(di, a, C['nbm'], y)
            res[name]['mae_sum-nbm'] = boot_mae(dis, s, np.bincount(inv, C['nbm']), ys)
    by = {}
    for k in range(-1, 5):
        m = T[:, 3] == k
        if m.any():
            Ck = {n: v[m] for n, v in C.items()}
            by['H0' if k < 0 else f'H+{k + 1}'] = {n: round(float(np.mean(np.abs(v - y[m]))), 6) for n, v in Ck.items()} | {'rows': int(m.sum())}
    res['by_hour_mae'] = by
    return res


if __name__ == '__main__':
    R = rows()
    out = {'held': score(R['held']), 'dev': score(R['dev'])}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, 'w'), indent=1)
    print(json.dumps(out['held'], indent=1))
