"""T10: the chance of precipitation for the rest of today with the radar hours (REDESIGN section 3 rule 4, section 5 T10; RESEARCH.md 37).

Question: the page's day chance is RESEARCH 25's NBM day chance (worker/timeline.js popPeriod on the NBM windows, never below the day's
highest hourly chance). Rule 4 adds the radar hours: each hour to 5 hours after the issue that is drawn wet counts at how often such an hour
turns out wet, each dry one at its fitted chance (RESEARCH 34 for H+1, 36 for H+2 to H+5). Is a day chance that combines the two better on
held-out dates than the NBM day chance alone?

Window: "rest of today" from the issue to 06 UTC (as RESEARCH 25: midnight Central); issues of t3.py (every 2 hours on the 8th, 22nd and 15th,
May to November 2026). Truth: 0.01 in or more in any hour from the issue's hour to the window's end (t3.py hourly amounts; no if 90% of the
hours are reported and none has it, otherwise left out).

Baseline at each issue: the NBM run the live timeline has then (pipeline/pop.py publishes the 00, 06, 12 and 18 UTC runs at 03, 09, 15 and 21
UTC): popPeriod on its 6- and 12-hour windows over the window's hours rounded to 6-hour boundaries, and the larger of that and the highest
hourly chance in the window (the NBM 1-hour chance, to 36 hours).

Radar hours (stored runs only): now (the step at 0 minutes drawn wet), the rest of the issue's hour (any forecast step wet), and H+1 to H+5
inside the window and within 330 minutes: drawn wet (any step 0.5 or more; to 120 minutes the stored station steps, after that A3 50 from the
stored fields), or drawn dry with the fitted chance (results/t3.json.gz covered-hour fit for H+1, results/t3b.json.gz for H+2 to H+5).
Candidates, fitted on development dates only:
  rate      a wet hour's chance: the share of wet-drawn hours measured wet, by hour (development dates)
  R         1 - product over the radar hours of (1 - p), p = rate for a wet hour, the fitted chance for a dry one
  fit       logistic regression on logit(baseline), logit(R), now wet, rest-of-hour wet, the share of the window the radar hours cover, and
            that share times logit(baseline)
  max       the larger of the baseline and R (REDESIGN rule 4's fallback)
  now100    as fit, but 100% when the step at 0 minutes is wet (rule 2's "now is certain")
Every candidate is shown never below the highest hour inside the window (the baseline's hourly chances and the radar hours' p), as the page
must. Scored once on the held-out dates: Brier score, 95% intervals by resampling dates, reliability.

    python3 t10.py fetch          -> $WW_DATA/t10/nbm_<run>.npz (the NBM 1-, 6- and 12-hour chances at the stations, fh 1 to 36)
    python3 t10.py sample [N]     -> $WW_DATA/t10/run_<issue>.npz
    python3 t10.py score          -> results/t10.json
"""
import sys, os, json, glob, math, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
import t3, t9, t3b
import transition as X

OUT = f'{t3.DATA}/t10'
POP_FIT = {'h6': (0.8574, -1.7989), 'day': ([0.1123, 0.0397, 0.42, 0.315, 0.0427], -0.2883)}   # worker/timeline.js
FH = 36


def runs_for(d):
    base = dt.datetime(d.year, d.month, d.day)
    return [base - dt.timedelta(hours=6)] + [base + dt.timedelta(hours=h) for h in (0, 6, 12, 18)]


