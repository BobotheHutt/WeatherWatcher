#!/usr/bin/env python3
"""How the clouds move from one satellite image to the next, for the map's clouds (site/clouds.js; research/cloud_motion, docs/HANDOFF.md 2026-12-25): the page moves both neighbors of a moment along it, so that clouds
drift instead of fading out in one place and in at another.

Optical flow at the images' full resolution on the opacity and the shade together, both ways, averaged where there are clouds over 3 cells. pack(): on a grid of 1/8, in steps of 1/16 pixel of the full image from the
earlier image to the later one, east then south; the differences from the cell before (the first of a row: from the row above), low bytes then high bytes, zlib."""
import zlib
import numpy as np, cv2

STEP, SCALE, SMOOTH = 8, 16, 3


def grid(w, h): return w // STEP, h // STEP


def motion(a, b):
    """pixels from a to b at every pixel; a and b: (opacity, shade), uint8"""
    A, B = [q[0] // 2 + q[1] // 2 for q in (a, b)]; D = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); v = (D.calc(A, B, None) - D.calc(B, A, None)) / 2
    g = cv2.GaussianBlur(np.maximum(A, B).astype(np.float32), (0, 0), 2)[..., None] + 1; return cv2.GaussianBlur(v * g, (0, 0), SMOOTH) / cv2.GaussianBlur(g, (0, 0), SMOOTH)[..., None]


def pack(v):
    b = np.rint(cv2.resize(v, grid(v.shape[1], v.shape[0]), interpolation=cv2.INTER_AREA) * SCALE).astype(np.int32); x = np.diff(b, axis=1, prepend=0); x[:, 0] = np.diff(b[:, 0], axis=0, prepend=0); x = np.moveaxis(x, 2, 0).astype('<i2').tobytes(); return zlib.compress(x[::2] + x[1::2], 9)
