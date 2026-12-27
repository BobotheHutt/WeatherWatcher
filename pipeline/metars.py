"""Every airport's newest report: aviationweather.gov's one file, checked before anything reads it (now.py, present.py, alaska.py).

On 2026-12-26 and 27 it came once each without its line of names, so without any report. A copy without that line is never used. One with few airports is asked for again, and the best copy is used: part of the airports is better than none.
At most about 20 seconds in all, for the radar's job has 5 minutes. What came in place of a good copy goes to the log. No good copy: Bad is raised, and each reader does what is right for it"""
import gzip, time, urllib.request
URL = 'https://aviationweather.gov/data/cache/metars.cache.csv.gz'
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


def text(ask=ask, clock=time.monotonic, sleep=time.sleep):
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
        if clock() - t0 + WAIT >= LONGEST - 1: break
        sleep(WAIT)
    if best is None or n < 1: raise Bad(f'no good copy of the airport reports in {k} tries')
    print(f'::warning::airport reports: the best of {k} tries is used, {n} reports', flush=True); return best
