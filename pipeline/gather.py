#!/usr/bin/env python3
"""The gatherer (docs/HANDOFF.md, 2026-12-28; the owner's design): what the forecast jobs need from outside, collected as soon as it is out, checked, and saved once on our storage, with a list of what is there, how old it is and what is missing.
The hourly forecast, days 1 to 3 and the rain chances read it first, NOAA for the rest (shelf.py First). The list is shown on /radar-test/ (site/radar-test.js).

    python pipeline/gather.py quick|slow [--dir FOLDER] [--minutes 8] [--only ITEM,..]      without --dir: the bucket, by the AWS command line and $R2; with it a folder on this machine, for tests

quick, every few minutes: airports (all airport reports), official (the NWS forecast files the store and days 1 to 3 read), and where the data that is read directly can be had now (radar, satellites, the fast models), and how old our own kept data are (snow, rain gauges)
slow: model (the NBM runs of 00, 06, 12 and 18 UTC: the fields nbm.py takes, a run once instead of with every version of the store), stations (Iowa's GFS MOS of every station days 1 to 3 use)

Everything is under gather/:
    gather/nbm/blend.YYYYMMDD/HH/core/blend.tHHz.core.fFFF.DOM.grib2 and .idx     named as NOAA names them and read the same way: only the messages taken, one after the other, and the .idx made again for them. The .idx comes last: a file without one is not there
    gather/ndfd/wmo/...      the NWS files under their own names
    gather/mos/YYYYmmddHH.json      {"run", "asked": [stations], "rows": {station: [[time, tmp, dpt, wsp, n_x], ...]}}
    gather/airports/latest.csv
    gather/rejected/...      what a check refused, kept two days: the check can be what is wrong (2026-12-28)
    gather/list/quick.json, slow.json      the list

Each item is on its own: one that fails is written down in the list and stops nothing. What is saved is never replaced by something that failed its check. An item that is not out yet is no failure."""
import argparse, concurrent.futures as cf, datetime as dt, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__)); BUCKET, G = 's3://ww-data/', 'gather/'; DATA = 'https://data.weatherwatcher.net/'
utc = lambda: dt.datetime.now(dt.timezone.utc).replace(tzinfo=None); iso = lambda t: t.strftime('%Y-%m-%dT%H:%M:%SZ'); back = lambda s: dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ'); log = lambda *a: print(f'[{utc():%H:%M:%S}]', *a, flush=True)


class Bad(Exception): pass                                    # it came, and is not what it should be
class NotOut(Exception): pass                                 # it is not out yet: nothing is wrong


class Shelf:
    """the bucket, or a folder"""
    def __init__(s, folder=None): s.d = folder; s.n = 0
    def aws(s, *a, ok=True):
        p = subprocess.run(['aws', *a, '--endpoint-url', os.environ['R2']], capture_output=True)
        if p.returncode and ok: raise RuntimeError('storage: ' + p.stderr.decode()[-200:])
        return p
    def ls(s, prefix):                                        # {key: bytes}
        if s.d: return {os.path.relpath(os.path.join(r, f), s.d): os.path.getsize(os.path.join(r, f)) for r, _, F in os.walk(os.path.join(s.d, prefix)) for f in F}
        p = s.aws('s3', 'ls', BUCKET + prefix, '--recursive', ok=False)
        if p.returncode and p.stderr.strip(): raise RuntimeError('storage: ' + p.stderr.decode()[-200:])      # an empty folder is told by the code alone
        return {l.split(None, 3)[3]: int(l.split(None, 3)[2]) for l in p.stdout.decode().splitlines() if l.strip()}
    def get(s, key):                                          # bytes, or None where there is none
        if s.d: f = os.path.join(s.d, key); return open(f, 'rb').read() if os.path.exists(f) else None
        p = s.aws('s3', 'cp', BUCKET + key, '-', ok=False)
        if p.returncode and not re.search(rb'404|Not Found|NoSuchKey', p.stderr): raise RuntimeError('storage: ' + p.stderr.decode()[-200:])
        return None if p.returncode else p.stdout
    def put(s, key, b, cache='no-cache'):
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, key); os.makedirs(os.path.dirname(f)); open(f, 'wb').write(b); s.up(t, cache)
    def up(s, folder, cache='public, max-age=86400, immutable'):      # all of a folder; what names the others (.idx) last
        F = [os.path.relpath(os.path.join(r, f), folder) for r, _, q in os.walk(folder) for f in q]; s.n += sum(os.path.getsize(os.path.join(folder, f)) for f in F)
        for last in (False, True):
            L = [f for f in F if f.endswith('.idx') == last]
            if not L: continue
            if s.d: [(os.makedirs(os.path.dirname(os.path.join(s.d, f)), exist_ok=True), shutil.copy(os.path.join(folder, f), os.path.join(s.d, f))) for f in L]
            else: s.aws('s3', 'cp', folder, BUCKET.rstrip('/'), '--recursive', *(('--exclude', '*', '--include', '*.idx') if last else ('--exclude', '*.idx')), '--only-show-errors', '--cache-control', cache)
    def rm(s, keys):
        for k in keys:
            assert k.startswith(G) and len(k) > len(G) + 4, k      # never anything but the gatherer's own
            os.remove(os.path.join(s.d, k)) if s.d else s.aws('s3', 'rm', BUCKET + k, '--only-show-errors', ok=False)


