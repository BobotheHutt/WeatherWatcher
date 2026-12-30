#!/usr/bin/env python3
"""Alaska's piece of the one map (pipeline/region.py makes and writes it; docs/RESEARCH.md sections 66 and 67): the radars see what falls near them, and most of the state is far from any. So the map is the chance that rain or snow is falling, from NOAA's HRRR-Alaska, the NBM, what the
airports report now, and the radars, now and to 6 hours (alaska.json, the model tested), with the radars' own echoes on it where there are any: the past hour as seen, then carried along their motion for an hour and a half while they give way to the chance."""
import concurrent.futures as cf, csv, datetime as dt, json, os, re, sys, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import radarmap as V, region as G, metars
HRRR = 'https://noaa-hrrr-bdp-pds.s3.amazonaws.com'
M = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'alaska.json'))); LEAD = (0, 1, 2, 3, 4, 6); RX, SN, RA, FZ = (re.compile(x) for x in ('RA|DZ|SN|SG|PL|IC|GS|GR|UP|SH', 'SN|SG|GS|IC', 'RA|DZ', 'FZRA|FZDZ|PL')); LAST = M['last']      # LAST: minutes after a report, how often it still falls there
BAND = (53., 57., 61., 65., 69.)                              # latitudes at which a distance is turned into pixels; rows between are blended


def chance(L, X):                                             # the model tested: X, the inputs by name, on any shape -> the chance at lead L (hours)
    u, w, z, k = L / 6, M['w'], M['w'][-1] + M['w'][-2] * L / 6, 0
    for n in M['inputs']:
        for a, b in zip(M['knots'][n], M['knots'][n][1:]):
            c = w[k] * (1 - u) + w[k + 1] * u; k += 2
            if c: z = z + np.float32(c) * np.clip((X[n] - a) / (b - a), 0, 1)
    return np.float32(1 / (1 + np.exp(-z)))


