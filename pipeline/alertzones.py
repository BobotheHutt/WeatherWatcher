#!/usr/bin/env python3
"""Vector tiles of the NWS zones that alerts are issued for, for the alert layer of the map.

Most NWS alerts carry no outline of their own: they list the zones they cover by UGC code (forecast zones such as
TXZ211, fire weather zones in the same form, and counties such as TXC113; tornado and severe thunderstorm watches use
counties). Only storm-based warnings (tornado, severe thunderstorm, flash flood and some flood products) carry their own
polygon. The page colors the zones named by the active alerts, so it needs these shapes.

Source: the NWS AWIPS shapefiles (https://www.weather.gov/gis/), updated a few times a year. The newest file of each kind
is found on its page. Marine zones are left out: the map does not show marine alerts.

Output, in OUT:
    zones/<tag>/<kind>/{z}/{x}/{y}.pbf    Mapbox vector tiles, gzip-compressed, zoom 0 to 8 (the map zooms the zoom-8 tiles
                                          further), one set per kind: z (forecast zones), f (fire weather zones), c (counties),
                                          with one layer named as the kind. Each feature has the property id, its UGC code.
                                          <tag> names the source files, so the tiles never change.
    zones.json                            {"base": "alerts/zones/<tag>/", "maxzoom": 8, "sources": [the NWS file names]}

Needs pyshp and tippecanoe (Ubuntu package).

Usage: alertzones.py OUT
"""
import argparse, io, json, os, re, shutil, subprocess, sys, tempfile, urllib.request, zipfile

import shapefile

GIS = 'https://www.weather.gov'
PAGES = {'z': '/gis/PublicZones', 'f': '/gis/FireZones', 'c': '/gis/Counties'}
FILE = {'z': r'z_(\d\d)(\w\w)(\d\d)\.zip', 'f': r'fz(\d\d)(\w\w)(\d\d)\.zip', 'c': r'c_(\d\d)(\w\w)(\d\d)\.zip'}
MON = {m: i for i, m in enumerate(['ja', 'fe', 'mr', 'ap', 'my', 'jn', 'jl', 'au', 'se', 'oc', 'nv', 'de'], 1)}
UA = {'User-Agent': 'weatherwatcher.net'}
MAXZOOM = 8
KINDS = ('z', 'f', 'c')


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()


def newest(kind):
    """the newest file of a kind listed on its NWS page: its address and name"""
    html = get(GIS + PAGES[kind]).decode('utf-8', 'replace')
    found = []
    for href in set(re.findall(r'href="([^"]+\.zip)"', html)):
        m = re.search(FILE[kind], href)
        if m and m.group(2).lower() in MON:
            found.append(((int(m.group(3)), MON[m.group(2).lower()], int(m.group(1))), href))
    if not found:
        sys.exit(f'no {kind} file on {GIS + PAGES[kind]}')
    href = max(found)[1]
    return (href if href.startswith('http') else GIS + href), os.path.basename(href)[:-4]


def ugc(kind, rec):
    if kind == 'c':
        return rec['STATE'] + 'C' + rec['FIPS'][2:]
    return rec['STATE'] + 'Z' + rec['ZONE']


def features(kind, url, tmp):
    zipfile.ZipFile(io.BytesIO(get(url))).extractall(tmp)
    shp = next(os.path.join(tmp, n) for n in os.listdir(tmp) if n.lower().endswith('.shp'))
    r = shapefile.Reader(shp)
    n = 0
    for sr in r.iterShapeRecords():
        if not sr.shape.points:
            continue
        n += 1
        yield {'type': 'Feature', 'properties': {'id': ugc(kind, sr.record.as_dict())}, 'geometry': sr.shape.__geo_interface__}
    print(f'{kind}: {n} shapes from {os.path.basename(url)}', file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out')
    a = ap.parse_args()
    tmp = tempfile.mkdtemp()
    try:
        names, paths = [], {}
        for kind in KINDS:
            url, name = newest(kind)
            names.append(name)
            paths[kind] = os.path.join(tmp, kind + '.geojsonl')
            with open(paths[kind], 'w') as f:
                for ft in features(kind, url, os.path.join(tmp, kind)):
                    f.write(json.dumps(ft, separators=(',', ':')) + '\n')
        tag = '-'.join(names)
        top = os.path.join(a.out, 'zones', tag)
        shutil.rmtree(top, ignore_errors=True)
        os.makedirs(top)
        for kind in KINDS:
            # one tile set per kind, so the page loads only the kinds the active alerts use. Zones that share a border are
            # simplified alike (no gaps or overlaps between neighbors), to 2 tile pixels (about 75 m at zoom 8); no zone is
            # dropped or thinned at any zoom
            subprocess.run(['tippecanoe', '-q', '-e', os.path.join(top, kind), '-Z0', f'-z{MAXZOOM}', '-S', '2', '--detect-shared-borders',
                            '--no-feature-limit', '--no-tile-size-limit', '--no-tiny-polygon-reduction', '-L', f'{kind}:{paths[kind]}'], check=True)
        with open(os.path.join(a.out, 'zones.json'), 'w') as f:
            json.dump({'base': f'alerts/zones/{tag}/', 'maxzoom': MAXZOOM, 'sources': names}, f)
        n = sum(len(fs) for _, _, fs in os.walk(top))
        size = sum(os.path.getsize(os.path.join(d, x)) for d, _, fs in os.walk(top) for x in fs)
        print(f'{n} tiles, {size / 1e6:.1f} MB, in {top}', file=sys.stderr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
