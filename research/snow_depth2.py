#!/usr/bin/env python3
"""Snow on the ground kept current, second test: the weather since the analysis (RESEARCH.md section 28).

Section 27 added k x the new NOHRSC snowfall to SNODAS. Here the new snow is followed through the weather since, in 3-hour steps from
06 UTC of day D to 12 UTC of D+1 (the same stations, truth and dates as snow_depth.py):
    sticks      new snow counts where snow is already on the ground (at least 0.5 in), or the ground is cold (HRRR surface skin temperature
                at most Tg), or it falls fast (at least R in the step); elsewhere it melts on contact
    settles     k x the new snow that sticks
    melts       m x (2 m temperature above 0 C) x 3 h is taken away
    rain        r x the rain of the step (HRRR precipitation where its rain category is on) is taken away
The parameters (Tg, R, k, m, r) are chosen on the development dates only, by the mean absolute difference. Also scored: the HRRR's own snow
depth at 12 UTC of D+1. The HRRR fields come from the run 3 hours before each step's end, forecast hour 3, at the station's nearest grid
point. The NOHRSC 6-hour snowfall is split evenly over the two 3-hour steps it covers.
Scores: mean absolute difference and bias (in), and snow cover yes or no at 1 in (POD, FAR, CSI), at all reporting stations and at those
with at least 1 in of new snowfall; 95% intervals over days for the differences from SNODAS.

    python3 snow_depth2.py fetch dev|held     -> $WW_DATA/snowdepth/wx_YYYYmmdd.npz (needs snow_depth.py fetch first)
    python3 snow_depth2.py test [--md OUT]
"""
import os, sys, itertools, datetime as dt, concurrent.futures as cf
import numpy as np
import snow_depth as SD
import premise_precip as PP
import premise_hrrr as PH

FIELDS = {'tsfc': 'TMP:surface', 't2m': 'TMP:2 m above ground', 'apcp': 'APCP:surface', 'crain': 'CRAIN:surface', 'snod': 'SNOD:surface'}
STEPS = 10                                       # 3-hour steps ending 09 UTC of D ... 12 UTC of D+1


_TREE = []


def grid_index(la, lo):
    import pygrib
    from scipy.spatial import cKDTree
    xyz = lambda a, b: np.column_stack([np.cos(np.radians(a)) * np.cos(np.radians(b)), np.cos(np.radians(a)) * np.sin(np.radians(b)), np.sin(np.radians(a))])
    if _TREE:
        return _TREE[0].query(xyz(la, lo))[1]
    r = dt.datetime(2026, 1, 11, 0)
    url = f'{PH.HRRR}/hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf01.grib2'
    g = pygrib.fromstring(PH.get(url, PH.ranges(PP.http(url + '.idx'))['t2m']))
    gla, glo = g.latlons()
    _TREE.append(cKDTree(xyz(gla.ravel(), glo.ravel())))
    return _TREE[0].query(xyz(la, lo))[1]


def step(args):
    v, iy = args
    import pygrib
    r = v - dt.timedelta(hours=3)
    url = f'{PH.HRRR}/hrrr.{r:%Y%m%d}/conus/hrrr.t{r:%H}z.wrfsfcf03.grib2'
    lines = [l.split(':') for l in PP.http(url + '.idx').decode().strip().split('\n')]
    out = {}
    for k, w in FIELDS.items():
        for i, l in enumerate(lines):
            if f'{l[3]}:{l[4]}' == w and (k != 'apcp' or l[5].startswith('0-3 hour acc')) and (k != 'crain' or 'ave' not in l[5]):
                rr = (int(l[1]), int(lines[i + 1][1]) - 1 if i + 1 < len(lines) else '')
                out[k] = np.asarray(pygrib.fromstring(PH.get(url, rr)).values, np.float32).ravel()[iy]
                break
    return v, out


