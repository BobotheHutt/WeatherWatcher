"""The store (docs/REDESIGN.md section 1): one value per quantity, place and hour, from the hour before now to day 7, on the NBM's grid of
each area (open point 1, decided by the owner 2026-12-20), composed once per version from the sources section 2 names (step 4b):

    the NBM (pipeline/nbm.py): one run, started at 00, 06, 12 or 18 UTC at least 3 hours before the version (its 6-hour windows are the
        page's 6-hour blocks; the tests read it 3 hours old): temperature, dew point, wind, gust, direction and cloud cover (linear between
        its times), the chance (its 1-hour chance, else its 6-hour chance turned into one hour, POP_FIT;
        toward snow, by the snow share, the chance that snow is falling: pipeline/snowchance.py), the amount and snowfall (its 1-hour
        window, else its 6-hour window spread evenly), thunder (its shortest window holding the hour, capped at the chance), and the highs
        and lows after our days 1 to 3 (and everywhere outside the contiguous US);
    our days 1 to 3 (corr/days/): half the NWS value plus ours for temperature and dew point, our wind; the difference from the NBM fades
        out over 6 hours; the highs and lows of days 1 to 3 likewise;
    our next 12 hours (corr/): temperature, dew point and wind; the difference fades out over 3 hours, and the hour before leans halfway;
    the gust moves with our wind by the same amount (it stays as far above the wind as the NBM has it); a gust not above the wind is none;
    the type as shares of snow and ice, rain the rest (step 4c): our type (type/, the plane valid at the end of the hour: icing at 0.5, else
        snow at 0.5, else rain) to its hour 7, handed over to the later type over its hours 7 to 10 (TYPE_BLEND); the later type is the NBM's
        type shares (held from its time; LATER_TYPE), else the NWS grid's weather (Hawaii and Puerto Rico, where the NBM has no type); fog where the NBM's chance of visibility under 1 mile
        is FOG_PCT or more (held from its time; none where the NBM has no such chance);
    the NWS grid (NDFD files, noaa-ndfd-pds): its temperature and dew point (the official half of days 1 to 3, and the cells the store
        covers), its weather (the later type, and the table the page reads) and its high and low periods.

The station report ("now"), the highs and lows moved onto the curve (reach), the days, nights and words stay in the Worker: they depend on the
place's local time and on the report.

    python3 pipeline/store.py OUT_DIR [--at YYYYmmddHHMM] [--domains conus,ak,hi,pr] [--places places.json REF.json]

Writes OUT_DIR/store/YYYYmmddHHMM/ (the version is the compose time; the hours start 2 hours before its hour): meta.json (the areas in the
order a place is looked up) and per area <area>/grid.bin and <area>/meta.json, and OUT_DIR/store/latest.json:
    grid.bin   a header of uint32 tile offsets (tiles + 1, from the start of the file), then the tiles of 16 x 16 NBM points in row-major
               order, each zlib-compressed int16 little-endian, shape (planes, 16, 16); an empty tile (outside the NWS grid) has length 0
    meta.json  the version, its sources, the steps (hourly to HOURLY_TO hours, then every 3 hours: the Worker draws the hours between,
               linear for INTERP, else held), the planes, the highs and lows' periods, the NBM 6- and 12-hour windows, the weather table,
               the grid
With --places, REF.json holds for each place what the Worker should read there, computed again hour by hour from the inputs at its cell
(ref_place), for the check worker/storecheck.mjs makes before anything is uploaded.
"""
import os, sys, re, json, time, zlib, argparse, tempfile, urllib.parse, datetime as dt
import concurrent.futures as cf
import numpy as np, pygrib, pyproj
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C
import nbm as N
import shelf
import snowchance as SC

DATA = 'https://data.weatherwatcher.net'
NDFD = 'https://noaa-ndfd-pds.s3.amazonaws.com'
TILE = 16
H = 3600
KT_MPH, KMH_MPH = 1.150779, 1 / 1.609344
FADE_OURS, FADE_DAYS = 3, 6
INTERP = ['temp', 'dpt', 'wind', 'gust', 'wdir', 'sky']      # after the hourly part the Worker draws these linear between steps (direction along the shorter arc)
POP_FIT_H6 = (0.8574, -1.7989)
HOURLY_TO = 84                      # hours after the version stored one by one; after that one plane per 6-hour block (checked constant)
# the NDFD files: Y + element letter + area letter + Z + two digits (the day 1 to 3 and day 4 to 7 files of each area)
ELEM = {'temp': 'E', 'td': 'F', 'sky': 'A', 'wdir': 'B', 'wspd': 'C', 'wgust': 'W', 'pop12': 'D', 'qpf': 'I', 'snow': 'S', 'wx': 'J', 'maxt': 'G',
        'mint': 'H'}
# the areas: the NWS grid's area letter and file kinds, and the NBM's grid (the store's grid; the NWS grid is placed on it)
DOMAINS = {'conus': {'area': 'U', 'near': '98', 'far': '97', 'nbm': 'co'}, 'ak': {'area': 'R', 'near': '98', 'far': '97', 'nbm': 'ak'},
           'hi': {'area': 'S', 'near': '98', 'far': '97', 'nbm': 'hi'}, 'pr': {'area': 'A', 'near': '88 98', 'far': '97', 'nbm': 'pr'}}     # Puerto Rico: some elements in 88 files, some in 98
SPAN = {'pop12', 'qpf', 'snow', 'maxt', 'mint'}        # elements with a start and an end; the others hold from their time to the next one
# the NWS planes are kept as int16, value = stored / scale + offset (the check's reference reads the same values)
ENC = {'temp': (100, 273.15), 'td': (100, 273.15), 'maxt': (100, 273.15), 'mint': (100, 273.15), 'sky': (1, 0), 'wdir': (1, 0),
       'wspd': (100, 0), 'wgust': (100, 0), 'pop12': (1, 0), 'qpf': (100, 0), 'snow': (10000, 0)}


def enc(el, v):
    sc, off = ENC[el]
    return np.where(np.isfinite(v), np.clip(np.round((v - off) * sc), -32767, 32767), -32768).astype(np.int16)


def dec(el, a):
    if el == 'wx':
        return a.astype(np.int32)
    sc, off = ENC[el]
    return np.where(a == -32768, np.nan, a / sc + off)
# the stored hourly fields, in plane order: name, scale (value = stored / scale), missing
FIELDS = [('temp', 100, -32768), ('dpt', 100, -32768), ('wind', 100, -32768), ('gust', 100, -32768), ('wdir', 1, -32768), ('sky', 1, -32768),
          ('pop', 1, -32768), ('thunder', 1, -32768), ('flags', 1, -32768), ('wx', 1, -1), ('qpf', 10000, -1), ('snow', 10000, -1),
          ('tsnow', 1000, -32768), ('tice', 1000, -32768), ('fogp', 1, -32768)]
# the type's shares from the NWS grid's weather, as worker/timeline.js typesOf counted them (each entry once; thunderstorms and hail as rain)
KIND = {'rain': 'rain', 'rain_showers': 'rain', 'drizzle': 'rain', 'thunderstorms': 'rain', 'hail': 'rain', 'snow': 'snow', 'snow_showers': 'snow',
        'freezing_rain': 'ice', 'freezing_drizzle': 'ice', 'sleet': 'ice', 'ice_pellets': 'ice'}
FOG_PCT = 15                 # the NBM's chance of visibility under 1 mile that names fog (T8, chosen on development dates)
LATER_TYPE = 'nbm'           # the type after ours: 'nbm' (the NBM's type shares where it has them, else the NWS grid's weather; RESEARCH.md
                             # 43, decided by the owner 2026-12-21) or 'nws' (the NWS grid's weather where it names one, else the NBM's; T6)
TYPE_BLEND = {7: 0.75, 8: 0.5, 9: 0.25}     # our type's weight by its hour (0 to 9) in the handover to the later type (owner, 2026-12-21)
COV = {'SChc': 'slight_chance', 'Chc': 'chance', 'Lkly': 'likely', 'Def': 'definite', 'Iso': 'isolated', 'Sct': 'scattered', 'Num': 'numerous',
       'Wide': 'widespread', 'Ocnl': 'occasional', 'Patchy': 'patchy', 'Areas': 'areas', 'Pds': 'periods', 'Frq': 'frequent', 'Brf': 'brief',
       'Inter': 'intermittent'}
WX = {'R': 'rain', 'RW': 'rain_showers', 'L': 'drizzle', 'ZL': 'freezing_drizzle', 'ZR': 'freezing_rain', 'S': 'snow', 'SW': 'snow_showers',
      'IP': 'ice_pellets', 'T': 'thunderstorms', 'F': 'fog', 'ZF': 'freezing_fog', 'IF': 'ice_fog', 'BS': 'blowing_snow', 'H': 'haze', 'K': 'smoke',
      'BD': 'blowing_dust', 'BN': 'blowing_sand', 'FR': 'frost', 'ZY': 'freezing_spray', 'WP': 'water_spouts', 'VA': 'volcanic_ash'}
TMP = os.environ.get('WW_TMP', tempfile.gettempdir())


def log(*a):
    print(f'[{dt.datetime.now(dt.timezone.utc):%H:%M:%S}]', *a, flush=True)


def ep(t):          # datetime (naive UTC) -> epoch hours
    return int(round((t - dt.datetime(1970, 1, 1)).total_seconds() / H))


def iso(h):
    return (dt.datetime(1970, 1, 1) + dt.timedelta(hours=int(h))).strftime('%Y-%m-%dT%H:00Z')


# ---- the NWS grid (NDFD files) ------------------------------------------------------------------------------------------------------
def ndfd_keys(el, area, day):
    """[(kind, name time, key)] of one element's files of one area and day (kind: the two digits after the area letter)"""
    prefix = f'Y{ELEM[el]}{area}Z'
    out, tok = [], ''
    while True:
        x = C.http(f'{NDFD}/?list-type=2&prefix=wmo/{el}/{day:%Y/%m/%d}/&max-keys=1000{tok}').decode()
        for k in re.findall(r'<Key>([^<]*)</Key>', x):
            m = re.search(prefix + r'(\d\d)_KWBN_(\d{12})$', k)
            if m:
                out.append((m.group(1), dt.datetime.strptime(m.group(2), '%Y%m%d%H%M'), k))
        t = re.search(r'<NextContinuationToken>([^<]*)<', x)
        if not t:
            return out
        tok = '&continuation-token=' + urllib.parse.quote(t.group(1))


def wx_raw(b):
    """the raw GRIB2 messages of a file (the weather strings are in each message's section 2)"""
    out, i = [], 0
    while True:
        i = b.find(b'GRIB', i)
        if i < 0:
            return out
        n = int.from_bytes(b[i + 8:i + 16], 'big'); out.append(b[i:i + n]); i += n


def wx_table(msg):
    """the weather strings of one NDFD weather message (section 2, local use: count at 8..12, bits per character at 18, data from 20)"""
    i = 16
    while i < len(msg) - 4:
        n, s = int.from_bytes(msg[i:i + 4], 'big'), msg[i + 4]
        if s == 2:
            s2 = msg[i:i + n]; nb = s2[18]; data = s2[20:]
            if nb == 8:
                txt = data.decode('ascii', 'replace')
            else:
                bits = ''.join(f'{x:08b}' for x in data); txt = ''.join(chr(int(bits[k:k + nb], 2)) for k in range(0, len(bits) - nb + 1, nb))
            return txt.split('\x00')
        i += n
    return []


