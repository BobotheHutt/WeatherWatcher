#!/usr/bin/env python3
"""A chance of precipitation for a whole day from the NBM (docs/SYSTEM.md 10.3, option B; RESEARCH.md section 25).

The timeline gives each day a chance that precipitation falls at some time in it, and each hour the chance in that hour. The NBM forecasts
the chance in 1-hour (to 36 hours), 6-hour and 12-hour windows ending every 6 hours, but not for 24 hours. Which way of making a day's chance
from those is right, and is it better than what the timeline does now (the highest official chance among the periods that touch the day)?

Issue time T = 11 UTC (as pipeline/score_pop.py): the NBM run started at 06 UTC, the newest official NDFD 12-hour chances named before T.
Windows (UTC, so that the NBM's windows fit them exactly; 06 UTC is midnight in the Central time zone, 1 AM Eastern, 10 PM Pacific):
    day k (k = 1 to 6)   06 UTC of day D+k to 06 UTC of D+k+1          rest of today (k = 0): 12 UTC of D to 06 UTC of D+1
    night k (k = 0 to 6) 00 to 12 UTC of D+k+1 (6 PM to 6 AM Central)
    hour                 each hour from T+1 to T+25 (NBM 1-hour chances)
Truth at each station: 0.01 inch or more measured in the window (hourly METAR amounts, as score_pop.truth): yes if any hour has it, no if at
least 90% of the hours are reported and none has it, otherwise left out.
Day candidates:
    official   the highest official 12-hour chance among the periods that touch the window (what the timeline does now with the NWS blocks)
    nbm max12  the higher of the NBM's two 12-hour chances that split the window (rest of today: 12 and 6 hours)      nbm max6   the highest of its 6-hour chances
    nbm or     1 - (1 - a)(1 - b) for the two 12-hour chances (as if independent; an upper bound in practice)
    nbm cal    a logistic regression fitted on the development dates only: inputs the logits of the two 12-hour chances, of the highest
               6-hour chance and of "nbm or", and the lead in days
Nights: official 12-hour chance against the NBM's 12-hour chance for the same window (section 24 compared the same two on all periods).
Hours: the NBM 1-hour chance; official baseline: the official 12-hour chance of the period holding the hour (the NWS blocks carry it).
Scores: Brier score, a 95% interval over issue days for each difference, and reliability.

Dates: development, the 8th and 22nd of each month from January 2025 to April 2026 (choices are made here only); held out, the 15th of each
month of 2025 and of May to November 2026 (as section 24).

    python3 pop_day.py fetch dev|held       -> $WW_DATA/popday/YYYYmmdd.npz (forecasts at the stations) and the hourly amounts
    python3 pop_day.py test [--md OUT]
"""
import os, sys, json, math, time, datetime as dt
import concurrent.futures as cf
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
import corrlib as C
import score_pop as SP

WW = os.environ.get('WW_DATA', os.path.join(HERE, '..', 'data'))
D = os.path.join(WW, 'popday'); P01 = os.path.join(WW, 'premise', 'p01')
ST = os.path.join(WW, 'backfill', 'stations.json')
FH_MAX = 174


def dates(kind):
    out = []
    if kind == 'dev':
        for y, m in [(2025, m) for m in range(1, 13)] + [(2026, m) for m in range(1, 5)]:
            out += [dt.datetime(y, m, 8), dt.datetime(y, m, 22)]
    else:
        out = [dt.datetime(2025, m, 15) for m in range(1, 13)] + [dt.datetime(2026, m, 15) for m in range(5, 12)]
    return out


def stations():
    j = json.load(open(ST)); return j['stations'] if isinstance(j, dict) else j


