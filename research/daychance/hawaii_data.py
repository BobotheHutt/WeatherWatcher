"""Hawaii's station history for get.py, score.py and later.py, as research/puertorico/data.py makes Puerto Rico's.

    WW_AREA=hawaii python research/daychance/hawaii_data.py DIR GAUGES SET[,SET]         one request at a time (IEM); goes on where it stopped"""
import sys, os, json, time, csv, collections, statistics, datetime as dt, urllib.request as u; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'hawaii')); d, w, sets = sys.argv[1:4]; import gauges50 as g
IEM = 'https://mesonet.agron.iastate.edu'; os.makedirs(w + '/raw', exist_ok=True); os.makedirs(d, exist_ok=True)
def get(q, f=None):
    if f and os.path.exists(f): return
    for k in range(5):
        try:
            b = u.urlopen(u.Request(q, headers={'User-Agent': 'weather-research'}), timeout=150).read(); time.sleep(1.)
            if f: open(f + '.t', 'wb').write(b); os.replace(f + '.t', f)
            return b
        except Exception as e: print(q[:90], str(e)[:60], flush=True); time.sleep(15 * (k + 1))
    raise SystemExit('no answer: ' + q[:90])
F = json.loads(get(f'{IEM}/geojson/network/HI_DCP.geojson'))['features']; json.dump({'features': F}, open(w + '/dcp.json', 'w')); last, t = collections.defaultdict(set), collections.defaultdict(set)
for l in get('https://hads.ncep.noaa.gov/nexhads2/servlet/DecodedData?sinceday=1&hsa=nil&state=HI&nesdis_ids=nil&of=1').decode(errors='replace').splitlines():
    q = [x.strip() for x in l.split('|')]                 # one gauge's name comes with spaces after it, which no address may hold
    if len(q) >= 5: t[q[2]].add(q[1]); last[q[1]].add(q[3]) if q[2] == 'PC' else None
real = sorted(t['PC']); json.dump(real, open(d + '/real.json', 'w')); json.dump({i: statistics.mode(int(x[-2:]) for x in last[i]) if len({x[-2:] for x in last[i]}) == 1 else 0 for i in real}, open(d + '/minute.json', 'w'))
A = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(get(f'{IEM}/geojson/network/HI_ASOS.geojson'))['features']}; ids = '&'.join('station=' + i for i in A)
if not os.path.exists(d + '/gauges.json'): json.dump({'st': A, 'p': {}}, open(d + '/gauges.json', 'w'))
print('live:', len(real), 'rain gauges;', len(A), 'airports', flush=True)
for y in (2024, 2025, 2026): get(f'{IEM}/cgi-bin/request/asos.py?{ids}&data=wxcodes&year1={y}&month1=1&day1=1&year2={y + 1}&month2=1&day2=1&tz=Etc/UTC&format=onlycomma&missing=empty&report_type=3&report_type=4', f'{w}/wx_{y}.csv')
B = [i for i in g.dcp(w) if i not in A]; p = collections.defaultdict(dict)
for y, m in [(y, m) for y in (2024, 2025, 2026) for m in range(1, 13) if (y, m) >= (2024, 11)]:
    y2, m2 = (y + 1, 1) if m == 12 else (y, m + 1); T = f'year1={y}&month1={m}&day1=1&year2={y2}&month2={m2}&day2=1&tz=UTC&lalo=0&st=0'; f = f'{w}/a_{y}{m:02d}.csv'; get(f'{IEM}/cgi-bin/request/hourlyprecip.py?network=HI_ASOS&{ids}&{T}', f)
    for r in csv.reader(open(f)):
        if len(r) == 4 and r[0] in A: p[r[0]][r[2][:13]] = r[3]
    get(f"{IEM}/cgi-bin/request/hourlyprecip.py?network=HI_DCP&{'&'.join('station=' + i for i in B)}&{T}", f'{w}/p_{y}{m:02d}.csv'); print(y, m, flush=True)
json.dump({'st': A, 'p': p}, open(d + '/gauges.json', 'w')); print('hours', {k: len(v) for k, v in p.items()}, flush=True)
for x in sorted({c.date() for s in sets.split(',') for c in g.SETS[s]}):
    get(f"{IEM}/cgi-bin/request/hads.py?network=HI_DCP&{'&'.join('stations=' + i for i in real)}&sts={x - dt.timedelta(days=1)}T20:00Z&ets={x + dt.timedelta(days=1)}T00:00Z&what=txt&delim=comma", f'{w}/raw/{x:%Y%m%d}.csv')
print('done')