SLOW = [0]                                                    # how often somebody asked us to slow down
def http(urls, rng=None, tries=3, timeout=30):
    """the bytes from the first of urls that has them -> (bytes, its host). 404 everywhere: NotOut"""
    urls = [urls] if isinstance(urls, str) else urls; e = None; gone = 0
    for k in range(tries):
        gone = 0
        for u in urls:
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'weatherwatcher', **({'Range': f'bytes={rng[0]}-{rng[1]}'} if rng else {})}), timeout=timeout) as r: b = r.read(); n = r.headers.get('Content-Length')
                if n and int(n) != len(b): raise OSError(f'{len(b)} of {n} bytes')
                return b, u.split('/')[2]
            except urllib.error.HTTPError as x:
                if x.code == 429: SLOW[0] += 1
                if x.code == 404: gone += 1
                else: e = x
            except Exception as x: e = x
        if gone == len(urls): raise NotOut(urls[0][-80:])
        time.sleep(1 + 2 * k)
    if gone: raise NotOut(f'{urls[0][-80:]} (one says it is not there, the other: {str(e)[:60]})')
    raise e


def gribs(b, name=''):
    """the messages of a GRIB file or piece, each whole: [(start, end)]; Bad when one is cut or there is none"""
    o, i = [], b.find(b'GRIB')
    while i >= 0:
        n = int.from_bytes(b[i + 8:i + 16], 'big')
        if n < 16 or i + n > len(b) or b[i + n - 4:i + n] != b'7777': raise Bad(f'{name}: a message is cut, {len(b)} bytes')
        o.append((i, i + n)); i = b.find(b'GRIB', i + n)
    if not o: raise Bad(f'{name}: no message in {len(b)} bytes, begins {b[:60]!r}')
    return o


