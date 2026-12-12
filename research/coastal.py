"""Coastal and offshore weather observations in the hourly correction (RESEARCH.md section 14).

Question: the hourly correction spreads the error that stations show now to nearby places (sections 5 and 8). Airport stations are sparse along
coasts and absent offshore. Do NOAA's weather buoys and C-MAN stations (NDBC) and the NOAA tide stations that carry weather sensors (CO-OPS),
which report air temperature, wind and (many buoys) dew point, improve the correction at coastal places?

Test: the plain field correction of section 5 (Gaussian-weighted mean of current errors at other sites, sigma 50 km, shrunk where sites are
sparse, fading as exp(-L / 6 h)), scored at coastal airport stations (within 50 km of a marine site with a reading), each left out of its own
field, leads 1 to 12 hours, NBM run T-2h as in section 5. Compared: the field from airport stations only, and with the marine sites added,
raw or with each marine site's own mean error removed (its mean on the development dates: a buoy sensor at 4 m over water does not measure
what a 2 m land sensor does, so its constant offset from the NBM is not news). Nothing else tuned. Held out: the 15th of May to November 2026
(set C); development (for the marine offsets only): the 8th and 22nd.

    python3 coastal.py sites      NDBC and CO-OPS sites with weather sensors in and near the contiguous US
    python3 coastal.py obs        their readings at the issue times
    python3 coastal.py nbm        the NBM at those sites at the issue times
    python3 coastal.py score
Writes $WW_DATA/temps/marine_sites.json, marine_obs.npz, marine_nbm.npz; results/coastal_C.json.
"""
import sys, os, io, re, gzip, json, datetime as dt, multiprocessing as mp
import numpy as np
import fetch_temps as FT
import dayahead as DA

OUT = FT.OUT
RES = DA.RES
VARS = ('temp', 'dpt', 'wind')
KT = 1.943844
NDBC = 'https://www.ndbc.noaa.gov'
COOPS = 'https://api.tidesandcurrents.noaa.gov'
MON = {5: ('May', '5'), 6: ('Jun', '6'), 7: ('Jul', '7'), 8: ('Aug', '8'), 9: ('Sep', '9'), 10: ('Oct', 'a'), 11: ('Nov', 'b')}
SIG, TAU, SHRINK = 50.0, 6.0, 0.5


def issues():
    return [dt.datetime(d.year, d.month, d.day, h) for d in FT.dates('C') + FT.dates('devC') for h in FT.ISSUES]


def in_box(lat, lon):
    return 24 <= lat <= 50 and -126 <= lon <= -66


def sites():
    out = []
    x = FT.http(f'{NDBC}/activestations.xml').decode()
    for m in re.finditer(r'<station ([^>]*)/>', x):
        a = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        if a.get('met') == 'y' and in_box(float(a['lat']), float(a['lon'])):
            out.append({'id': a['id'], 'src': 'ndbc', 'type': a.get('type', ''), 'lat': float(a['lat']), 'lon': float(a['lon'])})
    j = json.loads(FT.http(f'{COOPS}/mdapi/prod/webapi/stations.json?type=met'))
    for s in j['stations']:
        lat, lon = float(s['lat']), float(s['lng'])
        if not in_box(lat, lon):
            continue
        if any(abs(lat - o['lat']) < 0.01 and abs(lon - o['lon']) < 0.01 for o in out):     # NOS stations also listed by NDBC
            continue
        out.append({'id': str(s['id']), 'src': 'coops', 'type': 'tide station', 'lat': lat, 'lon': lon})
    json.dump(out, open(f'{OUT}/marine_sites.json', 'w'))
    print('sites', len(out), {k: sum(o['src'] == k for o in out) for k in ('ndbc', 'coops')}, flush=True)


def num(x, bad):
    try:
        v = float(x)
    except ValueError:
        return np.nan
    return np.nan if v >= bad else v


