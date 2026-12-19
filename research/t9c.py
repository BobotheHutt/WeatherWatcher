"""T9c, the crossover (decision D, REDESIGN section 8; RESEARCH.md section 35b): at which lead does the NBM's 50% area draw the
precipitation as well as the radar part carried on, and does a mix of the two draw better than either in between?

Runs: the live radar pipeline rerun at the issue times of t3.py (every 2 hours on the 8th and 22nd of May to November 2026, development,
and the 15th, held out; archived station reports as in t3.py), with the radar extrapolation and the learned estimate's frames carried to
300 minutes in this harness only (longrange.EXT_LEADS to 300).

At 120, 150, ..., 300 minutes after the issue, on the regional grid where the radar covers and the NBM has values:
    R    the radar part carried: the learned estimate's value 0.5 or more (the page's wet rule, site/app.js PRECIP_SHARE)
    N    the NBM 1-hour chance 0.5 or more, blended in place between the hours' midpoints (section 3 rule 3), as t9.py's A
    Mw   the mix w x value + (1 - w) x chance, 0.5 or more, for w = 0.25, 0.5, 0.75 (w = 1 is R, w = 0 is N)
Truth: the MRMS precipitation flag at the valid time (t9.mrms_flag). FSS over windows of 1, 5, 13 and 41 pixels (t9.WIN), CSI, POD, FAR
and frequency bias. Second truth, independent of the radar: the station reports (t9.truth_steps' rule, report within 10 minutes of the
valid time) at the stations of config/stations.json, scored for R, N and Mw at the same leads.

The crossover lead and the mix weights are read from the development dates and checked on the held-out dates (nothing is tuned on the 15th).

    python3 t9c.py run [N]       rerun every issue time (N processes, default 3); needs t3.py obs
    python3 t9c.py one AT OUT    one run (used by run)
    python3 t9c.py score         -> results/t9c.json
Writes $WW_DATA/t9/x_YYYYmmddHHMM.npz.
"""
import sys, os, json, shutil, tempfile, subprocess, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t3, t9

OUT = t9.OUT
END = 300
LEADS = tuple(range(120, END + 1, 30))
MIX = (0.25, 0.5, 0.75)
KINDS = ('R', 'N') + tuple(f'M{w}' for w in MIX)


def one(at, out):
    t9.END = END
    t9.one(at, out)


