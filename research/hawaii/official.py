"""The Weather Service's finished products of Hawaii's four radars (NEXRAD Level III, `unidata-nexrad-level3`) against the airports: the rain rate (DPR) and the echo (N0B). python research/hawaii/official.py 2026-12-24 2026-12-25 [N]
Every radar within 230 km counts, as in a picture of them all. Near: within 10 km; at: within 3 km."""
import sys, re, csv, io, json, datetime as dt, concurrent.futures as cf, multiprocessing as mp, numpy as np; from first import s3; from sees import iem, IEM; from own import R
B = 'https://unidata-nexrad-level3.s3.amazonaws.com/'; ID = {'PHMO': 'HMO', 'PHKM': 'HKM', 'PHKI': 'HKI', 'PHWA': 'HWA'}


def keys(r, p, d): return {dt.datetime.strptime(k[-19:], '%Y_%m_%d_%H_%M_%S'): k for k in re.findall(r'<Key>([^<]+)</Key>', s3(f'{B}?list-type=2&max-keys=1000&prefix={ID[r]}_{p}_{d:%Y_%m_%d}').decode())}


def read(k):                                                  # azimuths, ranges (km), values: mm an hour (DPR) or dBZ (N0B), nan where none
    from metpy.io import Level3File; import logging; logging.disable(50); f = Level3File(io.BytesIO(s3(B + k)))
    if '_DPR_' in k:
        c = f.sym_block[0][0]['components']; q = c.radials; v = np.array([x.data for x in q], float); return np.array([x.azimuth + x.width / 2 for x in q]), c.first_gate / 1000 + (np.arange(v.shape[1]) + .5) * c.gate_width / 1000, np.where(v > 0, v * .001 * 25.4, np.nan)
    d = f.sym_block[0][0]; v = np.ma.filled(np.ma.masked_invalid(f.map_data(d['data'])).astype(float), np.nan); return (np.array(d['start_az']) + np.array(d['end_az'])) / 2, (np.arange(v.shape[1]) + .5) * f.max_range / v.shape[1], v


def near(s, r, la, lo, km):
    az, rg, v = s; a = np.radians(az)[:, None]; y = R[r][0] + rg * np.cos(a) / 111.2; x = R[r][1] + rg * np.sin(a) / (111.2 * np.cos(np.radians(R[r][0]))); q = v[np.hypot((y - la) * 111.2, (x - lo) * 111.2 * np.cos(np.radians(la))) <= km]; q = q[np.isfinite(q)]; return float(np.sort(q)[-3]) if len(q) >= 3 else 0.


def go(w):
    s, t, _, _ = w; lo, la = ST[s]; o = {}
    for p in ('DPR', 'N0B'):
        A = [0., 0.]; n = 0
        for r in R:
            if np.hypot(R[r][0] - la, (R[r][1] - lo) * .93) * 111.2 > 230 or not K[r, p]: continue
            u = min(K[r, p], key=lambda q: abs(q - t))
            if abs(u - t) > dt.timedelta(minutes=6): continue
            try: q = read(K[r, p][u]); n += 1; A = [max(A[i], near(q, r, la, lo, km)) for i, km in enumerate((3, 10))]
            except Exception as e: o['error'] = f'{p} {type(e).__name__} {e}'[:120]
        if n: o[p] = A
    return w, o


if __name__ == '__main__':
    D = [dt.datetime.fromisoformat(x) for x in sys.argv[1:3]]; N = int(sys.argv[3]) if len(sys.argv) > 3 else 40; ST = {f['properties']['sid']: f['geometry']['coordinates'][:2] for f in json.loads(iem(f'{IEM}/geojson/network/HI_ASOS.geojson'))['features'] if f['properties']['sid'] != 'PMDY'}; e = D[1] + dt.timedelta(days=1); W = []
    for q in csv.DictReader(io.StringIO(iem(f"{IEM}/cgi-bin/request/asos.py?{'&'.join('station=' + i for i in ST)}&data=wxcodes&year1={D[0].year}&month1={D[0].month}&day1={D[0].day}&year2={e.year}&month2={e.month}&day2={e.day}&tz=UTC&format=onlycomma&report_type=3&report_type=4&missing=empty"))): W.append((q['station'], dt.datetime.fromisoformat(q['valid']), bool(re.search('RA|DZ|TS', q['wxcodes'] or '')) and 'VC' not in q['wxcodes'], q['wxcodes']))
    days = [D[0] + dt.timedelta(days=i) for i in range((D[1] - D[0]).days + 1)]; J = [(r, p, d) for r in R for p in ('DPR', 'N0B') for d in days]; K = {(r, p): {} for r in R for p in ('DPR', 'N0B')}
    with cf.ThreadPoolExecutor(8) as ex:
        for (r, p, d), k in zip(J, ex.map(lambda a: keys(*a), J)): K[r, p].update(k)
    wet, dry = [w for w in W if w[2]], [w for w in W if not w[2]]; pick = wet[::max(1, len(wet) // N)] + dry[::max(1, len(dry) // N)]
    with cf.ProcessPoolExecutor(4, mp.get_context('fork')) as ex: O = list(ex.map(go, pick))
    print({o.get('error') for _, o in O} - {None} or 'all read')
    for p, th, nm in (('DPR', .1, 'rain rate of 0.1 mm/h'), ('DPR', .5, 'rain rate of 0.5 mm/h'), ('N0B', 10, 'echo of 10 dBZ'), ('N0B', 20, 'echo of 20 dBZ')):
        f = lambda w, i: [o[p][i] >= th for q, o in O if p in o and q[2] == w]; print(f'{nm:22s} rain reported ({len(f(1, 0))}): within 3 km {100 * np.mean(f(1, 0)):.0f}%, 10 km {100 * np.mean(f(1, 1)):.0f}% | none reported ({len(f(0, 0))}): {100 * np.mean(f(0, 0)):.0f}%, {100 * np.mean(f(0, 1)):.0f}%')
