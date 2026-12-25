"""Does the motion of the map after 2 hours carry the storms where the next picture has them (docs/RESEARCH.md section 58)? On stored runs, from their published frames.

    python research/drawn_motion/test.py DIR STAMP...        DIR: a mirror of the bucket (radar/v3/<stamp>/ with meta.json and frames.tar, or its frames)

For every frame with one before and one after: the frame hidden and made again from its two neighbors, both moved to its time and mixed; the mean error of what is drawn (dBZ x how solid, where either has something), and
how far the storms are (km, best match of boxes of 300 km, as pipeline/radarmap.py apart, with weaker storms too) from one frame to the next moved along the motion. "sources": the motion until 2026-12-25; "drawn": pipeline/field.py drawn_motion."""
import sys, os, io, json, tarfile, numpy as np, cv2
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'pipeline')); import field
cv2.setNumThreads(1)


def run(d, st):
    b = f'radar/v3/{st}/'; m = json.load(open(f'{d}/{b}meta.json')); t = f'{d}/{b}frames.tar'; T = tarfile.open(t) if os.path.exists(t) else None
    png = lambda p: np.array(Image.open(io.BytesIO(T.extractfile(p).read()) if T else f'{d}/{p}'))
    Q = m['long'].get('field', {'base': b + 'field/'}); names = [x['name'] for x in Q['frames']] if 'frames' in Q else sorted(n[:-4] for n in os.listdir(f"{d}/{Q['base']}regional")); sx, sy = field.flow_scale(m['bounds'], 1750, 1143); o = []
    for n in names:
        a = png(f"{Q['base']}regional/{n}.png").astype(np.float32); v = (cv2.resize(png(f'{b}flow/{n}.png')[..., :2].astype(np.float32), (1750, 1143), interpolation=cv2.INTER_LINEAR) - 128) * .5; o.append((int(n[1:]), np.maximum(a[..., 0] - 1, 0), a[..., 2] / 255, np.dstack([v[..., 0] * sx, v[..., 1] * sy])))
    return o


def apart(a, b, S=68, M=20, KM=4.4):                          # as pipeline/radarmap.py, on this grid and from 8 (dBZ x how solid)
    o = []
    for y in range(0, a.shape[0] - S, S):
        for x in range(0, a.shape[1] - S, S):
            A, y0, x0 = a[y:y + S, x:x + S], max(0, y - M), max(0, x - M); B = b[y0:y + S + M, x0:x + S + M]
            if (A > 8).mean() < .03 or (B > 8).mean() < .02: continue
            _, c, _, (i, j) = cv2.minMaxLoc(cv2.matchTemplate(np.float32(B), np.float32(A), cv2.TM_CCOEFF_NORMED))
            if c > .5: o.append(KM * .77 * float(np.hypot(i + x0 - x, j + y0 - y)))      # 4.4 km cells at the equator of the map's measure, about 0.77 of it over the country
    return o


def score(F, V):
    mins = [f[0] for f in F]; Z = [f[1] * f[2] for f in F]; y, x = np.mgrid[:1143, :1750].astype(np.float32); at = lambda a, v, k: cv2.remap(a, x + np.float32(k) * v[..., 0], y + np.float32(k) * v[..., 1], cv2.INTER_LINEAR); e, off = [], []
    for i in range(1, len(F) - 1):
        a, c = (mins[i] - mins[i - 1]) / 10, (mins[i + 1] - mins[i]) / 10; w = a / (a + c); r = (1 - w) * at(Z[i - 1], V[i], -a) + w * at(Z[i + 1], V[i], c); on = np.maximum(r, Z[i]) > 3; e.append(float(np.abs(r - Z[i])[on].mean()) if on.any() else 0)
    for i in range(len(F) - 1):
        d = (mins[i + 1] - mins[i]) / 10; q = apart(at(Z[i], (V[i] + V[i + 1]) / 2, -d), Z[i + 1]); off += [k / d * 6 for k in q]      # km/h
    return np.mean(e), off


if __name__ == '__main__':
    A = {'sources': [[], []], 'drawn': [[], []]}
    for st in sys.argv[2:]:
        F = run(sys.argv[1], st); D = field.drawn_motion([f[0] for f in F], [f[1] * f[2] for f in F], [f[3] for f in F]); s = f'{st}:'
        for n, V in (('sources', [f[3] for f in F]), ('drawn', D)):
            e, o = score(F, V); A[n][0].append(e); A[n][1] += o; s += f'  {n}: hidden frame {e:.2f}, storms off by {np.median(o) if o else 0:.0f} km/h (90th percentile {np.percentile(o, 90) if o else 0:.0f}, n {len(o)})'
        print(s, flush=True)
    for n, (e, o) in A.items(): print(f'ALL {n}: hidden frame {np.mean(e):.3f}; storms off by median {np.median(o):.1f}, 90th percentile {np.percentile(o, 90):.1f} km/h')
