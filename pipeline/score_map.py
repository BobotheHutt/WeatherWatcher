#!/usr/bin/env python3
"""Score what the map shows (the radar loop, pipeline/radarvideo.py) against what stations reported falling (daily; docs/SYSTEM.md, Part 6).

    python pipeline/score_map.py RECORD_DIR OUT_DIR --stations FILE --wx WX_DIR [--last 2] [--days YYYYmmdd,...] [--window 30] [--md FILE]

RECORD_DIR holds record/map/YYYYmmdd/*.npz (each published loop at every station: how solid, snow, ice, reflectivity) and record/radar/ (pipeline/record.py;
the radar's coverage, and the pictures the map drew after 2 hours until 2026-12-22). Every moment recorded is paired with the station's report nearest to it,
within 10 minutes; stations without a report then, or outside the radar's coverage, are left out.

The map shows chances, so a faint color counts as a part (as in RESEARCH.md section 51, there by how solid): a cell drawn with s of the full color's strength on the page
(drawn(), site/radar.js) is s of a hit and 1 - s of a miss where the station reported precipitation, s of a false alarm where it did not. Products:
    map         what the map shows at that moment
    stay        what the map shows now, left where it is (the baseline)
    map_h, est_h, blend_h   at the whole hours after 2 hours only, on the same reports: the map; our estimate handed over to the HRRR's precipitation categories (0.5);
                the radar handed over to the HRRR (20 dBZ). The last two are what the map was made of until 2026-12-22 (the page faded the one with the other)
Next to them, by how solid it is drawn (SOLID): how often the station reported precipitation; and where the map draws precipitation (0.15 solid or more) and the
station names a kind: rain, snow or ice on the map against rain, snow or ice reported (mixed and unknown reports left out).

Writes, laid out as the keys in the R2 bucket: scores/map/daily/YYYYmmdd.json (counts of one issue day) and scores/map/summary.json (the last --window days, with
95% intervals over days). A day is scored again until every report up to 7 hours past its end can be in (--last counts back from yesterday)."""
import os, sys, glob, json, argparse, datetime as dt
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wxobs
from score_precip import BANDS, TH, PTH, match, band_sum, stats, csi_diff

PRODS = ('map', 'stay', 'map_h', 'est_h', 'blend_h')
GROUPS = ('all', 'snow', 'light', 'west', 'plains', 'east')
SOLID = (0.02, 0.15, 0.5, 0.75, 0.98)         # not drawn, then four steps of faint, then full color
SOLID_NAMES = ('not drawn', 'under 15%', '15 to 50%', '50 to 75%', '75 to 98%', 'full')
KIND = np.array([-1, 0, 0, 1, -1, 2, 2, -1])  # wxobs types -> rain, snow, ice
KINDS = ('rain', 'snow', 'ice')


def value(code):
    """the video's gray value -> 0 to 1"""
    return np.clip((code.astype(np.float32) - 16) / 219, 0, 1)


def drawn(solid):
    """how solid -> the share of the full color's strength the page draws (the last lines of the colors in site/radar.js: smoothstep(0.012, 0.95, solid))"""
    t = np.clip((solid - 0.012) / 0.938, 0, 1); return t * t * (3 - 2 * t)


def load(rdir, day):
    out = []
    for f in sorted(glob.glob(os.path.join(rdir, 'record', 'map', f'{day:%Y%m%d}', '*.npz'))):
        r = dict(np.load(f)); g = os.path.join(rdir, 'record', 'radar', f'{day:%Y%m%d}', os.path.basename(f))
        if not os.path.exists(g): print('no radar record for', os.path.basename(f), '; left out'); continue
        r['radar'] = dict(np.load(g)); r['t0'] = dt.datetime.strptime(os.path.basename(f)[:14], '%Y%m%d%H%M%S').replace(tzinfo=dt.timezone.utc).timestamp(); out.append(r)
    return out


def older(R, m):
    """the older pictures at the whole hour within 2 minutes of minute m (est, blend), or None"""
    k = [i for i, x in enumerate(R['minutes']) if R['kind'][i] == 3 and abs(int(x) - m) <= 2]
    if not k or 'pminutes' not in R: return None
    p = np.flatnonzero(R['pminutes'] == R['minutes'][k[0]])
    return (R['pat'][p[0]] >= PTH, R['at'][k[0]] >= TH, (R['pat'][p[0]] > 0) & (R['at'][k[0]] > 0)) if len(p) else None


