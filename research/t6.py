"""T6: rain, snow and ice after hour 10 from the NBM, against the NWS grid's weather (REDESIGN section 2 and section 5 T6; RESEARCH.md 40).

Question: past our type model (10 hours), the hours, days and nights take their type from the NBM (section 2) unless the NWS grid's weather
is better on held-out dates (the fallback). Nothing is fitted: the two sources are compared once, each read the way the page reads it.

Issues: 03, 09, 15 and 21 UTC on the 15th of every month from January 2025 to December 2026 (held out; for December 2026 only the valid
times already observed). Leads 15, 21, ... 165 hours (valid at 00, 06, 12, 18 UTC, where both NWS files have values), as in week.py.
  NBM    the run started at the issue - 3 hours, forecast hour lead + 3: the conditional type probabilities (PTYPE: rain; freezing rain;
         snow; ice pellets) at the station's grid point, as shares rain, snow, ice (freezing rain + ice pellets), normalized.
  NWS    the newest contiguous-US NDFD weather file at least 10 minutes before the issue (the day 1 to 3 file wins over the day 4 to 7 file
         where both have the time), the station's grid point; the weather string's entries counted as worker/timeline.js typesOf does
         (rain, showers, drizzle, thunderstorms: rain; snow, snow showers: snow; freezing rain, freezing drizzle, ice pellets: ice).
  truth  the station's routine METAR nearest the valid time (within 15 minutes) reporting precipitation in its present weather: RA, DZ,
         SHRA, TSRA rain; SN, SG, SHSN snow; FZRA, FZDZ, PL ice (UP and reports without precipitation are not rows).
Both sources' shares go through typeWord (worker/timeline.js): Rain, Snow, Rain and Snow, Freezing Rain or Sleet, Wintry Mix. Scored on
rows where precipitation was reported and the NWS grid names a precipitation type (it names none when its chance is under about 15%):
  snow   forecast word names snow (Snow, Rain and Snow, Wintry Mix) against snow reported: CSI, POD, FAR, bias
  ice    forecast word names ice (Freezing Rain or Sleet, Wintry Mix) against ice reported: the same
  word   the forecast word equals the word of the reported shares
Differences NBM - NWS with 95% intervals over dates (2,000 resamples); all dates, and NBM version 5 (May 2026 on) alone.

    python3 t6.py obs        METAR present weather, the 15th to the 23rd of each month -> $WW_DATA/t6/obs_YYYYMM.npz
    python3 t6.py fetch [N]  -> $WW_DATA/t6/issue_<T>.npz
    python3 t6.py score      -> results/t6.json
"""
import sys, os, io, csv, json, struct, datetime as dt, concurrent.futures as cf
import numpy as np, pygrib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fetch_temps as FT
import week

OUT = f'{FT.DATA}/t6'
RES = os.path.join(HERE, 'results')
MONTHS = [(y, m) for y in (2025, 2026) for m in range(1, 13)]
HOURS = (3, 9, 15, 21)
LL = tuple(range(15, 166, 6))
LAG = 3
D0, ND = 15, 9
NOW = dt.datetime(2026, 12, 20, 12)
V5 = dt.datetime(2026, 5, 1)
PT = {'rain': 'PTYPE:surface:{f} hour fcst:prob >=1 <2:prob fcst 1/1', 'frz': 'PTYPE:surface:{f} hour fcst:prob >=3 <4:prob fcst 1/1',
      'snow': 'PTYPE:surface:{f} hour fcst:prob >=5 <7:prob fcst 1/1', 'pl': 'PTYPE:surface:{f} hour fcst:prob >=8 <9:prob fcst 1/1'}
WX = {'R': 0, 'RW': 0, 'L': 0, 'T': 0, 'S': 1, 'SW': 1, 'ZR': 2, 'ZL': 2, 'IP': 2}        # rain 0, snow 1, ice 2


# ---- METAR present weather ------------------------------------------------------------------------------------------
def obs_kind(code):
    """shares (rain, snow, ice) of the precipitation in a METAR present-weather group, None if none"""
    o = np.zeros(3); n = 0
    for tok in code.split():
        t = tok.lstrip('+-').replace('VC', '')
        if 'UP' in t:
            continue
        if 'FZRA' in t or 'FZDZ' in t or 'PL' in t:
            o[2] += 1; n += 1
        elif ('SN' in t and not t.startswith('BL') and not t.startswith('DR')) or 'SG' in t:
            o[1] += 1; n += 1
            if 'RA' in t:
                o[0] += 1; n += 1
        elif 'RA' in t or 'DZ' in t:
            o[0] += 1; n += 1
    return o / n if n else None


