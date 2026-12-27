"""Which way storms go 3 and 5 hours from now in Hawaii, Puerto Rico and Alaska, for the arrows of the hours after the radar's own (docs/RESEARCH.md section 77).

    python research/areas_motion/later.py get DIR AREA PART/OF | score DIR dev|held
2026, two moments a day that go round the clock: the 8th and 22nd to choose on, the 15th held out. Truth: the storms' motion of the hour to then, as pipeline/region.py measures it, where an arrow then stands (an echo of 25 dBZ). Said beforehand: the motion of the last hour kept (hold), or GFS's wind of its last run then out."""
import sys, os, glob, datetime as dt, numpy as np, cv2; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import region as G, radarfield as F, radarmap as V, hail; H = dt.timedelta(hours=1); LV = (925, 850, 700); LEADS = (3, 5)
def none(*a, **k): raise RuntimeError('not needed')


def get(d, area, k, n):
    import pygrib; hail.Hail = none; A = G.AREAS[area]; F.use(*A['size']); cv2.setNumThreads(1); os.makedirs(f'{d}/{area}', exist_ok=True)
    T = [dt.datetime(2026, m, q, (12 * i + 5 * m + q) % 24, 20) for m in range(1, 13) for q in (8, 15, 22) for i in range(2)]; T = [t for t in T if t < dt.datetime(2026, 12, 26)]
    for t in T[k::n]:
        o = f'{d}/{area}/{t:%Y%m%d%H}.npz'
        if os.path.exists(o): continue
        try:
            R = [G.Area(A, t + h * H, models=False) for h in (0, *LEADS)]; g = R[0].grid; out = []; r = t - dt.timedelta(minutes=270); r = r.replace(hour=r.hour // 6 * 6, minute=0); mo = lambda s: s.MO[min(s.MO, key=lambda u: abs(u + 30))]
            at = lambda f, x, y: [float(cv2.remap(np.float32(f[..., c]), np.float32([[x * V.GW - .5]]), np.float32([[y * V.GH - .5]]), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0, 0]) for c in (0, 1)]; w, nn, e, s_ = g.coords; my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2)); wind = {}
            for h in (0, *LEADS):
                f = int(((t + h * H).replace(minute=0) - r).total_seconds() // 3600); u = f'{G.GFS}/gfs.{r:%Y%m%d}/{r:%H}/atmos/gfs.t{r:%H}z.pgrb2.0p25.f{f:03d}'; I = G.http(u + '.idx').decode().splitlines()
                for l in LV: wind[h, l] = [np.float32(pygrib.fromstring(G.message(G.http, u, f':{c}GRD:{l} mb:', I)).values) for c in 'UV']
            now = {tuple(p) for p in R[0].arrows()}
            for h, S in zip(LEADS, R[1:]):
                for lo, la in S.arrows():
                    x, y = (lo - w) / (e - w), (my(nn) - my(la)) / (my(nn) - my(s_))
                    if not (0 < x < 1 and 0 < y < 1): continue
                    px = V.W1 / ((e - w) / 360 * 40075 * np.cos(np.radians(la))) * .06      # m/s -> pixels a minute
                    W = [q for z in (0, h) for l in LV for v, sg in zip(wind[z, l], (1, -1)) for q in [sg * px * float(v[int(round((90 - la) * 4)), int(round((lo % 360) * 4)) % 1440])]]
                    out.append([h, (lo, la) in now, *at(mo(S), x, y), *at(mo(R[0]), x, y), *W, px])
            np.save(o + '.t.npy', np.array(out).reshape(-1, 6 + 4 * len(LV) + 1)); os.replace(o + '.t.npy', o)
        except Exception as x: print(area, t, type(x).__name__, str(x)[:90], flush=True)


def score(d, part):
    for area in ('hawaii', 'puertorico', 'alaska'):
        L = [f for f in sorted(glob.glob(f'{d}/{area}/2*.npz')) if (os.path.basename(f)[6:8] == '15') == (part == 'held')]; X = [np.load(f, allow_pickle=True) for f in L]; day = np.concatenate([[int(os.path.basename(f)[:8])] * len(x) for f, x in zip(L, X)]); X = np.concatenate(X); print(area, len(L), 'moments,', len(X), 'arrows')
        nl = len(LV); y, hold = X[:, 2:4], X[:, 4:6]; w = X[:, 6:6 + 4 * nl].reshape(len(X), 2, nl, 2); px = X[:, -1]; ms = lambda v: np.hypot(*v.T) / px; moving = ms(y) > 1; C = {'hold': hold, **{f'wind {l} mb': w[:, 1, k] for k, l in enumerate(LV)}, '850 and 700': w[:, 1, 1:3].mean(1), '925, 850 and 700': w[:, 1, :3].mean(1)}
        for n, k in (('850 and 700', (1, 2)), ('700', (2,)), ('925 to 700', (0, 1, 2))): a, b = w[:, 0][:, list(k)].mean(1), w[:, 1][:, list(k)].mean(1); C[f'hold and how the wind of {n} changes'] = hold + b - a; C[f'half hold, half wind {n}'] = (hold + b) / 2
        for h in LEADS:
            q = (X[:, 0] == h) & moving; u = np.unique(day[q]); pick = np.random.default_rng(1).integers(0, len(u), (2000, len(u))); base = None; N = np.array([(day[q] == z).sum() for z in u])
            for n, v in C.items():
                a = np.degrees(np.abs(np.angle((v[q, 0] + 1j * v[q, 1]) * (y[q, 0] - 1j * y[q, 1])))); s = np.array([a[day[q] == z].sum() for z in u]); base = s if base is None else base; e = (s - base)[pick].sum(1) / N[pick].sum(1)
                if part == 'dev' or n in ('hold', *sys.argv[4:]): print(f'  +{h} h {n:42s} off by {a.mean():4.0f} deg on the whole [{np.percentile(e, 2.5):+.0f}, {np.percentile(e, 97.5):+.0f}], within 45: {100 * (a <= 45).mean():.0f}%, over 90: {100 * (a > 90).mean():.0f}%, speed off by {np.abs(ms(v[q]) - ms(y[q])).mean():.1f} of {ms(y[q]).mean():.1f} m/s')


if __name__ == '__main__': get(sys.argv[2], sys.argv[3], *map(int, sys.argv[4].split('/'))) if sys.argv[1] == 'get' else score(sys.argv[2], sys.argv[3])