def score(recs, obs, lon):
    nst = len(lon); gmask = {'all': np.ones(nst, bool), 'west': lon < -105, 'plains': (lon >= -105) & (lon < -90), 'east': lon >= -90}
    M = match(obs, nst, np.concatenate([r['t0'] + 60 * r['minutes'].astype(np.int64) for r in recs]))
    C = {g: {p: {} for p in PRODS} for g in GROUPS}; S, K, row = {}, {}, 0
    for r in recs:
        R = r['radar']; now = np.flatnonzero(R['minutes'] == 0); s0 = np.flatnonzero(r['minutes'] == 0)
        if not len(now) or not len(s0): row += len(r['minutes']); continue
        cov = R['at'][now[0]] > 0; stay = drawn(value(r['shown'][s0[0], 0]))
        for k, m in enumerate(r['minutes']):
            mk = M[row + k]; have = (mk >= 0) & cov & (r['shown'][k, 0] > 0); m = int(m)
            y = np.zeros(nst, bool); ty = np.zeros(nst, np.int8); it = np.zeros(nst, np.int8)
            y[have] = obs['precip'][mk[have]] == 1; ty[have] = obs['typ'][mk[have]]; it[have] = obs['inten'][mk[have]]
            so, sn, ic = (value(x) for x in r['shown'][k, :3]); s = drawn(so); P = {'map': (s, have)}
            if m: P['stay'] = (stay, have)
            o = older(R, m) if m > 120 else None
            if o: both = have & o[2]; P.update(map_h=(s, both), est_h=(o[0].astype(np.float32), both), blend_h=(o[1].astype(np.float32), both))
            for g in GROUPS:
                gm = ((ty == 0) | (ty == 3)) if g == 'snow' else (it <= 1) if g == 'light' else gmask[g]
                for p, (f, ok) in P.items():
                    w = ok & gm; a, b = f[w], y[w]
                    if not w.any(): continue
                    c = C[g][p].setdefault(str(m), [0., 0., 0., 0]); c[0] += float(a[b].sum()); c[1] += float(a[~b].sum()); c[2] += float((1 - a[b]).sum()); c[3] += int(w.sum())
            q = np.digitize(so[have], SOLID); t = S.setdefault(str(m), [[0, 0] for _ in SOLID_NAMES])
            for i in range(len(SOLID_NAMES)): t[i][0] += int((q == i).sum()); t[i][1] += int((y[have] & (q == i)).sum())
            w = have & y & (so >= 0.15) & (KIND[ty] >= 0); d = np.where(ic > .5, 2, np.where(sn > .5, 1, 0)); t = K.setdefault(str(m), [[0] * 3 for _ in KINDS])
            for i, j in zip(d[w], KIND[ty[w]]): t[i][j] += 1
        row += len(r['minutes'])
    for g in C.values():
        for p in g.values():
            for c in p.values(): c[:3] = [round(x, 2) for x in c[:3]]
    return {'issues': len(recs), 'counts': C, 'solid': S, 'kinds': K,
            'note': 'counts: [hits, false alarms, misses, rows] by lead in minutes; solid: [reports, with precipitation] for ' + ', '.join(SOLID_NAMES) + '; kinds: rain, snow, ice on the map (rows) against reported'}


def score_day(rdir, wxdir, stations, day):
    recs = load(rdir, day)
    if not recs: return None
    if any(list(r[k]['ids'] if k else r['ids']) != [s['id'] for s in stations] for r in recs for k in ('', 'radar')): raise SystemExit('the record and the station list differ in their stations')
    T = [wxobs.table(d, stations, wxdir) for d in (day, day + dt.timedelta(days=1))]
    return {'day': f'{day:%Y-%m-%d}', **score(recs, {k: np.concatenate([t[k] for t in T]) for k in ('st', 't', 'precip', 'typ', 'inten')}, np.array([s['lon'] for s in stations]))}


def summary(days):
    out = {'days': [d['day'] for d in days], 'bands': [b[0] for b in BANDS], 'groups': {}, 'solid': {}, 'solid_names': SOLID_NAMES, 'kinds': {}}
    for g in GROUPS:
        G = {}
        for nm, lo, hi in BANDS:
            A = {p: np.array([band_sum(d['counts'][g].get(p, {}), lo, hi) for d in days]) for p in PRODS}; e = {}
            for p, a in A.items():
                a = a[a[:, 3] > 0]
                if len(a): e[p] = {**stats(a), 'rows': int(a[:, 3].sum())}
            for a, b in (('map', 'stay'), ('map_h', 'est_h'), ('map_h', 'blend_h')):
                ok = (A[a][:, 3] > 0) & (A[b][:, 3] > 0)
                if ok.any(): e[f'{a}_minus_{b}_csi'] = csi_diff(A[a][ok], A[b][ok])
            if e: G[nm] = e
        out['groups'][g] = G
    for nm, lo, hi in BANDS:
        for k in ('solid', 'kinds'):
            v = [x for d in days for m, x in d[k].items() if lo <= int(m) <= hi]
            if v: out[k][nm] = np.sum(v, 0).tolist()
    return out