class Run:
    """one run of the gatherer: what it had, what it finds, the list it writes"""
    def __init__(s, kind, shelf, minutes): s.kind, s.shelf, s.t0, s.end = kind, shelf, time.time(), time.time() + minutes * 60; s.old = json.loads(shelf.get(f'{G}list/{kind}.json') or b'{}'); s.items, s.rej = {}, [r for r in s.old.get('rejected', []) if back(r['time']) > utc() - dt.timedelta(days=2)]
    def left(s): return s.end - time.time()
    def reject(s, item, name, b, why):
        n = 1 + max([r['times'] for r in s.rej if r['item'] == item], default=0); key = f'{G}rejected/{utc():%Y%m%d%H%M%S}-{item}-{re.sub(r"[^A-Za-z0-9._-]", "_", name)[-80:]}'; log(f'::warning::{item}: refused {name}: {why}')
        try: s.shelf.put(key, b[:40_000_000])
        except Exception as e: log('not kept:', str(e)[:100]); key = None
        s.rej = [r for r in s.rej if r['item'] != item] + [{'item': item, 'name': name, 'why': why[:200], 'time': iso(utc()), 'times': n, 'kept': key}]
    def do(s, item, title, limit, f, kind='saved'):
        """f() -> {'newest': datetime, 'note', 'source', 'got': how many came now}; limit: hours after which its newest is late"""
        w = s.old.get('items', {}).get(item, {}); t = time.time(); x, why = {}, None
        try: x = f() or {}
        except NotOut as e: why = f'not out yet: {e}'
        except Exception as e: why = f'{type(e).__name__}: {str(e)[:200]}'
        why = why or x.get('trouble'); new = x.get('newest'); new = iso(new) if new else w.get('newest'); late = new is None or (utc() - back(new)).total_seconds() / 3600 > limit
        if x.get('got') and not why: s.rej = [r for r in s.rej if r['item'] != item]      # good again: the count of refusals starts over
        filling = new is None and x.get('got', 0) > 0 and not why      # the first time: it is coming in, and nothing is late yet
        late = late and not filling; q = {'title': title, 'kind': kind, 'newest': new, 'limit_h': limit, 'late': late, 'seen': iso(utc()) if not why else w.get('seen'), 'got': x.get('got', 0), 'source': x.get('source') or w.get('source'), 'note': x.get('note') or ('' if why else w.get('note', '')), 'took_s': round(time.time() - t, 1)}
        if late: q['misses'] = w.get('misses', 0) + 1; q['since'] = w.get('since') or iso(utc())
        if filling: q['filling'] = True
        if why: q['trouble'] = why; q['troubles'] = w.get('troubles', 0) + 1
        s.items[item] = q; log(f"{item}: newest {new}, {'LATE' if late else 'fine'}, {q['got']} came, {q['took_s']} s{'; ' + why if why else ''}{'; ' + q['note'] if q['note'] else ''}")
    def write(s):
        runs = (s.old.get('runs') or [])[-47:] + [{'time': iso(utc()), 'took_s': round(time.time() - s.t0), 'mb': round(s.shelf.n / 1e6, 1), 'trouble': [k for k, v in s.items.items() if v.get('trouble')]}]
        s.shelf.put(f'{G}list/{s.kind}.json', json.dumps({'made': iso(utc()), 'items': {**s.old.get('items', {}), **s.items}, 'rejected': s.rej, 'runs': runs}, separators=(',', ':')).encode())


# ---- quick ------------------------------------------------------------------------------------------------------------------------
def airports(R):
    import csv, metars
    t = metars.text(saved=None); L = list(csv.DictReader(t.splitlines())); T = sorted(r['observation_time'][:19] for r in L if r.get('observation_time')); now = utc(); W = [float(r['temp_c']) for r in L if r.get('temp_c')]
    new = next((q for q in (dt.datetime.fromisoformat(x) for x in reversed(T)) if q <= now + dt.timedelta(minutes=10)), None); why = 'no report has a time' if new is None else f'its newest report is of {new}' if now - new > dt.timedelta(minutes=45) else f'only {len(L)} reports' if len(L) < metars.FEW else f'{len(W)} temperatures, from {min(W, default=0)} to {max(W, default=0)} C' if len(W) < len(L) / 2 or sum(-75 <= x <= 58 for x in W) < .99 * len(W) else None
    if why: R.reject('airports', 'metars.csv', t.encode(), why); raise Bad(why)
    R.shelf.put(G + 'airports/latest.csv', t.encode()); return {'newest': new, 'got': 1, 'source': 'aviationweather.gov', 'note': f'{len(L)} airports'}


NDFD = 'https://noaa-ndfd-pds.s3.amazonaws.com/'; EL = {'temp': 'E', 'td': 'F', 'wx': 'J', 'maxt': 'G', 'mint': 'H', 'wspd': 'C'}; KINDS = {'U': ('98', '97'), 'R': ('98', '97'), 'S': ('98', '97'), 'A': ('88', '98', '97')}; GONE = 9      # the kinds as in store.py DOMAINS and days13.py NDFD_FILES; hours a file is kept
NAME = re.compile(r'Y([A-Z])([URSA])Z(\d\d)_KWBN_(\d{12})$')


