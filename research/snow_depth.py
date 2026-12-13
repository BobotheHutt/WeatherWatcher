#!/usr/bin/env python3
"""Snow on the ground, kept current: SNODAS plus the new snowfall since (RESEARCH.md section 27).

The map's snow on the ground is SNODAS (NOHRSC), a daily analysis for 06 UTC that NSIDC publishes about 8 hours later, so in the morning
it is about a day behind: snow that fell overnight is missing. Does adding the NOHRSC 6-hour snowfall analyses since 06 UTC, times a
settling factor (new snow settles and compacts), give a better depth than SNODAS alone?

Truth: the daily snow depth reports (ACIS: cooperative observers, CoCoRaHS, first-order stations) on day D+1, observed in the morning
(about 12 to 15 UTC). At that time the map shows SNODAS for 06 UTC of day D (the one for D+1 appears about 14 UTC).
    snodas      SNODAS depth for 06 UTC of day D at the station (the cell holding it)
    plus k      snodas + k x the NOHRSC snowfall of the five 6-hour analyses from 06 UTC of D to 12 UTC of D+1; k fitted on the
                development dates only (the 8th and 22nd), also shown with k = 1
    next        SNODAS for 06 UTC of D+1 (for reference: the analysis that replaces it later that morning)
Scores: mean absolute difference and bias (in) at the stations reporting a depth where the truth or a candidate is above 0, and
separately at the stations where the new snowfall is at least 1 in (where the candidates differ); 95% intervals over days.
Held-out dates: the 15th of the winter months of 2025 and of November 2026.

    python3 snow_depth.py fetch dev|held     -> $WW_DATA/snowdepth/YYYYmmdd.npz (stations, truth, SNODAS and new snowfall at them)
    python3 snow_depth.py test [--md OUT]
"""
import os, sys, io, re, gzip, json, tarfile, datetime as dt, urllib.request
import concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WW = os.environ.get('WW_DATA', os.path.join(HERE, '..', 'data'))
D = os.path.join(WW, 'snowdepth')
NOHRSC = 'https://www.nohrsc.noaa.gov/snowfall_v2/data'
NSIDC = 'https://noaadata.apps.nsidc.org/NOAA/G02158/masked'
M_IN = 39.3701
UA = {'User-Agent': 'weatherwatcher-research'}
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


def http(url, data=None, tries=3, timeout=300):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={**UA, **({'Content-Type': 'application/json'} if data else {})})
            return urllib.request.urlopen(req, timeout=timeout).read()
        except Exception:
            if k == tries - 1:
                raise


def truth(day):
    """(lat, lon, depth in) of the stations reporting a snow depth on `day` (ACIS, 48 states)"""
    q = {'bbox': '-125,24,-66,50', 'sdate': f'{day:%Y-%m-%d}', 'edate': f'{day:%Y-%m-%d}', 'elems': [{'name': 'snwd'}], 'meta': ['ll']}
    j = json.loads(http('https://data.rcc-acis.org/MultiStnData', json.dumps(q).encode()))
    la, lo, v = [], [], []
    for r in j.get('data', []):
        x = r['data'][0] if isinstance(r['data'][0], str) else r['data'][0][0]
        ll = r.get('meta', {}).get('ll')
        if not ll or x in ('M', 'S', '') or x.endswith('A'):
            continue
        try:
            d = 0.0 if x == 'T' else float(x)
        except ValueError:
            continue
        la.append(ll[1]); lo.append(ll[0]); v.append(d)
    return np.array(la), np.array(lo), np.array(v, np.float32)


def snodas(day, la, lo):
    """SNODAS depth (in) at the points for 06 UTC of `day` (NaN outside the data)"""
    url = f'{NSIDC}/{day:%Y}/{day:%m_%b}/SNODAS_{day:%Y%m%d}.tar'
    tf = tarfile.open(fileobj=io.BytesIO(http(url)))
    mem = {m.name: m for m in tf.getmembers()}
    dat = next(n for n in mem if '11036tS__T0001TTNATS' in n and n.endswith('.dat.gz'))
    hdr = gzip.decompress(tf.extractfile(mem[dat.replace('.dat.gz', '.txt.gz')]).read()).decode(errors='replace')
    g = lambda k: float(re.search(k + r':\s*([-\d.]+)', hdr).group(1))
    ncol, nrow = int(g('Number of columns')), int(g('Number of rows'))
    x0, x1, y0, y1 = g('Minimum x-axis coordinate'), g('Maximum x-axis coordinate'), g('Minimum y-axis coordinate'), g('Maximum y-axis coordinate')
    a = np.frombuffer(gzip.decompress(tf.extractfile(mem[dat]).read()), '>i2').reshape(nrow, ncol).astype(np.float32)
    a[a == -9999] = np.nan
    i = np.floor((y1 - la) / ((y1 - y0) / nrow)).astype(int); j = np.floor((lo - x0) / ((x1 - x0) / ncol)).astype(int)
    ok = (i >= 0) & (i < nrow) & (j >= 0) & (j < ncol)
    out = np.full(la.shape, np.nan, np.float32); out[ok] = a[i[ok], j[ok]] / 1000 * M_IN
    return out


