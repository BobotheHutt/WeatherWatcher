import sys,glob,os,math,datetime as dt,numpy as np,cv2; from multiprocessing import Pool; sys.dont_write_bytecode=True; sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..','pipeline')); import field as FD
cv2.setNumThreads(1); S=os.environ['ONEFIELD']; C=FD.config(); TS=(160,180,240,300); near=lambda a,rr:[cv2.dilate(a,np.ones((2*r+1,2*r+1),np.uint8)) if r else a for r in rr]; lg=lambda p:np.log(np.clip(p,.004,.996)/(1-np.clip(p,.004,.996)))
LON=np.tile(-130+(np.arange(1750)+.5)*.04,(1143,1)).astype(np.float32)
def season(r): d=dt.datetime.strptime(r,'%Y%m%d%H%M'); return -math.cos(2*math.pi*(d.timetuple().tm_yday-20)/365.25)      # -1 late January, 1 late July
def inputs(f,T):
    z=np.load(f); r=os.path.basename(f)[:-4]; V,F,A,dR,N,Sn=[z[f'{k}{T}'].astype(np.float32)/m for k,m in(('V',100),('F',1),('A',100),('dR',1),('N',100),('S',100))]; ob=z[f'o{T}']; ok=z[f'c{T}']&(ob<255); ft=near(V,(0,2,6,12))+near(F/10,(0,2,6,12))+near(A,(0,2,6,12))+[dR/10,near(dR/10,(6,))[0]]; P=FD.chance(C,T,ft,N,Sn)
    t=dt.datetime.strptime(r,'%Y%m%d%H%M')+dt.timedelta(minutes=T); h=(t.hour+t.minute/60+LON/15)*2*np.pi/24; s=season(r); u=max(s,0); l=lg(P); n=lg(N); return ok,ob==1,P,Sn,[l,np.full_like(l,s),s*l,u*np.sin(h),u*np.cos(h),n,s*n,u*near(A,(6,))[0]]
SETS={'season':[0,1,2],'season+clock':[0,1,2,3,4],'+NBM':[0,1,2,3,4,5,6],'+HRRR':[0,1,2,3,4,5,6,7]}
def samp(f):
    r=os.path.basename(f)[:-4]; rng=np.random.default_rng(int(r)%2**31); o=[]
    for T in TS:
        ok,y,P,Sn,X=inputs(f,T); k=ok&(Sn<.3); i=np.flatnonzero(k); p=P.ravel()[i]; pr=np.where(p>.03,.06,.006); q=rng.random(len(i))<pr; i=i[q]; o.append(np.column_stack([x.ravel()[i] for x in X]+[y.ravel()[i],1/pr[q],np.full(len(i),float(r[4:6]))]))
    return r,np.concatenate(o).astype(np.float32)
def fit(X,y,w,l2=20.):
    X=np.column_stack([X,np.ones(len(X))]).astype(float); w=w/w.mean(); b=np.zeros(X.shape[1]); b[0]=1.; b0=b.copy(); D=np.eye(len(b))*l2
    for _ in range(12): p=1/(1+np.exp(-X@b)); g=X.T@(w*(y-p))-D@(b-b0); H=(X*(w*p*(1-p))[:,None]).T@X+D; b=b+np.linalg.solve(H,g)
    return b
if __name__=='__main__':
    fs=sorted(glob.glob(S+'/acc/prep/dev/*.npz'))
    with Pool(3) as p: D=dict(p.imap_unordered(samp,fs))
    np.save('sf.npy',D,allow_pickle=True); A=np.concatenate(list(D.values())); mo=A[:,-1]; yr=np.concatenate([np.full(len(v),int(r[:6])) for r,v in D.items()]); y,w=A[:,8],A[:,9]; print(len(A),'points'); base=1/(1+np.exp(-A[:,0])); su=(mo>=5)&(mo<=9)
    br=lambda p,k:np.average((p-y)[k]**2,weights=w[k]); tot=lambda p,k:(p*w)[k].sum()/(y*w)[k].sum()
    print('now: Brier summer %.5f rest %.5f | chances over rain %.2f %.2f'%(br(base,su),br(base,~su),tot(base,su),tot(base,~su)))
    for n,c in SETS.items():
        p=np.zeros(len(A))
        for m in np.unique(mo): t=mo!=m; b=fit(A[t][:,c],y[t],w[t]); p[~t]=1/(1+np.exp(-(A[~t][:,c]@b[:-1]+b[-1])))
        print(n,': Brier summer %.5f (%+.1f%%) rest %.5f (%+.1f%%) | chances over rain %.2f %.2f'%(br(p,su),(br(p,su)/br(base,su)-1)*100,br(p,~su),(br(p,~su)/br(base,~su)-1)*100,tot(p,su),tot(p,~su)),'| by month over rain',{int(m):round(float(tot(p,mo==m)),2) for m in np.unique(mo)})
    print('now by month',{int(m):round(float(tot(base,mo==m)),2) for m in np.unique(mo)},'runs by month',{m:sum(int(r[4:6])==m for r in D) for m in range(1,13)})
