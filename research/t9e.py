"""T9e, the corridor (RESEARCH.md section 35d): inside the range of maps the data cannot tell apart, change the drawn area as little as possible.

Fixed before any run. At each 5-minute frame with weight w on the radar part (t9d.py's ramp), the range at each pixel lies between the
matched mix (t9d.py's P2) at weight w + d and at weight w - d, with d = min(0.25, w, 1 - w): 0.25 is the step between weights that
section 35b's development dates could not tell apart, and d is 0 at 150 minutes and before (the radar part) and at 300 and after (the
NBM). A pixel is drawn wet where the range lies wholly at 0.5 or more, dry where it lies wholly below, and otherwise keeps its state of
the frame before (H). Compared on the same held-out runs with P2 and S (t9d.py): jumps between frames, FSS, CSI, POD, FAR, bias against
the MRMS flag and CSI at stations. Pass: H no worse than P2 (FSS and station CSI, 95% intervals over dates) and smaller jumps.

    python3 t9e.py run [N]       rerun the held-out issue times (N processes, default 3)
    python3 t9e.py score         -> results/t9e.json
Writes $WW_DATA/t9/co_YYYYmmddHHMM.npz.
"""
import sys, os, json, shutil, tempfile, subprocess, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t3, t9, t9c, t9d

OUT = t9.OUT
STEPS, LEADS, weight, match = t9d.STEPS, t9d.LEADS, t9d.weight, t9d.match
KINDS = ('H', 'P2', 'S')
D = 0.25


def sample(t, out):
    from PIL import Image
    meta = json.load(open(f'{out}/out/meta.json'))
    pr = meta['precip']; t0 = dt.datetime.strptime(meta['issued'][:19], '%Y-%m-%dT%H:%M:%S')
    def frame(m):
        img = np.asarray(Image.open(os.path.join(out, 'detail', pr['base'].strip('/'), 'regional', ('o0' if m == 0 else f'f{m}') + '.png')))
        return img[..., 0] if img.ndim == 3 else img
    cov = frame(0) > 0
    st = t3.stations(); lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])
    b, lv = meta['bounds'], meta['levels']['regional']; W, H = lv['width'], lv['height']
    cx = np.floor((lon - b['west']) / (b['east'] - b['west']) * W).astype(int)
    yN, yS = t3.merc_y(b['north']), t3.merc_y(b['south'])
    cy = np.floor((yN - np.array([t3.merc_y(a) for a in lat])) / (yN - yS) * H).astype(int)
    sok = (cx >= 0) & (cy >= 0) & (cx < W) & (cy < H); cx, cy = np.clip(cx, 0, W - 1), np.clip(cy, 0, H - 1)
    M = t9.maps(meta)
    h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1)
    hours = [h1 + dt.timedelta(hours=k) for k in range(7)]
    nreg = [t9.nbm_hour(t0, h + dt.timedelta(hours=1))[M['nbm']] for h in hours]
    mids = np.array([((h + dt.timedelta(minutes=30)) - t0).total_seconds() / 60 for h in hours])
    def chance(m):
        k = int(np.clip(np.searchsorted(mids, m) - 1, 0, len(mids) - 2)); a = np.clip((m - mids[k]) / 60.0, 0, 1)
        return np.nan_to_num((1 - a) * nreg[k] + a * nreg[k + 1])
    valid = cov & np.all([np.isfinite(x) for x in nreg], 0)
    state = None
    def drawn(m):
        nonlocal state
        c = chance(m); w = weight(m)
        if m <= 300:
            fr = frame(m); val = np.where(fr > 0, (fr.astype(np.float32) - 1) / 20.0, 0.0)
        else:
            val = np.zeros_like(c)
        sv, sc = np.sort(val[valid]), np.sort(c[valid])
        def p2(x):
            if x >= 1:
                return val
            if x <= 0:
                return c
            return match(x * val + (1 - x) * c, x * sv + (1 - x) * sc, valid)
        d = min(D, w, 1 - w)
        a, b_ = p2(w + d), p2(w - d)
        lo, hi = np.minimum(a, b_), np.maximum(a, b_)
        wet, dry = lo >= 0.5, hi < 0.5
        state = wet if state is None else (wet | (state & ~dry))
        out = {'H': state.copy(), 'P2': p2(w) >= 0.5, 'S': (val >= 0.5) if m <= 180 else (c >= 0.5)}
        return {k: v & valid for k, v in out.items()}
    res = {'issued': np.array(str(t0))}
    J = {k: np.zeros((len(STEPS), 3)) for k in KINDS}; prev = None
    st_draw = np.zeros((len(LEADS), len(KINDS), len(st)), np.int8) - 1
    for i, m in enumerate(STEPS):
        d = drawn(m)
        if prev is not None:
            for k in KINDS:
                J[k][i] = [np.sum(d[k] ^ prev[k]), d[k].sum(), prev[k].sum()]
        prev = d
        if m in LEADS:
            li = LEADS.index(m)
            for j, k in enumerate(KINDS):
                st_draw[li, j] = np.where(sok & valid[cy, cx], d[k][cy, cx], -1)
            fl = t9.mrms_flag(t0 + dt.timedelta(minutes=m))
            if fl is None:
                continue
            mi, mj = np.clip(M['mi'], 0, fl.shape[0] - 1), np.clip(M['mj'], 0, fl.shape[1] - 1)
            f2 = fl[mi, mj]; inside = (M['mi'] >= 0) & (M['mi'] < fl.shape[0]) & (M['mj'] >= 0) & (M['mj'] < fl.shape[1])
            o = f2 > 0; okm = valid & inside & (f2 > -3)
            for k in KINDS:
                res[f'fss_{k}{m}'], res[f'ct_{k}{m}'] = t9.fss_sums(d[k], o, okm)
    for k in KINDS:
        res[f'j{k}'] = J[k]
    res['st'] = st_draw
    return res