def obs_month(ym):
    y, m = ym
    fn = f'{OUT}/obs_{y}{m:02d}.npz'
    if os.path.exists(fn):
        return ym, 'cached'
    st = json.load(open(f'{FT.OUT}/stations.json')); idx = {s['id']: i for i, s in enumerate(st)}
    t0 = dt.datetime(y, m, D0); nh = ND * 24
    sh = np.full((nh, len(st), 3), np.nan, np.float32); best = np.full((nh, len(st)), 99.0, np.float32)
    for s in FT.STATES:
        ids = [x['id'] for x in st if x['state'] == s]
        if not ids:
            continue
        q = '&'.join(f'station={i}' for i in ids)
        txt = FT.http(f'{FT.IEM}/cgi-bin/request/asos.py?{q}&data=wxcodes&year1={y}&month1={m}&day1={D0}&year2={y}&month2={m}'
                      f'&day2={D0 + ND}&tz=Etc/UTC&format=onlycomma&report_type=3&missing=empty', timeout=600).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
            h = round((t - t0).total_seconds() / 3600)
            off = abs((t - t0).total_seconds() / 60 - 60 * h)
            i = idx.get(r['station'])
            if i is None or not 0 <= h < nh or off > 15 or off >= best[h, i]:
                continue
            best[h, i] = off
            k = obs_kind(r.get('wxcodes') or '')
            sh[h, i] = k if k is not None else (0, 0, 0)          # 0,0,0: a report without precipitation; NaN: no report
    np.savez_compressed(fn, t0=str(t0), shares=sh)
    return ym, int((np.nansum(sh, 2) > 0).sum())


# ---- NDFD weather strings -------------------------------------------------------------------------------------------
def raw_messages(b):
    i = 0
    while True:
        i = b.find(b'GRIB', i)
        if i < 0:
            return
        L = struct.unpack('>Q', b[i + 8:i + 16])[0]
        yield b[i:i + L]; i += L


