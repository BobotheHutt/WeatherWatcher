"""Cloud images for the map from the GOES-East (GOES-19) and GOES-West (GOES-18) satellites, every 5 minutes.

Each frame (the radar rectangle and a margin of MARGIN degrees around it) combines two NOAA products of the CONUS sector (PACUS for GOES-West), both on the 2 km ABI fixed grid:
  - the Clear Sky Mask (ABI-L2-ACMC), whose cloud probability sets where clouds are drawn and how opaque (it uses the visible,
    near-infrared and infrared bands, so snow on the ground is not taken for cloud by day, and it works the same at night);
  - the 10.3 um infrared band (ABI-L2-CMIPC, channel 13), whose brightness temperature sets the shade: cold, high cloud tops white,
    warm, low cloud gray.
GOES-West is used west of 110 W, GOES-East east of 104 W, with a linear blend between, and each satellite's edge of coverage is
feathered. The result is resampled to the map's Web Mercator rectangle (the MRMS bounds) at two sizes.

Output: one WebP image per frame and size, sat/v2/<YYYYmmddHHMM>-<n|m|r>.webp (the whole country, closer on phones, closer); the top half holds the cloud opacity, the bottom half
the shade (two gray images, so that lossy compression does not mix them). sat/v2/mo/<earlier>_<later>.bin holds how the clouds move from one frame of the list to the
next (pipeline/cloudmotion.py). main() adds the list of frames, each with its motion from the one before, to meta.json as meta['sat'].
"""
import os, io, json, re, time, argparse, datetime as dt, urllib.request, urllib.parse
import numpy as np, cv2, h5py
from pyproj import Transformer
import cloudmotion

R_EARTH = 6378137.0
LAT_TOP, LAT_BOT, LON_W, LON_E = 55.0, 20.0, -130.0, -60.0
SATS = {'G19': 'noaa-goes19', 'G18': 'noaa-goes18'}
MARGIN = 4.0                                   # degrees of longitude beyond the radar rectangle on each side (the same distance in
                                               # Mercator north and south), so that clouds moving in come from real images
SIZES = {'n': 975, 'm': 1462, 'r': 2925}                 # national view and closer (the second is about the satellite's 2 km): 37.5 px a degree
WEST_END, EAST_START = -110.0, -104.0          # GOES-West only west of WEST_END, GOES-East only east of EAST_START
KEEP_MIN = 180                                  # stored frames
LOOP_MIN = 60                                   # frames named in meta.json
MAX_NEW = 6                                     # frames made per run, newest first (the first runs fill the hour in steps)
H_SAT = 35786023.0


# NOAA's bucket listings fail now and then for longer than a few seconds and less than 5 minutes ("404 Not Found" for the whole
# bucket: 2026-12-21 11:15, 11:50 and 19:30Z, 2026-12-22 01:40Z); a listing waits up to about 2 minutes before the run gives up.
LIST_PAUSES = (5, 15, 30, 60)


def http(url, tries=3, pauses=None):
    pauses = list(pauses) if pauses else [1 + k for k in range(tries - 1)]
    for k in range(len(pauses) + 1):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'weatherwatcher'}), timeout=60).read()
        except Exception as e:
            if k == len(pauses):
                raise
            print(f'{url[:120]}: {e}; trying again in {pauses[k]} s', flush=True)
            time.sleep(pauses[k])


class ListingDown(Exception):
    """NOAA's bucket listing did not answer through every retry"""


def list_keys(bucket, prefix):
    out, token = [], None
    while True:
        u = f'https://{bucket}.s3.amazonaws.com/?list-type=2&prefix={prefix}' + (f'&continuation-token={urllib.parse.quote(token)}' if token else '')
        try:
            x = http(u, pauses=LIST_PAUSES).decode()
        except Exception as e:
            raise ListingDown(f'{bucket} {prefix}: {e}')
        out += re.findall(r'<Key>([^<]+)</Key>', x)
        m = re.search(r'<NextContinuationToken>([^<]+)<', x)
        if not m:
            return out
        token = m.group(1)


