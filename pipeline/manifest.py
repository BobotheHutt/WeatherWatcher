"""The manifest (docs/SYSTEM.md 10.5, docs/REDESIGN.md step 1b): one file naming the version of every part of what the site shows, so
that one page view reads one version of each and never mixes two builds.

    python pipeline/manifest.py PART ENTRY.json [--prefix manifest/]

Each publishing job uploads its own files first and then calls this with its part's entry ({"issue": ISO time, ...: the paths the readers
need}). It reads manifest/latest.json, replaces only its own part, writes the result as manifest/v/<id>.json (never changed afterwards)
and then as manifest/latest.json with a conditional write (If-Match on the ETag it read; If-None-Match * when there was none). When
another job wrote latest.json in between, R2 refuses the write (412) and this reads again and retries, so two jobs finishing at once never
lose each other's entry. A part whose entry is not newer than the one named is left as it is (a late or repeated run never goes back).
A part that is late keeps its previous entry.

The manifest: {"id", "time" (when written), "parts": {PART: ENTRY}}. Readers: the Worker (/v1/manifest, and every part of /v1/forecast and
/v1/soon at the id the page names) and the page (the map's files). Old versions are deleted by the nowcast cleanup job after 6 hours.
Needs the AWS CLI (version 2.22 or later, for --if-match) and R2 in the environment as the workflows set it.
"""
import datetime as dt
import json
import os
import random
import subprocess
import sys
import tempfile
import time

BUCKET = 'ww-data'


def aws(*args, check=True):
    p = subprocess.run(['aws', 's3api', '--endpoint-url', os.environ['R2'], *args], capture_output=True, text=True)
    if check and p.returncode:
        raise RuntimeError(p.stderr.strip())
    return p


def read(key, path):
    """the object and its ETag, or (None, None) when there is none"""
    p = aws('get-object', '--bucket', BUCKET, '--key', key, path, check=False)
    if p.returncode:
        if 'NoSuchKey' in p.stderr or '404' in p.stderr:
            return None, None
        raise RuntimeError(p.stderr.strip())
    return json.load(open(path)), json.loads(p.stdout)['ETag']


def put(key, path, cache, cond=()):
    """True when written; False when the condition failed (another writer came first)"""
    p = aws('put-object', '--bucket', BUCKET, '--key', key, '--body', path, '--content-type', 'application/json',
            '--cache-control', cache, *cond, check=False)
    if p.returncode == 0:
        return True
    if 'PreconditionFailed' in p.stderr or '412' in p.stderr or 'ConditionalRequestConflict' in p.stderr or '409' in p.stderr:
        return False
    raise RuntimeError(p.stderr.strip())


def publish(part, entry, prefix='manifest/', tries=12):
    if 'issue' not in entry:
        raise ValueError('the entry needs an issue time')
    tmp = tempfile.mkdtemp()
    cur_path, new_path = os.path.join(tmp, 'cur.json'), os.path.join(tmp, 'new.json')
    for k in range(tries):
        cur, etag = read(prefix + 'latest.json', cur_path)
        parts = dict((cur or {}).get('parts', {}))
        old = parts.get(part)
        if old and old.get('issue', '') >= entry['issue'] and old != entry:
            print(f'manifest: {part} {old["issue"]} is not older than {entry["issue"]}; left as is')
            return cur['id']
        if old == entry:
            print(f'manifest: {part} {entry["issue"]} already named ({cur["id"]})')
            return cur['id']
        parts[part] = entry
        now = dt.datetime.now(dt.timezone.utc)
        mid = f'{now:%Y%m%d%H%M%S}{now.microsecond // 1000:03d}-{part}'
        json.dump({'id': mid, 'time': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'parts': parts}, open(new_path, 'w'), separators=(',', ':'))
        put(f'{prefix}v/{mid}.json', new_path, 'public, max-age=86400, immutable')
        if put(prefix + 'latest.json', new_path, 'no-cache', ('--if-match', etag) if etag else ('--if-none-match', '*')):
            print(f'manifest: {mid} names {part} {entry["issue"]}' + (f' (after {k} retries)' if k else ''))
            return mid
        time.sleep(0.2 + random.random() * (0.5 + k))                 # another job wrote first: read again
    raise RuntimeError(f'manifest: {part} not written after {tries} tries')


if __name__ == '__main__':
    a = sys.argv[1:]
    prefix = a[a.index('--prefix') + 1] if '--prefix' in a else 'manifest/'
    publish(a[0], json.load(open(a[1])), prefix)
