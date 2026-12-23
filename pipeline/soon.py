"""The radar part at any place, for the Worker (docs/SYSTEM.md 10.11; docs/REDESIGN.md section 3 rules 1 to 3a, step 5a): the values the map
draws, every 5 minutes from now to 120 minutes, and the fitted chance of each hour H+1 to H+5.

Since 2026-12-22 (docs/PLAN.md, RESEARCH 49) the map shows the radar forecast to 2 hours, then the radar handed over to the HRRR
(pipeline/longrange.py); the change to the NBM (A3 50) is no longer read. The hours H+2 to H+5 take their chance from the blend's frames
(research/t3c.py, "blend + NBM"), so they read what the map draws; an hour with a wet step of the radar part at the place keeps its verified
rate (the Worker, worker/timeline.js radarPart).

Built by the nowcast run from the images it has just written, so the values are those the map draws. For each cell of the 4.4 km grid and
each step (the "steps" of latest.json): now (o0) and 5 to 90 minutes from the radar frames and the precipitation frames, 95 to 120 minutes from
the precipitation frames alone (at and near 0), 125 to 330 minutes from the change to the NBM (transition/, pipeline/transition.py; pat and
pnear only, the rest 0):
    at      the byte at the cell of the frame's spot image (nowcast.py spot; 0 = no radar coverage, else 1 + the reflectivity at the spot in dBZ)
    near    the strongest reflectivity within 2 cells (dBZ, at least 0), from the frame of the strongest 1 km cells
    pat     the precipitation frame's red byte at the cell (0 = no coverage, else 1 + round(20 x value)); 255 = no precipitation frame
    pnear   the largest red byte within 2 cells
    psnow   the green byte (share of snow) at the cell with the largest red byte within 2 cells (the cell itself on a tie)
    pice    the blue byte (freezing rain or ice pellets) at the same cell
Within 2 cells is the 5 x 5 block around the cell, cut at the grid's edge, as the page read it (pointSeries, R = 2).


For each hour H+1 to H+5 after the issue at H:mm whose steps all lie within 330 minutes, the chance of 0.01 in or more in the hour if it is
drawn dry (REDESIGN rule 2), in percent (255: not given, where a step of the hour has no coverage or the NBM 1-hour chance is missing):
    H+1         the covered-hour fit of RESEARCH 34 (research/t3.py, coefficients research/results/t3.json.gz)
    H+2 to H+5  the fit of RESEARCH 49 (research/t3c.py "blend_nbm", research/results/t3c.json.gz): the strongest reflectivity of the
                blend's frames bounding the hour (pipeline/longrange.py: the radar extrapolation at 120 minutes and the HRRR blend at whole
                hours, minutes a to a + 60) at the cell and within 2, 6 and 12 cells (dBZ / 10, 0 where none), and the logit of the NBM
                1-hour chance; covered where every bounding frame covers the cell and every step of the radar part in the hour does
(RESEARCH 36's fit, research/t3b.py, read the change to the NBM and is no longer used.) H+1:
with their inputs as tested: the logit of the NBM 1-hour chance of the hour (the file the change to the NBM used); the largest drawn value
over the hour's steps at the cell and within 2, 6 and 12 cells; and the largest within 12 cells over the steps from now (H+1) or from H+1
(H+2 to H+5) to the hour's end. The drawn values are read from the frames as published (codes, steps of 0.05; on the held-out rows of
RESEARCH 36 this changes the Brier score by 0.000005). The chance is computed at every covered cell; the Worker shows it only for an hour
with no wet step at the place.
Toward snow (by the NBM's share of snow) the NBM's chance is first moved to the chance that snow is falling (pipeline/snowchance.py; RESEARCH 53):
it enters H+1's fit in place of the NBM's, and H+2 to H+5 give it in place of their fit.

    radar/v3/<issue>/soon.bin   (tiles + 1) uint32 offsets (little-endian, from the start of the file), then the tiles; each tile zlib-
                                compressed uint8: the steps to 120 minutes, shape (steps, 6, TILE, TILE) in the order above, the
                                steps of the change, shape (steps, 2, TILE, TILE) (pat and pnear), then the hours, shape (5, TILE, TILE),
                                and with "amounts" the hours' amount scaling toward snow, shape (5, TILE, TILE): value / amounts, 255 none
    radar/soon/latest.json      the file's description, the radar entry's "soon" in the manifest (pipeline/manifest.py): issue, file, tile,
                                tiles_x, width, height, bounds (Web Mercator), steps {every, last, radar_last, precip_last} (every 5 minutes
                                from 0 to last; from the radar and precipitation frames to radar_last, the precipitation frames alone to
                                precip_last, the change after it), frames [{name, minutes, kind}] (the steps to 90 minutes, as before
                                step 5), hours [{start, end, fit}] (fit null for an hour with no chance), nbm_run, typed and iced (the
                                green and blue bytes hold the learned type and the icing call)
"""
import os, json, zlib, gzip, datetime as dt
import concurrent.futures as cf
import numpy as np
from PIL import Image

