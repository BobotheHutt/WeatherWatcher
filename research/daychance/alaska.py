"""Alaska's hours after ours, as later.py: our map made again at past moments with what the airports had reported then, and the NBM's chances of the run the site had.

    python research/daychance/alaska.py obs DIR | get DIR PART/OF | table DIR        then later.py (WW_AREA=puertorico, which only its own tables read): dev DIR fit | test DIR fit test WAY
Fixed before any score: to fit on, the 4th and 18th of every month of 2025 and 2026; the test, once, the 11th and 26th; four moments a day that go round the clock with the month. (alaska.json was fitted on the 8th and 22nd and tested on the 1st and 15th.) Truth: rain or snow falling in the report nearest the middle of the hour (35 minutes), at the airports of the live
file that ever report any, blowing snow and showers in the vicinity left out: what our chance there means. A place has its own reports of before, as on the site."""
import sys, os, io, csv, json, glob, bisect, datetime as dt, numpy as np, collections, time; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline'))
import region as G, radarfield as F, radarmap as V, alaska, hail, cv2; H = dt.timedelta(hours=1); IEM = 'https://mesonet.agron.iastate.edu'
hours = lambda days: [dt.datetime(y, m, q, (6 * k + m + q) % 24, (7 * m + k) % 60) for y in (2025, 2026) for m in range(1, 13) for q in days for k in range(4)]; SETS = {'fit': hours((4, 18)), 'test': [t for t in hours((11, 26)) if t < dt.datetime(2026, 12, 24)]}
WINS = [(h, h + 1) for h in range(3, 24)] + [(h, h + 1) for h in range(24, 36, 2)] + [(h, h + 6) for h in range(0, 42, 6)] + [(h, h + 12) for h in range(0, 36, 6)]
run_at = lambda t: (lambda r: r.replace(hour=r.hour // 6 * 6, minute=0, second=0, microsecond=0))(t - dt.timedelta(hours=3, minutes=20))


def reports(d):
    R = collections.defaultdict(lambda: ([], []))
    for f in sorted(glob.glob(d + '/wx_*.csv')):
        for q in csv.reader(open(f)):
            if len(q) == 3 and q[1][:2] == '20': a = R[q[0]]; a[0].append(dt.datetime.strptime(q[1], '%Y-%m-%d %H:%M').timestamp() / 60); a[1].append(G.gauges.falling(q[2]))
    return {i: v for i, v in R.items() if len(v[0]) > 2000 and np.mean([bool(alaska.RX.search(x)) for x in v[1]]) > .01}


def get(d, k, n):
    import pygrib, pyproj
    S = json.load(open(d + '/sites.json')); R = reports(d); ids = sorted(i for i in S if i in R); P = np.array([S[i] for i in ids]); F.use(*G.AREAS['alaska']['size']); cv2.setNumThreads(1); os.makedirs(d + '/case', exist_ok=True)
    def none(*a, **k): raise RuntimeError('not needed')
    hail.Hail = none; my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2)); SN, RA, FZ, RX = alaska.SN, alaska.RA, alaska.FZ, alaska.RX
    def airports(s):                                          # what had been sent 5 minutes before
        o = {}; m0 = s.t0.timestamp() / 60
        for i, (lo, la) in zip(ids, P):
            T, x = R[i]; j = bisect.bisect_right(T, m0 - 5) - 1
            if j >= 0 and m0 - T[j] <= 75: x = x[j]; o[i] = [lo, la, m0 - T[j], float(bool(RX.search(x))), .5 if SN.search(x) and RA.search(x) else 1. if SN.search(x) else 0. if RA.search(x) else np.nan, bool(FZ.search(x))]
        return o
    alaska.Alaska.airports = airports
    for t in sorted(SETS['fit'] + SETS['test'])[k::n]:
        f = f'{d}/case/{t:%Y%m%d%H%M}.npz'
        if os.path.exists(f): continue
        try:
            s = alaska.Alaska(G.AREAS['alaska'], t); w, nn, e, b = s.grid.coords; x, y = ((P[:, 0] - w) / (e - w) * s.gw).astype(int), ((my(nn) - my(P[:, 1])) / (my(nn) - my(b)) * s.gh).astype(int); o = {'C': np.stack([c[y, x] for c in s.C])}; run = run_at(t); q = None
            for h in sorted({b_ for _, b_ in WINS}):
                u = f'{G.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{h:03d}.ak.grib2'; I = G.http(u + '.idx').decode().splitlines()
                for a_, b_ in WINS:
                    if b_ != h: continue
                    try: m = pygrib.fromstring(G.message(G.http, u, rf':APCP:surface:{a_}-{b_} hour acc fcst:prob >0.254', I))
                    except StopIteration: continue
                    z = np.asarray(np.ma.filled(m.values, np.nan), np.float32)
                    if q is None: p = pyproj.Proj(m.projparams); la, lo = m.latlons(); (x0, y0), (x1, y1), (px, py) = p(lo[0, 0], la[0, 0]), p(lo[-1, -1], la[-1, -1]), p(P[:, 0], P[:, 1]); q = np.rint((py - y0) / (y1 - y0) * (z.shape[0] - 1)).astype(int), np.rint((px - x0) / (x1 - x0) * (z.shape[1] - 1)).astype(int)
                    o[f'n{a_}_{b_}'] = z[q] / 100
            np.savez(f + '.t.npz', ids=ids, t0=s.t0.isoformat(), **o); os.replace(f + '.t.npz', f)
        except Exception as x: print(t, type(x).__name__, str(x)[:100], flush=True)


