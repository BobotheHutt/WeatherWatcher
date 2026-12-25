"""A first look at precipitation over Hawaii where radar does not see it: NOAA's RRFS (2.5 km, every hour, 15-minute steps; NOMADS keeps two days), GFS and the NBM's hourly chance against what the radars that do see it show.

    python research/hawaii/first.py get  DIR 2026-12-24T00 2026-12-25T18     the models and the MRMS Hawaii precipitation flag, on a grid of 0.02 degrees
    python research/hawaii/first.py score DIR

Truth: the MRMS flag (falling or not) where the radar quality index is 0.5 or more, so that a miss is the model's and not the radar's. Leads 2 to 6 hours after the run's start (a run is out after about 1.4 hours)."""
import sys, os, re, gzip, subprocess, datetime as dt, concurrent.futures as cf, urllib.request as ur, numpy as np
NOM = 'https://nomads.ncep.noaa.gov/pub/data/nccf/com/rrfs/prod'; MR = 'https://noaa-mrms-pds.s3.amazonaws.com/'; GFS = 'https://noaa-gfs-bdp-pds.s3.amazonaws.com'; NBM = 'https://noaa-nbm-grib2-pds.s3.amazonaws.com'
LAT, LON = np.arange(22.9, 18.3, -.02), np.arange(-161.2, -154.2, .02); LEADS = (2, 3, 4, 6)


def nom(u, r=None):                                           # NOMADS sends a header most clients refuse over HTTP/2
    for k in range(3):
        p = subprocess.run(['curl', '-sS', '--http1.1', '-f', '-m', '60', u] + (['-r', f'{r[0]}-{r[1]}'] if r else []), capture_output=True)
        if not p.returncode: return p.stdout
    raise RuntimeError(p.stderr.decode()[:80])


def s3(u, r=None): return ur.urlopen(ur.Request(u, headers={'User-Agent': 'weatherwatcher', **({'Range': f'bytes={r[0]}-{r[1]}'} if r else {})}), timeout=60).read()


def fields(get, url, want):                                   # {name: values, lat, lon} of the messages whose index line matches
    import pygrib; L = get(url + '.idx').decode().splitlines(); o = {}
    for n, rx in want.items():
        k = next(i for i, l in enumerate(L) if re.search(rx, l)); b = get(url, (int(L[k].split(':')[1]), int(L[k + 1].split(':')[1]) - 1 if k + 1 < len(L) else '')); m = pygrib.fromstring(b); la, lo = m.latlons(); o[n] = np.ma.filled(m.values.astype(float), 0), la, np.where(lo > 180, lo - 360, lo)
    return o


_T = {}
def on(v, la, lo):
    from scipy.spatial import cKDTree; key = la.shape, float(la.flat[0]), float(lo.flat[0])
    if key not in _T: X, Y = np.meshgrid(LON, LAT); k = (la > 17) & (la < 24.5) & (lo > -163) & (lo < -152); _T[key] = np.flatnonzero(k)[cKDTree(np.column_stack([la[k], lo[k] * .93])).query(np.column_stack([Y.ravel(), X.ravel() * .93]))[1]].reshape(X.shape)
    return v.ravel()[_T[key]].astype(np.float32)


def flag(t):
    import pygrib; o = []
    for p in ('PrecipFlag_00.00', 'RadarQualityIndex_00.00'):
        for d in (0, -2, 2, -4, 4):
            u = t + dt.timedelta(minutes=d)
            try: b = s3(f'{MR}HAWAII/{p}/{u:%Y%m%d}/MRMS_{p}_{u:%Y%m%d-%H%M}00.grib2.gz'); break
            except Exception: b = None
        if b is None: return None
        m = pygrib.fromstring(gzip.decompress(b)); v = np.asarray(m.values, np.float32); q = m.iDirectionIncrementInDegrees; i, j = np.rint((26 - LAT) / q).astype(int).clip(0, v.shape[0] - 1), np.rint((LON + 164) / q).astype(int).clip(0, v.shape[1] - 1)      # 0.005 degrees here, 0.01 in the lower 48; o.append(v[i][:, j])
    return o