TILE = 32
R = 2
VARS = ('at', 'near', 'pat', 'pnear', 'psnow', 'pice')
END = 330                                              # the radar part's last step (transition.T)
AMT = 50                                               # an hour's amount scaling, stored value = AMT x scaling
NHOURS = 5                                             # H+1 ... H+5
RADII = (0, 2, 6, 12)                                  # research/t3.py RADII
RES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'research', 'results')


def _read(path, mode):
    return np.asarray(Image.open(path).convert(mode))


def _shift(a, dy, dx, fill):
    """a moved so that out[y, x] = a[y + dy, x + dx], fill outside"""
    out = np.full_like(a, fill); H, W = a.shape
    ys, yd = (slice(dy, H), slice(0, H - dy)) if dy >= 0 else (slice(0, H + dy), slice(-dy, H))
    xs, xd = (slice(dx, W), slice(0, W - dx)) if dx >= 0 else (slice(0, W + dx), slice(-dx, W))
    out[yd, xd] = a[ys, xs]
    return out


def frame_values(reg, prc):
    """reg: (H, W) uint8 radar frame; prc: (H, W, 3) uint8 precipitation frame or None -> (6, H, W) uint8"""
    H, W = reg.shape
    dbz = np.where(reg > 0, reg.astype(np.int16) - 1, -1)
    near = np.zeros((H, W), np.int16)
    for dy in range(-R, R + 1):
        for dx in range(-R, R + 1):
            near = np.maximum(near, _shift(dbz, dy, dx, -1))
    out = np.zeros((6, H, W), np.uint8)
    out[0] = reg; out[1] = np.clip(near, 0, 255)
    if prc is None:
        out[2] = 255
        return out
    red, g, b = prc[..., 0].astype(np.int16), prc[..., 1], prc[..., 2]
    # the cell with the largest red byte in the block, scanned row by row (the first wins), the cell itself on a tie; only covered cells
    best = np.full((H, W), -1, np.int16); bg = np.zeros((H, W), np.uint8); bb = np.zeros((H, W), np.uint8)
    for dy in range(-R, R + 1):
        for dx in range(-R, R + 1):
            v = _shift(red, dy, dx, -1); vv = np.where(v > 0, v, -1)
            up = vv > best
            best = np.where(up, vv, best)
            bg = np.where(up, _shift(g, dy, dx, 0), bg); bb = np.where(up, _shift(b, dy, dx, 0), bb)
    here = (red > 0) & (red == best)
    bg = np.where(here, g, bg); bb = np.where(here, b, bb)
    out[2] = red; out[3] = np.clip(best, 0, 255); out[4] = bg; out[5] = bb
    return out


def code_value(cd):
    """precipitation frame code -> drawn value (0 where no coverage)"""
    cd = np.asarray(cd, np.float32)
    return np.where(cd > 0, (cd - 1) / 20.0, 0.0)


def logit(p):
    p = np.clip(p, 0.005, 0.995)                       # research/t3.py logit
    return np.log(p / (1 - p))


def coefficients():
    W = {n: np.array(json.load(gzip.open(os.path.join(RES, f'{n}.json.gz')))['coef'], np.float64) for n in ('t3', 't3b')}
    W['t3c'] = np.array(json.load(gzip.open(os.path.join(RES, 't3c.json.gz')))['coef_blend_nbm'], np.float64)
    return W


def hour_plan(t0, minutes):
    """the hours H+1 ... H+5 after the issue t0 (naive UTC) with their steps (minutes of `minutes`), as research/t3.py and t3b.py: an hour's
    steps are those in [a, a + 60) minutes, a = the hour's start after the issue; an hour is fitted when a + 55 <= 330 (H+1 also needs steps)"""
    h1 = t0.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    a1 = (h1 - t0).total_seconds() / 60
    out = []
    for k in range(NHOURS):
        hs = h1 + dt.timedelta(hours=k); a = (hs - t0).total_seconds() / 60
        steps = [m for m in minutes if a <= m < a + 60]
        fit = a + 55 <= END and (k > 0 or bool(steps))      # H+2 to H+5 read the blend's frames, not the steps
        # the steps of "up": from now (H+1, research/t3.py) or from H+1 (H+2 to H+5, research/t3b.py) to the hour's end
        up = [m for m in minutes if (0 if k == 0 else a1) <= m < a + 60]
        out.append({'k': k, 'start': hs, 'end': hs + dt.timedelta(hours=1), 'steps': steps, 'up': up, 'fit': fit})
    return out


