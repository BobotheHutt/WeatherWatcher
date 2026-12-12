"""More inputs for the precipitation present (RESEARCH.md section 18), at the stations of premise_precip.py, for each hour H of its dates:
  radar's recent past   MRMS radar-only 15-minute precipitation ending at H:45 and at H:30 (mm), at the cell and the maximum within 2 cells
  satellite             GOES Clear Sky Mask cloud probability (mean over 3 x 3 pixels of about 2 km) and cloud-top phase (the most
                        common within 3 x 3: 0 clear, 1 liquid, 2 supercooled liquid, 3 mixed, 4 ice, 5 unknown), from the CONUS-sector scan
                        starting nearest H:51; GOES-West (GOES-18) west of 105 W, GOES-East (GOES-19) elsewhere
All of these exist live by H:54.
    python3 premise_extra.py [DATES]  ->  $WW_DATA/premise/extra/YYYYmmdd.npz
"""
import os, sys, io, re, gzip, datetime as dt, concurrent.futures as cf
import numpy as np, h5py, pygrib
import premise_precip as PP
import xml.etree.ElementTree as ET, urllib.parse

os.makedirs(PP.D + '/extra', exist_ok=True)
NS = {'s': 'http://s3.amazonaws.com/doc/2006-03-01/'}


def s3list(bucket, prefix):
    out, tok = [], None
    while True:
        u = f'https://{bucket}.s3.amazonaws.com/?list-type=2&prefix={prefix}&max-keys=1000' + (f'&continuation-token={urllib.parse.quote(tok)}' if tok else '')
        r = ET.fromstring(PP.http(u))
        out += [c.find('s:Key', NS).text for c in r.findall('s:Contents', NS)]
        t = r.find('s:NextContinuationToken', NS)
        if t is None:
            return out
        tok = t.text


def start_of(k):
    s = re.search(r'_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})', k).groups()
    return dt.datetime(int(s[0]), 1, 1) + dt.timedelta(days=int(s[1]) - 1, hours=int(s[2]), minutes=int(s[3]), seconds=int(s[4]))


def geo_index(lat, lon, f):
    import pyproj
    p = f['goes_imager_projection'].attrs
    h = float(p['perspective_point_height'][0])
    proj = pyproj.Proj(proj='geos', h=h, lon_0=float(p['longitude_of_projection_origin'][0]), sweep='x',
                       a=float(p['semi_major_axis'][0]), b=float(p['semi_minor_axis'][0]))
    xm, ym = proj(lon, lat)
    xs, xo = f['x'].attrs['scale_factor'][0], f['x'].attrs['add_offset'][0]
    ys, yo = f['y'].attrs['scale_factor'][0], f['y'].attrs['add_offset'][0]
    xm, ym = np.asarray(xm, float), np.asarray(ym, float)
    col = np.where(np.isfinite(xm), np.round((xm / h - xo) / xs), -99).astype(int)
    row = np.where(np.isfinite(ym), np.round((ym / h - yo) / ys), -99).astype(int)
    return row, col


def sample(a, row, col, how):
    H, W = a.shape
    vals = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            r, c = row + dy, col + dx
            ok = (r >= 0) & (r < H) & (c >= 0) & (c < W)
            v = np.full(len(row), np.nan, np.float32)
            v[ok] = a[r[ok], c[ok]]
            vals.append(v)
    V = np.array(vals)
    if how == 'mean':
        return np.nanmean(V, 0)
    out = np.full(len(row), np.nan, np.float32)               # most common class
    for i in range(V.shape[1]):
        x = V[:, i]; x = x[np.isfinite(x)]
        if len(x):
            u, n = np.unique(x, return_counts=True); out[i] = u[np.argmax(n)]
    return out


