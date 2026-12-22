#!/usr/bin/env python3
"""The stations' errors now, for the temperature, dew point and wind at a place at this moment (every 5 minutes; docs/RESEARCH.md section 52).

    python pipeline/now.py run OUT_DIR --stations FILE --base corr/YYYYmmddHH --archive T.npz [--before T-1.npz] [--prev FILE] [--csv FILE] [--at YYYYmmddHHMM]
    python pipeline/now.py score RECORD_DIR OUT_DIR [--window 30]

run: the newest report of every station (aviationweather.gov's file of all current METARs) minus the model at the report's own time. The model
is 0.2 HRRR + 0.8 NBM at whole hours, as hourly.py publishes it for the grid (corr/T/base.bin) and at the stations (base_* of the hour's archive
table), interpolated between the hours. The Worker spreads the errors of the nearest 24 stations to the place (krige() below, the same in
worker/now.js) and adds the model there. Writes now/<id>.json (columns; errors in tenths of deg F and kt) and now/entry.json (the manifest's).
With --prev (the file of the run before): record/now/YYYYmmdd/HHMM.json, that run's estimate at each station with a newer report since, the
station itself left out, against the report; and the same for the nearest station's report (the rule used until 2026-12) and the model alone.

score: the daily sums and the last --window days (scores/now/). Exit code 1 when the newest day's temperature is not better than the nearest
station's report."""
import argparse, csv, datetime as dt, glob, gzip, io, json, os, sys, urllib.request
import numpy as np

VARS = ('temp', 'dpt', 'wind')
QC = {'temp': 20.0, 'dpt': 20.0, 'wind': 25.0}
MAX_AGE = 90                                   # minutes
NEAR = 24
FIT = dict(a=2.5, La=30.0, b=2.3, Lb=150.0, c=1.3, Lc=3.0, n=0.2, Lz=800.0, Lt=600.0)      # RESEARCH 52; distances km, heights m, times min
FITS = {'temp': FIT, 'dpt': FIT, 'wind': {**FIT, 'c': 4.0, 'Lc': 4.0, 'n': 2.0}}
MIN_STATIONS = 1000
CSV = 'https://aviationweather.gov/data/cache/metars.cache.csv.gz'


def distance(la, lo, lb, ob):
    """km between points (rows) and stations (columns)"""
    a, b = np.radians(la)[:, None], np.radians(lb)[None]
    x = (np.radians(lo)[:, None] - np.radians(ob)[None]) * np.cos((a + b) / 2)
    return 6371 * np.hypot(a - b, x)


def cov(d, dz, dtm, p):
    return (p['a'] * np.exp(-d / p['La']) + p['b'] * np.exp(-d / p['Lb']) + p['c'] * np.exp(-d / p['Lc'])) * np.exp(-dz / p['Lz']) * np.exp(-dtm / p['Lt'])


def krige(la, lo, el, t, sla, slo, sel, st, e, p, hide=None):
    """the model's error at each point (la, lo, el, t) from the stations' errors e; hide: the index of a station to leave out per point"""
    g = np.nonzero(np.isfinite(e))[0]
    D = distance(la, lo, sla[g], slo[g])
    if hide is not None:
        D[hide[:, None] == g[None]] = 1e9
    k = min(NEAR, len(g) - 1)
    o = np.argpartition(D, k, 1)[:, :k]
    d = np.take_along_axis(D, o, 1); s = g[o]
    c0 = cov(d, np.abs(el[:, None] - sel[s]), np.abs(t[:, None] - st[s]), p)
    A, B = np.radians(sla[s]), np.radians(slo[s])
    dn = 6371 * np.hypot(A[:, :, None] - A[:, None], (B[:, :, None] - B[:, None]) * np.cos((A[:, :, None] + A[:, None]) / 2))
    C = cov(dn, np.abs(sel[s][:, :, None] - sel[s][:, None]), np.abs(st[s][:, :, None] - st[s][:, None]), p)
    C[:, range(k), range(k)] += p['n']
    w = np.linalg.solve(C, c0[..., None])[..., 0]
    return (w * e[s]).sum(1)


def reports(text, pos, n, now):
    """{var: value}, report time (unix minutes) per station of the list, from the METAR file; the newest report not older than MAX_AGE"""
    v = {k: np.full(n, np.nan) for k in VARS}; t = np.full(n, np.nan)
    lines = text.splitlines(); k0 = next(i for i, l in enumerate(lines) if l.startswith('raw_text,'))
    f = lambda x: float(x) if x not in ('', None) else np.nan
    for r in csv.DictReader(lines[k0:]):
        i = pos.get(r['station_id'])
        if i is None:
            continue
        try:
            m = dt.datetime.fromisoformat(r['observation_time'].replace('Z', '+00:00')).timestamp() / 60
            tc, dc, w = f(r['temp_c']), f(r['dewpoint_c']), f(r['wind_speed_kt'])
        except (ValueError, KeyError):
            continue
        if not now - MAX_AGE <= m <= now + 5 or (np.isfinite(t[i]) and m <= t[i]):
            continue
        tf, df = tc * 1.8 + 32, dc * 1.8 + 32
        t[i] = m
        v['temp'][i] = tf if -60 <= tf <= 130 else np.nan
        v['dpt'][i] = df if -60 <= df <= 90 and not df > tf + 1 else np.nan
        v['wind'][i] = w if 0 <= w <= 100 else np.nan
    return v, t


