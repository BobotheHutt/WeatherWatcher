#!/usr/bin/env python3
"""One radar run as one moving picture (a prototype; docs/HANDOFF.md, 2026-12-24): nothing is a film, so nothing has to be opened while it plays.

    python pack.py OUT_DIR          reads the newest run as pipeline/radarvideo.py does and draws its keys with that code (so the picture is today's), then keeps only:

soft.bin    at the times of `t` (every 6 minutes of the past hour, then KEPT): the reflectivity and how solid it is drawn at 1/4 of the 1 km grid, snow, ice and hail at 1/16;
            the height of the storms (MRMS 18 dBZ echo top) at the past times; the motion, and how far everything has come since the newest scan. All of it is needed before the loop plays
sharp.bin   the 1 km reflectivity of the past hour and now, only the blocks of 64 with echo (each with 8 cells of its neighbors around it), the newest first. It sharpens the picture as it comes
index.json  where each part lies, the times, how much of the newest scan's fine detail belongs at each time (`g`), how many lightning flashes flash.bin holds (GOES GLM, the past hour)

A moment t between two times: both moved along the motion to t and blended; after now, plus g x the newest scan's own detail (what it has beyond its soft picture) carried along its whole path."""
import sys, os, json, io, re, gzip, time, zlib, datetime as dt, multiprocessing as mp, concurrent.futures as cf
import numpy as np, cv2
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline'))
import radarvideo as V, growth
W1, H1, LW, LH, YW, YH, MW, MH = V.W1, V.H1, 1592, 1040, 398, 260, 110, 72
MRMS, GLM = 'https://noaa-mrms-pds.s3.amazonaws.com/', ['https://noaa-goes19.s3.amazonaws.com/', 'https://noaa-goes18.s3.amazonaws.com/']
code = lambda z: np.rint((np.clip(z, 10, 75) - 10) / 65 * 255).astype(np.uint8)
webp = lambda a, q: cv2.imencode('.webp', a, [cv2.IMWRITE_WEBP_QUALITY, q])[1].tobytes()


def key(t):
    """the key today's radar shows at minute t: 1 km reflectivity (uint8 code), how solid, (snow, ice, hail)"""
    cv2.setNumThreads(1); K, _ = V.RUN.key(t); U = np.zeros((H1, W1), np.uint8)
    for c, x in enumerate(V.AX):
        for r, y in enumerate(V.AY): U[y:y + 1664, x:x + 2048] = K[f'a{c}{r}'][:min(1664, H1 - y), :min(2048, W1 - x)]
    N = K['n'].astype(np.float32); u = lambda a: np.clip((a - 16) / 219, 0, 1)
    return t, code(u(U.astype(np.float32)) * 75), np.rint(u(N[1152:2294, :1750]) * 255).astype(np.uint8), [np.rint(u(N[a:a + 571, 1760:2635]) * 255).astype(np.uint8) for a in (0, 576, 1152)]


def tops(t0, T):
    """the height of the storms (km x 12) at the past times"""
    import pygrib; p = 'EchoTop_18_00.50'; L = [k for d in {t0.date(), (t0 - dt.timedelta(hours=1, minutes=5)).date()} for k in re.findall(r'<Key>([^<]+)</Key>', V.http(f'{MRMS}?list-type=2&prefix=CONUS/{p}/{d:%Y%m%d}/').decode())]
    when = lambda k: (dt.datetime.strptime(re.search(r'_(\d{8}-\d{6})', k)[1], '%Y%m%d-%H%M%S') - t0).total_seconds() / 60
    x = (np.arange(LW) + .5) * W1 / LW + V.X0; y = (np.arange(LH) + .5) * H1 / LH + V.Y0; lon = x / V.WORLD * 360 - 180; lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * y / V.WORLD)))); mx, my = np.meshgrid(((lon + 130) * 100 - .5).astype(np.float32), ((55 - lat) * 100 - .5).astype(np.float32)); o = []
    for t in T:
        k = min(L, key=lambda k: abs(when(k) - t)); a = np.clip(np.asarray(pygrib.fromstring(gzip.decompress(V.http(MRMS + k))).values, np.float32), 0, 21); o.append(np.rint(cv2.remap(cv2.GaussianBlur(a, (0, 0), 1.5), mx, my, cv2.INTER_LINEAR) * 12).astype(np.uint8))
    return o


