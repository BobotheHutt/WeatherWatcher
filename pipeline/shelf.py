"""What the gatherer saved (pipeline/gather.py), read by the forecast jobs as if it came from outside: the same addresses, answered from a folder that holds a copy of gather/.

    s = shelf.Shelf(folder); s.http(url, (first, last)) -> bytes, or None for an address the gatherer does not keep. A file it keeps the kind of but does not have: RuntimeError with "HTTP Error 404", as corrlib.http says it
    shelf.use(folder, others=f)      corrlib.http answers from it; every other address goes to f(url, rng, **k), or outside as before"""
import json, os, re, subprocess, threading, urllib.parse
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


def whole(b):
    """GRIB messages, each from its first byte to its last; the NWS files have a line of their own before each"""
    n = b.find(b'GRIB'); some = n >= 0
    while n >= 0:
        k = int.from_bytes(b[n + 8:n + 16], 'big')
        if k < 20 or b[n + k - 4:n + k] != b'7777': return False
        n = b.find(b'GRIB', n + k)
    return some


def listed(prefix):
    """the names under gather/ndfd/ in our own storage, by the AWS command line of the job (the public address lists nothing)"""
    p = subprocess.run(['aws', 's3', 'ls', f's3://ww-data/gather/ndfd/{prefix}', '--endpoint-url', os.environ['R2']], capture_output=True, timeout=60)
    if p.returncode and p.stderr.strip(): raise RuntimeError('storage: ' + p.stderr.decode()[-100:])      # an empty folder is told by the code alone
    return [prefix + l.split(None, 3)[3] for l in p.stdout.decode().splitlines() if l.strip()]


class First:
    """corrlib.http for a job that reads what the gatherer saved first and NOAA for what is not there or not whole (stage 4, docs/HANDOFF.md). Every other address goes on as before.
        the NBM     a saved file holds only the messages we use, so its index is its own: a file's index and its messages come from one place, and a message that cannot be read in ours is looked up by its name in NOAA's index
        the NWS     which file is the newest NOAA's listing says, for ours can be some minutes behind; the file itself is ours when it is there. A listing that does not come: ours, from then on
    Our storage is left alone after 3 failures other than "not there": a job must not wait on it file by file"""
    def __init__(s, real): s.real = real; s.idx = {}; s.n = {'saved': 0, 'noaa': 0}; s.why = []; s.bad = 0; s.nolist = False; s.lock = threading.Lock()
    def note(s, k, why=None):
        with s.lock:
            if k: s.n[k] += 1
            if why and len(s.why) < 12: s.why.append(why)
    def ours(s, p, rng=None, timeout=30):
        """from our storage, or None"""
        if s.bad >= 3: return None
        try: return s.real(f'{DATA}gather/{p}', rng, tries=2, timeout=timeout)
        except Exception as e:
            if '404' in str(e): s.note(None, f'{p.split("/")[-1]}: not there'); return None
            with s.lock: s.bad += 1
            s.note(None, f'{p.split("/")[-1]}: {str(e)[-60:]}'); return None
    def __call__(s, url, rng=None, **k):
        if url.startswith(NDFD + '?'):
            q = urllib.parse.parse_qs(url.split('?', 1)[1])
            if not s.nolist:
                try:
                    b = s.real(url, rng, tries=3, timeout=30)
                    if b'<ListBucketResult' not in b[:300]: raise RuntimeError(f'begins {b[:30]!r}')
                    return b
                except Exception as e: s.nolist = True; s.note(None, f'the NWS listing: {str(e)[-60:]}; ours from here on')
            return ('<ListBucketResult>' + ''.join(f'<Contents><Key>{x}</Key></Contents>' for x in listed(q['prefix'][0])) + '</ListBucketResult>').encode()
        if url.startswith(NDFD) and rng:                      # the first piece of a file, for its grid: ours is NOAA's file whole, so any piece is the same
            b = s.ours('ndfd/' + url[len(NDFD):], rng); return b if b and (rng[0] or b'GRIB' in b[:400]) else s.real(url, rng, **k)
        if url.startswith(NDFD):
            b = s.ours('ndfd/' + url[len(NDFD):], timeout=120)
            if b is not None and whole(b): s.note('saved'); return b
            if b is not None: s.note(None, f'{url.split("/")[-1]}: ours is not whole')
            s.note('noaa'); return s.real(url, rng, **k)
        if url.startswith(NBM) and not url.startswith(NBM + '?'):
            p = 'nbm/' + url[len(NBM):]
            if url.endswith('.idx'):
                b = s.ours(p); L = b.decode('latin1').splitlines() if b else []
                if L and all(re.match(r'\d+:\d+:d=\d{10}:[^:]+:[^:]+:', l) for l in L): s.idx[url[:-4]] = L; return b[int(rng[0]):int(rng[1]) + 1] if rng and rng[1] != '' else b      # a look at whether it is there asks for one byte
                if b is not None: s.note(None, f'{p.split("/")[-1]}: ours is no index')
                s.idx.pop(url[:-4], None); return s.real(url, rng, **k)
            L = s.idx.get(url)
            if L is None or not rng: s.note('noaa'); return s.real(url, rng, **k)
            b = s.ours(p, rng)
            if b is not None and b[:4] == b'GRIB' and whole(b) and (rng[1] == '' or len(b) == rng[1] - rng[0] + 1): s.note('saved'); return b
            l = next((l for l in L if int(l.split(':')[1]) == rng[0]), None); s.note('noaa', None if b is None else f'{p.split("/")[-1]} at {rng[0]}: ours is not whole')
            if l is None: raise RuntimeError(f'{p}: no message at {rng[0]}')
            N = s.real(url + '.idx', None, **k).decode().splitlines(); name = l.split(':', 2)[2]; i = next((i for i, x in enumerate(N) if x.split(':', 2)[2] == name), None)
            if i is None: raise RuntimeError(f'{p}: {name[:60]} is not in the index of NOAA')
            return s.real(url, (int(N[i].split(':')[1]), int(N[i + 1].split(':')[1]) - 1 if i + 1 < len(N) else ''), **k)
        return s.real(url, rng, **k)
    def said(s): return f'read from our own storage: {s.n["saved"]}, from NOAA: {s.n["noaa"]}' + (f' ({"; ".join(s.why)})' if s.why else '')


def first():
    """from here on corrlib.http reads what we saved first -> the First, for what it says at the end"""
    import corrlib as C
    f = First(C.http); C.http = f; return f


def use(folder, others=None):
    import corrlib as C
    s, real = Shelf(folder), C.http; others = others or real

    def http(url, rng=None, **k):
        b = s.http(url, rng); return others(url, rng, **k) if b is None else b
    C.http = http; return s
