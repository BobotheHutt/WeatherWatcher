#!/usr/bin/env python3
"""The frames of a radar run that the map's picture is made from (pipeline/radarmap.py), in one file, so that a run uploads a few files instead of about 75 (every upload counts toward the bucket's free ones).

    python pipeline/bundle.py LONG_DIR OUT_DIR/meta.json STAMP

writes LONG_DIR/radar/v3/STAMP/frames.tar (precip/, field/ and flow/ of the run without the national level, by their full names) and names it in meta.json as "bundle". precip/regional/o0.png is uploaded on its
own as well: the runs of the next hour read it."""
import json, os, sys, tarfile


def main(d, meta, stamp):
    base = f'radar/v3/{stamp}/'; names = []
    for sub in ('precip/regional', 'field/regional', 'flow'):
        p = os.path.join(d, base, sub)
        if os.path.isdir(p): names += [f'{base}{sub}/{f}' for f in sorted(os.listdir(p)) if f.endswith('.png')]
    m = json.load(open(meta)); need = [m['precip']['base'] + 'regional/o0.png'] + [m['long']['field']['base'] + f"regional/{x['name']}.png" for x in m['long']['field']['frames']]
    if set(need) - set(names): raise SystemExit(f'not in the run: {sorted(set(need) - set(names))[:3]}')
    dst = os.path.join(d, base, 'frames.tar')
    with tarfile.open(dst + '.part', 'w') as t:
        for n in names: t.add(os.path.join(d, n), arcname=n)
    os.replace(dst + '.part', dst); m['bundle'] = base + 'frames.tar'
    with open(meta + '.part', 'w') as f: json.dump(m, f, separators=(',', ':'))
    os.replace(meta + '.part', meta); print(f'bundle: {len(names)} frames, {os.path.getsize(dst) / 1e6:.1f} MB')


if __name__ == '__main__': main(*sys.argv[1:4])
