"""worker/hawaii-wet.js: how wet a place in Hawaii is, as the fit of hawaii_place.py has it, one number per 0.01 degree of land (docs/RESEARCH.md section 79).

    WW_AREA=hawaii python research/daychance/hawaii_map.py usual DIR OUT.npz SETS | write DIR GAUGES ATLAS SETS OUT.npz OUT.js WET,USUAL,CONSTANT
usual: the NBM's mean logit of its 12-hour chance on its own grid, from every fifth run of those days (hawaii_place.py has all runs, at the gauges alone; `write` prints how far the two differ)."""
import sys, os; HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); mine = sys.argv[1:]
if mine[0] == 'usual':
    sys.argv = ['x', 'none', mine[1]]; from score import *; import pygrib, re, threading, concurrent.futures as cf; from get import A
    runs = sorted({run_at(t) for q in mine[3].split(',') for t in SETS[q]})[::5]; lock = threading.Lock(); st = {'s': 0., 'n': 0}
    def one(j):
        run, h = j; err = None
        for _ in range(3):
            try:
                u = f'{G.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{h:03d}.{A["nbm"]}.grib2'; L = G.http(u + '.idx').decode().splitlines(); K = [i for i, l in enumerate(L) if (m := re.search(r':APCP:surface:(\d+)-(\d+) hour acc fcst:prob >0.254:', l)) and int(m[2]) - int(m[1]) == 12]
                if not K: return
                at = lambda i: int(L[i].split(':')[1]); B = G.http(u, (at(K[0]), at(K[0] + 1) - 1 if K[0] + 1 < len(L) else ''))
                with lock:
                    q = pygrib.fromstring(B); v = lg(np.ma.filled(q.values, np.nan) / 100)
                    if 'y' not in st: st['y'], st['x'] = q.latlons()
                    if np.isfinite(v).all(): st['s'] = st['s'] + v; st['n'] += 1
                return
            except Exception as e: err = e
        print(run, h, str(err)[:60], flush=True)
    with cf.ThreadPoolExecutor(24) as ex: list(ex.map(one, [(r, h) for r in runs for h in range(24, 145, 6)]))
    np.savez(mine[2], u=st['s'] / st['n'], y=st['y'], x=st['x'], n=st['n']); print(len(runs), 'runs,', st['n'], 'fields')
else:
    d, g, atlas, sets, f, out, w = mine[1:]; w = list(map(float, w.split(','))); sys.argv = ['x', 'dev', d, g, atlas, sets]; from hawaii_place import *; from hawaii_place import XY
    z = np.load(f); gy, gx = z['y'][:, 0], np.where(z['x'][0] > 180, z['x'][0] - 360, z['x'][0]); near = lambda la, lo: (np.argmin(abs(gy[None] - la[:, None]), 1), np.argmin(abs(gx[None] - lo[:, None]), 1))
    W0, N0, S = -160.3, 22.3, .01; ny, nx = 345, 560; la, lo = (q.ravel() for q in np.meshgrid(N0 - S * np.arange(ny), W0 + S * np.arange(nx), indexing='ij')); r = rain(lo, la); k = np.isfinite(r); la, lo = la[k], lo[k]; R1 = np.log(r[k]); at = np.flatnonzero(k)
    D = np.hypot((lo[:, None] - lon[None, good]) * 111.2 * np.cos(np.radians(20.8)), (la[:, None] - lat[None, good]) * 111.2); K = np.exp(-.5 * (D / KM) ** 2); W1 = np.polyval(LINE, R1) + K @ (Z_ - np.polyval(LINE, R))[good] / (K.sum(1) + PULL); U1 = z['u'][near(la, lo)]; P = w[0] * W1 + w[1] * U1 + w[2]
    u = z['u'][near(lat, lon)]; q = np.isfinite(R); print('usual, grid against the gauges\' own:', f'mean {(u - U)[q].mean():+.3f}, rms {np.sqrt(((u - U)[q] ** 2).mean()):.3f}'); print('land cells', len(P), 'from', P.min().round(2), 'to', P.max().round(2))
    B, T_ = P.min(), .07; c = np.full(ny * nx, -1); c[at] = np.round((P - B) / T_).astype(int); assert c.max() < 90; c = c.reshape(ny, nx); rows_ = []      # characters from code 35 up, without the backslash
    ch = lambda v: chr(35 + v + (35 + v >= 92))
    for i in range(ny):
        j = 0
        while j < nx:
            if c[i, j] < 0: j += 1; continue
            e = j
            while e < nx and c[i, e] >= 0: e += 1
            rows_.append(f"{i},{j},{''.join(ch(v) for v in c[i, j:e])}"); j = e
    J = lambda q: json.dumps(q)
    open(out, 'w').write("// How wet a place in Hawaii is, in the fit of its days after today (docs/RESEARCH.md section 79): made by research/daychance/hawaii_map.py, do not edit. From the mean rainfall of a year (Rainfall Atlas of Hawaii, University of Hawaii, 2013), how often\n"
        "// the rain gauges measured rain since 2024-11, and the NBM's usual chance there. One character for each 0.01 degree of land: runs of cells, [row, column, characters].\n"
        "// Giambelluca, T.W., Q. Chen, A.G. Frazier, J.P. Price, Y.-L. Chen, P.-S. Chu, J.K. Eischeid, and D.M. Delparte, 2013: Online Rainfall Atlas of Hawai‘i. Bull. Amer. Meteor. Soc. 94, 313-316, doi: 10.1175/BAMS-D-11-00228.1.\n"
        "// The atlas and what is made from it, this file too: for non-commercial use, with the source prominently stated (the atlas's Conditions of Use).\n"
        f"const WEST = {W0}, NORTH = {N0}, STEP = {S}, LEAST = {B:.4f}, UNIT = {T_};\nconst RUNS = {J(rows_)};\nlet cells = null;\n"
        "// the number at a place, or null off the land of the map\nexport function wetness(lat, lon) {\n  if (lat == null || lon == null) return null;\n"
        "  if (!cells) { cells = new Map(); for (const q of RUNS) { const a = q.indexOf(','), b = q.indexOf(',', a + 1), r = +q.slice(0, a), c = +q.slice(a + 1, b); for (let i = b + 1; i < q.length; i++) { const v = q.charCodeAt(i); cells.set(r * 1000 + c + i - b - 1, v - 35 - (v > 92 ? 1 : 0)); } } }\n"
        "  const r = Math.round((NORTH - lat) / STEP), c = Math.round((lon - WEST) / STEP), v = c < 0 || c > 999 || r < 0 ? undefined : cells.get(r * 1000 + c);\n  return v == null ? null : LEAST + UNIT * v;\n}\n")
    json.dump([[i, float(lat[j]), float(lon[j]), float(w[0] * OWN[j] + w[1] * U[j] + w[2])] for j, i in enumerate(ids) if np.isfinite(R[j])], open('wetcheck.json', 'w'))