def fetch(kind):
    iy_cache = None
    for day in SD.dates(kind):
        p = os.path.join(SD.D, f'{day:%Y%m%d}.npz'); q = os.path.join(SD.D, f'wx_{day:%Y%m%d}.npz')
        if not os.path.exists(p) or os.path.exists(q):
            continue
        z = np.load(p); la, lo = z['lat'], z['lon']
        iy = grid_index(la, lo)
        t0 = day.replace(hour=6)
        out = {k: np.full((STEPS, len(la)), np.nan, np.float32) for k in FIELDS}
        with cf.ThreadPoolExecutor(6) as ex:
            for v, res in ex.map(step, [(t0 + dt.timedelta(hours=3 * (s + 1)), iy) for s in range(STEPS)]):
                s = int((v - t0).total_seconds() // 10800) - 1
                for k, a in res.items():
                    out[k][s] = a
        six = np.array([SD.six(t0 + dt.timedelta(hours=6 * (k + 1)), la, lo) for k in range(5)], np.float32)
        np.savez_compressed(q, six=six, **out)
        print(day.date(), len(la), flush=True)


def load(kind):
    out = []
    for d in SD.dates(kind):
        p = os.path.join(SD.D, f'{d:%Y%m%d}.npz'); q = os.path.join(SD.D, f'wx_{d:%Y%m%d}.npz')
        if not (os.path.exists(p) and os.path.exists(q)):
            continue
        z, w = np.load(p), np.load(q)
        x = {k: z[k] for k in ('truth', 'snodas', 'snodas_next', 'new')}
        x.update({k: w[k] for k in FIELDS}); x['six'] = w['six']
        m = np.isfinite(x['snodas']) & np.isfinite(x['truth']) & np.all(np.isfinite(x['six']), 0) & np.all(np.isfinite(x['tsfc']), 0) \
            & np.all(np.isfinite(x['t2m']), 0) & np.isfinite(x['snod'][-1])
        out.append({k: (v[..., m] if v.ndim == 2 else v[m]) for k, v in x.items()})
    return out


def weather(z, Tg, R, k, m, r):
    d = z['snodas'].copy()
    for s in range(STEPS):
        new = z['six'][s // 2] / 2 if s // 2 < 5 else 0
        stick = (d >= 0.5) | (z['tsfc'][s] - 273.15 <= Tg) | (new >= R)
        d = d + k * new * stick
        d = d - m * np.maximum(z['t2m'][s] - 273.15, 0) * 3
        d = d - r * np.nan_to_num(z['apcp'][s]) / 25.4 * (np.nan_to_num(z['crain'][s]) > 0.5)
        d = np.maximum(d, 0)
    return d


def test(md=None):
    dev, held = load('dev'), load('held')
    grid = list(itertools.product([0.0, 1.0, 2.0, 4.0], [0.25, 0.5, 1.0, 99.0], [0.7, 0.8, 0.9, 1.0], [0.0, 0.01, 0.03], [0.0, 1.0, 3.0]))
    err = [sum(np.abs(weather(z, *g) - z['truth']).sum() for z in dev) for g in grid]
    best = grid[int(np.argmin(err))]
    ks = np.round(np.arange(0.2, 1.21, 0.05), 2)
    k1 = float(ks[int(np.argmin([sum(np.abs(z['snodas'] + k * z['new'] - z['truth']).sum() for z in dev) for k in ks]))])
    cands = {'snodas': lambda z: z['snodas'], f'plus {k1:g} x new': lambda z: z['snodas'] + k1 * z['new'],
             'weather': lambda z: weather(z, *best), 'hrrr depth': lambda z: z['snod'][-1] * SD.M_IN,
             'next (reference)': lambda z: z['snodas_next']}
    L = [f'Chosen on the development dates: simple k = {k1:g}; weather Tg = {best[0]:g} C, R = {best[1]:g} in per 3 h, k = {best[2]:g}, '
         f'melt m = {best[3]:g} in per C per hour, rain r = {best[4]:g}\n']
    for name, days in (('Development', dev), ('Held out', held)):
        for lab, sub in (('all reporting stations', None), ('stations with at least 1 in of new snowfall', lambda z: z['new'] >= 1)):
            per = []
            for z in days:
                vals = {c: f(z) for c, f in cands.items()}
                msk = (z['truth'] > 0) | np.any([v > 0 for v in vals.values()], axis=0)
                if sub is not None:
                    msk &= sub(z)
                t = z['truth'][msk] >= 1
                row = {}
                for c, v in vals.items():
                    e, y = v[msk] - z['truth'][msk], v[msk] >= 1
                    row[c] = (np.abs(e).sum(), e.sum(), msk.sum(), (y & t).sum(), (y & ~t).sum(), (~y & t).sum())
                per.append(row)
            n = sum(p['snodas'][2] for p in per)
            L.append(f'### {name}, {lab}: {len(days)} days, {n} station reports\n')
            L.append('| Candidate | Mean absolute difference (in) | Bias (in) | POD | FAR | CSI |'); L.append('|---|---|---|---|---|---|')
            S = lambda P, c, i: sum(p[c][i] for p in P)
            mae = lambda P, c: S(P, c, 0) / max(1, S(P, c, 2)); bia = lambda P, c: S(P, c, 1) / max(1, S(P, c, 2))
            pod = lambda P, c: S(P, c, 3) / max(1, S(P, c, 3) + S(P, c, 5)); far = lambda P, c: S(P, c, 4) / max(1, S(P, c, 3) + S(P, c, 4))
            csi = lambda P, c: S(P, c, 3) / max(1, S(P, c, 3) + S(P, c, 4) + S(P, c, 5))
            for c in cands:
                L.append(f'| {c} | {mae(per, c):.2f} | {bia(per, c):+.2f} | {pod(per, c):.3f} | {far(per, c):.3f} | {csi(per, c):.3f} |')
            for c in [x for x in cands if x not in ('snodas', 'next (reference)')]:
                dm = lambda P, c=c: mae(P, c) - mae(P, 'snodas'); dc = lambda P, c=c: csi(P, c) - csi(P, 'snodas')
                a, b = SD.boot(per, dm), SD.boot(per, dc)
                L.append(f'\n{c} minus snodas: mean absolute difference {dm(per):+.3f} in [{a[0]:+.3f}, {a[1]:+.3f}]; CSI {dc(per):+.3f} [{b[0]:+.3f}, {b[1]:+.3f}]')
            L.append('')
    out = '## Snow on the ground with the weather since the analysis (snow_depth2.py)\n\n' + '\n'.join(L)
    print(out)
    if md:
        open(md, 'w').write(out + '\n')


if __name__ == '__main__':
    if sys.argv[1] == 'fetch':
        fetch(sys.argv[2])
    elif sys.argv[1] == 'test':
        test(sys.argv[sys.argv.index('--md') + 1] if '--md' in sys.argv else None)
