"""NOAA's combined radar for Hawaii on the very reports official.py uses. python research/hawaii/both.py 2026-12-24 2026-12-25 [N]"""
import sys, re, csv, io, json, gzip, datetime as dt, concurrent.futures as cf, multiprocessing as mp, numpy as np; from first import s3, MR; from sees import iem, IEM
P = 'MergedReflectivityQCComposite_00.50'


def near(a):
    import pygrib; s, t, w, (lo, la), K = a; u = min(K, key=lambda q: abs(q - t))
    if abs(u - t) > dt.timedelta(minutes=4): return None
    m = pygrib.fromstring(gzip.decompress(s3(MR + K[u]))); v = np.asarray(m.values, np.float32); q = m.iDirectionIncrementInDegrees; i, j = round((m.latitudeOfFirstGridPointInDegrees - la) / q), round((lo - ((m.longitudeOfFirstGridPointInDegrees + 180) % 360 - 180)) / q)      # Hawaii's grid is 0.005 degrees, the others 0.01
    Y, X = np.mgrid[-24:25, -24:25] * q * 111.2; b = v[i - 24:i + 25, j - 24:j + 25]; o = [float(np.sort(b[np.hypot(Y, X * np.cos(np.radians(la))) <= r])[-3]) for r in (3, 10)]; f = lambda a, c: round(a / q); return s, t, w, o, 100 * float((v[f(3.5, 0):f(7.3, 0), f(3.5, 0):f(9.4, 0)] >= 10).mean())


if __name__ == '__main__':
    D = [dt.datetime.fromisoformat(x) for x in sys.argv[1:3]]; N = int(sys.argv[3]) if len(sys.argv) > 3 else 40; ST = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(iem(f'{IEM}/geojson/network/HI_ASOS.geojson'))['features'] if f['properties']['sid'] != 'PMDY'}; e = D[1] + dt.timedelta(days=1); W = []
    for q in csv.DictReader(io.StringIO(iem(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in ST)}&data=wxcodes&year1={D[0].year}&month1={D[0].month}&day1={D[0].day}&year2={e.year}&month2={e.month}&day2={e.day}&tz=UTC&format=onlycomma&report_type=3&report_type=4&missing=empty"))): W.append((q['station'], dt.datetime.fromisoformat(q['valid']), bool(re.search('RA|DZ|TS', q['wxcodes'] or '')) and 'VC' not in q['wxcodes']))
    K = {}
    for i in range((D[1] - D[0]).days + 1):
        d = D[0] + dt.timedelta(days=i); K.update({dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S'): k for k in re.findall(r'<Key>([^<]+)</Key>', s3(f'{MR}?list-type=2&max-keys=1000&prefix=HAWAII/{P}/{d:%Y%m%d}/').decode())})
    wet, dry = [w for w in W if w[2]], [w for w in W if not w[2]]; pick = wet[::max(1, len(wet) // N)] + dry[::max(1, len(dry) // N)]
    with cf.ProcessPoolExecutor(4, mp.get_context('fork')) as ex: O = [o for o in ex.map(near, [(*w, ST[w[0]], K) for w in pick]) if o]
    for th in (10, 20): f = lambda w, i: [o[3][i] >= th for o in O if o[2] == w]; print(f'NOAA combined, {th} dBZ: rain reported ({len(f(1, 0))}): within 3 km {100 * np.mean(f(1, 0)):.0f}%, 10 km {100 * np.mean(f(1, 1)):.0f}% | none ({len(f(0, 0))}): {100 * np.mean(f(0, 0)):.0f}%, {100 * np.mean(f(0, 1)):.0f}%')
    print('drawn over the islands, by time:', [(o[1].strftime('%d %H:%M'), round(o[4], 2)) for o in sorted(O, key=lambda o: o[1])][::7])
