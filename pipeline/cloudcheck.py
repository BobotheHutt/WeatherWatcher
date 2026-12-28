"""The cloud check of docs/REDESIGN.md step 6 (T5's note in section 0): the store's cloud cover (the NBM's, as the timeline and the map's
cloud forecast show it) against the satellite's cloud picture over the sky a person sees, at the check places and at sampled points.

The satellite side is T5's (research/t5.py, RESEARCH 39): the map's cloud image on its 975 px national grid (sat/v2/<scan>-n.webp, the top
half the opacity), the mean opacity in a disc of radius 6 pixels (about 44 km) around the point, converted to cover by the isotonic fit of
URMA cover on that mean (development dates; its 21-point table below, read linearly between points). The scan is the newest one within 10
minutes of a whole hour the store's map holds; the store's cover of that hour is read at the cell the Worker reads (lccIJ, rounded).

A point is flagged when the two differ by FLAG points or more (for example solid cloud all around and "Sunny"). The check reports and never
fails the job: the satellite and the cover are different quantities (decided by the owner 2026-12-20), and the NBM's cover passed T5, so a
flag is a fault to look into, not a reason to change the page. The report goes to store/<version>/cloudcheck.json.

    python pipeline/cloudcheck.py STORE_OUT VERSION_PATH [PLACES.json] [SAMPLES]
"""
import io, os, sys, json, datetime as dt, urllib.request
import numpy as np, cv2
import outside
from PIL import Image

DATA = os.environ.get('WW_DATA_URL', 'https://data.weatherwatcher.net')
RADIUS = 6                    # pixels of the 975 px image (RESEARCH 39: the widest tried, chosen on development dates)
FLAG = 70                     # points of cover
TABLE = [[0.0, 3.5], [0.05, 15.3], [0.1, 19.5], [0.15, 22.1], [0.2, 25.5], [0.25, 28.1], [0.3, 31.1], [0.35, 33.6], [0.4, 35.8], [0.45, 38.6],
         [0.5, 40.1], [0.55, 40.7], [0.6, 43.6], [0.65, 45.7], [0.7, 48.5], [0.75, 49.7], [0.8, 53.4], [0.85, 55.8], [0.9, 58.5], [0.95, 61.5],
         [1.0, 71.2]]           # research/results/t5.json, conversion.table (opacity -> cover)


def get(url):
    return outside.open(urllib.request.Request(url, headers={'User-Agent': 'weatherwatcher-pipeline'}), timeout=60).read()


def lcc_ij(g, lat, lon):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import store
    return store.lcc_ij(g, lat, lon)


def main():
    out, vp = sys.argv[1], sys.argv[2]
    places = json.load(open(sys.argv[3])) if len(sys.argv) > 3 else []
    ns = int(sys.argv[4]) if len(sys.argv) > 4 else 3000
    root = json.load(open(os.path.join(out, vp, 'meta.json'))); M = root.get('map')
    report = {'version': root['version'], 'flag_points': FLAG, 'radius_px': RADIUS}
    def done(msg):
        report['result'] = msg; print('cloud check:', msg)
        json.dump(report, open(os.path.join(out, vp, 'cloudcheck.json'), 'w'), separators=(',', ':'))
        return 0
    if not M or 'cover' not in M:
        return done('no cover images in the store')
    sat = json.loads(get(f'{DATA}/manifest/latest.json'))['parts'].get('sat')
    if not sat or not sat.get('frames'):
        return done('no satellite images in the manifest')
    hours = {dt.datetime.strptime(h, '%Y-%m-%dT%H:00Z'): k for k, h in enumerate(M['hours'])}
    best = None
    for f in sat['frames']:
        t = dt.datetime.strptime(f['name'], '%Y%m%d%H%M'); h = (t + dt.timedelta(minutes=30)).replace(minute=0)
        if abs((t - h).total_seconds()) <= 600 and h in hours and (best is None or t > best[0]):
            best = (t, h, f['name'])
    if not best:
        return done('no satellite scan within 10 minutes of an hour the store holds')
    t, h, name = best
    im = np.array(Image.open(io.BytesIO(get(f'{DATA}/{sat["base"]}{name}-n.webp'))).convert('L'))
    H = im.shape[0] // 2; op = im[:H].astype(np.float32) / 255.0
    k = (np.hypot(*np.mgrid[-RADIUS:RADIUS + 1, -RADIUS:RADIUS + 1]) <= RADIUS + 0.01).astype(np.float32); k /= k.sum()
    disc = cv2.filter2D(op, -1, k, borderType=cv2.BORDER_REPLICATE)
    sat_cover = np.interp(disc, [a for a, _ in TABLE], [c for _, c in TABLE])
    cov = np.array(Image.open(os.path.join(out, M['cover'], M['names'][hours[h]] + '.png')))
    g = M['grid']; b = sat['bounds']; W = im.shape[1]
    rng = np.random.default_rng(12345)
    pts = [(float(p[0]), float(p[1]), 'place') if isinstance(p, list) else (float(p['lat']), float(p['lon']), 'place') for p in places]
    pts += [(24 + 26 * rng.random(), -125 + 58 * rng.random(), 'sample') for _ in range(ns)]
    y0 = np.log(np.tan(np.pi / 4 + np.radians(b['south']) / 2)); y1 = np.log(np.tan(np.pi / 4 + np.radians(b['north']) / 2))
    rows, n, diffs = [], 0, []
    for la, lo, kind in pts:
        j, i = lcc_ij(g, la, lo)
        if not (0 <= j < g['ny'] and 0 <= i < g['nx']) or cov[j, i] == 255:
            continue
        col = int(round((lo - b['west']) / (b['east'] - b['west']) * W - 0.5))
        row = int(round((y1 - np.log(np.tan(np.pi / 4 + np.radians(la) / 2))) / (y1 - y0) * H - 0.5))
        if not (0 <= row < H and 0 <= col < W):
            continue
        n += 1; s_ = float(sat_cover[row, col]); c_ = int(cov[j, i]); diffs.append(c_ - s_)
        if abs(c_ - s_) >= FLAG:
            rows.append({'lat': round(la, 3), 'lon': round(lo, 3), 'kind': kind, 'cover': c_, 'satellite': round(s_, 1), 'opacity': round(float(disc[row, col]), 2)})
    d = np.array(diffs)
    report.update({'scan': name, 'hour': h.strftime('%Y-%m-%dT%H:00Z'), 'points': n, 'flagged': rows,
                   'mean_difference': round(float(d.mean()), 1) if n else None, 'mean_abs_difference': round(float(np.abs(d).mean()), 1) if n else None})
    msg = (f'scan {name} against the cover of {h:%Y-%m-%d %H}Z at {n} points: mean difference (store - satellite) '
           f'{report["mean_difference"]}, mean absolute {report["mean_abs_difference"]} points; {len(rows)} flagged at {FLAG} points or more')
    if rows:
        msg += ', e.g. ' + '; '.join(f'{r["lat"]},{r["lon"]}: cover {r["cover"]}%, satellite {r["satellite"]}%' for r in rows[:3])
    return done(msg)


if __name__ == '__main__':
    sys.exit(main())
