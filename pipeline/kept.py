#!/usr/bin/env python3
"""What a job that runs every 5 minutes has fetched from NOAA and needs again in its next run, which starts on a new machine: the past hour's radar scans and the fields of
the models' runs. Kept as one file a job in our own storage (kept/<job>.zip), which the workflow fetches before the run and saves after it.

    python pipeline/kept.py open JOB.zip FOLDER      before the run, which gets the folder as WW_KEPT; a file that is missing or damaged is an empty folder
    python pipeline/kept.py save FOLDER JOB.zip      after it: what was used or came in the last 20 minutes
    read(request, timeout)      in place of urlopen(request).read(): from the folder when it is there, else from where it comes from. Without WW_KEPT it is urlopen alone

Only what never changes once it is out is kept: whole MRMS files and whole GRIB messages, by their address and bytes; never a listing, an index (.idx) or a look at whether a file is there."""
import gzip, hashlib, os, re, sys, time, urllib.request, zipfile
AGE = 1200                                                    # seconds a piece nobody used is still kept


def whole(b):
    if len(b) < 200: return False
    if b[:2] != b'\x1f\x8b': return b[:4] == b'GRIB' and b[-4:] == b'7777'
    try: gzip.decompress(b); return True                      # its own sum and length are checked
    except Exception: return False


def name(q):
    """the piece's name, or None for what is not kept"""
    u, r = q.full_url, q.get_header('Range') or ''
    if not re.match(r'https://noaa-[a-z0-9-]+\.s3\.amazonaws\.com/[^?]+$', u) or u.endswith('.idx') or not (r or u.endswith('.grib2.gz')): return None
    return hashlib.sha256(f'{u} {r}'.encode()).hexdigest()[:40]


def read(q, timeout=60):
    d = os.environ.get('WW_KEPT'); n = d and name(q); f = n and os.path.join(d, n)
    if f:
        try:
            with open(f, 'rb') as h: b = h.read()
            if whole(b): os.utime(f); return b
        except OSError: pass
    b = urllib.request.urlopen(q, timeout=timeout).read()
    if f and whole(b):
        try:
            t = f'{f}.{os.getpid()}.{time.monotonic_ns()}.part'
            with open(t, 'wb') as h: h.write(b)
            os.replace(t, f)
        except OSError: pass                                  # no room: the run has it, the next fetches it
    return b


def unpack(z, d):
    os.makedirs(d, exist_ok=True); n = 0
    try:
        with zipfile.ZipFile(z) as Z:
            for i in Z.infolist():
                if not re.fullmatch(r'[0-9a-f]{40}', i.filename): continue
                try: b = Z.read(i)                            # its sum is checked
                except Exception as e: print('kept: a piece left out:', repr(e)[:80]); continue
                p = os.path.join(d, i.filename); open(p, 'wb').write(b); t = int(i.comment or 0); os.utime(p, (t, t)); n += 1
    except Exception as e: print('kept: not all of it read:', repr(e)[:120])
    print('kept: pieces from the run before', n)


def pack(d, z):
    now = time.time(); n = s = 0
    with zipfile.ZipFile(z + '.part', 'w', zipfile.ZIP_STORED) as Z:
        for f in sorted(os.listdir(d)):
            p = os.path.join(d, f); t = os.path.getmtime(p)
            if not re.fullmatch(r'[0-9a-f]{40}', f) or now - t > AGE: continue
            i = zipfile.ZipInfo(f); i.comment = str(int(t)).encode(); b = open(p, 'rb').read(); Z.writestr(i, b); n += 1; s += len(b)
    os.replace(z + '.part', z); print(f'kept: {n} pieces, {s / 1e6:.1f} MB, for the next run')


if __name__ == '__main__': {'open': unpack, 'save': pack}[sys.argv[1]](*sys.argv[2:4])
