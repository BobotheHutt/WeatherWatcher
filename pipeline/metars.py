"""Every airport's newest report: aviationweather.gov's one file, checked before anything reads it (now.py, present.py, alaska.py).

On 2026-12-26 and 27 it came once each without its line of names, so without any report. A copy without that line is never used. One with few airports is asked for again, and the best copy is used: part of the airports is better than none.
At most about 20 seconds of asking, for the radar's job has 5 minutes. What came in place of a good copy goes to the log. No good copy: the same reports as the airports sent them, from the Weather Service's own server (raw, below; docs/RESEARCH.md 85). Neither: Bad is raised, and each reader does what is right for it"""
import csv, datetime as dt, gzip, io, json, os, re, time, urllib.request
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


# ---- the second source: https://tgftp.nws.noaa.gov, a text file for each hour (reports from 15 minutes before it to 44 after), read here as aviationweather.gov reads them
CYCLES = 'https://tgftp.nws.noaa.gov/data/observations/metar/cycles/{:02d}Z.TXT'
WX = re.compile(r'[-+]?(VC)?(MI|BC|PR|DR|BL|SH|TS|FZ)?(DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PY|PO|SQ|FC|SS|DS|TS|SH){1,3}$')
c_ = lambda s: -int(s[1:]) if s[0] == 'M' else int(s)


def parse(line, now):
    """a report as sent -> {station_id, observation_time, temp_c, dewpoint_c, wind_speed_kt, wx_string, metar_type, raw_text}, or None"""
    q = line.split(); kind = 'METAR'
    while q and q[0] in ('METAR', 'SPECI', 'COR'): kind = q.pop(0) if q[0] != 'COR' else q.pop(0) and kind
    if len(q) < 4 or not re.fullmatch(r'[A-Z][A-Z0-9]{3}', q[0]) or not re.fullmatch(r'\d{6}Z', q[1]): return None
    k = q.index('RMK') if 'RMK' in q else len(q); body = q[2:k]; t = None
    for back in (0, 1, -1):                                    # the day of the month: today, yesterday, or just past midnight
        d = now - dt.timedelta(days=back)
        if d.day == int(q[1][:2]):
            try: t = d.replace(hour=int(q[1][2:4]), minute=int(q[1][4:6]), second=0, microsecond=0)
            except ValueError: return None
    if t is None: return None
    w = next((m for m in (re.fullmatch(r'(\d{3}|VRB|///)(P?\d{2,3})(G\d{2,3})?(KT|MPS)', x) for x in body) if m), None); speed = '' if w is None else str(round(int(w[2].lstrip('P')) * (1.943844 if w[4] == 'MPS' else 1)))
    a = next((m for m in (re.fullmatch(r'(M?\d{2})/(M?\d{2})?', x) for x in body) if m), None); T = next((m for m in (re.fullmatch(r'T([01])(\d{3})(?:([01])(\d{3})|////)?', x) for x in q[k:]) if m), None); f = lambda s, v: str(round(int(v) / 10 * (-1 if s == '1' else 1), 1))
    temp, dew = (f(T[1], T[2]), f(T[3], T[4]) if T[4] else '') if T else (str(c_(a[1])), str(c_(a[2])) if a[2] else '') if a else ('', '')
    sky = next((i for i, x in enumerate(body) if re.match(r'(SKC|CLR|FEW|SCT|BKN|OVC|VV|NSC|NCD|CAVOK)', x)), len(body))
    return {'raw_text': ('' if line.startswith(('METAR', 'SPECI')) else kind + ' ') + line.strip(), 'station_id': q[0], 'observation_time': f'{t:%Y-%m-%dT%H:%M:%S}.000Z', 'temp_c': temp, 'dewpoint_c': dew, 'wind_speed_kt': speed, 'wx_string': ' '.join(x for x in body[:sky] if WX.fullmatch(x)), 'metar_type': kind}


def cycle(u):
    for k in range(4):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'weatherwatcher.net'}), timeout=12).read()
        except Exception:
            if k == 3: raise
            time.sleep(1 + k)


def raw(hours, get=None, now=None):
    """the reports of the files of these whole hours (UTC, datetimes)"""
    get = get or cycle; now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None); o = {}
    for h in hours:
        for l in get(CYCLES.format(h.hour)).decode('utf-8', 'replace').splitlines():
            r = parse(l, now) if len(l) > 12 and l[4:5] != '/' else None
            if r and -10 <= (now - dt.datetime.fromisoformat(r['observation_time'][:19])).total_seconds() / 60 <= 1400: o[r['station_id'], r['observation_time']] = r
    return list(o.values())


def second(get=None, now=None):
    """the newest report of each airport as the usual file has it, for the readers of text(); places from airports.json"""
    now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None); P = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'airports.json'))); new = {}
    H = [now + dt.timedelta(minutes=15), now - dt.timedelta(minutes=45)]; R = []      # the file being written, and the one before
    for h in H:
        try: R += raw([h], get, now)
        except Exception as e: print(f'::warning::airport reports, second source, {h:%H}Z: {type(e).__name__}: {str(e)[:100]}', flush=True)
    for r in R:
        if r['station_id'] in P and r['observation_time'] >= new.get(r['station_id'], r)['observation_time']: new[r['station_id']] = r
    if len(new) < 1000: raise Bad(f'no good copy of the airport reports: {len(new)} from the second source')
    N = ['raw_text', 'station_id', 'observation_time', 'latitude', 'longitude', 'temp_c', 'dewpoint_c', 'wind_speed_kt', 'wx_string', 'metar_type', 'elevation_m']; b = io.StringIO(); w = csv.DictWriter(b, N, lineterminator='\n'); w.writeheader()
    for s, r in sorted(new.items()): w.writerow({**r, 'latitude': P[s][0], 'longitude': P[s][1], 'elevation_m': P[s][2]})
    return b.getvalue(), len(new)


def text(ask=ask, clock=time.monotonic, sleep=time.sleep, other=second):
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
        if k == 2 and other:                                    # twice is enough to know: the second source, and only when that has nothing either the first again
            try:
                o, m = other()
                if m > n: print(f'::warning::airport reports: from the second source, {m} reports', flush=True); return o
            except Exception as e: print(f'::warning::airport reports, second source: {type(e).__name__}: {str(e)[:120]}', flush=True)
        if clock() - t0 + WAIT >= LONGEST - 1: break
        sleep(WAIT)
    if best is None or n < 1: raise Bad(f'no good copy of the airport reports in {k} tries')
    print(f'::warning::airport reports: the best of {k} tries is used, {n} reports', flush=True); return best
