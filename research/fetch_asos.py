import json, urllib.request, urllib.parse, os, sys, concurrent.futures as cf, time
OUT = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
os.makedirs(OUT + '/asos', exist_ok=True)
nets = ['WA_ASOS','OR_ASOS','ID_ASOS']
meta = {}
for n in nets:
    d = json.load(urllib.request.urlopen(f'https://mesonet.agron.iastate.edu/geojson/network/{n}.geojson', timeout=60))
    for f in d['features']:
        p = f['properties']; c = f['geometry']['coordinates']
        meta[p['sid']] = {'name': p['sname'], 'lon': c[0], 'lat': c[1], 'elev': p.get('elevation')}
want = ['SEA','OLM','BLI','GEG','YKM','PSC','ALW','PDT','EPH','BOI','PDX','SLE','EUG','MFR','RDM','BKE','LWS','PUW','HQM','CLS','KLS','S06','GRF','TIW','ELN','MWH','PWT','BFI','HIO','UAO','LGD','MYL','SMN','BNO','CNO','EAT','OTH']
meta = {k: v for k, v in meta.items() if k in want}
json.dump(meta, open(f'{OUT}/stations.json', 'w'), indent=1)
print('stations in network list:', sorted(meta))
months = [('2025-05-01','2025-06-01'),('2025-06-01','2025-07-01'),('2025-07-01','2025-08-01'),('2025-08-01','2025-09-01'),('2025-09-01','2025-10-01'),('2025-10-01','2025-11-01'),('2025-11-01','2025-12-01')]
def grab(args):
    st, a, b = args
    fn = f'{OUT}/asos/{st}_{a}.csv'
    if os.path.exists(fn) and os.path.getsize(fn) > 200: return (st, a, 'cached')
    q = urllib.parse.urlencode([('station', st), ('vars','pres1'), ('vars','sknt'), ('vars','drct'), ('vars','gust_sknt'),
        ('sts', a+'T00:00Z'), ('ets', b+'T00:00Z'), ('sample','1min'), ('what','download'), ('tz','UTC')])
    for t in range(3):
        try:
            data = urllib.request.urlopen('https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py?'+q, timeout=180).read()
            open(fn, 'wb').write(data); return (st, a, len(data))
        except Exception as e:
            time.sleep(3)
    return (st, a, 'FAIL')
jobs = [(st, a, b) for st in sorted(meta) for a, b in months]
with cf.ThreadPoolExecutor(4) as ex:
    for r in ex.map(grab, jobs):
        print(r, flush=True)
print('DONE')
