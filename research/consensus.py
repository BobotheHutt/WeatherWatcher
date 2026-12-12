"""Days 1 to 3: blending the NBM with the official forecast and with NWS MOS (RESEARCH.md section 13d).

Question: in 2026 the NBM and the official forecast are about equally good on days 1 to 3 (13a). Does their average beat both, and does adding
MOS (the NWS statistical guidance from the GFS and NAM models, issued for about 1,700 stations and independent of the NBM) help further?

Forecasts at the same issue times and leads as dayahead.py (15 to 72 hours in 3-hour steps; scored to 63 hours where the official forecast ends):
  NBM, official   from dayahead.py (data on disk)
  MAV             GFS MOS (00, 06, 12, 18 UTC runs), from the Iowa Environmental Mesonet archive
  MET             NAM MOS (00 and 12 UTC runs)
MOS age: guidance is issued about 3 to 4 hours after the run starts, so in real time the newest MAV at T is the run 9 hours before T, and the
newest MET the 00 or 12 UTC run at least 4 hours before T (15 hours before T at these issue times). These are scored ('MOS as available'). An
optimistic check uses the runs 3 hours before T (MAV) and 3 or 9 hours before T (MET), as if MOS arrived as fast as the NBM.
Methods: `blend` = (NBM + official) / 2; `mean4` = mean of NBM, official, MAV, MET (where all exist); `fit` = weights for the four (summing to 1,
least squares) chosen on the development dates (the 8th and 22nd of May to November 2026); each also with the station bias of 13a added (from
the NBM's 1- to 12-hour errors, settings chosen in 2025). Scored once on the 15th of May to November 2026 (set C). Rows: every method on the
same rows; the MOS methods only at stations with MOS (also reported: the blend on those rows).

    python3 consensus.py mos       fetch MOS for the stations (one request per station and model)
    WW_IEM_PAUSE=0.3 python3 consensus.py download   the same downloads, three at a time, into the cache (then 'mos cached')
    python3 consensus.py mos cached   build the files from the stations already downloaded only (the test was scored on a sample of them)
    python3 consensus.py blend     NBM and official only (no MOS needed): all stations
    python3 consensus.py score
Writes $WW_DATA/temps/mos_YYYYmmddHH.npz (mav_*, met_*, and *_fresh for the optimistic runs; leads x stations); results/consensus_C.json.
"""
import sys, os, io, csv, gzip, json, datetime as dt
import numpy as np
import fetch_temps as FT
import dayahead as DA

OUT = FT.OUT
RES = DA.RES
LL = DA.LL
VARS = DA.VARS
COL = {'temp': 'tmp', 'dpt': 'dpt', 'wind': 'wsp'}
QC = DA.QC


def issues():
    return [dt.datetime(d.year, d.month, d.day, h) for d in FT.dates('C') + FT.dates('devC') for h in FT.ISSUES]


def runs(T):
    """(MAV run, MET run) as available in real time, and the optimistic ones"""
    mav = T - dt.timedelta(hours=9)
    met = T - dt.timedelta(hours=4); met = met.replace(hour=0 if met.hour < 12 else 12)
    mav_f = T - dt.timedelta(hours=3)
    met_f = T - dt.timedelta(hours=3); met_f = met_f.replace(hour=0 if met_f.hour < 12 else 12)
    return {'mav': mav, 'met': met, 'mav_fresh': mav_f, 'met_fresh': met_f}


