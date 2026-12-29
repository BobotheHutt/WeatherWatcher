"""The last night of the forecast (docs/RESEARCH.md section 90): the NBM's values of it at airports, and what those reported. Nothing is fitted here.

    python3 research/lastnight/fetch.py DIR nbm co|ak|hi|pr | obs co|ak|hi|pr
The longest the site ever looks: T = 21 UTC, the NBM run of 18 UTC, the last day the eighth (from 6 AM, 7 days ahead) and its night, 174 to 186 hours after the run. The 15th of each month from January 2025 to December 2026; Alaska, Hawaii and Puerto Rico,
with few airports, also the 1st, 8th and 22nd. Writes DIR/nbm_DOM.json (date -> station -> values) and DIR/obs_DOM.csv."""
import sys, os, re, json, csv, io, time, urllib.request, datetime as dt, concurrent.futures as cf
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline'))
D, what, dom = sys.argv[1:4]; HERE = os.path.dirname(os.path.abspath(__file__)); P = os.path.join(HERE, '..', '..', 'pipeline')
DAYS = [d for d in (dt.datetime(y, m, k, 18) for y in (2025, 2026) for m in range(1, 13) for k in ((15,) if dom == 'co' else (1, 8, 15, 22))) if d < dt.datetime(2026, 12, 20)]
IEM = 'https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?data=tmpf&data=p01i&data=wxcodes&tz=UTC&format=onlycomma&latlon=yes&missing=M&trace=0.0001&report_type=3'


def get(u, r=None, tries=9):
    for k in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={'Range': r} if r else {}), timeout=150).read()
        except Exception as e:
            if k == tries - 1 or '404' in str(e): raise
            time.sleep(5 * (k + 1))


def obs():
    f = f'{D}/obs_{dom}.csv'; have = {l.split(',')[1][:10] for l in open(f)} if os.path.exists(f) else set(); out = open(f, 'a'); n = len(have)      # goes on where it stopped
    if dom == 'co':
        S = [s[0] for s in json.load(open(P + '/days13.json'))['mos']['stations']][::6]; who = '&'.join('station=' + (s[1:] if len(s) == 4 and s[0] == 'K' else s) for s in S)
        J = [(who, d + dt.timedelta(days=7), d + dt.timedelta(days=9)) for d in DAYS]
    else: J = [(f'network={dom.upper()}_ASOS', d + dt.timedelta(days=7), d + dt.timedelta(days=9)) for d in DAYS]
    J = [j for j in J if f'{j[1] + dt.timedelta(days=1):%Y-%m-%d}' not in have]
    def one(j): w, a, b = j; return get(f'{IEM}&{w}&year1={a.year}&month1={a.month}&day1={a.day}&year2={b.year}&month2={b.month}&day2={b.day}').decode()
    with cf.ThreadPoolExecutor(2) as ex:
        for t in ex.map(one, J): L = t.splitlines(); out.write('\n'.join(L if not n else L[1:]) + '\n'); n += 1
    out.close(); print(dom, n, 'nights,', sum(1 for _ in open(f)), 'reports')


def nbm():
    import numpy as np, pygrib
    S = {}
    for r in csv.DictReader(open(f'{D}/obs_{dom}.csv')): S[r['station']] = (float(r['lat']), float(r['lon']))
    ids = sorted(S); la0, lo0 = np.array([S[i] for i in ids]).T; near = {}
    want = [('t', h, f':TMP:2 m above ground:{h} hour fcst:$') for h in range(162, 193, 3)] + [('n', h, f':TMIN:2 m above ground:{h - 12}-{h} hour min fcst:$') for h in (162, 186)] \
        + [('p6', h, f':APCP:surface:{h - 6}-{h} hour acc fcst:prob >0.254') for h in (162, 168, 174, 180, 186, 192)] + [('p12', h, f':APCP:surface:{h - 12}-{h} hour acc fcst:prob >0.254') for h in (174, 180, 186, 192)]
    from scipy.spatial import cKDTree
    def at(m):
        k = (m['Ni'] if m.valid_key('Ni') else 0, m['Nj'] if m.valid_key('Nj') else 0, m['latitudeOfFirstGridPointInDegrees'])
        if k not in near:
            la, lo = m.latlons(); xyz = lambda a, o: np.column_stack([np.cos(np.radians(a)) * np.cos(np.radians(o)), np.cos(np.radians(a)) * np.sin(np.radians(o)), np.sin(np.radians(a))]); near[k] = cKDTree(xyz(la.ravel(), lo.ravel())).query(xyz(la0, lo0))[1]
        return np.ma.filled(np.ma.asarray(m.values, float), np.nan).ravel()[near[k]]
    def day(d):
        o = {}
        for h in sorted({w[1] for w in want}):
            u = f'https://noaa-nbm-grib2-pds.s3.amazonaws.com/blend.{d:%Y%m%d}/18/core/blend.t18z.core.f{h:03d}.{dom}.grib2'
            try: L = get(u + '.idx').decode().splitlines()
            except Exception: continue
            for n, k, rx in want:
                if k != h: continue
                i = next((i for i, l in enumerate(L) if re.search(rx, l)), None)
                if i is None: continue
                a = L[i].split(':')[1]; b = str(int(L[i + 1].split(':')[1]) - 1) if i + 1 < len(L) else ''; o[f'{n}{h}'] = get(u, f'bytes={a}-{b}')
        return d, o
    out = {}
    with cf.ThreadPoolExecutor(6) as ex:
        for d, o in ex.map(day, DAYS):
            v = {k: at(pygrib.fromstring(b)) for k, b in o.items()}; out[f'{d:%Y-%m-%d}'] = {k: [None if x != x else round(float(x), 2) for x in y] for k, y in v.items()}
    json.dump({'ids': ids, 'at': [S[i] for i in ids], 'days': out}, open(f'{D}/nbm_{dom}.json', 'w')); print(dom, len(out), 'runs,', {k: sum(k in q for q in out.values()) for k in ('t186', 'n186', 'p6186', 'p12186', 'p6192')})


{'obs': obs, 'nbm': nbm}[what]()
