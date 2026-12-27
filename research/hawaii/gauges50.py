"""Section 61's test again on 50 days not used before (the 3rd and 26th of each month, 2024-11-26 to 2026-12-03; fixed, with the rules below, before any score was seen), at the airports and at Hawaii's other rain gauges (IEM HI_DCP).
The weights are those of results/hawaii_hours.json as they were; one pass.

    python research/hawaii/gauges50.py get DIR GAUGES PART/OF [SET] | lag DIR GAUGES | score DIR GAUGES         DIR as accuracy.py (gauges.json: the airports); GAUGES: dcp.json (sites), p_YYYYMM.csv (IEM hourlyprecip)

A gauge's reports, by rules that look at neither the radar nor a forecast: a day counts with 20 hours or more; no hour over 5 in; a month counts unless the gauge measured nothing in it while the middle one of its 5 nearest had 20 hours of rain or more, or it
rained in over half of its hours. `lag`: which hour a report's time stands for, by the radars' hourly rain on development days."""
import csv, collections, math; from hours import *
DAYS = [x for x in (dt.date(y, m, q) for y in (2024, 2025, 2026) for m in range(1, 13) for q in (3, 26)) if dt.date(2024, 11, 26) <= x <= dt.date(2026, 12, 3)]
CASES = [dt.datetime(x.year, x.month, x.day, h, (x.month * 7 + h) % 60) for x in DAYS for h in (2, 8, 14, 20)]; SETS = {'fifty': CASES, **{n: [dt.datetime(y, m, q, h, (m * 7 + h) % 60) for y in Y for m in range(1, 13) for q in Q for h in (2, 8, 14, 20)] for n, Y, Q in (('devg', (2026,), (8, 22)), ('last', (2025, 2026), (11, 19)), ('final', (2025, 2026), (6, 17)), ('temps', (2025, 2026), (13, 28)), ('ship', (2025, 2026), (1, 24)), ('later', (2025, 2026), (4, 20)))}}; my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2))
BOX, NET = {'hawaii': ((-160.6, -154.5, 18.5, 22.6), ('HI_ASOS',)), 'puertorico': ((-68.1, -64.2, 17.4, 18.7), ('PR_ASOS', 'VI_ASOS'))}[os.environ.get('WW_AREA', 'hawaii')]; inside = lambda p: BOX[0] < p[0] < BOX[1] and BOX[2] < p[1] < BOX[3]
def dcp(g): return {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.load(open(g + '/dcp.json'))['features'] if inside(f['geometry']['coordinates'])}
def sites(d, g): a = json.load(open(d + '/gauges.json'))['st']; s = {k: v for k, v in a.items() if v[0] > A['west']}; return s, {k: v for k, v in dcp(g).items() if k not in s}


def get(d, g, k, n, part='fifty'):
    a, b = sites(d, g); P = {**a, **b}; ids = sorted(P); os.makedirs(f'{d}/{part}', exist_ok=True)
    for t in SETS[part][k::n]:
        o = f'{d}/{part}/{t:%Y%m%d%H%M}.npz'
        if os.path.exists(o): continue
        try:
            R = G.Area(A, t); w, nn, e, s = R.grid.coords; x = np.array([(P[i][0] - w) / (e - w) * V.W for i in ids]).astype(int); y = np.array([(my(nn) - my(P[i][1])) / (my(nn) - my(s)) * V.H for i in ids]).astype(int); T = np.arange(0, 361, 10)
            np.savez(o + '.t.npz', ids=ids, t0=R.t0.isoformat(), T=T, P=np.stack([R.chance(max(int(q), 1))[y, x] for q in T]), NT=R.NT, N=np.stack([q[y, x] for q in R.NP]), GT=R.GT, GR=np.stack([q[y, x] for q in R.GR]), seen=R.seen[y, x]); os.replace(o + '.t.npz', o)
        except Exception as e: print(t, type(e).__name__, str(e)[:90], flush=True)


def reports(g, months=None):                                 # {station: {'YYYY-mm-dd HH': in}}
    o = collections.defaultdict(dict)
    for f in sorted(glob.glob(g + '/p_2*.csv')):
        if months and os.path.basename(f)[2:8] not in months: continue
        for r in csv.reader(open(f)):
            if len(r) == 4 and r[3] not in ('', 'None', 'precip_in'): o[r[0]][r[2][:13]] = float(r[3])
    return o