def download_station(sid):
    """both models' CSV for one station into the cache; NAM is skipped (cached empty) where the station has no GFS MOS"""
    os.makedirs(f'{OUT}/mos_raw', exist_ok=True)
    n_rows = None
    for model in ('GFS', 'NAM'):
        cache = f'{OUT}/mos_raw/K{sid}_{model}.csv.gz'
        if os.path.exists(cache):
            if model == 'GFS':
                n_rows = gzip.decompress(open(cache, 'rb').read()).count(b'\n') - 1
            continue
        if model == 'NAM' and n_rows is not None and n_rows <= 0:
            txt = ''
        else:
            try:
                txt = FT.http(f'{FT.IEM}/cgi-bin/request/mos.py?station=K{sid}&model={model}&sts=2026-05-06T00:00Z&ets=2026-11-23T00:00Z'
                              f'&format=csv', timeout=300).decode()
            except Exception as e:
                return f'FAIL {sid} {model} {str(e)[:80]}'
        if model == 'GFS':
            n_rows = txt.count('\n') - 1
        open(cache + '.tmp', 'wb').write(gzip.compress(txt.encode())); os.replace(cache + '.tmp', cache)
    return 'ok'


def download_all(procs=3):
    """three requests at a time to the Iowa Environmental Mesonet, with a shorter pause in each (WW_IEM_PAUSE)"""
    import multiprocessing as mp
    st = json.load(open(f'{OUT}/stations.json'))
    ids = [s['id'] for s in st if len(s['id']) == 3 and s['id'].isalpha()]
    n = bad = 0
    with mp.Pool(procs) as p:
        for r in p.imap_unordered(download_station, ids):
            n += 1; bad += r.startswith('FAIL')
            if r.startswith('FAIL') or n % 100 == 0:
                print(n, len(ids), r, flush=True)
    print('DONE download', n, 'failed', bad, flush=True)


def fetch_mos(cached_only=False):
    st = json.load(open(f'{OUT}/stations.json'))
    Ts = issues()
    need = {}                                   # (model, run) -> list of (issue index, kind)
    for i, T in enumerate(Ts):
        for kind, R in runs(T).items():
            need.setdefault(('GFS' if kind.startswith('mav') else 'NAM', R), []).append((i, kind))
    arr = {(kind, v): np.full((len(Ts), len(LL), len(st)), np.nan, np.float32) for kind in ('mav', 'met', 'mav_fresh', 'met_fresh') for v in VARS}
    have = 0
    for j, s in enumerate(st):
        if not (len(s['id']) == 3 and s['id'].isalpha()):
            continue
        if cached_only and not all(os.path.exists(f'{OUT}/mos_raw/K{s["id"]}_{m}.csv.gz') for m in ('GFS', 'NAM')):
            continue
        got = False
        for model in ('GFS', 'NAM'):
            cache = f'{OUT}/mos_raw/K{s["id"]}_{model}.csv.gz'          # kept per station, so an interrupted download resumes
            if os.path.exists(cache):
                txt = gzip.decompress(open(cache, 'rb').read()).decode()
            else:
                txt = FT.http(f'{FT.IEM}/cgi-bin/request/mos.py?station=K{s["id"]}&model={model}&sts=2026-05-06T00:00Z&ets=2026-11-23T00:00Z'
                              f'&format=csv', timeout=300).decode()
                os.makedirs(f'{OUT}/mos_raw', exist_ok=True)
                open(cache + '.tmp', 'wb').write(gzip.compress(txt.encode())); os.replace(cache + '.tmp', cache)
            for r in csv.DictReader(io.StringIO(txt)):
                R = dt.datetime.strptime(r['runtime'], '%Y-%m-%d %H:%M:%S')
                if (model, R) not in need:
                    continue
                V = dt.datetime.strptime(r['ftime'], '%Y-%m-%d %H:%M:%S')
                for i, kind in need[(model, R)]:
                    L = round((V - Ts[i]).total_seconds() / 3600)
                    if L in LL:
                        for v in VARS:
                            x = r.get(COL[v], '')
                            if x not in ('', None) and float(x) < 900:                     # 999 marks a missing value
                                arr[(kind, v)][i, LL.index(L), j] = float(x); got = True
        have += got
        if j % 100 == 0:
            print(j, s['id'], 'stations with MOS so far', have, flush=True)
    for i, T in enumerate(Ts):
        np.savez_compressed(f'{OUT}/mos_{T:%Y%m%d%H}.npz', **{f'{k}_{v}': arr[(k, v)][i] for k, v in arr})
    print('DONE mos, stations with MOS', have, flush=True)


