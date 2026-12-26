"""Rain or snow in Alaska where something falls: see.py's hours, days and stations. python research/alaska/kind.py get DIR PART/OF | fit DIR | test DIR
Truth: the report's words (snow: SN, SG, GS, IC, PL counted apart as ice with FZ; both rain and snow: half). Candidates: HRRR-Alaska's categories and 2 m temperature, what the other airports report."""
from see import *
KL = (0, 1, 2, 3, 4, 6)
def kinds(t, X):
    import pygrib; o = {}; r = t - dt.timedelta(minutes=65); r = r.replace(minute=0, hour=r.hour // 3 * 3)
    for L in KL:
        f = int((t + dt.timedelta(hours=L) - r).total_seconds() // 3600); U = f'{HR}/hrrr.{r:%Y%m%d}/alaska/hrrr.t{r:%H}z.wrfsfcf{f:02d}.ak.grib2'; I = G.http(U + '.idx').decode().splitlines()
        for n, rx in (('sn', 'CSNOW:surface'), ('ra', 'CRAIN:surface'), ('fz', 'CFRZR:surface'), ('ip', 'CICEP:surface'), ('t', 'TMP:2 m above ground')): o[f'{n}{L}'] = around(pygrib.fromstring(G.message(G.http, U, f':{rx}:{f} hour fcst', I)), X, 8, np.nanmean)
    return o
if __name__ == '__main__' and sys.argv[1] == 'get':
    d = sys.argv[2]; ids, X = sites(d); k, n = map(int, sys.argv[3].split('/')); os.makedirs(d + '/kind', exist_ok=True)
    for t in sorted(DEV + TEST)[k::n]:
        f = f'{d}/kind/{t:%Y%m%d%H}.npz'
        if os.path.exists(f) or t > dt.datetime(2026, 12, 25): continue
        try: np.savez(f + '.t.npz', **kinds(t, X)); os.replace(f + '.t.npz', f)
        except Exception as e: print(t, type(e).__name__, str(e)[:100], flush=True)
elif __name__ == '__main__':
    import bisect; from scipy.optimize import minimize; what, d = sys.argv[1:3]; ids, X = sites(d); LIVE = set(json.load(open(d + '/live_ids.json'))); S_, R_, F_ = re.compile('SN|SG|GS|IC'), re.compile('RA|DZ'), re.compile('FZRA|FZDZ|PL'); R = collections.defaultdict(lambda: ([], []))
    for f in sorted(glob.glob(d + '/wx_*.csv')):
        for q in csv.reader(open(f)):
            if len(q) == 3 and q[1][:2] == '20' and q[2]: a = R[q[0]]; a[0].append(dt.datetime.strptime(q[1], '%Y-%m-%d %H:%M').timestamp() / 60); a[1].append(q[2])
    def rep(s, m, lo, hi): T, v = R[s]; j = bisect.bisect_left(T, m); b = [k for k in (j - 1, j) if 0 <= k < len(T) and lo <= T[k] - m <= hi]; return v[min(b, key=lambda k: abs(T[k] - m))] if b else ''
    share = lambda x: np.nan if not (S_.search(x) or R_.search(x)) else .5 if S_.search(x) and R_.search(x) else 1. if S_.search(x) else 0.
    D = 111.2 * np.hypot(X[:, None, 1] - X[None, :, 1], (X[:, None, 0] - X[None, :, 0]) * np.cos(np.radians(X[:, 1]))[:, None]); np.fill_diagonal(D, 1e9); K = np.exp(-.5 * (D / 150) ** 2)
    def table(cs):
        o = []
        for t in cs:
            f = f'{d}/kind/{t:%Y%m%d%H}.npz'
            if not os.path.exists(f): continue
            z = np.load(f); m = t.timestamp() / 60; w = np.array([share(rep(s, m - 5, -60, 0)) if s in LIVE else np.nan for s in ids]); q = np.isfinite(w); ns, nw = K[:, q] @ w[q], K[:, q].sum(1)
            for L in KL:
                for i, s in enumerate(ids):
                    x = rep(s, m + 60 * L, -15, 15); y = share(x)
                    if np.isfinite(y): o.append([int(f'{t:%Y%m%d}') - 2 * 10 ** 7, L, y, z[f'sn{L}'][i], z[f'ra{L}'][i], z[f't{L}'][i] - 273.15, (ns[i] - nw[i] / 2) / (nw[i] + .5) * 2, bool(F_.search(x)), max(z[f'fz{L}'][i], z[f'ip{L}'][i])])
        return np.nan_to_num(np.array(o, np.float32))
    G_ = lambda T: np.column_stack([T[:, 3], T[:, 4], np.clip(T[:, 5], -8, 8), T[:, 6]]); N = ('sn', 'ra', 't', 'ns')
    def say(T, w, tag):
        k = T[:, 2] != .5; y = T[k, 2] > .5; A = G_(T)[k]; print(tag, len(T), 'reports of rain or snow; snow', f'{100 * y.mean():.0f}%, both {100 * (~k).mean():.1f}%'); near = abs(A[:, 2]) < 3; full = lambda p: f'right {100 * (p == y).mean():.1f}%, within 3 C of freezing {100 * (p == y)[near].mean():.1f}% ({near.sum()})'
        print('   temperature under 1 C      ', full(A[:, 2] < 1)); print('   HRRR categories            ', full(A[:, 0] >= A[:, 1])); print('   built                      ', full(A @ w[:4] + w[4] > 0)); fz = T[:, 7] > 0; h = T[:, 8] > .3; print(f'   freezing rain, drizzle, pellets: {fz.sum()} reports; HRRR has it at {100 * h[fz].mean():.0f}% of them and at {100 * h[~fz].mean():.1f}% of the others')
    if what == 'fit': T = table(DEV); k = T[:, 2] != .5; y = T[k, 2]; A = G_(T)[k]; w = minimize(lambda w: (lambda z: (np.logaddexp(0, z) - y * z).mean() + 1e-3 * (w[:4] ** 2).sum())(A @ w[:4] + w[4]), np.array([2., -2., -.3, .5, 0])).x; say(T, w, 'development:'); J = json.load(open(d + '/alaska.json')); J['kind'] = {**{n: round(float(x), 4) for n, x in zip(N, w)}, 'c': round(float(w[4]), 4)}; json.dump(J, open(d + '/alaska.json', 'w'), separators=(',', ':')); print(J['kind'])
    else: J = json.load(open(d + '/alaska.json'))['kind']; say(table(TEST), np.array([J[n] for n in N] + [J['c']]), 'THE TEST:')
