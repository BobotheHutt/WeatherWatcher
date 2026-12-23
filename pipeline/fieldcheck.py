#!/usr/bin/env python3
"""The gate of the map after 2 hours: how solid the finished field (pipeline/field.py) is drawn at every station against the chance the
place shows for that hour, on every run.

    python pipeline/fieldcheck.py OUT_DIR LONG_DIR RADARREF.json

RADARREF.json is pipeline/radarref.py's output (each place's cell and hour chances, already checked against the Worker by radarcheck.mjs).
The field is read from the published images. The two are separate fits (a moment against an hour, RESEARCH 49 and 51), so single places
may differ; the run fails when the places as a whole do, by limits set well outside the 58 past runs of RESEARCH 51:

    follow   the correlation of how solid and the chance (past runs 0.61 to 0.96; at least MIN_CORR)
    missing  places with a chance of 60% or more where nothing is drawn (past runs at most 1%; at most MAX_MISSING)
    extra    places drawn half solid or more with a chance under 10% (past runs at most 6%; at most MAX_EXTRA)

Places drawn as snow are judged apart, by the same limits (34 past winter runs: correlation 0.49 to 0.94, missing at most 6%, extra at most 13%;
RESEARCH 53). Not when the run's hourly file had no chances of falling snow ("snow" false): the map and the hours then differ in snow as before.

A failed field is taken out of OUT_DIR/meta.json, so the page draws the run as it did before the field (site/app.js prepMeta) and the radar
is not held up; the result goes to GITHUB_OUTPUT (field=ok, bad or none) and the workflow's last job fails, so the run shows as failed.
"""
import os, sys, json, datetime as dt
import numpy as np
from PIL import Image

MIN_CORR, MAX_MISSING, MAX_EXTRA = 0.4, 0.10, 0.30
MIN_N = 50              # fewer places and times than this: that measure is not judged (a nearly dry country)


def judge(s, c, snow, judged=False):
    """how solid (0 to 1) and the hour's chance (percent) at the same places and times -> (reasons it fails, the measures). judged: the snow counts too"""
    s, c, snow = np.asarray(s, float), np.asarray(c, float), np.asarray(snow, bool)
    bad, m = limits(s[~snow], c[~snow]); bs, ms = limits(s[snow], c[snow])
    return bad + ([f'snow: {x}' for x in bs] if judged else []), {**m, **{f'snow_{k}': v for k, v in ms.items()}}


def limits(s, c):
    hi, dr = c >= 60, s >= 0.5
    m = {'n': int(s.size), 'likely': int(hi.sum()), 'drawn': int(dr.sum()), 'follow': None, 'missing': None, 'extra': None}
    bad = []
    if (hi | dr).sum() >= MIN_N:
        m['follow'] = round(float(np.corrcoef(s, c)[0, 1]), 3) if s.std() > 0 and c.std() > 0 else 0.0
        if m['follow'] < MIN_CORR: bad.append(f"the map does not follow the hours (correlation {m['follow']})")
    if hi.sum() >= MIN_N:
        m['missing'] = round(float((s[hi] < 0.1).mean()), 3)
        if m['missing'] > MAX_MISSING: bad.append(f"nothing drawn at {100 * m['missing']:.0f}% of the places with a chance of 60% or more")
    if dr.sum() >= MIN_N:
        m['extra'] = round(float((c[dr] < 10).mean()), 3)
        if m['extra'] > MAX_EXTRA: bad.append(f"{100 * m['extra']:.0f}% of the places drawn have a chance under 10%")
    return bad, m


def read(meta, ref, long_dir):
    """the field's images at the places, with the chance of the hour each belongs to"""
    F = meta['long']['field']; t0 = dt.datetime.strptime(meta['issued'][:19], '%Y-%m-%dT%H:%M:%S')
    a1 = 60 - (t0 - t0.replace(minute=0, second=0)).total_seconds() / 60                     # minutes to the next whole hour (H+1)
    P = ref['places']; cy, cx = np.array([p['cy'] for p in P]), np.array([p['cx'] for p in P]); S, H, W = [], [], []
    for f in F['frames']:
        a = np.asarray(Image.open(os.path.join(long_dir, F['base'], 'regional', f['name'] + '.png')))
        for x in (os.path.join(F['base'], 'national'), os.path.join(meta['long']['base'], 'flow')):
            if not os.path.exists(os.path.join(long_dir, x, f['name'] + '.png')): raise FileNotFoundError(f"{x}/{f['name']}.png")
        k = int((f['minutes'] - a1) // 60)
        for p, v in zip(P, a[cy, cx]):
            c = p['hours'][k] if 0 <= k < len(p['hours']) else None
            if c is not None and v[0] > 0: S.append(v[2] / 255); H.append(c); W.append(50 <= v[1] < 128)
    return S, H, W


def main(out_dir, long_dir, ref):
    p = os.path.join(out_dir, 'meta.json'); meta = json.load(open(p)); res = 'none'
    if (meta.get('long') or {}).get('field'):
        try:
            R = json.load(open(ref)); assert R['issue'][:19] == meta['issued'][:19], 'the reference is of another run'
            bad, m = judge(*read(meta, R, long_dir), judged=bool(meta['long']['field'].get('snow')))
        except Exception as e:
            bad, m = [f'not readable: {type(e).__name__}: {e}'], {}
        res = 'bad' if bad else 'ok'
        print('map after 2 hours against the hours:', m)
        if bad:
            print('::error::map after 2 hours: ' + '; '.join(bad) + '. Drawn as before the field in this run')
            del meta['long']['field']; json.dump(meta, open(p + '.t', 'w'), separators=(',', ':')); os.replace(p + '.t', p)
        elif not m['n']:
            print('::warning::map after 2 hours: no hour chances to compare with')
    else:
        print('::warning::map after 2 hours: this run has no field')
    if os.environ.get('GITHUB_OUTPUT'):
        open(os.environ['GITHUB_OUTPUT'], 'a').write(f'field={res}\n')


if __name__ == '__main__':
    main(*sys.argv[1:4])
