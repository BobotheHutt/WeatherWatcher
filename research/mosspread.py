"""Days 1 to 3: carrying the MOS gain to places between stations (RESEARCH.md section 13f).

Question: at stations with MOS, the mean of the NBM, the official forecast, MAV and MET beats the NBM and official blend by 4 to 9% (13d).
MOS exists only at about 1,900 stations. Does its correction carry to nearby places that have no MOS of their own?

Method: at each issue time and lead, each MOS station's correction is d = mean4 - base (base = the blend, or the NBM). At every station the
correction is the distance-weighted mean of the OTHER stations' d (Gaussian weights, sigma km; shrunk toward 0 by k: sum(w d) / (sum(w) + k)),
so a station never uses its own MOS: scoring at a station is what a place without MOS at that distance from its neighbors would get.
Settings (sigma 25, 50, 100, 200 km; k 0.25, 1, 4) chosen on the 2026 development dates (the 8th and 22nd of May to November), then scored
once on the 15th of May to November 2026, at all stations, at the stations without MOS, and by distance to the nearest MOS station.
Same rows as 13d ('all': where the NBM, the official forecast and the observation exist).

    python3 mosspread.py         (needs the day_, dayndfd_ and mos_ files from dayahead.py and consensus.py)
    python3 mosspread.py mav     the same without NAM MOS, which ended on 2026-11-03: d = mean(NBM, official, GFS MOS) - base
Writes results/mosspread_C.json (mosspread3_C.json).
"""
import sys, json, datetime as dt
import numpy as np
import fetch_temps as FT
import dayahead as DA
import consensus as CO

OUT, RES, LL, VARS, QC = FT.OUT, DA.RES, DA.LL, DA.VARS, DA.QC
SIGMAS = (25, 50, 100, 200)
KS = (0.25, 1, 4)
BASES = ('blend', 'nbm')
MAV_ONLY = sys.argv[1:] == ['mav']             # without NAM MOS (it ended on 2026-11-03): the mean of the NBM, the official forecast and GFS MOS


def rows(which, settings, G, groups):
    """per date: {(name, v, L): [abs error sum, n]} for each row group (prefix 'group:')"""
    out = {}
    for day in FT.dates(which):
        acc = {}
        for hr in FT.ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr)
            f = CO.load(T)
            if f is None:
                continue
            for v in VARS:
                m = CO.members(T, v, f)
                for i, L in enumerate(LL):
                    o = DA.obs(v, T + dt.timedelta(hours=L))
                    nb, of, mv, mt = (m[k][i] for k in ('nbm', 'official', 'mav', 'met'))
                    ok = np.isfinite(o) & np.isfinite(nb) & np.isfinite(of) & (np.abs(o - nb) <= QC)
                    if MAV_ONLY:
                        has = np.isfinite(nb) & np.isfinite(of) & np.isfinite(mv)
                        mean4 = (nb + of + mv) / 3
                    else:
                        has = np.isfinite(nb) & np.isfinite(of) & np.isfinite(mv) & np.isfinite(mt)
                        mean4 = (nb + of + mv + mt) / 4
                    blend = (nb + of) / 2
                    F = {'nbm': nb, 'official': of, 'blend': blend}
                    for base in BASES:
                        b0 = blend if base == 'blend' else nb
                        d = np.where(has, mean4 - b0, 0.0)
                        for s in {s for s, _ in settings[base]}:
                            num, den = G[s] @ d, G[s] @ has.astype(float)
                            for s2, k in settings[base]:
                                if s2 == s:
                                    F[f'{base} + spread MOS sigma={s} k={k}'] = b0 + num / (den + k)
                    for g, sel in groups.items():
                        r = ok & sel
                        for nm, x in F.items():
                            a = acc.setdefault((g + ':' + nm, v, L), [0.0, 0])
                            a[0] += float(np.abs(o[r] - x[r]).sum()); a[1] += int(r.sum())
        out[day] = acc
        print(which, day, flush=True)
    return out


