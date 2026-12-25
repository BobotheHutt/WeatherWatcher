"""Make a page for each place in places.json (pipeline/build_places.py), from the site's page shell.

Each page is the shell with its own title, description and address, the place in the header, the place's climate card
(normals and all-time records) written into the page in US units, and the place itself for the script (window.WW_PLACE),
so the address can be shared and found by search engines. Also writes weather/index.json (every place page, for search)
and, for the main site, sitemap.xml. Stamps the shell's asset links (?v=dev) with a hash of the assets, so a new page never
runs with an old cached script.

Run by .github/workflows/pages.yml before the upload:
    python3 pipeline/make_pages.py places.json site
"""
import datetime as dt
import hashlib
import html
import json
import pathlib
import re
import sys

SITE = 'https://weatherwatcher.net'
STATE_NAMES = dict(x.split(':') for x in (
    'AL:Alabama;AK:Alaska;AZ:Arizona;AR:Arkansas;CA:California;CO:Colorado;CT:Connecticut;DE:Delaware;DC:District of Columbia;'
    'FL:Florida;GA:Georgia;HI:Hawaii;ID:Idaho;IL:Illinois;IN:Indiana;IA:Iowa;KS:Kansas;KY:Kentucky;LA:Louisiana;ME:Maine;'
    'MD:Maryland;MA:Massachusetts;MI:Michigan;MN:Minnesota;MS:Mississippi;MO:Missouri;MT:Montana;NE:Nebraska;NV:Nevada;'
    'NH:New Hampshire;NJ:New Jersey;NM:New Mexico;NY:New York;NC:North Carolina;ND:North Dakota;OH:Ohio;OK:Oklahoma;OR:Oregon;'
    'PA:Pennsylvania;RI:Rhode Island;SC:South Carolina;SD:South Dakota;TN:Tennessee;TX:Texas;UT:Utah;VT:Vermont;VA:Virginia;'
    'WA:Washington;WV:West Virginia;WI:Wisconsin;WY:Wyoming').split(';'))
MON = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()


def when(iso):
    d = dt.date.fromisoformat(iso)
    return f'{MON[d.month - 1]} {d.day}, {d.year}'


def deg(f):
    return f'{round(f)}&deg;'


def climate_html(p, c):
    """The climate card in US units; the script redraws it in the visitor's units (renderPlaceClimate in app.js)."""
    e = html.escape
    h = f'<h2>{e(p["name"])} climate</h2>'
    n = c.get('normals')
    if n:
        yr = [sum(m[0] for m in n) / 12, sum(m[1] for m in n) / 12, sum(m[2] or 0 for m in n), sum(m[3] or 0 for m in n)]
        def row(lab, i, f):
            return f'<tr><th scope="row">{lab}</th>' + ''.join(f'<td>{f(m[i])}</td>' for m in n) + f'<td>{f(yr[i])}</td></tr>'
        t = lambda x: '' if x is None else str(round(x))
        pv = lambda x: '' if x is None else f'{x:.2f}'
        sv = lambda x: '' if x is None else f'{x:.1f}'
        h += ('<div class="ptw"><table class="ptab"><thead><tr><th></th>' + ''.join(f'<th scope="col">{m}</th>' for m in MON)
              + '<th scope="col">Year</th></tr></thead><tbody>' + row('Average high (&deg;F)', 0, t) + row('Average low (&deg;F)', 1, t)
              + row('Precipitation (in)', 2, pv) + (row('Snowfall (in)', 3, sv) if yr[3] >= 0.1 else '') + '</tbody></table></div>')
    r = c.get('rec', {})
    tiles = []
    tile = lambda lab, v, sub: f'<div><small>{lab}</small><b>{v}</b><span>{sub}</span></div>'
    if 'hi' in r: tiles.append(tile('Highest temperature', deg(r['hi'][0]), when(r['hi'][1])))
    if 'lo' in r: tiles.append(tile('Lowest temperature', deg(r['lo'][0]), when(r['lo'][1])))
    if 'wet' in r: tiles.append(tile('Most precipitation in a day', f'{r["wet"][0]:.2f} in', when(r['wet'][1])))
    if 'snow' in r: tiles.append(tile('Most snow in a day', f'{r["snow"][0]:.1f} in', when(r['snow'][1])))
    if 'depth' in r: tiles.append(tile('Deepest snow on the ground', f'{r["depth"][0]:.1f} in', when(r['depth'][1])))
    if 'warmYr' in r: tiles.append(tile('Warmest year', r['warmYr'][1], f'average {deg(r["warmYr"][0])}'))
    if 'coldYr' in r: tiles.append(tile('Coldest year', r['coldYr'][1], f'average {deg(r["coldYr"][0])}'))
    if 'wetYr' in r: tiles.append(tile('Wettest year', r['wetYr'][1], f'{r["wetYr"][0]:.2f} in'))
    if 'dryYr' in r: tiles.append(tile('Driest year', r['dryYr'][1], f'{r["dryYr"][0]:.2f} in'))
    if tiles:
        h += '<h3>Records</h3><div class="cgrid">' + ''.join(tiles) + '</div>'
    since = f', records since {c["since"]}' if c.get('since') else ''
    h += f'<p class="note">{e(c["station"])}: normals for 1991 to 2020{since}, from NOAA\'s Applied Climate Information System.</p>'
    return h


def sub1(s, pat, rep):
    out, k = re.subn(pat, lambda m: rep, s, count=1)
    assert k == 1, pat
    return out