def run_at(t0):
    """the NBM run the live timeline holds at t0 (published 3 hours after it starts, plus about 15 minutes)"""
    r = t0 - dt.timedelta(hours=3, minutes=15)
    return r.replace(hour=r.hour // 6 * 6, minute=0, second=0, microsecond=0)


def fetch_run(run):
    import corrlib as C, pygrib
    os.makedirs(OUT, exist_ok=True); fn = f'{OUT}/nbm_{run:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return run, 'cached'
    st = t3.stations(); slat = np.array([s['lat'] for s in st]); slon = np.array([s['lon'] for s in st])
    idx = {}
    def one(fh):
        url = f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{fh:03d}.co.grib2'
        lines = C.http(url + '.idx').decode().splitlines(); got = {}
        for s in [fh - 1] + ([fh - 6] if fh % 6 == 0 else []) + ([fh - 12] if fh % 6 == 0 and fh >= 12 else []):
            j = next((i for i, l in enumerate(lines) if f':APCP:surface:{s}-{fh} hour acc fcst:prob >0.254:' in l), None)
            if j is None:
                continue
            a = int(lines[j].split(':')[1]); b = int(lines[j + 1].split(':')[1]) - 1 if j + 1 < len(lines) else None
            m = pygrib.fromstring(C.http(url, (a, b)))
            if 'i' not in idx:
                la, lo = m.latlons(); idx['i'] = C.nearest(la, lo, slat, slon)
            got[(s, fh)] = np.ma.filled(np.ma.asarray(m.values, np.float32), np.nan).ravel()[idx['i']] / 100.0
        return got
    out = dict(one(1))
    with cf.ThreadPoolExecutor(8) as ex:
        for g in ex.map(one, range(2, FH + 1)):
            out.update(g)
    keys = sorted(out)
    np.savez_compressed(fn + '.tmp.npz', win=np.array(keys, np.int16), v=np.array([out[k] for k in keys], np.float32))
    os.replace(fn + '.tmp.npz', fn)
    return run, f'ok {len(keys)} windows'


def lg(p):
    q = np.clip(p, 0.005, 0.995); return np.log(q / (1 - q))


def sig(z):
    return 1 / (1 + np.exp(-z))


def baseline(t0, end):
    """the page's day chance at the stations (2425) for the hours from t0's hour to end, and the highest hourly chance there"""
    run = run_at(t0); z = np.load(f'{OUT}/nbm_{run:%Y%m%d%H}.npz')
    W = {(int(a), int(b)): v for (a, b), v in zip(z['win'], z['v'])}
    h0 = t0.replace(minute=0, second=0, microsecond=0)
    hrs = [h0 + dt.timedelta(hours=k) for k in range(int((end - h0).total_seconds() // 3600))]
    off = lambda t: int(round((t - run).total_seconds() / 3600))
    hourly = []
    for h in hrs:
        a = off(h)
        if (a, a + 1) in W:
            hourly.append(W[(a, a + 1)])
        else:
            a6 = a // 6 * 6
            if (a6, a6 + 6) in W:
                c, i = POP_FIT['h6']; hourly.append(sig(c * lg(W[(a6, a6 + 6)]) + i))
    hmax = np.max(np.stack(hourly), 0) if hourly else None
    r6 = lambda x: int(math.floor(x / 6 + 0.5)) * 6                   # Math.round
    s, e = r6(off(hrs[0])), r6(off(hrs[-1]) + 1); n = e - s
    if n in (6, 12):
        per = W.get((s, s + n))
    elif n in (18, 24):
        x1, x2 = W.get((s, s + 12)), W.get((s + 12, s + n)); six = [W.get((s + 6 * k, s + 6 * k + 6)) for k in range(n // 6)]
        if x1 is None or x2 is None or any(v is None for v in six):
            per = None
        else:
            c, i = POP_FIT['day']; m6 = np.max(np.stack(six), 0); orr = 1 - (1 - x1) * (1 - x2)
            lead = 0                                                  # rest of today
            per = sig(c[0] * lg(x1) + c[1] * lg(x2) + c[2] * lg(m6) + c[3] * lg(orr) + c[4] * lead + i)
    else:
        per = None
    if per is None or hmax is None:
        return None
    return np.maximum(per, hmax), hmax


def day_end(t0):
    e = t0.replace(hour=6, minute=0, second=0, microsecond=0)
    return e if t0 < e else e + dt.timedelta(days=1)


def sample(fn):
    from scipy.ndimage import maximum_filter
    at = os.path.basename(fn)[:-4]; out = f'{OUT}/run_{at}.npz'
    if os.path.exists(out):
        return at, 'cached'
    try:
        z = np.load(fn); R9 = np.load(f'{t9.OUT}/run_{at}.npz'); T3 = np.load(f'{t3.OUT}/run_{at}.npz')
        t0 = dt.datetime.fromisoformat(str(z['issued'])); end = day_end(t0)
        b = baseline(t0, end)
        if b is None:
            return at, 'no baseline (window)'
        base, hmax = b
        ok = (z['v0'] > 0) & z['valid']; idx = np.flatnonzero(ok.ravel())
        v = np.zeros((len(X.T),) + ok.shape, np.float32)
        for i, L in enumerate(X.VLEADS):
            v[X.fi(L)] = t3b.code_val(z['v'][i])
        m = X.a3(X.p2(v, z['c'].astype(np.float32) / 100, idx), ok)
        ids = [s['id'] for s in t3.stations()]; pos = {s: i for i, s in enumerate(ids)}
        sid = [str(s) for s in z['sid']]; sel = np.array([pos[s] for s in sid]); sy, sx = z['sy'].astype(int), z['sx'].astype(int)
        okst = ok[sy, sx]
        h1 = t0.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
        at_c = R9['at'][:, sel]
        now_wet = at_c[0] >= 11
        rest = [s for s in range(5, int((h1 - t0).total_seconds() // 60) + 1, 5) if s % 5 == 0]
        rest_wet = (at_c[[s // 5 for s in rest]] >= 11).any(0) if rest else np.zeros(len(sid), bool)
        w3 = json.load(open(f'{t3.RES}/t3.json')) if os.path.exists(f'{t3.RES}/t3.json') else None
        import gzip
        if w3 is None:
            w3 = json.load(gzip.open(f'{t3.RES}/t3.json.gz'))
        w3b = json.load(gzip.open(f'{t3.RES}/t3b.json.gz')) if not os.path.exists(f'{t3.RES}/t3b.json') else json.load(open(f'{t3.RES}/t3b.json'))
        H = np.full((5, len(sid)), np.nan, np.float32)            # per hour: 1 drawn wet, else the fitted chance; NaN not usable
        WETH = np.zeros((5, len(sid)), bool)
        for k in range(5):
            hs = h1 + dt.timedelta(hours=k); a = (hs - t0).total_seconds() / 60
            if hs + dt.timedelta(hours=1) > end or a + 55 > 330:
                continue
            steps = [s for s in range(0, 331, 5) if a <= s < a + 60]
            lo = [s for s in steps if s <= 120]; hi = [s for s in steps if s > 120]
            val = np.zeros(len(sid), np.float32); cov = np.ones(len(sid), bool); f = np.zeros((4, len(sid)), np.float32)
            if lo:
                cds = at_c[[s // 5 for s in lo]]; val = np.maximum(val, t3b.code_val(cds).max(0)); cov &= (cds > 0).all(0)
                f = np.maximum(f, t3b.code_val(R9[f'r{k}'][:, sel]))
            if hi:
                mx = np.max(np.stack([m[X.fi(s)] for s in hi]), 0); val = np.maximum(val, mx[sy, sx]); cov &= okst
                f = np.maximum(f, np.stack([(maximum_filter(mx, 2 * r + 1) if r else mx)[sy, sx] for r in t3b.RADII]))
            wet = cov & (val >= 0.5); WETH[k] = wet
            if k == 0:                                             # RESEARCH 34's covered-hour fit, from the stored T3 rows
                Tm = np.column_stack([np.zeros(len(sid)), np.zeros(len(sid)), T3['p0'][sel], T3['f0'][:, sel].T, T3['up0'][sel],
                                      np.full(len(sid), float(T3['c0']))])
                pdry = t3.predict(np.array(w3['coef']), t3.design(Tm))
                usable = cov & np.isfinite(T3['p0'][sel])
            else:
                up = np.zeros(len(sid), np.float32)
                for j in range(0, k + 1):
                    if f'r{j}' in R9.files:
                        up = np.maximum(up, t3b.code_val(R9[f'r{j}'][3, sel]))
                hi_all = [s for s in range(125, int(a) + 60, 5) if s <= 330 and s >= (h1 - t0).total_seconds() / 60]
                if hi_all:
                    up = np.maximum(up, maximum_filter(np.max(np.stack([m[X.fi(s)] for s in hi_all]), 0), 25)[sy, sx])
                up = np.maximum(up, f[3])
                nbm = R9['nst'][k][sel] if k < R9['nst'].shape[0] else z['c'][X.fi(int(round((a + 30) / 5) * 5))][sy, sx] / 100.0
                Tm = np.column_stack([np.full(len(sid), k), np.full(len(sid), k), nbm, f.T, up])
                pdry = t3.predict(np.array(w3b['coef']), t3b.design(Tm))
                usable = cov & np.isfinite(nbm)
            H[k] = np.where(usable, np.where(wet, 1.0, pdry), np.nan)
        # truth: the window and each radar hour
        A = np.load(f'{t3.OUT}/amt_{t0:%Y%m%d}.npz'); ta = dt.datetime.fromisoformat(str(A['t0'])); amt = A['amt']
        h0 = t0.replace(minute=0, second=0, microsecond=0)
        rows = [round((h0 + dt.timedelta(hours=j + 1) - ta).total_seconds() / 3600) for j in range(int((end - h0).total_seconds() // 3600))]
        Y = np.stack([amt[r][sel] if 0 <= r < amt.shape[0] else np.full(len(sid), np.nan) for r in rows]).astype(np.float32)
        yes = (Y >= 0.01).any(0); no = (np.isfinite(Y).sum(0) >= 0.9 * len(Y)) & ~yes
        yday = np.where(yes, 1.0, np.where(no, 0.0, np.nan)).astype(np.float32)
        yh = np.stack([amt[round((h1 + dt.timedelta(hours=k + 1) - ta).total_seconds() / 3600)][sel] for k in range(5)]).astype(np.float32)
        np.savez_compressed(out, base=base[sel], hmax=hmax[sel], now=now_wet & okst, rest=rest_wet & okst, H=H, wet=WETH, yday=yday, yh=yh,
                            nhours=np.int16(len(rows)), okst=okst)
        return at, 'ok'
    except Exception as e:
        import traceback
        return at, f'FAIL {e} {traceback.format_exc()[-400:]}'


# ---- scoring ------------------------------------------------------------------------------------------------------------
def load(part):
    out = []
    for fn in sorted(glob.glob(f'{OUT}/run_*.npz')):
        d = dt.datetime.strptime(os.path.basename(fn)[4:12], '%Y%m%d').date()
        if (part == 'dev') != (d in t3.DEV):
            continue
        out.append((d.toordinal(), dict(np.load(fn))))
    return out


def rates(runs):
    """share of wet-drawn hours measured wet (0.01 in), per hour H+1 ... H+5"""
    n = np.zeros(5); y = np.zeros(5)
    for _, r in runs:
        for k in range(5):
            g = r['wet'][k] & np.isfinite(r['yh'][k]) & np.isfinite(r['H'][k])
            n[k] += g.sum(); y[k] += (r['yh'][k][g] >= 0.01).sum()
    return y / np.maximum(n, 1), n


def table(runs, rate):
    rows = []
    for di, r in runs:
        H = r['H'].copy()
        for k in range(5):
            H[k] = np.where(r['wet'][k], rate[k], H[k])
        Hm = np.where(np.isfinite(H), H, 0.0)
        R = 1 - np.prod(1 - Hm, 0)
        share = np.isfinite(H).sum(0) / max(int(r['nhours']), 1)
        hmax_all = np.maximum(r['hmax'], Hm.max(0))
        g = np.isfinite(r['yday']) & np.isfinite(r['base']) & r['okst']
        rows.append(np.column_stack([np.full(g.sum(), di), r['base'][g], R[g], r['now'][g], r['rest'][g], share[g], hmax_all[g], r['yday'][g]]))
    T = np.concatenate(rows); _, T[:, 0] = np.unique(T[:, 0], return_inverse=True)
    return T


def design(T):
    lb, lr = lg(T[:, 1]), lg(T[:, 2])
    return np.column_stack([lb, lr, T[:, 3], T[:, 4], T[:, 5], T[:, 5] * lb])


def score():
    dev, held = load('dev'), load('held')
    rate, nrate = rates(dev)
    Td, Th = table(dev, rate), table(held, rate)
    w = t3.fit(design(Td), Td[:, 7])
    y = Th[:, 7]; di = Th[:, 0].astype(int)
    floor = Th[:, 6]
    cand = {'baseline': Th[:, 1],
            'fit': np.maximum(t3.predict(w, design(Th)), floor),
            'max': np.maximum(np.maximum(Th[:, 1], Th[:, 2]), floor),
            'now100': np.where(Th[:, 3] > 0, 1.0, np.maximum(t3.predict(w, design(Th)), floor))}
    res = {'rate_wet_hour_dev': [round(float(x), 4) for x in rate], 'wet_hours_dev': [int(x) for x in nrate], 'coef': [round(float(x), 4) for x in w],
           'rows_dev': int(len(Td)), 'rows_held': int(len(Th)), 'base_rate_held': round(float(y.mean()), 4)}
    for k, p in cand.items():
        res[k] = {'brier': round(float(np.mean((p - y) ** 2)), 5), 'reliability': t3.reliab(p, y)}
        if k != 'baseline':
            res[k]['minus_baseline'] = t3.boot(di, p, cand['baseline'], y)
    for name, m in (('now wet', Th[:, 3] > 0), ('radar part covers half or more', Th[:, 5] >= 0.5), ('radar part covers under half', Th[:, 5] < 0.5)):
        res[name] = {'rows': int(m.sum()), 'base_rate': round(float(y[m].mean()), 4)}
        for k, p in cand.items():
            res[name][k] = round(float(np.mean((p[m] - y[m]) ** 2)), 5)
        res[name]['fit-baseline'] = t3.boot(di[m], cand['fit'][m], cand['baseline'][m], y[m])
    os.makedirs(t3.RES, exist_ok=True)
    json.dump(res, open(f'{t3.RES}/t10.json', 'w'), indent=1)
    print(json.dumps({k: ({x: v[x] for x in v if x != 'reliability'} if isinstance(v, dict) else v) for k, v in res.items()}, indent=1))


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    if sys.argv[1] == 'fetch':
        rs = sorted({run_at(t) for d in t3.DEV + t3.HELD for t in t3.issues(d)})
        for i, r in enumerate(rs):
            print(i + 1, len(rs), *fetch_run(r), flush=True)
    elif sys.argv[1] == 'sample':
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
        files = sorted(f for p in ('dev', 'held') for f in glob.glob(f'{t3b.FDIR}/{p}/*.npz') if not f.endswith('_o.npz') and 'tmp' not in f)
        if len(sys.argv) > 3:
            files = files[:int(sys.argv[3])]
        with cf.ProcessPoolExecutor(n) as ex:
            for i, (at, s) in enumerate(ex.map(sample, files)):
                print(i + 1, len(files), at, s, flush=True)
    elif sys.argv[1] == 'score':
        score()