def site_obs(args):
    """readings nearest each issue time (within 10 minutes): temp and dew point deg F, wind kt"""
    j, s = args
    Ts = issues(); o = np.full((len(Ts), 3), np.nan, np.float32)
    try:
        if s['src'] == 'ndbc':
            for m in sorted({T.month for T in Ts}):
                fold, c = MON[m]
                try:
                    raw = gzip.decompress(FT.http(f'{NDBC}/data/stdmet/{fold}/{s["id"].lower()}{c}2026.txt.gz', tries=2)).decode()
                except Exception:
                    continue
                rec = {}
                for line in raw.splitlines():
                    if line.startswith('#'):
                        continue
                    p = line.split()
                    t = dt.datetime(int(p[0]), int(p[1]), int(p[2]), int(p[3]), int(p[4]))
                    rec[t] = (num(p[13], 999), num(p[15], 999), num(p[6], 99))
                for i, T in enumerate(Ts):
                    if T.month != m:
                        continue
                    best = min((abs((t - T).total_seconds()), t) for t in [T + dt.timedelta(minutes=k) for k in range(-10, 11)] if t in rec) \
                        if any(T + dt.timedelta(minutes=k) in rec for k in range(-10, 11)) else None
                    if best:
                        a, d, w = rec[best[1]]
                        o[i] = [a * 1.8 + 32, d * 1.8 + 32, w * KT]
        else:
            for d in sorted({T.date() for T in Ts}):
                b = f'{d:%Y%m%d}'
                for k, prod in enumerate(('air_temperature', 'wind')):
                    try:
                        txt = FT.http(f'{COOPS}/api/prod/datagetter?product={prod}&station={s["id"]}&begin_date={b}&end_date={b}&time_zone=gmt'
                                      f'&units=english&format=csv&application=research', tries=2).decode()
                    except Exception:
                        continue
                    rec = {}
                    for line in txt.splitlines()[1:]:
                        p = line.split(',')
                        if len(p) > 1 and p[1].strip():
                            rec[dt.datetime.strptime(p[0], '%Y-%m-%d %H:%M')] = float(p[1])
                    for i, T in enumerate(Ts):
                        if T.date() != d:
                            continue
                        c = [t for t in [T + dt.timedelta(minutes=m) for m in range(-10, 11)] if t in rec]
                        if c:
                            v = rec[min(c, key=lambda t: abs((t - T).total_seconds()))]
                            o[i, 0 if k == 0 else 2] = v                      # english units: deg F, wind in knots
        return j, o
    except Exception as e:
        print('FAIL', s['id'], str(e)[:100], flush=True)
        return j, o


def obs():
    S = json.load(open(f'{OUT}/marine_sites.json'))
    O = np.full((len(issues()), len(S), 3), np.nan, np.float32)
    with mp.Pool(4) as p:
        for n, (j, o) in enumerate(p.imap_unordered(site_obs, list(enumerate(S)))):
            O[:, j] = o
            if n % 50 == 0:
                print(n, flush=True)
    for k in (0, 1):
        O[..., k][(O[..., k] < -40) | (O[..., k] > 120)] = np.nan
    O[..., 2][(O[..., 2] < 0) | (O[..., 2] > 100)] = np.nan
    np.savez_compressed(f'{OUT}/marine_obs.npz', obs=O)
    print('DONE obs; sites with any reading', int(np.isfinite(O).any((0, 2)).sum()), flush=True)


