#!/usr/bin/env python3
"""Score the published precipitation products against what stations reported falling (daily; docs/SYSTEM.md, Part 6).

    python pipeline/score_precip.py RECORD_DIR OUT_DIR --stations FILE --wx WX_DIR [--last 2] [--days YYYYmmdd,...] [--window 30] [--md FILE]

RECORD_DIR holds the radar record (record/radar/YYYYmmdd/*.npz, pipeline/record.py): each radar run's frames at every station, sampled as
the page samples a place ("at" the 4.4 km pixel, "near" the largest value within about 10 km). WX_DIR caches the station reports
(pipeline/wxobs.py), fetched when missing. Each frame of an issue at T with lead L is paired with the station's report nearest T+L, within
10 minutes; frames with no such report, or with no radar coverage at the station, are left out.

What is scored (precipitation yes or no; the page counts 20 dBZ and more as precipitation, site/app.js RAIN_DBZ):
    radar      lead 0: the radar now at a place without a station (at >= 20 dBZ); leads 5 to 90 minutes: the radar forecast; 95 to 120:
               its extension; 125 to 400: the hourly radar-to-HRRR blend
    persist    the radar now carried unchanged to every lead (the baseline a forecast must beat)
    page       lead 0 only: the page's reflectivity rule at the station itself (at >= 20 dBZ, or near >= 20 dBZ when the station's report
               says it is precipitating); the page used it until 2026-12-13 and still does when a run has no flag frames
    flag       runs with estimate frames (record.py pat, pnear; the learned estimate since 2026-12-13, the MRMS flag before): value >= 0.5 at the place, now and carried along
               the motion to 90 minutes
    flagpersist  the flag now carried unchanged (its baseline)
    pageflag   lead 0 only: what the page says with the flag frames (precipNow: share >= 0.5 at the place, or within about 10 km when the
               station's report says it is precipitating)
After 2 hours radar and flag are the pictures the map drew until 2026-12-22; what it shows now is scored by pipeline/score_map.py.
Groups: all reports; "snow": reports of snow or of no precipitation (the other types left out); "light": reports of light precipitation
or of none (moderate and heavy left out); the West (west of 105 W), the Plains (105 W
to 90 W), the East.

Writes, laid out as the keys in the R2 bucket:
    scores/precip/daily/YYYYmmdd.json   for the issue days scored: counts (hits, false alarms, misses, rows) by group, product and lead
    scores/precip/summary.json          the last --window days of OUT_DIR/scores/precip/daily: by group, product and lead band, CSI, POD,
                                        FAR and bias with 95% intervals over days, and the CSI of radar minus persist with its interval
An issue day is scored once every report up to 7 hours past its end can be in the archive (--last counts back from yesterday).
"""
import os, sys, glob, json, argparse, datetime as dt
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wxobs

TH = 21                       # image code of 20 dBZ (codes are 1 + dBZ; 0 = no coverage)
PTH = 11                      # flag frames: code of a precipitating share of 0.5 (codes are 1 + round(20 x share); site/app.js PRECIP_SHARE)
PRODS = ('radar', 'persist', 'page', 'flag', 'flagpersist', 'pageflag')
WIN = 600                     # seconds between the frame's time and the report
BANDS = [('now', 0, 0), ('5 to 30 min', 5, 30), ('35 to 60 min', 35, 60), ('65 to 90 min', 65, 90), ('95 to 120 min', 95, 120),
         ('2 to 4 h', 121, 240), ('4 to 6.7 h', 241, 400)]
GROUPS = ('all', 'snow', 'light', 'west', 'plains', 'east')
NBOOT = 2000


def load_records(rdir, day):
    out = []
    for f in sorted(glob.glob(os.path.join(rdir, 'record', 'radar', f'{day:%Y%m%d}', '*.npz'))):
        d = dict(np.load(f))
        d['t0'] = dt.datetime.strptime(os.path.basename(f)[:14], '%Y%m%d%H%M%S').replace(tzinfo=dt.timezone.utc).timestamp()
        out.append(d)
    return out


