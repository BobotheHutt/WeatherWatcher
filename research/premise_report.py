"""Tables for premise tests P1, P2 and P6 (docs/SYSTEM.md Part 9; RESEARCH.md section 16), from the files premise_precip.py writes.

Each station-hour pairs the METAR nearest HH:54 (within 10 minutes; routine or special) with MRMS at HH:54.
Present weather (wxcodes): precipitation if a code holds DZ, RA, SN, SG, PL, GR, GS or UP, not in the vicinity (VC) and not blowing or
drifting (BL, DR). Type: freezing (FZRA, FZDZ), ice pellets (PL), mixed (snow with rain or drizzle), snow (SN, SG, GS), rain (RA, DZ),
unknown (UP). Intensity from the sign of the first precipitation code.
Beam height: the 0.5 degree beam's center above the station from the nearest NEXRAD (4/3 earth radius), in km.
Intervals: 95% bootstrap over dates.
    python3 premise_report.py [--json OUT]
"""
import re, os, sys, io, csv, json, gzip, math, datetime as dt
import numpy as np

D = os.path.join(os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')), 'premise')
PRECIP = ('DZ', 'RA', 'SN', 'SG', 'PL', 'GR', 'GS', 'UP')


def parse_wx(codes):
    """-> (precip bool, type str or '', intensity 1 light 2 moderate 3 heavy)"""
    found, inten = set(), 0
    for tok in (codes or '').split():
        if tok.startswith('VC') or 'BL' in tok or 'DR' in tok:
            continue
        sign = 1 if tok.startswith('-') else 3 if tok.startswith('+') else 2
        t = tok.lstrip('+-')
        ph = {t[i:i + 2] for i in range(0, len(t), 2)}
        p = ph & set(PRECIP)
        if not p:
            continue
        inten = inten or sign
        found |= p
        if 'FZ' in ph and p & {'RA', 'DZ'}:
            found.add('FZ')
    if not found:
        return False, '', 0
    if 'FZ' in found:
        ty = 'freezing'
    elif 'PL' in found:
        ty = 'ice pellets'
    elif found & {'SN', 'SG', 'GS'} and found & {'RA', 'DZ'}:
        ty = 'mixed'
    elif found & {'SN', 'SG', 'GS'}:
        ty = 'snow'
    elif found & {'RA', 'DZ'}:
        ty = 'drizzle' if found & {'RA', 'DZ'} == {'DZ'} else 'rain'
    elif 'GR' in found:
        ty = 'rain'
    else:
        ty = 'unknown'
    return True, ty, inten


def beam_km(st, radars):
    Re = 4 / 3 * 6371.0
    out = {}
    rl = np.radians([[r['lat'], r['lon']] for r in radars]); re_ = np.array([(r.get('elev') or 0) for r in radars], float)
    for sid, s in st.items():
        la, lo = math.radians(s['lat']), math.radians(s['lon'])
        a = np.sin((rl[:, 0] - la) / 2) ** 2 + math.cos(la) * np.cos(rl[:, 0]) * np.sin((rl[:, 1] - lo) / 2) ** 2
        d = 2 * 6371 * np.arcsin(np.sqrt(a))
        h = np.sqrt(d ** 2 + Re ** 2 + 2 * d * Re * math.sin(math.radians(0.5))) - Re + re_ / 1000 - (s.get('elev') or 0) / 1000
        out[sid] = float(h.min())
    return out


RMK_PRECIP = re.compile(r'(?:FZ|SH|BL)?(?:RA|DZ|SN|SG|PL|GS|GR|UP|IC)(?:B\d{2,4}|E\d{2,4})')


def build():
    j = json.load(open(D + '/stations.json'))
    st, radars = j['stations'], j['radars']
    bh = beam_km(st, radars)
    rows = []
    only = os.environ.get('WW_DATES')  # optional file of dates to use (whitespace-separated)
    only = set(open(only).read().split()) if only else None
    for fn in sorted(os.listdir(D + '/mrms')):
        day = fn[:8]
        if only is not None and day not in only:
            continue
        mf = D + f'/metar/{day}.csv.gz'
        if not os.path.exists(mf):
            continue
        M = dict(np.load(D + '/mrms/' + fn))
        ids = list(M['ids']); idx = {s: i for i, s in enumerate(ids)}
        tz = M['tz']
        d0 = dt.datetime.strptime(day, '%Y%m%d').replace(tzinfo=dt.timezone.utc).timestamp()
        best = {}
        with gzip.open(mf, 'rt') as f:
            for r in csv.DictReader(f):
                s = r['station']
                if s not in idx or not r.get('valid'):
                    continue
                t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M').replace(tzinfo=dt.timezone.utc).timestamp()
                hh = int((t - d0 - 54 * 60 + 1800) // 3600)
                if 0 <= hh < 24 and tz[hh] and abs(t - tz[hh]) <= 600:
                    k = (s, hh)
                    if k not in best or abs(t - tz[hh]) < best[k][0]:
                        best[k] = (abs(t - tz[hh]), r)
        for (s, hh), (_, r) in best.items():
            i = idx[s]
            p, ty, inten = parse_wx(r.get('wxcodes'))
            metar = r.get('metar') or ''
            rmk = metar.split(' RMK ', 1)[1] if ' RMK ' in metar else ''
            earlier = bool(RMK_PRECIP.search(rmk)) or ' P0000' in ' ' + rmk   # precipitation began/ended this hour, or a trace fell
            rows.append((day, s, hh, p, ty, inten, ' AUTO ' in metar, earlier, st[s]['lon'], bh[s],
                         *(float(M[k][hh, i]) for k in ('zat', 'znear', 'zpt', 'rate', 'ratemax', 'flag', 'fsnow', 'rqi', 'wbt'))))
    cols = ['day', 'sid', 'hour', 'precip', 'type', 'inten', 'auto', 'earlier', 'lon', 'beam', 'zat', 'znear', 'zpt', 'rate', 'ratemax', 'flag', 'fsnow', 'rqi', 'wbt']
    return {c: np.array([r[k] for r in rows]) for k, c in enumerate(cols)}


def boot(day, num, den, n=1000, seed=0):
    """share sum(num)/sum(den) with a 95% interval over dates"""
    days = np.unique(day); rng = np.random.default_rng(seed)
    a = np.array([num[day == d].sum() for d in days], float); b = np.array([den[day == d].sum() for d in days], float)
    if b.sum() == 0:
        return np.nan, np.nan, np.nan
    s = []
    for _ in range(n):
        k = rng.integers(0, len(days), len(days))
        s.append(a[k].sum() / max(b[k].sum(), 1))
    return a.sum() / b.sum(), np.percentile(s, 2.5), np.percentile(s, 97.5)


def fmt(t):
    v, lo, hi = t
    return '—' if np.isnan(v) else f'{100 * v:.0f}% [{100 * lo:.0f}, {100 * hi:.0f}]'


def main():
    X = build()
    cov = ~np.isnan(X['zat'])
    X = {k: v[cov] for k, v in X.items()}
    day = X['day']
    west, plains = X['lon'] < -105, (X['lon'] >= -105) & (X['lon'] < -90)
    region = np.where(west, 'West (west of 105 W)', np.where(plains, 'Plains (105 W to 90 W)', 'East (east of 90 W)'))
    P = X['precip'].astype(bool)
    out = {'n_station_hours': int(len(day)), 'n_precip': int(P.sum()), 'dates': sorted(set(day.tolist()))}
    print(f"station-hours with radar coverage: {len(day)}; with precipitation reported: {P.sum()} ({len(out['dates'])} dates)\n")

    print('P1. Precipitation reported by the station, and what the page would show (share reported as dry)')
    print('| Group | Reports | Page dry at the station (near < 20) | Radar at the point < 20 | < 10 | < 5 |')
    print('|---|---|---|---|---|---|')
    groups = [('All precipitation', P)]
    for ty in ('snow', 'rain', 'drizzle', 'mixed', 'freezing', 'ice pellets', 'unknown'):
        groups.append((f'Type: {ty}', P & (X['type'] == ty)))
    for nm in ('West (west of 105 W)', 'Plains (105 W to 90 W)', 'East (east of 90 W)'):
        groups.append((nm, P & (region == nm)))
        groups.append((nm + ', snow', P & (region == nm) & (X['type'] == 'snow')))
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99)):
        groups.append((f'Beam height {lo} to {hi if hi < 99 else "more"} km', P & (X['beam'] >= lo) & (X['beam'] < hi)))
    groups.append(('Light (-) only', P & (X['inten'] == 1)))
    groups.append(('Light snow', P & (X['inten'] == 1) & (X['type'] == 'snow')))
    out['P1'] = {}
    for nm, g in groups:
        r = [boot(day, g & (X['znear'] < 20), g), boot(day, g & (X['zat'] < 20), g), boot(day, g & (X['zat'] < 10), g), boot(day, g & (X['zat'] < 5), g)]
        out['P1'][nm] = {'n': int(g.sum()), 'page_dry': r[0], 'at20': r[1], 'at10': r[2], 'at5': r[3]}
        print(f'| {nm} | {g.sum()} | ' + ' | '.join(fmt(x) for x in r) + ' |')

    print('\nP2. Detection of reported precipitation by each radar rule (POD = share of reports detected; FAR = share of detections with no report)')
    print('| Rule | All: POD | All: FAR | West snow: POD | West: FAR | Light snow: POD |')
    print('|---|---|---|---|---|---|')
    ws, wa, ls = P & west & (X['type'] == 'snow'), west, P & (X['inten'] == 1) & (X['type'] == 'snow')
    rules = [('Composite at the point >= 20 dBZ (the page)', X['zat'] >= 20), ('Composite >= 10 dBZ', X['zat'] >= 10),
             ('Composite >= 5 dBZ', X['zat'] >= 5), ('Composite > 0 (any echo)', X['zat'] > 0),
             ('MRMS precipitation rate > 0 at the cell', X['rate'] > 0), ('Rate > 0 within 2 cells', X['ratemax'] > 0),
             ('MRMS flag shows precipitation at the cell', X['flag'] > 0)]
    out['P2'] = {}
    for nm, d in rules:
        r = [boot(day, P & d, P), boot(day, d & ~P, d), boot(day, ws & d, ws), boot(day, wa & d & ~P, wa & d), boot(day, ls & d, ls)]
        out['P2'][nm] = r
        print(f'| {nm} | ' + ' | '.join(fmt(x) for x in r) + ' |')

    print('\nP2. Type: MRMS flag at the cell against the station type, where the flag shows precipitation')
    f = X['flag']
    print('| Station type | Cases | Flag snow | Flag rain (any rain code) | Flag hail |')
    print('|---|---|---|---|---|')
    out['P2type'] = {}
    for ty in ('snow', 'rain', 'drizzle', 'mixed', 'freezing', 'ice pellets'):
        g = P & (X['type'] == ty) & (f > 0)
        r = [boot(day, g & (f == 3), g), boot(day, g & (f > 0) & (f != 3) & (f != 7), g), boot(day, g & (f == 7), g)]
        out['P2type'][ty] = {'n': int(g.sum()), 'r': r}
        print(f'| {ty} | {g.sum()} | ' + ' | '.join(fmt(x) for x in r) + ' |')

    print('\nP6. Fully automated (AUTO) against staffed or augmented reports: share reporting precipitation when MRMS shows it')
    print('| Condition | AUTO: cases | AUTO: reports precipitation | Staffed: cases | Staffed: reports precipitation |')
    print('|---|---|---|---|---|')
    A = X['auto'].astype(bool)
    conds = [('MRMS snow nearby, composite 5 to 20 dBZ', (X['fsnow'] > 0) & (X['zat'] >= 5) & (X['zat'] < 20)),
             ('MRMS snow nearby, composite >= 20 dBZ', (X['fsnow'] > 0) & (X['zat'] >= 20)),
             ('MRMS rain at the cell, composite 5 to 20 dBZ', (f > 0) & (f != 3) & (X['zat'] >= 5) & (X['zat'] < 20)),
             ('MRMS rain at the cell, composite >= 20 dBZ', (f > 0) & (f != 3) & (X['zat'] >= 20))]
    for reg_nm, reg in (('', np.ones_like(P)), (' (East)', region == 'East (east of 90 W)')):
        for nm, c in conds:
            c = c & reg.astype(bool)
            r1, r2 = boot(day, c & A & P, c & A), boot(day, c & ~A & P, c & ~A)
            out.setdefault('P6', {})[nm + reg_nm] = {'auto_n': int((c & A).sum()), 'auto': r1, 'staffed_n': int((c & ~A).sum()), 'staffed': r2}
            print(f'| {nm}{reg_nm} | {(c & A).sum()} | {fmt(r1)} | {(c & ~A).sum()} | {fmt(r2)} |')
    if '--json' in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1, default=float)


if __name__ == '__main__':
    main()
