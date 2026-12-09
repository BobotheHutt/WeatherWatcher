"""Model-displacement test (RESEARCH.md section 4).

Question: if the HRRR has the rain in the wrong place right now, does shifting its next 12 hours by the offset measured against
radar make the forecast better?

At each issue time T the offset field is DIS optical flow from the HRRR's field for T (its 2-hour forecast) to the MRMS frame at T,
computed on images of reflectivity, smoothed and capped. The forecast for T + L hours is the HRRR field for that time moved by the
offset times a weight exp(-L / tau). Scored against MRMS at T + L inside the HRRR domain, on the 0.04 degree grid.

Methods (name@{json parameters}):
  persist           MRMS at T
  extrap            radar extrapolation (the site's method: trajectory tracing, light blur, probability matching), for reference
  hrrr              the HRRR run started at T-2h, unchanged (the baseline)
  shift@{...}       hrrr moved by the measured offset. Parameters: sig (smoothing, cells), tau (hours; 0 = no decay), ds (flow computed
                    on a grid coarser by this factor), cap (largest shift, cells)
  hrrrpm            hrrr with values mapped so that the HRRR field for T has the MRMS value distribution at T (amplitude only)
  shiftpm@{...}     shift, then the same value mapping
  hrrrqm            hrrr with a fixed value mapping learned once from all development dates (an ordinary bias correction;
                    built with `displace.py qm`, never from held-out dates)
  shiftqm@{...}     shift, then the fixed mapping
  blend@{...}       radar extrapolation handed over to shiftqm (or shiftpm with "amp": "now"): weight on extrapolation
                    exp(-L / tb) hours, values averaged; with "match": 1 the average then takes the value distribution of
                    the member with the larger weight (probability matching); with "blur": c, the result is then smoothed
                    like the radar forecast (Gaussian, sigma c x lead in minutes, in cells) and probability matched to itself

    python3 displace.py qm                     (fixed mapping from development dates)
    python3 displace.py dev|A 'method;method@{...};...' OUT.json
Results: {"res": {"method|lead_h|region|thr|date": [hits, misses, false alarms, observed, fss5 num, fss5 den, fss21 num, fss21 den]}}
"""
import sys, os, json, math, datetime as dt, multiprocessing as mp
import numpy as np, cv2

DATA = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
HR, MR = f'{DATA}/hrrr', f'{DATA}/mrms'
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
ISSUES, LEADS, THR = (3, 9, 15, 21), tuple(range(0, 13)), (20, 30, 40)
LAG = int(os.environ.get('WW_LAG', 2))   # hours between the HRRR run start and T; 1 assumes the run that started 1 h earlier is
                                         # complete at T (in fact its 13-hour field arrives about 15 minutes after T)
OUTSIDE = 255
W105 = 625   # column of 105W


def img8(v):
    v = np.where(v < 10, 0, v)
    return (np.clip(v, 0, 70) / 70 * 255).astype(np.uint8)


def load_h(init, fh):
    f = f'{HR}/{init:%Y%m%d%H}_f{fh:02d}.npy'
    return np.load(f) if os.path.exists(f) else None


def load_m(t):
    f = f'{MR}/{t:%Y%m%d%H%M}_4.npy'
    return np.load(f).astype(np.float32) if os.path.exists(f) else None