def match(obs, nst, V):
    """index of the report nearest each valid time, per station: (len(V), nst), -1 where none within WIN"""
    M = np.full((len(V), nst), -1, np.int64)
    order = np.lexsort((obs['t'], obs['st']))
    st, t = obs['st'][order], obs['t'][order]
    starts = np.searchsorted(st, np.arange(nst + 1))
    for s in range(nst):
        a, b = starts[s], starts[s + 1]
        if a == b:
            continue
        ts = t[a:b]
        k = np.clip(np.searchsorted(ts, V), 1, len(ts) - 1) if len(ts) > 1 else np.zeros(len(V), int)
        if len(ts) > 1:
            k = np.where(np.abs(ts[k - 1] - V) <= np.abs(ts[k] - V), k - 1, k)
        ok = np.abs(ts[k] - V) <= WIN
        M[ok, s] = order[a + k[ok]]
    return M


def score_day(rdir, wxdir, stations, day, csv=None):
    recs = load_records(rdir, day)
    if not recs:
        return None
    ids = [s['id'] for s in stations]
    if list(recs[0]['ids']) != ids:
        raise SystemExit('the record and the station list differ in their stations')
    nst = len(ids)
    obs = {k: [] for k in ('st', 't', 'precip', 'typ', 'inten')}
    for d in (day, day + dt.timedelta(days=1)):
        c = csv(d) if csv else None
        if csv and not c:
            continue
        T = wxobs.table(d, stations, wxdir, csv=c)
        for k in obs:
            obs[k].append(T[k])
    obs = {k: np.concatenate(v) for k, v in obs.items()}
    lon = np.array([s['lon'] for s in stations])
    gmask = {'all': np.ones(nst, bool), 'west': lon < -105, 'plains': (lon >= -105) & (lon < -90), 'east': lon >= -90}
    V = np.concatenate([r['t0'] + 60 * r['minutes'].astype(np.int64) for r in recs])
    M = match(obs, nst, V)
    C = {g: {p: {} for p in PRODS} for g in GROUPS}
    row = 0
    for r in recs:
        at, near, mins = r['at'], r['near'], r['minutes']
        i0 = int(np.flatnonzero(mins == 0)[0]) if (mins == 0).any() else None
        if i0 is None:
            row += len(mins); continue
        cov = at[i0] > 0
        now = at[i0] >= TH
        pm = r.get('pminutes'); pidx = {int(m): j for j, m in enumerate(pm)} if pm is not None else {}
        pat, pnear = r.get('pat'), r.get('pnear')
        pnow = pat[pidx[0]] >= PTH if 0 in pidx else None
        for k, m in enumerate(mins):
            mk = M[row + k]; have = (mk >= 0) & cov
            y = np.zeros(nst, bool); ty = np.zeros(nst, np.int8); it = np.zeros(nst, np.int8)
            y[have] = obs['precip'][mk[have]] == 1; ty[have] = obs['typ'][mk[have]]; it[have] = obs['inten'][mk[have]]
            prods = {'radar': at[k] >= TH, 'persist': now} if m > 0 else {'radar': now, 'page': now | ((near[i0] >= TH) & y)}
            if pnow is not None and int(m) in pidx:
                if m > 0:
                    prods.update(flag=pat[pidx[int(m)]] >= PTH, flagpersist=pnow)
                else:
                    prods.update(flag=pnow, pageflag=pnow | ((pnear[pidx[0]] >= PTH) & y))
            for g in GROUPS:
                gm = have & (((ty == 0) | (ty == 3)) if g == 'snow' else (it <= 1) if g == 'light' else gmask[g])
                if not gm.any():
                    continue
                yy = y[gm]
                for p, f in prods.items():
                    ff = f[gm]
                    c = C[g][p].setdefault(str(int(m)), [0, 0, 0, 0])
                    c[0] += int((ff & yy).sum()); c[1] += int((ff & ~yy).sum()); c[2] += int((~ff & yy).sum()); c[3] += int(gm.sum())
        row += len(mins)
    return {'day': f'{day:%Y-%m-%d}', 'issues': len(recs), 'counts': C,
            'note': 'counts are [hits, false alarms, misses, rows]; leads in minutes; 20 dBZ, or a flag share of 0.5; reports within 10 minutes'}