def official(R):
    """of every element, area and kind the files of the last hours (the lower 48's: 166 MB every half hour)"""
    now = utc(); days = (now.date() - dt.timedelta(days=1), now.date()); have = {}; out = {}; every = {}
    for k, n in R.shelf.ls(G + 'ndfd/').items():
        m = NAME.search(k)
        if m: have.setdefault((k.split('/')[3], m[2], m[3]), {})[dt.datetime.strptime(m[4], '%Y%m%d%H%M')] = k
    def ls(q):
        el, day = q; o, tok = [], ''
        while True:
            x = http(f'{NDFD}?list-type=2&prefix=wmo/{el}/{day:%Y/%m/%d}/&max-keys=1000{tok}')[0].decode()
            if '<ListBucketResult' not in x[:300]: raise Bad(f'the listing of {el} begins {x[:60]!r}')
            o += [(el, m[2], m[3], dt.datetime.strptime(m[4], '%Y%m%d%H%M'), k) for k in re.findall(r'<Key>([^<]*)</Key>', x) for m in [NAME.search(k)] if m and m[1] == EL[el] and m[3] in KINDS[m[2]]]; n = re.search(r'<NextContinuationToken>([^<]*)<', x)
            if not n: return o
            tok = '&continuation-token=' + urllib.parse.quote(n[1])
    with cf.ThreadPoolExecutor(6) as ex:
        for o in ex.map(ls, [(e, d) for e in EL for d in days]):
            for el, a, k, t, key in o:
                if t <= now: every.setdefault((el, a, k), {})[t] = key
                if t <= now and t > out.get((el, a, k), (dt.datetime.min,))[0]: out[el, a, k] = t, key
        if not out: raise Bad('no file in the listings of two days')
        # every file of the last three and a half hours, and the newest of days 4 to 7: the store reads the newest and the newest that is two hours older, days 1 to 3 the newest. One an hour was tried on 2026-12-28 to spare 4 GB a day: the lower 48's come twice an hour, and the forecast was up to 8.5 F off
        todo = [(q, t, k) for q, E in every.items() for t, k in E.items() if t not in have.get(q, {}) and (t == max(E) if q[2] == '97' else t >= max(E) - dt.timedelta(hours=3.5))]

        def one(x):
            q, t, key = x; b = http(NDFD + key, timeout=60)[0]
            try: gribs(b, key.split('/')[-1])
            except Bad as e: return q, t, key, b, str(e)
            f = os.path.join(tmp, G, 'ndfd', key); os.makedirs(os.path.dirname(f), exist_ok=True); open(f, 'wb').write(b); return q, t, key, None, None
        with tempfile.TemporaryDirectory() as tmp:
            D, got, trouble = cf.ThreadPoolExecutor(6), 0, None
            for fu in [D.submit(one, x) for x in todo]:
                try: q, t, key, b, why = fu.result()
                except Exception as e: trouble = f'{type(e).__name__}: {str(e)[:120]}'; continue      # that file stays for the next run
                if why: R.reject('official', key.split('/')[-1], b, why); trouble = why; continue
                have.setdefault(q, {})[t] = G + 'ndfd/' + key; got += 1
            D.shutdown(); R.shelf.up(tmp)
    # by age, well after anything could still be reading it (2026-12-28: a copy of the shelf was being made while files of it were deleted), and never the last three of a kind
    R.shelf.rm([k for H in have.values() for t, k in sorted(H.items())[:-3] if now - t > dt.timedelta(hours=GONE)])
    need = [(e, a, '98') for e in EL for a in 'URS'] + [(e, 'A', None) for e in EL]; new = lambda e, a, k: max([t for (q, b, c), H in have.items() if (q, b) == (e, a) and (c == k or k is None and c != '97') for t in H], default=None); T = {q: new(*q) for q in need}; miss = [f'{e} {a}' for (e, a, k), t in T.items() if t is None]
    if miss and trouble: raise RuntimeError(f'{trouble}; not there: {", ".join(miss)}')
    n = min((t for t in T.values() if t), default=None); return {'newest': n, 'got': got, 'source': 'Amazon', 'note': f'{sum(map(len, have.values()))} files kept' + (f'; {trouble}' if trouble else '') + (f'; not there: {", ".join(miss)}' if miss else '')}


def listing(bucket, prefix, google=None):
    b, h = http([f'https://{bucket}.s3.amazonaws.com/?list-type=2&max-keys=1000&prefix={prefix}'] + ([f'https://storage.googleapis.com/{google}?list-type=2&max-keys=1000&prefix={prefix}'] if google else []), tries=2, timeout=12); return re.findall(r'<Key>([^<]+)</Key>', b.decode()), 'Google' if 'google' in h else 'Amazon'