def start_of(key):
    s = re.search(r'_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})', key).groups()
    return dt.datetime(int(s[0]), 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(days=int(s[1]) - 1, hours=int(s[2]), minutes=int(s[3]), seconds=int(s[4]))


def scans(sat, product, now, minutes, part=''):
    """{start time: key} for the scans of the last `minutes` minutes"""
    bucket = SATS[sat]; hours = set()
    t = now - dt.timedelta(minutes=minutes + 10)
    while t <= now + dt.timedelta(hours=1):
        hours.add(t.strftime('%Y/%j/%H')); t += dt.timedelta(hours=1)
    keys = {}
    for h in sorted(hours):
        for k in list_keys(bucket, f'{product}/{h}/'):
            if part not in k:
                continue
            st = start_of(k)
            if dt.timedelta(0) <= now - st <= dt.timedelta(minutes=minutes):
                keys[st] = k
    return keys


def nearest(keys, t, tol=150):
    best = min(keys, key=lambda s: abs((s - t).total_seconds()), default=None)
    return keys[best] if best is not None and abs((best - t).total_seconds()) <= tol else None


def bounds():
    """west, east, south, north of the cloud images: the radar rectangle and MARGIN around it"""
    k = np.radians(MARGIN)
    y0 = np.log(np.tan(np.pi / 4 + np.radians(LAT_BOT) / 2)) - k; y1 = np.log(np.tan(np.pi / 4 + np.radians(LAT_TOP) / 2)) + k
    lat = lambda y: float(np.degrees(2 * np.arctan(np.exp(y)) - np.pi / 2))
    return LON_W - MARGIN, LON_E + MARGIN, lat(y0), lat(y1)


def target_grid(W):
    west, east, south, north = bounds()
    dx = R_EARTH * np.radians(east - west) / W
    y0 = R_EARTH * np.log(np.tan(np.pi / 4 + np.radians(south) / 2)); y1 = R_EARTH * np.log(np.tan(np.pi / 4 + np.radians(north) / 2))
    H = int(round((y1 - y0) / dx))
    X = R_EARTH * np.radians(west) + (np.arange(W) + 0.5) * dx
    Y = y1 - (np.arange(H) + 0.5) * (y1 - y0) / H
    return np.meshgrid(X, Y)


class Geo:
    """remap coordinates from the Mercator grid into one satellite's fixed grid"""
    def __init__(self, XX, YY):
        self.XX, self.YY, self.lon0, self.key = XX, YY, None, None

    def maps(self, f):
        xs, ys = f['x'].attrs, f['y'].attrs
        lon0 = float(f['goes_imager_projection'].attrs['longitude_of_projection_origin'][0])
        if lon0 != self.lon0:
            t = Transformer.from_crs('EPSG:3857', f'+proj=geos +h={H_SAT} +lon_0={lon0} +sweep=x +ellps=GRS80', always_xy=True)
            self.gx, self.gy = t.transform(self.XX, self.YY); self.lon0 = lon0; self.key = None
        k = (float(xs['add_offset'][0]), float(ys['add_offset'][0]), f['x'].shape[0], f['y'].shape[0])
        if k != self.key:
            col = (self.gx / H_SAT - xs['add_offset'][0]) / xs['scale_factor'][0]
            row = (self.gy / H_SAT - ys['add_offset'][0]) / ys['scale_factor'][0]
            self.col = np.where(np.isfinite(col), col, -9).astype(np.float32)
            self.row = np.where(np.isfinite(row), row, -9).astype(np.float32)
            self.key = k
        return self.col, self.row


DISK = {'ours': set(), 'keep': None, 'read': 0}


def disks(listing, keep):
    """the full disks come every 10 minutes and the runs every 5, each on a new machine: the run that fetches one puts it into the folder keep, which the
    workflow saves to sat/disk/ (kept an hour), and the next reads it there. listing: aws s3 ls of sat/disk/"""
    DISK['ours'] = set(re.findall(r'(\S+\.nc)$', open(listing).read(), re.M)) if listing and os.path.exists(listing) else set(); DISK['keep'] = keep


def opened(bucket, key, name):
    """(the file, the values of its field name as stored); a full disk from our own storage when it is there and whole, else from NOAA"""
    n = os.path.basename(key); full = re.search(r'L2-(ACMF|CMIPF)-', n)
    if full and n in DISK['ours']:
        try:
            f = h5py.File(io.BytesIO(http(f'https://data.weatherwatcher.net/sat/disk/{n}', tries=2)), 'r'); v = f[name][:]; DISK['read'] += 1; return f, v
        except Exception as e:
            print('satellite: our copy of', n, 'not used:', repr(e)[:120])
    b = http(f'https://{bucket}.s3.amazonaws.com/{key}'); f = h5py.File(io.BytesIO(b), 'r'); v = f[name][:]
    if full and DISK['keep']:
        os.makedirs(DISK['keep'], exist_ok=True); open(os.path.join(DISK['keep'], n), 'wb').write(b)
    return f, v


def read_pair(sat, acm_key, c13_key):
    bucket = SATS[sat]
    (a, pr), (c, bt) = opened(bucket, acm_key, 'Cloud_Probabilities'), opened(bucket, c13_key, 'CMI')
    p = a['Cloud_Probabilities']; pr = pr.astype(np.float32)
    pr = np.where(pr == p.attrs['_FillValue'][0], np.nan, pr * p.attrs['scale_factor'][0] + p.attrs['add_offset'][0])
    b = c['CMI']; bt = bt.astype(np.float32)
    bt = np.where(bt == b.attrs['_FillValue'][0], np.nan, bt * b.attrs['scale_factor'][0] + b.attrs['add_offset'][0])
    return a, pr.astype(np.float32), bt.astype(np.float32)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def frame(parts, lon, W, seen=None):
    """parts: {source: (prob, bt) on the Mercator grid}, sources 'G19', 'G18' (CONUS and PACUS sectors) and 'G19F' (full disk, used only
    where the two sectors do not reach). Returns the opacity and shade images (uint8); a list given as seen gets how well each place is seen (0 to 1)"""
    ramp = np.clip((lon - WEST_END) / (EAST_START - WEST_END), 0, 1).astype(np.float32)
    feather = max(3, W // 120) | 1
    v = {}
    for src, (p, t) in parts.items():
        ok = (np.isfinite(p) & np.isfinite(t)).astype(np.float32)
        v[src] = cv2.GaussianBlur(cv2.erode(ok, np.ones((feather, feather), np.uint8)), (feather * 2 + 1, feather * 2 + 1), 0)
    z = np.zeros_like(ramp)
    v19, v18 = v.get('G19', z), v.get('G18', z)
    # each sector's own share where both see the place, all of it where only one does
    w = {'G19': v19 * (ramp * v18 + (1 - v18)), 'G18': v18 * ((1 - ramp) * v19 + (1 - v19))}
    sec = 1 - (1 - v19) * (1 - v18)
    w['G19F'] = v.get('G19F', z) * (1 - sec)
    acc_p, acc_t, acc_w = z.copy(), z.copy(), z.copy()
    for src, (p, t) in parts.items():
        acc_p += w[src] * np.nan_to_num(p); acc_t += w[src] * np.nan_to_num(t, nan=300.0); acc_w += w[src]
    have = acc_w > 1e-3
    P = np.where(have, acc_p / np.maximum(acc_w, 1e-3), 0); T = np.where(have, acc_t / np.maximum(acc_w, 1e-3), 300)
    cov = 1 - (1 - sec) * (1 - v.get('G19F', z))
    if seen is not None: seen.append(cov)
    op = smooth(0.25, 0.9, P) * cov                                     # opacity: the cloud probability; fades out at the edge of coverage
    shade = smooth(300.0, 200.0, T)                                      # 0 at 300 K (warm, low), 1 at 200 K (cold, high)
    return np.rint(op * 255).astype(np.uint8), np.rint(shade * 255).astype(np.uint8)


def encode(op, sh, W, quality=80):
    H = int(round(op.shape[0] * W / op.shape[1]))
    if W != op.shape[1]:
        op = cv2.resize(op, (W, H), interpolation=cv2.INTER_AREA); sh = cv2.resize(sh, (W, H), interpolation=cv2.INTER_AREA)
    ok, b = cv2.imencode('.webp', np.vstack([op, sh]), [cv2.IMWRITE_WEBP_QUALITY, quality])
    return b.tobytes(), H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out', help='directory for sat/v2/*.webp (uploaded by the workflow)')
    ap.add_argument('--have', help='listing of sat/v2/ in the bucket (aws s3 ls)')
    ap.add_argument('--meta', help='meta.json to add the frame list to')
    ap.add_argument('--have-mo', help='listing of sat/v2/mo/ in the bucket (aws s3 ls)')
    ap.add_argument('--data', default='https://data.weatherwatcher.net', help='where stored frames are read from')
    ap.add_argument('--now', help='UTC time, for tests (YYYY-mm-ddTHH:MM)')
    ap.add_argument('--disk', help='listing of sat/disk/ in the bucket (aws s3 ls)'); ap.add_argument('--disk-keep', help='folder for the full disks fetched from NOAA')
    a = ap.parse_args(); disks(a.disk, a.disk_keep)
    now = dt.datetime.strptime(a.now, '%Y-%m-%dT%H:%M').replace(tzinfo=dt.timezone.utc) if a.now else dt.datetime.now(dt.timezone.utc)
    have = set(re.findall(r'(\d{12})-r\.webp', open(a.have).read())) if a.have and os.path.exists(a.have) else set()
    SRC = {'G19': ('G19', 'C'), 'G18': ('G18', 'C'), 'G19F': ('G19', 'F')}
    acm = {k: scans(sat, 'ABI-L2-ACM' + sec, now, LOOP_MIN + 15) for k, (sat, sec) in SRC.items()}
    c13 = {k: scans(sat, 'ABI-L2-CMIP' + sec, now, LOOP_MIN + 15, 'C13_') for k, (sat, sec) in SRC.items()}
    acm['G19F'] = {t: k for t, k in acm['G19F'].items() if nearest(c13['G19F'], t, 60)}       # a full disk counts once both its files are out
    W = SIZES['r']; XX, YY = target_grid(W); lon = np.degrees(XX / R_EARTH)
    geo, cache = {}, {}
    frames, made, imgs, seen = [], 0, {}, {}
    for t in sorted(acm['G19'], reverse=True):
        name = t.strftime('%Y%m%d%H%M')
        if now - t > dt.timedelta(minutes=LOOP_MIN + 5):
            continue
        if name in have:
            frames.append(name); continue
        if made >= MAX_NEW:
            continue
        parts = {}
        for k, (sat, sec) in SRC.items():
            if k == 'G19':
                ka, kc = acm[k].get(t), nearest(c13[k], t, 30)
            else:
                tol = 150 if sec == 'C' else 1320     # the full disk comes every 10 minutes, about 10 minutes late: the newest one out is up to 21 minutes before the image. At 15 every other image had none, and the clouds over Canada and the far Atlantic went on and off
                ka = nearest(acm[k], t, tol); kc = ka and nearest(c13[k], start_of(ka) if sec == 'F' else t, tol)
            if not ka or not kc:
                continue
            if (ka, kc) not in cache:
                try:
                    f, p, bt = read_pair(sat, ka, kc)
                except Exception as e:
                    print('satellite', k, name, 'skipped:', e); continue
                g = geo.setdefault(k, Geo(XX, YY)); col, row = g.maps(f)
                cache[(ka, kc)] = (cv2.remap(p, col, row, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan),
                                   cv2.remap(bt, col, row, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan))
            parts[k] = cache[(ka, kc)]
        if 'G19' not in parts:
            continue
        seen[name] = []; op, sh = frame(parts, lon, W, seen[name])
        os.makedirs(os.path.join(a.out, 'sat/v2'), exist_ok=True)
        for lv, w in SIZES.items():
            b, _ = encode(op, sh, w)
            open(os.path.join(a.out, f'sat/v2/{name}-{lv}.webp'), 'wb').write(b)
        frames.append(name); made += 1; imgs[name] = (op, sh)
        print('satellite', name, ' '.join(sorted(parts)))
    print('satellite frames made', made, 'listed', len(frames), 'full disk files from our own storage', DISK['read'])
    # the motion between every two frames of the list, and the phones' size of frames made before it was; one that fails is left out (the page then fades those two), and tried again in the next run
    frames.sort(); moves, t1 = {}, time.time(); listed = lambda f: open(f).read() if f and os.path.exists(f) else ''; havem, havemo = set(re.findall(r'(\d{12})-m\.webp', listed(a.have))), set(re.findall(r'\d{12}_\d{12}a?\.bin', listed(a.have_mo)))
    img = lambda n: imgs[n] if n in imgs else imgs.setdefault(n, stored(a, n)); put = lambda f, b: (os.makedirs(os.path.dirname(os.path.join(a.out, f)), exist_ok=True), open(os.path.join(a.out, f), 'wb').write(b))
    for k, n in enumerate(frames):
        try:
            if n in have and n not in havem: put(f'sat/v2/{n}-m.webp', encode(*img(n), SIZES['m'])[0])
            if k:
                f = f'{frames[k - 1]}_{n}.bin'
                if f not in havemo: put('sat/v2/mo/' + f, cloudmotion.pack(cloudmotion.motion(img(frames[k - 1]), img(n))))
                moves[n] = 'mo/' + f
        except Exception as e:
            print('satellite motion', n, 'left out:', repr(e)[:200])
        if k > 1: imgs.pop(frames[k - 2], None)
    on = None         # where the clouds of the newest image go in the next hours, for the map over water
    try:
        t = lambda n: dt.datetime.strptime(n, '%Y%m%d%H%M'); back = {n: (t(frames[-1]) - t(n)).total_seconds() / 60 for n in frames}; n = min((n for n in frames if 10 <= back[n] <= 30), key=lambda n: abs(back[n] - 20)); f = f'{n}_{frames[-1]}a.bin'
        if f not in havemo: put('sat/v2/mo/' + f, cloudmotion.pack(*cloudmotion.ahead(img(n), img(frames[-1]), back[n], seen[frames[-1]][0])))       # with the run that makes the image; without it there is none for this image
        g = cloudmotion.FAR; on = {'file': 'mo/' + f, 'from': frames[-1], 'hours': cloudmotion.HOURS, 'share': cloudmotion.SHARE, 'grid': list(cloudmotion.grid(g, round(g * XX.shape[0] / W))), 'scale': cloudmotion.SCALE, 'size': [g, round(g * XX.shape[0] / W)]}
    except Exception as e:
        print('satellite, the hours ahead left out:', repr(e)[:200])
    print(f'satellite motion for {len(moves)} of {max(len(frames) - 1, 0)} in {time.time() - t1:.0f} s')
    if a.meta and frames:
        m = json.load(open(a.meta))
        H = {lv: int(round(XX.shape[0] * w / W)) for lv, w in SIZES.items()}
        w_, e_, s_, n_ = bounds()
        m['sat'] = {'base': 'sat/v2/', 'bounds': {'west': w_, 'east': e_, 'south': s_, 'north': n_}, 'levels': {lv: {'width': w, 'height': H[lv]} for lv, w in SIZES.items()},
                    'motion': {'grid': list(cloudmotion.grid(W, H['r'])), 'scale': cloudmotion.SCALE}, **({'ahead': on} if on else {}),
                    'frames': [{'name': n, 'time': dt.datetime.strptime(n, '%Y%m%d%H%M').strftime('%Y-%m-%dT%H:%M:00Z'), **({'motion': moves[n]} if n in moves else {})} for n in frames]}
        json.dump(m, open(a.meta, 'w'), separators=(',', ':'))


def stored(a, name):
    im = cv2.imdecode(np.frombuffer(http(f'{a.data}/sat/v2/{name}-r.webp'), np.uint8), cv2.IMREAD_GRAYSCALE)
    h = im.shape[0] // 2
    return im[:h], im[h:]


if __name__ == '__main__':
    try:
        main()
    except ListingDown as e:
        # NOAA's listing down for longer than the retries (about 2 minutes; 2026-12-22 04:31Z): nothing is written, so the workflow uploads
        # nothing and leaves the manifest's satellite entry, and the page keeps the previous images; the next run (5 minutes) tries again
        print(f'::warning::the GOES listing did not answer ({e}); the cloud images are not updated in this run')