def lag(d, g):
    a, b = sites(d, g); J = json.load(open(d + '/gauges.json'))['p']; days = [dt.date(2025, m, q) for m in (1, 2, 3, 4, 11, 12) for q in (8, 22)]; O = reports(g, {f'{x:%Y%m}' for x in days}); gr = G.Grid(A); w, nn, e, s = gr.coords
    H = [dt.datetime(x.year, x.month, x.day, h) for x in days for h in range(1, 23)]
    def q(t): K = G.re.findall(r'<Key>([^<]+)</Key>', G.http(f'{G.MRMS}?list-type=2&max-keys=1&prefix={A["mrms"]}/RadarOnly_QPE_01H_00.00/{t:%Y%m%d}/MRMS_RadarOnly_QPE_01H_00.00_{t:%Y%m%d-%H}00').decode()); _, v, on = gr.mrms(G.http(G.MRMS + K[0]), False); return np.maximum(on(cv2.blur(np.maximum(v, 0).astype(np.float32), (5, 5))), 0) / 25.4
    import concurrent.futures as cf
    with cf.ThreadPoolExecutor(4) as ex: Q = list(ex.map(lambda t: (lambda z: {i: z[int((my(nn) - my(p[1])) / (my(nn) - my(s)) * z.shape[0]), int((p[0] - w) / (e - w) * z.shape[1])] for i, p in {**a, **b}.items()})(q(t)), H))
    for nm, S, R in (('airports', a, J), ('gauges', b, O)):
        for k in (-2, -1, 0, 1, 2):
            X = [(z[i] >= .01, float(v) >= .01) for t, z in zip(H, Q) for i in S for v in [R.get(i, {}).get(f'{t + dt.timedelta(hours=k):%Y-%m-%d %H}')] if v not in (None, '', 'M', 'None')]; X = np.array(X); print(f'{nm:9s} report stamped {k:+d} h from the end of the radar hour: {len(X)} hours, both wet over either {(X[:, 0] & X[:, 1]).sum() / (X[:, 0] | X[:, 1]).sum():.3f}')


def checked(d, g):
    """the gauges' reports that count, by the rules above -> {station: {hour: in}}"""
    a, b = sites(d, g); O = reports(g); ids = sorted(i for i in b if i in O); X = {i: [math.cos(math.radians((BOX[2] + BOX[3]) / 2)) * b[i][0] * 111.2, b[i][1] * 111.2] for i in ids}; wet, num = collections.Counter(), collections.Counter(); bad = 0
    for i in ids:
        n = collections.Counter(h[:10] for h in O[i]); k = {h: v for h, v in O[i].items() if n[h[:10]] >= 20 and 0 <= v <= 5}; bad += len(O[i]) - len(k); O[i] = k
        for h, v in k.items(): num[i, h[:7]] += 1; wet[i, h[:7]] += v >= .01
    out, dry, often = {}, 0, 0; near = {i: sorted((j for j in ids if j != i), key=lambda j: math.dist(X[i], X[j]))[:5] for i in ids}
    for i in ids:
        drop = set()
        for (q, m), n in num.items():
            if q != i: continue
            if wet[i, m] > n / 2: drop.add(m); often += 1
            elif not wet[i, m] and np.median([wet[j, m] for j in near[i]]) >= 20: drop.add(m); dry += 1
        out[i] = {h: v for h, v in O[i].items() if h[:7] not in drop}
    print(f'gauges {len(out)}; reports left out for short days or impossible hours {bad}; gauge-months of {len(num)} left out: dry beside wet ones {dry}, raining over half the time {often}'); return out


