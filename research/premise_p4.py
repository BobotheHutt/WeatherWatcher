"""Premise test P4 (docs/SYSTEM.md Part 9; RESEARCH.md section 16): does one full-country run of the precipitation present fit between MRMS
updates (2 minutes) on a machine like a GitHub runner (4 cores, 16 GB)?

Times the steps of one run on the 0.01 degree MRMS grid (3500 x 7000 = 24.5 million cells):
  download and decode    the six MRMS fields of premise_precip.py for one time (composite, rate, flag, quality index, wet-bulb, surface temperature)
  radar inputs           the 5 x 5 and 21 x 21 maximum filters and the snow-nearby filter
  neighbor inputs        station reports spread to the grid (shares within 50 and 100 km, distance to the nearest report) on a 0.04 degree
                         grid, then repeated to 0.01 degree
  model                  the P3 model (same settings), trained on the station-hours, predicting every cell inside radar coverage
    python3 premise_p4.py
"""
import time, gzip, datetime as dt
import numpy as np, pygrib
from scipy import ndimage
from sklearn.ensemble import HistGradientBoostingClassifier
import premise_precip as PP, premise_p3 as P3

T = {}


def tic(k, t):
    T[k] = round(time.time() - t, 1)
    print(k, T[k], 's', flush=True)


t = time.time()
lists = {p: PP.listing(PP.PRODUCTS[p], '20260111') for p in PP.PRODUCTS}
want = dt.datetime(2026, 1, 11, 17, 54)
V = {}
for p, keys in lists.items():
    k = min(keys, key=lambda k: abs((PP.ktime(k) - want).total_seconds()))
    V[p] = np.asarray(pygrib.fromstring(gzip.decompress(PP.http(f'{PP.BASE}/{k}'))).values, np.float32)
tic('download and decode, 6 fields (one after another)', t)

t = time.time()
z = np.where(V['z'] > -998, np.clip(V['z'], 0, 95), 0).astype(np.float32)
zat = ndimage.maximum_filter(z, 5); znear = ndimage.maximum_filter(z, 21)
r = np.where(V['rate'] >= 0, V['rate'], 0).astype(np.float32); rmax = ndimage.maximum_filter(r, 5)
fsnow = ndimage.maximum_filter((V['flag'] == 3).astype(np.uint8), 5)
cov = V['z'] > -998
tic('radar inputs (maximum filters)', t)

t = time.time()
ids, S, radars = PP.load_st()
lat = np.array([S[s]['lat'] for s in ids]); lon = np.array([S[s]['lon'] for s in ids])
rng = np.random.default_rng(0); rep = rng.random(len(ids)) < 0.1     # stand-in reports, about 10% of stations
gy, gx = np.clip(((55 - lat) / 0.04).astype(int), 0, 874), np.clip(((lon + 130) / 0.04).astype(int), 0, 1749)
cnt = np.zeros((875, 1750), np.float32); hit = np.zeros_like(cnt)
np.add.at(cnt, (gy, gx), 1); np.add.at(hit, (gy, gx), rep)
def disk(km):
    rr = int(km / 4.4); yy, xx = np.mgrid[-rr:rr + 1, -rr:rr + 1]; return (yy ** 2 + xx ** 2 <= rr ** 2).astype(np.float32)
from scipy.signal import fftconvolve
n50, h50 = fftconvolve(cnt, disk(50), 'same'), fftconvolve(hit, disk(50), 'same')
n100, h100 = fftconvolve(cnt, disk(100), 'same'), fftconvolve(hit, disk(100), 'same')
dist = ndimage.distance_transform_edt(hit == 0) * 4.4
nb = [np.where(n50 > .5, h50 / np.maximum(n50, 1), np.nan), np.where(n100 > .5, h100 / np.maximum(n100, 1), np.nan), np.minimum(dist, 300), n100]
nb = [np.repeat(np.repeat(a.astype(np.float32), 4, 0), 4, 1) for a in nb]
tic('neighbor inputs (0.04 degree, repeated to 0.01)', t)

t = time.time()
X, feats, F = P3.dataset(hrrr=False)
y = X['precip'].astype(bool)
m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0).fit(F, y)
tic('training on all station-hours (weekly, not every run)', t)

t = time.time()
glat = np.repeat((54.995 - 0.01 * np.arange(3500))[:, None], 7000, 1).astype(np.float32)
glon = np.repeat((-129.995 + 0.01 * np.arange(7000))[None], 3500, 0).astype(np.float32)
cols = {'zat': zat, 'znear': znear, 'zpt': z, 'rate': r, 'ratemax': rmax, 'flag': V['flag'], 'fsnow': fsnow.astype(np.float32),
        'rqi': V['rqi'], 'beam': np.zeros_like(z), 'wbt': V['wbt'], 'nb_p50': nb[0], 'nb_p100': nb[1], 'nb_s100': nb[1], 'nb_dist': nb[2],
        'nb_n100': nb[3], 'lon': glon, 'lat': glat}
idx = np.flatnonzero(cov.ravel())
G = np.empty((len(idx), len(feats)), np.float32)
for j, f in enumerate(feats):
    G[:, j] = cols[f].ravel()[idx]
tic(f'assemble {len(idx) / 1e6:.1f} million cells x {len(feats)} inputs', t)
t = time.time()
p = np.empty(len(idx), np.float32)
for a in range(0, len(idx), 2_000_000):
    p[a:a + 2_000_000] = m.predict_proba(G[a:a + 2_000_000])[:, 1]
tic('predict every covered cell', t)
print('steps per run (not training):', round(sum(v for k, v in T.items() if not k.startswith('training')), 1), 's')
