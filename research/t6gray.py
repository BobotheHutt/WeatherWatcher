"""T6 gray: the type after hour 10 as shares, the NWS grid's weather and the NBM's type mixed (step 4c; RESEARCH.md 43).

Question: the store keeps the type as shares of rain, snow and ice. After our type (10 hours) it took the NWS grid's weather alone (T6), which
names a type in words, so a share is mostly 0 or 1, and the NBM's snowfall falls in hours it types as rain alone. Is an equal mix of the NWS
grid's shares and the NBM's type shares at least as good as the NWS grid alone? Nothing is fitted: the mix weight is fixed at one half
before any score is seen, and the data are T6's (held-out dates, the 15th of every month of 2025 and 2026, $WW_DATA/t6, research/t6.py).

Rows: as T6, precipitation reported and the NWS grid names a type (the NBM names one wherever the NWS grid does, in 99% of rows). Scores:
  brier   the three-class Brier score of the shares against the reported shares (lower is better)
  word    typeWord of the shares equals the word of the reported shares
  snow    CSI of the word naming snow against snow reported; ice likewise
Differences mix - NWS and NBM - NWS with 95% intervals over dates (2,000 resamples). Also: rows where only the NBM names a type (the gap the
NBM fills, decided by the owner): the NBM's Brier score and word there.

    python3 t6gray.py        -> results/t6gray.json
"""
import os, json, datetime as dt
import numpy as np
import t6

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')


def norm(x):
    s = x.sum(1, keepdims=True)
    with np.errstate(invalid='ignore', divide='ignore'):
        y = x / s
    y[~(np.isfinite(s[:, 0]) & (s[:, 0] > 0))] = np.nan
    return y


def main():
    rows = {k: [] for k in ('nbm', 'nws', 'obs', 'date', 'lead')}
    gap = {'nbm': [], 'obs': []}
    obs = {}
    for T in t6.issues():
        fn = f'{t6.OUT}/issue_{T:%Y%m%d%H}.npz'
        if not os.path.exists(fn):
            continue
        z = np.load(fn); key = (T.year, T.month)
        if key not in obs:
            obs[key] = np.load(f'{t6.OUT}/obs_{T.year}{T.month:02d}.npz')['shares']
        t0 = dt.datetime(T.year, T.month, t6.D0)
        for i, L in enumerate(t6.LL):
            h = round(((T + dt.timedelta(hours=L)) - t0).total_seconds() / 3600)
            if h >= obs[key].shape[0]:
                continue
            o, a, b = norm(obs[key][h]), norm(z['nbm'][i]), norm(z['nws'][i])
            fo, fa, fb = (np.isfinite(x).all(1) for x in (o, a, b))
            ok = fo & fa & fb
            for k, v in (('nbm', a), ('nws', b), ('obs', o)):
                rows[k].append(v[ok])
            rows['date'].append(np.full(ok.sum(), T.year * 100 + T.month)); rows['lead'].append(np.full(ok.sum(), L))
            g = fo & fa & ~fb
            gap['nbm'].append(a[g]); gap['obs'].append(o[g])
    R = {k: np.concatenate(v) for k, v in rows.items()}
    R['mix'] = 0.5 * R['nbm'] + 0.5 * R['nws']
    ow = t6.word(R['obs']); SNOW, ICE = np.isin(ow, (1, 2, 4)), np.isin(ow, (3, 4))
    SRC = ('nws', 'nbm', 'mix')
    W = {s: t6.word(R[s]) for s in SRC}
    B = {s: ((R[s] - R['obs']) ** 2).sum(1) for s in SRC}
    out = {}
    for sub, sel in (('all', np.ones(len(ow), bool)), ('day1-3', R['lead'] <= 72), ('day4-7', R['lead'] > 72), ('v5', R['date'] >= 202605)):
        dates = np.unique(R['date'][sel]); D = len(dates)
        per = {}
        for s in SRC:
            c = np.zeros((D, 9))          # brier sum, word right, n, snow h m f, ice h m f
            fs, fi = np.isin(W[s], (1, 2, 4)), np.isin(W[s], (3, 4))
            for j, d in enumerate(dates):
                m = sel & (R['date'] == d)
                c[j] = (B[s][m].sum(), (W[s] == ow)[m].sum(), m.sum(), (fs & SNOW & m).sum(), (~fs & SNOW & m).sum(), (fs & ~SNOW & m).sum(),
                        (fi & ICE & m).sum(), (~fi & ICE & m).sum(), (fi & ~ICE & m).sum())
            per[s] = c
        def sc(c):
            csi = lambda h, m_, f: h / max(h + m_ + f, 1)
            return {'brier': c[0] / c[2], 'word': c[1] / c[2], 'snow': csi(*c[3:6]), 'ice': csi(*c[6:9])}
        res = {'rows': int(sel.sum()), 'dates': D, 'snow reported': int((SNOW & sel).sum()), 'ice reported': int((ICE & sel).sum())}
        for s in SRC:
            res[s] = sc(per[s].sum(0))
        rng = np.random.default_rng(0); bs = {s: {k: [] for k in ('brier', 'word', 'snow', 'ice')} for s in ('nbm', 'mix')}
        for _ in range(2000):
            ix = rng.integers(0, D, D); b0 = sc(per['nws'][ix].sum(0))
            for s in ('nbm', 'mix'):
                b1 = sc(per[s][ix].sum(0))
                for k in b1:
                    bs[s][k].append(b1[k] - b0[k])
        res['diff'] = {s: {k: [res[s][k] - res['nws'][k], float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in bs[s].items()}
                       for s in ('nbm', 'mix')}
        out[sub] = res
        print(f"{sub}: {res['rows']} rows, {D} dates, snow reported {res['snow reported']}, ice reported {res['ice reported']}")
        for k in ('brier', 'word', 'snow', 'ice'):
            print(f"  {k:5s} nws {res['nws'][k]:.4f} nbm {res['nbm'][k]:.4f} mix {res['mix'][k]:.4f}   " +
                  '   '.join(f"{s}-nws {res['diff'][s][k][0]:+.4f} [{res['diff'][s][k][1]:+.4f}, {res['diff'][s][k][2]:+.4f}]" for s in ('nbm', 'mix')))
    ga, go = np.concatenate(gap['nbm']), np.concatenate(gap['obs'])
    out['gap'] = {'rows': len(ga), 'nbm brier': float(((ga - go) ** 2).sum(1).mean()), 'nbm word': float((t6.word(ga) == t6.word(go)).mean())}
    print('gap (only the NBM names a type):', out['gap'])
    os.makedirs(RES, exist_ok=True)
    json.dump(out, open(os.path.join(RES, 't6gray.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