def band_sum(c, lo, hi):
    a = np.zeros(4)
    for m, v in c.items():
        if lo <= int(m) <= hi:
            a += v
    return a


def stats(per_day):
    """per_day: (days, 4) counts -> CSI, POD, FAR, bias with intervals over days"""
    def f(a):
        h, fa, mi, _ = a
        return [h / max(h + fa + mi, 1), h / max(h + mi, 1), fa / max(h + fa, 1), (h + fa) / max(h + mi, 1)]
    v = f(per_day.sum(0))
    rng = np.random.default_rng(0); n = len(per_day)
    B = np.array([f(per_day[rng.integers(0, n, n)].sum(0)) for _ in range(NBOOT)]) if n > 1 else np.array([v])
    lo, hi = np.percentile(B, 2.5, 0), np.percentile(B, 97.5, 0)
    return {k: [round(float(v[i]), 4), round(float(lo[i]), 4), round(float(hi[i]), 4)] for i, k in enumerate(('csi', 'pod', 'far', 'bias'))}


def csi_diff(A, B):
    def c(a):
        return a[0] / max(a[0] + a[1] + a[2], 1)
    v = c(A.sum(0)) - c(B.sum(0)); rng = np.random.default_rng(1); n = len(A)
    s = [c(A[k].sum(0)) - c(B[k].sum(0)) for k in (rng.integers(0, n, n) for _ in range(NBOOT))] if n > 1 else [v]
    return [round(float(v), 4), round(float(np.percentile(s, 2.5)), 4), round(float(np.percentile(s, 97.5)), 4)]


def summary(days):
    out = {'days': [d['day'] for d in days], 'bands': [b[0] for b in BANDS], 'groups': {}}
    for g in GROUPS:
        G = {}
        for nm, lo, hi in BANDS:
            e = {}
            for p in PRODS:
                A = np.array([band_sum(d['counts'][g].get(p, {}), lo, hi) for d in days])
                if A[:, 3].sum() == 0:
                    continue
                e[p] = {**stats(A), 'rows': int(A[:, 3].sum())}
            if 'radar' in e and 'persist' in e:
                e['radar_minus_persist_csi'] = csi_diff(np.array([band_sum(d['counts'][g]['radar'], lo, hi) for d in days]),
                                                        np.array([band_sum(d['counts'][g]['persist'], lo, hi) for d in days]))
            if 'flag' in e and 'flagpersist' in e:
                e['flag_minus_persist_csi'] = csi_diff(np.array([band_sum(d['counts'][g].get('flag', {}), lo, hi) for d in days]),
                                                       np.array([band_sum(d['counts'][g].get('flagpersist', {}), lo, hi) for d in days]))
            if e:
                G[nm] = e
        out['groups'][g] = G
    return out


