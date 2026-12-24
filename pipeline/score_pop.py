#!/usr/bin/env python3
"""Score the chance of precipitation the page shows for the week (the official NWS forecast) against measured precipitation, next to the
NBM's (docs/SYSTEM.md, Part 6; docs/AUDIT product 8).

    python pipeline/score_pop.py OUT_DIR --stations FILE --p01 P01_DIR [--days YYYYmmdd,...] [--window 30] [--md FILE]

Issue time T = 11:00 UTC of each issue day (the forecast a visitor saw that morning in the US):
    official  the newest NDFD 12-hour chance of precipitation files (YDUZ98, days 1 to 3, and YDUZ97, days 4 to 7) named at least 10
              minutes before T (AWS noaa-ndfd-pds)
    NBM       the NBM run started at 06 UTC (on AWS by about 07:30), core file, probability of more than 0.254 mm in the 12 hours
Periods: the 14 twelve-hour periods ending at 00 and 12 UTC after T (1: 12 to 00 UTC on the issue day ... 14: ending at 12 UTC 7 days later).
Truth at each station: measurable precipitation (0.01 inch or more) in the period, from the hourly amounts of the routine METARs
(Iowa Environmental Mesonet, p01i; the report at HH:45 to HH:59 counts for the hour ending at HH+1). "Yes" if any hour has 0.01 inch or
more; "no" if at least 11 of the 12 hours are reported and all are below 0.01 inch; otherwise left out. Forecasts at the station's nearest
grid point of each grid.
Scores: Brier score of each forecast, the official minus the NBM (negative: the official is better) with a 95% interval over issue days,
and the reliability table (observed frequency by forecast bin).

The whole days (docs/RESEARCH.md 56): the chance the site showed for each local day at the stations, as recorded that morning (worker/recordpop.mjs, record/pop/YYYYmmdd.json), against the highest official
12-hour chance among the periods that touch the day (what the page would show with the official ones), newest at least 10 minutes before. Truth: 0.01 inch or more in any hour of the day, where at least 90%
of its hours were reported. Lead 0 is what is left of today, without the radar. In the daily file as "days", in the summary as "days_shown" (ours minus official: negative means ours is better).

Writes scores/pop/daily/YYYYmmdd.json (sums by period: rows, Brier sums, events, and reliability counts) and scores/pop/summary.json.
An issue day is complete 8 days later; without --days the newest complete one (8 days ago) is scored. P01_DIR caches the hourly amounts
per UTC day (YYYYmmdd.npz), written once the day has been over for 3 hours.
"""
import os, sys, io, re, csv, glob, json, argparse, datetime as dt, urllib.parse
import numpy as np, pygrib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C

NDFD = 'https://noaa-ndfd-pds.s3.amazonaws.com'
IEM = 'https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py'
NP = 14
BINS = np.array([0, 5, 15, 25, 35, 45, 55, 65, 75, 85, 95, 101])     # percent; the official forecast uses whole tens
NBOOT = 2000


def p01_fetch(a, b, stations, cache):
    """hourly amounts (inch) for UTC days a..b-1 into cache/YYYYmmdd.npz: p (24, stations), row h = hour ending at h+1"""
    idx = {s['id']: i for i, s in enumerate(stations)}
    days = [a + dt.timedelta(days=k) for k in range((b - a).days)]
    need = [d for d in days if not os.path.exists(os.path.join(cache, f'{d:%Y%m%d}.npz'))]
    if not need:
        return
    a, b = min(need), max(need) + dt.timedelta(days=1)
    P = {d: np.full((24, len(stations)), np.nan, np.float32) for d in need}
    for st in sorted({s['state'] for s in stations}):
        q = '&'.join(f'station={s["id"]}' for s in stations if s['state'] == st)
        txt = C.http(f'{IEM}?{q}&data=p01i&year1={a.year}&month1={a.month}&day1={a.day}&hour1=0&minute1=0'
                     f'&year2={b.year}&month2={b.month}&day2={b.day}&hour2=0&minute2=0'
                     f'&tz=Etc/UTC&format=onlycomma&report_type=3&missing=M&trace=0.0001', tries=6, timeout=600).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            i = idx.get(r.get('station')); v = r.get('p01i')
            if i is None or not v or v == 'M':
                continue
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
            if t.minute < 45:
                continue
            end = t.replace(minute=0) + dt.timedelta(hours=1)
            h = end - dt.timedelta(hours=1)
            d = h.replace(hour=0)
            if d in P:
                P[d][h.hour, i] = float(v)
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    os.makedirs(cache, exist_ok=True)
    for d, p in P.items():
        if d + dt.timedelta(days=1, hours=3) < now:
            np.savez_compressed(os.path.join(cache, f'{d:%Y%m%d}.npz'), p=p)


