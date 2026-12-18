"""The next 90 minutes at any place, for the Worker (docs/SYSTEM.md 10.11): the values the page read from the radar images itself.

Built by the nowcast run from the images it has just written, so the values are those the map draws: for each cell of the 4.4 km grid and
each frame from now (o0) to 90 minutes (f5 ... f90),
    at      the frame's byte at the cell (0 = no radar coverage, else 1 + reflectivity in dBZ)
    near    the strongest reflectivity within 2 cells (dBZ, at least 0)
    pat     the precipitation frame's red byte at the cell (0 = no coverage, else 1 + round(20 x value)); 255 = no precipitation frame
    pnear   the largest red byte within 2 cells
    psnow   the green byte (share of snow) at the cell with the largest red byte within 2 cells (the cell itself on a tie)
    pice    the blue byte (freezing rain or ice pellets) at the same cell
Within 2 cells is the 5 x 5 block around the cell, cut at the grid's edge, as the page read it (pointSeries, R = 2).

    radar/v3/<issue>/soon.bin   (tiles + 1) uint32 offsets (little-endian, from the start of the file), then the tiles; each tile zlib-
                                compressed uint8, shape (frames, 6, TILE, TILE) in the order above
    radar/soon/latest.json      the file's description, the radar entry's "soon" in the manifest (pipeline/manifest.py): issue, file, tile, tiles_x, width, height, bounds (Web Mercator), frames [{name, minutes, kind}],
                                typed and iced (the green and blue bytes hold the learned type and the icing call)
"""
import os, io, json, zlib
import numpy as np
from PIL import Image

TILE = 32
R = 2
VARS = ('at', 'near', 'pat', 'pnear', 'psnow', 'pice')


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


def build(out_dir, long_dir, meta):
    """write radar/v3/<issue>/soon.bin and radar/soon/latest.json under long_dir from the frames in out_dir/regional and the precipitation
    frames (meta['precip']); -> seconds"""
    import time
    t0 = time.time()
    frames = [f for f in meta['frames'] if 0 <= f['minutes'] <= 90]
    lv = meta['levels']['regional']; H, W = lv['height'], lv['width']
    pm = meta.get('precip') or {}; pnames = set(pm.get('frames') or [])
    vals = np.zeros((len(frames), 6, H, W), np.uint8)
    for k, f in enumerate(frames):
        reg = _read(os.path.join(out_dir, 'regional', f['name'] + '.png'), 'L')
        prc = None
        if f['name'] in pnames:
            p = os.path.join(long_dir, pm['base'], 'regional', f['name'] + '.png')
            if os.path.exists(p):
                prc = _read(p, 'RGB')
        vals[k] = frame_values(reg, prc)
    ty, tx = -(-H // TILE), -(-W // TILE)
    buf = io.BytesIO(); offs = [4 * (ty * tx + 1)]
    for a in range(ty):
        for c in range(tx):
            t = np.zeros((len(frames), 6, TILE, TILE), np.uint8)
            blk = vals[:, :, a * TILE:(a + 1) * TILE, c * TILE:(c + 1) * TILE]
            t[:, :, :blk.shape[2], :blk.shape[3]] = blk
            buf.write(zlib.compress(t.tobytes(), 6)); offs.append(offs[0] + buf.tell())
    issue = meta['issued'][:19].replace('-', '').replace(':', '').replace('T', '')
    rel = f'radar/v3/{issue}/soon.bin'
    os.makedirs(os.path.join(long_dir, os.path.dirname(rel)), exist_ok=True)
    with open(os.path.join(long_dir, rel), 'wb') as fo:
        fo.write(np.array(offs, '<u4').tobytes()); fo.write(buf.getvalue())
    latest = {'issue': meta['issued'], 'file': rel, 'tile': TILE, 'tiles_x': tx, 'tiles_y': ty, 'width': W, 'height': H,
              'bounds': meta['bounds'], 'vars': list(VARS),
              'typed': bool((pm.get('info') or {}).get('type')), 'iced': bool((pm.get('info') or {}).get('ice')), 'frames': [{k: f[k] for k in ('name', 'minutes', 'kind')} for f in frames]}
    os.makedirs(os.path.join(long_dir, 'radar', 'soon'), exist_ok=True)
    json.dump(latest, open(os.path.join(long_dir, 'radar', 'soon', 'latest.json'), 'w'), separators=(',', ':'))
    return round(time.time() - t0, 1), os.path.getsize(os.path.join(long_dir, rel))
