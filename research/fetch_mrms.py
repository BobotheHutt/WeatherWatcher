import sys, os, re, urllib.request, datetime as dt, numpy as np, multiprocessing as mp, xml.etree.ElementTree as ET
import pygrib, gzip
OUT = os.path.join(os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')), 'mrms')
os.makedirs(OUT, exist_ok=True)
SET = sys.argv[1] if len(sys.argv) > 1 else 'dev'   # dev = 8th and 22nd of each month (tuning); A = 15th (held out)
BASE = 'https://noaa-mrms-pds.s3.amazonaws.com'
PFX = 'CONUS/MergedReflectivityQCComposite_00.50/'
NS = {'s': 'http://s3.amazonaws.com/doc/2006-03-01/'}
def list_day(d):
    keys = []; tok = None
    while True:
        u = f"{BASE}/?list-type=2&prefix={PFX}{d:%Y%m%d}/&max-keys=1000" + (f"&continuation-token={urllib.parse.quote(tok)}" if tok else '')
        r = ET.fromstring(urllib.request.urlopen(u, timeout=60).read())
        keys += [c.find('s:Key', NS).text for c in r.findall('s:Contents', NS)]
        t = r.find('s:NextContinuationToken', NS)
        if t is None: break
        tok = t.text
    return keys
import urllib.parse
def ktime(k):
    m = re.search(r'_(\d{8})-(\d{6})\.grib2', k); return dt.datetime.strptime(m.group(1)+m.group(2), '%Y%m%d%H%M%S')
def job(args):
    key, mark = args
    fn = f"{OUT}/{mark:%Y%m%d%H%M}"
    if os.path.exists(fn + '_4.npy'): return mark, 'cached'
    try:
        raw = gzip.decompress(urllib.request.urlopen(f"{BASE}/{key}", timeout=120).read())
        m = pygrib.fromstring(raw); v = np.ma.filled(m.values, 0).astype(np.float32); v[v < 0] = 0; v = np.clip(v, 0, 95)
        np.save(fn + '_2.npy', np.rint(v.reshape(1750, 2, 3500, 2).max(axis=(1, 3))).astype(np.uint8))
        np.save(fn + '_4.npy', np.rint(v.reshape(875, 4, 1750, 4).max(axis=(1, 3))).astype(np.uint8))
        return mark, 'ok'
    except Exception as e:
        return mark, 'FAIL ' + str(e)[:60]
if __name__ == '__main__':
    dates = [dt.date(2025, mth, day) for mth in range(1, 13) for day in ((8, 22) if SET == 'dev' else (15,))]
    jobs = []
    for d in dates:
        keys = list_day(d); kt = [(ktime(k), k) for k in keys]
        for step in range(0, 38 if SET == 'dev' else 39):
            mark = dt.datetime(d.year, d.month, d.day, 20, 50) + dt.timedelta(minutes=5 * step)
            best = min(kt, key=lambda z: abs((z[0] - mark).total_seconds()))
            if abs((best[0] - mark).total_seconds()) <= 150: jobs.append((best[1], mark))
        print(d, 'files', len(keys), flush=True)
    print('frames to fetch', len(jobs), flush=True)
    with mp.Pool(6) as p:
        n = 0; bad = 0
        for mark, st in p.imap_unordered(job, jobs, chunksize=2):
            n += 1; bad += st.startswith('FAIL')
            if n % 100 == 0 or st.startswith('FAIL'): print(n, mark, st, flush=True)
    print('DONE frames', n, 'failed', bad, flush=True)
