"""The map after 2 hours as one finished field (docs/RESEARCH.md section 51; the owner, 2026-12-22: "see the data, determine what to show and
show it in one layer").

Until 2026-12-22 the page put the picture together from two sets of images: the blend's reflectivity (pipeline/longrange.py) and our estimate
of precipitation handed over to the HRRR's own precipitation categories (pipeline/present.py). After 2 hours the two had different times and
positions, and what was drawn was neither tested nor what the hours' chances read. Here each frame is decided once, on the map's 4.4 km grid:

  P        the chance that precipitation falls at that moment, a logistic fit on station reports (pipeline/field.json; research/onefield/)
           whose weights change smoothly with the lead. Inputs at the cell and the largest within 2, 6 and 12 cells: our estimate and the
           radar at 2 hours carried on along the radar's motion; the HRRR's reflectivity and its precipitation categories, both moved by the
           position correction of RESEARCH 4 and, between whole hours, along the HRRR's own motion. And the NBM's 1-hour chance. Snow has
           its own weights (by the share of snow), and toward snow P is joined with the chance that snow is falling (snow_mix; the hourly NBM
           file's snow.bin, RESEARCH 53), so snow and rain are drawn on one scale. A run without that file draws snow from solid_snow, as before
           2026-12-23: P alone is too low there.
  solid    how solid the cell is drawn: 0 below solid[0], full color from solid[1], in proportion between. From 2 hours to hand_end minutes it
           passes linearly from the picture at 2 hours (our estimate, drawn or not) to this. Outside the HRRR's area the radar side alone fades
           out by fade_end minutes.
  dBZ      the intensity for the color: the radar carried on and the HRRR, each where it shows precipitation, weighted as the blend
           (exp(-lead / 3 h) on the radar side, from 1 at 2 hours)
  type     the share of snow and the icing call of the estimate's frames at 2 hours and at whole hours (pipeline/present.py), blended in time

Files, next to the long frames (radar/v3/<issue>/): field/{regional,national}/q<minutes>.png and flow/q<minutes>.png (the motion that carries
the frames before and after to each other, measured on the frames as drawn: drawn_motion). Red: 0 no coverage, else 1 + dBZ. Green: 0 to 100 the share of snow in
percent; 128 and up, freezing rain or ice pellets, 128 + 127 x the call (its threshold at 0.5). Blue: how solid, 0 to 255.
meta.long.field = {base, frames, last radar minute}. Without it (an input missing) the page draws the two older sets as before."""
import os, json, math, time, datetime as dt
import concurrent.futures as cf
import numpy as np, cv2
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
START = 120                                    # minutes: the radar part's end; the field's frames come after it
RADII = (0, 2, 6, 12)


def config():
    return json.load(open(os.path.join(HERE, 'field.json')))


def frame_minutes(end):
    """every 10 minutes to 3 hours, then every 15, and the end"""
    m = list(range(130, 181, 10)) + list(range(195, int(end) - 7, 15))
    return [x for x in m if x < end - 7] + [int(round(end))]


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def logit(p):
    p = np.clip(p, 0.005, 0.995)
    return np.log(p / (1 - p))


def season(C, P, snow, t0):
    """P with the time of year: the fit says too little in summer (its chances added up to 0.8 of the rain area) and a little too much in winter at the higher chances. s is -1 in late
    January and 1 in late July; rain only, since snow has its own correction (docs/HANDOFF.md, summer storms, 2026-12-23)"""
    k = C.get('season')
    if not k: return P
    s = -math.cos(2 * math.pi * (t0.timetuple().tm_yday - 20) / 365.25); p = np.clip(P, 0.004, 0.996); l = np.log(p / (1 - p))
    return (1 - snow) / (1 + np.exp(-(k['l'] * l + k['s'] * s + k['sl'] * s * l + k['one']))) + snow * P


