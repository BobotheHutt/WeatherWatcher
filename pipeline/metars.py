"""Every airport's newest report: aviationweather.gov's one file, checked before anything reads it (now.py, present.py, alaska.py).

On 2026-12-26 and 27 it came once each without its line of names, so without any report. A copy without that line is never used. One with few airports is asked for again, and the best copy is used: part of the airports is better than none.
After two bad tries the copy the gatherer saved (pipeline/gather.py, every 10 minutes) is used instead: on 2026-12-28 at 09:10 and 12:00 seven tries in a row were bad, and the temperatures now and Alaska's map failed for it.
At most about 20 seconds of asking, for the radar's job has 5 minutes. What came in place of a good copy goes to the log. No good copy anywhere: Bad is raised, and each reader does what is right for it"""
import datetime as dt, gzip, re, time, urllib.request
URL = 'https://aviationweather.gov/data/cache/metars.cache.csv.gz'
OURS, OLDEST = 'https://data.weatherwatcher.net/gather/airports/latest.csv', 60      # minutes its newest report may be old: each reader looks at the age of every report itself, too
NAMES, FEW, LONGEST, WAIT = ('station_id', 'observation_time'), 3000, 20., 3.      # about 5,000 reports is usual


class Bad(RuntimeError): pass


def ask(timeout):                                             # -> (the bytes, what the server said of them)
    with urllib.request.urlopen(urllib.request.Request(URL, headers={'User-Agent': 'weatherwatcher.net', 'Cache-Control': 'no-cache'}), timeout=timeout) as r: return r.read(), f"{r.status}, {r.headers.get('Content-Type')}, changed {r.headers.get('Last-Modified')}"


def check(b):
    """the file's bytes -> (its text from the line of names on, the number of reports); ValueError when it is not the file"""
    try: t = (gzip.decompress(b) if b[:2] == b'\x1f\x8b' else b).decode('utf-8', 'replace')
    except Exception as e: raise ValueError(f'cut short or damaged ({type(e).__name__}), {len(b)} bytes')
    L = t.splitlines(); k = next((i for i, l in enumerate(L) if l.startswith('raw_text,') and all(n in l.split(',') for n in NAMES)), None)
    if k is None: raise ValueError(f'no line of names, {len(b)} bytes, {len(L)} lines, begins {t[:150]!r}')
    return '\n'.join(L[k:]) + '\n', len(L) - k - 1


def ours(get=None, now=None):
    """the gatherer's copy -> (its text, the number of reports), checked as the service's own; ValueError when it is not good or its newest report is too old"""
    b = get() if get else urllib.request.urlopen(urllib.request.Request(OURS, headers={'User-Agent': 'weatherwatcher.net'}), timeout=8).read(); t, n = check(b); now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    T = [x for x in (dt.datetime.fromisoformat(q) for q in re.findall(r',(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?Z,', t)) if x <= now + dt.timedelta(minutes=10)]; age = (now - max(T)).total_seconds() / 60 if T else 1e9
    if age > OLDEST: raise ValueError(f'its newest report is {age:.0f} minutes old' if T else 'no report has a time')
    return t, n


def text(ask=ask, clock=time.monotonic, sleep=time.sleep, saved=ours):      # saved: None for the gatherer, which must not take its own copy for a new one
    t0, best, n, k = clock(), None, -1, 0
    while True:
        k += 1; left = LONGEST - (clock() - t0); said = ''
        try:
            b, said = ask(max(1., min(8., left))); t, m = check(b)
            if m > n: best, n = t, m
            if m >= FEW:
                if k > 1: print(f'airport reports: good at try {k}, {m} reports', flush=True)
                return t
            why = f'only {m} reports'
        except Exception as e: why = f'{e}' if isinstance(e, ValueError) else f'{type(e).__name__}: {str(e)[:120]}'
        print(f'::warning::airport reports, try {k}: {why}{f" (server: {said})" if said else ""}', flush=True)
        if k == 2 and saved:
            try:
                t, m = saved()
                if m > n: best, n = t, m
                if m >= FEW: print(f'::warning::airport reports: from our own storage, {m} reports', flush=True); return t
            except Exception as e: print(f'::warning::airport reports, our own copy: {type(e).__name__}: {str(e)[:120]}', flush=True)
        if clock() - t0 + WAIT >= LONGEST - 1: break
        sleep(WAIT)
    if best is None or n < 1: raise Bad(f'no good copy of the airport reports in {k} tries')
    print(f'::warning::airport reports: the best of {k} tries is used, {n} reports', flush=True); return best
