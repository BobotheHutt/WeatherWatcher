#!/usr/bin/env python3
"""A past radar run made again with the live pipeline, for the prototype's test on summer storms (development dates only, the 8th and 22nd).

    python summer.py YYYYmmddHHMM DIR        DIR/files as the bucket holds a run, then DIR/data by pack.py

As live, but: station reports from the Iowa archive; the NBM run that was the newest then; no hourly type model (the one of the "now" estimate is used); how solid the past hour is drawn comes from the
MRMS precipitation flag of each time, since the estimates of the runs before were not kept. Both today's keys and the prototype read the same files, so the comparison is fair."""
import sys, os, io, csv, json, time, datetime as dt, concurrent.futures as cf
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', '..', 'pipeline'), HERE]
IEM = 'https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py'


def reports(t):
    import corrlib as C, present
    st = json.loads(C.http('https://data.weatherwatcher.net/config/stations.json')); a, b = t - dt.timedelta(minutes=80), t + dt.timedelta(minutes=6); o = io.StringIO(); w = csv.writer(o); w.writerow(['station_id', 'observation_time', 'wx_string']); n = 0
    for s in sorted({x['state'] for x in st}):
        q = '&'.join('station=' + x['id'] for x in st if x['state'] == s)
        x = C.http(f'{IEM}?{q}&data=wxcodes&year1={a.year}&month1={a.month}&day1={a.day}&hour1={a.hour}&minute1={a.minute}&year2={b.year}&month2={b.month}&day2={b.day}&hour2={b.hour}&minute2={b.minute}&tz=Etc/UTC&format=onlycomma&report_type=3&report_type=4&missing=empty', tries=6, timeout=120).decode()
        for r in csv.DictReader(io.StringIO(x)): w.writerow([present.icao(r['station']), r['valid'].replace(' ', 'T') + ':00', r['wxcodes']]); n += 1
    print('station reports', n); return o.getvalue()


def nbm(t0):
    import transition as X, corrlib as C
    from scipy.spatial import cKDTree
    run = (t0 - dt.timedelta(minutes=95)).replace(minute=0, second=0, microsecond=0); F = range(1, 11)
    with cf.ThreadPoolExecutor(5) as ex: ms = list(ex.map(lambda f: X.nbm_message(run, f), F))
    la, lo = X.regional_latlon(); a, b = ms[0].latlons(); nb = cKDTree(C.xyz(a.ravel(), np.where(b > 180, b - 360, b).ravel())).query(C.xyz(la.ravel(), lo.ravel()))[1]
    P = [np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel()[nb].reshape(la.shape) for g in ms]
    return {'run': run.isoformat() + 'Z', 'hour_ends': [(run + dt.timedelta(hours=f)).isoformat() + 'Z' for f in F], 'shape': [len(P)] + list(la.shape)}, np.stack([np.where(np.isfinite(p), np.clip(np.rint(np.nan_to_num(p)), 0, 100), 255).astype(np.uint8) for p in P])


def main(at, d):
    t = dt.datetime.strptime(at, '%Y%m%d%H%M'); f = os.path.abspath(os.path.join(d, 'files')); os.makedirs(f, exist_ok=True); t1 = time.time()
    if not os.path.exists(f + '/manifest/latest.json'):
        import nowcast as N, present, transition
        text = reports(t); live = present.station_reports; present.station_reports = lambda tt, st, x=None: live(tt, st, text); transition.nbm_chance = nbm; N.learned_past = lambda t0: []; N.type_hours = lambda t0: None
        sys.argv = ['nowcast.py', f + '/out', '--at', at, '--long', f, '--fine', f]; N.main(); m = json.load(open(f + '/out/meta.json')); t0 = dt.datetime.fromisoformat(m['issued'][:19]); base = m['long']['base']
        assert m['precip']['method'] == 'learned' and m['long'].get('field'), 'the run is not complete'
        maps = N.mercator_maps(); past = []; fl = {}
        for day in {t0.date(), (t0 - dt.timedelta(hours=1, minutes=3)).date()}: fl.update({N.key_time(k): k for k in N.list_day(day, N.FLAG_PFX)})
        for q in range(4, 61, 4):
            w = t0 - dt.timedelta(minutes=q); k = N.nearest_key(fl, w)
            if not k: continue
            sh, cov = N.precip_share(k); sn = N.type_frac(k)[0]; r = N.share_mercator(sh, cov, maps); g = np.rint(__import__('cv2').remap(sn, maps[0], maps[1], 1) * 255).astype(np.uint8); b = f'{base}past{q}/'; N.save_png(f'{f}/{b}regional/o0.png', np.dstack([r, g, np.zeros_like(r)])); past.append({'time': N.key_time(k).isoformat() + 'Z', 'base': b})
        N.png_wait(); m['precip']['past'] = past; json.dump(m, open(f'{f}/{base}meta.json', 'w')); os.makedirs(f + '/manifest', exist_ok=True); json.dump({'id': at, 'parts': {'radar': {'issue': m['issued'], 'base': base, 'meta': base + 'meta.json'}}}, open(f + '/manifest/latest.json', 'w')); print(f'{at}: the run made again in {time.time() - t1:.0f} s')


if __name__ == '__main__':
    if len(sys.argv) == 3: main(*sys.argv[1:])
