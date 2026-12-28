"""python pipeline/metars_test.py: the airport reports' file as it comes when it is right and when it is not (metars.py), without the network"""
import gzip, os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import metars as M
HEAD = 'raw_text,station_id,observation_time,latitude'
file = lambda n, head=HEAD, pre='': gzip.compress((pre + head + '\n' + ''.join(f'x,K{i:04d},2026-12-27T03:45:00Z,40\n' for i in range(n))).encode())
GOOD, FEW, EMPTY, PAGE = file(5000), file(900), gzip.compress(b''), b'<html>Service unavailable</html>'


def run(copies, slow=0.):                                     # copies: what each try gets, the last again and again; slow: seconds a try takes -> (text or None, tries, seconds)
    now, k = [0.], [0]
    def ask(timeout):
        c = copies[min(k[0], len(copies) - 1)]; k[0] += 1; now[0] += min(slow, timeout)
        if slow > timeout: raise TimeoutError('timed out')
        if isinstance(c, Exception): raise c
        return c, '200'
    try: t = M.text(ask, lambda: now[0], lambda s: now.__setitem__(0, now[0] + s), other=None)
    except M.Bad: t = None
    return t, k[0], now[0]


rows = lambda t: None if t is None else len(t.splitlines()) - 1
for name, copies, slow, want, tries in (('right at once', [GOOD], 0, 5000, 1), ('older form, with lines before the names', [file(5000, pre='No errors\n\n')], 0, 5000, 1), ('empty, then right', [EMPTY, GOOD], 0, 5000, 2), ('no bytes, then right', [b'', GOOD], 0, 5000, 2),
        ('a page of words, then right', [PAGE, GOOD], 0, 5000, 2), ('cut in half, then right', [GOOD[:len(GOOD) // 2], GOOD], 0, 5000, 2), ('no answer, then right', [OSError('reset'), GOOD], 0, 5000, 2), ('other names, then right', [file(5000, head='raw_text,id'), GOOD], 0, 5000, 2),
        ('few, then right', [FEW, GOOD], 0, 5000, 2), ('few every time: they are used', [FEW], 0, 900, None), ('few, then empty for good: the few are used', [FEW, EMPTY], 0, 900, None), ('names and no airport', [file(0)], 0, None, None), ('empty for good', [EMPTY], 0, None, None), ('never an answer', [GOOD], 99, None, None)):
    t, k, s = run(copies, slow); assert rows(t) == want and (tries is None or k == tries) and s <= 21, (name, rows(t), k, s); assert t is None or t.startswith(HEAD); print(f'-- {name}: {rows(t)} reports, {k} tries, {s:.0f} s')
print('metars tests pass')

# the second source: reports as sent, against what the usual file says of them
import datetime as dt_, metars as M_
N_ = dt_.datetime(2026, 12, 28, 4, 5)
for line, want in (('KNBC 280356Z AUTO 32011G20KT 10SM OVC006 07/06 A2999 RMK AO2 SLP155 T00670056', ('KNBC', '2026-12-28T03:56:00.000Z', '6.7', '5.6', '11', '')), ('SPECI PAIM 280355Z AUTO 00000KT 7SM -SN BLSN OVC044 M18/M19 A2913 RMK AO2 SNB0246 P0000', ('PAIM', '2026-12-28T03:55:00.000Z', '-18', '-19', '0', '-SN BLSN')),
                   ('KEBA 280355Z AUTO 28004KT 10SM BKN005 03/ A3000 RMK AO2 T0033////', ('KEBA', '2026-12-28T03:55:00.000Z', '3.3', '', '4', '')), ('KXYZ 272359Z 05010MPS 2SM +TSRA VCSH BR SCT010 M01/M02 A3000', ('KXYZ', '2026-12-27T23:59:00.000Z', '-1', '-2', '19', '+TSRA VCSH BR'))):
    r = M_.parse(line, N_); got = tuple(r[k] for k in ('station_id', 'observation_time', 'temp_c', 'dewpoint_c', 'wind_speed_kt', 'wx_string')); assert got == want, (got, want)
assert M_.parse('2026/12/28 03:45', N_) is None and M_.parse('NIL', N_) is None and M_.parse('KABC 319999Z 00000KT', N_) is None
said = []; t = M_.text(ask=lambda s: (b'', 'empty'), clock=iter(range(0, 1000, 5)).__next__, sleep=lambda s: None, other=lambda: (said.append(1), ('raw_text,station_id,observation_time\nx', 3200))[1]); assert said and t.startswith('raw_text')      # the usual one empty: the other is used
def gone(): raise OSError('down')
try: M_.text(ask=lambda s: (b'', 'empty'), clock=iter(range(0, 1000, 5)).__next__, sleep=lambda s: None, other=gone); raise SystemExit('should have said Bad')
except M_.Bad: pass
print('second source: pass')

