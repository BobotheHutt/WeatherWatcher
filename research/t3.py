"""T3: a calibrated chance of precipitation in a dry radar hour, against the NBM 1-hour chance (REDESIGN section 3 rule 2 and section 5;
RESEARCH.md section 34).

Question: an hour inside the radar part (to 2 hours) whose 5-minute steps at a place are all dry shows a chance of precipitation in it. Is a
chance calibrated on the radar part's own picture (how close and how strong the nearest precipitation is) better than the NBM 1-hour chance
alone? And the hour that crosses the 2-hour edge, whose first part is covered by dry steps and whose rest is not: is the same fit better there
than the NBM chance? (Rule 2: the crossing hour is combined by a fitted rule, not by assuming the two parts independent.)

Runs: the live radar pipeline (pipeline/nowcast.py --long, as in the nowcast workflow) rerun at past times, as backfill_record.py does, with
one change so that it sees what it would have seen live: the learned precipitation estimate's station-report inputs come from the archived
reports (Iowa Environmental Mesonet: routine and special reports, present weather) instead of the current reports feed. Issue times every 2
hours on each date, at 05, 20, 35 and 50 minutes past the hour in turn, so the crossing hour's covered share is 1/12, 1/3, 7/12 or 5/6.
Dates: development, the 8th and 22nd of May to November 2026 (14 dates); held out, the 15th (set C, 7 dates). NBM version 5 throughout.

For an issue at H:mm the first hour after it, H+1 to H+2, is wholly inside the radar part ("covered hour"); the next, H+2 to H+3, is covered to
H+2:mm ("crossing hour", covered share mm/60). At each station of config/stations.json and each of these hours:
  dry        every step of the radar part inside the hour has the learned estimate's share below 0.5 at the station (the page's wet rule,
             site/app.js PRECIP_SHARE) and radar coverage there; only such hours are scored (a wet hour shows a state, not a chance)
  features   the largest share inside the hour's steps at the station's pixel and within 2, 6 and 12 pixels (about 9, 26 and 53 km of the
             4.4 km regional grid), and the largest within 12 pixels over all steps from now to the hour's end
  NBM        the 1-hour chance of 0.01 in or more for the hour, from the newest run started at least 95 minutes before the issue (runs arrive
             70 to 90 minutes after they start), at the grid point nearest the station
  truth      0.01 in or more measured in the hour: the routine report nearest the hour's end (within 15 minutes) carries the amount since
             the previous routine report (as in RESEARCH 25); trace counts as dry
Fit (development dates only): logistic regression of the truth on the logit of the NBM chance and the features, with separate coefficients
for covered and crossing hours (the crossing hour's covered share and its interaction with the features enter too). Scored once on the held
out dates against the NBM chance alone: Brier score, reliability, and CSI, POD, FAR and frequency bias at 50%; 95% intervals by resampling
dates (2,000 resamples).

    python3 t3.py obs            archived reports for every date (wx inputs and hourly amounts)
    python3 t3.py run [N]        rerun the pipeline at every issue time and sample it (N processes, default 3)
    python3 t3.py one AT OUT     one run with archived reports (used by run)
    python3 t3.py score          fit on development dates, score held out -> results/t3.json
Writes $WW_DATA/t3/: wx_YYYYmmdd.csv.gz, amt_YYYYmmdd.npz, run_YYYYmmddHHMM.npz.
"""
import sys, os, io, csv, gzip, json, math, time, shutil, tempfile, subprocess, runpy, datetime as dt, concurrent.futures as cf
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import fetch_temps as FT

DATA = os.environ.get('WW_DATA', os.path.join(ROOT, 'data'))
OUT = f'{DATA}/t3'
RES = os.path.join(HERE, 'results')
NBM = 'https://noaa-nbm-grib2-pds.s3.amazonaws.com'
SHARE = 0.5
RADII = (0, 2, 6, 12)
MINUTES = (5, 20, 35, 50)
DEV, HELD = FT.dates('devC'), FT.dates('C')


