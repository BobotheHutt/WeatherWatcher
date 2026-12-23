"""The first two hours of the radar video against the scans that followed (8th and 22nd of each month of 2025, 21:00 and 09:00 UTC): the smooth 1 km forecast, with the newest
scan's detail, and with the strengths then matched to the newest scan. Area drawn over observed, CSI, FSS (28 km), and a bootstrap by date. About 5 minutes."""
import sys,os,json,time,datetime as dt,numpy as np,cv2,multiprocessing as mp; sys.dont_write_bytecode=True; R=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..',''); sys.path[:0]=[R+'pipeline',R+'research']; O=os.path.join(os.environ.get('WW_DATA',R+'data'),'first2h'); import nowcast as N,fine as FN,radarvideo as V; from morph import list_day,ktime,load
LE=(30,60,90,120); TH=(30,40,45); ED=np.arange(10,75.01,.25)
avg=lambda a:np.maximum(cv2.resize(a,(1750,875),interpolation=cv2.INTER_AREA),10)
def top(z,z0): v=np.sort(z0.ravel())[::-1]; i=np.argsort(-z.ravel(),kind='stable'); o=np.empty(z.size,np.float32); o[i]=v; return np.where(z>12,o.reshape(z.shape),z)
def case(a):
    d,hr=a; o=f'{O}/{d}_{hr}.json'
    if os.path.exists(o): return json.load(open(o))
    cv2.setNumThreads(1); K={ktime(k):k for k in list_day(d)}; ts=sorted(K); near=lambda m:min(ts,key=lambda x:abs((x-m).total_seconds())); t0=near(dt.datetime(d.year,d.month,d.day,hr)); cur,prev=load(K[t0]),load(K[near(t0-dt.timedelta(minutes=10))]); c4,p4=N.pooled(cur),N.pooled(prev); fc,fl,maps=N.forecast(p4,c4,LE); h,w=c4.shape
    gx4,gy4=np.meshgrid(np.arange(w,dtype=np.float32),np.arange(h,dtype=np.float32)); GX,GY=np.meshgrid(np.arange(7000,dtype=np.float32),np.arange(3500,dtype=np.float32)); res=[]; z0=avg(cur)
    for L in LE:
        tv=near(t0+dt.timedelta(minutes=L))
        if abs((tv-t0).total_seconds()/60-L)>1.5: continue
        px,py=maps[L]; f=cv2.remap(cur,GX+4*cv2.resize(px-gx4,(7000,3500)),GY+4*cv2.resize(py-gy4,(7000,3500)),cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=0); sm=avg(FN.prob_match_fast(cv2.GaussianBlur(f,(0,0),N.C_BLUR*L*4),f)); mv=avg(f); tr=avg(load(K[tv]))
        B,bm=V.bands(sm,4.); A,am=V.bands(mv,4.); S=V.shares(B,bm,A,am); de=np.maximum(sm+V.ss(sm,12,24)*sum(np.float32(x)*b for x,b in zip(S,A)),10); ma=top(de,z0); e={'date':str(d),'hr':hr,'lead':L}
        for n,x in (('smooth',sm),('detail',de),('matched',ma),('half',(de+ma)/2)):
            for th in TH: a_,b=x>=th,tr>=th; u,v=cv2.blur(np.float32(a_),(7,7)),cv2.blur(np.float32(b),(7,7)); e[f'{n}{th}']=[int((a_&b).sum()),int(a_.sum()),int(b.sum()),float(((u-v)**2).sum()),float((u*u).sum()+(v*v).sum())]
        res.append(e)
    json.dump(res,open(o,'w')); return res
if __name__=='__main__':
    os.makedirs(O,exist_ok=True); t=time.time(); D=[(dt.date(2025,m,x),hr) for hr in (21,9) for m in range(1,13) for x in (8,22)]
    with mp.Pool(3) as p: rows=[r for q in p.imap_unordered(case,D) for r in q]
    rng=np.random.default_rng(0); print(len(rows)//4,'cases',round(time.time()-t),'s'); ds=sorted({r['date'] for r in rows}); c=lambda s:s[0]/max(s[1]+s[2]-s[0],1)
    for L in LE:
        q=[r for r in rows if r['lead']==L]
        for th in TH:
            G={n:{d:sum((np.array(r[f'{n}{th}']) for r in q if r['date']==d),np.zeros(5)) for d in ds} for n in('smooth','detail','matched','half')}; o=f'{L} min {th} dBZ'
            for n in G: s=sum(G[n].values()); o+=f' | {n}: area {s[1]/s[2]:.2f} CSI {c(s):.3f} FSS {1-s[3]/s[4]:.3f}'
            bs=[c(sum(G['detail'][d] for d in k))-c(sum(G['smooth'][d] for d in k)) for k in rng.choice(ds,(1000,len(ds)))]; print(o,'| detail-smooth %+.3f to %+.3f'%tuple(np.percentile(bs,[2.5,97.5])))