def radar(area):
    p, now = {'CONUS': 'CONUS', 'ALASKA': 'ALASKA', 'HAWAII': 'HAWAII', 'CARIB': 'CARIB'}[area], utc(); pr = 'MergedReflectivityQCComposite'; T = lambda L: [dt.datetime.strptime(m, '%Y%m%d-%H%M%S') for k in L for m in re.findall(r'_(\d{8}-\d{6})\.grib2', k)]
    try: L, h = [], 'Amazon'; [L.extend(listing('noaa-mrms-pds', f'{p}/{pr}_00.50/{d:%Y%m%d}/')[0]) for d in {now.date(), (now - dt.timedelta(minutes=20)).date()}]
    except Exception: L = []
    if not T(L): L, h = [http(f"https://mrms.ncep.noaa.gov/2D/{'' if p == 'CONUS' else p + '/'}{pr}/")[0].decode()], "NOAA's radar server"
    if not T(L): raise Bad('no scan in either listing')
    return {'newest': max(T(L)), 'source': h}


def satellite(n):
    now = utc(); L = []
    for h in (now, now - dt.timedelta(hours=1)):
        try: K, src = listing(f'noaa-goes{n}', f'ABI-L2-ACMC/{h:%Y/%j/%H}/', f'gcp-public-data-goes-{n}')
        except NotOut: K = []
        L += re.findall(r'_s(\d{11})', ' '.join(K))
        if L: return {'newest': dt.datetime.strptime(max(L), '%Y%j%H%M'), 'source': src}
    raise Bad('no image of the last two hours')


