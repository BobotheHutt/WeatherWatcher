"""What a job does when something it does not own is late or does not answer (NOAA's files, the airports' reports, the archive in Iowa): nothing is written, so the last good data stay, a warning says why, the job ends well and the next run tries again. A job fails for our own faults alone (the owner, 2026-12-28: "a failure is a bad design on our part").
What stays old for too long is told by the alarm (worker/alarm.js), which looks at the data and not at the jobs.

    outside.open(request or url, timeout=60)    every download: when the source does not answer, the same file from another one, at once (below)
    raise outside.Late('no model run')          where the code sees it itself
    outside.run(main)                           around a job: also what the network says (no answer, 404, 429, 5xx), however it is wrapped"""
import datetime as dt, io, re, sys, threading, time, urllib.error, urllib.parse, urllib.request, http.client
SAYS = re.compile(r'HTTP Error (404|408|425|429|5\d\d)|timed out|urlopen error|Connection (reset|refused|aborted)|Remote end closed|IncompleteRead|Temporary failure in name resolution|no good copy of the airport reports')


class Late(RuntimeError): pass


def late(e):
    """is it something outside? the error itself, or the one it was raised from"""
    while e is not None:
        if isinstance(e, Late) or isinstance(e, urllib.error.HTTPError) and (e.code in (404, 408, 425, 429) or e.code >= 500): return True
        if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)) and not isinstance(e, urllib.error.HTTPError): return True
        if isinstance(e, (RuntimeError, OSError)) and SAYS.search(str(e)): return True
        e = e.__cause__                                       # not what was being handled when a fault of our own came up
    return False


def ours(e): return isinstance(e, (NameError, AttributeError, TypeError, ImportError, KeyError, IndexError, AssertionError))      # a fault of our own: a loop that waits for a late file does not swallow it


# ---- a second source for everything that has one (docs/RESEARCH.md section 85). NOAA's files lie on Amazon, on Google and on NOAA's own servers, the same byte for byte (checked 2026-12-28)
GOOGLE = {'noaa-hrrr-bdp-pds': 'high-resolution-rapid-refresh', 'noaa-nbm-grib2-pds': 'national-blend-of-models', 'noaa-gfs-bdp-pds': 'global-forecast-system', 'noaa-goes19': 'gcp-public-data-goes-19', 'noaa-goes18': 'gcp-public-data-goes-18'}
NCEP = {'noaa-hrrr-bdp-pds': 'hrrr', 'noaa-nbm-grib2-pds': 'blend', 'noaa-gfs-bdp-pds': 'gfs'}; MRMS = 'https://mrms.ncep.noaa.gov/2D/'; NWS = 'https://tgftp.nws.noaa.gov/SL.us008001/ST.opnl/DF.gr2/DC.ndfd/'
S3 = re.compile(r'https://([a-z0-9-]+)\.s3\.amazonaws\.com/(.*)$', re.S); QUICK, REST = 5, 300; _down, _told, _lock = {}, set(), threading.Lock()      # with another source to go to: seconds without a word before it is asked; seconds a host that did not answer is asked last


def others(url, gone=False):
    """the same file, or the same listing, elsewhere. gone: the source answers and does not have it (a run not out yet, asked for by many at a time): NOAA's own servers, which shut out who asks too often, are left alone then"""
    m = S3.match(url)
    if not m: return []
    b, p = m.groups(); listing = p.startswith('?'); o = []
    if b in GOOGLE: o.append(f'https://storage.googleapis.com/{GOOGLE[b]}' + (p if listing else '/' + p))
    if b in NCEP and not listing and not gone: o.append(f'https://nomads.ncep.noaa.gov/pub/data/nccf/com/{NCEP[b]}/prod/{p}')
    if b == 'noaa-mrms-pds':
        q = urllib.parse.parse_qs(p[1:]).get('prefix', [''])[0] if listing else p; k = q.split('/')
        if len(k) >= 3 and (listing or not gone): o.append(MRMS + ('' if k[0] == 'CONUS' else k[0] + '/') + re.sub(r'_\d\d\.\d\d$', '', k[1]) + '/' + ('#' + q if listing else k[3]))
    if b == 'noaa-ndfd-pds' and p.startswith('opnl/'): o.append(NWS + p[5:])
    return o


