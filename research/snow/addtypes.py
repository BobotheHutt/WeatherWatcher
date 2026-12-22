"""python types.py DIR K N: adds the NBM's chance of each type (rain, ice pellets, freezing rain) and the 6-hour chance"""
import sys,glob,re,os,datetime as d,numpy as np,pygrib,json,time
from concurrent.futures import ThreadPoolExecutor as P
sys.path.insert(0,'/home/user/WeatherWatcher/pipeline'); import corrlib as C
S=json.load(open(os.environ.get('WW_STATIONS','../data/stations.json'))); la=np.array([s['lat'] for s in S]); lo=np.array([s['lon'] for s in S]); sn=None
RX={'ptr':r':PTYPE:surface:.*prob >=1 <2','pti':r':PTYPE:surface:.*prob >=8 <9','ptz':r':PTYPE:surface:.*prob >=3 <4'}
def msg(a):
    T0,r,L=a; run=T0+d.timedelta(hours=r); u=f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{L:03d}.co.grib2'; ix=C.http(u+'.idx').decode().splitlines(); o={}
    for k,x in RX.items():
        q=[i for i,l in enumerate(ix) if re.search(x,l)]
        if q: i=q[0]; o[k]=C.http(u,(int(ix[i].split(':')[1]),int(ix[i+1].split(':')[1])-1))
    return o
for f in sorted(glob.glob(sys.argv[1]+'/*.npz'))[int(sys.argv[2])::int(sys.argv[3])]:
    z=dict(np.load(f))
    if 'ptr_0_2' in z: continue
    T0=d.datetime.strptime(os.path.basename(f)[:8],'%Y%m%d'); J=[(T0,r,L) for r in(0,12) for L in(2,4,6,9,12,18,24,30)]
    with P(8) as p: M=list(p.map(msg,J))
    for (T,r,L),o in zip(J,M):
        for k in RX:
            v=np.full(len(S),np.nan,np.float32)
            if k in o:
                g=pygrib.fromstring(o[k])
                if sn is None: sn=C.nearest(*g.latlons(),la,lo)
                v=np.ma.filled(np.ma.asarray(g.values,np.float32),np.nan).ravel()[sn]
            z[f'{k}_{r}_{L}']=v
    np.savez_compressed(f,**z); print(f,flush=True)