def newest_run(step, back_h, urls):
    now = utc().replace(minute=0, second=0, microsecond=0); now -= dt.timedelta(hours=now.hour % step)
    for k in range(back_h // step + 1):
        r = now - dt.timedelta(hours=k * step)
        try:
            b, h = http(urls(r), (0, 9), tries=2, timeout=12)
            if not re.match(rb'\d+:\d', b): raise Bad(f'an index that begins {b!r}')
            return {'newest': r, 'source': 'Google' if 'google' in h else 'Amazon' if 'amazon' in h else 'NOAA'}
        except NotOut: pass
    raise NotOut('no run')


def three(bucket, google, nomads, p): return [f'https://{bucket}.s3.amazonaws.com/{p}', f'https://storage.googleapis.com/{google}/{p}', f'https://nomads.ncep.noaa.gov/pub/data/nccf/com/{nomads}/prod/{p}'][:2]      # NOAA's own server shuts out who asks too often: not for a look every few minutes


def own(what):                                                # our own kept data: how old they are on the site
    P = json.loads(http(DATA + 'manifest/latest.json')[0])['parts']; f = lambda s: dt.datetime.fromisoformat(s[:19].rstrip('Z')); S = P['snow']['products']
    if what == 'depth': return {'newest': f(S['depth']['time'])}
    if what == 'past': return {'newest': min(f(S[k]['end']) for k in S if k.startswith('past'))}
    J = json.loads(http(f'{DATA}radar/region/{what}/gauges.json')[0]); q = [v[0] for v in J['now'].values()]
    if not q: raise Bad('no gauge has reported in three hours')
    return {'newest': dt.datetime(1970, 1, 1) + dt.timedelta(minutes=max(q)), 'note': f'{len(q)} of {len(J["st"])} gauges in the last three hours'}


# ---- slow -------------------------------------------------------------------------------------------------------------------------
DOMS, LAST, ENOUGH = ('co', 'hi', 'pr', 'ak'), 204, 192      # the hours of a run: the store reads to 18 UTC after its last day (day_end), at most 198 h after the run; a run counts as whole from ENOUGH on
FHS = [f for f in range(1, LAST + 1) if f <= 48 or f % (3 if f <= 192 else 6) == 0]      # hourly, 3-hourly, and from 192 on 6-hourly, as they come out
nbm_key = lambda r, f, d: f'blend.{r:%Y%m%d}/{r:%H}/core/blend.t{r:%H}z.core.f{f:03d}.{d}.grib2'


def cut(r, f, d):
    """one file of the NBM: the messages nbm.py takes, and their .idx -> (bytes, idx)"""
    import nbm as N
    U = [f'https://noaa-nbm-grib2-pds.s3.amazonaws.com/{nbm_key(r, f, d)}', f'https://storage.googleapis.com/national-blend-of-models/{nbm_key(r, f, d)}']; L = http([u + '.idx' for u in U])[0].decode().splitlines(); W = sorted(w[3:] for w in N.wanted(L, f, N.ep(r))); at = {int(l.split(':')[1]): l.split(':') for l in L}
    miss = {'temp', 'td', 'wspd', 'wgust', 'wdir', 'sky'} - {w[0] for w in N.wanted(L, f, N.ep(r))}      # every file of every area has these; the others come at some hours only, and not in every area
    if miss: raise Bad(f'{sorted(miss)} not in the index of {nbm_key(r, f, d)}, {len(L)} lines')
    P = []                                                    # neighbors in one request
    for a, b in W:
        if P and b != '' and P[-1][1] != '' and a - P[-1][1] < 50_000: P[-1][1] = b
        else: P.append([a, b])
    B = [(a, http(U, (a, b), timeout=60)[0]) for a, b in P]; o, x, n = [], [], 0
    for a, b in W:
        s, q = next((s, q) for s, q in reversed(B) if s <= a); m = q[a - s:] if b == '' else q[a - s:b - s + 1]; G_ = gribs(m, nbm_key(r, f, d))
        if len(G_) != 1 or G_[0] != (0, len(m)): raise Bad(f'{nbm_key(r, f, d)}: the index does not fit the file at byte {a}')
        l = at[a]; x.append(':'.join([str(len(x) + 1), str(n), *l[2:]])); o.append(m); n += len(m)
    b = b''.join(o); t = next((k for k, l in enumerate(x) if f':TMP:2 m above ground:{f} hour fcst:' in l and l.rstrip(':').endswith('fcst')), None)
    if t is None: raise Bad(f'{nbm_key(r, f, d)}: no temperature')
    import pygrib; v = pygrib.fromstring(o[t]).values; lo, hi = float(v.min()), float(v.max())
    if not (190 < lo < hi < 335): raise Bad(f'{nbm_key(r, f, d)}: temperatures from {lo:.0f} to {hi:.0f} K')
    return b, '\n'.join(x) + '\n'


def model(R, minutes=None, runs=None, doms=DOMS, fhs=FHS):
    end = min(R.end, time.time() + (minutes or 99) * 60); now = utc(); H = R.shelf.ls(G + 'nbm/'); r = now.replace(minute=0, second=0, microsecond=0); r -= dt.timedelta(hours=r.hour % 6); runs = runs or [r - dt.timedelta(hours=6 * k) for k in range(3)]
    has = lambda q, f, d: G + 'nbm/' + nbm_key(q, f, d) + '.idx' in H and G + 'nbm/' + nbm_key(q, f, d) in H; whole = lambda q: all(has(q, f, d) for d in doms for f in fhs if f <= ENOUGH); got, src, trouble = 0, 'Amazon', None
    for q in runs:
        if q != runs[0] and any(whole(p) for p in runs if p > q): break      # an older run is only wanted while no newer one is whole
        todo = [(f, d) for f in fhs for d in doms if not has(q, f, d)]
        while todo and time.time() < end:
            batch, todo = todo[:64], todo[64:]; nf = 0
            with tempfile.TemporaryDirectory() as tmp:
                def one(x):
                    f, d = x
                    try: b, i = cut(q, f, d)
                    except NotOut: return x, 'not out', None
                    except Bad as e: return x, 'bad', str(e)
                    except Exception as e: return x, 'trouble', f'{type(e).__name__}: {str(e)[:120]}'
                    p = os.path.join(tmp, G, 'nbm', nbm_key(q, f, d)); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'wb').write(b); open(p + '.idx', 'w').write(i); return x, None, None
                with cf.ThreadPoolExecutor(16) as ex: Z = list(ex.map(one, batch))
                R.shelf.up(tmp)
            for (f, d), what, why in Z:
                k = G + 'nbm/' + nbm_key(q, f, d)
                if what is None: H[k] = H[k + '.idx'] = 1; got += 1
                elif what == 'not out': nf += 1
                else: trouble = why; what == 'bad' and R.reject('model', os.path.basename(k), why.encode(), why)
            if nf > len(batch) / 2 or nf + sum(w in ('trouble', 'bad') for _, w, _ in Z) == len(batch): break      # the run is still coming out, or nothing comes
    W = [q for q in runs if whole(q)]; say = lambda q: (lambda n: 'not out yet' if not n else 'complete' if n == len(fhs) * len(doms) else f'{n} of {len(fhs) * len(doms)} files')(sum(has(q, f, d) for d in doms for f in fhs)); note = ', '.join(f'run of {q:%H} UTC: {say(q)}' for q in runs[:2])
    keep = {f'{q:%Y%m%d}/{q:%H}' for q in sorted(set(runs[:2]) | set(W[:2]))}; old = [k for k in H if not any(f'blend.{x}/' in k for x in keep)]
    if W: R.shelf.rm(old)                                     # the two newest and the last whole one stay
    return {'newest': W[0] if W else None, 'got': got, 'source': src, 'note': note + (f'; {trouble}' if trouble else ''), **({'trouble': trouble} if trouble and not got else {})}


