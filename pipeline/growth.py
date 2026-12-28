#!/usr/bin/env python3
"""Where the strong storms (40 dBZ and more) grow and where they fade in the next two hours, for the radar map (pipeline/radarmap.py; docs/HANDOFF.md, test 7).

For each 1 degree box, the area of strong storms within about 1.5 degrees: ridge regressions (pipeline/growth.json, fitted at 1 and 2 hours) of how it will differ from where the storms would be if they
only moved. Clues: the change over the last 1 and 2 hours there and in the country (MRMS), what the HRRR started two hours earlier does with its own storms there and in the country, and how it compares with the radar.
Only what the clues add is used, not the general fading toward the mean, and half of it (chosen on development dates). It moves strength between regions; the country's total is left as it is, since that could not be
foreseen at these leads. Anything missing: no change."""
import concurrent.futures as cf, datetime as dt, gzip, json, os, re, time, urllib.request
import numpy as np
import outside
from scipy.ndimage import gaussian_filter

S, C0 = 1.5, 100.                                             # degrees; area (0.01 degree cells) added to every sum before the logarithm
MRMS, HRRR = 'https://noaa-mrms-pds.s3.amazonaws.com/', 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com/'
COEF = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'growth.json')
near = lambda a: gaussian_filter(np.nan_to_num(a), S, mode='constant') * 2 * np.pi * S * S       # boxes: rows from 55 N, columns from 130 W


def clues(a0, a1, a2, c, h0, hl):
    """the inputs at every box: the radar now, 1 and 2 hours ago, carried to the lead; the HRRR now and at the lead"""
    l = lambda a: np.log(near(a).ravel() + C0); n = lambda a: np.log(np.nansum(a) + 3 * C0); A0, A1, A2, C, H0, HL = map(l, (a0, a1, a2, c, h0, hl)); o = np.ones(len(A0))
    return np.column_stack([o, A0 - A1, A0 - A2, o * (n(a0) - n(a1)), HL - H0, o * (n(hl) - n(h0)), H0 - A0, HL - C, C - 7])


def http(url, rng=None, tries=3):
    for k in range(tries):
        try:
            return outside.open(urllib.request.Request(url, headers={'User-Agent': 'weatherwatcher', **({'Range': rng} if rng else {})}), timeout=20).read()
        except Exception:
            if k == tries - 1: raise
            time.sleep(1 + k)


def radar(t):
    import pygrib
    L = [k for h in {(t + dt.timedelta(minutes=m)).strftime('%Y%m%d-%H') for m in (-5, 5)} for k in re.findall(r'<Key>([^<]+)</Key>', http(f'{MRMS}?list-type=2&prefix=CONUS/MergedReflectivityQCComposite_00.50/{h[:8]}/MRMS_MergedReflectivityQCComposite_00.50_{h}').decode())]
    when = lambda k: abs((dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S') - t).total_seconds()); k = min(L, key=when)
    if when(k) > 300: raise RuntimeError(f'no scan near {t}')
    return (np.ma.filled(pygrib.fromstring(gzip.decompress(http(MRMS + k))).values, -99) >= 40).reshape(35, 100, 70, 100).sum((1, 3)).astype(np.float32)


def model(init, f):
    import pygrib
    u = f'{HRRR}hrrr.{init:%Y%m%d}/conus/hrrr.t{init:%H}z.wrfsfcf{f:02d}.grib2'; L = http(u + '.idx').decode().split('\n'); n = next(i for i, l in enumerate(L) if ':REFC:' in l)
    g = pygrib.fromstring(http(u, f'bytes={L[n].split(":")[1]}-{int(L[n + 1].split(":")[1]) - 1}')); la, lo = g.latlons(); lo = np.where(lo > 180, lo - 360, lo); r, c = np.floor(55 - la).astype(int), np.floor(lo + 130).astype(int)
    ix = np.where((r >= 0) & (r < 35) & (c >= 0) & (c < 70), r * 70 + c, 2450).ravel(); return np.bincount(ix, np.ma.filled(g.values, -99).ravel() >= 40, minlength=2451)[:2450].reshape(35, 70).astype(np.float32)


def fetch(t0):
    """the boxes the clues need for a run issued at t0: (radar now, 1 h, 2 h ago), and the HRRR's at t0, +1 h, +2 h between its hours"""
    H = t0.replace(minute=0, second=0, microsecond=0); init = H - dt.timedelta(hours=2)
    with cf.ThreadPoolExecutor(4) as ex:
        a = [ex.submit(radar, t0 - dt.timedelta(hours=k)) for k in (0, 1, 2)]; h = [ex.submit(model, init, f) for f in (2, 3, 4, 5)]; a, h = [x.result() for x in a], [x.result() for x in h]
    w = (t0 - H).total_seconds() / 3600; return a, [(1 - w) * h[k] + w * h[k + 1] for k in range(3)]


class Growth:
    def __init__(self, t0): self.a, self.h = fetch(t0); self.k = json.load(open(COEF))['lead']

    def add(self, carried, L):
        """what the clues add to the logarithm of the area of strong storms near each box, L hours (1 or 2) on"""
        x = clues(*self.a, carried, self.h[0], self.h[L]); k = self.k[str(L)]; return (x @ np.array(k['all']) - x[:, [0, 8]] @ np.array(k['mean'])).reshape(35, 70)
