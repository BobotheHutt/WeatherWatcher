"""T4: the amount in a wet radar hour from the radar's rate, against the NBM amount, scored with gauges (REDESIGN section 3 rule 5, section 5
T4; RESEARCH.md 38).

Question: an hour the map draws wet at a place (any drawn step 0.5 or more, to 5 hours: the radar part, then A3 50; RESEARCH 35e and 36)
shows an amount. Is the amount from the radar's rate carried along the radar forecast better than the NBM's hourly amount spread over the
hour (REDESIGN section 5's fallback)?

Issues: those of t3.py (every 2 hours on the 8th and 22nd, development, and the 15th, held out, May to November 2026). Per issue:
  rate        MRMS PrecipRate (mm/h) nearest the issue scan, 4 x 4 mean onto the 4.4 km working grid, carried along the radar forecast's
              trajectories (pipeline/nowcast.py smooth_flow and trace_maps from the issue scan and the one 10 minutes earlier) with the
              forecast's own blur and probability matching (C_BLUR x lead), every 5 minutes to 300 minutes
  NBM         the NBM 1-hour amount (APCP, not the chance) from the run the timeline holds at the issue (t10.run_at), at the station's grid point
  states      the hour drawn wet at the station (stored station steps to 120 minutes, A3 50 from the stored fields after; as t10.py)
  truth       the hour's measured amount at the station (t3.py hourly amounts)
Candidates for a wet hour (each at least 0.01 in, rule 5):
  nbm         the NBM hour's amount
  radar       the sum over the hour's wet-drawn steps of the carried rate x 5 minutes
  mix         per wet step, W(t) x the radar step + (1 - W(t)) x the NBM hour / 12, with A3 50's weight W (1 to 150 minutes, 0 from 300)
Scores on the held-out dates, by hour H+1 to H+5 and in all: mean absolute error and its difference from nbm with a 95% interval over
dates, the ratio of totals (bias), and CSI, POD, FAR and bias at 0.10 and 0.25 in.

    python3 t4.py fetch           -> $WW_DATA/t4/nbmq_<run>.npz (the NBM 1-hour amount at the stations, fh 1 to 14)
    python3 t4.py sample [N]      -> $WW_DATA/t4/run_<issue>.npz
    python3 t4.py score           -> results/t4.json
"""
import sys, os, json, glob, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
import t3, t9, t3b, t10
import transition as X

OUT = f'{t3.DATA}/t4'
FHQ = 14
LEADS = tuple(range(5, 301, 5))
MM = 25.4


def fetch_run(run):
    import corrlib as C, pygrib
    os.makedirs(OUT, exist_ok=True); fn = f'{OUT}/nbmq_{run:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return run, 'cached'
    st = t3.stations(); slat = np.array([s['lat'] for s in st]); slon = np.array([s['lon'] for s in st]); idx = {}
    def one(fh):
        url = f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{fh:03d}.co.grib2'
        lines = C.http(url + '.idx').decode().splitlines()
        j = next(i for i, l in enumerate(lines) if ':'.join(l.split(':')[3:]).startswith(f'APCP:surface:{fh - 1}-{fh} hour acc fcst:')
                 and 'prob' not in l)
        a = int(lines[j].split(':')[1]); b = int(lines[j + 1].split(':')[1]) - 1 if j + 1 < len(lines) else None
        m = pygrib.fromstring(C.http(url, (a, b)))
        if 'i' not in idx:
            la, lo = m.latlons(); idx['i'] = C.nearest(la, lo, slat, slon)
        return np.ma.filled(np.ma.asarray(m.values, np.float32), np.nan).ravel()[idx['i']] / MM     # kg/m2 = mm -> inches
    q = [one(1)]
    with cf.ThreadPoolExecutor(7) as ex:
        q += list(ex.map(one, range(2, FHQ + 1)))
    np.savez_compressed(fn + '.tmp.npz', q=np.stack(q)); os.replace(fn + '.tmp.npz', fn)
    return run, 'ok'


_LIST = {}
def keys_near(t, pfx, tol):
    import nowcast as N
    best = None
    for d in {t.date(), (t - dt.timedelta(hours=1)).date()}:
        if (d, pfx) not in _LIST:
            _LIST[(d, pfx)] = N.list_day(d, pfx)
        for k in _LIST[(d, pfx)]:
            kt = N.key_time(k)
            if kt and abs((kt - t).total_seconds()) <= tol and (best is None or abs((kt - t).total_seconds()) < best[0]):
                best = (abs((kt - t).total_seconds()), k)
    return best[1] if best else None