IEM = 'https://mesonet.agron.iastate.edu/api/1/mos.json'


def stations(R, minutes=5, runs=None, ids=None):
    """GFS MOS of a run at every station, a few at a time and at an easy pace: it is out about five hours before days 1 to 3 need it"""
    S = json.load(open(os.path.join(HERE, 'outer_stations.json'))); ids = ids or sorted({s[0] for s in json.load(open(os.path.join(HERE, 'days13.json')))['mos']['stations']} | {i for v in S.values() for i in v}); end = min(R.end, time.time() + minutes * 60); r = utc().replace(minute=0, second=0, microsecond=0); r -= dt.timedelta(hours=r.hour % 6); runs = runs or [r - dt.timedelta(hours=6 * k) for k in range(3)]; H = R.shelf.ls(G + 'mos/'); got = 0; J = {}; key = lambda q: f'{G}mos/{q:%Y%m%d%H}.json'
    whole = lambda j: j is not None and len(j['asked']) >= .97 * len(ids) and len(j['rows']) >= .85 * len(ids); trouble = None
    ask = lambda q, c: json.loads(http(f"{IEM}?{'&'.join('station=' + s for s in c)}&model=GFS&runtime={q:%Y-%m-%dT%H:%M}Z", tries=3, timeout=30)[0])['data']
    for q in runs:
        J[q] = json.loads(R.shelf.get(key(q))) if key(q) in H else None
        if J[q] and not set(ids) - set(J[q]['asked']): break      # not at 97%, where it counts as whole: the last by name were never asked, all of Hawaii's and Puerto Rico's (2026-12-29)
        j = J[q] or {'run': iso(q), 'asked': [], 'rows': {}}; todo = sorted((i for i in ids if i not in set(j['asked'])), key=lambda i: i[0] == 'K')      # the areas beside the lower 48 first: few stations, and half of them missing leaves an area without its days 1 to 3
        try: ask(q, ['KORD', 'KDEN', 'PANC'])
        except NotOut: continue                               # this run is not out: the one before
        lock = threading.Lock(); C = [todo[a:a + 6] for a in range(0, len(todo), 6)]; bad = [0]

        def one(c):
            nonlocal got, trouble
            if time.time() > end or bad[0] >= 8: return
            try: D = ask(q, c)
            except NotOut: D = []
            except Exception as e:
                with lock: bad[0] += 1; trouble = f'{type(e).__name__}: {str(e)[:120]}'
                return
            n = lambda v: None if v is None or abs(float(v)) >= 900 else float(v)
            with lock:
                bad[0] = 0; j['asked'] += c; got += len(c)
                for x in D: j['rows'].setdefault(x['station'], []).append([x['ftime_utc'][:16], *(n(x.get(k)) for k in ('tmp', 'dpt', 'wsp', 'n_x'))])
        n429 = SLOW[0]
        with cf.ThreadPoolExecutor(3) as ex: list(ex.map(one, C))
        log(f'stations: {got} asked, told to slow down {SLOW[0] - n429} times')
        T = [v[1] for V in j['rows'].values() for v in V if v[1] is not None]
        if T and sum(-80 <= t <= 135 for t in T) < .995 * len(T): R.reject('stations', f'{q:%Y%m%d%H}.json', json.dumps(j).encode(), f'temperatures from {min(T)} to {max(T)} F'); raise Bad('temperatures that cannot be')
        if j['rows']: R.shelf.put(key(q), json.dumps(j, separators=(',', ':')).encode()); J[q] = j; H[key(q)] = 1
        break                                                 # it is out: an older one is not asked for, and what is missing comes with the next runs of the gatherer
    W = [q for q in J if whole(J[q])] + [dt.datetime.strptime(k[-15:-5], '%Y%m%d%H') for k in H if dt.datetime.strptime(k[-15:-5], '%Y%m%d%H') not in J and dt.datetime.strptime(k[-15:-5], '%Y%m%d%H') < min(J)]; K = sorted(H)
    R.shelf.rm(K[:-4]); return {'newest': max(W, default=None), 'got': got, 'source': 'Iowa', 'note': ', '.join(f'run of {q:%H} UTC: ' + (f"{len(j['rows'])} of {len(ids)} stations" if j else 'not out yet') for q, j in J.items()) + (f'; {trouble}' if trouble else ''), **({'trouble': trouble} if trouble and not got else {})}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('kind', choices=('quick', 'slow')); ap.add_argument('--dir'); ap.add_argument('--minutes', type=float, default=8); ap.add_argument('--only'); a = ap.parse_args(); R = Run(a.kind, Shelf(a.dir), a.minutes); only = a.only and a.only.split(',')
    I = {'quick': [('airports', 'Airport reports', .75, lambda: airports(R), 'saved'), ('official', 'Official NWS forecast', 3, lambda: official(R), 'saved'),
                   *[(f'radar_{k}', t, .5, lambda k=k: radar(k), 'direct') for k, t in (('CONUS', 'Radar, lower 48'), ('ALASKA', 'Radar, Alaska'), ('HAWAII', 'Radar, Hawaii'), ('CARIB', 'Radar, Puerto Rico'))], *[(f'goes{n}', t, .75, lambda n=n: satellite(n), 'direct') for n, t in ((19, 'Satellite, East'), (18, 'Satellite, West'))],
                   ('hrrr', 'Fast model (HRRR)', 3, lambda: newest_run(1, 6, lambda r: three('noaa-hrrr-bdp-pds', 'high-resolution-rapid-refresh', 'hrrr', f'hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf06.grib2.idx')), 'direct'), ('hrrr_ak', 'Fast model, Alaska', 7, lambda: newest_run(3, 12, lambda r: three('noaa-hrrr-bdp-pds', 'high-resolution-rapid-refresh', 'hrrr', f'hrrr.{r:%Y%m%d}/alaska/hrrr.t{r:%H}z.wrfsfcf06.ak.grib2.idx')), 'direct'),
                   ('gfs', 'Global model (GFS)', 12, lambda: newest_run(6, 18, lambda r: three('noaa-gfs-bdp-pds', 'global-forecast-system', 'gfs', f'gfs.{r:%Y%m%d}/{r:%H}/atmos/gfs.t{r:%H}z.pgrb2.0p25.f060.idx')), 'direct'),
                   ('depth', 'Snow on the ground', 54, lambda: own('depth'), 'own'), ('past', 'Past snowfall', 40, lambda: own('past'), 'own'), ('gauges_hi', 'Rain gauges, Hawaii', 3, lambda: own('hawaii'), 'own'), ('gauges_pr', 'Rain gauges, Puerto Rico', 3, lambda: own('puertorico'), 'own')],
         'slow': [('model', 'Main weather model (NBM)', 11, lambda: model(R), 'saved'), ('stations', "Iowa's station statistics", 13, lambda: stations(R), 'saved')]}[a.kind]
    for k, t, lim, f, kd in I:
        if not only or k in only: R.do(k, t, lim, f, kd)
    R.write(); log(f'{a.kind}: {time.time() - R.t0:.0f} s, {R.shelf.n / 1e6:.0f} MB saved, late: {[k for k, v in R.items.items() if v["late"]] or "none"}')


if __name__ == '__main__': main()