def score(d, g):
    a, b = sites(d, g); J = json.load(open(d + '/gauges.json'))['p']; O = checked(d, g); W = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'results', 'hawaii_hours.json'))); out = []; L = sorted(glob.glob(d + '/fifty/2*.npz')); num = {i: k for k, i in enumerate(sorted({**a, **b}))}; print(len(L), 'of', len(CASES), 'moments,', len({os.path.basename(f)[:8] for f in L}), 'days')
    for f in L:
        z = np.load(f); t0 = dt.datetime.fromisoformat(str(z['t0'])); h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1); T, PP, NN, NT, seen_, ids = z['T'], z['P'], z['N'], z['NT'], z['seen'], z['ids']
        for k in range(5):
            h = h1 + dt.timedelta(hours=k); m = (h - t0).total_seconds() / 60; q = (T >= m - 5) & (T <= m + 65); N = NN[int(np.argmin(abs(NT - m - 30)))]; pm, px = PP[q].mean(0), PP[q].max(0)
            for i, s in enumerate(ids):
                v = (J if s in a else O).get(s, {}).get(f'{h:%Y-%m-%d %H}')
                if v in (None, '', 'M', 'None') or not seen_[i] > .999: continue
                out.append((int(os.path.basename(f)[:8]), k, float(v) >= .01, pm[i], px[i], N[i], num[s], s in a))
    T = np.array(out, float); np.save(d + '/fifty.npy', T)
    for tag, K in (('THE TEST: airports and gauges', T[:, 7] >= 0), ('airports alone', T[:, 7] == 1), ('gauges alone', T[:, 7] == 0)):
        t = T[K]; print(); say(t, {'NBM (now)': t[:, 5], **{n: use(t, n, W[n]) for n in X_}}, f'{tag}, {len(np.unique(t[:, 6]))} places,')
        for n, p in (('NBM (now)', t[:, 5]), *((n, use(t, n, W[n])) for n in X_)): e = t[:, 4] < .1; print(f'  {n:10s} map empty in {100 * e.mean():.0f}% of the hours, words 30% or more in {100 * (p[e] >= .3).mean():.2f}% of those; it rained in {100 * t[e, 2].mean():.1f}% of them')


if __name__ == '__main__':
    F.use(*A['size']); cv2.setNumThreads(1); what, d = sys.argv[1:3]
    if what == 'get': get(d, sys.argv[3], *map(int, sys.argv[4].split('/')), *sys.argv[5:6])
    elif what == 'lag': lag(d, sys.argv[3])
    elif what == 'score': score(d, sys.argv[3])
    if what == 'seen':                                        # does the radar see the rain the gauges measure? the 14 rainiest of the 50 days, every second hour: NOAA's radar rain of the hour, 0.01 in within about 2 km. (After the score; it changes nothing in it)
        import concurrent.futures as cf
        g = sys.argv[3]; a, b = sites(d, g); O = checked(d, g); gr = G.Grid(A); w, nn, e, s = gr.coords; T = np.load(d + '/fifty.npy'); q = np.unique(T[:, 0]); D = [x for x in q if T[T[:, 0] == x, 2].mean() > .12]
        def one(t):
            K = G.re.findall(r'<Key>([^<]+)</Key>', G.http(f'{G.MRMS}?list-type=2&max-keys=1&prefix={A["mrms"]}/RadarOnly_QPE_01H_00.00/{t + dt.timedelta(hours=1):%Y%m%d}/MRMS_RadarOnly_QPE_01H_00.00_{t + dt.timedelta(hours=1):%Y%m%d-%H}00').decode())
            if not K: return []
            _, v, on = gr.mrms(G.http(G.MRMS + K[0]), False); z = on(cv2.dilate(np.maximum(v, 0).astype(np.float32), np.ones((9, 9), np.uint8))) / 25.4
            return [(O[i][h], z[int((my(nn) - my(p[1])) / (my(nn) - my(s)) * z.shape[0]), int((p[0] - w) / (e - w) * z.shape[1])]) for i, p in b.items() for h in [f'{t:%Y-%m-%d %H}'] if h in O.get(i, {})]
        with cf.ThreadPoolExecutor(4) as ex: X = np.array(sum(ex.map(one, [dt.datetime.strptime(str(int(x)), '%Y%m%d') + dt.timedelta(hours=h) for x in D for h in range(0, 23, 2)]), []))
        print(len(D), 'days,', len(X), 'gauge hours; radar rain within 2 km when the gauge was dry:', f'{100 * (X[X[:, 0] < .01, 1] >= .01).mean():.0f}%')
        for lo, hi in ((.01, .015), (.015, .045), (.045, .095), (.095, 9)): k = (X[:, 0] >= lo) & (X[:, 0] < hi); print(f'gauge {lo:.3f} to {hi} in: {k.sum()} hours ({100 * k.sum() / (X[:, 0] >= .01).sum():.0f}% of the wet ones), radar had rain within 2 km in {100 * (X[k, 1] >= .01).mean():.0f}%')
