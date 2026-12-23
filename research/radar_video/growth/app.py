import fit2 as F,glob,os,sys,numpy as np,datetime as dt,cv2; from scipy.ndimage import zoom
SC=float(os.environ.get('SC','3')); COL=[0,1,2,3,4,5,6,7,8]
def nx(M,R,H,L): n=lambda a:np.log(np.nansum(a)+300); return np.array([1,n(M[H])-n(M[H-1]),n(R[L])-n(R[0]),n(R[0])-n(M[H])])
def fits(D):
    X,Y,W,K,_=F.load(D,SC); mo={L:np.array([a[:7] for a in K[L]]) for L in F.LE}; NX={L:[] for L in F.LE}
    for d in D:
        M=np.load(f'm/{d}.npy')[:,1]; z=lambda a:np.isnan(a).all()
        for H in (2,5,8,11,14,17):
            try: R=np.load(f'h/{d}_{H:02d}.npy')[:,1]
            except FileNotFoundError: continue
            if z(M[H]) or z(M[H-1]) or z(R[0]): continue
            for L in F.LE:
                if not(z(M[H+L]) or z(R[L])): NX[L].append((d[:7],nx(M,R,H,L),np.log(np.nansum(M[H+L])+300)-np.log(np.nansum(M[H])+300)))
    def get(L,leave=None):
        t=mo[L]!=leave; a=[r for r in NX[L] if r[0]!=leave]; return F.ridge(X[L][t][:,COL],Y[L][t],W[L][t]),F.ridge(X[L][t][:,[0,8]],Y[L][t],W[L][t]),F.ridge(np.array([r[1] for r in a]),np.array([r[2] for r in a]),np.ones(len(a)),1.)
    return get
rr,qq=np.arange(35),np.arange(70)
def field(p):                                              # the prediction at every 1 degree box, from the fitted points (all boxes computed)
    return p
def full_feats(M,R,Ca,H,L,ss):
    r,q=np.mgrid[0:35,0:70]; sv=F.r0,F.q0; F.r0,F.q0=r.ravel(),q.ravel(); x=F.feats(M[H],M[H-1],M[H-2],Ca[L],R[0],R[L],SC,(H+(F.q0-129.5)/15)%24,ss); c=F.sm(Ca[L],SC); F.r0,F.q0=sv; return x,c
bx=lambda a:cv2.resize(np.float32(a),(70,35),interpolation=cv2.INTER_AREA)*1e4        # 1 degree boxes, in 0.01 degree cells
def apply(z,z0,p,c,pn,cap=1.1,part=1.,maxd=8.,lo_=18.,hi_=28.,nat=1.,p0=None):
    N=lambda a,t:max(float((a>=t).sum()),30.); b=np.clip(np.log(N(z0,37)/N(z0,43))/6,.08,.3); Fr=F.sm(bx(z>=40),SC); r=np.clip(np.log(c+100)+p-(0 if p0 is None else p0)-np.log(Fr+100),-cap,cap)*part; D=cv2.resize(np.float32(r/b),(1750,875),interpolation=cv2.INTER_CUBIC); w=np.clip((z-lo_)/(hi_-lo_),0,1); w=w*w*(3-2*w); want=N(z0,40)*np.exp(np.clip(pn,-cap,cap)*nat); lo,hi=-10.,10.
    for _ in range(14):
        m=(lo+hi)/2
        if ((z+w*np.clip(D+m,-maxd,maxd))>=40).sum()<want: lo=m
        else: hi=m
    return z+w*np.clip(D+m,-maxd,maxd)