def goes_day(day, lat, lon):
    d0 = dt.datetime.strptime(day, '%Y%m%d')
    cp = np.full((24, len(lat)), np.nan, np.float32); ph = np.full((24, len(lat)), np.nan, np.float32)
    west = lon < -105
    for sat, bucket, sel in (('G18', 'noaa-goes18', west), ('G19', 'noaa-goes19', ~west)):
        idx = {}
        for prod in ('ABI-L2-ACMC', 'ABI-L2-ACTPC'):
            keys = []
            for h in range(24):
                keys += s3list(bucket, f'{prod}/{d0:%Y}/{d0.timetuple().tm_yday:03d}/{h:02d}/')
            idx[prod] = keys

        def one(h):
            want = d0 + dt.timedelta(hours=h, minutes=51)
            res = {}
            for prod, var in (('ABI-L2-ACMC', 'Cloud_Probabilities'), ('ABI-L2-ACTPC', 'Phase')):
                ks = idx[prod]
                if not ks:
                    continue
                k = min(ks, key=lambda k: abs((start_of(k) - want).total_seconds()))
                if abs((start_of(k) - want).total_seconds()) > 600:
                    continue
                try:
                    f = h5py.File(io.BytesIO(PP.http(f'https://{bucket}.s3.amazonaws.com/{k}')), 'r')
                except Exception:
                    continue
                v = f[var]; a = v[:].astype(np.float32)
                fill = v.attrs.get('_FillValue'); a[a == (fill[0] if fill is not None else -1)] = np.nan
                if 'scale_factor' in v.attrs:
                    a = a * v.attrs['scale_factor'][0] + v.attrs['add_offset'][0]
                r, c = geo_index(lat[sel], lon[sel], f)
                res[var] = sample(a, r, c, 'mean' if var == 'Cloud_Probabilities' else 'mode')
            return h, res
        with cf.ThreadPoolExecutor(4) as ex:
            for h, res in ex.map(one, range(24)):
                if 'Cloud_Probabilities' in res:
                    cp[h, sel] = res['Cloud_Probabilities']
                if 'Phase' in res:
                    ph[h, sel] = res['Phase']
    return cp, ph


def qpe_day(day, iy, ix):
    d0 = dt.datetime.strptime(day, '%Y%m%d')
    keys = PP.listing('RadarOnly_QPE_15M_00.00', day)
    by = {PP.ktime(k): k for k in keys}
    out = {k: np.full((24, len(iy)), np.nan, np.float32) for k in ('q45', 'q45max', 'q30', 'q30max')}

    def one(args):
        h, m = args
        k = by.get(d0 + dt.timedelta(hours=h, minutes=m))
        if not k:
            return h, m, None
        v = np.asarray(pygrib.fromstring(gzip.decompress(PP.http(f'{PP.BASE}/{k}'))).values, np.float32)
        q = np.where(v >= 0, v, np.nan)
        return h, m, (q[iy, ix], np.where(np.isnan(q[iy, ix]), np.nan, PP.window_max(np.nan_to_num(q, nan=0), iy, ix, 2)))
    with cf.ThreadPoolExecutor(4) as ex:
        for h, m, r in ex.map(one, [(h, m) for h in range(24) for m in (30, 45)]):
            if r:
                out[f'q{m}'][h], out[f'q{m}max'][h] = r
    return out


def main():
    ids, S, _ = PP.load_st()
    lat = np.array([S[s]['lat'] for s in ids]); lon = np.array([S[s]['lon'] for s in ids])
    iy = np.clip(np.rint((54.995 - lat) / 0.01).astype(int), 0, 3499); ix = np.clip(np.rint((lon + 129.995) / 0.01).astype(int), 0, 6999)
    for day in (sys.argv[1:] or PP.DATES):
        fn = f'{PP.D}/extra/{day}.npz'
        if os.path.exists(fn):
            continue
        try:
            q = qpe_day(day, iy, ix)
            cp, ph = goes_day(day, lat, lon)
        except Exception as e:
            print('FAIL', day, repr(e)[:200], flush=True); continue
        np.savez_compressed(fn, ids=np.array(ids), cprob=cp, phase=ph, **q)
        print('extra', day, flush=True)


if __name__ == '__main__':
    main()
