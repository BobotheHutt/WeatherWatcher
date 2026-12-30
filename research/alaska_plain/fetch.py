"""Alaska's hours and days after the map's: the NBM's plain chance or the one corrected toward snow as the input of the fits of docs/RESEARCH.md 75 (section 92). Nothing is fitted here.

    python3 research/alaska_plain/fetch.py OBS.csv OUT.json [days of the month, 1,15] [area, ak] [months] [last hour, 54]      OBS.csv: research/lastnight/fetch.py obs ak
The NBM run of 18 UTC the day before the reports: every hour from 6 to 48 after it at the airports, both chances as pipeline/store.py makes them (its own functions), the 6- and 12-hour chances and the snow share."""
import sys, os, re, csv, json, time, urllib.request, datetime as dt, multiprocessing as mp, numpy as np
P = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline'); sys.path.insert(0, P)
from scipy.spatial import cKDTree
KM = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else '1,15').split(',')]; DOM = sys.argv[4] if len(sys.argv) > 4 else 'ak'; MON = [int(x) for x in sys.argv[5].split(',')] if len(sys.argv) > 5 else range(1, 13); LAST = int(sys.argv[6]) if len(sys.argv) > 6 else 54


def get(u, r=None):
    for k in range(7):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={'Range': r} if r else {}), timeout=90).read()
        except Exception as e:
            if k == 6 or '404' in str(e): raise
            time.sleep(2 * k + 1)


def day(a):
    import pygrib, store as M, snowchance as SC
    run, S, ids = a; near = None; F = {}
    want = {'temp': 'TMP:2 m above ground:{f} hour fcst:$', 'td': 'DPT:2 m above ground:{f} hour fcst:$', 'sky': 'TCDC:surface:{f} hour fcst:$', 'pop1': 'APCP:surface:{a}-{f} hour acc fcst:prob >0.254', 'psn': 'ASNOW:surface:{a}-{f} hour acc fcst:prob >0.00254', 'q': 'APCP:surface:{a}-{f} hour acc fcst:$', 's': 'ASNOW:surface:{a}-{f} hour acc fcst:$',
            'r': 'PTYPE:surface:{f} hour fcst:prob >=1 <2', 'z': 'PTYPE:surface:{f} hour fcst:prob >=3 <4', 'n': 'PTYPE:surface:{f} hour fcst:prob >=5 <7', 'i': 'PTYPE:surface:{f} hour fcst:prob >=8 <9', 'p6': 'APCP:surface:{b}-{f} hour acc fcst:prob >0.254', 'p12': 'APCP:surface:{c}-{f} hour acc fcst:prob >0.254'}
    try:
        for f in range(6, LAST + 1):
            if f > 48 and f != 54: continue
            if f > 36 and run < dt.datetime(2026, 5, 6) and f % 6: continue      # hourly to 36 hours alone until version 5
            u = f'https://noaa-nbm-grib2-pds.s3.amazonaws.com/blend.{run:%Y%m%d}/18/core/blend.t18z.core.f{f:03d}.{DOM}.grib2'; L = get(u + '.idx').decode().splitlines(); J = []
            for k, rx in want.items():
                if k in ('p6', 'p12') and f % 6 or (f > 36 and run < dt.datetime(2026, 5, 6) and k not in ('p6', 'p12')): continue
                if f == 54 and k not in ('p6', 'p12'): continue
                rx = rx.format(f=f, a=f - 1, b=f - 6, c=f - 12); i = next((i for i, l in enumerate(L) if re.search(rx, l)), None)
                if i is not None: J.append((k, int(L[i].split(':')[1]), int(L[i + 1].split(':')[1]) - 1 if i + 1 < len(L) else ''))
            for k, x, y in J:
                m = pygrib.fromstring(get(u, f'bytes={x}-{y}'))
                if near is None:
                    la, lo = m.latlons(); c = lambda a, o: np.column_stack([np.cos(np.radians(a)) * np.cos(np.radians(o)), np.cos(np.radians(a)) * np.sin(np.radians(o)), np.sin(np.radians(a))]); near = cKDTree(c(la.ravel(), lo.ravel())).query(c(*np.array([S[i] for i in ids]).T))[1]
                F[k, f] = np.ma.filled(np.ma.asarray(m.values, float), np.nan).ravel()[near]
    except Exception as e: return f'{run:%Y-%m-%d}', None, str(e)[:120]
    na = np.full(len(ids), np.nan); g = lambda k, f: F.get((k, f), na); plain, corr, snow = [], [], []
    for f in range(7, 49):                                    # the hour from f - 1 to f
        tot = g('r', f - 1) + g('z', f - 1) + g('n', f - 1) + g('i', f - 1)
        with np.errstate(all='ignore'): sh = np.where(tot > 0, g('n', f - 1) / tot, np.nan)
        x = np.rint(g('pop1', f)); fall = np.where(g('temp', f) < SC.MAX_K, SC.hour(x, np.rint(g('psn', f)), g('q', f), g('s', f), g('temp', f), g('td', f), np.rint(g('sky', f))), np.nan)
        plain.append(x); corr.append(SC.shown(x.copy(), fall, np.round(sh * 1000) / 1000)); snow.append(sh)
    r = lambda A: [[None if v != v else round(float(v), 3) for v in x] for x in A]
    return f'{run:%Y-%m-%d}', {'plain': r(plain), 'corr': r(corr), 'snow': r(snow), 't': r([g('temp', f) for f in range(7, 49)]), 'p6': {f: r([g('p6', f)])[0] for f in range(6, 55, 6)}, 'p12': {f: r([g('p12', f)])[0] for f in range(12, 55, 6)}}, None


if __name__ == '__main__':
    S, D = {}, set()
    for q in csv.DictReader(open(sys.argv[1])): S[q['station']] = (float(q['lat']), float(q['lon'])); D.add(q['valid'][:10])
    ids = sorted(S); runs = [d for d in (dt.datetime(y, m, k) + dt.timedelta(days=6, hours=18) for y in (2025, 2026) for m in MON for k in KM) if f'{d + dt.timedelta(days=1):%Y-%m-%d}' in D]; out = {}
    with mp.Pool(4) as ex:
        for d, v, why in ex.imap_unordered(day, [(r, S, ids) for r in runs]):
            print(d, why or 'ok', flush=True)
            if v: out[d] = v
            json.dump({'ids': ids, 'at': [S[i] for i in ids], 'days': out}, open(sys.argv[2], 'w'))
