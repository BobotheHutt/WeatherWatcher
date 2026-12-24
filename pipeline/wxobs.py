"""Station reports of what is falling (METAR present weather), as truth for scoring precipitation (docs/SYSTEM.md, Part 6).

    table(day, stations, cache_dir=None, csv=None) -> dict of arrays, one row per report of the UTC date:
        st     index into stations (config/stations.json)
        t      seconds since 1970 (UTC)
        precip 1 if a present-weather code holds DZ, RA, SN, SG, PL, GR, GS or UP, not in the vicinity (VC), not blowing or drifting (BL, DR)
        typ    0 none, 1 rain, 2 drizzle, 3 snow, 4 mixed (snow with rain or drizzle), 5 freezing rain or drizzle, 6 ice pellets, 7 unknown
        inten  0 none, 1 light, 2 moderate, 3 heavy (the first precipitation code)
        auto   1 if the report is fully automated (AUTO)
Reports come from the Iowa Environmental Mesonet's METAR archive (routine and special reports), one request per state, one after another
(it refuses parallel bursts). With cache_dir, the table is kept as cache_dir/YYYYmmdd.npz (once the day is over
by 3 hours, so late reports are in) and read from there next time. With csv, the
IEM output (columns station, valid, wxcodes, metar) is read from that gzip file instead of fetched (research reuse).
With WW_WX_TODAY (a directory) set, a day not over yet is kept there, so that the scripts of one job fetch it once.
The same rules as research/premise_report.py (RESEARCH.md section 16).
"""
import os, io, csv, gzip, datetime as dt
import numpy as np
import corrlib as C

IEM = 'https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py'
PRECIP = ('DZ', 'RA', 'SN', 'SG', 'PL', 'GR', 'GS', 'UP')
TYPES = ['none', 'rain', 'drizzle', 'snow', 'mixed', 'freezing', 'ice pellets', 'unknown']


def parse(codes):
    """present-weather codes -> (precip 0/1, type code, intensity)"""
    found, inten = set(), 0
    for tok in (codes or '').split():
        if tok.startswith('VC') or 'BL' in tok or 'DR' in tok:
            continue
        sign = 1 if tok.startswith('-') else 3 if tok.startswith('+') else 2
        t = tok.lstrip('+-')
        ph = {t[i:i + 2] for i in range(0, len(t), 2)}
        p = ph & set(PRECIP)
        if not p:
            continue
        inten = inten or sign
        found |= p
        if 'FZ' in ph and p & {'RA', 'DZ'}:
            found.add('FZ')
    if not found:
        return 0, 0, 0
    if 'FZ' in found:
        ty = 5
    elif 'PL' in found:
        ty = 6
    elif found & {'SN', 'SG', 'GS'} and found & {'RA', 'DZ'}:
        ty = 4
    elif found & {'SN', 'SG', 'GS'}:
        ty = 3
    elif found & {'RA', 'DZ'}:
        ty = 2 if found & {'RA', 'DZ'} == {'DZ'} else 1
    elif 'GR' in found:
        ty = 1
    else:
        ty = 7
    return 1, ty, inten


def _rows(text, idx):
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        i = idx.get(r.get('station'))
        if i is None or not r.get('valid'):
            continue
        t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M').replace(tzinfo=dt.timezone.utc).timestamp()
        p, ty, inten = parse(r.get('wxcodes'))
        out.append((i, t, p, ty, inten, ' AUTO ' in (r.get('metar') or '')))
    return out


def table(day, stations, cache_dir=None, csv=None):
    day = dt.datetime(day.year, day.month, day.day)
    fn = os.path.join(cache_dir, f'{day:%Y%m%d}.npz') if cache_dir else None
    if fn and os.path.exists(fn):
        return dict(np.load(fn))
    today = os.environ.get('WW_WX_TODAY') if fn and not csv else None; tf = os.path.join(today, f'{day:%Y%m%d}.npz') if today else None
    if tf and os.path.exists(tf):
        return dict(np.load(tf))
    idx = {s['id']: i for i, s in enumerate(stations)}
    rows = []
    if csv:
        with gzip.open(csv, 'rt') as f:
            rows = _rows(f.read(), idx)
    else:
        b = day + dt.timedelta(days=1)
        for st in sorted({s['state'] for s in stations}):
            q = '&'.join(f'station={s["id"]}' for s in stations if s['state'] == st)
            txt = C.http(f'{IEM}?{q}&data=wxcodes&data=metar&year1={day.year}&month1={day.month}&day1={day.day}&hour1=0&minute1=0'
                         f'&year2={b.year}&month2={b.month}&day2={b.day}&hour2=0&minute2=0'
                         f'&tz=Etc/UTC&format=onlycomma&report_type=3&report_type=4&missing=empty', tries=6, timeout=300).decode()
            rows += _rows(txt, idx)
    a = np.array(rows, dtype=float).reshape(-1, 6)
    T = {'st': a[:, 0].astype(np.int32), 't': a[:, 1].astype(np.int64), 'precip': a[:, 2].astype(np.int8), 'typ': a[:, 3].astype(np.int8),
         'inten': a[:, 4].astype(np.int8), 'auto': a[:, 5].astype(np.int8)}
    if fn and day + dt.timedelta(days=1, hours=3) < dt.datetime.now(dt.timezone.utc).replace(tzinfo=None):   # only whole days
        os.makedirs(cache_dir, exist_ok=True)
        np.savez_compressed(fn, **T)
    elif tf:
        os.makedirs(today, exist_ok=True)
        np.savez_compressed(tf, **T)
    return T
