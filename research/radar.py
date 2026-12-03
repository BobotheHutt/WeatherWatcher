import os
os.chdir(os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')))   # reads stations.json / arrivals.json, writes radar/
import json, io, urllib.request, concurrent.futures as cf, numpy as np, pandas as pd, os
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
meta = json.load(open('stations.json')); arr = json.load(open('arrivals.json'))
def url(t): return f"https://mesonet.agron.iastate.edu/archive/data/{t:%Y/%m/%d}/GIS/uscomp/n0q_{t:%Y%m%d%H%M}.png"
def fetch(t):
    fn = f'radar/{t:%Y%m%d%H%M}.npy'
    if os.path.exists(fn): return t, True
    try:
        raw = urllib.request.urlopen(url(t), timeout=90).read()
        im = Image.open(io.BytesIO(raw)); a = np.array(im)
        # keep only a Pacific NW crop: lon -125..-113, lat 41..49.5
        x0 = int((-125 + 126)/0.005); x1 = int((-113 + 126)/0.005); y0 = int((50 - 49.5)/0.005); y1 = int((50 - 41)/0.005)
        np.save(fn, a[y0:y1, x0:x1]); return t, True
    except Exception as e:
        return t, False
times = set()
for a in arr:
    t = pd.Timestamp(a['t']).floor('5min')
    for k in range(0, 37): times.add((t - pd.Timedelta(minutes=5*k)).to_pydatetime())
times = sorted(times); print('images needed', len(times), flush=True)
with cf.ThreadPoolExecutor(8) as ex: res = list(ex.map(fetch, times))
print('fetched ok', sum(1 for _, ok in res if ok), 'failed', sum(1 for _, ok in res if not ok), flush=True)
