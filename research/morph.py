"""How well do in-between frames match the real radar? (smooth playback, docs/RESEARCH.md)

For each case, two MRMS scans A (time t) and B (t + gap) are used to make the frame at a time between them for which a real
scan exists, and that frame is scored against the real scan at full resolution (0.01 degrees, about 1 km).

    python3 morph.py dev                       # the 8th and 22nd of each month of 2025, 21:00 UTC
    python3 morph.py A                         # held out: the 15th (use once)

Methods: near = the nearer of A and B (what a stepping loop shows); fade = A and B blended; coarse = A and B moved along the
motion the 4.4 km forecast uses (4 x 4 maximum, 17 km smoothing, from the scan 10 minutes before A), then blended;
pair = moved along motion found between A and B themselves on a 2 km grid with 4 km smoothing; pair2 = the same with 8 km.
Scores over pixels where truth or frame has at least 10 dBZ: mean absolute error (dBZ), CSI at 20 and 35 dBZ, FSS at 30 dBZ
in 5 km windows, and the ratio of mean gradient size to the truth's (1 = as sharp as the real scan, below 1 = blurred).
"""
import sys, os, re, gzip, json, urllib.request, urllib.parse, datetime as dt, multiprocessing as mp
import xml.etree.ElementTree as ET
import numpy as np, cv2

BASE = 'https://noaa-mrms-pds.s3.amazonaws.com'
PFX = 'CONUS/MergedReflectivityQCComposite_00.50/'
NS = {'s': 'http://s3.amazonaws.com/doc/2006-03-01/'}
SET = sys.argv[1] if len(sys.argv) > 1 else 'dev'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results', f'morph_{SET}.json')


def list_day(d):
    keys, tok = [], None
    while True:
        u = f"{BASE}/?list-type=2&prefix={PFX}{d:%Y%m%d}/&max-keys=1000" + (f"&continuation-token={urllib.parse.quote(tok)}" if tok else '')
        r = ET.fromstring(urllib.request.urlopen(u, timeout=60).read())
        keys += [c.find('s:Key', NS).text for c in r.findall('s:Contents', NS)]
        t = r.find('s:NextContinuationToken', NS)
        if t is None:
            return keys
        tok = t.text


def ktime(k):
    m = re.search(r'_(\d{8})-(\d{6})\.grib2', k)
    return dt.datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S')


def load(key):
    import pygrib
    for k in range(3):
        try:
            raw = gzip.decompress(urllib.request.urlopen(f'{BASE}/{key}', timeout=120).read()); break
        except Exception:
            if k == 2:
                raise
    v = np.asarray(pygrib.fromstring(raw).values, dtype=np.float32)
    return np.where(v > -998, np.clip(v, 0, 95), 0).astype(np.float32)


def img8(v):
    return (np.clip(np.where(v < 10, 0, v), 0, 70) / 70 * 255).astype(np.uint8)


def flow_coarse(p, c):
    """the pipeline's motion: 4 x 4 maximum, DIS medium, 4-cell smoothing; returns full-grid cells per 10 minutes"""
    a = p.reshape(875, 4, 1750, 4).max(axis=(1, 3)); b = c.reshape(875, 4, 1750, 4).max(axis=(1, 3))
    f = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(img8(a), img8(b), None)
    f = cv2.GaussianBlur(f, (0, 0), 4.0)
    return cv2.resize(f, (7000, 3500), interpolation=cv2.INTER_LINEAR) * 4


def flow_pair(a, b, sig):
    """motion between a and b on a 2 km grid (2 x 2 maximum), smoothed by sig cells; returns full-grid cells over the interval"""
    a2 = a.reshape(1750, 2, 3500, 2).max(axis=(1, 3)); b2 = b.reshape(1750, 2, 3500, 2).max(axis=(1, 3))
    f = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(img8(a2), img8(b2), None)
    f = cv2.GaussianBlur(f, (0, 0), sig)
    return cv2.resize(f, (7000, 3500), interpolation=cv2.INTER_LINEAR) * 2


GX = GY = None


