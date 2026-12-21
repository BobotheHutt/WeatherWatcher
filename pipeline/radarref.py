#!/usr/bin/env python3
"""The reference of the radar part at the places (docs/REDESIGN.md step 5d), for worker/radarcheck.mjs.

    python pipeline/radarref.py OUT_DIR LONG_DIR STATIONS.json NBM_DIR OUT.json

For each place of STATIONS.json inside the regional grid: its cell (as the Worker finds it), the code of every step read from the published
frames (precip/ to 120 minutes, transition/ after), and each hour's chance computed again from those codes with the research code's own
design and predict functions (research/t3.py for H+1, research/t3b.py for H+2 to H+5) and the NBM 1-hour chance file in NBM_DIR
(meta.json and chance.bin of pipeline/transition.py), apart from pipeline/soon.py's vectorized version. With a typed change to the NBM
(step 5c), also the map's kind and reflectivity at the place's pixel for each of its steps.
"""
import os, sys, json, zlib, gzip, math, datetime as dt
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'research'))
import t3, t3b                                          # noqa: E402

mercY = lambda la: math.log(math.tan(math.pi / 4 + la * math.pi / 360))
cv = lambda c: (c - 1) / 20.0 if c > 0 else 0.0


def main(out_dir, long_dir, stations, nbm_dir, out):
    L = json.load(open(os.path.join(long_dir, 'radar', 'soon', 'latest.json')))
    meta = json.load(open(os.path.join(out_dir, 'meta.json')))
    t0 = dt.datetime.strptime(L['issue'][:19], '%Y-%m-%dT%H:%M:%S')
    S = L['steps']; mins = list(range(0, S['last'] + 1, S['every']))
    img, typ, refl = {}, {}, {}
    X = meta.get('transition') or {}
    for m in mins:
        nm = 'o0' if m == 0 else f'f{m}'
        d = meta['precip']['base'] if m <= S['precip_last'] else X['base']
        a = np.asarray(Image.open(os.path.join(long_dir, d, 'regional', nm + '.png')))
        img[m] = a[..., 0] if a.ndim == 3 else a
        # step 5c: the map's type (green snow, blue ice) and reflectivity image of the change to the NBM
        if m > S['precip_last'] and X.get('typed'):
            typ[m] = np.where(a[..., 2] >= 128, 2, np.where(a[..., 1] >= 128, 1, 0))
            refl[m] = np.asarray(Image.open(os.path.join(long_dir, d, 'regional', f't{m}.png')))
    nm_ = json.load(open(os.path.join(nbm_dir, 'meta.json')))
    planes = np.frombuffer(zlib.decompress(open(os.path.join(nbm_dir, 'chance.bin'), 'rb').read()), np.uint8).reshape(nm_['shape'])
    ends = {dt.datetime.fromisoformat(e.rstrip('Z')): i for i, e in enumerate(nm_['hour_ends'])}
    w3 = np.array(json.load(gzip.open(os.path.join(ROOT, 'research', 'results', 't3.json.gz')))['coef'])
    w3b = np.array(json.load(gzip.open(os.path.join(ROOT, 'research', 'results', 't3b.json.gz')))['coef'])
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
        hours = []
        for k, hh in enumerate(L['hours']):
            hs = h1 + dt.timedelta(hours=k); a = (hs - t0).total_seconds() / 60
            st = [m for m in mins if a <= m < a + 60]
            if not hh['fit'] or a + 55 > 330:
                hours.append(None); continue
            p = planes[ends[hs + dt.timedelta(hours=1)]][cy, cx]
            if p == 255 or not all(img[m][cy, cx] > 0 for m in st):
                hours.append(None); continue
            f = [max(cv(win(m, r)) for m in st) for r in (0, 2, 6, 12)]
            ups = [m for m in mins if (0 if k == 0 else a1) <= m < a + 60]
            up = max(max(cv(win(m, 12)) for m in ups), f[3])
            if k == 0:
                pr = t3.predict(w3, t3.design(np.array([[0, 0, p / 100, *f, up, 1.0]])))[0]
            else:
                pr = t3.predict(w3b, t3b.design(np.array([[0, k, p / 100, *f, up]])))[0]
            hours.append(int(min(100, max(0, round(pr * 100)))))
        mp = {str(m): [int(typ[m][cy, cx]), int(refl[m][cy, cx])] for m in typ}       # minutes -> [kind 0 rain 1 snow 2 ice, 1 + dBZ]
        places.append({'id': s.get('id'), 'lat': lat, 'lon': lon, 'cx': cx, 'cy': cy, 'codes': codes, 'hours': hours, **({'map': mp} if mp else {})})
    json.dump({'issue': L['issue'], 'places': places}, open(out, 'w'))
    print(f'radar reference: {len(places)} places, {len(mins)} steps, {len(L["hours"])} hours')


if __name__ == '__main__':
    main(*sys.argv[1:6])
