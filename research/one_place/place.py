"""A storm in one place: the radar carried on and the HRRR brought to one position at 2 hours, before they are joined into the map after 2 hours (docs/RESEARCH.md section 58).

    python research/one_place/place.py truth DIR                    what the radars saw at the scored minutes (the MRMS precipitation flag on the map's grid) -> DIR/<run>/flag.npz
    python research/one_place/place.py rows  DIR OUT NAME [PART/OF]  per run (DIR/<run>/in.npz, research/onehour/run.py) the inputs of the chance at the stations and the pictures' scores, for the way NAME of WAYS
    python research/one_place/place.py show  OUT dev|held NAME...    the scores

A way: `sig` how far the measured gap between the two is smoothed (cells of 4.4 km), `tau` hours in which the agreed place passes from the radar's to the HRRR's (None: it stays the radar's), `carry` the motion the radar is
carried on with after 2 hours: its own ("radar"), or passing into the HRRR's within `turn` minutes ("both")."""
import sys, os, json, glob, datetime as dt, numpy as np, cv2, concurrent.futures as cf
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', '..', 'pipeline'), os.path.join(HERE, '..')]; import field; cv2.setNumThreads(1)
WAYS = {'today': None, 'hold': dict(sig=16, tau=None, carry='both', turn=60), 'tau3': dict(sig=16, tau=3, carry='both', turn=60), 'tau6': dict(sig=16, tau=6, carry='both', turn=60), 'hold8': dict(sig=8, tau=None, carry='both', turn=60), 'hold32': dict(sig=32, tau=None, carry='both', turn=60), 'holdR': dict(sig=16, tau=None, carry='radar', turn=60), 'tau6s8': dict(sig=8, tau=6, carry='both', turn=60), 'tau1': dict(sig=16, tau=1, carry='both', turn=60)}
T_ = (130, 150, 180, 210, 240, 270, 300, 330)


