"""Which rule for "precipitating now" on the page's 4.4 km pixels (RESEARCH.md section 19)?

The radar pipeline pools the 0.01 degree MRMS grid into 4 x 4 blocks (4.4 km). The page reads the block at the place ("at") and the
strongest block within 2 blocks ("near"). Section 16 tested the MRMS precipitation flag at the station's own 0.01 degree cell; this
samples the same scans as premise_precip.py (the composite nearest H:54, the flag nearest it) on the pipeline's blocks:
    bz      block maximum reflectivity (dBZ, as nowcast.decode)
    bznear  the strongest block within 2 blocks
    bsh     share of the block's covered cells with precipitation in the flag (flag > 0)
    bnear   the largest share within 2 blocks
Writes $WW_DATA/premise/block/YYYYmmdd.npz.
    python3 flag_block.py fetch [dates]
    WW_DATES=... python3 flag_block.py report
"""
import os, sys, gzip, datetime as dt
import concurrent.futures as cf
import numpy as np
import premise_precip as PP

D = PP.D


def block_fields(z, f):
    """z: reflectivity (-999 no coverage), f: flag (-3 no coverage); -> block max dBZ, block precipitation share, coverage"""
    cov = (z > -998).reshape(875, 4, 1750, 4)
    bz = np.clip(z, 0, 95).reshape(875, 4, 1750, 4).max(axis=(1, 3))
    fc = (f >= -2).reshape(875, 4, 1750, 4)
    bsh = (f > 0).reshape(875, 4, 1750, 4).sum(axis=(1, 3)) / np.maximum(fc.sum(axis=(1, 3)), 1)
    return bz.astype(np.float32), bsh.astype(np.float32), cov.any(axis=(1, 3))


def fetch(day):
    import pygrib
    fn = f'{D}/block/{day}.npz'
    if os.path.exists(fn):
        return
    ids, S, _ = PP.load_st()
    lat = np.array([S[s]['lat'] for s in ids]); lon = np.array([S[s]['lon'] for s in ids])
    iy = np.rint((54.995 - lat) / 0.01).astype(int); ix = np.rint((lon + 129.995) / 0.01).astype(int)
    ok = (iy >= 0) & (iy < 3500) & (ix >= 0) & (ix < 7000)
    by, bx = np.clip(iy, 0, 3499) // 4, np.clip(ix, 0, 6999) // 4
    lz, lf = PP.listing(PP.PRODUCTS['z'], day), PP.listing(PP.PRODUCTS['flag'], day)
    d0 = dt.datetime.strptime(day, '%Y%m%d')
    out = {k: np.full((24, len(ids)), np.nan, np.float32) for k in ('bz', 'bznear', 'bsh', 'bnear')}
    get = lambda k: np.asarray(pygrib.fromstring(gzip.decompress(PP.http(f'{PP.BASE}/{k}'))).values, np.float32)

    def one(h):
        want = d0 + dt.timedelta(hours=h, minutes=54)
        if not lz or not lf:
            return h, None
        kz = min(lz, key=lambda k: abs((PP.ktime(k) - want).total_seconds()))
        if abs((PP.ktime(kz) - want).total_seconds()) > 300:
            return h, None
        kf = min(lf, key=lambda k: abs((PP.ktime(k) - PP.ktime(kz)).total_seconds()))
        if abs((PP.ktime(kf) - PP.ktime(kz)).total_seconds()) > 150:
            return h, None
        z, f = get(kz), get(kf)
        if z.shape != (3500, 7000) or f.shape != (3500, 7000):
            return h, None
        bz, bsh, cov = block_fields(z, f)
        bz = np.where(cov, bz, np.nan); bsh = np.where(cov, bsh, np.nan)
        return h, {'bz': bz[by, bx], 'bznear': PP.window_max(np.nan_to_num(bz, nan=0), by, bx, 2),
                   'bsh': bsh[by, bx], 'bnear': PP.window_max(np.nan_to_num(bsh, nan=0), by, bx, 2)}

    with cf.ThreadPoolExecutor(4) as ex:
        for h, res in ex.map(one, range(24)):
            if res:
                for k, v in res.items():
                    out[k][h] = np.where(ok, v, np.nan)
    os.makedirs(f'{D}/block', exist_ok=True)
    np.savez_compressed(fn, ids=np.array(ids), **out)
    print('block', day, flush=True)


def report():
    import premise_report as PR, premise_p3 as P3
    X = PR.build()
    for k in ('bz', 'bznear', 'bsh', 'bnear'):
        X[k] = np.full(len(X['day']), np.nan, np.float32)
    for d in np.unique(X['day']):
        B = dict(np.load(f'{D}/block/{d}.npz')); pos = {s: i for i, s in enumerate(B['ids'])}
        rows = np.where(X['day'] == d)[0]; si = np.array([pos[s] for s in X['sid'][rows]]); hr = X['hour'][rows].astype(int)
        for k in ('bz', 'bznear', 'bsh', 'bnear'):
            X[k][rows] = B[k][hr, si]
    m = ~np.isnan(X['bz']) & ~np.isnan(X['zat'])
    X = {k: v[m] for k, v in X.items()}
    y = X['precip'].astype(bool); day = X['day']; west = X['lon'] < -105
    snow = y & (X['type'] == 'snow'); gs = ~(y & ~snow)
    rules = {
        'Page now: block >= 20 dBZ': X['bz'] >= 20,
        'Flag at the station cell (section 16)': X['flag'] > 0,
        'Flag share in the block > 0': X['bsh'] > 0,
        'Flag share in the block >= 0.25': X['bsh'] >= 0.25,
        'Flag share in the block >= 0.5': X['bsh'] >= 0.5,
        'Flag share in the block >= 0.75': X['bsh'] >= 0.75,
        'Flag share >= 0.5, or block >= 20 dBZ': (X['bsh'] >= 0.5) | (X['bz'] >= 20),
    }
    print(f'{len(y)} station-hours, {y.sum()} with precipitation reported, {len(np.unique(day))} dates\n')
    for nm_g, g in (('All', np.ones_like(y)), ('Snow reported or none', gs), ('West of 105 W', west), ('West, snow reported or none', west & gs)):
        print(f'{nm_g}:'); print('| Rule | CSI | POD | FAR | Bias |'); print('|---|---|---|---|---|')
        for nm, d in rules.items():
            s = P3.scores(day[g], y[g], d[g])
            print(f"| {nm} | {PR.fmt(s['csi'])} | {PR.fmt(s['pod'])} | {PR.fmt(s['far'])} | {s['bias']:.2f} |")
        print()


if __name__ == '__main__':
    if sys.argv[1] == 'fetch':
        for d in (sys.argv[2:] or PP.DATES):
            fetch(d)
    else:
        report()
