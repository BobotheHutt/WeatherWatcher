"""One past radar run made again with the live pipeline, keeping at every station what the hours' chances can be made from (docs/RESEARCH.md section 57).

    WW_DATA=... python research/onehour/run.py YYYYmmddHHMM OUT.npz

"Live" is the code of commit f43c8b1 (pipeline/soon.py before RESEARCH 57), so run it with that file. As live, but: station reports from the Iowa archive (research/t3.py) and the hourly NBM file of the run started 95 minutes before. Kept, per station: the map's own chance P at every frame after 2 hours at the
place and within 2 and 6 cells; the estimate at every step to 2 hours at the place and within 2 cells; what is live for the hours H+2 to H+5; the NBM's chance, its chance that snow is falling and share of snow."""
import sys, os, json, tempfile, shutil, datetime as dt, numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, '..', '..'); sys.path[:0] = [os.path.join(ROOT, 'research'), os.path.join(ROOT, 'pipeline')]
at, out = sys.argv[1:3]; D = os.environ['WW_DATA']; cv2.setNumThreads(1)
import PIL.Image as PI
_s = PI.Image.save
def quick(self, fp, format=None, **k): k.pop('optimize', None); k['compress_level'] = 1; return _s(self, fp, format, **k)      # the same pixels, less compression
PI.Image.save = quick
import t3, transition as X, soon, field, longrange, zlib
longrange.snow_pack = lambda *a: b''; keep = {}


def nbm(t0):
    run = (t0 - dt.timedelta(minutes=95)).replace(minute=0, second=0, microsecond=0); d = f'{D}/nbm/{run:%Y%m%d%H}'; X.newest_run = lambda a: run
    if not os.path.exists(d + '/meta.json'):
        w = tempfile.mkdtemp(dir=D); X.nbm_job(w, run); os.makedirs(D + '/nbm', exist_ok=True); shutil.move(f'{w}/nbm1h/{run:%Y%m%d%H}', d); shutil.rmtree(w)
    m = json.load(open(d + '/meta.json')); rd = lambda n, s: np.frombuffer(zlib.decompress(open(f'{d}/{n}.bin', 'rb').read()), np.uint8).reshape(s); assert m['snow'], 'no snow in the NBM file'
    m['snow_planes'] = rd('snow', [2] + m['shape']); keep['nbm'] = m; return m, rd('chance', m['shape'])


X.nbm_chance = nbm; _h, _b = soon.hour_chances, field.build
def hours(t0, codes, planes, **k): o = _h(t0, codes, planes, **k); keep.update(t0=t0, codes=codes, planes=planes, live=o[0], plan=o[1]); return o
def fld(d, *a, **k): e = _b(d, *a, **k); z = np.load(os.path.join(d, e['base'], 'chance.npz')); keep['P'] = {int(t): c.astype(np.float32) for t, c in zip(z['minutes'], z['chance'])}; return e
soon.hour_chances, field.build = hours, fld
tmp = tempfile.mkdtemp(dir=D)
try:
    try: t3.one(at, tmp)
    except SystemExit: pass
    m = json.load(open(tmp + '/out/meta.json')); t0 = keep['t0']; b = m['bounds']; H, W = keep['live'].shape[1:]; st = t3.stations(); lat, lon = [np.array([s[k] for s in st], float) for k in ('lat', 'lon')]; my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2))
    cx = np.floor((lon - b['west']) / (b['east'] - b['west']) * W).astype(int); cy = np.floor((my(b['north']) - my(lat)) / (my(b['north']) - my(b['south'])) * H).astype(int); ok = (cx >= 0) & (cy >= 0) & (cx < W) & (cy < H); cx, cy = cx.clip(0, W - 1), cy.clip(0, H - 1)
    near = lambda a, r: (cv2.dilate(a, np.ones((2 * r + 1, 2 * r + 1), np.uint8)) if r else a)[cy, cx]; T = sorted(keep['P']); S = sorted(keep['codes']); ends = [t0.replace(minute=0, second=0) + dt.timedelta(hours=k + 2) for k in range(7)]; no = np.full((H, W), 255, np.uint8); sp = soon.snow_planes(keep['nbm'])
    np.savez_compressed(out + '.t.npz', t0=t0.isoformat(), ok=ok, T=T, S=S, P=np.stack([[near(np.nan_to_num(keep['P'][t], nan=-1), r) for r in (0, 2, 6)] for t in T]), V=np.stack([[near(keep['codes'][s], r) for r in (0, 2)] for s in S]), live=keep['live'][:, cy, cx],
                        fit=[bool(h['fit']) for h in keep['plan']], nbm=np.stack([keep['planes'].get(e, no)[cy, cx] for e in ends]), fall=np.stack([sp[e][0][cy, cx] if e in sp else no[cy, cx] for e in ends]), sw=np.stack([sp[e][1][cy, cx] if e in sp else no[cy, cx] for e in ends]))
    f = f"{D}/frames/{at}"; b_ = m['long']['base']; os.makedirs(f'{f}/{b_}field', exist_ok=True)      # the map's frames and their motion, for research/drawn_motion/test.py
    shutil.copytree(f'{tmp}/detail/{b_}field/regional', f'{f}/{b_}field/regional', dirs_exist_ok=True); shutil.copytree(f'{tmp}/detail/{b_}flow', f'{f}/{b_}flow', dirs_exist_ok=True); shutil.copy(tmp + '/out/meta.json', f'{f}/{b_}meta.json')
    os.replace(out + '.t.npz', out); print(at, 'ok', T[0], T[-1])
finally: shutil.rmtree(tmp, ignore_errors=True)
