"""How often NOAA's hail signals are right (RESEARCH 71): over cities, where someone would report it, hail reported to the Weather Service in the hour a signal said hail.

    python research/hail/right.py get DIR AREA PART/OF | score DIR AREA[,AREA]          DIR/lsr.csv: every hail report of 2025 and 2026 (IEM lsr.py)
Signals: the precipitation flag 7 (rain mixed with hail: what the map draws in magenta and the words call hail), every 10 minutes; MESH, the largest hail size expected, the hour's highest. A city: the 15 km around its middle; a report within 25 km counts, from 15 minutes before the hour to 20 after. A report can be missing though hail fell, so
the shares are the least it can be; the order of the signals by how right they are does not suffer from that. Days: lower 48, 24 days of April to August, 18 to 06 UTC (a first look), then, fixed before any score, 50 other days (CONUS2); Puerto Rico and Hawaii every fourth day of 2025 and 2026; Alaska every other day of May to August."""
import sys, os, re, csv, json, gzip, datetime as dt, concurrent.futures as cf, numpy as np; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import region as G, pygrib
CITY = {'CONUS': {'Dallas': (32.80, -96.80), 'Fort Worth': (32.75, -97.33), 'Oklahoma City': (35.47, -97.52), 'Tulsa': (36.13, -95.94), 'Wichita': (37.69, -97.34), 'Kansas City': (39.05, -94.58), 'Omaha': (41.26, -96.00), 'Denver': (39.74, -104.95), 'Colorado Springs': (38.85, -104.79), 'Austin': (30.30, -97.74), 'San Antonio': (29.45, -98.50),
    'Houston': (29.76, -95.40), 'St Louis': (38.63, -90.30), 'Minneapolis': (44.96, -93.25), 'Des Moines': (41.60, -93.65), 'Chicago': (41.85, -87.75), 'Indianapolis': (39.78, -86.15), 'Nashville': (36.15, -86.78), 'Memphis': (35.13, -89.95), 'Little Rock': (34.75, -92.33), 'Atlanta': (33.78, -84.38), 'Charlotte': (35.22, -80.84), 'Raleigh': (35.80, -78.68),
    'Birmingham': (33.50, -86.80), 'New Orleans': (29.97, -90.10), 'Tampa': (27.97, -82.46), 'Orlando': (28.54, -81.38), 'Miami': (25.80, -80.25), 'Jacksonville': (30.32, -81.65), 'Washington': (38.90, -77.05), 'Baltimore': (39.30, -76.62), 'Philadelphia': (39.97, -75.16), 'New York': (40.73, -73.95), 'Pittsburgh': (40.44, -79.98), 'Cleveland': (41.45, -81.70),
    'Columbus': (39.98, -82.99), 'Cincinnati': (39.13, -84.51), 'Detroit': (42.38, -83.10), 'Louisville': (38.23, -85.74), 'Amarillo': (35.20, -101.83), 'Lubbock': (33.57, -101.87), 'Rapid City': (44.08, -103.22), 'Albuquerque': (35.10, -106.62), 'Salt Lake City': (40.72, -111.90), 'Phoenix': (33.48, -112.07)},
    'CARIB': {'San Juan': (18.42, -66.07), 'Caguas': (18.23, -66.04), 'Ponce': (18.02, -66.61), 'Mayaguez': (18.20, -67.13), 'Arecibo': (18.44, -66.70), 'Utuado': (18.27, -66.70), 'Aibonito': (18.14, -66.27)}, 'HAWAII': {'Honolulu': (21.33, -157.86), 'Hilo': (19.70, -155.09), 'Kahului': (20.88, -156.46), 'Lihue': (21.98, -159.37)}, 'ALASKA': {'Fairbanks': (64.85, -147.70), 'Anchorage': (61.19, -149.85), 'Wasilla': (61.58, -149.35), 'Juneau': (58.38, -134.55)}}
def days(a):
    if a == 'CONUS2': return [dt.date(y, m, d) for y in (2025, 2026) for m in range(4, 9) for d in (5, 10, 20, 25, 28)]
    if a == 'CONUS': return [dt.date(y, m, d) for y, D in ((2025, (3, 13, 23)), (2026, (8, 18))) for m in range(4, 9) for d in D][:24]
    if a == 'ALASKA': return [x for y in (2025, 2026) for x in (dt.date(y, 5, 1) + dt.timedelta(days=2 * k) for k in range(62))]
    return [dt.date(2025, 1, 1) + dt.timedelta(days=4 * k) for k in range(179)]
HOURS = {'CONUS': range(18, 30)}