def six(t, la, lo):
    """NOHRSC 6-hour snowfall (in) ending at t, at the points"""
    import h5py
    f = h5py.File(io.BytesIO(http(f'{NOHRSC}/{t:%Y%m}/sfav2_CONUS_6h_{t:%Y%m%d%H}.nc')), 'r')
    v = f['Data'][:].astype(np.float32); lat = f['lat'][:]; lon = f['lon'][:]
    v[v < -1] = np.nan
    i = np.rint((la - lat[0]) / (lat[1] - lat[0])).astype(int); j = np.rint((lo - lon[0]) / (lon[1] - lon[0])).astype(int)
    ok = (i >= 0) & (i < v.shape[0]) & (j >= 0) & (j < v.shape[1])
    out = np.full(la.shape, np.nan, np.float32); out[ok] = v[i[ok], j[ok]] * M_IN
    return out


def one(day):
    p = os.path.join(D, f'{day:%Y%m%d}.npz')
    if os.path.exists(p):
        return day, 'have'
    nxt = day + dt.timedelta(days=1)
    la, lo, tr = truth(nxt)
    s0, s1 = snodas(day, la, lo), snodas(nxt, la, lo)
    t0 = day.replace(hour=6)
    new = sum(six(t0 + dt.timedelta(hours=6 * k), la, lo) for k in range(1, 6))          # 06 UTC of D to 12 UTC of D+1
    np.savez_compressed(p, lat=la, lon=lo, truth=tr, snodas=s0, snodas_next=s1, new=new)
    return day, len(la)


def fetch(kind):
    os.makedirs(D, exist_ok=True)
    with cf.ThreadPoolExecutor(3) as ex:
        for f in cf.as_completed([ex.submit(one, d) for d in dates(kind)]):
            try:
                print(*f.result(), flush=True)
            except Exception as e:
                print('failed', repr(e)[:160], flush=True)


def boot(per, f, n=2000, seed=0):
    r = np.random.default_rng(seed); k = len(per)
    return np.percentile([f([per[i] for i in r.integers(0, k, k)]) for _ in range(n)], [2.5, 97.5])


def load(kind):
    out = []
    for d in dates(kind):
        p = os.path.join(D, f'{d:%Y%m%d}.npz')
        if os.path.exists(p):
            z = np.load(p); m = np.isfinite(z['snodas']) & np.isfinite(z['new']) & np.isfinite(z['truth'])
            out.append({k: z[k][m] for k in ('truth', 'snodas', 'snodas_next', 'new')})
    return out


def scores(days, cands, sub=None):
    """per day: {candidate: (sum abs, sum diff, n)} over the stations where the truth or any candidate is above 0 (and `sub`)"""
    per = []
    for z in days:
        vals = {c: f(z) for c, f in cands.items()}
        m = (z['truth'] > 0) | np.any([v > 0 for v in vals.values()], axis=0)
        m &= np.all([np.isfinite(v) for v in vals.values()], axis=0)
        if sub is not None:
            m &= sub(z)
        per.append({c: (np.abs(v[m] - z['truth'][m]).sum(), (v[m] - z['truth'][m]).sum(), m.sum()) for c, v in vals.items()})
    return per


def test(md=None):
    dev, held = load('dev'), load('held')
    # the settling factor, on the development dates only: the k that minimizes the mean absolute difference
    ks = np.round(np.arange(0.2, 1.21, 0.05), 2)
    err = [sum(np.abs(z['snodas'] + k * z['new'] - z['truth']).sum() for z in dev) for k in ks]
    k = float(ks[int(np.argmin(err))])
    cands = {'snodas': lambda z: z['snodas'], f'plus {k:g} x new': lambda z: z['snodas'] + k * z['new'],
             'plus 1 x new': lambda z: z['snodas'] + z['new'], 'next (reference)': lambda z: z['snodas_next']}
    L = [f'Settling factor fitted on the development dates: k = {k:g} (searched 0.2 to 1.2)\n']
    for name, days in (('Development', dev), ('Held out', held)):
        for lab, sub in (('stations reporting a depth', None), ('stations with at least 1 in of new snowfall', lambda z: z['new'] >= 1)):
            per = scores(days, cands, sub)
            n = sum(p['snodas'][2] for p in per)
            L.append(f'### {name}, {lab}: {len(days)} days, {n} station reports\n')
            L.append('| Candidate | Mean absolute difference (in) | Bias (in) |'); L.append('|---|---|---|')
            for c in cands:
                mae = lambda P, c=c: sum(p[c][0] for p in P) / max(1, sum(p[c][2] for p in P))
                bia = lambda P, c=c: sum(p[c][1] for p in P) / max(1, sum(p[c][2] for p in P))
                a, b = boot(per, mae), boot(per, bia)
                L.append(f'| {c} | {mae(per):.2f} [{a[0]:.2f}, {a[1]:.2f}] | {bia(per):+.2f} [{b[0]:+.2f}, {b[1]:+.2f}] |')
            c1 = f'plus {k:g} x new'
            d = lambda P: sum(p[c1][0] for p in P) / max(1, sum(p[c1][2] for p in P)) - sum(p['snodas'][0] for p in P) / max(1, sum(p['snodas'][2] for p in P))
            lo, hi = boot(per, d)
            L.append(f'\nMean absolute difference, {c1} minus snodas: {d(per):+.3f} in [{lo:+.3f}, {hi:+.3f}]\n')
    out = '## Snow on the ground: SNODAS plus the new snowfall (snow_depth.py)\n\n' + '\n'.join(L)
    print(out)
    if md:
        open(md, 'w').write(out + '\n')


if __name__ == '__main__':
    if sys.argv[1] == 'fetch':
        fetch(sys.argv[2])
    elif sys.argv[1] == 'test':
        test(sys.argv[sys.argv.index('--md') + 1] if '--md' in sys.argv else None)