def sample(t, out):
    from PIL import Image
    meta = json.load(open(f'{out}/out/meta.json'))
    pr = meta['precip']; t0 = dt.datetime.strptime(meta['issued'][:19], '%Y-%m-%dT%H:%M:%S')
    def frame(m):
        img = np.asarray(Image.open(os.path.join(out, 'detail', pr['base'].strip('/'), 'regional', ('o0' if m == 0 else f'f{m}') + '.png')))
        return img[..., 0] if img.ndim == 3 else img
    f0 = frame(0); cov = f0 > 0
    # stations on the regional grid (as t9.sample)
    st = t3.stations(); lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])
    b, lv = meta['bounds'], meta['levels']['regional']; W, H = lv['width'], lv['height']
    cx = np.floor((lon - b['west']) / (b['east'] - b['west']) * W).astype(int)
    yN, yS = t3.merc_y(b['north']), t3.merc_y(b['south'])
    cy = np.floor((yN - np.array([t3.merc_y(a) for a in lat])) / (yN - yS) * H).astype(int)
    sok = (cx >= 0) & (cy >= 0) & (cx < W) & (cy < H); cx, cy = np.clip(cx, 0, W - 1), np.clip(cy, 0, H - 1)
    M = t9.maps(meta)
    h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1)
    hours = [h1 + dt.timedelta(hours=k) for k in range(6)]
    nreg = [t9.nbm_hour(t0, h + dt.timedelta(hours=1))[M['nbm']] for h in hours]
    mids = np.array([((h + dt.timedelta(minutes=30)) - t0).total_seconds() / 60 for h in hours])
    def chance(m):
        k = int(np.clip(np.searchsorted(mids, m) - 1, 0, len(mids) - 2)); a = np.clip((m - mids[k]) / 60.0, 0, 1)
        return (1 - a) * nreg[k] + a * nreg[k + 1]
    valid = cov & np.all([np.isfinite(x) for x in nreg], 0)
    res = {'issued': np.array(str(t0))}
    sv = np.zeros((len(LEADS), 2, len(st)), np.float32)        # station value and chance per lead (NaN outside)
    for i, m in enumerate(LEADS):
        fr = frame(m); val = np.where(fr > 0, (fr.astype(np.float32) - 1) / 20.0, 0.0); c = np.nan_to_num(chance(m))
        sv[i, 0] = np.where(sok & valid[cy, cx], val[cy, cx], np.nan); sv[i, 1] = np.where(sok & valid[cy, cx], c[cy, cx], np.nan)
        fl = t9.mrms_flag(t0 + dt.timedelta(minutes=m))
        if fl is None:
            continue
        mi, mj = np.clip(M['mi'], 0, fl.shape[0] - 1), np.clip(M['mj'], 0, fl.shape[1] - 1)
        f2 = fl[mi, mj]; inside = (M['mi'] >= 0) & (M['mi'] < fl.shape[0]) & (M['mj'] >= 0) & (M['mj'] < fl.shape[1])
        o = f2 > 0; okm = valid & inside & (f2 > -3)
        for k in KINDS:
            d = val >= 0.5 if k == 'R' else c >= 0.5 if k == 'N' else (float(k[1:]) * val + (1 - float(k[1:])) * c) >= 0.5
            res[f'fss_{k}{m}'], res[f'ct_{k}{m}'] = t9.fss_sums(d, o, okm)
    res['sv'] = sv
    return res


def run_job(at):
    fn = f'{OUT}/x_{at}.npz'
    if os.path.exists(fn):
        return at, 'cached'
    tmp = tempfile.mkdtemp(dir=os.environ.get('WW_TMP'))
    try:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), 'one', at, tmp], capture_output=True, text=True, timeout=2400)
        if not os.path.exists(f'{tmp}/out/meta.json'):
            return at, 'FAIL run ' + (r.stdout[-200:] + r.stderr[-400:]).replace('\n', ' | ')
        np.savez_compressed(fn, **sample(dt.datetime.strptime(at, '%Y%m%d%H%M'), tmp))
        return at, 'ok'
    except Exception as e:
        import traceback
        return at, f'FAIL {e} {traceback.format_exc()[-300:]}'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def station_truth(d, t0, ids):
    """leads x stations: 1 precipitation reported, 0 not, NaN no report within 10 minutes (t9.truth_steps at LEADS)"""
    old = t9.STEPS; t9.STEPS = LEADS
    try:
        return t9.truth_steps(d, t0, ids)
    finally:
        t9.STEPS = old


def cats(c):
    h, mi, fa = c
    return {'csi': round(h / max(h + mi + fa, 1), 4), 'pod': round(h / max(h + mi, 1), 4), 'far': round(fa / max(h + fa, 1), 4),
            'bias': round((h + fa) / max(h + mi, 1), 3)}