def hour_chances(t0, codes, nbm, W=None, blend=None, snow=None):
    """codes: {minutes: (H, W) uint8 drawn code image} for the steps to 120 minutes; nbm: {hour end (naive UTC): (H, W) uint8 percent, 255
    missing}; blend: (frames (n, H, W) uint8, 1 + dBZ, 0 no coverage; their minutes) -> (hours (5, H, W) uint8 percent, 255 = not given;
    the plan). snow: {hour end: (chance that snow is falling, share of snow), uint8 percent}: toward snow, by its share, the NBM's chance is
    that one before it enters the fits, and H+2 to H+5 give it in place of the fit (RESEARCH 53)"""
    from scipy.ndimage import maximum_filter
    W = W or coefficients()
    mins = sorted(codes)
    plan = hour_plan(t0, mins)
    shape = codes[mins[0]].shape
    out = np.full((NHOURS,) + shape, 255, np.uint8); amt = np.full((NHOURS,) + shape, 255, np.uint8)
    # toward snow an hour's amount keeps its scaling (RESEARCH 48): the fit without the snow part over the NBM's chance, in steps of 0.02
    scale = lambda pc, p, sw, cov: np.where(cov & (sw > 0) & (p >= 1), np.clip(np.rint(AMT * pc * 100 / np.maximum(p.astype(np.float32), 1)), 0, 254), 255).astype(np.uint8)
    for h in plan:
        if not h['fit']:
            continue
        p = nbm.get(h['end'])
        if p is None:
            h['fit'] = False; continue
        k = h['k']
        fw = (snow or {}).get(h['end']); fall, sw = (x.astype(np.float32) / 100 for x in fw) if fw is not None else (0.0, 0.0)
        pn = (1 - sw) * np.where(p == 255, 0, p) / 100.0 + sw * fall             # the NBM's chance, toward snow that it is falling
        if k > 0:                                      # RESEARCH 49: the blend's frames bounding the hour, and the NBM chance
            a = (h['start'] - t0).total_seconds() / 60
            fr = [i for i, L in enumerate(blend[1]) if a - 0.5 <= L <= a + 60.5] if blend is not None else []
            if not fr:
                h['fit'] = False; continue
            Z = blend[0][fr]
            dbz = np.where(Z > 0, Z.astype(np.float32) - 1, 0).max(0)
            cov = np.all(Z > 0, 0) & (p != 255)
            lo = [m for m in h['steps'] if m in codes]
            if lo:
                cov &= np.all(np.stack([codes[m] > 0 for m in lo]), 0)
            b = [(maximum_filter(dbz, 2 * r + 1) if r else dbz) / 10.0 for r in RADII]
            base = b + [logit(np.where(p == 255, 0, p) / 100.0)]      # as fitted: the snow part is given whole below
            w = W['t3c']; j = (k - 1) * 6                # research/t3c.py design: per hour an indicator and base; the first indicator dropped
            z = w[0] + (w[j] if k > 1 else 0.0) + sum(w[j + 1 + i] * x for i, x in enumerate(base))
            pc = 1 / (1 + np.exp(-z)); amt[k] = scale(pc, p, sw, cov); pc = (1 - sw) * pc + sw * fall
            out[k] = np.where(cov, np.clip(np.rint(pc * 100), 0, 100), 255).astype(np.uint8)
            continue
        mx = np.max(np.stack([codes[m] for m in h['steps']]), 0)
        cov = np.all(np.stack([codes[m] > 0 for m in h['steps']]), 0) & (p != 255)
        f = [code_value(maximum_filter(mx, 2 * r + 1) if r else mx) for r in RADII]
        up = code_value(maximum_filter(np.max(np.stack([codes[m] for m in h['up']]), 0), 25))
        up = np.maximum(up, f[3])
        fz = lambda lp: W['t3'][0] + sum(W['t3'][1 + i] * b for i, b in enumerate([lp] + f + [up]))   # research/t3.py design, covered hour (k = 0)
        amt[k] = scale(1 / (1 + np.exp(-fz(logit(np.where(p == 255, 0, p) / 100.0)))), p, sw, cov); z = fz(logit(pn))
        pc = 1 / (1 + np.exp(-z))
        out[h['k']] = np.where(cov, np.clip(np.rint(pc * 100), 0, 100), 255).astype(np.uint8)
    return out, plan, amt


