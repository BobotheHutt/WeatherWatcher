"""Does pipeline/region.py do what accuracy.py and later_year.py tested? python research/hawaii/built.py DIR [PART/OF]: on held-out cases, the chance it states against the tested formula to 2 hours, and its score against the truth to 6 hours, one chance everywhere beside it"""
import sys, glob, os, datetime as dt; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from accuracy import *
if __name__ == '__main__':
    F.use(*A['size']); cv2.setNumThreads(1); d = sys.argv[1]; k, n = map(int, (sys.argv[2] if len(sys.argv) > 2 else '0/1').split('/')); B = {int(a): v for a, v in json.load(open(d + '/fit.json')).items()}
    for f in sorted(glob.glob(d + '/held2/2*.npz'))[k::n]:
        a, b = np.load(f.replace('held2', 'held')), np.load(f); t = dt.datetime.strptime(os.path.basename(f)[:12], '%Y%m%d%H%M')
        try: R = G.Area(A, t)
        except Exception as e: print(f'skip {t} {e}'); continue
        c = a['cov'] > 0; w = c & (R.seen > .999); o = []
        for m in LEADS: km, q = B[m]; p = seen(a[f'moved{m}'] / 200.).astype(np.float32); T = 1 / (1 + np.exp(-(q[0] * lg(spread(p, km)) + q[1] * lg(spread(p, 40)) + q[2]))); o.append(np.abs(R.chance(m) - T)[w].mean())
        print('D', t, f'{np.mean(o):.5f}', *(f'{((R.chance(m) - (z[f"truth{m}"] >= 40)) ** 2)[c].sum():.2f}' for m, z in ((30, a), (120, a), (180, b), (300, b))), *(int((z[f"truth{m}"] >= 40)[c].sum()) for m, z in ((30, a), (120, a), (180, b), (300, b))), int(c.sum()), flush=True)