def chance(C, T, f, nbm, snow):
    """the chance of precipitation at minute T. f: the 14 inputs in the order of inputs(); C: field.json"""
    u = (min(T, C['last_lead']) - START) / 180.0
    c = np.asarray(C['coef'], np.float64).reshape(3, -1); k = c[0] + c[1] * u + c[2] * u * u
    g = list(f) + [logit(nbm), 1.0]; n = len(g)
    z = C['intercept'] + sum((k[i] + k[i + n] * snow) * x for i, x in enumerate(g))
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def snow_mix(C, P, fall, snow):
    """toward snow, the chance joined with the chance that snow is falling (RESEARCH 53): the weighted mean of their logits"""
    w = C['snow_mix']
    return (1 - snow) * P + snow / (1 + np.exp(-(w * logit(P) + (1 - w) * logit(fall))))


def solidity(C, P, snow):
    (a, b), (c, d) = C['solid'], C['solid_snow']
    a, b = a + (c - a) * snow, b + (d - b) * snow
    return np.clip((P - a) / (b - a), 0, 1)


class Inputs:
    """one run's fields on the map's grid. reg120, pre120: the frames at 2 hours (codes); types: {minutes: (snow, ice) shares}; fc: the radar's
    motion (cells of this grid per 10 minutes); hours: minutes of the HRRR hours; F: their reflectivity codes, A: 1 + percent of any precipitation
    (0 outside); nbm: percent per hour (255 missing), ends: the hours' ends in minutes"""

    def __init__(self, reg120, pre120, types, fc, hours, F, A, nbm, ends, fall=None):
        self.H, self.W = reg120.shape
        self.reg, self.pre, self.types, self.fc = reg120.astype(np.float32), pre120.astype(np.float32), types, fc.astype(np.float32)
        self.hours, self.F, self.A, self.nbm, self.ends = [float(h) for h in hours], F, A, nbm, np.asarray(ends, float)
        self.gx, self.gy = np.meshgrid(np.arange(self.W, dtype=np.float32), np.arange(self.H, dtype=np.float32))
        self.fall = fall                       # percent per hour, the chance that snow is falling; None: the hourly file has none
        self._mf, self._px = {}, {START: (self.gx.copy(), self.gy.copy())}

    def at(self, a, v, o):
        return cv2.remap(a.astype(np.float32), self.gx + np.float32(o) * v[..., 0], self.gy + np.float32(o) * v[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def trace(self, T):                        # where the radar at 2 hours is read for minute T (steps of 5 minutes along the radar's motion)
        if T not in self._px:
            x, y = self.trace(T - 5)
            u = cv2.remap(self.fc[..., 0], x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            v = cv2.remap(self.fc[..., 1], x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            self._px[T] = (x - 0.5 * u, y - 0.5 * v)
        return self._px[T]

    def pair(self, T):
        i = max(0, min(len(self.hours) - 2, int(np.searchsorted(self.hours, T, side='right')) - 1))
        return i, (T - self.hours[i]) / (self.hours[i + 1] - self.hours[i])

    def mflow(self, i):                        # the HRRR's motion between its hours i and i + 1, cells per 10 minutes
        if i not in self._mf:
            g = lambda z: cv2.resize(np.clip(np.maximum(z.astype(np.float32) - 1, 0) * 4, 0, 255).astype(np.uint8), (self.W // 2, self.H // 2), interpolation=cv2.INTER_AREA)
            f = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(g(self.F[i]), g(self.F[i + 1]), None)
            self._mf[i] = cv2.resize(cv2.GaussianBlur(f, (0, 0), 5) * 2, (self.W, self.H)) * np.float32(10 / (self.hours[i + 1] - self.hours[i]))
        return self._mf[i]

    def model(self, X, T):                     # an hourly HRRR field at minute T: both hours moved along its motion -> (value, covered)
        i, a = self.pair(T); v = self.mflow(i)
        za, zb = self.at(X[i], v, (self.hours[i] - T) / 10), self.at(X[i + 1], v, (self.hours[i + 1] - T) / 10)
        return np.maximum((1 - a) * za + a * zb - 1, 0), (za > 0.5) & (zb > 0.5)

    def nbm_at(self, T, X=None):               # the NBM 1-hour chance (0 to 1), or X's, moved between the middles of its hours
        X = self.nbm if X is None else X; mid = self.ends - 30
        k = max(0, min(len(mid) - 2, int(np.searchsorted(mid, T, side='right')) - 1)); a = float(np.clip((T - mid[k]) / 60, 0, 1)); v = self.mflow(self.pair(T)[0])
        fa, fb = (np.where(X[j] == 255, 0, X[j]) for j in (k, k + 1))
        return ((1 - a) * self.at(fa, v, (mid[k] - T) / 10) + a * self.at(fb, v, (mid[k + 1] - T) / 10)) / 100

    def type_at(self, T):
        P = sorted(self.types); i = max(0, min(len(P) - 2, int(np.searchsorted(P, T, side='right')) - 1))
        a = float(np.clip((T - P[i]) / (P[i + 1] - P[i]), 0, 1))
        return tuple((1 - a) * self.types[P[i]][q] + a * self.types[P[i + 1]][q] for q in (0, 1))


def one(I, C, T):
    """the finished field at minute T -> (no coverage False, dBZ, share of snow, icing, solid), the motion that carries it, and the chance P it is
    drawn from (NaN where it has none: outside the HRRR's area or the radar's)"""
    x, y = I.trace(int(round(T / 5) * 5))
    g = lambda a: cv2.remap(a, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    pr, rr = g(I.pre), g(I.reg)
    V, dR, cR = np.maximum(pr - 1, 0) / 20, np.maximum(rr - 1, 0), pr > 0.5
    dF, cF = I.model(I.F, T); A = I.model(I.A, T)[0] / 100
    near = lambda a, radii: [cv2.dilate(a.astype(np.float32), np.ones((2 * r + 1, 2 * r + 1), np.uint8)) if r else a.astype(np.float32) for r in radii]
    snow, ice = I.type_at(T)
    f = near(V, RADII) + near(dF / 10, RADII) + near(A, RADII) + [dR / 10, near(dR / 10, (6,))[0]]
    P = season(C, chance(C, T, f, I.nbm_at(T), snow), snow, I.t0); s_ = snow
    if I.fall is not None:                       # snow is then drawn on rain's scale; without it, on its own (solid_snow)
        P = snow_mix(C, P, I.nbm_at(T, I.fall), snow); s_ = 0.0
    ours = smooth(0.45, 0.55, V)
    w = float(np.clip((C['hand_end'] - T) / (C['hand_end'] - START), 0, 1)); fade = float(np.clip((C['fade_end'] - T) / (C['fade_end'] - START), 0, 1))
    solid = np.where(cF, w * ours + (1 - w) * solidity(C, P, s_), ours * fade) * cR
    a = math.exp(-(T - START) / 180.0)
    qr, qf = a * np.maximum(ours, 0.02) * (dR >= 5), (1 - a) * (dF >= 5) * cF
    d = np.where(qr + qf > 0, (qr * dR + qf * dF) / np.maximum(qr + qf, 1e-6), 0)
    v = a * I.fc + (1 - a) * I.mflow(I.pair(T)[0])
    return cR, d, snow, ice, solid, v, np.where(cR & cF, P, np.nan).astype(np.float32)


def drawn_motion(mins, Z, V, sm=8):
    """the motion of the map as it is drawn (RESEARCH 58). V, the motion of the radar carried on and of the HRRR in the shares they are drawn with, leaves out that a storm the two have in different places
    slides from the one to the other as the shares change; so between every two frames what V misses is measured on the frames themselves (Z: dBZ x how solid) and added, spread to what is around the storms.
    Cells per 10 minutes, a field a frame: the mean of the steps before and after it"""
    H, W = Z[0].shape; y, x = np.mgrid[:H, :W].astype(np.float32); g = lambda a, s: cv2.GaussianBlur(a, (0, 0), s); half = lambda a: cv2.resize(np.clip(g(a, 1.5) * 4, 0, 255).astype(np.uint8), (W // 2, H // 2), interpolation=cv2.INTER_AREA)

    def step(i):
        n = (mins[i + 1] - mins[i]) / 10; v = (V[i] + V[i + 1]) / 2; k = np.float32(n / 2); F = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)      # both moved to the time between them: what is left is what V misses
        a, b = [half(cv2.remap(Z[j], x + s * k * v[..., 0], y + s * k * v[..., 1], cv2.INTER_LINEAR)) for j, s in ((i, -1), (i + 1, 1))]; r = (F.calc(a, b, None) - F.calc(b, a, None)).astype(np.float32)      # of half the size, both ways: pixels here
        w = g(np.maximum(a, b).astype(np.float32), 2); r = cv2.resize(g(r * w[..., None], sm) / (g(w, sm)[..., None] + 1), (W, H)); return v + r / np.float32(n)

    with cf.ThreadPoolExecutor(4) as ex: S = list(ex.map(step, range(len(Z) - 1)))
    return [S[0]] + [(a + b) / 2 for a, b in zip(S, S[1:])] + [S[-1]]


def encode(cov, d, snow, ice, solid):
    """-> uint8 RGB (above); a drawn cell has at least the lightest color (10 dBZ)"""
    r = np.where(solid > 0.02, np.maximum(np.floor(np.clip(d, 0, 95) / 5) * 5, 10), 0) + 1
    g = np.where(ice >= 0.3, 128 + np.rint(np.clip(ice, 0, 1) * 127 / 8) * 8, np.rint(np.clip(snow, 0, 1) * 10) * 10)
    b = np.rint(np.clip(solid, 0, 1) * 32) * 255 / 32
    on = solid > 0.02                            # the type and how solid only where something is drawn (the page weights the type by how solid)
    out = np.dstack([r, np.where(on, np.minimum(g, 255), 0), np.where(on, b, 0)]); out[~cov] = 0
    return np.rint(out).astype(np.uint8)


def national(cov, d, snow, ice, solid):
    """the same on 4 x 4 cells: the mean of solid, the strongest drawn intensity, the mean type of the drawn cells"""
    H, W = cov.shape[0] // 4, cov.shape[1] // 4
    blk = lambda x: x[:H * 4, :W * 4].reshape(H, 4, W, 4)
    s = blk(np.where(cov, solid, 0)); n = np.maximum(s.sum((1, 3)), 1e-6)
    return blk(cov).any((1, 3)), (blk(d) * (s > 0.02)).max((1, 3)), (blk(snow) * s).sum((1, 3)) / n, (blk(ice) * s).sum((1, 3)) / n, s.mean((1, 3))


def read(p, mode):
    return np.asarray(Image.open(p).convert(mode))


def flow_scale(b, W, H):                       # cells of this grid per world pixel of the motion images (fine.flow_png)
    my = lambda la: (1 - math.log(math.tan(math.pi / 4 + math.radians(la) / 2)) / math.pi) / 2
    return W / (32768 * (b['east'] - b['west']) / 360), H / (32768 * (my(b['south']) - my(b['north'])))


def load(long_dir, long_meta, precip, bounds, hours, F, A, nbm, ends, fall=None):
    """the inputs from the run's own files, as the page would read them"""
    root, pb = os.path.join(long_dir, long_meta['base']), os.path.join(long_dir, precip['base'], 'regional')
    reg = read(os.path.join(root, 'regional', 'f120.png'), 'L'); H, W = reg.shape; types, pre = {}, None
    for n in precip['frames']:
        if n == 'f120' or n[0] == 'm':
            a = read(os.path.join(pb, n + '.png'), 'RGB'); types[int(n[1:])] = (a[..., 1].astype(np.float32) / 255, a[..., 2].astype(np.float32) / 255)
            if n == 'f120':
                pre = a[..., 0]
    fl = cv2.resize(read(os.path.join(root, 'flow', 'fc.png'), 'RGB')[..., :2].astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    sx, sy = flow_scale(bounds, W, H)
    return Inputs(reg, pre, types, np.dstack([(fl[..., 0] - 128) * 0.5 * sx, (fl[..., 1] - 128) * 0.5 * sy]), hours, F, A, nbm, ends, fall), (sx, sy)


def build(long_dir, t0, long_meta, precip, bounds, model, nbm):
    """write the field's frames -> the entry meta.long.field. model: {'minutes', 'F', 'A'} from longrange.build; nbm: (meta, planes) of
    transition.nbm_chance. The chance P of every frame is kept in field/chance.npz (not uploaded): the hours' chances are made from it
    (pipeline/soon.py). Raises when an input is missing (the page then draws the older sets)"""
    t1 = time.time(); C = config()
    if not model or len(model.get('F', [])) < 3 or nbm is None or precip.get('method') != 'learned':
        raise RuntimeError('an input is missing')
    if len([n for n in precip['frames'] if n[0] == 'm']) < 1:
        raise RuntimeError('no types at the model hours')
    ends = np.array([(dt.datetime.fromisoformat(e.rstrip('Z')) - t0).total_seconds() / 60 for e in nbm[0]['hour_ends']])
    end = model['minutes'][-1]
    if ends[0] - 30 > 130 or ends[-1] - 30 < end - 30:
        raise RuntimeError('the NBM chances do not reach the frames')
    S = nbm[0].get('snow_planes')                # (chance that snow is falling, share of snow); the NBM's chance where there is none (too warm)
    fall = None if S is None else np.where((S[0] > 0) | (S[1] > 0), S[0], nbm[1])
    I, (sx, sy) = load(long_dir, long_meta, precip, bounds, model['minutes'], model['F'], model['A'], nbm[1], ends, fall); I.t0 = t0
    mins = frame_minutes(end); root = os.path.join(long_dir, long_meta['base'])
    for T in range(START + 5, int(round(mins[-1] / 5) * 5) + 1, 5):          # in order, before the threads
        I.trace(T)
    for i in range(len(I.hours) - 1):
        I.mflow(i)
    for d in ('field/regional', 'field/national'):
        os.makedirs(os.path.join(root, d), exist_ok=True)

    with cf.ThreadPoolExecutor(4) as ex:
        X = list(ex.map(lambda T: one(I, C, T), mins))
    M = drawn_motion(mins, [x[1] * x[4] for x in X], [x[5] for x in X])

    def job(k):
        T, v = mins[k], M[k]; *f, _, P = X[k]
        nm = f'q{T}'
        Image.fromarray(encode(*f), 'RGB').save(os.path.join(root, 'field', 'regional', nm + '.png'), compress_level=6)
        Image.fromarray(encode(*national(*f)), 'RGB').save(os.path.join(root, 'field', 'national', nm + '.png'), compress_level=6)
        half = lambda a: np.clip(np.rint(128 + 2 * cv2.resize(a, (I.W // 2, I.H // 2), interpolation=cv2.INTER_AREA)), 0, 255).astype(np.uint8)
        a, b = half(v[..., 0] / sx), half(v[..., 1] / sy)
        Image.fromarray(np.dstack([a, b, np.zeros_like(a)]), 'RGB').save(os.path.join(root, 'flow', nm + '.png'), compress_level=6)
        return {'name': nm, 'minutes': T, 'kind': 'model', 'one': 1, 'flow': nm, 'time': (t0 + dt.timedelta(minutes=T)).isoformat() + 'Z'}, P.astype(np.float16)
    with cf.ThreadPoolExecutor(4) as ex:
        done = list(ex.map(job, range(len(mins))))
    frames = [x[0] for x in done]; np.savez(os.path.join(root, 'field', 'chance.npz'), minutes=mins, chance=np.stack([x[1] for x in done]))
    print(f'field: {len(frames)} frames to {mins[-1]} minutes in {time.time() - t1:.1f} s')
    return {'base': long_meta['base'] + 'field/', 'frames': frames, 'fit': C['name'], 'snow': fall is not None,
            'encoding': 'red: 0 no coverage, else 1 + dBZ. green: 0 to 100 share of snow in percent, 128 and up freezing rain or ice pellets. blue: how solid it is drawn, 0 to 255'}
