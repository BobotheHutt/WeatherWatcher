# the picture as test 6 draws it (smooth forecast + detail, strengths matched to the newest scan) at 1 and 2 h, and the scan that followed, 4.4 km, for 3 issue times a day
import sys,os,time,datetime as dt,numpy as np,cv2; from multiprocessing import Pool; sys.dont_write_bytecode=True; R=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','..',''); sys.path[:0]=[R+'pipeline',R+'research']; import nowcast as N,fine as FN,radarvideo as V; from morph import list_day,ktime,load
avg=lambda a:np.maximum(cv2.resize(a,(1750,875),interpolation=cv2.INTER_AREA),10); q=lambda a:np.rint(np.clip(a,0,80)*3).astype(np.uint8)
def top(z,z0): v=np.sort(z0.ravel())[::-1]; i=np.argsort(-z.ravel(),kind='stable'); o=np.empty(z.size,np.float32); o[i]=v; return np.where(z>12,o.reshape(z.shape),z)
def one(d):
    for k in range(4):
        try: return one_(d)
        except Exception as e: print(d,repr(e)[:80],flush=True); time.sleep(2+3*k)
def one_(d):
    cv2.setNumThreads(1); K=None
    for H in (17,2,8):
        o=f'px/{d}_{H:02d}.npz'
        if os.path.exists(o) or not os.path.exists(f'c/{d}_{H:02d}.npy'): continue
        if K is None: K={ktime(k):k for k in list_day(d)}
        near=lambda m:min(K,key=lambda x:abs((x-m).total_seconds())); t0=near(dt.datetime(d.year,d.month,d.day,H)); cur,prev=load(K[t0]),load(K[near(t0-dt.timedelta(minutes=10))]); c4=N.pooled(cur); _,_,mp=N.forecast(N.pooled(prev),c4,(60,120)); h,w=c4.shape; g4=np.meshgrid(np.arange(w,dtype=np.float32),np.arange(h,dtype=np.float32)); z0=avg(cur); S={'z0':q(z0)}
        for L in (60,120):
            tv=near(t0+dt.timedelta(minutes=L))
            if abs((tv-t0).total_seconds()/60-L)>2: continue
            GX,GY=np.meshgrid(np.arange(7000,dtype=np.float32),np.arange(3500,dtype=np.float32)); GX+=4*cv2.resize(mp[L][0]-g4[0],(7000,3500)); GY+=4*cv2.resize(mp[L][1]-g4[1],(7000,3500)); f=cv2.remap(cur,GX,GY,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=0); del GX,GY
            sm=avg(FN.prob_match_fast(cv2.GaussianBlur(f,(0,0),N.C_BLUR*L*4),f)); mv=avg(f); B,bm=V.bands(sm,4.); A,am=V.bands(mv,4.); s=V.shares(B,bm,A,am); de=np.maximum(sm+V.ss(sm,12,24)*sum(np.float32(x)*b for x,b in zip(s,A)),10); S[f'f{L}']=q(top(de,z0)); S[f's{L}']=q(sm); S[f'o{L}']=q(avg(load(K[tv])))
        np.savez_compressed(o,**S)
if __name__=='__main__':
    days=[dt.date(2025,m,15) for m in range(1,13)] if sys.argv[1]=='held' else [dt.date(y,m,d) for y in (2025,2026) for m in range(1,13) for d in (8,22) if dt.date(y,m,d)<dt.date(2026,12,20)]; t=time.time()
    with Pool(3) as p:
        for _ in p.imap_unordered(one,days): pass
    print('done',round(time.time()-t))
