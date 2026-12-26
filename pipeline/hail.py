"""Where the map draws hail and the words say it (docs/RESEARCH.md section 71): NOAA's largest hail size expected (MRMS MESH, every 2 minutes), not its precipitation flag, which over cities was wrong far more often than right."""
import re, datetime as dt
ON = False             # until the owner has decided on this rule for every place: the lower 48 still goes by the flag (pipeline/nowcast.py), and two rules would contradict each other
SIZE = 25.0            # mm: from here on it is drawn
AROUND = 6.0           # km: the storm's rain around such a core counts with it (the page draws hail only where the rain is 40 dBZ or more)


def newest(http, base, area, times):
    """{time: the key of the MESH grid nearest it, up to 3 minutes off}"""
    K = {}
    for d in {t.date() for t in times} | {(t - dt.timedelta(minutes=3)).date() for t in times}: K.update({dt.datetime.strptime(k[-24:-9], '%Y%m%d-%H%M%S'): k for k in re.findall(r'<Key>([^<]+)</Key>', http(f'{base}?list-type=2&max-keys=1000&prefix={area}/MESH_00.50/{d:%Y%m%d}/').decode())})
    o = {}
    for t in times:
        u = min(K, key=lambda q: abs(q - t), default=None)
        if u is not None and abs(u - t) <= dt.timedelta(minutes=3): o[t] = K[u]
    return o