def at(G, first, i, t):
    """the model at stations i and times t (unix minutes); G rows are whole hours from first; held at its ends"""
    x = np.clip((t - first) / 60, 0, len(G) - 1.0001); j = x.astype(int); w = x - j
    return G[j, i] * (1 - w) + G[j + 1, i] * w


def run(a):
    now = (dt.datetime.strptime(a.at, '%Y%m%d%H%M').replace(tzinfo=dt.timezone.utc) if a.at else dt.datetime.now(dt.timezone.utc)).replace(second=0, microsecond=0)
    nm = now.timestamp() / 60
    st = json.load(open(a.stations)); ids = [('K' + s['id']) if len(s['id']) == 3 else s['id'] for s in st]
    pos = {k: i for i, k in enumerate(ids)}; n = len(st)
    la, lo = np.array([s['lat'] for s in st]), np.array([s['lon'] for s in st]); el = np.array([s['elev'] or 0.0 for s in st])
    raw = open(a.csv, 'rb').read() if a.csv else urllib.request.urlopen(urllib.request.Request(CSV, headers={'User-Agent': 'weatherwatcher.net'}), timeout=60).read()
    v, t = reports((gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw).decode('utf-8', 'replace'), pos, n, nm)
    z = np.load(a.archive); T = dt.datetime.strptime(str(z['issue']), '%Y%m%d%H').replace(tzinfo=dt.timezone.utc).timestamp() / 60
    if not 0 <= nm - T < 180:
        print('the model hour is too old'); sys.exit(1)
    b = np.load(a.before) if a.before and os.path.exists(a.before) else None
    G, err = {}, {}
    for k in VARS:
        g = z['base_' + k].astype(float)                                  # T, T+1 h, T+2 h, T+3 h
        g0 = g[0] + (b['hrrr_' + k][0] - z['hrrr_' + k][0] if b is not None else 0)       # T-1 h: moved back by the HRRR's change
        G[k] = np.vstack([np.where(np.isfinite(g0), g0, g[0]), g])
        e = v[k] - at(G[k], T - 60, np.arange(n), np.where(np.isfinite(t), t, T))
        err[k] = np.where(np.abs(e) <= QC[k], e, np.nan)
    use = np.nonzero(np.isfinite(err['temp']) | np.isfinite(err['dpt']) | np.isfinite(err['wind']))[0]
    print(f'{now:%Y-%m-%d %H:%M}Z: {len(use)} stations, reports {np.median(nm - t[use]):.0f} min old (median)')
    if len(use) < MIN_STATIONS:
        print('too few stations; nothing written'); sys.exit(1)
    tenth = lambda x: [None if not np.isfinite(q) else int(round(q * 10)) for q in x]
    name = f'{now:%Y%m%d%H%M}'
    out = {'issue': now.strftime('%Y-%m-%dT%H:%M:00Z'), 'base': a.base, 'fits': FITS, 'near': NEAR, 'max_age': MAX_AGE,
           'id': [ids[i] for i in use], 'lat': [round(la[i], 4) for i in use], 'lon': [round(lo[i], 4) for i in use], 'elev': [int(round(el[i])) for i in use],
           't': [int(t[i]) for i in use], **{k: tenth(err[k][use]) for k in VARS}}
    os.makedirs(os.path.join(a.out, 'now'), exist_ok=True)
    json.dump(out, open(os.path.join(a.out, 'now', name + '.json'), 'w'), separators=(',', ':'))
    json.dump({'issue': out['issue'], 'path': f'now/{name}.json', 'base': a.base}, open(os.path.join(a.out, 'now', 'entry.json'), 'w'))
    if a.prev and os.path.exists(a.prev):
        rec = check(json.load(open(a.prev)), G, T - 60, v, t, pos, la, lo, el)
        if rec:
            d = os.path.join(a.out, 'record', 'now', f'{now:%Y%m%d}'); os.makedirs(d, exist_ok=True)
            json.dump(rec, open(os.path.join(d, f'{now:%H%M}.json'), 'w')); print('the run before against the reports since:', json.dumps(rec))