def page(shell, base, p, c, noindex):
    e = lambda x: html.escape(x, quote=True)
    place = f'{p["name"]}, {p["st"]}'
    url = f'{SITE}{base}weather/{p["slug"]}/' if not noindex else f'{SITE}/weather/{p["slug"]}/'
    title = f'{place} weather: forecast, radar and climate records - WeatherWatcher'
    desc = f'Forecast, live radar and climate records for {p["name"]}, {STATE_NAMES[p["st"]]}.'
    r = (c or {}).get('rec', {})
    if 'hi' in r and 'lo' in r:
        desc += (f' Record high {round(r["hi"][0])}°F ({when(r["hi"][1])}), record low {round(r["lo"][0])}°F'
                 f' ({when(r["lo"][1])}){", records since " + str(c["since"]) if c.get("since") else ""}.')
    s = shell
    s = sub1(s, r'<title>[^<]*</title>', f'<title>{e(title)}</title>')
    s = sub1(s, r'<meta name="description" content="[^"]*">', f'<meta name="description" content="{e(desc)}">')
    s = sub1(s, r'<link rel="canonical" href="[^"]*">', f'<link rel="canonical" href="{url}">')
    s = sub1(s, r'<meta property="og:url" content="[^"]*">', f'<meta property="og:url" content="{url}">')
    s = sub1(s, r'<meta property="og:title" content="[^"]*">', f'<meta property="og:title" content="{e(title)}">')
    s = sub1(s, r'<meta property="og:description" content="[^"]*">', f'<meta property="og:description" content="{e(desc)}">')
    s = sub1(s, r'<script type="application/ld\+json">.*?</script>', '')
    s = sub1(s, r'<script id="toPlace">.*?</script>\n', '')
    s = sub1(s, r'<span id="place">[^<]*</span>', f'<span id="place">{e(place)}</span>')
    s = sub1(s, r'<body>\n', f'<body>\n<h1 class="sr">{e(place)} weather</h1>\n')
    if c:
        s = sub1(s, r'<section id="pclim" class="card" aria-label="Climate"></section>',
                 f'<section id="pclim" class="card" aria-label="Climate">{climate_html(p, c)}</section>')
    data = {k: p[k] for k in ('slug', 'name', 'st', 'lat', 'lon')}
    if c:
        data['clim'] = c
    js = json.dumps(data, separators=(',', ':')).replace('</', '<\\/')
    m = re.search(r'<script src="[^"]*app\.js[^"]*"></script>', s)
    assert m
    s = s[:m.start()] + f'<script>window.WW_PLACE={js}</script>\n' + s[m.start():]
    return s


def stamp(d):
    """Replace ?v=dev in the shell with a hash of the script and stylesheet."""
    h = hashlib.sha256(b''.join((d / f).read_bytes() for f in ('app.js', 'app.css', 'radar-field.js', 'clouds.js') if (d / f).exists())).hexdigest()[:10]
    f = d / 'index.html'
    f.write_text(f.read_text().replace('?v=dev', f'?v={h}'))


def trial(d):
    """radar-test/: the main page itself with two past radar runs and a switch between the motion as it is live and as proposed (site/radar-test.js), for the owner to judge; not linked and not for search engines.
    Made from the shell, so the two cannot drift apart. To be taken out once the owner has decided"""
    s = (d / 'index.html').read_text()
    s = sub1(s, r'<script id="toPlace">.*?</script>\n', '')
    s = sub1(s, r'<link rel="canonical"', '<meta name="robots" content="noindex, nofollow">\n<link rel="canonical"')
    s = sub1(s, r'<script src="/radar-field\.js', '<script src="/radar-test.js?v=1"></script>\n<script src="/radar-field.js')
    (d / 'radar-test').mkdir(exist_ok=True)
    (d / 'radar-test' / 'index.html').write_text(s)


def main():
    data = json.loads(pathlib.Path(sys.argv[1]).read_text())
    site = pathlib.Path(sys.argv[2])
    sta = data['stations']
    targets = [(site, '/', False)]
    for d, base, noindex in targets:
        stamp(d); trial(d)
        shell = (d / 'index.html').read_text()
        out = d / 'weather'
        index = []
        for p in data['places']:
            s = sta.get(p.get('stn'))
            c = None
            if s:
                c = {'station': s['name'], 'since': s.get('since'), 'normals': s.get('normals'), 'rec': s.get('rec', {})}
            f = out / p['slug'] / 'index.html'
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(page(shell, base, p, c, noindex))
            index.append([p['slug'], p['lat'], p['lon'], f'{p["name"]}, {p["st"]}'])
        (out / 'index.json').write_text(json.dumps(index, separators=(',', ':')))
        print(d, len(index), 'pages')
        if not noindex:
            # every place has a page, but the sitemap lists only the largest place for each climate station, so each listed
            # page has a climate card no other listed page has (near-identical pages are treated as duplicates by search engines)
            seen, listed = set(), []
            for p in sorted(data['places'], key=lambda x: -x['pop']):
                if p.get('stn') in sta and p['stn'] not in seen:
                    seen.add(p['stn']); listed.append(p['slug'])
            urls = [f'{SITE}/', f'{SITE}/about/'] + [f'{SITE}/weather/{x}/' for x in sorted(listed)]
            (site / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                              + ''.join(f'  <url><loc>{u}</loc></url>\n' for u in urls) + '</urlset>\n')


if __name__ == '__main__':
    main()
