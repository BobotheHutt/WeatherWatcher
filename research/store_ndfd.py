"""Step 3 premise: does the NWS grid as published in the NDFD files (noaa-ndfd-pds) equal what api.weather.gov serves at a place?
The store (docs/REDESIGN.md step 3) must hold the NWS grid as a gridded field; today the Worker reads api.weather.gov per place. Compares, at
about 30 places, the newest NDFD day 1 to 3 file of temperature (YEUZ98), sky cover (YAUZ98) and weather (YWUZ98 index table) at the nearest
2.5 km point with the gridpoint values the API serves for the same valid hours, and prints the agreement and the two update times.
    python3 store_ndfd.py
"""
import os, re, json, datetime as dt, tempfile, urllib.request
import numpy as np, pygrib
import week, t6

PLACES = [(39.10, -94.58), (47.61, -122.33), (39.74, -104.99), (25.76, -80.19), (42.36, -71.06), (33.45, -112.07), (42.89, -78.88),
          (40.76, -111.89), (41.88, -87.63), (29.76, -95.37), (32.78, -96.80), (33.75, -84.39), (44.98, -93.27), (38.63, -90.20),
          (35.47, -97.52), (36.17, -115.14), (45.52, -122.68), (37.77, -122.42), (34.05, -118.24), (46.28, -119.28), (43.62, -116.20),
          (46.87, -96.79), (35.15, -90.05), (30.33, -81.66), (35.23, -80.84), (39.95, -75.17), (40.71, -74.01), (43.05, -76.15),
          (44.48, -73.21), (31.76, -106.49)]
H = {'User-Agent': 'weatherwatcher-research', 'Accept': 'application/geo+json'}
TMP = tempfile.gettempdir()


def api(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=60))


def intervals(f):
    out = []
    for x in f['values']:
        s, d = x['validTime'].split('/')
        a = dt.datetime.fromisoformat(s).replace(tzinfo=None)
        m = re.match(r'P(?:(\d+)D)?T?(?:(\d+)H)?', d); n = int(m.group(1) or 0) * 24 + int(m.group(2) or 0)
        for k in range(n):
            out.append((a + dt.timedelta(hours=k), x['value']))
    return dict(out)


def wxkey(v):      # the API's weather list as coverage:weather pairs, like the NDFD strings
    return '^'.join(sorted(f"{(w.get('coverage') or '')}:{(w.get('weather') or '')}" for w in (v or []) if w.get('weather'))) or ''


def ndfdkey(s):
    m = {'SChc': 'slight_chance', 'Chc': 'chance', 'Lkly': 'likely', 'Def': 'definitely', 'Iso': 'isolated', 'Sct': 'scattered', 'Num': 'numerous',
         'Wide': 'widespread', 'Ocnl': 'occasional', 'Patchy': 'patchy', 'Areas': 'areas', 'Pds': 'periods', 'Frq': 'frequent', 'Brf': 'brief', 'Inter': 'intermittent'}
    w = {'R': 'rain', 'RW': 'rain_showers', 'S': 'snow', 'SW': 'snow_showers', 'T': 'thunderstorms', 'ZR': 'freezing_rain', 'ZL': 'freezing_drizzle',
         'L': 'drizzle', 'IP': 'sleet', 'F': 'fog', 'ZF': 'freezing_fog', 'IF': 'ice_fog', 'BS': 'blowing_snow', 'H': 'haze', 'K': 'smoke', 'BD': 'blowing_dust'}
    out = []
    for e in s.split('^'):
        p = e.split(':')
        if len(p) > 1 and p[1] and p[1] != '<NoWx>':
            out.append(f"{m.get(p[0], p[0])}:{w.get(p[1], p[1])}")
    return '^'.join(sorted(out))


def newest(var, T):
    ks = [k for d in (T.date() - dt.timedelta(days=1), T.date()) for k in week.ndfd_keys(var, d) if k[0] == '8']
    return max(ks, key=lambda k: k[1])


def grid(var, T):
    k = newest(var, T); b = week.FT.http(f'{week.NDFD}/{k[2]}', timeout=600)
    p = os.path.join(TMP, f'sn_{var}.grb'); open(p, 'wb').write(b)
    return k[1], b, p


if __name__ == '__main__':
    T = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    files = {v: grid(v, T) for v in ('temp', 'sky', 'wx')}
    g0 = pygrib.open(files['temp'][2]).message(1); la, lo = g0.latlons()
    idx = [int(np.argmin((la - a) ** 2 + ((lo - b) * np.cos(np.radians(a))) ** 2)) for a, b in PLACES]
    nd = {}
    for v in ('temp', 'sky'):
        for m in pygrib.open(files[v][2]):
            if m.values.size == la.size:
                nd.setdefault(v, {})[m.validDate] = np.ma.filled(np.ma.asarray(m.values, np.float64), np.nan).ravel()[idx]
    for raw, m in zip(t6.raw_messages(files['wx'][1]), pygrib.open(files['wx'][2])):
        if m.values.size == la.size:
            tab = t6.wx_table(raw); ix = np.ma.filled(np.ma.asarray(m.values), -1).ravel()[idx].astype(int)
            nd.setdefault('wx', {})[m.validDate] = [ndfdkey(tab[i]) if 0 <= i < len(tab) else None for i in ix]
    print('NDFD files:', {v: str(files[v][0]) for v in files})
    dT, dS, wx_same, wx_n, upd = [], [], 0, 0, []
    for p, (a, b) in enumerate(PLACES):
        try:
            G = api(api(f'https://api.weather.gov/points/{a},{b}')['properties']['forecastGridData'])['properties']
        except Exception as e:
            print('api fail', a, b, str(e)[:60]); continue
        upd.append(G['updateTime'])
        t, s, w = intervals(G['temperature']), intervals(G['skyCover']), intervals(G['weather'])
        for vt, x in nd['temp'].items():
            if vt in t and t[vt] is not None and np.isfinite(x[p]):
                dT.append((x[p] - 273.15) - t[vt])
        for vt, x in nd['sky'].items():
            if vt in s and s[vt] is not None and np.isfinite(x[p]):
                dS.append(x[p] - s[vt])
        for vt, x in nd['wx'].items():
            if vt in w and x[p] is not None:
                wx_n += 1; wx_same += wxkey(w[vt]) == x[p]
    dT, dS = np.abs(dT), np.abs(dS)
    print('API update times:', min(upd), 'to', max(upd), f'({len(upd)} places)')
    print(f'temperature, {len(dT)} hours: equal within 0.5 C {np.mean(dT <= 0.5):.3f}, within 1.5 C {np.mean(dT <= 1.5):.3f}, max {dT.max():.1f} C')
    print(f'sky cover, {len(dS)} hours: equal within 1 point {np.mean(dS <= 1):.3f}, within 10 {np.mean(dS <= 10):.3f}, max {dS.max():.0f}')
    print(f'weather, {wx_n} hours: same words {wx_same / max(wx_n, 1):.3f}')
