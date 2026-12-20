"""T9f, the stored fields for the search over ways to draw the change from the radar part to the NBM (RESEARCH.md section 35e).

One rerun of every issue time of t3.py (frames carried to 300 minutes, as t9c.py) keeps what any drawing rule needs, so that rules are
scored from these files in seconds instead of by rerunning the pipeline:
    v      the learned estimate's frame codes (0 = no coverage, otherwise 1 + round(20 x value)), 120 to 300 minutes every 5 minutes
    v0     the same at issue time (for moving the NBM toward the radar)
    c      the NBM 1-hour chance blended between hour midpoints (t9.py's A), 0 to 100, 120 to 330 minutes every 5 minutes
    o      the MRMS precipitation flag on the regional grid at 120, 150, ..., 300 minutes: 0 none, 1 precipitating, 255 no coverage
    valid  covered by the radar and the NBM
    sx, sy, sid   the stations of config/stations.json on the grid
    lz, lmin      the live map after 2 hours (as on main): the radar extrapolation at 120 minutes and the HRRR blend at whole hours,
                  reflectivity codes, and their minutes (runs stored from 2026-12-19 21:00 UTC on)
Development dates go to $WW_DATA/t9/fields/dev/, held-out dates to $WW_DATA/t9/fields/held/ (read only by the final check of one rule).

    python3 t9f.py run [N]              every issue time
    python3 t9f.py screen N AT ...      the listed development issue times only (the screening set)
    python3 t9f.py dev N                 every development issue time (the screening set's are kept)
    python3 t9f.py truth PART            for every stored run of PART (dev or held): the MRMS flag at every frame from 150 to 300 minutes
                                         -> <run>_o.npz (o5: frames x grid, as o)
"""
import sys, os, json, glob, shutil, tempfile, subprocess, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t3, t9, t9c

FDIR = f'{t9.OUT}/fields'
VSTEPS = tuple(range(120, 301, 5))
CSTEPS = tuple(range(120, 331, 5))
OLEADS = tuple(range(120, 301, 30))


def sample(out):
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
    sok = (cx >= 0) & (cy >= 0) & (cx < W) & (cy < H)
    M = t9.maps(meta)
    h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1)
    hours = [h1 + dt.timedelta(hours=k) for k in range(7)]
    nreg = [t9.nbm_hour(t0, h + dt.timedelta(hours=1))[M['nbm']] for h in hours]
    mids = np.array([((h + dt.timedelta(minutes=30)) - t0).total_seconds() / 60 for h in hours])
    def chance(m):
        k = int(np.clip(np.searchsorted(mids, m) - 1, 0, len(mids) - 2)); a = np.clip((m - mids[k]) / 60.0, 0, 1)
        return np.nan_to_num((1 - a) * nreg[k] + a * nreg[k + 1])
    valid = cov & np.all([np.isfinite(x) for x in nreg], 0)
    v = np.stack([frame(m) for m in VSTEPS]).astype(np.uint8)
    c = np.stack([np.rint(chance(m) * 100) for m in CSTEPS]).astype(np.uint8)
    o = np.full((len(OLEADS),) + valid.shape, 255, np.uint8)
    for i, m in enumerate(OLEADS):
        fl = t9.mrms_flag(t0 + dt.timedelta(minutes=m))
        if fl is None:
            continue
        mi, mj = np.clip(M['mi'], 0, fl.shape[0] - 1), np.clip(M['mj'], 0, fl.shape[1] - 1)
        f2 = fl[mi, mj]; inside = (M['mi'] >= 0) & (M['mi'] < fl.shape[0]) & (M['mj'] >= 0) & (M['mj'] < fl.shape[1])
        ok = inside & (f2 > -3)
        o[i] = np.where(ok, (f2 > 0).astype(np.uint8), 255)
    # the live map after 2 hours (pipeline/longrange.py as on main): the radar extrapolation at 120 minutes and the HRRR blend at whole
    # hours, reflectivity codes (0 no coverage, otherwise 1 + dBZ), with their minutes after the issue
    L = meta.get('long') or {}; lz, lmin = [], []
    for f in L.get('frames', []):
        if f['minutes'] == 120 or f.get('kind') == 'model':
            img = np.asarray(Image.open(os.path.join(out, 'detail', L['base'].strip('/'), 'regional', f['name'] + '.png')))
            lz.append(img[..., 0] if img.ndim == 3 else img); lmin.append(f['minutes'])
    live = dict(lz=np.stack(lz).astype(np.uint8), lmin=np.array(lmin, np.int16)) if lz else {}
    return dict(**live, issued=np.array(str(t0)), v=v, v0=frame(0).astype(np.uint8), c=c, o=o, valid=valid, sx=cx[sok].astype(np.int16), sy=cy[sok].astype(np.int16),
                sid=np.array([s['id'] for s, k in zip(st, sok) if k]))