# ---- scoring ---------------------------------------------------------------------------------------------------------
NOMOS = False
def load(T):
    fa, fb, fc = f'{OUT}/day_{T:%Y%m%d%H}.npz', f'{OUT}/dayndfd_{T:%Y%m%d%H}.npz', f'{OUT}/mos_{T:%Y%m%d%H}.npz'
    if not all(os.path.exists(f) for f in ((fa, fb) if NOMOS else (fa, fb, fc))):
        return None
    if NOMOS:
        A = np.load(fa); z = {k: np.full(A['nbm_temp'].shape, np.nan, np.float32) for k in
                              [f'{a}_{v}' for a in ('mav', 'met', 'mav_fresh', 'met_fresh') for v in VARS]}
        return A, np.load(fb), z
    return np.load(fa), np.load(fb), np.load(fc)


def members(T, v, f):
    A, B, M = f
    return {'nbm': A['nbm_' + v], 'official': B['ndfd_' + v], 'mav': M['mav_' + v], 'met': M['met_' + v],
            'mav_fresh': M['mav_fresh_' + v], 'met_fresh': M['met_fresh_' + v]}


def fit_weights():
    """least-squares weights (sum 1) for NBM, official, MAV, MET per variable, on the development dates, all leads pooled"""
    W = {}
    for v in VARS:
        X, y = [], []
        for d in FT.dates('devC'):
            for hr in FT.ISSUES:
                T = dt.datetime(d.year, d.month, d.day, hr)
                f = load(T)
                if f is None:
                    continue
                m = members(T, v, f)
                for i, L in enumerate(LL):
                    o = DA.obs(v, T + dt.timedelta(hours=L))
                    cols = [m[k][i] for k in ('nbm', 'official', 'mav', 'met')]
                    ok = np.isfinite(o) & np.all([np.isfinite(c) for c in cols], 0) & (np.abs(o - cols[0]) <= QC)
                    X.append(np.stack([c[ok] for c in cols], 1)); y.append(o[ok])
        X = np.concatenate(X); y = np.concatenate(y)
        # sum to 1: regress y - nbm on (others - nbm)
        D = X[:, 1:] - X[:, :1]
        w = np.linalg.lstsq(D, y - X[:, 0], rcond=None)[0]
        W[v] = [round(float(1 - w.sum()), 3)] + [round(float(x), 3) for x in w]
        print(v, 'weights nbm, official, mav, met', W[v], 'rows', len(y), flush=True)
    return W


def rows(which, chosen, W):
    out = {}
    for day in FT.dates(which):
        acc = {}
        for hr in FT.ISSUES:
            T = dt.datetime(day.year, day.month, day.day, hr)
            f = load(T)
            if f is None:
                continue
            for v in VARS:
                m = members(T, v, f)
                b = np.nan_to_num(DA.bias(v, T, *chosen[v]))
                for i, L in enumerate(LL):
                    V = T + dt.timedelta(hours=L)
                    o = DA.obs(v, V)
                    nb, of, mv, mt, mvf, mtf = (m[k][i] for k in ('nbm', 'official', 'mav', 'met', 'mav_fresh', 'met_fresh'))
                    base = np.isfinite(o) & np.isfinite(nb) & np.isfinite(of) & (np.abs(o - nb) <= QC)
                    mos = base & np.isfinite(mv) & np.isfinite(mt)
                    fresh = mos & np.isfinite(mvf) & np.isfinite(mtf)
                    bb = b[V.hour]
                    blend = (nb + of) / 2
                    w = W[v]
                    meth = {
                        'all': (base, {'nbm': nb, 'official': of, 'blend': blend, 'nbm+sbias': nb + bb, 'blend+sbias': blend + bb}),
                        'mos': (mos, {'nbm': nb, 'official': of, 'blend': blend, 'mav': mv, 'met': mt, 'mean4': (nb + of + mv + mt) / 4,
                                      'fit': w[0] * nb + w[1] * of + w[2] * mv + w[3] * mt, 'nbm+sbias': nb + bb, 'blend+sbias': blend + bb,
                                      'mean4+sbias': (nb + of + mv + mt) / 4 + bb, 'fit+sbias': w[0] * nb + w[1] * of + w[2] * mv + w[3] * mt + bb}),
                        'fresh': (fresh, {'nbm': nb, 'mean4 fresh': (nb + of + mvf + mtf) / 4, 'mean4': (nb + of + mv + mt) / 4}),
                    }
                    for rs, (ok, fs) in meth.items():
                        for name, x in fs.items():
                            a = acc.setdefault((rs + ':' + name, v, L), [0.0, 0])
                            a[0] += float(np.abs(o[ok] - x[ok]).sum()); a[1] += int(ok.sum())
        out[day] = acc
    return out


