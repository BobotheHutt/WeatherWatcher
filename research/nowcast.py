import numpy as np, cv2, time, os, sys, json, datetime as dt
MR = os.path.join(os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')), 'mrms')
cv2.setNumThreads(4)
THR = (20, 30, 40); LEADS = (15, 30, 60, 90); ISSUES = (0, 30, 60, 90)   # minutes after 21:00 UTC
def load(day, minutes_after_2050, grid):
    t = dt.datetime(day.year, day.month, day.day, 20, 50) + dt.timedelta(minutes=minutes_after_2050)
    f = f'{MR}/{t:%Y%m%d%H%M}_{grid}.npy'
    return np.load(f).astype(np.float32) if os.path.exists(f) else None
def img8(v): 
    v = np.where(v < 10, 0, v); return (np.clip(v, 0, 70) / 70 * 255).astype(np.uint8)
def advect(cur, flow, lead, step=5.0):
    h, w = cur.shape; gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    k = lead / step
    return cv2.remap(cur, gx - flow[..., 0] * k, gy - flow[..., 1] * k, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
def flow_dis(prev, cur): return dis.calc(img8(prev), img8(cur), None)
def flow_fb(prev, cur): return cv2.calcOpticalFlowFarneback(img8(prev), img8(cur), None, 0.5, 4, 21, 3, 7, 1.5, 0)
def maxpool2(a): h, w = a.shape; return a[:h//2*2, :w//2*2].reshape(h//2, 2, w//2, 2).max(axis=(1, 3))
def forecast(method, day, i0):
    """returns dict lead -> forecast on the 4.4 km grid, and seconds used"""
    t = time.time()
    if method == 'persist':
        cur = load(day, i0 + 10, 4); out = {L: cur for L in LEADS}
    elif method in ('dis4', 'fb4', 'dis4s'):
        cur = load(day, i0 + 10, 4); step = 5.0
        prev = load(day, i0 + 5, 4) if method != 'dis4s' else load(day, i0, 4)
        if method == 'dis4s': step = 10.0
        fl = (flow_fb if method == 'fb4' else flow_dis)(prev, cur)
        if method == 'dis4s': fl = cv2.GaussianBlur(fl, (0, 0), 4)
        out = {L: advect(cur, fl, L, step) for L in LEADS}
    elif method == 'dis2':
        cur = load(day, i0 + 10, 2); prev = load(day, i0 + 5, 2)
        fl = flow_dis(prev, cur); out = {L: maxpool2(advect(cur, fl, L)) for L in LEADS}
    return out, time.time() - t
def contingency(f, o, thr, mask=None):
    F = f >= thr; O = o >= thr
    if mask is not None: F = F & mask; O = O & mask; valid = mask
    return int((F & O).sum()), int((~F & O).sum()), int((F & ~O).sum()), int(O.sum())
def fss_parts(f, o, thr, n=5):
    Pf = cv2.blur((f >= thr).astype(np.float32), (n, n)); Po = cv2.blur((o >= thr).astype(np.float32), (n, n))
    return float(((Pf - Po) ** 2).sum()), float((Pf ** 2).sum() + (Po ** 2).sum())
if __name__ == '__main__':
    methods = sys.argv[1].split(',')   # usage: nowcast.py persist,dis4,dis2,fb4,dis4s OUT.json [dev|A]
    which = sys.argv[3] if len(sys.argv) > 3 else 'dev'
    days = [dt.date(2025, m, d) for m in range(1, 13) for d in ((8, 22) if which == 'dev' else (15,))]
    W = 625  # column of 105W on the 4.4 km grid (lon -130 .. -60, 0.04 deg)
    res = {}; times = {m: [] for m in methods}
    for day in days:
        for i0 in ISSUES:
            need = [load(day, i0 + 10 + L, 4) for L in LEADS] + [load(day, i0 + 5, 4), load(day, i0 + 10, 4), load(day, i0, 4)]
            if any(x is None for x in need): continue
            for m in methods:
                try: fc, secs = forecast(m, day, i0)
                except Exception as e: print('ERR', m, day, i0, e); continue
                times[m].append(secs)
                for L in LEADS:
                    obs = load(day, i0 + 10 + L, 4); f = fc[L]
                    for reg, sl in (('all', slice(None)), ('west', slice(0, W)), ('east', slice(W, None))):
                        for thr in THR:
                            h, mi, fa, n = contingency(f[:, sl], obs[:, sl], thr); s, r = fss_parts(f[:, sl], obs[:, sl], thr)
                            key = f'{m}|{L}|{reg}|{thr}|{day}'
                            a = res.setdefault(key, [0, 0, 0, 0, 0.0, 0.0])
                            a[0] += h; a[1] += mi; a[2] += fa; a[3] += n; a[4] += s; a[5] += r
        print('done', day, flush=True)
    json.dump({'res': res, 'times': times}, open(sys.argv[2], 'w'))
