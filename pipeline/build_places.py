"""Build places.json: the US places that get their own page, with the climate summary each page shows.

Places: every city, town and census-designated place in the 50 states and DC with at least MIN_POP people (Census
Gazetteer for names and locations, ACS 5-year table B01003 for population). Each place gets the long-term climate station
the Almanac uses (same rule as climStation() in the page): the NWS threaded record ("<city> area") nearest within 60 km,
otherwise the nearby station with the longest active record, weighed against distance. For each station: the 1991-2020
monthly normals and the all-time records with their dates, from NOAA ACIS.

Writes OUT (default places.json). Run by .github/workflows/places.yml, which uploads it to R2; the site build reads it.
    python3 pipeline/build_places.py [OUT]
"""
import csv
import datetime as dt
import io
import json
import math
import pathlib
import re
import sys
import time
import unicodedata
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

MIN_POP = 5000
GAZ = 'https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_place_national.zip'
POP = 'https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b01003.dat'
ACIS = 'https://data.rcc-acis.org/'
ROOT = pathlib.Path(__file__).resolve().parent.parent
STATES = ('AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA '
          'RI SC SD TN TX UT VT VA WA WV WI WY').split()
# official names that differ from the name people use
COMMON = {'Nashville-Davidson': 'Nashville', 'Louisville/Jefferson County': 'Louisville', 'Urban Honolulu': 'Honolulu',
          'Lexington-Fayette': 'Lexington', 'Athens-Clarke County': 'Athens', 'Augusta-Richmond County': 'Augusta',
          'Boise City': 'Boise', 'Macon-Bibb County': 'Macon', 'Columbus-Muscogee': 'Columbus', 'Cusseta-Chattahoochee County': 'Cusseta',
          'Ventura (San Buenaventura)': 'Ventura', 'Anaconda-Deer Lodge County': 'Anaconda', 'Butte-Silver Bow': 'Butte',
          'Indianapolis city (balance)': 'Indianapolis', 'Milford city (balance)': 'Milford'}


def get(url, data=None, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, json.dumps(data).encode() if data is not None else None,
                                         {'Content-Type': 'application/json', 'User-Agent': 'weatherwatcher-build'})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(2 * (k + 1))


def acis(svc, q):
    return json.loads(get(ACIS + svc, q))


def km(a, b, c, d):
    p = math.pi / 180
    h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def common_name(name):
    if name in COMMON:
        return COMMON[name]
    base = re.sub(r'(\s+(CDP|[a-z][a-z/ ]*(\([a-z]+\))?))$', '', name).strip()   # drop "city", "town", "CDP", "(balance)" ...
    return COMMON.get(base, base)


def slugify(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def places():
    z = zipfile.ZipFile(io.BytesIO(get(GAZ)))
    rd = csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]), 'latin-1'), delimiter='\t')
    head = [h.strip() for h in next(rd)]
    gaz = {r[0 + head.index('GEOID')]: dict(zip(head, (v.strip() for v in r))) for r in rd}
    pop = {}
    for line in get(POP).decode('latin-1').splitlines():
        if line.startswith('1600000US'):
            g, e = line.split('|')[:2]
            pop[g[9:]] = int(e)
    out, seen = [], {}
    for g, r in gaz.items():
        st = r['USPS'].strip()
        if st not in STATES or pop.get(g, 0) < MIN_POP:
            continue
        name = common_name(r['NAME'].strip())
        p = {'slug': f'{slugify(name)}-{st.lower()}', 'name': name, 'st': st, 'lat': round(float(r['INTPTLAT']), 4),
             'lon': round(float(r['INTPTLONG'].strip()), 4), 'pop': pop[g]}
        if p['slug'] in seen:                     # two places with one name in one state: the larger keeps the plain address
            o = seen[p['slug']]
            small = p if p['pop'] < o['pop'] else o
            if small is o:
                seen[p['slug']] = p; out[out.index(o)] = p
            continue                              # the smaller one is left out for now
        seen[p['slug']] = p
        out.append(p)
    return sorted(out, key=lambda x: -x['pop'])


def stations(today):
    """Every station with a daily maximum temperature record, by state: [sid, name, lat, lon, first year, last date]."""
    thr = {s: (n, la, lo) for s, n, la, lo in json.loads((ROOT / 'site/climate/threaded.json').read_text())}
    out, tsince = [], {}

    def one(st):
        return acis('StnMeta', {'state': st, 'elems': 'maxt', 'meta': 'name,sids,ll,valid_daterange'}).get('meta', [])
    with ThreadPoolExecutor(4) as ex:
        for metas in ex.map(one, STATES):
            for x in metas:
                r = (x.get('valid_daterange') or [[]])[0]
                if not r or not r[0]:
                    continue
                t = next((s for s in x['sids'] if s.endswith(' 9')), None)
                if t:
                    tsince[t.split(' ')[0]] = int(r[0][:4])
                    continue
                if not x.get('ll'):
                    continue
                sid = (next((s for s in x['sids'] if s.endswith(' 2')), None) or x['sids'][0]).split(' ')[0]
                out.append([sid, x['name'], x['ll'][1], x['ll'][0], int(r[0][:4]), r[1]])
    return thr, tsince, out


def title(s):
    return ' '.join(w if any(c.isdigit() for c in w) else w.capitalize() for w in s.lower().split())