def main():
    st = json.load(open(f'{OUT}/stations.json')); DA.NST = len(st)
    lat, lon = np.array([s['lat'] for s in st]), np.array([s['lon'] for s in st])
    G = {s: DA.gauss(s) for s in SIGMAS}
    # which stations have MOS at all (any held-out or development issue)
    anym = np.zeros(len(st), bool)
    for d in FT.dates('C')[:3]:
        f = CO.load(dt.datetime(d.year, d.month, d.day, 15))
        if f is not None:
            anym |= np.isfinite(f[2]['mav_temp']).any(0)
    dx = (lon[None] - lon[:, None]) * 111.32 * np.cos(np.radians(lat[:, None])); dy = (lat[None] - lat[:, None]) * 111.2
    dist = np.sqrt(dx * dx + dy * dy); np.fill_diagonal(dist, np.inf)
    near = dist[:, anym].min(1)                          # distance to the nearest OTHER station with MOS
    groups = {'all': np.ones(len(st), bool), 'without MOS': ~anym, 'nearest MOS < 30 km': near < 30,
              'nearest MOS 30-60 km': (near >= 30) & (near < 60), 'nearest MOS >= 60 km': near >= 60}
    print('stations with MOS', int(anym.sum()), 'without', int((~anym).sum()),
          'nearest-MOS groups', [int(groups[g].sum()) for g in list(groups)[2:]], flush=True)
    every = {b: [(s, k) for s in SIGMAS for k in KS] for b in BASES}
    dev = rows('devC', every, G, {'all': groups['all']})
    chosen, res = {}, {'stations': {g: int(x.sum()) for g, x in groups.items()}, 'development (devC)': {}, 'chosen': {}, 'C': {}}
    for v in VARS:
        chosen[v] = {}
        for b in BASES:
            sc = {(s, k): DA.mae(dev, dev, f'all:{b} + spread MOS sigma={s} k={k}', v, LL)[0] for s, k in every[b]}
            res['development (devC)'][f'{v} {b}'] = {f'sigma={s} k={k}': round(x, 4) for (s, k), x in sc.items()}
            res['development (devC)'][f'{v} {b} (no spread)'] = round(DA.mae(dev, dev, f'all:{b}', v, LL)[0], 4)
            chosen[v][b] = min(sc, key=sc.get)
    res['chosen'] = {v: {b: list(x) for b, x in c.items()} for v, c in chosen.items()}
    print('chosen', res['chosen'], flush=True)
    sets = {b: sorted({chosen[v][b] for v in VARS}) for b in BASES}
    held = rows('C', sets, G, groups)
    for v in VARS:
        res['C'][v] = {}
        nb_ = {b: 'spread MOS sigma={} k={}'.format(*chosen[v][b]) for b in BASES}
        for g in groups:
            res['C'][v][g] = {}
            for grp in ('day 1', 'day 2', 'day 3'):
                Ls = DA.GROUPS[grp]
                names = ['nbm', 'official', 'blend', f'blend + {nb_["blend"]}', f'nbm + {nb_["nbm"]}']
                r = {nm: round(DA.mae(held, held, f'{g}:{nm}', v, Ls)[0], 3) for nm in names}
                r['rows'] = DA.mae(held, held, f'{g}:nbm', v, Ls)[1]
                r['blend + spread - blend'] = DA.boot(held, f'{g}:blend + {nb_["blend"]}', f'{g}:blend', v, Ls)
                r['blend + spread - nbm'] = DA.boot(held, f'{g}:blend + {nb_["blend"]}', f'{g}:nbm', v, Ls)
                r['nbm + spread - nbm'] = DA.boot(held, f'{g}:nbm + {nb_["nbm"]}', f'{g}:nbm', v, Ls)
                res['C'][v][g][grp] = r
                print(v, g, grp, json.dumps(r), flush=True)
    json.dump(res, open(f'{RES}/mosspread{"3" if MAV_ONLY else ""}_C.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
