"""Cloud forecast for the map (preview): the newest satellite cloud image moved along the cloud motion, to 6 hours.

A hand-over to the HRRR's simulated satellite image after 2 hours, built the same way as the radar's (pipeline/longrange.py), is kept
below behind MODEL_HOURS but is off: on the development dates it scored much worse than the extrapolation alone, and the extrapolation
alone scored better than persistence at every lead to 7 hours (docs/RESEARCH.md section 12). As tested:

  - to 2 hours, the newest satellite cloud image moved along the cloud motion: DIS optical flow between the newest image and the one
    MOTION_MIN minutes before it, on a grid of half the image size, smoothed, then backward trajectory tracing (nowcast.trace_maps);
  - from the first whole hour after 2 hours to the first whole hour at or after 6 hours, the HRRR's simulated GOES infrared image
    (SBT113, 11.2 um brightness temperature) handed over from the extrapolation with the radar's blend settings:
      * the model's cloud amount is the surface temperature minus the simulated brightness temperature (cold tops over warm ground),
        mapped to the observed opacity by matching the two distributions at the model hour nearest t0 (quantile mapping);
      * the model field is moved by the optical-flow offset from the model's "now" to the observed image, times exp(-L / 6 h);
      * extrapolation and model are averaged with weight exp(-L / 3 h) on the extrapolation, and the opacity is given the distribution
        of the member with the larger weight; the shade is averaged with the opacities as weights.
    Outside the HRRR domain the extrapolation is used, with a gradual change at its edge (EDGE).

Writes one packed file per image size, sat/v2/fc/<t0>-<n|r>.bin (fine.pack): the index
    {"v": 1, "t0": time, "list": [{"name", "time", "flow"}...], "frames": {name or "flow/<name>": [offset, length]}}
then the WebP images (encoded as satellite.encode: top half opacity, bottom half shade) and the motion images ("flow/fc": the motion of
the extrapolation, also used for the observed hour; "flow/mNNN": from the frame before to mNNN), RGB PNGs in the encoding of
fine.flow_png at the size of the national image. This is experimental and is scored in docs/RESEARCH.md.
"""
import io, math, datetime as dt
import numpy as np, cv2
from PIL import Image

