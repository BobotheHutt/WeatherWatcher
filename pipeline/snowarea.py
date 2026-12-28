#!/usr/bin/env python3
"""The Snow layer's maps for Alaska, Hawaii and Puerto Rico, beside pipeline/snowmap.py's of the lower 48 (docs/RESEARCH.md section 72).

    python pipeline/snowarea.py OUT --entry ENTRY.json [--data URL] [--now YYYYmmddHHMM]
next 24, 48, 72 h    all three: the store's hourly snowfall summed, its first 6 hours changed by the area's own map as the words' are (worker/timeline.js radarPart), so map and words agree (worker/snowareacheck.mjs, before anything is written); again with each new store or area map
on the ground        Alaska: a first guess from GFS, HRRR-Alaska (to 80 in: it piles snow up without end in the southeast) and the height of the ground, fitted on the day's own stations, then the stations' differences spread (observers and airports, ACIS; mountain sensors, SNOTEL)
past 24, 48, 72 h    Alaska: HRRR-Alaska's snowfall corrected by the stations, days ending 18 UTC. Both made every 3 hours
Puerto Rico          none ever: on the ground and past are blank. Hawaii: nothing measures its summits, so it has the forecast alone
OUT/snow/area/<area>/<product>-<tag>-<n|r>.png as snowmap.py's. ENTRY.json: the manifest's part "snowarea": {"issue", "areas": {area: {"base", "bounds", "here", "products"}}}. A product that cannot be made keeps the last one, a forecast up to 7 hours"""
import argparse, concurrent.futures as cf, datetime as dt, json, os, subprocess, sys, tempfile, urllib.request as u, zlib
import numpy as np, cv2, pyproj
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import now as Nw, region as G, satarea
import outside
from snowmap import png
from satellite import R_EARTH
HERE = os.path.dirname(os.path.abspath(__file__)); FIT = json.load(open(HERE + '/snowarea.json')); HR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
# the picture's rectangle (west, east, south, north) and widths; where the page reads a place from it; the store's area
AREAS = {'alaska': dict(box=satarea.AREAS['alaska']['box'], sizes={'n': 720, 'r': 1440}, here=(-195., -129.9, 50., 73.5), store='ak', kinds=True), 'hawaii': dict(box=satarea.AREAS['hawaii']['box'], sizes={'n': 528, 'r': 1056}, here=(-168., -146., 15.6, 28.5), store='hi'),
         'puertorico': dict(box=(-68.6, -64.0, 17.2, 19.0), sizes={'n': 230, 'r': 460}, here=(-68.6, -64.0, 17.2, 19.0), store='pr')}
LIKE = {'alaska': (.5745, .6698, 1.5)}      # the amounts of the first 6 hours, as RADAR_FIT.amount in worker/timeline.js
H1 = dt.timedelta(hours=1); g_ = lambda a, s: np.arcsinh(np.maximum(a, 0) / s); inv = lambda a, s: np.maximum(np.sinh(a) * s, 0); iso = lambda t: t.isoformat() + 'Z'


# the land border of Alaska with Canada, from the Arctic to Dixon Entrance (about 5 km true); the maps end there, as the lower 48's do at its borders
BORDER = [(-141., 74.), (-141., 60.31), (-139.98, 60.18), (-139.07, 60.35), (-139.19, 60.09), (-137.6, 59.24), (-137.5, 58.91), (-136.58, 59.16), (-136.47, 59.47), (-135.48, 59.79), (-135.03, 59.57), (-135.0, 59.28), (-133.84, 58.73), (-133.38, 58.43), (-131.71, 56.55), (-130.02, 55.91), (-130.17, 55.12), (-130.6, 54.72), (-134., 54.4)]


def alaska(lo, la):
    """1 in Alaska: west of its border with Canada, and not Russia"""
    W, H = 1500, 1500; f = lambda x, y: ((np.asarray(x) + 195) / 75 * W, (74 - np.asarray(y)) / 26 * H); m = np.zeros((H, W), np.uint8); cv2.fillPoly(m, [np.int32(np.vstack([[f(*p) for p in BORDER], [f(-134, 48), f(-195, 48), f(-195, 74)]]))], 1)
    x, y = f(lo, la); return (cv2.remap(m, np.float32(x), np.float32(y), cv2.INTER_NEAREST) > 0) & ~((lo < -169.2) & (la > 64.2)) & ~((lo < -187.9) & (la > 53.5))


