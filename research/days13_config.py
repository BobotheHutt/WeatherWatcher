"""Builds pipeline/days13.json, the fixed inputs of the live day 1 to 3 forecast (pipeline/days13.py, docs/DESIGN.md):

  wind      the fixed wind adjustment of RESEARCH.md section 13e ('fixed table'): the median of observed minus NBM wind (kt) for each NBM
            wind speed (1 kt steps, 0 to 25 and above), local hour (3-hour blocks) and day (lead to 24 hours, to 48, beyond), from every
            2026 date of section 13 (the 8th, 11th, 15th, 19th and 22nd of May to November; the held-out 15ths may be used now that the test
            is done); a cell with fewer than 50 rows is 0
  mos       the stations with GFS MOS in the 2026 archive (section 13d), as ICAO identifiers, with their positions

    python3 days13_config.py        (needs the day_*.npz files of dayahead.py, the observations, and consensus.py's mos_raw cache)
"""
import os, json, gzip, datetime as dt
import numpy as np
import fetch_temps as FT
import dayahead as DA

OUT = FT.OUT
DEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline', 'days13.json')


def main():
    st = json.load(open(f'{OUT}/stations.json')); DA.NST = len(st)
    lon = np.array([s['lon'] for s in st])
    keys, ys = [], []
    for which in ('C', 'devC', 'dev2C'):
        for day in FT.dates(which):
            for hr in FT.ISSUES:
                T = dt.datetime(day.year, day.month, day.day, hr)
                fn = f'{OUT}/day_{T:%Y%m%d%H}.npz'
                if not os.path.exists(fn):
                    continue
                nb_all = np.load(fn)['nbm_wind']
                for i, L in enumerate(DA.LL):
                    V = T + dt.timedelta(hours=L)
                    o, nb = DA.obs('wind', V), nb_all[i]
                    ok = np.isfinite(o) & np.isfinite(nb) & (np.abs(o - nb) <= DA.QC)
                    w = np.clip(np.floor(nb[ok]), 0, 25).astype(int)
                    h = (np.floor(((V.hour + lon[ok] / 15.0) % 24) / 3)).astype(int)
                    g = 0 if L <= 24 else 1 if L <= 48 else 2
                    keys.append((w * 8 + h) * 3 + g); ys.append((o - nb)[ok])
    k, y = np.concatenate(keys), np.concatenate(ys)
    table = np.zeros(26 * 8 * 3)
    for c in np.unique(k):
        sel = k == c
        if sel.sum() >= 50:
            table[c] = np.median(y[sel])
    mos = []
    for s in st:
        f = f'{OUT}/mos_raw/K{s["id"]}_GFS.csv.gz'
        if len(s['id']) == 3 and s['id'].isalpha() and os.path.exists(f) and gzip.decompress(open(f, 'rb').read()).count(b'\n') > 1:
            mos.append(['K' + s['id'], round(s['lat'], 4), round(s['lon'], 4)])
    out = {'about': 'Fixed inputs of pipeline/days13.py, made by research/days13_config.py (see its docstring).',
           'wind': {'units': 'kt, observed minus NBM', 'index': '(speed_bin * 8 + local_hour // 3) * 3 + day_group; speed_bin = min(25, floor(NBM kt)); '
                    'day_group 0: lead <= 24 h, 1: <= 48 h, 2: beyond', 'rows': int(len(y)), 'table': [round(float(x), 2) for x in table]},
           'mos': {'stations': mos}}
    json.dump(out, open(DEST, 'w'), separators=(',', ':'))
    print('rows', len(y), 'cells used', int((table != 0).sum()), 'MOS stations', len(mos))
    t = table.reshape(26, 8, 3)
    for b in (0, 2, 5, 10, 15, 20):
        print('NBM', b, 'kt, day 1 by local hour block:', np.round(t[b, :, 0], 2))


if __name__ == '__main__':
    main()
