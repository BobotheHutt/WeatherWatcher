#!/usr/bin/env python3
"""Stage 2 of the gatherer (docs/HANDOFF.md, 2026-12-28): a forecast the site has shown, made again from what the gatherer saved and nothing else, and compared with it value by value. It writes a report and touches nothing the site reads.

    python pipeline/gathercheck.py store|days SHELF WORK REPORT.json [--domains hi,pr] [--at ID]      SHELF: a copy of gather/. The newest published one, or the one of that id (store/<id>, corr/days/<id>)

The store is made with the clock, the NWS files and our own parts (corr, days, type) of the published version, so that every difference is one of the gathered data. Days 1 to 3 likewise. Report: {"what", "id", "same", "fields": {domain: {field: {"n", "differ", "mean", "max"}}}, "used": what each was made from, "why"}"""
import argparse, json, os, re, sys, time, zlib, datetime as dt, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C, shelf
DATA = 'https://data.weatherwatcher.net/'; real = C.http; J = lambda p: json.loads(real(DATA + p))


def tally(o, name, a, b, miss, scale):
    """two arrays of stored values -> added to the count of what differs, in the field's own unit"""
    q = o.setdefault(name, {'n': 0, 'differ': 0, 'sum': 0., 'max': 0.}); q['n'] += int(a.size)
    if np.array_equal(a, b): return
    d = a != b; hole = d & ((a == miss) != (b == miss)); x = np.abs(a[d & ~hole].astype(np.float64) - b[d & ~hole]) / scale; q['differ'] += int(d.sum()); q['sum'] += float(x.sum()); q['max'] = max(q['max'], float(x.max()) if x.size else 0.); q['only_one_has_it'] = q.get('only_one_has_it', 0) + int(hole.sum())


def close(o):
    for q in o.values(): s = q.pop('sum'); q['mean_where_differ'] = round(s / max(q['differ'], 1), 3); q['max'] = round(q['max'], 3)
    return o


def tiles(b, offs, k, dtype=np.int16): x = b[offs[k]:offs[k + 1]]; return np.frombuffer(zlib.decompress(x), dtype) if len(x) else None


def store(a, S):
    import store as M
    v = a.at or J('manifest/latest.json')['parts']['store']['path'].split('/')[1]; root = J(f'store/{v}/meta.json'); live = {d['name']: d for d in root['domains']}; parts = {k: p for k, p in root['parts'].items() if p}; doms = (a.domains or 'conus,ak,hi,pr').split(',')
    old = {d: J(f"{live[d]['path']}/meta.json") for d in doms}
    def others(u, rng=None, **k): return json.dumps({'parts': parts}).encode() if u == DATA + 'manifest/latest.json' else real(u, rng, **k)      # our own parts as they were then
    s = shelf.use(a.shelf, others)
    # the same NWS files the site had: a file is named for a time some minutes before it is put up, so by its name alone the one of 19:16 looked there at 19:16 (2026-12-28; it came at 19:21). What was saved too late is told apart (late)
    for d in doms:
        for el, L in old[d]['sources']['nws_files'].items():
            for m in (re.match(r'Y.([A-Z])Z(\d\d)_KWBN_(\d{12})$', n) for n in L): s.newest[el, m[1], m[2]] = max(m[3], s.newest.get((el, m[1], m[2]), ''))
    T = dt.datetime.strptime(root['composed'], '%Y-%m-%dT%H:%MZ'); out = os.path.join(a.work, 'out'); os.makedirs(os.path.join(out, 'store', v), exist_ok=True); F, used, same = {}, {}, True; M.cloud_maps = lambda *x: {}
    for d in doms:
        e, *_ = M.compose(d, T, T.replace(minute=0), v, parts, [], out); M.W = None; new = json.load(open(os.path.join(out, e['path'], 'meta.json'))); w = old[d]; used[d] = {'nws_files': {k: {'shown': w['sources']['nws_files'][k], 'gathered': new['sources']['nws_files'].get(k)} for k in w['sources']['nws_files'] if w['sources']['nws_files'][k] != new['sources']['nws_files'].get(k)}, 'nbm_run': [w['sources']['nbm_run'], new['sources']['nbm_run']]}
        A, B = real(f'{DATA}{e["path"]}/grid.bin', timeout=600), open(os.path.join(out, e['path'], 'grid.bin'), 'rb').read(); o = F[d] = {}
        if w['hours'] != new['hours'] or w['planes'] != new['planes'] or w['hilo'] != new['hilo']: same = False; o['shape'] = f"hours {len(w['hours'])} and {len(new['hours'])}, planes {w['planes']} and {new['planes']}"; continue
        if A == B: used[d]['bytes_the_same'] = len(A); continue
        n = w['tiles_x'] * w['tiles_y']; oa, ob = (np.frombuffer(x[:4 * (n + 1)], '<u4') for x in (A, B)); T_, H = w['tile'], len(w['hours']); W, X = w['wx_table'], new['wx_table']; key = lambda t: np.array([hash(json.dumps(x, sort_keys=True)) % (1 << 31) for x in t] + [-1])
        ka, kb = key(W), key(X)
        for k in range(n):
            p, q = tiles(A, oa, k), tiles(B, ob, k)
            if p is None and q is None: continue
            if p is None or q is None: o['tiles_only_one_has'] = o.get('tiles_only_one_has', 0) + 1; same = False; continue
            p, q = p.reshape(-1, T_, T_), q.reshape(-1, T_, T_); i = 0
            for f in w['fields']:
                x, y = p[i:i + H], q[i:i + H]; i += H; m = f['missing']
                if f['uint16']: x, y = x.view(np.uint16).astype(np.int64), y.view(np.uint16).astype(np.int64)
                if f['name'] == 'wx': x, y = ka[np.minimum(x, len(W))], kb[np.minimum(y, len(X))]; m = -1      # the table's order is each version's own; past its end: none
                tally(o, f['name'], x, y, m, 1e30 if f['name'] == 'wx' else f['scale'])      # of the weather's wording only how many differ
            tally(o, 'highs and lows', p[i:i + len(w['hilo'])], q[i:i + len(w['hilo'])], -32768, 100); tally(o, 'windows', p[i + len(w['hilo']):], q[i + len(w['hilo']):], -32768, 1)
        close({k: q for k, q in o.items() if isinstance(q, dict)}); same = same and not any(isinstance(q, dict) and q['differ'] for q in o.values())
    return v, same, F, used, s