def score():
    chosen = {v: tuple(x) for v, x in json.load(open(f'{RES}/dayahead.json'))['chosen'].items()}
    for d in FT.dates('devC'):
        DA.SRC[d] = DA.short_sums(d)
    W = {v: [0.25] * 4 for v in VARS} if NOMOS else fit_weights()
    held = rows('C', chosen, W)
    if NOMOS:
        pairs = {'all': [('blend', 'official'), ('blend', 'nbm'), ('blend+sbias', 'official'), ('blend+sbias', 'nbm+sbias'), ('nbm+sbias', 'official')]}
        res = {'C': {}}
        for v in VARS:
            res['C'][v] = {}
            for g in ('day 1', 'day 2', 'day 3'):
                Ls = DA.GROUPS[g]
                r = {nm: round(DA.mae(held, held, 'all:' + nm, v, Ls)[0], 3) for nm in ('official', 'nbm', 'blend', 'nbm+sbias', 'blend+sbias')}
                r['rows'] = DA.mae(held, held, 'all:nbm', v, Ls)[1]
                for a, b in pairs['all']:
                    r[f'{a} - {b}'] = DA.boot(held, 'all:' + a, 'all:' + b, v, Ls)
                res['C'][v][g] = r
                print(v, g, json.dumps(r), flush=True)
        json.dump(res, open(f'{RES}/blend_C.json', 'w'), indent=1)
        return
    pairs = {'all': [('blend', 'official'), ('blend', 'nbm'), ('blend+sbias', 'official'), ('blend+sbias', 'nbm+sbias')],
             'mos': [('mean4', 'official'), ('mean4', 'blend'), ('fit', 'blend'), ('mean4+sbias', 'official'), ('mean4+sbias', 'blend+sbias'),
                     ('fit+sbias', 'blend+sbias')],
             'fresh': [('mean4 fresh', 'mean4')]}
    res = {'weights (devC)': W, 'station bias settings': chosen, 'C': {}}
    for v in VARS:
        res['C'][v] = {}
        for g in ('day 1', 'day 2', 'day 3'):
            Ls = DA.GROUPS[g]
            r = {}
            for rs in pairs:
                names = sorted({k[0].split(':', 1)[1] for d in held for k in held[d] if k[0].startswith(rs + ':')})
                r[rs] = {nm: round(DA.mae(held, held, rs + ':' + nm, v, Ls)[0], 3) for nm in names}
                r[rs]['rows'] = DA.mae(held, held, rs + ':nbm', v, Ls)[1]
                for a, b in pairs[rs]:
                    r[rs][f'{a} - {b}'] = DA.boot(held, rs + ':' + a, rs + ':' + b, v, Ls)
            res['C'][v][g] = r
            print(v, g, json.dumps(r), flush=True)
    json.dump(res, open(f'{RES}/consensus_C.json', 'w'), indent=1)


if __name__ == '__main__':
    st = json.load(open(f'{OUT}/stations.json')); DA.NST = len(st)
    if sys.argv[1] == 'mos':
        fetch_mos(cached_only=sys.argv[2:] == ['cached'])
    elif sys.argv[1] == 'download':
        download_all()
    elif sys.argv[1] == 'blend':
        NOMOS = True; score()
    else:
        score()
