"""One picture of Hawaii from its four radars (the Weather Service's products of each: the rain rate, DPR, and the echo, N0B), on the map's own measure at about 1 km.

    python research/hawaii/picture.py 2026-12-24T00:12 OUT.png        beside NOAA's combined radar for the same time, with the airports' reports

Where it rains: the rain rate, which the Weather Service has cleaned (rain told from sea, birds and insects by the dual-polarization radar) and takes from the lowest beam that is not blocked by a mountain. How strong it is drawn: the echo there, or
the reflectivity that rate stands for in tropical rain (Z = 250 R^1.2) where the lowest beam is blocked. Where two radars see a place, the one whose beam is lower there counts, easing from one to the other."""
import sys, datetime as dt, concurrent.futures as cf, multiprocessing as mp, numpy as np
from own import R; import official as O
W, E_, S, N = -162., -153.5, 18., 23.; ALT = {'PHMO': .415, 'PHKM': 1.162, 'PHKI': .055, 'PHWA': .421}      # radar heights, km
my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2)); w = int(6371 / 70 * (E_ - W)); h = int(round(w * (my(N) - my(S)) / np.radians(E_ - W)))      # as fine as the lower 48's picture
lon = W + (np.arange(w) + .5) / w * (E_ - W); lat = np.degrees(2 * np.arctan(np.exp(my(N) - (np.arange(h) + .5) / h * (my(N) - my(S)))) - np.pi / 2); LO, LA = np.meshgrid(lon, lat)


def polar(r):                                                 # azimuth (degrees) and range (km) of every cell from a radar, and the height of its lowest beam (0.5 degrees, bent by the air) over the sea
    y, x = (LA - R[r][0]) * 111.2, (LO - R[r][1]) * 111.2 * np.cos(np.radians((LA + R[r][0]) / 2)); d = np.hypot(x, y); return np.degrees(np.arctan2(x, y)) % 360, d, ALT[r] + d * np.sin(np.radians(.5)) + d ** 2 / (2 * 8495)


def on(q, r):
    az, rg, v = q; a, d, _ = polar(r); o = np.argsort(az); i = np.searchsorted(az[o], a.ravel()) % len(az); j = o[i]; k = o[i - 1]; e = lambda n: np.abs((az[n] - a.ravel() + 180) % 360 - 180); n = np.where(e(j) < e(k), j, k).reshape(a.shape); g = np.rint((d - rg[0]) / (rg[1] - rg[0])).astype(int); return np.where(g < v.shape[1], v[n, g.clip(0, v.shape[1] - 1)], np.nan), g < v.shape[1]


def load(a):
    r, p, t = a; K = {}
    for d in {(t - dt.timedelta(minutes=8)).date(), t.date()}: K.update(O.keys(r, p, dt.datetime.combine(d, dt.time())))
    K = {u: k for u, k in K.items() if dt.timedelta(minutes=-1) <= t - u <= dt.timedelta(minutes=8)}; return (r, p, O.read(K[max(K)]), max(K)) if K else (r, p, None, None)


def combine(t, get=None):
    """-> dBZ (nan where dry), rain rate (mm/h), seen by a radar, {radar: time}"""
    with cf.ProcessPoolExecutor(4, mp.get_context('fork')) as ex: L = list(ex.map(load, [(r, p, t) for r in R for p in ('DPR', 'N0B')]))
    Q = {(r, p): q for r, p, q, _ in L if q is not None}; num = np.zeros((h, w)); den = num.copy(); rate = num.copy()
    for r in R:
        if (r, 'DPR') not in Q: continue
        R_, c = on(Q[r, 'DPR'], r); R_ = np.nan_to_num(R_); z = np.where(R_ > 0, 10 * np.log10(250 * np.maximum(R_, .01) ** 1.2), 0.)
        if (r, 'N0B') in Q: b, _ = on(Q[r, 'N0B'], r); z = np.where((R_ > 0) & (b >= z), b, z)
        q = c * np.exp(-(polar(r)[2] / 1.5) ** 2); num += q * z; den += q; rate += q * R_
    k = den > 1e-6; z = np.where(k, num / np.maximum(den, 1e-9), 0); return np.where(z >= 8, z, np.nan), np.where(k, rate / np.maximum(den, 1e-9), 0), k, {r: u for r, p, _, u in L if p == 'DPR'}