CITY['CONUS2'] = CITY['CONUS']; HOURS['CONUS2'] = HOURS['CONUS']
def one(a, d):                                                # [hour, city, flag cells (most at one time), MESH mm (the hour's highest)]
    H = HOURS.get(a, range(24)); C_ = CITY[a]; a = a.rstrip('2'); keys = lambda p, x: {dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S'): k for k in re.findall(r'<Key>([^<]+)</Key>', G.http(f'{G.MRMS}?list-type=2&max-keys=1000&prefix={a}/{p}/{x:%Y%m%d}/').decode())}
    F, M = ({**keys(p, d), **keys(p, d + dt.timedelta(days=1))} for p in ('PrecipFlag_00.00', 'MESH_Max_60min_00.50')); out = []; box = {}
    got = {}; ex = cf.ThreadPoolExecutor(8)               # the files side by side, read one by one
    def ask(K_): got.update({k: ex.submit(lambda k: gzip.decompress(G.http(G.MRMS + k)), k) for k in K_ if k and k not in got})
    def read(k):
        ask([k]); m = pygrib.fromstring(got.pop(k).result()); v = np.asarray(m.values); q = m.iDirectionIncrementInDegrees; la0, lo0 = m.latitudeOfFirstGridPointInDegrees, (m.longitudeOfFirstGridPointInDegrees + 180) % 360 - 180; r = []
        for la, lo in C_.values(): j, i, h = int((la0 - la) / q), int((lo - lo0) / q), int(15 / 111.2 / q); w = int(h / np.cos(np.radians(la))); y, x = np.mgrid[-h:h + 1, -w:w + 1]; r.append(v[j - h:j + h + 1, i - w:i + w + 1][(y / h) ** 2 + (x / w) ** 2 <= 1])
        return r, q
    near = lambda K, t, s: (lambda u: K[u] if abs(u - t).total_seconds() <= s else None)(min(K, key=lambda u: abs(u - t))) if K else None
    T0 = dt.datetime(d.year, d.month, d.day); ask([near(M, T0 + dt.timedelta(hours=h + 1), 180) for h in H])
    for h in H:
        t = dt.datetime(d.year, d.month, d.day) + dt.timedelta(hours=h); k = near(M, t + dt.timedelta(hours=1), 180)
        if not k: continue
        r, q = read(k); mesh = [float(x.max()) for x in r]; fl = np.zeros(len(r))
        if max(mesh) >= 1:                                     # without any hail expected in the hour there is no flag either
            ask([near(F, t + dt.timedelta(minutes=m), 180) for m in range(5, 60, 10)])
            for m in range(5, 60, 10):
                k = near(F, t + dt.timedelta(minutes=m), 180)
                if k: r, q = read(k); fl = np.maximum(fl, [(x == 7).sum() * (q / .01) ** 2 for x in r])
        out += [[f'{t:%Y%m%d%H}', i, round(float(fl[i]), 1), round(mesh[i], 1)] for i in range(len(r))]
    return out


if __name__ == '__main__':
    what, d, a = sys.argv[1:4]
    if what == 'get':
        k, n = map(int, sys.argv[4].split('/')); os.makedirs(f'{d}/{a}', exist_ok=True)
        for x in days(a)[k::n]:
            f = f'{d}/{a}/{x:%Y%m%d}.json'
            if os.path.exists(f): continue
            try: json.dump(one(a, x), open(f, 'w'))
            except Exception as e: print(x, type(e).__name__, str(e)[:90], flush=True)
    else:
        L = [(dt.datetime.strptime(r['VALID'], '%Y%m%d%H%M'), float(r['LAT']), float(r['LON']), float(r['MAG'] if r['MAG'] not in ('', 'None', None) else 0)) for r in csv.DictReader(open(d + '/lsr.csv'))]
        for a in a.split(','):
            C = list(CITY[a].values()); X = [r for f in sorted(os.listdir(f'{d}/{a}')) for r in json.load(open(f'{d}/{a}/{f}'))]; got = {}
            for t, la, lo, mg in L:
                for i, (y, x) in enumerate(C):
                    if np.hypot((la - y) * 111.2, (lo - x) * 111.2 * np.cos(np.radians(y))) <= 25:
                        for q in {(t + dt.timedelta(minutes=m)).strftime('%Y%m%d%H') for m in (-20, 0, 15)}: got[q, i] = max(got.get((q, i), 0), mg)
            F, M = np.array([r[2] for r in X]), np.array([r[3] for r in X]); y = np.array([(r[0], r[1]) in got for r in X]); big = np.array([got.get((r[0], r[1]), 0) >= .75 for r in X]); print(f'{a}: {len(X)} city hours, {len(set(r[0][:8] for r in X))} days; hail reported in {y.sum()} ({big.sum()} of 3/4 in or more)')
            s = lambda n, k: print(f'   {n:34s} {k.sum():5d} hours, reported in {100 * y[k].mean() if k.any() else 0:4.0f}% (3/4 in: {100 * big[k].mean() if k.any() else 0:3.0f}%) | of the reported hours it has {100 * y[k].sum() / max(y.sum(), 1):3.0f}%'); s('flag 7 anywhere (the map now)', F > 0); s('flag 7, 10 km2 or more', F >= 10)
            for lo, hi in ((.1, 6), (6, 12), (12, 19), (19, 25), (25, 38), (38, 999)): s(f'MESH {lo:g} to {hi:g} mm', (M >= lo) & (M < hi))
            for q in (12, 19, 25): s(f'flag 7 and MESH {q} mm or more', (F > 0) & (M >= q)); s(f'MESH {q} mm or more', M >= q)