def nbm_day(D0, slat, slon):
    """{(start, end) UTC: values at the stations} for the 1-hour (to 36 h), 6-hour and 12-hour chances of the 06 UTC run"""
    import pygrib
    run = D0.replace(hour=6)
    want = []
    for fh in range(1, FH_MAX + 1):
        w = []
        if fh <= 36: w.append(fh - 1)
        if fh % 6 == 0: w.append(fh - 6)
        if fh % 6 == 0 and fh >= 12: w.append(fh - 12)
        if w: want.append((fh, w))
    idx = {}
    def one(item):
        fh, starts = item; got = {}
        for kind in ('core', 'qmd'):
            url = f'{C.NBM}/blend.{run:%Y%m%d}/06/{kind}/blend.t06z.{kind}.f{fh:03d}.co.grib2'
            try:
                lines = C.http(url + '.idx').decode().splitlines()
            except Exception:
                continue
            for s in starts:
                if (s, fh) in got: continue
                j = next((i for i, l in enumerate(lines) if f':APCP:surface:{s}-{fh} hour acc fcst:prob >0.254:' in l), None)
                if j is None: continue
                a = int(lines[j].split(':')[1]); b = int(lines[j + 1].split(':')[1]) - 1 if j + 1 < len(lines) else ''
                m = pygrib.fromstring(C.http(url, (a, b)))
                if 'i' not in idx:
                    la, lo = m.latlons(); idx['i'] = C.nearest(la, lo, slat, slon)
                got[(s, fh)] = np.asarray(m.values, np.float32).ravel()[idx['i']]
        return got
    # the first file alone, so the station index is made once
    out = {}
    first = one(want[0])
    with cf.ThreadPoolExecutor(8) as ex:
        for g in [first] + list(ex.map(one, want[1:])):
            for (s, fh), v in g.items():
                out[(run + dt.timedelta(hours=s), run + dt.timedelta(hours=fh))] = v
    return out


def fetch(kind):
    os.makedirs(D, exist_ok=True)
    S = stations(); slat = np.array([s['lat'] for s in S]); slon = np.array([s['lon'] for s in S])
    for D0 in dates(kind):
        f = os.path.join(D, f'{D0:%Y%m%d}.npz')
        if not os.path.exists(f):
            t0 = time.time()
            T = D0.replace(hour=11)
            ends = [D0 + dt.timedelta(hours=24 + 12 * k) for k in range(SP.NP)]
            off, used = SP.official(T, ends, slat, slon)
            nb = nbm_day(D0, slat, slon)
            keys = sorted(nb)
            np.savez_compressed(f, off=off, off_ends=np.array([e.isoformat() for e in ends]),
                                nbm=np.array([nb[k] for k in keys]), nbm_win=np.array([[a.isoformat(), b.isoformat()] for a, b in keys]))
            print(f'{D0:%Y-%m-%d}: official {used}, NBM {len(keys)} windows ({time.time() - t0:.0f} s)', flush=True)
        SP.p01_fetch(D0, D0 + dt.timedelta(days=8), S, P01)          # days D to D+7: the last window ends at D+7 12 UTC


# ---- the test ---------------------------------------------------------------------------------------------------------------------
_hours = {}
def hourly(t, n):
    d = t.replace(hour=0)
    if d not in _hours:
        f = os.path.join(P01, f'{d:%Y%m%d}.npz')
        _hours[d] = np.load(f)['p'] if os.path.exists(f) else np.full((24, n), np.nan, np.float32)
    return _hours[d][t.hour]