def wx_table(msg):
    """the weather strings of one NDFD weather message (GRIB2 local-use section: simple-packed ASCII, null separated)"""
    j = 16
    while j < len(msg) - 4:
        L, n = struct.unpack('>IB', msg[j:j + 5])
        if n == 2:
            s = msg[j:j + L]; cnt = struct.unpack('>I', s[8:12])[0]; nb = s[18]
            data = s[20:20 + (cnt * nb + 7) // 8]; v = int.from_bytes(data, 'big'); tot = len(data) * 8
            ch = bytes(((v >> (tot - nb * (k + 1))) & ((1 << nb) - 1)) for k in range(cnt))
            return ch.decode('ascii', 'replace').split('\x00')
        j += L
    return []


def wx_shares(s):
    o = np.zeros(3); n = 0
    for e in s.split('^'):
        p = e.split(':')
        if len(p) > 1 and p[1] in WX:
            o[WX[p[1]]] += 1; n += 1
    return o / n if n else np.full(3, np.nan)


def ndfd_wx(T):
    """{valid time: (stations, 3) shares} from the newest day 1 to 3 and day 4 to 7 weather files before T"""
    ks = [k for d in (T.date() - dt.timedelta(days=1), T.date()) for k in week.ndfd_keys('wx', d) if k[1] <= T - dt.timedelta(minutes=10)]
    out = {}
    for kind in ('8', '7'):
        c = [k for k in ks if k[0] == kind]
        if not c:
            continue
        b = FT.http(f'{week.NDFD}/{max(c, key=lambda k: k[1])[2]}', timeout=600)
        tmp = os.path.join(week.TMP, f't6_{os.getpid()}.grb'); open(tmp, 'wb').write(b)
        for raw, m in zip(raw_messages(b), pygrib.open(tmp)):
            t = m.validDate
            if t in out or m.values.size != week.NPTS_D:
                continue
            tab = [wx_shares(s) for s in wx_table(raw)]
            ix = np.ma.filled(np.ma.asarray(m.values), -1).ravel()[week.S_D].astype(int)
            out[t] = np.array([tab[i] if 0 <= i < len(tab) else np.full(3, np.nan) for i in ix], np.float32)
        os.remove(tmp)
    return out


# ---- one issue ------------------------------------------------------------------------------------------------------
def issue(T):
    fn = f'{OUT}/issue_{T:%Y%m%d%H}.npz'
    if os.path.exists(fn):
        return T, 'cached'
    try:
        week.setup()
        R = T - dt.timedelta(hours=LAG); ns = len(week.S_N)
        nbm = np.full((len(LL), ns, 3), np.nan, np.float32); nws = np.full_like(nbm, np.nan)
        wx = ndfd_wx(T)
        for i, L in enumerate(LL):
            t = T + dt.timedelta(hours=L)
            if t > NOW:
                continue
            if t in wx:
                nws[i] = wx[t]
            f = L + LAG
            gs = week.nbm_field(f'{FT.NBM}/blend.{R:%Y%m%d}/{R:%H}/core/blend.t{R:%H}z.core.f{f:03d}.co.grib2', [PT[k].format(f=f) for k in PT])
            if any(g is None for g in gs):
                continue
            v = {k: np.ma.filled(np.ma.asarray(g.values, np.float64), np.nan).ravel()[week.S_N] for k, g in zip(PT, gs)}
            nbm[i] = np.stack([v['rain'], v['snow'], v['frz'] + v['pl']], 1)
        np.savez_compressed(fn, nbm=nbm, nws=nws)
        return T, 'ok'
    except Exception as e:
        return T, f'FAIL {repr(e)[:200]}'


def issues():
    return [dt.datetime(y, m, D0, h) for y, m in MONTHS for h in HOURS if dt.datetime(y, m, D0, h) + dt.timedelta(hours=LL[0]) <= NOW]


# ---- scores ---------------------------------------------------------------------------------------------------------
WORDS = ('Rain', 'Snow', 'Rain and Snow', 'Freezing Rain or Sleet', 'Wintry Mix')


def word(sh):
    """worker/timeline.js typeWord without thunder: (n, 3) shares -> word index, -1 where no type"""
    s = sh.sum(1); out = np.full(len(sh), -1)
    with np.errstate(invalid='ignore', divide='ignore'):
        r, n, i = (sh / s[:, None]).T
    ok = np.isfinite(s) & (s > 0)
    out[ok & (i >= 0.2) & (n >= 0.2)] = 4
    out[ok & (i >= 0.2) & (n < 0.2)] = 3
    m = ok & (i < 0.2)
    out[m & (r >= 0.2) & (n >= 0.2)] = 2
    out[m & ~((r >= 0.2) & (n >= 0.2))] = np.where(n > r, 1, 0)[m & ~((r >= 0.2) & (n >= 0.2))]
    return out


def score():
    rows = {'nbm': [], 'nws': [], 'obs': [], 'date': [], 'lead': []}
    obs = {}
    for T in issues():
        fn = f'{OUT}/issue_{T:%Y%m%d%H}.npz'
        if not os.path.exists(fn):
            continue
        z = np.load(fn); key = (T.year, T.month)
        if key not in obs:
            obs[key] = np.load(f'{OUT}/obs_{T.year}{T.month:02d}.npz')['shares']
        t0 = dt.datetime(T.year, T.month, D0)
        for i, L in enumerate(LL):
            h = round(((T + dt.timedelta(hours=L)) - t0).total_seconds() / 3600)
            if h >= obs[key].shape[0]:
                continue
            o = obs[key][h]; ow = word(np.nan_to_num(o)); ow[~np.isfinite(o).all(1)] = -1
            a, b = word(z['nbm'][i]), word(z['nws'][i])
            ok = (ow >= 0) & (a >= 0) & (b >= 0)
            for k, v in (('nbm', a), ('nws', b), ('obs', ow)):
                rows[k].append(v[ok])
            rows['date'].append(np.full(ok.sum(), T.year * 100 + T.month)); rows['lead'].append(np.full(ok.sum(), L))
    R = {k: np.concatenate(v) for k, v in rows.items()}
    SNOW, ICE = np.isin(R['obs'], (1, 2, 4)), np.isin(R['obs'], (3, 4))
    out = {}
    for sub, sel in (('all', np.ones(len(R['obs']), bool)), ('v5', R['date'] >= 202605), ('day1-3', R['lead'] <= 72), ('day4-7', R['lead'] > 72)):
        dates = np.unique(R['date'][sel]); D = len(dates)
        res = {'rows': int(sel.sum()), 'dates': D, 'snow reported': int((SNOW & sel).sum()), 'ice reported': int((ICE & sel).sum())}
        per = {}
        for src in ('nbm', 'nws'):
            f = R[src]
            ev = {'snow': (np.isin(f, (1, 2, 4)), SNOW), 'ice': (np.isin(f, (3, 4)), ICE)}
            c = np.zeros((D, 7))                                     # snow h m f, ice h m f, word right
            for j, d in enumerate(dates):
                s = sel & (R['date'] == d)
                for q, (fc, ob) in enumerate(ev.values()):
                    c[j, 3 * q:3 * q + 3] = ((fc & ob & s).sum(), (~fc & ob & s).sum(), (fc & ~ob & s).sum())
                c[j, 6] = ((f == R['obs']) & s).sum()
            per[src] = c
            t = c.sum(0); n = sel.sum()
            res[src] = {}
            for q, e in enumerate(('snow', 'ice')):
                h, m, fa = t[3 * q:3 * q + 3]
                res[src][e] = {'csi': h / max(h + m + fa, 1), 'pod': h / max(h + m, 1), 'far': fa / max(h + fa, 1), 'bias': (h + fa) / max(h + m, 1)}
            res[src]['word'] = t[6] / max(n, 1)
        rng = np.random.default_rng(0); nn = np.array([(sel & (R['date'] == d)).sum() for d in dates])
        bs = {'snow': [], 'ice': [], 'word': []}
        def csi(c, q):
            h, m, fa = c[3 * q:3 * q + 3]; return h / max(h + m + fa, 1)
        for _ in range(2000):
            ix = rng.integers(0, D, D); a, b = per['nbm'][ix].sum(0), per['nws'][ix].sum(0)
            bs['snow'].append(csi(a, 0) - csi(b, 0)); bs['ice'].append(csi(a, 1) - csi(b, 1)); bs['word'].append((a[6] - b[6]) / max(nn[ix].sum(), 1))
        res['diff'] = {}
        for e in ('snow', 'ice', 'word'):
            d0 = (res['nbm'][e]['csi'] - res['nws'][e]['csi']) if e != 'word' else res['nbm']['word'] - res['nws']['word']
            res['diff'][e] = [d0, float(np.percentile(bs[e], 2.5)), float(np.percentile(bs[e], 97.5))]
        out[sub] = res
        print(f"{sub}: {res['rows']} rows, {D} dates, snow reported {res['snow reported']}, ice reported {res['ice reported']}")
        for e in ('snow', 'ice'):
            a, b = res['nbm'][e], res['nws'][e]
            print(f"  {e:4s} CSI nbm {a['csi']:.3f} nws {b['csi']:.3f}  diff {res['diff'][e][0]:+.3f} [{res['diff'][e][1]:+.3f}, {res['diff'][e][2]:+.3f}]"
                  f"  POD {a['pod']:.3f}/{b['pod']:.3f} FAR {a['far']:.3f}/{b['far']:.3f} bias {a['bias']:.2f}/{b['bias']:.2f}")
        print(f"  word right nbm {res['nbm']['word']:.3f} nws {res['nws']['word']:.3f}  diff {res['diff']['word'][0]:+.3f} [{res['diff']['word'][1]:+.3f}, {res['diff']['word'][2]:+.3f}]")
    os.makedirs(RES, exist_ok=True)
    json.dump(out, open(os.path.join(RES, 't6.json'), 'w'), indent=1, default=float)


if __name__ == '__main__':
    c = sys.argv[1]
    os.makedirs(OUT, exist_ok=True)
    if c == 'obs':
        with cf.ThreadPoolExecutor(3) as ex:
            for r in ex.map(obs_month, [ym for ym in MONTHS if dt.datetime(ym[0], ym[1], D0) < NOW]):
                print(r, flush=True)
    elif c == 'fetch':
        with cf.ProcessPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 4) as ex:
            for T, r in ex.map(issue, issues()):
                print(T, r, flush=True)
    elif c == 'score':
        score()
