# area of radar above 30/40/45/50 dBZ by 1 degree box: MRMS every hour, HRRR composite reflectivity for 6 issue times a day (started 2 h before), 0 to 6 h ahead
import sys,os,re,gzip,time,datetime as dt,numpy as np,urllib.request as U,pygrib; from multiprocessing import Pool; from concurrent.futures import ThreadPoolExecutor as E
TH=(30,40,45,50); part=sys.argv[1]; days=[dt.date(2025,m,15) for m in range(1,13)] if part=='held' else [dt.date(y,m,d) for y in (2025,2026) for m in range(1,13) for d in (8,22) if dt.date(y,m,d)<dt.date(2026,12,20)]
def http(u,r=None):
    for k in range(4):
        try: return U.urlopen(U.Request(u,headers={'Range':r} if r else {}),timeout=60).read()
        except Exception as e:
            if k==3 or '404' in str(e): raise
            time.sleep(1+k)
def dec(b): return np.ma.filled(np.ma.asarray(pygrib.fromstring(b).values,np.float32),-99)
def mr(d):
    o=f'm/{d}.npy'
    if os.path.exists(o): return
    B='https://noaa-mrms-pds.s3.amazonaws.com/'; L=[]; tk=''
    x=http(f'{B}?list-type=2&prefix=CONUS/MergedReflectivityQCComposite_00.50/{d:%Y%m%d}/').decode(); K=re.findall(r'<Key>([^<]+)</Key>',x); T=[dt.datetime.strptime(k[-24:-9],'%Y%m%d-%H%M%S') for k in K]; R=np.full((24,4,35,70),np.nan,np.float32); P=[]
    for h in range(24):
        t=dt.datetime(d.year,d.month,d.day,h); i=min(range(len(T)),key=lambda i:abs(T[i]-t))
        if abs((T[i]-t).total_seconds())<=300: P.append((h,K[i]))
    with E(4) as ex:
        for (h,k),b in zip(P,ex.map(lambda q:http(B+q[1]),P)):
            v=dec(gzip.decompress(b))
            for j,th in enumerate(TH): R[h,j]=(v>=th).reshape(35,100,70,100).sum((1,3))
    np.save(o,R)
IX=None
def hr(a):
    global IX
    d,H=a; o=f'h/{d}_{H:02d}.npy'
    if os.path.exists(o): return
    i=dt.datetime(d.year,d.month,d.day,H)-dt.timedelta(hours=2); B=f'https://noaa-hrrr-bdp-pds.s3.amazonaws.com/hrrr.{i:%Y%m%d}/conus/hrrr.t{i:%H}z.wrfsfcf'; R=np.full((7,4,35,70),np.nan,np.float32)
    def g(f):
        try: L=http(f'{B}{f:02d}.grib2.idx').decode().split('\n'); n=next(k for k,l in enumerate(L) if ':REFC:' in l); return http(f'{B}{f:02d}.grib2',f'bytes={L[n].split(":")[1]}-{int(L[n+1].split(":")[1])-1}')
        except Exception as e: return None
    with E(4) as ex: S=list(ex.map(g,range(2,9)))
    for l,b in enumerate(S):
        if b is None: continue
        q=pygrib.fromstring(b)
        if IX is None: la,lo=q.latlons(); lo=np.where(lo>180,lo-360,lo); r,c=np.floor(55-la).astype(int),np.floor(lo+130).astype(int); IX=np.where((r>=0)&(r<35)&(c>=0)&(c<70),r*70+c,2450).ravel()
        v=np.ma.filled(np.ma.asarray(q.values,np.float32),-99).ravel()
        for j,th in enumerate(TH): R[l,j]=np.bincount(IX,v>=th,minlength=2451)[:2450].reshape(35,70)
    np.save(o,R)
if __name__=='__main__':
    t=time.time()
    with Pool(4) as p:
        for _ in p.imap_unordered(mr,days): pass
        print('radar',round(time.time()-t),flush=True)
        for _ in p.imap_unordered(hr,[(d,H) for d in days for H in (2,5,8,11,14,17)],chunksize=2): pass
    print('model',round(time.time()-t),len(days),'days',flush=True)
