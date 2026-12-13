#!/usr/bin/env python3
"""Past snowfall every 6 hours from the NOHRSC 6-hour analyses (RESEARCH.md section 26).

The map's "past 24, 48, 72 hours" use NOHRSC's 24-, 48- and 72-hour snowfall analyses, which end at 00 and 12 UTC only. NOHRSC also issues
6-hour analyses ending every 6 hours. Can a fresher 24-hour map be made from them, and how close is it to NOHRSC's own 24-hour analysis
(which uses more reports, chiefly the daily observer reports, and is the reference here)?

Candidates for the 24 hours ending E (E = 00 or 12 UTC, where the reference exists):
    stale     the 24-hour analysis ending E - 12 h, unchanged (about what the map shows between updates now)
    sum6      the sum of the four 6-hour analyses ending E - 18, E - 12, E - 6 and E
    hybrid    the 24-hour analysis ending E - 12, minus the 6-hour analyses ending E - 30 and E - 24 (the hours before the window), plus those
              ending E - 6 and E, clipped at 0. Live, the newest 24-hour analysis is at most 6 hours old, so only one 6-hour analysis is
              swapped; this test swaps two and so is the harder case.
Scores over the NOHRSC grid cells where the reference or the candidate has at least 0.1 in: mean absolute difference (in), bias (in), and
the share of those cells off by more than 1 in; each with a 95% interval over dates. Nothing is fitted, so the same is reported for the
development and held-out dates.

    python3 snow_6h.py fetch dev|held     -> $WW_DATA/snow6h/sfav2_CONUS_<h>h_<YYYYmmddHH>.nc
    python3 snow_6h.py test [--md OUT]
"""
import os, sys, io, datetime as dt, urllib.request
import numpy as np

WW = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
D = os.path.join(WW, 'snow6h')
NOHRSC = 'https://www.nohrsc.noaa.gov/snowfall_v2/data'
M_IN = 39.3701
WINTER = (1, 2, 3, 4, 10, 11, 12)


def dates(kind):
    out = []
    if kind == 'dev':
        for y, m in [(2025, m) for m in range(1, 13)] + [(2026, m) for m in range(1, 5)]:
            if m in WINTER:
                out += [dt.datetime(y, m, 8), dt.datetime(y, m, 22)]
    else:
        out = [dt.datetime(2025, m, 15) for m in WINTER] + [dt.datetime(2026, m, 15) for m in range(5, 12) if m in WINTER]
    return out


def ends(day):
    return [day.replace(hour=12), day + dt.timedelta(days=1)]          # 12 UTC of the day and 00 UTC of the next


def need(E):
    h = dt.timedelta(hours=1)
    return [(24, E), (24, E - 12 * h), (48, E), (72, E)] + [(6, E - k * h) for k in range(0, 72, 6)] + [(6, E - 72 * h)]


def path(hours, t):
    return os.path.join(D, f'sfav2_CONUS_{hours}h_{t:%Y%m%d%H}.nc')


def fetch(kind):
    os.makedirs(D, exist_ok=True)
    for day in dates(kind):
        for E in ends(day):
            for hours, t in need(E):
                p = path(hours, t)
                if os.path.exists(p):
                    continue
                url = f'{NOHRSC}/{t:%Y%m}/sfav2_CONUS_{hours}h_{t:%Y%m%d%H}.nc'
                try:
                    b = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'weatherwatcher-research'}), timeout=60).read()
                    open(p, 'wb').write(b)
                except Exception as e:
                    print('missing', url, repr(e)[:80])
        print(day.date(), 'done', flush=True)


def read(hours, t):
    import h5py
    f = h5py.File(path(hours, t), 'r')
    v = f['Data'][:].astype(np.float32) * M_IN
    v[v < -1] = np.nan
    return v


def boot(per, f, n=2000, seed=0):
    r = np.random.default_rng(seed); k = len(per)
    vals = [f([per[i] for i in r.integers(0, k, k)]) for _ in range(n)]
    return np.percentile(vals, [2.5, 97.5])


