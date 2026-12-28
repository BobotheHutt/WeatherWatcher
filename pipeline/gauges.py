#!/usr/bin/env python3
"""The rain gauges of Hawaii, or of Puerto Rico and the Virgin Islands (--area puertorico), as pipeline/region.py reads them (docs/RESEARCH.md sections 63 and 64): for every hour of the last 31 days, whether each gauge measured 0.01 in or more.

    python pipeline/gauges.py STATE.json [--days -6]          reads STATE.json when it is there, adds what the feeds have now (HADS: the last 6 hours; --days 2, two days), writes it back

NOAA's feed of the river and mountain gauges (HADS: the running total, PC, every 15 minutes to an hour) and the airports' hourly reports (aviationweather.gov). An hour is the change of the total over it. The state is kept, so a feed that is down
loses only its own hours: the hours known stay, and an hour nobody knows counts as not known (region.py), never as dry. STATE: {"end": the last hour, "st": {id: [lon, lat, one character an hour, oldest first: 0 dry, 1 wet, - not known]},
"now": {id: [minute of its newest report, 1 when 0.01 in or more fell in the hour to it]}, "wx": {airport: [[minute of a report, 1 when it reports rain], ...] of the last 3 hours}}, minutes since 1970; "met": {station: [minute of its newest report, temperature and dew point in deg F, wind in kt]} (hawaii_stations.json, RESEARCH 65), "same": {station: [temperature, since when it has read just that]}. A report stamped over 10 minutes ahead is a wrong clock and is left out"""
import argparse, bisect, collections, datetime as dt, json, os, re, sys, time, urllib.request
import numpy as np
import outside
HADS, METAR = 'https://hads.ncep.noaa.gov/nexhads2/servlet/DecodedData?sinceday={}&hsa=nil&state={}&nesdis_ids=nil&of=1', 'https://aviationweather.gov/api/data/metar?ids={}&format=json&hours=26'
AREAS = {'hawaii': (('HI',), 'gauges.json', 'hawaii_stations.json'), 'puertorico': (('PR', 'VI'), 'puertorico_gauges.json', 'puertorico_stations.json')}      # the feed's states, the rain gauges, the thermometers
KEEP, STUCK = 744, 18 * 60; HOUR = dt.timedelta(hours=1); F = '%Y-%m-%d %H'


def get(u):
    for k in range(2):                                        # at most 45 s for a feed that says nothing: the job has 5 minutes, and the map is made without the gauges' newest hours
        try: return outside.open(urllib.request.Request(u, headers={'User-Agent': 'weatherwatcher'}), timeout=20).read().decode(errors='replace')
        except Exception:
            if k == 1: raise
            time.sleep(2 + 3 * k)


