import numpy as np, cv2, time, sys, json, datetime as dt, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nowcast import *   # load, img8, flow_dis, contingency, fss_parts, LEADS, ISSUES, THR
cv2.setNumThreads(4)
_G = {}
def grid(shape):
    if shape not in _G:
        h, w = shape; gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)); _G[shape] = (gx, gy)
    return _G[shape]
def smooth_flow(prev, cur, sigma=4.0):
    return cv2.GaussianBlur(flow_dis(prev, cur), (0, 0), sigma)   # px per 10 min (prev = t0-10)
def trace_maps(flow, leads=LEADS, dt_sub=5.0, step=10.0):
    """backward trajectory tracing through the (static, smoothed) flow, re-sampled at the moving position each step"""
    gx, gy = grid(flow.shape[:2]); px, py = gx.copy(), gy.copy(); out = {}
    n = int(max(leads) / dt_sub); k = dt_sub / step
    for i in range(1, n + 1):
        u = cv2.remap(flow[..., 0], px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        v = cv2.remap(flow[..., 1], px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        px = px - u * k; py = py - v * k
        if int(i * dt_sub) in leads: out[int(i * dt_sub)] = (px.copy(), py.copy())
    return out
def pm(b, f):
    """probability matching: keep the spatial pattern of b, take the value distribution of f (only where either is nonzero)"""
    m = (b > 0.5) | (f > 0.5)
    if not m.any(): return f
    bv = b[m]; fv = np.sort(f[m]); order = np.argsort(bv, kind='stable'); out = np.zeros_like(f); tmp = np.empty_like(bv); tmp[order] = fv; out[m] = tmp
    return out
def forecast2(method, day, i0, c=0.08, sig=4.0):
    t = time.time(); cur = load(day, i0 + 10, 4); prev = load(day, i0, 4)
    fl = smooth_flow(prev, cur, sig)
    maps = trace_maps(fl)
    out = {}
    for L in LEADS:
        px, py = maps[L]; f = cv2.remap(cur, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        if method.startswith('trpm'):
            s = c * L
            if s > 0.3: f = pm(cv2.GaussianBlur(f, (0, 0), s), f)
        out[L] = f
    return out, time.time() - t
def forecast_sprog(day, i0):
    from pysteps import motion, nowcasts
    t = time.time(); fr = [load(day, i0 + k, 4) for k in (0, 5, 10)]
    R = np.stack(fr).astype(np.float64); R[R < 10] = 0
    V = motion.get_method('LK')(np.where(R > 0, R, np.nan))
    sp = nowcasts.get_method('sprog')(R, V, 18, n_cascade_levels=6, precip_thr=10.0, ar_order=2, probmatching_method='mean')
    return {L: np.nan_to_num(sp[L // 5 - 1]).astype(np.float32) for L in LEADS}, time.time() - t
def run(days, methods, out, params):
    res = {}; times = {m: [] for m in methods}; W = 625
    for day in days:
        for i0 in ISSUES:
            need = [load(day, i0 + 10 + L, 4) for L in LEADS] + [load(day, i0 + 5, 4), load(day, i0 + 10, 4), load(day, i0, 4)]
            if any(x is None for x in need): continue
            for m in methods:
                try:
                    if m == 'sprog': fc, secs = forecast_sprog(day, i0)
                    elif m == 'persist': cur = load(day, i0 + 10, 4); fc, secs = {L: cur for L in LEADS}, 0.001
                    else:
                        nm, _, tag = m.partition('@'); p = dict(params); 
                        if tag: p.update(json.loads(tag))
                        fc, secs = forecast2(nm, day, i0, **p)
                except Exception as e: print('ERR', m, day, i0, e, flush=True); continue
                times[m].append(secs)
                for L in LEADS:
                    obs = load(day, i0 + 10 + L, 4); f = fc[L]
                    for reg, sl in (('all', slice(None)), ('west', slice(0, W)), ('east', slice(W, None))):
                        for thr in THR:
                            h, mi, fa, n = contingency(f[:, sl], obs[:, sl], thr); s, r = fss_parts(f[:, sl], obs[:, sl], thr)
                            a = res.setdefault(f'{m}|{L}|{reg}|{thr}|{day}', [0, 0, 0, 0, 0.0, 0.0]); a[0] += h; a[1] += mi; a[2] += fa; a[3] += n; a[4] += s; a[5] += r
        print('done', day, flush=True)
    json.dump({'res': res, 'times': times}, open(out, 'w'))
if __name__ == '__main__':
    which = sys.argv[1]   # dev | A
    days = [dt.date(2025, m, d) for m in range(1, 13) for d in ((8, 22) if which == 'dev' else (15,))]
    run(days, sys.argv[2].split(','), sys.argv[3], json.loads(sys.argv[4]) if len(sys.argv) > 4 else {})