def truth(ends, cache, n):
    """1 / 0 / NaN per period end and station"""
    hours = {}
    out = np.full((len(ends), n), np.nan, np.float32)
    for k, e in enumerate(ends):
        H = []
        for j in range(12):
            h = e - dt.timedelta(hours=12 - j)                 # hour starting at h, ending at h+1
            d = h.replace(hour=0)
            if d not in hours:
                f = os.path.join(cache, f'{d:%Y%m%d}.npz')
                hours[d] = np.load(f)['p'] if os.path.exists(f) else np.full((24, n), np.nan, np.float32)
            H.append(hours[d][h.hour])
        H = np.array(H)
        yes = (H >= 0.01).any(0)
        no = (np.isfinite(H).sum(0) >= 11) & ~yes
        out[k] = np.where(yes, 1, np.where(no, 0, np.nan))
    return out


def ndfd_key(wmo, T):
    best = None
    for day in (T.date() - dt.timedelta(days=1), T.date()):
        tok = ''
        while True:
            x = C.http(f'{NDFD}/?list-type=2&prefix=wmo/pop12/{day:%Y/%m/%d}/&max-keys=1000{tok}').decode()
            for k in re.findall(r'<Key>([^<]*)</Key>', x):
                m = re.search(wmo + r'_KWBN_(\d{12})$', k)
                if m:
                    t = dt.datetime.strptime(m.group(1), '%Y%m%d%H%M')
                    if t <= T - dt.timedelta(minutes=10) and (best is None or t > best[0]):
                        best = (t, k)
            n = re.search(r'<NextContinuationToken>([^<]*)<', x)
            if not n:
                break
            tok = '&continuation-token=' + urllib.parse.quote(n.group(1))
    return best


def official(T, ends, slat, slon):
    out = np.full((len(ends), len(slat)), np.nan, np.float32)
    idx = None; used = {}
    for wmo in ('YDUZ97', 'YDUZ98'):                           # 98 last, so days 1 to 3 come from it where both hold a period
        kt = ndfd_key(wmo, T)
        if not kt:
            continue
        used[wmo] = kt[0].strftime('%Y-%m-%dT%H:%MZ')
        for m in _msgs(C.http(f'{NDFD}/{kt[1]}', timeout=600)):
            e = dt.datetime(m['yearOfEndOfOverallTimeInterval'], m['monthOfEndOfOverallTimeInterval'], m['dayOfEndOfOverallTimeInterval'],
                            m['hourOfEndOfOverallTimeInterval'])
            if e in ends:
                if idx is None:
                    la, lo = m.latlons(); idx = C.nearest(la, lo, slat, slon)
                v = np.ma.filled(np.ma.masked_greater(np.ma.asarray(m.values, np.float64), 100), np.nan).ravel()[idx]
                out[ends.index(e)] = v
    return out, used


def _msgs(raw):
    p = os.path.join(os.environ.get('RUNNER_TEMP', '/tmp'), f'pop_{os.getpid()}.grb')
    open(p, 'wb').write(raw)
    ms = list(pygrib.open(p)); os.remove(p)
    return ms


