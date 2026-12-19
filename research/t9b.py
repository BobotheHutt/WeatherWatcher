"""T9, option 1 of decision D (REDESIGN section 8; RESEARCH.md section 35a): the radar part ends at 2 hours as states, and the radar carried
past it (the research harness's frames to 180 minutes, t9.py) enters the chances of the hours after it. Every frame after 120 minutes then
draws where the blended hour chance is 50% or more (section 3 rule 3), so the map and the hour still read one chance.

Hour chance (hours H+2 to H+3 and H+3 to H+4 for an issue at H:mm; index 1 and 2 in t9.py's files): logistic regression, fitted per hour on
the development dates' station rows that t9.py saved, of 0.01 in or more measured in the hour on: the logit of the NBM 1-hour chance; the
learned estimate's largest value over the hour's carried steps (121 to 180 minutes) and over its radar-part steps (to 120 minutes), each at
the pixel and within 2, 6 and 12 pixels; the shares of the hour those steps cover; and the carried share times the NBM logit. Hour H+4 to
H+5 is the NBM chance alone. The fit is applied at every pixel of the regional grid with the same inputs, so a station's hour and the map
at the station agree.

Held out (the 15th of May to November 2026, 84 runs rerun as in t9.py): the jumps in drawn area from frame to frame, 5 to 240 minutes, and
FSS, CSI, POD, FAR and bias against the MRMS precipitation flag at 150 and 180 minutes, for option 1 ("C") next to A (the NBM's 50% area)
and R (the carried radar alone) on the same runs.

    python3 t9b.py fit           fit on development dates -> results/t9b_fit.json
    python3 t9b.py run [N]       rerun the held-out issue times and measure
    python3 t9b.py score         -> results/t9b.json
Writes $WW_DATA/t9/opt1_YYYYmmddHHMM.npz.
"""
import sys, os, json, shutil, tempfile, subprocess, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t3, t9

OUT = t9.OUT
FIT = os.path.join(t9.RES, 't9b_fit.json')
STEPS = tuple(range(0, 241, 5))


def feats(lp, c, r, nc, nr):
    """lp: NBM logit (n); c, r: carried and radar-part values (4 radii x n, 0 to 1); nc, nr: covered shares"""
    n = len(lp)
    return np.column_stack([lp, c.T, r.T, np.full(n, nc), np.full(n, nr), nc * lp])


def share(codes):
    return np.where(codes > 0, (codes.astype(np.float32) - 1) / 20.0, 0.0)


def fit():
    out = {}
    for k in (1, 2):
        X, Y = [], []
        for d in t3.DEV:
            a = np.load(f'{t3.OUT}/amt_{d:%Y%m%d}.npz'); ta = dt.datetime.fromisoformat(str(a['t0'])); amt = a['amt']
            for t in t3.issues(d):
                z = np.load(f'{OUT}/run_{t:%Y%m%d%H%M}.npz')
                hs = dt.datetime.fromisoformat(str(z[f'hs{k}'])); h = round((hs + dt.timedelta(hours=1) - ta).total_seconds() / 3600)
                y = amt[h] if 0 <= h < amt.shape[0] else np.full(amt.shape[1], np.nan)
                nc, nr = int(z[f'nc{k}']), int(z[f'nr{k}'])
                c = z[f'c{k}'] if nc else np.ones((4, len(y)), np.uint8)
                r = z[f'r{k}'] if nr else np.ones((4, len(y)), np.uint8)
                p = z['nst'][k]
                ok = np.isfinite(p) & np.isfinite(y) & (c[0] > 0) & (r[0] > 0)
                X.append(feats(t3.logit(p[ok]), share(c[:, ok]), share(r[:, ok]), nc / 12.0, nr / 12.0)); Y.append(y[ok] >= 0.01)
        X, Y = np.concatenate(X), np.concatenate(Y).astype(float)
        w = t3.fit(X, Y)
        out[str(k)] = {'coef': [float(x) for x in w], 'rows': int(len(Y)), 'base_rate': round(float(Y.mean()), 4)}
    os.makedirs(t9.RES, exist_ok=True)
    json.dump(out, open(FIT, 'w'), indent=1)
    print(json.dumps({k: {x: v[x] for x in ('rows', 'base_rate')} for k, v in out.items()}))


