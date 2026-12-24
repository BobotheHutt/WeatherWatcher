import sys,json,numpy as np,cv2,concurrent.futures as cf,time
at=sys.argv[1];q=np.load(f'cur_{at}.npz');T=q['T'].tolist();Z=q['Z'].astype(np.float32);O=q['O'].astype(np.float32);MT=q['MT'].tolist();MO=q['MO'];LH,LW=Z.shape[1:];W1,H1=6371,4160;cv2.setNumThreads(1)
gx,gy=np.meshgrid((np.arange(LW)+.5)*W1/LW,(np.arange(LH)+.5)*H1/LH);gx=gx.astype(np.float32);gy=gy.astype(np.float32)
cy,cx=np.mgrid[0:260,0:398].astype(np.float32);cx=(cx+.5)*W1/398;cy=(cy+.5)*H1/260
def vel(t,x,y):
    i=min(max(np.searchsorted(MT,t)-1,0),len(MT)-2);f=min(max((t-MT[i])/(MT[i+1]-MT[i]),0),1);m=((1-f)*MO[i]+f*MO[i+1]).astype(np.float32);return cv2.remap(m,(x/W1*219-.5).astype(np.float32),(y/H1*143-.5).astype(np.float32),1,borderMode=cv2.BORDER_REPLICATE)
def walk(a,b):                                                   # from every place at minute a, where it is at minute b, along the motion
    x,y,t=cx.copy(),cy.copy(),float(a);s=1 if b>a else -1
    while abs(b-t)>1e-6: e=min(3.,abs(b-t));v=vel(t+s*e/2,x,y);x=x+s*e*v[...,0];y=y+s*e*v[...,1];t+=s*e
    f=lambda d:cv2.resize(d.astype(np.float32),(LW,LH),interpolation=cv2.INTER_LINEAR);return gx+f(x-cx),gy+f(y-cy)
px=lambda x,y:(x*LW/W1-.5,y*LH/H1-.5)
def seg(name,R,ref,Ks,train):
    I=[T.index(t) for t in R]
    with cf.ThreadPoolExecutor(4) as ex: F=list(ex.map(lambda t:px(*walk(ref,t)),R));B=list(ex.map(lambda t:px(*walk(t,ref)),R))
    mv=lambda a,m:cv2.remap(a,*m,cv2.INTER_LINEAR)
    Az=np.stack([mv(Z[i],f) for i,f in zip(I,F)]);Ao=np.stack([mv(O[i],f) for i,f in zip(I,F)]);on=(Ao>20).any(0);tr=[k for k,t in enumerate(R) if train(t)];te=[k for k in range(len(R)) if k not in tr]
    base=[]
    def score(rz,ro,k):
        z=mv(rz,B[k]);o=mv(ro,B[k]);s=O[I[k]];m=np.maximum(o,s)>76;m[:60]=m[-60:]=0;m[:,:60]=m[:,-60:]=0;e=np.abs(z-Z[I[k]])[m]*65/255;st=lambda a,b:((a>=118)&(b>128)&m).sum();return e.mean(),(e>5).mean(),((o>128)!=(s>128))[m].mean(),st(z,o)/max(st(Z[I[k]],s),1)
    r=np.mean([score(Az[k],Ao[k],k) for k in te or tr],0);print(f'{at} {name}: {len(R)} moments, {int(on.sum()/1e3)}k spots | moving there and back alone: {r[0]:.2f} dBZ, over 5 {r[1]:.3f}, edges {r[2]:.3f}, cores {r[3]:.2f}')
    X=np.concatenate([Az[:,on]-Az[:,on].mean(1,keepdims=True)*0,Ao[:,on]*1.],1);t=np.array(R,float)
    G=X@X.T;w,U=np.linalg.eigh(G);U=U[:,::-1]                       # the curves: what the moments share
    for K in Ks:
        # the curves are known at the moments kept; between them they are smooth, so a moment not kept is read off the curve
        Gt=G[np.ix_(tr,tr)];w,u=np.linalg.eigh(Gt);u=u[:,::-1][:,:K];from scipy.interpolate import CubicSpline;C=CubicSpline(t[tr],u,axis=0)(t);out=[]
        cz=np.tensordot(u.T,Az[tr],1);co=np.tensordot(u.T,Ao[tr],1)
        for k in te or tr: out.append(score(np.clip(np.tensordot(C[k],cz,1),0,255),np.clip(np.tensordot(C[k],co,1),0,255),k))
        r=np.mean(out,0);print(f'   {K:2d} curves: {r[0]:.2f} dBZ, over 5 {r[1]:.3f}, edges {r[2]:.3f}, cores {r[3]:.2f}')
seg('past hour',list(range(-60,1,6)),0,(4,6,8,11),lambda t:True)
seg('ahead',list(range(0,361,6)),0 if False else 60,(4,6,8,12,16),lambda t:t%12==0)
seg('ahead 0-150',list(range(0,151,6)),60,(4,6,8,12),lambda t:t%12==0)
seg('ahead 126-360',list(range(126,361,6)),240,(4,6,8,12),lambda t:t%12==6)
