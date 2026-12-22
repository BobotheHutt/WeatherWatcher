"""python dprep.py K N: whole days: one NBM run a date (00 or 12 UTC in turn), hours 1 to 48 and 6-hour blocks to 144, and the routine reports to 144 h -> days/{dev,held}/DATE.npz
Valid times stop before the next set's dates (8 + 6 = 14, 15 + 6 = 21), so development never sees a held-out date."""
import sys,os,re,io,csv,json,time,datetime as d,numpy as np,pygrib
from concurrent.futures import ThreadPoolExecutor as P
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','pipeline')); import corrlib as C
K,N=int(sys.argv[1]),int(sys.argv[2]); S=json.load(open(os.environ.get('WW_DATA','../data')+'/stations.json')); pos={s['id']:i for i,s in enumerate(S)}; la=np.array([s['lat'] for s in S]); lo=np.array([s['lon'] for s in S])
D=[(d.datetime(y,m,x)+d.timedelta(hours=12*((m+x//7)%2)),'held' if x==15 else 'dev') for x in(15,8,22) for y,m in [(2025,1),(2025,2),(2025,3),(2025,4),(2025,10),(2025,11),(2025,12),(2026,1),(2026,2),(2026,3),(2026,4),(2026,11),(2026,12)] if (y,m,x)<(2026,12,16)]
I=dict(tmp=r':TMP:2 m above ground:%d hour fcst:\s*$',td=r':DPT:2 m above ground:%d hour fcst:\s*$',sky=r':TCDC:surface:%d hour fcst:\s*$',ptz=r':PTYPE:surface:%d hour fcst:prob >=3 <4',ptr=r':PTYPE:surface:%d hour fcst:prob >=1 <2',pti=r':PTYPE:surface:%d hour fcst:prob >=8 <9',pts=r':PTYPE:surface:%d hour fcst:prob >=5 <7')
A=dict(pop=r':APCP:surface:%d-%d hour acc fcst:prob >0\.254:',qpf=r':APCP:surface:%d-%d hour acc fcst:\s*$',sn=r':ASNOW:surface:%d-%d hour acc fcst:\s*$',psn=r':ASNOW:surface:%d-%d hour acc fcst:prob >0\.00254:')
def idx(u,L):
    try: return C.http(u+'.idx',tries=2).decode().splitlines()
    except Exception:
        if 36<L<=48 and L%3: return []      # the runs of 2025 are 3-hourly after hour 36
        return C.http(u+'.idx').decode().splitlines()
def msg(a):
    run,L=a; u=f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{L:03d}.co.grib2'; ix=idx(u,L); w={k:r%L for k,r in I.items()}
    if L<=48: w.update({k+'1':r%(L-1,L) for k,r in A.items()})
    if L%6==0: w.update({k+'6':r%(L-6,L) for k,r in A.items() if k!='psn' or L<=72})
    if L%6==0 and L>=12: w['pop12']=A['pop']%(L-12,L)
    if L%3==0 and L%6: w={k:v for k,v in w.items() if L<=48 or k in I}
    o={}
    for k,r in w.items():
        q=[i for i,l in enumerate(ix) if re.search(r,l)]
        if q: i=q[0]; o[f'{k}_{L}']=C.http(u,(int(ix[i].split(':')[1]),int(ix[i+1].split(':')[1])-1))
    return o
PR=re.compile(r'SN|SG|RA|DZ|PL|GR|GS|UP|IC')
def truth(R):
    f=np.full((145,len(S)),-1,np.int8); amt=np.full((145,len(S)),np.nan,np.float32); sn=np.zeros((145,len(S)),np.int8)
    for a in range(0,144,24):
        s,e=R+d.timedelta(hours=a),R+d.timedelta(hours=a+24); q='&'.join(f'{n}{i}={getattr(t,n)}' for i,t in((1,s),(2,e)) for n in('year','month','day','hour','minute'))
        b=C.http('https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?data=wxcodes&data=p01i&data=metar&'+q+'&tz=Etc/UTC&format=onlycomma&latlon=no&elev=no&missing=M&trace=T&direct=no&report_type=3',timeout=240).decode()
        for r in csv.DictReader(io.StringIO(b)):
            i=pos.get(r['station'])
            if i is None or 'AO2' not in r['metar'] or 'PWINO' in r['metar']: continue
            t=(d.datetime.strptime(r['valid'],'%Y-%m-%d %H:%M')-R).total_seconds()/60; h=int(t//60)      # the report at :50 or later ends hour h
            if t%60>=50 and 0<=h<144: w=r['wxcodes']; f[h,i]=bool(PR.search(w)); sn[h,i]=bool(re.search('SN|SG',w)); p=r['p01i']; amt[h,i]=0 if p in('T','M','') else float(p)
    return dict(fall=f,amt=amt,snr=sn)
sn=None
for R,part in D[K::N]:
    out=f'days/{part}/{R:%Y%m%d%H}.npz'; os.makedirs(os.path.dirname(out),exist_ok=True)
    if os.path.exists(out): continue
    t0=time.time()
    try:
        X={}
        with P(8) as p, P(1) as q:
            tr=q.submit(truth,R)
            for o in p.map(msg,[(R,L) for L in list(range(1,49))+list(range(51,145,3))]):
                for k,b in o.items():
                    g=pygrib.fromstring(b)
                    if sn is None: sn=C.nearest(*g.latlons(),la,lo)
                    X[k]=np.ma.filled(np.ma.asarray(g.values,np.float32),np.nan).ravel()[sn]
            t1=time.time(); Y=tr.result()
        np.savez_compressed(out,**X,**Y); print(R,part,'planes',len(X),'reports',int((Y['fall']>=0).sum()),'falling',int((Y['fall']==1).sum()),round(t1-t0),round(time.time()-t0),'s',flush=True)
    except Exception as e: print('FAILED',R,repr(e)[:200],flush=True)