def sample(t, out):
    from PIL import Image
    from scipy.ndimage import maximum_filter
    W = {int(k): np.array(v['coef']) for k, v in json.load(open(FIT)).items()}
    meta = json.load(open(f'{out}/out/meta.json'))
    pr = meta['precip']; t0 = dt.datetime.strptime(meta['issued'][:19], '%Y-%m-%dT%H:%M:%S')
    fr = {}
    for m in t9.STEPS:
        p = os.path.join(out, 'detail', pr['base'].strip('/'), 'regional', ('o0' if m == 0 else f'f{m}') + '.png')
        img = np.asarray(Image.open(p)); fr[m] = img[..., 0] if img.ndim == 3 else img
    M = t9.maps(meta)
    h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1)
    hours = [h1 + dt.timedelta(hours=k) for k in range(5)]
    nreg = [t9.nbm_hour(t0, h + dt.timedelta(hours=1))[M['nbm']] for h in hours]
    shape = fr[0].shape
    chance = {}
    for k in range(5):
        a = (hours[k] - t0).total_seconds() / 60
        if k in W:
            parts = {}
            for part, lo_, hi_ in (('c', 121, t9.END), ('r', 0, 120)):
                ms = [m for m in t9.STEPS if lo_ <= m <= hi_ and a <= m < a + 60]
                if ms:
                    mx = np.max(np.stack([fr[m] for m in ms]), 0)
                    parts[part] = (np.stack([share(maximum_filter(mx, 2 * r + 1) if r else mx).ravel() for r in t9.RADII]), len(ms))
                else:
                    parts[part] = (np.zeros((4, fr[0].size), np.float32), 0)
            X = feats(t3.logit(np.nan_to_num(nreg[k].ravel(), nan=0.0)), parts['c'][0], parts['r'][0], parts['c'][1] / 12.0, parts['r'][1] / 12.0)
            chance[k] = t3.predict(W[k], X).reshape(shape)
        else:
            chance[k] = nreg[k]
    mids = np.array([((h + dt.timedelta(minutes=30)) - t0).total_seconds() / 60 for h in hours])
    def ch(m, src):
        kk = int(np.clip(np.searchsorted(mids, m) - 1, 0, len(mids) - 2)); a = np.clip((m - mids[kk]) / 60.0, 0, 1)
        return (1 - a) * src[kk] + a * src[kk + 1]
    val = {m: share(fr[m]) for m in t9.STEPS}
    cov = fr[0] > 0
    valid = cov & np.isfinite(nreg[0]) & np.isfinite(nreg[4])
    def drawn(m, kind):
        if m <= 120:
            return val[m] >= 0.5
        if kind == 'C':
            return ch(m, chance) >= 0.5
        if kind == 'A':
            return ch(m, nreg) >= 0.5
        return val[m] >= 0.5                                      # R, to 180 only
    res = {}
    for kind, steps in (('C', STEPS), ('A', STEPS), ('R', t9.STEPS)):
        J = np.zeros((len(STEPS), 3)); prev = None
        for i, m in enumerate(steps):
            d = drawn(m, kind) & valid
            if prev is not None:
                J[STEPS.index(m)] = [np.sum(d ^ prev), d.sum(), prev.sum()]
            prev = d
        res[f'j{kind}'] = J
    for m in t9.FSS_AT:
        fl = t9.mrms_flag(t0 + dt.timedelta(minutes=m))
        if fl is None:
            continue
        mi, mj = np.clip(M['mi'], 0, fl.shape[0] - 1), np.clip(M['mj'], 0, fl.shape[1] - 1)
        f2 = fl[mi, mj]; inside = (M['mi'] >= 0) & (M['mi'] < fl.shape[0]) & (M['mj'] >= 0) & (M['mj'] < fl.shape[1])
        o = f2 > 0; okm = valid & inside & (f2 > -3)
        for kind in ('C', 'A', 'R'):
            res[f'fss_{kind}{m}'], res[f'ct_{kind}{m}'] = t9.fss_sums(drawn(m, kind), o, okm)
    res['issued'] = np.array(str(t0))
    return res