def score(a,b): u,v=cv2.blur(np.float32(a),(7,7)),cv2.blur(np.float32(b),(7,7)); return np.array([(a&b).sum(),a.sum(),b.sum(),((u-v)**2).sum(),(u*u).sum()+(v*v).sum()])
def run(D,get,cv=True,VS=None):
    S_=dict(lo_=30.,hi_=38.); VS=VS or {'strong .5':dict(part=.5,nat=0.,**S_),'strong 1':dict(part=1.,nat=0.,**S_),'clue .5':dict(part=.5,nat=0.,p0=True,**S_),'clue 1':dict(part=1.,nat=0.,p0=True,**S_),'clue .5 nat':dict(part=.5,nat=.6,p0=True,**S_)}; res={}
    for d in D:
        M=np.load(f'm/{d}.npy')[:,1]; ss=np.sin(2*np.pi*(dt.date.fromisoformat(d).timetuple().tm_yday-105)/365)
        for H in (2,8,17):
            f=f'px/{d}_{H:02d}.npz'
            try: z=np.load(f); z={k:z[k] for k in z.files}; R=np.load(f'h/{d}_{H:02d}.npy')[:,1]; Ca=np.load(f'c/{d}_{H:02d}.npy')[:,1]
            except Exception: continue
            for L in (1,2):
                if f'f{L*60}' not in z or np.isnan(R[L]).all() or np.isnan(R[0]).all() or any(np.isnan(M[H-k]).all() for k in(0,1,2)): continue
                k1,k0,k2=get(L,d[:7] if cv else None); x,c=full_feats(M,R,Ca,H,L,ss); p=(x[:,COL]@k1).reshape(35,70); pn=float(nx(M,R,H,L)@k2); p0=(x[:,[0,8]]@k0).reshape(35,70); a,z0,o=[z[k].astype(np.float32)/3 for k in(f'f{L*60}','z0',f'o{L*60}')]; V={'smooth':z[f's{L*60}'].astype(np.float32)/3,'test 6':a,**{n:apply(a,z0,p,c,pn,**{**kw,**({'p0':p0} if kw.get('p0') else {})}) for n,kw in VS.items()}}
                for n,v in V.items():
                    for th in (30,40,45): res[d,H,L,n,th]=score(v>=th,o>=th)
                    A,B=F.sm(bx(v>=40),SC),F.sm(bx(o>=40),SC); k=np.maximum(A,B)>1000; res[d,H,L,n,'reg']=np.array([(np.sqrt(B)*np.log((A+300)/(B+300))**2)[k].sum(),np.sqrt(B)[k].sum(),0,0,0])
    return res
def w1(d): return run([d],GET,CV)
def report(res):
    rng=np.random.default_rng(0); ds=sorted({k[0] for k in res}); ns=list(dict.fromkeys(k[3] for k in res)); print(len({k[:2] for k in res}),'forecasts',len(ds),'days')
    for L in (1,2):
        print('  %d h regional size error: '%L+' | '.join('%s x%.3f'%(n,np.exp(np.sqrt((lambda q:q[0]/q[1])(sum(v for k,v in res.items() if k[2:]==(L,n,'reg')))))) for n in ns))
        for th in (30,40,45):
            G={n:np.array([sum((v for k,v in res.items() if k[0]==d and k[2:]==(L,n,th)),np.zeros(5)) for d in ds]) for n in ns}; c=lambda s:s[...,0]/(s[...,1]+s[...,2]-s[...,0]); fs=lambda s:1-s[...,3]/s[...,4]; i=rng.integers(0,len(ds),(1500,len(ds)))
            err=lambda n:np.exp(np.sqrt(np.mean([np.log((v[1]+100)/(v[2]+100))**2 for k,v in res.items() if k[2:]==(L,n,th)])))
            for n in ns: s=G[n].sum(0); e=''; 
            for n in ns:
                s=G[n].sum(0); t=G['test 6'][i].sum(1); u=G[n][i].sum(1); print(f'  {L} h {th} dBZ {n:11s} area {s[1]/s[2]:.2f} size error x{err(n):.2f} overlap {c(s):.3f} ({np.percentile(c(u)-c(t),2.5):+.3f} to {np.percentile(c(u)-c(t),97.5):+.3f}) nearby {fs(s):.3f} ({np.percentile(fs(u)-fs(t),2.5):+.3f} to {np.percentile(fs(u)-fs(t),97.5):+.3f})')
if __name__=='__main__':
    P=sys.argv[1]; al=sorted({os.path.basename(f)[:10] for f in glob.glob('c/*.npy')}); dv=[d for d in al if d[8:]!='15']; get=fits(dv); import functools; get=functools.lru_cache(None)(get); 
    ds=dv if P=='dev' else [d for d in al if d[8:]=='15']; from multiprocessing import get_context
    for L in (1,2):
        for d in (dv if P=='dev' else [None]): get(L,d[:7] if d else None)
    cv2.setNumThreads(1); globals()['GET']=get; globals()['CV']=P=='dev'
    with get_context('fork').Pool(4) as pl: res={}; [res.update(r) for r in pl.imap_unordered(w1,ds)]
    report(res)