_dis = None
def offset(model_now, obs_now, sig, ds, cap):
    """flow from the model field to the observed field, in cells of the 0.04 degree grid"""
    global _dis
    if _dis is None:
        _dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    a, b = img8(model_now), img8(obs_now)
    if ds > 1:
        h, w = a.shape
        a = a[:h // ds * ds, :w // ds * ds].reshape(h // ds, ds, w // ds, ds).max(axis=(1, 3))
        b = b[:h // ds * ds, :w // ds * ds].reshape(h // ds, ds, w // ds, ds).max(axis=(1, 3))
    fl = _dis.calc(a, b, None)
    if ds > 1:
        fl = cv2.resize(fl, (model_now.shape[1], model_now.shape[0]), interpolation=cv2.INTER_LINEAR) * ds
    if sig > 0:
        fl = cv2.GaussianBlur(fl, (0, 0), sig)
    if cap:
        m = np.hypot(fl[..., 0], fl[..., 1])
        k = np.minimum(1, cap / np.maximum(m, 1e-6))
        fl = fl * k[..., None]
    return fl


_grid = None
def move(field, fl, wgt):
    global _grid
    if _grid is None:
        h, w = field.shape
        _grid = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    gx, gy = _grid
    return cv2.remap(field, gx - fl[..., 0] * wgt, gy - fl[..., 1] * wgt, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def value_map(model_now, obs_now, mask):
    """lookup table (0..95) so that model_now's value distribution matches obs_now's inside the mask"""
    mv = np.rint(model_now[mask]).astype(int); ov = np.rint(obs_now[mask]).astype(int)
    cm = np.cumsum(np.bincount(mv, minlength=96)[:96]) / mv.size
    co = np.cumsum(np.bincount(ov, minlength=96)[:96]) / ov.size
    return np.searchsorted(co, cm, side='left').clip(0, 95).astype(np.float32)


def qm_table():
    return np.array(json.load(open(f'{DATA}/hrrr_qm.json'))['lut'], dtype=np.float32)


def build_qm():
    hm, ho = np.zeros(96), np.zeros(96)
    for day in [dt.date(2025, m, d) for m in range(1, 13) for d in (8, 22)]:
        for hr in ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr); init = T - dt.timedelta(hours=LAG)
            for L in LEADS:
                h, o = load_h(init, LAG + L), load_m(T + dt.timedelta(hours=L))
                if h is None or o is None:
                    continue
                m = h != OUTSIDE
                hm += np.bincount(h[m].astype(int), minlength=96)[:96]
                ho += np.bincount(np.rint(o[m]).astype(int), minlength=96)[:96]
    cm, co = np.cumsum(hm) / hm.sum(), np.cumsum(ho) / ho.sum()
    lut = np.searchsorted(co, cm, side='left').clip(0, 95)
    json.dump({'dates': 'development (8th and 22nd of each month, 2025)', 'lut': lut.tolist()}, open(f'{DATA}/hrrr_qm.json', 'w'))
    print('lut 20/30/40 dBZ ->', lut[20], lut[30], lut[40])


def extrap_all(prev, cur):
    import nowcast as P     # pipeline/nowcast.py: the site's method
    fc = P.forecast(prev, cur, tuple(60 * L for L in LEADS if L > 0))[0]
    return {L: (cur if L == 0 else fc[60 * L]) for L in LEADS}


def parse(spec):
    name, _, p = spec.partition('@')
    return name, (json.loads(p) if p else {})


def run_issue(day, hour, specs):
    T = dt.datetime(day.year, day.month, day.day, hour)
    init = T - dt.timedelta(hours=LAG)
    H = {L: load_h(init, LAG + L) for L in LEADS}
    O = {L: load_m(T + dt.timedelta(hours=L)) for L in LEADS}
    if H[0] is None or O[0] is None:
        return {}
    mask0 = H[0] != OUTSIDE
    model_now = np.where(mask0, H[0], 0).astype(np.float32)
    flows, lut, ext, out = {}, None, None, {}
    for spec in specs:
        name, p = parse(spec)
        fc = {}
        for L in LEADS:
            if H[L] is None or O[L] is None:
                continue
            hL = np.where(H[L] != OUTSIDE, H[L], 0).astype(np.float32)
            if name == 'persist':
                f = O[0]
            elif name == 'extrap':
                if ext is None:
                    prev = load_m(T - dt.timedelta(minutes=10))
                    if prev is None:
                        break
                    ext = extrap_all(prev, O[0])
                f = ext[L]
            elif name in ('hrrr', 'hrrrpm', 'hrrrqm'):
                f = hL
            elif name in ('shift', 'shiftpm', 'shiftqm', 'blend'):
                key = (p.get('sig', 8), p.get('ds', 1), p.get('cap', 40))
                if key not in flows:
                    flows[key] = offset(model_now, O[0], *key)
                tau = p.get('tau', 0)
                f = move(hL, flows[key], math.exp(-L / tau) if tau else 1.0)
            else:
                raise ValueError(name)
            amp = 'now' if name.endswith('pm') else 'clim' if (name.endswith('qm') or name == 'blend') else None
            if name == 'blend' and p.get('amp') == 'now':
                amp = 'now'
            if amp == 'now':
                if lut is None:
                    lut = value_map(model_now, O[0], mask0)
                f = lut[np.rint(np.clip(f, 0, 95)).astype(int)]
            elif amp == 'clim':
                f = QM[np.rint(np.clip(f, 0, 95)).astype(int)]
            if name == 'blend':
                if ext is None:
                    prev = load_m(T - dt.timedelta(minutes=10))
                    if prev is None:
                        break
                    ext = extrap_all(prev, O[0])
                a = math.exp(-L / p.get('tb', 2))
                g = a * ext[L] + (1 - a) * f
                if p.get('match'):   # restore the intensity distribution of the member with the larger weight
                    import nowcast as P
                    g = P.prob_match(g.astype(np.float32), (ext[L] if a >= 0.5 else f).astype(np.float32))
                if p.get('blur') and L > 0:   # the radar forecast's smoothing (sigma 0.04 cells per minute of lead), values kept
                    import nowcast as P
                    g = P.prob_match(cv2.GaussianBlur(g.astype(np.float32), (0, 0), p['blur'] * 60 * L), g.astype(np.float32))
                f = g
            fc[L] = f
        for L, f in fc.items():
            m = (H[L] != OUTSIDE) & mask0
            o = np.where(m, O[L], 0); f = np.where(m, f, 0)
            for reg, sl in (('all', slice(None)), ('west', slice(0, W105)), ('east', slice(W105, None))):
                for thr in THR:
                    F, Ob = f[:, sl] >= thr, o[:, sl] >= thr
                    row = [int((F & Ob).sum()), int((~F & Ob).sum()), int((F & ~Ob).sum()), int(Ob.sum())]
                    for n in (5, 21):
                        pf = cv2.blur(F.astype(np.float32), (n, n)); po = cv2.blur(Ob.astype(np.float32), (n, n))
                        row += [float(((pf - po) ** 2).sum()), float((pf ** 2).sum() + (po ** 2).sum())]
                    key = f'{spec}|{L}|{reg}|{thr}|{day}'
                    a = out.setdefault(key, [0] * 4 + [0.0] * 4)
                    for i, v in enumerate(row):
                        a[i] += v
    return out


QM = None
def run_day(args):
    global QM
    day, specs = args
    cv2.setNumThreads(1)
    if QM is None and any(x.startswith(('hrrrqm', 'shiftqm', 'blend')) for x in specs):
        QM = qm_table()
    res = {}
    for h in ISSUES:
        for k, v in run_issue(day, h, specs).items():
            a = res.setdefault(k, [0] * 4 + [0.0] * 4)
            for i, x in enumerate(v):
                a[i] += x
    return day, res


if __name__ == '__main__':
    if sys.argv[1] == 'qm':
        build_qm(); sys.exit()
    which, specs, outf = sys.argv[1], sys.argv[2].split(';'), sys.argv[3]
    days = [dt.date(2025, m, d) for m in range(1, 13) for d in ((8, 22) if which == 'dev' else (15,))]
    res = {}
    with mp.Pool(4) as pool:
        for day, r in pool.imap_unordered(run_day, [(d, specs) for d in days]):
            res.update(r)
            print('done', day, flush=True)
    json.dump({'res': res}, open(outf, 'w'))