def test(md=None):
    h = dt.timedelta(hours=1)
    L = []
    for kind in ('dev', 'held'):
        rows = {c: [] for c in ('stale', 'sum6', 'hybrid')}      # per case: (sum abs diff, sum diff, n cells, n off by > 1 in)
        cases = 0; long_ = {48: [], 72: []}
        for day in dates(kind):
            for E in ends(day):
                if not all(os.path.exists(path(hh, t)) for hh, t in need(E)):
                    continue
                ref = read(24, E)
                s6 = {k: read(6, E - k * h) for k in range(0, 78, 6)}
                cand = {'stale': read(24, E - 12 * h),
                        'sum6': s6[0] + s6[6] + s6[12] + s6[18],
                        'hybrid': np.maximum(read(24, E - 12 * h) - s6[24] - s6[30] + s6[0] + s6[6], 0)}
                for hh in (48, 72):              # the longer totals: the sum of 8 or 12 six-hour analyses against NOHRSC's own
                    r2, v = read(hh, E), sum(s6[k] for k in range(0, hh, 6))
                    m = np.isfinite(r2) & np.isfinite(v) & ((r2 >= 0.1) | (v >= 0.1)); d = v[m] - r2[m]
                    long_[hh].append((np.abs(d).sum(), d.sum(), m.sum(), (np.abs(d) > 1).sum()))
                cases += 1
                for c, v in cand.items():
                    m = np.isfinite(ref) & np.isfinite(v) & ((ref >= 0.1) | (v >= 0.1))
                    d = v[m] - ref[m]
                    rows[c].append((np.abs(d).sum(), d.sum(), m.sum(), (np.abs(d) > 1).sum()))
        L.append(f'### {"Development" if kind == "dev" else "Held out"}: {cases} cases (00 and 12 UTC), {len(dates(kind))} days\n')
        L.append('| Candidate | Mean absolute difference (in) | Bias (in) | Share off by more than 1 in |')
        L.append('|---|---|---|---|')
        mae = lambda p: sum(x[0] for x in p) / max(1, sum(x[2] for x in p))
        bia = lambda p: sum(x[1] for x in p) / max(1, sum(x[2] for x in p))
        off = lambda p: sum(x[3] for x in p) / max(1, sum(x[2] for x in p))
        for c, per in rows.items():
            if not per:
                continue
            f3 = lambda f, per=per: f'{f(per):.3f} [{boot(per, f)[0]:.3f}, {boot(per, f)[1]:.3f}]'
            L.append(f'| {c} | {f3(mae)} | {f3(bia)} | {f3(off)} |')
        for hh, per in long_.items():
            f3 = lambda f, per=per: f'{f(per):.3f} [{boot(per, f)[0]:.3f}, {boot(per, f)[1]:.3f}]'
            L.append(f'| sum of {hh // 6} six-hour analyses against the {hh}-hour analysis | {f3(mae)} | {f3(bia)} | {f3(off)} |')
        dm = lambda a, b: (lambda p: mae([x[0] for x in p]) - mae([x[1] for x in p]))
        pairs = lambda a, b: list(zip(rows[a], rows[b]))
        for a, b in (('sum6', 'stale'), ('sum6', 'hybrid')):
            P = pairs(a, b); f = dm(a, b); lo, hi = boot(P, f)
            L.append(f'\nMean absolute difference, {a} minus {b}: {f(P):+.3f} in [{lo:+.3f}, {hi:+.3f}]')
        L.append('')
    out = '## Past snowfall from the NOHRSC 6-hour analyses (snow_6h.py)\n\nReference: NOHRSC 24-hour analysis ending at the same time. ' \
          'Cells where the reference or the candidate has at least 0.1 in.\n\n' + '\n'.join(L)
    print(out)
    if md:
        open(md, 'w').write(out + '\n')


if __name__ == '__main__':
    if sys.argv[1] == 'fetch':
        fetch(sys.argv[2])
    elif sys.argv[1] == 'test':
        test(sys.argv[sys.argv.index('--md') + 1] if '--md' in sys.argv else None)
