"""T9h: the ramp from the radar forecast at 2 hours into the blend (2026-12-22; the owner: the handover at 2 hours is noticeable).

The map shows the radar forecast to 120 minutes (f120), then the blend of RESEARCH sections 4 and 11 at whole hours (the first, m<first>,
50 to 60 minutes later); the page cross-fades between the two, so the picture goes from all radar to the blend's weight (about half HRRR)
in one long step. The ramp (pipeline/longrange.py RAMP) adds frames every 5 minutes from 125 minutes to the first whole hour: the HRRR
field interpolated in time between its two whole hours, the weight on the radar forecast falling linearly from 1 at 120 minutes to the
blend's own exp(-L / 3 h) at the first whole hour, probability matched as the blend. Nothing is tuned: the ramp's shape is fixed here.

Held-out issue times only (research/t3.py HELD, the 15th, 84 runs), the real pipeline (t3.py one, with archived station reports). At every
5 minutes from 125 minutes to the first whole hour, against the MRMS composite on the map's Mercator grid (nowcast.to_mercator, 10 dBZ and
up drawn, 5 dBZ steps):
  cur    what the page shows now: f120 and m<first> cross-faded in time (values, as the page's in-place blend; the page also moves the
         frames along the motion, which this leaves out)
  ramp   the ramp's frame
Scores: CSI, POD, FAR and bias at 20 and 30 dBZ; FSS at about 31 and 92 km (7 and 21 cells) at 20 and 30 dBZ; intervals by resampling
dates. Smoothness over 110 minutes to the first whole hour, inside the area every frame covers: the share of drawn pixels (10 dBZ and
up) that change between consecutive 5-minute frames, its largest value per run and its mean.

    [T9H_TAG=_v2dev T9H_PART=dev] python3 t9h.py run [N] [K]   -> $WW_DATA/t9h<TAG>/<run>.npz (K: the first K issue times only)
    [T9H_TAG=...] python3 t9h.py score                           -> results/t9h<TAG>.json
Version 2 (after RESEARCH 50): the value distribution moves from the radar forecast's to the HRRR's over the ramp (longrange.prob_match_mix).
"""
import sys, os, json, glob, shutil, tempfile, subprocess, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import t3

OUT = f'{t3.DATA}/t9h' + os.environ.get('T9H_TAG', '')    # T9H_TAG: a separate folder per version and part (e.g. _v2dev, _v2)
THR = (20, 30)
WIN = (7, 21)


def one(at, out):
    sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
    import longrange
    longrange.RAMP = True
    t3.one(at, out)


def frame(d, name):
    from PIL import Image
    a = np.asarray(Image.open(os.path.join(d, 'regional', name + '.png')))
    return a[..., 0] if a.ndim == 3 else a


val = lambda c: np.where(c > 0, c.astype(np.float32) - 1, 0)