def markdown(s):
    pct = lambda x: f'{100 * x[0]:.0f}% [{100 * x[1]:.0f}, {100 * x[2]:.0f}]'; dif = lambda x: f'{x[0]:+.3f} [{x[1]:+.3f}, {x[2]:+.3f}]' if x else ''
    L = [f"### What the map shows against station reports ({len(s['days'])} days, {s['days'][0]} to {s['days'][-1]})", '',
         'Precipitation at the moment shown; faint color counts as a part. "Stays put": what the map shows now, left where it is. Intervals: 95% over days.', '']
    for g, nm in (('all', 'All reports'), ('snow', 'Snow or no precipitation'), ('light', 'Light or no precipitation'), ('west', 'West of 105 W'), ('plains', '105 W to 90 W'), ('east', 'East of 90 W')):
        if not s['groups'].get(g): continue
        L += [f'**{nm}**', '', '| Lead | Reports | CSI | POD | FAR | Bias | Stays put CSI | Map minus stays put |', '|---|---|---|---|---|---|---|---|']
        for b in s['bands']:
            e = s['groups'][g].get(b) or {}; r = e.get('map')
            if r: L.append(f"| {b} | {r['rows']} | {pct(r['csi'])} | {pct(r['pod'])} | {pct(r['far'])} | {r['bias'][0]:.2f} | {pct(e['stay']['csi']) if 'stay' in e else ''} | {dif(e.get('map_minus_stay_csi'))} |")
        L.append('')
    G = s['groups'].get('all', {}); rows = [(b, G[b]) for b in s['bands'] if 'map_h' in (G.get(b) or {})]
    if rows:
        L += ['**The map against the pictures it was made of until 2026-12-22, at whole hours, the same reports**', '', '| Lead | Reports | Map: CSI, bias | Estimate to HRRR: CSI, bias | Radar to HRRR: CSI, bias | Map minus estimate | Map minus radar |', '|---|---|---|---|---|---|---|']
        two = lambda r: f"{pct(r['csi'])}, {r['bias'][0]:.2f}"
        L += [f"| {b} | {e['map_h']['rows']} | {two(e['map_h'])} | {two(e['est_h'])} | {two(e['blend_h'])} | {dif(e.get('map_h_minus_est_h_csi'))} | {dif(e.get('map_h_minus_blend_h_csi'))} |" for b, e in rows] + ['']
    L += ['**How often precipitation was reported, by how solid the map draws it** (reports in brackets)', '', '| Lead | ' + ' | '.join(s['solid_names']) + ' |', '|---' * (1 + len(s['solid_names'])) + '|']
    L += [f'| {b} | ' + ' | '.join(f'{100 * w / n:.0f}% ({n})' if n else '' for n, w in s['solid'][b]) + ' |' for b in s['bands'] if b in s['solid']]
    L += ['', '**Kind, where the map draws precipitation and the station names a kind**', '', '| Lead | Reports | Same kind | ' + ' | '.join(f'{k} reported: map the same' for k in KINDS) + ' |', '|---|---|---|---|---|---|']
    for b in s['bands']:
        k = np.array(s['kinds'].get(b, np.zeros((3, 3))))
        if k.sum(): L.append(f'| {b} | {int(k.sum())} | {100 * np.trace(k) / k.sum():.0f}% | ' + ' | '.join(f'{100 * k[i, i] / k[:, i].sum():.0f}% ({int(k[:, i].sum())})' if k[:, i].sum() else '' for i in range(3)) + ' |')
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('record'); ap.add_argument('out'); ap.add_argument('--stations', required=True); ap.add_argument('--wx', required=True)
    ap.add_argument('--last', type=int, default=2); ap.add_argument('--days'); ap.add_argument('--window', type=int, default=30); ap.add_argument('--md'); a = ap.parse_args(); st = json.load(open(a.stations))
    today = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
    days = [dt.datetime.strptime(x, '%Y%m%d') for x in a.days.split(',')] if a.days else [today - dt.timedelta(days=k) for k in range(a.last, 0, -1)]
    root = os.path.join(a.out, 'scores', 'map'); os.makedirs(os.path.join(root, 'daily'), exist_ok=True)
    for d in days:
        r = score_day(a.record, a.wx, st, d)
        if r is None: print('no record of the map for', f'{d:%Y-%m-%d}'); continue
        json.dump(r, open(os.path.join(root, 'daily', f'{d:%Y%m%d}.json'), 'w'), separators=(',', ':'))
    files = sorted(glob.glob(os.path.join(root, 'daily', '*.json')))[-a.window:]
    if not files: print('nothing scored yet'); return 0
    s = summary([json.load(open(f)) for f in files]); json.dump(s, open(os.path.join(root, 'summary.json'), 'w'), separators=(',', ':')); md = markdown(s); print(md)
    if a.md: open(a.md, 'a').write(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
