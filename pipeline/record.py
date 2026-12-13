#!/usr/bin/env python3
"""The record (docs/SYSTEM.md, Part 6.1): what the site published, kept at every station so it can be scored later.

Only what we compute and publish is recorded here. What NOAA and others publish is already archived where we can fetch it again when
scoring: station reports with present weather (Iowa Environmental Mesonet), MRMS, the HRRR, RRFS, the NBM, RTMA and URMA (AWS), and the
official NWS forecast grids (AWS, noaa-ndfd-pds). The hourly correction and days 1 to 3 already keep their own station tables (archive/).

    python pipeline/record.py radar OUT_DIR LONG_ROOT STATIONS DEST

radar: one radar run, read from the images the page itself reads (OUT_DIR/meta.json and OUT_DIR/regional/*.png: the newest observation and
the forecast to 90 minutes; LONG_ROOT/radar/v3/<issue>/regional/*.png: the frames to 6 hours), sampled at every station of STATIONS
(config/stations.json) the way the page samples a place (site/app.js, pointSeries('regional', ..., 2)):
    at     the 4.4 km pixel that holds the station
    near   the largest value in the 5 x 5 pixels around it (about 10 km each way)
Values are the images' codes: 0 = no radar coverage, otherwise 1 + reflectivity in dBZ (0, or 10 to 95 in steps of 5, rounded down).
Writes DEST/record/radar/YYYYmmdd/YYYYmmddHHMMSS.npz:
    ids (stations), minutes (lead of each frame; 0 = the newest observation), kind (0 observed, 1 forecast to 90 minutes, 2 radar forecast beyond 90 minutes, 3 hourly radar-to-HRRR blend to 6 hours),
    at, near (uint8, frames x stations), issued (ISO time)
    pminutes, pat, pnear   when the run has precipitation-now frames (meta.json "precip"; LONG_ROOT/<base>/regional/*.png): the same
                           sampling of the MRMS flag's share of precipitating cells, codes 0 = no coverage, otherwise 1 + round(20 x share)
"""
import sys, os, json, math, datetime as dt
import numpy as np
from PIL import Image


def merc_y(lat):
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def sample(img, cx, cy, ok, R=2):
    H, W = img.shape
    at = np.zeros(len(cx), np.uint8); near = np.zeros(len(cx), np.uint8)
    at[ok] = img[cy[ok], cx[ok]]
    for dy in range(-R, R + 1):
        yy = np.clip(cy + dy, 0, H - 1)
        for dx in range(-R, R + 1):
            near = np.maximum(near, np.where(ok, img[yy, np.clip(cx + dx, 0, W - 1)], 0))
    return at, near


def radar(out_dir, long_root, stations, dest):
    meta = json.load(open(os.path.join(out_dir, 'meta.json')))
    st = json.load(open(stations))
    b, lv = meta['bounds'], meta['levels']['regional']
    W, H = lv['width'], lv['height']
    lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])
    cx = np.floor((lon - b['west']) / (b['east'] - b['west']) * W).astype(int)
    yN, yS = merc_y(b['north']), merc_y(b['south'])
    cy = np.floor((yN - np.array([merc_y(min(max(a, -85), 85)) for a in lat])) / (yN - yS) * H).astype(int)
    ok = (cx >= 0) & (cy >= 0) & (cx < W) & (cy < H)
    frames = [(f['minutes'], 0 if f['kind'] == 'obs' else 1, os.path.join(out_dir, 'regional', f['name'] + '.png'))
              for f in meta['frames'] if f['minutes'] >= 0]
    lg = meta.get('long') or {}
    if lg.get('base'):
        for f in lg.get('frames', []) + (lg.get('model') or {}).get('frames', []):
            frames.append((f['minutes'], 2 if f.get('kind') != 'model' else 3, os.path.join(long_root, lg['base'].strip('/'), 'regional', f['name'] + '.png')))
    mins, kinds, ats, nears = [], [], [], []
    for m, k, p in sorted(frames):
        if not os.path.exists(p) or (k >= 2 and m in mins):
            continue
        img = np.asarray(Image.open(p).convert('L'))
        if img.shape != (H, W):
            continue
        a, n = sample(img, cx, cy, ok)
        mins.append(m); kinds.append(k); ats.append(a); nears.append(n)
    if not mins:
        print('record: no frames'); return 1
    extra = {}
    pr = meta.get('precip') or {}
    if pr.get('base'):                                              # precipitation now from the MRMS flag, to 90 minutes (nowcast.precip_outputs)
        pm, pa, pn = [], [], []
        for nm in pr.get('frames', []):
            p = os.path.join(long_root, pr['base'].strip('/'), 'regional', nm + '.png')
            if not os.path.exists(p):
                continue
            img = np.asarray(Image.open(p))
            img = img[..., 0] if img.ndim == 3 else img               # the learned frames carry the snow share in green; the code is red
            if img.shape != (H, W):
                continue
            a, n = sample(img, cx, cy, ok)
            pm.append(0 if nm == 'o0' else int(nm[1:])); pa.append(a); pn.append(n)
        if pm:
            extra = {'pminutes': np.array(pm, np.int16), 'pat': np.stack(pa), 'pnear': np.stack(pn)}
    t0 = dt.datetime.strptime(meta['issued'][:19], '%Y-%m-%dT%H:%M:%S')
    path = os.path.join(dest, 'record', 'radar', f'{t0:%Y%m%d}', f'{t0:%Y%m%d%H%M%S}.npz')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    np.savez_compressed(path, ids=np.array([s['id'] for s in st]), minutes=np.array(mins, np.int16), kind=np.array(kinds, np.int8),
                        at=np.stack(ats), near=np.stack(nears), issued=np.array(meta['issued']), **extra)
    print(f'record: {path} frames {len(mins)} (to {max(mins)} min) stations {int(ok.sum())} bytes {os.path.getsize(path)}')
    return 0


if __name__ == '__main__':
    if len(sys.argv) >= 6 and sys.argv[1] == 'radar':
        sys.exit(radar(*sys.argv[2:6]))
    print(__doc__); sys.exit(2)