def markdown(s):
    pct = lambda x: f'{100 * x[0]:.0f}% [{100 * x[1]:.0f}, {100 * x[2]:.0f}]'
    L = [f"### Precipitation against station reports ({len(s['days'])} days, {s['days'][0]} to {s['days'][-1]})", '',
         'Precipitation yes or no at 20 dBZ ("our estimate" rows: the learned estimate at 0.5), against the station report nearest the valid time. "Now" is the radar at a place without a station; '
         'the page row is what the page says at the station itself. Intervals: 95% over days.', '',
         'After 2 hours these rows are the pictures the map drew until 2026-12-22, kept for comparison; what the map shows now is scored in the next table (pipeline/score_map.py).', '']
    for g, nm in (('all', 'All reports'), ('snow', 'Snow or no precipitation'), ('light', 'Light or no precipitation'), ('west', 'West of 105 W')):
        G = s['groups'].get(g, {})
        if not G:
            continue
        L += [f'**{nm}**', '', '| Lead | Rows | CSI | POD | FAR | Bias | Persistence CSI | CSI minus persistence |', '|---|---|---|---|---|---|---|---|']
        for b in s['bands']:
            e = G.get(b)
            if not e or 'radar' not in e:
                continue
            r = e['radar']
            ps = pct(e['persist']['csi']) if 'persist' in e else ''
            df = e.get('radar_minus_persist_csi')
            L.append(f"| {b} | {r['rows']} | {pct(r['csi'])} | {pct(r['pod'])} | {pct(r['far'])} | {r['bias'][0]:.2f} | {ps} | "
                     + (f'{df[0]:+.3f} [{df[1]:+.3f}, {df[2]:+.3f}]' if df else '') + ' |')
            if b == 'now' and 'page' in e:
                p = e['page']
                L.append(f"| now, page at the station (20 dBZ rule) | {p['rows']} | {pct(p['csi'])} | {pct(p['pod'])} | {pct(p['far'])} | {p['bias'][0]:.2f} | | |")
            if 'flag' in e:
                r = e['flag']; ps = pct(e['flagpersist']['csi']) if 'flagpersist' in e else ''; df = e.get('flag_minus_persist_csi')
                L.append(f"| {b}, our estimate | {r['rows']} | {pct(r['csi'])} | {pct(r['pod'])} | {pct(r['far'])} | {r['bias'][0]:.2f} | {ps} | "
                         + (f'{df[0]:+.3f} [{df[1]:+.3f}, {df[2]:+.3f}]' if df else '') + ' |')
            if b == 'now' and 'pageflag' in e:
                p = e['pageflag']
                L.append(f"| now, page at the station (our estimate) | {p['rows']} | {pct(p['csi'])} | {pct(p['pod'])} | {pct(p['far'])} | {p['bias'][0]:.2f} | | |")
        L.append('')
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('record'); ap.add_argument('out')
    ap.add_argument('--stations', required=True); ap.add_argument('--wx', required=True)
    ap.add_argument('--last', type=int, default=2); ap.add_argument('--days'); ap.add_argument('--window', type=int, default=30)
    ap.add_argument('--md'); ap.add_argument('--csv', help='research: directory of IEM METAR files YYYYmmdd.csv.gz used instead of fetching')
    a = ap.parse_args()
    stations = json.load(open(a.stations))
    if a.days:
        days = [dt.datetime.strptime(x, '%Y%m%d') for x in a.days.split(',')]
    else:
        today = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
        days = [today - dt.timedelta(days=k) for k in range(a.last, 0, -1)]
    csv = (lambda d: (lambda p: p if os.path.exists(p) else None)(os.path.join(a.csv, f'{d:%Y%m%d}.csv.gz'))) if a.csv else None
    ddir = os.path.join(a.out, 'scores', 'precip', 'daily'); os.makedirs(ddir, exist_ok=True)
    for d in days:
        r = score_day(a.record, a.wx, stations, d, csv)
        if r is None:
            print('no record for', f'{d:%Y-%m-%d}'); continue
        json.dump(r, open(os.path.join(ddir, f'{d:%Y%m%d}.json'), 'w'), separators=(',', ':'))
        print('scored', r['day'], 'issues', r['issues'], flush=True)
    files = sorted(glob.glob(os.path.join(ddir, '*.json')))
    if a.days:
        keep = {f'{d:%Y%m%d}.json' for d in days}
        files = [f for f in files if os.path.basename(f) in keep]
    files = files[-a.window:]
    if not files:
        print('nothing scored yet'); return 0
    s = summary([json.load(open(f)) for f in files])
    json.dump(s, open(os.path.join(a.out, 'scores', 'precip', 'summary.json'), 'w'), separators=(',', ':'))
    md = markdown(s)
    print(md)
    if a.md:
        open(a.md, 'a').write(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
