"""Hawaii's days and nights, today to day 5, and its hours past H+42, with the hours after ours as fitted by later.py ("handing over within 6 h") under them (docs/RESEARCH.md section 78). The rows of score.py go to tomorrow only, with the hours as the site had them.

    WW_AREA=hawaii python research/daychance/hawaii_days.py weights DIR SETS | rows DIR GAUGES SET | dev DIR SETS | test DIR SETS SET FORM | hours DIR SET[,SET] | places DIR GAUGES SETS SET FORM (the same at the dry and the wet places apart: the average alone hides that one fit for all days gives the dry sides far too much)
Truth: 0.01 in or more in any hour of the period; none when at least 9 in 10 of its hours are known and dry. `site`: the NBM's chance of the period, today never under its highest hour, with the hours the site had. The forms (Y) are those of alaska_days.py."""
import sys, os, functools; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); mine = sys.argv[1:]; import later as La; from score import *; what, d, REST = mine[0], mine[1], mine[2:]
WAY = 'handing over within 6 h'; CAP, KEEP = .8, 6; FILE = d + '/later_weights.json'; KINDS = ['the rest of today', 'tonight', 'tomorrow', 'day 2', 'day 3 to 5', 'the night of tomorrow', 'the nights of day 2 to 5']


def cases(g, part):
    W = json.load(open(FILE)); T = rows_(d, g, part); a, b = sites(d, g); J = json.load(open(d + '/gauges.json'))['p']; O = checked(d, g); O.update({i: {h: float(v) for h, v in J[i].items() if v not in (None, '', 'M', 'None')} for i in a if i in J}); ids = sorted({**a, **b}); p = np.zeros(len(T))
    for k in range(5):
        for h in np.unique(T[:, 16]): q = (T[:, 1] == k) & (T[:, 16] == h); p[q] = G.ground(k, inp(T[q]), int(h)) if q.any() else 0
    M = {}; [M.setdefault((int(r[0]), int(r[16] - 1 - r[1]) % 24), {}).setdefault(int(r[14]), {}).__setitem__(int(r[1]), float(v)) for r, v in zip(T, p)]; TS = {(int(np.float32(int(f'{t:%Y%m%d}'))), t.hour): t for t in SETS[part]}
    for (day, hr), P in M.items():
        t = TS.get((day, hr)); C = [c for c, v in P.items() if len(v) == 5]; f = t and f'{d}/nbm/{run_at(t):%Y%m%d%H}.npz'
        if not t or not C or not os.path.exists(f): continue
        run = run_at(t); h0 = t.replace(minute=0); z = np.load(f); at = {i: j for j, i in enumerate(z['ids'])}; j = [at[ids[c]] for c in C]; N = {tuple(map(int, k.split(','))): z[k][j].astype(float) for k in z.files if k != 'ids'}; W6 = [q for q in range(0, 174, 6) if (q, q + 6) in N]; Z6 = np.stack([lg(N[q, q + 6]) for q in W6]); mid = np.array(W6) + 3.; ours = np.array([[P[c][k] for k in range(5)] for c in C]).T
        def raw(h):
            f = int((h - run) / H); s = f // 6 * 6
            return N[f, f + 1] if f < 36 and (f, f + 1) in N else sig(.8574 * lg(N[s, s + 6]) - 1.7989) if (s, s + 6) in N else None
        def six(h): x = min(max((h - run) / H + .5, mid[0]), mid[-1]); k = min(int(np.searchsorted(mid, x, side='right')) - 1, len(mid) - 2); u = (x - mid[k]) / (mid[k + 1] - mid[k]); return Z6[k] * (1 - u) + Z6[k + 1] * u
        n5 = lg(np.minimum(raw(h0 + 5 * H), CAP)); o5 = lg(ours[4])
        def chance(h):
            L = int((h - h0) / H)
            if L <= 5: return ours[max(L - 1, 0)]
            q = raw(h); e = np.exp(-(L - 5) / KEEP); n = None if q is None else lg(np.minimum(q, CAP)); return None if q is None else sig(W[0] * e * o5 + W[1] * e * (n - n5) + W[2] * (1 - e) * n + W[3] * (1 - e) * six(h) + W[4] * e + W[5] * (1 - e))
        fell = lambda h: np.array([O.get(ids[c], {}).get(f'{h:%Y-%m-%d %H}', np.nan) for c in C], float)
        yield t, h0, run, C, N, functools.lru_cache(None)(chance), functools.lru_cache(None)(fell), raw, ours


