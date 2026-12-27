"""The hours after ours (H+6 on) beside the lower 48: the NBM's chance as it is (the site), against the NBM refitted to what is measured there, with what is left hours later of how far our H+5 is from it, so the row does not jump where ours ends (docs/RESEARCH.md section 74).

    WW_AREA=puertorico python research/daychance/later.py table DIR GAUGES SET | dev DIR SETS | test DIR SETS SET
A row: a place, a moment, an hour H+1 to H+42. The NBM's hour as the site has it: its 1-hour chance to 36 hours after its run, then its 6-hour chance turned into an hour's (worker/timeline.js POP_FIT.h6)."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from score import *
COLS = ['day', 'code', 'moment', 'L', 'wet', 'nbm', 'ours5', 'nbm5', 'ours', 'local', 'nbm6']


def later(d, g, part, far=False):                             # far: H+43 to H+160, every third hour
    T = np.load(f'{d}/ground_{part}.npy'); a, b = sites(d, g); J = json.load(open(d + '/gauges.json'))['p']; O = checked(d, g); O.update({i: {h: float(v) for h, v in J[i].items() if v not in (None, '', 'M', 'None')} for i in a if i in J}); ids = sorted({**a, **b}); p = np.zeros(len(T))
    for k in range(5):
        for h in np.unique(T[:, 16]): q = (T[:, 1] == k) & (T[:, 16] == h); p[q] = G.ground(k, T[q, 3:14], int(h)) if q.any() else 0
    M = {}; [M.setdefault((int(r[0]), int(r[16] - 1 - r[1]) % 24, int(r[14])), {}).__setitem__(int(r[1]), float(v)) for r, v in zip(T, p)]; TS = {(int(np.float32(int(f'{t:%Y%m%d}'))), t.hour): t for t in SETS[part]}; NB, out = {}, []
    for (day, hr, c), P in M.items():
        t = TS.get((day, hr)); i = ids[c]
        if t is None or 4 not in P: continue
        run = run_at(t)
        if run not in NB: z = np.load(f'{d}/nbm/{run:%Y%m%d%H}.npz'); NB[run] = list(z['ids']), {tuple(map(int, k.split(','))): z[k] for k in z.files if k != 'ids'}; y = far and np.load(f'{d}/nbmfar/{run:%Y%m%d%H}.npz'); NB[run][1].update({tuple(map(int, k.split(','))): y[k] for k in y.files if k != 'ids'} if far else {})
        j = NB[run][0].index(i); N = NB[run][1]; h0 = t.replace(minute=0)
        def nb(h):
            f = int((h - run) / H)
            if (f, f + 1) in N and f < 36: return float(N[f, f + 1][j])
            s = f // 6 * 6; return float(sig(.8574 * lg(N[s, s + 6][j]) - 1.7989)) if (s, s + 6) in N else np.nan
        n5 = nb(h0 + 5 * H); W6 = [q for q in range(0, 174, 6) if (q, q + 6) in N]; six = lambda h: float(np.interp(int((h - run) / H) + .5, [q + 3 for q in W6], [lg(float(N[q, q + 6][j])) for q in W6]))
        for L in range(43, 161, 3) if far else range(1, 43):
            h = h0 + L * H; v = O.get(i, {}).get(f'{h:%Y-%m-%d %H}'); n = nb(h)
            if v is not None and np.isfinite(n): out.append([day, c, t.hour, L, v >= .01, n, P[4], n5, P.get(L - 1, np.nan) if L <= 5 else np.nan, (h + UTC * H).hour, six(h)])
    np.save(f'{d}/later{"far" if far else ""}_{part}.npy', np.array(out)); print(part, len(out))


def X(T, keep, day, six=False, cap=1., blend=False):
    if blend: g = np.exp(-(T[:, 3] - 5) / keep); n = lg(np.minimum(T[:, 5], cap)); return np.column_stack([g * lg(T[:, 6]), g * (n - lg(np.minimum(T[:, 7], cap))), (1 - g) * n, (1 - g) * T[:, 10], g, 1 - g])      # our H+5 handing over to the NBM refitted: where ours ends it is ours
    return X1(T, keep, day, six, cap)
def X1(T, keep, day, six, cap):                                          # the NBM, our H+5 against it, fading over `keep` hours, the time of day
    c = [lg(np.minimum(T[:, 5], cap)), np.exp(-(T[:, 3] - 5) / keep) * (lg(T[:, 6]) - lg(T[:, 7]))]
    if six: c += [T[:, 10]]      # the logit of the NBM's chance of the 6 hours it lies in, in a line from the middle of one to the next: steadier than its single hours
    if day: h = T[:, 9] * np.pi / 12; c += [np.cos(h), np.sin(h)]
    return np.column_stack(c + [np.ones(len(T))])
def fitL(Z, y): f = lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean() + 1e-5 * (w ** 2).sum(), Z.T @ (sig(z) - y) / len(y) + 2e-5 * w))(Z @ w); return minimize(f, np.zeros(Z.shape[1]), jac=True, method='L-BFGS-B').x
WAYS = {'refitted': (1e-6, False), 'refitted, day': (1e-6, True), **{f'fading over {k} h, day': (k, True) for k in (3, 6, 12, 24)}, 'fading over 6 h': (6, False), 'with the 6 hours, fading over 6 h': (6, False, True), 'with the 6 hours, up to 60%': (6, False, True, .6), 'with the 6 hours, up to 80%': (6, False, True, .8), **{f'handing over within {k} h': (k, False, True, .8, True) for k in (2, 3, 4, 6, 9)}}
BANDS = [('H+6 to H+8', 6, 8), ('H+9 to H+12', 9, 12), ('H+13 to H+24', 13, 24), ('H+25 to H+42', 25, 42)]
loadL = lambda s: (lambda T: T[T[:, 3] > 5])(np.concatenate([np.load(f'{d}/later_{q}.npy') for q in s.split(',')]))


def rough(T, S):                                               # from one hour to the next, all hours after ours
    o = np.lexsort((T[:, 3], T[:, 2], T[:, 1], T[:, 0])); q = T[o]; k = (np.diff(q[:, 3]) == 1) & (np.diff(q[:, 1]) == 0) & (np.diff(q[:, 2]) == 0) & (np.diff(q[:, 0]) == 0); print('  hour to hour after that, 20 points or more: ' + ', '.join(f'{n} {100 * (abs(np.diff(p[o]))[k] >= .2).mean():.1f}%' for n, p in S.items()))
def jump(T, S):                                               # H+5 (ours) to H+6
    k = T[:, 3] == 6; print('  from H+5 to H+6, 20 points or more: ' + ', '.join(f'{n} {100 * (abs(p[k] - T[k, 6]) >= .2).mean():.0f}% (on the whole {100 * (p[k] - T[k, 6]).mean():+.0f})' for n, p in S.items()))


if __name__ == '__main__':
    if what in ('table', 'tablefar'): later(d, REST[0], REST[1], what == 'tablefar')
    elif what == 'dev':
        T = loadL(REST[0]); u = np.unique(T[:, 0]); fold = {x: i % 6 for i, x in enumerate(np.random.default_rng(3).permutation(u))}; fo = np.array([fold[x] for x in T[:, 0]]); S = {'the site now': T[:, 5]}
        for n, how in {k: v for k, v in WAYS.items() if len(REST) < 2 or REST[1] in k}.items():
            Z = X(T, *how); S[n] = np.zeros(len(T))
            for i in range(6): S[n][fo == i] = sig(Z[fo == i] @ fitL(Z[fo != i], T[fo != i, 4]))
        for nm, lo, hi in BANDS: k = (T[:, 3] >= lo) & (T[:, 3] <= hi); tell2(T[k], {n: p[k] for n, p in S.items()}, nm)
        jump(T, S); rough(T, S)
    elif what == 'test':
        n = REST[2]; how = WAYS[n]; A_ = loadL(REST[0]); T = loadL(REST[1]); w = fitL(X(A_, *how), A_[:, 4]); S = {'the site now': T[:, 5], 'ours': sig(X(T, *how) @ w)}; print('THE TEST', n, w.round(4).tolist())
        for nm, lo, hi in BANDS: k = (T[:, 3] >= lo) & (T[:, 3] <= hi); tell2(T[k], {q: p[k] for q, p in S.items()}, nm)
        jump(T, S); rough(T, S)
    elif what == 'far':                                       # the weights fitted on H+6 to H+42, on the days after
        how = WAYS[REST[2]]; A_ = loadL(REST[0]); w = fitL(X(A_, *how), A_[:, 4])
        for q in REST[1].split(','):
            T = np.load(f'{d}/laterfar_{q}.npy'); p = sig(X(T, *how) @ w); print(q)
            for nm, lo, hi in (('H+43 to H+72', 43, 72), ('H+73 to H+120', 73, 120), ('H+121 to H+160', 121, 160)): k = (T[:, 3] >= lo) & (T[:, 3] <= hi); tell2(T[k], {'the site now': T[k, 5], 'ours': p[k]}, nm)