def morph(a, b, d, al):
    """d: displacement from a to b over the interval (full-grid cells); frame at fraction al"""
    global GX, GY
    if GX is None:
        GX, GY = np.meshgrid(np.arange(7000, dtype=np.float32), np.arange(3500, dtype=np.float32))
    wa = cv2.remap(a, GX - al * d[..., 0], GY - al * d[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    wb = cv2.remap(b, GX + (1 - al) * d[..., 0], GY + (1 - al) * d[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return (1 - al) * wa + al * wb


def scores(f, t):
    m = (f >= 10) | (t >= 10)
    if m.sum() < 20000:
        return None
    out = {'mae': float(np.abs(f - t)[m].mean())}
    for th in (20, 35):
        a, b = f >= th, t >= th
        h, fa, mi = (a & b).sum(), (a & ~b).sum(), (~a & b).sum()
        out[f'csi{th}'] = float(h / max(1, h + fa + mi))
    a, b = (f >= 30).astype(np.float32), (t >= 30).astype(np.float32)
    pa, pb = cv2.blur(a, (5, 5)), cv2.blur(b, (5, 5))
    out['fss30'] = float(1 - ((pa - pb) ** 2).sum() / max(1e-9, (pa ** 2).sum() + (pb ** 2).sum()))
    g = lambda x: np.hypot(cv2.Sobel(x, cv2.CV_32F, 1, 0), cv2.Sobel(x, cv2.CV_32F, 0, 1))[m].mean()
    out['sharp'] = float(g(f) / max(1e-6, g(t)))
    return out


def case(d):
    cache = os.path.join(os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')), 'morph', f'{d}.json')
    if os.path.exists(cache):
        return json.load(open(cache))
    res = case_run(d)
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    json.dump(res, open(cache, 'w'))
    return res


def case_run(d):
    cv2.setNumThreads(1)
    keys = {ktime(k): k for k in list_day(d)}
    ts = sorted(keys)
    near = lambda m: min(ts, key=lambda x: abs((x - m).total_seconds()))
    t0 = near(dt.datetime(d.year, d.month, d.day, 21, 0))
    i0 = ts.index(t0)
    seq = ts[i0:i0 + 6]                                             # t0 and the next five scans (about 2 minutes apart)
    prev = near(t0 - dt.timedelta(minutes=10))
    Z = {t: load(keys[t]) for t in seq + [prev]}
    res = []
    for ia, ib in ((0, 2), (0, 5)):                                 # about 4 and 10 minutes apart
        A, B = seq[ia], seq[ib]
        gap = (B - A).total_seconds() / 60
        fc = flow_coarse(Z[prev], Z[A]) * (gap / 10) / ((A - prev).total_seconds() / 600)
        fp = flow_pair(Z[A], Z[B], 2.0)
        fp2 = flow_pair(Z[A], Z[B], 4.0)
        for im in range(ia + 1, ib):
            T = seq[im]; al = (T - A).total_seconds() / 60 / gap
            truth = Z[T]
            frames = {'near': Z[A] if al < 0.5 else Z[B], 'fade': (1 - al) * Z[A] + al * Z[B],
                      'coarse': morph(Z[A], Z[B], fc, al), 'pair': morph(Z[A], Z[B], fp, al), 'pair2': morph(Z[A], Z[B], fp2, al)}
            sc = {k: scores(v, truth) for k, v in frames.items()}
            if all(sc.values()):
                res.append({'date': str(d), 'gap': round(gap, 1), 'alpha': round(al, 2), **sc})
    print(d, len(res), flush=True)
    return res


if __name__ == '__main__':
    days = (8, 22) if SET == 'dev' else (15,)
    dates = [dt.date(2025, m, dd) for m in range(1, 13) for dd in days]
    with mp.Pool(3) as pool:
        rows = [r for rs in pool.map(case, dates) for r in rs]
    json.dump(rows, open(OUT, 'w'))
    meths = ['near', 'fade', 'coarse', 'pair', 'pair2']
    for g in sorted({r['gap'] > 6 for r in rows}):
        sub = [r for r in rows if (r['gap'] > 6) == g]
        print(f"\ngap {'about 10' if g else 'about 4'} min, {len(sub)} frames from {len({r['date'] for r in sub})} dates")
        for s in ('mae', 'csi20', 'csi35', 'fss30', 'sharp'):
            print(f'{s:6s} ' + '  '.join(f"{m} {np.mean([r[m][s] for r in sub]):.3f}" for m in meths))
        rng = np.random.default_rng(0)
        dts = sorted({r['date'] for r in sub})
        for a, b, s in (('pair', 'coarse', 'mae'), ('pair', 'fade', 'mae'), ('pair', 'coarse', 'csi35'), ('pair2', 'pair', 'mae')):
            per = {d: np.mean([r[a][s] - r[b][s] for r in sub if r['date'] == d]) for d in dts}
            v = np.array(list(per.values()))
            bs = [rng.choice(v, len(v)).mean() for _ in range(2000)]
            print(f'{a} - {b} {s}: {v.mean():+.3f}  95% interval {np.percentile(bs, 2.5):+.3f} to {np.percentile(bs, 97.5):+.3f} (by date)')
