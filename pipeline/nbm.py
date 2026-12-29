"""The NBM's fields for the store (docs/REDESIGN.md step 4a): one NBM run, every field section 2 takes from the NBM, from its first hour to
the store's last, on the NBM's own grid of each area (the store's grid).

The run is the newest that reaches the store's last hour. The long runs (00, 01, 06, 07, 12, 13, 18 and 19 UTC to 264 hours; 03, 09, 15
and 21 UTC to 186 hours) start every one to three hours, so at compose time the run is about 1.5 to 4.5 hours old; the tests of section 5
(T2, T6, T7, T8) used the run started 3 hours before their issue time. One run fills every field, so an hour's chance, amount and type come
from one model run (section 2).

    fields (store.py's names and encoding: int16, value = stored / scale + offset, -32768 missing)
        temp, td        TMP, DPT 2 m, K                     every hour the run has (hourly to 48 hours, then 3-hourly)
        wspd, wgust     WIND, GUST 10 m, m/s
        wdir            WDIR 10 m, degrees
        sky             TCDC, percent
        vis1            VIS under 1609.34 m (1 mile), percent  (T8's fog; to about 78 hours)
        snowshare, iceshare   PTYPE: the shares of snow and of ice (freezing rain and sleet) in the four type chances, percent (T6)
        qpf             APCP, mm                            windows of 1 hour (to 48 hours) and 6 hours
        pop             APCP over 0.254 mm, percent         windows of 1 hour (to 48 hours), 6 and 12 hours
        snow            ASNOW, m                            windows of 1 hour (to 48 hours) and 6 hours
        psn             ASNOW over 0.1 in, percent          windows of 1 hour (to 48 hours); for the chance that snow is falling
        tstm            TSTM, percent                       the shortest window ending at each file's hour
        maxt, mint      TMAX, TMIN 2 m, K                   12-hour windows

    fetch(run, dom, last_h, tmp) -> (msgs, A, m0): msgs [{el, s, e, a, k}] (epoch hours; s == e for a value at one time; the plane is
    A[a][k]), A {'i': int16, 'u': uint8 percent} disk-backed arrays (planes, ny, nx), m0 the first message decoded (for the grid)
    The percent fields (sky, vis1, pop, psn, tstm and the shares) are one byte, 255 missing; the rest int16 as store.py's ENC.

    python3 pipeline/nbm.py DOM [--at YYYYmmddHHMM] [--hours N]     fetch one area and report the run, the messages, the time and the size
"""
import os, sys, re, time, argparse, datetime as dt
import concurrent.futures as cf
import numpy as np, pygrib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrlib as C

H = 3600
# name: (VAR, LEVEL, accumulated windows kept (None: a value at one time; 'all': every window), the start of the rest of the line)
SPEC = {
    'temp': ('TMP', '2 m above ground', None, ''), 'td': ('DPT', '2 m above ground', None, ''),
    'wspd': ('WIND', '10 m above ground', None, ''), 'wgust': ('GUST', '10 m above ground', None, ''),
    'wdir': ('WDIR', '10 m above ground', None, ''), 'sky': ('TCDC', 'surface', None, ''),
    'vis1': ('VIS', 'surface', None, 'prob <1609.34'),
    'prain': ('PTYPE', 'surface', None, 'prob >=1 <2'), 'pfrz': ('PTYPE', 'surface', None, 'prob >=3 <4'),
    'psnow': ('PTYPE', 'surface', None, 'prob >=5 <7'), 'psleet': ('PTYPE', 'surface', None, 'prob >=8 <9'),
    'qpf': ('APCP', 'surface', (1, 6), ''), 'pop': ('APCP', 'surface', (1, 6, 12), 'prob >0.254'),
    'snow': ('ASNOW', 'surface', (1, 6), ''), 'psn': ('ASNOW', 'surface', (1,), 'prob >0.00254'), 'tstm': ('TSTM', 'surface', 'all', 'probability forecast'),
    'maxt': ('TMAX', '2 m above ground', (12,), ''), 'mint': ('TMIN', '2 m above ground', (12,), ''),
}
# value = stored / scale + offset (as store.py's ENC)
PT = ('prain', 'pfrz', 'psnow', 'psleet')
U8 = {'sky', 'vis1', 'pop', 'psn', 'tstm', 'snowshare', 'iceshare'}         # percent, one byte (255 missing); the rest int16
ENC = {'temp': (100, 273.15), 'td': (100, 273.15), 'maxt': (100, 273.15), 'mint': (100, 273.15), 'wspd': (100, 0), 'wgust': (100, 0),
       'wdir': (1, 0), 'sky': (1, 0), 'vis1': (1, 0), 'prain': (1, 0), 'pfrz': (1, 0), 'psnow': (1, 0), 'psleet': (1, 0), 'qpf': (100, 0),
       'pop': (1, 0), 'psn': (1, 0), 'snow': (10000, 0), 'tstm': (1, 0)}