def lonlat(box, W): X, Y = satarea.target(box, W); return np.degrees(X / R_EARTH), np.degrees(2 * np.arctan(np.exp(Y / R_EARTH)) - np.pi / 2)
def proj_of(g): return pyproj.Proj(proj=g['proj'], R=g['radius_m'], lat_ts=g['lat_ts'], lon_0=g['lon_0'], **({'lat_0': 90} if g['proj'] == 'stere' else {}))


def forecast(data, k, A, P):
    """-> (the store grid's meta, {hours: total in}, start, tag): each hour of the store, the first six as radarPart changes them there"""
    st, E = P['store'], P[k]; root = f"{data}/{st['path']}/{A['store']}"; M = json.loads(G.http(root + '/meta.json')); g, S = M['grid'], M['snow']; raw = G.http(f"{data}/{S['file']}"); o = S['offsets']; ny, nx = g['ny'], g['nx']; pr = proj_of(g); X, Y = np.meshgrid(g['x1'] + np.arange(nx) * g['dx_m'], g['y1'] + np.arange(ny) * g['dy_m']); lon, lat = pr(X, Y, inverse=True)
    hrs, near = ([dt.datetime.strptime(h, '%Y-%m-%dT%H:%MZ') for h in S[q]] for q in ('hours', 'near')); blk = lambda i, t: np.frombuffer(zlib.decompress(raw[o[i]:o[i + 1]]), t)
    def fall(h): v = blk(hrs.index(h), np.uint16).reshape(ny, nx); return np.where(v == 65535, np.nan, v / 10000.)
    t0 = dt.datetime.fromisoformat(E['issue'][:19]); h0 = t0.replace(minute=0, second=0); w, n, e, s = E['coords']; my = satarea.my; u_, q_ = ((lon + 180) % 360 - 180 - w) / (e - w), (my(n) - my(lat)) / (my(n) - my(s)); inn = (u_ > 0) & (u_ < 1) & (q_ > 0) & (q_ < 1); D, HB = E['place'], E['hours']
    b = G.http(f"{data}/{D['file']}"); T, tx, ty = D['tile'], D['tiles_x'], D['tiles_y']; ix = np.frombuffer(b[:8 * tx * ty], '<u4').reshape(-1, 2); ns = D['steps'][2]; Z = np.zeros((ns, ty * T, tx * T), np.uint8); seen = {}
    for q in range(tx * ty):
        a, l = map(int, ix[q]); z = seen.get(a); z = seen.setdefault(a, np.frombuffer(zlib.decompress(b[a:a + l]), np.uint8)[:ns * T * T].reshape(ns, T, T)) if z is None else z; r, c = divmod(q, tx); Z[:, r * T:r * T + T, c * T:c * T + T] = z
    px, py = np.clip(np.floor(u_ * D['width']), 0, D['width'] - 1).astype(int), np.clip(np.floor(q_ * D['height']), 0, D['height'] - 1).astype(int); hx, hy = np.clip(np.floor(u_ * HB['width']), 0, HB['width'] - 1).astype(int), np.clip(np.floor(q_ * HB['height']), 0, HB['height'] - 1).astype(int)
    C = np.frombuffer(G.http(f"{data}/{HB['file']}"), np.uint8).reshape(HB['height'], HB['width'], -1)[hy, hx].astype(np.float64); n_ = HB['n']; tot = {}; new = {}; mins = [D['steps'][0] + i * D['steps'][1] for i in range(ns)]
    for i in range(-1, 5):
        a = h0 + (i + 1) * H1
        if a not in hrs or a not in near: continue
        f = [j for j, m in enumerate(mins) if max(a, t0) <= t0 + dt.timedelta(minutes=m) < a + H1 and t0 + dt.timedelta(minutes=m) < h0 + 6 * H1]; B = Z[:, py, px][f] if f else np.zeros((0, ny, nx), np.uint8); cov, wet_ = (B != 255), (B != 255) & ((B >> 4 & 3) == 2); wet, all_ = wet_.any(0), cov.all(0); sn0 = np.nan_to_num(fall(a))
        c2 = blk(len(hrs) + near.index(a), np.int16).reshape(2, ny, nx).astype(np.float64); c2[c2 == -32768] = np.nan; pop, ts = c2[0], np.nan_to_num(c2[1] / 1000); p = C[..., max(i, 0)] / 100; ok = all_ if i < 0 else np.ones_like(all_)
        kind = (B >> 6 == 1) * 1. if A.get('kinds') else ts[None]; share = np.where(wet_, kind, 0).sum(0) / np.maximum(wet_.sum(0), 1); v = np.where(wet & (share >= .5), np.maximum(sn0, .1), sn0); dry = ~wet & ok & (pop >= 1); v = np.where(dry, sn0 * p / np.where(dry, pop / 100, 1), v); L_ = LIKE.get(k)
        if L_: lg = lambda q: np.log(np.clip(q, .005, .995) / (1 - np.clip(q, .005, .995))); v = np.where(ok, sn0 * np.minimum(L_[2], p * (1 + np.exp(-(L_[0] * lg(np.nan_to_num(pop) / 100) + L_[1])))), sn0)      # Alaska: like for like, no least amount (RESEARCH 76)
        new[a] = np.where(inn, v, sn0)
    miss = ~np.isfinite(fall(h0))
    for n2 in (24, 48, 72):
        hs = [h0 + q * H1 for q in range(n2)]
        if all(h in hrs for h in hs): t = sum(new[h] if h in new else np.nan_to_num(fall(h)) for h in hs); t[miss] = np.nan; tot[n2] = t
    return g, pr, tot, h0, dict(radar=E['issue'], store=st['path'])


