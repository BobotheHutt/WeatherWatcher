import sys, os, json, time, pickle, datetime as dt, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nowcast2 import *
from sklearn.ensemble import HistGradientBoostingClassifier
S = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
H, Wd = 875, 1750
LAT = (54.995 - np.arange(H) * 0.04).astype(np.float32)[:, None] * np.ones((1, Wd), np.float32)
LON = (-129.995 + np.arange(Wd) * 0.04).astype(np.float32)[None, :] * np.ones((H, 1), np.float32)
def features(day, i0):
    cur = load(day, i0 + 10, 4); prev = load(day, i0, 4)
    fl = smooth_flow(prev, cur); maps = trace_maps(fl)
    gx, gy = grid(cur.shape)
    prev_adv = cv2.remap(prev, gx - fl[..., 0], gy - fl[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    trend = cur - prev_adv; mag = np.hypot(fl[..., 0], fl[..., 1]).astype(np.float32)
    for L in LEADS:
        px, py = maps[L]
        rm = lambda a: cv2.remap(a, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        f0 = cv2.remap(cur, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        b2, b4, b8 = (cv2.GaussianBlur(f0, (0, 0), s) for s in (2, 4, 8))
        X = np.stack([f0, b2, b4, b8, rm(trend), rm(mag), cur, LAT, LON], -1)
        yield L, X, b8, cur
def build(days, per=6000, seed=0):
    rng = np.random.default_rng(seed); data = {L: {'X': [], 'y': {t: [] for t in THR}, 'w': [], 'day': [], 'miss_out': {t: [] for t in THR}} for L in LEADS}
    for day in days:
        for i0 in ISSUES:
            if any(load(day, i0 + 10 + L, 4) is None for L in LEADS) or load(day, i0, 4) is None or load(day, i0 + 5, 4) is None or load(day, i0 + 10, 4) is None: continue
            for L, X, b8, cur in features(day, i0):
                obs = load(day, i0 + 10 + L, 4); mask = (b8 > 2) | (cur > 5); idx = np.flatnonzero(mask.ravel())
                if len(idx) == 0: continue
                sel = rng.choice(idx, min(per, len(idx)), replace=False); d = data[L]
                d['X'].append(X.reshape(-1, X.shape[-1])[sel]); d['w'].append(np.full(len(sel), len(idx) / len(sel), np.float32)); d['day'].append(np.full(len(sel), day.toordinal()))
                for t in THR:
                    d['y'][t].append((obs.ravel()[sel] >= t)); d['miss_out'][t].append(int(((obs >= t) & ~mask).sum()) * np.ones(1))
        print('built', day, flush=True)
    for L in LEADS:
        d = data[L]; d['X'] = np.concatenate(d['X']); d['w'] = np.concatenate(d['w']); d['day'] = np.concatenate(d['day'])
        for t in THR: d['y'][t] = np.concatenate(d['y'][t])
    return data
def csi_w(pred, y, w, extra_miss):
    h = (w * (pred & y)).sum(); m = (w * (~pred & y)).sum() + extra_miss; f = (w * (pred & ~y)).sum()
    return h / max(h + m + f, 1e-9)
def train(days_train, days_val, out):
    dtr = build(days_train, 6000, 0); dva = build(days_val, 6000, 1); models = {}; info = {}
    for L in LEADS:
        for t in THR:
            t0 = time.time()
            clf = HistGradientBoostingClassifier(max_iter=120, learning_rate=0.1, max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0, random_state=0)
            clf.fit(dtr[L]['X'], dtr[L]['y'][t], sample_weight=dtr[L]['w'])
            p = clf.predict_proba(dva[L]['X'])[:, 1]; em = float(np.sum(dva[L]['miss_out'][t])); best = (-1, 0.5)
            for c in np.linspace(0.05, 0.8, 31):
                v = csi_w(p >= c, dva[L]['y'][t], dva[L]['w'], em); best = max(best, (v, c))
            models[(L, t)] = (clf, float(best[1])); info[f'{L}|{t}'] = {'val_csi': best[0], 'cutoff': best[1], 'fit_s': time.time() - t0}
            print('trained', L, t, info[f'{L}|{t}'], flush=True)
    pickle.dump(models, open(out, 'wb')); return models
def evaluate(models, days, out):
    res = {}; times = []
    for day in days:
        for i0 in ISSUES:
            if any(load(day, i0 + 10 + L, 4) is None for L in LEADS) or any(load(day, i0 + k, 4) is None for k in (0, 5, 10)): continue
            t0 = time.time(); fc = {}
            for L, X, b8, cur in features(day, i0):
                mask = (b8 > 2) | (cur > 5); Xm = X[mask]
                for t in THR:
                    clf, cut = models[(L, t)]; ev = np.zeros(mask.shape, np.float32); ev[mask] = (clf.predict_proba(Xm)[:, 1] >= cut) * 99.0; fc[(L, t)] = ev
            times.append(time.time() - t0)
            for L in LEADS:
                obs = load(day, i0 + 10 + L, 4)
                for reg, sl in (('all', slice(None)), ('west', slice(0, 625)), ('east', slice(625, None))):
                    for t in THR:
                        f = fc[(L, t)]; h, mi, fa, n = contingency(f[:, sl], obs[:, sl], t); s, r = fss_parts(f[:, sl], obs[:, sl], t)
                        a = res.setdefault(f'hgb|{L}|{reg}|{t}|{day}', [0, 0, 0, 0, 0.0, 0.0]); a[0] += h; a[1] += mi; a[2] += fa; a[3] += n; a[4] += s; a[5] += r
        print('evaluated', day, flush=True)
    json.dump({'res': res, 'times': {'hgb': times}}, open(out, 'w'))
if __name__ == '__main__':
    dev = [dt.date(2025, m, d) for m in range(1, 13) for d in (8, 22)]
    if sys.argv[1] == 'train':
        val = dev[3::4]; tr = [d for d in dev if d not in val]; print('train dates', len(tr), 'val dates', len(val))
        train(tr, val, f'{S}/hgb_models.pkl')
    elif sys.argv[1] == 'eval':
        models = pickle.load(open(f'{S}/hgb_models.pkl', 'rb'))
        days = [dt.date(2025, m, d) for m in range(1, 13) for d in ((8, 22) if sys.argv[2] == 'dev' else (15,))]
        evaluate(models, days, sys.argv[3])