def rows(g, part):
    out, hours = [], []; UT = UTC * H
    for t, h0, run, C, N, chance, fell, raw, ours in cases(g, part):
        L = h0 + UT; mid = L.replace(hour=0) + 24 * H; night = L.hour >= 18 or L.hour < 6; e1 = L.replace(hour=6) + (0 if L.hour < 6 else 24) * H; D = 24 * H
        P = [(0, h0, mid - UT, 0), (1, h0 if night else L.replace(hour=18) - UT, e1 - UT, 0)] + [(k + 1 if k < 3 else 4, mid + (k - 1) * D - UT, mid + k * D - UT, k) for k in range(1, 6)] + [(5 if k == 1 else 6, mid + (k - 1) * D + 18 * H - UT, mid + k * D + 6 * H - UT, k) for k in range(1, 6)]
        for kind, x, y, lead in P:
            hs = [x + k * H for k in range(round((y - x) / H))]; ps = [chance(h) for h in hs]
            if not hs or any(p is None for p in ps): continue
            ps = np.stack(ps); f = np.stack([fell(h) for h in hs]); near = [k for k, h in enumerate(hs) if h <= h0 + 5 * H]; late = [k for k in range(len(hs)) if k not in near]; old = np.stack([ours[max(int((h - h0) / H) - 1, 0)] if h <= h0 + 5 * H else raw(h) for h in hs])
            for c in range(len(C)):
                kn = np.isfinite(f[:, c]); wet = bool((f[kn, c] >= .01).any())
                if not (wet or kn.mean() >= .9): continue
                per = period({k: float(v[c]) for k, v in N.items() if k[1] - k[0] > 1 and np.isfinite(v[c])}, run, x, y, lead); q = ps[:, c]
                if per is None or not np.isfinite(q).all(): continue
                pn, pl = q[near], q[late]; out.append([int(f'{t:%Y%m%d}'), C[c], kind, len(hs), wet, per, max(per, old[:, c].max()), q.max(), q.sum(), 1 - np.prod(1 - pn) if near else 0, len(near) / len(hs), 1 - np.prod(1 - pl) if late else 0, old[:, c].sum(), L.hour, (x - h0) / D])
        for k in range(43, 160, 6):
            h = h0 + k * H; p, r, f = chance(h), raw(h), fell(h)
            if p is not None and r is not None: hours += [[int(f'{t:%Y%m%d}'), C[c], 0, k, f[c] >= .01, p[c], r[c]] for c in np.flatnonzero(np.isfinite(f) & np.isfinite(p))]
    np.save(f'{d}/days_{part}.npy', np.array(out, float)); np.save(f'{d}/dayhours_{part}.npy', np.array(hours, float)); print(part, len(out), 'rows', len(hours), 'hours')


all_ = lambda T: lg(1 - (1 - T[:, 9]) * (1 - T[:, 11]))
Y = {'the NBM refitted': lambda T: [lg(T[:, 5])], 'with all its hours together': lambda T: [lg(T[:, 5]), all_(T)], 'and the highest hour': lambda T: [lg(T[:, 5]), all_(T), lg(T[:, 7])], 'and how long it is': lambda T: [lg(T[:, 5]), all_(T), lg(T[:, 7]), np.log(T[:, 3])],
     'together, by lead': lambda T: [lg(T[:, 5]), all_(T), T[:, 14], T[:, 14] * lg(T[:, 5])], 'together, by lead, our share': lambda T: [lg(T[:, 5]), all_(T), T[:, 14], T[:, 14] * lg(T[:, 5]), T[:, 10], T[:, 10] * lg(T[:, 5])],
     'together, by lead, our share, night': lambda T: [lg(T[:, 5]), all_(T), T[:, 14], T[:, 14] * lg(T[:, 5]), T[:, 10], T[:, 10] * lg(T[:, 5]), T[:, 3] <= 12],
     'by length and lead, our share': lambda T: [lg(T[:, 5]), all_(T), np.minimum(T[:, 14], 2), np.minimum(T[:, 14], 2) * lg(T[:, 5]), T[:, 10], T[:, 10] * lg(T[:, 5]), T[:, 3] / 24]}