def issues(d):
    return [dt.datetime(d.year, d.month, d.day, h, MINUTES[(h // 2) % 4]) for h in range(0, 24, 2)]


# ---- archived reports ---------------------------------------------------------------------------------------------
def model_stations():
    import pickle
    fn = f'{OUT}/model.pkl'
    if not os.path.exists(fn):
        open(fn, 'wb').write(FT.http('https://data.weatherwatcher.net/models/present/model.pkl', timeout=300))
    return sorted(pickle.load(open(fn, 'rb'))['stations'])


def stations():
    fn = f'{OUT}/stations.json'
    if not os.path.exists(fn):
        open(fn, 'wb').write(FT.http('https://data.weatherwatcher.net/config/stations.json'))
    return json.load(open(fn))


def iem(ids, d0, d1, data, rtype):
    q = '&'.join(f'station={i}' for i in ids) + ''.join(f'&data={x}' for x in data) + ''.join(f'&report_type={r}' for r in rtype)
    return FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&year1={d0.year}&month1={d0.month}&day1={d0.day}&year2={d1.year}&month2={d1.month}'
                   f'&day2={d1.day}&tz=Etc/UTC&format=onlycomma&missing=empty&trace=0.0001', timeout=600).decode()


def obs_date(d):
    wfn, afn = f'{OUT}/wx_{d:%Y%m%d}.csv.gz', f'{OUT}/amt_{d:%Y%m%d}.npz'
    d0, d1 = d - dt.timedelta(days=1), d + dt.timedelta(days=2)
    if not os.path.exists(wfn):
        ids = model_stations(); rows = []
        for k in range(0, len(ids), 150):
            for r in csv.DictReader(io.StringIO(iem(ids[k:k + 150], d0, d1, ['wxcodes'], (3, 4)))):
                t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
                rows.append((FT_icao(r['station']), f'{t:%Y-%m-%dT%H:%M:00Z}', r.get('wxcodes') or ''))
        s = io.StringIO(); w = csv.writer(s); w.writerow(['station_id', 'observation_time', 'wx_string']); w.writerows(rows)
        open(wfn, 'wb').write(gzip.compress(s.getvalue().encode()))
    if not os.path.exists(afn):
        st = stations(); idx = {x['id']: i for i, x in enumerate(st)}
        t0 = dt.datetime(d0.year, d0.month, d0.day); nh = 72
        amt = np.full((nh, len(st)), np.nan, np.float32); best = np.full(amt.shape, 99.0, np.float32)
        ids = [x['id'] for x in st]
        for k in range(0, len(ids), 150):
            for r in csv.DictReader(io.StringIO(iem(ids[k:k + 150], d0, d1, ['p01i'], (3,)))):
                t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
                h = round((t - t0).total_seconds() / 3600); off = abs((t - t0).total_seconds() / 60 - 60 * h)
                i = idx.get(r['station'])
                if i is None or not 0 <= h < nh or off > 15 or off >= best[h, i]:
                    continue
                best[h, i] = off
                v = r.get('p01i')
                amt[h, i] = float(v) if v not in (None, '') and 0 <= float(v) < 10 else np.nan
        np.savez_compressed(afn, t0=str(t0), amt=amt)          # amt[h]: inches in the hour ending at t0 + h hours
    return d


def FT_icao(sid):
    return 'K' + sid if len(sid) == 3 else sid


# ---- one run ------------------------------------------------------------------------------------------------------
def one(at, out):
    """nowcast.py OUT/out --at AT --long OUT/detail, with the archived station reports in place of the current feed"""
    t = dt.datetime.strptime(at, '%Y%m%d%H%M')
    text = gzip.decompress(open(f'{OUT}/wx_{t:%Y%m%d}.csv.gz', 'rb').read()).decode()
    sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
    import present
    orig = present.station_reports
    present.station_reports = lambda tt, st, txt=None: orig(tt, st, text)
    os.environ['WW_PRESENT_MODEL'] = f'{OUT}/model.pkl'
    os.environ['WW_PREV_META'] = 'http://127.0.0.1:9/none'      # no past runs to list (the live manifest is not for this time)
    sys.argv = ['nowcast.py', f'{out}/out', '--at', at, '--long', f'{out}/detail']
    os.chdir(ROOT)
    runpy.run_path(os.path.join(ROOT, 'pipeline', 'nowcast.py'), run_name='__main__')


def merc_y(lat):
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


NBMIDX = {}
def nbm_chance(t, hour_end, lat, lon):
    R = (t - dt.timedelta(minutes=95)).replace(minute=0)
    f = int((hour_end - R).total_seconds() // 3600)
    url = f'{NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{f:03d}.co.grib2'
    nm = f'APCP:surface:{f - 1}-{f} hour acc fcst:prob >0.254:prob fcst 255/255'
    idx = FT.http(url + '.idx').decode().splitlines()
    k = next(i for i, l in enumerate(idx) if ':'.join(l.split(':')[3:]) == nm)
    import pygrib
    g = pygrib.fromstring(FT.http(url, (int(idx[k].split(':')[1]), int(idx[k + 1].split(':')[1]) - 1)))
    if 'n' not in NBMIDX:
        NBMIDX['n'] = FT.nearest(g, lat, lon)
    return np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel()[NBMIDX['n']] / 100.0


def sample_run(t, out):
    from PIL import Image
    from scipy.ndimage import maximum_filter
    meta = json.load(open(f'{out}/out/meta.json'))
    st = stations(); lat = np.array([s['lat'] for s in st]); lon = np.array([s['lon'] for s in st])
    b, lv = meta['bounds'], meta['levels']['regional']; W, H = lv['width'], lv['height']
    cx = np.floor((lon - b['west']) / (b['east'] - b['west']) * W).astype(int)
    yN, yS = merc_y(b['north']), merc_y(b['south'])
    cy = np.floor((yN - np.array([merc_y(a) for a in lat])) / (yN - yS) * H).astype(int)
    ok = (cx >= 0) & (cy >= 0) & (cx < W) & (cy < H); cx, cy = np.clip(cx, 0, W - 1), np.clip(cy, 0, H - 1)
    pr = meta.get('precip') or {}
    t0 = dt.datetime.strptime(meta['issued'][:19], '%Y-%m-%dT%H:%M:%S')
    mins, val = [], []                                      # val: steps x radii x stations, codes (0 no coverage, 1 + 20 x share)
    for nm in pr.get('frames', []):
        m = 0 if nm == 'o0' else int(nm[1:])
        p = os.path.join(out, 'detail', pr['base'].strip('/'), 'regional', nm + '.png')
        if m > 120 or not os.path.exists(p):
            continue
        img = np.asarray(Image.open(p)); img = img[..., 0] if img.ndim == 3 else img
        mins.append(m); val.append(np.stack([(maximum_filter(img, 2 * r + 1) if r else img)[cy, cx] for r in RADII]))
    if not mins:
        return None
    mins = np.array(mins); val = np.stack(val).astype(np.int16)
    h1 = t0.replace(minute=0, second=0) + dt.timedelta(hours=1)
    rows = {}
    for j, hs in enumerate((h1, h1 + dt.timedelta(hours=1))):
        a = (hs - t0).total_seconds() / 60; e = a + 60
        sel = (mins >= a) & (mins < e)                      # the hour's steps
        if not sel.any():
            return None
        v = val[sel]
        cov = ok & (v[:, 0] > 0).all(0)
        share = np.where(v > 0, (v - 1) / 20.0, 0.0)
        dry = cov & (share[:, 0].max(0) < SHARE)
        allr = np.where(val[mins < e][:, 3] > 0, (val[mins < e][:, 3] - 1) / 20.0, 0.0).max(0)
        rows[j] = dict(dry=dry, cov=cov, f=share.max(0).astype(np.float32), up=allr.astype(np.float32),
                       c=np.float32(min(1.0, (120 - a) / 60.0)), hs=hs,
                       p=nbm_chance(t0, hs + dt.timedelta(hours=1), lat, lon).astype(np.float32))
    return t0, rows


def run_job(at):
    fn = f'{OUT}/run_{at}.npz'
    if os.path.exists(fn):
        return at, 'cached'
    tmp = tempfile.mkdtemp(dir=os.environ.get('WW_TMP'))
    try:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), 'one', at, tmp], capture_output=True, text=True, timeout=1500)
        if not os.path.exists(f'{tmp}/out/meta.json'):
            return at, 'FAIL run ' + (r.stdout[-200:] + r.stderr[-400:]).replace('\n', ' | ')
        t = dt.datetime.strptime(at, '%Y%m%d%H%M')
        s = sample_run(t, tmp)
        if s is None:
            return at, 'FAIL no precip frames'
        t0, rows = s
        np.savez_compressed(fn, issued=str(t0), **{f'{k}{j}': (np.array(str(v)) if k == 'hs' else v) for j, R in rows.items() for k, v in R.items()})
        rep = [l for l in r.stdout.splitlines() if l.startswith('present:')]
        import re
        m = re.search(r"'reports': (\d+)", rep[0]) if rep else None
        return at, f"ok reports {m.group(1) if m else '?'}"
    except Exception as e:
        return at, f'FAIL {e}'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---- scoring ------------------------------------------------------------------------------------------------------
def logit(p):
    p = np.clip(p, 0.005, 0.995)
    return np.log(p / (1 - p))


def table(dates):
    """rows of dry covered hours: (date index, kind 0 covered / 1 crossing, NBM chance, features, covered share, truth)"""
    out = []
    for di, d in enumerate(dates):
        a = np.load(f'{OUT}/amt_{d:%Y%m%d}.npz'); t0 = dt.datetime.fromisoformat(str(a['t0'])); amt = a['amt']
        for t in issues(d):
            fn = f'{OUT}/run_{t:%Y%m%d%H%M}.npz'
            if not os.path.exists(fn):
                continue
            z = np.load(fn)
            for j in (0, 1):
                hs = dt.datetime.fromisoformat(str(z[f'hs{j}']))
                h = round((hs + dt.timedelta(hours=1) - t0).total_seconds() / 3600)
                y = amt[h] if 0 <= h < amt.shape[0] else np.full(amt.shape[1], np.nan)
                m = z[f'dry{j}'] & np.isfinite(z[f'p{j}']) & np.isfinite(y)
                n = int(m.sum())
                out.append(np.column_stack([np.full(n, di), np.full(n, j), z[f'p{j}'][m], z[f'f{j}'][:, m].T, z[f'up{j}'][m],
                                            np.full(n, float(z[f'c{j}'])), (y[m] >= 0.01).astype(float)]))
    return np.concatenate(out)


def design(T, radar=True):
    """radar=False: the NBM chance recalibrated alone (the same terms without the radar features), to separate calibration from the radar's
    information"""
    lp = logit(T[:, 2]); f = T[:, 3:7]; up = T[:, 7:8]; c = T[:, 8:9]; k = T[:, 1:2]
    base = np.column_stack([lp, f, up]) if radar else lp[:, None]
    return np.column_stack([base * (1 - k), base * k, k, k * c, k * c * lp[:, None]])


def fit(X, y, l2=1e-3, it=50):
    X1 = np.column_stack([np.ones(len(X)), X]); w = np.zeros(X1.shape[1])
    for _ in range(it):                                     # Newton's method with a small ridge
        p = 1 / (1 + np.exp(-X1 @ w)); g = X1.T @ (p - y) + l2 * w
        Hm = (X1 * (p * (1 - p))[:, None]).T @ X1 + l2 * np.eye(len(w))
        step = np.linalg.solve(Hm, g); w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def predict(w, X):
    return 1 / (1 + np.exp(-np.column_stack([np.ones(len(X)), X]) @ w))


def boot(di, a, b, y, n=2000, seed=0):
    """Brier(a) - Brier(b), median and 95% interval over resampled dates"""
    D = int(di.max()) + 1; rng = np.random.default_rng(seed)
    ea = np.bincount(di, (a - y) ** 2, D); eb = np.bincount(di, (b - y) ** 2, D); nn = np.bincount(di, None, D)
    out = []
    for _ in range(n):
        i = rng.integers(0, D, D)
        out.append((ea[i].sum() - eb[i].sum()) / nn[i].sum())
    return [round(float(x), 5) for x in np.percentile(out, [50, 2.5, 97.5])]


def cats(p, y):
    f = p >= 0.5; o = y > 0
    h, mi, fa = int((f & o).sum()), int((~f & o).sum()), int((f & ~o).sum())
    return {'csi': round(h / max(h + mi + fa, 1), 4), 'pod': round(h / max(h + mi, 1), 4), 'far': round(fa / max(h + fa, 1), 4),
            'bias': round((h + fa) / max(h + mi, 1), 3)}


def reliab(p, y):
    out = []
    for lo in np.arange(0, 1, 0.1):
        m = (p >= lo) & (p < lo + 0.1)
        if m.sum():
            out.append([round(float(lo), 1), int(m.sum()), round(float(p[m].mean()), 3), round(float(y[m].mean()), 3)])
    return out


def score():
    Td, Th = table(DEV), table(HELD)
    w = fit(design(Td), Td[:, 9]); w0 = fit(design(Td, False), Td[:, 9])
    res = {'coef': [round(float(x), 4) for x in w], 'coef_recal': [round(float(x), 4) for x in w0], 'rows_dev': int(len(Td)), 'rows_held': int(len(Th))}
    ph = predict(w, design(Th)); p0 = predict(w0, design(Th, False)); di = Th[:, 0].astype(int); y = Th[:, 9]
    Th[:, 8] = np.round(Th[:, 8] * 12) / 12                 # covered share: 1/12, 4/12, 7/12, 10/12 (the issue minute's seconds aside)
    for k, name in ((0, 'covered'), (1, 'crossing')):
        m = Th[:, 1] == k
        if not m.any():
            continue
        a, b, r = ph[m], Th[m, 2], p0[m]
        clim = Td[Td[:, 1] == k, 9].mean()
        res[name] = {'rows': int(m.sum()), 'base_rate': round(float(y[m].mean()), 4), 'base_rate_dev': round(float(clim), 4),
                     'brier_fit': round(float(np.mean((a - y[m]) ** 2)), 5), 'brier_recal': round(float(np.mean((r - y[m]) ** 2)), 5),
                     'brier_nbm': round(float(np.mean((b - y[m]) ** 2)), 5), 'brier_clim': round(float(np.mean((clim - y[m]) ** 2)), 5),
                     'fit-nbm': boot(di[m], a, b, y[m]), 'recal-nbm': boot(di[m], r, b, y[m]), 'fit-recal': boot(di[m], a, r, y[m]),
                     'cats_fit': cats(a, y[m]), 'cats_recal': cats(r, y[m]), 'cats_nbm': cats(b, y[m]),
                     'reliability_fit': reliab(a, y[m]), 'reliability_recal': reliab(r, y[m]), 'reliability_nbm': reliab(b, y[m])}
        for c in sorted(set(np.round(Th[m, 8], 3))):
            mm = m & (np.round(Th[:, 8], 3) == c)
            res[name][f'share {c}'] = {'rows': int(mm.sum()), 'brier_fit': round(float(np.mean((ph[mm] - y[mm]) ** 2)), 5),
                                       'brier_nbm': round(float(np.mean((Th[mm, 2] - y[mm]) ** 2)), 5),
                                       'fit-nbm': boot(di[mm], ph[mm], Th[mm, 2], y[mm]), 'fit-recal': boot(di[mm], ph[mm], p0[mm], y[mm])}
    os.makedirs(RES, exist_ok=True)
    json.dump(res, open(f'{RES}/t3.json', 'w'), indent=1)
    print(json.dumps({k: (v if not isinstance(v, dict) else {x: v[x] for x in v if not x.startswith('reliab')}) for k, v in res.items()}, indent=1))


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    what = sys.argv[1]
    if what == 'obs':
        model_stations(); stations()
        for d in DEV + HELD:
            print(obs_date(d), flush=True)
    elif what == 'one':
        one(sys.argv[2], sys.argv[3])
    elif what == 'run':
        jobs = [f'{t:%Y%m%d%H%M}' for d in DEV + HELD for t in issues(d)]
        if len(sys.argv) > 3:
            jobs = jobs[:int(sys.argv[3])]
        with cf.ThreadPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 3) as ex:
            futs = []
            for at in jobs:
                while not os.path.exists(f'{OUT}/wx_{at[:8]}.csv.gz'):
                    time.sleep(30)
                futs.append(ex.submit(run_job, at))
            for f in cf.as_completed(futs):
                print(*f.result(), flush=True)
    elif what == 'score':
        score()