def entries(s):
    """one NDFD weather string as the API's list of {coverage, weather}"""
    out = []
    for e in s.split('^'):
        p = e.split(':')
        if len(p) > 1 and p[1] and p[1] != '<NoWx>':
            out.append({'coverage': COV.get(p[0], p[0] or None), 'weather': WX.get(p[1], p[1])})
    return out


_SHAPES = {}


def grib_shape(key):
    """the grid shape (Nj, Ni) of a file's first message, from its grid definition section (the file's first 64 KB; cached)"""
    if key not in _SHAPES:
        b = C.http(f'{NDFD}/{key}', (0, 65535)); i = b.find(b'GRIB') + 16; _SHAPES[key] = None
        while i + 5 <= len(b):
            n, sec = int.from_bytes(b[i:i + 4], 'big'), b[i + 4]
            if sec == 3:
                _SHAPES[key] = (int.from_bytes(b[i + 34:i + 38], 'big'), int.from_bytes(b[i + 30:i + 34], 'big')); break
            i += n
    return _SHAPES[key]


def ndfd(T, D, shape, remap=None, els=None):
    """the NWS grid of one area (D, its DOMAINS entry; shape, its grid's) at compose time T: {element: [(start h, end h or None, int16 plane,
    element)]}, the weather table, the files. With remap ((J, I) of the NWS point nearest each NBM cell, -1 outside), the planes are placed on
    the NBM grid.
    The newest day 1 to 3 file, then the day 4 to 7 file for later times, then an older day 1 to 3 file (at least 2 hours before the newest)
    for times before the newest one's first; the values the API would serve for those earlier hours come from the forecast then in force.
    Every afternoon the day 4 to 7 file moves on a day (21:33 UTC) some 13 minutes before the day 1 to 3 file does (21:46): in between, neither has the
    day after tomorrow's night and the day around it. What lies between the two then comes from the day 4 to 7 file before, which has it (RESEARCH 91)."""
    out, files, table, tidx = {}, {}, [[]], {'[]': 0}
    for el in (els or ELEM):
        ks = [k for d in (T.date() - dt.timedelta(days=1), T.date()) for k in ndfd_keys(el, D['area'], d) if k[1] <= T]
        on = lambda k: grib_shape(k[2]) == tuple(shape)          # a file on the area's grid (Alaska's 6 km files and others are not)
        k8 = [k for k in sorted([k for k in ks if k[0] in D['near'].split()], key=lambda k: k[1])]
        k7 = sorted([k for k in ks if k[0] in D['far'].split()], key=lambda k: k[1])
        n8 = next((k for k in reversed(k8) if on(k)), None); n7 = next((k for k in reversed(k7) if on(k)), None)
        pick = ([n8] if n8 else []) + ([n7] if n7 else [])
        if n8:
            o8 = next((k for k in reversed(k8) if k[1] <= n8[1] - dt.timedelta(hours=2) and on(k)), None)
            if o8:
                pick.append(o8)
        if not pick:
            out[el] = []; log('NWS grid', el, 'no file'); continue
        got, lim, hole = {}, {}, None
        for fi, (kind, when, key) in enumerate(pick):            # the older day 4 to 7 file is put on the list below, when it is needed
            b = C.http(f'{NDFD}/{key}', timeout=600)
            p = os.path.join(TMP, f'store_{D["area"]}_{el}.grb'); open(p, 'wb').write(b)
            raws = wx_raw(b) if el == 'wx' else None
            for n, m in enumerate(pygrib.open(p)):
                if m.values.shape != tuple(shape):
                    continue                          # another grid of the area (Alaska's 6 km files)
                if m.validDate.minute or m.validDate.second:
                    continue                          # a partial period starting at the issue time (seen: amounts from 01:30 to 06:00)
                if el in SPAN:
                    # a period's message is valid at its start (pygrib's validDate); its end is in the end-of-interval keys
                    assert int(m['indicatorOfUnitForTimeRange']) == 1, 'time range not in hours'
                    end = dt.datetime(m['yearOfEndOfOverallTimeInterval'], m['monthOfEndOfOverallTimeInterval'], m['dayOfEndOfOverallTimeInterval'],
                                      m['hourOfEndOfOverallTimeInterval'], m['minuteOfEndOfOverallTimeInterval'])
                    s, e = ep(m.validDate), ep(end)
                    if end.minute or e - s != int(m['lengthOfTimeRange']):
                        log('NWS grid', el, 'period', m.validDate, 'to', end, 'is not its', m['lengthOfTimeRange'], 'hours: a partial first period, not used')
                        continue
                else:
                    s, e = ep(m.validDate), None
                # the newest day 1 to 3 file first; the day 4 to 7 file only after its end; the older day 1 to 3 file only before its start
                if s in got or (hole and key == hole[2] and not hole[0] < s < hole[1]):
                    continue
                if fi > 0 and lim and ((kind in D['far'].split() and s < lim['end']) or (kind in D['near'].split() and (e if e is not None else s + 1) > lim['start'])):
                    continue
                if el == 'wx':
                    tab = wx_table(raws[n]); codes = np.full(len(tab) + 1, 0, np.int32)
                    for q, st in enumerate(tab):
                        e_ = entries(st); key_ = json.dumps(e_, sort_keys=True)
                        if key_ not in tidx:
                            tidx[key_] = len(table); table.append(e_)
                        codes[q] = tidx[key_]
                    ix = np.ma.filled(np.ma.asarray(m.values), -1).astype(np.int64)
                    v = np.where((ix >= 0) & (ix < len(tab)), codes[np.clip(ix, 0, len(tab))], -1).astype(np.int16)
                else:
                    v = enc(el, np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 9000), np.nan))
                v = v.reshape(shape)
                if remap is not None:
                    J, I = remap
                    v = np.where(J >= 0, v[np.clip(J, 0, shape[0] - 1), np.clip(I, 0, shape[1] - 1)], -1 if el == 'wx' else -32768).astype(np.int16)
                got[s] = (e, v)
            os.remove(p)
            if fi == 0 and got:
                lim = {'start': min(got), 'end': max((v[0] if v[0] is not None else t + 1) for t, v in got.items())}
            files.setdefault(el, []).append(f'{key.split("/")[-1]}')
            if n8 and n7 and key == n7[2] and lim and hole is None:
                a, b = max(s for s in got if s < lim['end']), min((s for s in got if s >= lim['end']), default=None)
                before = next((k for k in reversed(k7) if k[1] < n7[1] and on(k)), None)
                if b is not None and b - a > (24 if el in SPAN else 6) and before:
                    hole = (a, b, before[2]); pick.append(before); log('NWS grid', el, 'nothing between', iso(a), 'and', iso(b), '- from the file before,', before[2].split('/')[-1])
        ss = sorted(got)
        if el in SPAN:      # a period overlapped by one that starts later is dropped
            ss = [x for x in ss if not any(x < y < got[x][0] for y in ss)]
            out[el] = [(s, got[s][0], got[s][1], el) for s in ss]
        else:   # each value holds until the next time; the last for as long as the step before it
            out[el] = [(s, (ss[i + 1] if i + 1 < len(ss) else s + (s - ss[i - 1] if i else 1)), got[s][1], el) for i, s in enumerate(ss)]
        log('NWS grid', el, len(ss), 'times', files[el])
    return out, table, files


