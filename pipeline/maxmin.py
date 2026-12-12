"""Observed daily maximum and minimum temperature at the stations, from the METAR 6-hour groups (as in research/hilo.py, RESEARCH.md 13c).

For a UTC date X:
    mx   12 to 00 UTC: the larger of the 6-hour maxima (remark group 1snTTT) reported at 18 UTC on X and at 00 UTC on X+1
    mn   00 to 12 UTC: the smaller of the 6-hour minima (group 2snTTT) reported at 06 and 12 UTC on X
Both reports are required; a report from 15 minutes before to 14 minutes after the hour counts for that hour. Stations without the groups
(most AWOS) are missing. Reports come from the Iowa Environmental Mesonet's METAR archive, one request per state, one after another.

    fetch(X, stations) -> (mx, mn), deg F arrays in the order of stations (config/stations.json)
"""
import io, re, csv, datetime as dt
import numpy as np
import corrlib as C

IEM = 'https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py'
G1 = re.compile(r'(?<=\s)1([01])(\d{3})(?=\s|$)')
G2 = re.compile(r'(?<=\s)2([01])(\d{3})(?=\s|$)')


def c2f(s, ttt):
    return (int(ttt) / 10.0 * (-1 if s == '1' else 1)) * 1.8 + 32


def fetch(X, stations):
    X = dt.datetime(X.year, X.month, X.day)
    idx = {s['id']: i for i, s in enumerate(stations)}
    g = {h: np.full(len(stations), np.nan, np.float32) for h in ('mx18', 'mx00', 'mn06', 'mn12')}
    a, b = X + dt.timedelta(hours=5), X + dt.timedelta(hours=25)
    for st in sorted({s['state'] for s in stations}):
        q = '&'.join(f'station={s["id"]}' for s in stations if s['state'] == st)
        txt = C.http(f'{IEM}?{q}&data=metar&year1={a.year}&month1={a.month}&day1={a.day}&hour1={a.hour}&minute1=0'
                     f'&year2={b.year}&month2={b.month}&day2={b.day}&hour2={b.hour}&minute2=0'
                     f'&tz=Etc/UTC&format=onlycomma&report_type=3&missing=empty', tries=4, timeout=300).decode()
        for r in csv.DictReader(io.StringIO(txt)):
            if r.get('station') not in idx or ' RMK ' not in (r.get('metar') or ''):
                continue
            t = dt.datetime.strptime(r['valid'], '%Y-%m-%d %H:%M')
            if 15 <= t.minute < 45:
                continue
            syn = (t + dt.timedelta(minutes=15)).replace(minute=0)
            rmk = ' ' + r['metar'].split(' RMK ', 1)[1]
            i = idx[r['station']]
            key = {X + dt.timedelta(hours=18): ('mx18', G1), X + dt.timedelta(hours=24): ('mx00', G1),
                   X + dt.timedelta(hours=6): ('mn06', G2), X + dt.timedelta(hours=12): ('mn12', G2)}.get(syn)
            if key:
                m = key[1].search(rmk)
                if m:
                    g[key[0]][i] = c2f(*m.groups())
    mx = np.fmax(g['mx18'], g['mx00']); mx[np.isnan(g['mx18']) | np.isnan(g['mx00'])] = np.nan
    mn = np.fmin(g['mn06'], g['mn12']); mn[np.isnan(g['mn06']) | np.isnan(g['mn12'])] = np.nan
    mx[(mx < -60) | (mx > 130)] = np.nan; mn[(mn < -60) | (mn > 130)] = np.nan
    return mx, mn