def log(*a):
    print(f'[{dt.datetime.now(dt.timezone.utc):%H:%M:%S}]', *a, flush=True)


def ep(t):
    return int(round((t - dt.datetime(1970, 1, 1)).total_seconds() / H))


def url(run, fh, dom):
    return f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{fh:03d}.{dom}.grib2'


def exists(u):
    try:
        C.http(u, (0, 0), tries=2); return True
    except Exception:
        return False


def long_run(T, last_h, dom='co', back=9):
    """the newest run started at or before T whose file for the epoch hour last_h is out (files appear in order, so its earlier ones are too).
    Its files run hourly, then 3-hourly: the first file at or after last_h is the one asked for."""
    R0 = T.replace(minute=0, second=0, microsecond=0)
    for k in range(back + 1):
        R = R0 - dt.timedelta(hours=k)
        need = last_h - ep(R)
        fh = need if need <= 48 else -(-need // 3) * 3
        if exists(url(R, fh, dom) + '.idx'):
            return R
    raise RuntimeError(f'no NBM run of the last {back} hours reaches {last_h}')


def wanted(lines, fh, run_h):
    """[(name, s, e, byte start, byte end)] the messages of one file the store takes: the 1-hour windows only to 48 hours (later files hold
    the last hour of three only), the thunderstorm chance's shortest window only"""
    out = []
    for j, l in enumerate(lines):
        p = l.split(':')
        if len(p) < 7:
            continue
        var, lev, tm, rest = p[3], p[4], p[5], ':'.join(p[6:]).rstrip(':')
        for name, (v, lv, wins, pre) in SPEC.items():
            if var != v or lev != lv or (rest[:len(pre)] != pre if pre else rest != ''):
                continue
            if wins is None:
                if tm != f'{fh} hour fcst':
                    continue
                s = e = run_h + fh
            else:
                m = re.fullmatch(r'(\d+)-(\d+) hour (acc|max|min) fcst', tm)
                if not m or int(m.group(2)) != fh or (wins != 'all' and fh - int(m.group(1)) not in wins) or (fh - int(m.group(1)) == 1 and fh > 48):
                    continue
                s, e = run_h + int(m.group(1)), run_h + fh
            a = int(p[1]); b = int(lines[j + 1].split(':')[1]) - 1 if j + 1 < len(lines) else ''
            out.append((name, s, e, a, b))
    t = [w for w in out if w[0] == 'tstm']
    if t:
        keep = min(t, key=lambda w: w[2] - w[1])
        out = [w for w in out if w[0] != 'tstm' or w is keep]
    return out


def enc(el, v):
    if el in U8:
        return np.where(np.isfinite(v), np.clip(np.rint(v), 0, 254), 255).astype(np.uint8)
    sc, off = ENC[el]
    return np.where(np.isfinite(v), np.clip(np.round((v - off) * sc), -32767, 32767), -32768).astype(np.int16)


def dec(el, a):
    if el in U8:
        return np.where(a == 255, np.nan, a.astype(np.float64))
    sc, off = ENC[el]
    return np.where(a == -32768, np.nan, a / sc + off)


def file_hour(need):
    """the first forecast hour a run has a file for at or after need: hourly to 48, then 3-hourly, and from 192 on 6-hourly"""
    return need if need <= 48 else -(-need // 3) * 3 if need <= 192 else -(-need // 6) * 6


def fetch(run, dom, last_h, tmp, threads=8):
    """the messages of the run to the first file at or after last_h; the four type chances become the shares of snow and of ice (freezing
    rain and sleet) in percent, as T6 read them (rain is the rest)"""
    t0 = time.time(); rh = ep(run)
    fhs = [f for f in range(1, file_hour(last_h - rh) + 1) if f == file_hour(f)]
    def inv(fh):
        try:
            return fh, C.http(url(run, fh, dom) + '.idx').decode().splitlines()
        except Exception:
            return fh, None
    with cf.ThreadPoolExecutor(threads) as ex:
        invs = dict(ex.map(inv, fhs))
    jobs, msgs = [], []                  # a job: (fh, [(name, a, b)], [(plane name, slot)])
    nu = ni = 0
    for fh in fhs:
        if invs[fh] is None:
            continue
        ws = wanted(invs[fh], fh, rh)
        pt = {w[0]: w for w in ws if w[0] in PT}
        for w in ws:
            if w[0] in PT:
                continue
            u = w[0] in U8
            msgs.append({'el': w[0], 's': w[1], 'e': w[2], 'a': 'u' if u else 'i', 'k': nu if u else ni})
            jobs.append((fh, [(w[0], w[3], w[4])], [(w[0], nu if u else ni)]))
            nu, ni = (nu + 1, ni) if u else (nu, ni + 1)
        if len(pt) == 4:
            h = rh + fh
            msgs += [{'el': 'snowshare', 's': h, 'e': h, 'a': 'u', 'k': nu}, {'el': 'iceshare', 's': h, 'e': h, 'a': 'u', 'k': nu + 1}]
            jobs.append((fh, [(k, pt[k][3], pt[k][4]) for k in PT], [('snowshare', nu), ('iceshare', nu + 1)]))
            nu += 2
    g0 = jobs[0]
    first = pygrib.fromstring(C.http(url(run, g0[0], dom), g0[1][0][1:]))
    ny, nx = first.values.shape
    A = {'i': np.lib.format.open_memmap(os.path.join(tmp, f'nbm_{dom}_i.npy'), 'w+', np.int16, (max(ni, 1), ny, nx)),
         'u': np.lib.format.open_memmap(os.path.join(tmp, f'nbm_{dom}_u.npy'), 'w+', np.uint8, (max(nu, 1), ny, nx))}
    def one(job):
        fh, ms, slots = job
        v, n = {}, 0
        for name, a, b in ms:
            raw = C.http(url(run, fh, dom), (a, b)); n += len(raw)
            v[name] = np.ma.filled(np.ma.asarray(pygrib.fromstring(raw).values, np.float64), np.nan)
        if len(ms) == 1:
            A['u' if ms[0][0] in U8 else 'i'][slots[0][1]] = enc(ms[0][0], v[ms[0][0]])
        else:
            tot = v['prain'] + v['pfrz'] + v['psnow'] + v['psleet']
            with np.errstate(invalid='ignore', divide='ignore'):
                ok = np.isfinite(tot) & (tot > 0)
                A['u'][slots[0][1]] = enc('snowshare', np.where(ok, 100 * v['psnow'] / tot, np.nan))
                A['u'][slots[1][1]] = enc('iceshare', np.where(ok, 100 * (v['pfrz'] + v['psleet']) / tot, np.nan))
        return n
    with cf.ThreadPoolExecutor(threads) as ex:
        nbytes = sum(ex.map(one, jobs))
    for x in A.values():
        x.flush()
    size = sum(x.nbytes for x in A.values())
    log(dom, 'NBM run', run, len(msgs), 'planes from', sum(v is not None for v in invs.values()), 'files,', round(nbytes / 1e9, 2),
        'GB of GRIB,', round(time.time() - t0), 's;', round(size / 1e9, 2), 'GB on disk')
    return msgs, A, first


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('dom'); ap.add_argument('--at'); ap.add_argument('--hours', type=int, default=180)
    ap.add_argument('--tmp', default=os.environ.get('WW_TMP', '/tmp'))
    a = ap.parse_args()
    T = dt.datetime.strptime(a.at, '%Y%m%d%H%M') if a.at else dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    last = ep(T.replace(minute=0, second=0, microsecond=0)) + a.hours
    R = long_run(T, last, a.dom)
    msgs, arr, m0 = fetch(R, a.dom, last, a.tmp)
    from collections import Counter
    print(dict(Counter(m['el'] for m in msgs)))
