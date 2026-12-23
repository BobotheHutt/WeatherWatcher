"""The map at a fixed list of places against what the place shows (docs/SYSTEM.md 10.4; docs/REDESIGN.md step 1c), part 1 of 2.

    python pipeline/mapcheck.py OUT_DIR LONG_DIR STATIONS.json EXPECTED.json

For every place of the list (config/stations.json) and every frame to 90 minutes, the value the map draws there: the pixel of the published
radar frame at the spot (OUT_DIR/spot/<frame>.png) and of the precipitation estimate's frame (LONG_DIR/<precip base>regional/<frame>.png), found
with the map's own projection from meta.json (Web Mercator bounds and the regional image size; the pixel that contains the place, as the
page's pointSeries). Part 2, pipeline/mapcheck.mjs, reads the same places from the 90-minute file with the Worker's own code (soonPart in
worker/index.js) and fails when any value differs. The radar job runs both before it names the run in the manifest.
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image


def merc_y(lat):
    return math.log(math.tan(math.pi / 4 + lat * math.pi / 360))


def main(out_dir, long_dir, stations, dest):
    meta = json.load(open(os.path.join(out_dir, 'meta.json')))
    b, lv = meta['bounds'], meta['levels']['regional']
    W, H = lv['width'], lv['height']
    places = [(s['id'], s['lat'], s['lon']) for s in json.load(open(stations))]
    pm = meta.get('precip') or {}
    pnames = set(pm.get('frames') or [])
    frames = sorted((f for f in meta['frames'] if 0 <= f['minutes'] <= 90), key=lambda f: f['minutes'])
    cells = []
    for pid, lat, lon in places:
        cx = math.floor((lon - b['west']) / (b['east'] - b['west']) * W)
        cy = math.floor((merc_y(b['north']) - merc_y(lat)) / (merc_y(b['north']) - merc_y(b['south'])) * H)
        cells.append((pid, lat, lon, cx, cy, 0 <= cx < W and 0 <= cy < H))
    out = {'issued': meta['issued'], 'frames': [f['name'] for f in frames], 'places': []}
    imgs = {}
    for f in frames:
        n = f['name']
        reg = np.asarray(Image.open(os.path.join(out_dir, 'spot', n + '.png')).convert('L'))
        red = None
        p = os.path.join(long_dir, pm.get('base', ''), 'regional', n + '.png')
        if n in pnames and os.path.exists(p):
            red = np.asarray(Image.open(p).convert('RGB'))[..., 0]
        imgs[n] = (reg, red)
    for pid, lat, lon, cx, cy, inside in cells:
        e = {'id': pid, 'lat': lat, 'lon': lon, 'inside': inside}
        if inside:
            e['reg'] = [int(imgs[n][0][cy, cx]) for n in out['frames']]
            e['red'] = [None if imgs[n][1] is None else int(imgs[n][1][cy, cx]) for n in out['frames']]
        out['places'].append(e)
    json.dump(out, open(dest, 'w'), separators=(',', ':'))
    print(f'map check: {sum(c[5] for c in cells)} of {len(cells)} places inside the radar area, {len(frames)} frames')


if __name__ == '__main__':
    main(*sys.argv[1:5])
