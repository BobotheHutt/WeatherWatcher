#!/usr/bin/env python3
"""The clouds of Alaska and Hawaii for the map's Clouds layer, as pipeline/satellite.py makes them for the lower 48 and Puerto Rico: the images of the past hour, how the clouds move from one to the next, and where they go in the hours ahead.

    python pipeline/satarea.py OUT --have LISTING --entry ENTRY.json [--now YYYY-mm-ddTHH:MM]      LISTING: aws s3 ls --recursive of sat/v2/area/
GOES-West alone: Hawaii from its Pacific sector (every 5 minutes; west of Kauai, where that ends, from the full disk), Alaska from its full disk (every 10, about 10 minutes later), which it sees at a slant: a pixel is about 5 km there. A job of its own, so it never holds up the lower 48's.
OUT/sat/v2/area/<area>/<YYYYmmddHHMM>-<n|r>.webp and mo/*.bin as satellite.py's. ENTRY.json: the manifest's part "satarea": {"issue", "areas": {area: an entry like the manifest's "sat"}}"""
import argparse, datetime as dt, functools, json, os, re, time
import cv2, numpy as np
import cloudmotion, satellite as S

# west, east, south, north; the widths of the two sizes; the sector. Alaska's, past the date line to the last of the Aleutians, overlaps the lower 48's images, which do not see their northwest corner: the page parts them at 50 N
AREAS = {'alaska': dict(box=(-195., -120., 48., 73.5), sizes={'n': 720, 'r': 1440}, sector='F'), 'hawaii': dict(box=(-168., -146., 15.6, 28.5), sizes={'n': 528, 'r': 1056}, sector='C')}
my = lambda a: np.log(np.tan(np.pi / 4 + np.radians(a) / 2))


def target(box, W):
    """the rectangle's pixel centers in Mercator meters"""
    w, e, s, n = box; H = int(round(W * (my(n) - my(s)) / np.radians(e - w))); H -= H % 2
    return np.meshgrid(S.R_EARTH * (np.radians(w) + (np.arange(W) + .5) * np.radians(e - w) / W), S.R_EARTH * (my(n) - (np.arange(H) + .5) * (my(n) - my(s)) / H))


def on(geo, f, *Q): col, row = geo.maps(f); return tuple(cv2.remap(q, col, row, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan) for q in Q)


@functools.lru_cache(2)
def pair(ka, kc): return S.read_pair('G18', ka, kc)        # the full disk serves both


def make(area, a, now, have):
    A = AREAS[area]; W = A['sizes']['r']; XX, YY = target(A['box'], W); lon = np.full(XX.shape, -180., np.float32); sec = A['sector']; base = f'sat/v2/area/{area}/'; put = lambda f, b: (os.makedirs(os.path.dirname(os.path.join(a.out, base, f)), exist_ok=True), open(os.path.join(a.out, base, f), 'wb').write(b))
    acm, c13 = S.scans('G18', 'ABI-L2-ACM' + sec, now, S.LOOP_MIN + 25), S.scans('G18', 'ABI-L2-CMIP' + sec, now, S.LOOP_MIN + 25, 'C13_'); geo = {q: S.Geo(XX, YY) for q in 'CF'}; imgs, seen, names, made = {}, {}, [], 0; full = [S.scans('G18', x, now, S.LOOP_MIN + 40, y) for x, y in (('ABI-L2-ACMF', ''), ('ABI-L2-CMIPF', 'C13_'))] if sec == 'C' else None
    T = [t for t in sorted(acm, reverse=True) if S.nearest(c13, t, 60)]; T = [t for t in T if T[0] - t <= dt.timedelta(minutes=S.LOOP_MIN + 2)]
    for t in T:
        n = t.strftime('%Y%m%d%H%M')
        if f'{area}/{n}-r.webp' in have: names.append(n); continue
        if made >= S.MAX_NEW: continue
        try:
            seen[n] = []; parts = {'G18': on(geo[sec], *pair(acm[t], S.nearest(c13, t, 60)))}
            if full:                                          # where the sector ends (west of Kauai), the full disk of the nearest time
                k = [S.nearest(x, t, 1500) for x in full]
                if all(k): parts['G19F'] = on(geo['F'], *pair(*k))
            op, sh = S.frame(parts, lon, W, seen[n])
        except Exception as e: print('satellite', area, n, 'skipped:', repr(e)[:160]); continue
        for lv, w in A['sizes'].items(): put(f'{n}-{lv}.webp', S.encode(op, sh, w)[0])
        imgs[n] = (op, sh); names.append(n); made += 1; print('satellite', area, n, 'seen', round(float(np.mean(seen[n][0])), 2))
    names.sort()
    if not names: return None
    def img(n):
        if n not in imgs: im = cv2.imdecode(np.frombuffer(S.http(f'{a.data}/{base}{n}-r.webp'), np.uint8), cv2.IMREAD_GRAYSCALE); h = im.shape[0] // 2; imgs[n] = im[:h], im[h:]
        return imgs[n]
    moves = {}
    for p, n in zip(names, names[1:]):
        try:
            f = f'mo/{p}_{n}.bin'
            if f'{area}/{f}' not in have: put(f, cloudmotion.pack(cloudmotion.motion(img(p), img(n))))
            moves[n] = f
        except Exception as e: print('satellite motion', area, n, 'left out:', repr(e)[:160])
    H = XX.shape[0]; w, e, s, n_ = A['box']; iso = lambda n: dt.datetime.strptime(n, '%Y%m%d%H%M').strftime('%Y-%m-%dT%H:%M:00Z')
    return {'base': base, 'bounds': {'west': w, 'east': e, 'south': s, 'north': n_}, 'levels': {lv: {'width': x, 'height': int(round(H * x / W))} for lv, x in A['sizes'].items()}, 'motion': {'grid': list(cloudmotion.grid(W, H)), 'scale': cloudmotion.SCALE},
            'frames': [{'name': n, 'time': iso(n), **({'motion': moves[n]} if n in moves else {})} for n in names]}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--have'); ap.add_argument('--entry', required=True); ap.add_argument('--data', default='https://data.weatherwatcher.net'); ap.add_argument('--now'); ap.add_argument('--disk'); ap.add_argument('--disk-keep'); a = ap.parse_args(); t0 = time.time(); S.disks(a.disk, a.disk_keep)
    now = (dt.datetime.strptime(a.now, '%Y-%m-%dT%H:%M') if a.now else dt.datetime.now(dt.timezone.utc)).replace(tzinfo=dt.timezone.utc); have = set(re.findall(r'sat/v2/area/(\S+)', open(a.have).read())) if a.have and os.path.exists(a.have) else set(); o = {}
    for k in AREAS:
        try: x = make(k, a, now, have)
        except Exception as e: x = None; print(f'::warning::the clouds of {k} are not made in this run: {type(e).__name__}: {str(e)[:160]}')
        if x: o[k] = x
        print(k, len(x['frames']) if x else 0, 'images,', f'{time.time() - t0:.0f} s')
    print('full disk files from our own storage', S.DISK['read'])
    if o: json.dump({'issue': max(x['frames'][-1]['time'] for x in o.values()), 'areas': o}, open(a.entry, 'w'), separators=(',', ':'))


if __name__ == '__main__': main()
