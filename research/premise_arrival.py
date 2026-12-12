"""Premise test P5 of docs/SYSTEM.md: how long after their valid or start time NOAA feeds appear on AWS (S3 LastModified).

RTMA-RU (15-minute analysis), RTMA and URMA (hourly), RRFS (hourly runs, 3 km CONUS 2-D fields) and, for comparison, the HRRR.
Usage: python3 premise_arrival.py 20261205 20261211   ->  $WW_DATA/premise/arrival.json and a printed table (minutes, percentiles).
"""
import os, sys, re, json, datetime as dt, urllib.request, urllib.parse, xml.etree.ElementTree as ET
import numpy as np
NS = {'s': 'http://s3.amazonaws.com/doc/2006-03-01/'}
D = os.path.join(os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')), 'premise')


def ls(b, p):
    out, tok = [], None
    while True:
        u = f'https://{b}.s3.amazonaws.com/?list-type=2&prefix={p}&max-keys=1000' + (f'&continuation-token={urllib.parse.quote(tok)}' if tok else '')
        r = ET.fromstring(urllib.request.urlopen(u, timeout=120).read())
        out += [(c.find('s:Key', NS).text, dt.datetime.strptime(c.find('s:LastModified', NS).text[:19], '%Y-%m-%dT%H:%M:%S'))
                for c in r.findall('s:Contents', NS)]
        t = r.find('s:NextContinuationToken', NS)
        if t is None:
            return out
        tok = t.text


def lag(day, key, lm, hh, mm=0, fh=0):
    v = dt.datetime.strptime(day, '%Y%m%d') + dt.timedelta(hours=hh, minutes=mm)
    return (lm - v).total_seconds() / 60, fh


a, b = [dt.datetime.strptime(x, '%Y%m%d') for x in sys.argv[1:3]]
R = {k: [] for k in ('rtma_ru', 'rtma', 'urma', 'rrfs_f001', 'rrfs_f018', 'rrfs_f084', 'hrrr_f001', 'hrrr_f018', 'hrrr_f048')}
d = a
while d <= b:
    day = f'{d:%Y%m%d}'
    for k, lm in ls('noaa-rtma-pds', f'rtma2p5_ru.{day}/'):
        m = re.search(r't(\d\d)(\d\d)z\.2dvaranl_ndfd\.grb2$', k)
        if m:
            R['rtma_ru'].append(lag(day, k, lm, int(m.group(1)), int(m.group(2)))[0])
    for k, lm in ls('noaa-rtma-pds', f'rtma2p5.{day}/'):
        m = re.search(r't(\d\d)z\.2dvaranl_ndfd\.grb2(_wexp)?$', k)
        if m:
            R['rtma'].append(lag(day, k, lm, int(m.group(1)))[0])
    for k, lm in ls('noaa-urma-pds', f'urma2p5.{day}/'):
        m = re.search(r't(\d\d)z\.2dvaranl_ndfd\.grb2(_wexp)?$', k)
        if m:
            R['urma'].append(lag(day, k, lm, int(m.group(1)))[0])
    for k, lm in ls('noaa-rrfs-ops-pds', f'rrfs.{day}/'):
        m = re.search(r'/(\d\d)/rrfs\.t\d\dz\.prslev\.3km\.f(\d{3})\.conus\.grib2$', k)
        if m and m.group(2) in ('001', '018', '084'):
            R['rrfs_f' + m.group(2)].append(lag(day, k, lm, int(m.group(1)))[0])
    for k, lm in ls('noaa-hrrr-bdp-pds', f'hrrr.{day}/conus/hrrr.'):
        m = re.search(r't(\d\d)z\.wrfsfcf(\d\d)\.grib2$', k)
        if m and m.group(2) in ('01', '18', '48'):
            R['hrrr_f0' + m.group(2)].append(lag(day, k, lm, int(m.group(1)))[0])
    print(day, {k: len(v) for k, v in R.items()}, flush=True)
    d += dt.timedelta(days=1)
out = {k: {'n': len(v), 'p10': float(np.percentile(v, 10)), 'p50': float(np.median(v)), 'p90': float(np.percentile(v, 90)),
           'max': float(np.max(v))} for k, v in R.items() if v}
os.makedirs(D, exist_ok=True)
json.dump(out, open(D + '/arrival.json', 'w'), indent=1)
print(f"{'feed':10s} {'n':>5s} {'p10':>6s} {'p50':>6s} {'p90':>6s} {'max':>6s}  (minutes after valid or start time)")
for k, v in out.items():
    print(f"{k:10s} {v['n']:5d} {v['p10']:6.0f} {v['p50']:6.0f} {v['p90']:6.0f} {v['max']:6.0f}")
