"""the map at this very minute: the last scan left as it is (what radar sites show), or carried along to now? against the scan that was really there"""
import sys,datetime as dt,numpy as np,cv2,multiprocessing as mp
sys.path.insert(0,'pipeline');import nowcast as N
D=[dt.datetime(2026,7,8,20),dt.datetime(2026,8,8,20),dt.datetime(2026,8,22,22),dt.datetime(2026,5,22,22),dt.datetime(2026,12,8,18),dt.datetime(2026,12,22,18)]
def one(t):
    cv2.setNumThreads(1);K={}
    for d in {t.date(),(t+dt.timedelta(minutes=20)).date()}: K.update({N.key_time(k):k for k in N.list_day(d)})
    g=lambda m:N.decode(N.nearest_key(K,t+dt.timedelta(minutes=m)))[0].astype(np.float32);a,b=g(-10),g(0);o=[]
    fc,fl,_=N.forecast(a,b,(10,15))
    for L in(10,15):
        r=g(L);q=[]
        for th in(20,40):
            for z in(b,fc[L]): h=((z>=th)&(r>=th)).sum();q.append(h/max(((z>=th)|(r>=th)).sum(),1))
        o.append(q)
    s=b>=40;sp=np.hypot(fl[...,0],fl[...,1])[s]*4.0*6;return t,o,float(np.median(sp)),float(np.percentile(sp,90))
if __name__=='__main__':
    with mp.Pool(3) as p: R=p.map(one,D)
    print('share of storm area in the right place (CSI): rain 20 dBZ old scan / carried to now, strong 40 dBZ old / carried')
    for t,o,m,x in R: print(t.strftime('%b %d'),'10 min:',' '.join(f'{v:.2f}' for v in o[0]),'| 15 min:',' '.join(f'{v:.2f}' for v in o[1]),f'| strong storms move {m:.0f} km/h, the fastest tenth over {x:.0f}')
    A=np.array([o for _,o,_,_ in R]).mean(0);print('mean  ','10 min:',' '.join(f'{v:.2f}' for v in A[0]),'| 15 min:',' '.join(f'{v:.2f}' for v in A[1]))