def fitY(T, n): Z = np.column_stack(Y[n](T) + [np.ones(len(T))]); y = T[:, 4]; return minimize(lambda w: (lambda z: (np.logaddexp(0, z).mean() - (y * z).mean() + 1e-5 * (w ** 2).sum(), Z.T @ (sig(z) - y) / len(y) + 2e-5 * w))(Z @ w), np.zeros(Z.shape[1]), jac=True, method='L-BFGS-B').x
def useY(T, n, w): return np.minimum(np.maximum(sig(np.column_stack(Y[n](T) + [np.ones(len(T))]) @ w), T[:, 7]), np.maximum(np.minimum(T[:, 8], 1), T[:, 7]))
days = lambda s, f='days': np.concatenate([np.load(f'{d}/{f}_{q}.npy') for q in s.split(',')])


if __name__ == '__main__':
    if what == 'weights': La.d = d; T = La.loadL(REST[0]); w = La.fitL(La.X(T, *La.WAYS[WAY]), T[:, 4]); json.dump(w.round(4).tolist(), open(FILE, 'w')); print(w.round(4).tolist())
    elif what == 'rows': rows(REST[0], REST[1])
    elif what == 'dev':
        T = days(REST[0]); u = np.unique(T[:, 0]); fold = {x: i % 6 for i, x in enumerate(np.random.default_rng(3).permutation(u))}; fo = np.array([fold[x] for x in T[:, 0]]); S = {'the site now': T[:, 6]}
        for n in Y:
            S[n] = np.zeros(len(T))
            for i in range(6): S[n][fo == i] = useY(T[fo == i], n, fitY(T[fo != i], n))
        for k, nm in enumerate(KINDS): q = T[:, 2] == k; tell2(T[q], {n: p[q] for n, p in S.items()}, nm)
        for k, nm in enumerate(KINDS[:2]): q = T[:, 2] == k; print(nm, 'over all its hours together by 5 points, the site now:', f'{100 * (T[q, 6] > np.minimum(T[q, 12], 1) + .05).mean():.0f}%')
    elif what == 'test':
        n = REST[2]; w = fitY(days(REST[0]), n); T = days(REST[1]); p = useY(T, n, w); print('THE TEST', n, w.round(4).tolist())
        for k, nm in enumerate(KINDS): q = T[:, 2] == k; tell2(T[q], {'the site now': T[q, 6], 'ours': p[q]}, nm)
    elif what == 'hours':
        T = days(REST[0], 'dayhours')
        for nm, lo, hi in (('H+43 to H+72', 43, 72), ('H+73 to H+120', 73, 120), ('H+121 to H+160', 121, 160)): q = (T[:, 3] >= lo) & (T[:, 3] <= hi); tell2(T[q], {'the site now': T[q, 6], 'ours': T[q, 5]}, nm)
    elif what == 'places':
        A_, T, n = days(REST[1]), days(REST[2]), REST[3]; w = fitY(A_, n); a, b = sites(d, REST[0]); ids = sorted({**a, **b}); far_ = A_[A_[:, 2] >= 2]; f = {c: far_[far_[:, 1] == c][:, 4].mean() for c in np.unique(far_[:, 1])}
        for tag, Q in (('to fit on', A_), ('the test', T)):
            p = useY(Q, n, w); r = np.array([f.get(c, np.nan) for c in Q[:, 1]]); tl = lambda q, nm: print(f'  {nm}: fell {100 * Q[q, 4].mean():.0f}, the site now {100 * Q[q, 6].mean():.0f}, ours {100 * p[q].mean():.0f}, Brier {((Q[q, 6] - Q[q, 4]) ** 2).mean():.4f} / {((p[q] - Q[q, 4]) ** 2).mean():.4f}'); print(tag)
            for lo, hi in ((0, .15), (.15, .3), (.3, .5), (.5, .7), (.7, 1.01)):
                for k, nm in (((0, 1), 'today and tonight'), ((2, 5), 'tomorrow and its night'), ((3, 4, 6), 'days 2 to 5')): q = (r >= lo) & (r < hi) & np.isin(Q[:, 2], k); tl(q, f'rain on {100 * lo:.0f} to {100 * min(hi, 1):.0f}% of days, {len(np.unique(Q[q, 1]))} places, {nm}')
            for i in ('PHNL', 'PHKO', 'PHOG', 'PHTO', 'PHLI'): tl((Q[:, 1] == ids.index(i)) & np.isin(Q[:, 2], (3, 4)), f'{i}, days 2 to 5')