def run_job(at):
    fn = f'{OUT}/co_{at}.npz'
    if os.path.exists(fn):
        return at, 'cached'
    tmp = tempfile.mkdtemp(dir=os.environ.get('WW_TMP'))
    try:
        r = subprocess.run([sys.executable, t9c.__file__, 'one', at, tmp], capture_output=True, text=True, timeout=2400)
        if not os.path.exists(f'{tmp}/out/meta.json'):
            return at, 'FAIL run ' + (r.stdout[-200:] + r.stderr[-400:]).replace('\n', ' | ')
        np.savez_compressed(fn, **sample(dt.datetime.strptime(at, '%Y%m%d%H%M'), tmp))
        return at, 'ok'
    except Exception as e:
        import traceback
        return at, f'FAIL {e} {traceback.format_exc()[-300:]}'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def score():
    ids = [s['id'] for s in t3.stations()]
    fs, ct, sc = {}, {}, {}
    J = {k: np.zeros((len(STEPS), 3)) for k in KINDS}; nrun = 0
    for d in t3.HELD:
        for t in t3.issues(d):
            fn = f'{OUT}/co_{t:%Y%m%d%H%M}.npz'
            if not os.path.exists(fn):
                continue
            z = np.load(fn); nrun += 1; t0 = dt.datetime.fromisoformat(str(z['issued']))
            for k in KINDS:
                J[k] += z[f'j{k}']
            for key in z.files:
                if key.startswith('fss_'):
                    r = fs.setdefault(key[4:], {}); r[d] = r.get(d, 0) + z[key].ravel()
                elif key.startswith('ct_'):
                    r = ct.setdefault(key[3:], {}); r[d] = r.get(d, 0) + z[key]
            old = t9.STEPS; t9.STEPS = LEADS
            try:
                y = t9.truth_steps(d, t0, ids)
            finally:
                t9.STEPS = old
            for i, m in enumerate(LEADS):
                ok = np.isfinite(y[i]); o = y[i] == 1
                for j, k in enumerate(KINDS):
                    f = z['st'][i, j]; okk = ok & (f >= 0); f = f == 1
                    r = sc.setdefault(f'{k}{m}', {})
                    r[d] = r.get(d, 0) + np.array([(f & o & okk).sum(), (~f & o & okk).sum(), (f & ~o & okk).sum()])
    res = {'runs': nrun, 'steps': list(STEPS), 'jump': {}, 'area': {}, 'mrms': {}, 'stations': {}, 'diff': {}}
    for k in KINDS:
        res['jump'][k] = [round(float(J[k][i, 0] / max((J[k][i, 1] + J[k][i, 2]) / 2, 1)), 4) for i in range(len(STEPS))]
        res['area'][k] = [int(J[k][i, 1]) for i in range(len(STEPS))]
    csi = lambda c: c[0] / max(c[0] + c[1] + c[2], 1)
    L = len(t9.WIN) * 2
    for m in LEADS:
        for k in KINDS:
            key = f'{k}{m}'
            s = np.sum(list(fs[key].values()), 0).reshape(len(t9.WIN), 2)
            res['mrms'][key] = {'fss': {str(t9.WIN[j]): round(1 - s[j, 0] / s[j, 1], 4) for j in range(len(t9.WIN))},
                                **t9c.cats(np.sum(list(ct[key].values()), 0))}
            res['stations'][key] = t9c.cats(np.sum(list(sc[key].values()), 0))
        for k, base in (('H', 'P2'), ('H', 'S')):
            A, B, Ac, Bc = fs[f'{k}{m}'], fs[f'{base}{m}'], ct[f'{k}{m}'], ct[f'{base}{m}']
            com = {d: np.concatenate([A[d], B[d], Ac[d], Bc[d]]) for d in A if d in B}
            for j in range(len(t9.WIN)):
                res['diff'][f'{k}-{base} {m} fss{t9.WIN[j]}'] = t9.boot_ratio(
                    com, lambda s, j=j: (1 - s[2 * j] / s[2 * j + 1]) - (1 - s[L + 2 * j] / s[L + 2 * j + 1]))
            res['diff'][f'{k}-{base} {m} csi'] = t9.boot_ratio(com, lambda s: csi(s[2 * L:2 * L + 3]) - csi(s[2 * L + 3:2 * L + 6]))
            S, T = sc[f'{k}{m}'], sc[f'{base}{m}']; cs = {d: np.concatenate([S[d], T[d]]) for d in S if d in T}
            res['diff'][f'{k}-{base} {m} station csi'] = t9.boot_ratio(cs, lambda s: csi(s[:3]) - csi(s[3:]))
    os.makedirs(t9.RES, exist_ok=True)
    json.dump(res, open(f'{t9.RES}/t9e.json', 'w'), indent=1)
    return res


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'run':
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        todo = [f'{t:%Y%m%d%H%M}' for d in t3.HELD for t in t3.issues(d)]
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(run_job, todo)):
                print(i + 1, len(todo), at, s, flush=True)
    elif cmd == 'score':
        r = score()
        print(r['runs'], 'runs')
        for k in KINDS:
            j = np.array(r['jump'][k]); i = int(np.argmax(j[25:])) + 25
            print(k, 'max jump past 120', round(float(j[i]), 3), 'at', STEPS[i], 'median 125-330', round(float(np.median(j[25:])), 3))
        for key, v in r['mrms'].items():
            print(' ', key, v['fss']['13'], v['csi'], v['bias'], '| stations', r['stations'][key]['csi'])