def nbm(T, ends, slat, slon):
    run = T.replace(hour=6, minute=0)
    out = np.full((len(ends), len(slat)), np.nan, np.float32)
    idx = None
    for k, e in enumerate(ends):
        fh = int((e - run).total_seconds() // 3600)
        for kind in ('core', 'qmd'):
            url = f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/{kind}/blend.t{run:%H}z.{kind}.f{fh:03d}.co.grib2'
            try:
                lines = C.http(url + '.idx').decode().splitlines()
            except Exception:
                continue
            j = next((i for i, l in enumerate(lines) if f':APCP:surface:{fh - 12}-{fh} hour acc fcst:prob >0.254:' in l), None)
            if j is None:
                continue
            a = int(lines[j].split(':')[1]); b = int(lines[j + 1].split(':')[1]) - 1 if j + 1 < len(lines) else ''
            m = pygrib.fromstring(C.http(url, (a, b)))
            if idx is None:
                la, lo = m.latlons(); idx = C.nearest(la, lo, slat, slon)
            out[k] = np.asarray(m.values, np.float32).ravel()[idx]
            break
    return out


def score_day(D, stations, cache):
    T = D.replace(hour=11)
    ends = [D.replace(hour=0) + dt.timedelta(hours=24 + 12 * k) for k in range(NP)]
    slat = np.array([s['lat'] for s in stations]); slon = np.array([s['lon'] for s in stations])
    p01_fetch(D, D + dt.timedelta(days=8), stations, cache)
    y = truth(ends, cache, len(stations))
    fo, used = official(T, ends, slat, slon)
    fn = nbm(T, ends, slat, slon)
    lon = slon
    res = {'day': f'{D:%Y-%m-%d}', 'official_files': used, 'periods': {}}
    for g, gm in (('all', np.ones(len(stations), bool)), ('west', lon < -105), ('east', lon >= -90)):
        G = {}
        for k in range(NP):
            ok = gm & np.isfinite(y[k]) & np.isfinite(fo[k]) & np.isfinite(fn[k])
            if not ok.any():
                continue
            yy, a, b = y[k][ok], fo[k][ok] / 100, fn[k][ok] / 100
            rel = []
            for f in (fo[k][ok], fn[k][ok]):
                bi = np.clip(np.searchsorted(BINS, f, side='right') - 1, 0, len(BINS) - 2)
                rel.append([[int((bi == i).sum()), int(yy[bi == i].sum())] for i in range(len(BINS) - 1)])
            G[str(k + 1)] = {'n': int(ok.sum()), 'events': int(yy.sum()), 'bs_official': float(((a - yy) ** 2).sum()),
                             'bs_nbm': float(((b - yy) ** 2).sum()), 'rel_official': rel[0], 'rel_nbm': rel[1]}
        res['periods'][g] = G
    return res


def score_shown(D, stations, cache, rec):
    """the chances shown for whole days against the official ones -> {lead: sums}, or None without a record"""
    if not rec or not os.path.exists(rec):
        return None
    R = json.load(open(rec)); T = dt.datetime.strptime(R['composed'], '%Y-%m-%dT%H:%MZ')
    if T.date() != D.date():
        raise RuntimeError(f"the record is of {R['composed']}")
    ix = {s['id']: i for i, s in enumerate(stations)}; n = len(stations); t0 = dt.datetime(1970, 1, 1)
    ends = [D + dt.timedelta(hours=24 + 12 * k) for k in range(NP)]
    off, used = official(T, ends, np.array([s['lat'] for s in stations]), np.array([s['lon'] for s in stations]))
    P = [np.load(f)['p'] if os.path.exists(f) else np.full((24, n), np.nan, np.float32) for f in (os.path.join(cache, f'{D + dt.timedelta(days=k):%Y%m%d}.npz') for k in range(9))]
    P = np.concatenate(P); h0 = int((D - t0).total_seconds() // 3600); e_ = np.array([int((e - t0).total_seconds() // 3600) for e in ends]); S = {}
    for sid, days in zip(R['ids'], R['days']):
        i = ix.get(sid)
        if i is None:
            continue
        for a, b, v in days:
            k = round((a - days[0][0]) / 24 + 0.49) if a != days[0][0] else 0
            H = P[a - h0:b - h0, i]; got = np.isfinite(H).sum(); o = off[(e_ - 12 < b) & (e_ > a), i]
            o = o[np.isfinite(o)]                              # the official chances end at 00 UTC of the seventh day, inside day 6
            if b - h0 > len(P) or not len(o) or got < 0.9 * (b - a):      # wet or dry, a day counts only when it was reported: else only its wet stations would be left
                continue
            yes = bool((H >= 0.01).any())
            y = float(yes); f = (v, float(o.max())); q = S.setdefault(str(k), {'n': 0, 'events': 0, 'bs_ours': 0., 'bs_official': 0., 'rel_ours': np.zeros((len(BINS) - 1, 2), int), 'rel_official': np.zeros((len(BINS) - 1, 2), int)})
            q['n'] += 1; q['events'] += int(yes)
            for nm, x in zip(('ours', 'official'), f):
                q['bs_' + nm] += (x / 100 - y) ** 2; q['rel_' + nm][min(np.searchsorted(BINS, x, side='right') - 1, len(BINS) - 2)] += (1, int(yes))
    for q in S.values():
        for nm in ('rel_ours', 'rel_official'): q[nm] = q[nm].tolist()
    return {'composed': R['composed'], 'version': R['version'], 'official_files': used, 'leads': S}


def summary_shown(days):
    rows = [d['days'] for d in days if d.get('days')]
    if not rows:
        return None
    rng = np.random.default_rng(0); out = {'days': len(rows), 'first': rows[0]['composed'], 'last': rows[-1]['composed'], 'leads': {}}
    for k in [str(i) for i in range(7)] + ['1 to 6']:
        A = np.array([np.sum([[q['n'], q['events'], q['bs_ours'], q['bs_official']] for j, q in r['leads'].items() if j == k or (k == '1 to 6' and j != '0')] or [[0] * 4], 0) for r in rows], float); A = A[A[:, 0] > 0]
        if not len(A):
            continue
        g = lambda x: (x[:, 2].sum() - x[:, 3].sum()) / x[:, 0].sum(); s = [g(A[rng.integers(0, len(A), len(A))]) for _ in range(NBOOT)]; t = A.sum(0)
        out['leads'][k] = {'n': int(t[0]), 'freq': round(t[1] / t[0], 4), 'bs_ours': round(t[2] / t[0], 5), 'bs_official': round(t[3] / t[0], 5),
                           'ours_minus_official': [round(float(x), 5) for x in (g(A), np.percentile(s, 2.5), np.percentile(s, 97.5))]}
        for nm in ('rel_ours', 'rel_official'):
            out['leads'][k][nm] = np.sum([q[nm] for r in rows for j, q in r['leads'].items() if j == k or (k == '1 to 6' and j != '0')], 0).tolist()
    return out


def summary(days):
    out = {'days': [d['day'] for d in days], 'groups': {}}
    for g in ('all', 'west', 'east'):
        G = {}
        for k in range(1, NP + 1):
            rows = [d['periods'].get(g, {}).get(str(k)) for d in days]
            rows = [r for r in rows if r]
            if not rows:
                continue
            n = np.array([r['n'] for r in rows], float); a = np.array([r['bs_official'] for r in rows]); b = np.array([r['bs_nbm'] for r in rows])
            ev = np.array([r['events'] for r in rows], float)
            clim = ev.sum() / n.sum()
            bsc = (ev * (1 - clim) ** 2 + (n - ev) * clim ** 2).sum() / n.sum()
            rng = np.random.default_rng(0); m = len(rows)
            s = [(a[i].sum() - b[i].sum()) / n[i].sum() for i in (rng.integers(0, m, m) for _ in range(NBOOT))] if m > 1 else [(a.sum() - b.sum()) / n.sum()]
            G[str(k)] = {'n': int(n.sum()), 'freq': round(float(clim), 4), 'bs_official': round(float(a.sum() / n.sum()), 5),
                         'bs_nbm': round(float(b.sum() / n.sum()), 5), 'bss_official': round(float(1 - a.sum() / n.sum() / bsc), 4),
                         'bss_nbm': round(float(1 - b.sum() / n.sum() / bsc), 4),
                         'official_minus_nbm': [round(float((a.sum() - b.sum()) / n.sum()), 5), round(float(np.percentile(s, 2.5)), 5), round(float(np.percentile(s, 97.5)), 5)],
                         'rel_official': np.sum([r['rel_official'] for r in rows], 0).tolist(), 'rel_nbm': np.sum([r['rel_nbm'] for r in rows], 0).tolist()}
        out['groups'][g] = G
    shown = summary_shown(days)
    if shown:
        out['days_shown'] = shown
    return out


def markdown(s):
    L = [f"### Chance of precipitation, 12-hour periods ({len(s['days'])} issue days, {s['days'][0]} to {s['days'][-1]})", '',
         'Brier score (lower is better) and skill against the sample frequency; official minus NBM with a 95% interval over issue days '
         '(negative: the official forecast is better). Truth: 0.01 inch or more measured at the station.', '',
         '| Period (ends) | Rows | Frequency | Official BS | NBM BS | Official skill | NBM skill | Official minus NBM |', '|---|---|---|---|---|---|---|---|']
    for k, e in s['groups'].get('all', {}).items():
        d = e['official_minus_nbm']
        L.append(f"| {k} (day {(int(k) + 1) // 2}) | {e['n']} | {100 * e['freq']:.0f}% | {e['bs_official']:.4f} | {e['bs_nbm']:.4f} | "
                 f"{e['bss_official']:.3f} | {e['bss_nbm']:.3f} | {d[0]:+.4f} [{d[1]:+.4f}, {d[2]:+.4f}] |")
    q = s.get('days_shown')
    if q:
        L += ['', f"### The chance shown for whole days against the official one ({q['days']} mornings, {q['first'][:10]} to {q['last'][:10]})", '',
              'Brier score, lower is better; ours minus official with a 95% interval over mornings (negative: ours is better). Day 0 is what is left of today, without the radar.', '',
              '| Day | Rows | Wet | Ours | Official | Ours minus official |', '|---|---|---|---|---|---|']
        L += ['| %s | %d | %.0f%% | %.4f | %.4f | %+.4f [%+.4f, %+.4f] |' % (k, e['n'], 100 * e['freq'], e['bs_ours'], e['bs_official'], *e['ours_minus_official']) for k, e in q['leads'].items()]
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--stations', required=True); ap.add_argument('--p01', required=True)
    ap.add_argument('--record', help='folder of YYYYmmdd.json, the chances shown (worker/recordpop.mjs)'); ap.add_argument('--days'); ap.add_argument('--window', type=int, default=30); ap.add_argument('--md')
    a = ap.parse_args()
    stations = json.load(open(a.stations))
    today = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
    days = [dt.datetime.strptime(x, '%Y%m%d') for x in a.days.split(',')] if a.days else [today - dt.timedelta(days=8)]
    ddir = os.path.join(a.out, 'scores', 'pop', 'daily'); os.makedirs(ddir, exist_ok=True)
    for d in days:
        try:
            r = score_day(d, stations, a.p01)
        except Exception as e:
            print('failed', f'{d:%Y-%m-%d}', repr(e)[:300]); continue
        try:
            r['days'] = score_shown(d, stations, a.p01, a.record and os.path.join(a.record, f'{d:%Y%m%d}.json'))
        except Exception as e:
            print('the chances shown: failed', f'{d:%Y-%m-%d}', repr(e)[:300]); r['days'] = None
        json.dump(r, open(os.path.join(ddir, f'{d:%Y%m%d}.json'), 'w'), separators=(',', ':'))
        print('scored', r['day'], r['official_files'], flush=True)
    files = sorted(glob.glob(os.path.join(ddir, '*.json')))
    if a.days:
        files = [f for f in files if os.path.basename(f)[:8] in {f'{d:%Y%m%d}' for d in days}]
    files = files[-a.window:]
    if not files:
        print('nothing scored yet'); return 0
    s = summary([json.load(open(f)) for f in files])
    json.dump(s, open(os.path.join(a.out, 'scores', 'pop', 'summary.json'), 'w'), separators=(',', ':'))
    md = markdown(s); print(md)
    if a.md:
        open(a.md, 'a').write(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
