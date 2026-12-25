#!/usr/bin/env python3
"""Where the map shows our own cloud forecast (site/clouds-water.webp, made once): the oceans, from 0 at the coast to full 100 km out, on the satellite images' rectangle. Natural Earth's 1:10m land (public domain). The Great
Lakes count as land, as do islands of the United States of any size (the hourly forecast is theirs); other islands under 15,000 km2 are left out, so that they make no holes. python watermask.py OUT.webp"""
import json, sys, urllib.request, numpy as np, cv2
from PIL import Image
from scipy.ndimage import distance_transform_edt
from satellite import bounds, target_grid, R_EARTH
W, OFF = 975, 100.
G = json.loads(urllib.request.urlopen('https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_land.geojson', timeout=120).read()); X, Y = target_grid(W); H = X.shape[0]; w, e, s, n = bounds(); my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2)); L = np.zeros((H, W), np.uint8)
US = ((-83.3, -80, 24.3, 25.7), (-121, -118, 32.6, 34.3), (-74.5, -66.5, 39.5, 45), (-77, -75, 34, 38), (-92, -88, 28.8, 30.6), (-125.5, -122, 45, 49))
for f in G['features']:
    g = f['geometry']
    for p in (g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]):
        r = np.array(p[0])[:, :2]; lo, la = r[:, 0], r[:, 1]
        if lo.max() < w - 5 or lo.min() > e + 5 or la.max() < s - 5 or la.min() > n + 5: continue
        c = np.cos(np.radians(la.mean())); area = abs(np.sum(lo * np.roll(la, 1) - np.roll(lo, 1) * la)) / 2 * 111.2 ** 2 * c
        if area < 15000 and not any(a < lo.mean() < b and c_ < la.mean() < d for a, b, c_, d in US): continue
        q = np.stack([(lo - w) / (e - w) * W, (my(n) - my(la)) / (my(n) - my(s)) * H], 1); cv2.fillPoly(L, [np.int32(np.rint(q * 16))], 1, shift=4)
km = np.radians(78 / W) * R_EARTH / 1000 / np.cosh(Y / R_EARTH); d = np.clip(distance_transform_edt(L == 0) * km / OFF, 0, 1); m = np.rint(d * d * (3 - 2 * d) * 255).astype(np.uint8); Image.fromarray(m, 'L').save(sys.argv[1], 'WEBP', quality=60); print('water', (m > 127).mean().round(2))
