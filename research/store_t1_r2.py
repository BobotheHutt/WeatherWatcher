#!/usr/bin/env python3
"""T1 (RESEARCH.md section 31): what each existing part of the store writes, read from the R2 bucket ww-data.

Through the Cloudflare R2 REST API: set CF_ACCOUNT to the account id, and CF_TOKEN to an R2 read token (not needed in a session whose
environment injects the account's API credentials). Reports for
each prefix the objects and bytes kept now; for the newest radar run the files by kind; and for the parts read by place (corr, corr/days,
type, pop, radar soon.bin) the tile size, number of tiles, file size and the median and 95th percentile of one tile. With --save DIR it also
writes the median tile of each part (for research/store_t1_worker.mjs). Prints JSON.
"""
import json, os, sys, struct, statistics, collections, urllib.request
ACC = os.environ['CF_ACCOUNT']                 # the Cloudflare account that owns the bucket
A = f'https://api.cloudflare.com/client/v4/accounts/{ACC}/r2/buckets/ww-data/objects'
H = {'Authorization': 'Bearer ' + os.environ.get('CF_TOKEN', 'x')}
SAVE = sys.argv[sys.argv.index('--save') + 1] if '--save' in sys.argv else None


def get(k):
    return urllib.request.urlopen(urllib.request.Request(f'{A}/{k}', headers=H)).read()


def ls(prefix):
    out, cur = [], None
    while True:
        j = json.load(urllib.request.urlopen(urllib.request.Request(f'{A}?prefix={prefix}&per_page=1000' + (f'&cursor={cur}' if cur else ''), headers=H)))
        out += j['result']; ri = j.get('result_info') or {}; cur = ri.get('cursor')
        if not ri.get('is_truncated'):
            return out


def stats(sizes):
    s = sorted(x for x in sizes if x > 0)
    return {'nonempty': len(s), 'median_kb': round(statistics.median(s) / 1e3, 1), 'p95_kb': round(s[int(.95 * len(s))] / 1e3, 1)}


res = {'kept': {}, 'radar_run': {}, 'tiles': {}}
for p in ['radar/v2/scan/', 'radar/v2/fcst/', 'radar/v3/', 'sat/v2/', 'snow/', 'corr/', 'type/', 'pop/', 'record/', 'archive/']:
    o = ls(p); res['kept'][p] = {'objects': len(o), 'mb': round(sum(x['size'] for x in o) / 1e6, 1)}
o = ls('radar/v3/'); runs = sorted({x['key'].split('/')[2] for x in o}); run = runs[-2]
c = collections.defaultdict(lambda: [0, 0])
for x in o:
    if x['key'].split('/')[2] == run:
        k = '/'.join(x['key'].split('/')[3:-1]) or '.'; c[f"{k} .{x['key'].rsplit('.', 1)[-1]}"][0] += 1; c[f"{k} .{x['key'].rsplit('.', 1)[-1]}"][1] += x['size']
res['radar_run'] = {'run': run, **{k: {'files': v[0], 'mb': round(v[1] / 1e6, 2)} for k, v in sorted(c.items())}}
for p in ['corr', 'corr/days', 'type', 'pop']:
    L = json.loads(get(p + '/latest.json')); m = json.loads(get(L['path'] + '/meta.json')); off = m['offsets']
    sz = [b - a for a, b in zip(off, off[1:])]
    res['tiles'][p] = {'version': L['path'], 'tile': m['tile'], 'tiles': len(sz), 'file_mb': round(off[-1] / 1e6, 1), **stats(sz)}
    if SAVE:
        b = get(L['path'] + '/grid.bin'); k = sorted(range(len(sz)), key=lambda i: sz[i])[len(sz) // 2]
        open(os.path.join(SAVE, p.replace('/', '_') + '.bin'), 'wb').write(b[off[k]:off[k + 1]])
L = json.loads(get('radar/soon/latest.json')); f = 'radar/v3/' + L['issue'][:19].replace('-', '').replace(':', '').replace('T', '') + '/soon.bin'
b = get(f); nt = L['tiles_x'] * L['tiles_y']; off = struct.unpack(f'<{nt + 1}I', b[:4 * (nt + 1)]); sz = [y - x for x, y in zip(off, off[1:])]
res['tiles']['soon'] = {'version': f, 'tile': L['tile'], 'tiles': nt, 'frames': len(L['frames']), 'file_mb': round(len(b) / 1e6, 1), **stats(sz)}
if SAVE:
    k = sorted(range(nt), key=lambda i: sz[i])[nt // 2]; open(os.path.join(SAVE, 'soon.bin'), 'wb').write(b[off[k]:off[k + 1]])
print(json.dumps(res, indent=1))