def ashore(lo, la):
    """the share of land at each place of Alaska: HRRR-Alaska's, from its newest run that is there"""
    import pygrib
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0); now -= dt.timedelta(hours=now.hour % 3 + 3)
    for q in range(6):
        t = now - dt.timedelta(hours=3 * q)
        try: m = pygrib.fromstring(G.message(G.http, f'{HR}/hrrr.{t:%Y%m%d}/alaska/hrrr.t{t:%H}z.wrfsfcf00.ak.grib2', ':LAND:surface:')); break
        except Exception: continue
    p = pyproj.Proj(m.projparams); a, b = m.latlons(); (x0, y0), (x1, y1) = p(b[0, 0], a[0, 0]), p(b[-1, -1], a[-1, -1]); x, y = p(lo, la); return cv2.remap(np.float32(np.ma.filled(m.values, 0)), np.float32((x - x0) / (x1 - x0) * (a.shape[1] - 1)), np.float32((y - y0) / (y1 - y0) * (a.shape[0] - 1)), cv2.INTER_LINEAR, borderValue=0)


def onto(f, g, pr, box, W):
    lo, la = lonlat(box, W); x, y = pr(lo, la); i, j = np.float32((x - g['x1']) / g['dx_m']), np.float32((y - g['y1']) / g['dy_m']); ok = np.isfinite(f).astype(np.float32); s = cv2.remap(ok, i, j, cv2.INTER_LINEAR, borderValue=0); return np.where(s > .5, cv2.remap(np.nan_to_num(f).astype(np.float32), i, j, cv2.INTER_LINEAR, borderValue=0) / np.maximum(s, 1e-3), np.nan)


