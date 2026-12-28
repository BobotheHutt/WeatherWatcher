"""By hand: python pipeline/outside_test.py          real files from every source, compared byte for byte, and the switch with the first source gone. Asks NOAA about 40 times"""
import datetime as dt, hashlib, re, time, urllib.error, urllib.request, outside as O
now = dt.datetime.now(dt.timezone.utc); a, g, j = now - dt.timedelta(hours=4), now - dt.timedelta(hours=10), now - dt.timedelta(hours=1); real = urllib.request.urlopen; dead = {}
def fake(r, timeout=0):
    h = r.full_url.split('/')[2]; k = next((k for k in dead if k in h), None)
    if k is None: return real(r, timeout=timeout)
    raise urllib.error.URLError('timed out') if dead[k] == 0 else urllib.error.HTTPError(r.full_url, dead[k], 'x', {}, None)
urllib.request.urlopen = fake; S = 'https://{}.s3.amazonaws.com/'.format; gh = g.hour // 6 * 6
F = {'HRRR': S('noaa-hrrr-bdp-pds') + f'hrrr.{a:%Y%m%d}/conus/hrrr.t{a:%H}z.wrfsfcf02.grib2', 'HRRR Alaska': S('noaa-hrrr-bdp-pds') + f'hrrr.{a:%Y%m%d}/alaska/hrrr.t{a.hour // 3 * 3:02d}z.wrfsfcf02.ak.grib2', 'NBM': S('noaa-nbm-grib2-pds') + f'blend.{a:%Y%m%d}/{a:%H}/core/blend.t{a:%H}z.core.f003.co.grib2', 'GFS': S('noaa-gfs-bdp-pds') + f'gfs.{g:%Y%m%d}/{gh:02d}/atmos/gfs.t{gh:02d}z.pgrb2.0p25.f003'}
G = {'GOES-19': S('noaa-goes19') + f'?list-type=2&prefix=ABI-L2-ACMC/{j:%Y/%j/%H}/', 'GOES-18': S('noaa-goes18') + f'?list-type=2&prefix=ABI-L2-ACMF/{j:%Y/%j/%H}/', **{f'MRMS {r} {p}': S('noaa-mrms-pds') + f'?list-type=2&max-keys=1000&prefix={r}/{p}/{j:%Y%m%d}/' for r in ('CONUS', 'ALASKA', 'HAWAII', 'CARIB') for p in ('MergedReflectivityQCComposite_00.50', 'PrecipFlag_00.00')}}
def get(u, r=None):
    O._down.clear(); O._told.clear(); t = time.time(); x = O.open(urllib.request.Request(u, headers={'User-Agent': 'weatherwatcher', **({'Range': r} if r else {})}), timeout=60); b = x.read(); return x.url.split('/')[2], hashlib.md5(b).hexdigest()[:8], len(b), round(time.time() - t, 1), b
bad = 0
for n, u in F.items():
    for d in ({}, {'amazonaws': 0}, {'amazonaws': 503, 'googleapis': 503}):
        dead.clear(); dead.update(d); x = get(u, 'bytes=1000000-3000000'); same = x[1:3] == (one if d else x)[1:3]; one = one if d else x; bad += not same; print(f'{n:12s} {x[0]:42s} {x[2]:8d} bytes {x[3]:4.1f} s', 'the same' if same else 'DIFFERS')
for n, u in G.items():
    dead.clear(); keys = lambda b: re.findall(r'<Key>([^<]+)</Key>', b.decode()); x = get(u); dead['amazonaws'] = 404; y = get(u); A, B = keys(x[4]), keys(y[4]); C = set(A) & set(B); ok = len(C) >= .9 * min(len(A), 1000) or len(C) > 20; k = sorted(C)[-1]; f = u.split('?')[0] + k; dead.clear(); p = get(f); dead['amazonaws'] = 0; q = get(f); same = ok and p[1] == q[1]; bad += not same; print(f'{n:50s} {y[0]:26s} listed {len(A)} / {len(B)}, in both {len(C)}; the newest file', 'the same' if p[1] == q[1] else 'DIFFERS')
dead.clear(); u = F['NBM'].replace('f003', 'f999')
try: get(u); bad += 1
except urllib.error.HTTPError as e: print('a file that is nowhere:', e.code); bad += e.code != 404
dead.update({'amazonaws': 0, 'googleapis': 503, 'nomads': 0})
try: get(F['NBM']); bad += 1
except Exception as e: print('every source gone:', type(e).__name__, 'outside' if O.late(e) else 'OURS'); bad += not O.late(e)
dead.clear()                                                  # one byte of a file, as nbm.exists asks: on 2026-12-28 it was taken for a wrong answer and the store stood still
import nbm; one = nbm.exists(F['NBM'] + '.idx'), nbm.exists(F['NBM'].replace('f003', 'f999') + '.idx'); print('one byte, of a file that is there and one that is not:', one); bad += one != (True, False)
print('FAIL' if bad else 'pass', bad)
