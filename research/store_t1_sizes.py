"""T1 sizes (RESEARCH 31): run in the directory where store_t1_fetch.py wrote store_raw.npz and fh.json."""
import numpy as np, zlib, time, io, json, concurrent.futures as cf
from PIL import Image
z = np.load('store_raw.npz')
FH = json.load(open('fh.json'))
M8 = 255


def disp(k, a):
    """display units, uint8, 255 missing"""
    miss = (a == 65535) if a.dtype == np.uint16 else (a == 255)
    f = a.astype(np.float32)
    if k == 'tmp': v = (f / 10 - 60 - 273.15) * 9 / 5 + 32 + 80
    elif k == 'dpt': v = (f / 10 - 80 - 273.15) * 9 / 5 + 32 + 80
    elif k in ('wspd', 'gust'): v = f / 10 * 2.23694
    elif k == 'qpf': v = None
    elif k == 'snow': v = f / 10 / 25.4 * 10        # tenths of an inch
    elif k == 'vis': v = np.minimum(f * 10 / 1609.34 * 4, 40)   # quarter miles to 10
    else: return a                                   # percent and wdir already uint8
    if v is None:
        q = np.rint(f / 100 / 25.4 * 100)            # hundredths of an inch, uint16
        return np.where(miss, 65535, np.clip(q, 0, 65534)).astype(np.uint16)
    return np.where(miss, M8, np.clip(np.rint(v), 0, 254)).astype(np.uint8)


t = time.time()
D = {k: disp(k, z[k]) for k in z.files}
print('tmp range', D['tmp'][D['tmp']<255].min(), D['tmp'][D['tmp']<255].max()); print('to display units', round(time.time() - t), 's')
nt, ny, nx = D['tmp'].shape


def tiles(T, delta, lvl=6):
    out = []
    for y0 in range(0, ny, T):
        for x0 in range(0, nx, T):
            parts = []
            for k in D:
                a = D[k][:, y0:y0 + T, x0:x0 + T]
                if delta:
                    a = np.concatenate([a[:1], np.diff(a, axis=0)])   # wraps in the unsigned type; exact inverse by cumsum
                parts.append(a.tobytes())
            out.append(zlib.compress(b''.join(parts), lvl))
    return out


res = {}
for T in (16, 32):
    for delta in (False,):
        t = time.time(); ts = tiles(T, delta); el = time.time() - t
        s = sorted(map(len, ts)); tot = sum(s)
        c = ts[len(ts) // 2]
        t2 = time.perf_counter()
        for _ in range(50): zlib.decompress(c)
        dms = 1000 * (time.perf_counter() - t2) / 50
        print(f'tile {T:2d} delta={delta!s:5}: {len(ts):6d} tiles {tot/1e6:7.1f} MB  median {s[len(s)//2]/1e3:6.1f} KB  p95 {s[int(.95*len(s))]/1e3:6.1f} KB  build {el:4.0f} s  inflate {dms:.2f} ms', flush=True)
        res[(T, delta)] = ts
        if T == 16 and delta:
            open('tile16d.bin', 'wb').write(c)

# map images in display units: one PNG per field and step (8-bit gray; qpf as two channels)
t = time.time()
def png(k, i):
    a = D[k][i]
    im = Image.fromarray(np.dstack([(a >> 8).astype(np.uint8), (a & 255).astype(np.uint8), np.zeros_like(a, np.uint8)]), 'RGB') if a.dtype == np.uint16 else Image.fromarray(a, 'L')
    b = io.BytesIO(); im.save(b, 'PNG', compress_level=6); return k, len(b.getvalue())
per = {}
with cf.ThreadPoolExecutor(4) as ex:
    for k, n in ex.map(lambda ki: png(*ki), [(k, i) for k in D for i in range(nt)]):
        per[k] = per.get(k, 0) + n
print('map images', round(sum(per.values()) / 1e6), 'MB', round(time.time() - t), 's', {k: round(v / 1e6, 1) for k, v in per.items()})
print('per image MB:', {k: round(v / nt / 1e6, 2) for k, v in per.items()})