EXT_LEADS = tuple(range(10, 121, 10)) + tuple(range(150, 361, 30))   # every 10 minutes to 2 hours, then every 30 to 6 hours
MODEL_HOURS = False                            # the hand-over to the HRRR scored worse than the extrapolation (RESEARCH.md section 12)
MOTION_MIN = 20                                # minutes between the two images the motion is measured from
# lengths in cells of the half-size grid of the 2925 px image (about 5 km)
SIG_MOT = 24.0                                 # smoothing of the motion (about 100 km; chosen on the development dates, RESEARCH.md section 12)
SIG_OFF, CAP_OFF = 16.0, 40.0                  # model-to-observation offset: smoothing and cap, as the radar's
EDGE = 15.0                                    # width of the change from model to extrapolation at the HRRR domain edge
TAU, TB = 6.0, 3.0                             # hours: decay of the offset, weight of the extrapolation (the radar's frozen settings)
RADAR_END, LONG_END = 120, 360
SBT, TSK = ':SBT113:top of atmosphere:', ':TMP:surface:'


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def intensity(op, sh):
    """one 8-bit image for optical flow: opacity, brighter for high tops (half size)"""
    v = op.astype(np.float32) * (0.5 + 0.5 * sh.astype(np.float32) / 255)
    h, w = op.shape
    return cv2.resize(np.clip(v, 0, 255).astype(np.uint8), (w // 2, h // 2), interpolation=cv2.INTER_AREA)


def upsample(fl, shape):
    """flow on the half-size grid -> full size, in full-size pixels"""
    return cv2.resize(fl, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR) * 2


def scale(shape):
    """grid cells of this image per cell of the 2925 px image"""
    return shape[1] / 2925


def motion(a, b, minutes):
    """(op, sh) a then (op, sh) b, `minutes` apart -> full-size pixels per 10 minutes"""
    fl = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(intensity(*a), intensity(*b), None)
    fl = cv2.GaussianBlur(fl, (0, 0), SIG_MOT * scale(a[0].shape)) * (10 / minutes)
    return upsample(fl, a[0].shape)


def offset(model, obs):
    """flow from the model's image to the observed one (full-size pixels), smoothed and capped"""
    fl = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(intensity(*model), intensity(*obs), None)
    k = scale(model[0].shape)
    fl = cv2.GaussianBlur(fl, (0, 0), SIG_OFF * k)
    m = np.hypot(fl[..., 0], fl[..., 1])
    fl = fl * np.minimum(1, CAP_OFF * k / np.maximum(m, 1e-6))[..., None]
    return upsample(fl, model[0].shape)


def warp(field, px, py):
    return cv2.remap(field, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def move(field, fl, wgt):
    h, w = field.shape
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return warp(field, gx - fl[..., 0] * wgt, gy - fl[..., 1] * wgt)


def extrapolate(op, sh, flow, leads):
    """{minutes: (op, sh)} (float32, 0 to 255)"""
    from nowcast import trace_maps
    maps = trace_maps(flow, set(leads))
    return {L: (warp(op, *maps[L]), warp(sh, *maps[L])) for L in leads}


def quantile_map(src, dst, mask, n=201):
    """a function mapping values with the distribution of src[mask] to the distribution of dst[mask]"""
    q = np.linspace(0, 1, n)
    sq = np.quantile(src[mask], q); dq = np.quantile(dst[mask], q)
    sq = np.maximum.accumulate(sq + np.arange(n) * 1e-6)
    return lambda x: np.interp(x, sq, dq).astype(np.float32)


def match_values(pattern, values, mask):
    """keep the ranks of `pattern`, take the value distribution of `values` (inside mask)"""
    out = pattern.copy()
    p = pattern[mask]; v = np.sort(values[mask])
    tmp = np.empty_like(p); tmp[np.argsort(p, kind='stable')] = v
    out[mask] = tmp
    return out


class HRRRGrid:
    """bilinear remap coordinates from the HRRR Lambert grid to the Mercator image grid"""
    def __init__(self, XX, YY):
        self.XX, self.YY, self.maps = XX, YY, None

    def remap(self, g):
        if self.maps is None:
            import pyproj
            R = 6378137.0
            lon = np.degrees(self.XX / R); lat = np.degrees(2 * np.arctan(np.exp(self.YY / R)) - np.pi / 2)
            p = pyproj.Proj(g.projparams)
            lats, lons = g.latlons()
            x0, y0 = p(lons[0, 0], lats[0, 0])
            x, y = p(lon, lat)
            self.maps = (((x - x0) / 3000).astype(np.float32), ((y - y0) / 3000).astype(np.float32))
        v = np.ma.filled(g.values.astype(np.float32), np.nan)
        return cv2.remap(v, *self.maps, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan)


def model_fields(run, fh, grid):
    """the HRRR's cloud amount (K: surface temperature minus simulated 11.2 um brightness temperature) and shade (0 to 255)"""
    from longrange import message
    sbt = grid.remap(message(run, fh, SBT)); tsk = grid.remap(message(run, fh, TSK))
    ok = np.isfinite(sbt) & np.isfinite(tsk)
    amount = np.where(ok, tsk - sbt, 0).astype(np.float32)
    shade = np.where(ok, smooth(300.0, 200.0, np.nan_to_num(sbt, nan=300.0)) * 255, 0).astype(np.float32)
    return amount, shade, ok


def feather(ok):
    """1 inside the model domain, 0 outside, a smooth change over EDGE half-size cells inside the edge"""
    e = max(1, int(round(2 * EDGE * scale(ok.shape))))
    v = cv2.erode(ok.astype(np.float32), np.ones((e, e), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    return np.clip(cv2.GaussianBlur(v, (0, 0), e / 2) * 1.0, 0, 1)


def blend(ext, mod, fin, a):
    """the radar's blend for clouds: ext and mod are (op, sh); a is the weight of the extrapolation, fin the model's share (feather)"""
    oe, se = ext; om, sm = mod
    ae = 1 - (1 - a) * fin
    op = ae * oe + (1 - ae) * om
    inside = fin > 0.5
    if inside.any():
        op = np.where(inside, match_values(op, oe if a >= 0.5 else om, inside), op)
    w = ae * oe + (1 - ae) * om
    sh = np.where(w > 1, (ae * oe * se + (1 - ae) * om * sm) / np.maximum(w, 1e-3), ae * se + (1 - ae) * sm)
    return np.clip(op, 0, 255), np.clip(sh, 0, 255)


def forecast(t0, cur, prev, prev_min, grid, run_fhs=None, leads_only=False):
    """cur, prev: (op, sh) float32 on the image grid. Returns ([(name, minutes, (op, sh), flow name)], {flow name: flow})"""
    from longrange import pick_run
    flow = motion(prev, cur, prev_min)
    first = (t0 + dt.timedelta(minutes=RADAR_END)).replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    valid = [first + dt.timedelta(hours=k) for k in range(8) if first + dt.timedelta(hours=k - 1) < t0 + dt.timedelta(minutes=LONG_END)]
    mins = {v: (v - t0).total_seconds() / 60 for v in valid}
    ext = extrapolate(cur[0], cur[1], flow, sorted(set(EXT_LEADS) | {int(round(m / 5) * 5) for m in mins.values()}))
    frames = [(f'e{L}', L, ext[L], 'fc') for L in EXT_LEADS if MODEL_HOURS is False or L <= RADAR_END]
    flows = {'fc': flow}
    if leads_only or not MODEL_HOURS:
        return frames, flows, ext
    now_h = (t0 + dt.timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
    try:
        run, fhs = run_fhs if run_fhs else pick_run(t0, [now_h] + valid)
        if run is None:
            raise RuntimeError('no HRRR run with the fields needed')
        am0, sh0, ok0 = model_fields(run, fhs[now_h], grid)
        qm = quantile_map(am0, cur[0], ok0)
        off = offset((qm(am0), sh0), cur)
        prev_f, prev_m = ext[RADAR_END], RADAR_END
        for v in valid:
            am, sm, ok = model_fields(run, fhs[v], grid)
            L = mins[v]; Lh = L / 60; k = math.exp(-Lh / TAU)
            om = move(np.where(ok, qm(am), 0).astype(np.float32), off, k); smv = move(sm, off, k)
            okm = move(ok.astype(np.float32), off, k) > 0.99
            g = blend(ext[int(round(L / 5) * 5)], (om, smv), feather(okm & ok0), math.exp(-Lh / TB))
            name = f'm{int(round(L))}'
            flows[name] = upsample(cv2.GaussianBlur(cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(
                intensity(*prev_f), intensity(*g), None), (0, 0), SIG_MOT * scale(g[0].shape)) * (10 / (L - prev_m)), g[0].shape)
            frames.append((name, int(round(L)), g, name))
            prev_f, prev_m = g, L
    except Exception as e:
        print('cloud forecast: no model frames:', repr(e)[:200])
    return frames, flows, ext


def flow_png(fl, W):
    """full-size pixels per 10 minutes -> RGB PNG of the size of the national image, in zoom-6 world pixels per 10 minutes
    (fine.flow_png's encoding)"""
    from satellite import bounds, SIZES
    west, east, _, _ = bounds()
    k = 2 ** 6 * 512 * (east - west) / 360 / W
    FLOW_W = SIZES['n']; FLOW_H = int(round(fl.shape[0] * FLOW_W / fl.shape[1]))
    px = cv2.resize(fl[..., 0] * k, (FLOW_W, FLOW_H), interpolation=cv2.INTER_AREA)
    py = cv2.resize(fl[..., 1] * k, (FLOW_W, FLOW_H), interpolation=cv2.INTER_AREA)
    enc = lambda a: np.clip(np.rint(128 + 2 * a), 0, 255).astype(np.uint8)
    b = io.BytesIO()
    Image.fromarray(np.dstack([enc(px), enc(py), np.zeros((FLOW_H, FLOW_W), np.uint8)]), 'RGB').save(b, 'PNG', compress_level=9)
    return b.getvalue()


def packs(t0, frames, flows, sizes, W):
    """{level: file bytes}"""
    import fine
    from satellite import encode
    fl_png = {n: flow_png(f, W) for n, f in flows.items()}
    lst = [{'name': n, 'time': (t0 + dt.timedelta(minutes=m)).strftime('%Y-%m-%dT%H:%M:00Z'), 'flow': fn} for n, m, _, fn in frames]
    out = {}
    for lv, w in sizes.items():
        wr, idx = fine.Writer(), {}
        for n, _, (op, sh), _ in frames:
            idx[n] = wr.add(encode(np.rint(op).astype(np.uint8), np.rint(sh).astype(np.uint8), w)[0])
        for n, b in fl_png.items():
            idx['flow/' + n] = wr.add(b)
        out[lv] = fine.pack({'v': 1, 't0': t0.strftime('%Y-%m-%dT%H:%M:00Z'), 'list': lst, 'frames': idx}, wr.blobs)
    return out