RAIN = re.compile('RA|DZ|SH|UP'); minute = lambda t: int((t - dt.datetime(1970, 1, 1)).total_seconds() // 60)
def falling(wx): return ' '.join(g for g in (wx or '').split() if not re.match(r'VC|[-+]?(BL|DR)', g))      # a report's weather without what does not fall at the airport: showers in the vicinity (VCSH), snow or dust that the wind lifts (BLSN, DRSN). Thunder alone (TS) is no rain either


def use(area): global STATES, SITES, STATIONS; STATES, SITES, f = AREAS[area]; SITES, f = (os.path.join(os.path.dirname(os.path.abspath(__file__)), x) for x in (SITES, f)); STATIONS = json.load(open(f)) if os.path.exists(f) else {}
use('hawaii')
def dew(t, rh): c = (t - 32) / 1.8; g = np.log(min(max(rh, 1), 100) / 100) + 17.625 * c / (243.04 + c); return 243.04 * g / (17.625 - g) * 1.8 + 32


def ahead(t): return t > dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(minutes=10)


def weather(text, met):                                       # the gauges that report temperature (TA), humidity (XR) and wind (US, mph): the newest of each -> met
    P = collections.defaultdict(dict)
    for l in text.splitlines():
        q = l.split('|')
        if len(q) < 5 or q[2] not in ('TA', 'XR', 'US') or q[1] not in STATIONS: continue
        try: t, x = dt.datetime.strptime(q[3], '%Y-%m-%d %H:%M'), float(q[4])
        except ValueError: continue
        if not ahead(t): P[q[1]].setdefault(minute(t), {})[q[2]] = x
    for i, r in P.items():
        T = [t for t, x in r.items() if 10 <= x.get('TA', -99) <= 110]
        if T: t = max(T); x = r[t]; h, w = x.get('XR', -1), x.get('US', -1); met[i] = [t, x['TA'], round(float(dew(x['TA'], h)), 1) if 2 <= h <= 101 else None, round(w * .868976, 1) if 0 <= w <= 100 else None]


def totals(text, last=None):                                             # HADS lines -> {id: {hour: in}}: the total at the end of the hour less that at its start, each the last report up to 20 minutes before
    P, o = collections.defaultdict(dict), {}
    for l in text.splitlines():
        q = l.split('|')
        if len(q) < 5 or q[2] != 'PC': continue
        try: v = float(q[4]); t = dt.datetime.strptime(q[3], '%Y-%m-%d %H:%M')
        except ValueError: continue
        if v >= 0 and not ahead(t): P[q[1]][t] = v
    for i, r in P.items():
        T = sorted(r); at = {}; k = bisect.bisect_right(T, T[-1] - dt.timedelta(minutes=58)) - 1
        if last is not None and k >= 0 and T[-1] - T[k] <= dt.timedelta(minutes=80) and -.001 <= r[T[-1]] - r[T[k]] <= 5: last[i] = [minute(T[-1]), int(r[T[-1]] - r[T[k]] >= .009)]
        for t in T:
            h = t.replace(minute=0); h = h if t == h else h + HOUR
            if (h - t).total_seconds() <= 1200: at[h] = r[t]
        o[i] = {h - HOUR: round(v - at[h - HOUR], 3) for h, v in at.items() if h - HOUR in at and -.001 <= v - at[h - HOUR] <= 5}
    return o


def airports(text, wx=None, met=None):                                           # the report near the end of the hour carries the hour's rain; none stated is none measured
    o = collections.defaultdict(dict)
    for m in json.loads(text):
        t = dt.datetime.fromisoformat(str(m['reportTime'])[:19].replace('Z', '')) if 'obsTime' not in m else dt.datetime.fromtimestamp(m['obsTime'], dt.timezone.utc).replace(tzinfo=None)
        if ahead(t): continue
        if met is not None and m.get('temp') is not None and m['icaoId'] in STATIONS and minute(t) >= met.get(m['icaoId'], [0])[0]: f = lambda c: None if c is None else round(float(c) * 1.8 + 32, 1); w = m.get('wspd'); met[m['icaoId']] = [minute(t), f(m['temp']), f(m.get('dewp')), None if w is None else float(w)]
        if wx is not None: wx.setdefault(m['icaoId'], []).append([minute(t), int(bool(RAIN.search(falling(m.get('wxString')))))])
        if t.minute >= 50: o[m['icaoId']][t.replace(minute=0, second=0)] = float(m.get('precip') or 0) if str(m.get('precip')).upper() != 'T' else 0.
    return o


def update(S, sites, days=-6):
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None); end = now.replace(minute=0, second=0, microsecond=0) - HOUR; new = {}; last, wx, met = dict((S or {}).get('now', {})), {}, dict((S or {}).get('met', {}))
    for nm, f in (('gauges', lambda: (lambda x: (weather(x, met), totals(x, last))[1])(''.join(get(HADS.format(days, x)) for x in STATES))), ('airports', lambda: airports(get(METAR.format(','.join(sorted({i for i in sites if len(i) == 4} | {i for i, v in STATIONS.items() if v[3] == 'asos'})))), wx, met))):
        try: r = f(); new.update(r); print(f'{nm}: {len(r)}, newest hour {max(max(x) for x in r.values() if x):%d %H}Z')
        except Exception as e: print(f'{nm}: none now ({type(e).__name__} {str(e)[:80]})')
    old, e0, st = (S or {}).get('st', {}), dt.datetime.strptime(S['end'], F) if S else end, {}
    for i, p in sites.items():
        a = dict(zip((e0 - HOUR * k for k in range(KEEP - 1, -1, -1)), old[i][2])) if i in old else {}; a.update({h: '1' if v >= .01 else '0' for h, v in new.get(i, {}).items()}); st[i] = [*p, ''.join(a.get(end - HOUR * k, '-') for k in range(KEEP - 1, -1, -1))]
    same = {i: [v[1], (S or {}).get('same', {}).get(i, [None, 0])[1] if (S or {}).get('same', {}).get(i, [None])[0] == v[1] else v[0]] for i, v in met.items()}
    wx = {i: sorted(q for q in v if minute(now) - q[0] <= 180) for i, v in (wx or (S or {}).get('wx', {})).items()}; return {'end': end.strftime(F), 'st': st, 'now': {i: v for i, v in last.items() if i in sites and minute(now) - v[0] <= 180}, 'wx': {i: v for i, v in wx.items() if v}, 'met': {i: v for i, v in met.items() if i in STATIONS and minute(now) - v[0] <= 180}, 'same': {i: v for i, v in same.items() if i in STATIONS}}


