"""The models of first.py against Hawaii's airports (falling at the report nearest the hour), since NOAA's combined radar cannot judge them there. python research/hawaii/models.py DIR"""
import sys, os, re, csv, io, json, datetime as dt, numpy as np; from first import LAT, LON, LEADS; from sees import iem, IEM
d = sys.argv[1]; st = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(iem(f'{IEM}/geojson/network/HI_ASOS.geojson'))['features'] if f['properties']['sid'] != 'PMDY'}; F = sorted(f for f in os.listdir(d) if f.endswith('.npz')); T = [dt.datetime.strptime(f[:10], '%Y%m%d%H') for f in F]; a, b = T[0], T[-1] + dt.timedelta(days=1, hours=8); W = {}
for x in csv.DictReader(io.StringIO(iem(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in st)}&data=wxcodes&year1={a.year}&month1={a.month}&day1={a.day}&year2={b.year}&month2={b.month}&day2={b.day}&tz=UTC&format=onlycomma&report_type=3&report_type=4&missing=empty"))):
    t = dt.datetime.fromisoformat(x['valid']); h = (t + dt.timedelta(minutes=30)).replace(minute=0); q = abs((t - h).total_seconds())
    if q <= 900 and q < W.get((x['station'], h), (9e9,))[0]: W[x['station'], h] = q, bool(re.search('RA|DZ|UP', x['wxcodes'] or ''))
R = []
for f, t in zip(F, T):
    z = np.load(f'{d}/{f}')
    for L in LEADS:
        if f'z{L}' not in z.files: continue
        for s, (lo, la) in st.items():
            w = W.get((s, t + dt.timedelta(hours=L)))
            if w is None: continue
            i, j = int(np.argmin(abs(LAT - la))), int(np.argmin(abs(LON - lo))); g = lambda n, r: float(z[f'{n}{L}'][max(0, i - r):i + r + 1, max(0, j - r):j + r + 1].max()); R.append([w[1], g('z', 2), g('z', 5), g('p', 2), g('p', 5), g('g', 0), g('n', 0), L])
R = np.array(R); y = R[:, 0] > 0; print(len(R), 'pairs, rain at %.0f%%' % (100 * y.mean()))
from scipy.stats import rankdata
for n, k in (('RRFS echo within 4 km', 1), ('RRFS echo within 10 km', 2), ('RRFS rate within 4 km', 3), ('RRFS rate within 10 km', 4), ('GFS rate', 5), ('NBM hourly chance', 6)):
    r = rankdata(R[:, k]); auc = (r[y].sum() - y.sum() * (y.sum() + 1) / 2) / (y.sum() * (~y).sum()); best = max(((R[:, k] >= t), t) for t in np.unique(np.percentile(R[:, k], range(50, 100, 2)))) if False else max(np.unique(np.percentile(R[:, k], range(40, 100, 2))), key=lambda t: ((R[:, k] >= t) & y).sum() / ((R[:, k] >= t) | y).sum()); f = R[:, k] >= best; print(f'{n:24s} tells rain from dry (0.5 none, 1 perfect) {auc:.2f} | best CSI {(f & y).sum() / (f | y).sum():.2f} at {best:.2f}: POD {(f & y).sum() / y.sum():.2f} FAR {1 - (f & y).sum() / max(f.sum(), 1):.2f}')