def nbm_planes(meta, planes):
    """the file of pipeline/transition.py (meta, (hours, H, W) uint8) -> {hour end: plane}"""
    return {dt.datetime.fromisoformat(e.rstrip('Z')): planes[i] for i, e in enumerate(meta['hour_ends'])}


def snow_planes(meta):
    """the snow part of the same file -> {hour end: (chance that snow is falling, share of snow)}, or None"""
    S = meta.get('snow_planes')
    return None if S is None else {dt.datetime.fromisoformat(e.rstrip('Z')): (S[0, i], S[1, i]) for i, e in enumerate(meta['hour_ends'])}


def build(out_dir, long_dir, meta, nbm=None):
    """write radar/v3/<issue>/soon.bin and radar/soon/latest.json under long_dir from the frames in out_dir/regional, the precipitation
    frames (meta['precip']) and the change to the NBM (meta['transition']); nbm: (meta, planes) of the NBM 1-hour chance file the change
    used (pipeline/transition.py; read again when None) -> (seconds, bytes)"""
    import time
    t0s = time.time()
    t0 = dt.datetime.strptime(meta['issued'][:19], '%Y-%m-%dT%H:%M:%S')
    lv = meta['levels']['regional']; H, W = lv['height'], lv['width']
    radar = {f['minutes']: f for f in meta['frames'] if 0 <= f['minutes'] <= 90}
    pm = meta.get('precip') or {}; pnames = set(pm.get('frames') or [])
    tm = meta.get('transition') or {}; tnames = set(tm.get('frames') or [])
    steps = []
    for m in range(0, 121, 5):                         # the radar part's own steps (the change to the NBM is no longer read)
        nm = 'o0' if m == 0 else f'f{m}'
        if m in radar:
            steps.append({'name': radar[m]['name'], 'minutes': m, 'kind': radar[m]['kind'], 'src': 'radar'})
        elif m <= 120 and nm in pnames:
            steps.append({'name': nm, 'minutes': m, 'kind': 'fcst', 'src': 'precip'})
        elif m > 120 and nm in tnames:
            steps.append({'name': nm, 'minutes': m, 'kind': 'fcst', 'src': 'transition'})
        else:
            break                                      # the steps stop at the first one missing
    vals = np.zeros((len(steps), 6, H, W), np.uint8)
    have = np.zeros(len(steps), bool)

    def one(k):                                        # one step's values; threads (numpy, PIL and zlib release the lock)
        s = steps[k]
        if s['src'] == 'transition':
            from scipy.ndimage import maximum_filter
            red = _read(os.path.join(long_dir, tm['base'], 'regional', s['name'] + '.png'), 'L')
            vals[k, 2] = red; vals[k, 3] = maximum_filter(red, 2 * R + 1, mode='constant', cval=0); have[k] = True
            return
        reg = _read(os.path.join(out_dir, 'regional', s['name'] + '.png'), 'L') if s['src'] == 'radar' else np.zeros((H, W), np.uint8)
        prc = None
        if s['name'] in pnames:
            p = os.path.join(long_dir, pm['base'], 'regional', s['name'] + '.png')
            if os.path.exists(p):
                prc = _read(p, 'RGB')
        vals[k] = frame_values(reg, prc)
        if s['src'] == 'radar':                        # how strong it is at the place itself, not the strongest 1 km cell around it (RESEARCH 55)
            sp = _read(os.path.join(out_dir, 'spot', s['name'] + '.png'), 'L'); vals[k, 0] = sp; vals[k, 1] = np.maximum(vals[k, 1], np.maximum(sp, 1) - 1)
        if s['src'] == 'precip':
            vals[k, 0] = 0; vals[k, 1] = 0             # no radar frame past 90 minutes
        have[k] = prc is not None

    with cf.ThreadPoolExecutor(4) as ex:
        list(ex.map(one, range(len(steps))))
    codes = {s['minutes']: vals[k, 2] for k, s in enumerate(steps) if have[k]}     # the drawn code at every step, for the hours' chances
    t_steps = time.time() - t0s
    n1 = sum(s['src'] != 'transition' for s in steps)
    hours = np.full((NHOURS, H, W), 255, np.uint8); plan = hour_plan(t0, []); amt = np.full_like(hours, 255)
    if nbm is None:
        import transition
        nbm = transition.LAST_NBM or transition.nbm_chance(t0)
    lm = meta.get('long') or {}; bz, bm = [], []                 # the blend's frames the map draws after 2 hours (pipeline/longrange.py)
    # with the ramp (RESEARCH 50) a whole hour inside it is not drawn but its file is kept: the hours read it, as RESEARCH 49 was fitted
    for f in lm.get('frames', []) + ([lm['ramp_skipped']] if lm.get('ramp_skipped') else []):
        if f['minutes'] == 120 or f.get('kind') == 'model' or f is lm.get('ramp_skipped'):
            pth = os.path.join(long_dir, lm['base'].strip('/'), 'regional', f['name'] + '.png')
            if os.path.exists(pth):
                bz.append(_read(pth, 'L')); bm.append(f['minutes'])
    blend = (np.stack(bz), bm) if bz else None
    if nbm is not None and len(codes) == len(steps):
        hours, plan, amt = hour_chances(t0, codes, nbm_planes(*nbm), blend=blend, snow=snow_planes(nbm[0]))
    else:
        for h in plan:
            h['fit'] = False
    ty, tx = -(-H // TILE), -(-W // TILE); snowy = bool(nbm is not None and nbm[0].get('snow_planes') is not None)
    def tile(ac):
        a, c = ac
        t = np.zeros((len(steps), 6, TILE, TILE), np.uint8); u = np.full((NHOURS, TILE, TILE), 255, np.uint8)
        blk = vals[:, :, a * TILE:(a + 1) * TILE, c * TILE:(c + 1) * TILE]
        t[:, :, :blk.shape[2], :blk.shape[3]] = blk
        hb = hours[:, a * TILE:(a + 1) * TILE, c * TILE:(c + 1) * TILE]
        u[:, :hb.shape[1], :hb.shape[2]] = hb
        q = np.full((NHOURS, TILE, TILE), 255, np.uint8); ab = amt[:, a * TILE:(a + 1) * TILE, c * TILE:(c + 1) * TILE]; q[:, :ab.shape[1], :ab.shape[2]] = ab
        raw = t[:n1].tobytes() + t[n1:, 2:4].tobytes() + u.tobytes() + (q.tobytes() if snowy else b'')      # the change's steps carry pat and pnear only
        return zlib.compress(raw, 6)

    with cf.ThreadPoolExecutor(4) as ex:
        blobs = list(ex.map(tile, [(a, c) for a in range(ty) for c in range(tx)]))
    offs = np.cumsum([4 * (ty * tx + 1)] + [len(b) for b in blobs])
    issue = meta['issued'][:19].replace('-', '').replace(':', '').replace('T', '')
    rel = f'radar/v3/{issue}/soon.bin'
    os.makedirs(os.path.join(long_dir, os.path.dirname(rel)), exist_ok=True)
    with open(os.path.join(long_dir, rel), 'wb') as fo:
        fo.write(np.array(offs, '<u4').tobytes())
        for b in blobs:
            fo.write(b)
    iso = lambda d: d.strftime('%Y-%m-%dT%H:%M:%SZ')
    fit = {0: 'RESEARCH 34 (t3)'}             # H+2 to H+5: RESEARCH 49 (t3c)
    latest = {'issue': meta['issued'], 'file': rel, 'tile': TILE, 'tiles_x': tx, 'tiles_y': ty, 'width': W, 'height': H,
              'bounds': meta['bounds'], 'vars': list(VARS), 'tvars': list(VARS[2:4]),
              'typed': bool((pm.get('info') or {}).get('type')), 'iced': bool((pm.get('info') or {}).get('ice')),
              'steps': {'every': 5, 'last': steps[-1]['minutes'], 'radar_last': max(s['minutes'] for s in steps if s['src'] == 'radar'),
                        'precip_last': max(s['minutes'] for s in steps if s['src'] != 'transition')},
              'frames': [{k: s[k] for k in ('name', 'minutes', 'kind')} for s in steps if s['minutes'] <= 90],
              'hours': [{'start': iso(h['start']), 'end': iso(h['end']), 'fit': (fit.get(h['k'], 'RESEARCH 49 (t3c)') if h['fit'] else None)}
                        for h in plan],
              'nbm_run': (nbm[0]['run'] if nbm is not None else None), 'snow': snowy, **({'amounts': AMT} if snowy else {})}
    os.makedirs(os.path.join(long_dir, 'radar', 'soon'), exist_ok=True)
    json.dump(latest, open(os.path.join(long_dir, 'radar', 'soon', 'latest.json'), 'w'), separators=(',', ':'))
    print(f'soon: {len(steps)} steps in {t_steps:.1f} s, {sum(h["fit"] for h in plan)} hours with a fitted chance')
    return round(time.time() - t0s, 1), os.path.getsize(os.path.join(long_dir, rel))