def score():
    ids = [s['id'] for s in t3.stations()]
    res = {'leads': list(LEADS), 'kinds': list(KINDS)}
    for part, dates in (('dev', t3.DEV), ('held', t3.HELD)):
        fs, ct, sc = {}, {}, {}                     # key -> date -> sums
        nrun = 0
        for d in dates:
            for t in t3.issues(d):
                fn = f'{OUT}/x_{t:%Y%m%d%H%M}.npz'
                if not os.path.exists(fn):
                    continue
                z = np.load(fn); nrun += 1; t0 = dt.datetime.fromisoformat(str(z['issued']))
                for key in z.files:
                    if key.startswith('fss_'):
                        r = fs.setdefault(key[4:], {}); r[d] = r.get(d, 0) + z[key].ravel()
                    elif key.startswith('ct_'):
                        r = ct.setdefault(key[3:], {}); r[d] = r.get(d, 0) + z[key]
                y = station_truth(d, t0, ids); sv = z['sv']
                for i, m in enumerate(LEADS):
                    v, c = sv[i, 0], sv[i, 1]; ok = np.isfinite(y[i]) & np.isfinite(v)
                    for k in KINDS:
                        w = 1.0 if k == 'R' else 0.0 if k == 'N' else float(k[1:])
                        f = (w * v + (1 - w) * c) >= 0.5; o = y[i] == 1
                        r = sc.setdefault(f'{k}{m}', {})
                        r[d] = r.get(d, 0) + np.array([(f & o & ok).sum(), (~f & o & ok).sum(), (f & ~o & ok).sum()])
        P = {'runs': nrun, 'mrms': {}, 'stations': {}, 'diff': {}}
        for m in LEADS:
            for k in KINDS:
                key = f'{k}{m}'
                if key not in fs:
                    continue
                s = np.sum(list(fs[key].values()), 0).reshape(len(t9.WIN), 2)
                P['mrms'][key] = {'fss': {str(t9.WIN[j]): round(1 - s[j, 0] / s[j, 1], 4) for j in range(len(t9.WIN))},
                                  **cats(np.sum(list(ct[key].values()), 0))}
                P['stations'][key] = cats(np.sum(list(sc[key].values()), 0))
            # each kind against N and against R: FSS at every window and CSI, 95% intervals over dates
            for k, base in [(k, b) for b in ('N', 'R') for k in KINDS if k not in ('N', b)]:
                if f'{k}{m}' not in fs or f'{base}{m}' not in fs:
                    continue
                A, B = fs[f'{k}{m}'], fs[f'{base}{m}']; Ac, Bc = ct[f'{k}{m}'], ct[f'{base}{m}']
                com = {d: np.concatenate([A[d], B[d], Ac[d], Bc[d]]) for d in A if d in B}
                L = len(t9.WIN) * 2
                for j in range(len(t9.WIN)):
                    P['diff'][f'{k}-{base} {m} fss{t9.WIN[j]}'] = t9.boot_ratio(
                        com, lambda s, j=j: (1 - s[2 * j] / s[2 * j + 1]) - (1 - s[L + 2 * j] / s[L + 2 * j + 1]))
                csi = lambda c: c[0] / max(c.sum(), 1)
                P['diff'][f'{k}-{base} {m} csi'] = t9.boot_ratio(com, lambda s: csi(s[2 * L:2 * L + 3]) - csi(s[2 * L + 3:2 * L + 6]))
                S, T = sc[f'{k}{m}'], sc[f'{base}{m}']; cs = {d: np.concatenate([S[d], T[d]]) for d in S if d in T}
                P['diff'][f'{k}-{base} {m} station csi'] = t9.boot_ratio(cs, lambda s: csi(s[:3]) - csi(s[3:]))
        res[part] = P
    os.makedirs(t9.RES, exist_ok=True)
    json.dump(res, open(f'{t9.RES}/t9c.json', 'w'), indent=1)
    return res


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'one':
        one(sys.argv[2], sys.argv[3])
    elif cmd == 'run':
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        todo = [f'{t:%Y%m%d%H%M}' for d in t3.DEV + t3.HELD for t in t3.issues(d)]
        os.makedirs(OUT, exist_ok=True)
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(run_job, todo)):
                print(i + 1, len(todo), at, s, flush=True)
    elif cmd == 'score':
        r = score()
        for part in ('dev', 'held'):
            print(part, r[part]['runs'], 'runs')
            for key, v in r[part]['mrms'].items():
                print(' ', key, v['fss']['13'], v['csi'], v['bias'], '| stations', r[part]['stations'][key]['csi'])
