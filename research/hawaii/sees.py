"""Do NOAA's radar feeds for Hawaii, Alaska and Puerto Rico show the precipitation the airports report? python research/hawaii/sees.py 2026-12-25 3 [REGION...]
At every hour of the days before the date: of the routine reports with precipitation, how many have an echo of 10 dBZ or more within about 10 km, and of those without, how many have none; for the feed NOAA has cleaned
(QC) and the one it has not. The lower 48 the same way (a sample of states), for comparison."""
import sys, time, re, gzip, csv, io, json, datetime as dt, concurrent.futures as cf, numpy as np; from first import s3, MR
A = {'HAWAII': ('HI_ASOS',), 'ALASKA': ('AK_ASOS',), 'CARIB': ('PR_ASOS', 'VI_ASOS'), 'CONUS': ('WA_ASOS', 'MI_ASOS', 'NY_ASOS', 'GA_ASOS')}; P = ('MergedReflectivityQCComposite_00.50', 'MergedReflectivityComposite_00.50'); IEM = 'https://mesonet.agron.iastate.edu'


def iem(u):                                                   # the report server asks for no more than about a request a second
    for k in range(5):
        time.sleep(1.5 + 6 * k)
        try: return s3(u).decode()
        except Exception as e: err = e
    raise err


def grid(r, p, t):
    import pygrib
    for d in (0, 1, 2, 3):
        u = t + dt.timedelta(minutes=d); K = re.findall(r'<Key>([^<]+)</Key>', s3(f'{MR}?list-type=2&max-keys=2&prefix={r}/{p}/{u:%Y%m%d}/MRMS_{p}_{u:%Y%m%d-%H%M}').decode())
        if K: m = pygrib.fromstring(gzip.decompress(s3(MR + K[0]))); return np.asarray(m.values, np.float32), m.latitudeOfFirstGridPointInDegrees, (m.longitudeOfFirstGridPointInDegrees + 180) % 360 - 180, m.iDirectionIncrementInDegrees      # Hawaii's is 0.005, the others 0.01


def main(end, n, only=None):
    e = dt.datetime.fromisoformat(end); H = [e - dt.timedelta(hours=h) for h in range(0, 24 * n, 4)]
    for r, nets in A.items():
        if only and r not in only: continue
        st = {f['properties']['sid']: f['geometry']['coordinates'][:2] for q in nets for f in json.loads(iem(f'{IEM}/geojson/network/{q}.geojson'))['features']}; ids = list(st); W = {}; a, b = H[-1] - dt.timedelta(hours=1), H[0] + dt.timedelta(days=1)
        for k in range(0, len(ids), 80):
            for x in csv.DictReader(io.StringIO(iem(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in ids[k:k + 80])}&data=wxcodes&year1={a.year}&month1={a.month}&day1={a.day}&year2={b.year}&month2={b.month}&day2={b.day}&tz=UTC&format=onlycomma&report_type=3&report_type=4&missing=empty"))):
                t = dt.datetime.fromisoformat(x['valid']); h = (t + dt.timedelta(minutes=30)).replace(minute=0); q = abs((t - h).total_seconds())
                if q <= 600 and q < W.get((x['station'], h), (9e9,))[0]: W[x['station'], h] = q, bool(re.search('RA|SN|DZ|PL|UP|SG|GS', x['wxcodes'] or ''))
        with cf.ThreadPoolExecutor(6) as ex: G = dict(zip([(p, h) for p in P for h in H], ex.map(lambda k: grid(r, *k), [(p, h) for p in P for h in H])))
        for p in P:
            wet, dry = [], []
            for (s, h), (_, w) in W.items():
                g = G.get((p, h))
                if g is None: continue
                v, la, lo, q = g; n = round(.1 / q); i, j = round((la - st[s][1]) / q), round((st[s][0] - lo) / q)
                if not (n <= i < v.shape[0] - n and n <= j < v.shape[1] - n) or v[i, j] <= -998: continue
                (wet if w else dry).append(v[i - n:i + n + 1, j - n:j + n + 1].max() >= 10)
            print(f"{r:7s} {'cleaned' if 'QC' in p else 'raw':8s} reports with precipitation {len(wet):4d}: echo near {100 * np.mean(wet) if wet else float('nan'):3.0f}% | without {len(dry):5d}: echo near {100 * np.mean(dry) if dry else float('nan'):3.0f}%", flush=True)


if __name__ == '__main__': main(sys.argv[1], int(sys.argv[2]), sys.argv[3:])
