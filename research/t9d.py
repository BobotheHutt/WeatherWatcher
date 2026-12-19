"""T9d, the matched mix (decision D, REDESIGN section 8; RESEARCH.md section 35c): from 2.5 to 5 hours the map draws a mix of the radar
part carried on and the NBM chance, with the weight on the radar part falling along the ramp read from the development dates in
section 35b, and the mix probability matched so that its drawn area does not thin out in the middle.

Weight on the radar part, frozen from section 35b's development dates (linear between the points, every 5 minutes):
    1 to 150 minutes, 0.75 at 180 and 210, 0.5 at 240, 0.25 at 270, 0 at 300 and after.
Mix m = w x value + (1 - w) x chance (value: the learned estimate, chance: the NBM 1-hour chance blended between hour midpoints).
Probability matching over the covered area of the frame (the rank of each pixel in m is kept, the values are replaced):
    P2  (the candidate, chosen before any run) to the weighted quantiles of the two members, w x sorted(value) + (1 - w) x sorted(chance),
        so the drawn area moves steadily from the radar part's to the NBM's;
    P1  (shown for comparison: the method of pipeline/longrange.py) to the values of the member with the larger weight.
Drawn: 0.5 or more. Also on the same runs: U, the mix unmatched (section 35b); S, the plan of decision D (the radar part to 180 minutes,
then the NBM's 50% area); R, the radar part alone; N, the NBM's 50% area alone.

Held out (the 15th of May to November 2026, 84 runs, frames carried to 300 minutes in the harness as in t9c.py):
    jumps between consecutive frames, 5 to 330 minutes (area that appears or disappears as a share of the mean drawn area, t9.py (c));
    FSS (1, 5, 13, 41 pixels), CSI, POD, FAR and bias against the MRMS precipitation flag at 150, 180, ..., 300 minutes;
    CSI at the stations of config/stations.json against reports within 10 minutes of the valid time.
Ship rule: P2 against S, with 95% intervals over dates.

    python3 t9d.py run [N]       rerun the held-out issue times (N processes, default 3)
    python3 t9d.py score         -> results/t9d.json
Writes $WW_DATA/t9/mm_YYYYmmddHHMM.npz.
"""
import sys, os, json, shutil, tempfile, subprocess, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t3, t9, t9c

OUT = t9.OUT
STEPS = tuple(range(0, 331, 5))
LEADS = tuple(range(150, 301, 30))
KNOTS = ((150, 1.0), (180, 0.75), (210, 0.75), (240, 0.5), (270, 0.25), (300, 0.0))
KINDS = ('P2', 'P1', 'U', 'S', 'R', 'N')


def weight(m):
    return float(np.interp(m, [k[0] for k in KNOTS], [k[1] for k in KNOTS]))


def match(m, target_sorted, ok):
    """m with its covered values replaced by target_sorted in rank order"""
    out = m.copy(); idx = np.flatnonzero(ok.ravel()); order = np.argsort(m.ravel()[idx], kind='stable')
    flat = out.ravel(); flat[idx[order]] = target_sorted
    return out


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
    def drawn(m):
        c = chance(m); w = weight(m)
        if m <= 300:
            fr = frame(m); val = np.where(fr > 0, (fr.astype(np.float32) - 1) / 20.0, 0.0)
        else:
            val = np.zeros_like(c)
        mix = w * val + (1 - w) * c
        sv, sc = np.sort(val[valid]), np.sort(c[valid])
        d = {'R': val >= 0.5, 'N': c >= 0.5, 'U': mix >= 0.5, 'S': (val >= 0.5) if m <= 180 else (c >= 0.5)}
        d['P2'] = match(mix, w * sv + (1 - w) * sc, valid) >= 0.5 if 0 < w < 1 else d['U']
        d['P1'] = match(mix, sv if w >= 0.5 else sc, valid) >= 0.5 if 0 < w < 1 else d['U']
        return {k: v & valid for k, v in d.items()}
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
    fn = f'{OUT}/mm_{at}.npz'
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
            fn = f'{OUT}/mm_{t:%Y%m%d%H%M}.npz'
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
    res = {'runs': nrun, 'steps': list(STEPS), 'weights': [weight(m) for m in STEPS], 'jump': {}, 'area': {}, 'mrms': {}, 'stations': {},
           'diff': {}}
    for k in KINDS:
        res['jump'][k] = [round(float(J[k][i, 0] / max((J[k][i, 1] + J[k][i, 2]) / 2, 1)), 4) for i in range(len(STEPS))]
        res['area'][k] = [int(J[k][i, 1]) for i in range(len(STEPS))]
    csi = lambda c: c[0] / max(c[0] + c[1] + c[2], 1)
    L = len(t9.WIN) * 2
    for m in LEADS:
        for k in KINDS:
            key = f'{k}{m}'
            if key not in fs:
                continue
            s = np.sum(list(fs[key].values()), 0).reshape(len(t9.WIN), 2)
            res['mrms'][key] = {'fss': {str(t9.WIN[j]): round(1 - s[j, 0] / s[j, 1], 4) for j in range(len(t9.WIN))},
                                **t9c.cats(np.sum(list(ct[key].values()), 0))}
            res['stations'][key] = t9c.cats(np.sum(list(sc[key].values()), 0))
        for k, base in (('P2', 'S'), ('P2', 'R'), ('P2', 'N'), ('P2', 'P1'), ('P2', 'U')):
            A, B, Ac, Bc = fs[f'{k}{m}'], fs[f'{base}{m}'], ct[f'{k}{m}'], ct[f'{base}{m}']
            com = {d: np.concatenate([A[d], B[d], Ac[d], Bc[d]]) for d in A if d in B}
            for j in range(len(t9.WIN)):
                res['diff'][f'{k}-{base} {m} fss{t9.WIN[j]}'] = t9.boot_ratio(
                    com, lambda s, j=j: (1 - s[2 * j] / s[2 * j + 1]) - (1 - s[L + 2 * j] / s[L + 2 * j + 1]))
            res['diff'][f'{k}-{base} {m} csi'] = t9.boot_ratio(com, lambda s: csi(s[2 * L:2 * L + 3]) - csi(s[2 * L + 3:2 * L + 6]))
            S, T = sc[f'{k}{m}'], sc[f'{base}{m}']; cs = {d: np.concatenate([S[d], T[d]]) for d in S if d in T}
            res['diff'][f'{k}-{base} {m} station csi'] = t9.boot_ratio(cs, lambda s: csi(s[:3]) - csi(s[3:]))
    os.makedirs(t9.RES, exist_ok=True)
    json.dump(res, open(f'{t9.RES}/t9d.json', 'w'), indent=1)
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
            print(k, 'jumps 150-330', [round(x, 2) for x in r['jump'][k][30::6]], 'max past 120', round(max(r['jump'][k][25:]), 3))
        for key, v in r['mrms'].items():
            print(' ', key, v['fss']['13'], v['csi'], v['bias'], '| stations', r['stations'][key]['csi'])