class One(field.Inputs):
    def __init__(s, z, way):
        H, W = z['reg'].shape; sx, sy = z['scale']; types = {int(t): tuple(q.astype(np.float32) / 250 for q in v) for t, v in zip(z['types_at'], z['types'])}
        super().__init__(z['reg'], z['pre'], types, cv2.resize(z['fc'].astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR), list(z['hours']), list(z['F']), list(z['A']), z['nbm'], z['ends'], z['fall']); s.t0 = dt.datetime.fromisoformat(str(z['t0'])); s.way = way; s._now = field.START
        if way: s.D = s.gap(way['sig'])

    def gap(s, sig):                                          # from the HRRR's storms to the radar's at 2 hours (cells), smoothed over what is around the storms, 0 where the two have nothing to match
        f, c = field.Inputs.model(s, s.F, field.START); r = np.maximum(s.reg - 1, 0); n = 2; g = lambda a: cv2.resize(np.clip(cv2.GaussianBlur(np.where(c, a, 0).astype(np.float32), (0, 0), 1.5) * 4, 0, 255).astype(np.uint8), (s.W // n, s.H // n), interpolation=cv2.INTER_AREA)
        a, b = g(f), g(r); F = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); v = (F.calc(a, b, None) - F.calc(b, a, None)) / 2; w = cv2.GaussianBlur(np.maximum(a, b).astype(np.float32), (0, 0), 2); k = lambda q: cv2.GaussianBlur(q, (0, 0), sig / n)
        v = k(v * w[..., None]) / (k(w) + 4)[..., None]; m = np.hypot(v[..., 0], v[..., 1]) * n; v = v * n * np.minimum(1, 36 / np.maximum(m, 1e-6))[..., None]; return cv2.resize(v, (s.W, s.H)).astype(np.float32)

    def motion(s, T):                                         # what the radar is carried on with
        if not s.way or s.way['carry'] == 'radar': return s.fc
        a = 1 - float(field.smooth(0, s.way['turn'], T - field.START)); return a * s.fc + (1 - a) * s.mflow(s.pair(T)[0])

    def trace(s, T):
        if T not in s._px:
            x, y = s.trace(T - 5); m = s.motion(T - 2.5); u, v = [cv2.remap(m[..., q], x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) for q in (0, 1)]; s._px[T] = (x - .5 * u, y - .5 * v)
        return s._px[T]

    def share(s, T): return 1. if s.way['tau'] is None else float(np.exp(-(T - field.START) / 60 / s.way['tau']))      # 1: at the radar's place, 0: at the HRRR's

    def gap_at(s, T): x, y = s.trace(int(round(T / 5) * 5)) if s._px else (s.gx, s.gy); return cv2.remap(s.D, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def model(s, X, T):
        v, c = field.Inputs.model(s, X, T)
        if not s.way: return v, c
        d = s.gap_at(T) * np.float32(s.share(T)); return cv2.remap(v, s.gx - d[..., 0], s.gy - d[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), c

    def radar(s, T):                                          # where the radar at 2 hours is read for minute T
        x, y = s.trace(int(round(T / 5) * 5))
        if not s.way or s.way['tau'] is None: return x, y
        d = s.gap_at(T) * np.float32(1 - s.share(T)); X, Y = (s.gx + d[..., 0]).astype(np.float32), (s.gy + d[..., 1]).astype(np.float32); return cv2.remap(x, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), cv2.remap(y, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def inputs(I, T):                                             # as pipeline/field.py one(): the inputs of the chance, the radar's and HRRR's reflectivity, covers, type
    x, y = I.radar(T); g = lambda a: cv2.remap(a, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0); pr, rr = g(I.pre), g(I.reg); V, dR, cR = np.maximum(pr - 1, 0) / 20, np.maximum(rr - 1, 0), pr > .5; dF, cF = I.model(I.F, T); A = I.model(I.A, T)[0] / 100; R = field.RADII
    near = lambda a, q: [cv2.dilate(a.astype(np.float32), np.ones((2 * r + 1, 2 * r + 1), np.uint8)) if r else a.astype(np.float32) for r in q]; return near(V, R) + near(dF / 10, R) + near(A, R) + [dR / 10, near(dR / 10, (6,))[0]], V, dR, dF, cR, cF, I.type_at(T)[0]


def picture(I, C, T, X):                                      # -> dBZ x how solid as drawn, and P
    f, V, dR, dF, cR, cF, snow = X; P = field.season(C, field.chance(C, T, f, I.nbm_at(T), snow), snow, I.t0); P = field.snow_mix(C, P, I.nbm_at(T, I.fall), snow); ours = field.smooth(.45, .55, V); w = float(np.clip((C['hand_end'] - T) / (C['hand_end'] - 120), 0, 1)); fade = float(np.clip((C['fade_end'] - T) / (C['fade_end'] - 120), 0, 1))
    so = np.where(cF, w * ours + (1 - w) * field.solidity(C, P, 0.), ours * fade) * cR; a = np.exp(-(T - 120) / 180); qr, qf = a * np.maximum(ours, .02) * (dR >= 5), (1 - a) * (dF >= 5) * cF; return so, np.where(qr + qf > 0, (qr * dR + qf * dF) / np.maximum(qr + qf, 1e-6), 0), P


def steady(Z, mins):
    """how evenly the drawn storms move, measured on the pictures alone: between neighbors the best match of boxes of 300 km (km/h), and how much that changes from one step to the next"""
    S, M, o, z = 68, 20, [], []
    for (a, b), (ta, tb) in zip(zip(Z, Z[1:]), zip(mins, mins[1:])):
        q = {}
        for y in range(0, a.shape[0] - S, S):
            for x in range(0, a.shape[1] - S, S):
                A, y0, x0 = a[y:y + S, x:x + S], max(0, y - M), max(0, x - M); B = b[y0:y + S + M, x0:x + S + M]
                if (A > 8).mean() < .03 or (B > 8).mean() < .02: continue
                R = cv2.matchTemplate(np.float32(B), np.float32(A), cv2.TM_CCOEFF_NORMED); _, c, _, (i, j) = cv2.minMaxLoc(R)
                if c > .5 and 0 < i < R.shape[1] - 1 and 0 < j < R.shape[0] - 1:      # to a part of a cell: the top of a parabola
                    p = lambda l, m, r: .5 * (l - r) / (l - 2 * m + r) if l - 2 * m + r < 0 else 0.; q[y, x] = np.array([i + p(R[j, i - 1], c, R[j, i + 1]) + x0 - x, j + p(R[j - 1, i], c, R[j + 1, i]) + y0 - y]) * 4.4 * .77 / (tb - ta) * 60; z.append(c)
        o.append(q)
    return [float(np.hypot(*(p[k] - q[k]))) for p, q in zip(o, o[1:]) for k in p if k in q], z


def went(a, b, on, S=68, M=20):                               # how far the storms went from a to b (cells), by box of 300 km: {box: (east, south)} where the match is clear
    q = {}
    for y in range(0, a.shape[0] - S, S // 2):
        for x in range(0, a.shape[1] - S, S // 2):
            A, y0, x0 = a[y:y + S, x:x + S], max(0, y - M), max(0, x - M); B = b[y0:y + S + M, x0:x + S + M]
            if (A > on).mean() < .04 or (B > on).mean() < .04: continue
            _, c, _, (i, j) = cv2.minMaxLoc(cv2.matchTemplate(np.float32(B), np.float32(A), cv2.TM_CCOEFF_NORMED))
            if c > .5: q[y, x] = i + x0 - x, j + y0 - y
    return q


def rows(p, way):
    z = np.load(p + '/in.npz'); I, C = One(z, WAYS[way]), field.config(); import t3, t9; st = t3.stations(); b = dict(west=-130., east=-60., south=20., north=55.); m = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2)); lat, lon = [np.array([s[k] for s in st], float) for k in ('lat', 'lon')]
    cx = np.floor((lon + 130) / 70 * I.W).astype(int); cy = np.floor((m(55.) - m(lat)) / (m(55.) - m(20.)) * I.H).astype(int); ok = (cx >= 0) & (cy >= 0) & (cx < I.W) & (cy < I.H); cx, cy = cx.clip(0, I.W - 1), cy.clip(0, I.H - 1); d = dt.datetime.strptime(os.path.basename(p)[:8], '%Y%m%d').date(); t9.STEPS = T_; Y = t9.truth_steps(d, I.t0, [s['id'] for s in st]); fl = np.load(p + '/flag.npz')['flag']; o, sc, Z, D, mins = [], [], [], {}, field.frame_minutes(I.hours[-1])
    for T in sorted(set(T_) | set(mins)):
        X = inputs(I, T); so, dz, P = picture(I, C, T, X)
        if T in mins: Z.append(cv2.GaussianBlur((so * dz).astype(np.float32), (0, 0), 1))
        if T not in T_: continue
        i = T_.index(T); f, *_, cR, cF, sn = X; u = ok & (cR & cF)[cy, cx] & np.isfinite(Y[i]); o.append(np.column_stack([np.full(u.sum(), d.toordinal()), np.full(u.sum(), T), Y[i][u], P[cy, cx][u], sn[cy, cx][u], I.nbm_at(T)[cy, cx][u], *[q[cy, cx][u] for q in f]]).astype(np.float32))
        k = cR & cF & (fl[i] != 255); ob = (fl[i] == 1).astype(np.float32); s_ = np.where(k, so, 0).astype(np.float32); ob = np.where(k, ob, 0); hit = float((s_ * ob).sum()); a = [T, hit, float(s_.sum()), float(ob.sum())]
        for n in (7, 21): g = lambda q: cv2.blur(q, (n, n)); fo, oo = g(s_), g(ob); a += [float(((fo - oo) ** 2)[k].sum()), float((fo ** 2 + oo ** 2)[k].sum())]
        sc.append(a)
        D[T] = cv2.GaussianBlur((so * dz).astype(np.float32), (0, 0), 1), cv2.GaussianBlur(np.where(fl[i] == 255, 0, fl[i]).astype(np.float32), (0, 0), 1.5)
    mv = []                                                   # over 30 minutes: how the storms really went (the radars' flag), how they are drawn to go, what the motion file says (km/h)
    for t in (150, 180, 210, 240, 270, 300):
        ob, dr = went(D[t][1], D[t + 30][1], .3), went(D[t][0], D[t + 30][0], 5); a = np.exp(-(t - 105) / 180); v = a * I.fc + (1 - a) * I.mflow(I.pair(t + 15)[0]); k = 4.4 * .77 * 2
        for q in ob:
            if q in dr: b_ = slice(q[0], q[0] + 68), slice(q[1], q[1] + 68); w = D[t][0][b_] > 5; mv.append([t, *(x * k for x in ob[q]), *(x * k for x in dr[q]), *(float(v[b_][w][:, e].mean()) * 3 * k for e in (0, 1))])
    c, mt = steady(Z, mins); return np.concatenate(o), np.array(sc), np.array(c), np.array(mt), np.array(mv, float).reshape(-1, 7), d.toordinal()


def truth(p):
    if os.path.exists(p + '/flag.npz'): return
    import t9; z = np.load(p + '/in.npz'); t0 = dt.datetime.fromisoformat(str(z['t0'])); la, lo = t9.regional_latlon({'bounds': dict(west=-130., east=-60., south=20., north=55.), 'levels': {'regional': {'width': z['reg'].shape[1], 'height': z['reg'].shape[0]}}}); i, j = np.round((54.995 - la) / .01).astype(int), np.round((lo + 129.995) / .01).astype(int); ins = (i >= 0) & (i < 3500) & (j >= 0) & (j < 7000); o = []
    for T in T_:
        f = t9.mrms_flag(t0 + dt.timedelta(minutes=T)); q = np.full(la.shape, 255, np.uint8)
        if f is not None: v = f[i.clip(0, 3499), j.clip(0, 6999)]; q = np.where(ins & (v > -3), (v > 0).astype(np.uint8), 255).astype(np.uint8)
        o.append(q)
    np.savez_compressed(p + '/flag.t.npz', flag=np.stack(o)); os.replace(p + '/flag.t.npz', p + '/flag.npz')


if __name__ == '__main__':
    what = sys.argv[1]
    if what == 'truth':
        for p in sorted(glob.glob(sys.argv[2] + '/2*')):
            if os.path.exists(p + '/in.npz'): truth(p)
    elif what == 'rows':
        d, out, way = sys.argv[2:5]; k, n = map(int, (sys.argv[5] if len(sys.argv) > 5 else '0/1').split('/')); os.makedirs(f'{out}/{way}', exist_ok=True)
        for p in sorted(glob.glob(d + '/2*'))[k::n]:
            o = f'{out}/{way}/{os.path.basename(p)}.npz'
            if os.path.exists(o) or not os.path.exists(p + '/flag.npz'): continue
            r, s, c, mt, mv, day = rows(p, way); np.savez_compressed(o, rows=r, score=s, change=c, match=mt, went=mv, day=day)
    else:
        out, part = sys.argv[2:4]; W = sys.argv[4:]; F = [f for f in sorted(os.path.basename(x) for x in glob.glob(f'{out}/{W[0]}/*.npz')) if (int(f[6:8]) == 15) == (part == 'held') and all(os.path.exists(f'{out}/{w}/{f}') for w in W)]; print(part, len(F), 'runs'); rng = np.random.default_rng(1); base = {}
        for w in W:
            Z = [np.load(f'{out}/{w}/{f}') for f in F]; day = np.array([int(z['day']) for z in Z]); u = np.unique(day); S = np.stack([z['score'] for z in Z]); ln = f'{w:7s}'
            for nm, m in (('130-180', S[0, :, 0] <= 180), ('210-330', S[0, :, 0] > 180)):
                q = np.stack([S[day == x][:, m].sum((0, 1)) for x in u]); pick = np.vstack([np.arange(len(u))[None], rng.integers(0, len(u), (2000, len(u)))]); g = q[pick].sum(1); v = {'CSI': g[:, 1] / (g[:, 2] + g[:, 3] - g[:, 1]), 'FSS31': 1 - g[:, 4] / g[:, 5], 'FSS92': 1 - g[:, 6] / g[:, 7], 'bias': g[:, 2] / g[:, 3]}; ln += f' | {nm}'
                R = [z['rows'] for z in Z]; b_ = np.array([[(((r[:, 3] - r[:, 2]) ** 2) * k).sum(), k.sum()] for r in R for k in [(r[:, 1] <= 180) == (nm == '130-180')]]); b_ = np.stack([b_[day == x].sum(0) for x in u])[pick].sum(1); v['Brier'] = b_[:, 0] / b_[:, 1]; rng = np.random.default_rng(1)
                for n, x in v.items():
                    ln += f' {n} {x[0]:.4f}'
                    if w == W[0]: base[nm, n] = x
                    else: e = x - base[nm, n]; ln += f' ({e[0]:+.4f} [{np.percentile(e[1:], 2.5):+.4f},{np.percentile(e[1:], 97.5):+.4f}])'
            c = np.concatenate([z['change'] for z in Z]); mt = np.concatenate([z['match'] for z in Z]); print(ln, f'| uneven motion km/h median {np.median(c):.1f} p90 {np.percentile(c, 90):.1f}; shape kept {mt.mean():.3f}'); g = np.concatenate([z['went'] for z in Z]); e = lambda i: np.hypot(g[:, i] - g[:, 1], g[:, i + 1] - g[:, 2]); print(f'         against how the storms really went, n {len(g)}: drawn off by median {np.median(e(3)):.1f} mean {e(3).mean():.1f} km/h, the motion file {np.median(e(5)):.1f} mean {e(5).mean():.1f}; real speed median {np.median(np.hypot(g[:, 1], g[:, 2])):.0f}, drawn {np.median(np.hypot(g[:, 3], g[:, 4])):.0f}, file {np.median(np.hypot(g[:, 5], g[:, 6])):.0f}')