def busiest(z):                                               # the 1000 x 800 km with the most strong echo, for the check at 1 km
    a = cv2.boxFilter((z > 118).astype(np.float32)[::20, ::20], -1, (50, 40), normalize=False, borderType=cv2.BORDER_CONSTANT)[20:-20, 25:-25]; y, x = np.unravel_index(a.argmax(), a.shape); return [int(x * 20), int(y * 20)]


def lightning(t0):
    import h5py; J = []
    for b in GLM:
        for h in {(t0 - dt.timedelta(minutes=m)).strftime('%Y/%j/%H') for m in (0, 30, 60)}:
            for k in re.findall(r'<Key>([^<]+)', V.http(f'{b}?list-type=2&prefix=GLM-L2-LCFA/{h}/').decode()):
                m = (dt.datetime.strptime(re.search(r'_s(\d{13})', k)[1], '%Y%j%H%M%S') - t0).total_seconds() / 60
                if -60 <= m <= 0: J.append((m, b + k, '19' in b))
    def one(j):
        f = h5py.File(io.BytesIO(V.http(j[1]))); la, lo = f['flash_lat'][:], f['flash_lon'][:]; n = len(la)
        return [(round(j[0] + i / max(n, 1) / 3, 2), round(float((V.gx(b) - V.X0) / W1), 5), round(float((V.gy(a) - V.Y0) / H1), 5)) for i, (a, b) in enumerate(zip(la, lo)) if 20 < a < 55 and ((b >= -103) == j[2])]      # each satellite its own half
    with cf.ThreadPoolExecutor(12) as ex: L = sorted(x for r in ex.map(one, J) for x in r)
    return [x for x in L if 0 <= x[1] <= 1 and 0 <= x[2] <= 1]


def up(a): return cv2.resize(a.astype(np.float32), (W1, H1), interpolation=cv2.INTER_CUBIC)


def curve(a):
    """values made so that the graphics chip's smooth reading (a cubic B-spline, four reads) passes through the real ones instead of blurring them"""
    from scipy.ndimage import spline_filter; return np.clip(np.rint(spline_filter(a.astype(np.float32), 3, mode='nearest')), 0, 255).astype(np.uint8)


def wet(O):
    """where anything is drawn near a time, by 32 km (and 64 km around it, for the motion between times): elsewhere the page draws nothing and reads nothing"""
    m = [cv2.dilate(cv2.dilate((a > 1).astype(np.uint8), np.ones((8, 8), np.uint8), anchor=(0, 0))[::8, ::8], np.ones((5, 5), np.uint8)) * 255 for a in O]; return np.stack(m)