def days(a, S):
    import days13 as M
    v = a.at or J('manifest/latest.json')['parts']['days']['path'].split('/')[-1]; w = J(f'corr/days/{v}/meta.json'); s = shelf.use(a.shelf)
    for x, el, kd in (('temp', 'temp', '98'), ('dpt', 'td', '98'), ('wind', 'wspd', '98'), ('mx', 'maxt', '98'), ('mn', 'mint', '98'), ('mx97', 'maxt', '97'), ('mn97', 'mint', '97')):
        t = {**w['official_files'], **w['official_hilo_files']}.get(x)
        if t: s.newest[el, 'U', kd] = re.sub(r'\D', '', t)[:12]
    out = os.path.join(a.work, 'out'); os.makedirs(a.work, exist_ok=True); st = os.path.join(a.work, 'stations.json'); open(st, 'wb').write(real(DATA + 'config/stations.json')); sys.argv = ['days13.py', out, '--config', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'days13.json'), '--stations', st, '--at', v]
    t = time.time(); M.main(); took = time.time() - t; new = json.load(open(f'{out}/corr/days/{v}/meta.json')); A, B = real(f'{DATA}corr/days/{v}/grid.bin', timeout=600), open(f'{out}/corr/days/{v}/grid.bin', 'rb').read(); o = {}; N, H = len(w['leads_h']), len(w['hilo'])
    for k in range(w['tiles_x'] * w['tiles_y']):
        p, q = (tiles(x, m['offsets'], k).reshape(-1, w['tile'], w['tile']) for x, m in ((A, w), (B, new))); [tally(o, n, p[i * N:i * N + N], q[i * N:i * N + N], -32768, 10) for i, n in enumerate(('temp', 'dpt', 'wind'))]; tally(o, 'highs and lows', p[3 * N:], q[3 * N:], -32768, 10)
    close(o); k = ('official_files', 'official_hilo_files', 'gfs_mos_run', 'nbm_run', 'mos_stations'); return v, not any(q['differ'] for q in o.values()), {'conus': o}, {**{x: [w[x], new[x]] for x in k if w[x] != new[x]}, 'made_in_s': round(took)}, s


def composed(what, v): return dt.datetime.strptime(J(f'store/{v}/meta.json')['composed'] if what == 'store' else J('corr/days/latest.json')['written'][:16] + 'Z', '%Y-%m-%dT%H:%MZ')


def late(s, T):
    """the pieces read that were not on the shelf yet when the site's own was begun: {name: minutes after}. A copy made by the AWS command line has the time a file was saved"""
    m = {p: (dt.datetime.fromtimestamp(os.path.getmtime(os.path.join(s.d, p)), dt.timezone.utc).replace(tzinfo=None) - T).total_seconds() / 60 for p in s.read if os.path.exists(os.path.join(s.d, p))}; o = {p: round(x) for p, x in m.items() if x > 0}; return {'n': len(o), 'worst': dict(sorted(o.items(), key=lambda q: -q[1])[:6])}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('what', choices=('store', 'days')); ap.add_argument('shelf'); ap.add_argument('work'); ap.add_argument('report'); ap.add_argument('--domains'); ap.add_argument('--at'); a = ap.parse_args(); t = time.time(); R = {'what': a.what, 'time': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    try: v, same, F, used, s = (store if a.what == 'store' else days)(a, None); R.update(id=v, same=bool(same), fields={d: {k: q for k, q in o.items() if not isinstance(q, dict) or q['differ']} for d, o in F.items()}, used=used, read=len(s.read), late=late(s, composed(a.what, v)))
    except BaseException as e:
        import traceback; traceback.print_exc(); R.update(same=False, trouble=f'{type(e).__name__}: {str(e)[:300]}')
    R['took_s'] = round(time.time() - t); json.dump(R, open(a.report, 'w'), separators=(',', ':')); print(json.dumps(R, indent=1)[:3500])


if __name__ == '__main__': main()
