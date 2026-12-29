#!/usr/bin/env python3
"""Days 1 to 3 in Alaska, Hawaii and Puerto Rico: what GFS MOS says beyond the NBM at each station that has it, for the Worker (docs/RESEARCH.md section 69; worker/index.js outerFile, areaNow).

    python pipeline/outer.py OUT_DIR [--at YYYYmmddHH]

Issue times T: 03, 09, 15 and 21 UTC, with pipeline/days13.py. MOS: the run of T-9 h (Iowa Environmental Mesonet); NBM: the run of T-3 h, both every 3 hours from T+12 to T+78 h. After MOS ends, what it said beyond the NBM at the same hour the day before. The Worker spreads the differences to the place by the fits here and adds the share here
to the hours it has, which are the NBM's, with what is left of the stations' errors of now (<area>_now.json). Stations: outer_stations.json, those the test had.
Writes OUT_DIR/corr/days/outer/YYYYmmddHH.json (all areas) and OUT_DIR/outer.json, the manifest's part. Exit code 1 and nothing written when an input is missing: the hours then keep the correction of now alone."""
import sys, os, re, json, time, itertools, argparse, datetime as dt, concurrent.futures as cf, numpy as np, pygrib, pyproj; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import corrlib as G, shelf
HERE = os.path.dirname(os.path.abspath(__file__)); IEM = 'https://mesonet.agron.iastate.edu/api/1/mos.json'; LEADS = range(12, 79, 3); VAR = ('temp', 'dpt', 'wind'); COL = ('tmp', 'dpt', 'wsp'); TOP = (130, 130, 90)      # MOS writes 999, and 99 for wind, for missing


def message(url, rx, I):
    k = next(i for i, l in enumerate(I) if re.search(rx, l)); return G.http(url, (int(I[k].split(':')[1]), int(I[k + 1].split(':')[1]) - 1 if k + 1 < len(I) else ''))


def mos(ids, run, T, until):                                 # what the gatherer saved of the run (shelf.py), and Iowa for the stations it does not have, until then
    o = np.full((3, len(LEADS), len(ids)), np.nan); pos = {s: j for j, s in enumerate(ids)}; bad = 0
    saved, known = shelf.mos(run, G.http); ask = [i for i in ids if i not in known]
    def get(c):
        if time.time() > until: return None
        try: return json.loads(G.http(f"{IEM}?{'&'.join('station=' + s for s in c)}&model=GFS&runtime={run:%Y-%m-%dT%H:%M}Z", tries=2, timeout=40)).get('data', [])
        except Exception as e: return [] if '404' in str(e) else None
    with cf.ThreadPoolExecutor(2) as ex:
        for rows in itertools.chain([saved], ex.map(get, [ask[a:a + 6] for a in range(0, len(ask), 6)])):
            if rows is None: bad += 1; continue
            for r in rows:
                L = round((dt.datetime.strptime(r['ftime_utc'][:16], '%Y-%m-%dT%H:%M') - T).total_seconds() / 3600)
                if L in LEADS and r['station'] in pos:
                    for v, c in enumerate(COL):
                        x = r.get(c)
                        if x is not None and abs(float(x)) <= TOP[v]: o[v, LEADS.index(L), pos[r['station']]] = float(x)
    print(f'MOS {run:%d %H}Z: {int(np.isfinite(o[0]).any(0).sum())} of {len(ids)} stations, {bad} requests failed, {len(ask)} asked of Iowa'); return o


def nbm(area, X, run):
    """the NBM at the stations' grid points -> (variables, leads, stations)"""
    names = (':TMP:2 m above ground:', ':DPT:2 m above ground:', ':WIND:10 m above ground:')
    def one(L): U = f'{G.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{L + 3:03d}.{area}.grib2'; I = G.http(U + '.idx').decode().splitlines(); return [message(U, rf'{q}{L + 3} hour fcst:$', I) for q in names]
    with cf.ThreadPoolExecutor(6) as ex: B = list(ex.map(one, LEADS))
    o = np.full((3, len(LEADS), len(X)), np.nan); at = None
    for k, b in enumerate(B):
        for v, x in enumerate(b):
            m = pygrib.fromstring(x); z = np.ma.filled(m.values, np.nan)
            if at is None: p = pyproj.Proj(m.projparams); la, lo = m.latlons(); (x0, y0), (x1, y1), (px, py) = p(lo[0, 0], la[0, 0]), p(lo[-1, -1], la[-1, -1]), p(X[:, 0], X[:, 1]); at = np.rint((py - y0) / (y1 - y0) * (z.shape[0] - 1)).astype(int), np.rint((px - x0) / (x1 - x0) * (z.shape[1] - 1)).astype(int)
            q = z[at]; o[v, k] = q * 1.8 - 459.67 if v < 2 else q * 1.943844
    return o


def beyond(M, N):
    """MOS less the NBM; after MOS ends, that of the same hour the day before"""
    D = np.where(abs(M - N) < 25, M - N, np.nan)
    for k in range(8, len(LEADS)): D[:, k] = np.where(np.isfinite(D[:, k]), D[:, k], D[:, k - 8])
    return D


def main():
    until = time.time() + 480; saved = shelf.first()           # the job has 15 minutes; what the gatherer saved is read first, NOAA for the rest
    a = argparse.ArgumentParser(); a.add_argument('out'); a.add_argument('--at'); a = a.parse_args(); now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0); T = dt.datetime.strptime(a.at, '%Y%m%d%H') if a.at else now - dt.timedelta(hours=(now.hour - 3) % 6); S, F = (json.load(open(f'{HERE}/{f}.json')) for f in ('outer_stations', 'outer')); J = {'issue': f'{T:%Y-%m-%dT%H:%M}Z', 'first': f'{T + dt.timedelta(hours=LEADS[0]):%Y-%m-%dT%H:%M}Z', 'step': 3, 'areas': {}}
    for area, nb in (('alaska', 'ak'), ('hawaii', 'hi'), ('puertorico', 'pr')):
        ids = sorted(S[area]); X = np.array([S[area][i] for i in ids], float); M = mos(ids, T - dt.timedelta(hours=9), T, until)
        if np.isfinite(M[0]).any(0).sum() < len(ids) // 2: print(f'::warning::{area}: MOS is missing, left out'); continue
        D = beyond(M, nbm(nb, X, T - dt.timedelta(hours=3))); on = np.nonzero(np.isfinite(D[0]).any(0))[0]
        J['areas'][area] = {'fits': F[area]['fits'], 'share': F[area]['share'], 'near': 24, 'id': [ids[i] for i in on], 'lat': [round(X[i, 1], 4) for i in on], 'lon': [round(X[i, 0], 4) for i in on], 'elev': [round(X[i, 2]) for i in on], **{q: [[None if np.isnan(x) else int(round(x * 10)) for x in row] for row in D[v][:, on]] for v, q in enumerate(VAR)}}
        print(area, len(on), 'stations; middle size of the difference', [round(float(np.nanmedian(abs(D[v]))), 1) for v in range(3)])
    if not J['areas']: raise RuntimeError('MOS is missing')
    p = f'corr/days/outer/{T:%Y%m%d%H}.json'; os.makedirs(os.path.join(a.out, 'corr/days/outer'), exist_ok=True); json.dump(J, open(os.path.join(a.out, p), 'w'), separators=(',', ':')); json.dump({'issue': J['issue'], 'path': p}, open(os.path.join(a.out, 'outer.json'), 'w')); print('made', p, os.path.getsize(os.path.join(a.out, p)), saved.said())


if __name__ == '__main__': main()
