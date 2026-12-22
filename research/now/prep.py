"""python prep.py K N DAYS : cases K mod N; one npz per case hour T: reports T-95..T+60 min and model values at the stations"""
import sys,os,io,csv,datetime as d,numpy as np,time
from concurrent.futures import ThreadPoolExecutor as P
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','pipeline')); import corrlib as C
K,N=int(sys.argv[1]),int(sys.argv[2]); days=[int(x) for x in sys.argv[3].split(',')]; os.makedirs('c',exist_ok=True)
cases=[]
for k,(m,dd) in enumerate((m,dd) for m in range(1,13) for dd in days):
    for h in range(4): cases.append(d.datetime(2025,m,dd,(k*5%6)+6*h))
def reports(T):
    a,b=T-d.timedelta(minutes=95),T+d.timedelta(minutes=60)
    u=('https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?data=tmpf&data=dwpf&data=sknt&data=gust'
     f'&year1={a.year}&month1={a.month}&day1={a.day}&hour1={a.hour}&minute1={a.minute}&year2={b.year}&month2={b.month}&day2={b.day}&hour2={b.hour}&minute2={b.minute}'
     '&tz=Etc/UTC&format=onlycomma&latlon=yes&elev=yes&missing=M&trace=T&direct=no&report_type=3&report_type=4')
    return C.http(u).decode()
f=lambda x:float(x) if x not in('M','','T') else np.nan
RT='https://noaa-rtma-pds.s3.amazonaws.com'
for T in cases[K::N]:
    o=T.strftime('c/%Y%m%d%H.npz')
    if os.path.exists(o): continue
    t0=time.time()
    try:
        st={};rows=[]
        for r in csv.DictReader(io.StringIO(reports(T))):
            la,lo=f(r['lat']),f(r['lon'])
            if not(24<la<50 and -125.5<lo<-66): continue
            if r['station'] not in st: st[r['station']]=(len(st),la,lo,f(r['elevation']))
            t=(d.datetime.strptime(r['valid'],'%Y-%m-%d %H:%M')-T).total_seconds()/60
            rows.append((st[r['station']][0],t,f(r['tmpf']),f(r['dwpf']),f(r['sknt']),f(r['gust'])))
        ids=list(st); la=np.array([st[i][1] for i in ids]); lo=np.array([st[i][2] for i in ids]); el=np.array([st[i][3] for i in ids])
        hi,ni=T-d.timedelta(hours=1),T-d.timedelta(hours=2)
        slots=[T+d.timedelta(minutes=15*q) for q in range(-2,3)]
        with P(9) as p:
            H=[p.submit(C.messages,C.hrrr_url(hi,L),C.HRRR_NAMES) for L in(0,1)]     # valid T, T+1 (url adds the lag)
            H0=p.submit(C.messages,C.hrrr_url(hi-d.timedelta(hours=1),0),C.HRRR_NAMES)   # valid T-1
            B=[p.submit(C.messages,C.nbm_url(ni,L),C.NBM_NAMES) for L in(0,1)]
            R=[p.submit(C.messages,f'{RT}/rtma2p5_ru.{s:%Y%m%d}/rtma2p5_ru.t{s:%H%M}z.2dvaranl_ndfd.grb2',[':TMP:2 m above ground:']) for s in slots]
            H=[H0.result()]+[x.result() for x in H]; B=[x.result() for x in B]
            Rr=[]
            for x in R:
                try: Rr.append(x.result())
                except Exception: Rr.append(None)
        out=dict(ids=np.array(ids),lat=la,lon=lo,elev=el,rep=np.array(rows,np.float32))
        s=C.nearest(*H[0][0].latlons(),la,lo); hf=[C.hrrr_fields(g) for g in H]
        for v in C.VARS: out['h_'+v]=np.array([np.asarray(q[v]).ravel()[s] for q in hf])
        s=C.nearest(*B[0][0].latlons(),la,lo); nf=[C.nbm_fields(g) for g in B]; fl=lambda x:np.ma.filled(np.ma.asarray(x,np.float32),np.nan).ravel()
        for v in C.VARS: out['n_'+v]=np.array([fl(q[v])[s] for q in nf])
        s=None; q=[]
        for g in Rr:
            if g is None: q.append(np.full(len(la),np.nan)); continue
            if s is None: s=C.nearest(*g[0].latlons(),la,lo)
            q.append(fl(C.K2F(g[0].values))[s])
        out['r_temp']=np.array(q); np.savez_compressed(o,**out); print(T,len(ids),len(rows),'rtma',sum(g is not None for g in Rr),round(time.time()-t0),'s',flush=True)
    except Exception as e: print('FAILED',T,repr(e)[:200],flush=True)
