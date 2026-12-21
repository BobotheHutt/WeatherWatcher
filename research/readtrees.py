"""Reading the learned precipitation estimate (RESEARCH.md 45): what each input does inside the trees.

The live model's inputs and settings (section 20), fitted on the development dates of the research table (as noposition.py). Then:
  importance   on the held-out dates: the drop in CSI (at the threshold chosen out of fold, 0.35 in section 44) and the rise in log loss when
               one input's values are shuffled among the rows (3 shuffles, mean)
  response     partial dependence: the mean probability over a sample of held-out rows with one input set to each value of a grid (its
               5th to 95th percentiles), for the inputs that matter; and for two pairs of inputs together, to see whether they interact
  position     the same over longitude and over latitude (what the trees learned per place)

    python3 readtrees.py         (reads $WW_DATA/present/base.npz)  -> results/readtrees.json
"""
import os, json, time
import numpy as np
from noposition import hgb, D, RES

TH = 0.35


def main():
    t0 = time.time()
    z = np.load(os.path.join(D, 'present', 'base.npz'))
    feats = [str(x) for x in z['features']]; F = z['X'].astype(np.float32); y = z['y']; day = z['day']; sid = z['sid']
    held = day % 100 == 15; dev = ~held
    rep = set(np.unique(sid[dev & y]))
    use = np.array([s in rep for s in sid]); dev &= use; held &= use
    m = hgb().fit(F[dev], y[dev])
    print('fitted', f'{time.time() - t0:.0f} s', flush=True)
    rng = np.random.default_rng(0)
    H = np.nonzero(held)[0]; S = rng.choice(H, 150000, replace=False)
    Xs, ys = F[S], y[S]
    def csi_ll(X):
        p = m.predict_proba(X)[:, 1]; c = p >= TH; pc = np.clip(p, 1e-6, 1 - 1e-6)
        return (c & ys).sum() / max((c | ys).sum(), 1), -(ys * np.log(pc) + (~ys) * np.log(1 - pc)).mean()
    c0, l0 = csi_ll(Xs)
    imp = {}
    for j, f in enumerate(feats):
        dc, dl = [], []
        for r in range(3):
            X2 = Xs.copy(); X2[:, j] = X2[rng.permutation(len(X2)), j]; c, l = csi_ll(X2); dc.append(c0 - c); dl.append(l - l0)
        imp[f] = [float(np.mean(dc)), float(np.mean(dl))]
    order = sorted(feats, key=lambda f: -imp[f][1])
    print(f'held-out sample CSI {c0:.3f}, log loss {l0:.4f}')
    print('importance (CSI drop, log loss rise when shuffled):')
    for f in order:
        print(f'  {f:9s} {imp[f][0]:+.4f} {imp[f][1]:+.4f}')
    # the response on the rows where precipitation is possible (an echo near the cell or a report with precipitation within 100 km): over
    # all rows, 94% dry, one input alone moves the mean little
    poss = (Xs[:, feats.index('znear')] >= 5) | (Xs[:, feats.index('nb_p100')] > 0)
    print(f'rows where precipitation is possible: {poss.mean():.1%} of the sample, {ys[poss].mean():.1%} of them wet, '
          f'{ys[poss].sum() / max(ys.sum(), 1):.1%} of the wet rows')
    P = Xs[poss][rng.choice(int(poss.sum()), min(20000, int(poss.sum())), replace=False)]
    GRID = {'znear': [0, 5, 10, 15, 20, 25, 30, 35, 40, 50], 'zat': [0, 5, 10, 15, 20, 25, 30, 35, 40, 50],
            'ratemax': [0, 0.1, 0.3, 0.5, 1, 2, 5, 10], 'rate': [0, 0.1, 0.3, 0.5, 1, 2, 5, 10],
            'h_t2m': [263, 268, 271, 273, 275, 278, 283, 288, 293, 298, 303], 'nb_dist': [10, 25, 50, 75, 100, 150, 200, 300],
            'nb_p100': [0, 0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 1], 'rqi': [0, 0.2, 0.4, 0.6, 0.8, 0.9, 1], 'beam': [0, 500, 1000, 2000, 3000, 4000]}
    def pd1(j, grid):
        out = []
        for v in grid:
            X2 = P.copy(); X2[:, j] = v; out.append(float(m.predict_proba(X2)[:, 1].mean()))
        return out
    resp = {}
    for f in dict.fromkeys(order[:10] + ['lon', 'lat']):
        j = feats.index(f); col = P[:, j][np.isfinite(P[:, j])]
        grid = np.array(GRID[f], float) if f in GRID else np.unique(np.round(np.percentile(col, np.linspace(5, 95, 10)), 3))
        resp[f] = {'grid': grid.tolist(), 'p': pd1(j, grid)}
        print(f'response {f}: ' + ', '.join(f'{g:g}: {p:.2f}' for g, p in zip(resp[f]['grid'], resp[f]['p'])), flush=True)
    pairs = {}
    PG = {'znear': [0, 10, 20, 30, 40], 'h_t2m': [268, 272, 274, 278, 293], 'ratemax': [0, 0.3, 1, 5], 'nb_p100': [0, 0.1, 0.3, 0.7],
          'nb_dist': [25, 75, 150, 300]}
    for a, b in (('znear', 'h_t2m'), ('znear', 'nb_p100'), ('ratemax', 'nb_dist')):
        ja, jb = feats.index(a), feats.index(b)
        ga, gb = np.array(PG[a], float), np.array(PG[b], float)
        tab = []
        for va in ga:
            row = []
            for vb in gb:
                X2 = P[:5000].copy(); X2[:, ja] = va; X2[:, jb] = vb; row.append(float(m.predict_proba(X2)[:, 1].mean()))
            tab.append(row)
        pairs[f'{a} x {b}'] = {a: ga.tolist(), b: gb.tolist(), 'p': tab}
        print(f'\npair {a} (rows) x {b} (columns {gb.tolist()}):')
        for va, row in zip(ga, tab):
            print(f'  {va:8g} ' + ' '.join(f'{p:.2f}' for p in row))
    json.dump({'csi': c0, 'logloss': l0, 'importance': imp, 'order': order, 'response': resp, 'pairs': pairs, 'seconds': round(time.time() - t0)},
              open(os.path.join(RES, 'readtrees.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
