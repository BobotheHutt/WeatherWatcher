"""python today.py: the newest NBM run, today's chance and the new one at every station, the coming hours"""
import sys,os,re,json,datetime as d,numpy as np,pygrib
from concurrent.futures import ThreadPoolExecutor as P
sys.path.insert(0,'/home/user/WeatherWatcher/pipeline'); import corrlib as C, final as fin
S=json.load(open(os.environ.get('WW_STATIONS','../data/stations.json'))); la=np.array([s['lat'] for s in S]); lo=np.array([s['lon'] for s in S]); c=np.array(json.load(open('coef.json'))['full'])
now=d.datetime.now(d.timezone.utc).replace(tzinfo=None,minute=0,second=0,microsecond=0); run=now-d.timedelta(hours=2)
RX=dict(pop=r':APCP:surface:.* acc fcst:prob >0\.254:',qpf=r':APCP:surface:\S+ hour acc fcst:\s*$',sn=r':ASNOW:surface:\S+ hour acc fcst:\s*$',psn=r':ASNOW:surface:\S+ hour acc fcst:prob >0\.00254:',tmp=r':TMP:2 m above ground:\S+ hour fcst:\s*$',sky=r':TCDC:surface:\S+ hour fcst:\s*$',rh=r':RH:2 m above ground:\S+ hour fcst:\s*$',pts=r'PTYPE:surface:.*prob >=5 <7',ptr=r'PTYPE:surface:.*prob >=1 <2',pti=r'PTYPE:surface:.*prob >=8 <9',ptz=r'PTYPE:surface:.*prob >=3 <4')
def get(L):
    u=f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{L:03d}.co.grib2'; ix=C.http(u+'.idx').decode().splitlines(); o={}
    for k,r in RX.items():
        q=[i for i,l in enumerate(ix) if re.search(r,l) and (k not in('pop','qpf','sn','psn') or f':{L-1}-{L} hour acc' in l)][0]; o[k]=C.http(u,(int(ix[q].split(':')[1]),int(ix[q+1].split(':')[1])-1))
    return o
LS=range(3,13); sn=None; O=[];N=[];W=[]
with P(8) as p: M=list(p.map(get,LS))
for m in M:
    g={}
    for k,b in m.items():
        x=pygrib.fromstring(b)
        if sn is None: sn=C.nearest(*x.latlons(),la,lo)
        g[k]=np.ma.filled(np.ma.asarray(x.values,np.float32),np.nan).ravel()[sn]
    w=fin.share(g); o=g['pop']/100; O.append(o); W.append(w); N.append((1-w)*o+w*fin.sg(fin.design(g,'full'),c))
O,N,W=np.array(O)*100,np.array(N)*100,np.array(W); s=W>=.5; print('run',run,'hours',run+d.timedelta(hours=2),'to',run+d.timedelta(hours=12),'UTC')
print('snow hours at stations',s.sum(),'mean stated %.1f -> %.1f; 20%%+ in %.1f%% -> %.1f%% of them'%(O[s].mean(),N[s].mean(),100*(O[s]>=20).mean(),100*(N[s]>=20).mean()))
for i in ['MSP','DLH','GFK','MQT','BUF','ALB','BTV','ORD','GRB','DEN','ASE','BOI','GEG','RLD','PSC','SLC','CLE','FAR','ANW','BIS','SYR','PIT','GRR']:
    j=next((q for q,x in enumerate(S) if x['id']==i),None)
    if j is not None and (N[:,j]*(W[:,j]>=.5)).max()>=8: print(i,'today',' '.join('%2.0f'%v for v in O[:,j]),'| new',' '.join('%2.0f'%v for v in N[:,j]),'| snow share',' '.join('%.1f'%v for v in W[:,j]))
