#!/usr/bin/env python3
"""Hawaii's rain gauges as pipeline/region.py reads them (docs/RESEARCH.md section 63): for every hour of the last 31 days, whether each gauge measured 0.01 in or more.

    python pipeline/gauges.py STATE.json [--days -6]          reads STATE.json when it is there, adds what the feeds have now (HADS: the last 6 hours; --days 2, two days), writes it back

NOAA's feed of the river and mountain gauges (HADS: the running total, PC, every 15 minutes to an hour) and the airports' hourly reports (aviationweather.gov). An hour is the change of the total over it. The state is kept, so a feed that is down
loses only its own hours: the hours known stay, and an hour nobody knows counts as not known (region.py), never as dry. STATE: {"end": the last hour, "st": {id: [lon, lat, one character an hour, oldest first: 0 dry, 1 wet, - not known]}}"""
import argparse, collections, datetime as dt, json, os, sys, time, urllib.request
import numpy as np
HADS, METAR, SITES = 'https://hads.ncep.noaa.gov/nexhads2/servlet/DecodedData?sinceday={}&hsa=nil&state=HI&nesdis_ids=nil&of=1', 'https://aviationweather.gov/api/data/metar?ids={}&format=json&hours=26', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gauges.json')
KEEP = 744; HOUR = dt.timedelta(hours=1); F = '%Y-%m-%d %H'


def get(u):
    for k in range(3):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'weatherwatcher'}), timeout=40).read().decode(errors='replace')
        except Exception:
            if k == 2: raise
            time.sleep(2 + 3 * k)


def totals(text):                                             # HADS lines -> {id: {hour: in}}: the total at the end of the hour less that at its start, each the last report up to 20 minutes before
    P, o = collections.defaultdict(dict), {}
    for l in text.splitlines():
        q = l.split('|')
        if len(q) < 5 or q[2] != 'PC': continue
        try: v = float(q[4]); t = dt.datetime.strptime(q[3], '%Y-%m-%d %H:%M')
        except ValueError: continue
        if v >= 0: P[q[1]][t] = v
    for i, r in P.items():
        T = sorted(r); at = {}
        for t in T:
            h = t.replace(minute=0); h = h if t == h else h + HOUR
            if (h - t).total_seconds() <= 1200: at[h] = r[t]
        o[i] = {h - HOUR: round(v - at[h - HOUR], 3) for h, v in at.items() if h - HOUR in at and -.001 <= v - at[h - HOUR] <= 5}
    return o


def airports(text):                                           # the report near the end of the hour carries the hour's rain; none stated is none measured
    o = collections.defaultdict(dict)
    for m in json.loads(text):
        t = dt.datetime.fromisoformat(str(m['reportTime'])[:19].replace('Z', '')) if 'obsTime' not in m else dt.datetime.fromtimestamp(m['obsTime'], dt.timezone.utc).replace(tzinfo=None)
        if t.minute >= 50: o[m['icaoId']][t.replace(minute=0, second=0)] = float(m.get('precip') or 0) if str(m.get('precip')).upper() != 'T' else 0.
    return o


def update(S, sites, days=-6):
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None); end = now.replace(minute=0, second=0, microsecond=0) - HOUR; new = {}
    for nm, f in (('gauges', lambda: totals(get(HADS.format(days)))), ('airports', lambda: airports(get(METAR.format(','.join(i for i, p in sites.items() if len(i) == 4)))))):
        try: r = f(); new.update(r); print(f'{nm}: {len(r)}, newest hour {max(max(x) for x in r.values() if x):%d %H}Z')
        except Exception as e: print(f'{nm}: none now ({type(e).__name__} {str(e)[:80]})')
    old, e0, st = (S or {}).get('st', {}), dt.datetime.strptime(S['end'], F) if S else end, {}
    for i, p in sites.items():
        a = dict(zip((e0 - HOUR * k for k in range(KEEP - 1, -1, -1)), old[i][2])) if i in old else {}; a.update({h: '1' if v >= .01 else '0' for h, v in new.get(i, {}).items()}); st[i] = [*p, ''.join(a.get(end - HOUR * k, '-') for k in range(KEEP - 1, -1, -1))]
    return {'end': end.strftime(F), 'st': st}


class Around:
    """what the gauges around say at places, as research/hawaii/ground.py: at(lon, lat) -> the inputs g8, g25, g60, h8, h25, day25, n25, mon8. t: now; the last hour used ended 75 minutes before or more"""
    LATE = 75
    def __init__(s, S, t, only=None):
        end = dt.datetime.strptime(S['end'], F); s.L = (t - dt.timedelta(minutes=s.LATE)).replace(minute=0, second=0, microsecond=0) - HOUR; k = int((end - s.L).total_seconds() // 3600); st = [v for i, v in S['st'].items() if only is None or i in only]; s.X = np.array([[104 * v[0], 111.2 * v[1]] for v in st], np.float32)
        a = np.array([['01-'.index(c) for c in v[2]] for v in st])[:, ::-1]; a = a[:, k:] if k >= 0 else np.pad(a, ((0, 0), (-k, 0)), constant_values=2); ok, wet = (a < 2).astype(np.float32), (a == 1).astype(np.float32); m = slice(24, 744, 3); s.n, s.w = {q: ok[:, :q].sum(1) for q in (1, 3, 24)}, {q: wet[:, :q].sum(1) for q in (1, 3, 24)}; s.n['m'], s.w['m'] = ok[:, m].sum(1), wet[:, m].sum(1)

    def at(s, lon, lat, own=True):                            # own: a gauge counts at its own place (the test left it out)
        D = np.hypot(104 * np.asarray(lon, np.float32)[:, None] - s.X[None, :, 0], 111.2 * np.asarray(lat, np.float32)[:, None] - s.X[None, :, 1]); K = {}
        for km in (8, 25, 60): K[km] = np.exp(-.5 * (D / km) ** 2); K[km][D < (0 if own else .5)] = 0
        f = lambda km, q, a=.3: (K[km] @ s.w[q] + .08 * a) / (K[km] @ s.n[q] + a); return np.column_stack([f(8, 1), f(25, 1), f(60, 1), f(8, 3), f(25, 3), f(25, 24), K[25] @ s.n[1], f(8, 'm', 100)])


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('state'); ap.add_argument('--days', type=int, default=-6); a = ap.parse_args(); S = json.load(open(a.state)) if os.path.exists(a.state) and os.path.getsize(a.state) else None; S = update(S, json.load(open(SITES)), a.days); json.dump(S, open(a.state, 'w'), separators=(',', ':'))
    print(f"to {S['end']}Z; gauges with that hour {sum(v[2][-1] != '-' for v in S['st'].values())}, with the hour before {sum(v[2][-2] != '-' for v in S['st'].values())} of {len(S['st'])}")