def readings(day):
    """{station: [lon, lat, height m, depth in, {day: snowfall in}]} of the morning of `day` and the two before"""
    d0 = day - dt.timedelta(days=2); q = json.dumps({'state': 'AK', 'sdate': str(d0), 'edate': str(day), 'elems': [{'name': 'snow'}, {'name': 'snwd'}], 'meta': 'll,elev,sids'}).encode(); A = json.loads(outside.open(u.Request('https://data.rcc-acis.org/MultiStnData', q, {'content-type': 'application/json'}), timeout=90).read())['data']
    f = lambda v: .05 if v == 'T' else float(v) if v not in ('M', 'S', '') and v[-1] not in 'AS' else None; B = 'https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/'; o, sn = {}, {}
    try:
        L = json.loads(outside.open(B + 'stations?stationTriplets=*:AK:SNTL&elements=SNWD&activeOnly=true', timeout=60).read()); at = {x['stationTriplet']: x for x in L}
        for i in range(0, len(L), 40):
            for r in json.loads(outside.open(f"{B}data?stationTriplets={','.join(x['stationTriplet'] for x in L[i:i + 40])}&elements=SNWD&duration=DAILY&beginDate={day}&endDate={day}", timeout=90).read()):
                v = [z.get('value') for e in r['data'] for z in e['values']]; x = at[r['stationTriplet']]
                if v and v[-1] is not None and 0 <= v[-1] < 400: sn['S' + r['stationTriplet'].split(':')[0]] = [x['longitude'], x['latitude'], x['elevation'] * .3048, float(v[-1]), {}]
    except Exception as e: print('no mountain sensors this time:', type(e).__name__, str(e)[:80])
    T = np.array([v[:3] for v in sn.values()], float).reshape(-1, 3)
    for x in A:
        m = x['meta']
        if 'll' not in m or m.get('elev') is None: continue
        lo, la, z = *m['ll'], m['elev'] * .3048
        if len(T) and ((np.hypot((T[:, 0] - lo) * 111.2 * np.cos(np.radians(la)), (T[:, 1] - la) * 111.2) < 3) & (abs(T[:, 2] - z) < 80)).any(): continue
        o[m['sids'][0].split()[0]] = [lo, la, z, f(x['data'][-1][1]), {str(d0 + dt.timedelta(days=i)): f(r[0]) for i, r in enumerate(x['data'])}]
    return {**o, **sn}