if __name__ == '__main__':
    import csv, io, json, re, gzip; from first import s3, MR; from sees import iem, IEM; t = dt.datetime.fromisoformat(sys.argv[1]); z, rate, k, T = combine(t); print({r: str(u)[11:16] for r, u in T.items()}, f'seen {100 * k.mean():.0f}%, drawn {100 * np.isfinite(z).mean():.1f}%, strongest {np.nanmax(z):.0f} dBZ')
    import pygrib, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt; from matplotlib.colors import ListedColormap, BoundaryNorm; g = None
    for d in range(4):
        u = t + dt.timedelta(minutes=d); K = re.findall(r'<Key>([^<]+)</Key>', s3(f'{MR}?list-type=2&max-keys=2&prefix=HAWAII/MergedReflectivityQCComposite_00.50/{u:%Y%m%d}/MRMS_MergedReflectivityQCComposite_00.50_{u:%Y%m%d-%H%M}').decode())
        if K: g = np.asarray(pygrib.fromstring(gzip.decompress(s3(MR + K[0]))).values, np.float32); break
    st = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(iem(f'{IEM}/geojson/network/HI_ASOS.geojson'))['features'] if f['properties']['sid'] != 'PMDY'}; a, b = t - dt.timedelta(hours=1), t + dt.timedelta(days=1); B = {}
    for x in csv.DictReader(io.StringIO(iem(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in st)}&data=wxcodes&year1={a.year}&month1={a.month}&day1={a.day}&year2={b.year}&month2={b.month}&day2={b.day}&tz=UTC&format=onlycomma&report_type=3&report_type=4&missing=empty"))):
        q = abs((dt.datetime.fromisoformat(x['valid']) - t).total_seconds())
        if q <= 1500 and q < B.get(x['station'], (9e9,))[0]: B[x['station']] = q, bool(re.search('RA|DZ', x['wxcodes'] or ''))
    G = json.loads(s3('https://raw.githubusercontent.com/PublicaMundi/MappingAPI/master/data/geojson/us-states.json')); hi = next(f for f in G['features'] if f['properties']['name'] == 'Hawaii')['geometry']['coordinates']
    C = ListedColormap(['#3f9f52', '#36a852', '#2fb457', '#33c566', '#f2dc3c', '#f7ae2c', '#f2732a', '#e2382a', '#c41d25']); nm = BoundaryNorm(np.arange(8, 54, 5), 9); f, A = plt.subplots(1, 2, figsize=(15, 5), facecolor='#0d1318')
    for ax, v, e, n in ((A[0], np.where(g >= 8, g, np.nan), (-164, -151, 15, 26), "NOAA's combined radar"), (A[1], None, None, 'From the four radars')):
        ax.set_facecolor('#1a2a3d'); [ax.fill(*np.array(p[0]).T, fc='#20262b', ec='#8793a0', lw=.7) for p in hi]
        ax.imshow(v, extent=e, cmap=C, norm=nm, interpolation='nearest', zorder=3) if v is not None else ax.pcolormesh(np.append(lon - (lon[1] - lon[0]) / 2, lon[-1]), np.append(lat, lat[-1] * 2 - lat[-2]), z, cmap=C, norm=nm, zorder=3)
        for s, (lo, la) in st.items():
            if s in B: ax.plot(lo, la, 'o', ms=8, mfc='#4aa3ff' if B[s][1] else 'none', mec='w', mew=1.4, zorder=5)
        ax.set_xlim(-160.8, -154.3); ax.set_ylim(18.6, 22.6); ax.set_title(n, color='w', fontsize=14); ax.set_xticks([]); ax.set_yticks([]); ax.set_aspect(1.07)
    f.text(.5, .03, f'{t:%B %d, %H:%M} UTC. Airports: filled blue = reporting rain, hollow = not', color='#b9c4cf', ha='center', fontsize=12); f.savefig(sys.argv[2], dpi=110, facecolor=f.get_facecolor(), bbox_inches='tight')
