# where the newest scan's strong area would be if storms only moved (same motion as the pipeline): area above 30/40/45/50 dBZ by 1 degree box at 0 to 6 h
import sys,os,time,datetime as dt,numpy as np,cv2; from multiprocessing import Pool; sys.dont_write_bytecode=True; R=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','..',''); sys.path[:0]=[R+'pipeline',R+'research']; import nowcast as N; from morph import list_day,ktime,load
TH=(30,40,45,50); LE=(60,120,180,240,300,360); part=sys.argv[1]
def one(d):
    cv2.setNumThreads(1); K=None
    for H in (2,5,8,11,14,17):
        o=f'c/{d}_{H:02d}.npy'
        if os.path.exists(o): continue
        if K is None: K={ktime(k):k for k in list_day(d)}
        near=lambda m:min(K,key=lambda x:abs((x-m).total_seconds())); t0=near(dt.datetime(d.year,d.month,d.day,H)); tp=near(t0-dt.timedelta(minutes=10))
        if abs((t0-dt.datetime(d.year,d.month,d.day,H)).total_seconds())>300 or not 480<=(t0-tp).total_seconds()<=720: continue
        try: cur,prev=load(K[t0]),load(K[tp])
        except Exception as e: print(d,H,repr(e)[:80]); continue
        _,_,mp=N.forecast(N.pooled(prev),N.pooled(cur),LE); A=[(cur>=th).astype(np.float32).reshape(875,4,1750,4).sum((1,3)) for th in TH]; out=np.zeros((7,4,35,70),np.float32); bx=lambda a:a.reshape(35,25,70,25).sum((1,3))
        for j,a in enumerate(A):
            out[0,j]=bx(a)
            for l,L in enumerate(LE): out[l+1,j]=bx(cv2.remap(a,mp[L][0],mp[L][1],cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=0))
        np.save(o,out)
if __name__=='__main__':
    days=[dt.date(2025,m,15) for m in range(1,13)] if part=='held' else [dt.date(y,m,d) for y in (2025,2026) for m in range(1,13) for d in (8,22) if dt.date(y,m,d)<dt.date(2026,12,20)]; t=time.time()
    with Pool(3) as p:
        for _ in p.imap_unordered(one,days): pass
    print('done',round(time.time()-t))