class Alaska(G.Area):
    still = None                                              # whether the picture is not moved after now: radarfield.follows tells, with the run
    def covered(s): return np.ones((V.H1, V.W1), bool)        # the estimate is everywhere, not only where the radars reach
    def model_(s, A):
        import pygrib, pyproj; g, t = s.grid, s.t0; back = lambda m: t - dt.timedelta(minutes=m)
        s.q = 2; s.gw, s.gh = V.W // s.q, V.H // s.q; f = lambda a, n: np.interp((np.arange(n) + .5) * len(a) / n - .5, np.arange(len(a)), a); lon, lat = np.meshgrid(f(g.lon, s.gw), f(g.lat, s.gh)); s.glon, s.glat = lon, lat      # the chance's own grid: about 4.5 km
        def native(b):                                        # a model field and where each of our cells lies on its grid
            m = pygrib.fromstring(b); z = np.asarray(np.ma.filled(m.values, np.nan), np.float32); k = z.shape
            if k not in s.at: p = pyproj.Proj(m.projparams); la, lo = m.latlons(); x0, y0 = p(lo[0, 0], la[0, 0]); x1, y1 = p(lo[-1, -1], la[-1, -1]); x, y = p(lon, lat); s.at[k] = (np.float32((x - x0) / (x1 - x0) * (k[1] - 1)), np.float32((y - y0) / (y1 - y0) * (k[0] - 1)), abs(x1 - x0) / (k[1] - 1) / 1000)
            return z, s.at[k]
        def disk(z, km, dx): r = km / dx; n = int(r); yy, xx = np.mgrid[-n:n + 1, -n:n + 1]; k = np.float32(yy ** 2 + xx ** 2 <= r * r); return cv2.filter2D(np.nan_to_num(z), -1, k / k.sum(), borderType=cv2.BORDER_REPLICATE)
        def on(z, at): return cv2.remap(z, at[0], at[1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        s.at = {}; hu = lambda r, w: f'{HRRR}/hrrr.{r:%Y%m%d}/alaska/hrrr.t{r:%H}z.wrfsfcf{int((w - r).total_seconds() // 3600):02d}.ak.grib2'; nu = lambda r, w: f'{G.NBM}/blend.{r:%Y%m%d}/{r:%H}/core/blend.t{r:%H}z.core.f{int((w - r).total_seconds() // 3600):03d}.ak.grib2'
        h = (t + dt.timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0); s.base = (h - t).total_seconds() / 60; W = [h + dt.timedelta(hours=L) for L in range(8)]      # whole hours: lead L is the nearest hour's plus L
        r0 = back(65 if s.past else 40).replace(minute=0, second=0, microsecond=0); r0 = r0.replace(hour=r0.hour // 3 * 3); n0 = back(72 if s.past else 40).replace(minute=0, second=0, microsecond=0)
        with cf.ThreadPoolExecutor(8) as ex:
            H = next((r for r in (r0 - dt.timedelta(hours=3 * k) for k in range(5)) if all(ex.map(lambda w: G.ok(hu(r, w) + '.idx'), W[:7]))), None); N = next((r for r in (min(n0, h - dt.timedelta(hours=1)) - dt.timedelta(hours=k) for k in range(8)) if all(ex.map(lambda w: G.ok(nu(r, w) + '.idx'), W[:7]))), None)
            if H is None or N is None: raise RuntimeError('no model run')
            J = [(n, L) for L in LEAD for n in ('PRATE:surface', 'CSNOW:surface', 'CRAIN:surface', 'TMP:2 m above ground')]; idx = dict(zip(W, ex.map(lambda w: G.http(hu(H, w) + '.idx').decode().splitlines(), W[:7])))
            B = dict(zip(J, ex.map(lambda j: G.message(G.http, hu(H, W[j[1]]), f':{j[0]}:{int((W[j[1]] - H).total_seconds() // 3600)} hour fcst', idx[W[j[1]]]), J))); w_ = lambda L: W[max(L, 1)]; C = dict(zip(LEAD, ex.map(lambda L: G.message(G.http, nu(N, w_(L)), rf':APCP:surface:{int((w_(L) - N).total_seconds() // 3600) - 1}-{int((w_(L) - N).total_seconds() // 3600)} hour acc fcst:prob >0.254'), LEAD)))
        s.X, s.sn, s.tc, s.rate = {}, {}, {}, {}
        for L in LEAD:
            z, a = native(B['PRATE:surface', L]); z = z * 3600; wet = np.float32(z > .02); n, an = native(C[L]); s.X[L] = {'hp': on(disk(wet, 8, a[2]), a), 'hr': on(disk(z, 8, a[2]), a), 'hw': on(disk(wet, 30, a[2]), a), 'nb': on(disk(n, 4, an[2]), an) / 100}
            c = {k: on(disk(native(B[k + ':surface', L])[0], 8, a[2]), a) for k in ('CSNOW', 'CRAIN')}; s.sn[L], s.tc[L] = c['CSNOW'], on(native(B['TMP:2 m above ground', L])[0], a) - 273.15; s.rate[L] = s.X[L]['hr']; s.X[L]['ra'] = c['CRAIN']
        def nbm_(b): z, a = native(b); return on(disk(z, 4, a[2]), a) / 100      # a chance of the NBM on our cells
        def snow_(url, a_, b_):                               # an hour's chance as the hourly forecast has it (pipeline/store.py): toward snow, that snow is falling. The fit of section 75 was made on the NBM's own, but with this one it is right more often (RESEARCH 92)
            import snowchance as SC; I = {f: G.http(url(f) + '.idx').decode().splitlines() for f in (a_, b_)}; get = lambda f, rx: native(G.message(G.http, url(f), rx, I[f])); w = rf'{a_}-{b_} hour acc fcst:'
            (p, at), *x = [get(b_, r) for r in (rf':APCP:surface:{w}prob >0.254', rf':ASNOW:surface:{w}prob >0.00254', rf':APCP:surface:{w}$', rf':ASNOW:surface:{w}$', *(rf':{v}:{b_} hour fcst:$' for v in ('TMP:2 m above ground', 'DPT:2 m above ground', 'TCDC:surface')))]
            psn, q, sn, t_, td, sky = (z for z, _ in x); r, z, n, i = (get(a_, rf':PTYPE:surface:{a_} hour fcst:prob >={v}')[0] for v in ('1 <2', '3 <4', '5 <7', '8 <9')); p = np.rint(p)
            with np.errstate(all='ignore'): T = r + z + n + i; v = SC.shown(p, np.where(t_ < SC.MAX_K, SC.hour(p, np.rint(psn), q, sn, t_, td, np.rint(sky)), np.nan), np.where(T > 0, np.rint(100 * n / T) / 100, np.nan))
            return on(disk(np.float32(v), 4, at[2]), at) / 100
        s.nbm_, s.snow_ = nbm_, snow_
        print(f'radar {t:%Y-%m-%d %H:%M}, HRRR-Alaska {H:%d %H}Z, NBM {N:%d %H}Z', flush=True)

    def airports(s):                                          # {id: [lon, lat, minutes since the report, falls, snow share or nan, ice]} of the last 75 minutes
        if hasattr(s, 'reports'): return s.reports            # a past time: given by the caller
        L = metars.text().splitlines(); o = {}; s.met, s.sites = {}, {}; f = lambda x: float(x) if x not in ('', None) else None      # no good copy: the run fails and the last map stays
        for r in csv.DictReader(L):
            try: la, lo, m = float(r['latitude']), float(r['longitude']), (s.t0 - dt.datetime.fromisoformat(r['observation_time'][:19])).total_seconds() / 60
            except ValueError: continue
            w0 = r['wx_string'] or ''; x = G.gauges.falling(w0)
            try: tc, dc, w, el = f(r['temp_c']), f(r['dewpoint_c']), f(r['wind_speed_kt']), f(r['elevation_m'])
            except ValueError: tc = dc = w = el = None      # the same reports give the temperature now (region.station_errors)
            if 50 < la < 73 and -180 < lo < -125 and -6 <= m <= 90 and tc is not None and -60 <= tc <= 45 and el is not None: s.sites[r['station_id']] = [lo, la, el, 'asos']; s.met[r['station_id']] = [G.gauges.minute(dt.datetime.fromisoformat(r['observation_time'][:19])), round(tc * 1.8 + 32, 1), None if dc is None or dc > tc + .6 else round(dc * 1.8 + 32, 1), w if w is not None and w <= 100 else None]
            if 50 < la < 73 and -180 < lo < -125 and -6 <= m <= 75 and (w0 or 'AO2' in r['raw_text'] or 'AUTO' not in r['raw_text']): o[r['station_id']] = [lo, la, max(m, 0), float(bool(RX.search(x))), .5 if SN.search(x) and RA.search(x) else 1. if SN.search(x) else 0. if RA.search(x) else np.nan, bool(FZ.search(x))]
        return o

    def near_(s, lon, lat):                                   # the airports around, as the test weighed them: what share report something, and what share of those snow
        R = np.array([v[:5] for v in s.air.values()], np.float32).reshape(-1, 5); o, sn = {}, None; c = np.cos(np.radians(lat))[:, None]; D = 111.2 * np.hypot(lat[:, None] - R[None, :, 1], (lon[:, None] - R[None, :, 0]) * c)
        for km in (40, 120, 300): K = np.exp(-.5 * (D / km) ** 2); o[f's{km}'] = (K @ R[:, 3] + .15) / (K.sum(1) + 1)
        q = np.isfinite(R[:, 4]); K = np.exp(-.5 * (D[:, q] / 150) ** 2); return o, K @ R[q, 4], K.sum(1)

    def own_(s):                                              # at an airport its own report counts too, both ways, by how often it is still so L hours on (tested at the airports; how far around, 15 km, is not)
        lo, la = s.glon, s.glat; W, Q, F = (np.zeros((s.gh, s.gw), np.float32) for _ in range(3)); g = np.zeros((s.gh, s.gw), np.float32)
        for x, y, m, wet, *_ in s.air.values():
            i, j = int(np.argmin(abs(la[:, 0] - y))), int(np.argmin(abs(lo[0] - x))); a = slice(max(i - 14, 0), i + 15), slice(max(j - 14, 0), j + 15); d = 111.2 * np.hypot(la[a] - y, (lo[a] - x) * np.cos(np.radians(y))); k = np.exp(-.5 * (d / 15) ** 2).astype(np.float32); g[a] = np.maximum(g[a], k); W[a] += k; Q[a] += k * wet
        q = Q / np.maximum(W, 1e-6); s.sure = g * q                # where an airport says that it falls now
        for L, (_, still, begun, w) in zip(LEAD, [[0, .97, .04, .95]] + M['own']): s.C6[L] = s.C6[L] + g * np.float32(w) * (q * still + (1 - q) * begun - s.C6[L])

    def box(s, a, km):                                        # the mean of the cells within km each way of ours; a: a picture of the radars' at V.W x V.H
        o = []; px = 40075 * s.grid.coords_zoom / V.WORLD / V.SC
        for la in BAND: n = max(1, round(km / (px * np.cos(np.radians(la))))); o.append(cv2.resize(cv2.blur(a, (2 * n + 1, 2 * n + 1)), (s.gw, s.gh), interpolation=cv2.INTER_AREA))
        y = np.interp(s.glat[:, 0], BAND, np.arange(5)); i = np.clip(y.astype(int), 0, 3); f = np.float32(y - i)[:, None]; r = np.arange(s.gh); return np.stack(o)[i, r] * (1 - f) + np.stack(o)[i + 1, r] * f

    def motion_(s):
        super().motion_(); s.MO = {-60: s.MO[-60]}; s.TT = list(range(-60, G.END + 1, V.DT)); m = next(iter(s.MO.values())); s.MO = {t: m * np.float32(1 - V.ss(t, 40, 90)) for t in s.TT}; s.air = s.airports(); s.estimate()

    def estimate(s):                                          # the chance at each lead, and snow and ice, on the chance's grid
        p = s.P[-1]; R = {'flag3': s.box(p, 3), 'flag10': s.box(p, 10), 'flag25': s.box(p, 25), 'qpe': s.qpe()}
        lo, la = s.glon.ravel(), s.glat.ravel(); q = [s.near_(lo[i:i + 40000], la[i:i + 40000]) for i in range(0, len(lo), 40000)]; R.update({k: np.concatenate([x[0][k] for x in q]).reshape(s.gh, s.gw) for k in q[0][0]}); ns, nw = (np.concatenate([x[j] for x in q]).reshape(s.gh, s.gw) for j in (1, 2))
        s.C6 = {L: chance(L, {n: np.nan_to_num({**R, **s.X[L]}[n]) for n in M['inputs']}) for L in LEAD}; s.own_(); k = M['kind']
        s.sn = {L: 1 / (1 + np.exp(-(k['sn'] * s.sn[L] + k['ra'] * s.X[L]['ra'] + k['t'] * np.clip(s.tc[L], -8, 8) + k['ns'] * (ns - nw / 2) / (nw + .5) * 2 + k['c']))).astype(np.float32) for L in LEAD}
        s.C = [s.at_(s.C6, m + 30) for m in s.hours_()]; s.later_(G.LATER['ak'], s.nbm_, s.snow_)      # the hours' chance: what the map shows in the middle of each

    def hours_file(s, path, base):                            # as Hawaii's, and after the chances the share of snow in each hour (percent), so the hours name what the map draws
        o = super().hours_file(path, base); S = [np.clip((s.at_(s.sn, m + 30) - .35) / .3, 0, 1) for m in s.hours_(len(s.C))]
        np.rint(100 * np.stack(s.C + S, -1)).clip(0, 100).astype(np.uint8).tofile(path); o['hours'].update(width=s.gw, height=s.gh, n=len(s.C), snow=True); return o      # on the chance's own grid

    def extra(s, p, f):                                       # a radar product near the moment, on our cells; zeros where there is none
        try:
            K = [(k, dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S')) for d in {s.t0.date(), (s.t0 - dt.timedelta(hours=2)).date()} for k in re.findall(r'<Key>([^<]+)</Key>', G.http(f'{G.MRMS}?list-type=2&max-keys=1000&prefix=ALASKA/{p}/{d:%Y%m%d}/').decode())]; K = [x for x in K if x[1] <= s.t0]
            b = G.http(G.MRMS + max(K, key=lambda x: x[1])[0]); v = s.grid.mrms(b, False)[0]; return f(np.maximum(v, 0).astype(np.float32))
        except Exception as e: print(f'{p}: none ({type(e).__name__})'); return np.zeros((s.gh, s.gw), np.float32)
    def qpe(s): return s.extra('MultiSensor_QPE_01H_Pass1_00.00', lambda v: cv2.resize(cv2.dilate(v, np.ones((5, 5), np.uint8)), (s.gw, s.gh), interpolation=cv2.INTER_AREA))

    def at_(s, D, t):                                         # a lead's fields at minute t, between the two nearest
        x = (t - s.base) / 60; i = int(np.clip(np.searchsorted(LEAD, x, side='right') - 1, 0, len(LEAD) - 2)); f = float(np.clip((x - LEAD[i]) / (LEAD[i + 1] - LEAD[i]), 0, 1)); return D[LEAD[i]] * (1 - f) + D[LEAD[i + 1]] * f
    def now_(s, t):                                           # the chance at minute t: the model's to the middle of our fifth hour, then the hours', as the page has them
        if t <= s.CT[4]: return s.at_(s.C6, t)
        i = int(np.clip(np.searchsorted(s.CT, t, side='right') - 1, 4, len(s.C) - 2)); f = float(np.clip((t - s.CT[i]) / 60, 0, 1)); return (1 - f) * s.C[i] + f * s.C[i + 1]
    def big(s, a): return cv2.resize(a, (V.W, V.H), interpolation=cv2.INTER_CUBIC)

    def fill(s, t):                                           # the chance as the map draws it: faint at 10%, full at 50%; until half an hour from now never as solid as what is seen, and a little more where an airport says that it falls: enough to read as falling (radarfield.even), no more, for 5 to 15 km from such an airport another says so only two times in three (RESEARCH 67)
        if not hasattr(s, 'C6'): return np.float32(0)
        k = float(V.ss(t, 0, 30)); c = .45 + .1 * np.clip(s.big(s.sure) * 1.6, 0, 1); return np.clip((s.big(s.now_(t)) - .1) / .4, 0, 1) * np.float32(k + (1 - k) * c)
    def reported(s, t, ice=False):                            # what the airports report, strongest at each and gone by 40 km, fading as such weather does; ice: freezing rain or sleet alone
        o = np.zeros((V.H, V.W), np.float32); w, n, e, b = s.grid.coords; my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2))
        for lo, la, m, wet, _, fz in s.air.values():
            if not wet or ice and not fz or t < -m or t + m > LAST[-1][0]: continue
            x, y = (lo - w) / (e - w) * V.W, (my(n) - my(la)) / (my(n) - my(b)) * V.H; r = 40 * V.SC / (40075 / V.WORLD * 2 * np.cos(np.radians(la))); a, c = max(int(y - r), 0), max(int(x - r), 0); yy, xx = np.mgrid[a:min(int(y + r) + 2, V.H), c:min(int(x + r) + 2, V.W)]
            if yy.size: v = np.float32(np.interp(t + m, *zip(*LAST))) * np.float32(1 - V.ss(np.hypot(xx - x, yy - y) / r * 40, 3, 40)); q = o[a:a + yy.shape[0], c:c + yy.shape[1]]; np.maximum(q, v, out=q)
        return o

    def edge(s):                                              # 1 inside, falling to 0 at the piece's own edges, and where the lower 48's picture begins (130 W, 55 N), so nothing ends in a line or is drawn twice
        if not hasattr(s, '_e'):
            f = lambda a, n: np.interp((np.arange(n) + .5) * len(a) / n - .5, np.arange(len(a)), a); lo, la = f(s.grid.lon, V.W)[None], f(s.grid.lat, V.H)[:, None]; w, n, e, b = s.grid.coords; g = lambda v, a, z: np.float32(V.ss(v, a, z))
            s._e = g(lo, w, w + 3) * (1 - g(lo, e - 2.5, e)) * g(la, b, b + 1) * (1 - g(la, n - .5, n)) * (1 - g(lo, -130.9, -130.0) * (1 - g(la, 55.0, 55.5)))
        return s._e
    def solid(s, t):
        r = V.ss(s.near(s.P, s.ST, t, V.SC) if t <= 0 else cv2.remap(s.P[-1], *s.back(min(t, 120), V.SC), cv2.INTER_LINEAR), .05, .3); return np.float32(np.maximum(r * float(1 - V.ss(t, 30, 90)), s.fill(t)) * s.edge())

    def picture(s, t):
        so = s.solid(t); kf = float(V.ss(t, 30, 90)); big = lambda a: cv2.resize(a, (V.W1, V.H1), interpolation=cv2.INTER_CUBIC); z = s.near(s.S, s.ST, t, 1) if t <= 0 else cv2.remap(s.S[-1], *s.back(min(t, 120), 1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=10)
        sn = np.clip((s.at_(s.sn, t) - .35) / .3, 0, 1); r = np.maximum(s.at_(s.rate, t), .05); e = np.where(sn > .5, 10 * np.log10(75 * r ** 2), 10 * np.log10(200 * r ** 1.6)); e = np.clip(e, 14, 45).astype(np.float32); e = big(cv2.GaussianBlur(e, (0, 0), 2))      # how strong where the radars see nothing: the HRRR's rate
        z = np.where(z > 12, (1 - kf) * z + kf * e, e); z = np.where(big(so) > .02, z, 10).astype(np.float32); return V.Picture(z, so, s.big(np.float32(sn)), s.reported(t, True), s.hail(t))      # ice only where an airport reports it: the HRRR's was wrong far more often than right (RESEARCH 67)
