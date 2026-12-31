"""python pipeline/shelf_test.py: what a job reads first and what it falls back on (shelf.First), without the network"""
import os, stat, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shelf as S
msg = lambda c, n: b'GRIB' + b'\0' * 4 + (n + 20).to_bytes(8, 'big') + c * n + b'7777'
A, B, X = msg(b'a', 50), msg(b'b', 70), msg(b'x', 30); U = S.NBM + 'blend.20261229/18/core/blend.t18z.core.f024.co.grib2'; O = S.DATA + 'gather/nbm/' + U[len(S.NBM):]; F = S.NDFD + 'wmo/temp/2026/12/29/YEUZ98_KWBN_202612292047'; G = S.DATA + 'gather/ndfd/' + F[len(S.NDFD):]
line = lambda k, at, v: f'{k}:{at}:d=2026122918:{v}:2 m above ground:24 hour fcst:\n'
noaa = {U: X + A + B, U + '.idx': (line(1, 0, 'APTMP') + line(2, len(X), 'TMP') + line(3, len(X) + len(A), 'DPT')).encode(), F: b'****head\n' + A}; ours = {O: B + A, O + '.idx': (line(1, 0, 'DPT') + line(2, len(B), 'TMP')).encode(), G: b'****head\n' + A}; T = (len(B), len(B) + len(A) - 1)


def job(files, dead=()):
    log = []
    def real(u, rng=None, **k):
        log.append(u)
        if any(u.startswith(d) for d in dead): raise RuntimeError('timed out')
        if u not in files: raise RuntimeError(f'{u}: HTTP Error 404: Not Found')
        b = files[u]; return b if not rng else b[rng[0]:] if rng[1] == '' else b[rng[0]:rng[1] + 1]
    return S.First(real), log


both = {**noaa, **ours}
f, log = job(both); assert f(U + '.idx') == ours[O + '.idx'] and f(U, T) == A and f(U, (0, len(B) - 1)) == B and f(F) == ours[G]; assert f.n == {'saved': 3, 'noaa': 0} and not any(u.startswith(S.NBM) for u in log)
f, log = job(noaa); assert f(U + '.idx') == noaa[U + '.idx'] and f(U, (len(X), len(X) + len(A) - 1)) == A and f(F) == noaa[F] and f.n == {'saved': 0, 'noaa': 2}                                # not there: NOAA's own index and places
f, _ = job({**both, O: both[O][:-10]}); f(U + '.idx'); assert f(U, T) == A and f.n['noaa'] == 1                                                                                          # cut: found by its name in NOAA's file, not at our place in it
f, _ = job({**both, O + '.idx': b'<html>'}); assert f(U + '.idx') == noaa[U + '.idx'] and f(U, (len(X), len(X) + len(A) - 1)) == A
f, _ = job({**both, G: both[G][:-5]}); assert f(F) == noaa[F]
f, log = job(both, [S.DATA]); [f(F) for _ in range(6)]; assert sum(u.startswith(S.DATA) for u in log) == 3                                                                               # our storage is not waited for again and again
f, log = job({k: v for k, v in both.items()}, [S.NBM, S.NDFD]); assert f(U + '.idx') and f(U, T) == A and f(F)
f, log = job(both); assert f(U + '.idx', (0, 0)) == b'1' and f(F, (0, 19)) == ours[G][:20] and not any(u.startswith((S.NBM, S.NDFD)) for u in log)                                          # a look whether it is there, and the first piece of an NWS file (store.py): ours
f, _ = job(noaa); assert f(U + '.idx', (0, 0)) == b'1' and f(F, (0, 19)) == noaa[F][:20]
with tempfile.TemporaryDirectory() as d:                      # the listing, by the command line
    a = os.path.join(d, 'aws'); open(a, 'w').write('#!/bin/sh\necho "$3" > "$0.asked"\necho "2026-12-29 20:50:01   21000000 YEUZ98_KWBN_202612292047"\n'); os.chmod(a, os.stat(a).st_mode | stat.S_IEXEC); os.environ.update(PATH=d + ':' + os.environ['PATH'], R2='x')
    q = S.NDFD + '?list-type=2&prefix=wmo/temp/2026/12/29/&max-keys=1000'; assert b'<Key>wmo/temp/2026/12/29/YEUZ98_KWBN_202612292047</Key>' in f(q) and f.nolist; assert open(a + '.asked').read().strip() == 's3://ww-data/gather/ndfd/wmo/temp/2026/12/29/'
print('shelf tests pass')


def region():
    """the Alaska map's reader (region.message): ours, and NOAA for a field we do not save"""
    try: import region as R
    except ImportError as e: print('region.py not tried:', e); return
    q = {**noaa, U: X + A + B}; f, log = job({**q, **ours}); assert R.message(f, U, ':TMP:') == A and f.n == {'saved': 1, 'noaa': 0}
    assert R.message(f, U, ':APTMP:') == X and f.n['noaa'] == 1 and 'ours has no' in f.why[-1]
    try: R.message(f, U, ':NONE:'); raise SystemExit('a field nobody has was found')
    except RuntimeError as e: assert 'no :NONE:' in str(e)


region(); print('region.message: as it should be')