NAMES = {'temp': ':TMP:2 m above ground:2 hour fcst:', 'dpt': ':DPT:2 m above ground:2 hour fcst:', 'wind': ':WIND:10 m above ground:2 hour fcst:'}
def nbm_job(args):
    i, T = args
    R = T - dt.timedelta(hours=2)
    try:
        gs = FT.field(f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f002.co.grib2', [NAMES[v] for v in VARS])
        return i, np.stack([DA.k2f(gs[0].values.ravel()[IDX]), DA.k2f(gs[1].values.ravel()[IDX]),
                            np.asarray(gs[2].values.ravel()[IDX], np.float32) * KT], 1)
    except Exception as e:
        print('FAIL', T, str(e)[:100], flush=True)
        return i, None


def nbm():
    global IDX
    S = json.load(open(f'{OUT}/marine_sites.json'))
    g = FT.field(f'{FT.NBM}/blend.20261015/06/core/blend.t06z.core.f002.co.grib2', [NAMES['temp']])[0]
    IDX = FT.nearest(g, [s['lat'] for s in S], [s['lon'] for s in S])
    Ts = issues(); F = np.full((len(Ts), len(S), 3), np.nan, np.float32)
    with mp.Pool(4) as p:
        for i, a in p.imap_unordered(nbm_job, list(enumerate(Ts))):
            if a is not None:
                F[i] = a
    np.savez_compressed(f'{OUT}/marine_nbm.npz', nbm=F)
    print('DONE nbm', flush=True)


# ---- scoring ---------------------------------------------------------------------------------------------------------
def dist_km(la1, lo1, la2, lo2):
    dx = (lo2[None] - lo1[:, None]) * 111.32 * np.cos(np.radians(la1[:, None])); dy = (la2[None] - la1[:, None]) * 111.2
    return np.sqrt(dx * dx + dy * dy)


def score():
    st = json.load(open(f'{OUT}/stations.json')); S = json.load(open(f'{OUT}/marine_sites.json'))
    slat, slon = np.array([s['lat'] for s in st]), np.array([s['lon'] for s in st])
    mlat, mlon = np.array([s['lat'] for s in S]), np.array([s['lon'] for s in S])
    MO = np.load(f'{OUT}/marine_obs.npz')['obs']; MF = np.load(f'{OUT}/marine_nbm.npz')['nbm']
    Ts = issues(); ME = MO - MF                                 # marine errors at T: issue x site x var
    ME[np.abs(ME) > 20] = np.nan
    dev = np.array([T.day != 15 for T in Ts])
    off = np.nanmean(ME[dev], 0)                                # each site's mean error on the development dates
    n_dev = np.isfinite(ME[dev]).sum(0)
    off = np.where(n_dev >= 8, off, np.nan)                     # sites with too few development readings are left out of the 'offset' variant
    Dss = dist_km(slat, slon, slat, slon); Dsm = dist_km(slat, slon, mlat, mlon)
    Gss = np.exp(-Dss ** 2 / (2 * SIG ** 2)); np.fill_diagonal(Gss, 0); Gsm = np.exp(-Dsm ** 2 / (2 * SIG ** 2))
    has = np.isfinite(ME[~dev]).any((0, 2))
    coastal = (Dsm[:, has] <= 50).any(1)
    print('marine sites with held-out readings', int(has.sum()), 'coastal airport stations', int(coastal.sum()), flush=True)
    R = {}
    for i, T in enumerate(Ts):
        if T.day != 15:
            continue
        f1, f2 = f'{OUT}/{T:%Y%m%d%H}.npz', f'{OUT}/vars_{T:%Y%m%d%H}.npz'
        if not (os.path.exists(f1) and os.path.exists(f2)):
            continue
        A, B = np.load(f1), np.load(f2)
        acc = R.setdefault(T.date(), {})
        for k, v in enumerate(VARS):
            fc = A['nbm'] if v == 'temp' else B['nbm_dpt' if v == 'dpt' else 'nbm_wind']
            e = DA.obs(v, T) - fc[0]
            e = np.where(np.isfinite(e) & (np.abs(e) <= 20), e, np.nan)
            ok_s = np.isfinite(e); es = np.nan_to_num(e)
            em = ME[i, :, k]; ok_m = np.isfinite(em); emr = np.nan_to_num(em)
            emo = em - off[:, k]; ok_mo = np.isfinite(emo); emor = np.nan_to_num(emo)
            fields = {
                'airports': (Gss @ es) / (Gss @ ok_s + SHRINK),
                'with marine': (Gss @ es + Gsm @ emr) / (Gss @ ok_s + Gsm @ ok_m + SHRINK),
                'with marine, offset removed': (Gss @ es + Gsm @ emor) / (Gss @ ok_s + Gsm @ ok_mo + SHRINK),
            }
            for L in range(1, 13):
                o = DA.obs(v, T + dt.timedelta(hours=L))
                ok = coastal & np.isfinite(o) & np.isfinite(fc[L]) & (np.abs(o - fc[L]) <= 20)
                m = {'nbm': fc[L]}
                for nm, fld in fields.items():
                    m['nbm + field, ' + nm] = fc[L] + fld * np.exp(-L / TAU)
                for nm, x in m.items():
                    a = acc.setdefault((nm, v, L), [0.0, 0])
                    a[0] += float(np.abs(o[ok] - x[ok]).sum()); a[1] += int(ok.sum())
    res = {'marine sites with held-out readings': int(has.sum()), 'coastal airport stations': int(coastal.sum()),
           'marine sites by source': {k: int(sum(1 for j, s in enumerate(S) if has[j] and s['src'] == k)) for k in ('ndbc', 'coops')}, 'C': {}}
    base = 'nbm + field, airports'
    for v in VARS:
        res['C'][v] = {}
        for L in (1, 2, 3, 6, 9, 12):
            r = {nm: round(DA.mae(R, R, nm, v, [L])[0], 3) for nm in ('nbm', base, 'nbm + field, with marine', 'nbm + field, with marine, offset removed')}
            r['rows'] = DA.mae(R, R, 'nbm', v, [L])[1]
            r['airports - nbm'] = DA.boot(R, base, 'nbm', v, [L])
            r['with marine - airports'] = DA.boot(R, 'nbm + field, with marine', base, v, [L])
            r['offset removed - airports'] = DA.boot(R, 'nbm + field, with marine, offset removed', base, v, [L])
            res['C'][v][f'{L} h'] = r
            print(v, L, json.dumps(r), flush=True)
    json.dump(res, open(f'{RES}/coastal_C.json', 'w'), indent=1)


IDX = None
if __name__ == '__main__':
    {'sites': sites, 'obs': obs, 'nbm': nbm, 'score': score}[sys.argv[1]]()
