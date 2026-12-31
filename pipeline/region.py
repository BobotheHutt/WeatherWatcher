#!/usr/bin/env python3
"""The radar map for an area outside the lower 48, as a piece of the one map (docs/RESEARCH.md section 59). Hawaii so far.

    python pipeline/region.py hawaii OUT [--at YYYYmmddHHMM] [--base radar/region/hawaii/] [--have ISSUE] [--gauges STATE.json]      nothing is made when the newest scan is ISSUE; made=<stamp> to GITHUB_OUTPUT. OUT/entry.json: the manifest's part

The same picture and files as the lower 48's (pipeline/radarfield.py), so the page draws both the same way:
    the past hour       NOAA's combined radar of the area (MRMS: the cleaned composite, and the precipitation flag for where something falls)
    to 2 hours          the newest scan carried along the storms' motion of the past hour; how solid it is drawn is the chance that something still falls there, which spreads with time as the lower 48's estimate does
    after 2 hours       the chance of rain at the ground in each hour (RESEARCH 63, 64): the NBM's hourly chance, the radar's showers and what the rain gauges around measured (pipeline/gauges.py, ground.json). Nothing moves then: the picture is of where
                        rain is likely, not of single showers
    until then          the same chance also fills in, faintly, what the radars miss: about half of Hawaii's rain (RESEARCH 62)
    now                 an airport that reports rain has it on the map, fading as such rain does (RAINS)
    without the gauges  section 60's chance of what the radars will see, from the radar, the NBM and GFS
    where no radar sees the NBM and GFS alone
The weights are pipeline/region.json. NOAA's RRFS (2.5 km, every hour) is not used: its files are kept for two days, too few to test it on."""
import argparse, concurrent.futures as cf, datetime as dt, gzip, json, os, re, sys, time, urllib.request
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import radarmap as V, radarfield as F, gauges, hail

# Puerto Rico, Mona, Vieques, Culebra, St. Thomas and St. John, St. Croix (longitude, latitude; a little wider than they are): near them the forecast is whole, and from there it thins out to where the NBM ends (Grid.within)
ISLANDS = [[(-67.30, 18.38), (-67.17, 18.53), (-66.0, 18.52), (-65.55, 18.42), (-65.57, 18.20), (-65.80, 17.96), (-66.2, 17.89), (-67.22, 17.90), (-67.24, 18.12)], [(-67.97, 18.13), (-67.83, 18.13), (-67.83, 18.02), (-67.97, 18.02)], [(-65.60, 18.17), (-65.25, 18.17), (-65.25, 18.05), (-65.60, 18.05)], [(-65.40, 18.38), (-65.20, 18.38), (-65.20, 18.26), (-65.40, 18.26)], [(-65.10, 18.42), (-64.65, 18.39), (-64.65, 18.28), (-65.10, 18.28)], [(-64.92, 17.80), (-64.55, 17.80), (-64.42, 17.77), (-64.55, 17.68), (-64.92, 17.66)]]
AREAS = {'alaska': {'mrms': 'ALASKA', 'west': -176.0, 'north': 72.0, 'size': (2272, 2112), 'zoom': 2, 'nbm': 'ak', 'arrows': (1.92, .96)},      # zoom 2: half the pixels a degree, since a degree is half as wide there (about 1.1 km a pixel at 62 N); pipeline/alaska.py
         'puertorico': {'mrms': 'CARIB', 'west': -69.1, 'north': 20.0, 'size': (544, 416), 'nbm': 'pr', 'land': ISLANDS},      # with the Virgin Islands; its north edge is the lower 48's south edge
         'hawaii': {'mrms': 'HAWAII', 'west': -163.5, 'north': 25.0, 'size': (1088, 896), 'nbm': 'hi'}}      # size: multiples of 32 pixels as fine as the lower 48's (about 1.2 km at the equator)
MRMS, NBM, GFS = 'https://noaa-mrms-pds.s3.amazonaws.com/', 'https://noaa-nbm-grib2-pds.s3.amazonaws.com', 'https://noaa-gfs-bdp-pds.s3.amazonaws.com'
END, FIT = 450, json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'region.json')))      # the last minute: the slider ends on a whole hour 6 to 7 hours ahead, and an area's run may be up to 30 minutes older than the lower 48's; the weights
lg = lambda p: np.log(np.clip(p, .002, .998) / (1 - np.clip(p, .002, .998)))


def http(u, r=None, tries=4, timeout=60):
    for k in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'weatherwatcher', **({'Range': f'bytes={r[0]}-{r[1]}'} if r else {})}), timeout=timeout).read()
        except Exception as e:
            if k == tries - 1 or (tries < 4 and getattr(e, 'code', 0) == 404): raise      # not among what we saved (shelf.First asks twice at most): NOAA is asked at once
            time.sleep(1 + 2 * k)


RAINS = ((0, 1.), (20, .87), (45, .65), (60, .49), (90, .3), (120, 0))      # rain at an airport: minutes after its newest report, how often it still rains there (RESEARCH 64), brought to nothing by 2 hours
LATER = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'later.json')))      # the hours after our fifth: RADAR_FIT.later of worker/timeline.js (worker/timeline.test.mjs holds the two together)
GROUND = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ground.json')))
def use(area):                                                # the area's own weights, where it has them: puertorico_region.json, puertorico_ground.json (RESEARCH 70)
    global FIT, GROUND; f = lambda n: os.path.join(os.path.dirname(os.path.abspath(__file__)), n); own = lambda n: json.load(open(f(f'{area}_{n}'))) if os.path.exists(f(f'{area}_{n}')) else json.load(open(f(n))); FIT, GROUND = {**json.load(open(f('region.json'))), **own('region.json')}, own('ground.json')
    if area in gauges.AREAS: gauges.use(area)
