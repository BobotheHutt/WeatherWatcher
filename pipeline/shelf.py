"""What the gatherer saved (pipeline/gather.py), read by the forecast jobs as if it came from outside: the same addresses, answered from a folder that holds a copy of gather/.

    s = shelf.Shelf(folder); s.http(url, (first, last)) -> bytes, or None for an address the gatherer does not keep. A file it keeps the kind of but does not have: RuntimeError with "HTTP Error 404", as corrlib.http says it
    shelf.use(folder, others=f)      corrlib.http answers from it; every other address goes to f(url, rng, **k), or outside as before"""
import json, os, re, urllib.parse
NBM, NDFD, IEM = 'https://noaa-nbm-grib2-pds.s3.amazonaws.com/', 'https://noaa-ndfd-pds.s3.amazonaws.com/', 'https://mesonet.agron.iastate.edu/api/1/mos.json?'
COL = ('ftime_utc', 'tmp', 'dpt', 'wsp', 'n_x')


class Shelf:
    def __init__(s, folder): s.d = os.path.join(folder, 'gather'); s.mos = {}; s.read = {}; s.newest = {}      # newest: {(element, area letter, kind): name time}, for the comparison alone: later files are not shown (gathercheck.py)
    def file(s, p, rng):
        f = os.path.join(s.d, p); s.read[p] = s.read.get(p, 0) + 1
        if not os.path.exists(f): raise RuntimeError(f'{p}: HTTP Error 404: not on the shelf')
        with open(f, 'rb') as h:
            if not rng: return h.read()
            h.seek(int(rng[0])); return h.read() if rng[1] in ('', None) else h.read(int(rng[1]) - int(rng[0]) + 1)
    def shown(s, el, f): m = re.match(r'Y.([A-Z])Z(\d\d)_KWBN_(\d{12})$', f); return not m or m[3] <= s.newest.get((el, m[1], m[2]), '9')
    def http(s, url, rng=None):
        if url.startswith(DATA + 'gather/'): return s.file(url[len(DATA) + 7:], rng)
        if url.startswith(NBM) and not url.startswith(NBM + '?'): return s.file('nbm/' + url[len(NBM):], rng)
        if url.startswith(NDFD + '?'):
            p = urllib.parse.parse_qs(url.split('?', 1)[1])['prefix'][0]; d = os.path.join(s.d, 'ndfd', p); K = sorted(p + f for f in os.listdir(d) if s.shown(p.split('/')[1], f)) if os.path.isdir(d) else []
            return ('<ListBucketResult>' + ''.join(f'<Contents><Key>{k}</Key></Contents>' for k in K) + '</ListBucketResult>').encode()
        if url.startswith(NDFD): return s.file('ndfd/' + url[len(NDFD):], rng)
        if url.startswith(IEM):
            q = urllib.parse.parse_qs(url[len(IEM):]); r = re.sub(r'\D', '', q['runtime'][0])[:10]
            if r not in s.mos: s.mos[r] = json.loads(s.file(f'mos/{r}.json', None))['rows']
            return json.dumps({'data': [{'station': i, **dict(zip(COL, v))} for i in q['station'] for v in s.mos[r].get(i, [])]}).encode()
        return None


DATA = 'https://data.weatherwatcher.net/'


def mos(run, http):
    """what the gatherer saved of a GFS MOS run -> (rows as Iowa gives them, the stations it asked for: those without rows have none), read with http (corrlib.http). Nothing saved, or not readable: ([], set()), and the job asks Iowa itself as it always did"""
    try:
        J = json.loads(http(f'{DATA}gather/mos/{run:%Y%m%d%H}.json', tries=2, timeout=30))
        if J['run'][:13] != f'{run:%Y-%m-%dT%H}': raise ValueError(f"it is of {J['run']}")
        R = [{'station': i, **dict(zip(COL, v))} for i, V in J['rows'].items() for v in V]; A = set(J['asked']); print(f'MOS of {run:%d %H} UTC: {len(J["rows"])} stations from our own storage', flush=True); return R, A
    except Exception as e: print(f'::warning::MOS of {run:%d %H} UTC is not on our own storage ({type(e).__name__}: {str(e)[-100:]}); Iowa is asked', flush=True); return [], set()


def use(folder, others=None):
    import corrlib as C
    s, real = Shelf(folder), C.http; others = others or real

    def http(url, rng=None, **k):
        b = s.http(url, rng); return others(url, rng, **k) if b is None else b
    C.http = http; return s
