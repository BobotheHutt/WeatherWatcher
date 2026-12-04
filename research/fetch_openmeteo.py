"""Other forecast models at a sample of the stations of section 5, from the Open-Meteo archive of past forecasts (RESEARCH.md section 9).

Open-Meteo's Historical Forecast API keeps each model's past forecasts as one hourly series per model, assembled from the start of each run.
That series is the shortest-lead forecast of each model, and some of its values were not yet published at our issue time (global models reach
users hours after their start time), so the comparison favors these models over ours: it is a fair bound, not an exact match of what a visitor
would have seen. Models: ECMWF IFS (0.25 deg), the GFS family (GFS with HRRR over the US), DWD ICON, Canada's GEM, JMA, Meteo-France, the UK
Met Office, and Open-Meteo's own "best match" blend. Variables: 2 m temperature and dew point (deg F), 10 m wind speed (kt).

Sample: every 8th station (about 300), to stay well within the free service's daily limit (non-commercial use).

    python3 fetch_openmeteo.py A
Writes $WW_DATA/temps/om_YYYYmmdd.npz: one array per model and variable, 48 hours from 00 UTC on the day x stations (NaN outside the sample).
"""
import sys, os, json, time, urllib.request, datetime as dt
import numpy as np
import fetch_temps as FT

OUT = FT.OUT
API = 'https://historical-forecast-api.open-meteo.com/v1/forecast'
MODELS = ['best_match', 'ecmwf_ifs025', 'gfs_seamless', 'icon_seamless', 'gem_seamless', 'jma_seamless', 'meteofrance_seamless', 'ukmo_seamless']
VARS = {'temperature_2m': 'temp', 'dew_point_2m': 'dpt', 'wind_speed_10m': 'wind'}
STEP = 8


def day_job(day, st):
    fn = f'{OUT}/om_{day:%Y%m%d}.npz'
    if os.path.exists(fn):
        return 'cached'
    sel = list(range(0, len(st), STEP))
    out = {f'{m}|{v}': np.full((48, len(st)), np.nan, np.float32) for m in MODELS for v in VARS.values()}
    for a in range(0, len(sel), 10):                         # 10 locations per request (larger ones are dropped on the way)
        idx = sel[a:a + 10]
        q = (f'{API}?latitude={",".join(str(st[i]["lat"]) for i in idx)}&longitude={",".join(str(st[i]["lon"]) for i in idx)}'
             f'&start_date={day}&end_date={day + dt.timedelta(days=1)}&hourly={",".join(VARS)}&models={",".join(MODELS)}'
             f'&temperature_unit=fahrenheit&wind_speed_unit=kn&timezone=UTC')
        k = 0
        while True:
            try:
                js = json.loads(urllib.request.urlopen(urllib.request.Request(q, headers={'User-Agent': 'weatherwatcher-research'}), timeout=120).read())
                break
            except Exception as e:
                if '429' in str(e):                         # the free service's per-minute and hourly limits: wait and try again
                    print('limit', day, a, flush=True); time.sleep(600); continue
                k += 1
                if k == 10:
                    raise
                print("retry", day, a, str(e)[:120], flush=True); time.sleep(10 * (k + 1))
        js = js if isinstance(js, list) else [js]
        for i, r in zip(idx, js):
            h = r['hourly']
            for m in MODELS:
                for v, short in VARS.items():
                    key = f'{v}_{m}' if f'{v}_{m}' in h else (v if len(MODELS) == 1 else None)
                    if key and key in h:
                        out[f'{m}|{short}'][:, i] = np.array([np.nan if x is None else x for x in h[key]], np.float32)
        time.sleep(1)
    np.savez_compressed(fn, **out)
    return 'ok'


if __name__ == '__main__':
    st = json.load(open(f'{OUT}/stations.json'))
    for d in FT.dates(sys.argv[1]):
        print(d, day_job(d, st), flush=True)
    print('DONE om', flush=True)