def one(d, r):
    f = f'{d}/{r:%Y%m%d%H}.npz'
    if os.path.exists(f): return
    o = {}
    for L in LEADS:
        t = r + dt.timedelta(hours=L); fh = flag(t)
        if fh is None: continue
        q = fields(nom, f'{NOM}/rrfs.{r:%Y%m%d}/{r:%H}/rrfs.t{r:%H}z.2dfld.2p5km.subh.f{L:03d}.hi.grib2', {'z': rf':REFC:.*:{L} hour fcst', 'p': rf':PRATE:surface:{L} hour fcst'}); g = r.replace(hour=r.hour // 6 * 6) - dt.timedelta(hours=6 if r.hour % 6 < 4 else 0); G = int((t - g).total_seconds() // 3600)
        s = fields(s3, f'{GFS}/gfs.{g:%Y%m%d}/{g:%H}/atmos/gfs.t{g:%H}z.pgrb2.0p25.f{G:03d}', {'p': rf':PRATE:surface:{G} hour fcst'}); n = fields(s3, f'{NBM}/blend.{r:%Y%m%d}/{r:%H}/core/blend.t{r:%H}z.core.f{L + 1:03d}.hi.grib2', {'c': rf':APCP:surface:{L}-{L + 1} hour acc fcst:prob >0.254'})
        o.update({f'flag{L}': fh[0], f'rqi{L}': fh[1], f'z{L}': on(*q['z']), f'p{L}': on(*q['p']) * 3600, f'g{L}': on(*s['p']) * 3600, f'n{L}': on(*n['c'])})
    np.savez_compressed(f + '.t.npz', **o); os.replace(f + '.t.npz', f); print(r, len(o) // 6, flush=True)


if __name__ == '__main__':
    d = sys.argv[2]; os.makedirs(d, exist_ok=True)
    if sys.argv[1] == 'get':
        a, b = [dt.datetime.fromisoformat(x) for x in sys.argv[3:5]]; R = [a + dt.timedelta(hours=h) for h in range(0, int((b - a).total_seconds() // 3600) + 1, 3)]
        def go(r):
            try: one(d, r)
            except Exception as e: print(r, type(e).__name__, str(e)[:120], flush=True)
        with cf.ThreadPoolExecutor(3) as ex: list(ex.map(go, R))
    else:
        import cv2; F = sorted(f for f in os.listdir(d) if f.endswith('.npz')); D = {k: [] for k in 'yzpgn'}; H = {}
        for f in F:
            z = np.load(f'{d}/{f}')
            for L in LEADS:
                if f'z{L}' not in z.files: continue
                k = (z[f'rqi{L}'] >= .5) & (z[f'flag{L}'] > -2.5); y = (z[f'flag{L}'] > 0); D['y'].append(y[k])
                for n in 'zpgn': D[n].append(z[f'{n}{L}'][k])
                for w in (1, 11, 31):                         # about 2, 22 and 62 km
                    b = lambda q: cv2.blur(np.where(k, q, 0).astype(np.float32), (w, w)) / np.maximum(cv2.blur(k.astype(np.float32), (w, w)), 1e-3)
                    for n, th in (('z', 20), ('p', .1), ('g', .1), ('n', 30)): fo, oo = b(z[f'{n}{L}'] >= th), b(y); H.setdefault((n, w), []).append([((fo - oo) ** 2)[k].sum(), (fo ** 2 + oo ** 2)[k].sum()])
        D = {k: np.concatenate(v) for k, v in D.items()}; y = D['y']; print(len(F), 'runs,', len(y), 'points seen well; precipitation at %.2f%%' % (100 * y.mean()))
        for n, nm, T in (('z', 'RRFS echo, dBZ', (10, 20, 30)), ('p', 'RRFS rate, mm/h', (.05, .1, .5)), ('g', 'GFS rate, mm/h', (.05, .1, .5)), ('n', 'NBM hourly chance, %', (10, 20, 30, 50))):
            for t in T: f = D[n] >= t; h = (f & y).sum(); print(f'{nm} >= {t}: CSI {h / max((f | y).sum(), 1):.3f} POD {h / y.sum():.2f} FAR {1 - h / max(f.sum(), 1):.2f} bias {f.sum() / y.sum():.2f}')
            print('   FSS at 2, 22, 62 km:', [round(float(1 - np.sum(H[n, w], 0)[0] / np.sum(H[n, w], 0)[1]), 3) for w in (1, 11, 31)])