def ground(k, X, utc=0):
    """the chance of 0.01 in or more at the ground in hour H+1+k (0 to 4), RESEARCH 64. X: a row a place, the columns GROUND['inputs']; utc: the hour's start, where the time of day counts"""
    X, day = X[:, :len(GROUND['inputs'])], GROUND.get('hour'); more = 0.
    if day: h = (utc + day[0]) % 24 * np.pi / 12; more = day[1] * np.cos(h) + day[2] * np.sin(h); X = np.column_stack([X, np.full(len(X), np.cos(h)), np.full(len(X), np.sin(h))])
    u, l = k / 4, lambda p: np.log(np.clip(p, .01, .98) / (1 - np.clip(p, .01, .98))); Z = np.stack([l(X[:, GROUND['inputs'].index(n)]) for n in GROUND['use']], 1); w = np.array(GROUND['w']); m = Z.shape[1]; a = Z @ ((1 - u) * w[:m] + u * w[m:2 * m]) + u * w[2 * m] + w[-1] + more; b = np.full(len(X), GROUND['base'])
    for f, th, le, ri, v in GROUND['trees']:
        f, th, le, ri, v = map(np.array, (f, th, le, ri, v)); q = np.zeros(len(X), np.int32)
        while True:
            c = f[q]; go = np.flatnonzero(c >= 0)
            if not len(go): break
            n, c = q[go], c[go]; x = np.where(c == 0, k, X[go, np.maximum(c - 1, 0)]); q[go] = np.where(x <= th[n], le[n], ri[n])
        b += v[q]
    return np.float32((1 / (1 + np.exp(-a)) + 1 / (1 + np.exp(-b))) / 2)


class Grid:
    """the area's pixels, and any GRIB message put on them"""
    def __init__(s, A):
        s.w, s.h = A['size']; z = A.get('zoom', 1); s.coords_zoom = z; x0, y0 = V.gx(A['west']), V.gy(A['north']); inv = lambda y: np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * y / V.WORLD)))); s.lon, s.lat = (x0 + (np.arange(s.w) + .5) * z) / V.WORLD * 360 - 180, inv(y0 + (np.arange(s.h) + .5) * z); s.coords = [A['west'], A['north'], float((x0 + s.w * z) / V.WORLD * 360 - 180), float(inv(y0 + s.h * z))]

    def read(s, b):
        import pygrib; m = pygrib.fromstring(b); return m, np.asarray(np.ma.filled(m.values, np.nan), np.float32)

    def mrms(s, b, top):                                      # an MRMS grid: the strongest (top) or the mean of the cells around each pixel; its spacing is its own (Hawaii 0.005 degrees, Alaska 0.01)
        m, v = s.read(gzip.decompress(b)); q = m.iDirectionIncrementInDegrees; n = max(1, round(.01 / q)); la0, lo0 = m.latitudeOfFirstGridPointInDegrees, (m.longitudeOfFirstGridPointInDegrees + 180) % 360 - 180; x, y = np.meshgrid(((s.lon - lo0) / q).astype(np.float32), ((la0 - s.lat) / q).astype(np.float32)); f = lambda a: cv2.remap(a, x, y, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=-999)
        return f(cv2.dilate(v, np.ones((n, n), np.uint8)) if top else v), v, f

    def reach(s, b, land):                                    # km from the islands (less 10), from the model's own edges when inside them (their corners rounded), and beyond them, at each pixel
        import pygrib; la, lo = pygrib.fromstring(b).latlons(); lo = np.where(lo > 180, lo - 360, lo); kx = 111.2 * np.cos(np.radians(s.lat.mean())); X, Y = np.meshgrid(s.lon, s.lat); m = np.ones((s.h, s.w), np.uint8); px = lambda p: ((p[0] - s.lon[0]) / (s.lon[1] - s.lon[0]), np.interp(-p[1], -s.lat, np.arange(s.h)))
        for q in land: cv2.fillPoly(m, [np.int32(np.rint([px(p) for p in q]))], 0)
        side = [(X - lo.min()) * kx, (lo.max() - X) * kx, (Y - la.min()) * 111.2, (la.max() - Y) * 111.2]; edge = sum(1 / np.maximum(d, .01) ** 2 for d in side) ** -.5
        return np.float32(np.maximum(cv2.distanceTransform(m, cv2.DIST_L2, 5) * (s.lon[1] - s.lon[0]) * kx - 10, 0)), np.float32(edge), np.float32(np.hypot(*(np.maximum(np.maximum(-side[i], -side[i + 1]), 0) for i in (0, 2))))

    def model(s, b, fill):                                    # a model grid (regular in its own projection): bilinear, by its own latitudes and longitudes
        m, v = s.read(b); la, lo = m.latlons(); lo = np.where(lo > 180, lo - 360, lo)
        if m.gridType != 'mercator': raise RuntimeError(f'grid {m.gridType}')
        x = np.interp(s.lon, lo[0], np.arange(lo.shape[1])); up = la[0, 0] < la[-1, 0]; y = np.interp(s.lat, la[:, 0] if up else la[::-1, 0], np.arange(la.shape[0])); y = y if up else la.shape[0] - 1 - y; X, Y = np.meshgrid(x.astype(np.float32), y.astype(np.float32)); return cv2.remap(np.nan_to_num(v, nan=fill).astype(np.float32), X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=fill)


