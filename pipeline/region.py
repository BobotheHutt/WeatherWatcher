#!/usr/bin/env python3
"""The radar map for an area outside the lower 48, as a piece of the one map (docs/RESEARCH.md section 59). Hawaii so far; a trial, not on the site.

    python pipeline/region.py hawaii OUT [--at YYYYmmddHHMM] [--base radar/region/hawaii/]

The same picture and files as the lower 48's (pipeline/radarfield.py), so the page draws both the same way:
    the past hour       NOAA's combined radar of the area (MRMS: the cleaned composite, and the precipitation flag for where something falls)
    to 2 hours          the newest scan carried along the storms' motion of the past hour; how solid it is drawn is the chance that something still falls there, which spreads with time as the lower 48's estimate does
    2 to 6 hours        NOAA's RRFS (2.5 km, 15-minute steps) says where and how strong, with the NBM's hourly chance; the one passes into the other from 105 to 135 minutes
Not tuned and not scored yet: the shares below are first guesses."""
import argparse, concurrent.futures as cf, datetime as dt, gzip, json, os, re, subprocess, sys, time, urllib.request
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import radarmap as V, radarfield as F

AREAS = {'hawaii': {'mrms': 'HAWAII', 'west': -163.5, 'north': 25.0, 'size': (1088, 896), 'rrfs': '2p5km', 'model': 'hi', 'nbm': 'hi'}}      # size: multiples of 32 pixels as fine as the lower 48's (about 1.2 km at the equator)
MRMS, NOMADS, NBM = 'https://noaa-mrms-pds.s3.amazonaws.com/', 'https://nomads.ncep.noaa.gov/pub/data/nccf/com/rrfs/prod', 'https://noaa-nbm-grib2-pds.s3.amazonaws.com'
ECHO, END = 15, 360                                           # dBZ from which the model has precipitation; the last minute


def http(u, r=None):
    for k in range(4):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'weatherwatcher', **({'Range': f'bytes={r[0]}-{r[1]}'} if r else {})}), timeout=60).read()
        except Exception:
            if k == 3: raise
            time.sleep(1 + 2 * k)


def nomads(u, r=None):                                        # its header is refused by most clients over HTTP/2
    for k in range(3):
        p = subprocess.run(['curl', '-sS', '--http1.1', '-f', '-m', '60', u] + (['-r', f'{r[0]}-{r[1]}'] if r else []), capture_output=True)
        if not p.returncode: return p.stdout
        time.sleep(1 + k)
    raise RuntimeError(f'{u[-60:]}: {p.stderr.decode()[:80]}')


class Grid:
    """the area's pixels, and any GRIB message put on them"""
    def __init__(s, A):
        s.w, s.h = A['size']; x0, y0 = V.gx(A['west']), V.gy(A['north']); inv = lambda y: np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * y / V.WORLD)))); s.lon, s.lat = (x0 + np.arange(s.w) + .5) / V.WORLD * 360 - 180, inv(y0 + np.arange(s.h) + .5); s.coords = [A['west'], A['north'], float((x0 + s.w) / V.WORLD * 360 - 180), float(inv(y0 + s.h))]

    def read(s, b):
        import pygrib; m = pygrib.fromstring(b); return m, np.asarray(np.ma.filled(m.values, np.nan), np.float32)

    def mrms(s, b, top):                                      # an MRMS grid: the strongest (top) or the mean of the cells around each pixel; its spacing is its own (Hawaii 0.005 degrees, Alaska 0.01)
        m, v = s.read(gzip.decompress(b)); q = m.iDirectionIncrementInDegrees; n = max(1, round(.01 / q)); la0, lo0 = m.latitudeOfFirstGridPointInDegrees, (m.longitudeOfFirstGridPointInDegrees + 180) % 360 - 180; x, y = np.meshgrid(((s.lon - lo0) / q).astype(np.float32), ((la0 - s.lat) / q).astype(np.float32)); f = lambda a: cv2.remap(a, x, y, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=-999)
        return f(cv2.dilate(v, np.ones((n, n), np.uint8)) if top else v), v, f

    def model(s, b, fill):                                    # a model grid (regular in its own projection): bilinear, by its own latitudes and longitudes
        m, v = s.read(b); la, lo = m.latlons(); lo = np.where(lo > 180, lo - 360, lo)
        if m.gridType != 'mercator': raise RuntimeError(f'grid {m.gridType}')
        x = np.interp(s.lon, lo[0], np.arange(lo.shape[1])); up = la[0, 0] < la[-1, 0]; y = np.interp(s.lat, la[:, 0] if up else la[::-1, 0], np.arange(la.shape[0])); y = y if up else la.shape[0] - 1 - y; X, Y = np.meshgrid(x.astype(np.float32), y.astype(np.float32)); return cv2.remap(np.nan_to_num(v, nan=fill).astype(np.float32), X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=fill)