def blocks(a):
    """the blocks of 64 with echo, side by side with 8 cells around each, so that a tile is 5 x 5 of the compression's own blocks and what it smears over a tile's edge is never read -> (atlas, table: column + 1 and row of each block, 0 none)"""
    h, w = -(-H1 // 64), -(-W1 // 64); p = np.pad(a, ((8, h * 64 - H1 + 8), (8, w * 64 - W1 + 8)), mode='edge'); m = cv2.dilate(p, np.ones((80, 80), np.uint8), anchor=(0, 0))[:h * 64:64, :w * 64:64][:h, :w] > code(np.float32(12)); Y, X = np.nonzero(m)
    A = np.zeros((max(1, -(-len(Y) // 51)) * 80, 4080), np.uint8); P = np.zeros((h, w, 2), np.uint8)
    for i, (y, x) in enumerate(zip(Y, X)): r, c = divmod(i, 51); A[r * 80:r * 80 + 80, c * 80:c * 80 + 80] = p[y * 64:y * 64 + 80, x * 64:x * 64 + 80]; P[y, x] = c + 1, r
    return A, P


KEPT = (6, 12, 21, 30, 45, 60, 75, 90, 102, 111, 120, 132, 150, 165, 180, 204, 228, 252, 279, 309, 339, 369)      # closer where the picture itself changes: how solid it is drawn just after now, the passing into the later field near 2 hours
LEV = np.arange(10, 75.01, .25); NODES = np.arange(10, 75.01, 2.5)


def curves(T, n0, K, L, O, g, D, MO):
    """what to add to each strength so that as much area is at each strength as today's radar has: blending two pictures flattens the cores (the 40 dBZ area was 0.73 to 0.90 of today's). At every kept
    time and halfway between two, for the 1 km picture and the 4 km one; the area at each strength halfway is taken as the mean of its neighbors', so no further key is drawn. From 28 dBZ, none below 18"""
    Y, X = np.mgrid[1:H1:3, 1:W1:3].astype(np.float32); at = lambda a, x, y: cv2.remap(a, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32); lo = lambda a, x, y: cv2.remap(a.astype(np.float32), (x + .5) * LW / W1 - .5, (y + .5) * LH / H1 - .5, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    grid = lambda m, k=1: cv2.remap(np.float32(m), (X + .5) * 219 / W1 - .5, (Y + .5) * 143 / H1 - .5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); near = lambda q, t: q[min(q, key=lambda u: abs(u - t))]
    above = lambda z, on: np.histogram((z[on] * 65 / 255 + 10), np.append(LEV, 200))[0][::-1].cumsum()[::-1].astype(float); have = {t: [above(at(K[t][0], X, Y), lo(O[t], X, Y) > 128), above(lo(L[t], X, Y), lo(O[t], X, Y) > 128)] for t in T}
    def one(c):
        i, h = divmod(c, 2); j = min(i + 1, len(T) - 1); f = h / 2; t = T[i] * (1 - f) + T[j] * f; v = grid(near(MO, t)); A, B = [(X + v[..., 0] * (u - t), Y + v[..., 1] * (u - t)) for u in (T[i], T[j])]; on = (1 - f) * lo(O[T[i]], *A) + f * lo(O[T[j]], *B) > 128
        soft = (1 - f) * lo(L[T[i]], *A) + f * lo(L[T[j]], *B); fine = soft
        if t <= 0: fine = (1 - f) * at(K[T[i]][0], *A) + f * at(K[T[j]][0], *B)
        else: d = grid(near(D, t)); fine = soft + ((1 - f) * g[i] + f * g[j]) * (at(K[0][0], X - d[..., 0], Y - d[..., 1]) - lo(L[0], X - d[..., 0], Y - d[..., 1]))
        o = []
        for q, z in enumerate((fine, soft)):
            n, want = above(z, on), (1 - f) * have[T[i]][q] + f * have[T[j]][q]; e = np.arange(len(LEV)) * 1e-6; u = np.interp(-n, e - want, LEV); w = LEV + V.ss(LEV, 18, 28) * np.clip(u - LEV, -8, 8) * (want > 20); w = np.maximum.accumulate(w); o.append(np.round(np.interp(NODES, LEV, w - LEV), 2).tolist())
        return o
    with cf.ThreadPoolExecutor(4) as ex: R = list(ex.map(one, range(2 * len(T) - 1)))
    return [r[q] for q in (0, 1) for r in R]


def main(out):
    t1 = time.time(); os.makedirs(out, exist_ok=True); cv2.setNumThreads(1); V.DATA = os.environ.get('WW_FIELD_DATA', V.DATA); mf = json.loads(V.http(V.DATA + 'manifest/latest.json')); p = mf['parts']['radar']; m = json.loads(V.http(V.DATA + p['meta'])); t0 = dt.datetime.fromisoformat(m['issued'][:19])
    bg = cf.ThreadPoolExecutor(3); G = bg.submit(growth.Growth, t0); R = V.Run(V.DATA, p['base'], m); V.RUN = R; R.scan()
    try: R.growing(G.result(timeout=45))
    except Exception as e: R.G = None; print('no growth:', e)
    end = R.TT[-1]; past = list(range(-60, 1, 6)); T = past + [t for t in KEPT if t < end - 9] + [end]; n0 = len(past) - 1
    check = [t for t in (-57, -33, -3, 9, 24, 54, 84, 114, 126, 141, 159, 192, 216, 264, 324) if t < end]; E, F = bg.submit(tops, t0, past), bg.submit(lightning, t0)
    with mp.get_context('fork').Pool(3) as pool: K = {k[0]: k[1:] for k in pool.imap_unordered(key, T + check)}
    print(f'{m["issued"]}: {len(T)} times kept of {len(R.TT)}; keys drawn at {time.time() - t1:.0f} s')
    down = lambda a, w=LW, h=LH: cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA); L = {t: down(K[t][0]) for t in T}; O = {t: down(K[t][1]) for t in T}; Y = {t: np.vstack([down(a, YW, YH) for a in K[t][2]]) for t in T}
    D = {0: np.zeros((143, 219, 2), np.float32), **{t: R.moved(t) for t in range(3, end + 1, 3)}}; gx, gy = np.meshgrid(np.arange(W1, dtype=np.float32), np.arange(H1, dtype=np.float32))
    det = K[0][0].astype(np.float32) - up(L[0]); g = [1.] * (n0 + 1)
    def carried(t): d = cv2.resize(D[t], (W1, H1), interpolation=cv2.INTER_LINEAR); return cv2.remap(det, gx - d[..., 0], gy - d[..., 1], cv2.INTER_LINEAR)
    for t in T[n0 + 1:]: r = K[t][0].astype(np.float32) - up(L[t]); c = carried(t); k = K[t][1] > 100; k = cv2.resize(k.astype(np.uint8), (W1, H1), interpolation=cv2.INTER_NEAREST) > 0; g.append(round(float(np.clip((r * c)[k].sum() / max((c * c)[k].sum(), 1), 0, 1.5)), 3))
    C = curves(T, n0, K, L, O, g, D, R.MO); nc = len(C) // 2
    # ---- as the page will draw it, against today's keys at moments that were not kept
    def make(t):
        i = max(j for j in range(len(T) - 1) if T[j] <= t); a, b = T[i], T[i + 1]; f = (t - a) / (b - a); v = cv2.resize(R.MO[t], (W1, H1), interpolation=cv2.INTER_LINEAR); mv = lambda q, u: cv2.remap(q, gx + v[..., 0] * (u - t), gy + v[..., 1] * (u - t), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); src = (lambda u: K[u][0].astype(np.float32)) if t < 0 else (lambda u: up(L[u])); z = (1 - f) * mv(src(a), a) + f * mv(src(b), b)
        if t > 0: z = z + ((1 - f) * g[i] + f * g[i + 1]) * carried(t)
        c = 2 * (i + f); j = int(min(c, nc - 2)); off = (1 - c + j) * np.array(C[j]) + (c - j) * np.array(C[j + 1]); z = z + np.interp(z * 65 / 255 + 10, NODES, off).astype(np.float32) * 255 / 65
        return z, (1 - f) * mv(up(O[a]), a) + f * mv(up(O[b]), b)
    edge = lambda a, k: float(np.hypot(cv2.Sobel(a, cv2.CV_32F, 1, 0), cv2.Sobel(a, cv2.CV_32F, 0, 1))[k].mean())
    print('minute: mean difference dBZ, share off by over 5 dBZ, wet or dry differs (of the wet area), sharpness against today, 40 dBZ area against today')
    for t in check: z, s = make(t); q = K[t][0].astype(np.float32); o = up(K[t][1]); k = np.maximum(s, o) > 76; e = np.abs(z - q)[k] * 65 / 255; st = lambda a, b: ((a >= 118) & (b > 128)).sum(); print(f'  {t:4d}: {e.mean():.2f}  {(e > 5).mean():.3f}  {(((s > 128) != (o > 128))[k]).mean():.3f}  {edge(z, k) / edge(q, k):.2f}  {st(z, s) / max(st(q, o), 1):.2f}')
    print('detail kept', g)
    # ---- the files
    ix = {'issued': m['issued'], 't': T, 'n0': n0, 'g': g, 'size': [W1, H1], 'low': [LW, LH], 'types': [YW, YH], 'motion': [MW, MH], 'coords': [-130, 55, -60, 20], 'curve': C, 'flashes': len(F.result()), 'soft': {}, 'sharp': {}}
    def put(name, parts):
        o = 0
        with open(os.path.join(out, name + '.bin'), 'wb') as f:
            for k, b in parts: f.write(b); ix[name][k] = [o, len(b)]; o += len(b)
        return o
    sm = lambda a: cv2.resize(a, (MW, MH), interpolation=cv2.INTER_AREA); mt = list(range(-60, end + 1, 12)); dtm = list(range(0, end + 1, 12)); q16 = lambda a, s: np.clip(np.rint(a * s), -32767, 32767).astype('<i2'); mo = np.stack([q16(sm(R.MO[t]), 256) for t in mt]); di = np.stack([q16(sm(D[t]), 4) for t in dtm]); ix['mt'] = [mt[0], 12, len(mt)]; ix['dt'] = [0, 12, len(dtm)]
    def pk(a):                                                # each picture as its steps from the cell before (the first of a row: from the row above), low bytes then high bytes
        a = np.moveaxis(a, 3, 1).astype(np.int32); q = np.diff(a, axis=3, prepend=0); q[..., 0] = np.diff(a[..., 0], axis=2, prepend=0); q = q.astype('<i2').tobytes(); return zlib.compress(q[::2] + q[1::2], 9)
    H = E.result()
    ix['wet'] = [199, 130]; s1 = put('soft', [('motion', pk(mo)), ('moved', pk(di)), ('wet', zlib.compress(wet([O[t] for t in T]).tobytes(), 9))] + [(f'O{i}', webp(curve(O[t]), 60)) for i, t in enumerate(T)] + [(f'L{i}', webp(curve(L[t]), 65)) for i, t in enumerate(T)] + [(f'Y{i}', webp(Y[t], 60)) for i, t in enumerate(T)] + [(f'E{i}', webp(h, 60)) for i, h in enumerate(H)])
    print('soft parts, KB:', {n: round(sum(v[1] for k, v in ix['soft'].items() if k.startswith(n)) / 1e3) for n in ('motion', 'moved', 'O', 'L', 'Y', 'E')})
    B = {i: blocks(K[T[i]][0]) for i in range(n0 + 1)}; ix['atlas'] = [4080, max(a.shape[0] for a, _ in B.values())]; ix['table'] = [B[0][1].shape[1], B[0][1].shape[0]]
    s2 = put('sharp', [x for i in [n0, *range(n0 - 1, -1, -1)] for x in ((f'P{i}', zlib.compress(B[i][1].tobytes(), 9)), (f'S{i}', webp(B[i][0], 70)))])
    np.array([(round((x[0] + 60) * 1000), round(x[1] * 65535), round(x[2] * 65535)) for x in F.result()], '<u2').tofile(os.path.join(out, 'flash.bin'))      # read only when lightning is asked for
    json.dump(ix, open(os.path.join(out, 'index.json'), 'w'), separators=(',', ':')); np.savez_compressed(os.path.join(out, 'truth.npz'), t=check, z=np.stack([down(K[t][0]) for t in check]), o=np.stack([down(K[t][1]) for t in check]), at=(cut := busiest(K[0][0])), f=np.stack([K[t][0][cut[1]:cut[1] + 800, cut[0]:cut[0] + 1000] for t in check]), fo=np.stack([cv2.resize(K[t][1], (W1, H1))[cut[1]:cut[1] + 800, cut[0]:cut[0] + 1000] for t in check]))
    gpu = (LW * LH * 2 + YW * YH * 3) * len(T) + LW * LH * len(H) + ix['atlas'][0] * ix['atlas'][1] * (n0 + 1); print(f'soft {s1 / 1e6:.2f} MB, sharp {s2 / 1e6:.2f} MB (the newest scan {(ix["sharp"][f"S{n0}"][1]) / 1e3:.0f} KB), index {os.path.getsize(os.path.join(out, "index.json")) / 1e3:.0f} KB; graphics memory {gpu / 1e6:.0f} MB; lightning flashes {ix["flashes"]}; {time.time() - t1:.0f} s')


if __name__ == '__main__': main(sys.argv[1])