def spread(la, lo, el, land, X, e, p, step=3):
    """the stations' differences e at every place on land: worked out at every third one, which their reach allows, with the height of the ground there"""
    h, w = la.shape; q = lambda a: a[step // 2::step, step // 2::step]; A, B, C, L = q(la), q(lo), q(el), cv2.dilate(q(land).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; o = np.zeros(A.shape); a, b, c = A[L], B[L], C[L]; z = np.zeros(len(X))
    o[L] = np.concatenate([Nw.krige(a[i:i + 8000], b[i:i + 8000], c[i:i + 8000], np.zeros(len(a[i:i + 8000])), X[:, 1], X[:, 0], X[:, 2], z, e, p) for i in range(0, len(a), 8000)]); m = cv2.GaussianBlur(np.float32(L), (0, 0), 1); o = np.where(L, o, cv2.GaussianBlur(np.float32(o), (0, 0), 1) / np.maximum(m, 1e-3)); return cv2.resize(np.float32(o), (w, h), interpolation=cv2.INTER_LINEAR)


def ground(day, box, sizes):
    """Alaska's snow on the ground at 18 UTC of `day`, and the snowfall of the 24, 48 and 72 hours to then, on the picture's grid -> {product: array of the larger size}"""
    import pygrib
    t = dt.datetime(day.year, day.month, day.day, 18); url = lambda r, f: f'{HR}/hrrr.{r:%Y%m%d}/alaska/hrrr.t{r:%H}z.wrfsfcf{f:02d}.ak.grib2'; Q = [(url(t, 0), ':SNOD:surface:'), (url(t, 0), ':HGT:surface:'), (url(t, 0), ':LAND:surface:'), *[(url(t - dt.timedelta(hours=3 * h), 3), ':ASNOW:surface:0-3 hour acc') for h in range(1, 25)], (f'{G.GFS}/gfs.{t:%Y%m%d}/18/atmos/gfs.t18z.pgrb2.0p25.f000', ':SNOD:surface:')]
    S = readings(day)
    if sum(v[3] is not None for v in S.values()) < 60: raise RuntimeError('too few readings of the depth yet')
    with cf.ThreadPoolExecutor(6) as ex: B = list(ex.map(lambda q: G.message(G.http, *q), Q))
    ids = sorted(S); X = np.array([S[i][:3] for i in ids], float); W = sizes['r'] // 2; lo, la = lonlat(box, W); m = pygrib.fromstring(B[0]); p = pyproj.Proj(m.projparams); a, b = m.latlons(); (x0, y0), (x1, y1) = p(b[0, 0], a[0, 0]), p(b[-1, -1], a[-1, -1]); ny, nx = a.shape; pt = lambda lo, la: (lambda x, y: (np.float32((x - x0) / (x1 - x0) * (nx - 1)), np.float32((y - y0) / (y1 - y0) * (ny - 1))))(*p(lo, la)); V = [np.float32(np.ma.filled(pygrib.fromstring(q).values, 0)) for q in B]
    at = lambda f, lo, la, how=cv2.INTER_LINEAR: cv2.remap(f, *[np.atleast_2d(q) for q in pt(lo, la)], how, borderValue=0); near = lambda f: at(f, X[:, 0], X[:, 1], cv2.INTER_NEAREST)[0]; gf = lambda lo, la: cv2.remap(V[-1], np.atleast_2d(np.float32((np.asarray(lo) % 360) / .25)), np.atleast_2d(np.float32((90 - np.asarray(la)) / .25)), cv2.INTER_LINEAR); M = 39.3701; land = (at(V[2], lo, la) > .4) & alaska(lo, la); hg = at(V[1], lo, la); flat = (la, lo, hg, land); out = {}
    # on the ground
    y = np.array([np.nan if S[i][3] is None else S[i][3] for i in ids]); cols = lambda gfs, hr, el: np.stack([np.ones_like(el), g_(gfs, 2.), g_(np.minimum(hr, 80), 2.), el / 1000], -1); A = cols(gf(X[:, 0], X[:, 1])[0] * M, near(V[0]) * M, X[:, 2]); k = np.isfinite(y)
    if k.sum() >= 60:
        w = np.linalg.lstsq(np.vstack([A[k], np.diag([0, .5, .5, .5])]), np.r_[g_(y[k], 2.), np.zeros(4)], rcond=None)[0]; first = cols(gf(lo, la) * M, at(V[0], lo, la) * M, np.minimum(hg, X[k, 2].max())) @ w; d = inv(first + spread(*flat, X, np.where(k, g_(np.nan_to_num(y), 2.) - A @ w, np.nan), FIT['depth']), 2.); out['depth'] = np.where(land, d, np.nan); print('on the ground', day, int(k.sum()), 'stations; weights', w.round(2).tolist())
    # snowfall, a day at a time
    tot = 0
    for n in range(3):
        D = str(day - dt.timedelta(days=n)); H = np.maximum(sum(V[3 + 8 * n:11 + 8 * n]), 0) * M; y = np.array([np.nan if S[i][4].get(D) is None else S[i][4][D] for i in ids]); k = np.isfinite(y); h = near(H)
        if k.sum() < 30: break
        e = np.where(k, g_(np.nan_to_num(y), 1.) - g_(h, 1.), np.nan); f = at(H, lo, la); tot = tot + inv(g_(f, 1.) + spread(*flat, X, e, FIT['snow']), 1.); out[f'past{24 * n + 24}'] = np.where(land, tot, np.nan); print('snowfall of the day to', D, int(k.sum()), 'stations')
    return out, t


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--entry', required=True); ap.add_argument('--data', default='https://data.weatherwatcher.net'); ap.add_argument('--now'); ap.add_argument('--gate', action='store_true'); a = ap.parse_args(); now = dt.datetime.strptime(a.now, '%Y%m%d%H%M') if a.now else dt.datetime.now(dt.timezone.utc).replace(tzinfo=None); P = json.loads(G.http(f'{a.data}/manifest/latest.json?t={int(now.timestamp())}'))['parts']; last = (P.get('snowarea') or {}).get('areas', {}); O, new = {}, False
    for k, A in AREAS.items():
        old = (last.get(k) or {}).get('products', {}); pd = {}; base = f'snow/area/{k}/'; os.makedirs(os.path.join(a.out, base), exist_ok=True); w, e, s, n = A['box']
        def put(name, tag, r, info):
            nonlocal new
            for z, W in A['sizes'].items(): q = r(W); open(os.path.join(a.out, base, f'{name}-{tag}-{z}.png'), 'wb').write(png(q))
            pd[name] = {'file': f'{name}-{tag}', **info}; new = True
        shrink = lambda f: lambda W: cv2.resize(np.where(np.isfinite(f), f, 0).astype(np.float32), (W, int(round(f.shape[0] * W / f.shape[1]))), interpolation=cv2.INTER_LINEAR)
        try:                                                  # the hours ahead
            E = P.get(k); tag = f"{E['issue'][:19]}{P['store']['path']}".translate(str.maketrans('', '', '-:TZ/store')) if E and E.get('hours') else None
            if tag is None: raise RuntimeError('the area has no map')
            if (old.get('next24') or {}).get('file') == f'next24-{tag}': pd.update({q: old[q] for q in old if q.startswith('next')})
            else:
                g, pr, tot, h0, src = forecast(a.data, k, A, P)
                if a.gate:
                    d = tempfile.mkdtemp(); [v.astype('<f4').tofile(f'{d}/next{h}.f32') for h, v in tot.items()]; json.dump({'area': k, 'start': iso(h0), 'grid': g, 'hours': list(tot), 'parts': {q: P[q] for q in ('store', k, 'radar')}}, open(d + '/meta.json', 'w')); r = subprocess.run(['node', os.path.join(HERE, '..', 'worker', 'snowareacheck.mjs'), d], capture_output=True, text=True, timeout=200); print(r.stdout.strip()[-600:], r.stderr.strip()[-300:])
                    if r.returncode: raise RuntimeError('map and words do not agree: not written')
                if k == 'alaska': jj, ii = np.mgrid[0:g['ny'], 0:g['nx']]; lo_, la_ = pr(g['x1'] + ii * g['dx_m'], g['y1'] + jj * g['dy_m'], inverse=True); lo_ = np.where(lo_ > 0, lo_ - 360, lo_); in_ = alaska(lo_, la_) & (ashore(lo_, la_) > .4); tot = {h: np.where(in_, v, np.nan) for h, v in tot.items()}      # drawn on land, as the others
                for h, v in tot.items(): put(f'next{h}', tag, lambda W, v=v: onto(v, g, pr, A['box'], W), {'start': iso(h0), 'end': iso(h0 + h * H1), **src}); print(k, f'next{h}', 'up to', round(float(np.nanmax(v)), 1), 'in')
        except Exception as x:
            print(f'::warning::{k}: no new snowfall forecast ({type(x).__name__}: {str(x)[:160]})'); pd.update({q: v for q, v in old.items() if q.startswith('next') and now - dt.datetime.fromisoformat(v['start'][:19]) <= dt.timedelta(hours=7)})
        if k == 'puertorico':
            for q in ('depth', 'past24', 'past48', 'past72'): h = now.replace(minute=0, second=0, microsecond=0); put(q, 'none', lambda W: np.zeros((satarea.target(A['box'], W)[0].shape), np.float32), {'time': iso(h)} if q == 'depth' else {'start': iso(h - int(q[4:]) * H1), 'end': iso(h)}) if (old.get(q) or {}).get('file') != q + '-none' else pd.update({q: {**old[q], **({'time': iso(h)} if q == 'depth' else {'start': iso(h - int(q[4:]) * H1), 'end': iso(h)})}})
        if k == 'alaska':
            tag = f'{now.replace(hour=now.hour // 3 * 3):%Y%m%d%H}'; keep = {q: v for q, v in old.items() if not q.startswith('next')}
            if keep and all(v['file'].endswith(tag) for v in keep.values()): pd.update(keep)
            else:
                for back in (0, 1) if now.hour >= 20 else (1, 2):      # the morning's readings come in through the day
                    try:
                        r, t = ground((now - dt.timedelta(days=back)).date(), A['box'], A['sizes'])
                        if len(r) < 4: raise RuntimeError(f'too few readings yet: {list(r)}')
                        for q, f in r.items(): put(q, tag, shrink(f), {'time': iso(t), 'source': 'stations'} if q == 'depth' else {'start': iso(t - int(q[4:]) * H1), 'end': iso(t), 'source': 'stations'})
                        break
                    except Exception as x: print(f'{k}: {type(x).__name__}: {str(x)[:160]}')
                else: pd.update({q: v for q, v in keep.items() if now - dt.datetime.fromisoformat((v.get('end') or v['time'])[:19]) <= dt.timedelta(days=4)}); print('::warning::alaska: snow on the ground and past not made this time')
        if pd: O[k] = {'base': base, 'bounds': {'west': w, 'east': e, 'south': s, 'north': n}, 'here': list(A['here']), 'products': pd}
    if O and (new or O != last): json.dump({'issue': iso(now.replace(microsecond=0)), 'areas': O}, open(a.entry, 'w'), separators=(',', ':'))
    print({k: list(v['products']) for k, v in O.items()})


if __name__ == '__main__': main()
