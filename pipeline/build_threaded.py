"""Build site/climate/threaded.json: the NWS threaded record stations ("<city> area") with a location for each.

ACIS lists threaded stations (network 9) in state queries but gives them no coordinates, so each takes the location of the
station its id is built from (the FAA or NWS identifier before "thr"). Run by hand when the list may have changed:
    python3 pipeline/build_threaded.py
"""
import json
import pathlib
import urllib.request

ACIS = 'https://data.rcc-acis.org/StnMeta'
STATES = ('AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA '
          'RI SC SD TN TX UT VT VA WA WV WI WY PR VI GU AS MP').split()


def meta(q):
    req = urllib.request.Request(ACIS, json.dumps(q).encode(), {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=60)).get('meta', [])


def main():
    thr = {}
    for st in STATES:
        for m in meta({'state': st, 'meta': 'name,sids'}):
            for sid in m['sids']:
                if sid.endswith(' 9'):
                    thr[sid.split()[0]] = m['name'].replace(' Area', '')
    out = []
    for sid, name in sorted(thr.items()):
        base = sid[:-3]
        ll = None
        for q in (base + ' 3', base + ' 7', base, base + ' 2'):
            try:
                m = meta({'sids': q, 'meta': 'll'})
            except Exception:
                continue
            if m and m[0].get('ll'):
                ll = m[0]['ll']
                break
        if ll:
            out.append([sid, name, round(ll[1], 3), round(ll[0], 3)])
        else:
            print('no location:', sid, name)
    path = pathlib.Path(__file__).resolve().parent.parent / 'site' / 'climate' / 'threaded.json'
    path.write_text(json.dumps(out, separators=(',', ':')))
    print(len(thr), 'threaded stations,', len(out), 'with a location')


if __name__ == '__main__':
    main()