def message(get, url, rx, idx=None):
    L = idx or get(url + '.idx').decode().splitlines(); k = next((i for i, l in enumerate(L) if re.search(rx, l)), None)
    if k is None and hasattr(get, 'real'): get.note('noaa', f'{url.split("/")[-1]}: ours has no {rx[:40]}'); return message(get.real, url, rx)      # a field the gatherer does not save
    if k is None: raise RuntimeError(f'{url.split("/")[-1]}: no {rx[:60]}')
    return get(url, (int(L[k].split(':')[1]), int(L[k + 1].split(':')[1]) - 1 if k + 1 < len(L) else ''))


def station_errors(A, area, met, sites, t0, out, base, same={}):
    """now.json, for the Worker (worker/index.js areaFile, areaNow; RESEARCH 65 and 68): how far the NBM is off at each station by its newest report, with how such errors spread to the places around (as pipeline/now.py) and how much of them is left hours ahead (<area>_now.json). The Worker adds them to the hours it has, which
    are the NBM's, so no map of the model goes with it. The run of two hours before, so it covers every report. met: {station: [minute of the report, temperature, dew point in deg F, wind in kt]}; sites: {station: [lon, lat, elevation in m, "asos" for an airport]}. Wind: airports alone. -> the manifest's part "now" (its path)"""
    import pygrib, pyproj; fit = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), area + '_now.json'))); g0 = t0.replace(minute=0, second=0, microsecond=0); H = [g0 + dt.timedelta(hours=k) for k in range(-1, 2)]; get = lambda q, h: f'{NBM}/blend.{q:%Y%m%d}/{q:%H}/core/blend.t{q:%H}z.core.f{int((h - q).total_seconds() // 3600):03d}.{A["nbm"]}.grib2'
    with cf.ThreadPoolExecutor(8) as ex:
        q = next((q for q in (g0 - dt.timedelta(hours=k) for k in range(2, 8)) if all(ex.map(lambda h: ok(get(q, h) + '.idx'), H))), None)
        if q is None: raise RuntimeError('no NBM run for now')
        B = list(ex.map(lambda a: message(http, get(q, a[0]), a[1].format(int((a[0] - q).total_seconds() // 3600))), [(h, rx) for h in H for rx in (r':TMP:2 m above ground:{} hour fcst:$', r':DPT:2 m above ground:{} hour fcst:$', r':WIND:10 m above ground:{} hour fcst:$')]))
    ids = sorted(i for i in met if i in sites and 0 <= gauges.minute(t0) + 5 - met[i][0] <= 95 and not (i in same and met[i][0] - same[i][1] >= gauges.STUCK)); first = gauges.minute(H[0]); P = np.array([sites[i][:2] for i in ids], float); V_ = []      # not a sensor on one reading for 18 hours: it is stuck
    for k, b in enumerate(B):
        m = pygrib.fromstring(b); z = np.asarray(np.ma.filled(m.values, np.nan), np.float32)
        if not k: p = pyproj.Proj(m.projparams); la, lo = m.latlons(); (x0, y0), (x1, y1), (x, y) = p(lo[0, 0], la[0, 0]), p(lo[-1, -1], la[-1, -1]), p(P[:, 0], P[:, 1]); xy = np.float32((x - x0) / (x1 - x0) * (z.shape[1] - 1))[None], np.float32((y - y0) / (y1 - y0) * (z.shape[0] - 1))[None]
        v = cv2.remap(z, *xy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan)[0]; V_.append(v * 1.8 - 459.67 if k % 3 < 2 else v * 1.943844)
    V_ = np.stack(V_).reshape(3, 3, -1); o = {}
    for v, (nm, lim) in enumerate((('temp', fit['check']), ('dpt', fit['check']), ('wind', 25))):
        o[nm] = []
        for k, i in enumerate(ids): u = min(max((met[i][0] - first) / 60, 0), 1.999); n = int(u); r = met[i][v + 1]; e = np.nan if r is None or nm == 'wind' and sites[i][3] != 'asos' else r - (V_[n, v, k] * (1 - u + n) + V_[n + 1, v, k] * (u - n)); o[nm].append(int(round(e * 10)) if abs(e) <= lim else None)
    json.dump({'issue': t0.isoformat() + 'Z', 'fits': fit['fits'], 'at': fit['at'], 'share': fit['share'], 'near': 24, 'max_age': 100, 'id': ids, 'lat': [round(sites[i][1], 4) for i in ids], 'lon': [round(sites[i][0], 4) for i in ids], 'elev': [round(sites[i][2]) for i in ids], 't': [met[i][0] for i in ids], **o}, open(os.path.join(out, 'now.json'), 'w'), separators=(',', ':'))
    print(f'now: {len(ids)} stations, NBM {q:%d %H}Z'); return {'now': {'path': base + 'now.json'}}


class Area(V.Run):
    more = (411,)                                             # a moment more than the lower 48's (radarfield.KEPT), which ends sooner
    sea = None                                                # where the NBM ends inside the map (model_; Puerto Rico)
    def __init__(s, A, at=None, models=True, rain=None):                  # models: False, the radar's part alone (research/hawaii/accuracy.py)
        s.name = next(k for k, a in AREAS.items() if a['nbm'] == A['nbm']); s.G, s.grid, s.every = None, Grid(A), A.get('arrows', (.48, .48)); g = s.grid; s.km = V.SC / (40075 / V.WORLD * A.get('zoom', 1) * np.cos(np.radians(g.lat.mean())));     # coarse pixels a km
        now = at or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None); Z, FL = [{dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S'): k for d in {now.date(), (now - dt.timedelta(minutes=80)).date()} for k in re.findall(r'<Key>([^<]+)</Key>', http(f'{MRMS}?list-type=2&max-keys=1000&prefix={A["mrms"]}/{p}/{d:%Y%m%d}/').decode())} for p in ('MergedReflectivityQCComposite_00.50', 'PrecipFlag_00.00')]
        s.t0 = max(t for t in Z if t <= now); mins = lambda t: (t - s.t0).total_seconds() / 60; use = [t for t in sorted(Z) if -66 <= mins(t) <= 0][::-1][::2][::-1]; assert (now - s.t0).total_seconds() < 1800 and len(use) >= 8, 'no radar'
        flag = lambda t: FL[min(FL, key=lambda u: abs(u - t))]
        with cf.ThreadPoolExecutor(8) as ex: raw = list(ex.map(lambda t: (http(MRMS + Z[t]), http(MRMS + flag(t))), use))
        s.ST = np.array([mins(t) for t in use]); s.S, s.P = [], []
        for a, b in raw:                                      # the reflectivity at 1 km (10 where dry), and the share of each 2 km cell where something falls
            z, _, _ = g.mrms(a, True); s.cov = z > -998; s.S.append(np.where(z >= 10, z, 10).astype(np.float32)); f, v, on = g.mrms(b, False); wet = on(cv2.blur((v > 0).astype(np.float32), (3, 3))); s.P.append(cv2.resize(wet.clip(0, 1), (V.W, V.H), interpolation=cv2.INTER_AREA))
        try: s.HA = hail.Hail(http, A['mrms'], s.t0, g.coords, (V.H, V.W))
        except Exception as e: s.HA = None; print('hail: none', type(e).__name__, str(e)[:80])      # the map is then without it
        s.models, s.past, s.C = models, bool(at), None
        if models: s.model_(A)
        s.motion_(); s.seen = cv2.GaussianBlur(cv2.resize(s.cov.astype(np.float32), (V.W, V.H), interpolation=cv2.INTER_AREA), (0, 0), 6); s.seen = np.where(s.seen > .999, 1, s.seen).astype(np.float32); s.gx, s.gy = np.meshgrid(np.arange(V.W, dtype=np.float32), np.arange(V.H, dtype=np.float32)); s.fx, s.fy = np.meshgrid(np.arange(g.w, dtype=np.float32), np.arange(g.h, dtype=np.float32)); s.N0 = V.above(cv2.resize(s.S[-1], (V.W, V.H), interpolation=cv2.INTER_AREA), s.solid(0))

        if rain: s.rain_(gauges.Around(rain, s.t0))

    def arrows(s):                                            # where the page draws the motion arrows: as the lower 48's (pipeline/nowcast.py motion_vectors, every 0.96 degrees), where there is an echo of 25 dBZ around; as far apart as suits the size of the area (A['arrows']: degrees of longitude and latitude)
        g = s.grid; z = s.S[-1]; o = []; dx, dy = s.every
        for la in np.arange(np.floor(g.lat.min() / dy) * dy, g.lat.max(), dy):
            for lo in np.arange(np.floor(g.lon.min() / dx) * dx, g.lon.max(), dx):
                y, x = np.abs(g.lat - la) <= dy / 2, np.abs(g.lon - lo) <= dx / 2
                if y.any() and x.any() and z[np.ix_(y, x)].max() >= 25: o.append([round(float(lo), 2), round(float(la), 2)])
        return o

    def covered(s): return s.cov                              # where the words may read the picture
    def hours_(s, n=5): h = s.t0.replace(minute=0, second=0) + dt.timedelta(hours=1); return [((h + dt.timedelta(hours=k)) - s.t0).total_seconds() / 60 for k in range(n)]
    def later_(s, F, read, one=None):
        """the hours H+6 to H+8, so the map has the page's own chances to the end of the lower 48's and does not stand still (the owner, 2026-12-29): laterHours of worker/timeline.js, term by term (RESEARCH 74, 75, 78), from our fifth hour and the NBM run the hourly forecast reads (00, 06, 12 or 18 UTC, 3 hours old or more). The page reads them from here. F: the fit; read: a message -> its chance on the grid of s; one: where the hourly forecast has another chance for an hour than the NBM's own (Alaska, toward snow), (address of a file by its hour, first hour, last) -> that chance on the grid of s.C"""
        h0 = s.t0.replace(minute=0, second=0, microsecond=0); a = h0 - dt.timedelta(hours=3); run = a.replace(hour=a.hour // 6 * 6); f0 = int((h0 - run).total_seconds() // 3600) + 1      # f0: the start of H+1, in hours after the run
        b0 = (f0 + 4) // 6 * 6; W = [b0 - 6, b0, b0 + 6]; J = [(f0 + k, f0 + k + 1) for k in range(4, 8)] + [(b, b + 6) for b in W if b >= 0]; url = lambda f: f'{NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{f:03d}.{AREAS[s.name]["nbm"]}.grib2'
        with cf.ThreadPoolExecutor(8) as ex: P = dict(zip(J, ex.map(lambda j: message(http, url(j[1]), rf':APCP:surface:{j[0]}-{j[1]} hour acc fcst:prob >0.254'), J)))
        P = {j: one(url, *j) if one and j[1] - j[0] == 1 else read(b) for j, b in P.items()}; l = lambda p: np.log(np.clip(p, .005, .995) / (1 - np.clip(p, .005, .995))); nb = lambda k: l(np.minimum(P[f0 + k, f0 + k + 1], F['cap'])); W = [b for b in W if b >= 0]
        def six(x): i = int(np.clip(np.searchsorted([b + 3 for b in W], x, side='right') - 1, 0, len(W) - 2)); f = float(np.clip((x - W[i] - 3) / 6, 0, 1)); return (1 - f) * l(P[W[i], W[i] + 6]) + f * l(P[W[i + 1], W[i + 1] + 6])
        o = l(s.C[4]); n5 = l(P[f0 + 4, f0 + 5])
        for k in (5, 6, 7):
            g = np.exp(-(k - 4) / F['keep']); q = six(f0 + k + .5); w = F.get('over')
            z = g * (w[0] * o + w[1] * (nb(k) - nb(4)) + w[4]) + (1 - g) * (w[2] * nb(k) + w[3] * q + w[5]) if w else F['w'][0] * nb(k) + F['w'][1] * g * (o - n5) + F['w'][2] * q + F['w'][3]
            s.C.append(s.offshore(np.float32(1 / (1 + np.exp(-z)))))
        s.CT = [m + 30 for m in s.hours_(len(s.C))]; print(f'hours 6 to 8: NBM {run:%d %H}Z', flush=True)

    def inputs(s, G, pick=lambda a: a.ravel()):               # for each hour H+1 to H+5: the inputs of GROUND, a row a place; G: the gauges' eight at the places
        T = range(0, 361, 10); P = np.stack([pick(s.chance(max(t, 1))) for t in T]); o = []
        for m in s.hours_(): q = [i for i, t in enumerate(T) if m - 5 <= t <= m + 65]; o.append(np.column_stack([pick(s.NP[int(np.argmin(abs(s.NT - m - 30)))]), P[q].mean(0), P[q].max(0), G]))
        return o

    def reported(s, t):                                        # rain the airports report, about 4 km around each, at minute t: by the newest report before t, or before now for the minutes to come
        o = np.zeros((V.H, V.W), np.float32); q = gauges.minute(s.t0)
        for x, y, v in s.wx:
            r = next((r for r in v[::-1] if r[0] <= q + min(t, 0)), None)
            if r and r[1] and q + t - r[0] <= 120: d = np.hypot(s.gx - x, s.gy - y) / s.km; o = np.maximum(o, np.float32(np.interp(q + t - r[0], *zip(*RAINS))) * np.float32(1 - V.ss(d, 3, 9)))
        return o

    def rain_(s, around):                                     # the chance of rain at the ground in each hour, on the grid: what the map after 2 hours is drawn from and the hours are read from
        g = s.grid; lo, la = (cv2.resize(np.float32(a), (V.W, V.H), interpolation=cv2.INTER_AREA).ravel() for a in np.meshgrid(g.lon, g.lat)); G_ = np.concatenate([around.at(lo[i:i + 20000], la[i:i + 20000]) for i in range(0, len(lo), 20000)]); w, n, e, b = g.coords; my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2)); s.wx = [((p[0] - w) / (e - w) * V.W, (my(n) - my(p[1])) / (my(n) - my(b)) * V.H, v) for p, v in around.rain.values()]; s.C = [s.offshore(ground(k, X, (s.t0.hour + 1 + k) % 24).reshape(V.H, V.W)) for k, X in enumerate(s.inputs(G_))]; s.later_(LATER[AREAS[s.name]['nbm']], lambda b: cv2.resize(g.model(b, 0.), (V.W, V.H), interpolation=cv2.INTER_AREA) / 100)

    def model_(s, A):                                         # the newest runs that are there for the last hour needed: the NBM's hourly chance, and GFS (its rate as a square root, as fitted)
        g = s.grid; h = s.t0.replace(minute=0, second=0); last = h + dt.timedelta(hours=END // 60 + 1); dn = lambda a: cv2.resize(a, (V.W, V.H), interpolation=cv2.INTER_AREA); f_ = lambda q, t: int((t - q).total_seconds() // 3600)
        nu, gu = lambda q, f: f'{NBM}/blend.{q:%Y%m%d}/{q:%H}/core/blend.t{q:%H}z.core.f{f:03d}.{A["nbm"]}.grib2', lambda q, f: f'{GFS}/gfs.{q:%Y%m%d}/{q:%H}/atmos/gfs.t{q:%H}z.pgrb2.0p25.f{f:03d}'
        def newest(first, step, url, n):                      # every hour is looked for: a run's hours do not come out in order
            for k in range(n):
                q = first - dt.timedelta(hours=k * step); L = range(f_(q, h), f_(q, last) + 1)
                with cf.ThreadPoolExecutor(8) as ex:
                    if all(ex.map(lambda f: f < 1 or ok(url(q, f) + '.idx'), L)): return q
            raise RuntimeError('no model run')
        a, b = (s.t0 - dt.timedelta(minutes=m if s.past else 0) for m in (72, 270))      # a past time (--at): only runs that were out by then
        n = newest(a.replace(minute=0, second=0), 1, nu, 9); q = newest(b.replace(hour=b.hour // 6 * 6, minute=0, second=0), 6, gu, 5); L = [f_(n, h) + i for i in range(1, END // 60 + 2)]; M = [f_(q, h) + i for i in range(0, END // 60 + 2)]
        X, Y = np.meshgrid(((g.lon % 360) / .25).astype(np.float32), ((90 - g.lat) / .25).astype(np.float32)); at = lambda b: np.sqrt(dn(cv2.remap(g.read(b)[1] * 3600, X, Y, cv2.INTER_LINEAR)).clip(0, 25))
        with cf.ThreadPoolExecutor(6) as ex: C = list(ex.map(lambda f: message(http, nu(n, f), rf':APCP:surface:{f - 1}-{f} hour acc fcst:prob >0.254'), L)); D = list(ex.map(lambda f: message(http, gu(q, f), rf':PRATE:surface:(anl|{f} hour fcst)'), M))
        s.NT = np.array([(n + dt.timedelta(hours=f, minutes=-30) - s.t0).total_seconds() / 60 for f in L]); s.NP = [dn(g.model(b, 0.)) / 100 for b in C]; s.sea = [dn(a) for a in g.reach(C[0], A['land'])] if 'land' in A else None; s.GT = np.array([(q + dt.timedelta(hours=f) - s.t0).total_seconds() / 60 for f in M]); s.GR = [at(b) for b in D]; print(f'radar {s.t0:%Y-%m-%d %H:%M}, NBM {n:%d %H}Z, GFS {q:%d %H}Z')

    def motion_(s):                                           # the storms' motion over the past hour, 1 km pixels a minute; after 2 hours it comes to rest, as the picture does
        img = lambda z: np.clip(cv2.GaussianBlur(np.maximum(z - 10, 0), (0, 0), 2) * 6, 0, 255).astype(np.uint8); half = lambda z: cv2.resize(z, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)

        def between(Z, T, gap, k):                            # k: pixels of 1 km a pixel of Z
            num, den = np.zeros((V.GH, V.GW, 2), np.float32), np.zeros((V.GH, V.GW), np.float32)
            for i in range(len(Z)):
                j = next((j for j in range(i + 1, len(Z)) if T[j] - T[i] >= gap), None)
                if j is None: break
                a, b = img(Z[i]), img(Z[j]); f = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); v = (f.calc(a, b, None) - f.calc(b, a, None)) / 2 * k / (T[j] - T[i]); w = np.maximum(a, b).astype(np.float32); sm = lambda q: cv2.resize(q, (V.GW, V.GH), interpolation=cv2.INTER_AREA); num += sm(v * w[..., None]); den += sm(w)
            m = num.sum((0, 1)) / max(den.sum(), 1e-3); b = lambda q: cv2.GaussianBlur(q, (0, 0), 3); e = .02 * max(float(den.max()), 1e-3); return (b(num) + e * m) / (b(den) + e)[..., None]
        r = between([half(z) for z in s.S], s.ST, 8, 2); s.TT = list(range(-60, (END if s.models else 120) + 1, V.DT)); s.MO = {t: r * np.float32(1 - V.ss(t, 105, 135)) if s.models else r for t in s.TT}

    def back(s, t, scale):                                    # where in the newest scan (scale 1: 1 km, V.SC: 4 km) what is at each place at minute t comes from
        d = s.moved(t); g = (s.fx, s.fy) if scale == 1 else (s.gx, s.gy); q = cv2.resize(d, g[0].shape[::-1], interpolation=cv2.INTER_CUBIC) * np.float32(scale); return g[0] - q[..., 0], g[1] - q[..., 1]

    def near(s, Z, T, t, scale):                              # the pictures either side of t, both moved to it
        i = int(np.clip(np.searchsorted(T, t, side='right') - 1, 0, len(T) - 2)); f = np.float32(np.clip((t - T[i]) / (T[i + 1] - T[i]), 0, 1)); g = (s.fx, s.fy) if scale == 1 else (s.gx, s.gy); k = min(s.MO, key=lambda u: abs(u - t)); v = cv2.resize(s.MO[k], g[0].shape[::-1], interpolation=cv2.INTER_CUBIC) * np.float32(scale); at = lambda j: cv2.remap(Z[j], g[0] + np.float32(T[j] - t) * v[..., 0], g[1] + np.float32(T[j] - t) * v[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); return (1 - f) * at(i) + f * at(i + 1)

    def offshore(s, a):
        """a chance where the NBM ends inside the map (Puerto Rico's covers 40% of it; model() has its last values beyond, which drew stripes): as it is to 10 km from the islands; over the sea its hard lines softened, and past the NBM's edge what lies along it blurred on, all of it thinning out from a fifth of the way to the edge to 52 km beyond (the map's own northern edge), so that the rain stops in no line"""
        if s.sea is None: return a
        off, edge, out = s.sea; on = (out <= 0).astype(np.float32); a = np.float32(a); ss = lambda x, u, v: V.ss(x, u, v).astype(np.float32)
        def soft(km): b = lambda q: cv2.GaussianBlur(q, (0, 0), km * s.km, borderType=cv2.BORDER_REPLICATE); return b(a * on) / np.maximum(b(on), 1e-3)
        m = ss(off, 0, 30); far = soft(30.); v = a * (1 - m) + soft(6.) * m; e = 1 - (1 - ss(edge, 0, 40)) * m; v = far + (v - far) * e; w = ss(np.clip((edge + 52 - out) / (.8 * (off + edge) + 52), 0, 1), 0, 1)
        return np.where(off <= 0, a, (v - np.maximum(v - .1, 0) * (1 - w)) * ss(w, 0, .25))      # the map begins to draw at 10%: what is over it thins evenly

    def chance(s, t):
        """the chance that something falls at minute t (over 0): RESEARCH 60"""
        sp = lambda a, km: cv2.GaussianBlur(a, (0, 0), max(km * s.km, .3)); g = lambda z: 1 / (1 + np.exp(-z)); T = [x[0] for x in FIT['to2h']]; k = float(V.ss(t, 120, 150)); m = min(max(t, T[0]), T[-1]); o = 0
        p = V.ss(cv2.remap(s.P[-1], *s.back(min(t, 120), V.SC), cv2.INTER_LINEAR), .05, .3).astype(np.float32); near = lg(sp(p, 40.))
        if k < 1:
            i = min(int(np.searchsorted(T, m, side='right')) - 1, len(T) - 2); f = (m - T[i]) / (T[i + 1] - T[i]); a, b = FIT['to2h'][i:i + 2]; w = (1 - f) * np.array(a[2]) + f * np.array(b[2]); o = (1 - k) * g(w[0] * lg(sp(p, (1 - f) * a[1] + f * b[1])) + w[1] * near + w[2])
        if not s.models: return np.float32(o)
        def at(Z, U): i = int(np.clip(np.searchsorted(U, t, side='right') - 1, 0, len(U) - 2)); f = np.clip((t - U[i]) / (U[i + 1] - U[i]), 0, 1); return (1 - f) * Z[i] + f * Z[i + 1]
        n, r = lg(at(s.NP, s.NT)), at(s.GR, s.GT); u = min(max(t - 150, 0) / 210, 1); f = lambda X, w: g(sum((w[i] + u * w[len(X) + i]) * x for i, x in enumerate(X)) + u * w[2 * len(X)] + w[-1])
        if k > 0: o = o + k * s.offshore(f([near, lg(sp(p, 90.)), n, r], FIT['later']['all']))
        if s.seen.min() < 1: o = s.seen * o + (1 - s.seen) * s.offshore(f([n, r], FIT['later']['models']))
        return np.float32(o)

    def hours_file(s, path, base):                            # hours.bin: for each place of the grid the chance (percent) of the hours H+1 to H+8, a byte each and together (to H+5 our own; then handed over to the NBM, later_), so the Worker reads one place with one short request -> the manifest's part "hours"
        if s.C is None: return {}
        np.rint(100 * np.stack(s.C, -1)).clip(0, 100).astype(np.uint8).tofile(path); h = s.t0.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1); return {'hours': {'file': base + 'hours.bin', 'width': V.W, 'height': V.H, 'start': h.isoformat() + 'Z', 'n': len(s.C)}}

    def solid(s, t):
        """how solid the map is drawn at minute t: seen by radar, or the chance that something falls, faint at 10% to full at 50% as the lower 48's"""
        if t <= 0: return np.maximum(V.ss(s.near(s.P, s.ST, t, V.SC), .05, .3), s.fill(t)).astype(np.float32)
        u = float(V.ss(t, 0, 30)); o = u * np.clip((s.chance(t) - .1) / .4, 0, 1)
        if u < 1: o = o + (1 - u) * V.ss(cv2.remap(s.P[-1], *s.back(t, V.SC), cv2.INTER_LINEAR), .05, .3)
        if s.C is not None: k = float(V.ss(t, 90, 150)); o = np.maximum((1 - k) * o, s.fill(t))      # the showers seen fade into the chance at the ground, which has them in it
        return np.float32(o)

    def fill(s, t):
        """the chance of rain at the ground as the map draws it (RESEARCH 63): faint at 10%, full at 50%. After 2 hours it is the map. Until then the radar's showers are drawn too, and this fills in what the radars miss; now and before, never as solid as rain that is falling, but where an airport reports it"""
        if s.C is None: return np.float32(0)
        i = int(np.clip(np.searchsorted(s.CT, t, side='right') - 1, 0, len(s.C) - 2)); f = float(np.clip((t - s.CT[i]) / 60, 0, 1)); o = np.clip(((1 - f) * s.C[i] + f * s.C[i + 1] - .1) / .4, 0, 1); k = float(V.ss(t, 0, 30)); return np.maximum(np.float32(o * (k + (1 - k) * .45)), np.clip((s.reported(t) - .1) / .4, 0, 1))

    def picture(s, t):
        so = s.solid(t); kf = float(V.ss(t, 105, 135)); big = lambda a: cv2.resize(a, (V.W1, V.H1), interpolation=cv2.INTER_CUBIC); z = s.near(s.S, s.ST, t, 1) if t <= 0 else cv2.remap(s.S[-1], *s.back(min(t, 120), 1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=10)
        z = np.maximum(z, 10).astype(np.float32); m = (z > 12).astype(np.float32)
        def around(km): b = lambda a: cv2.GaussianBlur(cv2.resize(a, (V.W, V.H), interpolation=cv2.INTER_AREA), (0, 0), km * s.km); q = b(m); return big(np.where(q > 2e-4, b(z * m) / np.maximum(q, 1e-6), 18.))      # the strength of the showers around
        if t > 0: z = np.where((z <= 12) & (big(so) > .02), around(8.) * .85, z)      # drawn, but the newest scan has nothing just there: weaker than what is around it
        if kf > 0: z = (1 - kf) * z + kf * np.where(big(so) > .02, around(30.) * .85, 10)      # past 2 hours no single shower is drawn
        no = np.zeros((V.H, V.W), np.float32); return V.Picture(z.astype(np.float32), so, no, no, s.hail(t))


class Light(V.Run):
    """the same run at a quarter of the size, for a page that has the area at the edge of a wide view: what it can show there, at a tenth of the weight. The moments of the full one, made smaller, on a frame of whole blocks of 32"""
    def __init__(s, R, T):
        if hasattr(R, 'still'): s.still = R.still      # as the full run was judged (radarfield.follows); these cells are too coarse to tell
        s.more = R.more; s.TT, s.w0, s.h0 = R.TT, V.W1, V.H1; s.P = {t: s.small(R.picture(t)) for t in T}; s.MO0 = R.MO; s.arrows = R.arrows
    def small(s, p): f = lambda a: cv2.resize(np.float32(a), (a.shape[1] // 4, a.shape[0] // 4), interpolation=cv2.INTER_AREA); return V.Picture(f(p.dbz), f(p.solid), f(p.snow), f(p.ice), None if p.hail is None else f(p.hail))
    def fit(s): pad = lambda a, h, w, v: np.pad(a, ((0, h - a.shape[0]), (0, w - a.shape[1])), constant_values=v); s.P = {t: V.Picture(pad(p.dbz, V.H1, V.W1, 10), *(pad(a, V.H, V.W, 0) for a in (p.solid, p.snow, p.ice)), None if p.hail is None else pad(p.hail, V.H, V.W, 0)) for t, p in s.P.items()}; s.MO = {t: cv2.resize(m, (V.GW, V.GH), interpolation=cv2.INTER_AREA) / 4 for t, m in s.MO0.items()}
    def picture(s, t): return s.P[t]


def light(R, A, issued, out, stamp, base, lap):               # -> the manifest's part "lite"
    end = R.TT[-1]; L = Light(R, [*range(-60, 1, 6), *(t for t in (*F.KEPT, *R.more) if t < end - 9), end]); w, h = (-(-n // 128) * 32 for n in A['size']); z = A.get('zoom', 1) * 4; c = Grid({**A, 'size': (w, h), 'zoom': z}).coords; F.use(w, h); L.fit(); tmp = os.path.join(out, 'lite'); st, ix, _ = F.write(L, issued, tmp, base, c, lambda: np.ones((V.H1, V.W1), bool), lap); d = os.path.join(out, stamp)
    for n in ('soft.bin', 'sharp.bin'): os.replace(os.path.join(tmp, st, n), os.path.join(d, 'lite_' + n))
    ix['files'] = {'soft': 'lite_soft.bin', 'sharp': 'lite_sharp.bin'}; json.dump(ix, open(os.path.join(d, 'lite.json'), 'w'), separators=(',', ':')); return {'lite': {'base': ix['base'], 'index': ix['base'] + 'lite.json', 'coords': c}}


def ok(u):
    try: http(u, (0, 9)); return True
    except Exception: return False


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('area'); ap.add_argument('out'); ap.add_argument('--at'); ap.add_argument('--base'); ap.add_argument('--have', default=''); ap.add_argument('--gauges'); a = ap.parse_args(); A = AREAS[a.area]; use(a.area); t = time.time(); cv2.setNumThreads(1); lap = lambda x: print(f'{time.time() - t:5.0f} s  {x}', flush=True); F.use(*A['size']); at = a.at and dt.datetime.strptime(a.at, '%Y%m%d%H%M')
    if a.area == 'alaska':                                    # the NBM's runs of 00, 06, 12 and 18 UTC as the gatherer saved them, NOAA for what is not there; the other runs, the radar and the HRRR as before
        import alaska, shelf; global http; saved = http = alaska.G.http = shelf.First(http); R = alaska.Alaska(A, at)
    else: R = Area(A, at, rain=json.load(open(a.gauges)) if a.gauges else None)
    lap('radar and models read')
    if R.t0.isoformat() + 'Z' == a.have: print('already made:', a.have); return
    base = a.base or f'radar/region/{a.area}/'; issued = R.t0.isoformat() + 'Z'; stamp, ix, desc = F.write(R, issued, a.out, base, R.grid.coords, R.covered, lap); S = json.load(open(a.gauges)) if a.gauges else {}
    met, st, same = (getattr(R, 'met', {}), getattr(R, 'sites', {}), {}) if a.area == 'alaska' else (S.get('met', {}), gauges.STATIONS, S.get('same', {}))
    try: now = station_errors(A, a.area, met, st, R.t0, os.path.join(a.out, stamp), ix['base'], same) if met else {}
    except Exception as e: now = {}; print('now: none', type(e).__name__, str(e)[:120])      # the words then take the nearest report, as before
    hours = R.hours_file(os.path.join(a.out, stamp, 'hours.bin'), ix['base']); json.dump({'issue': issued, 'base': ix['base'], 'index': ix['base'] + 'index.json', 'area': a.area, 'coords': ix['coords'], 'end': R.TT[-1], 'place': {'file': ix['base'] + 'place.bin', 'issue': issued, **desc}, **hours, **now, **(light(R, A, issued, a.out, stamp, base, lap) if a.area == 'alaska' else {})}, open(os.path.join(a.out, 'entry.json'), 'w')); print('made', stamp, saved.said() if a.area == 'alaska' else ''); os.environ.get('GITHUB_OUTPUT') and open(os.environ['GITHUB_OUTPUT'], 'a').write(f'made={stamp}\n')


if __name__ == '__main__': main()
