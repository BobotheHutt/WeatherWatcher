"""Which of NOAA's Alaska products show the precipitation the airports report, at any strength? python research/hawaii/alaska2.py 2026-12-24 2026-12-25 [HOURS APART] ; also a picture: ... OUT.png"""
import sys, re, csv, io, json, gzip, datetime as dt, concurrent.futures as cf, multiprocessing as mp, numpy as np; from first import s3, MR; from sees import iem, IEM
A = {'PAIH': (59.4603, -146.3031), 'PAHG': (60.7259, -151.3514), 'PAPD': (65.0351, -147.5014), 'PACG': (56.8525, -135.5292), 'PAKC': (58.6794, -156.6294), 'PABC': (60.7919, -161.8764), 'PAEC': (64.5114, -165.2950)}
P = {'MergedReflectivityQCComposite_00.50': (10, 0), 'MergedReflectivityComposite_00.50': (10, 0), 'PrecipFlag_00.00': (.5,), 'PrecipRate_00.00': (.01,), 'RadarOnly_QPE_01H_00.00': (.01,), 'MultiSensor_QPE_01H_Pass1_00.00': (.01, .1), 'MultiSensor_QPE_01H_Pass2_00.00': (.01, .1), 'GaugeCorr_QPE_01H_00.00': (.01,)}


def grid(a):
    import pygrib; p, t = a
    for d in (0, 1, 2, 3, 4):
        u = t + dt.timedelta(minutes=d); K = re.findall(r'<Key>([^<]+)</Key>', s3(f'{MR}?list-type=2&max-keys=2&prefix=ALASKA/{p}/{u:%Y%m%d}/MRMS_{p}_{u:%Y%m%d-%H%M}').decode())
        if K: m = pygrib.fromstring(gzip.decompress(s3(MR + K[0]))); return np.asarray(m.values, np.float32)


def at(a):
    p, t, S = a; v = grid((p, t))
    if v is None: return p, t, None
    o = {}
    for s, (lo, la) in S.items():
        i, j = round((72 - la) / .01), round((lo + 176) / .01)
        if 25 <= i < 2175 and 25 <= j < 4975: b = v[i - 9:i + 10, j - 18:j + 19]; o[s] = float(np.sort(b.ravel())[-3]), float(v[i, j])
    return p, t, o


if __name__ == '__main__':
    D = [dt.datetime.fromisoformat(x) for x in sys.argv[1:3]]; step = int(sys.argv[3]) if len(sys.argv) > 3 else 6; ST = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(iem(f'{IEM}/geojson/network/AK_ASOS.geojson'))['features']}; ids = list(ST); T = [D[0] + dt.timedelta(hours=h) for h in range(1, 24 * ((D[1] - D[0]).days + 1), step)]; e = D[1] + dt.timedelta(days=1); W = {}
    for k in range(0, len(ids), 80):
        for q in csv.DictReader(io.StringIO(iem(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in ids[k:k + 80])}&data=wxcodes&year1={D[0].year}&month1={D[0].month}&day1={D[0].day}&year2={e.year}&month2={e.month}&day2={e.day}&tz=UTC&format=onlycomma&report_type=3&missing=empty"))):
            t = dt.datetime.fromisoformat(q['valid']); h = (t + dt.timedelta(minutes=30)).replace(minute=0)
            if h in T and abs((t - h).total_seconds()) <= 900: W[q['station'], h] = bool(re.search('RA|DZ|SN|PL|UP|SG', q['wxcodes'] or ''))
    km = lambda s: min(np.hypot(a - ST[s][1], (b - ST[s][0]) * np.cos(np.radians(ST[s][1]))) for a, b in A.values()) * 111.2; print('reports', len(W), 'with precipitation', sum(W.values()))
    with cf.ProcessPoolExecutor(4, mp.get_context('fork')) as ex: G = {(p, t): o for p, t, o in ex.map(at, [(p, t, ST) for p in P for t in T])}
    for p, TH in P.items():
        for th in TH:
            ln = ''
            for a, b in ((0, 120), (120, 230), (230, 9999)):
                f = [[], []]
                for (s, h), w in W.items():
                    g = G.get((p, h))
                    if g and s in g and a <= km(s) < b: f[w].append(g[s][0] >= th if th else g[s][0] > 0)
                ln += f' | {a}-{b if b < 9999 else "+"} km: {100 * np.mean(f[1]) if f[1] else float("nan"):3.0f}% of {len(f[1])}, dry {100 * np.mean(f[0]) if f[0] else float("nan"):3.0f}%'
            print(f'{p[:32]:32s} >= {th:<5}{ln}')