def check(P, G, first, v, t, pos, la, lo, el):
    """the estimate of the run before (P) at the stations that have reported since, each left out, against their reports"""
    s = np.array([pos[i] for i in P['id'] if i in pos]); q = np.array([i in pos for i in P['id']])
    pt = np.array(P['t'], float)[q]; issue = dt.datetime.fromisoformat(P['issue'].replace('Z', '+00:00')).timestamp() / 60
    out = {}
    for k in VARS:
        e = np.array([np.nan if x is None else x / 10 for x in P[k]])[q]
        i = np.nonzero(np.isfinite(v[k]) & (t > issue) & (t <= issue + 20))[0]
        m = at(G[k], first, i, t[i]); ok = np.abs(v[k][i] - m) <= QC[k]; i, m = i[ok], m[ok]
        if len(i) < 20:
            continue
        x = m + krige(la[i], lo[i], el[i], t[i], la[s], lo[s], el[s], pt, e, FITS[k], hide=np.array([np.nonzero(s == j)[0][0] if (s == j).any() else -1 for j in i])) - v[k][i]
        D = distance(la[i], lo[i], la[s], lo[s]); D[(i[:, None] == s[None]) | (np.abs(el[i][:, None] - el[s][None]) > 300) | ~np.isfinite(e)[None]] = 1e9
        j = D.argmin(1); near = D.min(1) <= 30
        y = at(G[k], first, s[j], pt[j]) + e[j] - v[k][i]
        f = lambda r: [round(float(np.abs(r).sum()), 2), int((np.abs(r) > 5).sum())]
        out[k] = {'n': int(near.sum()), 'est': f(x[near]), 'nearest': f(y[near]), 'model': f((m - v[k][i])[near]), 'n_far': int((~near).sum()), 'est_far': f(x[~near])}
    return out


def score(a):
    days = sorted(os.path.basename(p) for p in glob.glob(os.path.join(a.out, 'record', 'now', '*')) if os.path.isdir(p))
    dd = os.path.join(a.dst, 'scores', 'now', 'daily'); os.makedirs(dd, exist_ok=True)
    for d in days:
        S = {}
        for f in glob.glob(os.path.join(a.out, 'record', 'now', d, '*.json')):
            for k, r in json.load(open(f)).items():
                s = S.setdefault(k, {'n': 0, 'est': [0, 0], 'nearest': [0, 0], 'model': [0, 0], 'n_far': 0, 'est_far': [0, 0]})
                for q, x in r.items():
                    s[q] = s[q] + x if not isinstance(x, list) else [s[q][0] + x[0], s[q][1] + x[1]]
        if S:
            json.dump(S, open(os.path.join(dd, d + '.json'), 'w'))
    files = sorted(glob.glob(os.path.join(dd, '*.json')))[-a.window:]
    if not files:
        print('nothing to score'); return
    A = [json.load(open(f)) for f in files]; rng = np.random.default_rng(1); out = {'days': [os.path.basename(f)[:-5] for f in files], 'vars': {}}
    print('| | reports | estimate | nearest station | model | over 5 off | nearest over 5 | change, 95% |\n|---|---|---|---|---|---|---|---|')
    for k in VARS:
        R = [x[k] for x in A if k in x]
        if not R:
            continue
        n = np.array([r['n'] for r in R], float); g = lambda q, c=0: np.array([r[q][c] for r in R], float)
        i = rng.integers(0, len(R), (2000, len(R))); diff = (g('est') - g('nearest'))[i].sum(1) / n[i].sum(1); N = n.sum()
        o = {'n': int(N), **{q: round(g(q).sum() / N, 3) for q in ('est', 'nearest', 'model')}, 'est_over5': round(g('est', 1).sum() / N, 4),
             'nearest_over5': round(g('nearest', 1).sum() / N, 4), 'change95': [round(float(x), 3) for x in np.percentile(diff, [2.5, 97.5])]}
        out['vars'][k] = o
        print(f"| {k} | {o['n']} | {o['est']} | {o['nearest']} | {o['model']} | {o['est_over5']:.1%} | {o['nearest_over5']:.1%} | {o['change95']} |")
    json.dump(out, open(os.path.join(a.dst, 'scores', 'now', 'summary.json'), 'w'))
    last = A[-1].get('temp')
    if last and last['n'] >= 1000 and last['est'][0] >= last['nearest'][0]:
        print('the estimate of the current temperature was not better than the nearest station on', files[-1][-13:-5]); sys.exit(1)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run'); r.add_argument('out')
    for k in ('stations', 'base', 'archive'):
        r.add_argument('--' + k, required=True)
    for k in ('before', 'prev', 'csv', 'at'):
        r.add_argument('--' + k)
    s = sub.add_parser('score'); s.add_argument('out'); s.add_argument('dst'); s.add_argument('--window', type=int, default=30)
    a = ap.parse_args(); run(a) if a.cmd == 'run' else score(a)
