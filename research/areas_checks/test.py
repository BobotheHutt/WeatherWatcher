"""The checks of the pictures of Alaska, Hawaii and Puerto Rico (pipeline/radarfield.py follows, Alaska's alone, and alike; docs/RESEARCH.md sections 80 and 81), on past moments, and on the same pictures spoiled on purpose.

    python research/areas_checks/test.py AREA OUT GAUGES|- YYYYMMDDHHMM ...        GAUGES: the area's gauges.json (Alaska: -); each moment is made as the job makes it"""
import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import datetime as dt, json, numpy as np, cv2, radarfield as F, region, alaska
area, out, gauges, moments = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]; region.use(area); A = region.AREAS[area]; cv2.setNumThreads(1); F.use(*A['size']); V = F.V; follows, alike, F.CARRIED = F.follows, F.alike, 1e9


def motions(T, K, MO):
    for name, m in (('as it is', MO), ('reversed', {t: -v for t, v in MO.items()}), ('2.5 times', {t: v * np.float32(2.5) for t, v in MO.items()})): print(f' motion {name}:', end=''); follows(T, K, m)
def spoiled(z, s, q, o, on, t):
    r = lambda a, n: np.roll(a, (n, n), (0, 1)); h = s.copy(); h[:, :s.shape[1] // 2] = 0
    for name, a, b in (('as it is', z, s), ('moved 7 km', r(z, 5), r(s, 5)), ('5 dBZ more', np.where(s > .05, z + 5, z), s), ('half as solid', z, s * .5), ('half missing', z, h)): print(f' {name}:', end=''); alike(a, b, q, o, on, t)
    return True
F.alike, steady = spoiled, F.steady
def both(T, K, MO): motions(T, K, MO); return steady(T, K, MO)
F.steady = both
for m in moments:
    print(area, m); t = dt.datetime.strptime(m, '%Y%m%d%H%M'); R = alaska.Alaska(A, t) if area == 'alaska' else region.Area(A, t, rain=json.load(open(gauges))); F.write(R, R.t0.isoformat() + 'Z', out, '', R.grid.coords, R.covered, lambda x: None)