def carried_rate(t0):
    """the carried rate (mm/h) on the working grid at every lead of LEADS, and the coverage at issue"""
    import nowcast as N, cv2, gzip, pygrib
    k0 = keys_near(t0, N.PFX, 150); k1 = keys_near(t0 - dt.timedelta(minutes=10), N.PFX, 150)
    kr = keys_near(t0, 'CONUS/PrecipRate_00.00/', 300)
    if not (k0 and k1 and kr):
        raise RuntimeError('MRMS files missing')
    (cur, cov), (prev, _) = N.decode(k0), N.decode(k1)
    flow = N.smooth_flow(prev.astype(np.float32), cur.astype(np.float32))
    tm = N.trace_maps(flow, LEADS)
    v = np.asarray(pygrib.fromstring(gzip.decompress(N.http(f'{N.BASE}/{kr}'))).values, np.float32)
    r = np.where(v >= 0, v, 0).reshape(875, 4, 1750, 4).mean(axis=(1, 3)).astype(np.float32)
    out = {}
    for L in LEADS:
        px, py = tm[L]
        f = cv2.remap(r, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        s = N.C_BLUR * L
        out[L] = N.prob_match(cv2.GaussianBlur(f, (0, 0), s), f) if s > 0.3 else f
    return out, cov


def sample(fn):
    from scipy.ndimage import maximum_filter
    at = os.path.basename(fn)[:-4]; out = f'{OUT}/run_{at}.npz'
    if os.path.exists(out):
        return at, 'cached'
    try:
        import nowcast as N
        z = np.load(fn); R9 = np.load(f'{t9.OUT}/run_{at}.npz')
        t0 = dt.datetime.fromisoformat(str(z['issued']))
        rate, cov0 = carried_rate(t0)
        ok = (z['v0'] > 0) & z['valid']; idx = np.flatnonzero(ok.ravel())
        v = np.zeros((len(X.T),) + ok.shape, np.float32)
        for i, L in enumerate(X.VLEADS):
            v[X.fi(L)] = t3b.code_val(z['v'][i])
        m = X.a3(X.p2(v, z['c'].astype(np.float32) / 100, idx), ok)
        st = t3.stations(); ids = [s['id'] for s in st]; pos = {s: i for i, s in enumerate(ids)}
        sid = [str(s) for s in z['sid']]; sel = np.array([pos[s] for s in sid]); sy, sx = z['sy'].astype(int), z['sx'].astype(int)
        okst = ok[sy, sx]
        lat = np.array([st[i]['lat'] for i in sel]); lon = np.array([st[i]['lon'] for i in sel])
        wy = np.clip(((N.LAT_TOP - lat) / N.CELL).astype(int), 0, 874); wx = np.clip(((lon - N.LON_W) / N.CELL).astype(int), 0, 1749)
        at_c = R9['at'][:, sel]
        run = t10.run_at(t0); Q = np.load(f'{OUT}/nbmq_{run:%Y%m%d%H}.npz')['q'][:, sel]
        A = np.load(f'{t3.OUT}/amt_{t0:%Y%m%d}.npz'); ta = dt.datetime.fromisoformat(str(A['t0'])); amt = A['amt']
        h1 = t0.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
        res = {k: np.full((5, len(sid)), np.nan, np.float32) for k in ('radar', 'mix', 'nbm', 'y')}
        wetH = np.zeros((5, len(sid)), bool)
        for k in range(5):
            hs = h1 + dt.timedelta(hours=k); a = (hs - t0).total_seconds() / 60
            if a + 55 > 330:
                continue
            steps = [s for s in range(5, 331, 5) if a <= s < a + 60]
            wet_s = []
            for s in steps:
                if s <= 120:
                    cd = at_c[s // 5]; w = cd >= 11; c = cd > 0
                else:
                    w = m[X.fi(s)][sy, sx] >= 0.5; c = okst
                wet_s.append((s, w, c))
            covh = np.all([c for _, _, c in wet_s], 0); wet = covh & np.any([w for _, w, _ in wet_s], 0)
            fh = int(round((hs + dt.timedelta(hours=1) - run).total_seconds() / 3600))
            if not 1 <= fh <= FHQ:
                continue
            q = Q[fh - 1]
            rad = np.zeros(len(sid), np.float32); mix = np.zeros(len(sid), np.float32)
            for s, w, _ in wet_s:
                rs = (rate[s][wy, wx] if s in rate else 0) * 5 / 60 / MM
                W = float(np.interp(s, [kk[0] for kk in X.KNOTS], [kk[1] for kk in X.KNOTS]))
                rad += np.where(w, rs, 0); mix += np.where(w, W * rs + (1 - W) * np.nan_to_num(q) / 12, 0)
            hrow = round((hs + dt.timedelta(hours=1) - ta).total_seconds() / 3600)
            y = amt[hrow][sel].astype(np.float32) if 0 <= hrow < amt.shape[0] else np.full(len(sid), np.nan, np.float32)
            g = wet & np.isfinite(q) & np.isfinite(y)
            res['radar'][k] = np.where(g, np.maximum(rad, 0.01), np.nan)
            res['mix'][k] = np.where(g, np.maximum(mix, 0.01), np.nan)
            res['nbm'][k] = np.where(g, np.maximum(q, 0.01), np.nan)
            res['y'][k] = np.where(g, y, np.nan)
            wetH[k] = wet
        np.savez_compressed(out, **res)
        return at, 'ok'
    except Exception as e:
        import traceback
        return at, f'FAIL {e} {traceback.format_exc()[-400:]}'


def boot_mae(di, a, b, y, n=2000, seed=0):
    D = int(di.max()) + 1; rng = np.random.default_rng(seed)
    ea = np.bincount(di, np.abs(a - y), D); eb = np.bincount(di, np.abs(b - y), D); nn = np.bincount(di, None, D)
    out = []
    for _ in range(n):
        i = rng.integers(0, D, D); out.append((ea[i].sum() - eb[i].sum()) / max(nn[i].sum(), 1))
    return [round(float(x), 5) for x in np.percentile(out, [50, 2.5, 97.5])]


def cats(p, y, thr):
    f, o = p >= thr, y >= thr; h, mi, fa = int((f & o).sum()), int((~f & o).sum()), int((f & ~o).sum())
    return {'csi': round(h / max(h + mi + fa, 1), 4), 'pod': round(h / max(h + mi, 1), 4), 'far': round(fa / max(h + fa, 1), 4),
            'bias': round((h + fa) / max(h + mi, 1), 3)}


def score():
    rows = {'dev': [], 'held': []}
    for fn in sorted(glob.glob(f'{OUT}/run_*.npz')):
        d = dt.datetime.strptime(os.path.basename(fn)[4:12], '%Y%m%d').date(); z = np.load(fn)
        part = 'dev' if d in t3.DEV else 'held'
        for k in range(5):
            g = np.isfinite(z['y'][k])
            rows[part].append(np.column_stack([np.full(g.sum(), d.toordinal()), np.full(g.sum(), k), z['nbm'][k][g], z['radar'][k][g],
                                               z['mix'][k][g], z['y'][k][g]]))
    res = {}
    for part in ('dev', 'held'):
        T = np.concatenate(rows[part]); _, T[:, 0] = np.unique(T[:, 0], return_inverse=True); di = T[:, 0].astype(int)
        res[part] = {}
        for name, m in [('all', np.ones(len(T), bool))] + [(f'H+{k + 1}', T[:, 1] == k) for k in range(5)]:
            if not m.any():
                continue
            y = T[m, 5]; r = {'rows': int(m.sum()), 'mean_measured': round(float(y.mean()), 4)}
            for j, c in ((2, 'nbm'), (3, 'radar'), (4, 'mix')):
                p = T[m, j]
                r[c] = {'mae': round(float(np.mean(np.abs(p - y))), 5), 'ratio': round(float(p.sum() / max(y.sum(), 1e-9)), 3),
                        'c0.10': cats(p, y, 0.10), 'c0.25': cats(p, y, 0.25)}
                if c != 'nbm':
                    r[c]['mae-nbm'] = boot_mae(di[m], p, T[m, 2], y)
            res[part][name] = r
    os.makedirs(t3.RES, exist_ok=True)
    json.dump(res, open(f'{t3.RES}/t4.json', 'w'), indent=1)
    for part in ('dev', 'held'):
        print(part)
        for name, r in res[part].items():
            print(f"  {name:4s} rows {r['rows']:6d} measured {r['mean_measured']:.3f} | " + ' | '.join(
                f"{c} MAE {r[c]['mae']:.4f} ratio {r[c]['ratio']:.2f} CSI.10 {r[c]['c0.10']['csi']:.3f} CSI.25 {r[c]['c0.25']['csi']:.3f}"
                + (f" d {r[c]['mae-nbm']}" if c != 'nbm' else '') for c in ('nbm', 'radar', 'mix')))


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    if sys.argv[1] == 'fetch':
        rs = sorted({t10.run_at(t) for d in t3.DEV + t3.HELD for t in t3.issues(d)})
        for i, r in enumerate(rs):
            print(i + 1, len(rs), *fetch_run(r), flush=True)
    elif sys.argv[1] == 'sample':
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        files = sorted(f for p in ('dev', 'held') for f in glob.glob(f'{t3b.FDIR}/{p}/*.npz') if not f.endswith('_o.npz') and 'tmp' not in f)
        if len(sys.argv) > 3:
            files = files[:int(sys.argv[3])]
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(sample, files)):
                print(i + 1, len(files), at, s, flush=True)
    elif sys.argv[1] == 'score':
        score()
