"""Hawaii's four radars read directly (NEXRAD Level II, one scan each): when an airport reports rain, is there an echo near it? python research/hawaii/own.py 2026-12-24 2026-12-25
Lowest sweep; echo: 10 dBZ or more in at least 3 gates within 10 km, where the correlation coefficient (0.9 or more) says rain rather than sea clutter, birds or insects."""
import sys, re, csv, io, json, datetime as dt, concurrent.futures as cf, numpy as np; from first import s3; from sees import iem, IEM
B = 'https://unidata-nexrad-level2.s3.amazonaws.com/'; R = {'PHMO': (21.133, -157.180), 'PHKM': (20.125, -155.778), 'PHKI': (21.894, -159.552), 'PHWA': (19.095, -155.569)}


def day(r, d): return {dt.datetime.strptime(k[-22:-7] if k.endswith('_V06') is False else k[-19:-4], '%Y%m%d_%H%M%S'): k for k in re.findall(r'<Key>([^<]+)</Key>', s3(f'{B}?list-type=2&max-keys=1000&prefix={d:%Y/%m/%d}/{r}/').decode()) if k.endswith('_V06')}


def head(k, n=8):                                             # the start of a scan: its header and the first n blocks (the first sweep is in them)
    b = s3(B + k, (0, 5000000)); o = 24
    for _ in range(n):
        if o + 4 > len(b): break
        m = abs(int.from_bytes(b[o:o + 4], 'big', signed=True)); o += 4 + m
    return b[:o]


def sweep(k):                                                 # lowest sweep: azimuths, ranges (km), dBZ, correlation at the same gates (nan where none)
    from metpy.io import Level2File; import logging; logging.disable(50); f = Level2File(io.BytesIO(head(k))); z = c = None
    for s in f.sweeps[:3]:
        m = s[0][4]; az = np.array([x[0].az_angle for x in s])
        if b'REF' in m and z is None: h = m[b'REF'][0]; z = az, h.first_gate + np.arange(h.num_gates) * h.gate_width, np.ma.filled(np.ma.masked_invalid(np.array([x[4][b'REF'][1] for x in s])), np.nan)
        if b'RHO' in m and c is None: h = m[b'RHO'][0]; c = az, h.first_gate + np.arange(h.num_gates) * h.gate_width, np.array([x[4][b'RHO'][1] for x in s])
    if c is not None: i = np.abs((z[0][:, None] - c[0][None] + 180) % 360 - 180).argmin(1); j = np.clip(np.rint((z[1] - c[1][0]) / (c[1][1] - c[1][0])).astype(int), 0, len(c[1]) - 1); rho = c[2][i][:, j]
    else: rho = np.full(z[2].shape, np.nan)
    return (*z, rho)


def near(s, r, la, lo):
    az, rg, z, c = s; a = np.radians(az)[:, None]; y = R[r][0] + rg * np.cos(a) / 111.2; x = R[r][1] + rg * np.sin(a) / (111.2 * np.cos(np.radians(R[r][0]))); k = np.hypot((y - la) * 111.2, (x - lo) * 111.2 * np.cos(np.radians(la))) <= 10; v = z[k]; ok = (v >= 10); g = ok & (c[k] >= .9); return int(ok.sum()), int(g.sum()), float(np.nanmax(np.where(g, v, np.nan))) if g.any() else 0.


if __name__ == '__main__':
    D = [dt.datetime.fromisoformat(x) for x in sys.argv[1:3]]; st = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(iem(f'{IEM}/geojson/network/HI_ASOS.geojson'))['features'] if f['properties']['sid'] != 'PMDY'}; e = D[1] + dt.timedelta(days=1)
    x = iem(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in st)}&data=wxcodes&year1={D[0].year}&month1={D[0].month}&day1={D[0].day}&year2={e.year}&month2={e.month}&day2={e.day}&tz=UTC&format=onlycomma&report_type=3&report_type=4&missing=empty"); W, Q = [], set()
    for q in csv.DictReader(io.StringIO(x)):
        t = dt.datetime.fromisoformat(q['valid']); w = bool(re.search('RA|DZ|SH|TS', q['wxcodes'] or '')) and 'VC' not in q['wxcodes']; W.append((q['station'], t, w, q['wxcodes']))
    wet = [w for w in W if w[2]]; dry = [w for w in W if not w[2]]; pick = wet[::max(1, len(wet) // 45)] + dry[::max(1, len(dry) // 45)]; K = {(r, d): day(r, d) for r in R for d in D}
    global go
    def go(w):
        s, t, _, _ = w; lo, la = st[s]; r = min(R, key=lambda q: np.hypot(R[q][0] - la, (R[q][1] - lo) * .93)); A = {**K[r, D[0]], **K[r, D[1]]}
        if not A: return None
        u = min(A, key=lambda q: abs(q - t))
        if abs(u - t) > dt.timedelta(minutes=6): return None
        try: return w, r, near(sweep(A[u]), r, la, lo)
        except Exception as e: return w, r, str(e)[:60]
    import multiprocessing as mp
    with cf.ProcessPoolExecutor(4, mp.get_context('fork')) as ex: O = [o for o in ex.map(go, pick) if o]
    bad = [o for o in O if isinstance(o[2], str)]; O = [o for o in O if not isinstance(o[2], str)]
    for n, w in (('rain', True), ('no rain', False)): q = [o[2] for o in O if o[0][2] == w]; print(f'airport reports {n}: {len(q)}, an echo near in the radar itself {100 * np.mean([a[0] >= 3 for a in q]):.0f}%, one that is rain by the correlation {100 * np.mean([a[1] >= 3 for a in q]):.0f}%, median strongest {np.median([a[2] for a in q]):.0f} dBZ')
    print('unreadable', len(bad), bad[:1]); print([(o[0][0], str(o[0][1])[5:16], o[0][3], o[1], o[2]) for o in O if o[0][2]][:8])
