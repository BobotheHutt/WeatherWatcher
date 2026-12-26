"""Hail on the map and in the words, for every area alike (docs/RESEARCH.md section 71): NOAA's largest hail size expected (MRMS MESH, every 2 minutes), carried along with its storm; not NOAA's precipitation flag, which over cities was wrong far more often than right.
    SIZE    1 inch or more: magenta on the map, "with hail" in the words
    MAYBE   half an inch or more: "possibly hail" in the words alone
A run without it (the files late or unreadable) draws and says none."""
import concurrent.futures as cf, datetime as dt, gzip, re
import cv2, numpy as np
MRMS = 'https://noaa-mrms-pds.s3.amazonaws.com/'
SIZE, MAYBE = 25., 12.             # mm
AROUND = 8.                        # km around such a core count with it: the page keeps hail in cells of about 16 km and draws it only where the rain is 40 dBZ or more


class Hail:
    def __init__(s, http, area, t0, coords, shape, minutes=range(-60, 1, 6)):      # area: MRMS's name; coords: west, north, east, south; shape: rows and columns of the pictures (the run's V.H, V.W)
        import pygrib; s.shape = shape; h, w = shape; W, N, E, S = coords; my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2)); lon = W + (np.arange(w) + .5) * (E - W) / w; lat = np.degrees(2 * np.arctan(np.exp(my(N) - (np.arange(h) + .5) * (my(N) - my(S)) / h)) - np.pi / 2)
        km = 40075 * np.cos(np.radians(lat.mean())) * (E - W) / 360 / w; n = max(1, round(AROUND / km)); disk = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * n + 1, 2 * n + 1)); K = {}
        for d in sorted({(t0 + dt.timedelta(minutes=m)).date() for m in (-65, 3)}): K.update({dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S'): k for k in re.findall(r'<Key>([^<]+)</Key>', http(f'{MRMS}?list-type=2&max-keys=1000&prefix={area}/MESH_00.50/{d:%Y%m%d}/').decode())})
        want = {}
        for m in minutes:
            t = t0 + dt.timedelta(minutes=m); u = min(K, key=lambda q: abs(q - t), default=None)
            if u is not None and abs(u - t) <= dt.timedelta(minutes=4): want[u] = K[u]
        if not want or max(want) < t0 - dt.timedelta(minutes=8): raise RuntimeError('no hail size for the newest scan')
        def one(k):
            m = pygrib.fromstring(gzip.decompress(http(MRMS + k))); v = np.asarray(m.values, np.float32)
            if v.max() < MAYBE: return None
            q = m.iDirectionIncrementInDegrees; la, lo = m.latitudeOfFirstGridPointInDegrees, (m.longitudeOfFirstGridPointInDegrees + 180) % 360 - 180; r = max(1, int(np.ceil(km / 111.2 / q / 2 / np.cos(np.radians(lat.mean()))))); x, y = np.meshgrid(((lon - lo) / q).astype(np.float32), ((la - lat) / q).astype(np.float32))
            return cv2.dilate(cv2.remap(cv2.dilate(v, np.ones((2 * r + 1, 2 * r + 1), np.uint8)), x, y, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=0).clip(0, 250).astype(np.uint8), disk)      # the largest size in each cell and around it
        with cf.ThreadPoolExecutor(3) as ex: Z = list(ex.map(one, [want[u] for u in sorted(want)]))
        s.T = np.array([(u - t0).total_seconds() / 60 for u in sorted(want)]); s.Z = Z; s.x, s.y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)); print('hail:', sum(z is not None for z in Z), 'of', len(Z), 'scans have half an inch or more; the newest', round(float(Z[-1].max())) if Z[-1] is not None else 0, 'mm')

    def at(s, R, t, size=SIZE):
        """0 to 1 at minute t: where the size is reached. The scan nearest t, moved with the storms to t; ahead, the newest one, gone by 2 hours with the storms it belongs to. R: the run, whose motion it takes; None where there is none"""
        i = int(np.argmin(abs(s.T - min(t, 0)))); z = s.Z[i]
        if z is None or t >= 120: return None
        h, w = s.shape; b = np.float32(z >= size)
        if t > 0: d = cv2.resize(R.moved(t), (w, h), interpolation=cv2.INTER_CUBIC) * np.float32(w / R_W1())
        else: v = cv2.resize(R.MO[min(R.MO, key=lambda u: abs(u - t))], (w, h), interpolation=cv2.INTER_CUBIC) * np.float32(w / R_W1()); d = v * np.float32(t - s.T[i])
        return cv2.remap(b, s.x - d[..., 0], s.y - d[..., 1], cv2.INTER_LINEAR) * np.float32(min(1, (120 - t) / 20))


def R_W1():                                                   # the width in pixels of 1 km, the unit of a run's motion
    import radarmap; return radarmap.W1
