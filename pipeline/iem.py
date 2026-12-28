"""A UTC day's station reports from the Iowa Environmental Mesonet's archive, fetched once for all that score with them (maxmin.py, wxobs.py, score_pop.py, score_areas.py).

    day(X, kind) -> rows (dicts: station, valid, wxcodes, p01i, tmpf, metar) from 00:00 UTC on X to 01:00 UTC on the day after; kind: 3 the routine reports, 4 the special ones

The archive asks for few large requests: at most 10 networks in one (since 2026-12-22) and one a second from an address, which the machines at GitHub share with others. Until 2026-12-27 each of the three steps asked state by state, 150 requests a day of data: the daily scoring took 10 minutes,
then 45, and from 2026-12-26 ran out of its hour every time. A day is now 12 requests, kept in the folder WW_IEM (or the system's for temporary files) while the job runs."""
import csv, datetime as dt, gzip, io, os, tempfile, time, urllib.error, urllib.request
import outside
URL = 'https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py'; AREAS = ('AK', 'HI', 'PR', 'VI'); LAST = [0.]
STATES = ('AL AR AZ CA CO CT DC DE FL GA IA ID IL IN KS KY LA MA MD ME MI MN MO MS MT NC ND NE NH NJ NM NV NY OH OK OR PA RI SC SD TN TX UT VA VT WA WI WV WY'.split()) + list(AREAS)


def get(url, tries=7, timeout=45):
    down = os.path.join(folder(), 'down')                    # it gave no answer through every try a moment ago (another script of this job, maybe): it is not waited for again
    if os.path.exists(down) and time.time() - os.path.getmtime(down) < 1800: raise outside.Late('station reports: the archive does not answer')
    for k in range(tries):
        time.sleep(max(0, LAST[0] + 1.5 - time.time()))
        try: b = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'weatherwatcher'}), timeout=timeout).read(); LAST[0] = time.time(); return b.decode()
        except Exception as e:
            LAST[0] = time.time()
            if isinstance(e, (NameError, AttributeError, TypeError, KeyError)): raise      # a fault of our own
            if k == tries - 1 or isinstance(e, urllib.error.HTTPError) and e.code in (400, 404, 422):
                if k == tries - 1: open(down, 'w').close()
                raise RuntimeError(f'station reports: {e}')
            time.sleep(min(3 * 2 ** k, 45))                   # asked to slow down (429), busy (503), or no answer


def folder():
    d = os.environ.get('WW_IEM') or os.path.join(tempfile.gettempdir(), 'ww_iem'); os.makedirs(d, exist_ok=True); return d


def save(f, **a):                                             # whole or not at all: a job that is stopped keeps what it has
    import numpy as np; np.savez_compressed(f + '.t.npz', **a); os.replace(f + '.t.npz', f)


def day(X, kind):
    X = dt.datetime(X.year, X.month, X.day); b = X + dt.timedelta(hours=25); d = folder(); f = os.path.join(d, f'{X:%Y%m%d}_{kind}.csv.gz')
    if not os.path.exists(f):
        t, o = time.time(), []
        for i in range(0, len(STATES), 10):
            n = ','.join(s + '_ASOS' for s in STATES[i:i + 10]); s = get(f'{URL}?network={n}&data=wxcodes&data=p01i&data=tmpf&data=metar&year1={X.year}&month1={X.month}&day1={X.day}&hour1=0&minute1=0&year2={b.year}&month2={b.month}&day2={b.day}&hour2=1&minute2=0&tz=Etc/UTC&format=onlycomma&report_type={kind}&missing=empty&trace=0.0001')
            if not s.startswith('station,'): raise RuntimeError(f'station reports: {s[:80]!r}')
            o.append(s if not o else s.split('\n', 1)[1])
        with gzip.open(f + '.t', 'wt') as g: g.write(''.join(x if x.endswith('\n') else x + '\n' for x in o))
        os.replace(f + '.t', f); print(f'station reports of {X:%Y-%m-%d}, {"routine" if kind == 3 else "special"}: {time.time() - t:.0f} s', flush=True)
    with gzip.open(f, 'rt') as g: return list(csv.DictReader(io.StringIO(g.read())))