def sample(t0, out):
    sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
    import nowcast as N
    from scipy.ndimage import uniform_filter
    meta = json.load(open(f'{out}/out/meta.json'))
    L = meta['long']; base = os.path.join(out, 'detail', L['base'].strip('/'))
    fr = {f['name']: f for f in L['frames']}
    ms = sorted((f for f in L['frames'] if f.get('kind') == 'model'), key=lambda f: f['minutes'])
    rs = sorted((f for f in L['frames'] if f['name'].startswith('r')), key=lambda f: f['minutes'])
    if not ms or not rs:
        raise RuntimeError('no model or ramp frames')
    end = ms[0]; fm = end['minutes']                      # the ramp ends at the first drawn whole hour
    sk = L.get('ramp_skipped')                              # a whole hour inside the ramp (version 2), drawn by today's map
    f120, mF = frame(base, 'f120'), frame(base, end['name'])
    knots = [(120, f120)] + ([(sk['minutes'], frame(base, sk['name']))] if sk else []) + [(fm, mF)]
    def today(L):                                           # today's map: in-place cross-fade between its frames (120, whole hours)
        for (La, A), (Lb, Bf) in zip(knots, knots[1:]):
            if La <= L <= Lb:
                w = (L - La) / (Lb - La)
                return np.where((A > 0) & (Bf > 0), 1 + (1 - w) * val(A) + w * val(Bf), 0)
    maps = N.mercator_maps()
    keys = {}
    for d in {t0.date(), (t0 + dt.timedelta(hours=4)).date()}:
        for k in N.list_day(d):
            kt = N.key_time(k)
            if kt:
                keys[kt] = k
    def truth(L):
        k = N.nearest_key(keys, t0 + dt.timedelta(minutes=L))
        if k is None:
            return None
        z, cov = N.decode(k)
        return N.to_mercator(z, cov, maps)
    Ls = [f['minutes'] for f in rs] + [fm]
    st = {'L': np.array(Ls)}
    acc = {v: [] for v in ('cur', 'ramp')}
    for L in Ls:
        o = truth(L)
        cur = today(L)
        ramp = frame(base, f'r{L}').astype(np.float32) if L < fm else mF.astype(np.float32)
        for nm, fc in (('cur', cur), ('ramp', ramp)):
            row = []
            if o is None:
                acc[nm].append(np.full(4 * len(THR) + 2 * len(THR) * len(WIN), np.nan)); continue
            ok = (o > 0) & (fc > 0)
            for t in THR:
                F = ok & (val(fc) >= t); O = ok & (val(o) >= t)
                row += [int((F & O).sum()), int((~F & O).sum()), int((F & ~O).sum()), int(ok.sum())]
            for t in THR:
                for wn in WIN:
                    pf = uniform_filter(((val(fc) >= t) & ok).astype(np.float32), wn); po = uniform_filter(((val(o) >= t) & ok).astype(np.float32), wn)
                    row += [float(((pf - po) ** 2).sum()), float((pf ** 2 + po ** 2).sum())]
            acc[nm].append(np.array(row, np.float64))
    for nm in acc:
        st[nm] = np.stack(acc[nm])
    # smoothness: drawn (10 dBZ and up) at 110 minutes to the first whole hour, every 5 minutes, as each map shows it
    seq_c, seq_r = [], []
    for L in range(110, fm + 1, 5):
        if L <= 120:
            c = frame(base, f'f{L}') if L > 90 else None
            if c is None:
                continue
            seq_c.append(c > 1); seq_r.append(c > 1); continue
        seq_c.append(today(L) > 10.5)
        seq_r.append((frame(base, f'r{L}') if L < fm else mF) > 1)
    # inside the area every frame covers (the blend has no coverage outside the HRRR domain, the radar forecast has; that edge is the
    # same in both maps and is reported apart as the share of drawn pixels at 120 minutes that lie outside it)
    allc = (f120 > 0) & (mF > 0)
    for _, K in knots:
        allc &= K > 0
    for f in rs:
        allc &= frame(base, f['name']) > 0
    ch = lambda s: [float(((s[i] ^ s[i - 1]) & allc).sum() / max(1.0, ((s[i] & allc).sum() + (s[i - 1] & allc).sum()) / 2)) for i in range(1, len(s))]
    st['jump_cur'], st['jump_ramp'] = np.array(ch(seq_c)), np.array(ch(seq_r))
    st['outside'] = float(((f120 > 1) & ~allc).sum() / max(1, (f120 > 1).sum()))
    st['first'] = fm
    return st


