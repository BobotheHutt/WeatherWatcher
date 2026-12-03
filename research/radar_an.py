import os
os.chdir(os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')))   # reads stations.json / arrivals.json, writes radar/
import json, numpy as np, pandas as pd
meta = json.load(open('stations.json')); arr = json.load(open('arrivals.json'))
X0 = -125.0; Y0 = 49.5
def dbz(v): return v.astype(float)*0.5 - 32.5
def series(st, tarr):
    lat, lon = meta[st]['lat'], meta[st]['lon']
    cx = (lon - X0)/0.005; cy = (Y0 - lat)/0.005
    out = []
    for k in range(36, -1, -1):
        t = (tarr.floor('5min') - pd.Timedelta(minutes=5*k))
        a = np.load(f'radar/{t:%Y%m%d%H%M}.npy')
        r = 100; ys = slice(int(cy-r), int(cy+r)+1); xs = slice(int(cx-r*1.0/np.cos(np.radians(lat))*0.7), int(cx+r*1.0/np.cos(np.radians(lat))*0.7)+1)
        sub = a[ys, xs]; yy, xx = np.mgrid[ys, xs]
        dy = (yy - cy)*0.005*111.2; dx = (xx - cx)*0.005*111.2*np.cos(np.radians(lat)); d = np.hypot(dx, dy)
        m = {}
        for R in (25, 50):
            v = sub[d <= R]; v = v[v > 0]
            m[R] = float(dbz(v).max()) if len(v) else -99.0
        out.append((t, m[25], m[50]))
    return out
for a in arr:
    st = a['st']; tarr = pd.Timestamp(a['t'], tz='UTC'); s = series(st, tarr)
    print(f"\n== {st} wind-shift arrival {a['t']} UTC | array lead {a['lead']:.0f} min (err {a['err']:+.0f})")
    for thr in (20, 35):
        for R, idx in ((25, 1), (50, 2)):
            first = None
            for rec in s:
                if rec[idx] >= thr: first = rec[0]; break
            if first is None: print(f"   >= {thr} dBZ within {R} km: not seen in the 3 h before arrival")
            else:
                lead = (tarr - first).total_seconds()/60
                pre = 'already present at window start' if first == s[0][0] else ''
                print(f"   >= {thr} dBZ within {R} km: first seen {first:%H:%M}  -> {lead:.0f} min before arrival {pre}")
    print('   max dBZ within 50 km every 20 min before arrival:', ' '.join(f"{(tarr - r[0]).total_seconds()/60:.0f}m:{r[2]:.0f}" for r in s[::-4][:9]))
