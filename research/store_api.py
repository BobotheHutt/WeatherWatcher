"""The NWS periods held in the store against api.weather.gov (found 2026-12-21: the store had read each period's start as its end, so
amounts, the 12-hour chance and the highs and lows sat one period early, and the store's own check, built from the same reading, passed).

Reads the reference that pipeline/store.py writes with --places (the NWS grid at each place's cell as the store holds it, as intervals in
the API's units) and the API's gridpoint data for the same places, and compares, for the amount, the snowfall, the 12-hour chance and the
highs and lows: how many of the API's periods hold the middle of a store period, and of those how many have the same value
(the API can be a few minutes older or newer than the files); temperature, a single time, as a control.

    python3 store_api.py PLACES.json REF.json
"""
import sys, re, json, datetime as dt, urllib.request

H = {'User-Agent': 'weatherwatcher-research', 'Accept': 'application/geo+json'}
EL = {'quantitativePrecipitation': 0.01, 'snowfallAmount': 0.1, 'probabilityOfPrecipitation': 0.5, 'maxTemperature': 0.5,
      'minTemperature': 0.5, 'temperature': 0.5}


def api(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=60))


def ivs(f):
    out = {}
    for x in f['values']:
        s, d = x['validTime'].split('/')
        a = dt.datetime.fromisoformat(s).astimezone(dt.timezone.utc).replace(tzinfo=None)
        m = re.match(r'P(?:(\d+)D)?T?(?:(\d+)H)?', d)
        out[a] = (int(m.group(1) or 0) * 24 + int(m.group(2) or 0), x['value'])
    return out


def main():
    places = json.load(open(sys.argv[1])); ref = json.load(open(sys.argv[2]))['places']
    n = {k: [0, 0, 0] for k in EL}          # API periods within the store's span, matched by a store period, of those the same value
    for q, (a, b) in enumerate(places):
        r = ref[q]
        if not r:
            continue
        try:
            G = api(api(f'https://api.weather.gov/points/{a},{b}')['properties']['forecastGridData'])['properties']
        except Exception as e:
            print('API failed', a, b, str(e)[:60]); continue
        for k, tol in EL.items():
            mine = ivs(r['grid'][k])
            if not mine:
                continue
            lo, hi = min(mine), max(t + dt.timedelta(hours=L) for t, (L, v) in mine.items())
            theirs = ivs(G[k])
            if k == 'temperature':           # a single time: hour by hour (the API joins equal hours into one period)
                hr = lambda d: {t + dt.timedelta(hours=i): v for t, (L, v) in d.items() for i in range(L)}
                m_, t_ = hr(mine), hr(theirs)
                for t, v in t_.items():
                    if lo <= t < hi and v is not None:
                        n[k][0] += 1
                        if t in m_ and m_[t] is not None:
                            n[k][1] += 1; n[k][2] += abs(m_[t] - v) <= tol
                continue
            for t, (L, v) in theirs.items():
                e = t + dt.timedelta(hours=L)
                if t < lo or e > hi or v is None or L < 6:
                    continue                 # the API's first period is cut at the present hour
                n[k][0] += 1
                # matched: a store period whose middle lies in the API's period (the API states highs 13Z to 02Z, the files 12Z to 00Z)
                hit = [u for u, (Lu, vu) in mine.items() if t <= u + dt.timedelta(hours=Lu / 2) < e]
                if hit:
                    n[k][1] += 1
                    vu = mine[hit[0]][1]
                    n[k][2] += vu is not None and abs(vu - v) <= tol
    for k, (tot, same, val) in n.items():
        print(f'{k}: {tot} API periods (hours for temperature); matched {same} ({same / max(tot, 1):.3f}); of those the same value '
              f'{val / max(same, 1):.3f}')


if __name__ == '__main__':
    main()