class Around:
    """what the gauges around say at places, as research/hawaii/fresh.py: at(lon, lat) -> the inputs g8, g25, g60, h8, h25, day25, n25, mon8, then f8, f25, f60 (the newest reports' hour), a25, a60 (the airports now), fn25. t: now; the last hour used ended 75 minutes before or more"""
    LATE = 75
    def __init__(s, S, t, only=None):
        q = minute(t); P = {i: v[:2] for i, v in S['st'].items()}; f = [(*P[i], v[1]) for i, v in S.get('now', {}).items() if i in P and -5 <= q - v[0] <= 100]; s.rain = {i: (P[i], v) for i, v in S.get('wx', {}).items() if i in P}
        a = [(*P[i], next(x[1] for x in v[::-1] if x[0] <= q)) for i, v in S.get('wx', {}).items() if i in P and any(q - 75 <= x[0] <= q for x in v)]; s.F, s.A = (np.array(x, np.float32).reshape(-1, 3) for x in (f, a))
        end = dt.datetime.strptime(S['end'], F); s.L = (t - dt.timedelta(minutes=s.LATE)).replace(minute=0, second=0, microsecond=0) - HOUR; k = int((end - s.L).total_seconds() // 3600); st = [v for i, v in S['st'].items() if only is None or i in only]; s.X = np.array([[104 * v[0], 111.2 * v[1]] for v in st], np.float32)
        a = np.array([['01-'.index(c) for c in v[2]] for v in st])[:, ::-1]; a = a[:, k:] if k >= 0 else np.pad(a, ((0, 0), (-k, 0)), constant_values=2); ok, wet = (a < 2).astype(np.float32), (a == 1).astype(np.float32); m = slice(24, 744, 3); s.n, s.w = {q: ok[:, :q].sum(1) for q in (1, 3, 24)}, {q: wet[:, :q].sum(1) for q in (1, 3, 24)}; s.n['m'], s.w['m'] = ok[:, m].sum(1), wet[:, m].sum(1)

    def at(s, lon, lat, own=True):                            # own: a gauge counts at its own place (the test left it out)
        D = np.hypot(104 * np.asarray(lon, np.float32)[:, None] - s.X[None, :, 0], 111.2 * np.asarray(lat, np.float32)[:, None] - s.X[None, :, 1]); K = {}
        for km in (8, 25, 60): K[km] = np.exp(-.5 * (D / km) ** 2); K[km][D < (0 if own else .5)] = 0
        f = lambda km, q, a=.3: (K[km] @ s.w[q] + .08 * a) / (K[km] @ s.n[q] + a); return np.column_stack([f(8, 1), f(25, 1), f(60, 1), f(8, 3), f(25, 3), f(25, 24), K[25] @ s.n[1], f(8, 'm', 100), *s.now(lon, lat, own)])

    def now(s, lon, lat, own):
        def near(Z, km, count=False): D = np.hypot(104 * (np.asarray(lon, np.float32)[:, None] - Z[None, :, 0]), 111.2 * (np.asarray(lat, np.float32)[:, None] - Z[None, :, 1])); K = np.exp(-.5 * (D / km) ** 2); K[D < (0 if own else .5)] = 0; n = K.sum(1); return n if count else (K @ Z[:, 2] + .08 * .3) / (n + .3)
        return near(s.F, 8), near(s.F, 25), near(s.F, 60), near(s.A, 25), near(s.A, 60), near(s.F, 25, True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('state'); ap.add_argument('--days', type=int, default=-6); ap.add_argument('--area', default='hawaii'); a = ap.parse_args(); use(a.area); S = json.load(open(a.state)) if os.path.exists(a.state) and os.path.getsize(a.state) else None; S = update(S, json.load(open(SITES)), a.days); json.dump(S, open(a.state, 'w'), separators=(',', ':'))
    print(f"to {S['end']}Z; gauges with that hour {sum(v[2][-1] != '-' for v in S['st'].values())}, with the hour before {sum(v[2][-2] != '-' for v in S['st'].values())} of {len(S['st'])}")
