#!/usr/bin/env python3
"""One saved hour of the live site's cloud images with the motion between them, for the test page: python pack.py OUT"""
import sys, os, json, zlib, urllib.request, datetime as dt, numpy as np, cv2; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
O = sys.argv[1]; sys.argv = ['x', '', '']; from test import motion
os.makedirs(O, exist_ok=True); get = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'weatherwatcher'}), timeout=60).read()
S = json.loads(get('https://api.weatherwatcher.net/v1/manifest'))['sat']; F = S['frames']; im = []
for i, f in enumerate(F):
    b = get('https://data.weatherwatcher.net/' + S['base'] + f['name'] + '-r.webp'); open(f'{O}/r{i}.webp', 'wb').write(b); a = cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_GRAYSCALE); h = a.shape[0] // 2; im.append((a[:h], a[h:]))
    half = np.vstack([cv2.resize(q, (a.shape[1] // 2, h // 2), interpolation=cv2.INTER_AREA) for q in im[-1]]); cv2.imwrite(f'{O}/m{i}.webp', half, [cv2.IMWRITE_WEBP_QUALITY, 80])
w, m, off = a.shape[1], [], []; g = (w // 8, h // 8)
for p, q in zip(im, im[1:]):
    b = np.rint(cv2.resize(motion(p, q, 'full3'), g, interpolation=cv2.INTER_AREA) * 16).astype(np.int32); x = np.diff(b, axis=1, prepend=0); x[:, 0] = np.diff(b[:, 0], axis=0, prepend=0); x = np.moveaxis(x, 2, 0).astype('<i2').tobytes(); m.append(zlib.compress(x[::2] + x[1::2], 9))
o = 0
for x in m: off.append([o, len(x)]); o += len(x)
open(f'{O}/motion.bin', 'wb').write(b''.join(m)); t = [dt.datetime.fromisoformat(f['time'][:19]) for f in F]
json.dump({'issued': F[-1]['time'], 't': [(x - t[-1]).total_seconds() / 60 for x in t], 'bounds': S['bounds'], 'size': [w, h], 'grid': list(g), 'motion': off}, open(f'{O}/index.json', 'w')); print(len(F), 'images', F[0]['time'], F[-1]['time'], 'motion', round(o / 1e6, 2), 'MB')
