"""The station history for the tests in Puerto Rico and the Virgin Islands, for the scripts of research/hawaii/ with WW_AREA=puertorico.

    WW_AREA=puertorico python research/puertorico/data.py DIR GAUGES         one request at a time (IEM); goes on where it stopped
GAUGES: dcp.json (sites), p_YYYYMM.csv (hourlyprecip), raw/YYYYMMDD.csv (hads.py), wx_YYYY.csv, tw_YYYY.csv (asos.py). DIR: gauges.json (the airports and their hours), real.json (the rain gauges NOAA's live feed carries), minute.json (the minute each sends)."""
import sys, os, json, time, csv, io, collections, statistics, datetime as dt, urllib.request as u; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'hawaii')); import gauges50 as g
IEM = 'https://mesonet.agron.iastate.edu'; d, w = sys.argv[1:3]; os.makedirs(w + '/raw', exist_ok=True)
def get(q, f=None):
    if f and os.path.exists(f): return
    for k in range(5):
        try:
            b = u.urlopen(u.Request(q, headers={'User-Agent': 'weather-research'}), timeout=150).read(); time.sleep(1.2)
            if f: open(f, 'wb').write(b)
            return b
        except Exception as e: print(q[:90], str(e)[:60], flush=True); time.sleep(20 * (k + 1))
F = [f for n in ('PR_DCP', 'VI_DCP') for f in json.loads(get(f'{IEM}/geojson/network/{n}.geojson'))['features']]; json.dump({'features': F}, open(w + '/dcp.json', 'w'))
last = collections.defaultdict(set); t = collections.defaultdict(set)
for s in ('PR', 'VI'):
    for l in get(f'https://hads.ncep.noaa.gov/nexhads2/servlet/DecodedData?sinceday=1&hsa=nil&state={s}&nesdis_ids=nil&of=1').decode(errors='replace').splitlines():
        q = l.split('|')
        if len(q) >= 5: t[q[2]].add(q[1]); last[q[1]].add(q[3]) if q[2] == 'PC' else None
real = sorted(t['PC']); json.dump(real, open(d + '/real.json', 'w')); json.dump({i: statistics.mode(int(x[-2:]) for x in last[i]) if len({x[-2:] for x in last[i]}) == 1 else 0 for i in real}, open(d + '/minute.json', 'w')); print('live:', len(real), 'rain gauges,', len(t['TA']), 'thermometers', flush=True)
A = {f['properties']['sid']: f['geometry']['coordinates'][:2] for n in g.NET for f in json.loads(get(f'{IEM}/geojson/network/{n}.geojson'))['features']}; ids = '&'.join('station=' + i for i in A)
for y in (2024, 2025, 2026):
    for n, x in (('wx', 'data=wxcodes'), ('tw', 'data=tmpf&data=dwpf&data=sknt')): get(f'{IEM}/cgi-bin/request/asos.py?{ids}&{x}&year1={y}&month1=1&day1=1&year2={y + 1}&month2=1&day2=1&tz=Etc/UTC&format=onlycomma&missing=empty&report_type=3&report_type=4', f'{w}/{n}_{y}.csv')
M = [(y, m) for y in (2024, 2025, 2026) for m in range(1, 13) if (y, m) >= (2024, 10)]; p = collections.defaultdict(dict); B = [f['properties']['sid'] for f in F]
for y, m in M:
    y2, m2 = (y + 1, 1) if m == 12 else (y, m + 1); T = f'year1={y}&month1={m}&day1=1&year2={y2}&month2={m2}&day2=1&tz=UTC&lalo=0&st=0'
    for n in g.NET:
        s = [i for i in A if i.startswith('TJ' if n[:2] == 'PR' else 'TI')]; f = f'{w}/a_{n}_{y}{m:02d}.csv'; get(f"{IEM}/cgi-bin/request/hourlyprecip.py?network={n}&{'&'.join('station=' + i for i in s)}&{T}", f)
        for r in csv.reader(open(f)): 
            if len(r) == 4 and r[0] in A: p[r[0]][r[2][:13]] = r[3]
    f = f'{w}/p_{y}{m:02d}.csv'
    if not os.path.exists(f):
        o = ''
        for n in ('PR_DCP', 'VI_DCP'): s = [i for i in B if i.endswith('P4' if n[:2] == 'PR' else 'V3')]; o += get(f"{IEM}/cgi-bin/request/hourlyprecip.py?network={n}&{'&'.join('station=' + i for i in s)}&{T}").decode()
        open(f, 'w').write(o)
    print(y, m, sum(1 for _ in open(f)), flush=True)
json.dump({'st': A, 'p': p}, open(d + '/gauges.json', 'w')); print({k: len(v) for k, v in p.items()})
D = sorted({c.date() for s in ('fifty', 'devg', 'final', 'last') for c in g.SETS[s]}); keep = sorted(set(real) | t['TA'])
for x in D:
    f = f'{w}/raw/{x:%Y%m%d}.csv'
    if os.path.exists(f): continue
    o = {0: get(f"{IEM}/cgi-bin/request/hads.py?network=PR_DCP&{'&'.join('stations=' + i for i in keep)}&sts={x - dt.timedelta(days=1)}T20:00Z&ets={x + dt.timedelta(days=1)}T00:00Z&what=txt&delim=comma")}; time.sleep(2)
    R = [r for b in o.values() if b for r in csv.DictReader(io.StringIO(b.decode()))]; c = sorted({k for r in R for k in r if k}, key=lambda k: (k != 'station', k != 'utc_valid', k)); W = csv.DictWriter(open(f, 'w'), c, restval='', extrasaction='ignore'); W.writeheader(); W.writerows(R)
print('done')