def run_job(job):
    at, part = job
    fn = f'{FDIR}/{part}/{at}.npz'
    if os.path.exists(fn):
        return at, 'cached'
    tmp = tempfile.mkdtemp(dir=os.environ.get('WW_TMP'))
    try:
        for attempt in range(2):
            subprocess.run([sys.executable, t9c.__file__, 'one', at, tmp], capture_output=True, text=True, timeout=2400)
            if os.path.exists(f'{tmp}/out/meta.json'):
                break
            shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
        else:
            return at, 'FAIL run twice'
        z = sample(tmp)
        np.savez_compressed(fn + '.tmp.npz', **z); os.replace(fn + '.tmp.npz', fn)
        return at, 'ok'
    except Exception as e:
        import traceback
        return at, f'FAIL {e} {traceback.format_exc()[-300:]}'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def truth_job(fn):
    out = fn[:-4] + '_o.npz'
    if os.path.exists(out):
        return fn, 'cached'
    z = np.load(fn); t0 = dt.datetime.fromisoformat(str(z['issued'])); valid = z['valid']
    M = t9.maps(None)
    o = np.full((len(OSTEPS),) + valid.shape, 255, np.uint8)
    for i, m in enumerate(OSTEPS):
        fl = t9.mrms_flag(t0 + dt.timedelta(minutes=m))
        if fl is None:
            continue
        mi, mj = np.clip(M['mi'], 0, fl.shape[0] - 1), np.clip(M['mj'], 0, fl.shape[1] - 1)
        f2 = fl[mi, mj]; inside = (M['mi'] >= 0) & (M['mi'] < fl.shape[0]) & (M['mj'] >= 0) & (M['mj'] < fl.shape[1])
        o[i] = np.where(inside & (f2 > -3), (f2 > 0).astype(np.uint8), 255)
    np.savez_compressed(out + '.tmp.npz', o5=o); os.replace(out + '.tmp.npz', out)
    return fn, 'ok'


OSTEPS = tuple(range(150, 301, 5))


if __name__ == '__main__':
    if sys.argv[1] == 'truth':
        files = sorted(f for f in glob.glob(f'{FDIR}/{sys.argv[2]}/*.npz') if not f.endswith('_o.npz') and 'tmp' not in f)
        with cf.ThreadPoolExecutor(4) as ex:
            for i, (f, s) in enumerate(ex.map(truth_job, files)):
                print(i + 1, len(files), os.path.basename(f), s, flush=True)
    if sys.argv[1] == 'dev':
        os.makedirs(f'{FDIR}/dev', exist_ok=True)
        todo = [(f'{t:%Y%m%d%H%M}', 'dev') for d in t3.DEV for t in t3.issues(d)]
        with cf.ProcessPoolExecutor(int(sys.argv[2])) as ex:
            for i, (at, s) in enumerate(ex.map(run_job, todo)):
                print(i + 1, len(todo), at, s, flush=True)
    if sys.argv[1] == 'held':                         # the final check only (one rule, fixed beforehand)
        os.makedirs(f'{FDIR}/held', exist_ok=True)
        todo = [(f'{t:%Y%m%d%H%M}', 'held') for d in t3.HELD for t in t3.issues(d)]
        with cf.ProcessPoolExecutor(int(sys.argv[2])) as ex:
            for i, (at, s) in enumerate(ex.map(run_job, todo)):
                print(i + 1, len(todo), at, s, flush=True)
    if sys.argv[1] == 'screen':
        os.makedirs(f'{FDIR}/dev', exist_ok=True)
        with cf.ProcessPoolExecutor(int(sys.argv[2])) as ex:
            for i, (at, s) in enumerate(ex.map(run_job, [(a, 'dev') for a in sys.argv[3:]])):
                print(i + 1, len(sys.argv) - 3, at, s, flush=True)
    if sys.argv[1] == 'run':
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        for p in ('dev', 'held'):
            os.makedirs(f'{FDIR}/{p}', exist_ok=True)
        todo = [(f'{t:%Y%m%d%H%M}', 'dev') for d in t3.DEV for t in t3.issues(d)] + \
               [(f'{t:%Y%m%d%H%M}', 'held') for d in t3.HELD for t in t3.issues(d)]
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(run_job, todo)):
                print(i + 1, len(todo), at, s, flush=True)
