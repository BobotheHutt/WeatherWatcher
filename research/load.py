import pandas as pd, numpy as np, glob, json, os
S = os.environ.get('WW_DATA', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))
def load_all():
    meta = json.load(open(f'{S}/stations.json'))
    out = {}
    for st in meta:
        fs = sorted(glob.glob(f'{S}/asos/{st}_*.csv'))
        dfs = []
        for f in fs:
            if os.path.getsize(f) < 300: continue
            d = pd.read_csv(f, na_values=['M',''], low_memory=False)
            dfs.append(d)
        if not dfs: continue
        d = pd.concat(dfs)
        d['t'] = pd.to_datetime(d['valid(UTC)'], utc=True)
        d = d.drop_duplicates('t').set_index('t').sort_index()
        d['p'] = pd.to_numeric(d['pres1'], errors='coerce') * 33.8639
        d['w'] = pd.to_numeric(d['sknt'], errors='coerce')
        d['g'] = pd.to_numeric(d['gust_sknt'], errors='coerce')
        d['dir'] = pd.to_numeric(d['drct'], errors='coerce')
        out[st] = d[['p','w','g','dir']]
    return meta, out
if __name__ == '__main__':
    meta, data = load_all()
    for st, d in sorted(data.items()):
        n = len(d); ok = d['p'].notna().mean(); gok = d['g'].notna().mean()
        print(f"{st:4s} rows={n:7d} p_ok={ok:5.2f} gust_ok={gok:5.2f} lat={meta[st]['lat']:.2f} lon={meta[st]['lon']:.2f} {meta[st]['name'][:22]}")