# ---- our parts and the NBM, from the bucket -----------------------------------------------------------------------------------------
def tiled(path, meta, dtype, nplanes, shape, tile):
    b = C.http(f'{DATA}/{path}/grid.bin', timeout=600)
    o, (ny, nx) = meta['offsets'], shape
    out = np.empty((nplanes, ny, nx), dtype)
    k = 0
    for a in range(meta.get('tiles_y', -(-ny // tile))):
        for c in range(meta['tiles_x']):
            t = np.frombuffer(zlib.decompress(b[o[k]:o[k + 1]]), dtype).reshape(nplanes, tile, tile)
            blk = out[:, a * tile:(a + 1) * tile, c * tile:(c + 1) * tile]
            blk[...] = t[:, :blk.shape[1], :blk.shape[2]]; k += 1
    return out


def part(P, name, maxage, T):
    x = P.get(name)
    if not x:
        return None, None
    if (T - dt.datetime.strptime(x['issue'], '%Y-%m-%dT%H:%MZ')).total_seconds() > maxage * H:
        log(name, 'is older than', maxage, 'hours: not used'); return None, None
    return x, json.loads(C.http(f'{DATA}/{x["path"]}/meta.json'))


def nbm_thunder(run, dom):
    """{(start h, end h): plane %} the NBM's thunderstorm chances of one run, every window it has"""
    def one(fh):
        url = f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{fh:03d}.{dom}.grib2'
        try:
            lines = C.http(url + '.idx').decode().splitlines()
        except Exception:
            return {}
        got = {}
        for j, l in enumerate(lines):
            m = re.search(r':TSTM:surface:(\d+)-(\d+) hour acc fcst:probability forecast', l)
            if m and int(m.group(2)) == fh:
                a = int(l.split(':')[1]); b = int(lines[j + 1].split(':')[1]) - 1 if j + 1 < len(lines) else ''
                g = pygrib.fromstring(C.http(url, (a, b)))
                v = np.ma.filled(np.ma.asarray(g.values, np.float32), np.nan)
                got[(ep(run) + int(m.group(1)), ep(run) + fh)] = np.where(np.isfinite(v), np.clip(np.rint(v), 0, 100), 255).astype(np.uint8)
        return got
    out = {}
    with cf.ThreadPoolExecutor(8) as ex:
        for g in ex.map(one, range(1, 265)):
            out.update(g)
    return out


# ---- the blend, for one band of rows (vectorized over the cells, along the hours) ---------------------------------------------------
def held(ivs, hours, sl, kind='f'):
    """(hours, cells) the value of the interval holding each hour; NaN (or -1 for codes) where none"""
    out = np.full((len(hours),) + ivs[0][2][sl].shape, np.nan if kind == 'f' else -1, np.float64 if kind == 'f' else np.int32)
    for s, e, v, el in ivs:
        x = None
        for k, h in enumerate(hours):
            if s <= h < e:
                x = dec(el, v[sl]) if x is None else x
                out[k] = x
    return out


def series(S, el, hours, sl):
    """(hours, cells) an NBM field at each hour: its value at the NBM's times (hourly, then 3-hourly), linear between them (the direction
    along the shorter arc); NaN outside its times"""
    T, A_ = S['nbm']['inst'][el], S['nbm']['A']
    ts = [t for t, a, k in T]
    def at(q):
        t, a, k = T[q]
        return N.dec(el, np.asarray(A_[a][k][sl])).reshape(-1)
    out = np.full((len(hours), int(np.prod([x.stop - x.start for x in sl]))), np.nan)
    cache = {}
    for i, h in enumerate(hours):
        if not ts or h < ts[0] or h > ts[-1]:
            continue
        b = next(q for q, t in enumerate(ts) if t >= h)
        vb = cache.setdefault(b, at(b))
        if ts[b] == h:
            out[i] = vb; continue
        a = b - 1; va = cache.setdefault(a, at(a)); f = (h - ts[a]) / (ts[b] - ts[a])
        out[i] = (va + f * ((vb - va + 540) % 360 - 180) + 360) % 360 if el == 'wdir' else va + f * (vb - va)
    return out


def held_nbm(S, el, hours, sl):
    """(hours, cells) an NBM field at the latest of its times at or before each hour (NaN before its first and where it has none)"""
    T, A_ = S['nbm']['inst'][el], S['nbm']['A']
    out = np.full((len(hours), int(np.prod([x.stop - x.start for x in sl]))), np.nan)
    cache = {}
    for i, h in enumerate(hours):
        q = max((q for q, (t, a, k) in enumerate(T) if t <= h), default=None)
        if q is None or (q == len(T) - 1 and h > T[q][0] + 3):
            continue
        if q not in cache:
            t, a, k = T[q]; cache[q] = N.dec(el, np.asarray(A_[a][k][sl])).reshape(-1)
        out[i] = cache[q]
    return out


def window(S, el, s, e, sl):
    """an NBM window's plane (cells) in its stored units, or None"""
    x = S['nbm']['win'][el].get((s, e))
    if x is None:
        return None
    a, k = x
    return N.dec(el, np.asarray(S['nbm']['A'][a][k][sl])).reshape(-1)


def blend(S, hours, sl, nb):
    """the stored fields of the cells of one band (step 4b, docs/REDESIGN.md section 2). sl selects the band (rows) of the NBM grid, nb the
    same rows on the NWS grid placed on the NBM grid. Returns {field: (hours, cells) float64 (NaN missing)} and the hi/lo values.
    The NBM fills temperature, dew point, wind, gust, direction, cloud cover, chance, amount, snowfall and thunder; our next 12 hours and our
    days 1 to 3 (half the NWS value plus ours) replace its temperature, dew point and wind where they have them; the type is ours, handed over
    to the NBM's type shares (else the NWS grid's weather) over our hours 7 to 10 (step 4c); fog is the NBM's chance of visibility under 1 mile at
    FOG_PCT or more; the cells are those the NWS grid covers."""
    G = S['ndfd']; nh = len(hours)
    f = lambda el, kind='f': held(G[el], hours, nb, kind).reshape(nh, -1) if G[el] else np.full((nh, nb_cells(nb)), np.nan)
    otemp = (f('temp') - 273.15) * 1.8 + 32; otd = (f('td') - 273.15) * 1.8 + 32       # the NWS grid (official): days 1 to 3 and the cells
    cover = np.isfinite(otemp).any(0)
    F_ = lambda k: (series(S, k, hours, sl) - 273.15) * 1.8 + 32
    temp, dpt = F_('temp'), F_('td')
    wind, gust = series(S, 'wspd', hours, sl) * 3.6 * KMH_MPH, series(S, 'wgust', hours, sl) * 3.6 * KMH_MPH
    sky, wdir = series(S, 'sky', hours, sl), series(S, 'wdir', hours, sl)
    wx = held(G['wx'], hours, nb, 'i').reshape(nh, -1)
    nc = temp.shape[1]
    # amounts: the NBM's 1-hour window, else its 6-hour window spread evenly, in inches; 0 where none
    def amount(el, scale):
        o = np.zeros((nh, nc))
        for k, h in enumerate(hours):
            v = window(S, el, h, h + 1, sl); n = 1
            if v is None:
                a6 = h // 6 * 6; v = window(S, el, a6, a6 + 6, sl); n = 6
            if v is not None:
                o[k] = np.nan_to_num(v, nan=0.0) * scale / 25.4 / n
        return o
    qpf, snow = amount('qpf', 1.0), amount('snow', 1000.0)
    src = np.zeros(temp.shape, np.int8)
    w0 = wind.copy()
    # days 1 to 3 (linear between their steps): half the NWS value plus ours; the difference from the NBM fades out over 6 hours after
    if S['days'] is not None:
        Dt, D = S['days']['t'], S['days']['planes']
        A_ = (slice(None),) + sl
        th = interp3(Dt, val10(D[0][A_]), hours); dh = interp3(Dt, val10(D[1][A_]), hours); dw = interp3(Dt, val10(D[2][A_], True), hours)
        ok = np.isfinite(th) & np.isfinite(otemp) & np.isfinite(temp)
        nt = otemp / 2 + th
        nd = np.where(np.isfinite(dh) & np.isfinite(otd), otd / 2 + dh, dpt)
        dT = np.where(ok, nt - temp, np.nan); dD = np.where(ok, np.where(np.isfinite(nd) & np.isfinite(dpt), nd - dpt, 0.0), np.nan)
        temp = np.where(ok, nt, temp); dpt = np.where(ok & np.isfinite(nd), nd, dpt); wind = np.where(ok & np.isfinite(dw), dw, wind)
        src[ok] = 1
        fade_after(temp, ok, dT, FADE_DAYS); fade_after(dpt, ok, dD, FADE_DAYS)
    # our next 12 hours (exact hours), the difference fading out over 3 hours after the last, and the hour before the first leaning halfway
    if S['ours'] is not None:
        O = np.full((3, nh, nc), np.nan)
        for L, h in enumerate(S['ours']['t']):
            if h in hours:
                x = S['ours']['planes'][:, L][(slice(None),) + sl].reshape(3, -1)
                O[:, hours.index(h)] = np.stack([val10(x[0]), val10(x[1]), val10(x[2], True)])
        ok = np.isfinite(O[0]) & np.isfinite(temp)
        dT = np.where(ok, O[0] - temp, np.nan); dD = np.where(ok, np.where(np.isfinite(O[1]) & np.isfinite(dpt), O[1] - dpt, 0.0), np.nan)
        temp = np.where(ok, O[0], temp); dpt = np.where(ok & np.isfinite(O[1]), O[1], dpt); wind = np.where(ok & np.isfinite(O[2]), O[2], wind)
        src[ok] = 2
        fade_after(temp, ok, dT, FADE_OURS); fade_after(dpt, ok, dD, FADE_OURS)
        fade_before(temp, ok, dT); fade_before(dpt, ok, dD)
    # the gust moves with our wind by the same amount, so it stays as far above the wind as the NBM has it (a factor of the two winds
    # gave 346 mph where the NBM wind was 0.07 mph, 2026-12-21); a gust not above the wind is none
    sc = np.isfinite(gust) & np.isfinite(wind) & np.isfinite(w0) & (wind != w0)
    gust = np.where(sc, gust + (wind - w0), gust)
    gust = np.where(np.isfinite(gust) & np.isfinite(wind) & (gust <= wind), np.nan, gust)
    # our type: the plane valid at the end of the hour
    tcode = np.zeros(temp.shape, np.int8)
    if S['type'] is not None:
        for L, v in enumerate(S['type']['t']):
            h = v - 1
            if h in hours:
                k = hours.index(h)
                sn, ic = S['type']['snow'][L][sl].reshape(-1), S['type']['ice'][L][sl].reshape(-1)
                ok = np.isfinite(sn) & np.isfinite(ic)
                tcode[k] = np.where(ok, np.where(ic >= 0.5, 3, np.where(sn >= 0.5, 2, 1)), 0)
    # the type as shares of snow and ice (rain the rest): ours (one type) to its hour 7, then handed over to the later type by hour 10 (weights
    # TYPE_BLEND); the later type per LATER_TYPE (the NBM's shares, else the NWS grid's weather); none where neither has one
    WS = S['wxshare']
    named = (wx >= 0) & WS['named'][np.clip(wx, 0, None)]
    bsn, bic = held_nbm(S, 'snowshare', hours, sl) / 100, held_nbm(S, 'iceshare', hours, sl) / 100
    if LATER_TYPE == 'nbm':
        named = named & ~(np.isfinite(bsn) & np.isfinite(bic))
    lsn = np.where(named, WS['snow'][np.clip(wx, 0, None)], bsn)
    lic = np.where(named, WS['ice'][np.clip(wx, 0, None)], bic)
    lok = np.isfinite(lsn) & np.isfinite(lic)
    osn = (tcode == 2).astype(np.float64); oic = (tcode == 3).astype(np.float64)
    wo = np.zeros(nh)
    if S['type'] is not None:
        for L, v in enumerate(S['type']['t']):
            if v - 1 in hours:
                wo[hours.index(v - 1)] = TYPE_BLEND.get(L, 1.0) if L < 10 else 0.0
    wo = wo[:, None] * (tcode > 0)
    tsnow = np.where(tcode > 0, np.where(lok, wo * osn + (1 - wo) * lsn, osn), np.where(lok, lsn, np.nan))
    tice = np.where(tcode > 0, np.where(lok, wo * oic + (1 - wo) * lic, oic), np.where(lok, lic, np.nan))
    # fog: the NBM's chance of visibility under 1 mile at FOG_PCT or more; none where it has no such chance (past about 78 hours, and in areas
    # without it)
    fogp = held_nbm(S, 'vis1', hours, sl)
    fog = (fogp >= FOG_PCT).astype(np.int8)
    # the chance: the NBM's 1-hour chance, else its 6-hour chance turned into one hour (POP_FIT); 0 where it has neither
    pop = np.zeros(temp.shape); psrc = np.zeros(temp.shape, np.int8)
    for k, h in enumerate(hours):
        v1 = window(S, 'pop', h, h + 1, sl)
        if v1 is not None:
            ok1 = np.isfinite(v1); pop[k] = np.where(ok1, v1, 0.0); psrc[k] = np.where(ok1, 1, 0); continue
        a6 = h // 6 * 6; v6 = window(S, 'pop', a6, a6 + 6, sl)
        if v6 is not None:
            q = np.clip(np.nan_to_num(v6) / 100.0, 0.005, 0.995)
            c6 = np.floor(100 * (1 / (1 + np.exp(-(POP_FIT_H6[0] * np.log(q / (1 - q)) + POP_FIT_H6[1])))) + 0.5)
            ok6 = np.isfinite(v6); pop[k] = np.where(ok6, c6, 0.0); psrc[k] = np.where(ok6, 2, 0)
    # toward snow, the chance that it is falling (snowchance.py), from the NBM's own fields; none where it is too warm for snow
    fall = np.full(temp.shape, np.nan)
    ends = sorted({h + 1 for h in hours} | {h // 6 * 6 + q for h in hours for q in (3, 6)}); at_ = {h: q for q, h in enumerate(ends)}
    nt, nd_, ns = (series(S, el, ends, sl) for el in ('temp', 'td', 'sky')); run_h = S['nbm'].get('run_h', hours[0])
    for k, h in enumerate(hours):
        x = [window(S, el, h, h + 1, sl) for el in ('pop', 'psn', 'qpf', 'snow')]; e = at_[h + 1]
        with np.errstate(invalid='ignore'):
            if x[0] is not None:                   # an hour with its own chance: the hourly fit, or none
                if all(v is not None for v in x):
                    fall[k] = np.where(nt[e] < SC.MAX_K, SC.hour(*x, nt[e], nd_[e], ns[e]), np.nan)
                continue
            a6 = h // 6 * 6; x = [window(S, el, a6, a6 + 6, sl) for el in ('pop', 'qpf', 'snow')]; b, c = at_[a6 + 3], at_[a6 + 6]
            if all(v is not None for v in x):
                t_ = (nt[b] + nt[c]) / 2
                fall[k] = np.where(t_ < SC.MAX_K, SC.block(*x, t_, (nd_[b] + nd_[c]) / 2, (ns[b] + ns[c]) / 2, a6 + 3 - run_h), np.nan)
    pop = SC.shown(pop, fall, np.round(tsnow * 1000) / 1000)
    # thunder: the NBM's shortest window holding the hour, capped at the hour's chance
    thunder = np.zeros(temp.shape)
    for k, h in enumerate(hours):
        w = S['thunder_win'].get(h)
        if w is not None:
            thunder[k] = np.nan_to_num(window(S, 'tstm', w[0], w[1], sl), nan=0.0)
    thunder = np.minimum(thunder, pop)
    flags = psrc + 4 * src + 16 * tcode + 64 * fog
    out = {'temp': temp, 'dpt': dpt, 'wind': wind, 'gust': gust, 'wdir': wdir, 'sky': sky, 'pop': pop, 'thunder': thunder,
           'flags': flags.astype(np.float64), 'wx': np.where(wx >= 0, wx, np.nan).astype(np.float64), 'qpf': qpf, 'snow': snow,
           'tsnow': tsnow, 'tice': tice, 'fogp': fogp}
    for k_ in out:                       # the cells the NWS grid covers (its weather and, in the contiguous US, its half of days 1 to 3)
        out[k_] = np.where(cover[None, :], out[k_], np.nan)
    # the stated highs and lows, on the NWS grid's periods: ours (half the NWS value plus the correction) where our period holds the middle;
    # after our days 1 to 3 (and everywhere outside the contiguous US) the NBM's maximum or minimum over the same 12 hours; else the NWS value
    hl = []
    for el, kind in (('maxt', 'max'), ('mint', 'min')):
        for s, e, v, el_ in G[el]:
            x = (dec(el_, v[nb]).reshape(-1) - 273.15) * 1.8 + 32
            o = None
            if e - s >= 6 and S['days'] is not None:
                mid = s + (e - s) / 2
                for q, p in enumerate(S['days']['hilo']):
                    if p['kind'] == kind and p['s'] <= mid < p['e']:
                        o = val10(S['days']['hl'][q][sl].reshape(-1))
                        o = np.where(np.isfinite(o) & np.isfinite(x), x / 2 + o, np.nan)
                        break
            # in the contiguous US the NBM's value only after our days 1 to 3 (days 4 to 7, decision A); before, the NWS value as until now
            nbv = window(S, el, s, e, sl) if S['days'] is None or s >= max(p['e'] for p in S['days']['hilo']) else None
            nbv = None if nbv is None else (nbv - 273.15) * 1.8 + 32
            y = x if nbv is None else np.where(np.isfinite(nbv), nbv, x)
            if o is not None:
                y = np.where(np.isfinite(o), o, y)
            hl.append(np.where(cover, y, np.nan))
    return out, hl


def val10(x, wind=False):
    """stored tenths (int16, -32768 missing) -> values as the Worker reads them: x / 10, wind then times KT_MPH"""
    v = np.where(x == -32768, np.nan, x / 10)
    return v * KT_MPH if wind else v


def nb_cells(nb):
    return int(np.prod([s.stop - s.start for s in nb]))


def interp3(ts, planes, hours):
    """the 3-hourly series at each hour, linear between steps (as at3 in worker/timeline.js); NaN outside or where a step is missing"""
    P = planes.reshape(len(ts), -1); out = np.full((len(hours), P.shape[1]), np.nan)
    for k, h in enumerate(hours):
        if h < ts[0] or h > ts[-1]:
            continue
        b = next(i for i, t in enumerate(ts) if t >= h)
        if ts[b] == h:
            out[k] = P[b]
        else:
            a = max(0, b - 1); out[k] = P[a] + (P[b] - P[a]) * ((h - ts[a]) * 3600000) / ((ts[b] - ts[a]) * 3600000)   # in ms, as the Worker
    return out


def fade_after(x, ok, d, n):
    """after each cell's last hour with ok, add its difference at that hour times 1 - k / (n + 1) to the next n hours (where x is a value)"""
    nh = x.shape[0]
    has = ok.any(0); last = nh - 1 - np.argmax(ok[::-1], 0)
    dl = d[last, np.arange(x.shape[1])]
    for k in range(1, n + 1):
        i = last + k; m = has & (i < nh)
        cols = np.nonzero(m)[0]
        if not len(cols):
            continue
        r = i[cols]; v = x[r, cols]
        x[r, cols] = np.where(np.isfinite(v), v + dl[cols] * (1 - k / (n + 1)), v)


def fade_before(x, ok, d):
    first = np.argmax(ok, 0); m = ok.any(0) & (first > 0)
    cols = np.nonzero(m)[0]
    if len(cols):
        r = first[cols] - 1; v = x[r, cols]
        x[r, cols] = np.where(np.isfinite(v), v + d[first[cols], cols] * 0.5, v)


# ---- main -----------------------------------------------------------------------------------------------------------------------------
NDFD_SHAPE = None             # the shape of the NWS planes as held (on the NBM grid once placed there)


def grid_of(m):
    """the store's grid from an NBM message: for the Worker (the projection, the first point projected, the signed spacing), the projection,
    and the cell centers"""
    pp = m.projparams; R = pp.get('a', 6371200.0); proj = pyproj.Proj(pp)
    lat1, lon1 = m['latitudeOfFirstGridPointInDegrees'], m['longitudeOfFirstGridPointInDegrees']
    x1, y1 = proj(lon1 - 360 if lon1 > 180 else lon1, lat1)
    dx = m['DxInMetres'] if m.valid_key('DxInMetres') else m['DiInMetres']
    dy = m['DyInMetres'] if m.valid_key('DyInMetres') else m['DjInMetres']
    if not m['jScansPositively']:
        dy = -dy
    ny, nx = m.values.shape
    g = {'proj': pp['proj'], 'nx': int(nx), 'ny': int(ny), 'radius_m': float(R), 'lat_ts': float(pp.get('lat_ts', 0)), 'lon_0': float(pp['lon_0']),
         'x1': float(x1), 'y1': float(y1), 'dx_m': float(dx), 'dy_m': float(dy)}
    jj, ii = np.mgrid[0:ny, 0:nx]
    lon, lat = proj(x1 + ii * dx, y1 + jj * dy, inverse=True)
    return g, proj, lat, lon


def ij_of(g, proj, lat, lon):
    if g['proj'] == 'lcc':
        return lcc_ij(g, lat, lon)
    x, y = proj(lon, lat)
    return int(np.floor((y - g['y1']) / g['dy_m'] + 0.5)), int(np.floor((x - g['x1']) / g['dx_m'] + 0.5))


def newest_nws(T, D):
    """the newest day 1 to 3 temperature file of an area: its first message (for the grid)"""
    ks = sorted([k for d in (T.date() - dt.timedelta(days=1), T.date()) for k in ndfd_keys('temp', D['area'], d) if k[0] in D['near'].split() and k[1] <= T],
                key=lambda k: k[1])
    p = os.path.join(TMP, f'store_g_{D["area"]}.grb'); open(p, 'wb').write(C.http(f'{NDFD}/{ks[-1][2]}', timeout=600))
    m = pygrib.open(p).message(1); os.remove(p)
    return m


NWS_ELS = ('temp', 'td', 'wx', 'maxt', 'mint')      # what the store still takes from the NWS grid (step 4b): days 1 to 3, the weather, the periods


def nbm_run(V, last_h, dom):
    """the NBM run: started at 00, 06, 12 or 18 UTC (its 6-hour windows are the page's 6-hour blocks) at least 3 hours before the version
    (as the tests read it, and its first hour before the store's first), the newest whose file for last_h is out"""
    h0 = (ep(V) - 3) // 6 * 6
    for k in range(4):
        R = dt.datetime(1970, 1, 1) + dt.timedelta(hours=h0 - 6 * k)
        fh = N.file_hour(last_h - (h0 - 6 * k))
        if N.exists(N.url(R, fh, dom) + '.idx'):
            return R
    raise RuntimeError(f'no NBM run of the last 24 hours reaches {iso(last_h)}')


def day_end(e):
    """the end of the store's hours where the NWS grid's end at the epoch hour e (about 8 PM Pacific on its last day): the next 16 UTC, by which that day is over (6 AM) everywhere from Puerto Rico to Hawaii. A day is 6 AM to 6 AM, the last one too
    (the owner, 2026-12-29); the Worker leaves out what follows a place's own 6 AM (wholeDays, worker/timeline.js)"""
    return e + (16 - e) % 24


def nws_end(T, D, shape):
    """the end of the area's newest day 4 to 7 temperature file, as ndfd() reads it: its last time and the step before it; None without one. Read before the NBM, so that the NBM is fetched as far as the store goes and no further"""
    ks = sorted([k for d in (T.date() - dt.timedelta(days=1), T.date()) for k in ndfd_keys('temp', D['area'], d) if k[0] in D['far'].split() and k[1] <= T], key=lambda k: k[1])
    for k in reversed(ks):
        if grib_shape(k[2]) != tuple(shape):
            continue
        p = os.path.join(TMP, f'store_e_{D["area"]}.grb'); open(p, 'wb').write(C.http(f'{NDFD}/{k[2]}', timeout=600))
        t = sorted({ep(m.validDate) for m in pygrib.open(p)}); os.remove(p)
        return None if len(t) < 2 else 2 * t[-1] - t[-2]
    return None


def last_night(nd, win, end):
    """the NWS grid has no low for the night its last day ends with (and a period of its own may be missing): the NBM's 12-hour periods of the same hours after the grid's last one are added to the list, without an NWS value, so that blend() and ref_place() take the NBM's"""
    for el, h in (('maxt', 12), ('mint', 0)):
        if nd[el]:
            none = np.full_like(nd[el][-1][2], -32768); a = nd[el][-1][1]
            nd[el] += [(s, e, none, el) for s, e in sorted(win[el]) if e - s == 12 and s % 24 == h and s >= a and e <= end]


def lcc_grid(m):
    """the contiguous US grid for the Worker's lccIJ, from an NBM message"""
    return {'proj': 'lcc', 'nx': int(m['Nx']), 'ny': int(m['Ny']), 'dx_m': float(m['DxInMetres']), 'dy_m': float(m['DyInMetres']),
            'lat1': float(m['latitudeOfFirstGridPointInDegrees']), 'lon1': float(m['longitudeOfFirstGridPointInDegrees']),
            'lov': float(m['LoVInDegrees']), 'latin1': float(m['Latin1InDegrees']), 'latin2': float(m['Latin2InDegrees']),
            'lad': float(m['LaDInDegrees']), 'radius_m': float(m.projparams.get('a', 6371200.0)), 'j_scans_positively': int(m['jScansPositively']),
            'first_point_is_row_0': True}


def compose(dom, T, V, VID, M, places, out):
    """one area of the store: writes out/store/VID/dom/ (grid.bin, meta.json); returns its entry for the root meta, the places' references,
    and the parts used"""
    global NDFD_SHAPE, W
    t0 = time.time(); D = DOMAINS[dom]
    # the NWS grid's newest temperature file: its grid
    m0 = newest_nws(T, D); nshape = m0.values.shape
    # the NBM: one run for every field, to the store's last hour and the end of the 6 hours it is in (its chance and amount are of those: to 18 UTC)
    e_ = nws_end(T, D, nshape); end_guess = -(-day_end(e_ if e_ else ep(V) + 7 * 24) // 6) * 6
    run = nbm_run(V, end_guess, D['nbm'])
    msgs, A, mg = N.fetch(run, D['nbm'], end_guess, TMP)
    S_nbm = {'A': A, 'inst': {}, 'win': {}, 'run_h': ep(run)}
    for q in msgs:
        if q['s'] == q['e']:
            S_nbm['inst'].setdefault(q['el'], []).append((q['s'], q['a'], q['k']))
        else:
            S_nbm['win'].setdefault(q['el'], {})[(q['s'], q['e'])] = (q['a'], q['k'])
    for el in list(N.SPEC) + ['snowshare', 'iceshare']:
        S_nbm['inst'].setdefault(el, []); S_nbm['win'].setdefault(el, {})
        S_nbm['inst'][el].sort()
    if dom == 'conus':
        g = lcc_grid(mg); ny, nx = g['ny'], g['nx']
        proj = pyproj.Proj(proj='lcc', lat_1=g['latin1'], lat_2=g['latin2'], lat_0=g['lad'], lon_0=g['lov'], a=g['radius_m'], b=g['radius_m'])
        x1, y1 = proj(g['lon1'] - 360 if g['lon1'] > 180 else g['lon1'], g['lat1'])
        jj, ii = np.mgrid[0:ny, 0:nx]
        lon, lat = proj(x1 + ii * g['dx_m'], y1 + jj * g['dy_m'], inverse=True)
    else:
        g, proj, lat, lon = grid_of(mg); ny, nx = g['ny'], g['nx']
        x1, y1 = g['x1'], g['y1']
    # the NWS grid: on the same grid shifted by whole points (the contiguous US, Alaska, Puerto Rico), else placed by nearest point (Hawaii)
    remap = None
    nla, nlo = m0.latlons()
    pj = pyproj.Proj(m0.projparams)
    xn, yn = proj(m0['longitudeOfFirstGridPointInDegrees'] - 360 if m0['longitudeOfFirstGridPointInDegrees'] > 180 else m0['longitudeOfFirstGridPointInDegrees'],
                  m0['latitudeOfFirstGridPointInDegrees'])
    oj, oi = (yn - y1) / g['dy_m'], (xn - x1) / g['dx_m']
    ndx = m0['DxInMetres'] if m0.valid_key('DxInMetres') else m0['DiInMetres']
    same = m0.projparams == mg.projparams and abs(ndx - abs(g['dx_m'])) < 0.01
    if same and abs(oj - round(oj)) < 0.01 and abs(oi - round(oi)) < 0.01:
        oj, oi = int(round(oj)), int(round(oi)); NDFD_SHAPE = nshape
        log(dom, 'NWS grid', nshape, 'at row', oj, 'column', oi, 'of the NBM grid', (ny, nx))
    else:
        # the NWS point nearest each NBM cell, by the NWS grid's own projection
        nx1, ny1 = pj(nlo[0, 0] - 360 if nlo[0, 0] > 180 else nlo[0, 0], nla[0, 0])
        ndy = m0['DyInMetres'] if m0.valid_key('DyInMetres') else m0['DjInMetres']
        ndy = ndy if m0['jScansPositively'] else -ndy
        X, Y = pj(lon, lat)
        J = np.floor((Y - ny1) / ndy + 0.5).astype(np.int64); I = np.floor((X - nx1) / ndx + 0.5).astype(np.int64)
        out_ = (J < 0) | (I < 0) | (J >= nshape[0]) | (I >= nshape[1])
        remap = (np.where(out_, -1, J), np.where(out_, -1, I)); oj = oi = 0; NDFD_SHAPE = (ny, nx)
        log(dom, 'NWS grid', nshape, 'placed on the NBM grid', (ny, nx), 'by nearest point;', int((~out_).sum()), 'cells covered')
    nd, table, files = ndfd(T, D, nshape, remap, NWS_ELS)
    S = {'ndfd': nd, 'ours': None, 'days': None, 'type': None, 'nbm': S_nbm}
    # each weather-table entry's type as shares (each named kind counted once per entry, as typesOf in worker/timeline.js); named where any
    ws = np.zeros((2, len(table))); wn = np.zeros(len(table), bool)
    for q, e_ in enumerate(table):
        ks = [KIND[w['weather']] for w in e_ if w and w.get('weather') in KIND]
        if ks:
            wn[q] = True; ws[0, q] = ks.count('snow') / len(ks); ws[1, q] = ks.count('ice') / len(ks)
    S['wxshare'] = {'snow': ws[0], 'ice': ws[1], 'named': wn}
    parts, corrx, daysx, typex = {}, None, None, None
    if dom == 'conus':
        corrx, corrm = part(M, 'corr', 3, T); daysx, daysm = part(M, 'days', 9, T); typex, typem = part(M, 'type', 3, T)
        if corrm:
            cp = tiled(corrx['path'], corrm, np.int16, 36, (ny, nx), corrm['tile']).reshape(3, 12, ny, nx)
            S['ours'] = {'t': [ep(dt.datetime.strptime(corrm['issue'], '%Y-%m-%dT%H:%MZ')) + L for L in corrm['leads_h']], 'planes': cp}
        if daysm:
            nl = len(daysm['leads_h']); npl = 3 * nl + len(daysm['hilo'])
            dp = tiled(daysx['path'], daysm, np.int16, npl, (ny, nx), daysm['tile'])
            i0 = ep(dt.datetime.strptime(daysm['issue'], '%Y-%m-%dT%H:%MZ'))
            S['days'] = {'t': [i0 + L for L in daysm['leads_h']], 'planes': dp[:3 * nl].reshape(3, nl, ny, nx), 'hl': dp[3 * nl:],
                         'hilo': [{'kind': q['kind'], 's': ep(dt.datetime.strptime(q['start'], '%Y-%m-%dT%H:%MZ')),
                                   'e': ep(dt.datetime.strptime(q['end'], '%Y-%m-%dT%H:%MZ'))} for q in daysm['hilo']]}
        # our type is on its own 0.04 degree grid: the cell nearest each NBM cell's center, as the Worker's lookup
        if typem:
            tg = typem['grid']; nh_t = len(typem['valid'])
            tb = C.http(f'{DATA}/{typex["path"]}/grid.bin', timeout=600)
            tt = np.full((2, nh_t, tg['ny'], tg['nx']), 255, np.uint8); o = typem['offsets']; k = 0; TT = typem['tile']
            for r in range(-(-tg['ny'] // TT)):
                for c in range(typem['tiles_x']):
                    t = np.frombuffer(zlib.decompress(tb[o[k]:o[k + 1]]), np.uint8).reshape(2, nh_t, TT, TT)
                    blk = tt[:, :, r * TT:(r + 1) * TT, c * TT:(c + 1) * TT]; blk[...] = t[:, :, :blk.shape[2], :blk.shape[3]]; k += 1
            tj = np.floor((tg['lat0'] - lat) / tg['step'] + 0.5).astype(int); ti = np.floor((lon - tg['lon0']) / tg['step'] + 0.5).astype(int)
            inside = (tj >= 0) & (ti >= 0) & (tj < tg['ny']) & (ti < tg['nx'])
            sn = np.full((nh_t, ny, nx), np.nan, np.float32); ic = np.full((nh_t, ny, nx), np.nan, np.float32)
            for L in range(nh_t):
                v = tt[:, L][:, np.clip(tj, 0, tg['ny'] - 1), np.clip(ti, 0, tg['nx'] - 1)].astype(np.float32)
                v[v == 255] = np.nan; v /= 250
                sn[L] = np.where(inside, v[0], np.nan); ic[L] = np.where(inside, v[1], np.nan)
            S['type'] = {'t': [ep(dt.datetime.strptime(s_, '%Y-%m-%dT%H:%MZ')) for s_ in typem['valid']], 'snow': sn, 'ice': ic}
        parts = {'corr': corrx, 'days': daysx, 'type': typex}
    # the hours: from 2 hours before the version to the end of the NWS grid's last day (day_end), the NBM's values in the night the grid has not, or to the NBM's last time if that is first; ending on a 3-hour step
    last_nbm = max(t for t, a, k in S_nbm['inst']['temp'])
    end = min(day_end(max(e for s_, e, v, el in nd['temp'])), last_nbm + 1)
    end = (end - 1) // 3 * 3 + 1
    last_night(nd, S_nbm['win'], end)
    hours = list(range(ep(V) - 2, end))
    if S_nbm['inst']['temp'][0][0] > hours[0]:
        raise RuntimeError(f'the NBM run {run} starts after the store\'s first hour')
    tw = sorted(S_nbm['win']['tstm'])
    S['thunder_win'] = {}
    for h in hours:
        c = [w for w in tw if w[0] <= h < w[1]]
        if c:
            S['thunder_win'][h] = min(c, key=lambda w: (w[1] - w[0], w[0]))
    # the stored steps: every hour to HOURLY_TO hours after the version (rounded up to a 6-hour boundary), then every 3 hours (the NBM's
    # times there); the Worker draws the hours between: linear for INTERP, else the step's value (checked below)
    cut = -(-(ep(V) + HOURLY_TO) // 6) * 6
    steps = [h for h in hours if h < cut or h % 3 == 0]
    sidx = [hours.index(h) for h in steps]
    hl_iv = [(el, s_, e) for el in ('maxt', 'mint') for s_, e, v, el_ in nd[el]]
    ty, tx = -(-ny // TILE), -(-nx // TILE)
    wins = sorted(w for w in S_nbm['win']['pop'] if w[1] - w[0] in (6, 12) and w[1] > hours[0] and w[0] < end)
    nplanes = len(FIELDS) * len(steps) + len(hl_iv) + len(wins)
    os.makedirs(os.path.join(out, 'store', VID, dom), exist_ok=True)
    fn = os.path.join(out, 'store', VID, dom, 'grid.bin')
    offs = np.zeros(ty * tx + 1, np.uint32); pos = 4 * (ty * tx + 1)
    refs, pc = {}, {}
    for q, (pla, plo) in enumerate(places):
        j, i = ij_of(g, proj, pla, plo)
        if 0 <= j < ny and 0 <= i < nx:
            pc.setdefault((j // TILE), []).append((q, j, i))
    # the map's cloud cover per hour on the store's own grid (step 6), drawn at each point from the
    # cell the Worker reads there (the contiguous US: the radar's area); from the hour before the version to REG_HOURS after it
    reg = {'hours': [k for k, h in enumerate(hours) if ep(V) - 1 <= h <= ep(V) + REG_HOURS],
           'snow': [k for k, h in enumerate(hours) if ep(V) - 1 <= h <= ep(V) + SNOW_HOURS],
           'near': [k for k, h in enumerate(hours) if ep(V) - 1 <= h <= ep(V) + NEAR_HOURS]}
    W = dict(S=S, hours=hours, cut=cut, sidx=sidx, steps=steps, oj=oj, oi=oi, ny=ny, nx=nx, tx=tx, nplanes=nplanes, wins=wins, pc=pc,
             nd=nd, table=table, places=places, lat=lat, lon=lon, g=g, dom=dom, reg=reg)
    import multiprocessing as mp
    offs[0] = pos; bad_steps = 0
    with open(fn, 'wb') as fh, mp.get_context('fork').Pool(int(os.environ.get('WW_PROCS', '4'))) as pool:
        fh.write(b'\0' * pos)
        cnt = np.zeros(6, np.int64)
        cgrid = np.full((len(reg['hours']), ny, nx), 255, np.uint8) if reg else None
        # the snow maps' inputs (pipeline/snowmap.py): each hour's snowfall, and for the first hours the chance and the share of snow, as stored
        sgrid = np.full((len(reg['snow']), ny, nx), 65535, np.uint16) if reg else None
        ngrid = np.full((len(reg['near']), 2, ny, nx), -32768, np.int16) if reg else None
        for r, (blobs, rf, bc, cn, rv) in enumerate(pool.imap(band_tiles, range(ty))):
            bad_steps += bc; refs.update(rf); cnt += cn
            if rv is not None:
                j0_, i0_, c_, s_, n_ = rv; cgrid[:, j0_:j0_ + c_.shape[1], i0_:i0_ + c_.shape[2]] = c_
                sgrid[:, j0_:j0_ + s_.shape[1], i0_:i0_ + s_.shape[2]] = s_; ngrid[:, :, j0_:j0_ + n_.shape[2], i0_:i0_ + n_.shape[3]] = n_
            for c, b_ in enumerate(blobs):
                if b_:
                    fh.write(b_); pos += len(b_)
                offs[r * tx + c + 1] = pos
            if r % 20 == 0:
                log(dom, 'band', r, 'of', ty, round(pos / 1e6), 'MB')
        fh.seek(0); fh.write(offs.tobytes())
    del A
    for x in ('i', 'u'):
        try:
            os.remove(os.path.join(TMP, f'nbm_{D["nbm"]}_{x}.npy'))
        except OSError:
            pass
    log(dom, 'NBM snowfall in cell hours: %d; typed without snow %d, with no type %d; at chance 20 percent or more: %d; typed without snow %d,'
        ' with no type %d' % tuple(cnt))
    if bad_steps:
        raise RuntimeError(f'{dom}: {bad_steps} hour planes after the hourly part differ from what the Worker draws from the steps')
    meta = {'version': VID, 'domain': dom, 'issue': V.strftime('%Y-%m-%dT%H:00Z'), 'composed': T.strftime('%Y-%m-%dT%H:%MZ'),
            'sources': {'nws_files': files, 'corr': corrx and corrx['issue'], 'days': daysx and daysx['issue'], 'type': typex and typex['issue'],
                        'nbm_run': run.strftime('%Y-%m-%dT%H:%MZ')},
            'hours': [iso(h) for h in steps], 'hour_first': iso(hours[0]), 'hour_end': iso(hours[-1] + 1), 'hourly_to': iso(cut),
            'interp': INTERP,
            'fields': [{'name': n, 'scale': sc, 'missing': (65535 if mi == -1 else mi), 'uint16': mi == -1} for n, sc, mi in FIELDS],
            'flags': 'pop source (0 none, 1 NBM 1-hour, 2 NBM 6-hour) + 4 x value source (0 NBM, 1 days 1 to 3, 2 next 12 hours) + 16 x our type (0 none, 1 rain, 2 snow, 3 ice) + 64 x fog',
            'chance': 'pop: the NBM chance of 0.01 in or more; toward snow, by its share tsnow, the chance that snow is falling (pipeline/snowchance.py)',
            'types': 'tsnow and tice: the shares of snow and of ice (rain the rest); missing where no type',
            'pop12': [], 'temp_first': iso(hours[0]),
            'hilo': [{'kind': 'max' if el == 'maxt' else 'min', 'start': iso(s_), 'end': iso(e)} for el, s_, e in hl_iv],
            'windows': [[iso(s_), iso(e)] for s_, e in wins],
            'wx_table': table, 'grid': g, 'tile': TILE, 'tiles_x': tx, 'tiles_y': ty, 'planes': nplanes,
            'layout': 'per tile: the fields in order, each one plane per step of hours; then one plane per hilo entry (deg F x 100); then one per window (percent)'}
    json.dump(meta, open(os.path.join(out, 'store', VID, dom, 'meta.json'), 'w'), separators=(',', ':'))
    regional = None; hrs_ = [dt.datetime(1970, 1, 1) + dt.timedelta(hours=hours[k]) for k in reg['hours']]
    if dom != 'conus':          # an area's own maps are made once all are composed (main)
        nb_, snowe = snow_file(sgrid, ngrid, [hours[k] for k in reg['snow']], [hours[k] for k in reg['near']], os.path.join(out, 'store', VID, dom, 'snow.bin'), f'store/{VID}/{dom}/snow.bin'); meta['snow'] = snowe; json.dump(meta, open(os.path.join(out, 'store', VID, dom, 'meta.json'), 'w'), separators=(',', ':'))
        log(dom, 'snowfall for the map', round(nb_ / 1e6, 2), 'MB')
    else:
        from PIL import Image
        names = [f'{(dt.datetime(1970, 1, 1) + dt.timedelta(hours=hours[k])):%Y%m%d%H}' for k in reg['hours']]
        nb = {'cover': 0}; os.makedirs(os.path.join(out, 'store', VID, 'cover'), exist_ok=True)
        for q, nm in enumerate(names):          # row 0 is the grid's row 0 (its first point, the southwest corner)
            f_ = os.path.join(out, 'store', VID, 'cover', nm + '.png')
            Image.fromarray(cgrid[q], 'L').save(f_, optimize=True); nb['cover'] += os.path.getsize(f_)
        small = cover_webp(cgrid, names, os.path.join(out, 'store', VID, 'cover'))
        nb['snow'], snowe = snow_file(sgrid, ngrid, [hours[k] for k in reg['snow']], [hours[k] for k in reg['near']],
                                      os.path.join(out, 'store', VID, 'snow.bin'), f'store/{VID}/snow.bin')
        del sgrid, ngrid
        regional = {'cover': f'store/{VID}/cover/', 'hours': [iso(hours[k]) for k in reg['hours']], 'names': names, 'grid': g, 'cover_encoding': COVER_ENC, **({'cover_webp': WEBP_ENC} if small else {}), 'snow': snowe}
        log(dom, 'map:', len(names), 'hours,', int((cgrid[0] != 255).sum()), 'cells,', round(nb['cover'] / 1e6, 1), 'MB of cloud cover,', round(small / 1e6, 1), 'MB of it for the page,', round(nb['snow'] / 1e6, 1), 'MB of snowfall')
    log(dom, 'written', round(pos / 1e6, 1), 'MB,', len(steps), 'steps,', nplanes, 'planes,', round(time.time() - t0), 's')
    return {'name': dom, 'path': f'store/{VID}/{dom}', 'grid': g, **({'map': regional} if regional else {}), 'cloud': (cgrid, hrs_, g, proj)}, refs, parts, pos


def cloud_maps(doms, VID, out):
    """the cloud cover for the page beyond the lower 48's own grid (pipeline/cloudwide.py): the wide picture, with Puerto Rico's values in it, and Alaska's and Hawaii's. -> what the root's map says of them; without them the map's clouds end at the store's edge, and the forecast goes out all the same"""
    import cloudwide, satarea
    C_ = {d['name']: d.pop('cloud') for d in doms}; o, size = {}, 0
    if 'conus' not in C_: return o
    G, hrs, g, _ = C_['conus']; got = cloudwide.fetch(hrs, dt.datetime.now(dt.timezone.utc).replace(tzinfo=None))
    def do(name, f, rel):
        nonlocal size
        try: e, n = f(os.path.join(out, rel)); e['file'] = rel; size += n; return e
        except Exception as x: log(f'::warning::no cloud cover for {name} in this version: {type(x).__name__}: {str(x)[:160]}')
    also = [(q, gq, p) for q, h, gq, p in [C_[d] for d in ('pr',) if d in C_] if h == hrs]; w = do('the oceans', lambda p: cloudwide.make(G, hrs, g, p, got, also), f'store/{VID}/cover_wide.webp')
    if w: o['cover_wide'] = w
    for d, k, tile, cols in (('ak', 'alaska', 400, 10), ('hi', 'hawaii', 500, 8)):
        if d in C_ and C_[d][1] == hrs:
            q, h, gq, p = C_[d]; e = do(k, lambda f: cloudwide.area(q, h, gq, p, got, satarea.AREAS[k]['box'], tile, cols, f), f'store/{VID}/cover_{k}.webp')
            if e: o.setdefault('areas', {})[k] = {'cover_wide': e}
    log('cloud cover beyond the lower 48:', list(o), list(o.get('areas', {})), round(size / 1e6, 1), 'MB'); return o


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--at'); ap.add_argument('--places', nargs=2)
    ap.add_argument('--domains', default='conus,ak,hi,pr')
    a = ap.parse_args()
    t0 = time.time(); saved = shelf.first()                   # what the gatherer saved is read first, NOAA for the rest
    T = dt.datetime.strptime(a.at, '%Y%m%d%H%M') if a.at else dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, second=0, microsecond=0)
    V = T.replace(minute=0); VID = f'{T:%Y%m%d%H%M}'
    M = json.loads(C.http(f'{DATA}/manifest/latest.json'))['parts']
    places = json.load(open(a.places[0])) if a.places else []
    doms, refs, parts, size = [], {}, {}, 0
    for dom in a.domains.split(','):
        try:
            d, rf, pt, n = compose(dom, T, V, VID, M, places, a.out)
        except Exception as e:
            log(dom, 'FAILED:', str(e)[:300], '- nothing written'); return 1
        doms.append(d); parts.update(pt); size += n
        for q, r in rf.items():          # a place's area: the first in lookup order whose cell has the NWS grid
            if q not in refs or (refs[q]['expect'] is None and r['expect'] is not None):
                refs[q] = {**r, 'domain': dom}
    # the root: the areas in the order a place is looked up (the contiguous US first)
    rg = next((d.pop('map') for d in doms if 'map' in d), None)
    try: rg and rg.update(cloud_maps(doms, VID, a.out))
    except Exception as e: log(f'::warning::no cloud cover beyond the store in this version: {type(e).__name__}: {str(e)[:160]}')
    for d in doms: d.pop('cloud', None)
    root = {'version': VID, 'issue': V.strftime('%Y-%m-%dT%H:00Z'), 'composed': T.strftime('%Y-%m-%dT%H:%MZ'), 'parts': parts, 'domains': doms, 'read': {**saved.n, 'why': saved.why},
            **({'map': rg} if rg else {})}
    json.dump(root, open(os.path.join(a.out, 'store', VID, 'meta.json'), 'w'), separators=(',', ':'))
    json.dump({'issue': T.strftime('%Y-%m-%dT%H:%MZ'), 'path': f'store/{VID}'}, open(os.path.join(a.out, 'store', 'latest.json'), 'w'))
    if a.places:
        json.dump({'meta': {k: root[k] for k in ('version', 'composed')}, 'places': [refs.get(q) for q in range(len(places))]}, open(a.places[1], 'w'))
    log(saved.said())
    log('written', f'store/{VID}', round(size / 1e6, 1), 'MB in all,', round(time.time() - t0), 's')
    return 0


W = None


def band_tiles(r):
    """the compressed tiles of one band of tile rows (b'' for an empty tile), the reference of the places in it, and the count of hour planes
    after the hourly part whose held fields differ from their step (the Worker holds them between steps)"""
    S, hours, cut, sidx, steps = W['S'], W['hours'], W['cut'], W['sidx'], W['steps']
    oj, oi, ny, nx, tx, nplanes, wins = W['oj'], W['oi'], W['ny'], W['nx'], W['tx'], W['nplanes'], W['wins']
    j0, j1 = r * TILE, min(ny, (r + 1) * TILE)
    a0, a1 = j0 - oj, j1 - oj                    # the NWS rows of this band; NBM row j is NWS row j - oj, NBM column i NWS column i - oi
    blobs, refs, bad = [b''] * tx, {}, 0
    cnt = np.zeros(6, np.int64)
    if a1 <= 0 or a0 >= NDFD_SHAPE[0]:
        return blobs, refs, bad, cnt, None
    c0, c1 = max(0, oi), min(nx, NDFD_SHAPE[1] + oi)
    r0, r1 = max(a0, 0), min(a1, NDFD_SHAPE[0])
    nb = (slice(r0, r1), slice(c0 - oi, c1 - oi)); sl = (slice(r0 + oj, r1 + oj), slice(c0, c1))
    vals, hl = blend(S, hours, sl, nb)
    rows, cols = r1 - r0, c1 - c0
    # the NBM's snowfall in hours whose type has no snow (counted for the owner before 4c ships): hours with snowfall; of them typed without
    # snow (rain or ice); of them with no type; the same three where the chance is 20 percent or more
    sn_ = vals['snow'] > 0; ts_ = vals['tsnow']; p20 = vals['pop'] >= 20
    nosn = np.isfinite(ts_) & (ts_ < 0.0005); notype = ~np.isfinite(ts_)
    cnt[:] = [sn_.sum(), (sn_ & nosn).sum(), (sn_ & notype).sum(), (sn_ & p20).sum(), (sn_ & p20 & nosn).sum(), (sn_ & p20 & notype).sum()]
    for k_, h in enumerate(hours):
        if h >= cut and h % 3:
            base = hours.index(h - h % 3)
            for fld in ('pop', 'thunder', 'wx', 'qpf', 'snow', 'flags', 'tsnow', 'tice', 'fogp'):
                A, B = vals[fld][k_], vals[fld][base]
                if not np.array_equal(np.isnan(A), np.isnan(B)) or not np.allclose(A[np.isfinite(A)], B[np.isfinite(B)], atol=1e-6):
                    bad += 1
    for q, j, i in W['pc'].get(r, []):
        if sl[0].start <= j < sl[0].stop and c0 <= i < c1:
            refs[q] = ref_place(S, hours, W['nd'], W['table'], j, i, oj, oi, W['places'][q], W['lat'][j, i], W['lon'][j, i], W['g'], wins)
    R0 = sl[0].start
    for c in range(tx):
        i0_, i1_ = c * TILE, min(nx, (c + 1) * TILE)
        if i1_ <= c0 or i0_ >= c1:
            continue
        t = np.full((nplanes, TILE, TILE), -32768, np.int16)
        cs, ce = max(i0_, c0), min(i1_, c1)
        rs, re_ = R0 - j0, R0 - j0 + rows
        sel = np.arange(cs - c0, ce - c0)
        any_, p_ = False, 0
        for name, scale, miss in FIELDS:
            v = vals[name].reshape(len(hours), rows, cols)[sidx][:, :, sel]
            st = np.where(np.isfinite(v), np.round(v * scale), miss)
            if miss == -1:          # stored as uint16, missing 65535
                st = np.where(np.isfinite(v), np.clip(st, 0, 65534), 65535).astype(np.uint16).view(np.int16)
            else:
                st = np.clip(st, -32768, 32767).astype(np.int16)
            t[p_:p_ + len(steps), rs:re_, cs - i0_:ce - i0_] = st
            if name == 'temp':
                any_ = bool(np.isfinite(v).any())
            p_ += len(steps)
        for x in hl:
            v = x.reshape(rows, cols)[:, sel]
            t[p_, rs:re_, cs - i0_:ce - i0_] = np.where(np.isfinite(v), np.clip(np.round(v * 100), -32767, 32767), -32768).astype(np.int16); p_ += 1
        cov = np.isfinite(vals['temp'].reshape(len(hours), rows, cols)).any(0)[:, sel]
        for w in wins:
            v = window(S, 'pop', w[0], w[1], sl).reshape(rows, cols)[:, sel]
            t[p_, rs:re_, cs - i0_:ce - i0_] = np.where(np.isfinite(v) & cov, np.rint(v), -32768).astype(np.int16); p_ += 1
        if any_:
            blobs[c] = zlib.compress(t.tobytes(), 6)
    rv = None
    if W['reg']:
        rh = W['reg']['hours']; q = lambda n: vals[n].reshape(len(hours), rows, cols)[rh]
        cov = np.isfinite(vals['temp'].reshape(len(hours), rows, cols)[sidx]).any(0)  # the cells the Worker reads (any stored temperature)
        rv = (R0, c0, np.where(cov & np.isfinite(q('sky')), np.clip(np.round(np.nan_to_num(q('sky'))), 0, 100), 255).astype(np.uint8))
        # snowfall and the near hours' chance and share of snow, with the stored planes' own rounding (FIELDS), so the sums are the Worker's
        qs = lambda n, ks: vals[n].reshape(len(hours), rows, cols)[ks]
        sn = qs('snow', W['reg']['snow'])
        snow = np.where(cov & np.isfinite(sn), np.clip(np.round(np.nan_to_num(sn) * 10000), 0, 65534), 65535).astype(np.uint16)
        near = np.stack([np.where(cov & np.isfinite(qs(n, W['reg']['near'])), np.clip(np.round(np.nan_to_num(qs(n, W['reg']['near'])) * sc), -32767, 32767), -32768)
                         for n, sc in (('pop', 1), ('tsnow', 1000))], 1).astype(np.int16)
        rv = rv + (snow, near)
    return blobs, refs, bad, cnt, rv


def lcc_ij(g, lat, lon):
    """as lccIJ in worker/index.js, rounded"""
    r = np.pi / 180; p1, p2, p0, l0 = g['latin1'] * r, g['latin2'] * r, g['lad'] * r, g['lov'] * r
    n = np.sin(p1)
    Fc = np.cos(p1) * np.tan(np.pi / 4 + p1 / 2) ** n / n; rho = lambda p: g['radius_m'] * Fc / np.tan(np.pi / 4 + p / 2) ** n
    def xy(la, lo):
        d = (((lo * r - l0 + np.pi) % (2 * np.pi)) + 2 * np.pi) % (2 * np.pi) - np.pi
        return rho(la * r) * np.sin(n * d), rho(p0) - rho(la * r) * np.cos(n * d)
    x1, y1 = xy(g['lat1'], g['lon1']); x, y = xy(lat, lon)
    j, i = np.floor((y - y1) / g['dy_m'] + 0.5), np.floor((x - x1) / g['dx_m'] + 0.5)
    return (int(j), int(i)) if np.ndim(j) == 0 else (j.astype(np.int64), i.astype(np.int64))


REG_HOURS = 54                # the map's hours after the version: a store up to 6 hours old serves the map to 48 hours after the radar's issue
COVER_ENC = 'PNG per hour on the store grid, row 0 the first point: the cloud cover in percent (0 to 100); 255 no value'
WEBP_ENC = 'cover/<hour>.webp, for the page: 2 x the cloud cover in percent, lossy (about 1 percent); transparent where there is no value'


def cover_webp(G, names, d, quality=80):
    """the cover images again for the page, about a seventh of the size: lossy WebP of 2 x the percent, the cells without a value transparent (kept exactly) and filled from their nearest
    neighbors, so that nothing bleeds in at the edge. The exact PNGs stay, for the checks. -> bytes, or 0 (none are named, and the page reads the PNGs) when one is off by more than expected"""
    import io
    from PIL import Image
    from scipy.ndimage import distance_transform_edt
    size, blobs, key, ix = 0, [], None, None
    for g in G:
        no = g == 255
        if no.all(): return 0
        if key is None or not np.array_equal(no, key): key, ix = no, distance_transform_edt(no, return_distances=False, return_indices=True)
        v = (g[tuple(ix)] * 2).astype(np.uint8); b = io.BytesIO()
        Image.fromarray(np.dstack([v, v, v, np.where(no, 0, 255).astype(np.uint8)]), 'RGBA').save(b, 'WEBP', quality=quality, exact=True)
        a = np.asarray(Image.open(io.BytesIO(b.getvalue())).convert('RGBA')); e = np.abs(a[..., 0][~no] / 2 - g[~no].astype(np.float32))
        if not np.array_equal(a[..., 3] == 0, no) or e.mean() > 1.5 or np.percentile(e[::7], 99) > 5:
            log(f'::warning::the small cloud cover images are not used: mean error {e.mean():.1f} percent'); return 0
        blobs.append(b.getvalue())
    for nm, b in zip(names, blobs):
        with open(os.path.join(d, nm + '.webp'), 'wb') as f: f.write(b)
        size += len(b)
    return size


SNOW_HOURS = 78               # the snow maps' hours after the version: the next 72 hours from a radar issue up to 6 hours after it
NEAR_HOURS = 12               # the hours after the version where the radar part can change an hour (the issue's hour and the 5 after it)


def snow_file(sgrid, ngrid, shours, nhours, path, rel):
    """the snow maps' inputs as one file of zlib blocks: each hour's snowfall (uint16, inches x 10000, 65535 none), then for the near
    hours the chance (percent) and the share of snow (x 1000) as int16 (-32768 none); row 0 the grid's first row. -> (bytes, entry)"""
    blocks, offs = [], [0]
    for a in list(sgrid) + list(ngrid):
        b = zlib.compress(np.ascontiguousarray(a).tobytes(), 6); blocks.append(b); offs.append(offs[-1] + len(b))
    with open(path, 'wb') as f:
        for b in blocks:
            f.write(b)
    h = lambda x: (dt.datetime(1970, 1, 1) + dt.timedelta(hours=x)).strftime('%Y-%m-%dT%H:%MZ')
    return offs[-1], {'file': rel, 'offsets': offs, 'hours': [h(x) for x in shours], 'near': [h(x) for x in nhours],
                      'encoding': 'zlib blocks: per hour the snowfall (uint16, in x 10000, 65535 none); then per near hour the chance (percent) and '
                                  'the share of snow (x 1000), int16 (-32768 none); row 0 the first point of the grid'}


def ref_place(S, hours, nd, table, j, i, oj, oi, place, clat, clon, g, wins):
    """the store's rules at one place, computed again hour by hour from the inputs at its cell (written apart from blend(), for the check
    worker/storecheck.mjs makes on what the Worker reads from the store): the hours as the Worker should draw them, the highs and lows and
    the windows. None where the NWS grid has no temperature at the cell (no store value there)."""
    J, I = j - oj, i - oi
    nan = float('nan'); fin = lambda x: x is not None and x == x
    A_ = S['nbm']['A']
    def nbv(a, k, el):
        x = int(A_[a][k][j, i])
        return nan if (el in N.U8 and x == 255) or (el not in N.U8 and x == -32768) else (x if el in N.U8 else x / N.ENC[el][0] + N.ENC[el][1])
    def inst(el, h):
        T = S['nbm']['inst'][el]
        for q in range(len(T)):
            if T[q][0] == h:
                return nbv(T[q][1], T[q][2], el)
            if T[q][0] > h:
                if q == 0:
                    return nan
                ta, tb = T[q - 1][0], T[q][0]; va, vb = nbv(T[q - 1][1], T[q - 1][2], el), nbv(T[q][1], T[q][2], el)
                f = (h - ta) / (tb - ta)
                if el == 'wdir':
                    return (va + f * ((vb - va + 540) % 360 - 180) + 360) % 360
                return va + f * (vb - va)
        return nan
    def win(el, s, e):
        x = S['nbm']['win'][el].get((s, e))
        return None if x is None else nbv(x[0], x[1], el)
    def nws(el, h, code=False):
        for s, e, v, el_ in nd[el]:
            if s <= h < e:
                x = int(v[J, I])
                return (x if x >= 0 else None) if code else (nan if x == -32768 else x / ENC[el][0] + ENC[el][1])
        return None if code else nan
    K2F = lambda k: (k - 273.15) * 1.8 + 32
    otemp = [K2F(nws('temp', h)) for h in hours]
    if not any(fin(x) for x in otemp):
        return {'place': place, 'cell': [j, i], 'lat': float(clat), 'lon': float(clon), 'expect': None}
    otd = [K2F(nws('td', h)) for h in hours]
    MPH = 3.6 * KMH_MPH
    temp = [K2F(inst('temp', h)) for h in hours]; dpt = [K2F(inst('td', h)) for h in hours]
    wind = [inst('wspd', h) * MPH for h in hours]; gust = [inst('wgust', h) * MPH for h in hours]
    w0 = list(wind); src = [0] * len(hours)
    def fade(x, okl, d, n):
        idx = [q for q, o in enumerate(okl) if o]
        if not idx:
            return
        L = idx[-1]
        for k in range(1, n + 1):
            if L + k < len(x) and fin(x[L + k]):
                x[L + k] = x[L + k] + d[L] * (1 - k / (n + 1))
    t10 = lambda x, w=False: nan if x == -32768 else (x / 10 * KT_MPH if w else x / 10)
    if S['days'] is not None:
        Dt = S['days']['t']; P = S['days']['planes']
        def dval(c, h, w=False):
            if h < Dt[0] or h > Dt[-1]:
                return nan
            b = next(q for q, t in enumerate(Dt) if t >= h)
            vb = t10(int(P[c][b][j, i]), w)
            if Dt[b] == h:
                return vb
            a = max(0, b - 1); va = t10(int(P[c][a][j, i]), w)
            return va + (vb - va) * ((h - Dt[a]) * 3600000) / ((Dt[b] - Dt[a]) * 3600000)
        okl, dT, dD = [], [], []
        for q, h in enumerate(hours):
            th, dh, dw = dval(0, h), dval(1, h), dval(2, h, True)
            ok = fin(th) and fin(otemp[q]) and fin(temp[q])
            okl.append(ok)
            if not ok:
                dT.append(nan); dD.append(nan); continue
            nt = otemp[q] / 2 + th
            ndp = otd[q] / 2 + dh if fin(dh) and fin(otd[q]) else dpt[q]
            dT.append(nt - temp[q]); dD.append(ndp - dpt[q] if fin(ndp) and fin(dpt[q]) else 0.0)
            temp[q] = nt
            if fin(ndp):
                dpt[q] = ndp
            if fin(dw):
                wind[q] = dw
            src[q] = 1
        fade(temp, okl, dT, FADE_DAYS); fade(dpt, okl, dD, FADE_DAYS)
    if S['ours'] is not None:
        okl, dT, dD = [], [], []
        for q, h in enumerate(hours):
            o = None
            if h in S['ours']['t']:
                L = S['ours']['t'].index(h); x = S['ours']['planes'][:, L, j, i]
                o = (t10(int(x[0])), t10(int(x[1])), t10(int(x[2]), True))
            ok = o is not None and fin(o[0]) and fin(temp[q])
            okl.append(ok)
            if not ok:
                dT.append(nan); dD.append(nan); continue
            dT.append(o[0] - temp[q]); dD.append(o[1] - dpt[q] if fin(o[1]) and fin(dpt[q]) else 0.0)
            temp[q] = o[0]
            if fin(o[1]):
                dpt[q] = o[1]
            if fin(o[2]):
                wind[q] = o[2]
            src[q] = 2
        fade(temp, okl, dT, FADE_OURS); fade(dpt, okl, dD, FADE_OURS)
        if any(okl):
            f0 = okl.index(True)
            for x, d in ((temp, dT), (dpt, dD)):
                if f0 > 0 and fin(x[f0 - 1]):
                    x[f0 - 1] = x[f0 - 1] + d[f0] * 0.5
    for q in range(len(hours)):
        if fin(gust[q]) and fin(wind[q]) and fin(w0[q]) and wind[q] != w0[q]:
            gust[q] = gust[q] + (wind[q] - w0[q])
        if fin(gust[q]) and fin(wind[q]) and gust[q] <= wind[q]:
            gust[q] = nan
    def latest(el, h):
        T = S['nbm']['inst'][el]
        b = [x for x in T if x[0] <= h]
        if not b or (b[-1] is T[-1] and h > T[-1][0] + 3):
            return nan
        return nbv(b[-1][1], b[-1][2], el)
    def wx_shares(e):
        c = {'rain': 0, 'snow': 0, 'ice': 0}
        for w in e or []:
            k = KIND.get(w.get('weather')) if w else None
            if k:
                c[k] += 1
        n = sum(c.values())
        return None if not n else (c['snow'] / n, c['ice'] / n)
    out = []
    for q, h in enumerate(hours):
        tc, wt = 0, 0.0
        if S['type'] is not None and h + 1 in S['type']['t']:
            L = S['type']['t'].index(h + 1); sn, ic = float(S['type']['snow'][L][j, i]), float(S['type']['ice'][L][j, i])
            if fin(sn) and fin(ic):
                tc = 3 if ic >= 0.5 else 2 if sn >= 0.5 else 1
                wt = 1.0 if L <= 6 else {7: 0.75, 8: 0.5, 9: 0.25}.get(L, 0.0)
        wxc0 = nws('wx', h, True)
        ls, li = latest('snowshare', h), latest('iceshare', h)
        nb_t = (ls / 100, li / 100) if fin(ls) and fin(li) else None
        nw_t = wx_shares(table[wxc0]) if wxc0 is not None else None
        lt = (nb_t or nw_t) if LATER_TYPE == 'nbm' else (nw_t or nb_t)
        if tc:
            ot = (1.0 if tc == 2 else 0.0, 1.0 if tc == 3 else 0.0)
            ty = ot if lt is None else (wt * ot[0] + (1 - wt) * lt[0], wt * ot[1] + (1 - wt) * lt[1])
        else:
            ty = lt
        vz = latest('vis1', h)
        fog = fin(vz) and vz >= FOG_PCT
        a6 = h // 6 * 6
        p1, p6 = win('pop', h, h + 1), win('pop', a6, a6 + 6)
        if p1 is not None:
            pop, ps = (p1, 1) if fin(p1) else (0.0, 0)
        elif p6 is not None and fin(p6):
            x = min(max(p6 / 100.0, 0.005), 0.995)
            pop, ps = float(np.floor(100 * (1 / (1 + np.exp(-(POP_FIT_H6[0] * np.log(x / (1 - x)) + POP_FIT_H6[1])))) + 0.5)), 2
        else:
            pop, ps = 0.0, 0
        # the chance that snow is falling, term by term
        fl = nan; mm = lambda v, lo: float(np.log(max(v, lo) / lo)); lo_ = lambda v: float(np.log(min(max(v / 100, .005), .995) / (1 - min(max(v / 100, .005), .995))))
        svp = lambda k_: float(np.exp(17.625 * (k_ - 273.15) / (k_ - 30.11)))
        if p1 is not None:
            v = [p1, win('psn', h, h + 1), win('qpf', h, h + 1), win('snow', h, h + 1)]; ta, td_, sk = (inst(e_, h + 1) for e_ in ('temp', 'td', 'sky')); w_ = SC.COEF['hour']
            if all(y is not None and fin(y) for y in v + [ta, td_, sk]):
                hd = (min(max(100 * svp(td_) / svp(ta), 1), 100) - 80) / 10; cc = (ta - 268) / 5
                z = w_[0] + w_[1] * lo_(v[0]) + w_[2] * lo_(v[1]) + w_[3] * mm(v[2], .002) + w_[4] * mm(v[3], 2e-5) + w_[5] * hd + w_[6] * (sk - 70) / 20 + w_[7] * hd * hd + w_[8] * cc + w_[9] * cc * cc
                fl = float(np.rint(100 / (1 + np.exp(-z)))) if ta < SC.MAX_K else nan
        elif p6 is not None:
            v = [p6, win('qpf', a6, a6 + 6), win('snow', a6, a6 + 6)]; ta, td_, sk = ((inst(e_, a6 + 3) + inst(e_, a6 + 6)) / 2 for e_ in ('temp', 'td', 'sky')); w_ = SC.COEF['block']
            if all(y is not None and fin(y) for y in v + [ta, td_, sk]):
                hd = (min(max(100 * svp(td_) / svp(ta), 1), 100) - 80) / 10; cc = (ta - 268) / 5; u = (min(max(a6 + 3 - S['nbm']['run_h'], 51), 141) - 96) / 48
                z = w_[0] + w_[1] * lo_(p6) + w_[2] * mm(v[1] / 6, .002) + w_[3] * mm(v[2] / 6, 2e-5) + w_[4] * hd + w_[5] * (sk - 70) / 20 + w_[6] * hd * hd + w_[7] * cc + w_[8] * cc * cc + w_[9] * u + w_[10] * u * lo_(p6)
                fl = float(np.rint(100 / (1 + np.exp(-z)))) if ta < SC.MAX_K else nan
        if fin(fl) and ty and fin(ty[0]):
            ws_ = round(ty[0] * 1000) / 1000; pop = float(np.floor((1 - ws_) * pop + ws_ * fl + 0.5))
        th = 0.0
        cands = [w for w in S['nbm']['win']['tstm'] if w[0] <= h < w[1]]
        if cands:
            w = min(cands, key=lambda w: (w[1] - w[0], w[0])); v = win('tstm', *w); th = v if fin(v) else 0.0
        th = min(th, pop)
        def amt(el, sc):
            v = win(el, h, h + 1); n = 1
            if v is None:
                v = win(el, a6, a6 + 6); n = 6
            return 0.0 if v is None or not fin(v) else v * sc / 25.4 / n
        wxc = nws('wx', h, True)
        out.append({'t': h, 'temp': temp[q], 'dpt': dpt[q], 'wind': wind[q], 'gust': gust[q], 'wdir': inst('wdir', h), 'sky': inst('sky', h),
                    'pop': pop, 'psrc': ps, 'src': src[q], 'tcode': tc, 'thunder': th, 'wx': table[wxc] if wxc is not None else None,
                    'qpf': amt('qpf', 1.0), 'snow': amt('snow', 1000.0), 'tsnow': ty[0] if ty else nan, 'tice': ty[1] if ty else nan,
                    'fog': bool(fog), 'fogp': vz})
    # after the hourly part: what the Worker draws between the 3-hourly steps
    cut = W['cut']
    by = {x['t']: x for x in out}
    for x in out:
        h = x['t']
        if h < cut or h % 3 == 0:
            continue
        a, b = by.get(h - h % 3), by.get(h - h % 3 + 3)
        f = (h % 3) / 3
        for k in ('temp', 'dpt', 'wind', 'sky', 'wdir', 'gust'):
            va, vb = a[k], (b[k] if b else nan)
            if not (fin(va) and fin(vb)):
                x[k] = va if k != 'gust' else nan
            elif k == 'wdir':
                x[k] = (va + f * ((vb - va + 540) % 360 - 180) + 360) % 360
            else:
                x[k] = va + f * (vb - va)
        if fin(x['gust']) and fin(x['wind']) and x['gust'] <= x['wind']:
            x['gust'] = nan
        for k in ('pop', 'psrc', 'src', 'tcode', 'thunder', 'wx', 'qpf', 'snow', 'tsnow', 'tice', 'fog', 'fogp'):
            x[k] = a[k]
    clean = lambda v: None if isinstance(v, float) and v != v else v
    hl = []
    dend = max(p['e'] for p in S['days']['hilo']) if S['days'] is not None else None
    for el, kind in (('maxt', 'max'), ('mint', 'min')):
        for s, e, v, el_ in nd[el]:
            x = K2F(int(v[J, I]) / 100 + 273.15) if int(v[J, I]) != -32768 else nan
            o = nan
            if e - s >= 6 and S['days'] is not None:
                mid = s + (e - s) / 2
                for q, p in enumerate(S['days']['hilo']):
                    if p['kind'] == kind and p['s'] <= mid < p['e']:
                        oo = t10(int(S['days']['hl'][q][j, i]))
                        o = x / 2 + oo if fin(oo) and fin(x) else nan
                        break
            nb = win(el, s, e) if dend is None or s >= dend else None
            nb = K2F(nb) if nb is not None and fin(nb) else nan
            hl.append(clean(o if fin(o) else nb if fin(nb) else x))
    wv = [clean(float(np.rint(win('pop', a, b)))) if fin(win('pop', a, b)) else None for a, b in wins]
    return {'place': place, 'cell': [j, i], 'lat': float(clat), 'lon': float(clon),
            'expect': {'hours': [{k: clean(v) for k, v in x.items()} for x in out], 'hilo': hl, 'windows': wv}}


if __name__ == '__main__':
    sys.exit(main())
