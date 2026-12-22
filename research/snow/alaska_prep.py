"""python prep.py K N DAYS OUT: NBM values and station reports per date, winters 2025 and 2026"""
import sys,os,re,io,csv,datetime as d,numpy as np,pygrib,json,time
from concurrent.futures import ThreadPoolExecutor as P
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','pipeline')); import corrlib as C
K,N=int(sys.argv[1]),int(sys.argv[2]); days=[int(x) for x in sys.argv[3].split(',')]; O=sys.argv[4]; os.makedirs(O,exist_ok=True)
S=[dict(id=x['properties']['sid'],lat=x['geometry']['coordinates'][1],lon=x['geometry']['coordinates'][0]) for x in json.load(open('ak.json'))['features']]; pos={s['id']:i for i,s in enumerate(S)}; la=np.array([s['lat'] for s in S]); lo=np.array([s['lon'] for s in S])
D=[d.datetime(y,m,x) for y,m in [(2025,1),(2025,2),(2025,3),(2025,4),(2025,10),(2025,11),(2025,12),(2026,1),(2026,2),(2026,3),(2026,4),(2026,11),(2026,12)] for x in days if (y,m,x)<(2026,12,20)]
LE=(4,9,18,30); RX=dict(ptr=r':PTYPE:surface:.*prob >=1 <2',pti=r':PTYPE:surface:.*prob >=8 <9',ptz=r':PTYPE:surface:.*prob >=3 <4',pop=r':APCP:surface:.* acc fcst:prob >0\.254:',qpf=r':APCP:surface:\S+ hour acc fcst:\s*$',sn=r':ASNOW:surface:\S+ hour acc fcst:\s*$',psn=r':ASNOW:surface:\S+ hour acc fcst:prob >0\.00254:',tmp=r':TMP:2 m above ground:\S+ hour fcst:\s*$',sky=r':TCDC:surface:\S+ hour fcst:\s*$',pts=r':PTYPE:surface:.*prob >=5 <7',rh=r':RH:2 m above ground:\S+ hour fcst:\s*$')
def msg(run,L):
    u=f'{C.NBM}/blend.{run:%Y%m%d}/{run:%H}/core/blend.t{run:%H}z.core.f{L:03d}.ak.grib2'; ix=C.http(u+'.idx').decode().splitlines(); o={}
    for k,r in RX.items():
        q=[i for i,l in enumerate(ix) if re.search(r,l) and (k not in('pop','qpf','sn','psn') or f':{L-1}-{L} hour acc' in l)]
        if q: i=q[0]; o[k]=C.http(u,(int(ix[i].split(':')[1]),int(ix[i+1].split(':')[1])-1))
    return o
def reps(a,b):
    q='&'.join(f'{n}{i}={getattr(t,n)}' for i,t in((1,a),(2,b)) for n in('year','month','day','hour','minute'))
    return C.http('https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?data=wxcodes&data=p01i&data=metar&'+q+'&tz=Etc/UTC&format=onlycomma&latlon=no&elev=no&missing=M&trace=T&direct=no&report_type=3&report_type=4'+''.join('&station='+s['id'] for s in S),timeout=240).decode()
SN=re.compile(r'SN|SG'); EV=re.compile(r'(?:SN|SG)((?:[BE]\d\d(?:\d\d)?)+)')
PR=re.compile(r'SN|SG|RA|DZ|PL|GR|GS|UP|IC'); EP=re.compile(r'(?:SN|SG|RA|DZ|PL|GR|GS|UP|IC)((?:[BE]\d\d(?:\d\d)?)+)')
def truth(T0):
    n=44; hours=np.zeros((n,len(S)),np.int8); any_=np.zeros((n,len(S)),np.int8); mom=np.full((n,len(S)),-1,np.int8); amt=np.full((n,len(S)),np.nan,np.float32); mins=np.zeros((n,len(S)),np.float32); pany=np.zeros((n,len(S)),np.int8); pmom=np.full((n,len(S)),-1,np.int8)
    R=[]
    for a in (0,22):
        for r in csv.DictReader(io.StringIO(reps(T0+d.timedelta(hours=a),T0+d.timedelta(hours=a+22)))):
            i=pos.get(r['station'])
            if i is None or 'AO2' not in r['metar'] or 'PWINO' in r['metar']: continue
            R.append((i,(d.datetime.strptime(r['valid'],'%Y-%m-%d %H:%M')-T0).total_seconds()/60,r['wxcodes'],r['p01i'],r['metar']))
    R.sort(key=lambda x:(x[0],x[1])); last={}
    for i,t,w,p,m in R:
        h=int(t//60)
        if not 0<=h<n: continue
        hours[h,i]+=1; s=w!='M' and bool(SN.search(w)) 
        if s: any_[h,i]=1
        ps=w!='M' and bool(PR.search(w))
        if ps: pany[h,i]=1
        rm=m.split('RMK',1)[1] if 'RMK' in m else ''
        for e in EV.findall(rm):
            for x in re.findall(r'[BE](\d{2,4})',e):
                mm=int(x[-2:]); hh=h if mm<=t%60 else h-1
                if 0<=hh<n: any_[hh,i]=1
        for e in EP.findall(rm):
            for x in re.findall(r'[BE](\d{2,4})',e):
                mm=int(x[-2:]); hh=h if mm<=t%60 else h-1
                if 0<=hh<n: pany[hh,i]=1
        if i in last and last[i][1] and t-last[i][0]<=70:      # snow at the report before: falling from it until this one, or until its end
            a=last[i][0]; mins[h,i]+=min(t,60*(h+1))-max(a,60*h); 
            if int(a//60)==h-1: mins[h-1,i]+=60*h-a
        last[i]=(t,s)
        if t%60>=50: mom[h,i]=s; pmom[h,i]=ps; amt[h,i]=0 if p=='T' else np.nan if p in('M','') else float(p); amt[h,i]=0 if p=='M' else amt[h,i]
    return dict(hours=hours,any=any_,mom=mom,amt=amt,mins=mins,pany=pany,pmom=pmom)
for T0 in D[K::N]:
    f=f'{O}/{T0:%Y%m%d}.npz'
    if os.path.exists(f):
        z=dict(np.load(f))
        if 'pany' not in z:
            z.update(truth(T0)); np.savez_compressed(f,**z); print('rain added',T0.date(),flush=True)
        continue
    t0=time.time()
    try:
        X={}; sn=None
        with P(8) as p:
            jobs={(r,L):p.submit(msg,T0+d.timedelta(hours=r),L) for r in(0,12) for L in LE}; tr=p.submit(truth,T0)
            for (r,L),j in jobs.items():
                m=j.result()
                for k in RX:
                    if k not in m: X[f'{k}_{r}_{L}']=np.full(len(S),np.nan,np.float32); continue
                    g=pygrib.fromstring(m[k])
                    if sn is None: sn=C.nearest(*g.latlons(),la,lo)
                    X[f'{k}_{r}_{L}']=np.ma.filled(np.ma.asarray(g.values,np.float32),np.nan).ravel()[sn]
            Y=tr.result()
        np.savez_compressed(f,**X,**Y); print(T0.date(),'snow hours',int(Y['any'].sum()),'miss',sorted({k.split('_')[0] for k in X if np.isnan(X[k]).all()}),round(time.time()-t0),'s',flush=True)
    except Exception as e: print('FAILED',T0,repr(e)[:200],flush=True)