class Answer(io.BytesIO):                                     # what urlopen gives, read whole: a source that stops in the middle counts as one that does not answer
    def __init__(s, b, r, url): super().__init__(b); s.status = s.code = r.status; s.headers = r.headers; s.url = url
    def info(s): return s.headers
    def geturl(s): return s.url


class Wrong(http.client.HTTPException): pass                    # it answers, but not with what was asked for: that counts as no answer


def sane(url, b, part=False):
    """is it a file of NOAA's, or a listing? An empty answer and a page of words that say "200 OK" are not"""
    head = b[:300].lstrip().lower()
    if '?' in url: return b'<listbucketresult' in head
    if url.endswith('.idx') and not part: return head[:1].isdigit() and b':' in head      # a part of one may be a single byte: nbm.exists asks for that
    return len(b) > 0 and not head.startswith((b'<html', b'<!doctype', b'<?xml', b'<error', b'{"'))


def _get(url, q, timeout):
    base, _, prefix = url.partition('#'); r = urllib.request.Request(base, data=q.data, headers=dict(q.header_items()), method=q.get_method())
    with urllib.request.urlopen(r, timeout=timeout) as a: b = a.read(); n = a.headers.get('Content-Length')
    if n and q.get_method() != 'HEAD' and len(b) != int(n): raise http.client.IncompleteRead(b, int(n) - len(b))
    if prefix:                                                # a folder of NOAA's own MRMS server as a listing of the bucket: the files of the day asked for
        d = prefix.rstrip('/').split('/')[-1]; K = sorted(set(re.findall(r'href="(MRMS_[^"]*_%s-\d{6}\.grib2\.gz)"' % d, b.decode())))
        b = ("<?xml version='1.0'?><ListBucketResult xmlns='http://s3.amazonaws.com/doc/2006-03-01/'>" + ''.join(f'<Contents><Key>{prefix}{k}</Key></Contents>' for k in K) + '</ListBucketResult>').encode()
    elif 'storage.googleapis.com' in base and '?' in base: b = b.replace(b'http://doc.s3.amazonaws.com/2006-03-01', b'http://s3.amazonaws.com/doc/2006-03-01/')
    if S3.match(q.full_url) and q.get_method() == 'GET' and not sane(q.full_url, b, q.has_header('Range')): raise Wrong(f'{len(b)} bytes that are not the file: {b[:60]!r}')
    return Answer(b, a, base)


def open(req, timeout=60):
    """urllib.request.urlopen, from the first source that answers. All fail: the error of the first"""
    q = req if isinstance(req, urllib.request.Request) else urllib.request.Request(req); url = q.full_url; first = None; host = lambda u: u.split('/')[2]; L = [url, *others(url)]; now = time.time(); listing = '?' in url.split('/', 3)[-1][:1]
    if len(L) > 1: L.sort(key=lambda u: now - _down.get(host(u), -1e9) < REST)      # who did not answer a moment ago comes last
    for k, u in enumerate(L):
        if first is not None and isinstance(first, urllib.error.HTTPError) and first.code == 404 and not listing and u not in others(url, True): continue
        try:
            a = _get(u, q, min(timeout, QUICK) if k < len(L) - 1 else timeout)
            if u != url:
                with _lock: new = host(u) not in _told; _told.add(host(u))
                if new: print(f'::notice::{host(url)} did not have it or did not answer ({first or "asked last"}): from {host(u)}', flush=True)
            return a
        except Exception as e:
            if ours(e) or not (late(e) or isinstance(e, urllib.error.HTTPError) and len(L) > 1 and e.code in (400, 403)): raise      # 403: a bucket shut; 400: a listing's next page asked of the other source
            if not (isinstance(e, urllib.error.HTTPError) and (e.code == 404 and not listing or e.code == 400)): _down[host(u)] = time.time()
            if first is None or u == url: first = e
    raise first


def run(main):
    try: return main()
    except Exception as e:
        if not late(e): raise
        print(f'::warning::nothing new in this run, the last stays: {type(e).__name__}: {str(e)[:300]}', flush=True); sys.exit(0)