def run_job(at):
    fn = f'{OUT}/opt1_{at}.npz'
    if os.path.exists(fn):
        return at, 'cached'
    tmp = tempfile.mkdtemp(dir=os.environ.get('WW_TMP'))
    try:
        r = subprocess.run([sys.executable, t9.__file__, 'one', at, tmp], capture_output=True, text=True, timeout=1800)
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
    res = {'steps': list(STEPS)}; J = {}; F = {}
    for d in t3.HELD:
        for t in t3.issues(d):
            fn = f'{OUT}/opt1_{t:%Y%m%d%H%M}.npz'
            if not os.path.exists(fn):
                continue
            z = np.load(fn)
            for k in ('C', 'A', 'R'):
                J[k] = J.get(k, 0) + z[f'j{k}']
            for key in z.files:
                if key.startswith(('fss_', 'ct_')):
                    r = F.setdefault(key, {}); r[d] = r.get(d, 0) + z[key].ravel()
    for k in ('C', 'A', 'R'):
        res[f'jump_{k}'] = [round(float(J[k][i, 0] / max((J[k][i, 1] + J[k][i, 2]) / 2, 1)), 4) for i in range(len(STEPS))]
        res[f'area_{k}'] = [int(J[k][i, 1]) for i in range(len(STEPS))]
    nw = len(t9.WIN)
    for m in t9.FSS_AT:
        for k in ('C', 'A', 'R'):
            s = np.sum(list(F[f'fss_{k}{m}'].values()), 0).reshape(nw, 2); c = np.sum(list(F[f'ct_{k}{m}'].values()), 0)
            res[f'{k}{m}'] = {'fss': {str(t9.WIN[j]): round(1 - s[j, 0] / s[j, 1], 4) for j in range(nw)}, 'csi': round(c[0] / max(c.sum(), 1), 4),
                              'pod': round(c[0] / max(c[0] + c[1], 1), 4), 'far': round(c[2] / max(c[0] + c[2], 1), 4),
                              'bias': round((c[0] + c[2]) / max(c[0] + c[1], 1), 3)}
        for k2 in ('A', 'R'):
            X, Y = F[f'fss_C{m}'], F[f'fss_{k2}{m}']; Xc, Yc = F[f'ct_C{m}'], F[f'ct_{k2}{m}']
            com = {d: np.concatenate([X[d], Y[d], Xc[d], Yc[d]]) for d in X if d in Y}
            L = nw * 2
            for j in range(nw):
                res[f'C-{k2} {m} fss{t9.WIN[j]}'] = t9.boot_ratio(com, lambda s, j=j: (1 - s[2 * j] / s[2 * j + 1]) - (1 - s[L + 2 * j] / s[L + 2 * j + 1]))
            res[f'C-{k2} {m} csi'] = t9.boot_ratio(com, lambda s: s[2 * L] / s[2 * L:2 * L + 3].sum() - s[2 * L + 3] / s[2 * L + 3:2 * L + 6].sum())
    json.dump(res, open(os.path.join(t9.RES, 't9b.json'), 'w'), indent=1)
    return res


if __name__ == '__main__':
    what = sys.argv[1]
    if what == 'fit':
        fit()
    elif what == 'run':
        jobs = [f'{t:%Y%m%d%H%M}' for d in t3.HELD for t in t3.issues(d)]
        if len(sys.argv) > 3:
            jobs = jobs[:int(sys.argv[3])]
        with cf.ThreadPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 3) as ex:
            for at, msg in ex.map(run_job, jobs):
                print(at, msg, flush=True)
    elif what == 'score':
        r = score()
        print(json.dumps({k: v for k, v in r.items() if not k.startswith('area')})[:5000])
