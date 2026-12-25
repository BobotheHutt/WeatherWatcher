#!/usr/bin/env python3
"""The reference of the radar part at the places (docs/REDESIGN.md step 5d), for worker/radarcheck.mjs.

    python pipeline/radarref.py OUT_DIR LONG_DIR STATIONS.json NBM_DIR OUT.json

For each place of STATIONS.json inside the regional grid: its cell (as the Worker finds it), the code of every step read from the published
frames (precip/, to 120 minutes), and each hour's chance computed again with the research code's own design and predict functions,
apart from pipeline/soon.py's vectorized version: research/t3.py for H+1 (from those codes), pipeline/hours.json for H+2 to H+5
(from the chance the map after 2 hours is drawn from, field/chance.npz of pipeline/field.py; RESEARCH 57), with the NBM 1-hour chance file in NBM_DIR
(meta.json and chance.bin of pipeline/transition.py).
"""
import os, sys, json, zlib, gzip, math, datetime as dt
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
import array                                            # noqa: E402,F401  the standard module, before research/array.py can shadow it
sys.path.insert(0, os.path.join(ROOT, 'research'))
import t3                                          # noqa: E402

mercY = lambda la: math.log(math.tan(math.pi / 4 + la * math.pi / 360))
cv = lambda c: (c - 1) / 20.0 if c > 0 else 0.0


def main(out_dir, long_dir, stations, nbm_dir, out):
    L = json.load(open(os.path.join(long_dir, 'radar', 'soon', 'latest.json')))
    meta = json.load(open(os.path.join(out_dir, 'meta.json')))
    t0 = dt.datetime.strptime(L['issue'][:19], '%Y-%m-%dT%H:%M:%S')
    S = L['steps']; mins = list(range(0, S['last'] + 1, S['every']))
    img = {}
    for m in mins:
        nm = 'o0' if m == 0 else f'f{m}'
        a = np.asarray(Image.open(os.path.join(long_dir, meta['precip']['base'], 'regional', nm + '.png')))
        img[m] = a[..., 0] if a.ndim == 3 else a
    fd = (meta.get('long') or {}).get('field'); ch = None       # the chance the map after 2 hours is drawn from
    if fd: z = np.load(os.path.join(long_dir, fd['base'], 'chance.npz')); ch = z['chance']; cm = [int(x) for x in z['minutes']]
    planes, ends = None, {}
    if any(h['fit'] for h in L['hours']):              # the NBM file is needed only for fitted hours
        nm_ = json.load(open(os.path.join(nbm_dir, 'meta.json')))
        planes = np.frombuffer(zlib.decompress(open(os.path.join(nbm_dir, 'chance.bin'), 'rb').read()), np.uint8).reshape(nm_['shape'])
        ends = {dt.datetime.fromisoformat(e.rstrip('Z')): i for i, e in enumerate(nm_['hour_ends'])}
    snow = None                                        # toward snow (RESEARCH 53): the chance that it is falling, and the share of snow
    if planes is not None and L.get('snow'):
        snow = np.frombuffer(zlib.decompress(open(os.path.join(nbm_dir, 'snow.bin'), 'rb').read()), np.uint8).reshape([2] + nm_['shape'])
    w3 = np.array(json.load(gzip.open(os.path.join(ROOT, 'research', 'results', 't3.json.gz')))['coef'])
    w7 = json.load(open(os.path.join(HERE, 'hours.json'))); lgt = lambda x: math.log(min(.995, max(.005, x)) / (1 - min(.995, max(.005, x))))
    def later(c, v): t = sum(a * b for a, b in zip(c, v)) + c[-1]; return 1 / (1 + math.exp(-t))
    h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1); a1 = (h1 - t0).total_seconds() / 60
    b = L['bounds']; W, H = L['width'], L['height']
    places = []
    for s in json.load(open(stations)):
        lat, lon = float(s['lat']), float(s['lon'])
        cx = math.floor((lon - b['west']) / (b['east'] - b['west']) * W)
        cy = math.floor((mercY(b['north']) - mercY(lat)) / (mercY(b['north']) - mercY(b['south'])) * H)
        if not (0 <= cx < W and 0 <= cy < H):
            continue
        codes = [int(img[m][cy, cx]) for m in mins]
        win = lambda m, r: int(img[m][max(0, cy - r):cy + r + 1, max(0, cx - r):cx + r + 1].max())
        hours, amts = [], []                             # each hour's chance, and what its amount is scaled by toward snow (x 50, 255 none)
        am = lambda pr, p, sh: 255 if sh <= 0 or p < 1 else int(min(254, max(0, round(50 * pr * 100 / float(p)))))
        for k, hh in enumerate(L['hours']):
            hs = h1 + dt.timedelta(hours=k); a = (hs - t0).total_seconds() / 60
            st = [m for m in mins if a <= m < a + 60]
            amts.append(255)
            if not hh['fit'] or a + 55 > 330:
                hours.append(None); continue
            p = planes[ends[hs + dt.timedelta(hours=1)]][cy, cx]
            if p == 255 or not all(img[m][cy, cx] > 0 for m in st):
                hours.append(None); continue
            fa, sh = (float(x) / 100 for x in snow[:, ends[hs + dt.timedelta(hours=1)], cy, cx]) if snow is not None else (0.0, 0.0)
            if k > 0:                                    # RESEARCH 57: from the map's own chance over the hour
                q = [i for i, x in enumerate(cm) if a - 5 <= x <= a + 65] if ch is not None else []
                if ch is not None and not q: q = [min(range(len(cm)), key=lambda i: abs(cm[i] - a - 60))]
                c = [float(ch[i][cy, cx]) for i in q]
                if not c or any(math.isnan(x) for x in c):
                    hours.append(None); continue
                w = len(st) / 12; es = [lgt(max(max(cv(win(m, r)) - .125, 0) for m in st)) for r in (0, 2)] if st else [0, 0]
                v = [lgt(sum(c) / len(c)), lgt(max(c)), w, w * es[0], w * es[1]]
                pr = later(w7['rain'], v); amts[-1] = am(pr, p, sh); pr = sh * later(w7['snow'], v) + (1 - sh) * pr
                hours.append(int(min(100, max(0, round(pr * 100))))); continue
            f = [max(cv(win(m, r)) for m in st) for r in (0, 2, 6, 12)]
            ups = [m for m in mins if (0 if k == 0 else a1) <= m < a + 60]
            up = max(max(cv(win(m, 12)) for m in ups), f[3])
            pr = t3.predict(w3, t3.design(np.array([[0, 0, sh * fa + (1 - sh) * p / 100, *f, up, 1.0]])))[0]
            amts[-1] = am(t3.predict(w3, t3.design(np.array([[0, 0, p / 100, *f, up, 1.0]])))[0], p, sh)
            hours.append(int(min(100, max(0, round(pr * 100)))))
        places.append({'id': s.get('id'), 'lat': lat, 'lon': lon, 'cx': cx, 'cy': cy, 'codes': codes, 'hours': hours, 'amounts': amts})
    json.dump({'issue': L['issue'], 'places': places}, open(out, 'w'))
    print(f'radar reference: {len(places)} places, {len(mins)} steps, {len(L["hours"])} hours')


if __name__ == '__main__':
    main(*sys.argv[1:6])