def choose(p, thr, tsince, stns, today):
    best = None
    for sid, (name, la, lo) in thr.items():
        k = km(p['lat'], p['lon'], la, lo)
        if k <= 60 and (not best or k < best['km']):
            best = {'sid': sid, 'name': name + ' area', 'km': k, 'since': tsince.get(sid)}
    if best:
        return best
    y0, fresh = today.year - 50, (today - dt.timedelta(days=10)).isoformat()
    for sid, name, la, lo, first, last in stns:
        if abs(lo - p['lon']) > 0.75 or abs(la - p['lat']) > 0.55 or first > y0 or last < fresh:
            continue
        k = km(p['lat'], p['lon'], la, lo)
        score = (today.year - first) - 0.5 * k
        if k > 60 or (best and score <= best['score']):
            continue
        best = {'sid': sid, 'name': title(name), 'km': k, 'score': score, 'since': first}
    return best


def climate(sid, today):
    thr = sid.endswith('thr')
    """Monthly normals and the all-time records of one station."""
    n = acis('StnData', {'sid': sid, 'sdate': '2020-01', 'edate': '2020-12', 'elems': [
        {'name': e, 'interval': 'mly', 'duration': 'mly', 'reduce': r, 'normal': '1'}
        for e, r in (('maxt', 'mean'), ('mint', 'mean'), ('pcpn', 'sum'), ('snow', 'sum'))]})
    num = lambda v: None if v in ('M', None, '') else 0.0 if v == 'T' else float(v)
    normals = [[num(v) for v in row[1:]] for row in n.get('data', [])]
    if len(normals) != 12 or any(r[0] is None or r[1] is None for r in normals):
        normals = None
    yl = lambda e, r: {'name': e, 'interval': 'yly', 'duration': 'yly', 'reduce': {'reduce': r, 'add': 'date'}}
    d = acis('StnData', {'sid': sid, 'sdate': 'por', 'edate': today.isoformat(), 'elems': [
        yl('maxt', 'max'), yl('mint', 'min'), yl('pcpn', 'max'), yl('snow', 'max'), yl('snwd', 'max'),
        {'name': 'avgt', 'interval': 'yly', 'duration': 'yly', 'reduce': 'mean', 'maxmissing': 10},
        {'name': 'pcpn', 'interval': 'yly', 'duration': 'yly', 'reduce': 'sum', 'maxmissing': 10}]})
    rows = d.get('data', [])
    rec = {}

    def ext(i, hi, lim):
        best = None
        for r in rows:
            v, when = num(r[i + 1][0]), r[i + 1][1]
            if v is None or not lim(v):
                continue
            if best is None or (v > best[0] if hi else v < best[0]) or (v == best[0] and when > best[1]):
                best = (v, when)
        return best
    for key, i, hi, lim in (('hi', 0, True, lambda v: v < 135), ('lo', 1, False, lambda v: v > -80),
                            ('wet', 2, True, lambda v: 0.01 <= v < (50 if thr else 15)), ('snow', 3, True, lambda v: 0.1 <= v < (100 if thr else 50)),
                            ('depth', 4, True, lambda v: 1 <= v < 400)):
        b = ext(i, hi, lim)
        if b:
            rec[key] = [b[0], b[1]]
    full = [r for r in rows if int(r[0]) < today.year]
    for key, i, hi in (('warmYr', 5, True), ('coldYr', 5, False), ('wetYr', 6, True), ('dryYr', 6, False)):
        vals = [(num(r[i + 1]), int(r[0])) for r in full if num(r[i + 1]) is not None]
        if len(vals) >= 30:
            v = (max if hi else min)(vals, key=lambda x: (x[0], x[1]) if hi else (x[0], -x[1]))
            rec[key] = [round(v[0], 1 if i == 5 else 2), v[1]]
    rec['years'] = len(full)
    return {'normals': normals, 'rec': rec}


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else 'places.json')
    today = dt.date.today() - dt.timedelta(days=1)
    pl = places()
    print(len(pl), 'places', flush=True)
    thr, tsince, stns = stations(today)
    print(len(stns), 'stations,', len(thr), 'threaded', flush=True)
    sta = {}
    for p in pl:
        b = choose(p, thr, tsince, stns, today)
        if b:
            p['stn'] = b['sid']; p['km'] = round(b['km'], 1)
            sta.setdefault(b['sid'], {'name': b['name'], 'since': b['since']})
    print(len(sta), 'climate stations for', sum(1 for p in pl if 'stn' in p), 'places', flush=True)

    def one(sid):
        try:
            return sid, climate(sid, today)
        except Exception as e:
            print('failed', sid, e, flush=True)
            return sid, None
    with ThreadPoolExecutor(4) as ex:
        for k, (sid, c) in enumerate(ex.map(one, list(sta))):
            if c:
                sta[sid].update(c)
            if k % 250 == 0:
                print(k, 'stations done', flush=True)
    for p in pl:                                   # a station without normals or records gives the page no climate section
        s = sta.get(p.get('stn'))
        if s and not s.get('normals') and not s.get('rec', {}).get('hi'):
            p.pop('stn'); p.pop('km')
    out.write_text(json.dumps({'built': dt.date.today().isoformat(), 'through': today.isoformat(), 'places': pl,
                               'stations': {k: v for k, v in sta.items() if 'rec' in v}}, separators=(',', ':')))
    print('wrote', out, out.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
