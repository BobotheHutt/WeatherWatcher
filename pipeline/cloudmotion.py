#!/usr/bin/env python3
"""How the clouds move from one satellite image to the next, for the map's clouds (site/clouds.js; research/cloud_motion, docs/HANDOFF.md 2026-12-25): the page moves both neighbors of a moment along it, so that clouds
drift instead of fading out in one place and in at another.

Optical flow at the images' full resolution on the opacity and the shade together, both ways, averaged where there are clouds over 3 cells. pack(): on a grid of 1/8, in steps of 1/16 pixel of the full image from the
earlier image to the later one, east then south; the differences from the cell before (the first of a row: from the row above), low bytes then high bytes, zlib; several fields one after another."""
import zlib
import numpy as np, cv2

STEP, SCALE, SMOOTH = 8, 16, 3


def grid(w, h): return w // STEP, h // STEP


def motion(a, b):
    """pixels from a to b at every pixel; a and b: (opacity, shade), uint8"""
    A, B = [q[0] // 2 + q[1] // 2 for q in (a, b)]; D = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); v = (D.calc(A, B, None) - D.calc(B, A, None)) / 2
    g = cv2.GaussianBlur(np.maximum(A, B).astype(np.float32), (0, 0), 2)[..., None] + 1; return cv2.GaussianBlur(v * g, (0, 0), SMOOTH) / cv2.GaussianBlur(g, (0, 0), SMOOTH)[..., None]


def pack(*V):
    o = b''
    for v in V: b = np.rint(cv2.resize(v, grid(v.shape[1], v.shape[0]), interpolation=cv2.INTER_AREA) * SCALE).astype(np.int32); x = np.diff(b, axis=1, prepend=0); x[:, 0] = np.diff(b[:, 0], axis=0, prepend=0); o += np.moveaxis(x, 2, 0).astype('<i2').tobytes()
    return zlib.compress(o[::2] + o[1::2], 9)


# ---- our own cloud forecast over water: the newest image carried along the motion of the 20 minutes before it (research/cloud_motion/water.py: over water better than GFS on every held-out day to 6 hours). The page moves
# the image itself; it gets how far what will be at each place has come, hour by hour, and how much of it to show beside the model: tested to 8 hours, let go by 12
HOURS, FAR = 12, 975
SHARE = [[0, 1], [1, 1], [2, .95], [3, .9], [4, .85], [6, .75], [8, .6], [12, 0]]


def ahead(a, b, minutes, seen):
    """a, b: (opacity, shade), b the newest, `minutes` after a -> HOURS fields, pixels of the FAR image, the way back being minus these; then one more, how well the
    satellites see each place in b (0 to 1, some way inside the edge of their view: a place they do not see is blank, not clear)"""
    h = round(FAR * a[0].shape[0] / a[0].shape[1]); a, b = [[cv2.resize(q, (FAR, h), interpolation=cv2.INTER_AREA) for q in p] for p in (a, b)]; A, B = [cv2.resize(q[0] // 2 + q[1] // 2, (FAR // 2, h // 2), interpolation=cv2.INTER_AREA) for q in (a, b)]; D = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    v = (D.calc(A, B, None) - D.calc(B, A, None)) / 2; g = cv2.GaussianBlur(np.maximum(A, B).astype(np.float32), (0, 0), 2)[..., None] + 1; v = cv2.resize(cv2.GaussianBlur(v * g, (0, 0), 6) / cv2.GaussianBlur(g, (0, 0), 6)[..., None], (FAR, h)) * 2 * 10 / minutes
    X, Y = np.meshgrid(np.arange(FAR, dtype=np.float32), np.arange(h, dtype=np.float32)); x, y, o = X.copy(), Y.copy(), []
    for k in range(6 * HOURS):                                # back along the path, 10 minutes a step
        u = cv2.remap(v, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); x -= u[..., 0]; y -= u[..., 1]
        if k % 6 == 5: o.append(np.dstack([X - x, Y - y]))
    s = cv2.GaussianBlur(cv2.erode(cv2.resize(np.float32(seen), (FAR, h), interpolation=cv2.INTER_AREA), np.ones((25, 25), np.uint8), borderType=cv2.BORDER_REPLICATE), (0, 0), 5); return [*o, np.dstack([s, np.zeros_like(s)])]
