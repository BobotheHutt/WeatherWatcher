#!/usr/bin/env python3
"""Score what the site showed in Alaska, Hawaii and Puerto Rico against what was measured, beside the NBM's own (daily; docs/RESEARCH.md section 82).

    python pipeline/score_areas.py RECORD OUT --truth DIR --gauges DIR [--window 30] [--md FILE]

RECORD: YYYYmmddHH.json (worker/recordareas.mjs, 02, 08, 14 and 20 UTC). GAUGES: hawaii.json and puertorico.json, the state of their gauges (pipeline/gauges.py: 31 days, wet or dry by the hour).
TRUTH keeps the airports' days (YYYYmmdd.npz: something falling at the middle of each hour, the temperature on each hour), made from pipeline/iem.py where missing.
The chance: Hawaii and Puerto Rico, 0.01 in or more in the hour at the gauges and airports (a gauge dry for a month beside wet ones, or wet over half the time, is left out). Alaska, as the site means it there, rain or snow falling in the report nearest the middle of the hour (within 35 minutes): the NBM's chance means 0.01 in, so its score there tells little.
A day or night: in any of its hours; dry when at least 9 in 10 of them are known and dry. Temperature: the report nearest the hour, within 15 minutes, at the airports; within 25 deg F of the NBM.
Writes scores/areas/daily/YYYYmmdd.json (h: the hours, when the 49 after the day's last record are over; d: the days and nights, 7 days after) and scores/areas/summary.json (the last --window days: ours, the NBM's, the difference and its 95% interval over days, said and fell).
Exits 1 when no record has come for two days, or when, over 10 days or more, ours is worse than the NBM's by over 3% with an interval above zero: GitHub then writes to the owner."""
import argparse, bisect, collections, datetime as dt, glob, json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import gauges, iem
EP, H = dt.datetime(1970, 1, 1), dt.timedelta(hours=1); FALLS = __import__('re').compile('RA|DZ|SN|SG|PL|IC|GS|GR|UP|SH'); hour = lambda t: int((t - EP).total_seconds() // 3600)
BANDS = [('now to 5 h', 0, 5), ('6 to 12 h', 6, 12), ('13 to 24 h', 13, 24), ('25 to 48 h', 25, 48)]; ORDER = ['chance', 'day', 'night', 'temperature', *(b[0] for b in BANDS), 'today', 'tonight', 'tomorrow', 'tomorrow night', 'days 2 to 5', 'nights 2 to 5']; NAME = {'alaska': 'Alaska', 'hawaii': 'Hawaii', 'puertorico': 'Puerto Rico'}; BINS = (0, .1, .3, .5, .7, .9, 1.01)


def airports(day, cache):
    """-> {id: (falls: 24, 1 0 or nan, the hour from h:00; temp: 24, on h + 1:00)}"""
    f = f'{cache}/{day:%Y%m%d}.npz'
    if not os.path.exists(f):
        R = collections.defaultdict(list)
        for r in [*iem.day(day, 3), *iem.day(day, 4)]:
            s = r['station']
            if len(s) == 4 and s[:2] in ('PA', 'PF', 'PH', 'PO', 'TJ', 'TI', 'PP'): R[s].append((dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M'), r))
        ids = sorted(R); W, T = np.full((len(ids), 24), np.nan, np.float32), np.full((len(ids), 24), np.nan, np.float32)
        for k, s in enumerate(ids):
            q = sorted(R[s], key=lambda x: x[0]); t = [x[0] for x in q]; near = lambda m: min((j for j in (bisect.bisect_left(t, m) - 1, bisect.bisect_left(t, m)) if 0 <= j < len(t)), key=lambda j: abs(t[j] - m))
            for h in range(24):
                m = day + h * H; j = near(m + H / 2); r = q[j][1]
                if abs(t[j] - m - H / 2) <= dt.timedelta(minutes=35) and (r['wxcodes'] or 'AO2' in r['metar'] or ' AUTO ' not in r['metar']): W[k, h] = bool(FALLS.search(gauges.falling(r['wxcodes'])))
                L = [j for j in range(len(t)) if abs(t[j] - m - H) <= dt.timedelta(minutes=15) and q[j][1]['tmpf']]
                if L: T[k, h] = float(q[min(L, key=lambda j: abs(t[j] - m - H))][1]['tmpf'])
        os.makedirs(cache, exist_ok=True); iem.save(f, ids=ids, falls=W, temp=T)
    z = np.load(f); return {str(s): (w, t) for s, w, t in zip(z['ids'], z['falls'], z['temp'])}
def rain(path):
    """-> {id: {hour: wet}} of the gauges fit to score with"""
    S = json.load(open(path)); e = hour(dt.datetime.strptime(S['end'], gauges.F)); o, X = {}, {}
    for i, (lon, lat, c) in S['st'].items():
        v = {e - len(c) + 1 + k: q == '1' for k, q in enumerate(c) if q != '-'}
        if len(v) >= 24: o[i] = v; X[i] = (lon * 104, lat * 111.2, float(np.mean(list(v.values()))))
    ok = lambda i: X[i][2] <= .5 and not (X[i][2] == 0 and sum(np.hypot(X[i][0] - x, X[i][1] - y) < 15 and w > .03 for x, y, w in X.values()) >= 3); return {i: v for i, v in o.items() if ok(i)}


def add(D, key, p, b, y):                                      # sums: rows, ours, the NBM's, what fell; and said and fell by bin
    q = D.setdefault(key, {'n': 0, 'o': 0., 'b': 0., 'y': 0, 'r': [[0, 0., 0] for _ in BINS[1:]]}); q['n'] += 1; q['o'] += (p - y) ** 2; q['b'] += (b - y) ** 2; q['y'] += y; r = q['r'][min(int(np.searchsorted(BINS, p, side='right')) - 1, len(BINS) - 2)]; r[0] += 1; r[1] += p; r[2] += y
def score(files, wet, temp, what):
    D = {}
    for f in files:
        for x in json.load(open(f))['places']:
            a, s, t0 = x['a'], x['s'], x['t0']; w = wet(a, s)
            if what == 'h':
                for k, (p, b) in enumerate(zip(x['p'], x['pb'])):
                    y = w(t0 + k); n = next(n for n, i, j in BANDS if i <= k <= j)
                    if None not in (p, b, y): add(D, f'{a}|chance|{n}', p / 100, b / 100, int(y))
                for k, (p, b) in enumerate(zip(x.get('t', []), x.get('tb', []))):
                    y = temp(s, t0 + k) if k else None; n = next(n for n, i, j in BANDS if i <= k <= j)
                    if None not in (p, b, y) and abs(y - b) <= 25: q = D.setdefault(f'{a}|temperature|{n}', {'n': 0, 'o': 0., 'b': 0.}); q['n'] += 1; q['o'] += abs(p - y); q['b'] += abs(b - y)
            else:
                for night, names in ((0, ('today', 'tomorrow', 'days 2 to 5')), (1, ('tonight', 'tomorrow night', 'nights 2 to 5'))):
                    for k, (t, e, _, p, b) in enumerate([d for d in x['d'] if d[2] == night]):
                        v = [w(h) for h in range(t, e)]; kn = [u for u in v if u is not None]
                        if v and (any(kn) or len(kn) >= .9 * len(v)): add(D, f"{a}|{'night' if night else 'day'}|{names[min(k, 2)]}", p / 100, b / 100, int(any(kn)))
    return D


def summary(out, window):
    F = sorted(glob.glob(f'{out}/scores/areas/daily/2*.json'))[-window - 7:]; J = {os.path.basename(f)[:8]: json.load(open(f)) for f in F}; S = collections.defaultdict(dict); rng = np.random.default_rng(1); o = {}
    for d, j in J.items():
        for w in ('h', 'd'):
            for k, q in (j.get(w) or {}).items(): S[k][d] = q
    for k, Q in S.items():
        Q = dict(sorted(Q.items())[-window:]); n, a, b = (np.array([q[c] for q in Q.values()], float) for c in ('n', 'o', 'b')); i = rng.integers(0, len(n), (2000, len(n))); e = (a - b)[i].sum(1) / n[i].sum(1); r = {'days': len(n), 'rows': int(n.sum()), 'ours': round(a.sum() / n.sum(), 4), 'nbm': round(b.sum() / n.sum(), 4), 'diff': [round(float(x), 4) for x in ((a - b).sum() / n.sum(), *np.percentile(e, [2.5, 97.5]))]}
        if 'y' in next(iter(Q.values())): R = np.array([q['r'] for q in Q.values()], float).sum(0); r['said_fell'] = [[int(c), round(100 * s / c), round(100 * y / c)] for c, s, y in R if c >= 30]; r['fell'] = round(100 * sum(q['y'] for q in Q.values()) / n.sum(), 1)
        o[k] = r
    return {'made': dt.datetime.now(dt.timezone.utc).isoformat()[:19] + 'Z', 'scores': o}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('record'); ap.add_argument('out'); ap.add_argument('--truth', required=True); ap.add_argument('--gauges', required=True); ap.add_argument('--window', type=int, default=30); ap.add_argument('--md'); a = ap.parse_args(); now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    os.makedirs(f'{a.out}/scores/areas/daily', exist_ok=True); G = {k: rain(f'{a.gauges}/{k}.json') if os.path.exists(f'{a.gauges}/{k}.json') else {} for k in ('hawaii', 'puertorico')}; A = {}
    def at(s, h, c):                                           # c 0: falling in the hour from h; 1: the temperature on h
        t = EP + (h - c) * H; d = dt.datetime(t.year, t.month, t.day)
        if d not in A: A[d] = airports(d, a.truth) if d + 27 * H < now else {}
        v = A[d].get(s); return None if v is None or not np.isfinite(v[c][t.hour]) else float(v[c][t.hour])
    wet = lambda ar, s: (lambda h: at(s, h, 0)) if ar == 'alaska' else G[ar].get(s, {}).get; by = collections.defaultdict(list); [by[os.path.basename(f)[:8]].append(f) for f in sorted(glob.glob(f'{a.record}/2*.json'))]
    for d, F in by.items():
        f = f'{a.out}/scores/areas/daily/{d}.json'; J = json.load(open(f)) if os.path.exists(f) else {}; X = dt.datetime.strptime(d, '%Y%m%d')
        for w, wait in (('h', 77), ('d', 24 * 7 + 5)):         # the last record of the day at 20 UTC, 49 hours, and the reports of that day in; days 2 to 5 end 6 days later
            if w not in J and X + wait * H < now: J[w] = score(F, wet, lambda s, h: at(s, h, 1), w); print(f'scored {d} {w}: {len(F)} records, {sum(q["n"] for q in J[w].values())} rows', flush=True)
        if J: json.dump(J, open(f, 'w'), separators=(',', ':'))
    S = summary(a.out, a.window); json.dump(S, open(f'{a.out}/scores/areas/summary.json', 'w'), separators=(',', ':')); L = ['### Alaska, Hawaii and Puerto Rico: what the site showed, against what was measured', '', 'Chance: Brier score; temperature: mean error, deg F. Ours, the NBM\'s, and the difference (negative: ours is better) with its 95% interval over days. In Alaska a chance is of anything falling, the NBM\'s of 0.01 in: not a fair race.', '', '| | Days | Ours | NBM | Difference | Said and fell |', '|---|---|---|---|---|---|']; worse = []
    for k, r in sorted(S['scores'].items(), key=lambda x: [x[0].split('|')[0], *(ORDER.index(q) if q in ORDER else 0 for q in x[0].split('|')[1:])]):
        ar, c, b = k.split('|'); n = f"{NAME[ar]}, {'chance' if c == 'chance' else c}, {b}" if c in ('chance', 'temperature') else f'{NAME[ar]}, {b}'; L.append(f"| {n} | {r['days']} | {r['ours']} | {r['nbm']} | {r['diff'][0]:+} [{r['diff'][1]:+}, {r['diff'][2]:+}] | {', '.join(f'{s} / {y}' for _, s, y in r.get('said_fell', []))} |")
        if r['days'] >= 10 and r['diff'][1] > 0 and r['diff'][0] > .03 * r['nbm']: worse.append(f"{n}: {r['ours']} against {r['nbm']}")
    if not by or dt.datetime.strptime(max(by), '%Y%m%d') < now - 60 * H: worse.append('no record of what the site showed for two days (hourly.yml, areas)')
    t = '\n'.join(L) + '\n'; print(t); a.md and open(a.md, 'a').write(t + '\n')
    if worse: print('::error title=Alaska, Hawaii or Puerto Rico worse than the NBM, or not recorded::' + '; '.join(worse)); sys.exit(1)


if __name__ == '__main__':
    import outside; sys.exit(outside.run(main))
