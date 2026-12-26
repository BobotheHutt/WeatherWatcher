"""Alaska: NOAA's combined radar and the Weather Service's echo of the nearest radar (N0B) on the same airport reports, by how far the radar is. python research/hawaii/alaska.py 2026-12-23 2026-12-25 [N]"""
import sys, re, csv, io, json, gzip, datetime as dt, concurrent.futures as cf, multiprocessing as mp, numpy as np; from first import s3, MR; from sees import iem, IEM; import official as O, own
A = {'PAIH': (59.4603, -146.3031), 'PAHG': (60.7259, -151.3514), 'PAPD': (65.0351, -147.5014), 'PACG': (56.8525, -135.5292), 'PAKC': (58.6794, -156.6294), 'PABC': (60.7919, -161.8764), 'PAEC': (64.5114, -165.2950)}
own.R.clear(); own.R.update(A); O.ID.update({k: k[1:] for k in A}); P = 'MergedReflectivityQCComposite_00.50'


def go(a):
    import pygrib; s, t, w, (lo, la) = a; r = min(A, key=lambda q: np.hypot(A[q][0] - la, (A[q][1] - lo) * np.cos(np.radians(la)))); d = 111.2 * np.hypot(A[r][0] - la, (A[r][1] - lo) * np.cos(np.radians(la))); o = {'km': d}
    u = min(M, key=lambda q: abs(q - t)); m = pygrib.fromstring(gzip.decompress(s3(MR + M[u]))); v = np.asarray(m.values, np.float32); q = m.iDirectionIncrementInDegrees; i, j = round((m.latitudeOfFirstGridPointInDegrees - la) / q), round((lo - ((m.longitudeOfFirstGridPointInDegrees + 180) % 360 - 180)) / q)
    if abs(u - t) <= dt.timedelta(minutes=4) and 25 <= i < v.shape[0] - 25 and 25 <= j < v.shape[1] - 25: Y, X = np.mgrid[-24:25, -24:25] * q * 111.2; b = v[i - 24:i + 25, j - 24:j + 25][np.hypot(Y, X * np.cos(np.radians(la))) <= 10]; o['mrms'] = float(np.sort(b)[-3]); o['cov'] = bool(v[i, j] > -998)
    K = KS[r]
    if d < 230 and K:
        u = min(K, key=lambda x: abs(x - t))
        if abs(u - t) <= dt.timedelta(minutes=8):
            try: o['n0b'] = O.near(O.read(K[u]), r, la, lo, 10)
            except Exception as e: o['err'] = str(e)[:60]
    return a[2], o


if __name__ == '__main__':
    import pygrib
    for r in ('CONUS', 'ALASKA', 'HAWAII', 'CARIB'): k = re.findall(r'<Key>([^<]+)</Key>', s3(f'{MR}?list-type=2&max-keys=1&prefix={r}/{P}/20261225/').decode())[0]; m = pygrib.fromstring(gzip.decompress(s3(MR + k))); print(f'{r:7s} grid {m.values.shape}, spacing {m.iDirectionIncrementInDegrees} degrees, first {m.latitudeOfFirstGridPointInDegrees:.3f} N {(m.longitudeOfFirstGridPointInDegrees + 180) % 360 - 180:.3f}')
    D = [dt.datetime.fromisoformat(x) for x in sys.argv[1:3]]; N = int(sys.argv[3]) if len(sys.argv) > 3 else 60; ST = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(iem(f'{IEM}/geojson/network/AK_ASOS.geojson'))['features']}; ids = list(ST); e = D[1] + dt.timedelta(days=1); W = []
    for k in range(0, len(ids), 80):
        for q in csv.DictReader(io.StringIO(iem(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in ids[k:k + 80])}&data=wxcodes&year1={D[0].year}&month1={D[0].month}&day1={D[0].day}&year2={e.year}&month2={e.month}&day2={e.day}&tz=UTC&format=onlycomma&report_type=3&missing=empty"))): W.append((q['station'], dt.datetime.fromisoformat(q['valid']), bool(re.search('RA|DZ|SN|PL|UP|SG', q['wxcodes'] or '')), ST[q['station']]))
    days = [D[0] + dt.timedelta(days=i) for i in range((D[1] - D[0]).days + 1)]; M = {}
    for d in days: M.update({dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S'): k for k in re.findall(r'<Key>([^<]+)</Key>', s3(f'{MR}?list-type=2&max-keys=1000&prefix=ALASKA/{P}/{d:%Y%m%d}/').decode())})
    KS = {r: {} for r in A}
    for r in A:
        for d in days: KS[r].update(O.keys(r, 'N0B', d))
    near = lambda w: min(np.hypot(A[q][0] - w[3][1], (A[q][1] - w[3][0]) * np.cos(np.radians(w[3][1]))) for q in A) * 111.2; W = [w for w in W if near(w) < 400]; wet, dry = [w for w in W if w[2]], [w for w in W if not w[2]]; pick = wet[::max(1, len(wet) // N)] + dry[::max(1, len(dry) // N)]
    with cf.ProcessPoolExecutor(4, mp.get_context('fork')) as ex: R = list(ex.map(go, pick))
    for a, b in ((0, 60), (60, 120), (120, 230), (230, 400)):
        for w in (True, False):
            q = [o for x, o in R if x == w and a <= o['km'] < b]; f = lambda n: (lambda v: f'{100 * np.mean([x >= 10 for x in v]):3.0f}% of {len(v)}' if v else '-')([o[n] for o in q if n in o]); print(f"{a:3d} to {b} km from a radar, {'precipitation' if w else 'none'} reported: combined {f('mrms')} | the radar itself {f('n0b')}")