def run_job(at):
    fn = f'{OUT}/{at}.npz'
    if os.path.exists(fn):
        return at, 'cached'
    tmp = tempfile.mkdtemp(dir=os.environ.get('WW_TMP'))
    try:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), 'one', at, tmp], capture_output=True, text=True, timeout=1800)
        if not os.path.exists(f'{tmp}/out/meta.json'):
            return at, 'FAIL run ' + (r.stdout[-200:] + r.stderr[-400:]).replace('\n', ' | ')
        z = sample(dt.datetime.strptime(at, '%Y%m%d%H%M'), tmp)
        np.savez_compressed(fn, **z)
        return at, 'ok'
    except Exception as e:
        import traceback
        return at, f'FAIL {e} {traceback.format_exc()[-300:]}'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def score():
    rows = []
    for fn in sorted(glob.glob(f'{OUT}/*.npz')):
        z = np.load(fn); d = os.path.basename(fn)[:8]
        rows.append((d, z))
    dates = sorted({d for d, _ in rows}); di = {d: i for i, d in enumerate(dates)}
    nT, nW = len(THR), len(WIN)
    def agg(sel, nm):
        S = sum(np.nansum(z[nm], 0) for d, z in rows if d in sel)
        out = {}
        for i, t in enumerate(THR):
            h, m, f, n = S[4 * i:4 * i + 4]
            out[f'csi{t}'] = h / max(1, h + m + f); out[f'pod{t}'] = h / max(1, h + m); out[f'far{t}'] = f / max(1, h + f); out[f'bias{t}'] = (h + f) / max(1, h + m)
        for i, t in enumerate(THR):
            for j, wn in enumerate(WIN):
                k = 4 * nT + 2 * (i * nW + j); out[f'fss{t}_{wn}'] = 1 - S[k] / max(1e-9, S[k + 1])
        return out
    res = {'runs': len(rows), 'dates': len(dates)}
    full = set(dates)
    res['cur'], res['ramp'] = agg(full, 'cur'), agg(full, 'ramp')
    rng = np.random.default_rng(0); B = []
    for _ in range(1000):
        s = [dates[i] for i in rng.integers(0, len(dates), len(dates))]
        # resample with repeats: weight each date by its count
        cnt = {d: s.count(d) for d in set(s)}
        def aggw(nm):
            S = sum(np.nansum(z[nm], 0) * cnt[d] for d, z in rows if d in cnt)
            o = {}
            for i, t in enumerate(THR):
                h, m, f, n = S[4 * i:4 * i + 4]; o[f'csi{t}'] = h / max(1, h + m + f)
            for i, t in enumerate(THR):
                for j, wn in enumerate(WIN):
                    k = 4 * nT + 2 * (i * nW + j); o[f'fss{t}_{wn}'] = 1 - S[k] / max(1e-9, S[k + 1])
            return o
        a, b = aggw('ramp'), aggw('cur'); B.append({k: a[k] - b[k] for k in a})
    res['ramp-cur'] = {k: [round(res['ramp'][k] - res['cur'][k], 4), round(float(np.percentile([x[k] for x in B], 2.5)), 4), round(float(np.percentile([x[k] for x in B], 97.5)), 4)] for k in B[0]}
    jc = [z['jump_cur'] for _, z in rows]; jr = [z['jump_ramp'] for _, z in rows]
    res['smooth'] = {'largest_cur_median': round(float(np.median([x.max() for x in jc])), 4), 'largest_ramp_median': round(float(np.median([x.max() for x in jr])), 4),
                     'largest_cur_p95': round(float(np.percentile([x.max() for x in jc], 95)), 4), 'largest_ramp_p95': round(float(np.percentile([x.max() for x in jr], 95)), 4),
                     'mean_cur': round(float(np.mean(np.concatenate(jc))), 4), 'mean_ramp': round(float(np.mean(np.concatenate(jr))), 4),
                     'step_120_125_cur': round(float(np.median([x[2] for x in jc if len(x) > 2])), 4), 'step_120_125_ramp': round(float(np.median([x[2] for x in jr if len(x) > 2])), 4),
                     'drawn_outside_blend_area_at_120_median': round(float(np.median([float(z['outside']) for _, z in rows])), 4)}
    res['cur'] = {k: round(v, 4) for k, v in res['cur'].items()}; res['ramp'] = {k: round(v, 4) for k, v in res['ramp'].items()}
    os.makedirs(t3.RES, exist_ok=True)
    json.dump(res, open(f"{t3.RES}/t9h{os.environ.get('T9H_TAG', '')}.json", 'w'), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    what = sys.argv[1]
    if what == 'one':
        one(sys.argv[2], sys.argv[3])
    elif what == 'run':
        os.makedirs(OUT, exist_ok=True)
        part = os.environ.get('T9H_PART', 'held')         # 'dev': the development dates (t3.DEV), for developing the ramp
        jobs = [f'{t:%Y%m%d%H%M}' for d in (t3.DEV if part == 'dev' else t3.HELD) for t in t3.issues(d)]
        if os.environ.get('T9H_EVERY'):                    # a spread sample: every k-th issue time
            jobs = jobs[::int(os.environ['T9H_EVERY'])]
        if len(sys.argv) > 3:
            jobs = jobs[:int(sys.argv[3])]
        with cf.ThreadPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 3) as ex:
            for at, msg in ex.map(run_job, jobs):
                print(at, msg, flush=True)
    elif what == 'score':
        score()