def message(get, url, rx, idx=None):
    L = idx or get(url + '.idx').decode().splitlines(); k = next(i for i, l in enumerate(L) if re.search(rx, l)); return get(url, (int(L[k].split(':')[1]), int(L[k + 1].split(':')[1]) - 1 if k + 1 < len(L) else ''))


class Area(V.Run):
    def __init__(s, A, at=None, models=True):                  # models: False, the radar's part alone (research/hawaii/accuracy.py)
        s.G, s.grid = None, Grid(A); g = s.grid; s.km = V.SC / (40075 / V.WORLD * np.cos(np.radians(g.lat.mean())));     # coarse pixels a km
        now = at or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None); Z, FL = [{dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S'): k for d in {now.date(), (now - dt.timedelta(minutes=80)).date()} for k in re.findall(r'<Key>([^<]+)</Key>', http(f'{MRMS}?list-type=2&max-keys=1000&prefix={A["mrms"]}/{p}/{d:%Y%m%d}/').decode())} for p in ('MergedReflectivityQCComposite_00.50', 'PrecipFlag_00.00')]
        s.t0 = max(t for t in Z if t <= now); mins = lambda t: (t - s.t0).total_seconds() / 60; use = [t for t in sorted(Z) if -66 <= mins(t) <= 0][::-1][::2][::-1]; assert (now - s.t0).total_seconds() < 1800 and len(use) >= 8, 'no radar'
        flag = lambda t: FL[min(FL, key=lambda u: abs(u - t))]
        with cf.ThreadPoolExecutor(8) as ex: raw = list(ex.map(lambda t: (http(MRMS + Z[t]), http(MRMS + flag(t))), use))
        s.ST = np.array([mins(t) for t in use]); s.S, s.P = [], []
        for a, b in raw:                                      # the reflectivity at 1 km (10 where dry), and the share of each 2 km cell where something falls
            z, _, _ = g.mrms(a, True); s.cov = z > -998; s.S.append(np.where(z >= 10, z, 10).astype(np.float32)); f, v, on = g.mrms(b, False); wet = on(cv2.blur((v > 0).astype(np.float32), (3, 3))); s.P.append(cv2.resize(wet.clip(0, 1), (V.W, V.H), interpolation=cv2.INTER_AREA))
        s.MT = None
        if models: s.model_(A)
        s.motion_(); s.gx, s.gy = np.meshgrid(np.arange(V.W, dtype=np.float32), np.arange(V.H, dtype=np.float32)); s.fx, s.fy = np.meshgrid(np.arange(g.w, dtype=np.float32), np.arange(g.h, dtype=np.float32)); s.N0 = V.above(cv2.resize(s.S[-1], (V.W, V.H), interpolation=cv2.INTER_AREA), s.solid(0))

    def model_(s, A):                                         # the newest RRFS run that is there whole for the hours needed, else the one before it
        g = s.grid; h = s.t0.replace(minute=0, second=0); last = h + dt.timedelta(hours=END // 60 + 1)
        for back in range(1, 5):
            r = h - dt.timedelta(hours=back); hrs = list(range(back + 1, int((last - r).total_seconds() // 3600) + 1)); url = lambda f: f'{NOMADS}/rrfs.{r:%Y%m%d}/{r:%H}/rrfs.t{r:%H}z.2dfld.{A["rrfs"]}.subh.f{f:03d}.{A["model"]}.grib2'
            try:
                with cf.ThreadPoolExecutor(4) as ex: I = dict(zip(hrs, ex.map(lambda f: nomads(url(f) + '.idx').decode().splitlines(), hrs)))
                break
            except Exception as e: print(f'RRFS {r:%d %H}Z is not whole ({str(e)[:70]}); the run before it')
        else: raise RuntimeError('no RRFS run')
        J = [(f, q) for f in hrs for q in (45, 30, 15, 0)]; name = lambda f, q: rf':REFC:.*:{f} hour fcst' if not q else rf':REFC:.*:{f * 60 - q} min fcst'
        with cf.ThreadPoolExecutor(4) as ex: B = list(ex.map(lambda j: message(nomads, url(j[0]), name(*j), I[j[0]]), J))
        s.run = r; s.MT = np.array([(r + dt.timedelta(minutes=60 * f - q) - s.t0).total_seconds() / 60 for f, q in J]); s.MZ = [np.maximum(cv2.resize(g.model(b, -20.), (V.W, V.H), interpolation=cv2.INTER_AREA), 0) for b in B]; k = s.MT <= END; k[np.argmax(~k) if (~k).any() else -1] = True; s.MZ = [z for z, u in zip(s.MZ, k) if u]; s.MT = s.MT[k]; s.end = int(min(END, s.MT[-1]) // 3 * 3)
        n = next(q for q in (h - dt.timedelta(hours=b) for b in range(1, 8)) if ok(f'{NBM}/blend.{q:%Y%m%d}/{q:%H}/core/blend.t{q:%H}z.core.f{int((last - q).total_seconds() // 3600):03d}.{A["nbm"]}.grib2.idx')); L = [int((h - n).total_seconds() // 3600) + i for i in range(2, END // 60 + 2)]
        with cf.ThreadPoolExecutor(4) as ex: C = list(ex.map(lambda f: message(http, f'{NBM}/blend.{n:%Y%m%d}/{n:%H}/core/blend.t{n:%H}z.core.f{f:03d}.{A["nbm"]}.grib2', rf':APCP:surface:{f - 1}-{f} hour acc fcst:prob >0.254'), L))
        s.NT = np.array([(n + dt.timedelta(hours=f, minutes=-30) - s.t0).total_seconds() / 60 for f in L]); s.NP = [cv2.resize(g.model(b, 0.), (V.W, V.H), interpolation=cv2.INTER_AREA) / 100 for b in C]; print(f'radar {s.t0:%Y-%m-%d %H:%M}, RRFS {r:%d %H}Z, NBM {n:%d %H}Z')

    def motion_(s):                                           # the storms' motion, 1 km pixels a minute: over the past hour from the scans, later from the model's own frames
        img = lambda z: np.clip(cv2.GaussianBlur(np.maximum(z - 10, 0), (0, 0), 2) * 6, 0, 255).astype(np.uint8); half = lambda z: cv2.resize(z, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)

        def between(Z, T, gap, k):                            # k: pixels of 1 km a pixel of Z
            num, den = np.zeros((V.GH, V.GW, 2), np.float32), np.zeros((V.GH, V.GW), np.float32)
            for i in range(len(Z)):
                j = next((j for j in range(i + 1, len(Z)) if T[j] - T[i] >= gap), None)
                if j is None: break
                a, b = img(Z[i]), img(Z[j]); f = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); v = (f.calc(a, b, None) - f.calc(b, a, None)) / 2 * k / (T[j] - T[i]); w = np.maximum(a, b).astype(np.float32); sm = lambda q: cv2.resize(q, (V.GW, V.GH), interpolation=cv2.INTER_AREA); num += sm(v * w[..., None]); den += sm(w)
            m = num.sum((0, 1)) / max(den.sum(), 1e-3); b = lambda q: cv2.GaussianBlur(q, (0, 0), 3); e = .02 * max(float(den.max()), 1e-3); return (b(num) + e * m) / (b(den) + e)[..., None]
        r = between([half(z) for z in s.S], s.ST, 8, 2); m = r if s.MT is None else between(s.MZ, s.MT, 14, 1 / V.SC); s.TT = list(range(-60, (120 if s.MT is None else s.end) + 1, V.DT)); s.MO = {}
        for t in s.TT: k = np.float32(V.ss(t, 100, 150)); s.MO[t] = (1 - k) * r + k * m

    def back(s, t, scale):                                    # where in the newest scan (scale 1: 1 km, V.SC: 4 km) what is at each place at minute t comes from
        d = s.moved(t); g = (s.fx, s.fy) if scale == 1 else (s.gx, s.gy); q = cv2.resize(d, g[0].shape[::-1], interpolation=cv2.INTER_CUBIC) * np.float32(scale); return g[0] - q[..., 0], g[1] - q[..., 1]

    def near(s, Z, T, t, scale):                              # the pictures either side of t, both moved to it
        i = int(np.clip(np.searchsorted(T, t, side='right') - 1, 0, len(T) - 2)); f = np.float32(np.clip((t - T[i]) / (T[i + 1] - T[i]), 0, 1)); g = (s.fx, s.fy) if scale == 1 else (s.gx, s.gy); k = min(s.MO, key=lambda u: abs(u - t)); v = cv2.resize(s.MO[k], g[0].shape[::-1], interpolation=cv2.INTER_CUBIC) * np.float32(scale); at = lambda j: cv2.remap(Z[j], g[0] + np.float32(T[j] - t) * v[..., 0], g[1] + np.float32(T[j] - t) * v[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); return (1 - f) * at(i) + f * at(i + 1)

    def solid(s, t):
        """how solid the map is drawn at minute t: seen by radar, or the chance that something falls, faint at 10% to full at 50% as the lower 48's"""
        if not hasattr(s, 'gx'): s.gx, s.gy = np.meshgrid(np.arange(V.W, dtype=np.float32), np.arange(V.H, dtype=np.float32))
        seen = lambda p: V.ss(p, .05, .3)
        if t <= 0: return seen(s.near(s.P, s.ST, t, V.SC)).astype(np.float32)
        k = float(V.ss(t, 105, 135)); o = 0
        if k < 1: p = seen(cv2.remap(s.P[-1], *s.back(t, V.SC), cv2.INTER_LINEAR)).astype(np.float32); q = cv2.GaussianBlur(p, (0, 0), max(.176 * t * s.km, .3)); u = float(V.ss(t, 0, 30)); o = (1 - k) * ((1 - u) * p + u * np.clip((q - .1) / .4, 0, 1))
        if k > 0: z = s.near(s.MZ, s.MT, t, V.SC); a = cv2.GaussianBlur((z >= ECHO).astype(np.float32), (0, 0), 11 * s.km); i = int(np.clip(np.searchsorted(s.NT, t, side='right') - 1, 0, len(s.NT) - 2)); f = np.clip((t - s.NT[i]) / 60, 0, 1); n = (1 - f) * s.NP[i] + f * s.NP[i + 1]; o = o + k * np.clip((.5 * a + .5 * n - .1) / .4, 0, 1)
        return np.float32(o)

    def picture(s, t):
        so = s.solid(t); kf = float(V.ss(t, 106, 126)); big = lambda a: cv2.resize(a, (V.W1, V.H1), interpolation=cv2.INTER_CUBIC)
        if t <= 0: z = s.near(s.S, s.ST, t, 1)
        else:
            z = 0
            if kf < 1: z = (1 - kf) * cv2.remap(s.S[-1], *s.back(t, 1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=10)
            if kf > 0: z = z + kf * np.maximum(big(s.near(s.MZ, s.MT, t, V.SC)), 10)
        z = np.maximum(z, 10).astype(np.float32); m = (z > 12).astype(np.float32); b = lambda a: cv2.blur(a, (25, 25)); fill = np.where(b(m) > .004, b(z * m) / np.maximum(b(m), 1e-3), 15.); z = np.where((z <= 12) & (big(so) > .02), fill * .85, z)      # drawn, but the newest scan has nothing just there: what is around it, weaker
        no = np.zeros((V.H, V.W), np.float32); return V.Picture(z.astype(np.float32), so, no, no, None)


def ok(u):
    try: http(u, (0, 9)); return True
    except Exception: return False


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('area'); ap.add_argument('out'); ap.add_argument('--at'); ap.add_argument('--base'); a = ap.parse_args(); A = AREAS[a.area]; t = time.time(); cv2.setNumThreads(1); lap = lambda x: print(f'{time.time() - t:5.0f} s  {x}', flush=True); F.use(*A['size']); R = Area(A, a.at and dt.datetime.strptime(a.at, '%Y%m%d%H%M')); lap('radar and models read')
    base = a.base or f'radar/region/{a.area}/'; issued = R.t0.isoformat() + 'Z'; stamp, ix, desc = F.write(R, issued, a.out, base, R.grid.coords, lambda: R.cov, lap); json.dump({'issue': issued, 'base': ix['base'], 'index': ix['base'] + 'index.json', 'area': a.area, 'coords': ix['coords'], 'end': R.TT[-1], 'place': {'file': ix['base'] + 'place.bin', 'issue': issued, **desc}}, open(os.path.join(a.out, 'entry.json'), 'w')); print('made', stamp)


if __name__ == '__main__': main()