def truth(a, b, n):
    H = np.array([hourly(a + dt.timedelta(hours=k), n) for k in range(int((b - a).total_seconds() // 3600))])
    yes = (H >= 0.01).any(0); no = (np.isfinite(H).sum(0) >= 0.9 * len(H)) & ~yes
    return np.where(yes, 1.0, np.where(no, 0.0, np.nan))


def logit(p):
    p = np.clip(p, 0.005, 0.995); return np.log(p / (1 - p))


def rows(D0, n):
    """the day, night and hour samples of one issue day: dict kind -> dict of arrays"""
    z = np.load(os.path.join(D, f'{D0:%Y%m%d}.npz'))
    W = {(dt.datetime.fromisoformat(a), dt.datetime.fromisoformat(b)): v / 100 for (a, b), v in zip(z['nbm_win'], z['nbm'])}
    ends = [dt.datetime.fromisoformat(e) for e in z['off_ends']]; off = z['off'] / 100
    offp = lambda e: off[ends.index(e)] if e in ends else np.full(n, np.nan)
    def offmax(a, b):                                       # the official periods that touch [a, b)
        es = [e for e in ends if e - dt.timedelta(hours=12) < b and e > a]
        return np.nanmax(np.array([offp(e) for e in es]), 0) if es else np.full(n, np.nan)
    out = {'day': [], 'night': [], 'hour': []}
    for k in range(0, 7):
        a = D0 + dt.timedelta(days=k, hours=6) if k else D0.replace(hour=12); b = D0 + dt.timedelta(days=k + 1, hours=6)
        # two windows that split the day: 12 and 12 hours (the rest of today, 18 hours: 12 and the last 6)
        h12 = [W.get((a, a + dt.timedelta(hours=12))), W.get((a + dt.timedelta(hours=12), b))]
        h6 = [W.get((x, x + dt.timedelta(hours=6))) for x in [a + dt.timedelta(hours=6 * j) for j in range(int((b - a).total_seconds() // 21600))]]
        if any(v is None for v in h12 + h6):
            continue
        x1, x2 = h12; m6 = np.max(np.array(h6), 0); orr = 1 - (1 - x1) * (1 - x2)
        out['day'].append(dict(y=truth(a, b, n), off=offmax(a, b), max12=np.maximum(x1, x2), max6=m6, orr=orr,
                               X=np.column_stack([logit(x1), logit(x2), logit(m6), logit(orr), np.full(n, k, float)]), lead=np.full(n, k), day=np.full(n, D0.toordinal())))
    for k in range(0, 7):
        a = D0 + dt.timedelta(days=k + 1); b = a + dt.timedelta(hours=12)
        v = W.get((a, b))
        if v is None: continue
        out['night'].append(dict(y=truth(a, b, n), off=offp(b), nbm=v, lead=np.full(n, k), day=np.full(n, D0.toordinal())))
    for k in range(1, 168):                                 # each hour from 12 UTC of D (lead 1) to day 7
        a = D0 + dt.timedelta(hours=11 + k); b = a + dt.timedelta(hours=1)
        a6 = a.replace(hour=a.hour // 6 * 6); p6 = W.get((a6, a6 + dt.timedelta(hours=6)))
        if p6 is None: continue
        v = W.get((a, b)); e = next((e for e in ends if e - dt.timedelta(hours=12) <= a < e), None)
        out['hour'].append(dict(y=truth(a, b, n), off=offp(e) if e else np.full(n, np.nan), nbm=v if v is not None else np.full(n, np.nan),
                                p6=p6, lead=np.full(n, k), day=np.full(n, D0.toordinal())))
    cat = lambda L: {key: np.concatenate([r[key] for r in L]) for key in L[0]} if L else None
    return {kk: cat(v) for kk, v in out.items()}


def gather(kind, n):
    parts = [rows(D0, n) for D0 in dates(kind) if os.path.exists(os.path.join(D, f'{D0:%Y%m%d}.npz'))]
    return {kk: {key: np.concatenate([p[kk][key] for p in parts if p[kk]]) for key in parts[0][kk]} for kk in ('day', 'night', 'hour')}


def boot(day, a, b, n=2000):
    """mean of a - b with a 95% interval over issue days"""
    u = np.unique(day); ix = {d: np.where(day == d)[0] for d in u}
    S = np.array([[a[ix[d]].sum(), b[ix[d]].sum(), len(ix[d])] for d in u])
    f = lambda Q: (Q[:, 0].sum() - Q[:, 1].sum()) / Q[:, 2].sum()
    rng = np.random.default_rng(0)
    s = [f(S[rng.integers(0, len(u), len(u))]) for _ in range(n)]
    return f(S), np.percentile(s, 2.5), np.percentile(s, 97.5)


def reliab(p, y):
    b = np.array([0, .05, .15, .25, .35, .45, .55, .65, .75, .85, .95, 1.01]); out = []
    for lo, hi in zip(b[:-1], b[1:]):
        m = (p >= lo) & (p < hi)
        if m.sum() >= 200: out.append(f'{100 * lo:.0f}-{100 * hi - 1:.0f}%: {100 * y[m].mean():.0f}% ({m.sum()})')
    return '; '.join(out)


def test(md=None):
    from sklearn.linear_model import LogisticRegression
    n = len(stations()); L = []
    say = lambda s='': (print(s, flush=True), L.append(s))
    dev, held = gather('dev', n), gather('held', n)
    d = dev['day']; ok = np.isfinite(d['y']) & np.all(np.isfinite(d['X']), 1)
    cal = LogisticRegression(C=1.0, max_iter=1000).fit(d['X'][ok], d['y'][ok])
    h = dev['hour']; okh = np.isfinite(h['y']) & np.isfinite(h['p6'])
    h6 = LogisticRegression(max_iter=1000).fit(logit(h['p6'][okh])[:, None], h['y'][okh])
    say(f"Hour from the 6-hour chance, fitted on {okh.sum()} development station-hours: coefficient {h6.coef_[0][0]:.3f}, intercept {h6.intercept_[0]:.3f}")
    say(f"Calibration fitted on {ok.sum()} development station-days ({len(np.unique(d['day']))} issue days); coefficients "
        f"{np.round(cal.coef_[0], 3).tolist()}, intercept {cal.intercept_[0]:.3f}")
    for name, S in (('Development', dev), ('Held out', held)):
        d = S['day']; ok = np.isfinite(d['y']) & np.isfinite(d['off']) & np.all(np.isfinite(d['X']), 1)
        d = {k: v[ok] for k, v in d.items()}; d['cal'] = cal.predict_proba(d['X'])[:, 1]
        say(); say(f'### {name}: day chance, {ok.sum()} station-days, {len(np.unique(d["day"]))} issue days, frequency {100 * d["y"].mean():.0f}%'); say()
        say('| Lead | Rows | Official | NBM max 12 h | NBM max 6 h | NBM or | NBM calibrated | Calibrated minus official | Calibrated minus NBM max 12 h |')
        say('|---|---|---|---|---|---|---|---|---|')
        for k in list(range(7)) + ['all']:
            m = d['lead'] == k if k != 'all' else np.ones(len(d['y']), bool)
            bs = {c: (d[c][m] - d['y'][m]) ** 2 for c in ('off', 'max12', 'max6', 'orr', 'cal')}
            v1, v2 = boot(d['day'][m], bs['cal'], bs['off']), boot(d['day'][m], bs['cal'], bs['max12'])
            lab = 'rest of today' if k == 0 else (f'day {k}' if k != 'all' else 'all')
            say(f"| {lab} | {m.sum()} | " + ' | '.join(f'{bs[c].mean():.4f}' for c in ('off', 'max12', 'max6', 'orr', 'cal')) +
                f' | {v1[0]:+.4f} [{v1[1]:+.4f}, {v1[2]:+.4f}] | {v2[0]:+.4f} [{v2[1]:+.4f}, {v2[2]:+.4f}] |')
        say(); say('Reliability, all leads (forecast range: observed frequency (rows)):')
        for c, lab in (('off', 'official'), ('max12', 'NBM max 12 h'), ('orr', 'NBM or'), ('cal', 'NBM calibrated')):
            say(f'- {lab}: {reliab(d[c], d["y"])}')
        for kk, lab in (('night', 'night (00 to 12 UTC)'), ('hour', 'hour, where the NBM has a 1-hour chance')):
            x = S[kk]; ok = np.isfinite(x['y']) & np.isfinite(x['off']) & np.isfinite(x['nbm'])
            x = {k: v[ok] for k, v in x.items()}
            bo, bn = (x['off'] - x['y']) ** 2, (x['nbm'] - x['y']) ** 2; v = boot(x['day'], bn, bo)
            say(); say(f'{name}, {lab}: {ok.sum()} rows, frequency {100 * x["y"].mean():.1f}%; Brier official {bo.mean():.4f}, NBM {bn.mean():.4f}; '
                       f'NBM minus official {v[0]:+.4f} [{v[1]:+.4f}, {v[2]:+.4f}]')
            say(f'- NBM reliability: {reliab(x["nbm"], x["y"])}')
        # hours beyond the NBM's 1-hour windows: the 6-hour chance of the hour's window turned into a chance for one hour
        x = S['hour']; ok = np.isfinite(x['y']) & np.isfinite(x['off']) & np.isfinite(x['p6'])
        x = {k: v[ok] for k, v in x.items()}; x['h6'] = h6.predict_proba(logit(x['p6'])[:, None])[:, 1]
        for lab, m in (('where the NBM has a 1-hour chance', np.isfinite(x['nbm'])), ('beyond it', ~np.isfinite(x['nbm']))):
            if m.sum() == 0: continue
            bo, bc = (x['off'][m] - x['y'][m]) ** 2, (x['h6'][m] - x['y'][m]) ** 2; v = boot(x['day'][m], bc, bo)
            line = (f'{name}, hour from the 6-hour chance, {lab}: {m.sum()} rows, frequency {100 * x["y"][m].mean():.1f}%; Brier official block '
                    f'{bo.mean():.4f}, from 6 hours {bc.mean():.4f}; minus official {v[0]:+.4f} [{v[1]:+.4f}, {v[2]:+.4f}]')
            if lab.startswith('where'):
                bn = (x['nbm'][m] - x['y'][m]) ** 2; line += f'; NBM 1-hour {bn.mean():.4f}; mean chance 1-hour {100 * x["nbm"][m].mean():.1f}%, from 6 hours {100 * x["h6"][m].mean():.1f}%'
            say(); say(line); say(f'- reliability: {reliab(x["h6"][m], x["y"][m])}')
    if md:
        open(md, 'w').write('## Chance of precipitation for a day from the NBM (pop_day.py)\n\n' + '\n'.join(L) + '\n')


if __name__ == '__main__':
    if sys.argv[1] == 'fetch':
        fetch(sys.argv[2])
    elif sys.argv[1] == 'test':
        test(sys.argv[sys.argv.index('--md') + 1] if '--md' in sys.argv else None)