def far(d, k, n):                                             # the NBM's chances of 6 and 12 hours from hour 36 to 174 of the same runs
    import pygrib, pyproj; os.makedirs(d + '/far', exist_ok=True); S = json.load(open(d + '/sites.json')); q = None
    for f in sorted(glob.glob(d + '/case/2*.npz'))[k::n]:
        o = f.replace('/case/', '/far/')
        if os.path.exists(o): continue
        ids = list(np.load(f)['ids']); P = np.array([S[i] for i in ids]); run = run_at(dt.datetime.strptime(os.path.basename(f)[:12], '%Y%m%d%H%M')); R = {}
        try:
            for h in range(42, 175, 6):
                u = f'{G.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{h:03d}.ak.grib2'; I = G.http(u + '.idx').decode().splitlines()
                for l in (6, 12):
                    try: m = pygrib.fromstring(G.message(G.http, u, rf':APCP:surface:{h - l}-{h} hour acc fcst:prob >0.254', I))
                    except StopIteration: continue
                    z = np.asarray(np.ma.filled(m.values, np.nan), np.float32)
                    if q is None: p = pyproj.Proj(m.projparams); la, lo = m.latlons(); (x0, y0), (x1, y1), (px, py) = p(lo[0, 0], la[0, 0]), p(lo[-1, -1], la[-1, -1]), p(P[:, 0], P[:, 1]); q = np.rint((py - y0) / (y1 - y0) * (z.shape[0] - 1)).astype(int), np.rint((px - x0) / (x1 - x0) * (z.shape[1] - 1)).astype(int)
                    R[f'n{h - l}_{h}'] = z[q] / 100
            np.savez(o + '.t.npz', **R); os.replace(o + '.t.npz', o)
        except Exception as x: print(run, type(x).__name__, str(x)[:100], flush=True)


def table(d, part):                                           # later.py's rows
    lg = lambda p: np.log(np.clip(p, .005, .995) / (1 - np.clip(p, .005, .995))); R = reports(d); W = {i: (T, [bool(alaska.RX.search(x)) for x in v]) for i, (T, v) in R.items()}; out = []
    for t in SETS[part]:
        f = f'{d}/case/{t:%Y%m%d%H%M}.npz'
        if not os.path.exists(f): continue
        z = dict(np.load(f)); t0 = dt.datetime.fromisoformat(str(z['t0'])); h0 = t0.replace(minute=0, second=0, microsecond=0); run = run_at(t); W6 = [a for a in range(0, 42, 6) if f'n{a}_{a + 6}' in z]; Z6 = np.stack([lg(z[f'n{a}_{a + 6}']) for a in W6]); n5 = z.get(f'n{int((h0 + 5 * H - run) / H)}_{int((h0 + 5 * H - run) / H) + 1}')
        if n5 is None: continue
        for L in range(1, 34):
            f0 = int((h0 + L * H - run) / H); n = z.get(f'n{f0}_{f0 + 1}')
            if n is None: continue
            m = (h0 + (L + .5) * H).timestamp() / 60
            for c, i in enumerate(z['ids']):
                T, v = W[i]; j = bisect.bisect_left(T, m); j = min((q for q in (j - 1, j) if 0 <= q < len(T)), key=lambda q: abs(T[q] - m))
                if abs(T[j] - m) <= 35 and np.isfinite(n[c]): out.append([int(f'{t:%Y%m%d}'), c, t.hour, L, v[j], n[c], z['C'][4][c], n5[c], z['C'][L - 1][c] if L <= 5 else np.nan, (h0.hour + L - 9) % 24, np.interp(f0 + .5, [a + 3 for a in W6], Z6[:, c])])
    np.save(f'{d}/later_{part}.npy', np.array(out, float)); print(part, len(out), len({r[0] for r in out}), 'days')


if __name__ == '__main__':
    what, d = sys.argv[1:3]
    if what == 'obs':
        A = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(G.http(IEM + '/geojson/network/AK_ASOS.geojson'))['features']}; live = set(json.load(open(d + '/live.json'))); A = {i: v for i, v in A.items() if i in live and 51 < v[1] < 71.8 and -175.5 < v[0] < -126.5}; json.dump(A, open(d + '/sites.json', 'w')); L = sorted(A); print(len(L), 'airports', flush=True)
        for y in (2025, 2026):
            for k in range(0, len(L), 40):
                f = f'{d}/wx_{y}_{k}.csv'
                if os.path.exists(f): continue
                b = G.http(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in L[k:k + 40])}&data=wxcodes&year1={y}&month1=1&day1=1&year2={y + 1}&month2=1&day2=1&tz=Etc/UTC&format=onlycomma&missing=empty&report_type=3&report_type=4"); open(f, 'wb').write(b); print(y, k, len(b), flush=True); time.sleep(2)
    elif what == 'get': get(d, *map(int, sys.argv[3].split('/')))
    elif what == 'far': far(d, *map(int, sys.argv[3].split('/')))
    elif what == 'table': [table(d, q) for q in SETS]
