"""Check of pipeline/nbm.py (REDESIGN step 4a): the planes it fetched by byte ranges from the .idx lines against whole NBM files read
apart, each message picked by its own GRIB keys (product template, parameter, level, step range, probability limit), not by the .idx text.

For one area: fetch() for the newest long run to N hours, then for a set of forecast hours (the first, a 6-hour and a 12-hour end, the
last hourly file, the first 3-hourly one, day 3.5, day 7 and the last file) every plane fetch() holds for that file must equal the whole
file's value within half its stored unit, missing where the file is missing; and every element the file has must be held. The shares of
snow and ice are computed again from the four type chances. The thunderstorm chance must be the file's shortest window.

    python3 nbm_check.py DOM [HOURS]       (DOM: co, ak, hi, pr)
"""
import os, sys, time, datetime as dt
import numpy as np, pygrib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
import corrlib as C
import nbm as N

TMP = os.path.join(os.environ.get('WW_DATA', os.path.join(HERE, '..', 'data')), 'nbm_check')


def lim(g, which):
    v, f = g[f'scaledValueOf{which}Limit'], g[f'scaleFactorOf{which}Limit']
    return None if v in (None, 'MISSING') or f in (None, 'MISSING') or v > 2 ** 31 else v / 10 ** f


def classify(g):
    """(element, start offset, end offset) of a message the store would take, by its keys; None for the others"""
    pdt, pn, lev, typ = g.productDefinitionTemplateNumber, str(g['parameterName']), g.level, g.typeOfLevel
    sr = str(g['stepRange']); a, b = (int(x) for x in sr.split('-')) if '-' in sr else (int(sr), int(sr))
    h2, h10 = (typ == 'heightAboveGround' and lev == 2), (typ == 'heightAboveGround' and lev == 10)
    if pdt == 0:
        m = {('Temperature', True, False): 'temp', ('Dew point temperature', True, False): 'td', ('Wind speed', False, True): 'wspd',
             ('Wind speed (gust)', False, True): 'wgust', ('Wind direction (from which blowing)', False, True): 'wdir'}.get((pn, h2, h10))
        if m:
            return m, a, b
        if pn == 'Total cloud cover' and typ == 'surface':
            return 'sky', a, b
    if pdt == 5 and typ == 'surface':
        if pn == 'Visibility' and g['probabilityType'] == 0 and abs((lim(g, 'Lower') or 0) - 1609.34) < 0.01:
            return 'vis1', a, b
        if pn.startswith('Precipitation type'):
            lo = lim(g, 'Lower')
            return {1: 'prain', 3: 'pfrz', 5: 'psnow', 8: 'psleet'}.get(int(round(lo)) if lo is not None else -1), a, b
    if pdt == 8 and typ == 'surface':
        e = {'Total precipitation': 'qpf', 'Total snowfall': 'snow', 'Thunderstorm probability': 'tstm'}.get(pn)
        if e:
            return e, a, b
    if pdt == 8 and h2 and pn in ('Maximum temperature', 'Minimum temperature'):
        return ('maxt' if pn.startswith('Max') else 'mint'), a, b
    if pdt == 9 and typ == 'surface' and pn == 'Total precipitation' and g['probabilityType'] == 1 and abs((lim(g, 'Upper') or 0) - 0.254) < 1e-6:
        return 'pop', a, b
    return None


def main():
    dom = sys.argv[1]; hours = int(sys.argv[2]) if len(sys.argv) > 2 else 180
    os.makedirs(TMP, exist_ok=True)
    T = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    last = N.ep(T.replace(minute=0, second=0, microsecond=0)) + hours
    R = N.long_run(T, last, dom); rh = N.ep(R)
    msgs, A, _ = N.fetch(R, dom, last, TMP)
    fmax = max(m['e'] for m in msgs) - rh
    fhs = sorted({1, 6, 12, 48, 51, 84, 168, fmax} & set(range(1, fmax + 1)))
    bad, n, miss = [], 0, []
    for fh in fhs:
        if fh > 48 and fh % 3:
            continue
        raw = C.http(N.url(R, fh, dom), timeout=600)
        got = {}
        for g in pygrib.open(_tmpfile(raw)):
            c = classify(g)
            if c is None or c[0] is None:
                continue
            el, a, b = c
            if b != fh:
                continue
            got.setdefault(el, []).append((a, np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan)))
        held = [m for m in msgs if m['e'] - rh == fh]
        exp = {}
        for el, lst in got.items():
            if el in N.PT:
                continue
            spec = N.SPEC[el][2]
            if spec is None:
                exp[(el, fh, fh)] = lst[0][1]
            elif el == 'tstm':
                a, v = min(lst, key=lambda x: fh - x[0]); exp[(el, a, fh)] = v
            else:
                for a, v in lst:
                    if (fh - a) in spec and not (fh - a == 1 and fh > 48):
                        exp[(el, a, fh)] = v
        if all(k in got for k in N.PT):
            v = {k: got[k][0][1] for k in N.PT}; tot = sum(v.values())
            with np.errstate(invalid='ignore', divide='ignore'):
                ok = np.isfinite(tot) & (tot > 0)
                exp[('snowshare', fh, fh)] = np.where(ok, 100 * v['psnow'] / tot, np.nan)
                exp[('iceshare', fh, fh)] = np.where(ok, 100 * (v['pfrz'] + v['psleet']) / tot, np.nan)
        hk = {(m['el'], m['s'] - rh, m['e'] - rh): m for m in held}
        for k in exp:
            if k not in hk:
                miss.append(k)
        for k, m in hk.items():
            if k not in exp:
                bad.append(f'f{fh:03d} {k}: held but not in the file'); continue
            st = N.dec(m['el'], np.asarray(A[m['a']][m['k']]))
            e = exp[k]
            half = 0.5 if m['el'] in N.U8 else 0.5 / N.ENC[m['el']][0]
            nan_ok = np.array_equal(np.isnan(st), ~np.isfinite(e))
            ref = np.clip(e, 0, 254) if m['el'] in N.U8 else e
            d = float(np.nanmax(np.abs(st - ref))) if np.isfinite(st).any() else 0.0
            n += 1
            if not nan_ok or d > half + 1e-9:
                bad.append(f'f{fh:03d} {k}: largest difference {d:.4g} (allowed {half:.4g}), missing equal {nan_ok}')
        print(f'f{fh:03d}: {len(hk)} planes held, {len(exp)} in the file', flush=True)
    print(f'{dom} run {R}: {n} planes compared over {len(fhs)} files;', 'missing from fetch:', miss or 'none')
    print('\n'.join(bad) if bad else 'PASS: every plane equals the whole file')


_F = os.path.join(TMP, 'one.grib2')


def _tmpfile(raw):
    with open(_F, 'wb') as f:
        f.write(raw)
    return _F


if __name__ == '__main__':
    main()
